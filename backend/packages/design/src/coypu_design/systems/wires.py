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

**Supports** stand level above the track centre: moved `y` across in plan, `z` above the top of rail. A wire
is one object per span, anchored at its first support and turned in plan to the next one (`heading_offset`),
with its plan length and rise as parameters, so the item's swept tube runs exactly from support to support.
"""

from __future__ import annotations

import bisect
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Final

import numpy as np

from coypu_design.systems import layout
from coypu_design.systems.engine import LEFT, Context, ObjectSpec, RuleRun, check_tracks, slot
from coypu_design.systems.layout import RuleError
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.geometry.horizontal import HorizontalAlignment
from coypu_kernel.lrs import frames
from coypu_model.anchor import LrsAnchor

TOLERANCE_M: Final = 1e-9
MAX_ITERATIONS: Final = 64
MAX_SUPPORTS: Final = 100_000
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


def march(alignment: Alignment, s_from: float, s_to: float, limits: SpanLimits) -> list[float]:
    """The support stations over `[s_from, s_to]`: each span the fixed point at the support it leaves, the
    last one cut at `s_to` and split or shortened so that no span is under `min_span`."""
    if s_to - s_from < limits.min_span:
        raise RuleError(
            layout.RANGE_TOO_SHORT,
            f"the range is {s_to - s_from:.3f} m long, shorter than the minimum span of {limits.min_span} m",
            length=s_to - s_from,
            limit=limits.min_span,
        )
    curvature = Curvature(alignment.horizontal)
    end = alignment.station_end
    stations = [float(s_from)]
    s = float(s_from)
    while True:
        span = span_at(curvature, s, limits, end)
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
    last = stations[-1] - stations[-2]
    if last >= limits.min_span or len(stations) < 3:
        return stations
    start = stations[-3]
    total = s_to - start

    def fits(a: float, b: float) -> bool:
        return b - a <= span_bound(curvature, a, b - a, limits, end) + TOLERANCE_M

    if total >= 2.0 * limits.min_span:
        middle = start + 0.5 * total
        if not fits(middle, s_to):
            middle = s_to - limits.min_span
        if fits(middle, s_to):
            return [*stations[:-2], middle, float(s_to)]
    elif fits(start, s_to):
        return [*stations[:-2], float(s_to)]
    raise RuleError(
        layout.SPAN_BELOW_MIN,
        f"the last spans before station {s_to:.3f} m cannot all be at least {limits.min_span} m",
        station=s_to,
        limit=limits.min_span,
    )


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


def supports(alignment: Alignment, stations: Sequence[float], y: Sequence[float], z: float) -> np.ndarray:
    """The support points (n, 3) in project coordinates: level above the track centre, `y` across in plan and
    `z` above the top of rail."""
    fr = frames(alignment, np.asarray(stations, dtype=np.float64))
    offsets = np.asarray(y, dtype=np.float64)
    out = fr.origin.copy()
    out[:, 0] -= offsets * np.sin(fr.heading)
    out[:, 1] += offsets * np.cos(fr.heading)
    out[:, 2] += z
    return out


@dataclass(frozen=True)
class Chord:
    """A wire between two supports: anchored at the first, turned in plan to the second."""

    anchor: LrsAnchor
    length: float
    rise: float


def chords(
    alignment: Alignment, design: str, stations: Sequence[float], y: Sequence[float], z: float
) -> list[Chord]:
    """The sag-free chord of each span, from support `i` to support `i + 1`."""
    points = supports(alignment, stations, y, z)
    heading = alignment.horizontal.heading(np.asarray(stations, dtype=np.float64))
    out: list[Chord] = []
    for index in range(len(stations) - 1):
        a, b = points[index], points[index + 1]
        de, dn = float(b[0] - a[0]), float(b[1] - a[1])
        turn = math.atan2(dn, de) - float(heading[index])
        turn = math.atan2(math.sin(turn), math.cos(turn))
        anchor = LrsAnchor(design, float(stations[index]), float(y[index]), z, turn)
        out.append(Chord(anchor, math.hypot(de, dn), float(b[2] - a[2])))
    return out


def overhead(
    context: Context, support_role: str, support_offset: float, wires: Sequence[tuple[str, float]]
) -> RuleRun:
    """Supports and wires along each track range (catenary and trolleybus): the supports by the span rule on
    the rule's side, `support_offset` from the track centre, and one wire per span for each `(suffix, dy)`,
    `dy` across from the staggered line. The k of `<role>@<design>:<k>` counts along each design."""
    check_tracks(context)
    rule, spec = context.rule, context.inputs.spec
    limits = SpanLimits.of(context.limits)
    height = context.parameters["contact_height"]
    turn = 0.0 if spec.side == LEFT else math.pi
    slots: dict[str, ObjectSpec] = {}
    counts: dict[str, int] = {}
    ordered = sorted(spec.tracks, key=lambda track: (spec.designs().index(track.design), track.s_from))
    for track in ordered:
        alignment = context.alignment(track.design)
        stations = march(alignment, track.s_from, track.s_to, limits)
        offsets = staggers(alignment, stations, limits.stagger)
        first = counts.get(track.design, 0)
        for index, s in enumerate(stations):
            anchor = LrsAnchor(track.design, s, spec.side * support_offset, 0.0, turn)
            key = slot(support_role, track.design, first + index)
            slots[key] = ObjectSpec(support_role, rule.places[support_role], anchor)
        for suffix, dy in wires:
            spans = chords(alignment, track.design, stations, [y + dy for y in offsets], height)
            for index, chord in enumerate(spans):
                parts: tuple[object, ...] = (first + index,) if not suffix else (first + index, suffix)
                key = slot("wire", track.design, *parts)
                parameters = (("length", chord.length), ("rise", chord.rise))
                slots[key] = ObjectSpec("wire", rule.places["wire"], chord.anchor, parameters)
        counts[track.design] = first + len(stations)
    return RuleRun(slots)
