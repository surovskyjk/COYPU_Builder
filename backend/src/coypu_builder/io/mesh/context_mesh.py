"""The context mesh protocol (ADR 0009, T-151 Part A): baked geometry of every context kind, per tile.

A builder turns the draped features of one kind on one tile into a `ContextMesh`: surfaces (one per material,
drawn as one mesh), instance sets (T-152's trees) and one summary per object. `MESH_BUILDERS` maps each kind
to its builder, so a kind registers itself here and no protocol code changes. Positions are float32,
tile-local, in Godot axes. Triangles are clockwise seen from outside, which is Godot's front face (as
`heightfield_mesh.gd`).

Pure apart from the shapely triangulation, which is imported when first used.
"""

from __future__ import annotations

import math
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
# A footprint with more coordinates than this is triangulated by no one: the constrained Delaunay
# triangulation is super-linear on a valid ring too (a valid 48 002-vertex comb held a bake for 57 s).
# Its roof is skipped and its walls kept, or, for an area, it is thinned first by `thin_rings`.
# The cap is 3 000, not 5 000: at 5 000 a valid square with 990 holes took 1.24 s and a zigzag 1.16 s to
# triangulate, and at 4 000 the holed square took 0.8 to 1.1 s. At 3 000 the worst valid shape took 0.67 s
# (the holed square; circle 0.41 s, zigzag 0.51 s, comb 0.23 s), measured on a loaded machine.
MAX_TRIANGULATE_VERTICES = 3_000
# The tolerances (m) that `thin_rings` tries in turn: the first whose result fits the cap wins.
THIN_TOLERANCES_M = (0.5, 1.0, 2.0, 4.0, 8.0, 16.0)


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
    footprint is not repaired, so only `triangulate_footprint`'s cap applies to it."""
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


def _vertex_count(polygons: Sequence[Sequence[np.ndarray]]) -> int:
    return sum(len(ring) for rings in polygons for ring in rings)


def _sweep(ring: np.ndarray, tolerance: float) -> np.ndarray:
    """The vertices of an open ring that one pass keeps: its first vertex, then each vertex at least
    `tolerance` from the last vertex kept. Each choice depends on the one before, so the sweep is a plain loop
    over floats, linear in the ring's length."""
    xs = ring[:, 0].tolist()
    ys = ring[:, 1].tolist()
    kept = [0]
    last_x, last_y = xs[0], ys[0]
    for index in range(1, len(xs)):
        if math.hypot(xs[index] - last_x, ys[index] - last_y) >= tolerance:
            kept.append(index)
            last_x, last_y = xs[index], ys[index]
    return ring[kept]


def _thin_at(polygons: Sequence[Sequence[np.ndarray]], tolerance: float) -> list[list[np.ndarray]]:
    """One pass of `thin_rings` at one tolerance. An exterior keeps at least 3 vertices, evenly spaced by
    index when the sweep leaves fewer; a hole with fewer than 3 is dropped."""
    thinned: list[list[np.ndarray]] = []
    for rings in polygons:
        kept_rings: list[np.ndarray] = []
        for position, ring in enumerate(rings):
            kept = _sweep(ring, tolerance)
            if len(kept) < 3:
                if position > 0 or len(ring) < 3:
                    continue
                kept = ring[np.linspace(0, len(ring) - 1, 3).round().astype(np.intp)]
            kept_rings.append(kept)
        thinned.append(kept_rings)
    return thinned


def thin_rings(
    polygons: Sequence[Sequence[np.ndarray]], max_vertices: int = MAX_TRIANGULATE_VERTICES
) -> tuple[list[list[np.ndarray]], float]:
    """The rings of an area, thinned to at most `max_vertices` vertices, and the tolerance (m) that did it.

    `polygons` has the shape of `footprint_geometry`'s input: per polygon, its rings, exterior first, each an
    open (k, 2) float64 array. Within the cap it comes back unchanged with 0.0. Otherwise the tolerances of
    THIN_TOLERANCES_M are tried in turn, each on the original rings, and the first whose total fits is used.
    An area still over the cap at the last tolerance gives that result: the caller checks the count and skips
    it."""
    if _vertex_count(polygons) <= max_vertices:
        return polygons, 0.0
    thinned: list[list[np.ndarray]] = []
    for tolerance in THIN_TOLERANCES_M:
        thinned = _thin_at(polygons, tolerance)
        if _vertex_count(thinned) <= max_vertices:
            break
    return thinned, tolerance


def triangulate_footprint(footprint: Any | None) -> np.ndarray | None:
    """The triangles covering a footprint (its `footprint_geometry`, or None) with its holes, as float64
    (m, 3, 2), each clockwise in plan.

    Shapely's constrained Delaunay triangulation keeps the holes open. A footprint with no valid polygonal
    form gives None: its roof is skipped and its walls are kept. So does a footprint with more than
    MAX_TRIANGULATE_VERTICES coordinates, valid or not, which is counted before any GEOS work."""
    if footprint is None:
        return None
    shapely = import_module("shapely")
    if shapely.get_num_coordinates(footprint) > MAX_TRIANGULATE_VERTICES:
        return None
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
