"""The `timetable` design rows (T-311, ADR 0014 §5).

A timetable is one design row of a variant, as a service plan is (`run_plan_rows`): an `entity` row of the
kind `timetable` with the status `new`, whose `data` is the whole timetable as canonical JSON
(`coypu_design.timetable.model.timetable_data`), so an undo restores it byte for byte.

A variant copy moves the directions whose run is on a design onto the copy of that design
(`design_tables.copy_id`) and leaves those on an imported alignment as they are.
"""

from __future__ import annotations

import json
from dataclasses import replace
from functools import lru_cache
from typing import Final

from coypu_design.timetable.model import (
    KIND,
    Line,
    LineDirection,
    Timetable,
    timetable_data,
    timetable_of,
)
from coypu_document import design_tables
from coypu_document.design_tables import DesignRow, DesignTable

KINDS: Final = frozenset({KIND})


def timetable_text(timetable: Timetable) -> str:
    return json.dumps(
        timetable_data(timetable), sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    )


@lru_cache(maxsize=16)
def timetable_in(data: str) -> Timetable:
    """The timetable a row's `data` holds; a row that holds none raises a `ValueError` (keyed, except for a
    text that is not JSON)."""
    return timetable_of(json.loads(data))


def name_in(data: str) -> str:
    """The name of a timetable that `timetable_in` refuses, as far as there is one."""
    try:
        name = json.loads(data)["name"]
    except (ValueError, KeyError, TypeError):
        return ""
    return name if isinstance(name, str) else ""


def copy_timetable_row(row: DesignRow, new_id: str, variant_id: str) -> DesignRow:
    """The copy of a timetable in another variant, whose designs the same variant copy makes. One that cannot
    be read is copied as it is."""

    def moved(direction: LineDirection) -> LineDirection:
        if direction.run is None or not direction.run.on_design:
            return direction
        design = design_tables.copy_id(variant_id, direction.run.alignment_id)
        return replace(direction, run=replace(direction.run, alignment_id=design))

    def moved_line(line: Line) -> Line:
        return replace(line, directions=tuple(moved(direction) for direction in line.directions))

    try:
        timetable = timetable_in(row.data)
    except ValueError:
        return replace(row, id=new_id, variant_id=variant_id)
    data = timetable_text(replace(timetable, lines=tuple(moved_line(line) for line in timetable.lines)))
    return replace(row, id=new_id, variant_id=variant_id, data=data)


TIMETABLE_TABLE: Final = DesignTable(
    name=KIND,
    kinds=KINDS,
    copy_row=copy_timetable_row,
    rows_of_variant=design_tables.entity_rows_of_kinds(KINDS),
)

if all(table.name != TIMETABLE_TABLE.name for table in design_tables.registered()):
    design_tables.register(TIMETABLE_TABLE)
