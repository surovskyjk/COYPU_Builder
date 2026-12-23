"""What an IFC export reads (ADR 0024, T-222 contract 6).

The export reads the project, the variant, its entities and the cursor revision, and nothing else. The server
implements `IfcExportView` over the session's document, on a worker thread at the job's start (ADR 0013 §8).
`io-ifc` never opens a project file. A later task adds its reads as new members. A view written before a
member was added may lack it: the export reads `item_meshes` and `quantities` only when the view has them.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

import numpy as np

from coypu_design.quantities.records import QuantityResult
from coypu_io_ifc.mapping import Pair
from coypu_kernel.geometry.alignment import Alignment


@dataclass(frozen=True)
class BreakInfo:
    """A chainage break of a design (ADR 0015): where it is on the horizontal's station axis, the station back
    before it and the station ahead of it. The alignment's referent takes the ahead station as `Station`."""

    station: float
    back: float
    ahead: float


@dataclass(frozen=True, eq=False)
class WorldMesh:
    """A triangle mesh in absolute project coordinates: `vertices` (n, 3) float64 E, N, H, `triangles` (m, 3)
    int32 indices into them. The server builds it from the backend's own meshes (ADR 0024 §6); io-ifc never
    meshes.
    """

    vertices: np.ndarray
    triangles: np.ndarray


@dataclass(frozen=True, eq=False)
class BoxPose:
    """A box placed in the world: its centre `origin` (E, N, H), its unit axes `along` (its width), `across`
    (its length) and `up` (its height), and its size in metres.
    """

    origin: np.ndarray
    along: np.ndarray
    across: np.ndarray
    up: np.ndarray
    width_m: float
    length_m: float
    height_m: float


@dataclass(frozen=True, eq=False)
class TrackPiece:
    """A piece of a track (T-224 A contract 1): its key `<region>.<span>.<chunk>`, its station range, the
    start point on the alignment (E, N, H) its local placement sits at, and its bodies. `rails` holds
    `rail_left` and `rail_right`, `courses` each area code, `earthworks` `cut` and `fill`; `sleepers` are
    the boxes of its sleepers. `sleeper_type` and `rail_type` are the types its section names (T-279), None
    where it names none.
    """

    key: str
    station_from: float
    station_to: float
    start: np.ndarray
    rails: tuple[tuple[str, WorldMesh], ...] = ()
    sleepers: tuple[BoxPose, ...] = ()
    courses: tuple[tuple[str, WorldMesh], ...] = ()
    earthworks: tuple[tuple[str, WorldMesh], ...] = ()
    sleeper_type: str | None = None
    rail_type: str | None = None


@dataclass(frozen=True, eq=False)
class JunctionRail:
    """A rail line of a junction: its role (`stock`, `switch_blade`, ...), its track or leg, and its body."""

    role: str
    track: str
    mesh: WorldMesh


@dataclass(frozen=True, eq=False)
class JunctionPart:
    """A junction's components in absolute project coordinates: one body per rail line, and each bearer as a
    box."""

    rails: tuple[JunctionRail, ...]
    bearers: tuple[BoxPose, ...]


@dataclass(frozen=True, eq=False)
class ItemMesh:
    """An item's mesh for one set of parameters, in the item's own frame (x forward, y left, z up, metres):
    `vertices` (n, 3) float64 and `triangles` (m, 3) indices, counter-clockwise from outside. Its key is the
    placement cache's mesh key, the SHA-256 of the item's hash and its parameters, so the objects that share
    an item and its parameters share one key (T-224 B contract 5)."""

    key: str
    vertices: np.ndarray
    triangles: np.ndarray


@dataclass(frozen=True, eq=False)
class ObjectPose:
    """Where a placed object stands (T-224 B contract 5). `world` (4, 4) maps the object's frame to absolute
    project coordinates (E, N, H).

    A track-anchored object also names its `track` (the design id) and gives its linear placement: the
    `distance` along the alignment from its start (not the station), the `lateral`, `vertical` and
    `longitudinal` offsets of its origin in the track frame at that distance (tangent, left, up), and
    `relative` (3, 3), the object's axes in that frame (its yaw and roll relative to the track, ADR 0022).
    A world-anchored object has none of them. The export writes the linear placement's Axis and
    RefDirection from `world`, not from `relative` (T-251)."""

    world: np.ndarray
    track: str | None = None
    distance: float = 0.0
    lateral: float = 0.0
    vertical: float = 0.0
    longitudinal: float = 0.0
    relative: np.ndarray | None = None


@dataclass(frozen=True, eq=False)
class ObjectPart:
    """One item an object places: the object's own item, or one flattened part of its assembly. `key` is the
    part's path of names (`mast`, `a.mast`; empty for an item), `local` (4, 4) its transform in the object's
    frame, `mesh_key` the key of its `ItemMesh`, and `item_ifc` the class its item declares. `world_mesh`
    is a body of its own in absolute project coordinates, when the app draws it swept along the track (a
    platform section) instead of as its item's mesh."""

    key: str
    name: str
    local: np.ndarray
    mesh_key: str | None
    item_ifc: Pair | None = None
    world_mesh: WorldMesh | None = None


@dataclass(frozen=True, eq=False)
class StructureBodies:
    """The bodies of a structure (T-224 B contract 6), each a `WorldMesh` in absolute project coordinates.

    A bridge gives its `deck`, its `piers` (each from the deck's soffit to the ground), its `abutments` and
    its `foundations` (each from the ground under a pier to the pier's foot). A tunnel gives its lining by
    piece as `(piece key, mesh)` in `lining`. A culvert or a wall gives its one `body`.

    T-257: a tunnel's portal walls and a cut-and-cover box's slabs and walls, and an underpass box's deck,
    walls, wing walls and floor, are `(key, mesh)` in `elements`, each key the name `coypu_design`'s mesh
    module gives it (`headwall.0`, `wing.1.L`, `roof`, `wall.R`, ...)."""

    deck: WorldMesh | None = None
    piers: tuple[WorldMesh, ...] = ()
    abutments: tuple[WorldMesh, ...] = ()
    foundations: tuple[WorldMesh, ...] = ()
    lining: tuple[tuple[str, WorldMesh], ...] = ()
    body: WorldMesh | None = None
    elements: tuple[tuple[str, WorldMesh], ...] = ()


@dataclass(frozen=True)
class ProjectInfo:
    """The project: its id and name, its CRS as `EPSG:<code>` (None when it has none), its height system's
    name (None when it has none), and its Project Base Point (E0, N0, H0), or None when it has none."""

    id: str
    name: str
    crs_code: str | None
    height_system: str | None
    base_point: tuple[float, float, float] | None


@dataclass(frozen=True)
class VariantInfo:
    id: str
    name: str


@dataclass(frozen=True)
class StageInfo:
    """A construction stage of the project (D52): its id, name, order, planned dates as ISO `YYYY-MM-DD` (None
    when not set) and its note. The work schedule (T-225) has one task per stage."""

    id: str
    name: str
    order: int
    planned_start: str | None
    planned_end: str | None
    note: str


@dataclass(frozen=True)
class TerrainTileInfo:
    """One tile of the terrain inside the corridor (ADR 0024 §9, T-225 contract 6): its index on the terrain
    tile grid, its vertices as (n, 3) float64 in absolute project coordinates (E, N, H), and its triangles as
    (m,
    3)
    indices into the vertices."""

    ix: int
    iy: int
    vertices: np.ndarray
    triangles: np.ndarray


@dataclass(frozen=True)
class EntityInfo:
    """One entity of the exported variant.

    `mode` is the mode's name (`heavy_rail`, ...); `status` is one of `existing`, `new`, `to_be_removed` or
    `modified`; `stage` is the stage's name and `stage_id` its id (T-225: the work schedule assigns by id).
    `props` holds the entity's property sets, by set name, each a
    mapping of key to a text, number or boolean value. `item_ifc` is the class its item declares and
    `override` the class the user set (`ifc_map`), each a pair, or None. `global_id` is the GlobalId of an
    object, taken from its `guid` (ADR 0022 §4); None means the GlobalId of the entity's id.

    A track design also carries its evaluated `alignment` (the kernel's, in absolute project coordinates; None
    when the design cannot be built), its `breaks`, its `reference_track` (the id of the design it is derived
    from, or None) and `generated`, which is True for a junction's generated leg.

    `track_pieces` (a track design's rails and sleepers, cut at its junctions) and `corridor_pieces` (its
    courses and earthworks, also cut at its structures) and `junction_part` (a junction) are called once, on
    the export's worker thread, and give the element geometry (T-224 A); None means the entity has none.

    A placed object (T-224 B) has its `pose`, its `parts` (one for an item, every flattened part for an
    assembly; `role` is `item` or `assembly`) and, when a platform rule generated it, its `platform` (the
    generator's id). An object that shows a text, such as a post's station on its board (T-264), has its
    `text`. A structure has its `track` (the design it stands on), `role` its family's kind
    (`bridge`, `tunnel`, `culvert`, `wall`), its `stations` range, and `structure_bodies`, called once like
    the pieces; None means it was not laid out.
    """

    id: str
    kind: str
    role: str
    name: str
    mode: str | None = None
    status: str | None = None
    stage: str | None = None
    provenance: str | None = None
    lineage: str | None = None
    generator: str | None = None
    slot: str | None = None
    reference_track: str | None = None
    props: Mapping[str, Mapping[str, Any]] = field(default_factory=dict)
    item_ifc: Pair | None = None
    override: Pair | None = None
    global_id: str | None = None
    alignment: Alignment | None = None
    breaks: tuple[BreakInfo, ...] = ()
    generated: bool = False
    stage_id: str | None = None
    track_pieces: Callable[[], Iterable[TrackPiece]] | None = None
    corridor_pieces: Callable[[], Iterable[TrackPiece]] | None = None
    junction_part: Callable[[], JunctionPart] | None = None
    pose: ObjectPose | None = None
    parts: tuple[ObjectPart, ...] = ()
    text: str | None = None
    platform: str | None = None
    track: str | None = None
    stations: tuple[float, float] | None = None
    structure_bodies: Callable[[], StructureBodies] | None = None


class IfcExportView(Protocol):
    """The reads of one export. `entities` is in the variant's own order; the export sorts what it writes."""

    def project(self) -> ProjectInfo: ...

    def variant(self) -> VariantInfo: ...

    def cursor_revision(self) -> int:
        """The revision of the history entry at the cursor (ADR 0013 §5): the export's stamp."""
        ...

    def entities(self) -> Sequence[EntityInfo]: ...

    def stages(self) -> Sequence[StageInfo]:
        """The project's construction stages, in any order; the work schedule sorts them by `order`
        (T-225)."""
        ...

    def terrain_tiles(self, buffer_m: float) -> Sequence[TerrainTileInfo] | None:
        """The terrain inside the corridor of the variant's track designs, widened by `buffer_m`, cut into
        tiles (T-225 contract 6). None when the project has no terrain; an empty sequence when no track is
        there."""
        ...

    def item_meshes(self) -> Mapping[str, ItemMesh]:
        """The meshes the objects' parts name, by their key (T-224 B contract 5)."""
        ...

    def quantities(self) -> QuantityResult | None:
        """T-211's quantity records of the exported variant at the job's revision (T-224 B contract 7), from
        the project's cache or computed in the job; None when the variant has none, because the quantities
        are computed for the active variant only."""
        ...
