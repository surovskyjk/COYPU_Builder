"""What an IFC export reads (ADR 0024, T-222 contract 6).

The export reads the project, the variant, its entities and the cursor revision, and nothing else. The server
implements `IfcExportView` over the session's document, on a worker thread at the job's start (ADR 0013 §8).
`io-ifc` never opens a project file. A later task adds its reads as new members.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

import numpy as np

from coypu_io_ifc.mapping import Pair
from coypu_kernel.geometry.alignment import Alignment


@dataclass(frozen=True)
class BreakInfo:
    """A chainage break of a design (ADR 0015): where it is on the horizontal's station axis, the station back
    before it and the station ahead of it. The alignment's referent takes the ahead station as `Station`."""

    station: float
    back: float
    ahead: float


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
    tile
    grid, its vertices as (n, 3) float64 in absolute project coordinates (E, N, H), and its triangles as (m,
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
    from, or None) and `generated`, which is True for a junction's generated leg."""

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
        tiles
        (T-225 contract 6). None when the project has no terrain; an empty sequence when no track is there."""
        ...
