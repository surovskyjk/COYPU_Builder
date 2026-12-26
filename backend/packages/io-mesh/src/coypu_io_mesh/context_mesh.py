"""The context mesh protocol (ADR 0009, T-151 Part A): baked geometry of every context kind, per tile.

A builder turns the draped features of one kind on one tile into a `ContextMesh`: surfaces (one per material,
drawn as one mesh), instance sets (T-152's trees) and one summary per object. `MESH_BUILDERS` maps each kind
to its builder, so a kind registers itself here and no protocol code changes. Positions are float32,
tile-local, in Godot axes. Triangles are clockwise seen from outside, which is Godot's front face (as
`heightfield_mesh.gd`).

Pure apart from the shapely triangulation, which is imported when first used.
"""

from __future__ import annotations

import logging
import math
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from importlib import import_module
from typing import Any

import numpy as np

from coypu_io_mesh import repair
from coypu_kernel.cancel import CancelToken, DeadlineExceeded
from coypu_kernel.crs import BasePoint, points_to_godot, vector_to_godot
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.terrain_surface import TerrainStack
from coypu_model.context import ContextFeature
from coypu_model.context_models import ContextProduct
from coypu_model.sources import ImportSettings, SourceKind

_TRIANGLE_MIN_AREA = 1e-9  # m^2: a triangle smaller than this is a sliver of the triangulation, and dropped
# An invalid footprint with more vertices than this is not repaired: its roof is skipped and its walls kept.
# Every star polygon {n/(n//2 - 1)} with n up to this repairs in under 0.5 s (the worst is 0.30 s, at
# n = 143). The first one over 0.5 s has 188 vertices. Values 500, 1 000 and 2 000 take 5 s, 24 s and 120 s.
MAX_REPAIR_VERTICES = 150
# The most polygons one building's footprint input may have when a vector reader passes it here (T-151 B, S1,
# F4). A building over it is skipped and counted by the reader, before any shapely object is built from it.
# Union is superlinear in the parts: 700 disjoint slivers take 0.15 to 0.17 s in `footprint_geometry`, and
# 6 667 take 5.8 s. A footprint's vertices are capped by MAX_TRIANGULATE_VERTICES, which the bake applies
# anyway.
MAX_FOOTPRINT_PARTS = 700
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
    # float32 (n, 4): the place of each vertex on its wall or roof, for the client's facades (T-318); None for
    # every surface but a building's shell.
    facade: np.ndarray | None = None


@dataclass(frozen=True, eq=False)
class InstanceSet:
    """Instances of one model (T-152's trees); empty for buildings."""

    name: str
    model: str  # a key the client maps to a mesh, e.g. "tree_broadleaf"
    transforms: np.ndarray  # float32 (k, 12): a 3x4 basis-and-origin per instance, tile-local Godot axes
    object_index: np.ndarray  # int32 (k,): the object each instance belongs to
    # uint8 (k,): each instance's set (T-245), 0 for today's trees and 1 for a woodland's extra set; None is
    # all 0. The instances of set 0 come first, in today's order.
    set_index: np.ndarray | None = None

    def sets(self) -> np.ndarray:
        """Each instance's set as uint8 (k,), the wire's `<name>.set` blob: all 0 when `set_index` is None."""
        if self.set_index is None:
            return np.zeros(len(self.transforms), dtype=np.uint8)
        return np.ascontiguousarray(self.set_index, dtype=np.uint8)


@dataclass(frozen=True, eq=False)
class ContextMesh:
    surfaces: tuple[MeshSurface, ...]
    instances: tuple[InstanceSet, ...]
    objects: tuple[Mapping[str, Any], ...]  # one summary per object, in `object_ranges` order
    skipped: int  # features the builder did not turn into geometry
    roofless: int = 0  # objects whose roof the builder could not make; their walls are kept
    thinned: bool = False  # the tile's trees were cut to MAX_TREES_PER_TILE (T-152)


@dataclass(frozen=True, eq=False)
class DrapedFeature:
    """A feature with the bare-ground height under each of its vertices (base height where no terrain
    covers). A model product (T-226) keeps its own heights, and has none here."""

    id: str  # the feature's GUID
    source_id: str
    feature: ContextFeature | ContextProduct
    heights: np.ndarray  # float64 (n,), one per vertex of `feature.coords`; empty for a product
    height_override: float | None = None  # the user's building height (T-156); None = the computed one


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
    token: CancelToken | None = None  # the bake's token (T-163); made from `deadline` when not given

    def __post_init__(self) -> None:
        if self.token is None:
            limit = None if self.deadline is None else self.deadline - time.monotonic()
            object.__setattr__(self, "token", CancelToken(limit, "the mesh bake"))


ContextMeshBuilder = Callable[[Sequence[DrapedFeature], MeshContext], ContextMesh]

MESH_BUILDERS: dict[
    SourceKind, ContextMeshBuilder
] = {}  # BUILDINGS registers in `coypu_io_mesh/buildings.py`


_LOG = logging.getLogger(__name__)


def check_deadline(context: MeshContext) -> None:
    """Raise MeshBakeTimeout once the context's token has passed its deadline. Builders call it between
    objects. A cancel is not a timeout: it raises `Cancelled`, which the handler maps to its own code
    (T-163)."""
    try:
        context.token.check()  # set by MeshContext.__post_init__
    except DeadlineExceeded:
        raise MeshBakeTimeout() from None


def footprint_geometry(
    polygons: Sequence[Sequence[np.ndarray]], token: CancelToken | None = None
) -> Any | None:
    """The shapely polygon of a footprint, made valid, or None when it has no valid polygonal form.

    `polygons` holds, per polygon, its rings (exterior first, each an open (k, 2) array of at least 3
    vertices). The valid polygons are unioned first, so parts that share an edge make one footprint (T-151 B,
    S7). An invalid polygon is repaired with `make_valid(method="structure")`, which stays fast on
    self-crossing rings. The invalid polygons together up to MAX_REPAIR_VERTICES vertices are repaired in
    process. More than that is repaired by the repair worker, in one batch with a hard timeout (T-163, F79).
    The batch takes `token`, the caller's cancel and deadline (a bake's `MeshContext.token`, or a parse's), so
    a cancel ends the wait. A batch the worker drops, by its timeout, a cancel or a dead worker, drops the
    footprint, with a warning that names the count. A valid footprint is not repaired, so only
    `triangulate_footprint`'s cap applies to it."""
    shapely = import_module("shapely")
    kept = [rings for rings in polygons if len(rings)]
    if not kept:
        return None
    built = [shapely.Polygon(rings[0], rings[1:]) for rings in kept]
    invalid = [rings for rings, geometry in zip(kept, built, strict=True) if not geometry.is_valid]
    invalid_vertices = sum(len(ring) for rings in invalid for ring in rings)
    if invalid_vertices > MAX_REPAIR_VERTICES:
        repaired = repair.repair_polygons([shapely.Polygon(rings[0], rings[1:]) for rings in invalid], token)
        if repaired is None:
            _LOG.warning(
                "%d invalid footprint polygon(s) of %d vertices were dropped: the repair worker did not "
                "answer in time",
                len(invalid),
                invalid_vertices,
            )
            return None
        fixed = [geometry for geometry in repaired if geometry is not None]
        if len(fixed) < len(repaired):
            _LOG.warning(
                "%d invalid footprint polygon(s) could not be repaired and were dropped",
                len(repaired) - len(fixed),
            )
    else:
        fixed = [
            shapely.make_valid(shapely.Polygon(rings[0], rings[1:]), method="structure") for rings in invalid
        ]
    parts = [geometry for geometry in built if geometry.is_valid]
    parts.extend(fixed)
    if not parts:
        return None
    footprint = parts[0] if len(parts) == 1 else shapely.union_all(parts)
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


def area_surface(
    polygons: Sequence[Sequence[np.ndarray]], token: CancelToken | None = None
) -> tuple[Any | None, np.ndarray | None]:
    """The shell of an area and its triangles: `thin_rings` to the triangulation cap, then
    `footprint_geometry` with `token`, then `triangulate_footprint`. The shell is None when the rings have no
    valid polygonal form, so no surface can be made of them; the triangles are None when the shell cannot be
    triangulated (no roof can be made)."""
    thinned, _tolerance = thin_rings(polygons)
    shell = footprint_geometry(thinned, token)
    if shell is None:
        return None, None
    return shell, triangulate_footprint(shell)


# --- the helpers that the builders share (T-152, T-153 and buildings) ---

MAX_SAMPLES = 400  # the surface samples of one footprint, at most
MAX_GRID_NODES = 250_000  # the grid of one footprint's sampling, at most, before its spacing is widened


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


class SurfaceAccumulator:
    """One surface accumulated in project coordinates, with an object range per object."""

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
