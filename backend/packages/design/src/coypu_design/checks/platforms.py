"""The building rules of a platform's edge (T-285): its height above the top of rail and its distance from the
track axis, on a straight and in a curve. Each limit is `optional`, and both checks run in the full run only.

**A platform along a track** (`along`) is one of two things:
- a platform object (`objects.PLATFORM`, the platform rule's), on its own design and on any other design whose
  axis its edge comes within `EDGE_REACH_M` of: the far side of an island platform, or a platform that has
  come too close to the next track;
- a run of sections of the design's corridor with a point coded `platform_edge`.

**The edge** is measured in the track frame, square to the track and with the cant in it, as the vehicle
meets it. Of a platform object it is the point of its profile nearest the axis among those above the top of
rail, and its height is that of the highest point within `NOSE_M` of it. A profile keeps its shape along its
design; on another design it is cut every metre.

The distance is held against `platform.edge_offset.min` where the track is straight, and against
`platform.edge_offset.min_curve` where it is curved when the pack gives that one. The height is held against
`platform.edge_height.min` and `platform.edge_height.max`. A run of stations beyond a limit is one issue,
valued at the worst of them.

**What stands on a platform** (`on_platform`, T-304) has its foot inside the platform's plan, at its surface.
It is not beside the track: `checks.platform_strip` holds it to the platform's own limits.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Final

import numpy as np

from coypu_design.checks.clearance import band_speed, near_objects, profile_sections, projector
from coypu_design.checks.issues import Issue
from coypu_design.checks.objects import PLATFORM, STRUCTURE, CheckObject, Planes, cut_stations
from coypu_design.checks.registry import Check, Context, register
from coypu_design.sections.evaluate import CrossSection
from coypu_kernel.lrs import frames

FAMILY: Final = "clearance"
HEIGHT_CHECK: Final = "platform.edge_height"
OFFSET_CHECK: Final = "platform.edge_offset"
HEIGHT_MIN: Final = "platform.edge_height.min"
HEIGHT_MAX: Final = "platform.edge_height.max"
OFFSET_MIN: Final = "platform.edge_offset.min"
OFFSET_MIN_CURVE: Final = "platform.edge_offset.min_curve"
EDGE_CODE: Final = "platform_edge"
EDGE_REACH_M: Final = 2.5
NOSE_M: Final = 0.1
FOOT_M: Final = 0.05  # how far off a platform's surface and plan the foot of what stands on it may lie
TOLERANCE_M: Final = 5e-4
STRAIGHT: Final = 1e-9  # 1/m: a smaller curvature is a straight
_READS: Final = frozenset({"alignment_design", "object", "corridor"})


@dataclass(frozen=True)
class Along:
    """A platform along a design: the ids it is reported with (none for one of the design's sections), and the
    edge's distance from the axis and height above the rail at each of its stations."""

    objects: tuple[str, ...]
    stations: np.ndarray
    offset: np.ndarray
    height: np.ndarray

    @property
    def s_from(self) -> float:
        return float(self.stations[0])

    @property
    def s_to(self) -> float:
        return float(self.stations[-1])

    @property
    def length(self) -> float:
        return self.s_to - self.s_from


def _edge(polygon: np.ndarray) -> tuple[float, float]:
    """The edge of a profile `(y, z)`: its distance from the axis and its height; NaN when nothing of the
    profile stands above the top of rail."""
    above = polygon[polygon[:, 1] > 0.0]
    if len(above) == 0:
        return np.nan, np.nan
    distance = np.abs(above[:, 0])
    nearest = float(distance.min())
    if above[:, 0].min() < 0.0 < above[:, 0].max():
        nearest = 0.0  # it lies across the axis
    return nearest, float(above[distance <= distance.min() + NOSE_M, 1].max())


def _of_object(ctx: Context, design_id: str, obj: CheckObject) -> Along | None:
    ev = ctx.view.evaluation(design_id)
    assert ev is not None and obj.profile is not None
    own = obj.profile.design_id == design_id
    s_from, s_to = (obj.profile.s_from, obj.profile.s_to) if own else obj.stations[design_id]
    alignment = ev.alignment
    s_from, s_to = max(s_from, alignment.station_start), min(s_to, alignment.station_end)
    if s_to <= s_from:
        return None
    stations = cut_stations(s_from, s_to)
    if own:
        offset, height = _edge(np.asarray(obj.profile.polygon, dtype=np.float64))
        count = len(stations)
        return Along((obj.id,), stations, np.full(count, offset), np.full(count, height))
    planes = Planes.of_frames(frames(alignment, stations))
    index, polygons = profile_sections(ctx, obj.profile, design_id, stations, planes)
    if index.size == 0:
        return None
    edges = np.array([_edge(polygon) for polygon in polygons])
    near = np.nan_to_num(edges[:, 0], nan=np.inf) <= EDGE_REACH_M
    if not near.any():
        return None
    return Along((obj.id,), stations[index][near], edges[near, 0], edges[near, 1])


def _track(section: CrossSection) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """The section's own track plane: the axis's `(offset, height)` at the top of rail, across and up."""
    across = np.array([np.cos(section.roll), np.sin(section.roll)])
    rails = [i for i, code in enumerate(section.code) if code == "rail_head"]
    points = np.column_stack([section.offset, section.height])
    centre = points[rails].mean(axis=0) if rails else np.zeros(2)
    if len(rails) >= 2:
        order = np.argsort(section.offset[rails])
        span = points[rails[order[-1]]] - points[rails[order[0]]]
        across = span / np.linalg.norm(span)
    return centre, across, np.array([-across[1], across[0]])


def _of_sections(ctx: Context, design_id: str) -> list[Along]:
    corridor = ctx.corridor(design_id)
    if corridor is None:
        return []
    found: list[Along] = []
    held: list[tuple[float, float, float]] = []

    def close() -> None:
        if len(held) >= 2:
            values = np.array(held)
            found.append(Along((), values[:, 0], values[:, 1], values[:, 2]))
        held.clear()

    for station, section in zip(corridor.stations, corridor.sections, strict=True):
        edges = [i for i, code in enumerate(section.code) if code == EDGE_CODE]
        if not edges or (held and float(station) <= held[-1][0]):
            close()
        if not edges:
            continue
        centre, across, up = _track(section)
        rel = np.column_stack([section.offset[edges], section.height[edges]]) - centre
        offset, height = np.abs(rel @ across), rel @ up
        nearest = int(np.argmin(offset))
        held.append((float(station), float(offset[nearest]), float(height[nearest])))
    close()
    return found


def along(ctx: Context, design_id: str) -> tuple[Along, ...]:
    """The platforms along a design, the objects first; worked out once per run."""
    key = ("platforms", design_id)
    if key not in ctx.cache:
        objects = [
            item
            for obj in near_objects(ctx, design_id, None)
            if obj.kind == PLATFORM and obj.profile is not None
            for item in (_of_object(ctx, design_id, obj),)
            if item is not None
        ]
        ctx.cache[key] = (*objects, *_of_sections(ctx, design_id))
    return ctx.cache[key]  # type: ignore[return-value]


def _top(polygon: np.ndarray, y: float) -> float:
    """The height of a profile's surface at `y` across the track; -inf beside it."""
    best = -np.inf
    for p, q in zip(polygon, np.roll(polygon, -1, axis=0), strict=True):
        low, high = min(p[0], q[0]), max(p[0], q[0])
        if low - TOLERANCE_M <= y <= high + TOLERANCE_M:
            share = 0.0 if high - low < TOLERANCE_M else (y - p[0]) / (q[0] - p[0])
            best = max(best, p[1] + share * (q[1] - p[1]), p[1] if high - low < TOLERANCE_M else -np.inf)
    return float(best)


def _foot(obj: CheckObject) -> np.ndarray:
    """The lowest corners of what an object stands on: of every part of it that comes down to its foot."""
    corners = obj.arrays.corners()
    low = corners[:, :, 2].min()
    points = corners[corners[:, :, 2].min(axis=1) <= low + FOOT_M].reshape(-1, 3)
    return points[points[:, 2] <= low + FOOT_M]


def _stands(ctx: Context, foot: np.ndarray, platform: CheckObject) -> bool:
    """Whether a foot lies on a platform object: inside its plan, at its surface."""
    profile = platform.profile
    ev = ctx.view.evaluation(profile.design_id) if profile is not None else None
    axis = projector(ctx, profile.design_id) if ev is not None and profile is not None else None
    if profile is None or ev is None or axis is None:
        return False
    s = axis.project(foot)[0]
    if s.min() < profile.s_from - FOOT_M or s.max() > profile.s_to + FOOT_M:
        return False
    fr = frames(ev.alignment, s)
    y, z = ((foot - fr.origin) * fr.left).sum(axis=1), ((foot - fr.origin) * fr.up).sum(axis=1)
    polygon = np.asarray(profile.polygon, dtype=np.float64)
    inside = y.min() >= polygon[:, 0].min() - FOOT_M and y.max() <= polygon[:, 0].max() + FOOT_M
    return bool(inside and abs(float(z.mean()) - _top(polygon, float(y.mean()))) <= FOOT_M)


def on_platform(ctx: Context, design_id: str) -> dict[str, tuple[CheckObject, Along | None]]:
    """The objects near a design that stand on a platform (T-304), by id, each with that platform's edge along
    this design; None when its edge does not turn to this track. Worked out once per run."""
    key = ("on_platform", design_id)
    if key in ctx.cache:
        return ctx.cache[key]  # type: ignore[return-value]
    near = near_objects(ctx, design_id, None)
    platforms = [obj for obj in near if obj.kind == PLATFORM and obj.profile is not None]
    sections = [item for item in along(ctx, design_id) if not item.objects]
    edges = {item.objects[0]: item for item in along(ctx, design_id) if item.objects}
    found: dict[str, tuple[CheckObject, Along | None]] = {}
    ev, axis = ctx.view.evaluation(design_id), projector(ctx, design_id)
    for obj in near if platforms or sections else ():
        if not obj.boxes or obj.kind in (PLATFORM, STRUCTURE):
            continue
        foot = _foot(obj)
        under = next((item for item in platforms if _stands(ctx, foot, item)), None)
        if under is not None:
            found[obj.id] = (obj, edges.get(under.id))
            continue
        for item in sections if ev is not None and axis is not None else ():
            s = axis.project(foot)[0]
            if s.min() < item.s_from - FOOT_M or s.max() > item.s_to + FOOT_M:
                continue
            fr = frames(ev.alignment, s)
            y = np.abs(((foot - fr.origin) * fr.left).sum(axis=1))
            up = float(
                (((foot - fr.origin) * fr.up).sum(axis=1) - np.interp(s, item.stations, item.height)).mean()
            )
            if abs(up) <= FOOT_M and np.all(y >= np.interp(s, item.stations, item.offset) - FOOT_M):
                found[obj.id] = (obj, item)
                break
    ctx.cache[key] = found
    return found


def runs(mask: np.ndarray) -> Iterator[tuple[int, int]]:
    """The first and last index of each run of consecutive `True` values."""
    edges = np.diff(np.concatenate([[0], mask.astype(np.int8), [0]]))
    for first, after in zip(np.flatnonzero(edges == 1), np.flatnonzero(edges == -1), strict=True):
        yield int(first), int(after) - 1


def _held(
    ctx: Context,
    check: str,
    design_id: str,
    item: Along,
    values: np.ndarray,
    where: np.ndarray,
    limit_name: str,
    *,
    least: bool,
    bound: str,
) -> Iterator[Issue]:
    """One issue per run of the stations `where` whose value is beyond the limit."""
    mode, speed = ctx.view.mode(design_id), band_speed(ctx, design_id)
    limit = ctx.given(limit_name, mode, speed)
    if limit is None:
        return
    rule = ctx.rule(limit_name, mode, speed)
    known = np.flatnonzero(where & np.isfinite(values))
    if known.size:
        near = known[int(np.argmin(values[known]) if least else np.argmax(values[known]))]
        place = {"design": design_id, "s_from": item.stations[near]}
        ctx.measured(check, rule, values[near], limit, least=least, unit="m", **place)
    with np.errstate(invalid="ignore"):
        beyond = where & ((values < limit - TOLERANCE_M) if least else (values > limit + TOLERANCE_M))
    for first, last in runs(beyond):
        window = values[first : last + 1]
        worst = first + int(np.argmin(window) if least else np.argmax(window))
        yield Issue.make(
            check,
            FAMILY,
            objects=(*item.objects, design_id),
            s_from=float(item.stations[first]),
            s_to=float(item.stations[last]),
            value=float(values[worst]),
            limit=limit,
            unit="m",
            args={
                "design": design_id,
                "at": float(item.stations[worst]),
                "bound": bound,
                **({"object": item.objects[0]} if item.objects else {}),
            },
            rule=rule,
        )


def _height(ctx: Context, design_id: str) -> Iterator[Issue]:
    for item in along(ctx, design_id):
        everywhere = np.ones(len(item.stations), dtype=bool)
        for name, least, bound in ((HEIGHT_MIN, True, "min"), (HEIGHT_MAX, False, "max")):
            yield from _held(
                ctx, HEIGHT_CHECK, design_id, item, item.height, everywhere, name, least=least, bound=bound
            )


def _offset(ctx: Context, design_id: str) -> Iterator[Issue]:
    ev = ctx.view.evaluation(design_id)
    assert ev is not None
    mode, speed = ctx.view.mode(design_id), band_speed(ctx, design_id)
    has_curve = ctx.given(OFFSET_MIN_CURVE, mode, speed) is not None
    for item in along(ctx, design_id):
        curved = np.abs(ev.alignment.horizontal.curvature(item.stations)) > STRAIGHT
        for name, where, bound in (
            (OFFSET_MIN, ~curved if has_curve else np.ones(len(curved), dtype=bool), "straight"),
            (OFFSET_MIN_CURVE, curved, "curve"),
        ):
            yield from _held(
                ctx, OFFSET_CHECK, design_id, item, item.offset, where, name, least=True, bound=bound
            )


HEIGHT = register(
    Check(HEIGHT_CHECK, FAMILY, _READS, (HEIGHT_MIN, HEIGHT_MAX), False, _height, optional=True)
)
OFFSET = register(
    Check(OFFSET_CHECK, FAMILY, _READS, (OFFSET_MIN, OFFSET_MIN_CURVE), False, _offset, optional=True)
)
