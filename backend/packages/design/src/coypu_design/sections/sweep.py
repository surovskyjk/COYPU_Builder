"""The corridor sweep (T-179, contract 4): sections along an alignment, their volumes, and span rebuilds.

**Stations.** The sweep evaluates the section at every round displayed chainage of `spacing_m` (ADR 0015 §5:
chainage breaks map absolute metres to the displayed km of every label), and at every key station: the
horizontal element boundaries, the vertical curve ends and VPIs, the cant ramp ends, and the region
boundaries and transition ends. Without chainage breaks the round chainages are Phase 1's
(`earthworks.station_grid`), bit for bit. A station within 1e-6 m of a key station is that key. Where a
region ends and the next starts, each region gets its own section at the shared station.

**Span rebuilds (ADR 0013 §7).** A sweep can reuse a previous corridor. After an edit whose changed span is
`[s0', s1']` with a change in length `delta`, a station before the span is reused from the old corridor at
the same station, and one after it at `station - delta`, when the previous corridor holds a section there with
the same region content and transition fraction; it is restamped with its new station. Everything else is
recomputed, and the result counts what it recomputed. An edit that keeps the displayed chainage after it (the
default for an existing line, ADR 0015 §6) keeps every downstream round station on its ground, so only the
span is rebuilt; an edit that moves the displayed chainage moves the round stations downstream, and those are
rebuilt too.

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
from coypu_design.sections.evaluate import (
    CLEAR,
    STATION_TOL_M,
    CorridorDesign,
    CrossSection,
    Progress,
    Work,
    evaluate_sections,
    frames_at,
    region_at,
    structure_state,
    transition_at,
)
from coypu_design.sections.schema import SectionError
from coypu_design.sections.volumes import Volumes, corridor_volumes
from coypu_kernel.cancel import CancelToken

MIN_SPACING_M: Final = 0.1
MAX_SECTIONS: Final = 200_000
"""The most sections one sweep evaluates: the Kralupy corridor at 1 m is about 18 300."""
REUSE_T_TOL: Final = 1e-9
REUSE_FRAME_TOL: Final = 1e-7
"""How far a reused section's frames may lie from the new ones, in metres and radians."""


@dataclass(frozen=True, eq=False)
class Corridor:
    """A swept corridor: its sections in station order, their volumes, the document revision it was built at,
    and how many of its sections this sweep computed (the rest were reused)."""

    sections: tuple[CrossSection, ...]
    volumes: Volumes
    revision: int | None
    recomputed: int
    spacing_m: float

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


def key_stations(design: CorridorDesign) -> np.ndarray:
    """The stations a sweep never skips: element boundaries, vertical key stations, cant ramp ends, region
    boundaries and transition ends, and the ends of every structure's clearance (T-195), with the middle of a
    cleared range, so a cleared range always holds a section of its own."""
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
    return np.unique(np.concatenate([np.asarray(k, dtype=np.float64) for k in keys]))


def _merge(grid: np.ndarray, keys: np.ndarray) -> np.ndarray:
    """The grid with the keys added exactly; a grid station within 1e-6 m of a key is that key."""
    if keys.size == 0:
        return grid
    index = np.searchsorted(keys, grid)
    below = keys[np.clip(index - 1, 0, len(keys) - 1)]
    above = keys[np.clip(index, 0, len(keys) - 1)]
    near = np.minimum(np.abs(grid - below), np.abs(grid - above))
    return np.unique(np.concatenate([grid[near > STATION_TOL_M], keys]))


def plan(
    design: CorridorDesign,
    *,
    station_from: float | None = None,
    station_to: float | None = None,
    spacing_m: float = 1.0,
    stations: np.ndarray | None = None,
) -> Work:
    """The stations a sweep evaluates, each with its region and transition fraction. With `stations` given,
    exactly those (each in the region that holds it); otherwise the round stations and the key stations."""
    alignment = design.alignment
    lo = alignment.station_start if station_from is None else float(station_from)
    hi = alignment.station_end if station_to is None else float(station_to)
    if lo < alignment.station_start - STATION_TOL_M or hi > alignment.station_end + STATION_TOL_M:
        raise SectionError(
            f"the sweep must lie on the alignment, from {alignment.station_start:g} to "
            f"{alignment.station_end:g}"
        )
    design.prepared  # noqa: B018 -- refuses regions that cannot be swept before any work
    if stations is None:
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
) -> Corridor:
    """The corridor of `design` (contract 4). `rebuild` reuses the sections of a previous corridor outside an
    edit's span. Raises `SectionError` for regions or a range that cannot be swept, and `Cancelled` when the
    token is cancelled; a cancelled sweep returns nothing."""
    work = plan(
        design, station_from=station_from, station_to=station_to, spacing_m=spacing_m, stations=stations
    )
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
    return Corridor(
        sections=tuple(sections),
        volumes=volumes_of(sections),
        revision=revision,
        recomputed=len(todo),
        spacing_m=spacing_m,
    )


def volumes_of(sections: Sequence[CrossSection]) -> Volumes:
    return corridor_volumes(
        np.array([x.station for x in sections], dtype=np.float64),
        np.array([x.region for x in sections], dtype=np.int64),
        np.array([x.cut_area for x in sections], dtype=np.float64),
        np.array([x.fill_area for x in sections], dtype=np.float64),
        np.array([x.topsoil_area for x in sections], dtype=np.float64),
        np.array([x.flags for x in sections], dtype=np.int64),
    )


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
        key = design.regions[int(region)].content_key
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
        if section.station != station or section.region != region:
            out[k] = replace(section, station=station, region=region, frame=now[row])
    return out
