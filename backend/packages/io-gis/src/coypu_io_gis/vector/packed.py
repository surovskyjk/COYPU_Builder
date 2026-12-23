"""The flat form in which the JSON and XML readers hand their parsed features across a process boundary
(T-151 B, F75).

A parse runs in a child process for a large file (`coypu_io_gis/jobs.py`), and what it returns crosses the
pipe in the fixed binary form that `coypu_io_gis/jobs.py` encodes and decodes. Nothing the child sends is
unpickled: the parent checks the arrays with `check_packed` before it builds anything from them (T-151 B, fix
round 3). One Python object per feature would stall the event loop again, so a parse returns a `ParsedFile`: a
few numpy arrays of coordinates and offsets, and one bytes blob holding each feature's key and attributes as
JSON. The parent turns the blob back into `RawFeature`s feature by feature, as it builds them.

`pack_raws` and `unpack_raws` are exact inverses, and every reader goes through them, in a child process or in
the thread, so a process parse and a thread parse of one file give the same features.

The registry, the runner and the job module are imported inside the functions that use them: a child process
that only parses needs none of them, and they pull in SciPy (T-151 B, S4).
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np

from coypu_io_gis.sources.warned import reported, warned
from coypu_io_gis.vector.features import RawFeature, build_features, extent_of
from coypu_model.buildings import suggested_attribute_names
from coypu_model.context import GeometryType, feature_hash
from coypu_model.sources import ImportSettings, SourceKind
from coypu_protocol.messages import MessageRef

if TYPE_CHECKING:
    from coypu_io_gis.sources.registry import CrsTransform, ImportedObject, InspectReport

_TYPES = (GeometryType.POINT, GeometryType.LINE, GeometryType.POLYGON)
_CODE = {geometry: code for code, geometry in enumerate(_TYPES)}
CONTAINERS_PER_CHECK = 4096  # objects and lists `nesting_depth` walks between two checks, about 5 ms

# The array fields of `PackedRaws`, in declared order, with the dtype and ndim each must have on the wire. The
# records blob is not in it: it crosses as one section of its own (T-151 B, fix round 3).
ARRAY_FIELDS: tuple[tuple[str, str, int], ...] = (
    ("geometry", "|u1", 1),
    ("feature_pieces", "<i8", 1),
    ("feature_polygons", "<i8", 1),
    ("polygon_start", "<i8", 1),
    ("polygon_rings", "<i8", 1),
    ("piece_offsets", "<i8", 1),
    ("coords", "<f8", 2),
    ("record_offsets", "<i8", 1),
)


@dataclass(frozen=True)
class PackedRaws:
    """N features, each a point, a line or a polygon, in the source's own coordinates.

    Feature i's pieces are `feature_pieces[i]` up to `feature_pieces[i + 1]`, and a piece k is the vertices
    `coords[piece_offsets[k]:piece_offsets[k + 1]]`. A polygon feature's polygons are `feature_polygons[i]` up
    to `feature_polygons[i + 1]`; polygon j's rings are the `polygon_rings[j]` pieces from `polygon_start[j]`,
    exterior first. Feature i's key and attributes are the JSON object
    `records[record_offsets[i]:record_offsets[i + 1]]`, a `[key, attributes]` pair."""

    geometry: np.ndarray  # uint8 (n,): 0 point, 1 line, 2 polygon
    feature_pieces: np.ndarray  # int64 (n + 1,)
    feature_polygons: np.ndarray  # int64 (n + 1,)
    polygon_start: np.ndarray  # int64 (q,)
    polygon_rings: np.ndarray  # int64 (q,)
    piece_offsets: np.ndarray  # int64 (p + 1,)
    coords: np.ndarray  # float64 (v, 2)
    records: bytes
    record_offsets: np.ndarray  # int64 (n + 1,)


@dataclass(frozen=True)
class ParsedFile:
    """What a reader's parse of one file gives: the declared CRS, the counted warnings, and the features.

    `axis_order` is the order the file's coordinates are in, "EN" or "NE" (T-151 B, S5): a CityGML file
    whose CRS is a north-first authority CRS says "NE"; the reader swaps its coordinates when the import
    chose `auto`."""

    declared_crs: str | None
    packed: PackedRaws
    messages: tuple[MessageRef, ...]  # keyed (T-250); they cross from a child process as key, args, English
    counts: Mapping[str, int]
    axis_order: str = "EN"


def _check_offsets(name: str, offsets: np.ndarray, segments: int, end: int) -> None:
    """`offsets` must have `segments + 1` entries, starting at 0, never decreasing, and ending at `end`."""
    if len(offsets) != segments + 1:
        raise ValueError(f"{name} has {len(offsets)} entries, not {segments + 1}")
    if offsets[0] != 0:
        raise ValueError(f"{name} does not start at 0")
    if np.any(np.diff(offsets) < 0):
        raise ValueError(f"{name} decreases")
    if offsets[-1] != end:
        raise ValueError(f"{name} ends at {offsets[-1]}, not {end}")


def check_packed(packed: PackedRaws) -> None:
    """Raises `ValueError` unless `packed` is a consistent form (T-151 B, fix round 3).

    The parent runs it on every decoded reply, before any feature is built, and the thread path's tests run it
    on every `pack_raws` result, so the two cannot drift apart. It checks the offsets, the geometry codes and
    the polygon ranges; the dtypes and shapes are checked where the arrays are read."""
    count = len(packed.geometry)
    if packed.coords.ndim != 2 or packed.coords.shape[1] != 2:
        raise ValueError("coords does not have 2 columns")
    if len(packed.piece_offsets) < 1:
        raise ValueError("piece_offsets is empty")
    pieces = len(packed.piece_offsets) - 1
    polygons = len(packed.polygon_start)
    _check_offsets("feature_pieces", packed.feature_pieces, count, pieces)
    _check_offsets("feature_polygons", packed.feature_polygons, count, polygons)
    _check_offsets("piece_offsets", packed.piece_offsets, pieces, len(packed.coords))
    _check_offsets("record_offsets", packed.record_offsets, count, len(packed.records))
    if len(packed.polygon_rings) != polygons:
        raise ValueError("polygon_start and polygon_rings differ in length")
    if count and int(packed.geometry.max()) > len(_TYPES) - 1:
        raise ValueError("a geometry code is not 0, 1 or 2")
    if polygons and (
        np.any(packed.polygon_start < 0)
        or np.any(packed.polygon_rings < 0)
        or np.any(packed.polygon_start + packed.polygon_rings > pieces)
    ):
        raise ValueError("a polygon lies outside the pieces")


def nesting_depth(document: Any, check: Callable[[], None] = lambda: None) -> int:
    """The deepest container in a decoded JSON document, found iteratively, so that a deep file cannot
    exhaust the stack. Only containers are pushed: a scalar has no children to count. The walk takes longer
    than the decode, so it calls `check` before every `CONTAINERS_PER_CHECK` containers: a parse passes the
    check of its token."""
    deepest = 0
    walked = 0
    stack: list[tuple[Any, int]] = [(document, 1)]
    while stack:
        if walked % CONTAINERS_PER_CHECK == 0:
            check()
        walked += 1
        item, depth = stack.pop()
        if isinstance(item, dict):
            children: Iterable[Any] = item.values()
        elif isinstance(item, list):
            children = item
        else:
            continue
        deepest = max(deepest, depth)
        stack.extend((child, depth + 1) for child in children if isinstance(child, (dict, list)))
    return deepest


_EPSG = re.compile(r"EPSG(?:::?|/(?:0/)?)(?:[\d.]+:)?(\d+)", re.IGNORECASE)


def epsg_code(name: str) -> str | None:
    """The EPSG code a CRS name gives, or None when pyproj does not know it (T-151 B, S5).

    The first code in the name is the one taken, so a compound name takes its horizontal part: a URN of a
    horizontal and a vertical CRS, or `EPSG:25832+5783`. A versioned URN (`EPSG:6.12:25832`) and the URL form
    (`http://www.opengis.net/def/crs/EPSG/0/4326`) both give their code."""
    from pyproj import CRS
    from pyproj.exceptions import CRSError  # deferred: pyproj is slow to import at start-up

    match = _EPSG.search(name)
    if match is None:
        return None
    code = f"EPSG:{int(match.group(1))}"
    try:
        CRS.from_user_input(code)
    except CRSError:
        return None
    return code


def north_first(code: str) -> bool:
    """True when the first axis of the CRS is north or south, that is, its coordinates are latitude first."""
    from pyproj import CRS

    direction = CRS.from_user_input(code).axis_info[0].direction
    return direction in ("north", "south")


def _offsets(sizes: Sequence[int]) -> np.ndarray:
    return np.concatenate([[0], np.cumsum(np.asarray(sizes, dtype=np.int64))]).astype(np.int64)


def pack_raws(raws: Sequence[RawFeature]) -> PackedRaws:
    geometry = np.array([_CODE[raw.geometry] for raw in raws], dtype=np.uint8)
    feature_pieces: list[int] = [0]
    feature_polygons: list[int] = [0]
    polygon_start: list[int] = []
    polygon_rings: list[int] = []
    piece_lengths: list[int] = []
    pieces: list[np.ndarray] = []
    records: list[bytes] = []
    for raw in raws:
        if raw.geometry is GeometryType.POLYGON:
            found = [ring for polygon in raw.polygons for ring in polygon]
            first = feature_pieces[-1]
            for polygon in raw.polygons:
                polygon_start.append(first)
                polygon_rings.append(len(polygon))
                first += len(polygon)
            feature_polygons.append(feature_polygons[-1] + len(raw.polygons))
        else:
            found = list(raw.lines)
            feature_polygons.append(feature_polygons[-1])
        pieces.extend(found)
        feature_pieces.append(feature_pieces[-1] + len(found))
        piece_lengths.extend(len(piece) for piece in found)
        records.append(json.dumps([raw.key, dict(raw.attributes)], separators=(",", ":")).encode("ascii"))
    coords = np.vstack(pieces).astype(np.float64) if pieces else np.empty((0, 2), dtype=np.float64)
    blob = b"".join(records)
    return PackedRaws(
        geometry=geometry,
        feature_pieces=np.asarray(feature_pieces, dtype=np.int64),
        feature_polygons=np.asarray(feature_polygons, dtype=np.int64),
        polygon_start=np.asarray(polygon_start, dtype=np.int64),
        polygon_rings=np.asarray(polygon_rings, dtype=np.int64),
        piece_offsets=_offsets(piece_lengths),
        coords=coords,
        records=blob,
        record_offsets=_offsets([len(record) for record in records]),
    )


_MALFORMED_RECORD = "a feature record is malformed"


def _record(blob: bytes) -> tuple[str, dict[str, Any]]:
    """The `[key, attributes]` pair of one record. A record a child sent is not trusted (T-151 B, fix
    round 3): anything that is not a two-item list of a string key and an object of attributes is refused."""
    try:
        decoded = json.loads(blob)
    except (ValueError, RecursionError):
        raise ValueError(_MALFORMED_RECORD) from None
    if type(decoded) is not list or len(decoded) != 2:
        raise ValueError(_MALFORMED_RECORD)
    key, attributes = decoded
    if type(key) is not str or type(attributes) is not dict:
        raise ValueError(_MALFORMED_RECORD)
    return key, attributes


def unpack_raws(packed: PackedRaws) -> list[RawFeature]:
    """The features of a `PackedRaws`, as views of its coordinates, one at a time."""
    feature_pieces = packed.feature_pieces
    feature_polygons = packed.feature_polygons
    piece_offsets = packed.piece_offsets
    coords = packed.coords
    features: list[RawFeature] = []
    for index in range(len(packed.geometry)):
        key, attributes = _record(
            packed.records[packed.record_offsets[index] : packed.record_offsets[index + 1]]
        )
        geometry = _TYPES[int(packed.geometry[index])]
        first, last = int(feature_pieces[index]), int(feature_pieces[index + 1])
        pieces = [coords[piece_offsets[k] : piece_offsets[k + 1]] for k in range(first, last)]
        if geometry is GeometryType.POLYGON:
            polygons = []
            for j in range(int(feature_polygons[index]), int(feature_polygons[index + 1])):
                start = int(packed.polygon_start[j])
                count = int(packed.polygon_rings[j])
                polygons.append(pieces[start - first : start - first + count])
            features.append(RawFeature(key, geometry, polygons=polygons, attributes=attributes))
        else:
            features.append(RawFeature(key, geometry, lines=pieces, attributes=attributes))
    return features


def _parse_key(format_id: str, path: Path, target: str, limit_bytes: int | None) -> tuple:
    """The key of one parse, on the file's content (T-163 contract 5, F81): the reader's id, the SHA-256 of
    the bytes, the size, the parse target and the byte cap that decides whether the file is refused. The path
    and the mtime are not in it, so the inspect's copy of a file and the import's working copy share one
    parse, and a file whose bytes changed, even at the same size and mtime, is parsed again."""
    from coypu_io_gis.sources.registry import content_digest

    return (format_id, content_digest(path), path.stat().st_size, target, limit_bytes)


def parse_once(format_id: str, path: Path, target: str, limit_bytes: int | None = None) -> ParsedFile:
    """The parse of `path` by the module-level function `target`, computed once per import run (T-150, F8).
    A large file is parsed in a child process (`coypu_io_gis/jobs.py`). A file over `limit_bytes`, the
    reader's byte cap, is refused before any child starts. Inside a parse scope the parse is kept by content
    (`_parse_key`)."""
    from coypu_io_gis.jobs import run_parse
    from coypu_io_gis.sources.registry import in_parse_scope, parsed_once

    path = Path(path)
    if not in_parse_scope():
        return run_parse(target, path, limit_bytes)
    key = _parse_key(format_id, path, target, limit_bytes)
    return parsed_once(key, lambda: run_parse(target, path, limit_bytes))


def raws_once(format_id: str, path: Path, target: str, limit_bytes: int | None = None) -> list[RawFeature]:
    """The features of `parse_once`, unpacked once per import run as well."""
    from coypu_io_gis.sources.registry import in_parse_scope, parsed_once

    path = Path(path)
    if not in_parse_scope():
        return unpack_raws(parse_once(format_id, path, target, limit_bytes).packed)
    key = (*_parse_key(format_id, path, target, limit_bytes), "raws")
    return parsed_once(key, lambda: unpack_raws(parse_once(format_id, path, target, limit_bytes).packed))


def inspect_parsed(format_id: str, parsed: ParsedFile, raws: Sequence[RawFeature]) -> InspectReport:
    from coypu_io_gis.sources.registry import InspectReport

    warnings = tuple(parsed.messages)
    if not raws:
        warnings = (*warnings, warned("vector.no_feature"))
    height, floors = suggested_attribute_names(key for raw in raws for key in raw.attributes)
    east_first = _swapped(raws) if parsed.axis_order == "NE" else raws
    return InspectReport(
        format_id=format_id,
        kind=SourceKind.BUILDINGS,
        declared_crs=parsed.declared_crs,
        extent=extent_of(east_first),
        counts=dict(parsed.counts),
        suggested=ImportSettings(
            horizontal_crs=parsed.declared_crs, height_attribute=height, floors_attribute=floors
        ),
        licence_hint=None,
        **reported(warnings),
    )


def _swapped(raws: Sequence[RawFeature]) -> list[RawFeature]:
    """The same features with each vertex's two coordinates exchanged, as copies."""

    def flip(piece: np.ndarray) -> np.ndarray:
        return np.ascontiguousarray(piece[:, ::-1])

    return [
        RawFeature(
            raw.key,
            raw.geometry,
            lines=[flip(piece) for piece in raw.lines],
            polygons=[[flip(ring) for ring in polygon] for polygon in raw.polygons],
            attributes=raw.attributes,
        )
        for raw in raws
    ]


def _order_warning(
    name: str, transform: CrsTransform, raws: Sequence[RawFeature], axis_order: str
) -> MessageRef | None:
    """One warning when the file's coordinates lie outside the area of use of their CRS read in the order
    the file says, and inside it read the other way round (T-151 B, S5). It is never an automatic swap."""
    from pyproj import CRS, Transformer
    from pyproj.exceptions import ProjError

    extent = extent_of(raws)
    crs = transform.source_crs.crs
    area = crs.area_of_use
    if extent is None or area is None:
        return None
    unit = transform.linear_unit_m
    x = (extent[0] + extent[2]) / 2 * unit
    y = (extent[1] + extent[3]) / 2 * unit
    to_lonlat = Transformer.from_crs(crs, CRS.from_epsg(4326), always_xy=True)
    chosen, swapped = ((x, y), (y, x)) if axis_order == "EN" else ((y, x), (x, y))

    def inside(point: tuple[float, float]) -> bool:
        try:
            lon, lat = to_lonlat.transform(*point)
        except ProjError:
            return False
        return bool(area.west <= lon <= area.east and area.south <= lat <= area.north)

    if inside(chosen) or not inside(swapped):
        return None
    other = "NE" if axis_order == "EN" else "EN"
    return warned("vector.order_swapped", name=name, crs=crs.name, order=axis_order, other=other)


def read_parsed(
    raws: Sequence[RawFeature],
    transform: CrsTransform,
    clip_polygon: Any | None,
    *,
    axis_order: str = "EN",
    name: str | None = None,
) -> list[ImportedObject]:
    """The features that meet the clip, in the project CRS, as the reader's objects. Features the transform or
    the clip leave out are counted in a note, never printed (F77).

    With `name` (the file's name), the import chose `auto` for the coordinate order, and the reader says
    `axis_order` "NE", the coordinates are exchanged before the transform, and a file whose coordinates fit
    their CRS only the other way round gets one warning (T-151 B, S5). An explicit order always wins."""
    from coypu_io_gis.sources.registry import ImportedObject
    from coypu_io_gis.sources.runner import note

    if name is not None and transform.coordinate_order == "auto":
        warning = _order_warning(name, transform, raws, axis_order)
        if warning is not None:
            note(warning)
        if axis_order == "NE":
            raws = _swapped(raws)
    skipped: dict[str, int] = {}
    features = build_features(list(raws), transform, clip_polygon, skipped)
    for reason, count in skipped.items():
        note(warned("vector.features_skipped", count=count, reason=reason))
    return [ImportedObject(feature.key, feature_hash(feature), feature) for feature in features]
