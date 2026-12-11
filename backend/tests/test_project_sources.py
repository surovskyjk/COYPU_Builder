"""T-145, Part A2: the sources of a project file. The working store of imported files, file and
provider sources re-read on open, `available`, the source refusals and the size caps (ADR 0010, A2 decisions
1 to 8)."""

from __future__ import annotations

import asyncio
import hashlib
import os
import queue
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
from contextlib import closing
from dataclasses import replace
from http.server import ThreadingHTTPServer
from pathlib import Path

import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin
from websockets.asyncio.client import connect

from coypu_document import cache as provider_cache
from coypu_document import coypub, migrations
from coypu_document import store as project_store
from coypu_document.store import MARKER, ProjectStore, StoredFile
from coypu_io_gis import config, cuzk_atom
from coypu_io_gis.catalogue import INSTALLED
from coypu_io_gis.cuzk_atom import CuzkDataset
from coypu_io_gis.providers import copernicus as cop
from coypu_io_gis.sources import registry, runner
from coypu_io_gis.sources.runner import ReaderFailure, companions_beside
from coypu_io_gis.terrain import raster as raster_module
from coypu_io_gis.terrain import register_builtin_readers
from coypu_kernel.crs import ProjectCRS
from coypu_model.sources import (
    FileOrigin,
    ImportSettings,
    ObjectRecord,
    Reconciliation,
    SourceDataset,
    SourceKind,
)
from coypu_server import handlers
from coypu_server.app import serve, shutdown_store_work
from fixtures.synthetic.cuzk_service import (
    BBOX_QUERY,
    SHEET_BOXES,
    _file_gets,
    _laz_zip,
    _publish,
)
from fixtures.synthetic.cuzk_service import (
    Handler as AtomHandler,
)
from fixtures.synthetic.cuzk_service import (
    State as AtomState,
)
from fixtures.synthetic.project_samples import assert_same
from fixtures.synthetic.project_wire import (
    LAS_BOX,
    UNAVAILABLE,
    Client,
    _doc_file,
    _document,
    _kralupy,
    _snapshot,
    _source_dataset,
    _with_source,
    _write_las,
)
from fixtures.synthetic.terrain import sample_irregular
from test_provider_buildings import CLIP as BUILDINGS_CLIP
from test_provider_buildings import _place_four, buildings, gml_server  # noqa: F401 (the loopback stub)

PROVIDER_PARAMS = {
    "provider": "cuzk-dmr5g",
    "query": BBOX_QUERY,
    "kind": "terrain",
    "settings": {"horizontal_crs": "EPSG:5514", "vertical_crs": "EPSG:5705"},
}


@pytest.fixture
async def server():
    srv = await serve(host="127.0.0.1", port=0, allow_no_token=True)
    try:
        yield srv
    finally:
        srv.close()
        await srv.wait_closed()


@pytest.fixture
def server_url(server) -> str:
    return f"ws://127.0.0.1:{server.sockets[0].getsockname()[1]}"


@pytest.fixture(autouse=True)
def isolated_providers(monkeypatch, tmp_path):
    """A private provider cache, a user config that is not read, and no waiting between retries."""
    monkeypatch.setattr("coypu_document.locations.providers_cache_root", lambda: tmp_path / "provider-cache")
    monkeypatch.setattr(config, "config_path", lambda: tmp_path / "user-config" / "config.toml")
    monkeypatch.setattr(cuzk_atom, "_sleep", lambda seconds, token=None: None)
    monkeypatch.setattr(cop, "_sleep", lambda seconds, token=None: None)


@pytest.fixture
def atom():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), AtomHandler)
    httpd.state = AtomState()
    thread = threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
    thread.start()
    httpd.state.base = f"http://127.0.0.1:{httpd.server_address[1]}"
    try:
        yield httpd.state
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=5)


@pytest.fixture
def cuzk(atom, monkeypatch, tmp_path):
    """A local ČÚZK DMR 5G service of the sheets of the provider tests. The allow-list stays on."""
    monkeypatch.setattr(cuzk_atom, "ALLOWED_SCHEMES", ("http", "https"))
    monkeypatch.setattr(cuzk_atom, "ALLOWED_HOSTS", ("127.0.0.1", *cuzk_atom.ALLOWED_HOSTS))
    monkeypatch.setitem(cuzk_atom.SERVICE_FEEDS, CuzkDataset.DMR5G, atom.base + "/DMR5G.xml")
    monkeypatch.setitem(cuzk_atom.SERVICE_FEEDS, CuzkDataset.DMR4G, atom.base + "/DMR4G-TIFF.xml")
    work = tmp_path / "work"
    work.mkdir()
    atom.work = work
    _publish(atom, {code: _laz_zip(work, code, seed=number) for number, code in enumerate(SHEET_BOXES, 1)})
    return atom


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _stores(root: Path) -> list[Path]:
    return sorted(p for p in root.iterdir() if p.is_dir()) if root.exists() else []


def _rows(target: Path) -> list[tuple]:
    with closing(sqlite3.connect(target)) as conn:
        return conn.execute(
            "SELECT ordinal, name, companion_of, size FROM source_file ORDER BY source_id, ordinal"
        ).fetchall()


def _file_import(path: Path, *, name: str = "terrain", kind: str = "terrain", settings=None, **extra) -> dict:
    return {
        "paths": [str(path)],
        "kind": kind,
        "settings": {"horizontal_crs": "EPSG:5514", **(settings or {})},
        "name": name,
        **extra,
    }


def _write_jpg(path: Path) -> Path:
    profile = {"driver": "JPEG", "height": 64, "width": 64, "count": 3, "dtype": "uint8"}
    gradient = np.tile(np.arange(64, dtype=np.uint8) * 3, (3, 64, 1))
    with rasterio.MemoryFile() as mem:
        with mem.open(**profile) as ds:
            ds.write(gradient)
        with mem.open() as ds, rasterio.open(path, "w", **profile) as out:
            out.write(ds.read())
    return path


def _write_tif(path: Path, nodata: float | None = None, *, georeferenced: bool = True) -> Path:
    """A 40 by 40 metre grid in EPSG:5514. Without `georeferenced` it has no georeference of its own."""
    data = (100.0 + np.arange(40 * 40, dtype=np.float32).reshape(40, 40) * 0.1).astype(np.float32)
    if nodata is not None:
        data[:2, :2] = nodata
    options = {"transform": from_origin(-746900.0, -1024460.0, 1.0, 1.0), "crs": "EPSG:5514"}
    if not georeferenced:
        options = {}
    with rasterio.open(
        path, "w", driver="GTiff", height=40, width=40, count=1, dtype="float32", nodata=nodata, **options
    ) as out:
        out.write(data, 1)
    return path


def _world_file(x0: float, y0: float) -> str:
    """A world file of 1 m cells whose upper-left cell centre is (x0, y0)."""
    return f"1.0\n0.0\n0.0\n-1.0\n{x0}\n{y0}\n"


def _age(store: Path, seconds: float) -> None:
    """Make a store folder `seconds` old. A store made less than a minute ago is never cleaned up (fourth
    review, V3), so a test that expects a clean-up ages the store first."""
    when = time.time() - seconds
    os.utime(store, (when, when))


async def _first_tile(client: Client, kind: str) -> list[bytes]:
    """The bytes of the first level 0 tile of a kind, as the client receives them."""
    list_method, tile_method = (
        ("imagery.tiles", "imagery.tile") if kind == "imagery" else ("terrain.tiles", "terrain.tile")
    )
    listing = await client.ok("ls", list_method, {"level": 0})
    assert listing["tiles"], f"no {kind} tiles"
    info = listing["tiles"][0]
    reply, blobs = await client.call(
        "tl",
        tile_method,
        {"level": 0, "ix": info["ix"], "iy": info["iy"], "revision": listing["revision"]},
    )
    assert reply.type == "res", reply.error
    return [blobs[name].tobytes() for name in sorted(blobs)]


# --- the working store (criterion 9) ---------------------------------------------------------------------


async def test_a_file_import_copies_into_the_store(server_url, tmp_path, project_stores_in_tmp):
    folder = tmp_path / "terrain-inputs"
    folder.mkdir()
    las = _write_las(folder / "terrain.las", sample_irregular(LAS_BOX, 8.0, seed=3))
    original = las.read_bytes()
    target = tmp_path / "copied.coypub"
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("i", "import.run", _file_import(las))
        copies = list(project_stores_in_tmp.rglob("data.las"))
        assert len(copies) == 1 and copies[0].read_bytes() == original
        assert copies[0].parent.name == project_store.group_key([(_sha(original), ".las")])
        las.unlink()  # the user's original is gone; the file still saves from the store
        await client.ok("s", "project.save", {"path": str(target)})
    assert _rows(target) == [(0, "terrain.las", None, len(original))]
    assert coypub.read_document(target, readers=INSTALLED).sources[_source_id(target)].files[
        0
    ].sha256 == _sha(original)


def _source_id(target: Path) -> str:
    return next(iter(coypub.read_document(target, readers=INSTALLED).sources))


async def test_the_store_is_removed_when_the_project_is_replaced(server_url, tmp_path, project_stores_in_tmp):
    folder = tmp_path / "inputs"
    folder.mkdir()
    las = _write_las(folder / "terrain.las", sample_irregular(LAS_BOX, 8.0, seed=3))
    target = tmp_path / "replaced.coypub"
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("i", "import.run", _file_import(las))
        first = _stores(project_stores_in_tmp)
        assert len(first) == 1
        await client.ok("n", "project.new", {"crs": "EPSG:5514"})
        # project.new deletes the store it replaces, and the new project's own store holds its working copy
        await _until_stores(project_stores_in_tmp, 1)
        assert _stores(project_stores_in_tmp) != first
        await client.ok("i2", "import.run", _file_import(las))
        await client.ok("s", "project.save", {"path": str(target)})
        await client.ok("o", "project.open", {"path": str(target)})
        await _until_stores(project_stores_in_tmp, 1)  # the replaced project's store is deleted meanwhile
        second = _stores(project_stores_in_tmp)
        assert len(second) == 1 and second != first  # the opened project has a store of its own
    for _ in range(100):  # the server deletes the store when the connection ends, a moment after the client
        if not _stores(project_stores_in_tmp):
            break
        await asyncio.sleep(0.05)
    assert _stores(project_stores_in_tmp) == []  # the session's end deletes it


def test_every_reader_suffix_and_companion_is_in_the_allow_list():
    register_builtin_readers()
    for reader in registry.readers():
        for suffix in reader.suffixes:
            assert suffix.lower() in project_store.ALLOWED_SUFFIXES, (reader.format_id, suffix)
    for suffix in ("jgw", "jpgw", "jpegw", "wld", "pgw", "pngw", "tfw", "tifw"):
        assert f".{suffix}" in project_store.ALLOWED_SUFFIXES
    for image in ("jpg", "jpeg", "png", "tif", "tiff"):
        assert f".{image}.aux.xml" in project_store.ALLOWED_SUFFIXES
    assert project_store.member_suffix("ortho.JPG", "ortho.JPG", is_input=True) == ".jpg"
    assert project_store.member_suffix("ortho.jpg", "ortho.jgw", is_input=False) == ".jgw"
    assert project_store.member_suffix("ortho.jpg", "ortho.jpg.aux.xml", is_input=False) == ".jpg.aux.xml"
    assert project_store.member_suffix("ortho.jpg", "other.jgw", is_input=False) is None
    assert project_store.member_suffix("ortho.jpg", "ortho.exe", is_input=False) is None


@pytest.mark.parametrize(
    ("kind", "image", "world", "origin"),
    [
        ("imagery", "jpg", "jgw", (-746900.5, -1024436.5)),
        ("terrain", "tif", "tfw", (-746899.5, -1024459.5)),
    ],
    ids=["jpeg-with-world-file", "geotiff-with-world-file"],
)
async def test_a_companion_travels_beside_its_input_and_reopens_the_same(
    server_url, tmp_path, project_stores_in_tmp, kind, image, world, origin
):
    """A2 decision 1: a world file the reader reads beside its image is embedded as a companion row, so the
    source reopens with the same objects, GUIDs and pixels after the originals are deleted."""
    folder = tmp_path / "companions"
    folder.mkdir()
    if image == "jpg":
        picture = _write_jpg(folder / f"ortho.{image}")
    else:
        picture = _write_tif(folder / f"ortho.{image}", georeferenced=False)
    sidecar = folder / f"ortho.{world}"
    sidecar.write_text(_world_file(*origin), encoding="ascii")
    cover = _write_las(folder / "cover.las", sample_irregular(LAS_BOX, 8.0, seed=3))
    target = tmp_path / "companions.coypub"
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        if kind == "imagery":  # imagery is draped on terrain: a terrain source covers the picture
            await client.ok("c", "import.run", _file_import(cover, name="cover"))
        imported = await client.ok(
            "i", "import.run", _file_import(picture, kind=kind, name="ortho", settings={})
        )
        source_id = imported["source_id"]
        before = await client.ok("g0", "source.get", {"source_id": source_id})
        tiles_before = await _first_tile(client, kind)
        group = next(project_stores_in_tmp.rglob(f"data.{image}")).parent
        assert (group / f"data.{world}").is_file()  # the companion sits beside the copy, under the same stem
        await client.ok("s", "project.save", {"path": str(target)})
    ortho_rows = [(name, companion) for _ordinal, name, companion, _size in _rows(target) if "ortho" in name]
    assert ortho_rows == [(f"ortho.{image}", None), (f"ortho.{world}", 0)]
    picture.unlink()
    sidecar.unlink()
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        opened = await client.ok("o", "project.open", {"path": str(target)})
        assert opened["warnings"] == []
        after = await client.ok("g1", "source.get", {"source_id": source_id})
        assert after["objects"] == before["objects"]
        assert after["settings"] == before["settings"]
        assert await _first_tile(client, kind) == tiles_before


async def test_a_failed_copy_is_refused_with_its_cause_and_leaves_no_copy(
    server_url, tmp_path, project_stores_in_tmp, monkeypatch
):
    las = _write_las(tmp_path / "terrain.las", sample_irregular(LAS_BOX, 8.0, seed=3))

    def full_disk(path):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(project_store, "file_chunks", full_disk)
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        reply, _ = await client.call("i", "import.run", _file_import(las))
        assert (reply.type, reply.error.code) == ("err", "E_BAD_PARAMS")
        assert "could not copy 'terrain.las' into the project's working store: No space left on device" in (
            reply.error.message
        )
        assert await client.ok("l", "source.list") == {"sources": []}
    assert list(project_stores_in_tmp.rglob("data.*")) == []


async def test_a_refused_open_deletes_the_store_it_made(server_url, tmp_path, project_stores_in_tmp):
    garbage = tmp_path / "garbage.coypub"
    garbage.write_bytes(b"this is not a database\n" * 200)
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        before = _stores(project_stores_in_tmp)
        reply, _ = await client.call("o", "project.open", {"path": str(garbage)})
        assert (reply.type, reply.error.code) == ("err", "E_BAD_PARAMS")
        await _until_stores(project_stores_in_tmp, len(before))  # the refused open's store is deleted


async def test_a_store_that_cannot_be_deleted_does_not_fail_a_replacement(
    server_url, tmp_path, project_stores_in_tmp, monkeypatch
):
    """Windows keeps a file open by another program: the store is then left for a later clean-up."""
    las = _write_las(tmp_path / "terrain.las", sample_irregular(LAS_BOX, 8.0, seed=3))
    target = tmp_path / "kept.coypub"

    def locked(path, *args, **kwargs):
        raise OSError(32, "The process cannot access the file because it is being used by another process")

    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("i", "import.run", _file_import(las))
        await client.ok("s", "project.save", {"path": str(target)})
        real_remove = project_store._remove_tree
        monkeypatch.setattr(project_store, "_remove_tree", locked)
        await client.ok("n", "project.new", {})
        opened = await client.ok("o", "project.open", {"path": str(target)})
        assert opened["name"] == "kept"
        assert await client.ok("n2", "project.new", {})
    monkeypatch.setattr(project_store, "_remove_tree", real_remove)  # the lock is over
    project_store.drain_deletions(10)
    for trash in project_stores_in_tmp.glob(".trash-*"):  # left by the locked deletions above
        shutil.rmtree(trash)


def test_an_unlocked_store_is_removed_at_start_up_and_a_store_held_by_a_live_backend_is_kept(
    project_stores_in_tmp, monkeypatch
):
    """Re-review item 3: the lock decides. A store nobody holds is handed to the deletion at once, whatever
    its
    marker says, and a store this process holds is not. The decision is recorded rather than carried out,
    so the
    result does not depend on whether Windows lets a locked file be deleted."""
    now = time.time()
    unlocked = project_stores_in_tmp / ("0" * 32)
    held = project_stores_in_tmp / ("1" * 32)
    for folder in (unlocked, held):
        (folder / "files").mkdir(parents=True)
        marker = folder / "marker"
        marker.touch()
        os.utime(marker, (now, now))
    dropped: list[Path] = []
    monkeypatch.setattr(project_store, "drop_folder", dropped.append)
    _state, fd = project_store.take_lock(held)  # creates the lock file, so the folder is aged after it
    assert _state == project_store.FREE
    for folder in (unlocked, held):
        _age(folder, 120)
    try:
        project_store.remove_stale()
        assert dropped == [unlocked]
    finally:
        project_store.release_lock(fd)


def test_a_working_copy_that_changed_refuses_the_save(tmp_path, project_stores_in_tmp):
    """The store's copy is checked against its hash as the save streams it (A2 decision 4)."""
    store = ProjectStore.create()
    source = tmp_path / "terrain.las"
    source.write_bytes(b"x" * 4096)
    staged = store.stage([source], lambda path: ())
    file = staged.files[0]
    file.path.write_bytes(b"y" * 4096)  # the same size, other bytes
    document = _document_with(file)
    with pytest.raises(coypub.ProjectFileError, match="changed in the working store since it was imported"):
        coypub.write_document(tmp_path / "changed.coypub", document)
    store.discard()


# --- refusals and caps (criterion 6) ---------------------------------------------------------------------


def _document_with(first: StoredFile, *, extra: tuple[StoredFile, ...] = ()) -> coypub.ProjectDocument:
    """A project with one file source: `first` is its input, `extra` its companions."""
    files = (first, *extra)
    origin = FileOrigin(paths=(files[0].name,), sha256=(files[0].sha256,))
    dataset = SourceDataset(
        id="s1",
        kind=SourceKind.TERRAIN,
        name="terrain",
        format_id="las",
        origin=origin,
        settings=ImportSettings(horizontal_crs="EPSG:5514"),
        declared_crs="EPSG:5514",
        effective_crs="EPSG:5514",
        transformation="none",
        transformation_accuracy_m=None,
        licence="CC0",
        attribution="test",
        imported_at="2026-12-01T00:00:00+00:00",
        tool_version="0.1.0",
        objects=(ObjectRecord("k1", "o1", "h1"),),
    )
    base = coypub.ProjectDocument(
        project_id="p-2",
        name="sample",
        created_at="2026-12-01T00:00:00+00:00",
        saved_at=None,
        crs=ProjectCRS("EPSG:5514"),
        base_point=None,
        alignments={},
        runs={},
        trainsets={},
        stops=(),
        sources={"s1": coypub.StoredSource(dataset, (), None, files)},
    )
    return base


async def test_a_source_file_whose_bytes_do_not_match_is_refused(server_url, tmp_path, project_stores_in_tmp):
    las = _write_las(tmp_path / "terrain.las", sample_irregular(LAS_BOX, 8.0, seed=3))
    target = tmp_path / "bytes.coypub"
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("i", "import.run", _file_import(las))
        await client.ok("s", "project.save", {"path": str(target)})
    with closing(sqlite3.connect(target)) as conn:  # schema 2 keeps the bytes in `file_body` (T-166 B2)
        (data,) = conn.execute("SELECT data FROM file_body").fetchone()
        flipped = bytes([data[0] ^ 0xFF]) + data[1:]
        conn.execute("UPDATE file_body SET data = ?", (flipped,))  # same size, other bytes, a sound file
        conn.commit()
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        reply, _ = await client.call("o", "project.open", {"path": str(target)})
        assert (reply.type, reply.error.code) == ("err", "E_BAD_PARAMS")
        assert "is damaged in table 'source_file': the stored bytes of file 1 do not match its SHA-256" in (
            reply.error.message
        )
        assert (await client.call("n", "project.new", {}))[0].type == "res"


async def test_a_source_file_row_that_disagrees_with_its_origin_is_refused(
    server_url, tmp_path, project_stores_in_tmp
):
    las = _write_las(tmp_path / "terrain.las", sample_irregular(LAS_BOX, 8.0, seed=3))
    target = tmp_path / "origin.coypub"
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("i", "import.run", _file_import(las))
        await client.ok("s", "project.save", {"path": str(target)})
    with closing(sqlite3.connect(target)) as conn:
        conn.execute("UPDATE source_file SET sha256 = ?", ("0" * 64,))
        conn.commit()
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        reply, _ = await client.call("o", "project.open", {"path": str(target)})
        assert (reply.type, reply.error.code) == ("err", "E_BAD_PARAMS")
        assert "is damaged in table 'source_file': the files do not match the source's origin" in (
            reply.error.message
        )


async def test_a_source_with_too_many_files_is_refused(server_url, tmp_path, project_stores_in_tmp):
    las, prj = tmp_path / "payload.las", tmp_path / "payload.prj"
    las.write_bytes(b"las")
    prj.write_bytes(b"prj")
    input_file = StoredFile("terrain.las", _sha(b"las"), 3, None, las)
    companions = tuple(StoredFile("terrain.prj", _sha(b"prj"), 3, 0, prj) for _ in range(1000))
    target = tmp_path / "many.coypub"
    coypub.write_document(target, _document_with(input_file, extra=companions))
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        reply, _ = await client.call("o", "project.open", {"path": str(target)})
        assert (reply.type, reply.error.code) == ("err", "E_BAD_PARAMS")
        assert "is damaged in table 'source_file': a source holds more than 1000 files; refused" in (
            reply.error.message
        )


async def test_a_source_over_the_byte_cap_is_refused(
    server_url, tmp_path, project_stores_in_tmp, monkeypatch
):
    payload = tmp_path / "payload.las"
    payload.write_bytes(b"x" * 64)
    row = StoredFile("terrain.las", _sha(payload.read_bytes()), 64, None, payload)
    target = tmp_path / "heavy.coypub"
    coypub.write_document(target, _document_with(row))
    monkeypatch.setattr(project_store, "MAX_SOURCE_BYTES", 32)
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        reply, _ = await client.call("o", "project.open", {"path": str(target)})
        assert (reply.type, reply.error.code) == ("err", "E_BAD_PARAMS")
        assert "holds more than 4 GiB of embedded bytes; refused" in reply.error.message


async def test_a_file_over_the_embedding_limit_fails_the_save_and_names_it(
    server_url, tmp_path, project_stores_in_tmp, monkeypatch
):
    las = _write_las(tmp_path / "terrain.las", sample_irregular(LAS_BOX, 8.0, seed=3))
    monkeypatch.setattr(project_store, "MAX_EMBEDDED_BYTES", 100)
    target = tmp_path / "limit.coypub"
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("i", "import.run", _file_import(las))
        before = await client.ok("g", "project.get")
        reply, _ = await client.call("s", "project.save", {"path": str(target)})
        assert (reply.type, reply.error.code) == ("err", "E_BAD_PARAMS")
        assert reply.error.message.startswith(
            "could not save: 'terrain.las' is larger than a project file can hold ("
        )
        assert await client.ok("g2", "project.get") == before
        assert not target.exists()


async def test_a_plain_save_of_a_file_source_writes_the_same_file_twice(
    server_url, tmp_path, project_stores_in_tmp
):
    """Saving to the stored path rewrites the file from the store; the rows keep the same names and bytes."""
    las = _write_las(tmp_path / "terrain.las", sample_irregular(LAS_BOX, 8.0, seed=3))
    target = tmp_path / "again.coypub"
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("i", "import.run", _file_import(las))
        await client.ok("s", "project.save", {"path": str(target)})
        first = _rows(target)
        await client.ok("s2", "project.save")
    assert _rows(target) == first


# --- migrations on disk (A2 decision 5) -----------------------------------------------------------------


def test_an_older_file_is_upgraded_in_a_copy_that_is_removed(tmp_path, monkeypatch, project_stores_in_tmp):
    target = tmp_path / "older.coypub"
    coypub.write_document(target, _plain_document())
    monkeypatch.setitem(migrations.MIGRATIONS, 2, lambda conn: None)
    monkeypatch.setattr(migrations, "CURRENT_SCHEMA_VERSION", 3)
    store = ProjectStore.create()
    coypub.read_document(target, store, readers=INSTALLED)
    assert list(store.root.glob("migrate-*")) == []  # the copy was deleted when the read ended
    store.discard()


def _plain_document() -> coypub.ProjectDocument:
    return coypub.ProjectDocument(
        project_id="p-3",
        name="plain",
        created_at="2026-12-01T00:00:00+00:00",
        saved_at=None,
        crs=None,
        base_point=None,
        alignments={},
        runs={},
        trainsets={},
        stops=(),
        sources={},
    )


# --- provider sources on open (criterion 4) -------------------------------------------------------------


async def test_a_provider_source_reopens_from_its_cache(server_url, cuzk, tmp_path):
    target = tmp_path / "provider.coypub"
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        imported = await client.ok("i", "import.run", PROVIDER_PARAMS)
        downloads = len(_file_gets(cuzk))
        await client.ok("s", "project.save", {"path": str(target)})
        await client.ok("n", "project.new", {})
        opened = await client.ok("o", "project.open", {"path": str(target)})
        assert opened["warnings"] == []
        listed = await client.ok("l", "source.list")
        assert [s["available"] for s in listed["sources"]] == [True]
        assert len(_file_gets(cuzk)) == downloads  # the cache held the sheets: nothing was downloaded again
        tiles = await client.ok("t", "terrain.tiles", {"level": 0})
        assert tiles["tiles"] and tiles["source_ids"] == [imported["source_id"]]


async def test_a_provider_source_reopens_by_downloading_when_the_cache_is_gone(server_url, cuzk, tmp_path):
    target = tmp_path / "gone.coypub"
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        imported = await client.ok("i", "import.run", PROVIDER_PARAMS)
        before = await client.ok("g0", "source.get", {"source_id": imported["source_id"]})
        downloads = len(_file_gets(cuzk))
        await client.ok("s", "project.save", {"path": str(target)})
        shutil.rmtree(provider_cache.provider_cache_dir("cuzk-dmr5g"))
        await client.ok("n", "project.new", {})
        opened = await client.ok("o", "project.open", {"path": str(target)})
        assert opened["warnings"] == []
        assert len(_file_gets(cuzk)) == downloads + 2  # the two sheets came again, from the service
        after = await client.ok("g1", "source.get", {"source_id": imported["source_id"]})
        assert after["objects"] == before["objects"]  # the same keys, so the same GUIDs


def _reads_one_more_object(monkeypatch, name: str, kind_index: int, kind: SourceKind) -> None:
    """The open re-reads a source of `kind` and finds one object more than it held (round 2, item 2): the
    reconciliation says so, and the open warns as it does for every source that reads differently."""
    original = getattr(handlers, name)

    def reading(*args, **kwargs):
        outcome = original(*args, **kwargs)
        if args[kind_index] is kind:
            recon = outcome.reconciliation
            more = Reconciliation(
                added=("extra",), changed=(), unchanged=(), removed=(), objects=recon.objects
            )
            outcome = replace(outcome, reconciliation=more)
        return outcome

    monkeypatch.setattr(handlers, name, reading)


async def test_a_terrain_source_that_reads_differently_on_open_warns_and_keeps_no_change_report(
    server_url, tmp_path, monkeypatch
):
    monkeypatch.setattr(handlers, "stored_payloads", lambda *args, **kwargs: (None, None))  # T-181: re-read
    target = tmp_path / "terrain.coypub"
    las = _write_las(tmp_path / "terrain.las", sample_irregular(LAS_BOX, 8.0, seed=3))
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        imported = await client.ok("i", "import.run", _file_import(las))
        await client.ok("s", "project.save", {"path": str(target)})
        await client.ok("n", "project.new", {})
        _reads_one_more_object(monkeypatch, "run_import", 1, SourceKind.TERRAIN)
        opened = await client.ok("o", "project.open", {"path": str(target)})
        assert any(
            "the reader now reads 1 objects differently than when it was imported" in text
            for text in opened["warnings"]
        ), opened["warnings"]
        assert not any("was read differently by this version" in text for text in opened["warnings"])
        assert opened["dirty"] is False
        changes = await client.ok("c", "source.changes", {"source_id": imported["source_id"]})
        assert changes["changes"] is None


async def test_a_provider_source_that_reads_differently_on_open_warns_and_keeps_no_change_report(
    server_url, cuzk, tmp_path, monkeypatch
):
    target = tmp_path / "provider.coypub"
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        imported = await client.ok("i", "import.run", PROVIDER_PARAMS)
        await client.ok("s", "project.save", {"path": str(target)})
        await client.ok("n", "project.new", {})
        _reads_one_more_object(monkeypatch, "run_provider_import", 2, SourceKind.TERRAIN)
        opened = await client.ok("o", "project.open", {"path": str(target)})
        assert any(
            "the reader now reads 1 objects differently than when it was imported" in text
            for text in opened["warnings"]
        ), opened["warnings"]
        assert opened["dirty"] is False
        changes = await client.ok("c", "source.changes", {"source_id": imported["source_id"]})
        assert changes["changes"] is None


async def test_a_buildings_provider_source_that_reads_differently_on_open_keeps_no_change_report(
    server_url,
    buildings,  # noqa: F811 (the loopback stub fixture imported above)
    tmp_path,
    monkeypatch,
):
    """A context kind from a provider is not a context file: its open re-read warns and keeps no change
    report, and the project is not made unsaved (round 3, finding 3). The stub is the loopback ČÚZK
    buildings service of test_provider_buildings: no network. The buildings provider is a snapshot (T-156
    A2), so its open reads the embedded bodies through `run_snapshot_import`, the read patched here."""
    monkeypatch.setattr(handlers, "stored_payloads", lambda *args, **kwargs: (None, None))  # T-181: re-read
    target = tmp_path / "buildings-provider.coypub"
    _place_four(buildings)
    params = {
        "provider": "cuzk-buildings",
        "query": BUILDINGS_CLIP,
        "kind": "buildings",
        "settings": {"horizontal_crs": "EPSG:5514"},
    }
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        imported = await client.ok("i", "import.run", params)
        await client.ok("s", "project.save", {"path": str(target)})
        await client.ok("n", "project.new", {})
        _reads_one_more_object(monkeypatch, "run_snapshot_import", 2, SourceKind.BUILDINGS)
        opened = await client.ok("o", "project.open", {"path": str(target)})
        assert any(
            "the reader now reads 1 objects differently than when it was imported" in text
            for text in opened["warnings"]
        ), opened["warnings"]
        assert opened["dirty"] is False
        changes = await client.ok("c", "source.changes", {"source_id": imported["source_id"]})
        assert changes["changes"] is None


async def test_an_unreachable_provider_source_opens_unavailable_and_is_kept(server_url, cuzk, tmp_path):
    target = tmp_path / "unreachable.coypub"
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        imported = await client.ok("i", "import.run", PROVIDER_PARAMS)
        before = await client.ok("g0", "source.get", {"source_id": imported["source_id"]})
        await client.ok("s", "project.save", {"path": str(target)})
        await client.ok("n", "project.new", {})
        route = cuzk.routes.pop("/DMR5G.xml")  # the service cannot answer, and the cache is gone
        shutil.rmtree(provider_cache.provider_cache_dir("cuzk-dmr5g"))
        opened = await client.ok("o", "project.open", {"path": str(target)})
        name = before["name"]
        assert len(opened["warnings"]) == 1
        assert opened["warnings"][0].startswith(f"'{name}' is not available: ")
        listed = await client.ok("l", "source.list")
        assert [s["available"] for s in listed["sources"]] == [False]
        tiles = await client.ok("t", "terrain.tiles", {"level": 0})
        assert tiles["tiles"] == [] and tiles["source_ids"] == []
        kept = await client.ok("sg", "source.get", {"source_id": imported["source_id"]})
        assert kept["objects"] == before["objects"]
        await client.ok("s2", "project.save")  # the record is kept on the next save
        cuzk.routes["/DMR5G.xml"] = route
        reopened = await client.ok("o2", "project.open", {"path": str(target)})
        assert reopened["warnings"] == []
        listed = await client.ok("l2", "source.list")
        assert [s["available"] for s in listed["sources"]] == [True]
        again = await client.ok("g2", "source.get", {"source_id": imported["source_id"]})
        assert again["objects"] == before["objects"]
        assert again["warnings"] == before["warnings"]


# --- privacy (A2 decision 7) ----------------------------------------------------------------------------


async def test_the_project_file_names_no_folder_on_the_disk(server_url, tmp_path, project_stores_in_tmp):
    folder = tmp_path / "private-folder-7f3a9c"
    folder.mkdir()
    las = _write_las(folder / "terrain.las", sample_irregular(LAS_BOX, 8.0, seed=3))
    target = tmp_path / "private.coypub"
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("i", "import.run", _file_import(las))
        await client.ok("s", "project.save", {"path": str(target)})
    data = target.read_bytes()
    assert b"terrain.las" in data  # the name is kept
    for needle in (folder.name, str(tmp_path), str(project_stores_in_tmp)):
        assert needle.encode("utf-8") not in data, needle
        assert needle.encode("utf-16-le") not in data, needle


# --- the round trip with sources (criterion 3) -----------------------------------------------------------


async def _sources_snapshot(client: Client, source_ids: list[str]) -> dict:
    listed = await client.ok("sl", "source.list")
    records = {}
    for source_id in source_ids:
        record = await client.ok("sg", "source.get", {"source_id": source_id})
        record["origin"].pop("paths", None)  # the names the file keeps; the session keeps the full paths
        records[source_id] = record
    return {"list": listed, "records": records}


async def _profile(client: Client, alignment_id: str) -> tuple[dict, dict[str, bytes]]:
    """The ground profile at 10 m. Its `terrain_revision` counts this session's caches, not project
    content, so it is left out of the comparison."""
    reply, blobs = await client.call(
        "gp", "alignment.ground_profile", {"alignment_id": alignment_id, "spacing_m": 10.0}
    )
    assert reply.type == "res", reply.error
    result = {key: value for key, value in reply.result.items() if key != "terrain_revision"}
    return result, {name: blob.tobytes() for name, blob in blobs.items()}


async def _terrain_snapshot(client: Client, levels: tuple[int, ...]) -> dict:
    snapshot = {}
    for level in levels:
        listing = await client.ok("tl", "terrain.tiles", {"level": level})
        tiles = {}
        for info in listing["tiles"]:
            reply, blobs = await client.call(
                "tt",
                "terrain.tile",
                {"level": level, "ix": info["ix"], "iy": info["iy"], "revision": listing["revision"]},
            )
            assert reply.type == "res", reply.error
            tiles[(info["ix"], info["iy"])] = [blobs[name].tobytes() for name in sorted(blobs)]
        snapshot[level] = tiles
    return snapshot


async def test_project_round_trip_with_sources_over_the_wire(server_url, tmp_path, project_stores_in_tmp):
    folder = tmp_path / "round-trip"
    folder.mkdir()
    las_a = _write_las(folder / "terrain_a.las", sample_irregular(LAS_BOX, 8.0, seed=3))
    las_b = _write_las(folder / "surface.las", sample_irregular(LAS_BOX, 9.0, seed=5))
    grid = _write_tif(folder / "grid.tif", nodata=-9999.3)
    target = tmp_path / "round-trip.coypub"
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        kralupy = await _kralupy(client, profile_idealised=True)
        alignment_id = kralupy["alignments"][0]["alignment_id"]
        run_ids = [run["run_id"] for run in kralupy["runs"]]
        trainset = await client.ok("tr", "trainset.create", {"spec_key": "generic_bemu", "units": 1})
        trainset_ids = [trainset["trainset_id"]]
        imported = [
            await client.ok(
                "a",
                "import.run",
                _file_import(
                    las_a,
                    name="Terrain A",
                    attribution="© Test terrain",
                    licence="CC BY 4.0",
                ),
            ),
            await client.ok(
                "b",
                "import.run",
                _file_import(las_b, name="Surface", settings={"surface_model": True}),
            ),
            await client.ok(
                "c",
                "import.run",
                _file_import(grid, name="Grid", settings={"nodata": -9999.3}),
            ),
        ]
        source_ids = [source["source_id"] for source in imported]
        before = {
            "project": await _snapshot(client, alignment_id, run_ids, trainset_ids),
            "sources": await _sources_snapshot(client, source_ids),
            "terrain": await _terrain_snapshot(client, (0, 2)),
        }
        before["profile"] = await _profile(client, alignment_id)
        assert before["sources"]["records"][source_ids[0]]["attribution"] == "© Test terrain"
        assert before["sources"]["records"][source_ids[1]]["settings"]["surface_model"] is True
        await client.ok("s", "project.save", {"path": str(target)})
        for path in (
            las_a,
            las_b,
            grid,
        ):  # the originals are gone before the file reopens (review decision 13)
            path.unlink()
        await client.ok("n", "project.new", {})
        opened = await client.ok("o", "project.open", {"path": str(target)})
        assert opened["warnings"] == []
        after = {
            "project": await _snapshot(client, alignment_id, run_ids, trainset_ids),
            "sources": await _sources_snapshot(client, source_ids),
            "terrain": await _terrain_snapshot(client, (0, 2)),
        }
        after["profile"] = await _profile(client, alignment_id)
    assert_same(after, before)
    assert len(_rows(target)) == 3  # one embedded file per import: the LAS, the LAS and the GeoTIFF
    assert not any("is not available" in w for w in opened["warnings"])


# --- the saved file's warnings (A2 decision 6) ----------------------------------------------------------


async def test_warnings_of_an_open_are_not_saved_and_do_not_pile_up(server_url, tmp_path):
    notice = UNAVAILABLE.format(name="terrain")
    target = _doc_file(tmp_path, "piling.coypub", **_with_source(FileOrigin(("a.las",), ("0" * 64,))))
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        for number in range(2):
            opened = await client.ok(f"o{number}", "project.open", {"path": str(target)})
            assert opened["warnings"] == [notice]
            await client.ok(f"s{number}", "project.save", {"path": str(target)})
            record = await client.ok(f"g{number}", "source.get", {"source_id": "s1"})
            assert record["warnings"] == [notice]
    assert coypub.read_document(target, readers=INSTALLED).sources["s1"].warnings == ()


@pytest.mark.parametrize("name", ["..\\x.las", "../x.las", ".hidden.las", "a:b.las", ""])
async def test_a_stored_file_name_that_is_not_one_component_is_refused(
    server_url, tmp_path, project_stores_in_tmp, name
):
    """A file name read from a project file names a file in a temporary folder on open, so it must be one
    component: a separator, a drive, a hidden or an empty name is refused before any reader sees it."""
    payload = tmp_path / "payload.las"
    payload.write_bytes(b"las")
    row = StoredFile(name, _sha(b"las"), 3, None, payload)
    target = tmp_path / f"name-{len(name)}.coypub"
    coypub.write_document(target, _document_with(row))
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        reply, _ = await client.call("o", "project.open", {"path": str(target)})
        assert (reply.type, reply.error.code) == ("err", "E_BAD_PARAMS")
        assert "is damaged in table 'source_file': a file name is not usable" in reply.error.message


# --- review decisions 1 to 13 (T-145, A2) ----------------------------------------------------------------


async def _until_stores(root: Path, count: int) -> None:
    """The stores are deleted on a worker thread that nothing waits for, so wait until `count` remain."""
    for _ in range(200):
        if len(_stores(root)) == count:
            return
        await asyncio.sleep(0.05)
    assert len(_stores(root)) == count, _stores(root)


async def _until_copies(root: Path, name: str, count: int) -> list[Path]:
    """Wait until `count` working copies called `name` remain (deletions run on a worker thread)."""
    copies: list[Path] = []
    for _ in range(200):
        copies = list(root.rglob(name))
        if len(copies) == count:
            return copies
        await asyncio.sleep(0.05)
    raise AssertionError(f"{len(copies)} copies of {name}, expected {count}")


def _source_document(
    files: tuple[StoredFile, ...], *, inputs: int = 1, format_id: str = "las", name: str = "terrain"
) -> coypub.ProjectDocument:
    """A project with one file source: the first `inputs` files are its inputs, the rest its companions."""
    origin = FileOrigin(
        paths=tuple(f.name for f in files[:inputs]), sha256=tuple(f.sha256 for f in files[:inputs])
    )
    dataset = SourceDataset(
        id="s1",
        kind=SourceKind.TERRAIN,
        name=name,
        format_id=format_id,
        origin=origin,
        settings=ImportSettings(horizontal_crs="EPSG:5514"),
        declared_crs="EPSG:5514",
        effective_crs="EPSG:5514",
        transformation="none",
        transformation_accuracy_m=None,
        licence="CC0",
        attribution="test",
        imported_at="2026-12-01T00:00:00+00:00",
        tool_version="0.1.0",
        objects=(ObjectRecord("k1", "o1", "h1"),),
    )
    return _document(sources={"s1": coypub.StoredSource(dataset, (), None, files)})


async def test_two_identical_files_in_one_source_reopen_as_two_objects(
    server_url, tmp_path, project_stores_in_tmp
):
    """Review decision 1: two inputs that share one copy are not given twice on open."""
    folder = tmp_path / "twins"
    folder.mkdir()
    first = _write_las(folder / "a.las", sample_irregular(LAS_BOX, 8.0, seed=3))
    second = folder / "b.las"
    shutil.copyfile(first, second)
    target = tmp_path / "twins.coypub"
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        imported = await client.ok(
            "i",
            "import.run",
            {
                "paths": [str(first), str(second)],
                "kind": "terrain",
                "settings": {"horizontal_crs": "EPSG:5514"},
                "name": "twins",
            },
        )
        source_id = imported["source_id"]
        before = await client.ok("g0", "source.get", {"source_id": source_id})
        assert len(before["objects"]) == 2
        await client.ok("s", "project.save", {"path": str(target)})
        first.unlink()
        second.unlink()
        await client.ok("n", "project.new", {})
        opened = await client.ok("o", "project.open", {"path": str(target)})
        assert opened["warnings"] == []
        listed = await client.ok("l", "source.list")
        assert [s["available"] for s in listed["sources"]] == [True]
        after = await client.ok("g1", "source.get", {"source_id": source_id})
        assert after["objects"] == before["objects"] and len(after["objects"]) == 2


async def test_a_tif_and_its_byte_identical_tiff_copy_are_two_groups(
    server_url, tmp_path, project_stores_in_tmp
):
    """Review decision 2: the stored extension is part of the group.

    So `.tif` and `.tiff` keep their names."""
    folder = tmp_path / "grids"
    folder.mkdir()
    tif = _write_tif(folder / "grid.tif")
    tiff = folder / "grid_copy.tiff"
    shutil.copyfile(tif, tiff)
    target = tmp_path / "grids.coypub"
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        first = await client.ok("a", "import.run", _file_import(tif, name="grid"))
        second = await client.ok("b", "import.run", _file_import(tiff, name="grid copy"))
        assert len(list(project_stores_in_tmp.rglob("data.tif"))) == 1
        assert len(list(project_stores_in_tmp.rglob("data.tiff"))) == 1
        await client.ok("s", "project.save", {"path": str(target)})
        tif.unlink()
        tiff.unlink()
        await client.ok("n", "project.new", {})
        opened = await client.ok("o", "project.open", {"path": str(target)})
        assert opened["warnings"] == []
        for source in (first, second):
            record = await client.ok("g", "source.get", {"source_id": source["source_id"]})
            assert record["objects"]


async def test_a_file_imported_twice_is_stored_once(server_url, tmp_path, project_stores_in_tmp):
    las = _write_las(tmp_path / "once.las", sample_irregular(LAS_BOX, 8.0, seed=3))
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("a", "import.run", _file_import(las, name="first"))
        await client.ok("b", "import.run", _file_import(las, name="second"))
    assert len(list(project_stores_in_tmp.rglob("data.las"))) == 1


def test_the_file_caps_are_checked_at_1000_and_1001(tmp_path):
    """Review decision 3: 1000 files of a source are within the cap, and 1001 are over it."""
    within = tuple(StoredFile(f"f{n}.las", "0" * 64, 1) for n in range(1000))
    assert project_store.oversize("terrain", within) is None
    over = (*within, StoredFile("extra.las", "0" * 64, 1))
    assert project_store.oversize("terrain", over) == (
        "'terrain' is larger than a project file can hold (1000 files)"
    )
    big = (StoredFile("big.las", "0" * 64, project_store.MAX_EMBEDDED_BYTES + 1),)
    assert project_store.oversize("terrain", big).startswith(
        "'big.las' is larger than a project file can hold ("
    )
    too_many_bytes = tuple(StoredFile(f"b{n}.las", "0" * 64, 1_000_000_000) for n in range(5))
    assert project_store.oversize("terrain", too_many_bytes) == (
        "'terrain' is larger than a project file can hold (4 GiB)"
    )


async def test_a_source_of_1001_files_imports_with_a_warning_and_will_not_save(
    server_url, tmp_path, project_stores_in_tmp, monkeypatch
):
    """Review decision 3 on import and save. The cap is patched to 3 files (re-review item 5), so the test
    takes
    a moment: 3 files import without a warning and save; 4 import with one, and the save is refused."""
    monkeypatch.setattr(project_store, "MAX_FILES_PER_SOURCE", 3)
    folder = tmp_path / "many"
    folder.mkdir()
    template = _write_las(folder / "template.las", sample_irregular(LAS_BOX, 8.0, seed=3))

    def copies(count: int) -> list[str]:
        paths = []
        for number in range(count):
            path = folder / f"part{number:04d}.las"
            shutil.copyfile(template, path)
            paths.append(str(path))
        return paths

    settings = {"horizontal_crs": "EPSG:5514"}
    within = tmp_path / "within.coypub"
    target = tmp_path / "many.coypub"
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        imported = await client.ok(
            "i", "import.run", {"paths": copies(3), "kind": "terrain", "settings": settings}
        )
        assert imported["warnings"] == []
        await client.ok("s", "project.save", {"path": str(within)})
        assert within.is_file()
        await client.new_project()
        imported = await client.ok(
            "i2", "import.run", {"paths": copies(4), "kind": "terrain", "settings": settings}
        )
        assert imported["warnings"] == [
            "'many' is larger than a project file can hold (3 files), so the project cannot be saved with it"
        ]
        reply, _ = await client.call("s2", "project.save", {"path": str(target)})
        assert (reply.type, reply.error.code) == ("err", "E_BAD_PARAMS")
        assert (
            reply.error.message == "could not save: 'many' is larger than a project file can hold (3 files)"
        )
    assert not target.exists()


async def test_a_file_of_1000_and_of_1001_files_is_read_or_refused_on_open(
    server_url, tmp_path, project_stores_in_tmp
):
    payload = tmp_path / "tiny.bin"
    payload.write_bytes(b"las")
    digest = _sha(b"las")
    rows = tuple(StoredFile(f"part{number}.las", digest, 3, None, payload) for number in range(1000))
    within = tmp_path / "within.coypub"
    coypub.write_document(within, _source_document(rows, inputs=1000))
    over = tmp_path / "over.coypub"
    coypub.write_document(
        over, _source_document((*rows, StoredFile("extra.las", digest, 3, None, payload)), inputs=1001)
    )
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        opened, _ = await client.call("o1", "project.open", {"path": str(within)})
        assert opened.type == "res", opened.error  # the readers fail on these bytes: unavailable, not refused
        refused, _ = await client.call("o2", "project.open", {"path": str(over)})
        assert (refused.type, refused.error.code) == ("err", "E_BAD_PARAMS")
        assert "a source holds more than 1000 files; refused" in refused.error.message


async def test_a_file_with_more_than_256_sources_is_refused(server_url, tmp_path, monkeypatch):
    """Re-review item 3: the writer refuses 257 sources, so the file is written with the cap raised, as a
    crafted
    file would be, and the open refuses it."""
    origin = FileOrigin(paths=("a.las",), sha256=("0" * 64,))
    sources = {f"s{n}": coypub.StoredSource(replace(_source_dataset(origin), id=f"s{n}")) for n in range(257)}
    target = tmp_path / "many_sources.coypub"
    monkeypatch.setattr(coypub, "MAX_SOURCES", 300)
    coypub.write_document(target, _document(sources=sources))
    monkeypatch.setattr(coypub, "MAX_SOURCES", 256)
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        reply, _ = await client.call("o", "project.open", {"path": str(target)})
        assert (reply.type, reply.error.code) == ("err", "E_BAD_PARAMS")
        assert "is damaged in table 'source_dataset': a project file holds at most 256 sources" in (
            reply.error.message
        )


async def test_the_caps_are_checked_before_any_row_is_read(server_url, tmp_path):
    """Review decision 12: too many rows are refused on the count, before any row's metadata is read."""
    payload = tmp_path / "payload.las"
    payload.write_bytes(b"las")
    target = tmp_path / "counted.coypub"
    row = StoredFile("terrain.las", _sha(b"las"), 3, None, payload)
    coypub.write_document(target, _source_document((row,)))
    with closing(sqlite3.connect(target)) as conn:
        conn.executemany(  # schema 2 rows (T-166 B2): the bytes are in `file_body`, named by `body`
            "INSERT INTO source_file (source_id, ordinal, name, sha256, size, companion_of, body)"
            " VALUES ('s1', ?, 'bad', 'not-a-digest', 'x', 0, 'none')",
            [(ordinal,) for ordinal in range(1, 1001)],
        )
        conn.commit()
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        reply, _ = await client.call("o", "project.open", {"path": str(target)})
        assert (reply.type, reply.error.code) == ("err", "E_BAD_PARAMS")
        assert "is damaged in table 'source_file': a source holds more than 1000 files; refused" in (
            reply.error.message
        )


async def test_an_input_type_off_the_list_is_refused_on_open_and_nothing_is_stored(
    server_url, tmp_path, project_stores_in_tmp
):
    """Review decision 4: an input whose type is neither allowed nor declared by its reader is refused."""
    payload = tmp_path / "a.exe"
    payload.write_bytes(b"las")
    target = tmp_path / "exe.coypub"
    row = StoredFile("a.exe", _sha(b"las"), 3, None, payload)
    coypub.write_document(target, _source_document((row,)))
    unknown = tmp_path / "unknown.coypub"
    coypub.write_document(unknown, _source_document((row,), format_id="nosuchreader"))
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        reply, _ = await client.call("o", "project.open", {"path": str(target)})
        assert (reply.type, reply.error.code) == ("err", "E_BAD_PARAMS")
        assert "is damaged in table 'source_file': a file has a type the project does not read" in (
            reply.error.message
        )
        reply, _ = await client.call("u", "project.open", {"path": str(unknown)})
        assert (reply.type, reply.error.code) == ("err", "E_BAD_PARAMS")
        assert reply.error.message == "'terrain' needs the reader 'nosuchreader', which is not installed"
    assert list(project_stores_in_tmp.rglob("data.*")) == []


async def test_an_input_of_a_type_off_the_list_cannot_be_imported(
    server_url, tmp_path, project_stores_in_tmp
):
    exe = _write_las(tmp_path / "a.exe", sample_irregular(LAS_BOX, 8.0, seed=3))
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        reply, _ = await client.call("i", "import.run", _file_import(exe))
        assert (reply.type, reply.error.code) == ("err", "E_BAD_PARAMS")
        assert (
            reply.error.message
            == "'a.exe' is a type of file the project cannot hold, so it cannot be imported"
        )
    assert list(project_stores_in_tmp.rglob("data.*")) == []


@pytest.mark.parametrize(
    ("companions", "fragment"),
    [
        (("a.tif",), "a companion file does not sit beside its input file"),
        (("a.TIF",), "a companion file does not sit beside its input file"),
        (("a.las",), "a companion file does not sit beside its input file"),
        (("a.tfw", "a.TFW"), "two files beside an input file have the same type"),
    ],
    ids=["own-suffix", "own-suffix-other-case", "las-beside-tif", "tfw-and-TFW"],
)
async def test_a_companion_must_come_from_the_table_and_differ_from_the_others(
    server_url, tmp_path, project_stores_in_tmp, companions, fragment
):
    """Review decision 6: a companion's type comes from the table for its input, and no two share a type."""
    payload = tmp_path / "a.tif"
    payload.write_bytes(b"tif")
    digest = _sha(b"tif")
    rows = (
        StoredFile("a.tif", digest, 3, None, payload),
        *(StoredFile(name, digest, 3, 0, payload) for name in companions),
    )
    target = tmp_path / f"companions-{len(companions)}-{companions[-1]}.coypub"
    coypub.write_document(target, _source_document(rows, format_id="geotiff", name="grid"))
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        reply, _ = await client.call("o", "project.open", {"path": str(target)})
        assert (reply.type, reply.error.code) == ("err", "E_BAD_PARAMS")
        assert fragment in reply.error.message
    assert list(project_stores_in_tmp.rglob("data.*")) == []


def test_a_mask_beside_an_image_is_a_companion(tmp_path):
    """Re-review item 1: GDAL writes a mask as `<name>.msk`, and `read(masked=True)` applies it, so it is
    embedded.

    The sibling is GDAL's own (re-review item 1), so it comes from a real mask, not from a placeholder
    file."""
    picture = _write_tif(tmp_path / "ortho.tif", georeferenced=False)
    with rasterio.Env(GDAL_TIFF_INTERNAL_MASK="NO"), rasterio.open(picture, "r+") as ds:
        mask = np.full(ds.shape, 255, dtype=np.uint8)
        mask[:5, :5] = 0
        ds.write_mask(mask)
    assert (tmp_path / "ortho.tif.msk").is_file()
    assert [path.name for path in companions_beside(picture)] == ["ortho.tif.msk"]
    assert project_store.member_suffix("ortho.tif", "ortho.tif.msk", is_input=False) == ".tif.msk"


def test_a_link_or_copy_never_replaces_an_existing_file(tmp_path):
    source = tmp_path / "source.las"
    source.write_bytes(b"new")
    target = tmp_path / "target.las"
    target.write_bytes(b"old")
    with pytest.raises(FileExistsError):
        project_store._link_or_copy(source, target)
    assert target.read_bytes() == b"old"


def test_an_alias_that_cannot_be_made_names_its_file(tmp_path, project_stores_in_tmp, monkeypatch):
    """Review decision 7: the error names the file, never the copy's path."""
    store = ProjectStore.create()
    source = tmp_path / "terrain.las"
    source.write_bytes(b"las")
    staged = store.stage([source], lambda path: ())

    def refuse(_source, _target):
        raise PermissionError(13, "denied")

    monkeypatch.setattr(project_store, "_link_or_copy", refuse)
    with pytest.raises(OSError, match="^'terrain.las' cannot be read from the project's working store$"):
        with project_store.aliased_inputs(staged, store):
            pass
    store.discard()


def test_the_aliases_of_a_read_live_in_the_store(tmp_path, project_stores_in_tmp):
    """Review decision 7: the links are made on the store's volume, under its `read` folder."""
    store = ProjectStore.create()
    source = tmp_path / "terrain.las"
    source.write_bytes(b"las")
    staged = store.stage([source], lambda path: ())
    with project_store.aliased_inputs(staged, store) as aliases:
        assert aliases is not None and aliases[0].name == "terrain.las"
        assert aliases[0].is_relative_to(store.root / project_store.READ_FOLDER)
        assert aliases[0].read_bytes() == b"las"
    assert not any(store.root.joinpath(project_store.READ_FOLDER).glob("*/*"))
    store.discard()


@pytest.mark.parametrize("name", ["CON", "con.las", "NUL.txt", "COM1", "lpt9.las", "terrain.", "terrain "])
def test_a_device_or_trailing_dot_name_is_not_safe(name):
    assert not project_store.safe_name(name)


@pytest.mark.parametrize("name", ["terrain.las", "COM10.las", "CONTROL.las"])
def test_an_ordinary_name_is_safe(name):
    assert project_store.safe_name(name)


async def test_an_image_with_an_overview_reopens_with_the_same_pixels(
    server_url, tmp_path, project_stores_in_tmp
):
    """Review decision 8: `<name>.ovr` changes a decimated read.

    So it is embedded, and the image reopens with the same pixels."""
    folder = tmp_path / "overview"
    folder.mkdir()
    picture = _write_jpg(folder / "ortho.jpg")
    world = folder / "ortho.jgw"
    world.write_text(_world_file(-746900.5, -1024436.5), encoding="ascii")
    overview = folder / "ortho.jpg.ovr"
    with rasterio.open(overview, "w", driver="GTiff", height=16, width=16, count=3, dtype="uint8") as out:
        out.write(np.full((3, 16, 16), 200, dtype=np.uint8))
    cover = _write_las(folder / "cover.las", sample_irregular(LAS_BOX, 8.0, seed=3))
    target = tmp_path / "overview.coypub"
    settings = {"display_resolution_m": 4.0}
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("c", "import.run", _file_import(cover, name="cover"))
        imported = await client.ok(
            "i", "import.run", _file_import(picture, kind="imagery", name="ortho", settings=settings)
        )
        source_id = imported["source_id"]
        before = await client.ok("g0", "source.get", {"source_id": source_id})
        tiles_before = await _first_tile(client, "imagery")
        group = next(project_stores_in_tmp.rglob("data.jpg")).parent
        with rasterio.open(group / "data.jpg") as ds:
            assert set(ds.read(out_shape=(3, 16, 16)).ravel().tolist()) == {200}  # the overview is read
        await client.ok("s", "project.save", {"path": str(target)})
    assert ("ortho.jpg.ovr", 0) in [(name, companion) for _o, name, companion, _s in _rows(target)]
    picture.unlink()
    world.unlink()
    overview.unlink()
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        opened = await client.ok("o", "project.open", {"path": str(target)})
        assert opened["warnings"] == []
        after = await client.ok("g1", "source.get", {"source_id": source_id})
        assert after["objects"] == before["objects"]
        assert await _first_tile(client, "imagery") == tiles_before


async def test_a_reader_error_that_names_its_copy_warns_without_a_folder(
    server_url, tmp_path, project_stores_in_tmp, monkeypatch
):
    """Review decision 9: a warning on open never names a folder of the user's machine."""
    monkeypatch.setattr(handlers, "stored_payloads", lambda *args, **kwargs: (None, None))  # T-181: re-read
    las = _write_las(tmp_path / "terrain.las", sample_irregular(LAS_BOX, 8.0, seed=3))
    target = tmp_path / "copy-error.coypub"
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("i", "import.run", _file_import(las))
        await client.ok("s", "project.save", {"path": str(target)})
        await client.ok("n", "project.new", {})
    reader = next(r for r in registry.readers() if r.format_id == "las")

    def broken(path, settings, transform, polygon):
        raise ValueError(f"cannot read the points in {path}")

    monkeypatch.setattr(reader, "read", broken)
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        opened = await client.ok("o", "project.open", {"path": str(target)})
    (warning,) = opened["warnings"]
    assert warning == "'terrain' is not available: cannot read the points in terrain.las"
    assert str(project_stores_in_tmp) not in warning and str(tmp_path) not in warning


async def test_a_replaced_store_is_deleted_on_a_worker_thread(
    server_url, tmp_path, project_stores_in_tmp, monkeypatch
):
    """Review decision 11: the deletion does not hold up the request that replaces the project."""
    las = _write_las(tmp_path / "terrain.las", sample_irregular(LAS_BOX, 8.0, seed=3))
    gate = threading.Event()
    real_remove = project_store._remove_tree

    def held(path):
        gate.wait(10)
        real_remove(path)

    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("i", "import.run", _file_import(las))
        monkeypatch.setattr(project_store, "_remove_tree", held)
        old = set(_stores(project_stores_in_tmp))
        await client.ok("n", "project.new", {})
        # the replacement answered while the deletion waits: the old store is still there beside the new one
        assert len(_stores(project_stores_in_tmp)) == 2
        gate.set()
        await _until_stores(project_stores_in_tmp, 1)
        assert not old & set(_stores(project_stores_in_tmp))


def test_the_markers_a_process_holds_are_touched_and_held_stores_are_kept(project_stores_in_tmp):
    """Review decision 11: an idle session's store is never taken as stale."""
    store = ProjectStore.create()
    old = time.time() - 8 * 24 * 3600
    os.utime(store.root / MARKER, (old, old))
    project_store.remove_stale()
    assert store.root.is_dir()  # held by this process, so kept
    project_store.touch_held()
    assert (store.root / MARKER).stat().st_mtime > old + 3600
    store.discard()


def test_a_rename_that_another_program_holds_is_retried_then_refused(
    tmp_path, project_stores_in_tmp, monkeypatch
):
    """Review decision 12: the rename of a group is retried three times, then refused with a plain reason."""
    source = tmp_path / "x.las"
    source.write_bytes(b"las")
    store = ProjectStore.create()
    calls: list[int] = []
    real_rename = os.rename

    def busy(src, dst):
        calls.append(1)
        if len(calls) <= 2:
            raise PermissionError(32, "in use")
        real_rename(src, dst)

    monkeypatch.setattr(project_store.os, "rename", busy)
    monkeypatch.setattr(project_store.time, "sleep", lambda seconds: None)
    staged = store.stage([source], lambda path: ())
    assert len(calls) == 3 and staged.files[0].path is not None and staged.files[0].path.is_file()

    def locked(src, dst):
        raise PermissionError(32, "in use")

    monkeypatch.setattr(project_store.os, "rename", locked)
    other = tmp_path / "y.las"  # other bytes: the group of `x.las` is complete, so it would be reused
    other.write_bytes(b"other")
    with pytest.raises(
        OSError, match="could not copy into the project's working store: the folder is in use"
    ):
        store.stage([other], lambda path: ())
    store.discard()


async def test_a_reimport_drops_the_copy_it_no_longer_uses(server_url, tmp_path, project_stores_in_tmp):
    """Review decision 12: a re-import leaves no copy that no source uses."""
    first = _write_las(tmp_path / "first.las", sample_irregular(LAS_BOX, 8.0, seed=3))
    second = _write_las(tmp_path / "second.las", sample_irregular(LAS_BOX, 8.0, seed=9))
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        imported = await client.ok("i", "import.run", _file_import(first))
        await client.ok("r", "import.run", _file_import(second, reimport_of=imported["source_id"]))
        (copy,) = await _until_copies(project_stores_in_tmp, "data.las", 1)
        assert copy.read_bytes() == second.read_bytes()


async def test_a_refused_open_keeps_the_current_projects_store_and_pins(
    server_url, cuzk, tmp_path, project_stores_in_tmp
):
    """Review decision 13 (M24, M25): a refused open leaves the current project's store and pins in place."""
    las = _write_las(tmp_path / "terrain.las", sample_irregular(LAS_BOX, 8.0, seed=3))
    garbage = tmp_path / "garbage.coypub"
    garbage.write_bytes(b"this is not a database\n" * 200)
    cache = provider_cache.ProviderCache(provider_cache.provider_cache_dir("cuzk-dmr5g"))
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("i", "import.run", _file_import(las))
        await client.ok("p", "import.run", PROVIDER_PARAMS)
        pinned = cache.pinned()
        assert pinned
        copies = list(project_stores_in_tmp.rglob("data.las"))
        reply, _ = await client.call("o", "project.open", {"path": str(garbage)})
        assert (reply.type, reply.error.code) == ("err", "E_BAD_PARAMS")
        assert cache.pinned() == pinned
        assert list(project_stores_in_tmp.rglob("data.las")) == copies
        assert (await client.ok("l", "source.list"))["sources"]


async def test_an_unavailable_file_source_keeps_its_rows_and_a_later_open_restores_it(
    server_url, tmp_path, project_stores_in_tmp, monkeypatch
):
    """Review decision 13 (M26): an unavailable file source keeps its rows on the next save."""
    monkeypatch.setattr(handlers, "stored_payloads", lambda *args, **kwargs: (None, None))  # T-181: re-read
    las = _write_las(tmp_path / "terrain.las", sample_irregular(LAS_BOX, 8.0, seed=3))
    target = tmp_path / "unavailable.coypub"
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        imported = await client.ok("i", "import.run", _file_import(las))
        before = await client.ok("g0", "source.get", {"source_id": imported["source_id"]})
        await client.ok("s", "project.save", {"path": str(target)})
        rows = _rows(target)
        await client.ok("n", "project.new", {})
        real_run_import = handlers.run_import
        offline = [True]

        def switchable(*args, **kwargs):
            if offline[0]:
                raise ReaderFailure("the reader is offline")
            return real_run_import(*args, **kwargs)

        monkeypatch.setattr(handlers, "run_import", switchable)
        opened = await client.ok("o", "project.open", {"path": str(target)})
        assert opened["warnings"] == ["'terrain' is not available: the reader is offline"]
        listed = await client.ok("l", "source.list")
        assert [s["available"] for s in listed["sources"]] == [False]
        await client.ok("s2", "project.save", {"path": str(target)})
        assert _rows(target) == rows
        offline[0] = False
        reopened = await client.ok("o2", "project.open", {"path": str(target)})
        assert reopened["warnings"] == []
        again = await client.ok("g1", "source.get", {"source_id": imported["source_id"]})
        assert again["objects"] == before["objects"]


async def test_opening_pins_a_provider_source_and_a_new_project_unpins_it(server_url, cuzk, tmp_path):
    """Review decision 13 (M21): an open pins the sources it reads, and project.new releases them."""
    target = tmp_path / "pins.coypub"
    cache = provider_cache.ProviderCache(provider_cache.provider_cache_dir("cuzk-dmr5g"))
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("i", "import.run", PROVIDER_PARAMS)
        await client.ok("s", "project.save", {"path": str(target)})
        await client.ok("n", "project.new", {})
        assert cache.pinned() == frozenset()
        await client.ok("o", "project.open", {"path": str(target)})
        assert cache.pinned()
        await client.ok("n2", "project.new", {})
        assert cache.pinned() == frozenset()


async def test_import_and_save_each_touch_the_marker(server_url, tmp_path, project_stores_in_tmp):
    """Review decision 13 (M17, M20): an import and a save keep the store fresh."""
    las = _write_las(tmp_path / "terrain.las", sample_irregular(LAS_BOX, 8.0, seed=3))
    target = tmp_path / "marked.coypub"
    old = time.time() - 8 * 24 * 3600
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("i", "import.run", _file_import(las))
        (marker,) = project_stores_in_tmp.rglob(MARKER)
        os.utime(marker, (old, old))
        await client.ok("s", "project.save", {"path": str(target)})
        assert marker.stat().st_mtime > old + 3600
        os.utime(marker, (old, old))
        await client.ok("i2", "import.run", _file_import(las, name="again"))
        assert marker.stat().st_mtime > old + 3600


async def test_a_saved_stopgap_warning_reopens_without_being_kept(server_url, tmp_path):
    """Review decision 13 (M15): a file that saved the A1 stopgap warning reopens with it once.

    The open raises the warning again, and it is not kept twice."""
    notice = UNAVAILABLE.format(name="terrain")
    origin = FileOrigin(("a.las",), ("0" * 64,))
    dataset = _source_dataset(origin)
    target = tmp_path / "stopgap.coypub"
    coypub.write_document(target, _document(sources={"s1": coypub.StoredSource(dataset, (notice,))}))
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        opened = await client.ok("o", "project.open", {"path": str(target)})
        assert opened["warnings"] == [notice]
        record = await client.ok("g", "source.get", {"source_id": "s1"})
        assert record["warnings"] == [notice]


async def test_a_file_spanning_many_chunks_streams_and_reopens_unchanged(
    server_url, tmp_path, project_stores_in_tmp, monkeypatch
):
    """Review decision 13: the copy and the save stream in chunks, here chunks of 7 bytes."""
    monkeypatch.setattr(project_store, "CHUNK", 7)
    las = _write_las(tmp_path / "terrain.las", sample_irregular(LAS_BOX, 8.0, seed=3))
    original = las.read_bytes()
    target = tmp_path / "chunks.coypub"
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        imported = await client.ok("i", "import.run", _file_import(las))
        before = await client.ok("g0", "source.get", {"source_id": imported["source_id"]})
        await client.ok("s", "project.save", {"path": str(target)})
        las.unlink()
        await client.ok("n", "project.new", {})
        opened = await client.ok("o", "project.open", {"path": str(target)})
        assert opened["warnings"] == []
        after = await client.ok("g1", "source.get", {"source_id": imported["source_id"]})
        assert after["objects"] == before["objects"]
    (copy,) = project_stores_in_tmp.rglob("data.las")
    assert copy.read_bytes() == original


async def test_a_reader_failure_after_the_copy_removes_its_groups(
    server_url, tmp_path, project_stores_in_tmp
):
    """Review decision 13 (M10): a valid file whose clip names an unknown alignment leaves no copy behind."""
    las = _write_las(tmp_path / "terrain.las", sample_irregular(LAS_BOX, 8.0, seed=3))
    clip = {"clip": {"type": "corridor", "buffer_m": 50.0, "alignment_ids": ["no-such-alignment"]}}
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        reply, _ = await client.call("i", "import.run", _file_import(las, settings=clip))
        assert (reply.type, reply.error.code) == ("err", "E_NOT_FOUND")
        assert await client.ok("l", "source.list") == {"sources": []}
    assert list(project_stores_in_tmp.rglob("data.*")) == []


def test_the_migration_copy_is_a_file_in_the_store_during_the_upgrade(
    tmp_path, monkeypatch, project_stores_in_tmp
):
    """Review decision 13 (M3): the migration copy is on disk, not in memory.

    It is gone when the read ends."""
    target = tmp_path / "copied.coypub"
    coypub.write_document(target, _plain_document())
    monkeypatch.setitem(migrations.MIGRATIONS, 2, lambda conn: None)
    monkeypatch.setattr(migrations, "CURRENT_SCHEMA_VERSION", 3)
    store = ProjectStore.create()
    seen: list[list[Path]] = []
    real_upgrade = migrations.upgrade

    def upgrade(conn, version):
        seen.append([path for path in store.root.glob("migrate-*") if path.is_file()])
        real_upgrade(conn, version)

    monkeypatch.setattr(migrations, "upgrade", upgrade)
    coypub.read_document(target, store, readers=INSTALLED)
    assert len(seen) == 1 and len(seen[0]) == 1  # a file while the upgrade runs
    assert list(store.root.glob("migrate-*")) == []
    store.discard()


async def test_a_failure_while_pinning_keeps_the_old_project_and_its_store(
    server_url, cuzk, tmp_path, project_stores_in_tmp, monkeypatch
):
    """Review decision 10: the old project's store is discarded only after the new project is in place."""
    las = _write_las(tmp_path / "terrain.las", sample_irregular(LAS_BOX, 8.0, seed=3))
    current = tmp_path / "current.coypub"
    provided = tmp_path / "provided.coypub"
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("i", "import.run", _file_import(las))
        await client.ok("s", "project.save", {"path": str(current)})
        await client.ok("n", "project.new", {"crs": "EPSG:5514"})
        await client.ok("p", "import.run", PROVIDER_PARAMS)
        await client.ok("s2", "project.save", {"path": str(provided)})
        await client.ok("n2", "project.new", {})
        await client.ok("o", "project.open", {"path": str(current)})  # the current project, with its store
        await _until_stores(project_stores_in_tmp, 1)
        stores = _stores(project_stores_in_tmp)

        def refuse(outcome):
            raise RuntimeError("the pin failed")

        monkeypatch.setattr(handlers, "pin_provider_source", refuse)
        reply, _ = await client.call("o2", "project.open", {"path": str(provided)})
        assert reply.type == "err"
        await asyncio.sleep(0.5)  # a deletion on a worker thread would have run by now
        assert _stores(project_stores_in_tmp) == stores
        info = await client.ok("g", "project.get")
        assert info["path"] == str(current)
        assert [s["available"] for s in (await client.ok("l", "source.list"))["sources"]] == [True]


async def test_the_start_up_clean_up_does_not_hold_up_serve(monkeypatch):
    """Review decision 11: the start-up clean-up runs on a worker thread, and nothing waits for it."""
    gate = threading.Event()
    finished = threading.Event()

    def held_clean_up():
        gate.wait(10)
        finished.set()

    monkeypatch.setattr(project_store, "remove_stale", held_clean_up)
    srv = await serve(host="127.0.0.1", port=0, allow_no_token=True)
    try:
        assert not finished.is_set()  # serve answered while the clean-up is still held
    finally:
        gate.set()
        srv.close()
        await srv.wait_closed()


async def test_an_open_touches_the_marker_of_the_store_it_makes(server_url, tmp_path, project_stores_in_tmp):
    """Review decision 13 (M20): an open keeps the working store it makes fresh."""
    target = tmp_path / "plain-open.coypub"
    coypub.write_document(target, _plain_document())
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("o", "project.open", {"path": str(target)})
        await _until_stores(project_stores_in_tmp, 1)  # the store the session replaced is deleted on a thread
        (marker,) = project_stores_in_tmp.rglob(MARKER)
        assert time.time() - marker.stat().st_mtime < 3600


async def test_a_gdal_mask_beside_a_grid_is_kept_on_reopen(server_url, tmp_path, project_stores_in_tmp):
    """Re-review items 1 and 5: GDAL's `<name>.msk` changes `read(masked=True)`, so the masked cells are NaN
    in the terrain tile. The same grid imported without its mask has fewer NaN samples, so the mask shows in
    the tile. The reopened source's tile equals the one before the save, NaN cells included. The stored file
    is checked too."""
    grid = _write_tif(tmp_path / "grid.tif")
    with rasterio.Env(GDAL_TIFF_INTERNAL_MASK="NO"), rasterio.open(grid, "r+") as ds:
        mask = np.full(ds.shape, 255, dtype=np.uint8)
        mask[:20, :20] = 0  # 400 masked cells
        ds.write_mask(mask)
    assert (tmp_path / "grid.tif.msk").is_file()
    plain = tmp_path / "plain" / "grid.tif"
    plain.parent.mkdir()
    shutil.copy(grid, plain)  # the same grid, with no mask beside it
    target = tmp_path / "grid.coypub"
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("i", "import.run", _file_import(grid, name="grid", kind="terrain"))
        heights_masked = _heights(await _first_tile(client, "terrain"))
        await client.ok("s", "project.save", {"path": str(target)})
        await client.new_project()  # the store is released by this request, not when the connection ends
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("p", "import.run", _file_import(plain, name="plain", kind="terrain"))
        heights_plain = _heights(await _first_tile(client, "terrain"))
        await client.new_project()
    assert ("grid.tif.msk", 0) in [(name, companion) for _o, name, companion, _s in _rows(target)]
    grid.unlink()
    (tmp_path / "grid.tif.msk").unlink()
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        opened = await client.ok("o", "project.open", {"path": str(target)})
        assert opened["warnings"] == []
        heights_after = _heights(await _first_tile(client, "terrain"))
        assert project_store.drain_deletions(10)  # the earlier sessions' stores are gone before the search
        (stored,) = list(project_stores_in_tmp.rglob("data.tif"))  # the session's own copy, while it is open
        with rasterio.open(stored) as ds:
            assert int(ds.read(1, masked=True).mask.sum()) == 400
        await client.new_project()
    nan_masked = int(np.count_nonzero(np.isnan(heights_masked)))
    nan_plain = int(np.count_nonzero(np.isnan(heights_plain)))
    assert nan_masked > nan_plain, (nan_masked, nan_plain)  # the mask shows in the tile
    assert np.array_equal(heights_masked, heights_after, equal_nan=True)
    assert project_store.drain_deletions(10)
    await _until_stores(project_stores_in_tmp, 0)  # the session's store is deleted when its connection ends


def _heights(blobs: list[bytes]) -> np.ndarray:
    """The heights of a terrain tile, the first blob (`<f4`, see `terrain.tile`)."""
    return np.frombuffer(blobs[0], dtype="<f4")


def test_a_companion_in_any_letter_case_is_found_and_stored_under_its_lower_case_type(tmp_path):
    """Re-review item 5: GDAL finds a world file whatever the case of its extension, and the stored type is
    lower case.
    On Windows the file system folds case, so only the stored type is asserted here."""
    picture = _write_tif(tmp_path / "ortho.tif", georeferenced=False)
    (tmp_path / "ortho.TFW").write_text(_world_file(-746900.5, -1024440.5), encoding="ascii")
    names = [path.name.lower() for path in companions_beside(picture)]
    assert names == ["ortho.tfw"]
    assert project_store.member_suffix("ortho.tif", "ortho.TFW", is_input=False) == ".tfw"


@pytest.mark.parametrize(
    ("name", "reason"),
    [
        (".hidden.las", "a hidden name"),
        ("CON.las", "a device name"),
        ("terrain.las.", "a name ending in a dot or a space"),
        ("terrain.las ", "a name ending in a dot or a space"),
    ],
    ids=["hidden", "device", "dot", "space"],
)
def test_an_unsafe_name_is_refused_at_import_and_the_message_names_the_file(
    tmp_path, project_stores_in_tmp, name, reason
):
    """Re-review item 5: the refusal names the file and the reason. The file need not exist, since the name is
    checked before any byte is copied."""
    store = ProjectStore.create()
    with pytest.raises(ValueError) as refused:
        store.stage([tmp_path / name], lambda path: ())
    assert str(refused.value) == f"'{name}' cannot be held in a project file: {reason}"
    assert list(store.files.iterdir()) == []
    store.discard()


def test_quoted_values_from_a_file_are_cut_to_80_printable_characters():
    """Re-review item 5: a name or format_id quoted in a message is at most 80 characters, printable only."""
    assert project_store.quoted("a" * 100) == "a" * 80
    assert project_store.quoted("a\x00b\nc") == "abc"


async def test_a_refusal_quotes_a_long_name_and_reader_in_at_most_80_characters(server_url, tmp_path):
    """Re-review item 2 and review item 5: a name and a reader name shown in a refusal are cut to 80
    characters."""
    payload = tmp_path / "tiny.zzz"
    payload.write_bytes(b"zzz")
    digest = _sha(b"zzz")
    rows = (StoredFile("terrain.zzz", digest, 3, None, payload),)
    target = tmp_path / "long-reader.coypub"
    coypub.write_document(target, _source_document(rows, format_id="f" * 80, name="n" * 120))
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        reply, _ = await client.call("o", "project.open", {"path": str(target)})
    assert (reply.type, reply.error.code) == ("err", "E_BAD_PARAMS")
    assert reply.error.message == (f"'{'n' * 80}' needs the reader '{'f' * 80}', which is not installed")


class _TextGridReader:
    """A reader whose files end in `.grd`, a type the project does not hold on its own."""

    format_id = "grid-text"
    kinds = frozenset({SourceKind.TERRAIN})
    suffixes = (".grd",)

    def sniff(self, path: Path) -> bool:
        return False

    def inspect(self, path: Path) -> registry.InspectReport:
        return registry.InspectReport(
            format_id=self.format_id,
            kind=SourceKind.TERRAIN,
            declared_crs="EPSG:5514",
            extent=None,
            counts={"lines": 1},
            suggested=ImportSettings(horizontal_crs="EPSG:5514"),
            licence_hint=None,
            warnings=(),
        )


async def test_inspect_refuses_a_file_the_project_cannot_hold_at_its_first_step(
    server_url, tmp_path, monkeypatch
):
    """Re-review item 5: `import.inspect` applies the type check of `import.run`, so the dialog refuses at
    once
    and names the suffixes its reader accepts."""
    monkeypatch.setattr(registry, "_READERS", {"grid-text": _TextGridReader()})
    monkeypatch.setattr(registry, "entry_points", lambda group: [])
    wrong = tmp_path / "terrain.xyz"
    wrong.write_text("0 0 0\n", encoding="ascii")
    right = tmp_path / "terrain.grd"
    right.write_text("0 0 0\n", encoding="ascii")
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        reply, _ = await client.call("i", "import.inspect", {"path": str(wrong), "format_id": "grid-text"})
        assert (reply.type, reply.error.code) == ("err", "E_BAD_PARAMS")
        assert reply.error.message == (
            "'terrain.xyz' cannot be held in a project file: rename it to end in one of .grd"
        )
        accepted, _ = await client.call("j", "import.inspect", {"path": str(right), "format_id": "grid-text"})
        assert accepted.type == "res", accepted.error


async def test_a_pruned_group_is_renamed_before_a_reimport_can_reuse_it(
    server_url, tmp_path, project_stores_in_tmp, monkeypatch
):
    """Re-review item 2: the deletions wait in a queue, as if the worker had not run yet. A group pruned by a
    re-import is renamed out of the way on the spot, so an import of the same bytes makes a new group, and the
    save still finds every file once the queue runs."""
    queued: list[tuple] = []
    monkeypatch.setattr(
        project_store, "run_in_background", lambda function, *args: queued.append((function, args))
    )
    first = _write_las(tmp_path / "first.las", sample_irregular(LAS_BOX, 8.0, seed=3))
    second = _write_las(tmp_path / "second.las", sample_irregular(LAS_BOX, 8.0, seed=9))
    target = tmp_path / "queued.coypub"
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        imported = await client.ok("i", "import.run", _file_import(first))
        await client.ok("r", "import.run", _file_import(second, reimport_of=imported["source_id"]))
        await client.ok("again", "import.run", _file_import(first, name="again"))
        assert queued, "the re-import pruned no group"
        for function, args in queued:
            function(*args)
        await client.ok("s", "project.save", {"path": str(target)})
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        opened = await client.ok("o", "project.open", {"path": str(target)})
        assert opened["warnings"] == []
    for function, args in queued:  # the deletions the second session queued, run as the worker would
        function(*args)


def test_a_discarded_store_is_removed_at_start_up_even_when_its_deletion_never_runs(
    project_stores_in_tmp, monkeypatch
):
    """Re-review item 2: a discarded store is renamed to `.trash-<uuid>` at once. A process that exits
    before the
    worker runs leaves only that folder, and start-up deletes it."""
    queued: list[tuple] = []
    monkeypatch.setattr(
        project_store, "run_in_background", lambda function, *args: queued.append((function, args))
    )
    store = ProjectStore.create()
    (store.files / "group").mkdir()
    store.discard()
    assert not store.root.exists()
    assert [child.name.startswith(".trash-") for child in project_stores_in_tmp.iterdir()] == [True]
    project_store.remove_stale()
    assert list(project_stores_in_tmp.iterdir()) == []


def test_a_store_that_cannot_be_renamed_is_marked_closed_and_removed_at_start_up(
    project_stores_in_tmp, monkeypatch
):
    """Re-review item 2: a store another program holds cannot be renamed, so it gets a `closed` marker, and
    start-up deletes it whatever its age."""
    store = ProjectStore.create()
    real_rename = os.rename

    def locked(source, target):
        raise PermissionError(32, "in use")

    monkeypatch.setattr(project_store.os, "rename", locked)
    store.discard()
    # undoes only the rename, not the stores folder
    monkeypatch.setattr(project_store.os, "rename", real_rename)
    assert (store.root / "closed").is_file()
    _age(store.root, 120)
    project_store.remove_stale(now=time.time())
    assert not store.root.exists()


def test_an_incomplete_group_is_replaced_by_the_next_import(tmp_path, project_stores_in_tmp):
    """Re-review item 2 (N5): a group with a file missing or short is replaced, not reused."""
    source = tmp_path / "x.las"
    source.write_bytes(b"las bytes here")
    store = ProjectStore.create()
    first = store.stage([source], lambda path: ())
    group = first.files[0].path.parent
    (group / "data.las").write_bytes(b"las")  # a truncated copy in the group
    second = store.stage([source], lambda path: ())
    assert second.files[0].path.read_bytes() == source.read_bytes()
    assert second.files[0].path.parent.name == group.name
    store.discard()


def test_the_keeper_touches_held_markers(project_stores_in_tmp, monkeypatch):
    """Re-review item 5 (N1): the keeper thread touches the markers of the stores this process holds."""
    store = ProjectStore.create()
    old = time.time() - 8 * 24 * 3600
    os.utime(store.root / MARKER, (old, old))
    monkeypatch.setattr(project_store, "KEEP_FRESH_EVERY_S", 0.02)
    monkeypatch.setattr(project_store, "_KEEPER", [])
    stop = threading.Event()
    monkeypatch.setattr(project_store, "_STOP_KEEPER", stop)
    project_store.keep_stores_fresh()
    thread = project_store._KEEPER[0]
    deadline = time.time() + 10
    while (store.root / MARKER).stat().st_mtime <= old + 3600 and time.time() < deadline:
        time.sleep(0.02)
    assert (store.root / MARKER).stat().st_mtime > old + 3600
    stop.set()
    thread.join(5)
    assert not thread.is_alive()
    store.discard()


def test_the_keeper_ends_at_once_when_stopped(monkeypatch):
    """Re-review item 5: the keeper waits on a stop event, so it ends at once even between two hourly
    touches."""
    monkeypatch.setattr(project_store, "KEEP_FRESH_EVERY_S", 3600)
    monkeypatch.setattr(project_store, "_KEEPER", [])
    stop = threading.Event()
    monkeypatch.setattr(project_store, "_STOP_KEEPER", stop)
    project_store.keep_stores_fresh()
    thread = project_store._KEEPER[0]
    assert thread.is_alive()
    project_store.stop_keeper()  # the function under test, not the event
    thread.join(5)
    assert not thread.is_alive()
    assert stop.is_set()


def test_a_store_made_less_than_a_minute_ago_is_kept_by_start_up_and_the_sweep(project_stores_in_tmp):
    """Fourth review, V3: a backend may have made a store and not yet locked it. A store that young is kept by
    start-up and by the sweep, however free its lock and whatever it is marked; an older one is removed."""
    young = project_stores_in_tmp / ("7" * 32)
    (young / "files").mkdir(parents=True)
    (young / "closed").touch()
    aged = project_stores_in_tmp / ("8" * 32)
    (aged / "files").mkdir(parents=True)
    _age(aged, 120)
    project_store.remove_stale()
    assert young.is_dir()
    assert not aged.exists()
    project_store.sweep()
    assert young.is_dir()
    _age(young, 120)
    project_store.sweep()
    assert not young.exists()


def test_the_keeper_starts_again_after_it_was_stopped(monkeypatch):
    """Fourth review, V4: after `stop_keeper`, `keep_stores_fresh` starts a new keeper, so a second
    `serve()` in one process has one. A keeper that is still running is not doubled."""
    monkeypatch.setattr(project_store, "KEEP_FRESH_EVERY_S", 3600)
    monkeypatch.setattr(project_store, "_KEEPER", [])
    monkeypatch.setattr(project_store, "_STOP_KEEPER", threading.Event())
    project_store.keep_stores_fresh()
    first = project_store._KEEPER[0]
    project_store.keep_stores_fresh()
    assert project_store._KEEPER == [first]
    project_store.stop_keeper()
    first.join(5)
    project_store.keep_stores_fresh()
    (second,) = project_store._KEEPER
    assert second is not first
    assert second.is_alive()
    project_store.stop_keeper()
    second.join(5)
    assert not second.is_alive()


def test_scrub_replaces_every_spelling_of_a_working_copy_and_of_the_store(tmp_path):
    """Re-review item 4: a working copy's path is replaced in each form a message can take, and so is the
    store."""
    stores = tmp_path / "stores"
    (stores / "x").mkdir(parents=True)
    root = stores / "a1"
    copy = root / "files" / "g" / "data.las"
    store = ProjectStore(root)
    store.record(copy, "terrain.las")
    forms = {
        "as written": str(copy),
        "doubled backslashes": str(copy).replace("\\", "\\\\"),
        "forward slashes": str(copy).replace("\\", "/"),
        "upper case": str(copy).upper(),
        "resolved": str(copy.resolve()),
    }
    for label, form in forms.items():
        assert store.scrub(f"could not read {form}") == "could not read terrain.las", label
    alias_root = stores / "x" / ".." / "a1"
    alias = ProjectStore(alias_root)
    alias_copy = alias_root / "files" / "g" / "data.las"
    alias.record(alias_copy, "other.las")
    assert alias.scrub(f"at {alias_root.resolve()} and {alias_copy.resolve()}") == (
        "at the project's working store and other.las"
    )


def test_a_file_of_256_sources_saves_and_opens_and_257_is_refused_on_save(tmp_path):
    """Re-review item 3: 256 sources save and open; 257 are refused on save, and nothing is written."""
    origin = FileOrigin(paths=("a.las",), sha256=("0" * 64,))

    def document(count: int) -> coypub.ProjectDocument:
        sources = {
            f"s{n}": coypub.StoredSource(replace(_source_dataset(origin), id=f"s{n}")) for n in range(count)
        }
        return _document(sources=sources)

    within = tmp_path / "within.coypub"
    coypub.write_document(within, document(256))
    assert len(coypub.read_document(within, readers=INSTALLED).sources) == 256
    before = within.read_bytes()
    with pytest.raises(coypub.ProjectFileError) as refused:
        coypub.write_document(within, document(257))  # the target already holds the 256-source file
    assert str(refused.value) == "could not save: a project file holds at most 256 sources"
    assert within.read_bytes() == before  # the old target is byte-identical
    assert list(tmp_path.glob("within.coypub.tmp-*")) == []  # and no temporary file is left
    over = tmp_path / "over.coypub"
    with pytest.raises(coypub.ProjectFileError):
        coypub.write_document(over, document(257))
    assert not over.exists()
    assert list(tmp_path.glob("over.coypub.tmp-*")) == []


async def test_a_save_of_more_sources_than_a_file_holds_is_refused_before_anything_is_written(
    server_url, tmp_path, project_stores_in_tmp, monkeypatch
):
    """Re-review item 3 on the wire, with the cap lowered to 2 so three imports suffice."""
    monkeypatch.setattr(coypub, "MAX_SOURCES", 2)
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        for number in range(3):
            las = _write_las(tmp_path / f"part{number}.las", sample_irregular(LAS_BOX, 8.0, seed=3 + number))
            await client.ok(f"i{number}", "import.run", _file_import(las, name=f"part{number}"))
        target = tmp_path / "over-sources.coypub"
        reply, _ = await client.call("s", "project.save", {"path": str(target)})
        assert (reply.type, reply.error.code) == ("err", "E_BAD_PARAMS")
        assert reply.error.message == "could not save: a project file holds at most 2 sources"
    assert not target.exists()


async def test_a_reader_failure_on_import_names_no_working_copy_in_any_spelling(
    server_url, tmp_path, project_stores_in_tmp, monkeypatch
):
    """Re-review item 4: the `(GisExtraMissing, ReaderFailure)` branch of `import.run` scrubs the reason."""
    las = _write_las(tmp_path / "terrain.las", sample_irregular(LAS_BOX, 8.0, seed=3))

    def failing(*args, **kwargs):
        store = kwargs["store"]
        copy = store.root / "files" / "x" / "data.las"
        store.record(copy, "terrain.las")
        raise ReaderFailure(
            f"reader 'las' failed on {copy}, {str(copy).replace(chr(92), chr(92) * 2)}, "
            f"and {str(copy).replace(chr(92), '/')}"
        )

    monkeypatch.setattr(handlers, "run_import", failing)
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        reply, _ = await client.call("i", "import.run", _file_import(las))
    assert (reply.type, reply.error.code) == ("err", "E_INTERNAL")
    assert reply.error.message == "reader 'las' failed on terrain.las, terrain.las, and terrain.las"


async def test_an_open_refusal_names_no_working_store_path(
    server_url, tmp_path, project_stores_in_tmp, monkeypatch
):
    """Re-review item 4: a refusal of the open is scrubbed too, in the doubled form an `OSError` text uses."""
    target = tmp_path / "refused.coypub"
    coypub.write_document(
        target, _plain_document()
    )  # a readable project, so the refusal is the stubbed read's

    def refuse(path, store=None, readers=None, name=None):
        copy = store.root / "files" / "x" / "data.las"
        store.record(copy, "terrain.las")
        raise coypub.ProjectFileError(f"'refused' is damaged: {str(copy).replace(chr(92), chr(92) * 2)}")

    monkeypatch.setattr(coypub, "read_document", refuse)
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        reply, _ = await client.call("o", "project.open", {"path": str(target)})
    assert (reply.type, reply.error.code) == ("err", "E_BAD_PARAMS")
    assert reply.error.message == "'refused' is damaged: terrain.las"


async def test_a_reopen_warning_quotes_a_crafted_name_in_at_most_80_printable_characters(
    server_url, tmp_path
):
    """Re-review item 5: a name read from a project file is shown cut to 80 printable characters, so a crafted
    name cannot fill a warning or carry a control character into one."""
    crafted = "n" * 40 + "\x07" + "m" * 60
    target = tmp_path / "crafted-name.coypub"
    coypub.write_document(target, _source_document((), name=crafted))
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        opened = await client.ok("o", "project.open", {"path": str(target)})
    assert opened["warnings"] == [f"'{'n' * 40}{'m' * 40}': its files are not in this project file"]


# --- third review (re-review decisions T1-T7)
# -----------------------------------------------------------------

# The sibling files GDAL may list beside each raster, by the input's extension: each is created in turn
# with valid
# content in the guard test. The mask of a JPEG is left out, because GDAL wrote none in the probe.
GUARD_SIBLINGS: dict[str, tuple[str, ...]] = {
    ".tif": (
        "terrain.tfw",
        "terrain.tifw",
        "terrain.wld",
        "terrain.tab",
        "terrain.aux",
        "terrain.tif.aux",
        "terrain.tif.aux.xml",
        "terrain.tif.ovr",
        "terrain.tif.msk",
        "terrain.prj",
    ),
    ".tiff": (
        "terrain.tfw",
        "terrain.tiffw",
        "terrain.wld",
        "terrain.tab",
        "terrain.aux",
        "terrain.tiff.aux",
        "terrain.tiff.aux.xml",
        "terrain.tiff.ovr",
        "terrain.tiff.msk",
        "terrain.prj",
    ),
    ".jpg": (
        "terrain.jgw",
        "terrain.jpgw",
        "terrain.wld",
        "terrain.tab",
        "terrain.aux",
        "terrain.jpg.aux",
        "terrain.jpg.aux.xml",
        "terrain.jpg.ovr",
        "terrain.prj",
    ),
    ".jpeg": (
        "terrain.jgw",
        "terrain.jpegw",
        "terrain.wld",
        "terrain.tab",
        "terrain.aux",
        "terrain.jpeg.aux",
        "terrain.jpeg.aux.xml",
        "terrain.jpeg.ovr",
        "terrain.prj",
    ),
    ".png": (
        "terrain.pgw",
        "terrain.pngw",
        "terrain.wld",
        "terrain.aux",
        "terrain.png.aux",
        "terrain.png.aux.xml",
        "terrain.png.ovr",
        "terrain.png.msk",
        "terrain.prj",
    ),
}
_MAPINFO_TAB = (
    '!table\n!version 300\n!charset WindowsLatin1\n\nDefinition Table\n  File "terrain"\n  Type "RASTER"\n'
    '  (-746900,-1024460) (0,0) Label "Pt 1",\n  (-746880,-1024460) (20,0) Label "Pt 2",\n'
    '  (-746880,-1024440) (20,20) Label "Pt 3"\n  CoordSys Earth Projection 1, 0\n'
)
_WKT = (
    'PROJCS["S-JTSK / Krovak East North",GEOGCS["S-JTSK",DATUM["S_JTSK",SPHEROID["Bessel 1841",'
    '6377397.155,299.1528128]],PRIMEM["Greenwich",0],UNIT["degree",0.0174532925199433]],'
    'PROJECTION["Krovak"],UNIT["metre",1]]'
)


def _plain_raster(path: Path, extension: str) -> Path:
    """A 20 by 20 raster with no georeference of its own, so GDAL reads the siblings beside it."""
    driver = {"tif": "GTiff", "tiff": "GTiff", "jpg": "JPEG", "jpeg": "JPEG", "png": "PNG"}[extension[1:]]
    with rasterio.open(path, "w", driver=driver, height=20, width=20, count=1, dtype="uint8") as ds:
        ds.write(np.full((1, 20, 20), 7, dtype=np.uint8))
    return path


def _write_sibling(sibling: Path, base: Path) -> None:
    """Write `sibling` with content GDAL reads, so a listing shows what it reads beside `base`."""
    name = sibling.name
    if name.endswith(".msk"):
        with rasterio.Env(GDAL_TIFF_INTERNAL_MASK="NO"), rasterio.open(base, "r+") as ds:
            mask = np.full((20, 20), 255, dtype=np.uint8)
            mask[:5, :5] = 0
            ds.write_mask(mask)
    elif name.endswith(".ovr"):
        with rasterio.open(sibling, "w", driver="GTiff", height=10, width=10, count=1, dtype="uint8") as ds:
            ds.write(np.full((1, 10, 10), 9, dtype=np.uint8))
    elif name.endswith(".aux.xml"):
        sibling.write_bytes(b"<PAMDataset></PAMDataset>")
    elif name.endswith(".tab"):
        sibling.write_text(_MAPINFO_TAB, encoding="ascii")
    elif name.endswith(".prj"):
        sibling.write_text(_WKT, encoding="ascii")
    elif name.endswith(".aux"):
        sibling.write_bytes(
            b"x"
        )  # GDAL reads no `.aux` made of these bytes: the guard then lists nothing for it
    else:
        sibling.write_text(_world_file(-746899.5, -1024460.5), encoding="ascii")


@pytest.mark.parametrize("extension", [".tif", ".tiff", ".jpg", ".jpeg", ".png"])
def test_every_sibling_gdal_lists_for_a_format_is_on_the_table(tmp_path, extension):
    """Re-review item 1, the guard: each candidate sibling is created in turn with valid content, and
    GDAL's own
    list, less the input, must hold only files the companion table admits for that format.

    A GDAL upgrade that reads a new sibling fails this test, rather than changing data silently."""
    listed_for: dict[str, list[str]] = {}
    for candidate in GUARD_SIBLINGS[extension]:
        folder = tmp_path / candidate.replace(".", "_")
        folder.mkdir()
        base = _plain_raster(folder / f"terrain{extension}", extension)
        _write_sibling(folder / candidate, base)
        with rasterio.open(base, driver=runner.raster_driver(base)) as ds:
            companions = [Path(name).name for name in ds.files if Path(name).name != base.name]
        listed_for[candidate] = companions
        for name in companions:
            assert project_store.member_suffix(base.name, name, is_input=False) is not None, (candidate, name)
    # The guard must be able to see a listing at all: GDAL reads the first world file beside a raster
    # without a
    # georeference of its own, and a MapInfo table beside every format but PNG.
    first = GUARD_SIBLINGS[extension][0]
    assert listed_for[first] == [first], listed_for
    if extension != ".png":
        assert listed_for["terrain.tab"] == ["terrain.tab"], listed_for


@pytest.mark.parametrize("extension", [".tif", ".tiff"])
def test_the_world_files_of_a_geotiff_are_the_ones_gdal_reads(tmp_path, extension):
    """Fourth review, V5: `WORLD_FILE_EXTENSIONS` lists the world files GDAL reads beside a GeoTIFF of this
    extension, and only those. For `.tiff` that is `.tiffw`, not `.tifw`."""
    georeferenced: set[str] = set()
    for candidate in ("tfw", "tifw", "tiffw", "wld"):
        folder = tmp_path / candidate
        folder.mkdir()
        base = _plain_raster(folder / f"terrain{extension}", extension)
        (folder / f"terrain.{candidate}").write_text(_world_file(-746899.5, -1024460.5), encoding="ascii")
        with rasterio.open(base, driver=runner.raster_driver(base)) as ds:
            if not ds.transform.is_identity:
                georeferenced.add(candidate)
    assert georeferenced == set(runner.WORLD_FILE_EXTENSIONS[extension])


def test_a_listed_file_off_the_table_refuses_the_import(tmp_path, project_stores_in_tmp, monkeypatch):
    """Re-review item 1: a file GDAL lists that the table does not hold refuses the import, so it is never
    left out
    silently. Here GDAL's list is replaced by one that adds a file off the table."""
    picture = _plain_raster(tmp_path / "terrain.tif", ".tif")
    off_table = tmp_path / "terrain.xyz"
    off_table.write_text("x", encoding="ascii")
    monkeypatch.setattr(
        raster_module, "companions_beside", lambda path: (off_table,) if path.name == "terrain.tif" else ()
    )
    store = ProjectStore.create()
    with pytest.raises(ValueError) as refused:
        store.stage([picture], lambda path: raster_module.companions_beside(path))
    assert str(refused.value) == (
        "'terrain.xyz' beside 'terrain.tif' changes how it is read, and a project file cannot hold it"
    )
    store.discard()


def test_a_listed_file_outside_the_input_folder_refuses_the_import(tmp_path, project_stores_in_tmp):
    """Re-review item 1: each listed file must sit in the input's folder."""
    folder = tmp_path / "input"
    folder.mkdir()
    picture = _plain_raster(folder / "terrain.tif", ".tif")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    world = elsewhere / "terrain.tfw"
    world.write_text(_world_file(-746899.5, -1024460.5), encoding="ascii")
    store = ProjectStore.create()
    with pytest.raises(ValueError) as refused:
        store.stage([picture], lambda path: (world,))
    assert str(refused.value) == (
        "'terrain.tfw' beside 'terrain.tif' changes how it is read, and a project file cannot hold it"
    )
    store.discard()


def test_the_sweep_deletes_the_trash_of_a_store_this_process_holds_and_keeps_its_groups(
    project_stores_in_tmp,
):
    """Fourth review, weak tests: `_drop_trash_in` through its call in `sweep()`, for a store this process
    holds. The pruned groups renamed to `.trash-*` go, and the groups a source uses stay."""
    store = ProjectStore.create()
    (store.files / "group").mkdir()
    (store.root / ".trash-abc" / "old").mkdir(parents=True)
    project_store.sweep()
    assert not (store.root / ".trash-abc").exists()
    assert (store.files / "group").is_dir()
    store.discard()
    assert project_store.drain_deletions(10)


def test_start_up_deletes_the_trash_of_a_store_kept_without_a_lock_and_keeps_its_groups(
    project_stores_in_tmp, monkeypatch
):
    """Fourth review, weak tests: `_drop_trash_in` through its call in `remove_stale()`, for a store whose
    lock cannot be tried, so the marker decides and keeps the store."""
    root = project_stores_in_tmp / ("6" * 32)
    (root / "files" / "group").mkdir(parents=True)
    (root / ".trash-abc" / "old").mkdir(parents=True)
    (root / "marker").touch()
    _age(root, 3600)
    monkeypatch.setattr(project_store, "take_lock", lambda path: (project_store.UNAVAILABLE, None))
    project_store.remove_stale()
    assert root.is_dir()
    assert not (root / ".trash-abc").exists()
    assert (root / "files" / "group").is_dir()


def test_one_deletion_worker_runs_every_deletion_in_order(tmp_path, monkeypatch):
    """Re-review item 4: the deletions share one worker thread and run in the order they were queued."""
    monkeypatch.setattr(project_store, "_WORKER", [])
    seen: list[tuple[int, int]] = []

    def record(number: int) -> None:
        seen.append((number, threading.get_ident()))

    for number in range(5):
        project_store.run_in_background(record, number)
    assert project_store.drain_deletions(5)
    assert [number for number, _name in seen] == [0, 1, 2, 3, 4]
    assert len({ident for _number, ident in seen}) == 1  # one thread, not one per deletion


def test_a_worker_that_cannot_start_runs_nothing_and_raises_nothing(monkeypatch):
    """Re-review item 5: the RuntimeError branch of `run_in_background`."""
    monkeypatch.setattr(project_store, "_WORKER", [])

    def cannot_start() -> None:
        raise RuntimeError("can't start new thread")

    monkeypatch.setattr(project_store, "_start_worker", cannot_start)
    ran: list[bool] = []
    project_store.run_in_background(lambda: ran.append(True))  # must not raise
    assert ran == []


def test_touch_never_recreates_a_missing_store(tmp_path):
    """Re-review item 4: `touch` never recreates a store folder that is gone, and `touch_held` skips it."""
    missing = tmp_path / "gone"
    ProjectStore(missing).touch()
    assert not missing.exists()


def test_scrub_iterates_over_a_copy_of_the_names(tmp_path, monkeypatch):
    """Re-review item 4: `scrub` iterates over a copy, so a name added while it works does not break it."""
    store = ProjectStore(tmp_path / "store")
    store.record(tmp_path / "store" / "files" / "g" / "data.las", "terrain.las")
    real_spellings = project_store._spellings

    def adding(path: str) -> set[str]:
        store.names[f"{path}-extra"] = "extra.las"  # would raise "dictionary changed size" without the copy
        return real_spellings(path)

    monkeypatch.setattr(project_store, "_spellings", adding)
    assert store.scrub("x") == "x"


def test_the_drain_waits_for_the_queued_deletions_up_to_its_limit(monkeypatch):
    """Re-review item 4: the shutdown drain returns True once the queue is empty, and False when a deletion
    holds."""
    monkeypatch.setattr(project_store, "_WORKER", [])
    gate = threading.Event()
    project_store.run_in_background(gate.wait, 10)
    assert project_store.drain_deletions(0.1) is False
    gate.set()
    assert project_store.drain_deletions(10) is True


def test_a_failure_reason_keeps_printable_characters_and_is_bounded(tmp_path, project_stores_in_tmp):
    """Re-review item 2: a reason on open is printable and at most 300 characters."""
    store = ProjectStore(tmp_path / "store")
    crafted = "bad\x07" + "y" * 5000
    reason = handlers._failure_reason(RuntimeError(crafted), store)
    assert reason.isprintable()
    assert len(reason) <= 300


async def test_a_crafted_reader_name_refuses_the_file_as_damage(server_url, tmp_path):
    """Re-review item 2: a reader name over 80 characters, or with a control character, is refused as
    damage."""
    payload = tmp_path / "tiny.zzz"
    payload.write_bytes(b"zzz")
    rows = (StoredFile("terrain.zzz", _sha(b"zzz"), 3, None, payload),)
    target = tmp_path / "crafted-reader.coypub"
    coypub.write_document(target, _source_document(rows, format_id="x" * 5000 + "\x07"))
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        reply, _ = await client.call("o", "project.open", {"path": str(target)})
    assert (reply.type, reply.error.code) == ("err", "E_BAD_PARAMS")
    assert (
        reply.error.message
        == "'crafted-reader.coypub' is damaged in table 'source_dataset': a reader name is not usable"
    )


async def test_a_crafted_long_crs_in_a_reopen_warning_is_bounded(server_url, tmp_path):
    """Re-review item 2: a 3,000-character horizontal CRS cannot make a warning longer than the reason's
    limit."""
    las = _write_las(tmp_path / "terrain.las", sample_irregular(LAS_BOX, 8.0, seed=3))
    rows = (StoredFile("terrain.las", _sha(las.read_bytes()), las.stat().st_size, None, las),)
    document = _source_document(rows, format_id="las", name="terrain")
    source = document.sources["s1"]
    long_crs = replace(source.dataset, settings=replace(source.dataset.settings, horizontal_crs="X" * 3000))
    target = tmp_path / "long-crs.coypub"
    coypub.write_document(target, replace(document, sources={"s1": replace(source, dataset=long_crs)}))
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        opened = await client.ok("o", "project.open", {"path": str(target)})
    assert opened["warnings"], "the reread should have failed and said why"
    for warning in opened["warnings"]:
        assert warning.isprintable()
        assert len(warning) <= len("'terrain' is not available: ") + handlers.REASON_LIMIT


async def test_the_shutdown_drain_runs_after_the_server_has_closed(monkeypatch):
    """Re-review item 4 and fourth review V2: closing the server waits for nothing.
    `shutdown_store_work`, which the caller runs after `wait_closed()`, stops the keeper and drains the
    deletions for at most 2 s."""
    calls: list[object] = []
    monkeypatch.setattr(project_store, "stop_keeper", lambda: calls.append("stop"))
    monkeypatch.setattr(
        project_store, "drain_deletions", lambda timeout: calls.append(("drain", timeout)) or True
    )
    srv = await serve(host="127.0.0.1", port=0, allow_no_token=True)
    srv.close()
    await srv.wait_closed()
    assert calls == [], "closing the server must not drain: the sessions' deletions are queued after this"
    shutdown_store_work()
    assert calls == ["stop", ("drain", 2.0)]


async def test_a_session_open_at_shutdown_has_its_store_deleted_before_the_drain_returns(
    tmp_path, project_stores_in_tmp, monkeypatch
):
    """Fourth review V2: the store of a session still connected when the server closes is released when its
    connection ends, inside `wait_closed()`. The drain after that waits for its deletion, which is slow
    here."""
    real_drop = project_store.drop_folder

    def slow_drop(path: Path) -> None:
        time.sleep(0.3)
        real_drop(path)

    monkeypatch.setattr(project_store, "drop_folder", slow_drop)
    source = _write_tif(tmp_path / "terrain.tif")
    srv = await serve(host="127.0.0.1", port=0, allow_no_token=True)
    url = f"ws://127.0.0.1:{srv.sockets[0].getsockname()[1]}"
    try:
        async with connect(url) as ws:
            client = Client(ws)
            await client.new_project()
            await client.ok("i", "import.run", _file_import(source, name="terrain", kind="terrain"))
            assert len(_stores(project_stores_in_tmp)) == 1
            srv.close()  # the session is still connected: the server closes its connection
            await srv.wait_closed()
    finally:
        await srv.wait_closed()
    shutdown_store_work()
    assert _stores(project_stores_in_tmp) == []


def test_a_store_held_by_a_second_process_survives_remove_stale_with_an_old_marker(
    project_stores_in_tmp, monkeypatch
):
    """Re-review item 3: a store whose lock a live subprocess holds is not handed to the deletion, though
    its marker
    is 8 days old. When that process ends the lock is free, and the store is handed over at once.

    The decision is recorded, so the test does not depend on how Windows treats a file another process
    holds."""
    root = project_stores_in_tmp / ("3" * 32)
    (root / "files").mkdir(parents=True)
    old = time.time() - 8 * 24 * 3600
    (root / "marker").touch()
    os.utime(root / "marker", (old, old))
    dropped: list[Path] = []
    monkeypatch.setattr(project_store, "drop_folder", dropped.append)
    holder = subprocess.Popen(
        [sys.executable, "-c", _HOLD_SCRIPT, str(root)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert _read_line(holder.stdout, timeout=30) == "free"  # the other process took the lock
        _age(root, 3600)  # its lock file is made in the folder, so the folder is aged after it
        project_store.remove_stale()
        assert root not in dropped  # held by a live process: not handed to the deletion, whatever its marker
    finally:
        holder.stdin.close()  # the holder reads end-of-file and exits, so its lock is released
        holder.wait(timeout=60)
    _age(root, 3600)
    project_store.remove_stale()
    assert root in dropped


def _read_line(stream, timeout: float) -> str:
    """The next line of `stream`. A holder that prints nothing in time fails the test, it does not hang it
    (fourth review, weak tests)."""
    lines: queue.Queue[str] = queue.Queue()
    threading.Thread(target=lambda: lines.put(stream.readline()), daemon=True).start()
    try:
        return lines.get(timeout=timeout).strip()
    except queue.Empty:
        raise AssertionError(f"the lock holder printed no line within {timeout} s") from None


_HOLD_SCRIPT = (
    "import sys\n"
    "from pathlib import Path\n"
    "from coypu_document import store\n"
    "state, _fd = store.take_lock(Path(sys.argv[1]))\n"
    "print(state, flush=True)\n"
    "sys.stdin.readline()\n"
)


def test_when_the_lock_cannot_be_tried_the_marker_decides(project_stores_in_tmp, monkeypatch):
    """Re-review item 3: a file system without locks falls back to the marker, as before."""
    now = time.time()
    fresh = project_stores_in_tmp / ("4" * 32)
    stale = project_stores_in_tmp / ("5" * 32)
    for folder, age in ((fresh, 3600), (stale, 8 * 24 * 3600)):
        (folder / "files").mkdir(parents=True)
        (folder / "marker").touch()
        os.utime(folder / "marker", (now - age, now - age))
        _age(folder, age)
    monkeypatch.setattr(project_store, "take_lock", lambda root: (project_store.UNAVAILABLE, None))
    project_store.remove_stale(now=now)
    assert not stale.exists()
    assert fresh.is_dir()


def test_the_hourly_sweep_removes_a_closed_store_once_it_can(project_stores_in_tmp, monkeypatch):
    """Re-review item 3: the keeper's hourly sweep deletes a `closed` store as soon as its lock can be
    taken."""
    store = ProjectStore.create()
    real_rename = os.rename

    def locked(source, target):
        raise PermissionError(32, "in use")

    monkeypatch.setattr(project_store.os, "rename", locked)
    store.discard()
    monkeypatch.setattr(project_store.os, "rename", real_rename)  # undoes only the rename
    assert (store.root / "closed").is_file()
    _age(store.root, 120)
    monkeypatch.setattr(project_store, "KEEP_FRESH_EVERY_S", 0.02)
    monkeypatch.setattr(project_store, "_KEEPER", [])
    stop = threading.Event()
    monkeypatch.setattr(project_store, "_STOP_KEEPER", stop)
    project_store.keep_stores_fresh()
    thread = project_store._KEEPER[0]
    deadline = time.time() + 10
    while store.root.exists() and time.time() < deadline:
        time.sleep(0.02)
    project_store.stop_keeper()
    thread.join(5)
    assert not store.root.exists()


@pytest.mark.skipif(sys.platform != "win32", reason="the msvcrt lock branch runs on Windows only")
def test_the_windows_lock_branch_takes_refuses_a_second_holder_and_releases(tmp_path):
    root = tmp_path / "store"
    root.mkdir()
    state, fd = project_store.take_lock(root)
    assert state == project_store.FREE
    try:
        assert project_store.take_lock(root)[0] == project_store.HELD
    finally:
        project_store.release_lock(fd)
    again, fd_again = project_store.take_lock(root)
    assert again == project_store.FREE
    project_store.release_lock(fd_again)


@pytest.mark.skipif(
    sys.platform == "win32", reason="the fcntl lock branch runs on Linux and macOS, in CI only"
)
def test_the_flock_lock_branch_takes_refuses_a_second_holder_and_releases(tmp_path):
    root = tmp_path / "store"
    root.mkdir()
    state, fd = project_store.take_lock(root)
    assert state == project_store.FREE
    try:
        assert project_store.take_lock(root)[0] == project_store.HELD
    finally:
        project_store.release_lock(fd)
    again, fd_again = project_store.take_lock(root)
    assert again == project_store.FREE
    project_store.release_lock(fd_again)


@pytest.mark.skipif(sys.platform != "win32", reason="the 259-character limit is a Windows path limit")
async def test_an_alias_path_over_259_characters_refuses_the_import_on_windows(
    server_url, tmp_path, project_stores_in_tmp
):
    """Re-review item 4: on Windows an alias path longer than 259 characters refuses the import, naming the
    file."""
    long_name = "a" * 150 + ".las"
    las = _write_las(tmp_path / long_name, sample_irregular(LAS_BOX, 8.0, seed=3))
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        reply, _ = await client.call("i", "import.run", _file_import(las))
    assert (reply.type, reply.error.code) == ("err", "E_BAD_PARAMS")
    assert reply.error.message == f"'{long_name}' has too long a name for the project's working store"


def _vrt_over(raster: Path) -> bytes:
    """A VRT of the 40 by 40 grid `raster`. GDAL reads a VRT by its content, so a file of this content,
    under any name, names the raster it reads (fourth review, V1)."""
    return (
        '<VRTDataset rasterXSize="40" rasterYSize="40"><SRS>EPSG:5514</SRS>'
        "<GeoTransform>-746900, 1, 0, -1024460, 0, -1</GeoTransform>"
        '<VRTRasterBand dataType="Float32" band="1"><SimpleSource>'
        f'<SourceFilename relativeToVRT="0">{raster.as_posix()}</SourceFilename><SourceBand>1</SourceBand>'
        '<SrcRect xOff="0" yOff="0" xSize="40" ySize="40"/><DstRect xOff="0" yOff="0" xSize="40" ySize="40"/>'
        "</SimpleSource></VRTRasterBand></VRTDataset>"
    ).encode()


def test_the_driver_of_a_raster_is_the_one_its_extension_names():
    """Fourth review, V1: a raster is read with the driver its extension names, whatever the case of the
    extension, and an extension no raster driver is named for is refused."""
    assert runner.raster_driver(Path("a.TIF")) == "GTiff"
    assert runner.raster_driver(Path("a.tiff")) == "GTiff"
    assert runner.raster_driver(Path("a.Jpg")) == "JPEG"
    assert runner.raster_driver(Path("a.jpeg")) == "JPEG"
    assert runner.raster_driver(Path("a.PNG")) == "PNG"
    with pytest.raises(ValueError):
        runner.raster_driver(Path("a.vrt"))


async def test_a_stored_tif_that_is_a_vrt_opens_unavailable_and_its_heights_reach_no_tile(
    server_url, tmp_path, project_stores_in_tmp
):
    """Fourth review, V1 (security): a `.tif` row whose bytes are a VRT naming another raster. Read as a
    GeoTIFF it is refused, so the source opens unavailable, its reason names no path, and no tile holds the
    other raster's heights."""
    grid = _write_tif(tmp_path / "grid.tif", nodata=None)
    stored = tmp_path / "stored" / "terrain.tif"
    stored.parent.mkdir()
    stored.write_bytes(_vrt_over(grid))
    row = StoredFile("terrain.tif", _sha(stored.read_bytes()), stored.stat().st_size, None, stored)
    target = tmp_path / "vrt.coypub"
    coypub.write_document(target, _source_document((row,), format_id="geotiff"))
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        opened = await client.ok("o", "project.open", {"path": str(target)})
        listing = await client.ok("ls", "terrain.tiles", {"level": 0})
    (warning,) = [w for w in opened["warnings"] if w.startswith("'terrain' is not available: ")]
    assert str(tmp_path) not in warning
    assert project_stores_in_tmp.name not in warning  # in any spelling of the path
    assert "terrain.tif" in warning
    assert listing["tiles"] == []


async def test_a_tif_that_is_a_vrt_is_refused_at_import_with_no_working_path(
    server_url, tmp_path, project_stores_in_tmp
):
    """Fourth review, V1: the same file is refused at import, and the refusal names the file, not its working
    copy."""
    grid = _write_tif(tmp_path / "grid.tif")
    vrt = tmp_path / "vrt" / "terrain.tif"
    vrt.parent.mkdir()
    vrt.write_bytes(_vrt_over(grid))
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        request = _file_import(vrt, name="terrain", kind="terrain", format_id="geotiff")
        reply, _ = await client.call("i", "import.run", request)  # named: the driver pin refuses it
    assert (reply.type, reply.error.code) == ("err", "E_BAD_PARAMS")
    assert reply.error.message.startswith("'terrain.tif' is not a readable raster: ")
    assert project_stores_in_tmp.name not in reply.error.message  # in any spelling of the path


async def test_a_png_holding_a_geotiff_is_refused_at_import(server_url, tmp_path, project_stores_in_tmp):
    """Fourth review, V1: the driver is pinned, so a GeoTIFF under a `.png` name is not read as an image."""
    picture = tmp_path / "picture" / "terrain.png"
    picture.parent.mkdir()
    picture.write_bytes(_write_tif(tmp_path / "grid.tif").read_bytes())
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        reply, _ = await client.call("i", "import.run", _file_import(picture, name="terrain", kind="imagery"))
    assert (reply.type, reply.error.code) == ("err", "E_BAD_PARAMS")
    assert reply.error.message.startswith("'terrain.png' is not a readable image: ")
    assert project_stores_in_tmp.name not in reply.error.message  # in any spelling of the path


async def test_a_listed_file_the_store_does_not_hold_leaves_its_source_unavailable(
    server_url, tmp_path, project_stores_in_tmp, monkeypatch
):
    """Fourth review, V1, defence in depth: a source reopens only when GDAL lists nothing beside its working
    copy that the store does not hold. Here the list is replaced by a file of another folder, and the reason
    names the recorded file and no path."""
    monkeypatch.setattr(handlers, "stored_payloads", lambda *args, **kwargs: (None, None))  # T-181: re-read
    grid = _write_tif(tmp_path / "grid.tif")
    target = tmp_path / "gate.coypub"
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("i", "import.run", _file_import(grid, name="grid", kind="terrain"))
        await client.ok("s", "project.save", {"path": str(target)})
    elsewhere = tmp_path / "elsewhere" / "grid.tfw"
    elsewhere.parent.mkdir()
    elsewhere.write_text(_world_file(-746899.5, -1024460.5), encoding="ascii")
    monkeypatch.setattr(runner, "companions_beside", lambda path: (elsewhere,))
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        opened = await client.ok("o", "project.open", {"path": str(target)})
    (warning,) = [w for w in opened["warnings"] if w.startswith("'grid' is not available: ")]
    assert "'grid.tif' lists a file beside it that the project does not hold" in warning
    assert str(tmp_path) not in warning
    assert project_stores_in_tmp.name not in warning  # in any spelling of the path


async def test_a_reader_refusal_that_names_its_working_copy_names_the_file_instead(
    server_url, tmp_path, project_stores_in_tmp, monkeypatch
):
    """Fourth review, V1: a refusal raised while a working copy is read names the file it was imported with,
    not the copy's path. The handler maps the `ValueError` to `E_BAD_PARAMS`."""
    grid = _write_tif(tmp_path / "grid.tif")

    def naming_refusal(reader, path):
        raise ValueError(f"'{path.name}' is not a readable raster: the library said no at {path}")

    monkeypatch.setattr(runner, "_inspect", naming_refusal)
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        reply, _ = await client.call("i", "import.run", _file_import(grid, name="grid", kind="terrain"))
    assert (reply.type, reply.error.code) == ("err", "E_BAD_PARAMS")
    assert reply.error.message == "'grid.tif' is not a readable raster: the library said no at grid.tif"
    assert project_stores_in_tmp.name not in reply.error.message
