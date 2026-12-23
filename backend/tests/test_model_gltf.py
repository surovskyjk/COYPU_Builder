"""T-192, criteria 1, 4 and 7: the glTF 2.0 and GLB reader.

Each fixture of `tools/make_model_fixtures.py` is read and its triangles compared, to 1e-6, with a reference
the test builds from the fixture's known construction with its own arithmetic. Triangles are compared with
their winding: each is turned, keeping its order, to start at its smallest corner. The hostile inputs are
built here, one per refusal, and each must be refused with its key.
"""

from __future__ import annotations

import base64
import importlib.util
import json
import math
import struct
from pathlib import Path

import numpy as np
import pytest

from coypu_io_model import errors, gltf, job, mesh_blob
from coypu_io_model.errors import ModelError

REPO_ROOT = Path(__file__).resolve().parents[2]
MODELS = Path(__file__).parent / "fixtures" / "models"
TOLERANCE = 1e-6

# The cube of the fixtures: corner i has x from bit 0, y from bit 1 and z from bit 2 of i (0 is -0.5, 1 is
# +0.5); each face is listed counter-clockwise seen from outside, and split along its first diagonal.
CORNERS = np.array([[(i & 1) - 0.5, ((i >> 1) & 1) - 0.5, ((i >> 2) & 1) - 0.5] for i in range(8)])
FACES = ((0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5))
OUTWARD = ((0, 0, -1), (0, 0, 1), (0, -1, 0), (0, 1, 0), (-1, 0, 0), (1, 0, 0))


def oriented(corners: np.ndarray) -> np.ndarray:
    """Triangles (m, 3, 3) in a canonical order that keeps each one's winding: each is rolled to start at its
    lexicographically smallest corner, and the triangles are sorted."""
    corners = np.asarray(corners, dtype=np.float64).reshape(-1, 3, 3)
    keys = np.round(corners, 6)
    out = []
    for triangle, key in zip(corners, keys, strict=True):
        first = min(range(3), key=lambda k: tuple(key[k]))
        out.append(np.roll(triangle, -first, axis=0))
    stacked = np.array(out)
    order = sorted(range(len(stacked)), key=lambda k: tuple(np.round(stacked[k], 6).reshape(-1)))
    return stacked[order]


def assert_same_triangles(found: np.ndarray, expected: np.ndarray) -> None:
    found, expected = oriented(found), oriented(expected)
    assert found.shape == expected.shape
    np.testing.assert_allclose(found, expected, atol=TOLERANCE, rtol=0.0)


def cube_reference(matrix: np.ndarray | None = None) -> np.ndarray:
    """The cube's 12 triangles, moved by a 4 x 4 matrix."""
    matrix = np.eye(4) if matrix is None else matrix
    moved = CORNERS @ matrix[:3, :3].T + matrix[:3, 3]
    return np.array([moved[list(tri)] for a, b, c, d in FACES for tri in ((a, b, c), (a, c, d))])


def translation(x: float, y: float, z: float) -> np.ndarray:
    m = np.eye(4)
    m[:3, 3] = (x, y, z)
    return m


def normals_of(corners: np.ndarray) -> np.ndarray:
    corners = np.asarray(corners, dtype=np.float64)
    cross = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
    return cross / np.linalg.norm(cross, axis=1, keepdims=True)


# --- in-test glTF documents ---------------------------------------------------------------------------------


def document(
    buffer: bytes,
    views: list,
    accessors: list,
    primitive: dict,
    *,
    nodes: list | None = None,
    uri: str | None = "data",
    **extra,
) -> dict:
    entry: dict = {"byteLength": len(buffer)}
    if uri == "data":
        entry["uri"] = "data:application/octet-stream;base64," + base64.b64encode(buffer).decode("ascii")
    elif uri is not None:
        entry["uri"] = uri
    return {
        "asset": {"version": "2.0"},
        "scenes": [{"nodes": [0]}],
        "nodes": nodes or [{"mesh": 0}],
        "meshes": [{"primitives": [primitive]}],
        "buffers": [entry],
        "bufferViews": views,
        "accessors": accessors,
        **extra,
    }


def triangle_document(**extra) -> tuple[dict, bytes]:
    """One triangle, positions only: the base of most hostile documents."""
    positions = struct.pack("<9f", 0, 0, 0, 1, 0, 0, 0, 1, 0)
    views = [{"buffer": 0, "byteOffset": 0, "byteLength": len(positions)}]
    accessors = [{"bufferView": 0, "componentType": 5126, "count": 3, "type": "VEC3"}]
    return document(positions, views, accessors, {"attributes": {"POSITION": 0}}, **extra), positions


def read(doc: dict, folder: Path | None = None):
    return gltf.read_bytes(json.dumps(doc).encode("utf-8"), folder)


def refused_key(doc_or_bytes, folder: Path | None = None) -> str:
    data = doc_or_bytes if isinstance(doc_or_bytes, bytes) else json.dumps(doc_or_bytes).encode("utf-8")
    with pytest.raises(ModelError) as caught:
        gltf.read_bytes(data, folder)
    return caught.value.key


def fixture_tool():
    spec = importlib.util.spec_from_file_location(
        "make_model_fixtures", REPO_ROOT / "tools" / "make_model_fixtures.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# --- the fixtures -------------------------------------------------------------------------------------------


def test_the_committed_fixtures_are_what_the_tool_writes():
    built = fixture_tool().build()
    assert sorted(built) == sorted(path.name for path in MODELS.iterdir())
    for name, data in built.items():
        assert (MODELS / name).read_bytes() == data, name


def test_the_box_with_a_data_uri_buffer_matches_its_construction():
    mesh = gltf.read_gltf(MODELS / "box.gltf")
    assert_same_triangles(mesh.corners(), cube_reference())
    assert [m.name for m in mesh.materials] == ["paint"]
    # the file's linear (0.8, 0.2, 0.1) as sRGB, which the app shows a colour in (T-305)
    np.testing.assert_allclose(mesh.materials[0].rgba, (0.90633, 0.48453, 0.34919, 1.0), atol=1e-5)
    assert set(mesh.material_index.tolist()) == {0}


def test_the_glb_and_the_gltf_of_the_box_give_the_same_blob():
    from_gltf = job.import_blob(str(MODELS / "box.gltf"))
    from_glb = job.import_blob(str(MODELS / "box.glb"))
    assert mesh_blob.decode(from_glb).sha256 == mesh_blob.decode(from_gltf).sha256
    assert from_glb == from_gltf
    assert gltf.read_gltf(MODELS / "box.glb").triangle_count == 12


def test_the_hierarchy_composes_each_node_as_parent_times_translation_rotation_scale():
    """A swapped order (S·R·T, or the node before its parent) moves the child's and grandchild's cubes."""
    mesh = gltf.read_gltf(MODELS / "hierarchy.gltf")
    turn = np.eye(4)
    turn[:3, :3] = [[0.0, -1.0, 0.0], [1.0, 0.0, 0.0], [0.0, 0.0, 1.0]]  # 90 degrees about z
    stretch = np.diag([2.0, 1.0, 1.0, 1.0])
    base = translation(10.0, 0.0, 0.0)
    arm = base @ translation(0.0, 2.0, 0.0) @ turn @ stretch
    tip = arm @ translation(1.0, 0.0, 0.0)
    expected = np.concatenate([cube_reference(base), cube_reference(arm), cube_reference(tip)])
    assert_same_triangles(mesh.corners(), expected)
    # the arm's cube is 2 m along y after the turn: its x extent is 1 m, its y extent 2 m
    arm_corners = mesh.corners()[12:24].reshape(-1, 3)
    np.testing.assert_allclose(np.ptp(arm_corners, axis=0), [1.0, 2.0, 1.0], atol=TOLERANCE)


def test_the_sparse_accessor_lifts_its_vertex():
    mesh = gltf.read_gltf(MODELS / "sparse.gltf")
    square = np.array([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [1.0, 1.0, 1.0], [0.0, 1.0, 0.0]])
    assert_same_triangles(mesh.corners(), square[[[0, 1, 2], [0, 2, 3]]])


def test_the_strip_follows_the_specification_and_faces_up():
    mesh = gltf.read_gltf(MODELS / "strip.gltf")
    v = np.array([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [1.0, 1.0, 0.0], [0.0, 2.0, 0.0]])
    expected = []
    for i in range(len(v) - 2):
        expected.append(v[[i, i + 1, i + 2]] if i % 2 == 0 else v[[i + 1, i, i + 2]])
    assert_same_triangles(mesh.corners(), np.array(expected))
    np.testing.assert_allclose(normals_of(mesh.corners())[:, 2], 1.0, atol=TOLERANCE)


def test_the_fan_turns_about_its_first_vertex_and_faces_up():
    """The fan's triangle i is (v[i+1], v[i+2], v[0]): reversed, every normal points down."""
    mesh = gltf.read_gltf(MODELS / "fan.gltf")
    rim = [(math.cos(math.radians(a)), math.sin(math.radians(a)), 0.0) for a in (0, 60, 120, 180, 240)]
    v = np.array([(0.0, 0.0, 0.0), *rim])
    expected = np.array([v[[0, i + 1, i + 2]] for i in range(len(v) - 2)])
    assert_same_triangles(mesh.corners(), expected)
    np.testing.assert_allclose(normals_of(mesh.corners())[:, 2], 1.0, atol=TOLERANCE)
    blob = mesh_blob.decode(job.import_blob(str(MODELS / "fan.gltf")))
    assert bool(np.all(blob.normals[:, 1] < -0.99))  # +z in glTF is up; after the y-up map, up is +z: -y here


INTEGER_COMPONENTS = [
    (5120, "b", (-128, 127, 0), (-1.0, 1.0, 0.0)),
    (5121, "B", (0, 255, 128), (0.0, 1.0, 128 / 255)),
    (5122, "h", (-32768, 32767, 100), (-1.0, 1.0, 100 / 32767)),
    (5123, "H", (0, 65535, 300), (0.0, 1.0, 300 / 65535)),
]
"""The component types glTF lets an accessor normalise, with their raw values and those values normalised."""
COMPONENT_CASES = [
    *[(*case, False) for case in INTEGER_COMPONENTS],
    *[(*case, True) for case in INTEGER_COMPONENTS],
    (5125, "I", (0, 4_000_000_000, 7), None, False),
    (5126, "f", (0.25, -1.5, 3.0), None, False),
]


@pytest.mark.parametrize(("component", "fmt", "raw", "normalised", "normalized"), COMPONENT_CASES)
def test_every_component_type_reads_normalised_or_not(component, fmt, raw, normalised, normalized):
    """Three VEC3 values whose x is `raw`, with each element padded to a 4-byte stride."""
    size = struct.calcsize("<" + fmt)
    stride = 4 * math.ceil(3 * size / 4)
    rows = [(raw[0], 0, 0), (raw[1], 0, 0), (raw[2], 0, 0)]
    if fmt == "f":
        rows = [(raw[0], 0.0, 0.0), (raw[1], 1.0, 0.0), (raw[2], 0.0, 1.0)]
    buffer = b"".join(struct.pack("<3" + fmt, *row).ljust(stride, b"\0") for row in rows)
    views = [{"buffer": 0, "byteOffset": 0, "byteLength": len(buffer), "byteStride": stride}]
    accessor = {"bufferView": 0, "componentType": component, "count": 3, "type": "VEC3"}
    if normalized:
        accessor["normalized"] = True
    reader = gltf._Reader(
        document(buffer, views, [accessor], {"attributes": {"POSITION": 0}}), None, None, None
    )
    values = reader.accessor(0)
    expected = normalised if normalized else tuple(float(v) for v in raw)
    np.testing.assert_allclose(values[:, 0], expected, atol=TOLERANCE, rtol=1e-12)


def test_an_external_buffer_inside_the_models_folder_is_read(tmp_path):
    doc, positions = triangle_document(uri="parts/tri.bin")
    (tmp_path / "parts").mkdir()
    (tmp_path / "parts" / "tri.bin").write_bytes(positions)
    mesh = read(doc, tmp_path)
    assert_same_triangles(mesh.corners(), np.array([[[0, 0, 0], [1, 0, 0], [0, 1, 0]]]))


@pytest.mark.parametrize(
    "uri",
    ["../outside.bin", "parts/../../outside.bin", "/outside.bin", "file:outside.bin", "%2E%2E/outside.bin"],
)
def test_an_external_buffer_outside_the_models_folder_is_refused(tmp_path, uri):
    folder = tmp_path / "model"
    folder.mkdir()
    doc, positions = triangle_document(uri=uri)
    (tmp_path / "outside.bin").write_bytes(positions)
    assert refused_key(doc, folder) == errors.PATH_OUTSIDE


def test_a_mirroring_node_turns_its_triangles_so_their_normal_is_the_mirror_image():
    """The triangle faces +z. Mirrored in z it must face -z (its positions alone would keep +z); mirrored in x
    it must still face +z (its positions alone would give -z)."""
    doc, _ = triangle_document(nodes=[{"mesh": 0, "scale": [1.0, 1.0, -1.0]}])
    np.testing.assert_allclose(normals_of(read(doc).corners())[0], [0, 0, -1], atol=TOLERANCE)
    doc, _ = triangle_document(nodes=[{"mesh": 0, "scale": [-1.0, 1.0, 1.0]}])
    np.testing.assert_allclose(normals_of(read(doc).corners())[0], [0, 0, 1], atol=TOLERANCE)


def test_the_material_name_colour_and_texture_name_are_read():
    doc, _ = triangle_document(
        materials=[
            {
                "name": "painted",
                "pbrMetallicRoughness": {
                    "baseColorFactor": [0.5, 0.25, 1.0, 0.75],
                    "baseColorTexture": {"index": 0},
                },
            }
        ],
        textures=[{"source": 0}],
        images=[{"uri": "rust.png"}],
    )
    doc["meshes"][0]["primitives"][0]["material"] = 0
    mesh = read(doc)
    assert (mesh.materials[0].name, mesh.materials[0].texture) == ("painted", "rust.png")
    # linear 0.5 and 0.25 are sRGB 188 and 137 of 255; the opacity is no colour and stays
    np.testing.assert_allclose(mesh.materials[0].rgba, (0.73536, 0.53710, 1.0, 0.75), atol=1e-5)


def test_the_colour_of_a_gltf_model_comes_back_as_the_export_wrote_it():
    """T-305: the export writes a shown colour as linear, and the import reads the same shown colour back."""
    from coypu_io_mesh.gltf_scene import linear_rgba

    shown = (0.02, 0.4, 0.93, 0.5)
    red, green, blue, opacity = linear_rgba(shown)
    np.testing.assert_allclose((gltf.srgb(red), gltf.srgb(green), gltf.srgb(blue), opacity), shown, atol=1e-6)


# --- criterion 4: hostile input -----------------------------------------------------------------------------


def test_a_truncated_glb_is_refused():
    data = (MODELS / "box.glb").read_bytes()
    for cut in (8, 20, len(data) // 2, len(data) - 1):
        assert refused_key(data[:cut]) == errors.TRUNCATED, cut


@pytest.mark.parametrize(
    "text", [b"{", b"[1, 2]", b'{"asset": {"version": "2.0"}, "nodes": NaN}', b"\xff\xfe"]
)
def test_malformed_json_is_refused(text):
    assert refused_key(text) == errors.MALFORMED


def test_an_accessor_past_its_buffer_view_is_refused():
    doc, _ = triangle_document()
    doc["accessors"][0]["count"] = 4
    assert refused_key(doc) == errors.ACCESSOR_RANGE
    doc, _ = triangle_document()
    doc["bufferViews"][0]["byteLength"] = 400
    assert refused_key(doc) == errors.ACCESSOR_RANGE


def test_a_sparse_index_past_the_accessor_is_refused():
    doc, positions = triangle_document()
    extra = struct.pack("<I", 7) + struct.pack("<3f", 1, 1, 1)
    buffer = positions + extra
    doc = document(
        buffer,
        [
            {"buffer": 0, "byteOffset": 0, "byteLength": len(positions)},
            {"buffer": 0, "byteOffset": len(positions), "byteLength": 4},
            {"buffer": 0, "byteOffset": len(positions) + 4, "byteLength": 12},
        ],
        [
            {
                "bufferView": 0,
                "componentType": 5126,
                "count": 3,
                "type": "VEC3",
                "sparse": {
                    "count": 1,
                    "indices": {"bufferView": 1, "componentType": 5125},
                    "values": {"bufferView": 2},
                },
            }
        ],
        {"attributes": {"POSITION": 0}},
    )
    assert refused_key(doc) == errors.ACCESSOR_RANGE


def test_an_index_past_the_vertex_count_is_refused():
    positions = struct.pack("<9f", 0, 0, 0, 1, 0, 0, 0, 1, 0)
    indices = struct.pack("<3H", 0, 1, 3) + b"\0\0"
    buffer = positions + indices
    views = [
        {"buffer": 0, "byteOffset": 0, "byteLength": len(positions)},
        {"buffer": 0, "byteOffset": len(positions), "byteLength": 6},
    ]
    accessors = [
        {"bufferView": 0, "componentType": 5126, "count": 3, "type": "VEC3"},
        {"bufferView": 1, "componentType": 5123, "count": 3, "type": "SCALAR"},
    ]
    doc = document(buffer, views, accessors, {"attributes": {"POSITION": 0}, "indices": 1})
    assert refused_key(doc) == errors.INDEX_RANGE


def test_the_triangle_cap_is_refused(monkeypatch):
    monkeypatch.setattr(gltf, "MAX_TRIANGLES", 11)
    with pytest.raises(ModelError) as caught:
        gltf.read_gltf(MODELS / "box.gltf")
    assert caught.value.key == errors.TOO_MANY_TRIANGLES
    monkeypatch.setattr(gltf, "MAX_TRIANGLES", 12)
    assert gltf.read_gltf(MODELS / "box.gltf").triangle_count == 12


def test_the_buffer_cap_is_refused(monkeypatch):
    monkeypatch.setattr(gltf, "MAX_BUFFER_BYTES", 167)  # the box's buffer is 168 bytes
    with pytest.raises(ModelError) as caught:
        gltf.read_gltf(MODELS / "box.gltf")
    assert caught.value.key == errors.BUFFERS_TOO_LARGE
    monkeypatch.setattr(gltf, "MAX_BUFFER_BYTES", 168)
    assert gltf.read_gltf(MODELS / "box.gltf").triangle_count == 12


def test_a_hierarchy_deeper_than_64_levels_is_refused():
    def chain(levels: int) -> dict:
        nodes = [{"children": [i + 1]} for i in range(levels - 1)] + [{"mesh": 0}]
        doc, _ = triangle_document(nodes=nodes)
        return doc

    assert read(chain(gltf.MAX_DEPTH)).triangle_count == 1
    assert refused_key(chain(gltf.MAX_DEPTH + 1)) == errors.HIERARCHY_TOO_DEEP


def test_a_cycle_in_the_hierarchy_is_refused():
    doc, _ = triangle_document(nodes=[{"mesh": 0, "children": [1]}, {"children": [0]}])
    assert refused_key(doc) == errors.MALFORMED


@pytest.mark.parametrize("extension", ["KHR_draco_mesh_compression", "EXT_meshopt_compression"])
def test_compression_extensions_are_refused_with_their_name(extension):
    doc, _ = triangle_document(extensionsRequired=[extension], extensionsUsed=[extension])
    with pytest.raises(ModelError) as caught:
        read(doc)
    assert (caught.value.key, caught.value.args_map) == (
        errors.EXTENSION_UNSUPPORTED,
        {"extension": extension},
    )


def test_a_buffer_shorter_than_its_byte_length_is_refused():
    doc, _ = triangle_document()
    doc["buffers"][0]["byteLength"] = 64
    assert refused_key(doc) == errors.TRUNCATED


def test_a_refusal_crosses_the_worker_pipe_with_its_key():
    error = ModelError(errors.PATH_OUTSIDE, "the buffer is outside", uri="../x.bin")
    back = errors.refusal_of(errors.refusal_text(error))
    assert back is not None
    assert (back.key, back.message, back.args_map) == (error.key, error.message, error.args_map)
    prefix = errors.refusal_text(error).split("{", 1)[0]
    for forged in (
        "plain text",
        errors.refusal_text(ModelError("model.unknown_key", "x")),
        prefix + json.dumps({"key": errors.PATH_OUTSIDE, "message": "x", "args": {"uri": {"nested": 1}}}),
        prefix + json.dumps({"key": errors.PATH_OUTSIDE, "message": 3, "args": {}}),
        prefix + "{not json",
    ):
        assert errors.refusal_of(forged) is None
