"""T-246 contract 3: a dense tile of IFC model products is answered by `context.mesh` in parts.

A models tile whose frame would pass `MAX_FRAME_BYTES` is cut into parts of whole products in key order, each
under the limit; the first answer says how many parts there are, and the client asks for the rest. A product
too large for any part is left out with a keyed warning at import, and every other kind keeps one part. The
dense model is `tools/make_ifc_fixtures.py`'s 20 000 boxes, written and imported once for the module and
saved, so each test opens it from its stored products (T-246 contract 2).
"""

from __future__ import annotations

import asyncio
import importlib.util
import shutil
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

from coypu_io_gis.models import ifc_reader
from coypu_io_mesh import models as mesh_models
from coypu_kernel.crs import BasePoint
from coypu_kernel.messages import render
from coypu_kernel.terrain_surface import TerrainStack
from coypu_model.context_models import MAX_DRAWN_TRIANGLES, ContextProduct, anchor_of
from coypu_model.message_keys import MESSAGES as MODEL_MESSAGES
from coypu_model.sources import SourceKind
from coypu_protocol.codec import frame_size
from coypu_server import context as server_context
from coypu_server import gltf_views, handlers
from coypu_server.context import (
    MAX_FRAME_BYTES,
    MESH_BYTES_PER_FEATURE,
    MESH_BYTES_PER_TRIANGLE,
    PART_BUDGET_BYTES,
    ContextItem,
    mesh_parts,
    product_estimate,
)
from test_document_edits import Wire
from timing_budget import assert_median_within_budget, measuring

pytest.importorskip("ifcopenshell")

TOOL = Path(__file__).resolve().parents[2] / "tools" / "make_ifc_fixtures.py"
GEOREF = Path(__file__).parent / "fixtures" / "ifc" / "context_ifc4_georef.ifc"
BOXES = 20_000
OPEN_BUDGET_MS = 5_000.0
PARTS_BUDGET_MS = 3_000.0
HANG_GUARD_S = 600.0  # unscaled: an import or an open past this is a hang


def _tool():
    spec = importlib.util.spec_from_file_location("make_ifc_fixtures_t246", TOOL)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


async def _save_boxes(path: Path, target: Path) -> Path:
    wire = Wire()
    await wire.ok("project.new", {"crs": "EPSG:5514"})
    async with asyncio.timeout(HANG_GUARD_S):
        result = await wire.ok("import.run", {"kind": "models", "path": str(path), "settings": {}})
    assert result["added"] == BOXES
    await wire.ok("project.save", {"path": str(target)})
    return target


@pytest.fixture(scope="module")
def saved_boxes(tmp_path_factory) -> Path:
    """The 20 000 boxes of T-226's budget model, imported once and saved."""
    folder = tmp_path_factory.mktemp("boxes")
    path = _tool().write_boxes(folder / "boxes.ifc", BOXES)
    return asyncio.run(_save_boxes(path, folder / "boxes.coypub"))


async def _open(saved: Path, name: str) -> tuple[Wire, float]:
    copy = saved.with_name(name)
    shutil.copyfile(saved, copy)
    wire = Wire()
    started = time.perf_counter()
    async with asyncio.timeout(HANG_GUARD_S):
        opened = await wire.ok("project.open", {"path": str(copy)})
    seconds = time.perf_counter() - started
    assert opened["warnings"] == []
    return wire, seconds


async def _dense_tile(wire: Wire) -> dict[str, Any]:
    tiles = (await wire.ok("context.tiles", {"kind": "models"}))["tiles"]
    return max(tiles, key=lambda tile: tile["features"])


async def _part(wire: Wire, tile: dict[str, Any], part: int) -> tuple[dict[str, Any], dict[str, np.ndarray]]:
    place = {"kind": "models", "tx": tile["tx"], "ty": tile["ty"], "part": part}
    reply, blobs, _events = await wire.call("context.mesh", place)
    assert reply.type == "res", reply.error
    return reply.result, blobs


async def _all_parts(wire: Wire, tile: dict[str, Any]) -> list[tuple[dict[str, Any], dict[str, np.ndarray]]]:
    first = await _part(wire, tile, 0)
    return [first] + [await _part(wire, tile, part) for part in range(1, first[0]["parts"])]


def _triangles_by_object(result: dict[str, Any], blobs: dict[str, np.ndarray]) -> dict[str, list[bytes]]:
    """Per object id, the bytes of its triangles' positions and normals on each surface, in surface order."""
    found: dict[str, list[bytes]] = {summary["id"]: [] for summary in result["objects"]}
    for surface in result["surfaces"]:
        name = surface["name"]
        positions, normals = blobs[f"{name}.positions"], blobs[f"{name}.normals"]
        indices, ranges = blobs[f"{name}.indices"], blobs[f"{name}.object_ranges"]
        assert len(ranges) == len(result["objects"]) + 1
        for index, summary in enumerate(result["objects"]):
            corners = indices[ranges[index] : ranges[index + 1]]
            found[summary["id"]].append(positions[corners].tobytes() + normals[corners].tobytes())
    return found


def _unsplit(wire: Wire, tile: dict[str, Any]) -> tuple[dict[str, Any], dict[str, np.ndarray]]:
    """The tile baked in one piece by the same builder, past the frame limit: what the parts add up to."""
    project = wire.project
    index = server_context.build_index(list(project.sources.items()), (0, project.base_point))
    entry = index.tiles[("models", tile["tx"], tile["ty"])]
    items = list(entry.items(SourceKind.MODELS))
    base = project.base_point or BasePoint(0.0, 0.0, 0.0)
    stack = TerrainStack(())
    context = server_context.mesh_context(stack, base, tile["tx"], tile["ty"], [], {})
    mesh = mesh_models.build_models(server_context.drape_features(items, stack, base), context)
    blobs: dict[str, np.ndarray] = {}
    for surface in mesh.surfaces:
        for field in ("positions", "normals", "indices", "object_ranges"):
            blobs[f"{surface.name}.{field}"] = getattr(surface, field)
    surfaces = [{"name": surface.name, "material": surface.material} for surface in mesh.surfaces]
    return {"objects": [dict(summary) for summary in mesh.objects], "surfaces": surfaces}, blobs


# --- the split, as a rule ----------------------------------------------------------------------------------


def _box(key: str, triangles: int, east: float = 10.0) -> ContextProduct:
    """A product of `triangles` thin triangles of their own, each with an area, near (east, 10)."""
    steps = np.arange(triangles, dtype=np.float64)
    corners = np.stack(
        [
            np.column_stack([east + 1e-4 * steps, np.full(triangles, 10.0), np.zeros(triangles)]),
            np.column_stack([east + 1e-4 * steps + 1e-4, np.full(triangles, 10.0), np.zeros(triangles)]),
            np.column_stack([east + 1e-4 * steps, np.full(triangles, 11.0), np.zeros(triangles)]),
        ],
        axis=1,
    ).reshape(-1, 3)
    return ContextProduct(
        key=key,
        ifc_class="IfcWall",
        name=key,
        container=(),
        vertices=corners,
        triangles=np.arange(3 * triangles, dtype=np.int32).reshape(-1, 3),
        anchor=anchor_of(corners),
    )


def _items(products: list[ContextProduct], kind: SourceKind = SourceKind.MODELS) -> list[ContextItem]:
    return [ContextItem(kind, f"id-{index:05d}", "source", p) for index, p in enumerate(products)]


def test_a_tile_whose_estimate_fits_is_one_part_in_the_tiles_order():
    items = _items([_box(f"k{index}", 12) for index in (3, 1, 2)])
    split = mesh_parts(SourceKind.MODELS, items)
    assert [[item.feature.key for item in part] for part in split.parts] == [["k3", "k1", "k2"]]
    assert split.left_out == 0


def test_a_dense_tile_is_cut_into_parts_of_whole_products_in_key_order_each_under_the_budget():
    per_part = PART_BUDGET_BYTES // product_estimate(_box("x", 1000))
    products = [_box(f"key-{index:05d}", 1000) for index in reversed(range(2 * per_part + 5))]
    split = mesh_parts(SourceKind.MODELS, _items(products))
    assert len(split.parts) == 3
    keys = [item.feature.key for part in split.parts for item in part]
    assert keys == sorted(product.key for product in products)
    assert [len(part) for part in split.parts] == [per_part, per_part, 5]
    for part in split.parts:
        assert sum(product_estimate(item.feature) for item in part) <= PART_BUDGET_BYTES


def test_products_of_one_globalid_in_two_sources_are_ordered_by_their_object_ids():
    twins = [_box("same", 100_000), _box("same", 100_000)]
    items = [
        ContextItem(SourceKind.MODELS, object_id, "s", p)
        for object_id, p in zip(["b", "a"], twins, strict=True)
    ]
    split = mesh_parts(SourceKind.MODELS, items)
    assert [[item.id for item in part] for part in split.parts] == [["a"], ["b"]]


def test_a_product_over_the_drawn_limit_is_left_out_and_counted_and_one_at_the_limit_fits_a_part_alone():
    largest = _box("largest", MAX_DRAWN_TRIANGLES)
    items = _items([_box("small", 12), _box("over", MAX_DRAWN_TRIANGLES + 1), largest])
    split = mesh_parts(SourceKind.MODELS, items)
    assert split.left_out == 1
    assert [[item.feature.key for item in part] for part in split.parts] == [["small", "largest"]]
    assert MESH_BYTES_PER_TRIANGLE * MAX_DRAWN_TRIANGLES + MESH_BYTES_PER_FEATURE <= PART_BUDGET_BYTES
    baked = handlers._bake_mesh(
        SourceKind.MODELS,
        mesh_models.build_models,
        [items[2]],
        TerrainStack(()),
        BasePoint(0.0, 0.0, 0.0),
        0,
        0,
        [],
        {},
    )
    assert isinstance(baked, server_context.BakedMesh), baked
    assert frame_size(baked.body, baked.blobs, method="context.mesh") <= MAX_FRAME_BYTES


def test_every_other_kind_is_one_part_of_all_its_members():
    items = _items([_box(f"k{index}", 100_000) for index in range(4)], SourceKind.BUILDINGS)
    split = mesh_parts(SourceKind.BUILDINGS, items)
    assert len(split.parts) == 1 and len(split.parts[0]) == 4 and split.left_out == 0


# --- the dense model on the wire (acceptance 3 and 4) ------------------------------------------------------


async def test_the_dense_tile_of_20000_boxes_is_answered_in_parts_each_frame_under_the_limit(saved_boxes):
    wire, _seconds = await _open(saved_boxes, "parts.coypub")
    tile = await _dense_tile(wire)
    assert tile["features"] > 10_000
    parts = await _all_parts(wire, tile)
    assert len(parts) >= 2
    for part, (result, blobs) in enumerate(parts):
        assert (result["part"], result["parts"]) == (part, len(parts))
        size = frame_size(result, blobs, method="context.mesh")
        assert size <= MAX_FRAME_BYTES, f"part {part}: {size} bytes"
    keys = [summary["global_id"] for result, _blobs in parts for summary in result["objects"]]
    assert len(keys) == tile["features"]
    assert keys == sorted(keys), "the parts hold whole products in key order"
    assert sum(result["skipped"] for result, _blobs in parts) == 0
    for other in (await wire.ok("context.tiles", {"kind": "models"}))["tiles"]:
        if other != tile:
            result, _blobs = await _part(wire, other, 0)
            assert result["parts"] == 1


async def test_the_union_of_the_parts_is_the_unsplit_mesh_product_by_product(saved_boxes):
    wire, _seconds = await _open(saved_boxes, "union.coypub")
    tile = await _dense_tile(wire)
    parts = await _all_parts(wire, tile)
    whole, whole_blobs = _unsplit(wire, tile)
    assert frame_size(whole, whole_blobs, method="context.mesh") > MAX_FRAME_BYTES  # the tile needs the split
    expected = _triangles_by_object(whole, whole_blobs)
    found: dict[str, list[bytes]] = {}
    summaries: dict[str, dict[str, Any]] = {}
    for result, blobs in parts:
        assert result["origin"] == parts[0][0]["origin"]
        assert [surface["name"] for surface in result["surfaces"]] == [s["name"] for s in whole["surfaces"]]
        found.update(_triangles_by_object(result, blobs))
        summaries.update({summary["id"]: summary for summary in result["objects"]})
    assert found.keys() == expected.keys()
    for object_id, triangles in expected.items():
        assert found[object_id] == triangles, object_id
    assert summaries == {summary["id"]: summary for summary in whole["objects"]}


async def test_a_part_outside_the_tiles_parts_and_a_second_part_of_another_kind_are_refused(saved_boxes):
    wire, _seconds = await _open(saved_boxes, "refused.coypub")
    tile = await _dense_tile(wire)
    first, _blobs = await _part(wire, tile, 0)
    place = {"kind": "models", "tx": tile["tx"], "ty": tile["ty"]}
    message = await wire.refused("context.mesh", {**place, "part": first["parts"]})
    assert f"answered in {first['parts']} part(s)" in message
    await wire.refused("context.mesh", {**place, "part": -1})
    buildings = {"kind": "buildings", "tx": tile["tx"], "ty": tile["ty"]}
    result = await wire.ok("context.mesh", buildings)
    assert (result["part"], result["parts"]) == (0, 1)
    await wire.refused("context.mesh", {**buildings, "part": 1})


async def test_opening_the_saved_20000_product_project_takes_at_most_5_s_and_its_parts_3_s(saved_boxes):
    opens_ms: list[float] = []
    parts_ms: list[float] = []
    with measuring():
        for attempt in range(3):
            wire, seconds = await _open(saved_boxes, f"timed-{attempt}.coypub")
            opens_ms.append(seconds * 1000.0)
            tile = await _dense_tile(wire)
            first, _blobs = await _part(wire, tile, 0)
            started = time.perf_counter()
            for part in range(1, first["parts"]):
                await _part(wire, tile, part)
            parts_ms.append((time.perf_counter() - started) * 1000.0)
    print(f"\nopen {opens_ms} ms, the parts after the first {parts_ms} ms")
    assert_median_within_budget(opens_ms, OPEN_BUDGET_MS, "open of a saved 20 000-product project")
    assert_median_within_budget(parts_ms, PARTS_BUDGET_MS, "the parts of the dense tile after the first")


async def test_the_scene_export_reads_every_part_of_a_split_tile(saved_boxes):
    wire, _seconds = await _open(saved_boxes, "gltf.coypub")
    tile = await _dense_tile(wire)
    plan = SimpleNamespace(layers=frozenset({"context"}), variant_id="")
    layers = await gltf_views._wire_layers(wire.session, wire.project, plan)
    entity = f"models {tile['tx']}/{tile['ty']}"
    replies = [reply for reply in layers["context"] if reply.entity == entity]
    assert not any(reply.refused for reply in replies)
    assert [reply.reply["part"] for reply in replies] == list(range(replies[0].reply["parts"]))
    assert len(replies) >= 2
    exported = sum(len(reply.reply["objects"]) for reply in replies)
    assert exported == tile["features"]


# --- a product too large to draw ---------------------------------------------------------------------------


async def test_a_product_too_large_to_draw_is_imported_with_a_keyed_warning_and_left_out_of_its_tile(
    monkeypatch,
):
    limit = 20  # the georeferenced fixture's wall with an opening has 32 triangles, its other products 12
    monkeypatch.setattr(ifc_reader, "MAX_DRAWN_TRIANGLES", limit)
    monkeypatch.setattr(server_context, "MAX_DRAWN_TRIANGLES", limit)
    wire = Wire()
    await wire.ok("project.new", {"crs": "EPSG:5514"})
    imported = await wire.ok("import.run", {"kind": "models", "path": str(GEOREF), "settings": {}})
    (entry,) = wire.project.sources.values()
    products = list(entry.payloads.values())
    over = [p for p in products if p.triangle_count > limit]
    assert 0 < len(over) < len(products)
    assert imported["added"] == len(products)
    warning = render(MODEL_MESSAGES, "context.product_frame_too_large", {"count": len(over), "limit": limit})
    assert warning in imported["warnings"]
    tile = (await wire.ok("context.tiles", {"kind": "models"}))["tiles"][0]
    result = await wire.ok("context.mesh", {"kind": "models", "tx": tile["tx"], "ty": tile["ty"]})
    assert result["parts"] == 1
    assert {summary["global_id"] for summary in result["objects"]} == {
        p.key for p in products if p.triangle_count <= limit
    }
    assert result["skipped"] == len(over)
