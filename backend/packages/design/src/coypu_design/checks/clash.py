"""The clash check (T-203, family `clash`, span-local): two objects that overlap by more than
`clash.tolerance`.

**Pairs.** The broad phase buckets objects by station: on each design, the objects with a station range there
are swept in station order, and two whose ranges meet are a candidate pair. A pair is checked on the first
design (in the view's order) both have a range on, so it is found once, and its issue's station range is the
overlap of the two ranges there. Objects that share no design (one with no station, or two near different
designs) are paired through a world grid of `GRID_M` cells, once, in a full run; their issues have no station
range.

**The narrow phase** is exact:
- box against box: the separating-axis test over all 15 axes (`objects.box_penetration`), whose smallest
  overlap is the depth of the penetration; two objects' boxes are first tested by their bounds;
- a box against a profile, or a profile against a profile: through cross-sections on the profile's design at
  every `CUT_STEP_M` or less over the stations both occupy (and at each box centre), the depth being how far
  either section enters the other (`objects.signed_distance`).

**No issue** when the penetration is at most `clash.tolerance`, when the two share a `group` (the parts of one
assembly instance, or the outputs of one generator), when either lists the other in its `contacts`, or when
one is meant to stand on the track the other, a bridge, carries (`CheckObject.on_track`).

The issue's objects are both objects, its value the penetration in metres and its limit the tolerance.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from typing import Final

import numpy as np

from coypu_design.checks.clearance import (
    OVERLAP_EPS_M,
    band_speed,
    centre_stations,
    near_ranges,
    profile_sections,
)
from coypu_design.checks.issues import Issue
from coypu_design.checks.objects import (
    PROFILE_SAMPLE_M,
    CheckObject,
    LazyStations,
    Planes,
    box_penetration,
    box_spans,
    concat,
    convex_depth,
    cut_box,
    cut_stations,
    is_convex,
    section_depths,
    signed_distance,
)
from coypu_design.checks.registry import Check, Context, register
from coypu_design.structures.schema import BRIDGE
from coypu_kernel.lrs import frames

FAMILY: Final = "clashes"  # D31's family, as ADR 0021 and the client's family filter name it
CHECK: Final = "clash.objects"
KEY: Final = "checks.clash"
TOLERANCE: Final = "clash.tolerance"
GRID_M: Final = 25.0
BOUNDS_MARGIN_M: Final = 0.01
NO_DESIGN: Final = ""
ANYWHERE: Final = ((-np.inf,) * 3, (np.inf,) * 3)  # the bounds of what has none: they meet all others


def excluded(a: CheckObject, b: CheckObject) -> bool:
    """Whether a pair is meant to touch: one group, one lists the other as a contact, or one stands on the
    track the other carries."""
    if a.group is not None and a.group == b.group:
        return True
    return b.id in a.contacts or a.id in b.contacts or _carries(a, b) or _carries(b, a)


def _carries(bridge: CheckObject, item: CheckObject) -> bool:
    """Whether a bridge's deck carries the track an item is meant to stand on."""
    return (
        item.on_track is not None
        and bridge.category == BRIDGE
        and bridge.profile is not None
        and bridge.profile.design_id == item.on_track
    )


def _order(ctx: Context) -> dict[str, int]:
    key = ("design order",)
    found = ctx.cache.get(key)
    if found is None:
        found = {design_id: i for i, design_id in enumerate(ctx.view.design_ids())}
        ctx.cache[key] = found
    return found  # type: ignore[return-value]


def home(ctx: Context, a: CheckObject, b: CheckObject) -> str | None:
    """The design a pair is checked on: the first both have a station range on; None when they share none."""
    for design_id in _order(ctx):
        if design_id in a.stations and design_id in b.stations:
            return design_id
    return None


def _aabb_overlap(a: CheckObject, b: CheckObject, tolerance: float, ctx: Context | None = None) -> bool:
    """Whether two objects' bounds overlap by more than `tolerance` on every axis: a penetration is never
    deeper than the overlap of the bounds along any axis. A profile's bounds are its sampled sections' grown
    by what the track can do between two samples (`profile_bounds`); without `ctx` a profile always
    overlaps."""
    ba = a.aabb if a.boxes or ctx is None else profile_bounds(ctx, a)
    bb = b.aabb if b.boxes or ctx is None else profile_bounds(ctx, b)
    if ba is None or bb is None:
        return True
    overlap = np.minimum(ba[1], bb[1]) - np.maximum(ba[0], bb[0])
    return bool(np.all(overlap > tolerance))


def profile_bounds(ctx: Context, obj: CheckObject) -> np.ndarray | None:
    """The axis-aligned bounds of a swept profile in project coordinates: its polygon at its ends and every
    `PROFILE_SAMPLE_M` between them, grown by the most a section can move between two samples (the sagitta
    of its farthest point's path over a step, and the polygon's reach times the change of roll and pitch,
    with a vertical curve's sagitta in `BOUNDS_MARGIN_M`); None when its design has no alignment. Kept with
    the object's station ranges."""
    profile = obj.profile
    stations = obj.stations
    if profile is None:
        return None
    if isinstance(stations, LazyStations) and stations.bounds is not None:
        return stations.bounds
    ev = ctx.view.evaluation(profile.design_id)
    if ev is None:
        return None
    s = cut_stations(profile.s_from, profile.s_to, step=PROFILE_SAMPLE_M)
    s = np.clip(s, ev.alignment.station_start, ev.alignment.station_end)
    fr = frames(ev.alignment, s)
    polygon = np.asarray(profile.polygon, dtype=np.float64)
    world = (
        fr.origin[:, None, :]
        + polygon[None, :, :1] * fr.left[:, None, :]
        + polygon[None, :, 1:] * fr.up[:, None, :]
    ).reshape(-1, 3)
    reach = float(np.max(np.hypot(polygon[:, 0], polygon[:, 1])))
    step = float(np.max(np.diff(s))) if len(s) > 1 else 0.0
    roll = float(np.max(np.abs(np.diff(fr.roll)))) if len(s) > 1 else 0.0
    kappa = float(np.max(np.abs(fr.curvature)))
    pitch = float(np.max(np.abs(np.diff(fr.pitch)))) if len(s) > 1 else 0.0
    grow = step * step / 8.0 * kappa * (1.0 + reach * kappa) + reach * (roll + pitch) + BOUNDS_MARGIN_M
    bounds = np.stack([world.min(axis=0) - grow, world.max(axis=0) + grow])
    if isinstance(stations, LazyStations):
        stations.bounds = bounds
    return bounds


def _box_pairs(pairs: Sequence[tuple[CheckObject, CheckObject]], tolerance: float) -> np.ndarray:
    """The penetration of each pair of box objects, the deepest over their box pairs, in one vectorised test;
    minus infinity where no two boxes' bounds overlap by more than `tolerance`, since a penetration is never
    deeper than that. A wire with its droppers and a mast have many boxes, of which few come near."""
    out = np.full(len(pairs), -np.inf)
    if not pairs:
        return out
    items = {id(obj): obj for pair in pairs for obj in pair}
    index = {key: k for k, key in enumerate(items)}
    arrays = concat([obj.arrays for obj in items.values()])
    counts = np.array([len(obj.arrays) for obj in items.values()], dtype=np.int64)
    starts = np.cumsum(counts) - counts
    first = np.array([index[id(a)] for a, _b in pairs], dtype=np.int64)
    second = np.array([index[id(b)] for _a, b in pairs], dtype=np.int64)
    sizes = counts[first] * counts[second]
    owner = np.repeat(np.arange(len(pairs)), sizes)
    q = np.arange(int(sizes.sum())) - np.repeat(np.cumsum(sizes) - sizes, sizes)
    per = counts[second][owner]
    a, b = starts[first][owner] + q // per, starts[second][owner] + q % per
    reach = np.abs(arrays.axes * arrays.half[:, :, None]).sum(axis=1)
    apart = np.abs(arrays.centres[a] - arrays.centres[b])
    near = np.flatnonzero((reach[a] + reach[b] - apart > tolerance).all(axis=1))
    np.maximum.at(out, owner[near], box_penetration(arrays.take(a[near]), arrays.take(b[near])))
    return out


def _profile_stations(ctx: Context, profile_obj: CheckObject, other: CheckObject) -> np.ndarray | None:
    """The stations an object and a profile are cut at on the profile's design: over the stations both
    occupy there, every `CUT_STEP_M` or less and at each box centre; None when they share none."""
    profile = profile_obj.profile
    assert profile is not None
    design_id = profile.design_id
    span = other.stations.get(design_id)
    if ctx.view.evaluation(design_id) is None or span is None:
        return None
    lo, hi = max(span[0], profile.s_from), min(span[1], profile.s_to)
    if hi < lo - OVERLAP_EPS_M:
        return None
    return cut_stations(lo, max(hi, lo), centre_stations(ctx, design_id, other))


def _profile_depths(
    ctx: Context, pairs: Sequence[tuple[CheckObject, CheckObject]], tolerance: float
) -> list[float]:
    """The deepest overlap of each pair of an object and a profile (the profile first), through sections on
    the profile's design over the stations both occupy there; minus infinity when they share none. The
    sections of every pair on one design come from one call of `lrs.frames`."""
    stations = [_profile_stations(ctx, a, b) for a, b in pairs]
    planes: list[Planes | None] = [None] * len(pairs)
    by_design: dict[str, list[int]] = {}
    for index, ((a, _b), found) in enumerate(zip(pairs, stations, strict=True)):
        if found is not None and a.profile is not None:
            by_design.setdefault(a.profile.design_id, []).append(index)
    for design_id, indices in by_design.items():
        ev = ctx.view.evaluation(design_id)
        assert ev is not None
        joined = np.concatenate([stations[i] for i in indices])  # type: ignore[misc]
        every = Planes.of_frames(frames(ev.alignment, joined))
        start = 0
        for i in indices:
            count = len(stations[i])  # type: ignore[arg-type]
            planes[i] = every.take(np.arange(start, start + count))
            start += count
    out = []
    for (a, b), found, plane in zip(pairs, stations, planes, strict=True):
        ctx.checkpoint()
        if found is None or plane is None:
            out.append(-np.inf)
        else:
            out.append(_profile_depth(ctx, a, b, found, plane, tolerance))
    return out


def _profile_depth(
    ctx: Context,
    profile_obj: CheckObject,
    other: CheckObject,
    stations: np.ndarray,
    planes: Planes,
    tolerance: float,
) -> float:
    """The deepest overlap of an object with a profile through its sections at `stations` (`planes`) of the
    profile's design."""
    profile = profile_obj.profile
    assert profile is not None
    design_id = profile.design_id
    polygon = np.asarray(profile.polygon, dtype=np.float64)
    p_lo, p_hi = polygon.min(axis=0), polygon.max(axis=0)
    p_centre, p_half = (p_lo + p_hi) / 2.0, (p_hi - p_lo) / 2.0
    convex = is_convex(polygon)
    deepest = -np.inf
    if other.boxes:
        hit, centre, reach = box_spans(other.arrays, planes)
        boxes, cuts = np.nonzero(hit & (_rect_overlap(centre, reach, p_centre, p_half) > tolerance))
        if boxes.size == 0:
            return deepest
        if convex:
            return float(section_depths(other.arrays, planes, boxes, cuts, polygon).max())
        corners = other.arrays.corners()
        for box, station in zip(boxes, cuts, strict=True):
            section = cut_box(corners[box], planes, int(station))
            if section is not None:
                deepest = max(deepest, _section_depth(section, polygon, convex))
    elif other.profile is not None:
        _index, sections = profile_sections(ctx, other.profile, design_id, stations, planes)
        if other.profile.design_id == design_id:
            sections = sections[:1]  # the same polygon at every station
        for section in sections:
            s_lo, s_hi = section.min(axis=0), section.max(axis=0)
            if float(_rect_overlap((s_lo + s_hi) / 2.0, (s_hi - s_lo) / 2.0, p_centre, p_half)) > tolerance:
                deepest = max(deepest, _section_depth(section, polygon, convex and is_convex(section)))
    return deepest


def _rect_overlap(centre: np.ndarray, reach: np.ndarray, other: np.ndarray, half: np.ndarray) -> np.ndarray:
    """How far rectangles `centre ± reach` (..., 2) overlap the rectangle `other ± half` along their less
    overlapping axis (negative when apart): no section of the one enters a section of the other deeper."""
    return (reach + half - np.abs(centre - other)).min(axis=-1)


def _section_depth(section: np.ndarray, polygon: np.ndarray, convex: bool) -> float:
    """How deep a convex section enters a polygon: the separating-axis depth when the polygon is convex too
    (as two boxes are measured), else the deepest boundary point of either inside the other."""
    if convex and len(section) >= 3:
        return convex_depth(section, polygon)
    return -signed_distance(section, polygon)


def _profile_first(a: CheckObject, b: CheckObject) -> tuple[CheckObject, CheckObject]:
    return (a, b) if a.profile is not None else (b, a)


def _issue(
    a: CheckObject, b: CheckObject, design_id: str, depth: float, tolerance: float, rule: str = ""
) -> Issue:
    first, second = sorted((a.id, b.id))
    s_from = s_to = None
    if design_id != NO_DESIGN:
        ra, rb = a.stations[design_id], b.stations[design_id]
        s_from = max(ra[0], rb[0])
        s_to = max(s_from, min(ra[1], rb[1]))
    return Issue.make(
        CHECK,
        FAMILY,
        objects=(first, second),
        s_from=s_from,
        s_to=s_to,
        value=depth,
        limit=tolerance,
        unit="m",
        args={"design": design_id, "a": first, "b": second},
        key=KEY,
        rule=rule,
    )


def _candidates(
    ctx: Context, design_id: str, intervals: Sequence[tuple[float, float]] | None, tolerance: float
) -> list[tuple[CheckObject, CheckObject]]:
    """The pairs checked on the design: their station ranges there meet (both meeting the span, on a span) and
    so do their bounds (`_aabb_overlap`). The ranges and the bounds are compared in one go, since of the many
    pairs beside each other along a track few come near."""
    near, ranges = near_ranges(ctx, design_id, intervals)
    order = sorted(range(len(near)), key=lambda i: (ranges[i, 0], near[i].id))
    near, ranges = [near[i] for i in order], ranges[order]
    last = np.searchsorted(ranges[:, 0], ranges[:, 1] + OVERLAP_EPS_M, side="right")
    count = np.maximum(last - np.arange(len(near)) - 1, 0)
    first = np.repeat(np.arange(len(near)), count)
    second = first + 1 + np.arange(len(first)) - np.repeat(np.cumsum(count) - count, count)
    bounds = np.empty((len(near), 2, 3))
    for i, obj in enumerate(near):
        found = obj.aabb if obj.boxes else profile_bounds(ctx, obj)
        bounds[i] = ANYWHERE if found is None else found
    overlap = np.minimum(bounds[first, 1], bounds[second, 1]) - np.maximum(
        bounds[first, 0], bounds[second, 0]
    )
    meet = (overlap > tolerance).all(axis=1) & (ranges[second, 1] >= ranges[first, 0] - OVERLAP_EPS_M)
    met = [(near[i], near[j]) for i, j in zip(first[meet], second[meet], strict=True)]
    return [pair for pair in met if home(ctx, *pair) == design_id and not excluded(*pair)]


def _grid_pairs(ctx: Context) -> list[tuple[CheckObject, CheckObject]]:
    """The pairs of box objects that share no design, found through a world grid."""
    cells: dict[tuple[int, int], list[int]] = {}
    boxed = [obj for obj in ctx.objects() if obj.aabb is not None]
    for index, obj in enumerate(boxed):
        bounds = obj.aabb
        assert bounds is not None
        lo = np.floor(bounds[0, :2] / GRID_M).astype(int)
        hi = np.floor(bounds[1, :2] / GRID_M).astype(int)
        for x in range(lo[0], hi[0] + 1):
            for y in range(lo[1], hi[1] + 1):
                cells.setdefault((x, y), []).append(index)
    seen: set[tuple[int, int]] = set()
    pairs: list[tuple[CheckObject, CheckObject]] = []
    for members in cells.values():
        for i, first in enumerate(members):
            for second in members[i + 1 :]:
                key = (min(first, second), max(first, second))
                if key in seen:
                    continue
                seen.add(key)
                a, b = boxed[key[0]], boxed[key[1]]
                if home(ctx, a, b) is None and not excluded(a, b):
                    pairs.append((a, b))
    return pairs


def _first_design(ctx: Context) -> str | None:
    return next((d for d in ctx.view.design_ids() if ctx.view.evaluation(d) is not None), None)


def _clash(ctx: Context, design_id: str) -> Iterator[Issue]:
    if len(ctx.objects()) < 2:
        return  # fewer than two objects cannot clash, so no limit is missed
    mode = ctx.view.mode(design_id)
    speed = band_speed(ctx, design_id)
    tolerance = ctx.limit(CHECK, TOLERANCE, mode, speed)
    if tolerance is None:
        return
    rule = ctx.rule(TOLERANCE, mode, speed)
    ctx.applied(CHECK, rule)
    pairs = _candidates(ctx, design_id, ctx.intervals(design_id), tolerance)
    boxed = [(a, b) for a, b in pairs if a.boxes and b.boxes]
    for (a, b), depth in zip(boxed, _box_pairs(boxed, tolerance), strict=True):
        if depth > tolerance:
            yield _issue(a, b, design_id, float(depth), tolerance, rule)
    swept = [(a, b) for a, b in pairs if not (a.boxes and b.boxes)]
    for (a, b), depth in zip(
        swept, _profile_depths(ctx, [_profile_first(a, b) for a, b in swept], tolerance), strict=True
    ):
        if depth > tolerance:
            yield _issue(a, b, design_id, depth, tolerance, rule)
    if ctx.span is None and design_id == _first_design(ctx):
        grid = [(a, b) for a, b in _grid_pairs(ctx) if _aabb_overlap(a, b, tolerance)]
        for (a, b), depth in zip(grid, _box_pairs(grid, tolerance), strict=True):
            if depth > tolerance:
                yield _issue(a, b, NO_DESIGN, float(depth), tolerance, rule)


CLASH = register(Check(CHECK, FAMILY, frozenset({"object", "structure"}), (TOLERANCE,), True, _clash))
