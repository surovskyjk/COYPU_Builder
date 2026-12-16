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

import heapq
import math
from bisect import bisect_left, bisect_right
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Final

import numpy as np

from coypu_design.earthworks import FLAG_NO_GROUND, FLAG_STRUCTURE
from coypu_design.message_keys import MESSAGES
from coypu_design.sections.evaluate import CrossSection, earthwork_datum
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


def _tri_areas(xs: np.ndarray, ys: np.ndarray, p: np.ndarray, i: np.ndarray, q: np.ndarray) -> np.ndarray:
    ax, ay = xs[p] - xs[i], ys[p] - ys[i]
    bx, by = xs[q] - xs[i], ys[q] - ys[i]
    return 0.5 * np.abs(ax * by - ay * bx)


def _reduce(xy: np.ndarray, closed: bool, budget: float) -> np.ndarray:
    """Visvalingam-Whyatt by area: the vertices of least effective area (their triangle with their neighbours)
    go first, for as long as the area they take together stays within `budget`. Dropping a vertex changes a
    closed polygon's area by exactly that triangle, so the sum of the triangles bounds the area error. An open
    line keeps its two ends. A closed polygon keeps at least three vertices.
    """
    n = len(xy)
    xs = np.ascontiguousarray(xy[:, 0], dtype=np.float64)
    ys = np.ascontiguousarray(xy[:, 1], dtype=np.float64)
    idx = np.arange(n)
    prev = (idx - 1) % n if closed else idx - 1
    nxt = (idx + 1) % n if closed else idx + 1
    movable = np.ones(n, dtype=bool) if closed else (idx > 0) & (idx < n - 1)
    initial = np.full(n, math.inf)
    if closed:
        initial[:] = _tri_areas(xs, ys, prev, idx, nxt)
    else:
        inner = idx[1:-1]
        initial[inner] = _tri_areas(xs, ys, inner - 1, inner, inner + 1)
    area = initial.tolist()
    xl = xs.tolist()
    yl = ys.tolist()
    prev = prev.tolist()
    nxt = nxt.tolist()
    mov = movable.tolist()
    heap = [(area[i], i) for i in range(n) if mov[i]]
    heapq.heapify(heap)
    alive = [True] * n
    live = n
    spent = 0.0
    while heap and (live > 3 or not closed):
        value, i = heapq.heappop(heap)
        if not alive[i] or value != area[i]:
            continue
        if spent + value > budget:
            break
        spent += value
        alive[i] = False
        live -= 1
        p, q = prev[i], nxt[i]
        nxt[p] = q
        prev[q] = p
        for j in (p, q):
            if mov[j] and alive[j] and prev[j] >= 0 and nxt[j] >= 0:
                a, b = prev[j], nxt[j]
                ax, ay, bx, by = xl[a] - xl[j], yl[a] - yl[j], xl[b] - xl[j], yl[b] - yl[j]
                area[j] = 0.5 * abs(ax * by - ay * bx)
                heapq.heappush(heap, (area[j], j))
    return xy[np.nonzero(alive)[0]]


def simplify_ring(xy: np.ndarray) -> np.ndarray:
    """A closed polygon (n, 2), counter-clockwise, reduced by `_reduce` within `LOBE_AREA_RELATIVE` of its
    area. Its corners are the last points to go (ADR 0027 §3).
    """
    ring = xy if signed_area(xy) > 0.0 else xy[::-1]
    return _reduce(ring, True, LOBE_AREA_RELATIVE * abs(signed_area(ring)))


_RUN_SCALE: Final = 1e-9
"""The spread of a vertical face's parameters: its vertices share the offset, so their parameters step by
their normalised arc length times this scale, which stays far below any offset step."""


def _chain_parameters(
    outline: np.ndarray, chain: np.ndarray, x_min: float, span: float
) -> tuple[np.ndarray, np.ndarray]:
    x = outline[chain, 0]
    t = (x - x_min) / span if span > 0.0 else np.zeros(len(chain))
    count = len(chain)
    if count < 2:
        return chain, t
    steps = np.diff(outline[chain], axis=0)
    vertical = steps[:, 0] == 0.0
    positions = np.arange(count)
    starts = np.concatenate([[True], ~vertical])
    ends = np.concatenate([~vertical, [True]])
    run_start = np.maximum.accumulate(np.where(starts, positions, 0))
    run_end = np.minimum.accumulate(np.where(ends, positions, count - 1)[::-1])[::-1]
    lengths = np.concatenate([[0.0], np.cumsum(np.hypot(steps[:, 0], steps[:, 1]))])
    within = lengths[positions] - lengths[run_start]
    total = lengths[run_end] - lengths[run_start]
    fraction = np.divide(within, total, out=np.zeros(count), where=total > 0.0)
    return chain, t + _RUN_SCALE * fraction


def _ring_chains(outline: np.ndarray) -> tuple[tuple[np.ndarray, np.ndarray], tuple[np.ndarray, np.ndarray]]:
    """The lower and the upper chain of a counter-clockwise ring, each from its leftmost point to its
    rightmost, as vertex indices with their parameters in [0, 1]. The leftmost point is the least offset
    (ties: the least height), the rightmost the greatest offset (ties: the greatest height), so a vertical
    face at either end belongs to the upper chain on the left and to the lower chain on the right.
    """
    x = outline[:, 0]
    h = outline[:, 1]
    n = len(x)
    order = np.lexsort((h, x))
    left, right = int(order[0]), int(order[-1])
    lower = [left]
    i = left
    while i != right:
        i = (i + 1) % n
        lower.append(i)
    upper = [right]
    i = right
    while i != left:
        i = (i + 1) % n
        upper.append(i)
    upper.reverse()
    x_min = float(x[left])
    span = float(x[right]) - x_min
    return (
        _chain_parameters(outline, np.asarray(lower), x_min, span),
        _chain_parameters(outline, np.asarray(upper), x_min, span),
    )


def _zipper(a: np.ndarray, ta: np.ndarray, b: np.ndarray, tb: np.ndarray) -> np.ndarray:
    """The triangles of the strip between two chains, given as global vertex indices `a`, `b` with their
    parameters `ta`, `tb` (both non-decreasing): the two are walked together, always advancing the side whose
    next parameter is smaller (ties go to `a`). Each step is one triangle, so the strip has
    len(a) + len(b) - 2 triangles, and every vertex of either chain appears in it. Wound as a lower chain (see
    `_Body.chain`).
    """
    steps = np.concatenate([ta[1:], tb[1:]])
    side = np.concatenate([np.zeros(len(ta) - 1, dtype=np.int8), np.ones(len(tb) - 1, dtype=np.int8)])
    order = np.lexsort((side, steps))
    takes_a = side[order] == 0
    takes_b = ~takes_a
    i = np.cumsum(takes_a) - takes_a
    j = np.cumsum(takes_b) - takes_b
    tris = np.empty((len(order), 3), dtype=np.int64)
    ai = i[takes_a]
    bj = j[takes_a]
    tris[takes_a] = np.column_stack([a[ai], a[ai + 1], b[bj]])
    ai = i[takes_b]
    bj = j[takes_b]
    tris[takes_b] = np.column_stack([a[ai], b[bj + 1], b[bj]])
    return tris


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
    polygon (n, 2) of (offset, height): the part of the ground above (cut) or below (fill) the earthworks'
    datum (`earthwork_datum`), between their crossings.
    """
    gx, gy = _ground(section)
    sx, sy = earthwork_datum(section)
    if len(gx) < 2 or len(sx) < 2:
        return [], []
    x0 = max(float(sx[0]), float(gx[0]))
    x1 = min(float(sx[-1]), float(gx[-1]))
    if not x1 > x0:
        return [], []
    grid = np.unique(np.concatenate([[x0, x1], gx[(gx >= x0) & (gx <= x1)], sx[(sx >= x0) & (sx <= x1)]]))
    g = np.interp(grid, gx, gy)
    s = np.interp(grid, sx, sy)
    d = g - s
    xs, gs, ss = [grid[0]], [g[0]], [s[0]]
    for i in range(len(grid) - 1):
        if d[i] * d[i + 1] < 0.0:
            t = d[i] / (d[i] - d[i + 1])
            xs.append(grid[i] + t * (grid[i + 1] - grid[i]))
            gs.append(g[i] + t * (g[i + 1] - g[i]))
            ss.append(s[i] + t * (s[i + 1] - s[i]))
        xs.append(grid[i + 1])
        gs.append(g[i + 1])
        ss.append(s[i + 1])
    xa, ga, sa = np.array(xs), np.array(gs), np.array(ss)
    da = ga - sa
    cut: list[np.ndarray] = []
    fill: list[np.ndarray] = []
    for sign, bucket in ((1.0, cut), (-1.0, fill)):
        inside = sign * da > _EPS
        i = 0
        while i < len(xa):
            if not inside[i]:
                i += 1
                continue
            j = i
            while j + 1 < len(xa) and inside[j + 1]:
                j += 1
            run = np.arange(max(i - 1, 0), min(j + 1, len(xa) - 1) + 1)
            boundary = np.vstack(
                [np.column_stack([xa[run], ga[run]]), np.column_stack([xa[run][::-1], sa[run][::-1]])]
            )
            bucket.append(boundary)
            i = j + 1
    return cut, fill


def lobes_xy(section: CrossSection) -> tuple[list[np.ndarray], list[np.ndarray]]:
    """The cut and the fill lobes of `section`: each a counter-clockwise ring (offset, height) from
    `lobe_boundaries`, reduced by `simplify_ring` with its corners kept.
    """
    cut, fill = lobe_boundaries(section)
    return [simplify_ring(b) for b in cut], [simplify_ring(b) for b in fill]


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


def _lerp(a: Ring, b: Ring, t: float) -> Ring:
    return Ring(
        (1.0 - t) * a.world + t * b.world, (1.0 - t) * a.lo + t * b.lo, (1.0 - t) * a.hi + t * b.hi, a.outline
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
        strip zips the lower chains of its two rings, then their upper chains (`_zipper`), so the rings need
        not have equal counts; by index, the vertices pair one for one and the rings must have equal counts.
        """
        base = []
        for ring in rings:
            base.append(self.count)
            self.vertices.append(ring.world)
            self.count += len(ring.world)
        tris: list[np.ndarray] = []
        for k in range(len(rings) - 1):
            first, last = base[k], base[k + 1]
            a, b = rings[k], rings[k + 1]
            if by_position:
                (ia, ta), (ua, tu) = a.chains
                (ib, tb), (ub, tv) = b.chains
                tris.append(_zipper(first + ia, ta, last + ib, tb))
                tris.append(_zipper(first + ua, tu, last + ub, tv)[:, [0, 2, 1]])
            else:
                m = len(a.world)
                idx = np.arange(m)
                nxt_idx = (idx + 1) % m
                side = np.empty((2 * m, 3), dtype=np.int64)
                side[0::2] = np.column_stack([first + idx, first + nxt_idx, last + nxt_idx])
                side[1::2] = np.column_stack([first + idx, last + nxt_idx, last + idx])
                tris.append(side)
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
    for section in usable:
        cut_xy, fill_xy = lobes_xy(section)
        cut_rings.append([lobe_ring(section, xy) for xy in cut_xy])
        fill_rings.append([lobe_ring(section, xy) for xy in fill_xy])
    topsoil_rings = [[ring] if (ring := topsoil_ring(section)) is not None else [] for section in usable]
    return {
        "cut": _solid(stations, cut_rings, lo, hi, pair_by_overlap),
        "fill": _solid(stations, fill_rings, lo, hi, pair_by_overlap),
        "topsoil": _solid(stations, topsoil_rings, lo, hi, pair_by_index),
    }


def topsoil_ring(section: CrossSection) -> Ring | None:
    """The topsoil strip of `section`: the ground line between its finite ends, reduced by `_reduce` within
    `LOBE_AREA_RELATIVE` of the strip's area, and the kept offsets lowered by the depth that gives the
    engine's topsoil area over that width (`topsoil_area` / width). Both lines share the kept offsets, so the
    strip's area is that area exactly, whatever the ground's shape. None where there is no topsoil or no
    ground to bound it.
    """
    x = np.asarray(section.ground_offset, dtype=np.float64)
    h = np.asarray(section.ground_height, dtype=np.float64)
    keep = np.isfinite(x) & np.isfinite(h)
    x, h = x[keep], h[keep]
    if len(x) < 2 or not section.topsoil_area > 0.0 or not x[-1] > x[0]:
        return None
    depth = float(section.topsoil_area) / float(x[-1] - x[0])
    top = _reduce(np.column_stack([x, h]), False, LOBE_AREA_RELATIVE * float(section.topsoil_area))
    xy = np.vstack([top, top[::-1] - np.array([0.0, depth])])
    if signed_area(xy) < 0.0:
        xy = xy[::-1]
    offset, height = xy[:, 0], xy[:, 1]
    return Ring(_world(section, offset, height), float(offset.min()), float(offset.max()), xy)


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
