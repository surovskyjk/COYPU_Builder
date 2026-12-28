"""The glTF scene of a variant, collected from the session's caches (ADR 0028 §6, T-228).

The export adds no geometry of its own. Each layer's meshes come from the builders the wire answers with:
- terrain: the display tiles of the terrain cache at the finest level (`terrain.tile`), triangulated from
  their heights, with the samples that have no data left out;
- tracks: the track-mesh chunks of each alignment design (`alignment.track_mesh`), with the rails inside
  junctions left out as the wire leaves them;
- junctions: the junction meshes (`junction.mesh`);
- objects: each placed object's item mesh (`object.mesh`) at its float64 pose (`object.instances`), so objects
  that share an item and its parameters share one mesh.

What is left out is counted by reason and listed as issues with the entities (`export_issues`, T-291).

Entities carry their identity in `extras`: the entity id, the IFC GlobalId (T-222's function; an object's is
its `guid`'s, as the IFC export writes it, T-224 B), the kind, status, stage, WBS code and lineage. Layers
outside `LAYERS` (context, corridors, structures, systems) are not written.

Precision (ADR 0026 §3). Terrain tiles and objects are float64 until the writer narrows them, after the node's
origin is subtracted or, for an object, as the item's own small frame. A track chunk and a junction keep the
float32 tile-relative vertices their builder bakes, with the tile origin in float64 as the node's translation,
which is how the wire carries them.
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Final

import numpy as np

from coypu_design.placement.item import Item
from coypu_document import cable_rows, drainage_rows, label_rows, placement_rows
from coypu_document.design_tables import DesignRow
from coypu_io_ifc.guid import global_id
from coypu_io_mesh import gltf_scene as gltf
from coypu_io_mesh.building_shell import SHELL
from coypu_io_mesh.terrain_tiles import SAMPLES, lattice, tiles_for_coverage
from coypu_io_mesh.track import bake_track_chunks, merge_ranges, track_mesh_layout
from coypu_kernel.cancel import CancelToken
from coypu_kernel.crs import BasePoint, points_to_godot, quaternion_from_matrix
from coypu_kernel.lrs import frames
from coypu_server import gltf_textures, junction_core, junction_views, model_import, track_detail
from coypu_server.design_cache import evaluation_of
from coypu_server.errors import ProtocolError
from coypu_server.export_issues import IssueLog
from coypu_server.placement_scene import (
    GODOT_AXES,
    Library,
    generators_of,
    instance_matrices,
    mesh_keys,
    objects_of,
    scene,
)
from coypu_server.session import ProjectState

LAYERS: Final = (
    "terrain",
    "context",
    "tracks",
    "corridors",
    "junctions",
    "objects",
    "structures",
    "systems",
)
"""The layers this version writes, in the order the root's children hold them."""
ALIGNMENT_DESIGN_KIND: Final = "alignment_design"
JUNCTION_KIND: Final = "junction"
TRACK_CHUNK_M: Final = 250.0
TRACK_SPACING_M: Final = 1.0
EXTENT_MARGIN_M: Final = 200.0
STRETCH_STEP_M: Final = 25.0
"""The spacing of the points a stretch's box is taken from; between two the box is short by at most
`step² / 8R`, 0.8 m on a curve of 100 m, which the margin holds."""
TRACK_MATERIALS: Final = {
    "rail_left": "TrackMaterial_Rail_Placeholder",
    "rail_right": "TrackMaterial_Rail_Placeholder",
    "ballast": "TrackMaterial_Ballast_Placeholder",
}
JUNCTION_BEARER: Final = "bearer"
SLEEPER_MATERIAL: Final = "TrackMaterial_Sleeper_Placeholder"
RAIL_MATERIAL: Final = "TrackMaterial_Rail_Placeholder"
TERRAIN_MATERIAL: Final = "TerrainMaterial_Neutral"
OBJECT_DEFAULT_MATERIAL: Final = "ObjectMaterial_Default"
CORRIDOR_DEFAULT_MATERIAL: Final = "CorridorMaterial_Default_Current"
OBJECT_ROUGHNESS: Final = 0.85
ROOT_NAME: Final = "COYPU scene"


@dataclass(frozen=True)
class Box:
    """The extent of the export in E and N, metres."""

    min_e: float
    min_n: float
    max_e: float
    max_n: float

    def holds(self, e: float, n: float) -> bool:
        return self.min_e <= e <= self.max_e and self.min_n <= n <= self.max_n

    def as_tuple(self) -> tuple[float, float, float, float]:
        return (self.min_e, self.min_n, self.max_e, self.max_n)


@dataclass(frozen=True)
class Camera:
    name: str
    position: tuple[float, float, float]
    rotation: tuple[float, float, float, float]
    yfov_deg: float
    near: float
    far: float


@dataclass(frozen=True)
class Sun:
    direction: tuple[float, float, float]
    illuminance_lux: float
    colour: tuple[float, float, float]


@dataclass(frozen=True)
class Plan:
    """What one export writes: some layers of a variant inside an extent, with the cameras and the sun."""

    variant_id: str
    layers: tuple[str, ...]
    box: Box
    cameras: tuple[Camera, ...] = ()
    sun: Sun | None = None


@dataclass
class Counts:
    """What the collection left out, by reason, and as the issues a user reads (T-291)."""

    skipped: dict[str, int] = field(default_factory=dict)
    issues: IssueLog = field(default_factory=IssueLog)

    def skip(self, reason: str, count: int = 1) -> None:
        self.skipped[reason] = self.skipped.get(reason, 0) + count

    def outside(self, reason: str, entity: str | None) -> None:
        """A part of `entity`, or a tile that has no entity, lies outside the extent."""
        self.skip(reason)
        self.issues.add("gltf.outside_extent", entity)

    def refused(self, item: WireReply, project: ProjectState) -> None:
        """The answer of a wire builder that refused."""
        self.skip(item.refused)
        if item.error is not None:
            self.issues.refused(item.error, item.entity if item.entity in project.design else None)


class Materials:
    """The export's material table: each named material once, in the order the scene first uses it."""

    def __init__(
        self, table: Mapping[str, gltf.SceneMaterial], stand_ins: gltf_textures.StandIns | None = None
    ) -> None:
        self._stand_ins = stand_ins  # T-278: the project's own materials
        self._table = dict(table if stand_ins is None else stand_ins.table())
        self._index: dict[str, int] = {}
        self.items: list[gltf.SceneMaterial] = []

    def has(self, name: str) -> bool:
        return name in self._table

    def index(self, name: str, fallback: gltf.SceneMaterial | None = None) -> int:
        found = self._index.get(name)
        if found is not None:
            return found
        material = self._table.get(name) or fallback or self._table[OBJECT_DEFAULT_MATERIAL]
        self._index[name] = len(self.items)
        self.items.append(material)
        return self._index[name]

    def of_object(self, part: str, own: Mapping[str, str], fallback: gltf.SceneMaterial | None) -> int:
        """The index of an item's material `part`, by the object's own materials first (T-278)."""
        name = f"ObjectMaterial_{part}"
        made = None if self._stand_ins is None or not own else self._stand_ins.of_object(part, own)
        if made is None:
            return self.index(name, fallback)
        key = f"{name}|{own.get(part, own.get(gltf_textures.ALL_PARTS))}"
        if key not in self._index:
            self._index[key] = len(self.items)
            self.items.append(made)
        return self._index[key]

    def with_images(self) -> list[int]:
        """The indices of the materials that draw images."""
        return [index for index, material in enumerate(self.items) if material.images]


def _entity_extras(project: ProjectState, row: DesignRow) -> dict[str, Any]:
    stage = next((stage.name for stage in project.stages if stage.id == row.stage_id), "")
    wbs = next((node.code for node in project.wbs if node.id == row.wbs_id), "") if row.wbs_id else ""
    return {
        "id": str(uuid.UUID(row.id)),
        "global_id": global_id(
            placement_rows.object_of(row.data).guid if row.kind == placement_rows.OBJECT_KIND else row.id
        ),
        "kind": row.kind,
        "status": row.status or "",
        "stage": stage,
        "wbs": wbs,
        "lineage": row.lineage,
    }


def godot_placement(
    matrix: np.ndarray, base: BasePoint
) -> tuple[tuple[float, float, float], tuple[float, float, float, float], tuple[float, float, float]]:
    """A pose in project coordinates as a glTF node's translation (relative to the base point), rotation (x,
    y, z, w) and scale, all float64. The rotation carries the axis change to Godot's (ADR 0004). A mirror is a
    negative scale on the first axis, so the rotation stays proper."""
    pose = np.asarray(matrix, dtype=np.float64)
    translation = (pose[:3, 3] - base.as_array()) @ GODOT_AXES.T
    linear = GODOT_AXES @ pose[:3, :3]
    scale = np.linalg.norm(linear, axis=0)
    if np.linalg.det(linear) < 0.0:
        scale[0] = -scale[0]
    rotation = quaternion_from_matrix(linear / scale)
    return (
        (float(translation[0]), float(translation[1]), float(translation[2])),
        (float(rotation[0]), float(rotation[1]), float(rotation[2]), float(rotation[3])),
        (float(scale[0]), float(scale[1]), float(scale[2])),
    )


def rotation_between(a: Sequence[float], b: Sequence[float]) -> tuple[float, float, float, float]:
    """The unit quaternion (x, y, z, w) that turns the direction `a` onto the direction `b`."""
    va = np.asarray(a, dtype=np.float64)
    vb = np.asarray(b, dtype=np.float64)
    va = va / np.linalg.norm(va)
    vb = vb / np.linalg.norm(vb)
    dot = float(np.dot(va, vb))
    if dot > 1.0 - 1e-12:
        return (0.0, 0.0, 0.0, 1.0)
    if dot < -1.0 + 1e-12:
        axis = np.cross(va, [1.0, 0.0, 0.0])
        if np.linalg.norm(axis) < 1e-9:
            axis = np.cross(va, [0.0, 1.0, 0.0])
        axis = axis / np.linalg.norm(axis)
        return (float(axis[0]), float(axis[1]), float(axis[2]), 0.0)
    axis = np.cross(va, vb)
    quat = np.array([axis[0], axis[1], axis[2], 1.0 + dot])
    quat = quat / np.linalg.norm(quat)
    return (float(quat[0]), float(quat[1]), float(quat[2]), float(quat[3]))


def _ccw(indices: np.ndarray) -> np.ndarray:
    """The wire's triangles are clockwise from outside (Godot's front face); glTF's are counter-clockwise."""
    triangles = np.asarray(indices, dtype=np.int64).reshape(-1, 3)
    return np.ascontiguousarray(triangles[:, [0, 2, 1]])


def terrain_tile_mesh(
    tile: Any, base: BasePoint, materials: Materials
) -> tuple[gltf.SceneMesh, tuple[float, ...]]:
    """One terrain display tile as a triangulated mesh in float64 base-relative Godot axes, and its origin.

    The lattice is the one the client draws: 129 by 129 samples. A quad is cut in two where its four samples
    all have a height, and the triangles face up. A vertex's normal is the mean of its triangles' normals.
    """
    east, north = lattice(tile.level, tile.ix, tile.iy)
    height = tile.absolute_heights()
    absolute = np.stack([east.ravel(), north.ravel(), height.ravel()], axis=1)
    godot = points_to_godot(absolute, base, dtype=np.float64)
    valid = np.isfinite(height).reshape(SAMPLES, SAMPLES)
    grid = np.arange(SAMPLES * SAMPLES, dtype=np.int64).reshape(SAMPLES, SAMPLES)
    ok = valid[:-1, :-1] & valid[:-1, 1:] & valid[1:, :-1] & valid[1:, 1:]
    a, b = grid[:-1, :-1][ok], grid[:-1, 1:][ok]
    c, d = grid[1:, :-1][ok], grid[1:, 1:][ok]
    corners = np.concatenate([np.stack([a, b, c], axis=1), np.stack([b, d, c], axis=1)])
    used, remap = np.unique(corners, return_inverse=True)
    triangles = remap.reshape(-1, 3)
    positions = godot[used]
    faces = np.cross(
        positions[triangles[:, 1]] - positions[triangles[:, 0]],
        positions[triangles[:, 2]] - positions[triangles[:, 0]],
    )
    normals = np.zeros_like(positions)
    for corner in range(3):
        np.add.at(normals, triangles[:, corner], faces)
    lengths = np.linalg.norm(normals, axis=1)
    normals = normals / np.where(lengths > 0.0, lengths, 1.0)[:, None]
    origin = points_to_godot(np.array([tile.origin], dtype=np.float64), base, dtype=np.float64)[0]
    mesh = gltf.SceneMesh(
        key=f"terrain:{tile.level}:{tile.ix}:{tile.iy}",
        positions=positions,
        normals=normals,
        indices=triangles,
        material=np.full(len(triangles), materials.index(TERRAIN_MATERIAL), dtype=np.int64),
        frame="base",
    )
    return mesh, (float(origin[0]), float(origin[1]), float(origin[2]))


def _terrain_nodes(tiles: Sequence[Any], base: BasePoint, materials: Materials) -> tuple[gltf.SceneNode, ...]:
    nodes = []
    for tile in sorted(tiles, key=lambda item: (item.level, item.iy, item.ix)):
        if not np.isfinite(tile.heights).any():
            continue
        mesh, origin = terrain_tile_mesh(tile, base, materials)
        nodes.append(
            gltf.SceneNode(
                name=f"terrain {tile.level}/{tile.ix}/{tile.iy}",
                translation=origin,
                mesh=mesh,
                extras={
                    "kind": "terrain",
                    "level": int(tile.level),
                    "ix": int(tile.ix),
                    "iy": int(tile.iy),
                    "valid_fraction": float(tile.valid_fraction),
                },
            )
        )
    return tuple(nodes)


def _design_rows(project: ProjectState, variant_id: str) -> list[DesignRow]:
    return sorted(
        (
            row
            for row in project.design.values()
            if row.kind == ALIGNMENT_DESIGN_KIND and row.variant_id == variant_id
        ),
        key=lambda row: row.id,
    )


def _track_nodes(
    project: ProjectState, plan: Plan, base: BasePoint, materials: Materials, counts: Counts
) -> tuple[gltf.SceneNode, ...]:
    nodes = []
    for row in _design_rows(project, plan.variant_id):
        entry = project.design_entry(row.id)
        if entry is None:
            counts.skip("track_without_design")
            counts.issues.add("dxf_model.design_infeasible", row.id)
            continue
        try:
            alignment = evaluation_of(project.evaluations, row.id, entry.design).alignment
        except Exception:  # an infeasible design is not drawn, and the wire does not draw it either
            counts.skip("track_infeasible")
            counts.issues.add("dxf_model.design_infeasible", row.id)
            continue
        excluded = merge_ranges(
            junction_core.excluded_on(project, row.id), alignment.station_start, alignment.station_end
        )
        layout = track_mesh_layout(
            alignment,
            chunk_length_m=TRACK_CHUNK_M,
            spacing_m=TRACK_SPACING_M,
            excluded=excluded,
            ranges=track_detail.ranges_of(project, row.id, alignment),
            beds=track_detail.beds_under(project, row.id, alignment),
        )
        children = []
        for chunk_index in range(layout.chunk_count):
            origin_project = layout.tile_origins[chunk_index]
            if not plan.box.holds(float(origin_project[0]), float(origin_project[1])):
                counts.outside("track_chunk_outside_extent", row.id)
                continue
            vertices, normals, uvs, triangles, material = _track_surfaces(
                bake_track_chunks(layout, [chunk_index]), materials
            )
            origin = points_to_godot(origin_project[None, :], base, dtype=np.float64)[0]
            children.append(
                gltf.SceneNode(
                    name=f"track {row.id} chunk {chunk_index}",
                    translation=(float(origin[0]), float(origin[1]), float(origin[2])),
                    mesh=gltf.SceneMesh(
                        key=f"track:{row.id}:{chunk_index}",
                        positions=vertices,
                        normals=normals,
                        uvs=uvs,
                        indices=triangles,
                        material=material,
                        frame="local",
                    ),
                    extras={"kind": "track_chunk", "chunk": int(chunk_index)},
                )
            )
        nodes.append(
            gltf.SceneNode(
                name=entry.design.name,
                extras={
                    **_entity_extras(project, row),
                    "name": entry.design.name,
                    "mode": entry.design.mode.value,
                },
                children=tuple(children),
            )
        )
    return tuple(nodes)


def _track_surfaces(
    chunks: Sequence[Any], materials: Materials
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """One track chunk's surfaces as one mesh: float32 vertices relative to the chunk's origin, normals, uvs,
    the counter-clockwise triangles, and each triangle's material index."""
    vertices, normals, uvs, triangles, material = [], [], [], [], []
    offset = 0
    for chunk in chunks:
        vertices.append(np.asarray(chunk.vertices, dtype=np.float32))
        normals.append(np.asarray(chunk.normals, dtype=np.float32))
        uvs.append(np.asarray(chunk.uvs, dtype=np.float32))
        corners = _ccw(chunk.indices) + offset
        triangles.append(corners)
        name = TRACK_MATERIALS.get(chunk.surface, RAIL_MATERIAL)
        material.append(np.full(len(corners), materials.index(name), dtype=np.int64))
        offset += len(chunk.vertices)
    return (
        np.concatenate(vertices),
        np.concatenate(normals),
        np.concatenate(uvs),
        np.concatenate(triangles),
        np.concatenate(material),
    )


def _junction_nodes(
    project: ProjectState, plan: Plan, base: BasePoint, materials: Materials, counts: Counts
) -> tuple[gltf.SceneNode, ...]:
    nodes = []
    rows = sorted(
        (
            row
            for row in project.design.values()
            if row.kind == JUNCTION_KIND and row.variant_id == plan.variant_id
        ),
        key=lambda row: row.id,
    )
    for row in rows:
        try:
            result, blobs = junction_views.mesh_work(project, row.id)
        except ProtocolError as exc:  # it does not solve: the rest of the scene is written
            counts.skip(f"junction_refused:{exc.key}")
            counts.issues.refused(exc, row.id)
            continue
        names = tuple(result["materials"])
        table = np.asarray(
            [
                materials.index(SLEEPER_MATERIAL if name == JUNCTION_BEARER else RAIL_MATERIAL)
                for name in names
            ],
            dtype=np.int64,
        )
        children = []
        for chunk in result["chunks"]:
            index = chunk["chunk_index"]
            origin = np.asarray(chunk["tile_origin"], dtype=np.float64)
            east, north = origin[0] + base.easting, base.northing - origin[2]
            if not plan.box.holds(float(east), float(north)):
                counts.outside("junction_outside_extent", row.id)
                continue
            children.append(
                gltf.SceneNode(
                    name=f"junction {row.id} part {index}",
                    translation=(float(origin[0]), float(origin[1]), float(origin[2])),
                    mesh=gltf.SceneMesh(
                        key=f"junction:{row.id}:{index}",
                        positions=np.asarray(blobs[f"vertices_{index}"], dtype=np.float64),
                        normals=np.asarray(blobs[f"normals_{index}"], dtype=np.float64),
                        uvs=np.asarray(blobs[f"uvs_{index}"], dtype=np.float64),
                        indices=_ccw(blobs[f"indices_{index}"]),
                        material=table[np.asarray(blobs[f"material_{index}"], dtype=np.int64)],
                        frame="local",
                    ),
                )
            )
        if children:
            nodes.append(
                gltf.SceneNode(
                    name=f"junction {row.id}", extras=_entity_extras(project, row), children=tuple(children)
                )
            )
    return tuple(nodes)


def _item_mesh(
    project: ProjectState,
    library: Library,
    key: str,
    item_hash: str,
    parameters: Any,
    materials: Materials,
    own: Mapping[str, str],
) -> gltf.SceneMesh | None:
    record = library.record(item_hash)
    definition = None if record is None else library.parsed(record)
    if not isinstance(definition, Item):
        return None
    arrays = project.placement.mesh(key, definition, parameters, model_import.loader(project))
    slots = []
    for name in arrays.materials:
        fallback = None
        if name in arrays.colors:
            fallback = gltf.SceneMaterial(name, gltf.linear_rgba(arrays.colors[name]), 0.0, OBJECT_ROUGHNESS)
        slots.append(materials.of_object(name, own, fallback))
    table = np.asarray(slots, dtype=np.int64)
    mesh = gltf.SceneMesh(
        key=f"item:{_mesh_id(key, own)}",
        positions=np.asarray(arrays.positions, dtype=np.float64),
        normals=np.asarray(arrays.normals, dtype=np.float64),
        indices=_ccw(arrays.indices),
        material=table[np.asarray(arrays.material, dtype=np.int64)],
        frame="local",
    )
    return gltf_textures.box_mapped(mesh, materials.with_images())


def _mesh_id(key: str, own: Mapping[str, str]) -> str:
    """One mesh for each mesh key and each set of an object's own materials (T-278)."""
    return "|".join([key, *(f"{part}={own[part]}" for part in sorted(own))])


def _object_nodes(
    project: ProjectState, plan: Plan, base: BasePoint, materials: Materials, counts: Counts
) -> tuple[gltf.SceneNode, ...]:
    library = Library(project)
    rows = objects_of(project, plan.variant_id)
    by_id = {row.id: (row, record) for row, record in rows}
    posed = scene(project, rows)
    for object_id in posed.skipped:
        counts.skip("object_without_track")
        counts.issues.add("dxf_model.object_without_track", object_id)
    meshes: dict[str, gltf.SceneMesh] = {}
    nodes = []
    for object_id, flat, world in zip(posed.ids, posed.flats, posed.worlds, strict=True):
        if not plan.box.holds(float(world[0, 3]), float(world[1, 3])):
            counts.outside("object_outside_extent", object_id)
            continue
        row, record = by_id[object_id]
        matrices = instance_matrices(flat, world)
        parts = []
        for instance, key, matrix in zip(flat.instances, mesh_keys(project, flat), matrices, strict=True):
            own = dict(record.materials)  # T-278
            mesh_id = _mesh_id(key, own)
            if mesh_id not in meshes:
                mesh = _item_mesh(
                    project,
                    library,
                    key,
                    instance.item_hash,
                    instance.parameters,
                    materials,
                    own,
                )
                if mesh is None:
                    counts.skip("object_without_item")
                    counts.issues.add("gltf.object_without_item", object_id)
                    continue
                meshes[mesh_id] = mesh
            parts.append((meshes[mesh_id], matrix))
        if not parts:
            continue
        name = record.name or object_id
        extras = {**_entity_extras(project, row), "item": record.name, "ref": record.ref}
        if record.text:
            extras["text"] = record.text  # T-264: a post's station, as its board shows it
        if len(parts) == 1:
            mesh, matrix = parts[0]
            translation, rotation, scale = godot_placement(matrix, base)
            nodes.append(
                gltf.SceneNode(
                    name=name,
                    translation=translation,
                    rotation=rotation,
                    scale=scale,
                    mesh=mesh,
                    extras=extras,
                )
            )
            continue
        children = []
        for number, (mesh, matrix) in enumerate(parts):
            translation, rotation, scale = godot_placement(matrix, base)
            children.append(
                gltf.SceneNode(
                    name=f"{name} part {number}",
                    translation=translation,
                    rotation=rotation,
                    scale=scale,
                    mesh=mesh,
                )
            )
        nodes.append(gltf.SceneNode(name=name, extras=extras, children=tuple(children)))
    return tuple(nodes)


def _camera_node(camera: Camera) -> gltf.SceneNode:
    return gltf.SceneNode(
        name=camera.name,
        translation=camera.position,
        rotation=camera.rotation,
        camera=gltf.SceneCamera(camera.name, camera.yfov_deg, camera.near, camera.far),
    )


def _sun_node(sun: Sun) -> gltf.SceneNode:
    """A directional light shines down its node's -Z axis, so -Z points from the sun toward the scene."""
    toward = np.asarray(sun.direction, dtype=np.float64)
    travel = -toward / np.linalg.norm(toward)
    return gltf.SceneNode(
        name="sun",
        rotation=rotation_between((0.0, 0.0, -1.0), travel),
        light=gltf.SceneLight("sun", sun.colour, sun.illuminance_lux),
    )


WIRE_LAYERS: Final = ("context", "corridors", "structures", "systems")
"""The layers built from the app's own wire builders: their answers are read on the event loop and
passed in."""


@dataclass(frozen=True)
class WireReply:
    """One answer of a wire builder that a layer is built from. `refused` names the reason the wire did not
    draw it (counted in the skipped reasons, never dropped silently) and `error` its refusal; a refused
    answer has no reply or blobs."""

    entity: str
    reply: Mapping[str, Any] = field(default_factory=dict)
    blobs: Mapping[str, np.ndarray] = field(default_factory=dict)
    refused: str = ""
    error: ProtocolError | None = None


def design_ids(project: ProjectState, variant_id: str) -> list[str]:
    return [row.id for row in _design_rows(project, variant_id)]


def _holds_godot(box: Box, base: BasePoint, origin: Sequence[float]) -> bool:
    """Whether a point given in Godot axes relative to the base point lies in the extent (E = x + E0, N = N0 -
    z)."""
    return box.holds(float(origin[0]) + base.easting, base.northing - float(origin[2]))


def _triangle_material(count: int, index: int) -> np.ndarray:
    return np.full(count, index, dtype=np.int64)


def _wire_mesh(
    key: str,
    positions: np.ndarray,
    normals: np.ndarray | None,
    indices: np.ndarray,
    material: np.ndarray,
    uvs: np.ndarray | None = None,
) -> gltf.SceneMesh:
    """A tile-local mesh from the wire's float32 vertices, which the wire sends clockwise (`_ccw` turns
    them)."""
    return gltf.SceneMesh(
        key=key,
        positions=np.ascontiguousarray(positions, dtype=np.float32),
        normals=None
        if normals is None or len(normals) == 0
        else np.ascontiguousarray(normals, dtype=np.float32),
        indices=_ccw(indices),
        material=material,
        uvs=uvs,
        frame="local",
    )


def corridor_material(table: Materials, code: str) -> int:
    """The index of a corridor surface's material: the client's colour for its point code
    (corridor_surfaces.gd), or the default corridor colour for a code the client has no colour for."""
    name = f"CorridorMaterial_{code}_Current"
    return table.index(name if table.has(name) else CORRIDOR_DEFAULT_MATERIAL)


def _corridor_nodes(
    project: ProjectState,
    plan: Plan,
    base: BasePoint,
    wire: Sequence[WireReply],
    table: Materials,
    counts: Counts,
) -> tuple[gltf.SceneNode, ...]:
    nodes = []
    for row in _design_rows(project, plan.variant_id):
        children = []
        for item in wire:
            if item.entity != row.id:
                continue
            if item.refused:
                counts.refused(item, project)
                continue
            code = str(item.reply["code"])
            for chunk in item.reply["chunks"]:
                index = int(chunk["chunk_index"])
                origin = tuple(float(v) for v in chunk["tile_origin"])
                if not _holds_godot(plan.box, base, origin):
                    counts.outside("corridor_chunk_outside_extent", row.id)
                    continue
                indices = item.blobs[f"indices_{index}"]
                if len(indices) == 0:
                    counts.skip("corridor_chunk_empty")
                    continue
                mesh = _wire_mesh(
                    f"corridor:{row.id}:{code}:{index}",
                    item.blobs[f"vertices_{index}"],
                    item.blobs[f"normals_{index}"],
                    indices,
                    _triangle_material(len(indices) // 3, corridor_material(table, code)),
                    item.blobs[f"uvs_{index}"] if table.with_images() else None,  # T-278
                )
                children.append(
                    gltf.SceneNode(
                        name=f"corridor {row.id} {code} chunk {index}",
                        translation=origin,
                        mesh=mesh,
                        extras={"kind": "corridor_chunk", "surface": code, "chunk": index},
                    )
                )
        if children:
            nodes.append(
                gltf.SceneNode(
                    name=f"corridor {row.id}",
                    extras=_entity_extras(project, row),
                    children=tuple(children),
                )
            )
    return tuple(nodes)


def _context_nodes(
    project: ProjectState,
    plan: Plan,
    base: BasePoint,
    wire: Sequence[WireReply],
    table: Materials,
    counts: Counts,
) -> tuple[gltf.SceneNode, ...]:
    nodes = []
    for item in sorted(wire, key=lambda reply: reply.entity):
        if item.refused:
            counts.refused(item, project)
            continue
        reply = item.reply
        origin = tuple(float(v) for v in reply["origin"])
        if not _holds_godot(plan.box, base, origin):
            counts.outside("context_tile_outside_extent", None)
            continue
        kind, tx, ty = str(reply["kind"]), int(reply["tx"]), int(reply["ty"])
        children = []
        for surface in reply["surfaces"]:
            name = str(surface["name"])
            if name == SHELL:  # T-318: what the client's looks draw; the export carries the LOD1 block
                continue
            material = str(surface["material"])
            positions = item.blobs[f"{name}.positions"]
            indices = item.blobs[f"{name}.indices"]
            if len(positions) == 0 or len(indices) == 0:
                continue
            if not table.has(material):
                counts.skip(
                    "context_material_unknown"
                )  # no material for this key: the client keeps it for picking only
                continue
            mesh = _wire_mesh(
                f"context:{kind}:{tx}:{ty}:{name}",
                positions,
                item.blobs[f"{name}.normals"],
                indices,
                _triangle_material(len(indices) // 3, table.index(material)),
            )
            children.append(
                gltf.SceneNode(
                    name=f"{kind} {tx}/{ty} {name}",
                    mesh=mesh,
                    extras={"kind": "context_surface", "surface": name, "material": str(surface["material"])},
                )
            )
        for instances in reply["instances"]:
            counts.skip("instances_need_client_models", int(instances["count"]))
            counts.issues.add("gltf.vegetation", count=int(instances["count"]))
        if children:
            nodes.append(
                gltf.SceneNode(
                    name=f"context {kind} {tx}/{ty}",
                    translation=origin,
                    extras={"kind": "context_tile", "context": kind, "tx": tx, "ty": ty},
                    children=tuple(children),
                )
            )
    return tuple(nodes)


def _structure_nodes(
    project: ProjectState,
    plan: Plan,
    base: BasePoint,
    wire: Sequence[WireReply],
    table: Materials,
    counts: Counts,
) -> tuple[gltf.SceneNode, ...]:
    nodes = []
    for item in sorted(wire, key=lambda reply: reply.entity):
        if item.refused:
            counts.refused(item, project)
            continue
        info = item.reply.get("mesh")
        if info is None:
            counts.skip("structure_not_shown")
            counts.issues.add("gltf.structure_not_shown", item.entity)
            continue
        origin = tuple(float(v) for v in info["origin"])
        if not _holds_godot(plan.box, base, origin):
            counts.outside("structure_outside_extent", item.entity)
            continue
        indices = item.blobs["indices"]
        if len(indices) == 0:
            counts.skip("structure_empty")
            continue
        mesh = _wire_mesh(
            f"structure:{item.entity}",
            item.blobs["vertices"],
            item.blobs["normals"],
            indices,
            _triangle_material(len(indices) // 3, table.index(OBJECT_DEFAULT_MATERIAL)),
        )
        row = project.design.get(item.entity)
        extras = _entity_extras(project, row) if row is not None else {"id": item.entity}
        nodes.append(
            gltf.SceneNode(
                name=f"structure {item.reply.get('kind', '')} {item.entity}",
                translation=origin,
                mesh=mesh,
                extras={**extras, "structure_kind": str(item.reply.get("kind", ""))},
            )
        )
    return tuple(nodes)


def _own_materials(project: ProjectState, object_id: str) -> dict[str, str]:
    """The materials an object has of its own (T-278); none for an id that is not an object's."""
    row = project.design.get(object_id)
    if row is None or row.kind != placement_rows.OBJECT_KIND:
        return {}
    return dict(placement_rows.object_of(row.data).materials)


def _system_nodes(
    project: ProjectState,
    plan: Plan,
    base: BasePoint,
    wire: Sequence[WireReply],
    table: Materials,
    counts: Counts,
) -> tuple[gltf.SceneNode, ...]:
    rows = {row.id: row for row, _record in generators_of(project, plan.variant_id)}
    nodes = []
    for item in sorted(wire, key=lambda reply: reply.entity):
        if item.refused:
            counts.refused(item, project)
            continue
        names = [str(name) for name in item.reply["materials"]]
        children = []
        for chunk in item.reply["chunks"]:
            index = int(chunk["chunk_index"])
            origin = tuple(float(v) for v in chunk["tile_origin"])
            if not _holds_godot(plan.box, base, origin):
                counts.outside("system_chunk_outside_extent", item.entity)
                continue
            indices = item.blobs[f"indices_{index}"]
            if len(indices) == 0:
                counts.skip("system_chunk_empty")
                continue
            remap = np.asarray(item.blobs[f"material_{index}"], dtype=np.int64)
            own = _own_materials(project, str(chunk["object_id"]))  # F423
            slots = np.asarray([table.of_object(name, own, None) for name in names], dtype=np.int64)
            material = (
                slots[remap]
                if len(slots)
                else _triangle_material(len(indices) // 3, table.index(OBJECT_DEFAULT_MATERIAL))
            )
            mesh = _wire_mesh(
                f"system:{item.entity}:{index}",
                item.blobs[f"vertices_{index}"],
                item.blobs[f"normals_{index}"],
                indices,
                material,
            )
            mesh = gltf_textures.box_mapped(mesh, table.with_images())  # T-278
            children.append(
                gltf.SceneNode(
                    name=f"system {item.entity} chunk {index}",
                    translation=origin,
                    mesh=mesh,
                    extras={
                        "kind": "system_chunk",
                        "object": str(chunk["object_id"]),
                        "slot": str(chunk["slot"]),
                        "chunk": index,
                    },
                )
            )
        if children:
            row = rows.get(item.entity)
            extras = _entity_extras(project, row) if row is not None else {"id": item.entity}
            nodes.append(
                gltf.SceneNode(name=f"system {item.entity}", extras=extras, children=tuple(children))
            )
    return tuple(nodes)


def _note_not_written(project: ProjectState, plan: Plan, tiles: Sequence[Any], counts: Counts) -> None:
    """The issues of what no layer of the file holds: the cables, the drainage, the place labels, a corridor
    that is not built, and a terrain asked for in a project that has none."""
    for row_id, row in sorted(project.design.items()):
        if row.variant_id != plan.variant_id:
            continue
        if row.kind in cable_rows.CABLE_KINDS:
            counts.issues.add("gltf.cables", row_id)
        elif row.kind in drainage_rows.DRAINAGE_KINDS:
            counts.issues.add("gltf.drainage", row_id)
        elif row.kind == label_rows.KIND:
            counts.issues.add("gltf.labels", row_id)
        elif row.kind == ALIGNMENT_DESIGN_KIND and "corridors" in plan.layers:
            entry = project.design_entry(row_id)
            if entry is not None and entry.section_regions and project.corridors.get(row_id) is None:
                counts.issues.add("gltf.corridor_not_built", row_id)
    if "terrain" in plan.layers and not tiles:
        counts.issues.add("gltf.no_terrain")


def collect(
    project: ProjectState,
    plan: Plan,
    terrain_tiles: Sequence[Any],
    *,
    materials: Mapping[str, gltf.SceneMaterial],
    variant_name: str,
    exporter: Mapping[str, str],
    token: CancelToken | None = None,
    wire: Mapping[str, Sequence[WireReply]] | None = None,
) -> tuple[gltf.SceneExport, Counts]:
    """The scene of one plan. `terrain_tiles` are the baked tiles of the terrain layer (the caller bakes them
    on the event loop); every other layer is built here from the project's caches."""
    base = project.base_point or BasePoint(0.0, 0.0, 0.0)
    table = Materials(materials, gltf_textures.StandIns(project, materials))
    counts = Counts()
    _note_not_written(project, plan, terrain_tiles, counts)
    answers: Mapping[str, Sequence[WireReply]] = {} if wire is None else wire
    builders = {
        "terrain": lambda: _terrain_nodes(terrain_tiles, base, table),
        "context": lambda: _context_nodes(project, plan, base, answers.get("context", ()), table, counts),
        "tracks": lambda: _track_nodes(project, plan, base, table, counts),
        "corridors": lambda: _corridor_nodes(
            project, plan, base, answers.get("corridors", ()), table, counts
        ),
        "junctions": lambda: _junction_nodes(project, plan, base, table, counts),
        "objects": lambda: _object_nodes(project, plan, base, table, counts),
        "structures": lambda: _structure_nodes(
            project, plan, base, answers.get("structures", ()), table, counts
        ),
        "systems": lambda: _system_nodes(project, plan, base, answers.get("systems", ()), table, counts),
    }
    groups: list[gltf.SceneNode] = []
    for layer in LAYERS:
        if layer not in plan.layers:
            continue
        if token is not None:
            token.check()
        groups.append(gltf.SceneNode(name=layer, extras={"layer": layer}, children=builders[layer]()))
    cameras = tuple(_camera_node(camera) for camera in plan.cameras)
    sun = () if plan.sun is None else (_sun_node(plan.sun),)
    root = gltf.SceneNode(name=ROOT_NAME, children=(*groups, *cameras, *sun))
    asset = {
        "crs": "" if project.crs is None or project.crs.epsg is None else f"EPSG:{project.crs.epsg}",
        "base_point": {
            "easting": float(base.easting),
            "northing": float(base.northing),
            "height": float(base.height),
        },
        "project": project.name,
        "variant": variant_name,
        "revision": int(project.cursor_revision),
        "exporter": dict(exporter),
        "layers": list(plan.layers),
        "extent": {
            "min_e": plan.box.min_e,
            "min_n": plan.box.min_n,
            "max_e": plan.box.max_e,
            "max_n": plan.box.max_n,
        },
    }
    return gltf.SceneExport(root=root, materials=tuple(table.items), asset_extras=asset), counts


def default_box(project: ProjectState, variant_id: str) -> Box | None:
    """The bounding box of the variant's alignments, plus `EXTENT_MARGIN_M`; None when it has no alignment."""
    found: list[tuple[float, float, float, float]] = []
    for row in _design_rows(project, variant_id):
        entry = project.design_entry(row.id)
        if entry is None:
            continue
        try:
            alignment = evaluation_of(project.evaluations, row.id, entry.design).alignment
        except Exception:
            continue
        origins = frames(alignment, np.linspace(alignment.station_start, alignment.station_end, 64)).origin
        found.append(
            (
                float(origins[:, 0].min()),
                float(origins[:, 1].min()),
                float(origins[:, 0].max()),
                float(origins[:, 1].max()),
            )
        )
    if not found:
        return None
    return Box(
        min(item[0] for item in found) - EXTENT_MARGIN_M,
        min(item[1] for item in found) - EXTENT_MARGIN_M,
        max(item[2] for item in found) + EXTENT_MARGIN_M,
        max(item[3] for item in found) + EXTENT_MARGIN_M,
    )


def stretch_box(
    project: ProjectState, variant_id: str, design_id: str, stations: tuple[float | None, float | None]
) -> tuple[float, float, float, float] | None:
    """The bounding box of an alignment between two stations, None for its ends; None when the variant has no
    such alignment, it cannot be evaluated, or no length of it lies between them."""
    row = project.design.get(design_id)
    entry = None if row is None or row.variant_id != variant_id else project.design_entry(design_id)
    if entry is None:
        return None
    try:
        alignment = evaluation_of(project.evaluations, design_id, entry.design).alignment
    except Exception:  # an infeasible design has no place
        return None
    low = alignment.station_start if stations[0] is None else max(stations[0], alignment.station_start)
    high = alignment.station_end if stations[1] is None else min(stations[1], alignment.station_end)
    if not low < high:
        return None
    count = max(64, int((high - low) / STRETCH_STEP_M) + 2)
    origins = frames(alignment, np.linspace(low, high, count)).origin
    east, north = origins[:, 0], origins[:, 1]
    return (float(east.min()), float(north.min()), float(east.max()), float(north.max()))


def terrain_keys(keys: Sequence[tuple[int, int]], level: int, extent: Any) -> list[tuple[int, int]]:
    """The tiles of `keys` (the project's terrain tiles at `level`) that touch the extent, sorted by (iy, ix).

    `extent` is a `Box` or a shapely geometry in E and N."""
    cover = [extent.as_tuple()] if isinstance(extent, Box) else [extent]
    touching = set(tiles_for_coverage(level, cover))
    return sorted((key for key in keys if key in touching), key=lambda key: (key[1], key[0]))
