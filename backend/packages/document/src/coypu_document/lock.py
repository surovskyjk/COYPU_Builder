"""The project lock (ADR 0014 §3, D33): one editor per `.coypub` file.

Opening a file for editing writes `<file>.lock` beside it, as JSON: the process id, the host, the user, the
time and the app version. The record is written to a staging file first and then linked to the lock's name, so
a reader that finds the lock finds it whole. A file system without hard links gets an exclusive create and a
write instead: for a moment the new lock is empty, so an unreadable lock written in the last two seconds is
treated as live, with no holder named (its file is then opened read-only).

Every change to the lock's name (creating it, or removing a stale one) is made under a guard file
`<file>.lock.guard`, created the same way and held for a few milliseconds. Under the guard the stale record is
read again and removed, and the new lock is linked, so no other process can take the name in between. (A stale
lock moved aside under a unique name and restored afterwards left a window in which a fresh lock could appear,
and
two processes held the file.)

A second process that finds a live holder gets the file read-only and the holder's record. A lock whose
process is gone on this host is stale: it is replaced, and the caller gives a warning. The record also says
when its process started, so a process that got the same number later, after a restart of the computer for
instance, is not taken for the holder. A lock from another host is treated as live, since its process cannot
be checked from here. Hosts are compared by their first name
label, without case.

A process releases its locks when they are released, and at exit (`atexit`). A killed process leaves its lock
behind, and the next opener takes it over. A guard left by a killed process is removed when its process is
gone, or after `_GUARD_STALE_S` seconds.

On Windows a file that a process holds open cannot be deleted unless it was opened with delete sharing, which
Python's `open` does not ask for. Every read of a lock or a guard here asks for it (`_read_bytes`), so another
process that reads the guard while waiting for it never makes its holder's removal fail with a sharing
violation (WinError 32), which left the guard behind for `_GUARD_STALE_S` seconds. A removal also tries again
for `_UNLINK_RETRY_S` while another program holds the file open without delete sharing (T-200).
"""

from __future__ import annotations

import atexit
import errno
import getpass
import json
import os
import socket
import sys
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import cache
from pathlib import Path

from coypu_kernel import __version__
from coypu_protocol.discovery import pid_alive, process_started

LOCK_SUFFIX = ".lock"
GUARD_SUFFIX = ".guard"
_ATTEMPTS = 5  # the lock may change hands between a read and a create; this many rounds are tried
_GUARD_TRIES = 300  # a guard is held for milliseconds: this many waits of `_GUARD_WAIT_S` are plenty
_GUARD_WAIT_S = 0.01
_GUARD_STALE_S = 10.0  # a guard older than this, whose holder is not seen to run, is removed
_WRITING_WINDOW_S = 2.0  # an unreadable lock younger than this is still being written: it is live (T-166 B1)
_UNLINK_RETRY_S = 1.0  # a removal that meets a sharing violation is tried again for this long (T-200)
_UNLINK_WAIT_S = 0.005
_SHARING_VIOLATION = 32  # ERROR_SHARING_VIOLATION: another process has the file open without delete sharing
_FIELDS = ("host", "user", "time", "app_version")


class LockUnavailable(RuntimeError):
    """The lock kept changing hands: no round of `acquire` could create it or read a live holder."""


class _Busy(Exception):
    """The guard is held by another process."""


@dataclass(frozen=True)
class LockHolder:
    """Who holds a project lock."""

    pid: int
    host: str
    user: str
    time: str
    app_version: str
    started: str = ""  # `process_started` of the holder; empty in a record of an older version

    @property
    def since(self) -> str:
        """When the lock was taken, in local time to the minute."""
        return _local_minute(self.time)

    def describe(self) -> str:
        return f"pid {self.pid} on {self.host} (user {self.user}) since {self.since}"


def _local_minute(text: str) -> str:
    """The time of a lock record in local time, to the minute (`YYYY-MM-DD HH:MM`); the text when it is not a
    time."""
    try:
        return datetime.fromisoformat(text).astimezone().strftime("%Y-%m-%d %H:%M")
    except ValueError:
        return text


@dataclass(frozen=True)
class HeldLock:
    """A lock this process holds: its file and the record it wrote."""

    path: Path
    holder: LockHolder


@dataclass(frozen=True)
class Acquisition:
    """The outcome of `acquire`. `held` is set when this process holds the lock: the file is then editable.
    Otherwise `holder` is the live process that holds it, or `holder` is None and `writing` is set when the
    lock is unreadable and recent (another process is writing its record now), or `unwritable` is set when the
    folder cannot take a lock file at all. `previous` is the stale record that was taken over (None when it
    was unreadable), and `took_over` is true when a stale lock was replaced."""

    held: HeldLock | None
    holder: LockHolder | None = None
    took_over: bool = False
    previous: LockHolder | None = None
    writing: bool = False
    unwritable: bool = False


_HELD: set[HeldLock] = set()


def lock_path(target: Path) -> Path:
    """The lock of the project file `target`: `<file>.lock` beside it."""
    return target.with_name(target.name + LOCK_SUFFIX)


def guard_path(target: Path) -> Path:
    """The guard that serialises changes to the lock of `target`: `<file>.lock.guard` beside it."""
    lock = lock_path(target)
    return lock.with_name(lock.name + GUARD_SUFFIX)


def _user() -> str:
    try:
        return getpass.getuser()
    except Exception:  # no login name in this environment: the record still names the process
        return "unknown"


def own(holder: LockHolder) -> bool:
    """Whether `holder` was a process of this user on this computer."""
    return _host_label(holder.host) == _host_label(socket.gethostname()) and holder.user == _user()


def _this_holder() -> LockHolder:
    return LockHolder(
        pid=os.getpid(),
        host=socket.gethostname(),
        user=_user(),
        time=datetime.now(UTC).isoformat(timespec="microseconds"),
        app_version=__version__,
        started=process_started(os.getpid()),
    )


def _encode(holder: LockHolder) -> bytes:
    record = {
        "pid": holder.pid,
        "host": holder.host,
        "user": holder.user,
        "time": holder.time,
        "app_version": holder.app_version,
        "started": holder.started,
    }
    return (json.dumps(record, sort_keys=True, ensure_ascii=True) + "\n").encode("ascii")


def _read_bytes(path: Path) -> bytes:
    """The bytes of `path`, read so that another process may delete the file meanwhile: on Windows the file is
    opened with delete sharing, so a reader never blocks the removal of a lock or a guard (T-200). Raises
    OSError as `Path.read_bytes` does, FileNotFoundError when there is no file."""
    if sys.platform != "win32":
        return path.read_bytes()
    import ctypes
    import msvcrt

    kernel32 = _kernel32()
    generic_read, share_all, open_existing, normal = 0x80000000, 0x7, 3, 0x80
    handle = kernel32.CreateFileW(str(path), generic_read, share_all, None, open_existing, normal, None)
    if handle is None or handle == _INVALID_HANDLE:
        code = ctypes.get_last_error()
        raise OSError(None, ctypes.FormatError(code), str(path), code)
    try:
        descriptor = msvcrt.open_osfhandle(handle, os.O_RDONLY)
    except OSError:
        kernel32.CloseHandle(handle)
        raise
    with os.fdopen(descriptor, "rb") as stream:
        return stream.read()


_INVALID_HANDLE = (1 << 64) - 1  # INVALID_HANDLE_VALUE, as ctypes gives a HANDLE of -1 on 64-bit Windows


@cache
def _kernel32():
    """`CreateFileW` and `CloseHandle`, with their argument types (Windows only)."""
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateFileW.restype = wintypes.HANDLE
    kernel32.CreateFileW.argtypes = (
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.LPVOID,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HANDLE,
    )
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    return kernel32


def _unlink(path: Path, *, missing_ok: bool = True) -> None:
    """Remove `path`. A sharing violation (another program holds the file open without delete sharing) is
    tried again for `_UNLINK_RETRY_S`, then raised (T-200)."""
    deadline = time.monotonic() + _UNLINK_RETRY_S
    while True:
        try:
            path.unlink(missing_ok=missing_ok)
            return
        except PermissionError as exc:
            if getattr(exc, "winerror", None) != _SHARING_VIOLATION or time.monotonic() >= deadline:
                raise
        time.sleep(_UNLINK_WAIT_S)


def _read(path: Path) -> LockHolder:
    """The record of the lock at `path`. Raises FileNotFoundError when there is none, and ValueError when its
    content is not a lock record."""
    return _parse(_read_bytes(path))


def _parse(data: bytes) -> LockHolder:
    """The record in `data`, a lock's bytes. Raises ValueError when they are not a lock record."""
    value = json.loads(data)
    if not isinstance(value, dict):
        raise ValueError("not a lock record")
    pid = value.get("pid")
    if type(pid) is not int or pid <= 0:
        raise ValueError("the lock's pid is not valid")
    texts: dict[str, str] = {}
    for field in _FIELDS:
        text = value.get(field)
        if not isinstance(text, str):
            raise ValueError("a lock field is not text")
        texts[field] = text
    started = value.get("started", "")
    return LockHolder(pid=pid, **texts, started=started if isinstance(started, str) else "")


def _create(path: Path, holder: LockHolder) -> bool:
    """Create the lock file at `path` with `holder`'s record. False when it already exists. Raises OSError
    when the folder cannot take the file (a permission, or a read-only medium)."""
    data = _encode(holder)
    staged = path.with_name(f"{path.name}.{uuid.uuid4().hex}.tmp")
    staged.write_bytes(data)
    try:
        try:
            os.link(staged, path)
        except FileExistsError:
            return False
        except OSError:  # a file system without hard links: create exclusively, then write the record
            try:
                descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            except FileExistsError:
                return False
            try:
                with os.fdopen(descriptor, "wb") as handle:
                    handle.write(data)
            except OSError:
                with suppress(OSError):
                    path.unlink(missing_ok=True)
                raise
        return True
    finally:
        with suppress(OSError):
            staged.unlink(missing_ok=True)


def _host_label(host: str) -> str:
    """The first name label of a host, without case: `Host-Alpha.example.lan` and `host-alpha` are one
    host."""
    return host.split(".", 1)[0].casefold()


def _live(holder: LockHolder) -> bool:
    """Whether the holder still runs. A holder on another host is taken to be live. A process with its number
    is the holder unless both starts are known and differ."""
    if _host_label(holder.host) != _host_label(socket.gethostname()):
        return True
    if not pid_alive(holder.pid):
        return False
    started = process_started(holder.pid) if holder.started else ""
    return not started or started == holder.started


def _older_than(path: Path, seconds: float) -> bool:
    try:
        return time.time() - path.stat().st_mtime >= seconds
    except OSError:
        return False


def _young(path: Path) -> bool:
    """Whether an unreadable lock was written in the last `_WRITING_WINDOW_S` seconds: then another process is
    still writing its record (the fallback create writes after it creates), so the lock is live."""
    return not _older_than(path, _WRITING_WINDOW_S)


@contextmanager
def _guarded(guard: Path, mine: LockHolder) -> Iterator[None]:
    """Hold the guard of a lock: no other process changes the lock's name while the block runs. Raises `_Busy`
    when the guard stays held, and OSError when the folder cannot take the guard file."""
    for _ in range(_GUARD_TRIES):
        if _create(guard, mine):
            break
        _clear_stale_guard(guard)
        time.sleep(_GUARD_WAIT_S)
    else:
        raise _Busy
    try:
        yield
    finally:
        _remove_own(guard, mine)


@contextmanager
def guarded(guard: Path) -> Iterator[None]:
    """Holds the guard file `guard` while the block runs, against every other process of this computer. Raises
    `OSError` when it stays held, or cannot be made."""
    try:
        with _guarded(guard, _this_holder()):
            yield
    except _Busy:
        raise TimeoutError(errno.ETIMEDOUT, os.strerror(errno.ETIMEDOUT)) from None


def _clear_stale_guard(guard: Path) -> None:
    """Remove a guard whose holder is gone, or that is older than `_GUARD_STALE_S` seconds."""
    try:
        data = _read_bytes(guard)
    except OSError:
        return
    try:
        holder: LockHolder | None = _parse(data)
    except ValueError:
        holder = None
    if holder is not None and _live(holder) and not _older_than(guard, _GUARD_STALE_S):
        return
    if holder is None and not _older_than(guard, _GUARD_STALE_S):
        return
    with suppress(OSError):
        _unlink(guard)


def _remove_own(path: Path, holder: LockHolder) -> None:
    """Remove the file at `path` if it still holds `holder`'s record. Never raises."""
    try:
        if _read(path) == holder:
            _unlink(path)
    except (OSError, ValueError):
        pass


def _create_held(
    path: Path, mine: LockHolder, *, took_over: bool, previous: LockHolder | None
) -> Acquisition | None:
    """Create the lock under the guard. None when another process created it first. `took_over` is true when a
    stale lock was replaced, whether or not its record could be read (`previous` is then None)."""
    if not _create(path, mine):
        return None
    held = HeldLock(path, mine)
    _HELD.add(held)
    return Acquisition(held=held, took_over=took_over, previous=previous)


def _claim(path: Path, mine: LockHolder) -> Acquisition | None:
    """One round under the guard: create the lock, or find the live holder, or replace a stale record. None
    when the round should be tried again (another process changed the file meanwhile)."""
    try:
        stale: bytes | None = _read_bytes(path)
    except FileNotFoundError:
        stale = None
    except OSError:  # another process has the file open (WinError 32): try again
        return None
    if stale is None:
        return _create_held(path, mine, took_over=False, previous=None)
    try:
        holder: LockHolder | None = _parse(stale)
    except ValueError:
        holder = None
    if holder is not None and _live(holder):
        return Acquisition(held=None, holder=holder)
    if holder is None and _young(path):
        return Acquisition(held=None, writing=True)
    try:
        _unlink(path, missing_ok=False)
    except OSError:  # gone meanwhile, or held open by another program: try again
        return None
    return _create_held(path, mine, took_over=True, previous=holder)


def _peek(path: Path) -> Acquisition | None:
    """A live lock found without the guard, or an unreadable one written just now: the answer then holds
    without a guard, since a live holder does not go away. None otherwise (the guarded rounds decide)."""
    try:
        data = _read_bytes(path)
    except OSError:
        return None
    try:
        holder: LockHolder | None = _parse(data)
    except ValueError:
        holder = None
    if holder is not None and _live(holder):
        return Acquisition(held=None, holder=holder)
    if holder is None and _young(path):
        return Acquisition(held=None, writing=True)
    return None


def acquire(target: Path) -> Acquisition:
    """Take the lock of the project file `target`, or find the live holder that keeps it. Raises
    `LockUnavailable` when the lock keeps changing hands. An unreadable lock written in the last two seconds
    is live, with no holder named and `writing` set: the file is then open read-only (ADR 0014 §3). A folder
    that cannot take a lock file gives `unwritable`, with no holder: the file is then open read-only."""
    path = lock_path(target)
    guard = guard_path(target)
    mine = _this_holder()
    try:
        seen = _peek(path)
        if seen is not None:
            return seen
        for _ in range(_ATTEMPTS):
            try:
                with _guarded(guard, mine):
                    outcome = _claim(path, mine)
            except _Busy:
                continue
            if outcome is not None:
                return outcome
    except OSError:
        return Acquisition(held=None, unwritable=True)
    raise LockUnavailable(f"the project lock of '{target.name}' keeps changing hands; try again")


def release(held: HeldLock) -> None:
    """Remove the lock this process holds, if it is still the record it wrote. Never raises."""
    _HELD.discard(held)
    _remove_own(held.path, held.holder)


def _release_all() -> None:
    for held in list(_HELD):
        release(held)


atexit.register(_release_all)
