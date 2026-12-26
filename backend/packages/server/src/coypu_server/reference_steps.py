"""What a history step does about linked files (T-312, ADR 0032, points 4 and 5), on the step's worker
thread.

A save leaves out the bytes that a linked file holds, although a change set names them. An undo that needs
them takes them from the link when its content is still the recorded one, and is refused with the reason
otherwise: the step's transaction then rolls back, and nothing has changed. The same holds for a step to an
earlier content of a linked source: this computer's cache shows it, or its file does, or the step is refused.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Iterable, Mapping
from dataclasses import replace
from typing import TYPE_CHECKING, Any

from coypu_document import coypub, link_rows, link_settings, readings
from coypu_document.coypub import StoredReading, StoredSource
from coypu_document.links import PROJECT_ROOT
from coypu_document.store import StoredFile, quoted
from coypu_kernel.messages import MessageError, keyed
from coypu_protocol.messages import ErrorCode
from coypu_server import reference_files
from coypu_server.message_keys import MESSAGES, refusal
from coypu_server.reference_files import OK, FileState, LinkContext, Looker

if TYPE_CHECKING:
    from coypu_server.session import SourceEntry
    from coypu_server.steps import View


def _refused(stored: StoredSource, reason: MessageError) -> Exception:
    name = quoted(stored.dataset.name)
    text = reason.message
    return refusal(
        ErrorCode.BAD_PARAMS, keyed(MESSAGES, "reference.undo_needs_file", source=name, reason=text)
    )


def _look_everywhere(looker: Looker, ctx: LinkContext, file: StoredFile, places: list) -> FileState:
    """The first place that holds the content of `file` now: those the project names, then the one this
    computer's settings know. The last answer when none does."""
    known = [place for place in places if place.sha256 == file.sha256]
    rows = [replace(file, linked=True, name=p.name, root=p.root, link=p.link, body=None) for p in known]
    rows.append(replace(file, linked=True, root=None, link=None, body=None))
    state = reference_files.UNCHECKED_STATE
    for index, row in enumerate(rows):
        found = looker.look(row)
        if found.state == OK:
            return found
        if index == 0:
            state = found
    if ctx.folder is not None and state.state != OK:
        beside = replace(file, linked=True, root=PROJECT_ROOT, link=file.name, body=None)
        found = looker.look(beside)
        if found.state == OK:
            return found
    return state


def restored(conn: sqlite3.Connection, view: View, stored: StoredSource) -> StoredSource:
    """`stored` with everything a save left to a link put back in the working copy: the bodies of an embedded
    source, and its reading's products. A linked source gets its products from this computer's cache."""
    if not stored.files or stored.linked:
        return reference_files.with_cached_products(stored) if stored.linked else stored
    absent = set(link_rows.missing_bodies(conn, (file.body_key for file in stored.files)))
    if absent:
        places = link_rows.linked_places(conn, absent)
        ctx = reference_files.context_of(view.project_id, view.path)
        looker = Looker(ctx, reference_files.STEP_LIMIT_S)
        for file in stored.files:
            if file.body_key not in absent:
                continue
            found = _look_everywhere(looker, ctx, replace(file, sha256=file.body_key), places)
            if found.state != OK or found.path is None:
                raise _refused(stored, found.reason or keyed(MESSAGES, "reference.not_checked"))
            coypub.write_body(conn, replace(file, path=found.path))  # it hashes what it writes
        looker.finish()
    if stored.reading is None:
        return stored
    complete = reference_files.with_cached_products(stored)
    if complete is not stored and complete.reading is not None:
        added = {k: v for k, v in complete.reading.products.items() if k not in stored.reading.products}
        coypub.emit_rows(conn, coypub.product_images(StoredReading(complete.reading.text, added)))
    return complete


def _was_unavailable(view: View, source_id: str) -> bool:
    known = [entry for entry in (view.sources.get(source_id), *view.retired) if entry is not None]
    return any(entry.dataset.id == source_id and not entry.available for entry in known)


def reopened(
    reopen: Callable[..., Any],
    conn: sqlite3.Connection,
    view: View,
    stored: StoredSource,
    alignments: Mapping[str, Any],
    crs: Any,
    memo: dict[str, StoredFile],
) -> tuple[SourceEntry, Any]:
    """The rebuild of a source a step brings back (`handlers._reopen_source`). A linked source without a
    usable reading on this computer is read from its file, when that still has the recorded content;
    otherwise the step is refused, unless the source was not available before the step either."""
    entry, outcome = reopen(stored, alignments, crs, view.store, memo)
    if not stored.linked:
        if entry.reading is not None and entry.reading.products:  # read again: the project keeps the products
            coypub.emit_rows(conn, coypub.product_images(entry.reading))
        return entry, outcome
    if not entry.available:
        looker = Looker(reference_files.context_of(view.project_id, view.path), reference_files.STEP_LIMIT_S)
        states = looker.look_all(stored.dataset.format_id, stored.files)
        looker.finish()
        ready = reference_files.with_paths(stored.files, states)
        if ready is not None:
            entry, outcome = reopen(replace(stored, files=ready), alignments, crs, view.store, memo)
        elif not _was_unavailable(view, stored.dataset.id):
            reason = reference_files.worst(states.values()).reason
            raise _refused(stored, reason or keyed(MESSAGES, "reference.not_checked"))
    if entry.reading is not None and entry.reading.products:
        readings.put(entry.reading.products)
        entry.reading = entry.reading.bare()
    entry.files = reference_files.bare(stored.files)
    return entry, outcome


def linked_contents(ctx: LinkContext, files: Iterable[StoredFile]) -> set[str]:
    """The SHA-256 of each linked file that holds its recorded content now: what a save may leave to the
    links. The project may hold the only good copy, so each file is read whole. One that does not answer in
    its time, or has changed, gives nothing away, and its bytes stay."""
    looker = Looker(ctx, whole=True)
    contents = {file.sha256 for file in files if file.linked and looker.look(file).state == OK}
    looker.finish()
    return contents


def relinker(old: LinkContext, new: LinkContext) -> tuple[link_rows.Relink, dict[str, str], dict[str, None]]:
    """How a save to another folder gives the links their new text, and the places and approvals this
    computer's settings then need. A link that names a root stays; one that starts from the project's folder,
    or has no place in the project, is made anew for the new folder."""
    places: dict[str, str] = {}
    approved: dict[str, None] = {}

    def change(root: str | None, link: str | None, sha256: str, name: str) -> tuple[str | None, str | None]:
        if root is not None and root != PROJECT_ROOT:
            return root, link
        path, _base, _reason = reference_files.path_of(
            old, StoredFile(name, sha256, 0, linked=True, root=root, link=link)
        )
        if path is None:
            return root, link
        placed = reference_files.place(new, [StoredFile(name, sha256, 0, path=path, linked=True)], look=False)
        places.update(placed.places)
        approved.update(dict.fromkeys(placed.approved))
        return placed.files[0].root, placed.files[0].link

    return change, places, approved


def learn(places: Mapping[str, str], approved: Mapping[str, None]) -> None:
    def change(settings: link_settings.LinkSettings) -> None:
        settings.places.update(places)
        settings.approved.update(approved)

    if places or approved:
        link_settings.update(change)
