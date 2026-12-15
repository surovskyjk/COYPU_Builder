"""The IFC export through the server (ADR 0024, T-222 acceptance 3, 4 and 6): the Kralupy skeleton, the
override command with its refusals, undo and save and reopen, and an export that leaves the document, its
revision and its saved rows unchanged.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

import pytest

from coypu_io_ifc.guid import global_id
from test_corridor_sweep import KRALUPY_XML
from test_design_variants import SIMPLE
from test_document_edits import Wire

ifcopenshell = pytest.importorskip("ifcopenshell")

TIME = "2026-12-15T10:00:00"


async def _error_key(wire: Wire, method: str, params: dict[str, Any]) -> tuple[str, str]:
    reply, _blobs, _events = await wire.call(method, params)
    assert reply.type == "err", reply
    return reply.error.code, reply.error.key


async def _kralupy(wire: Wire) -> dict[str, str]:
    """Kralupy derived twice, a tram design and a service road: the ids of the four designs."""
    await wire.ok("project.new", {"crs": "EPSG:5514"})
    imported = await wire.ok("import.landxml", {"path": str(KRALUPY_XML)})
    alignment_id = imported["alignments"][0]["alignment_id"]
    kralupy = (await wire.ok("design.derive", {"alignment_id": alignment_id}))["design_id"]
    derived = (await wire.ok("design.derive", {"alignment_id": alignment_id}))["design_id"]
    tram = (await wire.ok("design.create", {**SIMPLE, "name": "Tram", "mode": "light_rail_tram"}))[
        "design_id"
    ]
    road = (await wire.ok("design.create", {**SIMPLE, "name": "Service road", "mode": "road_service"}))[
        "design_id"
    ]
    return {"kralupy": kralupy, "derived": derived, "tram": tram, "road": road}


def _open(path: Path):
    return ifcopenshell.open(str(path))


def _table_rows(path: Path, table: str) -> list[tuple]:
    conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    try:
        return sorted(conn.execute(f"SELECT * FROM {table}").fetchall(), key=repr)
    finally:
        conn.close()


async def _saved_rows(wire: Wire, path: Path, table: str) -> list[tuple]:
    await wire.ok("project.save", {"path": str(path)})
    return _table_rows(path, table)


async def test_the_export_validates_with_no_finding(tmp_path):
    wire = Wire()
    await _kralupy(wire)
    out = tmp_path / "out" / "valid.ifc"
    out.parent.mkdir()
    await wire.ok("ifc.export", {"path": str(out), "options": {"time": TIME}})
    report = await wire.ok("ifc.validate", {"path": str(out)})
    assert report["findings"] == []
    assert report["counts"] == {}


async def test_entity_set_ifc_refuses_a_non_product_class_and_an_unknown_type(tmp_path):
    wire = Wire()
    designs = await _kralupy(wire)
    track = designs["kralupy"]
    code, key = await _error_key(wire, "entity.set_ifc", {"ids": [track], "ifc_class": "IfcTask"})
    assert (code, key) == ("E_BAD_PARAMS", "ifc.not_product")
    code, key = await _error_key(
        wire, "entity.set_ifc", {"ids": [track], "ifc_class": "IfcRailwayPart", "predefined_type": "BOGUS"}
    )
    assert (code, key) == ("E_BAD_PARAMS", "ifc.unknown_type")
    assert wire.project.ifc_map == {}


async def test_an_override_undo_restores_the_document_byte_for_byte(tmp_path):
    wire = Wire()
    designs = await _kralupy(wire)
    before = tmp_path / "before.coypub"
    after = tmp_path / "after.coypub"
    await wire.ok("project.save", {"path": str(before)})
    await wire.ok(
        "entity.set_ifc",
        {"ids": [designs["kralupy"]], "ifc_class": "IfcRailwayPart", "predefined_type": "TRACK"},
    )
    assert designs["kralupy"] in wire.project.ifc_map
    await wire.ok("history.undo")
    assert wire.project.ifc_map == {}
    await wire.ok("project.save", {"path": str(after)})
    assert _table_rows(before, "ifc_map") == _table_rows(after, "ifc_map") == []
    for table in ("entity", "definition", "variant"):
        assert _table_rows(before, table) == _table_rows(after, table)


async def test_save_and_reopen_keep_the_override(tmp_path):
    wire = Wire()
    designs = await _kralupy(wire)
    path = tmp_path / "project.coypub"
    await wire.ok(
        "entity.set_ifc",
        {"ids": [designs["tram"]], "ifc_class": "IfcRailwayPart", "predefined_type": "TRACK"},
    )
    await wire.ok("project.save", {"path": str(path)})
    rows = _table_rows(path, "ifc_map")
    assert len(rows) == 1
    entity_id, ifc_class, predefined, gid = rows[0][0], rows[0][1], rows[0][2], rows[0][3]
    assert (entity_id, ifc_class, predefined) == (designs["tram"], "IfcRailwayPart", "TRACK")
    assert gid == global_id(designs["tram"])
    reopened = Wire()
    await reopened.ok("project.open", {"path": str(path)})
    assert reopened.project.ifc_map[designs["tram"]].ifc_class == "IfcRailwayPart"


async def test_an_export_leaves_the_revision_and_the_saved_rows_unchanged(tmp_path):
    wire = Wire()
    designs = await _kralupy(wire)
    saved_before = tmp_path / "before.coypub"
    saved_after = tmp_path / "after.coypub"
    await wire.ok(
        "entity.set_ifc",
        {"ids": [designs["tram"]], "ifc_class": "IfcRailwayPart", "predefined_type": "TRACK"},
    )
    revision_before = (await wire.ok("project.get"))["revision"]
    rows_before = await _saved_rows(wire, saved_before, "ifc_map")
    assert len(rows_before) == 1
    out = tmp_path / "out" / "unchanged.ifc"
    out.parent.mkdir()
    await wire.ok("ifc.export", {"path": str(out), "options": {"time": TIME}})
    assert (await wire.ok("project.get"))["revision"] == revision_before
    rows_after = await _saved_rows(wire, saved_after, "ifc_map")
    assert rows_after == rows_before
    exported_at = [row[4] for row in rows_after]
    assert exported_at == [None]
    for table in ("entity", "definition", "variant"):
        assert _table_rows(saved_before, table) == _table_rows(saved_after, table)


async def test_an_edit_then_its_undo_gives_the_same_export_bytes(tmp_path):
    wire = Wire()
    designs = await _kralupy(wire)
    first, second = tmp_path / "a" / "x.ifc", tmp_path / "b" / "x.ifc"
    first.parent.mkdir()
    second.parent.mkdir()
    await wire.ok("ifc.export", {"path": str(first), "options": {"time": TIME}})
    await wire.ok("entity.set_status", {"ids": [designs["tram"]], "status": "modified"})
    await wire.ok("history.undo")
    await wire.ok("ifc.export", {"path": str(second), "options": {"time": TIME}})
    assert first.read_bytes() == second.read_bytes()


async def test_an_existing_file_is_refused_without_overwrite_and_a_relative_path_too(tmp_path):
    wire = Wire()
    await _kralupy(wire)
    out = tmp_path / "out" / "exists.ifc"
    out.parent.mkdir()
    await wire.ok("ifc.export", {"path": str(out), "options": {"time": TIME}})
    code, key = await _error_key(wire, "ifc.export", {"path": str(out), "options": {"time": TIME}})
    assert key == "ifc.overwrite_refused"
    code, key = await _error_key(wire, "ifc.export", {"path": "relative.ifc", "options": {"time": TIME}})
    assert key == "output.path_not_absolute"


async def test_the_mapping_read_gives_the_table_class_and_the_global_id(tmp_path):
    wire = Wire()
    designs = await _kralupy(wire)
    result = await wire.ok("ifc.mapping", {"ids": [designs["road"]]})
    (entry,) = result["entries"]
    assert (entry["ifc_class"], entry["predefined_type"], entry["source"]) == (
        "IfcRoadPart",
        "CARRIAGEWAY",
        "table",
    )
    assert entry["global_id"] == global_id(designs["road"])
    classes = await wire.ok("ifc.classes")
    names = {c["ifc_class"]: c["predefined_types"] for c in classes["classes"]}
    assert "CARRIAGEWAY" in names["IfcRoadPart"]


async def test_each_track_and_road_design_is_an_ifc_alignment_with_its_start_referent(tmp_path):
    wire = Wire()
    await _kralupy(wire)
    out = tmp_path / "out" / "alignments.ifc"
    out.parent.mkdir()
    await wire.ok("ifc.export", {"path": str(out), "options": {"time": TIME}})
    file = _open(out)
    alignments = file.by_type("IfcAlignment")
    assert len(alignments) == 4
    for alignment in alignments:
        assert alignment.Representation is not None
        kinds = {r.RepresentationType for r in alignment.Representation.Representations}
        assert kinds == {"Curve2D", "Curve3D"}
    referents = file.by_type("IfcReferent")
    assert len(referents) == 4
    assert all(r.PredefinedType == "STATION" for r in referents)
    assert all(r.Name == "Start" for r in referents)


async def test_a_parallel_track_and_a_junction_leg_are_ifc_alignments_with_their_own_referents(tmp_path):
    wire = Wire()
    ids = await _kralupy(wire)
    design = ids["kralupy"]
    parallel = (
        await wire.ok(
            "design.add_parallel",
            {"reference_id": design, "side": 1, "rule": {"d": 4.0}, "name": "Parallel"},
        )
    )["design_id"]
    placed = await wire.ok(
        "junction.place",
        {
            "family": "heavy_rail_crossover_r300_1in9",
            "placement": {"main": design, "station": 2000.0, "hand": "left", "second": parallel},
        },
    )
    assert placed["status"] == "ok"
    legs = placed["legs"]
    assert legs
    out = tmp_path / "out" / "parallel.ifc"
    out.parent.mkdir()
    await wire.ok("ifc.export", {"path": str(out), "options": {"time": TIME}})
    file = _open(out)
    alignments = file.by_type("IfcAlignment")
    assert len(alignments) == 4 + 1 + len(legs)
    assert len({alignment.GlobalId for alignment in alignments}) == len(alignments)
    assert sum(alignment.ObjectType == "Generated junction leg" for alignment in alignments) == len(legs)
    assert sum(alignment.ObjectType == "Derived track" for alignment in alignments) == 1
    for alignment in alignments:
        kinds = {r.RepresentationType for r in alignment.Representation.Representations}
        assert kinds == {"Curve2D", "Curve3D"}
    referents = file.by_type("IfcReferent")
    assert len(referents) == len(alignments)
    assert all(r.PredefinedType == "STATION" and r.Name == "Start" for r in referents)
    report = await wire.ok("ifc.validate", {"path": str(out)})
    assert report["findings"] == []
    assert report["counts"] == {}
