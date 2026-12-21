"""The canonical dump of a project file (ADR 0028 §3, T-231 B contract 6): two builds compared byte for byte.

`dump(project)` writes every table of the file as JSON lines, one line per row, the tables by name and the
rows by their key. A value is written so that the same content always gives the same text:

- a JSON text (an object or an array, such as `entity.data`) is re-encoded with sorted keys;
- a float is written by `repr`, which round-trips it exactly;
- a blob's array and a file's body are written as their SHA-256.

The dump leaves out what is not content: the `history` table (a build of a recipe has no undo, the app's
history has), and the volatile fields: the times (`VOLATILE_COLUMNS`, and `VOLATILE_KEYS` inside a JSON
column), the revision, which every undo and redo raises, and the lock, which is a file beside the project and
not in it. A cache table would be left out too (`EXCLUDED_TABLES`); a project file holds none today.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Any, Final

EXCLUDED_TABLES: Final = frozenset({"history"})
"""The tables the dump leaves out: the journal, whose origins, times and undo steps are not content."""

VOLATILE_COLUMNS: Final[dict[str, frozenset[str]]] = {
    "project": frozenset({"created_at", "saved_at", "revision", "name"}),  # the name is the file's stem
    "variant": frozenset({"created"}),
    "ifc_map": frozenset({"exported_at"}),
}
"""The columns of each table the dump leaves out: the times a build cannot fix, and the revision."""

VOLATILE_KEYS: Final[dict[tuple[str, str], frozenset[str]]] = {
    ("source_dataset", "data"): frozenset({"fetched_at"}),
}
"""The keys of a JSON column's object the dump leaves out, by (table, column): a time a build cannot fix, such
as when a provider's files were fetched, which the provider cache dates as it fetches them (T-242)."""

HASHED_COLUMNS: Final[dict[str, frozenset[str]]] = {
    "blob": frozenset({"data"}),
    "file_body": frozenset({"data"}),
}
"""The columns written as the SHA-256 of their bytes: an array's data and a file's body."""

_SEPARATORS: Final = (",", ":")


def dump(project: str | Path | sqlite3.Connection) -> bytes:
    """The canonical dump of a project file: `project` is the file's path or an open connection to it. Two
    files of the same content give the same bytes."""
    if isinstance(project, sqlite3.Connection):
        return b"".join(_lines(project))
    conn = sqlite3.connect(f"file:{Path(project).as_posix()}?mode=ro", uri=True)
    try:
        return b"".join(_lines(conn))
    finally:
        conn.close()


def _lines(conn: sqlite3.Connection) -> Iterator[bytes]:
    for table in _tables(conn):
        columns, key = _columns(conn, table)
        kept = [
            index for index, column in enumerate(columns) if column not in VOLATILE_COLUMNS.get(table, ())
        ]
        rows = []
        for row in conn.execute(f'SELECT * FROM "{table}"'):
            values = {columns[index]: _value(table, columns[index], row[index]) for index in kept}
            line = _encode({"table": table, "row": values})
            order = tuple(_encode(values[column]) for column in key) if key else ()
            rows.append((order, line))
        rows.sort()
        for _order, line in rows:
            yield line.encode("utf-8") + b"\n"


def _tables(conn: sqlite3.Connection) -> list[str]:
    names = conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name").fetchall()
    return [name for (name,) in names if not name.startswith("sqlite_") and name not in EXCLUDED_TABLES]


def _columns(conn: sqlite3.Connection, table: str) -> tuple[list[str], list[str]]:
    """The table's columns and its key columns in key order (none when it has no primary key)."""
    info = conn.execute(f'PRAGMA table_info("{table}")').fetchall()
    columns = [row[1] for row in info]
    key = [row[1] for row in sorted((row for row in info if row[5]), key=lambda row: row[5])]
    return columns, [column for column in key if column not in VOLATILE_COLUMNS.get(table, ())]


def _value(table: str, column: str, value: Any) -> Any:
    if column in HASHED_COLUMNS.get(table, ()) and isinstance(value, bytes | str):
        data = value if isinstance(value, bytes) else value.encode("utf-8")
        return {"sha256": hashlib.sha256(data).hexdigest()}
    if isinstance(value, bytes):
        return {"sha256": hashlib.sha256(value).hexdigest()}
    if isinstance(value, str) and value[:1] in ("{", "["):
        try:
            decoded = json.loads(value)
        except ValueError:
            return value
        left_out = VOLATILE_KEYS.get((table, column), frozenset())
        if left_out and isinstance(decoded, dict):
            decoded = {key: item for key, item in decoded.items() if key not in left_out}
        return {"json": decoded}
    return value


def _encode(value: Any) -> str:
    """JSON with sorted keys. `json` writes a float by `float.__repr__`, the shortest text that reads back as
    the same float, so a float is never rounded."""
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=_SEPARATORS)


__all__ = ["EXCLUDED_TABLES", "HASHED_COLUMNS", "VOLATILE_COLUMNS", "VOLATILE_KEYS", "dump"]
