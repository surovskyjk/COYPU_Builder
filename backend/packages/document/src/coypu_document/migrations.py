"""The migration chain of the `.coypub` file, keyed by `schema_version` (ADR 0005 addendum, T-145; ADR 0014).

`MIGRATIONS[v]` turns a file of schema `v` into one of schema `v + 1`. An older file is upgraded in
memory only: the reader applies the chain to a copy, and the file on disk changes only when the user
saves. The constants are read at call time, so a test can register a step and raise the current version.

Each step is frozen here: step 1 to 2 is the record of what a schema-1 file gains, and step 2 to 3 of what a
schema-2 file gains (T-312, ADR 0032). A fresh file is written from `coypub.SCHEMA`, which composes the same
statements, and a test checks that both give the same tables.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from collections.abc import Callable

CURRENT_SCHEMA_VERSION = 3
"""The schema this version writes and reads."""

MIGRATIONS: dict[int, Callable[[sqlite3.Connection], None]] = {}
"""Step `v` (key) upgrades a schema-`v` database to schema `v + 1`."""

_CHUNK = 1 << 20  # the bytes hashed at a time when a body moves

BASE_VARIANT_NAME = "Base"
"""The name of the variant every project holds, the preferred one (ADR 0014 §4)."""

STATUSES = ("existing", "new", "modified", "to_be_removed")
"""The status of a design object (ADR 0014 §5). Context rows hold null."""

ALIGNMENT_DESIGN_KIND = "alignment_design"
"""The `entity` kind of an alignment design (T-173, ADR 0015): a design row whose `data` holds the design and
its derivation report, and whose `provenance` names the imported alignment it was derived from."""

DESIGN_KINDS: frozenset[str] = frozenset({ALIGNMENT_DESIGN_KIND})
"""The entity kinds that are design objects. Phase 1 has none: every Phase 1 row is context (schema 2
contract, item 1). A milestone that adds a design kind adds it here, and the built-in design table
(`design_tables.BUILT_IN`) then copies, lists, compares and deletes its rows. The step from 1 to 2 does not
read this set: it keeps its own (`DESIGN_KINDS_AT_2`), so adding a kind later never changes what it does."""

DESIGN_KINDS_AT_2: frozenset[str] = frozenset({"alignment_design"})
"""The design kinds the step from 1 to 2 gives the Base variant, its own lineage and the status `existing`.
Frozen with the step, as its DDL is: a later design kind is a later step's concern. A Phase 1 file holds no
row of these kinds, so the step finds none in a file a Phase 1 build wrote."""

ENTITY_COLUMNS: tuple[str, ...] = (
    "variant_id TEXT NULL",
    "lineage TEXT NULL",
    "status TEXT NULL CHECK (status IS NULL OR status IN ('existing', 'new', 'modified', 'to_be_removed'))",
    "stage_id TEXT NULL",
    "layer TEXT NULL",
    "wbs_id TEXT NULL",
    "provenance TEXT NULL",
    "props TEXT NULL",
)
"""The common columns every `entity` row gains (ADR 0014 §5). Null for every context row."""

PROJECT_COLUMNS: tuple[str, ...] = (
    "revision INTEGER NOT NULL DEFAULT 0",
    "history_cursor INTEGER NOT NULL DEFAULT 0",
)
"""The columns the `project` row gains (ADR 0014 §4)."""

PROJECT_SETTING_TABLE = "project_setting"
"""The table of the project settings (T-210, ADR 0027 §5 and §6). It is not part of schema 2: a project holds
it only once a setting is set, so a file written before the table existed opens and saves unchanged, and the
table is dropped again when its last row is undone. Its rows are `(key, value)`, with the value as canonical
JSON text."""

PROJECT_SETTING_TABLE_SQL = (
    f"CREATE TABLE IF NOT EXISTS {PROJECT_SETTING_TABLE} (key TEXT PRIMARY KEY, value TEXT NOT NULL)"
)

SOURCE_FILE_TABLE = (
    "CREATE TABLE source_file ("
    " source_id TEXT NOT NULL, ordinal INTEGER NOT NULL, name TEXT NOT NULL, sha256 TEXT NOT NULL,"
    " size INTEGER NOT NULL, companion_of INTEGER NULL, body TEXT NOT NULL,"
    " PRIMARY KEY (source_id, ordinal))"
)
"""The schema-2 `source_file` table (T-166 B2): a file's name, recorded digest, size and companion link,
and `body`, the key of its bytes in `file_body`. The key is the SHA-256 of the bytes stored, computed when
they are written, so two different bodies never share a key. It equals `sha256` except for a snapshot body
kept as it was read, whose bytes no longer match its recorded digest."""

SOURCE_FILE_TABLE_3 = (
    "CREATE TABLE source_file ("
    " source_id TEXT NOT NULL, ordinal INTEGER NOT NULL, name TEXT NOT NULL, sha256 TEXT NOT NULL,"
    " size INTEGER NOT NULL, companion_of INTEGER NULL, body TEXT NULL,"
    " storage TEXT NOT NULL DEFAULT 'embedded' CHECK (storage IN ('embedded', 'linked')),"
    " root TEXT NULL, path TEXT NULL,"
    " PRIMARY KEY (source_id, ordinal), CHECK ((storage = 'embedded') = (body IS NOT NULL)))"
)
"""The schema-3 `source_file` table (T-312, ADR 0032): a file is `embedded`, and `body` names its bytes, or
`linked`, and `body` is null. A linked file is looked for at `path`, relative to `root`: `project` for the
project file's folder, or the name of a root that each computer maps to a folder of its own. Both are null
when only a computer's own settings know the place. A change set of schema 2 names no storage: the default
gives its rows the one they had, so its undo and redo need no rewriting."""

NEW_TABLES: tuple[str, ...] = (
    "CREATE TABLE variant ("
    " id TEXT PRIMARY KEY, name TEXT NOT NULL, preferred INTEGER NOT NULL CHECK (preferred IN (0, 1)),"
    " parent_id TEXT NULL, created TEXT NOT NULL, note TEXT NOT NULL)",
    "CREATE UNIQUE INDEX variant_one_preferred ON variant (preferred) WHERE preferred = 1",
    "CREATE TABLE history ("
    " seq INTEGER PRIMARY KEY, command TEXT NOT NULL, params TEXT NOT NULL, label TEXT NOT NULL,"
    " time TEXT NOT NULL, origin TEXT NOT NULL, variant_id TEXT NULL, change_set TEXT NOT NULL,"
    " revision INTEGER NOT NULL)",
    "CREATE TABLE stage ("
    ' id TEXT PRIMARY KEY, name TEXT NOT NULL, "order" INTEGER NOT NULL, planned_start TEXT NULL,'
    " planned_end TEXT NULL, note TEXT NOT NULL)",
    "CREATE TABLE wbs (id TEXT PRIMARY KEY, parent_id TEXT NULL, code TEXT NOT NULL, name TEXT NOT NULL)",
    "CREATE TABLE ifc_map ("
    " entity_id TEXT PRIMARY KEY, ifc_class TEXT NOT NULL, predefined_type TEXT NULL,"
    " global_id TEXT NOT NULL, exported_at TEXT NULL)",
    "CREATE TABLE definition ("
    " sha256 TEXT PRIMARY KEY, kind TEXT NOT NULL, name TEXT NOT NULL, version TEXT NULL,"
    " media_type TEXT NOT NULL, text TEXT NOT NULL)",
    "CREATE TABLE source_object ("
    " source_id TEXT NOT NULL, key TEXT NOT NULL, guid TEXT NOT NULL, data TEXT NOT NULL,"
    " PRIMARY KEY (source_id, key))",
    "CREATE TABLE file_body (sha256 TEXT PRIMARY KEY, size INTEGER NOT NULL, data BLOB NOT NULL)",
)
"""The tables schema 2 adds (ADR 0014 §4, and the amended ADR 0014 §4 of T-166 B2). `source_object` holds
one row per object of a source, so the header row does not grow with the object count. `file_body` holds
every embedded file's bytes once, by SHA-256, so the save is a copy and a change set names a file by its
digest. A Phase 1 file fills both on the migration; a new project fills them as it is edited."""


class MigrationError(RuntimeError):
    """A file cannot be moved up to the current schema: the chain has no step from its version, or a step
    failed on its data. `step` is the version the step starts from, and `reason` says why."""

    def __init__(self, step: int, reason: str) -> None:
        super().__init__(reason)
        self.step = step
        self.reason = reason


def upgrade_refusal(name: str, error: MigrationError) -> str:
    """The message of a file that cannot be upgraded. The file itself is never changed by an upgrade."""
    return (
        f"could not upgrade '{name}' to this version (step {error.step}): {error.reason}. "
        "The file was not changed."
    )


def base_variant_id(project_id: str) -> str:
    """The id of a project's Base variant: derived from the project id, so a migrated file and a fresh one
    of the same project agree, and reopening gives the same id."""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"coypu-builder:{project_id}:variant:base"))


def _v1_to_v2(conn: sqlite3.Connection) -> None:
    for column in ENTITY_COLUMNS:
        conn.execute(f"ALTER TABLE entity ADD COLUMN {column}")
    for column in PROJECT_COLUMNS:
        conn.execute(f"ALTER TABLE project ADD COLUMN {column}")
    for statement in NEW_TABLES:
        conn.execute(statement)
    project_id, created_at = conn.execute("SELECT id, created_at FROM project").fetchone()
    base_id = base_variant_id(project_id)
    conn.execute(
        "INSERT INTO variant (id, name, preferred, parent_id, created, note) VALUES (?, ?, 1, NULL, ?, '')",
        (base_id, BASE_VARIANT_NAME, created_at),
    )
    for kind in sorted(DESIGN_KINDS_AT_2):  # a design row starts its own lineage (ADR 0014 §5)
        conn.execute(
            "UPDATE entity SET variant_id = ?, lineage = id, status = 'existing' WHERE kind = ?",
            (base_id, kind),
        )
    _split_source_objects(conn)
    _move_file_bodies(conn)


def _split_source_objects(conn: sqlite3.Connection) -> None:
    """Moves each source's object records out of its header row into `source_object`, in their order. The
    header keeps the key `objects` as an empty list, so the writer and the reader read it as they read a
    header."""
    for source_id, text in conn.execute("SELECT id, data FROM source_dataset").fetchall():
        value = json.loads(text)
        dataset = value.get("dataset") if isinstance(value, dict) else None
        if not isinstance(dataset, dict) or not isinstance(dataset.get("objects"), list):
            raise MigrationError(1, "a source record holds no list of objects")
        for record in dataset["objects"]:
            if not isinstance(record, dict) or not isinstance(record.get("key"), str):
                raise MigrationError(1, "a source object is not a record with a key")
            if not isinstance(record.get("id"), str):
                raise MigrationError(1, "a source object is not a record with an id")
            conn.execute(
                "INSERT INTO source_object (source_id, key, guid, data) VALUES (?, ?, ?, ?)",
                (source_id, record["key"], record["id"], json.dumps(record, ensure_ascii=False)),
            )
        dataset["objects"] = []
        conn.execute(
            "UPDATE source_dataset SET data = ? WHERE id = ?",
            (json.dumps(value, ensure_ascii=False), source_id),
        )


def _move_file_bodies(conn: sqlite3.Connection) -> None:
    """Moves each embedded file's bytes into `file_body`, keyed by the SHA-256 of those bytes, which is
    hashed here in chunks (a body kept as it was read does not match its recorded digest, so the recorded one
    is not trusted as a key). The bytes are copied by SQLite itself, and `source_file` is rebuilt as schema 2
    holds it: without the bytes, with the body's key."""
    columns = {row[1] for row in conn.execute("PRAGMA table_info(source_file)")}
    companion = "companion_of" if "companion_of" in columns else "NULL"  # a file from before companion links
    rows = conn.execute(
        f"SELECT rowid, source_id, ordinal, name, sha256, size, {companion} FROM source_file ORDER BY rowid"
    ).fetchall()
    kept: list[tuple[object, ...]] = []
    for rowid, source_id, ordinal, name, sha256, size, companion_of in rows:
        digest = hashlib.sha256()
        with conn.blobopen("source_file", "data", rowid, readonly=True) as blob:
            while chunk := blob.read(_CHUNK):
                digest.update(chunk)
        key = digest.hexdigest()
        conn.execute(
            "INSERT OR IGNORE INTO file_body (sha256, size, data)"
            " SELECT ?, length(data), data FROM source_file WHERE rowid = ?",
            (key, rowid),
        )
        kept.append((source_id, ordinal, name, sha256, size, companion_of, key))
    conn.execute("DROP TABLE source_file")
    conn.execute(SOURCE_FILE_TABLE)
    conn.executemany(
        "INSERT INTO source_file (source_id, ordinal, name, sha256, size, companion_of, body)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        kept,
    )


MIGRATIONS[1] = _v1_to_v2


def _v2_to_v3(conn: sqlite3.Connection) -> None:
    """Every file of a schema-2 project is embedded (ADR 0032, point 9). The table is made anew, because a
    column cannot lose its NOT NULL; the rows keep their order, and no body is touched."""
    columns = "source_id, ordinal, name, sha256, size, companion_of, body"
    conn.execute("ALTER TABLE source_file RENAME TO source_file_2")
    conn.execute(SOURCE_FILE_TABLE_3)
    conn.execute(
        f"INSERT INTO source_file ({columns}, storage, root, path)"
        f" SELECT {columns}, 'embedded', NULL, NULL FROM source_file_2 ORDER BY rowid"
    )
    conn.execute("DROP TABLE source_file_2")


MIGRATIONS[2] = _v2_to_v3


def upgrade(conn: sqlite3.Connection, version: int) -> int:
    """Apply the steps from `version` up to `CURRENT_SCHEMA_VERSION` to `conn` (an in-memory copy) and
    record the new version in its `project` row. Returns the version reached."""
    current = version
    while current < CURRENT_SCHEMA_VERSION:
        step = MIGRATIONS.get(current)
        if step is None:
            raise MigrationError(current, "this schema has no upgrade step")
        try:
            step(conn)
        except Exception as exc:  # a step that fails on the file's data refuses the file, not as damaged
            raise MigrationError(current, str(exc) or type(exc).__name__) from exc
        current += 1
        conn.execute("UPDATE project SET schema_version = ?", (current,))
    return current
