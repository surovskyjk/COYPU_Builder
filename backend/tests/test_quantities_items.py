"""The measures of placed objects and their items (T-211 Part A, contract 2, acceptance criterion 3)."""

from __future__ import annotations

import pytest

from coypu_design.quantities.engine import compute
from coypu_design.quantities.view import ObjectFact
from quantity_support import SLAB_TRACK, build_kralupy, item_definition, slab_view

MAST = "catenary_mast_h"
ASSEMBLY = "catenary_mast_assembly"
MAST_HEIGHT_M = 8.0
ARRAY_COUNT = 50


def by_code(records, code):
    return [record for record in records if record.code == code]


def test_a_part_count_is_one_per_placed_object_with_the_items_own_name_and_source():
    view = slab_view(
        objects=(ObjectFact("obj-1", MAST, {}, SLAB_TRACK, 500.0),),
        items={MAST: item_definition(MAST)},
    )
    records = compute(view, "v1", measures=("items",)).records
    (count,) = by_code(records, f"item.{MAST}.count")
    assert count.value == 1.0
    assert count.dimension == "count"
    assert count.source == f"item:{MAST}.count"
    assert count.facts["item"] == MAST
    assert count.facts["ifc_class"] == "IfcColumn"
    assert count.mode == "heavy_rail"


def test_an_item_quantity_is_evaluated_with_the_objects_parameters():
    view = slab_view(
        objects=(ObjectFact("obj-1", MAST, {"height": 6.0}, SLAB_TRACK, 500.0),),
        items={MAST: item_definition(MAST)},
    )
    (steel,) = by_code(compute(view, "v1", measures=("items",)).records, f"item.{MAST}.steel_length")
    assert steel.value == pytest.approx(6.0, rel=1e-12)
    assert steel.dimension == "length"
    assert steel.source == f"item:{MAST}.steel_length"


def test_a_track_placed_object_carries_its_station_and_a_world_one_carries_none():
    view = slab_view(
        objects=(
            ObjectFact("obj-1", MAST, {}, SLAB_TRACK, 500.0),
            ObjectFact("obj-2", MAST, {}, None, None),
        ),
        items={MAST: item_definition(MAST)},
    )
    records = by_code(compute(view, "v1", measures=("items",)).records, f"item.{MAST}.count")
    placed = {record.entity_id: (record.track_id, record.s_from, record.s_to) for record in records}
    assert placed == {"obj-1": (SLAB_TRACK, 500.0, 500.0), "obj-2": (None, None, None)}


def test_an_assembly_is_counted_by_its_parts_with_their_own_parameters():
    """Mutant A: an assembly counted as one item instead of its parts. The assembly places a mast of
    `mast_height`, so its mast's steel is that height, and each part counts once under its own item name."""
    items = {
        name: item_definition(name)
        for name in (ASSEMBLY, "foundation_block", MAST, "cantilever_simple", "insulator_simple")
    }
    view = slab_view(
        objects=(ObjectFact("obj-1", ASSEMBLY, {"mast_height": 9.0}, SLAB_TRACK, 500.0),),
        items=items,
    )
    records = compute(view, "v1", measures=("items",)).records
    assert by_code(records, f"item.{ASSEMBLY}.count") == []
    assert len(by_code(records, f"item.{MAST}.count")) == 1
    assert len(by_code(records, "item.insulator_simple.count")) == 2
    assert len(by_code(records, "item.foundation_block.count")) == 1
    (steel,) = by_code(records, f"item.{MAST}.steel_length")
    assert steel.value == pytest.approx(9.0, rel=1e-12)
    for record in by_code(records, f"item.{MAST}.count"):
        assert (record.track_id, record.s_from) == (SLAB_TRACK, 500.0)


@pytest.fixture(scope="module")
def kralupy_array(tmp_path_factory):
    model = build_kralupy(
        tmp_path_factory.mktemp("kralupy_items"),
        catenary=ASSEMBLY,
        catenary_to=3900.0 + 49 * 50.0,
    )
    try:
        yield model
    finally:
        model.close()


def test_an_array_of_fifty_assemblies_gives_fifty_masts_and_a_steel_length_of_fifty_heights(kralupy_array):
    """Acceptance criterion 3: a catenary assembly array of 50 gives `item.catenary_mast_h.count` = 50 and
    `item.catenary_mast_h.steel_length` = 50 x its height, to 1e-12."""
    records = compute(kralupy_array.view(), kralupy_array.project.active_variant_id()).records
    masts = by_code(records, f"item.{MAST}.count")
    assert len(masts) == ARRAY_COUNT
    assert sum(record.value for record in masts) == float(ARRAY_COUNT)
    steel = by_code(records, f"item.{MAST}.steel_length")
    assert len(steel) == ARRAY_COUNT
    assert sum(record.value for record in steel) == pytest.approx(ARRAY_COUNT * MAST_HEIGHT_M, rel=1e-12)


def test_an_assemblys_parts_follow_its_parts_counts(kralupy_array):
    records = compute(kralupy_array.view(), kralupy_array.project.active_variant_id()).records
    assert len(by_code(records, "item.foundation_block.count")) == ARRAY_COUNT
    assert len(by_code(records, "item.cantilever_simple.count")) == ARRAY_COUNT
    assert len(by_code(records, "item.insulator_simple.count")) == 2 * ARRAY_COUNT
    assert by_code(records, f"item.{ASSEMBLY}.count") == []


def test_the_array_masts_sit_on_the_track_at_their_stations(kralupy_array):
    records = by_code(
        compute(kralupy_array.view(), kralupy_array.project.active_variant_id()).records,
        f"item.{MAST}.count",
    )
    stations = sorted(record.s_from for record in records)
    assert stations[0] == 3900.0
    assert stations[-1] == 3900.0 + 49 * 50.0
    for record in records:
        assert record.track_id == kralupy_array.design_id
        assert record.s_from == record.s_to
