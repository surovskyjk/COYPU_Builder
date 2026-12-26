"""The history journal of a schema-2 working copy: the `history` table (ADR 0013 §3, ADR 0014 §4).

The journal is a linear list. Entries carry the sequence numbers 1, 2, ..., and the project's `history_cursor`
is the sequence number of the last applied entry (0 when none is applied). Undo moves the cursor back, redo
forward, and a new change deletes every entry beyond the cursor first.

A `change_set` holds, per row group, the before- and after-images the recorder wrote (see `recorder`). An
entry whose change set names no images is untracked: a change made outside the commands, such as an import
journalled before T-166 B2 made imports commands, which can be seen in the list but not undone.
"""

from __future__ import annotations

import base64
import json
import sqlite3
from dataclasses import dataclass
from typing import Any

from coypu_document.coypub import RowImage

UNTRACKED_KEY = "untracked"
"""The change-set key of an entry that was not made by a command: its value is the method that made it."""


@dataclass(frozen=True)
class Entry:
    """One row of the `history` table."""

    seq: int
    command: str
    params: str
    label: str
    time: str
    origin: str
    variant_id: str | None
    change_set: str
    revision: int

    @property
    def untracked(self) -> bool:
        return UNTRACKED_KEY in json.loads(self.change_set)


def append(conn: sqlite3.Connection, entry: Entry) -> None:
    conn.execute(
        "INSERT INTO history (seq, command, params, label, time, origin, variant_id, change_set, revision)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            entry.seq,
            entry.command,
            entry.params,
            entry.label,
            entry.time,
            entry.origin,
            entry.variant_id,
            entry.change_set,
            entry.revision,
        ),
    )


def get(conn: sqlite3.Connection, seq: int) -> Entry | None:
    row = conn.execute(
        "SELECT seq, command, params, label, time, origin, variant_id, change_set, revision"
        " FROM history WHERE seq = ?",
        (seq,),
    ).fetchone()
    return None if row is None else Entry(*row)


@dataclass(frozen=True)
class Summary:
    """The part of an entry a listing shows: never its change set (T-166 B1)."""

    seq: int
    label: str
    time: str
    origin: str


def summaries(conn: sqlite3.Connection) -> tuple[Summary, ...]:
    rows = conn.execute("SELECT seq, label, time, origin FROM history ORDER BY seq").fetchall()
    return tuple(Summary(*row) for row in rows)


@dataclass(frozen=True)
class PageEntry:
    """An entry of one page of the listing (T-182): its summary, and whether a command made it."""

    seq: int
    label: str
    time: str
    origin: str
    tracked: bool
    command: str = ""


_UNTRACKED_PREFIX = '{"' + UNTRACKED_KEY + '":'
"""How the change set of an untracked entry starts (`untracked_change_set`): a page tells an untracked entry
by this prefix, without reading the change set, which can be large."""


def page(conn: sqlite3.Connection, before_seq: int | None, limit: int) -> tuple[PageEntry, ...]:
    """The `limit` entries before `before_seq` (the latest ones when None), oldest first. Each is read by its
    key, newest first, so a page costs the same however long the journal is."""
    bound = before_seq if before_seq is not None else -1
    rows = conn.execute(
        "SELECT seq, label, time, origin, substr(change_set, 1, ?) != ?, command FROM history"
        " WHERE (? < 0 OR seq < ?) ORDER BY seq DESC LIMIT ?",
        (len(_UNTRACKED_PREFIX), _UNTRACKED_PREFIX, bound, bound, limit),
    ).fetchall()
    return tuple(
        PageEntry(seq, label, time, origin, bool(flag), command)
        for seq, label, time, origin, flag, command in reversed(rows)
    )


def count(conn: sqlite3.Connection) -> int:
    return int(conn.execute("SELECT count(*) FROM history").fetchone()[0])


def entries(conn: sqlite3.Connection) -> tuple[Entry, ...]:
    rows = conn.execute(
        "SELECT seq, command, params, label, time, origin, variant_id, change_set, revision"
        " FROM history ORDER BY seq"
    ).fetchall()
    return tuple(Entry(*row) for row in rows)


def delete_after(conn: sqlite3.Connection, cursor: int) -> None:
    """Drop every entry beyond the cursor: a new change after an undo makes them unreachable (ADR 0013 §3)."""
    conn.execute("DELETE FROM history WHERE seq > ?", (cursor,))


def set_counters(conn: sqlite3.Connection, revision: int, cursor: int) -> None:
    conn.execute("UPDATE project SET revision = ?, history_cursor = ?", (revision, cursor))


def _encode_value(value: Any) -> Any:
    if isinstance(value, bytes):
        return {"b": base64.b64encode(value).decode("ascii")}
    return value


def _decode_value(value: Any) -> Any:
    if isinstance(value, dict):
        return base64.b64decode(value["b"])
    return value


def encode_images(images: tuple[RowImage, ...]) -> list[list[Any]]:
    return [
        [table, list(columns), [_encode_value(value) for value in values]]
        for table, columns, values in images
    ]


def decode_images(raw: list[Any]) -> tuple[RowImage, ...]:
    return tuple(
        (table, tuple(columns), tuple(_decode_value(value) for value in values))
        for table, columns, values in raw
    )


def encode_change_set(changes: dict[str, tuple[tuple[RowImage, ...], tuple[RowImage, ...]]]) -> str:
    """The JSON of a change set: each key `"<group>:<id>"` with its before- and after-images."""
    value = {
        key: {"before": encode_images(before), "after": encode_images(after)}
        for key, (before, after) in changes.items()
    }
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def untracked_change_set(method: str) -> str:
    return json.dumps({UNTRACKED_KEY: method})


def decode_change_set(text: str) -> dict[str, tuple[tuple[RowImage, ...], tuple[RowImage, ...]]]:
    value = json.loads(text)
    return {key: (decode_images(item["before"]), decode_images(item["after"])) for key, item in value.items()}
