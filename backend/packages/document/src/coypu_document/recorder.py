"""The change-set recorder (ADR 0013 §1 and §2, T-166 B1 and B2).

A command names the row groups it touches, as keys. A group is one of:

- `("entity", id)`: an entity row (an alignment, a run, a trainset, the stops, an object override, the
  rule-pack setting, an issue note (T-189), the kept engine sources (T-170 B2c), a review topic (T-229 A), or
  a design row, which names a variant: an alignment design is one, T-167 and T-173);
- `("variant", id)` and `("stage", id)`: one variant row and one construction stage row (T-167);
- `("source", id)`: a source's header row: its record without its objects, with its settings, report
  and flags;
- `("source_objects", id)`: a source's object rows;
- `("source_files", id)`: a source's file rows, whose bytes are in `file_body` by their digest;
- `("project", "")`: the project's coordinate system and base point;
- `("ifc_map", entity_id)`: one IFC override row of an entity (ADR 0024 §3, T-222);
- `("definition", sha256)`: one definition file's row: a section a design uses (T-179), or an item or an
  assembly a placed object names (T-191), or a WBS template the project applied (T-210). A rule pack's or a
  template's row is written outside the commands, once by its content, and never undone (T-189, T-176).
- `("wbs", id)`: one node of the work breakdown structure (T-210, ADR 0027 §6);
- `("setting", key)`: one project setting, a `project_setting` row (T-210, `settings.py`).

Before a commit the recorder reads each group's rows from the working copy, which still holds the state
before the command, and serialises the group from the in-memory document, which the command has changed. A
group whose rows did not change is left out, so a command that changes nothing writes no history.

A change set never copies a blob or a file body (ADR 0013 §1): an array or a body is named by its
content, and the change keeps only the names. The bytes the after-image names are written beside the change,
with `INSERT OR IGNORE` for arrays and once per digest for bodies (`write_side_channel`), so a redo finds
them and an undo needs none.

Undo writes the before-images back and redo the after-images, both through `apply`. No command code runs.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass

from coypu_document import coypub, history, migrations
from coypu_document import engine_sources as kept_sources
from coypu_document.coypub import ProjectDocument, RowImage
from coypu_document.store import StoredFile

RowKey = tuple[str, str]
"""A row group: `(group, id)`. The project row's id is `PROJECT_KEY`."""

ENTITY = "entity"
SOURCE = "source"
SOURCE_OBJECTS = "source_objects"
SOURCE_FILES = "source_files"
PROJECT = "project"
PROJECT_KEY = ""
VARIANT = "variant"
STAGE = "stage"
DEFINITION = "definition"
IFC_MAP = "ifc_map"
WBS = "wbs"
SETTING = "setting"
BLOB_TABLE = "blob"
SIDE_TABLES = (BLOB_TABLE, coypub.FILE_BODY_TABLE)
"""The tables whose rows a commit writes beside the change, named by content: arrays and file bodies."""
ENTITY_EXTRA_COLUMNS: tuple[str, ...] = tuple(column.split()[0] for column in migrations.ENTITY_COLUMNS)
"""The entity columns the document does not model (ADR 0014 §4), by name."""


@dataclass(frozen=True)
class Change:
    """One row group's change: the images before and after the command (or undo). `blobs` are the arrays
    the after-image names, and `bodies` the file bodies its files name: both are written beside the change
    on a commit and are not part of it."""

    key: RowKey
    before: tuple[RowImage, ...]
    after: tuple[RowImage, ...]
    blobs: tuple[RowImage, ...] = ()
    bodies: tuple[StoredFile, ...] = ()


def key_text(key: RowKey) -> str:
    return f"{key[0]}:{key[1]}"


def key_of(text: str) -> RowKey:
    group, _, identity = text.partition(":")
    return group, identity


def _scope(key: RowKey) -> tuple[str, str, tuple[object, ...]] | None:
    """The table, the where clause and the parameters of the rows of `key`; None for the project row, which is
    updated in place (its schema and counters are not part of any change)."""
    group, identity = key
    if group == ENTITY:
        return "entity", "id = ?", (identity,)
    if group == SOURCE:
        return "source_dataset", "id = ?", (identity,)
    if group == SOURCE_OBJECTS:
        return "source_object", "source_id = ?", (identity,)
    if group == SOURCE_FILES:
        return "source_file", "source_id = ?", (identity,)
    if group == PROJECT:
        return None
    if group == VARIANT:
        return "variant", "id = ?", (identity,)
    if group == STAGE:
        return "stage", "id = ?", (identity,)
    if group == DEFINITION:
        return "definition", "sha256 = ?", (identity,)
    if group == IFC_MAP:
        return "ifc_map", "entity_id = ?", (identity,)
    if group == WBS:
        return "wbs", "id = ?", (identity,)
    if group == SETTING:
        return migrations.PROJECT_SETTING_TABLE, "key = ?", (identity,)
    raise ValueError(f"no row group '{group}'")


_ORDER = {"source_object": " ORDER BY rowid", "source_file": " ORDER BY ordinal"}


def read_rows(conn: sqlite3.Connection, key: RowKey) -> tuple[RowImage, ...]:
    """The rows of `key` as the working copy holds them now, with every column (the project's two place
    columns)."""
    scope = _scope(key)
    if scope is None:
        crs, base_point = conn.execute("SELECT crs, base_point FROM project").fetchone()
        return (("project", ("crs", "base_point"), (crs, base_point)),)
    table, where, params = scope
    if table == migrations.PROJECT_SETTING_TABLE and not coypub.has_table(conn, table):
        return ()
    cursor = conn.execute(f"SELECT * FROM {table} WHERE {where}{_ORDER.get(table, '')}", params)
    columns = tuple(column[0] for column in cursor.description)
    return tuple((table, columns, tuple(row)) for row in cursor.fetchall())


def key_images(document: ProjectDocument, key: RowKey) -> tuple[RowImage, ...]:
    """The rows of `key` as the in-memory `document` holds them: empty when the document has no such row. Its
    arrays and bodies are in the images as blob rows and as the files, respectively (see `make_changes`)."""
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
        if identity == coypub.STOPS_ROW_ID:
            return tuple(coypub.stops_images(document.stops))
        if identity == coypub.RULES_ROW_ID:
            return tuple(coypub.rules_images(document.rules))
        if identity in document.issue_notes:
            return tuple(coypub.issue_note_images(document.issue_notes[identity]))
        if identity == kept_sources.ROW_ID:
            stored = document.engine_sources
            return () if stored is None else tuple(coypub.engine_sources_images(stored))
        if identity in document.review_topics:
            return tuple(coypub.review_images(document.review_topics[identity], document.review_snapshots))
        return ()
    if group == SOURCE:
        if identity in document.sources:
            return tuple(coypub.source_images(identity, document.sources[identity]))
        return ()
    if group == SOURCE_OBJECTS:
        if identity in document.sources:
            return tuple(coypub.source_object_images(identity, document.sources[identity].dataset))
        return ()
    if group == SOURCE_FILES:
        if identity in document.sources:
            stored = document.sources[identity]
            rows = coypub.source_file_images(identity, stored.files)
            if not stored.linked:  # files that were links until now bring their reading's products (T-312)
                rows += coypub.product_images(stored.reading)
            return tuple(rows)
        return ()
    if group == PROJECT:
        return (coypub.place_image(document),)
    if group == VARIANT:
        return tuple(image for image in coypub.variant_images(document) if image[2][0] == identity)
    if group == STAGE:
        return tuple(image for image in coypub.stage_images(document.stages) if image[2][0] == identity)
    if group == DEFINITION:
        record = document.definitions.get(identity)
        return () if record is None else (coypub.definition_image(record),)
    if group == IFC_MAP:
        record = document.ifc_map.get(identity)
        return () if record is None else tuple(coypub.ifc_map_images((record,)))
    if group == WBS:
        return tuple(coypub.wbs_image(node) for node in document.wbs if node.id == identity)
    if group == SETTING:
        text = document.settings.get(identity)
        return () if text is None else (coypub.setting_image(identity, text),)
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


def _in_document_order(document: ProjectDocument, keys: Iterable[RowKey]) -> list[RowKey]:
    """`keys` in the order the document holds their rows; a key the document does not hold (a row the change
    deletes) comes last, by its text."""
    rank: dict[RowKey, int] = {}
    held = (
        *((VARIANT, variant.id) for variant in document.variants),
        *((WBS, node.id) for node in document.wbs),
        *((SETTING, key) for key in document.settings),
        *((DEFINITION, sha256) for sha256 in document.definitions),
        *((SOURCE, source_id) for source_id in document.sources),
        *((ENTITY, identity) for identity in document.alignments),
        *((ENTITY, identity) for identity in document.trainsets),
        *((ENTITY, identity) for identity in document.runs),
        *((ENTITY, identity) for identity in document.overrides),
        *((ENTITY, identity) for identity in document.design),
        (ENTITY, coypub.RULES_ROW_ID),
        *((ENTITY, identity) for identity in document.issue_notes),
        *((ENTITY, identity) for identity in document.review_topics),
        *((IFC_MAP, identity) for identity in document.ifc_map),
    )
    for position, key in enumerate(held):
        rank.setdefault(key, position)
    return sorted(set(keys), key=lambda key: (rank.get(key, len(rank)), key))


def make_changes(
    conn: sqlite3.Connection, document: ProjectDocument, keys: Iterable[RowKey]
) -> tuple[Change, ...]:
    """The changes of the groups in `keys` between the working copy and `document`. A group that is the same
    before and after is left out. The blob rows and the file bodies of a changed group are kept beside it.
    The changes come in the document's order, so the rows a commit inserts keep the order memory has, and a
    reopen lists them as the session did (T-166 B2: an import inserts many rows in one commit)."""
    changes: list[Change] = []
    for key in _in_document_order(document, keys):
        before = read_rows(conn, key)
        images = key_images(document, key)
        if key[0] == ENTITY:
            images = carry_entity_columns(before, images)
        after = tuple(image for image in images if image[0] not in SIDE_TABLES)
        blobs = tuple(image for image in images if image[0] in SIDE_TABLES)
        if not _differs(before, after):
            continue
        bodies: tuple[StoredFile, ...] = ()
        if key[0] == SOURCE_FILES and key[1] in document.sources:
            bodies = tuple(document.sources[key[1]].files)
        changes.append(Change(key, before, after, blobs, bodies))
    return tuple(changes)


def write_side_channel(conn: sqlite3.Connection, changes: Iterable[Change]) -> None:
    """Writes beside a commit the arrays and the file bodies its after-images name (T-166 B2). Each array
    is written once, by its content; each body once, by its digest. Undo and redo write nothing: the names
    they apply were written by the commit that made them."""
    for change in changes:
        coypub.emit_rows(conn, change.blobs)
        for file in change.bodies:
            coypub.write_body(conn, file, working=True)


def apply_all(conn: sqlite3.Connection, groups: Iterable[tuple[RowKey, tuple[RowImage, ...]]]) -> None:
    """Make the rows of each key exactly its images. Every group's rows are deleted before any image is
    inserted, so a unique index that spans groups holds while a step moves a value from one group to another
    (the one preferred variant, ADR 0014 §4, swaps between two variant rows). The project row takes its place
    columns in place, and keeps the rest."""
    groups = list(groups)
    touches_settings = any(key[0] == SETTING for key, _images in groups)
    if touches_settings:
        coypub.ensure_setting_table(
            conn
        )  # a setting's row is deleted and inserted in a table that may not exist
    for key, _images in groups:
        scope = _scope(key)
        if scope is not None:
            table, where, params = scope
            conn.execute(f"DELETE FROM {table} WHERE {where}", params)
    for key, images in groups:
        if _scope(key) is None:
            for _table, _columns, values in images:
                conn.execute("UPDATE project SET crs = ?, base_point = ?", values)
        else:
            coypub.emit_rows(conn, images)
    if touches_settings:
        coypub.drop_setting_table_if_empty(conn)


def apply(conn: sqlite3.Connection, key: RowKey, images: tuple[RowImage, ...]) -> None:
    """Make the rows of one group exactly `images` (`apply_all` of one group)."""
    apply_all(conn, ((key, images),))


def encode(changes: tuple[Change, ...]) -> str:
    return history.encode_change_set({key_text(c.key): (c.before, c.after) for c in changes})


def decode(text: str) -> tuple[Change, ...]:
    return tuple(
        Change(key_of(name), before, after)
        for name, (before, after) in history.decode_change_set(text).items()
    )
