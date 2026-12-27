"""The building as the presentation and VR looks draw it (T-318): one surface with roofs, eaves and parapets.

The LOD1 walls and roofs of `buildings.py` stay as they are: they are measured, picked and exported. This
module makes a second surface, SHELL, from the same footprint, foot and roof. The ridge or the parapet's top
lies at the building's roof level, so the shell is as tall as the block it stands for; only the eaves reach
past the walls, by EAVES_M.

`roof_form` chooses the roof from the plan alone, and from the building's id where the plan allows more than
one. A plan of four corners that is near a rectangle, and narrow and low enough, takes a gabled or a hipped
roof. Every other plan takes a flat roof behind a parapet.

Each vertex carries four numbers the client's facade shader reads (the `facade` array, float32):

- on a wall: the metres along the wall from its middle, the metres above the ground floor's level, the wall's
  length (negative on the front, the wall the door is in), and the wall's height up to the eaves;
- on a roof: the metres along the eaves, the metres up the slope, 0, and a covering (COVER_*).
"""

from __future__ import annotations

import math
import zlib
from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import Enum

import numpy as np

SHELL = "shell"
SHELL_MATERIAL = "building_shell"

COVER_TILES = 1.0
COVER_FLAT = 2.0
COVER_EDGE = 3.0  # an eaves board, a parapet's cap and its inner side
COVER_CHIMNEY = 4.0

EAVES_M = 0.45  # how far a pitched roof reaches past the walls
ROOF_THICKNESS_M = 0.16
PITCHED_MAX_WIDTH_M = 15.0  # the short side of the widest plan that takes a pitched roof
PITCHED_MIN_WIDTH_M = 3.0
PITCHED_MAX_HEIGHT_M = 16.0
PITCHED_MIN_RECTANGULARITY = 0.93  # the plan's area over that of the box of its two directions
EAVES_MIN_M = 2.3  # the walls under a pitched roof are at least this high
PITCH_RANGE = (0.62, 0.95)  # the roof's rise over its run, by the building's id
RISE_MIN_M = 0.6
PARAPET_M = 0.55  # the parapet's height over the flat roof
PARAPET_WIDTH_M = 0.3
PARAPET_MIN_HEIGHT_M = 3.0
# Past this many vertices in a tile the rest of its buildings are plain blocks with a flat roof, and a shell
# of more than SHELL_MAX_BYTES is left out, so that a dense tile still fits one frame.
DETAILED_MAX_VERTICES = 100_000
SHELL_MAX_BYTES = 9 * 1024 * 1024
CHIMNEY_M = (0.55, 0.75, 0.45)  # its two sides, and its height over the ridge
EDGE_MARKS = [(0.0, 0.0, 0.0, COVER_EDGE)] * 4
CHIMNEY_MARKS = [(0.0, 0.0, 0.0, COVER_CHIMNEY)] * 4


class RoofForm(Enum):
    GABLED = "gabled"
    HIPPED = "hipped"
    FLAT = "flat"


Point = tuple[float, float, float]
Mark = tuple[float, float, float, float]
Ring = list[list[float]]


@dataclass
class ShellSurface:
    """The shell of a tile's buildings in project coordinates, with an index range per building. The faces are
    kept as plain numbers: a tile holds tens of thousands of them, each of four corners."""

    xyz: list[float] = field(default_factory=list)
    normals: list[float] = field(default_factory=list)
    facade: list[float] = field(default_factory=list)
    triangles: list[int] = field(default_factory=list)
    starts: list[int] = field(default_factory=list)

    @property
    def vertices(self) -> int:
        return len(self.xyz) // 3

    def begin_object(self) -> None:
        self.starts.append(len(self.triangles))

    def byte_count(self) -> int:
        """The bytes of the four arrays on the wire: 40 a vertex and 4 an index."""
        return 40 * self.vertices + 4 * len(self.triangles)

    def add_polygon(self, corners: Sequence[Point], marks: Sequence[Mark]) -> None:
        """One flat convex face: its corners counter-clockwise seen from outside, as a fan of clockwise
        triangles (Godot's front face), with the face's own normal."""
        normal = _normal_of(corners)
        if normal is None:
            return
        first = self.vertices
        for corner, mark in zip(corners, marks, strict=True):
            self.xyz.extend(corner)
            self.normals.extend(normal)
            self.facade.extend(mark)
        for k in range(1, len(corners) - 1):
            self.triangles.extend((first, first + k + 1, first + k))

    def add_flat(self, triangles: np.ndarray, height: float, cover: float) -> None:
        """Clockwise plan triangles (m, 3, 2) as a level surface at `height`."""
        plan = triangles.reshape(-1, 2)
        if len(plan) == 0:
            return
        first = self.vertices
        e0, n0 = plan[0]
        for east, north in plan.tolist():
            self.xyz.extend((east, north, height))
            self.normals.extend((0.0, 0.0, 1.0))
            self.facade.extend((east - e0, north - n0, 0.0, cover))
        self.triangles.extend(range(first, first + len(plan)))


def seed_of(building_id: str) -> tuple[float, float]:
    """Two values in [0, 1) that belong to the building's id alone, so its roof stays when others come or
    go."""
    value = zlib.crc32(building_id.encode("utf-8"))
    return (value & 0xFFFF) / 65536.0, (value >> 16) / 65536.0


def roof_form(
    polygons: Sequence[Sequence[np.ndarray]], height_m: float, building_id: str
) -> tuple[RoofForm, Ring | None]:
    """The roof of a plan (per polygon its rings, exterior first, as open (k, 2) arrays), and the plan's four
    corners, counter-clockwise from the start of a long side, for a pitched one."""
    corners = plan_corners(polygons)
    if corners is None or height_m > PITCHED_MAX_HEIGHT_M:
        return RoofForm.FLAT, None
    sides = _sides(corners)
    length, width = 0.5 * (sides[0] + sides[2]), 0.5 * (sides[1] + sides[3])
    if width > length:
        corners = corners[1:] + corners[:1]
        length, width = width, length
    if not PITCHED_MIN_WIDTH_M <= width <= PITCHED_MAX_WIDTH_M:
        return RoofForm.FLAT, None
    if height_m < EAVES_MIN_M + RISE_MIN_M:
        return RoofForm.FLAT, None
    choice, _pitch = seed_of(building_id)
    hipped_share = 0.65 if length < 1.25 * width else 0.3
    return (RoofForm.HIPPED if choice < hipped_share else RoofForm.GABLED), corners


def plan_corners(polygons: Sequence[Sequence[np.ndarray]]) -> Ring | None:
    """The four corners of a plan near a rectangle, counter-clockwise, or None for any other plan. A
    vertex that stands less than 0.25 m off the line of its neighbours is no corner."""
    if len(polygons) != 1 or len(polygons[0]) != 1 or not 4 <= len(polygons[0][0]) <= 24:
        return None
    corners = np.asarray(polygons[0][0], dtype=np.float64).tolist()
    while len(corners) > 4:
        offsets = [_offset(corners[k - 1], p, corners[k + 1 - len(corners)]) for k, p in enumerate(corners)]
        least = min(range(len(offsets)), key=offsets.__getitem__)
        if offsets[least] > 0.25:
            return None
        del corners[least]
    ways = [(q[0] - p[0], q[1] - p[1]) for p, q in zip(corners, corners[1:] + corners[:1], strict=True)]
    turns = [a[0] * b[1] - a[1] * b[0] for a, b in zip(ways, ways[1:] + ways[:1], strict=True)]
    if max(turns) < 0.0:
        corners, turns = corners[::-1], [-turn for turn in turns]
    sides = _sides(corners)
    if min(turns) <= 0.0 or min(sides) < 1.0:
        return None
    area = 0.25 * sum(turns)  # each corner's turn is twice the triangle its two sides span
    box = 0.25 * (sides[0] + sides[2]) * (sides[1] + sides[3])
    return corners if area >= PITCHED_MIN_RECTANGULARITY * box else None


def _sides(corners: Ring) -> list[float]:
    return [math.dist(p, q) for p, q in zip(corners, corners[1:] + corners[:1], strict=True)]


def add_building(
    surface: ShellSurface,
    building_id: str,
    polygons: Sequence[Sequence[np.ndarray]],
    roof_triangles: np.ndarray | None,
    levels: tuple[float, float, float],
) -> RoofForm:
    """Adds one building. `polygons` are its oriented rings (the solid on the left), `roof_triangles` its
    footprint's triangles, and `levels` the foot, the ground floor's level and the roof."""
    foot, ground, roof = levels
    surface.begin_object()
    plain = surface.vertices > DETAILED_MAX_VERTICES or sum(len(r) for p in polygons for r in p) > 500
    form, corners = (RoofForm.FLAT, None) if plain else roof_form(polygons, roof - ground, building_id)
    if corners is not None:
        _pitched(surface, form, corners, levels, seed_of(building_id)[1])
        return form
    rings = [[ring.tolist() for ring in rings] for rings in polygons]
    front = _front_of(rings[0][0])
    for p, polygon in enumerate(rings):
        for r, ring in enumerate(polygon):
            for k, start in enumerate(ring):
                is_front = (p, r, k) == (0, 0, front)
                _wall(surface, start, ring[(k + 1) % len(ring)], (foot, ground, roof), is_front)
    if roof_triangles is not None:
        inner = None if plain or roof - ground < PARAPET_MIN_HEIGHT_M else _insets(rings, PARAPET_WIDTH_M)
        if inner is None:
            surface.add_flat(roof_triangles, roof, COVER_FLAT)
        else:
            surface.add_flat(roof_triangles, roof - PARAPET_M, COVER_FLAT)
            _parapet(surface, inner, roof)
    return form


# --- the walls ----------------------------------------------------------------------------------------------


def _wall(
    surface: ShellSurface,
    a: Sequence[float],
    b: Sequence[float],
    levels: tuple[float, float, float],
    front: bool,
    gable: float | None = None,
) -> None:
    """The wall from `a` to `b`, with the solid on its left, so the outside is on its right; `levels` are its
    foot, the ground floor's level and its top, and `gable` is the level of the point over its middle."""
    foot, ground, top = levels
    length = math.hypot(b[0] - a[0], b[1] - a[1])
    if length < 1e-6:
        return
    half, signed, tall = 0.5 * length, -length if front else length, top - ground
    corners = [(a[0], a[1], foot), (b[0], b[1], foot), (b[0], b[1], top)]
    marks = [
        (-half, foot - ground, signed, tall),
        (half, foot - ground, signed, tall),
        (half, tall, signed, tall),
    ]
    if gable is not None:
        corners.append((0.5 * (a[0] + b[0]), 0.5 * (a[1] + b[1]), gable))
        marks.append((0.0, gable - ground, signed, tall))
    corners.append((a[0], a[1], top))
    marks.append((-half, tall, signed, tall))
    surface.add_polygon(corners, marks)


def _front_of(ring: list[list[float]]) -> int:
    """The index of the ring's longest edge: the side the door is in, since the data name no street."""
    lengths = [round(math.dist(p, ring[(k + 1) % len(ring)]), 3) for k, p in enumerate(ring)]
    return lengths.index(max(lengths))


# --- the pitched roofs --------------------------------------------------------------------------------------


def _pitched(
    surface: ShellSurface,
    form: RoofForm,
    corners: Ring,
    levels: tuple[float, float, float],
    seed: float,
) -> None:
    """The walls and the roof of a plan of four corners, whose first and third sides are the long ones."""
    foot, ground, roof = levels
    a, b, c, d = corners
    ux, uy = 0.5 * (b[0] - a[0] + c[0] - d[0]), 0.5 * (b[1] - a[1] + c[1] - d[1])
    length = math.hypot(ux, uy)
    ux, uy = ux / length, uy / length  # along the ridge; (-uy, ux) points from a-b to c-d
    half = 0.25 * (math.dist(b, c) + math.dist(a, d))
    rise = min(
        half * (PITCH_RANGE[0] + (PITCH_RANGE[1] - PITCH_RANGE[0]) * seed), roof - ground - EAVES_MIN_M
    )
    rise = max(rise, RISE_MIN_M)
    eaves, gabled = roof - rise, form is RoofForm.GABLED
    for k, (start, end) in enumerate([(a, b), (b, c), (c, d), (d, a)]):
        _wall(surface, start, end, (foot, ground, eaves), k == 0, roof if gabled and k % 2 == 1 else None)

    def moved(p: Sequence[float], along: float, across: float) -> tuple[float, float]:
        return p[0] + along * ux - across * uy, p[1] + along * uy + across * ux

    # The covering: the plan grown by the eaves, its edge lower by the slope's fall over them.
    over = EAVES_M
    low, top = eaves - over * rise / half + ROOF_THICKNESS_M, roof + ROOF_THICKNESS_M
    west, east = [0.5 * (a[i] + d[i]) for i in (0, 1)], [0.5 * (b[i] + c[i]) for i in (0, 1)]
    inset = -over if gabled else min(half, 0.5 * length - 0.05)
    r0, r1 = (*moved(west, inset, 0.0), top), (*moved(east, -inset, 0.0), top)
    e0, e1 = (*moved(a, -over, -over), low), (*moved(b, over, -over), low)
    e2, e3 = (*moved(c, over, over), low), (*moved(d, -over, over), low)
    slope, span = math.hypot(half + over, top - low), length + 2.0 * over
    tiles = COVER_TILES
    run = over + inset
    long_marks = [(0.0, 0.0, 0.0, tiles), (span, 0.0, 0.0, tiles)]
    long_marks += [(span - run, slope, 0.0, tiles), (run, slope, 0.0, tiles)]
    surface.add_polygon([e0, e1, r1, r0], long_marks)
    surface.add_polygon([e2, e3, r0, r1], long_marks)
    if not gabled:
        wide = 2.0 * (half + over)
        end_marks = [(0.0, 0.0, 0.0, tiles), (wide, 0.0, 0.0, tiles), (0.5 * wide, slope, 0.0, tiles)]
        surface.add_polygon([e1, e2, r1], end_marks)
        surface.add_polygon([e3, e0, r0], end_marks)
        rims = [(e0, e1), (e1, e2), (e2, e3), (e3, e0)]
    else:
        rims = [(e0, e1), (e2, e3), (e1, r1), (r1, e2), (e3, r0), (r0, e0)]
    for p, q in rims:
        lower = [(p[0], p[1], p[2] - ROOF_THICKNESS_M), (q[0], q[1], q[2] - ROOF_THICKNESS_M)]
        surface.add_polygon([*lower, q, p], EDGE_MARKS)
    if seed < 0.8 and length > 5.0 and rise > 1.0:
        middle = moved(west, (0.32 + 0.36 * seed) * length, 0.36 * half)
        x, y = 0.5 * CHIMNEY_M[0], 0.5 * CHIMNEY_M[1]
        plan = [moved(middle, sx * x, sy * y) for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        base, cap = eaves + 0.4 * rise, top + CHIMNEY_M[2]
        for k, p in enumerate(plan):
            q = plan[(k + 1) % 4]
            surface.add_polygon([(*p, base), (*q, base), (*q, cap), (*p, cap)], CHIMNEY_MARKS)
        surface.add_polygon([(*p, cap) for p in plan], CHIMNEY_MARKS)


# --- the flat roof ------------------------------------------------------------------------------------------


def _insets(polygons: list[list[Ring]], width: float) -> list[tuple[Ring, Ring]] | None:
    """Each ring with the ring `width` inside the solid, corner for corner, or None where the plan is too
    narrow for one: an edge would turn round."""
    out: list[tuple[Ring, Ring]] = []
    for ring in (ring for rings in polygons for ring in rings):
        ring = [p for k, p in enumerate(ring) if math.dist(p, ring[k - 1]) > 0.02]
        count = len(ring)
        ways = []
        for k, p in enumerate(ring):
            q = ring[(k + 1) % count]
            size = math.dist(p, q)
            ways.append(((q[0] - p[0]) / size, (q[1] - p[1]) / size, size))
        inner = []
        for k, p in enumerate(ring):
            (ax, ay, _), (bx, by, _) = ways[k - 1], ways[k]
            share = 1.0 + ax * bx + ay * by
            if share < 0.2:  # a corner so sharp that its inset runs far into the plan
                return None
            inner.append([p[0] - width * (ay + by) / share, p[1] + width * (ax + bx) / share])
        for k, (wx, wy, _size) in enumerate(ways):
            p, q = inner[k], inner[(k + 1) % count]
            if (q[0] - p[0]) * wx + (q[1] - p[1]) * wy < 2.0 * width:
                return None
        out.append((ring, inner))
    return out


def _parapet(surface: ShellSurface, rings: list[tuple[Ring, Ring]], roof: float) -> None:
    """The parapet's cap, and its inner side down to the sunk roof."""
    floor = roof - PARAPET_M
    for outer, inner in rings:
        for k, a in enumerate(outer):
            b, p, q = outer[(k + 1) % len(outer)], inner[k], inner[(k + 1) % len(outer)]
            surface.add_polygon([(*a, roof), (*b, roof), (*q, roof), (*p, roof)], EDGE_MARKS)
            surface.add_polygon([(*q, floor), (*p, floor), (*p, roof), (*q, roof)], EDGE_MARKS)


# --- small geometry -----------------------------------------------------------------------------------------


def _offset(before: Sequence[float], at: Sequence[float], after: Sequence[float]) -> float:
    """How far `at` stands off the line through its neighbours, in metres."""
    line = (after[0] - before[0], after[1] - before[1])
    length = math.hypot(line[0], line[1])
    if length < 1e-9:
        return 0.0
    return abs(line[0] * (at[1] - before[1]) - line[1] * (at[0] - before[0])) / length


def _normal_of(corners: Sequence[Point]) -> Point | None:
    """The unit normal of a face whose corners run counter-clockwise seen from outside (Newell's sum), or None
    for a face without area."""
    x = y = z = 0.0
    ax, ay, az = corners[-1]
    e0, n0 = ax, ay  # sums of large project coordinates would lose the small ones
    ax, ay = 0.0, 0.0
    for east, north, height in corners:
        bx, by = east - e0, north - n0
        x += (ay - by) * (az + height)
        y += (az - height) * (ax + bx)
        z += (ax - bx) * (ay + by)
        ax, ay, az = bx, by, height
    size = math.sqrt(x * x + y * y + z * z)
    return None if size < 1e-9 else (x / size, y / size, z / size)
