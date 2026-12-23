"""The schema `coypu/material/1` (T-278): a material of a colour, its response to light, and up to three
images.

An image is named by `texture:<sha256>`, the blob the project keeps it under. A pack's file names it by its
file, relative to the pack's file, and the import replaces the name. `size_m` is the length in metres one
image covers. `mapping` says how the images lie on a surface: `world` projects them along the three axes of
the project, `surface` lays them along a corridor's stations and offsets, `item` projects them in the item's
own frame.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Final

from coypu_params.schema import Schema

KIND: Final = "material"
MAJOR: Final = 1
MAPPINGS: Final = ("world", "surface", "item")
ROLES: Final = ("colour", "normal", "roughness")
"""An image's part in a material, in the order the files list them."""
MAX_NAME_CHARS: Final = 80
MAX_LICENCE_CHARS: Final = 80
MAX_SOURCE_CHARS: Final = 400
MIN_SIZE_M: Final = 0.01
MAX_SIZE_M: Final = 1000.0
MAX_GLOW: Final = 16.0
REFERENCE: Final = "texture:"

SURFACE_NAMES: Final = (
    "ballast",
    "sleeper",
    "rail",
    "asphalt",
    "grass",
    "gravel",
    "concrete",
    "steel",
    "wood",
    "galvanised",
    "cast_iron",
    "bark",
    "foliage",
    "top",
    "slope",
    "berm",
    "ditch",
    "formation",
    "structure",
)
"""The names offered in "Use for". The track draws `ballast`, `sleeper` and `rail`, the roads `asphalt`, the
structures `structure`, else `concrete`. A corridor's surface is drawn by its own code (`top`, `slope`,
`berm`, `ditch`), else as `grass`, its `formation` as `gravel`. The rest are the items' materials. Any other
name of an item's or a model's material works too."""

_LINE: Final = r"^[^\x00-\x1f\x7f]*$"
_UNIT: Final[Mapping[str, Any]] = {"type": "number", "minimum": 0, "maximum": 1}
_IMAGE: Final[Mapping[str, Any]] = {"type": "string", "minLength": 1, "maxLength": 200, "pattern": _LINE}

MATERIAL_SCHEMA_1: Final[Mapping[str, Any]] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "coypu/material/1: a material with images",
    "type": "object",
    "required": ["schema", "name", "licence", "source"],
    "additionalProperties": False,
    "properties": {
        "schema": {"const": "coypu/material/1"},
        "name": {"type": "string", "minLength": 1, "maxLength": MAX_NAME_CHARS, "pattern": _LINE},
        "base_colour": {"type": "array", "minItems": 3, "maxItems": 3, "items": _UNIT},
        "roughness": _UNIT,
        "metallic": _UNIT,
        "opacity": _UNIT,
        "glow": {"type": "number", "minimum": 0, "maximum": MAX_GLOW},
        "images": {
            "type": "object",
            "additionalProperties": False,
            "properties": {role: _IMAGE for role in ROLES},
        },
        "size_m": {"type": "number", "minimum": MIN_SIZE_M, "maximum": MAX_SIZE_M},
        "mapping": {"enum": list(MAPPINGS)},
        "licence": {"type": "string", "minLength": 1, "maxLength": MAX_LICENCE_CHARS, "pattern": _LINE},
        "source": {"type": "string", "minLength": 1, "maxLength": MAX_SOURCE_CHARS, "pattern": _LINE},
    },
}


def registry() -> Schema:
    """A schema registry that knows `coypu/material/1`."""
    schema = Schema()
    schema.register(KIND, MAJOR, MATERIAL_SCHEMA_1)
    return schema
