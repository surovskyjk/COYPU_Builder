"""T-158: the shutdown deadline, the bounded executor wait, the clean stop and the SIGUSR1 stack dump.

The deadline ends the process with `os._exit`, so its end-to-end behaviour is tested in real backend
processes (`backend_process`). Its unit tests inject the exit function and a short span.
"""

from __future__ import annotations

import json
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
from websockets.sync.client import connect as sync_connect

from backend_process import (
    DEADLINE_EXIT_CODE,
    ON_WINDOWS,
    close_backend,
    finish_backend,
    read_stderr,
    redact,
    spawn_backend,
    stop_cleanly,
)
from coypu_cli import __main__ as main_module
from coypu_cli.__main__ import EXECUTOR_WAIT_S, SHUTDOWN_DEADLINE_S, ShutdownDeadline
from coypu_protocol import PROTOCOL_VERSION, discovery
from coypu_protocol.codec import decode_frame, encode_frame
from coypu_protocol.discovery import DiscoveryRecord
from coypu_protocol.messages import Envelope

TOKEN = "t" * 43  # a throwaway value; the backend under test generates its own token
HEADER = "shutdown took longer than 15 s; thread stacks follow"
DEADLINE_MARGIN_S = 10.0  # the test's allowance beyond the deadline for the child's exit


@pytest.fixture
def runtime_root(tmp_path, monkeypatch) -> Iterator[Path]:
    monkeypatch.delenv("COYPU_BUILDER_HOME", raising=False)
    for name in ("LOCALAPPDATA", "XDG_RUNTIME_DIR", "HOME", "USERPROFILE"):
        monkeypatch.setenv(name, str(tmp_path))
    yield tmp_path


def _record(pid: int) -> DiscoveryRecord:
    return DiscoveryRecord(
        port=4242,
        pid=pid,
        protocol=str(PROTOCOL_VERSION),
        backend_version="0",
        token=TOKEN,
        started_at="2026-12-03T10:00:00+00:00",
    )


# --- the constants the acceptance criteria name -----------------------------------------------------------


def test_the_deadline_is_fifteen_seconds_and_the_executor_wait_sits_inside_it():
    assert SHUTDOWN_DEADLINE_S == 15.0
    assert DEADLINE_EXIT_CODE == 3
    assert 0 < EXECUTOR_WAIT_S < SHUTDOWN_DEADLINE_S


# --- the deadline in-process, with its exit injected -----------------------------------------------------


def test_expiry_writes_the_header_the_stacks_and_removes_the_record_then_exits_three(runtime_root, capfd):
    pid = 987654
    discovery.write_record(_record(pid))
    exited = threading.Event()
    codes: list[int] = []

    def fake_exit(code: int) -> None:
        codes.append(code)
        exited.set()

    deadline = ShutdownDeadline(pid, seconds=0.05, exit_fn=fake_exit)
    deadline.arm()
    assert exited.wait(10)
    assert codes == [DEADLINE_EXIT_CODE]
    err = capfd.readouterr().err
    assert err.count("shutdown took longer than 0.05 s; thread stacks follow") == 1
    assert "most recent call first" in err  # faulthandler's frames, every thread
    assert TOKEN not in err
    assert not (discovery.runtime_dir() / f"backend-{pid}.json").exists()


def test_a_cancelled_deadline_never_exits(runtime_root, capfd):
    codes: list[int] = []
    deadline = ShutdownDeadline(1, seconds=0.05, exit_fn=codes.append)
    deadline.arm()
    deadline.cancel()
    time.sleep(0.3)
    assert codes == []
    assert HEADER not in capfd.readouterr().err


class _ThreadingRecorder:
    """Stands in for the `threading` name in `coypu_cli.__main__`: each Timer it makes is recorded,
    and every other name is the real module's."""

    def __init__(self) -> None:
        self.timers: list[threading.Timer] = []

    def Timer(self, interval: float, function) -> threading.Timer:
        timer = threading.Timer(interval, function)
        self.timers.append(timer)
        return timer

    def __getattr__(self, name: str):
        return getattr(threading, name)


def test_arming_twice_starts_one_timer(runtime_root, monkeypatch):
    recorder = _ThreadingRecorder()
    monkeypatch.setattr(main_module, "threading", recorder)
    exited = threading.Event()
    codes: list[int] = []

    def fake_exit(code: int) -> None:
        codes.append(code)
        exited.set()

    deadline = ShutdownDeadline(1, seconds=0.05, exit_fn=fake_exit)
    deadline.arm()
    deadline.arm()
    assert len(recorder.timers) == 1, "a second arm must not start a second timer"
    assert exited.wait(10), "the one timer must fire"
    for timer in recorder.timers:
        timer.join(10)
        assert not timer.is_alive()
    assert codes == [DEADLINE_EXIT_CODE]


def test_the_timer_is_a_daemon_so_it_cannot_hold_the_process(runtime_root):
    deadline = ShutdownDeadline(1, seconds=60.0, exit_fn=lambda _code: None)
    deadline.arm()
    try:
        assert deadline._timer is not None and deadline._timer.daemon is True
    finally:
        deadline.cancel()


def test_remaining_counts_down_from_the_span_and_is_full_before_arming(runtime_root):
    deadline = ShutdownDeadline(1, seconds=5.0, exit_fn=lambda _code: None)
    assert deadline.remaining() == 5.0
    deadline.arm()
    try:
        assert 0.0 < deadline.remaining() <= 5.0
    finally:
        deadline.cancel()


# --- real backend processes ------------------------------------------------------------------------------

STUCK_JOB_PROGRAM = """
import asyncio, sys, time
from coypu_cli import __main__ as cli

def stuck_job():
    time.sleep(600)

JOBS = []

def start_stuck_job():
    JOBS.append(asyncio.get_running_loop().create_task(asyncio.to_thread(stuck_job)))

cli._load_plugins = start_stuck_job
sys.exit(cli.main(["serve", "--port", "0"]))
"""

NO_WARM_UP_PROGRAM = """
import sys
from coypu_cli import __main__ as cli
from coypu_server import warm_up

warm_up.start = lambda *_: None
sys.exit(cli.main(["serve", "--port", "0"]))
"""
# `faulthandler` reads the frames of other threads without stopping them. While the warm-up thread (T-201) runs,
# that ends the process with a segmentation fault now and then, so the signal test serves without it.

BLOCKED_LOOP_PROGRAM = """
import sys, time
import coypu_server.app as app
from coypu_cli import __main__ as cli

def blocked_shutdown():
    time.sleep(600)

app.shutdown_store_work = blocked_shutdown
sys.exit(cli.main(["serve", "--port", "0"]))
"""


def _hello(url: str, token: str) -> Envelope:
    with sync_connect(url) as ws:
        request = Envelope(
            v=PROTOCOL_VERSION,
            id="1",
            type="req",
            method="session.hello",
            params={"client": "pytest", "client_version": "0", "token": token},
        )
        ws.send(encode_frame(request))
        reply, _tail = decode_frame(ws.recv())
        return reply


def _close(proc: subprocess.Popen, guard: threading.Timer) -> None:
    guard.cancel()
    close_backend(proc)


def test_a_job_stuck_in_a_thread_ends_the_backend_with_exit_three_within_the_deadline(runtime_root):
    proc = spawn_backend(runtime_root, [sys.executable, "-c", STUCK_JOB_PROGRAM])
    guard = threading.Timer(120, proc.kill)
    guard.start()
    try:
        started = json.loads(proc.stdout.readline())
        token = started["token"]
        stop_cleanly(proc)
        begun = time.monotonic()
        with pytest.warns(UserWarning, match="shutdown deadline"):
            code = finish_backend(
                proc, timeout=SHUTDOWN_DEADLINE_S + DEADLINE_MARGIN_S, secrets=(token, TOKEN)
            )
        elapsed = time.monotonic() - begun
        stderr = read_stderr(proc)
        assert code == DEADLINE_EXIT_CODE, redact(stderr, (token, TOKEN))
        assert elapsed < SHUTDOWN_DEADLINE_S + DEADLINE_MARGIN_S
        assert stderr.count(HEADER) == 1, redact(stderr, (token, TOKEN))
        assert "stuck_job" in stderr, redact(stderr, (token, TOKEN))
        # The bounded executor wait ran before the deadline: its RuntimeWarning is on stderr.
        assert f"within {EXECUTOR_WAIT_S} seconds" in stderr, redact(stderr, (token, TOKEN))
        assert token not in stderr
        assert TOKEN not in stderr
        assert not (discovery.runtime_dir() / f"backend-{started['pid']}.json").exists()
    finally:
        _close(proc, guard)


def test_a_blocked_event_loop_still_meets_the_deadline(runtime_root):
    proc = spawn_backend(runtime_root, [sys.executable, "-c", BLOCKED_LOOP_PROGRAM])
    guard = threading.Timer(120, proc.kill)
    guard.start()
    try:
        started = json.loads(proc.stdout.readline())
        token = started["token"]
        stop_cleanly(proc)
        with pytest.warns(UserWarning, match="shutdown deadline"):
            code = finish_backend(
                proc, timeout=SHUTDOWN_DEADLINE_S + DEADLINE_MARGIN_S, secrets=(token, TOKEN)
            )
        stderr = read_stderr(proc)
        assert code == DEADLINE_EXIT_CODE, redact(stderr, (token, TOKEN))
        assert HEADER in stderr, redact(stderr, (token, TOKEN))
        assert "blocked_shutdown" in stderr, redact(stderr, (token, TOKEN))
        assert token not in stderr
    finally:
        _close(proc, guard)


def test_a_clean_stop_exits_zero_quickly_with_no_stack_dump(runtime_root):
    proc = spawn_backend(runtime_root)
    guard = threading.Timer(120, proc.kill)
    guard.start()
    try:
        started = json.loads(proc.stdout.readline())
        token = started["token"]
        stop_cleanly(proc)
        begun = time.monotonic()
        code = finish_backend(proc, timeout=SHUTDOWN_DEADLINE_S, secrets=(token, TOKEN))
        elapsed = time.monotonic() - begun
        stderr = read_stderr(proc)
        assert code == 0, redact(stderr, (token, TOKEN))
        assert elapsed < 10.0
        assert HEADER not in stderr
        assert "most recent call first" not in stderr
        assert token not in stderr
    finally:
        _close(proc, guard)


@pytest.mark.skipif(ON_WINDOWS, reason="Windows has no SIGUSR1")
def test_sigusr1_writes_every_stack_and_the_backend_keeps_serving(runtime_root):
    proc = spawn_backend(runtime_root, [sys.executable, "-c", NO_WARM_UP_PROGRAM])
    guard = threading.Timer(120, proc.kill)
    guard.start()
    try:
        started = json.loads(proc.stdout.readline())
        token = started["token"]
        url = f"ws://127.0.0.1:{started['port']}"
        assert _hello(url, token).type == "res"
        proc.send_signal(signal.SIGUSR1)
        time.sleep(1.0)
        assert proc.poll() is None, "SIGUSR1 must not stop the backend"
        reply = _hello(url, token)
        assert reply.type == "res", redact(str(reply.error), (token,))
        stop_cleanly(proc)
        code = finish_backend(proc, timeout=SHUTDOWN_DEADLINE_S, secrets=(token, TOKEN))
        stderr = read_stderr(proc)
        assert code == 0, redact(stderr, (token, TOKEN))
        assert "most recent call first" in stderr, redact(stderr, (token, TOKEN))
        assert HEADER not in stderr
        assert token not in stderr
    finally:
        _close(proc, guard)
