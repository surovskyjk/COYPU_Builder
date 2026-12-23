"""The `sheet/1` and `drawing_style/1` definitions (ADR 0016, ADR 0023 §2; contracts A6 and A7).

The loaders take text and open no file: the caller reads the bytes (the built-in catalogue is read by
`io-drawings`). Every refusal is a `DrawingDefinitionError`, a `DefinitionError` with its line and column
and a message key of `message_keys`. A project embeds a definition by the SHA-256 of its bytes, which
`DrawingDefinitions` computes.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, Final

from coypu_drafting.formats import (
    BAND_ROWS,
    STATUSES,
    ChainageFormat,
    LabelToken,
    NumberFormats,
    date_parts,
    parse_label,
)
from coypu_drafting.message_keys import MESSAGES
from coypu_drafting.model import (
    JUSTIFY,
    DrawingIssue,
    HatchFamily,
    HatchPattern,
    Layer,
    Linetype,
    Pen,
    SymbolPath,
    SymbolShape,
    TextRole,
    snap_height,
    snap_width,
)
from coypu_kernel.messages import MessageError, render
from coypu_params.errors import DefinitionError
from coypu_params.loader import Definition, load, locate
from coypu_params.schema import LazySchema, Schema

SHEET_KIND: Final = "sheet"
STYLE_KIND: Final = "drawing_style"
MAJOR: Final = 1
A_SIZES: Final[Mapping[str, tuple[float, float]]] = {
    "A0": (841.0, 1189.0),
    "A1": (594.0, 841.0),
    "A2": (420.0, 594.0),
    "A3": (297.0, 420.0),
    "A4": (210.0, 297.0),
    # T-258: the extended sizes of ISO 5457, short side by long side
    "A3x3": (420.0, 891.0),
    "A3x4": (420.0, 1189.0),
    "A4x3": (297.0, 630.0),
    "A4x4": (297.0, 841.0),
    "A4x5": (297.0, 1051.0),
}
DERIVED_FIELDS: Final = (
    "project.name",
    "set.name",
    "sheet.number",
    "sheet.title",
    "sheet.scale",
    "sheet.index",
    "sheet.count",
    "sheet.revision",
    "sheet.date",
    "variant.name",
    "stage.name",
    # T-258: the sheet's place in its set as "index/count", and the style's language
    "sheet.of",
    "sheet.language",
)
FURNITURE: Final = ("centring_marks", "grid_reference", "trimming_marks", "fold_marks", "untrimmed")
"""The items of a template's `furniture` block (T-258, ISO 5457), each on or off."""
ZONE_MM: Final = 50.0
"""The length of a grid-reference zone (ISO 5457)."""
DASH_MULTIPLES: Final[Mapping[str, tuple[float, ...]]] = {
    "dashed": (12.0, -3.0),
    "dotted": (0.5, -3.0),
    "dash_dot": (24.0, -3.0, 0.5, -3.0),
}
"""The dash and gap lengths of ISO 128-20 as multiples of the line width d: a dash of 12 d and a gap of 3 d, a
dot of at most 0.5 d, a long dash of 24 d. A style's `per_width` line types give their own."""
REQUIRED_LAYERS: Final = ("frame", "title_block", "legend", "annotation")
REVISION_COLUMNS: Final = ("rev", "date", "description", "by")
MARKERS: Final = ("none", "tick", "cross")
TERMINATORS: Final = ("arrow", "tick", "dot")
EPSILON: Final = 1e-9

_NAME: Final = "^[a-z][a-z0-9_]*$"
_FIELD: Final = "^[a-z][a-z0-9_.]*$"
_LABEL_KEY: Final = "^[a-z][a-z0-9_.]*$"
_SYMBOL_NAME: Final = "^[a-z][a-z0-9_]*(\\.[a-z][a-z0-9_]*)*$"
"""A symbol's name: dotted words, such as `schematic.turnout` (T-218 B)."""
_COLOUR: Final = "^#[0-9a-fA-F]{6}$"
TABLE_REST: Final = "*"
"""In `cross_section.table_codes`, every code the list does not name, as T-218 A's table took them."""
DEFAULT_TABLE_CODES: Final = ("track_axis", "formation_edge", "ditch_bottom", "daylight")
"""The codes a cross-section's point table lists where the style does not say (T-253): each track's axis, the
formation edges, the ditch bottoms and the daylight points, in priority order. `track_axis` and
`ditch_bottom` name points that have no code of their own (`views/cross_section.py`)."""
_TABLE_CODE: Final = "^(\\*|[a-z][a-z0-9_]{0,31})$"
_MM: Final = {"type": "number", "minimum": 0}
_POSITIVE: Final = {"type": "number", "exclusiveMinimum": 0}
_POINT: Final = {"type": "array", "minItems": 2, "maxItems": 2, "items": {"type": "number"}}
_RECT: Final = {
    "type": "object",
    "required": ["x_mm", "y_mm", "w_mm", "h_mm"],
    "additionalProperties": False,
    "properties": {"x_mm": _MM, "y_mm": _MM, "w_mm": _POSITIVE, "h_mm": _POSITIVE},
}
_DASHES: Final = {
    "type": "array",
    "minItems": 1,
    "maxItems": 20,
    "items": {"type": "number", "not": {"const": 0}},
}

SHEET_SCHEMA_1: Final[Mapping[str, Any]] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "coypu/sheet/1: a sheet template",
    "type": "object",
    "required": ["schema", "name", "paper", "margins_mm", "frame", "title_block", "revision_table", "fields"],
    "additionalProperties": False,
    "properties": {
        "schema": {"const": "coypu/sheet/1"},
        "name": {"type": "string", "minLength": 1, "maxLength": 80},
        "paper": {
            "oneOf": [
                {
                    "type": "object",
                    "required": ["size", "orientation"],
                    "additionalProperties": False,
                    "properties": {
                        "size": {"enum": list(A_SIZES)},
                        "orientation": {"enum": ["landscape", "portrait"]},
                    },
                },
                {
                    "type": "object",
                    "required": ["width_mm", "height_mm"],
                    "additionalProperties": False,
                    "properties": {
                        "width_mm": {"type": "number", "minimum": 50, "maximum": 5000},
                        "height_mm": {"type": "number", "minimum": 50, "maximum": 5000},
                    },
                },
            ]
        },
        "margins_mm": {
            "type": "object",
            "required": ["left", "right", "top", "bottom"],
            "additionalProperties": False,
            "properties": {side: _MM for side in ("left", "right", "top", "bottom")},
        },
        "frame": {
            "type": "object",
            "required": ["pen"],
            "additionalProperties": False,
            "properties": {"pen": {"type": "string", "pattern": _NAME}},
        },
        "title_block": {
            "type": "object",
            "required": ["cells"],
            "additionalProperties": False,
            "properties": {
                "cells": {
                    "type": "array",
                    "maxItems": 200,
                    "items": {
                        "type": "object",
                        "required": ["x_mm", "y_mm", "w_mm", "h_mm", "role", "justify"],
                        "additionalProperties": False,
                        "oneOf": [{"required": ["field"]}, {"required": ["text"]}],
                        "properties": {
                            "x_mm": _MM,
                            "y_mm": _MM,
                            "w_mm": _POSITIVE,
                            "h_mm": _POSITIVE,
                            "field": {"type": "string", "pattern": _FIELD},
                            "text": {"type": "string", "maxLength": 200},
                            "role": {"type": "string", "pattern": _NAME},
                            "justify": {"enum": list(JUSTIFY)},
                        },
                    },
                }
            },
        },
        "revision_table": {
            "type": "object",
            "required": ["position", "columns", "row_height_mm", "max_rows"],
            "additionalProperties": False,
            "properties": {
                "position": {
                    "type": "object",
                    "required": ["x_mm", "y_mm"],
                    "additionalProperties": False,
                    "properties": {"x_mm": _MM, "y_mm": _MM},
                },
                "columns": {
                    "type": "array",
                    "minItems": 4,
                    "maxItems": 4,
                    "uniqueItems": True,
                    "items": {
                        "type": "object",
                        "required": ["name", "width_mm"],
                        "additionalProperties": False,
                        "properties": {
                            "name": {"enum": list(REVISION_COLUMNS)},
                            "width_mm": _POSITIVE,
                        },
                    },
                },
                "row_height_mm": _POSITIVE,
                "max_rows": {"type": "integer", "minimum": 1, "maximum": 50},
            },
        },
        "fields": {
            "type": "object",
            "propertyNames": {"pattern": _FIELD},
            "additionalProperties": {
                "type": "object",
                "required": ["label", "source"],
                "additionalProperties": False,
                "properties": {
                    "label": {"type": "string", "maxLength": 80},
                    "source": {"enum": ["derived", "user"]},
                    "max_chars": {"type": "integer", "minimum": 1, "maximum": 400},
                    "required": {"type": "boolean"},
                },
            },
        },
        "slots": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "north_arrow": {
                    "type": "object",
                    "required": ["x_mm", "y_mm", "size_mm"],
                    "additionalProperties": False,
                    "properties": {"x_mm": _MM, "y_mm": _MM, "size_mm": _POSITIVE},
                },
                "scale_bar": {
                    "type": "object",
                    "required": ["x_mm", "y_mm", "w_mm"],
                    "additionalProperties": False,
                    "properties": {"x_mm": _MM, "y_mm": _MM, "w_mm": _POSITIVE},
                },
                # T-258: the text space beside the title block (ISO 9431)
                "legend": _RECT,
                "notes": _RECT,
            },
        },
        # T-258: the sheet furniture of ISO 5457
        "furniture": {
            "type": "object",
            "additionalProperties": False,
            "properties": {item: {"type": "boolean"} for item in FURNITURE},
        },
        "drawing_area": {
            "type": "object",
            "required": ["x_mm", "y_mm", "w_mm", "h_mm"],
            "additionalProperties": False,
            "properties": {"x_mm": _MM, "y_mm": _MM, "w_mm": _POSITIVE, "h_mm": _POSITIVE},
        },
    },
}

_LINETYPE_NAME: Final = {"type": ["string", "null"], "pattern": _NAME}
STYLE_SCHEMA_1: Final[Mapping[str, Any]] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "coypu/drawing_style/1: a drawing style",
    "type": "object",
    "required": [
        "schema",
        "name",
        "pens",
        "linetypes",
        "layers",
        "text_roles",
        "hatches",
        "symbols",
        "number_formats",
        "labels",
        "statuses",
        "dimension",
    ],
    "additionalProperties": False,
    "properties": {
        "schema": {"const": "coypu/drawing_style/1"},
        "name": {"type": "string", "minLength": 1, "maxLength": 80},
        "pens": {
            "type": "object",
            "propertyNames": {"pattern": _NAME},
            "additionalProperties": {
                "type": "object",
                "required": ["width_mm", "colour"],
                "additionalProperties": False,
                "properties": {
                    "width_mm": {"type": "number", "exclusiveMinimum": 0, "maximum": 10},
                    "colour": {"type": "string", "pattern": _COLOUR},
                    "linetype": _LINETYPE_NAME,
                    "cap": {"enum": ["butt", "round", "square"]},
                    "join": {"enum": ["miter", "round", "bevel"]},
                },
            },
        },
        "linetypes": {
            "type": "object",
            "propertyNames": {"pattern": _NAME},
            "additionalProperties": {
                "oneOf": [
                    _DASHES,
                    {
                        "type": "object",
                        "required": ["per_width"],
                        "additionalProperties": False,
                        "properties": {"per_width": _DASHES},
                    },
                ]
            },
        },
        "layers": {
            "type": "array",
            "minItems": 1,
            "maxItems": 200,
            "items": {
                "type": "object",
                "required": ["name", "pen"],
                "additionalProperties": False,
                "properties": {
                    "name": {"type": "string", "pattern": "^[a-z0-9_.-]{1,64}$"},
                    "pen": {"type": "string", "pattern": _NAME},
                    "protect": {"type": "boolean"},
                    "plot": {"type": "boolean"},
                    "max_n": {"type": "integer", "minimum": 1},
                    "legend": {"type": "boolean"},
                    # T-284: false keeps the hatch of a thin part on the layer (`solid_fill_below_mm`)
                    "solid_fill": {"type": "boolean"},
                },
            },
        },
        "text_roles": {
            "type": "object",
            "propertyNames": {"pattern": _NAME},
            "additionalProperties": {
                "type": "object",
                "required": ["height_mm", "min_height_mm", "face"],
                "additionalProperties": False,
                "properties": {
                    "height_mm": {"type": "number", "minimum": 1.8, "maximum": 20},
                    "min_height_mm": {"type": "number", "minimum": 1, "maximum": 10},
                    "face": {"enum": ["regular", "bold"]},
                },
            },
        },
        "hatches": {
            "type": "object",
            "propertyNames": {"pattern": _NAME},
            "additionalProperties": {
                "type": "object",
                "required": ["pen"],
                "anyOf": [{"required": ["angle_deg", "spacing_mm", "cross"]}, {"required": ["families"]}],
                "additionalProperties": False,
                "properties": {
                    "angle_deg": {"type": "number"},
                    "spacing_mm": _POSITIVE,
                    "cross": {"type": "boolean"},
                    "pen": {"type": "string", "pattern": _NAME},
                    # T-258: several families of lines, each with its angle, spacing, offset, shift and dashes
                    "families": {
                        "type": "array",
                        "minItems": 1,
                        "maxItems": 8,
                        "items": {
                            "type": "object",
                            "required": ["angle_deg", "spacing_mm"],
                            "additionalProperties": False,
                            "properties": {
                                "angle_deg": {"type": "number"},
                                "spacing_mm": _POSITIVE,
                                "offset_mm": _POINT,
                                "shift_mm": {"type": "number"},
                                "dashes": _DASHES,
                            },
                        },
                    },
                },
            },
        },
        "symbols": {
            "type": "object",
            "propertyNames": {"pattern": _SYMBOL_NAME},
            "additionalProperties": {
                "type": "object",
                "required": ["paths"],
                "additionalProperties": False,
                "properties": {
                    "paths": {
                        "type": "array",
                        "maxItems": 50,
                        "items": {
                            "type": "object",
                            "required": ["points"],
                            "additionalProperties": False,
                            "properties": {
                                "points": {"type": "array", "minItems": 2, "maxItems": 200, "items": _POINT},
                                "closed": {"type": "boolean"},
                            },
                        },
                    },
                    "circles": {
                        "type": "array",
                        "maxItems": 50,
                        "items": {
                            "type": "object",
                            "required": ["centre", "radius"],
                            "additionalProperties": False,
                            "properties": {"centre": _POINT, "radius": _POSITIVE},
                        },
                    },
                },
            },
        },
        "number_formats": {
            "type": "object",
            "required": [
                "decimal_sign",
                "chainage",
                "length_decimals",
                "height_decimals",
                "area_decimals",
                "grade_decimals",
                "radius_decimals",
                "angle_decimals",
                "date_format",
            ],
            "additionalProperties": False,
            "properties": {
                "decimal_sign": {"enum": [".", ","]},
                "chainage": {
                    "type": "object",
                    "required": ["unit", "decimals", "prefix"],
                    "additionalProperties": False,
                    "properties": {
                        "unit": {"enum": ["km", "m"]},
                        "decimals": {"type": "integer", "minimum": 0, "maximum": 6},
                        "prefix": {"type": "string", "maxLength": 20},
                    },
                },
                **{
                    f"{kind}_decimals": {"type": "integer", "minimum": 0, "maximum": 6}
                    for kind in ("length", "height", "area", "grade", "radius", "angle")
                },
                "date_format": {"type": "string", "minLength": 2, "maxLength": 40},
            },
        },
        "labels": {
            "type": "object",
            "propertyNames": {"pattern": _LABEL_KEY},
            "additionalProperties": {"type": "string", "maxLength": 400},
        },
        # T-258: the hatch of every closed path of a layer, a link code or an area code
        "hatch_by": {
            "type": "object",
            "maxProperties": 200,
            "propertyNames": {"pattern": _LABEL_KEY},
            "additionalProperties": {"type": "string", "pattern": _NAME},
        },
        # T-269: a hatched path thinner than this on paper is filled solid in its pen's colour instead
        "solid_fill_below_mm": {"type": "number", "minimum": 0, "maximum": 20},
        # T-258: the language of the style's texts, which a title block's `sheet.language` shows
        "language": {"type": "string", "minLength": 2, "maxLength": 16},
        "statuses": {
            "type": "object",
            "propertyNames": {"enum": list(STATUSES)},
            "additionalProperties": {
                "type": "object",
                "required": ["colour", "width_factor", "linetype", "marker", "marker_spacing_mm"],
                "additionalProperties": False,
                "properties": {
                    "colour": {"type": "string", "pattern": _COLOUR},
                    "width_factor": {"type": "number", "exclusiveMinimum": 0, "maximum": 10},
                    "linetype": _LINETYPE_NAME,
                    "marker": {"enum": list(MARKERS)},
                    "marker_spacing_mm": _MM,
                },
            },
        },
        "plan": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "corridor_codes": {
                    "type": "array",
                    "uniqueItems": True,
                    "maxItems": 16,
                    "items": {"type": "string", "pattern": _NAME},
                },
                "chainage": {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        "major_m": {"type": "number", "minimum": 1, "maximum": 100000},
                        "minor_m": {"type": "number", "minimum": 0.1, "maximum": 100000},
                        "major_tick_mm": {"type": "number", "exclusiveMinimum": 0, "maximum": 50},
                        "minor_tick_mm": {"type": "number", "exclusiveMinimum": 0, "maximum": 50},
                        "key_point_tick_mm": {"type": "number", "exclusiveMinimum": 0, "maximum": 50},
                    },
                },
            },
        },
        # T-253: the codes a cross-section's point table lists, in priority order.
        "cross_section": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "table_codes": {
                    "type": "array",
                    "uniqueItems": True,
                    "minItems": 1,
                    "maxItems": 64,
                    "items": {"type": "string", "pattern": _TABLE_CODE},
                    "default": list(DEFAULT_TABLE_CODES),
                },
            },
        },
        # T-217: the profile view's band rows and their heights in paper millimetres.
        "profile": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "bands": {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        row: {"type": "number", "exclusiveMinimum": 0, "maximum": 100} for row in BAND_ROWS
                    },
                },
            },
        },
        "dimension": {
            "type": "object",
            "required": [
                "terminator",
                "terminator_size_mm",
                "text_role",
                "extension_gap_mm",
                "extension_over_mm",
            ],
            "additionalProperties": False,
            "properties": {
                "terminator": {"enum": list(TERMINATORS)},
                "terminator_size_mm": _POSITIVE,
                "text_role": {"type": "string", "pattern": _NAME},
                "extension_gap_mm": _MM,
                "extension_over_mm": _MM,
                "decimals": {"type": "integer", "minimum": 0, "maximum": 6},
            },
        },
    },
}


def _registry() -> Schema:
    schema = Schema()
    schema.register(SHEET_KIND, MAJOR, SHEET_SCHEMA_1)
    schema.register(STYLE_KIND, MAJOR, STYLE_SCHEMA_1)
    return schema


_REGISTRY: Final = LazySchema(_registry)


class DrawingDefinitionError(DefinitionError):
    """A refusal of a sheet or style file, with its message key (ADR 0019) and the key's named values."""

    def __init__(self, source: str, line: int, column: int, key: str, args: Mapping[str, Any]) -> None:
        super().__init__(source, line, column, render(MESSAGES, key, args))
        self.key = key
        self.message_args = dict(args)


@dataclass(frozen=True)
class Paper:
    size: str
    width_mm: float
    height_mm: float


@dataclass(frozen=True)
class Margins:
    left: float
    right: float
    top: float
    bottom: float


@dataclass(frozen=True)
class FieldSpec:
    """A title-block field: its key, its label (the caption where the style has no `field.<key>` label), its
    source, its longest value, and whether a title block needs its value (`required`, T-258: ISO 7200's
    mandatory fields)."""

    key: str
    label: str
    source: str
    max_chars: int
    required: bool = False


@dataclass(frozen=True)
class TitleCell:
    x_mm: float
    y_mm: float
    w_mm: float
    h_mm: float
    role: str
    justify: str
    field: str | None = None
    text: str | None = None


@dataclass(frozen=True)
class RevisionColumn:
    name: str
    width_mm: float


@dataclass(frozen=True)
class RevisionTable:
    x_mm: float
    y_mm: float
    columns: tuple[RevisionColumn, ...]
    row_height_mm: float
    max_rows: int


@dataclass(frozen=True)
class Rect:
    x_mm: float
    y_mm: float
    w_mm: float
    h_mm: float


@dataclass(frozen=True)
class SheetTemplate:
    """A parsed `sheet/1` (contract A6). `frame` is the frame rectangle inside the margins."""

    name: str
    paper: Paper
    margins: Margins
    frame_pen: str
    frame: Rect
    cells: tuple[TitleCell, ...]
    revisions: RevisionTable
    fields: Mapping[str, FieldSpec]
    north_arrow: tuple[float, float, float] | None
    scale_bar: tuple[float, float, float] | None
    drawing_area: Rect
    source: str
    legend_slot: Rect | None = None
    """Where the sheet's legend goes (`slots.legend`, T-258), in the text space beside the title block."""
    notes_slot: Rect | None = None
    """Where a set's notes go (`slots.notes`, T-258)."""
    furniture: Mapping[str, bool] = field(default_factory=dict)
    """The ISO 5457 items the sheet draws (`furniture`, T-258): each of `FURNITURE`, off where not given."""

    @property
    def user_fields(self) -> tuple[str, ...]:
        return tuple(key for key, spec in sorted(self.fields.items()) if spec.source == "user")

    def has(self, item: str) -> bool:
        """Whether the furniture item `item` is on."""
        return bool(self.furniture.get(item, False))


@dataclass(frozen=True)
class LinetypeDef:
    """A line type of a style (T-258): its dashes and gaps in paper millimetres, or with `per_width` as
    multiples of the line width (ISO 128-20), which `at` turns into millimetres for one width."""

    name: str
    values: tuple[float, ...]
    per_width: bool = False

    def at(self, width_mm: float) -> Linetype:
        """The line type of a pen `width_mm` wide. A line type per width is named by its width in hundredths
        of a millimetre (`dashed-050`), so each width is its own line type in a DXF."""
        if not self.per_width:
            return Linetype(self.name, self.values)
        return Linetype(
            f"{self.name}-{round(width_mm * 100.0):03d}", tuple(value * width_mm for value in self.values)
        )


@dataclass(frozen=True)
class StatusStyle:
    """The convention of one status (ADR 0023 §5): colour, a width factor, a line type and a marker. The line
    type is the style's definition, made for the width a status pen has (T-258)."""

    name: str
    colour: str
    width_factor: float
    linetype: LinetypeDef | None
    marker: str
    marker_spacing_mm: float


@dataclass(frozen=True)
class DimensionStyle:
    """How a dimension is drawn (T-216 B, contract B14): the terminator and its size, the text role, the
    extension lines' gap from the points and their length beyond the dimension line, and the decimals of a
    measured length (3 when the style does not say)."""

    terminator: str
    terminator_size_mm: float
    text_role: str
    extension_gap_mm: float
    extension_over_mm: float
    decimals: int = 3


@dataclass(frozen=True)
class ChainageStyle:
    """The plan's chainage (T-216 B, contract B9): major ticks every `major_m` with a label, minor ticks every
    `minor_m` without, and the tick lengths across the axis in paper millimetres, a key point's included."""

    major_m: float = 100.0
    minor_m: float = 20.0
    major_tick_mm: float = 4.0
    minor_tick_mm: float = 2.0
    key_point_tick_mm: float = 3.0


DEFAULT_BAND_HEIGHTS_MM: Final[Mapping[str, float]] = {
    "stations": 22.0,
    "horizontal": 12.0,
    "cant": 12.0,
    "gradient": 12.0,
    "ground": 16.0,
    "design": 16.0,
    "difference": 16.0,
}
"""The height of each band row of a profile (T-217) where the style does not give it."""


@dataclass(frozen=True)
class ProfileStyle:
    """The profile's band rows (T-217, `profile.bands`): each row's height in paper millimetres."""

    band_heights_mm: Mapping[str, float] = field(default_factory=lambda: dict(DEFAULT_BAND_HEIGHTS_MM))


@dataclass(frozen=True)
class DrawingStyle:
    """A parsed `drawing_style/1` (contract A7): pens, layers in drawing order, text roles, hatches, symbols,
    number formats, label templates and the status conventions."""

    name: str
    pens: Mapping[str, Pen]
    linetypes: Mapping[str, Linetype]
    layers: tuple[Layer, ...]
    text_roles: Mapping[str, TextRole]
    hatches: Mapping[str, HatchPattern]
    symbols: Mapping[str, SymbolShape]
    number_formats: NumberFormats
    labels: Mapping[str, tuple[LabelToken, ...]]
    label_texts: Mapping[str, str]
    statuses: Mapping[str, StatusStyle]
    dimension: DimensionStyle
    source: str
    digest: str = field(default="")
    plan_corridor_codes: tuple[str, ...] = ()
    """The corridor point codes a plan draws by default (`plan.corridor_codes`); each has a `corridor.<code>`
    layer."""
    chainage: ChainageStyle = field(default_factory=ChainageStyle)
    """The plan's chainage ticks (`plan.chainage`); the defaults where the style does not say."""
    profile: ProfileStyle = field(default_factory=ProfileStyle)
    """The profile's band row heights (`profile.bands`, T-217); the defaults where the style does not say."""
    table_codes: tuple[str, ...] = DEFAULT_TABLE_CODES
    """The codes a cross-section's point table lists, in priority order (`cross_section.table_codes`,
    T-253); `DEFAULT_TABLE_CODES` where the style does not say."""
    linetype_defs: Mapping[str, LinetypeDef] = field(default_factory=dict)
    """The line types as the style gives them (T-258): in millimetres, or per width."""
    hatch_by: Mapping[str, str] = field(default_factory=dict)
    """The hatch of every closed path of a layer, a link code or an area code (`hatch_by`, T-258)."""
    language: str = ""
    """The language of the style's texts (`language`, T-258)."""
    unfilled_layers: frozenset[str] = frozenset()
    """The layers with `solid_fill: false` (T-284): their thin parts keep their hatch."""
    solid_fill_below_mm: float = 0.0
    """A path `hatch_by` hatches that is thinner than this on paper is filled solid in its pen's colour
    instead (`solid_fill_below_mm`, T-269); 0, where the style does not say, hatches every such path."""
    warnings: tuple[DrawingIssue, ...] = ()
    """What the loader changed (T-258): a pen width snapped to the ISO 128 series, each a keyed issue."""

    def layer(self, name: str) -> Layer:
        for layer in self.layers:
            if layer.name == name:
                return layer
        raise KeyError(name)

    def has_layer(self, name: str) -> bool:
        return any(layer.name == name for layer in self.layers)

    def linetype_for(self, name: str, width_mm: float) -> Linetype | None:
        """The line type `name` for a pen `width_mm` wide; None for a name the style does not declare."""
        found = self.linetype_defs.get(name)
        if found is None:
            given = self.linetypes.get(name)
            return given
        return found.at(width_mm)


def _fail(
    source: str, document: Any, path: tuple[str | int, ...], key: str, **args: Any
) -> DrawingDefinitionError:
    line, column = locate(document, path)
    return DrawingDefinitionError(source, line, column, key, args)


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _checked(definition: Definition, kind: str) -> dict[str, Any]:
    """The schema check, with the schema's refusal given the file's key (`sheet.schema` or
    `drawing_style.schema`)."""
    if definition.schema.kind != kind:
        line, column = locate(definition.document, ("schema",))
        raise DrawingDefinitionError(
            definition.source,
            line,
            column,
            f"{kind}.schema",
            {"detail": f"a file declares {definition.schema}, not coypu/{kind}/{MAJOR}"},
        )
    try:
        return _REGISTRY.validate(definition)
    except DefinitionError as error:
        raise DrawingDefinitionError(
            definition.source, error.line, error.column, f"{kind}.schema", {"detail": error.message}
        ) from error


def _paper(definition: Definition, data: Mapping[str, Any]) -> Paper:
    paper = data["paper"]
    if "size" in paper:
        width, height = A_SIZES[paper["size"]]
        if paper["orientation"] == "landscape":
            width, height = height, width
        return Paper(paper["size"], width, height)
    return Paper("custom", float(paper["width_mm"]), float(paper["height_mm"]))


def _template(definition: Definition, data: Mapping[str, Any]) -> SheetTemplate:
    document = definition.document
    source = definition.source
    paper = _paper(definition, data)
    margins = data["margins_mm"]
    left, right = float(margins["left"]), float(margins["right"])
    top, bottom = float(margins["top"]), float(margins["bottom"])
    frame_w = paper.width_mm - left - right
    frame_h = paper.height_mm - top - bottom
    if frame_w <= 0.0 or frame_h <= 0.0:
        raise _fail(source, document, ("margins_mm",), "sheet.paper", detail="the margins leave no frame")
    frame = Rect(left, bottom, frame_w, frame_h)
    fields: dict[str, FieldSpec] = {}
    for key, spec in data["fields"].items():
        derived = key in DERIVED_FIELDS
        if derived != (spec["source"] == "derived"):
            raise _fail(source, document, ("fields", key, "source"), "sheet.field_unknown", field=key)
        fields[key] = FieldSpec(
            key,
            spec["label"],
            spec["source"],
            int(spec.get("max_chars", 200)),
            bool(spec.get("required", False)),
        )
    cells: list[TitleCell] = []
    for index, raw in enumerate(data["title_block"]["cells"]):
        cell = TitleCell(
            x_mm=float(raw["x_mm"]),
            y_mm=float(raw["y_mm"]),
            w_mm=float(raw["w_mm"]),
            h_mm=float(raw["h_mm"]),
            role=raw["role"],
            justify=raw["justify"],
            field=raw.get("field"),
            text=raw.get("text"),
        )
        path = ("title_block", "cells", index)
        inside = (
            cell.x_mm >= frame.x_mm - EPSILON
            and cell.y_mm >= frame.y_mm - EPSILON
            and cell.x_mm + cell.w_mm <= frame.x_mm + frame.w_mm + EPSILON
            and cell.y_mm + cell.h_mm <= frame.y_mm + frame.h_mm + EPSILON
        )
        if not inside:
            raise _fail(source, document, path, "sheet.cell_outside", cell=index + 1)
        if cell.field is not None and cell.field not in fields:
            raise _fail(source, document, path + ("field",), "sheet.field_unknown", field=cell.field)
        cells.append(cell)
    for first, a in enumerate(cells):
        for second in range(first + 1, len(cells)):
            b = cells[second]
            if (
                a.x_mm < b.x_mm + b.w_mm - EPSILON
                and b.x_mm < a.x_mm + a.w_mm - EPSILON
                and a.y_mm < b.y_mm + b.h_mm - EPSILON
                and b.y_mm < a.y_mm + a.h_mm - EPSILON
            ):
                raise _fail(
                    source,
                    document,
                    ("title_block", "cells", second),
                    "sheet.overlap",
                    first=first + 1,
                    second=second + 1,
                )
    table = data["revision_table"]
    revisions = RevisionTable(
        x_mm=float(table["position"]["x_mm"]),
        y_mm=float(table["position"]["y_mm"]),
        columns=tuple(
            RevisionColumn(column["name"], float(column["width_mm"])) for column in table["columns"]
        ),
        row_height_mm=float(table["row_height_mm"]),
        max_rows=int(table["max_rows"]),
    )
    slots = data.get("slots", {})
    north = slots.get("north_arrow")
    scale = slots.get("scale_bar")
    area = data["drawing_area"]
    legend_slot = _slot(slots.get("legend"))
    notes_slot = _slot(slots.get("notes"))
    return SheetTemplate(
        name=data["name"],
        paper=paper,
        margins=Margins(left, right, top, bottom),
        frame_pen=data["frame"]["pen"],
        frame=frame,
        cells=tuple(cells),
        revisions=revisions,
        fields=fields,
        north_arrow=None
        if north is None
        else (float(north["x_mm"]), float(north["y_mm"]), float(north["size_mm"])),
        scale_bar=None
        if scale is None
        else (float(scale["x_mm"]), float(scale["y_mm"]), float(scale["w_mm"])),
        drawing_area=Rect(float(area["x_mm"]), float(area["y_mm"]), float(area["w_mm"]), float(area["h_mm"])),
        source=source,
        legend_slot=legend_slot,
        notes_slot=notes_slot,
        furniture={item: bool(value) for item, value in data.get("furniture", {}).items()},
    )


def _slot(raw: Mapping[str, Any] | None) -> Rect | None:
    if raw is None:
        return None
    return Rect(float(raw["x_mm"]), float(raw["y_mm"]), float(raw["w_mm"]), float(raw["h_mm"]))


def load_sheet_template(text: str, *, source: str) -> SheetTemplate:
    """Read a `sheet/1` from `text`. Every refusal is a `DrawingDefinitionError` (or a `DefinitionError` of
    the language's caps)."""
    definition = load(text, source=source)
    data = _checked(definition, SHEET_KIND)
    return _template(definition, data)


def _linetype_defs(data: Mapping[str, Any]) -> dict[str, LinetypeDef]:
    """The style's line types: a list is in millimetres, `{per_width: [...]}` in multiples of the width."""
    found: dict[str, LinetypeDef] = {}
    for name, raw in data["linetypes"].items():
        if isinstance(raw, Mapping):
            found[name] = LinetypeDef(name, tuple(float(v) for v in raw["per_width"]), per_width=True)
        else:
            found[name] = LinetypeDef(name, tuple(float(v) for v in raw))
    return found


def _style_pens(
    source: str, document: Any, data: Mapping[str, Any], warnings: list[DrawingIssue]
) -> tuple[dict[str, LinetypeDef], dict[str, Pen]]:
    """The pens, each width snapped to the ISO 128 series (T-258; a width off it is a warning naming the pen
    and the width used), each line type in millimetres at the pen's width."""
    defs = _linetype_defs(data)
    pens: dict[str, Pen] = {}
    for name, raw in data["pens"].items():
        given = float(raw["width_mm"])
        width = snap_width(given)
        if abs(width - given) > 1e-9:
            warnings.append(
                DrawingIssue("drawing_style.pen_width_snapped", {"pen": name, "width": given, "used": width})
            )
        linetype_name = raw.get("linetype")
        linetype = None
        if linetype_name is not None:
            if linetype_name not in defs:
                raise _fail(
                    source,
                    document,
                    ("pens", name, "linetype"),
                    "drawing_style.linetype_unknown",
                    linetype=linetype_name,
                )
            linetype = defs[linetype_name].at(width)
        pens[name] = Pen(
            name=name,
            width_mm=width,
            colour=raw["colour"],
            linetype=linetype,
            cap=raw.get("cap", "butt"),
            join=raw.get("join", "miter"),
        )
    return defs, pens


def _style_layers(
    source: str,
    document: Any,
    data: Mapping[str, Any],
    pens: Mapping[str, Pen],
    label_texts: Mapping[str, str],
) -> tuple[Layer, ...]:
    layers: list[Layer] = []
    for index, raw in enumerate(data["layers"]):
        pen = pens.get(raw["pen"])
        if pen is None:
            raise _fail(
                source, document, ("layers", index, "pen"), "drawing_style.pen_unknown", pen=raw["pen"]
            )
        layers.append(
            Layer(
                name=raw["name"],
                pen=pen,
                protect=bool(raw.get("protect", False)),
                plot=bool(raw.get("plot", True)),
                max_n=raw.get("max_n"),
                legend=bool(raw.get("legend", True)),
                label=label_texts.get(f"legend.layer.{raw['name']}", raw["name"]),
            )
        )
    names = {layer.name for layer in layers}
    for required in REQUIRED_LAYERS:
        if required not in names:
            raise _fail(source, document, ("layers",), "drawing_style.layer_unknown", layer=required)
    return tuple(layers)


def _style_hatches(
    source: str, document: Any, data: Mapping[str, Any], pens: Mapping[str, Pen]
) -> dict[str, HatchPattern]:
    """The hatch patterns: one family of an angle and a spacing (crossed when `cross`), or several families
    (T-258), each with its offset, its shift along the line and its dashes."""
    hatches: dict[str, HatchPattern] = {}
    for name, raw in data["hatches"].items():
        if raw["pen"] not in pens:
            raise _fail(
                source, document, ("hatches", name, "pen"), "drawing_style.pen_unknown", pen=raw["pen"]
            )
        families = tuple(
            HatchFamily(
                angle_deg=float(item["angle_deg"]),
                spacing_mm=float(item["spacing_mm"]),
                offset_mm=(float(item.get("offset_mm", (0, 0))[0]), float(item.get("offset_mm", (0, 0))[1])),
                shift_mm=float(item.get("shift_mm", 0.0)),
                dashes=tuple(float(value) for value in item.get("dashes", ())),
            )
            for item in raw.get("families", ())
        )
        first = families[0] if families else None
        hatches[name] = HatchPattern(
            name=name,
            angle_deg=float(raw.get("angle_deg", first.angle_deg if first else 0.0)),
            spacing_mm=float(raw.get("spacing_mm", first.spacing_mm if first else 1.0)),
            cross=bool(raw.get("cross", False)),
            pen=pens[raw["pen"]],
            families=families,
        )
    return hatches


def _hatch_by(
    source: str, document: Any, data: Mapping[str, Any], hatches: Mapping[str, HatchPattern]
) -> dict[str, str]:
    found: dict[str, str] = {}
    for key, name in data.get("hatch_by", {}).items():
        if name not in hatches:
            raise _fail(source, document, ("hatch_by", key), "drawing_style.hatch_unknown", hatch=name)
        found[key] = name
    return found


def _style_symbols(data: Mapping[str, Any]) -> dict[str, SymbolShape]:
    shapes: dict[str, SymbolShape] = {}
    for name, raw in data["symbols"].items():
        paths = tuple(
            SymbolPath(
                points=tuple((float(p[0]), float(p[1])) for p in path["points"]),
                closed=bool(path.get("closed", False)),
            )
            for path in raw.get("paths", [])
        )
        circles = tuple(
            (float(c["centre"][0]), float(c["centre"][1]), float(c["radius"])) for c in raw.get("circles", [])
        )
        shapes[name] = SymbolShape(paths=paths, circles=circles)
    return shapes


def _style_labels(
    source: str, document: Any, data: Mapping[str, Any]
) -> tuple[dict[str, tuple[LabelToken, ...]], dict[str, str]]:
    tokens: dict[str, tuple[LabelToken, ...]] = {}
    texts: dict[str, str] = {}
    for key, text in data["labels"].items():
        try:
            tokens[key] = parse_label(key, text)
        except MessageError as error:
            raise _fail(source, document, ("labels", key), error.key, **error.message_args) from error
        texts[key] = text
    return tokens, texts


def _style_statuses(
    source: str,
    document: Any,
    data: Mapping[str, Any],
    linetypes: Mapping[str, LinetypeDef],
    roles: Mapping[str, Any],
) -> dict[str, StatusStyle]:
    statuses: dict[str, StatusStyle] = {}
    for status in STATUSES:
        raw = data["statuses"].get(status)
        if raw is None:
            raise _fail(source, document, ("statuses",), "drawing_style.status_missing", status=status)
        linetype = None
        if raw["linetype"] is not None:
            if raw["linetype"] not in linetypes:
                raise _fail(
                    source,
                    document,
                    ("statuses", status, "linetype"),
                    "drawing_style.linetype_unknown",
                    linetype=raw["linetype"],
                )
            linetype = linetypes[raw["linetype"]]
        statuses[status] = StatusStyle(
            name=status,
            colour=raw["colour"],
            width_factor=float(raw["width_factor"]),
            linetype=linetype,
            marker=raw["marker"],
            marker_spacing_mm=float(raw["marker_spacing_mm"]),
        )
    return statuses


def _date_format_checked(source: str, document: Any, data: Mapping[str, Any]) -> None:
    try:
        date_parts(data["number_formats"]["date_format"])
    except MessageError as error:
        raise _fail(
            source, document, ("number_formats", "date_format"), error.key, **error.message_args
        ) from error


def _number_formats(data: Mapping[str, Any]) -> NumberFormats:
    chain = data["number_formats"]["chainage"]
    raw = data["number_formats"]
    return NumberFormats(
        decimal_sign=raw["decimal_sign"],
        chainage=ChainageFormat(chain["unit"], int(chain["decimals"]), chain["prefix"]),
        length_decimals=int(raw["length_decimals"]),
        height_decimals=int(raw["height_decimals"]),
        area_decimals=int(raw["area_decimals"]),
        grade_decimals=int(raw["grade_decimals"]),
        radius_decimals=int(raw["radius_decimals"]),
        angle_decimals=int(raw["angle_decimals"]),
        date_format=raw["date_format"],
    )


def load_drawing_style(text: str, *, source: str) -> DrawingStyle:
    """Read a `drawing_style/1` from `text`. Every refusal is a `DrawingDefinitionError` at its line and
    column."""
    definition = load(text, source=source)
    data = _checked(definition, STYLE_KIND)
    document = definition.document
    _date_format_checked(source, document, data)
    warnings: list[DrawingIssue] = []
    linetype_defs, pens = _style_pens(source, document, data, warnings)
    labels, label_texts = _style_labels(source, document, data)
    layers = _style_layers(source, document, data, pens, label_texts)
    roles = {name: _text_role(name, raw) for name, raw in data["text_roles"].items()}
    hatches = _style_hatches(source, document, data, pens)
    statuses = _style_statuses(source, document, data, linetype_defs, roles)
    corridor_codes = tuple(data.get("plan", {}).get("corridor_codes", ()))
    layer_names = {layer.name for layer in layers}
    for index, code in enumerate(corridor_codes):
        if f"corridor.{code}" not in layer_names:
            raise _fail(
                source,
                document,
                ("plan", "corridor_codes", index),
                "drawing_style.layer_unknown",
                layer=f"corridor.{code}",
            )
    dimension = data["dimension"]
    if dimension["text_role"] not in roles:
        raise _fail(
            source,
            document,
            ("dimension", "text_role"),
            "drawing_style.role_unknown",
            role=dimension["text_role"],
        )
    linetypes = {name: Linetype(name, found.values) for name, found in linetype_defs.items()}
    return DrawingStyle(
        name=data["name"],
        pens=pens,
        linetypes=linetypes,
        layers=layers,
        text_roles=roles,
        hatches=hatches,
        symbols=_style_symbols(data),
        number_formats=_number_formats(data),
        labels=labels,
        label_texts=label_texts,
        statuses=statuses,
        dimension=DimensionStyle(
            terminator=dimension["terminator"],
            terminator_size_mm=float(dimension["terminator_size_mm"]),
            text_role=dimension["text_role"],
            extension_gap_mm=float(dimension["extension_gap_mm"]),
            extension_over_mm=float(dimension["extension_over_mm"]),
            decimals=int(dimension.get("decimals", DimensionStyle.decimals)),
        ),
        source=source,
        digest=_digest(text),
        plan_corridor_codes=corridor_codes,
        chainage=_chainage_style(data.get("plan", {}).get("chainage", {})),
        profile=_profile_style(data.get("profile", {})),
        table_codes=tuple(data.get("cross_section", {}).get("table_codes", DEFAULT_TABLE_CODES)),
        linetype_defs=linetype_defs,
        hatch_by=_hatch_by(source, document, data, hatches),
        language=str(data.get("language", "")),
        unfilled_layers=frozenset(raw["name"] for raw in data["layers"] if not raw.get("solid_fill", True)),
        solid_fill_below_mm=float(data.get("solid_fill_below_mm", 0.0)),
        warnings=tuple(warnings),
    )


def _text_role(name: str, raw: Mapping[str, Any]) -> TextRole:
    """A text role with its heights snapped down to the EN ISO 3098 series (T-258)."""
    height = snap_height(float(raw["height_mm"]))
    floor = min(snap_height(float(raw["min_height_mm"])), height)
    return TextRole(name=name, height_mm=height, min_height_mm=floor, face=raw["face"])


def _profile_style(raw: Mapping[str, Any]) -> ProfileStyle:
    """The profile's band heights: each row the style gives, the default for the others (T-217)."""
    given = raw.get("bands", {})
    return ProfileStyle(
        band_heights_mm={row: float(given.get(row, DEFAULT_BAND_HEIGHTS_MM[row])) for row in BAND_ROWS}
    )


def _chainage_style(raw: Mapping[str, Any]) -> ChainageStyle:
    """The plan's chainage ticks: each member the style gives, the default for the others."""
    defaults = ChainageStyle()
    return ChainageStyle(
        **{name: float(raw.get(name, getattr(defaults, name))) for name in ChainageStyle.__dataclass_fields__}
    )


class DrawingDefinitions:
    """The sheet templates and drawing styles a composition reads, by SHA-256 of their bytes (ADR 0014 §4).

    `builtin` maps a built-in name to its hash, once `add_builtin` has read the catalogue.
    """

    def __init__(self) -> None:
        self._templates: dict[str, SheetTemplate] = {}
        self._styles: dict[str, DrawingStyle] = {}
        self.builtin: dict[str, str] = {}

    def add_template(self, text: str, *, source: str) -> str:
        digest = _digest(text)
        if digest not in self._templates:
            self._templates[digest] = load_sheet_template(text, source=source)
        return digest

    def add_style(self, text: str, *, source: str) -> str:
        digest = _digest(text)
        if digest not in self._styles:
            self._styles[digest] = load_drawing_style(text, source=source)
        return digest

    def template(self, digest: str) -> SheetTemplate:
        return self._templates[digest]

    def style(self, digest: str) -> DrawingStyle:
        return self._styles[digest]

    def add_builtin(self, name: str, text: str, *, is_style: bool) -> str:
        """Embed one built-in definition under its name; `is_style` says which kind it is."""
        digest = self.add_style(text, source=name) if is_style else self.add_template(text, source=name)
        self.builtin[name] = digest
        return digest


BUILTIN_TEMPLATES: Final[Mapping[str, str]] = {
    "a0_landscape": "sheet_a0_landscape.yaml",
    "a1_landscape": "sheet_a1_landscape.yaml",
    "a2_landscape": "sheet_a2_landscape.yaml",
    "a3_landscape": "sheet_a3_landscape.yaml",
    "a4_portrait": "sheet_a4_portrait.yaml",
    "a4_landscape": "sheet_a4_landscape.yaml",
    "a3x3_landscape": "sheet_a3x3_landscape.yaml",
}
BUILTIN_STYLES: Final[Mapping[str, str]] = {
    "neutral": "drawing_style_neutral.yaml",
    "neutral_cs": "drawing_style_neutral_cs.yaml",
}


def load_builtins(read: Callable[[str], str]) -> DrawingDefinitions:
    """Embed every built-in template and style. `read` returns the text of a catalogue file by its name."""
    definitions = DrawingDefinitions()
    for name, filename in BUILTIN_TEMPLATES.items():
        definitions.add_builtin(name, read(filename), is_style=False)
    for name, filename in BUILTIN_STYLES.items():
        definitions.add_builtin(name, read(filename), is_style=True)
    return definitions
