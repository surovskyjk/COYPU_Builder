"""The height of a parallel track (T-309, finding F495): in each cross-section normal to the main track's axis
both tracks have the same rail level. Both plans and both profiles are drawn here by the second method from
the elements the two designs have, and the cross-section meets the parallel at the foot its search finds."""

from __future__ import annotations

import math
from dataclasses import replace

import numpy as np
import pytest

from accuracy.cases import GRID_E, GRID_N, all_cases, polygon
from accuracy.check import within
from accuracy.reference import Chain, Element, Profile
from coypu_design.alignment.alignment_design import (
    PI,
    VPI,
    AlignmentDesign,
    Evaluation,
    TransitionSpec,
    evaluate_full,
)
from coypu_design.alignment.parallel import ParallelExtent, SpacingRule, derive_parallel_full
from coypu_kernel.modes import Mode

CASES = {case.name: case for case in all_cases()}
NEED_MM = 2.0
CURVE_NEED_MM = 5.0
"""The need where a joint of the plan lies under a vertical curve."""


def drawn(evaluation: Evaluation) -> tuple[Chain, Profile]:
    """The plan and the profile of a design by the second method."""
    pis, segments = evaluation.design.pis, evaluation.alignment.horizontal.segments
    arcs = [s.curvature_start if s.kind == "arc" else None for s in segments]
    elements = []
    for k, segment in enumerate(segments):
        k0, k1, kind = segment.curvature_start, segment.curvature_end, segment.kind
        if kind == "cubic_parabola":  # its element meets the arc's radius, not its own end curvature
            kind = "cubic"
            k0, k1 = (arcs[k - 1], 0.0) if segment.is_exit else (0.0, arcs[k + 1])
        elements.append(Element(kind, segment.length, k0, k1))
    heading = math.atan2(pis[1].n - pis[0].n, pis[1].e - pis[0].e)
    chain = Chain(pis[0].e, pis[0].n, heading, evaluation.alignment.station_start, tuple(elements))
    return chain, Profile(tuple((v.station, v.height, v.radius or 0.0) for v in evaluation.design.vpis))


def strays(main: Evaluation, track: Evaluation, count: int = 60) -> list[tuple[float, float]]:
    """(station of the main track, height of the parallel less the main track's) at cross-sections `count` of
    them apart over the line, at the joints of the plan, inside the transitions and about the curves."""
    axis, profile = drawn(main)
    other, heights = drawn(track)
    joints = axis.joints()
    stations = set(np.linspace(axis.station, axis.end, count + 1))
    for a, b, element in zip(joints[:-1], joints[1:], axis.elements, strict=True):
        if element.kind != "line":
            stations.update(np.linspace(a, b, 13))
    for k in range(1, len(profile.vertices) - 1):
        at, half = profile.vertices[k][0], profile.half(k)
        stations.update(np.linspace(at - half, at + half, 13))
    found = []
    for s in sorted(stations):
        e, n, _, _ = axis.at(float(s))
        foot, _ = other.nearest(e, n)
        if other.station + 1e-6 < foot < other.end - 1e-6:
            found.append((float(s), heights.height(foot) - profile.height(float(s))))
    return found


def worst_mm(main: Evaluation, track: Evaluation) -> float:
    return 1e3 * max(abs(stray) for _, stray in strays(main, track))


def line(
    radius: float,
    degrees: float,
    straight: float,
    transition: float,
    kind: str = "clothoid",
    grade: float = 0.04,
    curve: tuple[str, float, float] | None = None,
) -> Evaluation:
    """A curve between two straights on a grade; `curve` rounds a change to another grade with a vertical
    curve at the joint it names (its joint, radius and second grade)."""
    turn = math.radians(degrees)
    shift = transition**2 / (24.0 * radius)
    leg = straight + (radius + shift) * math.tan(turn / 2.0) + transition / 2.0
    corners = polygon(GRID_E, GRID_N, 0.7, [(leg, degrees), (leg, 0.0)])
    spec = TransitionSpec(kind, transition) if transition else TransitionSpec("none", 0.0)
    design = AlignmentDesign(
        id="main",
        name="Main",
        mode=Mode.HEAVY_RAIL,
        station_start=0.0,
        pis=(PI(*corners[0], None), PI(*corners[1], radius, spec, spec), PI(*corners[2], None)),
        vpis=(VPI(0.0, 200.0), VPI(50.0, 200.0)),
    )
    joints = [float(s) for s in evaluate_full(design).alignment.horizontal.stations]
    end = joints[-1]
    vpis = [VPI(0.0, 200.0), VPI(end, 200.0 + grade * end)]
    if curve is not None:
        place, rounding, after = curve
        at = {"ts": joints[1], "before": joints[1] - 7.0, "sc": joints[-3], "middle": end / 2.0}[place]
        top = 200.0 + grade * at
        vpis = [vpis[0], VPI(at, top, rounding), VPI(end, top + after * (end - at))]
    return evaluate_full(replace(design, vpis=tuple(vpis)))


def beside(main: Evaluation, side: int, spacing: float, extent: ParallelExtent | None = None) -> Evaluation:
    track = derive_parallel_full(main.design, SpacingRule(spacing), side, extent=extent)
    assert isinstance(track, Evaluation), track
    return track


LINES = [
    # radius, turn, transition and its kind, spacing, grade
    (25.0, 75.0, 10.0, "clothoid", 3.0, 0.08),
    (25.0, 75.0, 0.0, "none", 3.0, 0.06),
    (60.0, 90.0, 25.0, "clothoid", 3.0, 0.06),
    (300.0, 90.0, 100.0, "clothoid", 4.0, 0.04),
    (300.0, 90.0, 100.0, "bloss", 4.0, 0.04),
    (300.0, 40.0, 100.0, "cubic_parabola", 4.0, 0.02),
    (1000.0, 60.0, 120.0, "clothoid", 4.0, 0.005),
]


@pytest.mark.parametrize("side", [1, -1], ids=["left", "right"])
@pytest.mark.parametrize("straight", [100.0, 500.0, 900.0])
def test_a_parallel_is_level_with_its_main_track_in_each_cross_section(straight, side):
    """With points only where the main track has them, 86 mm at R 300 m and 154 mm at worst."""
    for radius, degrees, transition, kind, spacing, grade in LINES:
        main = line(radius, degrees, straight, transition, kind, grade)
        track = beside(main, side, spacing)
        name = f"height of a parallel, R {radius:g} m, {1e3 * grade:g} permille, {kind}, {straight:g} m"
        within(name, worst_mm(main, track), NEED_MM)


@pytest.mark.parametrize("side", [1, -1], ids=["left", "right"])
@pytest.mark.parametrize("place", ["before", "ts", "sc", "middle"])
def test_a_vertical_curve_over_a_joint_keeps_the_level(place, side):
    lines = [
        (300.0, 90.0, 100.0, 4.0, 0.04, 3000.0, -0.02),
        (300.0, 90.0, 0.0, 4.0, 0.04, 3000.0, -0.02),
        (60.0, 90.0, 25.0, 3.0, 0.06, 1000.0, -0.04),
        (25.0, 75.0, 10.0, 3.0, 0.06, 300.0, -0.03),
    ]
    for radius, degrees, transition, spacing, grade, rounding, after in lines:
        main = line(radius, degrees, 200.0, transition, grade=grade, curve=(place, rounding, after))
        track = beside(main, side, spacing)
        name = f"height of a parallel, a curve of {rounding:g} m over a joint ({place}), R {radius:g} m"
        within(name, worst_mm(main, track), CURVE_NEED_MM)


@pytest.mark.parametrize(
    ("name", "side"),
    [
        ("main_line", 1),
        ("main_line", -1),
        ("reverse_clothoid", 1),
        ("reverse_bloss", 1),
        ("tram", 1),
        ("tram", -1),
    ],
)
def test_the_lines_of_the_audit_have_level_parallels(name, side):
    main = evaluate_full(CASES[name].design)
    within(f"height of a parallel, {name}", worst_mm(main, beside(main, side, 3.0)), CURVE_NEED_MM)


def test_a_parallel_of_a_parallel_and_one_of_a_part_are_level_too():
    main = line(300.0, 90.0, 500.0, 100.0)
    second = beside(main, 1, 4.0)
    third = beside(second, 1, 4.0)
    within("height of a parallel of a parallel, against its own", worst_mm(second, third), NEED_MM)
    within("height of a parallel of a parallel, against the first", worst_mm(main, third), 2.0 * NEED_MM)
    assert len(third.design.vpis) == len(second.design.vpis), "the points of a derivation are made anew"
    part = beside(main, -1, 4.0, ParallelExtent(450.0, 1150.0))
    within("height of a parallel with its own extent", worst_mm(main, part), NEED_MM)


def test_an_arc_steepens_the_parallel_by_the_ratio_of_the_radii():
    """i · R / (R - d) on the inside of an arc, and the main track's grade on the straights, but for the
    rounding of the touching curves (2e-7 over 500 m is 0.1 mm)."""
    main = line(300.0, 90.0, 500.0, 100.0)
    _, profile = drawn(beside(main, 1, 4.0))
    grades = [profile.grade(k) for k in range(len(profile.vertices) - 1)]
    assert grades[0] == pytest.approx(0.04, abs=1e-6) and grades[-1] == pytest.approx(0.04, abs=1e-6)
    assert max(grades) == pytest.approx(0.04 * 300.0 / 296.0, abs=1e-6)


def test_a_level_line_and_a_straight_one_get_no_points_of_their_own():
    assert len(beside(line(300.0, 90.0, 500.0, 100.0, grade=0.0), 1, 4.0).design.vpis) == 2
    gentle = beside(line(1000.0, 60.0, 500.0, 120.0, grade=0.04), 1, 4.0)
    assert 2 < len(gentle.design.vpis) <= 8
    assert all(vpi.derived for vpi in gentle.design.vpis[1:-1])
    assert not gentle.design.vpis[0].derived and not gentle.design.vpis[-1].derived
