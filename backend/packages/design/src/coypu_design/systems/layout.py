"""The layout rule `coypu/layout/1` (ADR 0022 §5, ADR 0016): a named rule that places a system's objects.

A layout rule names its `kind` (one of `KINDS`), the `mode` whose active rule pack it reads, its parameters
(each a value with its unit, `3 m`), the item or assembly each of its roles places (`places`, by name or by
SHA-256), and the rule-pack limits it reads (`limits`). Each kind fixes its roles, the parameters it needs and
the limits it reads (`KIND_SPECS`): a rule that leaves one out, or names one its kind does not know, is
refused at the line and column of the offending node.

The loader is the definition language's, so its caps hold: 1 MiB, 25 000 lines and nodes, no anchors, aliases,
tags or merge keys. It takes text and opens no file. Every refusal is a `RuleError` with a stable key.
"""

from __future__ import annotations

import hashlib
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Final

from coypu_design.placement.errors import PlacementError
from coypu_design.placement.item import NAME_PATTERN, SHA256_PATTERN, sources_of
from coypu_design.rules.schema import LIMITS
from coypu_design.sources import SOURCES_SCHEMA, Source
from coypu_params import DefinitionError, ExpressionError, UnitError, compile_expr, load
from coypu_params.loader import MAX_BYTES, Definition, locate
from coypu_params.schema import LazySchema, Schema
from coypu_params.units import DIMENSIONLESS, LENGTH, TIME, Dimension

SCHEMA_KIND: Final = "layout"
MAJOR: Final = 1
MODES: Final = ("heavy_rail", "light_rail_tram", "trolleybus", "road_service")
RAIL_MODES: Final = ("heavy_rail", "light_rail_tram")
ROAD_MODES: Final = ("trolleybus", "road_service")
MAX_PARAMETERS: Final = 32
MAX_LIMITS: Final = 32

CATENARY: Final = "catenary"
PLATFORM: Final = "platform"
TROLLEYBUS: Final = "trolleybus"
SIGNALS: Final = "signals"
CROSSING: Final = "crossing"
POSTS: Final = "posts"
PLATFORM_FURNITURE: Final = "platform_furniture"
SIGNS: Final = "signs"
KINDS: Final = (CATENARY, PLATFORM, TROLLEYBUS, SIGNALS, CROSSING, POSTS, PLATFORM_FURNITURE, SIGNS)
AVAILABLE: Final = frozenset(KINDS)
"""The kinds this build runs. A kind that is known but not in this set loads and lists, and a run of it is
refused with `rule.not_available`."""

# The rule-pack limits the kinds read (`coypu_design.rules.schema.LIMITS`), metres each.
STAGGER: Final = "catenary.stagger_m"
MAX_OFFSET: Final = "catenary.max_offset_m"
MAX_SPAN: Final = "catenary.max_span_m"
MIN_SPAN: Final = "catenary.min_span_m"
EDGE_OFFSET: Final = "platform.edge_offset_m"
HEIGHT_ABOVE_RAIL: Final = "platform.height_above_rail_m"
APPROACH_DISTANCE: Final = "signals.approach_distance_m"
SIGNAL_TYPES: Final = ("main", "shunting")
"""The signal types a signals rule may name (T-261): each reads its own approach limit, `TYPED_APPROACH`."""
TYPED_APPROACH: Final = "signals.{type}.approach_distance_m"
BARRIER_DISTANCE: Final = "crossing.barrier_distance_m"
EQUIPMENT_DISTANCE: Final = "crossing.equipment_distance.min"
DEFAULT_BARRIER_DISTANCE_M: Final = 4.0
"""What a whole level crossing stands clear by when the active pack does not define `BARRIER_DISTANCE`."""
FURNITURE_ROLES: Final = ("shelter", "light", "clock", "display", "bench", "bin")
"""What a platform-furniture rule may place (T-286), in the order it places them."""
CANT_DEFICIENCY: Final = "cant_deficiency.max"
"""What a curve's speed is read from (`checks.speed.curve_speed`), for a signs rule's speed boards (T-287)."""
SPAN_LIMITS: Final = (STAGGER, MAX_OFFSET, MAX_SPAN, MIN_SPAN)

# T-280: the protections and the deck types of a whole level crossing, and what each places. A crossing rule
# without a `protection` is T-197's: a deck and two bare arms.
CROSSES: Final = "crosses"
LIGHTS: Final = "lights"
LIGHTS_HALF_BARRIERS: Final = "lights_half_barriers"
LIGHTS_FULL_BARRIERS: Final = "lights_full_barriers"
GATES_PEDESTRIAN: Final = "gates_pedestrian"
PROTECTION_ROLES: Final[Mapping[str, tuple[str, ...]]] = {
    CROSSES: ("cross",),
    LIGHTS: ("cross", "light"),
    LIGHTS_HALF_BARRIERS: ("cross", "light", "barrier_machine", "barrier_arm"),
    LIGHTS_FULL_BARRIERS: ("cross", "light", "barrier_machine", "barrier_arm"),
    GATES_PEDESTRIAN: ("gate",),
}
"""The roles each protection must name in `places`."""
PROTECTIONS: Final = tuple(PROTECTION_ROLES)
DECK_TYPES: Final = ("rubber", "concrete", "timber", "asphalt")
"""The deck types: type `t` places the role `deck_t`."""

# --- the keys of every refusal (ADR 0019) -------------------------------------------------------------------

DEFINITION = "rule.definition"
TOO_LARGE = "rule.too_large"
WRONG_KIND = "rule.wrong_kind"
UNKNOWN_KIND = "rule.unknown_kind"
UNIT = "rule.unit"
PARAMETER = "rule.parameter"
ROLE = "rule.role"
UNKNOWN_LIMIT = "rule.unknown_limit"
LIMIT_MISSING = "rule.limit_missing"
LIMITS_INCONSISTENT = "rule.limits_inconsistent"
NOT_AVAILABLE = "rule.not_available"
RANGE_TOO_SHORT = "rule.range_too_short"
SPAN_BELOW_MIN = "rule.span_below_min"
STATION_RANGE = "rule.station_range"
INPUTS = "rule.inputs"
MODE = "rule.mode"
NO_INTERSECTION = "rule.no_intersection"
SIGNAL_BEFORE_START = "rule.signal_before_start"
MAST_MOVED = "rule.mast_moved"
MAST_BLOCKED = "rule.mast_blocked"
SIGNAL_TYPE = "rule.signal_type"
TRACK_MISSING = "rule.track_missing"
UNKNOWN_RULE = "rule.unknown_rule"
PLATFORM_MISSING = "rule.platform_missing"
PLATFORM_TOO_NARROW = "rule.platform_too_narrow"
FURNITURE_BLOCKED = "rule.furniture_blocked"
TEXTS = "rule.texts"
SIGN_OUTSIDE = "rule.sign_outside"
SIGN_TEXT = "rule.sign_text"
SIGN_NO_NAME = "rule.sign_no_name"
SIGN_NO_SPEED = "rule.sign_no_speed"
SIGN_PARAMETER = "rule.sign_parameter"
OTHER_SIDE = "rule.other_side"
BEHIND_PLATFORM = "rule.behind_platform"
PLATFORM_END = "rule.platform_end"


class RuleError(PlacementError):
    """A layout rule, its inputs or its run is refused: a stable key, its raw arguments and the English."""


SPEED: Final = LENGTH.over(TIME)


@dataclass(frozen=True)
class SignText:
    """How a signs rule writes one text (T-287): the text parameter of the placed definition it goes to, what
    a speed is divided by first (10 writes 80 km/h as `8`), and whether a gradient carries its sign."""

    parameter: str
    divide: float = 1.0
    signed: bool = True


SIGN_TEXTS: Final[Mapping[str, SignText]] = {
    "speed": SignText("text"),
    "warning": SignText("text"),
    "gradient": SignText("text"),
    "gradient_length": SignText("length_text"),
    "station_name": SignText("text"),
}
"""The texts a signs rule writes, each with what a rule that does not name it takes."""
_DIVIDED: Final = frozenset({"speed", "warning"})
_SIGNED: Final = frozenset({"gradient"})


@dataclass(frozen=True)
class KindSpec:
    """What a kind needs: the roles it places, its parameters by dimension, and the limits it reads.

    T-261: `optional_roles` may be named in `places` or left out; `optional_parameters` may be declared in
    the file, and a generator may set them either way. `covers` maps a limit to the parameter that takes its
    place: a run whose parameters give that parameter a value does not read the limit, so a platform's height
    and edge offset come from its own parameters and default to the active rule pack."""

    roles: tuple[str, ...]
    parameters: Mapping[str, Dimension]
    limits: tuple[str, ...]
    modes: tuple[str, ...]
    optional_roles: tuple[str, ...] = ()
    optional_parameters: Mapping[str, Dimension] = field(default_factory=dict)
    covers: Mapping[str, str] = field(default_factory=dict)

    @property
    def all_parameters(self) -> dict[str, Dimension]:
        return {**self.parameters, **self.optional_parameters}


CROSSING_LENGTHS: Final = (
    "road_width_after",
    "post_clearance",
    "mirror_over",
    "light_setback",
    "arm_height",
    "stop_line_gap",
    "ramp_length",
    "sign_clearance",
    "warning_distance",
    "board_far_distance",
    "board_middle_distance",
    "board_near_distance",
    "no_overtaking_length",
    "cabinet_offset",
    "cabinet_along",
    "whistle_distance",
    "whistle_offset",
    "eye_distance",
    "eye_height",
    "target_height",
)
CROSSING_TIMES: Final = ("warning_time", "arm_delay", "arm_time", "open_delay", "clear_time")
"""The optional parameters of a whole level crossing (T-280), `level_crossing.DEFAULTS`' names."""

KIND_SPECS: Final[Mapping[str, KindSpec]] = {
    CATENARY: KindSpec(
        roles=("mast", "wire"),
        parameters={"mast_offset": LENGTH, "contact_height": LENGTH},
        limits=SPAN_LIMITS,
        modes=RAIL_MODES,
        optional_roles=("portal", "messenger"),
        optional_parameters={"system_height": LENGTH, "ground_drop": LENGTH},
    ),
    PLATFORM: KindSpec(
        roles=("section",),
        parameters={"width": LENGTH},
        limits=(EDGE_OFFSET, HEIGHT_ABOVE_RAIL),
        modes=RAIL_MODES,
        optional_parameters={"edge_offset": LENGTH, "height_above_rail": LENGTH},
        covers={EDGE_OFFSET: "edge_offset", HEIGHT_ABOVE_RAIL: "height_above_rail"},
    ),
    TROLLEYBUS: KindSpec(
        roles=("pole", "wire"),
        parameters={"wire_spacing_m": LENGTH, "pole_offset": LENGTH, "contact_height": LENGTH},
        limits=SPAN_LIMITS,
        modes=ROAD_MODES,
    ),
    SIGNALS: KindSpec(
        roles=("signal",),
        parameters={"offset": LENGTH},
        limits=(APPROACH_DISTANCE,),
        modes=RAIL_MODES,
    ),
    CROSSING: KindSpec(
        roles=("deck", "barrier"),
        parameters={"road_width": LENGTH, "barrier_offset": LENGTH},
        limits=(BARRIER_DISTANCE,),
        modes=RAIL_MODES,
        optional_roles=(
            *(f"deck_{deck_type}" for deck_type in DECK_TYPES),
            "infill",
            "ramp",
            "cross",
            "cross_multi",
            "light",
            "barrier_machine",
            "barrier_arm",
            "gate",
            "warning_sign",
            "warning_sign_gated",
            "board_far",
            "board_middle",
            "board_near",
            "stop_line",
            "no_overtaking",
            "cabinet",
            "whistle",
        ),
        optional_parameters={
            **{name: LENGTH for name in CROSSING_LENGTHS},
            **{name: TIME for name in CROSSING_TIMES},
            "closed": DIMENSIONLESS,
        },
    ),
    POSTS: KindSpec(
        roles=("kilometre",),
        parameters={"offset": LENGTH},
        limits=(),
        modes=MODES,
        optional_roles=("hectometre",),
        optional_parameters={"kilometre_every": LENGTH, "hectometre_every": LENGTH},
    ),
    PLATFORM_FURNITURE: KindSpec(
        roles=(),
        parameters={"edge_clearance": LENGTH, "end_margin": LENGTH},
        limits=(),
        modes=RAIL_MODES,
        optional_roles=FURNITURE_ROLES,
        optional_parameters={
            f"{role}_{what}": LENGTH for role in FURNITURE_ROLES for what in ("every", "offset")
        },
    ),
    SIGNS: KindSpec(
        roles=(),
        parameters={"offset": LENGTH, "warning_distance": LENGTH},
        limits=(CANT_DEFICIENCY,),
        modes=RAIL_MODES,
        optional_roles=("speed", "warning", "gradient", "station_name"),
        optional_parameters={
            "speed_step": SPEED,
            "warning_drop": SPEED,
            "shortest_section": LENGTH,
            "name_inset": LENGTH,
            "gradient_from": DIMENSIONLESS,
        },
    ),
}

_WANTED: Final[Mapping[Dimension, str]] = {
    LENGTH: "a length",
    TIME: "a time",
    SPEED: "a speed",
    DIMENSIONLESS: "a plain number",
}
DIMENSION_NAMES: Final[Mapping[Dimension, str]] = {
    LENGTH: "length",
    TIME: "time",
    SPEED: "speed",
    DIMENSIONLESS: "number",
}
"""A rule parameter's dimension as `rule.list` names it."""

_REF: Final = {
    "type": "string",
    "anyOf": [{"pattern": NAME_PATTERN}, {"pattern": SHA256_PATTERN}],
}

LAYOUT_SCHEMA_1: Final[Mapping[str, Any]] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "coypu/layout/1: a layout rule",
    "type": "object",
    "required": [
        "schema",
        "name",
        "kind",
        "mode",
        "parameters",
        "places",
        "limits",
        "licence",
        "attribution",
    ],
    "additionalProperties": False,
    "properties": {
        "schema": {"const": "coypu/layout/1"},
        "name": {"type": "string", "pattern": NAME_PATTERN},
        "description": {"type": "string", "maxLength": 400},
        "kind": {"type": "string", "minLength": 1, "maxLength": 64},
        "mode": {"enum": list(MODES)},
        "signal_type": {"enum": list(SIGNAL_TYPES)},
        "protection": {"enum": list(PROTECTIONS)},
        "deck_type": {"enum": list(DECK_TYPES)},
        "texts": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                name: {
                    "type": "object",
                    "required": ["parameter"],
                    "additionalProperties": False,
                    "properties": {
                        "parameter": {"type": "string", "pattern": NAME_PATTERN},
                        **({"divide": {"type": "number", "exclusiveMinimum": 0}} if name in _DIVIDED else {}),
                        **({"signed": {"type": "boolean"}} if name in _SIGNED else {}),
                    },
                }
                for name in SIGN_TEXTS
            },
        },
        "parameters": {
            "type": "object",
            "maxProperties": MAX_PARAMETERS,
            "propertyNames": {"pattern": NAME_PATTERN},
            "additionalProperties": {"type": "string", "minLength": 1, "maxLength": 400},
        },
        "places": {
            "type": "object",
            "minProperties": 1,
            "maxProperties": 32,
            "propertyNames": {"pattern": NAME_PATTERN},
            "additionalProperties": _REF,
        },
        "limits": {
            "type": "array",
            "maxItems": MAX_LIMITS,
            "uniqueItems": True,
            "items": {"type": "string", "minLength": 1, "maxLength": 64},
        },
        "licence": {"type": "string", "minLength": 1, "maxLength": 80},
        "attribution": {"type": "string", "minLength": 1, "maxLength": 400},
        "sources": SOURCES_SCHEMA,
    },
}
"""The JSON Schema of `coypu/layout/1`. The loader checks the rest: the kind, each parameter's unit, the roles
and the limit names."""


def _registry() -> Schema:
    schema = Schema()
    schema.register(SCHEMA_KIND, MAJOR, LAYOUT_SCHEMA_1)
    return schema


_REGISTRY: Final = LazySchema(_registry)


@dataclass(frozen=True)
class RuleParameter:
    """A parameter of a rule: its declared text and its value in SI."""

    name: str
    text: str
    default: float
    dimension: Dimension


@dataclass(frozen=True)
class Layout:
    """A loaded and checked `coypu/layout/1`."""

    name: str
    kind: str
    mode: str
    parameters: tuple[RuleParameter, ...]
    places: Mapping[str, str]
    limits: tuple[str, ...]
    licence: str
    attribution: str
    sha256: str
    description: str = ""
    source: str = ""
    signal_type: str = ""
    optional: tuple[str, ...] = ()
    """The optional parameters of its kind that the file does not declare: a generator may still set them."""
    protection: str = ""
    deck_type: str = ""
    """A crossing rule's protection and deck type (T-280), both empty in a rule of T-197's form."""
    sources: Mapping[str, Source] = field(default_factory=dict)
    """Where its values come from (T-266, ADR 0030), by field path (`parameters/mast_offset`)."""
    texts: Mapping[str, SignText] = field(default_factory=dict)
    """How a signs rule writes each of its texts (T-287), by its name in `SIGN_TEXTS`; empty otherwise."""

    @property
    def available(self) -> bool:
        return self.kind in AVAILABLE

    def values(self, overrides: Mapping[str, float] | None = None) -> dict[str, float]:
        """Every parameter's value in SI: an override replaces its default, and sets an optional parameter the
        file does not declare. An unknown name, or a value that is not a finite number, is refused with
        `rule.parameter`."""
        values = {item.name: item.default for item in self.parameters}
        for name, value in (overrides or {}).items():
            if name not in values and name not in self.optional:
                raise RuleError(
                    PARAMETER, f"the rule '{self.name}' has no parameter '{name}'", parameter=name
                )
            if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
                raise RuleError(PARAMETER, f"the parameter '{name}' must be a finite number", parameter=name)
            values[name] = float(value)
        return values


def text_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _at(definition: Definition, path: Sequence[str | int], key: str, message: str, **args: Any) -> RuleError:
    line, column = locate(definition.document, path, at_key=bool(args.pop("at_key", False)))
    where = "/".join(str(segment) for segment in path)
    return RuleError(
        key, f"{definition.source}:{line}:{column}: {where}: {message}", line=line, column=column, **args
    )


def _load(text: str, source: str) -> Definition:
    if not isinstance(text, str):
        raise TypeError("a layout rule is text")
    try:
        size = len(text.encode("utf-8"))
    except UnicodeEncodeError:
        raise RuleError(
            DEFINITION, f"{source}:1:1: the text is not valid Unicode", line=1, column=1
        ) from None
    if size > MAX_BYTES:
        raise RuleError(
            TOO_LARGE,
            f"{source}: the file is {size} bytes, over the cap of {MAX_BYTES} bytes",
            bytes=size,
            limit=MAX_BYTES,
        )
    try:
        return load(text, source=source)
    except DefinitionError as error:
        raise RuleError(DEFINITION, str(error), line=error.line, column=error.column) from None


def layout_of(definition: Definition, text: str, known_limits: frozenset[str]) -> Layout:
    """Check a loaded definition against `coypu/layout/1` and its kind."""
    if definition.schema.kind != SCHEMA_KIND:
        raise _at(definition, ("schema",), WRONG_KIND, f"a layout rule declares coypu/{SCHEMA_KIND}/{MAJOR}")
    try:
        data = _REGISTRY.validate(definition)
    except DefinitionError as error:
        raise RuleError(DEFINITION, str(error), line=error.line, column=error.column) from None
    sources = sources_of(definition, data, RuleError)
    kind = data["kind"]
    if kind not in KIND_SPECS:
        raise _at(
            definition,
            ("kind",),
            UNKNOWN_KIND,
            f"'{kind}' is not a rule kind: one of {list(KINDS)}",
            kind=kind,
        )
    spec = KIND_SPECS[kind]
    if data["mode"] not in spec.modes:
        raise _at(
            definition,
            ("mode",),
            MODE,
            f"a {kind} rule serves {list(spec.modes)}, not '{data['mode']}'",
            mode=data["mode"],
        )
    signal_type = str(data.get("signal_type", ""))
    if signal_type and kind != SIGNALS:
        raise _at(
            definition,
            ("signal_type",),
            SIGNAL_TYPE,
            f"only a signals rule names a signal type, not a {kind} rule",
            at_key=True,
        )
    protection, deck_type = str(data.get("protection", "")), str(data.get("deck_type", ""))
    for name, given in (("protection", protection), ("deck_type", deck_type)):
        if given and (kind != CROSSING or not protection):
            raise _at(
                definition,
                (name,),
                PARAMETER,
                f"only a crossing rule with a protection names a {name.replace('_', ' ')}",
                parameter=name,
                at_key=True,
            )
    if protection:
        deck_type = deck_type or DECK_TYPES[0]
    needed_roles, needed_parameters = needs(kind, protection, deck_type)
    if "texts" in data and kind != SIGNS:
        raise _at(
            definition,
            ("texts",),
            TEXTS,
            f"only a signs rule names its texts, not a {kind} rule",
            at_key=True,
        )
    allowed = spec.all_parameters
    parameters: list[RuleParameter] = []
    raw = data["parameters"]
    for name, value in raw.items():
        path = ("parameters", name)
        if name not in allowed:
            raise _at(
                definition,
                path,
                PARAMETER,
                f"a {kind} rule has no parameter '{name}': its parameters are {sorted(allowed)}",
                parameter=name,
                at_key=True,
            )
        try:
            quantity = compile_expr(str(value)).evaluate({})
        except (ExpressionError, UnitError) as error:
            raise _at(definition, path, UNIT, f"{name}: {error}", parameter=name) from None
        wanted = allowed[name]
        if quantity.dimension != wanted:
            raise _at(
                definition,
                path,
                UNIT,
                f"{name} must be {_WANTED[wanted]}, but '{value}' has the dimension {quantity.dimension}",
                parameter=name,
            )
        if quantity.value < 0.0:
            raise _at(definition, path, PARAMETER, f"{name} must not be negative", parameter=name)
        parameters.append(RuleParameter(name, str(value), float(quantity.value), quantity.dimension))
    missing = sorted(set(needed_parameters) - set(raw))
    if missing:
        raise _at(
            definition,
            ("parameters",),
            PARAMETER,
            f"a {kind} rule needs the parameter '{missing[0]}'",
            parameter=missing[0],
        )
    places = dict(data["places"])
    for role in places:
        if role not in spec.roles and role not in spec.optional_roles:
            raise _at(
                definition,
                ("places", role),
                ROLE,
                f"a {kind} rule places {list(spec.roles + spec.optional_roles)}, not '{role}'",
                role=role,
                at_key=True,
            )
    absent = [role for role in needed_roles if role not in places]
    if absent:
        raise _at(
            definition,
            ("places",),
            ROLE,
            f"a {kind} rule must name what its '{absent[0]}' places",
            role=absent[0],
        )
    limits = tuple(data["limits"])
    for index, name in enumerate(limits):
        if name not in known_limits:
            raise _at(
                definition,
                ("limits", index),
                UNKNOWN_LIMIT,
                f"'{name}' is not a limit a rule pack holds",
                limit=name,
            )
    unread = [name for name in reads(kind, signal_type) if name not in limits]
    if unread:
        raise _at(
            definition,
            ("limits",),
            UNKNOWN_LIMIT,
            f"a {kind} rule reads '{unread[0]}': list it",
            limit=unread[0],
        )
    return Layout(
        name=data["name"],
        kind=kind,
        mode=data["mode"],
        parameters=tuple(parameters),
        places=places,
        limits=limits,
        licence=data["licence"],
        attribution=data["attribution"],
        sha256=text_hash(text),
        description=data.get("description", ""),
        source=definition.source,
        signal_type=signal_type,
        optional=tuple(sorted(set(spec.all_parameters) - set(raw))),
        protection=protection,
        deck_type=deck_type,
        sources=sources,
        texts={} if kind != SIGNS else {**SIGN_TEXTS, **_texts_of(data.get("texts", {}))},
    )


def needs(kind: str, protection: str = "", deck_type: str = "") -> tuple[tuple[str, ...], tuple[str, ...]]:
    """The roles and the parameters a rule of `kind` must name: its kind's, and for a crossing rule with a
    protection (T-280) that protection's, its deck type's and the road's width."""
    if kind == CROSSING and protection:
        return (f"deck_{deck_type}", *PROTECTION_ROLES[protection]), ("road_width",)
    return KIND_SPECS[kind].roles, tuple(KIND_SPECS[kind].parameters)


def _texts_of(raw: Mapping[str, Mapping[str, Any]]) -> dict[str, SignText]:
    return {
        name: SignText(str(item["parameter"]), float(item.get("divide", 1.0)), bool(item.get("signed", True)))
        for name, item in raw.items()
    }


def reads(kind: str, signal_type: str = "") -> tuple[str, ...]:
    """The limits a rule of `kind` must list: its kind's, and for a signals rule that names a type, that
    type's approach limit in place of the untyped one (T-261)."""
    found = KIND_SPECS[kind].limits
    if kind == SIGNALS and signal_type:
        return (TYPED_APPROACH.format(type=signal_type),)
    return found


def approach_limit(rule: Layout) -> str:
    """The approach limit a signals rule reads: its type's when it names one, else the untyped one."""
    return TYPED_APPROACH.format(type=rule.signal_type) if rule.signal_type else APPROACH_DISTANCE


def load_layout(text: str, *, source: str, known_limits: frozenset[str] | None = None) -> Layout:
    """Read a layout rule from `text`. Every refusal is a `RuleError` with its key: the language's caps and
    banned constructs (`rule.too_large`, `rule.definition`), the schema (`rule.definition`, at the line of an
    unknown key), an unknown kind, a parameter of the wrong unit, a role or a limit its kind does not know."""
    if known_limits is None:
        known_limits = frozenset(LIMITS)
    return layout_of(_load(text, source), text, known_limits)


def is_layout(text: str, source: str = "definition") -> bool:
    """Whether `text` declares `coypu/layout/1` (it is loaded to tell; a refusal says no)."""
    try:
        return _load(text, source).schema.kind == SCHEMA_KIND
    except RuleError:
        return False
