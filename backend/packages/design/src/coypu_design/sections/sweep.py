"""The corridor sweep (T-179, contract 4): sections along an alignment, their volumes, and span rebuilds.

**Stations.** The sweep evaluates the section at every round displayed chainage of `spacing_m` (ADR 0015 §5:
chainage breaks map absolute metres to the displayed km of every label), and at every key station: the
horizontal element boundaries, the vertical curve ends and VPIs, the cant ramp ends, and the region
boundaries and transition ends. Without chainage breaks the round chainages are Phase 1's
(`earthworks.station_grid`), bit for bit. A station within 1e-6 m of a key station is that key. Where a
region ends and the next starts, each region gets its own section at the shared station.

**Adaptive spacing (T-205 C).** The default sweep is `uniform=False`: where nothing changes, a straight or a
circular arc with the same cant at both ends, outside vertical curves and transitions, and where the ground's
cross slope and the sections agree over a block, the stations are at most `COARSE_SPACING_M` apart. Everywhere
else the round chainages remain. `uniform=True` keeps the round chainages everywhere (the 1 m build of the
comparison tests and of `corridor.build {uniform: true}`).

**Span rebuilds (ADR 0013 §7).** A sweep can reuse a previous corridor. After an edit whose changed span is
`[s0', s1']` with a change in length `delta`, a station before the span is reused from the old corridor at
the same station, and one after it at `station - delta`, when the previous corridor holds a section there with
the same region content and transition fraction; it is restamped with its new station. Everything else is
recomputed, and the result counts what it recomputed. An edit that keeps the displayed chainage after it (the
default for an existing line, ADR 0015 §6) keeps every downstream round station on its ground, so only the
span is rebuilt; an edit that moves the displayed chainage moves the round stations downstream, and those are
rebuilt too. A coarse stretch that the span cuts is cut from its own key station, so its stations after the
span move and are recomputed with it.

**Chunks (T-205 B).** Each corridor carries the `ChunkPlan` of its surfaces (`surfaces.mapped_plan`): the
chunks the span does not touch keep their keys.

**Jobs.** The sweep takes a cancel token, checked between chunks of stations, and reports progress through one
callable. A cancelled sweep raises `Cancelled` and returns nothing.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Final

import numpy as np

from coypu_design.alignment.alignment_design import ChainageBreak
from coypu_design.earthworks import bends_at, swept
from coypu_design.sections.evaluate import (
    CLEAR,
    STATION_TOL_M,
    Check,
    CorridorDesign,
    CrossSection,
    Progress,
    SectionRegion,
    Work,
    _frames,
    content_at,
    evaluate_sections,
    frames_at,
    no_check,
    region_at,
    region_reach,
    role_targets,
    structure_state,
    target_crossing,
    transition_at,
    transition_kind,
)
from coypu_design.sections.schema import SectionError
from coypu_design.sections.surfaces import ChunkPlan, fresh_plan, mapped_plan
from coypu_design.sections.volumes import Volumes, corridor_volumes
from coypu_kernel.cancel import CancelToken
from coypu_kernel.geometry._common import CURVATURE_EPS
from coypu_kernel.lrs import project_xy

MIN_SPACING_M: Final = 0.1
MAX_SECTIONS: Final = 200_000
"""The most sections one sweep evaluates: the Kralupy corridor at 1 m is about 18 300."""
REUSE_T_TOL: Final = 1e-9
REUSE_FRAME_TOL: Final = 1e-7
"""How far a reused section's frames may lie from the new ones, in metres and radians."""

COARSE_SPACING_M: Final = 5.0
FINE_SPACING_M: Final = 1.0
"""The finest spacing of an adaptive sweep, where something changes along the track (T-205 C). A smaller
`spacing_m` is kept as it is."""
"""The widest spacing of an adaptive sweep where nothing changes along the track (T-205 C)."""
CHORD_ERROR_M: Final = 0.005
"""How far a surface, drawn straight between two coarse sections, may lie beside the arc (T-309): in an arc of
radius R the coarse step is at most `sqrt(8 R · CHORD_ERROR_M)`, 5 m from R = 625 m and 2 m at R = 100 m."""
UNIFORM_BLOCK_M: Final = 25.0
"""The stretch over which an adaptive sweep samples the ground's cross slope and tests linearity."""
CROSS_SLOPE_TOL: Final = 0.002
"""How far the ground's cross slope (rise over run) may differ between the two ends of a coarse block."""
LINEAR_TOL_M: Final = 0.01
"""How far a coarse block's section at its middle may lie from the average of its two end sections, in the
daylight offsets and heights (metres). A daylight point that jumps to another break of the section inside a
block is caught here, not by the cross slope."""
GROUND_HALF_WIDTH_M: Final = 10.0
"""The offsets either side of the line at which the ground's cross slope is sampled."""


@dataclass(frozen=True, eq=False)
class Corridor:
    """A swept corridor: its sections in station order, their volumes, the document revision it was built at,
    and how many of its sections this sweep computed (the rest were reused). `chunks` is the chunk plan of its
    surfaces (T-205 B), and `fresh` marks the sections this sweep evaluated rather than reused."""

    sections: tuple[CrossSection, ...]
    volumes: Volumes
    revision: int | None
    recomputed: int
    spacing_m: float
    chunks: ChunkPlan | None = None
    fresh: np.ndarray | None = None
    laid: tuple[SectionRegion, ...] = ()
    """The regions it was swept from (T-320): what a section was given beside its numbers."""

    @property
    def stations(self) -> np.ndarray:
        return np.array([section.station for section in self.sections], dtype=np.float64)

    @property
    def regions(self) -> np.ndarray:
        return np.array([section.region for section in self.sections], dtype=np.int64)


@dataclass(frozen=True, eq=False)
class Rebuild:
    """A previous corridor and the edit since: the changed span in the new stations, and the change in length
    beyond it (ADR 0015 §6)."""

    previous: Corridor
    changed: tuple[float, float]
    delta: float


def displayed_grid(
    start: float, end: float, spacing_m: float, breaks: Sequence[ChainageBreak] = ()
) -> np.ndarray:
    """The stations in `[start, end]` whose displayed chainage is a multiple of `spacing_m`, with `start` and
    `end`. Before the first chainage break the displayed chainage is the station; from a break on it is the
    break's ahead value plus the distance past it. A multiple within 1e-6 m of an end is that end."""
    if not (math.isfinite(start) and math.isfinite(end) and start < end):
        raise SectionError(f"the sweep must start before it ends, got {start:g} and {end:g}")
    if not (math.isfinite(spacing_m) and spacing_m >= MIN_SPACING_M):
        raise SectionError(f"spacing_m must be at least {MIN_SPACING_M:g} m, got {spacing_m:g}")
    ordered = sorted(breaks, key=lambda b: b.station)
    pieces: list[tuple[float, float, float | None]] = []  # (from, to, ahead at from; None: no break yet)
    at, ahead = -math.inf, None
    for item in ordered:
        pieces.append((at, item.station, ahead))
        at, ahead = item.station, item.ahead
    pieces.append((at, math.inf, ahead))
    found: list[np.ndarray] = [np.array([start, end])]
    tolerance = STATION_TOL_M / spacing_m
    for lo_piece, hi_piece, base in pieces:
        lo, hi = max(lo_piece, start), min(hi_piece, end)
        if not lo < hi:
            continue
        if base is None:
            first = math.floor(lo / spacing_m + tolerance) + 1
            last = math.ceil(hi / spacing_m - tolerance) - 1
            found.append(np.arange(first, last + 1, dtype=np.float64) * spacing_m)
            continue
        shown_lo, shown_hi = base + (lo - lo_piece), base + (hi - lo_piece)
        first = math.floor(shown_lo / spacing_m + tolerance) + 1
        last = math.ceil(shown_hi / spacing_m - tolerance) - 1
        multiples = np.arange(first, last + 1, dtype=np.float64) * spacing_m
        found.append(lo_piece + (multiples - base))
        found.append(np.array([lo_piece]) if start < lo_piece < end else np.empty(0))
    stations = np.concatenate(found)
    return np.unique(stations[(stations >= start) & (stations <= end)])


def key_stations(design: CorridorDesign, *, along: bool = True) -> np.ndarray:
    """The stations a sweep never skips: element boundaries, vertical key stations, cant ramp ends, region
    boundaries and transition ends, and the ends of every structure's clearance (T-195), with the middle of a
    cleared range, so a cleared range always holds a section of its own, and the ends of the target tracks
    (`_track_ends`). Without `along`, those of the track and its regions alone: the ends of the ramps are
    found by a search of the whole track."""
    alignment = design.alignment
    keys = [
        alignment.horizontal.stations,
        np.atleast_1d(alignment.horizontal.station_end),
        alignment.vertical.key_stations(),
        alignment.cant.key_stations(),
    ]
    for region in design.regions:
        keys.append(np.array([region.station_from, region.station_to]))
        if region.transition_m > 0.0:
            keys.append(np.array([region.station_from + region.transition_m]))
    start, end = alignment.station_start, alignment.station_end
    for clearance in design.structures:
        ends = [clearance.station_from, clearance.station_to]
        if clearance.effect == CLEAR:
            ends.append(0.5 * (clearance.station_from + clearance.station_to))
        keys.append(np.array([s for s in ends if start <= s <= end], dtype=np.float64))
    keys.append(_track_ends(design))
    if along:
        keys.extend(_along_keys(design))
    return np.unique(np.concatenate([np.asarray(k, dtype=np.float64) for k in keys]))


def _along_keys(design: CorridorDesign) -> list[np.ndarray]:
    """Where a parameter's values along the track break (T-320): the points of a region's tables, and the ends
    of an eased parameter's ramps, where a section reads the region."""
    return [np.array(along_stations(design, index)) for index in range(len(design.regions))]


def along_stations(design: CorridorDesign, index: int) -> tuple[float, ...]:
    """The breaks of `_along_keys` in region `index`, sorted."""
    prepared = design.prepared[index]
    if not prepared.along:
        return ()
    lo, hi = region_reach(design, index)
    breaks = [table.stations for table in prepared.tables]
    breaks += [ends for ramps in design.ramps[index].values() for ends in (ramps.start, ramps.stop)]
    at = np.unique(np.concatenate([np.empty(0), *breaks]))
    return tuple(at[(at > lo) & (at < hi)].tolist())


def _along_changes(design: CorridorDesign, k0: np.ndarray, k1: np.ndarray) -> np.ndarray:
    """Per interval between key stations: whether a parameter changes inside it along the track (T-320), by
    its region's table or a ramp."""
    changes = np.zeros(len(k0), dtype=bool)
    mid = 0.5 * (k0 + k1)
    for index, prepared in enumerate(design.prepared):
        lo, hi = region_reach(design, index)
        held = (mid > lo) & (mid < hi)
        for table in prepared.tables:
            changes |= held & (table.at(k0) != table.at(k1))
        for ramps in design.ramps[index].values() if prepared.eased else ():
            for start, stop in zip(ramps.start, ramps.stop, strict=True):
                changes |= held & (mid > start) & (mid < stop)
    return changes


TRACK_END_M: Final = 1e-3
"""How far before and after the end of a target track a sweep holds a section: its section changes there from
two tracks to one, and the volumes count each side with its own (T-317)."""


def _track_ends(design: CorridorDesign) -> np.ndarray:
    """Where a track the sections follow begins or ends inside its region: its end, and the stations
    `TRACK_END_M` before and after it."""
    found: list[float] = []
    for region in design.regions:
        for bound in {alignment_id for role, alignment_id in region.bindings if role in region.section.roles}:
            target = design.targets[bound]
            line = target.horizontal
            ends = line.point(np.array([line.stations[0], line.station_end], dtype=np.float64))
            for at in project_xy(design.alignment, ends)[0].tolist():
                beside = np.array([at - TRACK_END_M, at + TRACK_END_M])
                if not region.station_from + TRACK_END_M < at < region.station_to - TRACK_END_M:
                    continue
                _station, offset = target_crossing(design.alignment, target, beside)
                if np.isfinite(offset[0]) != np.isfinite(offset[1]):
                    found.extend((beside[0], at, beside[1]))
    return np.array(found, dtype=np.float64)


def _merge(grid: np.ndarray, keys: np.ndarray) -> np.ndarray:
    """The grid with the keys added exactly; a grid station within 1e-6 m of a key is that key."""
    if keys.size == 0:
        return grid
    index = np.searchsorted(keys, grid)
    below = keys[np.clip(index - 1, 0, len(keys) - 1)]
    above = keys[np.clip(index, 0, len(keys) - 1)]
    near = np.minimum(np.abs(grid - below), np.abs(grid - above))
    return np.unique(np.concatenate([grid[near > STATION_TOL_M], keys]))


def _quiet_geometry(design: CorridorDesign, k0: np.ndarray, k1: np.ndarray) -> np.ndarray:
    """Per interval `[k0, k1]` between key stations: whether nothing changes inside it. It must lie on one
    horizontal segment of constant curvature (a line or a circular arc, not a transition), outside every
    vertical curve, with the same cant at both ends, outside every region's transition, and hold no change of
    a parameter's value along the track."""
    alignment = design.alignment
    mid = 0.5 * (k0 + k1)
    horizontal = alignment.horizontal
    constant = np.array(
        [abs(segment.curvature_start - segment.curvature_end) <= 1e-12 for segment in horizontal.segments]
    )
    quiet = constant[horizontal.segment_index(mid)]
    vertical = alignment.vertical
    pvi, half = vertical.pvi_stations, vertical.curve_half_lengths()
    if len(pvi):
        in_curve = (half[None, :] > 0.0) & (np.abs(mid[:, None] - pvi[None, :]) < half[None, :])
        quiet &= ~in_curve.any(axis=1)
    quiet &= np.abs(alignment.cant.cant(k0) - alignment.cant.cant(k1)) <= 1e-12
    for region in design.regions:
        if region.transition_m > 0.0:
            ends = region.station_from + region.transition_m
            quiet &= ~((mid > region.station_from) & (mid < ends))
    return quiet & ~_along_changes(design, k0, k1)


CROSS_SLOPE_CHUNK: Final = 128
"""The stations whose cross slope is read between two looks for a cancel."""


def _cross_slope(design: CorridorDesign, stations: np.ndarray, check: Check) -> np.ndarray:
    """The ground's cross slope at each station: the height across the line at `GROUND_HALF_WIDTH_M` either
    side, over the width. Zero where the design has no ground model."""
    if design.heights is None or len(stations) == 0:
        return np.zeros(len(stations))
    check()
    if len(stations) > CROSS_SLOPE_CHUNK:
        parts = np.array_split(stations, -(-len(stations) // CROSS_SLOPE_CHUNK))
        return np.concatenate([_cross_slope(design, part, check) for part in parts])
    fr = _frames(design, stations, role_targets(design))
    centre, across = fr.centre, fr.across
    half = GROUND_HALF_WIDTH_M
    e = np.concatenate([centre[:, 0] + half * across[:, 0], centre[:, 0] - half * across[:, 0]])
    n = np.concatenate([centre[:, 1] + half * across[:, 1], centre[:, 1] - half * across[:, 1]])
    h, _source = design.heights(e, n)
    h = np.asarray(h, dtype=np.float64)
    count = len(stations)
    return (h[:count] - h[count:]) / (2.0 * half)


def _steps(a: float, b: float, step: float) -> np.ndarray:
    """From `a` every `step` metres up to `b`, with `b` itself. Anchored at `a`, so a span edit beyond `b`
    moves none of these stations, and the stretch before it is reused."""
    count = math.floor((b - a) / step + 1e-9)
    points = a + step * np.arange(count + 1, dtype=np.float64)
    return np.append(points[points < b - STATION_TOL_M], b)


def _coarse_steps(
    design: CorridorDesign, blocks: Sequence[tuple[float, float]], fine_m: float
) -> list[float]:
    """The coarse step of each block: `COARSE_SPACING_M`, less where the axis is an arc so tight that a chord
    of it leaves the arc by more than `CHORD_ERROR_M`, never below the fine spacing."""
    if not blocks:
        return []
    bend = np.abs(design.alignment.horizontal.curvature(np.array([0.5 * (a + b) for a, b in blocks])))
    chord = np.sqrt(8.0 * CHORD_ERROR_M / np.maximum(bend, CURVATURE_EPS))
    return np.maximum(np.minimum(chord, COARSE_SPACING_M), fine_m).tolist()


def _linear_blocks(
    design: CorridorDesign, blocks: Sequence[tuple[float, float]], token: CancelToken | None
) -> list[bool]:
    """Per block: whether its sections at both ends and in the middle lie on one straight line in the daylight
    offsets and heights, with the same daylight kinds (`LINEAR_TOL_M`). Three sections a block are
    evaluated."""
    if not blocks:
        return []
    stations = np.array([v for a, b in blocks for v in (a, 0.5 * (a + b), b)], dtype=np.float64)
    regions = np.array([region_at(design, float(v)) for v in stations], dtype=np.int64)
    if np.any(regions < 0):
        return [False] * len(blocks)
    transitions = np.array(
        [transition_at(design.regions[int(r)], float(v)) for r, v in zip(regions, stations, strict=True)]
    )
    sections = evaluate_sections(design, Work(stations, regions, transitions), token=token)
    return [
        _on_one_line(sections[3 * i], sections[3 * i + 1], sections[3 * i + 2]) for i in range(len(blocks))
    ]


def _on_one_line(a: CrossSection, m: CrossSection, b: CrossSection) -> bool:
    if a.daylight_kind != b.daylight_kind or m.daylight_kind != a.daylight_kind:
        return False
    for name in ("daylight_offset", "daylight_height"):
        x, y, z = (np.asarray(getattr(s, name), dtype=np.float64) for s in (a, m, b))
        if not (np.all(np.isfinite(x)) and np.all(np.isfinite(y)) and np.all(np.isfinite(z))):
            return False
        if np.max(np.abs(y - 0.5 * (x + z))) > LINEAR_TOL_M:
            return False
    return True


def adaptive_stations(
    design: CorridorDesign,
    lo: float,
    hi: float,
    spacing_m: float,
    breaks: Sequence[ChainageBreak] = (),
    token: CancelToken | None = None,
) -> np.ndarray:
    """The stations of an adaptive sweep over `[lo, hi]` (T-205 C): the round displayed chainages of
    `spacing_m` where something changes, and at most `_coarse_steps` apart where nothing does. A stretch
    is coarse when it is quiet (`_quiet_geometry`), its ground's cross slope agrees at the ends of each
    `UNIFORM_BLOCK_M` block (`CROSS_SLOPE_TOL`), and its sections are on one line across the block
    (`_linear_blocks`). Every key station is kept exactly, and a coarse stretch is stepped from its own key
    station."""
    keys = np.unique(np.concatenate([[lo, hi], key_stations(design)]))
    keys = keys[(keys >= lo) & (keys <= hi)]
    fine = displayed_grid(lo, hi, spacing_m, breaks)
    k0, k1 = keys[:-1], keys[1:]
    keep = k1 - k0 > STATION_TOL_M
    k0, k1 = k0[keep], k1[keep]
    quiet = _quiet_geometry(design, k0, k1)
    edges = [_steps(float(a), float(b), UNIFORM_BLOCK_M) for a, b in zip(k0[quiet], k1[quiet], strict=True)]
    samples = np.concatenate(edges) if edges else np.empty(0)
    check = no_check if token is None else token.check
    slope = _cross_slope(design, samples, check)
    candidates: list[tuple[float, float]] = []
    at = 0
    for edge in edges:
        count = len(edge)
        s = slope[at : at + count]
        at += count
        for j in range(count - 1):
            if abs(s[j + 1] - s[j]) <= CROSS_SLOPE_TOL:  # NaN fails too: a block without ground is fine
                candidates.append((float(edge[j]), float(edge[j + 1])))
    linear = _linear_blocks(design, candidates, token)
    coarse_lo: list[float] = []
    coarse_hi: list[float] = []
    coarse: list[np.ndarray] = []
    steps = _coarse_steps(design, candidates, spacing_m)
    for (a, b), ok, step in zip(candidates, linear, steps, strict=True):
        if ok:
            coarse.append(_steps(a, b, step))
            coarse_lo.append(a)
            coarse_hi.append(b)
    if not coarse:
        return _merge(fine, keys)
    fine_keep = np.ones(len(fine), dtype=bool)
    for a, b in zip(coarse_lo, coarse_hi, strict=True):
        fine_keep &= ~((fine > a + STATION_TOL_M) & (fine < b - STATION_TOL_M))
    grid = np.unique(np.concatenate([fine[fine_keep], *coarse]))
    return _merge(grid, keys)


def plan(
    design: CorridorDesign,
    *,
    station_from: float | None = None,
    station_to: float | None = None,
    spacing_m: float = 1.0,
    stations: np.ndarray | None = None,
    uniform: bool = True,
    token: CancelToken | None = None,
) -> Work:
    """The stations a sweep evaluates, each with its region and transition fraction. With `stations` given,
    exactly those (each in the region that holds it); otherwise the round stations and the key stations, or
    with `uniform` False the adaptive stations of `adaptive_stations`."""
    alignment = design.alignment
    lo = alignment.station_start if station_from is None else float(station_from)
    hi = alignment.station_end if station_to is None else float(station_to)
    if lo < alignment.station_start - STATION_TOL_M or hi > alignment.station_end + STATION_TOL_M:
        raise SectionError(
            f"the sweep must lie on the alignment, from {alignment.station_start:g} to "
            f"{alignment.station_end:g}"
        )
    design.kept.ready(no_check if token is None else token.check)  # refuses regions that cannot be swept
    if stations is None and not uniform:
        fine = min(spacing_m, FINE_SPACING_M)
        candidates = adaptive_stations(design, lo, hi, fine, design.chainage_breaks, token)
    elif stations is None:
        grid = displayed_grid(lo, hi, spacing_m, design.chainage_breaks)
        keys = key_stations(design)
        candidates = _merge(grid, keys[(keys >= lo) & (keys <= hi)])
    else:
        candidates = np.asarray(stations, dtype=np.float64)
    rows_s: list[np.ndarray] = []
    rows_r: list[np.ndarray] = []
    if stations is None:
        for index, region in enumerate(design.regions):
            a, b = max(region.station_from, lo), min(region.station_to, hi)
            if a > b:
                continue
            inside = candidates[(candidates >= a - STATION_TOL_M) & (candidates <= b + STATION_TOL_M)]
            inside = np.unique(np.clip(inside, a, b))
            rows_s.append(inside)
            rows_r.append(np.full(len(inside), index, dtype=np.int64))
    else:
        held = np.array([region_at(design, float(v)) for v in candidates], dtype=np.int64)
        rows_s.append(candidates[held >= 0])
        rows_r.append(held[held >= 0])
    if not rows_s:
        return Work(np.empty(0), np.empty(0, dtype=np.int64), np.empty(0))
    s = np.concatenate(rows_s)
    r = np.concatenate(rows_r)
    order = np.lexsort((r, s))
    s, r = s[order], r[order]
    if len(s) > MAX_SECTIONS:
        raise SectionError(
            f"the sweep needs {len(s)} sections; the limit is {MAX_SECTIONS}. Use a coarser spacing_m or a "
            "shorter station range"
        )
    t = np.array([transition_at(design.regions[int(k)], float(v)) for k, v in zip(r, s, strict=True)])
    return Work(s, r, t)


def sweep(
    design: CorridorDesign,
    *,
    station_from: float | None = None,
    station_to: float | None = None,
    spacing_m: float = 1.0,
    stations: np.ndarray | None = None,
    token: CancelToken | None = None,
    progress: Progress | None = None,
    rebuild: Rebuild | None = None,
    revision: int | None = None,
    uniform: bool = True,
) -> Corridor:
    """The corridor of `design` (contract 4). `rebuild` reuses the sections of a previous corridor outside an
    edit's span. `uniform` False spaces the sections adaptively (`adaptive_stations`); True keeps the round
    stations of `spacing_m`. Raises `SectionError` for regions or a range that cannot be swept, and
    `Cancelled` when the token is cancelled; a cancelled sweep returns nothing."""
    work = plan(
        design,
        station_from=station_from,
        station_to=station_to,
        spacing_m=spacing_m,
        stations=stations,
        uniform=uniform,
        token=token,
    )
    if token is not None:
        token.check()
    total = len(work.stations)
    reused: list[CrossSection | None] = [None] * total
    if rebuild is not None:
        reused = _reuse(work, design, rebuild)
    todo = [k for k in range(total) if reused[k] is None]
    sub = Work(work.stations[todo], work.regions[todo], work.transitions[todo])
    computed = evaluate_sections(design, sub, token=token, progress=progress)
    if token is not None:
        token.check()
    sections: list[CrossSection] = []
    fresh = iter(computed)
    for k in range(total):
        found = reused[k]
        sections.append(next(fresh) if found is None else found)
    if progress is not None and not todo:
        progress(0, 0)
    fresh_mask = np.zeros(total, dtype=bool)
    fresh_mask[todo] = True
    if rebuild is None:
        chunks = fresh_plan(sections)
    else:
        base = rebuild.previous.chunks
        if base is None:
            base = fresh_plan(rebuild.previous.sections)
        chunks = mapped_plan(base, sections, rebuild.changed, rebuild.delta)
    return Corridor(
        sections=tuple(sections),
        volumes=volumes_of(sections),
        revision=revision,
        recomputed=len(todo),
        spacing_m=spacing_m,
        chunks=chunks,
        fresh=fresh_mask,
        laid=design.regions,
    )


MOMENT_OF: Final = {"cut_area": 0, "fill_area": 1, "topsoil_area": 2}


def swept_areas(sections: Sequence[CrossSection], name: str) -> np.ndarray:
    """(n, 2) the cut, fill or topsoil areas of the sections as a volume along a curve counts them
    (`earthworks.swept`)."""
    areas = np.array([getattr(x, name) for x in sections], dtype=np.float64)
    moments = np.array([x.moments[MOMENT_OF[name]] for x in sections], dtype=np.float64)
    return swept(areas, moments, np.array([x.bends for x in sections], dtype=np.float64))


ORIGINAL_GROUND: Final = "original_ground"
STRIPPED_GROUND: Final = "stripped_ground"
GROUNDS: Final = (ORIGINAL_GROUND, STRIPPED_GROUND)
"""The grounds a fill is counted from (T-322, `sections.fills`)."""


def fill_areas(sections: Sequence[CrossSection], ground: str) -> np.ndarray:
    """(n, 2) the areas of the fill from `ground`, as `swept_areas` gives them."""
    if ground == ORIGINAL_GROUND:
        return swept_areas(sections, "fill_area")
    held = np.array([x.stripped_fill for x in sections], dtype=np.float64).reshape(-1, 2)
    return swept(held[:, 0], held[:, 1], np.array([x.bends for x in sections], dtype=np.float64))


def zone_codes(sections: Sequence[CrossSection]) -> tuple[str, ...]:
    """The codes of the zones the sections' fills are cut into, in the order they are met."""
    return tuple(dict.fromkeys(zone.code for x in sections for zone in x.fill_zones))


def fill_zone_areas(sections: Sequence[CrossSection], ground: str) -> dict[str, np.ndarray]:
    """By zone code, (n, 2) the areas of that zone of the fill from `ground`, as `swept_areas` gives them:
    0 at a section without the zone. At each section they sum to `fill_areas`, for each zone counts at most
    what the ones above it leave of the fill, and the last one the rest."""
    codes = zone_codes(sections)
    out = {code: np.zeros((len(sections), 2)) for code in codes}
    if not codes:
        return out
    left = fill_areas(sections, ground)
    column = 1 if ground == ORIGINAL_GROUND else 3
    for i, section in enumerate(sections):
        for k, zone in enumerate(section.fill_zones):
            if k == len(section.fill_zones) - 1:
                area = left[i].copy()
            else:
                own = swept(np.array([zone[column]]), np.array([zone[column + 1]]), np.array([section.bends]))
                area = np.minimum(own[0], left[i])
            out[zone.code][i] = area
            left[i] -= area
    return out


def volumes_of(sections: Sequence[CrossSection]) -> Volumes:
    zones = tuple(fill_zone_areas(sections, ground) for ground in GROUNDS)
    return corridor_volumes(
        np.array([x.station for x in sections], dtype=np.float64),
        np.array([x.region for x in sections], dtype=np.int64),
        swept_areas(sections, "cut_area"),
        swept_areas(sections, "fill_area"),
        swept_areas(sections, "topsoil_area"),
        np.array([x.flags for x in sections], dtype=np.int64),
        fill_stripped=fill_areas(sections, STRIPPED_GROUND),
        zones={code: (zones[0][code], zones[1][code]) for code in zone_codes(sections)},
    )


def _same_bend(a: tuple[float, float], b: tuple[float, float]) -> bool:
    return abs(a[0] - b[0]) <= CURVATURE_EPS and abs(a[1] - b[1]) <= CURVATURE_EPS


def _reuse(work: Work, design: CorridorDesign, rebuild: Rebuild) -> list[CrossSection | None]:
    """The previous sections this sweep can keep: outside the changed span, at the same station before it and
    at `station - delta` after it, with the same region content and transition fraction, in the same structure
    state (T-195), and built on the same frames (`frame_fingerprint`), so a target that changed on its own is
    rebuilt too."""
    previous = rebuild.previous.sections
    old_stations = np.array([x.station for x in previous], dtype=np.float64)
    s0, s1 = rebuild.changed
    out: list[CrossSection | None] = [None] * len(work.stations)
    for k, (station, region, t) in enumerate(zip(work.stations, work.regions, work.transitions, strict=True)):
        if s0 - STATION_TOL_M <= station <= s1 + STATION_TOL_M:
            continue
        old = station if station < s0 else station - rebuild.delta
        lo = int(np.searchsorted(old_stations, old - STATION_TOL_M))
        key = content_at(design, int(region), transition_kind(float(t)))
        state = structure_state(design.structures, float(station))
        while lo < len(previous) and old_stations[lo] <= old + STATION_TOL_M:
            candidate = previous[lo]
            if (
                candidate.context[0] == key
                and abs(candidate.context[1] - float(t)) <= REUSE_T_TOL
                and candidate.structure == state
            ):
                out[k] = candidate
                break
            lo += 1
    found = [k for k, section in enumerate(out) if section is not None]
    if not found:
        return out
    now = frames_at(design, work.stations[found])
    bends = bends_at(design.alignment.horizontal, work.stations[found]).tolist()
    for row, k in enumerate(found):
        section = out[k]
        assert section is not None
        before = section.frame
        same = before.shape == now[row].shape and bool(
            np.all((np.abs(before - now[row]) <= REUSE_FRAME_TOL) | (np.isnan(before) & np.isnan(now[row])))
        )
        if not same:
            out[k] = None
            continue
        station, region = float(work.stations[k]), int(work.regions[k])
        bend = (bends[row][0], bends[row][1])
        if section.station != station or section.region != region or not _same_bend(section.bends, bend):
            out[k] = replace(section, station=station, region=region, frame=now[row], bends=bend)
    return out
