"""Buildings as LOD1 blocks (ADR 0009, T-151 Part A): footprints extruded into walls and flat roofs.

Each polygon feature is one object. Its height comes from `domain/buildings.py`'s chain, and its foot and roof
from the draped vertex heights. Walls are one quad per ring edge, holes included, with their own flat normals;
roofs are the footprint triangulated with holes open. Point and line features are not extruded and count as
skipped. A footprint whose roof cannot be made keeps its walls and is counted as `roofless`. The builder
registers itself under `SourceKind.BUILDINGS`.

Triangles are clockwise seen from outside, which is Godot's front face
(`client/scene/terrain/heightfield_mesh.gd`). The surface model is sampled inside each footprint only when
some surface is one and a building has no height attribute: the SURFACE rule then costs nothing for a project
without a surface model.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from importlib import import_module
from typing import Any

import numpy as np

from coypu_builder.domain.buildings import attribute_height, building_height, building_levels
from coypu_builder.domain.context import ContextFeature, GeometryType
from coypu_builder.domain.crs import BasePoint, points_to_godot, vector_to_godot
from coypu_builder.domain.sources import ImportSettings, SourceKind
from coypu_builder.domain.terrain_surface import TerrainStack
from coypu_builder.io.mesh.context_mesh import (
    ContextMesh,
    DrapedFeature,
    MeshContext,
    MeshSurface,
    check_deadline,
    footprint_geometry,
    register_builder,
    triangulate_footprint,
)

WALLS = "walls"
ROOFS = "roofs"
WALL_MATERIAL = "building_wall"
ROOF_MATERIAL = "building_roof"
MAX_SAMPLES = 400  # the surface samples of one footprint, at most
MAX_GRID_NODES = 250_000  # the grid of one footprint's sampling, at most, before its spacing is widened
_EDGE_MIN_M = 1e-9  # an edge shorter than this has no direction, and makes no wall


def feature_polygons(feature: ContextFeature) -> list[list[np.ndarray]]:
    """Per polygon of a polygon feature, its rings as open (k, 2) arrays: the exterior first, then the holes.
    A ring with fewer than three vertices, and a polygon with no ring left, are dropped."""
    coords, parts, polygons = feature.coords, feature.parts, feature.polygons
    part_ends = np.append(parts[1:], len(coords))
    polygon_ends = np.append(polygons[1:], len(parts))
    found: list[list[np.ndarray]] = []
    for first, last in zip(polygons, polygon_ends, strict=True):
        rings = [coords[parts[p] : part_ends[p]] for p in range(int(first), int(last))]
        rings = [ring for ring in rings if len(ring) >= 3]
        if rings:
            found.append(rings)
    return found


def _signed_area(ring: np.ndarray) -> float:
    x, y = ring[:, 0], ring[:, 1]
    return 0.5 * float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))


def _solid_on_left(ring: np.ndarray, exterior: bool) -> np.ndarray:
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


class _Surface:
    """One surface accumulated in project coordinates, with an object range per building."""

    def __init__(self) -> None:
        self._xyz: list[np.ndarray] = []
        self._normals: list[np.ndarray] = []
        self._triangles: list[np.ndarray] = []
        self._vertices = 0
        self._indices = 0
        self._starts: list[int] = []

    def begin_object(self) -> None:
        self._starts.append(self._indices)

    def add(self, xyz: np.ndarray, normals: np.ndarray, triangles: np.ndarray) -> None:
        """Append vertices and the triangles that index them (local to this call)."""
        if len(triangles) == 0:
            return
        self._xyz.append(xyz)
        self._normals.append(normals)
        self._triangles.append(triangles + self._vertices)
        self._vertices += len(xyz)
        self._indices += 3 * len(triangles)

    def build(self, name: str, material: str, base: BasePoint, origin: np.ndarray) -> MeshSurface:
        """The surface in tile-local Godot axes, float32, with the object ranges."""
        ranges = np.array([*self._starts, self._indices], dtype=np.int32)
        if not self._triangles:
            return MeshSurface(
                name,
                material,
                np.zeros((0, 3), dtype=np.float32),
                np.zeros((0, 3), dtype=np.float32),
                np.zeros(0, dtype=np.uint32),
                ranges,
            )
        godot = points_to_godot(np.vstack(self._xyz), base, dtype=np.float64) - origin
        return MeshSurface(
            name,
            material,
            np.ascontiguousarray(godot, dtype=np.float32),
            np.ascontiguousarray(vector_to_godot(np.vstack(self._normals), dtype=np.float32)),
            np.ascontiguousarray(np.vstack(self._triangles).ravel(), dtype=np.uint32),
            ranges,
        )


def footprint_samples(geometry: Any, anchor: tuple[float, float]) -> np.ndarray:
    """The sample points of a footprint: a regular grid of whole metres inside it, holes excluded. The spacing
    is 1 m, widened (to a whole number of metres) so that the footprint takes at most MAX_SAMPLES points. The
    anchor stands in when the grid gives none."""
    shapely = import_module("shapely")
    if geometry is None:
        return np.array([anchor], dtype=np.float64)
    min_e, min_n, max_e, max_n = geometry.bounds
    spacing = max(
        1,
        math.ceil(math.sqrt(geometry.area / MAX_SAMPLES)),
        math.ceil(math.sqrt((max_e - min_e) * (max_n - min_n) / MAX_GRID_NODES)),
    )
    while True:
        xs = np.arange(math.floor(min_e / spacing) * spacing, max_e + spacing, spacing, dtype=np.float64)
        ys = np.arange(math.floor(min_n / spacing) * spacing, max_n + spacing, spacing, dtype=np.float64)
        grid_e, grid_n = np.meshgrid(xs, ys)
        grid_e, grid_n = grid_e.ravel(), grid_n.ravel()
        inside = shapely.contains_xy(geometry, grid_e, grid_n)
        if int(inside.sum()) <= MAX_SAMPLES:
            break
        spacing += 1
    points = np.column_stack([grid_e[inside], grid_n[inside]])
    return points if len(points) else np.array([anchor], dtype=np.float64)


def _sub_stack(stack: TerrainStack, surface_model: bool) -> TerrainStack | None:
    """The surfaces of `stack` that are surface models (`surface_model` True) or that are not, in their
    precedence order; None when there are none of that kind."""
    keep = [number for number, flag in enumerate(stack.surface_model) if bool(flag) is surface_model]
    if not keep:
        return None
    return TerrainStack(tuple(stack.surfaces[number] for number in keep))


def surface_values(points: np.ndarray, stack: TerrainStack) -> np.ndarray:
    """The surface model's height above the bare ground at each point, NaN where the point is not valid: where
    a surface model and a bare-ground source both cover it (ADR 0009, F57). Each comes from its own kind of
    source, the highest-ranked of each, whatever their order in the stack (T-151 A, decision 3)."""
    east, north = points[:, 0], points[:, 1]
    models = _sub_stack(stack, surface_model=True)
    grounds = _sub_stack(stack, surface_model=False)
    if models is None or grounds is None:
        return np.full(len(east), np.nan)
    top = models.heights(east, north)
    bare = grounds.heights(east, north)
    valid = np.isfinite(top) & np.isfinite(bare)
    return np.where(valid, top - bare, np.nan)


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
        geometry = footprint_geometry(polygons) if polygons else None
        setting = context.settings.get(item.source_id, ImportSettings())
        prepared.append((item, polygons, geometry, setting))
    samples = _surface_samples(prepared, context.stack, context)
    walls, roofs = _Surface(), _Surface()
    objects: list[dict[str, Any]] = []
    roofless = 0
    for index, (item, polygons, geometry, setting) in enumerate(prepared):
        check_deadline(context)
        if not polygons:
            continue
        feature = item.feature
        height = building_height(
            feature.attributes,
            height_attribute=setting.height_attribute,
            floors_attribute=setting.floors_attribute,
            surface_heights_m=samples.get(index),
        )
        foot, roof = building_levels(item.heights, height.height_m)
        walls.begin_object()
        roofs.begin_object()
        for rings in polygons:
            for position, ring in enumerate(rings):
                corners, normals = wall_quads(_solid_on_left(ring, exterior=position == 0), foot, roof)
                _add_walls(walls, corners, normals)
        triangles = triangulate_footprint(geometry)
        if triangles is None:
            roofless += 1
        else:
            _add_roof(roofs, triangles, roof)
        objects.append(
            {
                "id": item.id,
                "source_id": item.source_id,
                "subclass": feature.subclass,
                "height_m": height.height_m,
                "height_rule": height.rule.value,
                "foot_y": foot - context.base.height,
                "roof_y": roof - context.base.height,
                "inputs": dict(height.inputs),
            }
        )
    check_deadline(context)
    origin = np.asarray(context.origin, dtype=np.float64)
    surfaces = (
        walls.build(WALLS, WALL_MATERIAL, context.base, origin),
        roofs.build(ROOFS, ROOF_MATERIAL, context.base, origin),
    )
    skipped = len(draped) - len(polygons_features)
    return ContextMesh(
        surfaces=surfaces,
        instances=(),
        objects=tuple(objects),
        skipped=skipped,
        roofless=roofless,
    )


def _add_walls(surface: _Surface, corners: np.ndarray, normals: np.ndarray) -> None:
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


def _add_roof(surface: _Surface, triangles: np.ndarray, roof: float) -> None:
    count = len(triangles)
    if count == 0:
        return
    xyz = np.column_stack([triangles.reshape(-1, 2), np.full(3 * count, roof)])
    up = np.tile(np.array([0.0, 0.0, 1.0]), (3 * count, 1))
    surface.add(xyz, up, np.arange(3 * count, dtype=np.int64).reshape(count, 3))


register_builder(SourceKind.BUILDINGS, build_buildings)
