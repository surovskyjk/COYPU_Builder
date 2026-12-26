"""Context-data sources: import settings, clip regions, source records and GUID reconciliation (ADR 0009).

Pure: numbers, strings and `EntityId`s only. Reading files, resolving coordinate systems and clipping live in
`io/sources`. A `SourceDataset` is the provenance record of one import (what came from where, under which
settings and licence); its `ObjectRecord`s tie every imported object's own source key to a GUID that survives
re-import. GUIDs are never derived from keys.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum

from coypu_kernel.ids import EntityId, new_id
from coypu_kernel.messages import keyed
from coypu_model.message_keys import MESSAGES as MODEL_MESSAGES
from coypu_model.vegetation import NEAR_BAND_M, TREE_SPACING_M


def _new_entity_id() -> EntityId:
    return new_id().hex


COORDINATE_ORDERS = ("auto", "EN", "NE")
MAX_CORRIDOR_BUFFER_M = 5000.0
MAX_ATTRIBUTE_NAME_LEN = (
    64  # the longest attribute name a source may name (buildings, `coypu_model/context.py`)
)
MAX_NEAR_BAND_M = 1000.0  # vegetation (T-152): the band near the track, 0 to this
TREE_SPACING_RANGE_M = (3.0, 30.0)  # vegetation (T-152): the spacing of the trees in a woodland


class SourceKind(StrEnum):
    TERRAIN = "terrain"
    IMAGERY = "imagery"
    BUILDINGS = "buildings"
    VEGETATION = "vegetation"
    WATER = "water"
    BASEMAP = "basemap"  # drawn lines, points and texts of a DXF drawing, shown in the 3D and plan views
    MODELS = "models"  # T-226: the products of another party's IFC model, each keyed by its GlobalId
    POINTCLOUD = "pointcloud"  # T-314: a scan's points, drawn from this computer's cache of display tiles
    REALITY_MESH = "reality_mesh"  # T-319: a photogrammetric mesh, drawn from the same kind of cache


BASEMAP_HEIGHT_MODES = ("file", "drape", "flat")  # T-183: where a base map's vertices sit (ImportSettings)
MAX_ARC_TOLERANCE_M = 1.0  # the largest chord tolerance an arc may be flattened to (T-183)
MIN_ARC_TOLERANCE_M = 0.001  # and the smallest (T-183)
MAX_HIDDEN_LAYERS = 10_000  # the most layers a base map's settings may hide (T-183)
MAX_DRAWING_UNIT_M = 1000.0  # the largest metres per drawing unit an override may give (T-183)
MAX_PLACEMENT_SCALE = 1000.0  # T-283: the largest scale of a drawing's move, and 1 over its smallest
MAX_INSERTION_M = 1e8  # T-226: the largest coordinate an insertion point may hold (ANCHOR_MAX_M below)
MAX_INSERTION_ROTATION_DEG = 360.0
UP_AXES = ("Y", "Z")  # T-319


def check_placement(placement: object) -> None:
    """Refuse a drawing's move that is not four finite numbers with a scale from 1/MAX_PLACEMENT_SCALE to
    MAX_PLACEMENT_SCALE (T-283)."""
    if placement is None:
        return
    values = tuple(placement) if isinstance(placement, (tuple, list)) else ()
    usable = len(values) == 4 and all(
        isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
        for value in values
    )
    if not usable or not 1.0 / MAX_PLACEMENT_SCALE <= math.hypot(values[0], values[1]) <= MAX_PLACEMENT_SCALE:
        raise keyed(MODEL_MESSAGES, "import.placement", limit=MAX_PLACEMENT_SCALE)


def check_insertion(point: object, rotation_deg: object) -> None:
    """Refuse an insertion point that is not three finite numbers within MAX_INSERTION_M, or a rotation that
    is not a finite angle within ±MAX_INSERTION_ROTATION_DEG (T-226)."""
    if point is not None:
        values = tuple(point) if isinstance(point, (tuple, list)) else ()
        usable = len(values) == 3 and all(
            isinstance(value, (int, float))
            and not isinstance(value, bool)
            and math.isfinite(value)
            and abs(value) <= MAX_INSERTION_M
            for value in values
        )
        if not usable:
            raise keyed(MODEL_MESSAGES, "import.insertion_point", limit=MAX_INSERTION_M)
    rotation = rotation_deg
    if (
        isinstance(rotation, bool)
        or not isinstance(rotation, (int, float))
        or not math.isfinite(rotation)
        or abs(rotation) > MAX_INSERTION_ROTATION_DEG
    ):
        raise keyed(MODEL_MESSAGES, "import.insertion_rotation")


@dataclass(frozen=True)
class CorridorClip:
    """Keep what lies within `buffer_m` of the alignments' plan centrelines (the corridor envelope)."""

    buffer_m: float
    alignment_ids: tuple[EntityId, ...] = ()  # empty = every alignment in the project
    station_from: float | None = None  # only with exactly one alignment
    station_to: float | None = None

    def __post_init__(self) -> None:
        if not (math.isfinite(self.buffer_m) and 0.0 < self.buffer_m <= MAX_CORRIDOR_BUFFER_M):
            raise ValueError(
                f"buffer_m must be > 0 and at most {MAX_CORRIDOR_BUFFER_M:g} m, got {self.buffer_m}"
            )
        for name in ("station_from", "station_to"):
            value = getattr(self, name)
            if value is not None and not math.isfinite(value):
                raise ValueError(f"{name} must be finite, got {value}")
        ranged = self.station_from is not None or self.station_to is not None
        if ranged and len(self.alignment_ids) > 1:
            raise ValueError("a station range is only valid with exactly one alignment")


@dataclass(frozen=True)
class BBoxClip:
    """An axis-aligned box in the project CRS."""

    min_e: float
    min_n: float
    max_e: float
    max_n: float

    def __post_init__(self) -> None:
        if not all(math.isfinite(v) for v in (self.min_e, self.min_n, self.max_e, self.max_n)):
            raise ValueError("clip box bounds must be finite")
        if not (self.min_e < self.max_e and self.min_n < self.max_n):
            raise ValueError(
                f"empty clip box: ({self.min_e}, {self.min_n}) to ({self.max_e}, {self.max_n}) must have "
                "min < max on both axes"
            )


ClipRegion = CorridorClip | BBoxClip


@dataclass(frozen=True)
class ImportSettings:
    horizontal_crs: str | None = None  # EPSG code, WKT or PROJ; None = the source's declared CRS
    vertical_crs: str | None = None  # e.g. "EPSG:5705"; recorded only, heights are not transformed in Phase 1
    coordinate_order: str = "auto"  # "auto" | "EN" | "NE", as coypu_io_landxml/dialects.py
    linear_unit_m: float = 1.0  # source unit in metres
    clip: ClipRegion | None = None
    point_classes: tuple[int, ...] | None = None  # point-cloud classification codes to keep; None = all
    display_resolution_m: float | None = None
    nodata: float | None = None
    # A surface model (vegetation and buildings included), not bare ground: display terrain only. Earthworks
    # sample bare-ground surfaces (F57). A provider declares it for its data (`surface_model` on the class).
    surface_model: bool = False
    # GeoPackage only (T-150): the feature tables to read; None reads every one.
    layers: tuple[str, ...] | None = None
    # Buildings (T-151): the attribute that holds a building's height or its storeys. None = the names of
    # `coypu_model/buildings.py` are tried in order.
    height_attribute: str | None = None
    floors_attribute: str | None = None
    # Vegetation (T-152): the band of the track where woodland becomes trees, and the tree spacing in it.
    near_band_m: float = NEAR_BAND_M
    tree_spacing_m: float = TREE_SPACING_M
    # DXF (T-183): the metres per drawing unit when the file's $INSUNITS is to be overridden; None = the
    # file's.
    drawing_unit_m: float | None = None
    # DXF base map (T-183): where its vertices sit, "file" | "drape" | "flat". None = the default rule: drape
    # when the project has terrain and no vertex of the file has a height, else file. `flat_height_m` is the
    # height at "flat". `label_attribute` names the block attribute whose value labels a block's point.
    # `layers` limits the layers read, and `height_attribute` gives a survey block's height, as for others.
    height_mode: str | None = None
    flat_height_m: float = 0.0
    label_attribute: str | None = None
    # DXF (T-183): the chord tolerance, in metres, to which arcs, circles, ellipses and splines are flattened.
    arc_tolerance_m: float = 0.05
    # DXF base map (T-183): the layers the user hides. source.update changes it, so the change is a command.
    hidden_layers: tuple[str, ...] = ()
    # IFC models (T-226): where a model with no map conversion is placed. Its origin goes to the insertion
    # point (E, N, H in the import's CRS), after a turn of `insertion_rotation_deg` counter-clockwise seen
    # from above about the vertical axis through the origin. A model with a map conversion ignores both.
    insertion_point: tuple[float, float, float] | None = None
    insertion_rotation_deg: float = 0.0
    # Imagery (T-259): how opaque the source is drawn, 0 to 1; None = the default (an overlay such as the
    # cadastral map 0.8, other imagery 1). source.update changes it, so the change is a command; the server
    # checks the range where it is set, and a stored value out of range is clamped where it is drawn.
    opacity: float | None = None
    # DXF (T-283): the drawing's move after the CRS transform, (a, b, e0, n0): E' = a E - b N + e0 and
    # N' = b E + a N + n0, a shift, a turn and one scale. None = where its coordinates put it.
    placement: tuple[float, float, float, float] | None = None
    # A photogrammetric mesh (T-319): which axis of the file points up, "Y" or "Z". None = the format's own,
    # Y for .glb and Z for .obj. It takes the insertion point and rotation too, when nothing says its place.
    up_axis: str | None = None

    def __post_init__(self) -> None:
        check_insertion(self.insertion_point, self.insertion_rotation_deg)
        check_placement(self.placement)
        if self.up_axis not in (None, *UP_AXES):
            raise keyed(MODEL_MESSAGES, "import.up_axis", axis=str(self.up_axis)[:20])
        names = self.hidden_layers
        if len(names) > MAX_HIDDEN_LAYERS or len(set(names)) != len(names):
            raise ValueError(f"hidden_layers must be unique names, at most {MAX_HIDDEN_LAYERS}")
        if not all(isinstance(name, str) and 0 < len(name) <= MAX_ATTRIBUTE_NAME_LEN for name in names):
            raise ValueError(f"each hidden layer must be a name of 1 to {MAX_ATTRIBUTE_NAME_LEN} characters")
        if self.coordinate_order not in COORDINATE_ORDERS:
            raise ValueError(
                f"coordinate_order must be one of {COORDINATE_ORDERS}, got '{self.coordinate_order}'"
            )
        if self.height_mode is not None and self.height_mode not in BASEMAP_HEIGHT_MODES:
            raise ValueError(
                f"height_mode must be one of {BASEMAP_HEIGHT_MODES} or none, got '{self.height_mode}'"
            )
        if not math.isfinite(self.flat_height_m):
            raise ValueError(f"flat_height_m must be finite, got {self.flat_height_m}")
        tolerance = self.arc_tolerance_m
        if not (math.isfinite(tolerance) and MIN_ARC_TOLERANCE_M <= tolerance <= MAX_ARC_TOLERANCE_M):
            raise ValueError(
                f"arc_tolerance_m must be between {MIN_ARC_TOLERANCE_M:g} and {MAX_ARC_TOLERANCE_M:g} m, "
                f"got {self.arc_tolerance_m}"
            )
        unit = self.drawing_unit_m
        if unit is not None and not (math.isfinite(unit) and 0.0 < unit <= MAX_DRAWING_UNIT_M):
            raise ValueError(f"drawing_unit_m must be > 0 and at most {MAX_DRAWING_UNIT_M:g}, got {unit}")
        if self.label_attribute is not None and (
            not isinstance(self.label_attribute, str)
            or not self.label_attribute.strip()
            or len(self.label_attribute) > MAX_ATTRIBUTE_NAME_LEN
        ):
            raise ValueError(
                f"label_attribute must name one attribute: a non-empty string of at most "
                f"{MAX_ATTRIBUTE_NAME_LEN} characters, got {self.label_attribute!r}"
            )
        if not (math.isfinite(self.near_band_m) and 0.0 <= self.near_band_m <= MAX_NEAR_BAND_M):
            raise ValueError(
                f"near_band_m must be between 0 and {MAX_NEAR_BAND_M:g} m, got {self.near_band_m}"
            )
        low, high = TREE_SPACING_RANGE_M
        if not (math.isfinite(self.tree_spacing_m) and low <= self.tree_spacing_m <= high):
            raise ValueError(
                f"tree_spacing_m must be between {low:g} and {high:g} m, got {self.tree_spacing_m}"
            )
        for name in ("height_attribute", "floors_attribute"):
            value = getattr(self, name)
            if value is None:
                continue
            if not isinstance(value, str) or not value.strip() or len(value) > MAX_ATTRIBUTE_NAME_LEN:
                raise ValueError(
                    f"{name} must name one attribute: a non-empty string of at most "
                    f"{MAX_ATTRIBUTE_NAME_LEN} characters, got {value!r}"
                )
        if self.layers is not None:
            if not self.layers or any(not isinstance(name, str) or not name for name in self.layers):
                raise ValueError("layers must name at least one layer, each one a non-empty string")
            if len(set(self.layers)) != len(self.layers):
                raise ValueError("layers names a layer twice")
        if not (math.isfinite(self.linear_unit_m) and self.linear_unit_m > 0.0):
            raise ValueError(f"linear_unit_m must be finite and > 0, got {self.linear_unit_m}")
        resolution = self.display_resolution_m
        if resolution is not None and not (math.isfinite(resolution) and resolution > 0.0):
            raise ValueError(f"display_resolution_m must be finite and > 0, got {resolution}")
        if self.nodata is not None and not math.isfinite(self.nodata):
            # NaN and inf cannot ride the JSON wire and a NaN would break "settings exactly as confirmed"
            # (NaN != NaN); a reader that meets a NaN nodata marker in a raster handles it natively.
            raise ValueError(f"nodata must be finite, got {self.nodata}")


@dataclass(frozen=True)
class FileOrigin:
    paths: tuple[str, ...]  # absolute
    sha256: tuple[str, ...]


@dataclass(frozen=True)
class ProviderOrigin:
    provider_id: str
    query: str  # canonical JSON of the request
    sha256: tuple[str, ...] = ()  # of every file the provider fetched, in the order they were read


@dataclass(frozen=True)
class ObjectRecord:
    key: str  # the object's own source key
    id: EntityId
    content_hash: str


@dataclass(frozen=True)
class SourceDataset:
    id: EntityId
    kind: SourceKind
    name: str
    format_id: str
    origin: FileOrigin | ProviderOrigin
    settings: ImportSettings  # exactly as confirmed (a raster nodata is recorded as cast, F51)
    declared_crs: str | None  # what the source itself said
    effective_crs: str  # what was used
    transformation: str  # pyproj's description, or "none" for an identical CRS
    transformation_accuracy_m: float | None
    licence: str
    attribution: str
    imported_at: str  # ISO 8601 UTC
    tool_version: str
    objects: tuple[ObjectRecord, ...]


MAX_REPORTED_CHANGES = 2_000  # per list of a change report; the counts stay exact (T-156)
Anchor = tuple[float, float, float]  # E, N, H in the project CRS: where an object is shown (T-156)
ANCHOR_MAX_M = 1e8  # the largest coordinate an anchor may hold: a float32 wire value stays finite (T-156 A2)


def anchor_or_none(east: float, north: float, height: float) -> Anchor | None:
    """The anchor of an object, or None when its place is not one a project file keeps: each of the three
    numbers must be finite and within ANCHOR_MAX_M, since a report holding any other anchor is refused on open
    (T-156 A2 round 5). The import makes it, and the writer applies it to what it writes (round 6), so the
    object is kept, with no anchor."""
    values = (east, north, height)
    if all(math.isfinite(value) and abs(value) <= ANCHOR_MAX_M for value in values):
        return values
    return None


@dataclass(frozen=True)
class Reconciliation:
    added: tuple[str, ...]
    changed: tuple[str, ...]
    unchanged: tuple[str, ...]
    removed: tuple[str, ...]
    objects: tuple[ObjectRecord, ...]  # the new list: matched keys keep their GUID


@dataclass(frozen=True)
class ChangedObject:
    key: str
    id: EntityId
    subclass: str | None  # None when the object's previous payload is not held (a removed object on open)
    anchor: Anchor | None  # None when not known


@dataclass(frozen=True)
class ChangeReport:
    """What a re-import, or an open that read a source differently, changed (T-156, ADR 0009 decision 4).

    Each list holds at most MAX_REPORTED_CHANGES entries, and `truncated` says that one was cut; the counts
    are exact. `orphaned_overrides` are the user's overrides whose object is gone (at most the limit listed,
    `orphaned_count` exact): they are dropped."""

    added: tuple[ChangedObject, ...]
    changed: tuple[ChangedObject, ...]
    removed: tuple[ChangedObject, ...]  # with the previous import's subclass and anchor
    added_count: int
    changed_count: int
    removed_count: int
    unchanged_count: int
    orphaned_count: int
    orphaned_overrides: tuple[EntityId, ...]
    truncated: bool


def change_report(
    reconciliation: Reconciliation,
    previous: Sequence[ObjectRecord],
    details: Mapping[str, tuple[str | None, Anchor | None]],
    overrides: Iterable[EntityId] = (),
) -> ChangeReport:
    """The change report of a reconciliation.

    `details` maps each added, changed and removed key to its `(subclass, anchor)`; a key it does not
    name gets `(None, None)`. A removed key takes its GUID from `previous`. An override is orphaned when
    its object is not in the new object list."""
    current = {record.key: record for record in reconciliation.objects}
    earlier = {record.key: record for record in previous}
    current_ids = {record.id for record in reconciliation.objects}

    def described(key: str, record: ObjectRecord) -> ChangedObject:
        subclass, anchor = details.get(key, (None, None))
        return ChangedObject(key, record.id, subclass, anchor)

    # Only the listed entries are described: the counts come from the whole lists, which are not copied.
    added = [described(key, current[key]) for key in reconciliation.added[:MAX_REPORTED_CHANGES]]
    changed = [described(key, current[key]) for key in reconciliation.changed[:MAX_REPORTED_CHANGES]]
    removed = [described(key, earlier[key]) for key in reconciliation.removed[:MAX_REPORTED_CHANGES]]
    orphaned = [identifier for identifier in dict.fromkeys(overrides) if identifier not in current_ids]
    longest = max(
        len(reconciliation.added),
        len(reconciliation.changed),
        len(reconciliation.removed),
        len(orphaned),
    )
    return ChangeReport(
        added=tuple(added),
        changed=tuple(changed),
        removed=tuple(removed),
        added_count=len(reconciliation.added),
        changed_count=len(reconciliation.changed),
        removed_count=len(reconciliation.removed),
        unchanged_count=len(reconciliation.unchanged),
        orphaned_count=len(orphaned),
        orphaned_overrides=tuple(orphaned[:MAX_REPORTED_CHANGES]),
        truncated=longest > MAX_REPORTED_CHANGES,
    )


def reconcile(
    previous: Sequence[ObjectRecord],
    current: Mapping[str, str],
    make_id: Callable[[], EntityId] = _new_entity_id,
    key_id: Callable[[str], EntityId] | None = None,
) -> Reconciliation:
    """Match a re-import to the previous import on the objects' own keys.

    `current` maps key -> content hash. A matched key keeps its GUID whether or not its hash changed; an
    unmatched current key gets a fresh GUID from `make_id`, or from `key_id(key)` when it is given (T-226: an
    IFC product's id follows its GlobalId); a previous key absent from `current` is removed.
    `objects` follows the order of `current`.
    """
    known: dict[str, ObjectRecord] = {}
    for record in previous:
        if record.key in known:
            raise ValueError(f"duplicate object key '{record.key}' in the previous import")
        known[record.key] = record

    added: list[str] = []
    changed: list[str] = []
    unchanged: list[str] = []
    objects: list[ObjectRecord] = []
    for key, content_hash in current.items():
        match = known.get(key)
        if match is None:
            added.append(key)
            objects.append(ObjectRecord(key, make_id() if key_id is None else key_id(key), content_hash))
            continue
        (unchanged if match.content_hash == content_hash else changed).append(key)
        objects.append(ObjectRecord(key, match.id, content_hash))
    removed = tuple(key for key in known if key not in current)
    return Reconciliation(tuple(added), tuple(changed), tuple(unchanged), removed, tuple(objects))
