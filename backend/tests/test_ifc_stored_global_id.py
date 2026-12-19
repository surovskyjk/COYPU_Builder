"""T-250 contract 4 (F216): `entity.set_ifc` stores the GlobalId the export writes for the entity.

An object's GlobalId comes from its `guid` (ADR 0024 §4), so its `ifc_map` row holds that one; a track keeps
the GlobalId of its id. The export never reads the stored column: an override whose stored GlobalId is wrong,
as a document written before T-250 may hold, still exports the object under its `guid`'s GlobalId.
"""

from __future__ import annotations

from dataclasses import replace

import pytest

from coypu_document import placement_rows
from coypu_io_ifc.guid import global_id
from quantity_support import build_kralupy

ifcopenshell = pytest.importorskip("ifcopenshell")

ITEM = "catenary_mast_h"
TIME = "2026-12-19T10:00:00"


@pytest.fixture(scope="module")
def model(tmp_path_factory):
    built = build_kralupy(tmp_path_factory.mktemp("stored_gid"), catenary=None, double=False)
    try:
        placement = {"kind": "lrs", "alignment_id": built.design_id, "s": 2000.0, "y": 4.0, "z": 0.0}
        object_id = built.call("object.place", {"ref": ITEM, "placement": placement})["object_id"]
        yield built, object_id
    finally:
        built.close()


def _guid(built, object_id: str) -> str:
    return placement_rows.object_of(built.project.design[object_id].data).guid


def _export(built, path) -> ifcopenshell.file:
    built.call("ifc.export", {"path": str(path), "overwrite": True, "options": {"time": TIME}})
    return ifcopenshell.open(str(path))


def test_an_objects_override_stores_the_global_id_the_export_writes(model, tmp_path):
    built, object_id = model
    guid = _guid(built, object_id)
    assert guid != object_id, "the object's guid must differ from its id, or the test proves nothing"
    built.call("entity.set_ifc", {"ids": [object_id], "ifc_class": "IfcBuildingElementProxy"})
    try:
        stored = built.project.ifc_map[object_id].global_id
        assert stored == global_id(guid)
        assert stored != global_id(object_id)
        product = _export(built, tmp_path / "objects.ifc").by_guid(stored)
        assert product.is_a("IfcBuildingElementProxy")
    finally:
        built.call("history.undo", {})


def test_a_track_keeps_its_id_based_global_id(model):
    built, _object_id = model
    track = built.design_id
    built.call("entity.set_ifc", {"ids": [track], "ifc_class": "IfcRailwayPart", "predefined_type": "TRACK"})
    try:
        assert built.project.ifc_map[track].global_id == global_id(track)
    finally:
        built.call("history.undo", {})


def test_the_export_never_reads_the_stored_global_id(model, tmp_path):
    """An old document's row may hold the object's id-based GlobalId: the export writes the guid's anyway."""
    built, object_id = model
    built.call("entity.set_ifc", {"ids": [object_id], "ifc_class": "IfcBuildingElementProxy"})
    try:
        record = built.project.ifc_map[object_id]
        built.project.ifc_map[object_id] = replace(record, global_id=global_id(object_id))
        file = _export(built, tmp_path / "old_row.ifc")
        product = file.by_guid(global_id(_guid(built, object_id)))
        assert product.is_a("IfcBuildingElementProxy")
        with pytest.raises(RuntimeError):
            file.by_guid(global_id(object_id))
    finally:
        built.project.ifc_map[object_id] = record
        built.call("history.undo", {})
