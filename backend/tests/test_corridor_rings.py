"""T-224 A, round 4: a lobe ring is reduced by area, never by count. Each removed vertex takes its triangle of
area with it, so the reduced ring keeps the lobe's area within `LOBE_AREA_RELATIVE`; corners are the last
points to go, and a topsoil line keeps its ends.
"""

from __future__ import annotations

import numpy as np

from coypu_io_mesh.corridor_solids import LOBE_AREA_RELATIVE, _reduce, signed_area, simplify_ring


def _l_shape() -> np.ndarray:
    return np.array([[0.0, 0.0], [3.0, 0.0], [3.0, 1.0], [1.0, 1.0], [1.0, 2.0], [0.0, 2.0]])


def _has_point(ring: np.ndarray, point: np.ndarray) -> bool:
    return bool(np.any(np.all(np.abs(ring - point) <= 1e-9, axis=1)))


def test_a_lobe_keeps_every_corner_and_its_area() -> None:
    corners = _l_shape()
    ring = simplify_ring(corners)
    for corner in corners:
        assert _has_point(ring, corner), corner
    assert abs(abs(signed_area(ring)) - 4.0) <= LOBE_AREA_RELATIVE * 4.0


def test_collinear_points_go_and_the_area_stays() -> None:
    edge = np.linspace(0.0, 2.0, 9)[:-1]
    square = np.vstack(
        [
            np.column_stack([edge, np.zeros_like(edge)]),
            np.column_stack([np.full_like(edge, 2.0), edge]),
            np.column_stack([2.0 - edge, np.full_like(edge, 2.0)]),
            np.column_stack([np.zeros_like(edge), 2.0 - edge]),
        ]
    )
    ring = simplify_ring(square)
    assert len(ring) == 4
    assert abs(abs(signed_area(ring)) - 4.0) <= LOBE_AREA_RELATIVE * 4.0


def test_a_dense_circle_keeps_every_point_when_no_vertex_is_cheap() -> None:
    angles = np.linspace(0.0, 2.0 * np.pi, 361)[:-1]
    circle = np.column_stack([np.cos(angles), np.sin(angles)])
    ring = simplify_ring(circle)
    assert len(ring) == len(circle)
    assert abs(abs(signed_area(ring)) - abs(signed_area(circle))) <= 1e-12


def test_a_lobe_is_returned_counter_clockwise() -> None:
    clockwise = _l_shape()[::-1]
    assert signed_area(simplify_ring(clockwise)) > 0.0


def test_a_topsoil_line_keeps_its_ends() -> None:
    line = np.column_stack([np.linspace(0.0, 7.0, 40), np.sin(np.linspace(0.0, 3.0, 40))])
    kept = _reduce(line, False, 1e-3)
    assert len(kept) < len(line)
    assert np.array_equal(kept[0], line[0])
    assert np.array_equal(kept[-1], line[-1])
