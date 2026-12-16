"""The schema `coypu/pricelist/1` (ADR 0027 §5, ADR 0016 §2): a list of unit prices, its adjustments and its
status rules.

The JSON Schema is held here as data, so the package reads no file; `pricelist_1.schema.json` beside this
module is the same schema as a document, and a test keeps the two equal. An item's `match` is T-210's, the
schema of a WBS rule's match. The schema checks the shape. The loader, `pricelist.load_pricelist`, checks the
rest, each refusal with its own key and line: a unit price that is not a decimal text, a currency that is not
three upper-case letters, a duplicate code, a match without a quantity, a unit of the wrong dimension, and a
status rule that names no item. So the schema leaves `unit_price`, `percent` and `currency` loose, for the
loader to refuse them by key.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Final

from coypu_design.wbs.schema import STATUSES, WBS_SCHEMA_1
from coypu_params.schema import Schema

KIND: Final = "pricelist"
MAJOR: Final = 1
MAX_ITEMS: Final = 4096
MAX_ADJUSTMENTS: Final = 64
MAX_NAME_CHARS: Final = 200
MAX_CODE_CHARS: Final = 64
MIN_DECIMALS: Final = 0
MAX_DECIMALS: Final = 4
DEFAULT_DECIMALS: Final = 2
UNITS: Final = ("m", "m2", "m3", "t", "pcs")
"""The units a price item may take (contract 1), each the unit of one record dimension."""
APPLIES_TO: Final = ("subtotal", "running")
"""What an adjustment's percent is taken of: the priced lines, or the lines and the adjustments before it."""
PRICE: Final = "price"
SKIP: Final = "skip"
ITEM: Final = "item"
RULE_ACTIONS: Final = (PRICE, SKIP)
"""A status rule written as a word; the third form is a mapping `{item: <code>}`."""

PRICELIST_SCHEMA_1: Final[Mapping[str, Any]] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "coypu/pricelist/1: a price list",
    "type": "object",
    "required": ["schema", "name", "currency", "items"],
    "additionalProperties": False,
    "properties": {
        "schema": {"const": "coypu/pricelist/1"},
        "name": {"type": "string", "minLength": 1, "maxLength": 80},
        "description": {"type": "string", "maxLength": 400},
        "currency": {"type": "string", "minLength": 1, "maxLength": 16},
        "decimals": {"type": "integer", "minimum": MIN_DECIMALS, "maximum": MAX_DECIMALS},
        "items": {"type": "array", "maxItems": MAX_ITEMS, "items": {"$ref": "#/$defs/item"}},
        "adjustments": {
            "type": "array",
            "maxItems": MAX_ADJUSTMENTS,
            "items": {"$ref": "#/$defs/adjustment"},
        },
        "status_rules": {
            "type": "object",
            "propertyNames": {"enum": list(STATUSES)},
            "additionalProperties": {
                "oneOf": [
                    {"enum": list(RULE_ACTIONS)},
                    {
                        "type": "object",
                        "required": [ITEM],
                        "additionalProperties": False,
                        "properties": {ITEM: {"$ref": "#/$defs/code"}},
                    },
                ]
            },
        },
    },
    "$defs": {
        "code": {"type": "string", "minLength": 1, "maxLength": MAX_CODE_CHARS},
        "name": {"type": "string", "minLength": 1, "maxLength": MAX_NAME_CHARS},
        "decimal": {"type": ["string", "number"]},
        "item": {
            "type": "object",
            "required": ["code", "name", "unit", "unit_price", "match"],
            "additionalProperties": False,
            "properties": {
                "code": {"$ref": "#/$defs/code"},
                "name": {"$ref": "#/$defs/name"},
                "unit": {"enum": list(UNITS)},
                "unit_price": {"$ref": "#/$defs/decimal"},
                "match": {"$ref": "#/$defs/match"},
            },
        },
        "adjustment": {
            "type": "object",
            "required": ["code", "name", "percent", "applies_to"],
            "additionalProperties": False,
            "properties": {
                "code": {"$ref": "#/$defs/code"},
                "name": {"$ref": "#/$defs/name"},
                "percent": {"$ref": "#/$defs/decimal"},
                "applies_to": {"enum": list(APPLIES_TO)},
            },
        },
        "match": WBS_SCHEMA_1["$defs"]["match"],
    },
}
"""The JSON Schema of `coypu/pricelist/1`. `pricelist_1.schema.json` holds the same document."""


def registry() -> Schema:
    """A schema registry that knows `coypu/pricelist/1`."""
    schema = Schema()
    schema.register(KIND, MAJOR, PRICELIST_SCHEMA_1)
    return schema
