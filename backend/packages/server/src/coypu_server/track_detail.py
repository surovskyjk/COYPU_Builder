"""The sleepers, fastenings and rails along a track, from its design's section regions (T-279).

`ranges_of` is the one reader: the track mesh, the glTF scene and the IFC export take their types from it. A
region whose section cannot be read, or whose overrides do not resolve, is drawn as the mode's default; the
section commands report such a region themselves.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

from coypu_design.sections.schema import SectionError, resolve
from coypu_design.track.types import TrackRange, default_range, track_ranges
from coypu_io_mesh.profiles import rail_centre_m
from coypu_kernel.geometry.alignment import Alignment
from coypu_protocol.messages_track import TrackRangeDTO
from coypu_server.errors import ProtocolError

if TYPE_CHECKING:
    from coypu_server.session import ProjectState


def ranges_of(project: ProjectState, alignment_id: str, alignment: Alignment) -> tuple[TrackRange, ...]:
    """The types along the design or imported alignment `alignment_id`, from its start to its end. An import
    has no sections, so it takes its mode's default."""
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
    return track_ranges(
        float(alignment.station_start), float(alignment.station_end), alignment.mode.value, regions
    )


def range_at(ranges: Sequence[TrackRange], station: float) -> TrackRange:
    """The range that holds `station`; the nearest one for a station past either end."""
    for item in ranges:
        if station < item.station_to:
            return item
    return ranges[-1]


def sleeper_type_at(project: ProjectState, alignment_id: str, alignment: Alignment, station: float) -> str:
    """The sleeper type of a track at `station`: a turnout's bearers there are drawn in its look. A track with
    no sleepers there gives the mode's default."""
    found = range_at(ranges_of(project, alignment_id, alignment), station)
    if found.has_sleepers:
        return found.sleeper_type
    return default_range(found.station_from, found.station_to, alignment.mode.value).sleeper_type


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
    )
