"""The design tables of a project: the registry that variants copy, list and delete through (D17, ADR 0014 §5,
T-167 contract item 1).

A design row is an `entity` row whose `variant_id` is not null. It belongs to exactly one variant, and its
copies in other variants share its `lineage`. A context row holds null in those columns. A design table
registers the kinds of the rows it holds, how one row is copied into another variant, and how the rows of one
variant are listed. The built-in registration holds the entity rows of the kinds in `migrations.DESIGN_KINDS`.
A milestone that adds a design kind registers its table with `register`; no other code lists design tables.
"""

from __future__ import annotations

import sqlite3
import uuid
from collections.abc import Callable, Collection
from dataclasses import dataclass, replace

from coypu_document import design_codec, migrations

ENTITY_COLUMNS: tuple[str, ...] = (
    "id",
    "kind",
    "parent",
    "data",
    "variant_id",
    "lineage",
    "status",
    "stage_id",
    "layer",
    "wbs_id",
    "provenance",
    "props",
)
"""Every column of an `entity` row, in table order."""

COMPARED_FIELDS: tuple[str, ...] = tuple(
    column for column in ENTITY_COLUMNS if column not in ("id", "variant_id")
)
"""The columns `variant.compare` compares: the encoded row, without its id and its variant."""

_SELECT = "SELECT " + ", ".join(ENTITY_COLUMNS) + " FROM entity"


@dataclass(frozen=True)
class DesignRow:
    """One design row as the session holds it: its `entity` columns, the common ones of ADR 0014 §5
    included."""

    id: str
    kind: str
    parent: str | None
    data: str
    variant_id: str
    lineage: str
    status: str | None = None
    stage_id: str | None = None
    layer: str | None = None
    wbs_id: str | None = None
    provenance: str | None = None
    props: str | None = None

    def values(self) -> tuple[object, ...]:
        return tuple(getattr(self, column) for column in ENTITY_COLUMNS)

    def image(self) -> tuple[str, tuple[str, ...], tuple[object, ...]]:
        """The row as an `entity` row image, the form the change-set recorder writes (T-166 B1)."""
        return "entity", ENTITY_COLUMNS, self.values()

    def field_values(self) -> dict[str, object]:
        return {column: getattr(self, column) for column in COMPARED_FIELDS}


CopyRow = Callable[[DesignRow, str, str], DesignRow]
"""`copy_row(row, new_id, variant_id)`: the row for a copy, with the same lineage."""
RowsOfVariant = Callable[[sqlite3.Connection, str], tuple[DesignRow, ...]]
"""`rows_of_variant(conn, variant_id)`: the design rows of one variant, read from the working copy."""


@dataclass(frozen=True)
class DesignTable:
    """A registered design table: its name, the entity kinds it holds, and its copy and listing functions."""

    name: str
    kinds: frozenset[str]
    copy_row: CopyRow
    rows_of_variant: RowsOfVariant


class UnregisteredDesignRows(RuntimeError):
    """A variant holds design rows that no registered design table lists, so a variant command cannot see
    all of them. The message names the variant."""


def copy_entity_row(
    row: DesignRow, new_id: str, variant_id: str, copied_ids: Collection[str] = frozenset()
) -> DesignRow:
    """The copy of a row. A junction's generated leg names the copy of its junction, and a design that
    continues from a leg names the copy of the leg (T-187), as the same variant copy makes them. A section
    region bound to a design among `copied_ids` (the rows the same copy makes) names that design's copy
    (T-179)."""
    copied = replace(row, id=new_id, variant_id=variant_id)
    if row.kind != migrations.ALIGNMENT_DESIGN_KIND:
        return copied
    data = design_codec.remap_ids(row.data, lambda identity: copy_id(variant_id, identity), copied_ids)
    return copied if data == row.data else replace(copied, data=data)


def read_design_row(conn: sqlite3.Connection, row_id: str) -> DesignRow | None:
    """The design row with this id, or None when the id is absent or names a context row."""
    found = conn.execute(f"{_SELECT} WHERE id = ? AND variant_id IS NOT NULL", (row_id,)).fetchone()
    return None if found is None else DesignRow(*found)


def entity_rows_of_kinds(kinds: frozenset[str]) -> RowsOfVariant:
    """The listing of a table whose rows are entity rows of `kinds`: the rows of one variant, by id."""

    def rows_of_variant(conn: sqlite3.Connection, variant_id: str) -> tuple[DesignRow, ...]:
        if not kinds:
            return ()
        held = tuple(sorted(kinds))
        marks = ", ".join("?" for _ in held)
        found = conn.execute(
            f"{_SELECT} WHERE variant_id = ? AND kind IN ({marks}) ORDER BY id", (variant_id, *held)
        ).fetchall()
        return tuple(DesignRow(*values) for values in found)

    return rows_of_variant


_REGISTRY: dict[str, DesignTable] = {}

BUILT_IN = DesignTable(
    name="entity",
    kinds=migrations.DESIGN_KINDS,
    copy_row=copy_entity_row,
    rows_of_variant=entity_rows_of_kinds(migrations.DESIGN_KINDS),
)
"""The built-in registration: the entity rows of the kinds in `migrations.DESIGN_KINDS` (empty in Phase 2
until T-173 adds its kind)."""
_REGISTRY[BUILT_IN.name] = BUILT_IN


def register(table: DesignTable) -> None:
    """Add a design table. Its name must be new, and none of its kinds may belong to another table."""
    if table.name in _REGISTRY:
        raise ValueError(f"a design table named '{table.name}' is already registered")
    taken = {kind for other in _REGISTRY.values() for kind in other.kinds}
    clash = sorted(table.kinds & taken)
    if clash:
        raise ValueError(f"the kind(s) {', '.join(clash)} already belong to a design table")
    _REGISTRY[table.name] = table


def unregister(name: str) -> None:
    """Remove a design table by name. Used by tests that register a synthetic table."""
    _REGISTRY.pop(name, None)


def registered() -> tuple[DesignTable, ...]:
    return tuple(_REGISTRY.values())


def design_kinds() -> frozenset[str]:
    """Every entity kind that a registered design table holds."""
    return frozenset(kind for table in _REGISTRY.values() for kind in table.kinds)


def _table_of_kind(kind: str) -> DesignTable | None:
    for table in _REGISTRY.values():
        if kind in table.kinds:
            return table
    return None


def rows_of_variant(conn: sqlite3.Connection, variant_id: str) -> tuple[DesignRow, ...]:
    """Every design row of a variant, from all registered tables. Refused with `UnregisteredDesignRows` when
    the variant holds a row that no table lists, so no variant command can miss a row (T-167 item 3)."""
    rows: list[DesignRow] = []
    for table in _REGISTRY.values():
        rows.extend(table.rows_of_variant(conn, variant_id))
    stored = conn.execute("SELECT COUNT(*) FROM entity WHERE variant_id = ?", (variant_id,)).fetchone()[0]
    if stored != len(rows):
        raise UnregisteredDesignRows(
            f"variant '{variant_id}' holds design rows of a kind that no design table registers"
        )
    return tuple(rows)


def copy_id(variant_id: str, source_id: str) -> str:
    """The id of a row's copy in `variant_id`: derived from the two ids, so a replay gives the same ids."""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"coypu-builder:design:{variant_id}:{source_id}"))


def copy_rows(conn: sqlite3.Connection, source_variant: str, target_variant: str) -> tuple[DesignRow, ...]:
    """The copies of every design row of `source_variant` in `target_variant`, each made by its table's
    `copy_row`. Context rows are never copied: they are not design rows."""
    copies: list[DesignRow] = []
    rows = rows_of_variant(conn, source_variant)
    source_ids = frozenset(row.id for row in rows)
    for row in rows:
        table = _table_of_kind(row.kind)
        copy_row = table.copy_row if table is not None else copy_entity_row
        new_id = copy_id(target_variant, row.id)
        if copy_row is copy_entity_row:
            copies.append(copy_entity_row(row, new_id, target_variant, source_ids))
        else:
            copies.append(copy_row(row, new_id, target_variant))
    return tuple(copies)


def status_after_edit(status: str | None) -> str | None:
    """The status an object takes when it is edited (D51, T-167 item 3): an `existing` object becomes
    `modified` on its first edit, a `new` object stays `new`, and a `to_be_removed` one stays so. A context
    object (null) has no status."""
    if status is None:
        return None
    if status not in migrations.STATUSES:
        raise ValueError(f"'{status}' is not a status")
    if status == "new":
        return "new"
    if status == "to_be_removed":
        return "to_be_removed"
    return "modified"
