"""T-151, Part A: the height chain, the parsing of lengths and storey counts, the levels, and the settings
fields (`domain/buildings.py`, `domain/sources.py`). Pure: no shapely, no files.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from coypu_builder.domain.buildings import (
    DEFAULT_HEIGHT_M,
    HEIGHT_NAMES,
    MAX_HEIGHT_M,
    MIN_HEIGHT_M,
    STOREY_M,
    HeightRule,
    attribute_height,
    building_height,
    building_levels,
    parse_count,
    parse_length_m,
    suggested_attribute_names,
)
from coypu_builder.domain.sources import ImportSettings

NO_SURFACE = dict(height_attribute=None, floors_attribute=None, surface_heights_m=None)


def _height(attributes=None, **overrides):
    options = {**NO_SURFACE, **overrides}
    return building_height(attributes or {}, **options)


# --- parsing ------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "metres"),
    [
        ("12", 12.0),
        ("12 m", 12.0),
        ("12.5m", 12.5),
        ("12,5", 12.5),
        ("12,5 m", 12.5),
        ("40 ft", 40 * 0.3048),
        ("40'", 40 * 0.3048),
        ("12;15", 12.0),
        (12, 12.0),
        (12.5, 12.5),
    ],
)
def test_a_length_is_read_in_metres_with_its_unit_and_decimal_comma(text, metres):
    assert parse_length_m(text) == pytest.approx(metres, abs=1e-12)


@pytest.mark.parametrize("text", ["tall", "", "-3", "nan", "1e9", "1,2,3", "m", "12 km"])
def test_a_length_that_is_not_one_is_refused(text):
    assert parse_length_m(text) is None


@pytest.mark.parametrize("value", [math.nan, math.inf, -3.0, 1e9, True])
def test_a_numeric_length_that_is_not_finite_negative_huge_or_a_flag_is_refused(value):
    assert parse_length_m(value) is None


@pytest.mark.parametrize(("text", "accepted"), [("2", True), ("1.9", False), ("400", True), ("400.1", False)])
def test_the_height_bounds_are_inclusive_and_refuse_beyond_them(text, accepted):
    assert (parse_length_m(text) is not None) is accepted
    assert (MIN_HEIGHT_M, MAX_HEIGHT_M) == (2.0, 400.0)


@pytest.mark.parametrize(("value", "count"), [(4, 4), ("4", 4), (4.0, 4), ("4.0", 4), (1, 1), (200, 200)])
def test_a_storey_count_is_an_integer_from_one_to_two_hundred(value, count):
    assert parse_count(value) == count


@pytest.mark.parametrize("value", [0, "4.5", 4.5, 500, 201, "four", "", math.nan, True])
def test_a_storey_count_that_is_not_one_is_refused(value):
    assert parse_count(value) is None


# --- the attribute names ------------------------------------------------------------------------------------


def test_names_are_matched_case_insensitively():
    assert attribute_height({"HEIGHT": "12"}, None) == (12.0, "HEIGHT", "12")
    assert attribute_height({"Výška": "12"}, None) == (12.0, "Výška", "12")
    assert HEIGHT_NAMES[0] == "height"


def test_the_list_order_decides_between_two_height_names():
    assert attribute_height({"building:height": "9", "height": "7"}, None) == (7.0, "height", "7")


def test_an_explicit_height_attribute_is_the_only_name_tried():
    attributes = {"height": "12", "hoehe": "20"}
    assert attribute_height(attributes, "hoehe") == (20.0, "hoehe", "20")
    assert attribute_height(attributes, "missing") is None


def test_an_attribute_that_does_not_parse_falls_to_the_next_name():
    assert attribute_height({"height": "tall", "building:height": "11"}, None) == (
        11.0,
        "building:height",
        "11",
    )


# --- the chain, one test per rule ---------------------------------------------------------------------------


def test_a_valid_attribute_wins_over_the_surface_the_floors_and_the_default():
    surface = np.full(40, 15.0)
    height = _height({"height": "12", "building:levels": "4"}, surface_heights_m=surface)
    assert (height.height_m, height.rule) == (12.0, HeightRule.ATTRIBUTE)
    assert height.inputs == {"attribute": "height", "value": "12"}


def test_a_surface_model_15_m_above_the_ground_gives_a_surface_height_of_15_m():
    height = _height({}, surface_heights_m=np.full(40, 15.0))
    assert (height.height_m, height.rule) == (15.0, HeightRule.SURFACE)
    assert height.inputs == {"samples": 40, "valid_samples": 40}


def test_the_surface_height_is_the_90th_percentile_of_the_valid_samples():
    samples = np.arange(1.0, 11.0)  # 1..10: the 90th percentile is 9.1, the median 5.5
    height = _height({}, surface_heights_m=samples)
    assert height.height_m == pytest.approx(np.percentile(samples, 90.0))
    assert height.height_m == pytest.approx(9.1)


def test_three_valid_samples_out_of_forty_skip_the_surface_rule():
    samples = np.full(40, np.nan)
    samples[:3] = 15.0
    height = _height({"building:levels": "2"}, surface_heights_m=samples)
    assert (height.height_m, height.rule) == (6.0, HeightRule.FLOORS)


def test_nine_of_forty_valid_samples_are_too_few_and_ten_are_enough():
    nine = np.full(40, np.nan)
    nine[:9] = 15.0
    ten = np.full(40, np.nan)
    ten[:10] = 15.0
    assert _height({}, surface_heights_m=nine).rule is HeightRule.DEFAULT
    assert _height({}, surface_heights_m=ten).rule is HeightRule.SURFACE


def test_the_minimum_of_five_samples_applies_to_a_small_footprint():
    four = np.full(10, np.nan)
    four[:4] = 15.0
    five = np.full(10, np.nan)
    five[:5] = 15.0
    assert _height({}, surface_heights_m=four).rule is HeightRule.DEFAULT
    assert _height({}, surface_heights_m=five).rule is HeightRule.SURFACE


def test_a_surface_height_outside_the_bounds_falls_through():
    assert _height({"building:levels": "2"}, surface_heights_m=np.full(40, 500.0)).rule is HeightRule.FLOORS
    assert _height({}, surface_heights_m=np.full(40, 1.0)).rule is HeightRule.DEFAULT


def test_no_surface_model_means_no_surface_rule():
    assert _height({}, surface_heights_m=None).rule is HeightRule.DEFAULT


def test_floors_give_three_metres_per_storey():
    height = _height({"building:levels": "4"})
    assert height.height_m == 4 * STOREY_M == 12.0
    assert (height.rule, height.inputs["floors"]) == (HeightRule.FLOORS, 4)


def test_nothing_gives_nine_metres():
    height = _height({"name": "shed"})
    assert (height.height_m, height.rule) == (DEFAULT_HEIGHT_M, HeightRule.DEFAULT)
    assert DEFAULT_HEIGHT_M == 9.0


def test_a_height_from_floors_outside_the_bounds_falls_through_to_the_default():
    height = _height({"building:levels": "200"})
    assert (height.height_m, height.rule) == (DEFAULT_HEIGHT_M, HeightRule.DEFAULT)


def test_an_out_of_range_attribute_does_not_count_and_the_chain_falls_through():
    assert _height({"height": "1000", "building:levels": "3"}).rule is HeightRule.FLOORS


def test_an_explicit_height_attribute_overrides_the_names():
    assert _height({"height": "12", "hoehe": "20"}, height_attribute="hoehe").height_m == 20.0
    assert _height({"height": "12"}, height_attribute="hoehe").rule is HeightRule.DEFAULT


def test_an_explicit_floors_attribute_overrides_the_names():
    assert _height({"storeys": "5"}, floors_attribute="storeys").height_m == 15.0
    assert _height({"levels": "5"}, floors_attribute="storeys").rule is HeightRule.DEFAULT


# --- levels -------------------------------------------------------------------------------------------------


def test_on_a_10_percent_slope_the_foot_is_the_lowest_vertex_and_the_roof_the_median_plus_the_height():
    vertex_heights = np.array([100.0, 100.0, 100.0, 110.0])  # the median is 100, the mean 102.5
    foot, roof = building_levels(vertex_heights, 12.0)
    assert foot == 100.0
    assert roof == pytest.approx(100.0 + 12.0)


def test_a_slope_of_ten_per_cent_puts_the_foot_at_its_lowest_corner():
    xs = np.array([0.0, 10.0, 10.0, 0.0])
    heights = 100.0 + 0.1 * xs
    foot, roof = building_levels(heights, 9.0)
    assert foot == pytest.approx(100.0)
    assert roof == pytest.approx(np.median(heights) + 9.0)


def test_a_building_needs_a_finite_vertex_height():
    with pytest.raises(ValueError, match="finite vertex height"):
        building_levels(np.array([np.nan]), 9.0)


# --- settings fields ----------------------------------------------------------------------------------------


@pytest.mark.parametrize("name", ["height_attribute", "floors_attribute"])
def test_the_height_and_floors_attributes_are_one_non_empty_name_each(name):
    assert getattr(ImportSettings(**{name: "height"}), name) == "height"
    assert getattr(ImportSettings(), name) is None
    for bad in ("", "   ", "x" * 65, 3):
        with pytest.raises(ValueError, match=name):
            ImportSettings(**{name: bad})


def test_inspect_suggests_the_first_height_and_storey_names_the_file_carries():
    assert suggested_attribute_names(["Name", "HEIGHT", "building:levels"]) == ("height", "building:levels")
    assert suggested_attribute_names(["vyska", "pocet_podlazi"]) == ("vyska", "pocet_podlazi")
    assert suggested_attribute_names(["name"]) == (None, None)


@pytest.mark.parametrize("value", [10**400, -(10**400), 10**309, -(10**309)])
def test_an_integer_too_large_for_a_float_is_refused_and_never_raises(value):
    assert parse_length_m(value) is None
    assert parse_count(value) is None


@pytest.mark.parametrize(
    "value",
    [np.int64(np.iinfo(np.int64).max), np.int64(np.iinfo(np.int64).min), np.uint64(np.iinfo(np.uint64).max)],
)
def test_numpy_integer_extremes_are_refused_and_never_raise(value):
    assert parse_length_m(value) is None
    assert parse_count(value) is None


def test_a_text_number_of_400_digits_is_refused_and_never_raises():
    assert parse_length_m("9" * 400) is None
    assert parse_count("9" * 400) is None


@pytest.mark.parametrize(("text", "count"), [("4", 4), ("4.0", 4), ("4,0", 4), (" 4 ", 4), ("200", 200)])
def test_a_storey_count_text_with_an_empty_or_zero_fraction_is_read(text, count):
    assert parse_count(text) == count


@pytest.mark.parametrize("text", ["3.5", "-3", "0", "201", "1e2", "4.5", "4..0", "4 4"])
def test_a_storey_count_text_that_is_not_a_whole_count_in_range_is_refused(text):
    assert parse_count(text) is None


def test_a_storey_count_text_over_sixteen_characters_is_refused_without_being_read():
    assert parse_count("4" + "0" * 15) is None  # sixteen characters: read, and out of range
    assert parse_count("4" + "0" * 16) is None  # seventeen characters: refused by the length guard
    assert parse_count("9" * 5000) is None  # longer than CPython's int text limit, so no int() may see it


def test_the_floors_rule_records_the_storey_height_it_used():
    height = building_height(
        {"levels": "4"}, height_attribute=None, floors_attribute=None, surface_heights_m=None
    )
    assert height.rule is HeightRule.FLOORS
    assert height.inputs["floors"] == 4 and height.inputs["storey_m"] == STOREY_M
