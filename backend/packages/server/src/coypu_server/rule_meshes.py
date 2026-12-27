"""`generator.mesh` (T-198): the swept meshes of a rule generator whose layout sweeps a section.

A platform section (T-197) is a straight extrusion in its item, anchored on the track. On a curve, or with
cant, the straight body would leave the track, so its drawing is baked here instead, as the track mesh is: the
section's extrusion profile is carried along `platform.edge`, the edge in the canted track plane, by
`sweep_profile`. Each generated section is one chunk, with the blob layout and `tile_origin` of
`junction.mesh`. The object keeps its straight instance in `object.instances` for picking and the Inspector;
the client draws this mesh in its place.

The profile point `(u, v)` of an extrusion at `(ty, tz)` in the item's frame lies `ty + u` across and `tz + v`
up from the edge, across meaning away from the track: a section turned by pi (the right side) is mirrored, and
its profile is reversed so its triangles still face out.
"""

from __future__ import annotations

import asyncio
import math
from dataclasses import dataclass, replace
from typing import Any, Final

import msgspec
import numpy as np

from coypu_design.placement.item import Item
from coypu_design.placement.pose import as_matrix
from coypu_design.placement.primitives import triangulate
from coypu_design.systems import platform
from coypu_document.placement_rows import ObjectRecord
from coypu_io_mesh.profiles import Profile
from coypu_io_mesh.sweep import profile_indices, ring_of, sweep_profile
from coypu_kernel.crs import points_to_godot, vector_to_godot
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.lrs import frames
from coypu_kernel.sampling import bake_stations
from coypu_model.anchor import LrsAnchor
from coypu_protocol import messages as wire
from coypu_protocol.messages import ErrorCode
from coypu_server import placement_commands as placement
from coypu_server import rule_generators
from coypu_server.placement_scene import Library, alignment_of, refused
from coypu_server.placement_views import base_of, convert, require_project
from coypu_server.session import ProjectState, Session

HandlerResult = tuple[dict[str, Any], dict[str, np.ndarray]]
NO_SWEPT_MESH: Final = "generator.no_swept_mesh"
SWEPT_KINDS: Final = frozenset({"platform"})
"""The layout kinds whose sections are drawn swept."""
SPACING_M: Final = 2.0
CHORD_ERROR_M: Final = 0.002
EXTRUSION: Final = "extrusion"


def _identity_rotation(matrix: np.ndarray) -> bool:
    return bool(np.allclose(matrix[:3, :3], np.eye(3), atol=1e-12))


def section_stations(alignment: Alignment, low: float, high: float) -> np.ndarray:
    """The stations a section is swept at: the track mesh's samples inside `[low, high]`, and both ends."""
    baked = bake_stations(alignment, SPACING_M, CHORD_ERROR_M)
    inside = baked[(baked > low) & (baked < high)]
    return np.unique(np.concatenate([[low], inside, [high]]))


def swept_section(
    alignment: Alignment,
    anchor: LrsAnchor,
    length: float,
    profile: np.ndarray,
    offset: tuple[float, float],
    stations: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """One extrusion of a section swept along its edge at `stations`: `(vertices, normals, uvs, indices)`,
    float64 project coordinates (E, N, H), the indices counter-clockwise from outside (the tube, then its two
    caps). A corner of the section that turns by more than `sweep.CREASE_DEG` stands twice in each ring of the
    tube, once per face (T-300); the edge itself is the profile point `(-ty, -tz)` of the extrusion at
    `(ty, tz)`."""
    sign = 1.0 if math.cos(anchor.heading_offset) >= 0.0 else -1.0
    points = np.asarray(profile, dtype=np.float64) + np.asarray(offset, dtype=np.float64)
    signed = 0.5 * float(
        np.sum(points[:, 0] * np.roll(points[:, 1], -1) - np.roll(points[:, 0], -1) * points[:, 1])
    )
    if signed < 0.0:
        points = points[::-1]
    if sign < 0.0:
        points = points[::-1]
    fr = frames(alignment, stations)
    edge = platform.edge(alignment, anchor, length, stations)
    carried = replace(fr, origin=edge, left=sign * fr.left)
    section = Profile("section", points, True)
    vertices, normals, uvs = sweep_profile(section, carried)
    k = len(points)
    n = len(stations)
    tube = profile_indices(n, section).reshape(-1, 3)
    corners = ring_of(section).first
    # The caps face along and against the track; their own vertices, so their normals are flat.
    true_points = points.copy()
    true_points[:, 0] *= sign
    caps = triangulate([(float(u), float(v)) for u, v in true_points]).reshape(-1, 3)
    start = vertices[corners]
    end = vertices[len(vertices) - len(vertices) // n + corners]
    cap_vertices = np.concatenate([start, end])
    cap_normals = np.concatenate([np.tile(-fr.tangent[0], (k, 1)), np.tile(fr.tangent[-1], (k, 1))])
    cap_uvs = np.concatenate([points, points])
    base = len(vertices)
    cap_indices = np.concatenate([caps[:, [0, 2, 1]] + base, caps + base + k])
    return (
        np.concatenate([vertices, cap_vertices]),
        np.concatenate([normals, cap_normals]),
        np.concatenate([uvs, cap_uvs]),
        np.concatenate([tube, cap_indices]).astype(np.int32).reshape(-1),
    )


def _extrusions(
    item: Item, parameters: dict[str, float]
) -> list[tuple[np.ndarray, float, tuple[float, float], str]]:
    """The extrusions of an item for its parameters: profile, length, `(ty, tz)` and material. Only an
    extrusion along the item's x (an unturned one) is swept."""
    found = []
    for primitive in item.resolve(parameters).primitives:
        if primitive.kind != EXTRUSION:
            continue
        matrix = as_matrix(primitive.transform)
        if not _identity_rotation(matrix):
            continue
        found.append(
            (
                np.asarray(primitive.profile, dtype=np.float64),
                float(primitive.length),
                (float(matrix[1, 3]), float(matrix[2, 3])),
                primitive.material,
            )
        )
    return found


@dataclass(frozen=True)
class SweptMesh:
    """One generated section's swept mesh: float64 project coordinates, triangles clockwise from outside."""

    vertices: np.ndarray  # (n, 3) E, N, H
    normals: np.ndarray  # (n, 3)
    uvs: np.ndarray  # (n, 2)
    indices: np.ndarray  # (m,) <i4
    material: np.ndarray  # (m / 3,) into `materials`
    materials: tuple[str, ...]


def object_mesh(project: ProjectState, library: Library, record: ObjectRecord) -> SweptMesh | None:
    """The swept mesh of one generated section, or None when it cannot be drawn (its track is missing)."""
    anchor = record.placement
    if not isinstance(anchor, LrsAnchor):
        return None
    alignment = alignment_of(project, anchor.alignment_id)
    if alignment is None:
        return None
    definition_record = library.record(record.ref)
    definition = None if definition_record is None else library.parsed(definition_record)
    if not isinstance(definition, Item):
        return None
    names: list[str] = []
    vertices, normals, uvs, indices, material = [], [], [], [], []
    first = 0
    for profile, length, offset, name in _extrusions(definition, record.parameter_map()):
        low, high = platform.extent(anchor, length)
        low, high = max(low, alignment.station_start), min(high, alignment.station_end)
        if high <= low:
            continue
        stations = section_stations(alignment, low, high)
        v, nrm, uv, tri = swept_section(alignment, anchor, length, profile, offset, stations)
        if name not in names:
            names.append(name)
        vertices.append(v)
        normals.append(nrm)
        uvs.append(uv)
        indices.append(tri + first)
        material.append(np.full(len(tri) // 3, names.index(name), dtype="<u2"))
        first += len(v)
    if not vertices:
        return None
    return SweptMesh(
        np.concatenate(vertices),
        np.concatenate(normals),
        np.concatenate(uvs),
        np.concatenate(indices).reshape(-1, 3)[:, [0, 2, 1]].reshape(-1).astype("<i4"),
        np.concatenate(material),
        tuple(names),
    )


def mesh_work(project: ProjectState, generator_id: str) -> HandlerResult:
    row, record = placement.generator_row(project, generator_id)
    rule = None
    definition = project.definitions.get(record.ref)
    if definition is not None and definition.kind == rule_generators.DEFINITION_KIND:
        rule = rule_generators.parsed(definition)
    if rule is None or rule.kind not in SWEPT_KINDS:
        raise refused(
            ErrorCode.BAD_PARAMS,
            NO_SWEPT_MESH,
            f"the generator '{generator_id}' sweeps no section: only a platform rule's is drawn swept",
            id=generator_id,
        )
    library = Library(project)
    base = base_of(project)
    materials: list[str] = []
    chunks: list[wire.SweptMeshChunkDTO] = []
    blobs: dict[str, np.ndarray] = {}
    outputs = sorted(placement.outputs_of(project, row.id), key=lambda pair: (pair[1].slot or "", pair[0].id))
    for object_row, object_record in outputs:
        swept = object_mesh(project, library, object_record)
        if swept is None:
            continue
        remap = []
        for name in swept.materials:
            if name not in materials:
                materials.append(name)
            remap.append(materials.index(name))
        index = len(chunks)
        tile = np.round(swept.vertices[len(swept.vertices) // 2])
        origin = points_to_godot(tile[None, :], base, dtype=np.float64)[0]
        chunks.append(
            wire.SweptMeshChunkDTO(
                chunk_index=index,
                tile_origin=(float(origin[0]), float(origin[1]), float(origin[2])),
                vertex_count=len(swept.vertices),
                index_count=len(swept.indices),
                object_id=object_row.id,
                slot=object_record.slot or "",
            )
        )
        blobs[f"vertices_{index}"] = vector_to_godot(swept.vertices - tile, dtype=np.float32)
        blobs[f"normals_{index}"] = vector_to_godot(swept.normals, dtype=np.float32)
        blobs[f"uvs_{index}"] = swept.uvs.astype(np.float32)
        blobs[f"indices_{index}"] = swept.indices
        blobs[f"material_{index}"] = np.asarray(remap, dtype="<u2")[swept.material]
    result = wire.GeneratorMeshResult(
        generator_id=row.id, revision=project.revision, materials=tuple(materials), chunks=tuple(chunks)
    )
    return msgspec.to_builtins(result), blobs


async def handle_generator_mesh(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = require_project(session)
    req = convert(params, wire.GeneratorMeshParams)
    placement.generator_row(project, req.id)
    async with session.gate:
        return await asyncio.to_thread(mesh_work, project, req.id)
