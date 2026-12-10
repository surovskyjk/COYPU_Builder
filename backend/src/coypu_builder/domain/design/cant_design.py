"""Curve cant as a profile: each curve's cant D ramps linearly up over its entry ramp and down over its exit.

A window is (PI index, D, ramp-in start, SC, CS, ramp-out end), in absolute stations: the entry ramp runs
from the ramp-in start to the SC (the start of the arc), the exit ramp from the CS to the ramp-out end. Cant
is zero on straights and inside no ramp. A zero-length ramp is a step, drawn over EPS_STEP_M so the profile
keeps strictly increasing stations. The profile's roll is applied by `lrs.frames` (ADR 0006), not here.
"""

from __future__ import annotations

import numpy as np

from coypu_builder.domain.geometry.cant import CantProfile, RotationPivot

EPS_STEP_M = 1e-6
OVERLAP_EPS_M = 1e-9

CantWindow = tuple[int, float, float, float, float, float]


def build_cant(
    windows: list[CantWindow],
    station_start: float,
    station_end: float,
    gauge_mm: float,
    base_mm: float,
    pivot: RotationPivot,
) -> tuple[CantProfile, list[tuple[int, str]]]:
    """(profile, issues). `issues` pairs a PI index with a sentence; the profile is returned regardless."""
    issues: list[tuple[int, str]] = []
    ordered = sorted(windows, key=lambda w: (w[2], w[0]))
    for a, b in zip(ordered, ordered[1:], strict=False):
        if a[5] > b[2] + OVERLAP_EPS_M:
            issues.append((b[0], f"the cant ramps at PI {a[0]} and PI {b[0]} overlap by {a[5] - b[2]:.1f} m"))
    for w in ordered:
        if w[2] < station_start - OVERLAP_EPS_M or w[5] > station_end + OVERLAP_EPS_M:
            issues.append((w[0], f"the cant ramp at PI {w[0]} reaches outside the alignment"))

    points: list[tuple[float, float]] = [(station_start, 0.0), (station_end, 0.0)]
    for _index, cant_mm, start_in, sc, cs, end_out in windows:
        if sc - start_in > EPS_STEP_M:
            points.append((start_in, 0.0))
        else:
            points.append((sc - EPS_STEP_M, 0.0))
        points.append((sc, cant_mm))
        points.append((cs, cant_mm))
        if end_out - cs > EPS_STEP_M:
            points.append((end_out, 0.0))
        else:
            points.append((cs + EPS_STEP_M, 0.0))
    points = sorted(set(points))
    stations = [p[0] for p in points]
    values = [p[1] for p in points]
    if any(b - a <= 0.0 for a, b in zip(stations, stations[1:], strict=False)):
        issues.append((0, "cant stations are not strictly increasing"))
    profile = CantProfile(
        stations=np.asarray(stations, dtype=np.float64),
        cant_mm=np.asarray(values, dtype=np.float64),
        gauge_mm=gauge_mm,
        superelevation_base_mm=base_mm,
        pivot=pivot,
    )
    return profile, issues
