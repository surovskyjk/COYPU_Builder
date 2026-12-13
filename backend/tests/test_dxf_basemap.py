"""T-183 Part A and B, the base map as a source: heights (file, drape, flat, and the default rule), the tiles
that
`basemap.get` returns, and `source.update` with `hidden_layers` (set, refused, undone).

The drawings and the survey are written at test time into the pytest folder. Heights are checked against an
analytic plane, so the expected value never comes from the code under test.
"""

from __future__ import annotations

from pathlib import Path

import ezdxf
import numpy as np
import pytest

from coypu_document import codec
from coypu_io_gis.sources import registry
from coypu_io_gis.sources.runner import run_import
from coypu_io_gis.vector import register_vector_readers
from coypu_kernel.crs import BasePoint, ProjectCRS
from coypu_kernel.terrain_surface import TerrainStack, surface_for_source
from coypu_model.sources import ImportSettings, SourceKind
from coypu_protocol.codec import frame_size
from coypu_server.basemap import NO_TERRAIN_WARNING, build_tiles, resolve_height_mode
from coypu_server.session import SourceEntry
from test_document_edits import Wire
from test_dxf_terrain import grid_points, plane, write_survey

UTM = "EPSG:32633"
BASE = BasePoint(1200.0, 2200.0, 100.0)


@pytest.fixture(autouse=True)
def readers(monkeypatch):
    monkeypatch.setattr(registry, "_READERS", {})
    register_vector_readers()


def write_drawing(
    path: Path,
    lines: list[tuple[tuple[float, float, float], tuple[float, float, float]]],
    texts=(),
    layer: str = "ROADS",
) -> None:
    doc = ezdxf.new("R2013")
    doc.header["$INSUNITS"] = 6
    msp = doc.modelspace()
    for start, end in lines:
        msp.add_line(start, end, dxfattribs={"layer": layer})
    for anchor, text in texts:
        msp.add_text(text, dxfattribs={"height": 2.0, "layer": "NAMES", "insert": anchor})
    doc.saveas(path)


def drawing(path: Path, **kwargs) -> object:
    return run_import(
        path,
        SourceKind.BASEMAP,
        ImportSettings(horizontal_crs=UTM, **kwargs),
        ProjectCRS(UTM),
        {},
        format_id="dxf",
    )


def world_heights(tile, base: BasePoint) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """East, north and height of a tile's line vertices, rebuilt from the tile-local floats and the origin."""
    godot = tile.line_xyz.astype(np.float64) + np.asarray(tile.origin, dtype=np.float64)
    east = godot[:, 0] + base.easting
    height = godot[:, 1] + base.height
    north = base.northing - godot[:, 2]
    return east, north, height


def survey_surface(tmp_path: Path) -> TerrainStack:
    grid = grid_points(41, 10.0, (1000.0, 2000.0))
    path = tmp_path / "survey_grid.dxf"
    write_survey(path, grid)
    outcome = run_import(
        path, SourceKind.TERRAIN, ImportSettings(horizontal_crs=UTM), ProjectCRS(UTM), {}, format_id="dxf"
    )
    return TerrainStack((surface_for_source(list(outcome.payloads.values())),))


def test_a_draped_line_follows_the_terrain_within_1mm(tmp_path):
    stack = survey_surface(tmp_path)
    path = tmp_path / "road.dxf"
    write_drawing(path, [((1010.0, 2010.0, 0.0), (1390.0, 2390.0, 0.0))])
    outcome = drawing(path)
    payloads = list(outcome.payloads.values())
    tiles = build_tiles(payloads, ImportSettings(height_mode="drape"), stack, BASE)
    assert tiles.height_mode == "drape"
    checked = 0
    for tile in tiles.tiles.values():
        east, north, height = world_heights(tile, BASE)
        expected = plane(east, north)
        assert np.max(np.abs(height - expected)) <= 0.001
        checked += len(east)
    assert checked > 100  # the 540 m line densified at 5 m: well over a hundred vertices


def test_the_default_height_rule_is_drape_for_zero_z_with_or_without_terrain(tmp_path):
    flat_file = tmp_path / "flat.dxf"
    write_drawing(flat_file, [((1010.0, 2010.0, 0.0), (1390.0, 2390.0, 0.0))])
    raised = tmp_path / "raised.dxf"
    write_drawing(raised, [((1010.0, 2010.0, 5.0), (1390.0, 2390.0, 5.0))])
    flat_payloads = list(drawing(flat_file).payloads.values())
    raised_payloads = list(drawing(raised).payloads.values())
    assert resolve_height_mode(ImportSettings(), flat_payloads) == "drape"
    assert resolve_height_mode(ImportSettings(), raised_payloads) == "file"
    assert resolve_height_mode(ImportSettings(height_mode="flat"), flat_payloads) == "flat"
    assert resolve_height_mode(ImportSettings(height_mode="file"), flat_payloads) == "file"


def test_zero_z_without_terrain_lies_flat_at_the_base_height_and_says_so(tmp_path):
    path = tmp_path / "flat.dxf"
    write_drawing(path, [((1010.0, 2010.0, 0.0), (1390.0, 2390.0, 0.0))])
    tiles = build_tiles(list(drawing(path).payloads.values()), ImportSettings(), None, BASE)
    assert tiles.height_mode == "drape"
    assert NO_TERRAIN_WARNING in tiles.warnings
    for tile in tiles.tiles.values():
        _east, _north, height = world_heights(tile, BASE)
        assert np.allclose(height, BASE.height, atol=1e-4)


def test_the_file_heights_are_the_drawing_z_and_the_flat_mode_uses_one_value(tmp_path):
    path = tmp_path / "raised.dxf"
    write_drawing(path, [((1010.0, 2010.0, 5.0), (1390.0, 2390.0, 5.0))])
    payloads = list(drawing(path).payloads.values())
    file_tiles = build_tiles(payloads, ImportSettings(height_mode="file"), None, BASE)
    for tile in file_tiles.tiles.values():
        _east, _north, height = world_heights(tile, BASE)
        assert np.allclose(height, 5.0, atol=1e-4)
    flat_tiles = build_tiles(payloads, ImportSettings(height_mode="flat", flat_height_m=42.0), None, BASE)
    for tile in flat_tiles.tiles.values():
        _east, _north, height = world_heights(tile, BASE)
        assert np.allclose(height, 42.0, atol=1e-4)


def test_a_vertex_outside_the_terrain_lies_at_the_base_height_and_is_warned(tmp_path):
    stack = survey_surface(tmp_path)
    path = tmp_path / "far.dxf"
    write_drawing(path, [((9000.0, 9000.0, 7.0), (9100.0, 9000.0, 7.0))])
    payloads = list(drawing(path).payloads.values())
    tiles = build_tiles(payloads, ImportSettings(height_mode="drape"), stack, BASE)
    assert any("outside the terrain" in warning for warning in tiles.warnings)
    assert NO_TERRAIN_WARNING not in tiles.warnings
    for tile in tiles.tiles.values():
        _east, _north, height = world_heights(tile, BASE)
        assert np.allclose(height, BASE.height, atol=1e-4)


def test_the_layers_and_their_primitives_are_indexed_by_name(tmp_path):
    path = tmp_path / "two_layers.dxf"
    doc = ezdxf.new("R2013")
    doc.header["$INSUNITS"] = 6
    msp = doc.modelspace()
    msp.add_line((1010.0, 2010.0), (1020.0, 2010.0), dxfattribs={"layer": "ROADS", "color": 1})
    msp.add_line((1030.0, 2010.0), (1040.0, 2010.0), dxfattribs={"layer": "WATER", "color": 5})
    msp.add_text("Bridge", dxfattribs={"height": 1.5, "layer": "NAMES", "insert": (1015.0, 2012.0)})
    doc.saveas(path)
    tiles = build_tiles(list(drawing(path).payloads.values()), ImportSettings(height_mode="file"), None, BASE)
    assert [layer.name for layer in tiles.layers] == ["NAMES", "ROADS", "WATER"]
    assert tiles.layer_index == {"NAMES": 0, "ROADS": 1, "WATER": 2}
    # the ROADS line sits in tile (1, 3) and the WATER line past the tile edge at 1024 m, in tile (2, 3)
    assert sorted(set(np.concatenate([t.segment_layer for t in tiles.tiles.values()]).tolist())) == [1, 2]
    text_tile = next(t for t in tiles.tiles.values() if t.strings)
    assert text_tile.strings == ("Bridge",)
    assert text_tile.text_height.tolist() == [pytest.approx(1.5)]


async def test_basemap_get_returns_tiles_whose_segments_index_their_vertices(tmp_path):
    wire = Wire()
    await wire.ok("project.new", {"crs": UTM})
    wire.project.base_point = BASE
    path = tmp_path / "wire.dxf"
    write_drawing(
        path, [((1010.0, 2010.0, 3.0), (1390.0, 2390.0, 3.0))], texts=[((1100.0, 2100.0), "Parcel 7")]
    )
    outcome = drawing(path)
    entry = SourceEntry(outcome.dataset, outcome.payloads, outcome.warnings, None, outcome.resolution_m)
    wire.project.sources[outcome.dataset.id] = entry
    reply, blobs, _events = await wire.call("basemap.get", {"source_id": outcome.dataset.id})
    assert reply.type == "res", reply.error
    result = reply.result
    assert [layer["name"] for layer in result["layers"]] == ["NAMES", "ROADS"]
    tiles = result["tiles"]
    assert sum(t["vertex_count"] for t in tiles) == len(blobs["line_xyz"])
    assert blobs["line_xyz"].dtype == np.float32 and blobs["line_xyz"].shape[1] == 3
    assert blobs["line_rgba"].dtype == np.uint8 and blobs["line_rgba"].shape[1] == 4
    assert blobs["segments"].shape[1] == 2
    assert blobs["segments"].max() < len(blobs["line_xyz"])
    assert set(np.unique(blobs["segment_layer"]).tolist()) <= {0, 1}
    assert [s for t in tiles for s in t["texts"]] == ["Parcel 7"]
    assert len(blobs["text_xyz"]) == 1 and blobs["text_height"].dtype == np.float32


async def _roads_hidden(wire: Wire, source_id: str) -> tuple[tuple[str, ...], list[bool], list[int]]:
    """The source's hidden layers, the `hidden` flag `basemap.get` gives the ROADS layer, and the layer
    index of each segment it serves, which the client hides by."""
    reply, blobs, _events = await wire.call("basemap.get", {"source_id": source_id})
    assert reply.type == "res", reply.error
    flags = [layer["hidden"] for layer in reply.result["layers"] if layer["name"] == "ROADS"]
    settings = wire.project.sources[source_id].dataset.settings
    return settings.hidden_layers, flags, sorted(set(blobs["segment_layer"].tolist()))


async def test_source_update_hides_a_layer_and_undo_shows_it_again(tmp_path):
    """T-183, checked again by T-200 item 4: the hide is a command, so an undo brings the shown layer back and
    a redo hides it again, while the drawing's records stay as they were."""
    wire = Wire()
    await wire.ok("project.new", {"crs": UTM})
    wire.project.base_point = BASE
    path = tmp_path / "toggle.dxf"
    write_drawing(path, [((1010.0, 2010.0, 0.0), (1020.0, 2010.0, 0.0))])
    params = {"path": str(path), "kind": "basemap", "format_id": "dxf", "settings": {"horizontal_crs": UTM}}
    source_id = (await wire.ok("import.run", params))["source_id"]
    payloads = dict(wire.project.sources[source_id].payloads)
    shown = await _roads_hidden(wire, source_id)
    assert shown[:2] == ((), [False])
    hidden = await wire.ok("source.update", {"source_id": source_id, "hidden_layers": ["ROADS"]})
    assert hidden["hidden_layers"] == ["ROADS"]
    assert [layer["hidden"] for layer in hidden["layers"] if layer["name"] == "ROADS"] == [True]
    assert await _roads_hidden(wire, source_id) == (("ROADS",), [True], shown[2])
    await wire.ok("history.undo")
    assert await _roads_hidden(wire, source_id) == shown
    assert wire.project.sources[source_id].payloads.keys() == payloads.keys()
    await wire.ok("history.redo")
    assert await _roads_hidden(wire, source_id) == (("ROADS",), [True], shown[2])
    await wire.ok("source.update", {"source_id": source_id, "hidden_layers": []})
    assert await _roads_hidden(wire, source_id) == shown


def test_hidden_layers_are_part_of_the_saved_settings_and_come_back_on_read():
    """A source's settings are the record a save writes (`coypub` encodes the dataset with them), so the
    hidden layers survive the round trip the reopen makes."""
    settings = ImportSettings(horizontal_crs=UTM, hidden_layers=("ROADS", "WATER"))
    encoded, blobs = codec.encode(settings)
    assert codec.decode(ImportSettings, encoded, blobs).hidden_layers == ("ROADS", "WATER")
    unset, _ = codec.encode(ImportSettings(horizontal_crs=UTM))
    assert codec.decode(ImportSettings, unset, {}).hidden_layers == ()


PAGE_BYTES = 64 * 1024  # the smallest page a client may ask for


def write_polylines(path: Path, lines: list[tuple[float, int]]) -> None:
    """One polyline per (first easting, vertex count), its vertices 0.4 m apart, on layer ROADS."""
    doc = ezdxf.new("R2013")
    doc.header["$INSUNITS"] = 6
    msp = doc.modelspace()
    for easting, count in lines:
        msp.add_lwpolyline([(easting + 0.4 * k, 2010.0) for k in range(count)], dxfattribs={"layer": "ROADS"})
    doc.saveas(path)


async def attach_basemap(wire: Wire, path: Path) -> str:
    await wire.ok("project.new", {"crs": UTM})
    wire.project.base_point = BASE
    outcome = drawing(path)
    wire.project.sources[outcome.dataset.id] = SourceEntry(
        outcome.dataset, outcome.payloads, outcome.warnings, None, outcome.resolution_m
    )
    return outcome.dataset.id


async def fetch_pages(wire: Wire, source_id: str, max_bytes: int) -> list[tuple[dict, dict]]:
    pages = []
    offset = 0
    while True:
        reply, blobs, _events = await wire.call(
            "basemap.get", {"source_id": source_id, "offset": offset, "max_bytes": max_bytes}
        )
        assert reply.type == "res", reply.error
        pages.append((reply.result, blobs))
        offset = reply.result["next_offset"]
        if offset is None:
            return pages


def reassemble(pages: list[tuple[dict, dict]]) -> tuple[list[tuple], dict[str, np.ndarray]]:
    """The tiles of every page in order (keys and counts), and the blobs joined as one unpaged reply joins
    them: each page's segments are moved past the vertices of the pages before it."""
    tiles: list[tuple] = []
    joined: dict[str, list[np.ndarray]] = {}
    vertices = 0
    for result, blobs in pages:
        for info in result["tiles"]:
            tiles.append(
                (
                    info["tx"],
                    info["ty"],
                    tuple(info["origin"]),
                    info["vertex_count"],
                    info["segment_count"],
                    info["point_count"],
                    info["text_count"],
                    tuple(info["texts"]),
                )
            )
        for name, array in blobs.items():
            if name == "segments":
                array = array + np.int32(vertices)
            joined.setdefault(name, []).append(array)
        vertices += len(blobs["line_xyz"])
    return tiles, {name: np.concatenate(parts) for name, parts in joined.items()}


async def test_paging_reassembles_exactly_the_unpaged_tiles(tmp_path):
    wire = Wire()
    path = tmp_path / "paged.dxf"
    write_polylines(path, [(1000.0 + 600.0 * i, 1000) for i in range(8)])
    source_id = await attach_basemap(wire, path)
    unpaged = await fetch_pages(wire, source_id, 8 * 1024 * 1024)
    paged = await fetch_pages(wire, source_id, PAGE_BYTES)
    assert len(unpaged) == 1 and unpaged[0][0]["next_offset"] is None
    assert len(paged) > 1
    total = unpaged[0][0]["total_tiles"]
    assert total == paged[0][0]["total_tiles"] == 8
    assert sum(len(result["tiles"]) for result, _ in paged) == total
    tiles_a, blobs_a = reassemble(unpaged)
    tiles_b, blobs_b = reassemble(paged)
    assert tiles_a == tiles_b
    assert blobs_a.keys() == blobs_b.keys()
    for name in blobs_a:
        assert blobs_a[name].dtype == blobs_b[name].dtype, name
        assert np.array_equal(blobs_a[name], blobs_b[name]), name


async def test_no_page_exceeds_max_bytes_except_a_lone_oversized_tile(tmp_path):
    wire = Wire()
    path = tmp_path / "oversized.dxf"
    # eight tiles of about 26 KB, and one tile of 6000 vertices that is larger than a 64 KiB page
    write_polylines(path, [(1000.0 + 600.0 * i, 1000) for i in range(8)] + [(6000.0, 6000)])
    source_id = await attach_basemap(wire, path)
    pages = await fetch_pages(wire, source_id, PAGE_BYTES)
    seen = 0
    for result, blobs in pages:
        size = frame_size(result, blobs)
        if len(result["tiles"]) == 1 and size > PAGE_BYTES:
            assert result["tiles"][0]["vertex_count"] > 5000  # the lone oversized tile, returned alone
        else:
            assert size <= PAGE_BYTES, size
        seen += len(result["tiles"])
    assert seen == pages[0][0]["total_tiles"] == 9


async def test_the_page_offset_and_budget_are_validated(tmp_path):
    wire = Wire()
    path = tmp_path / "validated.dxf"
    write_polylines(path, [(1000.0, 10)])
    source_id = await attach_basemap(wire, path)
    past, _, _ = await wire.call("basemap.get", {"source_id": source_id, "offset": 5})
    assert past.type == "err"
    small, _, _ = await wire.call("basemap.get", {"source_id": source_id, "max_bytes": 1024})
    assert small.type == "err"
    beyond, _, _ = await wire.call("basemap.get", {"source_id": source_id, "offset": -1})
    assert beyond.type == "err"
    last, _, _ = await wire.call("basemap.get", {"source_id": source_id, "offset": 1})
    assert last.type == "res" and last.result["tiles"] == [] and last.result["next_offset"] is None


def _edit_drawing(path: Path, edit) -> None:
    """Re-saves a drawing with one edit. ezdxf keeps every other entity's handle, so the keys do not move."""
    doc = ezdxf.readfile(path)
    edit(doc.modelspace())
    doc.saveas(path)


def six_lines(path: Path) -> None:
    write_drawing(
        path, [((1000.0 + 20.0 * k, 2000.0, 0.0), (1010.0 + 20.0 * k, 2000.0, 0.0)) for k in range(6)]
    )


async def test_a_moved_line_is_one_changed_object_and_every_other_object_keeps_its_guid(tmp_path):
    wire = Wire()
    await wire.ok("project.new", {"crs": UTM})
    path = tmp_path / "moving.dxf"
    six_lines(path)
    params = {"path": str(path), "kind": "basemap", "settings": {"horizontal_crs": UTM}, "name": "Moving"}
    first = await wire.ok("import.run", params)
    source_id = first["source_id"]
    before = {o.key: o.id for o in wire.project.sources[source_id].dataset.objects}
    assert len(before) == 7  # six lines and the layer record that colours them
    moved_key = next(e.dxf.handle for e in ezdxf.readfile(path).modelspace() if e.dxf.start.x == 1040.0)

    def move(msp) -> None:
        next(e for e in msp if e.dxf.start.x == 1040.0).dxf.end = (1045.0, 2000.0, 0.0)

    _edit_drawing(path, move)
    second = await wire.ok("import.run", {**params, "reimport_of": source_id})
    assert second["source_id"] == source_id
    changes = second["changes"]
    assert (changes["added_count"], changes["changed_count"], changes["removed_count"]) == (0, 1, 0)
    assert changes["unchanged_count"] == 6  # five lines and the layer record
    assert [change["key"] for change in changes["changed"]] == [moved_key]
    after = {o.key: o.id for o in wire.project.sources[source_id].dataset.objects}
    assert after == before


async def test_a_removed_first_line_leaves_the_other_keys_and_guids_alone(tmp_path):
    wire = Wire()
    await wire.ok("project.new", {"crs": UTM})
    path = tmp_path / "removing.dxf"
    six_lines(path)
    params = {"path": str(path), "kind": "basemap", "settings": {"horizontal_crs": UTM}, "name": "Removing"}
    first = await wire.ok("import.run", params)
    source_id = first["source_id"]
    before = {o.key: o.id for o in wire.project.sources[source_id].dataset.objects}
    _edit_drawing(path, lambda msp: msp.delete_entity(next(e for e in msp if e.dxf.start.x == 1000.0)))
    second = await wire.ok("import.run", {**params, "reimport_of": source_id})
    changes = second["changes"]
    assert (changes["added_count"], changes["changed_count"], changes["removed_count"]) == (0, 0, 1)
    assert changes["unchanged_count"] == 6  # five lines and the layer record
    after = {o.key: o.id for o in wire.project.sources[source_id].dataset.objects}
    assert set(after) < set(before) and all(after[key] == before[key] for key in after)


def test_a_reexport_keeps_the_keys_of_the_entities_it_did_not_change(tmp_path):
    """The key of an object is its entity handle, so a CAD re-export that changes one line keeps every other
    key
    and changes only that one's content hash."""

    def export(path: Path, end_of_second: float) -> None:
        doc = ezdxf.new("R2013")
        doc.header["$INSUNITS"] = 6
        msp = doc.modelspace()
        msp.add_line((1000.0, 2000.0), (1010.0, 2000.0), dxfattribs={"layer": "ROADS"})
        msp.add_line((1020.0, 2000.0), (end_of_second, 2000.0), dxfattribs={"layer": "ROADS"})
        msp.add_line((1040.0, 2000.0), (1050.0, 2000.0), dxfattribs={"layer": "ROADS"})
        doc.saveas(path)

    before_path, after_path = tmp_path / "before.dxf", tmp_path / "after.dxf"
    export(before_path, 1030.0)
    export(after_path, 1035.0)
    before = {o.key: o.content_hash for o in drawing(before_path).dataset.objects}
    after = {o.key: o.content_hash for o in drawing(after_path).dataset.objects}
    assert set(before) == set(after)
    changed = [key for key in before if before[key] != after[key]]
    assert len(changed) == 1
    assert all(before[key] == after[key] for key in before if key not in changed)


def test_hidden_layers_refuse_a_duplicate_name():
    with pytest.raises(ValueError, match="unique names"):
        ImportSettings(hidden_layers=("ROADS", "ROADS"))


async def test_source_update_refuses_an_unknown_layer_and_changes_nothing(tmp_path):
    wire = Wire()
    await wire.ok("project.new", {"crs": UTM})
    path = tmp_path / "refuse.dxf"
    write_drawing(path, [((1010.0, 2010.0, 0.0), (1020.0, 2010.0, 0.0))])
    outcome = drawing(path)
    wire.project.sources[outcome.dataset.id] = SourceEntry(
        outcome.dataset, outcome.payloads, outcome.warnings, None, outcome.resolution_m
    )
    message = await wire.refused(
        "source.update", {"source_id": outcome.dataset.id, "hidden_layers": ["NOPE"]}
    )
    assert "no layer named 'NOPE'" in message
    assert wire.project.sources[outcome.dataset.id].dataset.settings.hidden_layers == ()


async def test_a_zero_z_base_map_follows_the_terrain_and_lies_flat_without_it(tmp_path):
    """The cache is keyed by the terrain state: a base map read with no terrain, then with a terrain, then
    with that terrain gone (the state an undo of its import leaves), gives flat, draped and flat in turn."""
    wire = Wire()
    await wire.ok("project.new", {"crs": UTM})
    wire.project.base_point = BASE
    survey = tmp_path / "survey_grid.dxf"
    write_survey(survey, grid_points(41, 10.0, (1000.0, 2000.0)))
    terrain = run_import(
        survey, SourceKind.TERRAIN, ImportSettings(horizontal_crs=UTM), ProjectCRS(UTM), {}, format_id="dxf"
    )
    road = tmp_path / "road.dxf"
    write_drawing(road, [((1010.0, 2010.0, 0.0), (1390.0, 2390.0, 0.0))])
    base = drawing(road)
    base_id = base.dataset.id
    wire.project.sources[base_id] = SourceEntry(
        base.dataset, base.payloads, base.warnings, None, base.resolution_m
    )

    flat_result, flat_blobs, _ = await wire.call("basemap.get", {"source_id": base_id})
    assert flat_result.type == "res", flat_result.error
    flat_heights = absolute_heights(flat_result.result, flat_blobs, BASE)
    assert np.allclose(flat_heights, BASE.height, atol=1e-3)
    assert NO_TERRAIN_WARNING in flat_result.result["warnings"]

    wire.project.sources[terrain.dataset.id] = SourceEntry(
        terrain.dataset, terrain.payloads, terrain.warnings, None, terrain.resolution_m
    )
    draped_result, draped_blobs, _ = await wire.call("basemap.get", {"source_id": base_id})
    assert draped_result.type == "res", draped_result.error
    east, north, draped = absolute_heights(draped_result.result, draped_blobs, BASE, with_plan=True)
    assert np.max(np.abs(draped - plane(east, north))) <= 0.001
    assert NO_TERRAIN_WARNING not in draped_result.result["warnings"]

    del wire.project.sources[terrain.dataset.id]  # what an undo of the terrain import leaves
    undone_result, undone_blobs, _ = await wire.call("basemap.get", {"source_id": base_id})
    assert undone_result.type == "res", undone_result.error
    assert np.allclose(absolute_heights(undone_result.result, undone_blobs, BASE), BASE.height, atol=1e-3)
    assert NO_TERRAIN_WARNING in undone_result.result["warnings"]


def absolute_heights(result, blobs, base: BasePoint, with_plan: bool = False):
    """Every line vertex of a `basemap.get` answer in project coordinates: its height, or (E, N, height)."""
    xyz = blobs["line_xyz"].astype(np.float64)
    east = np.zeros(len(xyz))
    north = np.zeros(len(xyz))
    height = np.zeros(len(xyz))
    for tile in result["tiles"]:
        start, count = int(tile["vertex_start"]), int(tile["vertex_count"])
        local = xyz[start : start + count] + np.asarray(tile["origin"], dtype=np.float64)
        east[start : start + count] = local[:, 0] + base.easting
        height[start : start + count] = local[:, 1] + base.height
        north[start : start + count] = base.northing - local[:, 2]
    return (east, north, height) if with_plan else height
