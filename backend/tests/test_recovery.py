"""T-326: the recovery copy of unsaved work (ADR 0014 §6)."""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from websockets.asyncio.client import connect

from coypu_document import recovery, store
from coypu_protocol import discovery, paths
from coypu_server import app as server_app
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
    assert (await _ok(app, "project.close", {"keep": False})) == {"kept": False}
    app = await _reopened(server_url, stack)
    assert (await _ok(app, "recovery.list"))["copies"] == []
    await _leave(stack)


async def test_project_close_keeps_the_work_and_lets_the_file_go(server_url, tmp_path):  # noqa: F811
    stack: list = []
    target = tmp_path / "a.coypub"
    app = await _app(server_url, stack)
    await _saved(app, target)
    await _ok(app, "project.set_setting", SETTING)
    assert (await _ok(app, "project.close", {"keep": True})) == {"kept": True}
    assert not list(tmp_path.glob("*.lock"))
    assert _code(await app.call("project.get")) == "E_NO_PROJECT"
    assert (await _ok(app, "project.close", {"keep": True})) == {"kept": False}
    assert len((await _ok(app, "recovery.list"))["copies"]) == 1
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
    assert _code(await app.call("recovery.open", {"recovery_id": copy.recovery_id})) == "E_BAD_PARAMS"
    assert len(recovery.copies()) == 1
    for bad in ("../" + copy.recovery_id, "", "0" * 32):
        assert _code(await app.call("recovery.open", {"recovery_id": bad})) == "E_NOT_FOUND"
        assert (await _ok(app, "recovery.delete", {"recovery_id": bad})) == {"deleted": False}
    assert (await _ok(app, "recovery.delete", {"recovery_id": copy.recovery_id})) == {"deleted": True}
    assert not list(paths.recovery_dir().iterdir())
    await _leave(stack)


async def test_a_joined_program_can_use_none_of_it(server_url):  # noqa: F811
    stack: list = []
    await _app(server_url, stack)
    joined = await _connect(server_url, {"join": "app", "scope": "full"}, stack)
    for method in server_app.APP_ONLY:
        assert _code(await joined.call(method, {"keep": False, "recovery_id": "0" * 32})) == "E_FORBIDDEN"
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
    os.utime(root, (old, old))
    recovery.start_up()
    assert not root.exists()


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
@pytest.mark.parametrize("dies", ["app", "both"])
async def test_the_backend_of_a_killed_app_ends_and_leaves_the_work(own_home, monkeypatch, between, dies):
    """The app is killed, and with it, in the worst case, the backend. Nothing of the token is in the copy."""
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
        killed = signal.SIGTERM if sys.platform == "win32" else signal.SIGKILL
        if dies == "both":
            os.kill(backend, killed)
        os.kill(parent.pid, killed)  # not collected yet: a zombie, as under a parent that is busy
        deadline = time.monotonic() + 8.0
        while discovery.pid_alive(backend) and time.monotonic() < deadline:
            await asyncio.sleep(0.05)
        assert not discovery.pid_alive(backend), "the backend outlived its app"
        recovery.rescue_dead()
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
