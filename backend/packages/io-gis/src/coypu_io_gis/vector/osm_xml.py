"""OpenStreetMap XML reader (`.osm`, T-150, Part B): nodes, ways and multipolygon relations as features.

The file streams through `defusedxml`'s iterparse, with DTDs, entities and external references forbidden, so a
file with one of them is refused with a plain message. A file over `MAX_OSM_BYTES` is refused before it is
read. Each element is read when it closes: a way's node references, a relation's members and an element's tags
are taken from their own end events and removed at once, so no element holds its children. Nesting deeper than
`OSM_MAX_DEPTH` levels, a way with more node references than `MAX_FEATURE_VERTICES`, a relation with more than
`OSM_MAX_MEMBERS` members and an element with more than `OSM_MAX_TAGS` tags are each refused.

Nodes, ways and relations are taken in the file's order. A way's node references resolve against the nodes
read before it. A closed way is an area only when its tags imply one (see `_area_tags`); a closed waterway or
tree row is a closed line. An unclosed building way is skipped with a counted warning unless a relation takes
it.

A `type=multipolygon` relation joins its outer and inner member ways end to end into rings, with an endpoint
map, so the cost is linear in the member ways. Its outer ways' tags are inherited only when the relation has
no tags besides `type`. A member way is consumed, and so not a feature of its own, when the relation inherited
its tags from it, when it is an outer way of the relation's own kind, or when an inner way's classification
is within the relation's. A relation whose rings cannot be closed is skipped, with a warning count, and its
member ways stay features. A repeated member is taken once, with its first role, and a relation whose member
ways hold more than `MAX_FEATURE_VERTICES` node references is refused before its rings are joined.

Features and vertices are counted per context kind as the file streams. An import counts only the features of
its kind, which the runner passes as `import_kind`. An inspect, with no kind, refuses a file only when one
kind exceeds a limit, and names that kind. The node references of every way, and one unit per way and per
relation, count against `MAX_VERTICES`, tagged or not, because the ways are kept in memory to resolve the
relations. An element keeps the tags its rules read and the first `MAX_ATTRIBUTES` others. A repeated node,
way or relation id is refused. Coordinates are longitude and latitude in EPSG:4326, in the native order EN.
"""

from __future__ import annotations

import functools
import math
import re
from array import array
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from importlib import import_module
from pathlib import Path
from types import ModuleType
from typing import Any
from xml.etree.ElementTree import ParseError

import numpy as np

from coypu_io_gis.envelope import GisExtraMissing
from coypu_io_gis.sources.registry import CrsTransform, ImportedObject, InspectReport, parsed_once
from coypu_io_gis.sources.runner import import_kind, note
from coypu_io_gis.sources.warned import reported, warned
from coypu_io_gis.vector.features import (
    REPEATED_RING_REASON,
    RawFeature,
    build_features,
    canonical_ring,
    extent_of,
    host_of_holes,
    nesting_limits,
    signed_area,
    zero_area,
)
from coypu_kernel.cancel import CancelToken
from coypu_model import context
from coypu_model.context import (
    CONTEXT_KINDS,
    OSM_RULES,
    OSM_SCHEME,
    Attribute,
    ContextFeature,
    GeometryType,
    classify,
    clean_attributes,
    feature_hash,
)
from coypu_model.sources import ImportSettings, SourceKind
from coypu_protocol.messages import MessageRef

FORMAT_ID = "osm-xml"
DECLARED_CRS = "EPSG:4326"
MAX_OSM_BYTES = 1 << 30
OSM_MAX_DEPTH = 4  # osm, way or relation, nd / member / tag: the deepest an element may nest
OSM_MAX_MEMBERS = 20_000  # per multipolygon relation
OSM_MAX_TAGS = 1_000  # per element
_HEAD = 1 << 16
_OSM_ROOT = re.compile(rb"<osm[\s>/]")
_OUTER_ROLES = frozenset({"", "outer"})
_AREA_NATURAL = frozenset({"wood", "scrub", "water", "wetland"})
_RULE_TAGS = frozenset().union(*(rule.reads for rule in OSM_RULES))  # the keys a rule reads come first
_Classes = frozenset[tuple[SourceKind, str]]


def _kept_tags(tags: Mapping[str, str]) -> tuple[dict[str, Attribute], int]:
    """The tags an element keeps, and how many were dropped. The keys the OSM rules read come first, so the
    32-attribute cut never drops one that classifies: classification sees every key it reads."""
    ordered = {key: value for key, value in tags.items() if key in _RULE_TAGS}
    ordered.update((key, value) for key, value in tags.items() if key not in _RULE_TAGS)
    return clean_attributes(ordered)


def _area_tags(attributes: Mapping[str, Attribute]) -> bool:
    """Whether a closed way's tags imply an area: `area=yes`, or a building, landuse, water or leisure key, or
    a natural value of wood, scrub, water or wetland. `area=no` is never an area."""
    area = attributes.get("area")
    if area == "no":
        return False
    if area == "yes":
        return True
    return (
        any(key in attributes for key in ("building", "landuse", "water", "leisure"))
        or attributes.get("natural") in _AREA_NATURAL
    )


_CLASSES_MEMO_ENTRIES = 4096  # distinct tag sets remembered by `_classes`; a crafted file cannot grow it
_EVENTS_PER_DEADLINE_CHECK = 64  # parser events, and pending features, between two checks of the token
_FEATURE_NBYTES = 256  # the cache's estimate of one feature's object, beside its coordinates and attributes


def _classes(attributes: Mapping[str, Attribute], geometry: GeometryType) -> _Classes:
    """The (kind, subclass) pairs the tags of a feature of `geometry` classify to under the OSM rules.

    The probe is memoised per tag set (T-163 contract 6): a file repeats a few tag sets many thousand times,
    and the probe builds a feature for every context kind each time. The key holds each value's type, so `1`
    and `True` are different tag sets."""
    key = tuple((name, type(value), value) for name, value in attributes.items())
    return _classes_memo(key, geometry)


@functools.lru_cache(maxsize=_CLASSES_MEMO_ENTRIES)
def _classes_memo(key: tuple[tuple[str, type, Attribute], ...], geometry: GeometryType) -> _Classes:
    return _probe_classes({name: value for name, _type, value in key}, geometry)


def _probe_classes(attributes: Mapping[str, Attribute], geometry: GeometryType) -> _Classes:
    polygon = geometry is GeometryType.POLYGON
    probe = ContextFeature(
        key="probe",
        geometry=geometry,
        coords=np.zeros((1, 2)),
        parts=np.array([0], dtype=np.int32),
        polygons=np.array([0] if polygon else [], dtype=np.int32),
        attributes=attributes,
        anchor=(0.0, 0.0),
    )
    found = {(kind, subclass) for kind in CONTEXT_KINDS if (subclass := classify(kind, probe, OSM_SCHEME))}
    return frozenset(found)


def _way_is_closed(refs: Sequence[int]) -> bool:
    return len(refs) >= 4 and refs[0] == refs[-1]


def _way_classes(refs: Sequence[int], tags: Mapping[str, str]) -> _Classes:
    attributes, _ = _kept_tags(tags)
    geometry = GeometryType.POLYGON if _way_is_closed(refs) and _area_tags(attributes) else GeometryType.LINE
    return _classes(attributes, geometry)


def _xml() -> tuple[ModuleType, ModuleType]:
    try:
        return import_module("defusedxml.ElementTree"), import_module("defusedxml.common")
    except ImportError as exc:
        raise GisExtraMissing(
            "the 'defusedxml' package is not installed; install the optional GIS dependencies with "
            "`uv sync --extra gis`"
        ) from exc


def _identity(attrib: Mapping[str, str]) -> int | None:
    try:
        return int(attrib.get("id", ""))
    except ValueError:
        return None


def _position(attrib: Mapping[str, str]) -> tuple[float, float] | None:
    try:
        lat = float(attrib.get("lat", ""))
        lon = float(attrib.get("lon", ""))
    except ValueError:
        return None
    if not (math.isfinite(lat) and math.isfinite(lon)) or not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None
    return lon, lat


def _rings(ways: Sequence[Sequence[int]]) -> list[list[int]] | None:
    """The ways joined end to end into closed rings of node ids, each closing on its first id.

    The ways are indexed by their end nodes, and a ring grows from its last node, so the cost is linear in the
    number of ways (T-150 B). A way is taken at most once. None when a way is too short, a ring cannot be
    closed, or a ring has fewer than three nodes."""
    if any(len(way) < 2 for way in ways):
        return None
    ends: dict[int, list[int]] = {}
    for index, way in enumerate(ways):
        if way[0] != way[-1]:
            ends.setdefault(way[0], []).append(index)
            ends.setdefault(way[-1], []).append(index)
    used = [False] * len(ways)

    def take(node: int) -> int | None:
        candidates = ends.get(node, [])
        while candidates:
            index = candidates.pop()
            if not used[index]:
                used[index] = True
                return index
        return None

    rings: list[list[int]] = []
    for index, way in enumerate(ways):
        if used[index]:
            continue
        used[index] = True
        ring = list(way)  # a closed way is a ring on its own, and the loop below does nothing
        while ring[0] != ring[-1]:
            after = take(ring[-1])
            if after is None:
                return None
            other = ways[after]
            ring.extend(other[1:] if other[0] == ring[-1] else reversed(other[:-1]))
        if len(set(ring)) < 3:
            return None
        rings.append(ring)
    return rings


class _Element:
    """An open top-level element (a node, a way or a relation), with what its children have added so far."""

    __slots__ = (
        "tag",
        "attrib",
        "refs",
        "refs_valid",
        "tags",
        "others",
        "overflow",
        "tag_count",
        "members",
        "members_valid",
    )

    def __init__(self, tag: str, attrib: dict[str, str]) -> None:
        self.tag = tag
        self.attrib = attrib
        self.refs: array = array("q")
        self.refs_valid = True
        self.tags: dict[str, str] = {}  # the tags the rules read, and the first MAX_ATTRIBUTES others
        self.others = 0
        self.overflow = 0  # the other tags past that cut, counted for the warning
        self.tag_count = 0
        self.members: list[tuple[str, int, str]] = []
        self.members_valid = True

    def add(self, child: Any) -> None:
        """Take in a child element as it closes: a node reference, a member or a tag. The caller removes
        it."""
        if child.tag == "nd" and self.tag == "way":
            try:
                self.refs.append(int(child.get("ref", "")))
            except (ValueError, OverflowError):
                self.refs_valid = False
            if len(self.refs) > context.MAX_FEATURE_VERTICES:
                raise ValueError(
                    f"a way has more than the limit MAX_FEATURE_VERTICES = {context.MAX_FEATURE_VERTICES} "
                    "node references"
                )
        elif child.tag == "member" and self.tag == "relation":
            try:
                ref = int(child.get("ref", ""))
            except ValueError:
                self.members_valid = False
            else:
                self.members.append((child.get("type", ""), ref, child.get("role", "")))
            if len(self.members) > OSM_MAX_MEMBERS:
                raise ValueError(
                    f"a relation has more than the limit OSM_MAX_MEMBERS = {OSM_MAX_MEMBERS} members"
                )
        elif child.tag == "tag":
            self.tag_count += 1
            if self.tag_count > OSM_MAX_TAGS:
                raise ValueError(f"an element has more than the limit OSM_MAX_TAGS = {OSM_MAX_TAGS} tags")
            key = child.get("k")
            if not key:
                return
            value = child.get("v", "")
            if key in _RULE_TAGS or key in self.tags:
                self.tags[key] = value
            elif self.others < context.MAX_ATTRIBUTES:
                self.tags[key] = value
                self.others += 1
            else:
                self.overflow += 1


@dataclass
class _Pending:
    raw: RawFeature
    vertices: int
    classes: _Classes


@dataclass
class _Parsed:
    declared_crs: str | None
    raws: list[RawFeature] = field(default_factory=list)
    messages: list[MessageRef] = field(default_factory=list)
    counts: dict[str, int] = field(default_factory=dict)

    def cache_nbytes(self) -> int:
        """The size estimate of this parse for the parse cache (T-163, F81): the coordinates of each piece,
        the text of each attribute, and a fixed cost per feature for its object."""
        total = 0
        for raw in self.raws:
            total += _FEATURE_NBYTES
            for piece in [*raw.lines, *(ring for polygon in raw.polygons for ring in polygon)]:
                total += int(piece.nbytes)
            total += sum(len(name) + len(str(value)) for name, value in raw.attributes.items())
        return total


class _Stream:
    """The state of one OSM file as it streams: the nodes, the ways and the features in file order."""

    def __init__(self, name: str, kind: SourceKind | None) -> None:
        self.name = name
        self.kind = kind  # the import's kind, or None for an inspect of every kind
        self.nodes: dict[int, tuple[float, float] | None] = {}  # None for a node whose position is not valid
        self.ways: dict[int, tuple[array, dict[str, str]]] = {}  # the ways with two or more node references
        self.way_ids: set[int] = set()
        self.ref_total = 0  # node references, ways and relations, against MAX_VERTICES
        self.relation_ids: set[int] = set()
        self.pending: dict[str, _Pending] = {}
        self.open_buildings: set[str] = set()  # unclosed building ways, kept only until a relation takes them
        self.features: dict[SourceKind, int] = {}
        self.vertices: dict[SourceKind, int] = {}
        self.skipped: dict[str, int] = {}
        self.ring_skips: dict[tuple[str, str], int] = {}  # (role, reason) of each ring skipped, counted
        self.ignored: dict[str, int] = {}
        self.dropped = 0

    def skip(self, reason: str) -> None:
        self.skipped[reason] = self.skipped.get(reason, 0) + 1

    def skip_rings(self, count: int, reason: str, role: str = "inner") -> None:
        self.ring_skips[(role, reason)] = self.ring_skips.get((role, reason), 0) + count

    def ignore(self, count: int, reason: str) -> None:
        """Elements the reader reads past without making them features or skips, counted for the warning."""
        self.ignored[reason] = self.ignored.get(reason, 0) + count

    def _count(self, units: int) -> None:
        """Counts node references, ways and relations as the file streams. A way or a relation counts at least
        one unit, so that a file of empty elements is bounded too (T-150 B)."""
        self.ref_total += units
        if self.ref_total > context.MAX_VERTICES:
            raise ValueError(
                f"the file has more than the limit MAX_VERTICES = {context.MAX_VERTICES} node references, "
                "ways and relations"
            )

    def _scope(self, classes: _Classes) -> set[SourceKind]:
        """The kinds an element counts for: its own kinds, or only the import's kind."""
        kinds = {kind for kind, _ in classes}
        if self.kind is not None:
            kinds &= {self.kind}
        return kinds

    def _admit(self, key: str, raw: RawFeature, vertices: int, classes: _Classes) -> None:
        if vertices > context.MAX_FEATURE_VERTICES:
            raise ValueError(
                f"a feature has {vertices} vertices, more than the limit MAX_FEATURE_VERTICES = "
                f"{context.MAX_FEATURE_VERTICES}"
            )
        if not classes:
            return
        scope = self._scope(classes)
        for kind in scope:
            self.features[kind] = self.features.get(kind, 0) + 1
            self.vertices[kind] = self.vertices.get(kind, 0) + vertices
            if self.features[kind] > context.MAX_FEATURES:
                raise ValueError(
                    f"the {kind.value} features of '{self.name}' are more than the limit MAX_FEATURES = "
                    f"{context.MAX_FEATURES}"
                )
            if self.vertices[kind] > context.MAX_VERTICES:
                raise ValueError(
                    f"the {kind.value} vertices of '{self.name}' are more than the limit MAX_VERTICES = "
                    f"{context.MAX_VERTICES}"
                )
        self.pending[key] = _Pending(raw, vertices, classes)

    def _consume(self, key: str) -> None:
        """A way that a relation has taken into its rings is no feature of its own."""
        self.open_buildings.discard(key)
        taken = self.pending.pop(key, None)
        if taken is None:
            return
        for kind in self._scope(taken.classes):
            self.features[kind] -= 1
            self.vertices[kind] -= taken.vertices

    def element(self, elem: _Element) -> None:
        self.dropped += elem.overflow
        if elem.tag == "node":
            self.node(elem)
        elif elem.tag == "way":
            self.way(elem)
        elif elem.tag == "relation":
            self.relation(elem)

    def node(self, elem: _Element) -> None:
        ident = _identity(elem.attrib)
        if ident is None:
            self.skip("a node with no valid id")
            return
        if ident in self.nodes:
            raise ValueError(f"'{self.name}' repeats the node id {ident}: OSM XML must list each id once")
        if len(self.nodes) >= context.MAX_VERTICES:
            raise ValueError(
                f"the file has more than the limit MAX_VERTICES = {context.MAX_VERTICES} nodes, "
                "and its nodes are kept in memory"
            )
        position = _position(elem.attrib)
        self.nodes[ident] = position
        if position is None:
            self.skip("a node whose position is not a finite number in longitude and latitude range")
            return
        if not elem.tags:
            return
        attributes, lost = _kept_tags(elem.tags)
        self.dropped += lost
        classes = _classes(attributes, GeometryType.POINT)
        if classes:
            raw = RawFeature(
                f"node/{ident}", GeometryType.POINT, lines=[np.array([position])], attributes=attributes
            )
            self._admit(f"node/{ident}", raw, 1, classes)

    def way(self, elem: _Element) -> None:
        ident = _identity(elem.attrib)
        if ident is None or not elem.refs_valid:
            self.skip("a way with no valid id or node reference")
            return
        if ident in self.way_ids:
            raise ValueError(f"'{self.name}' repeats the way id {ident}: OSM XML must list each id once")
        self.way_ids.add(ident)
        refs = elem.refs
        self._count(max(1, len(refs)))
        if len(refs) < 2:
            self.skip("a way with fewer than two nodes")
            return
        self.ways[ident] = (refs, elem.tags)
        attributes, lost = _kept_tags(elem.tags)
        self.dropped += lost
        key = f"way/{ident}"
        closed = _way_is_closed(refs)
        line_classes = _classes(attributes, GeometryType.LINE)
        if not closed and SourceKind.BUILDINGS in self._scope(line_classes):
            self.open_buildings.add(key)
            return
        geometry = GeometryType.POLYGON if closed and _area_tags(attributes) else GeometryType.LINE
        classes = _classes(attributes, geometry)
        if not classes:
            return
        if any(self.nodes.get(ref) is None for ref in refs):
            self.skip(
                "a way that names a node that does not come before it in the file: OSM XML must list nodes "
                "before ways and relations"
            )
            return
        coords = np.array([self.nodes[ref] for ref in refs], dtype=np.float64)
        if geometry is GeometryType.POLYGON:
            coords = coords[:-1]
            raw = RawFeature(key, geometry, polygons=[[coords]], attributes=attributes)
        else:
            raw = RawFeature(key, geometry, lines=[coords], attributes=attributes)
        self._admit(key, raw, len(coords), classes)

    def relation(self, elem: _Element) -> None:
        ident = _identity(elem.attrib)
        if ident is None:
            self.skip("a relation with no valid id")
            return
        if ident in self.relation_ids:
            raise ValueError(f"'{self.name}' repeats the relation id {ident}: OSM XML must list each id once")
        self.relation_ids.add(ident)
        self._count(1)
        tags = elem.tags
        if tags.get("type") != "multipolygon":
            return
        if not elem.members_valid:
            self.skip("a multipolygon relation with a member that has no valid reference")
            return
        first: dict[tuple[str, int], str] = {}  # a repeated member is taken once, with its first role
        for kind, ref, role in elem.members:
            first.setdefault((kind, ref), role)
        nested = sum(1 for kind, _ in first if kind == "relation")
        if nested:
            self.ignore(nested, "relation members of a multipolygon relation (not followed)")
        outers = [ref for (kind, ref), role in first.items() if kind == "way" and role in _OUTER_ROLES]
        inners = [ref for (kind, ref), role in first.items() if kind == "way" and role == "inner"]
        if not outers:
            self.skip("a multipolygon relation with no outer way")
            return
        if any(ref not in self.ways for ref in (*outers, *inners)):
            self.skip("a multipolygon relation with a member way the file does not hold")
            return
        expanded = sum(len(self.ways[ref][0]) for ref in {*outers, *inners})
        if expanded > context.MAX_FEATURE_VERTICES:  # before any ring is joined, so the joins stay bounded
            raise ValueError(
                f"a feature has {expanded} vertices, more than the limit MAX_FEATURE_VERTICES = "
                f"{context.MAX_FEATURE_VERTICES}"
            )
        self._count(expanded)  # each relation expands its member ways again, so it pays for them (T-150 B)
        member_nodes = [node for ref in {*outers, *inners} for node in self.ways[ref][0]]
        if any(self.nodes.get(node) is None for node in member_nodes):
            self.skip("a multipolygon relation that names a node the file does not hold")
            return
        outer_rings = _rings([self.ways[ref][0] for ref in outers])
        inner_rings = _rings([self.ways[ref][0] for ref in inners])
        if outer_rings is None or inner_rings is None:
            self.skip("a multipolygon relation whose ring cannot be closed")
            return
        outer_all = [self._coords(ring) for ring in outer_rings]
        outer_areas = [signed_area(coords) for coords in outer_all]  # once per ring (T-150 B, round 4)
        if any(zero_area(coords, area) for coords, area in zip(outer_all, outer_areas, strict=True)):
            self.skip("a multipolygon relation with an outer ring of zero area")
            return
        # An outer way that repeats an earlier outer way, in any rotation or direction, is one ring: it is
        # skipped with its reason, as a repeated ring of a Shapefile record is (T-150 B, round 4).
        seen: set[tuple[tuple[float, float], ...]] = set()
        outer_coords: list[np.ndarray] = []
        kept_areas: list[float] = []
        for coords, area in zip(outer_all, outer_areas, strict=True):
            key = canonical_ring(coords)
            if key in seen:
                self.skip_rings(1, REPEATED_RING_REASON, role="outer")
                continue
            seen.add(key)
            outer_coords.append(coords)
            kept_areas.append(area)
        inner_coords = [self._coords(ring) for ring in inner_rings]
        holes = [coords for coords in inner_coords if not zero_area(coords)]
        if len(holes) < len(inner_coords):
            self.skip_rings(len(inner_coords) - len(holes), "it has zero area")
        found = host_of_holes(outer_coords, kept_areas, holes)
        if found is None:
            raise ValueError(f"the rings of relation/{ident} {nesting_limits()}")
        hosts, orphans = found
        if orphans:
            self.skip_rings(len(orphans), "it lies outside every outer ring")
        polygons = [
            [outer, *(holes[hole] for hole in hosts[index])] for index, outer in enumerate(outer_coords)
        ]
        inherited = not any(key != "type" for key in tags)
        if inherited:
            combined: dict[str, str] = {}
            for ref in outers:
                for key, value in self.ways[ref][1].items():
                    combined.setdefault(key, value)
            combined["type"] = "multipolygon"
        else:
            combined = dict(tags)
        attributes, lost = _kept_tags(combined)
        self.dropped += lost
        relation_classes = _classes(attributes, GeometryType.POLYGON)
        relation_kinds = {kind for kind, _ in relation_classes}
        outer_set = set(outers)
        for ref in (*outers, *inners):
            member_classes = _way_classes(self.ways[ref][0], self.ways[ref][1])
            if ref in outer_set:  # an outer way of the relation's own kind is consumed, whatever its subclass
                member_kinds = {kind for kind, _ in member_classes}
                taken = inherited or bool(member_kinds & relation_kinds)
            else:
                taken = member_classes <= relation_classes
            if taken:
                self._consume(f"way/{ref}")
        if not relation_classes:
            return
        vertices = sum(len(ring) for polygon in polygons for ring in polygon)
        key = f"relation/{ident}"
        raw = RawFeature(key, GeometryType.POLYGON, polygons=polygons, attributes=attributes)
        self._admit(key, raw, vertices, relation_classes)

    def _coords(self, ring: list[int]) -> np.ndarray:
        return np.array([self.nodes[ref] for ref in ring[:-1]], dtype=np.float64)

    def finish(self, token: CancelToken) -> _Parsed:
        from coypu_io_gis.jobs import check_deadline  # deferred (ADR 0012)

        parsed = _Parsed(declared_crs=DECLARED_CRS)
        for index, item in enumerate(self.pending.values()):
            if index % _EVENTS_PER_DEADLINE_CHECK == 0:
                check_deadline(token)
            kind = item.raw.geometry.value
            parsed.counts[kind] = parsed.counts.get(kind, 0) + 1
            if self._scope(item.classes):
                parsed.raws.append(item.raw)
        if self.open_buildings:
            reason = "a building way that is not closed"
            self.skipped[reason] = self.skipped.get(reason, 0) + len(self.open_buildings)
        for reason, count in self.skipped.items():
            parsed.messages.append(warned("osm.features_skipped", count=count, reason=reason))
        for (role, reason), count in self.ring_skips.items():
            parsed.messages.append(
                warned(
                    "osm.ring_skipped" if count == 1 else "osm.rings_skipped",
                    count=count,
                    role=role,
                    reason=reason,
                )
            )
        for reason, count in self.ignored.items():
            parsed.messages.append(warned("osm.elements_ignored", count=count, reason=reason))
        if self.dropped:
            parsed.messages.append(warned("osm.tags_dropped", count=self.dropped))
        return parsed


def _parse_document(path: Path, kind: SourceKind | None, token: CancelToken | None = None) -> _Parsed:
    """The parse of one OSM XML file. It takes `token` (T-163, F91): the deadline is checked every
    `_EVENTS_PER_DEADLINE_CHECK` events and once per feature when the file is finished, so a crafted body
    inside the caps is refused on time. The default token is `PARSE_DEADLINE_S` from the call."""
    from coypu_io_gis.jobs import check_deadline, default_token  # deferred (ADR 0012)

    name = path.name
    size = path.stat().st_size
    if size > MAX_OSM_BYTES:
        raise ValueError(f"'{name}' is {size} bytes, more than the limit of {MAX_OSM_BYTES} bytes")
    token = default_token(name) if token is None else token
    etree, common = _xml()
    stream = _Stream(name, kind)
    open_elements: list[Any] = []
    top: _Element | None = None
    events_seen = 0
    try:
        with path.open("rb") as handle:
            events: Iterable[tuple[str, Any]] = etree.iterparse(
                handle,
                events=("start", "end"),
                forbid_dtd=True,
                forbid_entities=True,
                forbid_external=True,
            )
            for event, elem in events:
                events_seen += 1
                if events_seen % _EVENTS_PER_DEADLINE_CHECK == 0:
                    check_deadline(token)
                if event == "start":
                    depth = len(open_elements) + 1
                    if depth > OSM_MAX_DEPTH:
                        raise ValueError(
                            f"'{name}' nests deeper than the limit OSM_MAX_DEPTH = {OSM_MAX_DEPTH}"
                        )
                    if depth == 1 and elem.tag != "osm":
                        raise ValueError(f"'{name}' is not an OpenStreetMap XML file: its root is not 'osm'")
                    if depth == 2:
                        top = _Element(elem.tag, dict(elem.attrib))
                    open_elements.append(elem)
                    continue
                open_elements.pop()
                depth = len(open_elements) + 1
                if depth == 1:
                    continue
                parent = open_elements[-1]
                if depth == 2:
                    if top is not None:
                        stream.element(top)
                    top = None
                    parent.clear()
                    continue
                if depth == 3 and top is not None:
                    top.add(elem)
                del parent[-1]
    except common.DefusedXmlException as exc:
        raise ValueError(f"'{name}' {_refusal(exc, common)}") from None
    except ParseError as exc:
        raise ValueError(f"'{name}' is not well-formed XML: {exc}") from None
    return stream.finish(token)


def _parse_file(path: Path) -> _Parsed:
    """The parsed file. Inside an import run, which fixes its kind, the file is parsed once, though both its
    inspect and its read ask for it (T-150, F8, B8). The import kind changes the parse, so it is part of the
    key. The key is the file's content, as the parse cache keeps it (T-163, F81): an inspect that runs under
    the kind of its import leaves a parse that the import reuses."""
    from coypu_io_gis.sources.registry import content_digest, in_parse_scope

    kind = import_kind()
    if not in_parse_scope():
        return _parse_document(path, kind)
    key = (FORMAT_ID, content_digest(path), path.stat().st_size, kind)
    return parsed_once(key, lambda: _parse_document(path, kind))


def _refusal(exc: Exception, common: ModuleType) -> str:
    # With DTDs forbidden, an entity or an external reference can only sit in a DTD, so it is refused as a
    # DTD.
    if isinstance(exc, common.DTDForbidden):
        return "has a DTD, which is refused"
    return "is refused by the XML safety checks"


class OsmXmlReader:
    format_id = FORMAT_ID
    READING_VERSION = 1  # what this reader makes of a file; bump it when that changes (T-181)
    kinds = CONTEXT_KINDS
    suffixes = (".osm",)
    native_order = "EN"
    attribute_scheme = OSM_SCHEME

    def sniff(self, path: Path) -> bool:
        try:
            with Path(path).open("rb") as handle:
                head = handle.read(_HEAD)
        except OSError:
            return False
        return _OSM_ROOT.search(head) is not None

    def inspect(self, path: Path) -> InspectReport:
        parsed = _parse_file(Path(path))
        warnings = tuple(parsed.messages)
        if not parsed.raws:
            warnings = (*warnings, warned("vector.no_feature"))
        return InspectReport(
            format_id=FORMAT_ID,
            kind=SourceKind.BUILDINGS,
            declared_crs=DECLARED_CRS,
            extent=extent_of(parsed.raws),
            counts=parsed.counts,
            suggested=ImportSettings(horizontal_crs=DECLARED_CRS),
            licence_hint=None,
            **reported(warnings),
        )

    def read(
        self, path: Path, settings: ImportSettings, transform: CrsTransform, clip_polygon: object | None
    ) -> Iterable[ImportedObject]:
        parsed = _parse_file(Path(path))
        for message in parsed.messages:
            note(message)
        skipped: dict[str, int] = {}
        features = build_features(parsed.raws, transform, clip_polygon, skipped)
        for reason, count in skipped.items():
            note(warned("vector.features_skipped", count=count, reason=reason))
        return [ImportedObject(feature.key, feature_hash(feature), feature) for feature in features]
