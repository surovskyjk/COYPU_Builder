"""The drainage's reads (T-330, ADR 0033): `drainage.list`, `drainage.scene`, `drainage.preview`, and the
parts `corridor.section` returns.

The document is read on the event loop into a `DrainageNetwork`; it is laid out, checked and meshed on a
worker thread. A mesh goes out as float32 in Godot axes relative to an origin near it (tile-local), its
triangles wound clockwise seen from outside, as Godot draws front faces, and element by element, so that a
triangle that was clicked names its node or its link.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import replace
from typing import Any, Final

import msgspec
import numpy as np

from coypu_design.drainage.checks import ABOVE_GROUND
from coypu_design.drainage.cross_section import parts_at
from coypu_design.drainage.levels import LaidLink, PlacedNode, Site, place_node
from coypu_design.drainage.mesh import Solid, solids
from coypu_design.drainage.network import ABSOLUTE, INVERT_BASES, SIDES, SURFACE, Level, Link, Node
from coypu_design.drainage.section_ditch import turning_points
from coypu_design.earthworks import section_line
from coypu_design.message_keys import MESSAGES as DESIGN_MESSAGES
from coypu_design.trenches import join
from coypu_kernel.crs import BasePoint, to_local, vector_to_godot
from coypu_kernel.messages import render
from coypu_protocol import messages
from coypu_protocol import messages_drainage as wire
from coypu_protocol.spec import ErrorCode, MessageRef
from coypu_server import handlers
from coypu_server.drainage_commands import checked_link, checked_node, refuse_long
from coypu_server.drainage_scene import (
    CorridorRead,
    DrainageNetwork,
    Heights,
    corridor_reads,
    has_drainage,
    links_of,
    narrowed,
    network_of,
    nodes_of,
    parts_of,
    refuse,
)
from coypu_server.errors import ProtocolError
from coypu_server.mesh_tiles import tiles
from coypu_server.session import ProjectState, Session

HandlerResult = tuple[dict[str, Any], dict[str, Any]]
Facts = dict[str, tuple[str, str]]
"""The GUID and the status of each row, by its id."""
KIND_ORDER: Final = (
    "ditch",
    "lining",
    "channel",
    "cover",
    "grating",
    "outfall",
    "bore",
    "flow",
    "trench",
    "pipe",
    "drain",
    "manhole",
    "inlet",
    "soakaway",
    "arrow",
)


# --- the rows ---------------------------------------------------------------------------------------------


def _finite(value: float) -> float | None:
    return float(value) if math.isfinite(value) else None


def _level(level: Any) -> wire.DrainageLevelDTO:
    return wire.DrainageLevelDTO(level.basis, level.value)


def node_spec(node_id: str, node: Node) -> wire.DrainageNodeSpecDTO:
    return wire.DrainageNodeSpecDTO(
        kind=node.kind,
        id=node_id,
        name=node.name,
        part=node.part,
        parameters=dict(node.parameters),
        alignment_id=node.alignment_id,
        s=node.s,
        y=node.y,
        e=node.e,
        n=node.n,
        invert=_level(node.invert),
        top=_level(node.top),
        receives=node.receives,
    )


def link_spec(link_id: str, link: Link) -> wire.DrainageLinkSpecDTO:
    named = (
        "kind",
        "from_id",
        "to_id",
        "name",
        "part",
        "course",
        "points",
        "drop_from_m",
        "drop_to_m",
        "side",
        "structure_id",
    )
    values = {name: getattr(link, name) for name in named}
    return wire.DrainageLinkSpecDTO(id=link_id, parameters=dict(link.parameters), **values)


def _node_dto(node_id: str, placed: PlacedNode, facts: Facts) -> wire.DrainageNodeDTO:
    guid, status = facts.get(node_id, ("", ""))
    e, n = (None, None) if placed.place is None else placed.place
    return wire.DrainageNodeDTO(
        id=node_id,
        guid=guid,
        status=status,
        node=node_spec(node_id, placed.node),
        e=e,
        n=n,
        datum=placed.datum,
        invert=placed.invert,
        top=placed.top,
        surface=placed.surface,
        depth=placed.depth,
        reason=placed.reason,
    )


def _link_dto(link_id: str, laid: LaidLink, facts: Facts) -> wire.DrainageLinkDTO:
    guid, status = facts.get(link_id, ("", ""))
    depths = laid.depths or (None, None)
    return wire.DrainageLinkDTO(
        id=link_id,
        guid=guid,
        status=status,
        link=link_spec(link_id, laid.link),
        length_m=laid.length,
        invert_from=laid.invert_from,
        invert_to=laid.invert_to,
        gradient=laid.gradient,
        depth_min=depths[0],
        depth_max=depths[1],
        reason=laid.reason,
    )


def _facts(project: ProjectState) -> Facts:
    held = [*nodes_of(project), *links_of(project)]
    return {row.id: (record.guid, row.status or "") for row, record in held}


def _part_dtos(project: ProjectState) -> tuple[wire.DrainagePartDTO, ...]:
    return tuple(
        wire.DrainagePartDTO(
            name=entry.part.name,
            title=entry.part.title,
            sha256=entry.record.sha256,
            form=entry.part.form,
            description=entry.part.description,
            source=entry.source,
            parameters=entry.part.values,
        )
        for entry in parts_of(project)
    )


def _ditch_ends(reads: dict[str, CorridorRead]) -> tuple[wire.DrainageDitchEndDTO, ...]:
    out = []
    for design, read in reads.items():
        for side, line in zip(SIDES, read.ditches, strict=True):
            for first, last in line.runs():
                rows = slice(first, last + 1)
                turns = turning_points(line.station[rows], line.bottom[rows])
                for k in (first + int(turn) for turn in turns):
                    s, y = float(line.station[k]), float(line.offset[k])
                    e, n, ae, an, _h = (float(v[0]) for v in section_line(read.alignment, np.array([s])))
                    place = (e + y * ae, n + y * an)
                    out.append(
                        wire.DrainageDitchEndDTO(design, side, s, y, *place, invert=float(line.bottom[k]))
                    )
    return tuple(out)


def list_work(
    network: DrainageNetwork,
    facts: Facts,
    parts: tuple[wire.DrainagePartDTO, ...],
    reads: dict[str, CorridorRead],
    revision: int,
) -> HandlerResult:
    layout = network.layout
    no_ground = network.site.ground is None and not network.site.finished
    result = wire.DrainageListResult(
        revision=revision,
        parts=parts,
        nodes=tuple(_node_dto(key, placed, facts) for key, placed in layout.nodes.items()),
        links=tuple(_link_dto(key, laid, facts) for key, laid in layout.links.items()),
        systems=tuple(
            wire.DrainageSystemDTO(system.nodes, system.links, system.outlets)
            for system in network.view().systems()
        ),
        ditch_ends=_ditch_ends(reads),
        issues=tuple(
            wire.DrainageIssueDTO(
                message=MessageRef(
                    issue.key, dict(issue.args), render(DESIGN_MESSAGES, issue.key, issue.args)
                ),
                node_id=issue.node_id,
                link_id=issue.link_id,
                alignment_id=issue.alignment_id,
                s_from=issue.s_from,
                s_to=issue.s_to,
            )
            for issue in network.issues()
        ),
        not_checked=(ABOVE_GROUND,) if no_ground and network.links else (),
    )
    return msgspec.to_builtins(result), {}


def _bare_list(
    parts: tuple[wire.DrainagePartDTO, ...], reads: dict[str, CorridorRead], revision: int
) -> HandlerResult:
    """The list of a variant without drainage."""
    result = wire.DrainageListResult(
        revision=revision,
        parts=parts,
        nodes=(),
        links=(),
        systems=(),
        ditch_ends=_ditch_ends(reads),
        issues=(),
        not_checked=(),
    )
    return msgspec.to_builtins(result), {}


async def handle_drainage_list(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    """The app asks for it after every change, so a variant without drainage is answered before any corridor,
    structure or ground is read; the ends of the ditches are read then only where they are asked for."""
    project = handlers._require_project(session)
    req = handlers._convert(params, wire.DrainageListParams)
    if not has_drainage(project):
        parts = _part_dtos(project)
        if not req.ditch_ends:
            return _bare_list(parts, {}, project.revision)
        return await handlers._offload(session, _bare_list, parts, corridor_reads(project), project.revision)
    heights = await handlers._structure_heights(session, project)
    network = network_of(project, heights, checked=True)
    held = (_facts(project), _part_dtos(project), corridor_reads(project), project.revision)
    return await handlers._offload(session, list_work, network, *held)


# --- the 3D scene -----------------------------------------------------------------------------------------


def packed(
    found: Sequence[Solid], base: BasePoint
) -> tuple[tuple[wire.DrainageSceneGroup, ...], dict[str, np.ndarray]]:
    """The solids as groups by kind and tile, with their blobs. A group's triangles come element by
    element."""
    groups: list[wire.DrainageSceneGroup] = []
    blobs: dict[str, np.ndarray] = {}
    by_kind: dict[str, list[Solid]] = {}
    for solid in found:
        by_kind.setdefault(solid.kind, []).append(solid)
    for kind in sorted(by_kind, key=KIND_ORDER.index):
        held = by_kind[kind]
        ids = list(dict.fromkeys(solid.id for solid in held))
        mesh = join([solid.mesh for solid in held])
        owner = np.repeat(
            [ids.index(solid.id) for solid in held], [len(solid.mesh.indices) // 3 for solid in held]
        )
        points = np.asarray(vector_to_godot(to_local(mesh.vertices, base), dtype=np.float64))
        normals = vector_to_godot(mesh.normals)
        # the axis order of Godot turns a face over, so its last two corners change places
        corners = mesh.indices.reshape(-1, 3)[:, [0, 2, 1]]
        for origin, rows in tiles(points, corners):
            rows = rows[np.argsort(owner[rows], kind="stable")]
            used, turned = np.unique(corners[rows], return_inverse=True)
            index = len(groups)
            blobs[f"vertices_{index}"] = np.ascontiguousarray(points[used] - origin, dtype=np.float32)
            blobs[f"normals_{index}"] = np.ascontiguousarray(normals[used], dtype=np.float32)
            blobs[f"indices_{index}"] = np.ascontiguousarray(turned.reshape(-1), dtype=np.int32)
            own, first, count = np.unique(owner[rows], return_index=True, return_counts=True)
            elements = tuple(
                wire.DrainageSceneElement(ids[int(k)], 3 * int(a), 3 * int(c))
                for k, a, c in zip(own, first, count, strict=True)
            )
            place = (float(origin[0]), float(origin[1]), float(origin[2]))
            groups.append(wire.DrainageSceneGroup(kind, place, len(used), 3 * len(rows), elements))
    return tuple(groups), blobs


def scene_work(network: DrainageNetwork, base: BasePoint, revision: int) -> HandlerResult:
    groups, blobs = packed(solids(network.layout, network.forms), base)
    return msgspec.to_builtins(wire.DrainageSceneResult(revision=revision, groups=groups)), blobs


def _base(project: ProjectState) -> BasePoint:
    return project.base_point or BasePoint(0.0, 0.0, 0.0)


async def handle_drainage_scene(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = handlers._require_project(session)
    handlers._convert(params, wire.DrainageSceneParams)
    heights = await handlers._structure_heights(session, project)
    network = network_of(project, heights)
    return await handlers._offload(session, scene_work, network, _base(project), project.revision)


# --- the preview ------------------------------------------------------------------------------------------


def _over_ground(node: Node, site: Site) -> Node:
    """A node whose invert is given over the ground, with the height that is there: what a new node keeps."""
    if node.invert.basis != SURFACE:
        return node
    surface = place_node(replace(node, invert=Level(ABSOLUTE)), site).surface
    if surface is None:
        raise refuse(ErrorCode.BAD_PARAMS, "drainage.no_ground")
    return replace(node, invert=Level(ABSOLUTE, surface + node.invert.value))


def _previewed(
    project: ProjectState, req: wire.DrainagePreviewParams, heights: Heights | None
) -> DrainageNetwork:
    """The part of the network a preview changes, with its nodes and links in place of the rows'."""
    held = {row.id: record.node for row, record in nodes_of(project)}
    nodes = {
        raw.id or f"node {index}": checked_node(project, raw, raw.name, (*INVERT_BASES, SURFACE))[0]
        for index, raw in enumerate(req.nodes)
    }
    if any(node.invert.basis == SURFACE for node in nodes.values()):
        site = network_of(project, heights, nodes=nodes).site
        nodes = {key: _over_ground(node, site) for key, node in nodes.items()}
    links = {}
    for index, raw in enumerate(req.links):
        links[raw.id or f"link {index}"] = checked_link(project, raw, raw.name, held | nodes)[0]
    placed = held | nodes
    for row, record in links_of(project):
        link = record.link
        moved = link.from_id in nodes or link.to_id in nodes
        if moved and row.id not in links and link.from_id in placed and link.to_id in placed:
            refuse_long(project, link, placed[link.from_id], placed[link.to_id])
    return narrowed(network_of(project, heights, nodes=nodes, links=links), nodes, links)


def preview_work(
    network: DrainageNetwork, facts: Facts, changed: frozenset[str], base: BasePoint, seq: int
) -> HandlerResult:
    layout = network.layout
    groups, blobs = packed(
        solids(layout, network.forms, [key for key in layout.nodes if key in changed]), base
    )
    result = wire.DrainagePreviewResult(
        seq=seq,
        nodes=tuple(_node_dto(key, layout.nodes[key], facts) for key in layout.nodes if key in changed),
        links=tuple(_link_dto(key, laid, facts) for key, laid in layout.links.items()),
        groups=groups,
    )
    return msgspec.to_builtins(result), blobs


async def handle_drainage_preview(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    """The ghost of a changed network. Previews are evaluated one at a time, and one that a newer one has
    superseded is answered `superseded`, as `structure.preview` does."""
    project = handlers._require_project(session)
    req = handlers._convert(params, wire.DrainagePreviewParams)
    state = project.drainage_preview
    state.seq = max(state.seq, req.seq)
    heights = await handlers._structure_heights(session, project)
    async with state.lock:
        if state.seq != req.seq:
            return msgspec.to_builtins(wire.DrainagePreviewResult(seq=req.seq, superseded=True)), {}
        try:
            network = _previewed(project, req, heights)
        except ProtocolError as exc:
            error = MessageRef(exc.key, dict(exc.message_args), str(exc))
            return msgspec.to_builtins(wire.DrainagePreviewResult(seq=req.seq, error=error)), {}
        changed = frozenset(raw.id or f"node {index}" for index, raw in enumerate(req.nodes))
        return await handlers._offload(
            session, preview_work, network, _facts(project), changed, _base(project), req.seq
        )


# --- the cross-section ------------------------------------------------------------------------------------


def crossing(project: ProjectState, alignment_id: str, heights: Heights | None) -> DrainageNetwork | None:
    """The network a section of the design could cut, taken on the event loop; None without drainage."""
    if not has_drainage(project):
        return None
    network = network_of(project, heights, also=(alignment_id,))
    return network if alignment_id in network.site.alignments else None


def section_drainage(
    network: DrainageNetwork, alignment_id: str, station: float
) -> tuple[messages.SectionDrainageDTO, ...]:
    """What the section of a design at `station` cuts of the drainage (contract 5), back to front."""
    alignment = network.site.alignments[alignment_id]
    names = {key: item.name for held in (network.nodes, network.links) for key, item in held.items()}
    return tuple(
        messages.SectionDrainageDTO(
            id=part.id,
            name=names.get(part.id, ""),
            part=part.part,
            material=part.material,
            polygon=tuple((float(y), float(h)) for y, h in part.ring),
        )
        for part in parts_at(network.layout, network.forms, alignment, station)
    )
