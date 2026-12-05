"""The backend link of `coypu-builder-mcp`: attach to a running backend through its discovery record, or spawn
one, then one serialised WebSocket connection per server process (T-146, "Calling the backend").

The token is read from a discovery record or from a spawned backend's startup line. It goes into the
protocol's `session.hello` and into `REDACTOR`, which replaces it in every text that leaves this process.
It is never written to a log, a command line or a file.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import signal
import subprocess
import sys
from contextlib import suppress
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from websockets.asyncio.client import ClientConnection, connect

from coypu_builder import PROTOCOL_VERSION, __version__
from coypu_builder.protocol.messages import BlobRef, Envelope, ErrorCode, ErrorInfo
from coypu_builder.server import discovery
from coypu_builder.server.codec import decode_frame, encode_frame

log = logging.getLogger("coypu_builder.mcp")

CLIENT_NAME = "coypu-builder-mcp"
LOOPBACK_HOST = "127.0.0.1"
HELLO_TIMEOUT_S = 30.0  # the handshake gets its own timeout, shorter than a request's
SESSION_ENDED_EVENT = "session.ended"
APP_ENDED_WAIT_MESSAGE = "the app closed its project session"  # ends a request that waits
RESTART_NOTICE = (
    "The backend session was restarted, so the private project must be reopened with project_open."
)
JOINED_RESTART_NOTICE = "The backend session was restarted, and this session has joined the app's project."
FALLBACK_NOTICE = (
    "The app has no project session to join, so this session is private: open a project with project_open "
    "or project_new."
)
APP_CLOSED_NOTICE = (
    "The app closed its project session, so this call failed; the next call reconnects to the backend."
)
APP_ENDED_JOINED_NOTICE = (
    "The app closed its project session, and this session has joined the app's project session again."
)
APP_ENDED_PRIVATE_NOTICE = (
    "The app closed its project session, so the assistant works on a private session now, which must be "
    "opened with project_open or project_new."
)


class Mode(StrEnum):
    AUTO = "auto"  # attach to a running backend, else spawn one
    ATTACH = "attach"
    SPAWN = "spawn"


@dataclass(frozen=True)
class LinkOptions:
    mode: Mode = Mode.AUTO
    startup_timeout_s: float = 30.0  # the spawned backend must print its startup line within this
    request_timeout_s: float = 600.0  # a backend request that takes longer breaks the connection
    stop_grace_s: float = 5.0  # a stopped backend gets this long before its process tree is killed
    # An attached backend is joined to the app's session under this scope: "read", or "full" with
    # --allow-writes.
    scope: str = "read"


class Redactor:
    """Replaces every secret this process has been given with a fixed mark, in any text that leaves it."""

    MARK = "[redacted]"

    def __init__(self) -> None:
        self._secrets: set[str] = set()

    def add(self, secret: str) -> None:
        if secret:
            self._secrets.add(secret)

    def apply(self, text: str) -> str:
        for secret in sorted(self._secrets, key=len, reverse=True):
            text = text.replace(secret, self.MARK)
        return text


REDACTOR = Redactor()


_TRACEBACKS = logging.Formatter()


class RedactingFilter(logging.Filter):
    """Redacts the message, its traceback and its stack text. A handler formats the traceback from
    `exc_text` once it is set, so the filter sets the redacted form itself."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = REDACTOR.apply(record.getMessage())
        record.args = None
        if record.exc_info is not None:
            record.exc_text = REDACTOR.apply(_TRACEBACKS.formatException(record.exc_info))
        elif record.exc_text is not None:
            record.exc_text = REDACTOR.apply(record.exc_text)
        if record.stack_info is not None:
            record.stack_info = REDACTOR.apply(record.stack_info)
        return True


class BackendError(Exception):
    """A refusal or a failure of the backend, as text the model may read. Its code is the protocol's
    `E_*` value, or None when the failure was not a protocol error."""

    def __init__(self, message: str, code: str | None = None) -> None:
        self.code = code
        self.message = REDACTOR.apply(message)
        super().__init__(self.message)


@dataclass(frozen=True)
class Reply:
    result: dict[str, Any]
    blobs: tuple[BlobRef, ...]
    tail: bytes = field(default=b"", repr=False)  # the frame's binary tail: the blobs' bytes

    def blob(self, name: str) -> bytes:
        """The bytes of the blob named `name`, or b"" when the reply has none."""
        ref = next((ref for ref in self.blobs if ref.name == name), None)
        if ref is None:
            return b""
        return self.tail[ref.offset : ref.offset + ref.length]


class BackendLink:
    """One WebSocket connection to a backend, with one request in flight at a time (requests are serialised).

    One reader task owns the receiving side (T-146, item 4). It routes each reply to the request it answers,
    by id; it drops every event except `session.ended`, which ends the wait of each open request at once with
    `E_NO_SESSION`; it ends with the connection, and `close` cancels it."""

    def __init__(self, ws: ClientConnection, request_timeout_s: float) -> None:
        self._ws = ws
        self._timeout = request_timeout_s
        self._lock = asyncio.Lock()
        self._next_id = 0
        self._broken = False
        self._waiting: dict[str, asyncio.Future[tuple[Envelope, bytes]]] = {}
        self._reader = asyncio.get_running_loop().create_task(self._read())
        self.requests = 0  # protocol requests sent through `request`; the handshake is not counted
        self.joined = False  # true when the backend joined this connection to the app's session
        self.scope = ""  # the scope the backend gave this connection: "read" or "full"
        self.app_ended = False  # the app closed its session: the backend sent `session.ended`

    @property
    def broken(self) -> bool:
        return self._broken

    @classmethod
    async def open(
        cls, port: int, token: str, *, request_timeout_s: float, join: bool = False, scope: str = "full"
    ) -> BackendLink:
        """Connect and say hello. With `join`, the connection asks to share the app's session under `scope`; a
        backend with no app session refuses it with E_NOT_FOUND."""
        ws = await connect(
            f"ws://{LOOPBACK_HOST}:{port}",
            open_timeout=10,
            max_size=None,
            ping_interval=None,
        )
        link = cls(ws, request_timeout_s)
        params: dict[str, Any] = {"client": CLIENT_NAME, "client_version": __version__, "token": token}
        if join:
            params.update(join="app", scope=scope)
        try:
            hello, _tail = await link._call("session.hello", params, HELLO_TIMEOUT_S)
        except TimeoutError:
            await link.close()
            raise BackendError(
                f"the backend did not answer the handshake within {HELLO_TIMEOUT_S:g} s"
            ) from None
        except BaseException:
            await link.close()
            raise
        if hello.type != "res":
            await link.close()
            raise _error_of(hello)
        link.joined = bool((hello.result or {}).get("joined", False))
        link.scope = str((hello.result or {}).get("scope", "full"))
        return link

    async def _call(
        self, method: str, params: dict[str, Any] | None, limit_s: float
    ) -> tuple[Envelope, bytes]:
        """Send one request and wait, at most `limit_s`, for its reply and the reply's binary tail. The reader
        delivers the reply, or ends the wait. A wait that ends early leaves its late reply to be skipped by
        the reader."""
        self._next_id += 1
        request_id = str(self._next_id)
        waiter: asyncio.Future[tuple[Envelope, bytes]] = asyncio.get_running_loop().create_future()
        self._waiting[request_id] = waiter
        try:
            envelope = Envelope(v=PROTOCOL_VERSION, id=request_id, type="req", method=method, params=params)
            await self._ws.send(encode_frame(envelope))
            return await asyncio.wait_for(waiter, limit_s)
        finally:
            self._waiting.pop(request_id, None)

    async def request(self, method: str, params: dict[str, Any] | None = None) -> Reply:
        async with self._lock:
            if self._broken:
                raise BackendError("the backend connection is closed")
            self.requests += 1
            # A CancelledError leaves the connection open: the request's reply arrives later, and the reader
            # skips it. Only a timeout, a broken socket or an out-of-turn reply closes the link.
            try:
                reply, tail = await self._call(method, params, self._timeout)
            except TimeoutError:
                await self.close()
                raise BackendError(
                    f"the backend did not answer {method} within {self._timeout:g} s"
                ) from None
            except BackendError:
                await self.close()
                raise
            except Exception as exc:
                await self.close()
                raise BackendError(f"the backend connection failed ({type(exc).__name__})") from None
            if self.app_ended:
                await self.close()  # the app's session is over: the next request starts a new connection
            if reply.type == "err":
                raise _error_of(reply)
            if reply.type != "res":
                raise BackendError(f"the backend sent an unexpected {reply.type} frame for {method}")
            return Reply(result=dict(reply.result or {}), blobs=tuple(reply.blobs), tail=tail)

    async def _read(self) -> None:
        """The connection's only reader. It ends with the connection, or with an out-of-turn reply; then every
        wait still open fails with the reason, and the link is broken."""
        failure: Exception = BackendError("the backend connection is closed")
        try:
            while True:
                problem = self._deliver(await self._ws.recv())
                if problem is not None:
                    failure = problem
                    break
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            failure = exc
        finally:
            self._broken = True
            # the type and the message only: never a frame, a param or the token
            log.debug("the backend link's reader ended: %s: %s", type(failure).__name__, failure)
            for waiter in list(self._waiting.values()):
                if not waiter.done():
                    waiter.set_exception(failure)

    def _deliver(self, frame: bytes) -> BackendError | None:
        """Route one frame. Returns the reason the connection must end, or None when it may go on."""
        reply, tail = decode_frame(bytes(frame))
        if reply.type == "evt":
            if reply.method == SESSION_ENDED_EVENT:
                self.app_ended = True
                ended = Envelope(
                    v=PROTOCOL_VERSION,
                    id="",
                    type="err",
                    error=ErrorInfo(str(ErrorCode.NO_SESSION), APP_ENDED_WAIT_MESSAGE),
                )
                for waiter in self._waiting.values():
                    if not waiter.done():
                        waiter.set_result((ended, b""))
            return None
        waiter = self._waiting.get(reply.id)
        if waiter is not None:
            if not waiter.done():
                waiter.set_result((reply, tail))
            return None
        if _was_sent(reply.id, self._next_id):
            log.debug("skipped a late reply to an earlier request")
            return None
        return BackendError("the backend answered a request out of turn")

    async def close(self) -> None:
        """Break the link: its reader is cancelled and ended, and the socket closed."""
        self._broken = True
        self._reader.cancel()
        await asyncio.wait({self._reader})
        with suppress(Exception):
            await self._ws.close()


def _error_of(envelope: Envelope) -> BackendError:
    if envelope.error is None:
        return BackendError(f"the backend refused {envelope.method or 'the request'}")
    code = str(envelope.error.code)
    return BackendError(f"{code}: {envelope.error.message}", code=code)


def _was_sent(reply_id: object, last_sent: int) -> bool:
    """Request ids count up from 1 on one connection, so a reply id up to the last one sent answers a request
    that was sent earlier."""
    try:
        return 1 <= int(str(reply_id)) <= last_sent
    except ValueError:
        return False


def discovery_records() -> list[discovery.DiscoveryRecord]:
    """The live discovery records, newest first. An unreadable runtime directory means none."""
    try:
        return discovery.live_records()
    except OSError as exc:
        log.warning(
            "the discovery records cannot be read (%s); no running backend is attachable", type(exc).__name__
        )
        return []


@dataclass
class SpawnedBackend:
    process: asyncio.subprocess.Process  # the launched process: on Windows a venv launcher, not the backend
    port: int
    token: str = field(repr=False)  # a secret: never in a repr, log line or traceback
    pid: int  # the backend's own pid, from its startup line
    drain: asyncio.Task


def _spawn_command() -> tuple[str, ...]:
    """The backend is told this process's pid, so it stops when this server is gone (`--exit-with-parent`).
    `-P` keeps the working directory off `sys.path`, so a file planted there cannot shadow a module."""
    return (
        sys.executable,
        "-P",
        "-m",
        "coypu_builder",
        "serve",
        "--port",
        "0",
        "--exit-with-parent",
        str(os.getpid()),
    )


def _parse_startup(line: bytes) -> tuple[int, str, int]:
    """The port and the token of the startup line. Its text is never part of an error: it holds the token."""
    try:
        data = json.loads(line.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise BackendError("the spawned backend printed no startup line") from None
    if not isinstance(data, dict) or not _is_int(data.get("port")) or not _is_int(data.get("pid")):
        raise BackendError("the spawned backend's startup line names no port or pid")
    token = data.get("token")
    if not isinstance(token, str) or not token:
        raise BackendError("the spawned backend's startup line carries no token")
    return data["port"], token, data["pid"]


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


async def _drain(stream: asyncio.StreamReader) -> None:
    while await stream.read(65536):
        pass


def _signal_group(pid: int, number: int) -> None:
    with suppress(ProcessLookupError, PermissionError):
        os.killpg(pid, number)


async def stop_tree(
    process: asyncio.subprocess.Process, grace_s: float, backend_pid: int | None = None
) -> None:
    """Stop a spawned backend and everything it started. The backend is asked first, so that it removes its
    discovery record; the tree is killed after `grace_s` if it has not exited. `backend_pid` is the backend's
    own pid from its startup line: it is stopped too when the launcher died alone, and after the launcher
    otherwise, unless it is the launched process itself."""
    if process.returncode is None:
        await _stop_launched(process, grace_s)
    if backend_pid is not None and backend_pid != process.pid:
        await _stop_pid(backend_pid, grace_s)


async def _stop_launched(process: asyncio.subprocess.Process, grace_s: float) -> None:
    if sys.platform == "win32":
        with suppress(OSError, ValueError):
            process.send_signal(signal.CTRL_BREAK_EVENT)
    else:
        _signal_group(process.pid, signal.SIGTERM)
    try:
        await asyncio.wait_for(process.wait(), grace_s)
        return
    except TimeoutError:
        pass
    if sys.platform == "win32":
        await asyncio.to_thread(
            subprocess.run,
            ["taskkill", "/F", "/T", "/PID", str(process.pid)],
            capture_output=True,
            check=False,
        )
    else:
        _signal_group(process.pid, signal.SIGKILL)
    await process.wait()


async def _stop_pid(pid: int, grace_s: float) -> None:
    """Stop a backend that is not the launched process. POSIX asks it first, then kills it after `grace_s`.
    Windows has no console signal for a lone process here, so the tree is killed."""
    if not discovery.pid_alive(pid):
        return
    if sys.platform == "win32":
        await asyncio.to_thread(
            subprocess.run, ["taskkill", "/F", "/T", "/PID", str(pid)], capture_output=True, check=False
        )
        return
    with suppress(ProcessLookupError, PermissionError):
        os.kill(pid, signal.SIGTERM)
    loop = asyncio.get_running_loop()
    deadline = loop.time() + grace_s
    while discovery.pid_alive(pid) and loop.time() < deadline:
        await asyncio.sleep(0.1)
    if discovery.pid_alive(pid):
        with suppress(ProcessLookupError, PermissionError):
            os.kill(pid, signal.SIGKILL)


async def spawn_backend(options: LinkOptions) -> SpawnedBackend:
    """Start `coypu-builder-backend serve` as a child. Its stdout is the protocol's startup line (T-126)."""
    kwargs: dict[str, Any] = {}
    if sys.platform == "win32":
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kwargs["start_new_session"] = True
    process = await asyncio.create_subprocess_exec(
        *_spawn_command(),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        **kwargs,
    )
    try:
        assert process.stdout is not None
        line = await asyncio.wait_for(process.stdout.readline(), options.startup_timeout_s)
        port, token, pid = _parse_startup(line)
    except TimeoutError:
        await stop_tree(process, options.stop_grace_s)
        raise BackendError("the spawned backend printed no startup line in time") from None
    except BaseException:
        await stop_tree(process, options.stop_grace_s)
        raise
    assert process.stdout is not None
    drain = asyncio.create_task(_drain(process.stdout))
    REDACTOR.add(token)
    log.info("spawned a backend (pid %d)", process.pid)
    return SpawnedBackend(process=process, port=port, token=token, pid=pid, drain=drain)


class BackendSession:
    """The server's one backend: attached or spawned, connected on first use and again after a break.
    It is the server's lifespan context, so `close` runs when the server stops."""

    def __init__(self, options: LinkOptions) -> None:
        self.options = options
        self.owner: str | None = None  # "attached" or "spawned" once connected
        self._link: BackendLink | None = None
        self._spawned: SpawnedBackend | None = None
        self._connect_lock = asyncio.Lock()
        self._connections = 0  # every connection is a new backend session, which starts empty
        self._notices: list[str] = []  # sentences the next tool result begins with, each given once
        self._fallback_said = False  # the fallback to a private session has been said once
        self._after_app_end = False  # the app closed its session, and the next connection is not a restart

    @property
    def joined(self) -> bool:
        """True while the live connection shares the app's session; false once the app has closed that session
        (round 3, item 2), so the next call is not refused as a joined one."""
        return (
            self._link is not None
            and not self._link.broken
            and self._link.joined
            and not self._link.app_ended
        )

    async def link(self) -> BackendLink:
        async with self._connect_lock:
            if self._link is not None and not self._link.broken:
                return self._link
            old, self._link = self._link, None
            if old is not None:
                await old.close()  # its reader ends with it: a reconnect never leaves the old one running
            link = await self._reconnect_spawned() or await self._connect()
            if self._after_app_end:
                self._notices.append(APP_ENDED_JOINED_NOTICE if link.joined else APP_ENDED_PRIVATE_NOTICE)
            elif self._connections:
                self._notices.append(JOINED_RESTART_NOTICE if link.joined else RESTART_NOTICE)
            self._after_app_end = False
            self._connections += 1
            self._link = link
            return link

    def take_notices(self) -> tuple[str, ...]:
        """The sentences the next tool result must begin with: a restart, the fallback to a private session,
        and the app's closing of its session. Each is returned once."""
        notices, self._notices = tuple(self._notices), []
        return notices

    def _app_ended(self) -> None:
        """The first call that finds the app's session closed says so. The notice about the next connection
        waits for its result, so it can say whether that connection joined or is private (round 3, item 3)."""
        if self._after_app_end:
            return
        self._after_app_end = True
        self._fallback_said = True  # the notice about the reconnect says the session is private, once
        self._notices.append(APP_CLOSED_NOTICE)

    async def _reconnect_spawned(self) -> BackendLink | None:
        """A spawned backend that is still running is reconnected to, never replaced by a second one."""
        spawned = self._spawned
        if spawned is None:
            return None
        if spawned.process.returncode is not None:
            await self._forget_spawned()
            return None
        try:
            return await BackendLink.open(
                spawned.port, spawned.token, request_timeout_s=self.options.request_timeout_s
            )
        except Exception as exc:
            log.warning("the spawned backend does not answer (%s); starting another", type(exc).__name__)
            await self._forget_spawned()
            return None

    async def request(self, method: str, params: dict[str, Any] | None = None) -> Reply:
        link = await self.link()
        try:
            return await link.request(method, params)
        finally:
            if link.app_ended:
                self._app_ended()

    def spawned_pid(self) -> int | None:
        return self._spawned.pid if self._spawned is not None else None

    async def _connect(self) -> BackendLink:
        mode = self.options.mode
        if mode is not Mode.SPAWN:
            link = await self._attach()
            if link is not None:
                return link
            if mode is Mode.ATTACH:
                raise BackendError(
                    "no running backend answers a discovery record; start the app, or run without --attach"
                )
        return await self._spawn()

    async def _attach(self) -> BackendLink | None:
        for record in discovery_records():
            REDACTOR.add(record.token)
            try:
                link = await self._open_attached(record.port, record.token)
            except Exception as exc:
                log.info("a discovery record does not answer (%s)", type(exc).__name__)
                continue
            self.owner = "attached"
            log.info("attached to a running backend (pid %d)", record.pid)
            return link
        return None

    async def _open_attached(self, port: int, token: str) -> BackendLink:
        """The attached backend's session, joined to the app's under the server's scope. With no app session
        to join, the connection is a private session on the same backend, and the first result says so."""
        timeout = self.options.request_timeout_s
        try:
            return await BackendLink.open(
                port, token, request_timeout_s=timeout, join=True, scope=self.options.scope
            )
        except BackendError as exc:
            if exc.code != ErrorCode.NOT_FOUND.value:
                raise
        link = await BackendLink.open(port, token, request_timeout_s=timeout)
        if not self._fallback_said:
            self._fallback_said = True
            self._notices.append(FALLBACK_NOTICE)
        return link

    async def _spawn(self) -> BackendLink:
        spawned = await spawn_backend(self.options)
        try:
            link = await BackendLink.open(
                spawned.port, spawned.token, request_timeout_s=self.options.request_timeout_s
            )
        except BaseException:
            await stop_tree(spawned.process, self.options.stop_grace_s, spawned.pid)
            spawned.drain.cancel()
            raise
        self._spawned = spawned
        self.owner = "spawned"
        return link

    async def _forget_spawned(self) -> None:
        spawned, self._spawned = self._spawned, None
        if spawned is not None:
            spawned.drain.cancel()
            await stop_tree(spawned.process, self.options.stop_grace_s, spawned.pid)

    async def close(self) -> None:
        link, self._link = self._link, None
        if link is not None:
            await link.close()
        await self._forget_spawned()


def attachable() -> bool:
    return bool(discovery_records())
