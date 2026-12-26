"""Where a rule's objects stand clear of the tracks (T-304): the limits `checks.free_space`,
`checks.clearance` and `checks.platform_strip` hold them to, read by the rules that place them.

**Beside its own track.** An object keeps, over everything it has above the top of rail, the free space of the
place it stands in: `free_space.station_half_width` where it reaches into a station range, else
`free_space.half_width`, unless it is no higher than `free_space.low_height`; and at every height it covers
the pack's gauge outline, widened on a curve, with `clearance.min`. Its offset is that limit plus the half of
the object that faces the track, never less than the rule's own. The distance is measured as the check
measures it, in the track frame, so a cant that leans an upright object towards the track moves it out. A
support counts up to `free_space.height` only: its cantilever is above it.

**Beside the next track.** An object that would stand in the same limits of another track goes to the other
side of its own track, when it is free there, and is reported with `rule.other_side`. It keeps the direction
it faces, and stands back from another object of the run in its place, towards the train that reads it. With
no free side it stays where the rule puts it, and the check reports it.

**A support beside a platform** stands behind it.

**An object beside a track with a platform (T-317)** never stands on the platform, with every pack and with
none: behind the platform's rear edge when the platform is narrower than `WIDE_PLATFORM_M`, else beyond its
nearer end. A post, whose station is its meaning, always goes behind. Where the rear edge faces the object's
own track (an island platform another track holds) there is no place behind, so it goes to the end. The run
reports which (`rule.behind_platform`, `rule.platform_end`).

A pack that gives none of the limits of a track changes nothing else.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Final

import numpy as np

from coypu_design.checks.objects import Projector
from coypu_design.message_keys import MESSAGES
from coypu_design.placement.pose import lrs_poses
from coypu_design.systems import layout
from coypu_design.systems.engine import Beside, Context, NotPlaced, PlatformSpan, RoleShape, RuleRun
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.lrs import frames
from coypu_kernel.messages import render
from coypu_model.anchor import LrsAnchor

WAYSIDE: Final = {
    layout.SIGNALS: ("signal",),
    layout.SIGNS: ("speed", "warning", "gradient"),
    layout.POSTS: ("kilometre", "hectometre"),
    layout.CROSSING: ("whistle",),
}
"""The roles of each kind that stand beside a track by an offset of the rule's."""
TWO_SIDED: Final = (layout.SIGNALS, layout.SIGNS)
TOLERANCE_M: Final = 1e-4
FAR_M: Final = 12.0
"""An object further than this from a track's axis is not held to its limits."""
STEP_BACK_M: Final = 0.5
STEPS: Final = 12
ROUNDS: Final = 6
WIDE_PLATFORM_M: Final = 6.0
"""Behind a platform at least this wide an object would be too far from the train that reads it (T-317)."""
END_GAP_M: Final = 0.5
"""How far beyond a platform's end an object stands clear of it."""
CHUNK: Final = 2000


def _gauge_half(beside: Beside, low: np.ndarray, high: np.ndarray) -> np.ndarray:
    """The outline's greatest distance from the axis over each height range; -inf where it has none."""
    out = np.full(low.shape, -np.inf)
    points = beside.outline or ()
    for (y0, z0), (y1, z1) in zip(points, (*points[1:], *points[:1]), strict=True):
        if z1 < z0:
            (y0, z0), (y1, z1) = (y1, z1), (y0, z0)
        hit = (high > z0) & (low < z1) if z1 > z0 else (low < z0) & (high > z0)
        for level in (low, high):
            share = np.clip((level - z0) / (z1 - z0), 0.0, 1.0) if z1 > z0 else np.zeros(low.shape)
            out = np.where(hit, np.maximum(out, np.abs(y0 + share * (y1 - y0))), out)
        if z1 == z0:
            out = np.where(hit, np.maximum(out, abs(y1)), out)
    return out


def _corners(shape: RoleShape) -> np.ndarray:
    assert shape.beside is not None
    x0, x1, y0, y1, z0, z1 = shape.beside
    return np.array([(x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)])


def _short(
    beside: Beside, design: str, axis: Projector, shape: RoleShape, poses: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    """How far each object stands inside the limits of the track `axis` (negative when clear), and the side of
    the track it is on."""
    corners = _corners(shape)
    count = len(corners)
    points = np.einsum("nij,kj->nki", poses[:, :3, :3], corners) + poses[:, None, :3, 3]
    s, _y, along, _heading, _kappa = axis.project(points.reshape(-1, 3)[:, :2])
    fr = frames(axis.alignment, s)
    rel = points.reshape(-1, 3) - fr.origin
    y = (rel * fr.left).sum(axis=1).reshape(-1, count)
    z = (rel * fr.up).sum(axis=1).reshape(-1, count)
    stations, past = s.reshape(-1, count), np.abs(along).reshape(-1, count)
    side = np.where(y.mean(axis=1) >= 0.0, 1.0, -1.0)
    nearest = (side[:, None] * y).min(axis=1)
    low, high = np.maximum(z.min(axis=1), 0.0), z.max(axis=1)
    kappa = np.abs(fr.curvature).reshape(-1, count).max(axis=1)
    reach = max(abs(corners[:, 0].min()), abs(corners[:, 0].max()))
    wide = np.full(len(poses), -np.inf)
    if beside.half_width is not None and beside.height is not None:
        free = np.full(len(poses), beside.half_width)
        if beside.station_half_width is not None:
            for a, b in beside.stations.get(design, ()):
                inside = (stations.min(axis=1) <= b) & (stations.max(axis=1) >= a)
                free[inside] = beside.station_half_width
        wide = np.where((high > beside.low_height + TOLERANCE_M) & (low < beside.height), free, wide)
    if beside.outline is not None:
        gauge = _gauge_half(beside, low, high) + beside.margin
        if beside.widening is not None:
            gauge += [beside.widening.at(1.0 / k) if k > 1e-12 else 0.0 for k in kappa.tolist()]
        wide = np.maximum(wide, gauge)
    short = wide + kappa * reach * reach / 2.0 - nearest
    # an object past the end of the track, or far from it, is not beside it
    return np.where((past.min(axis=1) > TOLERANCE_M) | (nearest > FAR_M), -np.inf, short), side


def cleared(
    context: Context, role: str, design: str, s: Sequence[float], y: Sequence[float], turn: Sequence[float]
) -> np.ndarray:
    """The offsets `y` of `role`'s objects along `design`, each moved out until it is clear of its track."""
    out = np.asarray(y, dtype=np.float64).copy()
    beside, shape = context.inputs.beside, context.inputs.shapes.get(role)
    if beside is None or shape is None or shape.beside is None or len(out) == 0:
        return out
    axis = context.projector(design)
    stations, turns = np.asarray(s, dtype=np.float64), np.asarray(turn, dtype=np.float64)
    away = np.where(out >= 0.0, 1.0, -1.0)
    open_ = np.arange(len(out))
    for _round in range(ROUNDS):
        poses = lrs_poses(
            axis.alignment, stations[open_], out[open_], np.zeros(len(open_)), turns[open_], shape.follows
        )
        short, _side = _short(beside, design, axis, shape, poses)
        held = short > 0.0
        open_, short = open_[held], short[held]
        if len(open_) == 0:
            break
        out[open_] += away[open_] * (short + 1e-6)
    return out


def _blocked(context: Context, role: str, design: str, anchors: Sequence[LrsAnchor]) -> np.ndarray:
    """Whether each object of one design stands in the limits of another track."""
    beside, shape = context.inputs.beside, context.inputs.shapes[role]
    assert beside is not None
    values = np.array([(a.s, a.y, a.heading_offset) for a in anchors]).reshape(-1, 3)
    alignment: Alignment = context.alignment(design)
    poses = lrs_poses(
        alignment, values[:, 0], values[:, 1], np.zeros(len(values)), values[:, 2], shape.follows
    )
    out = np.zeros(len(anchors), dtype=bool)
    lo, hi = poses[:, :2, 3].min(axis=0), poses[:, :2, 3].max(axis=0)
    for other in sorted(beside.tracks):
        if other == design:
            continue
        axis = context.projector(other)
        if axis.near_box(lo, hi, FAR_M):
            out |= _short(beside, other, axis, shape, poses)[0] > TOLERANCE_M
    return out


@dataclass(frozen=True)
class _Band:
    """A platform as an object of one track meets it: its stations, its edge and its back on that track."""

    s_from: float
    s_to: float
    edge: float
    back: float


def _band(context: Context, design: str, anchor: LrsAnchor, item: PlatformSpan) -> _Band | None:
    """A platform in the stations and offsets of `design` near `anchor`; None when it is too far away. One on
    another track is carried over at the object's own place, which holds where the two run side by side."""
    if item.design == design:
        return _Band(item.s_from, item.s_to, item.y_edge, item.y_back)
    fr = frames(context.alignment(design), np.array([anchor.s]))
    point = fr.origin[:, :2] + anchor.y * fr.left[:, :2]
    s, y, along, heading, _kappa = (float(v[0]) for v in context.projector(item.design).project(point))
    if abs(along) > TOLERANCE_M or abs(y - item.y_edge) > FAR_M:
        return None
    way = 1.0 if math.cos(heading - float(fr.heading[0])) >= 0.0 else -1.0
    ends = sorted((anchor.s + way * (item.s_from - s), anchor.s + way * (item.s_to - s)))
    return _Band(ends[0], ends[1], anchor.y + way * (item.y_edge - y), anchor.y + way * (item.y_back - y))


def off_platforms(
    context: Context, role: str, design: str, anchors: Sequence[LrsAnchor]
) -> tuple[list[LrsAnchor], list[str]]:
    """`role`'s objects along `design` off every platform (T-317), each with the key of the report that says
    where it went, "" for one that stood clear."""
    beside, shape = context.inputs.beside, context.inputs.shapes[role]
    platforms = () if beside is None else beside.platforms
    keys = [""] * len(anchors)
    if not platforms:
        return list(anchors), keys
    along, across = _half(shape, 0), _half(shape, 1)
    alignment = context.alignment(design)
    out = []
    for k, anchor in enumerate(anchors):
        for _round in range(ROUNDS):
            hit = next(
                (
                    band
                    for band in (_band(context, design, anchor, item) for item in platforms)
                    if band is not None
                    and band.s_from - along < anchor.s < band.s_to + along
                    and min(band.edge, band.back) - across < anchor.y < max(band.edge, band.back) + across
                ),
                None,
            )
            if hit is None:
                break
            side = 1.0 if anchor.y >= 0.0 else -1.0
            free_behind = side * hit.back > side * hit.edge
            narrow = abs(hit.back - hit.edge) < WIDE_PLATFORM_M
            ends = [
                s
                for s in (hit.s_from - along - END_GAP_M, hit.s_to + along + END_GAP_M)
                if alignment.station_start <= s <= alignment.station_end
            ]
            if free_behind and (narrow or not ends or context.rule.kind == layout.POSTS):
                anchor = replace(anchor, y=hit.back + side * (across + TOLERANCE_M))
                keys[k] = layout.BEHIND_PLATFORM
            elif ends and context.rule.kind != layout.POSTS:
                anchor = replace(anchor, s=min(ends, key=lambda s: abs(s - anchor.s)))
                keys[k] = layout.PLATFORM_END
            else:
                break
            (anchor,) = _clear(context, role, design, [anchor])
        out.append(anchor)
    return out, keys


def _step_back(
    anchor: LrsAnchor,
    shape: RoleShape,
    taken: Sequence[LrsAnchor],
    shapes: Sequence[RoleShape],
    against: float | None = None,
):
    """`anchor` moved towards the train that reads it, or along `against`, until it clears the objects in
    `taken`."""
    assert shape.beside is not None
    if against is None:
        against = -1.0 if math.cos(anchor.heading_offset) >= 0.0 else 1.0
    for step in range(STEPS):
        s = anchor.s + against * step * STEP_BACK_M
        if all(
            other.alignment_id != anchor.alignment_id
            or found.beside is None
            or abs(other.s - s) > _half(shape, 0) + _half(found, 0) + STEP_BACK_M / 2.0
            or abs(other.y - anchor.y) > _half(shape, 1) + _half(found, 1) + STEP_BACK_M / 2.0
            for other, found in zip(taken, shapes, strict=True)
        ):
            return replace(anchor, s=s)
    return anchor


def _half(shape: RoleShape, axis: int) -> float:
    assert shape.beside is not None
    return max(abs(value) for value in shape.beside[2 * axis : 2 * axis + 2])


def beside_tracks(context: Context, run: RuleRun) -> RuleRun:
    """The run with its wayside objects clear of the tracks and off the platforms: each on the rule's side
    where that is free, else on the other side of its own track."""
    beside = context.inputs.beside
    roles = WAYSIDE.get(context.rule.kind, ())
    if beside is None or not roles:
        return run
    groups: dict[tuple[str, str], list[str]] = {}
    for key, item in run.slots.items():
        shape = context.inputs.shapes.get(item.role)
        if item.role in roles and shape is not None and shape.beside is not None:
            assert isinstance(item.placement, LrsAnchor)
            groups.setdefault((item.role, item.placement.alignment_id), []).append(key)
    slots, moved = dict(run.slots), list(run.moved)
    turned: list[str] = []
    ended: dict[str, float] = {}
    for (role, design), every in groups.items():
        for start in range(0, len(every), CHUNK):
            keys = every[start : start + CHUNK]
            wanted = [run.slots[key].placement for key in keys]
            anchors, went = off_platforms(context, role, design, _clear(context, role, design, wanted))
            blocked = _blocked(context, role, design, anchors)
            across = [
                replace(anchor, y=-run.slots[key].placement.y)
                for key, anchor in zip(keys, anchors, strict=True)
            ]
            if context.rule.kind in TWO_SIDED and blocked.any():
                across, across_went = off_platforms(
                    context, role, design, _clear(context, role, design, across)
                )
                free = blocked & ~_blocked(context, role, design, across)
            else:
                free, across_went = np.zeros(len(keys), dtype=bool), went
            for k, key in enumerate(keys):
                slots[key] = replace(slots[key], placement=across[k] if free[k] else anchors[k])
                if free[k]:
                    turned.append(key)
                off = across_went[k] if free[k] else went[k]
                if off == layout.PLATFORM_END:
                    ended[key] = 1.0 if slots[key].placement.s > wanted[k].s else -1.0
                elif off:
                    moved.append(_report(key, off, slots[key].placement))
    for key in (*turned, *(key for key in ended if key not in turned)):
        item = slots[key]
        anchor = item.placement
        others = [
            other
            for name, other in slots.items()
            if name != key and other.role in roles and isinstance(other.placement, LrsAnchor)
        ]
        near = [other for other in others if abs(other.placement.s - anchor.s) < 2.0 * STEPS * STEP_BACK_M]
        placed = _step_back(
            anchor,
            context.inputs.shapes[item.role],
            [other.placement for other in near],
            [context.inputs.shapes[other.role] for other in near],
            ended.get(key),
        )
        alignment = context.alignment(anchor.alignment_id)
        if alignment.station_start <= placed.s <= alignment.station_end:
            (placed,) = _clear(context, item.role, anchor.alignment_id, [placed])
            slots[key] = replace(item, placement=placed)
        if key in turned:
            moved.append(_report(key, layout.OTHER_SIDE, slots[key].placement))
        if key in ended:
            moved.append(_report(key, layout.PLATFORM_END, slots[key].placement))
    return RuleRun(slots, run.not_placed, moved)


def _report(slot: str, key: str, anchor: LrsAnchor) -> NotPlaced:
    args = {"design": anchor.alignment_id, "station": anchor.s}
    return NotPlaced(slot, key, render(MESSAGES, key, args), args)


def _clear(context: Context, role: str, design: str, anchors: Sequence[LrsAnchor]) -> list[LrsAnchor]:
    y = cleared(
        context,
        role,
        design,
        [anchor.s for anchor in anchors],
        [anchor.y for anchor in anchors],
        [anchor.heading_offset for anchor in anchors],
    )
    return [replace(anchor, y=float(value)) for anchor, value in zip(anchors, y, strict=True)]


def support_offsets(
    context: Context,
    role: str,
    design: str,
    stations: Sequence[float],
    turn: float,
    default: float,
    side: int | None = None,
) -> list[float]:
    """How far from the track's centre the supports at `stations` stand on the rule's side (or on `side`, a
    portal's masts) where the spec gives no offset: `default`, behind a platform of that side, and clear of
    the track."""
    beside, shape = context.inputs.beside, context.inputs.shapes.get(role)
    if beside is None or shape is None:
        return [default] * len(stations)
    side = context.inputs.spec.side if side is None else side
    along, across = max(abs(shape.x_from), abs(shape.x_to)), max(abs(v) for v in shape.stand[2:])
    offsets = []
    for s in stations:
        offset = default
        for item in beside.platforms if not context.inputs.spec.avoid else ():
            on = item.design == design and item.s_from - along < s < item.s_to + along
            if on and side * item.y_edge > 0.0:
                offset = max(offset, side * item.y_back + across)
        offsets.append(offset)
    y = cleared(
        context, role, design, stations, [side * offset for offset in offsets], [turn] * len(stations)
    )
    return [abs(float(value)) for value in y]


def foot_along(context: Context, role: str) -> float:
    """How far from a platform's end an object stands so that its whole foot is on it; 0 without a strip."""
    beside, shape = context.inputs.beside, context.inputs.shapes.get(role)
    if beside is None or beside.strip is None or shape is None:
        return 0.0
    return max(abs(value) for value in shape.stand[:2])


def off_the_strip(context: Context, role: str, edge: float, back: float, across: float) -> float | None:
    """Where an object on a platform stands so that it keeps off the safe strip along the edge: `across`, or
    further from the edge (all from the track's centre, `edge` and `back` the platform's). None when the
    platform is too narrow for it."""
    beside, shape = context.inputs.beside, context.inputs.shapes.get(role)
    if beside is None or beside.strip is None or shape is None or shape.beside is None:
        return across
    out = 1.0 if back >= edge else -1.0
    half = _half(shape, 1)
    needed = out * edge + beside.strip + half
    if out * across >= needed:
        return across
    return out * needed if needed + half <= out * back + TOLERANCE_M else None
