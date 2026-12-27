"""A made-up tram line (T-311): 24 stops each way, two day types, 220 trips and 11 vehicle duties."""

from __future__ import annotations

from itertools import count
from typing import Any

STOPS = 24
LEG_S = (60, 75, 90, 65)
DWELL_S = 15
LAYOVER_S = 300


def clock(text: str) -> int:
    hours, minutes = text.split(":")
    return int(hours) * 3600 + int(minutes) * 60


def stops(*, reverse: bool = False) -> list[dict[str, Any]]:
    """The stops of a direction: its two ends are `Harbour` and `Quarry`, 23 legs of about 400 m."""
    names = ["Harbour", *(f"Stop {index}" for index in range(2, STOPS)), "Quarry"]
    stations = [400.0 * index for index in range(STOPS)]
    if reverse:
        names.reverse()
        stations.reverse()
    return [
        {
            "name": name,
            "station": station,
            "run_s": 0 if index == 0 else LEG_S[index % len(LEG_S)],
            "dwell_s": 0 if index in (0, STOPS - 1) else DWELL_S,
            "timing_point": index % 6 == 0,
        }
        for index, (name, station) in enumerate(zip(names, stations, strict=True))
    ]


def duration_s() -> int:
    return sum(stop["run_s"] + stop["dwell_s"] for stop in stops())


def trip(number: int, direction: int, departure_s: int, day: str, **more: Any) -> dict[str, Any]:
    return {
        "id": f"t{day}{number}",
        "line_id": "line-1",
        "direction": direction,
        "number": number,
        "day_types": [day],
        "departure_s": departure_s,
    } | more


def tram_line() -> dict[str, Any]:
    """Every vehicle goes to and fro with `LAYOVER_S` at each end: 7 on workdays with 20 trips each, 4 at
    the weekend with 20 trips each."""
    turn = duration_s() + LAYOVER_S
    trips: list[dict[str, Any]] = []
    blocks = []
    for day, vehicles, first in (("W", 7, "4:30"), ("S", 4, "5:30")):
        numbers = (count(101, 2), count(102, 2))
        per_vehicle: list[list[str]] = [[] for _ in range(vehicles)]
        headway = 2 * turn // vehicles
        rows = [
            (clock(first) + vehicle * headway + leg * turn, vehicle, leg)
            for vehicle in range(vehicles)
            for leg in range(20)
        ]
        for departure, vehicle, leg in sorted(rows):
            made = trip(next(numbers[leg % 2]), leg % 2, departure, day)
            trips.append(made)
            per_vehicle[vehicle].append(made["id"])
        for vehicle, held in enumerate(per_vehicle, start=1):
            start = clock(first) + (vehicle - 1) * headway
            blocks.append(
                {
                    "id": f"b{day}{vehicle}",
                    "number": str(vehicle),
                    "name": f"Duty {vehicle}",
                    "day_type": day,
                    "pull_out_s": start - 600,
                    "pull_in_s": start + 20 * turn + 300,
                    "trips": held,
                    "note": "",
                }
            )
    return {
        "name": "Harbour line",
        "day_types": [{"code": "W", "name": "Workdays"}, {"code": "S", "name": "Saturdays and Sundays"}],
        "lines": [
            {
                "id": "line-1",
                "number": "1",
                "name": "Harbour – Quarry",
                "mode": "light_rail_tram",
                "colour": "#d1495b",
                "directions": [
                    {"name": "To Quarry", "stops": stops()},
                    {"name": "To Harbour", "stops": stops(reverse=True)},
                ],
            }
        ],
        "trips": trips,
        "blocks": blocks,
    }
