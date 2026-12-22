"""The schema `coypu/structure/1`: a structure family (T-195, contract 1), registered with the params package
(ADR 0016).

The schema checks the shape and the types. What a family must meet beyond its shape (the parameters each kind
needs, positive lengths, a deck below its formation, a tunnel profile with a crown above the rail) is checked
by `family.load_family`, which refuses each with a stable message key. The definition language's caps (T-171:
1 MiB, 25 000 nodes, no anchors, aliases, merge keys or tags) apply through `coypu_params.loader.load`.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Final

from coypu_params.schema import LazySchema, Schema

KIND: Final = "structure"
MAJOR: Final = 1
SCHEMA_ID: Final = f"coypu/{KIND}/{MAJOR}"
MODES: Final = ("heavy_rail", "light_rail_tram", "trolleybus", "road_service")
BRIDGE: Final = "bridge"
TUNNEL: Final = "tunnel"
CULVERT: Final = "culvert"
WALL: Final = "wall"
KINDS: Final = (BRIDGE, TUNNEL, CULVERT, WALL)
BORED: Final = "bored"
CUT_AND_COVER: Final = "cut_and_cover"
UNDERPASS: Final = "underpass"
RETAINING: Final = "retaining"
NOISE: Final = "noise"
FORMS: Final = {
    BRIDGE: (BRIDGE,),
    TUNNEL: (BORED, CUT_AND_COVER),
    CULVERT: (CULVERT, UNDERPASS),
    WALL: (RETAINING, NOISE),
}
"""The forms of each kind (T-257), its default first: a tunnel is bored or a cut-and-cover box, a culvert a
culvert or an underpass box, a wall a retaining wall or a noise wall."""
BOX: Final = "box"
PIPE: Final = "pipe"
MAX_PARAMETERS: Final = 64
MAX_POLYLINE_POINTS: Final = 256

_POSITIVE: Final[Mapping[str, Any]] = {"type": "number", "exclusiveMinimum": 0}
_POINT: Final[Mapping[str, Any]] = {
    "type": "array",
    "items": {"type": "number"},
    "minItems": 2,
    "maxItems": 2,
}
_POLYLINE: Final[Mapping[str, Any]] = {
    "type": "array",
    "items": _POINT,
    "minItems": 3,
    "maxItems": MAX_POLYLINE_POINTS,
}

STRUCTURE_SCHEMA_1: Final[Mapping[str, Any]] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "coypu/structure/1: a structure family",
    "type": "object",
    "required": ["schema", "name", "kind", "modes", "parameters"],
    "additionalProperties": False,
    "properties": {
        "schema": {"const": SCHEMA_ID},
        "name": {"type": "string", "pattern": "^[a-z_][a-z0-9_]{0,63}$"},
        "description": {"type": "string", "maxLength": 400},
        "kind": {"enum": list(KINDS)},
        "form": {"enum": sorted({form for forms in FORMS.values() for form in forms})},
        "modes": {"type": "array", "items": {"enum": list(MODES)}, "minItems": 1, "uniqueItems": True},
        "parameters": {
            "type": "object",
            "maxProperties": MAX_PARAMETERS,
            "propertyNames": {"pattern": "^[a-z_][a-z0-9_]{0,63}$"},
            "additionalProperties": {"type": "number"},
        },
        "deck": _POLYLINE,
        "pier": {
            "type": "object",
            "required": ["width_m", "length_m"],
            "additionalProperties": False,
            "properties": {"width_m": _POSITIVE, "length_m": _POSITIVE},
        },
        "profile": _POLYLINE,
        "opening": {
            "oneOf": [
                {
                    "type": "object",
                    "required": ["shape", "width_m", "height_m"],
                    "additionalProperties": False,
                    "properties": {"shape": {"const": BOX}, "width_m": _POSITIVE, "height_m": _POSITIVE},
                },
                {
                    "type": "object",
                    "required": ["shape", "diameter_m"],
                    "additionalProperties": False,
                    "properties": {"shape": {"const": PIPE}, "diameter_m": _POSITIVE},
                },
            ]
        },
    },
}


def registry() -> Schema:
    """A schema registry that knows `coypu/structure/1`."""
    schema = Schema()
    schema.register(KIND, MAJOR, STRUCTURE_SCHEMA_1)
    return schema


REGISTRY: Final = LazySchema(registry)
