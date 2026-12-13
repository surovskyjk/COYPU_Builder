"""T-166 Part A review, items 1 to 3: the takeover race, the fallback that writes without a hard link, a
folder
that takes no lock file, and host and guard handling. The racing processes are real: four of them release
together onto one stale lock, round after round."""

from __future__ import annotations

import errno
import io
import json
import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from coypu_document import lock
from coypu_kernel import __version__
from test_project_lock import _readline

RACERS = 4
ROUNDS = 10

# A child that waits for each round's go file, tries the lock once, reports its state, and, when it holds
# the lock, keeps it until the round's release file appears. Every child takes part in every round.
_RACER = (
    "import sys, time\n"
    "from pathlib import Path\n"
    "from coypu_document import lock\n"
    "target, folder, rounds = Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3])\n"
    "def wait_for(name):\n"
    "    deadline = time.monotonic() + 60\n"
    "    while not (folder / name).exists():\n"
    "        if time.monotonic() > deadline:\n"
    "            raise SystemExit('timed out waiting for ' + name)\n"
    "        time.sleep(0.002)\n"
    "for k in range(rounds):\n"
    "    wait_for(f'go-{k}')\n"
    "    acquisition = lock.acquire(target)\n"
    "    state = 'editable' if acquisition.held is not None else 'read-only'\n"
    "    print(k, state, flush=True)\n"
    "    if acquisition.held is not None:\n"
    "        wait_for(f'release-{k}')\n"
    "        lock.release(acquisition.held)\n"
)


def _dead_pid() -> int:
    """The pid of a process that has exited: no process on this host has it now."""
    child = subprocess.Popen([sys.executable, "-c", "pass"])
    child.wait()
    return child.pid


def _record_bytes(pid: int, host: str) -> bytes:
    record = {
        "pid": pid,
        "host": host,
        "user": "someone",
        "time": "2026-12-01T00:00:00+00:00",
        "app_version": __version__,
    }
    return json.dumps(record).encode("ascii")


def _await_gone(path: Path, timeout: float = 60.0) -> None:
    deadline = time.monotonic() + timeout
    while path.exists() and time.monotonic() < deadline:
        time.sleep(0.01)
    assert not path.exists(), f"{path.name} was not removed in {timeout} s"


def test_four_processes_racing_for_one_stale_lock_leave_one_holder_each_round(tmp_path):
    target = tmp_path / "race.coypub"
    folder = tmp_path / "rounds"
    folder.mkdir()
    dead = _dead_pid()
    racers = [
        subprocess.Popen(
            [sys.executable, "-c", _RACER, str(target), str(folder), str(ROUNDS)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        for _ in range(RACERS)
    ]
    try:
        for k in range(ROUNDS):
            lock.lock_path(target).write_bytes(_record_bytes(dead, socket.gethostname()))  # a stale lock
            (folder / f"go-{k}").touch()
            reports = [_readline(racer.stdout).split() for racer in racers]
            assert all(int(report[0]) == k for report in reports), reports
            holders = [report for report in reports if report[1] == "editable"]
            assert len(holders) == 1, f"round {k}: {reports}"
            (folder / f"release-{k}").touch()
            _await_gone(lock.lock_path(target))
    finally:
        for racer in racers:
            racer.kill()
            racer.wait(timeout=30)
            racer.stdout.close()
            racer.stderr.close()
    assert not lock.lock_path(target).exists()


def test_without_hard_links_the_lock_is_created_exclusively_and_holds_its_record(tmp_path, monkeypatch):
    def no_hard_links(*_args, **_kwargs):
        raise OSError(errno.EPERM, "the file system has no hard links")

    monkeypatch.setattr(lock.os, "link", no_hard_links)
    target = tmp_path / "project.coypub"
    acquisition = lock.acquire(target)
    assert acquisition.held is not None
    record = json.loads(lock.lock_path(target).read_bytes())
    assert record["pid"] == os.getpid()
    lock.release(acquisition.held)
    assert not lock.lock_path(target).exists()


def test_without_hard_links_a_fresh_unreadable_lock_is_live_and_an_old_one_is_taken_over(
    tmp_path, monkeypatch
):
    def no_hard_links(*_args, **_kwargs):
        raise OSError(errno.EPERM, "the file system has no hard links")

    monkeypatch.setattr(lock.os, "link", no_hard_links)
    target = tmp_path / "project.coypub"
    lock.lock_path(target).write_bytes(b"")  # an exclusive create that has not been written yet
    fresh = lock.acquire(target)
    assert fresh.held is None and fresh.holder is None and fresh.writing is True
    old = time.time() - 10
    os.utime(lock.lock_path(target), (old, old))
    taken = lock.acquire(target)
    assert taken.held is not None and taken.took_over is True and taken.previous is None
    lock.release(taken.held)


def test_a_folder_that_takes_no_lock_file_opens_the_project_with_no_holder(tmp_path, monkeypatch):
    original = Path.write_bytes

    def refuse_staged_writes(self, data):
        if self.name.endswith(".tmp"):
            raise PermissionError(errno.EACCES, "the folder is read-only")
        return original(self, data)

    monkeypatch.setattr(Path, "write_bytes", refuse_staged_writes)
    target = tmp_path / "project.coypub"
    acquisition = lock.acquire(target)
    assert acquisition.held is None and acquisition.holder is None
    assert acquisition.unwritable is True
    assert not lock.lock_path(target).exists()


def test_hosts_are_equal_on_their_first_label_without_case(tmp_path, monkeypatch):
    monkeypatch.setattr(lock.socket, "gethostname", lambda: "host-alpha")
    dead = _dead_pid()
    target = tmp_path / "project.coypub"
    lock.lock_path(target).write_bytes(_record_bytes(dead, "Host-Alpha.example.lan"))
    taken = lock.acquire(target)  # the same host under another name: its dead process is taken over
    assert taken.held is not None and taken.took_over is True
    lock.release(taken.held)


def test_a_host_with_another_first_label_is_another_host_and_its_lock_is_live(tmp_path, monkeypatch):
    monkeypatch.setattr(lock.socket, "gethostname", lambda: "host-alpha")
    dead = _dead_pid()
    target = tmp_path / "project.coypub"
    lock.lock_path(target).write_bytes(_record_bytes(dead, "other-box.example.lan"))
    acquisition = lock.acquire(target)
    assert acquisition.held is None and acquisition.holder is not None
    assert acquisition.holder.host == "other-box.example.lan"


def test_a_guard_left_by_a_dead_process_is_removed(tmp_path):
    dead = _dead_pid()
    target = tmp_path / "project.coypub"
    guard = lock.guard_path(target)
    guard.write_bytes(_record_bytes(dead, socket.gethostname()))
    acquisition = lock.acquire(target)
    assert acquisition.held is not None
    assert not guard.exists()
    lock.release(acquisition.held)


def test_a_live_process_on_this_host_keeps_its_lock_against_a_second_acquire(tmp_path):
    target = tmp_path / "project.coypub"
    first = lock.acquire(target)
    assert first.held is not None
    second = lock.acquire(target)
    assert second.held is None and second.holder is not None
    assert second.holder.pid == os.getpid()
    lock.release(first.held)


# --- T-200 item 5: a reader of a lock or a guard never blocks its removal on Windows ------------------------


@pytest.mark.skipif(sys.platform != "win32", reason="delete sharing is a Windows matter")
def test_a_waiter_reading_the_guard_never_blocks_its_holder_from_removing_it(tmp_path, monkeypatch):
    """A process waiting for the guard reads it to see whether its holder is gone. While that read holds the
    file open, the holder releases the guard: the removal succeeds at once. Before T-200 the read opened the
    file without delete sharing, the removal failed with WinError 32 and was swallowed, and the guard stayed
    for `_GUARD_STALE_S` seconds."""
    guard = lock.guard_path(tmp_path / "project.coypub")
    mine = lock._this_holder()
    guard.write_bytes(lock._encode(mine))
    reading, removed = threading.Event(), threading.Event()
    waiter: list[threading.Thread] = []
    real_open = io.open

    def held_open(*args, **kwargs):
        stream = real_open(*args, **kwargs)
        if waiter and threading.current_thread() is waiter[0]:
            reading.set()  # the file is open in the waiter: hold it open until the holder has tried
            removed.wait(10.0)
        return stream

    monkeypatch.setattr(io, "open", held_open)
    waiter.append(threading.Thread(target=lock._clear_stale_guard, args=(guard,)))
    waiter[0].start()
    try:
        assert reading.wait(10.0)
        started = time.monotonic()
        lock._remove_own(guard, mine)
        elapsed = time.monotonic() - started
        assert not guard.exists(), "the holder's removal failed while the waiter read the guard"
        assert elapsed < lock._UNLINK_RETRY_S
    finally:
        removed.set()
        waiter[0].join(10.0)


@pytest.mark.skipif(sys.platform != "win32", reason="sharing violations are a Windows matter")
def test_a_removal_tries_again_while_another_program_holds_the_file_and_then_gives_up(tmp_path, monkeypatch):
    """Another program (an indexer, a virus scanner) may hold the file open without delete sharing: the
    removal tries again until it lets go, and raises once `_UNLINK_RETRY_S` has passed."""
    path = tmp_path / "project.coypub.lock"
    path.write_bytes(b"{}")
    stream = open(path, "rb")  # Python's open asks for no delete sharing
    timer = threading.Timer(0.2, stream.close)
    timer.start()
    try:
        lock._unlink(path)
    finally:
        timer.join()
    assert not path.exists()
    path.write_bytes(b"{}")
    monkeypatch.setattr(lock, "_UNLINK_RETRY_S", 0.1)
    with open(path, "rb"), pytest.raises(PermissionError) as raised:
        lock._unlink(path)
    assert raised.value.winerror == 32
    assert path.exists()
