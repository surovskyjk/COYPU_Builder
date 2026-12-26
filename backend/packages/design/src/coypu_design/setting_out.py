"""The setting-out table of a track (T-309): the points a surveyor stakes, with their coordinates.

`setting_out` gives one table per line: the axis, the two rails, and lines at a level offset from the axis.
A line's points are the alignment's main points, the points at an interval, or both.

**Main points** are the ends of the alignment, the joints of its plan elements, the begin, vertex and end of
each vertical curve (a vertex without a curve is its vertex alone) and the ends of its cant ramps. Points at
one station are one row that carries every name. A name is a key of `KINDS`; the report gives it its usual
letters in the reader's language.

**Points at an interval** stand at whole multiples of the interval of the shown chainage, so with a break of
the chainage the count starts again behind it.

**Values.** Each row has the station, the shown chainage, E and N, the height of its line, and the axis's own
bearing, signed radius (positive to the left), cant and grade there. At a joint the values are those of the
element that starts there. The bearing is clockwise from grid north. The height of the axis and of an offset
line is the profile's: the top of the lower rail. A rail is the middle of its head, half the cant's base from
the axis, and its height is that of its top, so the raised rail stands higher by the cant. `distance` is the
level distance to the row before.

Every coordinate is a map coordinate, and so is every distance (`coypu_kernel.map_scale`).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

import numpy as np

from coypu_design.alignment.alignment_design import ChainageBreak
from coypu_design.alignment.chainage import displayed_station
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.lrs import to_xyz

MAIN: Final = "main"
INTERVAL: Final = "interval"
BOTH: Final = "both"
POINTS: Final = (MAIN, INTERVAL, BOTH)
AXIS: Final = "axis"
LEFT_RAIL: Final = "left_rail"
RIGHT_RAIL: Final = "right_rail"
OFFSET: Final = "offset"
LINES: Final = (AXIS, LEFT_RAIL, RIGHT_RAIL)
MAX_ROWS: Final = 50_000
SAME_POINT_M: Final = 5e-4
"""Main points closer than this along the track are one row, under the first one's station."""
STRAIGHT: Final = 1e-9

STRAIGHT_KIND: Final = "line"
ARC_KIND: Final = "arc"
JOINTS: Final = {
    ("line", "transition"): "ts",
    ("transition", "arc"): "sc",
    ("arc", "transition"): "cs",
    ("transition", "line"): "st",
    ("line", "arc"): "tc",
    ("arc", "line"): "ct",
    ("arc", "arc"): "cc",
    ("transition", "transition"): "ss",
    ("line", "line"): "tt",
}
KINDS: Final = (
    "start",
    *JOINTS.values(),
    "vertical_begin",
    "vertex",
    "vertical_end",
    "cant_begin",
    "cant_end",
    "end",
    "point",
)
"""Every name a point may carry; `point` is a point at the interval that is no main point."""


@dataclass(frozen=True)
class SettingOutPoint:
    kinds: tuple[str, ...]
    station: float
    shown: float
    e: float
    n: float
    h: float
    bearing_gon: float
    radius_m: float | None
    cant_mm: float
    grade_permille: float
    distance_m: float


@dataclass(frozen=True)
class SettingOutLine:
    kind: str
    offset_m: float
    points: tuple[SettingOutPoint, ...]


def _family(kind: str) -> str:
    return kind if kind in (STRAIGHT_KIND, ARC_KIND) else "transition"


def main_points(alignment: Alignment) -> list[tuple[float, str]]:
    """Every main point as (station, name), in station order."""
    line, profile = alignment.horizontal, alignment.vertical
    low, high = float(alignment.station_start), float(alignment.station_end)
    found = [(low, "start"), (high, "end")]
    for k in range(1, len(line.segments)):
        before, after = _family(line.segments[k - 1].kind), _family(line.segments[k].kind)
        found.append((float(line.stations[k]), JOINTS[before, after]))
    stations, half = profile.pvi_stations, profile.curve_half_lengths()
    for k in range(1, len(stations) - 1):
        at, reach = float(stations[k]), float(half[k])
        found.append((at, "vertex"))
        if reach > 0.0:
            found += [(at - reach, "vertical_begin"), (at + reach, "vertical_end")]
    found += _cant_points(alignment)
    order = {name: k for k, name in enumerate(KINDS)}
    inside = [item for item in found if low - SAME_POINT_M <= item[0] <= high + SAME_POINT_M]
    return sorted(inside, key=lambda item: (item[0], order[item[1]]))


def _cant_points(alignment: Alignment) -> list[tuple[float, str]]:
    """The ends of each ramp: where the cant begins to change, and where it stops."""
    stations = [float(s) for s in alignment.cant.key_stations()]
    values = np.abs(alignment.cant.cant(np.array(stations))) if stations else np.zeros(0)
    changes = [abs(float(b - a)) > 1e-9 for a, b in zip(values[:-1], values[1:], strict=True)]
    found = []
    for k, station in enumerate(stations):
        before = changes[k - 1] if k > 0 else False
        after = changes[k] if k < len(changes) else False
        if before:
            found.append((station, "cant_end"))
        if after:
            found.append((station, "cant_begin"))
    return found


def interval_stations(
    low: float, high: float, interval: float, breaks: Sequence[ChainageBreak] = ()
) -> list[float]:
    """The stations from `low` to `high` whose shown chainage is a whole multiple of `interval`."""
    cuts = sorted(item.station for item in breaks if low < item.station < high)
    found: list[float] = []
    for start, end in zip([low, *cuts], [*cuts, high], strict=True):
        shift = displayed_station(breaks, start) - start
        k = math.ceil((start + shift) / interval - 1e-9)
        while (station := k * interval - shift) <= end + 1e-9:
            if station < end - 1e-9 or end == high:
                found.append(min(max(station, start), end))
            k += 1
    return found


def _count(alignment: Alignment, interval: float) -> float:
    return (alignment.station_end - alignment.station_start) / interval


def rows_wanted(alignment: Alignment, points: str, interval: float, lines: int) -> int:
    """How many rows a request gives at most, before anything is computed."""
    count = 0.0 if points == INTERVAL else float(len(main_points(alignment)))
    if points != MAIN:
        count += _count(alignment, interval) + 2.0
    return int(min(count * lines, 1e9))


def setting_out(
    alignment: Alignment,
    *,
    points: str = BOTH,
    interval: float = 20.0,
    lines: Sequence[str] = (AXIS,),
    offsets: Sequence[float] = (),
    breaks: Sequence[ChainageBreak] = (),
) -> tuple[SettingOutLine, ...]:
    """The table of each of `lines`, then of each offset (metres, positive to the left)."""
    named: list[tuple[float, list[str]]] = []
    for station, name in main_points(alignment) if points != INTERVAL else ():
        if named and station - named[-1][0] <= SAME_POINT_M:
            if name not in named[-1][1]:
                named[-1][1].append(name)
        else:
            named.append((station, [name]))
    if points != MAIN:
        taken = np.array([station for station, _names in named])
        low, high = float(alignment.station_start), float(alignment.station_end)
        for station in interval_stations(low, high, interval, breaks):
            if not taken.size or float(np.abs(taken - station).min()) > SAME_POINT_M:
                named.append((station, ["point"]))
        named.sort(key=lambda item: item[0])
    wanted = [(kind, 0.0) for kind in LINES if kind in lines] + [(OFFSET, float(y)) for y in offsets]
    stations = np.array([station for station, _names in named], dtype=np.float64)
    if not stations.size:
        return tuple(SettingOutLine(kind, y, ()) for kind, y in wanted)
    heading = alignment.horizontal.heading(stations)
    bends = alignment.horizontal.curvature(stations)
    cant = alignment.cant.cant(stations)
    grade = alignment.vertical.gradient(stations)
    height = alignment.vertical.elevation(stations)
    axis = alignment.horizontal.point(stations)
    out = []
    for kind, y in wanted:
        if kind in (LEFT_RAIL, RIGHT_RAIL):
            half = alignment.cant.superelevation_base_mm / 2000.0
            y = half if kind == LEFT_RAIL else -half
            places = to_xyz(alignment, stations, y, 0.0)
        else:
            across = np.stack([-np.sin(heading), np.cos(heading)], axis=1)
            places = np.column_stack([axis + y * across, height])
        steps = np.concatenate([[0.0], np.hypot(*np.diff(places[:, :2], axis=0).T)])
        rows = tuple(
            SettingOutPoint(
                kinds=tuple(names),
                station=station,
                shown=displayed_station(breaks, station),
                e=float(places[k, 0]),
                n=float(places[k, 1]),
                h=float(places[k, 2]),
                bearing_gon=(100.0 - math.degrees(float(heading[k])) / 0.9) % 400.0,
                radius_m=None if abs(bends[k]) < STRAIGHT else 1.0 / float(bends[k]),
                cant_mm=float(cant[k]),
                grade_permille=1000.0 * float(grade[k]),
                distance_m=float(steps[k]),
            )
            for k, (station, names) in enumerate(named)
        )
        out.append(SettingOutLine(kind, y, rows))
    return tuple(out)
