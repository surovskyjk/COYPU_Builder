"""The 3D shape of a structure from its layout (T-195): triangles in domain axes (E, N, H), float64. Pure.

- A bridge: its deck swept along the track over its range, a box for each pier from the soffit to its
  foundation, and a wall across the deck at each abutment's inner face down to the ground.
- A tunnel: its profile swept along the track over its range, as the lining; with a `lining_thickness_m`
  (T-269) a closed ring, its face and the face offset outwards by the thickness, closed at both ends.
- A culvert: its opening carried along its centre line from end to end, its invert on the ground.
- A wall: a slab of its thickness behind its face, from its foot to its top, along its rows.

T-257 adds the forms: a tunnel's portals (`tunnel_portals`: a headwall framing the profile's opening at each
inner end of its portals, out of the lining, and a wing wall splayed out from each end of it), a
cut-and-cover box (`box_parts`: its roof, floor and two walls swept from headwall to headwall), an underpass
box (`underpass_parts`: its deck slab, walls and floor along its centre line, and a wing wall at each corner
of each face) and a noise wall (its panels behind their face and a post at each of its post stations).

Each triangle has its own three vertices and a flat normal, wound counter-clockwise seen from that normal's
side; the server maps them to Godot axes and float32 as it does the corridor's surfaces.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Final

import numpy as np

from coypu_design.structures.family import (
    StructureFamily,
    deck_extent,
    deck_of,
    inner_profile,
    lining_rings,
)
from coypu_design.structures.layout import Layout, WingWall, tunnel_wings, underpass_wings
from coypu_design.structures.schema import (
    BRIDGE,
    CULVERT,
    CUT_AND_COVER,
    NOISE,
    PIPE,
    TUNNEL,
    UNDERPASS,
    WALL,
)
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


def _tunnel(family: StructureFamily, params: Mapping[str, float], alignment: Alignment, layout: Layout):
    return _lining(family, params, alignment, np.array([s for s, _h in layout.crown]))


def _section_points(alignment: Alignment, station: float, ring: Sequence[tuple[float, float]]) -> np.ndarray:
    """The points of a `(y, z)` ring in the section at `station`, `z` above the rail there."""
    at = np.array([station])
    xy = alignment.horizontal.point(at)[0]
    heading = float(alignment.horizontal.heading(at)[0])
    rail = float(alignment.vertical.elevation(at)[0])
    across = np.array([-math.sin(heading), math.cos(heading)])
    return np.array([[*(xy + y * across), rail + z] for y, z in ring], dtype=np.float64)


def _lining(
    family: StructureFamily, params: Mapping[str, float], alignment: Alignment, stations: np.ndarray
) -> list[np.ndarray]:
    """A bored tunnel's lining swept along the track at `stations` (T-269): its face alone, as before, or
    with `lining_thickness_m` a closed ring, the outer face looking out, the inner one in, and both ends."""
    rail = alignment.vertical.elevation(stations)
    face, outer = lining_rings(family, params)
    if outer is None:
        return [_sweep(alignment, stations, face, rail)]
    pieces = [_sweep(alignment, stations, outer, rail), _sweep(alignment, stations, face, rail)[:, ::-1]]
    for station, way in ((float(stations[0]), -1.0), (float(stations[-1]), 1.0)):
        inner_ring = _section_points(alignment, station, face)
        outer_ring = _section_points(alignment, station, outer)
        a = np.vstack([outer_ring, outer_ring[:1]])[None]
        b = np.vstack([inner_ring, inner_ring[:1]])[None]
        cap = _quads(a, b)
        _point, along = _frame(alignment, station)
        normal = np.cross(cap[0, 1] - cap[0, 0], cap[0, 2] - cap[0, 0])
        if float(normal[:2] @ along) * way < 0.0:
            cap = cap[:, ::-1]
        pieces.append(cap)
    return pieces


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


def _posts(params: Mapping[str, float], alignment: Alignment, layout: Layout) -> list[np.ndarray]:
    side = 1.0 if params["side"] > 0 else -1.0
    half = 0.5 * params["post_width_m"]
    middle = layout.wall[0].offset + side * 0.5 * params["thickness_m"] if layout.wall else 0.0
    parts = []
    for station, foot, top in layout.posts:
        centre, along = _frame(alignment, station)
        parts.append(_box(_shifted(centre, along, middle), along, (half, half), foot, top))
    return parts


def _cross(along: np.ndarray) -> np.ndarray:
    return np.array([-along[1], along[0]])


def tunnel_portals(
    family: StructureFamily, params: Mapping[str, float], alignment: Alignment, layout: Layout
) -> tuple[tuple[str, StructureMesh], ...]:
    """A tunnel's portal walls (T-257), each `(name, mesh)`. At each headwall station, `headwall.<end>`: two
    pillars beside the opening and a lintel over it, the inside's bounding box left open, `thickness` thick
    out from the lining's end. Then `wing.<end>.<side>`: a wall from each end of the headwall's outer face,
    splayed out from the track's direction by `wing_splay_deg`, as tall as the headwall. `<end>` is 0 at the
    start and 1 at the end; `<side>` is `L` or `R`."""
    if not layout.headwalls:
        return ()
    profile = inner_profile(family, params)
    ys = [y for y, _z in profile]
    zs = [z for _y, z in profile]
    y0, y1, z0, z1 = min(ys), max(ys), min(zs), max(zs)
    width = params["headwall_width_m"]
    top = params["headwall_height_m"]
    thick = params["headwall_thickness_m"]
    wings = tunnel_wings(family, params, alignment, layout.headwalls)
    out: list[tuple[str, StructureMesh]] = []
    for end, (station, outward) in enumerate(layout.headwalls):
        point, along = _frame(alignment, station)
        rail = float(alignment.vertical.elevation(np.array([station]))[0])
        across = _cross(along)
        face = point + outward * 0.5 * thick * along
        pieces = []
        for lo, hi, zlo, zhi in ((-0.5 * width, y0, z0, top), (y1, 0.5 * width, z0, top), (y0, y1, z1, top)):
            if hi - lo > 1e-9 and zhi - zlo > 1e-9:
                centre = face + 0.5 * (lo + hi) * across
                pieces.append(_box(centre, along, (0.5 * thick, 0.5 * (hi - lo)), rail + zlo, rail + zhi))
        out.append((f"headwall.{end}", _finish(pieces)))
        out.extend(
            (wing.name, _finish([_wing_box(wing)])) for wing in wings if wing.name.startswith(f"wing.{end}.")
        )
    return tuple(out)


def _wing_box(wing: WingWall) -> np.ndarray:
    """A wing wall's box from its footprint in the layout (T-269)."""
    return _box(
        np.asarray(wing.centre),
        np.asarray(wing.direction),
        (wing.half_length, wing.half_thickness),
        wing.foot_h,
        wing.top_h,
    )


def box_parts(
    family: StructureFamily, params: Mapping[str, float], alignment: Alignment, layout: Layout
) -> tuple[tuple[str, StructureMesh], ...]:
    """A cut-and-cover box's bodies (T-257), each `(name, mesh)`: its `roof`, its `floor` and its `wall.L` and
    `wall.R`, swept along the track over its cleared range (from headwall to headwall)."""
    if family.form != CUT_AND_COVER or layout.cleared is None:
        return ()
    lo, hi = layout.cleared
    crown = np.array([s for s, _h in layout.crown])
    stations = np.unique(np.concatenate([[lo], crown[(crown > lo) & (crown < hi)], [hi]]))
    rail = alignment.vertical.elevation(stations)
    half = 0.5 * params["inner_width_m"]
    wall = params["wall_thickness_m"]
    floor = -params["floor_depth_m"]
    roof = floor + params["inner_height_m"]
    outer = half + wall

    def rect(ya: float, yb: float, za: float, zb: float) -> tuple[tuple[float, float], ...]:
        return ((ya, za), (yb, za), (yb, zb), (ya, zb))

    slabs = (
        ("roof", rect(-outer, outer, roof, roof + params["roof_thickness_m"])),
        ("floor", rect(-outer, outer, floor - params["floor_thickness_m"], floor)),
        ("wall.L", rect(half, outer, floor, roof)),
        ("wall.R", rect(-outer, -half, floor, roof)),
    )
    return tuple((name, _finish([_sweep(alignment, stations, ring, rail)])) for name, ring in slabs)


def underpass_parts(
    family: StructureFamily, params: Mapping[str, float], layout: Layout
) -> tuple[tuple[str, StructureMesh], ...]:
    """An underpass box's bodies (T-257), each `(name, mesh)`: its `deck` slab under the track, its `wall.L`
    and `wall.R` and its `floor`, each along its centre line between its ends, and a `wing.<face>.<side>` at
    each corner of each face, splayed out from the centre line by `wing_splay_deg`."""
    culvert = layout.culvert
    if family.form != UNDERPASS or culvert is None:
        return ()
    direction = np.asarray(culvert.direction, dtype=np.float64)
    across = np.array([-direction[1], direction[0]])  # to the left of the centre line, as `_box` has it
    mid = np.asarray(culvert.end(0.5 * (culvert.u_left + culvert.u_right)))
    half_len = 0.5 * (culvert.u_left - culvert.u_right)
    half = 0.5 * params["clear_width_m"]
    wall = params["wall_thickness_m"]
    invert = culvert.invert_h
    soffit = invert + params["clear_height_m"]
    deck_top = soffit + params["deck_thickness_m"]
    bottom = invert - params["floor_thickness_m"]
    outer = half + wall
    parts = [
        ("deck", (-outer, outer, soffit, deck_top)),
        ("wall.L", (half, outer, invert, soffit)),
        ("wall.R", (-outer, -half, invert, soffit)),
        ("floor", (-outer, outer, bottom, invert)),
    ]
    out = []
    for name, (wa, wb, ha, hb) in parts:
        centre = mid + 0.5 * (wa + wb) * across
        out.append((name, _finish([_box(centre, direction, (half_len, 0.5 * (wb - wa)), ha, hb)])))
    out.extend((wing.name, _finish([_wing_box(wing)])) for wing in underpass_wings(params, culvert))
    return tuple(out)


def _triangles(meshes: Sequence[StructureMesh]) -> list[np.ndarray]:
    return [mesh.vertices.reshape(-1, 3, 3) for mesh in meshes if mesh.triangle_count]


def structure_mesh(
    family: StructureFamily, params: Mapping[str, float], alignment: Alignment, layout: Layout
) -> StructureMesh:
    """The triangles of a structure laid out by `layout`."""
    if family.kind == BRIDGE:
        return _finish(_bridge(family, params, alignment, layout))
    if family.kind == TUNNEL:
        portals = [mesh for _name, mesh in tunnel_portals(family, params, alignment, layout)]
        if family.form == CUT_AND_COVER:
            boxes = [mesh for _name, mesh in box_parts(family, params, alignment, layout)]
            return _finish(_triangles([*boxes, *portals]))
        return _finish([*_tunnel(family, params, alignment, layout), *_triangles(portals)])
    if family.kind == CULVERT and family.form == UNDERPASS:
        return _finish(_triangles([mesh for _name, mesh in underpass_parts(family, params, layout)]))
    if family.kind == CULVERT:
        return _finish(_culvert(family, layout))
    if family.kind == WALL and family.form == NOISE:
        return _finish([*_wall(params, alignment, layout), *_posts(params, alignment, layout)])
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
    family: StructureFamily,
    alignment: Alignment,
    layout: Layout,
    lo: float,
    hi: float,
    params: Mapping[str, float] | None = None,
) -> StructureMesh:
    """The lining of a tunnel from station `lo` to `hi`: its profile swept along the track at the crown's
    stations inside the range, and at both ends; with a `lining_thickness_m` in `params` a closed ring
    (T-269)."""
    crown = np.array([s for s, _h in layout.crown])
    stations = np.unique(np.concatenate([[lo], crown[(crown > lo) & (crown < hi)], [hi]]))
    return _finish(_lining(family, params or {}, alignment, stations))
