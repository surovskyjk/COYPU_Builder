"""The sleepers, fastenings and rails along a track, from its design's section regions (T-279).

`ranges_of` is the one reader: the track mesh, the glTF scene and the IFC export take their types from it. A
region whose section cannot be read, or whose overrides do not resolve, is drawn as the mode's default; the
section commands report such a region themselves.

A track that another design's section carries as its second track (a double section's component in the track's
own plane, bound to it) takes that section's types over the region (T-290), read at the feet of the region's
ends on it. Its own regions come first.

`beds_of` gives the ballast beds those same regions lay under the track (T-320): the track mesh and the glTF
scene draw each station's own outline of them.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from functools import lru_cache
from typing import TYPE_CHECKING, Final

import numpy as np

from coypu_design.sections.evaluate import CorridorDesign
from coypu_design.sections.schema import Section, SectionError, resolve
from coypu_design.track.beds import bare, bed_of
from coypu_design.track.types import TrackRange, track_ranges
from coypu_io_mesh.profiles import rail_centre_m
from coypu_io_mesh.track import BedSpan
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.lrs import project_xy
from coypu_protocol.messages_track import TrackRangeDTO
from coypu_server.errors import ProtocolError

if TYPE_CHECKING:
    from coypu_server.session import DesignEntry, ProjectState

END_SNAP_M: Final = 0.05
"""A foot this close to the track's end is its end, so no sliver of the default is left there."""


class _Same[T]:
    """An alignment or a section as a cache key: the object itself, never what it holds."""

    def __init__(self, held: T) -> None:
        self.held = held

    def __hash__(self) -> int:
        return id(self.held)

    def __eq__(self, other: object) -> bool:
        return isinstance(other, _Same) and other.held is self.held


@lru_cache(maxsize=32)
def _feet(owner: _Same[Alignment], track: _Same[Alignment], stations: tuple[float, ...]) -> tuple[float, ...]:
    """The stations of `track` beside the `stations` of `owner`, in the same order."""
    points = owner.held.horizontal.point(np.asarray(stations, dtype=np.float64))[:, :2]
    start, end = float(track.held.station_start), float(track.held.station_end)
    found = []
    for foot in project_xy(track.held, points)[0].tolist():
        found.append(start if foot - start < END_SNAP_M else end if end - foot < END_SNAP_M else foot)
    return tuple(found)


@lru_cache(maxsize=64)
def _parameters(section: _Same[Section], overrides: tuple[tuple[str, str], ...]) -> Mapping[str, float]:
    """The parameters of a section with a region's overrides: every chunk of a track asks for them."""
    return resolve(section.held, dict(overrides)).parameters


def _track_roles(section: Section) -> frozenset[str]:
    """The roles a section gives a track of its own to: the targets of its components in the track's plane."""
    return frozenset(c.target for c in section.components if c.target is not None and c.plane == "track")


@dataclass(frozen=True, eq=False)
class _Carrier:
    """A region of a design whose section lies under the track: what `_filled` puts in the track's order."""

    entry: DesignEntry
    index: int
    roles: frozenset[str | None]
    parameters: Mapping[str, float]


def _carried_regions(
    project: ProjectState, alignment_id: str, alignment: Alignment
) -> list[tuple[float, float, _Carrier]]:
    """The regions of other designs whose sections carry this track as their second one, in its stations."""
    from coypu_server import sections as corridor_sections

    own = project.design_entry(alignment_id)
    variant = own.variant_id if own is not None else project.active_variant_id
    found: list[tuple[float, float, _Carrier]] = []
    for owner_id, owner in sorted(project.alignment_designs().items()):
        if owner_id == alignment_id or owner.variant_id != variant:
            continue
        carried: list[tuple[float, float, _Carrier]] = []
        for index, record in enumerate(owner.section_regions):
            roles = {role for role, bound in record.bindings if bound == alignment_id}
            if not roles:
                continue
            try:
                section = corridor_sections.section_by_ref(project, record.section)
                if not roles & _track_roles(section):
                    continue
                parameters = _parameters(_Same(section), record.overrides)
            except (ProtocolError, SectionError):
                continue
            carrier = _Carrier(owner, index, frozenset(roles & _track_roles(section)), parameters)
            carried.append((float(record.station_from), float(record.station_to), carrier))
        if carried:
            stations = tuple(sorted({s for lo, hi, _carrier in carried for s in (lo, hi)}))
            line = _Same(corridor_sections.design_alignment(project, owner))
            feet = dict(zip(stations, _feet(line, _Same(alignment), stations), strict=True))
            for lo, hi, carrier in carried:
                a, b = sorted((feet[lo], feet[hi]))
                found.append((a, b, carrier))
    return found


def _filled[T](
    own: Sequence[tuple[float, float, T]], others: Sequence[tuple[float, float, T]]
) -> list[tuple[float, float, T]]:
    """`own` with the gaps between them filled from `others`, in station order; the first of two that overlap
    keeps its stretch."""
    kept = list(own)
    for lo, hi, held in others:
        pieces = [(lo, hi)]
        for a, b, _held in kept:
            pieces = [(x, y) for p, q in pieces for x, y in ((p, min(q, a)), (max(p, b), q)) if y - x > 1e-9]
        kept.extend((p, q, held) for p, q in pieces)
    return sorted(kept, key=lambda item: item[0])


def _carriers(
    project: ProjectState, alignment_id: str, alignment: Alignment
) -> list[tuple[float, float, _Carrier]]:
    """The section regions under a track, in its stations: its own, and those that carry it."""
    from coypu_server import sections as corridor_sections

    entry = None if alignment_id in project.alignments else project.design_entry(alignment_id)
    regions = []
    for index, record in enumerate(entry.section_regions if entry is not None else ()):
        try:
            section = corridor_sections.section_by_ref(project, record.section)
            parameters = _parameters(_Same(section), record.overrides)
        except (ProtocolError, SectionError):
            parameters = {}
        carrier = _Carrier(entry, index, frozenset({None}), parameters)
        regions.append((float(record.station_from), float(record.station_to), carrier))
    return _filled(regions, _carried_regions(project, alignment_id, alignment))


def ranges_of(project: ProjectState, alignment_id: str, alignment: Alignment) -> tuple[TrackRange, ...]:
    """The types along the design or imported alignment `alignment_id`, from its start to its end. An import
    has no sections of its own, so it takes its mode's default, or the section that carries it as its second
    track."""
    regions = [(lo, hi, held.parameters) for lo, hi, held in _carriers(project, alignment_id, alignment)]
    return track_ranges(
        float(alignment.station_start), float(alignment.station_end), alignment.mode.value, regions
    )


def beds_under(project: ProjectState, alignment_id: str, alignment: Alignment) -> tuple[BedSpan, ...]:
    """The ballast beds the track's sections lay under it (T-320), in station order. A design whose regions
    cannot be swept, and a section with no ballast, give none: the range's own shape is drawn there."""
    entry = None if alignment_id in project.alignments else project.design_entry(alignment_id)
    key = (alignment_id, project.revision, id(alignment), "" if entry is None else entry.key)

    def build() -> tuple[BedSpan, ...]:
        designs: dict[str, tuple[CorridorDesign, str] | None] = {}
        spans = []
        for lo, hi, held in _carriers(project, alignment_id, alignment):
            owner = held.entry.row.id
            if owner not in designs:
                designs[owner] = _bare_design(project, held.entry)
            found = designs[owner]
            bed = None if found is None else bed_of(found[0], held.index, held.roles)
            if bed is not None:
                spans.append(BedSpan(lo, hi, bed, f"{found[1]}:{held.index}:{bed.role or ''}"))
        return tuple(spans)

    return project.track_meshes.beds(key, build)


def _bare_design(project: ProjectState, entry: DesignEntry) -> tuple[CorridorDesign, str] | None:
    """A design's sections as its beds are read from them, and the text of all they are made from: the
    regions, and the content of every alignment and line they name."""
    from coypu_server import sections as corridor_sections

    try:
        design = bare(corridor_sections.corridor_design(project, entry))
    except (ProtocolError, SectionError):
        return None
    parts: list[object] = [entry.key, entry.section_regions]
    parts += [(name, project.track_meshes.content_key(line)) for name, line in sorted(design.targets.items())]
    if design.lines:  # a source's lines have no content key: what they gave holds for this revision
        parts.append((project.revision, sorted(design.lines)))
    return design, hashlib.sha256(repr(parts).encode()).hexdigest()


def beds_key(spans: Sequence[BedSpan]) -> str:
    """What the drawn beds of a track are made from, less the alignments' own geometry: a client that holds
    another text draws the track again (`TrackRangeDTO.beds_key`)."""
    parts = []
    for span in spans:
        region = span.bed.design.regions[span.bed.region]
        parts.append((span.station_from, span.station_to, span.bed.role, region.content_key))
        parts.append((region.station_from, region.parameter_profiles))
    return hashlib.sha256(repr(parts).encode()).hexdigest()[:16] if parts else ""


def range_at(ranges: Sequence[TrackRange], station: float) -> TrackRange:
    """The range that holds `station`; the nearest one for a station past either end."""
    for item in ranges:
        if station < item.station_to:
            return item
    return ranges[-1]


def range_dto(item: TrackRange, gauge_mm: float, beds: str = "") -> TrackRangeDTO:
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
        beds_key=beds if item.has_ballast else "",
    )
