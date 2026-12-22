"""Junction families (ADR 0020 §1): `load_family` reads a `coypu/junction/1` definition into a
`JunctionFamily`.

The loader takes text; the caller reads the file. Every refusal is a `FamilyError(key, args)`: `key` is a
stable message key and `args` are its values (the T-163 Part B convention). A family that breaks the
definition language, a cap or the schema is refused as `family.definition`, with the line, the column and
the message.

Derived quantities: the crossing angle `alpha = atan(1/n)`, the tangent length `t = R·tan(θ/2)` of the
family's arc, whose turn θ is α (α/2 for each arc of a symmetrical turnout), and the minimum spacing of two
tracks a crossover of this turnout fits between, `2·b·sin α`.
"""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass
from typing import Any, Final

from coypu_design.junctions.schema import REGISTRY, TANGENT
from coypu_kernel.modes import Mode
from coypu_params.errors import DefinitionError
from coypu_params.loader import load

TURNOUT: Final = "turnout"
SYMMETRICAL_TURNOUT: Final = "symmetrical_turnout"
CROSSOVER: Final = "crossover"
SCISSORS: Final = "scissors"
DIAMOND: Final = "diamond"
SINGLE_SLIP: Final = "single_slip"
DOUBLE_SLIP: Final = "double_slip"
KINDS: Final = (TURNOUT, SYMMETRICAL_TURNOUT, CROSSOVER, SCISSORS, DIAMOND, SINGLE_SLIP, DOUBLE_SLIP)
TURNOUT_KINDS: Final = frozenset({TURNOUT, SYMMETRICAL_TURNOUT})
CROSSOVER_KINDS: Final = frozenset({CROSSOVER, SCISSORS})
CROSSING_KINDS: Final = frozenset({DIAMOND, SINGLE_SLIP, DOUBLE_SLIP})
SLIP_KINDS: Final = frozenset({SINGLE_SLIP, DOUBLE_SLIP})

_TURNOUT_FIELDS: Final = ("radius_m", "crossing_ratio", "a_m", "b_m", "switch_length_m", "bearer", "rail")
_CROSSING_FIELDS: Final = ("angle", "b_m", "bearer", "rail")


class KeyedError(ValueError):
    """A refusal with a stable message `key` and its values `message_args`; `args` is the pair of them."""

    def __init__(self, key: str, args: tuple = ()):
        self.key = key
        self.message_args = tuple(args)
        super().__init__(key, self.message_args)

    def __str__(self) -> str:
        return f"{self.key}: {', '.join(str(a) for a in self.message_args)}"


class FamilyError(KeyedError):
    """A family that cannot be used."""


@dataclass(frozen=True)
class BearerRule:
    """Bearers every `spacing_m`, `width_m` wide, reaching `overhang_m` past the outermost rail heads, their
    length rounded up to `length_step_m` and capped at `max_length_m`."""

    spacing_m: float
    width_m: float
    overhang_m: float
    length_step_m: float
    max_length_m: float


@dataclass(frozen=True)
class RailSpec:
    """The rail: its head width, its generic name, and the distance from the theoretical crossing point to the
    start of the nose. `flangeway_m` and `check_length_m`, when given, place the wing and check rails."""

    head_width_m: float
    name: str
    nose_offset_m: float
    flangeway_m: float | None = None
    check_length_m: float | None = None


@dataclass(frozen=True)
class CurvedRule:
    """A turnout may be bent onto a main-track arc of radius at least `min_main_radius_m`; its diverging leg's
    radius must stay at least `min_leg_radius_m`."""

    min_main_radius_m: float
    min_leg_radius_m: float


@dataclass(frozen=True)
class AngleRule:
    """The crossing angle a diamond or slip accepts: its own ratio within `tolerance_deg`, or a range."""

    ratio: float | None = None
    tolerance_deg: float | None = None
    min_deg: float | None = None
    max_deg: float | None = None

    def accepts(self, angle_rad: float) -> bool:
        degrees = math.degrees(angle_rad)
        if self.ratio is not None and self.tolerance_deg is not None:
            return abs(degrees - math.degrees(math.atan(1.0 / self.ratio))) <= self.tolerance_deg
        assert self.min_deg is not None and self.max_deg is not None
        return self.min_deg <= degrees <= self.max_deg


@dataclass(frozen=True)
class JunctionFamily:
    name: str
    kind: str
    mode: Mode
    gauge_m: float
    radius_m: float | None
    crossing_ratio: float | None
    a_m: float | None
    b_m: float | None
    switch_length_m: float | None
    bearer: BearerRule | None
    rail: RailSpec | None
    curved: CurvedRule | None
    turnout: str | None
    angle: AngleRule | None
    slip_radius_m: float | None
    source_hash: str
    streets: tuple[Mode, ...] = ()
    """The street modes a crossing's second track may have besides the family's own (T-265): a street is
    crossed on the level, with rails on the main track only."""

    @property
    def alpha(self) -> float:
        """The crossing angle α = atan(1/n) of a turnout family (rad)."""
        if self.crossing_ratio is None:
            raise FamilyError("family.no_crossing_ratio", (self.name,))
        return math.atan(1.0 / self.crossing_ratio)

    @property
    def arc_turn(self) -> float:
        """The turn of each of the family's arcs: α, or α/2 for each arc of a symmetrical turnout."""
        return self.alpha / 2.0 if self.kind == SYMMETRICAL_TURNOUT else self.alpha

    @property
    def t(self) -> float:
        """The tangent length R·tan(θ/2) of the family's arc of turn θ (`arc_turn`)."""
        if self.radius_m is None:
            raise FamilyError("family.no_radius", (self.name,))
        return _tangent(self.radius_m, self.arc_turn)

    @property
    def min_crossover_spacing_m(self) -> float:
        """The smallest track spacing a crossover of this turnout fits: d / sin α ≥ 2·b."""
        assert self.b_m is not None
        return 2.0 * self.b_m * math.sin(self.alpha)

    @property
    def min_crossing_b_m(self) -> float:
        """The shortest `b` at which the inner rails of the two legs cross before the end of the turnout."""
        theta = self.arc_turn
        g = self.gauge_m
        if self.kind == SYMMETRICAL_TURNOUT:
            return (g / 2.0) * math.cos(theta) / math.sin(theta)
        return (g / 2.0) * (1.0 + math.cos(theta)) / math.sin(theta)


def _tangent(radius: float, turn: float) -> float:
    return radius * math.tan(turn / 2.0)


def _definition(text: str, source: str) -> dict[str, Any]:
    try:
        definition = load(text, source=source)
        return REGISTRY.validate(definition)
    except DefinitionError as error:
        raise FamilyError("family.definition", (error.line, error.column, error.message)) from error


def _float(value: Any) -> float | None:
    return None if value is None else float(value)


def _require(data: dict[str, Any], kind: str, fields: tuple[str, ...]) -> None:
    for name in fields:
        if name not in data:
            raise FamilyError("family.field_missing", (name, kind))


def _length(value: Any, tangent: float | None) -> float | None:
    if value == TANGENT:
        return tangent
    return _float(value)


def load_family(text: str, *, source: str = "junction family") -> JunctionFamily:
    """Read a junction family from `text`. Raises `FamilyError` for a family that cannot be used."""
    if not isinstance(text, str):
        raise FamilyError("family.not_text", ())
    data = _definition(text, source)
    kind = data["kind"]
    if kind not in KINDS:
        raise FamilyError("family.unknown_kind", (kind,))
    if kind in TURNOUT_KINDS:
        _require(data, kind, _TURNOUT_FIELDS)
    elif kind in CROSSOVER_KINDS:
        if "turnout" not in data:
            raise FamilyError("family.turnout_missing", (kind,))
    else:
        _require(data, kind, _CROSSING_FIELDS)
        if kind in SLIP_KINDS:
            _require(data, kind, ("slip_radius_m",))

    radius = _float(data.get("radius_m"))
    ratio = _float(data.get("crossing_ratio"))
    if ratio is not None and not ratio > 1.0:
        raise FamilyError("family.ratio_not_above_one", (ratio,))
    if radius is not None and not radius > 0.0:
        raise FamilyError("family.radius_not_positive", (radius,))
    tangent = None
    if radius is not None and ratio is not None:
        turn = math.atan(1.0 / ratio) / (2.0 if kind == SYMMETRICAL_TURNOUT else 1.0)
        tangent = _tangent(radius, turn)
    for name in ("a_m", "b_m"):
        if data.get(name) == TANGENT and tangent is None:
            raise FamilyError("family.tangent_undefined", (name,))
    a = _length(data.get("a_m"), tangent)
    b = _length(data.get("b_m"), tangent)
    if tangent is not None:
        if a is not None and a < tangent:
            raise FamilyError("family.a_below_tangent", (a, tangent))
        if b is not None and b < tangent:
            raise FamilyError("family.b_below_tangent", (b, tangent))
    if kind not in TURNOUT_KINDS and b is not None and not b > 0.0:
        raise FamilyError("family.length_not_positive", ("b_m", b))

    bearer = None
    if "bearer" in data:
        raw = data["bearer"]
        bearer = BearerRule(*(float(raw[k]) for k in BearerRule.__dataclass_fields__))
        if not bearer.spacing_m > 0.0:
            raise FamilyError("family.bearer_spacing_not_positive", (bearer.spacing_m,))
        if bearer.width_m >= bearer.spacing_m:
            raise FamilyError("family.bearer_wider_than_spacing", (bearer.width_m, bearer.spacing_m))
    rail = None
    if "rail" in data:
        raw = data["rail"]
        rail = RailSpec(
            float(raw["head_width_m"]),
            str(raw["name"]),
            float(raw["nose_offset_m"]),
            _float(raw.get("flangeway_m")),
            _float(raw.get("check_length_m")),
        )
    curved = None
    if "curved" in data:
        raw = data["curved"]
        curved = CurvedRule(float(raw["min_main_radius_m"]), float(raw["min_leg_radius_m"]))
    angle = None
    if "angle" in data:
        raw = data["angle"]
        angle = AngleRule(
            _float(raw.get("ratio")),
            _float(raw.get("tolerance_deg")),
            _float(raw.get("min_deg")),
            _float(raw.get("max_deg")),
        )
        if angle.ratio is not None and not angle.ratio > 1.0:
            raise FamilyError("family.ratio_not_above_one", (angle.ratio,))
        if angle.min_deg is not None and angle.max_deg is not None and angle.min_deg > angle.max_deg:
            raise FamilyError("family.angle_range_empty", (angle.min_deg, angle.max_deg))
    slip_radius = _float(data.get("slip_radius_m"))
    if slip_radius is not None and not slip_radius > 0.0:
        raise FamilyError("family.radius_not_positive", (slip_radius,))

    family = JunctionFamily(
        name=data["name"],
        kind=kind,
        mode=Mode(data["mode"]),
        gauge_m=float(data["gauge_m"]),
        radius_m=radius,
        crossing_ratio=ratio,
        a_m=a,
        b_m=b,
        switch_length_m=_float(data.get("switch_length_m")),
        bearer=bearer,
        rail=rail,
        curved=curved,
        turnout=data.get("turnout"),
        angle=angle,
        slip_radius_m=slip_radius,
        source_hash=hashlib.sha256(text.encode("utf-8")).hexdigest(),
        streets=tuple(Mode(mode) for mode in data.get("streets", ())),
    )
    if family.streets and kind != DIAMOND:
        raise FamilyError("family.streets_not_diamond", (kind,))
    if kind in TURNOUT_KINDS:
        assert b is not None
        need = family.min_crossing_b_m
        if b < need:
            raise FamilyError("family.legs_do_not_cross", (b, need))
    return family
