"""The audit's points along an axis (T-309, contract 1): position, bearing, curvature, height, rail heads and
the station of a point, against the second method of `reference.py`."""

from __future__ import annotations

import math
import random

import numpy as np
import pytest

from accuracy.cases import Case, all_cases
from accuracy.check import within
from coypu_kernel.lrs import frames, project_xy, to_xyz

CASES = {case.name: case for case in all_cases()}
HALF_BASE_M = 0.75


@pytest.fixture(params=list(CASES))
def case(request) -> Case:
    return CASES[request.param]


def test_a_solved_line_is_the_line_the_second_method_draws(case):
    line, chain = case.alignment.horizontal, case.chain
    stations = np.unique(
        np.concatenate([line.stations, np.linspace(line.station_start, line.station_end, 41)])
    )
    expected = np.array([chain.at(float(s)) for s in stations])
    found = line.point(stations)
    within("position", 1e3 * float(np.hypot(*(found - expected[:, :2]).T).max()), 0.001)
    turned = np.remainder(line.heading(stations) - expected[:, 2] + math.pi, 2.0 * math.pi) - math.pi
    within("bearing", float(np.abs(turned).max()) * 200.0 / math.pi, 1e-6, "gon")
    middles = 0.5 * (line.stations + np.append(line.stations[1:], line.station_end))
    bends = np.array([chain.at(float(s))[3] for s in middles])
    within("curvature", float(np.abs(line.curvature(middles) - bends).max()), 1e-12, "1/m")
    e, n, _, _ = chain.at(chain.end)
    last = case.design.pis[-1]
    within("closure at the last point", 1e3 * math.hypot(e - last.e, n - last.n), 0.001)


def test_the_height_is_the_parabolas_and_the_circle_is_nearer_than_a_track_is_laid(case):
    stations = np.linspace(case.design.vpis[0].station, case.design.vpis[-1].station, 700)
    found = case.alignment.vertical.elevation(stations)
    worst = max(abs(h - case.profile.height(float(s))) for h, s in zip(found, stations, strict=True))
    within("height", 1e3 * worst, 0.001)
    for k in range(1, len(case.profile.vertices) - 1):
        at, _, radius = case.profile.vertices[k]
        half = 1.1 * case.profile.half(k)
        apart = max(
            abs(case.profile.height(s) - case.profile.circle_height(k, s))
            for s in np.linspace(at - half, at + half, 300)
        )
        within(f"parabola from the circle of R {radius:g} m", 1e3 * apart, 1.0)


def test_the_low_rail_keeps_the_profile_and_the_high_rail_stands_the_cant_above_it(case):
    line = case.alignment
    stations = np.linspace(line.station_start, line.station_end, 900)
    left = to_xyz(line, stations, HALF_BASE_M, 0.0)
    right = to_xyz(line, stations, -HALF_BASE_M, 0.0)
    profile = np.array([case.profile.height(float(s)) for s in stations])
    cant = _cant_by_hand(case, stations)
    left_curve = np.array([case.chain.at(float(s))[3] for s in stations]) >= 0.0
    low = np.where(left_curve, left[:, 2], right[:, 2])
    high = np.where(left_curve, right[:, 2], left[:, 2])
    within("the low rail from the profile", 1e3 * float(np.abs(low - profile).max()), 0.001)
    within("the high rail from its cant", 1e3 * float(np.abs(high - low - cant).max()), 0.2)


def _cant_by_hand(case: Case, stations: np.ndarray) -> np.ndarray:
    """The cant in metres: whole in each arc and none on a straight; between them it grows as the curvature
    does, straight along a clothoid or a cubic parabola and by 3t² - 2t³ along a Bloss curve."""
    joints = case.chain.joints()
    out = np.zeros(len(stations))
    arcs = [k for k, element in enumerate(case.chain.elements) if element.kind == "arc"]
    for given in case.design.cant:
        k = arcs[given.pi_index - 1]
        d = given.cant_mm / 1e3
        knots = [joints[k - 1], joints[k], joints[k + 1], joints[k + 2]]
        share = np.interp(stations, knots, [0.0, 1.0, 1.0, 0.0])
        out += d * (share**2 * (3.0 - 2.0 * share) if case.chain.elements[k - 1].kind == "bloss" else share)
    return out


@pytest.mark.parametrize("name", [name for name in CASES if name != "far_line"])
def test_the_station_of_a_point_is_found_up_to_the_centre_of_its_curve(name):
    case = CASES[name]
    draw = random.Random(309)
    worst = 0.0
    for _ in range(40):
        s = draw.uniform(case.chain.station, case.chain.end)
        e, n, heading, bend = case.chain.at(s)
        reach = min(60.0, 0.98 / abs(bend)) if bend else 60.0
        y = draw.uniform(-reach, reach)
        point = (e - y * math.sin(heading), n + y * math.cos(heading))
        station, offset = case.chain.nearest(*point)
        found, across = project_xy(case.alignment, np.array([point]))
        # two places of the line may lie equally near to a rounding: then only the distance is one
        assert abs(abs(across[0]) - abs(offset)) <= 1e-6, (s, y)
        if abs(offset - across[0]) <= 1e-6:
            worst = max(worst, abs(found[0] - station))
    within("the station of a point", 1e3 * worst, 0.01)


def test_the_two_hands_of_a_curve_roll_the_two_ways():
    case = CASES["reverse_clothoid"]
    joints = case.chain.joints()
    first, second = 0.5 * (joints[2] + joints[3]), 0.5 * (joints[-4] + joints[-3])
    roll = frames(case.alignment, np.array([first, second])).roll
    bends = [case.chain.at(first)[3], case.chain.at(second)[3]]
    assert bends[0] > 0.0 > bends[1]
    assert roll[0] == pytest.approx(-math.asin(0.150 / 1.5), abs=1e-15)
    assert roll[1] == pytest.approx(math.asin(0.140 / 1.5), abs=1e-15)
