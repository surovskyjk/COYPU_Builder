"""Dimensions, SI conversion, unit suffixes and dimensional arithmetic (T-171, ADR 0016 section 3)."""

from __future__ import annotations

import math
from fractions import Fraction

import pytest

from coypu_params import Dimension, Quantity, quantity, ratio, to_unit, unit
from coypu_params.errors import DimensionError, UnitError
from coypu_params.units import (
    COUNT,
    DIMENSIONLESS,
    FORCE,
    LENGTH,
    MASS,
    MAX_EXPONENT,
    TIME,
    UNITS,
    VOLUME,
    approximately_equal,
)

SPEED = LENGTH.over(TIME)
AREA = LENGTH.times(LENGTH)
ACCELERATION = SPEED.over(TIME)


@pytest.mark.parametrize(
    ("symbol", "factor", "dimension"),
    [
        ("mm", 1e-3, LENGTH),
        ("cm", 1e-2, LENGTH),
        ("m", 1.0, LENGTH),
        ("km", 1e3, LENGTH),
        ("deg", math.pi / 180, DIMENSIONLESS),
        ("rad", 1.0, DIMENSIONLESS),
        ("gon", math.pi / 200, DIMENSIONLESS),
        ("%", 0.01, DIMENSIONLESS),
        ("‰", 0.001, DIMENSIONLESS),
        ("s", 1.0, TIME),
        ("min", 60.0, TIME),
        ("h", 3600.0, TIME),
        ("m/s", 1.0, SPEED),
        ("km/h", 1000.0 / 3600.0, SPEED),
        ("m/s^2", 1.0, ACCELERATION),
        ("m/s²", 1.0, ACCELERATION),
        ("g", 0.001, MASS),
        ("kg", 1.0, MASS),
        ("t", 1000.0, MASS),
        ("N", 1.0, FORCE),
        ("kN", 1000.0, FORCE),
        ("m2", 1.0, AREA),
        ("m3", 1.0, VOLUME),
        ("pcs", 1.0, COUNT),
    ],
)
def test_each_unit_has_its_si_factor_and_dimension(symbol, factor, dimension):
    assert symbol in UNITS
    assert unit(symbol).factor == pytest.approx(factor, rel=1e-15)
    assert unit(symbol).dimension == dimension


@pytest.mark.parametrize(
    ("symbol", "number", "expected"),
    [
        ("mm", 700, 0.7),
        ("mm", 1, 0.001),
        ("cm", 7, 0.07),
        ("g", 1, 0.001),
        ("km/h", 36, 10.0),
    ],
)
def test_a_factor_is_applied_by_division_so_a_decimal_is_exact(symbol, number, expected):
    assert quantity(number, symbol).value == pytest.approx(expected, rel=1e-15)


def test_every_millimetre_count_is_exactly_the_same_value_as_its_metre_count():
    differing = [n for n in range(1, 5001) if quantity(n, "mm").value != quantity(n / 1000, "m").value]
    assert not differing, (
        f"{len(differing)} of 5000 millimetre counts differ from their metres; first: {differing[:5]}"
    )


def test_seven_hundred_millimetres_is_exactly_seven_tenths_of_a_metre():
    assert quantity(700, "mm").value == quantity(0.7).value == 0.7


def test_two_hundred_gon_is_one_hundred_and_eighty_degrees_within_the_tolerance():
    assert approximately_equal(quantity(200, "gon").value, quantity(180, "deg").value)
    assert approximately_equal(quantity(100, "gon").value, quantity(90, "deg").value)


def test_mm_is_one_thousandth_of_a_metre():
    # A mutant that reads mm as 1e-2 fails this, and the expression table.
    assert quantity(1500, "mm").value == pytest.approx(1.5, rel=1e-12)
    assert to_unit(quantity(1500, "mm"), "m") == pytest.approx(1.5, rel=1e-12)
    assert to_unit(quantity(1500, "mm"), "mm") == pytest.approx(1500.0, rel=1e-12)


def test_conversions_round_trip_through_si():
    assert to_unit(quantity(36, "km/h"), "m/s") == pytest.approx(10.0, rel=1e-12)
    assert to_unit(quantity(2, "h"), "min") == pytest.approx(120.0, rel=1e-12)
    assert to_unit(quantity(10, "kN"), "N") == pytest.approx(10000.0, rel=1e-12)
    assert to_unit(quantity(5, "t"), "kg") == pytest.approx(5000.0, rel=1e-12)
    assert to_unit(quantity(45, "deg"), "rad") == pytest.approx(math.pi / 4, rel=1e-12)
    assert to_unit(quantity(200, "gon"), "deg") == pytest.approx(180.0, rel=1e-12)
    assert to_unit(quantity(3.5, "%"), "%") == pytest.approx(3.5, rel=1e-12)


@pytest.mark.parametrize(("number", "symbol"), [(7, "cm"), (3.5, "%"), (0.7, "m"), (12, "mm"), (2, "h")])
def test_a_value_converted_back_to_the_unit_it_came_from_is_exact(number, symbol):
    assert to_unit(quantity(number, symbol), symbol) == number


def test_converting_to_a_unit_of_another_dimension_is_refused():
    with pytest.raises(DimensionError):
        to_unit(quantity(1, "m"), "s")


def test_an_unknown_unit_is_refused():
    with pytest.raises(UnitError, match="unknown unit"):
        unit("furlong")


def test_the_ratio_one_to_n_is_one_over_n_and_dimensionless():
    slope = ratio(12)
    assert slope.value == pytest.approx(1 / 12, rel=1e-15)
    assert slope.dimension.is_dimensionless


@pytest.mark.parametrize("bad", [0.0, -2.0, math.inf, math.nan])
def test_a_ratio_needs_a_positive_finite_n(bad):
    with pytest.raises(UnitError):
        ratio(bad)


def test_a_quantity_is_always_finite():
    with pytest.raises(UnitError):
        Quantity(math.inf, LENGTH)
    with pytest.raises(UnitError):
        Quantity(math.nan, LENGTH)
    with pytest.raises(UnitError):
        Quantity(1e200, LENGTH).mul(Quantity(1e200, LENGTH))


def test_approximate_equality_is_relative_with_an_absolute_floor_at_zero():
    assert approximately_equal(1.0, 1.0 + 1e-13)
    assert not approximately_equal(1.0, 1.0 + 1e-9)
    assert approximately_equal(0.0, 1e-13)
    assert not approximately_equal(0.0, 1e-9)
    assert approximately_equal(1e9, 1e9 + 1e-4)
    assert not approximately_equal(1e9, 1e9 + 1e-1)


def test_addition_and_subtraction_need_equal_dimensions():
    with pytest.raises(DimensionError, match="equal dimensions"):
        Quantity(1.0, LENGTH).add(Quantity(1.0, TIME))
    with pytest.raises(DimensionError):
        Quantity(1.0, LENGTH).sub(Quantity(1.0, TIME))
    assert Quantity(1.0, LENGTH).add(Quantity(2.0, LENGTH)) == Quantity(3.0, LENGTH)


def test_multiplication_and_division_add_and_subtract_exponents():
    assert Quantity(2.0, LENGTH).mul(Quantity(3.0, LENGTH)).dimension == AREA
    assert Quantity(6.0, AREA).div(Quantity(2.0, LENGTH)).dimension == LENGTH
    assert Quantity(6.0, LENGTH).div(Quantity(2.0, TIME)).dimension == SPEED


def test_division_by_zero_is_a_unit_error_not_a_crash():
    with pytest.raises(UnitError, match="division by zero"):
        Quantity(1.0, LENGTH).div(Quantity(0.0, TIME))


def test_sqrt_halves_the_dimension():
    root = Quantity(9.0, AREA).sqrt()
    assert root.value == pytest.approx(3.0, rel=1e-15)
    assert root.dimension == LENGTH
    half = Quantity(2.0, LENGTH).sqrt()
    assert half.dimension.length == Fraction(1, 2)
    assert str(half.dimension) == "L^1/2"


def test_sqrt_of_a_negative_value_is_refused():
    with pytest.raises(UnitError, match="negative"):
        Quantity(-4.0, DIMENSIONLESS).sqrt()


def test_power_with_a_whole_exponent_scales_the_dimension():
    cube = Quantity(2.0, LENGTH).power(Quantity(3.0))
    assert cube.value == pytest.approx(8.0, rel=1e-15)
    assert cube.dimension == Dimension(length=Fraction(3))
    assert Quantity(4.0, DIMENSIONLESS).power(Quantity(0.5)).value == pytest.approx(2.0, rel=1e-15)


def test_a_dimensioned_quantity_takes_only_a_whole_power():
    with pytest.raises(DimensionError, match="whole power"):
        Quantity(4.0, LENGTH).power(Quantity(0.5))


def test_an_exponent_must_be_dimensionless():
    with pytest.raises(DimensionError, match="dimensionless"):
        Quantity(2.0).power(Quantity(2.0, LENGTH))


def test_a_dimension_exponent_is_bounded_at_sixteen_in_magnitude():
    assert MAX_EXPONENT == 16
    assert Quantity(2.0, LENGTH).power(Quantity(16.0)).dimension == Dimension(length=Fraction(16))
    with pytest.raises(UnitError, match="between -16 and 16"):
        Quantity(2.0, LENGTH).power(Quantity(17.0))
    with pytest.raises(UnitError, match="between -16 and 16"):
        Quantity(2.0, LENGTH).power(Quantity(-17.0))
    with pytest.raises(UnitError, match="between -16 and 16"):
        Quantity(2.0, LENGTH).power(Quantity(1e300))


def test_a_product_whose_exponent_would_pass_sixteen_is_refused():
    sixteen = Quantity(1.0, Dimension(length=Fraction(16)))
    with pytest.raises(UnitError, match="beyond 16"):
        sixteen.mul(Quantity(1.0, LENGTH))
    with pytest.raises(UnitError, match="beyond 16"):
        sixteen.div(Quantity(1.0, Dimension(length=Fraction(-1))))


def test_a_dimension_beyond_the_bound_cannot_be_made_as_a_quantity():
    with pytest.raises(UnitError):
        Quantity(1.0, Dimension(length=Fraction(17)))


def test_zero_to_a_negative_power_is_a_division_by_zero():
    with pytest.raises(UnitError, match="division by zero"):
        Quantity(0.0).power(Quantity(-1.0))


def test_a_negative_base_to_a_fractional_power_is_not_real():
    with pytest.raises(UnitError, match="not real"):
        Quantity(-8.0).power(Quantity(1.0 / 3.0))


def test_a_power_that_overflows_is_refused_as_not_finite():
    with pytest.raises(UnitError, match="not a finite number"):
        Quantity(2.0).power(Quantity(1024.0))


def test_dimension_text_names_each_base_dimension_and_angles_are_dimensionless():
    assert str(LENGTH) == "L"
    assert str(SPEED) == "L T^-1"
    assert str(FORCE) == "L M T^-2"
    assert str(DIMENSIONLESS) == "1"
    assert unit("deg").dimension == DIMENSIONLESS
    assert unit("rad").dimension == DIMENSIONLESS
    assert Quantity(2.0, LENGTH).mul(Quantity(1.0, DIMENSIONLESS)).dimension == LENGTH


def test_a_radius_times_an_angle_is_a_length():
    arc = Quantity(300.0, LENGTH).mul(quantity(0.5, "rad"))
    assert arc.dimension == LENGTH
    assert arc.value == pytest.approx(150.0, rel=1e-15)


def test_dimension_is_exact_with_fractions():
    assert LENGTH.power(Fraction(1, 3)).times(LENGTH.power(Fraction(2, 3))) == LENGTH


def test_area_volume_and_count_units_have_their_dimensions_and_factors():
    assert quantity(2, "m2") == Quantity(2.0, AREA)
    assert quantity(2.5, "m3") == Quantity(2.5, VOLUME)
    assert quantity(7, "pcs") == Quantity(7.0, COUNT)
    assert AREA == LENGTH.times(LENGTH) and VOLUME == AREA.times(LENGTH)
    assert COUNT.is_dimensionless


def test_a_length_times_a_length_is_an_area_and_times_a_length_again_a_volume():
    area = quantity(2, "m").mul(quantity(0.5, "m"))
    assert area.dimension == AREA and area.value == pytest.approx(1.0, rel=1e-15)
    volume = area.mul(quantity(1000, "m"))
    assert volume.dimension == VOLUME
    assert to_unit(volume, "m3") == pytest.approx(1000.0, rel=1e-12)


def test_a_count_per_length_is_dimensionless_so_a_length_over_a_length_is_a_count():
    sleepers = quantity(1000, "m").div(quantity(0.6, "m"))
    assert sleepers.dimension == COUNT
    assert to_unit(quantity(3, "pcs"), "pcs") == 3
