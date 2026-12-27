"""The timetable (T-311): the day types, the lines with their stops, the trips, and the vehicles' duties.

`timetable_of` reads a timetable from plain data and refuses with a key what does not hold together; `whole`
does the same for one put together from checked parts. Both answer the stored form, so equal timetables are
equal values and equal text:

- times are whole seconds from midnight of the service day, up to `MAX_TIME_S`;
- the trips are in the order of their line, direction, departure and number;
- a trip's `departure_s` is the departure from the first stop it serves, and its `times` are None where they
  equal its line's planned times; arrival and departure are equal at the first and the last stop it serves;
- a duty's trips are in order of departure, and the duties in the order of their day type and number.

What a timetable planner can type and then correct, such as a time that goes back, is not refused here:
`checks.issues_of` finds it.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any, Final

from coypu_design.message_keys import MESSAGES
from coypu_design.run_plan import PALETTE, PlanRun
from coypu_kernel.messages import MessageError, keyed
from coypu_kernel.modes import Mode

KIND: Final = "timetable"
MAX_LINES: Final = 40
MAX_TRIPS: Final = 5_000
MAX_BLOCKS: Final = 1_000
MAX_DAY_TYPES: Final = 20
MIN_STOPS: Final = 2
MAX_STOPS: Final = 200
MAX_TIME_S: Final = 108_000
MAX_NAME_CHARS: Final = 80
MAX_NUMBER_CHARS: Final = 12
MAX_CODE_CHARS: Final = 8
MAX_NOTE_CHARS: Final = 200
MAX_ID_CHARS: Final = 80
MAX_TRIP_NUMBER: Final = 999_999_999
MAX_STATION_M: Final = 1e8
MODES: Final = tuple(str(mode) for mode in Mode)
_COLOUR = re.compile(r"#[0-9a-f]{6}")
_CODE = re.compile(r"[^\s,;|]{1,8}")


@dataclass(frozen=True, slots=True)
class DayType:
    code: str
    name: str = ""


@dataclass(frozen=True, slots=True)
class LineStop:
    name: str
    stop_id: str | None = None
    station: float | None = None
    run_s: int = 0
    dwell_s: int = 0
    timing_point: bool = False


@dataclass(frozen=True, slots=True)
class LineDirection:
    stops: tuple[LineStop, ...]
    name: str = ""
    run: PlanRun | None = None


@dataclass(frozen=True, slots=True)
class Line:
    id: str
    number: str
    directions: tuple[LineDirection, ...]
    name: str = ""
    mode: str = Mode.LIGHT_RAIL_TRAM.value
    colour: str = PALETTE[0]


@dataclass(frozen=True, slots=True)
class TripTime:
    arrival_s: int
    departure_s: int


@dataclass(frozen=True, slots=True)
class Trip:
    id: str
    line_id: str
    direction: int
    number: int
    day_types: tuple[str, ...]
    departure_s: int
    times: tuple[TripTime | None, ...] | None = None
    trainset_id: str | None = None
    note: str = ""


@dataclass(frozen=True, slots=True)
class Block:
    id: str
    number: str
    day_type: str
    name: str = ""
    trainset_id: str | None = None
    pull_out_s: int | None = None
    pull_in_s: int | None = None
    trips: tuple[str, ...] = ()
    note: str = ""


@dataclass(frozen=True, slots=True)
class Timetable:
    name: str
    day_types: tuple[DayType, ...]
    lines: tuple[Line, ...] = ()
    trips: tuple[Trip, ...] = ()
    blocks: tuple[Block, ...] = ()


Offsets = tuple[TripTime, ...]
"""The planned times of a direction, counted from the departure from its first stop."""


def planned_offsets(direction: LineDirection) -> Offsets:
    """The dwell of the first and of the last stop counts nothing: there arrival and departure are equal."""
    clock = 0
    found = [TripTime(0, 0)]
    last = len(direction.stops) - 1
    for index, stop in enumerate(direction.stops[1:], start=1):
        arrival = clock + stop.run_s
        clock = arrival if index == last else arrival + stop.dwell_s
        found.append(TripTime(arrival, clock))
    return tuple(found)


def planned_times(offsets: Offsets, departure_s: int) -> tuple[TripTime, ...]:
    return tuple(TripTime(departure_s + at.arrival_s, departure_s + at.departure_s) for at in offsets)


# --- reading ------------------------------------------------------------------------------------------------


def refuse(key: str, **args: Any) -> MessageError:
    return keyed(MESSAGES, key, **args)


def _record(value: Any, name: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise refuse("timetable.not_record", name=name)
    return value


def _records(raw: Mapping[str, Any], name: str, low: int, high: int) -> Sequence[Any]:
    value = raw.get(name, ())
    if not isinstance(value, list | tuple):
        raise refuse("timetable.not_record", name=name)
    if not low <= len(value) <= high:
        raise refuse("timetable.bad_count", name=name, count=len(value), low=low, high=high)
    return value


def _line_of_text(raw: Mapping[str, Any], name: str, limit: int, *, needed: bool = False) -> str:
    value = raw.get(name, "")
    text = value.strip() if isinstance(value, str) else None
    if text is None or len(text) > limit or not text.isprintable() or (needed and not text):
        raise refuse("timetable.bad_line", name=name, limit=limit)
    return text


def _optional_text(raw: Mapping[str, Any], name: str) -> str | None:
    return None if raw.get(name) is None else _line_of_text(raw, name, MAX_ID_CHARS) or None


def _number(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        raise refuse("timetable.not_number", name=name)
    return value


def clock_text(value: float) -> str:
    """Seconds as `H:MM`, and `H:MM:SS` when they are no whole minutes."""
    sign, whole_s = "-" if value < 0 else "", round(abs(value))
    text = f"{sign}{whole_s // 3600}:{whole_s % 3600 // 60:02d}"
    return f"{text}:{whole_s % 60:02d}" if whole_s % 60 else text


RANGE_KEYS: Final = {
    "run_s": "timetable.bad_run_time",
    "dwell_s": "timetable.bad_dwell",
    "pull_out_s": "timetable.bad_depot_time",
    "pull_in_s": "timetable.bad_depot_time",
}
"""What a time out of its range is called; any other is a trip's."""


def seconds(value: Any, name: str) -> int:
    """A time of the service day in whole seconds."""
    if not 0 <= _number(value, name) <= MAX_TIME_S:
        raise refuse(RANGE_KEYS.get(name, "timetable.bad_time"), time=clock_text(value))
    return math.floor(value + 0.5)


def _flag(raw: Mapping[str, Any], name: str) -> bool:
    value = raw.get(name, False)
    if not isinstance(value, bool):
        raise refuse("timetable.not_record", name=name)
    return value


def day_type_of(value: Any) -> DayType:
    raw = _record(value, "day_types")
    code = raw.get("code")
    if not isinstance(code, str) or not _CODE.fullmatch(code) or not code.isprintable():
        raise refuse("timetable.bad_code", limit=MAX_CODE_CHARS)
    return DayType(code=code, name=_line_of_text(raw, "name", MAX_NAME_CHARS))


def _stop(value: Any) -> LineStop:
    raw = _record(value, "stops")
    station = raw.get("station")
    if station is not None:
        station = float(_number(station, "station"))
        if abs(station) > MAX_STATION_M:
            raise refuse("timetable.bad_station", value=station, limit=MAX_STATION_M)
    return LineStop(
        name=_line_of_text(raw, "name", MAX_NAME_CHARS, needed=True),
        stop_id=_optional_text(raw, "stop_id"),
        station=station,
        run_s=seconds(raw.get("run_s", 0), "run_s"),
        dwell_s=seconds(raw.get("dwell_s", 0), "dwell_s"),
        timing_point=_flag(raw, "timing_point"),
    )


def _run(value: Any) -> PlanRun | None:
    if value is None or isinstance(value, PlanRun):
        return value
    raw = _record(value, "run")
    direction = raw.get("direction")
    if direction not in (1, -1) or isinstance(direction, bool):
        raise refuse("timetable.not_record", name="run")
    return PlanRun(
        run_id=_line_of_text(raw, "run_id", MAX_ID_CHARS),
        alignment_id=_line_of_text(raw, "alignment_id", MAX_ID_CHARS, needed=True),
        trainset_id=_line_of_text(raw, "trainset_id", MAX_ID_CHARS, needed=True),
        direction=direction,
        tier=_optional_text(raw, "tier"),
        pattern=_optional_text(raw, "pattern"),
        on_design=_flag(raw, "on_design"),
    )


def _direction(value: Any) -> LineDirection:
    raw = _record(value, "directions")
    stops = tuple(_stop(stop) for stop in _records(raw, "stops", MIN_STOPS, MAX_STOPS))
    if stops[0].run_s:
        stops = (replace(stops[0], run_s=0), *stops[1:])
    return LineDirection(
        stops=stops, name=_line_of_text(raw, "name", MAX_NAME_CHARS), run=_run(raw.get("run"))
    )


def line_of(value: Any, index: int) -> Line:
    """`index` picks the colour of a line that names none."""
    raw = _record(value, "lines")
    mode = raw.get("mode", Mode.LIGHT_RAIL_TRAM.value)
    if mode not in MODES:
        raise refuse("timetable.bad_mode", mode=str(mode)[:MAX_CODE_CHARS], modes=", ".join(MODES))
    colour = raw.get("colour")
    colour = PALETTE[index % len(PALETTE)] if colour is None else str(colour).lower()
    if not _COLOUR.fullmatch(colour):
        raise refuse("timetable.bad_colour")
    return Line(
        id=_line_of_text(raw, "id", MAX_ID_CHARS, needed=True),
        number=_line_of_text(raw, "number", MAX_NUMBER_CHARS, needed=True),
        name=_line_of_text(raw, "name", MAX_NAME_CHARS),
        mode=str(mode),
        colour=colour,
        directions=tuple(_direction(direction) for direction in _records(raw, "directions", 1, 2)),
    )


def _trip_time(value: Any) -> TripTime | None:
    if value is None:
        return None
    if isinstance(value, Mapping):
        value = (value.get("arrival_s"), value.get("departure_s"))
    if not isinstance(value, list | tuple) or len(value) != 2:
        raise refuse("timetable.not_record", name="times")
    return TripTime(seconds(value[0], "arrival_s"), seconds(value[1], "departure_s"))


def trip_of(value: Any) -> Trip:
    raw = _record(value, "trips")
    number, direction, times = raw.get("number"), raw.get("direction", 0), raw.get("times")
    if isinstance(number, bool) or not isinstance(number, int) or not 0 <= number <= MAX_TRIP_NUMBER:
        raise refuse("timetable.bad_trip_number", limit=MAX_TRIP_NUMBER)
    if isinstance(direction, bool) or direction not in (0, 1):
        raise refuse("timetable.bad_direction", number=number)
    if times is not None and not isinstance(times, list | tuple):
        raise refuse("timetable.not_record", name="times")
    codes = _records(raw, "day_types", 1, MAX_DAY_TYPES)
    if not all(isinstance(code, str) for code in codes):
        raise refuse("timetable.not_record", name="day_types")
    return Trip(
        id=_line_of_text(raw, "id", MAX_ID_CHARS, needed=True),
        line_id=_line_of_text(raw, "line_id", MAX_ID_CHARS, needed=True),
        direction=direction,
        number=number,
        day_types=tuple(codes),
        departure_s=seconds(raw.get("departure_s"), "departure_s"),
        times=None if times is None else tuple(_trip_time(time) for time in times),
        trainset_id=_optional_text(raw, "trainset_id"),
        note=_line_of_text(raw, "note", MAX_NOTE_CHARS),
    )


def block_of(value: Any) -> Block:
    raw = _record(value, "blocks")
    trips = _records(raw, "trips", 0, MAX_TRIPS)
    if not all(isinstance(trip, str) for trip in trips):
        raise refuse("timetable.not_record", name="trips")
    pulls = {name: raw.get(name) for name in ("pull_out_s", "pull_in_s")}
    return Block(
        id=_line_of_text(raw, "id", MAX_ID_CHARS, needed=True),
        number=_line_of_text(raw, "number", MAX_NUMBER_CHARS, needed=True),
        name=_line_of_text(raw, "name", MAX_NAME_CHARS),
        day_type=_line_of_text(raw, "day_type", MAX_CODE_CHARS, needed=True),
        trainset_id=_optional_text(raw, "trainset_id"),
        trips=tuple(trips),
        note=_line_of_text(raw, "note", MAX_NOTE_CHARS),
        **{name: None if value is None else seconds(value, name) for name, value in pulls.items()},
    )


def name_of(raw: Mapping[str, Any]) -> str:
    return _line_of_text(raw, "name", MAX_NAME_CHARS, needed=True)


def timetable_of(value: Any) -> Timetable:
    """The checked timetable of a record, in its stored form; refused with a keyed `MessageError`."""
    raw = _record(value, "timetable")
    return whole(
        Timetable(
            name=name_of(raw),
            day_types=tuple(day_type_of(day) for day in _records(raw, "day_types", 1, MAX_DAY_TYPES)),
            lines=tuple(
                line_of(line, index) for index, line in enumerate(_records(raw, "lines", 0, MAX_LINES))
            ),
            trips=tuple(trip_of(trip) for trip in _records(raw, "trips", 0, MAX_TRIPS)),
            blocks=tuple(block_of(block) for block in _records(raw, "blocks", 0, MAX_BLOCKS)),
        )
    )


# --- the whole ----------------------------------------------------------------------------------------------


def _unique[T](parts: Iterable[T], key: Callable[[T], str], name: str) -> dict[str, T]:
    found: dict[str, T] = {}
    for part in parts:
        text = key(part)
        if text in found:
            raise refuse("timetable.twice", name=name, value=text)
        found[text] = part
    return found


def _count(name: str, count: int, low: int, high: int) -> None:
    if not low <= count <= high:
        raise refuse("timetable.bad_count", name=name, count=count, low=low, high=high)


def _open_ends(times: tuple[TripTime | None, ...]) -> tuple[TripTime | None, ...]:
    """The first stop served has the arrival of its departure, and the last one the departure of its arrival:
    a trip has no other time there. An arrival after the departure stays, for the check to find."""
    served = [index for index, time in enumerate(times) if time is not None]
    first, last = times[served[0]], times[served[-1]]
    found = list(times)
    if first is not None and first.arrival_s < first.departure_s:
        found[served[0]] = TripTime(first.departure_s, first.departure_s)
    if last is not None and last.arrival_s < last.departure_s:
        found[served[-1]] = TripTime(last.arrival_s, last.arrival_s)
    return tuple(found)


def _normal_trip(trip: Trip, line: Line | None, offsets: Sequence[Offsets], order: Mapping[str, int]) -> Trip:
    if line is None:
        raise refuse("timetable.trip_without_line", number=trip.number)
    if trip.direction >= len(line.directions):
        raise refuse("timetable.bad_direction", number=trip.number)
    unknown = next((code for code in trip.day_types if code not in order), None)
    if unknown is not None:
        raise refuse("timetable.unknown_day_type", code=unknown[:MAX_CODE_CHARS])
    days = tuple(sorted(set(trip.day_types), key=order.__getitem__))
    departure, times = trip.departure_s, trip.times
    if times is not None:
        plan = offsets[trip.direction]
        if len(times) != len(plan):
            raise refuse("timetable.bad_times", number=trip.number, count=len(times), stops=len(plan))
        served = [time for time in times if time is not None]
        if len(served) < 2:
            raise refuse("timetable.trip_too_short", number=trip.number)
        times = _open_ends(times)
        departure = served[0].departure_s
        earliest = min(min(time.arrival_s, time.departure_s) for time in served)
        latest = max(max(time.arrival_s, time.departure_s) for time in served)
        if earliest < 0 or latest > MAX_TIME_S:
            wrong = earliest if earliest < 0 else latest
            raise refuse("timetable.trip_out_of_day", number=trip.number, time=clock_text(wrong))
        if times == planned_times(plan, departure):
            times = None
    seconds(departure, "departure_s")
    if (days, departure, times) == (trip.day_types, trip.departure_s, trip.times):
        return trip
    return replace(trip, day_types=days, departure_s=departure, times=times)


def _departs(trip: Trip) -> tuple[int, int, str]:
    return (trip.departure_s, trip.number, trip.id)


def number_order(number: str) -> tuple[int, int, str]:
    """The order of duties and lines by their numbers: 2 before 10, and digits before letters."""
    return (0, int(number), number) if number.isascii() and number.isdigit() else (1, 0, number)


def whole(timetable: Timetable) -> Timetable:
    """The timetable in its stored form; refused with a key when its parts do not hold together."""
    _count("day_types", len(timetable.day_types), 1, MAX_DAY_TYPES)
    _count("lines", len(timetable.lines), 0, MAX_LINES)
    _count("trips", len(timetable.trips), 0, MAX_TRIPS)
    _count("blocks", len(timetable.blocks), 0, MAX_BLOCKS)
    order = {
        code: index
        for index, code in enumerate(_unique(timetable.day_types, lambda day: day.code, "day_types"))
    }
    lines = _unique(timetable.lines, lambda line: line.id, "line id")
    _unique(timetable.lines, lambda line: line.number, "line number")
    line_order = {line_id: index for index, line_id in enumerate(lines)}
    for stop in (stop for line in timetable.lines for way in line.directions for stop in way.stops):
        seconds(stop.run_s, "run_s")
        seconds(stop.dwell_s, "dwell_s")
    offsets = {line.id: [planned_offsets(one) for one in line.directions] for line in timetable.lines}
    trips = tuple(
        sorted(
            (
                _normal_trip(trip, lines.get(trip.line_id), offsets.get(trip.line_id, ()), order)
                for trip in timetable.trips
            ),
            key=lambda trip: (
                line_order[trip.line_id],
                trip.direction,
                trip.departure_s,
                trip.number,
                [order[code] for code in trip.day_types],
                trip.id,
            ),
        )
    )
    by_id = _unique(trips, lambda trip: trip.id, "trip id")
    _unique(timetable.blocks, lambda block: block.id, "duty id")
    blocks = []
    for block in timetable.blocks:
        if block.day_type not in order:
            raise refuse("timetable.unknown_day_type", code=block.day_type)
        missing = next((trip for trip in block.trips if trip not in by_id), None)
        if missing is not None:
            raise refuse("timetable.unknown_trip", number=block.number, id=missing[:MAX_ID_CHARS])
        if len(set(block.trips)) != len(block.trips):
            raise refuse("timetable.twice", name="duty", value=block.number)
        for name in ("pull_out_s", "pull_in_s"):
            if (pull := getattr(block, name)) is not None:
                seconds(pull, name)
        held = tuple(trip.id for trip in sorted((by_id[one] for one in block.trips), key=_departs))
        blocks.append(block if held == block.trips else replace(block, trips=held))
    blocks.sort(key=lambda block: (order[block.day_type], number_order(block.number), block.id))
    return replace(timetable, trips=trips, blocks=tuple(blocks))


# --- writing ------------------------------------------------------------------------------------------------


def _data(part: Any, **changed: Any) -> dict[str, Any]:
    return {name: changed[name] if name in changed else getattr(part, name) for name in part.__slots__}


def timetable_data(timetable: Timetable) -> dict[str, Any]:
    """The timetable as plain data, which `timetable_of` reads back. A trip's times are pairs."""
    return {
        "name": timetable.name,
        "day_types": [_data(day) for day in timetable.day_types],
        "lines": [
            _data(
                line,
                directions=[
                    _data(
                        direction,
                        stops=[_data(stop) for stop in direction.stops],
                        run=None
                        if direction.run is None
                        else {name: getattr(direction.run, name) for name in PlanRun.__dataclass_fields__},
                    )
                    for direction in line.directions
                ],
            )
            for line in timetable.lines
        ],
        "trips": [
            _data(
                trip,
                times=None
                if trip.times is None
                else [None if time is None else (time.arrival_s, time.departure_s) for time in trip.times],
            )
            for trip in timetable.trips
        ],
        "blocks": [_data(block) for block in timetable.blocks],
    }
