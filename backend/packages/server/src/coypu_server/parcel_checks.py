"""The parcels a corridor crosses (T-259): the "Parcels" table of the checks report and of the report export.

The corridor's footprint is its outline at the daylight points: for each design of the variant with a built
corridor, each unbroken stretch of sections (both sides with a daylight point, no section flagged as a
structure or without ground, as `coypu_design.sections.lines` breaks its daylight lines) is the polygon of
the left daylight points forward and the right ones back. A bridge's span is therefore not in the footprint.
The stretches of every corridor are unioned.

A parcel is read back from the records of a `cuzk-parcels` base-map source (`cuzk_parcels.parcel_outlines`),
its rings composed by the even-odd rule, so a hole is a hole. A parcel whose area within the footprint is
above `MIN_AREA_M2` is listed, with its number, its cadastral zone and that area, by zone and number. A
parcel in two parcel sources is listed once, from the first source by id. shapely is
imported when a table is made.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

from coypu_design.sections.lines import BREAK_FLAGS
from coypu_io_gis.providers.cuzk_parcels import FORMAT_ID, parcel_outlines
from coypu_model.sources import SourceKind

MIN_AREA_M2 = 1e-3  # an area below this is a touch, not a crossing


@dataclass(frozen=True)
class ParcelCrossing:
    """One parcel the footprint crosses: its national reference, number, cadastral zone code and the area
    [m²] within the footprint."""

    reference: str
    number: str
    zone: str
    area_m2: float


def _stretches(sections: Sequence[Any]) -> list[np.ndarray]:
    """The footprint polygons of one corridor's sections, each (n, 2) E, N, as the module docstring says."""
    out: list[np.ndarray] = []
    left: list[tuple[float, float]] = []
    right: list[tuple[float, float]] = []

    def close() -> None:
        if len(left) >= 2:
            out.append(np.array([*left, *reversed(right)], dtype=np.float64))
        left.clear()
        right.clear()

    for section in sections:
        offsets = [float(section.daylight_offset[side]) for side in (0, 1)]
        if int(section.flags) & BREAK_FLAGS or not all(np.isfinite(offsets)):
            close()
            continue
        ce, cn = float(section.centre[0]), float(section.centre[1])
        ae, an = float(section.across[0]), float(section.across[1])
        left.append((ce + offsets[0] * ae, cn + offsets[0] * an))
        right.append((ce + offsets[1] * ae, cn + offsets[1] * an))
    close()
    return out


def footprint(corridors: Iterable[Sequence[Any]]) -> Any | None:
    """The union of every corridor's footprint (shapely), or None when no corridor has a stretch."""
    from shapely import Polygon, make_valid, union_all

    polygons = []
    for sections in corridors:
        for ring in _stretches(sections):
            polygon = Polygon(ring)
            polygons.append(polygon if polygon.is_valid else make_valid(polygon))
    if not polygons:
        return None
    merged = union_all(polygons)
    return None if merged.is_empty else merged


def _parcel_shape(rings: Sequence[np.ndarray]) -> Any | None:
    """A parcel's rings as one area by the even-odd rule: a ring inside another is a hole."""
    from shapely import Polygon, make_valid

    shapes = []
    for ring in rings:
        if len(ring) < 4:
            continue
        polygon = Polygon(ring)
        shapes.append(polygon if polygon.is_valid else make_valid(polygon))
    if not shapes:
        return None
    shape = shapes[0]
    for other in shapes[1:]:
        shape = shape.symmetric_difference(other)
    return shape


def crossings(objects_by_source: Iterable[dict[str, object]], area: Any | None) -> tuple[ParcelCrossing, ...]:
    """The parcels of the sources' records that `area` crosses, by zone and number (module docstring)."""
    if area is None:
        return ()
    from shapely import STRtree

    outlines = []
    seen: set[str] = set()
    for objects in objects_by_source:
        for outline in parcel_outlines(objects):
            if outline.reference not in seen:
                seen.add(outline.reference)
                outlines.append(outline)
    shapes = [_parcel_shape(outline.rings) for outline in outlines]
    kept = [(outline, shape) for outline, shape in zip(outlines, shapes, strict=True) if shape is not None]
    if not kept:
        return ()
    tree = STRtree([shape for _outline, shape in kept])
    found: list[ParcelCrossing] = []
    for index in tree.query(area, predicate="intersects"):
        outline, shape = kept[int(index)]
        inside = float(shape.intersection(area).area)
        if inside > MIN_AREA_M2:
            found.append(ParcelCrossing(outline.reference, outline.number, outline.zone, inside))
    return tuple(sorted(found, key=lambda row: (row.zone, _number_key(row.number), row.reference)))


def _number_key(number: str) -> tuple[Any, ...]:
    """Parcel numbers in their natural order: 9 before 10, 12/2 before 12/10, a "st." prefix kept apart."""
    parts: list[Any] = []
    for part in number.replace("st.", "st. ").replace("/", " / ").split():
        parts.append((0, int(part), "") if part.isdigit() else (1, 0, part))
    return tuple(parts)


def parcel_sources(project: Any) -> list[dict[str, object]]:
    """The records of every `cuzk-parcels` base-map source of the project, by record key, in the order of the
    sources' ids."""
    found = []
    for _source_id, entry in sorted(project.sources.items()):
        dataset = entry.dataset
        if dataset.kind == SourceKind.BASEMAP and dataset.format_id == FORMAT_ID:
            found.append(
                {
                    record.key: entry.payloads[record.id]
                    for record in dataset.objects
                    if record.id in entry.payloads
                }
            )
    return found


def variant_corridors(project: Any, variant_id: str) -> list[Sequence[Any]]:
    """The sections of each built corridor of the variant's designs."""
    from coypu_document import migrations

    out = []
    for _row_id, row in sorted(project.design.items()):
        if row.kind != migrations.ALIGNMENT_DESIGN_KIND or row.variant_id != variant_id:
            continue
        build = project.corridors.get(row.id)
        if build is not None:
            out.append(tuple(build.corridor.sections))
    return out


def project_crossings(project: Any, variant_id: str) -> tuple[ParcelCrossing, ...]:
    """The parcels the variant's corridors cross, or () without a parcels source or a built corridor."""
    sources = parcel_sources(project)
    if not sources:
        return ()
    return crossings(sources, footprint(variant_corridors(project, variant_id)))
