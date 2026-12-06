"""The context mesh protocol (ADR 0009, T-151 Part A): baked geometry of every context kind, per tile.

A builder turns the draped features of one kind on one tile into a `ContextMesh`: surfaces (one per material,
drawn as one mesh), instance sets (T-152's trees) and one summary per object. `MESH_BUILDERS` maps each kind
to its builder, so a kind registers itself here and no protocol code changes. Positions are float32,
tile-local, in Godot axes. Triangles are clockwise seen from outside, which is Godot's front face (as
`heightfield_mesh.gd`).

Pure apart from the shapely triangulation, which is imported when first used.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from importlib import import_module
from typing import Any

import numpy as np

from coypu_builder.domain.context import ContextFeature
from coypu_builder.domain.crs import BasePoint
from coypu_builder.domain.geometry.alignment import Alignment
from coypu_builder.domain.sources import ImportSettings, SourceKind
from coypu_builder.domain.terrain_surface import TerrainStack

_TRIANGLE_MIN_AREA = 1e-9  # m^2: a triangle smaller than this is a sliver of the triangulation, and dropped
# An invalid footprint with more vertices than this is not repaired: its roof is skipped and its walls kept.
# Every star polygon {n/(n//2 - 1)} with n up to this repairs in under 0.5 s (the worst is 0.30 s, at
# n = 143). The first one over 0.5 s has 188 vertices. Values 500, 1 000 and 2 000 take 5 s, 24 s and 120 s.
MAX_REPAIR_VERTICES = 150


class MeshBakeTimeout(Exception):
    """A builder ran past its deadline (`MeshContext.deadline`). The handler refuses the tile."""


@dataclass(frozen=True, eq=False)
class MeshSurface:
    """One material of a context mesh: the client draws it as one mesh."""

    name: str  # e.g. "walls", "roofs"; T-152: "canopy"; T-153: "water"
    material: str  # a key the client maps to a material, e.g. "building_wall"
    positions: np.ndarray  # float32 (n, 3), tile-local Godot axes
    normals: np.ndarray  # float32 (n, 3)
    indices: np.ndarray  # uint32 (m,), triangles
    object_ranges: np.ndarray  # int32 (objects + 1,): each object's start into `indices`, for picking


@dataclass(frozen=True, eq=False)
class InstanceSet:
    """Instances of one model (T-152's trees); empty for buildings."""

    name: str
    model: str  # a key the client maps to a mesh, e.g. "tree_broadleaf"
    transforms: np.ndarray  # float32 (k, 12): a 3x4 basis-and-origin per instance, tile-local Godot axes
    object_index: np.ndarray  # int32 (k,): the object each instance belongs to


@dataclass(frozen=True, eq=False)
class ContextMesh:
    surfaces: tuple[MeshSurface, ...]
    instances: tuple[InstanceSet, ...]
    objects: tuple[Mapping[str, Any], ...]  # one summary per object, in `object_ranges` order
    skipped: int  # features the builder did not turn into geometry
    roofless: int = 0  # objects whose roof the builder could not make; their walls are kept


@dataclass(frozen=True, eq=False)
class DrapedFeature:
    """A feature with the bare-ground height under each of its vertices (base height where no terrain
    covers)."""

    id: str  # the feature's GUID
    source_id: str
    feature: ContextFeature
    heights: np.ndarray  # float64 (n,), one per vertex of `feature.coords`


@dataclass(frozen=True, eq=False)
class MeshContext:
    """What a builder may need besides the features. It holds no protocol types."""

    stack: TerrainStack  # the terrain stack; a builder queries it off the event loop
    base: BasePoint  # the project base point
    origin: tuple[float, float, float]  # Godot axes relative to the base point: the tile's south-west corner
    bounds: tuple[float, float, float, float]  # the tile's (min_e, min_n, max_e, max_n) in the project CRS
    alignments: tuple[Alignment, ...]  # for T-152's band near the track
    settings: Mapping[str, ImportSettings]  # each context source's settings, by source id
    deadline: float | None = None  # `time.monotonic()` after which the builder stops; None for no limit


ContextMeshBuilder = Callable[[Sequence[DrapedFeature], MeshContext], ContextMesh]

MESH_BUILDERS: dict[SourceKind, ContextMeshBuilder] = {}  # BUILDINGS registers in `io/mesh/buildings.py`


def check_deadline(context: MeshContext) -> None:
    """Raise MeshBakeTimeout once the context's deadline has passed. Builders call it between objects."""
    if context.deadline is not None and time.monotonic() >= context.deadline:
        raise MeshBakeTimeout()


def footprint_geometry(polygons: Sequence[Sequence[np.ndarray]]) -> Any | None:
    """The shapely polygon of a footprint, made valid, or None when it has no valid polygonal form.

    `polygons` holds, per polygon, its rings (exterior first, each an open (k, 2) array of at least 3
    vertices). An invalid footprint is repaired with `make_valid(method="structure")`, which stays fast on
    self-crossing rings; one with more than MAX_REPAIR_VERTICES vertices is not repaired (None). A valid
    footprint is never capped."""
    shapely = import_module("shapely")
    geometries = [shapely.Polygon(rings[0], rings[1:]) for rings in polygons if len(rings)]
    if not geometries:
        return None
    footprint = geometries[0] if len(geometries) == 1 else shapely.MultiPolygon(geometries)
    if not footprint.is_valid:
        if sum(len(ring) for rings in polygons for ring in rings) > MAX_REPAIR_VERTICES:
            return None
        footprint = shapely.make_valid(footprint, method="structure")
    if footprint.is_empty or not footprint.is_valid or footprint.geom_type not in ("Polygon", "MultiPolygon"):
        return None
    return footprint


def triangulate_footprint(footprint: Any | None) -> np.ndarray | None:
    """The triangles covering a footprint (its `footprint_geometry`, or None) with its holes, as float64
    (m, 3, 2), each clockwise in plan.

    Shapely's constrained Delaunay triangulation keeps the holes open. A footprint with no valid polygonal
    form gives None: its roof is skipped and its walls are kept."""
    if footprint is None:
        return None
    shapely = import_module("shapely")
    corners: list[np.ndarray] = []
    for triangle in shapely.constrained_delaunay_triangles(footprint).geoms:
        ring = np.asarray(triangle.exterior.coords, dtype=np.float64)[:3]
        if triangle.area < _TRIANGLE_MIN_AREA:
            continue
        corners.append(ring)
    if not corners:
        return np.zeros((0, 3, 2), dtype=np.float64)
    triangles = np.stack(corners)
    return _clockwise(triangles)


def _clockwise(triangles: np.ndarray) -> np.ndarray:
    """Reverse each triangle whose plan (E, N) signed area is positive, so that all are clockwise seen from
    +H."""
    a, b, c = triangles[:, 0], triangles[:, 1], triangles[:, 2]
    area2 = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (c[:, 0] - a[:, 0]) * (b[:, 1] - a[:, 1])
    counter_clockwise = area2 > 0.0
    out = triangles.copy()
    out[counter_clockwise] = triangles[counter_clockwise][:, [0, 2, 1]]
    return out


def register_builder(kind: SourceKind, builder: ContextMeshBuilder) -> None:
    """Register the builder of a context kind (T-152 and T-153 call this for their kinds)."""
    MESH_BUILDERS[kind] = builder
