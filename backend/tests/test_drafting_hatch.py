"""Hatch lines (T-215 A, contract A12): spacing, phase through the paper origin, holes and crossing
hatches."""

from __future__ import annotations

import math

import numpy as np

from coypu_drafting.hatch import hatch_lines
from coypu_drafting.model import HatchPattern, Pen

PEN = Pen(name="grey", width_mm=0.13, colour="#888888")
SQUARE = np.array([(0.5, 0.5), (9.5, 0.5), (9.5, 9.5), (0.5, 9.5)], dtype=np.float64)


def _hatch(angle: float = 0.0, spacing: float = 1.0, cross: bool = False) -> HatchPattern:
    return HatchPattern(name="h", angle_deg=angle, spacing_mm=spacing, cross=cross, pen=PEN)


def test_horizontal_lines_sit_on_multiples_of_the_spacing_inside_the_polygon() -> None:
    segments = hatch_lines(SQUARE, _hatch(0.0, 1.0))
    assert segments.shape == (9, 2, 2)
    heights = sorted(round(float(segment[0][1]), 9) for segment in segments)
    assert heights == [float(value) for value in range(1, 10)]
    for segment in segments:
        assert abs(segment[0][0] - 0.5) < 1e-9 and abs(segment[1][0] - 9.5) < 1e-9


def test_the_spacing_is_scaled_by_the_scale_argument() -> None:
    assert len(hatch_lines(SQUARE, _hatch(0.0, 1.0), scale=2.0)) == 4


def test_the_phase_passes_through_the_paper_origin_for_any_polygon() -> None:
    shifted = SQUARE + np.array([0.25, 0.25])
    segments = hatch_lines(shifted, _hatch(0.0, 2.0))
    for segment in segments:
        assert abs((segment[0][1] / 2.0) - round(segment[0][1] / 2.0)) < 1e-9


def test_a_diagonal_hatch_lines_are_at_the_hatch_angle() -> None:
    segments = hatch_lines(SQUARE, _hatch(45.0, 1.0))
    assert len(segments) > 0
    for segment in segments:
        direction = segment[1] - segment[0]
        angle = math.degrees(math.atan2(direction[1], direction[0])) % 180.0
        assert abs(angle - 45.0) < 1e-9


def test_a_cross_hatch_adds_the_perpendicular_family() -> None:
    plain = hatch_lines(SQUARE, _hatch(0.0, 1.0))
    crossed = hatch_lines(SQUARE, _hatch(0.0, 1.0, cross=True))
    assert len(crossed) == 2 * len(plain)


def test_a_hole_is_left_empty_by_the_even_odd_rule() -> None:
    hole = np.array([(3.0, 3.0), (6.0, 3.0), (6.0, 6.0), (3.0, 6.0)], dtype=np.float64)
    segments = hatch_lines([SQUARE, hole], _hatch(0.0, 1.0))
    for segment in segments:
        midpoint = (segment[0] + segment[1]) / 2.0
        assert not (3.0 < midpoint[1] < 6.0 and 3.0 < midpoint[0] < 6.0)


def test_an_empty_polygon_gives_no_lines() -> None:
    assert len(hatch_lines(np.zeros((0, 2)), _hatch())) == 0


def _convex_polygon(seed: int, sides: int = 9) -> np.ndarray:
    rng = np.random.default_rng(seed)
    angles = np.sort(rng.uniform(0.0, 2.0 * math.pi, size=sides))
    radius = float(rng.uniform(20.0, 80.0))
    return np.stack([radius * np.cos(angles), radius * np.sin(angles)], axis=1)


def _inside_convex(points: np.ndarray, polygon: np.ndarray, tolerance: float = 1e-9) -> bool:
    for start, end in zip(polygon, np.roll(polygon, -1, axis=0), strict=True):
        edge = end - start
        cross = edge[0] * (points[:, 1] - start[1]) - edge[1] * (points[:, 0] - start[0])
        if np.any(cross < -tolerance * np.hypot(*edge)):
            return False
    return True


def test_every_segment_end_lies_inside_a_random_convex_polygon_to_a_nanometre() -> None:
    for seed in range(12):
        polygon = _convex_polygon(seed)
        for angle in (0.0, 30.0, 75.0):
            segments = hatch_lines(polygon, _hatch(angle, 2.5))
            assert len(segments) > 0
            ends = segments.reshape(-1, 2)
            assert _inside_convex(ends, polygon)


def test_adjacent_lines_are_one_spacing_apart_at_any_angle() -> None:
    for angle in (0.0, 30.0, 75.0):
        radians = math.radians(angle)
        normal = np.array([-math.sin(radians), math.cos(radians)])
        segments = hatch_lines(_convex_polygon(3), _hatch(angle, 2.5))
        offsets = np.sort(np.unique(np.round(segments[:, 0] @ normal, 9)))
        gaps = np.diff(offsets)
        assert len(gaps) > 0
        assert np.max(np.abs(gaps - 2.5)) < 1e-9


LEFT = np.array([(0.0, 0.0), (5.0, 0.0), (5.0, 10.0), (0.0, 10.0)])
RIGHT = np.array([(5.0, 0.0), (10.0, 0.0), (10.0, 10.0), (5.0, 10.0)])


def _offsets_on_line(segments, x: float, angle_deg: float) -> list[float]:
    """The hatch offsets of the segment ends that lie on the vertical line at `x`, sorted."""
    radians = math.radians(angle_deg)
    normal = np.array([-math.sin(radians), math.cos(radians)])
    offsets = []
    for segment in segments:
        for point in segment:
            if abs(point[0] - x) < 1e-9:
                offsets.append(round(float(point @ normal), 9))
    return sorted(offsets)


def test_a_vertical_shared_edge_gives_the_same_lines_on_both_squares_at_angle_zero() -> None:
    expected = [float(value) for value in range(0, 10)]
    left_offsets = _offsets_on_line(hatch_lines(LEFT, _hatch(0.0, 1.0)), 5.0, 0.0)
    right_offsets = _offsets_on_line(hatch_lines(RIGHT, _hatch(0.0, 1.0)), 5.0, 0.0)
    assert left_offsets == right_offsets == expected


def test_a_shared_edge_parallel_to_the_lines_is_drawn_once_at_ninety_degrees() -> None:
    left_xs = [round(abs(float(segment[0][0])), 9) for segment in hatch_lines(LEFT, _hatch(90.0, 1.0))]
    right_xs = [round(abs(float(segment[0][0])), 9) for segment in hatch_lines(RIGHT, _hatch(90.0, 1.0))]
    assert sorted(left_xs + right_xs) == [float(value) for value in range(1, 11)]
    assert left_xs.count(5.0) == 1
    assert right_xs.count(5.0) == 0
    assert right_xs.count(10.0) == 1
    assert 0.0 not in left_xs + right_xs


def test_a_pair_at_forty_five_degrees_is_collinear_across_the_shared_edge() -> None:
    left_offsets = _offsets_on_line(hatch_lines(LEFT, _hatch(45.0, 1.0)), 5.0, 45.0)
    right_offsets = _offsets_on_line(hatch_lines(RIGHT, _hatch(45.0, 1.0)), 5.0, 45.0)
    assert left_offsets and left_offsets == right_offsets
    assert len(set(left_offsets)) == len(left_offsets)
    assert all(abs(offset - round(offset)) < 1e-9 for offset in left_offsets)


def test_a_line_through_two_vertices_of_a_diamond_is_drawn_once_across_it() -> None:
    diamond = np.array([(0.0, 5.0), (5.0, 0.0), (10.0, 5.0), (5.0, 10.0)])
    segments = hatch_lines(diamond, _hatch(0.0, 1.0))
    through = [segment for segment in segments if abs(float(segment[0][1]) - 5.0) < 1e-9]
    assert len(through) == 1
    xs = sorted(float(point[0]) for point in through[0])
    assert abs(xs[0] - 0.0) < 1e-9 and abs(xs[1] - 10.0) < 1e-9


def test_a_line_touching_only_a_vertex_gives_no_segment() -> None:
    triangle = np.array([(0.0, 0.0), (10.0, 0.0), (5.0, 5.0)])
    segments = hatch_lines(triangle, _hatch(0.0, 1.0))
    assert not any(abs(float(segment[0][1]) - 5.0) < 1e-9 for segment in segments)
