"""Corridor volumes by average end area (T-179, contract 4).

For consecutive sections of one region at stations `s_i < s_j`, both with ground under the axis, the volume is
`(A_i + A_j) / 2 · (s_j - s_i)`, summed separately for cut, fill and topsoil strip. The rule is exact for an
area that changes linearly along the alignment, and is Phase 1's (`earthworks.end_area_volume`).

Along a curve the areas are those of `earthworks.swept`: earth on the inside of a curve lies along a shorter
way than the axis, so its volume is smaller than its area times the axis's length (T-309).

A pair is never formed across regions: where one region ends and the next starts, each has its own section at
that station, so an abrupt change of section is counted on both sides with each region's own area. A pair with
a station without ground under the axis (flag 1) is never used, so a gap in the ground is never bridged. A
section inside a structure's cleared range (flag 32, T-195) is treated the same way: a bridge or a tunnel has
no earthworks, so no pair with such a section is used, and its runs are reported as `structure_spans`.

A fill has two volumes (T-322): from the original ground, and from the ground without its topsoil. Both are
kept, of the fill and of each of its zones; which one is the quantity is the project's setting.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np

from coypu_design.earthworks import FLAG_NO_GROUND, FLAG_STRUCTURE, no_ground_spans, pair_ends


@dataclass(frozen=True)
class ZoneVolume:
    """A zone of the fill (`sections.fills`), from the original ground and from the stripped one."""

    code: str
    fill_m3: float
    fill_stripped_m3: float


@dataclass(frozen=True)
class RegionVolumes:
    region: int
    station_from: float
    station_to: float
    cut_m3: float
    fill_m3: float
    topsoil_m3: float
    fill_stripped_m3: float = 0.0
    zones: tuple[ZoneVolume, ...] = ()


@dataclass(frozen=True)
class Volumes:
    regions: tuple[RegionVolumes, ...]
    cut_m3: float
    fill_m3: float
    topsoil_m3: float
    no_ground_spans: tuple[tuple[float, float], ...]
    structure_spans: tuple[tuple[float, float], ...] = ()
    fill_stripped_m3: float = 0.0
    zones: tuple[ZoneVolume, ...] = ()


def average_end_area(stations: np.ndarray, areas: np.ndarray, valid: np.ndarray) -> float:
    """The volume of one run of sections by average end area. A pair is used only when both of its sections
    are valid, so a section that is not valid is never bridged. `areas` holds one area per section, or the
    two of `swept`."""
    s = np.asarray(stations, dtype=np.float64)
    a = np.asarray(areas, dtype=np.float64)
    v = np.asarray(valid, dtype=bool)
    if len(s) < 2:
        return 0.0
    pair = v[:-1] & v[1:]
    start, end = pair_ends(a)
    return float(np.sum(((start + end) / 2.0 * np.diff(s))[pair]))


@dataclass(frozen=True)
class VolumeBin:
    """The cut and fill between two stations (T-180, the volumes band), and the mass haul at its end: the
    cut less the fill from the corridor's start through this bin."""

    station_from: float
    station_to: float
    cut_m3: float
    fill_m3: float
    mass_haul_m3: float


def binned_volumes(
    stations: np.ndarray,
    regions: np.ndarray,
    cut: np.ndarray,
    fill: np.ndarray,
    flags: np.ndarray,
    bin_m: float,
) -> tuple[VolumeBin, ...]:
    """The volumes of `corridor_volumes` in bins of `bin_m` metres, from the multiple of `bin_m` at or before
    the first station to the last station. Each pair of sections that `corridor_volumes` uses gives its
    average end area to the bins it spans, in proportion to the length it has in each, so the bins sum to the
    totals. A pair that is not used (across regions, without ground, in a structure's cleared range) gives
    nothing: the bins there are zero."""
    if not (np.isfinite(bin_m) and bin_m > 0.0):
        raise ValueError(f"bin_m must be above 0, got {bin_m}")
    s = np.asarray(stations, dtype=np.float64)
    if len(s) < 2:
        return ()
    region = np.asarray(regions, dtype=np.int64)
    bits = np.asarray(flags, dtype=np.int64)
    valid = (bits & (FLAG_NO_GROUND | FLAG_STRUCTURE)) == 0
    used = valid[:-1] & valid[1:] & (region[:-1] == region[1:]) & (np.diff(s) > 0.0)
    pair_cut = np.where(used, sum(pair_ends(cut)) / 2.0 * np.diff(s), 0.0)
    pair_fill = np.where(used, sum(pair_ends(fill)) / 2.0 * np.diff(s), 0.0)
    first = float(np.floor(s[0] / bin_m) * bin_m)
    count = max(1, int(np.ceil((s[-1] - first) / bin_m - 1e-9)))
    edges = first + np.arange(count + 1, dtype=np.float64) * bin_m
    edges[-1] = max(edges[-1], float(s[-1]))
    bins_cut = np.zeros(count)
    bins_fill = np.zeros(count)
    for k in np.flatnonzero(used):
        lo, hi = float(s[k]), float(s[k + 1])
        a = max(0, int(np.searchsorted(edges, lo, side="right")) - 1)
        b = min(count - 1, max(a, int(np.searchsorted(edges, hi, side="left")) - 1))
        for j in range(a, b + 1):
            share = (min(hi, edges[j + 1]) - max(lo, edges[j])) / (hi - lo)
            if share > 0.0:
                bins_cut[j] += pair_cut[k] * share
                bins_fill[j] += pair_fill[k] * share
    haul = np.cumsum(bins_cut - bins_fill)
    return tuple(
        VolumeBin(
            float(edges[j]), float(edges[j + 1]), float(bins_cut[j]), float(bins_fill[j]), float(haul[j])
        )
        for j in range(count)
    )


def corridor_volumes(
    stations: np.ndarray,
    regions: np.ndarray,
    cut: np.ndarray,
    fill: np.ndarray,
    topsoil: np.ndarray,
    flags: np.ndarray,
    fill_stripped: np.ndarray | None = None,
    zones: Mapping[str, tuple[np.ndarray, np.ndarray]] | None = None,
) -> Volumes:
    """Cut, fill and topsoil volumes per region and in total. The arrays hold one entry per section, in sweep
    order (by station, and by region where two sections share a station); `cut`, `fill` and `topsoil` may hold
    the two areas of `swept` per section, and so may `fill_stripped`, the fill from the stripped ground
    (`fill` by default), and the two areas of each of the fill's `zones`. A region has the zones that count
    something in it."""
    bare = fill if fill_stripped is None else fill_stripped
    s = np.asarray(stations, dtype=np.float64)
    region = np.asarray(regions, dtype=np.int64)
    bits = np.asarray(flags, dtype=np.int64)
    missing = (bits & FLAG_NO_GROUND) != 0
    cleared = (bits & FLAG_STRUCTURE) != 0
    valid = ~(missing | cleared)
    per_region: list[RegionVolumes] = []
    for index in sorted(set(region.tolist())):
        mask = region == index
        rs = s[mask]
        ok = valid[mask]
        cut_into = []
        for code, pair in (zones or {}).items():
            whole, stripped = (average_end_area(rs, areas[mask], ok) for areas in pair)
            if whole > 0.0 or stripped > 0.0:
                cut_into.append(ZoneVolume(code, whole, stripped))
        per_region.append(
            RegionVolumes(
                region=int(index),
                station_from=float(rs[0]),
                station_to=float(rs[-1]),
                cut_m3=average_end_area(rs, np.asarray(cut)[mask], ok),
                fill_m3=average_end_area(rs, np.asarray(fill)[mask], ok),
                topsoil_m3=average_end_area(rs, np.asarray(topsoil)[mask], ok),
                fill_stripped_m3=average_end_area(rs, np.asarray(bare)[mask], ok),
                zones=tuple(cut_into),
            )
        )
    unique = np.concatenate([[True], np.diff(s) > 0.0]) if len(s) else np.zeros(0, dtype=bool)
    return Volumes(
        regions=tuple(per_region),
        cut_m3=float(sum(item.cut_m3 for item in per_region)),
        fill_m3=float(sum(item.fill_m3 for item in per_region)),
        topsoil_m3=float(sum(item.topsoil_m3 for item in per_region)),
        no_ground_spans=no_ground_spans(s[unique], missing[unique]) if len(s) else (),
        structure_spans=no_ground_spans(s[unique], cleared[unique]) if len(s) else (),
        fill_stripped_m3=float(sum(item.fill_stripped_m3 for item in per_region)),
        zones=tuple(
            ZoneVolume(
                code,
                float(sum(z.fill_m3 for item in per_region for z in item.zones if z.code == code)),
                float(sum(z.fill_stripped_m3 for item in per_region for z in item.zones if z.code == code)),
            )
            for code in dict.fromkeys(z.code for item in per_region for z in item.zones)
        ),
    )
