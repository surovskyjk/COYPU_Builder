"""Corridor volumes by average end area (T-179, contract 4).

For consecutive sections of one region at stations `s_i < s_j`, both with ground under the axis, the volume is
`(A_i + A_j) / 2 · (s_j - s_i)`, summed separately for cut, fill and topsoil strip. The rule is exact for an
area that changes linearly along the alignment, and is Phase 1's (`earthworks.end_area_volume`).

A pair is never formed across regions: where one region ends and the next starts, each has its own section at
that station, so an abrupt change of section is counted on both sides with each region's own area. A pair with
a station without ground under the axis (flag 1) is never used, so a gap in the ground is never bridged.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from coypu_design.earthworks import FLAG_NO_GROUND, no_ground_spans


@dataclass(frozen=True)
class RegionVolumes:
    region: int
    station_from: float
    station_to: float
    cut_m3: float
    fill_m3: float
    topsoil_m3: float


@dataclass(frozen=True)
class Volumes:
    regions: tuple[RegionVolumes, ...]
    cut_m3: float
    fill_m3: float
    topsoil_m3: float
    no_ground_spans: tuple[tuple[float, float], ...]


def average_end_area(stations: np.ndarray, areas: np.ndarray, valid: np.ndarray) -> float:
    """The volume of one run of sections by average end area. A pair is used only when both of its sections
    are valid, so a section that is not valid is never bridged."""
    s = np.asarray(stations, dtype=np.float64)
    a = np.asarray(areas, dtype=np.float64)
    v = np.asarray(valid, dtype=bool)
    if len(s) < 2:
        return 0.0
    pair = v[:-1] & v[1:]
    return float(np.sum(((a[:-1] + a[1:]) / 2.0 * np.diff(s))[pair]))


def corridor_volumes(
    stations: np.ndarray,
    regions: np.ndarray,
    cut: np.ndarray,
    fill: np.ndarray,
    topsoil: np.ndarray,
    flags: np.ndarray,
) -> Volumes:
    """Cut, fill and topsoil volumes per region and in total. The arrays hold one entry per section, in sweep
    order (by station, and by region where two sections share a station)."""
    s = np.asarray(stations, dtype=np.float64)
    region = np.asarray(regions, dtype=np.int64)
    valid = (np.asarray(flags, dtype=np.int64) & FLAG_NO_GROUND) == 0
    per_region: list[RegionVolumes] = []
    for index in sorted(set(region.tolist())):
        mask = region == index
        rs = s[mask]
        ok = valid[mask]
        per_region.append(
            RegionVolumes(
                region=int(index),
                station_from=float(rs[0]),
                station_to=float(rs[-1]),
                cut_m3=average_end_area(rs, np.asarray(cut)[mask], ok),
                fill_m3=average_end_area(rs, np.asarray(fill)[mask], ok),
                topsoil_m3=average_end_area(rs, np.asarray(topsoil)[mask], ok),
            )
        )
    unique = np.concatenate([[True], np.diff(s) > 0.0]) if len(s) else np.zeros(0, dtype=bool)
    return Volumes(
        regions=tuple(per_region),
        cut_m3=float(sum(item.cut_m3 for item in per_region)),
        fill_m3=float(sum(item.fill_m3 for item in per_region)),
        topsoil_m3=float(sum(item.topsoil_m3 for item in per_region)),
        no_ground_spans=no_ground_spans(s[unique], ~valid[unique]) if len(s) else (),
    )
