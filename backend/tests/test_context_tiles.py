"""T-150, Part A: context tiles. The features of each 512 m tile, draped on the bare-ground terrain, served by
`context.tiles` and `context.tile`; the cache, the size limit, the off-loop drape, the read scope, and the
persistence of a context source in a `.coypub` file. Synthetic data only: every file is written by the test.
"""

from __future__ import annotations

import asyncio
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import laspy
import numpy as np
import pytest
import shapely
from websockets.asyncio.client import connect

from coypu_builder import PROTOCOL_VERSION
from coypu_builder.domain.context import CONTEXT_KINDS, ContextFeature, GeometryType, check_limits
from coypu_builder.domain.crs import BasePoint, points_to_godot
from coypu_builder.domain.sources import SourceKind
from coypu_builder.domain.terrain_surface import TerrainStack, tin_from_points
from coypu_builder.io.mesh.terrain_tiles import tile_edge
from coypu_builder.io.sources import registry
from coypu_builder.io.terrain import register_builtin_readers
from coypu_builder.io.vector import register_vector_readers
from coypu_builder.io.vector.features import anchor_of
from coypu_builder.protocol.messages import METHODS, Envelope
from coypu_builder.server import context as context_module
from coypu_builder.server import handlers, serve
from coypu_builder.server.codec import decode_frame, encode_frame, frame_size, pack_blobs, unpack_blob
from coypu_builder.server.context import drape_tile, tile_of
from coypu_builder.server.session import ContextCache, ProjectState, Session, SourceEntry
from fixtures.synthetic.terrain import sample_irregular
from fixtures.synthetic.vector import write_geojson, write_gpkg

BOX = (-747000.0, -1026000.0, -745800.0, -1024400.0)  # Křovák East North, the terrain of the tile tests
BASE = BasePoint(-746400.0, -1025200.0, 150.0)
EDGE = tile_edge(0)


@pytest.fixture(autouse=True)
def vector_readers(monkeypatch):
    monkeypatch.setattr(registry, "_READERS", {})
    register_builtin_readers()
    register_vector_readers()


@pytest.fixture
async def server_url():
    srv = await serve(host="127.0.0.1", port=0, allow_no_token=True)
    try:
        yield f"ws://127.0.0.1:{srv.sockets[0].getsockname()[1]}"
    finally:
        srv.close()
        await srv.wait_closed()


def _ground(bbox=BOX) -> TerrainStack:
    return TerrainStack((tin_from_points(sample_irregular(bbox, 6.0, seed=41)),))


def _line(*points: tuple[float, float]) -> ContextFeature:
    coords = np.asarray(points, dtype=np.float64)
    parts = np.array([0], dtype=np.int32)
    return ContextFeature(
        "l",
        GeometryType.LINE,
        coords,
        parts,
        np.empty(0, np.int32),
        {},
        anchor_of(GeometryType.LINE, coords, parts, np.empty(0, np.int32)),
    )


def _square(e: float, n: float, size: float, hole: float | None = None) -> ContextFeature:
    shell = np.array([[e, n], [e + size, n], [e + size, n + size], [e, n + size]], dtype=np.float64)
    coords, parts, polygons = shell, [0], [0]
    if hole is not None:
        inner = np.array(
            [
                [e + hole, n + hole],
                [e + size - hole, n + hole],
                [e + size - hole, n + size - hole],
                [e + hole, n + size - hole],
            ]
        )
        coords = np.vstack([shell, inner])
        parts = [0, len(shell)]
    parts_arr = np.asarray(parts, dtype=np.int32)
    polygons_arr = np.asarray(polygons, dtype=np.int32)
    return ContextFeature(
        "p", GeometryType.POLYGON, coords, parts_arr, polygons_arr, {"building": "yes"},
        anchor_of(GeometryType.POLYGON, coords, parts_arr, polygons_arr),
        "building",
    )  # fmt: skip


# --- drape: heights, sources, outside the terrain -----------------------------------------------------------


def test_each_vertex_takes_the_bare_ground_height_under_it():
    stack = _ground()
    tile_e, tile_n = 512.0 * -1458, 512.0 * -2002
    line = _line(
        (tile_e + 20.0, tile_n + 30.0), (tile_e + 300.0, tile_n + 200.0), (tile_e + 400.0, tile_n + 100.0)
    )
    square = _square(tile_e + 50.0, tile_n + 50.0, 120.0, hole=30.0)
    expected, _ = stack.heights_and_source(line.coords[:, 0], line.coords[:, 1], bare_ground=True)
    tile = drape_tile([line], stack, BASE, -1458, -2002)
    assert tile.draped == (True,)
    heights = tile.xyz[:, 1].astype(np.float64) + BASE.height
    np.testing.assert_allclose(heights, expected, atol=1e-3)
    e_local = tile.xyz[:, 0].astype(np.float64) + tile_e
    n_local = -tile.xyz[:, 2].astype(np.float64) + tile_n
    np.testing.assert_allclose(e_local, line.coords[:, 0], atol=1e-3)
    np.testing.assert_allclose(n_local, line.coords[:, 1], atol=1e-3)
    assert tile.origin == pytest.approx(
        tuple(points_to_godot(np.array([[tile_e, tile_n, BASE.height]]), BASE, dtype=np.float64)[0])
    )
    square_tile = drape_tile([square], stack, BASE, -1458, -2002)
    assert square_tile.draped == (True,)


def test_a_surface_model_is_ignored_for_draping():
    ground = tin_from_points(sample_irregular(BOX, 6.0, seed=41))
    model_points = sample_irregular(BOX, 6.0, seed=41)
    model_points[:, 2] += 60.0  # treetops: 60 m above the ground under them
    model = tin_from_points(model_points)
    stack = TerrainStack((model, ground), ("model", "ground"), (True, False))
    tile_e, tile_n = 512.0 * -1458, 512.0 * -2002
    line = _line((tile_e + 40.0, tile_n + 40.0), (tile_e + 200.0, tile_n + 90.0))
    tile = drape_tile([line], stack, BASE, -1458, -2002)
    ground_only, _ = TerrainStack((ground,)).heights_and_source(line.coords[:, 0], line.coords[:, 1])
    np.testing.assert_allclose(tile.xyz[:, 1].astype(np.float64) + BASE.height, ground_only, atol=1e-3)


def test_a_feature_outside_the_terrain_is_not_draped_and_sits_at_the_base_height():
    stack = _ground()
    outside = _line((-744000.0, -1024000.0), (-743900.0, -1023900.0))
    tile = drape_tile([outside], stack, BASE, -1456, -2000)
    assert tile.draped == (False,)
    assert tile.xyz[:, 1].tolist() == [0.0, 0.0]  # local y = H - H0 = 0 at the base height


def test_a_feature_with_one_vertex_outside_the_terrain_is_not_draped():
    stack = _ground()
    tile_e, tile_n = 512.0 * -1458, 512.0 * -2002
    half_out = _line(
        (tile_e + 100.0, tile_n + 100.0), (tile_e + 500.0, tile_n + 100.0), (-600000.0, -900000.0)
    )
    tile = drape_tile([half_out], stack, BASE, -1458, -2002)
    assert tile.draped == (False,)
    assert tile.xyz[-1, 1] == 0.0  # the vertex outside takes the base height


def test_offsets_index_the_parts_polygons_and_features_of_a_tile():
    stack = _ground()
    tile_e, tile_n = 512.0 * -1458, 512.0 * -2002
    line = _line((tile_e + 10.0, tile_n + 10.0), (tile_e + 20.0, tile_n + 10.0))
    square = _square(tile_e + 100.0, tile_n + 100.0, 60.0, hole=15.0)
    tile = drape_tile([line, square], stack, BASE, -1458, -2002)
    assert tile.part_offsets.tolist() == [0, 4, 8, 10]  # the square's shell (4), hole (4), then the line (2)
    assert tile.feature_offsets.tolist() == [0, 2, 3]  # polygons first: the square is parts 0..1, the line 2
    assert tile.polygon_offsets.tolist() == [0, 2]  # one polygon spanning parts 0..1; 2 is the first line
    assert tile.xyz.shape == (10, 3) and tile.xyz.dtype == np.float32
    assert tile.part_offsets[-1] == len(tile.xyz)


def test_a_tile_without_features_is_empty_and_valid():
    tile = drape_tile([], _ground(), BASE, 0, 0)
    assert tile.xyz.shape == (0, 3) and tile.part_offsets.tolist() == [0]
    assert tile.feature_offsets.tolist() == [0] and tile.draped == ()


# --- tiles: the anchor rule ---------------------------------------------------------------------------------


def test_a_feature_on_a_tile_border_belongs_to_the_tile_holding_its_anchor():
    line = _line((500.0, 100.0), (700.0, 100.0))  # crosses the easting 512: anchor at half its length, E 600
    assert line.anchor == pytest.approx((600.0, 100.0))
    assert tile_of(line.anchor) == (1, 0)
    assert tile_of((511.9, 100.0)) == (0, 0) and tile_of((512.0, 100.0)) == (1, 0)
    polygon = _square(500.0, 500.0, 40.0)  # straddles both borders: its representative point decides
    assert tile_of(polygon.anchor) == tuple(int(np.floor(v / 512.0)) for v in polygon.anchor)


def _indexed_features(project, kind: SourceKind | None = None) -> int:
    """The features the production tile index holds for the project's context sources, of one kind or all."""
    index = context_module.build_index(list(project.sources.items()), (0, None))
    return sum(
        len(entry.ids)
        for (key_kind, _tx, _ty), entry in index.tiles.items()
        if kind is None or key_kind == kind.value
    )


def test_a_context_item_list_follows_the_source_kind_and_shown_state():
    project = ProjectState("p")
    dataset = _FakeDataset(SourceKind.BUILDINGS, "src")
    project.sources["src"] = SourceEntry(dataset, {dataset.objects[0].id: _square(0.0, 0.0, 5.0)})
    assert _indexed_features(project) == 1
    assert _indexed_features(project, SourceKind.WATER) == 0
    project.sources["src"].shown = False
    assert _indexed_features(project) == 0


class _FakeRecord:
    def __init__(self):
        self.id = "guid-1"
        self.key = "k"


class _FakeDataset:
    def __init__(self, kind: SourceKind, identifier: str):
        self.kind = kind
        self.id = identifier
        self.objects = (_FakeRecord(),)
        self.name = "fake"
        self.settings = SimpleNamespace(surface_model=False)


def test_the_context_cache_is_replaced_when_a_context_or_terrain_source_changes():
    project = ProjectState("p")
    first = project.context_cache()
    assert project.context_cache() is first
    dataset = _FakeDataset(SourceKind.WATER, "w")
    project.sources["w"] = SourceEntry(dataset, {})
    second = project.context_cache()
    assert second is not first
    terrain = _FakeDataset(SourceKind.TERRAIN, "t")
    project.sources["t"] = SourceEntry(terrain, {})
    assert project.context_cache() is not second


def test_the_limits_of_a_tile_are_the_source_limits_of_the_domain():
    assert CONTEXT_KINDS == {SourceKind.BUILDINGS, SourceKind.VEGETATION, SourceKind.WATER}
    check_limits([_square(0.0, 0.0, 1.0)])


# --- the protocol: wire shape, reads, persistence -----------------------------------------------------------


async def _call(ws, request_id: str, method: str, params: dict[str, Any] | None = None):
    await ws.send(
        encode_frame(Envelope(v=PROTOCOL_VERSION, id=request_id, type="req", method=method, params=params))
    )
    while True:
        frame = await asyncio.wait_for(ws.recv(), 10.0)
        envelope, tail = decode_frame(frame)
        if envelope.type == "evt":
            continue
        assert envelope.id == request_id, f"the reply to {request_id} carries the id {envelope.id}"
        return envelope, tail


async def _open(ws) -> None:
    await _call(ws, "h", "session.hello", {"client": "pytest", "client_version": "0"})
    reply, _ = await _call(ws, "p", "project.new", {"crs": "EPSG:5514"})
    assert reply.type == "res", reply.error


async def _import(ws, request_id: str, kind: str, path: Path, **settings: Any):
    body = {"settings": {"horizontal_crs": "EPSG:5514", **settings}, "kind": kind, "path": str(path)}
    reply, _ = await _call(ws, request_id, "import.run", body)
    assert reply.type == "res", reply.error
    return reply.result


def _tile_features(tile_rows: list[tuple[float, float]]) -> list[dict[str, Any]]:
    return [
        {
            "type": "Feature",
            "id": f"b{i}",
            "geometry": {"type": "Point", "coordinates": [e, n]},
            "properties": {"name": f"b{i}"},
        }
        for i, (e, n) in enumerate(tile_rows)
    ]


def _collection(features: list[dict[str, Any]]) -> dict[str, Any]:
    return {"type": "FeatureCollection", "features": features}


def _scene(tmp_path: Path) -> tuple[Path, Path]:
    """A buildings file with features in two tiles and a water file whose line crosses a tile border."""
    e0, n0 = 512.0 * -1458, 512.0 * -2004
    buildings = write_geojson(
        tmp_path / "buildings.geojson",
        _collection(
            _tile_features([(e0 + 40.0, n0 + 40.0), (e0 + 300.0, n0 + 60.0), (e0 + 520.0, n0 + 40.0)]),
        ),
    )
    water = write_geojson(
        tmp_path / "water.geojson",
        _collection(
            [
                {
                    "type": "Feature",
                    "id": "river",
                    "geometry": {
                        "type": "LineString",
                        "coordinates": [[e0 + 480.0, n0 + 200.0], [e0 + 640.0, n0 + 200.0]],
                    },
                    "properties": {"waterway": "river"},
                }
            ]
        ),
    )
    return buildings, water


async def test_context_tiles_count_features_and_vertices_by_tile_and_kind(server_url, tmp_path):
    buildings, water = _scene(tmp_path)
    async with connect(server_url) as ws:
        await _open(ws)
        await _import(ws, "i1", "buildings", buildings)
        await _import(ws, "i2", "water", water)
        listed, _ = await _call(ws, "t", "context.tiles", {})
        assert listed.type == "res", listed.error
        tiles = {
            (t["kind"], t["tx"], t["ty"]): (t["features"], t["vertices"]) for t in listed.result["tiles"]
        }
        e_tile, n_tile = -1458, -2004
        assert tiles[("buildings", e_tile, n_tile)] == (2, 2)
        assert tiles[("buildings", e_tile + 1, n_tile)] == (1, 1)
        assert tiles[("water", e_tile + 1, n_tile)] == (1, 2)  # anchored at its middle, E 560: the tile east
        only_water, _ = await _call(ws, "w", "context.tiles", {"kind": "water"})
        assert {t["kind"] for t in only_water.result["tiles"]} == {"water"}
        bad, _ = await _call(ws, "b", "context.tiles", {"kind": "terrain"})
        assert (bad.type, bad.error.code) == ("err", "E_BAD_PARAMS")


async def test_each_feature_is_listed_by_the_tile_holding_its_anchor_and_only_there(server_url, tmp_path):
    buildings, water = _scene(tmp_path)
    async with connect(server_url) as ws:
        await _open(ws)
        await _import(ws, "i1", "buildings", buildings)
        await _import(ws, "i2", "water", water)
        listed, _ = await _call(ws, "t", "context.tiles", {})
        seen: dict[str, list[tuple[int, int]]] = {}
        for index, info in enumerate(listed.result["tiles"]):
            reply, _tail = await _call(
                ws, f"f{index}", "context.tile", {"kind": info["kind"], "tx": info["tx"], "ty": info["ty"]}
            )
            assert reply.type == "res", reply.error
            for feature in reply.result["features"]:
                seen.setdefault(feature["id"], []).append((info["tx"], info["ty"]))
        assert len(seen) == 4 and all(len(tiles) == 1 for tiles in seen.values())


async def test_a_context_tile_answers_the_contract_shape_and_its_blobs(server_url, tmp_path):
    buildings, _water = _scene(tmp_path)
    async with connect(server_url) as ws:
        await _open(ws)
        await _import(ws, "i1", "buildings", buildings)
        reply, tail = await _call(ws, "c", "context.tile", {"kind": "buildings", "tx": -1458, "ty": -2004})
        assert reply.type == "res", reply.error
        assert [b.name for b in reply.blobs] == ["xyz", "part_offsets", "polygon_offsets", "feature_offsets"]
        by_name = {b.name: unpack_blob(tail, b) for b in reply.blobs}
        assert by_name["xyz"].dtype == np.float32 and by_name["xyz"].shape == (2, 3)
        assert by_name["part_offsets"].dtype == np.int32 and by_name["part_offsets"].tolist() == [0, 1, 2]
        assert by_name["feature_offsets"].tolist() == [0, 1, 2]
        assert by_name["polygon_offsets"].tolist() == [0]  # no polygon: the only entry is 0
        features = reply.result["features"]
        assert [f["subclass"] for f in features] == ["", ""]
        assert all(f["geometry"] == "point" and f["parts"] == 1 and f["polygons"] == 0 for f in features)
        assert all(f["draped"] is False for f in features)  # no terrain in this project
        assert by_name["xyz"][:, 1].tolist() == [0.0, 0.0]
        empty, _ = await _call(ws, "e", "context.tile", {"kind": "water", "tx": 0, "ty": 0})
        assert empty.type == "res" and empty.result["features"] == []


async def test_draped_heights_come_from_the_bare_ground_terrain(server_url, tmp_path):
    rng = np.random.default_rng(5)
    points = sample_irregular(BOX, 6.0, seed=41)
    las = tmp_path / "ground.las"
    header = laspy.LasHeader(point_format=6, version="1.4")
    header.scales = [1e-6] * 3
    header.offsets = [-746400.0, -1025200.0, 150.0]
    data = laspy.LasData(header)
    data.x, data.y, data.z = points[:, 0], points[:, 1], points[:, 2]
    data.write(las)
    back = laspy.read(las)
    stack = TerrainStack((tin_from_points(np.column_stack([back.x, back.y, back.z])),))
    e0, n0 = -746400.0, -1025200.0
    features = _tile_features([(e0 + 100.0 * rng.random(), n0 + 100.0 * rng.random()) for _ in range(5)])
    buildings = write_geojson(tmp_path / "draped.geojson", _collection(features))
    async with connect(server_url) as ws:
        await _open(ws)
        await _call(
            ws,
            "b",
            "project.new",
            {
                "crs": "EPSG:5514",
                "base_point": {"easting": e0, "northing": n0, "height": 150.0},
            },
        )
        reply, _ = await _call(
            ws,
            "terrain",
            "import.run",
            {"path": str(las), "kind": "terrain", "settings": {"horizontal_crs": "EPSG:5514"}},
        )
        assert reply.type == "res", reply.error
        await _import(ws, "i1", "buildings", buildings)
        listed, _ = await _call(ws, "t", "context.tiles", {"kind": "buildings"})
        assert listed.result["tiles"]
        info = listed.result["tiles"][0]
        reply, tail = await _call(
            ws, "c", "context.tile", {"kind": "buildings", "tx": info["tx"], "ty": info["ty"]}
        )
        assert reply.type == "res", reply.error
        assert all(f["draped"] for f in reply.result["features"])
        xyz = unpack_blob(tail, reply.blobs[0]).astype(np.float64)
        origin = np.asarray(reply.result["origin"])
        easting = e0 + xyz[:, 0] + origin[0]
        northing = n0 - (xyz[:, 2] + origin[2])
        heights = 150.0 + xyz[:, 1] + origin[1]
        expected, _source = stack.heights_and_source(easting, northing, bare_ground=True)
        np.testing.assert_allclose(heights, expected, rtol=0.0, atol=1e-3)


# --- off the event loop, size, scope, persistence ----------------------------------------------------------


async def test_session_ping_still_answers_while_a_context_tile_is_draped(server_url, tmp_path, monkeypatch):
    buildings, _water = _scene(tmp_path)
    release = threading.Event()
    real = handlers.drape_tile
    started = threading.Event()

    def slow(*args, **kwargs):
        started.set()
        release.wait(10.0)
        return real(*args, **kwargs)

    monkeypatch.setattr(handlers, "drape_tile", slow)
    async with connect(server_url) as ws:
        await _open(ws)
        await _import(ws, "i1", "buildings", buildings)
        await ws.send(
            encode_frame(
                Envelope(
                    v=PROTOCOL_VERSION,
                    id="slow",
                    type="req",
                    method="context.tile",
                    params={"kind": "buildings", "tx": -1458, "ty": -2004},
                )
            )
        )
        for _ in range(100):
            if started.is_set():
                break
            await asyncio.sleep(0.02)
        assert started.is_set()
        ping, _ = await _call(ws, "ping", "session.ping", {})
        assert ping.type == "res"
        release.set()
        frame = await asyncio.wait_for(ws.recv(), 10.0)
        envelope, _ = decode_frame(frame)
        assert envelope.id == "slow" and envelope.type == "res"


async def test_a_tile_over_the_size_limit_is_refused_with_bad_params(server_url, tmp_path, monkeypatch):
    buildings, _water = _scene(tmp_path)
    monkeypatch.setattr(handlers, "MAX_FRAME_BYTES", 40)
    async with connect(server_url) as ws:
        await _open(ws)
        await _import(ws, "i1", "buildings", buildings)
        reply, _ = await _call(ws, "c", "context.tile", {"kind": "buildings", "tx": -1458, "ty": -2004})
        assert (reply.type, reply.error.code) == ("err", "E_BAD_PARAMS")
        assert "context tile buildings -1458/-2004 would need" in reply.error.message
        assert "more than the limit of 40 bytes" in reply.error.message


async def test_a_read_scope_connection_may_call_both_context_methods(server_url, tmp_path):
    buildings, _water = _scene(tmp_path)
    async with connect(server_url) as app, connect(server_url) as reader:
        await _call(app, "h", "session.hello", {"role": "app", "client": "pytest", "client_version": "0"})
        await _call(app, "p", "project.new", {"crs": "EPSG:5514"})
        await _import(app, "i1", "buildings", buildings)
        await _call(
            reader,
            "h",
            "session.hello",
            {"join": "app", "scope": "read", "client": "pytest", "client_version": "0"},
        )
        listed, _ = await _call(reader, "t", "context.tiles", {})
        assert listed.type == "res" and listed.result["tiles"]
        tile, _ = await _call(reader, "c", "context.tile", {"kind": "buildings", "tx": -1458, "ty": -2004})
        assert tile.type == "res", tile.error


async def test_a_hidden_context_source_stays_hidden_after_save_and_open(server_url, tmp_path):
    """T-155 review, decision 2: a hidden source survives a save and open (the backend stores its `shown`)."""
    buildings, water = _scene(tmp_path)
    target = tmp_path / "project.coypub"
    async with connect(server_url) as ws:
        await _open(ws)
        imported = await _import(ws, "i1", "buildings", buildings)
        await _import(ws, "i2", "water", water)
        hidden, _ = await _call(
            ws, "h", "source.update", {"source_id": imported["source_id"], "shown": False}
        )
        assert hidden.type == "res", hidden.error
        saved, _ = await _call(ws, "s", "project.save", {"path": str(target)})
        assert saved.type == "res", saved.error
        opened, _ = await _call(ws, "o", "project.open", {"path": str(target)})
        assert opened.type == "res", opened.error
        listed, _ = await _call(ws, "t", "context.tiles", {})
        keys = {(tile["kind"], tile["tx"], tile["ty"]) for tile in listed.result["tiles"]}
        assert not any(kind == "buildings" for kind, _tx, _ty in keys)
        assert ("water", -1457, -2004) in keys
        sources, _ = await _call(ws, "l", "source.list", {})
        shown = {source["id"]: source["shown"] for source in sources.result["sources"]}
        assert shown[imported["source_id"]] is False


def _without_digest(tiles: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The listed tiles without their digests. A reopen renews the sources' generations, which the digest
    covers: the tiles, origins and counts must still match, and the client refetches each tile once."""
    return [{key: value for key, value in tile.items() if key != "digest"} for tile in tiles]


async def test_a_context_source_survives_save_and_open_with_its_guids_and_tiles(server_url, tmp_path):
    buildings, water = _scene(tmp_path)
    target = tmp_path / "project.coypub"
    async with connect(server_url) as ws:
        await _open(ws)
        await _import(ws, "i1", "buildings", buildings)
        await _import(ws, "i2", "water", water)
        before = {}
        listed, _ = await _call(ws, "t", "context.tiles", {})
        for info in listed.result["tiles"]:
            reply, tail = await _call(
                ws, f"f{info['kind']}{info['tx']}{info['ty']}", "context.tile",
                {"kind": info["kind"], "tx": info["tx"], "ty": info["ty"]},
            )  # fmt: skip
            assert reply.type == "res", reply.error
            before[(info["kind"], info["tx"], info["ty"])] = (
                reply.result,
                {b.name: unpack_blob(tail, b).tobytes() for b in reply.blobs},
            )
        saved, _ = await _call(ws, "s", "project.save", {"path": str(target)})
        assert saved.type == "res", saved.error
        opened, _ = await _call(ws, "o", "project.open", {"path": str(target)})
        assert opened.type == "res", opened.error
        listed_after, _ = await _call(ws, "t2", "context.tiles", {})
        assert _without_digest(listed_after.result["tiles"]) == _without_digest(listed.result["tiles"])
        for info in listed_after.result["tiles"]:
            reply, tail = await _call(
                ws, f"g{info['kind']}{info['tx']}{info['ty']}", "context.tile",
                {"kind": info["kind"], "tx": info["tx"], "ty": info["ty"]},
            )  # fmt: skip
            key = (info["kind"], info["tx"], info["ty"])
            assert reply.result == before[key][0]
            assert {b.name: unpack_blob(tail, b).tobytes() for b in reply.blobs} == before[key][1]


async def test_a_gpkg_with_a_bad_header_is_refused_and_leaves_no_working_copy(
    server_url, tmp_path, project_stores_in_tmp
):
    import sqlite3

    path = write_gpkg(
        tmp_path / "bad.gpkg", {"lakes": [(shapely.Point(-746000.0, -1025000.0), {"name": "x"})]}, srs_id=5514
    )
    connection = sqlite3.connect(str(path))
    connection.execute(
        'UPDATE "lakes" SET geom = ?',
        (b"XX" + bytes([0, 1]) + (5514).to_bytes(4, "little", signed=True) + b"",),
    )
    connection.commit()
    connection.close()
    async with connect(server_url) as ws:
        await _open(ws)
        reply, _ = await _call(
            ws,
            "i",
            "import.run",
            {"path": str(path), "kind": "water", "settings": {"horizontal_crs": "EPSG:5514"}},
        )
        assert (reply.type, reply.error.code) == ("err", "E_BAD_PARAMS")
        assert "GeoPackage" in reply.error.message and "Traceback" not in reply.error.message
    assert not list(project_stores_in_tmp.rglob("*.gpkg"))


async def test_a_deeply_nested_or_oversized_geojson_is_refused_over_the_wire(
    server_url, tmp_path, monkeypatch
):
    from coypu_builder.io.vector import geojson

    deep = tmp_path / "deep.geojson"
    value = "[" * 61 + "]" * 61
    deep.write_text(
        '{"type": "FeatureCollection", "features": [{"type": "Feature", "id": "n", '
        '"geometry": {"type": "Point", "coordinates": [-746000.0, -1025000.0]}, '
        f'"properties": {{"deep": {value}}}}}]}}',
        encoding="utf-8",
    )
    async with connect(server_url) as ws:
        await _open(ws)
        reply, _ = await _call(
            ws,
            "d",
            "import.run",
            {"path": str(deep), "kind": "buildings", "settings": {"horizontal_crs": "EPSG:5514"}},
        )
        assert (reply.type, reply.error.code) == ("err", "E_BAD_PARAMS")
        assert "nested deeper than 64 levels" in reply.error.message
        monkeypatch.setattr(geojson, "MAX_GEOJSON_BYTES", 10)
        reply, _ = await _call(
            ws,
            "c",
            "import.run",
            {"path": str(deep), "kind": "buildings", "settings": {"horizontal_crs": "EPSG:5514"}},
        )
        assert (reply.type, reply.error.code) == ("err", "E_BAD_PARAMS")
        assert "more than the limit" in reply.error.message


async def test_the_vector_readers_are_listed_with_their_kinds(server_url):
    async with connect(server_url) as ws:
        await _open(ws)
        reply, _ = await _call(ws, "f", "import.formats", {})
        assert reply.type == "res", reply.error
        formats = {r["format_id"]: r for r in reply.result["readers"]}
        assert formats["geojson"]["kinds"] == ["buildings", "vegetation", "water"]
        assert formats["gpkg"]["suffixes"] == [".gpkg"]


def test_the_context_methods_are_read_only_and_effect_free():
    specs = {spec.name: spec for spec in METHODS}
    for name in ("context.tiles", "context.tile"):
        assert specs[name].mutates is False
        assert specs[name].effects == ()
        assert specs[name].stability.value == "experimental"
    assert {b.name for b in specs["context.tile"].blobs} == {
        "xyz",
        "part_offsets",
        "polygon_offsets",
        "feature_offsets",
    }


def test_the_draped_tile_lives_in_the_cache_with_its_kind_and_tile():
    from coypu_builder.server.session import ContextCache

    cache = ContextCache(max_tiles=1)
    cache.put_tile(("buildings", 0, 0), "a")
    cache.put_tile(("water", 0, 0), "b")
    assert cache.get_tile(("buildings", 0, 0)) is None and cache.get_tile(("water", 0, 0)) == "b"


# --- fix round 1: the order of a tile, the frame cap, the cache, the index (T-150, F2 to F9) ---------------

TILE_E, TILE_N = 512.0 * -1458, 512.0 * -2002


def _point(e: float, n: float) -> ContextFeature:
    coords = np.array([[e, n]], dtype=np.float64)
    return ContextFeature(
        "pt", GeometryType.POINT, coords, np.array([0], np.int32), np.empty(0, np.int32), {}, (e, n)
    )


def _context_project(features: list[ContextFeature], kind: SourceKind = SourceKind.BUILDINGS) -> ProjectState:
    project = ProjectState("p")
    dataset = _FakeDataset(kind, "src")
    dataset.objects = tuple(SimpleNamespace(id=f"guid-{i}", key=f"k{i}") for i in range(len(features)))
    payloads = {record.id: feature for record, feature in zip(dataset.objects, features, strict=True)}
    project.sources["src"] = SourceEntry(dataset, payloads)
    return project


def _session(project: ProjectState) -> Session:
    return Session(session_id="s", expected_token=None, hello_received=True, project=project)


def _spans(offsets: np.ndarray) -> list[tuple[int, int]]:
    values = offsets.tolist()
    return [(values[i], values[i + 1]) for i in range(len(values) - 1)]


def test_a_tile_with_a_polygon_with_a_hole_then_a_line_then_a_polygon_is_served_polygons_first():
    stack = _ground()
    hole = _square(TILE_E + 50.0, TILE_N + 50.0, 120.0, hole=30.0)
    line = _line((TILE_E + 10.0, TILE_N + 10.0), (TILE_E + 20.0, TILE_N + 10.0))
    square = _square(TILE_E + 200.0, TILE_N + 200.0, 60.0)
    tile = drape_tile([hole, line, square], stack, BASE, -1458, -2002)
    assert tile.part_offsets.tolist() == [0, 4, 8, 12, 14]  # the holed polygon: 2 parts; the square; the line
    assert tile.feature_offsets.tolist() == [0, 2, 3, 4]
    assert tile.polygon_offsets.tolist() == [0, 2, 3]  # polygon 0 spans parts 0..1, polygon 1 spans part 2
    assert _spans(tile.polygon_offsets) == [(0, 2), (2, 3)]
    assert tile.draped == (True, True, True)


def test_a_tile_with_a_line_then_a_polygon_then_a_point_is_served_polygon_line_point():
    stack = _ground()
    line = _line((TILE_E + 10.0, TILE_N + 10.0), (TILE_E + 20.0, TILE_N + 10.0))
    square = _square(TILE_E + 100.0, TILE_N + 100.0, 60.0)
    point = _point(TILE_E + 300.0, TILE_N + 300.0)
    tile = drape_tile([line, square, point], stack, BASE, -1458, -2002)
    assert tile.part_offsets.tolist() == [0, 4, 6, 7]  # the square's 4 vertices, the line's 2, the point's 1
    assert tile.feature_offsets.tolist() == [0, 1, 2, 3]
    assert tile.polygon_offsets.tolist() == [0, 1]
    assert _spans(tile.polygon_offsets) == [(0, 1)]


def test_a_tile_of_two_polygons_has_polygon_offsets_that_end_at_the_last_polygon():
    stack = _ground()
    first = _square(TILE_E + 50.0, TILE_N + 50.0, 40.0)
    second = _square(TILE_E + 200.0, TILE_N + 200.0, 40.0)
    tile = drape_tile([first, second], stack, BASE, -1458, -2002)
    assert tile.polygon_offsets.tolist() == [0, 1, 2]
    assert tile.feature_offsets.tolist() == [0, 1, 2]
    assert tile.part_offsets.tolist() == [0, 4, 8]
    assert _spans(tile.polygon_offsets) == [(0, 1), (1, 2)]


def test_a_tile_with_no_polygon_has_the_single_polygon_offset_zero():
    tile = drape_tile([_point(TILE_E + 5.0, TILE_N + 5.0)], _ground(), BASE, -1458, -2002)
    assert tile.polygon_offsets.tolist() == [0]


def test_the_frame_size_is_the_exact_length_of_the_frame_it_describes():
    result = {"kind": "buildings", "tx": 1, "ty": 2, "origin": [0.0, 0.0, 0.0], "features": []}
    blobs = {
        "xyz": np.zeros((5, 3), dtype="<f4"),
        "part_offsets": np.arange(6, dtype="<i4"),
        "polygon_offsets": np.array([0], dtype="<i4"),
        "feature_offsets": np.array([0, 5], dtype="<i4"),
    }
    refs, tail = pack_blobs(blobs)
    envelope = Envelope(
        v=PROTOCOL_VERSION, id="req-7", type="res", method="context.tile", result=result, blobs=refs
    )
    assert frame_size(result, blobs, request_id="req-7", method="context.tile") == len(
        encode_frame(envelope, tail)
    )
    empty_id = Envelope(v=PROTOCOL_VERSION, id="", type="res", method="", result=result, blobs=refs)
    assert frame_size(result, blobs) == len(encode_frame(empty_id, tail))


def _sized_frame(features: list[ContextFeature]) -> tuple[dict, dict]:
    return asyncio.run(_tile_of_project(features))


async def _tile_of_project(features: list[ContextFeature]) -> tuple[dict, dict]:
    project = _context_project(features)
    result, blobs = await handlers.handle_context_tile(
        _session(project), {"kind": "buildings", "tx": -1458, "ty": -2002}
    )
    return result, blobs


async def test_a_frame_over_the_cap_is_refused_even_when_its_blobs_are_under_16_mib(monkeypatch):
    monkeypatch.setattr(
        context_module, "FEATURE_HEADER_BYTES", 0
    )  # the estimate passes; the frame is measured
    features = [_point(TILE_E + 5.0 + i, TILE_N + 5.0) for i in range(30)]
    project = _context_project(features)
    monkeypatch.setattr(handlers, "MAX_FRAME_BYTES", 1000)
    with pytest.raises(handlers.ProtocolError) as refused:
        await handlers.handle_context_tile(_session(project), {"kind": "buildings", "tx": -1458, "ty": -2002})
    assert refused.value.code.value == "E_BAD_PARAMS"
    assert "context tile buildings -1458/-2002 would need" in str(refused.value)
    assert "more than the limit of 1000 bytes" in str(refused.value)


async def test_a_frame_just_under_the_cap_passes_and_one_byte_less_is_refused(monkeypatch):
    monkeypatch.setattr(context_module, "FEATURE_HEADER_BYTES", 0)
    features = [_point(TILE_E + 5.0 + i, TILE_N + 5.0) for i in range(30)]
    project = _context_project(features)
    session = _session(project)
    request = {"kind": "buildings", "tx": -1458, "ty": -2002}
    result, blobs = await handlers.handle_context_tile(session, request)
    size = frame_size(result, blobs)
    monkeypatch.setattr(handlers, "MAX_FRAME_BYTES", size)
    await handlers.handle_context_tile(session, request)
    monkeypatch.setattr(handlers, "MAX_FRAME_BYTES", size - 1)
    with pytest.raises(handlers.ProtocolError, match="would need"):
        await handlers.handle_context_tile(session, request)


async def test_a_cached_draped_tile_is_served_without_a_second_drape(monkeypatch):
    calls = []
    real = handlers.drape_tile
    monkeypatch.setattr(handlers, "drape_tile", lambda *a: calls.append(1) or real(*a))
    project = _context_project([_point(TILE_E + 5.0, TILE_N + 5.0)])
    session = _session(project)
    request = {"kind": "buildings", "tx": -1458, "ty": -2002}
    first = await handlers.handle_context_tile(session, request)
    second = await handlers.handle_context_tile(session, request)
    assert len(calls) == 1 and first[0] == second[0]


async def test_concurrent_drapes_of_one_tile_share_one_drape(monkeypatch):
    release = threading.Event()
    calls = []
    real = handlers.drape_tile

    def slow(*args, **kwargs):
        calls.append(1)
        release.wait(10.0)
        return real(*args, **kwargs)

    monkeypatch.setattr(handlers, "drape_tile", slow)
    project = _context_project([_point(TILE_E + 5.0, TILE_N + 5.0)])
    session = _session(project)
    request = {"kind": "buildings", "tx": -1458, "ty": -2002}
    first = asyncio.ensure_future(handlers.handle_context_tile(session, request))
    second = asyncio.ensure_future(handlers.handle_context_tile(session, request))
    for _ in range(200):
        if calls:
            break
        await asyncio.sleep(0.01)
    await asyncio.sleep(0.05)
    release.set()
    await asyncio.gather(first, second)
    assert len(calls) == 1


async def test_a_drawn_tile_is_served_from_the_cache_without_a_second_drape(monkeypatch):
    calls = []
    real = handlers.drape_tile

    def counting(*args, **kwargs):
        calls.append(1)
        return real(*args, **kwargs)

    monkeypatch.setattr(handlers, "drape_tile", counting)
    project = _context_project([_point(TILE_E + 5.0, TILE_N + 5.0)])
    session = _session(project)
    request = {"kind": "buildings", "tx": -1458, "ty": -2002}
    await handlers.handle_context_tile(session, request)
    await handlers.handle_context_tile(session, request)
    assert len(calls) == 1


def test_the_frame_cap_is_fifteen_mebibytes():
    assert context_module.MAX_FRAME_BYTES == 15 * 1024 * 1024


def test_the_context_cache_holds_the_least_recently_used_tile_when_full():
    cache = ContextCache(max_tiles=2)
    cache.put_tile(("buildings", 0, 0), "a")
    cache.put_tile(("buildings", 1, 0), "b")
    assert cache.get_tile(("buildings", 0, 0)) == "a"
    cache.put_tile(("buildings", 2, 0), "c")
    assert cache.get_tile(("buildings", 1, 0)) is None
    assert cache.get_tile(("buildings", 0, 0)) == "a" and cache.get_tile(("buildings", 2, 0)) == "c"


def test_the_context_cache_is_capped_by_the_bytes_its_tiles_hold():
    class Sized:
        nbytes = 60

    cache = ContextCache(max_bytes=100)
    cache.put_tile(("buildings", 0, 0), Sized())
    cache.put_tile(("buildings", 1, 0), Sized())
    assert list(cache.tiles) == [("buildings", 1, 0)] and cache.size == 60


def test_a_replaced_source_entry_or_payload_set_changes_the_context_fingerprint():
    project = _context_project([_point(TILE_E + 5.0, TILE_N + 5.0)])
    first = project.context_cache()
    assert project.context_cache() is first
    entry = project.sources["src"]
    project.sources["src"] = SourceEntry(entry.dataset, dict(entry.payloads))
    replaced = project.context_cache()
    assert replaced is not first
    project.sources["src"] = SourceEntry(entry.dataset, {})
    assert project.context_cache() is not replaced


def test_two_entries_with_equal_content_have_different_context_fingerprints():
    project = _context_project([_point(TILE_E + 5.0, TILE_N + 5.0)])
    entry = project.sources["src"]
    project.sources["src"] = SourceEntry(entry.dataset, dict(entry.payloads))
    fingerprint_a = project._context_fingerprint()
    project.sources["src"] = SourceEntry(entry.dataset, dict(entry.payloads))
    assert project._context_fingerprint() != fingerprint_a


def test_the_context_fingerprint_covers_the_shown_and_available_flags():
    project = _context_project([_point(TILE_E + 5.0, TILE_N + 5.0)])
    first = project.context_cache()
    project.sources["src"].shown = False
    hidden = project.context_cache()
    assert hidden is not first
    project.sources["src"].shown = True
    visible = project.context_cache()
    assert visible is not hidden
    project.sources["src"].available = False
    assert project.context_cache() is not visible
    assert _indexed_features(project) == 0


def test_an_unavailable_context_source_takes_no_part_in_the_tiles():
    project = _context_project([_point(TILE_E + 5.0, TILE_N + 5.0)])
    project.sources["src"].available = False
    assert _indexed_features(project) == 0


def test_a_change_of_the_base_point_gives_a_new_cache_and_new_local_positions():
    project = _context_project([_point(TILE_E + 5.0, TILE_N + 5.0)])
    first = project.context_cache()
    project.base_point = BASE
    second = project.context_cache()
    assert second is not first
    feature = _point(TILE_E + 5.0, TILE_N + 5.0)
    moved = BasePoint(BASE.easting + 100.0, BASE.northing, BASE.height + 5.0)
    before = drape_tile([feature], _ground(), BASE, -1458, -2002)
    after = drape_tile([feature], _ground(), moved, -1458, -2002)
    assert before.origin != after.origin
    assert not np.allclose(before.xyz[:, 1], after.xyz[:, 1])


async def test_a_mixed_tile_reports_each_features_draped_flag_over_the_wire(server_url, tmp_path):
    inside = (TILE_E + 60.0, TILE_N + 60.0)  # inside the terrain below
    outside = (TILE_E + 500.0, TILE_N + 60.0)  # in the tile, east of the terrain
    sub_box = (inside[0] - 40.0, inside[1] - 40.0, inside[0] + 40.0, inside[1] + 40.0)
    points = sample_irregular(sub_box, 4.0, seed=9)
    las = tmp_path / "patch.las"
    header = laspy.LasHeader(point_format=6, version="1.4")
    header.scales = [1e-6] * 3
    header.offsets = [TILE_E, TILE_N, 150.0]
    data = laspy.LasData(header)
    data.x, data.y, data.z = points[:, 0], points[:, 1], points[:, 2]
    data.write(las)
    buildings = write_geojson(
        tmp_path / "mixed.geojson",
        _collection(
            [
                {
                    "type": "Feature",
                    "id": "in",
                    "geometry": {"type": "Point", "coordinates": list(inside)},
                    "properties": {},
                },
                {
                    "type": "Feature",
                    "id": "out",
                    "geometry": {"type": "Point", "coordinates": list(outside)},
                    "properties": {},
                },
            ]
        ),
    )
    async with connect(server_url) as ws:
        await _open(ws)
        await _call(
            ws,
            "b",
            "project.new",
            {"crs": "EPSG:5514", "base_point": {"easting": TILE_E, "northing": TILE_N, "height": 150.0}},
        )
        reply, _ = await _call(
            ws,
            "terrain",
            "import.run",
            {"path": str(las), "kind": "terrain", "settings": {"horizontal_crs": "EPSG:5514"}},
        )
        assert reply.type == "res", reply.error
        await _import(ws, "i1", "buildings", buildings)
        reply, _ = await _call(ws, "c", "context.tile", {"kind": "buildings", "tx": -1458, "ty": -2002})
        assert reply.type == "res", reply.error
        assert [f["draped"] for f in reply.result["features"]] == [True, False]


async def test_the_server_does_not_negotiate_permessage_deflate(server_url):
    async with connect(server_url) as ws:
        assert "permessage-deflate" not in (ws.response.headers.get("Sec-WebSocket-Extensions") or "")


async def test_a_large_index_is_built_once_off_the_loop_and_warm_calls_do_not_rebuild_it(monkeypatch):
    tiles_across, per_tile = 40, 250
    features: list[ContextFeature] = []
    coords = np.empty((1, 2))
    attributes: dict[str, Any] = {}
    parts = np.array([0], np.int32)
    no_polygons = np.empty(0, np.int32)
    for index in range(tiles_across * 25 * per_tile):
        tile_index, local = divmod(index, per_tile)
        tx, ty = tile_index % tiles_across, tile_index // tiles_across
        e = TILE_E + tx * 512.0 + (local % 16) * 30.0 + 5.0
        n = TILE_N + ty * 512.0 + (local // 16) * 30.0 + 5.0
        coords[0] = (e, n)
        features.append(
            ContextFeature("pt", GeometryType.POINT, coords.copy(), parts, no_polygons, attributes, (e, n))
        )
    project = _context_project([])
    dataset = project.sources["src"].dataset
    dataset.objects = tuple(SimpleNamespace(id=f"g{i}", key=f"k{i}") for i in range(len(features)))
    project.sources["src"] = SourceEntry(
        dataset, {record.id: f for record, f in zip(dataset.objects, features, strict=True)}
    )
    session = _session(project)
    loop_thread = threading.get_ident()
    beats: list[float] = []
    builds: list[int] = []  # the thread each build ran on
    ticks_in_build: list[int] = []  # loop ticks between the build's start and its return
    ticks_after_wait: list[int] = []  # loop ticks once the handshake below has ended
    real_build = handlers.build_index

    def counted_build(entries, stamp):
        before = len(beats)
        builds.append(threading.get_ident())
        index = real_build(entries, stamp)
        ticks_in_build.append(len(beats) - before)
        # The handshake: wait until the loop has ticked three times since the build began, for at most 10 s.
        # ticks_in_build is one sample taken when the build returns, so a loop that ticked once and
        # then blocked would pass it; the handshake needs three ticks in all, so it fails that case too.
        deadline = time.monotonic() + 10.0
        while len(beats) - before < 3 and time.monotonic() < deadline:
            time.sleep(0.001)
        ticks_after_wait.append(len(beats) - before)
        return index

    monkeypatch.setattr(handlers, "build_index", counted_build)

    async def ticker() -> None:
        while True:
            await asyncio.sleep(0.005)
            beats.append(time.perf_counter())

    beat = asyncio.ensure_future(ticker())
    try:
        listed = await handlers.handle_context_tiles(session, {})
        assert len(listed[0]["tiles"]) == tiles_across * 25
        assert len(builds) == 1, "the cold call builds the index once"
        assert builds[0] != loop_thread, "the index is built in a worker thread, not on the event loop"
        # Two progress checks, neither a stall bound. A tick during the build proves the loop ran while the
        # index was built, but one sample alone can be met by a loop that ticks once and then blocks; the
        # handshake needs three ticks since the build began, so it covers that case. A build that blocks the
        # loop, or holds the GIL for its whole run, gives no tick during the build.
        assert ticks_in_build[0] >= 1, (
            f"the event loop did not tick while the index was built ({ticks_in_build[0]} ticks)"
        )
        assert ticks_after_wait[0] >= 3, (
            f"the loop ticked {ticks_after_wait[0]} times in all after the build began; the handshake "
            "gave up after 10 s, so the loop was blocked"
        )
        await handlers.handle_context_tiles(session, {"kind": "buildings"})
        request = {"kind": "buildings", "tx": -1458, "ty": -2002}
        await handlers.handle_context_tile(session, request)
        await handlers.handle_context_tile(session, request)
    finally:
        beat.cancel()
    assert len(builds) == 1, f"warm calls rebuilt the index: {len(builds)} builds in all"
    assert handlers.DISPATCH["session.ping"] is handlers.handle_session_ping


def test_a_tile_digest_changes_with_its_stamp_or_its_sources_generation_and_not_otherwise():
    project = _context_project([_point(TILE_E + 5.0, TILE_N + 5.0)])
    key = ("buildings", -1458, -2002)
    entries = list(project.sources.items())
    digest = context_module.build_index(entries, (1, BASE)).tiles[key].digest
    assert context_module.build_index(entries, (1, BASE)).tiles[key].digest == digest
    assert context_module.build_index(entries, (2, BASE)).tiles[key].digest != digest
    moved = BasePoint(BASE.easting + 1.0, BASE.northing, BASE.height)
    assert context_module.build_index(entries, (1, moved)).tiles[key].digest != digest
    entry = project.sources["src"]
    project.sources["src"] = SourceEntry(entry.dataset, dict(entry.payloads))
    renewed = list(project.sources.items())
    assert context_module.build_index(renewed, (1, BASE)).tiles[key].digest != digest


def _named_points(label: str, *rows: tuple[float, float]) -> dict[str, Any]:
    return _collection(
        [
            {
                "type": "Feature",
                "id": f"{label}{i}",
                "geometry": {"type": "Point", "coordinates": [e, n]},
                "properties": {"name": f"{label}{i}"},
            }
            for i, (e, n) in enumerate(rows)
        ]
    )


async def _listing(ws) -> dict[tuple[str, int, int], dict[str, Any]]:
    reply, _ = await _call(ws, "t", "context.tiles", {})
    assert reply.type == "res", reply.error
    return {(tile["kind"], tile["tx"], tile["ty"]): tile for tile in reply.result["tiles"]}


async def test_a_warm_listing_computes_no_tile_origin_and_no_point_transform(monkeypatch):
    project = _context_project([_point(TILE_E + 5.0, TILE_N + 5.0), _point(TILE_E + 600.0, TILE_N + 5.0)])
    project.base_point = BASE
    session = _session(project)
    await handlers.handle_context_tiles(session, {})  # the cold listing builds the index and its origins
    calls = {"tile_origin": 0, "points_to_godot": 0}
    real_tile_origin = context_module.tile_origin
    real_points_to_godot = context_module.points_to_godot

    def counted_tile_origin(base: BasePoint, tx: int, ty: int) -> tuple[float, float, float]:
        calls["tile_origin"] += 1
        return real_tile_origin(base, tx, ty)

    def counted_points_to_godot(*args: Any, **kwargs: Any) -> Any:
        calls["points_to_godot"] += 1
        return real_points_to_godot(*args, **kwargs)

    monkeypatch.setattr(context_module, "tile_origin", counted_tile_origin)
    monkeypatch.setattr(context_module, "points_to_godot", counted_points_to_godot)
    monkeypatch.setattr(handlers, "points_to_godot", counted_points_to_godot)
    context_module.build_index(list(project.sources.items()), (0, BASE))
    assert calls["tile_origin"] >= 2, "the counters must see an index build, or the warm check proves nothing"
    calls.update(tile_origin=0, points_to_godot=0)
    reply, _ = await handlers.handle_context_tiles(session, {})
    assert len(reply["tiles"]) == 2
    assert calls == {"tile_origin": 0, "points_to_godot": 0}


async def test_a_new_terrain_revision_changes_every_digest_and_keeps_every_origin():
    project = _context_project([_point(TILE_E + 5.0, TILE_N + 5.0), _point(TILE_E + 600.0, TILE_N + 5.0)])
    project.base_point = BASE
    session = _session(project)
    first, _ = await handlers.handle_context_tiles(session, {})
    revision = project.terrain_cache().revision
    project.invalidate_terrain()
    assert project.terrain_cache().revision != revision
    second, _ = await handlers.handle_context_tiles(session, {})
    before = {(tile["kind"], tile["tx"], tile["ty"]): tile for tile in first["tiles"]}
    after = {(tile["kind"], tile["tx"], tile["ty"]): tile for tile in second["tiles"]}
    assert before.keys() == after.keys()
    assert len(before) == 2
    for key, tile in before.items():
        assert after[key]["digest"] != tile["digest"], (
            f"tile {key}: a new terrain revision must change its digest"
        )
        assert after[key]["origin"] == tile["origin"]


async def test_with_a_base_point_the_listed_origin_is_the_context_mesh_origin(server_url, tmp_path):
    e0, n0 = 512.0 * -1458, 512.0 * -2004
    alpha = write_geojson(
        tmp_path / "alpha.geojson",
        _named_points("a", (e0 + 40.0, n0 + 40.0), (e0 + 512.0 + 40.0, n0 + 40.0)),
    )
    tile = ("buildings", -1458, -2004)
    neighbour = ("buildings", -1457, -2004)
    async with connect(server_url) as ws:
        await _open(ws)
        # A base point 100 m north-east of the corner: the origins must follow it.
        reply, _ = await _call(
            ws,
            "b",
            "project.new",
            {
                "crs": "EPSG:5514",
                "base_point": {"easting": e0 + 100.0, "northing": n0 + 100.0, "height": 150.0},
            },
        )
        assert reply.type == "res", reply.error
        await _import(ws, "i1", "buildings", alpha)
        listing = await _listing(ws)
        assert {tile, neighbour} <= set(listing)
        assert list(listing[tile]["origin"]) == pytest.approx([-100.0, 0.0, 100.0])
        for key in (tile, neighbour):
            mesh, _ = await _call(ws, "m", "context.mesh", {"kind": "buildings", "tx": key[1], "ty": key[2]})
            assert mesh.type == "res", mesh.error
            assert list(mesh.result["origin"]) == list(listing[key]["origin"]), (
                f"tile {key}: origins disagree"
            )


async def test_hiding_one_source_changes_only_the_digests_of_its_tiles(server_url, tmp_path):
    e0, n0 = 512.0 * -1458, 512.0 * -2004
    only_alpha = ("buildings", -1458, -2004)  # alpha's features alone
    shared = ("buildings", -1457, -2004)  # one feature of alpha and one of beta
    only_beta = ("buildings", -1458, -2003)  # beta's features alone
    alpha = write_geojson(
        tmp_path / "alpha.geojson",
        _named_points("a", (e0 + 40.0, n0 + 40.0), (e0 + 300.0, n0 + 60.0), (e0 + 512.0 + 40.0, n0 + 40.0)),
    )
    beta = write_geojson(
        tmp_path / "beta.geojson",
        _named_points("b", (e0 + 512.0 + 100.0, n0 + 40.0), (e0 + 40.0, n0 + 512.0 + 40.0)),
    )
    async with connect(server_url) as ws:
        await _open(ws)
        source_alpha = (await _import(ws, "i1", "buildings", alpha))["source_id"]
        await _import(ws, "i2", "buildings", beta)
        before = await _listing(ws)
        assert {only_alpha, shared, only_beta} <= set(before)
        for key in (only_alpha, shared):
            origin = tuple(before[key]["origin"])
            mesh, _ = await _call(ws, "m", "context.mesh", {"kind": "buildings", "tx": key[1], "ty": key[2]})
            assert mesh.type == "res", mesh.error
            assert tuple(mesh.result["origin"]) == origin, f"tile {key}: the listing and the mesh disagree"
        assert all(tile["edge_m"] == 512.0 for tile in before.values())

        hidden, _ = await _call(ws, "h", "source.update", {"source_id": source_alpha, "shown": False})
        assert hidden.type == "res", hidden.error
        after = await _listing(ws)
        assert only_alpha not in after, "a tile with no visible feature is not listed"
        assert after[only_beta]["digest"] == before[only_beta]["digest"]
        assert after[shared]["digest"] != before[shared]["digest"]
        changed = {key for key in before if key in after and after[key]["digest"] != before[key]["digest"]}
        assert changed == {shared}

        shown, _ = await _call(ws, "s", "source.update", {"source_id": source_alpha, "shown": True})
        assert shown.type == "res", shown.error
        restored = await _listing(ws)
        assert {key: tile["digest"] for key, tile in restored.items()} == {
            key: tile["digest"] for key, tile in before.items()
        }


async def test_the_extent_covers_a_wood_that_reaches_past_its_tile():
    # An 800 m wood anchored in tile (-1458, -2002), reaching 200 m west of it and past its north edge: the
    # listed extent is the bounds of the wood, not of the tile (T-155 Part B).
    wood = _square(TILE_E - 200.0, TILE_N + 100.0, 800.0)
    project = _context_project([wood], SourceKind.VEGETATION)
    project.base_point = BASE
    reply, _ = await handlers.handle_context_tiles(_session(project), {})
    (tile,) = reply["tiles"]
    assert (tile["tx"], tile["ty"]) == (-1458, -2002)
    corners = points_to_godot(
        np.array([[TILE_E - 200.0, TILE_N + 100.0, 0.0], [TILE_E + 600.0, TILE_N + 900.0, 0.0]]),
        BASE,
        dtype=np.float64,
    )
    # z is the negated northing, so the north corner holds the smaller z: take the bounds of both corners.
    expected = (
        float(corners[:, 0].min()),
        float(corners[:, 2].min()),
        float(corners[:, 0].max()),
        float(corners[:, 2].max()),
    )
    assert tile["extent"] == pytest.approx(expected, abs=1e-6)
    origin = tile["origin"]
    assert tile["extent"][0] < origin[0] and tile["extent"][2] > origin[0] + 512.0


async def test_a_tile_extent_is_the_union_of_all_its_members_not_of_the_first():
    # Two members anchored in the same tile: the second reaches further north-east than the first, so the
    # listed extent is the bounds of both, not of the first member alone (T-155 Part B).
    first = _square(TILE_E + 100.0, TILE_N + 100.0, 50.0)
    second = _square(TILE_E + 300.0, TILE_N + 400.0, 80.0)
    project = _context_project([first, second], SourceKind.VEGETATION)
    project.base_point = BASE
    reply, _ = await handlers.handle_context_tiles(_session(project), {})
    (tile,) = reply["tiles"]
    assert (tile["tx"], tile["ty"]) == (-1458, -2002)

    def corners(e: float, n: float, size: float) -> list[list[float]]:
        return [[e, n, 0.0], [e + size, n, 0.0], [e + size, n + size, 0.0], [e, n + size, 0.0]]

    members = corners(TILE_E + 100.0, TILE_N + 100.0, 50.0) + corners(TILE_E + 300.0, TILE_N + 400.0, 80.0)
    both = points_to_godot(np.array(members), BASE, dtype=np.float64)
    expected = (
        float(both[:, 0].min()),
        float(both[:, 2].min()),
        float(both[:, 0].max()),
        float(both[:, 2].max()),
    )
    assert tile["extent"] == pytest.approx(expected, abs=1e-6)


async def test_a_warm_listing_computes_no_tile_extent(monkeypatch):
    project = _context_project([_point(TILE_E + 5.0, TILE_N + 5.0), _point(TILE_E + 600.0, TILE_N + 5.0)])
    project.base_point = BASE
    session = _session(project)
    await handlers.handle_context_tiles(session, {})  # the cold listing builds the index and its extents
    calls = {"tile_extent": 0}
    real_tile_extent = context_module.tile_extent

    def counted_tile_extent(features, base):
        calls["tile_extent"] += 1
        return real_tile_extent(features, base)

    monkeypatch.setattr(context_module, "tile_extent", counted_tile_extent)
    context_module.build_index(list(project.sources.items()), (0, BASE))
    assert calls["tile_extent"] >= 2, "the counter must see an index build, or the warm check proves nothing"
    calls["tile_extent"] = 0
    reply, _ = await handlers.handle_context_tiles(session, {})
    assert len(reply["tiles"]) == 2
    assert calls["tile_extent"] == 0
