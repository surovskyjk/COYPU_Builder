"""The handlers of the recovery copies (T-326, ADR 0014 §6). What a copy is and when one is made is in
`coypu_document/recovery.py`; the session's end makes one too (`handlers.keep_and_release`)."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import msgspec

from coypu_document import file_stamp, recovery
from coypu_kernel.messages import keyed, said
from coypu_protocol.messages_recovery import (
    ProjectCloseParams,
    ProjectCloseResult,
    RecoveryCopyDTO,
    RecoveryDeleteResult,
    RecoveryListResult,
    RecoveryParams,
)
from coypu_protocol.spec import ErrorCode
from coypu_server import handlers
from coypu_server.errors import ProtocolError
from coypu_server.message_keys import MESSAGES, refusal
from coypu_server.session import Session

log = logging.getLogger("coypu_builder.recovery")


async def handle_project_close(session: Session, params: dict[str, Any] | None) -> handlers.HandlerResult:
    handlers._require_hello(session)
    req = handlers._convert(params, ProjectCloseParams)
    project = session.project
    outcome = recovery.Outcome()
    if project is not None:
        if req.keep:
            try:
                await handlers.settle_working(session, project)
            except ProtocolError as exc:  # the copy then holds everything but the change that failed
                log.warning("the last change is not in the recovery copy: %s", exc.code)
        else:
            handlers.forget_recovery(project)
        session.checkpoint.stop()
        session.project = None
        handlers.release_working(project)  # on this thread, which its connection belongs to
        outcome = await handlers._offload(session, handlers.keep_and_release, project)
    kept = outcome.recovery_id
    result = ProjectCloseResult(kept=kept is not None, recovery_id=kept or "", unkept=outcome.unkept)
    return msgspec.to_builtins(result), {}


async def handle_recovery_list(session: Session, params: dict[str, Any] | None) -> handlers.HandlerResult:
    handlers._require_hello(session)
    return msgspec.to_builtins(await handlers._offload(session, _rescued_copies)), {}


def _rescued_copies() -> RecoveryListResult:
    waiting = recovery.rescue_dead()
    found = recovery.copies()
    listed = tuple(
        RecoveryCopyDTO(
            recovery_id=copy.recovery_id,
            name=copy.note.name,
            path=copy.note.path or "",
            kept_at=copy.kept_at,
            size_bytes=copy.size_bytes,
            file_state=state,
        )
        for copy, state in zip(found, recovery.file_states(found), strict=True)
    )
    return RecoveryListResult(copies=listed, waiting=waiting)


async def handle_recovery_open(session: Session, params: dict[str, Any] | None) -> handlers.HandlerResult:
    """The copy opens as a file does, with its links read from its own file's folder. The session's note about
    it is written before the copy is deleted, so the work is never without one of the two."""
    handlers._require_hello(session)
    copy = recovery.find(handlers._convert(params, RecoveryParams).recovery_id)
    if copy is None:
        raise refusal(ErrorCode.NOT_FOUND, keyed(MESSAGES, "recovery.gone"))
    name = copy.note.name
    original = None if copy.note.path is None else Path(copy.note.path)
    links_from = copy.note.path or copy.note.links_from
    state, stamp = await handlers._offload(session, _own_file, copy)
    lock = handlers.NO_LOCK
    warnings: list[str] = []
    if original is not None and state == recovery.SAME:
        lock = await handlers._open_lock(session, original, read_only=False)
        if lock.held is None:
            warnings.append(said(MESSAGES, "recovery.file_locked", name=name))
            lock = handlers.NO_LOCK
        else:
            warnings.extend(lock.warnings)
    elif original is not None:
        warnings.append(said(MESSAGES, f"recovery.file_{state}", name=name))
    at_its_path = lock.held is not None
    recovered = handlers.Recovered(
        name=name,
        path=str(original) if at_its_path else None,
        stamp=stamp if at_its_path else None,
        warnings=tuple(warnings),
    )
    reply = await handlers.open_file(
        session,
        copy.file,
        lock,
        links_from=None if links_from is None else Path(links_from),
        recovered=recovered,
    )
    if session.project is not None and session.project.store is not None:
        if recovery.has_note(session.project.store.root):
            await handlers._offload(session, _delete_quietly, copy.recovery_id)
    return reply


def _own_file(copy: recovery.Copy) -> tuple[str, file_stamp.FileStamp | None]:
    """Blocking: the state of the user's file, and the stamp for the saves to come (T-342): the note's own,
    without a look into the file. A note of an earlier Builder holds only its size and time: the stamp is then
    taken now, before the state, and a file that cannot be read counts as changed."""
    stamp = copy.note.stamp
    state = copy.file_state()
    if state != recovery.SAME or copy.note.path is None or copy.note.file_id is not None:
        return state, stamp
    try:
        stamp = file_stamp.take(Path(copy.note.path))
    except OSError:
        stamp = None
    state = copy.file_state()
    return (recovery.CHANGED if state == recovery.SAME and stamp is None else state), stamp


def _delete_quietly(recovery_id: str) -> None:
    try:
        recovery.delete(recovery_id)
    except OSError as exc:
        log.warning("a recovery copy that was opened could not be deleted: %s", type(exc).__name__)


async def handle_recovery_delete(session: Session, params: dict[str, Any] | None) -> handlers.HandlerResult:
    handlers._require_hello(session)
    req = handlers._convert(params, RecoveryParams)
    try:
        deleted = await handlers._offload(session, recovery.delete, req.recovery_id)
    except OSError as exc:
        raise refusal(ErrorCode.INTERNAL, keyed(MESSAGES, "recovery.not_deleted")) from exc
    return msgspec.to_builtins(RecoveryDeleteResult(deleted=deleted)), {}
