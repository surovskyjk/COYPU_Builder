"""Context tiles: which features lie in which 512 m tile, and their draped geometry (ADR 0009, T-150).

A feature belongs to the one tile that holds its anchor point (`domain/context.py`). The tile index is built
once for each fingerprint of the project's context sources, in a worker thread when it is large. `drape_tile`
turns the features of one tile into the wire arrays of `context.tile`: vertices in Godot axes relative to the
tile's south-west corner, float32, with the bare-ground terrain height at each vertex (surface models are
ignored, F57). A tile's features are ordered polygons first, then lines, then points, so each kind of feature
is one run of parts: the polygons' parts are contiguous, and `polygon_offsets` names them.

The module is pure apart from the terrain stack it samples. Its functions run in worker threads or on the
event loop as the handlers call them, and never read a project's mutable state except through the snapshot
the handlers pass in.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from math import floor
from typing import Any

import numpy as np

from coypu_builder.domain.context import CONTEXT_KINDS, ContextFeature, GeometryType
from coypu_builder.domain.crs import BasePoint, points_to_godot
from coypu_builder.domain.geometry.alignment import Alignment
from coypu_builder.domain.sources import ImportSettings, SourceKind
from coypu_builder.domain.terrain_surface import TerrainStack
from coypu_builder.io.mesh.context_mesh import DrapedFeature, MeshContext
from coypu_builder.io.mesh.terrain_tiles import tile_bounds, tile_edge

MAX_FRAME_BYTES = 15 * 1024 * 1024  # a frame over this is refused: the client's receive buffer is 16 MiB
FEATURE_HEADER_BYTES = 256  # an estimate of one feature's share of the JSON header, checked before the drape
INDEX_OFF_LOOP_FEATURES = 5_000  # an index of more features is built in a worker thread
ALIGNMENT_KINDS = frozenset(
    {SourceKind.VEGETATION.value}
)  # the kinds whose meshes follow the alignments (T-152)
# Upper bounds for the frame of `context.mesh`, per vertex and per feature, before anything is built. A wall
# takes 4 vertices (24 bytes each: a position and a normal) and 6 indices (4 bytes each) per edge, one edge
# per vertex at most: 120 bytes. A roof takes 3 vertices (24 bytes) and 3 indices (12 bytes) per triangle,
# and a repaired ring can give about 2 triangles per vertex: 168 bytes. The total is 288 bytes per vertex. The
# object summary is well under 512 bytes of JSON.
MESH_BYTES_PER_VERTEX = 288
MESH_BYTES_PER_FEATURE = 512
# The memory of one object summary in a baked mesh, which the cache holds: measured on 5 000 synthetic
# buildings with 36-character GUIDs, by the deep size of their dicts, as 655 bytes for an ATTRIBUTE rule, 613
# for FLOORS and 469 for DEFAULT. The constant takes the largest, rounded up.
OBJECT_SUMMARY_BYTES = 700
MESH_BAKE_DEADLINE_S = 20  # a tile's mesh bake is refused past this, checked between buildings
CONTEXT_ORDER = tuple(sorted(kind.value for kind in CONTEXT_KINDS))
_GEOMETRY_RANK = {GeometryType.POLYGON: 0, GeometryType.LINE: 1, GeometryType.POINT: 2}


@dataclass(frozen=True, eq=False)
class ContextItem:
    """One feature of a context source, with the GUID and the source it came from."""

    kind: SourceKind
    id: str
    source_id: str
    feature: ContextFeature


@dataclass(frozen=True, eq=False)
class TileEntry:
    """The features of one tile and kind, in the order the tile is served: polygons, lines, points. The index
    holds references to the features and their GUIDs, not an object per feature: an index of a quarter of a
    million features would otherwise make the garbage collector pause the event loop (T-150, F6)."""

    ids: tuple[str, ...]
    source_ids: tuple[str, ...]
    features: tuple[ContextFeature, ...]
    vertices: int
    estimate: int  # the arrays and the header share of the frame, before the drape
    digest: str  # what `context.tiles` reports for the tile; see `_tile_digest`
    origin: tuple[float, float, float]  # the tile's origin in Godot axes; see `tile_origin`
    extent: tuple[float, float, float, float]  # the members' horizontal bounds; see `tile_extent`

    def items(self, kind: SourceKind) -> tuple[ContextItem, ...]:
        return tuple(
            ContextItem(kind, identifier, source_id, feature)
            for identifier, source_id, feature in zip(self.ids, self.source_ids, self.features, strict=True)
        )


@dataclass(frozen=True, eq=False)
class ContextIndex:
    """The tiles of one fingerprint: each by its (kind, tx, ty), and the keys in the order they are listed."""

    tiles: dict[tuple[str, int, int], TileEntry] = field(default_factory=dict)
    ordered: tuple[tuple[str, int, int], ...] = ()

    def listed(self, kind: str | None) -> list[tuple[str, int, int]]:
        return [key for key in self.ordered if kind is None or key[0] == kind]


@dataclass(frozen=True, eq=False)
class DrapedTile:
    origin: tuple[float, float, float]  # Godot axes relative to the base point: the tile's south-west corner
    xyz: np.ndarray  # float32 (n, 3), tile-local
    part_offsets: np.ndarray  # int32 (p + 1,): the vertex index where each part starts; last = n
    polygon_offsets: np.ndarray  # int32 (q + 1,): the part index where each polygon starts; last = the parts
    # of the polygons, which is where the first line or point starts
    feature_offsets: np.ndarray  # int32 (f + 1,): the part index where each feature starts; last = p
    draped: tuple[bool, ...]  # per feature: every vertex is over the terrain

    @property
    def nbytes(self) -> int:
        return (
            self.xyz.nbytes
            + self.part_offsets.nbytes
            + self.polygon_offsets.nbytes
            + self.feature_offsets.nbytes
        )


def items_of(entries: Sequence[tuple[str, object]], kind: SourceKind | None = None) -> list[ContextItem]:
    """The features of the context sources among `entries` (source id and entry pairs), in source order then
    object order. A hidden or unavailable source takes no part (T-157)."""
    items: list[ContextItem] = []
    for source_id, entry in entries:
        source_kind = entry.dataset.kind
        if source_kind not in CONTEXT_KINDS or (kind is not None and source_kind is not kind):
            continue
        if not entry.available or not entry.shown:
            continue
        for record in entry.dataset.objects:
            payload = entry.payloads.get(record.id)
            if isinstance(payload, ContextFeature):
                items.append(ContextItem(source_kind, str(record.id), str(source_id), payload))
    return items


def context_items(project, kind: SourceKind | None = None) -> list[ContextItem]:
    """The features of the project's context sources, in source order then object order."""
    return items_of(list(project.sources.items()), kind)


def tile_of(anchor: tuple[float, float]) -> tuple[int, int]:
    """The level-0 tile that holds an anchor point: the tile whose south-west corner is the floor of the
    point."""
    edge = tile_edge(0)
    return floor(anchor[0] / edge), floor(anchor[1] / edge)


def tile_order(items: Sequence) -> list:
    """The features of a tile in the order they are served: polygons, then lines, then points, each group in
    the order it came. `items` are features or `ContextItem`s."""
    return sorted(items, key=lambda item: _GEOMETRY_RANK[_feature_of(item).geometry])


def _feature_of(item) -> ContextFeature:
    return item.feature if isinstance(item, ContextItem) else item


def tile_bytes(features: Sequence[ContextFeature]) -> int:
    """The size of the tile's arrays, computed before anything is draped."""
    vertices = sum(feature.vertex_count for feature in features)
    parts = sum(len(feature.parts) for feature in features)
    polygons = sum(len(feature.polygons) for feature in features)
    return 12 * vertices + 4 * ((parts + 1) + (polygons + 1) + (len(features) + 1))


def frame_estimate(features: Sequence[ContextFeature]) -> int:
    """The size of the tile's frame before the drape: its arrays, and a share of the header per feature."""
    return tile_bytes(features) + FEATURE_HEADER_BYTES * len(features)


def build_index(entries: Sequence[tuple[str, object]], stamp: tuple) -> ContextIndex:
    """The tile index of the context sources among `entries`. It reads the entries it is given and nothing
    else, so it may run in a worker thread. A hidden or unavailable source takes no part (T-157). `stamp` is
    the terrain revision and the base point, which every tile's digest covers (see `_tile_digest`). The base
    point also places each tile's origin and extent, which are computed here once per index and not per
    listing."""
    _terrain_revision, base = stamp
    base = base or BasePoint(0.0, 0.0, 0.0)
    generations = {str(source_id): entry.generation for source_id, entry in entries}
    buckets: dict[tuple[str, int, int], tuple[list[str], list[str], list[ContextFeature]]] = {}
    for source_id, entry in entries:
        source_kind = entry.dataset.kind
        if source_kind not in CONTEXT_KINDS or not entry.available or not entry.shown:
            continue
        for record in entry.dataset.objects:
            feature = entry.payloads.get(record.id)
            if not isinstance(feature, ContextFeature):
                continue
            tx, ty = tile_of(feature.anchor)
            found = buckets.get((source_kind.value, tx, ty))
            if found is None:
                found = buckets[(source_kind.value, tx, ty)] = ([], [], [])
            found[0].append(record.id)
            found[1].append(source_id)
            found[2].append(feature)
    tiles: dict[tuple[str, int, int], TileEntry] = {}
    for key, (ids, sources, features) in buckets.items():
        order = sorted(range(len(features)), key=lambda index: _GEOMETRY_RANK[features[index].geometry])
        served = tuple(features[index] for index in order)
        vertices = sum(feature.vertex_count for feature in served)
        served_ids = tuple(str(ids[index]) for index in order)
        served_sources = tuple(str(sources[index]) for index in order)
        tiles[key] = TileEntry(
            ids=served_ids,
            source_ids=served_sources,
            features=served,
            vertices=vertices,
            estimate=frame_estimate(served),
            digest=_tile_digest(key, stamp, served_ids, served_sources, generations),
            origin=tile_origin(base, key[1], key[2]),
            extent=tile_extent(served, base),
        )
    listed = sorted(tiles, key=lambda key: (CONTEXT_ORDER.index(key[0]), key[2], key[1]))
    return ContextIndex(tiles=tiles, ordered=tuple(listed))


def _tile_digest(
    key: tuple[str, int, int],
    stamp: tuple,
    ids: tuple[str, ...],
    source_ids: tuple[str, ...],
    generations: Mapping[str, int],
) -> str:
    """The digest of one tile: what its mesh depends on. It covers the tile, the terrain revision and the base
    point of `stamp`, and each of its features with its source and that source's generation. A hidden source
    takes its features out of their tiles, so only the tiles that held them change (T-155, decision 5)."""
    members = tuple(
        (identifier, source_id, generations[source_id])
        for identifier, source_id in zip(ids, source_ids, strict=True)
    )
    return hashlib.sha256(repr((key, stamp, members)).encode("utf-8")).hexdigest()


def alignment_token(stamp: tuple) -> str:
    """A short digest of the alignments' stamp (`ProjectState.alignment_stamp`). It changes when an alignment
    is added, removed or replaced, and not when one is renamed (a rename keeps its generation)."""
    return hashlib.sha256(repr(stamp).encode("utf-8")).hexdigest()[:16]


def listed_digest(digest: str, kind: str, token: str) -> str:
    """The digest a client sees for a tile listed by `context.tiles`. For a kind whose mesh follows the
    alignments (`ALIGNMENT_KINDS`) it also covers the alignments' token, so a changed alignment changes the
    digest a client compares; the other kinds keep the tile's own digest."""
    if kind not in ALIGNMENT_KINDS:
        return digest
    return hashlib.sha256((digest + token).encode("utf-8")).hexdigest()


def tile_origin(base: BasePoint, tx: int, ty: int) -> tuple[float, float, float]:
    """The south-west corner of tile (tx, ty), in Godot axes relative to the base point: the origin of the
    tile's node, of its draped arrays and of its mesh (`context.tiles`, `context.tile`, `context.mesh`)."""
    edge = tile_edge(0)
    origin = points_to_godot(
        np.array([[tx * edge, ty * edge, base.height]], dtype=np.float64), base, dtype=np.float64
    )[0]
    return (float(origin[0]), float(origin[1]), float(origin[2]))


def tile_extent(features: Sequence[ContextFeature], base: BasePoint) -> tuple[float, float, float, float]:
    """The horizontal bounds of a tile's members: the union of their vertices, as (min x, min z, max x, max z)
    in Godot axes relative to the base point, the frame of `origin`. A wood, a row or a lake is baked whole in
    the tile that holds its anchor, so its bounds can reach far past the tile's 512 m square; the client
    measures the camera's distance to these bounds (T-155 Part B). Computed once per index, beside the digest.
    """
    coords = np.vstack([feature.coords for feature in features])
    godot = points_to_godot(np.column_stack([coords, np.zeros(len(coords))]), base, dtype=np.float64)
    return (
        float(godot[:, 0].min()),
        float(godot[:, 2].min()),
        float(godot[:, 0].max()),
        float(godot[:, 2].max()),
    )


def drape_tile(
    features: Sequence[ContextFeature], stack: TerrainStack, base: BasePoint, tx: int, ty: int
) -> DrapedTile:
    """The features of tile (tx, ty) draped on the bare-ground heights of `stack`, in tile-local Godot axes,
    polygons first."""
    features = tile_order(features)
    edge = tile_edge(0)
    origin = points_to_godot(
        np.array([[tx * edge, ty * edge, base.height]], dtype=np.float64), base, dtype=np.float64
    )[0]
    vertices = sum(feature.vertex_count for feature in features)
    if vertices:
        xy = np.vstack([feature.coords for feature in features])
        found, _source = stack.heights_and_source(xy[:, 0], xy[:, 1], bare_ground=True)
        known = np.isfinite(found)
        heights = np.where(known, found, base.height)
        positions = points_to_godot(np.column_stack([xy, heights]), base, dtype=np.float64) - origin
    else:
        known = np.zeros(0, dtype=bool)
        positions = np.zeros((0, 3), dtype=np.float64)
    part_offsets: list[int] = []
    polygon_offsets: list[int] = []
    feature_offsets: list[int] = []
    draped: list[bool] = []
    vertex = 0
    part = 0
    for feature in features:
        feature_offsets.append(part)
        part_offsets.extend(vertex + int(start) for start in feature.parts)
        if feature.geometry is GeometryType.POLYGON:
            polygon_offsets.extend(part + int(start) for start in feature.polygons)
        draped.append(bool(known[vertex : vertex + feature.vertex_count].all()))
        vertex += feature.vertex_count
        part += len(feature.parts)
    feature_offsets.append(part)
    part_offsets.append(vertex)
    polygon_parts = sum(
        len(feature.parts) for feature in features if feature.geometry is GeometryType.POLYGON
    )
    polygon_offsets.append(polygon_parts)
    return DrapedTile(
        origin=(float(origin[0]), float(origin[1]), float(origin[2])),
        xyz=np.ascontiguousarray(positions, dtype="<f4"),
        part_offsets=np.asarray(part_offsets, dtype="<i4"),
        polygon_offsets=np.asarray(polygon_offsets, dtype="<i4"),
        feature_offsets=np.asarray(feature_offsets, dtype="<i4"),
        draped=tuple(draped),
    )


@dataclass(frozen=True, eq=False)
class BakedMesh:
    """A baked `context.mesh` answer: its JSON body and its blobs. Its size is its blobs' bytes and its object
    summaries' memory, so the draped tiles' byte cap counts the meshes too (T-151, Part A and fix 2)."""

    body: dict[str, Any]
    blobs: dict[str, np.ndarray]

    @property
    def nbytes(self) -> int:
        summaries = len(self.body.get("objects", ()))
        return sum(int(array.nbytes) for array in self.blobs.values()) + OBJECT_SUMMARY_BYTES * summaries


@dataclass(frozen=True, eq=False)
class MeshRefusal:
    """A tile whose bake overran MESH_BAKE_DEADLINE_S, or whose frame is over MAX_FRAME_BYTES. It is cached
    under the context fingerprint, so a repeated request is refused without baking again; a new fingerprint
    clears it."""

    message: str


def mesh_bytes_estimate(features: Sequence[ContextFeature]) -> int:
    """An upper bound of the frame of `context.mesh` for these features, computed before anything is built."""
    vertices = sum(feature.vertex_count for feature in features)
    return MESH_BYTES_PER_VERTEX * vertices + MESH_BYTES_PER_FEATURE * len(features)


def drape_features(items: Sequence[ContextItem], stack: TerrainStack, base: BasePoint) -> list[DrapedFeature]:
    """The features with the bare-ground height under each vertex, base height where no terrain covers it."""
    if not items:
        return []
    xy = np.vstack([item.feature.coords for item in items])
    found, _source = stack.heights_and_source(xy[:, 0], xy[:, 1], bare_ground=True)
    heights = np.where(np.isfinite(found), found, base.height)
    draped: list[DrapedFeature] = []
    offset = 0
    for item in items:
        count = item.feature.vertex_count
        draped.append(DrapedFeature(item.id, item.source_id, item.feature, heights[offset : offset + count]))
        offset += count
    return draped


def mesh_context(
    stack: TerrainStack,
    base: BasePoint,
    tx: int,
    ty: int,
    alignments: Sequence[Alignment],
    settings: Mapping[str, ImportSettings],
    deadline: float | None = None,
) -> MeshContext:
    """What a mesh builder gets for tile (tx, ty): the stack, the base point, the tile's origin and bounds,
    and the monotonic time after which it stops (None for no limit)."""
    return MeshContext(
        stack=stack,
        base=base,
        origin=tile_origin(base, tx, ty),
        bounds=tile_bounds(0, tx, ty),
        alignments=tuple(alignments),
        settings=settings,
        deadline=deadline,
    )
