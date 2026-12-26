"""Buildings as LOD1 blocks (ADR 0009, T-151 Part A): footprints extruded into walls and flat roofs.

Each polygon feature is one object. Its height comes from `coypu_model/buildings.py`'s chain, and its foot and
roof from the draped vertex heights. Walls are one quad per ring edge, holes included, with their own flat
normals; roofs are the footprint triangulated with holes open. Point and line features are not extruded and
count as skipped. A footprint whose roof cannot be made keeps its walls and is counted as `roofless`. The
builder registers itself under `SourceKind.BUILDINGS`. Beside the block stands its shell (T-318,
`building_shell.py`), which the presentation and VR looks draw in its place.

Triangles are clockwise seen from outside, which is Godot's front face
(`client/scene/terrain/heightfield_mesh.gd`). The surface model is sampled inside each footprint only when
some surface is one and a building has no height attribute: the SURFACE rule then costs nothing for a project
without a surface model.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import numpy as np

from coypu_io_mesh import building_shell
from coypu_io_mesh.context_mesh import (
    ContextMesh,
    DrapedFeature,
    MeshContext,
    MeshSurface,
    SurfaceAccumulator,
    check_deadline,
    feature_polygons,
    footprint_geometry,
    footprint_samples,
    register_builder,
    surface_values,
    triangulate_footprint,
)
from coypu_kernel.crs import BasePoint, points_to_godot, vector_to_godot
from coypu_kernel.terrain_surface import TerrainStack
from coypu_model.buildings import (
    BuildingHeight,
    HeightRule,
    attribute_height,
    building_height,
    building_levels,
)
from coypu_model.context import GeometryType
from coypu_model.sources import ImportSettings, SourceKind

WALLS = "walls"
ROOFS = "roofs"
WALL_MATERIAL = "building_wall"
ROOF_MATERIAL = "building_roof"
_EDGE_MIN_M = 1e-9  # an edge shorter than this has no direction, and makes no wall


def _signed_area(ring: np.ndarray) -> float:
    x, y = ring[:, 0], ring[:, 1]
    return 0.5 * float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))


def solid_on_left(ring: np.ndarray, exterior: bool) -> np.ndarray:
    """The ring oriented so that the solid lies on its left: counter-clockwise for an exterior ring, clockwise
    for a hole. Then the right-hand side of every edge is the outside of the solid, for holes too."""
    counter_clockwise = _signed_area(ring) > 0.0
    return ring[::-1] if counter_clockwise != exterior else ring


def wall_quads(ring: np.ndarray, foot: float, roof: float) -> tuple[np.ndarray, np.ndarray]:
    """The walls of one oriented ring: corners (e, 4, 3) in (E, N, H), as bottom start, bottom end, top end
    and top start of each edge, and the flat outward normal of each edge (e, 3). Edges too short to have a
    direction are dropped."""
    nxt = np.roll(ring, -1, axis=0)
    step = nxt - ring
    length = np.hypot(step[:, 0], step[:, 1])
    keep = length > _EDGE_MIN_M
    start, end, step, length = ring[keep], nxt[keep], step[keep], length[keep]
    count = len(start)
    normals = np.column_stack([step[:, 1] / length, -step[:, 0] / length, np.zeros(count)])
    corners = np.stack(
        [
            np.column_stack([start, np.full(count, foot)]),
            np.column_stack([end, np.full(count, foot)]),
            np.column_stack([end, np.full(count, roof)]),
            np.column_stack([start, np.full(count, roof)]),
        ],
        axis=1,
    )
    return corners, normals


def _surface_samples(
    prepared: Sequence[tuple[DrapedFeature, list[list[np.ndarray]], Any, ImportSettings]],
    stack: TerrainStack,
    context: MeshContext,
) -> dict[int, np.ndarray]:
    """The SURFACE samples of every building with no height attribute, in one batch. Empty for a project with
    no surface model."""
    if not any(stack.surface_model):
        return {}
    pending: list[tuple[int, int, int]] = []
    blocks: list[np.ndarray] = []
    total = 0
    for index, (item, _polygons, geometry, setting) in enumerate(prepared):
        check_deadline(context)
        if attribute_height(item.feature.attributes, setting.height_attribute) is not None:
            continue
        points = footprint_samples(geometry, item.feature.anchor)
        pending.append((index, total, total + len(points)))
        blocks.append(points)
        total += len(points)
    if not blocks:
        return {}
    values = surface_values(np.vstack(blocks), stack)
    return {index: values[start:end] for index, start, end in pending}


def build_buildings(draped: Sequence[DrapedFeature], context: MeshContext) -> ContextMesh:
    """The LOD1 blocks of the polygon features among `draped`, one object each. Each footprint is repaired
    once, and its geometry serves both the roof and the surface sampling. Past the context's deadline the bake
    stops with MeshBakeTimeout."""
    polygons_features = [item for item in draped if item.feature.geometry is GeometryType.POLYGON]
    prepared = []
    for item in polygons_features:
        check_deadline(context)
        polygons = feature_polygons(item.feature)
        geometry = footprint_geometry(polygons, context.token) if polygons else None
        setting = context.settings.get(item.source_id, ImportSettings())
        prepared.append((item, polygons, geometry, setting))
    samples = _surface_samples(prepared, context.stack, context)
    walls, roofs = SurfaceAccumulator(), SurfaceAccumulator()
    shell = building_shell.ShellSurface()
    objects: list[dict[str, Any]] = []
    roofless = 0
    for index, (item, polygons, geometry, setting) in enumerate(prepared):
        check_deadline(context)
        if not polygons:
            continue
        feature = item.feature
        computed = building_height(
            feature.attributes,
            height_attribute=setting.height_attribute,
            floors_attribute=setting.floors_attribute,
            surface_heights_m=samples.get(index),
        )
        height = computed
        if item.height_override is not None:  # the user's height replaces the computed one (T-156)
            height = BuildingHeight(item.height_override, HeightRule.USER)
        foot, roof = building_levels(item.heights, height.height_m)
        walls.begin_object()
        roofs.begin_object()
        oriented = [
            [solid_on_left(ring, exterior=position == 0) for position, ring in enumerate(rings)]
            for rings in polygons
        ]
        for rings in oriented:
            for ring in rings:
                corners, normals = wall_quads(ring, foot, roof)
                _add_walls(walls, corners, normals)
        triangles = triangulate_footprint(geometry)
        if triangles is None:
            roofless += 1
        else:
            _add_roof(roofs, triangles, roof)
        levels = (foot, _ground_floor(item.heights, roof - height.height_m), roof)
        building_shell.add_building(shell, item.id, oriented, triangles, levels)
        summary: dict[str, Any] = {
            "id": item.id,
            "source_id": item.source_id,
            "subclass": feature.subclass,
            "height_m": height.height_m,
            "height_rule": height.rule.value,
            "foot_y": foot - context.base.height,
            "roof_y": roof - context.base.height,
            "inputs": dict(height.inputs),
        }
        if item.height_override is not None:  # what the override replaced, for the Inspector's sentence
            summary["computed_height_m"] = computed.height_m
            summary["computed_rule"] = computed.rule.value
        objects.append(summary)
    check_deadline(context)
    origin = np.asarray(context.origin, dtype=np.float64)
    surfaces = [
        walls.build(WALLS, WALL_MATERIAL, context.base, origin),
        roofs.build(ROOFS, ROOF_MATERIAL, context.base, origin),
    ]
    if 0 < shell.byte_count() <= building_shell.SHELL_MAX_BYTES:
        surfaces.append(_shell_surface(shell, context.base, origin))
    skipped = len(draped) - len(polygons_features)
    return ContextMesh(
        surfaces=tuple(surfaces),
        instances=(),
        objects=tuple(objects),
        skipped=skipped,
        roofless=roofless,
    )


def _ground_floor(heights: np.ndarray, median: float) -> float:
    """The level a building's ground floor stands at (T-318): the highest ground under its footprint, so no
    window is buried, but at most 1 m over the median the building's height is measured from."""
    return min(float(np.nanmax(heights)), median + 1.0)


def _shell_surface(shell: building_shell.ShellSurface, base: BasePoint, origin: np.ndarray) -> MeshSurface:
    """The buildings' shell in tile-local Godot axes, float32, with its `facade` numbers."""
    ranges = np.array([*shell.starts, len(shell.triangles)], dtype=np.int32)
    return MeshSurface(
        building_shell.SHELL,
        building_shell.SHELL_MATERIAL,
        np.ascontiguousarray(
            points_to_godot(np.array(shell.xyz).reshape(-1, 3), base, dtype=np.float64) - origin,
            dtype=np.float32,
        ),
        np.ascontiguousarray(vector_to_godot(np.array(shell.normals).reshape(-1, 3), dtype=np.float32)),
        np.ascontiguousarray(shell.triangles, dtype=np.uint32),
        ranges,
        np.ascontiguousarray(np.array(shell.facade).reshape(-1, 4), dtype=np.float32),
    )


def _add_walls(surface: SurfaceAccumulator, corners: np.ndarray, normals: np.ndarray) -> None:
    count = len(corners)
    if count == 0:
        return
    xyz = corners.reshape(-1, 3)
    flat = np.repeat(normals, 4, axis=0)
    base = 4 * np.arange(count, dtype=np.int64)
    # Clockwise seen from outside: (a, c, b) and (a, d, c), with a, b, c, d the corners in order.
    triangles = np.concatenate(
        [np.column_stack([base, base + 2, base + 1]), np.column_stack([base, base + 3, base + 2])]
    )
    surface.add(xyz, flat, triangles)


def _add_roof(surface: SurfaceAccumulator, triangles: np.ndarray, roof: float) -> None:
    count = len(triangles)
    if count == 0:
        return
    xyz = np.column_stack([triangles.reshape(-1, 2), np.full(3 * count, roof)])
    up = np.tile(np.array([0.0, 0.0, 1.0]), (3 * count, 1))
    surface.add(xyz, up, np.arange(3 * count, dtype=np.int64).reshape(count, 3))


register_builder(SourceKind.BUILDINGS, build_buildings)
