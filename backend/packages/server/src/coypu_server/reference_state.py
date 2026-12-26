"""The states of a session's linked files (T-312, ADR 0032, points 4 and 5): the check after an open and the
one a user asks for, and the reading of a source that opened without one.

An open answers first: a linked source shows this computer's stored reading, and its files are looked at only
then, off the event loop, each with a time limit. When a state changed, the session's connections get
`reference.changed`; when a source that was not available could be read, they get `document.changed` too, with
the revision the document has, since its content did not change.
"""

from __future__ import annotations

import asyncio
import logging
import sqlite3
from collections.abc import AsyncIterator, Callable, Collection, Mapping
from contextlib import asynccontextmanager, closing
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any

from coypu_document import coypub, readings
from coypu_document.coypub import StoredReading, StoredSource
from coypu_io_gis.sources.runner import reading_of
from coypu_kernel.crs import ProjectCRS
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.messages import keyed
from coypu_server import reference_files
from coypu_server.commands import DocumentChange
from coypu_server.message_keys import MESSAGES
from coypu_server.reference_files import FileKey, FileState, Looker
from coypu_server.session import ProjectState, Session, SourceEntry, check_job, links_path, report_progress

if TYPE_CHECKING:
    from coypu_document.store import ProjectStore

log = logging.getLogger(__name__)


def stored_source(entry: SourceEntry) -> StoredSource:
    """The rows' value of an entry, for a second read of it."""
    from coypu_server.handlers import _saved_warnings

    return StoredSource(
        coypub.names_only(entry.dataset),
        _saved_warnings(entry),
        entry.resolution_m,
        entry.files,
        entry.shown,
        entry.changes,
        entry.fetched_at,
        reading=entry.reading,
        info=entry.info,
    )


def whole_reading(
    entry: SourceEntry, crs: ProjectCRS | None, alignments: Mapping[str, Alignment]
) -> StoredReading | None:
    """Blocking: the reading of a linked source with its products, for a project that will hold them: from
    this computer's cache, else made from the payloads the session holds. Without either the record alone,
    and the source is read again from its embedded file."""
    reading = entry.reading
    if reading is None:
        return None
    named = reading.product_ids()
    found = readings.get(named)
    if len(found) == len(named):
        return StoredReading(reading.text, found)
    if not entry.available or crs is None:
        return reading
    return reading_of(entry.dataset, entry.payloads, entry.files, crs, alignments) or reading


def read_linked(
    reopen: Callable[..., Any], stored: StoredSource, states: dict[FileKey, FileState], arguments: tuple
) -> tuple[SourceEntry, Any]:
    """Blocking: a linked source without a usable reading on this computer, read from its files when each
    holds the recorded content, else unavailable with the reason of the worst of them."""
    ready = reference_files.with_paths(stored.files, states)
    if ready is not None:
        entry, outcome = reopen(replace(stored, files=ready), *arguments)
    else:
        worst = reference_files.worst(states.values())
        reason = worst.reason or keyed(MESSAGES, "reference.not_checked")
        text = keyed(MESSAGES, "reference.no_reading", reason=reason.message).message
        entry, outcome = reopen(replace(stored, damage=text), *arguments)
    if entry.reading is not None and entry.reading.products:
        readings.put(entry.reading.products)
        entry.reading = entry.reading.bare()
    entry.files = reference_files.bare(stored.files)
    return entry, outcome


@dataclass(frozen=True)
class _Loaded:
    entry: SourceEntry
    header: str | None  # the source's row, when a newer reader made another reading of the same content


def _load(
    stored: StoredSource, states: dict[FileKey, FileState], arguments: tuple, reopen: Callable[..., Any]
) -> _Loaded:
    entry, outcome = read_linked(reopen, stored, states, arguments)
    header = None
    if entry.available and outcome is not None:
        counts = outcome.reconciliation
        if counts.added or counts.changed or counts.removed:
            # another record of the same bytes: taking it changes the document, which only a command does
            text = keyed(MESSAGES, "reference.read_differently").message
            entry, _nothing = reopen(replace(stored, damage=text), *arguments)
            entry.files = stored.files
            return _Loaded(entry, None)
        entry.dataset = replace(entry.dataset, objects=stored.dataset.objects)
        old = None if stored.reading is None else stored.reading.text
        if entry.reading is not None and entry.reading.text != old:
            image = coypub.source_images(entry.dataset.id, replace(stored, reading=entry.reading))[0]
            header = image[2][image[1].index("data")]
    return _Loaded(entry, header)


def _write_headers(project: ProjectState, headers: dict[str, str]) -> None:
    """Blocking: the reading records of sources a newer reader read again, so the next open finds them in the
    cache. No history entry: what the source shows is the same."""
    if not headers or project.working is None or project.read_only:
        return
    try:
        with closing(project.working.connect()) as conn:
            for source_id, text in headers.items():
                conn.execute("UPDATE source_dataset SET data = ? WHERE id = ?", (text, source_id))
    except sqlite3.Error as exc:
        log.warning("a reading record was not kept: %s", type(exc).__name__)


@asynccontextmanager
async def _write_turn(session: Session) -> AsyncIterator[None]:
    """This task's turn in the session's write order, as a request that changes state has one (T-146 C)."""
    before = session.write_tail
    mine = asyncio.get_running_loop().create_future()
    session.write_tail = mine
    try:
        if before is not None and not before.done():
            await asyncio.wait([before])
        yield
    finally:
        if not mine.done():
            mine.set_result(None)


def linked_sources(
    project: ProjectState, source_ids: Collection[str] | None = None
) -> dict[str, SourceEntry]:
    return {
        source_id: entry
        for source_id, entry in project.sources.items()
        if any(file.linked for file in entry.files) and (source_ids is None or source_id in source_ids)
    }


@dataclass(frozen=True)
class Refreshed:
    changed: tuple[str, ...] = ()  # the sources with another state than before
    loaded: tuple[str, ...] = ()  # those that could be read now


async def refresh(session: Session, project: ProjectState, source_ids: Collection[str] | None) -> Refreshed:
    """Looks at the linked files of the named sources, or of all, and reads the sources that were not
    available and are now. Nothing is taken from a file with another content."""
    from coypu_server import handlers

    wanted = linked_sources(project, source_ids)
    if not wanted:
        return Refreshed()
    store: ProjectStore | None = project.store
    alignments = {alignment_id: entry.alignment for alignment_id, entry in project.alignments.items()}
    arguments = (alignments, project.crs, store, {})
    stored = {source_id: stored_source(entry) for source_id, entry in wanted.items()}
    project_id, path = project.project_id, links_path(project)

    def work() -> tuple[dict[str, dict[FileKey, FileState]], dict[str, _Loaded]]:
        looker = Looker(reference_files.context_of(project_id, path))
        found: dict[str, dict[FileKey, FileState]] = {}
        loaded: dict[str, _Loaded] = {}
        try:
            for done, (source_id, entry) in enumerate(wanted.items()):
                check_job()
                if session.ended:
                    break
                report_progress("checking", done, len(wanted))
                found[source_id] = looker.look_all(entry.dataset.format_id, entry.files)
                if not entry.available and store is not None:
                    loaded[source_id] = _load(
                        stored[source_id], found[source_id], arguments, handlers._reopen_source
                    )
        finally:
            looker.finish()
        return found, loaded

    if store is not None:
        store.pending += 1
    try:
        found, loaded = await asyncio.to_thread(work)
    finally:
        if store is not None:
            store.pending -= 1
    async with _write_turn(session):
        return await _install(session, project, wanted, found, loaded)


async def _install(
    session: Session,
    project: ProjectState,
    wanted: dict[str, SourceEntry],
    found: dict[str, dict[FileKey, FileState]],
    loaded: dict[str, _Loaded],
) -> Refreshed:
    """On the event loop: the states, and each source that could be read, unless the source was replaced
    while it was looked at."""
    from coypu_server import steps

    if session.project is not project:
        return Refreshed()
    changed: list[str] = []
    ready: list[str] = []
    headers: dict[str, str] = {}
    for source_id, entry in wanted.items():
        if source_id not in found or project.sources.get(source_id) is not entry:
            continue
        before = [_shown(project.references.get(key)) for key in found[source_id]]
        project.references.update(found[source_id])
        if before != [_shown(state) for state in found[source_id].values()]:
            changed.append(source_id)
        result = loaded.get(source_id)
        if result is None:
            continue
        if not result.entry.available:
            if entry.unavailable_reason != result.entry.unavailable_reason:
                entry.unavailable_reason = result.entry.unavailable_reason
                entry.warnings = result.entry.warnings
                entry.raised_on_open = result.entry.raised_on_open
                if source_id not in changed:
                    changed.append(source_id)
            continue
        fresh = result.entry
        fresh.overrides, fresh.changes, fresh.shown, fresh.info = (
            entry.overrides,
            entry.changes,
            entry.shown,
            entry.info,
        )
        project.sources[source_id] = fresh
        steps._invalidate(project, fresh.dataset.kind)
        ready.append(source_id)
        if source_id not in changed:
            changed.append(source_id)
        if result.header is not None:
            headers[source_id] = result.header
    if headers:
        await asyncio.to_thread(_write_headers, project, headers)
    return Refreshed(tuple(changed), tuple(ready))


def _shown(state: FileState | None) -> tuple[str, str | None]:
    state = reference_files.UNCHECKED_STATE if state is None else state
    return state.state, None if state.reason is None else state.reason.key


def loaded_change(project: ProjectState, loaded: tuple[str, ...]) -> DocumentChange | None:
    """What tells the clients to fetch the sources that could be read now."""
    return DocumentChange(revision=project.revision, changed=loaded, sources=loaded) if loaded else None


def watch_step(session: Session, project: ProjectState) -> None:
    """After an undo or a redo: files it brought back that this session never looked at are looked at once
    the step has answered."""
    if any(
        file.linked and reference_files.file_key(file) not in project.references
        for entry in project.sources.values()
        for file in entry.files
    ):
        session.pending_reference_check = True


def start_after_open(session: Session) -> None:
    """The check that follows an open's reply. It never fails the session: what it could not find out stays
    `unchecked`."""
    project = session.project
    if project is None or not linked_sources(project):
        return
    task = asyncio.get_running_loop().create_task(_check_after_open(session, project))
    session.reference_checks.add(task)  # the loop keeps only a weak reference to a task
    task.add_done_callback(session.reference_checks.discard)


async def _check_after_open(session: Session, project: ProjectState) -> None:
    from coypu_server import app

    try:
        result = await refresh(session, project, None)
    except Exception as exc:
        log.warning("the check of the linked files failed: %s", type(exc).__name__)
        return
    if session.ended or session.project is not project:
        return
    change = loaded_change(project, result.loaded)
    if change is not None:
        app._announce_document(session, change, None)
    if result.changed:
        app.announce_references(session, result.changed)
