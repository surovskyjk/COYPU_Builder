"""GeoJSON reader (RFC 7946): a FeatureCollection or a Feature, read whole, as context features (T-150).

Coordinates are longitude and latitude in EPSG:4326 unless a legacy `crs` member names another EPSG code, so
the native order is EN. A file is refused above `MAX_GEOJSON_BYTES`, and when it nests deeper than
`MAX_NESTING` levels: both are checked before any feature is read. The file is decoded with msgspec, once per
import run. A feature the readers cannot use is skipped with a counted reason: no geometry, an empty one, a
geometry type the readers do not keep, a coordinate that is not a number, one that overflows, or a polygon of
no area.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import msgspec
import numpy as np
from pyproj import CRS
from pyproj.exceptions import CRSError

from coypu_builder.domain.buildings import suggested_attribute_names
from coypu_builder.domain.context import (
    CONTEXT_KINDS,
    GeometryType,
    check_feature_vertices,
    check_totals,
    clean_attributes,
    feature_hash,
)
from coypu_builder.domain.sources import ImportSettings, SourceKind
from coypu_builder.io.sources.registry import CrsTransform, ImportedObject, InspectReport, parsed_once
from coypu_builder.io.sources.runner import note
from coypu_builder.io.vector.features import RawFeature, build_features, extent_of, open_ring, raw_pieces

FORMAT_ID = "geojson"
MAX_GEOJSON_BYTES = 128 * 1024 * 1024
MAX_NESTING = 64  # the deepest a value may nest: the root object is level 1
_HEAD = 1 << 16
_TYPE_MEMBER = re.compile(rb'"type"\s*:\s*"(FeatureCollection|Feature)"')
_EPSG_NAME = re.compile(r"EPSG:+:?(\d+)$")
_SHOWN = 80  # characters of a name from the file that a warning shows
_decoder = msgspec.json.Decoder()


class _Skip(Exception):
    """A feature the readers cannot use, and the reason in the words of the warning."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass
class _Parsed:
    declared_crs: str | None
    raws: list[RawFeature] = field(default_factory=list)
    messages: list[str] = field(default_factory=list)
    counts: dict[str, int] = field(default_factory=dict)


def _nesting(document: Any) -> int:
    """The deepest container in `document`, iteratively, so a deep file cannot exhaust the stack. Only
    containers are pushed: a scalar has no children to count."""
    deepest = 0
    stack: list[tuple[Any, int]] = [(document, 1)]
    while stack:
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


def _load(path: Path) -> Any:
    name = Path(path).name
    size = Path(path).stat().st_size
    if size > MAX_GEOJSON_BYTES:
        raise ValueError(f"'{name}' is {size} bytes, more than the limit of {MAX_GEOJSON_BYTES} bytes")
    try:
        document = _decoder.decode(Path(path).read_bytes())
    except RecursionError:
        raise ValueError(f"'{name}' is nested deeper than {MAX_NESTING} levels") from None
    except msgspec.DecodeError as exc:
        raise ValueError(f"'{name}' is not valid JSON: {exc}") from None
    if _nesting(document) > MAX_NESTING:
        raise ValueError(f"'{name}' is nested deeper than {MAX_NESTING} levels")
    return document


def _declared_crs(document: dict[str, Any], messages: list[str]) -> str | None:
    crs = document.get("crs")
    if crs is None:
        return "EPSG:4326"  # RFC 7946: WGS 84, longitude first
    properties = crs.get("properties") if isinstance(crs, dict) else None
    name = properties.get("name") if isinstance(properties, dict) else None
    if not isinstance(crs, dict) or crs.get("type") != "name" or not isinstance(name, str):
        messages.append("the crs member names no coordinate reference system; none is assumed")
        return None
    upper = name.upper()
    if "CRS84" in upper:
        return "EPSG:4326"
    match = _EPSG_NAME.search(upper)
    if match is not None:
        code = f"EPSG:{int(match.group(1))}"
        try:
            CRS.from_user_input(code)
        except CRSError:
            pass
        else:
            return code
    messages.append(f"the crs member names '{name[:_SHOWN]}', which is not an EPSG code; none is assumed")
    return None


def _number(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise _Skip("has a coordinate that is not a number")
    try:
        return float(value)
    except OverflowError:
        raise _Skip("has a coordinate that overflows") from None


def _positions(coordinates: Any) -> np.ndarray:
    if not isinstance(coordinates, list):
        raise _Skip("has coordinates that are not a list")
    if not coordinates:
        return np.empty((0, 2), dtype=np.float64)
    values = []
    for position in coordinates:
        if not isinstance(position, list) or len(position) < 2:
            raise _Skip("has a position that is not a pair of numbers")
        values.append([_number(position[0]), _number(position[1])])
    return np.asarray(values, dtype=np.float64)


def _geometry(
    geometry: Any, unclosed: list[int]
) -> tuple[GeometryType, list[np.ndarray], list[list[np.ndarray]]]:
    """The geometry's type and raw arrays. Raises `_Skip` with the reason the feature is skipped."""
    if geometry is None:
        raise _Skip("has no geometry")
    if not isinstance(geometry, dict):
        raise _Skip("has a geometry that is not an object")
    kind = geometry.get("type")
    coordinates = geometry.get("coordinates")
    if kind == "Point":
        points = _positions([coordinates] if coordinates else [])
        if not len(points):
            raise _Skip("has an empty geometry")
        return GeometryType.POINT, [points], []
    if kind == "MultiPoint":
        points = _positions(coordinates)
        if not len(points):
            raise _Skip("has an empty geometry")
        return GeometryType.POINT, [points[i : i + 1] for i in range(len(points))], []
    if kind == "LineString":
        line = _positions(coordinates)
        if len(line) < 2:
            raise _Skip("has a line with fewer than two vertices")
        return GeometryType.LINE, [line], []
    if kind == "MultiLineString":
        lines = [_positions(line) for line in _list(coordinates)]
        if not lines or any(len(line) < 2 for line in lines):
            raise _Skip("has a line with fewer than two vertices")
        return GeometryType.LINE, lines, []
    if kind == "Polygon":
        polygons = [_rings(_list(coordinates), unclosed)]
    elif kind == "MultiPolygon":
        polygons = [_rings(_list(polygon), unclosed) for polygon in _list(coordinates)]
    else:
        raise _Skip(f"has a geometry type the readers do not keep: '{str(kind)[:_SHOWN]}'")
    if not polygons or any(not polygon for polygon in polygons):
        raise _Skip("has an empty geometry")
    if any(len(ring) < 3 for polygon in polygons for ring in polygon):
        raise _Skip("has a ring with fewer than three vertices")
    return GeometryType.POLYGON, [], polygons


def _list(value: Any) -> list[Any]:
    if not isinstance(value, list):
        raise _Skip("has coordinates that are not a list")
    return value


def _rings(rings: list[Any], unclosed: list[int]) -> list[np.ndarray]:
    found = []
    for ring in rings:
        positions = _positions(ring)
        opened, closed = open_ring(positions)
        if not closed and len(positions):
            unclosed[0] += 1
        found.append(opened)
    return found


def _parse_document(path: Path) -> _Parsed:
    document = _load(path)
    if not isinstance(document, dict):
        raise ValueError(f"'{Path(path).name}' is not a GeoJSON object")
    kind = document.get("type")
    if kind == "FeatureCollection":
        features = document.get("features")
        if not isinstance(features, list):
            raise ValueError(f"'{Path(path).name}' has no features list")
    elif kind == "Feature":
        features = [document]
    else:
        raise ValueError(f"'{Path(path).name}' is not a GeoJSON FeatureCollection or Feature")
    messages: list[str] = []
    parsed = _Parsed(declared_crs=_declared_crs(document, messages), messages=messages)
    ids = [feature.get("id") if isinstance(feature, dict) else None for feature in features]
    own_ids = all(isinstance(i, (str, int)) and not isinstance(i, bool) for i in ids)
    own_ids = own_ids and len({str(i) for i in ids}) == len(ids)
    keys = [str(i) if own_ids else f"feature:{index}" for index, i in enumerate(ids)]
    skipped: dict[str, int] = {}
    unclosed = [0]
    dropped_attributes = 0
    counts: dict[str, int] = {}
    vertices = 0
    for index, feature in enumerate(features):
        try:
            if not isinstance(feature, dict) or feature.get("type") != "Feature":
                raise _Skip("is not a Feature object")
            geometry, lines, polygons = _geometry(feature.get("geometry"), unclosed)
            raw = RawFeature(keys[index], geometry, lines=lines, polygons=polygons)
        except _Skip as skip:
            skipped[skip.reason] = skipped.get(skip.reason, 0) + 1
            continue
        properties = feature.get("properties")
        attributes, dropped = clean_attributes(properties if isinstance(properties, dict) else {})
        dropped_attributes += dropped
        raw.attributes = attributes
        vertex_count = sum(len(piece) for piece in raw_pieces(raw))
        check_feature_vertices(vertex_count)
        parsed.raws.append(raw)
        counts[geometry.value] = counts.get(geometry.value, 0) + 1
        vertices += vertex_count
        check_totals(len(parsed.raws), vertices)
    for reason, count in skipped.items():
        parsed.messages.append(f"{count} feature(s) skipped: a feature {reason}")
    if unclosed[0]:
        parsed.messages.append(
            f"{unclosed[0]} polygon ring(s) are not closed in the file; they are read as closed"
        )
    if dropped_attributes:
        parsed.messages.append(
            f"{dropped_attributes} attribute value(s) dropped: nested or non-finite values, names over 64 "
            "characters, or attributes past the first 32 of a feature"
        )
    parsed.counts = counts
    return parsed


def _parse(path: Path) -> _Parsed:
    """The parsed file. Inside an import run the file is parsed once, though both its inspect and its read
    ask for it (T-150, F8)."""
    stat = Path(path).stat()
    key = (FORMAT_ID, str(Path(path).absolute()), stat.st_size, stat.st_mtime_ns)
    return parsed_once(key, lambda: _parse_document(path))


class GeoJsonReader:
    """Context features from a GeoJSON file. It reads the kind the import chose. The `kind` in the inspect
    report is the first of its kinds, which `inspect_source` replaces with the requested kind."""

    format_id = FORMAT_ID
    kinds = CONTEXT_KINDS
    suffixes = (".geojson", ".json")
    native_order = "EN"
    attribute_scheme = "none"

    def sniff(self, path: Path) -> bool:
        try:
            with Path(path).open("rb") as handle:
                head = handle.read(_HEAD)
        except OSError:
            return False
        return _TYPE_MEMBER.search(head) is not None

    def inspect(self, path: Path) -> InspectReport:
        parsed = _parse(path)
        warnings = tuple(parsed.messages)
        if not parsed.raws:
            warnings = (*warnings, "no feature of the file can be read")
        height, floors = suggested_attribute_names(key for raw in parsed.raws for key in raw.attributes)
        return InspectReport(
            format_id=FORMAT_ID,
            kind=SourceKind.BUILDINGS,
            declared_crs=parsed.declared_crs,
            extent=extent_of(parsed.raws),
            counts=parsed.counts,
            suggested=ImportSettings(
                horizontal_crs=parsed.declared_crs, height_attribute=height, floors_attribute=floors
            ),
            licence_hint=None,
            warnings=warnings,
        )

    def read(
        self, path: Path, settings: ImportSettings, transform: CrsTransform, clip_polygon: object | None
    ) -> Iterable[ImportedObject]:
        parsed = _parse(path)
        skipped: dict[str, int] = {}
        features = build_features(parsed.raws, transform, clip_polygon, skipped)
        for reason, count in skipped.items():
            note(f"{count} feature(s) skipped: a feature {reason}")
        return [ImportedObject(feature.key, feature_hash(feature), feature) for feature in features]
