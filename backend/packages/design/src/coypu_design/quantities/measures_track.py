"""The measures of tracks and corridors (T-211 contract 2, ADR 0027 §2 and §3).

- `track.length`: each track design over its station range.

- `earthworks.cut`, `earthworks.fill`, `earthworks.topsoil`: the corridor volumes of each region
  (T-179), with the structure spans excluded there (T-195).

- `layer.<code>.volume`: a section's area polygon at every swept section, integrated by average end area
  over the pairs that the volumes use (no-ground and structure pairs skipped, never across regions).

- `surface.<code>.area`: the area of the corridor surface triangles of one link code, per region.

- `section.<name>`: a section's own quantity, per region, with `length` the region's length.

A record along a track carries the region's range. A design with no current corridor has its earthworks,
layer, surface and section records absent; the run lists what it measured."""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from typing import Final

import numpy as np

from coypu_design.earthworks import FLAG_NO_GROUND, FLAG_STRUCTURE
from coypu_design.message_keys import MESSAGES
from coypu_design.quantities.context import Context, dimension_name
from coypu_design.quantities.records import Quantity
from coypu_design.quantities.view import KIND_DESIGN, CorridorFact, TrackFact
from coypu_design.sections.evaluate import CrossSection
from coypu_design.sections.schema import Section, quantities_of
from coypu_design.sections.surfaces import region_surface_areas
from coypu_design.sections.volumes import average_end_area
from coypu_kernel.messages import keyed

INVALID_FLAGS: Final = FLAG_NO_GROUND | FLAG_STRUCTURE
"""The flags of a section no pair may use: no ground under the axis, or inside a structure's cleared range."""


def _facts(track: TrackFact, status: str | None) -> dict[str, object]:
    facts: dict[str, object] = {"kind": KIND_DESIGN, "mode": track.mode}
    if status is not None:
        facts["status"] = status
    return facts


def track_records(ctx: Context, tracks: Sequence[TrackFact]) -> list[Quantity]:
    """`track.length` for every track design, over its station range."""
    records: list[Quantity] = []
    for track in tracks:
        entity = ctx.entities[track.entity_id]
        length = track.station_to - track.station_from
        records.append(
            ctx.record(
                entity,
                "track.length",
                "length",
                length,
                _facts(track, entity.status),
                source="track.length",
                track_id=track.entity_id,
                s_from=track.station_from,
                s_to=track.station_to,
                mode=track.mode,
            )
        )
    return records


def slots(codes: Sequence[str], points: Sequence[str], area: str) -> list[int]:
    """The index of each point of an area among a cross-section's points, in the area's order: the k-th
    time a code is named it takes the k-th point of that code (ADR 0027 §3). Raises a keyed
    `section.area_points` when the section holds fewer points of a code than the area names."""
    held: dict[str, list[int]] = {}
    for index, code in enumerate(codes):
        if code:
            held.setdefault(code, []).append(index)
    used: Counter[str] = Counter()
    chosen: list[int] = []
    for code in points:
        positions = held.get(code, [])
        if used[code] >= len(positions):
            raise keyed(MESSAGES, "section.area_points", area=area, count=len(points), code=code)
        chosen.append(positions[used[code]])
        used[code] += 1
    return chosen


def polygon_areas(sections: Sequence[CrossSection], points: Sequence[str], area: str) -> np.ndarray:
    """The area of the polygon of `points` at each section, by the shoelace formula in the section's plane
    (offset across, height). A section whose polygon is not finite has area 0, and no pair uses it (see
    `layer_volume`)."""
    result = np.zeros(len(sections), dtype=np.float64)
    if not sections:
        return result
    index = slots(sections[0].code, points, area)
    for k, section in enumerate(sections):
        x = section.offset[index]
        y = section.height[index]
        value = 0.5 * abs(float(np.dot(x, np.roll(y, -1)) - np.dot(np.roll(x, -1), y)))
        result[k] = value if np.isfinite(value) else 0.0
    return result


def layer_volume(sections: Sequence[CrossSection], points: Sequence[str], area: str) -> float:
    """The volume of one area over a run of sections by average end area, with the pairing rules of the cut
    and fill (no-ground and structure pairs skipped)."""
    stations = np.array([s.station for s in sections], dtype=np.float64)
    flags = np.array([s.flags for s in sections], dtype=np.int64)
    areas = polygon_areas(sections, points, area)
    valid = (flags & INVALID_FLAGS) == 0
    return average_end_area(stations, areas, valid)


def _region_sections(corridor_sections: Sequence[CrossSection], region: int) -> list[CrossSection]:
    return [section for section in corridor_sections if section.region == region]


def corridor_records(ctx: Context, track: TrackFact, fact: CorridorFact) -> tuple[list[Quantity], set[str]]:
    """The records of one design's current corridor, and the hashes of the sections it read."""
    entity = ctx.entities[track.entity_id]
    corridor = fact.corridor
    design = fact.design
    sections = corridor.sections
    volumes = {volume.region: volume for volume in corridor.volumes.regions}
    surfaces = region_surface_areas(sections)
    records: list[Quantity] = []
    hashes: set[str] = set()
    for index, region in enumerate(design.regions):
        span = {
            "track_id": track.entity_id,
            "s_from": region.station_from,
            "s_to": region.station_to,
            "mode": track.mode,
        }
        facts = _facts(track, entity.status)
        volume = volumes.get(index)
        if volume is not None:
            for code, value in (
                ("earthworks.cut", volume.cut_m3),
                ("earthworks.fill", volume.fill_m3),
                ("earthworks.topsoil", volume.topsoil_m3),
            ):
                records.append(
                    ctx.record(entity, code, "volume", value, facts, source="corridor.volume", **span)
                )
        members = _region_sections(sections, index)
        if not members:
            continue
        section: Section = region.section
        hashes.add(section.sha256)
        for area in section.areas:
            value = layer_volume(members, area.points, area.code)
            records.append(
                ctx.record(
                    entity,
                    f"layer.{area.code}.volume",
                    "volume",
                    value,
                    facts,
                    source=f"section:{section.sha256}.area.{area.code}",
                    **span,
                )
            )
        for (region_index, code), value in surfaces.items():
            if region_index != index:
                continue
            records.append(
                ctx.record(
                    entity,
                    f"surface.{code}.area",
                    "area",
                    value,
                    facts,
                    source="corridor.surface",
                    **span,
                )
            )
        overrides = dict(region.parameter_overrides)
        values = quantities_of(section, overrides, region.station_to - region.station_from)
        for name, quantity in values.items():
            records.append(
                ctx.record(
                    entity,
                    f"section.{name}",
                    dimension_name(quantity.dimension, section.name, name),
                    quantity.value,
                    facts,
                    source=f"section:{section.sha256}.{name}",
                    **span,
                )
            )
    return records, hashes
