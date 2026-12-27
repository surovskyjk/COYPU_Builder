"""The rows of a timetable's CSV file or workbook, read (T-311). Their layout is `timetable_grid`'s.

**Reading** needs less than is written: a table copied out of a spreadsheet, with the trips' numbers in its
first row and the stops in its first column, is a timetable of one line. Its planned times are then the
medians of its trips'. A time after midnight may be written 25:10 or 1:10.

**What cannot be read** is named with its sheet, row and column. In a stored timetable such a cell keeps the
stored value (`Skipped.kept`). Where no single value can be kept (a trip whose number is no number, a
stop without a name), the row or the column is left out and marked with what it may have been
(`Skipped.hides`), and `timetable_merge` refuses to take out anything because of it.
"""

from __future__ import annotations

import re
import statistics
from collections.abc import Iterable, Mapping, Sequence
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
from coypu_io_reports.timetable_cells import MAX_TEXT, clock_of, number_of, refusal, shown, span_of, whole_of
from coypu_io_reports.timetable_grid import DAY_S, cell_text
from coypu_io_reports.timetable_labels import KEYS, word
from coypu_io_reports.timetable_match import aligned, day_code, likeness
from coypu_kernel.messages import MessageError

HALF_DAY_S: Final = 43_200
MARKS: Final = ("x", "yes", "ano", "1", "•", "true")
LONG_RUN_S: Final = 1_200
LONG_DWELL_S: Final = 900
"""A longer planned time than these is compared with what the trips and the stored timetable say: `2:00` typed
for two minutes is two hours in a spreadsheet."""
TRIPS: Final = "trips"
DUTIES: Final = "duties"
ANYTHING: Final = "anything"
ROW_KEYS: Final = frozenset(
    (
        "timetable",
        "day",
        "line",
        "direction",
        "stop",
        "trip",
        "runs_on",
        "note",
        "duty",
        "depot_out",
        "depot_in",
    )
)
"""The labels that start a row which is no stop's."""


@dataclass(frozen=True)
class Skipped:
    """A row or a cell that was not read: its sheet, its line and its column from 1 (0 for the whole), and
    why. `kept` says that the stored value stays, `hides` what may have stood there."""

    sheet: str
    line: int
    reason: MessageError
    column: int = 0
    kept: bool = False
    hides: str = ""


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
    held: set[tuple[str, int]] | None = None
    """The directions the file has a table of, by their line's number; None for every direction of `lines`."""
    exported: bool = False
    """Whether an export of a timetable wrote the file."""
    unused_times: list[int] = field(default_factory=list)
    """The trips whose time was changed in the vehicle timetable alone, which changes nothing."""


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

    @property
    def key(self) -> str | None:
        """The key of the label the row starts with."""
        return KEYS.get(word(self.text(0)))


def median_plan(
    stops: Sequence[LineStop], trips: Iterable[Sequence[TripTime | None]]
) -> tuple[LineStop, ...]:
    """The stops with the medians of their trips' running times and dwells."""
    return tuple(
        replace(stop, run_s=run or 0, dwell_s=dwell or 0)
        for stop, (run, dwell) in zip(stops, medians(len(stops), trips), strict=True)
    )


def medians(count: int, trips: Iterable[Sequence[TripTime | None]]) -> list[tuple[int | None, int | None]]:
    """The trips' median running time to each stop and dwell there, None where no trip says."""
    runs: list[list[int]] = [[] for _ in range(count)]
    dwells: list[list[int]] = [[] for _ in range(count)]
    for times in trips:
        for index, time in enumerate(times):
            if time is None:
                continue
            dwells[index].append(max(time.departure_s - time.arrival_s, 0))
            before = times[index - 1] if index else None
            if before is not None:
                runs[index].append(max(time.arrival_s - before.departure_s, 0))

    def middle(values: list[int]) -> int | None:
        return int(statistics.median_low(values)) if values else None

    return [(middle(run), middle(dwell)) for run, dwell in zip(runs, dwells, strict=True)]


@dataclass
class _StopRow:
    row: Row
    stop: LineStop
    cells: dict[int, tuple[Any, int]]  # the departure, or the only time, and its line
    arrivals: dict[int, tuple[Any, int]] | None = None
    unread: dict[str, tuple[int, MessageError]] = field(default_factory=dict)
    """The columns of the planned values that could not be read, by the value's name."""


@dataclass
class _Table:
    """One direction's table as its rows say it."""

    head: Row
    columns: dict[str, int]
    trips: dict[int, int]
    days: Row | None = None
    notes: Row | None = None
    stops: list[_StopRow] = field(default_factory=list)


class _Stored:
    """The stored timetable by what a file names: numbers, not ids."""

    def __init__(self, timetable: Timetable | None) -> None:
        self.timetable = timetable or Timetable(name="", day_types=())
        self.resolved = Resolved(self.timetable)
        self.lines = {line.number: line for line in self.timetable.lines}
        self.blocks = {(block.day_type, block.number): block for block in self.timetable.blocks}
        self.trips: dict[tuple[str, int, int], list[Trip]] = {}
        for trip in self.timetable.trips:
            key = (self.resolved.lines[trip.line_id].number, trip.direction, trip.number)
            self.trips.setdefault(key, []).append(trip)

    def direction(self, line: str, index: int) -> LineDirection | None:
        held = self.lines.get(line)
        return held.directions[index] if held is not None and index < len(held.directions) else None

    def trip(self, line: str, index: int, number: int, days: Iterable[str]) -> Trip | None:
        """The trip of the number, the one that runs on the days when there are several."""
        found = self.trips.get((line, index, number), [])
        asked = set(days)
        return next(
            (trip for trip in found if asked == set(trip.day_types)),
            next(
                (trip for trip in found if asked.intersection(trip.day_types)),
                found[0] if len(found) == 1 else None,
            ),
        )


class _Reader:
    def __init__(self, stored: Timetable | None) -> None:
        self.stored = _Stored(stored)
        self.found = ReadTimetable()
        self.lines: dict[str, Line] = {}
        self.ways: dict[str, dict[int, LineDirection]] = {}
        self.line: str | None = None
        self.lost_line = False  # the last line's row could not be read, so its tables belong nowhere
        self.direction_name = ""
        self.direction_index: int | None = None
        self.duties: list[tuple[Block, list[tuple[Row, dict[str, int]]]]] = []

    def skip(
        self,
        row: Row,
        reason: MessageError,
        column: int | None = None,
        *,
        kept: bool = False,
        hides: str = "",
    ) -> None:
        """`column` counts from 0, as the cells do."""
        place = 0 if column is None else column + 1
        self.found.skipped.append(Skipped(row.sheet, row.line, reason, place, kept, hides))

    # -- the rows

    def read(self, rows: Sequence[Row]) -> ReadTimetable:
        at = 0
        while at < len(rows):
            row = rows[at]
            at += 1
            if not row:
                continue
            key = row.key
            if key == "timetable":
                self.found.name = row.text(1)[: model.MAX_NAME_CHARS]
                self.found.exported = bool(self.found.name)
            elif key == "day":
                self.day_row(row)
            elif key == "line" and KEYS.get(word(row.text(1))) != "direction":
                self.line_row(row)
            elif key == "direction":
                number = whole_of(row.text(1))
                self.direction_index = number - 1 if number in (1, 2) else None
                self.direction_name = row.text(2) or ("" if number is not None else row.text(1))
            elif key == "duty":
                at = self.duty(row, rows, at)
            elif _heads_a_table(row):
                at = self.table(row, rows, at)
            else:
                timed = any(_is_time(row, column) for column in range(1, len(row.cells)))
                self.skip(row, refusal("unknown_row", text=row.text(0)[:40]), hides=ANYTHING if timed else "")
        self.finish_lines()
        self.finish_duties()
        self.finish_days()
        return self.found

    def day_row(self, row: Row) -> None:
        code = day_code(row.text(1), self.stored.timetable.day_types) or row.text(1)
        try:
            day = model.day_type_of({"code": code, "name": row.text(2)})
        except MessageError as reason:
            self.skip(row, reason, 1, hides=ANYTHING)
            return
        if all(held.code != day.code for held in self.found.day_types):
            self.found.day_types.append(day)

    def line_row(self, row: Row) -> None:
        number = row.text(1)
        self.direction_name, self.direction_index = "", None
        was = self.stored.lines.get(number)
        raw = {"id": number, "number": number, "directions": [_TWO_STOPS]}
        try:
            line = model.line_of(raw, len(self.lines))
        except MessageError:
            limit = model.MAX_NUMBER_CHARS
            self.skip(row, refusal("bad_line_number", limit=limit), 1, hides=ANYTHING)
            self.line, self.lost_line = None, True
            return
        self.lost_line = False
        for name, at in (("name", 2), ("mode", 3), ("colour", 4)):
            if not row.text(at):
                continue
            try:
                line = replace(line, **{name: getattr(model.line_of(raw | {name: row.text(at)}, 0), name)})
            except MessageError as reason:
                if was is not None:
                    line = replace(line, **{name: getattr(was, name)})
                self.skip(row, reason, at, kept=was is not None)
        if not any(row.text(at) for at in (2, 3, 4)):
            self.found.plain.add(line.number)
        self.start_line(line)

    def start_line(self, line: Line) -> None:
        self.lines.setdefault(line.number, line)
        self.ways.setdefault(line.number, {})
        self.line = line.number

    def plain_line(self, stops: Sequence[LineStop]) -> None:
        """The line of a table that names none: the stored one with these stops, else a new one."""
        held = [
            (max(likeness(stops, way.stops) for way in line.directions), line)
            for line in self.stored.timetable.lines
        ]
        best = max(held, key=lambda pair: pair[0], default=(0.0, None))
        if best[1] is not None and best[0] > 0.5:
            number = best[1].number
        else:
            number = next(text for at in range(1, 100) if (text := str(at)) not in self.stored.lines)
        self.found.plain.add(number)
        self.start_line(model.line_of({"id": number, "number": number, "directions": [_TWO_STOPS]}, 0))

    # -- a direction's table

    def table(self, head: Row, rows: Sequence[Row], at: int) -> int:
        columns, trips = _columns(head)
        table = _Table(head, columns, trips)
        inside: list[Row] = []
        while (after := _next(rows, at, head.sheet)) < len(rows):
            row = rows[after]
            if after > at and not _goes_on(row, table):
                break
            key = row.key
            if not table.stops and key in ("runs_on", "day"):
                table.days = row
            elif not table.stops and key == "note":
                table.notes = row
            elif key in ("line", "direction", "duty", "timetable") and not _has_time(row, trips):
                break
            else:
                self.stop_row(row, table)
                inside.append(row)
            at = after + 1
        self.unnumbered(table, inside)
        if self.lost_line:
            self.skip(head, refusal("table_without_line"), hides=ANYTHING)
        elif not model.MIN_STOPS <= len(table.stops) <= model.MAX_STOPS:
            low, high = model.MIN_STOPS, model.MAX_STOPS
            self.skip(head, refusal("bad_stops", count=len(table.stops), low=low, high=high), hides=ANYTHING)
        else:
            self.direction(table)
        self.direction_name, self.direction_index = "", None
        return at

    def unnumbered(self, table: _Table, rows: Sequence[Row]) -> None:
        """The columns with times and no trip's number in their heading."""
        known = {0, *table.columns.values(), *table.trips}
        for column in range(1, max((len(row.cells) for row in rows), default=0)):
            text = table.head.text(column)
            if column in known or not any(_is_time(row, column) for row in rows):
                continue
            named = any(mark.isdigit() for mark in text) or not text
            reason = refusal("bad_trip_number", text=text[:MAX_TEXT]) if text else refusal("no_trip_number")
            self.skip(table.head, reason, column, hides=TRIPS if named else "")

    def stop_row(self, row: Row, table: _Table) -> None:
        columns, stops = table.columns, table.stops
        cells = {column: (row.value(column), row.line) for column in table.trips}
        side = KEYS.get(word(row.text(columns["side"]))) if "side" in columns else None
        before = stops[-1] if stops else None
        if (
            side == "departs"
            and before is not None
            and before.arrivals is not None
            and row.text(0) in ("", before.stop.name)
        ):
            before.cells = cells
            return
        name, unread = row.text(0), {}
        if not name or len(name) > model.MAX_NAME_CHARS or not name.isprintable():
            self.skip(row, refusal("bad_stop_name", limit=model.MAX_NAME_CHARS), 0, hides=TRIPS)
            return
        values: dict[str, Any] = {}
        for key, field_name, read in (
            ("station", "station", lambda column: number_of(row.text(column))),
            ("run", "run_s", lambda column: span_of(row.value(column))),
            ("dwell", "dwell_s", lambda column: span_of(row.value(column), whole_s=1)),
        ):
            if key not in columns:
                continue
            try:
                values[field_name] = read(columns[key])
            except MessageError as reason:
                unread[field_name] = (columns[key], reason)
        mark = row.text(columns["timing_point"]).casefold() if "timing_point" in columns else ""
        stop = LineStop(name=name, timing_point=mark in MARKS, **values)
        stops.append(_StopRow(row, stop, cells, cells if side == "arrives" else None, unread))

    def way_of(self, line: str, stops: Sequence[LineStop]) -> int | None:
        """The direction a table is for: the one its heading names, else the stored one with these stops, else
        the next. None when the line has both already."""
        taken = self.ways[line]
        free = [index for index in (0, 1) if index not in taken]
        if self.direction_index is not None:
            return self.direction_index if self.direction_index in free else None
        like = {}
        for index in free:
            stored = self.stored.direction(line, index)
            like[index] = 0.0 if stored is None else likeness(stops, stored.stops)
        return max(free, key=lambda index: like[index]) if free else None

    def planned(
        self, table: _Table, was: LineDirection | None, places: Mapping[int, int]
    ) -> tuple[list[LineStop], list[tuple[int, str, int, MessageError]]]:
        """The stops with a stored value in the place of each that could not be read, and those without."""
        plan, open_ = [], []
        for index, entry in enumerate(table.stops):
            stop = entry.stop
            stored = was.stops[places[index]] if was is not None and index in places else None
            dwell = table.columns.get("dwell")
            unread = dict(entry.unread)
            if dwell is not None and stored is not None and "dwell_s" not in unread:
                if stop.dwell_s >= LONG_DWELL_S and stop.dwell_s != stored.dwell_s:
                    reason = refusal("long_dwell", text=shown(entry.row.value(dwell)))
                    unread["dwell_s"] = (dwell, reason)
            for name, (column, reason) in unread.items():
                if stored is not None:
                    stop = replace(stop, **{name: getattr(stored, name)})
                    self.skip(entry.row, reason, column, kept=True)
                else:
                    open_.append((index, name, column, reason))
            plan.append(stop)
        return plan, open_

    def direction(self, table: _Table) -> None:
        rows, head = table.stops, table.head
        if self.line is None:
            self.plain_line([entry.stop for entry in rows])
        line = self.line or ""
        index = self.way_of(line, [entry.stop for entry in rows])
        if index is None:
            self.skip(head, refusal("third_direction", line=line), hides=ANYTHING)
            return
        was = self.stored.direction(line, index)
        places = {} if was is None else aligned([entry.stop for entry in rows], was.stops)
        plan, open_ = self.planned(table, was, places)
        times: dict[int, tuple[TripTime | None, ...]] = {}
        trips: list[Trip] = []
        for column, number in table.trips.items():
            days = self.days_of(table, column, line, index, number)
            stored = self.stored.trip(line, index, number, days or ())
            if days is None:
                if stored is None:
                    continue
                days = stored.day_types
            held = None
            if stored is not None:
                at = self.stored.resolved.times(stored)
                held = [at[places[row]] if row in places else None for row in range(len(rows))]
            read = self.trip_times(table, column, number, plan, held)
            if read is None:
                continue
            served = sum(time is not None for time in read)
            if served < 2:
                reason = model.refuse("timetable.trip_too_short", number=number)
                self.skip(head, reason, column, hides=TRIPS if served else "")
                continue
            times[column] = read
            trips.append(self.trip(table, column, number, line, index, days, stored, read))
        self.finish_plan(table, plan, open_, was, places, list(times.values()))
        name = self.direction_name[: model.MAX_NAME_CHARS]
        self.ways[line][index] = LineDirection(tuple(plan), name)
        self.found.trips.extend(trips)

    def trip(
        self,
        table: _Table,
        column: int,
        number: int,
        line: str,
        index: int,
        days: tuple[str, ...],
        stored: Trip | None,
        times: tuple[TripTime | None, ...],
    ) -> Trip:
        note = table.notes.text(column) if table.notes is not None else ""
        if table.notes is not None and (len(note) > model.MAX_NOTE_CHARS or not note.isprintable()):
            reason = refusal("bad_note", limit=model.MAX_NOTE_CHARS)
            self.skip(table.notes, reason, column, kept=stored is not None)
            note = stored.note if stored is not None else ""
        return Trip(
            id=f"trip-{len(self.found.trips)}-{column}",
            line_id=line,
            direction=index,
            number=number,
            day_types=days,
            departure_s=0,
            times=times,
            note=note,
        )

    def finish_plan(
        self,
        table: _Table,
        plan: list[LineStop],
        open_: Sequence[tuple[int, str, int, MessageError]],
        was: LineDirection | None,
        places: Mapping[int, int],
        times: Sequence[tuple[TripTime | None, ...]],
    ) -> None:
        """Puts the medians of the trips where the file has no planned time, or one that the trips and the
        stored timetable speak against."""
        said = medians(len(plan), times)
        if "run" not in table.columns:
            plan[:] = [
                replace(
                    stop, run_s=run or 0, dwell_s=stop.dwell_s if "dwell" in table.columns else dwell or 0
                )
                for stop, (run, dwell) in zip(plan, said, strict=True)
            ]
        for index, name, column, reason in open_:
            if name != "station":
                middle = said[index][0 if name == "run_s" else 1]
                plan[index] = replace(plan[index], **{name: middle or 0})
            self.skip(table.stops[index].row, reason, column)
        run = table.columns.get("run")
        for index, stop in enumerate(plan if run is not None else ()):
            if stop.run_s < LONG_RUN_S or index == 0:
                continue
            stored = was.stops[places[index]].run_s if was is not None and index in places else None
            middle = said[index][0]
            if stop.run_s == stored or (stored is None and middle is None):
                continue
            if middle is not None and middle * 4 > stop.run_s:
                continue
            entry = table.stops[index].row
            self.skip(entry, refusal("long_run", text=shown(entry.value(run))), run, kept=stored is not None)
            plan[index] = replace(stop, run_s=stored if stored is not None else middle or 0)
        plan[0] = replace(plan[0], run_s=0)

    def days_of(
        self, table: _Table, column: int, line: str, index: int, number: int
    ) -> tuple[str, ...] | None:
        """The day types a trip runs on; None when they cannot be read."""
        known = [*self.found.day_types, *self.stored.timetable.day_types]
        text = table.days.text(column) if table.days is not None else ""
        if not text:
            default = known[0].code if known else "1"
            stored = self.stored.trip(line, index, number, (default,))
            return stored.day_types if stored is not None else (default,)
        codes: list[str] = []
        for part in filter(None, re.split(r"[\s,;]+", text)):
            code = day_code(part, known)
            if code is None:
                try:
                    code = None if known else model.day_type_of({"code": part, "name": ""}).code
                except MessageError:
                    pass
                if code is None:
                    codes_known = ", ".join(dict.fromkeys(day.code for day in known))
                    reason = refusal("bad_day_type", number=number, text=part[:MAX_TEXT], codes=codes_known)
                    kept = self.stored.trip(line, index, number, ()) is not None
                    self.skip(
                        table.days or table.head, reason, column, kept=kept, hides="" if kept else TRIPS
                    )
                    return None
            if code not in codes:
                codes.append(code)
        return tuple(codes) or None

    def trip_times(
        self,
        table: _Table,
        column: int,
        number: int,
        plan: Sequence[LineStop],
        was: Sequence[TripTime | None] | None,
    ) -> tuple[TripTime | None, ...] | None:
        """The trip's times, at a cell that cannot be read the stored ones; None when there are none."""
        rows = table.stops
        kept: dict[int, TripTime | None] = {}
        raw: list[tuple[int | None, int | None]] = []
        lost = False
        for index, entry in enumerate(rows):
            pair: list[int | None] = [None, None]
            for side, cells in enumerate((entry.arrivals, entry.cells)):
                if cells is None:
                    continue
                value, line = cells[column]
                try:
                    pair[side] = clock_of(value)
                except MessageError:
                    reason = refusal("bad_trip_time", number=number, text=shown(value))
                    row = replace(entry.row, line=line)
                    self.skip(row, reason, column, kept=was is not None, hides=TRIPS if was is None else "")
                    lost = lost or was is None
                    if was is not None:
                        kept[index] = was[index]
            raw.append((pair[0], pair[1]))
        if lost:
            return None
        alone = [entry.arrivals is None for entry in rows]
        served = [index for index, pair in enumerate(raw) if pair != (None, None) or kept.get(index)]
        found: list[TripTime | None] = [None] * len(rows)
        clock = 0
        for index in served:
            arrival, departure = raw[index]
            held = kept.get(index)
            if held is not None:
                found[index], clock = held, held.departure_s
                continue
            if index in kept:
                continue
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

    def finish_lines(self) -> None:
        """The lines with a direction. One the file has no table of is the stored one."""
        held: set[tuple[str, int]] = set()
        for number, ways in self.ways.items():
            if not ways:
                continue
            all_ways = dict(ways)
            for index in (0, 1):
                stored = self.stored.direction(number, index)
                if index not in ways and stored is not None:
                    all_ways[index] = stored
            if 0 not in all_ways:  # a table of the way back alone, of a line that is new
                all_ways[0] = all_ways.pop(1)
                self.found.trips = [
                    replace(trip, direction=0) if trip.line_id == number else trip
                    for trip in self.found.trips
                ]
                ways = {0: all_ways[0]}
            held.update((number, index) for index in ways)
            directions = tuple(all_ways[index] for index in sorted(all_ways))
            self.found.lines.append(replace(self.lines[number], directions=directions))
        self.found.held = held

    # -- the duties

    def duty(self, head: Row, rows: Sequence[Row], at: int) -> int:
        known = [*self.found.day_types, *self.stored.timetable.day_types]
        day = head.text(3) or (known[0].code if known else "1")
        raw: dict[str, Any] = {
            "id": f"duty-{len(self.duties)}",
            "number": head.text(1),
            "name": head.text(2),
            "day_type": day_code(day, known) or day,
        }
        was = self.stored.blocks.get((raw["day_type"], raw["number"]))
        columns: dict[str, int] = {}
        trips: list[tuple[Row, dict[str, int]]] = []
        while (after := _next(rows, at, head.sheet)) < len(rows):
            row = rows[after]
            key = row.key
            if after > at and (key in ROW_KEYS or not columns or whole_of(row.text(columns["trip"])) is None):
                break
            if key == "duty":
                break
            at = after + 1
            if columns:
                trips.append((row, columns))
            elif key in ("depot_out", "depot_in"):
                name = "pull_out_s" if key == "depot_out" else "pull_in_s"
                try:
                    raw[name] = clock_of(row.value(1))
                except MessageError as reason:
                    raw[name] = getattr(was, name) if was is not None else None
                    self.skip(row, reason, 1, kept=was is not None)
            elif key == "note":
                raw["note"] = row.text(1)
            else:
                named = {KEYS.get(word(row.text(place))): place for place in range(len(row.cells))}
                columns = {
                    name: named[name] for name in ("line", "trip", "departure", "arrival") if name in named
                }
                if "trip" not in columns:
                    columns = {}
                    self.skip(row, refusal("unknown_row", text=row.text(0)[:40]), hides=DUTIES)
        try:
            self.duties.append((model.block_of(raw), trips))
        except MessageError:
            self.skip(head, refusal("bad_duty", limit=model.MAX_NUMBER_CHARS), hides=DUTIES)
        return at

    def finish_duties(self) -> None:
        """The duties' rows name trips by line and number, which are known once the whole file is read."""
        by_number: dict[tuple[str, int], list[Trip]] = {}
        for trip in self.found.trips:
            by_number.setdefault((trip.line_id, trip.number), []).append(trip)
        for (line, index, number), trips in self.stored.trips.items():
            if (line, index) not in (self.found.held or ()):
                by_number.setdefault((line, number), []).extend(trips)
        only = next(iter(self.lines)) if len(self.lines) == 1 else ""
        for block, rows in self.duties:
            held: list[str] = []
            for row, columns in rows:
                number = whole_of(row.text(columns["trip"]))
                line = (row.text(columns["line"]) if "line" in columns else "") or only
                if number is None:
                    text = row.text(columns["trip"])[:MAX_TEXT]
                    reason = refusal("bad_trip_number", text=text) if text else refusal("no_trip_number")
                    self.skip(row, reason, columns["trip"], hides=DUTIES)
                    continue
                named = by_number.get((line, number), [])
                departure = row.value(columns["departure"]) if "departure" in columns else None
                there = [trip for trip in named if self.ends(trip)[0] == _clock(departure)]
                right = [trip for trip in named if block.day_type in trip.day_types]
                right = [trip for trip in right if trip in there] or right or there
                free = [trip for trip in right if trip.id not in held]
                if not free:
                    self.skip(
                        row,
                        refusal("unknown_trip", line=line[:12], number=number),
                        columns["trip"],
                        hides=DUTIES,
                    )
                    continue
                held.append(free[0].id)
                self.compare_times(row, columns, free[0])
            self.found.blocks.append(replace(block, trips=tuple(held)))

    def ends(self, trip: Trip) -> tuple[int, int]:
        """When a trip of the file or of the stored timetable departs and arrives."""
        if trip.id in self.stored.resolved.trips:
            start, end = self.stored.resolved.ends(trip)
            return start.time_s, end.time_s
        served = [time for time in trip.times or () if time is not None]
        return served[0].departure_s, served[-1].arrival_s

    def compare_times(self, row: Row, columns: Mapping[str, int], trip: Trip) -> None:
        """Notes a trip whose departure or arrival stands here as neither the line timetable nor the stored
        one has it: it was changed where it has no effect."""
        was: Trip | None = self.stored.resolved.trips.get(trip.id)
        if was is None:
            was = self.stored.trip(trip.line_id, trip.direction, trip.number, trip.day_types)
        now = self.ends(trip)
        before = now if was is None else self.ends(was)
        for side, name in enumerate(("departure", "arrival")):
            if name not in columns:
                continue
            read = _clock(row.value(columns[name]))
            if read is not None and read not in (now[side], before[side]):
                if trip.number not in self.found.unused_times:
                    self.found.unused_times.append(trip.number)
                return

    def finish_days(self) -> None:
        """A day type that only a trip or a duty names is one too."""
        named = {day.code for day in self.found.day_types}
        used = [code for trip in self.found.trips for code in trip.day_types]
        used += [block.day_type for block in self.found.blocks]
        self.found.days = frozenset(named or used)
        for code in used:
            if code not in named:
                named.add(code)
                self.found.day_types.append(DayType(code))
        if not self.found.day_types:
            self.found.day_types.append(next(iter(self.stored.timetable.day_types), DayType("1")))


_TWO_STOPS: Final = {"stops": [{"name": "-"}, {"name": "-"}]}


def _next(rows: Sequence[Row], at: int, sheet: str) -> int:
    """The next row of the sheet that is not empty, else the number of the rows."""
    while at < len(rows) and not rows[at]:
        at += 1
    return at if at < len(rows) and rows[at].sheet == sheet else len(rows)


def _goes_on(row: Row, table: _Table) -> bool:
    """Whether a row after an empty one still belongs to the table: it has a time of one of its trips."""
    if row.key in ROW_KEYS:  # any other label is only a column's, so it is a stop's name here
        return row.key in ("runs_on", "note") and not table.stops
    if not row.text(0):
        return "side" in table.columns and KEYS.get(word(row.text(table.columns["side"]))) == "departs"
    planned = [table.columns[key] for key in ("run", "side") if key in table.columns]
    return _has_time(row, table.trips) or any(row.text(at) for at in planned)


def _clock(value: Any) -> int | None:
    try:
        return clock_of(value)
    except MessageError:
        return None


def _is_time(row: Row, column: int) -> bool:
    return _clock(row.value(column)) is not None


def _has_time(row: Row, trips: Iterable[int]) -> bool:
    """Whether a row of a table is a stop's: a stop may be called what a heading is."""
    return any(_is_time(row, column) for column in trips)


def _heads_a_table(row: Row) -> bool:
    key = row.key
    if key not in (None, "stop", "trip") or (key is None and row.text(0)):
        return False
    return key == "stop" or any(whole_of(row.text(at)) is not None for at in range(1, len(row.cells)))


def _columns(head: Row) -> tuple[dict[str, int], dict[int, int]]:
    """The places of a table's own columns by their label, and the trips' numbers by their column."""
    columns: dict[str, int] = {}
    trips: dict[int, int] = {}
    for at in range(1, len(head.cells)):
        number = whole_of(head.text(at))
        if number is not None:
            trips[at] = number
        elif (key := KEYS.get(word(head.text(at)))) is not None:
            columns.setdefault(key, at)
    return columns, trips


def read_rows(rows: Sequence[Row], stored: Timetable | None = None) -> ReadTimetable:
    """The timetable of the rows of every sheet, one after the other. `stored` is the timetable the file
    changes, whose values stay where the file's cannot be read."""
    return _Reader(stored).read(rows)
