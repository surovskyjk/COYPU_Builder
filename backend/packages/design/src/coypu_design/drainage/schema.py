"""The schema `coypu/drainage_part/1`: a built part of a drainage network (T-330, contract 1), registered with
the params package (ADR 0016).

A part is a `form` with its parameters, SI numbers in metres. `REQUIRED` and `OPTIONAL` name the parameters of
each form and `part.load_part` checks them. `sources` says where each value comes from (ADR 0030): a key is a
parameter's name.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Final

from coypu_design.sources import SOURCES_SCHEMA
from coypu_params.schema import LazySchema, Schema

KIND: Final = "drainage_part"
MAJOR: Final = 1
SCHEMA_ID: Final = f"coypu/{KIND}/{MAJOR}"
DITCH: Final = "ditch"
CHANNEL: Final = "channel"
PIPE: Final = "pipe"
DRAIN: Final = "drain"
MANHOLE: Final = "manhole"
INLET: Final = "inlet"
SOAKAWAY: Final = "soakaway"
OUTFALL: Final = "outfall"
FORMS: Final = (DITCH, CHANNEL, PIPE, DRAIN, MANHOLE, INLET, SOAKAWAY, OUTFALL)
MODES: Final = ("heavy_rail", "light_rail_tram", "trolleybus", "road_service")
MAX_PARAMETERS: Final = 32

_BURIED: Final = ("inner_diameter_m", "wall_m", "trench_width_m", "bed_m", "surround_m")
_SHAFT: Final = ("wall_m", "base_m", "sump_m", "cover_m")
REQUIRED: Final[Mapping[str, tuple[str, ...]]] = {
    DITCH: ("bottom_width_m", "depth_m", "slope_left", "slope_right"),
    CHANNEL: ("inner_width_m", "inner_depth_m", "wall_m", "base_m"),
    PIPE: _BURIED,
    DRAIN: _BURIED,
    MANHOLE: _SHAFT,
    INLET: _SHAFT,
    SOAKAWAY: ("length_m", "width_m", "depth_m", "porosity"),
    OUTFALL: (),
}
"""The parameters each form needs, all of them."""
PLAN_ROUND: Final = ("inner_diameter_m",)
PLAN_BOX: Final = ("inner_width_m", "inner_length_m")
HEADWALL: Final = ("headwall_width_m", "headwall_height_m", "headwall_thickness_m")
OPTIONAL: Final[Mapping[str, tuple[str, ...]]] = {
    DITCH: ("lining_m",),
    CHANNEL: ("cover_m",),
    PIPE: (),
    DRAIN: ("filter_top_m",),
    MANHOLE: (*PLAN_ROUND, *PLAN_BOX),
    INLET: (*PLAN_ROUND, *PLAN_BOX),
    SOAKAWAY: (),
    OUTFALL: HEADWALL,
}
"""The parameters a form may have besides. A manhole and an inlet have a diameter, or a width and a length; an
outfall has the three of its headwall, or none."""
MAY_BE_ZERO: Final = frozenset(
    {"bottom_width_m", "lining_m", "cover_m", "bed_m", "surround_m", "filter_top_m", "sump_m"}
)
"""Zero leaves the part out: a ditch to a point, no lining, no cover, no bed, no surround, no sump."""

DRAINAGE_PART_SCHEMA_1: Final[Mapping[str, Any]] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "coypu/drainage_part/1: a built part of a drainage network",
    "type": "object",
    "required": ["schema", "name", "form", "parameters"],
    "additionalProperties": False,
    "properties": {
        "schema": {"const": SCHEMA_ID},
        "name": {"type": "string", "pattern": "^[a-z_][a-z0-9_]{0,63}$"},
        "title": {"type": "string", "maxLength": 200},
        "description": {"type": "string", "maxLength": 400},
        "form": {"enum": list(FORMS)},
        "modes": {"type": "array", "items": {"enum": list(MODES)}, "uniqueItems": True},
        "material": {"type": "string", "pattern": "^[a-z_][a-z0-9_]{0,63}$"},
        "parameters": {
            "type": "object",
            "maxProperties": MAX_PARAMETERS,
            "propertyNames": {"pattern": "^[a-z_][a-z0-9_]{0,63}$"},
            "additionalProperties": {"type": "number"},
        },
        "sources": SOURCES_SCHEMA,
    },
}


def registry() -> Schema:
    """A schema registry that knows `coypu/drainage_part/1`."""
    schema = Schema()
    schema.register(KIND, MAJOR, DRAINAGE_PART_SCHEMA_1)
    return schema


REGISTRY: Final = LazySchema(registry)
