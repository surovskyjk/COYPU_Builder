"""What a cross-section sheet draws of a structure (T-257): its outline in the section plane at a station.

`section_outline` gives `(kind, ring)` pairs, each ring a closed `(offset, height)` polygon (offset left
positive, heights absolute), and `kind` the plan kind it is drawn as, so its layer is `structure.<kind>`:

- **Noise wall** (`noise_wall`): its panel, from its foot on the section's earthworks datum (the formation or
  the slope beyond its crest) to `height_m` above, `thickness_m` thick behind its face at `offset_m`.
- **Cut-and-cover** (`box`): inside its cleared range, the box's outer and inner rectangles about the rail.
- **Tunnel portal** (`portal`): in a portal's approach, the headwall seen beyond the section, its outline and
  its opening (the tunnel's inside).
- **Underpass** (`box`): within half its outer width of its crossing station, its deck slab and its floor
  across the section from end to end, as a cut along its centre line shows them.

Any other structure, and a station a structure does not reach, gives nothing.

`section_parts` (T-262, contract 3) gives what the app's cross-section view draws of a structure: one closed
polygon per part cut by the section plane, each with its part name and material code (`SectionPart`):

- **Bridge**: its `deck`, the family's polyline at the formation (the rail less `formation_depth_m`) over its
  whole range; a `pier` from its foot (the foundation's) to the soffit within half the pier's width of its
  station, as wide as the pier is long; an `abutment` wall within its thickness of its inner face.
- **Bored tunnel**: its `lining`, the family's profile at the rail, inside the lining's range (the crown's
  stations). A family that gives no `lining_thickness_m` gives the profile's face only, so the polygon is the
  lining's face. With it (T-269) the lining is a ring, the face and the face offset outwards by the thickness
  (`family.lining_rings`), given as two `lining` parts, its halves either side of the face's middle, each a
  simple polygon the client fills as it fills any other.
- **Cut-and-cover**: inside its cleared range, its `roof`, `floor` and two walls (`wall.L`, `wall.R`), and its
  `backfill` from the roof up to the section's ground across the box's width, where the ground is above it.
- **Tunnel portals** (T-269), of either form: within a headwall's thickness out from its station, its
  `headwall`, its outline about the tunnel's opening with the opening (the inside's bounding box, as the mesh
  leaves it open) a notch from its foot, at the rail of the headwall's station as the mesh stands it; and
  where the section's line crosses a wing wall's footprint (`layout.wings`), a `wing.L` or `wing.R` part, from
  the crossing's one side to its other at the wing's offset there, from its foot to its top.
- **Underpass**: its `deck` and `floor` slabs, as `section_outline` draws them, and its wing walls as a
  tunnel's are cut.
- **Culvert** (T-269): within half its opening's width of its centre line, its `barrel`, cut along that line
  as the underpass's slabs are, from end to end: a box opening's full height, a pipe's chord at the section's
  distance from its axis.
- **Noise wall**: its `panel`; **retaining wall**: its `wall`, from its foot to its top at its face, its
  thickness behind it.

Every part is concrete (`concrete`) but the backfill (`backfill`). A station a structure does not reach gives
nothing. Wing walls and headwalls stand outside a tunnel's own range, and a culvert's barrel and an
underpass's wings outside a culvert's: `section_reach` gives the stations a section must be asked at for a
structure's parts.

`track_bed_on_deck` (T-269, contract 3) is what the app's section draws of the track on a bridge's deck:
`deck_top_at` gives the deck's top where a bridge removes the earthworks, and the section keeps only its track
bed there.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Final

import numpy as np

from coypu_design.sections.evaluate import STATION_TOL_M, CrossSection, earthwork_datum
from coypu_design.structures.earthworks import cleared_range
from coypu_design.structures.family import (
    WING_LENGTH,
    StructureFamily,
    crown_of,
    deck_of,
    inner_profile,
    lining_rings,
)
from coypu_design.structures.layout import Layout, WingWall
from coypu_design.structures.mesh import ABUTMENT_THICKNESS_M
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

NOISE_WALL_KIND = "noise_wall"
BOX_KIND = "box"
PORTAL_KIND = "portal"

Outline = tuple[tuple[str, np.ndarray], ...]


def _rect(y0: float, y1: float, h0: float, h1: float) -> np.ndarray:
    lo, hi = min(y0, y1), max(y0, y1)
    return np.array([(lo, h0), (hi, h0), (hi, h1), (lo, h1)], dtype=np.float64)


def _rail_at(family: StructureFamily, params: Mapping[str, float], layout: Layout, station: float) -> float:
    """The rail's height at `station`, from the crown line less the crown's height above the rail."""
    if not layout.crown:
        return math.nan
    stations = np.array([s for s, _h in layout.crown], dtype=np.float64)
    heights = np.array([h for _s, h in layout.crown], dtype=np.float64)
    return float(np.interp(station, stations, heights)) - crown_of(family, params)


def _datum_at(section: CrossSection, offset: float) -> float:
    xs, hs = earthwork_datum(section)
    if len(xs) == 0:
        return math.nan
    order = np.argsort(xs, kind="stable")
    return float(np.interp(offset, xs[order], hs[order]))


def _noise_wall(
    params: Mapping[str, float], layout: Layout, station: float, section: CrossSection
) -> Outline:
    side = 1.0 if params["side"] > 0 else -1.0
    face = side * params["offset_m"]
    foot = _datum_at(section, face)
    if not math.isfinite(foot) and len(layout.wall) >= 1:
        stations = np.array([row.station for row in layout.wall], dtype=np.float64)
        feet = np.array([row.bottom_h for row in layout.wall], dtype=np.float64)
        foot = float(np.interp(station, stations, feet))
    if not math.isfinite(foot):
        return ()
    back = face + side * params["thickness_m"]
    return ((NOISE_WALL_KIND, _rect(face, back, foot, foot + params["height_m"])),)


def _box(family: StructureFamily, params: Mapping[str, float], layout: Layout, station: float) -> Outline:
    rail = _rail_at(family, params, layout, station)
    if not math.isfinite(rail):
        return ()
    half = 0.5 * params["inner_width_m"]
    outer = half + params["wall_thickness_m"]
    floor = rail - params["floor_depth_m"]
    roof = floor + params["inner_height_m"]
    return (
        (
            BOX_KIND,
            _rect(-outer, outer, floor - params["floor_thickness_m"], roof + params["roof_thickness_m"]),
        ),
        (BOX_KIND, _rect(-half, half, floor, roof)),
    )


def _portal(family: StructureFamily, params: Mapping[str, float], layout: Layout, at: float) -> Outline:
    rail = _rail_at(family, params, layout, at)
    if not math.isfinite(rail):
        return ()
    inside = inner_profile(family, params)
    low = min(z for _y, z in inside)
    half = 0.5 * params["headwall_width_m"]
    outline = _rect(-half, half, rail + low, rail + params["headwall_height_m"])
    opening = np.array([(y, rail + z) for y, z in inside], dtype=np.float64)
    return ((PORTAL_KIND, outline), (PORTAL_KIND, opening))


def _underpass(params: Mapping[str, float], layout: Layout, station: float) -> Outline:
    culvert = layout.culvert
    if culvert is None:
        return ()
    cos = math.cos(culvert.skew_rad)
    outer = 0.5 * params["clear_width_m"] + params["wall_thickness_m"]
    if abs(station - culvert.station) > outer / max(cos, 1e-9):
        return ()
    right, left = culvert.u_right * cos, culvert.u_left * cos
    invert = culvert.invert_h
    soffit = invert + params["clear_height_m"]
    deck = soffit + params["deck_thickness_m"]
    bottom = invert - params["floor_thickness_m"]
    return (
        (BOX_KIND, _rect(right, left, soffit, deck)),
        (BOX_KIND, _rect(right, left, bottom, invert)),
    )


def section_outline(
    family: StructureFamily,
    params: Mapping[str, float],
    layout: Layout,
    station: float,
    section: CrossSection,
) -> Outline:
    """The outline of a structure laid out by `layout` in the section at `station` (the module docstring)."""
    if family.kind == WALL and family.form == NOISE:
        if layout.s_from - 1e-9 <= station <= layout.s_to + 1e-9:
            return _noise_wall(params, layout, station, section)
        return ()
    if family.kind == TUNNEL:
        if family.form == CUT_AND_COVER and layout.cleared is not None:
            lo, hi = layout.cleared
            if lo <= station <= hi:
                return _box(family, params, layout, station)
        for (outer, inner), (headwall, _outward) in zip(layout.portals, layout.headwalls, strict=False):
            if min(outer, inner) <= station <= max(outer, inner):
                return _portal(family, params, layout, headwall)
        return ()
    if family.form == UNDERPASS:
        return _underpass(params, layout, station)
    return ()


def draws_in_section(family: StructureFamily, params: Mapping[str, float]) -> bool:
    """Whether `section_outline` can give anything for a structure of `family`."""
    if family.kind == WALL:
        return family.form == NOISE
    if family.kind == TUNNEL:
        return family.form == CUT_AND_COVER or family.has_headwalls(params)
    return family.form == UNDERPASS


# --- the parts the app's cross-section view draws (T-262, contract 3) ---------------------------------------

CONCRETE: Final = "concrete"
BACKFILL: Final = "backfill"
EDGE_TOLERANCE_M: Final = 1e-9


@dataclass(frozen=True, eq=False)
class SectionPart:
    """One part of a structure cut by the section plane: its name, its material code and its closed ring of
    `(offset, height)` points, offset left positive and heights absolute, the first point not repeated."""

    part: str
    material: str
    ring: np.ndarray


def _within(station: float, lo: float, hi: float) -> bool:
    return min(lo, hi) - EDGE_TOLERANCE_M <= station <= max(lo, hi) + EDGE_TOLERANCE_M


def _bridge_parts(
    family: StructureFamily, params: Mapping[str, float], alignment: Alignment, layout: Layout, station: float
) -> list[SectionPart]:
    if not layout.soffit or not _within(station, layout.soffit[0][0], layout.soffit[-1][0]):
        return []
    rail = float(alignment.vertical.elevation(np.array([station]))[0])
    formation = rail - params["formation_depth_m"]
    deck = deck_of(family, params)
    parts = [SectionPart("deck", CONCRETE, np.array([(y, formation + z) for y, z in deck], dtype=np.float64))]
    half_length = 0.5 * family.pier_length_m
    for pier in layout.piers:
        if abs(station - pier.station) <= 0.5 * family.pier_width_m and math.isfinite(pier.bottom_h):
            parts.append(
                SectionPart("pier", CONCRETE, _rect(-half_length, half_length, pier.bottom_h, pier.top_h))
            )
    if deck:
        across = [y for y, _z in deck]
        right, left = min(across), max(across)
        for face, sign in zip(layout.abutment_faces, (-1.0, 1.0), strict=False):
            if math.isfinite(face.bottom_h) and _within(
                station, face.station, face.station + sign * ABUTMENT_THICKNESS_M
            ):
                parts.append(SectionPart("abutment", CONCRETE, _rect(right, left, face.bottom_h, face.top_h)))
    return parts


def _chain(points: Sequence[tuple[float, float]], middle: float, below: bool) -> list[tuple[float, float]]:
    """The run of a closed polygon on one side of the line `y = middle` (below it when `below`), in the
    polygon's order, from where it enters that side to where it leaves, both crossings included."""
    count = len(points)
    inside = [(y < middle) == below for y, _z in points]

    def crossing(a: tuple[float, float], b: tuple[float, float]) -> tuple[float, float]:
        t = (middle - a[0]) / (b[0] - a[0])
        return (middle, a[1] + t * (b[1] - a[1]))

    start = next(k for k in range(count) if not inside[k] and inside[(k + 1) % count])
    out = [crossing(points[start], points[(start + 1) % count])]
    k = (start + 1) % count
    while inside[k]:
        out.append(points[k])
        k = (k + 1) % count
    out.append(crossing(points[k - 1], points[k]))
    return out


def _crosses_twice(points: Sequence[tuple[float, float]], middle: float) -> bool:
    sides = [y < middle for y, _z in points]
    return sum(a != b for a, b in zip(sides, [*sides[1:], sides[0]], strict=True)) == 2


def _distinct(points: list[tuple[float, float]]) -> np.ndarray:
    kept = [p for k, p in enumerate(points) if k == 0 or p != points[k - 1]]
    if len(kept) > 1 and kept[0] == kept[-1]:
        kept.pop()
    return np.array(kept, dtype=np.float64)


def ring_halves(
    face: Sequence[tuple[float, float]], outer: Sequence[tuple[float, float]]
) -> tuple[np.ndarray, np.ndarray] | None:
    """The ring between two counter-clockwise polygons, `outer` around `face`, as its two halves either side
    of the line through the middle of the face's across extent: each the outer polygon's run on that side,
    then the face's run back. None where either polygon crosses that line other than twice."""
    across = [y for y, _z in face]
    middle = 0.5 * (min(across) + max(across))
    if not (_crosses_twice(face, middle) and _crosses_twice(outer, middle)):
        return None
    halves = []
    for below in (True, False):
        ring = [*_chain(outer, middle, below), *_chain(face, middle, below)[::-1]]
        halves.append(_distinct(ring))
    return halves[0], halves[1]


def _lining(
    family: StructureFamily, params: Mapping[str, float], alignment: Alignment, layout: Layout, station: float
) -> list[SectionPart]:
    if (
        not layout.crown
        or not family.profile
        or not _within(station, layout.crown[0][0], layout.crown[-1][0])
    ):
        return []
    rail = float(alignment.vertical.elevation(np.array([station]))[0])
    face, outer = lining_rings(family, params)
    halves = None if outer is None else ring_halves(face, outer)
    if halves is None:
        ring = np.array([(y, rail + z) for y, z in family.profile], dtype=np.float64)
        return [SectionPart("lining", CONCRETE, ring)]
    return [SectionPart("lining", CONCRETE, half + np.array([0.0, rail])) for half in halves]


def _headwalls(
    family: StructureFamily, params: Mapping[str, float], alignment: Alignment, layout: Layout, station: float
) -> list[SectionPart]:
    """The headwall a section within its thickness cuts: its outline, the opening a notch from its foot."""
    if not layout.headwalls:
        return []
    inside = inner_profile(family, params)
    ys = [y for y, _z in inside]
    zs = [z for _y, z in inside]
    half = 0.5 * params["headwall_width_m"]
    top = params["headwall_height_m"]
    thick = params["headwall_thickness_m"]
    y0, y1 = max(min(ys), -half), min(max(ys), half)
    z0, z1 = min(zs), min(max(zs), top)
    parts = []
    for at, outward in layout.headwalls:
        if not _within(station, at, at + outward * thick):
            continue
        rail = float(alignment.vertical.elevation(np.array([at]))[0])
        notch = [(-half, z0), (y0, z0), (y0, z1), (y1, z1), (y1, z0), (half, z0), (half, top), (-half, top)]
        parts.append(SectionPart("headwall", CONCRETE, _distinct([(y, rail + z) for y, z in notch])))
    return parts


def _wing_cut(wing: WingWall, point: np.ndarray, across: np.ndarray) -> tuple[float, float] | None:
    """Where the section line `point + t * across` crosses a wing wall's footprint, as `(t0, t1)`; None
    where it misses it."""
    lo, hi = -math.inf, math.inf
    centre = np.asarray(wing.centre, dtype=np.float64)
    direction = np.asarray(wing.direction, dtype=np.float64)
    normal = np.array([-direction[1], direction[0]])
    for axis, half in ((direction, wing.half_length), (normal, wing.half_thickness)):
        base = float((point - centre) @ axis)
        rate = float(across @ axis)
        if abs(rate) < 1e-12:
            if abs(base) > half:
                return None
            continue
        a, b = (-half - base) / rate, (half - base) / rate
        lo, hi = max(lo, min(a, b)), min(hi, max(a, b))
    if not hi - lo > EDGE_TOLERANCE_M:
        return None
    return lo, hi


def _wings(layout: Layout, alignment: Alignment, station: float) -> list[SectionPart]:
    """The wing walls the section line at `station` crosses, each as `wing.<side>`."""
    if not layout.wings:
        return []
    at = np.array([station])
    point = np.asarray(alignment.horizontal.point(at)[0], dtype=np.float64)
    heading = float(alignment.horizontal.heading(at)[0])
    across = np.array([-math.sin(heading), math.cos(heading)])
    parts = []
    for wing in layout.wings:
        cut = _wing_cut(wing, point, across)
        if cut is not None:
            parts.append(SectionPart(f"wing.{wing.side}", CONCRETE, _rect(*cut, wing.foot_h, wing.top_h)))
    return parts


def _barrel(family: StructureFamily, params: Mapping[str, float], layout: Layout, station: float):
    """A culvert's barrel cut along its centre line, within half its opening's width of it."""
    culvert, opening = layout.culvert, family.opening
    if culvert is None or opening is None:
        return []
    cos = math.cos(culvert.skew_rad)
    distance = abs(station - culvert.station) * cos
    half = 0.5 * opening.width_m
    if distance > half + EDGE_TOLERANCE_M:
        return []
    low, high = culvert.invert_h, culvert.invert_h + opening.height_m
    if opening.shape == PIPE:
        chord = math.sqrt(max(half * half - distance * distance, 0.0))
        if chord <= EDGE_TOLERANCE_M:
            return []
        low, high = culvert.invert_h + half - chord, culvert.invert_h + half + chord
    right, left = culvert.u_right * cos, culvert.u_left * cos
    return [SectionPart("barrel", CONCRETE, _rect(right, left, low, high))]


def _ground_between(section: CrossSection, lo: float, hi: float) -> tuple[np.ndarray, np.ndarray]:
    xs = np.asarray(section.ground_offset, dtype=np.float64)
    hs = np.asarray(section.ground_height, dtype=np.float64)
    keep = np.isfinite(xs) & np.isfinite(hs)
    xs, hs = xs[keep], hs[keep]
    if len(xs) < 2 or xs.min() > lo or xs.max() < hi:
        return np.empty(0), np.empty(0)
    order = np.argsort(xs, kind="stable")
    xs, hs = xs[order], hs[order]
    inner = (xs > lo) & (xs < hi)
    at = np.concatenate([[lo], xs[inner], [hi]])
    return at, np.interp(at, xs, hs)


def _cut_and_cover(
    family: StructureFamily,
    params: Mapping[str, float],
    layout: Layout,
    station: float,
    section: CrossSection,
) -> list[SectionPart]:
    rail = _rail_at(family, params, layout, station)
    if not math.isfinite(rail):
        return []
    half = 0.5 * params["inner_width_m"]
    outer = half + params["wall_thickness_m"]
    floor = rail - params["floor_depth_m"]
    roof = floor + params["inner_height_m"]
    top = roof + params["roof_thickness_m"]
    parts = [
        SectionPart("roof", CONCRETE, _rect(-outer, outer, roof, top)),
        SectionPart("floor", CONCRETE, _rect(-outer, outer, floor - params["floor_thickness_m"], floor)),
        SectionPart("wall.L", CONCRETE, _rect(half, outer, floor, roof)),
        SectionPart("wall.R", CONCRETE, _rect(-outer, -half, floor, roof)),
    ]
    at, ground = _ground_between(section, -outer, outer)
    if len(at) and float(np.max(ground)) > top + EDGE_TOLERANCE_M:
        upper = np.maximum(ground, top)
        ring = [(-outer, top), (outer, top), *zip(at[::-1].tolist(), upper[::-1].tolist(), strict=True)]
        parts.append(SectionPart(BACKFILL, BACKFILL, np.array(ring, dtype=np.float64)))
    return parts


def _retaining(params: Mapping[str, float], layout: Layout, station: float) -> list[SectionPart]:
    if len(layout.wall) < 2 or not _within(station, layout.wall[0].station, layout.wall[-1].station):
        return []
    stations = np.array([row.station for row in layout.wall], dtype=np.float64)

    def at(values: list[float]) -> float:
        return float(np.interp(station, stations, np.array(values, dtype=np.float64)))

    face = at([row.offset for row in layout.wall])
    bottom, top = at([row.bottom_h for row in layout.wall]), at([row.top_h for row in layout.wall])
    if not (math.isfinite(face) and math.isfinite(bottom) and math.isfinite(top)):
        return []
    back = face + float(params["side"]) * params["thickness_m"]
    return [SectionPart("wall", CONCRETE, _rect(face, back, bottom, top))]


def section_parts(
    family: StructureFamily,
    params: Mapping[str, float],
    layout: Layout,
    alignment: Alignment,
    station: float,
    section: CrossSection,
) -> tuple[SectionPart, ...]:
    """The parts of a structure laid out by `layout` that the section at `station` cuts (the module
    docstring), in a fixed order per kind."""
    if family.kind == BRIDGE:
        return tuple(_bridge_parts(family, params, alignment, layout, station))
    if family.kind == TUNNEL:
        portals = [
            *_headwalls(family, params, alignment, layout, station),
            *_wings(layout, alignment, station),
        ]
        if family.form == CUT_AND_COVER:
            if layout.cleared is not None and _within(station, *layout.cleared):
                return tuple([*_cut_and_cover(family, params, layout, station, section), *portals])
            return tuple(portals)
        return tuple([*_lining(family, params, alignment, layout, station), *portals])
    if family.kind == WALL:
        if family.form == NOISE:
            if not _within(station, layout.s_from, layout.s_to):
                return ()
            return tuple(
                SectionPart("panel", CONCRETE, ring)
                for _kind, ring in _noise_wall(params, layout, station, section)
            )
        return tuple(_retaining(params, layout, station))
    if family.form == UNDERPASS:
        slabs = [
            SectionPart(name, CONCRETE, ring)
            for name, (_kind, ring) in zip(
                ("deck", "floor"), _underpass(params, layout, station), strict=False
            )
        ]
        return tuple([*slabs, *_wings(layout, alignment, station)])
    if family.kind == CULVERT:
        return tuple(_barrel(family, params, layout, station))
    return ()


REACH_SLACK_M: Final = 1.0
"""How far `section_reach` reaches beyond what a structure's parameters place, for a curved track."""


def section_reach(
    family: StructureFamily, params: Mapping[str, float], s_from: float, s_to: float
) -> tuple[float, float]:
    """The stations at which a section can cut a structure placed over `[s_from, s_to]` (T-269): its range,
    widened for a tunnel's headwalls and wing walls beyond its portals, and for a culvert to its barrel
    about its crossing station (an underpass with wing walls to every station: they stand at its ends,
    which only its layout places)."""
    if family.kind == TUNNEL and family.has_headwalls(params):
        beyond = 2.0 * params["headwall_thickness_m"] + float(params.get(WING_LENGTH, 0.0)) + REACH_SLACK_M
        portal = params["portal_length_m"]
        return min(s_from, s_from + portal - beyond), max(s_to, s_to - portal + beyond)
    if family.kind == CULVERT:
        if family.form == UNDERPASS and float(params.get(WING_LENGTH, 0.0)) > 0.0:
            return -math.inf, math.inf
        cos = max(math.cos(math.radians(params["skew_deg"])), 1e-9)
        if family.form == UNDERPASS:
            half = 0.5 * params["clear_width_m"] + params["wall_thickness_m"]
        else:
            half = 0.5 * (family.opening.width_m if family.opening is not None else 0.0)
        middle = 0.5 * (s_from + s_to)
        reach = half / cos + REACH_SLACK_M
        return min(s_from, middle - reach), max(s_to, middle + reach)
    return s_from, s_to


# --- the track bed on a bridge's deck (T-269, contract 3) ---------------------------------------------------

TRACK_PLANE: Final = "track"


def deck_top_at(
    family: StructureFamily,
    params: Mapping[str, float],
    alignment: Alignment,
    s_from: float,
    s_to: float,
    station: float,
) -> float | None:
    """The top of a bridge's deck at `station` where the bridge removes the earthworks (strictly inside its
    cleared range, as `Clearance.holds` has it): the rail less the family's `formation_depth_m`, as
    `section_parts` lays the deck. None for another structure or another station."""
    if family.kind != BRIDGE:
        return None
    cleared = cleared_range(family, params, s_from, s_to)
    if cleared is None or not cleared[0] + STATION_TOL_M < station < cleared[1] - STATION_TOL_M:
        return None
    rail = float(alignment.vertical.elevation(np.array([station]))[0])
    return rail - params["formation_depth_m"]


def _groups(count: int, links: np.ndarray) -> list[int]:
    parent = list(range(count))

    def root(k: int) -> int:
        while parent[k] != k:
            parent[k] = parent[parent[k]]
            k = parent[k]
        return k

    for a, b in links.tolist():
        parent[root(a)] = root(b)
    return [root(k) for k in range(count)]


def track_bed_on_deck(section: CrossSection, deck_top_h: float) -> CrossSection:
    """`section` as it is drawn on a bridge's deck whose top is `deck_top_h` (T-269, contract 3): only its
    track bed, the points on the `track` plane (the rails, the sleepers and the ballast with its shoulders)
    and the links between them, so no formation, sub-ballast, cess or earthworks layer shows over the deck.
    The ballast's base meets the deck: in each run of linked track points, the lowest point (its toe) moves
    along its link from the point above it to the deck's top, or straight onto it where that point is not
    above the deck. The ground, the areas and the flags stay as they are."""
    keep = [k for k, plane in enumerate(section.plane) if plane == TRACK_PLANE]
    index = {old: new for new, old in enumerate(keep)}
    links = np.asarray(section.links, dtype=np.int64).reshape(-1, 2)
    kept = [j for j, (a, b) in enumerate(links.tolist()) if a in index and b in index]
    new_links = np.array([(index[int(links[j, 0])], index[int(links[j, 1])]) for j in kept], dtype=np.int32)
    new_links = new_links.reshape(-1, 2)
    offset = np.asarray(section.offset, dtype=np.float64)[keep].copy()
    height = np.asarray(section.height, dtype=np.float64)[keep].copy()
    groups = _groups(len(keep), new_links)
    for group in sorted({groups[a] for a, _b in new_links.tolist()}):
        members = [k for k in range(len(keep)) if groups[k] == group]
        toe = min(members, key=lambda k: (height[k], k))
        neighbours = [b if a == toe else a for a, b in new_links.tolist() if toe in (a, b)]
        if not neighbours:
            continue
        above = max(neighbours, key=lambda k: (height[k], -k))
        if height[above] > deck_top_h and height[above] != height[toe]:
            t = (deck_top_h - height[above]) / (height[toe] - height[above])
            offset[toe] = offset[above] + t * (offset[toe] - offset[above])
        height[toe] = deck_top_h
    return replace(
        section,
        offset=offset,
        height=height,
        code=tuple(section.code[k] for k in keep),
        key=tuple(section.key[k] for k in keep),
        plane=tuple(section.plane[k] for k in keep),
        links=new_links,
        link_code=tuple(section.link_code[j] for j in kept),
        link_key=tuple(section.link_key[j] for j in kept),
    )
