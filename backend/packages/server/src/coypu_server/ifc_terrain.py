"""The terrain of an IFC export, clipped to the corridor (ADR 0024 §9, T-225 contract 6).

The corridor is the envelope of every exported track design, widened by the buffer, as `coypu_io_gis.envelope`
computes it. The terrain stack's surfaces are triangulated at their own resolution: a TIN keeps its
triangles, a
grid is cut into its cells at the cell corners. Triangles with a missing height at a corner are dropped. Each
surface is clipped to the envelope, to the part of the terrain tile grid (level 0) the tile covers, and to
the part
that no higher-precedence surface covers. Each clipped piece is triangulated without new points, and every
vertex
takes its height from the stack at its point, so it equals the stack's height there.

The server runs this with the gis extra, which has shapely. io-ifc receives the tiles as data."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from typing import Any, Final

import numpy as np

from coypu_io_gis.envelope import EnvelopeOptions, corridor_envelope
from coypu_io_ifc.view import TerrainTileInfo
from coypu_io_mesh.terrain_tiles import tile_bounds, tiles_for_coverage
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.terrain_surface import GridSurface, TerrainStack, TinSurface

TERRAIN_LEVEL: Final = 0
"""The tile level the terrain is cut on: the base level of the terrain tile grid (512 m a side)."""


def _surfaces(stack: TerrainStack) -> Iterator[Any]:
    """The stack's surfaces by precedence, a nested stack flattened in place."""
    for surface in stack.surfaces:
        if isinstance(surface, TerrainStack):
            yield from _surfaces(surface)
        else:
            yield surface


def _nodes_and_triangles(surface: Any) -> tuple[np.ndarray, np.ndarray] | None:
    """The surface's nodes as (n, 2) E, N and its triangles as (m, 3) node indices, with the triangles whose
    corners all have a height. None for a surface kind this export does not clip."""
    if isinstance(surface, TinSurface):
        nodes = np.asarray(surface.points[:, :2], dtype=np.float64)
        tri = surface.triangles.astype(np.int64)
    elif isinstance(surface, GridSurface):
        grid = surface.grid
        rows, cols = grid.heights.shape
        e = grid.origin_e + grid.cell_e * np.arange(cols + 1, dtype=np.float64)
        n = grid.origin_n - grid.cell_n * np.arange(rows + 1, dtype=np.float64)
        ee, nn = np.meshgrid(e, n)
        nodes = np.column_stack([ee.ravel(), nn.ravel()])
        r, c = np.meshgrid(np.arange(rows, dtype=np.int64), np.arange(cols, dtype=np.int64), indexing="ij")
        a = (r * (cols + 1) + c).ravel()
        tri = np.concatenate(
            [np.column_stack([a, a + 1, a + cols + 2]), np.column_stack([a, a + cols + 2, a + cols + 1])]
        )
    else:
        return None
    valid = np.isfinite(np.asarray(surface.heights(nodes[:, 0], nodes[:, 1]), dtype=np.float64).reshape(-1))
    return nodes, tri[valid[tri].all(axis=1)]


def _slow_triangles(part: Any) -> np.ndarray:
    """The triangles covering one polygon part that is not a triangle, as (k, 3, 2): its constrained Delaunay
    triangulation, which adds no point, so every vertex is a corner or a boundary crossing."""
    import shapely

    found = [
        piece for piece in shapely.get_parts(shapely.constrained_delaunay_triangles(part)) if piece.area > 0.0
    ]
    if not found:
        return np.empty((0, 3, 2))
    return np.asarray([np.asarray(piece.exterior.coords[:3], dtype=np.float64) for piece in found])


def _clipped_triangles(polygons: np.ndarray, keep: Any) -> list[np.ndarray]:
    """The triangles of `polygons` inside `keep`: a triangle wholly inside is kept as it is, and the others
    are
    clipped to `keep`. A clipped piece that is a triangle is kept, and any other piece is triangulated."""
    import shapely

    inside = shapely.within(polygons, keep)
    found = [shapely.get_coordinates(polygons[inside]).reshape(-1, 4, 2)[:, :3]] if inside.any() else []
    edge = polygons[~inside]
    if len(edge) == 0:
        return found
    parts = shapely.get_parts(shapely.intersection(edge, keep))
    parts = parts[
        (shapely.get_type_id(parts) == shapely.GeometryType.POLYGON.value) & (shapely.area(parts) > 0.0)
    ]
    plain = (shapely.get_num_coordinates(parts) == 4) & (shapely.get_num_interior_rings(parts) == 0)
    if plain.any():
        found.append(shapely.get_coordinates(parts[plain]).reshape(-1, 4, 2)[:, :3])
    for part in parts[~plain]:
        found.append(_slow_triangles(part))
    return found


def _tile_triangles(surfaces: Sequence[Any], envelope: Any, box: Any) -> np.ndarray:
    """The clipped triangles of one tile as (k, 3, 2) E, N, from every surface in precedence order. A
    surface's
    triangles are clipped to what no higher-precedence surface covers."""
    import shapely

    region = envelope.intersection(box)
    if region.is_empty:
        return np.empty((0, 3, 2))
    shapely.prepare(region)
    low_e, low_n, high_e, high_n = region.bounds
    covered: Any = None
    found: list[np.ndarray] = []
    for number, surface in enumerate(surfaces):
        built = _nodes_and_triangles(surface)
        if built is None:
            continue
        nodes, tri = built
        corners = nodes[tri]
        near = (
            (corners[:, :, 0].max(axis=1) >= low_e)
            & (corners[:, :, 0].min(axis=1) <= high_e)
            & (corners[:, :, 1].max(axis=1) >= low_n)
            & (corners[:, :, 1].min(axis=1) <= high_n)
        )
        corners = corners[near]
        if len(corners) == 0:
            continue
        polygons = shapely.polygons(np.concatenate([corners, corners[:, :1]], axis=1))
        polygons = polygons[shapely.intersects(polygons, region)]
        if len(polygons) == 0:
            continue
        keep = region if covered is None else region.difference(covered)
        if not keep.is_empty:
            found.extend(_clipped_triangles(polygons, keep))
        if number + 1 < len(surfaces):
            union = shapely.union_all(polygons)
            covered = union if covered is None else covered.union(union)
    if not found:
        return np.empty((0, 3, 2))
    return np.concatenate(found)


def _tile_of(stack: TerrainStack, triangles: np.ndarray, ix: int, iy: int) -> TerrainTileInfo | None:
    """The tile's vertices with the stack's heights, and its triangles whose vertices all have a height."""
    unique, index = np.unique(triangles.reshape(-1, 2), axis=0, return_inverse=True)
    heights = np.asarray(stack.heights(unique[:, 0], unique[:, 1]), dtype=np.float64).reshape(-1)
    tri = index.reshape(-1, 3)
    tri = tri[np.isfinite(heights[tri]).all(axis=1)]
    if len(tri) == 0:
        return None
    used, renumbered = np.unique(tri, return_inverse=True)
    vertices = np.column_stack([unique[used], heights[used]])
    return TerrainTileInfo(
        ix=ix, iy=iy, vertices=vertices, triangles=renumbered.reshape(-1, 3).astype(np.int64)
    )


def terrain_tiles(
    stack: TerrainStack, alignments: Sequence[Alignment], buffer_m: float
) -> tuple[TerrainTileInfo, ...]:
    """The terrain tiles inside the corridor of `alignments`, widened by `buffer_m`, sorted by their index.
    Empty
    when no alignment is given, or when no triangle of the terrain lies in the corridor."""
    import shapely

    if not alignments:
        return ()
    envelope = corridor_envelope(list(alignments), EnvelopeOptions(buffer_m=buffer_m))
    surfaces = list(_surfaces(stack))
    tiles: list[TerrainTileInfo] = []
    for ix, iy in tiles_for_coverage(TERRAIN_LEVEL, [envelope]):
        low_e, low_n, high_e, high_n = tile_bounds(TERRAIN_LEVEL, ix, iy)
        triangles = _tile_triangles(surfaces, envelope, shapely.box(low_e, low_n, high_e, high_n))
        if len(triangles) == 0:
            continue
        tile = _tile_of(stack, triangles, ix, iy)
        if tile is not None:
            tiles.append(tile)
    return tuple(tiles)
