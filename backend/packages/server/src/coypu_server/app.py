"""Localhost WebSocket IPC server (ADR 0003): envelopes dispatched by method, one `Session` per app
connection.

A connection may join the app's session under a scope (T-146, Part C): it then shares the app's project, store
and caches, and its state changes wait in the one write order of that session.
"""

from __future__ import annotations

import asyncio
import functools
import importlib
import inspect
import itertools
import logging
import uuid
from contextlib import suppress
from typing import Any

import msgspec
from websockets.asyncio.server import Server, ServerConnection
from websockets.asyncio.server import serve as ws_serve
from websockets.exceptions import ConnectionClosed

from coypu_document import recovery
from coypu_document import store as project_store
from coypu_kernel import ids
from coypu_kernel.cancel import Cancelled, CancelToken, DeadlineExceeded
from coypu_kernel.messages import keyed
from coypu_protocol import PROTOCOL_VERSION
from coypu_protocol.codec import decode_frame, encode_frame, pack_blobs
from coypu_protocol.messages import (
    JOB_METHODS,
    METHODS,
    DocumentChangedEvent,
    Envelope,
    ErrorCode,
    ErrorInfo,
    JobCancelParams,
    JobCancelResult,
    JobId,
    JobProgressEvent,
    MessageRef,
    MethodSpec,
    ProjectStateEvent,
    SessionEndedEvent,
    SpanDTO,
    VariantChangedEvent,
)
from coypu_protocol.messages_references import ReferenceChangedEvent
from coypu_server import commands, features, plain_messages, profiling, reference_state
from coypu_server.handlers import (
    DISPATCH,
    ProtocolError,
    abandon_capture,
    accept_capture_part,
    capture_awaits,
    check_session_token,
    content_snapshot,
    fail_capture,
    keep_and_release,
    mark_dirty,
    mark_dirty_after_failure,
    parse_session_hello,
    project_state_event,
    project_state_key,
    read_capture_part,
    read_only_refusal,
    release_project,
    session_hello_result,
    settle_working,
)
from coypu_server.id_scope import scope_params
from coypu_server.message_keys import MESSAGES as SERVER_MESSAGES
from coypu_server.message_keys import refusal
from coypu_server.session import (
    MAX_EXECUTING,
    Connection,
    Job,
    Session,
    SessionHub,
    reset_current_job,
    set_current_job,
)

log = logging.getLogger(__name__)

METHOD_SPECS = {spec.name: spec for spec in METHODS}
MUTATES = {spec.name: spec.mutates for spec in METHODS}
features.check_disjoint(DISPATCH, features.FEATURE_HANDLERS)  # a method is in one table only (T-208, Part C)
_FEATURE_FUNCTIONS: dict[str, Any] = {}  # method -> the handler a feature module gave, once imported
MAX_PENDING = 64  # coroutine requests of one connection waiting for an execution slot; more is E_BUSY
JOINED_SEND_QUEUE = 64  # frames a joined connection may hold for its socket; more closes it (item 3)
SEND_HIGH_WATER = 256  # an unbounded connection's reader waits while its outbox holds this many frames
SEND_LOW_WATER = 64  # the writer releases that reader once the outbox holds fewer than this
OVERFLOW_CLOSE_CODE = 1013  # "try again later": the connection did not keep up with the events of the session
WRITER_FAILED_CLOSE_CODE = 1011  # "internal error": a frame could not be sent, so the connection is closed
SESSION_ENDED_REASON = "app_closed"
SESSION_ENDED_MESSAGE = "the app closed its project session"


def _handler_of(method: str) -> Any:
    """The handler of `method` (T-208, Part C): from `DISPATCH`, else from its feature module, imported on the
    method's first call. None when no table names the method."""
    handler = DISPATCH.get(method)
    if handler is not None:
        return handler
    cached = _FEATURE_FUNCTIONS.get(method)
    if cached is not None:
        return cached
    entry = features.FEATURE_HANDLERS.get(method)
    if entry is None:
        return None
    handler = getattr(importlib.import_module(entry.module), entry.function)
    _FEATURE_FUNCTIONS[method] = handler
    return handler


def _history_cursor(session: Session) -> int:
    """The history position a method runs at: its seeded ids are keyed by it (ADR 0028 §3)."""
    return 0 if session.project is None else session.project.history_cursor


def _error_frame(
    request_id: str,
    method: str,
    code: ErrorCode,
    message: str,
    key: str = "",
    args: dict[str, str | int | float] | None = None,
    refs: list[MessageRef] | None = None,
) -> bytes:
    if not key:
        key, args = plain_messages.recognised(message)
    error = ErrorInfo(code, message, key, {} if args is None else args, [] if refs is None else refs)
    envelope = Envelope(v=PROTOCOL_VERSION, id=request_id, type="err", method=method, error=error)
    return encode_frame(envelope)


def _refusal_frame(request_id: str, method: str, exc: ProtocolError) -> bytes:
    return _error_frame(request_id, method, exc.code, exc.message, exc.key, exc.message_args, exc.refs)


async def _dispatch(
    session: Session, envelope: Envelope, origin: str = "app", job: Job | None = None
) -> bytes:
    """One request to one reply frame. `origin` is who sent it, `"mcp"` or `"app"`: the journal records it
    (T-166 B1). The request's task holds it for its whole run. `job` is the request's job (T-163 Part B): it
    is the current job, and its token is the parent of the token of every parse and fetch the request runs,
    in this task and in the worker threads it starts."""
    from coypu_io_gis import jobs as parse_jobs  # deferred: numpy costs about a second at start-up (ADR 0012)

    token = commands.REQUEST_ORIGIN.set(origin)
    current = set_current_job(job)
    try:
        with parse_jobs.job_scope(None if job is None else job.token):
            profile = profiling.begin(envelope.method)  # off unless COYPU_PROFILE_DIR is set (T-208, Part A)
            try:
                return await _handle(session, envelope, job)
            finally:
                profiling.end(profile)
    finally:
        reset_current_job(current)
        commands.REQUEST_ORIGIN.reset(token)


CANCELLED_KEY = "job.cancelled"  # the message key of `E_CANCELLED` (ADR 0019); its args name the method
DEADLINE_KEY = "job.deadline"  # the message key of `E_DEADLINE`


def _cancel_cause(exc: BaseException) -> Cancelled | None:
    """The `Cancelled` (a `DeadlineExceeded` included) that caused `exc`, through its causes and contexts: a
    reader's refusal of an expired deadline keeps it as its context, and a reader's failure wraps a cancel as
    its cause."""
    seen: set[int] = set()
    pending: list[BaseException | None] = [exc]
    while pending:
        current = pending.pop()
        if current is None or id(current) in seen:
            continue
        seen.add(id(current))
        if isinstance(current, Cancelled):
            return current
        pending.extend((current.__context__, current.__cause__))
    return None


def _job_refusal(exc: BaseException, method: str, job: Job | None) -> ProtocolError | None:
    """The `E_CANCELLED` or `E_DEADLINE` refusal of a job whose failure a cancel or a deadline caused (T-163
    Part B), with the sentence; None for any other failure, and for a method that is not a job. A job whose
    own token was cancelled fails with `E_CANCELLED` whatever it raised: a child ended by the cancel may fail
    on its pipe before the cancel is seen."""
    if method not in JOB_METHODS:
        return None
    args: dict[str, str | int | float] = {"method": method}
    if job is not None and job.token.cancelled:
        try:
            job.token.check()
        except Cancelled as own:  # the job's own sentence: it names the method
            return ProtocolError(ErrorCode.CANCELLED, str(own), key=CANCELLED_KEY, args=args)
    cause = _cancel_cause(exc)
    if cause is None:
        return None
    if isinstance(cause, DeadlineExceeded):
        # the refusal's own sentence when it is one: it may say more than the token, which file and why
        sentence = exc.message if isinstance(exc, ProtocolError) else str(exc)
        return ProtocolError(ErrorCode.DEADLINE, sentence or str(cause), key=DEADLINE_KEY, args=args)
    return ProtocolError(ErrorCode.CANCELLED, str(cause), key=CANCELLED_KEY, args=args)


def _another_project_open() -> ProtocolError:
    return refusal(ErrorCode.NO_PROJECT, keyed(SERVER_MESSAGES, "project.another_open"))


async def _handle(session: Session, envelope: Envelope, job: Job | None = None) -> bytes:
    """The body of `_dispatch`. A handler's own refusals are `ProtocolError`s; anything else it raises becomes
    `E_INTERNAL` for this request id and is logged (type and message, never the params, which can hold a
    session token), so the connection stays up and the client is not left to time out. A job's failure that a
    cancel or a deadline caused is `E_CANCELLED` or `E_DEADLINE` (T-163 Part B), and a job's reply carries
    the document revision it started from (ADR 0013 §5)."""
    handler = _handler_of(envelope.method)
    if handler is None:
        return _error_frame(
            envelope.id, envelope.method, ErrorCode.UNKNOWN_METHOD, f"unknown method '{envelope.method}'"
        )
    mutates = MUTATES.get(envelope.method, False)
    before = content_snapshot(session) if mutates else None
    started = session.project.revision if session.project is not None else 0
    recorded = False  # the success path has handled the change (its entry, or the failure of its write)
    try:
        if job is not None:
            job.token.check()  # cancelled while it waited for its turn: it starts nothing
        if mutates and envelope.method not in REPLACING_METHODS and session.project is not None:
            if envelope.project not in ("", session.project.project_id):  # another connection opened this one
                raise _another_project_open()
            await settle_working(session, session.project)  # a stale copy is written from memory first
        scoped = scope_params(envelope.method, envelope.params)  # the params the journal keeps (T-231 B)
        with ids.method_scope(_history_cursor(session), envelope.method, scoped):
            outcome = handler(session, envelope.params)
            if inspect.isawaitable(outcome):
                outcome = await outcome
        result, blobs = outcome
        if envelope.method in JOB_METHODS:
            result = {**result, "started_revision": started}
        if mutates:
            failure = await mark_dirty(session, envelope.method)
            recorded = True
            if failure is not None:
                raise ProtocolError(ErrorCode.INTERNAL, failure)
        refs, tail = pack_blobs(blobs)
        response = Envelope(
            v=PROTOCOL_VERSION, id=envelope.id, type="res", method=envelope.method, result=result, blobs=refs
        )
        frame = encode_frame(response, tail)
        if mutates:
            session.revision += 1  # F70: only a completed change counts; a failed one raises nothing
        return frame
    except ProtocolError as exc:
        # a partial change still counts (T-145)
        if await mark_dirty_after_failure(session, envelope.method, before, recorded):
            session.revision += 1  # F70: and so does its announcement, to the other members
        return _refusal_frame(envelope.id, envelope.method, _job_refusal(exc, envelope.method, job) or exc)
    except Exception as exc:
        if await mark_dirty_after_failure(session, envelope.method, before, recorded):
            session.revision += 1
        refusal = _job_refusal(exc, envelope.method, job)
        if refusal is not None:
            return _refusal_frame(envelope.id, envelope.method, refusal)
        log.error(
            "handler %s failed: %s: %s", envelope.method, type(exc).__name__, exc, exc_info=exc.__traceback__
        )
        return _error_frame(envelope.id, envelope.method, ErrorCode.INTERNAL, f"{type(exc).__name__}: {exc}")


def _event_frame(event: ProjectStateEvent) -> bytes:
    return _named_event_frame("project.state", event)


def _named_event_frame(method: str, payload: msgspec.Struct) -> bytes:
    envelope = Envelope(
        v=PROTOCOL_VERSION, id="", type="evt", method=method, result=msgspec.to_builtins(payload)
    )
    return encode_frame(envelope)


def _send(conn: Connection, frame: bytes) -> None:
    """Queue one frame for the connection's writer, which sends the queue in order. It never waits: a joined
    connection whose queue is full is closed instead (T-146, Part C, item 3). A closed or overflowed
    connection takes nothing: the reply of a write that ran on past its connection is dropped, and so is a
    frame for a connection whose writer has ended (round 3, item 1)."""
    if conn.overflowed or conn.closed or (conn.writer is not None and conn.writer.done()):
        return
    if conn.send_limit is not None and conn.outbox.qsize() >= conn.send_limit:
        _overflow(conn)
        return
    conn.outbox.put_nowait(frame)


def _overflow(conn: Connection) -> None:
    """A joined connection stopped reading: it leaves the session, its reads and its queued writes are
    cancelled, and it is closed with 1013. A write that has started runs to its end (`_respond`). The log line
    names no token and no frame."""
    conn.overflowed = True
    conn.session.members.discard(conn)
    for task in list(conn.running):
        if task not in conn.started_writes:
            task.cancel()
    log.warning(
        "a joined connection stopped reading: %d frames waited for it, so it is closed with %d",
        JOINED_SEND_QUEUE,
        OVERFLOW_CLOSE_CODE,
    )
    conn.closing = asyncio.ensure_future(
        conn.ws.close(code=OVERFLOW_CLOSE_CODE, reason="outgoing queue full")
    )


async def _write_frames(conn: Connection) -> None:
    """The connection's writer: it sends the frames of `outbox` one at a time, in order, and ends with the
    socket. It releases a reader that waits for room (`_pause_reads`) once the outbox is below
    `SEND_LOW_WATER`, and when it ends. A writer that fails for another reason marks the connection closed
    and closes the socket with `WRITER_FAILED_CLOSE_CODE`, so the reader ends too (T-146, Part C, round 3)."""
    try:
        while True:
            frame = await conn.outbox.get()
            await conn.ws.send(frame)
            if conn.outbox.qsize() < SEND_LOW_WATER:
                conn.drained.set()
    except ConnectionClosed:
        return
    except Exception as exc:
        conn.closed = True
        log.warning("sending a frame to a connection failed: %s: %s", type(exc).__name__, exc)
        with suppress(Exception):
            await conn.ws.close(code=WRITER_FAILED_CLOSE_CODE)
    finally:
        conn.drained.set()


async def _pause_reads(conn: Connection) -> None:
    """Waits while an unbounded connection's outbox holds `SEND_HIGH_WATER` frames, so a client that does not
    read stops the backend from reading its requests (T-146, Part C, item 2). Only the reader of this
    connection waits. The wait ends when the writer has drained the outbox, or when the writer has ended."""
    while (
        conn.send_limit is None
        and conn.outbox.qsize() >= SEND_HIGH_WATER
        and conn.writer is not None
        and not conn.writer.done()
    ):
        conn.drained.clear()
        await conn.drained.wait()


def _announce_change(session: Session, requester: Connection) -> None:
    """Queue the `project.state` event of a change that `requester` made (F70): `by_you` is true in its copy
    and false in the copy of every other member of the session. Each copy is one frame, queued like any other.
    A connection that has closed is no longer a member."""
    project = session.project
    own = _event_frame(
        project_state_event(project, session_revision=session.revision, epoch=session.epoch, by_you=True)
    )
    others = _event_frame(
        project_state_event(project, session_revision=session.revision, epoch=session.epoch, by_you=False)
    )
    for member in list(session.members):
        _send(member, own if member is requester else others)


def _announce_document(
    session: Session, change: commands.DocumentChange, requester: Connection | None
) -> None:
    """Queue the `document.changed` event of a change to the document, to every member of the session (T-166
    B1). `own` is true in the copy of `requester`, whose request made the change, and false in the others."""
    for member in list(session.members):
        frame = _named_event_frame(
            "document.changed",
            DocumentChangedEvent(
                revision=change.revision,
                added=change.added,
                changed=change.changed,
                removed=change.removed,
                sources=change.sources,
                spans=tuple(
                    SpanDTO(
                        alignment_id=span.alignment_id,
                        before_start=span.before[0],
                        before_end=span.before[1],
                        after_start=span.after[0],
                        after_end=span.after[1],
                        delta=span.delta,
                    )
                    for span in change.spans
                ),
                full=change.full,
                own=member is requester,
            ),
        )
        _send(member, frame)


def _announce_variant(session: Session, variant_id: str) -> None:
    """Queue `session.variant_changed` to every member of the session (T-167). It is not a document change,
    so no `document.changed` goes with it."""
    frame = _named_event_frame("session.variant_changed", VariantChangedEvent(variant_id=variant_id))
    for member in list(session.members):
        _send(member, frame)


def _announce_checks(session: Session, event: msgspec.Struct) -> None:
    """Queue `checks.updated` to every member of the session when a full check run finishes (T-189)."""
    frame = _named_event_frame("checks.updated", event)
    for member in list(session.members):
        _send(member, frame)


def announce_references(session: Session, source_ids: tuple[str, ...]) -> None:
    """Queue `reference.changed` to every member of the session (T-312)."""
    frame = _named_event_frame("reference.changed", ReferenceChangedEvent(source_ids=source_ids))
    for member in list(session.members):
        _send(member, frame)


def _announce_quantities(session: Session, event: msgspec.Struct) -> None:
    """Queue `quantities.updated` to every member of the session when a quantity run finishes (T-211 B)."""
    frame = _named_event_frame("quantities.updated", event)
    for member in list(session.members):
        _send(member, frame)


UNSAVED_WORK_MESSAGE = "the app's project has unsaved changes; save it in the app, then ask again"
# a joined connection may not discard unsaved work
REPLACING_METHODS = frozenset({"project.open", "project.new", "recovery.open"})


APP_ONLY = frozenset({"project.close", "recovery.list", "recovery.open", "recovery.delete"})
"""Every connection but the app's own is refused these (T-326): the copies are the user's, and only the app
ends its project."""


def _refused_for_unsaved_work(conn: Connection, session: Session, method: str) -> bool:
    """A joined connection's `project.open` or `project.new` is refused while the project is dirty (F70): only
    the app's own connection may replace unsaved work, after its prompt."""
    project = session.project
    if not conn.join or method not in REPLACING_METHODS or project is None:
        return False
    return project.dirty


_UNNAMED_JOBS = itertools.count(1)
UNNAMED_JOB_PREFIX = "#"  # outside the job-id alphabet, so `job.cancel` can never name such a job


def _open_job(
    conn: Connection, session: Session, envelope: Envelope, *, progress: bool = True
) -> tuple[Job | None, bytes | None]:
    """Registers the job of a request to a job method (T-163 Part B): under its `job_id`, or under an id the
    client cannot name when it gave none, so that closing the connection still stops it. Returns the job, or
    the frame of the refusal of a malformed or repeated `job_id`. Any other method has no job."""
    if envelope.method not in JOB_METHODS:
        return None, None
    raw = envelope.params.get("job_id") if isinstance(envelope.params, dict) else None
    if raw is None:
        job_id = f"{UNNAMED_JOB_PREFIX}{next(_UNNAMED_JOBS)}"
    else:
        try:
            job_id = msgspec.convert(raw, JobId)
        except msgspec.ValidationError as exc:
            message = f"job_id: {exc}"
            return None, _error_frame(envelope.id, envelope.method, ErrorCode.BAD_PARAMS, message)
    named = not job_id.startswith(UNNAMED_JOB_PREFIX)
    job = Job(
        job_id=job_id,
        owner=conn,
        method=envelope.method,
        token=CancelToken(label=envelope.method),
        notify=_progress_sender(conn, job_id) if named and progress else None,
    )
    if not session.jobs.open(job):
        message = f"a request of this connection already runs under the job_id '{job_id}'"
        return None, _error_frame(envelope.id, envelope.method, ErrorCode.BAD_PARAMS, message)
    return job, None


def _progress_sender(conn: Connection, job_id: str):
    """How a job sends its `job.progress` (T-163 Part B): from any thread, the frame is queued for the
    connection on the event loop. A loop that has closed takes nothing."""
    loop = asyncio.get_running_loop()

    def notify(phase: str, done: int, total: int | None) -> None:
        event = JobProgressEvent(job_id=job_id, phase=phase, done=int(done), total=total)
        frame = _named_event_frame("job.progress", event)
        with suppress(RuntimeError):
            loop.call_soon_threadsafe(_send, conn, frame)

    return notify


def _job_cancel_reply(conn: Connection, envelope: Envelope) -> bytes:
    """The answer to `job.cancel` (T-163 Part B), given at once in the read loop: never ordered behind the
    request it cancels. Only the connection that sent a request can cancel it."""
    if not conn.session.hello_received:
        return _error_frame(
            envelope.id, envelope.method, ErrorCode.NO_SESSION, "session.hello must be sent first"
        )
    try:
        req = msgspec.convert(envelope.params or {}, JobCancelParams)
    except msgspec.ValidationError as exc:
        return _error_frame(envelope.id, envelope.method, ErrorCode.BAD_PARAMS, str(exc))
    result = JobCancelResult(cancelled=conn.session.jobs.cancel(conn, req.job_id))
    return encode_frame(
        Envelope(
            v=PROTOCOL_VERSION,
            id=envelope.id,
            type="res",
            method=envelope.method,
            result=msgspec.to_builtins(result),
        )
    )


async def _reply(conn: Connection, session: Session, envelope: Envelope, job: Job | None = None) -> None:
    """One request's reply. `job` is the job `_route` registered for it; a request to a job method that comes
    without one (a caller that does not route, such as a test's dispatcher) registers its own here, for its
    run, and sends no progress: such a caller reads its reply as the first frame. `job.cancel` is answered
    here as the read loop answers it."""
    if envelope.method == "job.cancel":
        _send(conn, _job_cancel_reply(conn, envelope))
        return
    if job is None and envelope.method in JOB_METHODS:
        job, refusal = _open_job(conn, session, envelope, progress=False)
        if refusal is not None:
            _send(conn, refusal)
            return
        try:
            await _reply_as(conn, session, envelope, job)
        finally:
            session.jobs.close(job)
        return
    await _reply_as(conn, session, envelope, job)


async def _reply_as(conn: Connection, session: Session, envelope: Envelope, job: Job | None) -> None:
    """The body of `_reply`.
    The refusal of `_refused_for_unsaved_work` is decided here, after the request's wait in the write order
    and before `_dispatch`. Nothing awaits between the check and the dispatch. A write ahead of this one has
    replied already, since its `finished` future is set after its `_reply`, so no change lands in between. A
    refused request runs no handler: no revision, no dirty mark and no `project.state`.
    A request that changes state is followed by a `project.state` event, to every connection of the session,
    when its completed change or the project's identity, name, path or dirty flag moved (ADR 0003, T-145,
    F70)."""
    if _refused_for_unsaved_work(conn, session, envelope.method):
        _send(conn, _error_frame(envelope.id, envelope.method, ErrorCode.BUSY, UNSAVED_WORK_MESSAGE))
        return
    # the read-only check is repeated here, after the write order, as the unsaved-work check is: a write that
    # was pipelined behind an open of a locked file must not change the project (T-166 B1)
    locked = read_only_refusal(session, envelope.method, MUTATES.get(envelope.method, False), envelope.params)
    if locked is not None:
        _send(conn, _error_frame(envelope.id, envelope.method, locked.code, locked.message))
        return
    before = project_state_key(session)
    _send(conn, await _dispatch(session, envelope, origin=_origin_of(conn), job=job))
    change = session.pending_change
    session.pending_change = None
    if change is not None:
        _announce_document(session, change, conn)
    variant = session.pending_variant
    session.pending_variant = None
    if variant is not None:
        _announce_variant(session, variant)
    checks = session.pending_checks
    session.pending_checks = None
    if checks is not None:
        _announce_checks(session, checks)
    quantities = session.pending_quantities
    session.pending_quantities = None
    if quantities is not None:
        _announce_quantities(session, quantities)
    if session.pending_references:
        announce_references(session, session.pending_references)
        session.pending_references = ()
    if session.pending_reference_check:
        session.pending_reference_check = False
        reference_state.start_after_open(session)
    if MUTATES.get(envelope.method) and project_state_key(session) != before and session.project is not None:
        _announce_change(session, conn)
    session.checkpoint.replied(session)  # the working copy's checkpoint waits for an idle moment (T-271)


def _set_done(future: asyncio.Future) -> None:
    if not future.done():
        future.set_result(None)


def _finish_after(finished: asyncio.Future, after: asyncio.Future | None) -> None:
    """Set `finished` once the request this one waits for (`after`) has finished too. A request that was
    cancelled while it waited hands its place in the write order to the next one only then (T-146, Part C,
    item 1)."""
    if finished.done():
        return
    if after is None or after.done():
        finished.set_result(None)
    else:
        after.add_done_callback(lambda _done: _set_done(finished))


async def _respond(
    conn: Connection,
    session: Session,
    envelope: Envelope,
    after: asyncio.Future | None,
    finished: asyncio.Future | None,
    job: Job | None = None,
) -> None:
    """One request as a task: wait for the barrier it is ordered after (if still pending), run, and, if it
    changes state, release the barrier it stands for once that one is released too. Past its wait, a write is
    *started*: a joined connection's close does not cancel it (`_close`). Its job, registered on arrival so
    that a cancel during the wait is seen, ends with the task (T-163 Part B)."""
    try:
        if after is not None:
            # shielded: cancelling this request must not cancel the barrier it waits for, which other requests
            # wait for too (a task cancels the future it awaits)
            await asyncio.shield(after)
        if finished is not None:
            conn.started_writes.add(asyncio.current_task())
        await _reply(conn, session, envelope, job)
    finally:
        if job is not None:
            session.jobs.close(job)
        if finished is not None:
            _finish_after(finished, after)


def _hello(conn: Connection, hub: SessionHub, envelope: Envelope) -> bytes:
    """The connection's hello, answered at once. It reads no project, so it never waits behind a write."""
    try:
        result = _bind_hello(conn, hub, envelope.params)
    except ProtocolError as exc:
        return _error_frame(envelope.id, envelope.method, exc.code, exc.message)
    return encode_frame(
        Envelope(v=PROTOCOL_VERSION, id=envelope.id, type="res", method=envelope.method, result=result)
    )


MCP_CLIENT_NAME = "coypu-builder-mcp"  # the MCP server's hello name (coypu_mcp.link.CLIENT_NAME)


def _origin_of(conn: Connection) -> str:
    """The origin the journal records for a request of this connection (T-166 B1): `mcp` for the MCP
    server."""
    return "mcp" if conn.client == MCP_CLIENT_NAME else "app"


def _bind_hello(conn: Connection, hub: SessionHub, params: dict | None) -> dict:
    """Bind the connection to its session: its own, the app's (`join: "app"`), or its own as the app (`role:
    "app"`). The hello's params are validated first (`E_BAD_PARAMS`), then the token (`E_UNAUTHORIZED`), then
    the connection's and the app's state."""
    req = parse_session_hello(params)
    check_session_token(conn.session.expected_token, req.token)
    if conn.hello_done:
        if conn.session.ended:
            raise ProtocolError(ErrorCode.NO_SESSION, SESSION_ENDED_MESSAGE)
        if (conn.role, conn.join, conn.scope) != (req.role, req.join, req.scope):
            raise ProtocolError(
                ErrorCode.BAD_PARAMS, "this connection said hello already, with another role, join or scope"
            )
        return session_hello_result(conn.session, req)
    if req.join == "app":
        target = hub.app_session()
        if target is None:
            raise ProtocolError(ErrorCode.NOT_FOUND, "no app session to join")
    else:
        if req.role == "app" and hub.app is not None:
            raise ProtocolError(ErrorCode.BAD_PARAMS, "another connection already holds the app role")
        target = conn.session
    result = session_hello_result(target, req)
    conn.session = target
    conn.hello_done = True
    conn.client = req.client
    conn.role = req.role
    conn.join = req.join
    conn.scope = req.scope
    conn.send_limit = JOINED_SEND_QUEUE if req.join == "app" else None
    target.members.add(conn)
    if req.role == "app":
        hub.app = conn
        target.app_send = functools.partial(_send, conn)  # the app is asked for its view (T-146, Part B)
    return result


CAPTURE_PART_DTYPE = "<u1"


def _capture_part_reply(conn: Connection, hub: SessionHub, envelope: Envelope, tail: bytes) -> bytes:
    """The answer to `view.capture_result` (T-146, Part B). It is answered at once, like `session.hello` and
    `session.ping`: it is never ordered behind the app's own running work, or the capture would wait out its
    timeout. Only the app connection may send it. A refusal of a part whose `request_id` names the pending
    capture ends that capture with the same code and message; an unknown or expired id is refused alone."""
    if hub.app is not conn:
        return _error_frame(
            envelope.id, envelope.method, ErrorCode.FORBIDDEN, "only the app connection may answer a capture"
        )
    request_id = envelope.params.get("request_id", "") if isinstance(envelope.params, dict) else ""
    if not isinstance(request_id, str) or not capture_awaits(conn.session, request_id):
        return _error_frame(
            envelope.id, envelope.method, ErrorCode.NOT_FOUND, "no capture waits for this request_id"
        )
    try:
        req = read_capture_part(envelope.params)
        chunk = None if req.failure else _png_blob(envelope, tail)
        accept_capture_part(conn.session, req, chunk)
    except ProtocolError as exc:
        fail_capture(conn.session, request_id, exc)
        return _error_frame(envelope.id, envelope.method, exc.code, exc.message)
    return encode_frame(
        Envelope(v=PROTOCOL_VERSION, id=envelope.id, type="res", method=envelope.method, result={})
    )


def _png_blob(envelope: Envelope, tail: bytes) -> bytes:
    """The one blob of a capture or snapshot part: `png`, of bytes, lying inside the frame."""
    ref = next((ref for ref in envelope.blobs if ref.name == "png"), None)
    if ref is None or ref.dtype != CAPTURE_PART_DTYPE or len(ref.shape) != 1:
        raise ProtocolError(ErrorCode.BAD_PARAMS, f"{envelope.method} needs one png blob of bytes")
    if ref.offset < 0 or ref.length < 0 or ref.offset + ref.length > len(tail):
        raise ProtocolError(ErrorCode.BAD_PARAMS, "the png blob lies outside the frame")
    return bytes(tail[ref.offset : ref.offset + ref.length])


def _with_png_part(envelope: Envelope, tail: bytes) -> Envelope:
    """A `review.attach_snapshot` request with its part's blob `png` put into its params (T-229 A): the
    handler takes the bytes as a param, as the blob is only read here."""
    params = dict(envelope.params) if isinstance(envelope.params, dict) else {}
    params["png"] = _png_blob(envelope, tail)
    return msgspec.structs.replace(envelope, params=params)


async def _route(conn: Connection, envelope: Envelope, handler) -> None:
    """Order one request. A state change waits for the session's last state change, whichever connection sent
    it; any other request waits for this connection's last state change, so a connection still reads its own
    writes (F35). Requests with nothing to wait for run at once, or as tasks when their handler is a
    coroutine. The session and the scope are those of the connection at arrival."""
    session = conn.session
    mutates = MUTATES[envelope.method]
    is_coroutine = inspect.iscoroutinefunction(handler)
    pending = session.write_tail if mutates else conn.barrier
    after = pending if pending is not None and not pending.done() else None
    if after is None and not is_coroutine:
        await _reply(conn, session, envelope)
        return
    if is_coroutine and len(conn.coroutine_requests) >= MAX_EXECUTING + MAX_PENDING:
        _send(
            conn,
            _error_frame(
                envelope.id,
                envelope.method,
                ErrorCode.BUSY,
                f"{len(conn.coroutine_requests)} long requests are already running or waiting here",
            ),
        )
        return
    # the job is registered on arrival, so a `job.cancel` sent while the request waits for its turn reaches it
    job, refusal = _open_job(conn, session, envelope)
    if refusal is not None:
        _send(conn, refusal)
        return
    loop = asyncio.get_running_loop()
    finished = loop.create_future() if mutates else None
    task = asyncio.Task(_respond(conn, session, envelope, after, finished, job), loop=loop, eager_start=True)
    conn.running.add(task)
    conn.in_flight[task] = envelope
    task.add_done_callback(conn.running.discard)
    task.add_done_callback(conn.started_writes.discard)
    task.add_done_callback(lambda done: conn.in_flight.pop(done, None))
    if is_coroutine:
        conn.coroutine_requests.add(task)
        task.add_done_callback(conn.coroutine_requests.discard)
    if finished is not None:
        session.write_tail = finished
        conn.barrier = finished


def _end_session(session: Session) -> None:
    """The app connection closed, so its session ends. Each joined connection gets `session.ended`, then an
    `E_NO_SESSION` answer under the id of each of its requests still in flight, whose handler is cancelled.
    Then the joined connections are refused from then on, and the project's pins and store are released.
    Everything here is queued or cancelled, never awaited."""
    ended = _named_event_frame("session.ended", SessionEndedEvent(reason=SESSION_ENDED_REASON))
    session.jobs.cancel_all()  # their threads and children stop too, not only their tasks (T-163 Part B)
    session.app_send = None
    abandon_capture(session, SESSION_ENDED_MESSAGE)
    for member in list(session.members):
        _send(member, ended)
        for task, envelope in list(member.in_flight.items()):
            if task.done():
                continue
            _send(
                member,
                _error_frame(envelope.id, envelope.method, ErrorCode.NO_SESSION, SESSION_ENDED_MESSAGE),
            )
            task.cancel()
    session.ended = True
    session.checkpoint.stop()
    keep_and_release(session.project)  # unsaved work becomes a recovery copy (T-326)
    session.project = None  # the project's caches go with it; a joined connection can no longer reach them


async def _close(conn: Connection, hub: SessionHub) -> None:
    """A connection that closes stops its own requests and waits for them to end. The app's closing ends its
    session. A joined connection leaves the session running. Its writes that have started run to their
    end, and this waits for them; their replies are dropped (T-146, Part C, round 2). A private connection's
    project is released. Every job of the connection is cancelled first, so its reader threads and child
    processes stop within a second, not only its tasks (T-163 Part B)."""
    conn.closed = True
    conn.session.jobs.cancel_owner(conn)
    tasks = list(conn.running)
    for task in tasks:
        if not (conn.join and task in conn.started_writes):
            task.cancel()
    session = conn.session
    session.members.discard(conn)
    if not conn.join:
        if conn.role == "app" and hub.app is conn:
            hub.app = None
            _end_session(session)
        elif not conn.role:
            session.checkpoint.stop()
            release_project(session.project)
    if tasks:
        await asyncio.wait(tasks)


async def _stop_writer(conn: Connection) -> None:
    """The writer ends with its connection: cancelled, and waited for, so no task of it is left pending."""
    if conn.writer is not None:
        conn.writer.cancel()
    pending = [task for task in (conn.writer, conn.closing) if task is not None]
    if pending:
        await asyncio.wait(pending)


def _refused_to_read(spec: MethodSpec, params: dict[str, Any] | None) -> ProtocolError | None:
    """The refusal of a read-scope connection's call, or None when it may proceed. A read connection may not
    change state, write a file, run a program (`process_run`, T-236), or fetch from the network: a network
    call is one whose `provider` is set (T-146, Part C, item 5; ADR 0010, decision 3). `session.hello` and
    `session.ping` are never refused."""
    if spec.mutates:
        return ProtocolError(
            ErrorCode.FORBIDDEN, f"this connection is read-only; '{spec.name}' changes state"
        )
    if "file_write" in spec.effects:
        return ProtocolError(
            ErrorCode.FORBIDDEN, f"this connection is read-only; '{spec.name}' writes a file"
        )
    if "process_run" in spec.effects:
        return refusal(
            ErrorCode.FORBIDDEN, keyed(SERVER_MESSAGES, "session.read_only_runs_program", method=spec.name)
        )
    if "network" in spec.effects and isinstance(params, dict) and params.get("provider") is not None:
        return ProtocolError(
            ErrorCode.FORBIDDEN, f"this connection is read-only; '{spec.name}' fetches from the network"
        )
    return None


async def _handle_connection(ws: ServerConnection, token: str | None, hub: SessionHub | None = None) -> None:
    """Sequential consistency per connection, and one write order per session (ADR 0003, T-146 Part C).

    A request that changes state (`MethodSpec.mutates`) of any connection of a session waits for the session's
    last state change, runs, and becomes that change. Any other request waits for this connection's last state
    change, so a connection sees its own writes and none sent after it; `session.ping` and `session.hello` are
    answered at once.
    Requests between two barriers may run concurrently.
    Waiting happens inside the request's own task, never in the read loop.

    A request that has to wait, or whose handler is a coroutine (blocking work runs off the event loop, ADR
    0003), is an *eager* task: it runs synchronously up to its first real suspension, so its session, project
    and parameter checks and its snapshot happen now, before the next frame is read.
    Anything else runs inline.
    At most `MAX_EXECUTING` + `MAX_PENDING` coroutine requests are in flight per connection (`MAX_EXECUTING`
    of them in their blocking phase, see `Session.gate`, and up to `MAX_NETWORK` streamed imagery
    compositions beside them, see `Session.net_gate`); more get `E_BUSY`.

    Every frame to a connection goes through its outgoing queue and its writer task, in order. A connection of
    scope "read" is refused every method that changes state, writes a file, or fetches from the network, with
    `E_FORBIDDEN` (`_refused_to_read`)."""
    hub = SessionHub() if hub is None else hub
    conn = Connection(ws=ws, session=Session(session_id=str(uuid.uuid4()), expected_token=token))
    conn.writer = asyncio.ensure_future(_write_frames(conn))
    try:
        while not conn.overflowed:
            await _pause_reads(conn)
            raw = await ws.recv()
            conn.session.checkpoint.arrived()
            # A burst of frames is read without a suspension, so its events would queue up before any writer
            # ran: this yields, and the writers send what is queued before the next frame is handled.
            await asyncio.sleep(0)
            if conn.overflowed:
                break  # the frame that came after the overflow is not routed (T-146, Part C, round 2)
            if not isinstance(raw, (bytes, bytearray)):
                continue
            try:
                envelope, tail = decode_frame(bytes(raw))
            except (msgspec.DecodeError, ValueError) as exc:
                _send(conn, _error_frame("", "", ErrorCode.BAD_FRAME, str(exc)))
                continue
            if envelope.method == "session.hello":
                _send(conn, _hello(conn, hub, envelope))
                continue
            if envelope.method == "view.capture_result":
                _send(conn, _capture_part_reply(conn, hub, envelope, tail))
                continue
            if envelope.method == "job.cancel":
                _send(conn, _job_cancel_reply(conn, envelope))
                continue
            handler = _handler_of(envelope.method)
            if handler is None or envelope.method == "session.ping":
                _send(conn, await _dispatch(conn.session, envelope))
                continue
            if conn.session.ended:
                _send(
                    conn,
                    _error_frame(envelope.id, envelope.method, ErrorCode.NO_SESSION, SESSION_ENDED_MESSAGE),
                )
                continue
            if conn.role != "app" and envelope.method in APP_ONLY:
                _send(
                    conn,
                    _refusal_frame(
                        envelope.id,
                        envelope.method,
                        refusal(ErrorCode.FORBIDDEN, keyed(SERVER_MESSAGES, "recovery.app_only")),
                    ),
                )
                continue
            refused = _refused_to_read(METHOD_SPECS[envelope.method], envelope.params)
            if conn.scope == "read" and refused is not None:
                _send(conn, _refusal_frame(envelope.id, envelope.method, refused))
                continue
            locked = read_only_refusal(
                conn.session, envelope.method, MUTATES[envelope.method], envelope.params
            )
            if locked is not None:  # the project is open read-only: another process holds its lock (ADR 0014)
                _send(conn, _error_frame(envelope.id, envelope.method, locked.code, locked.message))
                continue
            if envelope.method == "review.attach_snapshot":
                try:
                    envelope = _with_png_part(envelope, tail)
                except ProtocolError as exc:
                    _send(conn, _error_frame(envelope.id, envelope.method, exc.code, exc.message))
                    continue
            await _route(conn, envelope, handler)
    except ConnectionClosed:
        pass
    finally:
        await _close(conn, hub)
        await _stop_writer(conn)


async def serve(
    host: str = "127.0.0.1",
    port: int = 0,
    token: str | None = None,
    *,
    allow_no_token: bool = False,
) -> Server:
    """Start accepting connections; the returned `Server` is already listening (awaitable, use as a context
    manager or call `.close()` / `.wait_closed()` to stop).

    `token` is required and non-empty. The only way to run without one is the Python test API (`token=None,
    allow_no_token=True`); the command line cannot. A handshake carrying any `Origin` header (a browser) is
    refused with HTTP 403 before a single message is read; one without it is accepted."""
    if token is None:
        if not allow_no_token:
            raise ValueError(
                "serve() needs a session token; no-token mode is for tests (allow_no_token=True)"
            )
    elif not token:
        raise ValueError("serve() refuses an empty token")
    elif allow_no_token:
        raise ValueError("allow_no_token=True contradicts an explicit token")

    # unsaved work of a backend that died is kept first, then the stores nobody uses go (T-145 A2, T-326)
    project_store.run_in_background(recovery.start_up)
    project_store.keep_stores_fresh()  # the held stores stay fresh while it runs (review decision 11)
    hub = SessionHub()

    async def connection_handler(ws: ServerConnection) -> None:
        await _handle_connection(ws, token, hub)

    # no permessage-deflate: the client never negotiates it, so compression would only cost time (T-150, F10)
    return await ws_serve(connection_handler, host, port, origins=[None], compression=None)


SHUTDOWN_DRAIN_S = 2.0  # the queued deletions get at most this long at shutdown (re-review item 4)


def shutdown_store_work() -> None:
    """Stop the store keeper, and wait at most `SHUTDOWN_DRAIN_S` for the queued deletions.

    The caller runs it after the server's `wait_closed()`. A session's store is released when its connection
    ends, so only then are the last deletions queued, and the drain must come after
    them (fourth review, V2)."""
    project_store.stop_keeper()
    project_store.drain_deletions(SHUTDOWN_DRAIN_S)
