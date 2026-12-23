"""The sleepers, fastenings and rails along a track, from its design's section regions (T-279).

`ranges_of` is the one reader: the track mesh, the glTF scene and the IFC export take their types from it. A
region whose section cannot be read, or whose overrides do not resolve, is drawn as the mode's default; the
section commands report such a region themselves.

A track that another design's section carries as its second track (a double section's component in the track's
own plane, bound to it) takes that section's types over the region (T-290), read at the feet of the region's
ends on it. Its own regions come first.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from functools import lru_cache
from typing import TYPE_CHECKING, Final

import numpy as np

from coypu_design.sections.schema import Section, SectionError, resolve
from coypu_design.track.types import TrackRange, track_ranges
from coypu_io_mesh.profiles import rail_centre_m
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.lrs import project_xy
from coypu_protocol.messages_track import TrackRangeDTO
from coypu_server.errors import ProtocolError

if TYPE_CHECKING:
    from coypu_server.session import ProjectState

Region = tuple[float, float, Mapping[str, float]]
END_SNAP_M: Final = 0.05
"""A foot this close to the track's end is its end, so no sliver of the default is left there."""


class _Same:
    """An alignment as a cache key: the object itself, never its arrays."""

    def __init__(self, alignment: Alignment) -> None:
        self.alignment = alignment

    def __hash__(self) -> int:
        return id(self.alignment)

    def __eq__(self, other: object) -> bool:
        return isinstance(other, _Same) and other.alignment is self.alignment


@lru_cache(maxsize=32)
def _feet(owner: _Same, track: _Same, stations: tuple[float, ...]) -> tuple[float, ...]:
    """The stations of `track` beside the `stations` of `owner`, in the same order."""
    points = owner.alignment.horizontal.point(np.asarray(stations, dtype=np.float64))[:, :2]
    start, end = float(track.alignment.station_start), float(track.alignment.station_end)
    found = []
    for foot in project_xy(track.alignment, points)[0].tolist():
        found.append(start if foot - start < END_SNAP_M else end if end - foot < END_SNAP_M else foot)
    return tuple(found)


def _track_roles(section: Section) -> frozenset[str]:
    """The roles a section gives a track of its own to: the targets of its components in the track's plane."""
    return frozenset(c.target for c in section.components if c.target is not None and c.plane == "track")


def _carried_regions(project: ProjectState, alignment_id: str, alignment: Alignment) -> list[Region]:
    """The regions of other designs whose sections carry this track as their second one, in its stations."""
    from coypu_server import sections as corridor_sections

    own = project.design_entry(alignment_id)
    variant = own.variant_id if own is not None else project.active_variant_id
    found: list[Region] = []
    for owner_id, owner in sorted(project.alignment_designs().items()):
        if owner_id == alignment_id or owner.variant_id != variant:
            continue
        carried: list[Region] = []
        for record in owner.section_regions:
            roles = {role for role, bound in record.bindings if bound == alignment_id}
            if not roles:
                continue
            try:
                section = corridor_sections.section_by_ref(project, record.section)
                if not roles & _track_roles(section):
                    continue
                parameters = resolve(section, dict(record.overrides)).parameters
            except (ProtocolError, SectionError):
                continue
            carried.append((float(record.station_from), float(record.station_to), parameters))
        if carried:
            stations = tuple(sorted({s for lo, hi, _parameters in carried for s in (lo, hi)}))
            line = _Same(corridor_sections.design_alignment(project, owner))
            feet = dict(zip(stations, _feet(line, _Same(alignment), stations), strict=True))
            for lo, hi, parameters in carried:
                a, b = sorted((feet[lo], feet[hi]))
                found.append((a, b, parameters))
    return found


def _filled(own: Sequence[Region], others: Sequence[Region]) -> list[Region]:
    """`own` with the gaps between them filled from `others`, in station order; the first of two that overlap
    keeps its stretch."""
    kept = list(own)
    for lo, hi, parameters in others:
        pieces = [(lo, hi)]
        for a, b, _parameters in kept:
            pieces = [(x, y) for p, q in pieces for x, y in ((p, min(q, a)), (max(p, b), q)) if y - x > 1e-9]
        kept.extend((p, q, parameters) for p, q in pieces)
    return sorted(kept, key=lambda item: item[0])


def ranges_of(project: ProjectState, alignment_id: str, alignment: Alignment) -> tuple[TrackRange, ...]:
    """The types along the design or imported alignment `alignment_id`, from its start to its end. An import
    has no sections of its own, so it takes its mode's default, or the section that carries it as its second
    track."""
    from coypu_server import sections as corridor_sections

    entry = None if alignment_id in project.alignments else project.design_entry(alignment_id)
    regions = []
    for record in entry.section_regions if entry is not None else ():
        try:
            section = corridor_sections.section_by_ref(project, record.section)
            parameters = resolve(section, dict(record.overrides)).parameters
        except (ProtocolError, SectionError):
            parameters = {}
        regions.append((float(record.station_from), float(record.station_to), parameters))
    regions = _filled(regions, _carried_regions(project, alignment_id, alignment))
    return track_ranges(
        float(alignment.station_start), float(alignment.station_end), alignment.mode.value, regions
    )


def range_at(ranges: Sequence[TrackRange], station: float) -> TrackRange:
    """The range that holds `station`; the nearest one for a station past either end."""
    for item in ranges:
        if station < item.station_to:
            return item
    return ranges[-1]


def range_dto(item: TrackRange, gauge_mm: float) -> TrackRangeDTO:
    return TrackRangeDTO(
        station_from=item.station_from,
        station_to=item.station_to,
        sleeper_type=item.sleeper_type,
        sleeper_length_m=item.sleeper_length_m,
        sleeper_width_m=item.sleeper_width_m,
        sleeper_height_m=item.sleeper_height_m,
        spacing_m=item.spacing_m if item.has_sleepers else 0.0,
        grid_start=item.grid_start,
        fastening_type=item.fastening_type,
        fastening_height_m=item.fastening_height_m,
        rail_profile=item.rail_profile,
        rail_height_m=item.rail_height_m,
        rail_head_width_m=item.rail_head_width_m,
        rail_foot_width_m=item.rail_foot_width_m,
        rail_centre_m=rail_centre_m(gauge_mm, item.rail_head_width_m),
        ballast_half_width_m=item.ballast_half_width_m if item.has_ballast else 0.0,
        ballast_run=item.ballast_run if item.has_ballast else 0.0,
    )
