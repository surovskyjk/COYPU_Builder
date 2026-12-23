"""The schema `coypu/rules/1` (ADR 0021 §1, ADR 0016): a rule pack's limits per mode and speed band.

The JSON Schema is held here as data, so the package reads no file; `rules_1.schema.json` beside this module
is the same schema as a document, and a test keeps the two equal. The schema checks the shape.
`pack.load_pack` checks the rest: each limit name, each value's unit, and the order of the speed bands.

Each limit is a value with its unit, written in the definition language (`300 m`, `2 ‰`, `1:400`). A known
limit has one dimension and is read in one unit (`LIMITS`). A name prefixed `x_` is a user extension: it is
kept with any dimension, and no check reads it except `x_min_speed_kmh`, the speed the cant-excess check uses.

`sources` (T-266, ADR 0030) says where each value comes from: a key is a limit of `common` by its name, a
band's as `bands.<v_max_kmh>.<limit>`, or an outline as `gauges.<name>`.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Final

from coypu_design.sources import SOURCES_SCHEMA
from coypu_params.schema import Schema
from coypu_params.units import DIMENSIONLESS, LENGTH, Dimension

KIND: Final = "rules"
MAJOR: Final = 1
MODES: Final = ("heavy_rail", "light_rail_tram", "trolleybus", "road_service")
EXTENSION_PREFIX: Final = "x_"
MAX_BANDS: Final = 32
MAX_LIMITS: Final = 64
MAX_GAUGES: Final = 32
MAX_GAUGE_POINTS: Final = 512
MAX_V_KMH: Final = 1000

RATIO: Final = ""
"""The unit of a plain ratio (a cut slope): the value is the dimensionless number itself."""

LIMITS: Final[Mapping[str, tuple[Dimension, str]]] = {
    "radius.min": (LENGTH, "m"),
    "cant.max": (LENGTH, "mm"),
    "cant_deficiency.max": (LENGTH, "mm"),
    "cant_excess.max": (LENGTH, "mm"),
    "cant_ramp.max_gradient": (DIMENSIONLESS, "‰"),
    "gradient.max": (DIMENSIONLESS, "‰"),
    "vertical_radius.min": (LENGTH, "m"),
    "element_length.min_curve": (LENGTH, "m"),
    "element_length.min_straight": (LENGTH, "m"),
    "track_spacing.min": (LENGTH, "m"),
    "track_spacing.max_search_m": (LENGTH, "m"),
    "cut_slope.max": (DIMENSIONLESS, RATIO),
    "fill_slope.max": (DIMENSIONLESS, RATIO),
    "formation.min_width": (LENGTH, "m"),
    "drainage_gradient.min": (DIMENSIONLESS, "‰"),
    "drainage.flat_length.max": (LENGTH, "m"),
    "junction_spacing.min": (LENGTH, "m"),
    "clearance.min": (LENGTH, "m"),
    "clash.tolerance": (LENGTH, "m"),
    # the optional groups the layout rules read (T-197); no check reads them yet
    "catenary.stagger_m": (LENGTH, "m"),
    "catenary.max_offset_m": (LENGTH, "m"),
    "catenary.max_span_m": (LENGTH, "m"),
    "catenary.min_span_m": (LENGTH, "m"),
    "platform.edge_offset_m": (LENGTH, "m"),
    "platform.height_above_rail_m": (LENGTH, "m"),
    "signals.approach_distance_m": (LENGTH, "m"),
    "signals.main.approach_distance_m": (LENGTH, "m"),
    "signals.shunting.approach_distance_m": (LENGTH, "m"),
    "crossing.barrier_distance_m": (LENGTH, "m"),
    # the cable checks (T-282)
    "cables.cover.min": (LENGTH, "m"),
    "cables.under_track_cover.min": (LENGTH, "m"),
    "cables.separation.min": (LENGTH, "m"),
    "cables.track_distance.min": (LENGTH, "m"),
    "cables.foundation_distance.min": (LENGTH, "m"),
}
"""Every limit name ADR 0021 lists that holds one value, its dimension and the unit `RulePack.limit` returns
it in. A cant ramp's gradient in mm/m is a per-mil value. ADR 0021's `gauge.<name>` outlines are not
values: they are the pack's `gauges`."""

GAUGE_DEFAULT: Final = "gauge.default"
"""The name of the pack's outline (one of its `gauges`) the gauge check uses (T-203): a name, not a value."""
GAUGE_WIDENING: Final = "gauge.widening"
"""The outline's widening on a curve (T-203): an expression in `R`, the curve's radius, giving a length."""
RADIUS_NAME: Final = "R"
GAUGE_NAMES: Final = (GAUGE_DEFAULT, GAUGE_WIDENING)
"""The two entries of a limit table that are not values with one unit (`pack.load_pack` reads them apart)."""
GAUGE_NAME_PATTERN: Final = "^[a-z][a-z0-9_]{0,39}$"

_LIMIT_TABLE: Final[Mapping[str, Any]] = {
    "type": "object",
    "maxProperties": MAX_LIMITS,
    "propertyNames": {"minLength": 1, "maxLength": 64},
    "additionalProperties": {"type": "string", "minLength": 1, "maxLength": 400},
}

RULES_SCHEMA_1: Final[Mapping[str, Any]] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "coypu/rules/1: a rule pack",
    "type": "object",
    "required": ["schema", "name", "modes"],
    "additionalProperties": False,
    "properties": {
        "schema": {"const": "coypu/rules/1"},
        "name": {"type": "string", "minLength": 1, "maxLength": 80},
        "description": {"type": "string", "maxLength": 400},
        "modes": {
            "type": "array",
            "minItems": 1,
            "maxItems": len(MODES),
            "uniqueItems": True,
            "items": {"enum": list(MODES)},
        },
        "common": {"$ref": "#/$defs/limits"},
        "bands": {
            "type": "array",
            "maxItems": MAX_BANDS,
            "items": {
                "type": "object",
                "required": ["v_max_kmh", "limits"],
                "additionalProperties": False,
                "properties": {
                    "v_max_kmh": {"type": "number", "exclusiveMinimum": 0, "maximum": MAX_V_KMH},
                    "limits": {"$ref": "#/$defs/limits"},
                },
            },
        },
        "gauges": {
            "type": "object",
            "maxProperties": MAX_GAUGES,
            "propertyNames": {"pattern": "^[a-z][a-z0-9_]{0,39}$"},
            "additionalProperties": {
                "type": "array",
                "minItems": 3,
                "maxItems": MAX_GAUGE_POINTS,
                "items": {
                    "type": "array",
                    "minItems": 2,
                    "maxItems": 2,
                    "items": {"type": "number", "minimum": -100, "maximum": 100},
                },
            },
        },
        "sources": {"$ref": "#/$defs/sources"},
    },
    "$defs": {"limits": _LIMIT_TABLE, "sources": SOURCES_SCHEMA},
}
"""The JSON Schema of `coypu/rules/1`. `rules_1.schema.json` holds the same document."""


def registry() -> Schema:
    """A schema registry that knows `coypu/rules/1`."""
    schema = Schema()
    schema.register(KIND, MAJOR, RULES_SCHEMA_1)
    return schema
