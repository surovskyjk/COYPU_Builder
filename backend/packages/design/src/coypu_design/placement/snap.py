"""Snapping a pointer to a placement (ADR 0022 §1, D28's single placement with ghost snapping).

The backend snaps, so the client computes nothing. Three rules, tried in this order:

- `attach`: the nearest attach point of an existing object within 0.5 m of the pointer (in 3D). The new
  object's origin goes exactly there.
- `track`: the nearest design within 20 m of the pointer in plan. The pointer's `(s, y)` is its projection
  onto the track (`parallel.project_stations`), rounded to `station_step` and `offset_step` (0 keeps it).
- otherwise the pointer itself: a world item stays where it is; an LRS item, which needs a track, gets none
  (`errors.NO_TRACK`).

An LRS item snapped to a track gets an `LrsAnchor`; a world item gets a `WorldAnchor` (on a track, turned to
its heading). The height follows the item's height reference, or the one the request names:

- `top_of_rail`: the track plane at the station (`lrs.frames`), so `z = 0`;
- `formation`: the formation of the track's section, when the track has one; otherwise not available;
- `ground`: the terrain sampler under the placed point; not available where there is no terrain;
- `absolute`: the pointer's own height.

A height that is not available leaves the placement at the track plane (LRS) or the pointer's height (world),
and the result carries its key.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Final

import numpy as np

from coypu_design.alignment.parallel import project_stations
from coypu_design.placement import errors
from coypu_design.placement.errors import PlacementError
from coypu_design.placement.item import HEIGHT_REFS, LRS
from coypu_design.placement.pose import LEVEL, lrs_pose
from coypu_kernel.geometry.alignment import Alignment
from coypu_model.anchor import LrsAnchor, Placement, WorldAnchor

TRACK_DISTANCE_M: Final = 20.0
ATTACH_DISTANCE_M: Final = 0.5
TRACK: Final = "track"
ATTACH: Final = "attach"
FREE: Final = "free"
NONE: Final = "none"

Ground = Callable[[float, float], float | None]
"""`ground(e, n)`: the bare-ground height there, or None where there is no terrain."""
Formation = Callable[[str, float, float], float | None]
"""`formation(track_id, s, y)`: the formation's height below the top of rail at (s, y) as a z offset (negative
below), or None when the track has no section there."""


SEED_SPACING_M: Final = 10.0
"""The coarse samples `lrs.project_xy` seeds its Newton steps from; a seed must use the same ones."""
NEWTON_STEPS: Final = 12


@dataclass(frozen=True, eq=False)
class Seed:
    """A track's coarse samples, kept between snaps: the stations and their plan points."""

    stations: np.ndarray
    points: np.ndarray


def seed_of(alignment: Alignment) -> Seed:
    """The samples `lrs.project_xy` takes for `alignment`, so a projection seeded from them is the same."""
    h = alignment.horizontal
    grid = np.arange(h.stations[0], h.stations[-1] + SEED_SPACING_M, SEED_SPACING_M)
    grid = np.clip(grid, h.stations[0], h.stations[-1])
    return Seed(grid, h.point(grid))


@dataclass(frozen=True)
class Track:
    """A track an object can snap to. `seed`, when given, is `seed_of(alignment)` kept by the caller, so a
    snap does not sample the whole track again."""

    id: str
    alignment: Alignment
    seed: Seed | None = None


@dataclass(frozen=True)
class AttachTarget:
    object_id: str
    point: str
    position: tuple[float, float, float]


@dataclass(frozen=True)
class SnapRequest:
    track: bool = True
    station_step: float = 0.0
    offset_step: float = 0.0
    height_ref: str | None = None
    attach: bool = False


@dataclass(frozen=True)
class Snapped:
    """The snapped placement (None when the item cannot be placed there), the rule used, the height reference
    used and whether its height was available; the track and `(s, y)` of a track snap, and the target of an
    attach snap. `key` and `message` say why a height or a placement is missing."""

    placement: Placement | None
    kind: str
    height_ref: str
    height_available: bool = True
    key: str = ""
    message: str = ""
    track_id: str | None = None
    s: float | None = None
    y: float | None = None
    target: str | None = None


def check_request(request: SnapRequest) -> None:
    for name in ("station_step", "offset_step"):
        value = getattr(request, name)
        if not (math.isfinite(value) and value >= 0.0):
            raise PlacementError(errors.SNAP_STEP, f"{name} must be a number of at least 0", field=name)
    if request.height_ref is not None and request.height_ref not in HEIGHT_REFS:
        raise PlacementError(
            errors.HEIGHT_REF, f"height_ref is one of {', '.join(HEIGHT_REFS)}", value=request.height_ref
        )


def rounded(value: float, step: float) -> float:
    """`value` to the nearest multiple of `step`, halves away from zero; `step` 0 keeps it."""
    if step == 0.0:
        return value
    return math.copysign(math.floor(abs(value) / step + 0.5), value) * step


def nearest_track(tracks: Sequence[Track], e: float, n: float) -> tuple[Track, float, float, float] | None:
    """The track nearest the point in plan within `TRACK_DISTANCE_M`, with the point's `(s, y)` on it and the
    plan distance to it."""
    best: tuple[Track, float, float, float] | None = None
    point = np.array([[e, n]], dtype=np.float64)
    for track in tracks:
        horizontal = track.alignment.horizontal
        if track.seed is None:
            s_arr, y_arr = project_stations(horizontal, point)
            s, y = float(s_arr[0]), float(y_arr[0])
        else:
            projected = _seeded(track.alignment, track.seed, point)
            if projected is None:
                continue
            s, y = projected
        foot = horizontal.point(np.array([s]))[0]
        distance = math.hypot(foot[0] - e, foot[1] - n)
        if distance <= TRACK_DISTANCE_M and (best is None or distance < best[3]):
            best = (track, s, y, distance)
    return best


def _seeded(alignment: Alignment, seed: Seed, q: np.ndarray) -> tuple[float, float] | None:
    """`lrs.project_xy` of one point from the track's kept samples: the same seed and the same Newton steps,
    so the same `(s, y)`. None when no sample is near enough for the foot to be within `TRACK_DISTANCE_M`
    (a sample is at most half the spacing along the track from the foot)."""
    h = alignment.horizontal
    d2 = ((q[:, None, :] - seed.points[None, :, :]) ** 2).sum(axis=2)
    nearest = int(np.argmin(d2[0]))
    if math.sqrt(float(d2[0, nearest])) > TRACK_DISTANCE_M + SEED_SPACING_M:
        return None
    s = seed.stations[[nearest]].astype(np.float64)
    for _ in range(NEWTON_STEPS):
        p = h.point(s)
        th = h.heading(s)
        k = h.curvature(s)
        t = np.column_stack([np.cos(th), np.sin(th)])
        normal = np.column_stack([-np.sin(th), np.cos(th)])
        diff = p - q
        f = (diff * t).sum(axis=1)
        fp = 1.0 + k * (diff * normal).sum(axis=1)
        fp = np.where(np.abs(fp) < 1e-9, 1e-9, fp)
        s = np.clip(s - f / fp, h.stations[0], h.stations[-1])
    p = h.point(s)
    th = h.heading(s)
    normal = np.column_stack([-np.sin(th), np.cos(th)])
    return float(s[0]), float(((q - p) * normal).sum(axis=1)[0])


def _level_height(track: Track, s: float, y: float) -> tuple[np.ndarray, float]:
    """The plan point and the height of the level track plane at (s, y)."""
    pose = lrs_pose(track.alignment, LrsAnchor(track.id, s, y), LEVEL)
    return pose[:3, 3], float(pose[2, 3])


@dataclass(frozen=True)
class _Height:
    z: float
    available: bool = True
    key: str = ""
    message: str = ""


def _missing(key: str, message: str, z: float) -> _Height:
    return _Height(z, False, key, message)


def _track_height(
    reference: str,
    track: Track,
    s: float,
    y: float,
    pointer_h: float,
    ground: Ground | None,
    formation: Formation | None,
) -> _Height:
    """The z of an anchor at (s, y) on `track` for the height reference."""
    point, rail_h = _level_height(track, s, y)
    if reference == "top_of_rail":
        return _Height(0.0)
    if reference == "absolute":
        return _Height(pointer_h - rail_h)
    if reference == "formation":
        depth = None if formation is None else formation(track.id, s, y)
        if depth is None:
            return _missing(
                errors.FORMATION_NOT_AVAILABLE, f"the track '{track.id}' has no section with a formation", 0.0
            )
        return _Height(float(depth))
    h = None if ground is None else ground(float(point[0]), float(point[1]))
    if h is None or not math.isfinite(h):
        return _missing(errors.GROUND_NOT_AVAILABLE, "no terrain covers the point", 0.0)
    return _Height(float(h) - rail_h)


def _on_track(track: Track, s: float, y: float, z: float, anchoring: str, follows: str) -> Placement:
    anchor = LrsAnchor(track.id, s, y, z, 0.0)
    if anchoring == LRS:
        return anchor
    pose = lrs_pose(track.alignment, anchor, follows)
    yaw = math.atan2(pose[1, 0], pose[0, 0])
    return WorldAnchor(float(pose[0, 3]), float(pose[1, 3]), float(pose[2, 3]), yaw)


def snap(
    pointer: tuple[float, float, float],
    *,
    anchoring: str,
    follows: str,
    height_ref: str,
    request: SnapRequest,
    tracks: Sequence[Track],
    targets: Sequence[AttachTarget] = (),
    ground: Ground | None = None,
    formation: Formation | None = None,
) -> Snapped:
    """The placement of an item at the pointer `(e, n, h)` by the snapping rules."""
    check_request(request)
    e, n, h = (float(value) for value in pointer)
    reference = request.height_ref or height_ref
    if request.attach and targets:
        found = min(targets, key=lambda target: math.dist(target.position, (e, n, h)))
        if math.dist(found.position, (e, n, h)) <= ATTACH_DISTANCE_M:
            return _attach(found, anchoring, reference, tracks)
    near = nearest_track(tracks, e, n) if request.track else None
    if near is not None:
        track, s, y, _ = near
        start, end = track.alignment.station_start, track.alignment.station_end
        s = min(max(rounded(s, request.station_step), start), end)
        y = rounded(y, request.offset_step)
        height = _track_height(reference, track, s, y, h, ground, formation)
        return Snapped(
            _on_track(track, s, y, height.z, anchoring, follows),
            TRACK,
            reference,
            height.available,
            height.key,
            height.message,
            track.id,
            s,
            y,
        )
    if anchoring == LRS:
        return Snapped(None, NONE, reference, False, errors.NO_TRACK, "an LRS item needs a track within 20 m")
    return _free(e, n, h, reference, tracks, ground, formation)


def _attach(target: AttachTarget, anchoring: str, reference: str, tracks: Sequence[Track]) -> Snapped:
    e, n, h = target.position
    label = f"{target.object_id}.{target.point}"
    if anchoring != LRS:
        return Snapped(WorldAnchor(e, n, h, 0.0), ATTACH, reference, target=label)
    near = nearest_track(tracks, e, n)
    if near is None:
        return Snapped(
            None,
            NONE,
            reference,
            False,
            errors.NO_TRACK,
            "an LRS item needs a track within 20 m",
            target=label,
        )
    track, s, y, _ = near
    _, rail_h = _level_height(track, s, y)
    return Snapped(
        LrsAnchor(track.id, s, y, h - rail_h, 0.0),
        ATTACH,
        reference,
        track_id=track.id,
        s=s,
        y=y,
        target=label,
    )


def _free(
    e: float,
    n: float,
    h: float,
    reference: str,
    tracks: Sequence[Track],
    ground: Ground | None,
    formation: Formation | None,
) -> Snapped:
    if reference == "absolute":
        return Snapped(WorldAnchor(e, n, h), FREE, reference)
    if reference == "ground":
        value = None if ground is None else ground(e, n)
        if value is None or not math.isfinite(value):
            return Snapped(
                WorldAnchor(e, n, h),
                FREE,
                reference,
                False,
                errors.GROUND_NOT_AVAILABLE,
                "no terrain covers the point",
            )
        return Snapped(WorldAnchor(e, n, float(value)), FREE, reference)
    near = nearest_track(tracks, e, n)
    if near is None:
        key = errors.FORMATION_NOT_AVAILABLE if reference == "formation" else errors.NO_TRACK
        return Snapped(
            WorldAnchor(e, n, h), FREE, reference, False, key, "no track within 20 m gives the height"
        )
    track, s, y, _ = near
    height = _track_height(reference, track, s, y, h, ground, formation)
    _, rail_h = _level_height(track, s, y)
    value = rail_h + height.z if height.available else h
    return Snapped(
        WorldAnchor(e, n, value),
        FREE,
        reference,
        height.available,
        height.key,
        height.message,
        track.id,
        s,
        y,
    )
