"""Context features: the vector model of buildings, vegetation and water bodies (ADR 0009, T-150).

A feature is a point, a line or a polygon with attributes, in the project CRS. Pure: numpy only. Geometry that
needs shapely (WKB, the clip test, the anchor point) is done in `io/vector`, and file access in the readers.

Polygons store each ring open (no repeated closing vertex); the first ring of a polygon is its exterior, the
rings after it are holes. `parts` holds the start of each part (a line, a point, or a ring) in `coords`, and
`polygons` the start of each polygon in `parts`.

`classify` turns a feature into the subclass of a source kind under an attribute scheme: "none" for files
whose user chose the layer, "osm" for OpenStreetMap tags. `feature_hash` is the content hash that re-import
reports use to tell changed features from unchanged ones (T-156).
"""

from __future__ import annotations

import hashlib
import json
import math
import unicodedata
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum

import numpy as np

from coypu_builder.domain.buildings import MAX_HEIGHT_M, MIN_HEIGHT_M
from coypu_builder.domain.model.ids import EntityId
from coypu_builder.domain.sources import MAX_ATTRIBUTE_NAME_LEN, SourceKind

MAX_FEATURES = 250_000  # per source, counted after classification
MAX_VERTICES = 5_000_000  # per source, counted after classification
MAX_FEATURE_VERTICES = 100_000  # per feature
MAX_ATTRIBUTES = 32
MAX_ATTRIBUTE_TEXT = 256
CONTEXT_KINDS = frozenset({SourceKind.BUILDINGS, SourceKind.VEGETATION, SourceKind.WATER})

NO_SCHEME = "none"
OSM_SCHEME = "osm"
ZABAGED_SCHEME = "zabaged"
ATTRIBUTE_SCHEMES = (NO_SCHEME, OSM_SCHEME, ZABAGED_SCHEME)
HASH_MM = 1000.0  # coordinates are hashed rounded to 1 mm


class GeometryType(StrEnum):
    POINT = "point"
    LINE = "line"
    POLYGON = "polygon"


Attribute = str | int | float | bool


@dataclass(frozen=True)
class ContextFeature:
    key: str  # the source's own stable key
    geometry: GeometryType
    coords: np.ndarray  # float64 (n, 2): E, N in the project CRS
    parts: np.ndarray  # int32: the start of each part (a line, a point, or a ring) in `coords`
    polygons: np.ndarray  # int32: the start of each polygon in `parts`; empty unless POLYGON
    attributes: Mapping[str, Attribute]
    anchor: tuple[float, float]  # E, N of the point that places the feature in one tile
    subclass: str = ""

    def __post_init__(self) -> None:
        coords = np.asarray(self.coords, dtype=np.float64)
        parts = np.asarray(self.parts, dtype=np.int32)
        polygons = np.asarray(self.polygons, dtype=np.int32)
        object.__setattr__(self, "coords", coords)
        object.__setattr__(self, "parts", parts)
        object.__setattr__(self, "polygons", polygons)
        if not isinstance(self.geometry, GeometryType):
            raise ValueError(f"geometry must be a GeometryType, got {self.geometry!r}")
        if coords.ndim != 2 or coords.shape[1] != 2 or len(coords) == 0:
            raise ValueError("coords must be a non-empty (n, 2) array")
        if parts.ndim != 1 or len(parts) == 0 or parts[0] != 0 or np.any(np.diff(parts) <= 0):
            raise ValueError("parts must start at 0 and increase strictly")
        if parts[-1] >= len(coords):
            raise ValueError("a part starts beyond the last vertex")
        if self.geometry is GeometryType.POLYGON:
            if polygons.ndim != 1 or len(polygons) == 0 or polygons[0] != 0 or np.any(np.diff(polygons) <= 0):
                raise ValueError("a polygon feature needs polygons that start at 0 and increase strictly")
            if polygons[-1] >= len(parts):
                raise ValueError("a polygon starts beyond the last part")
        elif len(polygons):
            raise ValueError("only a polygon feature has polygons")
        if len(self.anchor) != 2 or not all(math.isfinite(v) for v in self.anchor):
            raise ValueError("the anchor must be a finite (E, N) pair")
        if len(self.attributes) > MAX_ATTRIBUTES:
            raise ValueError(f"a feature holds at most {MAX_ATTRIBUTES} attributes")

    @property
    def vertex_count(self) -> int:
        return len(self.coords)


NOTE_MAX = 200  # an override's note, in characters (T-156)
REFUSED_CATEGORIES = frozenset({"Cc", "Zl", "Zp"})  # a control, a line or a paragraph separator
BIDI_CONTROLS = frozenset(range(0x202A, 0x202F)) | frozenset(range(0x2066, 0x206A))


def refused_character(character: str) -> bool:
    """True for a character no user text may hold: a control, a line or paragraph separator, or a bidi
    control. The handler's text check and the file reader's note check both use this one function (F9)."""
    return unicodedata.category(character) in REFUSED_CATEGORIES or ord(character) in BIDI_CONTROLS


@dataclass(frozen=True)
class ObjectOverride:
    """The user's decision about one context object (T-156): hidden, or a height for a building, and a note.
    All three at their defaults is no override at all; the project holds none for such an object."""

    object_id: EntityId
    source_id: str
    hidden: bool = False
    height_m: float | None = None  # buildings only; MIN_HEIGHT_M <= h <= MAX_HEIGHT_M
    note: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.hidden, bool):
            raise ValueError("hidden must be true or false")
        if self.height_m is not None:
            height = self.height_m
            if isinstance(height, bool) or not isinstance(height, (int, float)):
                raise ValueError("height_m must be a number")
            if not (math.isfinite(height) and MIN_HEIGHT_M <= height <= MAX_HEIGHT_M):
                raise ValueError(
                    f"height_m must be between {MIN_HEIGHT_M:g} and {MAX_HEIGHT_M:g} metres, got {height}"
                )
        if not isinstance(self.note, str) or len(self.note) > NOTE_MAX:
            raise ValueError(f"the note must be text of at most {NOTE_MAX} characters")
        if any(refused_character(character) for character in self.note):
            raise ValueError("the note must not hold a control, line or bidirectional control character")

    @property
    def is_default(self) -> bool:
        return not self.hidden and self.height_m is None and self.note == ""


@dataclass(frozen=True)
class OsmRule:
    """One row of the OSM table: a source kind, the tag that must be present, and what it classifies as.

    `reads` holds every tag key the rule looks at, its own `tag` and the keys its subclass reads. The reader's
    priority keys are derived from it, so a rule that reads a key the reader does not know would be a bug."""

    kind: SourceKind
    tag: str
    values: frozenset[str] | None  # the accepted values; None = any value outside `excluded`
    excluded: frozenset[str] = frozenset()
    geometry: GeometryType | None = None  # None = any geometry
    subclass: Callable[[Mapping[str, Attribute]], str] = lambda tags: ""
    reads: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        if self.tag not in self.reads:
            raise ValueError(f"an OSM rule reads its tag '{self.tag}', so the tag must be in its reads")

    def matches(self, feature: ContextFeature) -> bool:
        if self.geometry is not None and feature.geometry is not self.geometry:
            return False
        if self.tag not in feature.attributes:
            return False
        value = str(feature.attributes[self.tag])
        if self.values is not None:
            return value in self.values
        return value not in self.excluded


def _fixed(subclass: str) -> Callable[[Mapping[str, Attribute]], str]:
    return lambda tags: subclass


def _building_subclass(tags: Mapping[str, Attribute]) -> str:
    value = str(tags["building"])
    return "building" if value in ("", "yes") else value


def _water_body_subclass(tags: Mapping[str, Attribute]) -> str:
    return str(tags.get("water", "")) or "water"


def _waterway_subclass(tags: Mapping[str, Attribute]) -> str:
    return str(tags["waterway"])


# The OSM classification table (T-150, the user's rules). Each row names its kind, so T-152 and T-153 extend
# the table here and nowhere else.
OSM_RULES: tuple[OsmRule, ...] = (
    OsmRule(
        SourceKind.BUILDINGS,
        "building",
        None,
        excluded=frozenset({"no"}),
        subclass=_building_subclass,
        reads=frozenset({"building"}),
    ),
    OsmRule(
        SourceKind.VEGETATION,
        "landuse",
        frozenset({"forest"}),
        subclass=_fixed("wood"),
        reads=frozenset({"landuse"}),
    ),
    OsmRule(
        SourceKind.VEGETATION,
        "natural",
        frozenset({"wood"}),
        subclass=_fixed("wood"),
        reads=frozenset({"natural"}),
    ),
    OsmRule(
        SourceKind.VEGETATION,
        "natural",
        frozenset({"scrub"}),
        subclass=_fixed("scrub"),
        reads=frozenset({"natural"}),
    ),
    OsmRule(
        SourceKind.VEGETATION,
        "natural",
        frozenset({"tree"}),
        geometry=GeometryType.POINT,
        subclass=_fixed("tree"),
        reads=frozenset({"natural"}),
    ),
    OsmRule(
        SourceKind.VEGETATION,
        "natural",
        frozenset({"tree_row"}),
        geometry=GeometryType.LINE,
        subclass=_fixed("tree_row"),
        reads=frozenset({"natural"}),
    ),
    OsmRule(
        SourceKind.WATER,
        "natural",
        frozenset({"water"}),
        subclass=_water_body_subclass,
        reads=frozenset({"natural", "water"}),
    ),
    OsmRule(
        SourceKind.WATER,
        "waterway",
        frozenset({"river", "stream", "canal", "ditch", "drain"}),
        geometry=GeometryType.LINE,
        subclass=_waterway_subclass,
        reads=frozenset({"waterway"}),
    ),
    OsmRule(
        SourceKind.WATER,
        "landuse",
        frozenset({"reservoir", "basin"}),
        subclass=_fixed("reservoir"),
        reads=frozenset({"landuse"}),
    ),
)


ZABAGED_TYPE = "zabaged_type"  # the WFS type a provider writes into each feature (T-154)
ZABAGED_FID = (
    "FID_ZBG"  # the ZABAGED feature id; the provider upper-cases attribute names before it writes them
)
ZABAGED_CATEGORISED_WOOD = "Lesní_půda_se_stromy_kategorizovaná__plocha_"
_TREE_ROW_CODES = frozenset({"S", "Z"})  # TYPVEG_K: S = a tree row, Z = a hedge
_WATER_AREA_CODES = {"2": "pond", "3": "lake"}  # TYP_VP_K: the code decides; the text below is the fallback
_WATER_BODY_WORDS = (
    ("sedimentační nádrž", "water"),  # a settling basin is water, not a reservoir
    ("jezero", "lake"),
    ("rybník", "pond"),
    ("nádrž", "reservoir"),
    ("přehrad", "reservoir"),
)
# VYSKA_K's class, to the middle of its range; class 1 ("do 2,5 m") is observed in the data, so 2 m stands
ZABAGED_HEIGHT_M = {"1": 2.0, "2": 5.0, "3": 14.0, "4": 24.0}
ZABAGED_LEAF_TYPES = {"L": "broadleaved", "J": "needleleaved", "S": "mixed"}  # DRUH_K (OSM values, T-152)


@dataclass(frozen=True)
class ZabagedRule:
    """One row of the ZABAGED table (T-154): the WFS type a feature came from, the subclass it classifies as,
    and the attributes the row reads. `condition` narrows a type to the rows the table names."""

    kind: SourceKind
    zabaged_type: str
    subclass: Callable[[Mapping[str, Attribute]], str]
    reads: frozenset[str] = frozenset({ZABAGED_TYPE})
    condition: Callable[[Mapping[str, Attribute]], bool] = lambda attributes: True

    def __post_init__(self) -> None:
        if ZABAGED_TYPE not in self.reads:
            raise ValueError(f"a ZABAGED rule reads '{ZABAGED_TYPE}', so it must be in its reads")

    def matches(self, feature: ContextFeature) -> bool:
        return feature.attributes.get(ZABAGED_TYPE) == self.zabaged_type and self.condition(
            feature.attributes
        )


def _water_area_subclass(tags: Mapping[str, Attribute]) -> str:
    code = str(tags.get("TYP_VP_K", "")).strip()
    if code in _WATER_AREA_CODES:
        return _WATER_AREA_CODES[code]
    text = str(tags.get("TYP_VP_P", "")).casefold()
    for word, subclass in _WATER_BODY_WORDS:
        if word in text:
            return subclass
    return "water"


def _tree_row_condition(tags: Mapping[str, Attribute]) -> bool:
    return str(tags.get("TYPVEG_K", "")).strip() in _TREE_ROW_CODES


# The ZABAGED classification table (T-154, ČÚZK ZABAGED, CC BY 4.0). Each row names its kind.
ZABAGED_RULES: tuple[ZabagedRule, ...] = (
    ZabagedRule(SourceKind.VEGETATION, "Lesní_půda_se_stromy", _fixed("wood")),
    ZabagedRule(
        SourceKind.VEGETATION,
        ZABAGED_CATEGORISED_WOOD,
        _fixed("wood"),
        reads=frozenset({ZABAGED_TYPE, "VYSKA_K", "DRUH_K"}),
    ),
    ZabagedRule(SourceKind.VEGETATION, "Lesní_půda_s_křovinatým_porostem", _fixed("scrub")),
    ZabagedRule(SourceKind.VEGETATION, "Významný_nebo_osamělý_strom__lesík", _fixed("tree")),
    ZabagedRule(
        SourceKind.VEGETATION,
        "Liniová_vegetace",
        _fixed("tree_row"),
        reads=frozenset({ZABAGED_TYPE, "TYPVEG_K"}),
        condition=_tree_row_condition,
    ),
    ZabagedRule(
        SourceKind.WATER,
        "Vodní_plocha",
        _water_area_subclass,
        reads=frozenset({ZABAGED_TYPE, "TYP_VP_K", "TYP_VP_P"}),
    ),
    ZabagedRule(SourceKind.WATER, "Vodní_tok", _fixed("stream")),
)


def zabaged_attributes(zabaged_type: str, attributes: Mapping[str, Attribute]) -> dict[str, Attribute]:
    """The attributes the table derives from a ZABAGED feature's own (T-154): for a categorised wood, `height`
    from VYSKA_K's class and `leaf_type` from DRUH_K. Nothing else is derived."""
    if zabaged_type != ZABAGED_CATEGORISED_WOOD:
        return {}
    derived: dict[str, Attribute] = {}
    height = ZABAGED_HEIGHT_M.get(str(attributes.get("VYSKA_K", "")).strip())
    if height is not None:
        derived["height"] = height
    leaf_type = ZABAGED_LEAF_TYPES.get(str(attributes.get("DRUH_K", "")).strip())
    if leaf_type is not None:
        derived["leaf_type"] = leaf_type
    return derived


def classify(kind: SourceKind, feature: ContextFeature, scheme: str) -> str | None:
    """The feature's subclass when it belongs to `kind` under `scheme`, else None (the feature is skipped).

    Scheme "none" keeps every feature with subclass "". Scheme "osm" applies `OSM_RULES` in order to the
    feature's tags, and scheme "zabaged" applies `ZABAGED_RULES` to its WFS type; only the rules of `kind`
    count."""
    if scheme == NO_SCHEME:
        return "" if kind in CONTEXT_KINDS else None
    if scheme == OSM_SCHEME:
        rules: tuple = OSM_RULES
    elif scheme == ZABAGED_SCHEME:
        rules = ZABAGED_RULES
    else:
        raise ValueError(f"unknown attribute scheme '{scheme}' (one of: {', '.join(ATTRIBUTE_SCHEMES)})")
    for rule in rules:
        if rule.kind is kind and rule.matches(feature):
            return rule.subclass(feature.attributes)
    return None


def clean_attributes(raw: Mapping[str, object]) -> tuple[dict[str, Attribute], int]:
    """The attributes a feature keeps, and how many of the raw ones were dropped.

    A value that is null is dropped silently. Nested values, non-finite numbers, names over 64 characters
    and every attribute past the first 32 are dropped and counted. Text is cut to 256 characters."""
    kept: dict[str, Attribute] = {}
    dropped = 0
    for name, value in raw.items():
        if value is None:
            continue
        if not isinstance(name, str) or not name or len(name) > MAX_ATTRIBUTE_NAME_LEN:
            dropped += 1
            continue
        if len(kept) >= MAX_ATTRIBUTES:
            dropped += 1
            continue
        if isinstance(value, bool):
            kept[name] = value
        elif isinstance(value, int):
            kept[name] = value
        elif isinstance(value, float):
            if math.isfinite(value):
                kept[name] = value
            else:
                dropped += 1
        elif isinstance(value, str):
            kept[name] = value[:MAX_ATTRIBUTE_TEXT]
        else:
            dropped += 1
    return kept, dropped


def feature_hash(feature: ContextFeature) -> str:
    """SHA-256 of the geometry type, the coordinates rounded to 1 mm, the part and polygon offsets, the
    subclass and the attributes in sorted order (T-150: the `content_hash` that T-156 compares)."""
    digest = hashlib.sha256()

    def field(data: bytes) -> None:
        digest.update(len(data).to_bytes(8, "little"))
        digest.update(data)

    field(feature.geometry.value.encode("utf-8"))
    field(np.rint(feature.coords * HASH_MM).astype("<i8").tobytes())
    field(feature.parts.astype("<i4").tobytes())
    field(feature.polygons.astype("<i4").tobytes())
    field(feature.subclass.encode("utf-8"))
    attributes = sorted(feature.attributes.items(), key=lambda item: item[0])
    field(json.dumps(attributes, ensure_ascii=True, sort_keys=True, allow_nan=False).encode("ascii"))
    return digest.hexdigest()


def check_totals(features: int, vertices: int) -> None:
    """Refuse a source whose feature or vertex total is over its limit; the message names the limit. The
    limits are read when the function runs, so a test can lower them."""
    if features > MAX_FEATURES:
        raise ValueError(
            f"the source has {features} features, more than the limit MAX_FEATURES = {MAX_FEATURES}"
        )
    if vertices > MAX_VERTICES:
        raise ValueError(
            f"the source has {vertices} vertices, more than the limit MAX_VERTICES = {MAX_VERTICES}"
        )


def check_feature_vertices(count: int) -> None:
    """Refuse a feature with more vertices than `MAX_FEATURE_VERTICES`, naming the limit."""
    if count > MAX_FEATURE_VERTICES:
        raise ValueError(
            f"a feature has {count} vertices, more than the limit MAX_FEATURE_VERTICES = "
            f"{MAX_FEATURE_VERTICES}"
        )


def check_limits(features: Sequence[ContextFeature]) -> None:
    """Refuse a source over the limits; each message names the limit it breaks."""
    check_totals(len(features), 0)
    vertices = 0
    for feature in features:
        check_feature_vertices(feature.vertex_count)
        vertices += feature.vertex_count
    check_totals(0, vertices)
