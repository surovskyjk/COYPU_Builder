"""`project.file_state` (T-342): whether the project's file on disk is still the session's."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import msgspec

from coypu_document import file_stamp
from coypu_document.file_stamp import FileStamp
from coypu_protocol.messages_project_file import ProjectFileStateResult
from coypu_server import handlers
from coypu_server.session import Session


def _look(path: str, known: FileStamp) -> tuple[str, FileStamp | None]:
    try:
        found = file_stamp.look(Path(path), known)
    except OSError:  # held by the program that writes it, or on a drive that is away
        return "unknown", None
    if found is None:
        return "missing", None
    return ("same" if found.sha256 == known.sha256 else "replaced"), found


async def handle_project_file_state(
    session: Session, params: dict[str, Any] | None
) -> handlers.HandlerResult:
    project = handlers._require_project(session)
    while True:
        path, known = project.path, project.file_stamp
        if path is None or known is None:
            return msgspec.to_builtins(ProjectFileStateResult(path, "unsaved")), {}
        state, found = await handlers._offload(session, _look, path, known)
        if project.file_stamp is known:
            break  # otherwise a save has written the file meanwhile: look again, with its stamp
    if state == "same" and found is not None and found != known:
        project.file_stamp = found  # a touched file is not read again at the next look
        if project.recovery_note is not None and project.recovery_note.path is not None:
            project.recovery_note = project.recovery_note.with_stamp(found)
            project.recovery_noted = False
            handlers.renew_note(project)  # or a recovery would take the touched file for another one (T-326)
    sha256 = found.sha256 if state == "replaced" and found is not None else ""
    return msgspec.to_builtins(ProjectFileStateResult(path, state, sha256)), {}
