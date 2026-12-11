"""The repair worker: GEOS repairs that cannot be interrupted in place, in one long-lived child (T-163, F79).

`make_valid` releases the GIL, but it cannot be interrupted once it runs, so a polygon that takes seconds to
repair holds its caller for that long, and a cancel cannot reach it. A large invalid polygon is therefore sent
to the worker, in batches. A batch has a hard timeout and the caller's token. A batch that overruns, is
cancelled, or meets a worker that has died kills the worker, and the worker is started again for the next
batch; the batch's polygons come back as None. A small polygon, or one that is valid, is repaired in process
as before (`make_valid_polygons`).

The worker ends with the backend that started it: a watch thread in the child joins the parent, so a killed
backend leaves no repair running behind it.

The batch travels to the child as WKB, and the child answers with WKB, which the parent reads with shapely.
Nothing crossing the pipe is unpickled by the parent: the reply is bytes that GEOS reads, and anything it
cannot read is dropped.
"""

from __future__ import annotations

import atexit
import logging
import multiprocessing
import os
import struct
import threading
import time
from collections.abc import Sequence
from importlib import import_module
from typing import Any

from coypu_kernel.cancel import CancelToken

BATCH_TIMEOUT_S = 5.0  # the hard bound of one batch, before the worker is killed
_POLL_S = 0.05  # how often a waiting batch looks at its token
_STOP_GRACE_S = 5.0
_STARTUP_S = 60.0  # the bound on a new child's start-up: its imports, before any batch is timed
_READY = b"ready"  # what a child sends once it can take a batch
_MAX_REPLY_BYTES = 256 * 1024 * 1024
_PARENT_GONE_EXIT = 3
_LENGTH = struct.Struct("<I")
_EMPTY = b""  # the reply for a polygon the child could not repair


def _frame(items: Sequence[bytes]) -> bytes:
    return b"".join(part for item in items for part in (_LENGTH.pack(len(item)), item))


def _unframe(data: bytes, count: int) -> list[bytes] | None:
    items: list[bytes] = []
    offset = 0
    for _ in range(count):
        if offset + _LENGTH.size > len(data):
            return None
        (size,) = _LENGTH.unpack_from(data, offset)
        offset += _LENGTH.size
        if offset + size > len(data):
            return None
        items.append(bytes(data[offset : offset + size]))
        offset += size
    return items if offset == len(data) else None


def _geometry(shapely: Any, item: bytes) -> Any | None:
    """The geometry of one reply item, or None for an empty or unreadable one."""
    if not item:
        return None
    try:
        return shapely.from_wkb(item)
    except Exception:  # a reply that GEOS cannot read is one polygon dropped, never a traceback
        return None


def _watch_parent() -> None:
    """Ends the child when the process that started it ends, even when that process is killed and runs no
    cleanup (T-163, F79). It is a thread, so it runs while a repair does: `make_valid` releases the GIL."""
    parent = multiprocessing.parent_process()
    if parent is not None:
        parent.join()
    os._exit(_PARENT_GONE_EXIT)


def _serve(connection: Any) -> None:
    """The child: repairs each batch it is sent, until its parent closes the pipe. A batch is (method, WKB
    list). It sends `_READY` once its modules are imported, so the parent starts a batch's clock after the
    start-up."""
    threading.Thread(target=_watch_parent, daemon=True).start()
    shapely = import_module("shapely")
    try:
        connection.send_bytes(_READY)
    except (EOFError, OSError):
        return
    while True:
        try:
            method, blobs = connection.recv()
        except (EOFError, OSError):
            return
        replies: list[bytes] = []
        for blob in blobs:
            try:
                geometry = shapely.make_valid(shapely.from_wkb(blob), method=method)
                replies.append(shapely.to_wkb(geometry))
            except Exception:  # a polygon that cannot be read or repaired is dropped; the worker lives on
                replies.append(_EMPTY)
        connection.send_bytes(_frame(replies))


class RepairWorker:
    """One child process that repairs batches. It starts on first use, and it is killed and started again
    after a batch that overruns, is cancelled, or meets a child that has died."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._process: Any = None
        self._connection: Any = None
        self.starts = 0  # how many children have been started, for the tests

    @property
    def process_id(self) -> int | None:
        """The child's process id, or None while no child runs."""
        return None if self._process is None else self._process.pid

    def repair(
        self, geometries: Sequence[Any], method: str, token: CancelToken, timeout_s: float
    ) -> list[Any | None] | None:
        """One geometry per input, None where one could not be repaired; None for the whole batch when it was
        dropped (the timeout, the token, or a worker that died)."""
        shapely = import_module("shapely")
        blobs = [shapely.to_wkb(geometry) for geometry in geometries]
        if not self._acquire(token):
            return None
        try:
            return self._batch(shapely, blobs, method, token, timeout_s)
        finally:
            self._lock.release()

    def close(self) -> None:
        """Stops the child, if one runs."""
        with self._lock:
            self._stop()

    def _acquire(self, token: CancelToken) -> bool:
        """Takes the lock, which another thread's batch may hold for its whole timeout. The wait is in steps
        of `_POLL_S`, and the token is checked between them, so a batch cancelled while it waits returns at
        once (T-163 contract 4). False when the token ended the wait."""
        while not self._lock.acquire(timeout=_POLL_S):
            if token.cancelled or token.expired():
                return False
        return True

    def _batch(
        self, shapely: Any, blobs: list[bytes], method: str, token: CancelToken, timeout_s: float
    ) -> list[Any | None] | None:
        """One batch, with the lock held: the worker is started if needed, then sent the batch and awaited."""
        if not self._ensure_started(token):
            return None
        connection = self._connection
        try:
            connection.send((method, blobs))
        except (OSError, ValueError):
            self._stop()
            return None
        reply = self._await(connection, token, timeout_s)
        if reply is None:
            self._stop()
            return None
        items = _unframe(reply, len(blobs))
        if items is None:
            self._stop()
            return None
        return [_geometry(shapely, item) for item in items]

    def _ensure_started(self, token: CancelToken) -> bool:
        """A live child, started if there is none. A new child is ready once it has sent `_READY`. Its
        start-up is bounded by `_STARTUP_S` and the token; a child not ready in time is stopped. Returns False
        when no child is ready."""
        if self._process is not None and self._process.is_alive():
            return True
        self._stop()
        context = multiprocessing.get_context("spawn")
        parent_end, child_end = context.Pipe(duplex=True)
        process = context.Process(target=_serve, args=(child_end,), daemon=True)
        process.start()
        child_end.close()
        self._process = process
        self._connection = parent_end
        self.starts += 1
        if self._await(parent_end, token, _STARTUP_S) != _READY:
            self._stop()
            return False
        return True

    def _await(self, connection: Any, token: CancelToken, timeout_s: float) -> bytes | None:
        end = time.monotonic() + timeout_s
        while True:
            if token.cancelled or token.expired():
                return None
            remaining = end - time.monotonic()
            if remaining <= 0:
                return None
            try:
                if connection.poll(min(_POLL_S, remaining)):
                    return connection.recv_bytes(_MAX_REPLY_BYTES)
            except (EOFError, OSError):
                return None

    def _stop(self) -> None:
        """Kills the child, if it is alive, and forgets it, so the next batch starts a new one."""
        process, connection = self._process, self._connection
        self._process = None
        self._connection = None
        if connection is not None:
            connection.close()
        if process is None:
            return
        if process.is_alive():
            process.terminate()
            process.join(_STOP_GRACE_S)
        if process.is_alive():
            process.kill()
        process.join()


_WORKER = RepairWorker()
atexit.register(_WORKER.close)


def worker_pid() -> int | None:
    """The process id of the running repair worker, or None while none runs. The worker lives across batches,
    so a test that checks for leftover children skips it."""
    return _WORKER.process_id


def repair_polygons(
    geometries: Sequence[Any],
    token: CancelToken | None = None,
    *,
    method: str = "structure",
    timeout_s: float | None = None,
) -> list[Any | None] | None:
    """`make_valid(method=method)` of each shapely geometry, computed in the worker as one batch.

    The result is one geometry per input (None where it could not be repaired), or None when the batch was
    dropped: it ran past `timeout_s` (default `BATCH_TIMEOUT_S`, read at the call), the token was cancelled or
    expired, or the worker died. A dropped batch kills the worker, and the next batch starts a new one."""
    if not geometries:
        return []
    limit = BATCH_TIMEOUT_S if timeout_s is None else timeout_s
    return _WORKER.repair(geometries, method, CancelToken() if token is None else token, limit)


def make_valid_polygons(
    geometries: Sequence[Any],
    *,
    cap: int,
    method: str = "linework",
    token: CancelToken | None = None,
) -> list[Any | None]:
    """`make_valid(method=method)` of each geometry, with the cap of the fallback rule (T-163 contract 4).

    A valid geometry is returned as it is, and so is an invalid one of at most `cap` vertices, repaired in
    process as before. The invalid ones over `cap` go to the worker, as one batch. A None is a geometry the
    worker could not repair, or a batch it dropped (the warning names the count)."""
    shapely = import_module("shapely")
    results: list[Any | None] = [None] * len(geometries)
    large: list[int] = []
    for index, geometry in enumerate(geometries):
        if geometry.is_valid:
            results[index] = geometry
        elif _vertex_count(shapely, geometry) > cap:
            large.append(index)
        else:
            results[index] = shapely.make_valid(geometry, method=method)
    if large:
        batch = repair_polygons([geometries[index] for index in large], token, method=method)
        if batch is None:
            _warn_dropped(len(large))
        else:
            for index, geometry in zip(large, batch, strict=True):
                results[index] = geometry
    return results


def _vertex_count(shapely: Any, geometry: Any) -> int:
    return int(shapely.get_num_coordinates(geometry))


def _warn_dropped(count: int) -> None:
    logging.getLogger(__name__).warning(
        "%d invalid polygon(s) over the in-process repair cap were dropped: the repair worker did not answer "
        "in time",
        count,
    )
