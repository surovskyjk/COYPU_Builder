"""A timetable as rows of cells, in the layout of the two printed forms (T-311), written and read back.

The CSV and XLSX files hold the same rows. The **line timetable** has a table for each direction: the trips'
numbers in its first row, the day types they run on in the second, then a row for each stop. The columns
between a stop's name and the first trip hold its station, the planned running time and dwell, and whether it
is a timing point. The **vehicle timetable** has a table for each duty with a row for each trip. A row that is
empty ends a table.

**A cell of a trip** is its departure. The arrival is the planned dwell earlier, or the same time at the first
and at the last stop the trip serves. Where that does not hold for every trip of a stop, the stop has two
rows, marked as arrival and departure. A bar stands where a trip passes a stop.

Reading them is `timetable_reader`.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from typing import Any, Final

from coypu_design.timetable.model import (
    Block,
    DayType,
    Line,
    LineStop,
    Timetable,
    Trip,
    TripTime,
)
from coypu_design.timetable.resolved import Resolved
from coypu_io_reports.timetable_labels import label

ALL: Final = "all"
LINE: Final = "line"
VEHICLE: Final = "vehicle"
FORMS: Final = (LINE, VEHICLE, ALL)
PASSED: Final = "|"
DAY_S: Final = 86_400


@dataclass(frozen=True, slots=True)
class Clock:
    """A time of the service day."""

    seconds: int


@dataclass(frozen=True, slots=True)
class Span:
    """A duration."""

    seconds: int


Cell = str | int | float | Clock | Span | None


@dataclass(frozen=True)
class Sheet:
    title: str
    rows: list[list[Cell]]
    header: tuple[int, int] = (0, 0)
    """The rows and the columns a spreadsheet keeps in sight."""


def clock_text(seconds: int) -> str:
    """`H:MM`, with the seconds when there are any."""
    text = f"{seconds // 3600}:{seconds % 3600 // 60:02d}"
    return f"{text}:{seconds % 60:02d}" if seconds % 60 else text


def span_text(seconds: int) -> str:
    return f"{seconds // 60}:{seconds % 60:02d}"


def cell_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, Clock | Span):
        return clock_text(value.seconds)
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


# --- writing ------------------------------------------------------------------------------------------------


def _served(times: Sequence[TripTime | None]) -> tuple[int, int]:
    served = [index for index, time in enumerate(times) if time is not None]
    return served[0], served[-1]


def _one_row(stop: LineStop, index: int, trips: Sequence[tuple[TripTime | None, ...]]) -> bool:
    """Whether the departure alone says when each trip arrives."""
    for times in trips:
        time = times[index]
        if time is None:
            continue
        dwell = 0 if index in _served(times) else stop.dwell_s
        if time.departure_s - time.arrival_s != dwell:
            return False
    return True


def _time_cells(
    index: int, trips: Sequence[tuple[TripTime | None, ...]], *, arrival: bool = False
) -> Iterator[Cell]:
    for times in trips:
        time, (first, last) = times[index], _served(times)
        if time is None:
            yield PASSED if first < index < last else None
        else:
            yield Clock(time.arrival_s if arrival else time.departure_s)


def direction_rows(
    resolved: Resolved, line: Line, index: int, trips: Sequence[Trip], language: str
) -> list[list[Cell]]:
    """One direction's table, its heading row first."""
    direction = line.directions[index]
    times = [resolved.times(trip) for trip in trips]
    blank: list[Cell] = [None] * 5
    heads = [label(language, key) for key in ("stop", "station", "run", "dwell", "timing_point", "side")]
    rows: list[list[Cell]] = [
        [label(language, "direction"), index + 1, direction.name],
        [*heads, *(trip.number for trip in trips)],
        [label(language, "runs_on"), *blank, *(" ".join(trip.day_types) for trip in trips)],
    ]
    if any(trip.note for trip in trips):
        rows.append([label(language, "note"), *blank, *(trip.note for trip in trips)])
    for at, stop in enumerate(direction.stops):
        head: list[Cell] = [
            stop.name,
            stop.station,
            Span(stop.run_s),
            Span(stop.dwell_s),
            "x" if stop.timing_point else None,
        ]
        if _one_row(stop, at, times):
            rows.append([*head, None, *_time_cells(at, times)])
            continue
        rows.append([*head, label(language, "arrives"), *_time_cells(at, times, arrival=True)])
        rows.append([*blank, label(language, "departs"), *_time_cells(at, times)])
    return rows


def duty_rows(resolved: Resolved, block: Block, language: str) -> list[list[Cell]]:
    rows: list[list[Cell]] = [[label(language, "duty"), block.number, block.name, block.day_type]]
    if block.note:
        rows.append([label(language, "note"), block.note])
    if block.pull_out_s is not None:
        rows.append([label(language, "depot_out"), Clock(block.pull_out_s)])
    if block.pull_in_s is not None:
        rows.append([label(language, "depot_in"), Clock(block.pull_in_s)])
    keys = ("line", "direction", "trip", "from", "departure", "to", "arrival", "layover")
    rows.append([label(language, key) for key in keys])
    trips = [resolved.trips[trip] for trip in block.trips]
    for at, trip in enumerate(trips):
        start, end = resolved.ends(trip)
        layover: Cell = None
        if at + 1 < len(trips):
            stand = resolved.ends(trips[at + 1])[0].time_s - end.time_s
            layover = Span(stand) if stand >= 0 else None
        rows.append(
            [
                resolved.lines[trip.line_id].number,
                resolved.direction(trip).name or trip.direction + 1,
                trip.number,
                start.stop,
                Clock(start.time_s),
                end.stop,
                Clock(end.time_s),
                layover,
            ]
        )
    return rows


def day_types_of(timetable: Timetable, day_type: str | None) -> list[DayType]:
    return [day for day in timetable.day_types if day_type in (None, day.code)]


def trips_of(resolved: Resolved, line: Line, index: int, day_type: str | None) -> list[Trip]:
    return [
        trip
        for trip in resolved.timetable.trips
        if trip.line_id == line.id
        and trip.direction == index
        and (day_type is None or day_type in trip.day_types)
    ]


def blocks_of(resolved: Resolved, line_id: str | None, day_type: str | None) -> list[Block]:
    """The duties of the day type, and of the line when one is chosen: those that hold one of its trips."""
    return [
        block
        for block in resolved.timetable.blocks
        if day_type in (None, block.day_type)
        and (line_id is None or any(resolved.trips[trip].line_id == line_id for trip in block.trips))
    ]


def sheets_of(
    timetable: Timetable, *, form: str, line_id: str | None, day_type: str | None, language: str
) -> list[Sheet]:
    resolved = Resolved(timetable)
    first: list[list[Cell]] = [[label(language, "timetable"), timetable.name]]
    first.extend([label(language, "day"), day.code, day.name] for day in day_types_of(timetable, day_type))
    found = [Sheet(label(language, "timetable"), first)]
    if form in (LINE, ALL):
        for line in timetable.lines:
            if line_id not in (None, line.id):
                continue
            rows: list[list[Cell]] = [
                [label(language, "line"), line.number, line.name, line.mode, line.colour]
            ]
            for index in range(len(line.directions)):
                trips = trips_of(resolved, line, index, day_type)
                rows.append([])
                rows.extend(direction_rows(resolved, line, index, trips, language))
            found.append(Sheet(f"{label(language, 'line')} {line.number}", rows, (0, 1)))
    if form in (VEHICLE, ALL):
        rows = []
        for block in blocks_of(resolved, line_id, day_type):
            if rows:
                rows.append([])
            rows.extend(duty_rows(resolved, block, language))
        if rows:
            found.append(Sheet(label(language, "vehicle_timetable"), rows))
    return found
