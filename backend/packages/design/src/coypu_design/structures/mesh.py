"""The 3D shape of a structure from its layout (T-195): triangles in domain axes (E, N, H), float64. Pure.

- A bridge: its deck swept along the track over its range, a box for each pier from the soffit to its
  foundation, and a wall across the deck at each abutment's inner face down to the ground.
- A tunnel: its profile swept along the track over its range, as the lining.
- A culvert: its opening carried along its centre line from end to end, its invert on the ground.
- A wall: a slab of its thickness behind its face, from its foot to its top, along its rows.

Each triangle has its own three vertices and a flat normal, wound counter-clockwise seen from that normal's
side; the server maps them to Godot axes and float32 as it does the corridor's surfaces.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Final

import numpy as np

from coypu_design.structures.family import StructureFamily, deck_extent, deck_of
from coypu_design.structures.layout import Layout
from coypu_design.structures.schema import BRIDGE, CULVERT, PIPE, TUNNEL, WALL
from coypu_kernel.geometry.alignment import Alignment

PIPE_SIDES: Final = 16
ABUTMENT_THICKNESS_M: Final = 1.0


@dataclass(frozen=True, eq=False)
class StructureMesh:
    vertices: np.ndarray  # (n, 3) float64, domain axes
    normals: np.ndarray  # (n, 3) float64, unit
    indices: np.ndarray  # (n,) int32, triangles counter-clockwise seen from their normal's side

    @property
    def triangle_count(self) -> int:
        return len(self.indices) // 3


def _finish(triangles: Sequence[np.ndarray]) -> StructureMesh:
    tris = np.concatenate([t.reshape(-1, 3, 3) for t in triangles]) if triangles else np.empty((0, 3, 3))
    tris = tris[np.all(np.isfinite(tris), axis=(1, 2))]
    normal = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
    length = np.linalg.norm(normal, axis=1)
    keep = length > 1e-12
    tris, normal = tris[keep], normal[keep] / length[keep, None]
    vertices = tris.reshape(-1, 3)
    return StructureMesh(
        vertices=vertices,
        normals=np.repeat(normal, 3, axis=0),
        indices=np.arange(len(vertices), dtype=np.int32),
    )


def _quads(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Two triangles per quad between two rings of points `a` and `b` (k, m, 3): a0, a1, b1 and a0, b1, b0."""
    a0, a1 = a[:, :-1], a[:, 1:]
    b0, b1 = b[:, :-1], b[:, 1:]
    first = np.stack([a0, a1, b1], axis=2)
    second = np.stack([a0, b1, b0], axis=2)
    return np.concatenate([first.reshape(-1, 3, 3), second.reshape(-1, 3, 3)])


def _sweep(
    alignment: Alignment, stations: np.ndarray, polyline: Sequence[tuple[float, float]], base: np.ndarray
) -> np.ndarray:
    """A closed `(y, z)` polyline carried along the track at `stations`, each `z` above that station's
    `base`."""
    s = np.asarray(stations, dtype=np.float64)
    xy = alignment.horizontal.point(s)
    heading = alignment.horizontal.heading(s)
    across = np.column_stack([-np.sin(heading), np.cos(heading)])
    ring = np.asarray(_counter_clockwise(polyline), dtype=np.float64)
    ring = np.vstack([ring, ring[:1]])
    e = xy[:, 0:1] + ring[None, :, 0] * across[:, 0:1]
    n = xy[:, 1:2] + ring[None, :, 0] * across[:, 1:2]
    h = base[:, None] + ring[None, :, 1]
    points = np.stack([e, n, h], axis=2)  # (k, m, 3)
    return _quads(points[:-1], points[1:])


def _counter_clockwise(polyline: Sequence[tuple[float, float]]) -> list[tuple[float, float]]:
    """The polyline turning counter-clockwise in (y left, z up), so a sweep along the track faces out."""
    points = list(polyline)
    area = sum(y0 * z1 - y1 * z0 for (y0, z0), (y1, z1) in zip(points, [*points[1:], points[0]], strict=True))
    return points if area > 0.0 else points[::-1]


def _box(
    centre: np.ndarray, along: np.ndarray, half: tuple[float, float], h0: float, h1: float
) -> np.ndarray:
    """A box about `centre` (E, N) with its length along the unit `along` and its width across it."""
    across = np.array([-along[1], along[0]])
    corners = []
    for sa, sb in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
        corners.append(centre + sa * half[0] * along + sb * half[1] * across)
    low = np.array([[c[0], c[1], h0] for c in corners])
    high = np.array([[c[0], c[1], h1] for c in corners])
    ring_low = np.vstack([low, low[:1]])[None]
    ring_high = np.vstack([high, high[:1]])[None]
    sides = _quads(ring_low, ring_high)
    caps = np.array(
        [
            [high[0], high[1], high[2]],
            [high[0], high[2], high[3]],
            [low[0], low[2], low[1]],
            [low[0], low[3], low[2]],
        ]
    )
    return np.concatenate([sides, caps])


def _frame(alignment: Alignment, station: float) -> tuple[np.ndarray, np.ndarray]:
    at = np.array([station])
    point = alignment.horizontal.point(at)[0]
    heading = float(alignment.horizontal.heading(at)[0])
    return np.asarray(point, dtype=np.float64), np.array([math.cos(heading), math.sin(heading)])


def _bridge(family: StructureFamily, params: Mapping[str, float], alignment: Alignment, layout: Layout):
    stations = np.array([s for s, _h in layout.soffit])
    formation = alignment.vertical.elevation(stations) - params["formation_depth_m"]
    deck = deck_of(family, params)
    parts = [_sweep(alignment, stations, deck, formation)]
    for pier in layout.piers:
        if not math.isfinite(pier.bottom_h):
            continue
        centre, along = _frame(alignment, pier.station)
        half = (0.5 * family.pier_width_m, 0.5 * family.pier_length_m)
        parts.append(_box(centre, along, half, pier.bottom_h, pier.top_h))
    width, middle = _across(deck)
    for face, sign in zip(layout.abutment_faces, (-1.0, 1.0), strict=False):
        if not math.isfinite(face.bottom_h):
            continue
        centre, along = _frame(alignment, face.station)
        centre = _shifted(centre + sign * 0.5 * ABUTMENT_THICKNESS_M * along, along, middle)
        half = (0.5 * ABUTMENT_THICKNESS_M, 0.5 * width)
        parts.append(_box(centre, along, half, face.bottom_h, face.top_h))
    return parts


def _across(deck: tuple[tuple[float, float], ...]) -> tuple[float, float]:
    """A deck's width and the offset of its middle from the axis, left positive (T-252)."""
    right, left = deck_extent(deck)
    return left - right, 0.5 * (left + right)


def _shifted(centre: np.ndarray, along: np.ndarray, offset: float) -> np.ndarray:
    """`centre` moved `offset` across the track, left positive; unchanged for a deck centred on the axis."""
    return centre if offset == 0.0 else centre + offset * np.array([-along[1], along[0]])


def _tunnel(family: StructureFamily, alignment: Alignment, layout: Layout):
    stations = np.array([s for s, _h in layout.crown])
    rail = alignment.vertical.elevation(stations)
    return [_sweep(alignment, stations, family.profile, rail)]


def _culvert(family: StructureFamily, layout: Layout):
    culvert = layout.culvert
    if culvert is None or family.opening is None:
        return []
    opening = family.opening
    if opening.shape == PIPE:
        r = 0.5 * opening.width_m
        angles = np.linspace(0.0, 2.0 * math.pi, PIPE_SIDES, endpoint=False)
        ring = [(r * math.cos(a), r + r * math.sin(a)) for a in angles]
    else:
        w = 0.5 * opening.width_m
        ring = [(-w, 0.0), (w, 0.0), (w, opening.height_m), (-w, opening.height_m)]
    direction = np.asarray(culvert.direction)
    across = np.array([direction[1], -direction[0]])  # to the right of the centre line, looking left
    rows = []
    for u in (culvert.u_right, culvert.u_left):
        point = np.asarray(culvert.end(u))
        closed = [*ring, ring[0]]
        rows.append([[*(point + y * across), culvert.invert_h + z] for y, z in closed])
    points = np.asarray(rows, dtype=np.float64)
    return [_quads(points[1][None], points[0][None])]


def _wall(params: Mapping[str, float], alignment: Alignment, layout: Layout):
    if len(layout.wall) < 2:
        return []
    side = float(params["side"])
    thickness = params["thickness_m"]
    stations = np.array([row.station for row in layout.wall])
    xy = alignment.horizontal.point(stations)
    heading = alignment.horizontal.heading(stations)
    across = np.column_stack([-np.sin(heading), np.cos(heading)])
    faces = []
    for extra in (0.0, side * thickness):
        offset = np.array([row.offset for row in layout.wall]) + extra
        e = xy[:, 0] + offset * across[:, 0]
        n = xy[:, 1] + offset * across[:, 1]
        bottom = np.column_stack([e, n, [row.bottom_h for row in layout.wall]])
        top = np.column_stack([e, n, [row.top_h for row in layout.wall]])
        faces.append((bottom, top))
    (front_bottom, front_top), (back_bottom, back_top) = faces
    parts = [
        _quads(front_bottom[None], front_top[None]),
        _quads(back_top[None], back_bottom[None]),
        _quads(front_top[None], back_top[None]),
    ]
    first = parts[0][0]
    normal = np.cross(first[1] - first[0], first[2] - first[0])
    towards_track = -side * np.array([across[0, 0], across[0, 1], 0.0])
    if float(normal @ towards_track) < 0.0:  # the front face looks at the track
        parts = [part[:, ::-1] for part in parts]
    return parts


def structure_mesh(
    family: StructureFamily, params: Mapping[str, float], alignment: Alignment, layout: Layout
) -> StructureMesh:
    """The triangles of a structure laid out by `layout`."""
    if family.kind == BRIDGE:
        return _finish(_bridge(family, params, alignment, layout))
    if family.kind == TUNNEL:
        return _finish(_tunnel(family, alignment, layout))
    if family.kind == CULVERT:
        return _finish(_culvert(family, layout))
    if family.kind == WALL:
        return _finish(_wall(params, alignment, layout))
    return _finish([])


# --- the parts of a structure, one body each (T-224 B contract 6) -------------------------------------------


@dataclass(frozen=True, eq=False)
class BridgeParts:
    """A bridge's bodies one by one, as the IFC export writes them: its deck, each pier from the soffit down
    to the ground, each abutment's wall, and under each pier its foundation, from the ground down to the
    pier's foot. A pier with no ground under it has neither. The pier and its foundation together are the
    box `structure_mesh` draws."""

    deck: StructureMesh
    piers: tuple[StructureMesh, ...]
    abutments: tuple[StructureMesh, ...]
    foundations: tuple[StructureMesh, ...]


def bridge_parts(
    family: StructureFamily, params: Mapping[str, float], alignment: Alignment, layout: Layout
) -> BridgeParts:
    """The bodies of a bridge laid out by `layout`, in the order `structure_mesh` draws them."""
    stations = np.array([s for s, _h in layout.soffit])
    formation = alignment.vertical.elevation(stations) - params["formation_depth_m"]
    polyline = deck_of(family, params)
    deck = _finish([_sweep(alignment, stations, polyline, formation)])
    piers, foundations = [], []
    half = (0.5 * family.pier_width_m, 0.5 * family.pier_length_m)
    for pier in layout.piers:
        if not (math.isfinite(pier.bottom_h) and math.isfinite(pier.ground_h)):
            continue
        centre, along = _frame(alignment, pier.station)
        piers.append(_finish([_box(centre, along, half, pier.ground_h, pier.top_h)]))
        foundations.append(_finish([_box(centre, along, half, pier.bottom_h, pier.ground_h)]))
    width, middle = _across(polyline)
    abutments = []
    for face, sign in zip(layout.abutment_faces, (-1.0, 1.0), strict=False):
        if not math.isfinite(face.bottom_h):
            continue
        centre, along = _frame(alignment, face.station)
        centre = _shifted(centre + sign * 0.5 * ABUTMENT_THICKNESS_M * along, along, middle)
        wall_half = (0.5 * ABUTMENT_THICKNESS_M, 0.5 * width)
        abutments.append(_finish([_box(centre, along, wall_half, face.bottom_h, face.top_h)]))
    return BridgeParts(deck, tuple(piers), tuple(abutments), tuple(foundations))


def tunnel_lining(
    family: StructureFamily, alignment: Alignment, layout: Layout, lo: float, hi: float
) -> StructureMesh:
    """The lining of a tunnel from station `lo` to `hi`: its profile swept along the track at the crown's
    stations inside the range, and at both ends."""
    crown = np.array([s for s, _h in layout.crown])
    stations = np.unique(np.concatenate([[lo], crown[(crown > lo) & (crown < hi)], [hi]]))
    return _finish([_sweep(alignment, stations, family.profile, alignment.vertical.elevation(stations))])
