"""What a file holds, put into a timetable (T-311).

A direction of the file takes the place of the stored one, and its trips that of the stored trips which run on
a day type the file speaks for. A duty takes the place of the stored one with its number, and a stored duty
that holds trips of the file's lines goes when the file has duties and not this one. Everything else stays:
other lines, the direction the file has no table of, and duties of other lines. A table holds no ids, runs,
stop ids or trainsets, so a line, a direction whose stops are still the same, a trip and a duty keep those of
the stored ones: a timetable exported, changed in a spreadsheet and imported again still has its runs.

**Nothing goes because it could not be read.** `merged` refuses a file whose unreadable row or cell may be a
trip, a stop or a duty that would go. `changes` counts what is added, changed and taken out.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, replace
from typing import Any, Final

from coypu_design.timetable.model import Block, Line, LineDirection, Timetable, Trip, whole
from coypu_design.timetable.resolved import Resolved
from coypu_io_reports.timetable_cells import refusal
from coypu_io_reports.timetable_match import aligned, same_way
from coypu_io_reports.timetable_reader import ANYTHING, DUTIES, TRIPS, ReadTimetable, Skipped

EMPTY: Final = Timetable(name="", day_types=())
MAX_NAMED: Final = 20


def _kept_direction(read: LineDirection, stored: LineDirection | None) -> LineDirection:
    if stored is None or read is stored:
        return read
    stops = list(read.stops)
    for index, was in aligned(read.stops, stored.stops).items():
        stops[index] = replace(stops[index], stop_id=stops[index].stop_id or stored.stops[was].stop_id)
    run = read.run or (stored.run if same_way(read, stored) else None)
    return replace(read, stops=tuple(stops), run=run)


def _kept_line(read: Line, stored: Line | None, plain: bool, new_id: Callable[[], str]) -> Line:
    if stored is None:
        return replace(read, id=new_id())
    directions = [
        _kept_direction(direction, stored.directions[at] if at < len(stored.directions) else None)
        for at, direction in enumerate(read.directions)
    ]
    directions.extend(stored.directions[len(directions) :])
    return replace(stored if plain else read, id=stored.id, directions=tuple(directions))


def _same_trips(read: ReadTimetable, stored: Sequence[Trip], line_ids: dict[str, str]) -> dict[str, Trip]:
    """The stored trip of each of the file's, by the file's id: of the same number and days, else, among those
    the file speaks for, of the same number, else one that runs at the same times on the same days."""
    left = {trip.id: trip for trip in stored}
    found: dict[str, Trip] = {}

    def match(key: Callable[[Trip, str], Any]) -> None:
        by_key: dict[Any, list[Trip]] = {}
        for trip in left.values():
            by_key.setdefault(key(trip, trip.line_id), []).append(trip)
        for trip in read.trips:
            same = by_key.get(key(trip, line_ids[trip.line_id])) if trip.id not in found else None
            if same:
                found[trip.id] = left.pop(same.pop(0).id)

    match(lambda trip, line: (line, trip.direction, trip.number, frozenset(trip.day_types)))
    left = {name: trip for name, trip in left.items() if read.days.intersection(trip.day_types)}
    match(lambda trip, line: (line, trip.direction, trip.number))
    match(lambda trip, line: (line, trip.direction, frozenset(trip.day_types), trip.times))
    return found


def merged(read: ReadTimetable, stored: Timetable | None, name: str, new_id: Callable[[], str]) -> Timetable:
    """The checked timetable, new or changed; `name` is for a new one whose file has none."""
    old = stored or EMPTY
    was_line = {line.number: line for line in old.lines}
    lines = {
        line.number: _kept_line(line, was_line.get(line.number), line.number in read.plain, new_id)
        for line in read.lines
    }
    line_ids = {line.id: lines[line.number].id for line in read.lines}
    held = read.held
    if held is None:
        held = {(line.number, index) for line in read.lines for index in range(len(line.directions))}
    ways = {(lines[number].id, index) for number, index in held}

    there = [trip for trip in old.trips if (trip.line_id, trip.direction) in ways]
    resolved = Resolved(old)
    timed = [replace(trip, times=resolved.times(trip)) for trip in there]
    same = _same_trips(read, timed, line_ids)
    gone = {trip.id for trip in there if read.days.intersection(trip.day_types)}
    gone |= {trip.id for trip in same.values()}
    trip_ids: dict[str, str] = {}
    trips: list[Trip] = [trip for trip in old.trips if trip.id not in gone]
    for trip in read.trips:
        was = same.get(trip.id)
        kept = replace(
            trip,
            id=was.id if was else new_id(),
            line_id=line_ids[trip.line_id],
            trainset_id=was.trainset_id if was else None,
        )
        trip_ids[trip.id] = kept.id
        trips.append(kept)

    days = {day.code: day for day in old.day_types}
    for day in read.day_types:
        days[day.code] = day if day.name or day.code not in days else days[day.code]
    after = whole(
        Timetable(
            name=read.name or old.name or name,
            day_types=tuple(days.values()),
            lines=(
                *(lines.get(line.number, line) for line in old.lines),
                *(line for line in lines.values() if line.number not in was_line),
            ),
            trips=tuple(trips),
            blocks=_blocks(read, old, trip_ids, {trip.id for trip in trips}, set(line_ids.values()), new_id),
        )
    )
    if stored is not None:
        _refuse_losses(read, stored, after)
    return after


def _blocks(
    read: ReadTimetable,
    old: Timetable,
    trip_ids: dict[str, str],
    held: set[str],
    line_ids: set[str],
    new_id: Callable[[], str],
) -> tuple[Block, ...]:
    was_block = {(block.day_type, block.number): block for block in old.blocks}
    named = {(block.day_type, block.number) for block in read.blocks}
    line_of = {trip.id: trip.line_id for trip in old.trips}
    every_line = line_ids >= {line.id for line in old.lines}
    blocks: list[Block] = []
    for block in old.blocks:
        if (block.day_type, block.number) in named:
            continue
        of_file = any(line_of[trip] in line_ids for trip in block.trips) if block.trips else every_line
        if read.blocks and block.day_type in read.days and line_ids and of_file:
            continue
        kept = tuple(trip for trip in block.trips if trip in held)
        blocks.append(block if kept == block.trips else replace(block, trips=kept))
    for block in read.blocks:
        was = was_block.pop((block.day_type, block.number), None)
        blocks.append(
            replace(
                block,
                id=was.id if was else new_id(),
                trainset_id=was.trainset_id if was else None,
                trips=tuple(dict.fromkeys(trip_ids.get(trip, trip) for trip in block.trips)),
            )
        )
    return tuple(blocks)


# --- what changed -------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Count:
    added: int = 0
    changed: int = 0
    removed: tuple[str, ...] = ()
    """The numbers or the names of the parts taken out."""


@dataclass(frozen=True)
class Changes:
    lines: Count
    stops: Count
    trips: Count
    blocks: Count


def _count(before: dict[str, tuple[str, Any]], after: dict[str, tuple[str, Any]]) -> Count:
    """The parts by id, each with its name and its values."""
    return Count(
        added=len(after.keys() - before.keys()),
        changed=sum(before[one][1] != after[one][1] for one in before.keys() & after.keys()),
        removed=tuple(name for one, (name, _values) in before.items() if one not in after),
    )


def _stops(before: Timetable, after: Timetable) -> Count:
    old = {(line.id, at): way for line in before.lines for at, way in enumerate(line.directions)}
    new = {(line.id, at): way for line in after.lines for at, way in enumerate(line.directions)}
    added = sum(len(way.stops) for key, way in new.items() if key not in old)
    changed, removed = 0, []
    for key, way in old.items():
        now = new[key].stops if key in new else ()
        same = aligned(now, way.stops) if now else {}
        added += len(now) - len(same)
        changed += sum(now[i] != replace(way.stops[j], stop_id=now[i].stop_id) for i, j in same.items())
        removed += [stop.name for j, stop in enumerate(way.stops) if j not in same.values()]
    return Count(added, changed, tuple(removed))


def _lines(timetable: Timetable) -> dict[str, tuple[str, Any]]:
    return {
        line.id: (
            line.number,
            (line.number, line.name, line.mode, line.colour, [way.name for way in line.directions]),
        )
        for line in timetable.lines
    }


def _trips(timetable: Timetable) -> dict[str, tuple[str, Any]]:
    resolved = Resolved(timetable)
    return {
        trip.id: (
            str(trip.number),
            (trip.number, trip.line_id, trip.direction, trip.day_types, trip.note, resolved.times(trip)),
        )
        for trip in timetable.trips
    }


def changes(before: Timetable | None, after: Timetable) -> Changes:
    old = before or EMPTY
    return Changes(
        lines=_count(_lines(old), _lines(after)),
        stops=_stops(old, after),
        trips=_count(_trips(old), _trips(after)),
        blocks=_count(
            {block.id: (block.number, block) for block in old.blocks},
            {block.id: (block.number, block) for block in after.blocks},
        ),
    )


def _column(number: int) -> str:
    """The letters a spreadsheet gives a column, counted from 1."""
    text = ""
    while number > 0:
        number, rest = divmod(number - 1, 26)
        text = chr(65 + rest) + text
    return text


def cell_name(row: Skipped) -> str:
    """The place of a cell or a row as a spreadsheet names it: `Line 4!F3`."""
    place = f"{_column(row.column or 1)}{row.line}"
    return f"{row.sheet}!{place}" if row.sheet else place


def _named(names: Iterable[str]) -> str:
    held = list(dict.fromkeys(names))
    return ", ".join(held[:MAX_NAMED]) + (", …" if len(held) > MAX_NAMED else "")


def _refuse_losses(read: ReadTimetable, stored: Timetable, after: Timetable) -> None:
    """Refuses a file that takes something out which an unreadable row or cell may hold."""

    def hiding(kind: str) -> Skipped | None:
        return next((row for row in read.skipped if row.hides in (kind, ANYTHING)), None)

    def refuse(key: str, row: Skipped, names: Iterable[str]) -> None:
        raise refusal(key, names=_named(names), place=cell_name(row))

    table, duty = hiding(TRIPS), hiding(DUTIES)
    if table is None and duty is None:
        return
    found = changes(stored, after)
    if table is not None and found.trips.removed:
        refuse("would_lose_trips", table, found.trips.removed)
    if table is not None and found.stops.removed:
        refuse("would_lose_stops", table, found.stops.removed)
    if duty is not None:
        if found.blocks.removed:
            refuse("would_lose_duties", duty, found.blocks.removed)
        number = {trip.id: str(trip.number) for trip in after.trips}
        now = {block.id: set(block.trips) for block in after.blocks}
        in_duty = set().union(*now.values()) if now else set()
        lost = [
            number[trip]
            for block in stored.blocks
            for trip in block.trips
            if trip in number and trip not in now[block.id] and trip not in in_duty
        ]
        if lost:
            refuse("would_leave_duty", duty, lost)
