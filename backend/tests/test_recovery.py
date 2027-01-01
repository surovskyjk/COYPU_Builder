"""T-326: the recovery copy of unsaved work (ADR 0014 §6)."""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import shutil
import signal
import sqlite3
import stat
import subprocess
import sys
import threading
import time
from dataclasses import replace
from pathlib import Path

import pytest
from websockets.asyncio.client import connect

from coypu_document import file_stamp, recovery, store, working_copy
from coypu_document import lock as project_lock
from coypu_io_gis.pointcloud import store as pointcloud_store
from coypu_io_gis.realitymesh import store as mesh_store
from coypu_protocol import discovery, paths
from coypu_server import app as server_app
from coypu_server import commands, design_commands, handlers
from coypu_server.session import Session
from test_input_refusals import marks_count  # noqa: F401 (a fixture)
from test_pointcloud import scan_file
from test_reality_mesh import TRIANGLE, _obj
from test_references import SETTINGS, _las
from test_session_join import Link, _app, _code, _connect, server_url  # noqa: F401 (a fixture)

KRALUPY_XML = Path(__file__).parent / "fixtures" / "kralupy" / "kralupy_neratovice_092.xml"
SETTING = {"key": "heights.system", "value": "Bpv"}


@pytest.fixture(autouse=True)
def own_home(tmp_path, monkeypatch) -> Path:
    monkeypatch.setenv(paths.HOME_ENV, str(tmp_path / "home"))
    return tmp_path / "home"


async def _ok(link: Link, method: str, params: dict | None = None) -> dict:
    reply = await link.call(method, params)
    assert reply.type == "res", reply.error
    return reply.result


async def _saved(link: Link, target: Path) -> dict:
    await _ok(link, "project.new", {"crs": "EPSG:5514"})
    await _ok(link, "import.landxml", {"path": str(KRALUPY_XML)})
    return await _ok(link, "project.save", {"path": str(target)})


async def _leave(stack: list) -> None:
    for item in stack:
        if not isinstance(item, Link):
            await item.close()
            await item.wait_closed()


async def _reopened(url: str, stack: list) -> Link:
    """The app starts again: the old connection has ended, and its session with it."""
    await _leave(stack)
    stack.clear()
    for _ in range(200):
        try:
            return await _app(url, stack)
        except AssertionError:  # the hub has not let go of the old connection yet
            await _leave(stack)
            stack.clear()
            await asyncio.sleep(0.01)
    raise AssertionError("the app role was never free again")


async def test_a_file_replaced_after_a_recovery_is_not_overwritten(server_url, tmp_path):  # noqa: F811
    """The save looks at the user's own file, not at the copy the project was read from (T-342)."""
    stack: list = []
    target = tmp_path / "line.coypub"
    app = await _app(server_url, stack)
    await _saved(app, target)
    await _ok(app, "project.set_setting", SETTING)
    app = await _reopened(server_url, stack)
    (copy,) = (await _ok(app, "recovery.list"))["copies"]
    await _ok(app, "recovery.open", {"recovery_id": copy["recovery_id"]})
    assert (await _ok(app, "project.file_state"))["state"] == "same"
    target.write_bytes(b"another revision")
    assert (await _ok(app, "project.file_state"))["state"] == "replaced"
    assert _code(await app.call("project.save")) == "E_FILE_REPLACED"
    assert target.read_bytes() == b"another revision"
    await _leave(stack)


@pytest.mark.parametrize("ends", ["close", "disconnect"])
async def test_a_file_replaced_during_the_open_is_not_the_recovered_project_s(
    server_url,  # noqa: F811
    tmp_path,
    monkeypatch,
    ends,
):
    """The note tells which file the session read, not which one lies there when the open is over (T-342)."""
    stack: list = []
    target = tmp_path / "line.coypub"
    app = await _app(server_url, stack)
    await _saved(app, target)
    await _ok(app, "project.new", {})
    last_step = design_commands.outdated_warnings

    def replaced_late(project):
        target.write_bytes(b"another revision")
        return last_step(project)

    monkeypatch.setattr(design_commands, "outdated_warnings", replaced_late)
    await _ok(app, "project.open", {"path": str(target)})
    monkeypatch.setattr(design_commands, "outdated_warnings", last_step)
    assert (await _ok(app, "project.file_state"))["state"] == "replaced"
    await _ok(app, "project.set_setting", SETTING)
    if ends == "close":
        assert (await _ok(app, "project.close", {"keep": True}))["kept"]
    app = await _reopened(server_url, stack)
    (copy,) = (await _ok(app, "recovery.list"))["copies"]
    assert copy["file_state"] == "changed"
    opened = await _ok(app, "recovery.open", {"recovery_id": copy["recovery_id"]})
    assert opened["path"] is None and opened["dirty"]
    assert (await app.call("project.save")).type == "err"
    assert target.read_bytes() == b"another revision"
    await _leave(stack)


async def test_a_file_replaced_during_the_recovery_is_not_overwritten(server_url, tmp_path, monkeypatch):  # noqa: F811
    """The stamp comes from the note, and the user's file, which may lie on a slow drive, is not read."""
    stack: list = []
    target = tmp_path / "line.coypub"
    app = await _app(server_url, stack)
    await _saved(app, target)
    await _ok(app, "project.set_setting", SETTING)
    app = await _reopened(server_url, stack)
    (copy,) = (await _ok(app, "recovery.list"))["copies"]
    looked, take = recovery.file_states, file_stamp.take

    def replaced_after(found):
        states = looked(found)
        target.write_bytes(b"another revision")
        return states

    read: list[Path] = []
    monkeypatch.setattr(recovery, "file_states", replaced_after)
    monkeypatch.setattr(file_stamp, "take", lambda path: read.append(path) or take(path))
    opened = await _ok(app, "recovery.open", {"recovery_id": copy["recovery_id"]})
    assert opened["path"] == str(target) and read == []
    assert _code(await app.call("project.save")) == "E_FILE_REPLACED"
    assert target.read_bytes() == b"another revision"
    await _leave(stack)


async def test_a_touched_file_is_still_the_recovered_project_s(server_url, tmp_path):  # noqa: F811
    stack: list = []
    target = tmp_path / "line.coypub"
    app = await _app(server_url, stack)
    await _saved(app, target)
    await _ok(app, "project.set_setting", SETTING)
    os.utime(target, ns=(1, 1_000_000_000))
    assert (await _ok(app, "project.file_state"))["state"] == "same"
    app = await _reopened(server_url, stack)
    (copy,) = (await _ok(app, "recovery.list"))["copies"]
    assert copy["file_state"] == "same"
    opened = await _ok(app, "recovery.open", {"recovery_id": copy["recovery_id"]})
    assert opened["path"] == str(target)
    assert not (await _ok(app, "project.save"))["dirty"]
    await _leave(stack)


def test_a_note_without_the_whole_stamp_vouches_for_no_file():
    note = recovery.SessionNote("n", "x", 1, 1, None)
    assert note.stamp == file_stamp.UNKNOWN
    known = file_stamp.FileStamp(1, 2, 3, "ab")
    assert note.with_stamp(known).stamp == known
    assert replace(note, path=None).stamp is None


async def test_unsaved_work_of_a_closed_app_opens_again_with_its_history(server_url, tmp_path):  # noqa: F811
    stack: list = []
    target = tmp_path / "Trať 1.coypub"
    app = await _app(server_url, stack)
    await _saved(app, target)
    before = target.read_bytes()
    await _ok(app, "project.set_setting", SETTING)
    app = await _reopened(server_url, stack)
    (copy,) = (await _ok(app, "recovery.list"))["copies"]
    assert (copy["name"], copy["path"], copy["file_state"]) == ("Trať 1", str(target), "same")
    opened = await _ok(app, "recovery.open", {"recovery_id": copy["recovery_id"]})
    assert (opened["name"], opened["path"], opened["dirty"], opened["read_only"]) == (
        "Trať 1",
        str(target),
        True,
        False,
    )
    assert len(opened["alignments"]) == 1
    assert target.read_bytes() == before  # the user's file is not touched
    assert (await _ok(app, "recovery.list"))["copies"] == []
    await _ok(app, "history.undo")
    assert (await _ok(app, "project.get"))["dirty"], "a recovered project is unsaved until it is saved"
    await _ok(app, "history.redo")
    assert not (await _ok(app, "project.save"))["dirty"]
    app = await _reopened(server_url, stack)
    assert (await _ok(app, "recovery.list"))["copies"] == []
    await _leave(stack)


async def _linked_files_are_found(app: Link) -> None:
    for _ in range(100):  # they are looked at after the open
        (reference,) = (await _ok(app, "reference.list"))["references"]
        if reference["state"] == "ok":
            return
        await asyncio.sleep(0.05)
    raise AssertionError(reference)


@pytest.mark.parametrize("how", ["same", "missing"])
async def test_a_copy_still_finds_the_linked_files(server_url, tmp_path, how):  # noqa: F811
    """A link is written from the folder of the project file, and the copy lies in another folder."""
    stack: list = []
    las = _las(tmp_path / "data" / "ground.las")
    target = tmp_path / "p.coypub"
    app = await _app(server_url, stack)
    await _ok(app, "project.new", {"crs": "EPSG:5514"})
    ground = {"paths": [str(las)], "kind": "terrain", "settings": SETTINGS, "storage": "linked"}
    await _ok(app, "import.run", ground)
    await _ok(app, "project.save", {"path": str(target)})
    tiles = (await _ok(app, "terrain.tiles", {"level": 0}))["tiles"]
    await _ok(app, "project.set_setting", SETTING)
    app = await _reopened(server_url, stack)
    if how == "missing":
        target.unlink()
    (copy,) = (await _ok(app, "recovery.list"))["copies"]
    await _ok(app, "recovery.open", {"recovery_id": copy["recovery_id"]})
    await _linked_files_are_found(app)
    assert (await _ok(app, "terrain.tiles", {"level": 0}))["tiles"] == tiles
    if how == "missing":  # the app dies again, and then the work goes to another folder
        app = await _reopened(server_url, stack)
        (copy,) = (await _ok(app, "recovery.list"))["copies"]
        await _ok(app, "recovery.open", {"recovery_id": copy["recovery_id"]})
        (tmp_path / "other").mkdir()
        await _ok(app, "project.save", {"path": str(tmp_path / "other" / "q.coypub")})
        app = await _reopened(server_url, stack)
        await _ok(app, "project.open", {"path": str(tmp_path / "other" / "q.coypub")})
        await _linked_files_are_found(app)
    await _leave(stack)


async def test_a_recovered_project_is_kept_again_when_the_app_dies_again(server_url):  # noqa: F811
    stack: list = []
    app = await _app(server_url, stack)
    await _ok(app, "project.new", {"crs": "EPSG:5514"})
    await _ok(app, "import.landxml", {"path": str(KRALUPY_XML)})
    for _ in range(2):
        app = await _reopened(server_url, stack)
        (copy,) = (await _ok(app, "recovery.list"))["copies"]
        assert (copy["path"], copy["file_state"]) == ("", "none")
        opened = await _ok(app, "recovery.open", {"recovery_id": copy["recovery_id"]})
        assert opened["path"] is None and opened["dirty"] and opened["warnings"] == []
    await _leave(stack)


async def test_saved_empty_and_dropped_projects_leave_no_copy(server_url, tmp_path):  # noqa: F811
    stack: list = []
    app = await _app(server_url, stack)
    await _ok(app, "project.new", {"crs": "EPSG:5514"})
    app = await _reopened(server_url, stack)
    assert (await _ok(app, "recovery.list"))["copies"] == []
    await _saved(app, tmp_path / "a.coypub")
    await _ok(app, "project.set_setting", SETTING)
    await _ok(app, "history.undo")  # back at what the file holds
    app = await _reopened(server_url, stack)
    assert (await _ok(app, "recovery.list"))["copies"] == []
    await _ok(app, "project.open", {"path": str(tmp_path / "a.coypub")})
    await _ok(app, "project.set_setting", SETTING)
    await _ok(app, "project.new", {})  # the app asks before this, so the changes are dropped on purpose
    await _ok(app, "project.open", {"path": str(tmp_path / "a.coypub")})
    await _ok(app, "project.set_setting", SETTING)
    dropped = {"kept": False, "recovery_id": "", "unkept": ""}
    assert (await _ok(app, "project.close", {"keep": False})) == dropped
    app = await _reopened(server_url, stack)
    assert (await _ok(app, "recovery.list"))["copies"] == []
    await _leave(stack)


async def test_project_close_keeps_the_work_and_lets_the_file_go(server_url, tmp_path):  # noqa: F811
    stack: list = []
    target = tmp_path / "a.coypub"
    app = await _app(server_url, stack)
    await _saved(app, target)
    await _ok(app, "project.set_setting", SETTING)
    closed = await _ok(app, "project.close", {"keep": True})
    assert closed.pop("unkept") == ""
    assert not list(tmp_path.glob("*.lock"))
    assert _code(await app.call("project.get")) == "E_NO_PROJECT"
    assert not (await _ok(app, "project.close", {"keep": True}))["kept"]
    (copy,) = (await _ok(app, "recovery.list"))["copies"]
    assert closed == {"kept": True, "recovery_id": copy["recovery_id"]}
    await _leave(stack)


@pytest.mark.parametrize("state", ["changed", "missing"])
async def test_a_newer_or_missing_file_is_never_overwritten(server_url, tmp_path, state):  # noqa: F811
    stack: list = []
    target = tmp_path / "a.coypub"
    app = await _app(server_url, stack)
    await _saved(app, target)
    await _ok(app, "project.set_setting", SETTING)
    await _ok(app, "project.close", {"keep": True})
    if state == "changed":
        await _ok(app, "project.open", {"path": str(target)})
        await _ok(app, "project.set_setting", {"key": "heights.system", "value": "Jadran"})
        await _ok(app, "project.save")
    else:
        target.unlink()
    (copy,) = (await _ok(app, "recovery.list"))["copies"]
    assert copy["file_state"] == state
    opened = await _ok(app, "recovery.open", {"recovery_id": copy["recovery_id"]})
    assert opened["path"] is None and opened["name"] == "a"
    assert len(opened["warnings"]) == 1
    assert opened["warning_refs"][0]["key"].startswith("recovery.file_")
    assert _code(await app.call("project.save")) == "E_BAD_PARAMS"  # a save has to ask for a name
    await _leave(stack)


async def test_a_damaged_copy_is_refused_and_stays(server_url):  # noqa: F811
    stack: list = []
    app = await _app(server_url, stack)
    await _ok(app, "project.new", {"crs": "EPSG:5514"})
    await _ok(app, "project.set_setting", SETTING)
    await _ok(app, "project.close", {"keep": True})
    (copy,) = recovery.copies()
    copy.file.write_bytes(b"not a project" * 100)
    refused = await app.call("recovery.open", {"recovery_id": copy.recovery_id})
    assert _code(refused) == "E_BAD_PARAMS"
    assert "'Untitled'" in refused.error.message and recovery.PROJECT_FILE not in refused.error.message
    assert len(recovery.copies()) == 1
    for bad in ("../" + copy.recovery_id, "", "0" * 32):
        assert _code(await app.call("recovery.open", {"recovery_id": bad})) == "E_NOT_FOUND"
        assert (await _ok(app, "recovery.delete", {"recovery_id": bad})) == {"deleted": False}
    assert (await _ok(app, "recovery.delete", {"recovery_id": copy.recovery_id})) == {"deleted": True}
    assert not list(paths.recovery_dir().iterdir())
    await _leave(stack)


async def test_only_the_app_can_use_any_of_it(server_url):  # noqa: F811
    stack: list = []
    await _app(server_url, stack)
    kept = _copy_kept(1)
    for hello in ({"join": "app", "scope": "full"}, {"scope": "read"}, {"scope": "full"}):
        other = await _connect(server_url, hello, stack)
        for method in server_app.APP_ONLY:
            assert _code(await other.call(method, {"keep": False, "recovery_id": kept})) == "E_FORBIDDEN"
    assert recovery.find(kept) is not None
    await _leave(stack)


def _copy_kept(age_days: float) -> str:
    folder = paths.recovery_dir() / os.urandom(16).hex()
    folder.mkdir(parents=True)
    (folder / recovery.PROJECT_FILE).write_bytes(b"x")
    note = {"name": "n", "path": None, "size": None, "modified_ns": None, "position": None}
    record = {"kept_at": time.time() - age_days * 86400, "note": note}
    (folder / recovery.RECORD_FILE).write_text(json.dumps(record), encoding="utf-8")
    return folder.name


def test_old_and_surplus_copies_go():
    old = _copy_kept(31)
    kept = [_copy_kept(age) for age in range(12)]
    recovery.start_up()
    assert [copy.recovery_id for copy in recovery.copies()] == kept[:10]
    assert recovery.find(old) is None


def test_work_that_cannot_be_moved_waits_for_the_next_start(monkeypatch):
    root = store.stores_root() / "dead"
    root.mkdir(parents=True)
    (root / "marker").touch()
    shutil.copy(KRALUPY_XML, root / "working.coypub")  # no database: the move fails
    recovery.note_session(root, "n", None, None)
    os.utime(root, (time.time() - 3600,) * 2)
    recovery.start_up()
    assert recovery.has_note(root)
    old = time.time() - store.STALE_AFTER_S - 60
    os.utime(root / "marker", (old, old))
    recovery.start_up()
    assert recovery.has_note(root)  # a week, after which another store goes
    old = time.time() - store.WORK_KEPT_S - 60
    os.utime(root / "marker", (old, old))
    os.utime(root, (old, old))
    recovery.start_up()
    assert not root.exists()


KILLED_MOVE = """
import os, sys
from pathlib import Path
from coypu_document import recovery
steps = int(sys.argv[2])
def counted(function):
    def call(*args):
        global steps
        if steps == 0:
            os._exit(9)
        steps -= 1
        return function(*args)
    return call
recovery._write_json = counted(recovery._write_json)
recovery.os.rename = counted(os.rename)
if sys.argv[3] == "copy":  # the recovery folder is on another volume
    rename = recovery.os.rename
    def refuse(source, target):
        if Path(source).name == "working.coypub":
            raise OSError("another volume")
        rename(source, target)
    recovery.os.rename = refuse
recovery.keep_if_unsaved(Path(sys.argv[1]))
os._exit(0)
"""


@pytest.mark.parametrize("how", ["move", "copy"])
@pytest.mark.parametrize("steps", range(4))
def test_a_kill_at_any_moment_of_the_move_loses_nothing(own_home, steps, how):
    """The process dies before the record, before the database moves, before the folder gets its id, and
    after."""
    root = store.stores_root() / "dead"
    root.mkdir(parents=True)
    (root / "marker").touch()
    with contextlib.closing(sqlite3.connect(root / working_copy.WORKING_FILE)) as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("CREATE TABLE work (what TEXT)")
        conn.execute("INSERT INTO work VALUES ('unsaved')")
        conn.commit()
    recovery.note_session(root, "n", None, None)
    done = subprocess.run([sys.executable, "-c", KILLED_MOVE, str(root), str(steps), how], timeout=60)
    assert done.returncode == (9 if steps < 3 else 0)
    old = time.time() - 7200
    for path in (root / "marker", root, *paths.recovery_dir().glob(".*")):
        os.utime(path, (old, old))
    recovery.start_up()
    kept = recovery.copies()
    assert len(kept) in ((1,) if how == "move" else (1, 2))  # a copy beside its own store may come twice
    for copy in kept:
        assert copy.note.name == "n"
        with contextlib.closing(sqlite3.connect(copy.file)) as conn:
            assert conn.execute("SELECT what FROM work").fetchall() == [("unsaved",)]
    assert not root.exists()
    recovery.start_up()
    assert len(recovery.copies()) == len(kept)


def _rescue_the_dead() -> None:
    """Windows lets go of a killed process's locks a few milliseconds after the process is gone, and until
    then its store looks held: the rescue is tried until no store has a note left."""
    deadline = time.monotonic() + 10.0
    while True:
        recovery.rescue_dead()
        if not any(map(recovery.has_note, store.stores_root().iterdir())):
            return
        assert time.monotonic() < deadline, "the store of a dead backend stayed held"
        time.sleep(0.02)


APP_PROGRAM = """
import json, os, subprocess, sys, time
serve = [sys.executable, "-m", "coypu_cli", "serve", "--port", "0", "--exit-with-parent", str(os.getpid())]
if sys.argv[1] == "launcher":  # as `uv run` stands between the app and its backend
    serve = [sys.executable, "-c", "import subprocess, sys; sys.exit(subprocess.call(sys.argv[1:]))", *serve]
child = subprocess.Popen(serve, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, text=True)
print(child.stdout.readline().strip(), flush=True)
time.sleep(600)
"""


@pytest.mark.parametrize("between", ["directly", "launcher"])
@pytest.mark.parametrize(("dies", "saved"), [("app", False), ("both", False), ("app", True), ("both", True)])
async def test_the_backend_of_a_killed_app_ends_and_leaves_the_work(
    own_home, tmp_path, monkeypatch, between, dies, saved
):
    """The app is killed, and with it, in the worst case, the backend. Nothing of the token is in the copy,
    and saved work leaves none."""
    monkeypatch.setattr(store, "stores_root", lambda: own_home / "cache" / "projects")  # the backend's own
    parent = subprocess.Popen(
        [sys.executable, "-c", APP_PROGRAM, between],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        text=True,
    )
    guard = threading.Timer(90, parent.kill)
    guard.start()
    backend = 0
    try:
        started = json.loads(parent.stdout.readline())
        backend = started["pid"]
        ws = await connect(f"ws://127.0.0.1:{started['port']}", max_size=None)
        link = Link(ws)
        hello = {"client": "pytest", "client_version": "0", "token": started["token"], "role": "app"}
        await _ok(link, "session.hello", hello)
        await _ok(link, "project.new", {"crs": "EPSG:5514"})
        await _ok(link, "project.set_setting", SETTING)
        if saved:
            await _ok(link, "project.save", {"path": str(tmp_path / "saved.coypub")})
        killed = signal.SIGTERM if sys.platform == "win32" else signal.SIGKILL
        if dies == "both":
            os.kill(backend, killed)
        os.kill(parent.pid, killed)  # not collected yet: a zombie, as under a parent that is busy
        deadline = time.monotonic() + 8.0
        while discovery.pid_alive(backend) and time.monotonic() < deadline:
            await asyncio.sleep(0.05)
        assert not discovery.pid_alive(backend), "the backend outlived its app"
        _rescue_the_dead()
        if saved:
            assert recovery.copies() == []
            return
        (copy,) = recovery.copies()
        for file in paths.recovery_dir().rglob("*"):
            assert not file.is_file() or started["token"].encode() not in file.read_bytes()
        assert copy.note.name == "Untitled"
    finally:
        guard.cancel()
        parent.kill()
        parent.wait(timeout=30)
        if backend and discovery.pid_alive(backend):
            os.kill(backend, signal.SIGTERM)


@pytest.mark.parametrize("replaced", [False, True])
async def test_a_recovered_project_knows_its_users_file(server_url, tmp_path, replaced):  # noqa: F811
    """T-342: a save after a recovery asks nothing while the user's file is as it was, and never overwrites
    one that another program put there."""
    stack: list = []
    target = tmp_path / "a.coypub"
    app = await _app(server_url, stack)
    await _saved(app, target)
    await _ok(app, "project.set_setting", SETTING)
    await _ok(app, "project.close", {"keep": True})
    (copy,) = (await _ok(app, "recovery.list"))["copies"]
    opened = await _ok(app, "recovery.open", {"recovery_id": copy["recovery_id"]})
    assert opened["path"] == str(target)
    assert (await _ok(app, "project.file_state"))["state"] == "same"
    if replaced:
        other = tmp_path / "incoming"
        other.write_bytes(b"another revision")
        os.replace(other, target)
        assert (await _ok(app, "project.file_state"))["state"] == "replaced"
        assert _code(await app.call("project.save")) == "E_FILE_REPLACED"
        assert target.read_bytes() == b"another revision"
    else:
        await _ok(app, "project.save")
    await _leave(stack)


async def test_work_that_cannot_be_kept_now_is_said_to_wait(server_url, own_home):  # noqa: F811
    """The recovery folder cannot be made. The answer says so, the store stays, and the work is offered as
    soon as it can be moved."""
    stack: list = []
    app = await _app(server_url, stack)
    await _ok(app, "project.new", {"crs": "EPSG:5514"})
    await _ok(app, "project.set_setting", SETTING)
    recovery.rescue_dead()  # the start's own clean-up is over
    folder = paths.recovery_dir()
    shutil.rmtree(folder, ignore_errors=True)
    folder.parent.mkdir(parents=True, exist_ok=True)
    folder.write_bytes(b"in the way")
    closed = await _ok(app, "project.close", {"keep": True})
    assert closed == {"kept": False, "recovery_id": "", "unkept": "waiting"}
    assert [root for root in store.stores_root().iterdir() if recovery.has_note(root)]
    assert await _ok(app, "recovery.list") == {"copies": [], "waiting": 1}
    folder.unlink()
    listed = await _ok(app, "recovery.list")
    assert len(listed["copies"]) == 1 and listed["waiting"] == 0
    await _leave(stack)


@pytest.mark.parametrize("readable", [True, False])
async def test_a_copy_from_before_the_whole_stamp_knows_its_file(
    server_url,  # noqa: F811
    tmp_path,
    monkeypatch,
    readable,
):
    """A note of an earlier Builder has the size and the time of the user's file only (T-384 A)."""
    stack: list = []
    target = tmp_path / "a.coypub"
    app = await _app(server_url, stack)
    await _saved(app, target)
    await _ok(app, "project.set_setting", SETTING)
    await _ok(app, "project.close", {"keep": True})
    (copy,) = (await _ok(app, "recovery.list"))["copies"]
    record = paths.recovery_dir() / copy["recovery_id"] / recovery.RECORD_FILE
    told = json.loads(record.read_bytes())
    for key in ("file_id", "sha256"):
        del told["note"][key]
    record.write_text(json.dumps(told), encoding="utf-8")
    if not readable:
        take = file_stamp.take

        def held(path):
            if path == target:
                raise PermissionError(13, "Permission denied", str(path))
            return take(path)

        monkeypatch.setattr(file_stamp, "take", held)
    opened = await _ok(app, "recovery.open", {"recovery_id": copy["recovery_id"]})
    if readable:
        assert opened["path"] == str(target)
        assert (await _ok(app, "project.file_state"))["state"] == "same"
        assert not (await _ok(app, "project.save"))["dirty"]
    else:
        assert opened["path"] is None and len(opened["warnings"]) == 1
    await _leave(stack)


def _without_note(monkeypatch, failures: list[int]) -> None:
    """The next `failures[0]` writes of a session's note fail."""
    write = recovery._write_json

    def failing(target: Path, content: object) -> None:
        if target.name == store.NOTE_FILE and failures[0] > 0:
            failures[0] -= 1
            raise PermissionError("held by a scanner")
        write(target, content)

    monkeypatch.setattr(recovery, "_write_json", failing)


@pytest.mark.parametrize("ends", ["close", "disconnect"])
async def test_a_note_that_was_never_written_loses_no_work(server_url, monkeypatch, ends):  # noqa: F811
    stack: list = []
    app = await _app(server_url, stack)
    _without_note(monkeypatch, [1000])
    await _ok(app, "project.new", {"crs": "EPSG:5514"})
    await _ok(app, "project.set_setting", SETTING)
    if ends == "close":
        assert (await _ok(app, "project.close", {"keep": True}))["kept"]
    app = await _reopened(server_url, stack)
    (copy,) = (await _ok(app, "recovery.list"))["copies"]
    opened = await _ok(app, "recovery.open", {"recovery_id": copy["recovery_id"]})
    assert opened["dirty"] and copy["name"] == "Untitled"
    await _leave(stack)


async def test_work_with_no_note_and_no_folder_is_said_to_be_lost(server_url, monkeypatch):  # noqa: F811
    stack: list = []
    app = await _app(server_url, stack)
    _without_note(monkeypatch, [1000])
    await _ok(app, "project.new", {"crs": "EPSG:5514"})
    await _ok(app, "project.set_setting", SETTING)
    monkeypatch.setattr(recovery, "_move", _refuse)
    held = set(store.stores_root().iterdir())
    closed = await _ok(app, "project.close", {"keep": True})
    assert closed == {"kept": False, "recovery_id": "", "unkept": "lost"}
    assert any((root / working_copy.WORKING_FILE).is_file() for root in held), "the store was discarded"
    await _leave(stack)


def _refuse(*_args: object) -> str:
    raise OSError("the disk is full")


def _projects_noted(monkeypatch) -> list:
    """The projects the server opens, saves or makes from now on, newest last."""
    held: list = []
    noted = handlers.note_for_recovery

    def seen(session, project) -> None:
        held.append(project)
        noted(session, project)

    monkeypatch.setattr(handlers, "note_for_recovery", seen)
    return held


async def test_a_missing_note_is_written_before_the_next_change(server_url, monkeypatch):  # noqa: F811
    """Then a backend that dies later has left it, with the state the file held at the open."""
    stack: list = []
    held = _projects_noted(monkeypatch)
    app = await _app(server_url, stack)
    _without_note(monkeypatch, [1])
    await _ok(app, "project.new", {"crs": "EPSG:5514"})
    root = held[-1].store.root
    assert not recovery.has_note(root)
    await _ok(app, "project.set_setting", SETTING)
    assert json.loads((root / store.NOTE_FILE).read_bytes())["position"] == [0, 0]
    await _leave(stack)


@pytest.mark.parametrize("ends", ["close", "disconnect"])
async def test_a_change_only_memory_holds_is_kept(server_url, tmp_path, monkeypatch, ends):  # noqa: F811
    """A change whose write failed has no history entry: the working copy stands where the file stands, before
    and after it is written from memory."""
    stack: list = []
    target = tmp_path / "a.coypub"
    held = _projects_noted(monkeypatch)
    app = await _app(server_url, stack)
    await _saved(app, target)
    project = held[-1]
    project.settings = {**project.settings, SETTING["key"]: SETTING["value"]}
    commands.mark_stale(Session(session_id="x", expected_token=None), project)
    if ends == "close":
        assert (await _ok(app, "project.close", {"keep": True}))["kept"]
    app = await _reopened(server_url, stack)
    (copy,) = (await _ok(app, "recovery.list"))["copies"]
    await _ok(app, "recovery.open", {"recovery_id": copy["recovery_id"]})
    assert held[-1].settings[SETTING["key"]] == SETTING["value"]
    await _leave(stack)


@pytest.mark.parametrize("kind", ["pointcloud", "reality_mesh"])
async def test_linked_scans_are_read_again_without_the_project_file(server_url, tmp_path, kind):  # noqa: F811
    """The project has no path, its links still start from the folder of its file, and this computer's display
    tiles are gone: they are made again from the linked file."""
    stack: list = []
    (tmp_path / "data").mkdir()
    settings = {**SETTINGS}
    if kind == "pointcloud":
        source, caches = scan_file(tmp_path / "data", 20_000)[0], pointcloud_store
        method, listed, name = "pointcloud.tiles", "clouds", "cloud_id"
    else:
        source, caches = _obj(tmp_path / "data", TRIANGLE + "f 1 2 3\n"), mesh_store
        method, listed, name = "realitymesh.tiles", "meshes", "mesh_id"
        settings["insertion_point"] = [-740_000.0, -1_040_000.0, 200.0]
    target = tmp_path / "p.coypub"
    app = await _app(server_url, stack)
    await _ok(app, "project.new", {"crs": "EPSG:5514"})
    wanted = {"paths": [str(source)], "kind": kind, "settings": settings, "storage": "linked"}
    await _ok(app, "import.run", wanted)
    await _ok(app, "project.save", {"path": str(target)})
    await _ok(app, "project.set_setting", SETTING)
    await _ok(app, "project.close", {"keep": True})
    target.unlink()
    (copy,) = (await _ok(app, "recovery.list"))["copies"]
    assert (await _ok(app, "recovery.open", {"recovery_id": copy["recovery_id"]}))["path"] is None
    caches.CACHE.forget()
    shutil.rmtree(caches.CACHE.root())
    (item,) = (await _ok(app, method.replace("tiles", "list")))[listed]
    assert item["ready"] is False
    made = await _ok(app, method, {name: item["id"], "job_id": "again"})
    assert made["tiles"] >= 1
    await _leave(stack)


async def test_a_drive_that_does_not_answer_holds_nothing_up(server_url, tmp_path, monkeypatch):  # noqa: F811
    """The original of a kept project is on a network drive that is gone: a look at it never ends."""
    stack: list = []
    target = tmp_path / "a.coypub"
    app = await _app(server_url, stack)
    await _saved(app, target)
    await _ok(app, "project.set_setting", SETTING)
    await _ok(app, "project.close", {"keep": True})
    stamp, back = recovery._stamp, threading.Event()

    def silent(path: Path):
        if path == target:
            back.wait(30)
        return stamp(path)

    monkeypatch.setattr(recovery, "_stamp", silent)
    monkeypatch.setattr(recovery, "STAMP_LIMIT_S", 0.2)
    try:
        started = time.monotonic()
        (copy,) = (await _ok(app, "recovery.list"))["copies"]
        opened = await _ok(app, "recovery.open", {"recovery_id": copy["recovery_id"]})
        assert time.monotonic() - started < 10.0, "it waited for the drive"
    finally:
        back.set()
    assert copy["file_state"] == "missing"
    assert opened["path"] is None and "cannot be found" in opened["warnings"][0]
    await _leave(stack)


def test_many_silent_files_share_one_limit(tmp_path, monkeypatch):
    back = threading.Event()
    monkeypatch.setattr(recovery, "_stamp", lambda _path: back.wait(30) and (1, 1))
    monkeypatch.setattr(recovery, "STAMP_LIMIT_S", 0.2)
    note = recovery.SessionNote("n", "x", 1, 1, None)
    found = [recovery.Copy(str(i), replace(note, path=str(tmp_path / str(i))), 0.0, 1) for i in range(10)]
    started = time.monotonic()
    try:
        assert recovery.file_states(found) == ["missing"] * 10
        assert time.monotonic() - started < 1.5
    finally:
        back.set()


@pytest.mark.usefixtures("marks_count")
@pytest.mark.parametrize("why", ["locked", "read_only"])
async def test_a_copy_whose_file_cannot_be_written_opens_without_it(server_url, tmp_path, why):  # noqa: F811
    stack: list = []
    target = tmp_path / "a.coypub"
    app = await _app(server_url, stack)
    await _saved(app, target)
    await _ok(app, "project.set_setting", SETTING)
    await _ok(app, "project.close", {"keep": True})
    before = target.read_bytes()
    holder = None
    if why == "locked":
        holder = _living(HOLDS_FILE, target)
    else:
        os.chmod(target, stat.S_IREAD)
    try:
        (copy,) = (await _ok(app, "recovery.list"))["copies"]
        assert copy["file_state"] == "same"
        opened = await _ok(app, "recovery.open", {"recovery_id": copy["recovery_id"]})
        assert (opened["path"], opened["name"]) == (None, "a")
        assert opened["dirty"] and not opened["read_only"]
        (warning,) = opened["warnings"]
        assert "cannot be written now" in warning
        assert _code(await app.call("project.save")) == "E_BAD_PARAMS"
        assert target.read_bytes() == before
        assert project_lock.lock_path(target).exists() == (why == "locked")  # the holder's lock is its own
    finally:
        os.chmod(target, stat.S_IREAD | stat.S_IWRITE)
        if holder is not None:
            holder.kill()
            holder.wait(timeout=30)
    await _leave(stack)


HOLDS_FILE = """
import sys, time
from pathlib import Path
from coypu_document import lock
assert lock.acquire(Path(sys.argv[1])).held is not None
print("holds", flush=True)
time.sleep(60)
"""
HOLDS_STORE = """
import sys, time
from pathlib import Path
from coypu_document import store
state, fd = store.take_lock(Path(sys.argv[1]))
assert state == store.FREE
print("holds", flush=True)
time.sleep(60)
"""


def _living(program: str, *args: Path) -> subprocess.Popen:
    """A second process that holds what `program` takes, until it is killed or a minute has passed."""
    process = subprocess.Popen(
        [sys.executable, "-c", program, *map(str, args)], stdout=subprocess.PIPE, text=True
    )
    assert process.stdout is not None and process.stdout.readline().strip() == "holds"
    return process


def test_the_store_of_a_second_living_backend_is_left_alone():
    """Two apps are open. The start of one never takes the work out of the other's hands, whatever the age of
    the marker; when that backend dies, the work is kept."""
    root = store.stores_root() / "other"
    root.mkdir(parents=True)
    (root / store.MARKER).touch()
    with contextlib.closing(sqlite3.connect(root / working_copy.WORKING_FILE)) as conn:
        conn.execute("CREATE TABLE work (what TEXT)")
    recovery.note_session(root, "n", None, None)
    old = time.time() - 2 * store.WORK_KEPT_S
    os.utime(root / store.MARKER, (old, old))
    os.utime(root, (old, old))
    backend = _living(HOLDS_STORE, root)
    try:
        assert recovery.rescue_dead() == 0
        recovery.start_up()
        assert recovery.copies() == []
        assert recovery.has_note(root) and (root / working_copy.WORKING_FILE).is_file()
    finally:
        backend.kill()
        backend.wait(timeout=30)
    _rescue_the_dead()
    assert len(recovery.copies()) == 1 and not root.exists()
