"""Regenerate the IFC 4.3 product table of io-ifc from ifcopenshell's schema (ADR 0024 §3, T-222).

Run from backend/: `uv run --no-sync python ../tools/make_ifc_tables.py`. The table lists every concrete
subtype of IfcProduct of IFC4X3_ADD2, with its PredefinedType enumeration, or null when the class has no
PredefinedType. The output is committed, so overrides validate without ifcopenshell. This tool is the only
writer of it, and its output is byte-stable: a second run writes the same bytes.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import ifcopenshell.ifcopenshell_wrapper as wrapper

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = "IFC4X3_ADD2"
OUTPUT = ROOT / "backend" / "packages" / "io-ifc" / "src" / "coypu_io_ifc" / "data" / "ifc4x3_products.json"


def _subtypes(declaration: object) -> list[object]:
    found: list[object] = []
    for child in declaration.subtypes():  # type: ignore[attr-defined]
        found.append(child)
        found.extend(_subtypes(child))
    return found


def _enumeration(declaration: object) -> list[str] | None:
    for attribute in declaration.all_attributes():  # type: ignore[attr-defined]
        if attribute.name() != "PredefinedType":
            continue
        kind = attribute.type_of_attribute()
        declared = kind.declared_type() if hasattr(kind, "declared_type") else kind
        if not hasattr(declared, "enumeration_items"):
            return None
        return sorted(declared.enumeration_items())
    return None


def build() -> dict[str, object]:
    schema = wrapper.schema_by_name(SCHEMA)
    product = schema.declaration_by_name("IfcProduct")
    classes = {
        item.name(): _enumeration(item)
        for item in _subtypes(product)
        if not item.is_abstract()  # type: ignore[attr-defined]
    }
    return {"schema": SCHEMA, "products": dict(sorted(classes.items()))}


def main() -> int:
    text = json.dumps(build(), indent=2, sort_keys=True) + "\n"
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_bytes(text.encode("utf-8"))
    print(f"wrote {OUTPUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
