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
  stations). The family gives the profile's face and no thickness, so the polygon is the lining's face.
- **Cut-and-cover**: inside its cleared range, its `roof`, `floor` and two walls (`wall.L`, `wall.R`), and its
  `backfill` from the roof up to the section's ground across the box's width, where the ground is above it.
- **Underpass**: its `deck` and `floor` slabs, as `section_outline` draws them.
- **Noise wall**: its `panel`; **retaining wall**: its `wall`, from its foot to its top at its face, its
  thickness behind it.

Every part is concrete (`concrete`) but the backfill (`backfill`). A culvert, and a station a structure does
not reach, give nothing.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final

import numpy as np

from coypu_design.sections.evaluate import CrossSection, earthwork_datum
from coypu_design.structures.family import StructureFamily, crown_of, deck_of, inner_profile
from coypu_design.structures.layout import Layout
from coypu_design.structures.mesh import ABUTMENT_THICKNESS_M
from coypu_design.structures.schema import BRIDGE, CUT_AND_COVER, NOISE, TUNNEL, UNDERPASS, WALL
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


def _lining(
    family: StructureFamily, alignment: Alignment, layout: Layout, station: float
) -> list[SectionPart]:
    if (
        not layout.crown
        or not family.profile
        or not _within(station, layout.crown[0][0], layout.crown[-1][0])
    ):
        return []
    rail = float(alignment.vertical.elevation(np.array([station]))[0])
    ring = np.array([(y, rail + z) for y, z in family.profile], dtype=np.float64)
    return [SectionPart("lining", CONCRETE, ring)]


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
        if family.form == CUT_AND_COVER:
            if layout.cleared is not None and _within(station, *layout.cleared):
                return tuple(_cut_and_cover(family, params, layout, station, section))
            return ()
        return tuple(_lining(family, alignment, layout, station))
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
        return tuple(
            SectionPart(name, CONCRETE, ring)
            for name, (_kind, ring) in zip(
                ("deck", "floor"), _underpass(params, layout, station), strict=False
            )
        )
    return ()
