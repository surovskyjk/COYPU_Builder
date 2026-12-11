"""The command registry and engine (ADR 0013, T-166 B1).

A command is a change to the document with a name (its IPC method), typed parameters, a label and an executor.
The executor changes the session's in-memory project and returns its result with the row groups it touched.
`run` then records the change in the working copy: the before-images are read from the working copy, which
still holds the state before the command, the after-images are serialised from the changed memory, and both go
to the history journal in one transaction, with the revision (ADR 0014 §2).

Undo and redo write the stored images and load the touched rows back into memory. No command code runs on
either: the rows are decoded inside the same transaction, and memory takes them only after the commit, so a
failed step leaves memory and the working copy as they were. A change that was not made by a command, such as
an import (T-166 B2), is recorded as an untracked entry: the working copy is written in full, on a worker
thread, and the entry can be seen but not undone. When that write fails, the working copy is stale: the next
write, command or save writes memory in full first (`flush_working`).
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable
from contextvars import ContextVar
from dataclasses import dataclass, replace
from typing import Any

from coypu_document import coypub, design_tables, history, migrations, recorder
from coypu_document.coypub import ProjectDocument, StageRecord, StoredAlignment, StoredRun, VariantRecord
from coypu_document.design_tables import DesignRow
from coypu_document.recorder import ENTITY, SOURCE, STAGE, VARIANT, Change, RowKey
from coypu_document.working_copy import WorkingCopy
from coypu_io_gis.catalogue import INSTALLED
from coypu_kinematics.trainset_def import Trainset
from coypu_model.context import ObjectOverride
from coypu_model.sources import SourceKind
from coypu_protocol.messages import ErrorCode
from coypu_server.errors import ProtocolError
from coypu_server.session import AlignmentEntry, ProjectState, RunEntry, Session, next_generation

CommandOutcome = tuple[dict[str, Any], frozenset[RowKey]]
"""An executor's answer: the reply of the method, and the row groups it touched (ADR 0013 §1). A reply may
carry the key `SPANS_KEY`: the changed spans of a design edit, which `run` moves into `document.changed` and
takes out of the reply."""
SPANS_KEY = "_spans"
Executor = Callable[[Session, ProjectState, Any], CommandOutcome]
"""A command's executor: it changes the project and returns its outcome."""
Snapshot = Callable[[ProjectState], ProjectDocument]
"""The document of a project as the writer sees it (`handlers._document_of`)."""

REQUEST_ORIGIN: ContextVar[str] = ContextVar("coypu_request_origin", default="app")
"""Who sent the request being handled: `"mcp"` for an MCP connection, `"app"` otherwise. The journal records
it
(T-166 B1). The request's task sets it in `app._dispatch`."""

UNTRACKED_LABELS = {
    "import.landxml": "Import LandXML",
    "import.coypu": "Import COYPU project",
    "import.kinematics": "Import kinematics",
    "import.run": "Import a source",
    "source.remove": "Remove a source",
}
"""The label of an untracked change, by the method that made it (T-166 B1; imports are T-166 B2)."""


@dataclass(frozen=True)
class Command:
    name: str
    params: type
    label: Callable[[Any], str]
    execute: Executor


COMMANDS: dict[str, Command] = {}


def command(name: str, params: type, label: Callable[[Any], str]) -> Callable[[Executor], Executor]:
    """Register `execute` as the command `name`: its IPC method, its params type and its history label."""

    def register(execute: Executor) -> Executor:
        COMMANDS[name] = Command(name, params, label, execute)
        return execute

    return register


def is_command(method: str) -> bool:
    return method in COMMANDS


@dataclass(frozen=True)
class SpanChange:
    """The changed span of a design edit (ADR 0015 §6, T-173): (s0, s1) before and after, and Δ, the change in
    length. Everything beyond the span's old end moves by Δ."""

    alignment_id: str
    before: tuple[float, float]
    after: tuple[float, float]
    delta: float


@dataclass(frozen=True)
class DocumentChange:
    """What `document.changed` carries (contract item 5): the revision, the entity ids added, changed and
    removed, the sources whose cached tiles change, the changed spans of design edits, and `full` when the
    change is not itemised, so a client reloads."""

    revision: int
    added: tuple[str, ...] = ()
    changed: tuple[str, ...] = ()
    removed: tuple[str, ...] = ()
    sources: tuple[str, ...] = ()
    full: bool = False
    spans: tuple[SpanChange, ...] = ()


@dataclass(frozen=True)
class UntrackedPlan:
    """An untracked change ready to be written: its journal entry, the whole document, and the cursor it drops
    entries beyond (T-166 B1). Built on the event loop, written on a worker thread."""

    entry: history.Entry
    document: ProjectDocument
    drop_after: int


def _mark(project: ProjectState) -> None:
    """The project is unsaved while its history position differs from the one the file holds (T-166 B1). The
    revision counts every step, so it cannot tell an undo back to the saved state from a change."""
    project.dirty = project.saved_position != (project.history_cursor, project.cursor_revision)


def revision_at(working: WorkingCopy, seq: int) -> int:
    """The revision of the history entry `seq` in the working copy; 0 when `seq` is 0 (none applied)."""
    if seq == 0:
        return 0
    conn = working.connect()
    try:
        entry = history.get(conn, seq)
    finally:
        conn.close()
    if entry is None:
        raise ProtocolError(ErrorCode.INTERNAL, f"the history has no entry {seq}")
    return entry.revision


def _now() -> str:
    return coypub.now_iso()


def _working(project: ProjectState) -> WorkingCopy:
    if project.working is None:
        raise ProtocolError(ErrorCode.INTERNAL, "the project has no working copy")
    return project.working


def run(
    session: Session,
    project: ProjectState,
    cmd: Command,
    req: Any,
    raw: dict[str, Any] | None,
    snapshot: Snapshot,
) -> dict[str, Any]:
    """Execute `cmd` on the project and record what it changed. Returns the command's result. The caller has
    settled a stale working copy first (`handlers.settle_working`)."""
    working = _working(project)
    result, keys = cmd.execute(session, project, req)
    spans: tuple[SpanChange, ...] = tuple(result.pop(SPANS_KEY, ()))
    if not keys:
        return result
    conn = working.open()
    changes = recorder.make_changes(conn, snapshot(project), keys)
    if changes:
        params = json.dumps(raw or {}, sort_keys=True, ensure_ascii=False)
        _commit(session, project, conn, changes, command=cmd.name, params=params, label=cmd.label(req))
        if "revision" in result:
            result["revision"] = project.revision  # the reply names the revision the commit made
        if spans and session.pending_change is not None:
            session.pending_change = replace(session.pending_change, spans=spans)
    return result


def _commit(
    session: Session,
    project: ProjectState,
    conn: sqlite3.Connection,
    changes: tuple[Change, ...],
    *,
    command: str,
    params: str,
    label: str,
) -> None:
    """Write the after-images and one history entry in one transaction, and count the revision (ADR 0013 §1).
    A failure rolls the transaction back and loads the file's rows into memory again, so the command's change
    is not kept in memory either."""
    cursor = project.history_cursor
    revision = project.revision + 1
    seq = cursor + 1
    entry = history.Entry(
        seq=seq,
        command=command,
        params=params,
        label=label,
        time=_now(),
        origin=REQUEST_ORIGIN.get(),
        variant_id=None,
        change_set=recorder.encode(changes),
        revision=revision,
    )
    conn.execute("BEGIN IMMEDIATE")
    try:
        history.delete_after(conn, cursor)  # a new change after an undo drops the entries beyond the cursor
        recorder.apply_all(conn, [(change.key, change.after) for change in changes])
        history.append(conn, entry)
        history.set_counters(conn, revision, seq)
        conn.execute("COMMIT")
    except BaseException as exc:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        _restore_memory(project, conn, [change.key for change in changes])
        raise ProtocolError(ErrorCode.INTERNAL, f"could not record the change: {exc}") from exc
    project.revision = revision
    project.history_cursor = seq
    project.cursor_revision = revision
    _mark(project)
    session.pending_change = _describe(revision, changes)


def _restore_memory(project: ProjectState, conn: sqlite3.Connection, keys: list[RowKey]) -> None:
    """After a failed commit, memory takes the file's rows back. If even that fails, memory and the working
    copy
    can differ, so the copy is marked stale: the next write rewrites it from memory (never silently
    dropped)."""
    try:
        for key in keys:
            _prepare_key(project, conn, key)()
    except Exception:
        project.working_copy_stale = True
        project.dirty = True


def untracked_plan(project: ProjectState, method: str, snapshot: Snapshot) -> UntrackedPlan:
    """The untracked entry for a change that was not made by a command, and the document to write with it. The
    journal's counters are not touched here: they move only once the write has succeeded
    (`finish_untracked`)."""
    cursor = project.history_cursor
    revision = project.revision + 1
    entry = history.Entry(
        seq=cursor + 1,
        command=method,
        params="{}",
        label=UNTRACKED_LABELS.get(method, method),
        time=_now(),
        origin=REQUEST_ORIGIN.get(),
        variant_id=None,
        change_set=history.untracked_change_set(method),
        revision=revision,
    )
    # the project row the write holds carries the counters the entry moves to, so a reopen finds the cursor
    # where the journal has it
    document = replace(snapshot(project), revision=revision, history_cursor=entry.seq)
    return UntrackedPlan(entry=entry, document=document, drop_after=cursor)


def write_untracked(working: WorkingCopy, plan: UntrackedPlan) -> None:
    """Blocking, on a worker thread: the working copy is written in full with the entry appended. A failure
    raises, and the copy is left as it was (one transaction)."""
    conn = working.connect()
    try:
        working.write_all(conn, plan.document, _now(), entry=plan.entry, drop_after=plan.drop_after)
    finally:
        conn.close()


def flush_working(working: WorkingCopy, document: ProjectDocument) -> None:
    """Blocking, on a worker thread: the working copy is written in full from memory, with no entry, so it
    holds what the session shows again (after a failed write). The journal is kept."""
    conn = working.connect()
    try:
        working.write_all(conn, document, _now())
    finally:
        conn.close()


def finish_untracked(session: Session, project: ProjectState, plan: UntrackedPlan) -> None:
    """After a successful write of `plan`: the counters move to the entry, and the project is unsaved."""
    project.revision = plan.entry.revision
    project.history_cursor = plan.entry.seq
    project.cursor_revision = plan.entry.revision
    _mark(project)
    session.pending_change = DocumentChange(revision=plan.entry.revision, full=True)


def mark_stale(session: Session, project: ProjectState) -> None:
    """After a failed write of an untracked change: memory holds the change, the working copy does not, and
    the
    counters stay where they were (no gap). The project is unsaved; the copy is rewritten from memory before
    anything else writes it."""
    project.working_copy_stale = True
    project.dirty = True
    session.pending_change = DocumentChange(revision=project.revision, full=True)


def history_entries(project: ProjectState) -> tuple[history.Entry, ...]:
    """The journal of the project, read from its working copy."""
    working = _working(project)
    conn = working.connect()
    try:
        return history.entries(conn)
    finally:
        conn.close()


def history_summaries(project: ProjectState) -> tuple[history.Summary, ...]:
    """The journal's listing: seq, label, time and origin, never a change set (T-166 B1)."""
    working = _working(project)
    conn = working.connect()
    try:
        return history.summaries(conn)
    finally:
        conn.close()


def undo(session: Session, project: ProjectState) -> dict[str, Any]:
    """Apply the current entry's before-images (ADR 0013 §4). Refused when nothing is applied, or when the
    entry is untracked: the journal then stops there."""
    cursor = project.history_cursor
    if cursor == 0:
        raise ProtocolError(ErrorCode.BAD_PARAMS, "there is nothing to undo")
    entry = _entry(project, cursor)
    if entry.untracked:
        raise ProtocolError(
            ErrorCode.BAD_PARAMS,
            f"'{entry.label}' cannot be undone: it was not made by a command, "
            "and undoing it is not supported yet",
        )
    changes = recorder.decode(entry.change_set)
    position = revision_at(_working(project), cursor - 1)
    _step(session, project, changes, side="before", cursor=cursor - 1, position_revision=position)
    return _step_result(project)


def redo(session: Session, project: ProjectState) -> dict[str, Any]:
    """Re-apply the next entry's after-images."""
    nxt = project.history_cursor + 1
    if not _has_entry(project, nxt):
        raise ProtocolError(ErrorCode.BAD_PARAMS, "there is nothing to redo")
    entry = _entry(project, nxt)
    if entry.untracked:
        raise ProtocolError(ErrorCode.BAD_PARAMS, f"'{entry.label}' cannot be redone")
    changes = recorder.decode(entry.change_set)
    _step(session, project, changes, side="after", cursor=nxt, position_revision=entry.revision)
    return _step_result(project)


def _entry(project: ProjectState, seq: int) -> history.Entry:
    working = _working(project)
    conn = working.connect()
    try:
        entry = history.get(conn, seq)
    finally:
        conn.close()
    if entry is None:
        raise ProtocolError(ErrorCode.INTERNAL, f"the history has no entry {seq}")
    return entry


def _has_entry(project: ProjectState, seq: int) -> bool:
    working = _working(project)
    conn = working.connect()
    try:
        return history.get(conn, seq) is not None
    finally:
        conn.close()


def _step(
    session: Session,
    project: ProjectState,
    changes: tuple[Change, ...],
    *,
    side: str,
    cursor: int,
    position_revision: int,
) -> None:
    """Write one side of each change to the working copy, move the cursor and count the revision. The touched
    rows are decoded inside the same transaction, before it commits, and memory takes them only after the
    commit. A decode failure rolls the whole step back and leaves memory, the cursor and the copy as they
    were. `position_revision` is the revision of the entry the cursor now points to."""
    conn = _working(project).open()
    revision = project.revision + 1
    keys = [change.key for change in changes]
    conn.execute("BEGIN IMMEDIATE")
    try:
        recorder.apply_all(
            conn, [(change.key, change.before if side == "before" else change.after) for change in changes]
        )
        swaps = [_prepare_key(project, conn, key) for key in keys]
        history.set_counters(conn, revision, cursor)
        conn.execute("COMMIT")
    except BaseException as exc:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise ProtocolError(ErrorCode.INTERNAL, f"could not step the history: {exc}") from exc
    for swap in swaps:
        swap()
    project.revision = revision
    project.history_cursor = cursor
    project.cursor_revision = position_revision
    _mark(project)
    session.pending_change = _describe(revision, changes)


def _step_result(project: ProjectState) -> dict[str, Any]:
    return {"revision": project.revision, "cursor": project.history_cursor}


def load_key(project: ProjectState, conn: sqlite3.Connection, key: RowKey) -> None:
    """Load one row group from the working copy into the in-memory project (ADR 0013 §2)."""
    _prepare_key(project, conn, key)()


def _prepare_key(project: ProjectState, conn: sqlite3.Connection, key: RowKey) -> Callable[[], None]:
    """Decode one row group from the working copy and return the step that puts it into memory. Everything
    that
    can fail happens here; the returned step does not fail, so it can run after a commit."""
    group, identity = key
    if group == VARIANT:
        record = coypub.read_variant(conn, identity)
        if record is None:
            return lambda: _drop_variant(project, identity)
        return lambda: _put_variant(project, record)
    if group == STAGE:
        stage = coypub.read_stage(conn, identity)
        if stage is None:
            return lambda: _drop_stage(project, identity)
        return lambda: _put_stage(project, stage)
    if group == ENTITY:
        design = design_tables.read_design_row(conn, identity)
        if design is not None:
            _check_design(design)
            return lambda: _put_design(project, design)
        row = coypub.read_entity(conn, identity)
        if row is None:
            return lambda: _drop_entity(project, identity)
        kind, parent, text = row
        blobs = coypub.read_blob_prefix(conn, project.name, f"{identity}/")
        value = coypub.decode_entity(project.name, identity, kind, parent, text, blobs, project.sources)
        _check_entity(project, value)
        return lambda: _put_entity(project, identity, value)
    if group == SOURCE:
        row = conn.execute("SELECT data FROM source_dataset WHERE id = ?", (identity,)).fetchone()
        entry = project.sources.get(identity)
        if row is None or entry is None:
            raise ProtocolError(ErrorCode.INTERNAL, "a change removed a source, which is not undoable yet")
        stored = coypub.decode_source(project.name, identity, row[0], entry.files, INSTALLED)
        return lambda: _apply_source(project, identity, stored)
    raise ProtocolError(ErrorCode.INTERNAL, f"no row group '{group}'")


def _check_design(row: DesignRow) -> None:
    """An alignment design's row must decode (T-173): refused before any commit, so a step never fails after
    it. The session decodes the row again when it serves the design, from the row it holds."""
    if row.kind != migrations.ALIGNMENT_DESIGN_KIND:
        return
    try:
        coypub.stored_design(row)
    except ValueError as exc:
        raise ProtocolError(ErrorCode.INTERNAL, f"design '{row.id}' does not decode: {exc}") from exc


def _put_design(project: ProjectState, row: DesignRow) -> None:
    project.design[row.id] = row


def _drop_variant(project: ProjectState, identity: str) -> None:
    project.variants = tuple(variant for variant in project.variants if variant.id != identity)


def _put_variant(project: ProjectState, record: VariantRecord) -> None:
    """Replace the variant with the same id in place, or append it: the order the session lists them in is
    kept."""
    if any(variant.id == record.id for variant in project.variants):
        project.variants = tuple(
            record if variant.id == record.id else variant for variant in project.variants
        )
    else:
        project.variants = (*project.variants, record)


def _drop_stage(project: ProjectState, identity: str) -> None:
    project.stages = tuple(stage for stage in project.stages if stage.id != identity)


def _put_stage(project: ProjectState, stage: StageRecord) -> None:
    if any(item.id == stage.id for item in project.stages):
        project.stages = tuple(stage if item.id == stage.id else item for item in project.stages)
    else:
        project.stages = (*project.stages, stage)


def _drop_entity(project: ProjectState, identity: str) -> None:
    if project.design.pop(identity, None) is not None:
        project.decoded_designs.pop(identity, None)
        project.evaluations.drop(identity)
    project.alignments.pop(identity, None)
    project.trainsets.pop(identity, None)
    project.runs.pop(identity, None)
    for entry in project.sources.values():
        if identity in entry.overrides:
            entry.overrides = {k: v for k, v in entry.overrides.items() if k != identity}
            entry.generation = next_generation()


def _check_entity(project: ProjectState, value: object) -> None:
    """A decoded entity the memory can hold: refused before any commit, so a step never fails after it."""
    if isinstance(value, StoredAlignment | Trainset | AlignmentEntry | StoredRun):
        return
    if isinstance(value, ObjectOverride) and value.source_id in project.sources:
        return
    raise ProtocolError(ErrorCode.INTERNAL, "a row decodes to a value this build does not hold")


def _put_entity(project: ProjectState, identity: str, value: object) -> None:
    if isinstance(value, StoredAlignment):
        project.alignments[identity] = AlignmentEntry(
            value.alignment, value.warnings, value.profile_idealised
        )
    elif isinstance(value, Trainset):
        project.trainsets[identity] = value
    elif isinstance(value, StoredRun):
        project.runs[identity] = RunEntry(
            value.run, value.source, value.alignment_id, value.trainset_id, value.attached_key
        )
    elif isinstance(value, ObjectOverride):
        for entry in project.sources.values():
            if identity in entry.overrides:
                entry.overrides = {k: v for k, v in entry.overrides.items() if k != identity}
                entry.generation = next_generation()
        owner = project.sources[value.source_id]
        owner.overrides = {**owner.overrides, identity: value}
        owner.generation = next_generation()


def _apply_source(project: ProjectState, source_id: str, stored: coypub.StoredSource) -> None:
    """Load a source's stored record into its entry. The entry keeps its origin (the full paths of a file) and
    its readers' results; only the record and the shown flag come from the file (T-166 B1)."""
    entry = project.sources[source_id]
    old_dataset, old_shown = entry.dataset, entry.shown
    entry.dataset = replace(stored.dataset, origin=old_dataset.origin)
    entry.shown = stored.shown
    apply_source_fields(project, source_id, old_dataset, old_shown)


def apply_source_fields(project: ProjectState, source_id: str, old_dataset: Any, old_shown: bool) -> None:
    """The caches a source's record and shown flag feed, after the entry holds the new values (T-157). A
    change
    of the surface model or of the shown flag rebuilds the terrain; a change of the shown flag rebuilds the
    imagery; an attribution change refreshes the attributions of a filled imagery cache. Shared by the source
    command and by undo and redo, so both leave the same caches."""
    entry = project.sources[source_id]
    new_dataset = entry.dataset
    surface_changed = old_dataset.settings.surface_model != new_dataset.settings.surface_model
    shown_changed = old_shown != entry.shown
    if (
        new_dataset.attribution != old_dataset.attribution
        and project.imagery.layers is not None
        and source_id in project.imagery.attributions
    ):
        project.imagery.attributions[source_id] = new_dataset.attribution  # the filled cache, in place
    if old_dataset.kind == SourceKind.TERRAIN and (surface_changed or shown_changed):
        project.invalidate_terrain()
    elif old_dataset.kind == SourceKind.IMAGERY and shown_changed:
        project.invalidate_imagery()


def _describe(revision: int, changes: tuple[Change, ...]) -> DocumentChange:
    """What the changes did to the entities, for `document.changed` (contract item 5)."""
    added: list[str] = []
    changed: list[str] = []
    removed: list[str] = []
    sources: list[str] = []
    full = False
    for change in changes:
        group, identity = change.key
        if group not in (ENTITY, SOURCE):
            full = True  # a variant or a stage is not an entity: the client reloads what it shows
            continue
        table = "entity" if group == ENTITY else "source_dataset"
        existed = any(image[0] == table for image in change.before)
        exists = any(image[0] == table for image in change.after)
        if group == SOURCE:
            sources.append(identity)
        else:
            parent = _parent_of(change.after) or _parent_of(change.before)
            if parent is not None and _is_override(change):
                sources.append(parent)
        if exists and not existed:
            added.append(identity)
        elif existed and not exists:
            removed.append(identity)
        elif existed and exists:
            changed.append(identity)
    return DocumentChange(
        revision=revision,
        added=tuple(added),
        changed=tuple(changed),
        removed=tuple(removed),
        sources=tuple(dict.fromkeys(sources)),
        full=full,
    )


def _parent_of(images: tuple[recorder.RowImage, ...]) -> str | None:
    for table, columns, values in images:
        if table == "entity" and "parent" in columns:
            return values[columns.index("parent")]
    return None


def _is_override(change: Change) -> bool:
    for table, columns, values in change.after + change.before:
        if table == "entity" and "kind" in columns and values[columns.index("kind")] == coypub.OVERRIDE_KIND:
            return True
    return False
