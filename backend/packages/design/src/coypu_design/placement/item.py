"""Catalogue items: the definition kind `coypu/item/1` and its loader (ADR 0022 §2, ADR 0016).

An item holds its name, kind and modes, its parameters, its geometry, its attach points, how it is anchored,
its licence and attribution, its IFC class and its quantity rules. Parameters are values with units, which may
be expressions of the parameters declared before them, such as `height + 0.5 m`.

Geometry is a list of primitives, each with a local transform and a material:

- `box {size: [x, y, z]}`: centred on x and y, from z = 0 up;
- `cylinder {radius, height, segments}`: about the z axis, from z = 0 up, a prism of `segments` sides;
- `extrusion {profile: [(u, v)], length}`: a closed profile in the (y, z) plane, along x from 0;
- `sweep {profile, path: [(x, y, z)]}`: the profile carried along a polyline, mitred at its corners;
- `model {sha256, transform}`: an imported model (T-192); it has no primitive geometry here;
- `frustum {radius_bottom, radius_top, height, segments}`: about z from z = 0 up, a cone when one is 0;
- `sphere {radius, segments, rings, from, to}`: about its centre, between two polar angles from +z, cut flat;
- `tube {radius, inner_radius, height, segments}`: a ring about z, from z = 0 up;
- `plate {outline, thickness, corner}`: a board in the (y, z) plane, its face at x = 0 towards -x;
- `text {value, height, depth, align, max_width}`: raised letters in the (y, z) plane, from x = 0 towards -x.

Two optional members, `library` and `limits` (T-286), are read by `item_library`.

A parameter may also be a text (`{text: "Praha", max_length: 40}`), which a `text` primitive or the item's
`aspects` read.

`aspects` (T-281) says what a signal shows: `parameter` is the text parameter that names the aspect, and
`states` gives each aspect the material of some primitives, by the `part` name those carry. A part an aspect
does not name keeps its own material, which for a lamp is a dark one.

Every geometric value is a number or an expression. A number is metres for a length, degrees for a rotation
and a count for `segments`; an expression must have the dimension of its field (a length, or a plain number:
an angle is written with its unit, `90 deg`). Each is checked when the item loads, and the item is resolved
with its default parameters, so a primitive with a non-positive size or with more than 256 (or fewer than 3)
segments is refused then, and again for the parameters of each placement.

The loader takes text and opens no file. Every refusal is a `PlacementError` with a key.
"""

from __future__ import annotations

import hashlib
import math
import re
import threading
from collections import OrderedDict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any, Final

import numpy as np

from coypu_design.placement import errors, prepared
from coypu_design.placement.errors import PlacementError
from coypu_design.placement.glyphs import ALIGNS, missing
from coypu_design.placement.item_library import (
    LIBRARY_SCHEMA,
    LIMITS_SCHEMA,
    NO_LIBRARY,
    LibraryMember,
    bound,
    library_of,
)
from coypu_design.placement.outline import OUTLINES, OutlineError, outline_points
from coypu_design.placement.pose import FOLLOWS, Transform, as_tuple, matrix_of
from coypu_design.placement.title import TITLE_SCHEMA, Title, title_of
from coypu_design.sources import (
    SOURCES_KEY,
    SOURCES_SCHEMA,
    UNKNOWN_KEY,
    Source,
    field_path_known,
    key_position,
    read_sources,
    unknown_key,
    unknown_message,
)
from coypu_kernel.modes import Mode
from coypu_params import DefinitionError, ExpressionError, UnitError, compile_expr, load
from coypu_params.expr import Expr
from coypu_params.loader import MAX_BYTES, Definition, locate
from coypu_params.schema import LazySchema, Schema
from coypu_params.units import DIMENSIONLESS, LENGTH, Dimension, Quantity

KIND: Final = "item"
MAJOR: Final = 1
ITEM_KINDS: Final = ("equipment", "furniture", "structure_part", "vegetation", "vehicle")
MODES: Final = tuple(mode.value for mode in Mode)
LRS: Final = "lrs"
WORLD: Final = "world"
ANCHORINGS: Final = (LRS, WORLD)
HEIGHT_REFS: Final = ("top_of_rail", "formation", "ground", "absolute")
PRIMITIVE_KINDS: Final = (
    "box",
    "cylinder",
    "extrusion",
    "sweep",
    "model",
    "frustum",
    "sphere",
    "tube",
    "plate",
    "text",
)
MIN_SEGMENTS: Final = 3
MAX_SEGMENTS: Final = 256
DEFAULT_SEGMENTS: Final = 16
DEFAULT_RINGS: Final = 8
DEFAULT_CIRCLE_SEGMENTS: Final = 32
MAX_RINGS: Final = 128
MAX_OUTLINE_POINTS: Final = 64
MAX_TEXT_LENGTH: Final = 200
DEFAULT_TEXT_LENGTH: Final = 80
MAX_PRIMITIVES: Final = 256
MAX_POINTS: Final = 256
MAX_PARAMETERS: Final = 64
MAX_ATTACH_POINTS: Final = 64
MAX_ASPECTS: Final = 64
MAX_KEYWORDS: Final = 24
AREA_EPS: Final = 1e-12
ANGLE_EPS: Final = 1e-9
LIMIT_EPS: Final = 1e-9
NAME_PATTERN: Final = "^[a-z_][a-z0-9_]{0,63}$"
SHA256_PATTERN: Final = "^[0-9a-f]{64}$"
DRAWING_LAYER_PATTERN: Final = "^[a-z0-9_.-]{1,64}$"

ParamValue = float | str
"""A parameter's value: a number in SI, or the text of a text parameter."""
Scope = Mapping[str, Quantity | str]
"""Parameters by name: a quantity, or the text of a text parameter."""

LENGTH_ROLE: Final = "length"
ANGLE_ROLE: Final = "angle"
COUNT_ROLE: Final = "count"

_NAME: Final = re.compile(NAME_PATTERN)

VALUE_SCHEMA: Final[Mapping[str, Any]] = {
    "anyOf": [{"type": "number"}, {"type": "string", "minLength": 1, "maxLength": 400}]
}
VECTOR_SCHEMA: Final[Mapping[str, Any]] = {
    "type": "array",
    "minItems": 3,
    "maxItems": 3,
    "items": VALUE_SCHEMA,
}
FRAME_SCHEMA: Final[Mapping[str, Any]] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {"translation": VECTOR_SCHEMA, "rotation": VECTOR_SCHEMA},
}
TEXT_PARAMETER_SCHEMA: Final[Mapping[str, Any]] = {
    "type": "object",
    "required": ["text"],
    "additionalProperties": False,
    "properties": {
        "text": {"type": "string", "maxLength": MAX_TEXT_LENGTH},
        "max_length": {"type": "integer", "minimum": 1, "maximum": MAX_TEXT_LENGTH},
    },
}
PARAMETERS_SCHEMA: Final[Mapping[str, Any]] = {
    "type": "object",
    "maxProperties": MAX_PARAMETERS,
    "propertyNames": {"pattern": NAME_PATTERN},
    "additionalProperties": {"anyOf": [*VALUE_SCHEMA["anyOf"], TEXT_PARAMETER_SCHEMA]},
}
_PROFILE: Final = {
    "type": "array",
    "minItems": 3,
    "maxItems": MAX_POINTS,
    "items": {"type": "array", "minItems": 2, "maxItems": 2, "items": VALUE_SCHEMA},
}


def _fields(required: Sequence[str], optional: Sequence[str] = ()) -> dict[str, Any]:
    return {
        "type": "object",
        "required": list(required),
        "additionalProperties": False,
        "properties": {name: VALUE_SCHEMA for name in (*required, *optional)},
    }


_PLATE: Final = {
    "type": "object",
    "required": ["outline", "thickness"],
    "additionalProperties": False,
    "properties": {
        "outline": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "rectangle": _fields(("width", "height")),
                "circle": _fields(("radius",), ("segments",)),
                "triangle": _fields(("width", "height")),
                "diamond": _fields(("width", "height")),
                "polygon": {**_PROFILE, "maxItems": MAX_OUTLINE_POINTS},
            },
            "oneOf": [{"required": [kind]} for kind in OUTLINES],
        },
        "thickness": VALUE_SCHEMA,
        "corner": VALUE_SCHEMA,
    },
}
_TEXT: Final = {
    "type": "object",
    "required": ["value", "height", "depth"],
    "additionalProperties": False,
    "properties": {
        "value": {"type": "string", "minLength": 1, "maxLength": MAX_TEXT_LENGTH},
        "height": VALUE_SCHEMA,
        "depth": VALUE_SCHEMA,
        "align": {"enum": list(ALIGNS)},
        "max_width": VALUE_SCHEMA,
    },
}
_MATERIAL: Final = {"type": "string", "minLength": 1, "maxLength": 64}
_PRIMITIVE: Final = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "box": {
            "type": "object",
            "required": ["size"],
            "additionalProperties": False,
            "properties": {"size": VECTOR_SCHEMA},
        },
        "cylinder": {
            "type": "object",
            "required": ["radius", "height"],
            "additionalProperties": False,
            "properties": {"radius": VALUE_SCHEMA, "height": VALUE_SCHEMA, "segments": VALUE_SCHEMA},
        },
        "extrusion": {
            "type": "object",
            "required": ["profile", "length"],
            "additionalProperties": False,
            "properties": {"profile": _PROFILE, "length": VALUE_SCHEMA},
        },
        "sweep": {
            "type": "object",
            "required": ["profile", "path"],
            "additionalProperties": False,
            "properties": {
                "profile": _PROFILE,
                "path": {"type": "array", "minItems": 2, "maxItems": MAX_POINTS, "items": VECTOR_SCHEMA},
            },
        },
        "model": {
            "type": "object",
            "required": ["sha256"],
            "additionalProperties": False,
            "properties": {
                "sha256": {"type": "string", "pattern": SHA256_PATTERN},
                "transform": FRAME_SCHEMA,
            },
        },
        "frustum": _fields(("radius_bottom", "radius_top", "height"), ("segments",)),
        "sphere": _fields(("radius",), ("segments", "rings", "from", "to")),
        "tube": _fields(("radius", "inner_radius", "height"), ("segments",)),
        "plate": _PLATE,
        "text": _TEXT,
        "translation": VECTOR_SCHEMA,
        "rotation": VECTOR_SCHEMA,
        "material": _MATERIAL,
        "part": {"type": "string", "pattern": NAME_PATTERN},
    },
    "oneOf": [{"required": [kind]} for kind in PRIMITIVE_KINDS],
}
_ASPECTS: Final = {
    "type": "object",
    "required": ["parameter", "states"],
    "additionalProperties": False,
    "properties": {
        "parameter": {"type": "string", "pattern": NAME_PATTERN},
        "states": {
            "type": "object",
            "minProperties": 1,
            "maxProperties": MAX_ASPECTS,
            "propertyNames": {"pattern": NAME_PATTERN},
            "additionalProperties": {
                "type": "object",
                "maxProperties": MAX_PRIMITIVES,
                "propertyNames": {"pattern": NAME_PATTERN},
                "additionalProperties": _MATERIAL,
            },
        },
    },
}
ITEM_SCHEMA_1: Final[Mapping[str, Any]] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "coypu/item/1: a catalogue item",
    "type": "object",
    "required": [
        "schema",
        "name",
        "kind",
        "modes",
        "geometry",
        "anchoring",
        "height_ref",
        "follows",
        "licence",
        "attribution",
    ],
    "additionalProperties": False,
    "properties": {
        "schema": {"const": "coypu/item/1"},
        "name": {"type": "string", "pattern": NAME_PATTERN},
        "description": {"type": "string", "maxLength": 400},
        "kind": {"enum": list(ITEM_KINDS)},
        "modes": {"type": "array", "minItems": 1, "uniqueItems": True, "items": {"enum": list(MODES)}},
        "parameters": PARAMETERS_SCHEMA,
        "geometry": {"type": "array", "maxItems": MAX_PRIMITIVES, "items": _PRIMITIVE},
        "attach_points": {
            "type": "object",
            "maxProperties": MAX_ATTACH_POINTS,
            "propertyNames": {"pattern": NAME_PATTERN},
            "additionalProperties": FRAME_SCHEMA,
        },
        "anchoring": {"enum": list(ANCHORINGS)},
        "height_ref": {"enum": list(HEIGHT_REFS)},
        "follows": {"enum": list(FOLLOWS)},
        "on_track": {"type": "boolean"},
        "licence": {"type": "string", "minLength": 1, "maxLength": 80},
        "attribution": {"type": "string", "minLength": 1, "maxLength": 400},
        "ifc": {
            "type": "object",
            "required": ["class"],
            "additionalProperties": False,
            "properties": {
                "class": {"type": "string", "pattern": "^Ifc[A-Za-z0-9]{1,60}$"},
                "predefined_type": {"type": "string", "pattern": "^[A-Z][A-Z0-9_]{0,63}$"},
            },
        },
        "quantities": {
            "type": "object",
            "maxProperties": MAX_PARAMETERS,
            "propertyNames": {"pattern": NAME_PATTERN},
            "additionalProperties": {"type": "string", "minLength": 1, "maxLength": 400},
        },
        "drawing": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "plan_symbol": {"type": "string", "pattern": NAME_PATTERN},
                "layer": {"type": "string", "pattern": DRAWING_LAYER_PATTERN},
                "label": {"type": "string", "minLength": 1, "maxLength": 200},
            },
        },
        "aspects": _ASPECTS,
        "keywords": {
            "type": "array",
            "maxItems": MAX_KEYWORDS,
            "uniqueItems": True,
            "items": {"type": "string", "minLength": 1, "maxLength": 60},
        },
        "library": LIBRARY_SCHEMA,
        "title": TITLE_SCHEMA,
        "limits": LIMITS_SCHEMA,
        "sources": SOURCES_SCHEMA,
    },
}


def _registry() -> Schema:
    schema = Schema()
    schema.register(KIND, MAJOR, ITEM_SCHEMA_1)
    return schema


_REGISTRY: Final = LazySchema(_registry)


def text_hash(text: str) -> str:
    """The SHA-256 of a definition's UTF-8 bytes: its identity in a project (ADR 0014 §4)."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def definition_error(error: DefinitionError) -> PlacementError:
    return PlacementError(errors.DEFINITION, str(error), line=error.line, column=error.column)


def load_definition(text: str, *, source: str) -> Definition:
    """Load a definition's text with the definition language's caps (ADR 0016). A file over 1 MiB is refused
    before it is parsed."""
    if not isinstance(text, str):
        raise TypeError("a definition is text")
    try:
        size = len(text.encode("utf-8"))
    except UnicodeEncodeError:
        raise PlacementError(
            errors.DEFINITION, f"{source}:1:1: the text is not valid Unicode", line=1, column=1
        ) from None
    if size > MAX_BYTES:
        raise PlacementError(
            errors.TOO_LARGE,
            f"{source}: the file is {size} bytes, over the cap of {MAX_BYTES} bytes",
            bytes=size,
            limit=MAX_BYTES,
        )
    try:
        return load(text, source=source)
    except DefinitionError as error:
        raise definition_error(error) from None


def sources_of(
    definition: Definition, data: Mapping[str, Any], error: type[PlacementError] = PlacementError
) -> dict[str, Source]:
    """The `sources:` map of an item, an assembly or a layout rule (T-266, ADR 0030): each key is the path the
    loader names a field by (`parameters/height`); one that names no field is refused with
    `sources.unknown_key` at its line, as an `error`."""
    raw = data.get(SOURCES_KEY)
    name = unknown_key(raw, field_path_known(data))
    if name is not None:
        line, column = key_position(definition.document, name)
        sentence = unknown_message(name).message
        raise error(
            UNKNOWN_KEY,
            f"{definition.source}:{line}:{column}: {sentence}",
            line=line,
            column=column,
            name=name,
        )
    return read_sources(raw)


def at(
    definition: Definition, path: Sequence[str | int], key: str, message: str, /, **args: Any
) -> PlacementError:
    """A refusal at the node `path` of the definition, with its line and column."""
    line, column = locate(definition.document, path)
    where = "/".join(str(segment) for segment in path)
    return PlacementError(
        key, f"{definition.source}:{line}:{column}: {where}: {message}", line=line, column=column, **args
    )


@dataclass(frozen=True)
class Value:
    """A geometric value: a number in its field's unit, or an expression of the parameters."""

    path: str
    role: str
    number: float | None = None
    expr: Expr | None = None

    def get(self, scope: Scope) -> float:
        """The value in SI: metres, radians or a count."""
        if self.expr is None:
            number = float(self.number if self.number is not None else 0.0)
            return math.radians(number) if self.role == ANGLE_ROLE else number
        try:
            return self.expr.evaluate(scope).value  # type: ignore[arg-type]  # a text is never named
        except (ExpressionError, UnitError) as error:
            raise PlacementError(errors.EXPRESSION, f"{self.path}: {error}", path=self.path) from None


def numbers_of(scope: Scope) -> dict[str, Quantity]:
    """The quantities of a scope: what an expression may name."""
    return {name: value for name, value in scope.items() if not isinstance(value, str)}


def _expected(role: str) -> Dimension:
    return LENGTH if role == LENGTH_ROLE else DIMENSIONLESS


def compile_value(
    definition: Definition, raw: Any, path: Sequence[str | int], role: str, dims: Scope
) -> Value:
    text_path = "/".join(str(segment) for segment in path)
    if isinstance(raw, bool):
        raise at(definition, path, errors.EXPRESSION, "a value is a number or an expression")
    if isinstance(raw, int | float):
        return Value(text_path, role, number=float(raw))
    try:
        expression = compile_expr(str(raw))
        dimension = expression.check(numbers_of(dims))
    except ExpressionError as error:
        raise at(definition, path, errors.EXPRESSION, error.message, path=text_path) from None
    if dimension != _expected(role):
        wanted = "a length" if role == LENGTH_ROLE else "a plain number"
        raise at(
            definition,
            path,
            errors.EXPRESSION,
            f"'{raw}' must be {wanted}, but has the dimension {dimension}",
            path=text_path,
        )
    return Value(text_path, role, expr=expression)


@dataclass(frozen=True)
class ParamDef:
    """A declared parameter: its expression (or number), its dimension and its default value in SI. A text
    parameter has its text as `text` and `default`, and the longest text it takes as `max_length`. `limits`
    are the least and the most value a number may take (T-286), or None."""

    name: str
    text: str
    dimension: Dimension
    default: ParamValue
    expr: Expr | None = None
    max_length: int = 0
    limits: tuple[float, float] | None = None

    @property
    def is_text(self) -> bool:
        return self.max_length > 0


def text_parameter(definition: Definition, name: str, raw: Mapping[str, Any]) -> ParamDef:
    limit = int(raw.get("max_length", max(DEFAULT_TEXT_LENGTH, len(raw["text"]))))
    if len(raw["text"]) > limit:
        raise at(
            definition,
            ("parameters", name),
            errors.PARAMETER,
            f"the text is longer than its max_length of {limit}",
            parameter=name,
        )
    return ParamDef(name, raw["text"], DIMENSIONLESS, raw["text"], max_length=limit)


def dimensions_of(parameters: Sequence[ParamDef]) -> dict[str, Quantity | str]:
    """What an expression is checked against: each number's dimension; a text stands as a text."""
    return {item.name: "" if item.is_text else Quantity(1.0, item.dimension) for item in parameters}


def compile_parameters(definition: Definition, raw: Mapping[str, Any]) -> tuple[ParamDef, ...]:
    """The parameters in their declared order. Each may name the parameters before it."""
    out: list[ParamDef] = []
    scope: dict[str, Quantity] = {}
    for name, value in raw.items():
        path = ("parameters", name)
        if isinstance(value, Mapping):
            out.append(text_parameter(definition, name, value))
            continue
        if isinstance(value, bool):
            raise at(definition, path, errors.PARAMETER, "a parameter is a number or an expression")
        if isinstance(value, int | float):
            quantity = Quantity(float(value), DIMENSIONLESS)
            out.append(ParamDef(name, repr(float(value)), DIMENSIONLESS, quantity.value))
            scope[name] = quantity
            continue
        try:
            expression = compile_expr(str(value))
            quantity = expression.evaluate(scope)
        except (ExpressionError, UnitError) as error:
            raise at(definition, path, errors.PARAMETER, str(error), parameter=name) from None
        out.append(ParamDef(name, str(value), quantity.dimension, quantity.value, expression))
        scope[name] = quantity
    return tuple(out)


def limited(
    definition: Definition, parameters: tuple[ParamDef, ...], raw: Mapping[str, Any]
) -> tuple[ParamDef, ...]:
    """The parameters with the ranges `raw` (the `limits` member) gives them (T-286). A range that names no
    number parameter, runs backwards or leaves the default out is refused at its line."""
    known = {item.name: item for item in parameters if not item.is_text}
    for name, pair in raw.items():
        path = ("limits", name)
        if name not in known:
            raise at(
                definition, path, errors.UNKNOWN_PARAMETER, f"no number parameter '{name}'", parameter=name
            )
        item = known[name]
        low, high = (bound(value, item.dimension) for value in pair)
        if low is None or high is None:
            message = f"a limit of '{name}' is a value with the parameter's unit, such as {item.text!r}"
            raise at(definition, path, errors.PARAMETER, message, parameter=name)
        if not low <= float(item.default) <= high:
            message = f"the default {item.default:g} is not from {low:g} to {high:g}"
            raise at(definition, path, errors.PARAMETER, message, parameter=name)
        known[name] = replace(item, limits=(low, high))
    return tuple(known.get(item.name, item) for item in parameters)


def _within(item: ParamDef, value: float, owner: str) -> None:
    if item.limits is None or item.limits[0] - LIMIT_EPS <= value <= item.limits[1] + LIMIT_EPS:
        return
    low, high = item.limits
    raise PlacementError(
        errors.PARAMETER,
        f"the parameter '{item.name}' of '{owner}' must be from {low:g} to {high:g}, not {value:g}",
        parameter=item.name,
        owner=owner,
        value=value,
        minimum=low,
        maximum=high,
    )


def parameter_scope(
    parameters: Sequence[ParamDef], overrides: Mapping[str, ParamValue] | None, owner: str
) -> dict[str, Quantity | str]:
    """The value of every parameter: an override replaces its default, and the parameters after it are
    computed from it. An unknown name, a number that is not finite, a text for a number, a number for a text
    and a text that is too long are refused."""
    given = dict(overrides or {})
    known = {item.name for item in parameters}
    for name in given:
        if name not in known:
            raise PlacementError(
                errors.UNKNOWN_PARAMETER, f"'{owner}' has no parameter '{name}'", parameter=name, owner=owner
            )
    scope: dict[str, Quantity] = {}
    texts: dict[str, str] = {}
    for item in parameters:
        if item.is_text:
            text = given.get(item.name, item.default)
            if not isinstance(text, str) or len(text) > item.max_length:
                raise PlacementError(
                    errors.PARAMETER,
                    f"the parameter '{item.name}' of '{owner}' must be a text of at most {item.max_length} "
                    "characters",
                    parameter=item.name,
                    owner=owner,
                )
            texts[item.name] = text
        elif item.name in given:
            value = given[item.name]
            if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
                raise PlacementError(
                    errors.PARAMETER,
                    f"the parameter '{item.name}' of '{owner}' must be a finite number",
                    parameter=item.name,
                    owner=owner,
                )
            _within(item, float(value), owner)
            scope[item.name] = Quantity(float(value), item.dimension)
        elif item.expr is None:
            scope[item.name] = Quantity(float(item.default), item.dimension)
        else:
            try:
                scope[item.name] = item.expr.evaluate(scope)
            except (ExpressionError, UnitError) as error:
                raise PlacementError(
                    errors.PARAMETER,
                    f"the parameter '{item.name}' of '{owner}' has no value: {error}",
                    parameter=item.name,
                    owner=owner,
                ) from None
    return {**scope, **texts}


def scope_values(scope: Scope) -> tuple[tuple[str, ParamValue], ...]:
    """The parameters' SI values and texts, sorted by name: the key of a mesh."""
    values = ((name, v if isinstance(v, str) else float(v.value)) for name, v in scope.items())
    return tuple(sorted(values, key=lambda pair: pair[0]))


@dataclass(frozen=True)
class Frame:
    """A local frame: a translation and a rotation, both values."""

    translation: tuple[Value, Value, Value]
    rotation: tuple[Value, Value, Value]

    def matrix(self, scope: Scope) -> np.ndarray:
        return matrix_of(
            [value.get(scope) for value in self.translation], [value.get(scope) for value in self.rotation]
        )


def compile_frame(
    definition: Definition, raw: Mapping[str, Any], path: tuple[str | int, ...], dims: Scope
) -> Frame:
    translation = raw.get("translation", [0, 0, 0])
    rotation = raw.get("rotation", [0, 0, 0])
    return Frame(
        tuple(  # type: ignore[arg-type]
            compile_value(definition, value, (*path, "translation", index), LENGTH_ROLE, dims)
            for index, value in enumerate(translation)
        ),
        tuple(  # type: ignore[arg-type]
            compile_value(definition, value, (*path, "rotation", index), ANGLE_ROLE, dims)
            for index, value in enumerate(rotation)
        ),
    )


@dataclass(frozen=True)
class Shape:
    """A primitive as the file declares it: its kind, its values and its frame."""

    kind: str
    path: str
    values: Mapping[str, Any]
    frame: Frame
    material: str
    model_frame: Frame | None = None
    part: str = ""
    """The name the item's aspects know it by; empty when they do not."""


@dataclass(frozen=True)
class Primitive:
    """A primitive with every value computed: lengths in metres, its transform in the item's frame."""

    kind: str
    transform: Transform
    material: str
    size: tuple[float, float, float] = (0.0, 0.0, 0.0)
    radius: float = 0.0
    height: float = 0.0
    segments: int = 0
    profile: tuple[tuple[float, float], ...] = ()
    length: float = 0.0
    path: tuple[tuple[float, float, float], ...] = ()
    sha256: str = ""
    radius_top: float = 0.0
    inner_radius: float = 0.0
    rings: int = 0
    polar: tuple[float, float] = (0.0, math.pi)
    """A sphere's polar angles from +z, in radians."""
    value: str = ""
    align: str = "centre"
    max_width: float | None = None


def polygon_area(points: Sequence[tuple[float, float]]) -> float:
    """The signed area of a closed polygon, positive counter-clockwise (the shoelace formula)."""
    pts = np.asarray(points, dtype=np.float64)
    x, y = pts[:, 0], pts[:, 1]
    return 0.5 * float(np.dot(x, np.roll(y, -1)) - np.dot(np.roll(x, -1), y))


def _segments_cross(a: np.ndarray, b: np.ndarray, c: np.ndarray, d: np.ndarray) -> bool:
    def orient(p: np.ndarray, q: np.ndarray, r: np.ndarray) -> float:
        return float((q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0]))

    o1, o2, o3, o4 = orient(a, b, c), orient(a, b, d), orient(c, d, a), orient(c, d, b)
    return (o1 > 0) != (o2 > 0) and (o3 > 0) != (o4 > 0) and o1 != 0 and o2 != 0 and o3 != 0 and o4 != 0


def is_simple(points: Sequence[tuple[float, float]]) -> bool:
    """Whether a closed polygon has no repeated vertex and no two non-adjacent edges that cross."""
    pts = np.asarray(points, dtype=np.float64)
    count = len(pts)
    if len({(float(x), float(y)) for x, y in pts}) != count:
        return False
    for i in range(count):
        a, b = pts[i], pts[(i + 1) % count]
        for j in range(i + 2, count):
            if i == 0 and j == count - 1:
                continue
            if _segments_cross(a, b, pts[j], pts[(j + 1) % count]):
                return False
    return True


def check_profile(profile: Sequence[tuple[float, float]], where: str) -> None:
    if len(profile) < 3 or not is_simple(profile) or abs(polygon_area(profile)) <= AREA_EPS:
        raise PlacementError(
            errors.PROFILE, f"{where}: the profile must be a simple closed polygon with an area", path=where
        )


def check_path(path: Sequence[tuple[float, float, float]], where: str) -> None:
    pts = np.asarray(path, dtype=np.float64)
    steps = np.diff(pts, axis=0)
    lengths = np.linalg.norm(steps, axis=1)
    if len(pts) < 2 or bool(np.any(lengths <= AREA_EPS)):
        raise PlacementError(errors.PATH, f"{where}: every step of the path must have a length", path=where)
    units = steps / lengths[:, None]
    if len(units) > 1 and bool(np.any(np.einsum("ij,ij->i", units[:-1], units[1:]) <= -0.999)):
        raise PlacementError(errors.PATH, f"{where}: the path turns back on itself", path=where)


def _positive(value: float, name: str, where: str) -> float:
    if not (math.isfinite(value) and value > 0.0):
        raise PlacementError(
            errors.PRIMITIVE_SIZE,
            f"{where}: {name} must be positive, got {value!r}",
            path=where,
            field=name,
            value=value,
        )
    return value


def _segments(
    value: float,
    where: str,
    name: str = "segments",
    least: int = MIN_SEGMENTS,
    limit: int = MAX_SEGMENTS,
) -> int:
    if not math.isfinite(value) or value != round(value) or not least <= value <= limit:
        raise PlacementError(
            errors.PRIMITIVE_SEGMENTS,
            f"{where}: {name} must be a whole number from {least} to {limit}, got {value!r}",
            path=where,
            value=value,
            limit=limit,
        )
    return int(value)


def _refused_size(where: str, name: str, value: float, rule: str) -> PlacementError:
    return PlacementError(
        errors.PRIMITIVE_SIZE,
        f"{where}: {name} must be {rule}, got {value!r}",
        path=where,
        field=name,
        value=value,
    )


def _frustum(shape: Shape, transform: Transform, scope: Scope) -> Primitive:
    where = shape.path
    radii = []
    for name in ("radius_bottom", "radius_top"):
        radius = shape.values[name].get(scope)
        if not (math.isfinite(radius) and radius >= 0.0):
            raise _refused_size(where, name, radius, "zero or more")
        radii.append(radius)
    if max(radii) <= 0.0:
        raise _refused_size(where, "radius_top", radii[1], "positive when radius_bottom is 0")
    return Primitive(
        "frustum",
        transform,
        shape.material,
        radius=radii[0],
        radius_top=radii[1],
        height=_positive(shape.values["height"].get(scope), "height", where),
        segments=_segments(shape.values["segments"].get(scope), where),
    )


def _sphere(shape: Shape, transform: Transform, scope: Scope) -> Primitive:
    where = shape.path
    top, bottom = shape.values["from"].get(scope), shape.values["to"].get(scope)
    if abs(top) < ANGLE_EPS:
        top = 0.0
    if abs(bottom - math.pi) < ANGLE_EPS:
        bottom = math.pi
    if not 0.0 <= top < math.pi:
        raise _refused_size(where, "from", math.degrees(top), "from 0 to less than 180 degrees")
    if not top + ANGLE_EPS < bottom <= math.pi:
        raise _refused_size(where, "to", math.degrees(bottom), "over `from` and at most 180 degrees")
    whole = top == 0.0 and bottom == math.pi
    return Primitive(
        "sphere",
        transform,
        shape.material,
        radius=_positive(shape.values["radius"].get(scope), "radius", where),
        segments=_segments(shape.values["segments"].get(scope), where),
        rings=_segments(shape.values["rings"].get(scope), where, "rings", 2 if whole else 1, MAX_RINGS),
        polar=(top, bottom),
    )


def _tube(shape: Shape, transform: Transform, scope: Scope) -> Primitive:
    where = shape.path
    radius = _positive(shape.values["radius"].get(scope), "radius", where)
    inner = _positive(shape.values["inner_radius"].get(scope), "inner_radius", where)
    if inner >= radius:
        raise _refused_size(where, "inner_radius", inner, "smaller than radius")
    return Primitive(
        "tube",
        transform,
        shape.material,
        radius=radius,
        inner_radius=inner,
        height=_positive(shape.values["height"].get(scope), "height", where),
        segments=_segments(shape.values["segments"].get(scope), where),
    )


def _plate(shape: Shape, transform: Transform, scope: Scope) -> Primitive:
    where = shape.path
    kind, values = shape.values["outline"]
    points: Sequence[tuple[float, float]] = ()
    sizes: dict[str, float] = {}
    if kind == "polygon":
        points = [(y.get(scope), z.get(scope)) for y, z in values]
        check_profile(points, where)
    else:
        for name, value in values.items():
            if name == "segments":
                sizes[name] = _segments(value.get(scope), where)
            else:
                sizes[name] = _positive(value.get(scope), name, where)
    corner = shape.values["corner"].get(scope)
    try:
        profile = outline_points(kind, sizes, points, corner)
    except OutlineError as error:
        raise _refused_size(where, "corner", corner, str(error)) from None
    if corner > 0.0:
        check_profile(profile, where)
    return Primitive(
        "plate",
        transform,
        shape.material,
        profile=profile,
        length=_positive(shape.values["thickness"].get(scope), "thickness", where),
    )


def _text(shape: Shape, transform: Transform, scope: Scope) -> Primitive:
    where = shape.path
    name, literal = shape.values["value"]
    value = str(scope[name]) if name else literal
    character = missing(value)
    if character:
        raise PlacementError(
            errors.GLYPH, f"{where}: no letter shape for '{character}'", path=where, character=character
        )
    width = shape.values["max_width"]
    return Primitive(
        "text",
        transform,
        shape.material,
        value=value,
        height=_positive(shape.values["height"].get(scope), "height", where),
        length=_positive(shape.values["depth"].get(scope), "depth", where),
        align=shape.values["align"],
        max_width=None if width is None else _positive(width.get(scope), "max_width", where),
    )


_RESOLVERS: Final = {
    "frustum": _frustum,
    "sphere": _sphere,
    "tube": _tube,
    "plate": _plate,
    "text": _text,
}


def resolve_shape(shape: Shape, scope: Scope) -> Primitive:
    """The primitive with every value computed and checked."""
    where = shape.path
    transform = shape.frame.matrix(scope)
    values = shape.values
    resolver = _RESOLVERS.get(shape.kind)
    if resolver is not None:
        return resolver(shape, as_tuple(transform), scope)
    if shape.kind == "box":
        size = tuple(_positive(v.get(scope), f"size[{i}]", where) for i, v in enumerate(values["size"]))
        return Primitive("box", as_tuple(transform), shape.material, size=size)  # type: ignore[arg-type]
    if shape.kind == "cylinder":
        return Primitive(
            "cylinder",
            as_tuple(transform),
            shape.material,
            radius=_positive(values["radius"].get(scope), "radius", where),
            height=_positive(values["height"].get(scope), "height", where),
            segments=_segments(values["segments"].get(scope), where),
        )
    if shape.kind in ("extrusion", "sweep"):
        profile = tuple((u.get(scope), v.get(scope)) for u, v in values["profile"])
        check_profile(profile, where)
        if shape.kind == "extrusion":
            length = _positive(values["length"].get(scope), "length", where)
            return Primitive("extrusion", as_tuple(transform), shape.material, profile=profile, length=length)
        path = tuple(tuple(v.get(scope) for v in point) for point in values["path"])
        check_path(path, where)  # type: ignore[arg-type]
        return Primitive("sweep", as_tuple(transform), shape.material, profile=profile, path=path)  # type: ignore[arg-type]
    model = transform if shape.model_frame is None else transform @ shape.model_frame.matrix(scope)
    return Primitive("model", as_tuple(model), shape.material, sha256=str(values["sha256"]))


_ROUND: Final[Mapping[str, Mapping[str, tuple[str, Any]]]] = {
    "frustum": {
        "radius_bottom": (LENGTH_ROLE, None),
        "radius_top": (LENGTH_ROLE, None),
        "height": (LENGTH_ROLE, None),
        "segments": (COUNT_ROLE, DEFAULT_SEGMENTS),
    },
    "sphere": {
        "radius": (LENGTH_ROLE, None),
        "segments": (COUNT_ROLE, DEFAULT_SEGMENTS),
        "rings": (COUNT_ROLE, DEFAULT_RINGS),
        "from": (ANGLE_ROLE, 0),
        "to": (ANGLE_ROLE, 180),
    },
    "tube": {
        "radius": (LENGTH_ROLE, None),
        "inner_radius": (LENGTH_ROLE, None),
        "height": (LENGTH_ROLE, None),
        "segments": (COUNT_ROLE, DEFAULT_SEGMENTS),
    },
}
"""The fields of the primitives about z: each one's role and the value it has when it is left out."""


def _compile_plate(
    definition: Definition, body: Mapping[str, Any], path: tuple[str | int, ...], dims: Scope
) -> dict[str, Any]:
    kind = next(name for name in OUTLINES if name in body["outline"])
    raw = body["outline"][kind]
    inner = (*path, "outline", kind)
    outline: Any
    if kind == "polygon":
        outline = tuple(
            tuple(compile_value(definition, v, (*inner, i, j), LENGTH_ROLE, dims) for j, v in enumerate(p))
            for i, p in enumerate(raw)
        )
    else:
        given = {"segments": DEFAULT_CIRCLE_SEGMENTS, **raw} if kind == "circle" else raw
        outline = {
            name: compile_value(
                definition, v, (*inner, name), COUNT_ROLE if name == "segments" else LENGTH_ROLE, dims
            )
            for name, v in given.items()
        }
    return {
        "outline": (kind, outline),
        "thickness": compile_value(definition, body["thickness"], (*path, "thickness"), LENGTH_ROLE, dims),
        "corner": compile_value(definition, body.get("corner", 0), (*path, "corner"), LENGTH_ROLE, dims),
    }


def _compile_text(
    definition: Definition, body: Mapping[str, Any], path: tuple[str | int, ...], dims: Scope
) -> dict[str, Any]:
    """`value` is `(name, "")` for a text parameter and `("", text)` for the text itself. The name of a
    parameter that is not a text is refused, because it is never what the author meant."""
    raw = str(body["value"])
    if raw in dims and not isinstance(dims[raw], str):
        raise at(
            definition,
            (*path, "value"),
            errors.EXPRESSION,
            f"'{raw}' is a number; a text shows a text parameter or a text",
            path="/".join(str(segment) for segment in (*path, "value")),
        )
    width = body.get("max_width")
    return {
        "value": (raw, "") if raw in dims else ("", raw),
        "height": compile_value(definition, body["height"], (*path, "height"), LENGTH_ROLE, dims),
        "depth": compile_value(definition, body["depth"], (*path, "depth"), LENGTH_ROLE, dims),
        "align": body.get("align", "centre"),
        "max_width": None
        if width is None
        else compile_value(definition, width, (*path, "max_width"), LENGTH_ROLE, dims),
    }


def _compile_shape(definition: Definition, raw: Mapping[str, Any], index: int, dims: Scope) -> Shape:
    kind = next(name for name in PRIMITIVE_KINDS if name in raw)
    base: tuple[str | int, ...] = ("geometry", index)
    body = raw[kind]
    path = (*base, kind)
    values: dict[str, Any] = {}
    model_frame = None
    if kind == "box":
        values["size"] = tuple(
            compile_value(definition, v, (*path, "size", i), LENGTH_ROLE, dims)
            for i, v in enumerate(body["size"])
        )
    elif kind == "cylinder":
        values["radius"] = compile_value(definition, body["radius"], (*path, "radius"), LENGTH_ROLE, dims)
        values["height"] = compile_value(definition, body["height"], (*path, "height"), LENGTH_ROLE, dims)
        values["segments"] = compile_value(
            definition, body.get("segments", DEFAULT_SEGMENTS), (*path, "segments"), COUNT_ROLE, dims
        )
    elif kind in ("extrusion", "sweep"):
        values["profile"] = tuple(
            tuple(
                compile_value(definition, v, (*path, "profile", i, j), LENGTH_ROLE, dims)
                for j, v in enumerate(p)
            )
            for i, p in enumerate(body["profile"])
        )
        if kind == "extrusion":
            values["length"] = compile_value(definition, body["length"], (*path, "length"), LENGTH_ROLE, dims)
        else:
            values["path"] = tuple(
                tuple(
                    compile_value(definition, v, (*path, "path", i, j), LENGTH_ROLE, dims)
                    for j, v in enumerate(p)
                )
                for i, p in enumerate(body["path"])
            )
    elif kind in _ROUND:
        for name, (role, default) in _ROUND[kind].items():
            values[name] = compile_value(definition, body.get(name, default), (*path, name), role, dims)
    elif kind == "plate":
        values = _compile_plate(definition, body, path, dims)
    elif kind == "text":
        values = _compile_text(definition, body, path, dims)
    else:
        values["sha256"] = body["sha256"]
        if "transform" in body:
            model_frame = compile_frame(definition, body["transform"], (*path, "transform"), dims)
    return Shape(
        kind=kind,
        path="/".join(str(segment) for segment in base),
        values=values,
        frame=compile_frame(definition, raw, base, dims),
        material=str(raw.get("material", "default")),
        model_frame=model_frame,
        part=str(raw.get("part", "")),
    )


@dataclass(frozen=True)
class ResolvedItem:
    """An item for one set of parameters: every parameter's SI value, its primitives and its attach points
    (transforms in the item's frame)."""

    item: Item
    parameters: tuple[tuple[str, ParamValue], ...]
    primitives: tuple[Primitive, ...]
    attach_points: Mapping[str, Transform]


@dataclass(frozen=True)
class DrawingMember:
    """The optional `drawing` member of an item (T-216 A, contract A7): the paper symbol the item is drawn
    with in plan (a name of the drawing style's symbol library), its layer (`object` when none), and the label
    template of Part B. A symbol the style lacks gives `drawing.plan_symbol_unknown` at compose time."""

    plan_symbol: str | None = None
    layer: str = "object"
    label: str | None = None


@dataclass(frozen=True)
class Aspects:
    """What an item with lamps can show (T-281): the text parameter that names the aspect, and for each
    aspect the material of every part it changes."""

    parameter: str
    states: Mapping[str, Mapping[str, str]]

    def materials(self, scope: Scope, owner: str) -> Mapping[str, str]:
        """The materials by part for the aspect the parameters name; an aspect the item lacks is refused."""
        name = str(scope[self.parameter])
        if name not in self.states:
            known = ", ".join(self.states)
            raise PlacementError(
                errors.ASPECT,
                f"'{owner}' has no aspect '{name}'; it has {known}",
                parameter=self.parameter,
                aspect=name,
                known=known,
                owner=owner,
            )
        return self.states[name]


def compile_aspects(
    definition: Definition,
    raw: Mapping[str, Any],
    parameters: Sequence[ParamDef],
    shapes: Sequence[Shape],
) -> Aspects:
    name = raw["parameter"]
    if not any(item.name == name and item.is_text for item in parameters):
        raise at(
            definition,
            ("aspects", "parameter"),
            errors.ASPECT,
            f"'{name}' is not a text parameter of the item",
            parameter=name,
        )
    parts = {shape.part for shape in shapes if shape.part}
    for aspect, materials in raw["states"].items():
        for part in materials:
            if part not in parts:
                raise at(
                    definition,
                    ("aspects", "states", aspect, part),
                    errors.ASPECT,
                    f"no primitive has the part name '{part}'",
                    aspect=aspect,
                    part=part,
                )
    return Aspects(name, {aspect: dict(materials) for aspect, materials in raw["states"].items()})


@dataclass(frozen=True)
class Item:
    """A loaded and checked `coypu/item/1`."""

    name: str
    kind: str
    modes: tuple[str, ...]
    parameters: tuple[ParamDef, ...]
    shapes: tuple[Shape, ...]
    attach_points: Mapping[str, Frame]
    anchoring: str
    height_ref: str
    follows: str
    licence: str
    attribution: str
    sha256: str
    description: str = ""
    ifc_class: str | None = None
    ifc_predefined_type: str | None = None
    quantities: Mapping[str, Expr] = field(default_factory=dict)
    source: str = ""
    drawing: DrawingMember | None = None
    sources: Mapping[str, Source] = field(default_factory=dict)
    """Where its values come from (T-266, ADR 0030), by field path (`parameters/height`)."""
    aspects: Aspects | None = None
    on_track: bool = False
    """Whether it is meant to stand on the track, such as a buffer stop (T-292): the checks do not hold it
    against the track it stands on."""
    keywords: tuple[str, ...] = ()
    """Words the library finds the item by beside its name and description, such as its name in Czech."""
    library: LibraryMember = NO_LIBRARY
    """How the library lists and shows it (T-286)."""
    title: Title | None = None
    """What the interface calls it, in each language (T-289)."""

    def defaults(self) -> dict[str, ParamValue]:
        return {item.name: item.default for item in self.parameters}

    def scope(self, overrides: Mapping[str, ParamValue] | None = None) -> dict[str, Quantity | str]:
        return parameter_scope(self.parameters, overrides, self.name)

    def resolve(self, overrides: Mapping[str, ParamValue] | None = None) -> ResolvedItem:
        """The item for the given parameters, every primitive checked. Raises `PlacementError`. A result is
        kept by the item's hash and the parameters, so an assembly that repeats a part resolves it once."""
        key = _resolve_key(self.sha256, overrides)
        if key is not None:
            with _RESOLVED_LOCK:
                found = _RESOLVED.get(key)
                if found is not None and found.item is self:
                    _RESOLVED.move_to_end(key)
                    return found
        scope = self.scope(overrides)
        lit = {} if self.aspects is None else self.aspects.materials(scope, self.name)
        primitives = tuple(
            resolve_shape(replace(shape, material=lit[shape.part]) if shape.part in lit else shape, scope)
            for shape in self.shapes
        )
        points = {name: as_tuple(frame.matrix(scope)) for name, frame in self.attach_points.items()}
        resolved = ResolvedItem(self, scope_values(scope), primitives, points)
        if key is not None:
            with _RESOLVED_LOCK:
                _RESOLVED[key] = resolved
                while len(_RESOLVED) > RESOLVED_CACHE_SIZE:
                    _RESOLVED.popitem(last=False)
        return resolved


RESOLVED_CACHE_SIZE: Final = 1024
_RESOLVED: OrderedDict[tuple[str, tuple[tuple[str, str], ...]], ResolvedItem] = OrderedDict()
_RESOLVED_LOCK: Final = threading.Lock()


def _resolve_key(
    sha256: str, overrides: Mapping[str, ParamValue] | None
) -> tuple[str, tuple[tuple[str, str], ...]] | None:
    """The key of a resolved item: its hash and each override's exact value (its type and repr, so -0.0 and
    0.0 differ). None when an override is not a plain number or a text; such a call is refused, not kept."""
    values: list[tuple[str, str]] = []
    for name, value in (overrides or {}).items():
        if type(value) not in (float, int, str):
            return None
        values.append((str(name), f"{type(value).__name__}:{value!r}"))
    return sha256, tuple(sorted(values))


def checked_data(definition: Definition) -> dict[str, Any]:
    """A definition's values, checked against `coypu/item/1`; a prepared one was checked beforehand."""
    if isinstance(definition, prepared.Prepared):
        return definition.data
    try:
        return _REGISTRY.validate(definition)
    except DefinitionError as error:
        raise definition_error(error) from None


def item_of(definition: Definition, text: str) -> Item:
    """Check a loaded definition against `coypu/item/1`, its expressions against their dimensions, and its
    primitives with the default parameters."""
    if definition.schema.kind != KIND:
        raise at(definition, ("schema",), errors.WRONG_KIND, f"an item declares coypu/{KIND}/{MAJOR}")
    data = checked_data(definition)
    sources = sources_of(definition, data)
    parameters = compile_parameters(definition, data.get("parameters", {}))
    parameters = limited(definition, parameters, data.get("limits", {}))
    dims = dimensions_of(parameters)
    shapes = tuple(_compile_shape(definition, raw, index, dims) for index, raw in enumerate(data["geometry"]))
    points = {
        name: compile_frame(definition, raw, ("attach_points", name), dims)
        for name, raw in data.get("attach_points", {}).items()
    }
    quantities: dict[str, Expr] = {}
    for name, raw in data.get("quantities", {}).items():
        try:
            expression = compile_expr(raw)
            expression.check(numbers_of(dims))
        except ExpressionError as error:
            raise at(definition, ("quantities", name), errors.EXPRESSION, error.message) from None
        quantities[name] = expression
    ifc = data.get("ifc") or {}
    drawing = None
    if "drawing" in data:
        raw = data["drawing"]
        drawing = DrawingMember(
            plan_symbol=raw.get("plan_symbol"),
            layer=raw.get("layer", "object"),
            label=raw.get("label"),
        )
    item = Item(
        name=data["name"],
        kind=data["kind"],
        modes=tuple(data["modes"]),
        parameters=parameters,
        shapes=shapes,
        attach_points=points,
        anchoring=data["anchoring"],
        height_ref=data["height_ref"],
        follows=data["follows"],
        on_track=data.get("on_track", False),
        licence=data["licence"],
        attribution=data["attribution"],
        sha256=text_hash(text),
        description=data.get("description", ""),
        ifc_class=ifc.get("class"),
        ifc_predefined_type=ifc.get("predefined_type"),
        quantities=quantities,
        source=definition.source,
        drawing=drawing,
        sources=sources,
        aspects=compile_aspects(definition, data["aspects"], parameters, shapes)
        if "aspects" in data
        else None,
        keywords=tuple(data.get("keywords", ())),
        library=library_of(data.get("library")),
        title=title_of(data.get("title")),
    )
    item.resolve()
    return item


def load_item(text: str, *, source: str) -> Item:
    """Read an item from `text`. Every refusal is a `PlacementError` with its key: the language's caps and
    banned constructs, the schema, an expression of the wrong dimension, and a primitive that cannot be
    built with the default parameters."""
    return item_of(load_definition(text, source=source), text)


def name_ok(name: str) -> bool:
    return _NAME.fullmatch(name) is not None
