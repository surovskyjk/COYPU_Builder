"""Shapely work of the vector readers (T-150): raw geometry to context features, the clip test and the anchor.

The readers parse their file into `RawFeature`s in the source's own coordinates. `build_features` transforms
every coordinate once through the `CrsTransform` the import was resolved with (the coordinate-token rule of
`io/landxml/dialects.py` holds here too), keeps the features that meet the clip polygon whole, and places each
one by its anchor point: a point is itself, a line the point at half its length, a polygon its representative
point. A feature that cannot be used (a zero-area polygon, or coordinates that are not finite after the
transform) is skipped and counted under the reason it was skipped for. Shapely is imported when first used, so
a plain import of this module needs no GIS extra.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from importlib import import_module
from typing import Any

import numpy as np

from coypu_builder.domain.context import ContextFeature, GeometryType
from coypu_builder.io.gis.envelope import GisExtraMissing
from coypu_builder.io.sources.registry import CrsTransform

NON_FINITE_REASON = "has coordinates that are not finite after the transform"
ZERO_AREA_REASON = "has a degenerate or zero-area polygon"
MIN_POLYGON_AREA_M2 = 1e-6  # a square millimetre: a polygon of less is flat once it is projected


def shapely() -> Any:
    try:
        return import_module("shapely")
    except ImportError as exc:
        raise GisExtraMissing(
            "the 'shapely' package is not installed; install the optional GIS dependencies with "
            "`uv sync --extra gis`"
        ) from exc


@dataclass
class RawFeature:
    """One feature in the source's own coordinates, before the transform.

    A point or a line keeps its parts in `lines` (a point is a one-vertex part). A polygon keeps `polygons`, a
    list of polygons, each a list of rings with the exterior first. Rings may be closed or open."""

    key: str
    geometry: GeometryType
    lines: list[np.ndarray] = field(default_factory=list)
    polygons: list[list[np.ndarray]] = field(default_factory=list)
    attributes: Mapping[str, Any] = field(default_factory=dict)


def extent_of(raws: Sequence[RawFeature]) -> tuple[float, float, float, float] | None:
    """The plan extent of raw features, in their own coordinates, or None when none has a vertex."""
    arrays = [piece for raw in raws for piece in raw_pieces(raw) if len(piece)]
    if not arrays:
        return None
    stacked = np.vstack(arrays)
    low, high = stacked.min(axis=0), stacked.max(axis=0)
    return float(low[0]), float(low[1]), float(high[0]), float(high[1])


def open_ring(ring: np.ndarray) -> tuple[np.ndarray, bool]:
    """The ring without its repeated closing vertex, and whether the source closed it."""
    closed = len(ring) >= 2 and bool(np.array_equal(ring[0], ring[-1]))
    return (ring[:-1] if closed else ring), closed


def raw_from_shapely(key: str, geometry: Any, attributes: Mapping[str, Any]) -> RawFeature | None:
    """A shapely geometry as a `RawFeature`, or None for an empty geometry or a kind the readers do not
    keep."""
    shp = shapely()
    if geometry is None or geometry.is_empty:
        return None
    if isinstance(geometry, shp.Point):
        return RawFeature(key, GeometryType.POINT, [_xy(geometry)], attributes=attributes)
    if isinstance(geometry, shp.MultiPoint):
        points = [_xy(point) for point in geometry.geoms]
        return RawFeature(key, GeometryType.POINT, points, attributes=attributes)
    if isinstance(geometry, shp.LineString):
        return RawFeature(key, GeometryType.LINE, [_xy(geometry)], attributes=attributes)
    if isinstance(geometry, shp.MultiLineString):
        return RawFeature(
            key, GeometryType.LINE, [_xy(line) for line in geometry.geoms], attributes=attributes
        )
    if isinstance(geometry, shp.Polygon):
        return RawFeature(key, GeometryType.POLYGON, polygons=[_rings(geometry)], attributes=attributes)
    if isinstance(geometry, shp.MultiPolygon):
        rings = [_rings(polygon) for polygon in geometry.geoms]
        return RawFeature(key, GeometryType.POLYGON, polygons=rings, attributes=attributes)
    return None


def _xy(geometry: Any) -> np.ndarray:
    return shapely().get_coordinates(geometry, include_z=False)


def _rings(polygon: Any) -> list[np.ndarray]:
    """The rings of a shapely polygon, open: shapely repeats the first vertex of each ring, which is
    dropped."""
    return [open_ring(_xy(ring))[0] for ring in (polygon.exterior, *polygon.interiors)]


def raw_pieces(raw: RawFeature) -> list[np.ndarray]:
    """The arrays of a feature in order: its parts, or its rings, each with no closing vertex."""
    if raw.geometry is GeometryType.POLYGON:
        return [open_ring(ring)[0] for polygon in raw.polygons for ring in polygon]
    return list(raw.lines)


def build_features(
    raws: Sequence[RawFeature],
    transform: CrsTransform,
    clip: Any | None,
    skipped: dict[str, int] | None = None,
) -> list[ContextFeature]:
    """Transform every raw feature into the project CRS, keep those that meet `clip` (all when None), and
    place each by its anchor point. Features are kept whole. A feature that cannot be used is left out, and
    when `skipped` is given, its reason is counted there."""
    shp = shapely()
    pieces_of = [raw_pieces(raw) for raw in raws]
    flat = [piece for pieces in pieces_of for piece in pieces]
    if not flat:
        return []
    projected = transform(np.vstack(flat))
    features: list[ContextFeature] = []
    cursor = 0
    for raw, pieces in zip(raws, pieces_of, strict=True):
        sizes = [len(piece) for piece in pieces]
        coords = projected[cursor : cursor + sum(sizes)]
        cursor += sum(sizes)
        built = _feature(raw, coords, sizes, shp)
        if isinstance(built, str):
            if skipped is not None:
                skipped[built] = skipped.get(built, 0) + 1
            continue
        features.append(built)
    if clip is None:
        return features
    return [
        feature
        for feature in features
        if shp.intersects(
            clip, _geometry(feature.geometry, feature.coords, feature.parts, feature.polygons, shp)
        )
    ]


def _feature(raw: RawFeature, coords: np.ndarray, sizes: list[int], shp: Any) -> ContextFeature | str:
    """The feature in the project CRS, or the reason it is skipped."""
    if not bool(np.isfinite(coords).all()):
        return NON_FINITE_REASON
    parts = np.concatenate([[0], np.cumsum(sizes)[:-1]]).astype(np.int32)
    polygons = np.empty(0, dtype=np.int32)
    if raw.geometry is GeometryType.POLYGON:
        ring_counts = [len(polygon) for polygon in raw.polygons]
        polygons = np.concatenate([[0], np.cumsum(ring_counts)[:-1]]).astype(np.int32)
    coords = np.ascontiguousarray(coords, dtype=np.float64)
    if raw.geometry is GeometryType.POLYGON:
        if min(sizes) < 3 or _geometry(raw.geometry, coords, parts, polygons, shp).area < MIN_POLYGON_AREA_M2:
            return ZERO_AREA_REASON
    anchor = anchor_of(raw.geometry, coords, parts, polygons, shp)
    return ContextFeature(
        key=raw.key,
        geometry=raw.geometry,
        coords=coords,
        parts=parts,
        polygons=polygons,
        attributes=dict(raw.attributes),
        anchor=anchor,
    )


def _geometry(geometry: GeometryType, coords: np.ndarray, parts: np.ndarray, polygons: np.ndarray, shp: Any):
    """The feature's shapely geometry in the project CRS: a point, a line or a polygon, with holes."""
    pieces = np.split(coords, parts[1:])
    if geometry is GeometryType.POINT:
        if len(pieces) == 1:
            return shp.Point(float(coords[0, 0]), float(coords[0, 1]))
        return shp.MultiPoint([(float(e), float(n)) for e, n in coords])
    if geometry is GeometryType.LINE:
        lines = [shp.LineString(piece) for piece in pieces]
        return lines[0] if len(lines) == 1 else shp.MultiLineString(lines)
    groups = np.split(np.arange(len(pieces)), polygons[1:])
    shapes = [shp.Polygon(pieces[group[0]], [pieces[index] for index in group[1:]]) for group in groups]
    return shapes[0] if len(shapes) == 1 else shp.MultiPolygon(shapes)


def anchor_of(
    geometry: GeometryType,
    coords: np.ndarray,
    parts: np.ndarray,
    polygons: np.ndarray,
    shp: Any | None = None,
) -> tuple[float, float]:
    """The point that places a feature in one tile: itself for a point (the first of several), the point at
    half the length for a line, and shapely's representative point for a polygon. A polygon whose
    representative point is empty, which only a degenerate polygon gives, is placed at its first vertex."""
    shp = shp or shapely()
    if geometry is GeometryType.POINT:
        e, n = coords[0]
    elif geometry is GeometryType.LINE:
        line = _geometry(geometry, coords, parts, polygons, shp)
        point = shp.line_interpolate_point(line, line.length / 2.0)
        e, n = point.x, point.y
    else:
        point = _geometry(geometry, coords, parts, polygons, shp).representative_point()
        if point.is_empty:
            e, n = coords[0]
        else:
            e, n = point.x, point.y
    return float(e), float(n)


def signed_area(ring: np.ndarray) -> float:
    """The shoelace area of an open ring, negative when it runs clockwise. The ring is first moved to its
    first vertex, so the area does not depend on how far the ring lies from the origin: S-JTSK coordinates are
    of the order of a million metres (T-150 B)."""
    if len(ring) < 3:
        return 0.0
    shifted = np.asarray(ring, dtype=np.float64) - ring[0]
    x, y = shifted[:, 0], shifted[:, 1]
    return 0.5 * float(np.dot(x, np.roll(y, -1)) - np.dot(np.roll(x, -1), y))


def containers(rings: Sequence[np.ndarray]) -> list[list[int]]:
    """For each ring, the indices of the other rings whose area holds its first vertex (T-150 B). A ring's own
    representative point can lie inside a ring it encloses, so the first vertex is the probe. An STRtree finds
    the candidates, so the cost stays near linear in the number of rings."""
    shp = shapely()
    shells = [shp.Polygon(ring) for ring in rings]
    found: list[list[int]] = [[] for _ in rings]
    if len(shells) < 2:
        return found
    points = [shp.Point(float(ring[0, 0]), float(ring[0, 1])) for ring in rings]
    pairs = shp.STRtree(shells).query(points, predicate="within")
    for point, shell in zip(pairs[0].tolist(), pairs[1].tolist(), strict=True):
        if point != shell:
            found[point].append(shell)
    return found


def host_of_holes(
    exteriors: Sequence[np.ndarray], holes: Sequence[np.ndarray]
) -> tuple[list[list[int]], list[int]]:
    """The holes each exterior ring hosts, and the holes that lie in no exterior (T-150 B). A hole belongs to
    the smallest exterior that contains its first vertex, found through an STRtree of the
    exteriors."""
    shp = shapely()
    hosts: list[list[int]] = [[] for _ in exteriors]
    if not exteriors or not holes:
        return hosts, list(range(len(holes)))
    shells = [shp.Polygon(ring) for ring in exteriors]
    areas = [shell.area for shell in shells]
    points = [shp.Point(float(hole[0, 0]), float(hole[0, 1])) for hole in holes]
    pairs = shp.STRtree(shells).query(points, predicate="within")
    best: dict[int, int] = {}
    for hole, exterior in zip(pairs[0].tolist(), pairs[1].tolist(), strict=True):
        if hole not in best or areas[exterior] < areas[best[hole]]:
            best[hole] = exterior
    orphans: list[int] = []
    for hole in range(len(holes)):
        if hole in best:
            hosts[best[hole]].append(hole)
        else:
            orphans.append(hole)
    return hosts, orphans
