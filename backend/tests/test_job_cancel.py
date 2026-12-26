"""T-163 Part B: jobs on the wire. A long request carries a `job_id`; `job.cancel` and a closing connection
cancel it, and through its token its reader threads and child processes; a deadline fails it with
`E_DEADLINE`; its progress is sent at most 10 times a second; its reply carries the revision it started from;
a cancelled import records nothing and a cancelled open leaves the previous project.
"""

from __future__ import annotations

import asyncio
import multiprocessing
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

import pytest
from websockets.asyncio.client import connect

from coypu_io_gis import jobs
from coypu_io_gis.providers import fetch
from coypu_io_gis.sources import payload_codec as pc
from coypu_io_gis.vector import dxf as dxf_module
from coypu_kernel.cancel import Cancelled, CancelToken
from coypu_protocol import PROTOCOL_VERSION
from coypu_protocol.codec import decode_frame, encode_frame
from coypu_protocol.discovery import pid_alive
from coypu_protocol.messages import JOB_METHODS, METHODS, Envelope, ErrorCode
from coypu_server import app as app_module
from coypu_server import handlers
from coypu_server import session as session_module
from coypu_server.app import serve
from coypu_server.session import PROGRESS_INTERVAL_S, Job, JobRegistry
from fixtures.synthetic.project_wire import FIXTURES, KRALUPY_COYPU
from test_context_changes import _three_houses
from test_document_edits import Wire
from test_dxf_reader import _write_lines

KRALUPY_XML = FIXTURES / "kralupy" / "kralupy_neratovice_092.xml"
HELLO = {"client": "pytest", "client_version": "0"}
PROBE = "coypu_io_gis.job_probes:sleep_and_report"
CANCEL_WITHIN_S = 1.0
DXF_CANCEL_LINES = 80_000  # a walk of seconds: a reader that never checks its token misses the budget


@pytest.fixture
async def server_url():
    srv = await serve(host="127.0.0.1", port=0, allow_no_token=True)
    try:
        yield f"ws://127.0.0.1:{srv.sockets[0].getsockname()[1]}"
    finally:
        srv.close()
        await srv.wait_closed()


async def _send(ws, request_id: str, method: str, params: dict[str, Any] | None = None) -> None:
    await ws.send(
        encode_frame(Envelope(v=PROTOCOL_VERSION, id=request_id, type="req", method=method, params=params))
    )


async def _reply(ws, request_id: str, timeout: float = 30.0) -> Envelope:
    async with asyncio.timeout(timeout):
        while True:
            envelope, _tail = decode_frame(await ws.recv())
            if envelope.id == request_id:
                return envelope


async def _ok(ws, request_id: str, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    await _send(ws, request_id, method, params)
    reply = await _reply(ws, request_id)
    assert reply.type == "res", reply.error
    return reply.result


def _houses_body(path: Path, job_id: str | None = None) -> dict[str, Any]:
    body: dict[str, Any] = {
        "settings": {"horizontal_crs": "EPSG:5514"},
        "kind": "buildings",
        "path": str(path),
    }
    if job_id is not None:
        body["job_id"] = job_id
    return body


@pytest.fixture
def parse_in_a_sleeping_child(monkeypatch, tmp_path):
    """Every parse runs in a child process (`PROCESS_PARSE_BYTES` = 0), and the child the import starts is the
    probe that writes its pid and sleeps for a minute: an import that is parsing in a child until something
    ends it. The token is the one the import's parse hands `run_job`, so a cancel reaches the child only
    through the job's token."""
    report = tmp_path / "child.pid"
    original = jobs.run_job

    def sleeping(target, args, deadline_s, label=None, token=None):
        return original(PROBE, (str(report),), deadline_s, label, token)

    monkeypatch.setattr(jobs, "PROCESS_PARSE_BYTES", 0)
    monkeypatch.setattr(jobs, "run_job", sleeping)
    return report


async def _child_pid(report: Path, timeout: float = 30.0) -> int:
    async with asyncio.timeout(timeout):
        while not report.exists():
            await asyncio.sleep(0.02)
    return int(report.read_text(encoding="ascii"))


async def _gone_within(pid: int, seconds: float) -> float:
    """Seconds until the process `pid` has ended; fails when it runs past `seconds`."""
    start = time.perf_counter()
    while pid_alive(pid):
        assert time.perf_counter() - start < seconds, f"child {pid} still runs after {seconds} s"
        await asyncio.sleep(0.01)
    return time.perf_counter() - start


def _job_children() -> list[multiprocessing.Process]:
    from coypu_io_mesh import repair

    worker = repair.worker_pid()
    return [child for child in multiprocessing.active_children() if child.pid != worker]


# --- the protocol -------------------------------------------------------------------------------------------


def test_the_long_requests_are_jobs_and_job_cancel_is_answered_by_the_read_loop():
    expected = {
        "project.open",
        "import.landxml",
        "import.inspect",
        "import.run",
        "import.coypu",
        "import.kinematics",
        "corridor.build",  # T-179
        "kinematics.compute",  # T-170 B2: the shared engines in a child process
        "checks.run",
        "model.import",
        "ifc.export",  # T-222: the export job writes beside its target and renames on success
        "ifc.validate",  # T-222: it reads a user-supplied file
        "drawing.compose",  # T-215 B: it composes a sheet on a worker thread, under the request's token
        "quantities.compute",  # T-211 B: the engine runs on a worker thread, checked between its steps
        "gltf.export",  # T-228: the scene is built and written on a worker thread, under the job token
        "review.export_bcf",  # T-229 B: the archive is built and written on a worker thread, under the token
        "checks.export_report",  # T-293: the check report is built and written on a worker thread
        "design.export_setting_out",  # T-309: the table is computed and written on a worker thread
        "report.export",  # T-213: the report is built and written on a worker thread, under the token
        "import.ifc_alignments",  # T-223 B: the file is read on a worker thread, under the request's token
        "render.offline",  # T-236 A: Blender runs as a child process; a cancel kills its process tree
        "render.encode",  # T-236 A: Blender or FFmpeg runs as a child process, killed with its tree on cancel
        "export.model_dxf",  # T-283: the model is collected and written on a worker thread, under the token
        "pointcloud.tiles",  # T-314: a child process makes the display tiles a computer has not got yet
        "realitymesh.tiles",  # T-319: the same for a photogrammetric mesh
        "drawing.export",  # T-220: the sheets are composed and written on a worker thread, under the token
        "reference.check",  # T-312: linked files are looked at, read and packed on a worker thread
        "reference.reload",
        "project.pack",
    }
    assert set(JOB_METHODS) == expected
    specs = {spec.name: spec for spec in METHODS}
    for name in expected:
        assert {ErrorCode.CANCELLED, ErrorCode.DEADLINE} <= set(specs[name].errors)
    assert not specs["job.cancel"].mutates


# --- acceptance 7: a cancel reaches the child, within 1 s ---------------------------------------------------


async def test_job_cancel_ends_an_import_parsing_in_a_child_within_1_s_and_leaves_no_child(
    server_url, parse_in_a_sleeping_child, tmp_path
):
    houses = _three_houses(tmp_path, "houses.geojson", (8.0, 9.0, 10.0))
    async with connect(server_url) as ws:
        await _ok(ws, "hello", "session.hello", HELLO)
        await _ok(ws, "new", "project.new", {"crs": "EPSG:5514"})
        await _send(ws, "run", "import.run", _houses_body(houses, job_id="job-1"))
        pid = await _child_pid(parse_in_a_sleeping_child)
        assert pid_alive(pid)
        start = time.perf_counter()
        await _send(ws, "cancel", "job.cancel", {"job_id": "job-1"})
        cancel = await _reply(ws, "cancel")
        run = await _reply(ws, "run")
        replied_s = time.perf_counter() - start
        gone_s = await _gone_within(pid, CANCEL_WITHIN_S)
    assert cancel.type == "res" and cancel.result == {"cancelled": True}
    assert (run.type, run.error.code) == ("err", ErrorCode.CANCELLED)
    assert run.error.message == "'import.run' was cancelled"
    assert (run.error.key, run.error.args) == (app_module.CANCELLED_KEY, {"method": "import.run"})
    assert replied_s < CANCEL_WITHIN_S
    assert replied_s + gone_s < CANCEL_WITHIN_S + 0.1
    assert _job_children() == []
    print(f"\ncancel latency: reply {replied_s * 1000:.0f} ms, child gone {gone_s * 1000:.0f} ms later")


async def test_closing_the_connection_ends_its_import_parsing_in_a_child_within_1_s(
    server_url, parse_in_a_sleeping_child, tmp_path
):
    houses = _three_houses(tmp_path, "houses.geojson", (8.0, 9.0, 10.0))
    async with connect(server_url) as ws:
        await _ok(ws, "hello", "session.hello", HELLO)
        await _ok(ws, "new", "project.new", {"crs": "EPSG:5514"})
        await _send(ws, "run", "import.run", _houses_body(houses, job_id="job-1"))
        pid = await _child_pid(parse_in_a_sleeping_child)
        start = time.perf_counter()
    gone_s = await _gone_within(pid, CANCEL_WITHIN_S)
    print(f"\nclose latency: child gone {(time.perf_counter() - start) * 1000:.0f} ms after the close")
    assert gone_s < CANCEL_WITHIN_S
    async with asyncio.timeout(5):
        while _job_children():
            await asyncio.sleep(0.01)  # the worker thread joins the child it terminated


async def test_a_request_without_a_job_id_is_still_cancelled_by_its_connection_closing(
    server_url, parse_in_a_sleeping_child, tmp_path
):
    houses = _three_houses(tmp_path, "houses.geojson", (8.0, 9.0, 10.0))
    async with connect(server_url) as ws:
        await _ok(ws, "hello", "session.hello", HELLO)
        await _ok(ws, "new", "project.new", {"crs": "EPSG:5514"})
        await _send(ws, "run", "import.run", _houses_body(houses))
        pid = await _child_pid(parse_in_a_sleeping_child)
    assert await _gone_within(pid, CANCEL_WITHIN_S) < CANCEL_WITHIN_S
    async with asyncio.timeout(5):
        while _job_children():
            await asyncio.sleep(0.01)


async def test_job_cancel_ends_a_dxf_import_while_it_walks_the_drawing_within_1_s_and_records_nothing(
    server_url, monkeypatch, tmp_path
):
    """T-183 under T-163 Part B: the DXF reader's token is a child of the import job's, so a `job.cancel` sent
    while the reader walks the drawing ends the import with `E_CANCELLED` within the budget, and the project,
    its sources and its history are those of before. The walk waits for the cancel before it starts, so the
    cancel always lands mid-parse."""
    path = tmp_path / "many.dxf"
    _write_lines(path, DXF_CANCEL_LINES)
    walking = threading.Event()
    original = dxf_module.Walker.run

    def run_after_the_cancel(self, scale):
        walking.set()
        self.token.wait(10.0)
        original(self, scale)

    monkeypatch.setattr(dxf_module.Walker, "run", run_after_the_cancel)
    settings = {"horizontal_crs": "EPSG:32633"}
    body = {"settings": settings, "kind": "basemap", "path": str(path), "job_id": "dxf"}
    async with connect(server_url) as ws:
        await _ok(ws, "hello", "session.hello", HELLO)
        await _ok(ws, "new", "project.new", {"crs": "EPSG:32633"})
        before = [await _ok(ws, f"b-{m}", m) for m in ("project.get", "source.list", "history.list")]
        await _send(ws, "run", "import.run", body)
        async with asyncio.timeout(60):
            while not walking.is_set():
                await asyncio.sleep(0.01)
        start = time.perf_counter()
        await _send(ws, "cancel", "job.cancel", {"job_id": "dxf"})
        cancel = await _reply(ws, "cancel")
        run = await _reply(ws, "run")
        replied_s = time.perf_counter() - start
        after = [await _ok(ws, f"a-{m}", m) for m in ("project.get", "source.list", "history.list")]
    assert cancel.type == "res" and cancel.result == {"cancelled": True}
    assert (run.type, run.error.code) == ("err", ErrorCode.CANCELLED)
    assert replied_s < CANCEL_WITHIN_S, f"the DXF import answered {replied_s:.2f} s after the cancel"
    assert after == before
    assert before[1]["sources"] == []
    print(f"\nDXF cancel latency: reply {replied_s * 1000:.0f} ms")


async def test_a_job_is_cancelled_while_it_waits_for_its_turn(
    server_url, parse_in_a_sleeping_child, tmp_path
):
    """A write waits behind the write before it; a cancel sent meanwhile ends it before it starts."""
    houses = _three_houses(tmp_path, "houses.geojson", (8.0, 9.0, 10.0))
    async with connect(server_url) as ws:
        await _ok(ws, "hello", "session.hello", HELLO)
        await _ok(ws, "new", "project.new", {"crs": "EPSG:5514"})
        await _send(ws, "first", "import.run", _houses_body(houses, job_id="first"))
        pid = await _child_pid(parse_in_a_sleeping_child)
        await _send(ws, "second", "import.landxml", {"path": str(KRALUPY_XML), "job_id": "second"})
        await _send(ws, "cancel-2", "job.cancel", {"job_id": "second"})
        assert (await _reply(ws, "cancel-2")).result == {"cancelled": True}
        await _send(ws, "cancel-1", "job.cancel", {"job_id": "first"})
        assert (await _reply(ws, "cancel-1")).result == {"cancelled": True}
        first, second = await _reply(ws, "first"), await _reply(ws, "second")
        assert (first.error.code, second.error.code) == (ErrorCode.CANCELLED, ErrorCode.CANCELLED)
        listed = await _ok(ws, "get", "project.get")
    assert listed["alignments"] == []
    assert await _gone_within(pid, CANCEL_WITHIN_S) < CANCEL_WITHIN_S


async def test_job_cancel_names_only_a_job_of_its_own_connection(server_url):
    async with connect(server_url) as ws:
        await _ok(ws, "hello", "session.hello", HELLO)
        assert await _ok(ws, "c", "job.cancel", {"job_id": "never-ran"}) == {"cancelled": False}
        await _send(ws, "bad", "job.cancel", {"job_id": "has space"})
        assert (await _reply(ws, "bad")).error.code == ErrorCode.BAD_PARAMS


def test_the_registry_cancels_a_job_only_for_its_owner_and_frees_its_id_when_it_ends():
    registry = JobRegistry()
    mine, theirs = object(), object()
    job = Job(job_id="a", owner=mine, method="import.run", token=CancelToken())
    assert registry.open(job)
    assert not registry.open(Job(job_id="a", owner=mine, method="import.run", token=CancelToken()))
    assert registry.open(Job(job_id="a", owner=theirs, method="import.run", token=CancelToken()))
    assert not registry.cancel(theirs, "b")
    assert registry.cancel(mine, "a") and job.token.cancelled
    registry.close(job)
    assert registry.open(Job(job_id="a", owner=mine, method="import.run", token=CancelToken()))
    assert registry.cancel_owner(theirs) == 1
    assert registry.cancel_all() == 2


# --- the reply ----------------------------------------------------------------------------------------------


async def test_a_jobs_reply_carries_the_revision_it_started_from_and_its_job_id_is_not_journalled():
    wire = Wire()
    await wire.ok("project.new", {"crs": "EPSG:5514"})
    await wire.ok("import.landxml", {"path": str(KRALUPY_XML)})
    started = wire.session.project.revision
    assert started > 0
    imported = await wire.ok("import.landxml", {"path": str(KRALUPY_XML), "job_id": "j-1"})
    assert imported["started_revision"] == started
    assert wire.session.project.revision > started
    conn = sqlite3.connect(wire.session.project.working.path)
    try:
        journal = [params for (params,) in conn.execute("SELECT params FROM history")]
    finally:
        conn.close()
    assert len(journal) == 2
    assert all("job_id" not in params and "j-1" not in params for params in journal)


async def test_a_malformed_job_id_is_refused_before_the_request_runs():
    wire = Wire()
    await wire.ok("project.new", {"crs": "EPSG:5514"})
    message = await wire.refused("import.landxml", {"path": str(KRALUPY_XML), "job_id": "x" * 65})
    assert message.startswith("job_id:")
    assert (await wire.ok("project.get"))["alignments"] == []


async def test_a_parse_past_its_deadline_fails_the_job_with_e_deadline_and_the_sentence(monkeypatch):
    wire = Wire()
    await wire.ok("project.new", {"crs": "EPSG:5514"})
    monkeypatch.setattr(jobs, "PARSE_DEADLINE_S", -1.0)
    reply, _blobs, _events = await wire.call("import.landxml", {"path": str(KRALUPY_XML), "job_id": "late"})
    assert (reply.type, reply.error.code) == ("err", ErrorCode.DEADLINE)
    assert reply.error.message == f"'{KRALUPY_XML.name}' took longer than -1 s to read"
    assert (reply.error.key, reply.error.args) == (app_module.DEADLINE_KEY, {"method": "import.landxml"})


# --- B2: a cancelled import records nothing -----------------------------------------------------------------


def _cancel_current_job() -> None:
    job = session_module.current_job()
    assert job is not None
    job.token.cancel()


def _history(wire: Wire) -> list[tuple[str, str]]:
    conn = sqlite3.connect(wire.session.project.working.path)
    try:
        return list(conn.execute("SELECT command, label FROM history ORDER BY seq"))
    finally:
        conn.close()


def _rows(wire: Wire) -> dict[str, list]:
    conn = sqlite3.connect(wire.session.project.working.path)
    try:
        tables = [name for (name,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
        return {
            table: sorted(conn.execute(f"SELECT * FROM {table}").fetchall(), key=repr) for table in tables
        }
    finally:
        conn.close()


async def _memory(wire: Wire) -> dict[str, Any]:
    info = await wire.ok("project.get")
    listed = await wire.ok("source.list")
    return {"project": info, "sources": listed["sources"]}


def _store_files(wire: Wire) -> list[str]:
    store = wire.session.project.store
    if store is None or not store.files.is_dir():
        return []
    return sorted(
        path.relative_to(store.files).as_posix() for path in store.files.rglob("*") if path.is_file()
    )


async def test_an_import_run_cancelled_after_its_read_records_nothing_and_changes_nothing(
    monkeypatch, tmp_path
):
    wire = Wire()
    await wire.ok("project.new", {"crs": "EPSG:5514"})
    await wire.ok("import.landxml", {"path": str(KRALUPY_XML)})
    houses = _three_houses(tmp_path, "houses.geojson", (8.0, 9.0, 10.0))
    await wire.ok("import.run", _houses_body(houses))
    history, rows, memory, files = _history(wire), _rows(wire), await _memory(wire), _store_files(wire)
    original = handlers._run_import_with_coverage

    def read_then_cancelled(*args, **kwargs):
        outcome = original(*args, **kwargs)  # the file is read and copied into the store
        _cancel_current_job()
        return outcome

    monkeypatch.setattr(handlers, "_run_import_with_coverage", read_then_cancelled)
    other = _three_houses(tmp_path, "other.geojson", (11.0, 12.0, 13.0))
    reply, _blobs, _events = await wire.call("import.run", _houses_body(other, job_id="run"))
    assert (reply.type, reply.error.code) == ("err", ErrorCode.CANCELLED)
    assert _history(wire) == history
    assert _rows(wire) == rows
    assert await _memory(wire) == memory
    assert _store_files(wire) == files


async def test_an_import_coypu_cancelled_between_its_parts_records_nothing_and_changes_nothing(monkeypatch):
    """The alignments part has joined the group when the cancel is seen: the group puts memory back from the
    working copy and records no entry."""
    wire = Wire()
    await wire.ok("project.new", {"crs": "EPSG:5514"})
    history, rows, memory = _history(wire), _rows(wire), await _memory(wire)
    original = handlers._import_alignments
    parts: list[int] = []

    def first_part_then_cancelled(*args, **kwargs):
        result = original(*args, **kwargs)
        parts.append(len(result[1]))
        _cancel_current_job()
        return result

    monkeypatch.setattr(handlers, "_import_alignments", first_part_then_cancelled)
    reply, _blobs, _events = await wire.call("import.coypu", {"path": str(KRALUPY_COYPU), "job_id": "coypu"})
    assert parts and parts[0] > 0  # the first part ran and changed memory before the cancel
    assert (reply.type, reply.error.code) == ("err", ErrorCode.CANCELLED)
    assert _history(wire) == history == []
    assert _rows(wire) == rows
    assert await _memory(wire) == memory
    assert not await wire.dirty()


# --- the open -----------------------------------------------------------------------------------------------


async def _saved_project_with_a_source(tmp_path: Path) -> Path:
    wire = Wire()
    await wire.ok("project.new", {"crs": "EPSG:5514"})
    await wire.ok("import.landxml", {"path": str(KRALUPY_XML)})
    await wire.ok("import.run", _houses_body(_three_houses(tmp_path, "houses.geojson", (8.0, 9.0, 10.0))))
    target = tmp_path / "saved.coypub"
    await wire.ok("project.save", {"path": str(target)})
    await wire.ok("project.new", {"crs": "EPSG:5514"})  # releases the saved file's lock
    return target


def _stores(parent: Path) -> set[str]:
    """The working stores in `parent`; a discarded store's trash folder is deleted in the background."""
    return {path.name for path in parent.iterdir() if not path.name.startswith(".")}


def _cancel_on_the_first_source(monkeypatch) -> list[str]:
    original = handlers._reopen_source
    seen: list[str] = []

    def cancelled_mid_source(stored, *args, **kwargs):
        seen.append(stored.dataset.id)
        _cancel_current_job()
        return original(stored, *args, **kwargs)

    monkeypatch.setattr(handlers, "_reopen_source", cancelled_mid_source)
    return seen


async def test_an_open_cancelled_mid_source_leaves_the_previous_project_open(monkeypatch, tmp_path):
    saved = await _saved_project_with_a_source(tmp_path)
    wire = Wire()
    await wire.ok("project.new", {"crs": "EPSG:5514"})
    await wire.ok("import.landxml", {"path": str(KRALUPY_XML)})
    previous = wire.session.project
    before = await wire.ok("project.get")
    stores = _stores(previous.store.root.parent) if previous.store is not None else None
    seen = _cancel_on_the_first_source(monkeypatch)
    reply, _blobs, _events = await wire.call("project.open", {"path": str(saved), "job_id": "open"})
    assert seen  # the open was inside its first source when the cancel came
    assert (reply.type, reply.error.code) == ("err", ErrorCode.CANCELLED)
    assert wire.session.project is previous
    assert await wire.ok("project.get") == before
    if stores is not None:
        assert _stores(previous.store.root.parent) == stores  # the open's own store is gone
    monkeypatch.undo()
    reopened = await wire.ok("project.open", {"path": str(saved)})  # the cancelled open kept no lock
    assert not reopened["read_only"]


async def test_an_open_cancelled_mid_source_leaves_no_project_when_there_was_none(monkeypatch, tmp_path):
    saved = await _saved_project_with_a_source(tmp_path)
    wire = Wire()
    _cancel_on_the_first_source(monkeypatch)
    reply, _blobs, _events = await wire.call("project.open", {"path": str(saved), "job_id": "open"})
    assert (reply.type, reply.error.code) == ("err", ErrorCode.CANCELLED)
    assert wire.session.project is None


async def test_a_source_that_misses_its_deadline_opens_unavailable_and_the_project_still_opens(
    monkeypatch, tmp_path
):
    """The re-read of the source runs past its parse deadline. The source opens unavailable, with its reason,
    and the open, a job, succeeds. The source would open from its stored products and parse nothing (T-181),
    so its products are refused here and the open reads it again."""
    saved = await _saved_project_with_a_source(tmp_path)
    wire = Wire()
    monkeypatch.setattr(handlers, "stored_payloads", lambda *args, **kwargs: (None, None))
    monkeypatch.setattr(jobs, "PARSE_DEADLINE_S", -1.0)
    opened = await wire.ok("project.open", {"path": str(saved), "job_id": "open"})
    assert opened["started_revision"] == 0
    (source,) = (await wire.ok("source.list"))["sources"]
    assert not source["available"]
    assert "took longer than -1 s" in source["unavailable_reason"]
    assert len(opened["alignments"]) == 1


async def _saved_project_with_two_sources(tmp_path: Path) -> Path:
    wire = Wire()
    await wire.ok("project.new", {"crs": "EPSG:5514"})
    await wire.ok("import.run", _houses_body(_three_houses(tmp_path, "houses.geojson", (8.0, 9.0, 10.0))))
    await wire.ok("import.run", _houses_body(_three_houses(tmp_path, "other.geojson", (11.0, 12.0, 13.0))))
    target = tmp_path / "two.coypub"
    await wire.ok("project.save", {"path": str(target)})
    await wire.ok("project.new", {"crs": "EPSG:5514"})  # releases the saved file's lock
    return target


async def test_an_open_from_products_cancelled_between_two_sources_leaves_the_previous_project_open(
    monkeypatch, tmp_path
):
    """Both sources open from their stored products (T-181): nothing is parsed. The cancel comes between the
    first source and the second, and the job's token, which the open hands each source, stops the open before
    the second source decodes a product."""
    saved = await _saved_project_with_two_sources(tmp_path)
    wire = Wire()
    await wire.ok("project.new", {"crs": "EPSG:5514"})
    await wire.ok("import.landxml", {"path": str(KRALUPY_XML)})
    previous = wire.session.project
    before = await wire.ok("project.get")
    parses: list[str] = []
    for name in ("run_import", "run_snapshot_import"):
        real = getattr(handlers, name)

        def counting(*args, _real=real, _name=name, **kwargs):
            parses.append(_name)
            return _real(*args, **kwargs)

        monkeypatch.setattr(handlers, name, counting)
    decoded: list[str] = []
    real_decode = pc.decode_product
    monkeypatch.setattr(pc, "decode_product", lambda *args: decoded.append("product") or real_decode(*args))
    at_cancel: list[int] = []
    real_report = handlers.report_progress

    def cancelled_after_the_first_source(phase: str, done: int, total: int | None = None) -> None:
        real_report(phase, done, total)
        if phase == "sources" and done == 1:
            at_cancel.append(len(decoded))
            _cancel_current_job()

    monkeypatch.setattr(handlers, "report_progress", cancelled_after_the_first_source)
    reply, _blobs, _events = await wire.call("project.open", {"path": str(saved), "job_id": "open"})
    assert (reply.type, reply.error.code) == ("err", ErrorCode.CANCELLED)
    assert parses == [], "the first source opened from its products"
    assert at_cancel and at_cancel[0] > 0, "the first source decoded its products before the cancel"
    assert len(decoded) == at_cancel[0], "the second source decoded nothing after the cancel"
    assert wire.session.project is previous
    assert await wire.ok("project.get") == before


async def test_the_open_reports_its_progress_source_by_source(server_url, tmp_path):
    saved = await _saved_project_with_a_source(tmp_path)
    async with connect(server_url) as ws:
        await _ok(ws, "hello", "session.hello", HELLO)
        await _send(ws, "open", "project.open", {"path": str(saved), "job_id": "open-1"})
        progress: list[dict[str, Any]] = []
        async with asyncio.timeout(30):
            while True:
                envelope, _tail = decode_frame(await ws.recv_unfiltered())
                if envelope.type == "evt" and envelope.method == "job.progress":
                    progress.append(envelope.result)
                elif envelope.id == "open":
                    assert envelope.type == "res", envelope.error
                    break
    assert progress, "the open sent no progress"
    assert {event["job_id"] for event in progress} == {"open-1"}
    assert progress[0]["phase"] == "reading"


# --- progress: at most 10 a second --------------------------------------------------------------------------


def test_a_job_sends_at_most_one_progress_per_interval():
    now = [0.0]
    sent: list[tuple[str, int, int | None]] = []
    job = Job(
        job_id="p",
        owner=object(),
        method="import.run",
        token=CancelToken(),
        notify=lambda phase, done, total: sent.append((phase, done, total)),
        clock=lambda: now[0],
    )
    results = []
    for step, at in enumerate((0.0, 0.05, 0.099, 0.1, 0.15, 0.2, 0.35)):
        now[0] = at
        results.append(job.report("reading", step, 7))
    assert results == [True, False, False, True, False, True, True]
    assert [done for _phase, done, _total in sent] == [0, 3, 5, 6]
    assert PROGRESS_INTERVAL_S == pytest.approx(0.1)


async def test_a_flood_of_progress_reaches_the_client_at_most_10_times_a_second(server_url, monkeypatch):
    original = handlers._import_alignments
    window: list[float] = []

    def flooding(*args, **kwargs):
        start = time.monotonic()
        count = 0
        while time.monotonic() - start < 0.5:
            session_module.report_progress("storing", count)
            count += 1
        window.append(time.monotonic() - start)
        return original(*args, **kwargs)

    monkeypatch.setattr(handlers, "_import_alignments", flooding)
    async with connect(server_url) as ws:
        await _ok(ws, "hello", "session.hello", HELLO)
        await _ok(ws, "new", "project.new", {"crs": "EPSG:5514"})
        await _send(ws, "x", "import.landxml", {"path": str(KRALUPY_XML), "job_id": "flood"})
        progress = 0
        async with asyncio.timeout(30):
            while True:
                envelope, _tail = decode_frame(await ws.recv_unfiltered())
                if envelope.type == "evt" and envelope.method == "job.progress":
                    progress += 1
                elif envelope.id == "x":
                    assert envelope.type == "res", envelope.error
                    break
    assert 2 <= progress <= 10 * window[0] + 2  # the reading report, then one per 0.1 s of the flood


# --- the provider fetch -------------------------------------------------------------------------------------


def test_a_fetch_waiting_under_a_job_is_cancelled_with_the_job_within_0_1_s():
    token = CancelToken(label="import.run")
    outcome: list[BaseException] = []

    def waiting() -> None:
        with jobs.job_scope(token):
            try:
                fetch.pause(60.0)  # a Retry-After the fetch waits out, given no token of its own
            except Cancelled as exc:
                outcome.append(exc)

    thread = threading.Thread(target=waiting)
    thread.start()
    time.sleep(0.05)
    start = time.perf_counter()
    token.cancel()
    thread.join(5)
    assert not thread.is_alive()
    assert time.perf_counter() - start < 0.1
    assert len(outcome) == 1


async def test_a_worker_thread_of_a_job_runs_under_the_jobs_token():
    token = CancelToken(label="import.run")
    with jobs.job_scope(token):
        seen = await asyncio.to_thread(jobs.current_token)
        made = await asyncio.to_thread(fetch.fetch_token)
        parse = await asyncio.to_thread(jobs.default_token, "a.geojson")
    assert seen is token and made is token
    token.cancel()
    assert parse.cancelled  # a parse's token is a child of the job's
    assert jobs.current_token() is None
