"""T-166 Part A, acceptance criterion 5: one editable session and one read-only session for one file, a killed
holder's lock taken over, and E_READ_ONLY for a change in the read-only session. Holders are real processes.

On Windows a virtual environment's `python.exe` is a launcher that starts the interpreter as its child, so a
`Popen.pid` is the launcher's. The holder therefore reports its own pid, and a kill reaches that pid."""

from __future__ import annotations

import json
import os
import signal
import socket
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from pathlib import Path

from websockets.sync.client import connect as sync_connect

from backend_process import close_backend, finish_backend, spawn_backend, stop_cleanly
from coypu_document import lock
from coypu_kernel import __version__
from coypu_protocol import PROTOCOL_VERSION, discovery
from coypu_protocol.codec import decode_frame, encode_frame
from coypu_protocol.messages import Envelope
from coypu_server.handlers import _lock_warnings

# A child that takes the lock, reports its pid and whether it got the lock, and holds it until its standard
# input closes.
_HOLDER = (
    "import os, sys\n"
    "from pathlib import Path\n"
    "from coypu_document import lock\n"
    "acquisition = lock.acquire(Path(sys.argv[1]))\n"
    "state = 'editable' if acquisition.held is not None else 'read-only'\n"
    "print(state, os.getpid(), flush=True)\n"
    "sys.stdin.read()\n"
)


def _spawn_holder(target: Path) -> subprocess.Popen:
    return subprocess.Popen(
        [sys.executable, "-c", _HOLDER, str(target)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


START_TIMEOUT_S = 60  # a child that does not answer in this long fails the test; it does not hang it


def _readline(stream, timeout: float = START_TIMEOUT_S) -> str:
    """One line of `stream`, or a failure after `timeout` seconds: a child that never starts must not hang a
    test."""
    pool = ThreadPoolExecutor(max_workers=1)
    try:
        return pool.submit(stream.readline).result(timeout)
    finally:
        pool.shutdown(wait=False)


def _await_editable(proc: subprocess.Popen) -> int:
    """The holder's own pid, once it reports that it holds the lock."""
    assert proc.stdout is not None
    state, pid = _readline(proc.stdout).split()
    assert state == "editable"
    return int(pid)


def _kill_holder(proc: subprocess.Popen, pid: int) -> None:
    """Kill the holder's process `pid` and wait until it is gone, then reap the launcher."""
    os.kill(pid, signal.SIGTERM)  # on Windows this terminates the process, without its exit handlers
    proc.kill()
    proc.wait(timeout=30)
    deadline = time.monotonic() + 30
    while discovery.pid_alive(pid) and time.monotonic() < deadline:
        time.sleep(0.05)
    assert not discovery.pid_alive(pid)


def _record(target: Path) -> dict:
    return json.loads(lock.lock_path(target).read_bytes())


def _write_record(target: Path, **fields) -> None:
    record = {
        "pid": 1,
        "host": socket.gethostname(),
        "user": "someone",
        "time": "2026-12-01T00:00:00+00:00",
        "app_version": __version__,
        **fields,
    }
    lock.lock_path(target).write_bytes(json.dumps(record).encode("ascii"))


# --- the lock file ----------------------------------------------------------------------------------------


def test_the_lock_is_a_record_beside_the_file_with_its_fields(tmp_path):
    target = tmp_path / "project.coypub"
    acquisition = lock.acquire(target)
    assert acquisition.held is not None and acquisition.holder is None
    assert lock.lock_path(target) == tmp_path / "project.coypub.lock"
    record = _record(target)
    assert set(record) == {"pid", "host", "user", "time", "app_version", "started"}
    assert record["started"] == discovery.process_started(os.getpid()) != ""
    assert (record["pid"], record["host"], record["app_version"]) == (
        os.getpid(),
        socket.gethostname(),
        __version__,
    )
    lock.release(acquisition.held)
    assert not lock.lock_path(target).exists()


def test_a_process_that_got_the_holders_number_later_does_not_keep_the_lock(tmp_path):
    """After a restart the system may give the number of a killed backend to any program: its start differs. A
    record without a start, of an older version, is judged by the number alone."""
    target = tmp_path / "project.coypub"
    parent = os.getppid()
    started = discovery.process_started(parent)
    assert started
    for kept in ({"started": started}, {"started": ""}, {}, {"started": 7}):
        _write_record(target, pid=parent, **kept)
        found = lock.acquire(target)
        assert found.held is None and found.holder is not None and found.holder.pid == parent, kept
    _write_record(target, pid=parent, started=started + "1")
    taken = lock.acquire(target)
    assert taken.held is not None and taken.took_over is True
    lock.release(taken.held)


def test_the_start_of_a_process(tmp_path):
    assert discovery.process_started(os.getpid()) == discovery.process_started(os.getpid()) != ""
    assert discovery.process_started(0) == discovery.process_started(-1) == ""
    proc = _spawn_holder(tmp_path / "project.coypub")
    try:
        pid = _await_editable(proc)
        assert discovery.process_started(pid) not in ("", discovery.process_started(os.getpid()))
    finally:
        proc.communicate(timeout=30)


def test_the_same_process_cannot_take_the_lock_twice(tmp_path):
    target = tmp_path / "project.coypub"
    first = lock.acquire(target)
    second = lock.acquire(target)
    assert second.held is None
    assert second.holder is not None and second.holder.pid == os.getpid()
    lock.release(first.held)
    assert lock.acquire(target).held is not None


def test_a_live_holder_in_another_process_keeps_the_file_read_only_until_it_exits(tmp_path):
    target = tmp_path / "project.coypub"
    holder = _spawn_holder(target)
    try:
        holder_pid = _await_editable(holder)
        acquisition = lock.acquire(target)
        assert acquisition.held is None
        assert acquisition.holder is not None
        assert acquisition.holder.pid == holder_pid
        assert acquisition.holder.user and acquisition.holder.host == socket.gethostname()
        assert str(holder_pid) in acquisition.holder.describe()
    finally:
        holder.stdin.close()
        holder.wait(timeout=30)
    # the holder released its lock on its normal exit (atexit), so the next open is editable
    assert not lock.lock_path(target).exists()
    after = lock.acquire(target)
    assert after.held is not None and after.took_over is False
    lock.release(after.held)


def test_a_killed_holder_is_taken_over_and_the_takeover_is_reported(tmp_path):
    target = tmp_path / "project.coypub"
    holder = _spawn_holder(target)
    holder_pid = _await_editable(holder)
    _kill_holder(holder, holder_pid)
    assert lock.lock_path(target).exists()  # the kill left the record behind
    acquisition = lock.acquire(target)
    assert acquisition.held is not None
    assert acquisition.took_over is True
    assert acquisition.previous is not None and acquisition.previous.pid == holder_pid
    assert _record(target)["pid"] == os.getpid()
    lock.release(acquisition.held)


def test_a_lock_from_another_host_is_live(tmp_path):
    target = tmp_path / "project.coypub"
    _write_record(target, host="another-host.invalid", pid=os.getpid())
    acquisition = lock.acquire(target)
    assert acquisition.held is None
    assert acquisition.holder is not None and acquisition.holder.host == "another-host.invalid"


def test_a_dead_process_on_this_host_is_taken_over(tmp_path):
    target = tmp_path / "project.coypub"
    holder = _spawn_holder(target)
    holder_pid = _await_editable(holder)
    _kill_holder(holder, holder_pid)
    _write_record(target, pid=holder_pid, host=socket.gethostname())
    acquisition = lock.acquire(target)
    assert acquisition.held is not None and acquisition.took_over is True
    lock.release(acquisition.held)


def _age(path: Path, seconds: float) -> None:
    """Set the modification time of `path` to `seconds` ago."""
    stamp = time.time() - seconds
    os.utime(path, (stamp, stamp))


def test_only_another_users_stale_lock_is_told(tmp_path):
    """The app ends its backend at every exit, so this user's own stale lock is an ordinary thing."""
    target = tmp_path / "line.coypub"
    for user, told in ((lock._user(), 0), ("somebody else", 1)):
        previous = lock.LockHolder(1, socket.gethostname(), user, "2026-12-26T00:00:00+00:00", __version__)
        warnings = _lock_warnings(target.name, lock.Acquisition(None, took_over=True, previous=previous))
        assert len(warnings) == told
    assert len(_lock_warnings(target.name, lock.Acquisition(None, took_over=True))) == 1  # unreadable


def test_an_old_unreadable_lock_is_taken_over_with_no_holder_named(tmp_path):
    target = tmp_path / "project.coypub"
    lock.lock_path(target).write_bytes(b"not a lock record")
    _age(lock.lock_path(target), 10)  # older than the two seconds a writer may take
    acquisition = lock.acquire(target)
    assert acquisition.held is not None
    assert acquisition.took_over is True and acquisition.previous is None
    lock.release(acquisition.held)


def test_a_fresh_unreadable_lock_is_live_and_the_file_is_read_only(tmp_path):
    """An unreadable lock written in the last two seconds is still being written: no holder is named, the
    lock is not taken over, and the open says the lock is being written (ADR 0014 §3)."""
    target = tmp_path / "project.coypub"
    lock.lock_path(target).write_bytes(b'{"pid": 1')
    acquisition = lock.acquire(target)
    assert acquisition.held is None and acquisition.holder is None
    assert acquisition.writing is True and acquisition.unwritable is False
    assert lock.lock_path(target).read_bytes() == b'{"pid": 1'  # left as it is


def test_the_two_second_window_is_measured_from_the_lock_file(tmp_path):
    target = tmp_path / "project.coypub"
    lock.lock_path(target).write_bytes(b"garbage")
    _age(lock.lock_path(target), 1.5)
    assert lock.acquire(target).writing is True
    _age(lock.lock_path(target), 2.5)
    acquisition = lock.acquire(target)
    assert acquisition.held is not None and acquisition.writing is False
    lock.release(acquisition.held)


def test_release_leaves_a_lock_that_is_not_its_own(tmp_path):
    target = tmp_path / "project.coypub"
    acquisition = lock.acquire(target)
    _write_record(target, host="another-host.invalid")
    lock.release(acquisition.held)
    assert _record(target)["host"] == "another-host.invalid"


# --- two real backends, one file, E_READ_ONLY -------------------------------------------------------------


def _startup(proc: subprocess.Popen) -> tuple[int, int, str]:
    """The port, the pid and the token a backend prints on its startup line (a pipe carries the token)."""
    assert proc.stdout is not None
    line = json.loads(_readline(proc.stdout))
    return int(line["port"]), int(line["pid"]), str(line["token"])


class _Client:
    """One app connection to a backend, over the wire."""

    def __init__(self, port: int, token: str) -> None:
        self._stack = ExitStack()
        self.ws = self._stack.enter_context(sync_connect(f"ws://127.0.0.1:{port}", max_size=None))
        self.count = 0
        hello = self.call(
            "session.hello", {"client": "pytest", "client_version": "0", "token": token, "role": "app"}
        )
        assert hello.type == "res", hello.error

    def call(self, method: str, params: dict | None = None) -> Envelope:
        self.count += 1
        request_id = str(self.count)
        frame = Envelope(v=PROTOCOL_VERSION, id=request_id, type="req", method=method, params=params)
        self.ws.send(encode_frame(frame))
        while True:
            envelope, _tail = decode_frame(self.ws.recv(timeout=30))
            if envelope.id == request_id:
                return envelope

    def close(self) -> None:
        try:
            self._stack.close()
        except OSError:
            pass


def test_two_backends_one_is_editable_the_other_read_only_and_a_killed_holder_is_taken_over(tmp_path):
    target = tmp_path / "shared.coypub"
    first = spawn_backend(tmp_path)
    second = spawn_backend(tmp_path)
    clients: list[_Client] = []
    token_b = ""
    try:
        port_a, pid_a, token_a = _startup(first)
        port_b, pid_b, token_b = _startup(second)
        a = _Client(port_a, token_a)
        clients.append(a)
        assert a.call("project.new", {"crs": "EPSG:5514"}).type == "res"
        saved = a.call("project.save", {"path": str(target)})
        assert saved.type == "res", saved.error
        assert saved.result["read_only"] is False
        assert _record(target)["pid"] == pid_a

        b = _Client(port_b, token_b)
        clients.append(b)
        opened = b.call("project.open", {"path": str(target)})
        assert opened.type == "res", opened.error
        assert opened.result["read_only"] is True
        assert opened.result["holder"]["pid"] == pid_a
        assert any("open read-only" in warning for warning in opened.result["warnings"])
        assert b.call("project.get").result["read_only"] is True  # a read is answered
        refused = b.call("project.save", None)
        assert (refused.type, refused.error.code) == ("err", "E_READ_ONLY")
        assert str(pid_a) in refused.error.message

        # The holder dies without closing its project, so nothing releases its lock: a killed holder.
        os.kill(pid_a, signal.SIGTERM)
        close_backend(first)  # the launcher, if it still runs
        deadline = time.monotonic() + 30
        while discovery.pid_alive(pid_a) and time.monotonic() < deadline:
            time.sleep(0.05)
        assert not discovery.pid_alive(pid_a)

        reopened = b.call("project.open", {"path": str(target)})
        assert reopened.type == "res", reopened.error
        assert reopened.result["read_only"] is False
        assert reopened.result["holder"] is None
        assert not any(
            "lock was left by" in warning for warning in reopened.result["warnings"]
        )  # this user's own
        assert b.call("project.save", None).type == "res"
        assert _record(target)["pid"] == pid_b
    finally:
        for client in clients:
            client.close()
        close_backend(first)
        stop_cleanly(second)
        code = finish_backend(second, secrets=(token_b,))
        assert code == 0
