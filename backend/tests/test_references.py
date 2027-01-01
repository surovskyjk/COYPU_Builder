"""T-312 Part A (ADR 0032): external references. A source's files are embedded or linked; a linked file is
read in place, its content decides, and a project never takes another content silently or loses what it held.

`computer` moves the test to another computer: its own settings and its own reading cache."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import shutil
import sqlite3
import threading
import time
from contextlib import closing
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin

from coypu_cli.__main__ import main
from coypu_document import coypub, readings, working_copy
from coypu_io_gis.sources import runner
from coypu_protocol import paths
from coypu_server import handlers, reference_files, reference_imports
from fixtures.synthetic.project_wire import FIXTURES, LAS_BOX, _write_las
from fixtures.synthetic.terrain import sample_irregular
from test_context_vector_b import _polygon_shapefile
from test_document_edits import Wire
from test_dxf_attach import write_drawing
from test_import_undo import _journal, _table_dump
from test_project_sources import isolated_providers  # noqa: F401 (the provider cache is private to the test)
from timing_budget import assert_median_within_budget, measuring

SETTINGS = {"horizontal_crs": "EPSG:5514"}
CONTENT_TABLES = ("source_dataset", "source_object", "file_body", "blob")
"""What a source holds beside its file rows."""


@pytest.fixture(autouse=True)
def first_computer(monkeypatch, tmp_path):
    computer(monkeypatch, tmp_path, "first")


def computer(monkeypatch, tmp_path: Path, name: str) -> None:
    monkeypatch.setenv(paths.HOME_ENV, str(tmp_path / f"computer-{name}"))


LIVE: list[Wire] = []


@pytest.fixture(autouse=True)
async def ended_sessions():
    yield
    await _end()


async def _end() -> None:
    """The sessions so far end, so the next one gets the project's lock."""
    while LIVE:
        wire = LIVE.pop()
        await _settled(wire)
        handlers.release_project(wire.session.project)


async def _new() -> Wire:
    wire = Wire()
    LIVE.append(wire)
    await wire.ok("project.new", {"crs": "EPSG:5514"})
    return wire


async def _open(path: Path) -> Wire:
    await _end()
    wire = Wire()
    LIVE.append(wire)
    await wire.ok("project.open", {"path": str(path)})
    await _settled(wire)
    return wire


async def _step(wire: Wire, method: str) -> None:
    """An undo or a redo, and the check of files it brought back."""
    await wire.ok(f"history.{method}")
    await _settled(wire)


async def _settled(wire: Wire) -> None:
    """The check that follows an open has ended."""
    if wire.session.reference_checks:
        await asyncio.wait(set(wire.session.reference_checks))


def _las(path: Path, seed: int = 3, spacing: float = 25.0) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    return _write_las(path, sample_irregular(LAS_BOX, spacing, seed=seed))


async def _import(wire: Wire, *files: Path, **params: Any) -> str:
    """Imports the files and returns the source's id."""
    answer = await wire.ok(
        "import.run",
        {"paths": [str(file) for file in files], "kind": "terrain", "settings": SETTINGS, **params},
    )
    return answer["source_id"]


async def _reference(wire: Wire, source_id: str) -> dict[str, Any]:
    listed = await wire.ok("reference.list")
    return next(item for item in listed["references"] if item["source_id"] == source_id)


async def _state(wire: Wire, source_id: str) -> str:
    return (await _reference(wire, source_id))["state"]


async def _available(wire: Wire, source_id: str) -> bool:
    listed = await wire.ok("source.list")
    return next(item for item in listed["sources"] if item["id"] == source_id)["available"]


async def _tiles(wire: Wire) -> dict[tuple[int, int], list[bytes]]:
    """Every terrain tile of the finest level, byte for byte."""
    listing = await wire.ok("terrain.tiles", {"level": 0})
    tiles = {}
    for info in listing["tiles"]:
        params = {"level": 0, "ix": info["ix"], "iy": info["iy"], "revision": listing["revision"]}
        reply, blobs, _events = await wire.call("terrain.tile", params)
        assert reply.type == "res", reply.error
        tiles[(info["ix"], info["iy"])] = [blobs[name].tobytes() for name in sorted(blobs)]
    assert tiles
    return tiles


def _dump(path: Path, tables: tuple[str, ...] = CONTENT_TABLES) -> dict[str, list]:
    return _table_dump(path, tables)


def _file_rows(path: Path) -> list[tuple]:
    with closing(sqlite3.connect(path)) as conn:
        columns = "name, sha256, size, body IS NULL, storage, root, path"
        return conn.execute(f"SELECT {columns} FROM source_file ORDER BY source_id, ordinal").fetchall()


def _bodies(path: Path) -> dict[str, bytes]:
    with closing(sqlite3.connect(path)) as conn:
        return {sha: bytes(data) for sha, data in conn.execute("SELECT sha256, data FROM file_body")}


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# --- import -------------------------------------------------------------------------------------------------


async def test_auto_embeds_up_to_the_limit_and_links_above_it(monkeypatch, tmp_path):
    las = _las(tmp_path / "data" / "ground.las")
    size = las.stat().st_size
    wire = await _new()
    asked = {"paths": [str(las)], "kind": "terrain"}
    inspected = await wire.ok("import.inspect", asked)
    assert (inspected["bytes"], inspected["storage"]) == (size, "embedded")
    monkeypatch.setattr(reference_imports, "LINK_ABOVE_BYTES", size)
    assert (await wire.ok("import.inspect", asked))["storage"] == "embedded"  # the limit itself is embedded
    small = await _import(wire, las)
    monkeypatch.setattr(reference_imports, "LINK_ABOVE_BYTES", size - 1)
    assert (await wire.ok("import.inspect", asked))["storage"] == "linked"
    large = await _import(wire, las)
    assert (await _reference(wire, small))["storage"] == "embedded"
    linked = await _reference(wire, large)
    assert (linked["storage"], linked["state"], linked["stored_bytes"]) == ("linked", "ok", 0)
    assert linked["files"][0]["sha256"] == _sha(las)


async def test_a_linked_import_shows_the_same_ground_and_keeps_no_byte_of_the_file(tmp_path):
    las = _las(tmp_path / "data" / "ground.las")
    embedded, linked = await _new(), await _new()
    await _import(embedded, las, storage="embedded")
    source = await _import(linked, las, storage="linked")
    assert await _tiles(embedded) == await _tiles(linked)
    target = tmp_path / "linked.coypub"
    await linked.ok("project.save", {"path": str(target)})
    assert _bodies(target) == {}
    assert _file_rows(target) == [
        ("ground.las", _sha(las), las.stat().st_size, 1, "linked", "project", "data/ground.las")
    ]
    before = await _tiles(linked)
    again = await _open(target)
    assert await _tiles(again) == before
    assert await _state(again, source) == "ok"


async def test_a_copy_beside_the_project_is_made_and_removed_again_when_the_import_fails(tmp_path):
    las = _las(tmp_path / "elsewhere" / "ground.las")
    wire = await _new()
    beside = {"storage": "linked", "place": "beside"}
    refusal = await wire.refused(
        "import.run",
        {
            "paths": [str(las)],
            "kind": "terrain",
            "settings": SETTINGS,
            **beside,
        },
    )
    assert "save the project" in refusal.lower()
    target = tmp_path / "work" / "survey.coypub"
    target.parent.mkdir()
    await wire.ok("project.save", {"path": str(target)})
    source = await _import(wire, las, **beside)
    copied = target.parent / "survey_files" / "ground.las"
    assert copied.read_bytes() == las.read_bytes()
    assert (await _reference(wire, source))["files"][0]["path"] == "survey_files/ground.las"
    other = _las(tmp_path / "other" / "ground.las", seed=8)  # another content of the same name
    second = await _import(wire, other, **beside)
    assert (await _reference(wire, second))["files"][0]["path"] == "survey_files/2/ground.las"
    assert copied.read_bytes() == las.read_bytes()
    broken = tmp_path / "broken.las"
    broken.write_bytes(b"LASF" + b"\0" * 400)
    held = sorted(target.parent.rglob("*"))
    await wire.refused(
        "import.run",
        {
            "paths": [str(broken)],
            "kind": "terrain",
            "settings": SETTINGS,
            **beside,
        },
    )
    assert sorted(target.parent.rglob("*")) == held


@pytest.mark.parametrize("storage", ["embedded", "linked"])
async def test_a_source_read_again_keeps_its_storage_whatever_its_size(monkeypatch, tmp_path, storage):
    las = _las(tmp_path / "data" / "ground.las")
    wire = await _new()
    source = await _import(wire, las, storage=storage)
    limit = 1000 if storage == "embedded" else 10**9  # the size alone would choose the other one
    monkeypatch.setattr(reference_imports, "LINK_ABOVE_BYTES", limit)
    _las(las, seed=9)
    assert await _import(wire, las, reimport_of=source) == source
    assert (await _reference(wire, source))["storage"] == storage


@pytest.mark.parametrize("extra", [{"storage": "cloud"}, {"place": "somewhere"}])
async def test_an_unknown_storage_or_place_is_refused(tmp_path, extra):
    las = _las(tmp_path / "ground.las")
    wire = await _new()
    await wire.refused("import.run", {"paths": [str(las)], "kind": "terrain", "settings": SETTINGS, **extra})


async def test_a_file_that_changes_while_it_is_read_is_not_imported(monkeypatch, tmp_path):
    las = _las(tmp_path / "ground.las")
    wire = await _new()
    real = runner.clip_polygon

    def read(*args, **kwargs):
        result = real(*args, **kwargs)
        with las.open("ab") as handle:
            handle.write(b"more")
        return result

    monkeypatch.setattr(runner, "clip_polygon", read)
    message = await wire.refused(
        "import.run", {"paths": [str(las)], "kind": "terrain", "settings": SETTINGS, "storage": "linked"}
    )
    assert "changed" in message and wire.project.sources == {}


@pytest.mark.parametrize("name", ["broken.las", "broken.tif"])
async def test_the_refusal_of_a_linked_file_names_no_folder(tmp_path, name):
    """The reader reads the user's own file, so its reason would name the folder."""
    broken = tmp_path / "private place" / name
    broken.parent.mkdir()
    broken.write_bytes(b"LASF" + b"\0" * 400)
    wire = await _new()
    params = {"paths": [str(broken)], "kind": "terrain", "settings": SETTINGS, "storage": "linked"}
    params["format_id"] = "las" if name.endswith("las") else "geotiff"
    reply, _blobs, _events = await wire.call("import.run", params)
    assert reply.type == "err"
    assert "private place" not in repr(reply.error) and tmp_path.name not in repr(reply.error)


# --- embed and link -----------------------------------------------------------------------------------------


async def test_link_and_embed_give_the_same_bytes_and_records_with_their_undo(tmp_path):
    las = _las(tmp_path / "data" / "ground.las")
    original = las.read_bytes()
    wire = await _new()
    source = await _import(wire, las, storage="embedded")
    target = tmp_path / "work" / "p.coypub"
    target.parent.mkdir()
    await wire.ok("project.save", {"path": str(target)})
    before, ground = _dump(target), await _tiles(wire)
    rows = _file_rows(target)

    answer = await wire.ok("reference.set_storage", {"source_id": source, "storage": "linked"})
    assert (answer["storage"], answer["state"]) == ("linked", "ok")
    copied = target.parent / "p_files" / "ground.las"
    assert copied.read_bytes() == original
    await wire.ok("project.save")
    assert _bodies(target) == {}, "the bytes the link holds are swept although the history names them"
    linked = _dump(target)
    assert linked["source_dataset"] == before["source_dataset"]
    assert linked["source_object"] == before["source_object"]
    assert await _tiles(wire) == ground

    await wire.ok("reference.set_storage", {"source_id": source, "storage": "embedded"})
    await wire.ok("project.save")
    assert _dump(target) == before and _file_rows(target) == rows
    assert _bodies(target) == {_sha(las): original}

    # and each step back and forth, in a session that opened the file
    wire = await _open(target)
    for expected in ("linked", "embedded"):
        await _step(wire, "undo")
        assert (await _reference(wire, source))["storage"] == expected
        assert await _tiles(wire) == ground
    for expected in ("linked", "embedded"):
        await _step(wire, "redo")
        assert (await _reference(wire, source))["storage"] == expected
        assert await _tiles(wire) == ground
    await wire.ok("project.save")
    assert _dump(target) == before
    assert [command for command, _label in _journal(target)][-2:] == ["reference.set_storage"] * 2


async def test_the_undo_of_a_link_after_a_save_takes_the_bytes_from_the_link_or_refuses(tmp_path):
    las = _las(tmp_path / "data" / "ground.las")
    wire = await _new()
    source = await _import(wire, las, storage="embedded")
    target = tmp_path / "p.coypub"
    await wire.ok("project.save", {"path": str(target)})
    before = _dump(target)
    await wire.ok("reference.set_storage", {"source_id": source, "storage": "linked"})
    await wire.ok("project.save")
    copied = tmp_path / "p_files" / "ground.las"
    away = tmp_path / "away.las"
    copied.rename(away)
    wire = await _open(target)
    las.unlink()
    document = wire.project.revision
    message = await wire.refused("history.undo")
    assert "ground.las" in message and str(tmp_path) not in message
    assert (await _reference(wire, source))["storage"] == "linked"
    assert wire.project.revision == document
    away.rename(copied)
    await _step(wire, "undo")
    assert (await _reference(wire, source))["storage"] == "embedded"
    copied.unlink()  # the project has them again
    await wire.ok("project.save")
    assert _dump(target) == before
    again = await _open(target)
    assert await _available(again, source)


async def test_the_undo_of_an_embedded_import_that_is_linked_now_and_its_redo(tmp_path):
    las = _las(tmp_path / "data" / "ground.las")
    wire = await _new()
    source = await _import(wire, las, storage="embedded")
    ground = await _tiles(wire)
    target = tmp_path / "p.coypub"
    await wire.ok("project.save", {"path": str(target)})
    await wire.ok("reference.set_storage", {"source_id": source, "storage": "linked"})
    await wire.ok("project.save")
    wire = await _open(target)
    await _step(wire, "undo")
    await _step(wire, "undo")
    assert wire.project.sources == {}
    await _step(wire, "redo")
    assert (await _reference(wire, source))["storage"] == "embedded" and await _tiles(wire) == ground
    await _step(wire, "redo")
    assert (await _reference(wire, source))["storage"] == "linked" and await _tiles(wire) == ground


@pytest.mark.parametrize("lost", ["changed", "missing"])
async def test_the_bytes_of_a_changed_or_missing_link_are_not_swept(tmp_path, lost):
    """The project keeps what no link holds any more: a save after the link changed loses nothing."""
    las = _las(tmp_path / "data" / "ground.las")
    wire = await _new()
    source = await _import(wire, las, storage="embedded")
    target = tmp_path / "p.coypub"
    await wire.ok("project.save", {"path": str(target)})
    await wire.ok("reference.set_storage", {"source_id": source, "storage": "linked"})
    copied = tmp_path / "p_files" / "ground.las"
    if lost == "changed":
        copied.write_bytes(copied.read_bytes() + b"x")
    else:
        copied.unlink()
    await wire.ok("project.save")
    assert _bodies(target) == {_sha(las): las.read_bytes()}
    wire = await _open(target)
    assert await _state(wire, source) == lost
    las.unlink()
    await _step(wire, "undo")
    assert (await _reference(wire, source))["storage"] == "embedded"


async def test_the_last_copy_goes_only_after_the_whole_linked_file_was_read(tmp_path):
    """Its size and time are those of the last look, and its content is not: the project keeps the bytes."""
    las = _las(tmp_path / "data" / "ground.las")
    wire = await _new()
    source = await _import(wire, las, storage="embedded")
    target = tmp_path / "p.coypub"
    await wire.ok("project.save", {"path": str(target)})
    await wire.ok("reference.set_storage", {"source_id": source, "storage": "linked"})
    copied = tmp_path / "p_files" / "ground.las"
    before = copied.stat()
    body = copied.read_bytes()
    copied.write_bytes(body[:-1] + bytes([body[-1] ^ 1]))
    os.utime(copied, ns=(before.st_atime_ns, before.st_mtime_ns))
    assert copied.stat().st_mtime_ns == before.st_mtime_ns
    await wire.ok("project.save")
    assert _bodies(target) == {_sha(las): las.read_bytes()}


async def test_a_link_that_goes_away_between_the_check_and_the_rename_keeps_its_bytes(monkeypatch, tmp_path):
    """The last look is just before the new file takes the project's name."""
    las = _las(tmp_path / "data" / "ground.las")
    body = las.read_bytes()
    wire = await _new()
    source = await _import(wire, las, storage="embedded")
    target = tmp_path / "p.coypub"
    await wire.ok("project.save", {"path": str(target)})
    las.unlink()
    await wire.ok("reference.set_storage", {"source_id": source, "storage": "linked"})
    linked = tmp_path / "p_files" / "ground.las"
    real = coypub.sync_file
    writes = []

    def between(path):
        real(path)
        if not writes:
            linked.write_bytes(b"a new survey, half synchronised")
        writes.append(path)

    monkeypatch.setattr(coypub, "sync_file", between)
    await wire.ok("project.save")
    assert len(writes) == 2, "the project is written again, with the bytes"
    assert _bodies(target) == {hashlib.sha256(body).hexdigest(): body}
    assert [path.name for path in tmp_path.iterdir() if ".tmp-" in path.name] == []
    await _step(wire, "undo")
    assert (await _reference(wire, source))["storage"] == "embedded"


async def test_a_link_that_goes_away_right_after_the_rename_keeps_its_bytes_in_the_session(
    monkeypatch, tmp_path
):
    las = _las(tmp_path / "data" / "ground.las")
    body = las.read_bytes()
    wire = await _new()
    source = await _import(wire, las, storage="embedded")
    target = tmp_path / "p.coypub"
    await wire.ok("project.save", {"path": str(target)})
    await wire.ok("reference.set_storage", {"source_id": source, "storage": "linked"})
    real = coypub.replace_file

    def replaced(temporary, path, before_try=None):
        real(temporary, path, before_try)
        (tmp_path / "p_files" / "ground.las").unlink()

    monkeypatch.setattr(coypub, "replace_file", replaced)
    await wire.ok("project.save")
    monkeypatch.setattr(coypub, "replace_file", real)
    await wire.ok("reference.set_info", {"source_id": source, "info": {"note": "x"}})
    await wire.ok("project.save")
    assert _bodies(target) == {hashlib.sha256(body).hexdigest(): body}, "the next save puts them back"


async def test_a_file_that_a_link_writes_is_on_the_disk_before_it_has_its_name(monkeypatch, tmp_path):
    wire = await _new()
    source = await _import(wire, _las(tmp_path / "data" / "ground.las"), storage="embedded")
    await wire.ok("project.save", {"path": str(tmp_path / "p.coypub")})
    real = coypub.sync_file
    flushed = []

    def flush(path):
        flushed.append((path.parent.name, (tmp_path / "p_files" / "ground.las").exists()))
        real(path)

    monkeypatch.setattr(coypub, "sync_file", flush)
    await wire.ok("reference.set_storage", {"source_id": source, "storage": "linked"})
    assert flushed == [("p_files", False)]


async def test_the_bytes_the_project_still_holds_serve_embed_and_pack(monkeypatch, tmp_path):
    """The user's file is gone. The project has its bytes for the undo, so the user can get at them."""
    las = _las(tmp_path / "data" / "ground.las")
    body = las.read_bytes()
    wire = await _new()
    target = tmp_path / "p.coypub"
    await wire.ok("project.save", {"path": str(target)})
    source = await _import(wire, las, storage="linked")
    ground = await _tiles(wire)
    await wire.ok("reference.set_storage", {"source_id": source, "storage": "embedded"})
    await wire.ok("project.save")
    las.unlink()
    await _step(wire, "undo")
    assert await _state(wire, source) == "missing", "the state is not the one from before the embed"
    await wire.ok("reference.set_info", {"source_id": source, "info": {"note": "x"}})
    await wire.ok("project.save")
    assert set(_bodies(target).values()) == {body}
    for form in ("folder", "single"):
        out = tmp_path / {"folder": "pack", "single": "pack.coypub"}[form]
        answer = await wire.ok("project.pack", {"path": str(out), "form": form})
        assert answer["left_out"] == []
    assert next((tmp_path / "pack").rglob("*.las")).read_bytes() == body
    assert set(_bodies(tmp_path / "pack.coypub").values()) == {body}

    computer(monkeypatch, tmp_path, "second")
    await _end()
    with closing(sqlite3.connect(target)) as conn:  # without a reading, nothing is shown until the embed
        conn.execute("DELETE FROM blob")
        conn.commit()
    wire = await _open(target)
    assert not await _available(wire, source)
    answer = await wire.ok("reference.set_storage", {"source_id": source, "storage": "embedded"})
    assert answer["state"] == "embedded" and await _available(wire, source)
    assert await _tiles(wire) == ground
    await wire.ok("project.save")
    again = await _open(target)
    assert await _tiles(again) == ground


async def test_one_damaged_history_entry_does_not_block_a_save(tmp_path):
    target, _las_file, source, ground = await _linked_project(tmp_path)
    await _end()
    with closing(sqlite3.connect(target)) as conn:
        conn.execute("UPDATE history SET change_set = substr(change_set, 1, length(change_set) - 40)")
        conn.commit()
    wire = await _open(target)
    await wire.ok("reference.set_info", {"source_id": source, "info": {"note": "x"}})
    await wire.ok("project.save")
    other = tmp_path / "other" / "q.coypub"
    other.parent.mkdir()
    await wire.ok("project.save", {"path": str(other)})
    wire = await _open(other)
    assert await _state(wire, source) == "ok" and await _tiles(wire) == ground


async def test_a_project_shrinks_when_a_source_is_linked(tmp_path):
    las = _las(tmp_path / "data" / "ground.las", spacing=5.0)
    size = las.stat().st_size
    assert size > 2 * working_copy.VACUUM_BYTES
    wire = await _new()
    source = await _import(wire, las, storage="embedded")
    target = tmp_path / "p.coypub"
    await wire.ok("project.save", {"path": str(target)})
    before = target.stat().st_size
    await wire.ok("reference.set_storage", {"source_id": source, "storage": "linked"})
    await wire.ok("project.save")
    assert target.stat().st_size < before - size
    assert wire.project.working.path.stat().st_size < before - size


async def test_a_save_looks_only_at_links_whose_bytes_the_project_still_holds(monkeypatch, tmp_path):
    target, _las_file, _source, _ground = await _linked_project(tmp_path)
    wire = await _open(target)
    looked: list[str] = []
    real = reference_files.Looker.look
    monkeypatch.setattr(
        reference_files.Looker, "look", lambda self, file: (looked.append(file.name), real(self, file))[1]
    )
    await wire.ok("project.save")
    assert looked == []


async def test_a_save_that_fails_half_way_takes_no_bytes_away(monkeypatch, tmp_path):
    las = _las(tmp_path / "data" / "ground.las")
    wire = await _new()
    source = await _import(wire, las, storage="embedded")
    target = tmp_path / "p.coypub"
    await wire.ok("project.save", {"path": str(target)})
    old = target.read_bytes()
    await wire.ok("reference.set_storage", {"source_id": source, "storage": "linked"})
    real = os.replace

    def fails(source_path, target_path, *args, **kwargs):
        if Path(target_path) == target:
            raise PermissionError(13, "the file is in use")
        return real(source_path, target_path, *args, **kwargs)

    monkeypatch.setattr(os, "replace", fails)
    reply, _blobs, _events = await wire.call("project.save")
    assert reply.type == "err"
    assert target.read_bytes() == old
    assert set(_bodies(wire.project.working.path)) == {_sha(las)}
    monkeypatch.setattr(os, "replace", real)
    shutil.rmtree(tmp_path / "p_files")
    await _step(wire, "undo")
    assert (await _reference(wire, source))["storage"] == "embedded"


async def test_a_folder_that_holds_another_content_is_refused_and_left_alone(tmp_path):
    las = _las(tmp_path / "data" / "ground.las")
    wire = await _new()
    source = await _import(wire, las, storage="embedded")
    folder = tmp_path / "shared"
    folder.mkdir()
    (folder / "ground.las").write_bytes(b"somebody's")
    params = {"source_id": source, "storage": "linked"}
    unsaved = await wire.refused("reference.set_storage", params)
    assert "save the project" in unsaved.lower()
    await wire.refused("reference.set_storage", {**params, "folder": str(folder)})
    assert [p.name for p in folder.iterdir()] == ["ground.las"]
    assert (folder / "ground.las").read_bytes() == b"somebody's"
    assert (await _reference(wire, source))["storage"] == "embedded"
    await wire.refused("reference.set_storage", {**params, "folder": "shared"})
    await wire.refused("reference.set_storage", {**params, "storage": "embedded"})
    await wire.refused("reference.set_storage", {**params, "source_id": "nobody"}, "E_NOT_FOUND")


# --- the storage does not know the kind ---------------------------------------------------------------------


def _image(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    pixels = np.random.default_rng(5).integers(0, 255, (3, 40, 50), dtype=np.uint8)
    place = from_origin(-746500.0, -1025000.0, 2.0, 2.0)
    with rasterio.open(path, "w", driver="PNG", width=50, height=40, count=3, dtype="uint8") as out:
        out.write(pixels)
    path.with_suffix(".pgw").write_bytes(
        f"{place.a}\n0\n0\n{place.e}\n{place.c + 1}\n{place.f - 1}\n".encode()
    )
    return path


async def test_an_image_travels_with_its_world_file_and_is_read_in_place(tmp_path):
    image = _image(tmp_path / "data" / "photo.png")
    wire = await _new()
    held = {path.name: path.read_bytes() for path in image.parent.iterdir()}
    source = await _import(wire, image, storage="linked", kind="imagery")
    assert {path.name: path.read_bytes() for path in image.parent.iterdir()} == held
    reference = await _reference(wire, source)
    assert [file["name"] for file in reference["files"]] == ["photo.png", "photo.pgw"]
    target = tmp_path / "p.coypub"
    await wire.ok("project.save", {"path": str(target)})
    await wire.ok("reference.set_storage", {"source_id": source, "storage": "embedded"})
    await wire.ok("project.save")
    assert set(_bodies(target)) == {_sha(image), _sha(image.with_suffix(".pgw"))}
    await _step(wire, "undo")
    assert await _state(wire, source) == "ok"
    image.with_suffix(".pgw").unlink()
    listed = await wire.ok("reference.check", {})
    (item,) = listed["references"]
    assert item["state"] == "missing"
    assert {file["name"]: file["state"] for file in item["files"]} == {
        "photo.png": "ok",
        "photo.pgw": "missing",
    }


def _shapefile(folder: Path) -> Path:
    return _polygon_shapefile(folder)


def _drawing(folder: Path) -> Path:
    write_drawing(folder / "plan.dxf")
    return folder / "plan.dxf"


def _ifc(folder: Path) -> Path:
    return Path(shutil.copy(FIXTURES / "ifc" / "context_ifc4_georef.ifc", folder))


@pytest.mark.parametrize(
    "make, kind, settings",
    [
        (_shapefile, "buildings", {"horizontal_crs": "EPSG:4326"}),
        (_drawing, "basemap", SETTINGS),
        (_ifc, "models", {}),
    ],
    ids=["shapefile", "drawing", "ifc"],
)
async def test_every_kind_is_linked_read_elsewhere_and_embedded(monkeypatch, tmp_path, make, kind, settings):
    folder = tmp_path / "data"
    folder.mkdir()
    path = make(folder)
    embedded, linked = await _new(), await _new()
    params = {"kind": kind, "settings": settings}
    first = embedded.project.sources[await _import(embedded, path, storage="embedded", **params)]
    source = await _import(linked, path, storage="linked", **params)
    products = first.reading.product_ids()
    assert products and linked.project.sources[source].reading.product_ids() == products
    target = tmp_path / "p.coypub"
    await linked.ok("project.save", {"path": str(target)})
    records = _dump(target)
    assert _bodies(target) == {}

    computer(monkeypatch, tmp_path, "second")  # nothing in its cache: the open reads the file in place
    wire = await _open(target)
    assert await _available(wire, source) and await _state(wire, source) == "ok"
    assert set(readings.get(products)) == set(products), "the second reading is the first, byte for byte"
    await wire.ok("reference.set_storage", {"source_id": source, "storage": "embedded"})
    await wire.ok("project.save")
    assert set(_bodies(target)) == {file.sha256 for file in first.files}
    after = _dump(target)
    assert after["source_dataset"] == records["source_dataset"]
    assert after["source_object"] == records["source_object"]
    await _step(wire, "undo")
    await wire.ok("project.save")
    assert _bodies(target) == {} and _dump(target) == records


async def test_a_mask_that_appears_beside_a_linked_image_makes_it_changed(tmp_path):
    """GDAL reads companions in place, so a new one changes the reading though the image has its bytes."""
    image = _image(tmp_path / "data" / "photo.png")
    wire = await _new()
    source = await _import(wire, image, storage="linked", kind="imagery")
    (image.parent / "photo.png.aux.xml").write_bytes(b"<PAMDataset></PAMDataset>")
    await wire.ok("reference.check", {})
    reference = await _reference(wire, source)
    assert (reference["state"], reference["files"][0]["reason_key"]) == ("changed", "reference.file_beside")


# --- changed, missing and moved files -----------------------------------------------------------------------


async def _linked_project(tmp_path: Path, folder: str = "data") -> tuple[Path, Path, str, dict]:
    """A saved project beside its linked file: both paths, the source and its ground."""
    las = _las(tmp_path / folder / "ground.las")
    wire = await _new()
    source = await _import(wire, las, storage="linked")
    target = tmp_path / "p.coypub"
    await wire.ok("project.save", {"path": str(target)})
    return target, las, source, await _tiles(wire)


async def test_a_changed_file_keeps_the_old_ground_until_it_is_reloaded(tmp_path):
    target, las, source, ground = await _linked_project(tmp_path)
    old = las.read_bytes()
    _las(las, seed=9)
    wire = await _open(target)
    assert await _state(wire, source) == "changed" and await _tiles(wire) == ground
    assert (await _reference(wire, source))["files"][0]["reason_key"] == "reference.file_changed"
    reply, _blobs, events = await wire.call("reference.reload", {"source_id": source})
    assert reply.type == "res", reply.error
    assert reply.result["reference"]["state"] == "ok"
    assert reply.result["added"] + reply.result["changed"] + reply.result["removed"] > 0
    assert "document.changed" in [event.method for event in events]
    new = await _tiles(wire)
    assert new != ground
    await wire.ok("project.save")
    await _step(wire, "undo")
    assert await _tiles(wire) == ground, "the earlier reading is in this computer's cache"
    assert await _state(wire, source) == "changed"
    await _step(wire, "redo")
    assert await _tiles(wire) == new and await _state(wire, source) == "ok"
    again = await _open(target)
    await _step(again, "undo")
    assert await _tiles(again) == ground
    assert old != las.read_bytes()


async def test_an_undo_of_a_reload_without_the_old_reading_is_refused_and_changes_nothing(
    monkeypatch, tmp_path
):
    target, las, source, _ground = await _linked_project(tmp_path)
    old = las.read_bytes()
    _las(las, seed=9)
    wire = await _open(target)
    await wire.ok("reference.reload", {"source_id": source})
    await wire.ok("project.save")
    computer(monkeypatch, tmp_path, "second")
    wire = await _open(target)
    new = await _tiles(wire)
    message = await wire.refused("history.undo")
    assert "ground.las" in message
    assert await _tiles(wire) == new
    las.write_bytes(old)  # the old content is back
    await _step(wire, "undo")
    assert await _state(wire, source) == "ok" and await _tiles(wire) != new


async def test_nothing_to_reload_is_said(tmp_path):
    target, _las_file, source, _ground = await _linked_project(tmp_path)
    wire = await _open(target)
    await wire.refused("reference.reload", {"source_id": source})


async def test_a_missing_file_shows_the_cached_ground_and_nothing_without_a_cache(monkeypatch, tmp_path):
    target, las, source, ground = await _linked_project(tmp_path)
    away = tmp_path / "away.las"
    las.rename(away)
    wire = await _open(target)
    assert await _state(wire, source) == "missing"
    assert await _available(wire, source) and await _tiles(wire) == ground

    computer(monkeypatch, tmp_path, "second")
    wire = await _open(target)
    assert await _state(wire, source) == "missing" and not await _available(wire, source)
    records = _dump(target)
    await wire.ok("project.save")  # an unavailable source loses nothing on a save
    assert _dump(target) == records
    away.rename(las)
    reply, _blobs, events = await wire.call("reference.check", {})
    assert reply.result["references"][0]["state"] == "ok"
    assert {"reference.changed", "document.changed"} <= {event.method for event in events}
    assert await _available(wire, source) and await _tiles(wire) == ground
    assert not await wire.dirty()


async def test_the_check_after_an_open_finds_what_the_open_did_not_wait_for(monkeypatch, tmp_path):
    """A drive that does not answer costs an open its short limit, once, and never the check's."""
    target, _las_file, source, ground = await _linked_project(tmp_path)
    computer(monkeypatch, tmp_path, "second")
    monkeypatch.setattr(reference_files, "OPEN_LIMIT_S", 0.3)
    monkeypatch.setattr(reference_files, "STAT_LIMIT_S", 0.6)
    awake = threading.Event()
    real = reference_files.links.is_redirected

    def slow(base, link):
        awake.wait(30.0)
        return real(base, link)

    monkeypatch.setattr(reference_files.links, "is_redirected", slow)
    try:
        wire = Wire()
        LIVE.append(wire)
        started = time.perf_counter()
        await wire.ok("project.open", {"path": str(target)})
        assert time.perf_counter() - started < 10.0  # a hang guard: the drive stays silent for 30 s
        assert not await _available(wire, source) and await _state(wire, source) == "unchecked"
        await _settled(wire)
        assert await _state(wire, source) == "unchecked"
        assert (await _reference(wire, source))["files"][0]["reason_key"] == "reference.no_answer"
    finally:
        awake.set()
    await wire.ok("reference.check", {})
    assert await _available(wire, source) and await _tiles(wire) == ground


async def test_a_project_moved_with_its_files_opens_on_another_computer(monkeypatch, tmp_path):
    target, las, source, ground = await _linked_project(tmp_path / "old")
    moved = tmp_path / "new"
    (moved / "data").mkdir(parents=True)
    target.rename(moved / target.name)
    las.rename(moved / "data" / las.name)
    computer(monkeypatch, tmp_path, "second")
    wire = await _open(moved / target.name)
    assert await _state(wire, source) == "ok" and await _tiles(wire) == ground


async def test_a_root_is_another_folder_on_another_computer(monkeypatch, tmp_path):
    """The named root is outside the project's folder on both computers."""
    las = _las(tmp_path / "server" / "terrain" / "ground.las")
    wire = await _new()
    await wire.ok("reference.set_root", {"name": "survey", "folder": str(tmp_path / "server")})
    source = await _import(wire, las, storage="linked")
    target = tmp_path / "work" / "p.coypub"
    target.parent.mkdir()
    await wire.ok("project.save", {"path": str(target)})
    file = (await _reference(wire, source))["files"][0]
    assert (file["root"], file["path"]) == ("survey", "terrain/ground.las")
    ground = await _tiles(wire)

    computer(monkeypatch, tmp_path, "second")
    (tmp_path / "server").rename(tmp_path / "mirror")
    wire = await _open(target)
    assert await _state(wire, source) == "root_unmapped" and not await _available(wire, source)
    roots = await wire.ok("reference.roots")
    assert roots["roots"] == [{"name": "survey", "folder": None}]
    assert (await wire.ok("reference.list"))["roots"] == [{"name": "survey", "mapped": False}]
    await wire.ok("reference.set_root", {"name": "survey", "folder": str(tmp_path / "mirror")})
    await wire.ok("reference.check", {})
    assert await _state(wire, source) == "ok" and await _tiles(wire) == ground
    assert not await wire.dirty()
    for wrong in ("project", "Survey", "", "a b"):
        await wire.refused("reference.set_root", {"name": wrong, "folder": str(tmp_path)})
    await wire.refused("reference.set_root", {"name": "other", "folder": str(tmp_path / "nowhere")})
    gone = await wire.ok("reference.set_root", {"name": "survey", "folder": None})
    assert gone["roots"] == [{"name": "survey", "folder": None}]


async def test_save_as_to_another_folder_renews_the_links_of_the_rows_and_of_the_history(tmp_path):
    target, las, source, ground = await _linked_project(tmp_path)
    wire = await _open(target)
    await wire.ok("source.update", {"source_id": source, "name": "Renamed"})
    other = tmp_path / "data" / "inside" / "copy.coypub"
    other.parent.mkdir()
    await wire.ok("project.save", {"path": str(other)})
    assert _file_rows(other)[0][5:] == ("project", "../ground.las")
    assert _file_rows(target)[0][5:] == ("project", "data/ground.las")
    assert (await _reference(wire, source))["files"][0]["path"] == "../ground.las"
    assert await _state(wire, source) == "ok"
    await _step(wire, "undo")
    await _step(wire, "undo")
    assert wire.project.sources == {}
    await _step(wire, "redo")
    assert (await _reference(wire, source))["files"][0]["path"] == "../ground.las"
    assert await _tiles(wire) == ground and las.is_file()


async def test_save_as_names_the_linked_files_that_stay_in_the_old_folder(tmp_path):
    target, _las_file, _source, _ground = await _linked_project(tmp_path)
    wire = await _open(target)
    assert (await wire.ok("project.save"))["warnings"] == []
    beside = await wire.ok("project.save", {"path": str(tmp_path / "q.coypub")})
    assert beside["warnings"] == []
    other = tmp_path / "other" / "p.coypub"
    other.parent.mkdir()
    answer = await wire.ok("project.save", {"path": str(other)})
    (text,), (ref,) = answer["warnings"], answer["warning_refs"]
    assert ref["key"] == "reference.stays_behind" and ref["message"] == text
    assert "'ground.las'" in text and tmp_path.name not in text


# --- locate -------------------------------------------------------------------------------------------------


async def test_locate_under_a_root_unknown_here_keeps_the_teams_link(monkeypatch, tmp_path):
    las = _las(tmp_path / "server" / "terrain" / "ground.las")
    wire = await _new()
    await wire.ok("reference.set_root", {"name": "survey", "folder": str(tmp_path / "server")})
    target = tmp_path / "work" / "p.coypub"
    target.parent.mkdir()
    await wire.ok("project.save", {"path": str(target)})
    source = await _import(wire, las, storage="linked")
    await wire.ok("project.save")
    ground = await _tiles(wire)
    rows = _file_rows(target)

    computer(monkeypatch, tmp_path, "second")
    wire = await _open(target)
    asked = {"source_id": source, "folder": str(tmp_path / "server")}
    answer = await wire.ok("reference.locate", asked)
    file = answer["files"][0]
    assert (answer["state"], file["root"], file["path"]) == ("ok", "survey", "terrain/ground.las")
    assert await _tiles(wire) == ground and not await wire.dirty(), "the project did not change"
    await wire.ok("reference.set_info", {"source_id": source, "info": {"note": "x"}})
    await wire.ok("project.save")
    assert _file_rows(target) == rows
    wire = await _open(target)
    assert await _state(wire, source) == "ok", "this computer remembers the place"

    computer(monkeypatch, tmp_path, "first")
    wire = await _open(target)
    assert await _state(wire, source) == "ok"


async def test_locate_takes_a_file_by_its_content_only(monkeypatch, tmp_path):
    target, las, source, ground = await _linked_project(tmp_path)
    found = tmp_path / "found" / "deep"
    found.mkdir(parents=True)
    las.rename(found / "another name.las")
    wrong = _las(tmp_path / "wrong" / "ground.las", seed=11)
    computer(monkeypatch, tmp_path, "second")
    wire = await _open(target)
    ask = {"source_id": source}
    await wire.refused("reference.locate", ask)
    await wire.refused("reference.locate", {**ask, "folder": str(tmp_path), "files": {}})
    message = await wire.refused("reference.locate", {**ask, "files": {"ground.las": str(wrong)}})
    assert "ground.las" in message and str(tmp_path) not in message
    await wire.refused("reference.locate", {**ask, "folder": str(wrong.parent)})
    await wire.refused("reference.locate", {**ask, "files": {"other.las": str(wrong)}})
    answer = await wire.ok("reference.locate", {**ask, "folder": str(tmp_path / "found")})
    assert (answer["state"], answer["files"][0]["path"]) == ("ok", "found/deep/another name.las")
    assert await _tiles(wire) == ground
    await _step(wire, "undo")
    assert (await _reference(wire, source))["files"][0]["path"] == "data/ground.las"
    assert await _state(wire, source) == "missing" and await _tiles(wire) == ground
    await _step(wire, "redo")
    assert await _state(wire, source) == "ok"
    await wire.ok("project.save")
    again = await _open(target)
    assert await _state(again, source) == "ok"


# --- container fields ---------------------------------------------------------------------------------------


async def test_the_container_fields_are_one_entry_and_come_back(tmp_path):
    target, _las_file, source, _ground = await _linked_project(tmp_path)
    wire = await _open(target)
    info = {"code": "A-01", "revision": "P02", "status": "shared", "note": "Two\nlines", "author": "Survey"}
    answer = await wire.ok("reference.set_info", {"source_id": source, "info": info})
    assert {key: answer["info"][key] for key in info} == info
    await wire.ok("project.save")
    again = await _open(target)
    assert {key: (await _reference(again, source))["info"][key] for key in info} == info
    await _step(again, "undo")
    assert (await _reference(again, source))["info"]["code"] == ""
    await _step(again, "redo")
    assert (await _reference(again, source))["info"]["code"] == "A-01"
    for wrong in ({"status": "final"}, {"code": "x" * 201}, {"author": "a\x07b"}, {"note": "n" * 2001}):
        await again.refused("reference.set_info", {"source_id": source, "info": wrong})


# --- the pack -----------------------------------------------------------------------------------------------


async def _packable(tmp_path: Path) -> tuple[Wire, dict[str, str], dict]:
    wire = await _new()
    terrain = await _import(wire, _las(tmp_path / "far" / "ground.las"), storage="linked")
    image = await _import(wire, _image(tmp_path / "data" / "photo.png"), storage="linked", kind="imagery")
    small = await _import(wire, _las(tmp_path / "far" / "small.las", seed=6, spacing=60.0))
    await wire.ok("project.save", {"path": str(tmp_path / "work.coypub")})
    return wire, {"terrain": terrain, "image": image, "small": small}, await _tiles(wire)


@pytest.mark.parametrize("form", ["folder", "zip", "single"])
async def test_a_pack_opens_on_an_empty_computer(monkeypatch, tmp_path, form):
    wire, ids, ground = await _packable(tmp_path)
    target = tmp_path / "out" / {"folder": "pack", "zip": "pack.zip", "single": "pack.coypub"}[form]
    target.parent.mkdir()
    saved = (tmp_path / "work.coypub").read_bytes()
    answer = await wire.ok("project.pack", {"path": str(target), "form": form})
    assert answer["left_out"] == [] and not await wire.dirty()
    assert (tmp_path / "work.coypub").read_bytes() == saved
    assert [p.name for p in target.parent.iterdir()] == [target.name], "nothing half made stays"
    (tmp_path / "far").rename(tmp_path / "gone")
    (tmp_path / "data").rename(tmp_path / "gone too")
    computer(monkeypatch, tmp_path, "second")
    if form == "single":
        project = target
    else:
        folder = target
        if form == "zip":
            folder = tmp_path / "unpacked"
            shutil.unpack_archive(target, folder)
        project = folder / "work.coypub"
        text = (folder / "references.json").read_bytes().decode("utf-8")
        assert str(tmp_path) not in text and tmp_path.name not in text
        listing = json.loads(text)
        assert {item["id"] for item in listing["references"]} == set(ids.values())
        for item in listing["references"]:
            for file in item["files"]:
                if file["path"] is not None:
                    assert _sha(folder / file["path"]) == file["sha256"]
    opened = await _open(project)
    states = {item["source_id"]: item["state"] for item in (await opened.ok("reference.list"))["references"]}
    linked = "embedded" if form == "single" else "ok"
    assert states == {ids["terrain"]: linked, ids["image"]: linked, ids["small"]: "embedded"}
    assert all([await _available(opened, source) for source in ids.values()])
    assert await _tiles(opened) == ground
    if form != "single":
        await _step(opened, "undo")


async def test_a_pack_names_what_it_leaves_out_and_holds_no_path_of_this_computer(tmp_path):
    wire, ids, _ground = await _packable(tmp_path)
    las = tmp_path / "far" / "ground.las"
    las.write_bytes(las.read_bytes() + b"x")
    target = tmp_path / "pack"
    answer = await wire.ok("project.pack", {"path": str(target), "form": "folder"})
    (left,) = answer["left_out"]
    assert (left["source_id"], left["name"]) == (ids["terrain"], "ground.las")
    assert left["reason_key"] == "reference.file_changed"
    for path in target.rglob("*"):
        if path.is_file():
            data = path.read_bytes()
            assert tmp_path.name.encode() not in data and b"computer-first" not in data, path.name
    await wire.refused("project.pack", {"path": str(target), "form": "folder"})  # it is not empty
    await wire.refused("project.pack", {"path": str(tmp_path / "p.rar"), "form": "zip"})
    await wire.refused("project.pack", {"path": "relative.zip", "form": "zip"})
    await wire.refused("project.pack", {"path": str(tmp_path / "work.coypub"), "form": "single"})
    await wire.refused("project.pack", {"path": str(tmp_path / "p.zip"), "form": "tar"})


@pytest.mark.parametrize("form", ["folder", "zip", "single"])
async def test_a_whole_pack_names_no_folder_its_files_came_from(tmp_path, form):
    """In the rows, in the undo history and in the list, for files from outside the project's folder."""
    wire = await _new()
    project = tmp_path / "work" / "p.coypub"
    project.parent.mkdir()
    await wire.ok("project.save", {"path": str(project)})
    source = await _import(wire, _las(tmp_path / "private place" / "ground.las"), storage="linked")
    await wire.ok("source.update", {"source_id": source, "name": "Ground"})
    assert _file_rows_of(wire) == "../private place/ground.las"
    target = tmp_path / {"folder": "pack", "zip": "pack.zip", "single": "pack.coypub"}[form]
    answer = await wire.ok("project.pack", {"path": str(target), "form": form})
    assert answer["left_out"] == []
    if form == "zip":
        shutil.unpack_archive(target, tmp_path / "unpacked")
        target = tmp_path / "unpacked"
    files = [target] if form == "single" else [path for path in target.rglob("*") if path.is_file()]
    assert files
    home = Path.home()
    user = str(home) if home.name == "root" else home.name  # "root" is also a word of SQLite and of XML
    for path in files:
        data = path.read_bytes()
        for text in ("private place", "computer-first", tmp_path.name, user):
            assert text.encode() not in data and text.encode("utf-16-le") not in data, (path.name, text)


def _file_rows_of(wire: Wire) -> str | None:
    (entry,) = wire.project.sources.values()
    return entry.files[0].link


@pytest.mark.parametrize("form", ["zip", "single"])
async def test_a_pack_replaces_a_file_only_when_asked_to(tmp_path, form):
    wire, _ids, _ground = await _packable(tmp_path)
    target = tmp_path / {"zip": "mine.zip", "single": "mine.coypub"}[form]
    target.write_bytes(b"my own work")
    asked = {"path": str(target), "form": form}
    reply, _blobs, _events = await wire.call("project.pack", asked)
    assert (reply.type, reply.error.key) == ("err", "reference.pack_exists")
    assert target.read_bytes() == b"my own work"
    before = {path.name for path in tmp_path.iterdir()}
    await wire.ok("project.pack", {**asked, "overwrite": True})
    assert target.read_bytes()[:2] == {"zip": b"PK", "single": b"SQ"}[form]
    assert {path.name for path in tmp_path.iterdir()} == before, "nothing half made and no lock stays"


async def test_a_failed_pack_leaves_the_file_that_was_there(monkeypatch, tmp_path):
    wire, _ids, _ground = await _packable(tmp_path)
    target = tmp_path / "mine.coypub"
    target.write_bytes(b"my own work")
    before = {path.name for path in tmp_path.iterdir()}
    real = coypub.sync_file

    def fails(path):
        if path.parent == tmp_path:
            raise OSError(28, "No space left on device")
        real(path)

    monkeypatch.setattr(coypub, "sync_file", fails)
    await wire.refused("project.pack", {"path": str(target), "form": "single", "overwrite": True})
    assert target.read_bytes() == b"my own work"
    assert {path.name for path in tmp_path.iterdir()} == before


async def test_a_pack_never_replaces_the_project_itself_or_one_that_is_open(tmp_path):
    other = tmp_path / "work" / "colleague.coypub"
    other.parent.mkdir()
    colleague = await _new()
    await colleague.ok("project.save", {"path": str(other)})
    wire = await _new()
    own = tmp_path / "work" / "p.coypub"
    await wire.ok("project.save", {"path": str(own)})
    held = {path: path.read_bytes() for path in (own, other)}
    spelled = f"{tmp_path / 'work'}{os.sep}..{os.sep}work{os.sep}p.coypub"
    for path in (str(other), str(own), spelled):
        asked = {"path": path, "form": "single", "overwrite": True}
        message = await wire.refused("project.pack", asked)
        assert "itself" in message or "open for editing" in message
    assert {path: path.read_bytes() for path in held} == held
    await colleague.ok("project.save")
    await _end()
    wire = await _new()
    await wire.ok("project.pack", {"path": str(other), "form": "single", "overwrite": True})
    assert not other.with_name(f"{other.name}.lock").exists()


async def test_the_list_of_a_pack_validates_against_its_documented_schema(tmp_path):
    jsonschema = pytest.importorskip("jsonschema")
    wire, _ids, _ground = await _packable(tmp_path)
    await wire.ok("project.pack", {"path": str(tmp_path / "pack"), "form": "folder"})
    listing = json.loads((tmp_path / "pack" / "references.json").read_bytes())
    document = Path(__file__).parents[2] / "docs" / "data-contracts" / "references.md"
    schema = json.loads(document.read_text(encoding="utf-8").split("```json\n")[1].split("```")[0])
    validator = jsonschema.Draft202012Validator(schema)
    validator.check_schema(schema)
    assert list(validator.iter_errors(listing)) == []
    broken = dict(listing, version="1")
    assert list(validator.iter_errors(broken))


# --- no path of this computer -------------------------------------------------------------------------------


async def test_no_answer_and_no_project_names_a_folder_of_this_computer(tmp_path, caplog):
    las = _las(tmp_path / "private place" / "ground.las")
    wire = await _new()
    source = await _import(
        wire, las, storage="linked"
    )  # an unsaved project: only the settings know the place
    reference = await _reference(wire, source)
    assert (reference["files"][0]["root"], reference["files"][0]["path"]) == ("", "")
    target = tmp_path / "p.coypub"
    await wire.ok("project.save", {"path": str(target)})
    las.unlink()
    texts = [json.dumps(await wire.ok("reference.check", {}))]
    texts.append(json.dumps(await wire.ok("source.list")))
    reply, _blobs, _events = await wire.call("reference.reload", {"source_id": source})
    texts.append(repr(reply.error))
    texts.append(caplog.text)
    for text in texts:
        assert tmp_path.name not in text
    assert tmp_path.name.encode() not in target.read_bytes()


# --- the undo of a removal, and the command line ------------------------------------------------------------


async def test_a_removed_linked_source_comes_back_while_its_reading_or_its_file_is_here(
    monkeypatch, tmp_path
):
    target, las, source, ground = await _linked_project(tmp_path)
    wire = await _open(target)
    await wire.ok("source.remove", {"source_id": source})
    await wire.ok("project.save")
    las.rename(tmp_path / "away.las")
    wire = await _open(target)
    await _step(wire, "undo")
    assert await _tiles(wire) == ground and await _state(wire, source) == "missing"
    await _step(wire, "redo")
    computer(monkeypatch, tmp_path, "second")
    wire = await _open(target)
    message = await wire.refused("history.undo")
    assert "ground.las" in message and wire.project.sources == {}
    (tmp_path / "away.las").rename(las)
    await _step(wire, "undo")
    assert await _tiles(wire) == ground and await _state(wire, source) == "ok"


async def test_the_command_line_lists_checks_and_packs(capsys, tmp_path):
    target, las, source, _ground = await _linked_project(tmp_path)
    await _end()

    def run(*words: str) -> tuple[int, str, str]:
        code = main(["references", *words])
        said = capsys.readouterr()
        return code, said.out, said.err

    saved = target.read_bytes()
    code, out, _err = await asyncio.to_thread(run, "list", str(target))
    assert code == 0 and "ok: ground.las [data/ground.las]" in out
    code, out, _err = await asyncio.to_thread(run, "check", str(target), "--json")
    answer = json.loads(out)
    assert (code, answer["ok"], answer["references"]["references"][0]["source_id"]) == (0, True, source)
    pack = tmp_path / "pack.zip"
    code, out, _err = await asyncio.to_thread(run, "pack", str(target), "--out", str(pack))
    assert code == 0 and pack.is_file() and "references.json" in out
    _las(las, seed=12)
    code, out, _err = await asyncio.to_thread(run, "check", str(target))
    assert code == 3 and "changed: ground.las" in out
    code, _out, err = await asyncio.to_thread(run, "pack", str(target), "--out", str(tmp_path / "two"))
    assert code == 3 and "left out: ground.las" in err
    code, _out, err = await asyncio.to_thread(run, "list", str(tmp_path / "nothing.coypub"))
    assert code == 2 and "no such project file" in err
    code, _out, _err = await asyncio.to_thread(
        run, "pack", str(target), "--out", str(pack), "--form", "single"
    )
    assert code == 2
    pack.write_bytes(b"my own work")
    code, _out, err = await asyncio.to_thread(run, "pack", str(target), "--out", str(pack))
    assert code == 2 and "exists" in err and pack.read_bytes() == b"my own work"
    code, _out, _err = await asyncio.to_thread(run, "pack", str(target), "--out", str(pack), "--overwrite")
    assert code == 3 and pack.read_bytes()[:2] == b"PK"
    assert target.read_bytes() == saved


# --- a large file -------------------------------------------------------------------------------------------

LARGE_BYTES = 60_000_000
OPEN_MS = 2_000.0
LINE = {
    "name": "Line",
    "pis": [
        {"e": -746900.0, "n": -1025900.0, "radius": None},
        {"e": -745900.0, "n": -1024500.0, "radius": None},
    ],
    "vpis": [{"station": 0.0, "height": 210.0}, {"station": 1720.0, "height": 210.0}],
}


async def _volumes(wire: Wire) -> dict[str, Any]:
    """The cut and fill of a corridor over the ground, by the project's own terrain."""
    design = (await wire.ok("design.create", LINE))["design_id"]
    sections = (await wire.ok("section.list"))["sections"]
    ref = next(item["section_ref"] for item in sections if item["name"] == "heavy_rail_ballasted_single")
    region = {"station_from": 0.0, "station_to": 1700.0, "section_ref": ref}
    await wire.ok("section.assign", {"design_id": design, "regions": [region]})
    await wire.ok("corridor.build", {"design_id": design, "spacing_m": 10.0})
    return (await wire.ok("corridor.volumes", {"design_id": design}))["volumes"]


@pytest.mark.slow
async def test_a_large_survey_is_linked_with_the_same_ground_and_volumes(tmp_path):
    points = sample_irregular(LAS_BOX, 0.95, seed=4)
    las = _write_las(tmp_path / "survey.las", points)
    size = las.stat().st_size
    assert size >= LARGE_BYTES
    embedded = await _new()
    await _import(embedded, las, storage="embedded")
    ground, volumes = await _tiles(embedded), await _volumes(embedded)
    whole = tmp_path / "embedded.coypub"
    await embedded.ok("project.save", {"path": str(whole)})

    linked = await _new()
    source = await _import(linked, las)  # `auto` links it
    target = tmp_path / "linked.coypub"
    await linked.ok("project.save", {"path": str(target)})
    assert (await _reference(linked, source))["storage"] == "linked"
    assert await _tiles(linked) == ground and await _volumes(linked) == volumes
    assert volumes["cut_m3"] + volumes["fill_m3"] > 0.0
    rows = sum(len(str(row)) for row in _dump(target)["source_object"])
    assert target.stat().st_size < 1_000_000 + rows

    # an embedded project that is linked becomes as small, though its history names the bytes
    source = next(iter(embedded.project.sources))
    folder = tmp_path / "shared"
    before = whole.stat().st_size
    await embedded.ok(
        "reference.set_storage", {"source_id": source, "storage": "linked", "folder": str(folder)}
    )
    await embedded.ok("project.save")
    after = whole.stat().st_size
    assert after < 1_000_000 + rows

    times = []
    with measuring():
        for _count in range(3):
            await _end()
            wire = Wire()
            LIVE.append(wire)
            started = time.perf_counter()
            await wire.ok("project.open", {"path": str(target)})
            times.append((time.perf_counter() - started) * 1000.0)
            await _settled(wire)
    assert await _tiles(wire) == ground and await _volumes(wire) == volumes
    print(
        f"\nLAS {size}; embedded {before}; linked {target.stat().st_size}; "
        f"embedded, then linked {after}; open {[round(t) for t in times]} ms"
    )
    assert_median_within_budget(times, OPEN_MS, "the open of a linked 60 MB survey")
