"""The working copy's checkpoint when the session is idle (T-271, ADR 0014 as amended).

The working copy's connections turn SQLite's automatic checkpoint off, so no command's commit copies the log
into the database. The session does it instead: each reply arms a timer, and once no request has arrived for
`IDLE_S` and none still runs, `WorkingCopy.idle_checkpoint` runs on a worker thread (ADR 0003). A passive
checkpoint takes no writer lock, so a request that arrives meanwhile is served at once. At most one checkpoint
of a session runs at a time. A burst of requests that leaves no idle moment is checkpointed every `LATEST_S`
all the same, beside its commands, so a power loss cannot take more of it than that.
"""

from __future__ import annotations

import asyncio
import logging
import sqlite3
from typing import TYPE_CHECKING

from coypu_document.working_copy import Checkpoint, WorkingCopy

if TYPE_CHECKING:
    from coypu_server.session import Session

log = logging.getLogger(__name__)

IDLE_S = 0.25
"""How long no request may have arrived before the session checkpoints its working copy."""
LATEST_S = 10.0
"""How long after its first reply a burst of requests is checkpointed without an idle moment."""


class IdleCheckpoint:
    """One session's idle checkpoint: when the last request arrived, the armed timer and the running
    checkpoint. Its methods run on the event loop."""

    def __init__(self) -> None:
        self._last_arrival = 0.0
        self._timer: asyncio.TimerHandle | None = None
        self._running: asyncio.Task | None = None
        self._again = False
        self._since: float | None = None  # the first reply since a checkpoint last started

    def arrived(self) -> None:
        """A request arrived: the idle interval starts again from now."""
        self._last_arrival = asyncio.get_running_loop().time()

    def replied(self, session: Session) -> None:
        """A reply was sent: the checkpoint is due once the session has been idle for `IDLE_S`, and at once
        when it has not been idle for `LATEST_S`."""
        loop = asyncio.get_running_loop()
        if self._since is None:
            self._since = loop.time()
        if loop.time() - self._since >= LATEST_S:
            self._start(session)
        if self._timer is not None:
            self._timer.cancel()
        self._timer = loop.call_later(IDLE_S, self._due, session)

    def stop(self) -> None:
        """The session ends: no checkpoint is started from now on. A running one ends by itself."""
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None
        self._again = False

    def _due(self, session: Session) -> None:
        self._timer = None
        loop = asyncio.get_running_loop()
        wait = self._last_arrival + IDLE_S - loop.time()
        if wait > 0.0:  # a request arrived since the reply: the session is idle only that much later
            self._timer = loop.call_later(wait, self._due, session)
            return
        if any(member.running for member in session.members):
            return  # a request still runs: its reply arms the timer again
        self._start(session)

    def _start(self, session: Session) -> None:
        project = session.project
        if session.ended or project is None or project.working is None:
            return
        if self._running is not None and not self._running.done():
            self._again = True  # one at a time: the next starts after this one, if still due
            return
        self._since = None
        self._running = asyncio.get_running_loop().create_task(self._run(session, project.working))

    async def _run(self, session: Session, working: WorkingCopy) -> Checkpoint | None:
        try:
            return await asyncio.to_thread(working.idle_checkpoint)
        except (sqlite3.Error, OSError) as exc:
            log.warning("the idle checkpoint failed: %s: %s", type(exc).__name__, exc)
            return None
        finally:
            if self._again:
                self._again = False
                self.replied(session)


def after_call(session: Session) -> Checkpoint | None:
    """In process (`InProcessSession`) there is no idle moment to wait for and no user waiting: the checkpoint
    runs after each call, by the same rule, so the log stays bounded there too."""
    project = session.project
    if project is None or project.working is None:
        return None
    return project.working.idle_checkpoint()
