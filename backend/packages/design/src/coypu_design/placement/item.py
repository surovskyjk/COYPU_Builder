"""Catalogue items: the definition kind `coypu/item/1` and its loader (ADR 0022 §2, ADR 0016).

An item holds its name, kind and modes, its parameters, its geometry, its attach points, how it is anchored,
its licence and attribution, its IFC class and its quantity rules. Parameters are values with units, which may
be expressions of the parameters declared before them, such as `height + 0.5 m`.

Geometry is a list of primitives, each with a local transform and a material:

- `box {size: [x, y, z]}`: centred on x and y, from z = 0 up;
- `cylinder {radius, height, segments}`: about the z axis, from z = 0 up, a prism of `segments` sides;
- `extrusion {profile: [(u, v)], length}`: a closed profile in the (y, z) plane, along x from 0;
- `sweep {profile, path: [(x, y, z)]}`: the profile carried along a polyline, mitred at its corners;
- `model {sha256, transform}`: an imported model (T-192); it has no primitive geometry here.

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
from dataclasses import dataclass, field
from typing import Any, Final

import numpy as np

from coypu_design.placement import errors
from coypu_design.placement.errors import PlacementError
from coypu_design.placement.pose import FOLLOWS, Transform, as_tuple, matrix_of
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
PRIMITIVE_KINDS: Final = ("box", "cylinder", "extrusion", "sweep", "model")
MIN_SEGMENTS: Final = 3
MAX_SEGMENTS: Final = 256
DEFAULT_SEGMENTS: Final = 16
MAX_PRIMITIVES: Final = 256
MAX_POINTS: Final = 256
MAX_PARAMETERS: Final = 64
MAX_ATTACH_POINTS: Final = 64
AREA_EPS: Final = 1e-12
NAME_PATTERN: Final = "^[a-z_][a-z0-9_]{0,63}$"
SHA256_PATTERN: Final = "^[0-9a-f]{64}$"
DRAWING_LAYER_PATTERN: Final = "^[a-z0-9_.-]{1,64}$"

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
PARAMETERS_SCHEMA: Final[Mapping[str, Any]] = {
    "type": "object",
    "maxProperties": MAX_PARAMETERS,
    "propertyNames": {"pattern": NAME_PATTERN},
    "additionalProperties": VALUE_SCHEMA,
}
_PROFILE: Final = {
    "type": "array",
    "minItems": 3,
    "maxItems": MAX_POINTS,
    "items": {"type": "array", "minItems": 2, "maxItems": 2, "items": VALUE_SCHEMA},
}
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
        "translation": VECTOR_SCHEMA,
        "rotation": VECTOR_SCHEMA,
        "material": {"type": "string", "minLength": 1, "maxLength": 64},
    },
    "oneOf": [{"required": [kind]} for kind in PRIMITIVE_KINDS],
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
    definition: Definition, path: Sequence[str | int], key: str, message: str, **args: Any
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

    def get(self, scope: Mapping[str, Quantity]) -> float:
        """The value in SI: metres, radians or a count."""
        if self.expr is None:
            number = float(self.number if self.number is not None else 0.0)
            return math.radians(number) if self.role == ANGLE_ROLE else number
        try:
            return self.expr.evaluate(scope).value
        except (ExpressionError, UnitError) as error:
            raise PlacementError(errors.EXPRESSION, f"{self.path}: {error}", path=self.path) from None


def _expected(role: str) -> Dimension:
    return LENGTH if role == LENGTH_ROLE else DIMENSIONLESS


def compile_value(
    definition: Definition, raw: Any, path: Sequence[str | int], role: str, dims: Mapping[str, Quantity]
) -> Value:
    text_path = "/".join(str(segment) for segment in path)
    if isinstance(raw, bool):
        raise at(definition, path, errors.EXPRESSION, "a value is a number or an expression")
    if isinstance(raw, int | float):
        return Value(text_path, role, number=float(raw))
    try:
        expression = compile_expr(str(raw))
        dimension = expression.check(dims)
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
    """A declared parameter: its expression (or number), its dimension and its default value in SI."""

    name: str
    text: str
    dimension: Dimension
    default: float
    expr: Expr | None = None


def compile_parameters(definition: Definition, raw: Mapping[str, Any]) -> tuple[ParamDef, ...]:
    """The parameters in their declared order. Each may name the parameters before it."""
    out: list[ParamDef] = []
    scope: dict[str, Quantity] = {}
    for name, value in raw.items():
        path = ("parameters", name)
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


def parameter_scope(
    parameters: Sequence[ParamDef], overrides: Mapping[str, float] | None, owner: str
) -> dict[str, Quantity]:
    """The value of every parameter: an override replaces its default, and the parameters after it are
    computed from it. An unknown name or a value that is not finite is refused."""
    given = dict(overrides or {})
    known = {item.name for item in parameters}
    for name in given:
        if name not in known:
            raise PlacementError(
                errors.UNKNOWN_PARAMETER, f"'{owner}' has no parameter '{name}'", parameter=name, owner=owner
            )
    scope: dict[str, Quantity] = {}
    for item in parameters:
        if item.name in given:
            value = given[item.name]
            if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
                raise PlacementError(
                    errors.PARAMETER,
                    f"the parameter '{item.name}' of '{owner}' must be a finite number",
                    parameter=item.name,
                    owner=owner,
                )
            scope[item.name] = Quantity(float(value), item.dimension)
        elif item.expr is None:
            scope[item.name] = Quantity(item.default, item.dimension)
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
    return scope


def scope_values(scope: Mapping[str, Quantity]) -> tuple[tuple[str, float], ...]:
    """The parameters' SI values, sorted by name: the key of a mesh."""
    return tuple(sorted((name, float(quantity.value)) for name, quantity in scope.items()))


@dataclass(frozen=True)
class Frame:
    """A local frame: a translation and a rotation, both values."""

    translation: tuple[Value, Value, Value]
    rotation: tuple[Value, Value, Value]

    def matrix(self, scope: Mapping[str, Quantity]) -> np.ndarray:
        return matrix_of(
            [value.get(scope) for value in self.translation], [value.get(scope) for value in self.rotation]
        )


def compile_frame(
    definition: Definition, raw: Mapping[str, Any], path: tuple[str | int, ...], dims: Mapping[str, Quantity]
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


def _segments(value: float, where: str) -> int:
    if not math.isfinite(value) or value != round(value) or not MIN_SEGMENTS <= value <= MAX_SEGMENTS:
        raise PlacementError(
            errors.PRIMITIVE_SEGMENTS,
            f"{where}: segments must be a whole number from {MIN_SEGMENTS} to {MAX_SEGMENTS}, got {value!r}",
            path=where,
            value=value,
            limit=MAX_SEGMENTS,
        )
    return int(value)


def resolve_shape(shape: Shape, scope: Mapping[str, Quantity]) -> Primitive:
    """The primitive with every value computed and checked."""
    where = shape.path
    transform = shape.frame.matrix(scope)
    values = shape.values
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


def _compile_shape(
    definition: Definition, raw: Mapping[str, Any], index: int, dims: Mapping[str, Quantity]
) -> Shape:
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
    )


@dataclass(frozen=True)
class ResolvedItem:
    """An item for one set of parameters: every parameter's SI value, its primitives and its attach points
    (transforms in the item's frame)."""

    item: Item
    parameters: tuple[tuple[str, float], ...]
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

    def defaults(self) -> dict[str, float]:
        return {item.name: item.default for item in self.parameters}

    def scope(self, overrides: Mapping[str, float] | None = None) -> dict[str, Quantity]:
        return parameter_scope(self.parameters, overrides, self.name)

    def resolve(self, overrides: Mapping[str, float] | None = None) -> ResolvedItem:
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
        primitives = tuple(resolve_shape(shape, scope) for shape in self.shapes)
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
    sha256: str, overrides: Mapping[str, float] | None
) -> tuple[str, tuple[tuple[str, str], ...]] | None:
    """The key of a resolved item: its hash and each override's exact value (its type and repr, so -0.0 and
    0.0 differ). None when an override is not a plain number; such a call is refused, not kept."""
    values: list[tuple[str, str]] = []
    for name, value in (overrides or {}).items():
        if type(value) is not float and type(value) is not int:
            return None
        values.append((str(name), f"{type(value).__name__}:{value!r}"))
    return sha256, tuple(sorted(values))


def item_of(definition: Definition, text: str) -> Item:
    """Check a loaded definition against `coypu/item/1`, its expressions against their dimensions, and its
    primitives with the default parameters."""
    if definition.schema.kind != KIND:
        raise at(definition, ("schema",), errors.WRONG_KIND, f"an item declares coypu/{KIND}/{MAJOR}")
    try:
        data = _REGISTRY.validate(definition)
    except DefinitionError as error:
        raise definition_error(error) from None
    sources = sources_of(definition, data)
    parameters = compile_parameters(definition, data.get("parameters", {}))
    dims = {item.name: Quantity(1.0, item.dimension) for item in parameters}
    shapes = tuple(_compile_shape(definition, raw, index, dims) for index, raw in enumerate(data["geometry"]))
    points = {
        name: compile_frame(definition, raw, ("attach_points", name), dims)
        for name, raw in data.get("attach_points", {}).items()
    }
    quantities: dict[str, Expr] = {}
    for name, raw in data.get("quantities", {}).items():
        try:
            expression = compile_expr(raw)
            expression.check(dims)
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
