"""Vertical design from VPIs: grade lines through the VPIs with vertical curves by radius, of each VPI's kind.

A circular vertical curve of radius R between grades g1 and g2 has length L = R |g2 − g1|. The domain's
`VerticalAlignment` evaluates it as the parabola of that same length (the convention the LandXML reader uses
for CircCurve), so the curve is tangent to both grade lines at its ends. A VPI keeps its height outside its
curve; inside the curve the profile passes below or above it, by the curve's apex offset.
"""

from __future__ import annotations

import math

import numpy as np

from coypu_design.message_keys import MESSAGES
from coypu_kernel.geometry.vertical import VerticalAlignment, VerticalCurve
from coypu_kernel.messages import MessageError, keyed

OVERLAP_EPS_M = 1e-9


def _overlap_error(i: int, n: int, half: float, span: float) -> MessageError:
    """The overlap of the curves on the grade between VPI i and VPI i+1, with the sum and the remedy."""
    over = half - span
    if i == 0:
        return keyed(MESSAGES, "design.overlap_start", over=float(over), half=float(half), span=float(span))
    if i + 1 == n - 1:
        return keyed(
            MESSAGES, "design.overlap_end", index=i, over=float(over), half=float(half), span=float(span)
        )
    return keyed(
        MESSAGES,
        "design.overlap_between",
        index=i,
        next=i + 1,
        over=float(over),
        half=float(half),
        span=float(span),
    )


def build_vertical(
    stations: list[float],
    heights: list[float],
    radii: list[float | None],
    station_start: float,
    station_end: float | None,
    kinds: list[str] | None = None,
) -> tuple[VerticalAlignment | None, list[tuple[int, MessageError]]]:
    """(profile, issues). `issues` pairs a VPI index with a sentence. The profile is None if any is.

    `kinds` gives each VPI's curve kind, "circular" or "parabolic", one per VPI; None builds every curve
    circular. A parabolic curve has the length a circular one of the VPI's radius would have, and no radius
    of its own, as the LandXML and IFC readers give a ParaCurve."""
    issues: list[tuple[int, MessageError]] = []
    n = len(stations)
    if n < 2:
        return None, [(0, keyed(MESSAGES, "design.too_few_vpis"))]
    for i, (s, h) in enumerate(zip(stations, heights, strict=True)):
        if not (math.isfinite(s) and math.isfinite(h)):
            issues.append((i, keyed(MESSAGES, "design.vpi_not_finite", index=i)))
    if issues:
        return None, issues
    for i in range(1, n):
        if not stations[i] > stations[i - 1]:
            issues.append(
                (
                    i,
                    keyed(
                        MESSAGES, "design.vpi_not_after", index=i, station=float(stations[i]), previous=i - 1
                    ),
                )
            )
    if issues:
        return None, issues
    if station_end is not None:
        for i, s in enumerate(stations):
            if s < station_start - OVERLAP_EPS_M or s > station_end + OVERLAP_EPS_M:
                issues.append((i, keyed(MESSAGES, "design.vpi_outside", index=i, station=float(s))))
    if radii[0] is not None or radii[-1] is not None:
        issues.append((0 if radii[0] is not None else n - 1, keyed(MESSAGES, "design.curve_ends_fixed")))
    for i in range(1, n - 1):
        r = radii[i]
        if r is not None and not (math.isfinite(r) and r > 0.0):
            issues.append((i, keyed(MESSAGES, "design.vpi_radius_not_positive", index=i, radius=float(r))))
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
        if kinds is not None and kinds[i] == "parabolic":
            curves.append(VerticalCurve(stations[i], length, "parabolic", None))
        else:
            curves.append(VerticalCurve(stations[i], length, "circular", r))
    for i in range(n - 1):
        span = stations[i + 1] - stations[i]
        half = lengths[i] / 2.0 + lengths[i + 1] / 2.0
        if half > span + OVERLAP_EPS_M:
            issues.append((i, _overlap_error(i, n, half, span)))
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
