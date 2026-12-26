"""The two printed forms of a timetable (T-311) as the tables of `coypu_io_drawings.grid_pdf`.

A line timetable has a table for each day type and direction, cut after as many trips as a page is wide. A
vehicle timetable has one for each duty. Both show the cells of the CSV and XLSX files (`timetable_grid`).
"""

from __future__ import annotations

from datetime import datetime
from typing import Final

from coypu_design.timetable.model import Block, DayType, Line, Timetable
from coypu_design.timetable.resolved import Resolved
from coypu_io_drawings.grid_pdf import WIDTH_MM, GridDocument, GridTable, grid_pdf
from coypu_io_reports import timetable_grid as grid
from coypu_io_reports.timetable_labels import label

NAME_MM: Final = 52.0
SIDE_MM: Final = 9.0
TIME_MM: Final = 13.5
OWN_COLUMNS: Final = 6
"""The columns of a line's table before its trips (`timetable_grid.direction_rows`)."""
SIDE_COLUMN: Final = 5
DUTY_MM: Final = (16.0, 60.0, 18.0, 52.0, 18.0, 52.0, 18.0, 26.0)


def _text(cell: grid.Cell) -> str:
    return grid.span_text(cell.seconds) if isinstance(cell, grid.Span) else grid.cell_text(cell)


def _day_name(day: DayType) -> str:
    return f"{day.code} – {day.name}" if day.name else day.code


def _line_tables(resolved: Resolved, line: Line, day: DayType, language: str) -> list[GridTable]:
    found = []
    room = int((WIDTH_MM - NAME_MM - SIDE_MM) / TIME_MM)
    for index, direction in enumerate(line.directions):
        trips = grid.trips_of(resolved, line, index, day.code)
        title = " · ".join(
            part for part in (f"{label(language, 'line')} {line.number}", direction.name or line.name) if part
        )
        points = [stop.timing_point for stop in direction.stops]
        for start in range(0, len(trips), room):
            part = trips[start : start + room]
            _heading, head, _days, *rows = grid.direction_rows(resolved, line, index, part, language)
            body, marked, stop = [], set(), -1
            for row in rows:
                noted = stop < 0 and any(trip.note for trip in part) and not body
                if not noted and row[0] is not None:
                    stop += 1
                    if points[stop]:
                        marked.add(len(body))
                elif not noted and points[stop]:
                    marked.add(len(body))
                body.append(tuple(_text(row[at]) for at in (0, SIDE_COLUMN)) + _cells(row))
            widths = (NAME_MM, SIDE_MM, *[TIME_MM] * len(part))
            found.append(
                GridTable(
                    title=f"{title} · {_day_name(day)}",
                    widths=widths,
                    rows=((_text(head[0]), "", *_cells(head)), *body),
                    marked=frozenset(marked),
                )
            )
    return found


def _cells(row: list[grid.Cell]) -> tuple[str, ...]:
    return tuple(_text(cell) for cell in row[OWN_COLUMNS:])


def _duty_table(resolved: Resolved, block: Block, day: DayType, language: str) -> GridTable:
    rows = grid.duty_rows(resolved, block, language)
    columns = len(DUTY_MM)
    at = next(place for place, row in enumerate(rows) if len(row) == columns)
    parts = [f"{label(language, 'duty')} {block.number}", block.name, _day_name(day)]
    for key, time in (("depot_out", block.pull_out_s), ("depot_in", block.pull_in_s)):
        if time is not None:
            parts.append(f"{label(language, key)} {grid.clock_text(time)}")
    parts.append(block.note)
    return GridTable(
        title=" · ".join(part for part in parts if part),
        widths=DUTY_MM,
        rows=tuple(tuple(_text(cell) for cell in row) for row in rows[at:]),
        right_from=columns,
    )


def timetable_pdf(
    timetable: Timetable,
    *,
    form: str,
    line_id: str | None,
    day_type: str | None,
    language: str,
    time: datetime,
) -> tuple[bytes, int]:
    """The file's bytes and its page count."""
    resolved = Resolved(timetable)
    days = grid.day_types_of(timetable, day_type)
    tables: list[GridTable] = []
    if form in (grid.LINE, grid.ALL):
        for line in timetable.lines:
            if line_id in (None, line.id):
                for day in days:
                    tables.extend(_line_tables(resolved, line, day, language))
    if form in (grid.VEHICLE, grid.ALL):
        by_code = {day.code: day for day in days}
        for block in grid.blocks_of(resolved, line_id, day_type):
            tables.append(_duty_table(resolved, block, by_code[block.day_type], language))
    kind = {grid.LINE: "line_timetable", grid.VEHICLE: "vehicle_timetable"}.get(form, "timetable")
    heading = f"{label(language, kind)}: {timetable.name}"
    document = GridDocument(
        title=heading,
        tables=tuple(tables),
        page_label=label(language, "page", page="{page}", pages="{pages}"),
        footer=f"{timetable.name} – {time.date().isoformat()}",
    )
    return grid_pdf(document, time=time)
