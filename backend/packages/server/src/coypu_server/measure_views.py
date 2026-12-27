"""The work of `measure.points` (T-202), whose coalescing handler is in `handlers`: the measure tool's points
snapped, related to a design and measured, all in float64 (`coypu_design.analysis.measure`). Read-only: it
changes nothing in the project.

The tracks are the designs of the active variant, as placement snaps to them; the attach points are the
placed objects'; a structure's ends are the ends of its station range, for each structure laid out on a track.
A formation is the `formation` links of the design's section at the station, where the design has sections.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from typing import Any

import msgspec
import numpy as np

from coypu_design.analysis import measure
from coypu_design.analysis.measure import MeasureError, MeasureSnap, OnTrack, StructureEnd
from coypu_design.placement.snap import Track, nearest_track
from coypu_design.sections.evaluate import CorridorDesign, section_at
from coypu_design.sections.schema import SectionError
from coypu_kernel.map_scale import map_scale
from coypu_protocol import messages as wire
from coypu_protocol.messages import ErrorCode
from coypu_server import sections
from coypu_server.errors import ProtocolError
from coypu_server.placement_scene import attach_targets, tracks
from coypu_server.session import ProjectState
from coypu_server.structure_scene import is_shown, structures_of

HandlerResult = tuple[dict[str, Any], dict[str, np.ndarray]]
Ground = Callable[[float, float], float | None]


def _refused(code: ErrorCode, key: str, message: str) -> ProtocolError:
    return ProtocolError(code, message, key=key)


def structure_ends(project: ProjectState) -> list[StructureEnd]:
    """The two ends of every structure of the active variant that is laid out on its track."""
    found: list[StructureEnd] = []
    for row, record in structures_of(project):
        if not is_shown(record):
            continue
        found.append(StructureEnd(row.id, "start", record.alignment_id, float(record.s_from)))
        found.append(StructureEnd(row.id, "end", record.alignment_id, float(record.s_to)))
    return found


def formation_of(project: ProjectState) -> measure.Formation:
    """`formation(track_id, s, y)`: the height of the design's formation there, from its section; None where
    the design has no section there or the section has no formation link across `y`."""
    designs: dict[str, CorridorDesign | None] = {}

    def formation(track_id: str, s: float, y: float) -> float | None:
        if track_id not in designs:
            entry = project.design_entry(track_id)
            design: CorridorDesign | None = None
            if entry is not None and entry.section_regions:
                try:
                    design = sections.corridor_design(project, entry)
                except ProtocolError:
                    design = None
            designs[track_id] = design
        design = designs[track_id]
        if design is None:
            return None
        try:
            section = section_at(design, s)
        except SectionError:
            return None
        return measure.formation_height(section.offset, section.height, section.links, section.link_code, y)

    return formation


def _snap_of(dto: wire.MeasureSnapDTO) -> MeasureSnap:
    return MeasureSnap(
        track=dto.track,
        station_step=float(dto.station_step),
        offset_step=float(dto.offset_step),
        axis=dto.axis,
        height_ref=dto.height_ref,
        attach=dto.attach,
        structure_ends=dto.structure_ends,
    )


def _check(req: wire.MeasurePointsParams) -> MeasureSnap:
    if not req.points:
        raise _refused(ErrorCode.BAD_PARAMS, measure.BAD_POINT, "measure at least one point")
    if len(req.points) > measure.MAX_POINTS:
        raise _refused(
            ErrorCode.BAD_PARAMS, measure.TOO_MANY_POINTS, f"measure at most {measure.MAX_POINTS} points"
        )
    for point in req.points:
        if not all(math.isfinite(value) for value in (point.e, point.n, point.h)):
            raise _refused(ErrorCode.BAD_PARAMS, measure.BAD_POINT, "every point needs finite coordinates")
    snap = _snap_of(req.snap)
    try:
        measure.check_snap(snap)
    except MeasureError as exc:
        raise _refused(ErrorCode.BAD_PARAMS, exc.key, exc.message) from None
    return snap


def _related(
    point: tuple[float, float, float], kept: Sequence[Track], chosen: Track | None, snapped: measure.Snapped
) -> OnTrack | None:
    """The point's LRS coordinates on the chosen design, else on the track it snapped to (from the station it
    snapped to), else on the nearest track within 20 m; None without one."""
    e, n, _h = point
    if chosen is not None:
        s0 = snapped.s if snapped.track_id == chosen.id and snapped.s is not None else None
        if s0 is None:
            s0 = measure.plan_station(chosen.alignment, e, n)
        return measure.relate(chosen.id, chosen.alignment, point, s0)
    if snapped.track_id is not None and snapped.s is not None:
        for track in kept:
            if track.id == snapped.track_id:
                return measure.relate(track.id, track.alignment, point, snapped.s)
    near = nearest_track(kept, e, n)
    if near is None:
        return None
    track, s, _y, _distance = near
    return measure.relate(track.id, track.alignment, point, s)


def points_work(project: ProjectState, req: wire.MeasurePointsParams, ground: Ground | None) -> HandlerResult:
    """The points snapped, related to a design, and measured. Nothing is changed."""
    snap = _check(req)
    kept = tracks(project)
    chosen: Track | None = None
    if req.design_id is not None:
        chosen = next((track for track in kept if track.id == req.design_id), None)
        if chosen is None:
            raise _refused(
                ErrorCode.NOT_FOUND,
                measure.UNKNOWN_DESIGN,
                f"no design '{req.design_id}' in the active variant",
            )
    snapping = any(point.snap for point in req.points)
    targets = attach_targets(project) if snapping and snap.attach else []
    ends = structure_ends(project) if snapping and snap.structure_ends else []
    formation = formation_of(project) if snapping and snap.height_ref == measure.FORMATION else None
    measured: list[wire.MeasuredPointDTO] = []
    xyz: list[tuple[float, float, float]] = []
    last = len(req.points) - 1
    for index, point in enumerate(req.points):
        given = (float(point.e), float(point.n), float(point.h))
        if point.snap:
            snapped = measure.snap_point(given, snap, kept, targets, ends, ground, formation)
        else:
            snapped = measure.Snapped(given, measure.AS_GIVEN)
        # A ghost's request (seq above 0) relates its last point only: the running value reads that one.
        on = _related(snapped.point, kept, chosen, snapped) if req.seq <= 0 or index == last else None
        xyz.append(snapped.point)
        measured.append(
            wire.MeasuredPointDTO(
                e=snapped.point[0],
                n=snapped.point[1],
                h=snapped.point[2],
                snap_kind=snapped.kind,
                target=snapped.target,
                key=snapped.key,
                message=snapped.message,
                design_id=None if on is None else on.track_id,
                s=None if on is None else on.s,
                y=None if on is None else on.y,
                z=None if on is None else on.z,
                cant_mm=None if on is None else on.cant_mm,
                outside=False if on is None else on.outside,
            )
        )
    result = measure.measure(np.array(xyz, dtype=np.float64), req.closed)
    scale = None
    if len(xyz) > 1 and project.crs is not None:
        scale = map_scale(project.crs, *(float(value) for value in np.mean(xyz, axis=0)))
    reply = wire.MeasurePointsResult(
        seq=req.seq,
        points=tuple(measured),
        segments=tuple(
            wire.MeasureSegmentDTO(segment.length, segment.horizontal, segment.vertical, segment.grade)
            for segment in result.segments
        ),
        length=result.length,
        horizontal_length=result.horizontal_length,
        area=result.area,
        closed=req.closed,
        ground_length=None if scale is None else scale.ground(result.horizontal_length),
    )
    return msgspec.to_builtins(reply), {}
