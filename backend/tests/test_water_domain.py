"""T-153: the pure water geometry (`domain/water.py`): the level rule, the widths, the shore and ribbon
samples, the mitre clamp, the ribbon's normals and triangles. Synthetic numbers only.
"""

from __future__ import annotations

import math
import warnings

import numpy as np
import pytest

from coypu_builder.domain.water import (
    COINCIDENT_M,
    DEFAULT_WIDTHS_M,
    MAX_RIBBON_SAMPLES,
    MAX_SHORE_SAMPLES,
    MAX_WIDTH_M,
    MIN_SHORE_SAMPLES,
    MIN_WIDTH_M,
    MITRE_LIMIT,
    SHORE_PERCENTILE,
    WATER_LIFT_M,
    LevelRule,
    WidthRule,
    line_length,
    ribbon_line,
    ribbon_normals,
    ribbon_triangles,
    shore_points,
    triangle_plan_area,
    water_level,
    water_width,
)

# --- the level


def test_the_level_is_the_10th_percentile_of_the_shore_heights_so_a_dam_does_not_lift_it():
    shore = np.array([200.0] * 40 + [201.0] * 10 + [250.0])
    level = water_level(shore, anchor_height_m=999.0)
    assert level.rule is LevelRule.SHORE
    assert level.level_m == pytest.approx(np.percentile(shore, 10.0))
    assert 200.0 <= level.level_m <= 201.0


def test_the_percentile_is_the_constant_the_rule_names():
    assert SHORE_PERCENTILE == 10.0
    shore = np.arange(1.0, 101.0)
    assert water_level(shore, 0.0).level_m == pytest.approx(np.percentile(shore, 10.0))
    assert water_level(shore, 0.0).level_m != pytest.approx(np.percentile(shore, 50.0))


def test_non_finite_shore_samples_are_not_counted_towards_the_minimum():
    shore = np.array([np.nan, np.nan, 200.0, 201.0])
    level = water_level(shore, 300.0)
    assert level.rule is LevelRule.ANCHOR and level.level_m == 300.0


def test_fewer_than_three_shore_samples_give_the_anchor_height():
    assert MIN_SHORE_SAMPLES == 3
    level = water_level(np.array([200.0, 200.5]), anchor_height_m=201.5)
    assert (level.rule, level.level_m) == (LevelRule.ANCHOR, 201.5)


def test_exactly_three_finite_shore_samples_give_the_shore_level():
    level = water_level(np.array([200.0, 201.0, 202.0]), anchor_height_m=999.0)
    assert level.rule is LevelRule.SHORE
    assert level.level_m == pytest.approx(200.2)  # the 10th percentile of 200, 201 and 202


def test_no_shore_and_no_anchor_give_the_base_height_with_rule_none():
    level = water_level(np.array([np.nan, np.nan]), anchor_height_m=math.nan, none_m=123.4)
    assert (level.rule, level.level_m) == (LevelRule.NONE, 123.4)


def test_the_none_level_is_zero_when_no_base_height_is_given():
    level = water_level(np.array([np.nan]), anchor_height_m=math.nan)
    assert (level.rule, level.level_m) == (LevelRule.NONE, 0.0)


def test_the_limits_are_pinned_to_their_values():
    assert (MITRE_LIMIT, MIN_SHORE_SAMPLES, MAX_SHORE_SAMPLES, MAX_RIBBON_SAMPLES) == (3.0, 3, 20_000, 50_000)
    assert COINCIDENT_M == 1e-6


# --- the widths


@pytest.mark.parametrize(
    ("subclass", "width"),
    [("river", 20.0), ("canal", 12.0), ("stream", 4.0), ("ditch", 1.5), ("drain", 1.5), ("", 4.0)],
)
def test_the_default_width_of_each_subclass(subclass, width):
    assert DEFAULT_WIDTHS_M[subclass] == width
    chosen = water_width({}, subclass)
    assert (chosen.width_m, chosen.rule) == (width, WidthRule.DEFAULT)


def test_an_unknown_subclass_takes_the_four_metre_default():
    chosen = water_width({}, "weir")
    assert (chosen.width_m, chosen.rule) == (4.0, WidthRule.DEFAULT)


def test_a_width_attribute_gives_its_width_and_the_attribute_rule():
    chosen = water_width({"width": "8 m"}, "river")
    assert (chosen.width_m, chosen.rule) == (8.0, WidthRule.ATTRIBUTE)


def test_the_width_attribute_name_is_matched_case_insensitively():
    chosen = water_width({"WIDTH": "12,5"}, "stream")
    assert (chosen.width_m, chosen.rule) == (12.5, WidthRule.ATTRIBUTE)


@pytest.mark.parametrize(
    ("value", "width", "rule"),
    [
        ("1 m", 1.0, WidthRule.ATTRIBUTE),
        ("0.2", 0.5, WidthRule.ATTRIBUTE),
        ("450", 450.0, WidthRule.ATTRIBUTE),
        (1e5, 500.0, WidthRule.ATTRIBUTE),
        (-3, 4.0, WidthRule.DEFAULT),
        ("wide", 4.0, WidthRule.DEFAULT),
    ],
)
def test_a_width_attribute_is_any_non_negative_length_clamped_to_the_range(value, width, rule):
    chosen = water_width({"width": value}, "stream")
    assert (chosen.width_m, chosen.rule) == (width, rule)


def test_a_width_the_parser_refuses_falls_back_to_the_default():
    chosen = water_width({"width": "wide"}, "canal")
    assert (chosen.width_m, chosen.rule) == (12.0, WidthRule.DEFAULT)


def test_a_clamp_range_holds_every_width_the_attribute_can_give():
    assert MIN_WIDTH_M == 0.5 and MAX_WIDTH_M == 500.0
    assert MIN_WIDTH_M <= water_width({"width": "40 m"}, "river").width_m <= MAX_WIDTH_M


# --- the shore samples


def test_shore_samples_keep_every_vertex_and_place_one_every_5_m_along_each_edge():
    ring = np.array([[0.0, 0.0], [30.0, 0.0], [30.0, 20.0], [0.0, 20.0]])
    points = shore_points(ring)
    # 30 m and 20 m edges: 5 + 3 + 5 + 3 points strictly inside them, and the 4 vertices.
    assert len(points) == 4 + 16
    assert np.array_equal(points[:4], ring)
    inside = points[4:]
    on_bottom = inside[(inside[:, 1] == 0.0)]
    assert np.allclose(on_bottom[:, 0], [5.0, 10.0, 15.0, 20.0, 25.0])


def test_a_crafted_ring_of_10_000_km_stays_within_the_shore_cap():
    ring = np.array([[0.0, 0.0], [1e7, 0.0], [1e7, 1e7], [0.0, 1e7]])
    points = shore_points(ring)
    assert len(points) <= MAX_SHORE_SAMPLES
    assert len(points) > len(ring)
    assert np.all(np.isfinite(points))


def test_a_ring_over_the_cap_keeps_its_first_vertices_and_no_more():
    ring = np.column_stack([np.arange(25_000, dtype=float), np.zeros(25_000)])
    points = shore_points(ring)
    assert len(points) == MAX_SHORE_SAMPLES
    assert np.array_equal(points, ring[:MAX_SHORE_SAMPLES])


# --- the ribbon


def test_a_straight_line_is_resampled_every_5_m_with_its_vertices_kept():
    line = ribbon_line(np.array([[0.0, 0.0], [23.0, 0.0]]), half_width_m=2.0)
    assert line is not None
    assert np.allclose(line.centre[0], [0.0, 0.0]) and np.allclose(line.centre[-1], [23.0, 0.0])
    gaps = np.diff(line.centre[:, 0])
    assert np.all(gaps <= 5.0 + 1e-12) and np.all(gaps > 0.0)
    assert len(line.centre) == 6


def test_each_sample_is_offset_by_half_the_width_along_the_normal():
    line = ribbon_line(np.array([[0.0, 0.0], [40.0, 0.0]]), half_width_m=4.0)
    assert line is not None
    assert np.allclose(line.offsets, np.tile([0.0, 4.0], (line.count, 1)))


def test_a_line_over_the_sample_cap_is_resampled_wider_and_stays_within_the_cap():
    line = ribbon_line(np.array([[0.0, 0.0], [1e7, 0.0]]), half_width_m=1.0)
    assert line is not None
    assert line.count <= MAX_RIBBON_SAMPLES
    assert line.count > MAX_RIBBON_SAMPLES - 10
    assert np.all(np.diff(line.centre[:, 0]) > 0.0)


def test_a_line_with_more_vertices_than_the_cap_keeps_the_first_ones():
    coords = np.column_stack([np.arange(60_000, dtype=float), np.zeros(60_000)])
    line = ribbon_line(coords, half_width_m=1.0)
    assert line is not None and line.count == MAX_RIBBON_SAMPLES
    assert np.array_equal(line.centre, coords[:MAX_RIBBON_SAMPLES])


def test_a_mitre_at_a_120_degree_bend_is_twice_the_half_width_and_inside_the_clamp():
    half = 4.0
    turn = math.radians(120.0)
    coords = np.array([[0.0, 0.0], [50.0, 0.0], [50.0 + 50.0 * math.cos(turn), 50.0 * math.sin(turn)]])
    line = ribbon_line(coords, half_width_m=half)
    assert line is not None
    at_bend = np.flatnonzero(np.hypot(line.centre[:, 0] - 50.0, line.centre[:, 1]) < 1e-9)
    assert len(at_bend) == 1
    mitre = float(np.linalg.norm(line.offsets[at_bend[0]]))
    assert mitre == pytest.approx(2.0 * half)
    assert mitre <= MITRE_LIMIT * half


def test_a_180_degree_reversal_gives_the_clamp_and_no_nan_or_infinite_vertex():
    coords = np.array([[0.0, 0.0], [50.0, 0.0], [0.0, 0.0]])
    line = ribbon_line(coords, half_width_m=4.0)
    assert line is not None
    assert np.all(np.isfinite(line.centre)) and np.all(np.isfinite(line.offsets))
    at_turn = np.flatnonzero(np.hypot(line.centre[:, 0] - 50.0, line.centre[:, 1]) < 1e-9)
    assert float(np.linalg.norm(line.offsets[at_turn[0]])) == pytest.approx(MITRE_LIMIT * 4.0)


def test_repeated_vertices_are_dropped_and_a_degenerate_line_gives_none():
    assert ribbon_line(np.array([[1.0, 1.0], [1.0, 1.0], [1.0, 1.0]]), 1.0) is None
    assert ribbon_line(np.array([[0.0, 0.0]]), 1.0) is None
    assert ribbon_line(np.array([[0.0, 0.0], [np.nan, 1.0]]), 1.0) is None
    line = ribbon_line(np.array([[0.0, 0.0], [0.0, 0.0], [10.0, 0.0]]), 1.0)
    assert line is not None and line.centre[0].tolist() == [0.0, 0.0]


def test_an_interior_sample_on_the_next_vertex_is_dropped_and_the_normals_stay_finite_without_a_warning():
    coords = np.array(
        [[500000.0, 5500000.0], [500003.00000000006, 5500004.0], [500003.00000000006, 5500024.0]]
    )
    line = ribbon_line(coords, half_width_m=2.0)
    assert line is not None
    assert np.min(np.hypot(*np.diff(line.centre, axis=0).T)) > COINCIDENT_M
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        normals = ribbon_normals(line.centre, np.full(line.count, 100.0))
    assert np.all(np.isfinite(normals))
    assert np.allclose(np.linalg.norm(normals, axis=1), 1.0)


def test_ribbon_normals_with_a_repeated_centre_point_stay_finite_without_a_warning():
    centre = np.array([[0.0, 0.0], [0.0, 0.0], [5.0, 0.0]])
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        normals = ribbon_normals(centre, np.array([100.0, 100.0, 100.0]))
    assert np.all(np.isfinite(normals))
    assert np.allclose(np.linalg.norm(normals, axis=1), 1.0)


def test_line_length_sums_its_segments():
    assert line_length(np.array([[0.0, 0.0], [3.0, 4.0], [3.0, 14.0]])) == pytest.approx(15.0)
    assert line_length(np.array([[0.0, 0.0]])) == 0.0


# --- the ribbon's triangles and normals


def test_every_ribbon_triangle_is_clockwise_seen_from_above_on_a_bent_line():
    line = ribbon_line(np.array([[0.0, 0.0], [30.0, 0.0], [30.0, 30.0]]), half_width_m=2.0)
    assert line is not None
    count = line.count
    left = line.centre + line.offsets
    right = line.centre - line.offsets
    vertices = np.empty((2 * count, 2))
    vertices[0::2], vertices[1::2] = left, right
    triangles = ribbon_triangles(count)
    corners = vertices[triangles]
    a, b, c = corners[:, 0], corners[:, 1], corners[:, 2]
    area2 = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (c[:, 0] - a[:, 0]) * (b[:, 1] - a[:, 1])
    assert np.all(area2 < 0.0)
    assert len(triangles) == 2 * (count - 1)


def test_ribbon_normals_are_unit_and_tilt_against_a_5_percent_slope():
    centre = np.column_stack([np.arange(0.0, 50.0, 5.0), np.zeros(10)])
    heights = 100.0 + 0.05 * centre[:, 0]
    normals = ribbon_normals(centre, heights)
    assert np.allclose(np.linalg.norm(normals, axis=1), 1.0)
    expected = np.array([-0.05, 0.0, 1.0]) / math.sqrt(1.0 + 0.05**2)
    assert np.allclose(normals, expected)


def test_a_flat_ribbon_has_up_normals():
    centre = np.column_stack([np.arange(0.0, 20.0, 5.0), np.zeros(4)])
    normals = ribbon_normals(centre, np.full(4, 3.0))
    assert np.allclose(normals, [0.0, 0.0, 1.0])


def test_the_lift_is_five_centimetres():
    assert WATER_LIFT_M == 0.05


# --- the triangle area


def test_triangle_plan_area_sums_the_unsigned_areas():
    triangles = np.array([[[0.0, 0.0], [4.0, 0.0], [0.0, 3.0]], [[0.0, 0.0], [0.0, 3.0], [4.0, 0.0]]])
    assert triangle_plan_area(triangles) == pytest.approx(12.0)
    assert triangle_plan_area(np.zeros((0, 3, 2))) == 0.0
