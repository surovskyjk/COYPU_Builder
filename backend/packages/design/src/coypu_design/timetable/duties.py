"""Trips at an even headway, and the fewest vehicles that run a day's trips (T-311).

A vehicle takes its next trip at the stop where its last one ended, after the least layover; it makes no run
without passengers between two stops. Under that rule the end stops do not share vehicles, so the fewest
vehicles come from serving each departure, in time order, with a vehicle that stands at its stop. Which of
them leaves does not change the count: the one that came first does. Trips that name different trainsets, and
lines of different modes, never share a vehicle; trips that name no trainset share one among themselves.
"""

from __future__ import annotations

import heapq
from collections import deque
from collections.abc import Callable, Sequence
from typing import Final

from coypu_design.timetable.model import (
    MAX_BLOCKS,
    MAX_TRIP_NUMBER,
    MAX_TRIPS,
    Block,
    Trip,
    refuse,
    seconds,
)
from coypu_design.timetable.resolved import Resolved

MIN_HEADWAY_S: Final = 10
MAX_LAYOVER_S: Final = 7_200


def generate(
    *,
    line_id: str,
    index: int,
    day_types: tuple[str, ...],
    first_s: float,
    last_s: float,
    headway_s: float,
    number_from: int,
    number_step: int,
    trainset_id: str | None,
    new_id: Callable[[], str],
) -> tuple[Trip, ...]:
    """The trips that depart from `first_s` to `last_s`, on the line's planned times."""
    first, last = seconds(first_s, "first_s"), seconds(last_s, "last_s")
    headway = seconds(headway_s, "headway_s")
    if headway < MIN_HEADWAY_S:
        raise refuse("timetable.bad_headway", low=MIN_HEADWAY_S)
    if last < first:
        raise refuse("timetable.last_before_first")
    count = (last - first) // headway + 1
    if count > MAX_TRIPS:
        raise refuse("timetable.bad_count", name="trips", count=count, low=1, high=MAX_TRIPS)
    ends = (number_from, number_from + number_step * (count - 1))
    if number_step == 0 or not all(0 <= number <= MAX_TRIP_NUMBER for number in ends):
        raise refuse("timetable.bad_numbers", limit=MAX_TRIP_NUMBER)
    return tuple(
        Trip(
            id=new_id(),
            line_id=line_id,
            direction=index,
            number=number_from + number_step * step,
            day_types=day_types,
            departure_s=first + headway * step,
            trainset_id=trainset_id,
        )
        for step in range(count)
    )


def chains(resolved: Resolved, trips: Sequence[Trip], min_layover_s: float) -> list[list[Trip]]:
    """The trips of each vehicle, the fewest vehicles there can be; `trips` are in order of departure."""
    standing: dict[tuple[str, str, str], deque[int]] = {}
    found: list[list[Trip]] = []
    # an arrival joins its stop only once the clock reaches its earliest departure
    coming: list[tuple[float, int, tuple[str, str, str]]] = []
    for trip in trips:
        start, end = resolved.ends(trip)
        kind = (resolved.lines[trip.line_id].mode, trip.trainset_id or "")
        while coming and coming[0][0] <= start.time_s:
            _ready, vehicle, place = heapq.heappop(coming)
            standing.setdefault(place, deque()).append(vehicle)
        here = standing.get((start.stop.casefold(), *kind))
        if here:
            vehicle = here.popleft()
            found[vehicle].append(trip)
        else:
            vehicle = len(found)
            found.append([trip])
        ready = max(end.time_s, start.time_s) + min_layover_s
        heapq.heappush(coming, (ready, vehicle, (end.stop.casefold(), *kind)))
    return found


def make_blocks(
    resolved: Resolved,
    day_type: str,
    line_ids: frozenset[str] | None,
    min_layover_s: float,
    new_id: Callable[[], str],
) -> tuple[tuple[Block, ...], tuple[str, ...]]:
    """The proposed duties, and the stored ones of the day type that hold one of their trips."""
    if not 0 <= min_layover_s <= MAX_LAYOVER_S:
        raise refuse(
            "timetable.out_of_range", name="min_layover_s", value=min_layover_s, low=0, high=MAX_LAYOVER_S
        )
    trips = resolved.on_day(day_type, line_ids)
    covered = {trip.id for trip in trips}
    stored = [block for block in resolved.timetable.blocks if block.day_type == day_type]
    replaced = tuple(block.id for block in stored if covered.intersection(block.trips))
    kept = {block.number for block in stored if block.id not in replaced}
    vehicles = chains(resolved, trips, min_layover_s)
    if len(vehicles) > MAX_BLOCKS:
        raise refuse("timetable.bad_count", name="blocks", count=len(vehicles), low=0, high=MAX_BLOCKS)
    found, number = [], 0
    for vehicle in vehicles:
        number += 1
        while str(number) in kept:
            number += 1
        sets = {trip.trainset_id for trip in vehicle}
        found.append(
            Block(
                id=new_id(),
                number=str(number),
                day_type=day_type,
                trainset_id=sets.pop() if len(sets) == 1 else None,
                trips=tuple(trip.id for trip in vehicle),
            )
        )
    return tuple(found), replaced
