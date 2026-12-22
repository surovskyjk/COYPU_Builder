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

T-257 adds a `form` to each kind, its default first (`schema.FORMS`), with the parameters of that form:

- a bored tunnel (the default) or a tunnel of either form may give its portals a headwall, all three of
  `headwall_width_m`, `headwall_height_m` (above the rail) and `headwall_thickness_m`, and wing walls,
  `wing_length_m` long, splayed out by `wing_splay_deg` from the track's direction. Its lining then runs from
  headwall to headwall;
- a bored tunnel may give its lining a thickness, `lining_thickness_m` (T-269): the lining is then the
  profile's face and that face offset outwards by the thickness (`lining_rings`), as a section cuts it, the
  mesh sweeps it and the plan draws it. Without it the lining is the face alone, as before;
- a cut-and-cover tunnel (`cut_and_cover`) is a box with no profile: `inner_width_m`, `inner_height_m` (from
  its inner floor), `wall_thickness_m`, `roof_thickness_m`, `floor_thickness_m` and `floor_depth_m` (from the
  top of rail down to the inner floor), besides a tunnel's `portal_length_m` and `cover_m`;
- an underpass (`underpass`, a culvert) is a box across the track with no opening shape: `clear_width_m`,
  `clear_height_m`, `wall_thickness_m`, `deck_thickness_m` (its own deck slab under the track),
  `floor_thickness_m`, `formation_depth_m` (from the top of rail down to the slab's top), and optional wing
  walls, besides a culvert's `skew_deg` and `extension_m`;
- a noise wall (`noise`, a wall) is panels on posts: `side`, `offset_m` (its face from the track axis),
  `height_m`, `thickness_m`, `post_spacing_m` and `post_width_m`.

The loader takes text; the caller reads the file. Every refusal is a `StructureError` with a stable key, its
raw arguments and the English sentence (ADR 0019). A family's identity is the SHA-256 of its UTF-8 text.
"""

from __future__ import annotations

import hashlib
import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Final

from coypu_design.structures.schema import (
    BOX,
    BRIDGE,
    CULVERT,
    CUT_AND_COVER,
    FORMS,
    NOISE,
    PIPE,
    REGISTRY,
    TUNNEL,
    UNDERPASS,
)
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
FORM: Final = "structure.form"
MAX_SKEW_DEG: Final = 60.0
DECK_LEFT: Final = "deck_left_m"
DECK_RIGHT: Final = "deck_right_m"
HEADWALL: Final = ("headwall_width_m", "headwall_height_m", "headwall_thickness_m")
WING_LENGTH: Final = "wing_length_m"
WING_SPLAY: Final = "wing_splay_deg"
MAX_SPLAY_DEG: Final = 80.0
LINING_THICKNESS: Final = "lining_thickness_m"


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
_SIDE: Final = Rule(choices=(1.0, -1.0))
_SKEW: Final = Rule(low=-MAX_SKEW_DEG, high=MAX_SKEW_DEG)
_WINGS: Final[Mapping[str, Rule]] = {WING_LENGTH: _LENGTH, WING_SPLAY: Rule(low=0.0, high=MAX_SPLAY_DEG)}
_PORTALS: Final[Mapping[str, Rule]] = {**dict.fromkeys(HEADWALL, _POSITIVE), **_WINGS}
REQUIRED_BY_FORM: Final[Mapping[str, Mapping[str, Rule]]] = {
    BRIDGE: {
        "max_span_m": _POSITIVE,
        "abutment_length_m": _LENGTH,
        "foundation_depth_m": _LENGTH,
        "formation_depth_m": _LENGTH,
    },
    "bored": {"portal_length_m": _LENGTH, "cover_m": _LENGTH},
    CUT_AND_COVER: {
        "portal_length_m": _LENGTH,
        "cover_m": _LENGTH,
        "inner_width_m": _POSITIVE,
        "inner_height_m": _POSITIVE,
        "wall_thickness_m": _POSITIVE,
        "roof_thickness_m": _POSITIVE,
        "floor_thickness_m": _POSITIVE,
        "floor_depth_m": _LENGTH,
    },
    CULVERT: {"skew_deg": _SKEW, "extension_m": _LENGTH},
    UNDERPASS: {
        "skew_deg": _SKEW,
        "extension_m": _LENGTH,
        "clear_width_m": _POSITIVE,
        "clear_height_m": _POSITIVE,
        "wall_thickness_m": _POSITIVE,
        "deck_thickness_m": _POSITIVE,
        "floor_thickness_m": _POSITIVE,
        "formation_depth_m": _LENGTH,
    },
    "retaining": {"side": _SIDE, "freeboard_m": _LENGTH, "thickness_m": _POSITIVE},
    NOISE: {
        "side": _SIDE,
        "offset_m": _POSITIVE,
        "height_m": _POSITIVE,
        "thickness_m": _POSITIVE,
        "post_spacing_m": _POSITIVE,
        "post_width_m": _POSITIVE,
    },
}
"""The parameters each form needs, with the values it accepts."""
OPTIONAL_BY_FORM: Final[Mapping[str, Mapping[str, Rule]]] = {
    BRIDGE: {
        "max_spans": Rule(low=1.0, whole=True),
        DECK_LEFT: Rule(low=0.0, strict=True),
        DECK_RIGHT: Rule(low=0.0, strict=True),
    },
    "bored": {**_PORTALS, LINING_THICKNESS: _POSITIVE},
    CUT_AND_COVER: _PORTALS,
    CULVERT: {},
    UNDERPASS: _WINGS,
    "retaining": {},
    NOISE: {},
}
REQUIRED: Final[Mapping[str, Mapping[str, Rule]]] = {kind: REQUIRED_BY_FORM[FORMS[kind][0]] for kind in FORMS}
"""The parameters each kind needs in its default form."""
OPTIONAL: Final[Mapping[str, Mapping[str, Rule]]] = {kind: OPTIONAL_BY_FORM[FORMS[kind][0]] for kind in FORMS}
SHAPES_BY_FORM: Final[Mapping[str, tuple[str, ...]]] = {
    BRIDGE: ("deck", "pier"),
    "bored": ("profile",),
    CUT_AND_COVER: (),
    CULVERT: ("opening",),
    UNDERPASS: (),
    "retaining": (),
    NOISE: (),
}
SHAPES: Final[Mapping[str, tuple[str, ...]]] = {kind: SHAPES_BY_FORM[FORMS[kind][0]] for kind in FORMS}


@dataclass(frozen=True)
class ParameterSpec:
    """What the Structure tool shows of a parameter (T-257 contract 1): its name, its default, its unit
    (`m`, `deg`, or empty for a plain number), its bounds (None where open), whether the lower one is
    excluded, whether it is a whole number, and its choices."""

    name: str
    default: float
    unit: str
    low: float | None
    high: float | None
    strict: bool
    whole: bool
    choices: tuple[float, ...]


def unit_of(name: str) -> str:
    if name.endswith("_m"):
        return "m"
    if name.endswith("_deg"):
        return "deg"
    return ""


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
    form: str = ""

    def __post_init__(self) -> None:
        if not self.form:
            object.__setattr__(self, "form", FORMS[self.kind][0])

    @property
    def defaults(self) -> dict[str, float]:
        return dict(self.parameters)

    def rule_of(self, name: str) -> Rule | None:
        """What the parameter `name` must be in this family's form; None for a parameter of its own."""
        return REQUIRED_BY_FORM[self.form].get(name) or OPTIONAL_BY_FORM[self.form].get(name)

    def specs(self) -> tuple[ParameterSpec, ...]:
        """Its parameters as the Structure tool shows them, by name."""
        out = []
        for name, default in self.parameters:
            rule = self.rule_of(name) or Rule()
            out.append(
                ParameterSpec(
                    name=name,
                    default=default,
                    unit="" if rule.choices else unit_of(name),
                    low=None if math.isinf(rule.low) else rule.low,
                    high=None if math.isinf(rule.high) else rule.high,
                    strict=rule.strict,
                    whole=rule.whole,
                    choices=rule.choices,
                )
            )
        return tuple(out)

    def has_headwalls(self, params: Mapping[str, float]) -> bool:
        """A tunnel whose portals have a headwall: one that gives the three headwall parameters."""
        return self.kind == TUNNEL and all(name in params for name in HEADWALL)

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


def _check_parameter(kind: str, name: str, value: float, form: str = "") -> None:
    form = form or FORMS[kind][0]
    rule = REQUIRED_BY_FORM[form].get(name) or OPTIONAL_BY_FORM[form].get(name)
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
    form = str(data.get("form", FORMS[kind][0]))
    if form not in FORMS[kind]:
        raise StructureError(FORM, f"a {kind} is not of the form '{form}'", form=form, kind=kind)
    parameters = {str(name): float(value) for name, value in data["parameters"].items()}
    for name in REQUIRED_BY_FORM[form]:
        if name not in parameters:
            raise StructureError(
                PARAMETER_MISSING, f"a {kind} needs the parameter '{name}'", name=name, kind=kind
            )
    given = [name for name in HEADWALL if name in parameters]
    if kind == TUNNEL and given and len(given) < len(HEADWALL):
        name = next(name for name in HEADWALL if name not in parameters)
        raise StructureError(
            PARAMETER_MISSING, f"a {kind} needs the parameter '{name}'", name=name, kind=kind
        )
    for name, value in parameters.items():
        _check_parameter(kind, name, value, form)
    for shape in SHAPES_BY_FORM[form]:
        if shape not in data:
            raise StructureError(SHAPE_MISSING, f"a {kind} needs '{shape}'", shape=shape, kind=kind)
    deck = _polyline(data["deck"]) if kind == BRIDGE else ()
    profile = _polyline(data["profile"]) if "profile" in SHAPES_BY_FORM[form] else ()
    if deck and not min(z for _y, z in deck) < 0.0:
        raise StructureError(SHAPE, "the deck must reach below the formation: its soffit", shape="deck")
    if profile and not max(z for _y, z in profile) > 0.0:
        raise StructureError(SHAPE, "the tunnel profile must rise above the rail: its crown", shape="profile")
    opening = None
    if "opening" in SHAPES_BY_FORM[form]:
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
        form=form,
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
        _check_parameter(family.kind, name, values[name], family.form)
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


def crown_of(family: StructureFamily, params: Mapping[str, float]) -> float:
    """A tunnel's crown above the top of rail (T-257): its profile's highest point, or a cut-and-cover box's
    roof top."""
    if family.form == CUT_AND_COVER:
        return params["inner_height_m"] - params["floor_depth_m"] + params["roof_thickness_m"]
    return family.crown_m


def inner_profile(family: StructureFamily, params: Mapping[str, float]) -> tuple[tuple[float, float], ...]:
    """A tunnel's inside as a closed `(y, z)` polyline relative to the top of rail: its profile, or a
    cut-and-cover box's inner rectangle (T-257)."""
    if family.form != CUT_AND_COVER:
        return family.profile
    half = 0.5 * params["inner_width_m"]
    floor = -params["floor_depth_m"]
    roof = floor + params["inner_height_m"]
    return ((-half, floor), (half, floor), (half, roof), (-half, roof))


def _area(points: tuple[tuple[float, float], ...]) -> float:
    """The signed area of a closed `(y, z)` polygon: positive when it turns counter-clockwise."""
    closed = (*points[1:], points[0])
    return 0.5 * math.fsum(y0 * z1 - y1 * z0 for (y0, z0), (y1, z1) in zip(points, closed, strict=True))


def offset_outwards(
    polygon: tuple[tuple[float, float], ...], distance: float
) -> tuple[tuple[float, float], ...]:
    """A closed `(y, z)` polygon turned counter-clockwise and each of its edges moved `distance` outwards, the
    moved edges meeting at their mitres (T-269): one point per point of the polygon, in the same order. A
    polygon that already turns counter-clockwise keeps its points' order; another is reversed first."""
    points = tuple(polygon) if _area(tuple(polygon)) > 0.0 else tuple(polygon)[::-1]
    count = len(points)
    normals = []
    for k in range(count):
        (y0, z0), (y1, z1) = points[k], points[(k + 1) % count]
        length = math.hypot(y1 - y0, z1 - z0)
        normals.append((0.0, 0.0) if length == 0.0 else ((z1 - z0) / length, -(y1 - y0) / length))
    out = []
    for k in range(count):
        (ay, az), (by, bz) = normals[k - 1], normals[k]
        dot = 1.0 + ay * by + az * bz
        scale = distance / dot if dot > 1e-12 else distance
        out.append((points[k][0] + scale * (ay + by), points[k][1] + scale * (az + bz)))
    return tuple(out)


def lining_rings(
    family: StructureFamily, params: Mapping[str, float]
) -> tuple[tuple[tuple[float, float], ...], tuple[tuple[float, float], ...] | None]:
    """A bored tunnel's lining (T-269) as `(face, outer)`, both closed `(y, z)` polygons relative to the top
    of rail: its profile's face, and with `lining_thickness_m` that face offset outwards by the thickness
    (`offset_outwards`), the face then turned counter-clockwise as the outer one is, point for point. Without
    the thickness `outer` is None and the face is the profile as the family gives it."""
    thickness = float(params.get(LINING_THICKNESS, 0.0)) if family.form != CUT_AND_COVER else 0.0
    if not family.profile or thickness <= 0.0:
        return family.profile, None
    face = family.profile if _area(family.profile) > 0.0 else family.profile[::-1]
    return face, offset_outwards(face, thickness)


def lining_extent(family: StructureFamily, params: Mapping[str, float]) -> tuple[float, float]:
    """The across extent of a bored tunnel's lining, its rightmost and leftmost `y`: the outer face's with a
    thickness (`lining_rings`), else the profile's."""
    face, outer = lining_rings(family, params)
    across = [y for y, _z in (outer if outer is not None else face)]
    return min(across), max(across)


def lining_area(family: StructureFamily, params: Mapping[str, float]) -> float:
    """The area of a bored tunnel's lining ring across the track (T-269): its outer face's less its face's
    (`lining_rings`); 0 for a lining with no thickness."""
    face, outer = lining_rings(family, params)
    return 0.0 if outer is None else _area(outer) - _area(face)
