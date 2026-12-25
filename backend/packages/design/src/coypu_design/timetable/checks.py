"""What a timetable planner has to correct (T-311), and a day type's summary.

**Errors**: a trip that arrives after it departs, or whose times go back; a number two trips of a line have on
one day; a trip in two duties, or in a duty of a day it does not run on; a duty whose trips overlap, that
starts a trip where the last one did not end, or whose depot times cut into a trip. **Warnings**: a trip
faster than its run was computed; a layover below the least; a trip in no duty. **Notes**: two vehicles closer
together at an end stop than the gap; a day type without duties.

**Faster than its run.** Each part of a trip between two stops it serves is compared with the computed time
between them, less the run's dwell at the stops the trip passes. The worst part is reported once for a trip.

**The summary.** A trip's length is the run's between its first and its last stop when the direction has one
now, else the difference of the stops' stations. The vehicle hours are the timetable's own: a duty from depot
to depot, or from its first departure to its last arrival, and a trip in no duty from end to end.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Final

from coypu_design.message_keys import MESSAGES
from coypu_design.timetable.duties import MAX_LAYOVER_S, chains
from coypu_design.timetable.model import Block, LineDirection, Trip, refuse
from coypu_design.timetable.resolved import Resolved, same_stop
from coypu_kernel.messages import keyed

ERROR: Final = "error"
WARNING: Final = "warning"
NOTE: Final = "note"
SEVERITIES: Final = (ERROR, WARNING, NOTE)
TOLERANCE_S: Final = 1.0
"""A trip this much faster than its run is not reported: a timetable holds whole seconds."""
STATION_TOLERANCE_M: Final = 5.0
MAX_GAP_S: Final = 3_600


@dataclass(frozen=True, slots=True)
class RunStop:
    """A call of a run: where, and when on the run's own clock."""

    station: float
    arrival_s: float
    departure_s: float
    name: str = ""
    stop_id: str = ""


RunCalls = Mapping[tuple[str, int], Sequence[RunStop]]
"""The calls of the run each line's direction has now, by the line's id and the direction."""


@dataclass(frozen=True, slots=True)
class Issue:
    key: str
    severity: str
    args: dict[str, Any] = field(default_factory=dict)
    message: str = ""
    trip_id: str | None = None
    block_id: str | None = None
    stop_index: int | None = None
    day_type: str | None = None


@dataclass(frozen=True, slots=True)
class DaySummary:
    day_type: str
    trips: int
    vehicles: int
    blocks: int
    vehicle_hours: float
    kilometres: float
    trips_without_length: int


def _issue(severity: str, name: str, *, args: dict[str, Any], **places: Any) -> Issue:
    error = keyed(MESSAGES, f"timetable.{name}", **args)
    return Issue(error.key, severity, dict(error.message_args), error.message, **places)


def match_calls(direction: LineDirection, calls: Sequence[RunStop]) -> tuple[RunStop | None, ...]:
    """The run's call at each stop of the direction, in order: by the stop's id, else its name, else a station
    within `STATION_TOLERANCE_M`. None where the run has none."""

    def fits(stop: Any, call: RunStop) -> bool:
        if stop.stop_id and call.stop_id == stop.stop_id:
            return True
        if call.name and same_stop(stop.name, call.name):
            return True
        return stop.station is not None and abs(stop.station - call.station) <= STATION_TOLERANCE_M

    found: list[RunStop | None] = []
    start = 0
    for stop in direction.stops:
        index = next((at for at in range(start, len(calls)) if fits(stop, calls[at])), None)
        found.append(None if index is None else calls[index])
        start = start if index is None else index + 1
    return tuple(found)


Matches = dict[tuple[str, int], tuple[RunStop | None, ...]]


def _matches(resolved: Resolved, runs: RunCalls) -> Matches:
    return {
        key: match_calls(resolved.lines[key[0]].directions[key[1]], calls)
        for key, calls in runs.items()
        if key[0] in resolved.lines and key[1] < len(resolved.lines[key[0]].directions)
    }


# --- the trips ----------------------------------------------------------------------------------------------


def _times_issue(resolved: Resolved, trip: Trip) -> Issue | None:
    if trip.times is None:
        return None
    stops, before = resolved.direction(trip).stops, None
    for index, time in enumerate(trip.times):
        if time is None:
            continue
        args = {"number": trip.number, "stop": stops[index].name}
        if time.arrival_s > time.departure_s:
            return _issue(ERROR, "arrival_after_departure", args=args, trip_id=trip.id, stop_index=index)
        if before is not None and time.arrival_s < before:
            return _issue(ERROR, "time_goes_back", args=args, trip_id=trip.id, stop_index=index)
        before = time.departure_s
    return None


def _speed_issue(resolved: Resolved, trip: Trip, calls: Sequence[RunStop | None]) -> Issue | None:
    worst, place = TOLERANCE_S, None
    before: tuple[int, RunStop] | None = None
    passed = 0.0
    for index, (time, call) in enumerate(zip(resolved.times(trip), calls, strict=True)):
        if call is None:
            continue
        if time is None:
            passed += call.departure_s - call.arrival_s
            continue
        if before is not None:
            least = call.arrival_s - before[1].departure_s - passed
            short = least - (time.arrival_s - before[0])
            if short > worst:
                worst, place = short, index
        before, passed = (time.departure_s, call), 0.0
    if place is None:
        return None
    args = {
        "number": trip.number,
        "stop": resolved.direction(trip).stops[place].name,
        "seconds": round(worst, 1),
    }
    return _issue(WARNING, "faster_than_run", args=args, trip_id=trip.id, stop_index=place)


def _number_issues(resolved: Resolved) -> Iterator[Issue]:
    held: dict[tuple[str, int, str], str] = {}
    for trip in resolved.timetable.trips:
        taken = [code for code in trip.day_types if (trip.line_id, trip.number, code) in held]
        for code in trip.day_types:
            held.setdefault((trip.line_id, trip.number, code), trip.id)
        if taken:
            args = {
                "number": trip.number,
                "line": resolved.lines[trip.line_id].number,
                "day_type": taken[0],
            }
            yield _issue(ERROR, "number_twice", args=args, trip_id=trip.id, day_type=taken[0])


# --- the duties ---------------------------------------------------------------------------------------------


def _duty_issues(resolved: Resolved, block: Block, min_layover_s: float) -> Iterator[Issue]:
    place = {"block_id": block.id, "day_type": block.day_type}
    trips = [resolved.trips[trip] for trip in block.trips]
    for trip in trips:
        if block.day_type not in trip.day_types:
            args = {"duty": block.number, "number": trip.number, "day_type": block.day_type}
            yield _issue(ERROR, "trip_other_day", args=args, trip_id=trip.id, **place)
    for before, after in zip(trips, trips[1:], strict=False):
        end, start = resolved.ends(before)[1], resolved.ends(after)[0]
        args = {"duty": block.number, "before": before.number, "after": after.number}
        at = {"trip_id": after.id, "stop_index": start.index, **place}
        layover = start.time_s - end.time_s
        if layover < 0:
            yield _issue(ERROR, "duty_overlap", args=args | {"seconds": -layover}, **at)
        elif not same_stop(end.stop, start.stop):
            yield _issue(
                ERROR, "duty_does_not_join", args=args | {"end": end.stop, "start": start.stop}, **at
            )
        elif layover < min_layover_s:
            least = {"seconds": layover, "least": float(min_layover_s), "stop": start.stop}
            yield _issue(WARNING, "layover_short", args=args | least, **at)
    if trips:
        first = resolved.ends(trips[0])[0].time_s
        last = max(resolved.ends(trip)[1].time_s for trip in trips)
        if block.pull_out_s is not None and block.pull_out_s > first:
            yield _issue(ERROR, "depot_out_late", args={"duty": block.number}, trip_id=trips[0].id, **place)
        if block.pull_in_s is not None and block.pull_in_s < last:
            yield _issue(ERROR, "depot_in_early", args={"duty": block.number}, trip_id=trips[-1].id, **place)


def _covering_issues(resolved: Resolved, day_type: str) -> Iterator[Issue]:
    duties = [block for block in resolved.timetable.blocks if block.day_type == day_type]
    trips = resolved.on_day(day_type)
    if not duties:
        if trips:
            args = {"day_type": day_type, "count": len(trips)}
            yield _issue(NOTE, "no_duties", args=args, day_type=day_type)
        return
    holder: dict[str, str] = {}
    for block in duties:
        for trip in block.trips:
            if trip in holder:
                args = {
                    "number": resolved.trips[trip].number,
                    "first": holder[trip],
                    "second": block.number,
                }
                yield _issue(
                    ERROR, "trip_in_two_duties", args=args, trip_id=trip, block_id=block.id, day_type=day_type
                )
            holder.setdefault(trip, block.number)
    for trip in trips:
        if trip.id not in holder:
            args = {"number": trip.number, "day_type": day_type}
            yield _issue(WARNING, "trip_without_duty", args=args, trip_id=trip.id, day_type=day_type)


def _stays(resolved: Resolved, day_type: str) -> Iterator[tuple[str, int, int, str, Trip]]:
    """How long each vehicle stands at an end stop: the stop, from, to, the vehicle, and the trip it came
    with or leaves with. A trip in no duty is a vehicle of its own."""
    covered: set[str] = set()
    for block in resolved.timetable.blocks:
        if block.day_type != day_type or not block.trips:
            continue
        trips = [resolved.trips[trip] for trip in block.trips]
        covered.update(block.trips)
        start = resolved.ends(trips[0])[0]
        yield start.stop, start.time_s, start.time_s, block.id, trips[0]
        for before, after in zip(trips, trips[1:], strict=False):
            end, start = resolved.ends(before)[1], resolved.ends(after)[0]
            if same_stop(end.stop, start.stop):
                yield end.stop, end.time_s, start.time_s, block.id, before
            else:
                yield end.stop, end.time_s, end.time_s, block.id, before
                yield start.stop, start.time_s, start.time_s, block.id, after
        end = resolved.ends(trips[-1])[1]
        yield end.stop, end.time_s, end.time_s, block.id, trips[-1]
    for trip in resolved.on_day(day_type):
        if trip.id not in covered:
            for end in resolved.ends(trip):
                yield end.stop, end.time_s, end.time_s, trip.id, trip


def _gap_issues(resolved: Resolved, day_type: str, min_gap_s: float) -> Iterator[Issue]:
    if min_gap_s <= 0:
        return
    at_stop: dict[str, list[tuple[int, int, str, Trip, str]]] = defaultdict(list)
    for stop, start, end, vehicle, trip in _stays(resolved, day_type):
        at_stop[stop.casefold()].append((start, end, vehicle, trip, stop))
    for stays in at_stop.values():
        stays.sort(key=lambda stay: (stay[0], stay[1], stay[2]))
        before = stays[0]
        for stay in stays[1:]:
            gap = stay[0] - before[1]
            if stay[2] != before[2] and gap < min_gap_s:
                args = {
                    "stop": stay[4],
                    "before": before[3].number,
                    "after": stay[3].number,
                    "seconds": max(gap, 0),
                    "least": float(min_gap_s),
                }
                yield _issue(NOTE, "vehicles_close", args=args, trip_id=stay[3].id, day_type=day_type)
            if stay[1] >= before[1]:
                before = stay


# --- the timetable ------------------------------------------------------------------------------------------


def _least(value: float, name: str, high: float) -> float:
    if not 0 <= value <= high:
        raise refuse("timetable.out_of_range", name=name, value=float(value), low=0, high=high)
    return value


def issues_of(resolved: Resolved, runs: RunCalls, min_layover_s: float, min_gap_s: float) -> list[Issue]:
    """Every issue, the errors first and each kind in the timetable's order."""
    _least(min_layover_s, "min_layover_s", MAX_LAYOVER_S)
    _least(min_gap_s, "min_gap_s", MAX_GAP_S)
    matches = _matches(resolved, runs)
    found: list[Issue] = []
    for trip in resolved.timetable.trips:
        wrong = _times_issue(resolved, trip)
        calls = matches.get((trip.line_id, trip.direction))
        if wrong is None and calls is not None:
            wrong = _speed_issue(resolved, trip, calls)
        if wrong is not None:
            found.append(wrong)
    found.extend(_number_issues(resolved))
    for block in resolved.timetable.blocks:
        found.extend(_duty_issues(resolved, block, min_layover_s))
    for day in resolved.timetable.day_types:
        found.extend(_covering_issues(resolved, day.code))
        found.extend(_gap_issues(resolved, day.code, min_gap_s))
    return sorted(found, key=lambda issue: SEVERITIES.index(issue.severity))


def _length_m(resolved: Resolved, trip: Trip, calls: Sequence[RunStop | None] | None) -> float | None:
    first, last = (end.index for end in resolved.ends(trip))
    if calls is not None and (start := calls[first]) is not None and (end := calls[last]) is not None:
        return abs(end.station - start.station)
    stops = resolved.direction(trip).stops
    a, b = stops[first].station, stops[last].station
    return None if a is None or b is None else abs(b - a)


def summary_of(resolved: Resolved, runs: RunCalls, min_layover_s: float) -> list[DaySummary]:
    matches = _matches(resolved, runs)
    found = []
    for day in resolved.timetable.day_types:
        trips = resolved.on_day(day.code)
        blocks = [block for block in resolved.timetable.blocks if block.day_type == day.code]
        covered: set[str] = set()
        spent = 0
        for block in blocks:
            covered.update(block.trips)
            ends = [resolved.ends(resolved.trips[trip]) for trip in block.trips]
            starts = [start.time_s for start, _end in ends]
            stops = [end.time_s for _start, end in ends]
            out = block.pull_out_s if block.pull_out_s is not None else min(starts, default=None)
            back = block.pull_in_s if block.pull_in_s is not None else max(stops, default=None)
            spent += max(back - out, 0) if out is not None and back is not None else 0
        for trip in trips:
            if trip.id not in covered:
                start, end = resolved.ends(trip)
                spent += max(end.time_s - start.time_s, 0)
        lengths = [_length_m(resolved, trip, matches.get((trip.line_id, trip.direction))) for trip in trips]
        found.append(
            DaySummary(
                day_type=day.code,
                trips=len(trips),
                vehicles=len(chains(resolved, trips, min_layover_s)),
                blocks=len(blocks),
                vehicle_hours=spent / 3600,
                kilometres=sum(length for length in lengths if length is not None) / 1000,
                trips_without_length=sum(length is None for length in lengths),
            )
        )
    return found
