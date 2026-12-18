"""T-224 A, round 4: a lobe ring is reduced by area, never by count. Each removed vertex takes its triangle of
area with it, so the reduced ring keeps the lobe's area within `LOBE_AREA_RELATIVE`; corners are the last
points to go, and a topsoil line keeps its ends.

T-247: the reduction runs in vectorised passes over many lines at once. A pass never drops two neighbours, a
point whose triangle is over the budget never goes, and a line's result does not depend on the lines reduced
with it.
"""

from __future__ import annotations

import numpy as np

from coypu_io_mesh.corridor_solids import (
    LOBE_AREA_RELATIVE,
    _drop_pass,
    _reduce,
    _reduce_many,
    signed_area,
    simplify_ring,
    simplify_rings,
)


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


def test_a_point_whose_triangle_is_over_the_budget_is_kept_and_one_under_it_goes() -> None:
    budget = 1e-3
    for factor, kept in ((1.01, True), (0.99, False)):
        height = factor * budget  # the triangle of (0, 0), (1, height), (2, 0) has the area `height`
        line = np.array([[0.0, 0.0], [1.0, height], [2.0, 0.0]])
        assert len(_reduce(line, False, budget)) == (3 if kept else 2), factor
        depth = factor * LOBE_AREA_RELATIVE * 4.0  # a dent of this triangle in a 2 m square's bottom edge
        square = np.array([[0.0, 0.0], [1.0, -depth], [2.0, 0.0], [2.0, 2.0], [0.0, 2.0]])
        ring = simplify_ring(square)
        assert _has_point(ring, square[1]) is kept, factor
        assert len(ring) == (5 if kept else 4), factor


def _ring_of(points: int, seed: int, noise: float) -> np.ndarray:
    rng = np.random.default_rng(seed)
    angles = np.sort(rng.uniform(0.0, 2.0 * np.pi, points))
    radius = 10.0 + noise * rng.standard_normal(points)
    return np.column_stack([radius * np.cos(angles), radius * np.sin(angles)])


def _adjacent(dropped: np.ndarray, count: int) -> bool:
    places = set(dropped.tolist())
    return any((place + 1) % count in places for place in places)


def test_a_pass_never_drops_two_neighbours() -> None:
    edge = np.linspace(0.0, 2.0, 41)[:-1]
    square = np.vstack(
        [
            np.column_stack([edge, np.zeros_like(edge)]),
            np.column_stack([np.full_like(edge, 2.0), edge]),
            np.column_stack([2.0 - edge, np.full_like(edge, 2.0)]),
            np.column_stack([np.zeros_like(edge), 2.0 - edge]),
        ]
    )
    lines = [square, _ring_of(300, 1, 1e-6), _ring_of(301, 2, 1e-9)]
    for line in lines:
        count = len(line)
        left = np.array([abs(signed_area(line))])
        dropped = _drop_pass(
            line[:, 0].copy(),
            line[:, 1].copy(),
            np.zeros(count, dtype=np.int64),
            np.arange(count),
            True,
            left,
        )
        assert dropped.size >= count // 5
        assert not _adjacent(dropped, count)


def test_a_noisy_ring_loses_at_most_its_budget_and_keeps_three_points() -> None:
    for seed in range(20):
        ring = _ring_of(400, seed, 1e-7)
        if signed_area(ring) < 0.0:
            ring = ring[::-1]
        area = signed_area(ring)
        reduced = simplify_ring(ring)
        assert 3 <= len(reduced) < len(ring)
        assert abs(signed_area(reduced) - area) <= LOBE_AREA_RELATIVE * area * (1.0 + 1e-9), seed


def test_lines_reduced_together_are_each_the_line_reduced_alone() -> None:
    rings = [_ring_of(50 + 7 * k, k, 1e-6) for k in range(12)] + [_l_shape()]
    together = simplify_rings(rings)
    for ring, reduced in zip(rings, together, strict=True):
        assert np.array_equal(reduced, simplify_ring(ring))
    lines = [
        np.column_stack([np.linspace(0.0, 7.0, 40 + k), np.sin(np.linspace(0.0, 3.0, 40 + k))])
        for k in range(5)
    ]
    # a zigzag's points all have the same triangle, so which of them go first is the order's tie-break; the
    # three points before it make its first point odd among all the points
    zigzag = np.column_stack([np.arange(11.0), np.arange(11) % 2.0])
    lines.extend([np.array([[0.0, 0.0], [1.0, 1.0], [2.0, 0.0]]), zigzag])
    budgets = [1e-3 * (k + 1) for k in range(5)] + [0.5, 2.5]
    for line, budget, reduced in zip(lines, budgets, _reduce_many(lines, False, budgets), strict=True):
        assert np.array_equal(reduced, _reduce(line, False, budget))
    assert 3 < len(_reduce(zigzag, False, 2.5)) < len(zigzag)
