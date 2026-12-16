"""Terrain contours by marching squares (ADR 0023 §4; T-216 A, contract A6).

The terrain's heights are sampled on a grid whose nodes sit at absolute multiples of the step, so two boxes
over the same terrain share their nodes, their edge vertices and their contour keys. A contour is a polyline
or a closed loop at a level that is a multiple of the interval. Its vertices lie on the grid edges where the
level crosses them, interpolated linearly from the edge's west or south node to the other, so on a plane
every vertex has the plane's height (the level) within rounding.

A contour's key is the grid edge of its first vertex, and its direction is canonical (the walk starts at the
smaller end), so a contour inside two boxes has the same key and the same vertices in both.

Pure numpy. The heights are a callable `(E, N) -> H` over arrays, NaN where there is no ground.
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from coypu_design.message_keys import MESSAGES
from coypu_kernel.messages import keyed

Heights = Callable[[np.ndarray, np.ndarray], np.ndarray]
EdgeId = tuple[int, int, int]
"""A grid edge: (0, i, j) runs east from node (i, j) to (i + 1, j); (1, i, j) north to (i, j + 1)."""
Box = tuple[float, float, float, float]
"""A model box (E0, N0, E1, N1) in metres."""


@dataclass(frozen=True, eq=False)
class Contour:
    """A contour at `level`: its vertices (n, 3) in (E, N, H), whether it is a closed loop, and the key that
    names it across boxes (the grid edge of its first vertex)."""

    level: float
    points: np.ndarray
    closed: bool
    key: EdgeId


def _edge_vertex(
    edge: EdgeId,
    level: float,
    values: np.ndarray,
    e_nodes: np.ndarray,
    n_nodes: np.ndarray,
    origin: tuple[int, int],
) -> np.ndarray:
    kind, i, j = edge
    a_i, a_j = i - origin[0], j - origin[1]
    if kind == 0:
        h0, h1 = values[a_j, a_i], values[a_j, a_i + 1]
        t = (level - h0) / (h1 - h0)
        e = e_nodes[a_i] + t * (e_nodes[a_i + 1] - e_nodes[a_i])
        n = n_nodes[a_j]
    else:
        h0, h1 = values[a_j, a_i], values[a_j + 1, a_i]
        t = (level - h0) / (h1 - h0)
        e = e_nodes[a_i]
        n = n_nodes[a_j] + t * (n_nodes[a_j + 1] - n_nodes[a_j])
    return np.array([e, n, level], dtype=np.float64)


EDGE_KIND = np.array([0, 1, 0, 1], dtype=np.int64)
"""The kind of each cell edge by its index: 0 south (ab), 1 east (bc), 2 north (cd), 3 west (da)."""
EDGE_DI = np.array([0, 1, 0, 0], dtype=np.int64)
EDGE_DJ = np.array([0, 0, 1, 0], dtype=np.int64)
CORNER_EDGES = np.array([[0, 3], [0, 1], [1, 2], [2, 3]], dtype=np.int64)
"""The two edges through each corner a, b, c, d (the edges of corner k are CORNER_EDGES[k])."""


def _grid_segments(level: float, values: np.ndarray, origin: tuple[int, int]) -> list[tuple[EdgeId, EdgeId]]:
    """The contour segments of every cell at `level`, in cell order (rows of cells from the south, each row
    from the west; within a cell the segments in corner order), as one numpy pass over the grid. Corners of a
    cell:
    a south-west, b south-east, c north-east, d north-west. A cell with a non-finite corner has none. A saddle
    (two opposite corners above) is resolved by the mean of the four corners."""
    i0, j0 = origin
    corners = np.stack([values[:-1, :-1], values[:-1, 1:], values[1:, 1:], values[1:, :-1]])
    rows, cols = corners.shape[1], corners.shape[2]
    if rows == 0 or cols == 0:
        return []
    with np.errstate(invalid="ignore"):
        finite = np.isfinite(corners).all(axis=0)
        above = corners > level
        crossing = above != np.roll(above, -1, axis=0)
        count = crossing.sum(axis=0)
        centre = ((((corners[0] + corners[1]) + corners[2]) + corners[3]) / 4.0) > level
    rank = np.cumsum(crossing, axis=0)
    two = finite & (count == 2)
    four = finite & (count == 4)
    first_pair = np.argmax(crossing, axis=0)
    second_pair = np.argmax(crossing & (rank == 2), axis=0)
    away = above != centre
    away_rank = np.cumsum(away & four, axis=0)
    first_name = np.argmax(away & four, axis=0)
    second_name = np.argmax((away & four) & (away_rank == 2), axis=0)
    valid = np.stack([two | four, four])
    edge_p = np.stack(
        [
            np.where(four, CORNER_EDGES[first_name, 0], first_pair),
            CORNER_EDGES[second_name, 0],
        ]
    )
    edge_q = np.stack(
        [
            np.where(four, CORNER_EDGES[first_name, 1], second_pair),
            CORNER_EDGES[second_name, 1],
        ]
    )
    cell = np.arange(rows * cols, dtype=np.int64).reshape(rows, cols)
    slot = np.broadcast_to(np.arange(2, dtype=np.int64)[:, None, None], valid.shape)
    keys = (cell[None] * 2 + slot)[valid]
    order = np.argsort(keys, kind="stable")
    keys = keys[order]
    p = edge_p[valid][order]
    q = edge_q[valid][order]
    cells = keys // 2
    r, c = cells // cols, cells % cols

    def edges(code: np.ndarray) -> list[EdgeId]:
        kinds = EDGE_KIND[code].tolist()
        ii = (i0 + c + EDGE_DI[code]).tolist()
        jj = (j0 + r + EDGE_DJ[code]).tolist()
        return list(zip(kinds, ii, jj, strict=True))

    return list(zip(edges(p), edges(q), strict=True))


def _chains(segments: list[tuple[EdgeId, EdgeId]]) -> list[tuple[list[EdgeId], bool]]:
    """The segments joined into polylines and closed loops, each with a canonical direction."""
    adjacent: dict[EdgeId, list[int]] = defaultdict(list)
    for index, (p, q) in enumerate(segments):
        adjacent[p].append(index)
        adjacent[q].append(index)
    used = [False] * len(segments)

    def walk(start: EdgeId) -> list[EdgeId]:
        path = [start]
        node = start
        while True:
            step = next((index for index in adjacent[node] if not used[index]), None)
            if step is None:
                return path
            used[step] = True
            p, q = segments[step]
            node = q if p == node else p
            path.append(node)

    chains: list[tuple[list[EdgeId], bool]] = []
    for node in sorted(node for node, items in adjacent.items() if len(items) == 1):
        if not used[adjacent[node][0]]:
            chains.append((walk(node), False))
    for index in range(len(segments)):
        if not used[index]:
            start = min(segments[index])
            path = walk(start)
            chains.append((path, len(path) > 2 and path[-1] == start))
    return chains


def grid_nodes(box: Box, step_m: float) -> tuple[int, int, int, int]:
    """The absolute node range (i0, j0, i1, j1) of the grid over `box` at `step_m`: nodes at multiples of the
    step, covering the box."""
    e0, n0, e1, n1 = (float(value) for value in box)
    return (
        int(math.floor(e0 / step_m)),
        int(math.floor(n0 / step_m)),
        int(math.ceil(e1 / step_m)),
        int(math.ceil(n1 / step_m)),
    )


def node_count(box: Box, step_m: float) -> int:
    """The grid nodes `contours` samples over `box` at `step_m`: the count the composer checks."""
    i0, j0, i1, j1 = grid_nodes(box, step_m)
    return max(i1 - i0 + 1, 0) * max(j1 - j0 + 1, 0)


def contours(heights: Heights, box: Box, interval_m: float, step_m: float) -> tuple[Contour, ...]:
    """The contours of `heights` over `box` at every multiple of `interval_m` inside the heights' range, on a
    grid of `step_m` anchored at the origin of the project CRS. The result is ordered by level, then key."""
    if not (interval_m > 0.0 and step_m > 0.0):
        raise keyed(MESSAGES, "contours.step_not_positive", interval=interval_m, step=step_m)
    i0, j0, i1, j1 = grid_nodes(box, step_m)
    if i1 <= i0 or j1 <= j0:
        return ()
    e_nodes = np.arange(i0, i1 + 1, dtype=np.float64) * step_m
    n_nodes = np.arange(j0, j1 + 1, dtype=np.float64) * step_m
    grid_e, grid_n = np.meshgrid(e_nodes, n_nodes)
    values = np.asarray(heights(grid_e.ravel(), grid_n.ravel()), dtype=np.float64).reshape(grid_e.shape)
    finite = values[np.isfinite(values)]
    if finite.size == 0:
        return ()
    origin = (i0, j0)
    out: list[Contour] = []
    first = math.ceil(float(finite.min()) / interval_m)
    last = math.floor(float(finite.max()) / interval_m)
    for k in range(first, last + 1):
        level = k * interval_m
        for path, closed in _chains(_grid_segments(level, values, origin)):
            points = np.array(
                [_edge_vertex(edge, level, values, e_nodes, n_nodes, origin) for edge in path],
                dtype=np.float64,
            )
            out.append(Contour(level=level, points=points, closed=closed, key=path[0]))
    out.sort(key=lambda contour: (contour.level, contour.key))
    return tuple(out)
