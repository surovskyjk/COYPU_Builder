"""INSPIRE BU GML reader (T-154 B): the buildings of an INSPIRE Buildings (BU) WFS answer, GML 3.2.1, as
footprints with their floors.

The answer is read as a stream, like the CityGML reader's: DTDs, entities and external references are refused,
a file over `MAX_INSPIRE_BYTES` is refused before it is read, and a feature is dropped as soon as it closes. A
WFS answer's root is checked by `parse_answer`, which refuses a root that is not a `FeatureCollection` (an
`ExceptionReport`, say) with its exception code; `parse_file` checks no root, so a user's own file is read
whatever its root. The XML helpers, the vertex budgets and the CRS rule are the CityGML reader's
(`coypu_io_gis/vector/gml.py`).

A `bu:BuildingPart` with its own footprint is drawn as a feature of its own. Its floors are its own
`numberOfFloorsAboveGround`, else the highest count of the Buildings whose `parts` links name it, and its
`building_id` is the smallest `gml:id` of those Buildings. A `bu:Building` is drawn with its own footprint
minus the footprints of the parts its links name that this answer drew, when that remainder is over 1 m² and
over 5 % of the footprint. A Building that its drawn parts represent is not drawn whole and is not counted as
skipped; the messages count them in one line. A Building with no footprint and no drawn part is skipped and
counted, and so is a feature with only a point geometry. A part whose footprint is refused is not drawn, so a
Building that names it is drawn whole.

The parts links are resolved within one answer. A Building whose own footprint reaches a box that none of its
parts reaches is drawn by that box's answer and its parts are drawn by theirs; the provider keeps each
building once, first seen wins, and does not resolve this edge across answers.

Keys are the `gml:id`s; an id of more than `ID_LIMIT` characters is skipped and counted. Messages name no
file."""

from __future__ import annotations

import re
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import parse_qsl, urlsplit
from xml.etree.ElementTree import ParseError

from coypu_io_gis.sources.warned import warned
from coypu_io_gis.vector.features import RawFeature, raw_from_shapely, usable_polygons
from coypu_io_gis.vector.gml import (
    ID_LIMIT,
    Budget,
    declared_crs,
    id_of,
    id_over_limit,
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
from coypu_model import context as domain_context
from coypu_model.buildings import parse_count
from coypu_model.context import check_feature_vertices, check_totals
from coypu_model.sources import ImportSettings, SourceKind
from coypu_protocol.messages import MessageRef

if TYPE_CHECKING:
    from coypu_io_gis.sources.registry import CrsTransform, ImportedObject, InspectReport

FORMAT_ID = "inspire-bu"
PARSE_TARGET = "coypu_io_gis.vector.inspire_bu:parse_file"
ANSWER_TARGET = "coypu_io_gis.vector.inspire_bu:parse_answer"  # a WFS answer: its root is checked first
SKIP_PREFIX = "skipped: "  # the key of a skip reason in `ParsedFile.counts`, followed by the reason
REPRESENTED = "represented"  # the keys of the counted lines in `ParsedFile.counts`, summed across answers
MALFORMED = "malformed number"
DEGENERATE = "degenerate ring"
COUNT_LINES = frozenset({REPRESENTED, MALFORMED, DEGENERATE})  # each has its keyed line in `count_line`
# the unions of the parts that Buildings name, held at once (least recently used out first), and the
# coordinates the held unions have together
MAX_CACHED_UNIONS = 8
MAX_CACHED_UNION_VERTICES = 2_000_000
MAX_INSPIRE_BYTES = 1 << 30
MAX_DEPTH = 64  # the deepest an element may nest
DEFAULT_DIMENSION = 2  # a posList with no srsDimension in an INSPIRE answer: its CRS is two-dimensional
REMAINDER_MIN_M2 = 1.0  # a Building's remainder beside its drawn parts is drawn above this area ...
REMAINDER_MIN_SHARE = 0.05  # ... and above this share of its footprint
_EVENTS_PER_DEADLINE_CHECK = 10_000  # iterparse events between two checks of the parse deadline
_HEADER_EVENTS = 1_000  # the start events read to find an answer's root and an ExceptionReport's code
_HEAD = 1 << 16
_FEATURE_TAGS = frozenset({"Building", "BuildingPart"})
_FLOORS_TAG = "numberOfFloorsAboveGround"
_INSPIRE = re.compile(rb"inspire\.ec\.europa\.eu")
_FEATURE = re.compile(rb"<(?:[\w.-]+:)?Building(?:Part)?[\s>]")
_SHOWN = 80


def _floors(element: Any) -> int | None:
    """The storeys of a feature: its own `numberOfFloorsAboveGround` as an integer from 1 to 200, or None for
    a nil value, an empty one or one the storey rule refuses."""
    for child in element:
        if local_name(child.tag) != _FLOORS_TAG:
            continue
        if any(local_name(name) == "nil" and value in ("true", "1") for name, value in child.attrib.items()):
            return None
        text = (child.text or "").strip()
        return parse_count(text) if text else None
    return None


def _part_ids(building: Any) -> tuple[str, ...]:
    """The identifiers that the `parts` links of a Building name: the `Id` of its GetFeatureById query (case
    not significant), or the fragment of a link that has none. A link with neither names nothing."""
    ids: list[str] = []
    for child in building:
        if local_name(child.tag) != "parts":
            continue
        href = next((value for name, value in child.attrib.items() if local_name(name) == "href"), "")
        parts = urlsplit(href)
        query = {key.lower(): value for key, value in parse_qsl(parts.query, keep_blank_values=True)}
        identifier = query.get("id") or parts.fragment
        if identifier:
            ids.append(identifier)
    return tuple(ids)


def _has_point(element: Any) -> bool:
    return any(local_name(child.tag) == "Point" for child in element.iter())


def _closed_count(rings_per_polygon: list[list[Any]]) -> int:
    """The coordinates of the closed rings, counted as the footprint limit counts them."""
    return sum(len(ring) + 1 for rings in rings_per_polygon for ring in rings)


def skip_message(count: int, reason: str) -> MessageRef:
    """The line that reports `count` features skipped for `reason`, the same in every answer of an import."""
    return warned("inspire.features_skipped", count=count, reason=reason)


def count_line(counted: str, count: int) -> MessageRef:
    """The line that reports `count` of one counted kind: a skip reason under `SKIP_PREFIX`, or a key of
    `COUNT_LINES`. A provider writes it once per kind, with the total of its answers."""
    if counted.startswith(SKIP_PREFIX):
        return skip_message(count, counted[len(SKIP_PREFIX) :])
    if counted == REPRESENTED:
        return warned("inspire.drawn_as_parts", count=count)
    if counted == MALFORMED:
        return warned("inspire.malformed_numbers", count=count)
    if counted == DEGENERATE:
        return warned("inspire.degenerate_rings", count=count)
    raise KeyError(counted)


def _over_links(entry: _Entry) -> bool:
    """A Building that names more parts than the footprint limit allows: it names none and draws none."""
    return len(entry.links) > context_mesh.MAX_FOOTPRINT_PARTS


@dataclass
class _Entry:
    """A feature the answer draws, or a Building that may yet be drawn: its footprint, if it has one, and what
    the answer says about its parts."""

    key: str
    kind: str
    shape: Any | None
    floors: int | None
    links: tuple[str, ...] = ()
    point: bool = False


class _UnionCache:
    """The unions of the drawn parts that Buildings name, kept for the Buildings after them. At most
    `MAX_CACHED_UNIONS` are held, and the coordinates they hold together stay within
    `MAX_CACHED_UNION_VERTICES`: the least recently used is evicted first, and a union that alone is over the
    coordinate cap is not held at all."""

    def __init__(self) -> None:
        self._held: OrderedDict[frozenset[str], tuple[Any, int]] = OrderedDict()
        self._vertices = 0

    @property
    def held(self) -> int:
        return len(self._held)

    @property
    def vertices(self) -> int:
        return self._vertices

    def get(self, key: frozenset[str], parts: list[_Entry]) -> Any:
        """The union of `parts`, which `key` names: held when it is, else built and held after the least
        recently used are evicted to make room."""
        if key in self._held:
            self._held.move_to_end(key)
            return self._held[key][0]
        import shapely
        from shapely.ops import unary_union

        union = unary_union([part.shape for part in parts])
        vertices = int(shapely.get_num_coordinates(union))
        if vertices > MAX_CACHED_UNION_VERTICES:
            return union
        while self._held and (
            len(self._held) >= MAX_CACHED_UNIONS or self._vertices + vertices > MAX_CACHED_UNION_VERTICES
        ):
            _key, (_union, evicted) = self._held.popitem(last=False)
            self._vertices -= evicted
        self._held[key] = (union, vertices)
        self._vertices += vertices
        return union


@dataclass
class _Collector:
    """The features of one answer, read as they close, and the buildings they make at the end of it."""

    entries: list[_Entry] = field(default_factory=list)
    skipped: dict[str, int] = field(default_factory=dict)
    ids: set[str] = field(default_factory=set)
    srs_names: set[str] = field(default_factory=set)
    malformed: int = 0
    degenerate: int = 0
    features: int = 0
    vertices: int = 0
    raws: list[RawFeature] = field(default_factory=list)
    token: CancelToken | None = None  # the parse's token: a footprint's repair takes it

    def _skip(self, reason: str) -> None:
        self.skipped[reason] = self.skipped.get(reason, 0) + 1

    def note_srs(self, name: str) -> None:
        if len(self.srs_names) < 3:
            self.srs_names.add(name)

    def feature(self, element: Any) -> None:
        self.features += 1
        key = id_of(element)
        if key is None:
            self._skip("feature has no gml:id")
            return
        if id_over_limit(key):
            self._skip(f"feature gml:id of more than {ID_LIMIT} characters; the feature is skipped")
            return
        if key in self.ids:
            self._skip("feature id is used twice; the later feature is skipped")
            return
        self.ids.add(key)
        kind = local_name(element.tag)
        found, malformed, degenerate = polygons(element, Budget(), set(), DEFAULT_DIMENSION)
        self.malformed += malformed
        self.degenerate += degenerate
        floors = _floors(element)
        if found:
            shape = self._own(found)
            if shape is not None:
                self.entries.append(
                    _Entry(key, kind, shape, floors, _part_ids(element) if kind == "Building" else ())
                )
            return
        if kind == "Building":
            self.entries.append(_Entry(key, kind, None, floors, _part_ids(element), _has_point(element)))
            return
        if _has_point(element):
            self._skip("feature with a point geometry only is skipped (no footprint)")
        else:
            self._skip("feature has no footprint")

    def _own(self, found: list[list[Any]]) -> Any | None:
        if len(found) > context_mesh.MAX_FOOTPRINT_PARTS:
            self._skip(
                "feature has a footprint of more than MAX_FOOTPRINT_PARTS = "
                f"{context_mesh.MAX_FOOTPRINT_PARTS} polygons"
            )
            return None
        if _closed_count(found) > context_mesh.MAX_TRIANGULATE_VERTICES:
            self._skip(
                "feature has a footprint of more than MAX_TRIANGULATE_VERTICES = "
                f"{context_mesh.MAX_TRIANGULATE_VERTICES} coordinates"
            )
            return None
        return self._shape([[ring[:, :2] for ring in rings] for rings in found])

    def _shape(self, xy: list[list[Any]]) -> Any | None:
        kept, dropped = usable_polygons(xy)
        self.degenerate += dropped
        if not kept:
            self._skip("feature has no footprint that is a valid polygon")
            return None
        try:
            shape = footprint_geometry(kept, self.token)
        except Exception:  # GEOS refuses this footprint: the feature alone is skipped and counted
            self._skip("feature has a footprint that GEOS could not build")
            return None
        if shape is None:
            self._skip("feature has no footprint that is a valid polygon")
        return shape

    def _emit(self, key: str, shape: Any, attributes: dict[str, Any], skipped_as: str | None = None) -> None:
        """Draws a footprint. With `skipped_as`, one over the vertex limit is skipped under that reason, not
        refused."""
        raw = raw_from_shapely(key, shape, attributes)
        if raw is None:
            self._skip("feature has no footprint that is a valid polygon")
            return
        count = sum(len(ring) for polygon in raw.polygons for ring in polygon)
        if skipped_as is not None and count > domain_context.MAX_FEATURE_VERTICES:
            self._skip(skipped_as)
            return
        check_feature_vertices(count)
        self.raws.append(raw)
        self.vertices += count
        check_totals(len(self.raws), self.vertices)

    def _remainder(self, building: _Entry, drawn: list[_Entry], unions: _UnionCache) -> None:
        """The part of a Building's footprint that its drawn parts do not cover, drawn when it is large
        enough. The union of the parts a Building names is held in `unions` for the Buildings that name the
        same set; a remainder over the vertex limit skips its Building and nothing else."""
        try:
            remainder = building.shape.difference(unions.get(frozenset(part.key for part in drawn), drawn))
        except Exception:  # GEOS refuses the difference: the remainder alone is skipped and counted
            self._skip("building remainder beside its parts could not be built")
            return
        if remainder.area > REMAINDER_MIN_M2 and remainder.area > REMAINDER_MIN_SHARE * building.shape.area:
            self._emit(
                building.key,
                remainder,
                {} if building.floors is None else {"floors": building.floors},
                skipped_as=(
                    "building's remainder beyond its parts has more than "
                    f"{domain_context.MAX_FEATURE_VERTICES} vertices"
                ),
            )

    def _undrawn(self, building: _Entry) -> None:
        if _over_links(building):
            self._skip(
                "building names more than MAX_FOOTPRINT_PARTS = "
                f"{context_mesh.MAX_FOOTPRINT_PARTS} parts; it is skipped"
            )
        elif building.links:
            self._skip("building has no footprint, and none of the parts its links name was drawn")
        elif building.point:
            self._skip("feature with a point geometry only is skipped (no footprint)")
        else:
            self._skip("feature has no footprint")

    def finish(self, token: CancelToken) -> ParsedFile:
        """The answer's buildings. Each skip reason and each counted line (`COUNT_LINES`) is a count in
        `counts`, and its line is built from that count by `count_line`, so a provider adds the counts of its
        answers into one line per kind."""
        from coypu_io_gis import jobs  # deferred (ADR 0012)

        drawn = {entry.key: entry for entry in self.entries if entry.kind == "BuildingPart"}
        buildings = [entry for entry in self.entries if entry.kind == "Building"]
        naming: dict[str, list[_Entry]] = {}
        for building in buildings:
            if _over_links(building):
                continue
            for link in building.links:
                if link in drawn:
                    naming.setdefault(link, []).append(building)
        unions = _UnionCache()
        represented = 0
        for entry in self.entries:
            if entry.kind == "BuildingPart":
                named = naming.get(entry.key, [])
                storeys = [b.floors for b in named if b.floors is not None]
                floors = entry.floors if entry.floors is not None else (max(storeys) if storeys else None)
                attributes: dict[str, Any] = {} if floors is None else {"floors": floors}
                if named:
                    attributes["building_id"] = min(b.key for b in named)
                self._emit(entry.key, entry.shape, attributes)
                continue
            jobs.check_deadline(token)
            parts = [] if _over_links(entry) else [drawn[link] for link in entry.links if link in drawn]
            if parts:
                represented += 1
                if entry.shape is not None:
                    self._remainder(entry, parts, unions)
            elif entry.shape is not None:
                self._emit(entry.key, entry.shape, {} if entry.floors is None else {"floors": entry.floors})
            else:
                self._undrawn(entry)
        counts: dict[str, int] = {"feature": self.features}
        if self.raws:
            counts["polygon"] = len(self.raws)
        for reason, count in self.skipped.items():
            counts[f"{SKIP_PREFIX}{reason}"] = count
        for counted, count in (
            (REPRESENTED, represented),
            (MALFORMED, self.malformed),
            (DEGENERATE, self.degenerate),
        ):
            if count:
                counts[counted] = count
        messages: list[MessageRef] = [
            count_line(counted, count)
            for counted, count in counts.items()
            if counted.startswith(SKIP_PREFIX) or counted in COUNT_LINES
        ]
        declared, axis_order = declared_crs(self.srs_names, messages)
        return ParsedFile(
            declared_crs=declared,
            packed=pack_raws(self.raws),
            messages=tuple(messages),
            counts=counts,
            axis_order=axis_order,
        )


def parse_file(path: Path, label: str | None = None, *, token: CancelToken | None = None) -> ParsedFile:
    """The buildings of an INSPIRE BU file, streamed. A module-level function, so a large file is parsed in a
    child process (`coypu_io_gis/jobs.py`). It checks no root: a user's own INSPIRE download is read whatever
    its root; a WFS answer goes through `parse_answer`, which refuses what is not a feature collection. A
    refusal for time names `label` when one is given, else the file's name. It checks `token` at each feature
    close, each building and every `_EVENTS_PER_DEADLINE_CHECK` events (T-163)."""
    from coypu_io_gis import jobs  # deferred (ADR 0012)

    path = Path(path)
    size = path.stat().st_size
    if size > MAX_INSPIRE_BYTES:
        raise ValueError(f"the answer is {size} bytes, more than the limit of {MAX_INSPIRE_BYTES} bytes")
    shown = path.name if label is None else label
    token = jobs.default_token(shown) if token is None else token
    jobs.check_deadline(token)  # the start: refused before the file is read
    etree, common = xml_modules()
    collector = _Collector(token=token)
    open_elements: list[Any] = []
    feature_depth = 0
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
                        raise ValueError(f"the answer nests deeper than the limit MAX_DEPTH = {MAX_DEPTH}")
                    srs = element.get("srsName")
                    if srs:
                        collector.note_srs(srs)
                    if local in _FEATURE_TAGS:
                        feature_depth += 1
                    continue
                open_elements.pop()
                parent = open_elements[-1] if open_elements else None
                if local in _FEATURE_TAGS:
                    feature_depth -= 1
                    if feature_depth > 0:
                        continue  # a feature inside another is kept until the outer one closes
                    jobs.check_deadline(token)
                    collector.feature(element)
                elif feature_depth > 0:
                    continue
                element.clear()
                if parent is not None:
                    # No feature is open here, and every earlier sibling has ended and been seen (see
                    # citygml).
                    del parent[:]
    except common.DefusedXmlException as exc:
        raise ValueError(f"the answer {refusal(exc, common)}") from None
    except ParseError as exc:
        raise ValueError(f"the answer is not well-formed XML: {exc}") from None
    return collector.finish(token)


def _refuse_unless_collection(path: Path) -> None:
    """Refuses a WFS answer whose root is not a `FeatureCollection`: an `ExceptionReport` with its
    `exceptionCode` cut to 80 characters, or any other root. Only the head of the answer is read."""
    etree, common = xml_modules()
    root: str | None = None
    seen = 0
    try:
        with path.open("rb") as handle:
            for _event, element in etree.iterparse(
                handle,
                events=("start",),
                forbid_dtd=True,
                forbid_entities=True,
                forbid_external=True,
            ):
                seen += 1
                if root is None:
                    root = local_name(element.tag)
                    if root not in ("FeatureCollection", "ExceptionReport"):
                        raise ValueError(
                            f"the answer is not a WFS feature collection: its root is '{root[:_SHOWN]}'"
                        )
                    if root == "FeatureCollection":
                        return
                elif local_name(element.tag) == "Exception":
                    code = (element.get("exceptionCode") or "")[:_SHOWN]
                    raise ValueError(f"the answer is an ExceptionReport: exceptionCode '{code}'")
                if seen >= _HEADER_EVENTS:
                    break
    except common.DefusedXmlException as exc:
        raise ValueError(f"the answer {refusal(exc, common)}") from None
    except ParseError as exc:
        raise ValueError(f"the answer is not well-formed XML: {exc}") from None
    if root == "ExceptionReport":
        raise ValueError("the answer is an ExceptionReport with no exceptionCode")
    raise ValueError("the answer is not well-formed XML: it has no root element")


def parse_answer(path: Path, label: str | None = None, *, token: CancelToken | None = None) -> ParsedFile:
    """One WFS answer: refused unless its root is a `FeatureCollection` (see `_refuse_unless_collection`),
    else read as `parse_file`. The provider's staging hook reads every answer with this."""
    path = Path(path)
    _refuse_unless_collection(path)
    return parse_file(path, label, token=token)


def _sniff_ok(head: bytes) -> bool:
    return _INSPIRE.search(head) is not None and _FEATURE.search(head) is not None


class InspireBuReader:
    """Building footprints and floors from an INSPIRE BU GML answer. It reads buildings only; the import
    settings give the CRS where the file declares none, and the coordinate order unless the import chooses
    another."""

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
        parsed = parse_once(FORMAT_ID, source, PARSE_TARGET, MAX_INSPIRE_BYTES)
        return inspect_parsed(
            FORMAT_ID, parsed, raws_once(FORMAT_ID, source, PARSE_TARGET, MAX_INSPIRE_BYTES)
        )

    def read(
        self, path: Path, settings: ImportSettings, transform: CrsTransform, clip_polygon: object | None
    ) -> list[ImportedObject]:
        source = Path(path)
        parsed = parse_once(FORMAT_ID, source, PARSE_TARGET, MAX_INSPIRE_BYTES)
        return read_parsed(
            raws_once(FORMAT_ID, source, PARSE_TARGET, MAX_INSPIRE_BYTES),
            transform,
            clip_polygon,
            axis_order=parsed.axis_order,
            name=source.name,
        )
