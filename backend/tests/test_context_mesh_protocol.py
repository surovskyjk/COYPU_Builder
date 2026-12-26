"""T-151, Part A: `context.mesh` over the wire: the surfaces, the object summaries and their GUIDs, the
refusals, the cache, the frame cap, the off-loop bake, the read scope and the persistence of a buildings
source with its height settings. Synthetic footprints only, written by the test.
"""

from __future__ import annotations

import asyncio
import re
import threading
import time
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from websockets.asyncio.client import connect

from coypu_io_gis.sources import registry
from coypu_io_gis.terrain import register_builtin_readers
from coypu_io_gis.vector import register_vector_readers
from coypu_io_mesh.context_mesh import MESH_BUILDERS
from coypu_kernel.crs import BasePoint
from coypu_kernel.terrain_surface import TerrainStack
from coypu_model.context import ContextFeature, GeometryType
from coypu_model.sources import SourceKind
from coypu_protocol import PROTOCOL_VERSION
from coypu_protocol.codec import decode_frame, encode_frame, frame_size, unpack_blob
from coypu_protocol.messages import METHODS, Envelope, Stability
from coypu_server import handlers
from coypu_server.app import serve
from coypu_server.context import MAX_FRAME_BYTES, OBJECT_SUMMARY_BYTES, BakedMesh, ContextItem, drape_features
from coypu_server.session import ContextCache, ProjectState
from fixtures.synthetic.vector import write_geojson
from test_context_tiles import _call, _import, _open

E0, N0 = 512.0 * -1458, 512.0 * -2004  # the south-west corner of tile (-1458, -2004)
INBOUND_BUFFER = 16 * 1024 * 1024  # the client's websocket inbound buffer (client/ipc/websocket_client.gd)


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


def _footprints(count: int, size: float = 4.0, pitch: float = 7.0, columns: int = 71) -> list[dict[str, Any]]:
    """`count` square footprints on one tile, `pitch` metres apart, with heights 6 to 10 m."""
    features = []
    for index in range(count):
        column, row = index % columns, index // columns
        e = E0 + 5.0 + column * pitch
        n = N0 + 5.0 + row * pitch
        ring = [[e, n], [e + size, n], [e + size, n + size], [e, n + size], [e, n]]
        features.append(
            {
                "type": "Feature",
                "id": f"b{index}",
                "geometry": {"type": "Polygon", "coordinates": [ring]},
                "properties": {"building": "yes", "height": str(6 + index % 5)},
            }
        )
    return features


def _mixed_scene(tmp_path: Path) -> Path:
    """Three footprints, a point and a line, all on tile (-1458, -2004)."""
    features = _footprints(3, size=12.0, pitch=20.0, columns=3)
    features.append(
        {
            "type": "Feature",
            "id": "p",
            "geometry": {"type": "Point", "coordinates": [E0 + 300, N0 + 300]},
            "properties": {"name": "point"},
        },  # fmt: skip
    )
    features.append(
        {
            "type": "Feature",
            "id": "l",
            "geometry": {"type": "LineString", "coordinates": [[E0 + 300, N0 + 320], [E0 + 340, N0 + 320]]},
            "properties": {"name": "line"},
        },  # fmt: skip
    )
    return write_geojson(tmp_path / "scene.geojson", {"type": "FeatureCollection", "features": features})


def _footprint_file(tmp_path: Path, count: int, name: str = "many.geojson") -> Path:
    return write_geojson(tmp_path / name, {"type": "FeatureCollection", "features": _footprints(count)})


def _connect(url: str):
    return connect(url, max_size=INBOUND_BUFFER)


async def _mesh(ws, request_id: str, kind: str = "buildings", tx: int = -1458, ty: int = -2004):
    reply, tail = await _call(ws, request_id, "context.mesh", {"kind": kind, "tx": tx, "ty": ty})
    return reply, tail


def _blobs(reply, tail) -> dict[str, bytes]:
    return {blob.name: unpack_blob(tail, blob).tobytes() for blob in reply.blobs}


def _spy(monkeypatch, counter: list[int], release: threading.Event | None = None, started=None):
    real = MESH_BUILDERS[SourceKind.BUILDINGS]

    def wrapper(draped, context):
        counter.append(1)
        if started is not None:
            started.set()
        if release is not None:
            release.wait(10.0)
        return real(draped, context)

    monkeypatch.setitem(MESH_BUILDERS, SourceKind.BUILDINGS, wrapper)


# --- the answer ---------------------------------------------------------------------------------------------


def test_the_method_is_experimental_read_only_and_effect_free():
    spec = next(spec for spec in METHODS if spec.name == "context.mesh")
    assert spec.stability is Stability.EXPERIMENTAL
    assert spec.mutates is False and spec.effects == ()


async def test_buildings_answer_walls_and_roofs_with_the_guids_context_tile_reports(server_url, tmp_path):
    scene = _mixed_scene(tmp_path)
    async with _connect(server_url) as ws:
        await _open(ws)
        await _import(ws, "i1", "buildings", scene)
        tile, _ = await _call(ws, "t", "context.tile", {"kind": "buildings", "tx": -1458, "ty": -2004})
        reply, tail = await _mesh(ws, "m")
        assert reply.type == "res", reply.error
        result = reply.result
        assert result["kind"] == "buildings" and (result["tx"], result["ty"]) == (-1458, -2004)
        assert [s["name"] for s in result["surfaces"]] == ["walls", "roofs", "shell"]
        assert [s["material"] for s in result["surfaces"]] == [
            "building_wall",
            "building_roof",
            "building_shell",
        ]
        assert result["skipped"] == 2  # the point and the line
        assert result["roofless"] == 0
        assert result["instances"] == []
        polygon_ids = {f["id"] for f in tile.result["features"] if f["geometry"] == "polygon"}
        assert {o["id"] for o in result["objects"]} == polygon_ids and len(polygon_ids) == 3
        assert {o["height_rule"] for o in result["objects"]} == {"attribute"}
        assert {o["source_id"] for o in result["objects"]} == {tile.result["features"][0]["source_id"]}
        blobs = _blobs(reply, tail)
        for surface in result["surfaces"]:
            positions = np.frombuffer(blobs[f"{surface['name']}.positions"], dtype="<f4").reshape(-1, 3)
            normals = np.frombuffer(blobs[f"{surface['name']}.normals"], dtype="<f4").reshape(-1, 3)
            indices = np.frombuffer(blobs[f"{surface['name']}.indices"], dtype="<u4")
            ranges = np.frombuffer(blobs[f"{surface['name']}.object_ranges"], dtype="<i4")
            assert len(positions) == surface["vertices"] and len(normals) == len(positions)
            assert len(indices) == 3 * surface["triangles"] and indices.max() < len(positions)
            assert len(ranges) == len(result["objects"]) + 1 and ranges[-1] == len(indices)
        arrays = {f"{s}.{k}" for s in ("walls", "roofs", "shell")
                  for k in ("positions", "normals", "indices", "object_ranges")}  # fmt: skip
        assert blobs.keys() == arrays | {"shell.facade"}
        facade = np.frombuffer(blobs["shell.facade"], dtype="<f4")
        assert len(facade) == 4 * result["surfaces"][2]["vertices"]


async def test_an_object_summary_carries_its_height_rule_inputs_and_levels(server_url, tmp_path):
    scene = _mixed_scene(tmp_path)
    async with _connect(server_url) as ws:
        await _open(ws)
        await _import(ws, "i1", "buildings", scene)
        reply, _ = await _mesh(ws, "m")
        summary = reply.result["objects"][0]
        assert set(summary) == {
            "id", "source_id", "subclass", "height_m", "height_rule", "foot_y", "roof_y", "inputs",
        }  # fmt: skip
        assert summary["height_m"] == pytest.approx(float(summary["inputs"]["value"]))
        assert summary["inputs"]["attribute"] == "height"
        assert summary["roof_y"] - summary["foot_y"] == pytest.approx(summary["height_m"])  # fmt: skip


async def test_an_empty_tile_answers_an_empty_mesh_of_both_surfaces(server_url, tmp_path):
    async with _connect(server_url) as ws:
        await _open(ws)
        reply, _ = await _mesh(ws, "m")
        assert reply.type == "res", reply.error
        assert [s["vertices"] for s in reply.result["surfaces"]] == [0, 0]
        assert reply.result["objects"] == [] and reply.result["skipped"] == 0
        assert len(reply.blobs) == 8


# --- refusals -----------------------------------------------------------------------------------------------


@pytest.mark.parametrize("kind", ["terrain", "nonsense"])
async def test_a_kind_with_no_builder_or_no_such_kind_is_refused_with_bad_params(server_url, kind):
    async with _connect(server_url) as ws:
        await _open(ws)
        reply, _ = await _mesh(ws, "m", kind=kind)
        assert (reply.type, reply.error.code) == ("err", "E_BAD_PARAMS")


async def test_a_mesh_over_the_frame_cap_is_refused_before_it_is_built(server_url, tmp_path, monkeypatch):
    scene = _mixed_scene(tmp_path)
    counter: list[int] = []
    _spy(monkeypatch, counter)
    monkeypatch.setattr(handlers, "MAX_FRAME_BYTES", 1000)
    async with _connect(server_url) as ws:
        await _open(ws)
        await _import(ws, "i1", "buildings", scene)
        reply, _ = await _mesh(ws, "m")
        assert (reply.type, reply.error.code) == ("err", "E_BAD_PARAMS")
        assert "could need" in reply.error.message and "1000 bytes" in reply.error.message
    assert counter == []


async def test_a_frame_over_the_cap_after_the_build_is_refused_with_its_exact_size(
    server_url, tmp_path, monkeypatch
):
    scene = _mixed_scene(tmp_path)
    counter: list[int] = []
    _spy(monkeypatch, counter)
    monkeypatch.setattr(handlers, "mesh_bytes_estimate", lambda features: 0)
    monkeypatch.setattr(handlers, "MAX_FRAME_BYTES", 1000)
    async with _connect(server_url) as ws:
        await _open(ws)
        await _import(ws, "i1", "buildings", scene)
        reply, _ = await _mesh(ws, "m")
        assert (reply.type, reply.error.code) == ("err", "E_BAD_PARAMS")
        assert (
            "would need" in reply.error.message and "more than the limit of 1000 bytes" in reply.error.message
        )
    assert counter == [1]


async def test_import_inspect_suggests_the_height_attribute_the_file_carries(server_url, tmp_path):
    scene = _mixed_scene(tmp_path)
    async with _connect(server_url) as ws:
        await _open(ws)
        reply, _ = await _call(ws, "i", "import.inspect", {"path": str(scene), "kind": "buildings"})
        assert reply.type == "res", reply.error
        suggested = reply.result["suggested_settings"]
        assert suggested["height_attribute"] == "height" and suggested["floors_attribute"] is None


async def test_a_bad_height_attribute_setting_is_refused_with_bad_params(server_url, tmp_path):
    scene = _mixed_scene(tmp_path)
    async with _connect(server_url) as ws:
        await _open(ws)
        reply, _ = await _call(
            ws,
            "i",
            "import.run",
            {
                "settings": {"horizontal_crs": "EPSG:5514", "height_attribute": ""},
                "kind": "buildings",
                "path": str(scene),
            },
        )
        assert (reply.type, reply.error.code) == ("err", "E_BAD_PARAMS")


# --- the cache ----------------------------------------------------------------------------------------------


async def test_the_second_call_is_served_from_the_cache(server_url, tmp_path, monkeypatch):
    scene = _mixed_scene(tmp_path)
    counter: list[int] = []
    _spy(monkeypatch, counter)
    async with _connect(server_url) as ws:
        await _open(ws)
        await _import(ws, "i1", "buildings", scene)
        first, first_tail = await _mesh(ws, "a")
        second, second_tail = await _mesh(ws, "b")
    assert counter == [1]
    assert first.result == second.result
    assert _blobs(first, first_tail) == _blobs(second, second_tail)


def test_a_base_point_set_after_a_mesh_was_cached_replaces_the_cache():
    project = ProjectState(project_id="p")
    cache = project.context_cache()
    cache.put_tile(("mesh.buildings", -1458, -2004), ({}, {}))
    assert cache.get_tile(("mesh.buildings", -1458, -2004)) is not None
    project.base_point = BasePoint(E0, N0, 300.0)
    fresh = project.context_cache()
    assert fresh is not cache
    assert fresh.get_tile(("mesh.buildings", -1458, -2004)) is None


async def test_a_hidden_source_changes_the_fingerprint_and_the_mesh_is_baked_again(
    server_url, tmp_path, monkeypatch
):
    scene = _mixed_scene(tmp_path)
    counter: list[int] = []
    _spy(monkeypatch, counter)
    async with _connect(server_url) as ws:
        await _open(ws)
        imported = await _import(ws, "i1", "buildings", scene)
        await _mesh(ws, "a")
        hidden, _ = await _call(
            ws, "h", "source.update", {"source_id": imported["source_id"], "shown": False}
        )
        assert hidden.type == "res", hidden.error
        after, _ = await _mesh(ws, "b")
        assert after.result["objects"] == [] and counter == [1, 1]


async def _send_mesh(ws, request_id: str) -> None:
    await ws.send(
        encode_frame(
            Envelope(
                v=PROTOCOL_VERSION,
                id=request_id,
                type="req",
                method="context.mesh",
                params={"kind": "buildings", "tx": -1458, "ty": -2004},
            )
        )
    )


async def _reply_for(ws, request_id: str):
    """The next reply to `request_id`; replies to other requests that arrive first are skipped."""
    while True:
        envelope, tail = decode_frame(await asyncio.wait_for(ws.recv(), 10.0))
        if envelope.id == request_id:
            return envelope, tail


async def _wait_until(predicate, seconds: float = 10.0) -> None:
    for _ in range(int(seconds / 0.02)):
        if predicate():
            return
        await asyncio.sleep(0.02)
    raise AssertionError("the condition was not reached in time")


async def _hide_then_request(ws, source_id: str) -> None:
    """Hides a source and asks for a mesh while it is hidden. The cache then moves to the hidden
    fingerprint, so that showing the source again is a new fingerprint: a toggle with no request in
    between gives back the same fingerprint, and the cache of the shown state still holds."""
    hidden, _ = await _call(ws, "h", "source.update", {"source_id": source_id, "shown": False})
    assert hidden.type == "res", hidden.error
    reply, _ = await _mesh(ws, "hidden")
    assert reply.type == "res", reply.error


# --- the shared bake, the re-check and the deadline (T-151 A, decision 4 and 5) -----------------------------


async def test_two_concurrent_requests_for_one_mesh_share_one_bake(server_url, tmp_path, monkeypatch):
    scene = _mixed_scene(tmp_path)
    counter: list[int] = []
    release = threading.Event()
    started = threading.Event()
    _spy(monkeypatch, counter, release=release, started=started)
    async with _connect(server_url) as ws:
        await _open(ws)
        await _import(ws, "i1", "buildings", scene)
        await _send_mesh(ws, "a")
        await _wait_until(started.is_set)
        await _send_mesh(ws, "b")
        await asyncio.sleep(0.3)  # the second request reaches the shared bake while the first is in flight
        release.set()
        first, _ = await _reply_for(ws, "a")
        second, _ = await _reply_for(ws, "b")
    assert counter == [1]
    assert first.type == "res" and first.result == second.result


async def test_the_re_check_after_the_terrain_wait_serves_a_mesh_baked_meanwhile(
    server_url, tmp_path, monkeypatch
):
    scene = _mixed_scene(tmp_path)
    counter: list[int] = []
    release = threading.Event()
    started = threading.Event()
    _spy(monkeypatch, counter, release=release, started=started)
    real_terrain = handlers._ensure_terrain
    terrain_waits: list[int] = []
    armed = False
    go = asyncio.Event()

    async def gated_terrain(session, project):
        if armed:
            terrain_waits.append(1)
            if len(terrain_waits) == 2:
                await go.wait()
        return await real_terrain(session, project)

    monkeypatch.setattr(handlers, "_ensure_terrain", gated_terrain)
    async with _connect(server_url) as ws:
        await _open(ws)
        await _import(ws, "i1", "buildings", scene)
        armed = True
        await _send_mesh(ws, "a")
        await _wait_until(started.is_set)
        await _send_mesh(ws, "b")  # misses the cache, then waits for the terrain while `a` bakes
        await _wait_until(lambda: len(terrain_waits) == 2)
        release.set()
        first, _ = await _reply_for(ws, "a")
        go.set()
        second, _ = await _reply_for(ws, "b")
    assert counter == [1]
    assert first.type == "res" and first.result == second.result


async def test_a_tile_over_the_bake_deadline_is_refused_and_the_refusal_is_cached(
    server_url, tmp_path, monkeypatch
):
    scene = _mixed_scene(tmp_path)
    counter: list[int] = []
    _spy(monkeypatch, counter)
    monkeypatch.setattr(handlers, "MESH_BAKE_DEADLINE_S", 0)
    async with _connect(server_url) as ws:
        await _open(ws)
        await _import(ws, "i1", "buildings", scene)
        await _send_mesh(ws, "a")
        first, _ = await _reply_for(ws, "a")
        await _send_mesh(ws, "b")
        second, _ = await _reply_for(ws, "b")
    for reply in (first, second):
        assert (reply.type, reply.error.code) == ("err", "E_BAD_PARAMS")
        assert "took longer than 0 s to build; the file may be crafted" in reply.error.message
    assert counter == [1]


async def test_a_warm_mesh_is_served_before_any_feature_lookup_or_size_estimate(
    server_url, tmp_path, monkeypatch
):
    scene = _mixed_scene(tmp_path)
    async with _connect(server_url) as ws:
        await _open(ws)
        await _import(ws, "i1", "buildings", scene)
        cold, cold_tail = await _mesh(ws, "a")
        assert cold.type == "res", cold.error

        async def refuse_lookup(*_args, **_kwargs):
            raise AssertionError("a warm mesh looks up no feature")

        def refuse_estimate(*_args, **_kwargs):
            raise AssertionError("a warm mesh sizes nothing")

        monkeypatch.setattr(handlers, "_context_index", refuse_lookup)
        monkeypatch.setattr(handlers, "mesh_bytes_estimate", refuse_estimate)
        warm, warm_tail = await _mesh(ws, "b")
    assert warm.type == "res", warm.error
    assert warm.result == cold.result and _blobs(warm, warm_tail) == _blobs(cold, cold_tail)


def test_a_baked_mesh_counts_its_bytes_against_the_cap_of_the_draped_tiles():
    cache = ContextCache(max_bytes=1000)
    blob = np.zeros(75, dtype=np.float64)  # 600 bytes
    cache.put_tile(("mesh.buildings", 0, 0), BakedMesh({}, {"walls.positions": blob}))
    assert cache.size == 600
    cache.put_tile(("mesh.buildings", 1, 0), BakedMesh({}, {"walls.positions": blob}))
    assert cache.size == 600
    assert cache.get_tile(("mesh.buildings", 0, 0)) is None


async def test_context_mesh_is_one_of_the_read_scope_methods(server_url, tmp_path):
    scene = _mixed_scene(tmp_path)
    async with _connect(server_url) as app, _connect(server_url) as reader:
        await _call(app, "h", "session.hello", {"role": "app", "client": "pytest", "client_version": "0"})
        await _call(app, "p", "project.new", {"crs": "EPSG:5514"})
        await _import(app, "i1", "buildings", scene)
        await _call(
            reader,
            "h",
            "session.hello",
            {"join": "app", "scope": "read", "client": "pytest", "client_version": "0"},
        )
        reply, _ = await _mesh(reader, "m")
        assert reply.type == "res", reply.error


# --- off the loop -------------------------------------------------------------------------------------------


async def test_session_ping_still_answers_while_a_mesh_is_baked(server_url, tmp_path, monkeypatch):
    scene = _mixed_scene(tmp_path)
    release = threading.Event()
    started = threading.Event()
    _spy(monkeypatch, [], release=release, started=started)
    async with _connect(server_url) as ws:
        await _open(ws)
        await _import(ws, "i1", "buildings", scene)
        await ws.send(
            encode_frame(
                Envelope(
                    v=PROTOCOL_VERSION,
                    id="slow",
                    type="req",
                    method="context.mesh",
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


async def test_a_bake_of_5000_footprints_does_not_hold_up_session_ping(server_url, tmp_path):
    many = _footprint_file(tmp_path, 5000)
    async with _connect(server_url) as ws:
        await _open(ws)
        await _import(ws, "i1", "buildings", many)
        await ws.send(
            encode_frame(
                Envelope(
                    v=PROTOCOL_VERSION,
                    id="bake",
                    type="req",
                    method="context.mesh",
                    params={"kind": "buildings", "tx": -1458, "ty": -2004},
                )
            )
        )
        await ws.send(
            encode_frame(Envelope(v=PROTOCOL_VERSION, id="ping", type="req", method="session.ping"))
        )
        order: list[str] = []
        while len(order) < 2:
            frame = await asyncio.wait_for(ws.recv(), 60.0)
            envelope, _ = decode_frame(frame)
            if envelope.type == "res":
                order.append(envelope.id)
        assert order[0] == "ping"
        assert order[1] == "bake"


# --- persistence --------------------------------------------------------------------------------------------


async def test_save_and_open_give_the_same_objects_and_blobs_and_the_height_settings_survive(
    server_url, tmp_path
):
    scene = _mixed_scene(tmp_path)
    target = tmp_path / "project.coypub"
    async with _connect(server_url) as ws:
        await _open(ws)
        imported = await _import(
            ws, "i1", "buildings", scene, height_attribute="height", floors_attribute="lv"
        )
        before, before_tail = await _mesh(ws, "a")
        saved, _ = await _call(ws, "s", "project.save", {"path": str(target)})
        assert saved.type == "res", saved.error
        opened, _ = await _call(ws, "o", "project.open", {"path": str(target)})
        assert opened.type == "res", opened.error
        after, after_tail = await _mesh(ws, "b")
        assert after.result == before.result
        assert _blobs(after, after_tail) == _blobs(before, before_tail)
        got, _ = await _call(ws, "g", "source.get", {"source_id": imported["source_id"]})
        assert got.result["settings"]["height_attribute"] == "height"
        assert got.result["settings"]["floors_attribute"] == "lv"


# --- the largest synthetic tile -----------------------------------------------------------------------------


async def test_the_largest_synthetic_tile_fits_the_frame_cap(server_url, tmp_path):
    many = _footprint_file(tmp_path, 5000)
    async with _connect(server_url) as ws:
        await _open(ws)
        await _import(ws, "i1", "buildings", many)
        reply, tail = await _mesh(ws, "m")
    assert reply.type == "res", reply.error
    assert len(reply.result["objects"]) == 5000
    assert len(tail) < MAX_FRAME_BYTES
    assert {o["height_rule"] for o in reply.result["objects"]} == {"attribute"}


# --- fix round 2: the deadline, the frame size, the refusals and the drape (T-151 A, items 2 to 4) ---


async def test_the_builder_starts_with_twenty_seconds_of_deadline_to_spend(server_url, tmp_path, monkeypatch):
    scene = _mixed_scene(tmp_path)
    seen: list[float] = []
    real = MESH_BUILDERS[SourceKind.BUILDINGS]

    def spy(draped, context):
        seen.append(context.deadline - time.monotonic())
        return real(draped, context)

    monkeypatch.setitem(MESH_BUILDERS, SourceKind.BUILDINGS, spy)
    async with _connect(server_url) as ws:
        await _open(ws)
        await _import(ws, "i1", "buildings", scene)
        reply, _ = await _mesh(ws, "m")
    assert reply.type == "res", reply.error
    assert len(seen) == 1 and 19.0 < seen[0] <= 20.0


async def test_the_frame_size_the_server_checks_is_the_real_frame_less_the_request_id(
    server_url, tmp_path, monkeypatch
):
    scene = _mixed_scene(tmp_path)
    async with _connect(server_url) as ws:
        await _open(ws)
        imported = await _import(ws, "i1", "buildings", scene)
        await _send_mesh(ws, "m")
        raw = await asyncio.wait_for(ws.recv(), 10.0)
        await _hide_then_request(ws, imported["source_id"])  # the cache moves to the hidden fingerprint
        monkeypatch.setattr(handlers, "MAX_FRAME_BYTES", 1000)
        monkeypatch.setattr(handlers, "mesh_bytes_estimate", lambda features: 0)
        shown = {"source_id": imported["source_id"], "shown": True}
        toggled, _ = await _call(ws, "h", "source.update", shown)
        assert toggled.type == "res", toggled.error
        refused, _ = await _mesh(ws, "m")  # a new shown fingerprint: baked, and over the small limit
    envelope, tail = decode_frame(raw)
    assert envelope.type == "res"
    blobs = {blob.name: unpack_blob(tail, blob) for blob in envelope.blobs}
    real_size = frame_size(envelope.result, blobs, method="context.mesh") + len("m")
    assert len(raw) == real_size
    assert refused.type == "err", refused.error
    checked = int(re.search(r"would need (\d+) bytes", refused.error.message).group(1))
    assert checked + len("m") == len(raw)


async def test_two_requests_sharing_a_bake_that_is_refused_both_get_bad_params(
    server_url, tmp_path, monkeypatch
):
    scene = _mixed_scene(tmp_path)
    counter: list[int] = []
    release = threading.Event()
    started = threading.Event()
    _spy(monkeypatch, counter, release=release, started=started)
    monkeypatch.setattr(handlers, "MESH_BAKE_DEADLINE_S", 0)
    async with _connect(server_url) as ws:
        await _open(ws)
        await _import(ws, "i1", "buildings", scene)
        await _send_mesh(ws, "a")
        await _wait_until(started.is_set)
        await _send_mesh(ws, "b")
        await asyncio.sleep(0.3)  # the second request waits on the first's bake
        release.set()
        first, _ = await _reply_for(ws, "a")
        second, _ = await _reply_for(ws, "b")
    for reply in (first, second):
        assert (reply.type, reply.error.code) == ("err", "E_BAD_PARAMS")
    assert counter == [1]


async def test_a_bake_that_fails_once_is_released_and_the_next_request_bakes_again(
    server_url, tmp_path, monkeypatch
):
    scene = _mixed_scene(tmp_path)
    real = MESH_BUILDERS[SourceKind.BUILDINGS]
    calls: list[int] = []

    def flaky(draped, context):
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("the first bake fails")
        return real(draped, context)

    monkeypatch.setitem(MESH_BUILDERS, SourceKind.BUILDINGS, flaky)
    async with _connect(server_url) as ws:
        await _open(ws)
        await _import(ws, "i1", "buildings", scene)
        first, _ = await _mesh(ws, "a")
        second, _ = await _mesh(ws, "b")
    assert (first.type, first.error.code) == ("err", "E_INTERNAL")
    assert second.type == "res", second.error
    assert calls == [1, 1]


async def test_an_oversize_frame_is_refused_and_the_refusal_is_cached(server_url, tmp_path, monkeypatch):
    scene = _mixed_scene(tmp_path)
    counter: list[int] = []
    _spy(monkeypatch, counter)
    monkeypatch.setattr(handlers, "mesh_bytes_estimate", lambda features: 0)
    monkeypatch.setattr(handlers, "MAX_FRAME_BYTES", 1000)
    async with _connect(server_url) as ws:
        await _open(ws)
        await _import(ws, "i1", "buildings", scene)
        first, _ = await _mesh(ws, "a")
        second, _ = await _mesh(ws, "b")
    for reply in (first, second):
        assert (reply.type, reply.error.code) == ("err", "E_BAD_PARAMS")
        assert "would need" in reply.error.message
    assert counter == [1]


async def test_a_cached_refusal_is_cleared_by_a_new_fingerprint(server_url, tmp_path, monkeypatch):
    scene = _mixed_scene(tmp_path)
    counter: list[int] = []
    _spy(monkeypatch, counter)
    monkeypatch.setattr(handlers, "MESH_BAKE_DEADLINE_S", 0)
    async with _connect(server_url) as ws:
        await _open(ws)
        imported = await _import(ws, "i1", "buildings", scene)
        refused, _ = await _mesh(ws, "a")
        assert (refused.type, refused.error.code) == ("err", "E_BAD_PARAMS")
        monkeypatch.setattr(handlers, "MESH_BAKE_DEADLINE_S", 20)
        await _hide_then_request(ws, imported["source_id"])
        shown = {"source_id": imported["source_id"], "shown": True}
        toggled, _ = await _call(ws, "h", "source.update", shown)
        assert toggled.type == "res", toggled.error
        again, _ = await _mesh(ws, "b")
    assert again.type == "res", again.error
    assert counter == [1, 1, 1]  # the refused bake, the hidden one, and the shown one, which bakes again


def test_a_baked_mesh_counts_the_memory_of_its_object_summaries():
    # The largest summary measured is 655 bytes (an ATTRIBUTE rule), see coypu_server/context.py.
    assert OBJECT_SUMMARY_BYTES >= 655
    baked = BakedMesh({"objects": [{}] * 3}, {"walls.positions": np.zeros(75, dtype=np.float64)})
    assert baked.nbytes == 600 + 3 * OBJECT_SUMMARY_BYTES


class _Ground:
    def __init__(self, height: float):
        self.height = height

    def heights(self, e, n):
        return np.full(np.asarray(e).shape, self.height, dtype=np.float64)

    def bounds(self):
        return (-1e9, -1e9, 1e9, 1e9)


def test_the_drape_of_a_mesh_is_on_the_bare_ground_under_a_surface_model():
    stack = TerrainStack((_Ground(115.0), _Ground(100.0)), surface_model=(True, False))
    coords = np.array([[10.0, 10.0], [20.0, 10.0], [20.0, 20.0], [10.0, 20.0], [10.0, 10.0]])
    feature = ContextFeature(
        "b", GeometryType.POLYGON, coords, np.array([0], np.int32), np.array([0], np.int32), {},
        (10.0, 10.0), "building",
    )  # fmt: skip
    draped = drape_features(
        [ContextItem(SourceKind.BUILDINGS, "b", "s", feature)], stack, BasePoint(0.0, 0.0, 100.0)
    )
    assert np.allclose(draped[0].heights, 100.0)
