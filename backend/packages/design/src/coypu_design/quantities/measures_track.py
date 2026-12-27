"""The measures of tracks and corridors (T-211 contract 2, ADR 0027 §2 and §3).

- `track.length`: each track design over its station range.

- `earthworks.cut`, `earthworks.fill`, `earthworks.topsoil`: the corridor volumes of each region
  (T-179), with the structure spans excluded there (T-195).

- `layer.<code>.volume`: a section's area polygon at every swept section, integrated by average end area
  over the pairs that the volumes use (no-ground and structure pairs skipped, never across regions). It is
  the volume of the layer's outline, so the ballast includes the space its sleepers take.

- `surface.<code>.area`: the area of the corridor surface triangles of one link code, per region.

- `section.<name>`: a section's own quantity, per region, with `length` the region's length. Its facts name
  the sleeper, fastening and rail types the section names (T-279), so a price item can choose by them. A
  count, such as sleepers or kerbs, is rounded up to a whole number per region (T-303).

The cut and fill are measured to the section's subgrade where it has one, else to its formation, and the cut
leaves out the stripped topsoil (`sections.evaluate`). The rails, sleepers, fastenings and ballast leave out
the junctions' ranges, where the junction has its own (`junction_ranges`, T-297).

A record along a track carries the region's range. A design with no current corridor has its earthworks,
layer, surface and section records absent; the run lists what it measured."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from typing import Final

import numpy as np

from coypu_design.earthworks import FLAG_NO_GROUND, FLAG_STRUCTURE, pair_ends, swept
from coypu_design.message_keys import MESSAGES
from coypu_design.quantities.along import region_quantities
from coypu_design.quantities.context import Context, dimension_name
from coypu_design.quantities.junction_ranges import Ranges, taken_of, without_ranges
from coypu_design.quantities.records import COUNT, Pairs, Quantity, whole_count
from coypu_design.quantities.view import KIND_DESIGN, CorridorFact, TrackFact
from coypu_design.sections.evaluate import FLAG_TARGET_MISSING, CrossSection
from coypu_design.sections.schema import Section, resolve
from coypu_design.sections.surfaces import region_surface_areas
from coypu_design.sections.sweep import swept_areas
from coypu_design.track.types import named_types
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


def held_slots(section: CrossSection, points: Sequence[str], area: str) -> list[int]:
    """`slots` for the points a section holds. Where the section line misses a target its components are left
    out (T-317), so its areas are drawn round the points that are left; under three of them there is none."""
    return laid_slots(section.code, bool(section.flags & FLAG_TARGET_MISSING), points, area)


def laid_slots(codes: Sequence[str], missing: bool, points: Sequence[str], area: str) -> list[int]:
    """`held_slots` of a section with the points `codes`, some of whose components are `missing`."""
    if not missing:
        return slots(codes, points, area)
    held = Counter(codes)
    left: list[str] = []
    for code in points:
        if left.count(code) < held[code]:
            left.append(code)
    return slots(codes, left, area) if len(left) >= 3 else []


def polygon_areas(sections: Sequence[CrossSection], points: Sequence[str], area: str) -> np.ndarray:
    """The area of the polygon of `points` at each section, by the shoelace formula in the section's plane
    (offset across, height). A section whose polygon is not finite has area 0, and no pair uses it (see
    `layer_volume`)."""
    if not sections:
        return np.zeros(0, dtype=np.float64)
    return _polygons(sections, points, area)[0]


def swept_polygon_areas(sections: Sequence[CrossSection], points: Sequence[str], area: str) -> np.ndarray:
    """(n, 2) the areas of `polygon_areas` as a volume along a curve counts them (`earthworks.swept`)."""
    if not sections:
        return np.zeros((0, 2), dtype=np.float64)
    areas, moments = _polygons(sections, points, area)
    return swept(areas, moments, np.array([section.bends for section in sections], dtype=np.float64))


def _polygons(
    sections: Sequence[CrossSection], points: Sequence[str], area: str
) -> tuple[np.ndarray, np.ndarray]:
    """The area and the first moment about the axis of the polygon of `points` at each section. The sections
    of one layout, all with their targets or with the same points left out, are measured together."""
    layouts: dict[tuple[int, ...], list[int]] = {}
    whole: tuple[int, ...] | None = None
    for row, section in enumerate(sections):
        if section.flags & FLAG_TARGET_MISSING:
            index = tuple(held_slots(section, points, area))
        else:
            whole = index = tuple(slots(section.code, points, area)) if whole is None else whole
        layouts.setdefault(index, []).append(row)
    areas, moments = np.zeros(len(sections)), np.zeros(len(sections))
    for index, rows in layouts.items():
        if index:
            areas[rows], moments[rows] = _polygons_at([sections[k] for k in rows], index)
    return areas, moments


def _polygons_at(sections: Sequence[CrossSection], slots_: Sequence[int]) -> tuple[np.ndarray, np.ndarray]:
    index = np.asarray(slots_, dtype=np.intp)
    x = np.stack([section.offset[index] for section in sections]).astype(np.float64)
    y = np.stack([section.height[index] for section in sections]).astype(np.float64)
    x2 = np.roll(x, -1, axis=1)
    value = 0.5 * (np.sum(x * np.roll(y, -1, axis=1), axis=1) - np.sum(x2 * y, axis=1))
    level = y - y[:, :1]  # heights from the first point: the moment of a small area high above zero
    moment = np.sum((x + x2) * (x * np.roll(level, -1, axis=1) - x2 * level), axis=1) / 6.0
    finite = np.isfinite(value) & np.isfinite(moment)
    return np.where(finite, np.abs(value), 0.0), np.where(finite, np.copysign(1.0, value) * moment, 0.0)


def area_pairs(sections: Sequence[CrossSection], areas: np.ndarray) -> Pairs:
    """The pairs of a run of sections with their areas, and the pairs a volume uses: both sections valid, as
    `average_end_area` and the cut and fill of `corridor_volumes` use them."""
    stations = np.array([s.station for s in sections], dtype=np.float64)
    flags = np.array([s.flags for s in sections], dtype=np.int64)
    valid = (flags & INVALID_FLAGS) == 0
    return Pairs(stations=stations, areas=np.asarray(areas, dtype=np.float64), used=valid[:-1] & valid[1:])


def layer_pairs(sections: Sequence[CrossSection], points: Sequence[str], area: str) -> Pairs:
    """The pairs of one area over a run of sections (see `area_pairs`)."""
    return area_pairs(sections, swept_polygon_areas(sections, points, area))


def pairs_volume(pairs: Pairs) -> float:
    """The volume of a run of pairs by average end area: the sum over the used pairs, in the order of
    `average_end_area`."""
    s = pairs.stations
    if len(s) < 2:
        return 0.0
    start, end = pair_ends(pairs.areas)
    return float(np.sum(((start + end) / 2.0 * np.diff(s))[pairs.used]))


def layer_volume(sections: Sequence[CrossSection], points: Sequence[str], area: str) -> float:
    """The volume of one area over a run of sections by average end area, with the pairing rules of the cut
    and fill (no-ground and structure pairs skipped)."""
    return pairs_volume(layer_pairs(sections, points, area))


def _region_sections(corridor_sections: Sequence[CrossSection], region: int) -> list[CrossSection]:
    return [section for section in corridor_sections if section.region == region]


def _earthworks_pairs(members: Sequence[CrossSection], area_of: str) -> Pairs:
    """The pairs of a region's cut, fill or topsoil area, the ones `corridor_volumes` sums."""
    return area_pairs(members, swept_areas(members, area_of))


def corridor_records(
    ctx: Context,
    track: TrackFact,
    fact: CorridorFact,
    checkpoint: Callable[[], None] | None = None,
    junctions: Mapping[str, Ranges] | None = None,
) -> tuple[list[Quantity], set[str]]:
    """The records of one design's current corridor, and the hashes of the sections it read. `checkpoint` is
    called before the surface areas and before each region (a job's cancel check). `junctions` holds the
    junctions' ranges of the variant's other tracks by their id, for a section that holds two tracks."""
    entity = ctx.entities[track.entity_id]
    corridor = fact.corridor
    design = fact.design
    sections = corridor.sections
    volumes = {volume.region: volume for volume in corridor.volumes.regions}
    if checkpoint is not None:
        checkpoint()
    surfaces = region_surface_areas(sections, checkpoint)
    records: list[Quantity] = []
    hashes: set[str] = set()
    for index, region in enumerate(design.regions):
        if checkpoint is not None:
            checkpoint()
        span = {
            "track_id": track.entity_id,
            "s_from": region.station_from,
            "s_to": region.station_to,
            "mode": track.mode,
        }
        facts = _facts(track, entity.status)
        volume = volumes.get(index)
        members = _region_sections(sections, index)
        if volume is not None:
            for code, value, area_of in (
                ("earthworks.cut", volume.cut_m3, "cut_area"),
                ("earthworks.fill", volume.fill_m3, "fill_area"),
                ("earthworks.topsoil", volume.topsoil_m3, "topsoil_area"),
            ):
                pairs = _earthworks_pairs(members, area_of) if members else None
                records.append(
                    ctx.record(
                        entity, code, "volume", value, facts, source="corridor.volume", pairs=pairs, **span
                    )
                )
        if not members:
            continue
        section: Section = region.section
        taken = taken_of(region, members, {**(junctions or {}), "": track.junctions})
        hashes.add(section.sha256)
        for area in section.areas:
            pairs = without_ranges(layer_pairs(members, area.points, area.code), taken.of_area(section, area))
            records.append(
                ctx.record(
                    entity,
                    f"layer.{area.code}.volume",
                    "volume",
                    pairs_volume(pairs),
                    facts,
                    source=f"section:{section.sha256}.area.{area.code}",
                    pairs=pairs,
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
        left_out = {item.name: taken.of_quantity(item.name) for item in section.quantities}
        values = region_quantities(design, index, members, left_out)
        types = named_types(resolve(section, overrides).parameters) if values else ()
        section_facts = {**facts, "track_types": types} if types else facts
        for name, (quantity, course) in values.items():
            dimension = dimension_name(quantity.dimension, section.name, name)
            records.append(
                ctx.record(
                    entity,
                    f"section.{name}",
                    dimension,
                    whole_count(quantity.value) if dimension == COUNT else quantity.value,
                    section_facts,
                    source=f"section:{section.sha256}.{name}",
                    without=left_out[name],
                    course=course,
                    **span,
                )
            )
    return records, hashes
