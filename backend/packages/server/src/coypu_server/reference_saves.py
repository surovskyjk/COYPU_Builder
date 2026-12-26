"""A save of a project with linked files (T-312, ADR 0032, points 2 and 3): the links get their text for the
folder the project is saved to, and the bytes a linked file holds now are left out of the project.

Everything is done on the copy that becomes the user's file. Only when that has replaced the target do the
working copy and memory follow, so a save that fails has changed neither, and has taken no bytes away.
"""

from __future__ import annotations

import logging
import sqlite3
from collections.abc import Mapping
from contextlib import closing
from dataclasses import dataclass, replace
from pathlib import Path

from coypu_document import link_rows
from coypu_document.store import StoredFile
from coypu_document.working_copy import WorkingCopy
from coypu_kernel.messages import keyed
from coypu_protocol.messages import ErrorCode
from coypu_server import reference_files, reference_steps
from coypu_server.message_keys import MESSAGES, refusal
from coypu_server.reference_files import FileKey, LinkContext, file_key
from coypu_server.session import ProjectState

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class ProjectLinks:
    """The project's links, copied on the event loop."""

    project_id: str
    path: str | None
    files: tuple[StoredFile, ...]


@dataclass(frozen=True)
class Moved:
    """What a save changed: the new links by the old, and whether the working copy still has the old text."""

    links: Mapping[FileKey, StoredFile]
    stale: bool


def links_of(project: ProjectState) -> ProjectLinks | None:
    files = tuple(file for entry in project.sources.values() for file in entry.files if file.linked)
    return ProjectLinks(project.project_id, project.path, files) if files else None


def publish(working: WorkingCopy, target: Path, saved_at: str, linked: ProjectLinks) -> Moved:
    """Blocking: the save of a project with links."""
    old = reference_files.context_of(linked.project_id, linked.path)
    loose = reference_steps.linked_contents(old, _held(working, linked.files))
    if linked.path is not None and Path(linked.path).parent == target.parent:
        working.publish(target, target.stem, saved_at, loose=loose)
        _shrink(working, loose)
        return Moved({}, False)
    new = LinkContext(linked.project_id, target.parent, old.settings)
    change, places, approved = reference_steps.relinker(old, new)
    links: dict[FileKey, StoredFile] = {}
    for file in linked.files:
        root, link = change(file.root, file.link, file.sha256, file.name)
        links[file_key(file)] = replace(file, root=root, link=link)
    try:  # before the save: a place that only the settings know must not be lost to the project
        reference_steps.learn(places, approved)
    except OSError as exc:
        text = exc.strerror or type(exc).__name__
        raise refusal(ErrorCode.INTERNAL, keyed(MESSAGES, "reference.settings_failed", reason=text)) from exc
    working.publish(target, target.stem, saved_at, loose=loose, relink=change)
    stale = False
    try:
        working.relink(change)
        reference_steps.learn(places, approved)  # those of the history's links too
    except (sqlite3.Error, OSError) as exc:
        log.warning("the links of the session were not renewed: %s", type(exc).__name__)
        stale = True
    _shrink(working, loose)
    return Moved(links, stale)


def _held(working: WorkingCopy, files: tuple[StoredFile, ...]) -> list[StoredFile]:
    """The linked files whose bytes the project still holds, from before they were linked. Only these are
    looked at, so the save of a project that was linked from the start waits for no drive."""
    with closing(working.connect()) as conn:
        absent = set(link_rows.missing_bodies(conn, (file.sha256 for file in files)))
    return [file for file in files if file.sha256 not in absent]


def _shrink(working: WorkingCopy, loose: set[str]) -> None:
    """The working copy becomes as small as the file. It is a temporary file: a failure costs its size
    only."""
    if not loose:
        return
    try:
        working.sweep(loose)
        working.checkpoint("TRUNCATE")
    except sqlite3.Error as exc:
        log.warning("the working copy was not made smaller: %s", type(exc).__name__)


def settle(project: ProjectState, moved: Moved) -> None:
    """On the event loop, after the save: memory takes the links the file holds now."""
    for entry in project.sources.values():
        entry.files = tuple(moved.links.get(file_key(f), f) if f.linked else f for f in entry.files)
    for key, file in moved.links.items():
        state = project.references.get(key)
        if state is not None:
            project.references[file_key(file)] = state
    if moved.stale:
        project.working_copy_stale = True
