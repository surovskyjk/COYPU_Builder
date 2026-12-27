"""The rows and change sets that name linked files (T-312, ADR 0032): what Save may leave to a link, where an
undo finds the bytes that Save left out, and the links of a project that moves to another folder.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable, Collection, Iterable, Iterator
from dataclasses import dataclass
from typing import Any

from coypu_document.links import link_ok

_FILE_GROUP = "source_files:"  # as `recorder.key_text` begins the key of a source's file rows
_SOURCE_GROUP = "source:"
Relink = Callable[[str | None, str | None, str, str], tuple[str | None, str | None]]
"""Gives the new root and link of a file from its root, its link, its SHA-256 and its name."""


@dataclass(frozen=True)
class LinkedAt:
    """One place where a row or a change set says a content is."""

    sha256: str
    size: int
    name: str
    root: str | None
    link: str | None


def _change_sets(conn: sqlite3.Connection, group: str) -> Iterator[tuple[int, dict[str, Any]]]:
    """The change sets with a key of `group`, by their number. `instr` leaves the others unparsed. One that
    cannot be read is passed over: only its own step is lost, not a save of the project."""
    rows = conn.execute("SELECT seq, change_set FROM history WHERE instr(change_set, ?) > 0", (f'"{group}',))
    for seq, text in rows.fetchall():
        try:
            value = json.loads(text)
        except (TypeError, ValueError, RecursionError):
            continue
        if isinstance(value, dict) and any(key.startswith(group) for key in value):
            yield seq, value


def _images(value: dict[str, Any], group: str) -> Iterator[list[Any]]:
    """The row images of `group`, both sides. What a crafted file put in their place is passed over."""
    for key, sides in value.items():
        if not key.startswith(group) or not isinstance(sides, dict):
            continue
        for side in ("before", "after"):
            images = sides.get(side)
            for image in images if isinstance(images, list) else ():
                if (
                    isinstance(image, list)
                    and len(image) == 3
                    and isinstance(image[1], list)
                    and isinstance(image[2], list)
                    and len(image[1]) == len(image[2])
                    and all(isinstance(column, str) for column in image[1])
                ):
                    yield image


def _linked_row(columns: list[str], values: list[Any]) -> dict[str, Any] | None:
    """The row of a file image that names a link, or None for any other."""
    row = dict(zip(columns, values, strict=True))
    if row.get("storage") != "linked" or type(row.get("size")) is not int:
        return None
    texts = (row.get("sha256"), row.get("name"))
    places = (row.get("root"), row.get("path"))
    if not all(isinstance(text, str) for text in texts) or not link_ok(*places):
        return None
    return row


def _reading_of(text: Any) -> dict[str, Any] | None:
    try:
        reading = json.loads(text).get("reading")
    except (AttributeError, TypeError, ValueError, RecursionError):
        return None
    return reading if isinstance(reading, dict) else None


def _products(reading: dict[str, Any]) -> set[str]:
    listed = reading.get("products")
    items = listed if isinstance(listed, list) else []
    return {item["blob"] for item in items if isinstance(item, dict) and isinstance(item.get("blob"), str)}


def _header_texts(conn: sqlite3.Connection) -> Iterator[Any]:
    for (text,) in conn.execute("SELECT data FROM source_dataset"):
        yield text
    for _seq, value in _change_sets(conn, _SOURCE_GROUP):
        for _table, columns, values in _images(value, _SOURCE_GROUP):
            if "data" in columns:
                yield values[columns.index("data")]


def loose_names(conn: sqlite3.Connection, contents: Collection[str]) -> set[str]:
    """The bodies and products Save may leave out of the project although a change set names them: the bytes
    of `contents`, which a link of the project gives back, and the products of the readings made from them
    alone, which the cache or a second reading gives back. Whatever an embedded source uses now stays."""
    if not contents:
        return set()
    given = set(contents)
    loose = set(given)
    for text in _header_texts(conn):
        reading = _reading_of(text)
        files = None if reading is None else reading.get("files")
        if isinstance(files, list) and files and all(isinstance(f, str) and f in given for f in files):
            loose |= _products(reading)
    loose.difference_update(key for (key,) in conn.execute("SELECT body FROM source_file"))
    for (text,) in conn.execute(
        "SELECT data FROM source_dataset WHERE id NOT IN"
        " (SELECT source_id FROM source_file WHERE storage = 'linked')"
    ):
        reading = _reading_of(text)
        if reading is not None:
            loose -= _products(reading)
    return loose


def linked_places(conn: sqlite3.Connection, contents: Collection[str]) -> list[LinkedAt]:
    """Where the project says the bytes of `contents` are: by its rows first, then by its change sets, the
    newest first."""
    found: dict[LinkedAt, None] = {}
    for row in conn.execute(
        "SELECT sha256, size, name, root, path FROM source_file WHERE storage = 'linked'"
    ):
        found.setdefault(LinkedAt(*row))
    for _seq, value in sorted(_change_sets(conn, _FILE_GROUP), key=lambda item: -item[0]):
        for _table, columns, values in _images(value, _FILE_GROUP):
            row = _linked_row(columns, values)
            if row is not None:
                place = LinkedAt(row["sha256"], row["size"], row["name"], row["root"], row["path"])
                found.setdefault(place)
    return [place for place in found if place.sha256 in contents]


def missing_bodies(conn: sqlite3.Connection, keys: Iterable[str]) -> list[str]:
    return [
        key
        for key in dict.fromkeys(keys)
        if conn.execute("SELECT 1 FROM file_body WHERE sha256 = ?", (key,)).fetchone() is None
    ]


def relink(conn: sqlite3.Connection, change: Relink) -> None:
    """Gives every link of the project its new text, in the rows and in both sides of every change set, so an
    undo or a redo after the project moved to another folder still finds the files. The caller holds the
    transaction."""
    rows = conn.execute(
        "SELECT source_id, ordinal, root, path, sha256, name FROM source_file WHERE storage = 'linked'"
    ).fetchall()
    for source_id, ordinal, root, link, sha256, name in rows:
        conn.execute(
            "UPDATE source_file SET root = ?, path = ? WHERE source_id = ? AND ordinal = ?",
            (*change(root, link, sha256, name), source_id, ordinal),
        )
    for seq, value in _change_sets(conn, _FILE_GROUP):
        changed = False
        for image in _images(value, _FILE_GROUP):
            columns, values = image[1], image[2]
            row = _linked_row(columns, values)
            if row is None:
                continue
            root, link = change(row["root"], row["path"], row["sha256"], row["name"])
            if (root, link) != (row["root"], row["path"]):
                values[columns.index("root")] = root
                values[columns.index("path")] = link
                changed = True
        if changed:
            text = json.dumps(value, ensure_ascii=False, sort_keys=True)
            conn.execute("UPDATE history SET change_set = ? WHERE seq = ?", (text, seq))
