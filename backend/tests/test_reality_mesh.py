"""Photogrammetric meshes (T-319): every triangle of a file kept once and where the file says it is, the
coarse levels, the tiles' pictures, hostile files, and the `realitymesh.*` methods."""

from __future__ import annotations

import io
import json
import math
import shutil
import struct
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from coypu_io_gis import jobs
from coypu_io_gis.realitymesh import (
    atlas,
    build,
    glb_mesh,
    obj_mesh,
    raw,
    register_reality_mesh_readers,
    store,
    tiles,
)
from coypu_io_gis.sources.registry import reader_for
from coypu_io_gis.sources.runner import inspect_source, run_import
from coypu_kernel.cancel import Cancelled, CancelToken
from coypu_kernel.crs import ProjectCRS
from coypu_kernel.messages import MessageError
from coypu_model.sources import BBoxClip, ImportSettings, SourceKind
from coypu_protocol.spec import ErrorCode
from fixtures.synthetic.placement import bend_session, call, ok, refused
from fixtures.synthetic.survey_mesh import (
    WRITERS,
    colour_at,
    glb_bytes,
    glb_parts,
    survey,
    write_glb,
    write_obj,
)
from timing_budget import timing_scale

KROVAK = ProjectCRS(5514)
ORIGIN = (-740_000.0, -1_040_000.0, 200.0)
SMALL = survey(20, 40.0, 64)  # 800 triangles

register_reality_mesh_readers()


@pytest.fixture(autouse=True)
def empty_cache():
    """Each test starts with no display tiles, so that it sees its own build."""
    store.CACHE.forget()
    shutil.rmtree(store.CACHE.root(), ignore_errors=True)
    yield
    store.CACHE.forget()


@pytest.fixture(scope="module")
def whole():
    """The mesh of the acceptance: 200 978 triangles and two pictures."""
    return survey()


def settings(**fields) -> ImportSettings:
    return ImportSettings(horizontal_crs="EPSG:5514", **fields)


def imported(path: Path, **fields):
    outcome = run_import(path, SourceKind.REALITY_MESH, settings(**fields), KROVAK, {})
    meshes = list(outcome.payloads.values())
    return outcome, meshes[0] if meshes else None


def held_tiles(path: Path, **fields) -> store.TileStore:
    _outcome, mesh = imported(path, **{"insertion_point": ORIGIN, **fields})
    held = store.CACHE.opened(mesh.key)
    assert held is not None
    return held


def corners(held: store.TileStore, index: int) -> np.ndarray:
    tile = held.read(index)
    return tile.positions[tile.triangles].astype(np.float64) + tile.origin


def picture_at(held: store.TileStore, index: int, uvs: np.ndarray) -> np.ndarray:
    pixels = np.asarray(Image.open(io.BytesIO(held.picture(index))).convert("RGB")).astype(np.float64)
    height, width = pixels.shape[:2]
    assert (width, height) == (int(held.table["width"][index]), int(held.table["height"][index]))
    columns = np.clip((uvs[:, 0] * width).astype(int), 0, width - 1)
    rows = np.clip((uvs[:, 1] * height).astype(int), 0, height - 1)
    return pixels[rows, columns]


# --- the tiles ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize("form", ["obj", "glb"])
def test_the_finest_tiles_hold_each_triangle_of_the_file_once(tmp_path, whole, form):
    held = held_tiles(WRITERS[form](tmp_path / f"block.{form}", whole))
    finest = np.flatnonzero(held.table["step"] == 0.0)
    found = np.concatenate([corners(held, index).mean(axis=1) for index in finest])
    wanted = np.concatenate([whole.vertices[part].mean(axis=1) for part, _picture in whole.parts]) + ORIGIN
    assert len(found) == len(wanted) == int(held.mesh.triangles) == whole.triangles
    # the middles are a third of a grid's side apart, so rounding to centimetres tells every two apart
    keys = [np.unique(np.rint(rows[:, :2] * 100).astype(np.int64), axis=0) for rows in (found, wanted)]
    assert np.array_equal(*keys) and len(keys[0]) == len(wanted)
    assert int(held.table["triangles"].max()) <= tiles.TILE_TRIANGLES
    assert held.mesh.picture_sizes.tolist() == [[512, 512], [512, 512]]


def test_a_coarse_tile_stands_for_those_below_it_within_its_step(tmp_path, whole):
    held = held_tiles(write_glb(tmp_path / "block.glb", whole))
    table = held.table
    low, high = held.bounds()
    assert int(table["parent"][0]) == -1 and (table["parent"][1:] >= 0).all() and held.tiles > 4
    from scipy.spatial import cKDTree

    points = cKDTree(whole.vertices + ORIGIN)
    for index in range(held.tiles):
        step = float(table["step"][index])
        parent = int(table["parent"][index])
        tile = held.read(index)
        placed = tile.positions.astype(np.float64) + tile.origin
        if parent >= 0:
            assert table["step"][parent] > step
            assert (low[parent] <= low[index] + 1e-3).all() and (high[parent] >= high[index] - 1e-3).all()
        assert points.query(placed)[0].max() < 1e-3  # every vertex is one of the mesh
        assert np.allclose(np.linalg.norm(tile.normals, axis=1), 1.0, atol=1e-5)
        if step > 0.0:
            assert max(int(table["width"][index]), int(table["height"][index])) <= tiles.COARSE_PX
            children = np.flatnonzero(table["parent"] == index)
            assert table["triangles"][index] < table["triangles"][children].sum()
            below = np.concatenate([corners(held, child).reshape(-1, 3) for child in children])
            assert cKDTree(placed).query(below)[0].max() <= step + 1e-3


@pytest.mark.parametrize("form", ["obj", "glb"])
def test_each_vertex_keeps_the_colour_of_its_picture_in_every_level(tmp_path, whole, form):
    held = held_tiles(WRITERS[form](tmp_path / f"block.{form}", whole))
    half, length = 100.0 * (317 // 2) / 317, 100.0
    for index in range(held.tiles):
        tile = held.read(index)
        middles = corners(held, index).mean(axis=1) - ORIGIN
        inside = tile.uvs[tile.triangles].mean(axis=1)
        east = (middles[:, 0] > half).astype(int)
        across = np.where(east, (middles[:, 0] - half) / (length - half), middles[:, 0] / half)
        u, v = 0.02 + 0.96 * across, 0.02 + 0.96 * (1.0 - middles[:, 1] / length)
        wanted = np.where(east[:, None] == 1, colour_at(u, v, 1), colour_at(u, v, 0))
        away = np.abs(picture_at(held, index, inside) - wanted).max(axis=1)
        # a coarse triangle over the seam or over a moved vertex shows its neighbour's colour
        allowed = 8.0 + 260.0 * float(held.table["step"][index]) / half
        assert np.quantile(away, 0.97) < allowed, (index, float(np.quantile(away, 0.97)), allowed)


def test_a_picture_that_repeats_and_a_material_without_one(tmp_path):
    pixels = np.zeros((32, 32, 3), np.uint8)
    pixels[:, :16] = (250, 10, 10)
    Image.fromarray(pixels).save(tmp_path / "bricks.png")
    (tmp_path / "wall.mtl").write_bytes(b"newmtl bricks\nmap_Kd bricks.png\nnewmtl plain\nKd 0.0 0.0 1.0\n")
    (tmp_path / "wall.obj").write_bytes(
        b"mtllib wall.mtl\nv 0 0 0\nv 4 0 0\nv 4 0 4\nv 0 0 4\nv 9 0 0\n"
        b"vt 0 0\nvt 4 0\nvt 4 4\nvt 0 4\nusemtl bricks\nf 1/1 2/2 3/3 4/4\nusemtl plain\nf 2 5 3\n"
    )
    held = held_tiles(tmp_path / "wall.obj")
    tile = held.read(0)
    assert held.tiles == 1 and len(tile.triangles) == 3
    weights = np.random.default_rng(1).dirichlet((1, 1, 1), 200)
    for triangle in tile.triangles:
        places = weights @ (tile.positions[triangle] + tile.origin - ORIGIN)
        seen = picture_at(held, 0, (weights @ tile.uvs[triangle]))
        clear = np.abs(places[:, 0] % 0.5 - 0.25) < 0.2
        if places[:, 0].max() > 4.01:
            assert np.abs(seen - (0, 0, 255)).max() < 12
        else:
            wanted = np.where((places[:, :1] % 1.0) < 0.5, (250, 10, 10), (0, 0, 0))
            assert np.abs(seen - wanted)[clear].max() < 40


def test_a_second_import_uses_the_cache_and_a_damaged_cache_is_made_again(tmp_path, monkeypatch):
    path = write_obj(tmp_path / "block.obj", SMALL)
    outcome, mesh = imported(path, insertion_point=ORIGIN)
    built = []
    real = build.build_job
    monkeypatch.setattr(build, "build_job", lambda *args, **kwargs: built.append(1) or real(*args, **kwargs))
    again, same = imported(path, insertion_point=ORIGIN)
    assert built == [] and same.key == mesh.key
    assert again.dataset.objects[0].content_hash == outcome.dataset.objects[0].content_hash
    for name, change in (
        ("tiles.bin", lambda data: data[:-1]),
        ("mesh.bin", lambda data: data + b"0000"),
        ("pictures.bin", lambda data: data[:-9]),
        ("index.json", lambda data: data.replace(b'"tiles": 1', b'"tiles": 2')),
    ):
        store.CACHE.forget()
        file = store.CACHE.folder_of(mesh.key) / name
        file.write_bytes(change(file.read_bytes()))
        built.clear()
        assert imported(path, insertion_point=ORIGIN)[1].key == mesh.key and built == [1]


def test_a_changed_picture_makes_another_content_and_other_tiles(tmp_path):
    path = write_obj(tmp_path / "block.obj", SMALL)
    first, mesh = imported(path, insertion_point=ORIGIN)
    (tmp_path / "west.jpg").write_bytes(SMALL.pictures["east.jpg"])
    second, other = imported(path, insertion_point=ORIGIN)
    assert other.key != mesh.key
    assert first.dataset.objects[0].content_hash != second.dataset.objects[0].content_hash


def test_a_clip_keeps_the_triangles_whose_middle_is_in_it(tmp_path):
    path = write_glb(tmp_path / "block.glb", SMALL)
    box = BBoxClip(ORIGIN[0] + 10.0, ORIGIN[1] + 10.0, ORIGIN[0] + 20.0, ORIGIN[1] + 30.0)
    _outcome, mesh = imported(path, insertion_point=ORIGIN, clip=box)
    assert int(mesh.triangles) == 2 * 5 * 10
    outside = BBoxClip(ORIGIN[0] + 1000.0, ORIGIN[1], ORIGIN[0] + 2000.0, ORIGIN[1] + 100.0)
    outcome, nothing = imported(path, insertion_point=ORIGIN, clip=outside)
    assert nothing is None and "realitymesh.outside_clip" in str(outcome)


def test_a_large_file_is_read_in_a_child_and_a_cancel_ends_it(tmp_path, monkeypatch):
    path = write_glb(tmp_path / "block.glb", SMALL)
    here = imported(path, insertion_point=ORIGIN)[1]
    kept = {f.name: f.read_bytes() for f in store.CACHE.folder_of(here.key).iterdir()}
    store.CACHE.forget()
    shutil.rmtree(store.CACHE.root())
    monkeypatch.setattr(jobs, "PROCESS_PARSE_BYTES", 0)
    assert imported(path, insertion_point=ORIGIN)[1].key == here.key
    assert {f.name: f.read_bytes() for f in store.CACHE.folder_of(here.key).iterdir()} == kept
    store.CACHE.forget()
    shutil.rmtree(store.CACHE.root())
    token = CancelToken()
    token.cancel()
    place = settings(insertion_point=ORIGIN)
    with pytest.raises(Cancelled):
        build.build_job(str(path), path.name, "glb", str(tmp_path), "0" * 64, place, None, None, token=token)


# --- the place ---------------------------------------------------------------------------------------------

METADATA = '<ModelMetadata version="1"><SRS>{srs}</SRS><SRSOrigin>{e},{n},{h}</SRSOrigin></ModelMetadata>'


def _placed_file(folder: Path, form: str, way: str, mesh, origin) -> tuple[Path, dict]:
    """The mesh as a file that is placed in `way` with its own corner at `origin`, and the settings for it."""
    path = folder / f"block.{form}"
    if way == "own":
        WRITERS[form](path, mesh, offset=origin)
        return path, {}
    WRITERS[form](path, mesh)
    if way == "insertion":
        return path, {"insertion_point": list(origin)}
    if way == "metadata":
        text = METADATA.format(srs="EPSG:5514", e=origin[0], n=origin[1], h=origin[2])
        path.with_name("metadata.xml").write_bytes(text.encode())
    else:
        path.with_suffix(".txt").write_bytes("{} {} {}\n".format(*origin).encode())
    return path, {}


async def mesh_session(tmp_path: Path, mesh=SMALL, form="obj", way="insertion", shift=(0.0, 0.0)):
    """A project whose base point is at ORIGIN, with a design, and a mesh whose corner is `shift` away."""
    session, design = await bend_session(ORIGIN[:2])
    origin = (ORIGIN[0] + shift[0], ORIGIN[1] + shift[1], ORIGIN[2])
    path, extra = _placed_file(tmp_path, form, way, mesh, origin)
    params = {"path": str(path), "kind": "reality_mesh", "settings": {"horizontal_crs": "EPSG:5514", **extra}}
    reply = await ok(session, "import.run", params)
    listed = (await ok(session, "realitymesh.list"))["meshes"]
    assert [item["source_id"] for item in listed] == [reply["source_id"]]
    return session, design, path, listed[0]


@pytest.mark.parametrize("form", ["obj", "glb"])
@pytest.mark.parametrize("way", ["text", "metadata", "own", "insertion"])
async def test_a_named_vertex_is_within_a_millimetre_on_the_wire_20_km_from_the_base_point(
    tmp_path, whole, form, way
):
    session, _design, path, listed = await mesh_session(tmp_path, whole, form, way, (16_000.0, 12_000.0))
    seen = await ok(session, "import.inspect", {"path": str(path), "kind": "reality_mesh"})
    assert seen["place"]["how"] == {"text": "offset", "metadata": "offset"}.get(way, way)
    assert listed["triangles"] == whole.triangles == seen["counts"]["triangles"]
    named = 5 * 318 + 100  # the sixth row, 31.5 m to the east
    wanted = whole.vertices[named] + (16_000.0, 12_000.0, 0.0)
    reply, tree = await call(session, "realitymesh.tiles", {"mesh_id": listed["id"]})
    assert reply["key"] == listed["key"] and tree["origins"].dtype == np.float64
    nearest = math.inf
    for index in range(reply["tiles"]):
        params = {"mesh_id": listed["id"], "tile": index, "key": reply["key"]}
        tile, blobs = await call(session, "realitymesh.tile", params)
        assert list(tile["origin"]) == tree["origins"][index].tolist() and blobs["xyz"].dtype == np.float32
        assert (blobs["xyz"].min(axis=0) >= tree["boxes"][index, :3] - 2e-3).all()
        assert (blobs["xyz"].max(axis=0) <= tree["boxes"][index, 3:] + 2e-3).all()
        assert len(blobs["indices"]) == 3 * tree["triangles"][index]
        if tree["steps"][index] == 0.0:
            local = blobs["xyz"].astype(np.float64) + tile["origin"]
            world = np.column_stack([local[:, 0], -local[:, 2], local[:, 1]])
            nearest = min(nearest, float(np.linalg.norm(world - wanted, axis=1).min()))
    assert nearest < 1e-3


async def test_the_triangles_face_up_and_outward_as_godot_draws_them(tmp_path):
    session, _design, _path, listed = await mesh_session(tmp_path, form="glb")
    _tile, blobs = await call(session, "realitymesh.tile", {"mesh_id": listed["id"], "tile": 0})
    a, b, c = (blobs["xyz"][blobs["indices"].reshape(-1, 3)[:, corner]] for corner in range(3))
    # clockwise seen from outside: the cross product points into the ground
    assert (np.cross(b - a, c - a)[:, 1] < 0).all() and (blobs["normals"][:, 1] > 0).all()


def test_the_insertion_turns_the_mesh_and_the_up_axis_is_a_choice(tmp_path):
    path = write_obj(tmp_path / "block.obj", SMALL)
    plain = held_tiles(path).mesh
    turned = held_tiles(path, insertion_rotation_deg=90.0).mesh
    assert plain.bounds[0] == pytest.approx(ORIGIN[0]) and plain.bounds[3] == pytest.approx(ORIGIN[0] + 40.0)
    assert turned.bounds[0] == pytest.approx(ORIGIN[0] - 40.0) and turned.bounds[3] == pytest.approx(
        ORIGIN[0]
    )
    x, y, z = SMALL.vertices.T
    lying = tmp_path / "lying"
    other = write_obj(
        lying / "block.obj", type(SMALL)(np.column_stack([x, z, -y]), SMALL.uvs, SMALL.parts, SMALL.pictures)
    )
    assert held_tiles(other, up_axis="Y").mesh.bounds == pytest.approx(plain.bounds, abs=2e-4)
    with pytest.raises(MessageError) as wrong:
        settings(up_axis="X")
    assert wrong.value.key == "import.up_axis"


def test_a_mesh_without_a_place_is_refused_and_says_so(tmp_path):
    path = write_obj(tmp_path / "block.obj", SMALL)
    seen = inspect_source(path, kind=SourceKind.REALITY_MESH)[1]
    assert (seen.place.how, seen.place.point) == ("insertion", None)
    assert_refused(lambda: imported(path), "realitymesh.insertion_required")


def test_an_offset_comes_before_the_settings_and_another_text_is_left_alone(tmp_path):
    path = write_obj(tmp_path / "block.obj", SMALL)
    (tmp_path / "block.txt").write_bytes(b"flown at noon\n")
    assert inspect_source(path, kind=SourceKind.REALITY_MESH)[1].place.how == "insertion"
    (tmp_path / "block.xyz").write_bytes(b"-740000.5, -1040000.25, 210\n")
    place = inspect_source(path, kind=SourceKind.REALITY_MESH)[1].place
    assert (place.how, place.point, place.file) == ("offset", (-740000.5, -1040000.25, 210.0), "block.xyz")
    assert imported(path, insertion_point=(0.0, 0.0, 0.0))[1].bounds[0] == pytest.approx(-740000.5)
    assert [c.name for c in reader_for(path, kind=SourceKind.REALITY_MESH).companions(path)] == [
        "block.mtl", "west.jpg", "east.jpg", "block.xyz",
    ]  # fmt: skip


# --- files that are not what they say ----------------------------------------------------------------------


def assert_refused(run, key: str) -> MessageError:
    with pytest.raises(MessageError) as refusal:
        run()
    assert refusal.value.key == key, refusal.value
    root = store.CACHE.root()
    assert not root.exists() or list(root.iterdir()) == [], "a refusal leaves no folder"
    return refusal.value


def _obj(folder: Path, body: str, library: str | None = None) -> Path:
    head = "" if library is None else "mtllib m.mtl\n"
    if library is not None:
        (folder / "m.mtl").write_bytes(library.encode())
    (folder / "x.obj").write_bytes((head + body).encode())
    return folder / "x.obj"


TRIANGLE = "v 0 0 0\nv 1 0 0\nv 0 1 0\n"
HOSTILE_OBJ = {
    "nan": ("v nan 0 0\nf 1 1 1\n", None, "realitymesh.bad_numbers"),
    "too large": ("v 1e999 0 0\nf 1 1 1\n", None, "realitymesh.bad_numbers"),
    "word": ("v 0 zero 0\nf 1 1 1\n", None, "realitymesh.bad_numbers"),
    "short": ("v 0 0\nf 1 1 1\n", None, "realitymesh.bad_numbers"),
    "no such vertex": (TRIANGLE + "f 1 2 4\n", None, "realitymesh.bad_index"),
    "far before": (TRIANGLE + "f -1 -2 -4\n", None, "realitymesh.bad_face"),
    "zero": (TRIANGLE + "f 0 1 2\n", None, "realitymesh.bad_face"),
    "two corners": (TRIANGLE + "f 1 2\n", None, "realitymesh.bad_face"),
    "face of words": (TRIANGLE + "f a b c\n", None, "realitymesh.bad_face"),
    "no triangles": (TRIANGLE, None, "realitymesh.no_triangles"),
    "above": (TRIANGLE + "f 1 2 3\n", "newmtl a\nmap_Kd ../photo.jpg\n", "realitymesh.path_outside"),
    "absolute": (TRIANGLE + "f 1 2 3\n", "newmtl a\nmap_Kd /photo.jpg\n", "realitymesh.path_outside"),
    "folder": (TRIANGLE + "f 1 2 3\n", "newmtl a\nmap_Kd in\\photo.jpg\n", "realitymesh.path_outside"),
    "device": (TRIANGLE + "f 1 2 3\n", "newmtl a\nmap_Kd nul:photo.jpg\n", "realitymesh.path_outside"),
    "no picture": (TRIANGLE + "f 1 2 3\n", "newmtl a\nmap_Kd photo.jpg\n", "realitymesh.no_picture"),
    "other type": (TRIANGLE + "f 1 2 3\n", "newmtl a\nmap_Kd photo.tif\n", "realitymesh.picture_type"),
}


@pytest.mark.parametrize("what", sorted(HOSTILE_OBJ))
def test_a_hostile_obj_file_is_refused_with_its_reason(tmp_path, what):
    body, library, key = HOSTILE_OBJ[what]
    path = _obj(tmp_path, body, library)
    assert_refused(lambda: imported(path, insertion_point=ORIGIN), key)


def test_a_library_that_is_missing_or_elsewhere_is_refused(tmp_path):
    path = _obj(tmp_path, "mtllib other.mtl\n" + TRIANGLE + "f 1 2 3\n")
    assert_refused(lambda: imported(path, insertion_point=ORIGIN), "realitymesh.no_library")
    path = _obj(tmp_path, "mtllib ../other.mtl\n" + TRIANGLE + "f 1 2 3\n")
    assert_refused(lambda: imported(path, insertion_point=ORIGIN), "realitymesh.path_outside")


def _glb(folder: Path, change) -> Path:
    document, binary = glb_parts(SMALL)
    data = change(document, binary)
    path = folder / "x.glb"
    path.write_bytes(data if isinstance(data, bytes) else glb_bytes(document, binary))
    return path


def _set(*keys, value):
    def change(document, _binary):
        at = document
        for key in keys[:-1]:
            at = at[key]
        at[keys[-1]] = value

    return change


def _binary(offset: int, data: bytes):
    return lambda document, binary: glb_bytes(document, binary[:offset] + data + binary[offset + len(data) :])


_INDICES = len(SMALL.vertices) * 20
HOSTILE_GLB = {
    "cut": (lambda d, b: glb_bytes(d, b)[:-100], "realitymesh.cut"),
    "not one": (lambda d, b: b"glTF" + struct.pack("<II", 1, 12), "realitymesh.not_a_mesh"),
    "no json": (lambda d, b: struct.pack("<4sII", b"glTF", 2, 12), "realitymesh.damaged"),
    "noise": (
        lambda d, b: struct.pack("<4sIIII", b"glTF", 2, 24, 4, 0x4E4F534A) + b"{{{{",
        "realitymesh.damaged",
    ),
    "false count": (_set("accessors", 0, "count", value=10**6), "realitymesh.false_count"),
    "false length": (_set("bufferViews", 0, "byteLength", value=10**12), "realitymesh.false_count"),
    "negative": (_set("bufferViews", 0, "byteOffset", value=-8), "realitymesh.damaged"),
    "true": (_set("accessors", 0, "count", value=True), "realitymesh.damaged"),
    "no such view": (_set("accessors", 0, "bufferView", value=99), "realitymesh.damaged"),
    "bad index": (_binary(_INDICES, b"\xff\xff\xff\x7f"), "realitymesh.bad_index"),
    "nan": (_binary(0, struct.pack("<f", math.nan)), "realitymesh.not_finite"),
    "outside buffer": (_set("buffers", 0, "uri", value="other.bin"), "realitymesh.outside"),
    "outside picture": (
        lambda d, b: d["images"].__setitem__(0, {"uri": "photo.jpg"}),
        "realitymesh.outside",
    ),
    "other type": (_set("images", 0, "mimeType", value="image/webp"), "realitymesh.picture_type"),
    "compressed": (
        lambda d, b: d.__setitem__("extensionsRequired", ["EXT_meshopt_compression"]),
        "realitymesh.extension",
    ),
    "loop": (_set("nodes", 0, "children", value=[0]), "realitymesh.damaged"),
    "no triangles": (_set("meshes", 0, "primitives", value=[]), "realitymesh.no_triangles"),
    "infinite node": (_set("nodes", 0, "translation", value=[1e400, 0, 0]), "realitymesh.damaged"),
}


@pytest.mark.parametrize("what", sorted(HOSTILE_GLB))
def test_a_hostile_glb_file_is_refused_with_its_reason(tmp_path, what):
    change, key = HOSTILE_GLB[what]
    path = _glb(tmp_path, change)
    assert_refused(lambda: imported(path, insertion_point=ORIGIN), key)


@pytest.mark.parametrize("form", ["obj", "glb"])
def test_a_picture_that_is_none_or_too_large_is_refused(tmp_path, monkeypatch, form):
    broken = type(SMALL)(
        SMALL.vertices, SMALL.uvs, SMALL.parts, {**SMALL.pictures, "east.jpg": b"\xff\xd8 not a picture"}
    )
    path = WRITERS[form](tmp_path / f"x.{form}", broken)
    assert_refused(lambda: imported(path, insertion_point=ORIGIN), "realitymesh.bad_picture")
    path = WRITERS[form](tmp_path / f"x.{form}", SMALL)
    monkeypatch.setattr(atlas, "MAX_PICTURE_SIDE_PX", 63)
    refusal = assert_refused(lambda: imported(path, insertion_point=ORIGIN), "realitymesh.picture_pixels")
    assert refusal.message_args["width"] == 64


@pytest.mark.parametrize("form", ["obj", "glb"])
@pytest.mark.parametrize(
    ("limit", "value", "key"),
    [
        ("MAX_FILE_BYTES", 1000, "realitymesh.file_too_large"),
        ("MAX_TRIANGLES", 799, "realitymesh.too_many_triangles"),
        ("MAX_VERTICES", 440, "realitymesh.too_many_vertices"),
        ("MAX_PICTURES", 1, "realitymesh.too_many_pictures"),
        ("MAX_MATERIALS", 1, "realitymesh.too_many_materials"),
    ],
)
def test_a_mesh_over_a_limit_is_refused(tmp_path, monkeypatch, form, limit, value, key):
    from coypu_io_gis.realitymesh import glb_mesh

    path = WRITERS[form](tmp_path / f"x.{form}", SMALL)
    for module in (raw, glb_mesh, obj_mesh):
        if hasattr(module, limit):
            monkeypatch.setattr(module, limit, value)
    assert_refused(lambda: imported(path, insertion_point=ORIGIN), key)


@pytest.mark.parametrize(
    ("text", "key"),
    [
        (METADATA.format(srs="EPSG:5514", e="nan", n=0, h=0), "realitymesh.bad_offset"),
        (METADATA.format(srs="EPSG:5514", e="here", n=0, h=0), "realitymesh.bad_offset"),
        ("<ModelMetadata><SRS>", "realitymesh.bad_offset"),
        ('<!DOCTYPE a [<!ENTITY b "c">]><a><SRS>&b;</SRS></a>', "realitymesh.bad_offset"),
    ],
)  # fmt: skip
def test_a_metadata_file_that_gives_no_place_is_refused(tmp_path, text, key):
    path = write_obj(tmp_path / "x.obj", SMALL)
    (tmp_path / "metadata.xml").write_bytes(text.encode())
    assert_refused(lambda: imported(path, insertion_point=ORIGIN), key)


@pytest.mark.parametrize("srs", ["ENU:50.0,14.0", "EPSG:4326"])
def test_a_metadata_file_of_no_map_lets_the_insertion_point_win(tmp_path, srs):
    path = write_obj(tmp_path / "x.obj", SMALL)
    (tmp_path / "metadata.xml").write_bytes(METADATA.format(srs=srs, e=5, n=6, h=7).encode())
    report = inspect_source(path, kind=SourceKind.REALITY_MESH)[1]
    assert report.place.how == "insertion"
    assert "realitymesh.local_system" in [ref.key for ref in report.warning_refs]
    assert_refused(lambda: imported(path), "realitymesh.insertion_required")
    assert imported(path, insertion_point=ORIGIN)[1].bounds[:2] == pytest.approx(ORIGIN[:2])


def test_an_offset_file_in_another_system_than_the_imports_is_refused(tmp_path):
    path = write_obj(tmp_path / "x.obj", SMALL)
    (tmp_path / "metadata.xml").write_bytes(
        METADATA.format(srs="EPSG:32633", e=458_000, n=5_550_000, h=200).encode()
    )
    said = assert_refused(lambda: imported(path), "realitymesh.other_crs")
    assert (said.message_args["crs"], said.message_args["chosen"]) == ("EPSG:32633", "EPSG:5514")
    transformed = run_import(
        path, SourceKind.REALITY_MESH, ImportSettings(horizontal_crs="EPSG:32633"), KROVAK, {}
    )
    (mesh,) = transformed.payloads.values()
    assert -760_000 < mesh.bounds[0] < -720_000 and -1_080_000 < mesh.bounds[1] < -1_020_000


def _spans(path: Path, **fields) -> tuple[float, ...]:
    return tuple(round(value, 3) for value in imported(path, **fields)[1].bounds)


def test_a_positive_point_moves_the_mesh_and_does_not_turn_it(tmp_path):
    """The sign rule of the map's positive axes belongs to the point, not to the lengths from it."""
    path = _obj(tmp_path, "v 0 0 0\nv 30 0 0\nv 0 10 0\nf 1 2 3\n")
    wanted = (-740_000.0, -1_040_000.0, 200.0, -739_970.0, -1_039_990.0, 200.0)
    assert _spans(path, insertion_point=ORIGIN) == wanted
    assert _spans(path, insertion_point=(740_000.0, 1_040_000.0, 200.0)) == wanted
    (tmp_path / "x.xyz").write_bytes(b"740000 1040000 200\n")
    assert _spans(path) == wanted
    # an explicit order parts the axes of the point and of the mesh alike
    (tmp_path / "x.xyz").write_bytes(b"-1040000 -740000 200\n")
    assert _spans(path, coordinate_order="NE") == (
        -740_000.0, -1_040_000.0, 200.0, -739_990.0, -1_039_970.0, 200.0,
    )  # fmt: skip


async def test_the_place_follows_the_settings(tmp_path):
    session, _alignment = await bend_session()
    path = _obj(tmp_path, "v -740000 200 1040000\nv -739970 200 1040000\nv -740000 203 1039990\nf 1 2 3\n")

    async def place(at: Path = path, **fields):
        params = {
            "path": str(at),
            "kind": "reality_mesh",
            "settings": {"horizontal_crs": "EPSG:5514", **fields},
        }
        found = (await ok(session, "import.inspect", params))["place"]
        return {**found, "point": found["point"] and list(found["point"])}

    upright = await place(up_axis="Y")
    assert (upright["how"], upright["point"]) == ("own", [-739_985.0, -1_039_995.0, 201.5])
    # in millimetres, about its own middle: the unit makes it a local mesh, which an insertion point places
    folder = tmp_path / "mm"
    folder.mkdir()
    small = _obj(folder, "v 0 0 0\nv 300000 0 0\nv 0 200000 0\nf 1 2 3\n")
    assert (await place(small))["how"] == "own"
    assert await place(small, linear_unit_m=0.001) == {"how": "insertion", "point": None, "file": None}
    given = await place(small, linear_unit_m=0.001, insertion_point=[740_000.0, 1_040_000.0, 200.0])
    assert (given["how"], given["point"]) == ("insertion", list(ORIGIN))
    assert _spans(small, linear_unit_m=0.001, insertion_point=ORIGIN) == (
        -740_000.0, -1_040_000.0, 200.0, -739_700.0, -1_039_800.0, 200.0,
    )  # fmt: skip
    # an offset file's point after the sign rule, and its refusal in another system
    (tmp_path / "x.xyz").write_bytes(b"740000 1040000 200\n")
    assert (await place())["point"] == list(ORIGIN)
    (tmp_path / "x.xyz").unlink()
    (tmp_path / "metadata.xml").write_bytes(
        METADATA.format(srs="EPSG:32633", e=458_000, n=5_550_000, h=0).encode()
    )
    params = {"path": str(path), "kind": "reality_mesh", "settings": {"horizontal_crs": "EPSG:5514"}}
    assert (await refused(session, "import.inspect", params)).key == "realitymesh.other_crs"


def _many_children(document, _binary):
    document["scenes"], document["scene"] = [{"nodes": [0]}], 0
    document["nodes"] = [{"children": [1] * 60_000}, {}]


def _many_parts(document, _binary):
    document["scenes"], document["scene"] = [{"nodes": [0] * 300}], 0
    part = document["meshes"][0]["primitives"][0]
    document["meshes"][0]["primitives"] = [part] * 300


def _many_triangles(document, _binary):
    document["scenes"], document["scene"] = [{"nodes": [0] * 15_000}], 0
    del document["meshes"][0]["primitives"][1:]


@pytest.mark.parametrize(
    ("change", "keys"),
    [
        (_many_children, {"realitymesh.damaged"}),
        (_many_parts, {"realitymesh.too_many_parts"}),
        (_many_triangles, {"realitymesh.too_many_triangles", "realitymesh.too_many_vertices"}),
    ],
)
def test_a_small_glb_that_repeats_itself_is_refused_before_it_is_read(tmp_path, monkeypatch, change, keys):
    path = _glb(tmp_path, change)
    if change is _many_triangles:
        monkeypatch.setattr(raw, "MAX_TRIANGLES", 1_000_000)

    def never(*_args):
        raise AssertionError("no number of the mesh is read")

    monkeypatch.setattr(glb_mesh._Glb, "accessor", never)
    for run in (
        lambda: glb_mesh.glance(path),
        lambda: glb_mesh.read_glb(path, path.name, lambda _bytes: None),
    ):
        with pytest.raises(MessageError) as refusal:
            run()
        assert refusal.value.key in keys, refusal.value


def test_a_glb_is_left_when_its_job_is_cancelled_before_a_number_is_read(tmp_path, monkeypatch):
    path = _glb(tmp_path, lambda _document, _binary: None)
    monkeypatch.setattr(glb_mesh._Glb, "accessor", lambda *_args: pytest.fail("a number was read"))

    def cancelled(_bytes):
        raise Cancelled(path.name)

    with pytest.raises(Cancelled):
        glb_mesh.read_glb(path, path.name, cancelled)


def test_a_picture_repeated_thousands_of_times_becomes_its_mean_colour(tmp_path):
    """Too many repeats for any picture: the mesh comes in with a plain colour, not with an empty message."""
    Image.new("RGB", (64, 64), (200, 30, 30)).save(tmp_path / "a.png")
    body = "v 0 0 0\nv 30 0 0\nv 0 30 0\nvt 0 0\nvt 5000 0\nvt 0 1\nusemtl m\nf 1/1 2/2 3/3\n"
    held = held_tiles(_obj(tmp_path, body, "newmtl m\nmap_Kd a.png\n"))
    seen = picture_at(held, 0, held.read(0).uvs)
    assert np.abs(seen - np.array([200, 30, 30])).max() <= 12


def test_a_tab_parts_a_keyword_from_its_name(tmp_path):
    Image.new("RGB", (64, 64), (200, 30, 30)).save(tmp_path / "a.png")
    body = "v 0 0 0\nv 30 0 0\nv 0 30 0\nvt 0 0\nvt 1 0\nvt 0 1\nusemtl\tm\nf 1/1 2/2 3/3\n"
    path = _obj(tmp_path, body, "newmtl\tm\n\tmap_Kd\ta.png\n")
    assert [c.name for c in reader_for(path, kind=SourceKind.REALITY_MESH).companions(path)] == [
        "m.mtl",
        "a.png",
    ]
    seen = picture_at(held_tiles(path), 0, np.array([[0.4, 0.6]]))
    assert np.abs(seen - np.array([200, 30, 30])).max() <= 12


def test_a_mesh_that_is_too_wide_or_has_no_room_is_refused(tmp_path, monkeypatch):
    path = write_obj(tmp_path / "x.obj", SMALL)
    assert_refused(
        lambda: imported(path, insertion_point=ORIGIN, linear_unit_m=10_000.0), "realitymesh.too_wide"
    )
    usage = shutil.disk_usage(tmp_path)
    monkeypatch.setattr(build.shutil, "disk_usage", lambda _path: usage._replace(free=10**6))
    assert_refused(lambda: imported(path, insertion_point=ORIGIN), "realitymesh.no_space")


async def test_a_refused_import_leaves_no_source_and_no_file(tmp_path):
    session, _design = await bend_session(ORIGIN[:2])
    path = _obj(tmp_path, TRIANGLE + "f 1 2 9\n")
    params = {"path": str(path), "kind": "reality_mesh",
              "settings": {"horizontal_crs": "EPSG:5514", "insertion_point": list(ORIGIN)}}  # fmt: skip
    assert (await refused(session, "import.run", params)).key == "realitymesh.bad_index"
    assert not (await ok(session, "source.list"))["sources"]
    assert not (await ok(session, "realitymesh.list"))["meshes"]
    assert not store.CACHE.root().exists() or list(store.CACHE.root().iterdir()) == []


# --- the project -------------------------------------------------------------------------------------------


@pytest.mark.parametrize("form", ["obj", "glb"])
async def test_the_cache_is_made_again_from_the_projects_own_files(tmp_path, form):
    session, _design, path, listed = await mesh_session(tmp_path / "there", form=form, way="text")
    before = (await call(session, "realitymesh.tile", {"mesh_id": listed["id"], "tile": 0}))[1]
    store.CACHE.forget()
    shutil.rmtree(store.CACHE.root())
    shutil.rmtree(path.parent)  # the project keeps its own copies
    assert (await ok(session, "realitymesh.list"))["meshes"][0]["ready"] is False
    lost = await refused(session, "realitymesh.tile", {"mesh_id": listed["id"], "tile": 0})
    assert lost.code == ErrorCode.NOT_FOUND
    await ok(session, "realitymesh.tiles", {"mesh_id": listed["id"], "job_id": "again"})
    after = (await call(session, "realitymesh.tile", {"mesh_id": listed["id"], "tile": 0}))[1]
    assert {name: blob.tobytes() for name, blob in before.items()} == {
        name: blob.tobytes() for name, blob in after.items()
    }


async def test_a_pick_gives_the_point_of_the_surface_the_ray_meets_first(tmp_path):
    session, _design, _path, listed = await mesh_session(tmp_path, shift=(3_000.0, -4_000.0))
    corner = np.array([ORIGIN[0] + 3_000.0, ORIGIN[1] - 4_000.0, ORIGIN[2]])
    wanted = corner + SMALL.vertices[3 * 21 + 7]
    eye = wanted + (3.0, -2.0, 60.0)
    params = {"origin": eye.tolist(), "direction": (wanted - eye).tolist()}
    point = (await ok(session, "realitymesh.pick", params))["point"]
    assert [point["e"], point["n"], point["h"]] == pytest.approx(wanted.tolist(), abs=1e-3)
    assert point["distance_m"] == pytest.approx(float(np.linalg.norm(wanted - eye)), abs=1e-3)
    sky = {"origin": eye.tolist(), "direction": [0.0, 0.0, 1.0]}
    assert (await ok(session, "realitymesh.pick", sky))["point"] is None
    assert (await ok(session, "realitymesh.pick", {**params, "reach_m": 20.0}))["point"] is None
    await ok(session, "source.update", {"source_id": listed["source_id"], "shown": False})
    assert (await ok(session, "realitymesh.pick", params))["point"] is None


async def test_the_opacity_of_a_mesh_is_kept_and_bad_values_are_refused(tmp_path):
    session, _design, _path, listed = await mesh_session(tmp_path)
    await ok(session, "source.update", {"source_id": listed["source_id"], "opacity": 0.4})
    assert (await ok(session, "realitymesh.list"))["meshes"][0]["opacity"] == 0.4
    mesh = {"mesh_id": listed["id"]}
    ray = {"origin": [0, 0, 0], "direction": [0, 0, 1]}
    for method, params, key in (
        ("realitymesh.tiles", {"mesh_id": "nothing"}, "realitymesh.unknown"),
        ("realitymesh.tile", {**mesh, "tile": -1}, "realitymesh.no_tile"),
        ("realitymesh.tile", {**mesh, "tile": 0, "key": "x"}, "realitymesh.other_tiles"),
        ("realitymesh.pick", {**ray, "direction": [0, 0, 0]}, "pointcloud.not_finite_value"),
        ("realitymesh.pick", {**ray, "origin": [math.nan, 0, 0]}, "pointcloud.not_finite_value"),
        ("realitymesh.pick", {**ray, "reach_m": -1}, "pointcloud.bad_value"),
        ("source.update", {"source_id": listed["source_id"], "opacity": 1.5}, "source.opacity_range"),
    ):  # fmt: skip
        assert (await refused(session, method, params)).key == key


# --- a mesh of 5 million triangles -------------------------------------------------------------------------


@pytest.mark.slow
@pytest.mark.parametrize("form", ["obj", "glb"])
def test_5_million_triangles_become_tiles_in_a_process_under_1500_mb(tmp_path, form):
    """The import runs as a program of its own (`reality_mesh_large.py`), which reads the memory of the child
    process that does the work."""
    script = Path(__file__).parent / "reality_mesh_large.py"
    done = subprocess.run(
        [sys.executable, str(script), str(tmp_path / f"large.{form}")],
        capture_output=True,
        text=True,
        timeout=1800,
        check=False,
    )
    assert done.returncode == 0, done.stderr[-2000:]
    found = json.loads(done.stdout.splitlines()[-1])
    print(found)
    assert found["triangles"] == found["in_tiles"] >= 5_000_000
    assert found["child_mb"] < 1500 and found["second_s"] < 2.0 * timing_scale()
