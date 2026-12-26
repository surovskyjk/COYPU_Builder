"""Curve cant as a profile: each curve's cant D ramps up over its entry ramp and down over its exit, along a
straight line or, for a Bloss ramp, a smoothstep (ADR 0006).

A window is (PI index, D, ramp-in start, SC, CS, ramp-out end), in absolute stations: the entry ramp runs
from the ramp-in start to the SC (the start of the arc), the exit ramp from the CS to the ramp-out end. Cant
is zero on straights and inside no ramp. A zero-length ramp is a step, drawn over EPS_STEP_M so the profile
keeps strictly increasing stations. The profile's roll is applied by `lrs.frames` (ADR 0006), not here.
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right

import numpy as np

from coypu_design.message_keys import MESSAGES
from coypu_kernel.geometry.cant import CantProfile, RotationPivot
from coypu_kernel.messages import said

EPS_STEP_M = 1e-6
OVERLAP_EPS_M = 1e-9

CantWindow = tuple[int, float, float, float, float, float]
RampShapes = dict[int, tuple[str | None, str | None]]
"""Per PI index, the (ramp-in, ramp-out) shapes of its cant setting, already resolved: "linear" or "bloss"
(`alignment_design._ramp_shapes` resolves a None from the transition at that end)."""


def _bloss_ranges(windows: list[CantWindow], shapes: RampShapes) -> list[tuple[float, float]]:
    """The (start, end) station range of every Bloss ramp that is longer than a step."""
    ranges: list[tuple[float, float]] = []
    for index, _cant, start_in, sc, cs, end_out in windows:
        ramp_in, ramp_out = shapes.get(index, ("linear", "linear"))
        if ramp_in == "bloss" and sc - start_in > EPS_STEP_M:
            ranges.append((start_in, sc))
        if ramp_out == "bloss" and end_out - cs > EPS_STEP_M:
            ranges.append((cs, end_out))
    return ranges


def _interval_shapes(
    stations: list[float], windows: list[CantWindow], shapes: RampShapes
) -> tuple[list[str] | None, int]:
    """(the shape of each interval between consecutive stations, the number of intervals visited). The first
    is None when no ramp is Bloss, which needs no per-interval work at all. Otherwise a Bloss ramp marks the
    intervals whose midpoints lie within it, found by bisection on the sorted midpoints, so the work is
    O(stations + windows * log(stations)) and not O(stations * windows)."""
    ranges = _bloss_ranges(windows, shapes)
    if not ranges:
        return None, 0
    mids = [0.5 * (a + b) for a, b in zip(stations, stations[1:], strict=False)]
    out = ["linear"] * len(mids)
    visits = len(mids)
    for lo, hi in ranges:
        first = bisect_left(mids, lo)
        last = bisect_right(mids, hi)
        for i in range(first, last):
            out[i] = "bloss"
        visits += last - first
    return out, visits


def build_cant(
    windows: list[CantWindow],
    station_start: float,
    station_end: float,
    gauge_mm: float,
    base_mm: float,
    pivot: RotationPivot,
    ramp_shapes: RampShapes | None = None,
) -> tuple[CantProfile, list[tuple[int, str]]]:
    """(profile, issues). `issues` pairs a PI index with a sentence; the profile is returned regardless.
    The profile carries `ramp_shapes` only when some ramp is Bloss; an all-linear profile keeps None."""
    issues: list[tuple[int, str]] = []
    ordered = sorted(windows, key=lambda w: (w[2], w[0]))
    for a, b in zip(ordered, ordered[1:], strict=False):
        if a[5] > b[2] + OVERLAP_EPS_M:
            over = a[5] - b[2]
            issues.append((b[0], said(MESSAGES, "design.cant_ramps_overlap", pi=a[0], next=b[0], over=over)))
    for w in ordered:
        if w[2] < station_start - OVERLAP_EPS_M or w[5] > station_end + OVERLAP_EPS_M:
            issues.append((w[0], said(MESSAGES, "design.cant_ramp_outside", pi=w[0])))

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
        issues.append((0, said(MESSAGES, "design.cant_stations_order")))
    shapes, _visits = _interval_shapes(stations, windows, ramp_shapes or {})
    profile = CantProfile(
        stations=np.asarray(stations, dtype=np.float64),
        cant_mm=np.asarray(values, dtype=np.float64),
        gauge_mm=gauge_mm,
        superelevation_base_mm=base_mm,
        pivot=pivot,
        ramp_shapes=tuple(shapes) if shapes is not None and "bloss" in shapes else None,
    )
    return profile, issues
