"""The recovery copy of unsaved work (T-326, ADR 0014 §6).

Every command commits to the working copy, which lives in a store folder of the cache. A session of the app
notes in that folder, in `session.json`, which project it is and which history position the user's file
holds. When the session ends without the user's word on its changes, or when a later start finds the store of
a backend that died, the working copy moves to the recovery folder of the user's app data:

    <recovery folder>/<id>/project.coypub
    <recovery folder>/<id>/record.json

`project.coypub` is a complete project file. The folder is built under a `.new-` name, the record first and
the database by one rename, and gets its id last. So a folder with an id always holds both files, and a
process that dies in between leaves either the store as it was or a `.new-` folder with both files, which the
next start finishes. A store without a note is never looked at: its session was ended
on purpose, or it was not the app's.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import re
import shutil
import sqlite3
import threading
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from uuid import uuid4

from coypu_document import coypub, history, store, working_copy
from coypu_protocol import paths

log = logging.getLogger("coypu_builder.recovery")

RECORD_FILE = "record.json"
PROJECT_FILE = "project.coypub"
NEW_PREFIX = ".new-"
GOING_PREFIX = ".gone-"
KEEP_DAYS = 30
KEEP_COPIES = 10
ABANDONED_AFTER_S = 2 * store.KEEP_FRESH_EVERY_S
"""Where a store's lock cannot be tried, a marker this old means that no backend keeps the store fresh."""
_ID = re.compile(r"[0-9a-f]{32}")
_ONE_AT_A_TIME = threading.Lock()  # the start's clean-up and the app's first question meet on the same stores

SAME, CHANGED, MISSING, NONE = "same", "changed", "missing", "none"


@dataclass(frozen=True)
class SessionNote:
    """What a session of the app says of the project it holds. `position` is the history position the user's
    file holds, as (cursor, the revision of the entry there), or None when no file holds the project's state:
    it is unsaved whatever its history says, as after a recovery copy was opened. `links_from` is the file
    whose folder the links start from while there is no `path`."""

    name: str
    path: str | None
    size: int | None
    modified_ns: int | None
    position: tuple[int, int] | None
    links_from: str | None = None


@dataclass(frozen=True)
class Copy:
    """One recovery copy. `kept_at` is in seconds since 1970."""

    recovery_id: str
    note: SessionNote
    kept_at: float
    size_bytes: int

    @property
    def file(self) -> Path:
        return paths.recovery_dir() / self.recovery_id / PROJECT_FILE

    def file_state(self) -> str:
        """The user's file now, against the one the work began from: `same`, `changed`, `missing` or `none`
        for a project that never had one."""
        if self.note.path is None:
            return NONE
        size, modified = _stamp(Path(self.note.path))
        if size is None:
            return MISSING
        return SAME if (size, modified) == (self.note.size, self.note.modified_ns) else CHANGED


def _stamp(path: Path) -> tuple[int | None, int | None]:
    try:
        found = path.stat()
    except OSError:
        return None, None
    return found.st_size, found.st_mtime_ns


def note_session(
    root: Path, name: str, path: str | None, position: tuple[int, int] | None, links_from: str | None = None
) -> None:
    """Write the note of the store at `root`. Never raises: without it the work is only not recovered."""
    size, modified = _stamp(Path(path)) if path is not None else (None, None)
    try:
        _write_json(
            root / store.NOTE_FILE, asdict(SessionNote(name, path, size, modified, position, links_from))
        )
    except OSError as exc:
        log.warning("the note for a recovery copy could not be written: %s", type(exc).__name__)


def forget_session(root: Path) -> None:
    """The user has decided about the project in the store at `root`: nothing of it is kept."""
    with contextlib.suppress(OSError):
        (root / store.NOTE_FILE).unlink(missing_ok=True)


def has_note(root: Path) -> bool:
    return (root / store.NOTE_FILE).is_file()


def _write_json(target: Path, content: object) -> None:
    temporary = target.with_name(f"{target.name}.tmp-{uuid4().hex[:12]}")
    try:
        with temporary.open("w", encoding="utf-8", newline="\n") as sink:
            json.dump(content, sink, ensure_ascii=False)
            sink.flush()
            os.fsync(sink.fileno())
        os.replace(temporary, target)
    except OSError:
        temporary.unlink(missing_ok=True)
        raise


def _note_from(raw: object) -> SessionNote | None:
    if not isinstance(raw, dict) or not isinstance(raw.get("name"), str):
        return None
    path, size, modified, position = (raw.get(key) for key in ("path", "size", "modified_ns", "position"))
    if path is not None and not isinstance(path, str):
        return None
    if position is not None:
        if not (isinstance(position, list) and len(position) == 2 and all(type(n) is int for n in position)):
            return None
        position = (position[0], position[1])
    return SessionNote(
        raw["name"],
        path,
        size if type(size) is int else None,
        modified if type(modified) is int else None,
        position,
        raw["links_from"] if isinstance(raw.get("links_from"), str) else None,
    )


def _read_json(path: Path) -> object:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _position_of(working: Path) -> tuple[int, int]:
    """The history position a working copy stands at. Its log is read with it, as any connection does."""
    conn = sqlite3.connect(working, isolation_level=None)
    try:
        (cursor,) = conn.execute("SELECT history_cursor FROM project").fetchone()
        entry = history.get(conn, cursor) if cursor else None
        return int(cursor), 0 if entry is None else entry.revision
    finally:
        conn.close()


def keep_if_unsaved(root: Path) -> str | None:
    """Move the unsaved work of the store at `root` to the recovery folder and return the copy's id, or None
    when there is nothing to keep. No connection to the working copy is open. The note goes only when the
    work is safe or was saved, so a failure leaves the store for the next start. Never raises."""
    with _ONE_AT_A_TIME:
        return _keep(root)


def _keep(root: Path) -> str | None:
    note = _note_from(_read_json(root / store.NOTE_FILE))
    working = root / working_copy.WORKING_FILE
    if note is None or not working.is_file():
        forget_session(root)
        return None
    try:
        if note.position is not None and _position_of(working) == note.position:
            forget_session(root)
            return None
        recovery_id = _move(working, note)
    except (OSError, sqlite3.Error, coypub.ProjectFileError, TypeError) as exc:
        log.warning("unsaved work could not be kept yet: %s", type(exc).__name__)
        return None
    forget_session(root)
    _prune()
    return recovery_id


def _move(working: Path, note: SessionNote) -> str:
    folder = paths.recovery_dir()
    folder.mkdir(parents=True, exist_ok=True)
    recovery_id = uuid4().hex
    building = folder / f"{NEW_PREFIX}{recovery_id}"
    building.mkdir()
    target = building / PROJECT_FILE
    moved = False
    try:
        _write_json(building / RECORD_FILE, {"kept_at": time.time(), "note": asdict(note)})
        try:
            working_copy.set_journal_mode(
                working, "DELETE"
            )  # the log goes into the file, which can then move
            os.rename(working, target)
            moved = True
        except (OSError, sqlite3.Error, coypub.ProjectFileError):  # another volume, or held open
            half = building / f"{PROJECT_FILE}.part"  # never taken for a whole one
            working_copy.copy_working_to(working, half)
            working_copy.set_journal_mode(half, "DELETE")
            os.rename(half, target)
        os.rename(building, folder / recovery_id)
    except BaseException:
        if (folder / recovery_id).is_dir():  # another backend's start has finished it already
            return recovery_id
        if moved:
            os.rename(target, working)
        shutil.rmtree(building, ignore_errors=True)
        raise
    return recovery_id


def _finish_moves() -> None:
    """Give the copies their ids whose process died before it could. The caller holds `_ONE_AT_A_TIME`."""
    with contextlib.suppress(OSError):
        for child in paths.recovery_dir().iterdir():
            recovery_id = child.name.removeprefix(NEW_PREFIX)
            if recovery_id == child.name or not _ID.fullmatch(recovery_id) or _copy_in(child) is None:
                continue
            with contextlib.suppress(OSError):
                os.rename(child, child.with_name(recovery_id))


def rescue_dead() -> None:
    """Keep the unsaved work of every noted store whose backend is gone. A store of a living backend is locked
    and passed over. A copy that was being made is finished. Never raises."""
    with _ONE_AT_A_TIME:
        _finish_moves()
    try:
        children = [child for child in store.stores_root().iterdir() if has_note(child)]
    except OSError:
        return
    with _ONE_AT_A_TIME:
        for child in children:
            if store.in_use(child) or child.name.startswith(store.TRASH_PREFIX):
                continue
            if (child / store.CLOSED_MARKER).exists():  # ended on purpose, and only not deleted yet
                continue
            state, fd = store.take_lock(child)
            if state == store.HELD or (state == store.UNAVAILABLE and not _abandoned(child)):
                continue
            try:
                _keep(child)
            finally:
                if fd is not None:
                    store.release_lock(fd)
            if not has_note(child):
                store.drop_folder(child)


def _abandoned(root: Path) -> bool:
    try:
        return time.time() - (root / store.MARKER).stat().st_mtime > ABANDONED_AFTER_S
    except OSError:
        return False


def copies() -> list[Copy]:
    """The recovery copies, newest first."""
    found = []
    try:
        children = list(paths.recovery_dir().iterdir())
    except OSError:
        return []
    for child in children:
        copy = _copy_in(child) if _ID.fullmatch(child.name) else None
        if copy is not None:
            found.append(copy)
    return sorted(found, key=lambda copy: copy.kept_at, reverse=True)


def _copy_in(folder: Path) -> Copy | None:
    record = _read_json(folder / RECORD_FILE)
    note = _note_from(record.get("note")) if isinstance(record, dict) else None
    size, _ = _stamp(folder / PROJECT_FILE)
    if note is None or size is None or not isinstance(record.get("kept_at"), (int, float)):
        return None
    return Copy(folder.name, note, float(record["kept_at"]), size)


def find(recovery_id: str) -> Copy | None:
    """The copy with this id. An id is 32 hexadecimal digits, so no other text ever becomes a path."""
    return _copy_in(paths.recovery_dir() / recovery_id) if _ID.fullmatch(recovery_id) else None


def delete(recovery_id: str) -> bool:
    """Delete a copy. False when there is none with this id. An `OSError` when it cannot be deleted."""
    if find(recovery_id) is None:
        return False
    folder = paths.recovery_dir() / recovery_id
    going = folder.with_name(f"{GOING_PREFIX}{uuid4().hex}")
    os.rename(folder, going)
    shutil.rmtree(going, ignore_errors=True)
    return True


def _prune() -> None:
    """Keep the newest `KEEP_COPIES` copies, none older than `KEEP_DAYS`, and nothing half made."""
    oldest = time.time() - KEEP_DAYS * 24 * 3600
    for index, copy in enumerate(copies()):
        if index >= KEEP_COPIES or copy.kept_at < oldest:
            with contextlib.suppress(OSError):
                delete(copy.recovery_id)
    with contextlib.suppress(OSError):
        for child in paths.recovery_dir().iterdir():
            size, modified = _stamp(child)
            half_made = child.name.startswith(NEW_PREFIX) and not (child / PROJECT_FILE).exists()
            if not half_made and not child.name.startswith(GOING_PREFIX):
                continue
            if size is not None and modified / 1e9 < time.time() - 3600:
                shutil.rmtree(child, ignore_errors=True)


def start_up() -> None:
    """The start's clean-up, in this order: unsaved work is kept before any store is deleted."""
    rescue_dead()
    _prune()
    store.remove_stale()
