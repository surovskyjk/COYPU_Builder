"""The reads of the external references (T-312, ADR 0032): the list with each file's state, the check a user
asks for, and this computer's named roots.

`reference.list` looks at no linked file: it answers what the last check found. Only `reference.roots` and
`reference.set_root` answer a folder, since both are this computer's own settings.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import msgspec

from coypu_document import link_settings, links
from coypu_document.store import StoredFile
from coypu_kernel.messages import keyed
from coypu_model.sources import ProviderOrigin
from coypu_protocol import messages_references as wire
from coypu_protocol.messages import ErrorCode
from coypu_server import handlers, reference_files, reference_state
from coypu_server.message_keys import MESSAGES, refusal
from coypu_server.reference_files import EMBEDDED, MISSING, OK, FileState
from coypu_server.session import ProjectState, Session, SourceEntry, report_progress

SIZE_LIMIT_S = 0.5  # how long the project file's own folder may take to tell its size
FOLDER_LIMIT_S = 5.0  # and how long the folder of a root may take to answer


def file_state(project: ProjectState, file: StoredFile) -> FileState:
    if not file.linked:
        return FileState(EMBEDDED)
    return project.references.get(reference_files.file_key(file), reference_files.UNCHECKED_STATE)


def _file_dto(file: StoredFile, state: FileState) -> wire.ReferenceFileDTO:
    return wire.ReferenceFileDTO(
        name=file.name,
        size=file.size,
        sha256=file.sha256,
        root=file.root or "",
        path=file.link or "",
        state=state.state,
        reason_key=None if state.reason is None else state.reason.key,
    )


def _products_bytes(project: ProjectState, entry: SourceEntry) -> int:
    """The bytes of the source's stored reading in the project; a link's is in this computer's cache."""
    if entry.reading is None or project.working is None:
        return 0
    conn = project.working.open()
    total = 0
    for product in entry.reading.product_ids():
        row = conn.execute("SELECT length(data) FROM blob WHERE id = ?", (product,)).fetchone()
        total += 0 if row is None else int(row[0])
    return total


def reference_dto(project: ProjectState, source_id: str) -> wire.ReferenceDTO:
    entry = project.sources[source_id]
    online = isinstance(entry.dataset.origin, ProviderOrigin)
    linked = any(file.linked for file in entry.files)
    states = [file_state(project, file) for file in entry.files]
    size = sum(file.size for file in entry.files)
    if online:
        storage, state = "online", OK
    else:
        storage = "linked" if linked else "embedded"
        state = reference_files.worst(states).state if states else MISSING
    return wire.ReferenceDTO(
        source_id=source_id,
        name=entry.dataset.name,
        kind=entry.dataset.kind.value,
        format_id=entry.dataset.format_id,
        storage=storage,
        state=state,
        files=() if online else tuple(map(_file_dto, entry.files, states)),
        info=wire.ReferenceInfoDTO(**{name: getattr(entry.info, name) for name in _INFO_FIELDS}),
        bytes=size,
        stored_bytes=0 if linked else size + _products_bytes(project, entry),
    )


_INFO_FIELDS = tuple(field.name for field in msgspec.structs.fields(wire.ReferenceInfoDTO))


def _project_bytes(project: ProjectState) -> int:
    if project.path is None:
        return 0
    path = Path(project.path)
    try:
        return reference_files.bounded(SIZE_LIMIT_S, lambda: path.stat().st_size)
    except (OSError, reference_files.NoAnswer):
        return 0


def named_roots(project: ProjectState | None) -> set[str]:
    """The roots the project's links name; `project` is not one that is mapped."""
    entries = () if project is None else project.sources.values()
    names = {file.root for entry in entries for file in entry.files if file.linked}
    return {name for name in names if name is not None and name != links.PROJECT_ROOT}


def reference_list(project: ProjectState) -> wire.ReferenceListResult:
    references = tuple(
        reference_dto(project, source_id) for source_id, _entry in handlers._source_order(project)
    )
    mapped = link_settings.load().roots
    return wire.ReferenceListResult(
        revision=project.revision,
        references=references,
        project_bytes=_project_bytes(project),
        embedded_bytes=sum(reference.stored_bytes for reference in references),
        roots=tuple(
            wire.ReferenceRootDTO(name, name in mapped) for name in sorted(named_roots(project) | set(mapped))
        ),
    )


def handle_reference_list(session: Session, params: dict[str, Any] | None) -> handlers.HandlerResult:
    return msgspec.to_builtins(reference_list(handlers._require_project(session))), {}


def require_sources(project: ProjectState, source_ids: tuple[str, ...]) -> None:
    for source_id in source_ids:
        if source_id not in project.sources:
            raise refusal(
                ErrorCode.NOT_FOUND, keyed(MESSAGES, "reference.unknown_source", source_id=source_id[:80])
            )


async def handle_reference_check(session: Session, params: dict[str, Any] | None) -> handlers.HandlerResult:
    project = handlers._require_project(session)
    req = handlers._convert(params, wire.ReferenceCheckParams)
    if req.source_ids is not None:
        require_sources(project, req.source_ids)
    report_progress("checking", 0)
    result = await reference_state.refresh(session, project, req.source_ids)
    if session.project is project:
        session.pending_references = result.changed
        change = reference_state.loaded_change(project, result.loaded)
        if change is not None:
            session.pending_change = change
    return msgspec.to_builtins(reference_list(project)), {}


def _roots(session: Session) -> wire.ReferenceRootsResult:
    mapped = link_settings.load().roots
    names = sorted(named_roots(session.project) | set(mapped))
    return wire.ReferenceRootsResult(
        roots=tuple(
            wire.ReferenceRootFolderDTO(name, str(mapped[name]) if name in mapped else None) for name in names
        )
    )


def handle_reference_roots(session: Session, params: dict[str, Any] | None) -> handlers.HandlerResult:
    handlers._require_hello(session)
    return msgspec.to_builtins(_roots(session)), {}


def absolute_folder(raw: str) -> Path:
    """A folder of this computer that a user names: absolute, and there."""
    folder = Path(raw)
    if not folder.is_absolute():
        raise refusal(ErrorCode.BAD_PARAMS, keyed(MESSAGES, "reference.folder_not_absolute"))
    try:
        found = reference_files.bounded(FOLDER_LIMIT_S, folder.is_dir)
    except (OSError, reference_files.NoAnswer):
        found = False
    if not found:
        raise refusal(ErrorCode.BAD_PARAMS, keyed(MESSAGES, "reference.folder_missing"))
    return links.absolute(folder)


def handle_reference_set_root(session: Session, params: dict[str, Any] | None) -> handlers.HandlerResult:
    handlers._require_hello(session)
    req = handlers._convert(params, wire.ReferenceSetRootParams)
    if not links.root_name_ok(req.name):
        raise refusal(ErrorCode.BAD_PARAMS, keyed(MESSAGES, "reference.root_name", name=req.name[:80]))
    folder = None if req.folder is None else absolute_folder(req.folder)

    def change(settings: link_settings.LinkSettings) -> None:
        settings.roots.pop(req.name, None)
        if folder is not None:
            settings.roots[req.name] = folder

    try:
        link_settings.update(change)
    except OSError as exc:
        reason = exc.strerror or type(exc).__name__
        raise refusal(
            ErrorCode.INTERNAL, keyed(MESSAGES, "reference.settings_failed", reason=reason)
        ) from exc
    return msgspec.to_builtins(_roots(session)), {}
