"""T-153: `context.mesh {kind: water}` over the wire: the `water` and `watercourse` surfaces, the GUID-bearing
object summaries in each surface's ranges, the skipped point, and save and open giving the same blobs.
Synthetic features written by the test.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import laspy
import numpy as np
import pytest
from websockets.asyncio.client import connect

from coypu_builder.io.sources import registry
from coypu_builder.io.terrain import register_builtin_readers
from coypu_builder.io.vector import register_vector_readers
from coypu_builder.server import serve
from coypu_builder.server.codec import unpack_blob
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


def _connect(url: str):
    return connect(url, max_size=INBOUND_BUFFER)


def _terrain_scene(tmp_path: Path) -> Path:
    """A LAS ground of the tile and a margin, 20 m apart, rising 1 cm per metre eastwards (EPSG:5514)."""
    grid = np.arange(-20.0, 540.0, 20.0)
    east, north = np.meshgrid(E0 + grid, N0 + grid)
    points = np.column_stack([east.ravel(), north.ravel(), 200.0 + 0.01 * (east.ravel() - E0)])
    las = tmp_path / "terrain.las"
    header = laspy.LasHeader(point_format=6, version="1.4")
    header.scales = [1e-3] * 3
    header.offsets = [E0 - 100.0, N0 - 100.0, 150.0]
    data = laspy.LasData(header)
    data.x, data.y, data.z = points[:, 0], points[:, 1], points[:, 2]
    data.write(las)
    return las


def _water_scene(tmp_path: Path) -> Path:
    """A lake, a river with an 8 m width attribute, and a spring point, all on tile (-1458, -2004)."""
    ring = [
        [E0 + 10, N0 + 10],
        [E0 + 40, N0 + 10],
        [E0 + 40, N0 + 40],
        [E0 + 10, N0 + 40],
        [E0 + 10, N0 + 10],
    ]
    features: list[dict[str, Any]] = [
        {
            "type": "Feature",
            "id": "lake",
            "geometry": {"type": "Polygon", "coordinates": [ring]},
            "properties": {},
        },
        {
            "type": "Feature",
            "id": "river",
            "geometry": {
                "type": "LineString",
                "coordinates": [[E0 + 100, N0 + 100], [E0 + 200, N0 + 100], [E0 + 200, N0 + 160]],
            },
            "properties": {"width": "8 m"},
        },
        {
            "type": "Feature",
            "id": "spring",
            "geometry": {"type": "Point", "coordinates": [E0 + 300, N0 + 300]},
            "properties": {},
        },
    ]
    return write_geojson(tmp_path / "water.geojson", {"type": "FeatureCollection", "features": features})


async def _mesh(ws, request_id: str, kind: str = "water", tx: int = -1458, ty: int = -2004):
    return await _call(ws, request_id, "context.mesh", {"kind": kind, "tx": tx, "ty": ty})


def _blobs(reply, tail) -> dict[str, bytes]:
    return {blob.name: unpack_blob(tail, blob).tobytes() for blob in reply.blobs}


async def test_water_answers_a_water_surface_and_a_watercourse_with_the_guids_of_the_tile(
    server_url, tmp_path
):
    scene = _water_scene(tmp_path)
    async with _connect(server_url) as ws:
        await _open(ws)
        await _import(ws, "terrain", "terrain", _terrain_scene(tmp_path))
        await _import(ws, "i1", "water", scene)
        tile, _ = await _call(ws, "t", "context.tile", {"kind": "water", "tx": -1458, "ty": -2004})
        reply, tail = await _mesh(ws, "m")
        assert reply.type == "res", reply.error
        result = reply.result
        assert result["kind"] == "water"
        assert [s["name"] for s in result["surfaces"]] == ["water", "watercourse"]
        assert [s["material"] for s in result["surfaces"]] == ["water", "watercourse"]
        assert result["skipped"] == 1  # the spring point
        assert result["roofless"] == 0 and result["instances"] == []
        polygon_and_line = {f["id"] for f in tile.result["features"] if f["geometry"] in ("polygon", "line")}
        assert {o["id"] for o in result["objects"]} == polygon_and_line and len(polygon_and_line) == 2
        areas = [o for o in result["objects"] if "level_y" in o]
        courses = [o for o in result["objects"] if "width_m" in o]
        assert len(areas) == 1 and len(courses) == 1
        assert set(areas[0]) == {
            "id",
            "source_id",
            "subclass",
            "level_y",
            "level_rule",
            "inputs",
            "area_m2",
        }
        assert areas[0]["inputs"] == {"terrain": "bare"}
        assert set(courses[0]) == {"id", "source_id", "subclass", "width_m", "width_rule", "length_m"}
        assert courses[0]["width_m"] == 8.0 and courses[0]["width_rule"] == "attribute"
        assert areas[0]["level_rule"] in ("shore", "anchor", "none")
        blobs = _blobs(reply, tail)
        for surface in result["surfaces"]:
            positions = np.frombuffer(blobs[f"{surface['name']}.positions"], dtype="<f4").reshape(-1, 3)
            indices = np.frombuffer(blobs[f"{surface['name']}.indices"], dtype="<u4")
            ranges = np.frombuffer(blobs[f"{surface['name']}.object_ranges"], dtype="<i4")
            assert len(positions) == surface["vertices"]
            assert len(indices) == 3 * surface["triangles"] and indices.max() < len(positions)
            assert len(ranges) == len(result["objects"]) + 1 and ranges[-1] == len(indices)
        assert blobs.keys() == {
            f"{s}.{k}"
            for s in ("water", "watercourse")
            for k in ("positions", "normals", "indices", "object_ranges")
        }


async def test_save_and_open_give_the_same_water_objects_and_blobs(server_url, tmp_path):
    scene = _water_scene(tmp_path)
    target = tmp_path / "project.coypub"
    async with _connect(server_url) as ws:
        await _open(ws)
        await _import(ws, "terrain", "terrain", _terrain_scene(tmp_path))
        await _import(ws, "i1", "water", scene)
        before, before_tail = await _mesh(ws, "a")
        assert [o["width_m"] for o in before.result["objects"] if "width_m" in o] == [8.0]
        saved, _ = await _call(ws, "s", "project.save", {"path": str(target)})
        assert saved.type == "res", saved.error
        opened, _ = await _call(ws, "o", "project.open", {"path": str(target)})
        assert opened.type == "res", opened.error
        after, after_tail = await _mesh(ws, "b")
        assert after.result == before.result
        assert _blobs(after, after_tail) == _blobs(before, before_tail)
        assert [o["width_m"] for o in after.result["objects"] if "width_m" in o] == [8.0]


async def test_a_second_water_request_is_served_from_the_cache_with_the_same_answer(server_url, tmp_path):
    scene = _water_scene(tmp_path)
    async with _connect(server_url) as ws:
        await _open(ws)
        await _import(ws, "i1", "water", scene)
        first, first_tail = await _mesh(ws, "a")
        second, second_tail = await _mesh(ws, "b")
        assert first.result == second.result
        assert _blobs(first, first_tail) == _blobs(second, second_tail)
