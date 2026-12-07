"""CityGML reader (T-151 B): the buildings of a CityGML file, 2.0 or 3.0, as building footprints.

The file streams through `defusedxml`'s iterparse with DTDs, entities and external references forbidden, so a
file with a DTD is refused with a plain message. A file over `MAX_CITYGML_BYTES` is refused before it is read,
and elements nested deeper than `MAX_DEPTH` refuse it too. An element is dropped as soon as it closes, unless
it
belongs to a `Building` that is still open, and a `Building` is dropped when it closes, so a file holds about
one
building at a time (T-151 B, S6).

A building's footprint is the union of its parts' `lod0FootPrint` polygons, else of their `GroundSurface`
polygons, made valid by `footprint_geometry` (with its repair cap). Its height is its `measuredHeight`,
converted
from feet when its unit is `ft`, and for any other unit, or none, the z range of its LOD1 to LOD4 geometry.
The
key is the `gml:id`. A `GroundSurface` given only by an `xlink:href` is not resolved; the reader says so.

The CRS is the one the file names in its `srsName`s, by its EPSG code: a compound name takes its horizontal
part, and two spellings of one code are one CRS. A file that names two different CRSs, or none, declares none.
Its coordinates are read in the order the CRS's authority gives when the name is a URN or a URI, which is
north
first for a geographic CRS, and in the order "EN" when the name is the legacy `EPSG:<n>` form. The import
settings can change the order; an explicit choice always wins.
"""

from __future__ import annotations

import re
import time
from importlib import import_module
from pathlib import Path
from types import ModuleType
from typing import TYPE_CHECKING, Any
from xml.etree.ElementTree import ParseError

import numpy as np

from coypu_builder.domain.context import check_feature_vertices, check_totals
from coypu_builder.domain.sources import ImportSettings, SourceKind
from coypu_builder.io import jobs
from coypu_builder.io.mesh import context_mesh
from coypu_builder.io.mesh.context_mesh import footprint_geometry
from coypu_builder.io.vector.features import RawFeature, open_ring, raw_from_shapely, usable_polygons
from coypu_builder.io.vector.packed import (
    ParsedFile,
    epsg_code,
    inspect_parsed,
    north_first,
    pack_raws,
    parse_once,
    raws_once,
    read_parsed,
)

if TYPE_CHECKING:
    from coypu_builder.io.sources.registry import CrsTransform, ImportedObject, InspectReport

FORMAT_ID = "citygml"
PARSE_TARGET = "coypu_builder.io.vector.citygml:parse_file"
MAX_CITYGML_BYTES = 1 << 30
MAX_DEPTH = 64  # the deepest an element may nest
_EVENTS_PER_DEADLINE_CHECK = 10_000  # iterparse events between two checks of the parse deadline
_HEAD = 1 << 16
_CITYMODEL = re.compile(rb"<(?:[\w.-]+:)?CityModel[\s>]")
_LOD_SURFACE = re.compile(r"lod[1-4]")
_FEET = 0.3048
_METRE_UNITS = frozenset(
    {
        "",
        "m",
        "metre",
        "meter",
        "#m",
        "urn:ogc:def:uom:UCUM::m",
        "urn:adv:uom:m",
        "urn:ogc:def:uom:EPSG::9001",
    }
)
_FEET_UNITS = frozenset({"ft", "[ft_i]"})
_SHOWN = 80


def _xml() -> tuple[ModuleType, ModuleType]:
    from coypu_builder.io.gis.envelope import GisExtraMissing

    try:
        return import_module("defusedxml.ElementTree"), import_module("defusedxml.common")
    except ImportError as exc:
        raise GisExtraMissing(
            "the 'defusedxml' package is not installed; install the optional GIS dependencies with "
            "`uv sync --extra gis`"
        ) from exc


def _local(tag: Any) -> str:
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


class _Malformed(Exception):
    """A coordinate that is not a number: the polygon it is in is skipped and counted (T-151 B, S8)."""


class _Budget:
    """The vertices one building has read so far. Each run of coordinates adds to the sum, and the
    feature limit is checked as soon as the sum passes it, so a building with too many vertices is refused
    while it is read (T-151 B, S1), not after it closes."""

    def __init__(self) -> None:
        self.total = 0

    def add(self, count: int) -> None:
        self.total += count
        check_feature_vertices(self.total)


def _numbers(text: str | None) -> list[float]:
    try:
        return [float(v) for v in (text or "").split()]
    except ValueError:
        raise _Malformed from None


def _positions(ring: Any, budget: _Budget) -> np.ndarray | None:
    """The vertices of a ring element (its posList, or its pos elements), as (n, 3) with z zero for 2D.
    None when the element's coordinates do not form vertices."""
    rows: list[list[float]] = []
    for element in ring.iter():
        name = _local(element.tag)
        if name == "posList":
            declared = element.get("srsDimension", "3")
            dimension = int(declared) if declared in ("2", "3") else 3
            values = _numbers(element.text)
            if len(values) % dimension:
                return None
            for start in range(0, len(values), dimension):
                chunk = values[start : start + dimension]
                rows.append([chunk[0], chunk[1], chunk[2] if dimension == 3 else 0.0])
            budget.add(len(values) // dimension)
        elif name == "pos":
            values = _numbers(element.text)
            if len(values) not in (2, 3):
                return None
            rows.append([values[0], values[1], values[2] if len(values) == 3 else 0.0])
            budget.add(1)
    if not rows:
        return None
    array = np.asarray(rows, dtype=np.float64)
    return array if bool(np.isfinite(array).all()) else None


def _rings_of(element: Any, budget: _Budget) -> tuple[list[np.ndarray] | None, int]:
    """One polygon's rings, each opened and with at least three vertices, exterior first. A degenerate
    exterior gives None, so that the polygon is skipped whole and a hole is never promoted to exterior
    (T-151 B, S2). A degenerate hole is dropped, and counted."""
    rings: list[np.ndarray] = []
    holes_dropped = 0
    for ring_group in element:
        if _local(ring_group.tag) not in ("exterior", "interior"):
            continue
        ring = _positions(ring_group, budget)
        opened = open_ring(ring)[0] if ring is not None else np.empty((0, 3), dtype=np.float64)
        if len(opened) < 3:
            if not rings:
                return None, 0
            holes_dropped += 1
            continue
        rings.append(opened)
    if not rings:
        return None, 0
    return rings, holes_dropped


def _polygons(root: Any, budget: _Budget, seen: set[int]) -> tuple[list[list[np.ndarray]], int, int]:
    """The polygons under an element, each as its rings with the exterior first, in the file's coordinates.
    Also the number of polygons with a malformed number, and the number of degenerate rings that were skipped.
    A polygon already in `seen` is not read again, so nested `lod` elements over one polygon count it once."""
    found: list[list[np.ndarray]] = []
    malformed = 0
    degenerate = 0
    for element in root.iter():
        if _local(element.tag) != "Polygon" or id(element) in seen:
            continue
        seen.add(id(element))
        try:
            rings, holes_dropped = _rings_of(element, budget)
        except _Malformed:
            malformed += 1
            continue
        degenerate += holes_dropped
        if rings is None:
            degenerate += 1
            continue
        found.append(rings)
    return found, malformed, degenerate


def _measured_height(building: Any) -> tuple[float | None, str | None]:
    """The measured height in metres, or None, and the unit that could not be read, if that is why there
    is none."""
    for child in building:
        if _local(child.tag) != "measuredHeight":
            continue
        try:
            value = float((child.text or "").strip())
        except ValueError:
            return None, None
        unit = (child.get("uom") or "").strip()
        if unit in _FEET_UNITS:
            value *= _FEET
        elif unit not in _METRE_UNITS:
            return None, unit
        return (value if np.isfinite(value) and value > 0 else None), None
    return None, None


def _id_of(element: Any) -> str | None:
    for name, value in element.attrib.items():
        if name.rsplit("}", 1)[-1] == "id" and value:
            return value
    return None


def _linked(element: Any) -> bool:
    """True when the element refers to its geometry by an xlink:href, which the reader does not resolve."""
    return any(name.rsplit("}", 1)[-1] == "href" and bool(value) for name, value in element.attrib.items())


class _Stream:
    """The buildings of one file, read as their elements close."""

    def __init__(self, name: str) -> None:
        self.name = name
        self.raws: list[RawFeature] = []
        self.skipped: dict[str, int] = {}
        self.srs_names: set[str] = set()
        self.ids: set[str] = set()
        self.malformed = 0
        self.degenerate = 0
        self.unknown_units = 0
        self.first_unknown_unit = ""
        self.vertices = 0
        self.serial = 0

    def _skip(self, reason: str) -> None:
        self.skipped[reason] = self.skipped.get(reason, 0) + 1

    def building(self, element: Any) -> RawFeature | None:
        self.serial += 1
        budget = _Budget()
        lod0: list[list[np.ndarray]] = []
        ground: list[list[np.ndarray]] = []
        zs: list[float] = []
        linked_ground = False
        footprint_seen: set[int] = set()
        lod_seen: set[int] = set()
        for child in element.iter():
            name = _local(child.tag)
            if name == "lod0FootPrint":
                found, malformed, degenerate = _polygons(child, budget, footprint_seen)
                lod0.extend(found)
                self._count(malformed, degenerate)
            elif name == "GroundSurface":
                found, malformed, degenerate = _polygons(child, budget, footprint_seen)
                ground.extend(found)
                self._count(malformed, degenerate)
                linked_ground = linked_ground or (not found and any(_linked(d) for d in child.iter()))
            elif _LOD_SURFACE.match(name):
                found, malformed, degenerate = _polygons(child, budget, lod_seen)
                self._count(malformed, degenerate)
                for polygon in found:
                    zs.extend(float(z) for z in polygon[0][:, 2])
        footprint = lod0 or ground
        if not footprint:
            if linked_ground:
                self._skip("ground surfaces given by xlink:href are not resolved")
            else:
                self._skip("building has neither a lod0FootPrint nor a GroundSurface")
            return None
        if len(footprint) > context_mesh.MAX_FOOTPRINT_PARTS:
            self._skip(
                "building has a footprint of more than MAX_FOOTPRINT_PARTS = "
                f"{context_mesh.MAX_FOOTPRINT_PARTS} polygons"
            )
            return None
        closed = sum(len(ring) + 1 for rings in footprint for ring in rings)
        if closed > context_mesh.MAX_TRIANGULATE_VERTICES:
            self._skip(
                "building has a footprint of more than MAX_TRIANGULATE_VERTICES = "
                f"{context_mesh.MAX_TRIANGULATE_VERTICES} coordinates"
            )
            return None
        rings_xy = [[ring[:, :2] for ring in rings] for rings in footprint]
        kept, dropped = usable_polygons(rings_xy)
        self.degenerate += dropped
        if not kept:
            self._skip("building has no footprint that is a valid polygon")
            return None
        try:
            shape = footprint_geometry(kept)
        except Exception:  # GEOS refuses this footprint: the building alone is skipped and counted
            self._skip("building has a footprint that GEOS could not build")
            return None
        if shape is None:
            self._skip("building has no footprint that is a valid polygon")
            return None
        key = _id_of(element) or f"building:{self.serial}"
        if key in self.ids:
            self._skip(f"building id '{key[:_SHOWN]}' is used twice; the later building is skipped")
            return None
        self.ids.add(key)
        height, unit = _measured_height(element)
        if unit is not None:
            self.unknown_units += 1
            self.first_unknown_unit = self.first_unknown_unit or unit[:_SHOWN]
        if height is None and zs:
            height = float(max(zs) - min(zs))
        attributes: dict[str, Any] = {"height": height} if height is not None else {}
        raw = raw_from_shapely(key, shape, attributes)
        if raw is None:
            self._skip("building has no footprint that is a valid polygon")
            return None
        return raw

    def _count(self, malformed: int, degenerate: int) -> None:
        self.malformed += malformed
        self.degenerate += degenerate

    def take(self, element: Any) -> None:
        raw = self.building(element)
        if raw is None:
            return
        count = sum(len(ring) for polygon in raw.polygons for ring in polygon)
        check_feature_vertices(count)
        self.raws.append(raw)
        self.vertices += count
        check_totals(len(self.raws), self.vertices)

    def note_srs(self, name: str) -> None:
        if len(self.srs_names) < 3:
            self.srs_names.add(name)

    def finish(self) -> ParsedFile:
        messages: list[str] = []
        for reason, count in self.skipped.items():
            messages.append(f"{count} building(s) skipped: {reason}")
        if self.malformed:
            messages.append(
                f"{self.malformed} polygon(s) in '{self.name}' with a malformed number were skipped"
            )
        if self.degenerate:
            messages.append(f"{self.degenerate} ring(s) in '{self.name}' are degenerate and were skipped")
        if self.unknown_units:
            messages.append(
                f"{self.unknown_units} measuredHeight(s) in '{self.name}' have a unit that is not read "
                f"('{self.first_unknown_unit}'); their height is the z range"
            )
        declared: str | None = None
        axis_order = "EN"
        if not self.srs_names:
            messages.append("the file declares no coordinate reference system; none is assumed")
        else:
            codes = {epsg_code(name) for name in self.srs_names}
            if len(codes) > 1:
                messages.append("the file names more than one coordinate reference system; none is assumed")
            elif None in codes:
                name = sorted(self.srs_names)[0]
                messages.append(
                    f"the file names '{name[:_SHOWN]}', which is not an EPSG code; none is assumed"
                )
            else:
                declared = next(iter(codes))
                authority = any(name.lower().startswith(("urn:", "http")) for name in self.srs_names)
                if authority and declared is not None and north_first(declared):
                    axis_order = "NE"
        counts = {"polygon": len(self.raws)} if self.raws else {}
        return ParsedFile(
            declared_crs=declared,
            packed=pack_raws(self.raws),
            messages=tuple(messages),
            counts=counts,
            axis_order=axis_order,
        )


def _refusal(exc: Exception, common: ModuleType) -> str:
    if isinstance(exc, common.DTDForbidden):
        return "has a DTD, which is refused"
    return "is refused by the XML safety checks"


def parse_file(path: Path) -> ParsedFile:
    """The buildings of a CityGML file, streamed. A module-level function, so a large file is parsed in a
    child process (`io/jobs.py`)."""
    path = Path(path)
    name = path.name
    size = path.stat().st_size
    if size > MAX_CITYGML_BYTES:
        raise ValueError(f"'{name}' is {size} bytes, more than the limit of {MAX_CITYGML_BYTES} bytes")
    deadline = time.monotonic() + jobs.PARSE_DEADLINE_S
    etree, common = _xml()
    stream = _Stream(name)
    open_elements: list[Any] = []
    building_depth = 0
    events = 0
    try:
        with path.open("rb") as handle:
            for event, element in etree.iterparse(
                handle,
                events=("start", "end"),
                forbid_dtd=True,
                forbid_entities=True,
                forbid_external=True,
            ):
                events += 1
                if events % _EVENTS_PER_DEADLINE_CHECK == 0:
                    jobs.check_deadline(deadline, name)
                local = _local(element.tag)
                if event == "start":
                    open_elements.append(element)
                    if len(open_elements) > MAX_DEPTH:
                        raise ValueError(f"'{name}' nests deeper than the limit MAX_DEPTH = {MAX_DEPTH}")
                    srs = element.get("srsName")
                    if srs:
                        stream.note_srs(srs)
                    if local == "Building":
                        building_depth += 1
                    continue
                open_elements.pop()
                parent = open_elements[-1] if open_elements else None
                if local == "Building":
                    building_depth -= 1
                    if building_depth > 0:
                        continue  # a Building inside another is kept until the outer one closes
                    jobs.check_deadline(deadline, name)
                    stream.take(element)
                elif building_depth > 0:
                    continue  # kept until its Building closes, and then dropped with it
                element.clear()
                if parent is not None:
                    # iterparse hands over events after the parser has attached the chunk's children, so the
                    # ended element is not necessarily the last child. Every earlier sibling has ended and
                    # been seen, so the parent's children can all go (no building is open here).
                    del parent[:]
    except common.DefusedXmlException as exc:
        raise ValueError(f"'{name}' {_refusal(exc, common)}") from None
    except ParseError as exc:
        raise ValueError(f"'{name}' is not well-formed XML: {exc}") from None
    return stream.finish()


def _sniff_ok(head: bytes) -> bool:
    return b"citygml" in head and _CITYMODEL.search(head) is not None


class CityGmlReader:
    """Building footprints from a CityGML file. It reads buildings only; the import settings give the CRS
    where the file declares none. Its coordinates are read in the order the file's CRS gives, unless the
    import chooses another. A `GroundSurface` given only by an xlink:href is not resolved, and the import
    says so."""

    format_id = FORMAT_ID
    kinds = frozenset({SourceKind.BUILDINGS})
    suffixes = (".gml", ".xml")
    native_order = "EN"
    attribute_scheme = "none"

    def sniff(self, path: Path) -> bool:
        try:
            with Path(path).open("rb") as handle:
                head = handle.read(_HEAD)
        except OSError:
            return False
        return _sniff_ok(head)

    def inspect(self, path: Path) -> InspectReport:
        source = Path(path)
        parsed = parse_once(FORMAT_ID, source, PARSE_TARGET, MAX_CITYGML_BYTES)
        return inspect_parsed(
            FORMAT_ID, parsed, raws_once(FORMAT_ID, source, PARSE_TARGET, MAX_CITYGML_BYTES)
        )

    def read(
        self, path: Path, settings: ImportSettings, transform: CrsTransform, clip_polygon: object | None
    ) -> list[ImportedObject]:
        source = Path(path)
        parsed = parse_once(FORMAT_ID, source, PARSE_TARGET, MAX_CITYGML_BYTES)
        return read_parsed(
            raws_once(FORMAT_ID, source, PARSE_TARGET, MAX_CITYGML_BYTES),
            transform,
            clip_polygon,
            axis_order=parsed.axis_order,
            name=source.name,
        )
