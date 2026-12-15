"""The IFC 4.3 product classes and their predefined types (ADR 0024 §3, T-222 contract 4).

The table is `data/ifc4x3_products.json`, generated from ifcopenshell by `tools/make_ifc_tables.py` and
committed, so an override is checked against the schema with no ifcopenshell installed. A class maps to its
PredefinedType enumeration, or to None when the class has no PredefinedType attribute."""

from __future__ import annotations

import json
from collections.abc import Mapping
from functools import lru_cache
from importlib import resources
from typing import Final

from coypu_io_ifc.errors import refuse

SCHEMA: Final = "IFC4X3_ADD2"
_RESOURCE: Final = "ifc4x3_products.json"


@lru_cache(maxsize=1)
def _products() -> Mapping[str, tuple[str, ...] | None]:
    text = resources.files("coypu_io_ifc").joinpath("data", _RESOURCE).read_text(encoding="utf-8")
    raw = json.loads(text)
    if raw.get("schema") != SCHEMA:
        raise refuse("ifc.table_schema", found=raw.get("schema"), expected=SCHEMA)
    return {name: None if types is None else tuple(types) for name, types in raw["products"].items()}


def is_product_class(ifc_class: str) -> bool:
    """Whether `ifc_class` is a concrete subtype of IfcProduct of the schema."""
    return ifc_class in _products()


def predefined_types(ifc_class: str) -> tuple[str, ...] | None:
    """The PredefinedType enumeration of a product class, or None when the class has none.

    Raises KeyError for a class that is not a product class.
    """
    return _products()[ifc_class]


def accepts_type(ifc_class: str, predefined_type: str) -> bool:
    """Whether `predefined_type` is an item of the class's enumeration."""
    types = _products().get(ifc_class)
    return types is not None and predefined_type in types


def product_classes() -> tuple[str, ...]:
    """Every product class of the table, sorted."""
    return tuple(sorted(_products()))
