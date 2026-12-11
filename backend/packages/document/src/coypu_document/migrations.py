"""The migration chain of the `.coypub` file, keyed by `schema_version` (ADR 0005 addendum, T-145; ADR 0014).

`MIGRATIONS[v]` turns a file of schema `v` into one of schema `v + 1`. An older file is upgraded in
memory only: the reader applies the chain to a copy, and the file on disk changes only when the user
saves. The constants are read at call time, so a test can register a step and raise the current version.

Step 1 to 2 is frozen here: it is the record of what a schema-1 file gains. A fresh schema-2 file is written
from `coypub.SCHEMA`, which composes the same statements, and a test checks that both give the same tables.
"""

from __future__ import annotations

import sqlite3
import uuid
from collections.abc import Callable

CURRENT_SCHEMA_VERSION = 2
"""The schema this version writes and reads."""

MIGRATIONS: dict[int, Callable[[sqlite3.Connection], None]] = {}
"""Step `v` (key) upgrades a schema-`v` database to schema `v + 1`."""

BASE_VARIANT_NAME = "Base"
"""The name of the variant every project holds, the preferred one (ADR 0014 §4)."""

STATUSES = ("existing", "new", "modified", "to_be_removed")
"""The status of a design object (ADR 0014 §5). Context rows hold null."""

ALIGNMENT_DESIGN_KIND = "alignment_design"
"""The `entity` kind of an alignment design (T-173, ADR 0015): a design row whose `data` holds the design and
its derivation report, and whose `provenance` names the imported alignment it was derived from."""

DESIGN_KINDS: frozenset[str] = frozenset({ALIGNMENT_DESIGN_KIND})
"""The entity kinds that are design objects. A migration gives each row of these kinds the Base variant and
the status `existing`. Phase 1 has none: every Phase 1 row is context (schema 2 contract, item 1), so the
step from 1 to 2 finds no row of these kinds. A milestone that adds a design kind adds it here, and the
built-in design table (`design_tables.BUILT_IN`) then copies, lists, compares and deletes its rows."""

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
)
"""The tables schema 2 adds (ADR 0014 §4). Empty in a migrated file."""


class MigrationError(RuntimeError):
    """A file cannot be moved up to the current schema: the chain has no step from its version, or a step
    failed
    on its data. `step` is the version the step starts from, and `reason` says why."""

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
    for kind in sorted(DESIGN_KINDS):
        conn.execute(
            "UPDATE entity SET variant_id = ?, status = 'existing' WHERE kind = ?",
            (base_id, kind),
        )


MIGRATIONS[1] = _v1_to_v2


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
