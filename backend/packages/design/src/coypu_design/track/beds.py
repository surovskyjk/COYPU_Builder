"""The ballast bed a track lies on, as its section lays it at each station (T-320): what the 3D view draws.

A bed is one `ballast` area of a section, on the section's own track or on the one a role binds to it. Its
outline at a station is the evaluated section's, so it follows the values along the track, the bed's shape in
a curve, one bed or two and the cant, as the volumes and the drawings do. The daylight and the ground have no
part in it, so it needs no built corridor."""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass, replace
from typing import Final

import numpy as np

from coypu_design.quantities.junction_ranges import Taken
from coypu_design.sections.evaluate import CorridorDesign, kept_with, target_crossing
from coypu_design.sections.schema import AreaDef, SectionError
from coypu_design.sections.sweep import along_stations
from coypu_design.track.bed_shapes import is_ballast, shapes_of
from coypu_kernel.messages import MessageError

_NO_JUNCTIONS: Final = Taken((), {}, (None,))


@dataclass(frozen=True, eq=False)
class TrackBed:
    """The bed of region `region` of `design` under the track of `role` (None: the design's own). `design`
    must be a `bare` one."""

    design: CorridorDesign
    region: int
    role: str | None
    area: AreaDef

    @property
    def size(self) -> int:
        """How many points every outline has."""
        return len(self.area.points)

    def outlines(self, stations: np.ndarray, places: np.ndarray) -> Outlines:
        """The outlines at `stations` of the track that lies on the bed, whose axis passes `places` (n, 2)
        there. A track the section carries for another design is read where the section line passes them."""
        shapes = shapes_of(self.design, self.region)
        at = np.asarray(stations, dtype=np.float64)
        if self.role is not None:
            at = shapes.feet(self.role, at, np.asarray(places, dtype=np.float64))
        held = self.design.regions[self.region]
        at = np.clip(at, held.station_from, held.station_to)
        line = self.design.alignment.horizontal
        heading = line.heading(at)
        centre, across = line.point(at), np.column_stack([-np.sin(heading), np.cos(heading)])
        try:
            offset, height = shapes.at(at, self.area)
        except (SectionError, MessageError):
            offset, height = np.full((2, len(at), self.size), np.nan)
            return Outlines(offset, height, centre, across)
        whole = np.isfinite(offset).all(axis=1) & np.isfinite(height).all(axis=1)
        area = np.where(whole, _signed_area(np.nan_to_num(offset), np.nan_to_num(height)), 0.0)
        if area.sum() < 0.0:
            offset, height = offset[:, ::-1], height[:, ::-1]
        return Outlines(offset, height, centre, across)

    def cuts(self) -> tuple[float, ...]:
        """The stations of the track on the bed at which its shape breaks: where the points of the region's
        tables and the ends of its ramps lie, and on another track where their section lines pass it."""
        own = along_stations(self.design, self.region)
        if self.role is None or not own:
            return own
        track = self.design.targets[str(self.design.regions[self.region].binding(self.role))]
        beside = target_crossing(self.design.alignment, track, np.array(own))[0]
        return tuple(np.sort(beside[np.isfinite(beside)]).tolist())


@dataclass(frozen=True, eq=False)
class Outlines:
    """The outlines of a bed at a run of stations, counter-clockwise seen along the track: (n, k) offsets from
    `centre` along `across` and heights, NaN in the rows that have none."""

    offset: np.ndarray
    height: np.ndarray
    centre: np.ndarray  # (n, 2)
    across: np.ndarray  # (n, 2)

    @property
    def found(self) -> np.ndarray:
        return np.isfinite(self.offset).all(axis=1) & np.isfinite(self.height).all(axis=1)


def _signed_area(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    return 0.5 * (x * np.roll(y, -1, axis=1) - np.roll(x, -1, axis=1) * y).sum(axis=1)


def bare(design: CorridorDesign) -> CorridorDesign:
    """`design` with nothing but the components of its sections: no daylight, ground or structures. None of
    these change its ramps, so both take the same ones, found when the first of them needs them."""
    plain = tuple(
        replace(region, section=replace(region.section, daylight=None)) for region in design.regions
    )
    # the same regions for every design of the same ones, so that what is read of them once serves them all
    regions = vars(design.kept).setdefault("bare", plain)
    made = replace(design, regions=regions, heights=None, structures=(), surfaces={})
    vars(made)["kept"] = kept_with(made, design)
    return made


def bed_of(design: CorridorDesign, region: int, roles: Collection[str | None]) -> TrackBed | None:
    """The bed the track of `roles` lies on in a region of the `bare` design, or None where its section has no
    ballast there."""
    section = design.regions[region].section
    for area in section.areas:
        if is_ballast(area):
            role = _NO_JUNCTIONS.role_of(section, area)
            if role in roles:
                return TrackBed(design, region, role, area)
    return None
