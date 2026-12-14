"""Project templates: the schema `coypu/template/1` and its loader (T-176, ADR 0016).

A template names the mode, the optional CRS, the gauge and the cant base of a new project, the defaults a new
design takes (the transition kind and its length rule, the radius, the vertical radius, the maximum cant and
the design speed), and the number of tracks with their spacing. The spacing is stored for the parallel tracks
of a later milestone: `track_spacing_m` is the default spacing, and `widening` is an optional table of
`(max_radius_m, e_m)` rows, the widening for curves up to that radius.

Every default is an expression of the definition language with its unit, such as `300 m` or
`max(20 m, 0.01 * R)`. Each is checked against its dimension when the template loads, before any value is
computed, so a length rule that gives a speed is refused with the line and column of the rule. The length rule
may name `R`, the radius of the curve, and `V`, the design speed.

Like the rest of this package, the loader takes text and opens no file: the caller reads it.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final

from coypu_params.errors import DefinitionError, ExpressionError, UnitError
from coypu_params.expr import Expr, compile_expr
from coypu_params.loader import Definition, load, locate
from coypu_params.schema import LazySchema, Schema
from coypu_params.units import LENGTH, TIME, Dimension, Quantity, quantity

KIND: Final = "template"
MAJOR: Final = 1
MODES: Final = ("heavy_rail", "light_rail_tram", "trolleybus", "road_service")
TRANSITION_KINDS: Final = ("none", "clothoid", "cubic_parabola", "bloss")
VELOCITY: Final = LENGTH.over(TIME)
RADIUS_NAME: Final = "R"
SPEED_NAME: Final = "V"

TEMPLATE_SCHEMA_1: Final[Mapping[str, Any]] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "coypu/template/1: a project template",
    "type": "object",
    "required": ["schema", "name", "mode", "gauge_mm", "cant_base_mm", "tracks", "defaults"],
    "additionalProperties": False,
    "properties": {
        "schema": {"const": "coypu/template/1"},
        "name": {"type": "string", "minLength": 1, "maxLength": 80},
        "description": {"type": "string", "maxLength": 400},
        "mode": {"enum": list(MODES)},
        "crs": {"type": "integer", "minimum": 1024, "maximum": 999999},
        "gauge_mm": {"type": "number", "exclusiveMinimum": 0},
        "cant_base_mm": {"type": "number", "exclusiveMinimum": 0},
        "tracks": {"enum": [1, 2]},
        "track_spacing_m": {"type": "number", "exclusiveMinimum": 0},
        "widening": {
            "type": "array",
            "minItems": 1,
            "maxItems": 64,
            "items": {
                "type": "object",
                "required": ["max_radius_m", "e_m"],
                "additionalProperties": False,
                "properties": {
                    "max_radius_m": {"type": "number", "exclusiveMinimum": 0},
                    "e_m": {"type": "number", "minimum": 0},
                },
            },
        },
        "defaults": {
            "type": "object",
            "required": [
                "transition",
                "transition_length",
                "radius",
                "vertical_radius",
                "max_cant",
                "design_speed",
            ],
            "additionalProperties": False,
            "properties": {
                "transition": {"enum": list(TRANSITION_KINDS)},
                "transition_length": {"type": "string", "minLength": 1, "maxLength": 400},
                "radius": {"type": "string", "minLength": 1, "maxLength": 400},
                "vertical_radius": {"type": "string", "minLength": 1, "maxLength": 400},
                "max_cant": {"type": "string", "minLength": 1, "maxLength": 400},
                "design_speed": {"type": "string", "minLength": 1, "maxLength": 400},
            },
        },
    },
    "if": {"properties": {"tracks": {"const": 2}}, "required": ["tracks"]},
    "then": {"required": ["track_spacing_m"]},
}

_EXPECTED: Final[Mapping[str, tuple[Dimension, str]]] = {
    "transition_length": (LENGTH, "a length"),
    "radius": (LENGTH, "a length"),
    "vertical_radius": (LENGTH, "a length"),
    "max_cant": (LENGTH, "a length"),
    "design_speed": (VELOCITY, "a speed"),
}
_RULE_SCOPE: Final[Mapping[str, Quantity]] = {
    RADIUS_NAME: Quantity(1.0, LENGTH),
    SPEED_NAME: Quantity(1.0, VELOCITY),
}


def registry() -> Schema:
    """A schema registry that knows `coypu/template/1`."""
    schema = Schema()
    schema.register(KIND, MAJOR, TEMPLATE_SCHEMA_1)
    return schema


_REGISTRY: Final = LazySchema(registry)


@dataclass(frozen=True)
class WideningRow:
    """The widening `e_m` of the track spacing in curves of radius up to `max_radius_m`."""

    max_radius_m: float
    e_m: float


@dataclass(frozen=True)
class TemplateDefaults:
    """The defaults a new design takes, in SI: metres and metres per second."""

    transition: str
    transition_length: Expr
    radius_m: float
    vertical_radius_m: float
    max_cant_m: float
    design_speed_ms: float

    @property
    def max_cant_mm(self) -> float:
        return self.max_cant_m * 1000.0


@dataclass(frozen=True)
class Template:
    """A loaded and checked `coypu/template/1`."""

    name: str
    mode: str
    crs_epsg: int | None
    gauge_mm: float
    cant_base_mm: float
    tracks: int
    track_spacing_m: float | None
    widening: tuple[WideningRow, ...]
    defaults: TemplateDefaults
    description: str = ""
    source: str = ""

    def transition_length_m(self, radius_m: float) -> float:
        """The length of a transition into a curve of radius `radius_m`, from the template's rule. Raises
        `ValueError` when the rule has no finite non-negative value there."""
        scope = {
            RADIUS_NAME: quantity(radius_m, "m"),
            SPEED_NAME: Quantity(self.defaults.design_speed_ms, VELOCITY),
        }
        try:
            value = self.defaults.transition_length.evaluate(scope).value
        except (ExpressionError, UnitError) as error:
            raise ValueError(
                f"the transition length rule of template '{self.name}' has no value at R = {radius_m:g} m: "
                f"{error}"
            ) from error
        if value < 0.0:
            raise ValueError(
                f"the transition length rule of template '{self.name}' gives {value:g} m at "
                f"R = {radius_m:g} m, which is negative"
            )
        return value


def _expression_error(
    definition: Definition, path: Sequence[str], text: str, offset: int, message: str
) -> DefinitionError:
    """A refusal at the character `offset` of the expression at `path`. A quoted value starts one column
    after its quote."""
    from ruamel.yaml.comments import CommentedMap  # deferred (ADR 0012)

    line, column = locate(definition.document, path)
    node: Any = definition.document
    for segment in path[:-1]:
        node = node[segment]
    raw = node[path[-1]] if isinstance(node, CommentedMap) else None
    quoted = type(raw).__name__ in ("DoubleQuotedScalarString", "SingleQuotedScalarString")
    single_line = "\n" not in text
    if single_line:
        column += offset + (1 if quoted else 0)
    return DefinitionError(definition.source, line, column, message)


def _checked(definition: Definition, key: str, text: str) -> Expr:
    path = ("defaults", key)
    expected, described = _EXPECTED[key]
    try:
        expression = compile_expr(text)
        scope = _RULE_SCOPE if key == "transition_length" else {}
        dimension = expression.check(scope)
    except ExpressionError as error:
        raise _expression_error(
            definition, path, text, error.offset, f"defaults/{key}: {error.message}"
        ) from error
    if dimension != expected:
        raise _expression_error(
            definition,
            path,
            text,
            0,
            f"defaults/{key} must be {described}, but '{text}' has the dimension {dimension}",
        )
    return expression


def _constant(definition: Definition, key: str, expression: Expr) -> float:
    try:
        value = expression.evaluate({}).value
    except (ExpressionError, UnitError) as error:
        raise _expression_error(
            definition, ("defaults", key), expression.text, 0, f"defaults/{key}: {error}"
        ) from error
    if value < 0.0 or (value == 0.0 and key != "max_cant"):
        raise _expression_error(
            definition,
            ("defaults", key),
            expression.text,
            0,
            f"defaults/{key} must be {'non-negative' if key == 'max_cant' else 'positive'}, "
            f"but is {expression.text}",
        )
    return value


def _widening(definition: Definition, rows: list[dict[str, Any]]) -> tuple[WideningRow, ...]:
    result: list[WideningRow] = []
    for index, row in enumerate(rows):
        item = WideningRow(float(row["max_radius_m"]), float(row["e_m"]))
        if result and not item.max_radius_m > result[-1].max_radius_m:
            line, column = locate(definition.document, ("widening", index, "max_radius_m"))
            raise DefinitionError(
                definition.source,
                line,
                column,
                f"widening/{index}/max_radius_m must be larger than the row before it "
                f"({result[-1].max_radius_m:g} m)",
            )
        result.append(item)
    return tuple(result)


def template_of(definition: Definition) -> Template:
    """Check a loaded definition against `coypu/template/1` and its expressions against their units."""
    data = _REGISTRY.validate(definition)
    defaults = data["defaults"]
    expressions = {key: _checked(definition, key, defaults[key]) for key in _EXPECTED}
    constants = {
        key: _constant(definition, key, expressions[key]) for key in _EXPECTED if key != "transition_length"
    }
    return Template(
        name=data["name"],
        mode=data["mode"],
        crs_epsg=data.get("crs"),
        gauge_mm=float(data["gauge_mm"]),
        cant_base_mm=float(data["cant_base_mm"]),
        tracks=int(data["tracks"]),
        track_spacing_m=None if data.get("track_spacing_m") is None else float(data["track_spacing_m"]),
        widening=_widening(definition, data.get("widening", [])),
        defaults=TemplateDefaults(
            transition=defaults["transition"],
            transition_length=expressions["transition_length"],
            radius_m=constants["radius"],
            vertical_radius_m=constants["vertical_radius"],
            max_cant_m=constants["max_cant"],
            design_speed_ms=constants["design_speed"],
        ),
        description=data.get("description", ""),
        source=definition.source,
    )


def load_template(text: str, *, source: str) -> Template:
    """Read a template from `text`. Every refusal is a `DefinitionError`, `source:line:column: message`: the
    language's caps and banned constructs, the schema, and an expression of the wrong dimension."""
    definition = load(text, source=source)
    if definition.schema.kind != KIND:
        line, column = locate(definition.document, ("schema",))
        raise DefinitionError(
            source, line, column, f"a template declares schema: coypu/{KIND}/{MAJOR}, not {definition.schema}"
        )
    return template_of(definition)
