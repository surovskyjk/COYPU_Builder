"""Two optional members of an item (T-286): how the library shows it (`library`), and the range each of its
parameters may take (`limits`). An item without them keeps its text, its hash and its behaviour.

`library {group, words, view}`: the group the item is listed under, more search words (in any language), and
the direction a thumbnail looks from, `[azimuth, elevation]` in degrees: azimuth 0 looks at the item from +x,
90 from +y, 180 from -x and 270 from -y.

`limits {<number parameter>: [least, most]}`: each bound is a value with the parameter's dimension. The
default must lie within, and a placement's value outside is refused with `placement.parameter`, its arguments
naming the parameter and the bounds in SI.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Final

from coypu_params import ExpressionError, UnitError, compile_expr
from coypu_params.units import DIMENSIONLESS, Dimension

GROUP_PATTERN: Final = "^[a-z][a-z0-9_]{0,31}$"
DEFAULT_VIEW: Final = (310.0, 27.0)
"""From the front right and a little above: where thumbnails looked from before an item could say so."""

LIBRARY_SCHEMA: Final[Mapping[str, Any]] = {
    "type": "object",
    "required": ["group"],
    "additionalProperties": False,
    "properties": {
        "group": {"type": "string", "pattern": GROUP_PATTERN},
        "words": {
            "type": "array",
            "maxItems": 24,
            "uniqueItems": True,
            "items": {"type": "string", "minLength": 1, "maxLength": 40},
        },
        "view": {
            "type": "array",
            "prefixItems": [
                {"type": "number", "minimum": 0, "maximum": 360},
                {"type": "number", "minimum": -30, "maximum": 80},
            ],
            "minItems": 2,
            "maxItems": 2,
        },
    },
}
_BOUND: Final = {"anyOf": [{"type": "number"}, {"type": "string", "minLength": 1, "maxLength": 100}]}
LIMITS_SCHEMA: Final[Mapping[str, Any]] = {
    "type": "object",
    "maxProperties": 64,
    "additionalProperties": {"type": "array", "minItems": 2, "maxItems": 2, "items": _BOUND},
}


@dataclass(frozen=True)
class LibraryMember:
    """An item's `library` member: its group, its extra search words and its thumbnail's direction [deg]."""

    group: str = ""
    words: tuple[str, ...] = ()
    view: tuple[float, float] = DEFAULT_VIEW


NO_LIBRARY: Final = LibraryMember()


def library_of(raw: Mapping[str, Any] | None) -> LibraryMember:
    if raw is None:
        return NO_LIBRARY
    azimuth, elevation = raw.get("view", DEFAULT_VIEW)
    return LibraryMember(
        str(raw["group"]),
        tuple(str(word) for word in raw.get("words", ())),
        (float(azimuth), float(elevation)),
    )


def bound(raw: float | str, dimension: Dimension) -> float | None:
    """A bound's SI value, or None when it is not a value of `dimension` with its unit."""
    if isinstance(raw, int | float):
        return float(raw) if dimension == DIMENSIONLESS and not isinstance(raw, bool) else None
    try:
        quantity = compile_expr(raw).evaluate({})
    except (ExpressionError, UnitError):
        return None
    return float(quantity.value) if quantity.dimension == dimension else None
