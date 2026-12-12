"""Base maps for the client (T-183, D18): a DXF source's lines, points and texts, prepared as tiles.

The payloads are the base-map records of `io/gis` (`coypu_model/basemap.py`). This module puts them on the
512 m tiles of the context grid (a primitive belongs to the tile of its first vertex), gives every vertex its
height (from the file, one flat value, or the bare-ground terrain beneath it), and lays the arrays out for
`basemap.get`: positions float32 in Godot axes relative to the tile's origin, RGBA8 colours, and a layer index
on every primitive, so the client hides a layer without another request.

Heights follow the source's `height_mode`, a display property read when the tiles are built and never baked
at import. The default is `drape` when every Z in the file is zero, with or without terrain, else `file`.
Draping densifies a segment longer than `DRAPE_STEP_M` first, so that a line follows the ground, and it
samples the bare-ground surface through the terrain stack (ADR 0009, decision 5). With no terrain yet, a
draped source lies flat at the Project Base Point's height and carries a warning. A vertex that no terrain
covers takes the same base height, with a warning, so that a file's zero Z never puts a line far below the
ground.

The build is whole-array numpy: every vertex of a kind goes through one height call and one coordinate
conversion, and the primitives are sorted by tile once. A tile's arrays are then slices of those arrays. The
module is pure apart from the terrain stack it samples.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field

import numpy as np

from coypu_io_mesh.terrain_tiles import tile_edge
from coypu_kernel.crs import BasePoint, points_to_godot
from coypu_kernel.terrain_surface import TerrainStack
from coypu_model.basemap import BaseMapLayer, BaseMapPoint, BaseMapPolyline, BaseMapText
from coypu_model.sources import ImportSettings
from coypu_server.context import tile_origin

DRAPE_STEP_M = 5.0  # a segment longer than this is cut before it is draped
DEFAULT_HEIGHT_MODE = "drape"
NO_TERRAIN_WARNING = (
    "No terrain yet: the base map lies flat at the base point's height until terrain is imported."
)
FILE_HEIGHT_MODE = "file"
RGBA_OPAQUE = 255
TILE_OFFSET = 1 << 31  # shifts a tile index to be non-negative in a sort code
TILE_SHIFT = 1 << 32


@dataclass(frozen=True, eq=False)
class TileArrays:
    """One tile's primitives. Line vertices are numbered within the tile; a segment names two of them."""

    tx: int
    ty: int
    origin: tuple[float, float, float]  # Godot axes relative to the base point; the tile's south-west corner
    line_xyz: np.ndarray  # float32 (v, 3), tile-local
    line_rgba: np.ndarray  # uint8 (v, 4)
    segments: np.ndarray  # int32 (s, 2), indices into line_xyz
    segment_layer: np.ndarray  # uint16 (s,), index into the source's layers
    point_xyz: np.ndarray  # float32 (p, 3)
    point_rgba: np.ndarray  # uint8 (p, 4)
    point_layer: np.ndarray  # uint16 (p,)
    text_xyz: np.ndarray  # float32 (t, 3), the anchor
    text_rgba: np.ndarray  # uint8 (t, 4)
    text_layer: np.ndarray  # uint16 (t,)
    text_height: np.ndarray  # float32 (t,), metres
    text_rotation: np.ndarray  # float32 (t,), degrees counter-clockwise from the east axis of the plan
    strings: tuple[str, ...]

    @property
    def nbytes(self) -> int:
        arrays = (
            self.line_xyz,
            self.line_rgba,
            self.segments,
            self.segment_layer,
            self.point_xyz,
            self.point_rgba,
            self.point_layer,
            self.text_xyz,
            self.text_rgba,
            self.text_layer,
            self.text_height,
            self.text_rotation,
        )
        return sum(int(a.nbytes) for a in arrays) + sum(len(s.encode("utf-8")) + 8 for s in self.strings)


@dataclass(frozen=True, eq=False)
class BaseMapTiles:
    """Every tile of one source, in index order, with the layers, the height mode and what was warned."""

    layers: tuple[BaseMapLayer, ...]
    tiles: dict[tuple[int, int], TileArrays]
    order: tuple[tuple[int, int], ...]
    height_mode: str
    warnings: tuple[str, ...] = ()
    layer_index: dict[str, int] = field(default_factory=dict)


def layer_table(payloads: Iterable[object]) -> tuple[BaseMapLayer, ...]:
    """The source's layers, sorted by name: the layer records the import kept."""
    return tuple(sorted((p for p in payloads if isinstance(p, BaseMapLayer)), key=lambda layer: layer.name))


def layer_counts(payloads: Iterable[object]) -> dict[str, int]:
    """How many primitives each layer holds (lines, points and texts)."""
    counts: dict[str, int] = {}
    for payload in payloads:
        if isinstance(payload, (BaseMapPolyline, BaseMapPoint, BaseMapText)):
            counts[payload.layer] = counts.get(payload.layer, 0) + 1
    return counts


def _all_height_zero(payloads: Sequence[object]) -> bool:
    for payload in payloads:
        if isinstance(payload, BaseMapPolyline):
            if np.any(payload.points[:, 2] != 0.0):
                return False
        elif isinstance(payload, BaseMapPoint):
            if payload.point[2] != 0.0:
                return False
        elif isinstance(payload, BaseMapText):
            if payload.anchor[2] != 0.0:
                return False
    return True


def resolve_height_mode(settings: ImportSettings, payloads: Sequence[object]) -> str:
    """The height mode of a source: the setting when given, else the default rule of the module docstring."""
    if settings.height_mode is not None:
        return settings.height_mode
    if _all_height_zero(payloads):
        return DEFAULT_HEIGHT_MODE
    return FILE_HEIGHT_MODE


def densify_all(
    vertices: np.ndarray, counts: np.ndarray, step: float = DRAPE_STEP_M
) -> tuple[np.ndarray, np.ndarray]:
    """Every polyline of `vertices` (its vertices in order, `counts[i]` of polyline i). A segment longer than
    `step` (in plan) is cut into equal pieces and its vertices are kept. Returns the points and each point's
    polyline."""
    ends = np.cumsum(counts) - 1
    is_end = np.zeros(len(vertices), dtype=bool)
    is_end[ends] = True
    seg_start = np.flatnonzero(~is_end)
    a = vertices[seg_start]
    b = vertices[seg_start + 1]
    length = np.hypot(b[:, 0] - a[:, 0], b[:, 1] - a[:, 1])
    pieces = np.maximum(1, np.ceil(length / step)).astype(np.int64)
    seg_of_piece = np.repeat(np.arange(len(seg_start)), pieces)
    first = np.cumsum(pieces) - pieces
    t = np.arange(int(pieces.sum())) - first[seg_of_piece]
    fraction = t / pieces[seg_of_piece]
    cut = a[seg_of_piece] + fraction[:, np.newaxis] * (b - a)[seg_of_piece]
    key_vertex = np.concatenate([seg_start[seg_of_piece], ends])
    key_piece = np.concatenate([t, np.zeros(len(ends), dtype=np.int64)])
    points = np.vstack([cut, vertices[ends]])
    order = np.lexsort((key_piece, key_vertex))
    owner = np.repeat(np.arange(len(counts)), counts)
    return points[order], owner[key_vertex[order]]


def _heights(xyz: np.ndarray, mode: str, flat: float, stack: TerrainStack | None) -> tuple[np.ndarray, int]:
    """The heights of the vertices `xyz` (n, 3) under `mode`, and how many were not covered by terrain.
    `flat` is the height of a flat vertex, and of a draped one that no terrain covers or with no terrain."""
    if mode == "flat" or (mode == "drape" and stack is None):
        out = xyz.copy()
        out[:, 2] = flat
        return out, 0
    if mode != "drape" or len(xyz) == 0:
        return xyz, 0
    ground, _source = stack.heights_and_source(xyz[:, 0], xyz[:, 1], bare_ground=True)
    covered = np.isfinite(ground)
    out = xyz.copy()
    out[covered, 2] = ground[covered]
    out[~covered, 2] = flat
    return out, int(np.count_nonzero(~covered))


def _tile_indices(xy: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    edge = tile_edge(0)
    return np.floor(xy[:, 0] / edge).astype(np.int64), np.floor(xy[:, 1] / edge).astype(np.int64)


def _groups(tx: np.ndarray, ty: np.ndarray) -> tuple[np.ndarray, list[tuple[int, int]], np.ndarray]:
    """The stable order that puts the items of one tile together, the tiles in that order, and where each
    tile's items start in the order (with the end of the last one as the final entry)."""
    if len(tx) == 0:
        return np.zeros(0, dtype=np.int64), [], np.zeros(1, dtype=np.int64)
    code = (tx + TILE_OFFSET) * TILE_SHIFT + (ty + TILE_OFFSET)
    order = np.argsort(code, kind="stable")
    sorted_code = code[order]
    starts = np.flatnonzero(np.concatenate([[True], sorted_code[1:] != sorted_code[:-1]]))
    keys = [(int(tx[order[s]]), int(ty[order[s]])) for s in starts]
    return order, keys, np.append(starts, len(order))


def _rgba(colours: np.ndarray) -> np.ndarray:
    return np.hstack([colours.astype(np.uint8), np.full((len(colours), 1), RGBA_OPAQUE, dtype=np.uint8)])


def _to_godot(xyz: np.ndarray, base: BasePoint) -> np.ndarray:
    return points_to_godot(np.asarray(xyz, dtype=np.float64), base, dtype=np.float64)


def _place_points(
    xyz: np.ndarray, base: BasePoint, origins: np.ndarray, order: np.ndarray, counts: np.ndarray
):
    godot = _to_godot(xyz, base)
    return (godot[order] - np.repeat(origins, counts, axis=0)).astype(np.float32)


def build_tiles(
    payloads: Sequence[object],
    settings: ImportSettings,
    stack: TerrainStack | None,
    base: BasePoint,
) -> BaseMapTiles:
    """The tiles of one base-map source. `stack` is the terrain the heights are draped on (None with no
    terrain); `payloads` are the source's records in their order."""
    mode = resolve_height_mode(settings, payloads)
    layers = layer_table(payloads)
    index = {layer.name: number for number, layer in enumerate(layers)}
    flat = settings.flat_height_m if mode == "flat" else base.height
    uncovered = 0
    lines = [p for p in payloads if isinstance(p, BaseMapPolyline) and len(p.points) >= 2]
    points = [p for p in payloads if isinstance(p, BaseMapPoint)]
    texts = [p for p in payloads if isinstance(p, BaseMapText)]

    # lines: every vertex in one array, densified and given heights, then sorted by tile of each line's start
    line_counts = np.array([len(p.points) for p in lines], dtype=np.int64)
    vertices = np.vstack([p.points for p in lines]) if lines else np.zeros((0, 3))
    if mode == "drape" and lines:
        vertices, owner = densify_all(vertices, line_counts)
    else:
        owner = np.repeat(np.arange(len(lines)), line_counts)
    vertices, missing = _heights(vertices, mode, flat, stack)
    uncovered += missing
    line_colour = np.array([p.colour for p in lines], dtype=np.int64).reshape(-1, 3)
    line_layer = np.array([index[p.layer] for p in lines], dtype=np.uint16)
    line_tx = np.zeros(len(lines), dtype=np.int64)
    line_ty = np.zeros(len(lines), dtype=np.int64)
    if lines:
        first = np.flatnonzero(np.concatenate([[True], owner[1:] != owner[:-1]]))
        line_tx, line_ty = _tile_indices(vertices[first, :2])
    order_v, line_keys, line_bounds = _groups(line_tx[owner], line_ty[owner])
    order_line_vertices = order_v
    godot_lines = _to_godot(vertices, base)
    tile_origins = np.array([tile_origin(base, tx, ty) for tx, ty in line_keys], dtype=np.float64).reshape(
        -1, 3
    )
    sizes = np.diff(line_bounds)
    line_local = (godot_lines[order_line_vertices] - np.repeat(tile_origins, sizes, axis=0)).astype(
        np.float32
    )
    owner_sorted = owner[order_line_vertices]
    line_rgba = _rgba(line_colour[owner_sorted]) if lines else np.zeros((0, 4), dtype=np.uint8)
    same = owner_sorted[:-1] == owner_sorted[1:] if len(owner_sorted) > 1 else np.zeros(0, dtype=bool)
    seg_first = np.flatnonzero(same)
    seg_layer = line_layer[owner_sorted[seg_first]] if len(seg_first) else np.zeros(0, dtype=np.uint16)
    seg_tile = np.searchsorted(line_bounds, seg_first, side="right") - 1
    seg_local = np.column_stack([seg_first, seg_first + 1]).astype(np.int64)
    seg_local = (seg_local - line_bounds[seg_tile][:, np.newaxis]).astype(np.int32)
    seg_bounds = np.searchsorted(seg_first, line_bounds)

    # points
    point_xyz = np.array([p.point for p in points], dtype=np.float64).reshape(-1, 3)
    point_xyz, missing = _heights(point_xyz, mode, flat, stack)
    uncovered += missing
    point_colour = np.array([p.colour for p in points], dtype=np.int64).reshape(-1, 3)
    point_layer = np.array([index[p.layer] for p in points], dtype=np.uint16)
    ptx, pty = _tile_indices(point_xyz[:, :2])
    order_p, point_keys, point_bounds = _groups(ptx, pty)
    point_origins = np.array([tile_origin(base, tx, ty) for tx, ty in point_keys], dtype=np.float64).reshape(
        -1, 3
    )
    point_local = _place_points(point_xyz, base, point_origins, order_p, np.diff(point_bounds))
    point_rgba = _rgba(point_colour[order_p]) if points else np.zeros((0, 4), dtype=np.uint8)
    point_layer_sorted = point_layer[order_p] if points else np.zeros(0, dtype=np.uint16)

    # texts
    text_anchor = np.array([t.anchor for t in texts], dtype=np.float64).reshape(-1, 3)
    text_anchor, missing = _heights(text_anchor, mode, flat, stack)
    uncovered += missing
    text_colour = np.array([t.colour for t in texts], dtype=np.int64).reshape(-1, 3)
    text_layer = np.array([index[t.layer] for t in texts], dtype=np.uint16)
    ttx, tty = _tile_indices(text_anchor[:, :2])
    order_t, text_keys, text_bounds = _groups(ttx, tty)
    text_origins = np.array([tile_origin(base, tx, ty) for tx, ty in text_keys], dtype=np.float64).reshape(
        -1, 3
    )
    text_local = _place_points(text_anchor, base, text_origins, order_t, np.diff(text_bounds))
    text_rgba = _rgba(text_colour[order_t]) if texts else np.zeros((0, 4), dtype=np.uint8)
    text_layer_sorted = text_layer[order_t] if texts else np.zeros(0, dtype=np.uint16)
    text_height = (
        np.array([t.height_m for t in texts], dtype=np.float32)[order_t] if texts else np.zeros(0, np.float32)
    )
    text_rotation = (
        np.array([t.rotation_deg for t in texts], dtype=np.float32)[order_t]
        if texts
        else np.zeros(0, np.float32)
    )
    text_strings = [texts[i].text for i in order_t]

    warnings: list[str] = []
    if mode == "drape" and stack is None:
        warnings.append(NO_TERRAIN_WARNING)
    if uncovered:
        warnings.append(f"{uncovered} vertices lie outside the terrain; they lie at the base point's height")

    tile_keys = sorted(set(line_keys) | set(point_keys) | set(text_keys), key=lambda k: (k[1], k[0]))
    line_index = {key: i for i, key in enumerate(line_keys)}
    point_index = {key: i for i, key in enumerate(point_keys)}
    text_index = {key: i for i, key in enumerate(text_keys)}
    tiles: dict[tuple[int, int], TileArrays] = {}
    for key in tile_keys:
        tx, ty = key
        origin = tile_origin(base, tx, ty)
        li = line_index.get(key)
        pi = point_index.get(key)
        ti = text_index.get(key)
        if li is not None:
            v0, v1 = int(line_bounds[li]), int(line_bounds[li + 1])
            s0, s1 = int(seg_bounds[li]), int(seg_bounds[li + 1])
            lxyz, lrgba = line_local[v0:v1], line_rgba[v0:v1]
            segs = seg_local[s0:s1]
            seg_lay = seg_layer[s0:s1]
        else:
            lxyz, lrgba = np.zeros((0, 3), np.float32), np.zeros((0, 4), np.uint8)
            segs, seg_lay = np.zeros((0, 2), np.int32), np.zeros(0, np.uint16)
        if pi is not None:
            p0, p1 = int(point_bounds[pi]), int(point_bounds[pi + 1])
            pxyz, prgba, play = point_local[p0:p1], point_rgba[p0:p1], point_layer_sorted[p0:p1]
        else:
            pxyz, prgba, play = (
                np.zeros((0, 3), np.float32),
                np.zeros((0, 4), np.uint8),
                np.zeros(0, np.uint16),
            )
        if ti is not None:
            t0, t1 = int(text_bounds[ti]), int(text_bounds[ti + 1])
            txyz, trgba, tlay = text_local[t0:t1], text_rgba[t0:t1], text_layer_sorted[t0:t1]
            theight, trot = text_height[t0:t1], text_rotation[t0:t1]
            strings = tuple(text_strings[t0:t1])
        else:
            txyz, trgba, tlay = (
                np.zeros((0, 3), np.float32),
                np.zeros((0, 4), np.uint8),
                np.zeros(0, np.uint16),
            )
            theight, trot, strings = np.zeros(0, np.float32), np.zeros(0, np.float32), ()
        tiles[key] = TileArrays(
            tx=tx,
            ty=ty,
            origin=origin,
            line_xyz=np.ascontiguousarray(lxyz),
            line_rgba=np.ascontiguousarray(lrgba),
            segments=np.ascontiguousarray(segs, dtype=np.int32),
            segment_layer=np.ascontiguousarray(seg_lay, dtype=np.uint16),
            point_xyz=np.ascontiguousarray(pxyz, dtype=np.float32),
            point_rgba=np.ascontiguousarray(prgba),
            point_layer=np.ascontiguousarray(play, dtype=np.uint16),
            text_xyz=np.ascontiguousarray(txyz, dtype=np.float32),
            text_rgba=np.ascontiguousarray(trgba),
            text_layer=np.ascontiguousarray(tlay, dtype=np.uint16),
            text_height=np.ascontiguousarray(theight, dtype=np.float32),
            text_rotation=np.ascontiguousarray(trot, dtype=np.float32),
            strings=strings,
        )
    return BaseMapTiles(
        layers=layers,
        tiles=tiles,
        order=tuple(tile_keys),
        height_mode=mode,
        warnings=tuple(warnings),
        layer_index=index,
    )


BASEMAP_MIN_PAGE_BYTES = 64 * 1024  # the smallest page a client may ask for
BASEMAP_TILE_SLACK = 128  # bytes allowed for one tile's header entry (its numbers), beyond its arrays


def select_page(
    order: Sequence[tuple[int, int]], costs: dict[tuple[int, int], int], offset: int, budget: int
) -> tuple[list[tuple[int, int]], int | None]:
    """The tiles of one page: from `offset` in the tile order, as many whole tiles as fit in `budget` bytes.
    The first tile of a page is always taken, so a tile larger than the budget is returned alone. Returns the
    keys and the next offset, None at the end."""
    page: list[tuple[int, int]] = []
    used = 0
    index = offset
    while index < len(order):
        key = order[index]
        size = costs[key]
        if page and used + size > budget:
            break
        page.append(key)
        used += size
        index += 1
    return page, (index if index < len(order) else None)
