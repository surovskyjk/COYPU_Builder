"""T-271, acceptance criterion 1: the working copy's checkpoint runs when the session is idle, never inside a
command.

Over the socket, three scatters of trees write more than the old mark of 1000 log pages back to back: no
checkpoint runs and the database copies nothing. Once the session has been idle for `IDLE_S` a passive
checkpoint copies every page, so the database file alone holds every commit. A request that arrives while
the checkpoint runs is answered within ADR 0003's 100 ms, and only one checkpoint runs at a time. Past the
hard bound the idle checkpoint is a `RESTART`. A burst with no idle moment is checkpointed all the same.
Save and the session's end run a `TRUNCATE`, and Save leaves no log holding pages.
"""

from __future__ import annotations

import asyncio
import shutil
import sqlite3
import threading
import time
from collections.abc import AsyncIterator, Callable
from pathlib import Path

import pytest
from websockets.asyncio.client import connect

from coypu_document import working_copy
from coypu_document.working_copy import CHECKPOINT_PAGES, Checkpoint, WorkingCopy
from coypu_server import idle_checkpoint
from coypu_server.app import serve
from coypu_server.idle_checkpoint import IDLE_S
from fixtures.synthetic.project_wire import Client, _kralupy
from timing_budget import assert_within_budget, measuring

E0, N0 = -740000.0, -1040000.0
SCATTERS = 3  # each about 370 log pages: together past the old mark
REQUEST_BUDGET_MS = 100.0  # ADR 0003: a request is never kept waiting by work off the event loop
SAMPLES = 20
GUARD_S = 20.0  # a hang guard, unscaled
POLL_S = 0.02


@pytest.fixture
async def server_url() -> AsyncIterator[str]:
    srv = await serve(host="127.0.0.1", port=0, allow_no_token=True)
    try:
        yield f"ws://127.0.0.1:{srv.sockets[0].getsockname()[1]}"
    finally:
        srv.close()
        await srv.wait_closed()


class Spy:
    """The working copy the session opens, and every checkpoint run on it: its mode, the log's state before
    it, and when it started."""

    def __init__(self) -> None:
        self.working: WorkingCopy | None = None
        self.runs: list[tuple[str, working_copy.WalState, float]] = []


@pytest.fixture
def spy(monkeypatch) -> Spy:
    seen = Spy()
    opened = WorkingCopy.open
    connected = WorkingCopy.connect
    checkpoint = WorkingCopy._checkpoint

    def open_spied(self: WorkingCopy):
        seen.working = self
        return opened(self)

    def connect_spied(self: WorkingCopy):
        seen.working = self
        return connected(self)

    def checkpoint_spied(self: WorkingCopy, mode: str) -> Checkpoint:
        seen.runs.append((mode, self.wal_state(), time.monotonic()))
        return checkpoint(self, mode)

    monkeypatch.setattr(WorkingCopy, "open", open_spied)
    monkeypatch.setattr(WorkingCopy, "connect", connect_spied)
    monkeypatch.setattr(WorkingCopy, "_checkpoint", checkpoint_spied)
    return seen


async def _until(condition: Callable[[], bool], what: str) -> None:
    deadline = time.monotonic() + GUARD_S
    while not condition():
        assert time.monotonic() < deadline, f"{what} within {GUARD_S} s"
        await asyncio.sleep(POLL_S)


def _square(k: int) -> list[list[float]]:
    e = E0 + 1000.0 * k
    return [[e, N0], [e + 400.0, N0], [e + 400.0, N0 + 400.0], [e, N0 + 400.0]]


async def _project_past_the_mark(client: Client) -> float:
    """A new project and `SCATTERS` scatters sent back to back. Returns the clock time of the last reply."""
    await client.ok("hello", "session.hello", {"client": "pytest", "client_version": "0"})
    await client.ok(
        "new",
        "project.new",
        {"crs": "EPSG:5514", "base_point": {"easting": E0, "northing": N0, "height": 200.0}},
    )
    for k in range(SCATTERS):
        spec = {
            "kind": "scatter",
            "polygon": _square(k),
            "density_per_ha": 60.0,
            "min_distance_m": 2.0,
            "seed": k,
        }
        await client.ok(f"s{k}", "generator.create", {"kind": "scatter", "ref": "tree_simple", "spec": spec})
    return time.monotonic()


def _objects_in(path: Path) -> int:
    conn = sqlite3.connect(path)
    try:
        return int(conn.execute("SELECT count(*) FROM entity").fetchone()[0])
    finally:
        conn.close()


async def test_commands_past_the_old_mark_run_no_checkpoint_until_the_idle_moment_copies_them(
    server_url, spy, tmp_path
):
    async with connect(server_url, max_size=None) as ws:
        client = Client(ws)
        replied = await _project_past_the_mark(client)
        working = spy.working
        assert working is not None
        state = working.wal_state()
        assert spy.runs == []  # no checkpoint inside any command, nor between them
        assert state.frames > CHECKPOINT_PAGES and state.backfilled == 0, state
        await _until(lambda: bool(spy.runs), "the idle checkpoint")
        mode, before, started = spy.runs[0]
        assert mode == "PASSIVE" and before.pending > CHECKPOINT_PAGES, spy.runs
        assert started - replied >= 0.9 * IDLE_S  # not before the session was idle
        await _until(lambda: working.wal_state().pending == 0, "the log copied")
        alone = tmp_path / "alone.coypub"
        shutil.copyfile(working.path, alone)  # the database file without its log
        objects = _objects_in(working.path)
        assert objects > 0
        assert _objects_in(alone) == objects
        assert len(spy.runs) == 1


async def test_an_import_on_a_workers_connection_runs_no_checkpoint_when_that_closes(server_url, spy):
    """SQLite checkpoints and deletes the log when the last connection closes, whatever `wal_autocheckpoint`
    says. The session holds its own from the start, so the worker's is never the last."""
    async with connect(server_url, max_size=None) as ws:
        client = Client(ws)
        await client.new_project()
        await _kralupy(client)
        assert spy.working is not None
        state = spy.working.wal_state()
        assert spy.runs == []
        assert state.frames > 0 and state.backfilled == 0, state


async def test_a_request_during_the_idle_checkpoint_is_answered_within_its_budget(
    server_url, spy, monkeypatch
):
    started = threading.Event()
    release = threading.Event()
    calls: list[int] = []
    active = [0, 0]  # running now, most at once
    lock = threading.Lock()
    idle = WorkingCopy.idle_checkpoint

    def held(self: WorkingCopy) -> Checkpoint | None:
        """The first idle checkpoint checkpoints what the commands commit until the test releases it."""
        with lock:
            calls.append(1)
            active[0] += 1
            active[1] = max(active)
            first = len(calls) == 1
        try:
            if first:
                started.set()
                deadline = time.monotonic() + GUARD_S
                while not release.is_set() and time.monotonic() < deadline:
                    self.checkpoint("PASSIVE")
                    release.wait(0.005)
            return idle(self)
        finally:
            with lock:
                active[0] -= 1

    monkeypatch.setattr(WorkingCopy, "idle_checkpoint", held)
    async with connect(server_url, max_size=None) as ws:
        client = Client(ws)
        await _project_past_the_mark(client)
        await _until(started.is_set, "the idle checkpoint to start")
        commands_ms: list[float] = []
        pings_ms: list[float] = []
        try:
            with measuring():
                for k in range(SAMPLES):
                    t0 = time.perf_counter()
                    await client.ok(f"st{k}", "stage.create", {"name": f"Stage {k}"})
                    commands_ms.append((time.perf_counter() - t0) * 1000.0)
                    t0 = time.perf_counter()
                    await client.ok(f"p{k}", "session.ping", {"client_time_ms": 0})
                    pings_ms.append((time.perf_counter() - t0) * 1000.0)
            await asyncio.sleep(3 * IDLE_S)  # idle again while the first still runs: none more starts
            assert len(calls) == 1
        finally:
            release.set()
        await _until(lambda: len(calls) >= 2, "the checkpoint due meanwhile, after the first")
    print(f"T-271: stage.create during the idle checkpoint {sorted(commands_ms)} ms")
    print(f"T-271: session.ping during the idle checkpoint {sorted(pings_ms)} ms")
    assert active[1] == 1
    assert_within_budget(commands_ms, REQUEST_BUDGET_MS, "a command during the idle checkpoint")
    assert_within_budget(pings_ms, REQUEST_BUDGET_MS, "session.ping during the idle checkpoint")


async def test_past_the_hard_bound_the_idle_checkpoint_is_a_restart(server_url, spy, monkeypatch):
    monkeypatch.setattr(working_copy, "WAL_BOUND_PAGES", CHECKPOINT_PAGES // 2)
    async with connect(server_url, max_size=None) as ws:
        client = Client(ws)
        await _project_past_the_mark(client)
        await _until(lambda: len(spy.runs) >= 2, "the idle checkpoints")
        assert [mode for mode, _state, _at in spy.runs] == ["PASSIVE", "RESTART"]
        assert spy.runs[0][1].frames >= working_copy.WAL_BOUND_PAGES
        await client.ok("st", "stage.create", {"name": "After the restart"})
        assert spy.working is not None
        assert spy.working.wal_state().frames < 50  # the commit wrote the log from its start


async def test_a_burst_with_no_idle_moment_is_checkpointed_all_the_same(server_url, spy, monkeypatch):
    monkeypatch.setattr(idle_checkpoint, "IDLE_S", 10.0 * GUARD_S)  # never idle in this test
    monkeypatch.setattr(idle_checkpoint, "LATEST_S", 0.0)
    async with connect(server_url, max_size=None) as ws:
        client = Client(ws)
        await _project_past_the_mark(client)
        await _until(lambda: bool(spy.runs), "the burst's checkpoint")
        assert {mode for mode, _state, _at in spy.runs} == {"PASSIVE"}
        assert spy.runs[0][1].pending >= CHECKPOINT_PAGES
        working = spy.working
        assert working is not None
        await _until(lambda: working.wal_state().pending < CHECKPOINT_PAGES, "the log copied")


async def test_save_and_the_end_of_the_session_truncate_the_log(server_url, spy, tmp_path):
    async with connect(server_url, max_size=None) as ws:
        client = Client(ws)
        await _project_past_the_mark(client)
        working = spy.working
        assert working is not None
        log = working.path.with_name(f"{working.path.name}-wal")
        assert log.stat().st_size > 0
        await client.ok("save", "project.save", {"path": str(tmp_path / "saved.coypub")})
        assert "TRUNCATE" in [mode for mode, _state, _at in spy.runs]
        assert working.wal_state().frames == 0
        assert not log.exists() or log.stat().st_size == 0
        await client.ok("st", "stage.create", {"name": "After the save"})
        runs = len(spy.runs)
    await _until(lambda: len(spy.runs) > runs, "the checkpoint at the session's end")
    assert spy.runs[-1][0] == "TRUNCATE"
    assert spy.runs[-1][1].frames > 0  # the stage's commit, in the log until the end truncated it
