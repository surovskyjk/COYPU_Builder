"""Cutting a photogrammetric mesh into display tiles with coarse levels (T-319).

The tiles are a quadtree in plan. A triangle belongs to the square its middle lies in, so the finest tiles
together are the mesh, each triangle once and unchanged. A tile above others shows the same place with fewer
triangles: the vertices within one cell of a cubic grid become one vertex of the mesh, and what is left
without an area goes. The cells are powers of two of a metre from one origin, so a vertex moves by at most the
cell's diagonal, the tile's `step`, however many levels are above it. That is also the widest gap between
tiles of two levels.

A tile is drawn instead of those below it, never with them.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from coypu_io_gis.realitymesh.atlas import Pictures, charts_of, compose, encoded
from coypu_io_gis.realitymesh.raw import RawMesh

TILE_TRIANGLES = 60_000
FINEST_PX = 2048
COARSE_PX = 1024
CELLS_ACROSS = 512  # the first try of a coarse tile's grid
DEPTH = 15
MAX_SPAN_M = 50_000.0
VERTEX_BYTES, TRIANGLE_BYTES = 32, 12
TILE = np.dtype(
    [
        ("mesh_offset", "<u8"),
        ("picture_offset", "<u8"),
        ("origin", "<f8", (3,)),  # E, N, H in the project's coordinates
        ("low", "<f4", (3,)),  # from the origin: the bounds of the tile and of those below it
        ("high", "<f4", (3,)),
        ("vertices", "<u4"),
        ("triangles", "<u4"),
        ("picture_bytes", "<u4"),
        ("width", "<u2"),
        ("height", "<u2"),
        ("parent", "<i4"),  # a row before this one, or -1
        ("step", "<f4"),  # how far a vertex may have moved, in metres; 0 for a tile of the mesh itself
    ]
)


@dataclass(eq=False)
class _Part:
    """Triangles with their own vertices, as one tile holds them. Vertices that differ in their picture
    coordinates only have one `place`."""

    points: np.ndarray  # f8 (n, 3) from the mesh's origin
    uvs: np.ndarray  # f4 (n, 2) in the source's pictures
    charts: np.ndarray  # i8 (n,)
    places: np.ndarray  # i8 (n,)
    triangles: np.ndarray  # i8 (t, 3)
    looks: np.ndarray  # i8, the look of each chart
    cell: float  # the grid its vertices were merged on, 0 for the mesh itself


@dataclass(frozen=True)
class Summary:
    """What a build found."""

    origin: tuple[float, float, float]
    low: np.ndarray
    high: np.ndarray
    triangles: int
    sizes: np.ndarray  # i4 (k, 2), the pictures' widths and heights


def _numbered(values: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    found, inverse = np.unique(values, return_inverse=True)
    return found, inverse.reshape(-1)


def _finest(points, uvs, triangles, uv_triangles, materials) -> _Part:
    """The part of some triangles of the mesh, unchanged."""
    corners = triangles.reshape(-1)
    place_ids, places = _numbered(corners)
    uv_corners = uv_triangles.reshape(-1)
    with_uv = uv_corners >= 0
    values = np.zeros((len(corners), 2), dtype=np.float32)
    values[with_uv] = uvs[uv_corners[with_uv]]
    # by value, not by number: some programs write the same coordinates again for each triangle
    bits = np.ascontiguousarray(values).view("<u4").reshape(-1, 2).astype(np.uint64)
    _bits, uv_ids = _numbered((bits[:, 0] << np.uint64(32)) | bits[:, 1])
    looks, look_ids = _numbered(np.repeat(materials, 3))
    _pairs, spots = _numbered(look_ids * (int(uv_ids.max()) + 1) + uv_ids)
    keys = places.astype(np.int64) * (int(spots.max()) + 1) + spots
    _keys, first, inverse = np.unique(keys, return_index=True, return_inverse=True)
    spot_charts = charts_of(spots.reshape(-1, 3), int(spots.max()) + 1)
    chart_looks = np.zeros(int(spot_charts.max()) + 1, dtype=np.int64)
    chart_looks[spot_charts[spots]] = looks[look_ids]
    return _Part(
        points[place_ids[places[first]]],
        values[first],
        spot_charts[spots[first]],
        places[first],
        inverse.reshape(-1, 3),
        chart_looks,
        0.0,
    )


def _joined(parts: Sequence[_Part]) -> _Part:
    vertices = np.cumsum([0, *(len(part.points) for part in parts)])
    charts = np.cumsum([0, *(len(part.looks) for part in parts)])
    places = np.cumsum([0, *(int(part.places.max()) + 1 for part in parts)])
    return _Part(
        np.concatenate([part.points for part in parts]),
        np.concatenate([part.uvs for part in parts]),
        np.concatenate([part.charts + at for part, at in zip(parts, charts, strict=False)]),
        np.concatenate([part.places + at for part, at in zip(parts, places, strict=False)]),
        np.concatenate([part.triangles + at for part, at in zip(parts, vertices, strict=False)]),
        np.concatenate([part.looks for part in parts]),
        max(part.cell for part in parts),
    )


def _nearest(groups: np.ndarray, distances: np.ndarray) -> np.ndarray:
    """The row of each group, 0 to its largest, with the least distance."""
    order = np.lexsort((distances, groups))
    first = np.ones(len(order), dtype=bool)
    first[1:] = groups[order][1:] != groups[order][:-1]
    return order[first]


def _merged(part: _Part, cell: float) -> _Part:
    """`part` with the vertices of each cell of the grid as one: the vertex nearest to their middle. Each
    chart keeps the picture coordinates of its own vertex nearest to that one."""
    cells = np.floor(part.points / cell).astype(np.int64)
    cells -= cells.min(axis=0)
    spans = cells.max(axis=0) + 1
    _ids, group = _numbered((cells[:, 0] * spans[1] + cells[:, 1]) * spans[2] + cells[:, 2])
    counts = np.bincount(group)
    middle = (
        np.column_stack([np.bincount(group, part.points[:, axis]) for axis in range(3)]) / counts[:, None]
    )
    chosen = part.points[_nearest(group, ((part.points - middle[group]) ** 2).sum(axis=1))]
    away = ((part.points - chosen[group]) ** 2).sum(axis=1)
    _keys, vertex = _numbered(group * len(part.looks) + part.charts)
    kept = _nearest(vertex, away)
    corner_groups = group[part.triangles]
    a, b, c = corner_groups.T
    alive = (a != b) & (b != c) & (a != c)
    triangles = vertex[part.triangles[alive]]
    # two triangles on the same three cells show the same place: one is enough
    ordered = np.sort(corner_groups[alive], axis=1)
    count = len(counts)
    _seen, first = np.unique(
        (ordered[:, 0] * count + ordered[:, 1]) * count + ordered[:, 2], return_index=True
    )
    first.sort()
    return _compact(
        _Part(chosen[group[kept]], part.uvs[kept], part.charts[kept], group[kept], triangles[first],
              part.looks, cell)
    )  # fmt: skip


def _compact(part: _Part) -> _Part:
    """`part` without the vertices and the charts that no triangle uses."""
    used, triangles = _numbered(part.triangles)
    if not len(used):
        return part
    chart_ids, charts = _numbered(part.charts[used])
    _places, places = _numbered(part.places[used])
    return _Part(
        part.points[used], part.uvs[used], charts, places, triangles.reshape(-1, 3), part.looks[chart_ids],
        part.cell,
    )  # fmt: skip


def _coarser(parts: Sequence[_Part]) -> _Part:
    """One part for all of `parts`, with at most `TILE_TRIANGLES`."""
    whole = _joined(parts)
    extent = float((whole.points.max(axis=0) - whole.points.min(axis=0)).max())
    cell = max(2.0 * whole.cell, 2.0 ** math.floor(math.log2(max(extent, 0.01) / CELLS_ACROSS)))
    best = whole
    while True:
        found = _merged(whole, cell)
        if not len(found.triangles):  # scraps smaller than a cell: the last grid that left something
            return _thinned(best)
        if len(found.triangles) <= TILE_TRIANGLES:
            return found
        best, cell = found, 2.0 * cell


def _thinned(part: _Part) -> _Part:
    if len(part.triangles) <= TILE_TRIANGLES:
        return part
    sides = part.points[part.triangles]
    areas = np.linalg.norm(np.cross(sides[:, 1] - sides[:, 0], sides[:, 2] - sides[:, 0]), axis=1)
    kept = np.sort(np.argsort(-areas, kind="stable")[:TILE_TRIANGLES])
    return _compact(
        _Part(part.points, part.uvs, part.charts, part.places, part.triangles[kept], part.looks, part.cell)
    )


def _normals(part: _Part) -> np.ndarray:
    """The normal of each place, the mean of its triangles' by their area."""
    corners = part.points[part.triangles]
    faces = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
    places = part.places[part.triangles].reshape(-1)
    each = np.repeat(faces, 3, axis=0)
    summed = np.column_stack([np.bincount(places, each[:, axis]) for axis in range(3)])
    lengths = np.linalg.norm(summed, axis=1)
    unit = np.where(lengths[:, None] > 0.0, summed / np.maximum(lengths, 1e-300)[:, None], (0.0, 0.0, 1.0))
    return unit[part.places].astype("<f4")


# --- the tree -----------------------------------------------------------------------------------------------


def _spread(values: np.ndarray) -> np.ndarray:
    """The bits of 16-bit numbers with a gap between each two."""
    found = values.astype(np.uint32)
    for shift, mask in ((8, 0x00FF00FF), (4, 0x0F0F0F0F), (2, 0x33333333), (1, 0x55555555)):
        found = (found | (found << np.uint32(shift))) & np.uint32(mask)
    return found


def _squares(mesh: RawMesh, points: np.ndarray, side: float) -> np.ndarray:
    """The square of the finest level each triangle's middle lies in, in the order of the quadtree."""
    found = np.zeros(len(mesh.triangles), dtype=np.uint32)
    for start in range(0, len(found), 1_000_000):
        part = slice(start, start + 1_000_000)
        middle = points[mesh.triangles[part], :2].mean(axis=1)
        cells = np.clip((middle / side * 2**DEPTH).astype(np.int64), 0, 2**DEPTH - 1)
        found[part] = _spread(cells[:, 0]) | (_spread(cells[:, 1]) << np.uint32(1))
    return found


class _Writer:
    def __init__(self, folder: Path, looks, pictures: Pictures, origin: np.ndarray, done) -> None:
        self._mesh = (folder / "mesh.bin").open("wb")
        self._pictures_file = (folder / "pictures.bin").open("wb")
        self._looks = looks
        self._pictures = pictures
        self._origin = origin
        self._done = done
        self.rows: list[tuple] = []

    def close(self) -> None:
        self._mesh.close()
        self._pictures_file.close()

    def add(self, part: _Part, below: Sequence[int], low: np.ndarray, high: np.ndarray) -> int:
        """Writes one tile, and returns its number. `low` and `high` hold the tiles below it."""
        low = np.minimum(low, part.points.min(axis=0))
        high = np.maximum(high, part.points.max(axis=0))
        middle = np.round((low + high) * 0.5, 1)
        limit = COARSE_PX if below else FINEST_PX
        made = compose(part.uvs, part.charts, part.looks, self._looks, self._pictures, limit)
        picture = encoded(made.pixels)
        at = self._mesh.tell(), self._pictures_file.tell()
        for block in ((part.points - middle).astype("<f4"), _normals(part), made.uvs.astype("<f4"),
                      part.triangles.astype("<i4")):  # fmt: skip
            self._mesh.write(block.tobytes())
        self._pictures_file.write(picture)
        number = len(self.rows)
        for child in below:
            self.rows[child][-2] = number
        height, width = made.pixels.shape[:2]
        self.rows.append(
            [*at, self._origin + middle, low - middle, high - middle, len(part.points), len(part.triangles),
             len(picture), width, height, -1, math.sqrt(3.0) * part.cell]
        )  # fmt: skip
        self._done(len(part.triangles))
        return number

    def table(self) -> np.ndarray:
        """The rows from the top down: a tile's parent is before it."""
        count = len(self.rows)
        table = np.zeros(count, dtype=TILE)
        for number, row in enumerate(self.rows):
            table[count - 1 - number] = tuple(row)
        parents = table["parent"]
        table["parent"] = np.where(parents >= 0, count - 1 - parents, -1)
        return table


def write_tiles(
    folder: Path,
    mesh: RawMesh,
    points: np.ndarray,
    pictures: Pictures,
    done: Callable[[int], None],
) -> tuple[Summary, np.ndarray]:
    """Writes the tiles of `mesh`, whose vertices are `points` in the project's coordinates, to `folder`.
    `done` is called with the triangles of each tile. The mesh's arrays are given up as they are used."""
    used = np.zeros(len(points), dtype=bool)
    used[mesh.triangles.reshape(-1)] = True
    low, high = points[used].min(axis=0), points[used].max(axis=0)
    del used
    origin = np.floor(low)
    points = points - origin
    side = max(float((high - origin)[:2].max()), 1e-3) * (1.0 + 1e-9)
    squares = _squares(mesh, points, side)
    order = np.argsort(squares, kind="stable").astype(np.int32)
    squares = squares[order]
    mesh.triangles = mesh.triangles[order]
    mesh.uv_triangles = mesh.uv_triangles[order]
    mesh.materials = mesh.materials[order]
    del order
    count = len(mesh.triangles)
    writer = _Writer(folder, mesh.looks, pictures, origin, done)

    def finest(first: int, last: int) -> tuple[_Part, int, np.ndarray, np.ndarray]:
        part = _finest(points, mesh.uvs, mesh.triangles[first:last], mesh.uv_triangles[first:last],
                       mesh.materials[first:last])  # fmt: skip
        ends = part.points.min(axis=0), part.points.max(axis=0)
        return part, writer.add(part, (), *ends), *ends

    def above(found: list) -> tuple[_Part, int, np.ndarray, np.ndarray]:
        if len(found) == 1:
            return found[0]
        part = _coarser([part for part, _number, _low, _high in found])
        ends = (
            np.min([low for _part, _number, low, _high in found], axis=0),
            np.max([high for _part, _number, _low, high in found], axis=0),
        )
        return part, writer.add(part, [number for _part, number, _low, _high in found], *ends), *ends

    def node(first: int, last: int, depth: int):
        if last - first <= TILE_TRIANGLES:
            return finest(first, last)
        if depth == DEPTH:  # one spot in plan: a tower, or everything on one point
            _by_height(mesh, points, first, last)
            ends = range(first, last, TILE_TRIANGLES)
            return above([finest(start, min(last, start + TILE_TRIANGLES)) for start in ends])
        shift = np.uint32(2 * (DEPTH - depth - 1))
        quarter = (squares[first:last] >> shift) & np.uint32(3)
        cuts = first + np.searchsorted(quarter, np.arange(1, 4, dtype=np.uint32))
        bounds = [first, *cuts.tolist(), last]
        return above([node(a, b, depth + 1) for a, b in zip(bounds, bounds[1:], strict=False) if b > a])

    try:
        node(0, count, 0)
    finally:
        writer.close()
    summary = Summary(tuple(origin.tolist()), low, high, count, pictures.sizes)  # type: ignore[arg-type]
    return summary, writer.table()


def _by_height(mesh: RawMesh, points: np.ndarray, first: int, last: int) -> None:
    heights = points[mesh.triangles[first:last], 2].mean(axis=1)
    order = first + np.argsort(heights, kind="stable")
    for rows in (mesh.triangles, mesh.uv_triangles, mesh.materials):
        rows[first:last] = rows[order]
