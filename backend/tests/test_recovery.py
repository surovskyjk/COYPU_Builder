"""T-326: the recovery copy of unsaved work (ADR 0014 §6)."""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import shutil
import signal
import sqlite3
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from websockets.asyncio.client import connect

from coypu_document import file_stamp, recovery, store, working_copy
from coypu_protocol import discovery, paths
from coypu_server import app as server_app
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
    assert (await _ok(app, "project.close", {"keep": False})) == {
        "kept": False,
        "recovery_id": "",
    }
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
        # Windows calls a killed process ended a moment before it lets go of its locks, and until then the
        # store is passed over. The app asks again at every `recovery.list`, and so does this.
        while time.monotonic() < deadline + 8.0:
            recovery.rescue_dead()
            left = [root for root in store.stores_root().iterdir() if recovery.has_note(root)]
            if not left:
                break
            await asyncio.sleep(0.05)
        assert left == [], "the store of the killed backend was never let go"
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


async def test_a_file_that_cannot_be_read_gives_no_path(server_url, tmp_path, monkeypatch):  # noqa: F811
    stack: list = []
    target = tmp_path / "a.coypub"
    app = await _app(server_url, stack)
    await _saved(app, target)
    await _ok(app, "project.set_setting", SETTING)
    await _ok(app, "project.close", {"keep": True})
    (copy,) = (await _ok(app, "recovery.list"))["copies"]

    real = file_stamp.take

    def held(path):
        if path != target:
            return real(path)
        raise PermissionError(13, "Permission denied", str(path))

    monkeypatch.setattr(file_stamp, "take", held)
    opened = await _ok(app, "recovery.open", {"recovery_id": copy["recovery_id"]})
    assert opened["path"] is None and len(opened["warnings"]) == 1
    await _leave(stack)
