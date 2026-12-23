"""Where roads cross tracks, and what a road user sees of the track from a level crossing (T-280).

**The needed length** along the track is what a train covers at the line speed while a road vehicle clears
the crossing: `Lp = v·t`, `v` in m/s and `t` the rule's `clear_time` in seconds, which holds the driver's
reaction too.

**The sight triangle** of an approach has its corners at the road user's eye, at the crossing and `Lp` along
the track. The eye is over the middle of the approach's lane, `eye_distance` square to the outer track and
`eye_height` over the road's profile. What it looks for is a point `target_height` over the track's centre,
every `STEP_M` from the crossing to `Lp`, both ways along every track.

**The ground** may hide it. A sight line is sampled every `RAY_M`; it is blocked where the ground stands over
it. Samples within `FORMATION_M` of either end are left out: there the road's or the track's own formation
replaces the ground the terrain shows. Without terrain the ground is flat and nothing is hidden. Structures,
trees and buildings are not looked at.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from typing import Final

import numpy as np

from coypu_design.systems import crossings, layout
from coypu_design.systems.engine import Context
from coypu_design.systems.level_crossing import SIDES, Crossed, _Run, clear_station, road_point, tracks_of
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.lrs import frames, project_xy

STEP_M: Final = 5.0
RAY_M: Final = 2.0
FORMATION_M: Final = 6.0
NEAR_M: Final = 20.0
CHUNK: Final = 512

Ground = Callable[[np.ndarray, np.ndarray], np.ndarray]
"""Ground heights at the eastings and northings; NaN where the ground is not known."""


@dataclass(frozen=True)
class Sight:
    """One look from an approach along a track: `direction` 1 up the track's stations, -1 down them.

    `length_m` is what the track offers of `needed_m` before it ends; `seen_m` how much of it, from the
    crossing outwards, is seen without a break. `outline` runs from the eye along the seen and unseen track:
    (n, 3) in project coordinates, the eye first, then the track's points from the crossing outwards; `hidden`
    marks each track point the ground hides."""

    approach: str
    design: str
    direction: int
    needed_m: float
    length_m: float
    seen_m: float
    outline: np.ndarray
    hidden: np.ndarray


def needed_length(speed_kmh: float, clear_time_s: float) -> float:
    return speed_kmh / 3.6 * clear_time_s


def intersections(rail: Alignment, road: Alignment) -> tuple[float, ...]:
    """Every rail station where the road crosses it, in order: `crossings.intersection`'s solve at each
    change of side."""
    count = max(2, math.ceil((rail.station_end - rail.station_start) / crossings.SAMPLE_M) + 1)
    samples = np.linspace(rail.station_start, rail.station_end, count)
    points = rail.horizontal.point(samples)[:, :2]
    grid = np.linspace(
        road.station_start,
        road.station_end,
        max(2, math.ceil((road.station_end - road.station_start) / 10.0)),
    )
    line = road.horizontal.point(grid)[:, :2]
    near = np.all((points >= line.min(axis=0) - NEAR_M) & (points <= line.max(axis=0) + NEAR_M), axis=1)
    offsets = np.full(count, np.nan)
    chosen = np.flatnonzero(near)
    for first in range(0, len(chosen), CHUNK):
        part = chosen[first : first + CHUNK]
        stations, y = project_xy(road, points[part])
        inside = (stations > road.station_start + crossings.INSIDE_M) & (
            stations < road.station_end - crossings.INSIDE_M
        )
        offsets[part] = np.where(inside, y, np.nan)
    found: list[float] = []
    for index in np.flatnonzero(offsets[:-1] * offsets[1:] <= 0.0).tolist():
        try:
            s = crossings.intersection(rail, road, float(samples[index]), float(samples[index + 1]))
        except layout.RuleError:
            continue
        if not found or s - found[-1] > 1e-6:
            found.append(s)
    return tuple(found)


def sights(context: Context, speeds: dict[str, float], ground: Ground | None) -> tuple[Sight, ...]:
    """The sights of a level crossing's run: from each approach, both ways along every track whose line speed
    is known."""
    tracks = tracks_of(context)
    run = _Run(context, "")
    road_id = context.inputs.spec.road
    assert road_id is not None
    road = context.alignment(road_id)
    before = float(context.parameters["road_width"])
    widths = (before, float(context.parameters.get("road_width_after", before)))
    out: list[Sight] = []
    for (name, sign, _turn), width in zip(SIDES, widths, strict=True):
        outer = tracks[0] if sign < 0.0 else tracks[-1]
        y = sign * 0.25 * width
        station = clear_station(road, outer, sign, (y,), run.value("eye_distance"))
        if not road.station_start <= station <= road.station_end:
            continue
        height = float(frames(road, np.array([station])).origin[0, 2]) + run.value("eye_height")
        eye = np.array([*road_point(road, station, y), height])
        for track in tracks:
            speed = speeds.get(track.design)
            if not speed:
                continue
            needed = needed_length(speed, run.value("clear_time"))
            for direction in (1, -1):
                out.append(_look(name, eye, track, direction, needed, run.value("target_height"), ground))
    return tuple(out)


def _look(
    approach: str,
    eye: np.ndarray,
    track: Crossed,
    direction: int,
    needed: float,
    target: float,
    ground: Ground | None,
) -> Sight:
    rail = track.rail
    end = rail.station_end if direction > 0 else rail.station_start
    length = min(needed, abs(end - track.s_rail))
    count = max(1, math.ceil(length / STEP_M))
    along = np.linspace(0.0, length, count + 1)
    stations = np.clip(track.s_rail + direction * along, rail.station_start, rail.station_end)
    points = np.asarray(frames(rail, stations).origin, dtype=np.float64) + [0.0, 0.0, target]
    hidden = np.zeros(len(points), dtype=bool)
    if ground is not None:
        hidden = np.array([_blocked(eye, point, ground) for point in points])
    first = int(np.argmax(hidden)) if hidden.any() else len(points)
    seen = float(along[first - 1]) if first > 0 else 0.0
    outline = np.vstack([eye, points])
    return Sight(approach, track.design, direction, needed, length, seen, outline, hidden)


def _blocked(eye: np.ndarray, point: np.ndarray, ground: Ground) -> bool:
    reach = float(np.hypot(*(point[:2] - eye[:2])))
    if reach <= 2.0 * FORMATION_M:
        return False
    at = np.linspace(FORMATION_M, reach - FORMATION_M, max(2, math.ceil(reach / RAY_M))) / reach
    line = eye + at[:, None] * (point - eye)
    heights = ground(line[:, 0], line[:, 1])
    return bool(np.any(heights > line[:, 2]))
