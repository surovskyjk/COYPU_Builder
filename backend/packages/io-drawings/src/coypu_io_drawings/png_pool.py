"""The sheets of a set drawn as pictures in worker processes (T-294, contract 2, F446).

A picture takes a second or more, most of it in Python, which holds the GIL: threads would not draw a set any
faster, and one thread holds up the backend's event loop for as long. `draw_all` therefore gives the sheets
one by one to a few `spawn` children: at most `MAX_WORKERS`, at most the number of cores less `SPARE_CORES`,
and none for fewer than `MIN_SHEETS` sheets, which are drawn before a child has started. A child draws with
the function the calling thread would (`png.picture`), so the bytes are the same, and the pictures come back
in the order of the sheets.

A child gets its sheets through multiprocessing's own pickling, the trusted direction. Its reply is never
unpickled: the number of primitives drawn, then the bytes of the picture, or nothing when it could not draw
the sheet. A sheet no child has drawn (a refusal, a child that died or never came up) is drawn by the calling
thread, which so gives the picture or the refusal the writer gives.

The token is looked at every `POLL_S`. A cancel, a failure and the normal end all end every child before
`draw_all` returns. A child also ends when its parent does, so a backend that is killed leaves none.
"""

from __future__ import annotations

import multiprocessing
import os
import struct
import threading
import time
from collections import deque
from collections.abc import Callable, Sequence
from multiprocessing.connection import wait
from typing import Any, Final

from coypu_drafting.model import ComposedSheet
from coypu_drafting.text import FontMetrics
from coypu_kernel.cancel import CancelToken

MAX_WORKERS: Final = 4
SPARE_CORES: Final = 2
"""The cores left to the backend and to the app."""
MIN_SHEETS: Final = 3
POLL_S: Final = 0.05
STARTUP_S: Final = 60.0
"""The bound on a child's start-up: its imports, before it takes a sheet."""
EXIT_GRACE_S: Final = 5.0
MAX_REPLY_BYTES: Final = 1 << 30
_PARENT_GONE_EXIT: Final = 3
_READY: Final = b"ready"
_ENTITIES: Final = struct.Struct("<Q")

Picture = tuple[bytes, int]
"""A sheet's PNG file and the number of the primitives drawn in it."""


def worker_count(sheets: int, cores: int | None = None) -> int:
    """How many children draw `sheets` sheets on a machine of `cores` (this one's); 0 draws them in the
    calling thread."""
    if sheets < MIN_SHEETS:
        return 0
    available = (os.process_cpu_count() or 1) if cores is None else cores
    count = min(MAX_WORKERS, available - SPARE_CORES, sheets)
    return count if count > 1 else 0


def _watch_parent() -> None:
    parent = multiprocessing.parent_process()
    if parent is not None:
        parent.join()
    os._exit(_PARENT_GONE_EXIT)


def _serve(connection: Any, metrics: FontMetrics, dpi: int) -> None:
    """The child: draws each sheet it is sent, until its pipe is closed."""
    threading.Thread(target=_watch_parent, daemon=True).start()
    from coypu_io_drawings.png import picture

    try:
        connection.send_bytes(_READY)
        while True:
            sheet = connection.recv()
            try:
                data, entities = picture(sheet, metrics, dpi, CancelToken())
                reply = _ENTITIES.pack(entities) + data
            except Exception:  # the calling thread draws it again, and raises what there is to raise
                reply = b""
            connection.send_bytes(reply)
    except (EOFError, OSError):
        return


class _Worker:
    """One child, the parent's end of its pipe, and the index of the sheet it draws."""

    def __init__(self, metrics: FontMetrics, dpi: int) -> None:
        context = multiprocessing.get_context("spawn")
        self.connection, child_end = context.Pipe(duplex=True)
        self.process = context.Process(target=_serve, args=(child_end, metrics, dpi), daemon=True)
        self.ready = False
        self.sheet: int | None = None
        try:
            self.process.start()
        except BaseException:
            self.connection.close()
            raise
        finally:
            child_end.close()

    def read(self) -> bytes | None:
        """The message the child has sent, or None when it has ended."""
        try:
            return self.connection.recv_bytes(MAX_REPLY_BYTES)
        except (EOFError, OSError):
            return None

    def give(self, index: int, sheet: ComposedSheet) -> bool:
        self.sheet = index
        try:
            self.connection.send(sheet)
        except OSError:
            return False
        return True


def _stop(workers: Sequence[_Worker]) -> None:
    """Ends every child: all are told first, so the wait is that of one."""
    for worker in workers:
        worker.connection.close()
        if worker.process.is_alive():
            worker.process.terminate()
    for worker in workers:
        worker.process.join(EXIT_GRACE_S)
        if worker.process.is_alive():
            worker.process.kill()
            worker.process.join()


def _start(count: int, metrics: FontMetrics, dpi: int) -> list[_Worker]:
    """The children that could be started; a machine that refuses one is given no more."""
    started: list[_Worker] = []
    try:
        for _ in range(count):
            started.append(_Worker(metrics, dpi))
    except OSError:
        pass
    except BaseException:
        _stop(started)
        raise
    return started


def draw_all(
    sheets: Sequence[ComposedSheet],
    metrics: FontMetrics,
    dpi: int,
    token: CancelToken,
    draw: Callable[[ComposedSheet], Picture],
    *,
    workers: int | None = None,
    progress: Callable[[int], None] | None = None,
) -> list[Picture]:
    """The picture of each sheet, in their order. `draw` draws one in the calling thread; `progress` is told
    the number of sheets drawn after each; `workers` is the number of children (`worker_count` when None).
    Raises `Cancelled` when `token` is cancelled, with every child ended."""
    found: dict[int, Picture] = {}
    todo = deque(range(len(sheets)))

    def keep(index: int, picture: Picture) -> None:
        found[index] = picture
        if progress is not None:
            progress(len(found))

    count = worker_count(len(sheets)) if workers is None else workers
    if count > 0:
        token.check()
        started = _start(min(count, len(sheets)), metrics, dpi)
        try:
            _share(sheets, started, todo, token, keep)
        finally:
            _stop(started)
    for index in range(len(sheets)):
        if index not in found:
            token.check()
            keep(index, draw(sheets[index]))
    return [found[index] for index in range(len(sheets))]


def _share(
    sheets: Sequence[ComposedSheet],
    started: Sequence[_Worker],
    todo: deque[int],
    token: CancelToken,
    keep: Callable[[int, Picture], None],
) -> None:
    """Gives the sheets of `todo` to the children until every one is drawn or no child is left. A sheet that
    a child did not draw is given to no other."""
    busy = list(started)
    limit = time.monotonic() + STARTUP_S
    while busy:
        token.check()
        answered = wait([worker.connection for worker in busy], POLL_S)
        late = time.monotonic() > limit
        for worker in tuple(busy):
            if worker.connection not in answered:
                if late and not worker.ready:
                    busy.remove(worker)
                continue
            reply = worker.read()
            if reply is None:
                busy.remove(worker)
                continue
            if worker.sheet is not None and len(reply) > _ENTITIES.size:
                keep(worker.sheet, (reply[_ENTITIES.size :], _ENTITIES.unpack_from(reply)[0]))
            worker.ready = True
            if not todo:
                busy.remove(worker)
                continue
            index = todo.popleft()
            if not worker.give(index, sheets[index]):
                busy.remove(worker)
