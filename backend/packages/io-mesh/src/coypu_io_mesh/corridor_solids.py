"""Closed solids of a corridor, per track piece: the section areas (courses) and the cut and fill bodies
(T-224 A, contract 3, ADR 0024 §6).

Both are lofts between consecutive swept sections of one region. A loft pairs the rings of two consecutive
sections and joins each pair with quads; a chain of paired rings is closed at its two ends by caps.

- **Courses.** An area's points are fixed by their codes, so its ring at every section has the same points in
  the same order, and consecutive sections pair index for index.
- **Earthworks.** A cut or fill lobe is the closed region between the ground and the engine's earthwork datum,
  on the side where the ground lies above it (cut) or below it (fill). Each lobe keeps its own points, reduced
  by `simplify_ring` within a relative area of 1e-8, corners kept. A strip between two rings zips their chains
  by parameter (`_zipper`), so the rings need no equal counts. Two lobes pair when their lateral ranges
  overlap. A lobe without a partner is capped at its own section.

A piece `[lo, hi]` gets its end rings by linear interpolation between the two sections that bracket `lo` or
`hi`, so the body is closed at both ends of the piece. When a bracket has no section on the far side (a
structure, or the end of the region), the body ends at its last section inside the piece, with a cap. Every
ring is counter-clockwise in its own plane (offset across, height up), the start cap of a chain is wound
against its own triangulation and the end cap with it, so each side edge is shared by two triangles of
opposite direction. A body is turned, if need be, so its signed volume is positive: outward.

The world stage is float64 project coordinates (E, N, H), like the rail and ballast stage
(`coypu_io_mesh.track`).
"""

from __future__ import annotations

import math
from bisect import bisect_left, bisect_right
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Final

import numpy as np

from coypu_design.earthworks import FLAG_NO_GROUND, FLAG_STRUCTURE
from coypu_design.message_keys import MESSAGES
from coypu_design.sections.evaluate import CrossSection, earthwork_surface, surface_at
from coypu_kernel.messages import keyed

LOBE_AREA_RELATIVE: Final = 1e-8
"""The area a ring may lose to the reduction of its points, relative to its own area (ADR 0027 §3)."""
_EPS: Final = 1e-12
_FLAT_SINE: Final = 1e-9
_SAME_STATION_M: Final = 1e-9


@dataclass(frozen=True, eq=False)
class Ring:
    """A closed ring of one section in the world: `world` (n, 3) float64 E, N, H, counter-clockwise in the
    section's plane; `outline` (n, 2) the same points in the plane; `lo` and `hi` its lateral range (offset
    across the track). `tris` (m, 3) is the triangulation of the outline, made on first use: only the ends
    of a chain need it, so the interior rings of a long piece are never triangulated.
    """

    world: np.ndarray
    lo: float
    hi: float
    outline: np.ndarray
    _memo: list[np.ndarray] = field(default_factory=list, repr=False, compare=False)
    _chain_memo: list = field(default_factory=list, repr=False, compare=False)

    @property
    def tris(self) -> np.ndarray:
        if not self._memo:
            self._memo.append(ear_clip(self.outline))
        return self._memo[0]

    @property
    def chains(self) -> tuple[tuple[np.ndarray, np.ndarray], tuple[np.ndarray, np.ndarray]]:
        """The lower and the upper chain of the ring (`_ring_chains`), made on first use."""
        if not self._chain_memo:
            self._chain_memo.append(_ring_chains(self.outline))
        return self._chain_memo[0]


@dataclass(frozen=True, eq=False)
class Solid:
    """A closed body: `vertices` (n, 3) float64 E, N, H and `triangles` (m, 3) int32, outward."""

    vertices: np.ndarray
    triangles: np.ndarray

    def volume(self) -> float:
        """The signed volume by the divergence theorem: positive for an outward body."""
        if len(self.triangles) == 0:
            return 0.0
        a = self.vertices[self.triangles[:, 0]]
        b = self.vertices[self.triangles[:, 1]]
        c = self.vertices[self.triangles[:, 2]]
        return float(np.sum(np.einsum("ij,ij->i", a, np.cross(b, c))) / 6.0)


# --- planar helpers
# ------------------------------------------------------------------------------------------


def signed_area(xy: np.ndarray) -> float:
    """The shoelace area of a closed polygon (n, 2): positive when counter-clockwise."""
    x, y = xy[:, 0], xy[:, 1]
    return 0.5 * float(np.dot(x, np.roll(y, -1)) - np.dot(np.roll(x, -1), y))


def ear_clip(xy: np.ndarray) -> np.ndarray:
    """A triangulation (n - 2, 3) of the simple polygon `xy` (n, 2), by ear clipping, counter-clockwise.

    A vertex whose corner is flat (its sine is at most `_FLAT_SINE`) is clipped first as a zero-area triangle,
    so every edge of the polygon is in the triangulation, and no ear is blocked by points on its own edges.
    When no ear is left, the flattest corner is clipped, so the result always has n - 2 triangles: the area
    left in such a sliver is tiny, and the body stays closed.
    """
    n = len(xy)
    if n < 3:
        return np.zeros((0, 3), dtype=np.int64)
    pts = np.asarray(xy, dtype=np.float64)
    order = np.arange(n) if signed_area(pts) > 0.0 else np.arange(n)[::-1]
    tris: list[tuple[int, int, int]] = []
    while len(order) > 3:
        m = len(order)
        here = pts[order]
        before = np.roll(here, 1, axis=0)
        after = np.roll(here, -1, axis=0)
        turn = (here[:, 0] - before[:, 0]) * (after[:, 1] - before[:, 1]) - (here[:, 1] - before[:, 1]) * (
            after[:, 0] - before[:, 0]
        )
        span = np.hypot(here[:, 0] - before[:, 0], here[:, 1] - before[:, 1]) * np.hypot(
            after[:, 0] - here[:, 0], after[:, 1] - here[:, 1]
        )
        flat = np.flatnonzero(np.abs(turn) <= _FLAT_SINE * span)
        if flat.size:
            k = int(flat[0])
            tris.append((int(order[(k - 1) % m]), int(order[k]), int(order[(k + 1) % m])))
            order = np.delete(order, k)
            continue
        clipped = False
        for k in np.flatnonzero(turn > _EPS):
            a, b, c = before[k], here[k], after[k]
            others = np.ones(m, dtype=bool)
            others[[(k - 1) % m, k, (k + 1) % m]] = False
            if not _inside_any(here[others], a, b, c):
                tris.append((int(order[(k - 1) % m]), int(order[k]), int(order[(k + 1) % m])))
                order = np.delete(order, k)
                clipped = True
                break
        if not clipped:
            k = int(np.argmin(np.abs(turn) / np.maximum(span, _EPS)))
            tris.append((int(order[(k - 1) % m]), int(order[k]), int(order[(k + 1) % m])))
            order = np.delete(order, k)
    if len(order) == 3:
        tris.append((int(order[0]), int(order[1]), int(order[2])))
    return np.array(tris, dtype=np.int64).reshape(-1, 3)


def _inside_any(points: np.ndarray, a: np.ndarray, b: np.ndarray, c: np.ndarray) -> bool:
    """Whether any of `points` (n, 2) lies in the closed triangle `a`, `b`, `c` (counter-clockwise)."""
    if len(points) == 0:
        return False
    d1 = (b[0] - a[0]) * (points[:, 1] - a[1]) - (b[1] - a[1]) * (points[:, 0] - a[0])
    d2 = (c[0] - b[0]) * (points[:, 1] - b[1]) - (c[1] - b[1]) * (points[:, 0] - b[0])
    d3 = (a[0] - c[0]) * (points[:, 1] - c[1]) - (a[1] - c[1]) * (points[:, 0] - c[0])
    return bool(np.any((d1 >= -_EPS) & (d2 >= -_EPS) & (d3 >= -_EPS)))


def _precedes(area: np.ndarray, parity: np.ndarray, at: np.ndarray, other: np.ndarray) -> np.ndarray:
    """Whether each point `at` comes before its neighbour `other` in the order of a pass: by area, then by the
    parity of its place in its line, then by its place. The order is strict and total, so two neighbours are
    never both below each other, and a run of equal areas loses every other point in one pass."""
    a, b = area[at], area[other]
    pa, pb = parity[at], parity[other]
    return (a < b) | ((a == b) & ((pa < pb) | ((pa == pb) & (at < other))))


def _drop_pass(
    xs: np.ndarray,
    ys: np.ndarray,
    owner: np.ndarray,
    live: np.ndarray,
    closed: bool,
    left: np.ndarray,
) -> np.ndarray:
    """One pass of `_reduce_many` over the points `live` (indices, grouped by line in order): the places in
    `live` of the points it drops. A point is dropped when its triangle with its two neighbours is a local
    minimum of the pass's order (`_precedes`), so no two neighbours go in one pass and each dropped triangle
    is exactly the area its line loses. A line's minima go cheapest first while their triangles together fit
    in `left`, its budget not yet spent; `left` is lowered by what they take. A closed line keeps three
    points, an open line its two ends."""
    count = live.size
    line = owner[live]
    first = np.ones(count, dtype=bool)
    first[1:] = line[1:] != line[:-1]
    last = np.ones(count, dtype=bool)
    last[:-1] = first[1:]
    starts = np.flatnonzero(first)
    ends = np.flatnonzero(last)
    run = np.cumsum(first) - 1
    place = np.arange(count)
    prev = place - 1
    nxt = place + 1
    if closed:
        prev[first] = ends
        nxt[last] = starts
        sizes = (ends - starts + 1)[run]
        movable = sizes > 3
    else:
        prev[first] = place[first]
        nxt[last] = place[last]
        movable = ~(first | last)
    area = np.full(count, math.inf)
    inner = np.flatnonzero(movable)
    j, a, b = live[inner], live[prev[inner]], live[nxt[inner]]
    ax, ay = xs[a] - xs[j], ys[a] - ys[j]
    bx, by = xs[b] - xs[j], ys[b] - ys[j]
    area[inner] = 0.5 * np.abs(ax * by - ay * bx)
    parity = (place - starts[run]) & 1
    minima = inner[_precedes(area, parity, inner, prev[inner]) & _precedes(area, parity, inner, nxt[inner])]
    if minima.size == 0:
        return minima
    whose = line[minima]
    room = left[whose]
    fits = area[minima] <= room
    minima, whose, room = minima[fits], whose[fits], room[fits]
    if minima.size == 0:
        return minima
    order = np.lexsort((minima, area[minima], whose))
    minima, whose, room = minima[order], whose[order], room[order]
    head = np.ones(minima.size, dtype=bool)
    head[1:] = whose[1:] != whose[:-1]
    group = np.cumsum(head) - 1
    rank = np.arange(minima.size) - np.flatnonzero(head)[group]
    # each line's running sum on its own row, so that a line's result does not depend on the lines beside it
    sums = np.zeros((int(group[-1]) + 1, int(rank.max()) + 1))
    sums[group, rank] = area[minima]
    within = np.cumsum(sums, axis=1)[group, rank]
    take = within <= room
    if closed:
        take &= rank < sizes[minima] - 3
    dropped = minima[take]
    left -= np.bincount(whose[take], weights=area[dropped], minlength=left.size)
    return dropped


def _reduce_many(lines: Sequence[np.ndarray], closed: bool, budgets: Sequence[float]) -> list[np.ndarray]:
    """Each line (n, 2) reduced by area within its budget, all of them together, in vectorised passes
    (`_drop_pass`): every pass drops the local minima of the effective area (a point's triangle with its
    neighbours), cheapest first, for as long as the area its line has lost stays within the budget. Dropping a
    point changes a closed polygon's area by exactly its triangle, and the points of one pass are never
    neighbours, so the sum of the triangles bounds the area error. A point whose triangle is over the budget
    (a corner) never goes. An open line keeps its two ends. A closed polygon keeps at least three vertices.
    Each result is the rows of its line that are kept, in their order.
    """
    if not lines:
        return []
    sizes = np.array([len(line) for line in lines], dtype=np.int64)
    offsets = np.concatenate([[0], np.cumsum(sizes)])
    points = np.concatenate([np.asarray(line, dtype=np.float64).reshape(-1, 2) for line in lines])
    xs = np.ascontiguousarray(points[:, 0])
    ys = np.ascontiguousarray(points[:, 1])
    owner = np.repeat(np.arange(len(lines)), sizes)
    left = np.asarray(budgets, dtype=np.float64).copy()
    live = np.arange(len(points))
    settled: list[np.ndarray] = [np.zeros(0, dtype=np.int64)]
    while live.size:
        dropped = _drop_pass(xs, ys, owner, live, closed, left)
        moving = np.zeros(len(lines), dtype=bool)
        moving[owner[live[dropped]]] = True
        kept = np.ones(live.size, dtype=bool)
        kept[dropped] = False
        still = moving[owner[live]]
        settled.append(live[kept & ~still])
        live = live[kept & still]
    kept_all = np.sort(np.concatenate(settled))
    bounds = np.searchsorted(kept_all, offsets)
    return [lines[k][kept_all[bounds[k] : bounds[k + 1]] - offsets[k]] for k in range(len(lines))]


def _reduce(xy: np.ndarray, closed: bool, budget: float) -> np.ndarray:
    """One line reduced by `_reduce_many`."""
    return _reduce_many([xy], closed, [budget])[0]


def simplify_rings(rings: Sequence[np.ndarray]) -> list[np.ndarray]:
    """Closed polygons (n, 2), each turned counter-clockwise and reduced by `_reduce_many` within
    `LOBE_AREA_RELATIVE` of its area. Their corners are the last points to go (ADR 0027 §3).
    """
    turned = [xy if signed_area(xy) > 0.0 else xy[::-1] for xy in rings]
    budgets = [LOBE_AREA_RELATIVE * abs(signed_area(ring)) for ring in turned]
    return _reduce_many(turned, True, budgets)


def simplify_ring(xy: np.ndarray) -> np.ndarray:
    """A closed polygon (n, 2), counter-clockwise, reduced by `simplify_rings`."""
    return simplify_rings([xy])[0]


_RUN_SCALE: Final = 1e-9
"""The spread of a vertical face's parameters: its vertices share the offset, so their parameters step by
their normalised arc length times this scale, which stays far below any offset step."""


def _ragged(counts: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """For groups of `counts` items laid end to end: each item's group, and its place in its group."""
    group = np.repeat(np.arange(len(counts)), counts)
    heads = np.concatenate([[0], np.cumsum(counts)[:-1]]).astype(np.int64)
    return group, np.arange(len(group)) - heads[group]


ChainPair = tuple[tuple[np.ndarray, np.ndarray], tuple[np.ndarray, np.ndarray]]


def _chain_tables(outlines: Sequence[np.ndarray]) -> list[ChainPair]:
    """`_ring_chains` of several rings, computed together: the same indices and parameters, ring for ring."""
    if not outlines:
        return []
    sizes = np.array([len(outline) for outline in outlines], dtype=np.int64)
    points = np.concatenate([np.asarray(outline, dtype=np.float64).reshape(-1, 2) for outline in outlines])
    offsets = np.concatenate([[0], np.cumsum(sizes)[:-1]]).astype(np.int64)
    order = np.lexsort((points[:, 1], points[:, 0], np.repeat(np.arange(len(sizes)), sizes)))
    left = order[offsets] - offsets
    right = order[offsets + sizes - 1] - offsets
    counts = np.empty(2 * len(sizes), dtype=np.int64)
    counts[0::2] = (right - left) % sizes + 1
    counts[1::2] = (left - right) % sizes + 1
    chain, place = _ragged(counts)
    ring = chain // 2
    upper = (chain & 1).astype(bool)
    local = np.where(
        upper, (right[ring] + counts[chain] - 1 - place) % sizes[ring], (left[ring] + place) % sizes[ring]
    )
    at = points[offsets[ring] + local]
    x_min = points[offsets + left, 0]
    span = points[offsets + right, 0] - x_min
    t = np.divide(at[:, 0] - x_min[ring], span[ring], out=np.zeros(len(at)), where=span[ring] > 0.0)
    total_count = len(at)
    positions = np.arange(total_count)
    head = place == 0
    tail = place == counts[chain] - 1
    steps = np.zeros((total_count, 2))
    steps[1:] = at[1:] - at[:-1]
    steps[head] = 0.0
    rise = np.zeros(total_count, dtype=bool)  # the step into this point is vertical
    rise[1:] = steps[1:, 0] == 0.0
    rise &= ~head
    starts = head | ~rise
    ends = np.ones(total_count, dtype=bool)
    ends[:-1] = ~rise[1:]
    ends |= tail
    run_start = np.maximum.accumulate(np.where(starts, positions, 0))
    run_end = np.minimum.accumulate(np.where(ends, positions, total_count - 1)[::-1])[::-1]
    grid = np.zeros((len(counts), int(counts.max())))
    grid[chain, place] = np.hypot(steps[:, 0], steps[:, 1])
    lengths = np.cumsum(grid, axis=1)[chain, place]
    within = lengths - lengths[run_start]
    total = lengths[run_end] - lengths[run_start]
    fraction = np.divide(within, total, out=np.zeros(total_count), where=total > 0.0)
    parameters = t + _RUN_SCALE * fraction
    bounds = np.concatenate([[0], np.cumsum(counts)]).tolist()
    pieces = [(local[a:b], parameters[a:b]) for a, b in zip(bounds[:-1], bounds[1:], strict=True)]
    return [(pieces[2 * k], pieces[2 * k + 1]) for k in range(len(sizes))]


def _ring_chains(outline: np.ndarray) -> ChainPair:
    """The lower and the upper chain of a counter-clockwise ring, each from its leftmost point to its
    rightmost, as vertex indices with their parameters in [0, 1]. The leftmost point is the least offset
    (ties: the least height), the rightmost the greatest offset (ties: the greatest height), so a vertical
    face at either end belongs to the upper chain on the left and to the lower chain on the right. Within a
    vertical face the parameters step by the face's normalised arc length times `_RUN_SCALE`.
    """
    return _chain_tables([outline])[0]


Strip = tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]


def _zip_strips(strips: Sequence[Strip], flip_odd: bool = False) -> np.ndarray:
    """The triangles of several strips (`_zipper`), computed together and laid end to end in their order.
    With `flip_odd`, every second strip is wound the other way (an upper chain's)."""
    if not strips:
        return np.zeros((0, 3), dtype=np.int64)
    from_a = np.array([len(ta) - 1 for _a, ta, _b, _tb in strips], dtype=np.int64)
    from_b = np.array([len(tb) - 1 for _a, _ta, _b, tb in strips], dtype=np.int64)
    steps = np.concatenate([part for _a, ta, _b, tb in strips for part in (ta[1:], tb[1:])])
    side = np.concatenate(
        [
            part
            for k in range(len(strips))
            for part in (np.zeros(from_a[k], np.int8), np.ones(from_b[k], np.int8))
        ]
    )
    strip = np.repeat(np.arange(len(strips)), from_a + from_b)
    order = np.lexsort((side, steps, strip))
    strip = strip[order]
    takes_a = side[order] == 0
    takes_b = ~takes_a
    before_a = np.concatenate([[0], np.cumsum(from_a)[:-1]])
    before_b = np.concatenate([[0], np.cumsum(from_b)[:-1]])
    i = np.cumsum(takes_a) - takes_a - before_a[strip]
    j = np.cumsum(takes_b) - takes_b - before_b[strip]
    a_all = np.concatenate([a for a, _ta, _b, _tb in strips])
    b_all = np.concatenate([b for _a, _ta, b, _tb in strips])
    a_at = (np.concatenate([[0], np.cumsum(from_a + 1)[:-1]]))[strip] + i
    b_at = (np.concatenate([[0], np.cumsum(from_b + 1)[:-1]]))[strip] + j
    tris = np.empty((len(order), 3), dtype=np.int64)
    tris[:, 0] = a_all[a_at]
    tris[:, 1] = np.where(
        takes_a, a_all[np.minimum(a_at + 1, len(a_all) - 1)], b_all[np.minimum(b_at + 1, len(b_all) - 1)]
    )
    tris[:, 2] = b_all[b_at]
    if flip_odd:
        odd = (strip & 1).astype(bool)
        tris[odd] = tris[odd][:, [0, 2, 1]]
    return tris


def _zipper(a: np.ndarray, ta: np.ndarray, b: np.ndarray, tb: np.ndarray) -> np.ndarray:
    """The triangles of the strip between two chains, given as global vertex indices `a`, `b` with their
    parameters `ta`, `tb` (both non-decreasing): the two are walked together, always advancing the side whose
    next parameter is smaller (ties go to `a`). Each step is one triangle, so the strip has
    len(a) + len(b) - 2 triangles, and every vertex of either chain appears in it. Wound as a lower chain (see
    `_Body.chain`).
    """
    return _zip_strips([(a, ta, b, tb)])


def _world(section: CrossSection, offset: np.ndarray, height: np.ndarray) -> np.ndarray:
    e = section.centre[0] + offset * section.across[0]
    n = section.centre[1] + offset * section.across[1]
    return np.column_stack([e, n, height])


def _point_indices(codes: Sequence[str], points: Sequence[str]) -> list[int]:
    """The index of each point of an area among a section's points: the k-th time a code is named takes the
    k-th point of that code (ADR 0027 §3). Raises `ValueError` when the section holds fewer points of a
    code.
    """
    held: dict[str, list[int]] = {}
    for index, code in enumerate(codes):
        if code:
            held.setdefault(code, []).append(index)
    used: dict[str, int] = {}
    chosen: list[int] = []
    for code in points:
        positions = held.get(code, [])
        taken = used.get(code, 0)
        if taken >= len(positions):
            raise keyed(MESSAGES, "track.section_point_missing", held=len(positions), code=code)
        chosen.append(positions[taken])
        used[code] = taken + 1
    return chosen


# --- rings of one section
# ------------------------------------------------------------------------------------


def course_ring(section: CrossSection, points: Sequence[str], reverse: bool) -> Ring:
    """The ring of one area at `section`, its points in the area's order (reversed when `reverse`, so the ring
    is counter-clockwise as the first section's was).
    """
    index = np.array(_point_indices(section.code, points), dtype=np.int64)
    if reverse:
        index = index[::-1]
    offset = np.asarray(section.offset, dtype=np.float64)[index]
    height = np.asarray(section.height, dtype=np.float64)[index]
    xy = np.column_stack([offset, height])
    return Ring(_world(section, offset, height), float(offset.min()), float(offset.max()), xy)


def course_orientation(section: CrossSection, points: Sequence[str]) -> bool:
    """Whether the area's points, in their order, run clockwise at `section` (so its rings must be
    reversed)."""
    index = np.array(_point_indices(section.code, points), dtype=np.int64)
    xy = np.column_stack([np.asarray(section.offset)[index], np.asarray(section.height)[index]])
    return signed_area(xy) < 0.0


def _ground(section: CrossSection) -> tuple[np.ndarray, np.ndarray]:
    x = np.asarray(section.ground_offset, dtype=np.float64)
    y = np.asarray(section.ground_height, dtype=np.float64)
    keep = np.isfinite(x) & np.isfinite(y)
    order = np.argsort(x[keep], kind="stable")
    return x[keep][order], y[keep][order]


def lobe_boundaries(section: CrossSection) -> tuple[list[np.ndarray], list[np.ndarray]]:
    """The boundaries of the cut and the fill lobes of `section` before resampling, each a counter-clockwise
    polygon (n, 2) of (offset, height): the part of the ground, lowered by the stripped topsoil, above (cut)
    and of the ground below (fill) the surface the earthworks are measured to (`earthwork_surface`), between
    their crossings.
    """
    gx, gy = _ground(section)
    sx, sy = earthwork_surface(section)
    if len(gx) < 2 or len(sx) < 2:
        return [], []
    x0 = max(float(sx[0]), float(gx[0]))
    x1 = min(float(sx[-1]), float(gx[-1]))
    if not x1 > x0:
        return [], []
    grid, s = surface_at(sx, sy, np.concatenate([[x0, x1], gx]))
    inside = (grid >= x0) & (grid <= x1)
    grid, s = grid[inside], s[inside]
    g = np.interp(grid, gx, gy)
    strip = section.topsoil_depth
    if strip > 0.0:
        return _bounded(grid, g - strip, s)[0], _bounded(grid, g, s)[1]
    return _bounded(grid, g, s)


def _bounded(grid: np.ndarray, g: np.ndarray, s: np.ndarray) -> tuple[list[np.ndarray], list[np.ndarray]]:
    """The boundaries where the line `g` lies above (cut) and below (fill) the surface `s`, both given at the
    offsets `grid`, which repeats an offset where the surface has a vertical face."""
    d = g - s
    at = np.flatnonzero(d[:-1] * d[1:] < 0.0)
    t = d[at] / (d[at] - d[at + 1])
    xa = np.insert(grid, at + 1, grid[at] + t * (grid[at + 1] - grid[at]))
    ga = np.insert(g, at + 1, g[at] + t * (g[at + 1] - g[at]))
    sa = np.insert(s, at + 1, s[at] + t * (s[at + 1] - s[at]))
    da = ga - sa
    cut: list[np.ndarray] = []
    fill: list[np.ndarray] = []
    last = len(xa) - 1
    for sign, bucket in ((1.0, cut), (-1.0, fill)):
        inside = np.concatenate([[0], (sign * da > _EPS).view(np.int8), [0]])
        edges = np.flatnonzero(np.diff(inside))
        for i, j in zip(edges[0::2].tolist(), (edges[1::2] - 1).tolist(), strict=True):
            run = np.arange(max(i - 1, 0), min(j + 1, last) + 1)
            boundary = np.vstack(
                [np.column_stack([xa[run], ga[run]]), np.column_stack([xa[run][::-1], sa[run][::-1]])]
            )
            repeated = np.all(boundary == np.roll(boundary, 1, axis=0), axis=1)
            bucket.append(boundary[~repeated])
    return cut, fill


def lobes_xy(section: CrossSection) -> tuple[list[np.ndarray], list[np.ndarray]]:
    """The cut and the fill lobes of `section`: each a counter-clockwise ring (offset, height) from
    `lobe_boundaries`, reduced by `simplify_rings` with its corners kept.
    """
    return _lobes_of([section])[0]


def _lobes_of(sections: Sequence[CrossSection]) -> list[tuple[list[np.ndarray], list[np.ndarray]]]:
    """`lobes_xy` of each section, every lobe of them all reduced in one `simplify_rings` call."""
    bounds = [lobe_boundaries(section) for section in sections]
    rings = simplify_rings([ring for cut, fill in bounds for ring in (*cut, *fill)])
    out: list[tuple[list[np.ndarray], list[np.ndarray]]] = []
    at = 0
    for cut, fill in bounds:
        out.append((rings[at : at + len(cut)], rings[at + len(cut) : at + len(cut) + len(fill)]))
        at += len(cut) + len(fill)
    return out


def lobe_ring(section: CrossSection, xy: np.ndarray) -> Ring:
    """A lobe's ring at `section`: its world points, its triangulation, its lateral range."""
    offset, height = xy[:, 0], xy[:, 1]
    return Ring(_world(section, offset, height), float(offset.min()), float(offset.max()), xy)


def pair_by_overlap(a: Sequence[Ring], b: Sequence[Ring]) -> list[tuple[int, int]]:
    """Index pairs of rings of consecutive sections whose lateral ranges overlap, each ring paired at most
    once, in the order of `a`.
    """
    used: set[int] = set()
    pairs: list[tuple[int, int]] = []
    for i, ring in enumerate(a):
        for j, other in enumerate(b):
            if j in used or min(ring.hi, other.hi) - max(ring.lo, other.lo) <= 0.0:
                continue
            used.add(j)
            pairs.append((i, j))
            break
    return pairs


def pair_by_index(a: Sequence[Ring], b: Sequence[Ring]) -> list[tuple[int, int]]:
    """Index pairs of rings of consecutive sections that pair index for index (courses)."""
    return [(i, i) for i in range(min(len(a), len(b)))]


def _fractions(ring: Ring) -> np.ndarray:
    """Each point's place along the ring's closed outline, a fraction of its length from the first point."""
    closed = np.vstack([ring.outline, ring.outline[:1]])
    along = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(closed, axis=0).T))])
    return along[:-1] / along[-1] if along[-1] > 0.0 else np.zeros(len(ring.outline))


def _at_fractions(ring: Ring, fractions: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The ring's world points and outline points at `fractions` of its closed outline's length."""
    own = np.append(_fractions(ring), 1.0)
    index = np.clip(np.searchsorted(own, fractions, side="right") - 1, 0, len(ring.outline) - 1)
    span = own[index + 1] - own[index]
    weight = np.where(span > 0.0, (fractions - own[index]) / np.where(span > 0.0, span, 1.0), 0.0)[:, None]
    world = np.vstack([ring.world, ring.world[:1]])
    outline = np.vstack([ring.outline, ring.outline[:1]])
    return (
        world[index] + weight * (world[index + 1] - world[index]),
        outline[index] + weight * (outline[index + 1] - outline[index]),
    )


def _lerp(a: Ring, b: Ring, t: float) -> Ring:
    """The ring a fraction `t` of the way from `a` to `b`. Two rings of different point counts (a lobe that
    gains a ground point between two sections, T-241) are first taken at the points of the one with more, by
    their place along each outline."""
    if len(a.world) == len(b.world):
        return Ring(
            (1.0 - t) * a.world + t * b.world,
            (1.0 - t) * a.lo + t * b.lo,
            (1.0 - t) * a.hi + t * b.hi,
            a.outline,
        )
    fractions = _fractions(a if len(a.world) > len(b.world) else b)
    a_world, a_outline = _at_fractions(a, fractions)
    b_world, _ = _at_fractions(b, fractions)
    return Ring(
        (1.0 - t) * a_world + t * b_world, (1.0 - t) * a.lo + t * b.lo, (1.0 - t) * a.hi + t * b.hi, a_outline
    )


# --- lofting
# -------------------------------------------------------------------------------------------------


@dataclass
class _Body:
    vertices: list[np.ndarray] = field(default_factory=list)
    triangles: list[np.ndarray] = field(default_factory=list)
    count: int = 0

    def chain(self, rings: Sequence[Ring], by_position: bool = True) -> None:
        """One chain of rings, each paired with the next: a block of vertices per ring, the strips between
        consecutive rings, and a cap at each end (the start cap wound against the end cap). By position, a
        strip zips the lower chains of its two rings, then their upper chains (`_zipper`, all strips of the
        chain in one `_zip_strips` call), so the rings need not have equal counts; by index, the vertices
        pair one for one and the rings must have equal counts.
        """
        base = []
        for ring in rings:
            base.append(self.count)
            self.vertices.append(ring.world)
            self.count += len(ring.world)
        tris: list[np.ndarray] = []
        strips: list[Strip] = []
        tables = _chain_tables([ring.outline for ring in rings]) if by_position and len(rings) > 1 else []
        for k in range(len(rings) - 1):
            first, last = base[k], base[k + 1]
            a = rings[k]
            if by_position:
                (ia, ta), (ua, tu) = tables[k]
                (ib, tb), (ub, tv) = tables[k + 1]
                strips.append((first + ia, ta, last + ib, tb))
                strips.append((first + ua, tu, last + ub, tv))
            else:
                m = len(a.world)
                idx = np.arange(m)
                nxt_idx = (idx + 1) % m
                side = np.empty((2 * m, 3), dtype=np.int64)
                side[0::2] = np.column_stack([first + idx, first + nxt_idx, last + nxt_idx])
                side[1::2] = np.column_stack([first + idx, last + nxt_idx, last + idx])
                tris.append(side)
        if strips:
            tris.append(_zip_strips(strips, flip_odd=True))
        tris.append(base[0] + rings[0].tris[:, ::-1])
        tris.append(base[-1] + rings[-1].tris)
        self.triangles.append(np.vstack(tris))

    def solid(self) -> Solid:
        if not self.vertices:
            return Solid(np.zeros((0, 3)), np.zeros((0, 3), dtype=np.int32))
        vertices = np.vstack(self.vertices)
        triangles = np.vstack(self.triangles)
        candidate = Solid(vertices, triangles.astype(np.int32))
        if candidate.volume() < 0.0:
            return Solid(vertices, triangles[:, ::-1].astype(np.int32))
        return candidate


def loft(
    entries: Sequence[Sequence[Ring]],
    pairs_of: Callable[[Sequence[Ring], Sequence[Ring]], list],
    by_position: bool = True,
) -> Solid:
    """The closed body of consecutive entries: each entry is the rings of one station, and `pairs_of` pairs
    the rings of two consecutive entries. A ring pairs with at most one ring on each side, so the chains
    are linear. `by_position` zips the strips by parameter (`_Body.chain`).
    """
    body = _Body()
    if not entries:
        return body.solid()
    open_chains: dict[int, list[Ring]] = {j: [ring] for j, ring in enumerate(entries[0])}
    for k in range(1, len(entries)):
        pairs = pairs_of(entries[k - 1], entries[k])
        next_chains: dict[int, list[Ring]] = {}
        taken: set[int] = set()
        for i, j in pairs:
            chain = open_chains.pop(i, None)
            if chain is None:
                continue
            chain.append(entries[k][j])
            next_chains[j] = chain
            taken.add(j)
        for chain in open_chains.values():
            body.chain(chain, by_position)
        for j, ring in enumerate(entries[k]):
            if j not in taken:
                next_chains[j] = [ring]
        open_chains = next_chains
    for chain in open_chains.values():
        body.chain(chain, by_position)
    return body.solid()


def _piece_entries(
    stations: Sequence[float],
    rings: Sequence[Sequence[Ring]],
    lo: float,
    hi: float,
    pairs_of: Callable[[Sequence[Ring], Sequence[Ring]], list],
) -> tuple[list[float], list[list[Ring]]]:
    """The entries of a piece `[lo, hi]` and their stations: the sections inside it and the rings
    interpolated
    at `lo` and `hi` between the sections that bracket them, where no section lies on the boundary.
    """
    inside = [k for k, st in enumerate(stations) if lo - _SAME_STATION_M <= st <= hi + _SAME_STATION_M]
    entry_stations: list[float] = []
    entries: list[list[Ring]] = []
    if not inside:
        return entry_stations, entries
    first_station = stations[inside[0]]
    if first_station > lo + _SAME_STATION_M:
        before = [k for k, st in enumerate(stations) if st < lo]
        if before and before[-1] + 1 == inside[0]:
            a, b = before[-1], inside[0]
            entry_stations.append(lo)
            entries.append(
                _between(rings[a], rings[b], (lo - stations[a]) / (stations[b] - stations[a]), pairs_of)
            )
    for k in inside:
        entry_stations.append(stations[k])
        entries.append(list(rings[k]))
    last_station = stations[inside[-1]]
    if last_station < hi - _SAME_STATION_M:
        after = [k for k, st in enumerate(stations) if st > hi]
        if after and after[0] == inside[-1] + 1:
            a, b = inside[-1], after[0]
            entry_stations.append(hi)
            entries.append(
                _between(rings[a], rings[b], (hi - stations[a]) / (stations[b] - stations[a]), pairs_of)
            )
    return entry_stations, entries


def _solid(
    stations: Sequence[float],
    rings: Sequence[Sequence[Ring]],
    lo: float,
    hi: float,
    pairs_of: Callable[[Sequence[Ring], Sequence[Ring]], list],
    *,
    by_position: bool = True,
) -> Solid:
    """The closed body of the piece `[lo, hi]` of one stack of rings: the piece's entries, lofted."""
    _, entries = _piece_entries(stations, rings, lo, hi, pairs_of)
    return loft(entries, pairs_of, by_position)


def _between(
    a: Sequence[Ring],
    b: Sequence[Ring],
    t: float,
    pairs_of: Callable[[Sequence[Ring], Sequence[Ring]], list],
) -> list[Ring]:
    return [_lerp(a[i], b[j], t) for i, j in pairs_of(a, b)]


def _usable(sections: Sequence[CrossSection], blocked: int) -> list[CrossSection]:
    return [section for section in sections if not (section.flags & blocked)]


def _window(sections: Sequence[CrossSection], lo: float, hi: float) -> list[CrossSection]:
    """The sections that bound or lie in `[lo, hi]`: the one just before `lo` and the one just after `hi` as
    well, so that `_piece_entries` can interpolate the end rings. Sections are in station order.
    """
    stations = [section.station for section in sections]
    first = max(0, bisect_left(stations, lo - _SAME_STATION_M) - 1)
    last = min(len(sections), bisect_right(stations, hi + _SAME_STATION_M) + 1)
    return list(sections[first:last])


def earthwork_solids(sections: Sequence[CrossSection], lo: float, hi: float) -> dict[str, Solid]:
    """The cut and fill solids of the piece `[lo, hi]` of one region. `sections` are that region's sections in
    station order. A section with no ground, or inside a structure, ends a chain.
    """
    usable = _window(_usable(sections, FLAG_NO_GROUND | FLAG_STRUCTURE), lo, hi)
    stations = [section.station for section in usable]
    cut_rings: list[list[Ring]] = []
    fill_rings: list[list[Ring]] = []
    for section, (cut_xy, fill_xy) in zip(usable, _lobes_of(usable), strict=True):
        cut_rings.append([lobe_ring(section, xy) for xy in cut_xy])
        fill_rings.append([lobe_ring(section, xy) for xy in fill_xy])
    topsoil_rings = [[ring] if ring is not None else [] for ring in _topsoil_rings(usable)]
    return {
        "cut": _solid(stations, cut_rings, lo, hi, pair_by_overlap),
        "fill": _solid(stations, fill_rings, lo, hi, pair_by_overlap),
        "topsoil": _solid(stations, topsoil_rings, lo, hi, pair_by_index),
    }


def topsoil_ring(section: CrossSection) -> Ring | None:
    """The topsoil strip of `section`: the ground line between its finite ends, reduced by `_reduce_many`
    within `LOBE_AREA_RELATIVE` of the strip's area, and the kept offsets lowered by the depth that gives the
    engine's topsoil area over that width (`topsoil_area` / width). Both lines share the kept offsets, so the
    strip's area is that area exactly, whatever the ground's shape. None where there is no topsoil or no
    ground to bound it.
    """
    return _topsoil_rings([section])[0]


def _topsoil_rings(sections: Sequence[CrossSection]) -> list[Ring | None]:
    """`topsoil_ring` of each section, every ground line of them reduced in one `_reduce_many` call."""
    lines: list[np.ndarray] = []
    budgets: list[float] = []
    which: list[int] = []
    for k, section in enumerate(sections):
        x = np.asarray(section.ground_offset, dtype=np.float64)
        h = np.asarray(section.ground_height, dtype=np.float64)
        keep = np.isfinite(x) & np.isfinite(h)
        x, h = x[keep], h[keep]
        if len(x) < 2 or not section.topsoil_area > 0.0 or not x[-1] > x[0]:
            continue
        lines.append(np.column_stack([x, h]))
        budgets.append(LOBE_AREA_RELATIVE * float(section.topsoil_area))
        which.append(k)
    out: list[Ring | None] = [None] * len(sections)
    for k, line, top in zip(which, lines, _reduce_many(lines, False, budgets), strict=True):
        section = sections[k]
        depth = float(section.topsoil_area) / float(line[-1, 0] - line[0, 0])
        xy = np.vstack([top, top[::-1] - np.array([0.0, depth])])
        if signed_area(xy) < 0.0:
            xy = xy[::-1]
        offset, height = xy[:, 0], xy[:, 1]
        out[k] = Ring(_world(section, offset, height), float(offset.min()), float(offset.max()), xy)
    return out


def course_solids(
    sections: Sequence[CrossSection], areas: Mapping[str, Sequence[str]], lo: float, hi: float
) -> dict[str, Solid]:
    """The closed body of each area (`areas`: the code of the area and its point codes, in order) of the piece
    `[lo, hi]` of one region, lofted vertex for vertex between the sections.
    """
    whole = _usable(sections, FLAG_STRUCTURE)
    usable = _window(whole, lo, hi)
    stations = [section.station for section in usable]
    out: dict[str, Solid] = {}
    for code, points in areas.items():
        if not whole:
            out[code] = Solid(np.zeros((0, 3)), np.zeros((0, 3), dtype=np.int32))
            continue
        reverse = course_orientation(whole[0], points)
        rings = [[course_ring(section, points, reverse)] for section in usable]
        out[code] = _solid(stations, rings, lo, hi, pair_by_index, by_position=False)
    return out


def lobe_count(section: CrossSection) -> tuple[int, int]:
    """How many cut and fill lobes a section has (for tests and the report)."""
    cut, fill = lobes_xy(section)
    return len(cut), len(fill)
