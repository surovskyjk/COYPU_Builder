"""The command registry and engine (ADR 0013, T-166 B1 and B2).

A command is a change to the document with a name (its IPC method), typed parameters, a label and an executor.
The executor changes the session's in-memory project and returns its result with the row groups it touched.
`run` then records the change in the working copy: `commit` reads the before-images from the working
copy, which still holds the state before the command, serialises the after-images from the changed memory,
writes the arrays and file bodies they name beside them, and writes the history entry, all in one
transaction (ADR 0014 §2).

An import and a source removal are commands too (T-166 B2), but their executors are coroutines: their handlers
change memory and call `record_async` with the row groups they touched, which commits on a worker thread.

`group(label)` makes several commands one history entry, with one undo (T-166 B2): the commands inside run in
memory, and their groups are recorded together when the block ends.

Undo, redo and the restore after a failed commit are in `steps`: no command code runs on them.
A change that was not made by a command and has no inverse is recorded as an untracked entry
(`untracked_plan`): the working copy is written in full, on a worker thread, and the entry can be seen but
not undone.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import AsyncIterator, Awaitable, Callable, Iterable
from contextlib import asynccontextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from typing import Any

from coypu_document import coypub, history, recorder
from coypu_document.coypub import ProjectDocument
from coypu_document.recorder import (
    ENTITY,
    PROJECT,
    SETTING,
    SOURCE,
    SOURCE_FILES,
    SOURCE_OBJECTS,
    STAGE,
    VARIANT,
    WBS,
    Change,
    RowKey,
)
from coypu_document.working_copy import WorkingCopy
from coypu_protocol.messages import ErrorCode
from coypu_server import check_view, features, steps
from coypu_server.errors import ProtocolError
from coypu_server.session import ProjectState, Session

CommandOutcome = tuple[dict[str, Any], frozenset[RowKey]]
"""An executor's answer: the reply of the method, and the row groups it touched (ADR 0013 §1). A reply may
carry the key `SPANS_KEY`: the changed spans of a design edit, which `run` moves into `document.changed` and
takes out of the reply."""
SPANS_KEY = "_spans"
CORRIDOR_SPANS_KEY = "_corridor_spans"
"""A reply may carry this key too: station ranges whose corridor sections a command changed without changing
the design (a structure placed, moved or deleted, or followed through an edit; T-195). `run` takes it out of
the reply and adds the ranges to the corridor builds' spans, so the next build rebuilds them."""
JOURNAL_KEY = "_journal"
"""A reply may carry this key too: params the history keeps beside the request's (T-330). A command that read
something no step of a recipe makes, such as a built corridor, keeps in them what it read, and takes them when
the step runs again (ADR 0028 §3). `run` takes the key out of the reply. `id_scope.DERIVED_PARAMS` names these
params."""
LIVE_CHECKS_PREFIX = (
    "design.",
    "junction.place",
    "junction.set",
    "junction.delete",
    *check_view.OBJECT_COMMANDS,
)
"""The commands whose reply carries the live checks on their span (T-189, ADR 0021 §4): every design
command, and the junction commands that move designs (integration 8), by the start of their names."""
CHECKS_KEY = "checks"
Executor = Callable[[Session, ProjectState, Any], CommandOutcome]
"""A command's executor: it changes the project and returns its outcome."""
Snapshot = Callable[[ProjectState], ProjectDocument]
"""The document of a project as the writer sees it (`handlers._document_of`)."""
Offload = Callable[..., Awaitable[Any]]
"""Runs a blocking function on a worker thread and awaits it (`handlers._offload`, bound to the session)."""

REQUEST_ORIGIN: ContextVar[str] = ContextVar("coypu_request_origin", default="app")
"""Who sent the request being handled: `"mcp"` for an MCP connection, `"app"` otherwise. The journal
records it (T-166 B1). The request's task sets it in `app._dispatch`."""

UNTRACKED_LABELS = {
    "import.landxml": "Import LandXML",
    "import.coypu": "Import COYPU project",
    "import.kinematics": "Import kinematics",
    "import.run": "Import a source",
    "source.remove": "Remove a source",
}
"""The label of an untracked change, by the method that made it (T-166 B1). The imports and
`source.remove` are commands since T-166 B2, so their labels are the commands' own; the table is kept for a
method that is untracked, and for the entries of a file from T-166 B1."""


@dataclass(frozen=True)
class Command:
    name: str
    params: type
    label: Callable[[Any], str]
    execute: Executor
    private: frozenset[str] = frozenset()  # the params the history does not keep, such as a file's path


COMMANDS: dict[str, Command] = {}


def command(
    name: str, params: type, label: Callable[[Any], str], private: frozenset[str] = frozenset()
) -> Callable[[Executor], Executor]:
    """Register `execute` as the command `name`: its IPC method, its params type, its history label and the
    params the history leaves out (T-278)."""

    def register(execute: Executor) -> Executor:
        COMMANDS[name] = Command(name, params, label, execute, private)
        return execute

    return register


RECORDED_METHODS = frozenset(
    {"import.landxml", "import.coypu", "import.kinematics", "import.run", "source.remove", "model.import"}
)
"""The commands whose executor is a coroutine (T-166 B2): an import (a model's too, T-192) and a source
removal. Their handlers change memory and record the groups they touched through `record_async`, so they are
never untracked."""


def is_command(method: str) -> bool:
    entry = features.FEATURE_HANDLERS.get(method)  # a command of a feature module, known before its import
    return method in COMMANDS or method in RECORDED_METHODS or (entry is not None and entry.command)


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
class Plan:
    """One history entry to record: the commands it names, its parameters and label, the groups it touches
    and the document they are read from. `seq` and `revision` are the entry's position and the revision a
    commit gives it."""

    names: tuple[str, ...]
    params: str
    label: str
    origin: str
    keys: frozenset[RowKey]
    document: ProjectDocument
    cursor: int
    seq: int
    revision: int
    time: str
    variant_id: str | None = None  # the variant active when the entry was made (ADR 0014 §4, T-231 B)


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


def make_plan(
    project: ProjectState,
    *,
    names: tuple[str, ...],
    params: str,
    label: str,
    keys: frozenset[RowKey],
    document: ProjectDocument,
) -> Plan:
    """The plan of one entry that changes `keys`, taken from the project's counters. The counters move
    only when a commit writes the entry (`finish`)."""
    cursor = project.history_cursor
    return Plan(
        names=names,
        params=params,
        label=label,
        origin=REQUEST_ORIGIN.get(),
        keys=keys,
        document=document,
        cursor=cursor,
        seq=cursor + 1,
        revision=project.revision + 1,
        time=_now(),
        variant_id=project.active_variant_id(),
    )


def commit(conn: sqlite3.Connection, plan: Plan) -> tuple[Change, ...]:
    """Records the plan in one transaction on `conn`: the changed groups, the arrays and file bodies they
    name, the entry, and the counters. Returns the changes; none (and no entry) when the groups did not
    change. Blocking: it runs on the event loop for a command and on a worker thread for an import."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        changes = recorder.make_changes(conn, plan.document, plan.keys)
        if changes:
            recorder.write_side_channel(conn, changes)
            # a new change after an undo drops the entries beyond the cursor
            history.delete_after(conn, plan.cursor)
            recorder.apply_all(conn, ((change.key, change.after) for change in changes))
            history.append(
                conn,
                history.Entry(
                    seq=plan.seq,
                    command=",".join(plan.names),
                    params=plan.params,
                    label=plan.label,
                    time=plan.time,
                    origin=plan.origin,
                    variant_id=plan.variant_id,
                    change_set=recorder.encode(changes),
                    revision=plan.revision,
                ),
            )
            history.set_counters(conn, plan.revision, plan.seq)
        conn.execute("COMMIT")
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    return changes


def finish(session: Session, project: ProjectState, plan: Plan, changes: tuple[Change, ...]) -> None:
    """After a commit that wrote `changes`: the counters move to the entry, and the project is unsaved.
    Nothing moves when nothing was written."""
    if not changes:
        return
    project.revision = plan.revision
    project.history_cursor = plan.seq
    project.cursor_revision = plan.revision
    _mark(project)
    session.pending_change = _describe(plan.revision, changes)


def commit_blocking(working: WorkingCopy, plan: Plan) -> tuple[Change, ...]:
    """Blocking, on a worker thread: `commit` on a connection of its own (sqlite connections do not cross
    threads)."""
    conn = working.connect()
    try:
        return commit(conn, plan)
    finally:
        conn.close()


def mark_position(project: ProjectState) -> None:
    _mark(project)


def _restore(project: ProjectState, keys: Iterable[RowKey]) -> None:
    """After a failed commit, memory takes the rows the working copy holds for `keys` back (T-166 B1, item
    A2). If even that fails, memory and the working copy can differ, so the copy is marked stale and the next
    write rewrites it from memory (never silently dropped)."""
    try:
        install = steps.restore_blocking(_working(project), steps.view_of(project), list(keys))
        steps.apply_install(project, install)
    except Exception:
        project.working_copy_stale = True
        project.dirty = True


async def _restore_offloaded(project: ProjectState, keys: Iterable[RowKey], offload: Offload) -> None:
    """`_restore` with the reads on a worker thread: a source it brings back may run its reader."""
    try:
        install = await offload(steps.restore_blocking, _working(project), steps.view_of(project), list(keys))
        steps.apply_install(project, install)
    except Exception:
        project.working_copy_stale = True
        project.dirty = True


def _failure(project: ProjectState, exc: BaseException, document: ProjectDocument) -> ProtocolError:
    """The refusal of a commit that failed, without the working copy's path (review decision 9). A text the
    file cannot store is named by its field, never shown, as a save named it before T-166 B2 wrote each
    change when it is made; a refusal of the writer's guards (`coypub`) is given without its save wording."""
    if isinstance(exc, UnicodeEncodeError):
        text = f"{coypub.unstorable_field(document)} holds a character the file cannot store"
    else:
        text = (str(exc) or type(exc).__name__).removeprefix("could not save: ")
    if project.store is not None:
        text = project.store.scrub(text)
    return ProtocolError(ErrorCode.INTERNAL, f"could not record the change: {text[:300]}")


def record(session: Session, project: ProjectState, plan: Plan) -> None:
    """Commits `plan` on the event loop, with the session's own connection. A failure restores memory from the
    working copy and raises (T-166 B1, item A2)."""
    conn = _working(project).open()
    try:
        changes = commit(conn, plan)
    except BaseException as exc:
        _restore(project, plan.keys)
        raise _failure(project, exc, plan.document) from exc
    finish(session, project, plan, changes)


async def record_offloaded(session: Session, project: ProjectState, plan: Plan, offload: Offload) -> None:
    """Commits `plan` on a worker thread, with a connection of its own: an import's change writes its file
    bodies. A failure restores memory from the working copy and raises, so the reply is an error and the
    history does not move (T-166 B2)."""
    working = _working(project)
    try:
        changes = await offload(commit_blocking, working, plan)
    except Exception as exc:
        await _restore_offloaded(project, plan.keys, offload)
        raise _failure(project, exc, plan.document) from exc
    finish(session, project, plan, changes)


async def record_async(
    session: Session,
    project: ProjectState,
    *,
    name: str,
    params: dict[str, Any] | None,
    label: str,
    keys: Iterable[RowKey],
    snapshot: Snapshot,
    offload: Offload,
) -> None:
    """Records a change a coroutine command made in memory (an import, a source removal: T-166 B2) as one
    history entry, keyed by the row groups it touched. Inside `group`, the change joins the group's entry
    instead."""
    keys = frozenset(keys)
    if not keys:
        return
    text = json.dumps(params or {}, sort_keys=True, ensure_ascii=False)
    open_group = _OPEN_GROUP.get()
    if open_group is not None:
        open_group.add(name, text, keys, session, project, snapshot, offload)
        return
    plan = make_plan(project, names=(name,), params=text, label=label, keys=keys, document=snapshot(project))
    await record_offloaded(session, project, plan, offload)


def run(
    session: Session,
    project: ProjectState,
    cmd: Command,
    req: Any,
    raw: dict[str, Any] | None,
    snapshot: Snapshot,
) -> dict[str, Any]:
    """Execute `cmd` on the project and record what it changed. Returns the command's result. The caller has
    settled a stale working copy first (`handlers.settle_working`). Inside `group`, the change joins the
    group's entry instead."""
    result, keys = cmd.execute(session, project, req)
    spans: tuple[SpanChange, ...] = tuple(result.pop(SPANS_KEY, ()))
    corridor_spans: tuple[SpanChange, ...] = tuple(result.pop(CORRIDOR_SPANS_KEY, ()))
    derived: dict[str, Any] = result.pop(JOURNAL_KEY, {})
    if not keys:
        return result
    kept = {key: value for key, value in (raw or {}).items() if key not in cmd.private} | derived
    params = json.dumps(kept, sort_keys=True, ensure_ascii=False)
    group_open = _OPEN_GROUP.get()
    if group_open is not None:
        group_open.add(cmd.name, params, frozenset(keys), session, project, snapshot, None)
        group_open.spans.extend(spans)
        group_open.corridor_spans.extend(corridor_spans)
        return _with_live_checks(project, cmd, result, spans, keys)
    plan = make_plan(
        project,
        names=(cmd.name,),
        params=params,
        label=cmd.label(req),
        keys=frozenset(keys),
        document=snapshot(project),
    )
    record(session, project, plan)
    if project.revision == plan.revision and "revision" in result:  # the commit wrote an entry
        result["revision"] = project.revision  # the reply names the revision the commit made
    _committed_spans(session, project, plan, spans, corridor_spans)
    return _with_live_checks(project, cmd, result, spans, keys)


def _committed_spans(
    session: Session,
    project: ProjectState,
    plan: Plan,
    spans: tuple[SpanChange, ...],
    corridor_spans: tuple[SpanChange, ...] = (),
) -> None:
    """After the commit of `plan`, a single command's or a whole group's (T-200): when it wrote an entry, its
    changed spans go into `document.changed`, and into the corridor builds of their designs, whose next build
    reuses what lies outside them (T-179); the ranges of the structures it placed, changed or moved go into
    those builds too, so they are rebuilt (T-195)."""
    if project.revision != plan.revision:
        return
    if spans and session.pending_change is not None:
        session.pending_change = replace(session.pending_change, spans=spans)
    for span in (*spans, *corridor_spans):
        build = project.corridors.get(span.alignment_id)
        if build is not None:
            build.spans.append(span)


def _with_live_checks(
    project: ProjectState,
    cmd: Command,
    result: dict[str, Any],
    spans: tuple[SpanChange, ...],
    keys: Iterable[RowKey],
) -> dict[str, Any]:
    """A design command's reply with the live checks on its span (T-189): the span-local checks run after the
    change, on the spans the command changed, inside its commit path. A placement, generator or structure
    command's span is the ranges of the objects it touched (T-203)."""
    if cmd.name.startswith(LIVE_CHECKS_PREFIX):
        if cmd.name.startswith(check_view.OBJECT_COMMANDS):
            result[CHECKS_KEY] = check_view.live(project, spans, keys, objects=True)
        else:
            result[CHECKS_KEY] = check_view.live(project, spans, keys)
    return result


@dataclass
class _Group:
    """The commands of one `group` block: their groups, their names and the spans of their design edits,
    recorded as one entry when it ends."""

    label: str
    names: list[str] = field(default_factory=list)
    params: list[str] = field(default_factory=list)
    keys: set[RowKey] = field(default_factory=set)
    spans: list[SpanChange] = field(default_factory=list)
    corridor_spans: list[SpanChange] = field(default_factory=list)
    session: Session | None = None
    project: ProjectState | None = None
    snapshot: Snapshot | None = None
    offload: Offload | None = None

    def add(
        self,
        name: str,
        params: str,
        keys: frozenset[RowKey],
        session: Session,
        project: ProjectState,
        snapshot: Snapshot,
        offload: Offload | None,
    ) -> None:
        if self.project is not None and self.project is not project:
            raise ProtocolError(ErrorCode.INTERNAL, "a group holds the commands of one project")
        self.names.append(name)
        self.params.append(params)
        self.keys |= keys
        self.session, self.project, self.snapshot = session, project, snapshot
        self.offload = self.offload or offload


_OPEN_GROUP: ContextVar[_Group | None] = ContextVar("coypu_command_group", default=None)


@asynccontextmanager
async def group(label: str) -> AsyncIterator[None]:
    """Several commands as one history entry under `label`, with one undo (ADR 0013 §3, T-166 B2):
    `async with commands.group(label): ...`.

    The commands inside change memory as usual. When the block ends without an error, the groups they
    touched are committed together, read once before and once after, so the entry's change set is the block's
    whole change. An error in the block restores memory from the working copy, which still holds the state
    before the block, and nothing is recorded. A group inside a group joins the outer one."""
    if _OPEN_GROUP.get() is not None:
        yield
        return
    open_group = _Group(label)
    token = _OPEN_GROUP.set(open_group)
    try:
        yield
    except BaseException:
        _OPEN_GROUP.reset(token)
        if open_group.project is not None and open_group.keys:
            if open_group.offload is not None:
                await _restore_offloaded(open_group.project, open_group.keys, open_group.offload)
            else:
                _restore(open_group.project, open_group.keys)
        raise
    _OPEN_GROUP.reset(token)
    if open_group.project is None or not open_group.keys:
        return
    assert open_group.session is not None and open_group.snapshot is not None  # set with the project
    plan = make_plan(
        open_group.project,
        names=tuple(dict.fromkeys(open_group.names)),
        params=json.dumps(open_group.params, ensure_ascii=False),
        label=open_group.label,
        keys=frozenset(open_group.keys),
        document=open_group.snapshot(open_group.project),
    )
    if open_group.offload is not None:
        await record_offloaded(open_group.session, open_group.project, plan, open_group.offload)
    else:
        record(open_group.session, open_group.project, plan)
    _committed_spans(
        open_group.session,
        open_group.project,
        plan,
        tuple(open_group.spans),
        tuple(open_group.corridor_spans),
    )


def untracked_plan(project: ProjectState, method: str, snapshot: Snapshot) -> UntrackedPlan:
    """The untracked entry for a change that was not made by a command, and the document to write with
    it. The journal's counters are not touched here: they move only once the write has succeeded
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
        variant_id=project.active_variant_id(),
        change_set=history.untracked_change_set(method),
        revision=revision,
    )
    # the project row the write holds carries the counters the entry moves to, so a reopen finds the cursor
    # where the journal has it
    document = replace(snapshot(project), revision=revision, history_cursor=entry.seq)
    return UntrackedPlan(entry=entry, document=document, drop_after=cursor)


@dataclass(frozen=True)
class UntrackedPlan:
    """An untracked change ready to be written: its journal entry, the whole document, and the cursor it drops
    entries beyond (T-166 B1). Built on the event loop, written on a worker thread."""

    entry: history.Entry
    document: ProjectDocument
    drop_after: int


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
    the counters stay where they were (no gap). The project is unsaved; the copy is rewritten from memory
    before anything else writes it."""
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


def history_page(
    project: ProjectState, before_seq: int | None, limit: int
) -> tuple[tuple[history.PageEntry, ...], int]:
    """One page of the journal's listing and the journal's length (T-182): never a change set."""
    working = _working(project)
    conn = working.connect()
    try:
        return history.page(conn, before_seq, limit), history.count(conn)
    finally:
        conn.close()


def entries_between(project: ProjectState, low: int, high: int) -> tuple[history.Entry, ...]:
    """The journal's entries with `low < seq <= high`, oldest first, read in one connection (T-182)."""
    working = _working(project)
    conn = working.connect()
    try:
        read = (history.get(conn, seq) for seq in range(low + 1, high + 1))
        found = tuple(entry for entry in read if entry is not None)
    finally:
        conn.close()
    if len(found) != high - low:
        raise ProtocolError(ErrorCode.INTERNAL, f"the history has no entries {low + 1} to {high}")
    return found


def entry_at(project: ProjectState, seq: int) -> history.Entry:
    """The journal entry `seq`, read from the working copy; ProtocolError when the journal has no such
    entry."""
    working = _working(project)
    conn = working.connect()
    try:
        entry = history.get(conn, seq)
    finally:
        conn.close()
    if entry is None:
        raise ProtocolError(ErrorCode.INTERNAL, f"the history has no entry {seq}")
    return entry


def has_entry(project: ProjectState, seq: int) -> bool:
    working = _working(project)
    conn = working.connect()
    try:
        return history.get(conn, seq) is not None
    finally:
        conn.close()


def _describe(revision: int, changes: tuple[Change, ...]) -> DocumentChange:
    """What the changes did to the entities, for `document.changed` (contract item 5). A change to a
    source's objects or files names the source, so its cached tiles follow; a change to the project's place, a
    variant or a stage is not itemised (`full`), so the client re-places or reloads what it shows."""
    added: list[str] = []
    changed: list[str] = []
    removed: list[str] = []
    sources: list[str] = []
    full = False
    for change in changes:
        group, identity = change.key
        if group in (PROJECT, VARIANT, STAGE, WBS, SETTING):
            # the place, a variant, a stage, a WBS node or a setting is not an entity: the client
            # reloads what it shows
            full = True
            continue
        if group in (SOURCE, SOURCE_OBJECTS, SOURCE_FILES):
            sources.append(identity)
        if group == ENTITY:
            parent = _parent_of(change.after) or _parent_of(change.before)
            if parent is not None and _is_override(change):
                sources.append(parent)
        if group not in (ENTITY, SOURCE):
            continue
        table = "entity" if group == ENTITY else "source_dataset"
        existed = any(image[0] == table for image in change.before)
        exists = any(image[0] == table for image in change.after)
        if exists and not existed:
            added.append(identity)
        elif existed and not exists:
            removed.append(identity)
        elif existed and exists:
            changed.append(identity)
    return DocumentChange(
        revision=revision,
        added=tuple(dict.fromkeys(added)),
        changed=tuple(dict.fromkeys(changed)),
        removed=tuple(dict.fromkeys(removed)),
        sources=tuple(dict.fromkeys(sources)),
        full=full,
    )


def describe(revision: int, changes: tuple[Change, ...]) -> DocumentChange:
    return _describe(revision, changes)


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
