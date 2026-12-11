"""The `definition` table (ADR 0014 §4): the exact text of each definition a project uses, keyed by SHA-256.

A project made from a template records the template here (T-176): its kind, its name, its schema major as the
version, and its text. The row is written once, when the project is made; the working copy keeps it through
every save, since a full rewrite of the working copy leaves the table alone.
"""

from __future__ import annotations

import hashlib
import sqlite3
from dataclasses import dataclass

YAML_MEDIA_TYPE = "application/yaml"


@dataclass(frozen=True)
class DefinitionRecord:
    sha256: str
    kind: str
    name: str
    version: str | None
    media_type: str
    text: str


def record_of(kind: str, name: str, version: str | None, text: str, media_type: str = YAML_MEDIA_TYPE):
    """The record of a definition's text, keyed by the SHA-256 of its UTF-8 bytes."""
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    return DefinitionRecord(digest, kind, name, version, media_type, text)


def write_definition(conn: sqlite3.Connection, record: DefinitionRecord) -> None:
    """Store `record`, in its own transaction. A definition with the same digest is the same text, so a second
    write of it changes nothing."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        conn.execute(
            "INSERT OR IGNORE INTO definition (sha256, kind, name, version, media_type, text)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (record.sha256, record.kind, record.name, record.version, record.media_type, record.text),
        )
        conn.execute("COMMIT")
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise


def read_definitions(conn: sqlite3.Connection, kind: str | None = None) -> tuple[DefinitionRecord, ...]:
    """The stored definitions, of one kind when `kind` is given, ordered by name then digest."""
    sql = "SELECT sha256, kind, name, version, media_type, text FROM definition"
    params: tuple[str, ...] = ()
    if kind is not None:
        sql += " WHERE kind = ?"
        params = (kind,)
    rows = conn.execute(sql + " ORDER BY name, sha256", params).fetchall()
    return tuple(
        DefinitionRecord(str(a), str(b), str(c), None if d is None else str(d), str(e), str(f))
        for a, b, c, d, e, f in rows
    )
