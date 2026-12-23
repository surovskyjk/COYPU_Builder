"""The in-process session (ADR 0028 §2): the server's own request path, driven without a socket.

`InProcessSession.call` builds the envelope a client would send and runs it through `app._dispatch`, the same
function the socket path uses, so a method's handler (`app._handler_of`, the feature map included), its id
scope and its history entry are the same as in the app. The history entries it makes carry the origin `cli`.
The session holds one event loop for its lifetime, because a project's locks and futures are bound to it.
"""

from __future__ import annotations

import asyncio
import secrets
from typing import Any

from coypu_protocol import PROTOCOL_VERSION
from coypu_protocol.codec import decode_frame
from coypu_protocol.messages import Envelope
from coypu_server import app, idle_checkpoint
from coypu_server.commands import DocumentChange
from coypu_server.handlers import release_project
from coypu_server.session import ProjectState, Session

ORIGIN = "cli"
"""The origin of every history entry an in-process session makes (ADR 0014 §4)."""


class InProcessError(Exception):
    """A method refused in process: its wire error, with the code, the key and the English of the refusal."""

    def __init__(
        self, method: str, code: str, message: str, key: str = "", args: dict[str, Any] | None = None
    ) -> None:
        super().__init__(f"{method}: {message}")
        self.method = method
        self.code = code
        self.message = message
        self.key = key
        self.message_args = dict(args or {})


class InProcessSession:
    """One project session in this process, with the origin `cli`. Close it with `close`."""

    def __init__(self) -> None:
        self._session = Session(session_id=secrets.token_hex(16), expected_token=None)
        self._session.hello_received = True  # in process there is no socket to say hello on
        self._loop = asyncio.new_event_loop()
        self._counter = 0
        self.last_change: DocumentChange | None = None
        self.closed = False

    @property
    def project(self) -> ProjectState | None:
        return self._session.project

    def _run(self, awaitable: Any) -> Any:
        return self._loop.run_until_complete(awaitable)

    def call(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        """Runs `method` with `params` as the socket path would, and returns its result. The change it made,
        if any, is in `last_change` (its added ids name what a symbol of a recipe refers to)."""
        self._counter += 1
        envelope = Envelope(
            v=PROTOCOL_VERSION, id=str(self._counter), type="req", method=method, params=params
        )
        frame = self._run(app._dispatch(self._session, envelope, origin=ORIGIN))
        idle_checkpoint.after_call(self._session)  # no idle moment in process: the log bounded here (T-271)
        reply, _tail = decode_frame(frame)
        self.last_change = self._session.pending_change  # the socket path announces it; in process it is kept
        self._session.pending_change = None
        if reply.type == "err" or reply.error is not None:
            error = reply.error
            code = "" if error is None else error.code
            message = "" if error is None else error.message
            key = "" if error is None else error.key
            args = {} if error is None else dict(error.args)
            raise InProcessError(method, code, message, key, args)
        return dict(reply.result or {})

    def settle(self) -> None:
        """Waits until the background tasks the session started have finished: the caches and jobs a change
        leaves running (ADR 0028 §2: before the exports, every background job of the final revision)."""

        async def wait_for_others() -> None:
            current = asyncio.current_task()
            while True:
                pending = [task for task in asyncio.all_tasks() if task is not current and not task.done()]
                if not pending:
                    return
                await asyncio.gather(*pending, return_exceptions=True)

        self._run(wait_for_others())

    def new_project(
        self,
        *,
        crs: str | None = None,
        base_point: tuple[float, float, float] | None = None,
        template: str | None = None,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {}
        if crs is not None:
            params["crs"] = crs
        if base_point is not None:
            easting, northing, height = base_point
            params["base_point"] = {"easting": easting, "northing": northing, "height": height}
        if template is not None:
            params["template"] = template
        return self.call("project.new", params)

    def open_project(self, path: str, *, read_only: bool = False) -> dict[str, Any]:
        return self.call("project.open", {"path": path, "read_only": read_only})

    def save_as(self, path: str) -> dict[str, Any]:
        return self.call("project.save", {"path": path})

    def close(self) -> None:
        """Releases the project: its lock, its working copy and its store. Idempotent."""
        if self.closed:
            return
        self.closed = True
        try:
            release_project(self._session.project)
            self._session.project = None
        finally:
            self._loop.close()
