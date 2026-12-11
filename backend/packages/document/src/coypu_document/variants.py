"""Variants (D17, ADR 0014 §4 and §6, T-167 contract item 2): the rules of names, the preferred variant and
the comparison of two variants by lineage. The commands that use them are in the server.

A project's variants share its context. Each design row belongs to one variant, and the copies of one design
object share its lineage, so `compare` matches rows by lineage and reports what differs.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, replace

from coypu_document.coypub import VariantRecord
from coypu_document.design_tables import COMPARED_FIELDS, DesignRow

NAME_MAX = 80
"""The longest variant name, in characters after trimming (contract item 2)."""
NOTE_MAX = 500
"""The longest variant note, in characters."""
STATE_ONLY_A = "only_a"
STATE_ONLY_B = "only_b"
STATE_SAME = "same"
STATE_CHANGED = "changed"


class VariantRefusal(ValueError):
    """A variant command the rules refuse. The message is one sentence."""


@dataclass(frozen=True)
class LineageDiff:
    """How one design object compares between two variants: its lineage, its kind, its state, and, for a
    changed object, the names of the fields that differ."""

    lineage: str
    kind: str
    state: str
    fields: tuple[str, ...]


def name_key(name: str) -> str:
    """What two names are compared by: trimmed and casefolded, so 'Base' and ' base ' are one name."""
    return name.strip().casefold()


def check_free_name(variants: Iterable[VariantRecord], name: str, except_id: str | None) -> None:
    """Refuse a name that another variant already holds (names are unique per project)."""
    key = name_key(name)
    for variant in variants:
        if variant.id != except_id and name_key(variant.name) == key:
            raise VariantRefusal(f"a variant named '{variant.name}' already exists in this project")


def prefer(variants: tuple[VariantRecord, ...], variant_id: str) -> tuple[VariantRecord, ...]:
    """The variants with `variant_id` preferred and every other one not: exactly one stays preferred."""
    return tuple(replace(variant, preferred=variant.id == variant_id) for variant in variants)


def _by_lineage(rows: Iterable[DesignRow]) -> dict[str, DesignRow]:
    by_lineage: dict[str, DesignRow] = {}
    for row in rows:
        if row.lineage in by_lineage:
            raise ValueError(f"two design rows of one variant share the lineage '{row.lineage}'")
        by_lineage[row.lineage] = row
    return by_lineage


def compare(rows_a: Iterable[DesignRow], rows_b: Iterable[DesignRow]) -> tuple[LineageDiff, ...]:
    """The comparison of two variants' design rows, matched by lineage. Fields are compared on the encoded
    row, without the id and the variant. The result is sorted by kind, then lineage."""
    left = _by_lineage(rows_a)
    right = _by_lineage(rows_b)
    diffs: list[LineageDiff] = []
    for lineage in set(left) | set(right):
        row_a = left.get(lineage)
        row_b = right.get(lineage)
        if row_b is None and row_a is not None:
            diffs.append(LineageDiff(lineage, row_a.kind, STATE_ONLY_A, ()))
        elif row_a is None and row_b is not None:
            diffs.append(LineageDiff(lineage, row_b.kind, STATE_ONLY_B, ()))
        elif row_a is not None and row_b is not None:
            values_a = row_a.field_values()
            values_b = row_b.field_values()
            differing = tuple(column for column in COMPARED_FIELDS if values_a[column] != values_b[column])
            state = STATE_CHANGED if differing else STATE_SAME
            diffs.append(LineageDiff(lineage, row_a.kind, state, differing))
    return tuple(sorted(diffs, key=lambda diff: (diff.kind, diff.lineage)))
