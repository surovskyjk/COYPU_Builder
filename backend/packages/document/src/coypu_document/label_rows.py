"""The `place_label` design rows (T-275, ADR 0014 §5).

A place label is a design row of a variant: an `entity` row of the kind `place_label` with a variant, a
lineage and the status `new`; its `layer` column holds the label's layer, null when it has none. Its `data` is
canonical JSON (sorted keys, no NaN), so an undo restores its row byte for byte:

    {"flags": [<keys of what is wrong with it>], "label": <coypu_design.place_label.label_data>}

A variant copy of a label on a design rides the copy of that design (`design_tables.copy_id`).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, replace
from functools import lru_cache
from typing import Any, Final

from coypu_design.place_label import KIND, PlaceLabel, label_data, label_of
from coypu_document import design_tables
from coypu_document.design_tables import DesignRow, DesignTable
from coypu_document.message_keys import MESSAGES
from coypu_kernel.messages import keyed
from coypu_model.anchor import LrsAnchor

KINDS: Final = frozenset({KIND})


@dataclass(frozen=True)
class LabelRecord:
    label: PlaceLabel
    flags: tuple[str, ...] = ()


def record_text(record: LabelRecord) -> str:
    value: dict[str, Any] = {"label": label_data(record.label), "flags": sorted(set(record.flags))}
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


@lru_cache(maxsize=4096)
def record_of(data: str) -> LabelRecord:
    """The record a row's `data` holds. A row that is no place label record is refused with a keyed
    `MessageError` (a `ValueError`); a text that is not JSON raises `ValueError` too."""
    raw = json.loads(data)
    flags = raw.get("flags", []) if isinstance(raw, dict) else None
    if not isinstance(flags, list) or not all(isinstance(flag, str) for flag in flags):
        raise keyed(MESSAGES, "place_label.row_shape")
    return LabelRecord(label=label_of(raw.get("label")), flags=tuple(flags))


def copy_label_row(row: DesignRow, new_id: str, variant_id: str) -> DesignRow:
    """The copy of a label in another variant: a label on a design is on the copy of that design, which the
    same variant copy makes."""
    record = record_of(row.data)
    anchor = record.label.anchor
    data = row.data
    if isinstance(anchor, LrsAnchor):
        moved = replace(anchor, alignment_id=design_tables.copy_id(variant_id, str(anchor.alignment_id)))
        data = record_text(replace(record, label=replace(record.label, anchor=moved)))
    return replace(row, id=new_id, variant_id=variant_id, data=data)


LABEL_TABLE: Final = DesignTable(
    name=KIND,
    kinds=KINDS,
    copy_row=copy_label_row,
    rows_of_variant=design_tables.entity_rows_of_kinds(KINDS),
)

if all(table.name != LABEL_TABLE.name for table in design_tables.registered()):
    design_tables.register(LABEL_TABLE)
