"""What a cross-section cuts of a cable route (T-282, contract 5): the trench with its sand, tiles and tape,
the pipes, the trough and the cables, as closed rings `(y, H)` in the section's plane, y left positive.

A section of a design at a station cuts a stretch where the route's plan line meets the section's line. For a
stretch beside the same design the offset is the piece's own, exactly; elsewhere it is the meeting point of
the two lines. A `cross` piece at the section's own station (within `ALONG_REACH_M`) lies in its plane: its
pipes or its trench are drawn lengthwise.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Final

import numpy as np

from coypu_design.cables.cable import CONTROL, SYSTEMS
from coypu_design.cables.path import ALONG, CROSS, RoutePath, Stretch
from coypu_design.cables.route_type import CABLE_RADIUS_M
from coypu_design.cables.schema import AERIAL, DUCT, TRENCH, TROUGH, UNDER_TRACK
from coypu_design.earthworks import section_line
from coypu_design.trenches import Ring, box_ring, circle_ring, crossings
from coypu_kernel.geometry.alignment import Alignment

REACH_M: Final = 30.0
"""A route farther than this from the axis is not in the section."""
ALONG_REACH_M: Final = 0.5
OWN_TOL_M: Final = 0.1
TAPE_SHARE: Final = 0.6
"""The warning tape's share of the trench's width."""
TAPE_THICKNESS_M: Final = 0.02
CABLE: Final = "cable"
MATERIALS: Final[Mapping[str, str]] = {
    "trench": "backfill",
    "sand": "sand",
    "tiles": "concrete",
    "tape": "warning_tape",
    "pipe": "plastic",
    "trough": "concrete",
    "lid": "concrete",
    CABLE: "cable",
}


@dataclass(frozen=True)
class CablePart:
    """A closed ring of a route cut by a section: `part` is a key of `MATERIALS`; a cable names itself."""

    part: str
    ring: Ring
    cable_id: str = ""
    system: str = ""

    @property
    def material(self) -> str:
        return MATERIALS[self.part]


@dataclass(frozen=True)
class Laid:
    """A cable that runs through a stretch, for its place beside the others."""

    id: str
    system: str


def side_by_side(cables: Sequence[Laid]) -> tuple[Laid, ...]:
    """The cables of a stretch from left to right: by system (`SYSTEMS`), then by id."""
    return tuple(sorted(cables, key=lambda c: (SYSTEMS.index(c.system), c.id)))


def places(form: str, values: Mapping[str, float], ordered: Sequence[Laid]) -> list[float]:
    """The place across the stretch of each cable of `side_by_side`, from its middle.

    They lie `spacing_m` apart. Where they would leave the width, the cables of one kind move closer, and the
    step from the power cables to the control cables keeps `spacing_m` as far as the width allows. In two or
    more pipes the two kinds take pipes of their own, and each kind shares its pipes out in turn."""
    count = len(ordered)
    power = sum(cable.system not in CONTROL for cable in ordered)
    mixed = 0 < power < count
    if count == 0:
        return []
    spacing = values["spacing_m"]
    if form in (DUCT, UNDER_TRACK):
        pipes = int(values["pipes"])
        shares = [(0, pipes, count)]
        if mixed and pipes > 1:
            first = min(max(round(pipes * power / count), 1), pipes - 1)
            shares = [(0, first, power), (first, pipes - first, count - power)]
        out: list[float] = []
        for start, own, held in shares:
            inner = values["pipe_diameter_m"] / 4.0 if held > own else 0.0
            out.extend(
                (start + k % own - (pipes - 1) / 2.0) * spacing + (k // own % 3 - 1) * inner
                for k in range(held)
            )
        return out
    room = math.inf
    if form == TRENCH:
        room = values["width_m"] - 4.0 * CABLE_RADIUS_M
    elif form == TROUGH:
        room = values["width_m"] - 2.0 * values["wall_m"] - 2.0 * CABLE_RADIUS_M
    step = between = spacing
    if count > 1 and (count - 1) * spacing > room:
        step = between = room / (count - 1)
        if mixed and count > 2:
            between = max(min(spacing, room / 2.0), step)
            step = (room - between) / (count - 2)
    at = [0.0]
    for k in range(1, count):
        at.append(at[-1] + (between if mixed and k == power else step))
    return [place - at[-1] / 2.0 for place in at]


def pipe_places(values: Mapping[str, float]) -> list[float]:
    count = int(values["pipes"])
    return [(k - (count - 1) / 2.0) * values["spacing_m"] for k in range(count)]


def trough_profile(values: Mapping[str, float]) -> Ring:
    """A trough's channel about its middle, heights from the surface, without its lid."""
    half, wall = values["width_m"] / 2.0, values["wall_m"]
    bottom, top = -values["depth_m"], -values["lid_m"]
    return (
        (-half, bottom),
        (half, bottom),
        (half, top),
        (half - wall, top),
        (half - wall, bottom + wall),
        (wall - half, bottom + wall),
        (wall - half, top),
        (-half, top),
    )


def parts_at(
    form: str,
    values: Mapping[str, float],
    y: float,
    surface_h: float,
    line_h: float,
    cables: Sequence[Laid] = (),
    sense: float = 1.0,
) -> tuple[CablePart, ...]:
    """The rings of a stretch cut square at the offset `y`, back to front. `sense` is 1 when the route runs
    the section's way, and turns the order of its cables otherwise."""
    out: list[CablePart] = []
    if form in (TRENCH, DUCT):
        half = values["width_m"] / 2.0
        bottom = surface_h - values["depth_m"]
        out.append(CablePart("trench", box_ring(y - half, y + half, bottom, surface_h)))
        core = 2.0 * CABLE_RADIUS_M if form == TRENCH else values["pipe_diameter_m"]
        sand = bottom + values["bed_m"] + core + values["sand_cover_m"]
        out.append(CablePart("sand", box_ring(y - half, y + half, bottom, sand)))
        tile = values.get("tile_m", 0.0)
        if tile > 0.0:
            out.append(CablePart("tiles", box_ring(y - half, y + half, sand, sand + tile)))
        if values["tape_depth_m"] > 0.0:
            top, wide = surface_h - values["tape_depth_m"], TAPE_SHARE * half
            out.append(CablePart("tape", box_ring(y - wide, y + wide, top - TAPE_THICKNESS_M, top)))
    if form in (DUCT, UNDER_TRACK):
        radius = values["pipe_diameter_m"] / 2.0
        out.extend(CablePart("pipe", circle_ring(y + at, line_h, radius)) for at in pipe_places(values))
    if form == TROUGH:
        half = values["width_m"] / 2.0
        ring = tuple((y + across, surface_h + up) for across, up in trough_profile(values))
        out.append(CablePart("trough", ring))
        out.append(CablePart("lid", box_ring(y - half, y + half, surface_h - values["lid_m"], surface_h)))
    ordered = side_by_side(cables)
    for cable, across in zip(ordered, places(form, values, ordered), strict=True):
        ring = circle_ring(y - sense * across, line_h, CABLE_RADIUS_M)
        out.append(CablePart(CABLE, ring, cable.id, cable.system))
    return tuple(out)


@dataclass(frozen=True, eq=False)
class Cut:
    """Where a section meets a stretch: the offset, the surface, the cables' line and the chainage there."""

    stretch: Stretch
    y: float
    surface_h: float
    line_h: float
    chainage: float
    sense: float = 1.0
    lengthwise: tuple[float, float] | None = None


def _in_plane(stretch: Stretch) -> Cut:
    piece = stretch.piece
    lo, hi = sorted((piece.y_from, piece.y_to))
    return Cut(
        stretch,
        0.5 * (lo + hi),
        float(stretch.surface[-1]),
        float(stretch.line[-1, 2]),
        0.5 * (stretch.start + stretch.end),
        lengthwise=(lo, hi),
    )


def cuts_of(path: RoutePath, alignment_id: str, alignment: Alignment, station: float) -> tuple[Cut, ...]:
    """The cuts of a route by the section of a design at `station`, stretch by stretch."""
    e, n, ae, an, _rail = (float(v[0]) for v in section_line(alignment, np.array([station])))
    centre, across, ahead = np.array([e, n]), np.array([ae, an]), np.array([an, -ae])
    out: list[Cut] = []
    for stretch in path.stretches:
        piece = stretch.piece
        if (
            piece.kind == CROSS
            and piece.alignment_id == alignment_id
            and abs(piece.s_from - station) <= ALONG_REACH_M
        ):
            out.append(_in_plane(stretch))
            continue
        own = piece.kind == ALONG and piece.alignment_id == alignment_id
        for k, t, y, sense in crossings(stretch.line, centre, across, ahead):
            if own and math.isfinite(stretch.station[k]) and abs(y - piece.offset) < OWN_TOL_M:
                y = piece.offset
            if abs(y) > REACH_M:
                continue
            out.append(
                Cut(
                    stretch,
                    y,
                    float(stretch.surface[k] + t * (stretch.surface[k + 1] - stretch.surface[k])),
                    float(stretch.line[k, 2] + t * (stretch.line[k + 1, 2] - stretch.line[k, 2])),
                    float(stretch.chainage[k] + t * (stretch.chainage[k + 1] - stretch.chainage[k])),
                    sense,
                )
            )
    return tuple(out)


def parts_of(cut: Cut, cables: Sequence[Laid]) -> tuple[CablePart, ...]:
    """The rings of a cut. A piece in the section's plane gives its pipe, or its trench, lengthwise."""
    stretch = cut.stretch
    values = stretch.values
    if cut.lengthwise is None:
        return parts_at(stretch.form, values, cut.y, cut.surface_h, cut.line_h, cables, cut.sense)
    lo, hi = cut.lengthwise
    if stretch.form == AERIAL:
        return (CablePart(CABLE, box_ring(lo, hi, cut.line_h - CABLE_RADIUS_M, cut.line_h + CABLE_RADIUS_M)),)
    if stretch.form == UNDER_TRACK:
        radius = values["pipe_diameter_m"] / 2.0
        return (CablePart("pipe", box_ring(lo, hi, cut.line_h - radius, cut.line_h + radius)),)
    part = "trough" if stretch.form == TROUGH else "trench"
    return (CablePart(part, box_ring(lo, hi, cut.surface_h - values["depth_m"], cut.surface_h)),)
