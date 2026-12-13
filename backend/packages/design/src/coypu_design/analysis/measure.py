"""Measuring (T-202): where points stand against a track, the lengths of a polyline, the area of a polygon,
and the snapping of the measure tool. Nothing here changes a document. Pure: numpy and the kernel.

**Against a track.** A point's `(s, y, z)` are its LRS coordinates on the track, through `lrs.frames`, the one
place cant is applied: `lrs.to_xyz(alignment, s, y, z)` gives the point back. `y` runs across the rolled track
plane (left positive) and `z` along its normal, so `z` is the height above the top of rail, cant included. The
station starts at the plan foot and moves along the track until the point lies in the frame's normal plane;
on a level track the two are the same. A point past an end of the track keeps that end's station, and is
`outside`.

**Lengths.** Each segment has its 3D length, its horizontal length, its rise (signed, up positive) and its
grade (rise over horizontal length; None on a vertical segment). The polyline's length is the sum of its 3D
segments. A closed polygon has a segment from its last point back to its first.

**Area.** The horizontal area of a closed polygon, by the shoelace formula about the mean of its vertices, so
national-grid coordinates keep their precision.

**Snapping.** The rules are tried in this order:

- `attach`: the nearest attach point of a placed object within 0.5 m (in 3D), exactly;
- `structure_end`: the nearest end of a structure within 3 m in plan, on its track's axis at the top of rail;
- `track` and `axis`: the nearest track within 20 m in plan (`snap.nearest_track`, as placement snaps). The
  station is rounded to `station_step`; the offset to `offset_step`, or 0 on the axis. The height follows the
  height reference: the top of rail is the canted track plane (`lrs.to_xyz`, so `z = 0`); the formation is the
  formation of the track's section at that offset; the ground is the terrain; `absolute` (or none) keeps the
  pointer's height;
- otherwise the pointer itself, on the ground when the reference is `ground`.

A height that is not available keeps the pointer's height, and the point carries its key.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Final

import numpy as np

from coypu_design.placement.snap import (
    ATTACH_DISTANCE_M,
    TRACK_DISTANCE_M,
    AttachTarget,
    Track,
    nearest_track,
    rounded,
)
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.lrs import frames, project_xy, to_xyz

STRUCTURE_END_DISTANCE_M: Final = 3.0
MAX_POINTS: Final = 10_000
STATION_STEPS: Final = 20
STATION_TOLERANCE_M: Final = 1e-11
OUTSIDE_TOLERANCE_M: Final = 1e-6

ATTACH: Final = "attach"
STRUCTURE_END: Final = "structure_end"
TRACK: Final = "track"
AXIS: Final = "axis"
FREE: Final = "free"
AS_GIVEN: Final = "none"

TOP_OF_RAIL: Final = "top_of_rail"
FORMATION: Final = "formation"
GROUND: Final = "ground"
ABSOLUTE: Final = "absolute"
HEIGHT_REFS: Final = (TOP_OF_RAIL, FORMATION, GROUND, ABSOLUTE)

NO_TRACK: Final = "measure.no_track"
GROUND_NOT_AVAILABLE: Final = "measure.ground_not_available"
FORMATION_NOT_AVAILABLE: Final = "measure.formation_not_available"
BAD_SNAP: Final = "measure.bad_snap"
BAD_POINT: Final = "measure.bad_point"
TOO_MANY_POINTS: Final = "measure.too_many_points"
UNKNOWN_DESIGN: Final = "measure.unknown_design"

Ground = Callable[[float, float], float | None]
"""`ground(e, n)`: the bare-ground height there, or None where there is no terrain."""
Formation = Callable[[str, float, float], float | None]
"""`formation(track_id, s, y)`: the formation's height (H) at offset `y` of the track's section at `s`, or
None where the track has no section with a formation there."""


class MeasureError(ValueError):
    """A request that cannot be measured: its key and English sentence."""

    def __init__(self, key: str, message: str) -> None:
        super().__init__(message)
        self.key = key
        self.message = message


# --- against a track ----------------------------------------------------------------------------------------


@dataclass(frozen=True)
class OnTrack:
    """A point's LRS coordinates on a track: `to_xyz(alignment, s, y, z)` is the point (unless `outside`)."""

    track_id: str
    s: float
    y: float
    z: float
    cant_mm: float
    outside: bool = False


def plan_station(alignment: Alignment, e: float, n: float) -> float:
    """The plan foot of (e, n) on the track (`lrs.project_xy`), at any distance."""
    s, _y = project_xy(alignment, np.array([[e, n]], dtype=np.float64))
    return float(s[0])


def relate(track_id: str, alignment: Alignment, point: Sequence[float], s0: float) -> OnTrack:
    """The LRS coordinates of `point` (E, N, H) on the track, from the plan foot `s0`.

    The steps stop at the tolerance, or when a step no longer shrinks: far from the CRS origin the
    coordinates' own rounding (about 1e-10 m at 10^6 m) is the limit, and the station is as exact as
    they are."""
    p = np.asarray(point, dtype=np.float64)
    start, end = float(alignment.station_start), float(alignment.station_end)
    s = min(max(float(s0), start), end)
    previous = math.inf
    for _ in range(STATION_STEPS):
        fr = frames(alignment, np.array([s]))
        along = float((p - fr.origin[0]) @ fr.tangent[0])
        moved = min(max(s + along * math.cos(float(fr.pitch[0])), start), end)
        step = abs(moved - s)
        s = moved
        if step <= STATION_TOLERANCE_M or step >= previous:
            break
        previous = step
    fr = frames(alignment, np.array([s]))
    d = p - fr.origin[0]
    return OnTrack(
        track_id,
        s,
        float(d @ fr.left[0]),
        float(d @ fr.up[0]),
        float(fr.cant_mm[0]),
        abs(float(d @ fr.tangent[0])) > OUTSIDE_TOLERANCE_M,
    )


# --- lengths and area ---------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Segment:
    length: float
    horizontal: float
    vertical: float
    grade: float | None


@dataclass(frozen=True)
class Measurement:
    segments: tuple[Segment, ...]
    length: float
    horizontal_length: float
    area: float | None


def polygon_area(e: np.ndarray, n: np.ndarray) -> float:
    """The horizontal area of the closed polygon through (e, n), about the mean of its vertices."""
    x = np.asarray(e, dtype=np.float64) - float(np.mean(e))
    y = np.asarray(n, dtype=np.float64) - float(np.mean(n))
    terms = x * np.roll(y, -1) - np.roll(x, -1) * y
    return abs(math.fsum(terms.tolist())) / 2.0


def measure(points: np.ndarray, closed: bool) -> Measurement:
    """The segments, length, horizontal length and (closed, three points or more) area of the polyline."""
    p = np.asarray(points, dtype=np.float64).reshape(-1, 3)
    path = np.vstack([p, p[:1]]) if closed and len(p) > 2 else p
    segments: list[Segment] = []
    for a, b in zip(path[:-1], path[1:], strict=True):
        horizontal = math.hypot(float(b[0] - a[0]), float(b[1] - a[1]))
        vertical = float(b[2] - a[2])
        length = math.hypot(horizontal, vertical)
        segments.append(
            Segment(length, horizontal, vertical, vertical / horizontal if horizontal > 0.0 else None)
        )
    area = polygon_area(p[:, 0], p[:, 1]) if closed and len(p) > 2 else None
    return Measurement(
        tuple(segments),
        math.fsum(segment.length for segment in segments),
        math.fsum(segment.horizontal for segment in segments),
        area,
    )


# --- snapping -----------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class MeasureSnap:
    track: bool = True
    station_step: float = 0.0
    offset_step: float = 0.0
    axis: bool = False
    height_ref: str | None = None  # None keeps the pointer's height, as "absolute"
    attach: bool = False
    structure_ends: bool = False


@dataclass(frozen=True)
class StructureEnd:
    structure_id: str
    end: str  # "start" or "end"
    track_id: str
    s: float


@dataclass(frozen=True)
class Snapped:
    """The snapped point (E, N, H), the rule that gave it, what it snapped to (`<object>.<point>` or
    `<structure>.<end>`), the track and station it is on, and the key and sentence of a height that was not
    available."""

    point: tuple[float, float, float]
    kind: str
    target: str | None = None
    track_id: str | None = None
    key: str = ""
    message: str = ""
    s: float | None = None  # the station it snapped to on `track_id`


def check_snap(request: MeasureSnap) -> None:
    for name in ("station_step", "offset_step"):
        value = getattr(request, name)
        if not (math.isfinite(value) and value >= 0.0):
            raise MeasureError(BAD_SNAP, f"{name} must be a number of at least 0")
    if request.height_ref is not None and request.height_ref not in HEIGHT_REFS:
        raise MeasureError(BAD_SNAP, f"height_ref is one of {', '.join(HEIGHT_REFS)}")


def _xyz(values: Sequence[float] | np.ndarray) -> tuple[float, float, float]:
    return (float(values[0]), float(values[1]), float(values[2]))


def _nearest_end(
    e: float, n: float, ends: Sequence[StructureEnd], tracks: Sequence[Track]
) -> tuple[StructureEnd, tuple[float, float, float]] | None:
    by_id = {track.id: track for track in tracks}
    best: tuple[float, StructureEnd, tuple[float, float, float]] | None = None
    for end in ends:
        track = by_id.get(end.track_id)
        if track is None:
            continue
        at = _xyz(to_xyz(track.alignment, np.array([end.s]))[0])
        distance = math.hypot(at[0] - e, at[1] - n)
        if distance <= STRUCTURE_END_DISTANCE_M and (best is None or distance < best[0]):
            best = (distance, end, at)
    return None if best is None else (best[1], best[2])


def _on_track(
    track: Track,
    s: float,
    y: float,
    h: float,
    reference: str,
    ground: Ground | None,
    formation: Formation | None,
) -> tuple[tuple[float, float, float], str, str]:
    if reference == TOP_OF_RAIL:
        return _xyz(to_xyz(track.alignment, np.array([s]), y, 0.0)[0]), "", ""
    fr = frames(track.alignment, np.array([s]))
    heading = float(fr.heading[0])
    e = float(fr.origin[0, 0]) - y * math.sin(heading)
    n = float(fr.origin[0, 1]) + y * math.cos(heading)
    if reference == FORMATION:
        value = None if formation is None else formation(track.id, s, y)
        if value is None or not math.isfinite(value):
            return (e, n, h), FORMATION_NOT_AVAILABLE, f"the track '{track.id}' has no formation there"
        return (e, n, float(value)), "", ""
    if reference == GROUND:
        value = None if ground is None else ground(e, n)
        if value is None or not math.isfinite(value):
            return (e, n, h), GROUND_NOT_AVAILABLE, "no terrain covers the point"
        return (e, n, float(value)), "", ""
    return (e, n, h), "", ""


def snap_point(
    pointer: Sequence[float],
    request: MeasureSnap,
    tracks: Sequence[Track],
    targets: Sequence[AttachTarget] = (),
    ends: Sequence[StructureEnd] = (),
    ground: Ground | None = None,
    formation: Formation | None = None,
) -> Snapped:
    """The point the pointer `(e, n, h)` snaps to by the rules above."""
    check_snap(request)
    e, n, h = (float(value) for value in pointer)
    reference = request.height_ref or ABSOLUTE
    if request.attach and targets:
        found = min(targets, key=lambda target: math.dist(target.position, (e, n, h)))
        if math.dist(found.position, (e, n, h)) <= ATTACH_DISTANCE_M:
            return Snapped(_xyz(found.position), ATTACH, f"{found.object_id}.{found.point}")
    if request.structure_ends and ends:
        near_end = _nearest_end(e, n, ends, tracks)
        if near_end is not None:
            end, at = near_end
            return Snapped(at, STRUCTURE_END, f"{end.structure_id}.{end.end}", end.track_id, s=end.s)
    near = nearest_track(tracks, e, n) if request.track else None
    if near is not None:
        track, s, y, _distance = near
        start, end_s = float(track.alignment.station_start), float(track.alignment.station_end)
        s = min(max(rounded(s, request.station_step), start), end_s)
        y = 0.0 if request.axis else rounded(y, request.offset_step)
        at, key, message = _on_track(track, s, y, h, reference, ground, formation)
        return Snapped(at, AXIS if request.axis else TRACK, None, track.id, key, message, s)
    if reference == GROUND:
        value = None if ground is None else ground(e, n)
        if value is None or not math.isfinite(value):
            return Snapped((e, n, h), FREE, key=GROUND_NOT_AVAILABLE, message="no terrain covers the point")
        return Snapped((e, n, float(value)), FREE)
    if reference in (TOP_OF_RAIL, FORMATION):
        return Snapped(
            (e, n, h), FREE, key=NO_TRACK, message=f"no track within {TRACK_DISTANCE_M:g} m gives the height"
        )
    return Snapped((e, n, h), FREE)


def formation_height(
    offsets: np.ndarray, heights: np.ndarray, links: np.ndarray, codes: Sequence[str], y: float
) -> float | None:
    """The height of the `formation` links of a cross-section at offset `y` (linear along each link), the
    highest where links overlap; None where no formation link spans `y`."""
    found: list[float] = []
    for (i, j), code in zip(np.asarray(links, dtype=np.int64).reshape(-1, 2), codes, strict=True):
        if code != FORMATION:
            continue
        a, b = float(offsets[i]), float(offsets[j])
        lo, hi = min(a, b), max(a, b)
        if not lo <= y <= hi:
            continue
        if hi == lo:
            found.append(max(float(heights[i]), float(heights[j])))
            continue
        t = (y - a) / (b - a)
        found.append(float(heights[i]) + t * (float(heights[j]) - float(heights[i])))
    return max(found) if found else None
