"""A timetable as a GTFS feed, both ways (T-311): the open exchange format of public transport, a ZIP archive
of CSV tables.

**Written:** `agency`, `stops`, `routes`, `trips`, `stop_times`, `calendar` and `feed_info`. A line is a
route, a duty a `block_id`, and the day types a trip runs on together are one service. Stops of one name are
one stop. A feed holds no planned times, no duties without trips and no day types, so five more tables whose
names start with `coypu_` hold them; a program that does not know them leaves them out, as the format says.

**Two things need a look** before a feed is given to anyone, and the export says so: the position of a stop
whose line has no run, and the weekdays of a day type whose code says nothing about them (`WEEKDAYS`).

**Read:** any feed with those tables. A direction's stops are the union of its trips' stops in their order,
and its planned times the medians of its trips' unless the feed holds ours. Only the known tables are opened,
by their names, wherever the archive says they lie; nothing is unpacked onto the disk.
"""

from __future__ import annotations

import csv
import io
import re
from collections import defaultdict
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import replace
from typing import Any, Final
from zipfile import ZIP_DEFLATED, BadZipFile, ZipFile, ZipInfo

from coypu_design.timetable import model
from coypu_design.timetable.model import Line, LineDirection, LineStop, Timetable, Trip, TripTime
from coypu_design.timetable.resolved import Resolved
from coypu_io_reports.csv_writer import FORMULA_STARTS, TEXT_MARK, text_guarded_from_formulas
from coypu_io_reports.timetable_cells import refusal
from coypu_io_reports.timetable_files import checked_archive
from coypu_io_reports.timetable_reader import ANYTHING, ReadTimetable, Skipped, median_plan
from coypu_io_reports.xlsx_writer import ZIP_DATE
from coypu_kernel.messages import MessageError
from coypu_kernel.modes import Mode

Positions = Mapping[tuple[str, int, int], tuple[float, float]]
"""The latitude and the longitude of a line's stops, by the line's id, the direction and the stop's index."""

MAX_ROWS: Final = 1_000_000
"""The rows of one table: 5 000 trips of 200 stops."""
ROUTE_TYPES: Final = {Mode.LIGHT_RAIL_TRAM: 0, Mode.HEAVY_RAIL: 2, Mode.ROAD_SERVICE: 3, Mode.TROLLEYBUS: 11}
MODE_OF: Final = {
    0: Mode.LIGHT_RAIL_TRAM,
    1: Mode.HEAVY_RAIL,
    2: Mode.HEAVY_RAIL,
    3: Mode.ROAD_SERVICE,
    5: Mode.LIGHT_RAIL_TRAM,
    11: Mode.TROLLEYBUS,
    12: Mode.HEAVY_RAIL,
}
DAYS: Final = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
WORKDAYS: Final = (1, 1, 1, 1, 1, 0, 0)
SATURDAY: Final = (0, 0, 0, 0, 0, 1, 0)
SUNDAY: Final = (0, 0, 0, 0, 0, 0, 1)
WEEKDAYS: Final[Mapping[str, tuple[int, ...]]] = {
    **dict.fromkeys(("X", "W", "WD", "PD", "P"), WORKDAYS),
    **dict.fromkeys(("6", "SA", "SO", "S"), SATURDAY),
    **dict.fromkeys(("7", "+", "SU", "NE", "N"), SUNDAY),
    **dict.fromkeys(("WE", "SN", "VI"), (0, 0, 0, 0, 0, 1, 1)),
    "D": (1,) * 7,
}
"""The weekdays the usual codes of day types stand for, in English and Czech."""
ZONE: Final = "Europe/Prague"
ADDRESS: Final = "https://example.org"
"""The format asks for an address of the agency; the project knows none."""


# --- writing ------------------------------------------------------------------------------------------------


def _clock(seconds: int) -> str:
    return f"{seconds // 3600:02d}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"


def _table(columns: Sequence[str], rows: Iterable[Sequence[Any]]) -> bytes:
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, lineterminator="\r\n")
    writer.writerow(columns)
    for row in rows:
        writer.writerow(
            [text_guarded_from_formulas(value) if isinstance(value, str) else value for value in row]
        )
    return stream.getvalue().encode("utf-8")


class _Writer:
    def __init__(self, timetable: Timetable, positions: Positions) -> None:
        self.resolved = Resolved(timetable)
        self.timetable = timetable
        self.positions = positions
        self.stop_ids: dict[str, str] = {}
        self.services: dict[tuple[str, ...], str] = {}
        self.places: dict[str, tuple[float, float]] = {}
        for line in timetable.lines:
            for at, direction in enumerate(line.directions):
                for index, stop in enumerate(direction.stops):
                    stop_id = self.stop_ids.setdefault(stop.name, f"s{len(self.stop_ids) + 1}")
                    place = positions.get((line.id, at, index))
                    if place is not None:
                        self.places.setdefault(stop_id, place)
        taken = {day.code for day in timetable.day_types}
        for trip in timetable.trips:
            if trip.day_types not in self.services:
                name = "+".join(trip.day_types)
                while name in self.services.values() or (len(trip.day_types) > 1 and name in taken):
                    name += "+"
                self.services[trip.day_types] = name

    def warnings(self) -> tuple[MessageError, ...]:
        found = []
        missing = len(self.stop_ids) - len(self.places)
        if missing:
            found.append(refusal("gtfs_no_positions", count=missing))
        unknown = [day.code for day in self.timetable.day_types if day.code.upper() not in WEEKDAYS]
        if unknown:
            found.append(refusal("gtfs_calendar", codes=", ".join(unknown)))
        return tuple(found)

    def stops(self) -> Iterator[Sequence[Any]]:
        for name, stop_id in self.stop_ids.items():
            lat, lon = self.places.get(stop_id, (None, None))
            yield (
                stop_id,
                name,
                None if lat is None else f"{lat:.7f}",
                None if lon is None else f"{lon:.7f}",
            )

    def trips(self, duty: Mapping[str, str]) -> Iterator[Sequence[Any]]:
        for trip in self.timetable.trips:
            yield (
                trip.line_id,
                self.services[trip.day_types],
                trip.id,
                self.resolved.direction(trip).name,
                trip.number,
                trip.direction,
                duty.get(trip.id),
                trip.note,
            )

    def stop_times(self) -> Iterator[Sequence[Any]]:
        for trip in self.timetable.trips:
            stops = self.resolved.direction(trip).stops
            start = stops[self.resolved.ends(trip)[0].index].station
            for index, time in enumerate(self.resolved.times(trip)):
                if time is None:
                    continue
                stop = stops[index]
                yield (
                    trip.id,
                    _clock(time.arrival_s),
                    _clock(time.departure_s),
                    self.stop_ids[stop.name],
                    index + 1,
                    int(stop.timing_point),
                    None if start is None or stop.station is None else round(abs(stop.station - start), 3),
                )

    def calendar(self, year: int) -> Iterator[Sequence[Any]]:
        for codes, service in self.services.items():
            days = [0] * 7
            for code in codes:
                known = WEEKDAYS.get(code.upper(), (0,) * 7)
                days = [max(pair) for pair in zip(days, known, strict=True)]
            yield (service, *days, f"{year}0101", f"{year}1231")

    def line_stops(self) -> Iterator[Sequence[Any]]:
        for line in self.timetable.lines:
            for at, direction in enumerate(line.directions):
                for index, stop in enumerate(direction.stops):
                    yield (
                        line.id,
                        at,
                        index + 1,
                        self.stop_ids[stop.name],
                        stop.station,
                        stop.run_s,
                        stop.dwell_s,
                        int(stop.timing_point),
                        direction.name if index == 0 else None,
                    )

    def tables(self, year: int, language: str) -> Iterator[tuple[str, bytes]]:
        table = self.timetable
        duty: dict[str, str] = {}
        for block in table.blocks:
            for trip in block.trips:
                duty.setdefault(trip, block.id)
        yield (
            "agency.txt",
            _table(
                ("agency_id", "agency_name", "agency_url", "agency_timezone"),
                [("1", table.name, ADDRESS, ZONE)],
            ),
        )
        yield (
            "feed_info.txt",
            _table(
                ("feed_publisher_name", "feed_publisher_url", "feed_lang"),
                [(table.name, ADDRESS, language)],
            ),
        )
        yield "stops.txt", _table(("stop_id", "stop_name", "stop_lat", "stop_lon"), self.stops())
        yield (
            "routes.txt",
            _table(
                ("route_id", "agency_id", "route_short_name", "route_long_name", "route_type", "route_color"),
                (
                    (
                        line.id,
                        "1",
                        line.number,
                        line.name,
                        ROUTE_TYPES[Mode(line.mode)],
                        line.colour[1:].upper(),
                    )
                    for line in table.lines
                ),
            ),
        )
        yield (
            "trips.txt",
            _table(
                (
                    "route_id",
                    "service_id",
                    "trip_id",
                    "trip_headsign",
                    "trip_short_name",
                    "direction_id",
                    "block_id",
                    "coypu_note",
                ),
                self.trips(duty),
            ),
        )
        yield (
            "stop_times.txt",
            _table(
                (
                    "trip_id",
                    "arrival_time",
                    "departure_time",
                    "stop_id",
                    "stop_sequence",
                    "timepoint",
                    "shape_dist_traveled",
                ),
                self.stop_times(),
            ),
        )
        yield (
            "calendar.txt",
            _table(("service_id", *DAYS, "start_date", "end_date"), self.calendar(year)),
        )
        yield (
            "coypu_day_types.txt",
            _table(("code", "name"), ((day.code, day.name) for day in table.day_types)),
        )
        yield (
            "coypu_services.txt",
            _table(
                ("service_id", "code"),
                ((service, code) for codes, service in self.services.items() for code in codes),
            ),
        )
        yield "coypu_line_stops.txt", _table(LINE_STOPS, self.line_stops())
        yield (
            "coypu_blocks.txt",
            _table(
                ("block_id", "number", "name", "code", "pull_out", "pull_in", "note"),
                (
                    (
                        block.id,
                        block.number,
                        block.name,
                        block.day_type,
                        None if block.pull_out_s is None else _clock(block.pull_out_s),
                        None if block.pull_in_s is None else _clock(block.pull_in_s),
                        block.note,
                    )
                    for block in table.blocks
                ),
            ),
        )
        yield (
            "coypu_block_trips.txt",
            _table(
                ("block_id", "trip_id"),
                ((block.id, trip) for block in table.blocks for trip in block.trips),
            ),
        )


LINE_STOPS: Final = (
    "route_id",
    "direction_id",
    "stop_sequence",
    "stop_id",
    "station",
    "run_s",
    "dwell_s",
    "timepoint",
    "direction_name",
)


def gtfs_bytes(
    timetable: Timetable,
    positions: Positions,
    *,
    year: int,
    language: str,
    checkpoint: Callable[[], None] = lambda: None,
) -> tuple[bytes, tuple[MessageError, ...]]:
    """The feed, the same bytes for equal input, and what needs a look before it is given to anyone. Its
    calendar covers the year `year`."""
    writer = _Writer(timetable, positions)
    buffer = io.BytesIO()
    with ZipFile(buffer, "w", ZIP_DEFLATED) as archive:
        for name, data in writer.tables(year, language):
            checkpoint()
            info = ZipInfo(name, date_time=ZIP_DATE)
            info.compress_type = ZIP_DEFLATED
            info.create_system = 0
            archive.writestr(info, data)
    return buffer.getvalue(), writer.warnings()


# --- reading ------------------------------------------------------------------------------------------------

NEEDED: Final = {
    "stops.txt": ("stop_id",),
    "routes.txt": ("route_id",),
    "trips.txt": ("route_id", "service_id", "trip_id"),
    "stop_times.txt": ("trip_id", "stop_id", "stop_sequence"),
}
KNOWN: Final = frozenset(
    {
        *NEEDED,
        "agency.txt",
        "feed_info.txt",
        "coypu_day_types.txt",
        "coypu_services.txt",
        "coypu_line_stops.txt",
        "coypu_blocks.txt",
        "coypu_block_trips.txt",
    }
)
_TIME = re.compile(r"(\d{1,2}):(\d{2}):(\d{2})")
Record = dict[str, str]


def _unguarded(text: str) -> str:
    return text[1:] if text[:1] == TEXT_MARK and text[1:2] in FORMULA_STARTS else text


def _records(archive: ZipFile, info: ZipInfo, name: str) -> Iterator[tuple[int, Record]]:
    """The rows of a table with their line, read as a stream."""
    with archive.open(info) as raw:
        reader = csv.reader(io.TextIOWrapper(raw, encoding="utf-8-sig", errors="replace", newline=""))
        head = [column.strip() for column in next(reader, [])]
        missing = next((column for column in NEEDED.get(name, ()) if column not in head), None)
        if missing is not None:
            raise refusal("gtfs_column", name=name, column=missing)
        for count, cells in enumerate(reader, start=1):
            if count > MAX_ROWS:
                raise refusal("too_many_rows", limit=MAX_ROWS)
            if cells:
                yield (
                    reader.line_num,
                    dict(zip(head, (_unguarded(cell.strip()) for cell in cells), strict=False)),
                )


def _seconds(text: str) -> int | None:
    if not text:
        return None
    matched = _TIME.fullmatch(text)
    if matched is None or int(matched[2]) > 59 or int(matched[3]) > 59:
        raise refusal("bad_time", text=text[:40])
    total = int(matched[1]) * 3600 + int(matched[2]) * 60 + int(matched[3])
    if total > model.MAX_TIME_S:
        raise refusal("bad_time", text=text[:40])
    return total


def _number(text: str, default: int = 0) -> int:
    if not text:
        return default
    if not (text.isascii() and text.isdigit()) or len(text) > 9:
        raise refusal("bad_number", text=text[:40])
    return int(text)


def pattern_of(patterns: Iterable[Sequence[str]]) -> list[str]:
    """One order of stops that holds every pattern, the longest first and each other one worked into it. A
    stop a pattern calls at twice is in it twice."""
    merged: list[str] = []
    for pattern in sorted(patterns, key=len, reverse=True):
        at = 0
        for stop in pattern:
            try:
                at = merged.index(stop, at) + 1
            except ValueError:
                merged.insert(at, stop)
                at += 1
    return merged


class _Feed:
    def __init__(self, archive: ZipFile) -> None:
        self.archive = archive
        self.found = ReadTimetable()
        self.parts: dict[str, ZipInfo] = {}
        for info in archive.infolist():
            name = info.filename.replace("\\", "/").rsplit("/", 1)[-1].lower()
            if name in KNOWN:
                self.parts.setdefault(name, info)
        for name in NEEDED:
            if name not in self.parts:
                raise refusal("gtfs_missing", name=name)

    def rows(self, name: str) -> Iterator[tuple[int, Record]]:
        info = self.parts.get(name)
        return iter(()) if info is None else _records(self.archive, info, name)

    def skip(self, name: str, line: int, reason: MessageError) -> None:
        self.found.skipped.append(Skipped(name, line, reason, hides=ANYTHING))

    def read(self) -> ReadTimetable:
        found = self.found
        for _line, row in self.rows("agency.txt"):
            found.name = found.name or row.get("agency_name", "")[: model.MAX_NAME_CHARS]
        found.exported = "coypu_day_types.txt" in self.parts
        names = {row["stop_id"]: row.get("stop_name", "") for _line, row in self.rows("stops.txt")}
        lines = self._routes()
        services = self._services()
        trips = self._trips(lines, services)
        calls = self._calls(trips, names)
        self._directions(lines, trips, calls, names)
        self._blocks(trips)
        found.lines = [line for line in lines.values() if line.directions]
        found.days = frozenset(day.code for day in found.day_types)
        return found

    def _routes(self) -> dict[str, Line]:
        lines: dict[str, Line] = {}
        numbers: set[str] = set()
        for at, row in self.rows("routes.txt"):
            route = row["route_id"]
            number = (row.get("route_short_name") or route)[: model.MAX_NUMBER_CHARS]
            colour = row.get("route_color", "")
            raw = {
                "id": route or "-",
                "number": number,
                "name": row.get("route_long_name", "")[: model.MAX_NAME_CHARS],
                "directions": [{"stops": [{"name": "-"}, {"name": "-"}]}],
                "colour": f"#{colour.lower()}" if re.fullmatch(r"[0-9a-fA-F]{6}", colour) else None,
            }
            try:
                kind = _number(row.get("route_type", ""), 3)
                raw["mode"] = MODE_OF.get(kind if kind < 100 else _extended(kind), Mode.ROAD_SERVICE).value
                if number in numbers or route in lines:
                    raise model.refuse("timetable.twice", name="line number", value=number)
                if len(lines) >= model.MAX_LINES:
                    raise model.refuse(
                        "timetable.bad_count", name="lines", count=len(lines) + 1, low=0, high=model.MAX_LINES
                    )
                lines[route] = replace(model.line_of(raw, len(lines)), directions=())
                numbers.add(number)
            except MessageError as reason:
                self.skip("routes.txt", at, reason)
        return lines

    def _services(self) -> dict[str, tuple[str, ...]]:
        """The day types of each service: ours when the feed holds them, else a day type for each service."""
        for _line, row in self.rows("coypu_day_types.txt"):
            self.found.day_types.append(model.day_type_of(row))
        known = {day.code for day in self.found.day_types}
        held: dict[str, list[str]] = defaultdict(list)
        for _line, row in self.rows("coypu_services.txt"):
            if row.get("code") in known:
                held[row.get("service_id", "")].append(row["code"])
        return {service: tuple(codes) for service, codes in held.items()}

    def _day_types(self, service: str, services: dict[str, tuple[str, ...]]) -> tuple[str, ...]:
        if service not in services:
            taken = {day.code for day in self.found.day_types}
            code = service if model._CODE.fullmatch(service) and service not in taken else ""
            number = 1
            while not code or code in taken:
                code, number = f"D{number}", number + 1
            name = service[: model.MAX_NAME_CHARS] if code != service else ""
            self.found.day_types.append(model.day_type_of({"code": code, "name": name}))
            services[service] = (code,)
        return services[service]

    def _trips(self, lines: dict[str, Line], services: dict[str, tuple[str, ...]]) -> dict[str, Trip]:
        trips: dict[str, Trip] = {}
        self.duty_of: dict[str, str] = {}
        self.heads: dict[tuple[str, int], str] = {}
        for at, row in self.rows("trips.txt"):
            route, name = row["route_id"], row["trip_id"]
            try:
                if route not in lines:
                    raise refusal("gtfs_unknown", name="trips.txt", id=route[:40])
                if name in trips:
                    raise model.refuse("timetable.twice", name="trip id", value=name[:40])
                if len(trips) >= model.MAX_TRIPS:
                    raise model.refuse(
                        "timetable.bad_count", name="trips", count=len(trips) + 1, low=0, high=model.MAX_TRIPS
                    )
                short = row.get("trip_short_name", "")
                direction = _number(row.get("direction_id", ""))
                raw = {
                    "id": name if len(name) <= model.MAX_ID_CHARS else f"trip-{len(trips)}",
                    "line_id": lines[route].id,
                    "direction": direction,
                    "number": int(short) if short.isascii() and short.isdigit() else len(trips) + 1,
                    "day_types": self._day_types(row["service_id"], services),
                    "departure_s": 0,
                    "note": row.get("coypu_note", ""),
                }
                trips[name] = model.trip_of(raw)
            except MessageError as reason:
                self.skip("trips.txt", at, reason)
                continue
            self.heads.setdefault((route, direction), row.get("trip_headsign", "")[: model.MAX_NAME_CHARS])
            if row.get("block_id"):
                self.duty_of[name] = row["block_id"]
        return trips

    def _calls(
        self, trips: dict[str, Trip], names: Mapping[str, str]
    ) -> dict[str, list[tuple[int, str, TripTime | None]]]:
        """Each trip's calls in order: the sequence, the stop, and its times, None for a stop without any."""
        calls: dict[str, list[tuple[int, str, TripTime | None]]] = defaultdict(list)
        for at, row in self.rows("stop_times.txt"):
            trip = row.get("trip_id", "")
            if trip not in trips:
                continue
            try:
                if row.get("stop_id", "") not in names:
                    raise refusal("gtfs_unknown", name="stop_times.txt", id=row.get("stop_id", "")[:40])
                arrival, departure = (
                    _seconds(row.get(f"{name}_time", "")) for name in ("arrival", "departure")
                )
                arrival = departure if arrival is None else arrival
                departure = arrival if departure is None else departure
                time = None if arrival is None or departure is None else TripTime(arrival, departure)
                calls[trip].append((_number(row.get("stop_sequence", "")), row["stop_id"], time))
            except MessageError as reason:
                self.skip("stop_times.txt", at, reason)
        for held in calls.values():
            held.sort(key=lambda call: call[0])
        return calls

    def _own_stops(self, names: Mapping[str, str]) -> dict[tuple[str, int], tuple[list[str], LineDirection]]:
        """The directions as this program wrote them: the stops' ids, and the stops with their plan."""
        held: dict[tuple[str, int], list[tuple[str, dict[str, Any], str]]] = defaultdict(list)
        for at, row in self.rows("coypu_line_stops.txt"):
            try:
                stop = row.get("stop_id", "")
                raw = {
                    "name": names.get(stop, ""),
                    "station": float(row["station"]) if row.get("station") else None,
                    "run_s": _number(row.get("run_s", "")),
                    "dwell_s": _number(row.get("dwell_s", "")),
                    "timing_point": row.get("timepoint") == "1",
                }
                key = (row.get("route_id", ""), _number(row.get("direction_id", "")))
                held[key].append((stop, raw, row.get("direction_name", "")))
            except (MessageError, ValueError) as wrong:
                reason = wrong if isinstance(wrong, MessageError) else refusal("bad_number", text="station")
                self.skip("coypu_line_stops.txt", at, reason)
        found = {}
        for key, rows in held.items():
            raw_direction = {"name": rows[0][2], "stops": [raw for _stop, raw, _name in rows]}
            try:
                line = model.line_of({"id": "1", "number": "1", "directions": [raw_direction]}, 0)
            except MessageError as reason:
                self.skip("coypu_line_stops.txt", 0, reason)
                continue
            found[key] = ([stop for stop, _raw, _name in rows], line.directions[0])
        return found

    def _directions(
        self,
        lines: dict[str, Line],
        trips: Mapping[str, Trip],
        calls: Mapping[str, list[tuple[int, str, TripTime | None]]],
        names: Mapping[str, str],
    ) -> None:
        of_route: dict[tuple[str, int], list[str]] = defaultdict(list)
        route_of = {line.id: route for route, line in lines.items()}
        for name, trip in trips.items():
            of_route[(route_of[trip.line_id], trip.direction)].append(name)
        own = self._own_stops(names)
        for route, line in list(lines.items()):
            directions: list[LineDirection] = []
            for at in (0, 1):
                key = (route, at)
                held = [name for name in of_route.get(key, ()) if calls.get(name)]
                if not held and key not in own:
                    continue
                stops = own[key][0] if key in own else []
                patterns = {tuple(stop for _at, stop, _time in calls[name]) for name in held}
                if any(_places(pattern, stops) is None for pattern in patterns):
                    stops = pattern_of([stops, *sorted(patterns)])
                if not model.MIN_STOPS <= len(stops) <= model.MAX_STOPS:
                    reason = refusal("bad_stops", count=len(stops), low=model.MIN_STOPS, high=model.MAX_STOPS)
                    self.skip("stop_times.txt", 0, reason)
                    continue
                number = len(directions)
                times = {name: _times(calls[name], stops) for name in held}
                for name in held:
                    if sum(time is not None for time in times[name]) < 2:
                        short = model.refuse("timetable.trip_too_short", number=trips[name].number)
                        self.skip("stop_times.txt", 0, short)
                        continue
                    self.found.trips.append(replace(trips[name], direction=number, times=times[name]))
                if key in own and stops == own[key][0]:
                    directions.append(own[key][1])
                    continue
                plan = [LineStop(name=(names[stop] or stop)[: model.MAX_NAME_CHARS] or "-") for stop in stops]
                directions.append(LineDirection(median_plan(plan, times.values()), self.heads.get(key, "")))
            lines[route] = replace(line, directions=tuple(directions))

    def _blocks(self, trips: Mapping[str, Trip]) -> None:
        held = {trip.id for trip in self.found.trips}
        if "coypu_blocks.txt" in self.parts:
            members: dict[str, list[str]] = defaultdict(list)
            for at, row in self.rows("coypu_block_trips.txt"):
                trip = trips.get(row.get("trip_id", ""))
                if trip is None or trip.id not in held:
                    unknown = row.get("trip_id", "")[:40]
                    self.skip(
                        "coypu_block_trips.txt",
                        at,
                        refusal("gtfs_unknown", name="coypu_block_trips.txt", id=unknown),
                    )
                    continue
                members[row.get("block_id", "")].append(trip.id)
            for at, row in self.rows("coypu_blocks.txt"):
                raw: dict[str, Any] = {
                    "id": row.get("block_id"),
                    "number": row.get("number"),
                    "name": row.get("name", ""),
                    "day_type": row.get("code"),
                    "note": row.get("note", ""),
                    "trips": members.get(row.get("block_id", ""), []),
                }
                try:
                    raw["pull_out_s"] = _seconds(row.get("pull_out", ""))
                    raw["pull_in_s"] = _seconds(row.get("pull_in", ""))
                    self.found.blocks.append(model.block_of(raw))
                except MessageError as reason:
                    self.skip("coypu_blocks.txt", at, reason)
            return
        duties: dict[tuple[str, str], list[str]] = defaultdict(list)
        for name, block in self.duty_of.items():
            trip = trips[name]
            if trip.id in held:
                for code in trip.day_types:
                    duties[(block, code)].append(trip.id)
        for at, ((block, code), members_of) in enumerate(sorted(duties.items())):
            number = block if len(block) <= model.MAX_NUMBER_CHARS else str(at + 1)
            raw = {"id": f"duty-{at}", "number": number, "day_type": code, "trips": members_of}
            try:
                self.found.blocks.append(model.block_of(raw))
            except MessageError as reason:
                self.skip("trips.txt", 0, reason)


def _extended(kind: int) -> int:
    """A route type of the extended list as one of the basic list."""
    return {1: 2, 2: 3, 4: 1, 7: 3, 8: 11, 9: 0}.get(kind // 100, 3)


def _places(pattern: Sequence[str], stops: Sequence[str]) -> list[int] | None:
    """Where each stop of a trip lies among the direction's stops; None when they are not in that order."""
    found, at = [], 0
    for stop in pattern:
        while at < len(stops) and stops[at] != stop:
            at += 1
        if at == len(stops):
            return None
        found.append(at)
        at += 1
    return found


def _times(calls: Sequence[tuple[int, str, TripTime | None]], stops: Sequence[str]) -> tuple[Any, ...]:
    """The trip's times at the direction's stops. Where a stop is there twice, the sequence number says which
    one is meant when it does, else the first one that fits."""
    found: list[TripTime | None] = [None] * len(stops)
    by_sequence = all(0 < at <= len(stops) and stops[at - 1] == stop for at, stop, _time in calls)
    places = (
        [at - 1 for at, _stop, _time in calls]
        if by_sequence
        else _places([stop for _at, stop, _time in calls], stops) or []
    )
    for place, (_at, _stop, time) in zip(places, calls, strict=False):
        found[place] = time
    return tuple(found)


def read_gtfs(data: bytes) -> ReadTimetable:
    """The timetable of a feed; refused with a key when it is none, or too large to read."""
    archive = checked_archive(data)
    with archive:
        try:
            return _Feed(archive).read()
        except (BadZipFile, csv.Error, KeyError, EOFError, OSError) as wrong:
            raise refusal("not_readable", reason=type(wrong).__name__) from None
