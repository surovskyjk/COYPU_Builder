"""Track spacing, the first check of the clearance-and-spacing family (ADR 0021 §2, D31).

A pair of tracks is checked when one is derived from the other, or when the two are designs of the same mode
whose centre lines come within the pack's `track_spacing.max_search_m` (10 m without it); a derived track is
checked against its reference at any distance. One track of the
pair is sampled: the derived one, else the one with the lower id. It is sampled every 5 m from the start of
each of its elements, at each of its key stations, and at each key station of the other track carried across.
At each sample the nearest point of the other track and the signed distance to it are found as T-178's
`cross_stations` finds them, a seed every 10 m refined by Newton's method, which stops once it has
converged. A sample counts when that point is the foot of a perpendicular (not an end of the other track)
within the search distance.

The spacing is the distance's size. A sample is below the limit when it is more than `TOLERANCE_M` (1 mm)
under `track_spacing.min` at the speed of the sampled track there. Each run of counted samples below the limit
gives one issue, from its first sample to its last, with the smallest spacing as its value.

**The tracks a junction joins (ADR 0021 §2, T-252).** A junction's generated leg is not paired with the tracks
the junction joins (the tracks of its extents), with its other legs, or with a design that continues from one
of its legs. A design that continues from a leg is paired with the junction's tracks, and is sampled itself:
its samples are compared only from where the spacing first reaches the limit, or stops growing, whichever
comes first. The spacing stops growing at the first sample, at least `GROWTH_STEP_M` past the one before it,
whose spacing grows by no more than `GROWTH_RATE` per metre since that one; the comparison starts at that one.
So a siding that runs on parallel too close is still an issue, from where it turns parallel. Such a pair is
measured whole, on a span too.

**A diamond's tracks (ADR 0021 §2, T-242).** A diamond is a junction whose family's kind is `diamond`: the
view carries each junction's kind on its extents (T-265). Its designs are those of its extents, leaving out a
leg another of them continues from: a crossing over the join of a leg and the design that continues from it
has an extent on each. The two designs are paired, sampled on the one that continues from a leg if only one
does, and compared only from where, going away from the crossing point on each side, the spacing reaches the
limit or stops growing, by the same walk as a leaving design's. The crossing point is the closest counted
sample inside the diamond's extent on the sampled track; the true crossing lies between it and a neighbour, so
it is left out and each walk starts at a neighbour. A leg that one of them continues from is paired with the
other, sampled on the leg, and is compared in the same way from the end where the design meets it, going along
the leg, past its closest sample inside the diamond's extent when it has one there. This is done only when the
design's own exclusion reaches that end, so the leg and the design are walked as one track.

On a span, the samples near the span are measured first, then more outwards while a run continues, so a run
crossing the span's ends gives the same issue as a full run.

A run given a memo (`Context.memo`, which the server keeps across runs) reuses what did not change (T-196):
the memo holds each pair's samples and the geometry they were measured on. Outside the elements an edit
changed, a track neither moves nor turns; only the stations after the change shift, by the change in length.
So the samples whose own element and whose foot's element are both unchanged are kept, re-keyed by that shift,
and only the samples between them, plus one beyond each end, are measured. The grid restarts at each element
so that a kept sample is where a full run samples. A run with a memo measures every sample it does not keep,
and leaves the pair's samples in the memo for the next run.
"""

from __future__ import annotations

import math
from collections.abc import Iterator, MutableMapping
from dataclasses import dataclass
from typing import Final

import numpy as np

from coypu_design.alignment.alignment_design import Evaluation
from coypu_design.checks import speed as speeds
from coypu_design.checks.issues import Issue
from coypu_design.checks.registry import Check, Context, register, view_continues, view_leg
from coypu_design.junctions.family import DIAMOND
from coypu_kernel.geometry.cant import CantProfile
from coypu_kernel.geometry.horizontal import HorizontalAlignment
from coypu_kernel.geometry.line import Line

FAMILY: Final = "clearance"
CHECK: Final = "track_spacing.min"
SEARCH: Final = "track_spacing.max_search_m"
DEFAULT_SEARCH_M: Final = 10.0
SAMPLE_M: Final = 5.0
TOLERANCE_M: Final = 1e-3
FOOT_TOLERANCE_M: Final = 1e-3
CHUNK: Final = 256
BOX_SAMPLE_M: Final = 20.0
SEED_M: Final = 10.0  # the seeds of the projection, as `lrs.project_xy` places them
NEWTON_STEPS: Final = 12
CONVERGED_M: Final = 1e-9  # Newton's method stops once no foot moved this far in a step
REMEASURED_BEYOND: Final = 1  # samples beyond each end of the changed part that a reuse measures again
SAME_M: Final = 1e-9  # two stations or positions closer than this are the same
SAME_CANT_MM: Final = 1e-9
SAME_HEADING: Final = 1e-12  # rad
SAME_CURVATURE: Final = 1e-14  # 1/m
GROWTH_RATE: Final = 1e-3  # m per m: a spacing that grows by no more than this has stopped growing
GROWTH_STEP_M: Final = 0.5  # the least station step over which the growth is measured


def _box(ctx: Context, design_id: str, ev: Evaluation) -> tuple[float, float, float, float]:
    key = ("box", design_id)
    found = ctx.cache.get(key)
    if found is None:
        h = ev.alignment.horizontal
        stations = np.union1d(np.arange(h.stations[0], h.station_end, BOX_SAMPLE_M), h.stations)
        points = h.point(np.clip(stations, h.stations[0], h.station_end))
        found = (
            float(points[:, 0].min()),
            float(points[:, 1].min()),
            float(points[:, 0].max()),
            float(points[:, 1].max()),
        )
        ctx.cache[key] = found
    return found  # type: ignore[return-value]


def _near(a: tuple[float, float, float, float], b: tuple[float, float, float, float], gap: float) -> bool:
    return a[0] - gap <= b[2] and b[0] - gap <= a[2] and a[1] - gap <= b[3] and b[1] - gap <= a[3]


def sampled_side(ctx: Context, a: str, b: str) -> str:
    """Which track of a pair is sampled: the derived one, else the one that continues from a leg of a
    junction the other is a track of, else the one with the lower id."""
    if ctx.view.reference(a) == b:
        return a
    if ctx.view.reference(b) == a:
        return b
    if leaves(ctx, a, b):
        return a
    if leaves(ctx, b, a):
        return b
    if diamond(ctx, a, b) is not None:
        continues_a = view_continues(ctx.view, a) is not None
        if continues_a != (view_continues(ctx.view, b) is not None):
            return a if continues_a else b
        return min(a, b)
    if crossing_continuation(ctx, a, b) is not None:
        return a
    if crossing_continuation(ctx, b, a) is not None:
        return b
    return min(a, b)


def _junction_tracks(ctx: Context, junction: str) -> set[str]:
    """The tracks a junction joins: those of its extents."""
    return {extent.track for extent in ctx.junctions() if extent.id == junction}


def _joins(ctx: Context, leg: str, other: str) -> bool:
    """Whether `leg` is a junction's generated leg and `other` a track that junction joins, another of its
    legs, or a design that continues from one of its legs."""
    view = ctx.view
    junction = view_leg(view, leg)
    if junction is None:
        return False
    if other in _junction_tracks(ctx, junction) or view_leg(view, other) == junction:
        return True
    continued = view_continues(view, other)
    return continued is not None and view_leg(view, continued) == junction


def junction_joins(ctx: Context, a: str, b: str) -> bool:
    """Whether a junction joins the two designs, so they are not paired (T-252)."""
    return _joins(ctx, a, b) or _joins(ctx, b, a)


def leaves(ctx: Context, design_id: str, other: str) -> bool:
    """Whether `design_id` continues from a generated leg of a junction that `other` is a track of: it leaves
    `other` there."""
    leg = view_continues(ctx.view, design_id)
    junction = None if leg is None else view_leg(ctx.view, leg)
    return junction is not None and other in _junction_tracks(ctx, junction)


def _diamonds(ctx: Context) -> dict[frozenset[str], str]:
    """The diamonds, by each pair of designs one crosses: the junctions whose family's kind is `DIAMOND`
    (T-265), with the designs of their extents, leaving out a leg another of them continues from (a crossing
    over the join of a leg and the design that continues from it has an extent on each). Whatever the shape of
    its extents, a diamond is known by its kind."""
    key = ("spacing.diamonds",)
    found = ctx.cache.get(key)
    if found is None:
        view = ctx.view
        tracks: dict[str, set[str]] = {}
        for extent in ctx.junctions():
            if extent.kind == DIAMOND:
                tracks.setdefault(extent.id, set()).add(extent.track)
        found = {}
        for junction, on in sorted(tracks.items()):
            crossed = sorted(on - {view_continues(view, design_id) for design_id in on})
            for i, first in enumerate(crossed):
                for second in crossed[i + 1 :]:
                    found.setdefault(frozenset((first, second)), junction)
        ctx.cache[key] = found
    return found  # type: ignore[return-value]


def diamond(ctx: Context, a: str, b: str) -> str | None:
    """The diamond that crosses `a` with `b`, or None."""
    return _diamonds(ctx).get(frozenset((a, b)))


def _continuations(ctx: Context) -> dict[str, tuple[str, ...]]:
    """The designs that continue from each leg, by the leg's id."""
    key = ("spacing.continuations",)
    found = ctx.cache.get(key)
    if found is None:
        found = {}
        for design_id in ctx.view.design_ids():
            leg = view_continues(ctx.view, design_id)
            if leg is not None:
                found[leg] = (*found.get(leg, ()), design_id)
        ctx.cache[key] = found
    return found  # type: ignore[return-value]


def crossing_continuation(ctx: Context, leg: str, other: str) -> str | None:
    """The design that continues from generated leg `leg` and that a diamond crosses with `other`, or None."""
    if view_leg(ctx.view, leg) is None:
        return None
    for design_id in _continuations(ctx).get(leg, ()):
        if diamond(ctx, design_id, other) is not None:
            return design_id
    return None


def _ends(ev: Evaluation) -> np.ndarray:
    h = ev.alignment.horizontal
    return h.point(np.array([float(h.stations[0]), float(h.station_end)]))


def _meets_at(ctx: Context, leg: str, design_id: str) -> tuple[bool, bool]:
    """Where `design_id` meets the leg it continues from, as the nearest pair of their ends: whether at the
    leg's end (else its start), and at the design's start (else its end)."""
    leg_ev, design_ev = ctx.view.evaluation(leg), ctx.view.evaluation(design_id)
    assert leg_ev is not None and design_ev is not None
    gaps = np.linalg.norm(_ends(leg_ev)[:, None, :] - _ends(design_ev)[None, :, :], axis=2)
    i, j = np.unravel_index(int(np.argmin(gaps)), gaps.shape)
    return bool(i == 1), bool(j == 0)


def _chain_open(ctx: Context, leg: str, design_id: str, other: str) -> bool:
    """Whether the exclusion of the diamond pair (`design_id`, `other`) reaches the end where `design_id`
    meets `leg`, so the leg's own exclusion goes on from there. False when the pair is sampled on `other`."""
    key = ("spacing.chain", design_id, other)
    found = ctx.cache.get(key)
    if found is None:
        found = False
        if sampled_side(ctx, design_id, other) == design_id:
            pair = _Pair(ctx, design_id, other)
            pair.measure_all()
            compared = pair.compared()
            at_start = _meets_at(ctx, leg, design_id)[1]
            found = not bool(compared[0] if at_start else compared[-1])
        ctx.cache[key] = found
    return found  # type: ignore[return-value]


def search_distance(ctx: Context, mode: str) -> float:
    pack = ctx.pack(mode)
    found = None if pack is None else pack.limit(SEARCH, mode, None)
    return DEFAULT_SEARCH_M if found is None else found


def partners(ctx: Context, design_id: str) -> list[str]:
    """The tracks paired with `design_id` that it samples, by id."""
    view = ctx.view
    ev = view.evaluation(design_id)
    if ev is None:
        return []
    mode = view.mode(design_id)
    gap = search_distance(ctx, mode)
    found: list[str] = []
    for other in view.design_ids():
        if other == design_id or view.mode(other) != mode:
            continue
        other_ev = view.evaluation(other)
        if other_ev is None or sampled_side(ctx, design_id, other) != design_id:
            continue
        if junction_joins(ctx, design_id, other):
            continue
        linked = view.reference(design_id) == other
        if linked or _near(_box(ctx, design_id, ev), _box(ctx, other, other_ev), gap):
            found.append(other)
    return found


@dataclass
class _Samples:
    """The samples of one pair and what has been measured of them. `feet` is each sample's station on the
    other track."""

    stations: np.ndarray
    spacing: np.ndarray
    counted: np.ndarray
    limit: np.ndarray
    measured: np.ndarray
    feet: np.ndarray


@dataclass(frozen=True)
class PairMemo:
    """A pair's samples, every one measured, with what they were measured on: the two tracks' geometry, the
    sampled track's cant, and the inputs of its limits."""

    sampled: HorizontalAlignment
    other: HorizontalAlignment
    cant: CantProfile
    inputs: tuple
    stations: np.ndarray
    spacing: np.ndarray
    counted: np.ndarray
    limit: np.ndarray
    feet: np.ndarray


type Memo = MutableMapping[tuple[str, str], PairMemo]


def _element_grid(h: HorizontalAlignment, lo: float = -math.inf, hi: float = math.inf) -> np.ndarray:
    """Every 5 m from the start of each element, with each element's start, within [lo, hi]."""
    bounds = h.stations
    parts = []
    for a, b in zip(bounds[:-1], bounds[1:], strict=True):
        if b < lo or a > hi:
            continue
        parts.append(a + SAMPLE_M * np.arange(int(math.ceil((b - a) / SAMPLE_M))))
    grid = np.concatenate(parts) if parts else np.empty(0)
    return grid[(grid >= lo) & (grid <= hi)]


def project(
    target: HorizontalAlignment, points: np.ndarray, lo: float, hi: float, seeds=None
) -> tuple[np.ndarray, np.ndarray]:
    """(station, signed offset) of each point's nearest point on `target`, left of it positive, as
    `lrs.project_xy` finds them: seeded by the nearest of the stations every 10 m of [lo, hi], refined by
    Newton's method until no foot moves by `CONVERGED_M`. `seeds` is the seed grid and its points when the
    caller holds them."""
    t0, t1 = float(target.stations[0]), float(target.station_end)
    q = np.atleast_2d(np.asarray(points, dtype=np.float64))
    if len(q) == 0:
        return np.empty(0), np.empty(0)
    if seeds is None:
        seeds = seed_grid(target, lo, hi)
    grid, pts = seeds
    s = np.empty(len(q))
    for start in range(0, len(q), CHUNK):
        part = q[start : start + CHUNK]
        d2 = ((part[:, None, :] - pts[None, :, :]) ** 2).sum(axis=2)
        s[start : start + CHUNK] = grid[np.argmin(d2, axis=1)]
    for _ in range(NEWTON_STEPS):
        p = target.point(s)
        th = target.heading(s)
        k = target.curvature(s)
        t = np.column_stack([np.cos(th), np.sin(th)])
        n = np.column_stack([-np.sin(th), np.cos(th)])
        diff = p - q
        f = (diff * t).sum(axis=1)
        fp = 1.0 + k * (diff * n).sum(axis=1)
        fp = np.where(np.abs(fp) < 1e-9, 1e-9, fp)
        moved = np.clip(s - f / fp, t0, t1)
        step = float(np.max(np.abs(moved - s)))
        s = moved
        if step < CONVERGED_M:
            break
    p = target.point(s)
    th = target.heading(s)
    n = np.column_stack([-np.sin(th), np.cos(th)])
    return s, ((q - p) * n).sum(axis=1)


def seed_grid(target: HorizontalAlignment, lo: float, hi: float) -> tuple[np.ndarray, np.ndarray]:
    """The projection's seeds on [lo, hi] of `target`, and their points."""
    t0, t1 = float(target.stations[0]), float(target.station_end)
    lo, hi = max(lo, t0), min(hi, t1)
    if hi < lo:
        lo, hi = t0, t1
    grid = np.clip(np.arange(lo, hi + SEED_M, SEED_M), lo, hi)
    return grid, target.point(grid)


def sample_stations(sampled: Evaluation, other: Evaluation) -> np.ndarray:
    """Every 5 m from the start of each element of the sampled track, its key stations, its end, and the
    other's key stations carried across."""
    h = sampled.alignment.horizontal
    start, end = float(h.stations[0]), float(h.station_end)
    target = other.alignment.horizontal
    across, _offsets = project(h, target.point(target.stations), start, end)
    stations = np.concatenate([_element_grid(h), h.stations, [end], across])
    return np.unique(np.clip(stations, start, end))


def _same_element(a, b) -> bool:
    """Whether two elements are the same to rounding: of one kind, with their positions and lengths within
    `SAME_M`, their headings within `SAME_HEADING` and their curvatures within `SAME_CURVATURE`. A derived
    track regenerated from its edited reference gives its unchanged elements back to rounding only."""
    if type(a) is not type(b):
        return False
    for name in a.__dataclass_fields__:
        x, y = getattr(a, name), getattr(b, name)
        if not isinstance(x, float):
            if x != y:
                return False
            continue
        if name.startswith("heading"):
            tolerance = SAME_HEADING
        elif name.startswith("curvature"):
            tolerance = SAME_CURVATURE
        else:
            tolerance = SAME_M
        if not abs(x - y) <= tolerance:
            return False
    return True


def _same_scale(old: HorizontalAlignment, new: HorizontalAlignment, i: int, j: int) -> bool:
    """Whether old element `i` and new element `j` map their stations alike, to `SAME_M` over the element."""
    return abs(float(old.station_scale[i] - new.station_scale[j])) * old.segments[i].length <= SAME_M


def _same_line(a, b, *, at_end: bool) -> bool:
    """Whether two lines lie on one another from their starts (or, `at_end`, back from their ends): of one
    heading, from one start (or to one end)."""
    if not (isinstance(a, Line) and isinstance(b, Line)):
        return False
    if abs(a.heading_start - b.heading_start) > SAME_HEADING:
        return False
    first, second = (a.end, b.end) if at_end else (a.start, b.start)
    return bool(np.all(np.abs(first - second) <= SAME_M))


def _common(old: HorizontalAlignment, new: HorizontalAlignment) -> tuple[float, float, float]:
    """Where `new` is `old`: the end of their common head, as a station of both, and the start of their common
    tail, as a station of `old`, with the shift that tail's stations took. The head is the leading elements
    that are the same and keep their stations; the tail is the trailing elements that are the same and shifted
    alike. A line that the edit only lengthened or shortened keeps its common part in the head or the tail."""
    old_segments, new_segments = old.segments, new.segments
    old_bounds, new_bounds = old.stations, new.stations
    count = min(len(old_segments), len(new_segments))
    head = 0
    while (
        head < count
        and _same_element(old_segments[head], new_segments[head])
        and abs(float(old_bounds[head + 1] - new_bounds[head + 1])) <= SAME_M
        and _same_scale(old, new, head, head)
    ):
        head += 1
    head_end = float(old_bounds[head]) if head else -math.inf
    if head < count and _same_line(old_segments[head], new_segments[head], at_end=False):
        common = min(old_bounds[head + 1] - old_bounds[head], new_bounds[head + 1] - new_bounds[head])
        head_end = float(old_bounds[head] + common)
    shift = float(new_bounds[-1] - old_bounds[-1])
    tail = 0
    while (
        tail < count - head
        and _same_element(old_segments[-1 - tail], new_segments[-1 - tail])
        and _same_scale(old, new, len(old_segments) - 1 - tail, len(new_segments) - 1 - tail)
        and abs(float(new_bounds[-2 - tail] - old_bounds[-2 - tail]) - shift) <= SAME_M
    ):
        tail += 1
    i, j = len(old_segments) - 1 - tail, len(new_segments) - 1 - tail
    tail_start = float(old_bounds[i + 1]) if tail else math.inf
    if (
        tail < count - head
        and _same_line(old_segments[i], new_segments[j], at_end=True)
        and abs(float(new_bounds[j + 1] - old_bounds[i + 1]) - shift) <= SAME_M
    ):
        common = min(old_bounds[i + 1] - old_bounds[i], new_bounds[j + 1] - new_bounds[j])
        tail_start = float(old_bounds[i + 1] - common)
    return head_end, tail_start, shift


def _rekeyed(
    stations: np.ndarray, head_end: float, tail_start: float, shift: float
) -> tuple[np.ndarray, np.ndarray]:
    """Which of `stations` (of the old track) lie where the track did not change, and their new stations."""
    in_head = stations <= head_end
    in_tail = stations >= tail_start
    return in_head | in_tail, np.where(in_tail & ~in_head, stations + shift, stations)


class _Pair:
    def __init__(self, ctx: Context, sampled_id: str, other_id: str) -> None:
        view = ctx.view
        self.ctx = ctx
        self.id = sampled_id
        self.other = other_id
        self.ev = view.evaluation(sampled_id)
        self.other_ev = view.evaluation(other_id)
        assert self.ev is not None and self.other_ev is not None
        self.mode = view.mode(sampled_id)
        linked = view.reference(sampled_id) == other_id
        self.search = math.inf if linked else search_distance(ctx, self.mode)
        self.line_speed = view.line_speed_kmh(sampled_id)
        self.leaves = leaves(ctx, sampled_id, other_id)
        self.diamond = None if self.leaves else diamond(ctx, sampled_id, other_id)
        self.continuation = (
            None if self.leaves or self.diamond else crossing_continuation(ctx, sampled_id, other_id)
        )
        # every sample is measured before the compared ones are known
        self.exempt = self.leaves or self.diamond is not None or self.continuation is not None
        self._compared: np.ndarray | None = None
        pack = ctx.pack(self.mode)
        self.inputs = (
            self.mode,
            self.search,
            self.line_speed,
            self.ev.design.base_mm,
            None if pack is None else (pack.hash, tuple(sorted(pack.replaced.items()))),
        )
        self._seeds = None
        # where a reuse seeds the projection of its new samples
        self._window: tuple[float, float] | None = None
        self.measured_count = 0  # how many samples this run measured (the tests read it)
        held = None if ctx.memo is None else ctx.memo.get((sampled_id, other_id))
        if held is None or held.inputs != self.inputs or not self._reuse(held):
            stations = sample_stations(self.ev, self.other_ev)
            n = len(stations)
            self.samples = _Samples(
                stations,
                np.full(n, np.nan),
                np.zeros(n, bool),
                np.full(n, np.nan),
                np.zeros(n, bool),
                np.full(n, np.nan),
            )

    def _reuse(self, held: PairMemo) -> bool:
        """Takes the samples of `held` where neither track changed, re-keyed, and the new samples between
        them, unmeasured. False when nothing can be kept."""
        h = self.ev.alignment.horizontal
        target = self.other_ev.alignment.horizontal
        head_end, tail_start, shift = _common(held.sampled, h)
        other_head, other_tail, other_shift = _common(held.other, target)
        same_place, stations = _rekeyed(held.stations, head_end, tail_start, shift)
        foot_same, feet = _rekeyed(held.feet, other_head, other_tail, other_shift)
        cant_now = self.ev.alignment.cant.cant(np.clip(stations, h.stations[0], h.station_end))
        same_cant = np.abs(cant_now - held.cant.cant(held.stations)) <= SAME_CANT_MM
        keep = same_place & foot_same & same_cant
        changed = np.flatnonzero(~keep)
        if changed.size == 0:
            first, last = len(keep), len(keep) - 1
        else:
            first = max(0, int(changed[0]) - REMEASURED_BEYOND)
            last = min(len(keep) - 1, int(changed[-1]) + REMEASURED_BEYOND)
        if first == 0 and last == len(keep) - 1:
            return False
        lo = stations[first - 1] if first > 0 else -math.inf
        hi = stations[last + 1] if last + 1 < len(keep) else math.inf
        start, end = float(h.stations[0]), float(h.station_end)
        window_lo = feet[first - 1] if first > 0 else -math.inf
        window_hi = feet[last + 1] if last + 1 < len(keep) else math.inf
        keys = target.stations[
            (target.stations > window_lo - SEED_M) & (target.stations < window_hi + SEED_M)
        ]
        across, _offsets = (
            project(h, target.point(keys), lo - SEED_M, hi + SEED_M) if keys.size else (np.empty(0), None)
        )
        fresh = np.concatenate([_element_grid(h, lo, hi), h.stations, [end], across])
        fresh = np.unique(np.clip(fresh, start, end))
        fresh = fresh[(fresh > lo + SAME_M) & (fresh < hi - SAME_M)]
        head = slice(0, first)
        tail = slice(last + 1, len(keep))
        n = len(fresh)

        def joined(values: np.ndarray, filler) -> np.ndarray:
            return np.concatenate([values[head], np.full(n, filler, dtype=values.dtype), values[tail]])

        self.samples = _Samples(
            joined(stations, np.nan),
            joined(held.spacing, np.nan),
            joined(held.counted, False),
            joined(held.limit, np.nan),
            joined(np.ones(len(keep), bool), False),
            joined(feet, np.nan),
        )
        self.samples.stations[first : first + n] = fresh
        self._window = (window_lo - SEED_M, window_hi + SEED_M)
        return True

    def measure(self, lo: int, hi: int) -> None:
        """Measure the samples [lo, hi), in chunks, between checkpoints."""
        samples = self.samples
        for start in range(lo, hi, CHUNK):
            stop = min(hi, start + CHUNK)
            todo = np.flatnonzero(~samples.measured[start:stop]) + start
            if todo.size == 0:
                continue
            self.ctx.checkpoint()
            self._measure(todo)

    def _measure(self, index: np.ndarray) -> None:
        samples = self.samples
        h = self.ev.alignment.horizontal
        target = self.other_ev.alignment.horizontal
        s = samples.stations[index]
        window = self._window
        if window is not None:
            feet, offsets = project(target, h.point(s), window[0], window[1])
        else:
            if self._seeds is None:
                self._seeds = seed_grid(target, -math.inf, math.inf)
            feet, offsets = project(target, h.point(s), -math.inf, math.inf, self._seeds)
        here = h.point(s)
        there = target.point(feet)
        heading = target.heading(feet)
        along = (here[:, 0] - there[:, 0]) * np.cos(heading) + (here[:, 1] - there[:, 1]) * np.sin(heading)
        spacing = np.abs(offsets)
        samples.spacing[index] = spacing
        samples.counted[index] = (np.abs(along) <= FOOT_TOLERANCE_M) & (spacing <= self.search)
        samples.limit[index] = self._limits(s)
        samples.feet[index] = feet
        samples.measured[index] = True
        self.measured_count += len(index)

    def _limits(self, s: np.ndarray) -> np.ndarray:
        pack = self.ctx.pack(self.mode)
        assert pack is not None
        if self.line_speed is not None:
            band_speeds = np.full(len(s), self.line_speed)
        else:
            alignment = self.ev.alignment
            band_speeds = speeds.station_speeds(
                pack,
                self.mode,
                alignment.horizontal.curvature(s),
                alignment.cant.cant(s),
                self.ev.design.base_mm,
            )
        known, inverse = np.unique(band_speeds, return_inverse=True)
        values = np.empty(len(known))
        for i, speed in enumerate(known):
            value = pack.limit(CHECK, self.mode, None if math.isnan(speed) else float(speed))
            values[i] = math.nan if value is None else value
        return values[inverse.reshape(-1)]

    def _rule_at(self, s: float) -> str:
        """The key of the pack entry the limit at station `s` comes from (T-266), as `_limits` chose it."""
        pack = self.ctx.pack(self.mode)
        if pack is None:
            return ""
        if self.line_speed is not None:
            speed = float(self.line_speed)
        else:
            alignment = self.ev.alignment
            at = np.array([s], dtype=np.float64)
            speed = float(
                speeds.station_speeds(
                    pack,
                    self.mode,
                    alignment.horizontal.curvature(at),
                    alignment.cant.cant(at),
                    self.ev.design.base_mm,
                )[0]
            )
        return pack.limit_key(CHECK, self.mode, None if math.isnan(speed) else speed)

    def measure_all(self) -> None:
        """Measure every sample not yet measured, and leave the pair's samples in the memo. The new samples of
        a reuse lie together and are measured at once."""
        if self._window is not None:
            self.ctx.checkpoint()
            todo = np.flatnonzero(~self.samples.measured)
            if todo.size:
                self._measure(todo)
        self.measure(0, len(self.samples.stations))
        memo = self.ctx.memo
        if memo is None:
            return
        samples = self.samples
        memo[(self.id, self.other)] = PairMemo(
            self.ev.alignment.horizontal,
            self.other_ev.alignment.horizontal,
            self.ev.alignment.cant,
            self.inputs,
            samples.stations.copy(),
            samples.spacing.copy(),
            samples.counted.copy(),
            samples.limit.copy(),
            samples.feet.copy(),
        )

    def compared(self) -> np.ndarray:
        """Which samples are compared: every one, but where the pair leaves a junction or crosses at a diamond
        (every sample is measured then), those before the spacing reaches the limit or stops growing."""
        if self._compared is None:
            n = len(self.samples.stations)
            compared = np.ones(n, bool)
            if self.leaves:
                compared[_excluded(self.samples, np.arange(n))] = False
            elif self.diamond is not None:
                anchor = self._crossing(self.diamond)
                compared[anchor] = False
                compared[_excluded(self.samples, np.arange(anchor + 1, n))] = False
                compared[_excluded(self.samples, np.arange(anchor - 1, -1, -1))] = False
            elif self.continuation is not None and _chain_open(
                self.ctx, self.id, self.continuation, self.other
            ):
                at_end = _meets_at(self.ctx, self.id, self.continuation)[0]
                order = np.arange(n - 1, -1, -1) if at_end else np.arange(n)
                junction = diamond(self.ctx, self.continuation, self.other)
                closest = None if junction is None else self._closest_inside(junction)
                first = 0 if closest is None else int(np.flatnonzero(order == closest)[0])
                compared[order[: first + 1]] = False
                compared[_excluded(self.samples, order[first + 1 :])] = False
            self._compared = compared
        return self._compared

    def _closest_inside(self, junction: str) -> int | None:
        """The closest counted sample inside the junction's extent on the sampled track, or None."""
        samples = self.samples
        extent = next((e for e in self.ctx.junctions() if e.id == junction and e.track == self.id), None)
        if extent is None:
            return None
        stations = samples.stations
        inside = np.flatnonzero((stations >= extent.s_from) & (stations <= extent.s_to) & samples.counted)
        return int(inside[np.argmin(samples.spacing[inside])]) if inside.size else None

    def _crossing(self, junction: str) -> int:
        """The sample at a diamond's crossing point: the closest counted one inside its extent on the sampled
        track, else the one nearest the extent's middle. The true crossing lies between it and a neighbour, so
        the walks away from it start at its neighbours."""
        found = self._closest_inside(junction)
        if found is not None:
            return found
        extent = next(e for e in self.ctx.junctions() if e.id == junction and e.track == self.id)
        return int(np.argmin(np.abs(self.samples.stations - 0.5 * (extent.s_from + extent.s_to))))

    def below(self, i: int) -> bool:
        samples = self.samples
        return bool(
            self.compared()[i]
            and samples.counted[i]
            and not math.isnan(samples.limit[i])
            and samples.spacing[i] < samples.limit[i] - TOLERANCE_M
        )

    def regions(self, intervals: list[tuple[float, float]] | None) -> list[tuple[int, int]]:
        """The sample index ranges [lo, hi) to measure: everything for a full run; around each interval, then
        outwards while a run continues, on a span."""
        n = len(self.samples.stations)
        if intervals is None:
            self.measure(0, n)
            return [(0, n)]
        stations = self.samples.stations
        found: list[tuple[int, int]] = []
        for a, b in intervals:
            lo = max(0, int(np.searchsorted(stations, a, side="right")) - 1)
            hi = min(n, int(np.searchsorted(stations, b, side="left")) + 1)
            self.measure(lo, hi)
            step = 64
            while lo > 0 and self.below(lo):
                new = max(0, lo - step)
                self.measure(new, lo)
                lo = self._first_run_start(new, lo)
                step *= 2
            while hi < n and self.below(hi - 1):
                new = min(n, hi + step)
                self.measure(hi, new)
                hi = self._last_run_end(hi, new)
                step *= 2
            found.append((lo, hi))
        return _merged(found)

    def _first_run_start(self, new: int, lo: int) -> int:
        """The sample before the run that reaches `lo` starts, or `new` when the run continues to it."""
        i = lo
        while i > new and self.below(i - 1):
            i -= 1
        return i - 1 if i > new else new

    def _last_run_end(self, hi: int, new: int) -> int:
        """The end (exclusive) just past the first sample after the run that reaches `hi`, or `new` when the
        run continues to it."""
        i = hi
        while i < new and self.below(i):
            i += 1
        return i + 1 if i < new else new

    def issues(self, lo: int, hi: int) -> Iterator[Issue]:
        samples = self.samples
        if np.any(samples.counted[lo:hi] & np.isnan(samples.limit[lo:hi])):
            self.ctx.not_checked(CHECK, CHECK)
        counted = samples.counted[lo:hi]
        limit = samples.limit[lo:hi]
        with np.errstate(invalid="ignore"):
            below = counted & ~np.isnan(limit) & (samples.spacing[lo:hi] < limit - TOLERANCE_M)
        below &= self.compared()[lo:hi]
        if self.ctx.record is not None:
            self._say(lo, hi)
        edges = np.diff(np.concatenate([[0], below.astype(np.int8), [0]]))
        for first, after in zip(np.flatnonzero(edges == 1), np.flatnonzero(edges == -1), strict=True):
            i, j = lo + int(first), lo + int(after) - 1
            worst = i + int(np.argmin(samples.spacing[i : j + 1]))
            yield Issue.make(
                CHECK,
                FAMILY,
                objects=tuple(sorted((self.id, self.other))),
                s_from=float(samples.stations[i]),
                s_to=float(samples.stations[j]),
                value=float(samples.spacing[worst]),
                limit=float(samples.limit[worst]),
                unit="m",
                args={"design": self.id, "other": self.other, "at": float(samples.stations[worst])},
                rule=self._rule_at(float(samples.stations[worst])),
            )

    def _say(self, lo: int, hi: int) -> None:
        """Say the least spacing compared against each limit in [lo, hi) (T-293)."""
        samples = self.samples
        held = samples.counted[lo:hi] & ~np.isnan(samples.limit[lo:hi]) & self.compared()[lo:hi]
        for limit in np.unique(samples.limit[lo:hi][held]):
            own = lo + np.flatnonzero(held & (samples.limit[lo:hi] == limit))
            i = own[int(np.argmin(samples.spacing[own]))]
            place = {"design": self.id, "s_from": samples.stations[i]}
            rule = self._rule_at(float(samples.stations[i]))
            self.ctx.measured(CHECK, rule, samples.spacing[i], limit, least=True, unit="m", **place)


def _compared_from(samples: _Samples, order: np.ndarray) -> int:
    """Walking the samples in `order`, away from where the two tracks meet: the position of the first one
    compared, where the spacing first reaches the limit, or the sample after which it stops growing;
    `len(order)` when neither happens."""
    previous: int | None = None
    for k, i in enumerate(order):
        spacing, limit = samples.spacing[i], samples.limit[i]
        if not samples.counted[i] or math.isnan(spacing) or math.isnan(limit):
            continue
        if spacing >= limit - TOLERANCE_M:
            return k
        if previous is not None:
            back = order[previous]
            step = abs(float(samples.stations[i] - samples.stations[back]))
            if step < GROWTH_STEP_M:
                continue
            if (spacing - samples.spacing[back]) / step <= GROWTH_RATE:
                return previous
        previous = k
    return len(order)


def _excluded(samples: _Samples, order: np.ndarray) -> np.ndarray:
    """The samples of `order` walked before the first compared one."""
    return order[: _compared_from(samples, order)]


def _merged(regions: list[tuple[int, int]]) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    for lo, hi in sorted(regions):
        if out and lo <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], hi))
        else:
            out.append((lo, hi))
    return out


def _spacing(ctx: Context, design_id: str) -> Iterator[Issue]:
    for other in partners(ctx, design_id):
        if not ctx.names(design_id, (design_id, other)):
            continue
        pair = _Pair(ctx, design_id, other)
        if ctx.memo is not None or pair.exempt:  # every sample is measured; the run keeps those in its span
            pair.measure_all()
            yield from pair.issues(0, len(pair.samples.stations))
            continue
        for lo, hi in pair.regions(ctx.intervals(design_id, (design_id, other))):
            yield from pair.issues(lo, hi)


SPACING = register(Check(CHECK, FAMILY, frozenset({"alignment_design"}), (CHECK,), True, _spacing))
