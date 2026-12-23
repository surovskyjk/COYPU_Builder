"""The read-only junction methods (T-187, ADR 0020): `junction.families`, `junction.preview` (coalesced),
`junction.list`, `junction.get`, `network.get`, `topology.validate` and `junction.mesh`.

Everything sent as geometry is float32 in Godot axes relative to the project base point; a mesh is
additionally tile-local, as the track mesh is. A preview solves exactly what `junction.place` would, the
symmetrical rule and the junctions on legs included, and changes nothing.
"""

from __future__ import annotations

import asyncio
from dataclasses import replace
from typing import Any

import msgspec
import numpy as np

from coypu_design.alignment.alignment_design import evaluate_full
from coypu_design.junctions import JunctionInfeasible, leg_keys
from coypu_design.junctions.components import JunctionComponents
from coypu_design.track.types import NONE, TrackRange
from coypu_io_mesh.junction_mesh import MATERIALS, fastening_seats, junction_mesh, rail_foot_width_m
from coypu_kernel.crs import BasePoint, points_to_godot, vector_to_godot
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.lrs import frames, project_xy
from coypu_kernel.sampling import bake_stations
from coypu_protocol import messages as wire
from coypu_server import junction_commands, junction_core, junction_messages, junction_network, track_detail
from coypu_server.junction_core import FamilyEntry, Solved
from coypu_server.placement_views import convert, require_project
from coypu_server.session import ProjectState, Session

HandlerResult = tuple[dict[str, Any], dict[str, np.ndarray]]
LEG_SPACING_M = 1.0
"""A leg's centre line in a preview: at most one point per metre."""
GHOST_FRAME_SPACING_M = 0.5
RAIL_SPACING_M = 0.5
"""A rail line in a preview: a point at least every half metre."""
FLANGE_SIDED = frozenset({"check", "wing"})
"""The rails whose body lies on the far side of a flangeway from their running line, towards its centre."""
_CENTRE_MARGIN_M = 50.0
"""How far past its stretch in the junction's extent a track's centre line is projected for a rail's side."""


def base_of(project: ProjectState) -> BasePoint:
    return project.base_point or BasePoint(0.0, 0.0, 0.0)


# --- junction.families ------------------------------------------------------------------------------------


def family_dto(entry: FamilyEntry) -> wire.JunctionFamilyDTO:
    family = entry.family
    return wire.JunctionFamilyDTO(
        name=family.name,
        kind=family.kind,
        mode=family.mode,
        sha256=entry.sha256,
        source=entry.source,
        gauge_m=float(family.gauge_m),
        radius_m=family.radius_m,
        crossing_ratio=family.crossing_ratio,
        a_m=family.a_m,
        b_m=family.b_m,
        turnout=family.turnout,
        description=getattr(family, "description", "") or "",
    )


def handle_junction_families(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = require_project(session)
    req = convert(params, wire.JunctionFamiliesParams)
    own = junction_core.project_families(project)
    entries = sorted(own.values(), key=lambda entry: (entry.family.name, entry.sha256))
    entries += [entry for sha, entry in junction_core.builtin().items() if sha not in own]
    kept = tuple(family_dto(entry) for entry in entries if req.mode is None or entry.family.mode == req.mode)
    return msgspec.to_builtins(wire.JunctionFamiliesResult(families=kept)), {}


# --- junction.list and junction.get -----------------------------------------------------------------------


def junction_dto(project: ProjectState, junction_id: str, record) -> wire.JunctionDTO:
    family = junction_core.family_by_hash(project, record.family_hash)
    reason = None
    if record.reason is not None:
        reason = junction_messages.message_ref(record.reason[0], record.reason[1])
    return wire.JunctionDTO(
        id=junction_id,
        family_hash=record.family_hash,
        family_name="" if family is None else family.family.name,
        kind=record.placement.kind,
        placement=junction_commands.placement_dto(record.placement),
        status=record.status,
        reason=reason,
        legs=dict(record.legs),
        node_ids=record.node_ids,
        extent=tuple(wire.ExtentDTO(track, lo, hi) for track, lo, hi in record.extent),
        turnout_hash=record.turnout_hash,
    )


def handle_junction_list(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = require_project(session)
    convert(params, wire.JunctionListParams)
    items = tuple(
        junction_dto(project, junction_id, record)
        for junction_id, (_row, record) in junction_core.rows(project).items()
    )
    return msgspec.to_builtins(wire.JunctionListResult(revision=project.revision, junctions=items)), {}


def handle_junction_get(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = require_project(session)
    req = convert(params, wire.JunctionGetParams)
    _row, record = junction_core.row_of(project, req.id)
    result = wire.JunctionGetResult(revision=project.revision, junction=junction_dto(project, req.id, record))
    return msgspec.to_builtins(result), {}


# --- junction.preview -------------------------------------------------------------------------------------


def _godot(points_enh: np.ndarray, base: BasePoint) -> np.ndarray:
    if len(points_enh) == 0:
        return np.zeros((0, 3), dtype="<f4")
    return points_to_godot(np.asarray(points_enh, dtype=np.float64), base).astype("<f4")


def _lrs_points(alignment: Alignment, points: np.ndarray) -> np.ndarray:
    """(s, y) points of the main track's LRS on its track plane, as (E, N, H), for the ghost: the frames are
    evaluated every `GHOST_FRAME_SPACING_M` and interpolated between, which on the tightest family radius
    moves a point by well under a millimetre."""
    points = np.asarray(points, dtype=np.float64).reshape(-1, 2)
    if len(points) == 0:
        return np.zeros((0, 3))
    s = points[:, 0]
    lo, hi = float(s.min()), float(s.max())
    count = max(2, int(np.ceil((hi - lo) / GHOST_FRAME_SPACING_M)) + 1)
    grid = np.linspace(lo, hi, count)
    fr = frames(alignment, grid)
    origin = np.column_stack([np.interp(s, grid, fr.origin[:, k]) for k in range(3)])
    left = np.column_stack([np.interp(s, grid, fr.left[:, k]) for k in range(3)])
    return origin + points[:, 1:2] * left


def preview_geometry(project: ProjectState, solved: Solved) -> tuple[wire.JunctionPreviewResult, dict]:
    base = base_of(project)
    solution = solved.solution
    main = solved.main
    legs_out: list[wire.LegOutlineDTO] = []
    leg_points: list[np.ndarray] = []
    for key, leg in zip(leg_keys(solution.legs), solution.legs, strict=True):
        alignment = evaluate_full(leg.design).alignment
        length = alignment.station_end - alignment.station_start
        count = max(2, int(np.floor(length / LEG_SPACING_M)) + 1)
        stations = np.linspace(alignment.station_start, alignment.station_end, count)
        # a leg has no cant, so its centre line is its plan and profile
        plan = alignment.horizontal.point(stations)
        points = np.column_stack([plan, alignment.vertical.elevation(stations)])
        legs_out.append(wire.LegOutlineDTO(key=key, role=leg.role, count=len(points)))
        leg_points.append(points)
    lrs = [_thinned(rail.points) for rail in solution.components.rails]
    rails_out = [
        wire.RailOutlineDTO(role=rail.role, track=rail.track, count=len(points))
        for rail, points in zip(solution.components.rails, lrs, strict=True)
    ]
    # every point on the main track's LRS in one evaluation of its frames
    corners = _bearer_corners(solution.components)
    placed = _lrs_points(main, np.concatenate([*lrs, corners]))
    rail_count = sum(len(points) for points in lrs)
    rail_points, quads = placed[:rail_count], placed[rail_count:]
    refs = tuple(junction_messages.message_ref(key, values) for key, values in solution.warnings)
    result = wire.JunctionPreviewResult(
        seq=0,
        feasible=True,
        warnings=tuple(ref.message for ref in refs),
        warning_refs=refs,
        legs=tuple(legs_out),
        rails=tuple(rails_out),
        bearer_count=len(solution.components.bearers),
        extent=tuple(
            wire.ExtentDTO(track, float(lo), float(hi))
            for track, lo, hi in junction_core.design_extent(solved)
        ),
    )
    blobs = {
        "leg_points": _godot(np.concatenate(leg_points) if leg_points else np.zeros((0, 3)), base),
        "rail_points": _godot(rail_points, base),
        "bearer_quads": _godot(quads, base),
    }
    return result, blobs


def _thinned(points) -> np.ndarray:
    """A rail line for the ghost: every k-th point, k chosen so they lie about `RAIL_SPACING_M` apart along
    the track, the last point kept."""
    line = np.asarray(points, dtype=np.float64).reshape(-1, 2)
    n = len(line)
    if n <= 2:
        return line
    step = abs(float(line[-1, 0] - line[0, 0])) / (n - 1)
    stride = max(1, int(RAIL_SPACING_M / step)) if step > 0.0 else 1
    if stride == 1:
        return line
    return np.vstack([line[:-1:stride], line[-1:]])


def _bearer_corners(components: JunctionComponents) -> np.ndarray:
    """Four corners per bearer, (s, y) on the main track's LRS."""
    bearers = components.bearers
    if not bearers:
        return np.zeros((0, 2))
    s = np.array([b.s for b in bearers])[:, None]
    y = np.array([b.y_centre for b in bearers])[:, None]
    angle = np.array([b.angle_rad for b in bearers])[:, None]
    du = np.array([b.width for b in bearers])[:, None] / 2.0 * np.array([[-1.0, 1.0, 1.0, -1.0]])
    dv = np.array([b.length for b in bearers])[:, None] / 2.0 * np.array([[-1.0, -1.0, 1.0, 1.0]])
    c, si = np.cos(angle), np.sin(angle)
    return np.stack([s + du * c - dv * si, y + du * si + dv * c], axis=-1).reshape(-1, 2)


def preview_work(project: ProjectState, req: wire.JunctionPreviewParams) -> HandlerResult:
    family = junction_core.resolve(project, req.family)
    placement = junction_commands.placement_of(req.placement, family)
    turnout = junction_core.turnout_for(project, family)
    try:
        solved = junction_core.solve_placement(project, family, turnout, placement)
    except JunctionInfeasible as exc:
        args = junction_messages.named(exc.key, exc.message_args)
        result = wire.JunctionPreviewResult(
            seq=req.seq,
            feasible=False,
            key=exc.key,
            args=args,
            message=junction_messages.sentence(exc.key, args),
        )
        empty = np.zeros((0, 3), dtype="<f4")
        return msgspec.to_builtins(result), {"leg_points": empty, "rail_points": empty, "bearer_quads": empty}
    result, blobs = preview_geometry(project, solved)
    return msgspec.to_builtins(msgspec.structs.replace(result, seq=req.seq)), blobs


async def handle_junction_preview(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    """The ghost of a junction. Previews are evaluated one at a time, and one that a newer one has superseded
    is answered `superseded`, as `design.preview` does."""
    project = require_project(session)
    req = convert(params, wire.JunctionPreviewParams)
    cache = project.junctions
    cache.preview_seq = max(cache.preview_seq, req.seq)
    async with cache.preview_lock:
        if cache.preview_seq != req.seq:
            return msgspec.to_builtins(wire.JunctionPreviewResult(seq=req.seq, superseded=True)), {}
        async with session.gate:
            return await asyncio.to_thread(preview_work, project, req)


# --- network.get and topology.validate --------------------------------------------------------------------


def network_of(
    project: ProjectState, mode: str, variant_id: str | None = None
) -> junction_network.DerivedNetwork:
    """The derived network of `mode` on `variant_id`, default the active variant, cached by the variant, the
    mode and the document revision (T-250)."""
    variant = project.active_variant_id() if variant_id is None else variant_id
    return project.junctions.network(
        project.revision,
        variant,
        mode,
        lambda: junction_network.derive(project, mode, variant),
    )


def handle_network_get(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = require_project(session)
    req = convert(params, wire.NetworkGetParams)
    derived = network_of(project, req.mode)
    return msgspec.to_builtins(junction_network.network_dto(derived, project.revision, req.mode)), {}


def handle_topology_validate(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = require_project(session)
    req = convert(params, wire.TopologyValidateParams)
    issues = junction_network.validate(network_of(project, req.mode))
    dtos = tuple(issue.dto() for issue in issues)
    result = wire.TopologyValidateResult(
        revision=project.revision,
        mode=req.mode,
        warnings=tuple(dto.message for dto in dtos),
        warning_refs=dtos,
    )
    return msgspec.to_builtins(result), {}


# --- junction.mesh ----------------------------------------------------------------------------------------


def _centre_y(project: ProjectState, solved: Solved, track: str, stations: np.ndarray) -> np.ndarray:
    """The lateral offset, in the main track's LRS, of the centre line a rail belongs to at `stations`."""
    main = solved.main
    if track == solved.placement.main:
        return np.zeros_like(stations)
    alignment: Alignment | None = solved.tracks.get(track)
    if alignment is None:
        keys = leg_keys(solved.solution.legs)
        for key, leg in zip(keys, solved.solution.legs, strict=True):
            if key == track:
                alignment = evaluate_full(leg.design).alignment
                break
    if alignment is None:
        return np.zeros_like(stations)
    samples = bake_stations(alignment, 0.5, None)
    # Only the stretch of the track the junction covers: projecting the whole of a second track onto the main
    # one took about 25 s per crossover on Kralupy (T-188).
    for extent_track, lo, hi in solved.solution.extent:
        if extent_track == track:
            near = samples[(samples >= lo - _CENTRE_MARGIN_M) & (samples <= hi + _CENTRE_MARGIN_M)]
            if len(near) >= 2:
                samples = near
            break
    xy = alignment.horizontal.point(samples)
    s, y = project_xy(main, xy)
    order = np.argsort(s)
    return np.interp(stations, s[order], y[order])


def rail_sides(project: ProjectState, solved: Solved) -> tuple[int, ...]:
    """Each rail line's head side (+1 towards the main track's left): away from its centre line, or towards it
    for a check or a wing rail."""
    sides = []
    for rail in solved.solution.components.rails:
        points = np.asarray(rail.points, dtype=np.float64).reshape(-1, 2)
        middle = points[len(points) // 2 : len(points) // 2 + 1]
        offset = float(middle[0, 1] - _centre_y(project, solved, rail.track, middle[:, 0])[0])
        side = 1 if offset >= 0.0 else -1
        sides.append(-side if rail.role in FLANGE_SIDED else side)
    return tuple(sides)


def mesh_work(project: ProjectState, junction_id: str) -> HandlerResult:
    _row, record = junction_core.row_of(project, junction_id)
    try:
        solved = junction_core.solve_record(project, junction_id, record)
    except JunctionInfeasible as exc:
        raise junction_core.refusal_of(exc) from None
    family = solved.family.family
    head = 0.072 if family.rail is None else float(family.rail.head_width_m)
    lo, hi = _extent_on_main(solved)
    ranges = track_detail.ranges_of(project, record.placement.main, solved.main)
    own = replace(
        track_detail.range_at(ranges, (lo + hi) / 2.0),
        rail_head_width_m=head,
        rail_foot_width_m=rail_foot_width_m(head),
    )
    components = solved.solution.components
    if not own.has_sleepers:  # a track in paving shows none, inside a junction as beside it
        components = replace(components, bearers=())
    sides = rail_sides(project, solved)
    mesh = junction_mesh(
        solved.main,
        components,
        sides,
        head_width_m=head,
        rail_height_m=own.rail_height_m,
        fastening_height_m=own.fastening_height_m,
    )
    base = base_of(project)
    centre = frames(solved.main, np.array([(lo + hi) / 2.0])).origin[0]
    tile = np.round(centre)
    local = mesh.vertices - tile
    origin = points_to_godot(tile[None, :], base, dtype=np.float64)[0]
    chunk = wire.JunctionMeshChunkDTO(
        chunk_index=0,
        tile_origin=(float(origin[0]), float(origin[1]), float(origin[2])),
        vertex_count=len(mesh.vertices),
        index_count=len(mesh.indices),
    )
    result = wire.JunctionMeshResult(
        junction_id=junction_id,
        revision=project.revision,
        materials=MATERIALS,
        chunks=(chunk,),
        sleeper_type=own.sleeper_type,
        track=track_detail.range_dto(own, solved.main.cant.gauge_mm),
    )
    blobs = {
        "vertices_0": vector_to_godot(local, dtype=np.float32),
        "normals_0": vector_to_godot(mesh.normals, dtype=np.float32),
        "uvs_0": mesh.uvs.astype(np.float32),
        "indices_0": mesh.indices.astype("<i4"),
        "material_0": mesh.material.astype("<u2"),
        "seats_0": _seat_rows(solved, components, sides, head, own, tile),
    }
    return msgspec.to_builtins(result), blobs


def _seat_rows(solved: Solved, components, sides, head: float, own: TrackRange, tile) -> np.ndarray:
    """The fastenings of the bearers as the reply's `seats_<i>` rows; none where the section has none."""
    if own.fastening_type == NONE:
        return np.zeros((0, 10), dtype=np.float32)
    seats = fastening_seats(solved.main, components, sides, head_width_m=head, seat_depth_m=own.seat_depth_m)
    return np.column_stack(
        [
            vector_to_godot(seats.origin - tile, dtype=np.float32),
            vector_to_godot(seats.across, dtype=np.float32),
            vector_to_godot(seats.up, dtype=np.float32),
            seats.both.astype(np.float32),
        ]
    )


def _extent_on_main(solved: Solved) -> tuple[float, float]:
    for track, lo, hi in solved.solution.extent:
        if track == solved.placement.main:
            return float(lo), float(hi)
    station = solved.placement.station
    return station, station


async def handle_junction_mesh(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = require_project(session)
    req = convert(params, wire.JunctionMeshParams)
    junction_core.row_of(project, req.id)
    async with session.gate:
        return await asyncio.to_thread(mesh_work, project, req.id)
