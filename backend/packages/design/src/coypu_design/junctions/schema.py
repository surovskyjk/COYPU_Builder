"""The schema `coypu/junction/1`: a junction family (ADR 0020 §1), registered with the params package
(ADR 0016).

`JUNCTION_SCHEMA_1` is the schema itself. `junction_1.schema.json`, beside this module, is the same schema as
a document for readers and tools; a test keeps the two equal. The package is pure, so it never reads that
file.

The schema checks the shape and the types. The rules a family must meet beyond its shape (a crossing ratio
above 1, a positive radius, `a` and `b` not below the tangent length, the fields each kind needs) are checked
by `family.load_family`, which refuses each with a stable message key.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Final

from coypu_params.schema import LazySchema, Schema

KIND: Final = "junction"
MAJOR: Final = 1
SCHEMA_ID: Final = f"coypu/{KIND}/{MAJOR}"
SCHEMA_RESOURCE: Final = "junction_1.schema.json"
MODES: Final = ("heavy_rail", "light_rail_tram", "trolleybus", "road_service")
STREET_MODES: Final = ("trolleybus", "road_service")
"""The street modes a crossing's family may name in `streets` (T-265): its second track may be a street."""
TANGENT: Final = "t"
"""`a_m` or `b_m` given as this word is the tangent length t = R·tan(α/2) of the family's arc."""

_NUMBER: Final[Mapping[str, Any]] = {"type": "number"}
_POSITIVE: Final[Mapping[str, Any]] = {"type": "number", "exclusiveMinimum": 0}
_LENGTH_OR_TANGENT: Final[Mapping[str, Any]] = {
    "oneOf": [{"type": "number"}, {"const": TANGENT}],
}

JUNCTION_SCHEMA_1: Final[Mapping[str, Any]] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "coypu/junction/1: a junction family",
    "type": "object",
    "required": ["schema", "name", "kind", "mode", "gauge_m"],
    "additionalProperties": False,
    "properties": {
        "schema": {"const": SCHEMA_ID},
        "name": {"type": "string", "minLength": 1, "maxLength": 80},
        "description": {"type": "string", "maxLength": 400},
        "kind": {"type": "string", "minLength": 1, "maxLength": 40},
        "mode": {"enum": list(MODES)},
        "gauge_m": _POSITIVE,
        "radius_m": _NUMBER,
        "crossing_ratio": _NUMBER,
        "a_m": _LENGTH_OR_TANGENT,
        "b_m": _LENGTH_OR_TANGENT,
        "switch_length_m": _POSITIVE,
        "bearer": {
            "type": "object",
            "required": ["spacing_m", "width_m", "overhang_m", "length_step_m", "max_length_m"],
            "additionalProperties": False,
            "properties": {
                "spacing_m": _NUMBER,
                "width_m": _POSITIVE,
                "overhang_m": {"type": "number", "minimum": 0},
                "length_step_m": _POSITIVE,
                "max_length_m": _POSITIVE,
            },
        },
        "rail": {
            "type": "object",
            "required": ["head_width_m", "name", "nose_offset_m"],
            "additionalProperties": False,
            "properties": {
                "head_width_m": _POSITIVE,
                "name": {"type": "string", "minLength": 1, "maxLength": 80},
                "nose_offset_m": {"type": "number", "minimum": 0},
                "flangeway_m": _POSITIVE,
                "check_length_m": _POSITIVE,
            },
        },
        "curved": {
            "type": "object",
            "required": ["min_main_radius_m", "min_leg_radius_m"],
            "additionalProperties": False,
            "properties": {"min_main_radius_m": _POSITIVE, "min_leg_radius_m": _POSITIVE},
        },
        "turnout": {"type": "string", "minLength": 1, "maxLength": 80},
        "angle": {
            "oneOf": [
                {
                    "type": "object",
                    "required": ["ratio", "tolerance_deg"],
                    "additionalProperties": False,
                    "properties": {"ratio": _NUMBER, "tolerance_deg": {"type": "number", "minimum": 0}},
                },
                {
                    "type": "object",
                    "required": ["min_deg", "max_deg"],
                    "additionalProperties": False,
                    "properties": {
                        "min_deg": {"type": "number", "exclusiveMinimum": 0, "maximum": 90},
                        "max_deg": {"type": "number", "exclusiveMinimum": 0, "maximum": 90},
                    },
                },
            ]
        },
        "slip_radius_m": _NUMBER,
        "streets": {"type": "array", "items": {"enum": list(STREET_MODES)}, "uniqueItems": True},
    },
}


def registry() -> Schema:
    """A schema registry that knows `coypu/junction/1`."""
    schema = Schema()
    schema.register(KIND, MAJOR, JUNCTION_SCHEMA_1)
    return schema


REGISTRY: Final = LazySchema(registry)
