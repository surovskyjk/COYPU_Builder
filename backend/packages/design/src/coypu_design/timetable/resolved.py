"""A timetable with every trip's times worked out: for the checks, the duties, the plans and the files."""

from __future__ import annotations

from dataclasses import dataclass

from coypu_design.timetable.model import (
    Line,
    LineDirection,
    Offsets,
    Timetable,
    Trip,
    TripTime,
    planned_offsets,
    planned_times,
)


@dataclass(frozen=True, slots=True)
class End:
    """Where and when a trip starts or ends: the index of the stop, its name and the time."""

    index: int
    stop: str
    time_s: int


def same_stop(a: str, b: str) -> bool:
    """Stops are the same place when their names are, whatever the case."""
    return a.casefold() == b.casefold()


class Resolved:
    def __init__(self, timetable: Timetable) -> None:
        self.timetable = timetable
        self.lines: dict[str, Line] = {line.id: line for line in timetable.lines}
        self.trips: dict[str, Trip] = {trip.id: trip for trip in timetable.trips}
        self._offsets: dict[str, tuple[Offsets, ...]] = {
            line.id: tuple(planned_offsets(direction) for direction in line.directions)
            for line in timetable.lines
        }
        self._ends: dict[str, tuple[End, End]] = {}

    def direction(self, trip: Trip) -> LineDirection:
        return self.lines[trip.line_id].directions[trip.direction]

    def offsets(self, trip: Trip) -> Offsets:
        return self._offsets[trip.line_id][trip.direction]

    def times(self, trip: Trip) -> tuple[TripTime | None, ...]:
        """One entry for each stop of the trip's direction, None where the trip does not stop."""
        return planned_times(self.offsets(trip), trip.departure_s) if trip.times is None else trip.times

    def ends(self, trip: Trip) -> tuple[End, End]:
        """The departure from the first stop served, and the arrival at the last one."""
        found = self._ends.get(trip.id)
        if found is None:
            stops = self.direction(trip).stops
            if trip.times is None:
                first, last = 0, len(stops) - 1
                arrival = trip.departure_s + self.offsets(trip)[-1].arrival_s
            else:
                served = [index for index, time in enumerate(trip.times) if time is not None]
                first, last = served[0], served[-1]
                arrival = trip.times[last].arrival_s  # type: ignore[union-attr]
            found = (
                End(first, stops[first].name, trip.departure_s),
                End(last, stops[last].name, arrival),
            )
            self._ends[trip.id] = found
        return found

    def on_day(self, day_type: str, line_ids: frozenset[str] | None = None) -> list[Trip]:
        """The trips of a day type, of the lines `line_ids` or of every line, by departure."""
        found = [
            trip
            for trip in self.timetable.trips
            if day_type in trip.day_types and (line_ids is None or trip.line_id in line_ids)
        ]
        return sorted(found, key=lambda trip: (trip.departure_s, self.ends(trip)[1].time_s, trip.id))
