"""Rule packs (ADR 0021 §1): the `coypu/rules/1` schema, its loader and the example catalogue.

The catalogue's YAML files are package data. This package reads no file: the server reads them through
`importlib.resources` and hands their text to `load_pack`.
"""

from coypu_design.rules.pack import Band, RulePack, load_pack, pack_hash
from coypu_design.rules.schema import CATEGORIES, LIMITS, RULES_SCHEMA_1

CATALOGUE: str = "catalogue"
"""The folder of the example packs, beside this module."""

__all__ = [
    "CATALOGUE",
    "CATEGORIES",
    "LIMITS",
    "RULES_SCHEMA_1",
    "Band",
    "RulePack",
    "load_pack",
    "pack_hash",
]
