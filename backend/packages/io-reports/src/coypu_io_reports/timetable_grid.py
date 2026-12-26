"""A timetable as rows of cells, in the layout of the two printed forms (T-311), written and read back.

The CSV and XLSX files hold the same rows. The **line timetable** has a table for each direction: the trips'
numbers in its first row, the day types they run on in the second, then a row for each stop. The columns
between a stop's name and the first trip hold its station, the planned running time and dwell, and whether it
is a timing point. The **vehicle timetable** has a table for each duty with a row for each trip. A row that is
empty ends a table.

**A cell of a trip** is its departure. The arrival is the planned dwell earlier, or the same time at the first
and at the last stop the trip serves. Where that does not hold for every trip of a stop, the stop has two
rows, marked as arrival and departure. A bar stands where a trip passes a stop.

**Reading** needs less than is written: a table copied out of a spreadsheet, with the trips' numbers in its
first row and the stops in its first column, is a timetable of one line. Its planned times are then the
medians of its trips'. A time after midnight may be written 25:10 or 1:10. A row or a trip that cannot be read
is left out and named with its line and the reason.
"""

from __future__ import annotations

import re
import statistics
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any, Final

from coypu_design.timetable import model
from coypu_design.timetable.model import (
    Block,
    DayType,
    Line,
    LineDirection,
    LineStop,
    Timetable,
    Trip,
    TripTime,
)
from coypu_design.timetable.resolved import Resolved
from coypu_io_reports.message_keys import MESSAGES
from coypu_io_reports.timetable_labels import KEYS, label, word
from coypu_kernel.messages import MessageError, keyed

ALL: Final = "all"
LINE: Final = "line"
VEHICLE: Final = "vehicle"
FORMS: Final = (LINE, VEHICLE, ALL)
PASSED: Final = "|"
NOT_SERVED: Final = frozenset({"", "|", "-", "–", "—", "<", ">", "||"})
HALF_DAY_S: Final = 43_200
DAY_S: Final = 86_400
MARKS: Final = ("x", "yes", "ano", "1", "•", "true")
_CLOCK = re.compile(r"(\d{1,2})[:.](\d{2})(?:[:.](\d{2}))?")
_PLAIN = re.compile(r"\d{3,4}")
_SPAN = re.compile(r"(?:(\d{1,2}):)?(\d{1,4}):(\d{2})")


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


# --- reading ------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Skipped:
    """A row that was not read: its sheet, its line from 1, and why."""

    sheet: str
    line: int
    reason: MessageError


@dataclass
class ReadTimetable:
    """What a file holds. A line's id is its number, and a trip's id its place in the file. `days` are the
    day types the file speaks for: those it lists, else those its trips run on. A duty names a trip of a
    line that is not in the file by the stored trip's id."""

    name: str = ""
    day_types: list[DayType] = field(default_factory=list)
    lines: list[Line] = field(default_factory=list)
    trips: list[Trip] = field(default_factory=list)
    blocks: list[Block] = field(default_factory=list)
    skipped: list[Skipped] = field(default_factory=list)
    days: frozenset[str] = frozenset()
    plain: set[str] = field(default_factory=set)
    """The numbers of the lines the file says no more about than their number."""


@dataclass(frozen=True)
class Row:
    sheet: str
    line: int
    cells: tuple[Any, ...]

    def text(self, index: int) -> str:
        return cell_text(self.cells[index]) if index < len(self.cells) else ""

    def value(self, index: int) -> Any:
        return self.cells[index] if index < len(self.cells) else None

    def __bool__(self) -> bool:
        return any(cell_text(cell) for cell in self.cells)


def cell_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, Clock | Span):
        return clock_text(value.seconds)
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def refusal(key: str, /, **args: Any) -> MessageError:
    return keyed(MESSAGES, f"timetable_file.{key}", **args)


def clock_of(value: Any) -> int | None:
    """The seconds of a time cell, None where the trip does not stop; a `MessageError` for any other text.
    `6:30`, `6.30`, `6:30:15`, `0630` and `630` are times."""
    if isinstance(value, Clock | Span):
        return value.seconds
    if isinstance(value, float) and 0 < value < 1 and round(value * 100, 6) % 1:
        return round(value * DAY_S)  # a spreadsheet's time is a part of a day
    if isinstance(value, float) and not value.is_integer():
        value = f"{value:.2f}"
    text = cell_text(value)
    if text in NOT_SERVED:
        return None
    matched = _CLOCK.fullmatch(text)
    if matched is not None:
        hours, minutes, seconds = (int(part or 0) for part in matched.groups())
    elif _PLAIN.fullmatch(text):
        hours, minutes, seconds = int(text[:-2]), int(text[-2:]), 0
    else:
        raise refusal("bad_time", text=text[:40])
    total = hours * 3600 + minutes * 60 + seconds
    if minutes > 59 or seconds > 59 or total > model.MAX_TIME_S:
        raise refusal("bad_time", text=text[:40])
    return total


def span_of(value: Any) -> int:
    """The seconds of a duration: `1:15` is a minute and a quarter, and a plain number is minutes."""
    if isinstance(value, Clock | Span):
        return value.seconds
    text = cell_text(value).replace(",", ".")
    if not text:
        return 0
    matched = _SPAN.fullmatch(text)
    if matched is not None:
        hours, minutes, seconds = (int(part or 0) for part in matched.groups())
        return hours * 3600 + minutes * 60 + seconds
    try:
        return round(float(text) * 60)
    except (ValueError, OverflowError):
        raise refusal("bad_time", text=text[:40]) from None


def number_of(text: str) -> float | None:
    """A number with either decimal mark, None for an empty cell."""
    if not text:
        return None
    try:
        return float(text.replace("\u00a0", "").replace(" ", "").replace(",", "."))
    except ValueError:
        raise refusal("bad_number", text=text[:40]) from None


def median_plan(
    stops: Sequence[LineStop], trips: Iterable[Sequence[TripTime | None]]
) -> tuple[LineStop, ...]:
    """The stops with the medians of their trips' running times and dwells."""
    runs: list[list[int]] = [[] for _ in stops]
    dwells: list[list[int]] = [[] for _ in stops]
    for times in trips:
        for index, time in enumerate(times):
            if time is None:
                continue
            dwells[index].append(max(time.departure_s - time.arrival_s, 0))
            before = times[index - 1] if index else None
            if before is not None:
                runs[index].append(max(time.arrival_s - before.departure_s, 0))

    def middle(values: list[int]) -> int:
        return int(statistics.median_low(values)) if values else 0

    return tuple(
        replace(stop, run_s=middle(run), dwell_s=middle(dwell))
        for stop, run, dwell in zip(stops, runs, dwells, strict=True)
    )


@dataclass
class _StopRow:
    row: Row
    stop: LineStop
    cells: dict[int, tuple[Any, int]]  # the departure, or the only time, and its line
    arrivals: dict[int, tuple[Any, int]] | None = None


class _Reader:
    def __init__(self, stored: Timetable | None) -> None:
        self.stored = stored
        self.found = ReadTimetable()
        self.lines: dict[str, Line] = {}
        self.order: list[str] = []
        self.line: str | None = None
        self.direction_name = ""
        self.duties: list[tuple[Block, list[tuple[Row, dict[str, str]]]]] = []

    def skip(self, row: Row, reason: MessageError) -> None:
        self.found.skipped.append(Skipped(row.sheet, row.line, reason))

    # -- the rows

    def read(self, rows: Sequence[Row]) -> ReadTimetable:
        at = 0
        while at < len(rows):
            row = rows[at]
            at += 1
            if not row:
                continue
            key = KEYS.get(word(row.text(0)))
            if key == "timetable":
                self.found.name = row.text(1)
            elif key == "day":
                self.guarded(row, self.day_row)
            elif key == "line" and KEYS.get(word(row.text(1))) != "direction":
                self.guarded(row, self.line_row)
            elif key == "direction":
                self.direction_name = row.text(2) or ("" if _whole(row.text(1)) else row.text(1))
            elif key == "duty":
                at = self.duty(row, rows, at)
            elif _heads_a_table(row):
                at = self.table(row, rows, at)
            else:
                self.skip(row, refusal("unknown_row", text=row.text(0)[:40]))
        self.finish_duties()
        self.found.lines = [self.lines[number] for number in self.order if self.lines[number].directions]
        self.finish_days()
        return self.found

    def guarded(self, row: Row, read: Any) -> None:
        try:
            read(row)
        except MessageError as reason:
            self.skip(row, reason)

    def day_row(self, row: Row) -> None:
        self.found.day_types.append(model.day_type_of({"code": row.text(1), "name": row.text(2)}))

    def line_row(self, row: Row) -> None:
        number = row.text(1)
        raw = {"id": number, "number": number, "name": row.text(2), "directions": [_TWO_STOPS]}
        raw |= {name: row.text(at) for name, at in (("mode", 3), ("colour", 4)) if row.text(at)}
        line = model.line_of(raw, len(self.order))
        if not any(row.text(at) for at in (2, 3, 4)):
            self.found.plain.add(line.number)
        self.direction_name = ""
        self.start_line(line)

    def start_line(self, line: Line) -> None:
        if line.number not in self.lines:
            self.lines[line.number] = replace(line, directions=())
            self.order.append(line.number)
        self.line = line.number

    # -- a direction's table

    def table(self, head: Row, rows: Sequence[Row], at: int) -> int:
        columns, trips = _columns(head)
        if self.line is None:
            self.found.plain.add("1")
            self.start_line(model.line_of({"id": "1", "number": "1", "directions": [_TWO_STOPS]}, 0))
        line = self.lines[self.line or ""]
        days: dict[int, str] = {}
        notes: dict[int, str] = {}
        stops: list[_StopRow] = []
        while at < len(rows) and rows[at] and rows[at].sheet == head.sheet:
            row = rows[at]
            key = KEYS.get(word(row.text(0)))
            if not stops and key in ("runs_on", "day"):
                days = {column: row.text(column) for column in trips}
            elif not stops and key == "note":
                notes = {column: row.text(column) for column in trips}
            elif key in ("line", "direction", "duty") and not _has_time(row, trips):
                break
            else:
                self.guarded(row, lambda row: _stop_row(row, columns, trips, stops))
            at += 1
        if len(line.directions) == 2:
            self.skip(head, refusal("third_direction", line=line.number))
        elif not model.MIN_STOPS <= len(stops) <= model.MAX_STOPS:
            self.skip(head, refusal("bad_stops", count=len(stops), low=model.MIN_STOPS, high=model.MAX_STOPS))
        else:
            self.direction(line, head, columns, trips, days, notes, stops)
        self.direction_name = ""
        return at

    def direction(
        self,
        line: Line,
        head: Row,
        columns: Mapping[str, int],
        trips: Mapping[int, int],
        days: Mapping[int, str],
        notes: Mapping[int, str],
        rows: Sequence[_StopRow],
    ) -> None:
        plan = [entry.stop for entry in rows]
        times: dict[int, tuple[TripTime | None, ...]] = {}
        for column, number in trips.items():
            try:
                times[column] = _trip_times(column, plan, rows)
            except _BadCell as bad:
                reason = refusal("bad_trip", number=number, reason=str(bad.reason))
                self.found.skipped.append(Skipped(head.sheet, bad.line, reason))
        if "run" not in columns:
            plan = list(median_plan(plan, times.values()))
        plan[0] = replace(plan[0], run_s=0)
        index = len(line.directions)
        name = self.direction_name[: model.MAX_NAME_CHARS]
        direction = LineDirection(tuple(plan), name)
        self.lines[line.number] = replace(line, directions=(*line.directions, direction))
        first_code = self.found.day_types[0].code if self.found.day_types else "1"
        for column, held in times.items():
            if len([time for time in held if time is not None]) < 2:
                reason: MessageError = model.refuse("timetable.trip_too_short", number=trips[column])
                self.skip(head, reason)
                continue
            raw = {
                "id": f"trip-{len(self.found.trips)}",
                "line_id": line.number,
                "direction": index,
                "number": trips[column],
                "day_types": re.split(r"[\s,;]+", days.get(column, "")) if days.get(column) else [first_code],
                "departure_s": 0,
                "note": notes.get(column, ""),
            }
            try:
                self.found.trips.append(replace(model.trip_of(raw), times=held))
            except MessageError as wrong:
                self.skip(head, wrong)

    # -- the duties

    def duty(self, head: Row, rows: Sequence[Row], at: int) -> int:
        raw: dict[str, Any] = {
            "id": f"duty-{len(self.duties)}",
            "number": head.text(1),
            "name": head.text(2),
            "day_type": head.text(3) or (self.found.day_types[0].code if self.found.day_types else "1"),
        }
        columns: dict[str, int] = {}
        trips: list[tuple[Row, dict[str, str]]] = []
        while at < len(rows) and rows[at] and rows[at].sheet == head.sheet:
            row = rows[at]
            key = KEYS.get(word(row.text(0)))
            if key == "duty":
                break
            if columns:
                trips.append((row, {name: row.text(place) for name, place in columns.items()}))
            elif key in ("depot_out", "depot_in"):
                name = "pull_out_s" if key == "depot_out" else "pull_in_s"
                try:
                    raw[name] = clock_of(row.value(1))
                except MessageError as reason:
                    self.skip(row, reason)
            elif key == "note":
                raw["note"] = row.text(1)
            else:
                known = {KEYS.get(word(row.text(place))): place for place in range(len(row.cells))}
                columns = {name: known[name] for name in ("line", "trip", "departure") if name in known}
                if "trip" not in columns:
                    columns = {}
                    self.skip(row, refusal("unknown_row", text=row.text(0)[:40]))
            at += 1
        self.guarded(head, lambda _row: self.duties.append((model.block_of(raw), trips)))
        return at

    def finish_duties(self) -> None:
        """The duties' rows name trips by line and number, which are known once the whole file is read."""
        by_number: dict[tuple[str, int], list[Trip]] = {}
        for trip in self.found.trips:
            by_number.setdefault((trip.line_id, trip.number), []).append(trip)
        numbers = {line.id: line.number for line in self.stored.lines} if self.stored else {}
        for trip in self.stored.trips if self.stored else ():
            if numbers[trip.line_id] not in self.lines:
                by_number.setdefault((numbers[trip.line_id], trip.number), []).append(trip)
        for block, rows in self.duties:
            held: list[str] = []
            for row, cells in rows:
                number = _whole(cells["trip"])
                line = cells.get("line") or (self.order[0] if len(self.order) == 1 else "")
                if number is None:
                    self.skip(row, refusal("unknown_row", text=cells["trip"][:40]))
                    continue
                named = by_number.get((line, number), [])
                there = [trip for trip in named if _departs_at(trip, row.value(_place(row, cells)))]
                right = [trip for trip in named if block.day_type in trip.day_types]
                right = [trip for trip in right if trip in there] or right or there
                free = [trip for trip in right if trip.id not in held]
                if not free:
                    self.skip(row, refusal("unknown_trip", line=line[:12], number=number))
                    continue
                held.append(free[0].id)
            self.found.blocks.append(replace(block, trips=tuple(held)))

    def finish_days(self) -> None:
        """A day type that only a trip or a duty names is one too."""
        named = {day.code for day in self.found.day_types}
        used = [code for trip in self.found.trips for code in trip.day_types]
        used += [block.day_type for block in self.found.blocks]
        self.found.days = frozenset(named or used)
        for code in used:
            if code not in named:
                named.add(code)
                try:
                    self.found.day_types.append(model.day_type_of({"code": code, "name": ""}))
                except MessageError:
                    self.found.trips = [trip for trip in self.found.trips if code not in trip.day_types]
        if not self.found.day_types:
            self.found.day_types.append(DayType("1"))


_TWO_STOPS: Final = {"stops": [{"name": "-"}, {"name": "-"}]}


@dataclass
class _BadCell(Exception):
    line: int
    reason: MessageError


def _place(row: Row, cells: Mapping[str, str]) -> int:
    """The column of the departure in a duty's row."""
    text = cells.get("departure", "")
    return next((at for at in range(len(row.cells)) if text and row.text(at) == text), len(row.cells))


def _departs_at(trip: Trip, value: Any) -> bool:
    try:
        departure = clock_of(value)
    except MessageError:
        return False
    if trip.times is None:
        return trip.departure_s == departure
    return next(time for time in trip.times if time is not None).departure_s == departure


def _whole(text: str) -> int | None:
    """A trip's number: digits alone."""
    return int(text) if text.isascii() and text.isdigit() and len(text) < 10 else None


def _has_time(row: Row, trips: Iterable[int]) -> bool:
    """Whether a row of a table is a stop's: a stop may be called what a heading is."""
    for column in trips:
        try:
            if clock_of(row.value(column)) is not None:
                return True
        except MessageError:
            continue
    return False


def _heads_a_table(row: Row) -> bool:
    key = KEYS.get(word(row.text(0)))
    if key not in (None, "stop", "trip") or (key is None and row.text(0)):
        return False
    return key == "stop" or any(_whole(row.text(at)) is not None for at in range(1, len(row.cells)))


def _columns(head: Row) -> tuple[dict[str, int], dict[int, int]]:
    """The places of a table's own columns by their label, and the trips' numbers by their column."""
    columns: dict[str, int] = {}
    trips: dict[int, int] = {}
    for at in range(1, len(head.cells)):
        number = _whole(head.text(at))
        if number is not None:
            trips[at] = number
        elif (key := KEYS.get(word(head.text(at)))) is not None:
            columns.setdefault(key, at)
    return columns, trips


def _stop_row(row: Row, columns: Mapping[str, int], trips: Mapping[int, int], stops: list[_StopRow]) -> None:
    cells = {column: (row.value(column), row.line) for column in trips}
    side = KEYS.get(word(row.text(columns["side"]))) if "side" in columns else None
    if (
        side == "departs"
        and stops
        and stops[-1].arrivals is not None
        and row.text(0)
        in (
            "",
            stops[-1].stop.name,
        )
    ):
        stops[-1].cells = cells
        return

    def text(key: str) -> str:
        return row.text(columns[key]) if key in columns else ""

    raw = {
        "stops": [
            {
                "name": row.text(0),
                "station": number_of(text("station")),
                "run_s": span_of(row.value(columns["run"])) if "run" in columns else 0,
                "dwell_s": span_of(row.value(columns["dwell"])) if "dwell" in columns else 0,
                "timing_point": text("timing_point").casefold() in MARKS,
            },
            {"name": "-"},
        ]
    }
    # through the model's own reader, whose first stop has no running time: it is put back
    stop = model.line_of({"id": "1", "number": "1", "directions": [raw]}, 0).directions[0].stops[0]
    stop = replace(stop, run_s=model.seconds(raw["stops"][0]["run_s"], "run_s"))
    stops.append(_StopRow(row, stop, cells, cells if side == "arrives" else None))


def _trip_times(
    column: int, plan: Sequence[LineStop], rows: Sequence[_StopRow]
) -> tuple[TripTime | None, ...]:
    def cell(held: Mapping[int, tuple[Any, int]]) -> int | None:
        value, line = held[column]
        try:
            return clock_of(value)
        except MessageError as reason:
            raise _BadCell(line, reason) from None

    alone = [entry.arrivals is None for entry in rows]
    raw = [(None if entry.arrivals is None else cell(entry.arrivals), cell(entry.cells)) for entry in rows]
    served = [index for index, (arrival, departure) in enumerate(raw) if (arrival, departure) != (None, None)]
    found: list[TripTime | None] = [None] * len(rows)
    clock = 0
    for index in served:
        arrival, departure = raw[index]
        departure = departure if departure is not None else arrival
        assert departure is not None
        while departure + HALF_DAY_S < clock and departure + DAY_S <= model.MAX_TIME_S:
            departure += DAY_S  # written 1:10 after 23:50
        if arrival is None:
            inner = alone[index] and index not in (served[0], served[-1])
            arrival = departure - (min(plan[index].dwell_s, departure) if inner else 0)
        while arrival + HALF_DAY_S < clock and arrival + DAY_S <= model.MAX_TIME_S:
            arrival += DAY_S
        found[index] = TripTime(arrival, departure)
        clock = departure
    return tuple(found)


def read_rows(rows: Sequence[Row], stored: Timetable | None = None) -> ReadTimetable:
    """The timetable of the rows of every sheet, one after the other. `stored` is the timetable the file
    changes: a file of duties alone names the trips of its lines."""
    return _Reader(stored).read(rows)
