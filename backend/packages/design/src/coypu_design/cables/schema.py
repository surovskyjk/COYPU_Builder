"""The schema `coypu/cable_route/1`: the type of a cable route's piece (T-282, contract 1), registered with
the params package (ADR 0016).

A type is a `form` with its parameters, SI numbers in metres. `REQUIRED` names the parameters of each form and
`route_type.load_route_type` checks them. `sources` says where each value comes from (ADR 0030): a key is a
parameter's name.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Final

from coypu_design.sources import SOURCES_SCHEMA
from coypu_params.schema import LazySchema, Schema

KIND: Final = "cable_route"
MAJOR: Final = 1
SCHEMA_ID: Final = f"coypu/{KIND}/{MAJOR}"
TRENCH: Final = "trench"
DUCT: Final = "duct"
TROUGH: Final = "trough"
UNDER_TRACK: Final = "under_track"
AERIAL: Final = "aerial"
FORMS: Final = (TRENCH, DUCT, TROUGH, UNDER_TRACK, AERIAL)
MAX_PARAMETERS: Final = 32

REQUIRED: Final[Mapping[str, tuple[str, ...]]] = {
    TRENCH: ("width_m", "depth_m", "bed_m", "sand_cover_m", "tile_m", "tape_depth_m", "spacing_m"),
    DUCT: (
        "width_m",
        "depth_m",
        "bed_m",
        "sand_cover_m",
        "tape_depth_m",
        "pipes",
        "pipe_diameter_m",
        "spacing_m",
    ),
    TROUGH: ("width_m", "depth_m", "wall_m", "lid_m", "spacing_m"),
    UNDER_TRACK: ("sleeper_depth_m", "depth_m", "pipes", "pipe_diameter_m", "spacing_m"),
    AERIAL: ("height_m", "pole_spacing_m", "spacing_m"),
}
"""The parameters each form needs, all of them. A form takes no other."""
MAY_BE_ZERO: Final = frozenset({"tile_m", "tape_depth_m", "sand_cover_m", "bed_m"})
"""Zero leaves the part out: no tiles, no tape, no sand above the cables or below them."""

CABLE_ROUTE_SCHEMA_1: Final[Mapping[str, Any]] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "coypu/cable_route/1: the type of a cable route's piece",
    "type": "object",
    "required": ["schema", "name", "form", "parameters"],
    "additionalProperties": False,
    "properties": {
        "schema": {"const": SCHEMA_ID},
        "name": {"type": "string", "pattern": "^[a-z_][a-z0-9_]{0,63}$"},
        "description": {"type": "string", "maxLength": 400},
        "form": {"enum": list(FORMS)},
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
    """A schema registry that knows `coypu/cable_route/1`."""
    schema = Schema()
    schema.register(KIND, MAJOR, CABLE_ROUTE_SCHEMA_1)
    return schema


REGISTRY: Final = LazySchema(registry)
