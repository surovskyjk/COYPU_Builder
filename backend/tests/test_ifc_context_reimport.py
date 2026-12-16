"""T-226 criterion 4: a re-import of an IFC context model reconciles its products on their GlobalIds.

The variant of the georeferenced IFC4 fixture moves wall C 0.5 m, leaves out wall B and adds wall D. The
re-import reports one changed, one removed and one added product, the unchanged products keep their ids, and
undo brings the earlier source back. A copy of the fixture with two walls' names exchanged shows that the
products are matched on their GlobalIds, not their names. Every file is synthetic
(`tools/make_ifc_fixtures.py`).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pytest

from coypu_io_gis.models import register_model_readers
from coypu_io_gis.sources import registry
from coypu_io_ifc.guid import entity_id_of
from coypu_model.sources import ImportSettings, SourceKind
from test_document_edits import Wire
from test_ifc_context_import import GEOREF, KROVAK, _import, _products, fx

ifcopenshell = pytest.importorskip("ifcopenshell")


@pytest.fixture(autouse=True)
def model_readers(monkeypatch):
    monkeypatch.setattr(registry, "_READERS", {})
    register_model_readers()


def _guids(path: Path) -> dict[str, str]:
    """Each element product's name and GlobalId, as ifcopenshell reads them."""
    model = ifcopenshell.open(str(path))
    return {
        entity.Name: entity.GlobalId
        for entity in model.by_type("IfcElement")
        if not entity.is_a("IfcFeatureElement")
    }


def _objects(wire: Wire, source_id: str) -> dict[str, tuple[str, str]]:
    """Each object of a source by key: its id and its content hash."""
    return {
        record.key: (record.id, record.content_hash)
        for record in wire.project.sources[source_id].dataset.objects
    }


def _vertices(wire: Wire, source_id: str) -> dict[str, np.ndarray]:
    entry = wire.project.sources[source_id]
    return {record.key: entry.payloads[record.id].vertices for record in entry.dataset.objects}


async def _run(wire: Wire, path: Path, reimport_of: str | None = None) -> dict[str, Any]:
    body: dict[str, Any] = {"kind": "models", "path": str(path), "settings": {}}
    if reimport_of is not None:
        body["reimport_of"] = reimport_of
    return await wire.ok("import.run", body)


def _swapped_names(path: Path) -> Path:
    """The georeferenced fixture with the names of walls A and C exchanged, their GlobalIds kept."""
    text = GEOREF.read_bytes().decode("utf-8")
    assert text.count("'Wall A'") == 1 and text.count("'Wall C'") == 1
    text = (
        text.replace("'Wall A'", "'Wall @'").replace("'Wall C'", "'Wall A'").replace("'Wall @'", "'Wall C'")
    )
    path.write_bytes(text.encode("utf-8"))
    return path


async def test_a_reimport_of_the_variant_reports_one_changed_one_removed_and_one_added_product(tmp_path):
    variant = fx.write_context_ifc4_variant(tmp_path / "variant.ifc")
    before, after = _guids(GEOREF), _guids(variant)
    wire = Wire()
    await wire.ok("project.new", {"crs": "EPSG:5514"})
    source_id = (await _run(wire, GEOREF))["source_id"]
    earlier, earlier_wall_c = _objects(wire, source_id), _vertices(wire, source_id)[before["Wall C"]]
    result = await _run(wire, variant, reimport_of=source_id)
    assert (result["added"], result["changed"], result["removed"], result["unchanged"]) == (1, 1, 1, 3)
    report = result["changes"]
    assert [item["key"] for item in report["changed"]] == [before["Wall C"]]
    assert [item["key"] for item in report["removed"]] == [before["Wall B"]]
    assert [item["key"] for item in report["added"]] == [after["Wall D"]]
    assert report["changed"][0]["subclass"] == "IfcWall"
    now = _objects(wire, source_id)
    for name in ("Wall A", "Floor slab", "Column 1", "Wall C"):
        assert now[before[name]][0] == earlier[before[name]][0], name  # matched products keep their ids
    assert now[after["Wall D"]][0] == entity_id_of(after["Wall D"]).hex
    moved = _vertices(wire, source_id)[before["Wall C"]]
    shift = np.subtract(fx.georef_world_point((0.5, 0.0, 0.0)), fx.georef_world_point((0.0, 0.0, 0.0)))
    assert np.allclose(moved.mean(axis=0) - earlier_wall_c.mean(axis=0), shift, atol=1e-6)


async def test_undo_of_the_reimport_restores_the_earlier_source_and_redo_the_variant(tmp_path):
    variant = fx.write_context_ifc4_variant(tmp_path / "variant.ifc")
    before = _guids(GEOREF)
    wire = Wire()
    await wire.ok("project.new", {"crs": "EPSG:5514"})
    source_id = (await _run(wire, GEOREF))["source_id"]
    earlier, earlier_vertices = _objects(wire, source_id), _vertices(wire, source_id)
    await _run(wire, variant, reimport_of=source_id)
    later, later_vertices = _objects(wire, source_id), _vertices(wire, source_id)
    assert later != earlier

    await wire.ok("history.undo")
    assert _objects(wire, source_id) == earlier
    restored = _vertices(wire, source_id)
    assert set(restored) == set(earlier_vertices)
    for key, vertices in earlier_vertices.items():
        assert np.array_equal(restored[key], vertices), key
    assert before["Wall B"] in restored

    await wire.ok("history.redo")
    assert _objects(wire, source_id) == later
    for key, vertices in _vertices(wire, source_id).items():
        assert np.array_equal(vertices, later_vertices[key]), key


async def test_a_reimport_matches_the_products_on_their_globalids_not_their_names(tmp_path):
    swapped = _swapped_names(tmp_path / "swapped.ifc")
    guids = _guids(GEOREF)
    wire = Wire()
    await wire.ok("project.new", {"crs": "EPSG:5514"})
    source_id = (await _run(wire, GEOREF))["source_id"]
    earlier = _objects(wire, source_id)
    result = await _run(wire, swapped, reimport_of=source_id)
    assert (result["added"], result["changed"], result["removed"], result["unchanged"]) == (0, 2, 0, 3)
    assert {item["key"] for item in result["changes"]["changed"]} == {guids["Wall A"], guids["Wall C"]}
    now = _objects(wire, source_id)
    assert {key: object_id for key, (object_id, _hash) in now.items()} == {
        key: object_id for key, (object_id, _hash) in earlier.items()
    }
    names = {key: product.name for key, product in _products_of(wire, source_id).items()}
    assert (names[guids["Wall A"]], names[guids["Wall C"]]) == ("Wall C", "Wall A")


def _products_of(wire: Wire, source_id: str):
    entry = wire.project.sources[source_id]
    return {record.key: entry.payloads[record.id] for record in entry.dataset.objects}


def test_the_runners_reconciliation_keeps_the_ids_of_matched_products(tmp_path):
    variant = fx.write_context_ifc4_variant(tmp_path / "variant.ifc")
    first = _import(GEOREF)
    second = _import(variant, ImportSettings(), KROVAK, previous=first.dataset)
    recon = second.reconciliation
    assert (len(recon.added), len(recon.changed), len(recon.removed), len(recon.unchanged)) == (1, 1, 1, 3)
    assert second.dataset.id == first.dataset.id
    ids = {record.key: record.id for record in first.dataset.objects}
    for record in second.dataset.objects:
        if record.key in ids:
            assert record.id == ids[record.key]
    assert second.dataset.kind is SourceKind.MODELS
    assert set(_products(second)) == {record.key for record in second.dataset.objects}


async def test_a_saved_project_opens_with_the_same_products_ids_and_settings(tmp_path):
    wire = Wire()
    await wire.ok("project.new", {"crs": "EPSG:5514"})
    settings = {
        "horizontal_crs": "EPSG:5514",
        "insertion_point": list(fx.LOCAL_INSERTION),
        "insertion_rotation_deg": 90.0,
    }
    local = fx.FIXTURES["context_ifc4_local.ifc"](tmp_path / "in")
    source_id = (await wire.ok("import.run", {"kind": "models", "path": str(local), "settings": settings}))[
        "source_id"
    ]
    earlier, earlier_vertices = _objects(wire, source_id), _vertices(wire, source_id)
    target = tmp_path / "project.coypub"
    await wire.ok("project.save", {"path": str(target)})
    opened = Wire()
    await opened.ok("project.open", {"path": str(target)})
    assert _objects(opened, source_id) == earlier
    for key, vertices in _vertices(opened, source_id).items():
        assert np.array_equal(vertices, earlier_vertices[key]), key
    got = await opened.ok("source.get", {"source_id": source_id})
    assert got["settings"]["insertion_point"] == list(fx.LOCAL_INSERTION)
    assert got["settings"]["insertion_rotation_deg"] == 90.0
