"""The furniture of a platform by rule (T-286): shelters, lights, clocks, displays, benches and bins along the
platform a platform rule placed.

**The platform.** Each track range picks a platform on its design and side: the one that covers most of the
range (`RuleInputs.platforms`, the objects the platform rules placed). The furniture spreads over that whole
platform, so it follows when the platform grows, moves or changes its height. A range with none is refused
with `rule.platform_missing`.

**Along it.** For a platform from `a` to `b` of length `L`, a role with the distance `every` gets
`n = max(1, round(L / every))` places at `s_k = a + (k + 0.5) · L / n`: even spacing, half a space at each
end. An item keeps `end_margin` from both ends, and `GAP_M` from an item already placed and from everything
else that stands on the platform (`RuleInputs.standing`: masts, stairs, railings, signs, other furniture). One
whose place is taken goes to the nearest free place along the platform, the later one of two as near, by up to
half a space; when there is none it is left out, with `rule.furniture_blocked`. The roles are placed in the
order of `ROLES`, so a bin stands beside its bench.

**Across it.** The nearest face of an item lies `<role>_offset` from the platform's edge, never nearer than
`edge_clearance` and the pack's safe strip (`platform.safe_strip.min`), measured in plan over everything the
item has, its arms too. On a curve the item's straight length is allowed for. An item that would reach past
the platform's back is not placed.

**Up.** The feet stand on the platform's surface, which rolls with the track's cant, while a `level` item
stands plumb. Its front, the item's −y, faces the track on either side.

Slot key: `<role>@<design>:<k>`, `k` counted along the platform.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Final

import numpy as np

from coypu_design.placement.pose import TRACK_PLANE
from coypu_design.systems import layout
from coypu_design.systems.engine import (
    LEFT,
    Context,
    NotPlaced,
    ObjectSpec,
    PlatformRange,
    RoleShape,
    RuleRun,
    TrackRange,
    check_tracks,
    slot,
)
from coypu_design.systems.layout import RuleError
from coypu_kernel.lrs import frames
from coypu_model.anchor import LrsAnchor

ROLES: Final = layout.FURNITURE_ROLES
EVERY_M: Final = {"shelter": 50.0, "light": 25.0, "clock": 100.0, "display": 50.0, "bench": 25.0, "bin": 25.0}
"""The spacing of a role whose rule gives none."""
GAP_M: Final = 0.3
MAX_PLACES: Final = 1000
TOLERANCE_M: Final = 1e-9


@dataclass(frozen=True)
class _Taken:
    """What a placed item stands on: its stations, and its distances from the platform's edge."""

    s_from: float
    s_to: float
    y_from: float
    y_to: float


def platform_of(context: Context, track: TrackRange) -> PlatformRange:
    """The platform on the track's design and the rule's side that covers most of its range."""
    best: PlatformRange | None = None
    most = 0.0
    for item in sorted(context.inputs.platforms, key=lambda item: (item.s_from, item.s_to)):
        if item.design != track.design or item.side != context.inputs.spec.side:
            continue
        shared = min(item.s_to, track.s_to) - max(item.s_from, track.s_from)
        if shared > most:
            best, most = item, shared
    if best is None:
        raise RuleError(
            layout.PLATFORM_MISSING,
            f"no platform by rule stands on this side of '{track.design}' within the range",
            design=track.design,
        )
    return best


def count(length: float, every: float) -> int:
    """How many items a role gets on a platform `length` long: one at least."""
    return max(1, math.floor(length / every + 0.5))


def _every(context: Context, role: str) -> float:
    name = f"{role}_every"
    value = context.parameters.get(name, EVERY_M[role])
    if not value > 0.0:
        raise RuleError(layout.PARAMETER, f"{name} must be positive", parameter=name)
    return value


def _shape(context: Context, role: str) -> RoleShape:
    found = context.inputs.shapes.get(role)
    if found is None:
        raise RuleError(layout.INPUTS, f"the run has no shape for what '{role}' places")
    return found


def run(context: Context) -> RuleRun:
    check_tracks(context, single_per_design=True)
    slots: dict[str, ObjectSpec] = {}
    missed: list[NotPlaced] = []
    for track in context.inputs.spec.tracks:
        platform = platform_of(context, track)
        taken = _standing(context, platform)
        for role in ROLES:
            if role in context.rule.places:
                _furnish(context, platform, role, taken, slots, missed)
    return RuleRun(slots, missed)


def _furnish(
    context: Context,
    platform: PlatformRange,
    role: str,
    taken: list[_Taken],
    slots: dict[str, ObjectSpec],
    missed: list[NotPlaced],
) -> None:
    shape = _shape(context, role)
    length = platform.s_to - platform.s_from
    places = count(length, _every(context, role))
    if places > MAX_PLACES:
        raise RuleError(layout.INPUTS, f"a platform takes at most {MAX_PLACES} of one item", limit=MAX_PLACES)
    clearance = context.parameters["edge_clearance"]
    beside = context.inputs.beside
    strip = beside.strip if beside is not None and beside.strip is not None else 0.0
    near = max(context.parameters.get(f"{role}_offset", clearance), clearance, strip)
    for k in range(places):
        key = slot(role, platform.design, k)
        wanted = platform.s_from + (k + 0.5) * length / places
        across = _across(context, platform, shape, near, wanted)
        if across + shape.y_to > platform.width + TOLERANCE_M:
            missed.append(
                NotPlaced(
                    key,
                    layout.PLATFORM_TOO_NARROW,
                    f"the platform is {platform.width:.2f} m wide and the item needs "
                    f"{across + shape.y_to:.2f} m",
                    {"width": platform.width, "needed": across + shape.y_to},
                )
            )
            continue
        within = length / places / 2.0
        s = _free(context, platform, shape, across, wanted, within, taken)
        if s is None:
            missed.append(
                NotPlaced(
                    key,
                    layout.FURNITURE_BLOCKED,
                    f"the platform has no free place within {within:.1f} m of {wanted:.1f}",
                    {"within": within, "station": wanted},
                )
            )
            continue
        across = _across(context, platform, shape, near, s)
        taken.append(_stand(platform, shape, across, s))
        anchor = _anchor(context, platform, shape, across, s)
        slots[key] = ObjectSpec(role, context.rule.places[role], anchor)


def _across(context: Context, platform: PlatformRange, shape: RoleShape, near: float, s: float) -> float:
    """How far the item's origin lies from the edge along the platform's surface, so that its nearest face
    keeps `near` from the edge in plan: more on a curve, where a straight item and the edge part."""
    fr = frames(context.alignment(platform.design), np.array([s]))
    half = max(abs(shape.x_from), abs(shape.x_to))
    bow = abs(float(fr.curvature[0])) * half * half / 2.0
    lean = 1.0 if shape.follows == TRACK_PLANE else math.hypot(float(fr.left[0, 0]), float(fr.left[0, 1]))
    return (near + bow - shape.y_from) / lean


def _along(platform: PlatformRange, low: float, high: float) -> tuple[float, float]:
    """An item's reach along the track, before and after its station: turned round on the right."""
    return (low, high) if platform.side == LEFT else (-high, -low)


def _stand(platform: PlatformRange, shape: RoleShape, across: float, s: float) -> _Taken:
    low, high = _along(platform, shape.stand[0], shape.stand[1])
    return _Taken(s + low, s + high, across + shape.stand[2], across + shape.stand[3])


def _standing(context: Context, platform: PlatformRange) -> list[_Taken]:
    """What stands on the platform before the rule runs, by its distances from the platform's edge."""
    found = []
    for item in context.inputs.standing:
        if item.design == platform.design:
            across = sorted(platform.side * y - platform.edge for y in (item.y_from, item.y_to))
            found.append(_Taken(item.s_from, item.s_to, *across))
    return found


def _free(
    context: Context,
    platform: PlatformRange,
    shape: RoleShape,
    across: float,
    wanted: float,
    within: float,
    taken: list[_Taken],
) -> float | None:
    """The free station nearest to `wanted` and at most `within` from it: itself, an end of the platform, or
    beside something that stands there."""
    margin = context.parameters["end_margin"]
    low, high = _along(platform, shape.x_from, shape.x_to)
    first, last = platform.s_from + margin - low, platform.s_to - margin - high
    own = _stand(platform, shape, across, 0.0)
    near, far = wanted - within + own.s_from - GAP_M, wanted + within + own.s_to + GAP_M
    beside = [
        item
        for item in taken
        if item.y_from < own.y_to + GAP_M
        and own.y_from < item.y_to + GAP_M
        and item.s_from < far
        and near < item.s_to
    ]
    tries = [wanted, first, last]
    for item in beside:
        tries += [item.s_to + GAP_M - own.s_from, item.s_from - GAP_M - own.s_to]
    for s in sorted(tries, key=lambda s: (abs(s - wanted), -s)):
        if abs(s - wanted) > within + TOLERANCE_M or not first - TOLERANCE_M <= s <= last + TOLERANCE_M:
            continue
        if all(
            s + own.s_from >= item.s_to + GAP_M - TOLERANCE_M
            or s + own.s_to <= item.s_from - GAP_M + TOLERANCE_M
            for item in beside
        ):
            return s
    return None


def _anchor(
    context: Context, platform: PlatformRange, shape: RoleShape, across: float, s: float
) -> LrsAnchor:
    """The anchor whose origin lies on the platform's surface, `across` from its edge."""
    y, z = platform.side * (platform.edge + across), platform.height
    turn = 0.0 if platform.side == LEFT else math.pi
    if shape.follows != TRACK_PLANE:
        fr = frames(context.alignment(platform.design), np.array([s]))
        at = y * fr.left[0] + z * fr.up[0]
        heading = float(fr.heading[0])
        y, z = float(at[1] * math.cos(heading) - at[0] * math.sin(heading)), float(at[2])
    return LrsAnchor(platform.design, s, y, z, turn)
