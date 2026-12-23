"""The primitives of an item turned into triangles (ADR 0022 §2): float64 positions and normals in the item's
frame, flat-shaded except the round side of a cylinder, a frustum, a sphere and a tube.

Triangles are wound clockwise as seen from outside, Godot's front face, as the track meshes are. Every solid
is closed, so its volume is the divergence theorem's sum (`volume`). A cylinder is the prism of its `segments`
sides, so its volume is `segments / 2 · r² · sin(2π / segments) · height`, and a sweep is mitred at each
corner of its path: with a profile centred on the path, its volume is the profile's area times the path's
length. An imported model (`model`) has no triangles here.

With `A(n) = n / 2 · sin(2π / n)`, the area of the polygon inside a unit circle, the solids of T-273 hold:

- a frustum `A(n) · h / 3 · (r₀² + r₀r₁ + r₁²)`;
- a sphere that sum over the bands between its rings;
- a tube `A(n) · (r² - inner²) · h`;
- a plate the area of its outline times its thickness;
- a text the area of its letters times its depth.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from coypu_design.placement.glyphs import text_faces
from coypu_design.placement.item import Primitive, ResolvedItem, polygon_area
from coypu_design.placement.pose import as_matrix


@dataclass(frozen=True, eq=False)
class Mesh:
    """Triangles in an item's frame. `triangles` index `positions` and are wound clockwise from outside;
    `material` holds each triangle's index into `materials`."""

    positions: np.ndarray
    normals: np.ndarray
    triangles: np.ndarray
    material: np.ndarray
    materials: tuple[str, ...]


class _Builder:
    """Collects outward, counter-clockwise triangles with their vertex normals."""

    def __init__(self) -> None:
        self.positions: list[np.ndarray] = []
        self.normals: list[np.ndarray] = []
        self.triangles: list[np.ndarray] = []
        self.count = 0

    def add(self, positions: np.ndarray, normals: np.ndarray, triangles: np.ndarray) -> None:
        self.positions.append(np.asarray(positions, dtype=np.float64))
        self.normals.append(np.asarray(normals, dtype=np.float64))
        self.triangles.append(np.asarray(triangles, dtype=np.int64) + self.count)
        self.count += len(positions)

    def flat(self, polygon: np.ndarray, triangles: np.ndarray) -> None:
        """A planar face: its vertices, its triangulation (counter-clockwise from outside) and one normal."""
        a, b, c = polygon[triangles[0, 0]], polygon[triangles[0, 1]], polygon[triangles[0, 2]]
        normal = np.cross(b - a, c - a)
        normal = normal / np.linalg.norm(normal)
        self.add(polygon, np.tile(normal, (len(polygon), 1)), triangles)

    def quad(self, a: np.ndarray, b: np.ndarray, c: np.ndarray, d: np.ndarray) -> None:
        self.flat(np.array([a, b, c, d]), np.array([[0, 1, 2], [0, 2, 3]]))

    def result(self) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        if not self.positions:
            return np.zeros((0, 3)), np.zeros((0, 3)), np.zeros((0, 3), dtype=np.int64)
        return np.vstack(self.positions), np.vstack(self.normals), np.vstack(self.triangles)


def _is_ear(points: np.ndarray, ring: list[int], i: int) -> bool:
    a, b, c = points[ring[i - 1]], points[ring[i]], points[ring[(i + 1) % len(ring)]]
    if (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]) <= 0.0:
        return False
    for index in ring:
        if index in (ring[i - 1], ring[i], ring[(i + 1) % len(ring)]):
            continue
        p = points[index]
        d1 = (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])
        d2 = (c[0] - b[0]) * (p[1] - b[1]) - (c[1] - b[1]) * (p[0] - b[0])
        d3 = (a[0] - c[0]) * (p[1] - c[1]) - (a[1] - c[1]) * (p[0] - c[0])
        if d1 >= 0.0 and d2 >= 0.0 and d3 >= 0.0:
            return False
    return True


def triangulate(profile: Sequence[tuple[float, float]]) -> np.ndarray:
    """Ear clipping of a simple counter-clockwise polygon: (n - 2, 3) counter-clockwise triangles."""
    points = np.asarray(profile, dtype=np.float64)
    ring = list(range(len(points)))
    out: list[tuple[int, int, int]] = []
    guard = 0
    while len(ring) > 3:
        for i in range(len(ring)):
            if _is_ear(points, ring, i):
                out.append((ring[i - 1], ring[i], ring[(i + 1) % len(ring)]))
                del ring[i]
                break
        else:
            raise ValueError("the profile cannot be triangulated")
        guard += 1
        if guard > len(points) * len(points):
            raise ValueError("the profile cannot be triangulated")
    out.append((ring[0], ring[1], ring[2]))
    return np.array(out, dtype=np.int64)


def _ccw(profile: Sequence[tuple[float, float]]) -> list[tuple[float, float]]:
    points = [(float(u), float(v)) for u, v in profile]
    return points if polygon_area(points) > 0.0 else points[::-1]


def _box(builder: _Builder, size: tuple[float, float, float]) -> None:
    hx, hy, sz = size[0] / 2.0, size[1] / 2.0, size[2]
    c = {
        (i, j, k): np.array([(-hx, hx)[i], (-hy, hy)[j], (0.0, sz)[k]])
        for i in (0, 1)
        for j in (0, 1)
        for k in (0, 1)
    }
    builder.quad(c[0, 0, 0], c[0, 1, 0], c[1, 1, 0], c[1, 0, 0])  # bottom, -z
    builder.quad(c[0, 0, 1], c[1, 0, 1], c[1, 1, 1], c[0, 1, 1])  # top, +z
    builder.quad(c[0, 0, 0], c[1, 0, 0], c[1, 0, 1], c[0, 0, 1])  # -y
    builder.quad(c[0, 1, 0], c[0, 1, 1], c[1, 1, 1], c[1, 1, 0])  # +y
    builder.quad(c[0, 0, 0], c[0, 0, 1], c[0, 1, 1], c[0, 1, 0])  # -x
    builder.quad(c[1, 0, 0], c[1, 1, 0], c[1, 1, 1], c[1, 0, 1])  # +x


def _cylinder(builder: _Builder, radius: float, height: float, segments: int) -> None:
    angles = 2.0 * math.pi * np.arange(segments) / segments
    ring = np.column_stack([radius * np.cos(angles), radius * np.sin(angles), np.zeros(segments)])
    top = ring + np.array([0.0, 0.0, height])
    radial = np.column_stack([np.cos(angles), np.sin(angles), np.zeros(segments)])
    nxt = (np.arange(segments) + 1) % segments
    sides = np.vstack([ring, top])
    triangles = np.vstack(
        [
            np.column_stack([np.arange(segments), nxt, nxt + segments]),
            np.column_stack([np.arange(segments), nxt + segments, np.arange(segments) + segments]),
        ]
    )
    builder.add(sides, np.vstack([radial, radial]), triangles)
    fan = np.column_stack(
        [np.zeros(segments - 2, dtype=np.int64), np.arange(1, segments - 1), np.arange(2, segments)]
    )
    builder.flat(top, fan)
    builder.flat(ring, fan[:, [0, 2, 1]])


def _rings_mesh(builder: _Builder, rings: list[np.ndarray], profile: list[tuple[float, float]]) -> None:
    """The side of a solid between consecutive rings of a counter-clockwise profile, and its two caps."""
    count = len(profile)
    for lower, upper in zip(rings, rings[1:], strict=False):
        for e in range(count):
            f = (e + 1) % count
            builder.quad(lower[e], lower[f], upper[f], upper[e])
    caps = triangulate(profile)
    builder.flat(rings[-1], caps)
    builder.flat(rings[0], caps[:, [0, 2, 1]])


def _extrusion(builder: _Builder, profile: Sequence[tuple[float, float]], length: float) -> None:
    points = _ccw(profile)
    uv = np.asarray(points)
    start = np.column_stack([np.zeros(len(uv)), uv[:, 0], uv[:, 1]])
    end = start + np.array([length, 0.0, 0.0])
    _rings_mesh(builder, [start, end], points)


def _perpendicular(t: np.ndarray) -> np.ndarray:
    side = np.cross(np.array([0.0, 0.0, 1.0]), t)
    if np.linalg.norm(side) < 1e-9:
        side = np.cross(np.array([0.0, 1.0, 0.0]), t)
        side = np.cross(t, side)
    return side / np.linalg.norm(side)


def _transport(u: np.ndarray, d0: np.ndarray, d1: np.ndarray) -> np.ndarray:
    """`u` turned by the smallest rotation that takes the unit direction d0 to d1 (Rodrigues)."""
    axis = np.cross(d0, d1)
    sin = float(np.linalg.norm(axis))
    cos = float(np.dot(d0, d1))
    if sin < 1e-15:
        return u
    k = axis / sin
    return u * cos + np.cross(k, u) * sin + k * float(np.dot(k, u)) * (1.0 - cos)


def sweep_rings(
    profile: Sequence[tuple[float, float]], path: Sequence[tuple[float, float, float]]
) -> tuple[list[np.ndarray], list[tuple[float, float]]]:
    """A sweep's profile at each node of its path, mitred at the corners, and the profile itself, both
    counter-clockwise."""
    points = _ccw(profile)
    uv = np.asarray(points)
    nodes = np.asarray(path, dtype=np.float64)
    steps = np.diff(nodes, axis=0)
    dirs = steps / np.linalg.norm(steps, axis=1)[:, None]
    frames_u = [_perpendicular(dirs[0])]
    for j in range(1, len(dirs)):
        u = _transport(frames_u[-1], dirs[j - 1], dirs[j])
        u = u - dirs[j] * float(np.dot(u, dirs[j]))
        frames_u.append(u / np.linalg.norm(u))
    rings: list[np.ndarray] = []
    for i, node in enumerate(nodes):
        seg = min(i, len(dirs) - 1)
        d = dirs[seg]
        u = frames_u[seg]
        v = np.cross(d, u)
        offsets = uv[:, :1] * u + uv[:, 1:] * v
        if 0 < i < len(nodes) - 1:
            prev = dirs[i - 1]
            u_prev = frames_u[i - 1]
            v_prev = np.cross(prev, u_prev)
            normal = prev + d
            normal = normal / np.linalg.norm(normal)
            offsets = uv[:, :1] * u_prev + uv[:, 1:] * v_prev
            lam = -(offsets @ normal) / float(np.dot(prev, normal))
            offsets = offsets + lam[:, None] * prev
        rings.append(node + offsets)
    return rings, points


def _band(
    builder: _Builder,
    lower: tuple[float, float],
    upper: tuple[float, float],
    slopes: tuple[tuple[float, float], tuple[float, float]],
    segments: int,
) -> None:
    """The smooth side between two rings about z, each a `(radius, z)`; a radius of 0 is a point. `slopes` are
    the radial and upward parts of the outward normal at the two rings."""
    angles = 2.0 * math.pi * np.arange(segments) / segments
    nxt = (np.arange(segments) + 1) % segments
    here = np.arange(segments)
    positions: list[np.ndarray] = []
    normals: list[np.ndarray] = []
    for (radius, z), (radial, rise) in ((lower, slopes[0]), (upper, slopes[1])):
        turn = angles if radius > 0.0 else angles + math.pi / segments
        cos, sin = np.cos(turn), np.sin(turn)
        positions.append(np.column_stack([radius * cos, radius * sin, np.full(segments, z)]))
        normals.append(np.column_stack([radial * cos, radial * sin, np.full(segments, rise)]))
    triangles = []
    if lower[0] > 0.0:
        triangles.append(np.column_stack([here, nxt, (nxt if upper[0] > 0.0 else here) + segments]))
    if upper[0] > 0.0:
        triangles.append(np.column_stack([here, nxt + segments, here + segments]))
    builder.add(np.vstack(positions), np.vstack(normals), np.vstack(triangles))


def _disc(builder: _Builder, radius: float, z: float, segments: int, *, up: bool) -> None:
    angles = 2.0 * math.pi * np.arange(segments) / segments
    ring = np.column_stack([radius * np.cos(angles), radius * np.sin(angles), np.full(segments, z)])
    fan = np.column_stack(
        [np.zeros(segments - 2, dtype=np.int64), np.arange(1, segments - 1), np.arange(2, segments)]
    )
    builder.flat(ring, fan if up else fan[:, [0, 2, 1]])


def _frustum(builder: _Builder, bottom: float, top: float, height: float, segments: int) -> None:
    slant = math.hypot(height, bottom - top)
    slope = (height / slant, (bottom - top) / slant)
    _band(builder, (bottom, 0.0), (top, height), (slope, slope), segments)
    if bottom > 0.0:
        _disc(builder, bottom, 0.0, segments, up=False)
    if top > 0.0:
        _disc(builder, top, height, segments, up=True)


def _sphere(builder: _Builder, radius: float, segments: int, rings: int, polar: tuple[float, float]) -> None:
    """The rings from the polar angle `polar[0]` down to `polar[1]`, both measured from +z."""
    angles = [polar[0] + (polar[1] - polar[0]) * i / rings for i in range(rings + 1)]
    slopes = [(max(math.sin(a), 0.0), math.cos(a)) for a in angles]
    if polar[0] <= 0.0:
        slopes[0] = (0.0, 1.0)
    if polar[1] >= math.pi:
        slopes[-1] = (0.0, -1.0)
    circles = [(radius * radial, radius * rise) for radial, rise in slopes]
    for i in range(rings):
        _band(builder, circles[i + 1], circles[i], (slopes[i + 1], slopes[i]), segments)
    if circles[0][0] > 0.0:
        _disc(builder, *circles[0], segments, up=True)
    if circles[-1][0] > 0.0:
        _disc(builder, *circles[-1], segments, up=False)


def _tube(builder: _Builder, radius: float, inner: float, height: float, segments: int) -> None:
    _band(builder, (radius, 0.0), (radius, height), ((1.0, 0.0), (1.0, 0.0)), segments)
    first = len(builder.triangles)
    _band(builder, (inner, 0.0), (inner, height), ((-1.0, 0.0), (-1.0, 0.0)), segments)
    builder.triangles[first] = builder.triangles[first][:, [0, 2, 1]]
    angles = 2.0 * math.pi * np.arange(segments) / segments
    unit = np.column_stack([np.cos(angles), np.sin(angles)])
    here = np.arange(segments)
    nxt = (here + 1) % segments
    ring = np.vstack(
        [
            np.column_stack([radius * unit, np.zeros(segments)]),
            np.column_stack([inner * unit, np.zeros(segments)]),
        ]
    )
    face = np.vstack(
        [
            np.column_stack([here, nxt, nxt + segments]),
            np.column_stack([here, nxt + segments, here + segments]),
        ]
    )
    builder.flat(ring + np.array([0.0, 0.0, height]), face)
    builder.flat(ring, face[:, [0, 2, 1]])


def _prism(
    builder: _Builder,
    points: np.ndarray,
    rings: Sequence[tuple[int, int]],
    triangles: np.ndarray,
    ends: tuple[float, float],
) -> None:
    """A face of the (y, z) plane, with its holes, carried along x between `ends`."""
    back = np.column_stack([np.full(len(points), ends[0]), points])
    front = np.column_stack([np.full(len(points), ends[1]), points])
    builder.flat(front, triangles)
    builder.flat(back, triangles[:, [0, 2, 1]])
    for start, stop in rings:
        here = np.arange(start, stop)
        nxt = np.roll(here, -1)
        edge = points[nxt] - points[here]
        length = np.hypot(edge[:, 0], edge[:, 1])
        normal = np.column_stack([np.zeros(len(here)), edge[:, 1] / length, -edge[:, 0] / length])
        corners = np.stack([back[here], back[nxt], front[nxt], front[here]], axis=1).reshape(-1, 3)
        base = 4 * np.arange(len(here))[:, None]
        sides = np.vstack([base + np.array([0, 1, 2]), base + np.array([0, 2, 3])])
        builder.add(corners, np.repeat(normal, 4, axis=0), sides)


def _plate(builder: _Builder, outline: Sequence[tuple[float, float]], thickness: float) -> None:
    points = np.asarray(_ccw(outline))
    _prism(builder, points, [(0, len(points))], triangulate(points), (0.0, thickness))


def _text(builder: _Builder, primitive: Primitive) -> None:
    for face in text_faces(primitive.value, primitive.height, primitive.align, primitive.max_width):
        _prism(builder, face.points, face.rings, face.triangles, (-primitive.length, 0.0))


def primitive_mesh(primitive: Primitive) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """One primitive's positions, normals and counter-clockwise triangles, in the item's frame."""
    builder = _Builder()
    if primitive.kind == "box":
        _box(builder, primitive.size)
    elif primitive.kind == "cylinder":
        _cylinder(builder, primitive.radius, primitive.height, primitive.segments)
    elif primitive.kind == "extrusion":
        _extrusion(builder, primitive.profile, primitive.length)
    elif primitive.kind == "sweep":
        _rings_mesh(builder, *sweep_rings(primitive.profile, primitive.path))
    elif primitive.kind == "frustum":
        _frustum(builder, primitive.radius, primitive.radius_top, primitive.height, primitive.segments)
    elif primitive.kind == "sphere":
        _sphere(builder, primitive.radius, primitive.segments, primitive.rings, primitive.polar)
    elif primitive.kind == "tube":
        _tube(builder, primitive.radius, primitive.inner_radius, primitive.height, primitive.segments)
    elif primitive.kind == "plate":
        _plate(builder, primitive.profile, primitive.length)
    elif primitive.kind == "text":
        _text(builder, primitive)
    positions, normals, triangles = builder.result()
    matrix = as_matrix(primitive.transform)
    rot = matrix[:3, :3]
    return positions @ rot.T + matrix[:3, 3], normals @ rot.T, triangles


def item_mesh(resolved: ResolvedItem) -> Mesh:
    """The triangles of every primitive of an item, in its frame, wound clockwise from outside."""
    materials: list[str] = []
    positions: list[np.ndarray] = []
    normals: list[np.ndarray] = []
    triangles: list[np.ndarray] = []
    material: list[np.ndarray] = []
    offset = 0
    for primitive in resolved.primitives:
        pos, nrm, tri = primitive_mesh(primitive)
        if len(tri) == 0:
            continue
        if primitive.material not in materials:
            materials.append(primitive.material)
        positions.append(pos)
        normals.append(nrm)
        triangles.append(tri[:, [0, 2, 1]] + offset)
        material.append(np.full(len(tri), materials.index(primitive.material), dtype=np.int64))
        offset += len(pos)
    if not positions:
        empty = np.zeros((0, 3))
        return Mesh(empty, empty, np.zeros((0, 3), dtype=np.int64), np.zeros(0, dtype=np.int64), ())
    return Mesh(
        np.vstack(positions),
        np.vstack(normals),
        np.vstack(triangles),
        np.concatenate(material),
        tuple(materials),
    )


def volume(positions: np.ndarray, triangles: np.ndarray) -> float:
    """The volume a closed mesh wound clockwise from outside encloses (the divergence theorem)."""
    a, b, c = positions[triangles[:, 0]], positions[triangles[:, 1]], positions[triangles[:, 2]]
    return -float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum()) / 6.0
