"""The synthetic cases of the accuracy audit (T-309): designs with awkward values, and the same lines as the
second method (`reference.py`) draws them. The product solves a design from its PIs; the chain takes only its
start, its first bearing and the elements' lengths and radii, so a wrong tangent length does not close."""

from __future__ import annotations

import math
from dataclasses import dataclass

from accuracy.reference import Chain, Element, Profile
from coypu_design.alignment.alignment_design import (
    PI,
    VPI,
    AlignmentDesign,
    CurveCant,
    TransitionSpec,
    evaluate,
)
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.modes import Mode

GRID_E, GRID_N = -742_318.274, -1_026_954.913
"""A point of the national grid: coordinates of seven digits before the decimal point."""


@dataclass(frozen=True)
class Case:
    name: str
    design: AlignmentDesign
    alignment: Alignment
    chain: Chain
    profile: Profile


def polygon(e: float, n: float, bearing: float, legs: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """The corners of a traverse: each leg's length, then the turn (degrees, left positive) at its end."""
    points = [(e, n)]
    for length, turn in legs:
        e, n = e + length * math.cos(bearing), n + length * math.sin(bearing)
        points.append((e, n))
        bearing += math.radians(turn)
    return points


def _case(name, corners, curves, vertices, cant=(), station=0.0, mode=Mode.HEAVY_RAIL) -> Case:
    """`curves` gives (radius, kind, entry length, exit length) for each corner between the ends."""
    pis = [PI(*corners[0], None)]
    for (e, n), (radius, kind, entry, leave) in zip(corners[1:-1], curves, strict=True):
        pis.append(PI(e, n, radius, TransitionSpec(kind, entry), TransitionSpec(kind, leave)))
    pis.append(PI(*corners[-1], None))
    design = AlignmentDesign(
        id=name,
        name=name,
        mode=mode,
        station_start=station,
        pis=tuple(pis),
        vpis=tuple(VPI(s, h, r) for s, h, r in vertices),
        cant=tuple(CurveCant(i, d) for i, d in cant),
    )
    alignment = evaluate(design)
    elements = []
    for segment in alignment.horizontal.segments:
        kind = {"cubic_parabola": "cubic"}.get(segment.kind, segment.kind)
        k0, k1 = segment.curvature_start, segment.curvature_end
        if kind == "cubic":  # its element meets the arc's radius, not its own end curvature
            k0, k1 = (_arc(curves, k0), 0.0) if segment.is_exit else (0.0, _arc(curves, k1))
        elements.append(Element(kind, segment.length, k0, k1))
    (e0, n0), (e1, n1) = corners[0], corners[1]
    chain = Chain(e0, n0, math.atan2(n1 - n0, e1 - e0), station, tuple(elements))
    return Case(name, design, alignment, chain, Profile(tuple((s, h, r or 0.0) for s, h, r in vertices)))


def _arc(curves, own: float) -> float:
    """The curvature of the arc a cubic parabola meets: the design's radius nearest above its own."""
    radius = max((r for r, *_ in curves if r <= 1.0 / abs(own) * (1.0 + 1e-9)), default=1.0 / abs(own))
    return math.copysign(1.0 / radius, own)


def main_line() -> Case:
    corners = polygon(GRID_E, GRID_N, 0.7123, [(1400.0, 6.5), (1900.0, -11.25), (1300.0, 0.0)])
    vertices = [(12_700.0, 181.234, None), (14_000.0, 189.034, 10_000.0), (15_200.0, 175.834, 15_000.0)]
    vertices.append((17_290.0, 176.0, None))
    curves = [(10_000.0, "clothoid", 60.0, 60.0), (1_900.0, "clothoid", 180.0, 165.0)]
    return _case("main_line", corners, curves, vertices, [(1, 20.0), (2, 110.0)], station=12_700.0)


def reverse_curves(kind: str = "clothoid") -> Case:
    """Two curves of opposite hand whose transitions meet with no straight between, on 40 ‰ grades."""
    corners = polygon(GRID_E, GRID_N, -2.9, [(400.0, 41.0), (347.0, -38.0), (500.0, 0.0)])
    curves = [(300.0, kind, 95.0, 90.0), (315.0, kind, 90.0, 100.0)]
    trial = _case("trial", corners, curves, [(0.0, 0.0, None), (900.0, 0.0, None)])
    # the middle leg shortened until the exit of the first and the entry of the second curve touch
    lengths = [s.length for s in trial.alignment.horizontal.segments]
    kinds = [s.kind for s in trial.alignment.horizontal.segments]
    between = lengths[4] if kinds[4] == "line" else 0.0
    corners = polygon(GRID_E, GRID_N, -2.9, [(400.0, 41.0), (347.0 - between, -38.0), (500.0, 0.0)])
    vertices = [(0.0, 200.0, None), (420.0, 216.8, 2_500.0), (1_150.0, 187.6, None)]
    return _case(f"reverse_{kind}", corners, curves, vertices, [(1, 150.0), (2, 140.0)])


def tram() -> Case:
    """A tram line: R 20 m with no transition, R 25 m with 10 m clothoids, and 60 ‰ grades."""
    corners = polygon(458_213.771, 5_561_402.308, 1.234, [(60.0, 88.0), (70.0, -75.0), (80.0, 0.0)])
    curves = [(20.0, "none", 0.0, 0.0), (25.0, "clothoid", 10.0, 12.0)]
    vertices = [(0.0, 210.0, None), (55.0, 213.3, 300.0), (130.0, 208.8, 500.0), (185.0, 209.0, None)]
    return _case("tram", corners, curves, vertices, [(2, 60.0)], mode=Mode.LIGHT_RAIL_TRAM)


def far_line() -> Case:
    """A curve of R 1 000 m behind a straight of 30 km."""
    corners = polygon(GRID_E, GRID_N, 0.4, [(30_000.0, -25.0), (900.0, 0.0)])
    vertices = [(400_000.0, 200.0, None), (430_000.0, 260.0, 20_000.0), (430_860.0, 262.0, None)]
    curves = [(1_000.0, "clothoid", 120.0, 120.0)]
    return _case("far_line", corners, curves, vertices, [(1, 100.0)], station=400_000.0)


def all_cases() -> list[Case]:
    kinds = ("clothoid", "bloss", "cubic_parabola")
    return [main_line(), *(reverse_curves(kind) for kind in kinds), tram(), far_line()]
