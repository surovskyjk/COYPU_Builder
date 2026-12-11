"""Shapely work of the vector readers (T-150): raw geometry to context features, the clip test and the anchor.

The readers parse their file into `RawFeature`s in the source's own coordinates. `build_features` transforms
every coordinate once through the `CrsTransform` the import was resolved with (the coordinate-token rule of
`coypu_io_landxml/dialects.py` holds here too), keeps the features that meet the clip polygon whole, and
places each
one by its anchor point: a point is itself, a line the point at half its length, a polygon its representative
point. A feature that cannot be used (a zero-area polygon, or coordinates that are not finite after the
transform) is skipped and counted under the reason it was skipped for. Shapely is imported when first used, so
a plain import of this module needs no GIS extra.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from importlib import import_module
from typing import TYPE_CHECKING, Any

import numpy as np

from coypu_model.context import ContextFeature, GeometryType

if TYPE_CHECKING:
    from coypu_io_gis.sources.registry import CrsTransform

NON_FINITE_REASON = "has coordinates that are not finite after the transform"
ZERO_AREA_REASON = "has a degenerate or zero-area polygon"
MIN_POLYGON_AREA_M2 = 1e-6  # a square millimetre: a polygon of less is flat once it is projected


def shapely() -> Any:
    from coypu_io_gis.envelope import GisExtraMissing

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


def usable_polygons(polygons: Sequence[Sequence[np.ndarray]]) -> tuple[list[list[np.ndarray]], int]:
    """The polygons shapely can build from, and the number it cannot. A polygon shapely refuses is dropped on
    its
    own, so that no shapely or GEOS error escapes a vector reader (T-151 B, S2)."""
    shp = shapely()
    kept: list[list[np.ndarray]] = []
    dropped = 0
    for rings in polygons:
        if not len(rings):
            dropped += 1
            continue
        try:
            shp.Polygon(rings[0], rings[1:])
        except Exception:  # a ring shapely cannot build: this polygon alone is skipped and counted
            dropped += 1
            continue
        kept.append(list(rings))
    return kept, dropped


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
        if min(sizes) < 3 or _polygon_area(coords, parts, polygons) < MIN_POLYGON_AREA_M2:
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


ZERO_AREA_RELATIVE = 1e-9  # zero area: the signed area is this small against the shoelace products


def _shoelace_products(ring: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The two products of each edge of an open ring, from consecutive vertices: x_i * y_(i+1) and
    x_(i+1) * y_i. The ring is first moved to its first vertex, so the edge that closes the ring has zero
    products and is left out, and the area does not depend on how far the ring lies from the origin:
    S-JTSK coordinates are of the order of a million metres (T-150 B)."""
    shifted = np.asarray(ring, dtype=np.float64) - ring[0]
    x, y = shifted[:, 0], shifted[:, 1]
    return x[:-1] * y[1:], x[1:] * y[:-1]


def signed_area(ring: np.ndarray) -> float:
    """The shoelace area of an open ring, negative when it runs clockwise. The terms are summed with
    `math.fsum`, so the sum is the same whatever order a platform adds in (T-150 B, CI)."""
    if len(ring) < 3:
        return 0.0
    forward, backward = _shoelace_products(ring)
    return math.fsum((0.5 * (forward - backward)).tolist())


def zero_area(ring: np.ndarray, area: float | None = None) -> bool:
    """Whether an open ring has zero area, by rule and not by rounding (T-150 B, round 3). The rule compares
    the signed area with the magnitudes of the shoelace products, the scale at which the products cancel: a
    self-intersecting ring and a collinear ring both cancel to a residue far below ZERO_AREA_RELATIVE of that
    scale, wherever they lie and however they run, so the verdict does not turn on the platform's rounding.
    `area` is the ring's `signed_area` when the caller has computed it already, so that it is computed once
    (T-150 B, round 4)."""
    if len(ring) < 3:
        return True
    if area is None:
        area = signed_area(ring)
    forward, backward = _shoelace_products(ring)
    scale = 0.5 * math.fsum(np.abs(forward).tolist() + np.abs(backward).tolist())
    return abs(area) <= ZERO_AREA_RELATIVE * scale


REPEATED_RING_REASON = "a ring that repeats another ring of its record"


def canonical_ring(ring: np.ndarray) -> tuple[tuple[float, float], ...]:
    """The vertices of an open ring from its least vertex, in whichever direction gives the smaller sequence,
    so that a ring and its rotations or its reverse have one key (T-150 B, round 3; shared by both readers,
    T-150 B round 4)."""

    def from_least(points: list[tuple[float, float]]) -> tuple[tuple[float, float], ...]:
        start = points.index(min(points))
        return tuple(points[start:] + points[:start])

    points = [(float(x), float(y)) for x, y in np.asarray(ring, dtype=np.float64).tolist()]
    return min(from_least(points), from_least(points[::-1]))


def _polygon_area(coords: np.ndarray, parts: np.ndarray, polygons: np.ndarray) -> float:
    """The area of a polygon feature in its own coordinates: each exterior less its holes, summed exactly. It
    is not shapely's area, which is computed in the absolute project coordinates (T-150 B)."""
    pieces = np.split(coords, parts[1:])
    groups = np.split(np.arange(len(pieces)), polygons[1:])
    areas: list[float] = []
    for group in groups:
        areas.append(abs(signed_area(pieces[group[0]])))
        areas.extend(-abs(signed_area(pieces[index])) for index in group[1:])
    return math.fsum(areas)


MAX_NESTING_PAIRS = 1_000_000  # candidate pairs of rings a file may need to find what nests (T-150 B)
MAX_TOUCHING_VERTICES = 1_000_000  # vertices that boundary contacts between rings may cost (T-150 B, round 3)
_PROBE_CHUNK = 128  # probes per STRtree query, so that the candidate pairs are counted before they pile up


def nesting_limits() -> str:
    """The text of a refusal for rings that nest or touch past a limit, with the limits' values as they are
    when the refusal is raised, so that a limit changed at run time is the one named (T-150 B, round 4)."""
    return (
        f"nest in more candidate pairs than the limit MAX_NESTING_PAIRS = {MAX_NESTING_PAIRS}, "
        f"or touch in more vertices than the limit MAX_TOUCHING_VERTICES = {MAX_TOUCHING_VERTICES}"
    )


def _candidate_pairs(tree: Any, points: np.ndarray) -> tuple[np.ndarray, np.ndarray] | None:
    """The envelope pairs (probe, shell) of the STRtree, found in chunks of probes. None as soon as the pairs
    pass MAX_NESTING_PAIRS, so a file of concentric rings is refused before its pairs are all built."""
    probes: list[np.ndarray] = []
    shells: list[np.ndarray] = []
    total = 0
    for start in range(0, len(points), _PROBE_CHUNK):
        found = tree.query(points[start : start + _PROBE_CHUNK])
        total += found.shape[1]
        if total > MAX_NESTING_PAIRS:
            return None
        probes.append(found[0] + start)
        shells.append(found[1])
    if not probes:
        empty = np.zeros(0, dtype=np.intp)
        return empty, empty
    return np.concatenate(probes), np.concatenate(shells)


def _inside_pairs(
    probes: Sequence[np.ndarray], shells: Sequence[np.ndarray], *, distinct: bool
) -> tuple[np.ndarray, np.ndarray] | None:
    """The pairs (i, j) where ring probes[i] lies inside ring shells[j], or None over MAX_NESTING_PAIRS or
    MAX_TOUCHING_VERTICES (T-150 B). A ring lies inside when its first vertex is within the shell. A first
    vertex on the shell's boundary decides by the whole ring: the shell must cover the ring, and the ring must
    not cover the shell, so that a ring that touches its parent still nests, while two coincident rings, each
    covering the other, do not nest in each other. Each such contact costs both rings' vertices twice, for
    its two `covers` calls, and the total is held to MAX_TOUCHING_VERTICES. With `distinct`, a ring is never
    paired with itself: its first vertex lies on its own boundary. `probes` and `shells` may be one list."""
    shp = shapely()
    if not probes or not shells:
        empty = np.zeros(0, dtype=np.intp)
        return empty, empty
    probe_polygons = np.array([shp.Polygon(ring) for ring in probes], dtype=object)
    shell_polygons = (
        probe_polygons if shells is probes else np.array([shp.Polygon(ring) for ring in shells], dtype=object)
    )
    points = np.array([shp.Point(float(ring[0, 0]), float(ring[0, 1])) for ring in probes], dtype=object)
    candidates = _candidate_pairs(shp.STRtree(shell_polygons), points)
    if candidates is None:
        return None
    i, j = candidates
    if distinct:
        keep = i != j
        i, j = i[keep], j[keep]
    # A shell is prepared once and is the first argument of each predicate, so GEOS indexes its edges once,
    # not once per point; the cost of a big shell with many islands is then its size, not size times islands
    # (T-150 B, round 4).
    shp.prepare(shell_polygons)
    inside = shp.contains(shell_polygons[j], points[i])
    on_edge = shp.intersects(shell_polygons[j], points[i]) & ~inside
    if on_edge.any():
        contact_i, contact_j = i[on_edge], j[on_edge]
        probe_sizes = np.array([len(ring) for ring in probes], dtype=np.int64)
        shell_sizes = np.array([len(ring) for ring in shells], dtype=np.int64)
        touching = 2 * int((probe_sizes[contact_i] + shell_sizes[contact_j]).sum())
        if touching > MAX_TOUCHING_VERTICES:
            return None
        shell_covers = shp.covers(shell_polygons[contact_j], probe_polygons[contact_i])
        probe_covers = shp.covers(probe_polygons[contact_i], shell_polygons[contact_j])
        inside[on_edge] = shell_covers & ~probe_covers
    return i[inside], j[inside]


def nesting_depths(rings: Sequence[np.ndarray]) -> np.ndarray | None:
    """For each ring, how many other rings contain it (T-150 B). None when the rings nest in more than
    MAX_NESTING_PAIRS candidate pairs."""
    pairs = _inside_pairs(rings, rings, distinct=True)
    if pairs is None:
        return None
    return np.bincount(pairs[0], minlength=len(rings))


def host_of_holes(
    exteriors: Sequence[np.ndarray], areas: Sequence[float], holes: Sequence[np.ndarray]
) -> tuple[list[list[int]], list[int]] | None:
    """The holes each exterior ring hosts, and the holes that lie in no exterior (T-150 B). `areas` are the
    signed areas of the exteriors, computed once by the caller. A hole belongs to the smallest exterior that
    contains it. None when the holes and exteriors form more than MAX_NESTING_PAIRS candidate pairs."""
    hosts: list[list[int]] = [[] for _ in exteriors]
    if not exteriors or not holes:
        return hosts, list(range(len(holes)))
    pairs = _inside_pairs(holes, exteriors, distinct=False)
    if pairs is None:
        return None
    hole_ids, exterior_ids = pairs
    order = np.lexsort((np.abs(np.asarray(areas, dtype=np.float64))[exterior_ids], hole_ids))
    hole_sorted, exterior_sorted = hole_ids[order], exterior_ids[order]
    first = np.ones(len(hole_sorted), dtype=bool)
    first[1:] = hole_sorted[1:] != hole_sorted[:-1]
    best = dict(zip(hole_sorted[first].tolist(), exterior_sorted[first].tolist(), strict=True))
    orphans: list[int] = []
    for hole in range(len(holes)):
        if hole in best:
            hosts[best[hole]].append(hole)
        else:
            orphans.append(hole)
    return hosts, orphans


FEATURE_NBYTES = 256  # the cache's estimate of one feature's object, beside its coordinates and attributes


def raw_features_nbytes(raws: Sequence[RawFeature]) -> int:
    """The size estimate of parsed features for the parse cache (T-163, F81): the coordinates of each
    piece, the text of each attribute, and a fixed cost per feature for its object."""
    total = 0
    for raw in raws:
        total += FEATURE_NBYTES
        for piece in [*raw.lines, *(ring for polygon in raw.polygons for ring in polygon)]:
            total += int(piece.nbytes)
        total += sum(len(name) + len(str(value)) for name, value in raw.attributes.items())
    return total
