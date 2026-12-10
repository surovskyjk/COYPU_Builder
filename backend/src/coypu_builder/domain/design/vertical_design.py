"""Vertical design from VPIs: grade lines through the VPIs with circular vertical curves by radius.

A circular vertical curve of radius R between grades g1 and g2 has length L = R |g2 − g1|. The domain's
`VerticalAlignment` evaluates it as the parabola of that same length (the convention the LandXML reader uses
for CircCurve), so the curve is tangent to both grade lines at its ends. A VPI keeps its height outside its
curve; inside the curve the profile passes below or above it, by the curve's apex offset.
"""

from __future__ import annotations

import math

import numpy as np

from coypu_builder.domain.geometry.vertical import VerticalAlignment, VerticalCurve

OVERLAP_EPS_M = 1e-9


def _overlap_sentence(i: int, n: int, half: float, span: float) -> str:
    """The overlap of the curves on the grade between VPI i and VPI i+1, with the sum and the remedy."""
    over = half - span
    sum_text = f"their half lengths total {half:.1f} m across a {span:.1f} m gap"
    remedy = f"reduce a radius or move the VPIs {over:.1f} m apart"
    if i == 0:
        return f"the vertical curve at VPI 1 runs {over:.1f} m past the start VPI ({sum_text}); {remedy}"
    if i + 1 == n - 1:
        return f"the vertical curve at VPI {i} runs {over:.1f} m past the end VPI ({sum_text}); {remedy}"
    return f"the vertical curves at VPI {i} and VPI {i + 1} overlap by {over:.1f} m ({sum_text}); {remedy}"


def build_vertical(
    stations: list[float],
    heights: list[float],
    radii: list[float | None],
    station_start: float,
    station_end: float | None,
) -> tuple[VerticalAlignment | None, list[tuple[int, str]]]:
    """(profile, issues). `issues` pairs a VPI index with a sentence. The profile is None if any is."""
    issues: list[tuple[int, str]] = []
    n = len(stations)
    if n < 2:
        return None, [(0, "a design needs a start VPI and an end VPI")]
    for i, (s, h) in enumerate(zip(stations, heights, strict=True)):
        if not (math.isfinite(s) and math.isfinite(h)):
            issues.append((i, f"VPI {i} has a non-finite station or height"))
    if issues:
        return None, issues
    for i in range(1, n):
        if not stations[i] > stations[i - 1]:
            issues.append((i, f"VPI {i} at station {stations[i]:.3f} m is not after VPI {i - 1}"))
    if issues:
        return None, issues
    if station_end is not None:
        for i, s in enumerate(stations):
            if s < station_start - OVERLAP_EPS_M or s > station_end + OVERLAP_EPS_M:
                issues.append((i, f"VPI {i} at station {s:.3f} m lies outside the alignment"))
    if radii[0] is not None or radii[-1] is not None:
        issues.append((0 if radii[0] is not None else n - 1, "the first and last VPI cannot carry a curve"))
    for i in range(1, n - 1):
        r = radii[i]
        if r is not None and not (math.isfinite(r) and r > 0.0):
            issues.append((i, f"VPI {i} has radius {r:g} m, which is not a positive radius"))
    if issues:
        return None, issues

    grades = [(heights[i + 1] - heights[i]) / (stations[i + 1] - stations[i]) for i in range(n - 1)]
    lengths = [0.0] * n
    curves = []
    for i in range(1, n - 1):
        r = radii[i]
        if r is None:
            continue
        length = r * abs(grades[i] - grades[i - 1])
        if length <= 0.0:
            continue
        lengths[i] = length
        curves.append(VerticalCurve(stations[i], length, "circular", r))
    for i in range(n - 1):
        span = stations[i + 1] - stations[i]
        half = lengths[i] / 2.0 + lengths[i + 1] / 2.0
        if half > span + OVERLAP_EPS_M:
            issues.append((i, _overlap_sentence(i, n, half, span)))
    if issues:
        return None, issues
    profile = VerticalAlignment(np.array(stations), np.array(heights), tuple(curves))
    return profile, []


def derive_vpis(
    vertical: VerticalAlignment,
) -> tuple[list[float], list[float], list[float | None], list[str]]:
    """Stations, heights, radii and kinds of a profile's PVIs. A radius is L / |Δg| of the curve at that PVI;
    the kind is the source curve's ("parabolic" for a ParaCurve, "circular" otherwise)."""
    stations = [float(s) for s in vertical.pvi_stations]
    heights = [float(h) for h in vertical.pvi_elevations]
    halves = vertical.curve_half_lengths()
    grades = vertical.grades
    kind_at: dict[int, str] = {}
    for curve in vertical.curves:
        i = int(np.argmin(np.abs(vertical.pvi_stations - curve.station)))
        kind_at[i] = curve.kind
    radii: list[float | None] = []
    kinds: list[str] = []
    for i in range(len(stations)):
        kinds.append("parabolic" if kind_at.get(i) == "parabolic" else "circular")
        if 0 < i < len(stations) - 1 and halves[i] > 0.0:
            change = abs(float(grades[i] - grades[i - 1]))
            radii.append(2.0 * float(halves[i]) / change if change > 0.0 else math.inf)
        else:
            radii.append(None)
    return stations, heights, radii, kinds
