"""T-152: `context.mesh {kind: vegetation}` over the dispatcher: the canopy surfaces, the instance sets and
their GUIDs, the settings and their refusals, save and open, and `session.ping` during a bake of 50 000
trees.

The tests drive the real handlers through `Wire` (test_document_edits) with an alignment placed in the
project, so the band exists. Synthetic woods, points and rows, written by the tests.
"""

from __future__ import annotations

import asyncio
import threading
import time
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from coypu_io_gis.sources import registry
from coypu_io_gis.terrain import register_builtin_readers
from coypu_io_gis.vector import register_vector_readers
from coypu_io_mesh.context_mesh import MESH_BUILDERS
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.geometry.horizontal import HorizontalAlignment
from coypu_kernel.geometry.line import Line
from coypu_model import vegetation as veg
from coypu_model.sources import SourceKind
from coypu_protocol import messages
from coypu_server.session import AlignmentEntry
from fixtures.synthetic.vector import write_geojson
from test_document_edits import Wire

E0, N0 = 512.0 * -1458, 512.0 * -2004  # the south-west corner of tile (-1458, -2004), as the mesh tests use
TILE = (-1458, -2004)


@pytest.fixture(autouse=True)
def vector_readers(monkeypatch):
    monkeypatch.setattr(registry, "_READERS", {})
    register_builtin_readers()
    register_vector_readers()


def _square(size: float, offset_e: float, offset_n: float, key: str, props: dict[str, Any]) -> dict[str, Any]:
    e, n = E0 + offset_e, N0 + offset_n
    ring = [[e, n], [e + size, n], [e + size, n + size], [e, n + size], [e, n]]
    return {"type": "Feature", "id": key, "geometry": {"type": "Polygon", "coordinates": [ring]},
            "properties": props}  # fmt: skip


def _woods_scene(tmp_path: Path, woods: int = 1) -> Path:
    """`woods` woodland squares covering tile (-1458, -2004), a point tree and a 80 m tree row inside it."""
    features = [_square(512.0, 0.0, 0.0, f"w{index}", {"landuse": "forest"}) for index in range(woods)]
    features.append(
        {
            "type": "Feature",
            "id": "p",
            "geometry": {"type": "Point", "coordinates": [E0 + 40.0, N0 + 40.0]},
            "properties": {"natural": "tree", "height": "9"},
        }  # fmt: skip
    )
    features.append(
        {
            "type": "Feature",
            "id": "r",
            "geometry": {"type": "LineString", "coordinates": [[E0 + 60, N0 + 480], [E0 + 140, N0 + 480]]},
            "properties": {"natural": "tree_row"},
        }  # fmt: skip
    )
    return write_geojson(tmp_path / "vegetation.geojson", {"type": "FeatureCollection", "features": features})


def _alignment() -> Alignment:
    """A straight alignment east through the middle of the tile, longer than the tile on both sides."""
    return Alignment.flat(HorizontalAlignment((Line(E0 - 100.0, N0 + 256.0, 0.0, 1200.0),)))


async def _wire(with_alignment: bool = True) -> Wire:
    wire = Wire()
    await wire.ok("project.new", {"crs": "EPSG:5514"})
    if with_alignment:
        wire.project.alignments["a"] = AlignmentEntry(_alignment())
        # memory was changed by hand, past the commands: the next write puts it into the working copy, so a
        # save keeps the alignment (an import records only the rows it touches, T-166 B2)
        wire.project.working_copy_stale = True
    return wire


async def _import(wire: Wire, path: Path, **settings: Any) -> dict[str, Any]:
    body = {"settings": {"horizontal_crs": "EPSG:5514", **settings}, "kind": "vegetation", "path": str(path)}
    return await wire.ok("import.run", body)


async def _mesh(wire: Wire):
    return await wire.call("context.mesh", {"kind": "vegetation", "tx": TILE[0], "ty": TILE[1]})


def _instance_count(result: dict[str, Any]) -> int:
    return sum(instance["count"] for instance in result["instances"])


# --- the answer ---


async def test_the_canopy_and_the_instance_sets_come_back_with_the_guids_of_the_tile(tmp_path):
    wire = await _wire()
    await _import(wire, _woods_scene(tmp_path))
    tile = await wire.ok("context.tile", {"kind": "vegetation", "tx": TILE[0], "ty": TILE[1]})
    reply, blobs, _events = await _mesh(wire)
    assert reply.type == "res", reply.error
    result = reply.result
    assert [s["name"] for s in result["surfaces"]] == ["canopy_top", "canopy_edge"]
    assert [s["material"] for s in result["surfaces"]] == ["canopy", "canopy_edge"]
    assert {i["model"] for i in result["instances"]} == {"tree_broadleaf"}
    tile_ids = {feature["id"] for feature in tile["features"]}
    assert {obj["id"] for obj in result["objects"]} == tile_ids and len(tile_ids) == 3
    assert result["skipped"] == 0 and result["roofless"] == 0 and result["thinned"] is False
    for surface in result["surfaces"]:
        assert f"{surface['name']}.object_ranges" in blobs
        ranges = np.asarray(blobs[f"{surface['name']}.object_ranges"], dtype="<i4")
        assert len(ranges) == len(result["objects"]) + 1
    transforms = np.asarray(blobs["tree_broadleaf.transforms"]).reshape(-1, 12)
    assert transforms.shape[0] == _instance_count(result)


async def test_a_point_tree_summary_takes_its_height_attribute_and_its_crown_from_it(tmp_path):
    wire = await _wire()
    await _import(wire, _woods_scene(tmp_path))
    reply, _blobs, _events = await _mesh(wire)
    point = next(obj for obj in reply.result["objects"] if obj.get("height_rule") == "attribute")
    assert point["height_m"] == pytest.approx(9.0)
    assert point["crown_m"] == pytest.approx(9.0 * veg.CROWN_RATIO)


async def test_an_object_summary_of_a_woodland_carries_its_canopy_height_and_its_tree_count(tmp_path):
    wire = await _wire()
    await _import(wire, _woods_scene(tmp_path))
    reply, _blobs, _events = await _mesh(wire)
    woodland = next(obj for obj in reply.result["objects"] if obj["subclass"] == "")
    assert woodland["height_rule"] == "default" and woodland["height_m"] == pytest.approx(15.0)
    assert woodland["trees"] > 0 and woodland["area_m2"] == pytest.approx(512.0 * 512.0)


async def test_a_tile_with_no_alignment_is_all_canopy_and_no_woodland_tree(tmp_path):
    wire = await _wire(with_alignment=False)
    woods = write_geojson(
        tmp_path / "woods.geojson",
        {"type": "FeatureCollection", "features": [_square(512.0, 0.0, 0.0, "w", {"landuse": "forest"})]},
    )
    await _import(wire, woods)
    reply, _blobs, _events = await _mesh(wire)
    assert reply.result["instances"] == []
    assert [s["name"] for s in reply.result["surfaces"]] == ["canopy_top", "canopy_edge"]


# --- the settings ---


@pytest.mark.parametrize(
    ("setting", "value"),
    [("near_band_m", 1500.0), ("near_band_m", -1.0), ("tree_spacing_m", 2.0), ("tree_spacing_m", 31.0)],
)
async def test_a_setting_out_of_its_range_is_refused_with_bad_params_naming_it(tmp_path, setting, value):
    wire = await _wire()
    message = await wire.refused(
        "import.run",
        {
            "settings": {"horizontal_crs": "EPSG:5514", setting: value},
            "kind": "vegetation",
            "path": str(_woods_scene(tmp_path)),
        },
    )
    assert setting in message


async def test_the_two_settings_survive_save_and_open_and_the_mesh_is_the_same(tmp_path):
    wire = await _wire()
    imported = await _import(wire, _woods_scene(tmp_path), near_band_m=300.0, tree_spacing_m=12.0)
    before, before_blobs, _ = await _mesh(wire)
    target = tmp_path / "project.coypub"
    saved = await wire.ok("project.save", {"path": str(target)})
    assert saved is not None
    await wire.ok("project.open", {"path": str(target)})
    after, after_blobs, _ = await _mesh(wire)
    assert after.result == before.result
    assert {name: bytes(value) for name, value in after_blobs.items()} == {
        name: bytes(value) for name, value in before_blobs.items()
    }
    got = await wire.ok("source.get", {"source_id": imported["source_id"]})
    assert got["settings"]["near_band_m"] == 300.0 and got["settings"]["tree_spacing_m"] == 12.0


# --- AC7: the bake is off the loop ---


async def test_session_ping_answers_while_a_tile_of_50000_trees_bakes(tmp_path, monkeypatch):
    real = MESH_BUILDERS[SourceKind.VEGETATION]
    started = threading.Event()
    release = threading.Event()

    def held(draped, context):
        started.set()
        release.wait(20.0)
        return real(draped, context)

    monkeypatch.setitem(MESH_BUILDERS, SourceKind.VEGETATION, held)
    wire = await _wire()
    await _import(wire, _woods_scene(tmp_path, woods=2), near_band_m=1000.0, tree_spacing_m=3.0)
    mesh_task = asyncio.ensure_future(_mesh(wire))
    for _ in range(500):
        if started.is_set():
            break
        await asyncio.sleep(0.02)
    assert started.is_set()
    began = time.perf_counter()
    ping_reply, _blobs, _events = await wire.call("session.ping")
    latency = time.perf_counter() - began
    assert ping_reply.type == "res"
    assert not mesh_task.done()
    release.set()
    reply, _blobs, _events = await asyncio.wait_for(mesh_task, 60.0)
    assert reply.type == "res", reply.error
    assert _instance_count(reply.result) >= 50_000
    assert reply.result["thinned"] is False
    assert latency < 5.0


# --- S1: the cache follows the alignments ---


async def test_an_alignment_added_after_a_bake_reaches_the_next_bake_so_the_band_appears(tmp_path):
    wire = await _wire(with_alignment=False)
    await _import(wire, _woods_scene(tmp_path))
    before, _blobs, _events = await _mesh(wire)
    woodland_before = next(obj for obj in before.result["objects"] if obj["subclass"] == "")
    assert woodland_before["trees"] == 0
    wire.project.alignments["a"] = AlignmentEntry(_alignment())
    after, _blobs, _events = await _mesh(wire)
    woodland = next(obj for obj in after.result["objects"] if obj["subclass"] == "")
    assert woodland["trees"] > 0
    assert _instance_count(after.result) > _instance_count(before.result)


# --- the cap on the wire ---


async def test_a_tile_over_the_cap_reports_thinned_on_the_wire_and_stays_within_it(tmp_path, monkeypatch):
    monkeypatch.setattr(veg, "MAX_TREES_PER_TILE", 40)
    wire = await _wire()
    await _import(wire, _woods_scene(tmp_path), near_band_m=1000.0, tree_spacing_m=3.0)
    reply, _blobs, _events = await _mesh(wire)
    assert reply.type == "res", reply.error
    assert reply.result["thinned"] is True
    assert _instance_count(reply.result) <= 40


# --- the method text ---


def _mesh_method():
    return next(spec for spec in messages.METHODS if spec.name == "context.mesh")


def test_the_context_mesh_text_states_the_cap_the_code_uses():
    summary = _mesh_method().summary
    assert messages.MAX_TREES_PER_TILE == veg.MAX_TREES_PER_TILE
    assert f"{veg.MAX_TREES_PER_TILE:,}" in summary
    assert "MAX_TREES_PER_TILE" in summary


@pytest.mark.parametrize(
    "key",
    ["height_m", "height_rule", "inputs", "area_m2", "trees", "crown_m", "length_m", "thinned", "roofless"],
)
def test_the_context_mesh_text_names_each_summary_key_it_describes(key):
    assert f"`{key}`" in _mesh_method().summary


# --- F1: only the vegetation follows the alignments; the other kinds keep their digests and their meshes ---


def _buildings_and_water(tmp_path: Path) -> tuple[Path, Path]:
    """One building and one river, both inside tile (-1458, -2004), written by the test."""
    buildings = write_geojson(
        tmp_path / "buildings.geojson",
        {"type": "FeatureCollection", "features": [_square(60.0, 100.0, 100.0, "b1", {"building": "yes"})]},
    )
    river = {
        "type": "Feature",
        "id": "river",
        "geometry": {
            "type": "LineString",
            "coordinates": [[E0 + 200.0, N0 + 200.0], [E0 + 400.0, N0 + 200.0]],
        },
        "properties": {"waterway": "river"},
    }  # fmt: skip
    water = write_geojson(tmp_path / "water.geojson", {"type": "FeatureCollection", "features": [river]})
    return buildings, water


async def _three_kinds(tmp_path: Path, with_alignment: bool = True) -> Wire:
    wire = await _wire(with_alignment=with_alignment)
    await _import(wire, _woods_scene(tmp_path))
    buildings, water = _buildings_and_water(tmp_path)
    for kind, path in (("buildings", buildings), ("water", water)):
        await wire.ok(
            "import.run", {"settings": {"horizontal_crs": "EPSG:5514"}, "kind": kind, "path": str(path)}
        )
    return wire


async def _listed(wire: Wire) -> dict[tuple[str, int, int], str]:
    result = await wire.ok("context.tiles", {})
    return {(tile["kind"], tile["tx"], tile["ty"]): tile["digest"] for tile in result["tiles"]}


async def test_adding_an_alignment_changes_the_vegetation_digests_and_no_other(tmp_path):
    wire = await _three_kinds(tmp_path, with_alignment=False)
    before = await _listed(wire)
    wire.project.alignments["b"] = AlignmentEntry(_alignment())
    after = await _listed(wire)
    vegetation = [key for key in before if key[0] == "vegetation"]
    assert vegetation, "the woods must be listed as vegetation tiles"
    assert all(after[key] != before[key] for key in vegetation)
    assert {key: digest for key, digest in after.items() if key[0] != "vegetation"} == {
        key: digest for key, digest in before.items() if key[0] != "vegetation"
    }


async def test_adding_an_alignment_bakes_only_the_vegetation_mesh_again(tmp_path, monkeypatch):
    wire = await _three_kinds(tmp_path, with_alignment=False)
    calls = {"buildings": 0, "vegetation": 0, "water": 0}
    for kind in (SourceKind.BUILDINGS, SourceKind.VEGETATION, SourceKind.WATER):
        real = MESH_BUILDERS[kind]

        def counting(draped, context, _real=real, _name=kind.value):
            calls[_name] += 1
            return _real(draped, context)

        monkeypatch.setitem(MESH_BUILDERS, kind, counting)
    for kind in ("buildings", "vegetation", "water"):
        await wire.ok("context.mesh", {"kind": kind, "tx": TILE[0], "ty": TILE[1]})
    assert calls == {"buildings": 1, "vegetation": 1, "water": 1}
    wire.project.alignments["b"] = AlignmentEntry(_alignment())
    for kind in ("buildings", "vegetation", "water"):
        await wire.ok("context.mesh", {"kind": kind, "tx": TILE[0], "ty": TILE[1]})
    assert calls == {"buildings": 1, "vegetation": 2, "water": 1}


async def test_renaming_an_alignment_keeps_every_digest(tmp_path):
    wire = await _three_kinds(tmp_path)
    before = await _listed(wire)
    await wire.ok("alignment.update", {"alignment_id": "a", "name": "Renamed track"})
    assert await _listed(wire) == before


async def test_replacing_an_alignment_under_the_same_id_changes_the_vegetation_digests(tmp_path):
    wire = await _three_kinds(tmp_path)
    before = await _listed(wire)
    moved = Alignment.flat(HorizontalAlignment((Line(E0 - 100.0, N0 + 300.0, 0.0, 1200.0),)))
    wire.project.alignments["a"] = AlignmentEntry(moved)
    after = await _listed(wire)
    vegetation = [key for key in before if key[0] == "vegetation"]
    assert vegetation and all(after[key] != before[key] for key in vegetation)
    assert {key: digest for key, digest in after.items() if key[0] != "vegetation"} == {
        key: digest for key, digest in before.items() if key[0] != "vegetation"
    }
