"""Track spacing, the first check of the clearance-and-spacing family (ADR 0021 §2, D31).

A pair of tracks is checked when one is derived from the other, or when the two are designs of the same mode
whose centre lines come within the pack's `track_spacing.max_search_m` (10 m without it); a derived track is
checked against its reference at any distance. One track of the
pair is sampled: the derived one, else the one with the lower id. It is sampled every 5 m from its start, at
each of its key stations, and at each key station of the other track carried across. At each sample T-178's
`cross_stations` gives the nearest point of the other track and the signed distance to it. A sample counts
when that point is the foot of a perpendicular (not an end of the other track) within the search distance.

The spacing is the distance's size. A sample is below the limit when it is more than `TOLERANCE_M` (1 mm)
under `track_spacing.min` at the speed of the sampled track there. Each run of counted samples below the limit
gives one issue, from its first sample to its last, with the smallest spacing as its value.

On a span, the samples near the span are measured first, then more outwards while a run continues, so a run
crossing the span's ends gives the same issue as a full run.
"""

from __future__ import annotations

import math
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Final

import numpy as np

from coypu_design.alignment.alignment_design import Evaluation
from coypu_design.alignment.parallel import cross_stations
from coypu_design.checks import speed as speeds
from coypu_design.checks.issues import Issue
from coypu_design.checks.registry import Check, Context, register

FAMILY: Final = "clearance"
CHECK: Final = "track_spacing.min"
SEARCH: Final = "track_spacing.max_search_m"
DEFAULT_SEARCH_M: Final = 10.0
SAMPLE_M: Final = 5.0
TOLERANCE_M: Final = 1e-3
FOOT_TOLERANCE_M: Final = 1e-3
CHUNK: Final = 256
BOX_SAMPLE_M: Final = 20.0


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
    """Which track of a pair is sampled: the derived one, else the one with the lower id."""
    if ctx.view.reference(a) == b:
        return a
    if ctx.view.reference(b) == a:
        return b
    return min(a, b)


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
    own = _box(ctx, design_id, ev)
    found: list[str] = []
    for other in view.design_ids():
        if other == design_id or view.mode(other) != mode:
            continue
        other_ev = view.evaluation(other)
        if other_ev is None or sampled_side(ctx, design_id, other) != design_id:
            continue
        linked = view.reference(design_id) == other
        if linked or _near(own, _box(ctx, other, other_ev), gap):
            found.append(other)
    return found


@dataclass
class _Samples:
    """The samples of one pair and what has been measured of them."""

    stations: np.ndarray
    spacing: np.ndarray
    counted: np.ndarray
    limit: np.ndarray
    measured: np.ndarray


def sample_stations(sampled: Evaluation, other: Evaluation) -> np.ndarray:
    """Every 5 m from the start of the sampled track, its key stations, and the other's carried across."""
    h = sampled.alignment.horizontal
    start, end = float(h.stations[0]), float(h.station_end)
    grid = start + SAMPLE_M * np.arange(int(math.floor((end - start) / SAMPLE_M)) + 1)
    across, _offsets = cross_stations(other.alignment.horizontal, h, other.alignment.horizontal.stations)
    stations = np.concatenate([grid, h.stations, [end], across])
    return np.unique(np.clip(stations, start, end))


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
        stations = sample_stations(self.ev, self.other_ev)
        n = len(stations)
        self.samples = _Samples(
            stations, np.full(n, np.nan), np.zeros(n, bool), np.full(n, np.nan), np.zeros(n, bool)
        )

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
        feet, offsets = cross_stations(h, target, s)
        here = h.point(s)
        there = target.point(feet)
        heading = target.heading(feet)
        along = (here[:, 0] - there[:, 0]) * np.cos(heading) + (here[:, 1] - there[:, 1]) * np.sin(heading)
        spacing = np.abs(offsets)
        samples.spacing[index] = spacing
        samples.counted[index] = (np.abs(along) <= FOOT_TOLERANCE_M) & (spacing <= self.search)
        samples.limit[index] = self._limits(s)
        samples.measured[index] = True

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
        out = np.empty(len(s))
        for i, speed in enumerate(band_speeds):
            value = pack.limit(CHECK, self.mode, None if math.isnan(speed) else float(speed))
            out[i] = math.nan if value is None else value
        return out

    def below(self, i: int) -> bool:
        samples = self.samples
        return bool(
            samples.counted[i]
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
        i = lo
        while i < hi:
            if not self.below(i):
                i += 1
                continue
            j = i
            while j + 1 < hi and self.below(j + 1):
                j += 1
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
            )
            i = j + 1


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
        intervals = ctx.intervals(design_id, (design_id, other))
        if intervals is not None and not intervals:
            continue
        pair = _Pair(ctx, design_id, other)
        for lo, hi in pair.regions(intervals):
            yield from pair.issues(lo, hi)


SPACING = register(Check(CHECK, FAMILY, frozenset({"alignment_design"}), (CHECK,), True, _spacing))
