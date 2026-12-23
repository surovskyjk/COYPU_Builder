"""The schema `coypu/wbs/1` (ADR 0027 §6, ADR 0016 §2): a work breakdown structure template.

A template is a tree of nodes, `{code, name, children}`, and rules, `{match, wbs}`. A rule's `match` uses the
same keys as a price item's (`wbs.match.Match`). The JSON Schema is held here as data, so the package reads no
file; `wbs_1.schema.json` beside this module is the same schema as a document, and a test keeps the two equal.
The schema checks the shape. `template.load_template` checks the rest: the codes' uniqueness and nesting, each
rule's target, and that no rule names a quantity.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Final

from coypu_design.rules.schema import MODES
from coypu_params.schema import Schema

KIND: Final = "wbs"
MAJOR: Final = 1
CODE_PATTERN: Final = r"^[A-Za-z0-9][A-Za-z0-9._-]{0,31}$"
"""A node code: one to 32 characters, starting with a letter or digit (contract 1)."""
MAX_NODES: Final = 4096
MAX_RULES: Final = 4096
MAX_NAME_CHARS: Final = 200
STRUCTURE_KINDS: Final = ("bridge", "tunnel", "culvert", "wall")
"""The structure kinds a `structure_kind` match may name (ADR 0027 §2)."""
STATUSES: Final = ("existing", "new", "modified", "to_be_removed")
"""The statuses a `status` match may name (ADR 0014 §5)."""
MATCH_KEYS: Final = (
    "kind",
    "item",
    "ifc_class",
    "mode",
    "status",
    "structure_kind",
    "track_type",
    "quantity",
)
"""The keys of a `match`, in their documented order (contract 2)."""

_STRING_OR_LIST: Final[Mapping[str, Any]] = {
    "oneOf": [
        {"type": "string", "minLength": 1, "maxLength": 120},
        {
            "type": "array",
            "minItems": 1,
            "maxItems": 16,
            "uniqueItems": True,
            "items": {"type": "string", "minLength": 1, "maxLength": 120},
        },
    ]
}

WBS_SCHEMA_1: Final[Mapping[str, Any]] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "coypu/wbs/1: a work breakdown structure template",
    "type": "object",
    "required": ["schema", "name", "nodes"],
    "additionalProperties": False,
    "properties": {
        "schema": {"const": "coypu/wbs/1"},
        "name": {"type": "string", "minLength": 1, "maxLength": 80},
        "nodes": {
            "type": "array",
            "minItems": 1,
            "maxItems": MAX_NODES,
            "items": {"$ref": "#/$defs/node"},
        },
        "rules": {
            "type": "array",
            "maxItems": MAX_RULES,
            "items": {
                "type": "object",
                "required": ["match", "wbs"],
                "additionalProperties": False,
                "properties": {
                    "match": {"$ref": "#/$defs/match"},
                    "wbs": {"$ref": "#/$defs/code"},
                },
            },
        },
    },
    "$defs": {
        "code": {"type": "string", "pattern": CODE_PATTERN},
        "node": {
            "type": "object",
            "required": ["code", "name"],
            "additionalProperties": False,
            "properties": {
                "code": {"$ref": "#/$defs/code"},
                "name": {"type": "string", "minLength": 1, "maxLength": MAX_NAME_CHARS},
                "children": {"type": "array", "items": {"$ref": "#/$defs/node"}},
            },
        },
        "match": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "kind": _STRING_OR_LIST,
                "item": {"type": "string", "minLength": 1, "maxLength": 120},
                "ifc_class": {"type": "string", "minLength": 1, "maxLength": 120},
                "mode": {
                    "oneOf": [
                        {"enum": list(MODES)},
                        {
                            "type": "array",
                            "minItems": 1,
                            "maxItems": len(MODES),
                            "uniqueItems": True,
                            "items": {"enum": list(MODES)},
                        },
                    ]
                },
                "status": {
                    "oneOf": [
                        {"enum": list(STATUSES)},
                        {
                            "type": "array",
                            "minItems": 1,
                            "maxItems": len(STATUSES),
                            "uniqueItems": True,
                            "items": {"enum": list(STATUSES)},
                        },
                    ]
                },
                "structure_kind": {"enum": list(STRUCTURE_KINDS)},
                "track_type": {"type": "string", "minLength": 1, "maxLength": 120},
                "quantity": {"type": "string", "minLength": 1, "maxLength": 120},
            },
        },
    },
}
"""The JSON Schema of `coypu/wbs/1`. `wbs_1.schema.json` holds the same document."""


def registry() -> Schema:
    """A schema registry that knows `coypu/wbs/1`."""
    schema = Schema()
    schema.register(KIND, MAJOR, WBS_SCHEMA_1)
    return schema
