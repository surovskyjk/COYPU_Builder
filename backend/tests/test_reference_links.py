"""T-312 Part A (ADR 0032, points 2, 3 and 9): the link of a linked file, this computer's settings and its
reading cache, the migration from schema 2, and what a hostile project file can not do."""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
from contextlib import closing
from pathlib import Path

import numpy as np
import pytest

from coypu_document import codec, coypub, link_settings, links, migrations, readings
from coypu_document.store import StoredFile
from coypu_server import reference_files
from coypu_server.reference_files import Looker
from test_commands_undo import TABLES
from test_import_undo import _table_dump
from test_project_sources import isolated_providers  # noqa: F401 (the provider cache is private to the test)
from test_references import (  # noqa: F401 (fixtures)
    LIVE,
    _available,
    _import,
    _las,
    _linked_project,
    _new,
    _open,
    _reference,
    _sha,
    _step,
    _tiles,
    computer,
    ended_sessions,
    first_computer,
)

DIGEST = "a" * 64
DRIVE = "C:"  # apart from its path, which the hygiene gate would take for a folder of a real computer


# --- the text of a link -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "root, link",
    [
        ("project", "ground.las"),
        ("project", "data/ground.las"),
        ("project", "../data/ground.las"),
        ("survey", "terrain/ground.las"),
        (None, None),
    ],
)
def test_a_usable_link(root, link):
    assert links.link_ok(root, link)


@pytest.mark.parametrize(
    "root, link",
    [
        ("project", ""),
        ("project", "/etc/ground.las"),
        ("project", f"{DRIVE}/data/ground.las"),
        ("project", "data\\ground.las"),
        ("project", "\\\\server\\share\\ground.las"),
        ("project", "//server/share/ground.las"),
        ("project", "data/../../ground.las"),  # `..` only leads a link
        ("project", "../" * 9 + "ground.las"),
        ("project", ".."),
        ("project", "data//ground.las"),
        ("project", "./ground.las"),
        ("project", "nul"),
        ("project", "data/CON.las"),
        ("project", "ground.las:stream"),
        ("project", "ground.las "),
        ("project", "ground.las."),
        ("project", "a\x00b"),
        ("project", "x/" * 64 + "ground.las"),
        ("survey", "../ground.las"),
        ("Survey", "ground.las"),
        ("../x", "ground.las"),
        (None, "ground.las"),
        ("project", None),
    ],
)
def test_an_unusable_link(root, link):
    assert not links.link_ok(root, link)


def test_a_link_is_made_below_the_project_then_a_root_then_beside_it(tmp_path):
    folder = tmp_path / "a" / "work"
    roots = {"wide": tmp_path / "a", "near": tmp_path / "a" / "server"}
    below = folder / "data" / "x.las"
    assert links.link_for(below, folder, roots) == ("project", "data/x.las")
    assert links.link_for(tmp_path / "a" / "server" / "x.las", folder, roots) == ("near", "x.las")
    assert links.link_for(tmp_path / "a" / "x.las", folder, {}) == ("project", "../x.las")
    assert links.link_for(tmp_path / "a" / "x.las", None, {}) == (None, None)
    far = folder / "1" / "2" / "3" / "4"
    assert links.link_for(tmp_path / "x.las", far, {}) == (None, None)  # more than three folders up
    drive = Path(tmp_path.anchor)
    assert links.link_for(drive / "x.las", drive / "work", {}) == (None, None)  # it would name nothing useful


def test_a_link_never_names_the_users_folder(monkeypatch, tmp_path):
    users = tmp_path / "users"
    monkeypatch.setattr(Path, "home", lambda: users / "somebody")
    link = links.link_for(users / "somebody" / "x.las", tmp_path / "users" / "public" / "work", {})
    assert link == (None, None)
    assert links.link_for(tmp_path / "x.las", users / "public", {}) == (None, None)
    own = links.link_for(users / "somebody" / "x.las", users / "somebody" / "work", {})
    assert own == ("project", "../x.las")


# --- a hostile project file ---------------------------------------------------------------------------------


def _edit(path: Path, statement: str, *values) -> None:
    with closing(sqlite3.connect(path)) as conn:
        conn.execute("PRAGMA ignore_check_constraints=ON")
        conn.execute(statement, values)
        conn.commit()


@pytest.mark.parametrize(
    "root, link",
    [
        ("project", f"{DRIVE}/data/ground.las"),
        ("project", "//server/share/ground.las"),
        ("project", "data/../../../ground.las"),
        ("project", "data/NUL"),
        ("survey", "../ground.las"),
        ("project", None),
        (None, "ground.las"),
    ],
)
async def test_a_project_with_an_unusable_link_is_refused(tmp_path, root, link):
    target, _las_file, _source, _ground = await _linked_project(tmp_path)
    _edit(target, "UPDATE source_file SET root = ?, path = ?", root, link)
    with pytest.raises(coypub.ProjectFileError, match="is damaged in table 'source_file'"):
        coypub.read_document(target)


@pytest.mark.parametrize(
    "change",
    [
        "storage = 'elsewhere'",
        "storage = 'embedded'",  # with a link and no body
        "body = '" + DIGEST + "'",  # a linked file with a body
    ],
)
async def test_a_file_row_with_a_wrong_storage_is_refused(tmp_path, change):
    target, _las_file, _source, _ground = await _linked_project(tmp_path)
    _edit(target, f"UPDATE source_file SET {change}")
    with pytest.raises(coypub.ProjectFileError, match="is damaged in table 'source_file'"):
        coypub.read_document(target)


async def test_a_link_out_of_the_projects_folder_is_not_followed_until_the_user_says_so(
    monkeypatch, tmp_path
):
    """The project of somebody else names a file beside its folder, with the right content even."""
    target, las, source, ground = await _linked_project(tmp_path / "work")
    outside = tmp_path / "ground.las"
    las.rename(outside)
    _edit(target, "UPDATE source_file SET path = '../ground.las'")
    computer(monkeypatch, tmp_path, "second")
    looked: list[Path] = []
    real = Looker.look_at

    def look_at(self, path, *args, **kwargs):
        looked.append(path)
        return real(self, path, *args, **kwargs)

    monkeypatch.setattr(Looker, "look_at", look_at)
    wire = await _open(target)
    reference = await _reference(wire, source)
    assert (reference["state"], reference["files"][0]["reason_key"]) == (
        "root_unmapped",
        "reference.link_outside",
    )
    assert looked == [] and not await _available(wire, source)
    answer = await wire.ok("reference.locate", {"source_id": source, "files": {"ground.las": str(outside)}})
    assert answer["state"] == "ok" and await _tiles(wire) == ground
    wire = await _open(target)
    assert (await _reference(wire, source))["state"] == "ok"


def _redirect(link: Path, target: Path) -> None:
    """A folder link: a junction on Windows, which needs no right, a symbolic link elsewhere."""
    if sys.platform == "win32":
        done = subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True, timeout=30
        )
        assert done.returncode == 0
    else:
        link.symlink_to(target, target_is_directory=True)


async def test_a_link_through_a_junction_is_not_followed(monkeypatch, tmp_path):
    target, las, source, _ground = await _linked_project(tmp_path / "work")
    outside = tmp_path / "outside"
    las.parent.rename(outside)
    _redirect(las.parent, outside)
    try:
        assert las.is_file()
        computer(monkeypatch, tmp_path, "second")
        wire = await _open(target)
        reference = await _reference(wire, source)
        assert (reference["state"], reference["files"][0]["reason_key"]) == (
            "missing",
            "reference.link_redirected",
        )
        assert not await _available(wire, source)
    finally:
        las.parent.rmdir() if sys.platform == "win32" else las.parent.unlink()


async def test_a_file_imported_through_a_junction_is_linked_where_it_is(tmp_path):
    real = _las(tmp_path / "real" / "ground.las")
    _redirect(tmp_path / "short", real.parent)
    try:
        wire = await _new()
        source = await _import(wire, tmp_path / "short" / "ground.las", storage="linked")
        await wire.ok("project.save", {"path": str(tmp_path / "p.coypub")})
        file = (await _reference(wire, source))["files"][0]
        assert (file["path"], file["state"]) == ("real/ground.las", "ok")
    finally:
        (tmp_path / "short").rmdir() if sys.platform == "win32" else (tmp_path / "short").unlink()


async def test_a_history_with_a_hostile_link_gives_no_path(monkeypatch, tmp_path):
    """An undo looks for bytes at the places the history names: those pass the same checks."""
    las = _las(tmp_path / "work" / "data" / "ground.las")
    wire = await _new()
    source = await _import(wire, las, storage="embedded")
    target = tmp_path / "work" / "p.coypub"
    await wire.ok("project.save", {"path": str(target)})
    await wire.ok("reference.set_storage", {"source_id": source, "storage": "linked"})
    await wire.ok("project.save")
    while LIVE:
        from coypu_server import handlers

        handlers.release_project(LIVE.pop().session.project)
    secret = tmp_path / "secret.las"
    shutil.copy(las, secret)
    shutil.rmtree(tmp_path / "work" / "p_files")
    with closing(sqlite3.connect(target)) as conn:
        for seq, text in conn.execute("SELECT seq, change_set FROM history").fetchall():
            changed = text.replace("p_files/ground.las", "../secret.las")
            conn.execute("UPDATE history SET change_set = ? WHERE seq = ?", (changed, seq))
        conn.execute("UPDATE source_file SET path = '../secret.las'")
        conn.commit()
    computer(monkeypatch, tmp_path, "second")
    wire = await _open(target)
    await wire.refused("history.undo")
    assert (await _reference(wire, source))["storage"] == "linked"


# --- schema 2 to 3 ------------------------------------------------------------------------------------------


def _as_schema_2(path: Path) -> None:
    """The file as a schema 2 writer left it: its `source_file` table and file images without the storage."""
    with closing(sqlite3.connect(path)) as conn:
        columns = "source_id, ordinal, name, sha256, size, companion_of, body"
        rows = conn.execute(f"SELECT {columns} FROM source_file ORDER BY rowid").fetchall()
        conn.execute("DROP TABLE source_file")
        conn.execute(migrations.SOURCE_FILE_TABLE)
        conn.executemany(f"INSERT INTO source_file ({columns}) VALUES (?, ?, ?, ?, ?, ?, ?)", rows)
        for seq, text in conn.execute("SELECT seq, change_set FROM history").fetchall():
            value = json.loads(text)
            for key, sides in value.items():
                if key.startswith("source_files:"):
                    for images in sides.values():
                        for image in images:
                            kept = [i for i, c in enumerate(image[1]) if c not in ("storage", "root", "path")]
                            image[1] = [image[1][i] for i in kept]
                            image[2] = [image[2][i] for i in kept]
            conn.execute("UPDATE history SET change_set = ? WHERE seq = ?", (json.dumps(value), seq))
        conn.execute("UPDATE project SET schema_version = 2")
        conn.commit()


async def test_a_schema_2_file_opens_and_saves_as_schema_3_with_nothing_lost(tmp_path):
    las = _las(tmp_path / "ground.las")
    wire = await _new()
    await _import(wire, las, storage="embedded")
    source = await _import(wire, _las(tmp_path / "second.las", seed=8), storage="embedded")
    await wire.ok("source.update", {"source_id": source, "name": "Second"})
    ground = await _tiles(wire)
    target = tmp_path / "p.coypub"
    await wire.ok("project.save", {"path": str(target)})
    before = _table_dump(target, TABLES)
    _as_schema_2(target)
    old = target.read_bytes()
    wire = await _open(target)
    assert target.read_bytes() == old, "an open changes nothing"
    assert await _tiles(wire) == ground
    for _count in range(3):
        await _step(wire, "undo")
    assert wire.project.sources == {}
    for _count in range(3):
        await _step(wire, "redo")
    assert await _tiles(wire) == ground
    await wire.ok("project.save")
    after = _table_dump(target, TABLES)
    assert after == before
    with closing(sqlite3.connect(target)) as conn:
        assert conn.execute("SELECT schema_version FROM project").fetchone() == (3,)
        stored = set(conn.execute("SELECT storage, root, path FROM source_file"))
    assert stored == {("embedded", None, None)}


# --- this computer's settings and cache ---------------------------------------------------------------------


def test_the_settings_survive_damage(tmp_path):
    first = tmp_path / "x.las"
    link_settings.update(lambda settings: settings.roots.update(survey=tmp_path))
    link_settings.remember({first: link_settings.Seen(1, 2, DIGEST)})
    loaded = link_settings.load()
    assert loaded.roots == {"survey": tmp_path}
    assert loaded.seen[link_settings.seen_key(first)] == link_settings.Seen(1, 2, DIGEST)
    loaded.roots.clear()
    assert link_settings.load().roots == {"survey": tmp_path}, "a loaded value is the caller's own"
    path = link_settings.settings_path()
    wrong = {"roots": {"survey": "relative", "Bad": f"{DRIVE}/x"}, "seen": {"a": [1]}, "places": 3}
    path.write_bytes(json.dumps(wrong).encode())
    assert link_settings.load() == link_settings.LinkSettings()
    path.write_bytes(b"{")
    assert link_settings.load() == link_settings.LinkSettings()
    link_settings.update(lambda settings: settings.roots.update(survey=tmp_path))
    assert link_settings.load().roots == {"survey": tmp_path}
    (aside,) = path.parent.glob("references.damaged-*.json")
    assert aside.read_bytes() == b"{", "what could not be read is kept for the user"


def test_settings_that_cannot_be_opened_are_never_replaced(monkeypatch, tmp_path):
    link_settings.update(lambda settings: settings.roots.update(survey=tmp_path))
    kept = link_settings.settings_path().read_bytes()
    real = Path.read_text

    def held(self, *args, **kwargs):
        if self.name == link_settings.FILE_NAME:
            raise PermissionError(13, "in use by another program")
        return real(self, *args, **kwargs)

    monkeypatch.setattr(link_settings, "READ_RETRY_S", 0.1, raising=False)
    monkeypatch.setattr(link_settings, "_LAST", [])
    monkeypatch.setattr(Path, "read_text", held)
    with pytest.raises(PermissionError):
        link_settings.update(lambda settings: settings.places.update({"a/b": "x"}))
    link_settings.remember({tmp_path / "z.las": link_settings.Seen(1, 2, DIGEST)})
    assert link_settings.settings_path().read_bytes() == kept
    assert not list(kept_beside(link_settings.settings_path()))


def kept_beside(path: Path) -> list[Path]:
    return [other for other in path.parent.iterdir() if other.name.startswith("references") and other != path]


WRITER = """
import sys
from coypu_document import link_settings
for number in range(40):
    link_settings.update(lambda s: s.places.__setitem__(f"{sys.argv[1]}-{number}", "x"))
"""


def test_two_processes_that_write_the_settings_lose_nothing_of_each_other(tmp_path):
    link_settings.update(lambda settings: settings.roots.update(survey=tmp_path))
    writers = [
        subprocess.Popen([sys.executable, "-c", WRITER, name], stderr=subprocess.PIPE) for name in "ab"
    ]
    for writer in writers:
        _out, errors = writer.communicate(timeout=120)
        assert writer.returncode == 0, errors.decode(errors="replace")[-800:]
    settings = link_settings.load()
    assert set(settings.places) == {f"{name}-{number}" for name in "ab" for number in range(40)}
    assert settings.roots == {"survey": tmp_path}
    assert not kept_beside(link_settings.settings_path()), "no guard file stays"


def test_the_reading_cache_is_bounded_oldest_out_first_and_gives_no_damaged_product(monkeypatch):
    def product(value: int) -> tuple[str, bytes]:
        data = np.full(1000, value, dtype=np.uint8)
        return codec.array_id(data), data.tobytes()

    monkeypatch.setattr(readings, "CAP_BYTES", 2500)
    names = []
    for value in range(3):
        name, data = product(value)
        names.append(name)
        assert readings.put({name: data})
        path = readings.readings_root() / f"{name[4:]}{readings.SUFFIX}"
        if path.exists():
            os.utime(path, ns=(value * 10**9, value * 10**9))
    assert set(readings.get(names)) == set(names[1:])
    path = readings.readings_root() / f"{names[1][4:]}{readings.SUFFIX}"
    path.write_bytes(b"\1" * 999 + b"\2")
    assert set(readings.get(names)) == {names[2]} and not path.exists()
    assert readings.get(["arr:../../x", "nothing"]) == {}


def test_the_size_and_time_spare_the_hash_and_the_content_decides(monkeypatch, tmp_path):
    las = _las(tmp_path / "ground.las")
    file = StoredFile(
        "ground.las", _sha(las), las.stat().st_size, linked=True, root="project", link="ground.las"
    )
    hashes: list[Path] = []
    real = reference_files._hashed
    monkeypatch.setattr(reference_files, "_hashed", lambda path: (hashes.append(path), real(path))[1])

    def look() -> str:
        looker = Looker(reference_files.context_of("p", tmp_path / "p.coypub"))
        state = looker.look(file).state
        looker.finish()
        return state

    assert (look(), look(), len(hashes)) == ("ok", "ok", 1)
    os.utime(las, ns=(1, 1))  # touched: hashed again, and still the recorded content
    assert (look(), len(hashes)) == ("ok", 2)
    data = bytearray(las.read_bytes())
    data[-1] ^= 1
    las.write_bytes(data)
    assert (look(), len(hashes)) == ("changed", 3)
    las.unlink()
    assert look() == "missing"


def _linked_las(tmp_path: Path, root: str = "project") -> StoredFile:
    las = _las(tmp_path / "ground.las")
    return StoredFile("ground.las", _sha(las), las.stat().st_size, linked=True, root=root, link="ground.las")


def test_a_file_is_missing_only_when_its_folder_is_there(tmp_path):
    file = _linked_las(tmp_path, "survey")

    def look(folder: Path) -> reference_files.FileState:
        settings = link_settings.LinkSettings(roots={"survey": folder})
        return Looker(reference_files.LinkContext("p", tmp_path, settings)).look(file)

    assert look(tmp_path).state == "ok"
    gone = look(tmp_path / "unplugged")
    assert (gone.state, gone.reason.key) == ("unchecked", "reference.root_unreachable")
    (tmp_path / "empty").mkdir()
    absent = look(tmp_path / "empty")
    assert (absent.state, absent.reason.key) == ("missing", "reference.file_missing")


def test_a_file_another_program_holds_is_not_called_missing(monkeypatch, tmp_path):
    def held(_path):
        raise PermissionError(13, "in use by another program")

    file = _linked_las(tmp_path)
    monkeypatch.setattr(reference_files, "_hashed", held)
    state = Looker(reference_files.context_of("p", tmp_path / "p.coypub")).look(file)
    assert (state.state, state.reason.key) == ("unchecked", "reference.unreadable")
    assert "in use" in state.reason.message and tmp_path.name not in state.reason.message


def test_a_hash_that_passes_its_limit_runs_once_and_answers_the_next_look(monkeypatch, tmp_path):
    file = _linked_las(tmp_path)
    real = reference_files._hashed
    go_on = threading.Event()
    started: list[Path] = []

    def slow(path):
        started.append(path)
        go_on.wait(60.0)
        return real(path)

    monkeypatch.setattr(reference_files, "_hashed", slow)
    monkeypatch.setattr(reference_files, "HASH_LIMIT_S", 0.2)

    def look(whole: bool = False) -> str:
        looker = Looker(reference_files.context_of("p", tmp_path / "p.coypub"), whole=whole)
        state = looker.look(file).state
        looker.finish()
        return state

    try:
        assert [look(), look(), look()] == ["unchecked"] * 3 and len(started) == 1
        running = reference_files._HASHES[tmp_path / "ground.las"]
    finally:
        go_on.set()
    assert running.done.wait(60.0)
    monkeypatch.setattr(reference_files, "HASH_LIMIT_S", 60.0)
    assert (look(), look(), len(started)) == ("ok", "ok", 1)
    assert look(whole=True) == "ok" and len(started) == 2, "before bytes are dropped it is read now"


def test_a_silent_drive_is_asked_once(monkeypatch, tmp_path):
    monkeypatch.setattr(reference_files, "STAT_LIMIT_S", 0.2)
    asleep = threading.Event()
    asked: list[str] = []

    def slow(base, link):
        asked.append(link)
        asleep.wait(20.0)
        return False

    monkeypatch.setattr(links, "is_redirected", slow)
    looker = Looker(reference_files.context_of("p", tmp_path / "p.coypub"))
    started = time.perf_counter()
    try:
        states = [
            looker.look(StoredFile(name, DIGEST, 1, linked=True, root="project", link=name)).state
            for name in ("a.las", "b.las", "c.las")
        ]
    finally:
        asleep.set()
    assert states == ["unchecked"] * 3 and asked == ["a.las"]
    assert time.perf_counter() - started < 10.0  # a hang guard
