"""T-166 Part A review, items 4 to 9 and 11, over the wire: the lock is taken before a file is read, a folder
that takes no lock file opens read-only, a pipelined write behind an open of a locked file is refused, a
read-only open takes no lock, a read-only session can Save As, a reopen keeps its lock, and each release point
gives its lock back. The sessions are in this process, so a live holder is this process."""

from __future__ import annotations

import asyncio
import errno
import json
import os
import re
import socket
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
from websockets.asyncio.client import ClientConnection, connect

from coypu_document import coypub
from coypu_document import lock as project_lock
from coypu_kernel import __version__
from coypu_protocol import PROTOCOL_VERSION
from coypu_protocol.codec import decode_frame, encode_frame
from coypu_protocol.messages import Envelope
from coypu_server import handlers
from coypu_server.app import serve
from fixtures.synthetic.project_wire import KRALUPY_COYPU, Client, _doc_file, _sha
from timing_budget import assert_answered_meanwhile

LOCAL_MINUTE = re.compile(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}")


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
    port = server.sockets[0].getsockname()[1]
    return f"ws://127.0.0.1:{port}"


@asynccontextmanager
async def _session(server_url: str) -> AsyncIterator[Client]:
    """One app connection with a new project."""
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        yield client


@asynccontextmanager
async def _holding(server_url: str, target: Path) -> AsyncIterator[Client]:
    """A session that saves an empty project to `target`, and so holds that file's lock while it runs."""
    async with _session(server_url) as client:
        await client.ok("s", "project.save", {"path": str(target)})
        yield client


async def _raw_reply(ws, request_id: str) -> Envelope:
    """The reply to `request_id`, skipping events, for requests sent without waiting for their replies."""
    while True:
        envelope, _tail = decode_frame(await ClientConnection.recv_unfiltered(ws))
        if envelope.type != "evt" and envelope.id == request_id:
            return envelope


# --- the lock comes before the read ----------------------------------------------------------------------


async def test_the_lock_is_taken_before_the_file_is_read(server_url, tmp_path, monkeypatch):
    target = _doc_file(tmp_path, "ordered.coypub")
    seen: list[bool] = []
    real_open = handlers._open_blocking

    def watching(path, store, links_from):
        seen.append(project_lock.lock_path(path).exists())  # the record is taken before the read
        return real_open(path, store, links_from)

    monkeypatch.setattr(handlers, "_open_blocking", watching)
    async with _session(server_url) as client:
        opened = await client.ok("o", "project.open", {"path": str(target)})
    assert seen == [True]
    assert opened["read_only"] is False


async def test_a_failed_read_releases_the_lock_the_open_took(server_url, tmp_path, monkeypatch):
    target = _doc_file(tmp_path, "failed.coypub")

    def refused(path, store, links_from):
        raise coypub.ProjectFileError("this file cannot be read")

    monkeypatch.setattr(handlers, "_open_blocking", refused)
    async with _session(server_url) as client:
        reply, _ = await client.call("o", "project.open", {"path": str(target)})
        assert (reply.type, reply.error.code) == ("err", "E_BAD_PARAMS")
    assert not project_lock.lock_path(target).exists()


def _keyed(state) -> dict[str, dict]:
    """The values of each warning of a project's state, by key; the references stand beside the sentences."""
    assert [ref["message"] for ref in state["warning_refs"]] == state["warnings"]
    return {ref["key"]: ref["args"] for ref in state["warning_refs"]}


@pytest.mark.parametrize("reason", ["for_reading", "file", "folder", "lock_busy"])
def test_every_reason_without_a_holder_has_its_refusal_and_its_warning(reason):
    lock = handlers._read_only_lock(Path("line.coypub"), reason)
    assert lock.why.key == f"project.read_only_{reason}" and "'line'" in lock.why
    assert [warning.key for warning in lock.warnings] == [f"open.read_only_{reason}"]


@pytest.mark.parametrize("key", ["project.read_only_locked", "open.read_only_locked", "open.stale_lock"])
def test_an_unreadable_lock_record_has_a_sentence_without_its_values(key):
    said = handlers._by_holder(key, None, name="line", lock="line.coypub.lock")
    assert said.key == f"{key}_unknown" and "line" in said


def test_a_lock_that_is_taken_over_names_who_left_it():
    left = project_lock.LockHolder(
        pid=7, host="elsewhere", user="somebody", time="2026-01-01T10:00:00+00:00", app_version="0"
    )
    taken = project_lock.Acquisition(held=None, holder=None, previous=left, took_over=True)
    (said,) = handlers._lock_warnings("line.coypub", taken)
    ref = handlers._warning_ref(said)
    assert (ref.key, ref.message) == ("open.stale_lock", str(said)) and left.describe() in ref.message
    assert (ref.args["pid"], ref.args["host"], ref.args["user"]) == (7, "elsewhere", "somebody")


# --- a second session, a folder that takes no lock, a pipelined write --------------------------------------


async def test_a_second_session_opens_read_only_and_names_the_holder_and_the_lock_file(server_url, tmp_path):
    target = tmp_path / "shared.coypub"
    async with _holding(server_url, target):
        async with _session(server_url) as second:
            opened = await second.ok("o", "project.open", {"path": str(target)})
            assert opened["read_only"] is True and opened["holder"]["pid"] == os.getpid()
            warning = next(w for w in opened["warnings"] if "open read-only" in w)
            assert "reopen the file to edit it" in warning
            assert "shared.coypub.lock" in warning
            assert LOCAL_MINUTE.search(warning)  # the time in local minutes
            refused, _ = await second.call("s", "project.save", None)
            assert (refused.type, refused.error.code) == ("err", "E_READ_ONLY")
            assert refused.error.key == "project.read_only_locked"
            assert "is open for editing elsewhere" in refused.error.message
            assert refused.error.args["pid"] == os.getpid() and LOCAL_MINUTE.search(refused.error.message)
            assert _keyed(opened)["open.read_only_locked"]["lock"] == "shared.coypub.lock"


async def test_a_folder_that_takes_no_lock_file_opens_read_only_with_no_holder(
    server_url, tmp_path, monkeypatch
):
    target = _doc_file(tmp_path, "folder.coypub")
    original = Path.write_bytes

    def refuse_staged(self, data):
        if self.name.endswith(".tmp"):
            raise PermissionError(errno.EACCES, "the folder is read-only")
        return original(self, data)

    monkeypatch.setattr(Path, "write_bytes", refuse_staged)
    async with _session(server_url) as client:
        opened = await client.ok("o", "project.open", {"path": str(target)})
    assert opened["read_only"] is True and opened["holder"] is None
    assert "This folder cannot be written, so 'folder.coypub' is open read-only." in opened["warnings"]
    assert not any(".tmp" in w for w in opened["warnings"])
    assert _keyed(opened)["open.read_only_folder"] == {"name": "folder.coypub"}


async def test_a_write_pipelined_behind_an_open_of_a_locked_file_is_refused(server_url, tmp_path):
    target = tmp_path / "pipelined.coypub"
    async with _holding(server_url, target):
        async with _session(server_url) as second:
            ws = second.ws
            # both requests go out before either reply is read: the import is admitted before the open ends
            await ws.send(
                encode_frame(
                    Envelope(
                        v=PROTOCOL_VERSION,
                        id="o",
                        type="req",
                        method="project.open",
                        params={"path": str(target)},
                    )
                )
            )
            await ws.send(
                encode_frame(
                    Envelope(
                        v=PROTOCOL_VERSION,
                        id="i",
                        type="req",
                        method="import.coypu",
                        params={"path": str(KRALUPY_COYPU)},
                    )
                )
            )
            opened = await _raw_reply(ws, "o")
            imported = await _raw_reply(ws, "i")
            assert opened.type == "res" and opened.result["read_only"] is True
            assert (imported.type, imported.error.code) == ("err", "E_READ_ONLY")
            assert imported.error.key.startswith("project.read_only_")
            state = await second.ok("g", "project.get")
            assert state["dirty"] is False and state["read_only"] is True


# --- a read-only open, Save As from a read-only session, a reopen -----------------------------------------


async def test_a_read_only_open_takes_no_lock_and_is_clean(server_url, tmp_path):
    target = _doc_file(tmp_path, "reading.coypub")
    async with _session(server_url) as client:
        opened = await client.ok("o", "project.open", {"path": str(target), "read_only": True})
        for method in ("project.save", "history.undo"):
            refused, _ = await client.call(method, method, None)
            assert (refused.error.code, refused.error.key, refused.error.args) == (
                "E_READ_ONLY",
                "project.read_only_for_reading",
                {"name": "reading"},
            )
    assert opened["read_only"] is True and opened["holder"] is None and opened["dirty"] is False
    assert _keyed(opened) == {"open.read_only_for_reading": {"name": "reading.coypub"}}
    assert any("was opened for reading" in w for w in opened["warnings"])
    assert not project_lock.lock_path(target).exists()


async def test_save_as_from_a_read_only_session_edits_the_new_file_and_save_stays_refused(
    server_url, tmp_path
):
    target = tmp_path / "held.coypub"
    other = tmp_path / "copy.coypub"
    async with _holding(server_url, target):
        holder_record = project_lock.lock_path(target).read_bytes()
        async with _session(server_url) as second:
            await second.ok("o", "project.open", {"path": str(target)})
            refused, _ = await second.call("s", "project.save", {"path": str(target)})
            assert refused.error.code == "E_READ_ONLY"
            saved = await second.ok("s2", "project.save", {"path": str(other)})
            assert saved["read_only"] is False and saved["holder"] is None
            assert project_lock.lock_path(other).exists()  # the session holds the new file's lock now
            assert project_lock.lock_path(target).read_bytes() == holder_record  # the holder's is untouched
            await second.ok("s3", "project.save")  # an editable session saves to its own file


async def test_reopening_the_file_the_session_edits_keeps_its_lock(server_url, tmp_path):
    target = tmp_path / "reopen.coypub"
    async with _holding(server_url, target) as client:
        before = project_lock.lock_path(target).read_bytes()
        reopened = await client.ok("o", "project.open", {"path": str(target)})
        assert reopened["read_only"] is False
        assert project_lock.lock_path(target).read_bytes() == before  # no release and no re-acquire


async def test_a_failed_save_as_releases_the_new_lock(server_url, tmp_path, monkeypatch):
    target = tmp_path / "first.coypub"
    other = tmp_path / "second.coypub"
    async with _holding(server_url, target) as client:

        def full_disk(*_args, **_kwargs):
            raise OSError("no space left on the device")

        monkeypatch.setattr(handlers, "_publish_working", full_disk)
        reply, _ = await client.call("s2", "project.save", {"path": str(other)})
        assert (reply.type, reply.error.code) == ("err", "E_INTERNAL")
        assert not project_lock.lock_path(other).exists()  # the new lock went with the failed save
        assert project_lock.lock_path(target).exists()  # the old file's lock is still this session's


async def test_save_as_onto_a_file_another_live_process_edits_is_refused_and_writes_nothing(
    server_url, tmp_path
):
    target = tmp_path / "busy.coypub"
    async with _holding(server_url, target):
        before = _sha(target)
        async with _session(server_url) as second:
            reply, _ = await second.call("s", "project.save", {"path": str(target)})
            assert (reply.type, reply.error.code) == ("err", "E_BAD_PARAMS")
            assert "open for editing by" in reply.error.message
            assert _sha(target) == before
            assert (await second.ok("g", "project.get"))["path"] is None  # the file was not taken


# --- every release point gives the lock back -----------------------------------------------------------


async def test_the_lock_is_released_on_project_new_save_as_and_close(server_url, tmp_path):
    first_file = tmp_path / "one.coypub"
    second_file = tmp_path / "two.coypub"
    third_file = tmp_path / "three.coypub"
    async with _holding(server_url, first_file) as client:
        assert project_lock.lock_path(first_file).exists()
        await client.ok("n", "project.new", {"crs": "EPSG:5514"})  # a project replace
        assert not project_lock.lock_path(first_file).exists()

        await client.ok("s2", "project.save", {"path": str(second_file)})
        await client.ok("s3", "project.save", {"path": str(third_file)})  # Save As to a new path
        assert not project_lock.lock_path(second_file).exists()
        assert project_lock.lock_path(third_file).exists()

    # the connection has closed: its session ends and the project's lock goes with it
    for _ in range(200):
        if not project_lock.lock_path(third_file).exists():
            break
        await asyncio.sleep(0.02)
    assert not project_lock.lock_path(third_file).exists()


# --- the save's lock wait is off the event loop (T-166 B1, item 6) -----------------------------------------


async def test_a_save_waiting_on_a_guard_does_not_block_a_cheap_request(server_url, tmp_path):
    target = tmp_path / "waiting.coypub"
    guard = project_lock.guard_path(target)
    # a guard held by a live process on this host (this one): the save's acquisition waits for it
    record = {
        "pid": os.getpid(),
        "host": socket.gethostname(),
        "user": "someone",
        "time": "2026-12-01T00:00:00+00:00",
        "app_version": __version__,
    }
    guard.write_bytes(json.dumps(record).encode("ascii"))
    hello = {"client": "pytest", "client_version": "0"}
    async with connect(server_url) as saver_ws, connect(server_url) as cheap_ws:
        saver = Client(saver_ws)
        await saver.new_project()
        cheap = Client(cheap_ws)
        assert (await cheap.call("hello", "session.hello", hello))[0].type == "res"
        save = asyncio.ensure_future(saver.call("save", "project.save", {"path": str(target)}))
        await asyncio.sleep(0.3)  # the save is now waiting on the guard
        assert not save.done()
        pong, _ = await asyncio.wait_for(cheap.call("ping", "session.ping", {"client_time_ms": 1}), 1.0)
        assert pong.type == "res"
        guard.unlink()  # the save may now take the guard and finish
        reply, _ = await asyncio.wait_for(save, 20)
    assert reply.type == "res", reply.error


async def test_pings_are_answered_within_100_ms_while_a_save_waits_on_a_guard(server_url, tmp_path):
    """T-166 B1, item B2: the save's wait for a guard runs off the event loop, so every ping of another
    connection is answered within 100 ms for the whole wait (the reviewer measured a 9.97 s stall before)."""
    target = tmp_path / "waiting-pings.coypub"
    guard = project_lock.guard_path(target)
    record = {
        "pid": os.getpid(),
        "host": socket.gethostname(),
        "user": "someone",
        "time": "2026-12-01T00:00:00+00:00",
        "app_version": __version__,
    }
    guard.write_bytes(json.dumps(record).encode("ascii"))
    hello = {"client": "pytest", "client_version": "0"}
    latencies: list[float] = []
    async with connect(server_url) as saver_ws, connect(server_url) as cheap_ws:
        saver = Client(saver_ws)
        await saver.new_project()
        cheap = Client(cheap_ws)
        assert (await cheap.call("hello", "session.hello", hello))[0].type == "res"
        save = asyncio.ensure_future(saver.call("save", "project.save", {"path": str(target)}))
        for index in range(30):
            await asyncio.sleep(0.05)
            started = asyncio.get_running_loop().time()
            pong, _ = await asyncio.wait_for(
                cheap.call(f"p{index}", "session.ping", {"client_time_ms": 1}), 5.0
            )
            latencies.append(asyncio.get_running_loop().time() - started)
            assert pong.type == "res"
        assert not save.done()  # the save was waiting the whole time
        guard.unlink()
        await asyncio.wait_for(save, 20)
    assert_answered_meanwhile(latencies, 0.1, 9.0, "while a save waits on a guard", least=30)
