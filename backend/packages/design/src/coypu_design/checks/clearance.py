"""The gauge check (T-203, family `clearance`, span-local): an object that comes closer to a track's structure
gauge than `clearance.min`, or enters it.

**The outline** is the pack's `gauges` entry that `gauge.default` names for the design's mode, a closed
polygon `(y, z)` in the track frame (y across, left positive; z up from the top of rail). On a curve it is
widened by `gauge.widening`, an expression of the radius `R`, on each side (`objects.widened`); a pack without
it uses the outline as it is, and each issue says so (`args.widened` 0). The band is chosen by the design's
line speed, else by the speed of a straight (the highest band's), as the alignment checks choose it on a
straight.

**Every station goes through the one frame function.** For each design and each object within `NEAR_M` of its
axis, the object is cut by the plane normal to the track at stations along its range there: its ends, every
`CUT_STEP_M` or less between them, and the station of each box's centre. The planes and their `(y, z)` axes
are `lrs.frames`' tangent, `left` and `up`, cant included; nothing else here applies cant. A profile on this
design is its own polygon, and a profile on another design is carried across through that design's frames.

**The object's own outline (T-292).** An object is measured by the convex outline of each of its primitives
(`solids.Hull`), not by their boxes: a skew ramp is cut as the skew plate it is, a post as the prism of its
sides. The boxes are the first test: a rectangle test (`objects.rect_gap`) leaves out those that cannot come
within the clearance before any cut is made. Each solid left is also cut where its corners lie along the
track, and where its distance can be less than at the stations cut so far (`solids.refined`), so the value is
the least distance along the whole object to `solids.SEARCH_M`, between two regular stations too.

**An issue** is raised where the section's signed distance to the outline (`objects.signed_distance`, negative
inside) is below `clearance.min`. Neighbouring stations that infringe merge into one station range, and its
value is the smallest distance there.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from functools import cached_property
from typing import Final

import numpy as np

from coypu_design.checks import speed as speeds
from coypu_design.checks.issues import Issue
from coypu_design.checks.measure import Solids
from coypu_design.checks.objects import (
    CUT_STEP_M,
    PLATFORM,
    CheckObject,
    LazyStations,
    Planes,
    Projector,
    SweptProfile,
    box_stations,
    concat,
    cut_stations,
    pair_spans,
    pairs_near,
    prefetch,
    rect_gap,
    signed_distance,
    widened,
)
from coypu_design.checks.registry import Check, Context, register
from coypu_design.checks.solids import convex_gap, convex_parts
from coypu_design.rules.pack import Widening
from coypu_design.rules.schema import GAUGE_DEFAULT
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.lrs import frames

FAMILY: Final = "clearance"
CHECK: Final = "clearance.gauge"
KEY: Final = "checks.gauge_infringement"
CLEARANCE: Final = "clearance.min"
PLATFORM_EDGE: Final = "platform.edge_offset.min"
PLATFORM_LEVEL: Final = "platform.height_above_rail_m"
PLATFORM_OVER_M: Final = 0.01
OVERLAP_EPS_M: Final = 1e-6
CURVED: Final = 1e-12  # 1/m: a smaller curvature is a straight, which is not widened
WIDENINGS_KEPT: Final = 1 << 16  # widenings kept per expression across runs


# --- what the gauge and clash checks share ------------------------------------------------------------------


def projector(ctx: Context, design_id: str) -> Projector | None:
    """The projector of a design's axis, kept for the run, and across runs in the memo while its alignment is
    the same."""
    ev = ctx.view.evaluation(design_id)
    if ev is None:
        return None
    alignment = ev.alignment
    key = ("projector", design_id)
    found = ctx.cache.get(key)
    if isinstance(found, Projector) and found.alignment is alignment:
        return found
    kept = None if ctx.memo is None else ctx.memo.get(key)
    if isinstance(kept, Projector) and kept.alignment is alignment:
        made = kept
    else:
        made = Projector(alignment)
        if ctx.memo is not None:
            ctx.memo[key] = made
    ctx.cache[key] = made
    return made


def band_speed(ctx: Context, design_id: str) -> float | None:
    """The speed that chooses the band of an object check on a design: its line speed, else a straight's."""
    line = ctx.view.line_speed_kmh(design_id)
    if line is not None:
        return line
    ev = ctx.view.evaluation(design_id)
    pack = ctx.pack(ctx.view.mode(design_id))
    if ev is None or pack is None:
        return None
    return speeds.curve_speed(pack, ctx.view.mode(design_id), None, 0.0, ev.design.base_mm)


def level_at(alignment: Alignment, station: float) -> float:
    """The height of the top of rail (or of the road) on the profile at one station."""
    return float(alignment.vertical.elevation(np.array([station], dtype=np.float64))[0])


def meets(stations: tuple[float, float], intervals: Sequence[tuple[float, float]] | None) -> bool:
    if intervals is None:
        return True
    a, b = stations
    return any(a <= hi + OVERLAP_EPS_M and b >= lo - OVERLAP_EPS_M for lo, hi in intervals)


def near_objects(
    ctx: Context, design_id: str, intervals: Sequence[tuple[float, float]] | None
) -> list[CheckObject]:
    """The objects with a station range on a design that meets `intervals` (all of them for a full run), in
    the view's order."""
    return near_ranges(ctx, design_id, intervals)[0]


def near_ranges(
    ctx: Context, design_id: str, intervals: Sequence[tuple[float, float]] | None
) -> tuple[list[CheckObject], np.ndarray]:
    """`near_objects` with their station ranges on the design (n, 2). The objects near each design, and their
    ranges as arrays, are kept in the memo while the view's objects are the same ones."""
    items = ctx.objects()
    key = ("near", design_id)
    held = ctx.cache.get(key)
    if held is None and ctx.memo is not None:
        kept = ctx.memo.get(key)
        if isinstance(kept, tuple) and kept[0] is items:
            held = kept[1]
    if held is None:
        prefetch(items, design_id)
        chosen = [obj for obj in items if obj.stations.get(design_id) is not None]
        ranges = np.array([obj.stations[design_id] for obj in chosen], dtype=np.float64).reshape(-1, 2)
        held = (chosen, ranges)
        if ctx.memo is not None:
            ctx.memo[key] = (items, held)
    ctx.cache[key] = held
    chosen, ranges = held  # type: ignore[misc]
    if intervals is None:
        return list(chosen), ranges
    mask = np.zeros(len(chosen), dtype=bool)
    for lo, hi in intervals:
        mask |= (ranges[:, 0] <= hi + OVERLAP_EPS_M) & (ranges[:, 1] >= lo - OVERLAP_EPS_M)
    return [chosen[i] for i in np.flatnonzero(mask)], ranges[mask]


def centre_stations(ctx: Context, design_id: str, obj: CheckObject) -> np.ndarray:
    """The station of each of an object's box centres on a design (none for a profile)."""
    stations = obj.stations
    if isinstance(stations, LazyStations) and stations.range_on(design_id) is not None:
        return stations.centres.get(design_id, np.zeros(0))
    found = projector(ctx, design_id)
    if found is None or not obj.boxes:
        return np.zeros(0)
    return box_stations(obj.arrays, found).centre


def profile_sections(
    ctx: Context, profile: SweptProfile, design_id: str, stations: np.ndarray, planes: Planes
) -> tuple[np.ndarray, np.ndarray]:
    """A profile's polygon at each of a design's `stations` where the profile stands: the indices of those
    stations, and the polygons `(y, z)` in `planes`' frame there (stations, vertices, 2). On its own design it
    is its own polygon; on another design, the polygon at the station the plane's origin projects to, carried
    across through the profile design's frames."""
    polygon = np.asarray(profile.polygon, dtype=np.float64)
    lo, hi = profile.s_from - OVERLAP_EPS_M, profile.s_to + OVERLAP_EPS_M
    none = (np.zeros(0, dtype=np.int64), np.zeros((0, len(polygon), 2)))
    if profile.design_id == design_id:
        keep = np.flatnonzero((stations >= lo) & (stations <= hi))
        return keep, np.broadcast_to(polygon, (len(keep), *polygon.shape))
    own = projector(ctx, profile.design_id)
    if own is None or len(stations) == 0:
        return none
    mapped, _offset, along, _heading, _kappa = own.project(planes.origin[:, :2])
    keep = np.flatnonzero((mapped >= lo) & (mapped <= hi) & (np.abs(along) <= OVERLAP_EPS_M))
    if keep.size == 0:
        return none
    own_planes = Planes.of_frames(frames(own.alignment, mapped[keep]))
    world = (
        own_planes.origin[:, None, :]
        + polygon[None, :, :1] * own_planes.left[:, None, :]
        + polygon[None, :, 1:] * own_planes.up[:, None, :]
    )
    rel = world - planes.origin[keep][:, None, :]
    left = planes.left[keep][:, None, :]
    up = planes.up[keep][:, None, :]
    return keep, np.stack([(rel * left).sum(axis=-1), (rel * up).sum(axis=-1)], axis=-1)


# --- the gauge check ----------------------------------------------------------------------------------------


class _Outline:
    """The gauge outline of one design, widened per station by `gauge.widening` when the pack has it."""

    def __init__(
        self, outline: np.ndarray, widening: Widening | None, kept: dict[float, float] | None = None
    ) -> None:
        self.outline = outline
        self.widening = widening
        self._by_kappa: dict[float, float] = {} if kept is None else kept
        self.lo = outline.min(axis=0)
        self.hi = outline.max(axis=0)

    def widening_at(self, kappa: float) -> float:
        if self.widening is None or abs(kappa) < CURVED:
            return 0.0
        key = abs(kappa)
        found = self._by_kappa.get(key)
        if found is None:
            found = self.widening.at(1.0 / key)
            if len(self._by_kappa) >= WIDENINGS_KEPT:
                self._by_kappa.clear()
            self._by_kappa[key] = found
        return found

    def widths(self, kappa: np.ndarray) -> np.ndarray:
        """`widening_at` of each curvature, each distinct one worked out once."""
        if self.widening is None or len(kappa) == 0:
            return np.zeros(len(kappa))
        size = np.abs(kappa)
        values, inverse = np.unique(size, return_inverse=True)
        return np.array([self.widening_at(float(k)) for k in values])[inverse.reshape(-1)]

    def at(self, kappa: float) -> np.ndarray:
        return widened(self.outline, self.widening_at(kappa))

    def distances(self, polygon: np.ndarray, kappa: float) -> np.ndarray:
        """The signed distance of a section from the outline where the curvature is `kappa`, then from each of
        the outline's convex parts."""
        outline = self.at(kappa)
        gaps = [convex_gap(polygon, outline[part]) for part in self.parts]
        if min(gaps) > 0.0:
            return np.array([min(gaps), *gaps])
        return np.array([min(signed_distance(polygon, outline), 0.0), *gaps])

    @cached_property
    def parts(self) -> list[np.ndarray]:
        return convex_parts(self.outline)

    def bounds(self, widening: float) -> tuple[np.ndarray, np.ndarray]:
        grow = np.array([widening, 0.0])
        return self.lo - grow, self.hi + grow


@dataclass(frozen=True)
class _Cuts:
    """The stations box objects are cut at on one design, all objects' together in object order: `owner[i]`
    is the object of station `stations[i]`, and object k's stations are `starts[k]:starts[k + 1]`."""

    stations: np.ndarray
    owner: np.ndarray
    starts: np.ndarray


def _cuts(ctx: Context, design_id: str, items: Sequence[CheckObject]) -> _Cuts:
    """Each object's ends and every `CUT_STEP_M` or less between them, and its boxes' centres inside."""
    ranges = np.array([obj.stations[design_id] for obj in items], dtype=np.float64).reshape(-1, 2)
    length = ranges[:, 1] - ranges[:, 0]
    steps = np.maximum(1, np.ceil(length / CUT_STEP_M - 1e-12)).astype(np.int64)
    steps = np.where(length > 0.0, steps, 0)
    count = steps + 1
    owner = np.repeat(np.arange(len(items)), count)
    first = np.repeat(np.cumsum(count) - count, count)
    j = np.arange(len(owner)) - first
    fraction = np.divide(
        j, np.repeat(steps, count), out=np.zeros(len(owner)), where=np.repeat(steps, count) > 0
    )
    base = ranges[owner, 0] + fraction * length[owner]
    base = np.where(j == np.repeat(steps, count), ranges[owner, 1], base)
    extra_s, extra_owner = [base], [owner]
    for k, obj in enumerate(items):
        centres = centre_stations(ctx, design_id, obj)
        inside = centres[(centres >= ranges[k, 0]) & (centres <= ranges[k, 1])]
        if inside.size:
            extra_s.append(inside)
            extra_owner.append(np.full(inside.size, k))
    stations = np.concatenate(extra_s)
    owners = np.concatenate(extra_owner)
    order = np.lexsort((stations, owners))
    stations, owners = stations[order], owners[order]
    starts = np.searchsorted(owners, np.arange(len(items) + 1))
    return _Cuts(stations, owners, starts)


def _box_distances(
    ctx: Context, design_id: str, items: Sequence[CheckObject], outline: _Outline, clearance: float
) -> tuple[_Cuts, np.ndarray]:
    """The stations box objects are cut at on a design, and the signed distance of each section to the outline
    (inf where nothing of the object comes within the clearance, or nothing of it is cut). Every object's
    regular stations go through one call of `lrs.frames`. One rectangle test over every box and station, then
    the floor of each solid left (`measure.Solids`), leave the few that are cut, there and where each is
    nearest."""
    ev = ctx.view.evaluation(design_id)
    assert ev is not None
    cuts = _cuts(ctx, design_id, items)
    fr = frames(ev.alignment, cuts.stations)
    planes = Planes.of_frames(fr)
    kappa = fr.curvature
    widths = outline.widths(kappa)
    arrays = concat([obj.arrays for obj in items])
    box_counts = np.array([len(obj.arrays) for obj in items], dtype=np.int64)
    box_starts = np.cumsum(box_counts) - box_counts
    station_counts = np.diff(cuts.starts)
    pairs = box_counts * station_counts
    pair_owner = np.repeat(np.arange(len(items)), pairs)
    q = np.arange(int(pairs.sum())) - np.repeat(np.cumsum(pairs) - pairs, pairs)
    per = station_counts[pair_owner]
    boxes = box_starts[pair_owner] + q // per
    stations = cuts.starts[pair_owner] + q % per
    # A wire over the track is long and has many boxes, none near the outline: a point beside the outline or
    # over it within the clearance is no higher than `top`, by the rail, and what the cant and the grade tilt.
    half_width = float(np.abs([outline.lo[0], outline.hi[0]]).max())
    side = half_width + float(widths.max(initial=0.0)) + clearance
    top = planes.origin[:, 2] + side * np.abs(planes.left[:, 2]) + outline.hi[1] + clearance
    foot = arrays.centres[:, 2] - np.abs(arrays.axes[:, :, 2] * arrays.half).sum(axis=1)
    low = np.flatnonzero(foot[boxes] <= top[stations])
    pair_owner, boxes, stations = pair_owner[low], boxes[low], stations[low]
    close = pairs_near(arrays, planes, boxes, stations)
    pair_owner, boxes, stations = pair_owner[close], boxes[close], stations[close]
    hit, centre, reach = pair_spans(arrays, planes, boxes, stations)
    grow = np.stack([widths[stations], np.zeros(len(stations))], axis=1)
    gap = rect_gap(centre, reach, outline.lo[None, :] - grow, outline.hi[None, :] + grow)
    distance = np.full(len(kappa), np.inf)
    chosen = np.flatnonzero(hit & (gap <= clearance))  # a box the outline meets counts at a zero clearance
    if chosen.size == 0:
        return cuts, distance
    axis = projector(ctx, design_id)
    assert axis is not None
    near = np.unique(boxes[chosen])
    solids = Solids(axis, outline, clearance, [arrays.solid(int(box)) for box in near], ctx.checkpoint)
    extra_s, extra_d, extra_owner = [cuts.stations], [distance], [cuts.owner]
    order = chosen[np.argsort(boxes[chosen], kind="stable")]
    for k, group in enumerate(np.split(order, np.flatnonzero(np.diff(boxes[order])) + 1)):
        if solids.floor[k] >= clearance:
            continue
        at = stations[group]
        values = solids.distances(k, planes, kappa, at)
        np.minimum.at(distance, at, values[:, 0])
        more, found = solids.between(k, cuts.stations[at], values)
        extra_s.append(more)
        extra_d.append(found)
        extra_owner.append(np.full(len(more), pair_owner[group[0]]))
    s, d, owner = np.concatenate(extra_s), np.concatenate(extra_d), np.concatenate(extra_owner)
    index = np.lexsort((s, owner))
    owner = owner[index]
    return _Cuts(s[index], owner, np.searchsorted(owner, np.arange(len(items) + 1))), d[index]


def _profile_distances(
    ctx: Context, design_id: str, obj: CheckObject, outline: _Outline, clearance: float
) -> tuple[np.ndarray, np.ndarray]:
    """The stations a profile is cut at on a design, and the signed distance of its section to the outline at
    each (inf where it does not come within the clearance, or does not stand there). On its own design the
    section is the same at every station, so it is measured once per widening."""
    ev = ctx.view.evaluation(design_id)
    assert ev is not None and obj.profile is not None
    s_from, s_to = obj.stations[design_id]
    stations = cut_stations(s_from, s_to)
    fr = frames(ev.alignment, stations)
    planes = Planes.of_frames(fr)
    widths = outline.widths(fr.curvature)
    distance = np.full(len(stations), np.inf)
    index, polygons = profile_sections(ctx, obj.profile, design_id, stations, planes)
    if index.size == 0:
        return stations, distance
    p_lo, p_hi = polygons.min(axis=1), polygons.max(axis=1)
    grow = np.stack([widths[index], np.zeros(len(index))], axis=1)
    gap = rect_gap((p_lo + p_hi) / 2.0, (p_hi - p_lo) / 2.0, outline.lo - grow, outline.hi + grow)
    near = gap <= clearance
    if obj.profile.design_id == design_id:
        for width in np.unique(widths[index][near]):
            value = signed_distance(polygons[0], widened(outline.outline, float(width)))
            chosen = index[near & (widths[index] == width)]
            distance[chosen] = value
        return stations, distance
    for j in np.flatnonzero(near):
        i = int(index[j])
        distance[i] = signed_distance(polygons[j], widened(outline.outline, float(widths[i])))
    return stations, distance


def _widenings(ctx: Context, widening: Widening | None) -> dict[float, float] | None:
    """The widenings worked out for each |curvature| by one expression, kept across runs in the memo: an
    expression is evaluated with its units, so a value is worked out once."""
    if widening is None or ctx.memo is None:
        return None
    key = ("widening", widening.text, widening.known, widening.speed)
    found = ctx.memo.get(key)
    if not isinstance(found, dict):
        found = {}
        ctx.memo[key] = found
    return found


def _runs(mask: np.ndarray, owner: np.ndarray | None = None) -> Iterator[tuple[int, int]]:
    """The runs of `mask` (first and last index), a run never crossing from one owner to the next."""
    if len(mask) == 0:
        return
    starts = mask.copy()
    starts[1:] &= ~mask[:-1] | (owner[1:] != owner[:-1] if owner is not None else False)
    ends = mask.copy()
    ends[:-1] &= ~mask[1:] | (owner[1:] != owner[:-1] if owner is not None else False)
    yield from zip(
        (int(i) for i in np.flatnonzero(starts)), (int(j) for j in np.flatnonzero(ends)), strict=True
    )


def _top_of(platform: CheckObject) -> float:
    return np.inf if platform.profile is None else max(z for _y, z in platform.profile.polygon)


def _gauge(ctx: Context, design_id: str) -> Iterator[Issue]:
    view = ctx.view
    mode = view.mode(design_id)
    pack = ctx.pack(mode)
    if pack is None or view.evaluation(design_id) is None or not ctx.objects():
        return  # a document with no object has nothing to check, so no limit is missed
    speed = band_speed(ctx, design_id)
    points = pack.gauge(mode, speed)
    if points is None:
        ctx.not_checked(CHECK, GAUGE_DEFAULT)
    clearance = ctx.limit(CHECK, CLEARANCE, mode, speed)
    if points is None or clearance is None:
        return
    widening = pack.widening_of(mode, speed)
    rule = ctx.gauge_rule(mode, speed)
    outline = _Outline(np.asarray(points, dtype=np.float64), widening, _widenings(ctx, widening))
    near = near_objects(ctx, design_id, ctx.intervals(design_id))
    near = [obj for obj in near if obj.on_track != design_id]
    edge = ctx.given(PLATFORM_EDGE, mode, speed)
    level = None if edge is None else ctx.given(PLATFORM_LEVEL, mode, speed)
    if level is not None:  # `platform.edge_offset` holds a platform of the pack's height to its own distance
        near = [obj for obj in near if obj.kind != PLATFORM or _top_of(obj) > level + PLATFORM_OVER_M]
    if near:
        ctx.applied(CHECK, rule)
    boxed = [obj for obj in near if obj.boxes]
    measured: list[tuple[CheckObject, np.ndarray, np.ndarray, int, int]] = []
    if boxed:
        cuts, distance = _box_distances(ctx, design_id, boxed, outline, clearance)
        for first, last in _runs(distance < clearance, cuts.owner):
            measured.append((boxed[int(cuts.owner[first])], cuts.stations, distance, first, last))
    for obj in near:
        if obj.profile is not None and not obj.boxes:
            ctx.checkpoint()
            stations, distance = _profile_distances(ctx, design_id, obj, outline, clearance)
            for first, last in _runs(distance < clearance):
                measured.append((obj, stations, distance, first, last))
    for obj, stations, distance, first, last in measured:
        worst = first + int(np.argmin(distance[first : last + 1]))
        yield Issue.make(
            CHECK,
            FAMILY,
            objects=(obj.id, design_id),
            s_from=float(stations[first]),
            s_to=float(stations[last]),
            value=float(distance[worst]),
            limit=clearance,
            unit="m",
            args={
                "design": design_id,
                "object": obj.id,
                "at": float(stations[worst]),
                "widened": int(widening is not None),
            },
            key=KEY,
            rule=rule,
        )


GAUGE = register(
    Check(
        CHECK,
        FAMILY,
        frozenset({"alignment_design", "object", "structure"}),
        (GAUGE_DEFAULT, CLEARANCE),
        True,
        _gauge,
    )
)
