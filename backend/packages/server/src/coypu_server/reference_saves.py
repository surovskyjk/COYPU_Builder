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
from typing import Any

from coypu_document import link_rows, links
from coypu_document.file_stamp import SaveGuard
from coypu_document.links import PROJECT_ROOT
from coypu_document.store import StoredFile
from coypu_document.working_copy import WorkingCopy
from coypu_kernel.messages import MessageError, keyed
from coypu_protocol.messages import ErrorCode
from coypu_server import reference_files, reference_steps
from coypu_server.message_keys import MESSAGES, refusal
from coypu_server.reference_files import FileKey, FileState, LinkContext, file_key
from coypu_server.session import ProjectState, links_path

log = logging.getLogger(__name__)
NAMED_AT_MOST = 5  # the files a warning names


@dataclass(frozen=True)
class ProjectLinks:
    """The project's links, copied on the event loop."""

    project_id: str
    path: str | None
    files: tuple[StoredFile, ...]


@dataclass(frozen=True)
class Moved:
    """What a save changed: the new links by the old, whether the working copy still has the old text, and
    what to tell the user about the files."""

    links: Mapping[FileKey, StoredFile]
    stale: bool
    warnings: tuple[MessageError, ...] = ()


class _Changed(Exception):
    """A linked file changed after the save had looked at it, before the project's file took its name."""


def _publish(
    working: WorkingCopy,
    target: Path,
    saved_at: str,
    held: Mapping[str, FileState],
    guard: SaveGuard,
    relink: link_rows.Relink | None = None,
) -> set[str]:
    """Publishes the project without the bodies of `held`. Each of their files is looked at once more just
    before the new file replaces the old one, and the project keeps the bodies of those that changed. Returns
    the contents it left to the links."""
    left = dict(held)
    while True:
        missed: set[str] = set()

        def still_there(left=left, missed=missed) -> None:
            missed.update(left.keys() - reference_steps.unchanged(left))
            if missed:
                raise _Changed

        try:
            working.publish(
                target,
                target.stem,
                saved_at,
                loose=set(left),
                relink=relink,
                before_replace=still_there if left else None,
                guard=guard,
            )
            return set(left)
        except _Changed:
            left = {sha256: state for sha256, state in left.items() if sha256 not in missed}


def links_of(project: ProjectState) -> ProjectLinks | None:
    files = tuple(file for entry in project.sources.values() for file in entry.files if file.linked)
    return ProjectLinks(project.project_id, links_path(project), files) if files else None


def publish(
    working: WorkingCopy, target: Path, saved_at: str, linked: ProjectLinks, guard: SaveGuard
) -> Moved:
    """Blocking: the save of a project with links."""
    old = reference_files.context_of(linked.project_id, linked.path)
    held = reference_steps.linked_contents(old, _held(working, linked.files))
    if linked.path is not None and Path(linked.path).parent == target.parent:
        _shrink(working, held, _publish(working, target, saved_at, held, guard))
        return Moved({}, False)
    new = LinkContext(linked.project_id, target.parent, old.settings)
    change, places, approved = reference_steps.relinker(old, new)
    renewed: dict[FileKey, StoredFile] = {}
    for file in linked.files:
        root, link = change(file.root, file.link, file.sha256, file.name)
        renewed[file_key(file)] = replace(file, root=root, link=link)
    try:  # before the save: a place that only the settings know must not be lost to the project
        reference_steps.learn(places, approved)
    except OSError as exc:
        text = exc.strerror or type(exc).__name__
        raise refusal(ErrorCode.INTERNAL, keyed(MESSAGES, "reference.settings_failed", reason=text)) from exc
    loose = _publish(working, target, saved_at, held, guard, change)
    stale = False
    try:
        working.relink(change)
        reference_steps.learn(places, approved)  # those of the history's links too
    except (sqlite3.Error, OSError) as exc:
        log.warning("the links of the session were not renewed: %s", type(exc).__name__)
        stale = True
    _shrink(working, held, loose)
    return Moved(renewed, stale, _left_behind(old, linked.files, target.parent))


def _left_behind(old: LinkContext, files: tuple[StoredFile, ...], folder: Path) -> tuple[MessageError, ...]:
    """What to say about linked files that lay with the project and do not lie with its new file."""
    if old.folder is None:
        return ()
    before, now = links.absolute(old.folder), links.absolute(folder)
    stay = []
    for file in files:
        path, _base, _reason = reference_files.path_of(old, file)
        if file.root == PROJECT_ROOT and path is not None:
            place = links.absolute(path)
            if place.is_relative_to(before) and not place.is_relative_to(now):
                stay.append(file.name)
    if not stay:
        return ()
    names = ", ".join(f"'{name}'" for name in stay[:NAMED_AT_MOST])
    names += "" if len(stay) <= NAMED_AT_MOST else f" (+{len(stay) - NAMED_AT_MOST})"
    return (keyed(MESSAGES, "reference.stays_behind", names=names),)


def _held(working: WorkingCopy, files: tuple[StoredFile, ...]) -> list[StoredFile]:
    """The linked files whose bytes the project still holds, from before they were linked. Only these are
    looked at, so the save of a project that was linked from the start waits for no drive."""
    with closing(working.connect()) as conn:
        absent = set(link_rows.missing_bodies(conn, (file.sha256 for file in files)))
    return [file for file in files if file.sha256 not in absent]


def _shrink(working: WorkingCopy, held: Mapping[str, FileState], loose: set[str]) -> None:
    """The working copy becomes as small as the file. It is a temporary file: a failure costs its size only.
    It keeps the bytes of a file that has changed since, and the next save puts them back."""
    loose = loose & reference_steps.unchanged({sha256: held[sha256] for sha256 in loose})
    if not loose:
        return
    try:
        working.sweep(loose)
        working.checkpoint("TRUNCATE")
    except sqlite3.Error as exc:
        log.warning("the working copy was not made smaller: %s", type(exc).__name__)


def say(info: dict[str, Any], moved: Moved) -> None:
    """Adds the save's warnings, with their keys, to its answer."""
    refs = list(info.get("warning_refs") or ())
    refs += [{"key": "", "args": {}, "message": text} for text in info["warnings"][len(refs) :]]
    for warning in moved.warnings:
        refs.append({"key": warning.key, "args": dict(warning.message_args), "message": warning.message})
    info["warnings"] = [*info["warnings"], *(warning.message for warning in moved.warnings)]
    info["warning_refs"] = refs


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
