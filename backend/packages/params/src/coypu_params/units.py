"""Dimensions, SI conversion and unit suffixes (ADR 0016 section 3).

A `Quantity` holds its value in SI base units (metre, kilogram, second) and a `Dimension`: the exponents of
length, mass and time. Exponents are exact fractions so that `sqrt` can halve them, and every exponent is kept
within `MAX_EXPONENT` in magnitude. Angles are dimensionless, as in SI: `rad` is 1, and `deg` and `gon` are
scale factors, so a radius times an angle is a length. Percentages and `1:n` are dimensionless ratios.

A unit's factor is held as an exact ratio, `numerator / denominator`, and applied by multiplying and then
dividing, so `700 mm` is `700 / 1000` metres, exactly the value of `0.7 m`.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from fractions import Fraction
from types import MappingProxyType
from typing import Final

from coypu_params.errors import DimensionError, UnitError

MAX_EXPONENT: Final = 16
REL_TOLERANCE: Final = 1e-12
ABS_TOLERANCE: Final = 1e-12

_ZERO: Final = Fraction(0)
_ONE: Final = Fraction(1)
_HALF: Final = Fraction(1, 2)


def approximately_equal(left: float, right: float) -> bool:
    """Whether two SI values are equal within a relative tolerance of 1e-12 of the larger magnitude.

    Values at zero, or so near it that the relative bound vanishes, are compared with an absolute floor of
    1e-12 in SI units, so `1e-13 m` equals zero.
    """
    bound = max(REL_TOLERANCE * max(abs(left), abs(right)), ABS_TOLERANCE)
    return abs(left - right) <= bound


@dataclass(frozen=True)
class Dimension:
    """Exponents of length (L), mass (M) and time (T). Dimensionless quantities have all three at zero."""

    length: Fraction = _ZERO
    mass: Fraction = _ZERO
    time: Fraction = _ZERO

    def _exponents(self) -> tuple[Fraction, Fraction, Fraction]:
        return (self.length, self.mass, self.time)

    def times(self, other: Dimension) -> Dimension:
        return Dimension(*(a + b for a, b in zip(self._exponents(), other._exponents(), strict=True)))

    def over(self, other: Dimension) -> Dimension:
        return Dimension(*(a - b for a, b in zip(self._exponents(), other._exponents(), strict=True)))

    def power(self, exponent: Fraction) -> Dimension:
        return Dimension(*(a * exponent for a in self._exponents()))

    @property
    def is_dimensionless(self) -> bool:
        return not any(self._exponents())

    def within_bounds(self) -> bool:
        return all(abs(exponent) <= MAX_EXPONENT for exponent in self._exponents())

    def __str__(self) -> str:
        parts = []
        for letter, exponent in zip("LMT", self._exponents(), strict=True):
            if exponent == 0:
                continue
            parts.append(letter if exponent == 1 else f"{letter}^{exponent}")
        return " ".join(parts) if parts else "1"


DIMENSIONLESS: Final = Dimension()
LENGTH: Final = Dimension(length=_ONE)
MASS: Final = Dimension(mass=_ONE)
TIME: Final = Dimension(time=_ONE)
FORCE: Final = Dimension(length=_ONE, mass=_ONE, time=Fraction(-2))
AREA: Final = LENGTH.times(LENGTH)
VOLUME: Final = AREA.times(LENGTH)
COUNT: Final = DIMENSIONLESS
"""A count of pieces (`pcs`): dimensionless, as a length over a length is (ADR 0027 §1)."""


@dataclass(frozen=True)
class Unit:
    """A unit suffix: `number` of it is `number * numerator / denominator` SI base units of `dimension`."""

    symbol: str
    numerator: float
    denominator: float
    dimension: Dimension

    @property
    def factor(self) -> float:
        return self.numerator / self.denominator

    def to_si(self, number: float) -> float:
        return number * self.numerator / self.denominator


_UNIT_LIST: Final = (
    Unit("mm", 1.0, 1000.0, LENGTH),
    Unit("cm", 1.0, 100.0, LENGTH),
    Unit("m", 1.0, 1.0, LENGTH),
    Unit("km", 1000.0, 1.0, LENGTH),
    Unit("deg", math.pi, 180.0, DIMENSIONLESS),
    Unit("rad", 1.0, 1.0, DIMENSIONLESS),
    Unit("gon", math.pi, 200.0, DIMENSIONLESS),
    Unit("%", 1.0, 100.0, DIMENSIONLESS),
    Unit("‰", 1.0, 1000.0, DIMENSIONLESS),
    Unit("s", 1.0, 1.0, TIME),
    Unit("min", 60.0, 1.0, TIME),
    Unit("h", 3600.0, 1.0, TIME),
    Unit("m/s", 1.0, 1.0, LENGTH.over(TIME)),
    Unit("km/h", 5.0, 18.0, LENGTH.over(TIME)),
    Unit("m/s^2", 1.0, 1.0, LENGTH.over(TIME).over(TIME)),
    Unit("m/s²", 1.0, 1.0, LENGTH.over(TIME).over(TIME)),
    Unit("g", 1.0, 1000.0, MASS),
    Unit("kg", 1.0, 1.0, MASS),
    Unit("t", 1000.0, 1.0, MASS),
    Unit("N", 1.0, 1.0, FORCE),
    Unit("kN", 1000.0, 1.0, FORCE),
    Unit("m2", 1.0, 1.0, AREA),
    Unit("m3", 1.0, 1.0, VOLUME),
    Unit("pcs", 1.0, 1.0, COUNT),
)

UNITS: Final[Mapping[str, Unit]] = MappingProxyType({unit.symbol: unit for unit in _UNIT_LIST})


def is_unit(symbol: str) -> bool:
    return symbol in UNITS


def unit(symbol: str) -> Unit:
    try:
        return UNITS[symbol]
    except KeyError:
        raise UnitError(f"unknown unit '{symbol}'") from None


def _check_exponents(dimension: Dimension) -> Dimension:
    if dimension is LENGTH or dimension is DIMENSIONLESS:  # nearly every value of an item, and in bounds
        return dimension
    if not dimension.within_bounds():
        raise UnitError(f"a dimension exponent beyond {MAX_EXPONENT} is not supported")
    return dimension


@dataclass(frozen=True)
class Quantity:
    """A value in SI base units with its dimension. The value is always finite, and every exponent is
    bounded."""

    value: float
    dimension: Dimension = DIMENSIONLESS

    def __post_init__(self) -> None:
        if not math.isfinite(self.value):
            raise UnitError("the result is not a finite number")
        _check_exponents(self.dimension)

    def same_dimension(self, other: Quantity, operation: str) -> None:
        if self.dimension != other.dimension:
            raise DimensionError(
                f"{operation} needs equal dimensions, found {self.dimension} and {other.dimension}"
            )

    def add(self, other: Quantity) -> Quantity:
        self.same_dimension(other, "addition")
        return Quantity(self.value + other.value, self.dimension)

    def sub(self, other: Quantity) -> Quantity:
        self.same_dimension(other, "subtraction")
        return Quantity(self.value - other.value, self.dimension)

    def mul(self, other: Quantity) -> Quantity:
        return Quantity(self.value * other.value, _check_exponents(self.dimension.times(other.dimension)))

    def div(self, other: Quantity) -> Quantity:
        if other.value == 0.0:
            raise UnitError("division by zero")
        return Quantity(self.value / other.value, _check_exponents(self.dimension.over(other.dimension)))

    def neg(self) -> Quantity:
        return Quantity(-self.value, self.dimension)

    def sqrt(self) -> Quantity:
        if self.value < 0.0:
            raise UnitError("the square root of a negative quantity is not real")
        return Quantity(math.sqrt(self.value), self.dimension.power(_HALF))

    def power(self, exponent: Quantity) -> Quantity:
        if not exponent.dimension.is_dimensionless:
            raise DimensionError(f"an exponent must be dimensionless, found {exponent.dimension}")
        e = exponent.value
        if self.dimension.is_dimensionless:
            dimension = DIMENSIONLESS
        else:
            if not e.is_integer():
                raise DimensionError("a dimensioned quantity can only be raised to a whole power")
            if abs(e) > MAX_EXPONENT:
                raise UnitError(
                    "the exponent of a dimensioned quantity must be between "
                    f"-{MAX_EXPONENT} and {MAX_EXPONENT}"
                )
            dimension = _check_exponents(self.dimension.power(Fraction(int(e))))
        try:
            value = math.pow(self.value, e)
        except ValueError:
            if self.value == 0.0 and e < 0.0:
                raise UnitError("division by zero") from None
            raise UnitError("the power of a negative number is not real") from None
        except OverflowError:
            raise UnitError("the result is not a finite number") from None
        return Quantity(value, dimension)


def quantity(number: float, symbol: str = "") -> Quantity:
    """A literal number with an optional unit suffix, converted to SI."""
    if not symbol:
        return Quantity(number, DIMENSIONLESS)
    suffix = unit(symbol)
    return Quantity(suffix.to_si(number), suffix.dimension)


def ratio(denominator: float) -> Quantity:
    """The dimensionless slope `1:denominator`."""
    if not math.isfinite(denominator) or denominator <= 0.0:
        raise UnitError("a ratio 1:n needs a positive finite n")
    return Quantity(1.0 / denominator, DIMENSIONLESS)


def to_unit(value: Quantity, symbol: str) -> float:
    """The number of `symbol` units in `value`, rounded to 15 significant digits so that a value converted
    back to the unit it came from is exact. The dimensions must match."""
    suffix = unit(symbol)
    if value.dimension != suffix.dimension:
        raise DimensionError(f"cannot express {value.dimension} in '{symbol}' of {suffix.dimension}")
    return float(f"{value.value * suffix.denominator / suffix.numerator:.15g}")
