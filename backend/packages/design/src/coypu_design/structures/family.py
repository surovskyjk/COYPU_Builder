"""Structure families (T-195, contract 1): `load_family` reads a `coypu/structure/1` definition into a
`StructureFamily`, and `resolve` gives a placement's parameters.

A family is a kind (`bridge`, `tunnel`, `culvert` or `wall`), the modes it serves, its parameters with their
default values (SI numbers: metres, degrees for the culvert's skew, a plain number for a count or a side), and
the shapes its kind needs:

- a bridge: `max_span_m` (the spans are equal and as few as fit), `abutment_length_m`, `foundation_depth_m`
  (below the ground), `formation_depth_m` (rail top to the formation on the deck), an optional `max_spans`;
  `deck`, a closed polyline `(y, z)` relative to the formation at the axis, whose lowest point is the soffit;
  and `pier`, its `width_m` along the track and `length_m` across it. The optional `deck_left_m` and
  `deck_right_m` (T-252) are how far the deck reaches left and right of the axis: `deck_of` scales the
  polyline's points on that side across to it, and every reader of a placed deck reads it there;
- a tunnel: `portal_length_m`, `cover_m` (the ground needed above the crown); `profile`, a closed polyline
  `(y, z)` relative to the top of rail, whose highest point is the crown;
- a culvert: `skew_deg` (the angle of its centre line from square across the track, -60 to 60),
  `extension_m` (beyond each embankment toe); `opening`, a box (`width_m`, `height_m`) or a pipe
  (`diameter_m`);
- a wall: `side` (1 left, -1 right), `freeboard_m` (above the retained ground) and `thickness_m`.

The loader takes text; the caller reads the file. Every refusal is a `StructureError` with a stable key, its
raw arguments and the English sentence (ADR 0019). A family's identity is the SHA-256 of its UTF-8 text.
"""

from __future__ import annotations

import hashlib
import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Final

from coypu_design.structures.schema import BOX, BRIDGE, CULVERT, PIPE, REGISTRY, TUNNEL, WALL
from coypu_kernel.modes import Mode
from coypu_params.errors import DefinitionError
from coypu_params.loader import load

DEFINITION: Final = "structure.definition"
NOT_TEXT: Final = "structure.not_text"
PARAMETER_MISSING: Final = "structure.parameter_missing"
SHAPE_MISSING: Final = "structure.shape_missing"
UNKNOWN_PARAMETER: Final = "structure.unknown_parameter"
PARAMETER: Final = "structure.parameter"
SHAPE: Final = "structure.shape"
MAX_SKEW_DEG: Final = 60.0
DECK_LEFT: Final = "deck_left_m"
DECK_RIGHT: Final = "deck_right_m"


class StructureError(ValueError):
    """A family, a parameter, a range or a placement that is refused. `key` is stable and `args` holds the raw
    values the sentence names, so a client translates it without reading the English."""

    def __init__(self, key: str, message: str, **args: str | int | float) -> None:
        super().__init__(message)
        self.key = key
        self.message = message
        self.args_map: dict[str, str | int | float] = dict(args)


@dataclass(frozen=True)
class Rule:
    """What a parameter must be: at least `low` (above it when `strict`), at most `high`, a whole number when
    `whole`, or one of `choices`."""

    low: float = -math.inf
    strict: bool = False
    high: float = math.inf
    whole: bool = False
    choices: tuple[float, ...] = ()

    def accepts(self, value: float) -> bool:
        if not math.isfinite(value):
            return False
        if self.choices:
            return value in self.choices
        if self.whole and value != math.floor(value):
            return False
        above = value > self.low if self.strict else value >= self.low
        return above and value <= self.high


_LENGTH: Final = Rule(low=0.0)
_POSITIVE: Final = Rule(low=0.0, strict=True)
REQUIRED: Final[Mapping[str, Mapping[str, Rule]]] = {
    BRIDGE: {
        "max_span_m": _POSITIVE,
        "abutment_length_m": _LENGTH,
        "foundation_depth_m": _LENGTH,
        "formation_depth_m": _LENGTH,
    },
    TUNNEL: {"portal_length_m": _LENGTH, "cover_m": _LENGTH},
    CULVERT: {"skew_deg": Rule(low=-MAX_SKEW_DEG, high=MAX_SKEW_DEG), "extension_m": _LENGTH},
    WALL: {"side": Rule(choices=(1.0, -1.0)), "freeboard_m": _LENGTH, "thickness_m": _POSITIVE},
}
"""The parameters each kind needs, with the values it accepts."""
OPTIONAL: Final[Mapping[str, Mapping[str, Rule]]] = {
    BRIDGE: {
        "max_spans": Rule(low=1.0, whole=True),
        DECK_LEFT: Rule(low=0.0, strict=True),
        DECK_RIGHT: Rule(low=0.0, strict=True),
    },
    TUNNEL: {},
    CULVERT: {},
    WALL: {},
}
SHAPES: Final[Mapping[str, tuple[str, ...]]] = {
    BRIDGE: ("deck", "pier"),
    TUNNEL: ("profile",),
    CULVERT: ("opening",),
    WALL: (),
}


@dataclass(frozen=True)
class Opening:
    """A culvert's opening: a box `width × height`, or a pipe of `diameter` (width and height both)."""

    shape: str
    width_m: float
    height_m: float


@dataclass(frozen=True)
class StructureFamily:
    name: str
    kind: str
    modes: tuple[Mode, ...]
    description: str
    parameters: tuple[tuple[str, float], ...]
    deck: tuple[tuple[float, float], ...] = ()
    pier_width_m: float = 0.0
    pier_length_m: float = 0.0
    profile: tuple[tuple[float, float], ...] = ()
    opening: Opening | None = None
    sha256: str = ""
    text: str = ""

    @property
    def defaults(self) -> dict[str, float]:
        return dict(self.parameters)

    @property
    def deck_depth_m(self) -> float:
        """The soffit's depth below the formation: the deck polyline's lowest point."""
        return -min(z for _y, z in self.deck) if self.deck else 0.0

    @property
    def crown_m(self) -> float:
        """The crown's height above the top of rail: the tunnel profile's highest point."""
        return max(z for _y, z in self.profile) if self.profile else 0.0


def _definition(text: str, source: str) -> dict[str, Any]:
    try:
        return REGISTRY.validate(load(text, source=source))
    except DefinitionError as error:
        raise StructureError(
            DEFINITION,
            f"{source}:{error.line}:{error.column}: {error.message}",
            line=error.line,
            column=error.column,
            detail=error.message,
        ) from error


def _polyline(raw: Any) -> tuple[tuple[float, float], ...]:
    return tuple((float(y), float(z)) for y, z in raw)


def _check_parameter(kind: str, name: str, value: float) -> None:
    rule = REQUIRED[kind].get(name) or OPTIONAL[kind].get(name)
    if rule is not None and not rule.accepts(value):
        raise StructureError(PARAMETER, f"'{name}' cannot be {value:g} for a {kind}", name=name, value=value)
    if rule is None and not math.isfinite(value):
        raise StructureError(PARAMETER, f"'{name}' must be finite", name=name, value=str(value))


def load_family(text: str, *, source: str = "structure family") -> StructureFamily:
    """Read a structure family from `text`. Raises `StructureError` for a family that cannot be used."""
    if not isinstance(text, str):
        raise StructureError(NOT_TEXT, "a structure family is text")
    data = _definition(text, source)
    kind = data["kind"]
    parameters = {str(name): float(value) for name, value in data["parameters"].items()}
    for name in REQUIRED[kind]:
        if name not in parameters:
            raise StructureError(
                PARAMETER_MISSING, f"a {kind} needs the parameter '{name}'", name=name, kind=kind
            )
    for name, value in parameters.items():
        _check_parameter(kind, name, value)
    for shape in SHAPES[kind]:
        if shape not in data:
            raise StructureError(SHAPE_MISSING, f"a {kind} needs '{shape}'", shape=shape, kind=kind)
    deck = _polyline(data["deck"]) if kind == BRIDGE else ()
    profile = _polyline(data["profile"]) if kind == TUNNEL else ()
    if deck and not min(z for _y, z in deck) < 0.0:
        raise StructureError(SHAPE, "the deck must reach below the formation: its soffit", shape="deck")
    if profile and not max(z for _y, z in profile) > 0.0:
        raise StructureError(SHAPE, "the tunnel profile must rise above the rail: its crown", shape="profile")
    opening = None
    if kind == CULVERT:
        raw = data["opening"]
        if raw["shape"] == BOX:
            opening = Opening(BOX, float(raw["width_m"]), float(raw["height_m"]))
        else:
            assert raw["shape"] == PIPE
            opening = Opening(PIPE, float(raw["diameter_m"]), float(raw["diameter_m"]))
    pier = data.get("pier", {}) if kind == BRIDGE else {}
    return StructureFamily(
        name=data["name"],
        kind=kind,
        modes=tuple(Mode(mode) for mode in data["modes"]),
        description=str(data.get("description", "")),
        parameters=tuple(sorted(parameters.items())),
        deck=deck,
        pier_width_m=float(pier.get("width_m", 0.0)),
        pier_length_m=float(pier.get("length_m", 0.0)),
        profile=profile,
        opening=opening,
        sha256=hashlib.sha256(text.encode("utf-8")).hexdigest(),
        text=text,
    )


def resolve(family: StructureFamily, overrides: Mapping[str, float] | None = None) -> dict[str, float]:
    """The family's parameters with a placement's overrides, each checked. An override of a parameter the
    family does not declare is refused."""
    values = family.defaults
    for name, value in sorted((overrides or {}).items()):
        if name not in values:
            raise StructureError(
                UNKNOWN_PARAMETER,
                f"'{family.name}' has no parameter '{name}'",
                name=name,
                family=family.name,
            )
        values[name] = float(value)
        _check_parameter(family.kind, name, values[name])
    return values


def deck_extent(deck: tuple[tuple[float, float], ...]) -> tuple[float, float]:
    """The across extent of a deck polyline: its rightmost and leftmost `y`."""
    across = [y for y, _z in deck]
    return min(across), max(across)


def deck_of(
    family: StructureFamily, params: Mapping[str, float] | None = None
) -> tuple[tuple[float, float], ...]:
    """A placed bridge's deck polyline (T-252): the family's, with each side reaching as far as `deck_left_m`
    (left of the axis) and `deck_right_m` (right of it) in `params`. The points of a side are scaled across,
    so the deck keeps its shape and its depth. A side the parameters leave out, or give the polyline's own
    reach, keeps the family's points as they are."""
    deck = family.deck
    if not deck or not params or (DECK_LEFT not in params and DECK_RIGHT not in params):
        return deck
    right_own, left_own = deck_extent(deck)
    left = float(params.get(DECK_LEFT, left_own))
    right = float(params.get(DECK_RIGHT, -right_own))
    left_scale = left / left_own if left_own > 0.0 and left != left_own else None
    right_scale = right / -right_own if right_own < 0.0 and right != -right_own else None
    if left_scale is None and right_scale is None:
        return deck
    return tuple(
        (
            y * left_scale
            if y > 0.0 and left_scale is not None
            else y * right_scale
            if y < 0.0 and right_scale is not None
            else y,
            z,
        )
        for y, z in deck
    )
