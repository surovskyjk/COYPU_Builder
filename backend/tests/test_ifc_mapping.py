"""The IFC mapping and its precedence (ADR 0024 §3, T-222 acceptance 4 and the table of acceptance 8): every
table row and every starter item names a valid IFC 4.3 class; the override comes first, then the item,
then the row; a kind with no row is unmapped; the table regenerates byte for byte.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from coypu_design.placement.item import load_item
from coypu_io_ifc import mapping, schema_table

BACKEND = Path(__file__).resolve().parents[1]
CATALOGUE = BACKEND / "packages" / "design" / "src" / "coypu_design" / "placement" / "catalogue"
TABLE_TOOL = BACKEND.parent / "tools" / "make_ifc_tables.py"
TABLE = BACKEND / "packages" / "io-ifc" / "src" / "coypu_io_ifc" / "data" / "ifc4x3_products.json"


@pytest.mark.parametrize("row", mapping.MAPPING, ids=lambda row: f"{row.kind}/{row.role}")
def test_every_mapping_row_names_a_product_class_with_a_valid_type(row):
    assert schema_table.is_product_class(row.ifc_class)
    if row.predefined_type is not None:
        assert schema_table.accepts_type(row.ifc_class, row.predefined_type)


def test_every_starter_item_class_is_in_the_schema_table_with_a_valid_type():
    declared = 0
    for path in sorted(CATALOGUE.glob("*.yaml")):
        text = path.read_text(encoding="utf-8")
        if "coypu/item/" not in text:
            continue
        item = load_item(text, source=path.name)
        if item.ifc_class is None:
            continue
        declared += 1
        assert schema_table.is_product_class(item.ifc_class), path.name
        if item.ifc_predefined_type is not None:
            assert schema_table.accepts_type(item.ifc_class, item.ifc_predefined_type), path.name
    assert declared >= 10


OVERRIDE = ("IfcWall", "RETAININGWALL")
ITEM = ("IfcColumn", "COLUMN")


def test_the_override_wins_over_the_item_and_the_table():
    resolved = mapping.effective_class("retaining_wall", "wall", ITEM, OVERRIDE)
    assert resolved == ("IfcWall", "RETAININGWALL", "override")


def test_the_item_wins_over_the_table():
    resolved = mapping.effective_class("retaining_wall", "wall", ITEM, None)
    assert resolved == ("IfcColumn", "COLUMN", "item")


def test_the_table_row_is_the_last_resort():
    row = mapping.row_of("retaining_wall", "wall")
    assert row is not None
    assert mapping.effective_class("retaining_wall", "wall", None, None) == (
        row.ifc_class,
        row.predefined_type,
        "table",
    )


def test_an_item_class_does_not_beat_an_override():
    resolved = mapping.effective_class("rail", "rail", ("IfcColumn", "COLUMN"), ("IfcWall", None))
    assert resolved == ("IfcWall", None, "override")


def test_a_kind_without_a_row_is_unmapped():
    assert mapping.effective_class("run", "shuttle", None, None) is None


def test_a_text_outside_the_enumeration_is_written_as_userdefined_with_the_object_type():
    assert mapping.written_type("IfcCourse", "SOMETHING") == ("USERDEFINED", "SOMETHING")
    assert mapping.written_type("IfcCourse", "PAVEMENT") == ("PAVEMENT", None)
    assert mapping.written_type("IfcTask", None) == (None, None)


def test_the_product_table_regenerates_byte_for_byte():
    pytest.importorskip("ifcopenshell")
    before = TABLE.read_bytes()
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    done = subprocess.run(
        [sys.executable, "-X", "utf8", str(TABLE_TOOL)],
        cwd=BACKEND,
        env=env,
        capture_output=True,
        text=True,
        timeout=600,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    assert TABLE.read_bytes() == before
