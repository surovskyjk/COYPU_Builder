"""Point clouds (T-314): every point of a file kept once and where the file says it is, the cache of display
tiles, hostile files, and the `pointcloud.*` methods."""

from __future__ import annotations

import json
import math
import shutil
import struct
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from coypu_io_gis import jobs, tile_cache
from coypu_io_gis.pointcloud import build, octree, query, register_pointcloud_readers, store
from coypu_io_gis.sources.registry import reader_for
from coypu_io_gis.sources.runner import inspect_source, run_import
from coypu_kernel import lrs
from coypu_kernel.cancel import Cancelled, CancelToken
from coypu_kernel.crs import ProjectCRS
from coypu_kernel.messages import MessageError
from coypu_model.sources import BBoxClip, ImportSettings, SourceKind
from coypu_protocol.spec import ErrorCode
from coypu_server import handlers
from fixtures.synthetic.placement import bend_session, call, ok, refused
from fixtures.synthetic.scan import RAIL, RAIL_TOP_Z, station_scan, write_las
from timing_budget import timing_scale

KROVAK = ProjectCRS(5514)
ORIGIN = (-740_000.0, -1_040_000.0, 200.0)

register_pointcloud_readers()


@pytest.fixture(autouse=True)
def empty_cache():
    """Each test starts with no display tiles, so that it sees its own build."""
    store.forget()
    shutil.rmtree(store.cache_root(), ignore_errors=True)
    yield
    store.forget()


def scan_file(folder: Path, count: int = 200_000, name: str = "station.las", **options) -> tuple[Path, tuple]:
    points = station_scan(count, origin=options.pop("origin", ORIGIN), **options)
    write_las(folder / name, [points])
    return folder / name, points


def imported(path: Path, settings: ImportSettings | None = None, kind: SourceKind = SourceKind.POINTCLOUD):
    outcome = run_import(path, kind, settings or ImportSettings(horizontal_crs="EPSG:5514"), KROVAK, {})
    clouds = list(outcome.payloads.values())
    return outcome, clouds[0] if clouds else None


def every_point(held: store.TileStore) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    tiles = [held.read(index) for index in range(held.tiles)]
    return (
        np.concatenate([tile.xyz for tile in tiles]),
        np.concatenate([tile.colour for tile in tiles]),
        np.concatenate([tile.intensity for tile in tiles]),
    )


def in_order(xyz: np.ndarray) -> np.ndarray:
    return np.lexsort(np.rint(xyz * 1e4).astype(np.int64).T)


# --- the tiles ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize("name", ["station.las", "station.laz"])
def test_the_tiles_hold_each_point_of_the_file_once_with_its_colour_class_and_intensity(tmp_path, name):
    path, (xyz, cls, rgb, intensity) = scan_file(tmp_path, name=name)
    _outcome, cloud = imported(path)
    held = store.opened(cloud.key)
    found, colour, bright = every_point(held)
    assert len(found) == len(xyz) == int(cloud.points)
    a, b = in_order(xyz), in_order(found)
    assert np.abs(found[b] - xyz[a]).max() < 1.01e-4
    assert np.array_equal(np.sort(bright), np.sort(intensity))
    assert cloud.classes == {int(c): int(n) for c, n in zip(*np.unique(cls, return_counts=True), strict=True)}
    assert np.array_equal(np.bincount(colour[:, 3], minlength=256), np.bincount(cls, minlength=256))
    assert np.array_equal(np.sort(colour[:, 0]), np.sort(rgb[:, 0] >> 8))
    assert held.tiles > 1 and int(held.table["count"].max()) <= octree.TILE_POINTS


def test_a_subtree_cut_out_of_a_large_cloud_gives_the_tiles_of_the_whole(tmp_path, monkeypatch):
    """The cut that keeps the memory bounded changes neither a point nor its level."""
    xyz, cls, _rgb, _bright = station_scan(120_000, origin=ORIGIN)
    monkeypatch.setattr(octree, "LEAF_POINTS", 3_000)
    blocks = [octree.Points(xyz[i : i + 50_000], cls[i : i + 50_000]) for i in range(0, len(xyz), 50_000)]
    levels = {}
    for chunk in (10_000_000, 9_000):
        monkeypatch.setattr(octree, "CHUNK_POINTS", chunk)
        folder = tmp_path / str(chunk)
        folder.mkdir()
        summary, table = octree.write_tiles(folder, blocks, lambda _points: None)
        store.write_index(folder, "0" * 64, summary, table)
        held = store.TileStore(folder)
        rows = []
        for index in range(held.tiles):
            points = np.rint(held.read(index).xyz * 1e4).astype(np.int64)
            rows.append(np.column_stack([points, np.full(len(points), table["level"][index])]))
        found = np.concatenate(rows)
        levels[chunk] = found[np.lexsort(found.T)]
    assert len(levels[9_000]) == len(xyz)
    assert np.array_equal(levels[9_000], levels[10_000_000])


def test_a_tile_lies_in_its_bounds_and_below_its_parent(tmp_path):
    path, _points = scan_file(tmp_path)
    held = store.opened(imported(path)[1].key)
    low, high = held.bounds()
    node_low, node_high = held.bounds(whole=True)
    for index in range(held.tiles):
        xyz = held.read(index).xyz
        assert np.allclose(xyz.min(axis=0), low[index], atol=1e-9)
        assert np.allclose(xyz.max(axis=0), high[index], atol=1e-9)
        parent = int(held.table["parent"][index])
        if parent >= 0:
            assert held.table["spacing"][parent] > held.table["spacing"][index]
            assert (node_low[parent] <= node_low[index] + 1e-9).all()
            assert (node_high[parent] >= node_high[index] - 1e-9).all()


def test_the_finest_tiles_state_the_distance_between_points_as_it_is(tmp_path):
    """Two floors one over the other, strewn with 1000 points a square metre: 32 mm from point to point."""
    rng = np.random.default_rng(3)
    count = 200_000
    floors = np.column_stack([*rng.uniform(0.0, 10.0, (2, count)), np.where(np.arange(count) % 2, 0.0, 0.5)])
    (tmp_path / "tiles").mkdir()
    built = octree.write_tiles(
        tmp_path / "tiles",
        [octree.Points(floors + ORIGIN, np.zeros(count, np.uint8))],
        lambda _done: None,
    )
    table = built[1]
    leaves = np.setdiff1d(np.arange(len(table)), table["parent"])
    assert len(leaves) > 4
    assert np.abs(np.median(table["spacing"][leaves]) / 0.0316 - 1.0) < 0.25


def test_a_second_import_of_the_same_file_uses_the_cache(tmp_path, monkeypatch):
    path, _points = scan_file(tmp_path)
    first = imported(path)[1]
    copy = tmp_path / "elsewhere.las"
    shutil.copyfile(path, copy)
    monkeypatch.setattr(build, "write_tiles", lambda *_a: pytest.fail("the tiles were built again"))
    assert imported(copy)[1].key == first.key
    other = ImportSettings(horizontal_crs="EPSG:5514", point_classes=(RAIL,))
    with pytest.raises(BaseException, match="built again"):
        imported(path, other)


def test_a_cache_that_is_not_whole_is_made_again(tmp_path):
    path, _points = scan_file(tmp_path)
    cloud = imported(path)[1]
    points = store.folder_of(cloud.key) / "points.bin"
    points.write_bytes(points.read_bytes()[:-18])
    store.forget()
    assert store.opened(cloud.key) is None
    imported(path)
    assert int(store.opened(cloud.key).cloud.points) == int(cloud.points)


def test_the_cache_drops_the_cloud_used_longest_ago(tmp_path):
    import os

    clouds = [imported(scan_file(tmp_path, 5_000, f"{n}.las", seed=n)[0])[1] for n in (1, 2)]
    store.forget()
    os.utime(store.folder_of(clouds[0].key) / "index.json", (1, 1))
    assert store.evict(cap_bytes=100_000) == [clouds[0].key]
    assert store.opened(clouds[1].key) is not None


def test_the_class_filter_and_the_clip_keep_every_point_within_them(tmp_path):
    path, (xyz, cls, _rgb, _bright) = scan_file(tmp_path)
    e, n = ORIGIN[0], ORIGIN[1]
    clip = BBoxClip(e + 10.0, n - 5.0, e + 40.0, n + 5.0)
    settings = ImportSettings(horizontal_crs="EPSG:5514", point_classes=(RAIL,), clip=clip)
    _outcome, cloud = imported(path, settings)
    inside = (xyz[:, 0] > e + 10) & (xyz[:, 0] < e + 40) & (np.abs(xyz[:, 1] - n) < 5)
    assert int(cloud.points) == int((inside & (cls == RAIL)).sum())
    outside = ImportSettings(horizontal_crs="EPSG:5514", clip=BBoxClip(0.0, 0.0, 1.0, 1.0))
    outcome, nothing = imported(path, outside)
    assert nothing is None and outcome.warnings[0].endswith("no points inside the clip region")


def test_a_large_file_is_read_in_a_child_and_a_cancel_ends_it(tmp_path, monkeypatch):
    path, _points = scan_file(tmp_path, 60_000)
    monkeypatch.setattr(jobs, "PROCESS_PARSE_BYTES", 1024)
    seen: list[int] = []
    with monkeypatch.context() as patch:
        patch.setattr(build, "write_tiles", lambda *_a: pytest.fail("built in the server's process"))
        patch.setattr(tile_cache, "_progress", lambda phase, done, total: seen.append(done))
        patch.setattr(tile_cache, "_PROGRESS_POLL_S", 0.005)
        assert int(imported(path)[1].points) == 60_000
    assert seen and seen == sorted(seen) and seen[-1] <= 100
    token = CancelToken()
    token.cancel()
    with pytest.raises(Cancelled):
        build.build_job(
            str(path), path.name, "las", str(tmp_path), "0" * 64, ImportSettings(), None, None, token=token
        )


def test_a_las_file_without_a_kind_is_still_read_as_terrain(tmp_path):
    path, _points = scan_file(tmp_path, 2_000)
    assert reader_for(path).format_id == "las"
    assert reader_for(path, None, SourceKind.POINTCLOUD).format_id == "las-cloud"


# --- text files --------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "xyz", "rgb", "intensity"),
    [
        ("1.5 2.5 3.5\n4 5 6\n", [[1.5, 2.5, 3.5], [4, 5, 6]], None, [0, 0]),
        ("2\n1 2 3 10\n4 5 6 20\n", [[1, 2, 3], [4, 5, 6]], None, [10, 20]),
        ("1 2 3 -2048\n4 5 6 2047\n", [[1, 2, 3], [4, 5, 6]], None, [0, 4095]),
        ("x,y,z,r,g,b\n1,2,3,10,20,30\n4,5,6,255,0,7", [[1, 2, 3], [4, 5, 6]], [10, 255], [0, 0]),
        ("# a scan\n1,5;2;3;0,5;1;2;3\n4;5;6;0,25;9;8;7\n", [[1.5, 2, 3], [4, 5, 6]], [1, 9], [32768, 16384]),
    ],
)  # fmt: skip
def test_a_text_file_of_points(tmp_path, text, xyz, rgb, intensity):
    path = tmp_path / "points.xyz"
    path.write_bytes(text.encode("ascii"))
    utm = ProjectCRS(32633)
    outcome = run_import(path, SourceKind.POINTCLOUD, ImportSettings(horizontal_crs="EPSG:32633"), utm, {})
    (cloud,) = outcome.payloads.values()
    found, colour, bright = every_point(store.opened(cloud.key))
    order = np.argsort(found[:, 0])
    assert np.allclose(found[order], xyz, atol=1e-4)
    assert list(bright[order]) == intensity
    assert bool(cloud.colour) == (rgb is not None)
    if rgb is not None:
        assert list(colour[order, 0]) == rgb


_COMMA_LINES = "740000,5\t1040000,25\t200,125\n740001,5\t1040001,25\t201,5\n"


@pytest.mark.parametrize("text", [_COMMA_LINES, _COMMA_LINES.replace("\t", "  "), "Y X Z\n" + _COMMA_LINES])
def test_decimal_commas_beside_tabs_and_blanks_are_decimals(tmp_path, text):
    path = tmp_path / "points.xyz"
    path.write_bytes(text.encode())
    _outcome, cloud = imported(path)
    held = store.CACHE.opened(cloud.key)
    xyz, _attributes, colours = every_point(held)
    assert xyz[in_order(xyz)] == pytest.approx(
        np.array([[-740_000.5, -1_040_000.25, 200.125], [-740_001.5, -1_040_001.25, 201.5]]), abs=1e-3
    )
    assert colours is None or not np.asarray(colours).any(), "no part of a coordinate is a colour"


@pytest.mark.parametrize(
    ("text", "line"),
    [
        ("740000,5 1040000,25 200\n", 1),  # x with decimals and a height without, or four columns
        ("740000,5 1040000,25 200,5\n740000 1040000 200\n", 2),
        ("1,2 3,4 5.5\n", 1),
    ],
)
def test_commas_that_can_be_read_in_two_ways_are_refused(tmp_path, text, line):
    path = tmp_path / "points.xyz"
    path.write_bytes(text.encode())
    for run in (lambda: imported(path), lambda: inspect_source(path, kind=SourceKind.POINTCLOUD)):
        with pytest.raises(MessageError) as refusal:
            run()
        assert (refusal.value.key, refusal.value.message_args["line"]) == ("pointcloud.decimal_comma", line)


def test_a_text_file_is_read_in_blocks_and_a_bad_line_is_named(tmp_path, monkeypatch):
    from coypu_io_gis.pointcloud import text_points

    monkeypatch.setattr(text_points, "BLOCK_BYTES", 4096)
    rows = [f"{i} {i % 7} 0.5" for i in range(5_000)]
    path = tmp_path / "points.txt"
    path.write_bytes("\n".join(rows).encode("ascii"))
    assert int(imported(path)[1].points) == 5_000
    for bad, key in (
        ("7 8", "pointcloud.bad_line"),
        ("7 x 1", "pointcloud.bad_line"),
        ("7 nan 1", "pointcloud.not_finite"),
    ):
        path.write_bytes("\n".join([*rows[:4_321], bad, *rows[4_322:]]).encode("ascii"))
        with pytest.raises(MessageError) as refusal:
            imported(path)
        assert refusal.value.key == key and refusal.value.message_args["line"] == 4_322


# --- hostile files -----------------------------------------------------------------------------------------


def patched(path: Path, at: int, form: str, *values) -> None:
    data = bytearray(path.read_bytes())
    struct.pack_into(form, data, at, *values)
    path.write_bytes(bytes(data))


HOSTILE = {
    "count": (lambda p: patched(p, 247, "<Q", 10**9), "pointcloud.false_count"),
    "huge_count": (lambda p: patched(p, 247, "<Q", 2**63), "pointcloud.too_many"),
    "offset": (lambda p: patched(p, 96, "<I", 2**31), "pointcloud.bad_offset"),
    "offset_in_header": (lambda p: patched(p, 96, "<I", 10), "pointcloud.damaged"),
    "records": (lambda p: patched(p, 100, "<I", 2**31), "pointcloud.damaged"),
    "extended": (lambda p: patched(p, 235, "<QI", 375, 2**31), "pointcloud.damaged"),
    "scale_zero": (lambda p: patched(p, 131, "<d", 0.0), "pointcloud.bad_scale"),
    "scale_nan": (lambda p: patched(p, 139, "<d", math.nan), "pointcloud.bad_scale"),
    "place_nan": (lambda p: patched(p, 155, "<d", math.nan), "pointcloud.bad_numbers"),
    "place_far": (lambda p: patched(p, 131, "<d", 1e300), "pointcloud.too_wide"),
    "record_length": (lambda p: patched(p, 105, "<H", 4), "pointcloud.damaged"),
    "cut": (lambda p: p.write_bytes(p.read_bytes()[:-500]), "pointcloud.false_count"),
    "header_only": (lambda p: p.write_bytes(p.read_bytes()[:150]), "pointcloud.not_las"),
}


@pytest.mark.parametrize("what", sorted(HOSTILE))
def test_a_hostile_las_file_is_refused_with_its_reason_and_leaves_nothing(tmp_path, what):
    path, _points = scan_file(tmp_path, 3_000)
    spoil, key = HOSTILE[what]
    spoil(path)
    with pytest.raises(MessageError) as refusal:
        imported(path)
    assert refusal.value.key == key
    assert not store.cache_root().exists() or list(store.cache_root().iterdir()) == []


@pytest.mark.parametrize("process_bytes", [0, 10**9])
@pytest.mark.parametrize("what", ["cut", "chunk_table", "noise", "count"])
def test_a_hostile_laz_file_is_refused_with_its_reason(tmp_path, monkeypatch, what, process_bytes):
    path, _points = scan_file(tmp_path, 120_000, "station.laz")
    monkeypatch.setattr(jobs, "PROCESS_PARSE_BYTES", process_bytes)  # in a child, and in this process
    data = bytearray(path.read_bytes())
    offset = struct.unpack_from("<I", data, 96)[0]
    if what == "cut":
        data = data[: len(data) // 2]
    elif what == "chunk_table":
        at = struct.unpack_from("<q", data, offset)[0]
        struct.pack_into("<I", data, at + 4, 2**31)
    elif what == "count":
        struct.pack_into("<Q", data, 247, 120_500)
    else:
        middle = offset + 4_000
        data[middle : middle + 4_000] = bytes(255 - value for value in data[middle : middle + 4_000])
    path.write_bytes(bytes(data))
    if what == "noise":  # a compressed file has no checksum: it is refused, or read to its declared count
        try:
            assert int(imported(path)[1].points) <= 120_000
        except MessageError as exc:
            assert exc.key.startswith("pointcloud.")
        return
    with pytest.raises(MessageError) as refusal:
        imported(path)
    assert refusal.value.key in ("pointcloud.cut", "pointcloud.damaged", "pointcloud.false_count")


def test_points_too_far_apart_are_refused(tmp_path):
    path = tmp_path / "points.xyz"
    path.write_bytes(b"0 0 0\n1 1 1\n9000000 0 0\n")
    with pytest.raises(MessageError) as refusal:
        imported(path)
    assert refusal.value.key == "pointcloud.too_wide"


def test_a_computer_without_room_for_the_tiles_says_so(tmp_path, monkeypatch):
    path, _points = scan_file(tmp_path, 3_000)
    monkeypatch.setattr(build, "SPACE_MIN_BYTES", 10**18)
    with pytest.raises(MessageError) as refusal:
        imported(path)
    assert refusal.value.key == "pointcloud.no_space"


# --- on the wire -------------------------------------------------------------------------------------------


async def scan_session(tmp_path: Path, shift: tuple[float, float] = (0.0, 0.0), count: int = 200_000):
    """A project whose base point is at ORIGIN, with a design, and a scan whose track starts `shift` away."""
    session, design = await bend_session(ORIGIN[:2])
    origin = (ORIGIN[0] + shift[0], ORIGIN[1] + shift[1], ORIGIN[2])
    path, points = scan_file(tmp_path, count, origin=origin)
    reply = await ok(
        session,
        "import.run",
        {"path": str(path), "kind": "pointcloud", "settings": {"horizontal_crs": "EPSG:5514"}},
    )
    listed = (await ok(session, "pointcloud.list"))["clouds"]
    assert [cloud["source_id"] for cloud in listed] == [reply["source_id"]]
    return session, design, path, points, listed[0]


async def test_the_tiles_on_the_wire_put_each_point_within_half_a_millimetre_20_km_from_the_base_point(
    tmp_path,
):
    session, _design, _path, (xyz, *_rest), cloud = await scan_session(tmp_path, (16_000.0, 12_000.0))
    reply, tree = await call(session, "pointcloud.tiles", {"cloud_id": cloud["id"]})
    parts = []
    for index in range(reply["tiles"]):
        tile, blobs = await call(
            session, "pointcloud.tile", {"cloud_id": cloud["id"], "tile": index, "key": reply["key"]}
        )
        assert blobs["xyz"].dtype == np.float32 and len(blobs["xyz"]) == tree["counts"][index]
        assert np.allclose(tile["origin"], tree["origins"][index], atol=0)
        assert np.allclose(blobs["xyz"].min(axis=0), tree["boxes"][index, :3], atol=1e-4)
        assert np.allclose(blobs["xyz"].max(axis=0), tree["boxes"][index, 3:], atol=1e-4)
        parts.append(blobs["xyz"].astype(np.float64) + np.array(tile["origin"]))
    found = np.concatenate(parts)
    world = np.column_stack([found[:, 0] + ORIGIN[0], ORIGIN[1] - found[:, 2], found[:, 1] + ORIGIN[2]])
    assert len(world) == len(xyz) == reply["points"]
    order = np.argsort(xyz[:, 0]), np.argsort(world[:, 0])
    assert np.abs(xyz[order[0], 0] - world[order[1], 0]).max() < 5e-4
    for axis in range(3):
        assert np.abs(np.sort(world[:, axis]) - np.sort(xyz[:, axis])).max() < 5e-4


async def test_the_cache_is_made_again_from_the_projects_own_file(tmp_path):
    session, _design, path, _points, cloud = await scan_session(tmp_path)
    before = (await call(session, "pointcloud.tiles", {"cloud_id": cloud["id"]}))[1]
    store.forget()
    shutil.rmtree(store.cache_root())
    path.unlink()  # the project keeps its own copy
    assert (await ok(session, "pointcloud.list"))["clouds"][0]["ready"] is False
    lost = await refused(session, "pointcloud.tile", {"cloud_id": cloud["id"], "tile": 0})
    assert lost.code == ErrorCode.NOT_FOUND
    section = await ok(session, "pointcloud.section", {"alignment_id": _design, "station": 20.0})
    assert section["pending"] == 1 and section["count"] == 0
    after = (await call(session, "pointcloud.tiles", {"cloud_id": cloud["id"], "job_id": "again"}))[1]
    assert {name: blob.tobytes() for name, blob in before.items()} == {
        name: blob.tobytes() for name, blob in after.items()
    }


async def test_a_saved_project_holds_no_display_tiles_and_opens_with_its_cloud(tmp_path):
    session, _design, _path, _points, cloud = await scan_session(tmp_path, count=50_000)
    target = tmp_path / "scan.coypub"
    await ok(session, "project.save", {"path": str(target)})
    assert (store.folder_of(cloud["key"]) / "points.bin").stat().st_size == 50_000 * octree.POINT_BYTES
    opened = handlers.Session(session_id="again", expected_token=None, hello_received=True)
    await ok(opened, "project.open", {"path": str(target), "read_only": True})
    again = (await ok(opened, "pointcloud.list"))["clouds"][0]
    assert again == cloud


async def test_a_section_shows_the_scans_rails_where_the_file_has_them(tmp_path):
    session, design, _path, (xyz, cls, *_rest), cloud = await scan_session(tmp_path)
    alignment = handlers._alignment_of(session.project, design)
    frame = lrs.frames(alignment, np.array([30.0]))
    origin, tangent = frame.origin[0], np.array([math.cos(frame.heading[0]), math.sin(frame.heading[0])])
    xyz = np.round(xyz, 4)  # as the file holds them
    along = (xyz[:, :2] - origin[:2]) @ tangent
    offset = (xyz[:, :2] - origin[:2]) @ np.array([-tangent[1], tangent[0]])
    near = (np.abs(along) <= 0.25) & (np.abs(offset) <= 25.0)
    reply, blobs = await call(session, "pointcloud.section", {"alignment_id": design, "station": 30.0})
    assert reply["count"] == reply["found"] == int(near.sum()) > 500 and reply["pending"] == 0
    order, wanted = np.argsort(blobs["points"][:, 0]), np.argsort(offset[near])
    assert np.abs(blobs["points"][order, 0] - offset[near][wanted]).max() < 5e-4
    heights = np.sort(blobs["points"][:, 1] + reply["datum"])
    assert np.abs(heights - np.sort(xyz[near, 2])).max() < 5e-4
    hidden = await ok(
        session, "pointcloud.section", {"alignment_id": design, "station": 30.0, "hidden_classes": [RAIL]}
    )
    assert reply["count"] - hidden["count"] == int((near & (cls == RAIL)).sum())
    few = await ok(session, "pointcloud.section", {"alignment_id": design, "station": 30.0, "limit": 100})
    assert few["count"] == 100 and few["found"] == reply["found"]
    await ok(session, "source.update", {"source_id": cloud["source_id"], "shown": False})
    gone = await ok(session, "pointcloud.section", {"alignment_id": design, "station": 30.0})
    assert gone["found"] == 0


async def test_a_pick_gives_a_point_of_the_file_with_its_own_coordinates(tmp_path):
    session, _design, _path, (xyz, cls, *_rest), _cloud = await scan_session(tmp_path, (3_000.0, -4_000.0))
    rail = xyz[(cls == RAIL) & (xyz[:, 2] > ORIGIN[2] + RAIL_TOP_Z - 1e-3)][17]
    eye = rail + np.array([2.0, -3.0, 25.0])
    params = {"origin": eye.tolist(), "direction": (rail - eye).tolist(), "aperture": 0.0005}
    point = (await ok(session, "pointcloud.pick", params))["point"]
    found = np.array([point["e"], point["n"], point["h"]])
    assert np.abs(xyz - found).max(axis=1).min() < 1e-4  # it is a point of the file
    assert np.linalg.norm(found - rail) < 0.03 and point["class_code"] == RAIL
    # a rail seen from below the ballast is behind it: the pick takes the nearest surface
    under = {"origin": (rail - [0, 0, 10.0]).tolist(), "direction": [0, 0, 1], "aperture": 0.01}
    assert (await ok(session, "pointcloud.pick", under))["point"]["h"] < ORIGIN[2] + 0.6
    sky = {"origin": eye.tolist(), "direction": [0, 0, 1.0]}
    assert (await ok(session, "pointcloud.pick", sky))["point"] is None


async def test_bad_values_are_refused_with_a_key(tmp_path):
    session, design, _path, _points, cloud = await scan_session(tmp_path, count=2_000)
    near = {"alignment_id": design, "station": 1.0}
    for method, params, key in (
        ("pointcloud.tiles", {"cloud_id": "nothing"}, "pointcloud.unknown"),
        ("pointcloud.tile", {"cloud_id": cloud["id"], "tile": -1}, "pointcloud.no_tile"),
        ("pointcloud.tile", {"cloud_id": cloud["id"], "tile": 0, "key": "x"}, "pointcloud.other_tiles"),
        ("pointcloud.section", {**near, "distance_m": 0.0}, "pointcloud.bad_value"),
        ("pointcloud.section", {**near, "station": math.nan}, "pointcloud.not_finite_value"),
        ("pointcloud.pick", {"origin": [0, 0, 0], "direction": [0, 0, 0]}, "pointcloud.not_finite_value"),
    ):  # fmt: skip
        assert (await refused(session, method, params)).key == key


def test_a_pick_takes_the_nearest_surface_and_there_the_point_nearest_to_the_ray():
    class Held:
        def __init__(self, xyz):
            self.xyz = np.asarray(xyz, dtype=np.float64)

        def bounds(self):
            return self.xyz.min(axis=0)[None], self.xyz.max(axis=0)[None]

        def read(self, _index):
            colour = np.zeros((len(self.xyz), 4), dtype=np.uint8)
            return store.TilePoints(self.xyz, colour, np.zeros(len(self.xyz), dtype=np.uint16))

    front = Held([[0.05, 0.0, -10.0], [0.02, 0.0, -10.02]])
    behind = Held([[0.0, 0.0, -30.0]])
    found = query.pick_point(
        [(behind, frozenset()), (front, frozenset())], (0, 0, 0), (0, 0, -2), aperture=0.01, reach=100
    )
    assert found.cloud == 1 and found.xyz == (0.02, 0.0, -10.02)


# --- a cloud of 20 million points --------------------------------------------------------------------------


@pytest.mark.slow
def test_20_million_points_are_imported_within_3_minutes_and_700_mb(tmp_path):
    """The import runs as a program of its own (`pointcloud_large.py`), which reads the memory of both of its
    processes: the one that asks, and the child that reads a large file."""
    million = 1_000_000
    classes = np.zeros(256, dtype=np.int64)

    def blocks():
        for i in range(20):
            part = station_scan(
                million, origin=(ORIGIN[0] + 50.0 * i, ORIGIN[1], ORIGIN[2]), length=50.0, seed=i
            )
            classes[:] += np.bincount(part[1], minlength=256)
            yield part

    path = tmp_path / "large.las"
    script = Path(__file__).parent / "pointcloud_large.py"
    try:
        assert write_las(path, blocks()) == 20 * million
        done = subprocess.run(
            [sys.executable, str(script), str(path), str(20 * million)],
            capture_output=True,
            text=True,
            timeout=900,
            check=False,
        )
    finally:
        path.unlink(missing_ok=True)
        shutil.rmtree(store.cache_root(), ignore_errors=True)
    assert done.returncode == 0, done.stdout + done.stderr
    found = json.loads(done.stdout.splitlines()[-1])
    print(found)
    assert found["classes"] == {str(code): int(classes[code]) for code in np.flatnonzero(classes)}
    assert found["first_s"] < 180.0 * timing_scale()
    assert found["second_s"] < 0.5 * found["first_s"]
    assert 100 < found["child_mb"] < 700 and found["parent_mb"] < 700
