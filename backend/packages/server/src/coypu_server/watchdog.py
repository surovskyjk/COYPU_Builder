"""`serve --exit-with-parent <pid>`: the backend stops once the process that started it is gone (T-146).

On Windows the watchdog opens the parent once with `SYNCHRONIZE` and waits on that handle, so a pid reused
after the parent exits cannot keep the backend alive: the handle names the original process object.
If the handle cannot be opened, it falls back to `pid_alive`, which uses `OpenProcess` and
`GetExitCodeProcess`.

On POSIX `os.kill(pid, 0)` also succeeds for a zombie parent that has not been reaped yet, so the watchdog
also checks `os.getppid()`. When the backend is the parent's direct child, a changed parent is an exact sign
of its death: the kernel re-parents the children when the parent exits, before it becomes a zombie. The app
starts its backend through `uv run`, which stays between the two (T-326). The backend then compares when the
watched process started, which also tells a number given to another process, and reads whether it is a zombie.

An exception inside the watchdog is logged once and stops the backend: a dead watchdog must not fail silently.
"""

from __future__ import annotations

import asyncio
import logging
import os
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any, Protocol

from coypu_protocol.discovery import pid_alive, process_started

log = logging.getLogger("coypu_builder.watchdog")

PARENT_POLL_S = 1.0
_SYNCHRONIZE = 0x00100000
_WAIT_OBJECT_0 = 0
_WAIT_FAILED = 0xFFFFFFFF


def posix_parent_gone(parent_pid: int, *, direct_child: bool, alive: bool, ppid_now: int) -> bool:
    """Whether a POSIX parent is gone. `alive` is `pid_alive(parent_pid)`, which a zombie passes. When
    `direct_child` is set, the process was started by `parent_pid`, so another parent means it died."""
    if not alive:
        return True
    return direct_child and ppid_now != parent_pid


def windows_parent_gone(*, has_handle: bool, signalled: bool, alive: bool) -> bool:
    """Whether a Windows parent is gone: a held handle is signalled when the process exits, and without one
    the pid decides."""
    if has_handle:
        return signalled
    return not alive


def is_zombie(pid: int) -> bool:
    """Whether a POSIX process has ended and only waits to be collected. False where there is no `/proc`."""
    try:
        stat = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    return stat.rsplit(")", 1)[-1].split()[:1] == ["Z"]


class _Watch(Protocol):
    def gone(self) -> bool: ...

    def close(self) -> None: ...


class _PosixWatch:
    def __init__(self, parent_pid: int, direct_child: bool) -> None:
        self._parent = parent_pid
        self._direct_child = direct_child
        self._started = process_started(parent_pid)

    def gone(self) -> bool:
        return posix_parent_gone(
            self._parent,
            direct_child=self._direct_child,
            alive=pid_alive(self._parent)
            and process_started(self._parent) == self._started
            and not is_zombie(self._parent),
            ppid_now=os.getppid(),
        )

    def close(self) -> None:
        return None


class _WindowsWatch:
    def __init__(self, parent_pid: int) -> None:
        self._parent = parent_pid
        self._handle = _open_synchronize(parent_pid)

    def gone(self) -> bool:
        signalled = self._handle is not None and _signalled(self._handle)
        return windows_parent_gone(
            has_handle=self._handle is not None, signalled=signalled, alive=pid_alive(self._parent)
        )

    def close(self) -> None:
        if self._handle is not None:
            _close(self._handle)
            self._handle = None


def _kernel32() -> Any:
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.WaitForSingleObject.restype = wintypes.DWORD
    kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    return kernel32


def _open_synchronize(pid: int) -> int | None:
    kernel32 = _kernel32()
    return kernel32.OpenProcess(_SYNCHRONIZE, False, pid) or None


def _signalled(handle: int) -> bool:
    import ctypes

    state = _kernel32().WaitForSingleObject(handle, 0)
    if state == _WAIT_FAILED:
        raise OSError(ctypes.get_last_error(), "WaitForSingleObject failed on the parent handle")
    return state == _WAIT_OBJECT_0


def _close(handle: int) -> None:
    _kernel32().CloseHandle(handle)


def _open_watch(parent_pid: int, direct_child: bool) -> _Watch:
    if sys.platform == "win32":
        return _WindowsWatch(parent_pid)
    return _PosixWatch(parent_pid, direct_child)


async def watch_parent(
    parent_pid: int,
    on_gone: Callable[[], None],
    *,
    interval_s: float = PARENT_POLL_S,
    direct_child: bool | None = None,
) -> None:
    """Call `on_gone` once `parent_pid` is gone, or once the watchdog itself fails. `direct_child` says if
    this process was started by `parent_pid` itself; left out, that is so when it is the parent now."""
    if direct_child is None:
        direct_child = sys.platform != "win32" and os.getppid() == parent_pid
    watch: _Watch | None = None
    try:
        watch = _open_watch(parent_pid, direct_child)
        while not watch.gone():
            await asyncio.sleep(interval_s)
    except Exception as exc:
        log.warning("the parent watchdog failed (%s); the backend stops", type(exc).__name__)
    finally:
        if watch is not None:
            watch.close()
    on_gone()
