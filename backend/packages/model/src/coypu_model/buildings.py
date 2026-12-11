"""Building heights and levels: the height chain of ADR 0009 and T-151, Part A.

Pure: numpy only. Each building takes the first height its rule gives, in the order ATTRIBUTE, SURFACE,
FLOORS, DEFAULT, and records that rule so the Inspector can say how sure it is. The block stands on the
lowest draped vertex of its footprint, and its roof sits at the median vertex height plus the height
(`building_levels`).

A value outside [MIN_HEIGHT_M, MAX_HEIGHT_M] is not trusted: the chain falls through to the next rule.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

import numpy as np


class HeightRule(StrEnum):
    ATTRIBUTE = "attribute"
    SURFACE = "surface"
    FLOORS = "floors"
    DEFAULT = "default"
    USER = "user"  # the user's own height, set in the Inspector (T-156); the computed rule is kept beside it


STOREY_M = 3.0
DEFAULT_HEIGHT_M = 9.0
MIN_HEIGHT_M = 2.0  # a parsed or measured height below this is not trusted
MAX_HEIGHT_M = 400.0  # nor above this
MIN_FLOORS = 1
MAX_FLOORS = 200
FOOT_M = 0.3048  # one foot, the unit of "40 ft" and "40'"
SURFACE_PERCENTILE = 90.0
MIN_SURFACE_SAMPLES = 5  # a SURFACE height needs at least this many valid samples ...
MIN_SURFACE_FRACTION = 0.25  # ... and at least this share of all the samples

HEIGHT_NAMES = ("height", "building:height", "vyska", "výška", "building_height")
FLOORS_NAMES = (
    "building:levels",
    "levels",
    "floors",
    "pocet_podlazi",
    "počet_podlaží",
    "pocetpodlazi",
    "pocet_nadzemnich_podlazi",
    "počet_nadzemních_podlaží",
)

_LENGTH = re.compile(r"(?P<number>[0-9]+(?:[.,][0-9]+)?|[.,][0-9]+)\s*(?P<unit>m|ft|')?", re.IGNORECASE)
_COUNT = re.compile(r"([0-9]+)(?:[.,]0*)?")


@dataclass(frozen=True)
class BuildingHeight:
    height_m: float
    rule: HeightRule
    # What the rule used: the attribute name and value, the floors, the surface sample counts. Not compared.
    inputs: Mapping[str, Any] = field(default_factory=dict, compare=False, hash=False)


def _as_float(value: int | float) -> float | None:
    """The value as a finite float, or None when it does not fit one (an int of 400 digits raises
    OverflowError, which must not escape: Part A review decision 2)."""
    try:
        number = float(value)
    except OverflowError:
        return None
    return number if math.isfinite(number) else None


def parse_length_m(
    value: str | int | float, *, min_m: float = MIN_HEIGHT_M, max_m: float = MAX_HEIGHT_M
) -> float | None:
    """A length in metres, or None when the value is not one in range.

    Accepted: a number; a number followed by `m`, ` m`, `ft` or `'` (a foot is 0.3048 m); a decimal comma; and
    a list such as `12;15`, of which the first value counts. Refused: anything else, a negative value, NaN, a
    number too large for a float, and a value outside [min_m, max_m] (by default the height range
    [MIN_HEIGHT_M, MAX_HEIGHT_M])."""
    if isinstance(value, bool):
        return None
    if isinstance(value, str):
        match = _LENGTH.fullmatch(value.split(";", 1)[0].strip())
        if match is None:
            return None
        metres = float(match["number"].replace(",", "."))
        unit = (match["unit"] or "m").lower()
        if unit in ("ft", "'"):
            metres *= FOOT_M
    elif isinstance(value, (int, float, np.integer, np.floating)):
        number = _as_float(value)
        if number is None:
            return None
        metres = number
    else:
        return None
    return metres if min_m <= metres <= max_m else None


def parse_count(value: str | int | float) -> int | None:
    """A storey count: an integer from MIN_FLOORS to MAX_FLOORS, or a float or text with no fraction; else
    None.

    A number too large for a float gives None, as `parse_length_m` does. Text longer than 16 characters is
    not read at all, so a count of thousands of digits cannot reach `int`."""
    if isinstance(value, bool):
        return None
    if isinstance(value, str):
        text = value.strip()
        if len(text) > 16:
            return None
        match = _COUNT.fullmatch(text)
        if match is None:
            return None
        count = int(match[1])
    elif isinstance(value, (int, np.integer)):
        if _as_float(value) is None:
            return None
        count = int(value)
    elif isinstance(value, (float, np.floating)):
        if _as_float(value) is None or not float(value).is_integer():
            return None
        count = int(value)
    else:
        return None
    return count if MIN_FLOORS <= count <= MAX_FLOORS else None


def _named(attributes: Mapping[str, Any], names: tuple[str, ...]) -> tuple[str, Any] | None:
    """The first of `names` that an attribute matches (case-insensitively), with the attribute's own name and
    value; names are tried in order, and a name that is absent passes to the next."""
    for name in names:
        wanted = name.casefold()
        for key, value in attributes.items():
            if isinstance(key, str) and key.casefold() == wanted:
                return key, value
    return None


def attribute_height(
    attributes: Mapping[str, Any], height_attribute: str | None
) -> tuple[float, str, Any] | None:
    """The ATTRIBUTE rule: `(height_m, attribute name, raw value)` of the first height attribute that parses.

    An explicit `height_attribute` is the only name tried."""
    names = (height_attribute,) if height_attribute is not None else HEIGHT_NAMES
    for name in names:
        found = _named(attributes, (name,))
        if found is None:
            continue
        metres = parse_length_m(found[1])
        if metres is not None:
            return metres, found[0], found[1]
    return None


def attribute_floors(
    attributes: Mapping[str, Any], floors_attribute: str | None
) -> tuple[int, str, Any] | None:
    """`(storeys, attribute name, raw value)` of the first storey attribute that parses; an explicit
    `floors_attribute` is the only name tried."""
    names = (floors_attribute,) if floors_attribute is not None else FLOORS_NAMES
    for name in names:
        found = _named(attributes, (name,))
        if found is None:
            continue
        count = parse_count(found[1])
        if count is not None:
            return count, found[0], found[1]
    return None


def surface_height(samples: np.ndarray) -> tuple[float, int, int] | None:
    """The SURFACE rule: `(height_m, sample count, valid count)` from the samples of the surface model above
    the bare ground inside a footprint (NaN where a sample is not valid).

    It applies only when at least max(MIN_SURFACE_SAMPLES, MIN_SURFACE_FRACTION of the samples) are valid. The
    height is their SURFACE_PERCENTILE, and it must lie within the height bounds."""
    values = np.asarray(samples, dtype=np.float64).ravel()
    valid = values[np.isfinite(values)]
    if valid.size == 0 or valid.size < max(MIN_SURFACE_SAMPLES, MIN_SURFACE_FRACTION * values.size):
        return None
    height = float(np.percentile(valid, SURFACE_PERCENTILE))
    if not MIN_HEIGHT_M <= height <= MAX_HEIGHT_M:
        return None
    return height, int(values.size), int(valid.size)


def building_height(
    attributes: Mapping[str, Any],
    *,
    height_attribute: str | None,
    floors_attribute: str | None,
    surface_heights_m: np.ndarray | None,
) -> BuildingHeight:
    """The height of one building and the rule that gave it: the first rule that gives a value wins.

    `surface_heights_m` holds the per-sample surface heights (NaN where a sample is not valid), or None when
    the project has no surface model; the SURFACE rule is then skipped."""
    attribute = attribute_height(attributes, height_attribute)
    if attribute is not None:
        metres, name, raw = attribute
        return BuildingHeight(metres, HeightRule.ATTRIBUTE, {"attribute": name, "value": raw})
    if surface_heights_m is not None:
        measured = surface_height(surface_heights_m)
        if measured is not None:
            metres, samples, valid = measured
            return BuildingHeight(metres, HeightRule.SURFACE, {"samples": samples, "valid_samples": valid})
    floors = attribute_floors(attributes, floors_attribute)
    if floors is not None:
        count, name, raw = floors
        metres = count * STOREY_M
        if MIN_HEIGHT_M <= metres <= MAX_HEIGHT_M:
            return BuildingHeight(
                metres,
                HeightRule.FLOORS,
                {"floors": count, "storey_m": STOREY_M, "attribute": name, "value": raw},
            )
    return BuildingHeight(DEFAULT_HEIGHT_M, HeightRule.DEFAULT)


def suggested_attribute_names(names: Iterable[str]) -> tuple[str | None, str | None]:
    """The height and storey attributes that `import.inspect` suggests for a file: the first name of
    HEIGHT_NAMES and of FLOORS_NAMES, in their order, that one of `names` matches case-insensitively; None
    where none does."""
    present = {name.casefold() for name in names if isinstance(name, str)}
    height = next((name for name in HEIGHT_NAMES if name.casefold() in present), None)
    floors = next((name for name in FLOORS_NAMES if name.casefold() in present), None)
    return height, floors


def building_levels(vertex_heights: np.ndarray, height_m: float) -> tuple[float, float]:
    """`(foot, roof)`: the block's base at the lowest draped vertex of its footprint, and its roof at the
    median vertex height plus `height_m`."""
    heights = np.asarray(vertex_heights, dtype=np.float64)
    heights = heights[np.isfinite(heights)]
    if heights.size == 0:
        raise ValueError("a building needs at least one finite vertex height")
    return float(heights.min()), float(np.median(heights)) + float(height_m)
