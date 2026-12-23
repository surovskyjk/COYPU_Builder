"""Assemblies: the definition kind `coypu/assembly/1`, its loader and `flatten` (ADR 0022 §3).

An assembly is a tree of items and assemblies joined at attach points, with parameters passed down. Each part
names an item or an assembly (by name, or by the SHA-256 of its text), the parameters it passes (expressions
of the assembly's own parameters), and how it attaches: `to: "<part>.<point>"` names a point of an earlier
part, and `point` its own point that is put exactly there. A part is named by its `name`, or by its index in
the list when it has none. The first part is the root: it sits at the assembly's origin and attaches to
nothing. A part passes a text to a text parameter as `{text: "Praha"}`, or by the name of the assembly's own
text parameter (T-273).

A point of a part that is itself an assembly is named `<subpart>.<point>`, so the points of an assembly are
`<part>.<point>` all the way down. An attach may turn the part about the z axis of the attach frame by
`rotation` degrees (T-194). `flatten` resolves every part, places it, and returns one `Instance` per item, in
the assembly's frame. A cycle, an unknown point, a part that cannot be resolved, more than 256 parts,
more than 8 levels and more than 4096 instances are refused, each with its key.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Final

import numpy as np

from coypu_design.placement import errors, prepared
from coypu_design.placement.errors import PlacementError
from coypu_design.placement.item import KIND as ITEM_KIND
from coypu_design.placement.item import (
    MAX_TEXT_LENGTH,
    NAME_PATTERN,
    PARAMETERS_SCHEMA,
    VALUE_SCHEMA,
    Item,
    ParamDef,
    ParamValue,
    Scope,
    at,
    compile_parameters,
    definition_error,
    dimensions_of,
    item_of,
    load_definition,
    numbers_of,
    parameter_scope,
    sources_of,
    text_hash,
)
from coypu_design.placement.pose import IDENTITY, Transform, as_matrix, as_tuple, inverse, rotation
from coypu_design.placement.title import TITLE_SCHEMA, Title, title_of
from coypu_design.sources import SOURCES_SCHEMA, Source
from coypu_params import DefinitionError, ExpressionError, UnitError, compile_expr
from coypu_params.expr import Expr
from coypu_params.loader import Definition
from coypu_params.schema import LazySchema, Schema
from coypu_params.units import DIMENSIONLESS, Quantity

KIND: Final = "assembly"
MAJOR: Final = 1
MAX_PARTS: Final = 256
MAX_DEPTH: Final = 8
MAX_INSTANCES: Final = 4096
SHA256_LENGTH: Final = 64

PART_TEXT_SCHEMA: Final[Mapping[str, Any]] = {
    "type": "object",
    "required": ["text"],
    "additionalProperties": False,
    "properties": {"text": {"type": "string", "maxLength": MAX_TEXT_LENGTH}},
}
_REF: Final = {"type": "string", "minLength": 1, "maxLength": 80}
_PART: Final = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "name": {"type": "string", "pattern": NAME_PATTERN},
        "item": _REF,
        "assembly": _REF,
        "parameters": {
            "type": "object",
            "propertyNames": {"pattern": NAME_PATTERN},
            "additionalProperties": {"anyOf": [*VALUE_SCHEMA["anyOf"], PART_TEXT_SCHEMA]},
        },
        "attach": {
            "type": "object",
            "required": ["to", "point"],
            "additionalProperties": False,
            "properties": {
                "to": {"type": "string", "minLength": 3, "maxLength": 200},
                "point": {"type": "string", "minLength": 1, "maxLength": 200},
                "rotation": {"type": "number", "minimum": -360, "maximum": 360},
            },
        },
    },
    "oneOf": [{"required": ["item"]}, {"required": ["assembly"]}],
}
ASSEMBLY_SCHEMA_1: Final[Mapping[str, Any]] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "coypu/assembly/1: an assembly of items and assemblies",
    "type": "object",
    "required": ["schema", "name", "parts", "licence", "attribution"],
    "additionalProperties": False,
    "properties": {
        "schema": {"const": "coypu/assembly/1"},
        "name": {"type": "string", "pattern": NAME_PATTERN},
        "description": {"type": "string", "maxLength": 400},
        "parameters": PARAMETERS_SCHEMA,
        "parts": {"type": "array", "minItems": 1, "items": _PART},
        "licence": {"type": "string", "minLength": 1, "maxLength": 80},
        "attribution": {"type": "string", "minLength": 1, "maxLength": 400},
        "title": TITLE_SCHEMA,
        "sources": SOURCES_SCHEMA,
    },
}


def _registry() -> Schema:
    schema = Schema()
    schema.register(KIND, MAJOR, ASSEMBLY_SCHEMA_1)
    return schema


_REGISTRY: Final = LazySchema(_registry)


@dataclass(frozen=True)
class PartValue:
    """A parameter a part passes down: a number, an expression of the assembly's parameters, a text, or the
    assembly's text parameter named `text_of`."""

    name: str
    number: float | None = None
    expr: Expr | None = None
    text: str | None = None
    text_of: str = ""

    def get(self, scope: Scope) -> Quantity | str:
        if self.text_of:
            return str(scope[self.text_of])
        if self.text is not None:
            return self.text
        if self.expr is None:
            return Quantity(float(self.number or 0.0), DIMENSIONLESS)
        try:
            return self.expr.evaluate(scope)  # type: ignore[arg-type]  # a text is never named
        except (ExpressionError, UnitError) as error:
            raise PlacementError(
                errors.PARAMETER,
                f"the part parameter '{self.name}' has no value: {error}",
                parameter=self.name,
            ) from None


@dataclass(frozen=True)
class Part:
    name: str
    ref_kind: str
    ref: str
    parameters: tuple[PartValue, ...] = ()
    attach_to: tuple[str, str] | None = None
    attach_point: str | None = None
    attach_rotation: float = 0.0  # radians about the z axis of the attach frame (T-194)


@dataclass(frozen=True)
class Assembly:
    """A loaded and checked `coypu/assembly/1`."""

    name: str
    parameters: tuple[ParamDef, ...]
    parts: tuple[Part, ...]
    licence: str
    attribution: str
    sha256: str
    description: str = ""
    source: str = ""
    sources: Mapping[str, Source] = field(default_factory=dict)
    """Where its values come from (T-266, ADR 0030), by field path (`parameters/mast_height`)."""
    title: Title | None = None
    """What the interface calls it, in each language (T-289)."""

    def defaults(self) -> dict[str, ParamValue]:
        return {item.name: item.default for item in self.parameters}


Definitions = Item | Assembly
Resolver = Callable[[str, str], tuple[str, Definitions]]
"""`resolve(kind, ref)`: the SHA-256 and the definition a part names (`kind` is "item" or "assembly", `ref` a
name or a SHA-256). Raises `PlacementError` with `errors.MISSING_PART` when nothing has it."""


@dataclass(frozen=True)
class Instance:
    """One item of a flattened assembly: its hash, every parameter's SI value, and its transform in the
    assembly's frame (16 values, row by row). `part` is its path of part names, such as `mast` or `a.mast`."""

    item_hash: str
    parameters: tuple[tuple[str, ParamValue], ...]
    local_transform: Transform
    part: str = ""


@dataclass(frozen=True)
class Flattened:
    """A placeable definition flattened: its instances, its attach points in its own frame, and the item whose
    anchoring it takes (its own, or the root part's)."""

    instances: tuple[Instance, ...]
    attach_points: Mapping[str, Transform]
    root: Item


def _parse_to(definition: Definition, text: str, path: tuple[str | int, ...]) -> tuple[str, str]:
    part, dot, point = text.partition(".")
    if not dot or not part or not point:
        raise at(definition, path, errors.UNKNOWN_POINT, f"'{text}' is not '<part>.<point>'", point=text)
    return part, point


def checked_data(definition: Definition) -> dict[str, Any]:
    """A definition's values, checked against `coypu/assembly/1`; a prepared one was checked beforehand."""
    if isinstance(definition, prepared.Prepared):
        return definition.data
    try:
        return _REGISTRY.validate(definition)
    except DefinitionError as error:
        raise definition_error(error) from None


def assembly_of(definition: Definition, text: str) -> Assembly:
    """Check a loaded definition against `coypu/assembly/1`: its parameters, its parts' names and the parts
    each attaches to. The parts are resolved by `flatten`."""
    if definition.schema.kind != KIND:
        raise at(definition, ("schema",), errors.WRONG_KIND, f"an assembly declares coypu/{KIND}/{MAJOR}")
    raw_parts = definition.data.get("parts")
    if isinstance(raw_parts, list) and len(raw_parts) > MAX_PARTS:
        raise at(
            definition,
            ("parts",),
            errors.TOO_MANY_PARTS,
            f"an assembly holds at most {MAX_PARTS} parts, not {len(raw_parts)}",
            count=len(raw_parts),
            limit=MAX_PARTS,
        )
    data = checked_data(definition)
    sources = sources_of(definition, data)
    parameters = compile_parameters(definition, data.get("parameters", {}))
    dims = dimensions_of(parameters)
    parts: list[Part] = []
    names: set[str] = set()
    for index, raw in enumerate(data["parts"]):
        path: tuple[str | int, ...] = ("parts", index)
        name = raw.get("name", str(index))
        if name in names:
            raise at(definition, (*path, "name"), errors.DUPLICATE_PART, f"a part named '{name}' comes twice")
        ref_kind = ITEM_KIND if "item" in raw else KIND
        values: list[PartValue] = []
        for key, value in raw.get("parameters", {}).items():
            if isinstance(value, bool):
                raise at(
                    definition, (*path, "parameters", key), errors.PARAMETER, "a number or an expression"
                )
            if isinstance(value, int | float):
                values.append(PartValue(key, number=float(value)))
                continue
            if isinstance(value, Mapping):
                values.append(PartValue(key, text=str(value["text"])))
                continue
            if isinstance(dims.get(str(value)), str):
                values.append(PartValue(key, text_of=str(value)))
                continue
            try:
                expression = compile_expr(str(value))
                expression.check(numbers_of(dims))
            except ExpressionError as error:
                raise at(definition, (*path, "parameters", key), errors.EXPRESSION, error.message) from None
            values.append(PartValue(key, expr=expression))
        attach_to = None
        attach_point = None
        attach_rotation = 0.0
        if "attach" in raw:
            if index == 0:
                raise at(
                    definition,
                    (*path, "attach"),
                    errors.UNKNOWN_POINT,
                    "the first part is the root and attaches to nothing",
                    point=str(raw["attach"]["to"]),
                )
            attach_to = _parse_to(definition, raw["attach"]["to"], (*path, "attach", "to"))
            if attach_to[0] not in names:
                raise at(
                    definition,
                    (*path, "attach", "to"),
                    errors.UNKNOWN_POINT,
                    f"'{attach_to[0]}' is not an earlier part",
                    point=raw["attach"]["to"],
                )
            attach_point = str(raw["attach"]["point"])
            attach_rotation = math.radians(float(raw["attach"].get("rotation", 0.0)))
        names.add(name)
        parts.append(
            Part(name, ref_kind, str(raw[ref_kind]), tuple(values), attach_to, attach_point, attach_rotation)
        )
    return Assembly(
        name=data["name"],
        parameters=parameters,
        parts=tuple(parts),
        licence=data["licence"],
        attribution=data["attribution"],
        sha256=text_hash(text),
        description=data.get("description", ""),
        source=definition.source,
        sources=sources,
        title=title_of(data.get("title")),
    )


def load_assembly(text: str, *, source: str) -> Assembly:
    """Read an assembly from `text`. Every refusal is a `PlacementError` with its key."""
    return assembly_of(load_definition(text, source=source), text)


def load_any(text: str, *, source: str, shipped: Mapping[str, str] = MappingProxyType({})) -> Definitions:
    """An item or an assembly, by the kind its `schema` line declares. `shipped` holds the prepared values of
    the definitions a release ships (`placement.prepared`), which are not read from their YAML again."""
    definition = prepared.find(text, shipped, source=source) or load_definition(text, source=source)
    if definition.schema.kind == KIND:
        return assembly_of(definition, text)
    if definition.schema.kind == ITEM_KIND:
        return item_of(definition, text)
    raise at(
        definition,
        ("schema",),
        errors.WRONG_KIND,
        f"a catalogue file is coypu/{ITEM_KIND}/1 or coypu/{KIND}/1, not {definition.schema}",
        kind=definition.schema.kind,
    )


def _declared(definition: Definitions) -> Mapping[str, ParamDef]:
    return {item.name: item for item in definition.parameters}


@dataclass
class _Walk:
    resolve: Resolver
    count: int = 0


def _expand(
    sha: str,
    definition: Definitions,
    overrides: Mapping[str, ParamValue] | None,
    walk: _Walk,
    stack: tuple[str, ...],
    prefix: str,
) -> tuple[list[Instance], dict[str, np.ndarray], Item]:
    """The instances and attach points of one definition in its own frame."""
    if isinstance(definition, Item):
        walk.count += 1
        if walk.count > MAX_INSTANCES:
            raise PlacementError(
                errors.TOO_MANY_INSTANCES,
                f"an assembly flattens to at most {MAX_INSTANCES} items",
                limit=MAX_INSTANCES,
            )
        resolved = definition.resolve(overrides)
        points = {name: as_matrix(transform) for name, transform in resolved.attach_points.items()}
        return [Instance(sha, resolved.parameters, IDENTITY, prefix)], points, definition
    if len(stack) >= MAX_DEPTH:
        raise PlacementError(
            errors.TOO_DEEP, f"assemblies nest at most {MAX_DEPTH} levels deep", limit=MAX_DEPTH
        )
    scope = parameter_scope(definition.parameters, overrides, definition.name)
    instances: list[Instance] = []
    points: dict[str, np.ndarray] = {}
    root: Item | None = None
    for index, part in enumerate(definition.parts):
        child_sha, child = walk.resolve(part.ref_kind, part.ref)
        if child_sha in stack or child_sha == sha:
            raise PlacementError(
                errors.CYCLE,
                f"'{definition.name}' contains itself through the part '{part.name}'",
                part=part.name,
                assembly=definition.name,
            )
        declared = _declared(child)
        passed: dict[str, ParamValue] = {}
        for value in part.parameters:
            target = declared.get(value.name)
            if target is None:
                raise PlacementError(
                    errors.UNKNOWN_PARAMETER,
                    f"'{child.name}' has no parameter '{value.name}' (part '{part.name}')",
                    parameter=value.name,
                    owner=child.name,
                    part=part.name,
                )
            try:
                quantity = value.get(scope)
            except PlacementError as error:
                error.args_map["part"] = part.name
                raise
            if isinstance(quantity, str) or target.is_text:
                if not (isinstance(quantity, str) and target.is_text):
                    wanted = "a text" if target.is_text else "a number"
                    raise PlacementError(
                        errors.PARAMETER,
                        f"the parameter '{value.name}' of '{child.name}' takes {wanted} (part '{part.name}')",
                        parameter=value.name,
                        owner=child.name,
                        part=part.name,
                    )
                passed[value.name] = quantity
                continue
            if quantity.dimension != target.dimension:
                raise PlacementError(
                    errors.PARAMETER,
                    f"the part '{part.name}' passes '{value.name}' with the dimension {quantity.dimension}, "
                    f"but '{child.name}' declares {target.dimension}",
                    parameter=value.name,
                    owner=child.name,
                    part=part.name,
                )
            passed[value.name] = quantity.value
        label = part.name if not prefix else f"{prefix}.{part.name}"
        sub_instances, sub_points, sub_root = _expand(child_sha, child, passed, walk, (*stack, sha), label)
        if index == 0:
            root = sub_root
        placed = np.eye(4)
        if part.attach_to is not None:
            target_name = f"{part.attach_to[0]}.{part.attach_to[1]}"
            parent = points.get(target_name)
            if parent is None:
                raise PlacementError(
                    errors.UNKNOWN_POINT,
                    f"the part '{part.name}' attaches to '{target_name}', which is not a point",
                    point=target_name,
                    part=part.name,
                )
            own = sub_points.get(part.attach_point or "")
            if own is None:
                raise PlacementError(
                    errors.UNKNOWN_POINT,
                    f"'{child.name}' has no attach point '{part.attach_point}' (part '{part.name}')",
                    point=str(part.attach_point),
                    part=part.name,
                )
            turned = parent if part.attach_rotation == 0.0 else parent @ about_z(part.attach_rotation)
            placed = turned @ inverse(own)
        for instance in sub_instances:
            moved = placed @ as_matrix(instance.local_transform)
            instances.append(
                Instance(instance.item_hash, instance.parameters, as_tuple(moved), instance.part)
            )
        for name, transform in sub_points.items():
            points[f"{part.name}.{name}"] = placed @ transform
    assert root is not None  # an assembly has at least one part
    return instances, points, root


def about_z(angle: float) -> np.ndarray:
    """The 4 x 4 turn by `angle` radians about the z axis: the turn of a part about its attach axis."""
    out = np.eye(4)
    out[:3, :3] = rotation(0.0, 0.0, angle)
    return out


def flatten_full(
    definition: Definitions, parameters: Mapping[str, ParamValue] | None, resolve: Resolver
) -> Flattened:
    """`flatten` with the attach points and the root item. An item flattens to itself."""
    instances, points, root = _expand(definition.sha256, definition, parameters, _Walk(resolve), (), "")
    return Flattened(tuple(instances), {name: as_tuple(matrix) for name, matrix in points.items()}, root)


def flatten(
    assembly: Definitions, parameters: Mapping[str, ParamValue] | None, resolve: Resolver
) -> tuple[Instance, ...]:
    """One `Instance(item_hash, parameters, local_transform)` per item of `assembly`, in its frame. Each part
    sits where its own attach point meets its parent's, turned by its attach rotation about that point's z
    axis: `T_part = T_parent · P_parent_point · Rz(rotation) · P_own⁻¹`."""
    return flatten_full(assembly, parameters, resolve).instances


def is_sha256(ref: str) -> bool:
    return len(ref) == SHA256_LENGTH and all(ch in "0123456789abcdef" for ch in ref)


def referenced_names(assembly: Assembly) -> tuple[tuple[str, str], ...]:
    """The (kind, ref) of each part, in order."""
    return tuple((part.ref_kind, part.ref) for part in assembly.parts)
