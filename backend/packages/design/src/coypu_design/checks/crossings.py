"""The building rules of a level crossing (T-285): each limit is `optional`, and the checks run in the full
run only.

**A crossing** is where a road design's axis crosses a rail design's in plan and the two heights there
differ by less than `AT_GRADE_M`; a road further above or below runs over a bridge. The rail's stations
are sampled every `SAMPLE_M` and each change of side is solved by the crossing rule's own intersection
(`systems.crossings`). A crossing placed by rule between the two designs (`DocumentView.crossings`)
says how it is protected, gives its road's clear width and names its objects; one drawn as two axes
only is unprotected.

The limits are the rail's pack's, and every issue stands on the rail design, at the crossing's station.

- `crossing.speed`: the rail's line speed against `crossing.max_speed`, above which no crossing is allowed. A
  design without a line speed is not held to it: the speed the pack permits is no one's decision.
- `crossing.protection`: a crossing with warning crosses alone, or none, on a line faster than
  `crossing.cross_only.max_speed`.
- `crossing.angle`: the angle between the two axes against `crossing.angle.min`.
- `crossing.road_width`: the clear width of the road against `crossing.road_width.min`: the crossing's own,
  else the carriageway of the road's section there. A road with neither is not measured.
- `crossing.road_gradient`: the road's steepest grade within `crossing.road_gradient.reach_m` of the rail's
  axis, on either approach, against `crossing.road_gradient.max`.
- `crossing.equipment_distance`: the least distance from the rail's axis to an object of the crossing that
  protects it (a cross, a light, a barrier, a gate: `EQUIPMENT_ROLES`) against
  `crossing.equipment_distance.min`. Its deck, ramps, boards and markings belong near the rail.
"""

from __future__ import annotations

import math
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Final

import numpy as np

from coypu_design.checks.clearance import level_at, near_objects, projector
from coypu_design.checks.issues import Issue
from coypu_design.checks.objects import BARRIERS, LIGHTS, CrossingRecord
from coypu_design.checks.registry import Check, Context, register, view_crossings, view_road_widths
from coypu_design.systems.crossings import intersection, offset
from coypu_design.systems.layout import RAIL_MODES, ROAD_MODES, RuleError

ALIGNMENT: Final = "alignment"
CLEARANCE: Final = "clearance"
MAX_SPEED: Final = "crossing.max_speed"
CROSS_SPEED: Final = "crossing.cross_only.max_speed"
ANGLE: Final = "crossing.angle.min"
WIDTH: Final = "crossing.road_width.min"
GRADIENT: Final = "crossing.road_gradient.max"
REACH: Final = "crossing.road_gradient.reach_m"
EQUIPMENT: Final = "crossing.equipment_distance.min"
EQUIPMENT_ROLES: Final = ("cross", "light", "signal", "barrier", "gate")
"""What the roles of a crossing's protection begin with; an object without a role is held to the distance."""
AT_GRADE_M: Final = 1.0
SAMPLE_M: Final = 5.0
TOLERANCE_M: Final = 5e-4
TOLERANCE: Final = 1e-6  # km/h, degrees and ‰
MIN_SINE: Final = 1e-3
GRADE_STEPS: Final = 8
_READS: Final = frozenset({"alignment_design", "object"})


@dataclass(frozen=True)
class Crossing:
    """A crossing on a rail design: the road, the station on each, the sine of the angle between them, and the
    rule's record when a rule placed it."""

    road: str
    s_rail: float
    s_road: float
    sine: float
    record: CrossingRecord | None


def _axis_crossings(ctx: Context, rail_id: str, road_id: str) -> Iterator[tuple[float, float, float]]:
    """(rail station, road station, sine) of each crossing of the two axes at grade."""
    rail_ev, road_ev = ctx.view.evaluation(rail_id), ctx.view.evaluation(road_id)
    on_road = projector(ctx, road_id)
    if rail_ev is None or road_ev is None or on_road is None:
        return
    rail, road = rail_ev.alignment, road_ev.alignment
    count = max(2, math.ceil((rail.station_end - rail.station_start) / SAMPLE_M) + 1)
    samples = np.linspace(rail.station_start, rail.station_end, count)
    _s, y, along, _heading, _kappa = on_road.project(rail.horizontal.point(samples))
    inside = np.abs(along) <= TOLERANCE_M
    turns = np.flatnonzero(inside[:-1] & inside[1:] & ((y[:-1] < 0.0) != (y[1:] < 0.0)))
    for i in turns:
        try:
            s_rail = intersection(rail, road, float(samples[i]), float(samples[i + 1]))
        except RuleError:
            continue
        s_road, _offset, sine = offset(rail, road, s_rail)
        rise = level_at(rail, s_rail) - level_at(road, s_road)
        if abs(sine) >= MIN_SINE and abs(rise) <= AT_GRADE_M:
            yield s_rail, s_road, abs(sine)


def crossings(ctx: Context, design_id: str) -> tuple[Crossing, ...]:
    """The level crossings of a rail design, in station order, worked out once per run."""
    key = ("crossings", design_id)
    if key not in ctx.cache:
        records = {(item.rail, item.road): item for item in view_crossings(ctx.view)}
        found = [
            Crossing(road, *at, records.get((design_id, road)))
            for road in ctx.view.design_ids()
            if ctx.view.mode(road) in ROAD_MODES
            for at in _axis_crossings(ctx, design_id, road)
        ]
        ctx.cache[key] = tuple(sorted(found, key=lambda item: item.s_rail))
    return ctx.cache[key]  # type: ignore[return-value]


def _on(ctx: Context, design_id: str, name: str) -> tuple[float, tuple[Crossing, ...]] | None:
    """The limit `name` for a rail design and its crossings; None for any other design or without
    the limit."""
    mode = ctx.view.mode(design_id)
    limit = ctx.given(name, mode, _speed(ctx, design_id))
    if mode not in RAIL_MODES or limit is None:
        return None
    return limit, crossings(ctx, design_id)


def _speed(ctx: Context, design_id: str) -> float | None:
    return ctx.view.line_speed_kmh(design_id)


def _measured(
    ctx: Context,
    check: str,
    design_id: str,
    item: Crossing,
    name: str,
    value: float,
    unit: str,
    *,
    least: bool,
) -> None:
    """Say what a check measured at a crossing (T-293)."""
    mode, speed = ctx.view.mode(design_id), _speed(ctx, design_id)
    place = {"design": design_id, "s_from": item.s_rail}
    rule, limit = ctx.rule(name, mode, speed), ctx.given(name, mode, speed)
    ctx.measured(check, rule, value, limit, least=least, unit=unit, **place)


def _issue(
    ctx: Context,
    check: str,
    family: str,
    design_id: str,
    crossing: Crossing,
    name: str,
    value: float,
    limit: float,
    unit: str,
    objects: tuple[str, ...] = (),
    **args: object,
) -> Issue:
    return Issue.make(
        check,
        family,
        objects=objects or (crossing.road, design_id),
        s_from=crossing.s_rail,
        s_to=crossing.s_rail,
        value=value,
        limit=limit,
        unit=unit,
        args={"design": design_id, "at": crossing.s_rail, "road": crossing.road, **args},
        rule=ctx.rule(name, ctx.view.mode(design_id), _speed(ctx, design_id)),
    )


def _max_speed(ctx: Context, design_id: str) -> Iterator[Issue]:
    speed = _speed(ctx, design_id)
    found = _on(ctx, design_id, MAX_SPEED)
    if found is None or speed is None:
        return
    limit, items = found
    for item in items:
        _measured(ctx, "crossing.speed", design_id, item, MAX_SPEED, speed, "km/h", least=False)
    if speed > limit + TOLERANCE:
        for item in items:
            yield _issue(ctx, "crossing.speed", ALIGNMENT, design_id, item, MAX_SPEED, speed, limit, "km/h")


def _protection(ctx: Context, design_id: str) -> Iterator[Issue]:
    speed = _speed(ctx, design_id)
    found = _on(ctx, design_id, CROSS_SPEED)
    if found is None or speed is None:
        return
    limit, items = found
    if speed <= limit + TOLERANCE:
        for item in items:
            _measured(ctx, "crossing.protection", design_id, item, CROSS_SPEED, speed, "km/h", least=False)
        return
    for item in items:
        ctx.applied("crossing.protection", ctx.rule(CROSS_SPEED, ctx.view.mode(design_id), speed))
        protection = "" if item.record is None else item.record.protection
        if protection not in (LIGHTS, BARRIERS):
            yield _issue(
                ctx,
                "crossing.protection",
                ALIGNMENT,
                design_id,
                item,
                CROSS_SPEED,
                speed,
                limit,
                "km/h",
                protection=protection,
            )


def _angle(ctx: Context, design_id: str) -> Iterator[Issue]:
    found = _on(ctx, design_id, ANGLE)
    if found is None:
        return
    limit, items = found
    for item in items:
        angle = math.degrees(math.asin(min(1.0, item.sine)))
        _measured(ctx, "crossing.angle", design_id, item, ANGLE, angle, "°", least=True)
        if angle < limit - TOLERANCE:
            yield _issue(ctx, "crossing.angle", ALIGNMENT, design_id, item, ANGLE, angle, limit, "°")


def _width_of(ctx: Context, item: Crossing) -> float | None:
    if item.record is not None and item.record.road_width is not None:
        return item.record.road_width
    for span in view_road_widths(ctx.view, item.road):
        if span.s_from <= item.s_road <= span.s_to:
            return span.width
    return None


def _road_width(ctx: Context, design_id: str) -> Iterator[Issue]:
    found = _on(ctx, design_id, WIDTH)
    if found is None:
        return
    limit, items = found
    for item in items:
        width = _width_of(ctx, item)
        if width is not None:
            _measured(ctx, "crossing.road_width", design_id, item, WIDTH, width, "m", least=True)
        if width is not None and width < limit - TOLERANCE_M:
            yield _issue(ctx, "crossing.road_width", ALIGNMENT, design_id, item, WIDTH, width, limit, "m")


def _road_gradient(ctx: Context, design_id: str) -> Iterator[Issue]:
    found = _on(ctx, design_id, GRADIENT)
    reach = ctx.given(REACH, ctx.view.mode(design_id), _speed(ctx, design_id))
    if found is None or reach is None:
        return
    limit, items = found
    for item in items:
        road = ctx.view.evaluation(item.road)
        assert road is not None
        half = reach / item.sine
        stations = item.s_road + np.linspace(-half, half, 2 * GRADE_STEPS + 1)
        stations = np.clip(stations, road.alignment.station_start, road.alignment.station_end)
        grade = np.abs(road.alignment.vertical.gradient(stations)) * 1000.0
        steepest = float(grade.max())
        _measured(ctx, "crossing.road_gradient", design_id, item, GRADIENT, steepest, "‰", least=False)
        if steepest > limit + TOLERANCE:
            yield _issue(
                ctx,
                "crossing.road_gradient",
                ALIGNMENT,
                design_id,
                item,
                GRADIENT,
                steepest,
                limit,
                "‰",
                reach=reach,
            )


def _equipment(ctx: Context, design_id: str) -> Iterator[Issue]:
    found = _on(ctx, design_id, EQUIPMENT)
    axis = projector(ctx, design_id)
    if found is None or axis is None:
        return
    limit, items = found
    records = {item.record.id: item for item in items if item.record is not None}
    for obj in near_objects(ctx, design_id, None):
        item = None if obj.group is None else records.get(obj.group)
        if item is None or not obj.boxes or (obj.role and not obj.role.startswith(EQUIPMENT_ROLES)):
            continue
        _s, y, _along, _heading, _kappa = axis.project(obj.arrays.corners().reshape(-1, 3))
        if y.min() < 0.0 < y.max():
            continue  # it lies across the track: the crossing's deck
        distance = float(np.abs(y).min())
        _measured(ctx, "crossing.equipment_distance", design_id, item, EQUIPMENT, distance, "m", least=True)
        if distance < limit - TOLERANCE_M:
            yield _issue(
                ctx,
                "crossing.equipment_distance",
                CLEARANCE,
                design_id,
                item,
                EQUIPMENT,
                distance,
                limit,
                "m",
                objects=(obj.id, design_id),
                object=obj.id,
            )


def _check(check: str, family: str, limits: tuple[str, ...], fn) -> Check:
    return register(Check(check, family, _READS, limits, False, fn, optional=True))


SPEED = _check("crossing.speed", ALIGNMENT, (MAX_SPEED,), _max_speed)
PROTECTION = _check("crossing.protection", ALIGNMENT, (CROSS_SPEED,), _protection)
CROSSING_ANGLE = _check("crossing.angle", ALIGNMENT, (ANGLE,), _angle)
ROAD_WIDTH = _check("crossing.road_width", ALIGNMENT, (WIDTH,), _road_width)
ROAD_GRADIENT = _check("crossing.road_gradient", ALIGNMENT, (GRADIENT, REACH), _road_gradient)
EQUIPMENT_DISTANCE = _check("crossing.equipment_distance", CLEARANCE, (EQUIPMENT,), _equipment)
