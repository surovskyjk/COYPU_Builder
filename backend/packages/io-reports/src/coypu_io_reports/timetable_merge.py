"""What a file holds, put into a timetable (T-311).

A line of the file takes the place of the stored one with its number, and its trips that of the stored trips
which run on a day type the file speaks for. A duty takes the place of the stored duties of those day types.
Everything else stays. A table holds no ids, runs, stop ids or trainsets, so a line, a direction whose stops
have the same names, a trip and a duty keep those of the stored one with the same numbers: a timetable
exported, changed in a spreadsheet and imported again still has its runs.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from typing import Final

from coypu_design.timetable.model import Block, Line, LineDirection, Timetable, Trip, whole
from coypu_io_reports.timetable_grid import ReadTimetable

EMPTY: Final = Timetable(name="", day_types=())


def _kept_direction(read: LineDirection, stored: LineDirection | None) -> LineDirection:
    if stored is None or [stop.name for stop in read.stops] != [stop.name for stop in stored.stops]:
        return read
    stops = tuple(
        replace(stop, stop_id=stop.stop_id or was.stop_id)
        for stop, was in zip(read.stops, stored.stops, strict=True)
    )
    return replace(read, stops=stops, run=read.run or stored.run)


def _kept_line(read: Line, stored: Line | None, plain: bool, new_id: Callable[[], str]) -> Line:
    if stored is None:
        return replace(read, id=new_id())
    directions = tuple(
        _kept_direction(direction, stored.directions[at] if at < len(stored.directions) else None)
        for at, direction in enumerate(read.directions)
    )
    return replace(stored if plain else read, id=stored.id, directions=directions)


def merged(read: ReadTimetable, stored: Timetable | None, name: str, new_id: Callable[[], str]) -> Timetable:
    """The checked timetable, new or changed; `name` is for a new one whose file has none."""
    old = stored or EMPTY
    was_line = {line.number: line for line in old.lines}
    lines = {
        line.number: _kept_line(line, was_line.get(line.number), line.number in read.plain, new_id)
        for line in read.lines
    }
    line_ids = {line.id: lines[line.number].id for line in read.lines}
    replaced = set(line_ids.values())

    left = [trip for trip in old.trips if trip.line_id in replaced and read.days.intersection(trip.day_types)]
    gone = {trip.id for trip in left}
    trip_ids: dict[str, str] = {}
    trips: list[Trip] = [trip for trip in old.trips if trip.id not in gone]
    by_key: dict[tuple[str, int, int, frozenset[str]], list[Trip]] = {}
    for trip in left:
        key = (trip.line_id, trip.direction, trip.number, frozenset(trip.day_types))
        by_key.setdefault(key, []).append(trip)
    for trip in read.trips:
        line_id = line_ids[trip.line_id]
        same = by_key.get((line_id, trip.direction, trip.number, frozenset(trip.day_types)))
        was = same.pop(0) if same else None
        kept = replace(
            trip,
            id=was.id if was else new_id(),
            line_id=line_id,
            trainset_id=was.trainset_id if was else None,
        )
        trip_ids[trip.id] = kept.id
        trips.append(kept)

    held = {trip.id for trip in trips}
    was_block = {(block.day_type, block.number): block for block in old.blocks}
    blocks: list[Block] = []
    for block in old.blocks:
        if read.blocks and block.day_type in read.days:
            continue
        kept_trips = tuple(trip for trip in block.trips if trip in held)
        blocks.append(block if kept_trips == block.trips else replace(block, trips=kept_trips))
    for block in read.blocks:
        stored_block = was_block.pop((block.day_type, block.number), None)
        blocks.append(
            replace(
                block,
                id=stored_block.id if stored_block else new_id(),
                trainset_id=stored_block.trainset_id if stored_block else None,
                trips=tuple(trip_ids.get(trip, trip) for trip in block.trips),
            )
        )

    days = {day.code: day for day in old.day_types}
    for day in read.day_types:
        days[day.code] = day if day.name or day.code not in days else days[day.code]
    return whole(
        Timetable(
            name=read.name or old.name or name,
            day_types=tuple(days.values()),
            lines=(
                *(lines.pop(line.number, line) for line in old.lines),
                *lines.values(),
            ),
            trips=tuple(trips),
            blocks=tuple(blocks),
        )
    )
