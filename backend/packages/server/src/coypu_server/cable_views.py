"""The cables' reads (T-282, ADR 0031): `cable.list`, `cable.scene`, and the parts `corridor.section` returns.

The document is read on the event loop into a `CableNetwork`; the routes are laid out and meshed on a worker
thread. A mesh goes out as float32 in Godot axes relative to an origin near it (tile-local), its triangles
wound clockwise seen from outside, as Godot draws front faces.
"""

from __future__ import annotations

from typing import Any, Final

import msgspec
import numpy as np

from coypu_design.cables.cable import SYSTEMS
from coypu_design.cables.checks import LIMITS, laid_in
from coypu_design.cables.mesh import cable_line, cable_tube, join, route_meshes
from coypu_design.cables.path import Piece
from coypu_design.cables.section import Laid, cuts_of, parts_of
from coypu_design.message_keys import MESSAGES as DESIGN_MESSAGES
from coypu_kernel.crs import BasePoint, to_local, vector_to_godot
from coypu_kernel.messages import render
from coypu_protocol import messages
from coypu_protocol import messages_cable as wire
from coypu_protocol.spec import MessageRef
from coypu_server import check_view, handlers
from coypu_server.cable_scene import CableNetwork, Heights, network_of, routes_of, types_of
from coypu_server.session import ProjectState, Session

HandlerResult = tuple[dict[str, Any], dict[str, Any]]
TILE_M: Final = 512.0
EPS_M: Final = 1e-6


def limits_of(project: ProjectState) -> dict[str, float | None]:
    """The limits of the cable checks: the strictest of the active packs of the modes the variant's designs
    have, each at no speed (a pack's `common`)."""
    packs = check_view.active_packs(project)
    modes = {str(entry.design.mode) for entry in check_view.active_designs(project).values()}
    found: dict[str, float | None] = {}
    for name in LIMITS:
        values = [packs[mode].limit(name, mode, None) for mode in sorted(modes) if mode in packs]
        known = [value for value in values if value is not None]
        found[name] = max(known) if known else None
    return found


def piece_dto(piece: Piece) -> wire.CablePieceDTO:
    return wire.CablePieceDTO(
        kind=piece.kind,
        type=piece.type,
        alignment_id=piece.alignment_id,
        s_from=piece.s_from,
        s_to=piece.s_to,
        offset=piece.offset,
        y_from=piece.y_from,
        y_to=piece.y_to,
        points=piece.points,
        level=piece.level,
        surface_z=piece.surface_z,
        parameters=dict(piece.parameters),
    )


def _type_dtos(project: ProjectState) -> tuple[wire.CableRouteTypeDTO, ...]:
    return tuple(
        wire.CableRouteTypeDTO(
            name=entry.type.name,
            sha256=entry.record.sha256,
            form=entry.type.form,
            description=entry.type.description,
            source=entry.source,
            parameters=entry.type.values,
        )
        for entry in types_of(project)
    )


def _route_dtos(network: CableNetwork) -> tuple[wire.CableRouteDTO, ...]:
    return tuple(
        wire.CableRouteDTO(
            id=row.id,
            guid=record.guid,
            name=record.name,
            status=row.status or "",
            length_m=network.paths[row.id].length,
            pieces=tuple(piece_dto(piece) for piece in record.pieces),
            stretches=tuple(
                wire.CableStretchDTO(
                    piece=stretch.index,
                    form=stretch.form,
                    type_name=stretch.type.name,
                    start=stretch.start,
                    end=stretch.end,
                    no_ground=stretch.no_ground,
                    clipped=stretch.clipped,
                )
                for stretch in network.paths[row.id].stretches
            ),
        )
        for row, record in network.rows
    )


def _cable_dtos(network: CableNetwork) -> tuple[wire.CableDTO, ...]:
    rows = {row.id: (row, record) for row, record in network.cable_rows}
    found = []
    for fact in network.facts():
        row, record = rows[fact.id]
        path = network.paths[fact.cable.route_id]
        names, leads = [], []
        for end in (fact.cable.from_id, fact.cable.to_id):
            item = network.objects.get(end)
            names.append("" if item is None else item.name)
            lead = None if item is None else path.nearest(item.position[0], item.position[1])[1]
            leads.append(lead if lead is not None and np.isfinite(lead) else None)
        spec = {name: getattr(fact.cable, name) for name in wire.CableSpecDTO.__struct_fields__}
        found.append(
            wire.CableDTO(
                id=fact.id,
                guid=record.guid,
                status=row.status or "",
                cable=wire.CableSpecDTO(**spec),
                start=fact.run.start,
                end=fact.run.end,
                route_m=fact.run.route_m,
                length_m=fact.run.length_m,
                from_name=names[0],
                to_name=names[1],
                lead_from_m=leads[0],
                lead_to_m=leads[1],
            )
        )
    return tuple(found)


def list_work(
    network: CableNetwork, types: tuple[wire.CableRouteTypeDTO, ...], revision: int
) -> HandlerResult:
    issues, not_checked = network.issues()
    result = wire.CableListResult(
        revision=revision,
        systems=SYSTEMS,
        types=types,
        routes=_route_dtos(network),
        cables=_cable_dtos(network),
        objects=tuple(
            wire.CableObjectDTO(
                id=item.id,
                name=item.name,
                role=item.role,
                alignment_id=item.alignment_id,
                station=item.station,
            )
            for item in network.objects.values()
        ),
        issues=tuple(
            wire.CableIssueDTO(
                message=MessageRef(
                    issue.key, dict(issue.args), render(DESIGN_MESSAGES, issue.key, issue.args)
                ),
                route_id=issue.route_id,
                cable_id=issue.cable_id,
                start=issue.start,
                end=issue.end,
            )
            for issue in issues
        ),
        not_checked=not_checked,
    )
    return msgspec.to_builtins(result), {}


async def _heights(session: Session, project: ProjectState) -> Heights | None:
    cache = await handlers._ensure_terrain(session, project)
    return None if cache.stack is None else handlers._bare_ground(cache.stack)


async def handle_cable_list(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = handlers._require_project(session)
    handlers._convert(params, wire.CableListParams)
    heights = await _heights(session, project)
    network = network_of(project, heights, limits=limits_of(project))
    return await handlers._offload(session, list_work, network, _type_dtos(project), project.revision)


# --- the 3D scene -----------------------------------------------------------------------------------------


def _tiles(points: np.ndarray, corners: np.ndarray) -> list[tuple[np.ndarray, np.ndarray]]:
    """The faces (or the segments) of `corners`, (n, 3) or (n, 2) indices into `points`, by the tile their
    middle lies in: each tile's origin and its rows of `corners`. A route kilometres long so keeps its
    float32 points near an origin."""
    middle = points[corners].mean(axis=1)
    tiles, which = np.unique(np.floor(middle[:, [0, 2]] / TILE_M), axis=0, return_inverse=True)
    out = []
    for index, (x, z) in enumerate(tiles):
        origin = np.array([(x + 0.5) * TILE_M, 0.0, (z + 0.5) * TILE_M])
        origin[1] = np.round(float(points[:, 1].mean()) / TILE_M) * TILE_M
        out.append((origin, corners[which.reshape(-1) == index]))
    return out


def _segments(line: np.ndarray) -> np.ndarray:
    return np.stack([line[:-1], line[1:]], axis=1).reshape(-1, 3)


def scene_work(network: CableNetwork, base: BasePoint, revision: int) -> HandlerResult:
    """The meshes of every route: its solids by kind, then its cables by system, as tubes and as lines."""
    groups: list[wire.CableSceneGroup] = []
    blobs: dict[str, np.ndarray] = {}

    def add(kind: str, route_id: str, vertices, normals=None, indices=None, system: str = "") -> None:
        if not len(vertices):
            return
        points = np.asarray(vector_to_godot(to_local(vertices, base), dtype=np.float64))
        solid = normals is not None
        # the axis order of Godot turns a face over, so its last two corners change places
        corners = np.asarray(indices, np.int64).reshape(-1, 3)[:, [0, 2, 1]] if solid else None
        for origin, part in _tiles(points, corners if solid else np.arange(len(points)).reshape(-1, 2)):
            index = len(groups)
            used, turned = np.unique(part, return_inverse=True) if solid else (part.reshape(-1), part)
            blobs[f"vertices_{index}"] = np.ascontiguousarray(points[used] - origin, dtype=np.float32)
            if solid:
                normal = vector_to_godot(np.asarray(normals)[used])
                blobs[f"normals_{index}"] = np.ascontiguousarray(normal, dtype=np.float32)
                blobs[f"indices_{index}"] = np.ascontiguousarray(turned.reshape(-1), dtype=np.int32)
            count = part.size if solid else 0
            place = (float(origin[0]), float(origin[1]), float(origin[2]))
            groups.append(wire.CableSceneGroup(kind, route_id, place, len(used), count, system))

    facts = network.facts()
    ends = {item.id: np.array(item.position) for item in network.objects.values()}
    for route_id, path in network.paths.items():
        for kind, mesh in sorted(route_meshes(path).items()):
            add(kind, route_id, mesh.vertices, mesh.normals, mesh.indices)
        own = [fact for fact in facts if fact.cable.route_id == route_id]
        for system in SYSTEMS:
            lines = [cable_line(path, fact, own, ends) for fact in own if fact.cable.system == system]
            lines = [line for line in lines if len(line) >= 2]
            if not lines:
                continue
            tube = join([cable_tube(line) for line in lines])
            add("cable", route_id, tube.vertices, tube.normals, tube.indices, system)
            add("cable_lines", route_id, np.vstack([_segments(line) for line in lines]), system=system)
    result = wire.CableSceneResult(revision=revision, groups=tuple(groups))
    return msgspec.to_builtins(result), blobs


async def handle_cable_scene(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = handlers._require_project(session)
    handlers._convert(params, wire.CableSceneParams)
    heights = await _heights(session, project)
    network = network_of(project, heights)
    base = project.base_point or BasePoint(0.0, 0.0, 0.0)
    return await handlers._offload(session, scene_work, network, base, project.revision)


# --- the cross-section ------------------------------------------------------------------------------------


def crossing(project: ProjectState, alignment_id: str, heights: Heights | None) -> CableNetwork | None:
    """The network a section of the design could cut, taken on the event loop; None without a route."""
    if not routes_of(project):
        return None
    network = network_of(project, heights, also=(alignment_id,))
    return network if network.rows and alignment_id in network.alignments else None


def section_cables(
    network: CableNetwork, alignment_id: str, station: float
) -> tuple[messages.SectionCableDTO, ...]:
    """What the section of a design at `station` cuts of the cables (contract 5), back to front."""
    alignment = network.alignments[alignment_id]
    facts = network.facts()
    names = {row.id: record.name for row, record in network.rows}
    names |= {fact.id: fact.cable.name for fact in facts}
    out: list[messages.SectionCableDTO] = []
    for route_id, path in network.paths.items():
        for cut in cuts_of(path, alignment_id, alignment, station):
            held = [
                Laid(fact.id, fact.cable.system)
                for fact in laid_in(cut.stretch, facts, route_id)
                if min(fact.run.start, fact.run.end) - EPS_M
                <= cut.chainage
                <= max(fact.run.start, fact.run.end) + EPS_M
            ]
            out.extend(
                messages.SectionCableDTO(
                    id=part.cable_id or route_id,
                    name=names.get(part.cable_id or route_id, ""),
                    part=part.part,
                    material=part.material,
                    system=part.system,
                    polygon=tuple((float(y), float(h)) for y, h in part.ring),
                )
                for part in parts_of(cut, held)
            )
    return tuple(out)
