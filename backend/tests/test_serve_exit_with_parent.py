"""T-146: `serve --exit-with-parent <pid>` stops the backend once its parent is gone.

The parent is a throwaway process that starts a backend with the flag and reports both pids. The test kills
the parent hard. Discovery records live in a temporary runtime directory.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Iterator

import pytest

from coypu_cli.__main__ import _pid_argument, build_parser
from coypu_protocol import discovery
from coypu_server import watchdog
from coypu_server.watchdog import posix_parent_gone, watch_parent, windows_parent_gone

ON_WINDOWS = sys.platform == "win32"

PARENT_PROGRAM = """
import json, os, subprocess, sys, time
child = subprocess.Popen(
    [sys.executable, "-m", "coypu_cli", "serve", "--port", "0", "--exit-with-parent", str(os.getpid())],
    stdin=subprocess.DEVNULL,
    stdout=subprocess.PIPE,
    text=True,
)
startup = json.loads(child.stdout.readline())
print(json.dumps({"parent": os.getpid(), "backend": startup["pid"]}), flush=True)
time.sleep(600)
"""


@pytest.fixture
def runtime_root(tmp_path, monkeypatch) -> Iterator[object]:
    monkeypatch.delenv("COYPU_BUILDER_HOME", raising=False)
    for name in ("LOCALAPPDATA", "XDG_RUNTIME_DIR", "HOME", "USERPROFILE"):
        monkeypatch.setenv(name, str(tmp_path))
    yield tmp_path


def _kill_hard(pid: int) -> None:
    if ON_WINDOWS:
        subprocess.run(["taskkill", "/F", "/PID", str(pid)], capture_output=True, check=False)
    else:
        os.kill(pid, signal.SIGKILL)


def _wait_gone(pid: int, seconds: float) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if not discovery.pid_alive(pid):
            return True
        time.sleep(0.1)
    return not discovery.pid_alive(pid)


def _dead_pid() -> int:
    proc = subprocess.Popen([sys.executable, "-c", "pass"])
    proc.wait()
    return proc.pid


def test_the_backend_stops_and_removes_its_record_when_its_parent_is_killed_hard(runtime_root):
    parent = subprocess.Popen(
        [sys.executable, "-c", PARENT_PROGRAM],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    backend: int | None = None
    guard = threading.Timer(90, parent.kill)
    guard.start()
    try:
        started = json.loads(parent.stdout.readline())
        guard.cancel()
        backend = started["backend"]
        record = discovery.runtime_dir() / f"backend-{backend}.json"
        assert record.exists()
        assert discovery.pid_alive(backend)

        _kill_hard(started["parent"])
        # Reap the parent first: on POSIX an unreaped zombie still answers `kill(pid, 0)`.
        parent.wait(timeout=10)
        assert _wait_gone(backend, 5.0), "the backend outlived its killed parent by more than 5 s"
        assert not record.exists()
    finally:
        guard.cancel()
        parent.kill()
        parent.wait(timeout=30)
        if backend is not None and discovery.pid_alive(backend):
            _kill_hard(backend)


def test_watch_parent_calls_back_once_the_pid_is_gone():
    calls: list[int] = []

    async def run() -> None:
        await asyncio.wait_for(watch_parent(_dead_pid(), lambda: calls.append(1), interval_s=0.01), 5)

    asyncio.run(run())
    assert calls == [1]


def test_watch_parent_waits_while_the_parent_lives():
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    calls: list[int] = []

    async def run() -> None:
        # The test is not the child's parent, so the re-parenting check is off: only liveness counts here.
        await asyncio.wait_for(
            watch_parent(child.pid, lambda: calls.append(1), interval_s=0.05, direct_child=False), 1.0
        )

    try:
        with pytest.raises(TimeoutError):
            asyncio.run(run())
        assert calls == []
    finally:
        child.kill()
        child.wait(timeout=30)


def test_the_flag_takes_a_positive_process_id_only():
    assert _pid_argument("4242") == 4242
    for bad in ("0", "-3", "abc"):
        with pytest.raises(argparse.ArgumentTypeError):
            _pid_argument(bad)
    with pytest.raises(SystemExit):
        build_parser().parse_args(["serve", "--exit-with-parent", "0"])
    assert build_parser().parse_args(["serve", "--exit-with-parent", "77"]).exit_with_parent == 77


# --- the decision of the watchdog, with injected values (T-146 fix round, decision 1) ----------------


def test_a_posix_parent_is_gone_when_dead_or_when_the_backend_was_re_parented():
    assert posix_parent_gone(41, direct_child=True, alive=False, ppid_now=41) is True
    # A zombie parent still passes `kill(pid, 0)`; the re-parenting is what shows that it has gone.
    assert posix_parent_gone(41, direct_child=True, alive=True, ppid_now=1) is True
    assert posix_parent_gone(41, direct_child=True, alive=True, ppid_now=41) is False


def test_a_watcher_that_is_not_the_direct_child_checks_liveness_only():
    assert posix_parent_gone(41, direct_child=False, alive=True, ppid_now=1) is False
    assert posix_parent_gone(41, direct_child=False, alive=False, ppid_now=1) is True


def test_a_windows_parent_handle_decides_even_when_its_pid_was_reused():
    # A held handle names the exited process object, so a live process that reuses the pid cannot keep the
    # backend alive. Only a handle that is not yet signalled means the parent still runs.
    assert windows_parent_gone(has_handle=True, signalled=True, alive=True) is True
    assert windows_parent_gone(has_handle=True, signalled=False, alive=True) is False


def test_without_a_handle_the_pid_decides_on_windows():
    assert windows_parent_gone(has_handle=False, signalled=False, alive=True) is False
    assert windows_parent_gone(has_handle=False, signalled=False, alive=False) is True


async def test_a_failing_watchdog_stops_the_backend_once_and_logs_the_type_only(monkeypatch, caplog):
    def broken(*_args, **_kwargs):
        raise RuntimeError("the parent cannot be watched")

    monkeypatch.setattr(watchdog, "_open_watch", broken)
    calls: list[int] = []
    with caplog.at_level("WARNING", logger="coypu_builder.watchdog"):
        await asyncio.wait_for(watch_parent(os.getpid(), lambda: calls.append(1), interval_s=0.01), 5)
    assert calls == [1]
    assert "RuntimeError" in caplog.text
    assert "cannot be watched" not in caplog.text
