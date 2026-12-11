"""The change-set recorder (ADR 0013 §1 and §2, T-166 B1).

A command names the row groups it touches, as keys. A group is one entity with its blobs (`("entity", id)`),
or
one source's record (`("source", id)`). Before a commit the recorder reads each group's rows from the working
copy, which still holds the state before the command, and serialises the group from the in-memory document,
which the command has changed. A group whose rows did not change is left out, so a command that changes
nothing
writes no history.

Undo writes the before-images back and redo the after-images, both through `apply`. No command code runs.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass

from coypu_document import coypub, history, migrations
from coypu_document.coypub import ProjectDocument, RowImage

RowKey = tuple[str, str]
"""A row group: `("entity", id)` or `("source", id)`."""

ENTITY = "entity"
SOURCE = "source"
VARIANT = "variant"
STAGE = "stage"
ENTITY_EXTRA_COLUMNS: tuple[str, ...] = tuple(column.split()[0] for column in migrations.ENTITY_COLUMNS)
"""The entity columns the document does not model (ADR 0014 §4), by name."""


@dataclass(frozen=True)
class Change:
    """One row group's change: the images before and after the command (or undo)."""

    key: RowKey
    before: tuple[RowImage, ...]
    after: tuple[RowImage, ...]


def key_text(key: RowKey) -> str:
    return f"{key[0]}:{key[1]}"


def key_of(text: str) -> RowKey:
    group, _, identity = text.partition(":")
    return group, identity


def _scope(key: RowKey) -> list[tuple[str, str, tuple[object, ...]]]:
    """The tables and the rows of each table that belong to `key`: (table, where clause, parameters)."""
    group, identity = key
    if group == ENTITY:
        prefix = f"{identity}/"  # an entity's arrays are keyed under its id and a slash (codec prefix)
        upper = prefix[:-1] + chr(ord(prefix[-1]) + 1)
        return [
            ("entity", "id = ?", (identity,)),
            ("blob", "id >= ? AND id < ?", (prefix, upper)),
        ]
    if group == SOURCE:
        return [("source_dataset", "id = ?", (identity,))]
    if group == VARIANT:
        return [("variant", "id = ?", (identity,))]
    if group == STAGE:
        return [("stage", "id = ?", (identity,))]
    raise ValueError(f"no row group '{group}'")


def read_rows(conn: sqlite3.Connection, key: RowKey) -> tuple[RowImage, ...]:
    """The rows of `key` as the working copy holds them now, with every column."""
    images: list[RowImage] = []
    for table, where, params in _scope(key):
        cursor = conn.execute(f"SELECT * FROM {table} WHERE {where}", params)
        columns = tuple(column[0] for column in cursor.description)
        images.extend((table, columns, tuple(row)) for row in cursor.fetchall())
    return tuple(images)


def key_images(document: ProjectDocument, key: RowKey) -> tuple[RowImage, ...]:
    """The rows of `key` as the in-memory `document` holds them: empty when the document has no such row."""
    group, identity = key
    if group == ENTITY:
        if identity in document.design:
            return (document.design[identity].image(),)
        if identity in document.alignments:
            return tuple(coypub.alignment_images(identity, document.alignments[identity]))
        if identity in document.trainsets:
            return tuple(coypub.trainset_images(identity, document.trainsets[identity]))
        if identity in document.runs:
            return tuple(coypub.run_images(identity, document.runs[identity]))
        if identity in document.overrides:
            return tuple(coypub.override_images(identity, document.overrides[identity]))
        return ()
    if group == SOURCE:
        if identity in document.sources:
            return tuple(coypub.source_images(identity, document.sources[identity]))
        return ()
    if group == VARIANT:
        return tuple(image for image in coypub.variant_images(document) if image[2][0] == identity)
    if group == STAGE:
        return tuple(image for image in coypub.stage_images(document.stages) if image[2][0] == identity)
    raise ValueError(f"no row group '{group}'")


def _differs(before: tuple[RowImage, ...], after: tuple[RowImage, ...]) -> bool:
    """Whether two images hold different values. A column that is null on both sides is not compared, so a
    row written without the schema-2 columns equals the same row read back with them."""

    def normal(images: tuple[RowImage, ...]) -> list[tuple[str, dict[str, object]]]:
        return [
            (
                table,
                {column: value for column, value in zip(columns, values, strict=True) if value is not None},
            )
            for table, columns, values in images
        ]

    return normal(before) != normal(after)


def carry_entity_columns(before: tuple[RowImage, ...], after: tuple[RowImage, ...]) -> tuple[RowImage, ...]:
    """The after-image of an entity carries every entity column (T-167 depends on it). The document models
    only `kind`, `parent` and `data`; the other columns (`variant_id`, `lineage`, `status`, `stage_id`,
    `layer`, `wbs_id`, `provenance`, `props`) keep the value the working copy holds, so a command, its undo
    and its redo all leave them as they were. A new entity has none, so those columns are null."""
    held = {
        column: value
        for table, columns, values in before
        if table == "entity"
        for column, value in zip(columns, values, strict=True)
    }
    images: list[RowImage] = []
    for table, columns, values in after:
        if table != "entity":
            images.append((table, columns, values))
            continue
        row = dict(zip(columns, values, strict=True))
        for column in ENTITY_EXTRA_COLUMNS:
            row.setdefault(column, held.get(column))
        images.append((table, tuple(row), tuple(row.values())))
    return tuple(images)


def make_changes(
    conn: sqlite3.Connection, document: ProjectDocument, keys: Iterable[RowKey]
) -> tuple[Change, ...]:
    """The changes of the groups in `keys` between the working copy and `document`. A group that is the same
    before and after is left out."""
    changes: list[Change] = []
    for key in sorted(set(keys)):
        before = read_rows(conn, key)
        after = carry_entity_columns(before, key_images(document, key))
        if _differs(before, after):
            changes.append(Change(key, before, after))
    return tuple(changes)


def apply(conn: sqlite3.Connection, key: RowKey, images: tuple[RowImage, ...]) -> None:
    """Make the rows of `key` exactly `images`: delete the group's rows, then insert the images."""
    apply_all(conn, [(key, images)])


def apply_all(conn: sqlite3.Connection, groups: Iterable[tuple[RowKey, tuple[RowImage, ...]]]) -> None:
    """Make the rows of every group exactly its images. All the groups are deleted before any image is
    inserted, so a set of rows that swap a unique value (the one preferred variant, ADR 0014 §4) applies in
    any order."""
    pairs = list(groups)
    for key, _ in pairs:
        for table, where, params in _scope(key):
            conn.execute(f"DELETE FROM {table} WHERE {where}", params)
    for _, images in pairs:
        coypub.emit_rows(conn, images)


def encode(changes: tuple[Change, ...]) -> str:
    return history.encode_change_set({key_text(c.key): (c.before, c.after) for c in changes})


def decode(text: str) -> tuple[Change, ...]:
    return tuple(
        Change(key_of(name), before, after)
        for name, (before, after) in history.decode_change_set(text).items()
    )
