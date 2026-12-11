"""The migration chain of the `.coypub` file, keyed by `schema_version` (ADR 0005 addendum, T-145).

`MIGRATIONS[v]` turns a file of schema `v` into one of schema `v + 1`. An older file is upgraded in
memory only: the reader applies the chain to a copy, and the file on disk changes only when the user
saves. The constants are read at call time, so a test can register a step and raise the current version.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable

CURRENT_SCHEMA_VERSION = 1
"""The schema this version writes and reads."""

MIGRATIONS: dict[int, Callable[[sqlite3.Connection], None]] = {}
"""Step `v` (key) upgrades a schema-`v` database to schema `v + 1`. Empty while the schema is version 1."""


class MigrationError(RuntimeError):
    """The chain has no step from a version to the next one."""


def upgrade(conn: sqlite3.Connection, version: int) -> int:
    """Apply the steps from `version` up to `CURRENT_SCHEMA_VERSION` to `conn` (an in-memory copy) and
    record the new version in its `project` row. Returns the version reached."""
    current = version
    while current < CURRENT_SCHEMA_VERSION:
        step = MIGRATIONS.get(current)
        if step is None:
            raise MigrationError(f"no migration from schema {current}")
        step(conn)
        current += 1
        conn.execute("UPDATE project SET schema_version = ?", (current,))
    return current
