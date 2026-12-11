"""The session's working copy (ADR 0014 §2, T-166 B1): the schema-2 SQLite database that every command commits
to.

The copy lives in the project's working store, never beside the user's file. Open copies the user's file into
it through SQLite's backup API and migrates the copy; New writes a fresh one. Commands write it through a
connection that the session keeps, and Save copies it to the target with the backup API, so no whole-file
rebuild happens on a save.
"""

from __future__ import annotations

import sqlite3
import uuid
from pathlib import Path

from coypu_document import coypub, history, migrations
from coypu_document.coypub import ProjectDocument, ProjectFileError

WORKING_FILE = "working.coypub"
DATA_TABLES = ("project", "variant", "stage", "entity", "blob", "source_dataset", "source_file")
"""The tables a full rewrite clears and writes again. The `history` table is kept (see `write_all`)."""


def _source_uri(path: Path) -> str:
    return f"{path.resolve().as_uri()}?mode=ro"


class WorkingCopy:
    """One session's working copy: its file, and the connection commands use while the session is editable."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.conn: sqlite3.Connection | None = None

    @classmethod
    def from_file(cls, source: Path, folder: Path) -> WorkingCopy:
        """Copy the user's file into `folder` and migrate the copy to the current schema. The user's file is
        only read. Raises `ProjectFileError` when the file is not a readable project."""
        name = source.name
        path = folder / WORKING_FILE
        try:
            origin = sqlite3.connect(_source_uri(source), uri=True)
        except sqlite3.Error as exc:
            raise ProjectFileError(f"'{name}' cannot be opened: {exc}") from exc
        try:
            coypub.check_schema(origin, name)  # the file's own refusals, before anything is copied
        except BaseException:
            origin.close()
            raise
        try:
            copy = sqlite3.connect(path, isolation_level=None)
            try:
                origin.backup(copy)
            finally:
                copy.close()
        except sqlite3.Error as exc:
            _remove_files(path)
            raise ProjectFileError(f"'{name}' is damaged: SQLite could not read it") from exc
        finally:
            origin.close()
        try:
            _migrate(path, name)
            _set_journal_mode(path, "WAL")
        except BaseException:
            _remove_files(path)
            raise
        return cls(path)

    @classmethod
    def fresh(cls, folder: Path, document: ProjectDocument, saved_at: str) -> WorkingCopy:
        """A new working copy of `document`, with the schema written and the rows inserted. The copy runs in
        WAL
        mode (ADR 0014 §2): a commit appends to the log instead of rewriting the database."""
        path = folder / WORKING_FILE
        coypub.write_database(path, document, saved_at)
        _set_journal_mode(path, "WAL")
        return cls(path)

    def open(self) -> sqlite3.Connection:
        """The connection commands use. Only the session's event loop calls it and the commands."""
        if self.conn is None:
            self.conn = sqlite3.connect(self.path, isolation_level=None)
        return self.conn

    def close(self) -> None:
        if self.conn is not None:
            self.conn.close()
            self.conn = None

    def remove(self) -> None:
        self.close()
        _remove_files(self.path)

    def connect(self) -> sqlite3.Connection:
        """A connection of its own, for a caller on another thread. The caller closes it."""
        return sqlite3.connect(self.path, isolation_level=None)

    def write_all(
        self,
        conn: sqlite3.Connection,
        document: ProjectDocument,
        saved_at: str,
        *,
        entry: history.Entry | None = None,
        drop_after: int | None = None,
    ) -> None:
        """Make the working copy hold `document` in full, in one transaction. The `history` table is kept, and
        `entry` (when given) is appended after the entries up to `drop_after` are dropped. Used when a change
        was not made by a command, and to write a legacy source's bodies on save."""
        conn.execute("BEGIN IMMEDIATE")
        try:
            for table in DATA_TABLES:
                conn.execute(f"DELETE FROM {table}")
            coypub.insert_rows(conn, document, saved_at, working=True)
            if entry is not None:
                history.delete_after(conn, 0 if drop_after is None else drop_after)
                history.append(conn, entry)
            conn.execute("COMMIT")
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise

    def publish(self, target: Path, name: str, saved_at: str) -> None:
        """Save: copy the working copy to `target` with the backup API, into a temporary file beside it. The
        copy
        gets the project's name and the save time, is fsynced, and replaces `target` atomically. A failure
        removes
        the temporary file and leaves `target` as it was (ADR 0014 §2)."""
        temporary = target.with_name(f"{target.name}.tmp-{uuid.uuid4().hex[:12]}")
        try:
            copy_working_to(self.path, temporary)
            _set_journal_mode(
                temporary, "DELETE"
            )  # the user's file is a rollback-journal file, not a WAL one
            conn = sqlite3.connect(temporary, isolation_level=None)
            try:
                conn.execute("BEGIN IMMEDIATE")
                conn.execute("UPDATE project SET name = ?, saved_at = ?", (name, saved_at))
                conn.execute("COMMIT")
            finally:
                conn.close()
            coypub.sync_file(temporary)
            coypub.replace_file(temporary, target)
        except BaseException:
            coypub.remove_leftovers(temporary)
            raise


def copy_working_to(source: Path, target: Path) -> None:
    """Copy the database at `source` to the new file `target` with SQLite's backup API (no re-encode)."""
    origin = sqlite3.connect(source, isolation_level=None)  # a WAL copy needs its -shm: not opened read-only
    try:
        copy = sqlite3.connect(target, isolation_level=None)
        try:
            origin.backup(copy)
        finally:
            copy.close()
    finally:
        origin.close()


def _migrate(path: Path, name: str) -> None:
    conn = sqlite3.connect(path, isolation_level=None)
    try:
        version = coypub.check_schema(conn, name)
        if version >= migrations.CURRENT_SCHEMA_VERSION:
            return
        conn.execute("BEGIN IMMEDIATE")
        try:
            migrations.upgrade(conn, version)
            conn.execute("COMMIT")
        except migrations.MigrationError as exc:
            conn.execute("ROLLBACK")
            raise ProjectFileError(migrations.upgrade_refusal(name, exc)) from None
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
    finally:
        conn.close()


def _remove_files(path: Path) -> None:
    coypub.remove_leftovers(path)


def _set_journal_mode(path: Path, mode: str) -> None:
    conn = sqlite3.connect(path, isolation_level=None)
    try:
        found = conn.execute(f"PRAGMA journal_mode={mode}").fetchone()[0]
    finally:
        conn.close()
    if str(found).upper() != mode:
        raise ProjectFileError(f"the project's file would not switch to {mode} (SQLite said {found})")
