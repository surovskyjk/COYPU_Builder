"""The commands of the external references (T-312, ADR 0032): embed or link a source, locate its files, reload
them, and set its container fields. Each is one history entry.

The handlers of the first three are coroutines that read and write files off the event loop, then change
memory and record the touched rows, as an import does. A failure before the change leaves the project as it
was, and removes the files the command wrote.
"""

from __future__ import annotations

import tempfile
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import msgspec

from coypu_document import coypub, link_settings, links, readings, recorder
from coypu_document.coypub import StoredReading
from coypu_document.links import SourceInfo
from coypu_document.store import ProjectStore, StoredFile, oversize, quoted
from coypu_io_gis.catalogue import INSTALLED
from coypu_kernel.messages import MessageError, keyed
from coypu_model.sources import ProviderOrigin, SourceKind
from coypu_protocol import messages_references as wire
from coypu_protocol.messages import ErrorCode
from coypu_server import (
    commands,
    handlers,
    reference_files,
    reference_imports,
    reference_state,
    reference_steps,
    steps,
    tile_caches,
)
from coypu_server.commands import CommandOutcome, command
from coypu_server.context_import import taken_ids
from coypu_server.errors import ProtocolError
from coypu_server.message_keys import MESSAGES, refusal
from coypu_server.reference_files import CHANGED, OK, LinkContext, Looker, file_key
from coypu_server.reference_views import absolute_folder, reference_dto, require_sources
from coypu_server.session import ProjectState, Session, SourceEntry, check_job, links_path, report_progress

HandlerResult = tuple[dict[str, Any], dict[str, Any]]


def _refused(key: str, **args: Any) -> ProtocolError:
    return refusal(ErrorCode.BAD_PARAMS, keyed(MESSAGES, key, **args))


def _entry_of(project: ProjectState, source_id: str) -> SourceEntry:
    require_sources(project, (source_id,))
    return project.sources[source_id]


def _is_linked(entry: SourceEntry) -> bool:
    return any(file.linked for file in entry.files)


def _linked_entry(project: ProjectState, source_id: str) -> SourceEntry:
    entry = _entry_of(project, source_id)
    if not entry.files or isinstance(entry.dataset.origin, ProviderOrigin):
        raise _refused("reference.no_files", name=entry.dataset.name)
    if not _is_linked(entry):
        raise _refused("reference.not_linked", name=entry.dataset.name)
    return entry


def _store_of(project: ProjectState) -> ProjectStore:
    if project.store is None:
        project.store = ProjectStore.create()
    return project.store


def _context(project: ProjectState) -> Callable[[], LinkContext]:
    """What builds the project's link context on a worker thread."""
    project_id, path = project.project_id, links_path(project)
    return lambda: reference_files.context_of(project_id, path)


async def _work[T](session: Session, project: ProjectState, fn: Callable[[], T]) -> T:
    """`fn()` off the event loop. Its refusals keep their key, and no answer names a folder."""
    store = _store_of(project)
    store.pending += 1  # the groups it writes are not pruned while it runs
    try:
        return await handlers._offload(session, fn)
    except ProtocolError:
        raise
    except MessageError as exc:
        raise refusal(ErrorCode.BAD_PARAMS, exc) from exc
    except OSError as exc:
        text = store.scrub(exc.strerror or type(exc).__name__)
        raise _refused("reference.io_failed", reason=text) from exc
    except ValueError as exc:
        raise ProtocolError(ErrorCode.BAD_PARAMS, store.scrub(str(exc))) from exc
    finally:
        store.pending -= 1


# --- reference.set_storage ----------------------------------------------------------------------------------


async def handle_reference_set_storage(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = handlers._require_project(session)
    req = handlers._convert(params, wire.ReferenceSetStorageParams)
    entry = _entry_of(project, req.source_id)
    name = quoted(entry.dataset.name)
    if req.storage not in ("embedded", "linked"):
        raise _refused("reference.unknown_storage", storage=req.storage[:40], storages="embedded, linked")
    if not entry.files or isinstance(entry.dataset.origin, ProviderOrigin):
        raise _refused("reference.no_files", name=name)
    if _is_linked(entry) == (req.storage == "linked"):
        raise _refused("reference.already", name=name, storage=req.storage)
    if req.storage == "embedded":
        label = "Embed a source's files"
        written: list[Path] = []
        former = entry.files
        entry = await _embed(session, project, entry)
        used = {file_key(file) for other in project.sources.values() for file in other.files}
        for file in former:  # an undo of this looks at the files again
            if file_key(file) not in used:
                project.references.pop(file_key(file), None)
    else:
        label = "Link a source's files"
        written = await _link(session, project, entry, req.folder)
    keys = {(recorder.SOURCE, req.source_id), (recorder.SOURCE_FILES, req.source_id)}
    kept = {"source_id": req.source_id, "storage": req.storage}  # never the folder
    try:
        await handlers._record_command(session, project, "reference.set_storage", kept, label, keys)
    except BaseException:
        reference_imports.remove(written)
        raise
    if entry.reading is not None:
        entry.reading = entry.reading.bare()
    if project.store is not None:
        project.store.prune(handlers._used_groups(project))
    return msgspec.to_builtins(reference_dto(project, req.source_id)), {}


async def _embed(session: Session, project: ProjectState, entry: SourceEntry) -> SourceEntry:
    """The linked files' bytes and the reading come into the project; the records stay as they are. The bytes
    the project still holds serve for a file that is gone. Returns the source's entry: another one when the
    source could not be shown before, and can now."""
    dataset, files = entry.dataset, entry.files
    name = quoted(dataset.name)
    limit = oversize(dataset.name, [replace(file, linked=False) for file in files])
    if limit is not None:
        raise _refused("reference.too_large", name=name, reason=limit)
    context, store, crs = _context(project), _store_of(project), project.crs
    alignments = {key: value.alignment for key, value in project.alignments.items()}
    working = handlers._require_working(project)
    stored = reference_state.stored_source(entry)

    def work() -> tuple[tuple[StoredFile, ...], StoredReading | None, reference_state._Loaded | None]:
        looker = Looker(context())
        states = looker.look_all(dataset.format_id, files)
        looker.finish()
        with tempfile.TemporaryDirectory(prefix="bodies-", dir=working.path.parent) as folder:
            states = reference_steps.with_bodies(working, files, states, Path(folder))
            ready = reference_files.with_paths(files, states)
            if ready is None:
                reason = reference_files.worst(states.values()).reason
                raise keyed(
                    MESSAGES, "reference.not_ok", name=name, reason="" if reason is None else reason.message
                )
            loaded = None
            if not entry.available:
                arguments = (alignments, crs, store, {})
                loaded = reference_state._load(stored, states, arguments, handlers._reopen_source)
            staged = store.embed(ready, INSTALLED.declared(dataset.format_id) or ())
        shown = loaded.entry if loaded is not None and loaded.entry.available else entry
        return staged.files, reference_state.whole_reading(shown, crs, alignments), loaded

    placed, reading, loaded = await _work(session, project, work)
    entry = _take_loaded(session, project, entry, loaded, placed)
    entry.reading = reading
    return entry


def _take_loaded(
    session: Session,
    project: ProjectState,
    entry: SourceEntry,
    loaded: reference_state._Loaded | None,
    files: tuple[StoredFile, ...],
) -> SourceEntry:
    """On the event loop: `entry` with `files`, or the entry that takes its place because its files could be
    read now, which the clients are told to fetch."""
    entry.files = files
    if loaded is None:
        return entry
    if not loaded.entry.available:
        entry.unavailable_reason = loaded.entry.unavailable_reason
        entry.warnings, entry.raised_on_open = loaded.entry.warnings, loaded.entry.raised_on_open
        return entry
    fresh, source_id = loaded.entry, entry.dataset.id
    fresh.overrides, fresh.changes, fresh.files = entry.overrides, entry.changes, files
    fresh.shown, fresh.info = entry.shown, entry.info
    project.sources[source_id] = fresh
    steps._invalidate(project, fresh.dataset.kind)
    return fresh


async def _link(
    session: Session, project: ProjectState, entry: SourceEntry, folder: str | None
) -> list[Path]:
    """The embedded files are written to the folder and linked there. Returns the files written."""
    if folder is not None and not Path(folder).is_absolute():
        raise _refused("reference.folder_not_absolute")
    target = reference_imports.files_folder(project.path) if folder is None else Path(folder)
    context, files, reading = _context(project), entry.files, entry.reading
    working = handlers._require_working(project)

    def work() -> tuple[tuple[StoredFile, ...], list[Path]]:
        made: list[Path] = []
        try:
            placed: list[StoredFile] = list(files)
            for index, row in enumerate(files):
                if row.companion_of is not None:
                    continue
                at = [index, *(i for i, other in enumerate(files) if other.companion_of == index)]
                members = []
                for i in at:
                    path = files[i].path
                    if path is None:
                        raise keyed(MESSAGES, "reference.file_missing", name=files[i].name)
                    members.append((files[i].name, path))
                written = reference_imports.write_group(target, members, made, numbered=folder is None)
                for i, path in zip(at, written, strict=True):
                    placed[i] = replace(files[i], path=path, modified=path.stat().st_mtime_ns)
            if reading is not None:
                conn = working.connect()
                try:
                    readings.put(coypub.products_of(conn, reading))
                finally:
                    conn.close()
            rows = reference_files.place(context(), placed)
            reference_files.keep(rows)
        except BaseException:
            reference_imports.remove(made)
            raise
        return rows.files, made

    entry.files, made = await _work(session, project, work)
    reference_imports.known(project, entry.files)
    return made


# --- reference.locate ---------------------------------------------------------------------------------------


async def handle_reference_locate(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = handlers._require_project(session)
    req = handlers._convert(params, wire.ReferenceLocateParams)
    entry = _linked_entry(project, req.source_id)
    if (req.folder is None) == (req.files is None):
        raise _refused("reference.locate_one")
    folder = None if req.folder is None else absolute_folder(req.folder)
    named = req.files or {}
    names = {file.name for file in entry.files}
    for name, path in named.items():
        if name not in names:
            raise _refused(
                "reference.locate_unknown_file", source=quoted(entry.dataset.name), name=quoted(name)
            )
        if not Path(path).is_absolute():
            raise _refused("reference.folder_not_absolute")
    context, store = _context(project), _store_of(project)
    stored = reference_state.stored_source(entry)
    alignments = {key: value.alignment for key, value in project.alignments.items()}
    arguments = (alignments, project.crs, store, {})

    def work():
        ctx = context()
        looker = Looker(ctx)
        files = list(entry.files)
        if folder is not None:
            found = _found_in(looker, folder, files)
        else:
            found = dict(_checked(looker, Path(path), files, name) for name, path in named.items())
        # a root this computer has no folder for: the link is the team's, and only this computer needs a place
        ours = {i: path for i, path in found.items() if not _names_unknown_root(ctx, files[i])}
        rows = reference_files.place(ctx, [replace(files[i], path=path) for i, path in ours.items()])
        places = {
            link_settings.place_key(files[i].sha256, files[i].name): str(links.without_redirects(path))
            for i, path in found.items()
            if i not in ours
        }
        reference_files.keep(replace(rows, places={**rows.places, **places}))
        fresh = dict(zip(ours, rows.files, strict=True))
        placed = tuple(fresh.get(i, row) for i, row in enumerate(files))
        after = Looker(context())
        states = after.look_all(entry.dataset.format_id, placed)
        after.finish()
        loaded = None
        if not entry.available:
            loaded = reference_state._load(
                replace(stored, files=placed), states, arguments, handlers._reopen_source
            )
        return placed, states, loaded

    placed, states, loaded = await _work(session, project, work)
    changed = [file_key(file) for file in placed] != [file_key(file) for file in entry.files]
    project.references.update(states)
    _take_loaded(session, project, entry, loaded, placed)
    if changed:
        keys = {(recorder.SOURCE_FILES, req.source_id)}
        kept = {"source_id": req.source_id}  # never the folder or the paths
        await handlers._record_command(
            session, project, "reference.locate", kept, "Locate a source's files", keys
        )
    if loaded is not None and loaded.entry.available and session.pending_change is None:
        session.pending_change = reference_state.loaded_change(project, (req.source_id,))
    return msgspec.to_builtins(reference_dto(project, req.source_id)), {}


def _names_unknown_root(ctx: LinkContext, file: StoredFile) -> bool:
    return file.root not in (None, links.PROJECT_ROOT) and file.root not in ctx.settings.roots


def _found_in(looker: Looker, folder: Path, files: list[StoredFile]) -> dict[int, Path]:
    """The files of the source that are not where their links say, by their place in its rows, as `folder`
    holds them. When each is where it should be, all of them are looked for: the user wants the links to go
    there."""
    lost = [i for i, file in enumerate(files) if looker.look(file).state != OK] or list(range(len(files)))
    by_content = reference_files.find_in_folder(folder, [files[i] for i in lost], check_job)
    found = {i: by_content[files[i].sha256] for i in lost if files[i].sha256 in by_content}
    if found:
        return found
    name = files[lost[0]].name
    if (folder / name).is_file():
        raise keyed(MESSAGES, "reference.other_content", name=name)
    raise keyed(MESSAGES, "reference.not_found", name=name)


def _checked(looker: Looker, path: Path, files: list[StoredFile], name: str) -> tuple[int, Path]:
    """The row of the name whose content `path` holds: two inputs of a source may have one name."""
    states = [(i, looker.look_at(path, row)) for i, row in enumerate(files) if row.name == name]
    for i, state in states:
        if state.state == OK:
            return i, path
    _i, state = states[0]
    if state.state == CHANGED:
        raise keyed(MESSAGES, "reference.other_content", name=name)
    raise state.reason or keyed(MESSAGES, "reference.not_found", name=name)


# --- reference.reload ---------------------------------------------------------------------------------------


async def handle_reference_reload(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    from pyproj.exceptions import ProjError  # deferred: pyproj is slow to import at start-up

    project = handlers._require_project(session)
    req = handlers._convert(params, wire.ReferenceReloadParams)
    entry = _linked_entry(project, req.source_id)
    dataset = entry.dataset
    if project.crs is None:
        raise refusal(ErrorCode.CRS_REQUIRED, keyed(MESSAGES, "reference.no_crs"))
    context, files, store = _context(project), entry.files, _store_of(project)
    name = quoted(dataset.name)
    report_progress("checking", 0)

    def look() -> tuple[LinkContext, list[Path]]:
        ctx = context()
        looker = Looker(ctx)
        states = looker.look_all(dataset.format_id, files)
        looker.finish()
        inputs = [file for file in files if file.companion_of is None]
        for file in inputs:
            state = states[file_key(file)]
            if state.state not in (OK, CHANGED):
                reason = "" if state.reason is None else state.reason.message
                raise keyed(MESSAGES, "reference.cannot_reload", name=name, reason=reason)
        if entry.available and all(state.state == OK for state in states.values()):
            if not tile_caches.drop_tiles(entry):  # a scan or a mesh is read again: a way out of a bad cache
                raise keyed(MESSAGES, "reference.nothing_to_reload", name=name)
        paths = [reference_files.path_of(ctx, file)[0] for file in inputs]
        return ctx, [path for path in paths if path is not None]

    ctx, paths = await _work(session, project, look)
    alignments = {key: value.alignment for key, value in project.alignments.items()}
    check_job()
    report_progress("reading", 0)
    store.pending += 1
    try:
        outcome, coverage = await handlers._offload(
            session,
            handlers._run_import_with_coverage,
            paths,
            dataset.kind,
            dataset.settings,
            project.crs,
            alignments,
            dataset.name,
            dataset.format_id,
            dataset,
            dataset.licence,
            dataset.attribution,
            store,
            taken_ids(project) if dataset.kind == SourceKind.MODELS else frozenset(),
            reference_imports.Linking(ctx),
        )
    except MessageError as exc:
        raise refusal(ErrorCode.BAD_PARAMS, exc) from exc
    except (ValueError, OSError, ProjError, LookupError) as exc:
        reason = store.scrub(str(exc))
        raise _refused("reference.cannot_reload", name=name, reason=reason) from exc
    finally:
        store.pending -= 1
    reply, _blobs = await handlers._import_answer(
        session,
        project,
        outcome,
        coverage,
        entry,
        {"source_id": req.source_id},
        method="reference.reload",
        label="Reload a source",
    )
    result = wire.ReferenceReloadResult(
        reference=reference_dto(project, req.source_id),
        added=reply["added"],
        changed=reply["changed"],
        unchanged=reply["unchanged"],
        removed=reply["removed"],
        warnings=tuple(reply["warnings"]),
        warning_refs=msgspec.convert(reply["warning_refs"], tuple[wire.MessageRef, ...]),
    )
    return msgspec.to_builtins(result), {}


# --- reference.set_info -------------------------------------------------------------------------------------


@command("reference.set_info", wire.ReferenceSetInfoParams, lambda _req: "Change a source's container fields")
def _set_info(session: Session, project: ProjectState, req: wire.ReferenceSetInfoParams) -> CommandOutcome:
    entry = _entry_of(project, req.source_id)
    info = SourceInfo(**{key: value.strip() for key, value in msgspec.to_builtins(req.info).items()})
    wrong = links.info_field_error(info)
    if wrong == "status" and info.status not in links.INFO_STATUSES:
        named = ", ".join(status for status in links.INFO_STATUSES if status)
        raise _refused("reference.info_status", status=info.status[:40], statuses=named)
    if wrong is not None:
        limit = links.MAX_NOTE_CHARS if wrong == "note" else links.MAX_INFO_CHARS
        raise _refused("reference.info_field", field=wrong, limit=limit)
    keys = frozenset() if info == entry.info else frozenset({(commands.SOURCE, req.source_id)})
    entry.info = info
    return msgspec.to_builtins(reference_dto(project, req.source_id)), keys


def handle_reference_set_info(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    return handlers.command_handler("reference.set_info")(session, params)
