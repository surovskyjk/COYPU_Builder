"""The session's working copy (ADR 0014 §2, T-166 B1): the SQLite database that every command commits to,
in the current schema.

The copy lives in the project's working store, never beside the user's file. Open copies the user's file into
it through SQLite's backup API and migrates the copy; New writes a fresh one. Commands write it through a
connection that the session keeps, and Save copies it to the target with the backup API, so no whole-file
rebuild happens on a save.
"""

from __future__ import annotations

import contextlib
import re
import sqlite3
import struct
import threading
import uuid
from collections.abc import Callable, Collection
from dataclasses import dataclass
from pathlib import Path

from coypu_document import coypub, history, link_rows, migrations
from coypu_document.coypub import ProjectDocument, ProjectFileError
from coypu_document.file_stamp import SaveGuard

WORKING_FILE = "working.coypub"
DATA_TABLES = (
    "project",
    "variant",
    "stage",
    "wbs",
    "entity",
    "source_dataset",
    "source_object",
    "source_file",
)
"""The tables a full rewrite clears and writes again. The `history` table is kept (see `write_all`), and
so are `blob` and `file_body`: they are named by content, and a history entry may still name them (T-166
B2)."""
_NAME = re.compile(r"[A-Za-z0-9:/_.\-]+")
"""A name a row or a change set holds: an array's `arr:` id, a legacy array id, or a file's digest."""
_NAMED_TEXTS = (
    "SELECT data FROM entity",
    "SELECT data FROM source_dataset",
    "SELECT data FROM source_object",
    "SELECT change_set FROM history",
    "SELECT text FROM definition",
)
"""Where the names of the arrays and bodies live: rows, the change sets of the journal (T-166 B2), and the
definitions, where an imported model names its mesh blob (T-192)."""
VACUUM_BYTES = 1024 * 1024
VACUUM_SHARE = 0.25
"""Save rebuilds the database when this much of it is empty, in bytes and as a share of it (T-312). After
bytes went to a link the share does not count: the user linked them to make the project small."""
CHECKPOINT_PAGES = 1000
"""The log's frames not yet copied at which the session's idle checkpoint copies them into the database: the
mark of SQLite's automatic checkpoint, which the working copy turns off (T-271)."""
WAL_BOUND_PAGES = 16_000
"""The log's frames past which the idle checkpoint is a `RESTART`, so that the next commit writes the log
from its start again: a burst of commands with no idle moment cannot grow it without bound (T-271)."""
_CHECKPOINTS = {mode: f"PRAGMA wal_checkpoint({mode})" for mode in ("PASSIVE", "RESTART", "TRUNCATE")}
"""The checkpoint of each mode; an unknown mode is a `KeyError`."""
_WAL_INDEX_BYTES = 100


def _source_uri(path: Path) -> str:
    return f"{path.resolve().as_uri()}?mode=ro"


def _working_connection(path: Path) -> sqlite3.Connection:
    """A connection that commits to the working copy, for `WorkingCopy.open`, `WorkingCopy.connect` and the
    checkpoints: the one place that sets `synchronous=NORMAL` (ADR 0014, amended by T-267) and turns SQLite's
    automatic checkpoint off (`wal_autocheckpoint=0`, T-271). In WAL mode a commit is then not flushed to the
    disk on its own, and no commit copies the log into the database: the session checkpoints when it is idle
    (`WorkingCopy.idle_checkpoint`). An app crash keeps every commit, any crash keeps the file consistent, and
    a power loss may lose the last commits. Save, the sweep and every connection to another file keep
    SQLite's defaults, `synchronous=FULL` and the automatic checkpoint."""
    conn = sqlite3.connect(path, isolation_level=None)
    try:
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute("PRAGMA wal_autocheckpoint=0")
    except BaseException:
        conn.close()
        raise
    return conn


@dataclass(frozen=True)
class WalState:
    """What the working copy's log holds, from its WAL index: the frames of committed pages, and how many of
    them a checkpoint has copied into the database."""

    frames: int
    backfilled: int

    @property
    def pending(self) -> int:
        """The frames no checkpoint has copied yet."""
        return max(0, self.frames - self.backfilled)


@dataclass(frozen=True)
class Checkpoint:
    """One checkpoint's outcome, as `wal_checkpoint` gives it: whether it was kept from finishing (`busy`),
    the log's frames and the frames copied into the database. `mode` is the checkpoint's mode."""

    mode: str
    busy: bool
    frames: int
    copied: int


def _wal_state(path: Path) -> WalState:
    """The log's state, read from the WAL index header that SQLite keeps in `<file>-shm` (the documented WAL
    index format: `mxFrame` at byte 16 of the first header copy, `nBackfill` at byte 96, native byte order).
    No file, or one too short, is an empty log. Reading it takes no lock and changes nothing. The read is
    unbuffered and stops before byte 120, where Windows holds SQLite's byte-range locks: a buffered read of
    the whole first block would be refused there."""
    try:
        with open(path.with_name(f"{path.name}-shm"), "rb", buffering=0) as shm:
            header = shm.read(_WAL_INDEX_BYTES)
    except FileNotFoundError:
        return WalState(0, 0)
    if len(header) < _WAL_INDEX_BYTES:
        return WalState(0, 0)
    (frames,) = struct.unpack_from("=I", header, 16)
    (backfilled,) = struct.unpack_from("=I", header, 96)
    return WalState(frames, backfilled)


class WorkingCopy:
    """One session's working copy: its file, and the connection commands use while the session is editable."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.conn: sqlite3.Connection | None = None
        self._checkpoint_lock = threading.Lock()  # one checkpoint at a time, and none past `close`
        self._closed = False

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
            set_journal_mode(path, "WAL")
        except BaseException:
            _remove_files(path)
            raise
        return cls(path)

    @classmethod
    def fresh(cls, folder: Path, document: ProjectDocument, saved_at: str) -> WorkingCopy:
        """A new working copy of `document`, with the schema written and the rows inserted. The copy runs in
        WAL mode (ADR 0014 §2): a commit appends to the log instead of rewriting the database."""
        path = folder / WORKING_FILE
        coypub.write_database(path, document, saved_at)
        set_journal_mode(path, "WAL")
        return cls(path)

    def open(self) -> sqlite3.Connection:
        """The connection commands use. Only the session's event loop calls it and the commands."""
        if self.conn is None:
            self.conn = _working_connection(self.path)
        return self.conn

    def close(self) -> None:
        """Close and the session's end (T-271): a `TRUNCATE` checkpoint copies the log into the database and
        empties it, then the session's connection closes. A checkpoint that readers keep from finishing leaves
        the log as it is, which the next connection reads. The idle checkpoint does nothing after this."""
        with self._checkpoint_lock:
            self._closed = True
            try:
                if self.path.exists():
                    self._checkpoint("TRUNCATE")
            finally:
                self._close_connection()

    def remove(self) -> None:
        with self._checkpoint_lock:
            self._closed = True
            self._close_connection()
        _remove_files(self.path)

    def _close_connection(self) -> None:
        if self.conn is not None:
            self.conn.close()
            self.conn = None

    def connect(self) -> sqlite3.Connection:
        """A connection of its own, for a caller on another thread. The caller closes it."""
        return _working_connection(self.path)

    def wal_state(self) -> WalState:
        """What the log holds now (`WalState`)."""
        return _wal_state(self.path)

    def checkpoint(self, mode: str) -> Checkpoint:
        """Blocking: copy the log into the database with `wal_checkpoint(mode)`, on a connection of its own.
        `PASSIVE` takes no writer lock, so a command commits beside it; `RESTART` and `TRUNCATE` wait for the
        writer and the readers, and make the next commit write the log from its start (`TRUNCATE` also
        empties the file). One checkpoint runs at a time."""
        with self._checkpoint_lock:
            return self._checkpoint(mode)

    def idle_checkpoint(self) -> Checkpoint | None:
        """Blocking, on a worker thread: the checkpoint the session runs when it is idle (T-271). Past
        `WAL_BOUND_PAGES` frames it is a `RESTART`, after a `PASSIVE` one that copies what it can without the
        writer lock, so the `RESTART` holds that lock only for the rest. With at least `CHECKPOINT_PAGES`
        frames not yet copied it is a `PASSIVE` one, and so it is when the log's index cannot be read.
        Otherwise, and after `close`, nothing runs (None)."""
        with self._checkpoint_lock:
            if self._closed:
                return None
            try:
                state = _wal_state(self.path)
            except OSError:  # an index that cannot be read: copy whatever the log holds
                return self._checkpoint("PASSIVE")
            if state.frames >= WAL_BOUND_PAGES:
                self._checkpoint("PASSIVE")
                return self._checkpoint("RESTART")
            if state.pending >= CHECKPOINT_PAGES:
                return self._checkpoint("PASSIVE")
            return None

    def _checkpoint(self, mode: str) -> Checkpoint:
        sql = _CHECKPOINTS[mode]
        conn = _working_connection(self.path)
        try:
            busy, frames, copied = conn.execute(sql).fetchone()
        finally:
            conn.close()
        return Checkpoint(mode, bool(busy), int(frames), int(copied))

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
        was not made by a command, and to write a legacy source's bodies when it opens."""
        conn.execute("BEGIN IMMEDIATE")
        try:
            for table in DATA_TABLES:
                conn.execute(f"DELETE FROM {table}")
            if coypub.has_table(conn, migrations.PROJECT_SETTING_TABLE):
                conn.execute(f"DELETE FROM {migrations.PROJECT_SETTING_TABLE}")
            coypub.insert_rows(conn, document, saved_at, working=True)
            coypub.drop_setting_table_if_empty(conn)
            if entry is not None:
                history.delete_after(conn, 0 if drop_after is None else drop_after)
                history.append(conn, entry)
            conn.execute("COMMIT")
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise

    def publish(
        self,
        target: Path,
        name: str,
        saved_at: str,
        *,
        loose: Collection[str] = (),
        relink: link_rows.Relink | None = None,
        before_replace: Callable[[], None] | None = None,
        rebuild: bool = False,
        guard: SaveGuard | None = None,
    ) -> None:
        """Save: copy the working copy to `target` with the backup API, into a temporary file beside it. The
        copy gets the project's name and the save time, is fsynced, and replaces `target` atomically. A
        failure removes the temporary file and leaves `target` as it was (ADR 0014 §2). Before the copy a
        `TRUNCATE` checkpoint puts every commit into the working copy's database and empties its log
        (T-271). `loose` goes to a sweep of the copy only, so a save that fails has taken nothing from the
        session (T-312). `relink` gives the links of the copy their text for the folder of
        `target`. The caller does both to the working copy once the save has succeeded. `before_replace` is
        the last step before the file takes its name: what it raises fails the save. `rebuild` is for a file
        that somebody else gets: SQLite keeps the old text of a changed row, such as a link's old folder, in
        the gaps of its pages. `guard` looks at `target` right before each attempt of the rename, and what it
        raises fails the save; it takes the new file's stamp (T-342)."""
        temporary = target.with_name(f"{target.name}.tmp-{uuid.uuid4().hex[:12]}")
        self.sweep()
        self.checkpoint("TRUNCATE")
        try:
            copy_working_to(self.path, temporary)
            set_journal_mode(temporary, "DELETE")  # the user's file is a rollback-journal file, not a WAL one
            conn = sqlite3.connect(temporary, isolation_level=None)
            try:
                conn.execute("BEGIN IMMEDIATE")
                conn.execute("UPDATE project SET name = ?, saved_at = ?", (name, saved_at))
                if relink is not None:
                    link_rows.relink(conn, relink)
                conn.execute("COMMIT")
                if loose:
                    _sweep(conn, loose)
                if rebuild:
                    conn.execute("VACUUM")
            finally:
                conn.close()
            coypub.sync_file(temporary)
            if guard is not None:
                guard.note(temporary)
            if before_replace is not None:
                before_replace()
            coypub.replace_file(temporary, target, None if guard is None else guard.check)
        except BaseException:
            coypub.remove_leftovers(temporary)
            raise

    def sweep(self, loose: Collection[str] = ()) -> None:
        """Save's sweep (`_sweep`), on the working copy. After a save, with the `loose` contents of that save,
        it makes the working copy as small as the file (T-312)."""
        conn = sqlite3.connect(self.path, isolation_level=None)
        try:
            _sweep(conn, loose)
        finally:
            conn.close()

    def relink(self, change: link_rows.Relink) -> None:
        """Gives the links of the working copy the text a save has just given those of the file (T-312)."""
        conn = self.connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            try:
                link_rows.relink(conn, change)
                conn.execute("COMMIT")
            except BaseException:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                raise
        finally:
            conn.close()


def _sweep(conn: sqlite3.Connection, loose: Collection[str] = ()) -> None:
    """Save's sweep (T-166 B2): deletes each array and file body that no row and no history entry names. A
    name is any token of a row's JSON, of a change set, or a source file's body key; a token that names
    nothing keeps nothing, so the sweep never deletes a name it has read, with one exception (T-312): `loose`
    are the contents that a linked file of the project holds now, as the caller has just checked. Their
    bytes, and the products read from them, go although a change set names them, unless an embedded source
    uses them: a source that became a link then leaves the project small, and an undo takes the bytes from
    the link."""
    named: set[str] = set()
    for sql in _NAMED_TEXTS:
        for (text,) in conn.execute(sql):
            named.update(_NAME.findall(text))
    named.update(key for (key,) in conn.execute("SELECT body FROM source_file WHERE body NOT NULL"))
    if loose:
        firm: set[str] = set()
        for (text,) in conn.execute("SELECT data FROM entity UNION ALL SELECT text FROM definition"):
            firm.update(_NAME.findall(text))
        named -= link_rows.loose_names(conn, loose) - firm
    # a nested object stored as a blob of its own (`codec.DOC_KEY`) names more blobs inside it
    documents = {blob_id for (blob_id,) in conn.execute("SELECT id FROM blob WHERE dtype = '|u1'")}
    pending = documents & named
    while pending:
        scanned = pending
        for blob_id in scanned:
            (data,) = conn.execute("SELECT data FROM blob WHERE id = ?", (blob_id,)).fetchone()
            named.update(_NAME.findall(bytes(data).decode("utf-8", errors="ignore")))
        documents -= scanned
        pending = documents & named
    conn.execute("BEGIN IMMEDIATE")
    try:
        conn.execute("CREATE TEMP TABLE IF NOT EXISTS named (id TEXT PRIMARY KEY)")
        conn.execute("DELETE FROM named")
        conn.executemany("INSERT OR IGNORE INTO named (id) VALUES (?)", ((name,) for name in named))
        conn.execute("DELETE FROM blob WHERE id NOT IN (SELECT id FROM named)")
        conn.execute("DELETE FROM file_body WHERE sha256 NOT IN (SELECT id FROM named)")
        conn.execute("COMMIT")
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    _give_back_pages(conn, 0.0 if loose else VACUUM_SHARE)


def _give_back_pages(conn: sqlite3.Connection, share: float) -> None:
    """Rebuilds the database when the sweep left at least `VACUUM_BYTES` and `share` of it empty (T-312):
    SQLite keeps the pages of deleted rows in the file, and the backup API copies them. A rebuild that
    another connection keeps from running is left to the next save; the file is then only larger than it
    needs to be."""
    (free,) = conn.execute("PRAGMA freelist_count").fetchone()
    (page,) = conn.execute("PRAGMA page_size").fetchone()
    (pages,) = conn.execute("PRAGMA page_count").fetchone()
    if free * page < VACUUM_BYTES or free < share * pages:
        return
    with contextlib.suppress(sqlite3.OperationalError):
        conn.execute("VACUUM")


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


def set_journal_mode(path: Path, mode: str) -> None:
    """Switch the database at `path` to `mode`. `DELETE` copies the log into the file and removes it."""
    conn = sqlite3.connect(path, isolation_level=None)
    try:
        found = conn.execute(f"PRAGMA journal_mode={mode}").fetchone()[0]
    finally:
        conn.close()
    if str(found).upper() != mode:
        raise ProjectFileError(f"the project's file would not switch to {mode} (SQLite said {found})")
