"""T-226: another party's IFC model imported as context, one object per product keyed by its GlobalId.

The inspection, the placement by the map conversion or by an insertion point, the identity of the products,
the schemas, the export that leaves them out, the display path, the refusals without ifcopenshell and the
budget of a 20 000-product model. Every IFC file is synthetic: the four fixtures and the variants are written
by `tools/make_ifc_fixtures.py`, which also computes, independently of the reader, where a model point lands.
"""

from __future__ import annotations

import asyncio
import importlib.util
import math
import sys
import time
import tracemalloc
import uuid
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from websockets.asyncio.client import connect

from coypu_io_gis.models import ifc_reader, register_model_readers
from coypu_io_gis.sources import registry
from coypu_io_gis.sources.runner import inspect_source, run_import
from coypu_io_ifc import context_import
from coypu_io_ifc.context_import import Georeference
from coypu_io_ifc.guid import entity_id_of
from coypu_io_mesh import models as mesh_models
from coypu_io_mesh.context_mesh import DrapedFeature, MeshContext
from coypu_kernel.crs import BasePoint, ProjectCRS
from coypu_kernel.messages import MessageError
from coypu_kernel.terrain_surface import TerrainStack
from coypu_model.context_models import ContextProduct, product_hash
from coypu_model.sources import ImportSettings, SourceKind
from coypu_protocol import PROTOCOL_VERSION
from coypu_protocol.codec import decode_frame, encode_frame
from coypu_protocol.discovery import pid_alive
from coypu_protocol.messages import Envelope, ErrorCode
from coypu_server.app import serve
from test_document_edits import Wire
from timing_budget import assert_median_within_budget, assert_within_budget, measuring, timing_scale

ifcopenshell = pytest.importorskip("ifcopenshell")
placement_util = pytest.importorskip("ifcopenshell.util.placement")  # the placements the tests compare with

FIXTURES_IFC = Path(__file__).parent / "fixtures" / "ifc"
GEOREF = FIXTURES_IFC / "context_ifc4_georef.ifc"
LOCAL = FIXTURES_IFC / "context_ifc4_local.ifc"
BRIDGE = FIXTURES_IFC / "context_ifc43_bridge.ifc"
IFC2X3 = FIXTURES_IFC / "context_ifc2x3.ifc"
TOOL = Path(__file__).resolve().parents[2] / "tools" / "make_ifc_fixtures.py"
KROVAK = ProjectCRS("EPSG:5514")
HELLO = {"client": "pytest", "client_version": "0"}
BUDGET_BOXES = 20_000
INSPECT_BUDGET_MS = 5_000.0
IMPORT_BUDGET_MS = 60_000.0
PING_BUDGET_MS = 200.0
MEMORY_BUDGET_BYTES = 2 * 1024**3
CANCEL_WITHIN_S = 1.0
HANG_GUARD_S = 600.0  # unscaled: a wait past this is a hang, not a slow machine


def _tool():
    spec = importlib.util.spec_from_file_location("make_ifc_fixtures_t226", TOOL)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


fx = _tool()


@pytest.fixture(autouse=True)
def model_readers(monkeypatch):
    """Each test has its own registry, with the model readers on it."""
    monkeypatch.setattr(registry, "_READERS", {})
    register_model_readers()


@pytest.fixture(scope="module")
def boxes(tmp_path_factory) -> Path:
    """The budget model of criterion 8: 20 000 box products, written once for the module."""
    return fx.write_boxes(tmp_path_factory.mktemp("boxes") / "boxes.ifc", BUDGET_BOXES)


@pytest.fixture
async def server_url():
    srv = await serve(host="127.0.0.1", port=0, allow_no_token=True)
    try:
        yield f"ws://127.0.0.1:{srv.sockets[0].getsockname()[1]}"
    finally:
        srv.close()
        await srv.wait_closed()


def _import(path: Path, settings: ImportSettings | None = None, crs: ProjectCRS = KROVAK, **extra):
    return run_import(path, SourceKind.MODELS, settings or ImportSettings(), crs, {}, **extra)


def _local_settings(**changes: Any) -> ImportSettings:
    values: dict[str, Any] = {"horizontal_crs": "EPSG:5514"}
    values.update(changes)
    return ImportSettings(**values)


def _products(outcome) -> dict[str, ContextProduct]:
    return {record.key: outcome.payloads[record.id] for record in outcome.dataset.objects}


def _by_name(outcome) -> dict[str, ContextProduct]:
    return {product.name: product for product in _products(outcome).values()}


def _file_products(path: Path) -> list[Any]:
    """The element products of a file, read by ifcopenshell itself: every IfcElement but the features."""
    model = ifcopenshell.open(str(path))
    return [entity for entity in model.by_type("IfcElement") if not entity.is_a("IfcFeatureElement")]


def _nearest(vertices: np.ndarray, point) -> float:
    return float(np.min(np.linalg.norm(vertices - np.asarray(point, dtype=np.float64), axis=1)))


def _bridge_world_point(model_xyz) -> tuple[float, float, float]:
    """Where a point of the bridge model lands: its map conversion turns by BRIDGE_ANGLE_DEG with scale 1."""
    x, y, z = (float(value) for value in model_xyz)
    angle = math.radians(fx.BRIDGE_ANGLE_DEG)
    cos, sin = math.cos(angle), math.sin(angle)
    return fx.BRIDGE_E + cos * x - sin * y, fx.BRIDGE_N + sin * x + cos * y, fx.BRIDGE_H + z


# --- criterion 1: the inspection ---------------------------------------------------------------------------

WORLD_OF = {
    "context_ifc4_georef": fx.georef_world_point,
    "context_ifc4_local": lambda xyz: tuple(xyz),
    "context_ifc43_bridge": _bridge_world_point,
    "context_ifc2x3": lambda xyz: tuple(xyz),
}


@pytest.mark.parametrize(
    ("name", "schema", "crs", "warnings"),
    [
        ("context_ifc4_georef", "IFC4", "EPSG:5514", ()),
        ("context_ifc4_local", "IFC4", None, ("ifc.no_map_conversion",)),
        ("context_ifc43_bridge", "IFC4X3_ADD2", "EPSG:5514", ()),
        ("context_ifc2x3", "IFC2X3", None, ("ifc.no_map_conversion", "ifc.ifc2x3_best_effort")),
    ],
)
def test_inspect_reports_the_schema_the_files_class_counts_its_crs_and_the_extent_of_the_placements(
    name, schema, crs, warnings
):
    path = FIXTURES_IFC / f"{name}.ifc"
    _reader, report = inspect_source([path], None, SourceKind.MODELS)
    products = _file_products(path)
    assert report.format_id == "ifc" and report.kind is SourceKind.MODELS
    assert report.schema == schema
    assert report.counts == {"products": len(products), **Counter(entity.is_a() for entity in products)}
    assert report.declared_crs == crs
    assert tuple(ref.key for ref in report.warning_refs if ref.key.startswith("ifc.")) == warnings
    placed = np.array(
        [
            WORLD_OF[name](placement_util.get_local_placement(entity.ObjectPlacement)[:3, 3])
            for entity in products
        ]
    )
    expected = (*placed[:, :2].min(axis=0), *placed[:, :2].max(axis=0))
    assert report.extent is not None
    assert max(abs(got - want) for got, want in zip(report.extent, expected, strict=True)) <= 1.0


def test_inspect_counts_the_products_and_only_the_ten_largest_classes(monkeypatch):
    classes = {f"IfcClass{index:02d}": 100 - index for index in range(12)}
    reply = ifc_reader.InspectReply("IFC4", None, sum(classes.values()), classes, None)
    monkeypatch.setattr(ifc_reader, "_inspection", lambda path: reply)
    report = ifc_reader.IfcReader().inspect(GEOREF)
    assert report.counts == {
        "products": sum(classes.values()),
        **{f"IfcClass{i:02d}": 100 - i for i in range(10)},
    }


def test_read_georeference_and_list_products_answer_from_the_file():
    georeference = context_import.read_georeference(GEOREF)
    assert georeference is not None
    assert (georeference.eastings, georeference.northings, georeference.orthogonal_height) == (
        fx.GEOREF_E,
        fx.GEOREF_N,
        fx.GEOREF_H,
    )
    angle = math.atan2(georeference.x_axis_ordinate, georeference.x_axis_abscissa)
    assert math.degrees(angle) == pytest.approx(fx.GEOREF_ANGLE_DEG, abs=1e-9)
    assert georeference.scale == pytest.approx(fx.GEOREF_SCALE, abs=1e-12)
    assert (georeference.crs_name, georeference.declared_crs) == ("EPSG:5514", "EPSG:5514")
    assert context_import.read_georeference(LOCAL) is None
    listed = {info.name: info for info in context_import.list_products(GEOREF)}
    assert set(listed) == {"Wall A", "Wall B", "Wall C", "Floor slab", "Column 1"}
    assert listed["Column 1"].container == ("Sample site", "Sample building", "Ground floor")
    assert listed["Column 1"].ifc_class == "IfcColumn"
    assert listed["Column 1"].location == pytest.approx(fx.COLUMN_BASE_CORNER, abs=1e-12)
    bridge = {info.name: info for info in context_import.list_products(BRIDGE)}
    assert bridge["Deck"].container == ("Sample site", "Sample bridge")


def test_epsg_of_names_only_an_epsg_code():
    assert context_import.epsg_of("EPSG:5514") == "EPSG:5514"
    assert context_import.epsg_of("urn:ogc:def:crs:EPSG::5514") == "EPSG:5514"
    assert context_import.epsg_of("S-JTSK / Krovak East North") is None
    assert context_import.epsg_of(None) is None


# --- criterion 2: the placement ----------------------------------------------------------------------------


def test_the_georeferenced_columns_base_corner_lands_at_the_point_the_fixture_tool_computes():
    column = _by_name(_import(GEOREF))["Column 1"]
    assert _nearest(column.vertices, fx.georef_world_point(fx.COLUMN_BASE_CORNER)) <= 1e-6
    far = (fx.COLUMN_BASE_CORNER[0] + 0.4, fx.COLUMN_BASE_CORNER[1] + 0.4, 3.0)
    assert _nearest(column.vertices, fx.georef_world_point(far)) <= 1e-6
    low, high = column.vertices[:, :2].min(axis=0), column.vertices[:, :2].max(axis=0)
    assert column.anchor == pytest.approx(tuple((low + high) / 2.0), abs=1e-9)


def test_the_map_conversion_turns_counter_clockwise_and_scales_every_axis():
    georeference = Georeference(
        100.0, 200.0, 10.0, math.cos(math.radians(30)), math.sin(math.radians(30)), 0.5, None
    )
    placed = context_import.place_by_georeference(np.array([[2.0, 0.0, 4.0], [0.0, 2.0, 0.0]]), georeference)
    assert placed[0] == pytest.approx((100.0 + math.cos(math.radians(30)), 200.0 + 0.5, 12.0), abs=1e-12)
    assert placed[1] == pytest.approx((100.0 - 0.5, 200.0 + math.cos(math.radians(30)), 10.0), abs=1e-12)


def test_the_local_fixture_with_an_insertion_point_and_90_degrees_lands_at_its_documented_point():
    settings = _local_settings(
        insertion_point=fx.LOCAL_INSERTION, insertion_rotation_deg=fx.LOCAL_ROTATION_DEG
    )
    column = _by_name(_import(LOCAL, settings))["Column 1"]
    documented = fx.inserted_point(fx.COLUMN_BASE_CORNER, fx.LOCAL_INSERTION, fx.LOCAL_ROTATION_DEG)
    assert documented == pytest.approx((-743104.0, -1043392.0, 200.0), abs=1e-9)
    assert _nearest(column.vertices, documented) <= 1e-6


def test_the_local_fixture_without_an_insertion_point_is_refused_and_never_placed_at_the_origin():
    with pytest.raises(MessageError) as caught:
        _import(LOCAL, _local_settings())
    assert caught.value.key == "ifc.insertion_required"


def test_a_crs_other_than_the_projects_goes_through_the_transform_and_the_heights_are_kept():
    from pyproj import Transformer

    utm = ProjectCRS("EPSG:32633")
    column = _by_name(_import(GEOREF, crs=utm))["Column 1"]
    east, north, height = fx.georef_world_point(fx.COLUMN_BASE_CORNER)
    to_utm = Transformer.from_crs("EPSG:5514", "EPSG:32633", always_xy=True)
    expected = (*to_utm.transform(east, north), height)
    assert _nearest(column.vertices, expected) <= 1e-6


def test_the_insertion_settings_are_checked_and_round_trip_through_the_wire():
    with pytest.raises(MessageError) as caught:
        ImportSettings(insertion_point=(0.0, math.nan, 0.0))
    assert caught.value.key == "import.insertion_point"
    with pytest.raises(MessageError) as caught:
        ImportSettings(insertion_rotation_deg=720.0)
    assert caught.value.key == "import.insertion_rotation"


async def test_a_bad_insertion_point_is_refused_on_the_wire_with_its_key():
    wire = Wire()
    await wire.ok("project.new", {"crs": "EPSG:5514"})
    body = {"kind": "models", "path": str(LOCAL), "settings": {"insertion_point": [0.0, 1e12, 0.0]}}
    reply, _blobs, _events = await wire.call("import.run", body)
    assert (reply.type, reply.error.code, reply.error.key) == (
        "err",
        "E_BAD_PARAMS",
        "import.insertion_point",
    )


# --- criterion 3: identity ---------------------------------------------------------------------------------


def test_each_element_product_is_one_object_keyed_by_its_globalid_with_the_expanded_globalid_as_id():
    outcome = _import(GEOREF)
    assert {record.key for record in outcome.dataset.objects} == {
        entity.GlobalId for entity in _file_products(GEOREF)
    }
    for record in outcome.dataset.objects:
        assert record.id == entity_id_of(record.key).hex
        assert outcome.payloads[record.id].key == record.key


def test_the_opening_is_not_imported():
    opening = ifcopenshell.open(str(GEOREF)).by_type("IfcOpeningElement")
    assert len(opening) == 1
    outcome = _import(GEOREF)
    assert opening[0].GlobalId not in {record.key for record in outcome.dataset.objects}
    assert len(outcome.dataset.objects) == 5
    wall = _by_name(outcome)["Wall A"]
    assert wall.triangle_count > 12  # the wall's body has the opening's hole cut through it


async def test_a_second_separate_import_gets_other_ids_and_the_same_keys():
    wire = Wire()
    await wire.ok("project.new", {"crs": "EPSG:5514"})
    first = await wire.ok("import.run", {"kind": "models", "path": str(GEOREF), "settings": {}})
    second = await wire.ok("import.run", {"kind": "models", "path": str(GEOREF), "settings": {}})
    one = {record.key: record.id for record in wire.project.sources[first["source_id"]].dataset.objects}
    two = {record.key: record.id for record in wire.project.sources[second["source_id"]].dataset.objects}
    assert set(one) == set(two)
    assert set(one.values()).isdisjoint(two.values())
    for key, object_id in one.items():
        assert object_id == entity_id_of(key).hex
        assert two[key] == uuid.uuid5(uuid.UUID(second["source_id"]), key).hex


def test_an_expanded_globalid_the_project_already_uses_falls_back_to_the_uuid5_of_the_source():
    taken = entity_id_of(_by_name(_import(GEOREF))["Column 1"].key)
    outcome = _import(GEOREF, taken_ids={str(taken)})
    by_key = {record.key: record.id for record in outcome.dataset.objects}
    column_key = next(key for key, product in _products(outcome).items() if product.name == "Column 1")
    assert by_key[column_key] == uuid.uuid5(uuid.UUID(outcome.dataset.id), column_key).hex
    others = [key for key in by_key if key != column_key]
    assert all(by_key[key] == entity_id_of(key).hex for key in others)


def test_the_object_ids_of_a_product_are_its_expanded_globalid_then_the_uuid5():
    source = uuid.uuid4().hex
    key = "080ULChYHSjAMdZWC5$tLy"
    assert ifc_reader.IfcReader.object_ids(source, key) == (
        entity_id_of(key).hex,
        uuid.uuid5(uuid.UUID(source), key).hex,
    )
    assert ifc_reader.IfcReader.object_ids(source, "not a GlobalId") == (
        uuid.uuid5(uuid.UUID(source), "not a GlobalId").hex,
    )


# --- criterion 5: the schemas ------------------------------------------------------------------------------


def test_the_ifc43_bridge_imports_every_product():
    outcome = _import(BRIDGE)
    products = _file_products(BRIDGE)
    assert {record.key for record in outcome.dataset.objects} == {entity.GlobalId for entity in products}
    assert Counter(product.ifc_class for product in _products(outcome).values()) == Counter(
        entity.is_a() for entity in products
    )
    deck = _by_name(outcome)["Deck"]
    assert deck.container == ("Sample site", "Sample bridge")


def test_the_ifc2x3_file_imports_with_its_warning_and_the_files_product_count():
    settings = _local_settings(insertion_point=fx.LOCAL_INSERTION)
    outcome = _import(IFC2X3, settings)
    assert len(outcome.dataset.objects) == len(_file_products(IFC2X3)) == 5
    assert any("IFC 2X3" in warning for warning in outcome.warnings)
    assert {product.ifc_class for product in _products(outcome).values()} == {
        "IfcWallStandardCase",
        "IfcSlab",
        "IfcColumn",
    }


# --- the payload -------------------------------------------------------------------------------------------


def _product(**changes: Any) -> ContextProduct:
    values: dict[str, Any] = {
        "key": "080ULChYHSjAMdZWC5$tLy",
        "ifc_class": "IfcWall",
        "name": "Wall A",
        "container": ("Site",),
        "vertices": np.array([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]]),
        "triangles": np.array([[0, 1, 2]]),
        "anchor": (0.5, 0.5),
    }
    values.update(changes)
    return ContextProduct(**values)


def test_the_product_hash_covers_the_class_the_name_and_the_vertices_to_a_millimetre():
    base = product_hash(_product())
    assert product_hash(_product(container=("Other site",))) == base
    assert product_hash(_product(vertices=_product().vertices + 0.0002)) == base
    assert product_hash(_product(ifc_class="IfcSlab")) != base
    assert product_hash(_product(name="Wall B")) != base
    assert product_hash(_product(vertices=_product().vertices + np.array([0.0, 0.0, 0.002]))) != base


@pytest.mark.parametrize(
    ("changes", "key"),
    [
        ({"key": ""}, "context.product_key"),
        ({"name": "x" * 300}, "context.product_text"),
        ({"container": ("Site",) * 17}, "context.product_containers"),
        ({"vertices": np.array([[0.0, math.inf, 0.0]])}, "context.product_vertices"),
        ({"triangles": np.array([[0, 1, 3]])}, "context.product_triangles"),
        ({"anchor": (0.0, math.nan)}, "context.product_anchor"),
    ],
)
def test_a_malformed_product_is_refused_with_its_key(changes, key):
    with pytest.raises(MessageError) as caught:
        _product(**changes)
    assert caught.value.key == key


# --- the checked reply -------------------------------------------------------------------------------------


def test_the_child_reply_round_trips_and_a_tampered_one_is_refused():
    payload = ifc_reader.read_job(str(GEOREF), False)
    reply = ifc_reader.decode_reply(payload, "context_ifc4_georef.ifc")
    assert isinstance(reply, ifc_reader.ReadReply)
    assert len(reply.products) == 5 and reply.georeference is not None
    for cut in (payload[:-4], payload[:3], b"XXXX" + payload[4:], payload + b"\0"):
        with pytest.raises(MessageError) as caught:
            ifc_reader.decode_reply(cut, "context_ifc4_georef.ifc")
        assert caught.value.key == "ifc.child_reply"
    refused = ifc_reader.read_job(str(LOCAL), True)
    with pytest.raises(MessageError) as caught:
        ifc_reader.decode_reply(refused, "context_ifc4_local.ifc")
    assert caught.value.key == "ifc.insertion_required"


def test_a_child_cannot_raise_a_key_outside_its_allowlist():
    forged = ifc_reader._frame({"kind": "refused", "key": "envelope.cap", "args": {"cap": 1}})
    with pytest.raises(MessageError) as caught:
        ifc_reader.decode_reply(forged, "x.ifc")
    assert caught.value.key == "ifc.child_reply"


# --- criterion 6: never re-exported ------------------------------------------------------------------------


async def test_an_ifc_export_of_a_project_holding_the_bridge_as_context_has_none_of_its_globalids(tmp_path):
    from test_corridor_sweep import KRALUPY_XML

    wire = Wire()
    await wire.ok("project.new", {"crs": "EPSG:5514"})
    imported = await wire.ok("import.landxml", {"path": str(KRALUPY_XML)})
    await wire.ok("design.derive", {"alignment_id": imported["alignments"][0]["alignment_id"]})
    await wire.ok("import.run", {"kind": "models", "path": str(BRIDGE), "settings": {}})
    out = tmp_path / "out" / "export.ifc"
    out.parent.mkdir()
    await wire.ok("ifc.export", {"path": str(out), "options": {"time": "2026-12-16T10:00:00"}})
    exported = ifcopenshell.open(str(out))
    exported_ids = {entity.GlobalId for entity in exported.by_type("IfcRoot")}
    assert exported.by_type("IfcAlignment")  # the export holds the design
    bridge_ids = {entity.GlobalId for entity in ifcopenshell.open(str(BRIDGE)).by_type("IfcRoot")}
    assert exported_ids.isdisjoint(bridge_ids)
    text = out.read_text(encoding="utf-8")
    assert not any(f"'{global_id}'" in text for global_id in bridge_ids)


# --- the display -------------------------------------------------------------------------------------------


def test_every_class_family_has_its_surface_and_material_and_the_rest_are_others():
    assert [name for name, _material in mesh_models.FAMILIES] == [
        "walls",
        "slabs",
        "columns",
        "railings",
        "geographic",
        "others",
    ]
    families = {
        "IfcWall": "ifc_wall",
        "IfcWallStandardCase": "ifc_wall",
        "IfcSlab": "ifc_slab",
        "IfcRoof": "ifc_slab",
        "IfcColumn": "ifc_column",
        "IfcBeam": "ifc_column",
        "IfcRailing": "ifc_railing",
        "IfcMember": "ifc_railing",
        "IfcGeographicElement": "ifc_geographic",
        "IfcFooting": "ifc_other",
        "IfcBuildingElementProxy": "ifc_other",
    }
    for ifc_class, material in families.items():
        assert mesh_models.FAMILIES[mesh_models.family_of(ifc_class)][1] == material, ifc_class


def test_the_models_builder_bakes_flat_shaded_products_on_their_family_surfaces_clockwise_from_outside():
    outcome = _import(GEOREF)
    base = BasePoint(-743200.0, -1043500.0, 230.0)
    items = [
        DrapedFeature(record.id, outcome.dataset.id, outcome.payloads[record.id], np.zeros(0))
        for record in outcome.dataset.objects
    ]
    context = MeshContext(TerrainStack(()), base, (0.0, 0.0, 0.0), (0.0, 0.0, 512.0, 512.0), (), {})
    mesh = mesh_models.build_models(items, context)
    assert [summary["global_id"] for summary in mesh.objects] == [
        record.key for record in outcome.dataset.objects
    ]
    assert mesh.objects[0]["container"] == ["Sample site", "Sample building", "Ground floor"]
    surfaces = {surface.name: surface for surface in mesh.surfaces}
    assert surfaces["walls"].material == "ifc_wall"
    walls = surfaces["walls"]
    assert len(walls.object_ranges) == len(mesh.objects) + 1
    assert len(walls.indices) // 3 == sum(
        product.triangle_count for product in _products(outcome).values() if product.ifc_class == "IfcWall"
    )
    assert np.allclose(np.linalg.norm(walls.normals, axis=1), 1.0, atol=1e-5)
    corners = walls.positions[walls.indices.reshape(-1, 3)].astype(np.float64)
    facing = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
    normals = walls.normals[walls.indices.reshape(-1, 3)[:, 0]]
    # Godot's front face is clockwise seen from outside: the winding's cross product points inwards
    assert (np.einsum("ij,ij->i", facing, normals) < 0.0).all()
    assert mesh.skipped == 0


async def test_the_models_kind_is_listed_by_tile_baked_by_context_mesh_and_refused_by_context_tile():
    wire = Wire()
    await wire.ok("project.new", {"crs": "EPSG:5514"})
    imported = await wire.ok("import.run", {"kind": "models", "path": str(BRIDGE), "settings": {}})
    tiles = (await wire.ok("context.tiles", {"kind": "models"}))["tiles"]
    assert len(tiles) == 1 and tiles[0]["features"] == 10
    tile = tiles[0]
    edge = tile["edge_m"]
    assert (tile["tx"], tile["ty"]) == (math.floor(fx.BRIDGE_E / edge), math.floor(fx.BRIDGE_N / edge))
    mesh = await wire.ok("context.mesh", {"kind": "models", "tx": tile["tx"], "ty": tile["ty"]})
    assert {summary["source_id"] for summary in mesh["objects"]} == {imported["source_id"]}
    deck = next(summary for summary in mesh["objects"] if summary["name"] == "Deck")
    assert (deck["ifc_class"], deck["container"]) == ("IfcSlab", ["Sample site", "Sample bridge"])
    assert deck["global_id"] in {entity.GlobalId for entity in _file_products(BRIDGE)}
    assert {surface["material"] for surface in mesh["surfaces"]} >= {"ifc_slab", "ifc_column", "ifc_railing"}
    reply, _blobs, _events = await wire.call(
        "context.tile", {"kind": "models", "tx": tile["tx"], "ty": tile["ty"]}
    )
    assert (reply.type, reply.error.key) == ("err", "context.models_not_draped")


async def test_hiding_a_product_takes_it_out_of_its_tile():
    wire = Wire()
    await wire.ok("project.new", {"crs": "EPSG:5514"})
    await wire.ok("import.run", {"kind": "models", "path": str(BRIDGE), "settings": {}})
    tile = (await wire.ok("context.tiles", {"kind": "models"}))["tiles"][0]
    mesh = await wire.ok("context.mesh", {"kind": "models", "tx": tile["tx"], "ty": tile["ty"]})
    hidden = mesh["objects"][0]["id"]
    await wire.ok("context.override", {"object_id": hidden, "hidden": True})
    again = await wire.ok("context.mesh", {"kind": "models", "tx": tile["tx"], "ty": tile["ty"]})
    assert hidden not in {summary["id"] for summary in again["objects"]}
    assert len(again["objects"]) == len(mesh["objects"]) - 1


# --- criterion 9: without ifcopenshell ---------------------------------------------------------------------


@pytest.fixture
def no_ifcopenshell(monkeypatch):
    """`import ifcopenshell` fails, as in an environment without the `ifc` extra."""
    for name in [
        module for module in sys.modules if module == "ifcopenshell" or module.startswith("ifcopenshell.")
    ]:
        monkeypatch.setitem(sys.modules, name, None)


async def test_without_ifcopenshell_the_format_is_listed_unavailable_and_inspect_answers_ifc_unavailable(
    no_ifcopenshell,
):
    wire = Wire()
    await wire.ok("project.new", {"crs": "EPSG:5514"})
    readers = {reader["format_id"]: reader for reader in (await wire.ok("import.formats"))["readers"]}
    assert readers["ifc"] == {
        "format_id": "ifc",
        "kinds": ["models"],
        "suffixes": [".ifc"],
        "available": False,
    }
    reply, _blobs, _events = await wire.call("import.inspect", {"path": str(GEOREF)})
    assert (reply.type, reply.error.code, reply.error.key) == ("err", "E_BAD_PARAMS", "ifc.unavailable")
    for call in (context_import.read_georeference, context_import.list_products):
        with pytest.raises(MessageError) as caught:
            call(GEOREF)
        assert caught.value.key == "ifc.unavailable"


async def test_with_ifcopenshell_the_format_is_listed_available():
    wire = Wire()
    readers = {reader["format_id"]: reader for reader in (await wire.ok("import.formats"))["readers"]}
    assert readers["ifc"]["available"] is True


# --- criterion 8: the budget of a 20 000-product model -----------------------------------------------------


def test_inspecting_20000_box_products_takes_at_most_5_s(boxes):
    reader = ifc_reader.IfcReader()
    assert boxes.stat().st_size > ifc_reader.PROCESS_BYTES  # the inspection runs in a child process
    times_ms: list[float] = []
    with measuring():
        for _ in range(3):
            start = time.perf_counter()
            report = reader.inspect(boxes)
            times_ms.append((time.perf_counter() - start) * 1000.0)
    assert report.counts["products"] == BUDGET_BOXES
    assert report.counts["IfcWall"] == BUDGET_BOXES // len(fx.BOX_CLASSES)
    assert_median_within_budget(times_ms, INSPECT_BUDGET_MS, "inspect of 20 000 IFC products")


async def _send(ws, request_id: str, method: str, params: dict[str, Any] | None = None) -> None:
    await ws.send(
        encode_frame(Envelope(v=PROTOCOL_VERSION, id=request_id, type="req", method=method, params=params))
    )


async def _reply(ws, request_id: str, timeout: float = HANG_GUARD_S) -> Envelope:
    async with asyncio.timeout(timeout):
        while True:
            envelope, _tail = decode_frame(await ws.recv())
            if envelope.id == request_id:
                return envelope


async def test_a_20000_product_import_is_a_job_within_60_s_and_2_gb_and_session_ping_answers_meanwhile(
    server_url, boxes, monkeypatch
):
    replies: list[Any] = []
    real_decode = ifc_reader.decode_reply

    def spied(payload: bytes, name: str):
        decoded = real_decode(payload, name)
        replies.append(decoded)
        return decoded

    monkeypatch.setattr(ifc_reader, "decode_reply", spied)
    pings_ms: list[float] = []
    tracemalloc.start()
    try:
        async with connect(server_url, max_size=None) as ws:
            await _send(ws, "hello", "session.hello", HELLO)
            await _reply(ws, "hello")
            await _send(ws, "new", "project.new", {"crs": "EPSG:5514"})
            await _reply(ws, "new")
            body = {"kind": "models", "path": str(boxes), "settings": {}, "job_id": "boxes"}
            with measuring():
                start = time.perf_counter()
                await _send(ws, "run", "import.run", body)
                count = 0
                while True:
                    count += 1
                    sent = time.perf_counter()
                    await _send(ws, f"ping-{count}", "session.ping")
                    run = None
                    async with asyncio.timeout(HANG_GUARD_S):
                        while True:
                            envelope, _tail = decode_frame(await ws.recv())
                            if envelope.id == "run":
                                run = envelope
                            elif envelope.id == f"ping-{count}":
                                pings_ms.append((time.perf_counter() - sent) * 1000.0)
                                break
                    if run is not None:
                        break
                    await asyncio.sleep(0.1)
                import_ms = (time.perf_counter() - start) * 1000.0
        _current, parent_peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert run.type == "res", run.error
    assert run.result["added"] == BUDGET_BOXES
    read = [reply for reply in replies if isinstance(reply, ifc_reader.ReadReply)]
    assert len(read) == 1 and read[0].peak_bytes is not None
    child_peak = read[0].peak_bytes
    print(
        f"\nimport {import_ms:.0f} ms, child peak {child_peak / 2**20:.0f} MiB, parent traced peak "
        f"{parent_peak / 2**20:.0f} MiB, {len(pings_ms)} pings, slowest {max(pings_ms):.0f} ms"
    )
    assert child_peak + parent_peak <= MEMORY_BUDGET_BYTES
    assert_median_within_budget([import_ms], IMPORT_BUDGET_MS, "import of 20 000 IFC products as a job")
    assert len(pings_ms) >= 10
    assert_within_budget(pings_ms, PING_BUDGET_MS, "session.ping during an IFC read", inclusive=True)


async def test_a_cancel_ends_an_ifc_read_held_in_its_child_within_1_s(server_url, monkeypatch, tmp_path):
    held = tmp_path / "held"
    held.mkdir()
    monkeypatch.setenv("COYPU_HELD_READ", str(held))
    monkeypatch.setattr(ifc_reader, "PROCESS_BYTES", 0)  # the fixture is read in a child, as a large file is
    monkeypatch.setattr(ifc_reader, "READ_TARGET", "coypu_io_gis.job_probes:held_ifc_read")
    async with connect(server_url) as ws:
        await _send(ws, "hello", "session.hello", HELLO)
        await _reply(ws, "hello")
        await _send(ws, "new", "project.new", {"crs": "EPSG:5514"})
        await _reply(ws, "new")
        await _send(
            ws, "run", "import.run", {"kind": "models", "path": str(GEOREF), "settings": {}, "job_id": "j"}
        )
        report = held / "child.pid"
        async with asyncio.timeout(HANG_GUARD_S):
            while not report.exists():
                await asyncio.sleep(0.02)
        pid = int(report.read_text(encoding="ascii"))
        assert pid_alive(pid)
        start = time.perf_counter()
        await _send(ws, "cancel", "job.cancel", {"job_id": "j"})
        cancel = await _reply(ws, "cancel")
        run = await _reply(ws, "run")
        replied_s = time.perf_counter() - start
        (held / "gate").write_bytes(
            b""
        )  # opened once the cancel is answered: the child, if alive, would go on
        gone = time.perf_counter()
        while pid_alive(pid) and time.perf_counter() - gone < HANG_GUARD_S:
            await asyncio.sleep(0.01)
        gone_s = time.perf_counter() - gone
    assert cancel.type == "res" and cancel.result == {"cancelled": True}
    assert (run.type, run.error.code) == ("err", ErrorCode.CANCELLED)
    bound = CANCEL_WITHIN_S * timing_scale()
    assert replied_s < bound, f"the import answered {replied_s:.2f} s after the cancel"
    assert replied_s + gone_s < bound, f"the child ran {replied_s + gone_s:.2f} s after the cancel"


# --- the reader's registration -----------------------------------------------------------------------------


def test_the_reader_sniffs_an_ifc_step_file_and_nothing_else(tmp_path):
    reader = ifc_reader.IfcReader()
    assert reader.format_id == "ifc" and reader.kinds == frozenset({SourceKind.MODELS})
    assert reader.suffixes == (".ifc",)
    assert all(reader.sniff(path) for path in (GEOREF, LOCAL, BRIDGE, IFC2X3))
    other = tmp_path / "other.ifc"
    other.write_bytes(b"ISO-10303-21;\nHEADER;\nFILE_SCHEMA(('AP214'));\nENDSEC;\n")
    assert not reader.sniff(other)
