"""The free space beside a track and the end of a track (T-285). Each limit is `optional`, and both checks run
in the full run only.

**Free space.** A walkway of `free_space.half_width` either side of the axis (`free_space.station_half_width`
in a station range, where the pack gives it), up to `free_space.height` above the top of rail, holds no mast,
signal or other object. Each object near the track is cut by the plane square to it, as the gauge check cuts
it, and the part of each cut inside the height is measured from the axis. Left out are platforms and what
stands on one (`checks.platform_strip` holds it to the platform's own limits, T-304), structures, a crossing's
own objects (`crossing.equipment_distance` measures those), vehicles, an object that lies across the axis (a
deck, a buffer stop), and one no higher than `free_space.low_height`, over which one may step. A run of
stations with an object closer than the limit is one issue, valued at the least distance.

**The end of a track.** A design that continues from a turnout's leg ends either at another track or free. A
free end needs a buffer stop: an object across the axis, standing above the rail, within
`track_end.buffer_stop_reach` of the end. A design that continues from no leg is a line that the model cuts
off somewhere, so its ends are not checked, unless its category is `siding`.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Final

import numpy as np

from coypu_design.checks.clearance import _cuts, _runs, band_speed, level_at, near_objects, projector
from coypu_design.checks.issues import Issue
from coypu_design.checks.objects import (
    PLATFORM,
    STRUCTURE,
    Planes,
    concat,
    cut_solid,
    pair_spans,
    rect_gap,
)
from coypu_design.checks.platforms import on_platform
from coypu_design.checks.registry import (
    Check,
    Context,
    register,
    view_category,
    view_continues,
    view_crossings,
    view_leg,
    view_station_ranges,
)
from coypu_kernel.lrs import frames

FAMILY: Final = "clearance"
CHECK: Final = "free_space.obstacle"
END_CHECK: Final = "track_end.buffer_stop"
HALF_WIDTH: Final = "free_space.half_width"
STATION_WIDTH: Final = "free_space.station_half_width"
HEIGHT: Final = "free_space.height"
LOW: Final = "free_space.low_height"
REACH: Final = "track_end.buffer_stop_reach"
VEHICLE: Final = "vehicle"
SIDING: Final = "siding"
TOLERANCE_M: Final = 5e-4
JOINED_M: Final = 1.0  # an end this near another track joins it
AXIS_M: Final = 0.5  # how far a buffer stop's box may stand off the axis
STOP_TOP_M: Final = 0.5  # and how high above the rail it reaches at least
_READS: Final = frozenset({"alignment_design", "object"})


def _nearest(polygon: np.ndarray, top: float) -> float:
    """The least distance from the axis of the part of a convex section `(y, z)` between the top of rail and
    `top`; infinity when none of it lies there, and 0 when that part lies across the axis."""
    points = [p for p in polygon if 0.0 <= p[1] <= top]
    following = np.roll(polygon, -1, axis=0)
    for level in (0.0, top):
        for p, q in zip(polygon, following, strict=True):
            if (p[1] - level) * (q[1] - level) < 0.0:
                points.append(p + (q - p) * (level - p[1]) / (q[1] - p[1]))
    if not points:
        return np.inf
    y = np.array([p[0] for p in points])
    return 0.0 if y.min() < 0.0 < y.max() else float(np.abs(y).min())


def _obstacles(ctx: Context, design_id: str) -> Iterator[Issue]:
    mode, speed = ctx.view.mode(design_id), band_speed(ctx, design_id)
    line = ctx.given(HALF_WIDTH, mode, speed)
    height = ctx.given(HEIGHT, mode, speed)
    ev = ctx.view.evaluation(design_id)
    if line is None or height is None or ev is None:
        return
    station_width = ctx.given(STATION_WIDTH, mode, speed)
    low = ctx.given(LOW, mode, speed) or 0.0
    placed = {record.id for record in view_crossings(ctx.view)}
    lifted = on_platform(ctx, design_id)
    items = [
        obj
        for obj in near_objects(ctx, design_id, None)
        if obj.boxes
        and obj.kind not in (PLATFORM, STRUCTURE)
        and obj.category != VEHICLE
        and obj.group not in placed
        and obj.id not in lifted
    ]
    if not items:
        return
    cuts = _cuts(ctx, design_id, items)
    planes = Planes.of_frames(frames(ev.alignment, cuts.stations))
    limit = np.full(len(cuts.stations), line)
    if station_width is not None:
        for a, b in view_station_ranges(ctx.view, design_id):
            limit[(cuts.stations >= a) & (cuts.stations <= b)] = station_width
    distance, top = _measured(ctx, items, cuts, planes, float(limit.max()), height)
    # an object is one body: across the axis anywhere, or low everywhere, it is no obstacle
    for k in range(len(items)):
        own = slice(int(cuts.starts[k]), int(cuts.starts[k + 1]))
        if own.stop > own.start and (distance[own].min() <= 0.0 or top[own].max() <= low + TOLERANCE_M):
            distance[own] = np.inf
    for name, width in ((HALF_WIDTH, line), (STATION_WIDTH, station_width)):
        held = np.flatnonzero(limit == width) if width is not None else ()
        if len(held):
            near = held[int(np.argmin(distance[held]))]
            shown = distance[near] if distance[near] <= limit.max() else None  # beyond it, not measured
            place = {"design": design_id, "s_from": cuts.stations[near]}
            ctx.measured(CHECK, ctx.rule(name, mode, speed), shown, width, least=True, unit="m", **place)
    for first, last in _runs(distance < limit - TOLERANCE_M, cuts.owner):
        worst = first + int(np.argmin(distance[first : last + 1]))
        obj = items[int(cuts.owner[first])]
        name = HALF_WIDTH if limit[worst] == line else STATION_WIDTH
        yield Issue.make(
            CHECK,
            FAMILY,
            objects=(obj.id, design_id),
            s_from=float(cuts.stations[first]),
            s_to=float(cuts.stations[last]),
            value=float(distance[worst]),
            limit=float(limit[worst]),
            unit="m",
            args={"design": design_id, "object": obj.id, "at": float(cuts.stations[worst])},
            rule=ctx.rule(name, mode, speed),
        )


def _measured(
    ctx: Context, items, cuts, planes: Planes, widest: float, height: float
) -> tuple[np.ndarray, np.ndarray]:
    """At each cut, the least distance of its object from the axis inside the height (infinity beyond
    `widest`), and how high above the rail the object reaches there."""
    distance = np.full(len(cuts.stations), np.inf)
    top = np.full(len(cuts.stations), -np.inf)
    arrays = concat([obj.arrays for obj in items])
    boxes_of = np.cumsum([0, *(len(obj.arrays) for obj in items)])
    pairs = [
        (box, station)
        for k in range(len(items))
        for box in range(boxes_of[k], boxes_of[k + 1])
        for station in range(int(cuts.starts[k]), int(cuts.starts[k + 1]))
    ]
    box, plane = np.array(pairs, dtype=np.int64).reshape(-1, 2).T
    hit, centre, reach = pair_spans(arrays, planes, box, plane)
    np.maximum.at(top, plane[hit], (centre + reach)[hit, 1])
    gap = rect_gap(centre, reach, np.array([-widest, 0.0]), np.array([widest, height]))
    for count, i in enumerate(np.flatnonzero(hit & (gap <= 0.0))):
        if count % 256 == 0:
            ctx.checkpoint()
        polygon = cut_solid(arrays.solid(int(box[i])), planes, int(plane[i]))
        if polygon is not None:
            distance[plane[i]] = min(distance[plane[i]], _nearest(polygon, height))
    return distance, top


# --- the end of a track -------------------------------------------------------------------------------------


def _free_ends(ctx: Context, design_id: str) -> Iterator[float]:
    """The stations of the design's ends that join no other track of its mode."""
    ev = ctx.view.evaluation(design_id)
    assert ev is not None
    horizontal = ev.alignment.horizontal
    mode = ctx.view.mode(design_id)
    for station in (ev.alignment.station_start, ev.alignment.station_end):
        point = horizontal.point(np.array([station]))
        for other in ctx.view.design_ids():
            axis = projector(ctx, other) if other != design_id and ctx.view.mode(other) == mode else None
            if axis is None:
                continue
            _s, y, along, _heading, _kappa = axis.project(point)
            if float(np.hypot(y[0], along[0])) <= JOINED_M:
                break
        else:
            yield float(station)


def _has_stop(ctx: Context, design_id: str, station: float, reach: float) -> bool:
    ev = ctx.view.evaluation(design_id)
    axis = projector(ctx, design_id)
    assert ev is not None and axis is not None
    level = level_at(ev.alignment, station)
    for obj in near_objects(ctx, design_id, None):
        if not obj.boxes or obj.category == VEHICLE:
            continue
        corners = obj.arrays.corners()
        s, y, along, _heading, _kappa = axis.project(obj.arrays.centres)
        near = (np.abs(s - station) + np.abs(along) <= reach + TOLERANCE_M) & (np.abs(y) <= AXIS_M)
        if np.any(near & (corners[:, :, 2].max(axis=1) - level >= STOP_TOP_M)):
            return True
    return False


def _track_end(ctx: Context, design_id: str) -> Iterator[Issue]:
    mode, speed = ctx.view.mode(design_id), band_speed(ctx, design_id)
    reach = ctx.given(REACH, mode, speed)
    if reach is None or view_leg(ctx.view, design_id) is not None:
        return
    if view_continues(ctx.view, design_id) is None and view_category(ctx.view, design_id) != SIDING:
        return
    for station in _free_ends(ctx, design_id):
        ctx.applied(END_CHECK, ctx.rule(REACH, mode, speed))
        if not _has_stop(ctx, design_id, station, reach):
            yield Issue.make(
                END_CHECK,
                FAMILY,
                objects=(design_id,),
                s_from=station,
                s_to=station,
                value=0.0,
                limit=1.0,
                unit="",
                args={"design": design_id, "at": station, "reach": reach},
                rule=ctx.rule(REACH, mode, speed),
            )


OBSTACLE = register(
    Check(CHECK, FAMILY, _READS, (HALF_WIDTH, STATION_WIDTH, HEIGHT, LOW), False, _obstacles, optional=True)
)
TRACK_END = register(Check(END_CHECK, FAMILY, _READS, (REACH,), False, _track_end, optional=True))
