"""`junction_mesh`: a junction's components -> one mesh of rails and bearers (T-187, ADR 0020 §6).

The components are positions `(s, y)` in the main track's LRS (`coypu_design.junctions.components`). They
are mapped through the main track's `lrs.frames`, so the track plane, cant and the rotation pivot apply as on
plain track:

- **Rails.** Each gauge-face line is extruded as a rail silhouette (`profiles`), its head beside the gauge
  face on the side `sides` gives (+1 towards the main track's left, +y; -1 towards its right). The ring at a
  line point of station `s` is built in the frame at `s`: across the line within the track plane, and along
  `up`. So the head top lies in the track plane the frames give, and `uvs[:, 1]` is that station.
- **Bearers.** Each bearer is a box `width` along the main track and `length` across it (turned by its
  `angle_rad`), `BEARER_DEPTH_M` deep, its top at the rail base, built in the frame at its centre station.

- **Fastenings.** `fastening_seats` gives where each bearer holds a rail (T-290): the client draws the
  section's fastening there, on both sides of the rail or on the one side that has room.

Every triangle carries a material index into `MATERIALS`: the rail roles, then `bearer`. Triangles are wound
clockwise as seen from outside, Godot's front face, as the track mesh's are. The arrays are float64 project
coordinates (E, N, H); the server makes them tile-local float32 in Godot axes.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

import numpy as np

from coypu_design.junctions.components import RAIL_ROLES, JunctionComponents
from coypu_io_mesh.profiles import DEFAULT_RAIL_HEIGHT_M, Profile
from coypu_io_mesh.sweep import tube_indices
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.geometry.cant import RotationPivot
from coypu_kernel.lrs import frames

BEARER: Final = "bearer"
MATERIALS: Final = (*RAIL_ROLES, BEARER)
BEARER_DEPTH_M: Final = 0.16
_HEAD_DEPTH_M: Final = 0.035
FASTENING_REACH_M: Final = 0.11
"""How far a fastening reaches past the rail foot's edge, on each side."""
MAX_LEAN: Final = 1.0
"""A rail that crosses its bearer at less than 45 degrees has no fastening of the section's type."""
MIN_ALONG_M: Final = 1e-3
"""A rail line shorter than this along the main track lies along the bearers, which do not hold it."""
_NOT_FASTENED: Final = frozenset({"check"})
"""A check rail stands in its own chairs beside the running rail."""


@dataclass(frozen=True)
class JunctionMesh:
    vertices: np.ndarray  # (n, 3) float64, (E, N, H)
    normals: np.ndarray  # (n, 3) float64, unit
    uvs: np.ndarray  # (n, 2) float64: u around the profile or the box, v the main track's station
    indices: np.ndarray  # (m,) int32, clockwise from outside
    material: np.ndarray  # (m / 3,) uint16, into MATERIALS


def rail_head_profile(head_width_m: float, rail_height_m: float = DEFAULT_RAIL_HEIGHT_M) -> Profile:
    """A rail silhouette centred on its head, the head `head_width_m` wide; counter-clockwise in (y, z)."""
    half = head_width_m / 2.0
    web = max(half * 0.22, 0.005)
    foot = rail_foot_width_m(head_width_m) / 2.0
    z_web = -(_HEAD_DEPTH_M + max(rail_height_m - _HEAD_DEPTH_M - 0.02, 0.01))
    z_base = -rail_height_m
    points = np.array(
        [
            (half, 0.0),
            (-half, 0.0),
            (-half, -_HEAD_DEPTH_M),
            (-web, z_web),
            (-foot, z_web),
            (-foot, z_base),
            (foot, z_base),
            (foot, z_web),
            (web, z_web),
            (half, -_HEAD_DEPTH_M),
        ],
        dtype=np.float64,
    )
    return Profile("junction_rail", points, True)


def rail_foot_width_m(head_width_m: float) -> float:
    """The foot's width of a junction's rail, `rail_head_profile`'s."""
    half = head_width_m / 2.0
    return 2.0 * max(half * 2.1, half + 0.01)


def _profile_normals(points: np.ndarray) -> np.ndarray:
    """Outward unit normals of a counter-clockwise ring, per point (the average of its two edges)."""
    edges = np.roll(points, -1, axis=0) - points
    edge_normals = np.column_stack([edges[:, 1], -edges[:, 0]])
    edge_normals /= np.linalg.norm(edge_normals, axis=1, keepdims=True)
    averaged = edge_normals + np.roll(edge_normals, 1, axis=0)
    return averaged / np.linalg.norm(averaged, axis=1, keepdims=True)


def _perimeter(points: np.ndarray) -> np.ndarray:
    steps = np.linalg.norm(np.diff(points, axis=0), axis=1)
    return np.concatenate([[0.0], np.cumsum(steps)])


def _clockwise(indices: np.ndarray) -> np.ndarray:
    return indices.reshape(-1, 3)[:, [0, 2, 1]].reshape(-1)


def _check_sides(sides: Sequence[int], components: JunctionComponents) -> None:
    """One head side for each rail line of `components`."""
    if len(sides) != len(components.rails):
        raise ValueError("give one side per rail line")


def _rail(
    alignment: Alignment, pivot: RotationPivot, points: np.ndarray, side: int, profile: Profile
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """One rail: rings along the (s, y) line, ordered by increasing station so the tube faces out."""
    line = np.asarray(points, dtype=np.float64)
    if line[-1, 0] < line[0, 0]:
        line = line[::-1]
    gradient = np.gradient(line, axis=0) if len(line) > 1 else np.array([[1.0, 0.0]])
    gradient /= np.linalg.norm(gradient, axis=1, keepdims=True)
    across = np.column_stack([-gradient[:, 1], gradient[:, 0]])  # left of the line, in (s, y)
    fr = frames(alignment, line[:, 0], pivot)
    k = profile.points.shape[0]
    n = len(line)
    centre = side * (profile.points[0, 0] - profile.points[1, 0]) / 2.0
    lateral = centre + profile.points[:, 0]  # (k,)
    ds = across[:, 0:1] * lateral[None, :]  # (n, k)
    dy = line[:, 1:2] + across[:, 1:2] * lateral[None, :]
    dz = np.broadcast_to(profile.points[:, 1][None, :], (n, k))
    vertices = (
        fr.origin[:, None, :]
        + ds[:, :, None] * fr.tangent[:, None, :]
        + dy[:, :, None] * fr.left[:, None, :]
        + dz[:, :, None] * fr.up[:, None, :]
    ).reshape(n * k, 3)
    local = _profile_normals(profile.points)
    in_plane = across[:, None, 0:1] * fr.tangent[:, None, :] + across[:, None, 1:2] * fr.left[:, None, :]
    normals = (local[None, :, 0:1] * in_plane + local[None, :, 1:2] * fr.up[:, None, :]).reshape(n * k, 3)
    normals /= np.linalg.norm(normals, axis=1, keepdims=True)
    u = np.tile(_perimeter(np.vstack([profile.points, profile.points[:1]]))[:k], n)
    v = np.repeat(line[:, 0], k)
    return vertices, normals, np.column_stack([u, v]), tube_indices(n, k).astype(np.int32)


_FACES = (
    # ((normal axis, sign), P axis, Q axis) in the basis (0 along, 1 across, 2 up), with P x Q the normal, so
    # the corners -P-Q, +P-Q, +P+Q, -P+Q run counter-clockwise seen from outside
    ((2, 1), 0, 1),
    ((2, -1), 1, 0),
    ((0, 1), 1, 2),
    ((0, -1), 2, 1),
    ((1, 1), 2, 0),
    ((1, -1), 0, 2),
)


def _bearers(
    alignment: Alignment, pivot: RotationPivot, bearers, top_depth_m: float
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    count = len(bearers)
    if count == 0:
        return np.zeros((0, 3)), np.zeros((0, 3)), np.zeros((0, 2)), np.zeros(0, dtype=np.int32)
    s = np.array([b.s for b in bearers], dtype=np.float64)
    fr = frames(alignment, s, pivot)
    angle = np.array([b.angle_rad for b in bearers], dtype=np.float64)
    along = np.cos(angle)[:, None] * fr.tangent + np.sin(angle)[:, None] * fr.left
    across = -np.sin(angle)[:, None] * fr.tangent + np.cos(angle)[:, None] * fr.left
    basis = (along, across, fr.up)
    half = (
        np.array([b.width for b in bearers]) / 2.0,
        np.array([b.length for b in bearers]) / 2.0,
        np.full(count, BEARER_DEPTH_M / 2.0),
    )
    centre = (
        fr.origin
        + np.array([b.y_centre for b in bearers])[:, None] * fr.left
        - (top_depth_m + BEARER_DEPTH_M / 2.0) * fr.up
    )
    vertices, normals, uvs = [], [], []
    for (axis, sign), p_axis, q_axis in _FACES:
        normal = sign * basis[axis]
        face_centre = centre + (sign * half[axis])[:, None] * basis[axis]
        p = half[p_axis][:, None] * basis[p_axis]
        q = half[q_axis][:, None] * basis[q_axis]
        corners = (face_centre - p - q, face_centre + p - q, face_centre + p + q, face_centre - p + q)
        for k, corner in enumerate(corners):
            vertices.append(corner)
            normals.append(normal)
            uvs.append(np.column_stack([np.full(count, float(k)), s]))
    # vertices[f * 4 + k] is (count, 3): put each bearer's 24 corners together
    verts = np.stack(vertices, axis=1).reshape(count * 24, 3)
    norms = np.stack(normals, axis=1).reshape(count * 24, 3)
    uv = np.stack(uvs, axis=1).reshape(count * 24, 2)
    quad = np.array([0, 1, 2, 0, 2, 3], dtype=np.int32)
    faces = (np.arange(6, dtype=np.int32)[:, None] * 4 + quad[None, :]).reshape(-1)
    triangles = (np.arange(count, dtype=np.int32)[:, None] * 24 + faces[None, :]).reshape(-1)
    return verts, norms, uv, triangles


def junction_mesh(
    alignment: Alignment,
    components: JunctionComponents,
    sides: Sequence[int],
    *,
    head_width_m: float,
    pivot: RotationPivot | None = None,
    rail_height_m: float = DEFAULT_RAIL_HEIGHT_M,
    fastening_height_m: float = 0.0,
) -> JunctionMesh:
    """The rails and bearers of `components` on `alignment` (the main track), one mesh. `sides` gives each
    rail line's head side (+1 towards the main track's left, -1 towards its right). The bearers' top lies
    `fastening_height_m` under the rails' foot."""
    pivot = pivot or alignment.cant.pivot
    _check_sides(sides, components)
    profile = rail_head_profile(head_width_m, rail_height_m)
    parts: list[tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, int]] = []
    for rail, side in zip(components.rails, sides, strict=True):
        if len(rail.points) < 2:
            continue
        parts.append((*_rail(alignment, pivot, rail.points, int(side), profile), MATERIALS.index(rail.role)))
    top = rail_height_m + fastening_height_m
    parts.append((*_bearers(alignment, pivot, components.bearers, top), MATERIALS.index(BEARER)))
    vertices, normals, uvs, indices, material = [], [], [], [], []
    offset = 0
    for v, n, uv, tri, mat in parts:
        vertices.append(v)
        normals.append(n)
        uvs.append(uv)
        indices.append(tri + offset)
        material.append(np.full(len(tri) // 3, mat, dtype=np.uint16))
        offset += len(v)
    return JunctionMesh(
        vertices=np.concatenate(vertices),
        normals=np.concatenate(normals),
        uvs=np.concatenate(uvs),
        indices=_clockwise(np.concatenate(indices).astype(np.int32)),
        material=np.concatenate(material),
    )


@dataclass(frozen=True, eq=False)
class FasteningSeats:
    """Where the bearers hold the rails (T-290): the point of each rail's axis on the bearer's top, the unit
    direction across the rail, and the frame's up. `both` says that the fastening has room on both sides;
    where it is false, only the side `across` points to has it."""

    origin: np.ndarray  # (n, 3) float64, (E, N, H)
    across: np.ndarray  # (n, 3) float64, unit
    up: np.ndarray  # (n, 3) float64, unit
    both: np.ndarray  # (n,) bool


def fastening_seats(
    alignment: Alignment,
    components: JunctionComponents,
    sides: Sequence[int],
    *,
    head_width_m: float,
    pivot: RotationPivot | None = None,
    seat_depth_m: float = DEFAULT_RAIL_HEIGHT_M,
) -> FasteningSeats:
    """One seat for each running rail on each bearer that carries it, in the order of the bearers and across
    each. A side of a rail with another rail nearer than two fastenings need has none, and a rail with no free
    side has no seat: the rails share a plate there. A check rail has no seat of its own."""
    pivot = pivot or alignment.cant.pivot
    _check_sides(sides, components)
    foot = rail_foot_width_m(head_width_m)
    room = foot + 2.0 * FASTENING_REACH_M
    lines = []
    for rail, side in zip(components.rails, sides, strict=True):
        if len(rail.points) < 2:
            continue
        line = np.asarray(rail.points, dtype=np.float64)
        line = line[np.unique(line[:, 0], return_index=True)[1]]
        if line[-1, 0] - line[0, 0] < MIN_ALONG_M:
            continue
        centre = line[:, 1] + int(side) * head_width_m / 2.0
        lines.append((line[:, 0], centre, np.gradient(centre, line[:, 0]), rail.role not in _NOT_FASTENED))
    rows: list[tuple[float, float, float, float, bool]] = []  # station, offset, lean, free side, both free
    seen: set[tuple[float, int]] = set()
    for bearer in components.bearers:
        found = []
        for index, (stations, centres, leans, held) in enumerate(lines):
            if stations[0] - 1e-9 <= bearer.s <= stations[-1] + 1e-9:
                y = float(np.interp(bearer.s, stations, centres))
                found.append((y, float(np.interp(bearer.s, stations, leans)), held, index))
        found.sort()
        for k, (y, lean, held, index) in enumerate(found):
            off_bearer = abs(y - bearer.y_centre) > bearer.length / 2.0
            if not held or off_bearer or abs(lean) > MAX_LEAN or (bearer.s, index) in seen:
                continue
            free_right = k == 0 or y - found[k - 1][0] >= room
            free_left = k == len(found) - 1 or found[k + 1][0] - y >= room
            if free_left or free_right:
                seen.add((bearer.s, index))
                rows.append((bearer.s, y, lean, 1.0 if free_left else -1.0, free_left and free_right))
    if not rows:
        return FasteningSeats(np.zeros((0, 3)), np.zeros((0, 3)), np.zeros((0, 3)), np.zeros(0, dtype=bool))
    table = np.array([row[:4] for row in rows], dtype=np.float64)
    fr = frames(alignment, table[:, 0], pivot)
    across = table[:, 3:4] * (fr.left - table[:, 2:3] * fr.tangent)
    return FasteningSeats(
        origin=fr.origin + table[:, 1:2] * fr.left - seat_depth_m * fr.up,
        across=across / np.linalg.norm(across, axis=1, keepdims=True),
        up=fr.up.copy(),
        both=np.array([row[4] for row in rows], dtype=bool),
    )


@dataclass(frozen=True, eq=False)
class RailBody:
    """One rail line of a junction: its role and track, and its body in float64 project coordinates
    (E, N, H)."""

    role: str
    track: str
    vertices: np.ndarray  # (n, 3) float64
    triangles: np.ndarray  # (m, 3) int32, clockwise from outside


@dataclass(frozen=True, eq=False)
class BearerPose:
    """One bearer of a junction as a box: its centre (E, N, H), its unit axes along the main track (`along`,
    the bearer's width), across it (`across`, its length) and up, and its size in metres.
    """

    origin: np.ndarray  # (3,) float64
    along: np.ndarray  # (3,) float64, unit
    across: np.ndarray  # (3,) float64, unit
    up: np.ndarray  # (3,) float64, unit
    width_m: float
    length_m: float
    depth_m: float


def rail_bodies(
    alignment: Alignment,
    components: JunctionComponents,
    sides: Sequence[int],
    *,
    head_width_m: float,
    pivot: RotationPivot | None = None,
    rail_height_m: float = DEFAULT_RAIL_HEIGHT_M,
) -> tuple[RailBody, ...]:
    """Each rail line of `components` as its own body, in the order of `components.rails`, with the same rings
    as `junction_mesh` gives them (the shared `_rail`).
    """
    pivot = pivot or alignment.cant.pivot
    _check_sides(sides, components)
    profile = rail_head_profile(head_width_m, rail_height_m)
    bodies = []
    for rail, side in zip(components.rails, sides, strict=True):
        if len(rail.points) < 2:
            continue
        vertices, _normals, _uvs, triangles = _rail(alignment, pivot, rail.points, int(side), profile)
        bodies.append(RailBody(rail.role, rail.track, vertices, _clockwise(triangles.astype(np.int32))))
    return tuple(bodies)


def bearer_poses(
    alignment: Alignment,
    bearers: Sequence,
    pivot: RotationPivot | None = None,
    rail_height_m: float = DEFAULT_RAIL_HEIGHT_M,
) -> tuple[BearerPose, ...]:
    """Each bearer's box as a pose: the centre and axes `_bearers` builds its faces from, so a box placed by
    its pose is the box `junction_mesh` draws.
    """
    pivot = pivot or alignment.cant.pivot
    if not bearers:
        return ()
    s = np.array([b.s for b in bearers], dtype=np.float64)
    fr = frames(alignment, s, pivot)
    angle = np.array([b.angle_rad for b in bearers], dtype=np.float64)
    along = np.cos(angle)[:, None] * fr.tangent + np.sin(angle)[:, None] * fr.left
    across = -np.sin(angle)[:, None] * fr.tangent + np.cos(angle)[:, None] * fr.left
    centre = (
        fr.origin
        + np.array([b.y_centre for b in bearers])[:, None] * fr.left
        - (rail_height_m + BEARER_DEPTH_M / 2.0) * fr.up
    )
    return tuple(
        BearerPose(
            origin=centre[i].copy(),
            along=along[i].copy(),
            across=across[i].copy(),
            up=fr.up[i].copy(),
            width_m=float(bearers[i].width),
            length_m=float(bearers[i].length),
            depth_m=BEARER_DEPTH_M,
        )
        for i in range(len(bearers))
    )
