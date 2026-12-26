"""Overhead wires (T-197): the span march along a track, the support points and each span's sag-free chord.

**The span bound.** A wire is a straight chord between two supports. On a curve of radius R the track bows
away from the chord by the versine `L²/(8R)` at mid-span, so a span `L` keeps the wire's lateral offset within
`max_offset` when `L ≤ sqrt(8·R·(max_offset − stagger))`: the stagger at the supports and the versine share
the budget. On a straight the bound is `max_span`. R is the smallest radius met over the span, so the bound of
a span depends on its own length: the span at a support is the fixed point of `L = bound(s, L)`, iterated from
`max_span` until it changes by at most 1e-9 (the largest span that meets its own bound).

**The march** starts at the range's first station and steps by that span. The last span is cut at the range's
end; when it is shorter than `min_span`, the last two spans are split evenly, or the last one is set to
`min_span` when the even split would break the bound. A range shorter than `min_span` is refused.

**Stagger** alternates ±stagger at successive supports on a straight; at a support on a curve it lies to the
outside of the curve.

**Cant (T-309).** A current collector leans with its vehicle, so the stagger and the contact height are
measured in the canted track plane: across it and square to it. At 150 mm of cant the middle of a collector
5.5 m above the rails stands 0.55 m to the inside of the curve. `leaned` gives the level offset and height of
that place.

**Supports** stand level above the track centre: moved `y` across in plan, `z` above the top of rail. A wire
is one object per span, anchored at its first support and turned in plan to the next one (`heading_offset`),
with its plan length and rise as parameters, so the item's swept tube runs exactly from support to support.

**Offsets per range and objects avoided (T-261).** A support stands at the spec's offset for the station range
that holds it (`RuleSpec.offsets`, the first range that holds it), else at the rule's, moved out behind a
platform and clear of the track where the pack asks it (`free_space`, T-304). With `avoid`, a support that the
march would put within `AVOID_MARGIN_M` of an obstacle on its track (a platform, by its station range and the
band across it) is moved: back to the obstacle's start less the margin when the span it leaves stays at least
`min_span`, else forward past its end plus the margin when the span stays within its bound. Each move is
reported (`rule.mast_moved {design, from, to}`); a support that neither move frees is refused with
`rule.mast_blocked {design, station}`. An obstacle longer than a span cannot be spanned: its masts take an
offset beyond its edge instead. A support passes its definition the rule's `contact_height`, `system_height`,
its own `stagger`, its `mast_offset` and the `wire_offset` from it to the wire, those that the definition
declares.

**Messenger (T-300).** A catenary rule that places a `messenger` gets one more object per span, on the contact
wire's anchor, with the span's length and rise and the rule's `system_height`: `messenger@<design>:<k>`.

**Structures and the clearance (T-264).** The obstacles include the structures on the track, and the spec's
`clearance` takes the place of `AVOID_MARGIN_M` when it is set.
"""

from __future__ import annotations

import bisect
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Final

import numpy as np

from coypu_design.systems import layout
from coypu_design.systems.engine import (
    LEFT,
    Context,
    NotPlaced,
    ObjectSpec,
    RuleRun,
    RuleSpec,
    check_tracks,
    slot,
)
from coypu_design.systems.free_space import support_offsets
from coypu_design.systems.layout import RuleError
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.geometry.horizontal import HorizontalAlignment
from coypu_kernel.lrs import frames
from coypu_model.anchor import LrsAnchor

TOLERANCE_M: Final = 1e-9
AVOID_MARGIN_M: Final = 1.0
"""How far a support keeps from an obstacle, along the track and across it."""
MAX_ITERATIONS: Final = 64
MAX_SUPPORTS: Final = 100_000
MESSENGER: Final = "messenger"
CONSTANT_KINDS: Final = frozenset({"line", "arc"})


@dataclass(frozen=True)
class SpanLimits:
    """The catenary group of a rule pack, in metres."""

    stagger: float
    max_offset: float
    max_span: float
    min_span: float

    @classmethod
    def of(cls, limits: Mapping[str, float]) -> SpanLimits:
        found = cls(
            limits[layout.STAGGER],
            limits[layout.MAX_OFFSET],
            limits[layout.MAX_SPAN],
            limits[layout.MIN_SPAN],
        )
        if not found.max_offset > found.stagger:
            raise RuleError(
                layout.LIMITS_INCONSISTENT,
                f"{layout.MAX_OFFSET} ({found.max_offset} m) must exceed "
                f"{layout.STAGGER} ({found.stagger} m)",
                limit=layout.MAX_OFFSET,
            )
        if not 0.0 < found.min_span <= found.max_span:
            raise RuleError(
                layout.LIMITS_INCONSISTENT,
                f"{layout.MIN_SPAN} must be positive and at most {layout.MAX_SPAN}",
                limit=layout.MIN_SPAN,
            )
        return found


class Curvature:
    """The largest |κ| over a station window, exactly: an element whose curvature is constant (a straight or
    an arc) gives its own, and a transition, whose curvature is monotone along it, gives the larger of its two
    ends inside the window (a clothoid's curvature is linear in its length)."""

    def __init__(self, horizontal: HorizontalAlignment) -> None:
        self.horizontal = horizontal
        self.bounds = [float(value) for value in horizontal.stations]
        self.inner = self.bounds[1:-1]
        self.scale = [float(value) for value in horizontal.station_scale]
        self.kinds = [segment.kind for segment in horizontal.segments]
        self.ends = [
            (float(segment.curvature_start), float(segment.curvature_end)) for segment in horizontal.segments
        ]
        self.whole = [max(abs(a), abs(b)) for a, b in self.ends]

    def _at(self, index: int, s: float) -> float:
        segment = self.horizontal.segments[index]
        local = (s - self.bounds[index]) * self.scale[index]
        if self.kinds[index] == "clothoid":
            return abs(float(segment.curvature_start) + float(segment.curvature_rate) * local)
        return abs(float(np.asarray(segment.curvature(np.array([local])))[0]))

    def max_abs(self, a: float, b: float) -> float:
        first = bisect.bisect_right(self.inner, a)
        last = bisect.bisect_left(self.inner, b)
        best = 0.0
        for index in range(first, last + 1):
            lo, hi = max(a, self.bounds[index]), min(b, self.bounds[index + 1])
            whole = lo <= self.bounds[index] and hi >= self.bounds[index + 1]
            if self.kinds[index] in CONSTANT_KINDS or whole:
                best = max(best, self.whole[index])
            else:
                best = max(best, self._at(index, lo), self._at(index, hi))
        return best


def span_bound(curvature: Curvature, s: float, length: float, limits: SpanLimits, end: float) -> float:
    """The longest span the window `[s, s + length]` allows: `max_span`, or less on a curve."""
    kappa = curvature.max_abs(s, min(s + length, end))
    if kappa == 0.0:
        return limits.max_span
    return min(limits.max_span, math.sqrt(8.0 * (limits.max_offset - limits.stagger) / kappa))


def span_at(curvature: Curvature, s: float, limits: SpanLimits, end: float) -> float:
    """The fixed point of `L = bound(s, L)` from `max_span`: the largest span that meets its own bound. The
    iteration stops when the span changes by at most 1e-9 and keeps the shorter of its last two values; one
    that does not settle (a window that meets a jump of curvature) is finished by bisection."""
    current = limits.max_span
    for _ in range(MAX_ITERATIONS):
        following = span_bound(curvature, s, current, limits, end)
        if abs(following - current) <= TOLERANCE_M:
            return min(current, following)
        current = following
    low = span_bound(curvature, s, limits.max_span, limits, end)
    high = limits.max_span
    while high - low > TOLERANCE_M:
        middle = 0.5 * (low + high)
        if middle <= span_bound(curvature, s, middle, limits, end):
            low = middle
        else:
            high = middle
    return low


Blocked = Callable[[float], "tuple[float, float] | None"]
"""The station window an obstacle blocks around a support at `s`, or None when `s` is free."""


@dataclass(frozen=True)
class Move:
    """A support the march moved off an obstacle: its index among the supports, and where it was and is."""

    index: int
    s_from: float
    s_to: float


def march(
    alignment: Alignment,
    s_from: float,
    s_to: float,
    limits: SpanLimits,
    blocked: Blocked | None = None,
    moves: list[Move] | None = None,
) -> list[float]:
    """The support stations over `[s_from, s_to]`: each span the fixed point at the support it leaves, the
    last one cut at `s_to` and split or shortened so that no span is under `min_span`. With `blocked`, a
    support the march puts in an obstacle is moved off it, and the move appended to `moves`."""
    if s_to - s_from < limits.min_span:
        raise RuleError(
            layout.RANGE_TOO_SHORT,
            f"the range is {s_to - s_from:.3f} m long, shorter than the minimum span of {limits.min_span} m",
            length=s_to - s_from,
            limit=limits.min_span,
        )
    curvature = Curvature(alignment.horizontal)
    end = alignment.station_end
    first = float(s_from)
    window = None if blocked is None else blocked(first)
    if window is not None:
        first = window[1]
        if s_to - first < limits.min_span or blocked(first) is not None:  # type: ignore[misc]
            raise _blocked(float(s_from))
        _moved(moves, 0, s_from, first)
    stations = [first]
    s = first
    while True:
        span = span_at(curvature, s, limits, end)
        if s + span >= s_to:
            stations.append(float(s_to))
            break
        if blocked is not None:
            target = s + span
            window = blocked(target)
            if window is not None:
                moved = _avoided(curvature, s, target, window, s_to, limits, blocked, end)
                _moved(moves, len(stations), target, moved)
                span = moved - s
                if s + span >= s_to:
                    stations.append(float(s_to))
                    break
        if span < limits.min_span:
            raise RuleError(
                layout.SPAN_BELOW_MIN,
                f"at station {s:.3f} m the curve allows a span of {span:.3f} m, under the minimum of "
                f"{limits.min_span} m",
                station=s,
                span=span,
                limit=limits.min_span,
            )
        s = s + span
        stations.append(s)
        if len(stations) > MAX_SUPPORTS:
            raise RuleError(
                layout.INPUTS, f"a rule places at most {MAX_SUPPORTS} supports", limit=MAX_SUPPORTS
            )
    if blocked is not None:
        window = blocked(float(s_to))
        if window is not None:
            back = window[0]
            if back - stations[-2] < limits.min_span - TOLERANCE_M or blocked(back) is not None:
                raise _blocked(float(s_to))
            _moved(moves, len(stations) - 1, float(s_to), back)
            stations[-1] = back
            return stations
    last = stations[-1] - stations[-2]
    if last >= limits.min_span or len(stations) < 3:
        return stations
    start = stations[-3]
    total = s_to - start

    def fits(a: float, b: float) -> bool:
        return b - a <= span_bound(curvature, a, b - a, limits, end) + TOLERANCE_M

    def free(at: float) -> bool:
        return blocked is None or blocked(at) is None

    if total >= 2.0 * limits.min_span:
        middle = start + 0.5 * total
        if not fits(middle, s_to):
            middle = s_to - limits.min_span
        if fits(middle, s_to) and free(middle):
            _forget(moves, len(stations) - 2)
            return [*stations[:-2], middle, float(s_to)]
    elif fits(start, s_to):
        _forget(moves, len(stations) - 2)
        return [*stations[:-2], float(s_to)]
    raise RuleError(
        layout.SPAN_BELOW_MIN,
        f"the last spans before station {s_to:.3f} m cannot all be at least {limits.min_span} m",
        station=s_to,
        limit=limits.min_span,
    )


def _blocked(station: float) -> RuleError:
    return RuleError(
        layout.MAST_BLOCKED,
        f"the support at station {station:.3f} m stands in an object, and no move within the span rule "
        "frees it",
        station=station,
    )


def _forget(moves: list[Move] | None, index: int) -> None:
    """Drop the moves of the supports from `index` on: the end's split placed them again."""
    if moves:
        moves[:] = [move for move in moves if move.index < index]


def _moved(moves: list[Move] | None, index: int, was: float, now: float) -> None:
    if moves is not None:
        moves.append(Move(index, float(was), float(now)))


def _avoided(
    curvature: Curvature,
    s: float,
    target: float,
    window: tuple[float, float],
    s_to: float,
    limits: SpanLimits,
    blocked: Blocked,
    end: float,
) -> float:
    """Where a support blocked at `target` goes: back to the window's start when the span from `s` stays at
    least `min_span`, else forward past its end when the span stays within its bound (or reaches `s_to`)."""
    back = window[0]
    if back - s >= limits.min_span - TOLERANCE_M and blocked(back) is None:
        return back
    ahead = window[1]
    for _ in range(8):
        if ahead >= s_to:
            return float(s_to)
        if ahead - s > span_bound(curvature, s, ahead - s, limits, end) + TOLERANCE_M:
            break
        again = blocked(ahead)
        if again is None:
            return ahead
        ahead = again[1]
    raise _blocked(target)


def staggers(alignment: Alignment, stations: Sequence[float], stagger: float) -> list[float]:
    """The lateral offset of each support (left positive): ±stagger alternating on a straight, to the outside
    of the curve on a curve."""
    kappa = alignment.horizontal.curvature(np.asarray(stations, dtype=np.float64))
    out: list[float] = []
    previous = -stagger
    for value in kappa.tolist():
        offset = -math.copysign(stagger, value) if value != 0.0 else -previous
        out.append(offset)
        previous = offset
    return out


def leaned(
    alignment: Alignment, stations: Sequence[float], y: Sequence[float], z: float
) -> tuple[list[float], list[float]]:
    """The level offsets and heights of the places `y` across the canted track plane and `z` square to it, as
    a collector meets the wire: `y` and `z` themselves where there is no cant."""
    roll = frames(alignment, np.asarray(stations, dtype=np.float64)).roll
    offsets = np.asarray(y, dtype=np.float64)
    cos, sin = np.cos(roll), np.sin(roll)
    return (offsets * cos - z * sin).tolist(), (offsets * sin + z * cos).tolist()


def supports(
    alignment: Alignment, stations: Sequence[float], y: Sequence[float], z: float | Sequence[float]
) -> np.ndarray:
    """The support points (n, 3) in project coordinates: level above the track centre, `y` across in plan and
    `z` above the top of rail."""
    fr = frames(alignment, np.asarray(stations, dtype=np.float64))
    offsets = np.asarray(y, dtype=np.float64)
    out = fr.origin.copy()
    out[:, 0] -= offsets * np.sin(fr.heading)
    out[:, 1] += offsets * np.cos(fr.heading)
    out[:, 2] += np.asarray(z, dtype=np.float64)
    return out


@dataclass(frozen=True)
class Chord:
    """A wire between two supports: anchored at the first, turned in plan to the second."""

    anchor: LrsAnchor
    length: float
    rise: float


def chords(
    alignment: Alignment,
    design: str,
    stations: Sequence[float],
    y: Sequence[float],
    z: float | Sequence[float],
) -> list[Chord]:
    """The sag-free chord of each span, from support `i` to support `i + 1`."""
    heights = np.broadcast_to(np.asarray(z, dtype=np.float64), len(stations))
    points = supports(alignment, stations, y, heights)
    heading = alignment.horizontal.heading(np.asarray(stations, dtype=np.float64))
    out: list[Chord] = []
    for index in range(len(stations) - 1):
        a, b = points[index], points[index + 1]
        de, dn = float(b[0] - a[0]), float(b[1] - a[1])
        turn = math.atan2(dn, de) - float(heading[index])
        turn = math.atan2(math.sin(turn), math.cos(turn))
        anchor = LrsAnchor(design, float(stations[index]), float(y[index]), float(heights[index]), turn)
        out.append(Chord(anchor, math.hypot(de, dn), float(b[2] - a[2])))
    return out


def offset_at(spec: RuleSpec, design: str, s: float, default: float) -> float:
    """The support offset at station `s` of `design`: the first of the spec's ranges that holds it, else
    `default` (T-261)."""
    for item in spec.offsets:
        if item.design == design and item.s_from - TOLERANCE_M <= s <= item.s_to + TOLERANCE_M:
            return item.offset
    return default


def blocker(context: Context, design: str, ys: Callable[[float], Sequence[float]]) -> Blocked | None:
    """The obstacles of `design` as a `Blocked`, when the spec asks to avoid them: a support at `s` whose
    lateral positions `ys(s)` come within `AVOID_MARGIN_M` of an obstacle's band, inside its station range
    widened by the margin, is blocked over that widened range; the widened range's ends are free."""
    if not context.inputs.spec.avoid:
        return None
    mine = [item for item in context.inputs.obstacles if item.design == design]
    if not mine:
        return None
    clearance = context.inputs.spec.clearance
    margin = AVOID_MARGIN_M if clearance is None else float(clearance)

    def blocked(s: float) -> tuple[float, float] | None:
        for item in mine:
            lo, hi = item.s_from - margin, item.s_to + margin
            if not lo + TOLERANCE_M < s < hi - TOLERANCE_M:  # the widened range's ends are free
                continue
            y_lo, y_hi = min(item.y_from, item.y_to) - margin, max(item.y_from, item.y_to) + margin
            if any(y_lo <= y <= y_hi for y in ys(s)):
                return lo, hi
        return None

    return blocked


def moved_report(design: str, role: str, first: int, moves: Sequence[Move]) -> list[NotPlaced]:
    """Each move as a keyed report, `rule.mast_moved {design, from, to}`, under its support's slot key."""
    return [
        NotPlaced(
            slot(role, design, first + move.index),
            layout.MAST_MOVED,
            f"the support at {move.s_from:.3f} m on '{design}' stood in an object and was moved to "
            f"{move.s_to:.3f} m",
            {"design": design, "from": move.s_from, "to": move.s_to},
        )
        for move in moves
    ]


def support_parameters(
    context: Context, role: str, stagger: float, offset: float, height: float
) -> tuple[tuple[str, float], ...]:
    """What a support passes its definition (T-261): the height of its contact wire over the middle of the
    rails (`height`), the rule's system height, how far the ground lies below the rail (`ground_drop`), its
    stagger, its offset and `wire_offset`, how far the contact wire is from it across the track (T-300): those
    of them that the definition declares. One that takes no `wire_offset` and whose offset is not the rule
    file's own gets a `reach` longer or shorter by the difference, so its cantilever still ends over the track
    (T-304)."""
    values = {
        "contact_height": height,
        "stagger": stagger,
        "mast_offset": offset,
        "wire_offset": offset - context.inputs.spec.side * stagger,
    }
    for name in ("system_height", "ground_drop"):
        if name in context.parameters:
            values[name] = context.parameters[name]
    own = next((item.default for item in context.rule.parameters if item.name == "mast_offset"), offset)
    if role in context.inputs.reaches and abs(offset - own) > TOLERANCE_M:
        values["reach"] = context.inputs.reaches[role] + offset - own
    return context.passed(role, values)


def messengers(context: Context, design: str, first: int, spans: Sequence[Chord]) -> dict[str, ObjectSpec]:
    """The messenger wire over each contact wire of `design`, with its droppers, when the rule places one: at
    the contact wire's own anchor, so it stands over that wire at both supports (T-300)."""
    ref = context.rule.places.get(MESSENGER)
    if ref is None:
        return {}
    out: dict[str, ObjectSpec] = {}
    for index, chord in enumerate(spans):
        values = {"length": chord.length, "rise": chord.rise}
        if "system_height" in context.parameters:
            values["system_height"] = context.parameters["system_height"]
        parameters = context.passed(MESSENGER, values)
        out[slot(MESSENGER, design, first + index)] = ObjectSpec(MESSENGER, ref, chord.anchor, parameters)
    return out


def overhead(
    context: Context, support_role: str, support_offset: float, wires: Sequence[tuple[str, float]]
) -> RuleRun:
    """Supports and wires along each track range (catenary and trolleybus): the supports by the span rule on
    the rule's side, `support_offset` from the track centre (or the spec's offset for the range that holds
    the support), and one wire per span for each `(suffix, dy)`, `dy` across from the staggered line. The k of
    `<role>@<design>:<k>` counts along each design."""
    check_tracks(context)
    rule, spec = context.rule, context.inputs.spec
    limits = SpanLimits.of(context.limits)
    height = context.parameters["contact_height"]
    turn = 0.0 if spec.side == LEFT else math.pi
    slots: dict[str, ObjectSpec] = {}
    moved: list[NotPlaced] = []
    counts: dict[str, int] = {}
    ordered = sorted(spec.tracks, key=lambda track: (spec.designs().index(track.design), track.s_from))
    for track in ordered:
        alignment = context.alignment(track.design)
        design = track.design

        def ys(s: float, design: str = design) -> tuple[float]:
            return (spec.side * offset_at(spec, design, s, support_offset),)

        moves: list[Move] = []
        stations = march(alignment, track.s_from, track.s_to, limits, blocker(context, design, ys), moves)
        offsets = staggers(alignment, stations, limits.stagger)
        at_y, at_z = leaned(alignment, stations, offsets, height)
        own = support_offsets(context, support_role, design, stations, turn, support_offset)
        first = counts.get(design, 0)
        moved.extend(moved_report(design, support_role, first, moves))
        for index, s in enumerate(stations):
            offset = offset_at(spec, design, s, own[index])
            anchor = LrsAnchor(design, s, spec.side * offset, 0.0, turn)
            key = slot(support_role, design, first + index)
            parameters = support_parameters(context, support_role, at_y[index], offset, at_z[index])
            slots[key] = ObjectSpec(support_role, rule.places[support_role], anchor, parameters)
        for suffix, dy in wires:
            across, up = leaned(alignment, stations, [y + dy for y in offsets], height)
            spans = chords(alignment, design, stations, across, up)
            for index, chord in enumerate(spans):
                parts: tuple[object, ...] = (first + index,) if not suffix else (first + index, suffix)
                key = slot("wire", design, *parts)
                parameters = (("length", chord.length), ("rise", chord.rise))
                slots[key] = ObjectSpec("wire", rule.places["wire"], chord.anchor, parameters)
            if not suffix:
                slots.update(messengers(context, design, first, spans))
        counts[design] = first + len(stations)
    return RuleRun(slots, moved=moved)
