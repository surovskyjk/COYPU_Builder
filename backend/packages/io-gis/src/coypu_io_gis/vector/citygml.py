"""CityGML reader (T-151 B): the buildings of a CityGML file, 2.0 or 3.0, as building footprints.

The file streams through `defusedxml`'s iterparse with DTDs, entities and external references forbidden, so a
file with a DTD is refused with a plain message. A file over `MAX_CITYGML_BYTES` is refused before it is read,
and elements nested deeper than `MAX_DEPTH` refuse it too. An element is dropped as soon as it closes, unless
it belongs to a `Building` that is still open, and a `Building` is dropped when it closes, so a file holds
about one building at a time (T-151 B, S6).

A building's footprint is the union of its parts' `lod0FootPrint` polygons, else of their `GroundSurface`
polygons, made valid by `footprint_geometry` (with its repair cap). Its height is its `measuredHeight`,
converted from feet when its unit is `ft`, and for any other unit, or none, the z range of its LOD1 to LOD4
geometry. The key is the `gml:id`. A `GroundSurface` given only by an `xlink:href` is not resolved; the reader
says so.

The CRS is the one the file names in its `srsName`s, by its EPSG code: a compound name takes its horizontal
part, and two spellings of one code are one CRS. A file that names two different CRSs, or none, declares none.
Its coordinates are read in the order the CRS's authority gives when the name is a URN or a URI, which is
north first for a geographic CRS, and in the order "EN" when the name is the legacy `EPSG:<n>` form. The
import settings can change the order; an explicit choice always wins."""

from __future__ import annotations

import re
from pathlib import Path
from typing import TYPE_CHECKING, Any
from xml.etree.ElementTree import ParseError

import numpy as np

from coypu_io_gis.sources.warned import warned
from coypu_io_gis.vector.features import RawFeature, raw_from_shapely, usable_polygons
from coypu_io_gis.vector.gml import (
    ID_LIMIT,
    Budget,
    declared_crs,
    id_of,
    id_over_limit,
    linked,
    local_name,
    polygons,
    refusal,
    xml_modules,
)
from coypu_io_gis.vector.packed import (
    ParsedFile,
    inspect_parsed,
    pack_raws,
    parse_once,
    raws_once,
    read_parsed,
)
from coypu_io_mesh import context_mesh
from coypu_io_mesh.context_mesh import footprint_geometry
from coypu_kernel.cancel import CancelToken
from coypu_model.context import check_feature_vertices, check_totals
from coypu_model.sources import ImportSettings, SourceKind
from coypu_protocol.messages import MessageRef

if TYPE_CHECKING:
    from coypu_io_gis.sources.registry import CrsTransform, ImportedObject, InspectReport

FORMAT_ID = "citygml"
PARSE_TARGET = "coypu_io_gis.vector.citygml:parse_file"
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


def _measured_height(building: Any) -> tuple[float | None, str | None]:
    """The measured height in metres, or None, and the unit that could not be read, if that is why there is
    none."""
    for child in building:
        if local_name(child.tag) != "measuredHeight":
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


class _Stream:
    """The buildings of one file, read as their elements close. Its footprint repairs take the
    parse's token."""

    def __init__(self, name: str, token: CancelToken) -> None:
        self.name = name
        self.token = token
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
        budget = Budget()
        lod0: list[list[np.ndarray]] = []
        ground: list[list[np.ndarray]] = []
        zs: list[float] = []
        linked_ground = False
        footprint_seen: set[int] = set()
        lod_seen: set[int] = set()
        for child in element.iter():
            name = local_name(child.tag)
            if name == "lod0FootPrint":
                found, malformed, degenerate = polygons(child, budget, footprint_seen)
                lod0.extend(found)
                self._count(malformed, degenerate)
            elif name == "GroundSurface":
                found, malformed, degenerate = polygons(child, budget, footprint_seen)
                ground.extend(found)
                self._count(malformed, degenerate)
                linked_ground = linked_ground or (not found and any(linked(d) for d in child.iter()))
            elif _LOD_SURFACE.match(name):
                found, malformed, degenerate = polygons(child, budget, lod_seen)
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
            shape = footprint_geometry(kept, self.token)
        except Exception:  # GEOS refuses this footprint: the building alone is skipped and counted
            self._skip("building has a footprint that GEOS could not build")
            return None
        if shape is None:
            self._skip("building has no footprint that is a valid polygon")
            return None
        key = id_of(element) or f"building:{self.serial}"
        if id_over_limit(key):
            self._skip(f"building gml:id of more than {ID_LIMIT} characters; the building is skipped")
            return None
        if key in self.ids:
            self._skip("building id is used twice; the later building is skipped")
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
        messages: list[MessageRef] = []
        for reason, count in self.skipped.items():
            messages.append(warned("citygml.buildings_skipped", count=count, reason=reason))
        if self.malformed:
            messages.append(warned("citygml.malformed_numbers", count=self.malformed, name=self.name))
        if self.degenerate:
            messages.append(warned("citygml.degenerate_rings", count=self.degenerate, name=self.name))
        if self.unknown_units:
            messages.append(
                warned(
                    "citygml.unknown_units",
                    count=self.unknown_units,
                    name=self.name,
                    unit=self.first_unknown_unit,
                )
            )
        declared, axis_order = declared_crs(self.srs_names, messages)
        counts = {"polygon": len(self.raws)} if self.raws else {}
        return ParsedFile(
            declared_crs=declared,
            packed=pack_raws(self.raws),
            messages=tuple(messages),
            counts=counts,
            axis_order=axis_order,
        )


def parse_file(path: Path, *, token: CancelToken | None = None) -> ParsedFile:
    """The buildings of a CityGML file, streamed. A module-level function, so a large file is parsed in a
    child process (`coypu_io_gis/jobs.py`). It checks `token` every `_EVENTS_PER_DEADLINE_CHECK` events and at
    each building (T-163)."""
    from coypu_io_gis import jobs  # deferred (ADR 0012)

    path = Path(path)
    name = path.name
    size = path.stat().st_size
    if size > MAX_CITYGML_BYTES:
        raise ValueError(f"'{name}' is {size} bytes, more than the limit of {MAX_CITYGML_BYTES} bytes")
    token = jobs.default_token(name) if token is None else token
    jobs.check_deadline(token)  # the start: refused before the file is read
    etree, common = xml_modules()
    stream = _Stream(name, token)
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
                    jobs.check_deadline(token)
                local = local_name(element.tag)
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
                    jobs.check_deadline(token)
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
        raise ValueError(f"'{name}' {refusal(exc, common)}") from None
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
    READING_VERSION = 1  # what this reader makes of a file; bump it when that changes (T-181)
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
