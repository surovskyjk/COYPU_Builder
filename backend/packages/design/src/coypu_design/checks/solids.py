"""The convex outline of a primitive (T-292), which the gauge check measures in place of the primitive's box.

A `Hull` holds the corners of one primitive about the centre of its box and along the box's axes, so every
placement of an item shares it. The corners are the drawn mesh's own: a cylinder is the prism of its
segments. A sweep has one hull per segment of its path, between its mitred ends. A primitive whose outline is
its box, a text and an imported model have none, and are measured as their box (`primitive_corners`).

`cut_corners` cuts the convex solid of some corners by a plane. Every segment between two corners lies in the
solid and its edges are among them, so the convex outline of the points where those segments meet the plane is
the section, with no list of edges needed.

`refined` finds where a distance along the track is least. On a straight track the sections of a convex solid
change so that their distance to a convex outline is a convex function of the station: the slopes on either
side of a gap between two samples then bound the distance in it, and the search ends once the bound is within
`SEARCH_M`. An outline that is not convex is measured by its convex parts (`convex_parts`).
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Final

import numpy as np

from coypu_design.placement.item import Primitive, polygon_area
from coypu_design.placement.primitives import sweep_rings, triangulate

ON_PLANE_M: Final = 1e-9
"""A corner this close to a cutting plane lies in it."""
SAME_M: Final = 1e-9
TURN: Final = 1e-12  # m2: a turn smaller than this is a straight run
TINY: Final = 1e-300
SEARCH_M: Final = 2e-4
"""How far a least distance may lie below the least one found."""
SEARCH_STEPS: Final = 24
STATION_EPS_M: Final = 1e-6


@dataclass(frozen=True, eq=False)
class Hull:
    """The corners (n, 3) of a convex solid, about its box's centre and along the box's axes."""

    points: np.ndarray


def _ring(radius: float, z: float, segments: int) -> np.ndarray:
    if radius <= 0.0:
        return np.array([[0.0, 0.0, z]])
    angles = 2.0 * math.pi * np.arange(segments) / segments
    return np.column_stack([radius * np.cos(angles), radius * np.sin(angles), np.full(segments, z)])


def _prism(profile: Sequence[tuple[float, float]], length: float) -> np.ndarray:
    outline = convex_outline(np.asarray(profile, dtype=np.float64))
    ends = [np.column_stack([np.full(len(outline), x), outline]) for x in (0.0, length)]
    return np.concatenate(ends)


def primitive_corners(primitive: Primitive) -> list[np.ndarray]:
    """The corners of a primitive's convex pieces in its own frame: one piece, or one for each segment of a
    sweep; none for a primitive that is measured as its box."""
    kind = primitive.kind
    if kind in ("extrusion", "plate"):
        return [_prism(primitive.profile, primitive.length)]
    if kind in ("cylinder", "tube", "frustum"):
        top = primitive.radius_top if kind == "frustum" else primitive.radius
        rings = [(primitive.radius, 0.0), (top, primitive.height)]
        return [np.concatenate([_ring(r, z, primitive.segments) for r, z in rings])]
    if kind == "sphere":
        low, high = primitive.polar
        polar = [low + (high - low) * i / primitive.rings for i in range(primitive.rings + 1)]
        rings = [(primitive.radius * math.sin(t), primitive.radius * math.cos(t)) for t in polar]
        return [np.concatenate([_ring(r if r > SAME_M else 0.0, z, primitive.segments) for r, z in rings])]
    if kind == "sweep":
        outline = convex_outline(np.asarray(primitive.profile, dtype=np.float64))
        nodes, _profile = sweep_rings([(float(u), float(v)) for u, v in outline], primitive.path)
        return [np.concatenate([a, b]) for a, b in zip(nodes, nodes[1:], strict=False)]
    return []


def hull_in(points: np.ndarray, lo: np.ndarray, hi: np.ndarray) -> Hull | None:
    """The hull of corners given in the frame of the box `[lo, hi]`; None when they include the box's own
    eight corners, for then the box is their outline."""
    own = points - (lo + hi) / 2.0
    half = (hi - lo) / 2.0
    signs = np.array([[(i >> k & 1) * 2 - 1 for k in range(3)] for i in range(8)], dtype=np.float64)
    gaps = np.abs(own[None, :, :] - (signs * half)[:, None, :]).max(axis=2).min(axis=1)
    if bool(np.all(gaps <= SAME_M * 10.0)):
        return None
    return Hull(own)


def convex_outline(points: np.ndarray) -> np.ndarray:
    """The convex outline of points `(y, z)`, counter-clockwise without points inside an edge (Andrew's
    monotone chain); fewer than three points, or points on one line, come back as their ends."""
    found = [(y, z) for y, z in points.tolist()]
    found.sort()
    if len(found) < 3:
        return np.array(found, dtype=np.float64).reshape(-1, 2)

    def chain(items: list[tuple[float, float]]) -> list[tuple[float, float]]:
        out: list[tuple[float, float]] = []
        for p in items:
            while len(out) >= 2:
                (ay, az), (by, bz) = out[-2], out[-1]
                if (by - ay) * (p[1] - az) - (bz - az) * (p[0] - ay) > TURN:
                    break
                out.pop()
            out.append(p)
        return out[:-1]

    return np.array(chain(found) + chain(found[::-1]), dtype=np.float64)


def cut_corners(
    corners: np.ndarray, origin: np.ndarray, normal: np.ndarray, left: np.ndarray, up: np.ndarray
) -> np.ndarray | None:
    """The section of the convex solid of `corners` (project coordinates) by the plane at `origin` square to
    `normal`, as a convex polygon in the plane's `(left, up)`; None when the plane misses the solid."""
    d = (corners - origin) @ normal
    on = np.abs(d) <= ON_PLANE_M
    ahead, behind = np.flatnonzero(d > ON_PLANE_M), np.flatnonzero(d < -ON_PLANE_M)
    found = corners[on]
    if ahead.size and behind.size:
        a, b = np.repeat(ahead, behind.size), np.tile(behind, ahead.size)
        w = (d[a] / (d[a] - d[b]))[:, None]
        found = np.concatenate([found, corners[a] + w * (corners[b] - corners[a])])
    if len(found) == 0:
        return None
    rel = found - origin
    return convex_outline(np.stack([rel @ left, rel @ up], axis=1))


def _bound(s: list[float], f: list[float], i: int) -> tuple[float, float]:
    """The least value a convex function through the samples can take between samples `i` and `i + 1`, and the
    station to sample next there: where the slopes on either side meet, else the middle."""
    a, b = s[i], s[i + 1]
    middle = (a + b) / 2.0
    before = (f[i] - f[i - 1]) / (a - s[i - 1]) if i > 0 else None
    after = (f[i + 2] - f[i + 1]) / (s[i + 2] - b) if i + 2 < len(s) else None
    if before is None and after is None:
        return -np.inf, middle
    if before is None or after is None:
        slope, x, y = (after, b, f[i + 1]) if before is None else (before, a, f[i])
        assert slope is not None
        return min(y + slope * (a - x), y + slope * (b - x)), middle
    if before >= 0.0:
        return f[i], middle
    if after <= 0.0:
        return f[i + 1], middle
    x = (f[i + 1] - f[i] + before * a - after * b) / (before - after)
    x = min(max(x, a), b)
    value = max(f[i] + before * (x - a), f[i + 1] + after * (x - b))
    return value, x if min(x - a, b - x) > STATION_EPS_M else middle


def refined(
    stations: np.ndarray,
    values: np.ndarray,
    at: Callable[[float], np.ndarray],
    wanted: float,
    floor: float = -math.inf,
) -> list[tuple[float, float]]:
    """More samples `(station, distance)` of a solid's distance along the track, until the least one is
    within `SEARCH_M` of the least there is, or nothing below `wanted` can lie between two samples.

    A row of `values` is a sample as `at` gives it for a station: the signed distance to the outline, then to
    each of its convex parts; infinity where the station misses the solid. The parts bound the distance while
    the solid is outside; once it is inside, the signed distance itself is followed. `floor` is a distance
    known to be no more than the least."""
    keep = np.isfinite(values[:, 0])
    s, index = np.unique(stations[keep], return_index=True)
    points, rows = s.tolist(), values[keep][index].tolist()
    out: list[tuple[float, float]] = []
    for _step in range(SEARCH_STEPS):
        gaps = [i for i in range(len(points) - 1) if points[i + 1] - points[i] > 2.0 * STATION_EPS_M]
        if not gaps:
            break
        best = min(row[0] for row in rows)
        if best - SEARCH_M <= floor:
            break
        if best < 0.0:
            curves = [[row[0] for row in rows]]
        else:
            curves = [list(curve) for curve in zip(*(row[1:] for row in rows), strict=True)]
        bounds = ((_bound(points, curve, i), i) for curve in curves for i in gaps)
        (bound, station), i = min(bounds, key=lambda item: item[0][0])
        if bound >= min(best - SEARCH_M, wanted):
            break
        row = at(station).tolist()
        if not math.isfinite(row[0]):
            break
        points.insert(i + 1, station)
        rows.insert(i + 1, row)
        out.append((station, row[0]))
    return out


def convex_gap(p: np.ndarray, q: np.ndarray) -> float:
    """The distance between two convex polygons, 0 when they meet."""
    edges = [np.concatenate([item[1:], item[:1]]) - item for item in (p, q)]
    sides = np.concatenate(edges)
    normals = np.stack([sides[:, 1], -sides[:, 0]])
    if len(p) == 2:
        normals = np.concatenate([normals, sides[:1].T, -sides[:1].T], axis=1)  # past a segment's ends
    on_p, on_q = p @ normals, q @ normals
    if not np.any((on_p.min(axis=0) > on_q.max(axis=0)) | (on_q.min(axis=0) > on_p.max(axis=0))):
        return 0.0
    least = math.inf
    for points, polygon, edge in ((p, q, edges[1]), (q, p, edges[0])):
        rel = points[:, None, :] - polygon[None, :, :]
        length2 = np.maximum((edge * edge).sum(axis=1), TINY)
        t = np.minimum(np.maximum((rel * edge).sum(axis=2) / length2, 0.0), 1.0)
        away = rel - t[:, :, None] * edge
        least = min(least, float((away * away).sum(axis=2).min()))
    return math.sqrt(least)


def convex_parts(outline: np.ndarray) -> list[np.ndarray]:
    """A simple closed polygon as convex ones, each the indices of its points in order: its triangles, joined
    across every edge that leaves both its ends convex (Hertel and Mehlhorn's method)."""
    points = [(float(y), float(z)) for y, z in outline]
    turned = polygon_area(points) < 0.0
    order = list(range(len(points)))[::-1] if turned else list(range(len(points)))
    parts = [[order[i] for i in triangle] for triangle in triangulate([points[i] for i in order]).tolist()]

    def convex(part: list[int]) -> bool:
        p = outline[part]
        a, b = np.roll(p, -1, axis=0) - p, np.roll(p, -2, axis=0) - np.roll(p, -1, axis=0)
        return bool(np.all(a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0] >= -SAME_M))

    def joined(one: list[int], other: list[int]) -> list[int] | None:
        for i, a in enumerate(one):
            b = one[(i + 1) % len(one)]
            if a in other and other[(other.index(a) - 1) % len(other)] == b:
                j = other.index(a)
                rest = [other[(j + 1 + k) % len(other)] for k in range(len(other) - 2)]
                return [*one[: i + 1], *rest, *one[i + 1 :]]
        return None

    done = False
    while not done:
        done = True
        for i in range(len(parts)):
            for j in range(i + 1, len(parts)):
                both = joined(parts[i], parts[j])
                if both is not None and convex(both):
                    parts[i] = both
                    del parts[j]
                    done = False
                    break
            if not done:
                break
    return [np.array(part, dtype=np.int64) for part in parts]
