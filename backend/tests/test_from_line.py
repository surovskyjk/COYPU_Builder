"""A drawn line read as straights and arcs, and made a design (T-283, contract 4, acceptance 3)."""

from __future__ import annotations

import math

import numpy as np
import pytest

from coypu_design.alignment.from_line import ARC_VERTICES, design_from_line, read_line
from coypu_kernel.messages import MessageError
from coypu_kernel.modes import Mode

E0, N0 = -740123.456, -1040987.654
"""A Křovák corner: seven digits before the point, where a badly scaled fit loses its precision."""


def arc_points(centre, radius, start, sweep, count) -> np.ndarray:
    angles = start + sweep * np.arange(count + 1) / count
    return np.asarray(centre) + radius * np.column_stack([np.cos(angles), np.sin(angles)])


def straight_arc_straight(radius: float, turn: float, count: int, side: float = 1.0) -> np.ndarray:
    """200 m of straight to the east, an arc, and 150 m of straight, moved to the corner."""
    centre = np.array([200.0, side * radius])
    arc = arc_points(centre, radius, -side * math.pi / 2, side * turn, count)
    heading = side * turn
    end = arc[-1] + 150.0 * np.array([math.cos(heading), math.sin(heading)])
    return np.vstack([[0.0, 0.0], arc, end]) + np.array([E0, N0])


def made(points: np.ndarray, tolerance: float = 0.02):
    return design_from_line(
        id="d", name="d", mode=Mode.HEAVY_RAIL, points=points, tolerance=tolerance, end_heights=(200.0, 201.0)
    )


@pytest.mark.parametrize("side", [1.0, -1.0])
@pytest.mark.parametrize(("radius", "count"), [(300.0, 12), (300.0, 200), (25.0, 9), (2500.0, 40)])
def test_a_flattened_arc_between_straights_is_one_curve(radius: float, count: int, side: float) -> None:
    result = made(straight_arc_straight(radius, math.radians(50.0), count, side))
    assert [element.kind for element in result.reading.elements] == ["line", "arc", "line"]
    arc = result.reading.elements[1]
    assert arc.radius == pytest.approx(side * radius, rel=1e-6)
    assert [pi.radius for pi in result.design.pis] == [None, pytest.approx(radius, rel=1e-6), None]
    assert result.deviation_m < 1e-4
    assert result.evaluation.alignment.length == pytest.approx(350.0 + radius * math.radians(50.0), abs=1e-3)
    assert [vpi.height for vpi in result.design.vpis] == [200.0, 201.0]


def test_a_line_digitised_by_hand_stays_within_the_tolerance() -> None:
    noise = np.random.default_rng(7).uniform(-0.03, 0.03, size=(42, 2))
    points = straight_arc_straight(400.0, math.radians(40.0), 39) + noise[:42]
    result = made(points, tolerance=0.1)
    arcs = [element for element in result.reading.elements if element.kind == "arc"]
    assert len(arcs) == 1
    assert arcs[0].radius == pytest.approx(400.0, rel=0.02)
    assert result.deviation_m < 0.2


def test_a_corner_is_a_pi_with_no_radius_and_a_square_is_no_circle() -> None:
    square = np.array([[0.0, 0.0], [100.0, 0.0], [100.0, 100.0], [0.0, 100.0]])
    assert len(square) == ARC_VERTICES
    reading = read_line(square, 0.02)
    assert [element.kind for element in reading.elements] == ["line", "line", "line"]
    assert [pi.radius for pi in reading.pis] == [None] * 4
    assert (reading.pis[1].e, reading.pis[1].n) == pytest.approx((100.0, 0.0))


def test_a_reverse_curve_with_no_straight_between_gets_a_pi_on_the_common_tangent() -> None:
    first = arc_points((0.0, 200.0), 200.0, -math.pi / 2, math.radians(40.0), 30)
    heading = math.radians(40.0)
    centre = first[-1] - 300.0 * np.array([-math.sin(heading), math.cos(heading)])
    second = arc_points(centre, 300.0, math.pi / 2 + heading, -math.radians(30.0), 30)
    result = made(np.vstack([first, second[1:]]))
    assert [element.radius for element in result.reading.elements] == [
        pytest.approx(200.0),
        pytest.approx(-300.0),
    ]
    assert result.deviation_m < 0.001


def test_an_arc_past_half_a_circle_is_split_into_pis_that_hold_it() -> None:
    result = made(arc_points((0.0, 0.0), 50.0, 0.0, math.radians(270.0), 90))
    assert [element.kind for element in result.reading.elements] == ["arc"]
    assert len(result.design.pis) == 5
    assert result.deviation_m < 0.001


def test_vertices_on_a_straight_add_no_pi() -> None:
    points = np.column_stack([np.linspace(0.0, 500.0, 60), np.linspace(0.0, 250.0, 60)])
    reading = read_line(points, 0.02)
    assert [element.kind for element in reading.elements] == ["line"]
    assert len(reading.pis) == 2


def test_a_line_of_one_point_is_refused_by_key() -> None:
    with pytest.raises(MessageError) as caught:
        read_line(np.array([[1.0, 1.0], [1.0, 1.0]]), 0.02)
    assert caught.value.key == "from_line.too_short"
