"""The `structure` design rows (T-195, ADR 0022 §4 and §6, ADR 0014 §5).

A structure is a design row: an `entity` row of the kind `structure` that names a variant, with a lineage and
a status. Its `data` is canonical JSON (sorted keys, no NaN), so the same record always gives the same bytes
and an undo restores a row byte for byte.

A structure row holds its GUID, its name, the track it stands on (`alignment_id`, a design of its variant) and
its range `[s_from, s_to]` in absolute metres, and what it is built from: a family by the SHA-256 of its
`structure/1` text (`family`, the text kept in the `definition` table) with its parameter overrides, or an
imported model by its SHA-256 (`model`, T-192), stored and read back. `flags` hold the keys of what is wrong
with it: `structure.station_outside` when a design edit has pushed its range off its track,
`structure.alignment_missing` when its track was deleted. A flagged structure is kept, never deleted.

The rows are registered as the design table `structure`, so a variant copy, list, compare and delete sees
them. A copy into another variant names the copy of its track that the same variant copy makes.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, replace
from typing import Any

from coypu_document import design_tables
from coypu_document.design_tables import DesignRow, DesignTable

STRUCTURE_KIND = "structure"
STRUCTURE_KINDS = frozenset({STRUCTURE_KIND})
DEFINITION_KINDS = frozenset({"structure"})
"""The `definition` kind of a structure family's text (`coypu_design.structures.schema.KIND`)."""


class StructureRowError(ValueError):
    """A row's data is not a structure record."""


def canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def _number(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        raise StructureRowError(f"'{name}' is not a finite number")
    return float(value)


def _text(value: Any, name: str) -> str:
    if not isinstance(value, str):
        raise StructureRowError(f"'{name}' is not text")
    return value


def _optional_text(value: Any, name: str) -> str | None:
    return None if value is None else _text(value, name)


@dataclass(frozen=True)
class StructureRecord:
    guid: str
    name: str
    alignment_id: str
    s_from: float
    s_to: float
    family: str | None = None  # the SHA-256 of its family's text
    model: str | None = None  # the SHA-256 of an imported model (T-192)
    parameters: tuple[tuple[str, float], ...] = ()
    flags: tuple[str, ...] = ()

    def parameter_map(self) -> dict[str, float]:
        return dict(self.parameters)


def structure_text(record: StructureRecord) -> str:
    return canonical(
        {
            "guid": record.guid,
            "name": record.name,
            "alignment_id": record.alignment_id,
            "s_from": float(record.s_from),
            "s_to": float(record.s_to),
            "family": record.family,
            "model": record.model,
            "parameters": {name: float(value) for name, value in record.parameters},
            "flags": sorted(set(record.flags)),
        }
    )


def structure_of(text: str) -> StructureRecord:
    try:
        value = json.loads(text)
    except ValueError as exc:
        raise StructureRowError("the structure row is not JSON") from exc
    if not isinstance(value, dict):
        raise StructureRowError("the structure row is not a record")
    raw = value.get("parameters", {})
    if not isinstance(raw, dict):
        raise StructureRowError("the parameters are not a record")
    flags = value.get("flags", [])
    if not isinstance(flags, list):
        raise StructureRowError("'flags' is not a list")
    record = StructureRecord(
        guid=_text(value.get("guid"), "guid"),
        name=_text(value.get("name"), "name"),
        alignment_id=_text(value.get("alignment_id"), "alignment_id"),
        s_from=_number(value.get("s_from"), "s_from"),
        s_to=_number(value.get("s_to"), "s_to"),
        family=_optional_text(value.get("family"), "family"),
        model=_optional_text(value.get("model"), "model"),
        parameters=tuple(sorted((_text(k, "parameter"), _number(v, k)) for k, v in raw.items())),
        flags=tuple(_text(flag, "flags") for flag in flags),
    )
    if (record.family is None) == (record.model is None):
        raise StructureRowError("a structure is built from a family or from a model, and only one")
    return record


def named_hashes(record: StructureRecord) -> frozenset[str]:
    """The definitions a structure names in the `definition` table: its family. A model (T-192) lives in
    the model library, not in that table."""
    return frozenset() if record.family is None else frozenset({record.family})


def copy_structure_row(row: DesignRow, new_id: str, variant_id: str) -> DesignRow:
    """The copy of a structure in another variant: it stands on the copy of its track that the same variant
    copy makes (`design_tables.copy_id`)."""
    record = structure_of(row.data)
    moved = replace(record, alignment_id=design_tables.copy_id(variant_id, record.alignment_id))
    return replace(row, id=new_id, variant_id=variant_id, data=structure_text(moved))


STRUCTURE_TABLE = DesignTable(
    name="structure",
    kinds=STRUCTURE_KINDS,
    copy_row=copy_structure_row,
    rows_of_variant=design_tables.entity_rows_of_kinds(STRUCTURE_KINDS),
)

if all(table.name != STRUCTURE_TABLE.name for table in design_tables.registered()):
    design_tables.register(STRUCTURE_TABLE)
