"""The length unit of a LandXML file (T-309): `<Units><Metric linearUnit="…">` or `<Imperial …>`.

Every length of the file (coordinates, stations, lengths, radii, heights) is in that unit, and the reader
turns each into metres as it reads the raw alignment, so nothing after `read_landxml` meets another unit. A
file with no unit is in metres, as before. A unit the table does not hold is refused: a guess would place the
line somewhere else, or build it at another size.

Two values have units of their own. The heights are in `elevationUnit` where the file names it, else in the
linear unit. The cant is in millimetres, but in inches in a file whose unit is one of feet, inches or miles,
unless its gauge is in metres or millimetres. The reader uses no angle and no gradient of the file: bearings
come from its points and grades from its heights.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Final

FOOT_M: Final = 0.3048
US_SURVEY_FOOT_M: Final = 1200.0 / 3937.0
INCH_MM: Final = 25.4
METRES: Final[dict[str, float]] = {
    "meter": 1.0,
    "metre": 1.0,
    "m": 1.0,
    "millimeter": 0.001,
    "millimetre": 0.001,
    "mm": 0.001,
    "centimeter": 0.01,
    "centimetre": 0.01,
    "cm": 0.01,
    "kilometer": 1000.0,
    "kilometre": 1000.0,
    "km": 1000.0,
    "foot": FOOT_M,
    "feet": FOOT_M,
    "ft": FOOT_M,
    "internationalfoot": FOOT_M,
    "ussurveyfoot": US_SURVEY_FOOT_M,
    "ussurveyfeet": US_SURVEY_FOOT_M,
    "ftus": US_SURVEY_FOOT_M,
    "inch": 0.0254,
    "mile": 1609.344,
}
"""Metres in one unit, by its name in lower case without spaces, hyphens and underscores."""


@dataclass(frozen=True)
class LinearUnit:
    """A file's units: the name it gives, metres in one unit of length and of height, and whether it is one
    of feet, inches or miles."""

    name: str = "meter"
    metres: float = 1.0
    height_metres: float = 1.0
    imperial: bool = False

    @property
    def converts(self) -> bool:
        return self.metres != 1.0 or self.height_metres != 1.0


METRE: Final = LinearUnit()


def _metres(name: str) -> float:
    key = "".join(ch for ch in name.lower() if ch not in " -_")
    found = METRES.get(key)
    if found is None:
        from coypu_design.message_keys import MESSAGES  # noqa: PLC0415 - only a refusal needs the table
        from coypu_kernel.messages import keyed  # noqa: PLC0415

        raise keyed(MESSAGES, "landxml.unit_refused", unit=name)
    return found


def linear_unit(units: Iterable[ET.Element]) -> LinearUnit:
    """The unit that the children of a file's `Units` name. Raises the keyed refusal of an unknown one."""
    for element in units:
        tag = element.tag.rsplit("}", 1)[-1]
        if tag not in ("Metric", "Imperial"):
            continue
        name = (element.get("linearUnit") or "").strip() or ("meter" if tag == "Metric" else tag)
        metres = _metres(name)
        heights = (element.get("elevationUnit") or "").strip()
        return LinearUnit(name, metres, _metres(heights) if heights else metres, metres in _IMPERIAL)
    return METRE


_IMPERIAL: Final = frozenset({FOOT_M, US_SURVEY_FOOT_M, 0.0254, 1609.344})


def gauge_metres(value: float, unit: LinearUnit) -> tuple[float, bool]:
    """A gauge or cant base of a file in another unit than the metre, in metres, and whether the file gave it
    in metres or millimetres: the reading that makes it a track, between 0.5 and 2.5 m. Metres come first,
    since 1.435 is no gauge in feet."""
    if 0.5 <= value <= 2.5:
        return value, True
    if unit.imperial:
        for metres in (FOOT_M, INCH_MM / 1000.0):
            if 0.5 <= value * metres <= 2.5:
                return value * metres, False
    return value / 1000.0, True
