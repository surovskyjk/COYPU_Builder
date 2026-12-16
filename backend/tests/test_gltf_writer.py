"""The glTF writer of io-mesh (ADR 0028 §6, T-228): a valid GLB by a structural check and by T-192's
reader, the precision of a base-frame mesh about 15 km from the base point, shared meshes, determinism,
the winding, the cancel that leaves no file, and the keyed refusals. The mutants named in the spec are
killed by these tests."""

from __future__ import annotations

import json
import math
import struct
from pathlib import Path

import numpy as np
import pytest

from coypu_io_mesh import gltf_scene as gltf
from coypu_io_mesh.gltf_scene import SceneCamera, SceneExport, SceneLight, SceneMaterial, SceneMesh, SceneNode
from coypu_io_model.gltf import read_bytes
from coypu_kernel.cancel import Cancelled, CancelToken
from coypu_kernel.messages import MessageError

COMPONENT_BYTES = {5123: 2, 5125: 4, 5126: 4}
TYPE_WIDTH = {"SCALAR": 1, "VEC2": 2, "VEC3": 3}
JSON_CHUNK = 0x4E4F534A
BIN_CHUNK = 0x004E4942


def _triangle(key: str = "tri", offset: tuple[float, float, float] = (0.0, 0.0, 0.0)) -> SceneMesh:
    base = np.array([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]])
    return SceneMesh(
        key=key,
        positions=base + np.asarray(offset),
        indices=np.array([[0, 1, 2]]),
        material=np.array([0]),
    )


def _scene(*children: SceneNode, materials=None, extras=None) -> SceneExport:
    root = SceneNode(name="root", children=tuple(children))
    if materials is None:
        materials = (SceneMaterial("M"),)
    return SceneExport(root=root, materials=materials, asset_extras=extras or {"crs": "EPSG:5514"})


def _parse(data: bytes) -> tuple[dict, bytes]:
    """The JSON document and the binary chunk of a GLB, by the spec's layout, with the alignment checked."""
    magic, version, length = struct.unpack_from("<4sII", data, 0)
    assert magic == b"glTF" and version == 2
    assert length == len(data), "the header length is the file length"
    offset = 12
    document = None
    binary = b""
    while offset < length:
        size, kind = struct.unpack_from("<II", data, offset)
        assert size % 4 == 0, "every chunk is a multiple of four bytes"
        body = data[offset + 8 : offset + 8 + size]
        assert len(body) == size, "a chunk is cut short"
        if kind == JSON_CHUNK:
            document = json.loads(body.decode("utf-8"))
        elif kind == BIN_CHUNK:
            binary = body
        offset += 8 + size
    assert document is not None
    return document, binary


def _accessor_data(document: dict, binary: bytes, index: int) -> np.ndarray:
    accessor = document["accessors"][index]
    view = document["bufferViews"][accessor["bufferView"]]
    dtype = {5123: "<u2", 5125: "<u4", 5126: "<f4"}[accessor["componentType"]]
    width = TYPE_WIDTH[accessor["type"]]
    count = accessor["count"]
    start = view.get("byteOffset", 0)
    data = np.frombuffer(binary, dtype=dtype, count=count * width, offset=start)
    return data.reshape(count, width)


def _check_structure(data: bytes) -> dict:
    """The structural checks of the spec's criterion 1: alignment, accessor bounds equal to the data, every
    index in range, every buffer view inside the buffer."""
    document, binary = _parse(data)
    assert len(document["buffers"]) == (1 if binary else 0)
    for view in document.get("bufferViews", []):
        assert view["byteOffset"] + view["byteLength"] <= len(binary), "a buffer view leaves the buffer"
        assert view["byteOffset"] % 4 == 0
    for index, accessor in enumerate(document.get("accessors", [])):
        values = _accessor_data(document, binary, index)
        if accessor["type"] == "SCALAR" and accessor["componentType"] != 5126:
            continue
        if "min" in accessor:
            assert np.allclose(accessor["min"], values.min(axis=0), rtol=0, atol=0), index
            assert np.allclose(accessor["max"], values.max(axis=0), rtol=0, atol=0), index
    for mesh in document.get("meshes", []):
        for primitive in mesh["primitives"]:
            position = document["accessors"][primitive["attributes"]["POSITION"]]
            assert "min" in position and "max" in position, "positions carry min and max"
            count = position["count"]
            indices = _accessor_data(document, binary, primitive["indices"]).reshape(-1)
            assert indices.max() < count and indices.min() >= 0, "an index is out of range"
            assert len(indices) % 3 == 0
    return document


def test_the_written_glb_is_structurally_valid_and_reads_back_with_t192(tmp_path):
    scene = _scene(
        SceneNode(name="a", translation=(2.0, 0.0, -3.0), mesh=_triangle("a")),
        SceneNode(name="b", translation=(4.0, 1.0, 0.0), mesh=_triangle("b", (1.0, 1.0, 1.0))),
        materials=(SceneMaterial("M", (0.2, 0.4, 0.6, 1.0), 0.5, 0.25),),
    )
    target = tmp_path / "valid.glb"
    stats = gltf.write_glb(scene, target)
    data = target.read_bytes()
    assert stats.bytes == len(data)
    assert stats.nodes == 3 and stats.meshes == 2 and stats.triangles == 2 and stats.materials == 1
    document = _check_structure(data)
    assert document["asset"]["version"] == "2.0"
    assert document["asset"]["extras"] == {"crs": "EPSG:5514"}
    assert document["materials"][0]["pbrMetallicRoughness"]["roughnessFactor"] == 0.25
    mesh = read_bytes(data)
    assert mesh.triangle_count == 2
    expected_first = np.array([2.0, 0.0, -3.0])
    assert np.any(np.all(np.isclose(mesh.positions, expected_first, atol=1e-9), axis=1))


def test_a_base_frame_mesh_15_km_out_keeps_every_vertex_within_1024_m_and_rebuilds_to_1_mm(tmp_path):
    origin = np.array([15000.0, -250.0, 12.0])
    rows = np.array([[0.0, 0.0, 0.0], [512.0, 0.0, 0.0], [0.0, 3.0, 0.0], [512.0, 3.0, 4.0]])
    domain = origin + rows
    mesh = SceneMesh(
        key="far",
        positions=domain,
        indices=np.array([[0, 1, 2], [1, 3, 2]]),
        material=np.array([0, 0]),
        frame="base",
    )
    node = SceneNode(name="far", translation=tuple(origin), mesh=mesh)
    target = tmp_path / "far.glb"
    gltf.write_glb(_scene(node), target)
    document = _check_structure(target.read_bytes())
    position = document["accessors"][document["meshes"][0]["primitives"][0]["attributes"]["POSITION"]]
    assert max(abs(v) for v in position["max"] + position["min"]) <= gltf.MAX_LOCAL_M
    rebuilt = read_bytes(target.read_bytes())
    translation = np.asarray(document["nodes"][1]["translation"], dtype=np.float64)
    assert np.array_equal(translation, origin), "the node's translation is the float64 origin"
    for row in domain:
        assert np.min(np.linalg.norm(rebuilt.positions - row, axis=1)) <= 1e-3, (
            "a vertex is more than 1 mm off"
        )


def test_a_vertex_more_than_1024_m_from_its_origin_is_refused_with_its_key(tmp_path):
    far = SceneMesh(
        key="too-far",
        positions=np.array([[0.0, 0.0, 0.0], [2000.0, 0.0, 0.0], [0.0, 1.0, 0.0]]),
        indices=np.array([[0, 1, 2]]),
        material=np.array([0]),
        frame="local",
    )
    with pytest.raises(MessageError) as caught:
        gltf.write_glb(_scene(SceneNode(name="x", mesh=far)), tmp_path / "far.glb")
    assert caught.value.key == "gltf.vertex_range"
    assert not (tmp_path / "far.glb").exists()


def test_fifty_shared_masts_write_one_mesh_and_fifty_nodes_under_2_kib_each(tmp_path):
    mast = SceneMesh(
        key="item:mast",
        positions=np.array([[0.0, 0.0, 0.0], [0.4, 0.0, 0.0], [0.0, 8.0, 0.0], [0.4, 8.0, 0.0]]),
        indices=np.array([[0, 1, 2], [1, 3, 2]]),
        material=np.array([0, 0]),
    )

    def masts(count: int) -> SceneExport:
        nodes = tuple(
            SceneNode(
                name=f"mast {i}",
                translation=(60.0 * i, 0.0, 0.0),
                rotation=(0.0, 0.0, 0.0, 1.0),
                mesh=mast,
                extras={"id": f"m{i}", "kind": "object", "global_id": f"G{i:020d}"},
            )
            for i in range(count)
        )
        return _scene(SceneNode(name="objects", children=nodes))

    one = tmp_path / "one.glb"
    fifty = tmp_path / "fifty.glb"
    fifty_stats = gltf.write_glb(masts(50), fifty)
    gltf.write_glb(masts(49), one)
    document = _check_structure(fifty.read_bytes())
    assert len(document["meshes"]) == 1, "one mast mesh"
    assert sum(1 for node in document["nodes"] if "mesh" in node) == 50
    assert fifty_stats.meshes == 1
    growth = fifty.stat().st_size - one.stat().st_size
    assert growth < 2 * 1024, f"a mast adds {growth} bytes"


def test_two_exports_of_one_scene_are_byte_identical(tmp_path):
    def build() -> SceneExport:
        return _scene(
            SceneNode(
                name="g", children=(SceneNode(name="a", translation=(1.0, 2.0, 3.0), mesh=_triangle("a")),)
            ),
            SceneNode(name="c", camera=SceneCamera("c", 45.0, 0.1, 500.0), translation=(0.0, 1.0, 0.0)),
            SceneNode(name="sun", light=SceneLight("sun", (1.0, 0.95, 0.9), 100000.0)),
            extras={"revision": 7, "crs": "EPSG:5514", "base_point": {"easting": 1.0, "northing": 2.0}},
        )

    first = tmp_path / "first.glb"
    second = tmp_path / "second.glb"
    gltf.write_glb(build(), first)
    gltf.write_glb(build(), second)
    assert first.read_bytes() == second.read_bytes()


def test_the_triangles_face_outward_counter_clockwise_and_the_writer_keeps_them(tmp_path):
    corners = np.array(
        [[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0], [0, 0, 1], [1, 0, 1], [1, 1, 1], [0, 1, 1]], dtype=float
    )
    quads = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (2, 3, 7, 6), (1, 2, 6, 5), (0, 4, 7, 3)]
    triangles = []
    centre = corners.mean(axis=0)
    for a, b, c, d in quads:
        for tri in ((a, b, c), (a, c, d)):
            p = corners[list(tri)]
            if np.dot(np.cross(p[1] - p[0], p[2] - p[0]), p.mean(axis=0) - centre) < 0.0:
                tri = (tri[0], tri[2], tri[1])
            triangles.append(tri)
    mesh = SceneMesh(
        key="cube",
        positions=corners - 0.5,
        indices=np.array(triangles),
        material=np.zeros(12, dtype=np.int64),
    )
    data = tmp_path / "cube.glb"
    gltf.write_glb(_scene(SceneNode(name="cube", mesh=mesh)), data)
    document, binary = _parse(data.read_bytes())
    primitive = document["meshes"][0]["primitives"][0]
    positions = _accessor_data(document, binary, primitive["attributes"]["POSITION"]).astype(np.float64)
    written = _accessor_data(document, binary, primitive["indices"]).reshape(-1, 3).astype(np.int64)
    assert np.array_equal(written, np.array(triangles)), "the writer keeps the triangles' order"
    for tri in written:
        a, b, c = positions[tri]
        assert np.dot(np.cross(b - a, c - a), (a + b + c) / 3.0 - positions.mean(axis=0)) > 0.0


def test_a_cancelled_write_leaves_no_file_and_no_temporary(tmp_path):
    token = CancelToken()
    token.cancel()
    target = tmp_path / "cancelled.glb"
    with pytest.raises(Cancelled):
        gltf.write_glb(_scene(SceneNode(name="a", mesh=_triangle("a"))), target, cancel=token)
    assert not target.exists()
    assert list(tmp_path.iterdir()) == []


def test_a_stream_receives_the_same_bytes_as_a_file(tmp_path):
    import io

    scene = _scene(SceneNode(name="a", mesh=_triangle("a")))
    buffer = io.BytesIO()
    gltf.write_glb(scene, buffer)
    target = tmp_path / "file.glb"
    gltf.write_glb(scene, target)
    assert buffer.getvalue() == target.read_bytes()


def test_a_base_frame_mesh_on_a_rotated_node_is_refused_with_its_key():
    base = SceneMesh(
        key="shared",
        positions=np.zeros((3, 3)) + [[0, 0, 0], [1, 0, 0], [0, 1, 0]],
        indices=np.array([[0, 1, 2]]),
        material=np.array([0]),
        frame="base",
    )
    node = SceneNode(
        name="rotated",
        translation=(1.0, 0.0, 0.0),
        rotation=(0.0, 0.7071067811865476, 0.0, 0.7071067811865476),
        mesh=base,
    )
    with pytest.raises(MessageError) as caught:
        gltf.write_glb(_scene(node), Path("unused.glb"))
    assert caught.value.key == "gltf.base_transform"


def test_refusals_carry_their_keys():
    from coypu_io_mesh.message_keys import MESSAGES

    bad_frame = SceneMesh(
        key="m",
        positions=np.zeros((3, 3)),
        indices=np.array([[0, 1, 2]]),
        material=np.array([0]),
        frame="world",
    )
    with pytest.raises(MessageError) as caught:
        gltf.write_glb(_scene(SceneNode(name="x", mesh=bad_frame)), Path("unused.glb"))
    assert caught.value.key == "gltf.bad_frame" and caught.value.key in MESSAGES
    assert caught.value.message_args == {"key": "m", "frame": "world"}


def test_the_sun_and_a_camera_are_written_as_their_extensions():
    camera = SceneNode(name="cam", translation=(0.0, 1.0, 2.0), camera=SceneCamera("cam", 50.0, 0.5, 900.0))
    sun = SceneNode(
        name="sun", rotation=(0.0, 0.0, 0.0, 1.0), light=SceneLight("sun", (1.0, 1.0, 1.0), 80000.0)
    )
    data, stats = gltf.build_glb(_scene(camera, sun))
    document, _binary = _parse(data)
    assert stats.cameras == 1 and stats.lights == 1
    assert document["extensionsUsed"] == ["KHR_lights_punctual"]
    light = document["extensions"]["KHR_lights_punctual"]["lights"][0]
    assert light["type"] == "directional" and light["intensity"] == 80000.0
    perspective = document["cameras"][0]["perspective"]
    assert math.isclose(perspective["yfov"], math.radians(50.0))
    assert perspective["znear"] == 0.5 and perspective["zfar"] == 900.0
