"""Per-connection server state: one `Session` per WebSocket, at most one open project (ADR 0003)."""

from __future__ import annotations

import asyncio
import itertools
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Mapping
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Any

from coypu_design.alignment.alignment_design import AlignmentDesign, ChainageBreak
from coypu_design.alignment.parallel import DerivedTrack
from coypu_document import coypub, migrations
from coypu_document.coypub import StageRecord, StoredReading, VariantRecord, WbsRecord
from coypu_document.definitions import DefinitionRecord
from coypu_document.design_codec import Continues, Generated, RegionRecord, design_key
from coypu_document.design_tables import DesignRow
from coypu_document.engine_sources import KeptSourceText, StoredEngineSources
from coypu_document.file_stamp import FileStamp
from coypu_document.links import SourceInfo
from coypu_document.lock import HeldLock, LockHolder
from coypu_document.recovery import SessionNote
from coypu_document.store import ProjectStore, StoredFile
from coypu_document.working_copy import WorkingCopy
from coypu_io_coypu.engine_job import EngineResult
from coypu_io_gis.imagery.mesh_tiles import ImageryTile
from coypu_io_mesh.terrain_tiles import TerrainTile
from coypu_kernel.cancel import CancelToken
from coypu_kernel.crs import BasePoint, ProjectCRS
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.ids import EntityId
from coypu_kernel.messages import Sentence
from coypu_kernel.terrain_surface import TerrainStack
from coypu_kinematics.run import KinematicsRun, Stop
from coypu_kinematics.trainset_def import Trainset
from coypu_kinematics.vehicle import CoypuVehicleRows
from coypu_model.context import ObjectOverride
from coypu_model.context_models import CONTEXT_OBJECT_KINDS
from coypu_model.review import ReviewTopic
from coypu_model.sources import ChangeReport, SourceDataset, SourceKind
from coypu_server.design_cache import EvaluationCache
from coypu_server.drawing_cache import DrawingCache
from coypu_server.idle_checkpoint import IdleCheckpoint
from coypu_server.junction_cache import JunctionCache
from coypu_server.placement_cache import PlacementCache
from coypu_server.reference_files import FileState
from coypu_server.section_memo import SectionMemo
from coypu_server.track_mesh_cache import TrackMeshCache

if TYPE_CHECKING:
    from websockets.asyncio.server import ServerConnection

TILE_CACHE_SIZE = 512
IMAGERY_TILE_CACHE_SIZE = 64
CONTEXT_TILE_CACHE_SIZE = 64
CONTEXT_CACHE_BYTES = 256 * 1024 * 1024  # the draped tiles of one project, by their arrays' size (T-150)
MAX_EXECUTING = 4  # coroutine requests of one connection that do their blocking work at once
MAX_NETWORK = 4  # compositions of one connection that wait for a streamed imagery service at once (F50)
# Track-mesh bakes of one session at once (T-196). They pass through `gate` too, so they never hold more of it
# than this: the other slots stay free for a ghost's preview. One bake thread also leaves the event loop the
# GIL more often than several, so a small read is answered while chunks bake.
MAX_BAKES = 1
_REVISIONS = itertools.count(1)  # process-wide, so a revision is never reused across projects
_GENERATIONS = itertools.count(1)  # process-wide: a source entry's generation is never reused (T-150, F9)


def next_generation() -> int:
    """A generation no source entry has had before in this process. Every new entry takes one, so a cache
    fingerprint keyed by it never matches a replaced entry, whatever the garbage collector does with ids."""
    return next(_GENERATIONS)


@dataclass
class AlignmentEntry:
    alignment: Alignment
    warnings: tuple[str, ...] = ()
    profile_idealised: bool = False  # the import marked the vertical profile as idealised (T-137)
    # A new entry takes a new generation: a cache keyed on the alignments (the vegetation mesh) follows them.
    generation: int = field(default_factory=next_generation)
    ifc_global_id: str | None = None  # the GlobalId of the IfcAlignment it was imported from (T-223 B)
    chainage_breaks: tuple[ChainageBreak, ...] = ()  # the station equations of its file (T-309)


@dataclass(frozen=True)
class DesignEntry:
    """An alignment design as the session serves it (T-173, ADR 0015): the decoded view of its design row
    (T-167, ADR 0014 §5), which stays the one record of it. The design and its derivation report come from the
    row's `data`, and its source alignment from the row's `provenance`. `key` is the design's
    content key (`design_key`), computed from the decoded row: its evaluation is cached under it
    (`design_cache`), and a run attached to the design records it. `derived` is the record of a derived
    parallel track (T-178): its reference's lineage, its side and its spacing rule. `section_regions` are
    the sections assigned to it (T-179), each naming its section by the SHA-256 of a `definition` row.
    `line_speed_kmh` is the design's line speed (T-190), or None. `category` is its track category, or None,
    and `station_ranges` its ranges that lie in a station (T-285)."""

    row: DesignRow
    design: AlignmentDesign
    source_alignment_id: str | None
    derivation: dict[str, Any] | None
    status: str
    key: str
    derived: DerivedTrack | None = None
    section_regions: tuple[RegionRecord, ...] = ()
    # A junction's generated leg, and a design that continues from a leg's end (T-187)
    generated: Generated | None = None
    continues: Continues | None = None
    line_speed_kmh: float | None = None
    category: str | None = None
    station_ranges: tuple[tuple[float, float], ...] = ()

    @property
    def variant_id(self) -> str:
        return self.row.variant_id

    @property
    def lineage(self) -> str:
        return self.row.lineage


@dataclass
class RunEntry:
    run: KinematicsRun
    source: str  # "coypu" | "csv"
    alignment_id: EntityId | None = None  # an alignment, or a design (T-173)
    trainset_id: EntityId | None = None
    attached_key: str | None = (
        None  # the design's content key when the run was attached; None for an alignment
    )


@dataclass
class EngineSources:
    """COYPU's own inputs that the imports read, kept for `kinematics.compute` (T-170 B2): the alignments'
    source texts, the raw rows of each COYPU vehicle by the trainset made for it, the settings of the last
    imported `.coypu` archive, and its stop rows in km with the stops they became. `unkept` names why an
    imported alignment's text is not kept. `vehicle_indices` gives each archive trainset its vehicle's index
    in the archive, `scenarios` the cells of each archive's scenario matrix by the alignment it made, as
    plain dicts, and `run_identities` the tier and the stopping pattern of each run an archive saved (T-255).

    They are the document's (T-170 B2c): the import that keeps them records the `engine_sources` row, so they
    are saved, read back on open, and undone with their import (`stored` and `from_stored`). `damage` is the
    reason a file's record could not be read; nothing is kept then."""

    texts: dict[str, KeptSourceText] = field(default_factory=dict)
    unkept: dict[str, str] = field(default_factory=dict)
    vehicle_rows: dict[str, CoypuVehicleRows] = field(default_factory=dict)
    settings: dict[str, Any] | None = None
    stop_rows: tuple[tuple[Any, ...], ...] | None = None
    stops: tuple[Stop, ...] | None = None  # the project stops `stop_rows` became when they were imported
    damage: str | None = None
    vehicle_indices: dict[str, int] = field(default_factory=dict)
    scenarios: dict[str, tuple[Mapping[str, Any], ...]] = field(default_factory=dict)
    run_identities: dict[str, tuple[str | None, str | None]] = field(default_factory=dict)

    def stored(self) -> StoredEngineSources | None:
        """The record the project file holds; None when nothing is kept, so no row is written."""
        record = StoredEngineSources(
            texts=dict(self.texts),
            unkept=dict(self.unkept),
            vehicle_rows=dict(self.vehicle_rows),
            settings=self.settings,
            stop_rows=self.stop_rows,
            stops=self.stops,
            vehicle_indices=dict(self.vehicle_indices),
            scenarios=dict(self.scenarios),
            run_identities=dict(self.run_identities),
        )
        return None if record.is_empty else record

    @classmethod
    def from_stored(cls, record: StoredEngineSources | None) -> EngineSources:
        if record is None:
            return cls()
        return cls(
            texts=dict(record.texts),
            unkept=dict(record.unkept),
            vehicle_rows=dict(record.vehicle_rows),
            settings=None if record.settings is None else dict(record.settings),
            stop_rows=record.stop_rows,
            stops=record.stops,
            damage=record.damage,
            vehicle_indices=dict(record.vehicle_indices),
            scenarios=dict(record.scenarios),
            run_identities=dict(record.run_identities),
        )


RunIdentity = tuple[str | None, int, str, str]
"""A computed run's identity on its alignment (T-255): its trainset, direction, tier and stopping pattern."""


@dataclass(frozen=True)
class ComputedSet:
    """One `kinematics.compute` of one alignment (T-170 B2): the engines' result, the revision the compute
    read, and per run its id and trainset. `key` is the hash of every input. Derived data, never journalled
    (ADR 0013 §4).

    `position` is the history position the compute read, `(history_cursor, cursor_revision)`, the pair that
    names a state of the document (T-166 B1). A run is identified by its alignment, trainset, direction, tier
    and stopping pattern (T-255): `combos` are the (trainset, direction, tier, pattern) a compute was for,
    `pattern` the one stopping pattern of its runs, and `shown` the indices of the runs that a later compute
    at the same position has not replaced, None for all of them (T-200)."""

    alignment_id: str
    key: str
    revision: int
    result: EngineResult
    run_ids: tuple[str, ...]
    trainset_ids: tuple[str | None, ...]
    settings_origin: str  # "defaults" or "archive"
    position: tuple[int, int] = (0, 0)
    combos: frozenset[RunIdentity] = frozenset()
    shown: tuple[int, ...] | None = None
    pattern: str = ""

    def indices(self) -> tuple[int, ...]:
        return tuple(range(len(self.run_ids))) if self.shown is None else self.shown

    def tier(self, index: int) -> str:
        """The tier of the run at `index`."""
        return self.result.run_tier(index)

    def combo(self, index: int) -> RunIdentity:
        """The trainset, the direction, the tier and the pattern of the run at `index`."""
        return (
            self.trainset_ids[index],
            int(self.result.runs[index].direction),
            self.tier(index),
            self.pattern,
        )

    def covered(self) -> frozenset[RunIdentity]:
        """The identities this compute answers for: those it was for, a vehicle that got no run for a tier
        included, and those of its runs."""
        return self.combos | {self.combo(index) for index in self.indices()}


def _rank(order: int, computed: ComputedSet, position: tuple[int, int]) -> tuple[bool, int, int]:
    """How a compute ranks at `position`: one made there first, then the newest revision it read, then the
    later one."""
    return computed.position == position, computed.revision, order


# The engine results the session keeps by their input hash, so an undo finds its result again
COMPUTED_RESULTS = 8
COMPUTED_SETS = 16  # the computes the session keeps, across history positions; the oldest go first


@dataclass
class ComputedRuns:
    """The computed runs and speeds of one project (T-170 B2, ADR 0013 §4 and §8). `results` holds the
    engines' results by the hash of their inputs, newest last, at most `COMPUTED_RESULTS`. `sets` holds the
    computes, oldest first, at most `COMPUTED_SETS`.

    A compute belongs to the history position it read (T-200). At a position, `run.list` and `run.get` serve,
    per alignment and run identity (trainset, direction, tier and pattern, T-255), the runs of the newest
    compute made there for them (none, when its vehicle got no run); where none was made there, those of the
    compute that read the newest revision, which are stale. `speeds.get` serves the alignment's compute by the
    same rule. So an undo or a redo serves again the runs computed at the position it reaches."""

    results: OrderedDict[str, EngineResult] = field(default_factory=OrderedDict)
    sets: list[ComputedSet] = field(default_factory=list)

    def cached(self, key: str) -> EngineResult | None:
        result = self.results.get(key)
        if result is not None:
            self.results.move_to_end(key)
        return result

    def keep(self, key: str, result: EngineResult) -> None:
        self.results[key] = result
        self.results.move_to_end(key)
        while len(self.results) > COMPUTED_RESULTS:
            self.results.popitem(last=False)

    def publish(self, computed: ComputedSet) -> bool:
        """Adds `computed`, unless a compute of its alignment at its position read a newer revision. Returns
        whether it did. It replaces the runs that the earlier computes at its position made for the identities
        it was for (T-200, T-255); an earlier compute left with no run goes. Computes at other
        positions are kept: an undo or a redo serves them again."""
        same = [
            held
            for held in self.sets
            if held.alignment_id == computed.alignment_id and held.position == computed.position
        ]
        if any(held.revision > computed.revision for held in same):
            return False
        kept: list[ComputedSet] = []
        for held in self.sets:
            if any(held is other for other in same):
                shown = tuple(index for index in held.indices() if held.combo(index) not in computed.combos)
                if held.indices() and not shown:
                    continue
                held = replace(held, shown=shown)
            kept.append(held)
        kept.append(computed)
        self.sets = kept[-COMPUTED_SETS:]
        return True

    def carry(self, before: tuple[int, int], after: tuple[int, int]) -> None:
        """The computes made at the position `before` belong to `after` too: a command that changes no input
        of the engines leaves their runs current (T-295). An undo finds the first ones again."""
        if before == after:
            return
        carried = [replace(held, position=after) for held in self.sets if held.position == before]
        self.sets = (self.sets + carried)[-COMPUTED_SETS:]

    @property
    def current(self) -> dict[str, ComputedSet]:
        """Per alignment, the compute that read the newest revision, at any position."""
        newest: dict[str, ComputedSet] = {}
        for computed in self.sets:
            held = newest.get(computed.alignment_id)
            if held is None or computed.revision >= held.revision:
                newest[computed.alignment_id] = computed
        return newest

    def current_at(self, alignment_id: str, position: tuple[int, int]) -> ComputedSet | None:
        """The compute whose speeds `speeds.get` serves for the alignment at `position`."""
        found = [
            (_rank(order, computed, position), computed)
            for order, computed in enumerate(self.sets)
            if computed.alignment_id == alignment_id
        ]
        return max(found, key=lambda pair: pair[0])[1] if found else None

    def runs_at(self, position: tuple[int, int]) -> list[tuple[ComputedSet, int]]:
        """The computed runs served at `position`, as (compute, index), in compute order."""
        chosen: dict[tuple[str, *RunIdentity], tuple[tuple[bool, int, int], int]] = {}
        for order, computed in enumerate(self.sets):
            rank = _rank(order, computed, position)
            for identity in computed.covered():
                combo = (computed.alignment_id, *identity)
                if combo not in chosen or rank > chosen[combo][0]:
                    chosen[combo] = (rank, order)
        return [
            (computed, index)
            for order, computed in enumerate(self.sets)
            for index in computed.indices()
            if chosen[(computed.alignment_id, *computed.combo(index))][1] == order
        ]

    def run(self, run_id: str, position: tuple[int, int]) -> tuple[ComputedSet, int] | None:
        """The compute that holds the run `run_id` served at `position`, and the run's index in it."""
        for computed, index in self.runs_at(position):
            if computed.run_ids[index] == run_id:
                return computed, index
        return None


@dataclass(frozen=True)
class SourceWarning:
    """A warning that names terrain sources (T-157): its text is rendered with the sources' current names, so
    a rename changes the text and rebuilds nothing."""

    template: str  # str.format text: {0}, {1}, ... stand for the names of source_ids, in order
    source_ids: tuple[str, ...]
    built_names: tuple[str, ...] = ()  # the names the sources had when the warning was made

    def render(self, names: Mapping[str, str]) -> str:
        """The text with each id's current name; an id missing from `names` keeps its build-time name."""
        values = tuple(
            names.get(source_id, self.built_names[index] if index < len(self.built_names) else source_id)
            for index, source_id in enumerate(self.source_ids)
        )
        return self.template.format(*values)


@dataclass
class SourceEntry:
    dataset: SourceDataset
    payloads: dict[EntityId, object]  # reader-specific, keyed by the object's GUID
    warnings: tuple[str, ...] = ()
    coverage: object | None = None  # shapely Polygon / MultiPolygon of the import clip; None = no clip
    resolution_m: float | None = None  # declared resolution of a terrain source (T-133); None = not measured
    # False when a project file opened without the source's files, or its re-read failed (T-145, A1 and A2)
    available: bool = True
    # The working copies of a file source: inputs, then companions (T-145, A2).
    files: tuple[StoredFile, ...] = ()
    # The warnings this session raised on open; `warnings` ends with them.
    raised_on_open: tuple[str, ...] = ()
    # False while the user hides the source: it is then out of every terrain and imagery result (T-157)
    shown: bool = True
    # The user's per-object decisions about this source's context objects, by object GUID (T-156)
    overrides: dict[EntityId, ObjectOverride] = field(default_factory=dict)
    # The last change report of this source: from its last re-import, or its last open that found changes
    changes: ChangeReport | None = None
    # A provider source: the newest response time of its recorded bodies, UTC, ISO 8601 (T-156 A2)
    fetched_at: str | None = None
    # Why the source is not available, in plain words; None while it is (T-156 A2)
    unavailable_reason: str | None = None
    # True when the open read a snapshot saved before its bodies were kept, from the cache: the project
    # is then unsaved, so the next save keeps the bodies (T-156 A2, fix round 2)
    legacy: bool = False
    # The fingerprint and products of the parse its payloads came from, kept in its row (T-181); None for a
    # source that keeps none (a provider that is not a snapshot, a plugin reader, or products too large)
    reading: StoredReading | None = None
    # True when the open that built this entry took its payloads from the stored products, so its rows are
    # the file's own: that open's reconcile does not compare its object rows (T-181)
    from_products: bool = False
    # The container fields of the source (T-312, ADR 0032 point 6)
    info: SourceInfo = SourceInfo()
    # The base map's tiles built by the last basemap.get, with the key they were built for (T-183); a replaced
    # entry has none, so a re-import rebuilds them
    basemap_cache: tuple | None = None
    # Fresh for every entry, so the cache fingerprints can tell a replaced entry or payload apart (T-150, F9)
    generation: int = field(default_factory=next_generation)


@dataclass
class TerrainCache:
    """What is derived from a project's terrain sources, valid for one `revision` (T-132)."""

    revision: int = field(default_factory=lambda: next(_REVISIONS))
    fingerprint: tuple | None = None
    stack: TerrainStack | None = None  # built lazily, off the event loop
    build: Any = None  # the asyncio future of the build in flight, shared by concurrent requests
    baking: dict[tuple[int, int, int], Any] = field(default_factory=dict)  # tile bakes in flight
    coverage: tuple = ()  # per source: a bounds box or a shapely geometry
    source_ids: tuple[str, ...] = ()  # the stack's sources in precedence order: what `source_index` indexes
    warnings: tuple[SourceWarning, ...] = ()
    level_keys: dict[int, tuple[tuple[int, int], ...]] = field(default_factory=dict)
    meta: dict[tuple[int, int, int], tuple[tuple[float, float, float], float]] = field(default_factory=dict)
    tiles: OrderedDict[tuple[int, int, int, int], TerrainTile] = field(default_factory=OrderedDict)
    max_tiles: int = TILE_CACHE_SIZE

    def get_tile(self, level: int, ix: int, iy: int) -> TerrainTile | None:
        key = (self.revision, level, ix, iy)
        tile = self.tiles.get(key)
        if tile is not None:
            self.tiles.move_to_end(key)
        return tile

    def put_tile(self, tile: TerrainTile) -> None:
        self.tiles[(self.revision, tile.level, tile.ix, tile.iy)] = tile
        self.meta[(tile.level, tile.ix, tile.iy)] = (tile.origin, tile.valid_fraction)
        while len(self.tiles) > self.max_tiles:
            self.tiles.popitem(last=False)


@dataclass
class ContextCache:
    """What is derived from a project's context sources, valid for one fingerprint (T-150): the terrain
    revision, the base point and each context source's entry. It holds the draped tiles, keyed by kind and
    tile, capped by count and by bytes, and the tile index that `context.tiles` and `context.tile` read."""

    fingerprint: tuple | None = None
    tiles: OrderedDict[tuple[str, int, int], Any] = field(default_factory=OrderedDict)
    baking: dict[tuple[str, int, int], Any] = field(default_factory=dict)  # drapes in flight
    max_tiles: int = CONTEXT_TILE_CACHE_SIZE
    max_bytes: int = CONTEXT_CACHE_BYTES
    size: int = 0  # bytes held by the draped tiles
    index: Any = None  # the tile index of this fingerprint, built once
    indexing: Any = None  # the index build in flight, shared by concurrent requests

    def get_tile(self, key: tuple[str, int, int]) -> Any | None:
        tile = self.tiles.get(key)
        if tile is not None:
            self.tiles.move_to_end(key)
        return tile

    def put_tile(self, key: tuple[str, int, int], tile: Any) -> None:
        previous = self.tiles.pop(key, None)
        if previous is not None:
            self.size -= _tile_size(previous)
        self.tiles[key] = tile
        self.size += _tile_size(tile)
        while len(self.tiles) > 1 and (len(self.tiles) > self.max_tiles or self.size > self.max_bytes):
            _, evicted = self.tiles.popitem(last=False)
            self.size -= _tile_size(evicted)


def _tile_size(tile: Any) -> int:
    return int(getattr(tile, "nbytes", 0))


@dataclass
class ImageryCache:
    """What is composed from a project's imagery sources and its terrain, valid for one `revision` (T-134).

    `layers` (precedence order), `attributions`, `notices` and `warnings` are filled from the sources as they
    are when the handlers first use the cache (`layers is None` until then); `heights_range` is the relief
    ramp, built off the event loop with the terrain stack.
    The fingerprint is `(terrain revision, imagery sources)`, so the revision changes when either changes."""

    revision: int = field(default_factory=lambda: next(_REVISIONS))
    fingerprint: tuple | None = None
    layers: tuple | None = None
    attributions: dict[str, str] = field(default_factory=dict)
    notices: dict[str, tuple[str, ...]] = field(default_factory=dict)
    warnings: tuple[str, ...] = ()
    heights_range: tuple[float, float] | None = None
    range_ready: bool = False
    build: Any = None  # the asyncio future of the relief ramp in flight
    composing: dict[tuple[int, int, int], Any] = field(default_factory=dict)  # tile composes in flight
    tiles: OrderedDict[tuple[int, int, int], ImageryTile] = field(default_factory=OrderedDict)
    max_tiles: int = IMAGERY_TILE_CACHE_SIZE

    def get_tile(self, level: int, ix: int, iy: int) -> ImageryTile | None:
        key = (level, ix, iy)
        tile = self.tiles.get(key)
        if tile is not None:
            self.tiles.move_to_end(key)
        return tile

    def put_tile(self, tile: ImageryTile) -> None:
        self.tiles[(tile.level, tile.ix, tile.iy)] = tile
        while len(self.tiles) > self.max_tiles:
            self.tiles.popitem(last=False)


def _now_iso() -> str:
    return coypub.now_iso()


@dataclass
class StructurePreviewState:
    """The newest `structure.preview` sequence number, and the lock that evaluates one preview at a time, so
    the previews that queue behind it can see a newer one (T-195)."""

    seq: int = 0
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)


@dataclass
class ProjectState:
    project_id: str
    crs: ProjectCRS | None = None
    base_point: BasePoint | None = None
    alignments: dict[str, AlignmentEntry] = field(default_factory=dict)
    # The alignment designs decoded from their design rows, by id (T-173): an entry is kept while its row's
    # `data` and `provenance` are unchanged, so a design is decoded once per change (`design_entry`)
    decoded_designs: dict[str, DesignEntry] = field(default_factory=dict, repr=False)
    # The evaluations of the designs, by each design's content hash, at most 64 per design (ADR 0013 §4)
    evaluations: EvaluationCache = field(default_factory=EvaluationCache, repr=False)
    # The baked track-mesh chunks and chunk layouts, by the alignment's content (T-185)
    track_meshes: TrackMeshCache = field(default_factory=TrackMeshCache, repr=False)
    # The newest sequence number of a preview per design: a preview that a newer one supersedes is dropped
    preview_seq: dict[str, int] = field(default_factory=dict, repr=False)
    # One preview is evaluated at a time, so the previews that queue behind it can see a newer one (T-173)
    preview_lock: asyncio.Lock = field(default_factory=asyncio.Lock, repr=False)
    runs: dict[str, RunEntry] = field(default_factory=dict)
    # The runs and speeds `kinematics.compute` derived, and COYPU's inputs the imports kept for it (T-170 B2)
    computed: ComputedRuns = field(default_factory=ComputedRuns, repr=False)
    engine_sources: EngineSources = field(default_factory=EngineSources, repr=False)
    trainsets: dict[str, Trainset] = field(default_factory=dict)
    stops: tuple[Stop, ...] = ()
    sources: dict[EntityId, SourceEntry] = field(default_factory=dict)
    path: str | None = None  # the project file last saved to or opened from; None until then (T-145)
    name: str = "Untitled"  # the file's stem once saved or opened
    dirty: bool = False  # changed since the last save or open (T-145)
    # The warnings the open raised for the project as a whole (T-156): overrides that were dropped on read.
    open_warnings: tuple[str, ...] = ()
    # The working copies of imported files (T-145, A2).
    store: ProjectStore | None = field(default=None, repr=False)
    # What the last check of each linked file found, by its content and place (T-312): session state only.
    references: dict[tuple, FileState] = field(default_factory=dict, repr=False)
    # The schema-2 project row and variants, carried through a save (ADR 0014 §4).
    variants: tuple[VariantRecord, ...] = ()
    # The design rows (entity rows with a variant, T-167) and the construction stages, in memory (D52, D53).
    design: dict[str, DesignRow] = field(default_factory=dict)
    stages: tuple[StageRecord, ...] = ()
    # The IFC class overrides of the entities, by entity id (ADR 0024 §3, T-222): one `ifc_map` row each.
    ifc_map: dict[str, coypub.IfcMapRecord] = field(default_factory=dict)
    # The work breakdown structure's nodes and the project settings (T-210, ADR 0027 §6): context rows.
    wbs: tuple[WbsRecord, ...] = ()
    settings: dict[str, str] = field(default_factory=dict)
    # The definition files the document holds, by the SHA-256 of their text (one `definition` table, ADR
    # 0014 §4): the sections the designs use (T-179) and the items and assemblies the placed objects name
    # (T-191).
    definitions: dict[str, DefinitionRecord] = field(default_factory=dict)
    # The corridors `corridor.build` built, by design id: a result, never saved (ADR 0013 §8). Each
    # holds the content key it was built from, so a read after an edit reports it stale.
    corridors: dict[str, Any] = field(default_factory=dict, repr=False)
    placement: PlacementCache = field(default_factory=PlacementCache, repr=False)  # T-191's placement caches
    # The parsed junction families, the solutions and the derived networks (T-187)
    junctions: JunctionCache = field(default_factory=JunctionCache, repr=False)
    # The compositions of `drawing.compose` (T-215 B, contract 17): derived, never saved
    drawings: DrawingCache = field(default_factory=DrawingCache, repr=False)
    structure_preview: StructurePreviewState = field(
        default_factory=StructurePreviewState, repr=False
    )  # T-195
    # The newest ghost `measure.points` sequence number and its lock (T-202), as a structure preview's
    measure_preview: StructurePreviewState = field(default_factory=StructurePreviewState, repr=False)
    # The newest `drainage.preview` sequence number and its lock, and what the drainage reads of each current
    # corridor, by design id (T-330)
    drainage_preview: StructurePreviewState = field(default_factory=StructurePreviewState, repr=False)
    drainage_corridors: dict[str, Any] = field(default_factory=dict, repr=False)
    # The rule packs and the notes on issues (T-189, ADR 0021): saved as context rows.
    rules: coypub.RulesSetting = field(default_factory=coypub.RulesSetting)
    issue_notes: dict[str, coypub.IssueNote] = field(default_factory=dict)
    # The review topics (T-229 A, ADR 0028 §5): context rows shared by every variant, by entity id, and the
    # PNG snapshots they name by SHA-256: the `file_body` rows, which a command writes.
    review_topics: dict[str, ReviewTopic] = field(default_factory=dict)
    review_snapshots: dict[str, bytes] = field(default_factory=dict, repr=False)
    # The newest full check run (T-189): derived data, never saved; stale once the revision moves.
    check_result: object | None = field(default=None, repr=False)
    # What the checks keep from one run to the next (T-196): the spacing samples of each pair of tracks, with
    # the geometry they were measured on, so a live run measures only where an edit changed a track.
    check_memo: dict = field(default_factory=dict, repr=False)
    # The parsed sections of the project's copies, by the SHA-256 of their text (T-254): derived, never saved.
    section_parses: SectionMemo = field(default_factory=SectionMemo, repr=False)
    # The quantity results (T-211 B), newest last, by (variant, history position, WBS template hash): derived
    # data, never saved. An undo finds the result of the position it reaches again.
    quantity_results: dict = field(default_factory=dict, repr=False)
    # T-317: what is out of date about each rule generator, by its id, with the revision and row it holds for
    rule_outdated: dict = field(default_factory=dict, repr=False)
    # The variant the session edits in: a session state, never saved. None is the preferred variant (T-167).
    active_variant: str | None = None
    revision: int = 0  # the document revision: every commit, undo and redo counts one (ADR 0013 §5)
    saved_revision: int = 0  # the revision the file on disk holds (T-166 B1)
    history_cursor: int = 0
    # The position of the history the file holds: its cursor and the revision of the entry at the cursor (0
    # when none is applied). The project is unsaved while its position differs, so an undo back to the saved
    # position is clean, while the revision still counts every step (T-166 B1). None when a re-read changed
    # the project: it is unsaved until it is saved.
    saved_position: tuple[int, int] | None = (0, 0)
    # The file at `path` as the session read or wrote it last (T-342): a save replaces no other unasked.
    file_stamp: FileStamp | None = None
    recovered: bool = False  # opened from a recovery copy and not saved since: unsaved work (T-326)
    # The user's file whose folder the links start from while the project has no `path`: a recovery copy whose
    # own file is not written any more (T-326).
    links_from: str | None = None
    cursor_revision: int = 0
    # What the app's session notes in the store for a recovery copy, and whether the store holds it: a note
    # that could not be written is written again before the next change (T-326). None for any other session.
    recovery_note: SessionNote | None = field(default=None, repr=False)
    recovery_noted: bool = False
    # True after a write of the working copy failed: memory holds a change the copy does not. The next write,
    # command, undo, redo or save writes memory in full first (T-166 B1, item A1).
    working_copy_stale: bool = False
    # The working copy every command commits to (ADR 0014 §2): None only before the project has one.
    working: WorkingCopy | None = field(default=None, repr=False)
    # The source entries an import, a removal, an undo or a redo replaced, newest last (T-166 B2): a step that
    # brings one back takes it from here when its rows are the same, so it runs no reader. A cache, bounded.
    retired_sources: list[SourceEntry] = field(default_factory=list, repr=False)
    # The project lock (ADR 0014 §3): this project's own lock when it is editable. When it is read-only,
    # `lock_holder` is the process that holds the file's lock.
    lock: HeldLock | None = field(default=None, repr=False)
    read_only: bool = False
    lock_holder: LockHolder | None = None
    # The refusal of a change while the project is read-only (T-344): the holder, a lock being written, a
    # folder that cannot take a lock, a file marked read-only, or an open for reading (T-166 B1).
    read_only_why: Sentence | None = None
    created_at: str = field(default_factory=_now_iso)
    saved_at: str | None = None
    terrain: TerrainCache = field(default_factory=TerrainCache, repr=False)
    imagery: ImageryCache = field(default_factory=ImageryCache, repr=False)
    context: ContextCache = field(default_factory=ContextCache, repr=False)
    terrain_build_lock: asyncio.Lock = field(default_factory=asyncio.Lock, repr=False)  # one Qhull at a time

    def active_variant_id(self) -> str:
        """The variant the session edits in (T-167): the one it activated, else the preferred one. New design
        objects are made in it, and only its alignment designs are served as current (T-173)."""
        if self.active_variant is not None and any(item.id == self.active_variant for item in self.variants):
            return self.active_variant
        for variant in self.variants:
            if variant.preferred:
                return variant.id
        return migrations.base_variant_id(self.project_id)

    def design_entry(self, design_id: str) -> DesignEntry | None:
        """The alignment design with this id, in any variant, decoded from its design row; None when no
        alignment design has the id."""
        row = self.design.get(design_id)
        if row is None or row.kind != migrations.ALIGNMENT_DESIGN_KIND:
            return None
        cached = self.decoded_designs.get(design_id)
        if cached is not None and cached.row is row:
            return cached
        if (
            cached is not None
            and cached.row.data == row.data
            and cached.row.provenance == row.provenance
            and row.status in migrations.STATUSES
        ):
            entry = replace(cached, row=row, status=row.status)  # only a common column changed
        else:
            stored = coypub.stored_design(row)
            entry = DesignEntry(
                row=row,
                design=stored.design,
                source_alignment_id=stored.source_alignment_id,
                derivation=None if stored.derivation is None else dict(stored.derivation),
                status=stored.status,
                key=design_key(stored.design),
                derived=stored.derived,
                section_regions=stored.section_regions,
                generated=stored.generated,
                continues=stored.continues,
                line_speed_kmh=stored.line_speed_kmh,
                category=stored.category,
                station_ranges=stored.station_ranges,
            )
        self.decoded_designs[design_id] = entry
        return entry

    def alignment_designs(self) -> dict[str, DesignEntry]:
        """Every alignment design of the project, in every variant, by id."""
        entries = {design_id: self.design_entry(design_id) for design_id in self.design}
        return {design_id: entry for design_id, entry in entries.items() if entry is not None}

    def _terrain_fingerprint(self) -> tuple:
        return tuple(
            (
                source_id,
                entry.generation,
                entry.shown,
                entry.dataset.settings.surface_model,
            )
            for source_id, entry in self.sources.items()
            if entry.dataset.kind == SourceKind.TERRAIN
        )

    def _imagery_fingerprint(self) -> tuple:
        return (
            self.terrain_cache().revision,
            tuple(
                (source_id, entry.generation, entry.shown, entry.dataset.settings.opacity)  # T-259: opacity
                for source_id, entry in self.sources.items()
                if entry.dataset.kind == SourceKind.IMAGERY
            ),
        )

    def _context_fingerprint(self) -> tuple:
        # The base point is part of it: every context tile and mesh is in base-point-relative Godot axes.
        return (
            self.terrain_cache().revision,
            self.base_point,
            tuple(
                (source_id, entry.generation, entry.shown, entry.available)
                for source_id, entry in self.sources.items()
                if entry.dataset.kind in CONTEXT_OBJECT_KINDS
            ),
        )

    def alignment_stamp(self) -> tuple[tuple[str, int], ...]:
        """Each alignment's id and generation. Only the vegetation mesh follows the alignments (T-152, F1):
        the context cache does not, so an alignment added does not drop the tiles of the other kinds."""
        return tuple((alignment_id, entry.generation) for alignment_id, entry in self.alignments.items())

    def context_cache(self) -> ContextCache:
        """The context cache, replaced when the terrain or a context source changed since it was built."""
        fingerprint = self._context_fingerprint()
        if self.context.fingerprint != fingerprint:
            self.context = ContextCache(fingerprint=fingerprint)
        return self.context

    def invalidate_terrain(self) -> None:
        """Drop everything derived from the sources; the next terrain call gets a new revision."""
        self.terrain = TerrainCache(fingerprint=self._terrain_fingerprint())

    def invalidate_imagery(self) -> None:
        """Drop what is composed from the imagery sources; the terrain stack is kept."""
        self.imagery = ImageryCache(fingerprint=self._imagery_fingerprint())

    def terrain_cache(self) -> TerrainCache:
        """The terrain cache, replaced first if the terrain sources changed since it was built.
        The handlers call `invalidate_terrain` on an import; the fingerprint also catches a source set
        directly."""
        fingerprint = self._terrain_fingerprint()
        if self.terrain.fingerprint != fingerprint:
            self.terrain = TerrainCache(fingerprint=fingerprint)
        return self.terrain

    def imagery_cache(self) -> ImageryCache:
        """The imagery cache, replaced when the terrain revision or the imagery sources changed.
        An imagery-only change keeps the terrain cache and its stack."""
        fingerprint = self._imagery_fingerprint()
        if self.imagery.fingerprint != fingerprint:
            self.imagery = ImageryCache(fingerprint=fingerprint)
        return self.imagery


def links_path(project: ProjectState) -> str | None:
    """The file whose folder the project's links start from (T-312)."""
    return project.links_from if project.path is None else project.path


@dataclass(eq=False)
class Connection:
    """One WebSocket of a session (T-146, Part C). `session` is the session it talks to: its own, or the app's
    when it joined. Its `scope` and its read-after-write `barrier` are its own."""

    ws: ServerConnection
    session: Session
    scope: str = "full"  # "full", or "read": a read connection is refused every method that changes state
    role: str = ""  # "app" for the app's own connection
    join: str = ""  # "app" when this connection joined the app's session
    hello_done: bool = False
    client: str = (
        ""  # the client name its hello gave: the journal's origin is "mcp" for the MCP server (T-166 B1)
    )
    # The latest state change this connection sent: its reads wait for it (sequential consistency, F35).
    barrier: asyncio.Future | None = field(default=None, repr=False)
    running: set = field(default_factory=set, repr=False)  # its tasks
    coroutine_requests: set = field(default_factory=set, repr=False)  # its long requests (MAX_EXECUTING)
    # Every frame to this connection, in order, sent by its writer task (T-146, Part C). Code that sends to a
    # connection only enqueues; it never awaits the socket of another connection.
    outbox: asyncio.Queue = field(default_factory=asyncio.Queue, repr=False)
    send_limit: int | None = None  # the most frames `outbox` holds; None is unbounded (the app's connection)
    overflowed: bool = False  # the outbox was full: the connection is being closed with 1013
    closed: bool = False  # the connection is ending: nothing more is queued for it (T-146, Part C, item 1)
    # The writes of this connection that have passed their wait for the write order. A joined connection that
    # closes or overflows cancels its other tasks only: a started write runs to its end (T-146, round 2).
    started_writes: set = field(default_factory=set, repr=False)
    # Set by the writer when the outbox drops below SEND_LOW_WATER, and when the writer ends; the reader of a
    # connection without a send limit waits on it while the outbox holds SEND_HIGH_WATER frames (item 2).
    drained: asyncio.Event = field(default_factory=asyncio.Event, repr=False)
    writer: asyncio.Task | None = field(default=None, repr=False)
    closing: asyncio.Future | None = field(default=None, repr=False)
    # The requests of this connection that have not answered yet, with the envelope they answer.
    in_flight: dict = field(default_factory=dict, repr=False)


PROGRESS_INTERVAL_S = 0.1  # a job sends at most 10 `job.progress` events a second (T-163)


@dataclass(eq=False)
class Job:
    """One request that runs under a cancel token (T-163 Part B, ADR 0013 §8). It is registered under the
    client's `job_id` for the request's lifetime, so `job.cancel` and a closing connection reach its token,
    and through the token its reader threads and child processes.

    `report` sends its progress through `notify`, at most once per `PROGRESS_INTERVAL_S`: a report that comes
    sooner is dropped. It may be called from any thread."""

    job_id: str
    owner: object  # the Connection that sent the request: only it may cancel the job
    method: str
    token: CancelToken
    # Sends one `job.progress` event to the owner: (phase, done, total). Thread-safe; None sends nothing.
    notify: Callable[[str, int, int | None], None] | None = field(default=None, repr=False)
    clock: Callable[[], float] = field(default=time.monotonic, repr=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)
    _last_sent: float | None = field(default=None, repr=False)

    def report(self, phase: str, done: int, total: int | None = None) -> bool:
        """Sends the progress unless one was sent less than `PROGRESS_INTERVAL_S` ago. Returns whether it was
        sent."""
        with self._lock:
            now = self.clock()
            if self._last_sent is not None and now - self._last_sent < PROGRESS_INTERVAL_S:
                return False
            self._last_sent = now
        if self.notify is not None:
            self.notify(phase, done, total)
        return True


@dataclass(eq=False)
class JobRegistry:
    """The jobs of one session that are running, by their owner and job id (T-163 Part B)."""

    _jobs: dict[tuple[object, str], Job] = field(default_factory=dict, repr=False)

    def open(self, job: Job) -> bool:
        """Registers `job`. False, and nothing registered, when its owner already runs a job of that id."""
        key = (job.owner, job.job_id)
        if key in self._jobs:
            return False
        self._jobs[key] = job
        return True

    def close(self, job: Job) -> None:
        """The job's request has ended: its id may be used again."""
        key = (job.owner, job.job_id)
        if self._jobs.get(key) is job:
            del self._jobs[key]

    def cancel(self, owner: object, job_id: str) -> bool:
        """Cancels the job `owner` runs under `job_id`. False when it runs none."""
        job = self._jobs.get((owner, job_id))
        if job is None:
            return False
        job.token.cancel()
        return True

    def cancel_owner(self, owner: object) -> int:
        """Cancels every job of `owner` (its connection is closing). Returns how many."""
        jobs = [job for (holder, _job_id), job in self._jobs.items() if holder is owner]
        for job in jobs:
            job.token.cancel()
        return len(jobs)

    def cancel_all(self) -> int:
        """Cancels every job of the session (the session ends). Returns how many."""
        jobs = list(self._jobs.values())
        for job in jobs:
            job.token.cancel()
        return len(jobs)

    def running(self, owner: object | None = None) -> list[Job]:
        return [job for (holder, _job_id), job in self._jobs.items() if owner is None or holder is owner]


_CURRENT_JOB: ContextVar[Job | None] = ContextVar("coypu_current_job", default=None)


def current_job() -> Job | None:
    """The job of the request this code runs for, or None (T-163 Part B). A worker thread started with
    `asyncio.to_thread` inherits it."""
    return _CURRENT_JOB.get()


def set_current_job(job: Job | None):
    """Makes `job` the current one; returns the reset token of `_CURRENT_JOB.reset`."""
    return _CURRENT_JOB.set(job)


def reset_current_job(token) -> None:
    _CURRENT_JOB.reset(token)


def check_job() -> None:
    """Raises `Cancelled` (or `DeadlineExceeded`) when the current job has been cancelled; nothing outside a
    job. A handler calls it between its steps, and before the step that changes the project."""
    job = current_job()
    if job is not None:
        job.token.check()


def job_cancelled() -> bool:
    """True when the current job has been cancelled, or has run past its deadline."""
    job = current_job()
    return job is not None and (job.token.cancelled or job.token.expired())


def report_progress(phase: str, done: int, total: int | None = None) -> None:
    """The current job's progress (`Job.report`); nothing outside a job."""
    job = current_job()
    if job is not None:
        job.report(phase, done, total)


@dataclass(eq=False)
class SessionHub:
    """The sessions of one server: the app's session while the app connection is live (T-146, Part C)."""

    app: Connection | None = None

    def app_session(self) -> Session | None:
        return self.app.session if self.app is not None else None


@dataclass(eq=False)
class PendingCapture:
    """The one live capture of a session (T-146, Part B). The app's PNG arrives in parts, in order. `ready`
    resolves when the last part has been checked, or when the capture is refused or abandoned; then `png` and
    `size` are set, or `refusal` is."""

    request_id: str  # from secrets.token_hex: only the app connection is told it
    max_width: int
    ready: asyncio.Future = field(repr=False)
    parts: int = 0  # the count the first part declared; 0 until a part arrives
    chunks: list[bytes] = field(default_factory=list, repr=False)
    total: int = 0  # bytes received so far
    png: bytes | None = field(default=None, repr=False)
    size: tuple[int, int] = (0, 0)
    refusal: Exception | None = None


@dataclass(eq=False)
class ReviewUpload:
    """One PNG snapshot sent in parts (T-229 A, `review.attach_snapshot`). `chunks` are the parts received
    so far, in order. Once the last part is in and the PNG is checked, `sha256` and `png` are set, and
    `expires` is the clock time the upload is dropped at unless a command names its digest first."""

    parts: int
    chunks: list[bytes] = field(default_factory=list, repr=False)
    sha256: str | None = None
    png: bytes | None = field(default=None, repr=False)
    expires: float = 0.0


@dataclass
class Session:
    session_id: str
    expected_token: str | None  # required (fails closed); None only in the test-only no-token mode
    hello_received: bool = False
    project: ProjectState | None = None
    # Work that runs off the event loop passes through `gate`: at most MAX_EXECUTING threads of one
    # connection at a time.
    gate: asyncio.Semaphore = field(default_factory=lambda: asyncio.Semaphore(MAX_EXECUTING), repr=False)
    # Imagery compositions that wait for a streamed service pass through `net_gate`, not `gate` (F50).
    net_gate: asyncio.Semaphore = field(default_factory=lambda: asyncio.Semaphore(MAX_NETWORK), repr=False)
    # Track-mesh bakes wait here before they take a slot of `gate` (T-196).
    bake_gate: asyncio.Semaphore = field(default_factory=lambda: asyncio.Semaphore(MAX_BAKES), repr=False)
    # The connections attached to this session: its own, and any that joined it (T-146, Part C).
    members: set = field(default_factory=set, repr=False)
    # The last state change of any connection: every change of the session waits for it, in arrival order.
    write_tail: asyncio.Future | None = field(default=None, repr=False)
    ended: bool = False  # the app connection closed: joined connections are refused from then on
    # The changes of the session, whichever connection made them: completed requests, and failed ones that
    # changed the project (F70). `project.state` carries it.
    revision: int = 0
    # The project's epoch (F72): it rises by one when a `project.open` or `project.new` completes, whichever
    # connection sent it. A save or any other change keeps it, so a `project.state` at the same epoch is not a
    # replacement.
    epoch: int = 0
    # How the app connection is sent a frame, while it holds this session (T-146, Part B). None when no app is
    # attached, so a capture has no one to ask.
    app_send: Callable[[bytes], None] | None = field(default=None, repr=False)
    # The capture in progress, if any: at most one per session (T-146, Part B).
    capture: PendingCapture | None = field(default=None, repr=False)
    # The snapshot uploads of this session, by upload id, until a command names them or they expire (T-229 A).
    review_uploads: dict[str, ReviewUpload] = field(default_factory=dict, repr=False)
    # The document change of the request being answered, if it changed the document: `document.changed` is
    # sent to every member of the session after the reply (T-166 B1). Set and cleared on the event loop.
    pending_change: object | None = field(default=None, repr=False)
    # The variant the request being answered activated, if any: `session.variant_changed` is sent to every
    # member of the session after the reply (T-167). Set and cleared on the event loop.
    pending_variant: str | None = field(default=None, repr=False)
    # The full check run the request being answered finished, if any: `checks.updated` is sent to every member
    # of the session after the reply (T-189). Set and cleared on the event loop.
    pending_checks: object | None = field(default=None, repr=False)
    # The quantity run the request being answered finished, if any: `quantities.updated` is sent to every
    # member of the session after the reply (T-211 B). Set and cleared on the event loop.
    pending_quantities: object | None = field(default=None, repr=False)
    # The linked sources whose state the request being answered found changed: `reference.changed` is sent to
    # every member of the session after the reply (T-312). Set and cleared on the event loop.
    pending_references: tuple[str, ...] = field(default=(), repr=False)
    # An open of a project with links has just been answered: the check of its files starts (T-312).
    pending_reference_check: bool = field(default=False, repr=False)
    reference_checks: set = field(default_factory=set, repr=False)  # those checks, while they run
    # The requests of the session's connections that run under a `job_id` (T-163 Part B).
    jobs: JobRegistry = field(default_factory=JobRegistry, repr=False)
    # The working copy's checkpoint when the session is idle (T-271): each reply arms it, each request
    # postpones it.
    checkpoint: IdleCheckpoint = field(default_factory=IdleCheckpoint, repr=False)
