"""Profile x frames -> an indexed triangle mesh: sweeping a closed 2-D cross-section along a moving track
frame (`coypu_kernel/lrs.py: TrackFrames`). Positions come straight from `frames.origin`, `frames.left` and
`frames.up` -- this module never touches the horizontal/vertical/cant math itself, only the sweep.

A corner of a profile that turns by more than `CREASE_DEG` is sharp (T-300): its point is there twice, once
with the normal of each edge that meets in it, so both faces are flat. A profile marked `round`, as the
track's rails and ballast are, keeps one averaged normal per point.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from functools import lru_cache
from typing import Final

import numpy as np

from coypu_io_mesh.profiles import Profile
from coypu_kernel.lrs import TrackFrames

CREASE_DEG: Final = 30.0


def _edge_normals(points: np.ndarray) -> np.ndarray:
    """Unit outward 2-D normal per edge `j -> j+1` (wrapping). The sign is picked from the polygon's own
    winding (shoelace signed area), so `Profile.points` never has to be pre-oriented by its author."""
    nxt = np.roll(points, -1, axis=0)
    d = nxt - points
    signed_area = 0.5 * float(np.sum(points[:, 0] * nxt[:, 1] - nxt[:, 0] * points[:, 1]))
    sign = 1.0 if signed_area >= 0.0 else -1.0
    n = sign * np.column_stack([d[:, 1], -d[:, 0]])
    length = np.hypot(n[:, 0], n[:, 1])
    return n / np.where(length < 1e-15, 1.0, length)[:, None]


def _vertex_normals(points: np.ndarray) -> np.ndarray:
    """Per-vertex outward normal: the two adjacent edge normals, averaged and renormalised."""
    edge_n = _edge_normals(points)
    prev_n = np.roll(edge_n, 1, axis=0)
    v = edge_n + prev_n
    length = np.hypot(v[:, 0], v[:, 1])
    return v / np.where(length < 1e-15, 1.0, length)[:, None]


def _perimeter_u(points: np.ndarray) -> np.ndarray:
    d = np.diff(points, axis=0)
    seg = np.hypot(d[:, 0], d[:, 1])
    return np.concatenate([[0.0], np.cumsum(seg)])


@lru_cache(maxsize=64)
def _profile_terms(points: bytes, k: int) -> tuple[np.ndarray, np.ndarray]:
    """The outward normal and the perimeter distance of each of the `k` points of a profile, given by the
    bytes of its float64 `(k, 2)` points: they depend on the profile alone, so one pair is kept per profile
    and shared by every sweep of it (T-196). Read-only."""
    ring = np.frombuffer(points, dtype=np.float64).reshape(k, 2)
    normals = _vertex_normals(ring)
    perimeter = _perimeter_u(ring)
    normals.flags.writeable = False
    perimeter.flags.writeable = False
    return normals, perimeter


@dataclass(frozen=True, eq=False)
class Ring:
    """What one ring of a swept profile holds, `k` points of which some stand twice, at a sharp corner. All
    arrays are read-only and shared by every sweep of the profile."""

    source: np.ndarray  # (k,) int64, the profile point of each ring point
    first: np.ndarray  # (p,) int64, a ring point of each profile point
    normals: np.ndarray  # (k, 2), unit, outward
    perimeter: np.ndarray  # (k,), the distance around the profile from point 0
    edges: np.ndarray  # (p, 2) int64, the two ring points of each edge of the profile


@lru_cache(maxsize=64)
def _ring(points: bytes, p: int) -> Ring:
    outline = np.frombuffer(points, dtype=np.float64).reshape(p, 2)
    edge_normals = _edge_normals(outline)
    before = np.roll(edge_normals, 1, axis=0)
    sharp = np.einsum("ij,ij->i", before, edge_normals) < math.cos(math.radians(CREASE_DEG)) - 1e-12
    copies = np.where(sharp, 2, 1)
    source = np.repeat(np.arange(p), copies)
    leaving = np.cumsum(copies) - 1  # the ring point an edge leaves its corner from
    arriving = leaving - (copies - 1)
    normals = _vertex_normals(outline)[source]
    normals[arriving[sharp]] = before[sharp]
    normals[leaving[sharp]] = edge_normals[sharp]
    perimeter = _perimeter_u(outline)[source]
    if sharp[0]:  # the closing edge arrives at point 0 once around
        perimeter[0] = perimeter[-1] + float(np.hypot(*(outline[0] - outline[-1])))
    ring = Ring(source, leaving, normals, perimeter, np.column_stack([leaving, np.roll(arriving, -1)]))
    for array in (ring.source, ring.first, ring.normals, ring.perimeter, ring.edges):
        array.flags.writeable = False
    return ring


def ring_of(profile: Profile) -> Ring:
    """The ring of a profile that is not `round`: its sharp corners split."""
    return _ring(np.ascontiguousarray(profile.points, dtype=np.float64).tobytes(), len(profile.points))


def profile_indices(n_stations: int, profile: Profile) -> np.ndarray:
    """Flat int32 triangle indices of `sweep_profile(profile, ...)` over `n_stations` rings, wound as
    `tube_indices` winds: two triangles per edge of the profile between neighbouring rings."""
    if profile.round:
        return tube_indices(n_stations, len(profile.points))
    ring = ring_of(profile)
    base = (np.arange(n_stations - 1) * len(ring.source))[:, None]
    a, b = (base + ring.edges[:, 0]).ravel(), (base + ring.edges[:, 1]).ravel()
    k = len(ring.source)
    triangles = np.concatenate([np.column_stack([a, b, a + k]), np.column_stack([b, b + k, a + k])])
    return triangles.astype(np.int32).reshape(-1)


def sweep_profile(profile: Profile, frames: TrackFrames) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """`profile.points` (k, 2) swept along every row of `frames` (n rows) -> `(vertices, normals, uvs)`,
    each float64 and row-major with the ring point index varying fastest: row `i*k + j` is frame `i`,
    ring point `j`, which is profile point `j` when the profile is `round` and `ring_of(profile).source[j]`
    otherwise. `vertices`/`normals` are absolute domain `(E, N, H)`; `normals` are unit vectors, the
    profile's own outward normal rotated into `(left, up)` (no tangential component -- an accepted
    simplification for a swept cross-section, see track-mesh.md). `uvs[:, 0]` is accumulated perimeter
    distance around the profile from point 0 (monotone, independent of `frames`); `uvs[:, 1]` is the row's
    absolute station, so it matches exactly at a shared chunk boundary and a repeating texture never seams.
    """
    points = profile.points
    if profile.round:
        local_normals, perimeter = _profile_terms(
            np.ascontiguousarray(points, dtype=np.float64).tobytes(), len(points)
        )
    else:
        ring = ring_of(profile)
        points, local_normals, perimeter = points[ring.source], ring.normals, ring.perimeter
    k = len(points)
    n = len(frames)
    y, z = points[:, 0], points[:, 1]
    vertices = (
        frames.origin[:, None, :]
        + y[None, :, None] * frames.left[:, None, :]
        + z[None, :, None] * frames.up[:, None, :]
    ).reshape(n * k, 3)

    ny, nz = local_normals[:, 0], local_normals[:, 1]
    normals = (
        ny[None, :, None] * frames.left[:, None, :] + nz[None, :, None] * frames.up[:, None, :]
    ).reshape(n * k, 3)

    u = np.tile(perimeter, n)
    v = np.repeat(frames.station, k)
    uvs = np.column_stack([u, v])

    return vertices, normals, uvs


@lru_cache(maxsize=1024)
def tube_indices(n_stations: int, k: int) -> np.ndarray:
    """Flat `(m,)` int32 triangle indices for `n_stations` swept rings of `k` closed profile points: for
    ring `i` and profile point `j`, quad corners `a=(i,j)`, `b=(i,j+1)`, `c=(i+1,j)`, `d=(i+1,j+1)` split
    into triangles `(a, b, c)` and `(b, d, c)`. This winding is counter-clockwise as seen from outside, and
    matches `sweep_profile`'s outward normals, **only when `profile.points` itself runs
    counter-clockwise** (`y` as the x-axis, `z` as the y-axis) -- unlike the normals, which are correct for
    either winding, this fixed triangle order is not self-correcting, so every `Profile` in `profiles.py`
    is deliberately authored counter-clockwise.

    The indices depend on the two sizes alone, so one array is kept per pair and shared by every call that
    asks for it (T-196): it is read-only.
    """
    i = np.arange(n_stations - 1)
    j = np.arange(k)
    jn = (j + 1) % k
    ii, jj = np.meshgrid(i, j, indexing="ij")
    _, jjn = np.meshgrid(i, jn, indexing="ij")
    a = (ii * k + jj).ravel()
    b = (ii * k + jjn).ravel()
    c = ((ii + 1) * k + jj).ravel()
    d = ((ii + 1) * k + jjn).ravel()
    tri1 = np.column_stack([a, b, c])
    tri2 = np.column_stack([b, d, c])
    indices = np.concatenate([tri1, tri2], axis=0).astype(np.int32).reshape(-1)
    indices.flags.writeable = False
    return indices
