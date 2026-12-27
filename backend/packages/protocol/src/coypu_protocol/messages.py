"""Wire protocol Structs for the localhost WebSocket IPC (ADR 0003).

Envelope: `[u32 LE header_len][UTF-8 JSON header][blob 0][blob 1]…`. `Envelope` is the JSON header;
`blobs` points into the binary tail that follows it (little-endian, C-order, per `BlobRef`).
`coypu_protocol/messages.py` is the single source of truth for the wire shapes on both request and response
sides of every method below.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

import msgspec

from coypu_model.context_models import MAX_DRAWN_TRIANGLES  # T-246: a product too large to draw
from coypu_model.vegetation import MAX_TREES_PER_TILE, NEAR_BAND_M, TREE_SPACING_M
from coypu_protocol.messages_accuracy import ACCURACY_METHODS
from coypu_protocol.messages_cable import CABLE_METHODS  # T-282: the cable routes and the cables
from coypu_protocol.messages_camera_path import CAMERA_PATH_METHODS  # T-235 B: the camera paths
from coypu_protocol.messages_check_report import CHECK_REPORT_METHODS  # T-293: the check report
from coypu_protocol.messages_cost import COST_METHODS, REPORT_METHODS  # T-212 cost and T-213 reports
from coypu_protocol.messages_coypu import COYPU_METHODS  # T-255: the COYPU archive's scenarios
from coypu_protocol.messages_crossings import CROSSING_METHODS  # T-280: the level crossings' reads
from coypu_protocol.messages_drainage import DRAINAGE_METHODS  # T-330: the drainage network
from coypu_protocol.messages_draw import DRAW_METHODS  # T-299: what a drawing makes, a read
from coypu_protocol.messages_drawings import DRAWINGS_METHODS  # T-215 B: the sheets and the drawings
from coypu_protocol.messages_dxf import DXF_METHODS  # T-283: DXF both ways
from coypu_protocol.messages_gauges import GAUGE_METHODS  # T-264: a gauge outline imported into a rule pack
from coypu_protocol.messages_ifc import IFC_METHODS  # T-222: the IFC feature's method tuple
from coypu_protocol.messages_interop import INTEROP_METHODS  # T-228: the glTF scene export
from coypu_protocol.messages_labels import LABEL_METHODS  # T-275: the place labels
from coypu_protocol.messages_materials import MATERIAL_METHODS  # T-278: materials with textures
from coypu_protocol.messages_packs import PACK_METHODS  # T-261: the catalogue packs
from coypu_protocol.messages_pointcloud import POINTCLOUD_METHODS  # T-314: the point clouds
from coypu_protocol.messages_project_file import PROJECT_FILE_METHODS  # T-342: the project's file on disk
from coypu_protocol.messages_quantities import QUANTITY_EVENTS, QUANTITY_METHODS  # T-211 B: the quantities
from coypu_protocol.messages_realitymesh import REALITYMESH_METHODS  # T-319: the photogrammetric meshes
from coypu_protocol.messages_recovery import recovery_methods  # T-326: the copies of unsaved work
from coypu_protocol.messages_references import REFERENCE_EVENTS, REFERENCE_METHODS  # T-312: linked files
from coypu_protocol.messages_render import RENDER_METHODS  # T-236 A: the Blender bridge
from coypu_protocol.messages_review import REVIEW_METHODS  # T-229 A: the review topics' wire names
from coypu_protocol.messages_roads import ROAD_METHODS  # T-265: a street's carriageway
from coypu_protocol.messages_run_plan import RUN_PLAN_METHODS  # T-295: several trains at once
from coypu_protocol.messages_scene import SCENE_METHODS  # T-234: the scene's sun
from coypu_protocol.messages_section_targets import SECTION_TARGET_METHODS  # T-260: what a section can aim at
from coypu_protocol.messages_solids import SOLID_METHODS  # T-322: the volumes of a corridor's solids
from coypu_protocol.messages_sources import SOURCE_METHODS, SourceDTO  # T-266: values and their sources
from coypu_protocol.messages_timetable import TIMETABLE_METHODS  # T-311: lines' trips and vehicle duties
from coypu_protocol.messages_track import TrackRangeDTO  # T-279: the sleepers and rails along a track
from coypu_protocol.messages_variants import (  # noqa: F401 (the variant wire names, re-exported)
    VARIANT_METHODS,
    CompareObjectDTO,
    LineageDiffDTO,
    VariantActivateResult,
    VariantChangedEvent,
    VariantCompareParams,
    VariantCompareResult,
    VariantCreateParams,
    VariantDeleteResult,
    VariantDTO,
    VariantIdParams,
    VariantListResult,
    VariantRenameParams,
    VariantSetNoteParams,
)
from coypu_protocol.messages_wbs import WBS_METHODS  # T-210: the work breakdown structure's wire names
from coypu_protocol.spec import (  # noqa: F401 (the shared wire types, re-exported)
    BlobSpec,
    ErrorCode,
    ErrorInfo,
    EventSpec,
    IdResult,
    IssueDTO,
    MessageRef,
    MethodSpec,
    SpanDTO,
    Stability,
)

MessageType = Literal["req", "res", "evt", "err"]


class BlobRef(msgspec.Struct, frozen=True):
    name: str
    dtype: str
    shape: tuple[int, ...]
    offset: int
    length: int


class Envelope(msgspec.Struct, frozen=True, omit_defaults=True):
    v: int
    id: str
    type: MessageType
    method: str = ""
    params: dict[str, Any] | None = None
    result: dict[str, Any] | None = None
    error: ErrorInfo | None = None
    blobs: tuple[BlobRef, ...] = ()
    # a request only: the id of the open project it is meant for. One that changes the project is refused with
    # `E_NO_PROJECT` when another project is open by then. Empty = whichever is open.
    project: str = ""


# --- session.* --------------------------------------------------------------------------------------------


class SessionHelloParams(msgspec.Struct, frozen=True):
    client: str
    client_version: str
    token: str = ""
    # The app's own connection says "app" (the Godot client); at most one live connection may. Not
    # with `join`.
    role: str = ""
    # "app" attaches this connection to the app connection's session: the same project, store and caches.
    join: str = ""
    # "full" or "read". A "read" connection is refused every method that changes state (E_FORBIDDEN).
    scope: str = "full"


class SessionHelloResult(msgspec.Struct, frozen=True):
    session_id: str
    protocol_version: int
    server_version: str
    joined: bool = False  # true when this connection shares the app's session
    scope: str = "full"


class SessionEndedEvent(msgspec.Struct, frozen=True):
    reason: str  # "app_closed": the app connection closed, so the session it held has ended


class SessionPingParams(msgspec.Struct, frozen=True):
    client_time_ms: int = 0


class SessionPingResult(msgspec.Struct, frozen=True):
    client_time_ms: int
    server_time_ms: int


# --- project.* ----------------------------------------------------------------------------------------


class BasePointDTO(msgspec.Struct, frozen=True):
    easting: float
    northing: float
    height: float = 0.0


class AlignmentSummary(msgspec.Struct, frozen=True):
    alignment_id: str
    name: str
    mode: str
    station_start: float
    station_end: float
    length: float
    warnings: tuple[str, ...] = ()
    warning_refs: tuple[MessageRef, ...] = ()  # parallel to `warnings` (ADR 0019)
    profile_idealised: bool = False  # the import said so (T-137): the vertical profile is not measured
    design: bool = False  # an alignment design (T-173), served as an alignment to every reader
    source_alignment_id: str | None = None  # a design's imported alignment, or None
    derived_tolerance_m: float | None = None  # the position tolerance a design was derived within (T-256)


class ProjectNewParams(msgspec.Struct, frozen=True):
    crs: str | None = None
    base_point: BasePointDTO | None = None
    template: str | None = None  # a template's name (`template.list`, T-176): its CRS is the default


class LockHolderDTO(msgspec.Struct, frozen=True):
    """The process that holds a project file's lock (ADR 0014 §3): its `<file>.lock` record."""

    pid: int
    host: str
    user: str
    time: str  # UTC, ISO 8601 with microseconds
    app_version: str


class ProjectInfoResult(msgspec.Struct, frozen=True):
    project_id: str
    crs: str | None
    base_point: BasePointDTO | None
    epoch: int  # the session's project epoch: rises when a project.open or project.new completes (F72)
    alignments: tuple[AlignmentSummary, ...] = ()
    name: str = "Untitled"  # the file's stem once saved or opened (T-145)
    path: str | None = None  # the project file, absolute; None until saved or opened
    dirty: bool = False  # changed since the last save or open
    warnings: tuple[str, ...] = ()  # the warnings of the open that made the project, raised again (F70)
    warning_refs: tuple[MessageRef, ...] = ()  # parallel to `warnings` (ADR 0019)
    read_only: bool = (
        False  # another process holds the project file's lock: its changes are refused (ADR 0014)
    )
    holder: LockHolderDTO | None = None  # that process, when read_only is true
    revision: int = 0  # the document revision: every commit, undo and redo counts one (ADR 0013 §5)
    saved_revision: int = (
        0  # the revision the file holds; the project is unsaved while the two differ (T-166 B1)
    )


class ProjectSaveParams(msgspec.Struct, frozen=True):
    path: str | None = None  # None saves to the project's own file; a path is Save As
    overwrite: str | None = None  # the `found` of an `E_FILE_REPLACED`: replace that content (T-342)


# A job id (T-163): made by the client, unique among its connection's requests in flight. 1 to 64 characters,
# letters, digits and `-_.:`.
JOB_ID_MAX = 64
JobId = Annotated[str, msgspec.Meta(min_length=1, max_length=JOB_ID_MAX, pattern=r"^[A-Za-z0-9_.:-]+$")]


class ProjectOpenParams(msgspec.Struct, frozen=True):
    path: str
    read_only: bool = (
        False  # open for reading: no lock is taken, and changes are refused (T-166 B1, ADR 0014 §3)
    )
    job_id: JobId | None = None  # names the open for `job.cancel` and `job.progress` (T-163)


class ProjectOpenResult(ProjectInfoResult, frozen=True):
    """The result of `project.open`: the project's state, with the open's warnings."""

    started_revision: int = 0  # the document revision the job started from: the previous project's (T-163)


# --- job.* (T-163): cancel a long request, and its progress -----------------------------------------------


class JobCancelParams(msgspec.Struct, frozen=True):
    job_id: JobId


class JobCancelResult(msgspec.Struct, frozen=True):
    cancelled: bool  # false when no request of this connection runs under the id: it has ended, or never ran


class JobProgressEvent(msgspec.Struct, frozen=True):
    job_id: str
    phase: str  # a stable word: "reading", "sources", "storing", "computing" (kinematics.compute)
    done: int
    total: int | None = None  # null when the total is not known


class ProjectStateEvent(msgspec.Struct, frozen=True):
    project_id: str
    name: str
    path: str | None
    dirty: bool
    # the session's revision, raised by each completed change (F70). It is not the document's revision: that
    # one is `project.get`'s `revision`, and `document.changed` carries it (T-166 B1)
    session_revision: int
    epoch: int  # the session's project epoch, as ProjectInfoResult carries it (F72)
    by_you: bool  # true in the copy for the connection whose request made the change (F70)


# --- view.* (T-146, Part B: the live screenshot) ------------------------------------------------------------


class HistoryEntryDTO(msgspec.Struct, frozen=True):
    """One entry of the history journal (ADR 0013 §3). `applied` is true at or before the cursor."""

    seq: int
    label: str
    time: str  # ISO 8601, UTC
    origin: str  # "app" for now; "mcp" and "cli" come with their methods (ADR 0013 §9)
    applied: bool
    tracked: bool = True  # false for an untracked entry, which no command made and no step crosses (T-182)
    key: str = ""  # the message key of the step's name (T-315), empty when only the stored label names it
    args: dict[str, str | int | float] = {}  # the named values of `key`


HISTORY_PAGE_DEFAULT = 200
"""The entries `history.list` returns when no `limit` is given (T-182)."""
HISTORY_PAGE_MAX = 1000
"""The most entries one `history.list` returns."""


class HistoryListParams(msgspec.Struct, frozen=True):
    """One page of the journal: the entries before `before_seq` (or the latest), at most `limit` of them."""

    before_seq: int | None = None
    limit: int = HISTORY_PAGE_DEFAULT


class HistoryListResult(msgspec.Struct, frozen=True):
    entries: tuple[HistoryEntryDTO, ...]
    cursor: int  # the sequence number of the last applied entry; 0 when none is applied
    revision: int
    total: int = 0  # the entries in the whole journal; the page's first `seq` is the next page's `before_seq`


class HistoryGotoParams(msgspec.Struct, frozen=True):
    seq: int  # the entry that is the last applied one afterwards; 0 is before every entry


class HistoryStepResult(msgspec.Struct, frozen=True):
    """The answer to `history.undo` and `history.redo`: the new revision and cursor."""

    revision: int
    cursor: int


# --- variants, status, stages and property sets (T-167) ----------------------------------------------------


class EntitySetStatusParams(msgspec.Struct, frozen=True):
    ids: tuple[str, ...]
    status: str  # one of "existing", "new", "modified", "to_be_removed"


class EntitySetStageParams(msgspec.Struct, frozen=True):
    ids: tuple[str, ...]
    stage_id: str | None  # null makes the objects unstaged


class EntityIdsResult(msgspec.Struct, frozen=True):
    ids: tuple[str, ...]


class EntitySetPropsParams(msgspec.Struct, frozen=True):
    id: str
    props: dict[str, Any]  # {set: {key: value}}, the sets as `entity.props_schema` declares them


class EntityPropsResult(msgspec.Struct, frozen=True):
    id: str
    props: dict[str, Any]


class EntityPropsSchemaParams(msgspec.Struct, frozen=True):
    kind: str


class EntityGetParams(msgspec.Struct, frozen=True):
    id: str


class DesignObjectDTO(msgspec.Struct, frozen=True):
    """One design object's common columns (ADR 0014 §5), as the Inspector shows them (T-182)."""

    id: str
    kind: str
    variant_id: str
    lineage: str
    status: str | None
    stage_id: str | None
    props: dict[str, Any]  # {set: {key: value}}, as `entity.set_props` stored them; {} when none


class PropSetDTO(msgspec.Struct, frozen=True):
    name: str
    fields: tuple[str, ...]  # the declared keys; a free set declares none
    free: bool  # true for the free user properties, whose keys match `key_pattern`


class PropsSchemaResult(msgspec.Struct, frozen=True):
    kind: str
    sets: tuple[PropSetDTO, ...]
    user_max: int  # the most free user properties one object holds
    text_max: int  # the longest text value, in characters
    key_pattern: str  # the regular expression a free user property key matches


class StageDTO(msgspec.Struct, frozen=True):
    id: str
    name: str
    order: int  # the place in the list, from 0
    planned_start: str | None  # ISO date, YYYY-MM-DD
    planned_end: str | None
    note: str
    objects: int  # the design objects assigned to the stage


class StageCreateParams(msgspec.Struct, frozen=True):
    name: str
    planned_start: str | None = None
    planned_end: str | None = None
    note: str = ""


class StageUpdateParams(msgspec.Struct, frozen=True):
    id: str
    name: str | None = None  # None leaves the name
    planned_start: str | None | msgspec.UnsetType = msgspec.UNSET  # UNSET leaves it; null clears it
    planned_end: str | None | msgspec.UnsetType = msgspec.UNSET
    note: str | None = None


class StageReorderParams(msgspec.Struct, frozen=True):
    ids: tuple[str, ...]  # every stage, exactly once, in the new order


class StageDeleteParams(msgspec.Struct, frozen=True):
    id: str
    # the stage that takes over the objects of this one; null makes them unstaged;
    # absent refuses a stage in use
    reassign_to: str | None | msgspec.UnsetType = msgspec.UNSET


class StageDeleteResult(msgspec.Struct, frozen=True):
    id: str
    reassigned: int  # the design objects that were moved to the new stage or unstaged


class StageListResult(msgspec.Struct, frozen=True):
    stages: tuple[StageDTO, ...]


class AlignmentRangeDTO(msgspec.Struct, frozen=True):
    """An alignment's station range whose frame tables changed, to refetch (ADR 0007, `document.changed`)."""

    alignment_id: str
    station_start: float
    station_end: float


class DocumentChangedEvent(msgspec.Struct, frozen=True):
    """Sent after a change to the document: a command, an undo, a redo, or an untracked change. `full` means
    the change is not itemised, so a client reloads what it shows. `own` is true only in the copy of the
    connection whose request made the change (T-166 B1, decision 1): that connection's scene is updated by its
    own reply, so it never reloads for a base point the change moved."""

    revision: int
    added: tuple[str, ...] = ()
    changed: tuple[str, ...] = ()
    removed: tuple[str, ...] = ()
    sources: tuple[str, ...] = ()  # the sources whose cached tiles and meshes changed
    alignments: tuple[AlignmentRangeDTO, ...] = ()  # the station ranges to refetch (none in T-166 B1)
    tiles: tuple[str, ...] = ()  # the tile ids to refetch, as far as the change knows (none in T-166 B1)
    spans: tuple[SpanDTO, ...] = ()  # the changed spans of design edits, before and after (T-173)
    full: bool = False
    own: bool = False  # true for the requester's copy only (T-166 B1)


class ViewCaptureParams(msgspec.Struct, frozen=True):
    max_width: Annotated[int, msgspec.Meta(ge=320, le=3840)] = 1600  # a wider image is scaled down to it
    include_ui: bool = False  # false: the 3D view only; true: the whole app window


class ViewCaptureResult(msgspec.Struct, frozen=True):
    width: int
    height: int


class ViewCaptureRequestedEvent(msgspec.Struct, frozen=True):
    request_id: str  # unguessable; the app answers with it in `view.capture_result`
    max_width: int
    include_ui: bool


class ViewCaptureResultParams(msgspec.Struct, frozen=True):
    request_id: str
    part: int  # from 0, in order
    parts: int  # from 1 to 32: the PNG is sent in this many parts, each one blob `png` of at most 512 KiB
    # Set, the app cannot capture and says why: the part is part 0 of 1 and has no blob. The caller of
    # `view.capture` gets the code and message of that reason at once.
    failure: Literal["", "minimized", "no_image", "too_large"] = ""


class ViewCaptureAck(msgspec.Struct, frozen=True):
    """The empty answer to each part of a `view.capture_result`."""


# --- import.* -----------------------------------------------------------------------------------------


class ImportLandxmlParams(msgspec.Struct, frozen=True):
    path: str
    crs: str | None = None
    profile_idealised: bool = False  # True marks the vertical profile as idealised, not measured (T-137)
    job_id: JobId | None = None  # names the request for `job.cancel` and `job.progress` (T-163)


class ImportLandxmlResult(msgspec.Struct, frozen=True):
    alignments: tuple[AlignmentSummary, ...]
    started_revision: int = 0  # the document revision the job started from (T-163, ADR 0013 §5)


# --- import.inspect / import.run / source.* / plugins.list ----------------------------------------------
# Context-data import (ADR 0009): inspect a source, confirm the settings, import. The domain types of
# `coypu_model/sources.py` flattened into wire Structs.


class CorridorClipDTO(msgspec.Struct, frozen=True, tag_field="type", tag="corridor"):
    buffer_m: float
    alignment_ids: tuple[str, ...] = ()  # empty = every alignment in the project
    station_from: float | None = None  # only with exactly one alignment
    station_to: float | None = None


class BBoxClipDTO(msgspec.Struct, frozen=True, tag_field="type", tag="bbox"):
    min_e: float  # project CRS
    min_n: float
    max_e: float
    max_n: float


class ImportSettingsDTO(msgspec.Struct, frozen=True):
    horizontal_crs: str | None = None  # EPSG code, WKT or PROJ; None = the source's declared CRS
    vertical_crs: str | None = None  # recorded only; heights are not transformed in Phase 1
    coordinate_order: str = "auto"  # "auto" | "EN" | "NE"
    linear_unit_m: float = 1.0
    clip: CorridorClipDTO | BBoxClipDTO | None = None
    point_classes: tuple[int, ...] | None = None
    display_resolution_m: float | None = None
    nodata: float | None = None
    surface_model: bool = False  # a surface model (vegetation and buildings included), not bare ground (F57)
    layers: tuple[str, ...] | None = None  # GeoPackage only: the feature tables to read; None = every one
    height_attribute: str | None = None  # buildings (T-151): the height attribute; None = the usual names
    floors_attribute: str | None = None  # buildings (T-151): the storeys attribute; None = the usual names
    near_band_m: float = (
        NEAR_BAND_M  # vegetation (T-152): woodland within this band of a track is trees, 0..1000 m
    )
    tree_spacing_m: float = (
        TREE_SPACING_M  # vegetation (T-152): the spacing of the trees in a woodland, 3..30 m
    )
    drawing_unit_m: float | None = None  # DXF (T-183): metres per drawing unit; None = the file's $INSUNITS
    height_mode: str | None = None  # DXF (T-183): "file" | "drape" | "flat"; None = the default rule
    flat_height_m: float = 0.0  # DXF (T-183): the height at "flat"
    label_attribute: str | None = None  # DXF (T-183): the block attribute that labels a point; None = none
    arc_tolerance_m: float = 0.05  # DXF (T-183): the chord tolerance of flattened arcs, 0.001..1 m
    hidden_layers: tuple[str, ...] = ()  # DXF (T-183): the base-map layers the user hides
    # IFC models (T-226): where a model with no map conversion is placed, (E, N, H) in the import's CRS, and
    # its turn in degrees, counter-clockwise seen from above, about the vertical axis through its origin.
    insertion_point: tuple[float, float, float] | None = None
    insertion_rotation_deg: float = 0.0
    opacity: float | None = None  # imagery (T-259): 0..1; None = the default, 0.8 for an overlay, else 1
    # DXF (T-283): the drawing's move, (a, b, e0, n0), as `dxf.placement` answers it; None = no move
    placement: tuple[float, float, float, float] | None = None
    # a photogrammetric mesh (T-319): the file's up axis, "Y" or "Z"; None = Y for .glb, Z for .obj
    up_axis: str | None = None


class SourcePlaceDTO(msgspec.Struct, frozen=True):
    """How a photogrammetric mesh is placed (T-319), and where: east, north and height in the horizontal
    system of the request's `settings`, or without them in the file's own coordinates."""

    how: (
        str  # "offset": by the file `file` beside it; "own": by its coordinates; "insertion": by the settings
    )
    # the mesh's origin, or its middle for its own coordinates; null for an insertion without a point yet
    point: tuple[float, float, float] | None = None
    file: str | None = None


class ImportInspectParams(msgspec.Struct, frozen=True):
    path: str | None = None  # absolute; exactly one of `path`, `paths` and `provider`
    format_id: str | None = None  # None = sniffed
    paths: tuple[str, ...] | None = None  # absolute; several files of one format are one source
    provider: str | None = None  # an online provider id, e.g. "cuzk-dmr5g"; needs a project with a CRS
    query: dict[str, Any] | None = None  # the provider's request: `clip`, limits (see terrain-providers.md)
    # "terrain" | "imagery" | ...: with no format_id, only that kind's readers are tried. With `provider`, the
    # kind the estimate is for; None estimates each kind the provider supplies (T-154).
    kind: str | None = None
    # the import's settings as they stand: a photogrammetric mesh's `place` follows them (T-319)
    settings: ImportSettingsDTO | None = None
    job_id: JobId | None = None  # names the request for `job.cancel` and `job.progress` (T-163)


class ImportInspectResult(msgspec.Struct, frozen=True):
    format_id: str
    kind: str
    declared_crs: str | None
    extent: tuple[float, float, float, float] | None
    counts: dict[str, int]
    suggested_settings: ImportSettingsDTO
    licence_hint: str | None
    warnings: tuple[str, ...] = ()
    warning_refs: tuple[MessageRef, ...] = ()  # parallel to `warnings` (ADR 0019)
    # A guess from the file names (F53): a ČÚZK map-sheet code names its attribution. The client shows it
    # prefilled and editable; nothing is recorded unless `import.run` sends it back as `attribution`.
    attribution_hint: str | None = None
    started_revision: int = 0  # the document revision the job started from (T-163, ADR 0013 §5)
    schema: str | None = None  # the file's schema when its format has one, e.g. "IFC4X3_ADD2" (T-226)
    place: SourcePlaceDTO | None = None  # a photogrammetric mesh's (T-319)
    bytes: int = 0  # the files and the companions read beside them (T-312); 0 for an online source
    storage: str = "embedded"  # what `storage: "auto"` would choose; "online" for an online source (T-312)


class ImportRunParams(msgspec.Struct, frozen=True, kw_only=True):
    path: str | None = None  # absolute; exactly one of `path`, `paths` and `provider`
    paths: tuple[str, ...] | None = None  # absolute; several files of one format are one source
    provider: str | None = None  # an online provider id; its files are fetched into the provider cache
    query: dict[str, Any] | None = None  # the provider's request: `clip`, limits
    # "terrain" | "imagery" | "buildings" | "vegetation" | "water" | "basemap" | "models" | "pointcloud"
    # | "reality_mesh"
    kind: str
    settings: ImportSettingsDTO
    name: str | None = None
    format_id: str | None = None
    reimport_of: str | None = None  # a source_id of the same kind and format; keeps its GUIDs
    # File imports only (F53): recorded on the dataset when non-empty, else the reader's licence hint or
    # "unknown" and an empty attribution. A re-import without them keeps the previous dataset's values.
    attribution: str | None = None
    licence: str | None = None
    # File imports only (T-312, ADR 0032). "embedded" keeps the bytes in the project, "linked" the link;
    # "auto" links a source of more than 10 MB, and one that `reimport_of` names as a link.
    storage: str = "auto"
    # A linked file stays where it is ("in_place"), or is copied beside the project first ("beside", which
    # needs a saved project).
    place: str = "in_place"
    job_id: JobId | None = None  # names the request for `job.cancel` and `job.progress` (T-163)


class ChangedObjectDTO(msgspec.Struct, frozen=True):
    key: str  # the object's own source key
    id: str  # its GUID
    subclass: (
        str | None
    )  # a context object's subclass; "" for a terrain or imagery object; null when not known
    # Godot axes relative to the base point (x = E - E0, y = H - H0, z = -(N - N0)), float32;
    # null when not known
    anchor: tuple[float, float, float] | None


class ChangeReportWire(msgspec.Struct, frozen=True):
    added: tuple[ChangedObjectDTO, ...]  # at most 2 000 of each list; `truncated` says one was cut
    changed: tuple[ChangedObjectDTO, ...]
    removed: tuple[ChangedObjectDTO, ...]  # with the previous import's subclass and anchor
    added_count: int  # the counts are exact
    changed_count: int
    removed_count: int
    unchanged_count: int
    orphaned_count: int  # every override whose object is gone; they are dropped
    orphaned_overrides: tuple[str, ...]  # the GUIDs of at most 2 000 of them
    truncated: bool


class ImportRunResult(msgspec.Struct, frozen=True):
    source_id: str
    name: str
    effective_crs: str
    transformation: str
    transformation_accuracy_m: float | None
    added: int
    changed: int
    unchanged: int
    removed: int
    warnings: tuple[str, ...] = ()
    warning_refs: tuple[MessageRef, ...] = ()  # parallel to `warnings` (ADR 0019)
    changes: ChangeReportWire | None = None  # a re-import's change report; null for a new import (T-156)
    started_revision: int = 0  # the document revision the job started from (T-163, ADR 0013 §5)


class SourceChangesParams(msgspec.Struct, frozen=True):
    source_id: str


class SourceChangesResult(msgspec.Struct, frozen=True):
    changes: ChangeReportWire | None  # the source's last report; null when it has none


class ContextOverrideParams(msgspec.Struct, frozen=True):
    object_id: str  # the GUID of a context object
    hidden: bool = False
    height_m: float | None = None  # buildings only
    note: str = ""  # at most 200 characters


class ContextOverrideDTO(msgspec.Struct, frozen=True):
    object_id: str
    source_id: str
    hidden: bool
    height_m: float | None
    note: str


class ContextOverrideResult(msgspec.Struct, frozen=True):
    override: ContextOverrideDTO | None  # null when the call removed the object's override


class ContextOverridesParams(msgspec.Struct, frozen=True):
    source_id: str | None = None  # None lists every source's overrides


class ContextOverridesResult(msgspec.Struct, frozen=True):
    overrides: tuple[ContextOverrideDTO, ...] = ()


class BaseMapLayerInfo(msgspec.Struct, frozen=True):
    name: str  # the DXF layer's name
    colour: tuple[int, int, int]  # sRGB, from the layer's colour
    count: int  # the primitives on the layer: lines, points and texts
    hidden: bool  # true while the user hides the layer (source.update hidden_layers)


class SourceSummary(msgspec.Struct, frozen=True):
    id: str
    kind: str
    name: str
    format_id: str
    object_count: int
    imported_at: str
    attribution: str
    licence: str = ""
    surface_model: bool = False  # the source is a surface model: its heights are display terrain only (F57)
    available: bool = True  # False when a project file opened without the source's data (T-145)
    shown: bool = True  # T-157: false while the source is hidden
    resolution_m: float | None = None  # T-157: a terrain source's recorded resolution [m]; None otherwise
    read_only: tuple[str, ...] = ()  # T-157: the fields source.update refuses for this source
    unavailable_reason: str | None = None  # T-156 A2: why the source is not available; None while it is
    fetched_at: str | None = None  # T-156 A2: a provider source's newest response time, UTC, ISO 8601
    layers: tuple[BaseMapLayerInfo, ...] = ()  # T-183: a base map's DXF layers, by name; empty otherwise
    hidden_layers: tuple[str, ...] = ()  # T-183: a base map's hidden layers, as source.update set them
    opacity: float | None = None  # T-259: an imagery source's opacity as it is drawn, 0 to 1; None otherwise
    overlay: bool = False  # T-259: an imagery overlay (the cadastral map), blended over the other imagery


class SourceListResult(msgspec.Struct, frozen=True):
    sources: tuple[SourceSummary, ...]


class BaseMapGetParams(msgspec.Struct, frozen=True):
    source_id: str  # a base-map source of the project
    offset: int = 0  # the index of the first tile of the page, in the tile order (0 for the first page)
    max_bytes: int = 8 * 1024 * 1024  # the page's frame budget, 64 KiB to 15 MiB; a lone larger tile is alone


class BaseMapTileInfo(msgspec.Struct, frozen=True):
    """One tile's ranges in the blobs of `basemap.get`: the tile's vertices, segments, points and texts are
    the `count` entries from each `start`. Segment indices in `segments` are global vertex indices."""

    tx: int
    ty: int
    origin: tuple[float, float, float]  # Godot axes relative to the base point: the tile's south-west corner
    vertex_start: int
    vertex_count: int
    segment_start: int
    segment_count: int
    point_start: int
    point_count: int
    text_start: int
    text_count: int
    texts: tuple[str, ...]  # the strings of the tile's texts, in order


class BaseMapGetResult(msgspec.Struct, frozen=True):
    source_id: str
    height_mode: str  # "file" | "drape" | "flat": how the vertices were placed
    layers: tuple[BaseMapLayerInfo, ...]  # every layer, hidden ones included; a primitive names one by index
    tiles: tuple[BaseMapTileInfo, ...]
    warnings: tuple[str, ...] = ()
    warning_refs: tuple[MessageRef, ...] = ()  # parallel to `warnings` (ADR 0019)
    total_tiles: int = 0  # the tiles of the whole base map, in every page
    next_offset: int | None = None  # the `offset` of the next page; None on the last page


class SourceGetParams(msgspec.Struct, frozen=True):
    source_id: str


class SourceUpdateParams(msgspec.Struct, frozen=True):
    source_id: str
    name: str | None = None  # None = leave as it is
    attribution: str | None = None
    licence: str | None = None
    surface_model: bool | None = None
    shown: bool | None = None
    hidden_layers: tuple[str, ...] | None = None  # T-183: a base map's hidden layers; the others refuse it
    opacity: float | None = None  # T-259: an imagery source's opacity, 0 to 1; the others refuse it


class SourceRemoveParams(msgspec.Struct, frozen=True):
    source_id: str


class SourceRemoveResult(msgspec.Struct, frozen=True):
    source_id: str
    kind: str  # the removed source's kind: "terrain", "imagery", ...


class AlignmentUpdateParams(msgspec.Struct, frozen=True):
    alignment_id: str
    name: str | None = None
    profile_idealised: bool | None = None


class FileOriginDTO(msgspec.Struct, frozen=True, tag_field="type", tag="file"):
    paths: tuple[str, ...]  # the files' names in a project file; the full paths in the session
    sha256: tuple[str, ...]


class ProviderOriginDTO(msgspec.Struct, frozen=True, tag_field="type", tag="provider"):
    provider_id: str
    query: str  # canonical JSON of the request, defaults written out
    sha256: tuple[str, ...] = ()  # of every file the provider fetched


class ObjectRecordDTO(msgspec.Struct, frozen=True):
    key: str
    id: str
    content_hash: str


class SourceDatasetDTO(msgspec.Struct, frozen=True):
    id: str
    kind: str
    name: str
    format_id: str
    origin: FileOriginDTO | ProviderOriginDTO
    settings: ImportSettingsDTO
    declared_crs: str | None
    effective_crs: str
    transformation: str
    transformation_accuracy_m: float | None
    licence: str
    attribution: str
    imported_at: str
    tool_version: str
    objects: tuple[ObjectRecordDTO, ...]
    warnings: tuple[str, ...] = ()
    warning_refs: tuple[MessageRef, ...] = ()  # parallel to `warnings` (ADR 0019)
    resolution_m: float | None = None  # terrain: the declared resolution that orders the sources
    height_system: str | None = None  # of the source's heights (T-309); null when it names none
    height_warning: MessageRef | None = None  # set when that is not the project's system, or is not known


class PluginInfoDTO(msgspec.Struct, frozen=True):
    name: str
    group: str
    distribution: str
    version: str
    state: str  # "loaded" | "available" | "failed"
    error: str | None = None


class PluginsListResult(msgspec.Struct, frozen=True):
    plugins: tuple[PluginInfoDTO, ...]
    warnings: tuple[str, ...] = ()  # problems with the per-user config.toml
    warning_refs: tuple[MessageRef, ...] = ()  # parallel to `warnings` (ADR 0019)


# --- crs.search / import.formats -------------------------------------------------------------------------
# What the import dialog needs before it inspects anything: a CRS picker over the EPSG list, and the readers
# and providers with their suffixes, licences and default queries (T-136).


class CrsSearchParams(msgspec.Struct, frozen=True):
    query: str  # a code ("5514", "EPSG:5514") or words of a name ("krovak", "Křovák", "Bpv")
    limit: int = 20  # clamped to 1..200
    kind: str | None = None  # "projected" | "geographic" | "vertical" | "compound" | "horizontal"; "" = none


class CrsSearchEntryDTO(msgspec.Struct, frozen=True):
    code: str  # "EPSG:5514"
    name: str
    kind: str  # "projected" | "geographic" | "vertical" | "compound"
    area: str | None  # the area of use, as the PROJ database names it
    deprecated: bool


class CrsSearchResult(msgspec.Struct, frozen=True):
    results: tuple[CrsSearchEntryDTO, ...]


class ImportFormatReaderDTO(msgspec.Struct, frozen=True):
    format_id: str
    kinds: tuple[str, ...]  # "terrain" | "imagery" | ...
    suffixes: tuple[str, ...]  # lower case, with the dot: ".las", ".tif"
    available: bool = True  # False when the reader's optional dependency is not installed (T-226: ifc)


class ImportFormatProviderDTO(msgspec.Struct, frozen=True):
    provider_id: str
    title: str
    description: str  # one plain-language sentence: what the data is, its resolution, its coverage
    kinds: tuple[str, ...]
    licence: str
    attribution: str
    notices: tuple[str, ...]  # the licence's notices that go with the data; empty when there are none
    default_query: dict[str, Any]  # the query with its defaults written out; {} if it needs a project
    # T-156 B2: the scheme and host the provider fetches from, its own allow-listed host; "" for osm-overpass,
    # whose server the user chooses in Settings.
    server: str
    description_key: str = (
        ""  # T-315: the description's key in docs/protocol/messages.md; "" when it has none
    )


class ImportFormatsResult(msgspec.Struct, frozen=True):
    readers: tuple[ImportFormatReaderDTO, ...]
    providers: tuple[ImportFormatProviderDTO, ...]


# --- alignment.frame_table ------------------------------------------------------------------------------
# Result carries only metadata; the frame table itself rides the blobs (station, position, rotation, roll,
# pitch, cant_mm, curvature, gradient, elevation, segment_index) so the client streams it as typed arrays.


class AlignmentFrameTableParams(msgspec.Struct, frozen=True):
    alignment_id: str
    spacing_m: float = 1.0
    pivot: str | None = None
    station_from: float | None = (
        None  # a range of the table: its rows are those the whole table has in it (T-173)
    )
    station_to: float | None = None


class AlignmentFrameTableResult(msgspec.Struct, frozen=True):
    alignment_id: str
    row_count: int
    station_start: float
    station_end: float


# --- alignment.track_mesh --------------------------------------------------------------------------------
# Result carries only per-chunk metadata; geometry rides the blobs, four per (chunk_index, surface) pair --
# see the `alignment.track_mesh` BlobSpec descriptions below for the exact naming scheme.


class AlignmentTrackMeshParams(msgspec.Struct, frozen=True):
    alignment_id: str
    chunk_length_m: float = 250.0
    spacing_m: float = 1.0
    chunk_index: int | None = None  # None = all chunks
    metadata_only: bool = False  # True = every chunk's info, no blobs (the cheap "how many, and where?")
    # Several chunks in one reply, in ascending order (T-185); not together with chunk_index
    chunk_indices: list[int] | None = None


class TrackMeshChunkInfo(msgspec.Struct, frozen=True):
    chunk_index: int
    surface: str
    station_start: float
    station_end: float
    tile_origin: tuple[float, float, float]  # Godot axes, relative to the project base point
    vertex_count: int
    index_count: int


class AlignmentTrackMeshResult(msgspec.Struct, frozen=True):
    alignment_id: str
    chunks: tuple[TrackMeshChunkInfo, ...]
    # The station ranges of the junctions on this alignment (T-187): its rails are left out there, and so are
    # its sleepers, which the client places; the junction meshes take their place (`junction.mesh`)
    excluded: tuple[tuple[float, float], ...] = ()
    # The sleepers, fastenings and rails along the whole alignment, whichever chunks were asked for (T-279)
    ranges: tuple[TrackRangeDTO, ...] = ()


# --- alignment.ground_profile ----------------------------------------------------------------------------
# The ground line under the centreline, cut and fill per station from a formation template, and the volumes
# and no-ground spans between stations (T-137). The blobs carry one row per station; see
# docs/data-contracts/earthworks.md for the template, the sign rules and the flags.


class FormationTemplateDTO(msgspec.Struct, frozen=True):
    formation_width_m: float = 6.0  # at formation level, centred on the track axis
    formation_depth_m: float = 0.8  # rail top to formation level
    cut_slope: float = 1.5  # horizontal : vertical
    fill_slope: float = 1.5
    sample_spacing_m: float = 0.5  # across-track sampling for the areas
    max_half_width_m: float = 60.0  # how far a side looks for its daylight point


class GroundProfileParams(msgspec.Struct, frozen=True):
    alignment_id: str
    spacing_m: float = 10.0  # 1 m to 100 m
    station_from: float | None = None  # None = the alignment's start
    station_to: float | None = None  # None = the alignment's end
    template: FormationTemplateDTO | None = None  # None = the defaults


class StructurePierDTO(msgspec.Struct, frozen=True):
    """A pier of a bridge (T-195): its station, the deck soffit at its top and its foundation's foot (the
    ground less the foundation depth); null where there is no ground."""

    station: float
    top_h: float
    bottom_h: float | None = None
    ground_h: float | None = None


class StructureProfileDTO(msgspec.Struct, frozen=True):
    """A structure as the profile draws it (T-195, contract 5): every position from the backend's layout.
    `soffit` is the deck soffit line and `crown` the tunnel crown, as (station, height) points; `piers` are
    vertical lines; `abutments` and `portals` are their station ranges; `cleared` the range whose earthworks
    the structure removes; `low_cover` the runs a tunnel has too little cover over."""

    id: str
    kind: str  # "bridge", "tunnel", "culvert" or "wall"
    name: str
    s_from: float
    s_to: float
    cleared: tuple[float, float] | None = None
    soffit: tuple[tuple[float, float], ...] = ()
    piers: tuple[StructurePierDTO, ...] = ()
    abutments: tuple[tuple[float, float], ...] = ()
    portals: tuple[tuple[float, float], ...] = ()
    crown: tuple[tuple[float, float], ...] = ()
    low_cover: tuple[tuple[float, float], ...] = ()
    wall_top: tuple[tuple[float, float], ...] = ()  # (station, top height) of a wall
    flags: tuple[str, ...] = ()


class GroundProfileResult(msgspec.Struct, frozen=True):
    alignment_id: str
    row_count: int
    station_start: float
    station_end: float
    cut_volume_m3: float  # by average end area, never across a station with no ground
    fill_volume_m3: float
    no_ground_spans: tuple[
        tuple[float, float], ...
    ]  # [first, last] flag-1 station of each run with no ground
    terrain_revision: int  # the revision of the terrain the profile was computed on: the client's cache key
    template: FormationTemplateDTO  # the effective template, defaults included
    source_ids: tuple[str, ...]  # the terrain sources in precedence order: what `source` indexes
    source_names: tuple[str, ...]  # the dataset names, in the same order as `source_ids`
    attributions: dict[str, str]  # source id -> attribution, for each of `source_ids` that is in the project
    warnings: tuple[str, ...] = ()  # the terrain build's warnings, as `terrain.tiles` reports them
    warning_refs: tuple[MessageRef, ...] = ()  # parallel to `warnings` (ADR 0019)
    # "template", or "corridor" when a design's cut and fill come from its built corridor (T-179)
    basis: str = "template"
    # the structures on a design (T-195): flag 32 marks the stations whose earthworks they remove
    structures: tuple[StructureProfileDTO, ...] = ()


# --- alignment.bands -------------------------------------------------------------------------------------
# The bands under a longitudinal profile (T-175): the plan, vertical and cant elements, the VPIs, the ticks
# with the design and ground heights, and the chainage breaks, over a station range. Stations are absolute
# metres; every value is the evaluated alignment's own float64.


class AlignmentBandsParams(msgspec.Struct, frozen=True):
    alignment_id: str
    station_from: float | None = None  # None = the alignment's start
    station_to: float | None = None  # None = the alignment's end


class HorizontalBandDTO(msgspec.Struct, frozen=True):
    kind: str  # "line", "arc", "clothoid", "cubic_parabola" or "bloss"
    s0: float
    s1: float
    radius: float | None  # the arc's R, or the R a transition meets; None on a line
    a: float | None  # a clothoid's parameter A; None for any other element
    direction: str  # "left", "right" or "straight"


class VerticalBandDTO(msgspec.Struct, frozen=True):
    kind: str  # "grade", "parabola" or "circle"
    s0: float
    s1: float
    grade_permille: float | None  # a grade's rise over run in per mille; None on a curve
    radius: float | None  # a curve's radius; None on a grade


class VpiBandDTO(msgspec.Struct, frozen=True):
    station: float
    height: float


class CantBandDTO(msgspec.Struct, frozen=True):
    s0: float
    s1: float
    d0_mm: float
    d1_mm: float
    shape: str  # "linear" or "bloss"


class TickBandDTO(msgspec.Struct, frozen=True):
    station: float
    design_height: float
    ground_height: float | None  # None where no ground lies under the centreline


class ChainageBreakDTO(msgspec.Struct, frozen=True):
    station: float  # absolute metres
    back: float  # the displayed chainage before the break
    ahead: float  # and after it


class StructureBandDTO(msgspec.Struct, frozen=True):
    """One structure of the Structures row (T-195): its kind, name and range."""

    id: str
    kind: str
    name: str
    s0: float
    s1: float
    flags: tuple[str, ...] = ()


class AlignmentBandsResult(msgspec.Struct, frozen=True):
    alignment_id: str
    revision: int  # the document revision the bands were computed from
    terrain_revision: int  # the terrain the ground heights were sampled on
    station_from: float
    station_to: float
    horizontal: tuple[
        HorizontalBandDTO, ...
    ]  # each plan element overlapping the range, whole, in station order
    vertical: tuple[VerticalBandDTO, ...]  # each grade and vertical curve overlapping the range, whole
    vpis: tuple[VpiBandDTO, ...]  # the VPIs inside the range
    cant: tuple[CantBandDTO, ...]  # each interval of the cant profile overlapping the range
    ticks: tuple[TickBandDTO, ...]  # every 100 m and every element boundary inside the range
    chainage_breaks: tuple[ChainageBreakDTO, ...] = ()  # a design's breaks; none for an import
    structures: tuple[StructureBandDTO, ...] = ()  # the Structures row (T-195), in station order


# --- terrain.tiles / terrain.tile ------------------------------------------------------------------------
# Display heightfield tiles (T-132): list a level, then fetch tiles one at a time (the F18 paging pattern).
# See docs/data-contracts/terrain-tiles.md.


class TerrainTilesParams(msgspec.Struct, frozen=True):
    level: int = 0  # 0 to 4; edge 512 m * 2**level


class TerrainTileInfo(msgspec.Struct, frozen=True):
    level: int
    ix: int
    iy: int
    edge_m: float
    tile_origin: tuple[
        float, float, float
    ]  # Godot axes, relative to the base point; y = minimum valid height
    valid_fraction: float


class TerrainTilesResult(msgspec.Struct, frozen=True):
    level: int
    revision: int
    tiles: tuple[TerrainTileInfo, ...]
    warnings: tuple[str, ...] = ()  # sources skipped, and the height step at each seam between sources
    warning_refs: tuple[MessageRef, ...] = ()  # parallel to `warnings` (ADR 0019)
    source_ids: tuple[
        str, ...
    ] = ()  # the sources in precedence order, finest first: what `source_index` indexes


class TerrainTileParams(msgspec.Struct, frozen=True):
    level: int
    ix: int
    iy: int
    revision: int  # from the `terrain.tiles` that listed this tile


class TerrainTileResult(msgspec.Struct, frozen=True):
    level: int
    ix: int
    iy: int
    edge_m: float
    tile_origin: tuple[float, float, float]
    valid_fraction: float
    revision: int
    source_ids: tuple[str, ...] = ()  # the sources in precedence order for this revision


# --- context.tiles / context.tile ------------------------------------------------------------------------
# Context features (T-150): buildings, vegetation and water bodies, grouped on the level-0 tile grid (512 m)
# by the anchor point of each feature, and draped on the bare-ground terrain.


class ContextTilesParams(msgspec.Struct, frozen=True):
    kind: str | None = None  # "buildings" | "vegetation" | "water"; None = every context kind


class ContextTileInfo(msgspec.Struct, frozen=True):
    tx: int
    ty: int
    kind: str
    features: int  # the features whose anchor lies in this tile
    vertices: int  # their vertices
    # Changes whenever the tile's mesh would: its feature ids, their sources' generations, the terrain
    # revision and the base point. The client refetches a tile only when its digest changes.
    # (T-155, decision 5)
    digest: str
    origin: tuple[float, float, float]  # the origin `context.mesh` and `context.tile` send, Godot axes
    # The horizontal bounds of the tile's members: four numbers, min x, min z, max x, max z, in metres, in
    # Godot axes relative to the base point (z = -(N - N0)), the frame of `origin`. The members of a wood, a
    # row or a lake can reach past the tile's square (T-155 Part B).
    extent: tuple[float, float, float, float]
    edge_m: float  # the tile's edge in metres


class ContextTilesResult(msgspec.Struct, frozen=True):
    tiles: tuple[ContextTileInfo, ...] = ()


class ContextTileParams(msgspec.Struct, frozen=True):
    kind: str  # "buildings" | "vegetation" | "water"
    tx: int
    ty: int


class ContextFeatureInfo(msgspec.Struct, frozen=True):
    id: str  # the feature's GUID
    source_id: str
    subclass: str  # e.g. "building", "wood", "river"; "" for a file layer the user chose
    geometry: str  # "point" | "line" | "polygon"
    parts: int  # the parts (lines, points, or rings) of the feature
    polygons: int  # the polygons of a polygon feature, 0 otherwise
    draped: bool  # false when some vertex lies outside the terrain: its height is the base point's


class ContextTileResult(msgspec.Struct, frozen=True):
    kind: str
    tx: int
    ty: int
    origin: tuple[float, float, float]  # Godot axes relative to the base point: the tile's south-west corner
    # the features in the order of the blobs: polygons first, then lines, then points, each group in its order
    features: tuple[ContextFeatureInfo, ...] = ()


# --- context.mesh -------------------------------------------------------------------------------------------
# The baked geometry of one context kind on one tile (T-151, Part A): the kind's builder turns the draped
# features into surfaces, instance sets and one summary per object. A kind with no builder is refused.


class ContextMeshParams(msgspec.Struct, frozen=True):
    kind: str  # "buildings" | "vegetation" | "water" | "models"
    tx: int
    ty: int
    part: int = 0  # T-246: the part of a split models tile, 0 to `parts` - 1


class MeshSurfaceInfo(msgspec.Struct, frozen=True):
    name: str  # e.g. "walls", "roofs"
    material: str  # e.g. "building_wall"; the client maps it to a material
    vertices: int
    triangles: int


class InstanceSetInfo(msgspec.Struct, frozen=True):
    name: str
    model: str  # e.g. "tree_broadleaf"; the client maps it to a mesh
    count: int  # the instances


class ContextMeshResult(msgspec.Struct, frozen=True):
    kind: str
    tx: int
    ty: int
    origin: tuple[float, float, float]  # Godot axes relative to the base point: the tile's south-west corner
    surfaces: tuple[MeshSurfaceInfo, ...] = ()
    instances: tuple[InstanceSetInfo, ...] = ()
    objects: tuple[dict[str, Any], ...] = ()  # one summary per object, in the order of each surface's ranges
    skipped: int = 0  # the features the builder did not turn into geometry
    roofless: int = 0  # the objects whose roof could not be made; their walls are kept
    thinned: bool = False  # the tile's trees were cut to the cap of MAX_TREES_PER_TILE (vegetation, T-152)
    part: int = 0  # T-246: which part of the tile this answer is
    parts: int = 1  # T-246: how many parts the tile is answered in; more than 1 only for a dense models tile


# --- imagery.tiles / imagery.tile ------------------------------------------------------------------------
# Imagery display tiles (T-134): an orthophoto, or shaded relief where there is none, composed on the terrain
# tile grid. List a level, then fetch the listed tiles one at a time.
# See docs/data-contracts/imagery-tiles.md.


class ImageryTilesParams(msgspec.Struct, frozen=True):
    level: int = 0  # 0 to 4, as `terrain.tiles`


class ImageryTileInfo(msgspec.Struct, frozen=True):
    level: int
    ix: int
    iy: int
    edge_m: float
    source_ids: tuple[str, ...] = ()  # the imagery sources whose bounds meet the tile, in precedence order


class ImageryTilesResult(msgspec.Struct, frozen=True):
    level: int
    revision: int  # changes when the imagery or the terrain sources change
    terrain_revision: int  # the terrain revision this imagery was composed against
    tiles: tuple[ImageryTileInfo, ...]  # the terrain tiles of the level, one entry each
    attributions: dict[str, str]  # source id -> attribution, for every imagery and terrain source
    notices: dict[str, tuple[str, ...]]  # source id -> licence notices that must be shown with it
    warnings: tuple[str, ...] = ()
    warning_refs: tuple[MessageRef, ...] = ()  # parallel to `warnings` (ADR 0019)


class ImageryTileParams(msgspec.Struct, frozen=True):
    level: int
    ix: int
    iy: int
    revision: int  # from the `imagery.tiles` that listed this tile


class ImageryTileResult(msgspec.Struct, frozen=True):
    level: int
    ix: int
    iy: int
    edge_m: float
    revision: int
    width: int = 512
    height: int = 512
    has_alpha: bool = False  # true when the `alpha` blob is present
    source_ids: tuple[str, ...] = ()  # imagery sources that won a pixel, then "relief" if relief filled any
    complete: bool = True  # false when a streamed tile was missing: the tile is not kept, ask again


# --- alignment.envelope ----------------------------------------------------------------------------------
# Writes a corridor buffer polygon (GeoJSON or Shapefile, by the suffix of `path`) and returns metadata only.


class AlignmentEnvelopeParams(msgspec.Struct, frozen=True):
    path: str  # absolute output file outside the repository; the suffix decides the format
    buffer_m: float = 250.0
    alignment_ids: list[str] | None = None  # None = every alignment in the project
    station_from: float | None = None
    station_to: float | None = None
    epsg: int | None = None  # None = 4326 for GeoJSON, the project CRS for Shapefile
    cap: str = "round"
    overwrite: bool = False  # True = replace existing output files (every Shapefile part)


class AlignmentEnvelopeResult(msgspec.Struct, frozen=True):
    files: list[str]
    epsg: int
    area_m2: float
    vertex_count: int
    bounds: list[float]


# --- catalogue.* / vehicle DTOs -------------------------------------------------------------------------
# `VehicleSpec`/`CarSpec`/`VehicleDynamics`/`TractionBand` (coypu_kinematics/vehicle.py) flattened into wire
# Structs -- domain objects never cross the boundary (T-114 DTO discipline).


class TractionBandDTO(msgspec.Struct, frozen=True):
    v_bottom_ms: float
    v_top_ms: float
    b0: float
    b1: float
    b2: float


class VehicleDynamicsDTO(msgspec.Struct, frozen=True):
    mass_t: float
    rotating_mass_factor: float
    max_speed_ms: float
    brake_decel_ms2: float
    max_tractive_force_kn: float | None = None
    davis_a: float | None = None
    davis_b: float | None = None
    davis_c: float | None = None
    traction_bands: tuple[TractionBandDTO, ...] = ()


class CarSpecDTO(msgspec.Struct, frozen=True):
    name: str
    length_m: float
    width_m: float
    height_m: float
    floor_height_m: float
    bogie_pivot_distance_m: float
    bogie_wheelbase_m: float
    wheel_diameter_m: float
    mesh: str | None = None
    color: str = "#808080"
    look: str = ""
    cab_ends: str = ""
    pantographs: int | None = None
    livery: str = ""


class VehicleSpecDTO(msgspec.Struct, frozen=True):
    key: str
    name: str
    mode: str
    gauge_mm: float
    cars: tuple[CarSpecDTO, ...]
    coupling_gap_m: float = 0.0
    aliases: tuple[str, ...] = ()
    dynamics: VehicleDynamicsDTO | None = None
    provenance: str = ""


class CatalogueVehiclesResult(msgspec.Struct, frozen=True):
    vehicles: tuple[VehicleSpecDTO, ...]


# --- trainset.* -------------------------------------------------------------------------------------------
# The assembled consist, cars already resolved and flattened front to back. No poses: ADR 0007 puts posing
# in the client; T-112's backend chain (`domain.kinematics.trainset`) is a reference only.


class TrainsetSummary(msgspec.Struct, frozen=True):
    trainset_id: str
    spec_key: str
    name: str
    mode: str
    car_count: int
    length_m: float


class TrainsetDTO(msgspec.Struct, frozen=True):
    trainset_id: str
    spec_key: str
    name: str
    mode: str
    gauge_mm: float
    coupling_gap_m: float
    length_m: float
    cars: tuple[CarSpecDTO, ...]


class TrainsetGetParams(msgspec.Struct, frozen=True):
    trainset_id: str


class TrainsetCreateParams(msgspec.Struct, frozen=True):
    spec_key: str
    units: int = 1
    name: str = ""


class TrainsetSetLiveryParams(msgspec.Struct, frozen=True):
    """T-310: `livery` is `band`, `sweep`, `halves`, `ribbon`, `lined` or `slats`; an empty text gives every
    car the usual livery of its look."""

    trainset_id: str
    livery: str


# --- run.* ------------------------------------------------------------------------------------------------


class StopDTO(msgspec.Struct, frozen=True):
    station_m: float
    dwell_s: float
    name: str = ""
    stop_id: str = ""
    patterns: tuple[str, ...] = ()
    arrive_s: float | None = None  # T-149: set by run.get only, on the run's time axis
    depart_s: float | None = None


class RunSummary(msgspec.Struct, frozen=True):
    run_id: str
    name: str
    alignment_id: str | None
    trainset_id: str | None
    direction: int
    station_start: float
    station_end: float
    duration_s: float
    sample_count: int
    stop_count: int
    warnings: tuple[str, ...] = ()
    warning_refs: tuple[MessageRef, ...] = ()  # parallel to `warnings` (ADR 0019)
    # An imported run: attached to a design that has changed since the attachment, or whose design is gone.
    # A computed run: the document is at another history position than the one its compute read (T-200).
    stale: bool = False
    origin: str = "imported"  # "imported", or "computed" by `kinematics.compute` (T-170 B2)
    revision: int | None = None  # a computed run: the document revision its compute read; null when imported
    # T-255: with the alignment, the trainset and the direction, a computed run's identity. A COYPU archive's
    # imported run has its vehicle's tier (else the archive's design tier) and the archive's active pattern;
    # a run imported from a CSV has neither.
    tier: str | None = None  # TTP, I100, I130, I150 or K
    pattern: str | None = None  # the stopping pattern of its stops: Os, Sp or Ex


class RunListResult(msgspec.Struct, frozen=True):
    runs: tuple[RunSummary, ...]


class RunGetParams(msgspec.Struct, frozen=True):
    run_id: str
    dt: float = 0.05


class RunGetResult(msgspec.Struct, frozen=True):
    run_id: str
    dt: float
    row_count: int
    duration_s: float
    direction: int
    stops: tuple[StopDTO, ...]
    stale: bool = False  # as `run.list` reports it
    origin: str = "imported"  # as `run.list` reports it
    revision: int | None = None  # as `run.list` reports it
    # T-328: the cant `cant_deficiency` was worked out with: "track", the track's own; "design", the one
    # designed for `cant_tier`, which the blob `cant` holds; "none", no cant. Null without that column.
    cant_source: str | None = None
    cant_tier: str | None = None


# --- kinematics.compute / speeds.get (T-170 B2) -------------------------------------------------------------
# The shared COYPU engines, run by the backend: the cant design and permissible speeds of every tier, and the
# vehicle runs of the asked tiers. Derived data: nothing is journalled, and it is stale while the document is
# at another history position than the one the compute read (T-200).


class KinematicsComputeParams(msgspec.Struct, frozen=True):
    alignment_id: str  # an alignment or an alignment design
    vehicle_ids: tuple[str, ...] | None = None  # trainset ids; null is every trainset of the project
    stops: tuple[StopDTO, ...] | None = None  # null is the project's stops
    tiers: tuple[str, ...] | None = None  # TTP, I100, I130, I150, K; null is the settings' design tier
    mode: str = "design"  # "design" or "asBuilt"
    job_id: JobId | None = None  # names the request for `job.cancel` and `job.progress` (T-163)
    directions: tuple[int, ...] | None = None  # T-255: 1 forward, -1 reverse; null is both
    pattern: str | None = None  # T-255: Os, Sp or Ex; null is the archive's active pattern, else Os


class SpeedTierSummary(msgspec.Struct, frozen=True):
    """One tier of the cant design. Its arrays are `count` values from `offset` in each `speeds.get` blob."""

    tier: str
    converged: bool  # false: the engine's descent stopped on its time budget, so the speeds are provisional
    iteration_count: int
    offset: int
    count: int


class KinematicsComputeResult(msgspec.Struct, frozen=True):
    alignment_id: str
    revision: int  # the document revision the compute read
    mode: str
    settings: str  # "defaults" (COYPU v0.4.0's) or "archive" (those of the imported .coypu archive)
    tiers: tuple[SpeedTierSummary, ...]
    runs: tuple[RunSummary, ...]
    cached: bool  # the same inputs were computed before, so the engines did not run again
    engine_s: float  # the seconds the adapter and the engines took in the child; 0 when cached
    child_s: float  # the seconds from starting the child to its decoded reply; 0 when cached
    warnings: tuple[str, ...] = ()
    warning_refs: tuple[MessageRef, ...] = ()  # parallel to `warnings` (ADR 0019)


class SpeedsGetParams(msgspec.Struct, frozen=True):
    alignment_id: str


class SpeedsGetResult(msgspec.Struct, frozen=True):
    alignment_id: str
    revision: int  # the document revision the compute read
    stale: bool  # the document is at another history position than the compute read (T-200)
    mode: str
    tiers: tuple[SpeedTierSummary, ...]
    warnings: tuple[str, ...] = ()
    warning_refs: tuple[MessageRef, ...] = ()  # parallel to `warnings` (ADR 0019)


# --- import.coypu / import.kinematics --------------------------------------------------------------------


class ImportCoypuParams(msgspec.Struct, frozen=True):
    path: str
    crs: str | None = None
    profile_idealised: bool = False  # True marks the vertical profile as idealised, not measured (T-137)
    job_id: JobId | None = None  # names the request for `job.cancel` and `job.progress` (T-163)


class CoypuLineDTO(msgspec.Struct, frozen=True):
    number: str
    name: str
    category: str


class ImportCoypuResult(msgspec.Struct, frozen=True):
    alignments: tuple[AlignmentSummary, ...]
    runs: tuple[RunSummary, ...]
    trainsets: tuple[TrainsetSummary, ...]
    stops: tuple[StopDTO, ...]
    format_version: int
    line: CoypuLineDTO | None
    warnings: tuple[str, ...] = ()
    warning_refs: tuple[MessageRef, ...] = ()  # parallel to `warnings` (ADR 0019)
    started_revision: int = 0  # the document revision the job started from (T-163, ADR 0013 §5)


class ImportKinematicsParams(msgspec.Struct, frozen=True):
    path: str
    alignment_id: str | None = None
    stops_path: str | None = None
    job_id: JobId | None = None  # names the request for `job.cancel` and `job.progress` (T-163)


class ImportKinematicsResult(msgspec.Struct, frozen=True):
    runs: tuple[RunSummary, ...]
    stops: tuple[StopDTO, ...]
    warnings: tuple[str, ...] = ()
    warning_refs: tuple[MessageRef, ...] = ()  # parallel to `warnings` (ADR 0019)
    started_revision: int = 0  # the document revision the job started from (T-163, ADR 0013 §5)


# --- method registry ------------------------------------------------------------------------------------
# The single source of truth for the method table (ADR 0003). `tools/gen_protocol_docs.py` renders
# `docs/protocol/ipc.md` from this; nothing generates into this file.


# --- alignment designs (T-173, ADR 0015) ------------------------------------------------------------------
# A design is authored by PIs and VPIs. Every field of these structs is in SI units: metres, radians for a
# deflection, millimetres for a cant. A transition kind is "none", "clothoid", "cubic_parabola" or "bloss".


class TransitionDTO(msgspec.Struct, frozen=True):
    kind: str
    length: float = 0.0


class PIDTO(msgspec.Struct, frozen=True):
    e: float
    n: float
    radius: float | None = None
    entry: TransitionDTO | None = None  # None: no entry transition
    exit: TransitionDTO | None = None
    locks: tuple[str, ...] = ()  # "position", "radius" and "transition_lengths"


class VPIDTO(msgspec.Struct, frozen=True):
    station: float
    height: float
    radius: float | None = None
    kind: str = "circular"  # a label for exchange: "circular" or "parabolic"
    derived: bool = False  # the derivation of a parallel track set the point, not the designer (T-309)


class RampDTO(msgspec.Struct, frozen=True):
    length: float | None = None  # None: follows the transition
    shape: str | None = None  # None, "linear" or "bloss"


class CurveCantDTO(msgspec.Struct, frozen=True):
    pi_index: int
    cant_mm: float
    ramp_in: RampDTO | None = None
    ramp_out: RampDTO | None = None


class ContinuesDTO(msgspec.Struct, frozen=True):
    """A design that continues from an end of a junction's generated leg (T-187): the leg's design id and
    which end, "start" or "end". `flag` is the key of why it could not be re-anchored to the leg, or None."""

    leg: str
    end: str = "end"
    flag: str | None = None


class GeneratedDTO(msgspec.Struct, frozen=True):
    """A junction's generated leg (T-187): the junction's id and the leg's key."""

    junction: str
    role: str


class DesignCreateParams(msgspec.Struct, frozen=True):
    name: str
    pis: tuple[PIDTO, ...]
    mode: str = "heavy_rail"
    vpis: tuple[VPIDTO, ...] = ()
    cant: tuple[CurveCantDTO, ...] = ()
    # T-187: the design starts at this end of a generated leg; its first PI must lie there within 1 mm
    continues: ContinuesDTO | None = None


class MovePIEdit(msgspec.Struct, frozen=True, tag_field="kind", tag="move_pi"):
    index: int
    e: float
    n: float


class InsertPIEdit(msgspec.Struct, frozen=True, tag_field="kind", tag="insert_pi"):
    index: int
    pi: PIDTO


class DeletePIEdit(msgspec.Struct, frozen=True, tag_field="kind", tag="delete_pi"):
    index: int


class SetRadiusEdit(msgspec.Struct, frozen=True, tag_field="kind", tag="set_radius"):
    index: int
    radius: float | None


class SetTransitionEdit(msgspec.Struct, frozen=True, tag_field="kind", tag="set_transition"):
    index: int
    entry: TransitionDTO | None = None  # None leaves the entry transition as it is
    exit: TransitionDTO | None = None


class MoveVPIEdit(msgspec.Struct, frozen=True, tag_field="kind", tag="move_vpi"):
    index: int
    station: float | None = None  # None leaves the value as it is
    height: float | None = None


class InsertVPIEdit(msgspec.Struct, frozen=True, tag_field="kind", tag="insert_vpi"):
    index: int  # 1 to the end VPI's index: the new VPI comes before the VPI now at `index`
    vpi: VPIDTO


class DeleteVPIEdit(msgspec.Struct, frozen=True, tag_field="kind", tag="delete_vpi"):
    index: int  # an inner VPI


class SetVerticalRadiusEdit(msgspec.Struct, frozen=True, tag_field="kind", tag="set_vertical_radius"):
    index: int
    radius: float | None


class SetCantEdit(msgspec.Struct, frozen=True, tag_field="kind", tag="set_cant"):
    pi_index: int
    cant_mm: float
    ramp_in: RampDTO | None = None
    ramp_out: RampDTO | None = None


DesignEdit = (
    MovePIEdit
    | InsertPIEdit
    | DeletePIEdit
    | SetRadiusEdit
    | SetTransitionEdit
    | MoveVPIEdit
    | InsertVPIEdit
    | DeleteVPIEdit
    | SetVerticalRadiusEdit
    | SetCantEdit
)
"""One edit of a design: a tagged union on `kind`, the edit kinds of ADR 0015 §6."""


class DesignEditParams(msgspec.Struct, frozen=True):
    design_id: str
    edit: DesignEdit
    keep_chainage: bool | None = None  # None: on for an existing or modified design, off for a new one


class DesignCreateResult(msgspec.Struct, frozen=True):
    design_id: str
    revision: int
    status: str
    warnings: tuple[IssueDTO, ...] = ()
    warning_refs: tuple[MessageRef, ...] = ()  # parallel to `warnings` (ADR 0019)
    checks: ChecksDTO | None = None  # the live checks on the command's span (T-189)


class DesignDeriveParams(msgspec.Struct, frozen=True):
    alignment_id: str
    pos_tol_m: float | None = None
    sta_tol_m: float | None = None
    sta_rel: float | None = None
    h_tol_m: float | None = None


class DerivationDTO(msgspec.Struct, frozen=True):
    max_position_m: float | None  # None when a deviation is not finite
    max_station_m: float | None
    max_height_m: float | None
    max_cant_mm: float | None
    station_drift_m: float
    unrepresented: tuple[str, ...] = ()  # the sentences of the elements a PI design cannot express
    element_report: tuple[str, ...] = ()  # the element lines outside the tolerance
    notes: tuple[str, ...] = ()
    tolerance_m: float | None = None  # the position tolerance the derivation was made with (T-256)


class DesignDeriveResult(msgspec.Struct, frozen=True):
    stored: bool  # False when the import cannot be represented: nothing was stored
    report: DerivationDTO
    design_id: str | None = None
    revision: int | None = None
    status: str | None = None
    checks: ChecksDTO | None = None  # the live checks on the command's span (T-189)


class DesignEditResult(msgspec.Struct, frozen=True):
    design_id: str
    revision: int
    status: str
    span: SpanDTO
    keep_chainage: bool
    warnings: tuple[IssueDTO, ...] = ()
    warning_refs: tuple[MessageRef, ...] = ()  # parallel to `warnings` (ADR 0019)
    # The span of every alignment the command changed: the edited design's, then each derived track that was
    # regenerated with it (T-178). Empty when nothing changed.
    spans: tuple[SpanDTO, ...] = ()
    checks: ChecksDTO | None = None  # the live checks on the command's span (T-189)


class DesignDeleteParams(msgspec.Struct, frozen=True):
    design_id: str


class DesignDeleteResult(msgspec.Struct, frozen=True):
    design_id: str
    revision: int
    checks: ChecksDTO | None = None  # the live checks on the command's span (T-189)


class DesignPreviewParams(msgspec.Struct, frozen=True):
    design_id: str
    edit: DesignEdit
    seq: int  # the client's sequence number: a newer preview of the same design supersedes this one
    step_m: float = 1.0


class DesignPreviewResult(msgspec.Struct, frozen=True):
    """A preview's readouts and issues. `superseded` is true when a newer preview of the same design arrived
    first: then nothing else is set. The ghost is in the `station`, `position` (Godot axes, relative to the
    project base point) and `profile` blobs; it is empty when the edit is refused (`feasible` is false)."""

    seq: int
    superseded: bool = False
    feasible: bool = True
    issues: tuple[IssueDTO, ...] = ()
    span: SpanDTO | None = None
    length_m: float | None = None  # the alignment's length after the edit
    delta_m: float | None = None
    radius_m: float | None = None  # R of the edited curve, after the edit
    clothoid_a_m: float | None = None  # A = sqrt(R L) of the edited curve's clothoid entry, where it has one
    deflection_rad: float | None = None  # the deflection angle at the edited PI
    grade_in: float | None = None  # rise over run before the edited VPI
    grade_out: float | None = None  # and after it
    vertical_curve_m: float | None = None  # the length of the edited VPI's vertical curve


class DesignGetParams(msgspec.Struct, frozen=True):
    design_id: str


class PIInfoDTO(msgspec.Struct, frozen=True):
    index: int
    station_m: float  # the vertex's station (exact at an angle point, approximate at a curve)
    deflection_rad: float
    t1_m: float
    t2_m: float
    ts_m: float
    sc_m: float
    cs_m: float
    st_m: float


class VPIInfoDTO(msgspec.Struct, frozen=True):
    index: int
    station_m: float
    height_m: float
    grade_in: float | None  # None at the start VPI
    grade_out: float | None  # None at the end VPI
    curve_start_m: float | None  # None when the VPI has no vertical curve
    curve_end_m: float | None


class DesignGetResult(msgspec.Struct, frozen=True):
    """A design and its derived values, from the cached evaluation. `pi_position` (a blob, float32, Godot axes
    relative to the project base point) holds one row per PI."""

    design_id: str
    revision: int
    status: str
    keep_chainage_default: bool
    name: str
    mode: str
    base_mm: float
    pis: tuple[PIDTO, ...]
    vpis: tuple[VPIDTO, ...]
    cant: tuple[CurveCantDTO, ...]
    pi_info: tuple[PIInfoDTO, ...]
    vpi_info: tuple[VPIInfoDTO, ...]
    issues: tuple[IssueDTO, ...] = ()
    derived: DerivedDTO | None = None  # set for a derived parallel track (T-178)
    generated: GeneratedDTO | None = None  # set for a junction's generated leg (T-187)
    continues: ContinuesDTO | None = None  # set for a design that continues from a leg (T-187)
    line_speed_kmh: float | None = None  # the design's line speed (T-190); null when it has none
    category: str | None = None  # the track category the checks read (T-285); null when it has none
    station_ranges: tuple[tuple[float, float], ...] = ()  # the ranges in a station, [from, to] in m (T-285)
    section_regions: tuple[SectionRegionDTO, ...] = ()  # the regions `section.assign` set (T-180)


# --- derived parallel tracks (T-178, ADR 0015 §8) ---------------------------------------------------------


class WideningRowDTO(msgspec.Struct, frozen=True):
    max_radius_m: float  # the row applies to curves whose reference radius is at most this
    e_m: float  # the widening added to the spacing in those curves


class SpacingOverrideDTO(msgspec.Struct, frozen=True):
    station_from: float  # reference stations [m]
    station_to: float
    d: float


class CantOverrideDTO(msgspec.Struct, frozen=True):
    pi_index: int
    cant_mm: float


class SpacingRuleDTO(msgspec.Struct, frozen=True):
    """How far a derived track lies from its reference: `d` on straights, plus the widening of the row with
    the smallest `max_radius_m` at or above a curve's reference radius. `overrides` (station ranges with their
    own spacing) are refused for now. `cant` overrides the cant copied from the reference, per curve."""

    d: float
    widening: tuple[WideningRowDTO, ...] = ()
    overrides: tuple[SpacingOverrideDTO, ...] = ()
    cant: tuple[CantOverrideDTO, ...] = ()


class ParallelExtentDTO(msgspec.Struct, frozen=True):
    """The reference stations a partial derived track covers (T-244): its ends lie on reference straights, at
    least 50 m apart, inside the reference's range."""

    station_from: float  # reference stations [m], absolute
    station_to: float


class DerivedDTO(msgspec.Struct, frozen=True, omit_defaults=True):
    """What a derived track follows. `reference_id` is None when its reference is not in the variant. `extent`
    is None for the whole length of the reference (T-244) and is then left out of the wire. `outdated_mm` is
    how far the heights of a track an earlier version derived are from those of today's derivation, left out
    when they agree (T-309); `design.set_spacing_rule` with the same rule derives it again."""

    reference_id: str | None
    side: int  # +1 left of the reference's direction of travel, -1 right
    rule: SpacingRuleDTO
    extent: ParallelExtentDTO | None = None
    outdated_mm: float | None = None


class DesignAddParallelParams(msgspec.Struct, frozen=True):
    reference_id: str
    side: int  # +1 left of the reference's direction of travel, -1 right
    rule: SpacingRuleDTO | None = None  # None: the project template's spacing and widening (T-176)
    name: str | None = None  # None: the reference's name with the side
    extent: ParallelExtentDTO | None = None  # None: the whole length of the reference (T-244)


class DesignAddParallelResult(msgspec.Struct, frozen=True):
    design_id: str
    revision: int
    status: str
    warnings: tuple[IssueDTO, ...] = ()
    warning_refs: tuple[MessageRef, ...] = ()  # parallel to `warnings` (ADR 0019)
    checks: ChecksDTO | None = None  # the live checks on the command's span (T-189)


class DesignParallelDefaultResult(msgspec.Struct, frozen=True):
    """The spacing rule `design.add_parallel` takes when it is given none: the project template's track
    spacing and widening table. `rule` is None when there is no default, and `missing` then says why, keyed
    (`design.parallel.no_template` or `design.parallel.no_track_spacing`) with its sentence."""

    template: str | None = None  # the name of the project's template; None when it was made without one
    rule: SpacingRuleDTO | None = None
    missing: MessageRef | None = None


class DesignSetSpacingRuleParams(msgspec.Struct, frozen=True):
    design_id: str
    rule: SpacingRuleDTO


class DesignSetSpacingRuleResult(msgspec.Struct, frozen=True):
    design_id: str
    revision: int
    status: str
    warnings: tuple[IssueDTO, ...] = ()
    warning_refs: tuple[MessageRef, ...] = ()  # parallel to `warnings` (ADR 0019)
    spans: tuple[SpanDTO, ...] = ()  # the derived track's span, then each track derived from it
    checks: ChecksDTO | None = None  # the live checks on the command's span (T-189)


class DesignSetParallelExtentParams(msgspec.Struct, frozen=True):
    """A derived track's extent set, or cleared (None: the whole length of its reference), as one undoable
    command (T-244)."""

    design_id: str
    extent: ParallelExtentDTO | None


class DesignSetParallelExtentResult(msgspec.Struct, frozen=True):
    design_id: str
    revision: int
    status: str
    warnings: tuple[IssueDTO, ...] = ()
    warning_refs: tuple[MessageRef, ...] = ()  # parallel to `warnings` (ADR 0019)
    spans: tuple[SpanDTO, ...] = ()  # the derived track's span, then each track derived from it
    checks: ChecksDTO | None = None  # the live checks on the command's span (T-189)


class DesignDetachParams(msgspec.Struct, frozen=True):
    design_id: str


class DesignDetachResult(msgspec.Struct, frozen=True):
    design_id: str
    revision: int
    checks: ChecksDTO | None = None  # the live checks on the command's span (T-189)


class DesignSetLineSpeedParams(msgspec.Struct, frozen=True):
    design_id: str
    line_speed_kmh: float | None  # above 0 and at most 400 km/h; null: the design has no line speed


class DesignSetLineSpeedResult(msgspec.Struct, frozen=True):
    design_id: str
    revision: int
    line_speed_kmh: float | None
    checks: ChecksDTO | None = None  # the live checks on the whole design (T-189)


class DesignSetTrackUseParams(msgspec.Struct, frozen=True):
    design_id: str
    category: str | None = None  # "main", "regional", "siding" or "tram"; null: the design has none
    station_ranges: tuple[tuple[float, float], ...] = ()  # the ranges in a station, [from, to] in m


class DesignSetTrackUseResult(msgspec.Struct, frozen=True):
    design_id: str
    revision: int
    category: str | None
    station_ranges: tuple[tuple[float, float], ...] = ()  # in station order, those that meet joined
    checks: ChecksDTO | None = None  # the live checks on the whole design (T-189)


class DesignReferenceStationParams(msgspec.Struct, frozen=True):
    design_id: str  # a derived track
    stations: tuple[float, ...]  # the derived track's stations; the reference's when `inverse`
    inverse: bool = False


class DesignReferenceStationResult(msgspec.Struct, frozen=True):
    """For each station, the station of the nearest point on the other track and the signed distance to it
    (left of the other track's direction of travel positive)."""

    design_id: str
    reference_id: str
    stations: tuple[float, ...]
    offsets: tuple[float, ...]


class DesignExportParams(msgspec.Struct, frozen=True):
    design_ids: tuple[str, ...]
    path: str
    krovak_tokens: str = "positive"  # or "negative"; COYPU reads only the positive ones


class DesignExportResult(msgspec.Struct, frozen=True):
    path: str
    design_count: int
    station_equations: int
    warnings: tuple[str, ...] = ()
    warning_refs: tuple[MessageRef, ...] = ()  # parallel to `warnings` (ADR 0019)


# --- starting a design: templates, drawing and CSV (T-176) -------------------------------------------------


class TemplateDTO(msgspec.Struct, frozen=True):
    name: str  # the template's own name; the file's stem when the file does not load
    mode: str  # "" when the file does not load
    source: str  # "builtin" or "user"
    file: str  # the file's name, without its folder
    error: str | None = None  # "file:line:column: message" when the file does not load
    crs: str | None = None  # "EPSG:<n>", the CRS a project made from it takes by default
    tracks: int | None = None
    description: str = ""


class TemplateListResult(msgspec.Struct, frozen=True):
    templates: tuple[TemplateDTO, ...] = ()


class DesignCreateFromPointsParams(msgspec.Struct, frozen=True):
    name: str
    points: tuple[tuple[float, float], ...]  # (E, N) in the project CRS; the first and last are the ends
    template: str | None = None  # None: the template the project was made from, if any


class DesignImportCsvParams(msgspec.Struct, frozen=True):
    design_id: str | None = None  # None: a new design
    pis_path: str | None = None
    vpis_path: str | None = None
    keep_chainage: bool | None = None  # None: on for an existing or modified design, off for a new one


class DesignImportCsvResult(msgspec.Struct, frozen=True):
    design_id: str
    revision: int
    status: str
    created: bool
    pi_count: int
    vpi_count: int
    warnings: tuple[IssueDTO, ...] = ()
    warning_refs: tuple[MessageRef, ...] = ()  # parallel to `warnings` (ADR 0019)
    checks: ChecksDTO | None = None  # the live checks on the command's span (T-189)


class DesignExportCsvParams(msgspec.Struct, frozen=True):
    design_id: str
    pis_path: str | None = None
    vpis_path: str | None = None
    order: str | None = None  # "EN" or "NE"; None: the project CRS's own axis order


class DesignExportCsvResult(msgspec.Struct, frozen=True):
    pis_path: str | None
    vpis_path: str | None
    order: str
    warnings: tuple[str, ...] = ()
    warning_refs: tuple[MessageRef, ...] = ()  # parallel to `warnings` (ADR 0019)


# --- section.* / corridor.* (T-179) -------------------------------------------------------------------------
# Sections assigned to a design, the corridor swept along it, its surfaces and volumes.
# See docs/data-contracts/sections.md.


class SectionInfo(msgspec.Struct, frozen=True):
    name: str  # the file's `name`, or its file name when it could not be loaded
    source: str  # "builtin", "user" (the per-user sections folder) or "project" (held by the project only)
    section_ref: str | None  # the SHA-256 of the file's text: what `section.assign` names; None with `error`
    title: str = ""
    mode: str = ""  # heavy_rail | light_rail_tram | trolleybus | road_service
    roles: tuple[str, ...] = ()  # the target roles a region must bind
    parameters: tuple[str, ...] = ()  # the parameter names, in the file's order
    error: str | None = None  # `source:line:column: message` when the file could not be loaded
    # T-260: the names its points' targets give, which a region may bind to a line; those read for a level
    point_targets: tuple[str, ...] = ()
    level_targets: tuple[str, ...] = ()
    # T-266: where its parameters' values come from, by parameter name (the file's `sources:`)
    sources: dict[str, SourceDTO] = {}


class SectionListResult(msgspec.Struct, frozen=True):
    sections: tuple[SectionInfo, ...]


class ProfilePointDTO(msgspec.Struct, frozen=True):
    station: float  # absolute metres; a point outside its region counts too
    value: str  # an expression without names, with its unit, as a section file writes it: "1.7 m", "5 %"


class SectionRegionDTO(msgspec.Struct, frozen=True):
    station_from: float  # absolute metres
    station_to: float
    section_ref: str  # the SHA-256 `section.list` gives
    bindings: dict[str, str] = {}  # target role -> alignment id (an imported alignment or a design)
    parameter_overrides: dict[str, str] = {}  # parameter -> expression that replaces the file's own
    transition_m: float = 0.0  # blends the region before into this one over its first metres
    # T-260: what the daylight runs to: "stack", a terrain source id, or another design's finished surface
    daylight_surface: str = "stack"
    # T-320: parameter -> its values along the track, linear between the points and constant beyond them;
    # 1 to 200 points, stations strictly rising. A parameter is here or in `parameter_overrides`, never both
    parameter_profiles: dict[str, tuple[ProfilePointDTO, ...]] = {}


class SectionAssignParams(msgspec.Struct, frozen=True):
    design_id: str
    regions: tuple[SectionRegionDTO, ...]  # in station order; they replace the design's regions (none: clear)


class SectionAssignResult(msgspec.Struct, frozen=True):
    design_id: str
    revision: int
    regions: tuple[SectionRegionDTO, ...]
    # T-317: where a double-track region's other track is missing or lies elsewhere than the section declares
    notes: tuple[CorridorNoteDTO, ...] = ()


class SectionGetTextParams(msgspec.Struct, frozen=True):
    section_ref: str  # the SHA-256 `section.list` gives


class SectionParameterDTO(msgspec.Struct, frozen=True):
    name: str
    expression: str  # as typed in the file
    value: float  # in SI units
    unit: str  # the SI unit of `value`: "m" for a length, "" for a ratio


class SectionGetTextResult(msgspec.Struct, frozen=True):
    """A section's file as the project holds it, with its parameters as a form shows them (T-180)."""

    section_ref: str
    name: str
    title: str
    mode: str
    source: str  # "builtin", "user" or "project"
    read_only: bool  # a built-in section, or one the project does not hold: duplicate it to edit
    text: str
    parameters: tuple[SectionParameterDTO, ...]


class SectionUpdateParametersParams(msgspec.Struct, frozen=True):
    section_ref: str  # a section the project holds, not a built-in one
    values: dict[str, str]  # parameter -> expression text; only these lines of the file change


class SectionReplaceTextParams(msgspec.Struct, frozen=True):
    section_ref: str  # a section the project holds, not a built-in one
    text: str  # the whole new file; checked as `section.list` loads one before anything changes


class SectionDuplicateParams(msgspec.Struct, frozen=True):
    section_ref: str  # any section `section.list` gives, a built-in one included
    design_id: str | None = None  # when given, the design's regions that use the section use the copy


class SectionEditResult(msgspec.Struct, frozen=True):
    """A section's new text, stored in the project under its new SHA-256 (T-180). Every design region that
    named the old one names the new one; the old text leaves the project when nothing names it."""

    section_ref: str  # the new SHA-256
    previous_ref: str
    revision: int
    designs: tuple[str, ...]  # the designs whose regions now name `section_ref`
    text: str


class CorridorBuildParams(msgspec.Struct, frozen=True):
    design_id: str
    station_from: float | None = None  # None: the start of the first region
    station_to: float | None = None  # None: the end of the last region
    spacing_m: float = 1.0  # round displayed chainages, plus every key station
    # False: sections are spaced adaptively, at most 5 m where nothing changes (T-205 C); True: round
    # chainages of spacing_m everywhere, the 1 m build of the comparison tests
    uniform: bool = False
    job_id: JobId | None = None


class FillZoneVolumeDTO(msgspec.Struct, frozen=True):
    code: str
    fill_m3: float  # from the original ground
    fill_stripped_m3: float


class RegionVolumesDTO(msgspec.Struct, frozen=True):
    region: int  # the index into the design's regions
    station_from: float
    station_to: float
    cut_m3: float
    fill_m3: float
    topsoil_m3: float
    fill_stripped_m3: float = 0.0  # the fill down to the ground without its topsoil (T-322)
    zones: tuple[FillZoneVolumeDTO, ...] = ()  # the fill's zones, which sum to it


class CorridorVolumesDTO(msgspec.Struct, frozen=True):
    cut_m3: float  # by average end area, never across a section with no ground
    fill_m3: float
    topsoil_m3: float
    regions: tuple[RegionVolumesDTO, ...]
    no_ground_spans: tuple[tuple[float, float], ...]
    # [first, last] station of each run of sections a bridge or a tunnel clears (flag 32, T-195)
    structure_spans: tuple[tuple[float, float], ...] = ()
    fill_stripped_m3: float = 0.0  # the fill down to the ground without its topsoil (T-322)
    zones: tuple[FillZoneVolumeDTO, ...] = ()  # the fill's zones, which sum to it


class CorridorNoteDTO(msgspec.Struct, frozen=True):
    """A keyed note on a corridor (T-260): a point's target missing over a station range, or a daylight
    surface with no data. `message` is the English; the client shows it through `Messages`."""

    key: str
    message: str
    args: dict[str, str | float] = {}
    station_from: float | None = None
    station_to: float | None = None


class CorridorBuildResult(msgspec.Struct, frozen=True):
    design_id: str
    revision: int  # the document revision the corridor was built at
    section_count: int
    recomputed: int  # the sections this build computed; the others were reused (ADR 0013 §7)
    station_start: float
    station_end: float
    spacing_m: float
    codes: tuple[str, ...]  # the surface codes `corridor.surface_mesh` serves
    chunk_count: int
    volumes: CorridorVolumesDTO
    terrain_revision: int
    started_revision: int = 0
    # the chunks whose meshes this build changed (T-180): a client refetches only these; None when it built
    # without a previous corridor of the same request and terrain, so every chunk is new
    changed_chunks: tuple[int, ...] | None = None
    # the key of each chunk, in station order (T-205 B): `corridor.surface_mesh` takes a key as chunk_index
    chunk_keys: tuple[int, ...] = ()
    # T-260: each station range where a point's target is missing, once (`section.target_missing`), and where
    # a double-track region's other track is missing or lies elsewhere than declared (T-317)
    notes: tuple[CorridorNoteDTO, ...] = ()


class CorridorSectionParams(msgspec.Struct, frozen=True):
    design_id: str
    station: float


class SectionTargetDTO(msgspec.Struct, frozen=True):
    role: str
    station: float  # the station on the target where the section line crosses it
    offset: float  # along the section line, left positive
    height: float  # the target's track-plane centre height there


class SectionCutDTO(msgspec.Struct, frozen=True):
    """An object's cut at the station, in the section's plane (T-203 Part B): its id, the polygon of the cut
    as `(offset, height)` points, and whether it comes within the clearance of the gauge outline there."""

    id: str
    polygon: tuple[tuple[float, float], ...]
    infringes: bool


class SectionStructureDTO(msgspec.Struct, frozen=True):
    """A part of a structure the section cuts (T-262): the structure's id, name, kind and family name, the
    part's name (`deck`, `pier`, `abutment`, `lining`, `roof`, `floor`, `wall.L`, `wall.R`, `wall`, `panel`,
    `backfill`), its material code (`concrete`, `backfill`) and its closed polygon as `(offset, height)`
    points, left positive, the first point not repeated. `holes` are the polygons left out of it, given the
    same way: the inside of a tunnel's lining (T-294)."""

    id: str
    name: str
    kind: str
    family: str
    part: str
    material: str
    polygon: tuple[tuple[float, float], ...]
    holes: tuple[tuple[tuple[float, float], ...], ...] = ()


class SectionCableDTO(msgspec.Struct, frozen=True):
    """A part of the cables the section cuts (T-282): the id and name of its route or, for a cable,
    its own, its part (`trench`, `sand`, `tiles`, `tape`, `trough`, `lid`, `pipe`, `pole` or `cable`),
    its material code, a cable's system, and its closed polygon as `(offset, height)`
    points, left positive."""

    id: str
    name: str
    part: str
    material: str
    polygon: tuple[tuple[float, float], ...]
    system: str = ""


class SectionDrainageDTO(msgspec.Struct, frozen=True):
    """A part of the drainage the section cuts (T-330): the id and name of its node or link, its part
    (`ditch`, `lining`, `channel`, `cover`, `trench`, `filter`, `surround`, `pipe`, `bore`, `shaft`,
    `soakaway` or `headwall`), its material code, and its closed polygon as `(offset, height)` points, left
    positive."""

    id: str
    name: str
    part: str
    material: str
    polygon: tuple[tuple[float, float], ...]


class SectionAreaDTO(msgspec.Struct, frozen=True):
    """An area the section's file names (T-321), such as `ballast`: its code, its size at the station and its
    closed polygon as `(offset, height)` points, left positive, the first point not repeated."""

    code: str
    area_m2: float
    polygon: tuple[tuple[float, float], ...]


class CorridorSectionResult(msgspec.Struct, frozen=True):
    """One cross-section, in its own plane: offsets across (left positive) and absolute heights. A null height
    is a ground sample with no ground."""

    design_id: str
    station: float
    region: int
    section_ref: str
    transition: float  # the fraction of the way from the region before: 1 outside a transition
    roll: float  # the track plane's roll [rad]
    offset: tuple[float, ...]  # the points
    height: tuple[float, ...]
    code: tuple[str, ...]
    key: tuple[str, ...]
    plane: tuple[str, ...]  # "track" or "level", per point
    links: tuple[tuple[int, int], ...]  # point indices
    link_code: tuple[str, ...]
    daylight_offset: tuple[float | None, float | None]  # left, right; null where the side found no ground
    daylight_height: tuple[float | None, float | None]
    daylight_kind: tuple[str, str]
    ground_offset: tuple[float, ...]
    ground_height: tuple[float | None, ...]
    ground_h: float | None  # the ground under the centreline
    cut_area: float
    fill_area: float
    topsoil_area: float
    flags: int  # 1 no ground, 2 open side, 4 partial ground, 16 a target not crossed
    targets: tuple[SectionTargetDTO, ...]
    parameters: dict[str, float]  # in SI units
    terrain_revision: int
    # the mode's gauge outline at this station, widened and tilted by cant as the section is, in its plane
    # (T-203 Part B); empty when the active pack names no gauge for the mode
    gauge: tuple[tuple[float, float], ...] = ()
    objects: tuple[SectionCutDTO, ...] = ()
    # T-260: per link, the parameters that drive it, in the section's order; and the section's notes
    link_parameters: tuple[tuple[str, ...], ...] = ()
    notes: tuple[CorridorNoteDTO, ...] = ()
    # T-262: the parts of the shown structures on the design that the section cuts, in structure order
    structures: tuple[SectionStructureDTO, ...] = ()
    # T-282: the cable routes and the cables the section cuts, back to front
    cables: tuple[SectionCableDTO, ...] = ()
    # T-330: the drainage's nodes and links the section cuts, back to front
    drainage: tuple[SectionDrainageDTO, ...] = ()
    # T-321: the areas the section's file names, each with its size at this station, in the file's order
    areas: tuple[SectionAreaDTO, ...] = ()
    curve_radius_m: float = 0.0  # the axis's radius at the station, 0 on a straight


class CorridorSurfaceMeshParams(msgspec.Struct, frozen=True):
    design_id: str
    code: str  # a surface code `corridor.build` lists
    chunk_index: int | None = None  # a chunk key of the build (T-205 B); None: every chunk


class CorridorMeshChunkInfo(msgspec.Struct, frozen=True):
    chunk_index: int
    station_start: float
    station_end: float
    tile_origin: tuple[float, float, float]  # Godot axes, relative to the project base point
    vertex_count: int
    index_count: int


class CorridorSurfaceMeshResult(msgspec.Struct, frozen=True):
    """Blobs `vertices_<i>`, `normals_<i>`, `uvs_<i>` (float32, tile-local Godot axes) and `indices_<i>`
    (int32, clockwise seen from the normal side, as Godot culls) for each chunk `i`."""

    design_id: str
    code: str
    revision: int  # the document revision the corridor was built at
    stale: bool  # the design, its sections, a target or the terrain changed since: build again
    chunk_count: int
    chunks: tuple[CorridorMeshChunkInfo, ...]


class CorridorVolumesParams(msgspec.Struct, frozen=True):
    design_id: str
    bin_m: float = 100.0  # the length of the bins of `bins` (T-180), 1..10 000 m


class VolumeBinDTO(msgspec.Struct, frozen=True):
    station_from: float  # a multiple of `bin_m`, but the first may start before the corridor
    station_to: float
    cut_m3: float
    fill_m3: float
    mass_haul_m3: float  # cut less fill from the corridor's start through this bin


class CorridorVolumesResult(msgspec.Struct, frozen=True):
    design_id: str
    revision: int
    stale: bool
    section_count: int
    station_start: float
    station_end: float
    volumes: CorridorVolumesDTO
    bin_m: float = 100.0
    bins: tuple[VolumeBinDTO, ...] = ()  # the volumes per `bin_m`, which sum to the totals (T-180)
    # T-302: a terrain of the project is not available, so the volumes are zero; a new build does not help
    stale_reason: CorridorNoteDTO | None = None


class AlignmentGetParams(msgspec.Struct, frozen=True):
    alignment_id: str


class AlignmentListResult(msgspec.Struct, frozen=True):
    alignments: tuple[AlignmentSummary, ...] = ()


# --- catalogue items, assemblies, placement and generators (T-191, ADR 0022) -------------------------------
# See docs/data-contracts/placement.md. Parameters on the wire are SI numbers: metres for a length, radians
# for an angle, a plain number for a count.


class LrsPlacementDTO(msgspec.Struct, frozen=True, tag="lrs", tag_field="kind"):
    """An object on a track: its station (absolute metres), its offset `y` (left positive) and height `z`
    (above the top of rail), and its turn about the vertical [rad, counter-clockwise]."""

    alignment_id: str
    s: float
    y: float = 0.0
    z: float = 0.0
    heading_offset: float = 0.0


class WorldPlacementDTO(msgspec.Struct, frozen=True, tag="world", tag_field="kind"):
    """An object in the project CRS (E, N, H) [m], turned by `yaw` [rad, counter-clockwise from +E]."""

    e: float
    n: float
    h: float
    yaw: float = 0.0


PlacementDTO = LrsPlacementDTO | WorldPlacementDTO


class ParameterDTO(msgspec.Struct, frozen=True):
    name: str
    default: float  # SI; 0 for a text
    dimension: str  # "length", "angle", "number", "text" (T-273), or a layout rule's "speed" (T-287)
    text: str  # as the definition writes it, e.g. "8 m"; a text parameter's text
    source: SourceDTO | None = None  # T-266: its `sources:` entry (`parameters/<name>`), if any
    max_length: int = 0  # T-273: the longest text a text parameter takes
    choices: tuple[str, ...] = ()  # T-281: the only texts it takes (a signal's aspects); empty for any
    limits: tuple[float, float] | None = None  # T-286: the least and the most value [SI], if the item says


class TitleDTO(msgspec.Struct, frozen=True):
    """What the interface calls a definition, in each of its languages (T-289)."""

    en: str
    cs: str


class CatalogueEntryDTO(msgspec.Struct, frozen=True):
    name: str
    definition: str  # "item" or "assembly"
    kind: str  # the item's kind; an assembly's is its root part's
    sha256: str
    source: str  # "project" or "builtin"
    licence: str
    attribution: str
    anchoring: str  # "lrs" or "world"
    height_ref: str
    follows: str
    modes: tuple[str, ...]
    parameters: tuple[ParameterDTO, ...] = ()
    attach_points: tuple[str, ...] = ()
    description: str = ""
    # T-193: what a thumbnail draws, with the default parameters. One mesh key per instance of the flattened
    # definition, and its 3 x 4 transform [R | t] row by row (12 numbers) from its item's frame to Godot axes
    # about the entry's own origin (no base point).
    mesh_keys: tuple[str, ...] = ()
    instance_transforms: tuple[tuple[float, ...], ...] = ()
    # T-194: an assembly's text, which "Edit assembly…" opens; empty for an item
    text: str = ""
    # Of the item, or of an assembly's root item: the library's group its `library` member names (T-286), else
    # "signs" or "signals" by its IFC class (T-281), else empty; the words the search finds it by beside its
    # name and description; and the direction a thumbnail looks from, azimuth and elevation in degrees
    group: str = ""
    keywords: tuple[str, ...] = ()
    view: tuple[float, float] = (310.0, 27.0)
    # T-289: the title a client shows in place of the name, which stays the identity; null: it shows the name
    # with spaces for its underscores. `pack` is the bundled pack that ships a definition of this name, or ""
    title: TitleDTO | None = None
    pack: str = ""


class CatalogueListParams(msgspec.Struct, frozen=True):
    mode: str | None = None
    kind: str | None = None


class CatalogueListResult(msgspec.Struct, frozen=True):
    entries: tuple[CatalogueEntryDTO, ...] = ()


class CatalogueImportParams(msgspec.Struct, frozen=True):
    text: str


class CatalogueImportResult(msgspec.Struct, frozen=True):
    name: str
    definition: str
    sha256: str
    revision: int
    added: tuple[str, ...] = ()  # the SHA-256 of each definition the project did not hold


# --- assembly.* (T-194): the assembly editor's reads of an assembly's text ---------------------------------


class AssemblyValueDTO(msgspec.Struct, frozen=True):
    """A parameter as the text writes it: a value with its unit (`8 m`), an expression (`mast_height`) or a
    number."""

    name: str
    text: str


class AssemblyPartDTO(msgspec.Struct, frozen=True):
    """A part of an assembly as the editor's tree shows it."""

    name: str
    ref_kind: str  # "item" or "assembly"
    ref: str  # a name or a SHA-256, as the text writes it
    parent: str = ""  # the earlier part it attaches to; "" for the root
    parent_point: str = ""
    own_point: str = ""
    rotation_deg: float = 0.0  # its turn about its attach axis, the z axis of the attach frame
    parameters: tuple[AssemblyValueDTO, ...] = ()  # what it passes down
    line: int = 0  # the 1-based line of the part in the text


class AssemblyInstanceDTO(msgspec.Struct, frozen=True):
    part: str  # its path of part names, such as `mast`, or `sub.mast` inside a nested assembly
    item: str  # the item's SHA-256
    mesh_key: str  # the `object.mesh` key of the item with its parameters


class AssemblyRefusalDTO(msgspec.Struct, frozen=True):
    """The first refusal of a text: its stable key, its sentence, the 1-based line and column it names (0
    when it names none) and its raw arguments (ADR 0019)."""

    key: str
    message: str
    line: int = 0
    column: int = 0
    args: dict[str, str | int | float] = {}


class AssemblyPreviewParams(msgspec.Struct, frozen=True):
    text: str
    # The assembly's own parameters, SI values and texts; the others take their defaults.
    parameters: dict[str, float | str] = {}
    seq: int = 0


class AssemblyPreviewResult(msgspec.Struct, frozen=True):
    seq: int
    superseded: bool = False
    name: str = ""
    parameters: tuple[AssemblyValueDTO, ...] = ()  # the assembly's own
    parts: tuple[AssemblyPartDTO, ...] = ()
    instances: tuple[AssemblyInstanceDTO, ...] = ()  # one per row of `transforms`
    points: tuple[str, ...] = ()  # each attach point, `<part>.<point>`, one per row of `points`
    refusal: AssemblyRefusalDTO | None = None


class AddPartOpDTO(msgspec.Struct, frozen=True, tag="add_part", tag_field="kind"):
    """Add a part at the end: `ref` (an item or an assembly, by name or SHA-256) attached by its `own_point`
    to `parent_point` of the earlier part `parent`. The first part is the root: `parent` is empty. Without a
    `name` the part takes the definition's, made unique."""

    ref: str
    parent: str = ""
    parent_point: str = ""
    own_point: str = ""
    name: str | None = None


class RemovePartOpDTO(msgspec.Struct, frozen=True, tag="remove_part", tag_field="kind"):
    name: str


class SetRotationOpDTO(msgspec.Struct, frozen=True, tag="set_rotation", tag_field="kind"):
    """The part's turn about its attach axis, in degrees; 0 removes it."""

    name: str
    about_deg: float


class SetParameterOpDTO(msgspec.Struct, frozen=True, tag="set_parameter", tag_field="kind"):
    """A parameter the part `name` passes down (an empty `name`: the assembly's own). An empty or null
    `value` removes it."""

    name: str
    key: str
    value: str | float | None = None


class RenameOpDTO(msgspec.Struct, frozen=True, tag="rename", tag_field="kind"):
    name: str
    to: str


AssemblyEditOpDTO = AddPartOpDTO | RemovePartOpDTO | SetRotationOpDTO | SetParameterOpDTO | RenameOpDTO


class AssemblyEditParams(msgspec.Struct, frozen=True):
    text: str
    op: AssemblyEditOpDTO


class AssemblyTextResult(msgspec.Struct, frozen=True):
    text: str
    sha256: str  # of the text's UTF-8 bytes: its identity once imported


class AssemblyFormatParams(msgspec.Struct, frozen=True):
    text: str


class PointerDTO(msgspec.Struct, frozen=True):
    e: float
    n: float
    h: float


class SnapDTO(msgspec.Struct, frozen=True):
    track: bool = True  # snap to the nearest design within 20 m
    station_step: float = 0.0  # 0: the projected station as it is
    offset_step: float = 0.0
    height_ref: str | None = None  # None: the item's own
    attach: bool = False  # snap to an attach point of an object within 0.5 m


class ObjectPreviewParams(msgspec.Struct, frozen=True):
    ref: str  # a definition's SHA-256 or name
    pointer: PointerDTO
    parameters: dict[str, float | str] = {}
    snap: SnapDTO = SnapDTO()
    seq: int = 0
    # T-193: a turn [rad, counter-clockwise] added to the snapped placement's heading (on a track) or yaw (in
    # the world), and the station, offset or height a track placement keeps instead of the pointer's (a gizmo
    # handle that moves one of them). None keeps the snapped value.
    heading: float = 0.0
    keep_s: float | None = None
    keep_y: float | None = None
    keep_z: float | None = None


class ObjectPreviewResult(msgspec.Struct, frozen=True):
    seq: int
    superseded: bool = False
    placement: PlacementDTO | None = None
    snap_kind: str = "none"  # "track", "attach", "free" or "none"
    height_ref: str = ""
    height_available: bool = True
    key: str = ""  # why the height or the placement is missing
    message: str = ""
    track_id: str | None = None
    s: float | None = None
    y: float | None = None
    target: str | None = None  # "<object_id>.<point>" of an attach snap
    mesh_keys: tuple[str, ...] = ()  # one per row of `transforms`


class ObjectPlaceParams(msgspec.Struct, frozen=True):
    ref: str
    placement: PlacementDTO
    parameters: dict[str, float | str] = {}
    name: str | None = None


class ObjectPlaceResult(msgspec.Struct, frozen=True):
    object_id: str
    guid: str
    revision: int
    mesh_keys: tuple[str, ...] = ()
    checks: ChecksDTO | None = None  # the live checks on the objects it touched (T-203)


class MoveDeltaDTO(msgspec.Struct, frozen=True):
    """A move of each object by its own anchoring: `ds`, `dy`, `dz`, `dheading` for one on a track, `de`,
    `dn`, `dh`, `dyaw` for one in the world."""

    ds: float = 0.0
    dy: float = 0.0
    dz: float = 0.0
    dheading: float = 0.0
    de: float = 0.0
    dn: float = 0.0
    dh: float = 0.0
    dyaw: float = 0.0


class ObjectMoveParams(msgspec.Struct, frozen=True):
    ids: tuple[str, ...]
    placement: PlacementDTO | None = None
    delta: MoveDeltaDTO | None = None


class ObjectMoveResult(msgspec.Struct, frozen=True):
    ids: tuple[str, ...]
    revision: int
    checks: ChecksDTO | None = None  # the live checks on the objects it touched (T-203)


class ObjectSetParams(msgspec.Struct, frozen=True):
    id: str
    parameters: dict[str, float | str]


class ObjectSetResult(msgspec.Struct, frozen=True):
    id: str
    revision: int
    mesh_keys: tuple[str, ...] = ()
    checks: ChecksDTO | None = None  # the live checks on the objects it touched (T-203)


class ObjectDeleteParams(msgspec.Struct, frozen=True):
    ids: tuple[str, ...]


class ObjectDeleteResult(msgspec.Struct, frozen=True):
    ids: tuple[str, ...]
    revision: int
    suppressed: tuple[str, ...] = ()  # "<generator_id>:<slot>" of each generated object deleted
    checks: ChecksDTO | None = None  # the live checks on the objects it touched (T-203)


class SpacingRowDTO(msgspec.Struct, frozen=True):
    radius_min_m: float
    spacing_m: float


class ArraySpecDTO(msgspec.Struct, frozen=True, tag="array", tag_field="kind"):
    """Objects along a track: from `s_from`, each step the spacing at the station it leaves, every station at
    or before `s_to`. `spacing` is a constant or a table chosen by |R| (a straight is an infinite radius).
    `side` is 1 (left) or -1 (right)."""

    alignment: str
    s_from: float
    s_to: float
    spacing: float | tuple[SpacingRowDTO, ...] = 50.0
    side: int = 1
    offset_y: float = 0.0
    z: float = 0.0


class ScatterSpecDTO(msgspec.Struct, frozen=True, tag="scatter", tag_field="kind"):
    """Objects in a polygon (E, N): seeded Poisson-disc sampling."""

    polygon: tuple[tuple[float, float], ...]
    density_per_ha: float
    min_distance_m: float = 0.0
    seed: int = 0


class RuleTrackDTO(msgspec.Struct, frozen=True):
    """A track a rule runs along: a design and a station range on it (absolute metres)."""

    design: str
    s_from: float
    s_to: float


class RuleOffsetDTO(msgspec.Struct, frozen=True):
    """A support offset over a station range of a design (T-261): a catenary's masts there stand `offset`
    from the track centre instead of the rule's `mast_offset`."""

    design: str
    s_from: float
    s_to: float
    offset: float


class RuleInputsDTO(msgspec.Struct, frozen=True):
    """The user's inputs to a layout rule (T-197): the tracks with their ranges, the side (1 left, -1 right;
    for a platform the side its edge lies on), and for a crossing the road design. T-261: the support offsets
    per station range, and `avoid`, which moves a support off the platforms on its track. T-264: `avoid` also
    keeps a support off the structures there, by `clearance` (metres; null: 1 m); `roles` names the roles the
    run places (empty: all), and `places` what a role places instead of the rule's own definition. T-280: a
    level crossing's `protection` ("crosses", "lights", "lights_half_barriers", "lights_full_barriers" or
    "gates_pedestrian") and `deck_type` ("rubber", "concrete", "timber" or "asphalt"); empty: the rule's.
    T-287: `station_name` is the text of a signs rule's station name boards (empty: each platform's own)."""

    tracks: tuple[RuleTrackDTO, ...] = ()
    side: int = 1
    road: str | None = None
    offsets: tuple[RuleOffsetDTO, ...] = ()
    avoid: bool = False
    roles: tuple[str, ...] = ()
    places: dict[str, str] = {}
    clearance: float | None = None
    protection: str = ""
    deck_type: str = ""
    station_name: str = ""


class RuleSpecDTO(msgspec.Struct, frozen=True, tag="rule", tag_field="kind"):
    """A rule generator (T-197): the layout rule it runs (`coypu/layout/1`, by name or SHA-256; stored as its
    SHA-256) and the user's inputs."""

    rule: str
    inputs: RuleInputsDTO = RuleInputsDTO()


GeneratorSpecDTO = ArraySpecDTO | ScatterSpecDTO | RuleSpecDTO


class GeneratorCreateParams(msgspec.Struct, frozen=True):
    kind: str  # "array", "scatter" or "rule": the spec's own kind
    ref: str  # the item or assembly; for a rule, "" or the spec's rule
    spec: GeneratorSpecDTO
    parameters: dict[str, float | str] = {}
    name: str | None = None


class NotPlacedDTO(msgspec.Struct, frozen=True):
    """A place a rule could not fill (T-197): its slot key and a keyed reason (ADR 0019)."""

    slot: str
    key: str
    message: str = ""
    args: dict[str, str | int | float] = {}


class SlotGroupDTO(msgspec.Struct, frozen=True):
    """The instances of one mesh in a generator preview: rows `first` to `first + count - 1` of `transforms`,
    one per slot that shows the mesh."""

    mesh_key: str
    first: int
    count: int
    slots: tuple[str, ...] = ()


class GeneratorPreviewParams(msgspec.Struct, frozen=True):
    kind: str  # "array", "scatter" or "rule": the spec's own kind
    ref: str
    spec: GeneratorSpecDTO
    parameters: dict[str, float | str] = {}
    seq: int = 0


class GeneratorPreviewResult(msgspec.Struct, frozen=True):
    seq: int
    superseded: bool = False
    slots: tuple[str, ...] = ()  # the slot keys the run makes, in order
    groups: tuple[SlotGroupDTO, ...] = ()
    not_placed: tuple[NotPlacedDTO, ...] = ()  # a rule's places it could not fill (T-198)
    moved: tuple[NotPlacedDTO, ...] = ()  # the supports a rule moved off an object (T-261)


class GeneratorRunResult(msgspec.Struct, frozen=True):
    generator_id: str
    revision: int
    kept: int = 0
    updated: int = 0
    created: int = 0
    deleted: int = 0
    not_placed: tuple[NotPlacedDTO, ...] = ()  # a rule generator's places it could not fill
    checks: ChecksDTO | None = None  # the live checks on the objects it touched (T-203)
    moved: tuple[NotPlacedDTO, ...] = ()  # the supports a rule moved off an object (T-261)


class GeneratorMeshParams(msgspec.Struct, frozen=True):
    id: str


class SweptMeshChunkDTO(msgspec.Struct, frozen=True):
    """One swept object's mesh (T-198): the blobs `<name>_<chunk_index>`, tile-local like `junction.mesh`."""

    chunk_index: int
    tile_origin: tuple[float, float, float]  # Godot axes, relative to the project base point
    vertex_count: int
    index_count: int
    object_id: str  # the generated object the mesh draws in place of its straight instance
    slot: str = ""


class GeneratorMeshResult(msgspec.Struct, frozen=True):
    generator_id: str
    revision: int
    materials: tuple[str, ...] = ()  # a triangle's `material_<i>` value indexes this
    chunks: tuple[SweptMeshChunkDTO, ...] = ()


class GeneratorSetParams(msgspec.Struct, frozen=True):
    id: str
    parameters: dict[str, float | str] | None = None
    spec: GeneratorSpecDTO | None = None


class GeneratorDeleteParams(msgspec.Struct, frozen=True):
    id: str


class GeneratorDeleteResult(msgspec.Struct, frozen=True):
    generator_id: str
    revision: int
    deleted: int = 0
    checks: ChecksDTO | None = None  # the live checks on the objects it touched (T-203)


class ObjectDTO(msgspec.Struct, frozen=True):
    id: str
    guid: str
    name: str
    ref: str  # the SHA-256 of its definition
    definition: str  # "item" or "assembly"
    placement: PlacementDTO
    parameters: dict[str, float | str] = {}
    generator: str | None = None
    slot: str | None = None
    overrides: tuple[str, ...] = ()
    flags: tuple[str, ...] = ()  # keys, e.g. "placement.station_outside"
    status: str | None = None
    variant_id: str = ""
    text: str = ""  # what it shows, such as a post's station (T-261); empty for most
    # T-278: its own materials, a material name (or "*" for all its parts) to a definition's SHA-256
    materials: dict[str, str] = {}


class GeneratorDTO(msgspec.Struct, frozen=True):
    id: str
    guid: str
    name: str
    ref: str
    definition: str
    spec: GeneratorSpecDTO
    parameters: dict[str, float | str] = {}
    suppressed: tuple[str, ...] = ()
    flags: tuple[str, ...] = ()
    count: int = 0
    variant_id: str = ""
    # T-317: what changed beside a rule's tracks since it ran: `track`, `platform`, `structure`; empty for a
    # rule that is up to date, and for an array or a scatter
    outdated: tuple[str, ...] = ()


class GeneratorRerunParams(msgspec.Struct, frozen=True):
    pass


class GeneratorRerunItemDTO(msgspec.Struct, frozen=True):
    generator_id: str
    name: str
    reasons: tuple[str, ...]
    created: int = 0
    updated: int = 0
    deleted: int = 0
    refused: str = ""  # the key the rule refused its rerun with: its objects are kept


class GeneratorRerunResult(msgspec.Struct, frozen=True):
    revision: int
    ran: tuple[GeneratorRerunItemDTO, ...] = ()


class ObjectListParams(msgspec.Struct, frozen=True):
    generator: str | None = None  # only the objects of this generator


class ObjectListResult(msgspec.Struct, frozen=True):
    objects: tuple[ObjectDTO, ...] = ()
    generators: tuple[GeneratorDTO, ...] = ()


class ObjectGetParams(msgspec.Struct, frozen=True):
    id: str


class AttachPointDTO(msgspec.Struct, frozen=True):
    name: str
    e: float
    n: float
    h: float


class ObjectGetResult(msgspec.Struct, frozen=True):
    object: ObjectDTO
    mesh_keys: tuple[str, ...] = ()
    attach_points: tuple[AttachPointDTO, ...] = ()


class ObjectMeshParams(msgspec.Struct, frozen=True):
    key: str


class ObjectMeshResult(msgspec.Struct, frozen=True):
    key: str
    item: str  # the item's SHA-256
    vertex_count: int
    index_count: int
    materials: tuple[str, ...] = ()  # indexed by the `material` blob
    # The base colour (RGBA, 0..1) of each material an imported model defines, by its name (T-192)
    colors: dict[str, tuple[float, float, float, float]] = {}


class ObjectInstancesParams(msgspec.Struct, frozen=True):
    tile: tuple[int, int] | None = None  # a context tile (512 m, `context.tile_of`); None: every object


class InstanceGroupDTO(msgspec.Struct, frozen=True):
    """The instances of one mesh in one 512 m tile: rows `first` to `first + count - 1` of `transforms`,
    one per object. The rows are relative to `origin` (T-233, ADR 0026 §3), not to the project base point."""

    mesh_key: str
    first: int
    count: int
    object_ids: tuple[str, ...] = ()
    tile: tuple[int, int] = (0, 0)  # the 512 m context tile (`context.tile_of`) of the group's objects
    # Godot axes relative to the project base point: the tile's south-west corner (`context.tile_origin`)
    origin: tuple[float, float, float] = (0.0, 0.0, 0.0)
    # T-281: the mesh key of each aspect the group's item can show, by its name; empty without aspects
    aspect_keys: dict[str, str] = {}


class ObjectInstancesResult(msgspec.Struct, frozen=True):
    revision: int
    groups: tuple[InstanceGroupDTO, ...] = ()
    skipped: tuple[str, ...] = ()  # objects that cannot be shown now: their track is missing


# --- layout rules (T-197, ADR 0022 §5) ----------------------------------------------------------------------
# See docs/data-contracts/systems.md.


class RuleDTO(msgspec.Struct, frozen=True):
    """A layout rule (`coypu/layout/1`): what it places by role, the parameters it takes and the rule-pack
    limits it reads. `available` is false for a kind this build knows but does not run yet (none now)."""

    name: str
    kind: str  # "catenary", "platform", "trolleybus", "signals", "crossing", "posts" or "signs"
    mode: str
    sha256: str
    source: str  # "builtin" or "project"
    available: bool
    places: dict[str, str]  # role -> the item or assembly it places, by name or SHA-256
    limits: tuple[str, ...]  # the rule-pack limits it reads
    parameters: tuple[ParameterDTO, ...] = ()
    licence: str = ""
    attribution: str = ""
    description: str = ""
    signal_type: str = ""  # a signals rule's type, "main" or "shunting" (T-261): it reads that approach limit
    optional: tuple[str, ...] = ()  # optional parameters a generator may set, the file not declaring them
    protection: str = ""  # a whole level crossing's protection and deck type (T-280), empty for other rules
    deck_type: str = ""


class RuleListParams(msgspec.Struct, frozen=True):
    mode: str | None = None
    kind: str | None = None


class RuleListResult(msgspec.Struct, frozen=True):
    rules: tuple[RuleDTO, ...] = ()


# --- structures over station ranges (T-195) -----------------------------------------------------------------
# See docs/data-contracts/structures.md. Stations are absolute metres on the structure's track; parameters are
# SI numbers by name (metres, degrees for a culvert's skew, a plain number for a side or a count).


# T-257: a structure parameter as the Structure tool shows it, a family's form, and a cut-and-cover backfill
class StructureParameterDTO(msgspec.Struct, frozen=True):
    """A family parameter (T-257 contract 1): its default, its unit (`m`, `deg` or empty), its bounds (None
    where open; `strict` when the lower one is excluded), whether it is whole, and its choices (a wall's
    side: 1 left, -1 right)."""

    name: str
    default: float
    unit: str = ""
    low: float | None = None
    high: float | None = None
    strict: bool = False
    whole: bool = False
    choices: tuple[float, ...] = ()


class StructureFamilyDTO(msgspec.Struct, frozen=True):
    name: str
    sha256: str
    kind: str  # "bridge", "tunnel", "culvert" or "wall"
    source: str  # "builtin" or "project"
    modes: tuple[str, ...] = ()
    description: str = ""
    parameters: dict[str, float] = {}  # the defaults
    # T-257: "bridge", "bored", "cut_and_cover", "culvert", "underpass", "retaining" or "noise"
    form: str = ""
    specs: tuple[StructureParameterDTO, ...] = ()  # T-257: the parameters, by name


class StructureDTO(msgspec.Struct, frozen=True):
    id: str
    guid: str
    name: str
    kind: str
    alignment_id: str
    s_from: float
    s_to: float
    family: str | None = None  # the SHA-256 of its family
    family_name: str = ""
    model: str | None = None  # the SHA-256 of an imported model (T-192)
    parameters: dict[str, float] = {}  # the overrides; the family's defaults fill the rest
    flags: tuple[str, ...] = ()  # keys, e.g. "structure.station_outside"
    cleared: tuple[float, float] | None = None  # the range whose earthworks it removes
    length_m: float | None = None  # a culvert's own length; the range's for the others
    status: str | None = None
    variant_id: str = ""


class StructureListParams(msgspec.Struct, frozen=True):
    alignment_id: str | None = None  # only the structures on this design


class StructureListResult(msgspec.Struct, frozen=True):
    structures: tuple[StructureDTO, ...] = ()
    families: tuple[StructureFamilyDTO, ...] = ()


class StructurePlaceParams(msgspec.Struct, frozen=True):
    alignment_id: str
    s_from: float
    s_to: float
    family: str | None = None  # a family's SHA-256 or name
    model: str | None = None  # an imported model's SHA-256 (T-192): refused for now
    parameters: dict[str, float] = {}
    name: str | None = None


class StructurePlaceResult(msgspec.Struct, frozen=True):
    structure_id: str
    guid: str
    revision: int
    checks: ChecksDTO | None = None  # the live checks on the objects it touched (T-203)


class StructureSetParams(msgspec.Struct, frozen=True):
    id: str
    s_from: float | None = None
    s_to: float | None = None
    parameters: dict[str, float] | None = None  # replaces the overrides
    name: str | None = None


class StructureSetResult(msgspec.Struct, frozen=True):
    id: str
    revision: int
    checks: ChecksDTO | None = None  # the live checks on the objects it touched (T-203)


class StructureDeleteParams(msgspec.Struct, frozen=True):
    ids: tuple[str, ...]


class StructureDeleteResult(msgspec.Struct, frozen=True):
    ids: tuple[str, ...]
    revision: int
    checks: ChecksDTO | None = None  # the live checks on the objects it touched (T-203)


class StructureGetParams(msgspec.Struct, frozen=True):
    id: str


class StructureWarningDTO(msgspec.Struct, frozen=True):
    key: str  # e.g. "structure.low_cover"
    message: str
    station_from: float
    station_to: float
    args: dict[str, float] = {}


class CulvertDTO(msgspec.Struct, frozen=True):
    """A culvert's centre line: where it crosses the track, its ends (E, N) and its length along it."""

    station: float
    skew_deg: float
    left: tuple[float, float]
    right: tuple[float, float]
    length_m: float
    invert_h: float | None = None


class StructureLayoutDTO(msgspec.Struct, frozen=True):
    """A structure's layout (T-195, contract 2): equal `spans`, `piers` from the soffit to their foundation,
    the `abutments` and `portals`, the soffit and crown lines, a culvert's centre line, a wall's rows as
    (station, offset, foot, top), and the warnings, such as `structure.low_cover`."""

    kind: str
    s_from: float
    s_to: float
    cleared: tuple[float, float] | None = None
    spans: tuple[float, ...] = ()
    piers: tuple[StructurePierDTO, ...] = ()
    abutments: tuple[tuple[float, float], ...] = ()
    portals: tuple[tuple[float, float], ...] = ()
    soffit: tuple[tuple[float, float], ...] = ()
    crown: tuple[tuple[float, float], ...] = ()
    culvert: CulvertDTO | None = None
    wall: tuple[tuple[float, float, float, float], ...] = ()
    warnings: tuple[StructureWarningDTO, ...] = ()
    warning_refs: tuple[MessageRef, ...] = ()  # parallel to `warnings` (ADR 0019)
    headwalls: tuple[float, ...] = ()  # T-257: a tunnel's headwall stations
    posts: tuple[float, ...] = ()  # T-257: a noise wall's post stations
    backfill_m3: float | None = None  # T-257: a cut-and-cover box's backfill above its roof


class StructureGetResult(msgspec.Struct, frozen=True):
    structure: StructureDTO
    layout: StructureLayoutDTO | None = None  # None when its track is missing or its range is off it


class StructurePreviewParams(msgspec.Struct, frozen=True):
    alignment_id: str
    s_from: float
    s_to: float
    family: str  # a family's SHA-256 or name
    parameters: dict[str, float] = {}
    seq: int = 0


class StructureMeshInfo(msgspec.Struct, frozen=True):
    """The mesh in the blobs: `origin` in Godot axes relative to the project base point, the vertices relative
    to it."""

    origin: tuple[float, float, float]
    vertex_count: int
    index_count: int


class StructurePreviewResult(msgspec.Struct, frozen=True):
    seq: int
    superseded: bool = False
    layout: StructureLayoutDTO | None = None
    mesh: StructureMeshInfo | None = None
    key: str = ""  # why there is no layout, e.g. "structure.too_short"
    message: str = ""
    args: dict[str, str | int | float] = {}


class StructureMeshParams(msgspec.Struct, frozen=True):
    id: str


class StructureMeshResult(msgspec.Struct, frozen=True):
    id: str
    kind: str
    revision: int
    mesh: StructureMeshInfo | None = None  # None when the structure cannot be shown now


# --- rule packs and checks (T-189, ADR 0021) ---------------------------------------------------------------


class CheckIssueDTO(msgspec.Struct, frozen=True):
    """One issue of a check run (ADR 0021 §3). `id` is stable across re-runs (the check, the sorted objects
    and the 10 m station bucket of `s_from`). `key` and `args` are the keyed message (ADR 0019); `message`
    is its English. `value` and `limit` are in `unit`; `value` is null where it is unbounded (a cant ramp of
    no length). `args.design` names the design whose stations `s_from` and `s_to` are. `note` and `accepted`
    are the user's `issue_note`, when there is one. An object check's `objects` are entity ids (T-203): the
    object and its design for a gauge infringement, both objects (placed, generated, platform or structure)
    for a clash. A clash of objects near no design has an empty `args.design` and no stations.

    T-266 (ADR 0030): `rule` is the key of the pack entry the issue compares against (`cant.max`,
    `bands.<v_max_kmh>.<limit>`, or `gauges.<name>` for a gauge infringement), empty for an issue of no pack
    limit; `source`, `typical` and `source_note` are that entry's source in the active pack."""

    id: str
    check: str
    family: str  # "alignment", "clearance" or "clashes" (D31's families)
    severity: str  # "error", "warning" or "info"
    key: str
    objects: tuple[str, ...]
    unit: str
    args: dict[str, str | int | float] = msgspec.field(default_factory=dict)
    message: str = ""
    s_from: float | None = None
    s_to: float | None = None
    value: float | None = None
    limit: float | None = None
    note: str = ""
    accepted: bool = False
    rule: str = ""
    source: str = ""  # the reference: a document, its edition and the article, table, figure or annex
    typical: bool = False  # no cited source gives the value
    source_note: str = ""


class NotCheckedDTO(msgspec.Struct, frozen=True):
    """A check that did not run, never a pass. `reason` is `no_limit` when the active pack lacks the limit it
    needs (or the build it reads, which `limit` then names), `junction_geometry` for a junction's generated
    legs, whose element lengths are the family's (T-252): `objects` names those legs, and `corridor_not_built`
    for a check that reads a corridor no design has built yet (T-254): `objects` names the design (T-261), or
    the design that owns the regions of a design bound only as its other track. `corridor_stale` and
    `no_terrain` (T-317) are the same, for a corridor out of date or a terrain not available, and
    `no_parameters` (T-320) for a section without the parameters the check reads. `no_pack` is a
    check on a design whose `mode` has no active pack, while another mode has one (T-297)."""

    check: str
    limit: str
    reason: str = "no_limit"
    objects: tuple[str, ...] = ()
    mode: str = ""


class CheckRangeDTO(msgspec.Struct, frozen=True):
    """One station range a live run checked (T-203): absolute metres on a design."""

    design_id: str
    s_from: float
    s_to: float


class ChecksDTO(msgspec.Struct, frozen=True):
    """The live checks of a design, placement, generator or structure command (ADR 0021 §4, T-203): the
    issues that meet the command's span, the checks that did not run, and the span itself, so a client can
    replace what the run checked."""

    issues_in_span: tuple[CheckIssueDTO, ...] = ()
    not_checked: tuple[NotCheckedDTO, ...] = ()
    ranges: tuple[CheckRangeDTO, ...] = ()


class RulePackDTO(msgspec.Struct, frozen=True):
    name: str  # the pack's own name; the file's stem when a built-in file does not load
    modes: tuple[str, ...]
    hash: str  # the SHA-256 of the pack's text, the key it is stored under
    # "builtin" (shipped as an example), "bundled" (a catalogue pack's, shipped with its sources, T-285) or
    # "project" (imported into this project)
    source: str
    description: str = ""
    active_for: tuple[str, ...] = ()  # the modes it is the active pack of
    error: str | None = None  # "file:line:column: message" when a built-in file does not load


class ActivePackDTO(msgspec.Struct, frozen=True):
    mode: str
    hash: str
    name: str = ""


class RulesListResult(msgspec.Struct, frozen=True):
    packs: tuple[RulePackDTO, ...] = ()
    active: tuple[ActivePackDTO, ...] = ()  # by mode
    rules_date: str | None = None  # T-289: the project setting `rules.date`; null: the current date is read


class RulesImportParams(msgspec.Struct, frozen=True):
    text: str  # a `coypu/rules/1` definition, at most 1 MiB


class RulesImportResult(msgspec.Struct, frozen=True):
    name: str
    modes: tuple[str, ...]
    hash: str
    revision: int
    added: bool  # false when the project holds the pack already


class RulesSetActiveParams(msgspec.Struct, frozen=True):
    mode: str
    hash: str | None  # a built-in pack or one of the project's; null: no active pack for the mode


class RulesSetActiveResult(msgspec.Struct, frozen=True):
    mode: str
    hash: str | None
    revision: int


class ChecksRunParams(msgspec.Struct, frozen=True):
    job_id: JobId | None = None  # names the request for `job.cancel` and `job.progress` (T-163)


class ChecksRunResult(msgspec.Struct, frozen=True):
    revision: int  # the document revision the run checked
    counts_by_severity: dict[str, int]
    issue_count: int
    not_checked: tuple[NotCheckedDTO, ...] = ()
    cached: bool = False  # true when the run of this revision was cached already
    started_revision: int = 0  # the document revision the job started from (T-163, ADR 0013 §5)


class ChecksIssuesParams(msgspec.Struct, frozen=True):
    mode: str | None = None
    family: str | None = None
    severity: str | None = None
    object: str | None = None  # an entity id the issue names


class ParcelCrossingDTO(msgspec.Struct, frozen=True):
    """A cadastral parcel the active variant's corridors cross (T-259): from a parcels source's records."""

    reference: str  # the national cadastral reference: the zone's code, a dash, the number
    number: str  # the parcel number as it is printed
    zone: str  # the cadastral zone's code
    area_m2: float  # the parcel's area within the corridor's footprint (its outline at the daylight points)


class ChecksIssuesResult(msgspec.Struct, frozen=True):
    issues: tuple[CheckIssueDTO, ...] = ()
    not_checked: tuple[NotCheckedDTO, ...] = ()
    revision: int | None = None  # the revision of the newest full run; null before the first
    stale: bool = True  # true until a full run of the current revision finishes
    packs: tuple[ActivePackDTO, ...] = ()  # the pack each mode was checked against
    # T-259: the parcels the active variant's corridors cross, by zone and number; empty without a parcels
    # source or a built corridor. Computed as of the request, not of the run.
    parcels: tuple[ParcelCrossingDTO, ...] = ()


class ChecksNoteParams(msgspec.Struct, frozen=True):
    issue_id: str
    text: str = ""
    accepted: bool = False


class ChecksNoteResult(msgspec.Struct, frozen=True):
    issue_id: str
    revision: int
    removed: bool = False  # an empty text that is not accepted removes the note


class ChecksUpdatedEvent(msgspec.Struct, frozen=True):
    """Sent to every connection of the session when a full check run finishes (T-189)."""

    revision: int
    counts_by_severity: dict[str, int]


# --- junctions (T-187, ADR 0020) ----------------------------------------------------------------------------
# A junction is placed on a design by station; its family is a `coypu/junction/1` text kept in the project by
# SHA-256. See docs/data-contracts/junctions.md.


class JunctionPlacementDTO(msgspec.Struct, frozen=True):
    """Where a junction goes (T-186's `JunctionPlacement`): its main track's design id, the station of its toe
    (or of its crossing, for a diamond or a slip), its kind (the family's when empty), the hand the leg leaves
    to seen in its direction, the direction (+1 towards increasing stations, -1 decreasing) and the second
    track."""

    main: str
    station: float
    kind: str = ""  # "" is the family's own kind
    hand: str = "left"
    direction: int = 1
    second: str | None = None


class JunctionFamilyDTO(msgspec.Struct, frozen=True):
    """A junction family and its summary: R, the crossing ratio 1:n, a and b (None where a kind has none)."""

    name: str
    kind: str
    mode: str
    sha256: str
    source: str  # "builtin" or "project"
    gauge_m: float
    radius_m: float | None = None
    crossing_ratio: float | None = None
    a_m: float | None = None
    b_m: float | None = None
    turnout: str | None = None  # a crossover's or a scissors' turnout family, by name
    description: str = ""


class JunctionFamiliesParams(msgspec.Struct, frozen=True):
    mode: str | None = None


class JunctionFamiliesResult(msgspec.Struct, frozen=True):
    families: tuple[JunctionFamilyDTO, ...] = ()


class JunctionFamilyImportParams(msgspec.Struct, frozen=True):
    text: str


class JunctionFamilyImportResult(msgspec.Struct, frozen=True):
    name: str
    kind: str
    sha256: str
    revision: int
    added: bool  # False when the project held the family already


class ExtentDTO(msgspec.Struct, frozen=True):
    track: str  # a design id
    station_start: float
    station_end: float


class LegOutlineDTO(msgspec.Struct, frozen=True):
    """One leg of a preview: its key and role, and how many rows of `leg_points` are its centre line."""

    key: str
    role: str
    count: int


class RailOutlineDTO(msgspec.Struct, frozen=True):
    """One rail line of a preview: its role, the track id or leg key it belongs to, and its rows of
    `rail_points`."""

    role: str
    track: str
    count: int


class JunctionPreviewParams(msgspec.Struct, frozen=True):
    family: str  # a SHA-256 or a family name
    placement: JunctionPlacementDTO
    seq: int


class JunctionPreviewResult(msgspec.Struct, frozen=True):
    seq: int
    superseded: bool = False
    feasible: bool = False
    key: str = ""  # why it is not feasible (a message key), "" when it is
    args: dict[str, str | int | float] = {}
    message: str = ""
    warnings: tuple[str, ...] = ()  # the English of each keyed reference (ADR 0019)
    warning_refs: tuple[MessageRef, ...] = ()
    legs: tuple[LegOutlineDTO, ...] = ()
    rails: tuple[RailOutlineDTO, ...] = ()
    bearer_count: int = 0
    extent: tuple[ExtentDTO, ...] = ()


class JunctionPlaceParams(msgspec.Struct, frozen=True):
    family: str  # a SHA-256 or a family name
    placement: JunctionPlacementDTO


class JunctionPlaceResult(msgspec.Struct, frozen=True):
    junction_id: str
    revision: int
    status: str
    legs: dict[str, str] = {}  # leg key -> design id
    node_ids: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()  # the English of each keyed reference (ADR 0019)
    warning_refs: tuple[MessageRef, ...] = ()
    # the station it was placed at (a symmetrical turnout snaps to the track end)
    station: float | None = None
    # As a design command's (integration 8): the span of every design the command moved (legs, continuations,
    # designs downstream), and the live checks on them (T-189).
    spans: tuple[SpanDTO, ...] = ()
    checks: ChecksDTO | None = None


class JunctionSetParams(msgspec.Struct, frozen=True):
    id: str
    station: float | None = None
    hand: str | None = None
    direction: int | None = None
    family: str | None = None  # a SHA-256 or a family name of the same kind


class JunctionSetResult(msgspec.Struct, frozen=True):
    junction_id: str
    revision: int
    status: str
    legs: dict[str, str] = {}
    warnings: tuple[str, ...] = ()  # the English of each keyed reference (ADR 0019)
    warning_refs: tuple[MessageRef, ...] = ()
    # As a design command's (integration 8): the span of every design the command moved (legs, continuations,
    # designs downstream), and the live checks on them (T-189).
    spans: tuple[SpanDTO, ...] = ()
    checks: ChecksDTO | None = None


class JunctionDeleteParams(msgspec.Struct, frozen=True):
    id: str


class JunctionDeleteResult(msgspec.Struct, frozen=True):
    junction_id: str
    revision: int
    deleted_legs: tuple[str, ...] = ()
    detached: tuple[str, ...] = ()  # the designs that continued from a leg, kept and detached
    warnings: tuple[str, ...] = ()  # the English of each keyed reference (ADR 0019)
    warning_refs: tuple[MessageRef, ...] = ()
    # As a design command's (integration 8): the span of every design the command moved (legs, continuations,
    # designs downstream), and the live checks on them (T-189).
    spans: tuple[SpanDTO, ...] = ()
    checks: ChecksDTO | None = None


class JunctionDTO(msgspec.Struct, frozen=True):
    id: str
    family_hash: str
    family_name: str
    kind: str
    placement: JunctionPlacementDTO
    status: str  # "ok" or "flagged"
    reason: MessageRef | None = None  # why it is flagged
    legs: dict[str, str] = {}
    node_ids: tuple[str, ...] = ()
    extent: tuple[ExtentDTO, ...] = ()
    turnout_hash: str | None = None


class JunctionListParams(msgspec.Struct, frozen=True):
    pass


class JunctionListResult(msgspec.Struct, frozen=True):
    revision: int
    junctions: tuple[JunctionDTO, ...] = ()


class JunctionGetParams(msgspec.Struct, frozen=True):
    id: str


class JunctionGetResult(msgspec.Struct, frozen=True):
    revision: int
    junction: JunctionDTO


class RouteDTO(msgspec.Struct, frozen=True):
    """A route through a node: from one link end to another; `end` is "start" or "end" of that link."""

    from_link: str
    from_end: str
    to_link: str
    to_end: str


class NetworkNodeDTO(msgspec.Struct, frozen=True):
    id: str
    kind: str  # a JunctionKind ("turnout", "crossing", "slip", "connection", "buffer_stop"), or ""
    position: tuple[float, float, float]  # E, N, H in the project CRS
    routes: tuple[RouteDTO, ...] = ()
    junction: str | None = None  # the junction entity it belongs to
    role: str | None = None
    slip_routes: tuple[str, ...] = ()


class NetworkLinkDTO(msgspec.Struct, frozen=True):
    id: str
    alignment_id: str  # a design id
    start_node: str
    end_node: str
    s_start: float
    s_end: float


class NetworkGetParams(msgspec.Struct, frozen=True):
    mode: str = "heavy_rail"


class NetworkGetResult(msgspec.Struct, frozen=True):
    revision: int
    mode: str
    nodes: tuple[NetworkNodeDTO, ...] = ()
    links: tuple[NetworkLinkDTO, ...] = ()


class TopologyValidateParams(msgspec.Struct, frozen=True):
    mode: str = "heavy_rail"


class TopologyWarningDTO(msgspec.Struct, frozen=True):
    key: str
    args: dict[str, str | int | float] = {}
    message: str = ""
    node_id: str | None = None
    link_id: str | None = None


class TopologyValidateResult(msgspec.Struct, frozen=True):
    revision: int
    mode: str
    warnings: tuple[str, ...] = ()  # the English of each warning (ADR 0019)
    warning_refs: tuple[TopologyWarningDTO, ...] = ()  # keyed, each with its node or link


class JunctionMeshParams(msgspec.Struct, frozen=True):
    id: str


class JunctionMeshChunkDTO(msgspec.Struct, frozen=True):
    chunk_index: int
    tile_origin: tuple[float, float, float]  # Godot axes, relative to the project base point
    vertex_count: int
    index_count: int


class JunctionMeshResult(msgspec.Struct, frozen=True):
    junction_id: str
    revision: int
    materials: tuple[str, ...] = ()  # a triangle's `material_<i>` value indexes this: rail roles, "bearer"
    chunks: tuple[JunctionMeshChunkDTO, ...] = ()
    sleeper_type: str = "timber"  # the main track's at the junction, which the bearers' look follows (T-279)
    # The main track's types there (T-290), its rail foot the junction's own rails'. `seats_<i>` holds one row
    # of 10 float32 for each fastening: the seat, tile-local; the unit direction across the rail; the up
    # direction; and 1 for a fastening on both sides of the rail, 0 for one on the side `across` points to.
    track: TrackRangeDTO | None = None


# --- model.* (T-192) ----------------------------------------------------------------------------------------


class ModelImportParams(msgspec.Struct, frozen=True, kw_only=True):
    path: str  # absolute: a .gltf, .glb, .obj or .ifc file
    licence: str = ""  # required (D46): an empty licence is refused with `model.licence_required`
    attribution: str = ""  # required: an empty attribution is refused with `model.attribution_required`
    up_axis: str | None = None  # "y" or "z"; None: the format's own (glTF and OBJ y, IFC z)
    unit: float | None = None  # metres per source unit; None: 1
    ifc_guid: str | None = None  # IFC only: the one element to import
    ifc_classes: tuple[
        str, ...
    ] = ()  # IFC only: the classes to import, with their subclasses; () = IfcElement
    job_id: JobId | None = None  # names the request for `job.cancel` and `job.progress` (T-163)


class ModelMaterialDTO(msgspec.Struct, frozen=True):
    name: str
    rgba: tuple[float, float, float, float]


class ModelElementDTO(msgspec.Struct, frozen=True):
    guid: str
    ifc_class: str


class ModelImportResult(msgspec.Struct, frozen=True):
    sha256: str  # the mesh blob's SHA-256: an item's `model` reference
    name: str  # the model's name, from its file
    triangle_count: int
    vertex_count: int
    bounds_min: tuple[float, float, float]  # z-up metres in the model's own frame
    bounds_max: tuple[float, float, float]
    materials: tuple[ModelMaterialDTO, ...]
    stored: bool  # False when the project held this model with this licence and attribution already
    revision: int
    elements: tuple[ModelElementDTO, ...] = ()  # IFC only: each element imported, one material each
    started_revision: int = 0  # the document revision the job started from (T-163, ADR 0013 §5)


class ModelMakeItemParams(msgspec.Struct, frozen=True, kw_only=True):
    model: str  # the SHA-256 `model.import` gave
    name: str  # the item's name, ^[a-z_][a-z0-9_]{0,63}$
    kind: str  # equipment, furniture, structure_part, vegetation or vehicle
    anchoring: str  # "lrs" or "world"
    height_ref: str  # top_of_rail, formation, ground or absolute
    licence: str = ""  # required (D46): an empty licence is refused with `model.licence_required`
    attribution: str = ""  # required: an empty attribution is refused with `model.attribution_required`
    modes: tuple[str, ...] = ()  # the modes the item serves; () = every mode
    follows: str = "level"  # "level" or "track_plane"


# --- measure.points (T-202) ---------------------------------------------------------------------------------


class MeasureInputDTO(msgspec.Struct, frozen=True):
    e: float
    n: float
    h: float
    snap: bool = False  # snap this point by `snap`; False takes it as given


class MeasureSnapDTO(msgspec.Struct, frozen=True):
    track: bool = True  # snap to the nearest design within 20 m
    station_step: float = 0.0  # 0: the projected station as it is
    offset_step: float = 0.0
    axis: bool = False  # on the track's axis: offset 0
    height_ref: str | None = None  # top_of_rail, formation, ground or absolute; None: the pointer's height
    attach: bool = False  # an attach point of a placed object within 0.5 m
    structure_ends: bool = False  # an end of a structure within 3 m in plan


class MeasurePointsParams(msgspec.Struct, frozen=True):
    points: tuple[MeasureInputDTO, ...]
    design_id: str | None = None  # relate every point to this design; None: each to the nearest within 20 m
    closed: bool = False  # a polygon: a segment back to the first point, and its area
    snap: MeasureSnapDTO = MeasureSnapDTO()
    # Above 0: a ghost's request, coalesced (a newer `seq` supersedes it); it relates its last point only,
    # the others come back without a design.
    seq: int = 0


class MeasuredPointDTO(msgspec.Struct, frozen=True):
    e: float
    n: float
    h: float
    snap_kind: str = "none"  # "attach", "structure_end", "axis", "track", "free", or "none" (as given)
    target: str | None = None  # "<object_id>.<point>" or "<structure_id>.<start|end>"
    key: str = ""  # why a height was not available
    message: str = ""
    design_id: str | None = None  # the design the point is related to; None: no design within reach
    s: float | None = None  # station [m]
    y: float | None = None  # offset across the track plane [m], left positive
    z: float | None = None  # height above the top of rail, normal to the track plane [m]
    cant_mm: float | None = None
    outside: bool = False  # past an end of the design: s is that end's station


class MeasureSegmentDTO(msgspec.Struct, frozen=True):
    length: float  # 3D [m]
    horizontal: float  # [m]
    vertical: float  # the rise, up positive [m]
    grade: float | None  # rise over horizontal length; None on a vertical segment


class MeasurePointsResult(msgspec.Struct, frozen=True):
    seq: int
    superseded: bool = False
    points: tuple[MeasuredPointDTO, ...] = ()
    segments: tuple[MeasureSegmentDTO, ...] = ()
    length: float = 0.0  # the sum of the segments' 3D lengths [m]
    horizontal_length: float = 0.0
    area: float | None = None  # horizontal [m²], of a closed polygon of 3 points or more
    closed: bool = False
    # `horizontal_length` on the ground, by the map's scale in the middle of the points (T-309): the other
    # lengths are map lengths. Null when the project's CRS is no projection
    ground_length: float | None = None


READ_ONLY_EXEMPT = frozenset(
    {"session.hello", "project.new", "project.open", "project.close", "recovery.open"}
)
"""The mutating methods a read-only project still answers: the hello, and those that replace or close the
project (ADR 0014 §3). Every other mutating method is refused with `E_READ_ONLY` while the project is
read-only."""


def _with_read_only(methods: tuple[MethodSpec, ...]) -> tuple[MethodSpec, ...]:
    """Each mutating method that a read-only project refuses lists `E_READ_ONLY` among its errors."""
    return tuple(
        msgspec.structs.replace(spec, errors=(*spec.errors, ErrorCode.READ_ONLY))
        if spec.mutates and spec.name not in READ_ONLY_EXEMPT
        else spec
        for spec in methods
    )


JOB_SENTENCE = (
    " A job (T-163): a `job_id` names the request for `job.cancel`, which ends it with `E_CANCELLED`, and "
    "for the `job.progress` events. Closing the connection cancels it too. Work past its deadline ends it "
    "with `E_DEADLINE`. A cancelled request changes nothing. The reply's `started_revision` is the document "
    "revision it started from."
)


def _takes_job_id(spec: MethodSpec) -> bool:
    """A job method may carry a `job_id`; `job.cancel`, whose `job_id` names another request, must."""
    if spec.params is None:
        return False
    return any(field.name == "job_id" and not field.required for field in msgspec.structs.fields(spec.params))


def _with_jobs(methods: tuple[MethodSpec, ...]) -> tuple[MethodSpec, ...]:
    """Each method that takes a `job_id` lists `E_CANCELLED` and `E_DEADLINE`, and says how a job ends."""
    return tuple(
        msgspec.structs.replace(
            spec,
            summary=spec.summary + JOB_SENTENCE,
            errors=(*spec.errors, ErrorCode.CANCELLED, ErrorCode.DEADLINE),
        )
        if _takes_job_id(spec)
        else spec
        for spec in methods
    )


_PLACE_ERRORS = (
    ErrorCode.BAD_PARAMS,
    ErrorCode.NO_SESSION,
    ErrorCode.NO_PROJECT,
    ErrorCode.NOT_FOUND,
    ErrorCode.FORBIDDEN,
    ErrorCode.INTERNAL,
)
_READ_ERRORS = (ErrorCode.BAD_PARAMS, ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT, ErrorCode.NOT_FOUND)
_FOLLOW_SENTENCE = (
    " An object on a track keeps its station through a design edit: it is remapped through the edit's span "
    "in the same command (ADR 0022 §6)."
)

_PLACEMENT_METHODS: tuple[MethodSpec, ...] = (
    MethodSpec(
        name="catalogue.list",
        summary=(
            "The items and assemblies that can be placed (T-191): the project's own definitions and the "
            "built-in starter catalogue, each with its SHA-256, licence, anchoring and parameters with their "
            "defaults. `mode` and `kind` filter the list. Read-only."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=CatalogueListParams,
        result=CatalogueListResult,
        errors=(ErrorCode.BAD_PARAMS, ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT, ErrorCode.BUSY),
    ),
    MethodSpec(
        name="catalogue.import",
        summary=(
            "Add an item (`coypu/item/1`), an assembly (`coypu/assembly/1`) or a layout rule "
            "(`coypu/layout/1`, T-197) to the project from its text, kept by its SHA-256 in the project "
            "file, with every definition its parts name. A definition that does not load is refused with its "
            "key, line and column. One history entry."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=CatalogueImportParams,
        result=CatalogueImportResult,
        errors=_PLACE_ERRORS,
    ),
    MethodSpec(
        name="object.preview",
        summary=(
            "Where an item or assembly would go at the pointer (D28's ghost): the backend snaps it to an "
            "attach point within 0.5 m, else to the nearest design within 20 m (its station and offset "
            "rounded to the steps), else leaves it at the pointer. The height follows the height reference: "
            "`top_of_rail`, `formation` (not available without a section), `ground` (the terrain) or "
            "`absolute`. `heading` turns the snapped placement, and `keep_s`, `keep_y` and `keep_z` hold "
            "a track placement's station, offset or height (a gizmo handle, T-193). Previews are "
            "coalesced: one superseded by a newer `seq` is answered `superseded`. Read-only."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=ObjectPreviewParams,
        result=ObjectPreviewResult,
        blobs=(
            BlobSpec(
                "transforms",
                "<f4",
                "(n, 12)",
                "One row per instance of the ghost, parallel to `mesh_keys`: the 3 x 4 transform [R | t], "
                "row by row, from the item's frame to Godot axes relative to the project base point.",
            ),
        ),
        errors=(*_READ_ERRORS, ErrorCode.BUSY),
    ),
    MethodSpec(
        name="object.place",
        summary=(
            "Place an item or an assembly in the active variant: an LRS item on a track (`lrs`), a world "
            "item in the world (`world`). The definition is kept in the project by its SHA-256. One history "
            "entry." + _FOLLOW_SENTENCE
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=ObjectPlaceParams,
        result=ObjectPlaceResult,
        errors=_PLACE_ERRORS,
    ),
    MethodSpec(
        name="object.move",
        summary=(
            "Move objects to a placement, or each by a delta in its own anchoring. A generated object that "
            "is moved keeps its new placement through regenerations (an override). One history entry."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=ObjectMoveParams,
        result=ObjectMoveResult,
        errors=_PLACE_ERRORS,
    ),
    MethodSpec(
        name="object.set",
        summary=(
            "Set an object's parameters (SI numbers; the others keep their defaults). A generated object "
            "keeps them through regenerations (an override). One history entry."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=ObjectSetParams,
        result=ObjectSetResult,
        errors=_PLACE_ERRORS,
    ),
    MethodSpec(
        name="object.delete",
        summary=(
            "Delete objects. Deleting a generated object suppresses its slot, so it stays deleted when the "
            "generator runs again. One history entry."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=ObjectDeleteParams,
        result=ObjectDeleteResult,
        errors=_PLACE_ERRORS,
    ),
    MethodSpec(
        name="generator.create",
        summary=(
            "Make a generator and its objects: an `array` along a track (a constant spacing or a table by "
            "|R|; slots `array:<i>`) or a `scatter` in a polygon (seeded Poisson-disc; slots `scatter:<i>`, "
            "heights from the terrain, 0 without one), or a `rule` that runs a layout rule (T-197: "
            "catenary, platforms, trolleybus wires, signals, level crossings) on the user's tracks, side and "
            "road against the active rule pack of the rule's mode, with semantic slot keys such as "
            "`mast@<design>:<k>`. One history entry. An array or a rule follows its tracks through every "
            "design edit: its ranges are remapped through the span, it runs again, and its objects are "
            "matched by slot, keeping their ids and GUIDs. A rule also runs again when the active pack of "
            "its mode changes, and a signals rule when a junction of its mode changes (`signal@<node>:<k>`). "
            "A rule whose pack lacks a limit is refused with `rule.limit_missing`."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=GeneratorCreateParams,
        result=GeneratorRunResult,
        errors=(*_PLACE_ERRORS, ErrorCode.BUSY),
    ),
    MethodSpec(
        name="rule.list",
        summary=(
            "The layout rules (`coypu/layout/1`, T-197): the built-in examples and the project's own, each "
            "with its kind, mode, roles, parameters and the rule-pack limits it reads. A rule generator runs "
            "one (`generator.create` with `kind: rule`). A rule whose `available` is false is refused with "
            "`rule.not_available`. `mode` and `kind` filter the list. Read-only."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=RuleListParams,
        result=RuleListResult,
        errors=(ErrorCode.BAD_PARAMS, ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT),
    ),
    MethodSpec(
        name="generator.preview",
        summary=(
            "What `generator.create` would make, without making it (T-193's array and scatter ghosts, "
            "T-198's rule ghosts): the generator runs on the same inputs and nothing is written. Each slot's "
            "instances come grouped by mesh key, with the transforms its objects would get; a rule's preview "
            "also names the places it could not fill (`not_placed`), and is refused with the rule's key as "
            "the create would be. Previews are coalesced: one superseded by a newer `seq` is answered "
            "`superseded`. Read-only."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=GeneratorPreviewParams,
        result=GeneratorPreviewResult,
        blobs=(
            BlobSpec(
                "transforms",
                "<f4",
                "(n, 12)",
                "One row per instance, by group: the 3 x 4 transform [R | t], row by row, that maps a point "
                "of the mesh to Godot axes relative to the project base point.",
            ),
        ),
        errors=(*_READ_ERRORS, ErrorCode.BUSY),
    ),
    MethodSpec(
        name="generator.set",
        summary=(
            "Change a generator's parameters or spec and run it again: its objects are matched by slot key, "
            "so a kept slot keeps its object, GUID and overrides, and a suppressed slot stays deleted. A "
            "run with unchanged inputs writes nothing. One history entry."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=GeneratorSetParams,
        result=GeneratorRunResult,
        errors=(*_PLACE_ERRORS, ErrorCode.BUSY),
    ),
    MethodSpec(
        name="generator.rerun_outdated",
        summary=(
            "Run every rule of the active variant that is out of date again (T-317): one whose surroundings, "
            "a track beside its tracks, a platform or, for a rule that avoids objects, a structure, changed "
            "since it ran (`outdated` of `object.list`). The objects are matched by slot as in "
            "`generator.set`. One history entry for all; none when no rule is out of date."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=GeneratorRerunParams,
        result=GeneratorRerunResult,
        errors=_PLACE_ERRORS,
    ),
    MethodSpec(
        name="generator.delete",
        summary="Delete a generator and its objects. One history entry.",
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=GeneratorDeleteParams,
        result=GeneratorDeleteResult,
        errors=_PLACE_ERRORS,
    ),
    MethodSpec(
        name="object.list",
        summary=(
            "The objects and generators of the active variant, with their placements, parameters, slots, "
            "overrides and flags. Read-only."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=ObjectListParams,
        result=ObjectListResult,
        errors=_READ_ERRORS,
    ),
    MethodSpec(
        name="object.get",
        summary="One object with its mesh keys and its attach points in the project CRS. Read-only.",
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=ObjectGetParams,
        result=ObjectGetResult,
        errors=_READ_ERRORS,
    ),
    MethodSpec(
        name="object.mesh",
        summary=(
            "The triangles of one mesh key in its item's own frame (x forward, y left, z up), wound "
            "clockwise from outside. A mesh is built once per item and parameters, and cached. An item's "
            "`model` geometry is the imported model's mesh blob (T-192), its materials' colours in `colors`. "
            "Read-only."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=ObjectMeshParams,
        result=ObjectMeshResult,
        blobs=(
            BlobSpec("positions", "<f4", "(n, 3)", "Vertex positions in the item's frame [m]."),
            BlobSpec("normals", "<f4", "(n, 3)", "Unit vertex normals in the item's frame."),
            BlobSpec("indices", "<u4", "(m,)", "Triangle indices, three per triangle."),
            BlobSpec("material", "<u2", "(m / 3,)", "Each triangle's index into `materials`."),
        ),
        errors=_READ_ERRORS,
    ),
    MethodSpec(
        name="object.instances",
        summary=(
            "The objects to draw, grouped by mesh key and 512 m context tile for a MultiMesh: one transform "
            "per object and mesh, from the item's frame to Godot axes. Each group's rows are relative to its "
            "`origin` (the tile's south-west corner, relative to the project base point), so a group's "
            "translation stays within one tile. `tile` keeps the objects whose origin is in one 512 m "
            "context tile. Read-only."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=ObjectInstancesParams,
        result=ObjectInstancesResult,
        blobs=(
            BlobSpec(
                "transforms",
                "<f4",
                "(n, 12)",
                "One row per instance, by group: the 3 x 4 transform [R | t], row by row, that maps a point "
                "of the mesh to Godot axes relative to the group's `origin` (not to the project base point).",
            ),
        ),
        errors=_READ_ERRORS,
    ),
)

_JUNCTION_SENTENCE = (
    " A design command that changes a junction's track solves the junction again in the same command: its "
    "station is remapped through the edit's span, its legs keep their ids, and a failed solve keeps the last "
    "good legs and flags the junction with the key (ADR 0020 §5)."
)
_JUNCTION_FOLLOW_SENTENCE = (
    " What stands on the designs it moves follows in the same command, as after a design edit: the placed "
    "objects and generators, the signals of the junction's mode, and the structures (flagged "
    "`structure.station_outside` when their range leaves the design). `spans` names every design it moved, "
    "and `checks` carries the live checks on them."
)
_JUNCTION_METHODS: tuple[MethodSpec, ...] = (
    MethodSpec(
        name="junction.families",
        summary=(
            "The junction families that can be placed (T-187): the built-in synthetic catalogue and the "
            "project's own, each with its name, kind, mode, SHA-256 and a summary (R, 1:n, a, b). `mode` "
            "filters the list. Read-only."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=JunctionFamiliesParams,
        result=JunctionFamiliesResult,
        errors=(ErrorCode.BAD_PARAMS, ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT),
    ),
    MethodSpec(
        name="junction.family_import",
        summary=(
            "Add a junction family (`coypu/junction/1`) to the project from its text, kept by its SHA-256 in "
            "the project file. A family that does not load is refused with its key (`family.*`) and "
            "arguments. One history entry."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=JunctionFamilyImportParams,
        result=JunctionFamilyImportResult,
        errors=_PLACE_ERRORS,
    ),
    MethodSpec(
        name="junction.preview",
        summary=(
            "The ghost of a junction (D32): whether it can be placed, the refusal's key and arguments when "
            "it cannot, its warnings, each leg's centre line (at most one point per metre), the rails as "
            "polylines, the bearers as quads and the extent. Previews are coalesced like `design.preview`: "
            "one superseded by a newer `seq` is answered `superseded`. Read-only."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=JunctionPreviewParams,
        result=JunctionPreviewResult,
        blobs=(
            BlobSpec(
                "leg_points",
                "<f4",
                "(n, 3)",
                "The legs' centre lines, leg by leg in the order of `legs`, in Godot axes relative to the "
                "project base point.",
            ),
            BlobSpec(
                "rail_points",
                "<f4",
                "(n, 3)",
                "The rails' gauge-face lines, rail by rail in the order of `rails`, on the track plane, in "
                "Godot axes relative to the project base point.",
            ),
            BlobSpec(
                "bearer_quads",
                "<f4",
                "(4 * bearer_count, 3)",
                "Four corners per bearer on the track plane, in Godot axes relative to the project base "
                "point.",
            ),
        ),
        errors=(*_READ_ERRORS, ErrorCode.BUSY),
    ),
    MethodSpec(
        name="junction.place",
        summary=(
            "Place a junction on a design of the active variant: it is solved, its family is kept in the "
            "project by SHA-256, and its legs are stored as generated alignment designs. A refusal leaves "
            "nothing behind and carries its key (`junction.*`) and arguments. A symmetrical turnout sits "
            "where its main track ends, within 1 mm. One history entry." + _JUNCTION_FOLLOW_SENTENCE
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=JunctionPlaceParams,
        result=JunctionPlaceResult,
        errors=_PLACE_ERRORS,
    ),
    MethodSpec(
        name="junction.set",
        summary=(
            "Change a junction's station, hand, direction or family (of the same kind) and solve it again. "
            "A refusal changes nothing and carries its key. One history entry." + _JUNCTION_FOLLOW_SENTENCE
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=JunctionSetParams,
        result=JunctionSetResult,
        errors=_PLACE_ERRORS,
    ),
    MethodSpec(
        name="junction.delete",
        summary=(
            "Delete a junction and its generated legs. A design that continues from a leg is kept and "
            "detached, with a warning. The objects and structures on a deleted leg are kept and flagged, "
            "and the signals of its mode run again. One history entry."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=JunctionDeleteParams,
        result=JunctionDeleteResult,
        errors=_PLACE_ERRORS,
    ),
    MethodSpec(
        name="junction.list",
        summary=(
            "The junctions of the active variant, with their placements, status, legs and extents. Read-only."
            + _JUNCTION_SENTENCE
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=JunctionListParams,
        result=JunctionListResult,
        errors=_READ_ERRORS,
    ),
    MethodSpec(
        name="junction.get",
        summary="One junction of the active variant. Read-only.",
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=JunctionGetParams,
        result=JunctionGetResult,
        errors=_READ_ERRORS,
    ),
    MethodSpec(
        name="network.get",
        summary=(
            "The network of one mode in the active variant, derived from its designs, derived tracks, "
            "generated legs and junctions (ADR 0020 §4): nodes with their kind, position and routes, and "
            "links with their design and station range. Ends that meet within 1 mm and 1e-6 rad get a "
            "`connection` node, free ends a `buffer_stop`. Cached by document revision. Read-only."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=NetworkGetParams,
        result=NetworkGetResult,
        errors=_READ_ERRORS,
    ),
    MethodSpec(
        name="generator.mesh",
        summary=(
            "The swept meshes of a rule generator whose layout sweeps a section (T-198; today the platform): "
            "each generated section's extrusion profile carried along its edge (`platform.edge`) in the "
            "canted track plane, one chunk per object, with the blob layout and `tile_origin` of "
            "`junction.mesh`. The object's straight instance stays in `object.instances` for picking; the "
            "client draws this mesh in its place. Any other generator is refused with "
            "`generator.no_swept_mesh`. Read-only."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=GeneratorMeshParams,
        result=GeneratorMeshResult,
        blobs=(
            BlobSpec(
                "vertices_<i>",
                "<f4",
                "(n, 3)",
                "Chunk `<i>`'s positions in Godot axes, relative to that chunk's `tile_origin`.",
            ),
            BlobSpec("normals_<i>", "<f4", "(n, 3)", "Unit vertex normals in Godot axes."),
            BlobSpec("uvs_<i>", "<f4", "(n, 2)", "`u` around the profile, `v` the station [m]."),
            BlobSpec("indices_<i>", "<i4", "(m,)", "Triangle indices, clockwise from outside."),
            BlobSpec("material_<i>", "<u2", "(m / 3,)", "Each triangle's index into `materials`."),
        ),
        errors=(*_READ_ERRORS, ErrorCode.BUSY),
    ),
    MethodSpec(
        name="topology.validate",
        summary=(
            "The warnings of the derived network of one mode, each a message key and its arguments with "
            "the node or link it names: the structural checks of the topology graph, a link's station range "
            "outside its design, ends that nearly meet, and flagged junctions. Read-only."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=TopologyValidateParams,
        result=TopologyValidateResult,
        errors=_READ_ERRORS,
    ),
    MethodSpec(
        name="junction.mesh",
        summary=(
            "The mesh of one junction, chunked like `alignment.track_mesh` (float32, tile-local, Godot "
            "axes): rails as extruded rail-head profiles along their gauge-face lines and bearers as boxes, "
            "mapped through the main track's frames so cant and the pivot apply, with a material per role. "
            "Read-only."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=JunctionMeshParams,
        result=JunctionMeshResult,
        blobs=(
            BlobSpec(
                "vertices_<i>",
                "<f4",
                "(n, 3)",
                "Chunk `<i>`'s positions in Godot axes, relative to that chunk's `tile_origin`.",
            ),
            BlobSpec("normals_<i>", "<f4", "(n, 3)", "Unit vertex normals in Godot axes."),
            BlobSpec("uvs_<i>", "<f4", "(n, 2)", "`u` around the profile, `v` the main track's station [m]."),
            BlobSpec("indices_<i>", "<i4", "(m,)", "Triangle indices, clockwise from outside."),
            BlobSpec("material_<i>", "<u2", "(m / 3,)", "Each triangle's index into `materials`."),
        ),
        errors=(*_READ_ERRORS, ErrorCode.BUSY),
    ),
)

_MODEL_METHODS: tuple[MethodSpec, ...] = (
    MethodSpec(
        name="model.import",
        summary=(
            "Import a 3D model (T-192): a glTF 2.0 or GLB file, an OBJ with its MTL colours, or IFC elements "
            "(with the optional ifcopenshell). The file is read in a killable worker process, mapped to z-up "
            "metres (`up_axis` and `unit` override the format's own) and stored once in the project as a "
            "mesh blob by its SHA-256, the reference an item's `model` geometry names. A licence and an "
            "attribution are required. Caps: 5 000 000 triangles, 512 MiB of buffers, 64 levels of "
            "nodes; a buffer outside the model's folder, a truncated or malformed file, an accessor or an "
            "index out of range, and a required extension such as Draco are refused with their keys, and "
            "nothing is stored. Progress phases: `reading`, then `storing`. One history entry, none when the "
            "project holds the model already."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=ModelImportParams,
        result=ModelImportResult,
        errors=(*_PLACE_ERRORS, ErrorCode.BUSY),
    ),
    MethodSpec(
        name="model.make_item",
        summary=(
            "Make a catalogue item (`coypu/item/1`) of an imported model: its geometry is the model, and it "
            "carries the licence and attribution, which are required. The item is kept in the project by its "
            "SHA-256, as `catalogue.import` keeps one, and is placed with `object.place`. One history entry."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=ModelMakeItemParams,
        result=CatalogueImportResult,
        errors=_PLACE_ERRORS,
    ),
)

_STRUCTURE_FOLLOW_SENTENCE = (
    " A structure follows its track through every design edit: its range is remapped through the edit's span "
    "in the same command (ADR 0022 §6), and flagged `structure.station_outside`, not deleted, when it leaves "
    "the track. The next `corridor.build` rebuilds the sections over the ranges it changed."
)
_STRUCTURE_METHODS: tuple[MethodSpec, ...] = (
    MethodSpec(
        name="structure.list",
        summary=(
            "The structures of the active variant (bridges, tunnels, culverts and walls over station ranges, "
            "T-195), each with its family, range, parameters, cleared range and flags; and the families that "
            "can be placed: the project's own and the built-in examples, whose values are round and not "
            "taken from any standard. `alignment_id` keeps the structures on one design. Read-only."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=StructureListParams,
        result=StructureListResult,
        errors=_READ_ERRORS,
    ),
    MethodSpec(
        name="structure.get",
        summary=(
            "One structure with its layout (contract 2): equal spans of at most `max_span_m`, piers from the "
            "deck soffit to the ground less the foundation depth, the abutments, a tunnel's portals and its "
            "`structure.low_cover` warnings, a culvert's centre line out to the corridor's toes, a wall's "
            "rows. Read-only."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=StructureGetParams,
        result=StructureGetResult,
        errors=(*_READ_ERRORS, ErrorCode.BUSY),
    ),
    MethodSpec(
        name="structure.preview",
        summary=(
            "The ghost of a structure over a range before it is placed: its layout and its mesh. A range the "
            "family cannot take is answered with its `key` and `message`, not refused. Previews are "
            "coalesced: one superseded by a newer `seq` is answered `superseded`. Read-only."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=StructurePreviewParams,
        result=StructurePreviewResult,
        blobs=(
            BlobSpec(
                "vertices", "<f4", "(n, 3)", "Vertex positions in Godot axes, relative to `mesh.origin`."
            ),
            BlobSpec("normals", "<f4", "(n, 3)", "Unit vertex normals in Godot axes."),
            BlobSpec(
                "indices",
                "<i4",
                "(m,)",
                "Triangle indices, three per triangle, clockwise seen from the normal.",
            ),
        ),
        errors=(*_READ_ERRORS, ErrorCode.BUSY),
    ),
    MethodSpec(
        name="structure.place",
        summary=(
            "Place a structure on a design of the active variant over `[s_from, s_to]`, from a family (by "
            "its SHA-256 or name) with parameter overrides. The family's text is kept in the project by its "
            "SHA-256. A model reference (T-192) is refused with `structure.model_not_available` for now. "
            "One history entry." + _STRUCTURE_FOLLOW_SENTENCE
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=StructurePlaceParams,
        result=StructurePlaceResult,
        errors=_PLACE_ERRORS,
    ),
    MethodSpec(
        name="structure.set",
        summary=(
            "Change a structure's range, parameter overrides or name. A move clears its "
            "`structure.station_outside` flag once the range lies on its track. One history entry."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=StructureSetParams,
        result=StructureSetResult,
        errors=_PLACE_ERRORS,
    ),
    MethodSpec(
        name="structure.delete",
        summary="Delete structures. One history entry.",
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=StructureDeleteParams,
        result=StructureDeleteResult,
        errors=_PLACE_ERRORS,
    ),
    MethodSpec(
        name="structure.mesh",
        summary=(
            "The triangles of one placed structure, tile-local float32 in Godot axes: a bridge's deck, piers "
            "and abutment walls, a tunnel's lining, a culvert's barrel, a wall's slab. `mesh` is null when "
            "the structure cannot be shown now (its track is missing or its range is off it). Read-only."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=StructureMeshParams,
        result=StructureMeshResult,
        blobs=(
            BlobSpec(
                "vertices", "<f4", "(n, 3)", "Vertex positions in Godot axes, relative to `mesh.origin`."
            ),
            BlobSpec("normals", "<f4", "(n, 3)", "Unit vertex normals in Godot axes."),
            BlobSpec(
                "indices",
                "<i4",
                "(m,)",
                "Triangle indices, three per triangle, clockwise seen from the normal.",
            ),
        ),
        errors=(*_READ_ERRORS, ErrorCode.BUSY),
    ),
)


_ASSEMBLY_ERRORS = (ErrorCode.BAD_PARAMS, ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT, ErrorCode.NOT_FOUND)

_ASSEMBLY_METHODS: tuple[MethodSpec, ...] = (
    MethodSpec(
        name="assembly.preview",
        summary=(
            "The assembly editor's view of an assembly's text (T-194), which need not be imported: the text "
            "is validated and flattened against the project's definitions and the built-in catalogue, and "
            "the reply gives its parts as the tree shows them, each item instance with its mesh key, and "
            "each attach point's frame. A text with no parts yet (`parts: []`) gives its parts and nothing "
            "to draw. A refused text gives no instances and its first `refusal`, with its key, line and "
            "column. An assembly that names itself is a cycle. Previews are coalesced: one superseded by a "
            "newer `seq` is answered `superseded`. Read-only."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=AssemblyPreviewParams,
        result=AssemblyPreviewResult,
        blobs=(
            BlobSpec(
                "transforms",
                "<f4",
                "(n, 12)",
                "One row per instance, parallel to `instances`: the 3 x 4 transform [R | t], row by row, "
                "from the item's frame to Godot axes about the assembly's origin (no base point).",
            ),
            BlobSpec(
                "points",
                "<f4",
                "(m, 12)",
                "One row per attach point, parallel to `points`: its frame as a 3 x 4 [R | t], row by row, "
                "in Godot axes about the assembly's origin.",
            ),
        ),
        errors=(*_ASSEMBLY_ERRORS, ErrorCode.BUSY),
    ),
    MethodSpec(
        name="assembly.edit",
        summary=(
            "Apply one structured edit to an assembly's text and return the new text (T-194): `add_part`, "
            "`remove_part`, `set_rotation` (degrees about the part's attach axis, the z axis of its attach "
            "frame), `set_parameter` (a part's, or with an empty `name` the assembly's own) or `rename` (the "
            "attaches that name the part follow). Every line the edit does not change keeps its bytes, "
            "comments and key order included; the lines it adds follow the schema's order. The result is "
            "validated and flattened: a cycle, an unknown point or part, a bad expression, more than 256 "
            "parts and a text over 1 MiB are refused with their keys, and with the line and column where "
            "they have one. Nothing in the project changes. Read-only."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=AssemblyEditParams,
        result=AssemblyTextResult,
        errors=_ASSEMBLY_ERRORS,
    ),
    MethodSpec(
        name="assembly.format",
        summary=(
            "The canonical text of an assembly (T-194): the keys in the schema's order, each number in its "
            "shortest round-trip form, block style, indents of 2, LF, and every comment kept. A canonical "
            'text formats to itself. It is what "Save to project" imports with `catalogue.import`, and its '
            "`sha256` is the definition's identity there. A text `assembly.preview` refuses is refused with "
            "its key. Read-only."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=AssemblyFormatParams,
        result=AssemblyTextResult,
        errors=(ErrorCode.BAD_PARAMS, ErrorCode.NO_SESSION),
    ),
)

_MEASURE_METHODS: tuple[MethodSpec, ...] = (
    MethodSpec(
        name="measure.points",
        summary=(
            "Measure points (T-202), in float64: each point's station, offset and height above the top of "
            "rail on a design, cant included (its LRS coordinates through `lrs.frames`), against "
            "`design_id` or else the nearest design within 20 m; each segment's 3D, horizontal and vertical "
            "length and grade; the polyline's length; and, `closed`, the horizontal area. A point with "
            "`snap` is snapped first: to an attach point within 0.5 m, an end of a structure within 3 m, or "
            "the nearest design "
            "within 20 m (the station rounded to `station_step`, the offset to `offset_step` or 0 on the "
            "axis), at the height reference's height. At most 10 000 points. Requests with a `seq` above 0 "
            "are coalesced: one superseded by a newer `seq` is answered `superseded`. Read-only."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=MeasurePointsParams,
        result=MeasurePointsResult,
        errors=(*_READ_ERRORS, ErrorCode.BUSY),
    ),
)

FEATURE_METHODS: tuple[tuple[MethodSpec, ...], ...] = (
    VARIANT_METHODS,
    # T-210: the WBS tree, its templates, the assignments and the project settings
    WBS_METHODS,
    # T-222: the IFC export foundation
    IFC_METHODS,
    # T-215 B: the sheet sets and sheets, their viewports and the drawings' definitions and composition
    DRAWINGS_METHODS,
    # T-229 A: the review topics and their snapshots (ADR 0028 §5)
    REVIEW_METHODS,
    # T-211 B: the quantity records, their grouping and the job that computes them (ADR 0027 §1)
    QUANTITY_METHODS,
    # T-228: the glTF scene export (ADR 0028 §6)
    INTEROP_METHODS,
    # T-234: the scene's sun (ADR 0025 §2)
    SCENE_METHODS,
    # T-212: the price lists and the estimate (ADR 0027 §5)
    COST_METHODS,
    # T-213: the quantity and cost reports (ADR 0027 §8)
    REPORT_METHODS,
    # T-235 B: the camera paths and their bake (ADR 0025 §4)
    CAMERA_PATH_METHODS,
    # T-282: the cable routes, the cables and their scene (ADR 0031)
    CABLE_METHODS,
    # T-330: the drainage network, its scene and its preview (ADR 0033)
    DRAINAGE_METHODS,
    # T-236 A: the Blender bridge: its status, the offline render and the encode (ADR 0025 §7)
    RENDER_METHODS,
    # T-255: the COYPU archive's scenarios, a read
    COYPU_METHODS,
    # T-261: the catalogue packs, a read and a command
    PACK_METHODS,
    # T-260: the lines, alignments and surfaces a region's targets and daylight can name, a read
    SECTION_TARGET_METHODS,
    # T-322: the volumes of a corridor's solids, a read
    SOLID_METHODS,
    # T-265: a street's carriageway, a read
    ROAD_METHODS,
    # T-280: where the roads cross the tracks, and a level crossing's sight triangles, two reads
    CROSSING_METHODS,
    DRAW_METHODS,
    # T-264: a gauge outline imported into a rule pack, a command
    GAUGE_METHODS,
    # T-266: a rule pack's details with its sources, and the bundled catalogue packs, two reads
    SOURCE_METHODS,
    # T-275: the place labels, three commands and three reads
    LABEL_METHODS,
    # T-295: the service plans, two commands and two reads
    RUN_PLAN_METHODS,
    # T-311: the timetables, five commands and seven reads
    TIMETABLE_METHODS,
    # T-283: a DXF's preview and file states, the model as one DXF, and a drawn line as a design
    DXF_METHODS,
    # T-278: materials with textures
    MATERIAL_METHODS,
    # T-293: the check report, a read and the job that writes it
    CHECK_REPORT_METHODS,
    # T-314: the point clouds, five reads
    POINTCLOUD_METHODS,
    REALITYMESH_METHODS,
    # T-312: the external references, their roots and the pack (ADR 0032)
    REFERENCE_METHODS,
    # T-309: the map's scale and the setting-out table, two reads and a job
    ACCURACY_METHODS,
    # T-326: the recovery copies of unsaved work, the app's own
    recovery_methods(ProjectOpenResult),
    # T-342: whether the project's file was replaced on disk, a read
    PROJECT_FILE_METHODS,
)
"""The feature modules' method tuples (T-208, Part D). Each `messages_<feature>.py` exposes its tuple; add it
here and its methods join the table at the slot in `_METHODS_AS_DECLARED`. See docs/tasks/README.md, "Adding
methods"."""
_FEATURE_METHODS_FLAT: tuple[MethodSpec, ...] = tuple(spec for group in FEATURE_METHODS for spec in group)

_METHODS_AS_DECLARED: tuple[MethodSpec, ...] = (
    MethodSpec(
        name="session.hello",
        summary=(
            "Authenticate the connection and negotiate the protocol version. "
            '`role: "app"` marks the app\'s own connection (one at a time). '
            '`join: "app"` shares the app connection\'s session, with `scope` '
            '"read" (no change of state) or "full". The app\'s session ends when its connection closes: the '
            "joined connections then get `session.ended` and E_NO_SESSION."
        ),
        stability=Stability.STABLE,
        mutates=True,
        params=SessionHelloParams,
        result=SessionHelloResult,
        errors=(ErrorCode.BAD_PARAMS, ErrorCode.UNAUTHORIZED, ErrorCode.NOT_FOUND),
    ),
    MethodSpec(
        name="session.ping",
        summary="Liveness probe for the client heartbeat (ADR 0003, 2 s interval).",
        stability=Stability.STABLE,
        mutates=False,
        params=SessionPingParams,
        result=SessionPingResult,
        errors=(ErrorCode.BAD_PARAMS, ErrorCode.NO_SESSION),
    ),
    MethodSpec(
        name="job.cancel",
        summary=(
            "Cancel the request this connection sent under `job_id` (T-163). It is answered at once, never "
            "after the request it cancels. The request then fails with `E_CANCELLED` and changes nothing: "
            "its reader threads and child processes stop within a second. `cancelled` is false when no "
            "request of this connection runs under the id: it has ended already, or it never ran. A "
            "connection cannot cancel another connection's request."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=JobCancelParams,
        result=JobCancelResult,
        errors=(ErrorCode.BAD_PARAMS, ErrorCode.NO_SESSION),
    ),
    MethodSpec(
        name="project.new",
        summary=(
            "Open a new, empty project, optionally pinning its CRS and base point. A connection that joined "
            "the app's session is refused with `E_BUSY` while the project has unsaved changes: the app's "
            "project is then left as it was, so the app must save it first. The refusal is decided at the "
            "request's turn in the session's write order. With `template` (a name `template.list` gives), "
            "the project records the template's text, name and SHA-256 in its `definition` table, and its "
            "CRS defaults to the template's; an unknown or unreadable template is refused with "
            "`E_BAD_PARAMS` and the current project stays."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=ProjectNewParams,
        result=ProjectInfoResult,
        errors=(ErrorCode.BAD_PARAMS, ErrorCode.NO_SESSION, ErrorCode.FORBIDDEN),
    ),
    MethodSpec(
        name="project.get",
        summary="Return the current project's state.",
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=None,
        result=ProjectInfoResult,
        errors=(ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT),
    ),
    MethodSpec(
        name="project.save",
        summary=(
            "Save the current project to a `.coypub` file, atomically: a temporary file beside the target is "
            "written, fsynced and renamed over it, so a failed save leaves the old file as it was. `path` "
            "absent saves to the project's own file (`E_BAD_PARAMS` if it has none yet); a `path` is Save "
            "As. The path must be absolute, end in `.coypub`, lie in an existing folder and outside the "
            "repository. "
            "Each imported file is written into the file from the project's working store, streamed, and "
            "its SHA-256 is checked as it is written. A source too large for a project file (more than 1000 "
            "files, more than 4 GiB, or a file over 1 GB), or a project of more than 256 sources, refuses "
            "the save with `E_BAD_PARAMS`, and nothing is written. A read-only project is refused with "
            "`E_READ_ONLY`. A save to a file whose lock another live process holds is refused with "
            "`E_BAD_PARAMS`, and nothing is written. A save to a new file takes that file's lock. When the "
            "project's own file was replaced on disk since it was opened or saved, the save is refused with "
            "`E_FILE_REPLACED`, whose `found` is the SHA-256 of the content that is there now, and nothing "
            "is written. `overwrite` with that value replaces it, and only it: ask the user first, or save "
            "under another name. Afterwards the project is named after the file and is clean."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=ProjectSaveParams,
        result=ProjectInfoResult,
        errors=(
            ErrorCode.BAD_PARAMS,
            ErrorCode.NO_SESSION,
            ErrorCode.NO_PROJECT,
            ErrorCode.INTERNAL,
            ErrorCode.BUSY,
            ErrorCode.FORBIDDEN,
            ErrorCode.FILE_REPLACED,
        ),
        effects=("file_write",),
    ),
    MethodSpec(
        name="project.open",
        summary=(
            "Open a `.coypub` file, replacing the current project only when the whole file has been read and "
            "checked. Opening never modifies the file. The project is editable when this process takes the "
            "file's lock (`<file>.lock` beside it). A live lock held by another process makes the project "
            "read-only: `read_only` is true, `holder` names the process, and every change is refused with "
            "`E_READ_ONLY`. A lock whose process has stopped on this host is taken over, with a warning if "
            "it was another user's. A file that is not SQLite, has no COYPU Builder `app`, fails SQLite's "
            "quick check, or was written by a newer schema "
            "is refused with `E_BAD_PARAMS` and the current project stays as it was. An older schema is "
            "upgraded in a temporary copy only. Each file source's files are extracted into a new working "
            "store, checked against their SHA-256, and read again with the recorded settings. A source "
            "whose files the file does not hold, or whose reader or provider fails, opens unavailable with "
            "a warning. The warnings of an open are raised again on each open, and are not saved. A file "
            "with more than 256 sources is refused, and so is a file source whose input type the project "
            "does not hold and whose reader is not installed. Afterwards the project is named after the file "
            "and is clean. A connection that joined the app's session is refused with `E_BUSY` while the "
            "project has unsaved changes, and the project stays as it was. The check is made at the "
            "request's turn in the session's write order."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=ProjectOpenParams,
        result=ProjectOpenResult,
        errors=(
            ErrorCode.BAD_PARAMS,
            ErrorCode.NO_SESSION,
            ErrorCode.NOT_FOUND,
            ErrorCode.INTERNAL,
            ErrorCode.BUSY,
            ErrorCode.FORBIDDEN,
        ),
    ),
    MethodSpec(
        name="import.landxml",
        summary="Import alignments from a LandXML file into the current project.",
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=ImportLandxmlParams,
        result=ImportLandxmlResult,
        errors=(
            ErrorCode.BAD_PARAMS,
            ErrorCode.NO_SESSION,
            ErrorCode.NO_PROJECT,
            ErrorCode.NOT_FOUND,
            ErrorCode.EMPTY,
            ErrorCode.CRS_REQUIRED,
            ErrorCode.BUSY,
            ErrorCode.FORBIDDEN,
        ),
    ),
    MethodSpec(
        name="import.coypu",
        summary=(
            "Import a .coypu archive: its embedded LandXML alignment(s), its stops, one trainset per vehicle "
            "of the archive (linked to the catalogue entry its name matches, else a plain consist of its "
            "length, its rows kept for `kinematics.compute`), every saved kinematics run normalised and "
            "attached to its vehicle's trainset, and its scenario matrix for `coypu.scenarios` (T-255). "
            "A vehicle whose run arrays are absent or empty has no run, and one `coypu.runs_not_saved` "
            "warning names those vehicles; a run with some arrays missing or of different lengths refuses "
            "the archive."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=ImportCoypuParams,
        result=ImportCoypuResult,
        errors=(
            ErrorCode.BAD_PARAMS,
            ErrorCode.NO_SESSION,
            ErrorCode.NO_PROJECT,
            ErrorCode.NOT_FOUND,
            ErrorCode.EMPTY,
            ErrorCode.CRS_REQUIRED,
            ErrorCode.BUSY,
            ErrorCode.FORBIDDEN,
        ),
    ),
    MethodSpec(
        name="import.kinematics",
        summary=(
            "Import a standalone kinematics CSV (either dialect) attached to an already-imported alignment "
            "or to a design (its entity id, T-173); a run attached to a design is stale once the design "
            "changes."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=ImportKinematicsParams,
        result=ImportKinematicsResult,
        errors=(
            ErrorCode.BAD_PARAMS,
            ErrorCode.NO_SESSION,
            ErrorCode.NO_PROJECT,
            ErrorCode.NOT_FOUND,
            ErrorCode.BUSY,
            ErrorCode.FORBIDDEN,
        ),
    ),
    MethodSpec(
        name="import.inspect",
        summary=(
            "Read a context-data source cheaply (terrain, imagery, later buildings, vegetation, water) and "
            "report its format, declared CRS (null when it has none, with a warning), extent, counts and "
            "proposed import settings. For files whose names are ČÚZK SM5 map-sheet codes (for example "
            "`KRAV82.zip`), it also returns `attribution_hint` (`© ČÚZK`) and fills `licence_hint` where "
            "the reader gave none (`CC BY 4.0`): a guess that the client shows prefilled and editable, "
            "recorded only if `import.run` sends it back. Providers get no hint. Step one of ADR 0009's "
            "inspect, confirm, "
            "import. Give exactly one "
            "of `path` and `paths` (several files of one format, e.g. the sheets of one survey, are one "
            "source: counts are summed, extents united, and differing declared CRSs are warned about and "
            "reported as null); every path must be absolute. `format_id` picks a reader instead of "
            "sniffing; a ZIP holding a single supported file reads like the bare file. Needs no project. "
            "Instead of files, `provider` (with an optional `query`) inspects an online source: the report "
            "counts the sheets or tiles the query's clip selects, their size, and proposes the settings "
            "(including the clip); it fetches index files only, never the data, and needs a project with a "
            "CRS (`E_NO_PROJECT`, `E_CRS_REQUIRED`). An unknown provider or a bad query is `E_BAD_PARAMS`; "
            "a service that cannot be reached is `E_BAD_PARAMS` with the reason."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=ImportInspectParams,
        result=ImportInspectResult,
        errors=(
            ErrorCode.BAD_PARAMS,
            ErrorCode.NO_SESSION,
            ErrorCode.NOT_FOUND,
            ErrorCode.INTERNAL,
            ErrorCode.BUSY,
            ErrorCode.NO_PROJECT,
            ErrorCode.CRS_REQUIRED,
            ErrorCode.EMPTY,
        ),
        effects=("network",),
    ),
    MethodSpec(
        name="import.run",
        summary=(
            "Import a context-data source with the confirmed `settings`, exactly as given except that a "
            "raster "
            ""
            "nodata is recorded as cast to the raster's sample type (F51), and record it as a "
            "`SourceDataset` "
            ""
            "with licence, attribution and provenance. A source with no declared CRS and no "
            "`settings.horizontal_crs` is refused with `E_CRS_REQUIRED`, never guessed; the project must "
            "have "
            ""
            "a CRS. Every object gets a GUID. `reimport_of` names an earlier source of the same kind and "
            "format: objects are matched on their own source key, matched ones keep their GUID, and the "
            "source "
            ""
            "keeps its id. Without it the import is a new source with all-new GUIDs. Counts report added, "
            "changed, unchanged and removed objects, and `changes`, the change report of a re-import (null "
            "for a new import). A file source too large for a project file "
            "(see `project.save`) "
            "imports with a warning, and the project then cannot be saved with it. "
            "For files, a non-empty `attribution` and `licence` are "
            "recorded on the dataset; a re-import that sends neither keeps the previous source's values (the "
            "unknown placeholder is not kept, so the reader's hint applies). With `provider` either one is "
            "`E_BAD_PARAMS`: attribution and licence come from the provider. Give exactly one of "
            "`path` and `paths`; every path must be absolute. With `paths` all files must resolve to the "
            "same reader (mixed formats are `E_BAD_PARAMS`) and each file yields its own objects. "
            "`provider` (with `query`) is the third alternative: exactly one of `path`, `paths` and "
            "`provider`. The provider's files are fetched into its per-user cache (never the repository or "
            "the data folder), read by the ordinary readers, and the source records a provider origin "
            "(provider id, canonical query, file hashes), the provider's licence and attribution. A clip "
            "left out of `settings` defaults to the query's. `reimport_of` fetches again, reconciles on "
            "the object keys (sheet codes, tile names) and keeps the GUIDs. The result shape is the same."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=ImportRunParams,
        result=ImportRunResult,
        errors=(
            ErrorCode.BAD_PARAMS,
            ErrorCode.NO_SESSION,
            ErrorCode.NO_PROJECT,
            ErrorCode.NOT_FOUND,
            ErrorCode.EMPTY,
            ErrorCode.CRS_REQUIRED,
            ErrorCode.INTERNAL,
            ErrorCode.BUSY,
            ErrorCode.FORBIDDEN,
        ),
        effects=("network",),
    ),
    MethodSpec(
        name="source.list",
        summary=(
            "List the context-data sources of the current project, one summary each, in this order: terrain "
            "sources in precedence order (the finest resolution band first, then a user's file before a "
            "provider's data, then the newest import first), imagery sources finest layer first (the newest "
            "import first among equals), and every other kind in import order. Hidden and unavailable "
            "sources keep their place. `shown` is false while the user hides the source; `resolution_m` is a "
            "terrain source's recorded resolution [m] and null for other kinds; `read_only` names the fields "
            "that `source.update` refuses for the source. `available` is false for a source a project file "
            "opened without its data (see `project.open`)."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=None,
        result=SourceListResult,
        errors=(ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT),
    ),
    MethodSpec(
        name="source.get",
        summary=(
            "Fetch one source's full provenance record: origin with file hashes, the settings as confirmed, "
            "declared and effective CRS, the transformation used, licence, attribution, import time, tool "
            "version, every object's key and GUID, and for terrain the declared resolution [m] that orders "
            "the sources (finest first)."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=SourceGetParams,
        result=SourceDatasetDTO,
        errors=(ErrorCode.BAD_PARAMS, ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT, ErrorCode.NOT_FOUND),
    ),
    MethodSpec(
        name="source.update",
        summary=(
            "Change one source's name, attribution, licence, surface-model flag, shown flag or opacity, and "
            "return its summary. A name, attribution or licence is metadata: it gives no new terrain or "
            "imagery revision and rebuilds nothing. The surface-model flag of a terrain source, and its "
            "shown flag, give a new terrain revision, and with it a new imagery revision; a hidden terrain "
            "source is left out of every terrain and imagery result. Hiding an imagery source, or changing "
            "its opacity (0 to 1, imagery only), gives a new imagery revision only. A field the source's "
            "`read_only` names, and an invalid value, is refused and changes nothing. The project becomes "
            "unsaved."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=SourceUpdateParams,
        result=SourceSummary,
        errors=(
            ErrorCode.BAD_PARAMS,
            ErrorCode.NO_SESSION,
            ErrorCode.NO_PROJECT,
            ErrorCode.NOT_FOUND,
            ErrorCode.FORBIDDEN,
        ),
    ),
    MethodSpec(
        name="source.remove",
        summary=(
            "Remove one imported source from the project and return its id and kind. A terrain source gives "
            "a new terrain revision, an imagery source a new imagery revision, and the working copies that "
            "no other source uses are discarded. The project file on disk is unchanged until the next save, "
            "so reopening without saving brings the source back. The removal is one history entry: "
            "`history.undo` brings the source back from the bodies the working copy keeps. The project "
            "becomes unsaved."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=SourceRemoveParams,
        result=SourceRemoveResult,
        errors=(
            ErrorCode.BAD_PARAMS,
            ErrorCode.NO_SESSION,
            ErrorCode.NO_PROJECT,
            ErrorCode.NOT_FOUND,
            ErrorCode.FORBIDDEN,
            ErrorCode.BUSY,
        ),
    ),
    MethodSpec(
        name="source.changes",
        summary=(
            "Fetch a source's last change report: the objects added, changed and removed by its last "
            "re-import, or by its last open that read it differently, each with its key, GUID, subclass and "
            "anchor, the unchanged count, and the overrides dropped because their object is gone (listed in "
            "`orphaned_overrides`, counted by `orphaned_count`). Each list "
            "holds at most 2 000 entries; `truncated` says one was cut and the counts stay exact. `changes` "
            "is null when the source has no report. An anchor is in Godot axes relative to the base point, "
            "float32."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=SourceChangesParams,
        result=SourceChangesResult,
        errors=(ErrorCode.BAD_PARAMS, ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT, ErrorCode.NOT_FOUND),
    ),
    MethodSpec(
        name="context.override",
        summary=(
            "Set or clear the user's decision about one context object: `hidden` takes it out of every "
            "context tile and mesh, `height_m` replaces a building's height (between 2 and 400 m, the "
            "computed height is kept beside it), and `note` is free text of at most 200 characters. All "
            "three at their defaults remove the object's override, and the call answers null. The source's "
            "tiles change revision, and the project becomes unsaved. A height on a non-building, a note that "
            "is not plain text, an object of a terrain or imagery source, and a new override once the "
            "project holds 100 000 of them (changing or clearing one is still allowed) are refused with "
            "`E_BAD_PARAMS`; an unknown object is refused with `E_NOT_FOUND`. Overrides are saved with the "
            "project, and a re-import keeps the ones whose object it matches."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=ContextOverrideParams,
        result=ContextOverrideResult,
        errors=(
            ErrorCode.BAD_PARAMS,
            ErrorCode.NO_SESSION,
            ErrorCode.NO_PROJECT,
            ErrorCode.NOT_FOUND,
            ErrorCode.FORBIDDEN,
        ),
    ),
    MethodSpec(
        name="context.overrides",
        summary=(
            "List the user's object overrides, of one source or of every source in source order. Each "
            "carries its object GUID, source, hidden flag, height and note."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=ContextOverridesParams,
        result=ContextOverridesResult,
        errors=(ErrorCode.BAD_PARAMS, ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT, ErrorCode.NOT_FOUND),
    ),
    MethodSpec(
        name="plugins.list",
        summary=(
            "List the reader and provider plugins found as entry points, with their state: `loaded` "
            "(allow-listed and imported), `available` (found but not in the user's allow-list, never "
            "imported) or `failed` (allow-listed but raised on load, with the error). Also reports problems "
            "with the per-user `config.toml`."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=None,
        result=PluginsListResult,
        errors=(ErrorCode.NO_SESSION,),
    ),
    MethodSpec(
        name="crs.search",
        summary=(
            "Search the EPSG coordinate reference systems by code or by the words of their name, ignoring "
            "case, diacritics, spaces and hyphens (`krovak` finds `Křovák`, `sjtsk` finds `S-JTSK`); each "
            "word matches a code by prefix or a name by substring. `kind` is one of `projected`, "
            "`geographic` (2D and 3D), `vertical`, `compound`, or `horizontal` (projected plus 2D "
            "geographic, the CRSs `import.run` takes as `horizontal_crs`); an empty string or no `kind` "
            "means any. Any other value is `E_BAD_PARAMS`. Read-only; needs no project."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=CrsSearchParams,
        result=CrsSearchResult,
        errors=(ErrorCode.BAD_PARAMS, ErrorCode.NO_SESSION),
    ),
    MethodSpec(
        name="import.formats",
        summary=(
            "List the registered source readers (format, kinds, suffixes) and context-data providers (title, "
            "description, kinds, licence, attribution, notices, default query) that `import.inspect` and "
            "`import.run` accept. Read-only; needs no project."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=None,
        result=ImportFormatsResult,
        errors=(ErrorCode.NO_SESSION,),
    ),
    MethodSpec(
        name="alignment.frame_table",
        summary="Bake a dense, render-ready frame table for one alignment.",
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=AlignmentFrameTableParams,
        result=AlignmentFrameTableResult,
        blobs=(
            BlobSpec("station", "<f4", "(n,)", "Absolute station along the alignment [m]."),
            BlobSpec(
                "station_rest",
                "<f4",
                "(n,)",
                "What the 32 bits of `station` leave out [m]: their sum in 64 bits is the station.",
            ),
            BlobSpec(
                "position",
                "<f4",
                "(n, 3)",
                "Track-plane centre in Godot axes, relative to the project base point [m].",
            ),
            BlobSpec(
                "rotation",
                "<f4",
                "(n, 4)",
                "Orientation quaternion (x, y, z, w) mapping the local (tangent, left, up) frame into "
                "Godot axes.",
            ),
            BlobSpec("roll", "<f4", "(n,)", "Roll about the tangent from cant [rad]."),
            BlobSpec(
                "pitch", "<f4", "(n,)", "Pitch from the vertical profile gradient [rad], positive climbing."
            ),
            BlobSpec("cant_mm", "<f4", "(n,)", "Superelevation [mm]."),
            BlobSpec("curvature", "<f4", "(n,)", "Signed horizontal curvature [1/m]."),
            BlobSpec("gradient", "<f4", "(n,)", "Vertical gradient [dimensionless]."),
            BlobSpec("elevation", "<f4", "(n,)", "Profile elevation at the pivot [m]."),
            BlobSpec("segment_index", "<i4", "(n,)", "Index of the horizontal segment containing this row."),
        ),
        errors=(
            ErrorCode.BAD_PARAMS,
            ErrorCode.NO_SESSION,
            ErrorCode.NO_PROJECT,
            ErrorCode.NOT_FOUND,
            ErrorCode.BUSY,
        ),
    ),
    MethodSpec(
        name="alignment.track_mesh",
        summary=(
            "Bake two swept rails plus one default ballast prism for one alignment, chunked and tile-local "
            "(ADR 0004): every vertex is relative to its own chunk's tile_origin, never in absolute "
            "project coordinates. `metadata_only` returns every chunk's info and no blobs, so a client can "
            "learn the chunk count before paging by `chunk_index`; it bakes no geometry. `chunk_indices` "
            "returns several chunks in one reply, in ascending order without repeats (T-185). An index the "
            "alignment does not have is refused with E_NOT_FOUND, which names it; `chunk_index` and "
            "`chunk_indices` together are refused with E_BAD_PARAMS. Baked chunks are kept by the "
            "alignment's content, so an edit never serves a chunk baked before it. `ranges` lists the "
            "sleeper type, the fastening and the rail profile of every stretch, from the design's sections; "
            "the rails are swept with that profile (T-279)."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=AlignmentTrackMeshParams,
        result=AlignmentTrackMeshResult,
        blobs=(
            BlobSpec(
                "vertices_<i>_<surface>",
                "<f4",
                "(n, 3)",
                "Naming scheme, one quadruplet of blobs per (chunk_index, surface) pair actually present in "
                "`chunks`: `<i>` is that entry's `chunk_index`, `<surface>` its `surface` "
                "('rail_left' | 'rail_right' | 'ballast'), e.g. `vertices_3_ballast`. Positions in Godot "
                "axes, relative to that entry's `tile_origin` -- never absolute.",
            ),
            BlobSpec(
                "normals_<i>_<surface>",
                "<f4",
                "(n, 3)",
                "Same naming scheme as `vertices_<i>_<surface>`; unit outward normals in Godot axes.",
            ),
            BlobSpec(
                "uvs_<i>_<surface>",
                "<f4",
                "(n, 2)",
                "Same naming scheme. `u` is accumulated perimeter distance around the profile; `v` is "
                "absolute station [m], so it matches exactly across a shared chunk boundary.",
            ),
            BlobSpec(
                "indices_<i>_<surface>",
                "<i4",
                "(m,)",
                "Same naming scheme. Triangle indices into that same blob's vertices, wound "
                "clockwise as seen from outside (Godot's front face).",
            ),
        ),
        errors=(
            ErrorCode.BAD_PARAMS,
            ErrorCode.NO_SESSION,
            ErrorCode.NO_PROJECT,
            ErrorCode.NOT_FOUND,
            ErrorCode.BUSY,
        ),
    ),
    MethodSpec(
        name="alignment.ground_profile",
        summary=(
            "Sample the terrain analysis surface, bare ground only, under one alignment: the ground line "
            "under the centreline beside the rail profile, and the cut and fill area per station from a "
            "formation template "
            "(level across, 1.5:1 slopes by default). Stations are `station_from`, every round chainage (a "
            "multiple of `spacing_m`) strictly between, and `station_to` (the extent by default); "
            "they must lie inside the alignment. A request over the work budget (12 000 000 terrain samples "
            "or "
            "100 000 stations) is `E_BAD_PARAMS`. Volumes are by average end area and never bridge a station "
            "with no ground; `no_ground_spans` reports the first and last such station of each run (water, a "
            "bridge). Read-only, and it runs off the event loop."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=GroundProfileParams,
        result=GroundProfileResult,
        blobs=(
            BlobSpec("station", "<f8", "(n,)", "Absolute station along the alignment [m]."),
            BlobSpec("rail_h", "<f8", "(n,)", "Profile elevation at the centreline (the rail) [m]."),
            BlobSpec(
                "ground_h",
                "<f8",
                "(n,)",
                "Ground under the centreline [m]; NaN where there is none (flags 1 and 9).",
            ),
            BlobSpec(
                "source",
                "<u1",
                "(n,)",
                "Index into `source_ids`: the source that gave the centreline ground, or on flag 9 the "
                "surface model at the centreline; 255 where none did.",
            ),
            BlobSpec("cut_area", "<f8", "(n,)", "Cut area of the section [m^2]; 0 where there is no ground."),
            BlobSpec(
                "fill_area", "<f8", "(n,)", "Fill area of the section [m^2]; 0 where there is no ground."
            ),
            BlobSpec(
                "flags",
                "<u1",
                "(n,)",
                "Bits: 1 = no bare ground under the centreline, alone or with 8; 8 = a surface model covers "
                "the centreline, always with 1 (flag 9 is both); 2 = no daylight point in the ground that "
                "exists on a side, which also holds where the ground ends before the section's limit (with "
                "4); "
                "4 = ground missing somewhere across the section (the areas use only the ground there is).",
            ),
        ),
        errors=(
            ErrorCode.BAD_PARAMS,
            ErrorCode.NO_SESSION,
            ErrorCode.NO_PROJECT,
            ErrorCode.NOT_FOUND,
            ErrorCode.INTERNAL,
            ErrorCode.BUSY,
        ),
    ),
    MethodSpec(
        name="alignment.bands",
        summary=(
            "Read the bands under a longitudinal profile, for an imported alignment or a design, over "
            "`station_from` to `station_to` (the extent by default; inside the alignment). In station order: "
            "each plan element with its R, its clothoid A and the side it turns to (a design's R and A are "
            "its PIs' own); each grade, in per mille, and vertical curve with its radius, and the VPIs; each "
            "interval of the cant profile; a tick every 100 m and at every plan and vertical element "
            "boundary, with the design height and the bare ground under the centreline (sampled as "
            "`alignment.ground_profile` samples it; null where there is none); and a design's chainage "
            "breaks. Elements are whole, not cut at the range. Values are the evaluated alignment's float64. "
            "Read-only, and it runs off the event loop."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=AlignmentBandsParams,
        result=AlignmentBandsResult,
        errors=(
            ErrorCode.BAD_PARAMS,
            ErrorCode.NO_SESSION,
            ErrorCode.NO_PROJECT,
            ErrorCode.NOT_FOUND,
            ErrorCode.INTERNAL,
            ErrorCode.BUSY,
        ),
    ),
    MethodSpec(
        name="terrain.tiles",
        summary=(
            "List the terrain display tiles of one level (0 to 4; edge 512 m * 2**level) that cover the "
            "project's terrain sources, metadata only: `level`, `ix`, `iy`, `edge_m`, `tile_origin` "
            "(Godot axes relative to the base point; its y is the tile's minimum valid height) and "
            "`valid_fraction`, plus the `revision` that changes whenever the sources change. Tiles are "
            "regular 129 x 129 heightfields derived from the analysis surface, for display only. A project "
            "without terrain returns an empty list. Page by calling `terrain.tile` for each listed tile. "
            "`source_ids` names the terrain sources in precedence order (finest declared resolution first, "
            "the newest import first among equals): the index into it is what each tile's `source_index` "
            "blob holds. `warnings` also report the height step along each seam between two sources, as "
            "mean and 95th percentile of the absolute difference."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=TerrainTilesParams,
        result=TerrainTilesResult,
        errors=(ErrorCode.BAD_PARAMS, ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT, ErrorCode.BUSY),
    ),
    MethodSpec(
        name="terrain.tile",
        summary=(
            "Fetch one terrain display tile listed by `terrain.tiles`: its metadata plus the `heights` and "
            "`source_index` blobs. `revision` must be the one the list returned; a stale revision, or a "
            "tile not in the list, is `E_NOT_FOUND`, and the client re-lists instead of mixing old and new "
            "tiles. `source_ids` is the ordered source list of that revision."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=TerrainTileParams,
        result=TerrainTileResult,
        blobs=(
            BlobSpec(
                "heights",
                "<f4",
                "(129, 129)",
                "Heights in metres relative to the y of `tile_origin`; row 0 is the south edge, column 0 the "
                "west edge, spacing `edge_m / 128`. NaN where the tile has no data. Position the node at "
                "`tile_origin`; the origin is never folded into the values.",
            ),
            BlobSpec(
                "source_index",
                "<u1",
                "(129, 129)",
                "Which source answered at each sample, laid out like `heights`: an index into `source_ids` "
                "(0 = the finest source), 255 where no source has data. One byte per sample (byte order does "
                "not apply); written as `<u1` on the wire, as the other blobs are written `<`.",
            ),
        ),
        errors=(
            ErrorCode.BAD_PARAMS,
            ErrorCode.NO_SESSION,
            ErrorCode.NO_PROJECT,
            ErrorCode.NOT_FOUND,
            ErrorCode.BUSY,
        ),
    ),
    MethodSpec(
        name="context.tiles",
        summary=(
            "List the context tiles that hold features: one entry per tile of the level-0 grid (512 m) and "
            "kind, counting the features whose anchor point lies in it and their vertices. `kind` limits the "
            "answer to one kind. Features of hidden or unavailable sources are left out. A project with no "
            "context sources lists nothing. Each tile carries its `digest`, the `origin` of its mesh, the "
            "`extent` of its members and its `edge_m`. The `extent` is four numbers, min x, min z, max x, "
            "max z, in metres, in Godot axes relative to the base point (z = -(N - N0)), the frame of "
            "`origin`; the members can reach past the tile's square. Page by calling `context.tile` for each "
            "listed tile."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=ContextTilesParams,
        result=ContextTilesResult,
        errors=(ErrorCode.BAD_PARAMS, ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT, ErrorCode.BUSY),
    ),
    MethodSpec(
        name="context.tile",
        summary=(
            "Fetch the features of one context tile and kind, draped on the bare-ground terrain: the tile's "
            "origin, one entry per feature, and the blobs `xyz`, `part_offsets`, `polygon_offsets` and "
            "`feature_offsets`. The features are ordered polygons first, then lines, then points. Every "
            "vertex's height is the bare-ground terrain height at it (surface models are ignored); where no "
            "terrain covers a vertex its height is the base point's and the feature is not `draped`. A tile "
            "whose frame would pass 15 MiB is refused with `E_BAD_PARAMS`. The draped tile is cached until "
            "the terrain, the base point or the context sources change. The work runs off the event loop."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=ContextTileParams,
        result=ContextTileResult,
        blobs=(
            BlobSpec(
                "xyz",
                "<f4",
                "(n, 3)",
                "Vertices of the tile's features, in order, in Godot axes relative to the tile's origin "
                "(x = E - E_tile, y = H - H0, z = -(N - N_tile)), float32. Parts, polygons and features "
                "index "
                "into them through the offsets below.",
            ),
            BlobSpec(
                "part_offsets",
                "<i4",
                "(p + 1,)",
                "The vertex index where each part starts in `xyz`; the last entry is n. Part i spans "
                "[part_offsets[i], part_offsets[i + 1]).",
            ),
            BlobSpec(
                "polygon_offsets",
                "<i4",
                "(q + 1,)",
                "The part index where each polygon starts, followed by one last entry: the first part after "
                "the last polygon. The polygons come first in the tile, so their parts are contiguous, and "
                "polygon j spans the parts [polygon_offsets[j], polygon_offsets[j + 1]). Its first part is "
                "its exterior ring and the rest are its holes. With no polygon the only entry is 0.",
            ),
            BlobSpec(
                "feature_offsets",
                "<i4",
                "(f + 1,)",
                "The part index where each feature starts; the last entry is p. Feature k spans the parts "
                "[feature_offsets[k], feature_offsets[k + 1]) in the order of `features`.",
            ),
        ),
        errors=(
            ErrorCode.BAD_PARAMS,
            ErrorCode.NO_SESSION,
            ErrorCode.NO_PROJECT,
            ErrorCode.BUSY,
            ErrorCode.INTERNAL,
        ),
    ),
    MethodSpec(
        name="basemap.get",
        summary=(
            "Fetch a DXF base map: its tiles on the 512 m context grid, each with its lines, points and "
            "texts, "
            "and the layers. Positions are float32, relative to the tile's origin, in Godot axes "
            "(x = E - E_tile, y = H - H0, z = -(N - N_tile)); each vertex carries its RGBA8 colour. "
            "A primitive names its layer by index into `layers`, "
            "so the client hides a layer without another call. The heights follow the "
            "source's `height_mode`, read against the project's current terrain: `drape` samples the "
            "bare-ground terrain under each vertex after cutting segments longer than 5 m, and lies at the "
            "base point's height where there is no terrain. The tiles come in pages: a page holds whole "
            "tiles from `offset` while its frame stays within `max_bytes` (a tile larger than that is "
            "returned alone), and `next_offset` names the next page, null on the last. "
            "`total_tiles` counts the whole base map."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=BaseMapGetParams,
        result=BaseMapGetResult,
        blobs=(
            BlobSpec(
                "line_xyz",
                "<f4",
                "(v, 3)",
                "Vertices of every line, tile by tile, float32 in the tile's frame (see `origin`).",
            ),
            BlobSpec("line_rgba", "|u1", "(v, 4)", "The RGBA8 colour of each line vertex."),
            BlobSpec(
                "segments",
                "<i4",
                "(s, 2)",
                "Index pairs into `line_xyz`, one pair per drawn segment, global across the tiles.",
            ),
            BlobSpec(
                "segment_layer",
                "<u2",
                "(s,)",
                "The index into `layers` of each segment's layer.",
            ),
            BlobSpec("point_xyz", "<f4", "(p, 3)", "Points, float32, in their tile's frame."),
            BlobSpec("point_rgba", "|u1", "(p, 4)", "The RGBA8 colour of each point."),
            BlobSpec("point_layer", "<u2", "(p,)", "The index into `layers` of each point's layer."),
            BlobSpec("text_xyz", "<f4", "(t, 3)", "The anchor of each text, float32, in its tile's frame."),
            BlobSpec("text_rgba", "|u1", "(t, 4)", "The RGBA8 colour of each text."),
            BlobSpec("text_layer", "<u2", "(t,)", "The index into `layers` of each text's layer."),
            BlobSpec("text_height", "<f4", "(t,)", "The height of each text, in metres."),
            BlobSpec(
                "text_rotation",
                "<f4",
                "(t,)",
                "The rotation of each text, in degrees counter-clockwise from the east axis of the plan.",
            ),
        ),
        errors=(
            ErrorCode.BAD_PARAMS,
            ErrorCode.NO_SESSION,
            ErrorCode.NO_PROJECT,
            ErrorCode.BUSY,
            ErrorCode.INTERNAL,
        ),
    ),
    MethodSpec(
        name="context.mesh",
        summary=(
            "Bake the geometry of one context kind on one 512 m tile: its surfaces (one per material, with "
            "`vertices` and `triangles` counts), its instance sets, one summary per object, the count of "
            "`skipped` features (points and lines of a footprint kind, and water points; water lines past "
            "the tile's ribbon budget, with no stretch on the terrain, or of more than 1 000 parts; water "
            "areas with no surface) and the count of "
            "`roofless` objects "
            "(whose roof could not be made; their walls are kept). An object summary holds `id` (the "
            "feature's GUID), `source_id`, `subclass`, `height_m`, `height_rule` (`attribute`, `surface`, "
            "`floors`, `default` or `user`, the user's own height from an override), `inputs` (the evidence "
            "of that rule: `attribute` and `value` for `attribute`; `samples` and `valid_samples` for "
            "`surface`; `floors`, `storey_m`, `attribute` and `value` for `floors`; none for `default` and "
            "`user`), and the `foot_y` and `roof_y` levels. An object with an override also holds "
            "`computed_height_m` and `computed_rule`, the height and rule the building has without it. Blobs "
            "are named `<surface>.positions`, `<surface>.normals`, `<surface>.indices` and "
            "`<surface>.object_ranges`, and `<instances>.transforms`, `<instances>.object_index` and "
            "`<instances>.set`. "
            "Buildings (`buildings`): walls and roofs of LOD1 blocks, and a `shell` surface that the "
            "presentation and VR looks draw in their place, with gabled, hipped or parapet roofs; it is left "
            "out of a tile without buildings and of one too dense for the frame. "
            "Vegetation (`vegetation`): the canopy "
            "of each woodland outside the band near the track (`canopy_top` and `canopy_edge`; `roofless` "
            "counts a canopy top that could not be made, and each canopy part left out past 1 000 parts "
            "of a woodland) and its trees inside the band, less 6 m either side of the track: single trees "
            "from points (one per point; a MultiPoint is one object) and tree rows from lines, as the "
            "instance sets `tree_broadleaf`, `tree_conifer` and `shrub`. An object is a woodland, a tree "
            "or a row, and `object_index` names it. Each instance carries its `set` (T-245): 0 for the trees "
            "every look draws, and 1 for a woodland's extra set, which only the presentation look draws: the "
            "same grid shifted by half a cell, placed after set 0, which it never changes, and only in what "
            "the cap leaves (a tile whose set 0 was widened or cut has none); points and rows have no extra "
            "set. The instances of set 0 come first in each instance set. "
            "A tree's transform carries its height on the y axis "
            "and its crown radius on the x and z axes. The summary of a woodland adds `height_m`, "
            "`height_rule`, `inputs`, `area_m2` and `trees` (its trees of set 0); of a tree, `height_m`, "
            "`height_rule`, "
            "`crown_m` and `trees` (taken from its first point); of a row, `length_m` and `trees`. "
            "A point or a row refused at the cap keeps its object with `trees` 0; a refused point has "
            '`height_m` 0.0 and `height_rule` "", and a row has no height keys. A woodland with no valid '
            "footprint has no object and counts in `skipped`, as do the points and rows refused at the cap. "
            "`thinned` is "
            "true when the tile's candidates were widened or cut by a stride, or when an authored tree was "
            f"refused at the cap of {MAX_TREES_PER_TILE:,} (MAX_TREES_PER_TILE). The cap counts both sets; "
            "an extra set cut to fit it does not make the tile `thinned`. "
            "Water (`water`) is a `water` "
            "surface of flat areas, at `level_y` (the level without its 5 cm lift; `level_rule` `shore`, "
            "`anchor` or `none`, which is the project base height), with `inputs` (`terrain` `bare` or "
            "`surface`, the terrain that gave the shore or the anchor; empty for `none`) and `area_m2`, and "
            "a `watercourse` surface of ribbons, cut where they leave the terrain (flat at the base height "
            "with no terrain), with `width_m` (`width_rule` `attribute` or "
            "`default`) and `length_m`; each object is in the ranges of both surfaces, empty where it is not "
            "drawn. Models (`models`): each product's triangles, flat shaded, on one surface per class "
            "family (`walls`, `slabs`, `columns`, `railings`, `geographic` and `others`); an object summary "
            "holds `id`, `source_id`, `global_id`, `ifc_class`, `name` and `container`. A models tile whose "
            "frame would pass 15 MiB is answered in `parts` (T-246): ask for `part` 0, then for each part "
            "up to `parts` - 1, and draw them as one tile. Each part holds whole products in the order of "
            "their GlobalIds and stays under the limit. A product of more than "
            f"{MAX_DRAWN_TRIANGLES:,} triangles (MAX_DRAWN_TRIANGLES) is left out of every part and counted "
            "in part 0's `skipped`. Every other kind is one part: `part` 0 and "
            "`parts` 1, and any other `part` is refused with `E_BAD_PARAMS`. A kind with no "
            "builder is refused with `E_BAD_PARAMS`, and so is a frame over 15 MiB, and a bake that runs "
            "past 20 s (the refusal is cached, so a repeat is refused without baking). The bake runs off the "
            "event loop and is cached until the terrain, the context sources or the alignments change."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=ContextMeshParams,
        result=ContextMeshResult,
        blobs=(
            BlobSpec(
                "walls.positions",
                "<f4",
                "(n, 3)",
                "Wall vertices in Godot axes relative to the tile's origin, float32; four per edge, not "
                "shared.",
            ),
            BlobSpec(
                "walls.normals",
                "<f4",
                "(n, 3)",
                "The flat outward normal of each wall vertex, float32; holes face into their courtyard.",
            ),
            BlobSpec(
                "walls.indices",
                "<u4",
                "(m,)",
                "Triangle indices into `walls.positions`, clockwise seen from outside (Godot's front face).",
            ),
            BlobSpec(
                "walls.object_ranges",
                "<i4",
                "(objects + 1,)",
                "Each building's start into `walls.indices`; the last entry is m. Building i spans "
                "[object_ranges[i], object_ranges[i + 1]) in the order of `objects`.",
            ),
            BlobSpec(
                "roofs.positions",
                "<f4",
                "(n, 3)",
                "Roof vertices in Godot axes relative to the tile's origin, float32; three per triangle.",
            ),
            BlobSpec(
                "roofs.normals",
                "<f4",
                "(n, 3)",
                "Up for every roof vertex, float32.",
            ),
            BlobSpec(
                "roofs.indices",
                "<u4",
                "(m,)",
                "Triangle indices into `roofs.positions`, clockwise seen from outside.",
            ),
            BlobSpec(
                "roofs.object_ranges",
                "<i4",
                "(objects + 1,)",
                "Each building's start into `roofs.indices`; a building whose roof could not be triangulated "
                "has an empty range.",
            ),
            BlobSpec(
                "shell.positions",
                "<f4",
                "(n, 3)",
                "Vertices of the buildings as the looks draw them, in Godot axes relative to the tile's "
                "origin, float32; none shared between faces.",
            ),
            BlobSpec("shell.normals", "<f4", "(n, 3)", "The flat normal of each shell vertex, float32."),
            BlobSpec(
                "shell.indices",
                "<u4",
                "(m,)",
                "Triangle indices into `shell.positions`, clockwise seen from outside.",
            ),
            BlobSpec(
                "shell.object_ranges",
                "<i4",
                "(objects + 1,)",
                "Each building's start into `shell.indices`, as `walls.object_ranges`.",
            ),
            BlobSpec(
                "shell.facade",
                "<f4",
                "(n, 4)",
                "The place of each shell vertex on its face, float32. On a wall: the metres along it from "
                "its middle, the metres above the ground floor, the wall's length (negative for the wall "
                "with the door), and the height of the eaves above the ground floor. On a roof: the metres "
                "along the eaves, the metres up the slope, 0, and the covering (1 tiles, 2 a flat roof, 3 a "
                "board or a parapet, 4 a chimney).",
            ),
            BlobSpec(
                "canopy_top.positions",
                "<f4",
                "(n, 3)",
                "Canopy top vertices in Godot axes relative to the tile's origin, float32; three per "
                "triangle, each at its own ground height plus the woodland's canopy height.",
            ),
            BlobSpec(
                "canopy_top.normals",
                "<f4",
                "(n, 3)",
                "The upward normal of each canopy top triangle, float32, repeated for its three vertices.",
            ),
            BlobSpec(
                "canopy_top.indices",
                "<u4",
                "(m,)",
                "Triangle indices into `canopy_top.positions`, clockwise seen from outside.",
            ),
            BlobSpec(
                "canopy_top.object_ranges",
                "<i4",
                "(objects + 1,)",
                "Each object's start into `canopy_top.indices`; a tree or a row has an empty range.",
            ),
            BlobSpec(
                "canopy_edge.positions",
                "<f4",
                "(n, 3)",
                "Skirt vertices from the ground to the canopy top, float32; four per edge, not shared.",
            ),
            BlobSpec(
                "canopy_edge.normals",
                "<f4",
                "(n, 3)",
                "The flat outward normal of each skirt vertex, float32.",
            ),
            BlobSpec(
                "canopy_edge.indices",
                "<u4",
                "(m,)",
                "Triangle indices into `canopy_edge.positions`, clockwise seen from outside.",
            ),
            BlobSpec(
                "canopy_edge.object_ranges",
                "<i4",
                "(objects + 1,)",
                "Each object's start into `canopy_edge.indices`; a tree or a row has an empty range.",
            ),
            BlobSpec(
                "tree_broadleaf.transforms",
                "<f4",
                "(k, 12)",
                "One 3x4 transform per instance of the broadleaf model, float32: its basis columns, then its "
                "origin, tile-local in Godot axes. The basis is the tree's height times a rotation about the "
                "vertical; the origin is at its ground.",
            ),
            BlobSpec(
                "tree_broadleaf.object_index",
                "<i4",
                "(k,)",
                "The object each instance belongs to: its woodland, its tree or its row.",
            ),
            BlobSpec(
                "tree_broadleaf.set",
                "<u1",
                "(k,)",
                "The set of each broadleaf instance (T-245): 0 for every look, 1 for a woodland's extra set, "
                "which the presentation look alone draws. Set 0 comes first.",
            ),
            BlobSpec(
                "tree_conifer.transforms",
                "<f4",
                "(k, 12)",
                "One 3x4 transform per instance of the conifer model, as `tree_broadleaf.transforms`.",
            ),
            BlobSpec(
                "tree_conifer.object_index",
                "<i4",
                "(k,)",
                "The object each conifer instance belongs to, as `tree_broadleaf.object_index`.",
            ),
            BlobSpec(
                "tree_conifer.set",
                "<u1",
                "(k,)",
                "The set of each conifer instance, as `tree_broadleaf.set`.",
            ),
            BlobSpec(
                "shrub.transforms",
                "<f4",
                "(k, 12)",
                "One 3x4 transform per instance of the shrub model, as `tree_broadleaf.transforms`.",
            ),
            BlobSpec(
                "shrub.object_index",
                "<i4",
                "(k,)",
                "The object each shrub instance belongs to, as `tree_broadleaf.object_index`.",
            ),
            BlobSpec(
                "shrub.set",
                "<u1",
                "(k,)",
                "The set of each shrub instance, as `tree_broadleaf.set`.",
            ),
        ),
        errors=(
            ErrorCode.BAD_PARAMS,
            ErrorCode.NO_SESSION,
            ErrorCode.NO_PROJECT,
            ErrorCode.BUSY,
            ErrorCode.INTERNAL,
        ),
    ),
    MethodSpec(
        name="imagery.tiles",
        summary=(
            "List the imagery display tiles of one level (0 to 4): one entry per terrain tile of that level, "
            "with the `source_ids` of the imagery sources that cover it, nothing composed. `revision` "
            "changes when the imagery or the terrain sources change, `terrain_revision` when the terrain "
            "sources do. "
            "`attributions` maps every imagery and terrain source to its attribution, and `notices` to the "
            "licence notices that must be shown with it. A project with no terrain lists no tiles."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=ImageryTilesParams,
        result=ImageryTilesResult,
        errors=(ErrorCode.BAD_PARAMS, ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT, ErrorCode.BUSY),
    ),
    MethodSpec(
        name="imagery.tile",
        summary=(
            "Fetch one imagery display tile listed by `imagery.tiles`: a 512 x 512 RGB JPEG of the imagery, "
            "with shaded relief where no imagery is, plus an `alpha` blob when some pixel is transparent. "
            "`revision` must be the one the list returned; a stale revision, or a tile that is not a terrain "
            "tile, is `E_NOT_FOUND`. Composition runs off the event loop."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=ImageryTileParams,
        result=ImageryTileResult,
        blobs=(
            BlobSpec(
                "image",
                "<u1",
                "(n,)",
                "The JPEG bytes of the RGB tile (baseline, quality 85, no EXIF). Transparent pixels are "
                "black here; `alpha` says which they are.",
            ),
            BlobSpec(
                "alpha",
                "<u1",
                "(512, 512)",
                "0 where the tile has neither imagery nor relief, 255 elsewhere. Present only when "
                "`has_alpha` is true. Row 0 is the north edge, column 0 the west edge.",
            ),
        ),
        errors=(
            ErrorCode.BAD_PARAMS,
            ErrorCode.NO_SESSION,
            ErrorCode.NO_PROJECT,
            ErrorCode.NOT_FOUND,
            ErrorCode.BUSY,
        ),
    ),
    MethodSpec(
        name="alignment.envelope",
        summary=(
            "Write the corridor envelope -- a buffer polygon of `buffer_m` half-width around the plan "
            "centreline of the chosen alignments -- as GeoJSON (.geojson, .json) or Shapefile (.shp), and "
            "return its metadata. `path` must be absolute and outside the repository, `buffer_m` at most "
            "5000 m, `epsg` a projected or geographic 2D CRS, and an existing file is only replaced when "
            "`overwrite` is true. A station range needs exactly one alignment. Requires the backend's "
            "`gis` extra; without it the call fails with an error that names the install command."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=AlignmentEnvelopeParams,
        result=AlignmentEnvelopeResult,
        errors=(
            ErrorCode.BAD_PARAMS,
            ErrorCode.NO_SESSION,
            ErrorCode.NO_PROJECT,
            ErrorCode.NOT_FOUND,
            ErrorCode.EMPTY,
            ErrorCode.CRS_REQUIRED,
            ErrorCode.INTERNAL,
            ErrorCode.BUSY,
        ),
        effects=("file_write",),
    ),
    MethodSpec(
        name="alignment.update",
        summary=(
            "Change an alignment's name or its profile_idealised flag, and return its summary. No geometry "
            "changes, so the frame table and the track mesh stay bit-identical, and no terrain or imagery "
            "revision changes. An invalid name is refused and changes nothing. The project becomes unsaved."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=AlignmentUpdateParams,
        result=AlignmentSummary,
        errors=(
            ErrorCode.BAD_PARAMS,
            ErrorCode.NO_SESSION,
            ErrorCode.NO_PROJECT,
            ErrorCode.NOT_FOUND,
            ErrorCode.FORBIDDEN,
        ),
    ),
    MethodSpec(
        name="kinematics.compute",
        summary=(
            "Compute the cant design, the permissible speeds of every tier and the vehicle runs of one "
            "alignment or alignment design with the shared COYPU engines, in a child process (T-170 B2). "
            "The vehicles are the project's trainsets (or `vehicle_ids`), the asked `directions` (else "
            "both), the asked tiers (else the settings' design tier) and the stops of the stopping "
            "`pattern` (else the archive's active one) among the project's stops (or `stops`). `TTP` is the "
            "archive's published line speed, available when the kept settings carry it; it runs no cant "
            "design and every vehicle is permitted on it. A vehicle certified below a tier's cant "
            "deficiency ceiling gets no run for it and a `kinematics.not_certified` warning naming the "
            "pair; a vehicle on its own profile runs it on every tier, with `kinematics.own_profile`. The "
            'runs appear in `run.list` with `origin` "computed", their `tier` and `pattern`, and '
            "`speeds.get` serves the tiers. A run is identified by its alignment, trainset, direction, tier "
            "and pattern (T-255): a compute replaces the computed runs that earlier computes at the same "
            "history position made with the same five; imported runs are never replaced, and an undo or a "
            "redo serves again the runs computed at the position it reaches (T-200). Derived data: nothing "
            "is journalled, the project "
            "stays clean, and the results are stale while the document is at another history position than "
            "the one the compute read. The same inputs are served from the session's cache. "
            "A run of a Builder catalogue vehicle carries the `run.not_coypu_comparable` warning, and a "
            "tier that did not converge carries `speeds.unconverged`. An imported alignment that has not "
            "been edited is read from the source file's text the project keeps (T-170 B2c), so a compute "
            "after a save and a reopen reads the same bytes; one whose text the project does not keep is "
            "read from Builder's own LandXML, with the `kinematics.source_text_fallback` warning, whose "
            "`reason` arg says why (`saved_before`, `several_alignments`, `optimised`, `too_large`, "
            "`over_budget` or `damaged`)."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=KinematicsComputeParams,
        result=KinematicsComputeResult,
        errors=(
            ErrorCode.BAD_PARAMS,
            ErrorCode.NO_SESSION,
            ErrorCode.NO_PROJECT,
            ErrorCode.NOT_FOUND,
            ErrorCode.EMPTY,
            ErrorCode.CRS_REQUIRED,
            ErrorCode.INTERNAL,
            ErrorCode.BUSY,
        ),
    ),
    MethodSpec(
        name="speeds.get",
        summary=(
            "Fetch the cant design of the alignment's `kinematics.compute` that the document's history "
            "position serves (its newest compute there, else the one that read the newest revision), every "
            "tier, as float32 blobs relative to nothing: each blob holds the tiers one after the other, a "
            "tier's `count` values from its `offset`. `stale` is true while the document is at another "
            "history position than the compute read (T-170 B2, T-200)."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=SpeedsGetParams,
        result=SpeedsGetResult,
        blobs=(
            BlobSpec("station", "<f4", "(n,)", "The engine's node stations [m], absolute."),
            BlobSpec("speed", "<f4", "(n,)", "Permissible speed [m/s]."),
            BlobSpec("cant", "<f4", "(n,)", "Cant D [mm], signed as the engine designs it."),
            BlobSpec("cant_deficiency", "<f4", "(n,)", "Cant deficiency I of the tier [mm], signed."),
        ),
        errors=(ErrorCode.BAD_PARAMS, ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT, ErrorCode.NOT_FOUND),
    ),
    MethodSpec(
        name="run.list",
        summary=(
            "List the kinematics runs of the current project, without their baked tables: the imported runs, "
            'then the computed ones (`origin` "computed", with the revision their compute read).'
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=None,
        result=RunListResult,
        errors=(ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT),
    ),
    MethodSpec(
        name="run.get",
        summary=(
            "Fetch a kinematics run resampled onto a uniform time grid, as float32 blobs. Called once per "
            "run (ADR 0007), never per frame. There is no `time` blob: the table is time-uniform, so the "
            "client reconstructs t = i*dt from `dt` in the result. Each stop carries `arrive_s` and "
            "`depart_s`, the seconds on that time axis between which the train stands at it; both are null "
            "when the stop has no stand (an import never fills them)."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=RunGetParams,
        result=RunGetResult,
        blobs=(
            BlobSpec(
                "station",
                "<f4",
                "(n,)",
                "Absolute station along the run [m]; float32 resolves to about 1 mm at Kralupy's "
                "~18000 m stations, which is enough for lookup, not for geometry.",
            ),
            BlobSpec("speed", "<f4", "(n,)", "Speed magnitude [m/s]."),
            BlobSpec("accel", "<f4", "(n,)", "Signed acceleration [m/s^2]."),
            BlobSpec(
                "f_traction",
                "<f4",
                "(n,)",
                "Tractive force [kN]. Omitted from the blob list entirely, never zero-filled, when the "
                "source run carried none.",
            ),
            BlobSpec(
                "f_braking",
                "<f4",
                "(n,)",
                "Braking force [kN]. Omitted from the blob list entirely, never zero-filled, when the "
                "source run carried none.",
            ),
            BlobSpec(
                "f_resistance",
                "<f4",
                "(n,)",
                "Resistance force [kN]. Omitted from the blob list entirely, never zero-filled, when the "
                "source run carried none.",
            ),
            BlobSpec(
                "cant_deficiency",
                "<f4",
                "(n,)",
                "Cant deficiency [mm] at this row's station and speed: C·V²·|κ| − D with the track's cant "
                'base, C = 11.8 at a base of 1500 mm, and the cant D that `cant_source` names: "track", the '
                "track's own; \"design\", for a track without any cant, the one designed for the run's tier "
                '`cant_tier` by a `kinematics.compute` that is not stale; "none", 0. Positive is a '
                "deficiency, negative an excess. Omitted when the project does not hold an alignment for the "
                "run.",
            ),
            BlobSpec(
                "cant",
                "<f4",
                "(n,)",
                'The designed cant [mm] at this row\'s station, unsigned. Only with `cant_source` "design".',
            ),
        ),
        errors=(ErrorCode.BAD_PARAMS, ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT, ErrorCode.NOT_FOUND),
    ),
    MethodSpec(
        name="catalogue.vehicles",
        summary=(
            "Return the process-wide vehicle catalogue as a flat JSON projection (cars and dynamics, no "
            "blobs)."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=None,
        result=CatalogueVehiclesResult,
        errors=(ErrorCode.NO_SESSION,),
    ),
    MethodSpec(
        name="trainset.create",
        summary="Assemble a consist from a catalogue key and attach it to the current project.",
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=TrainsetCreateParams,
        result=TrainsetDTO,
        errors=(
            ErrorCode.BAD_PARAMS,
            ErrorCode.NO_SESSION,
            ErrorCode.NO_PROJECT,
            ErrorCode.NOT_FOUND,
            ErrorCode.FORBIDDEN,
        ),
    ),
    MethodSpec(
        name="trainset.set_livery",
        summary=(
            "Paint every car of a consist in one of the six liveries, in the cars' own colours (T-310). It "
            "is kept with the consist, and undo brings back the livery before."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=TrainsetSetLiveryParams,
        result=TrainsetDTO,
        errors=(
            ErrorCode.BAD_PARAMS,
            ErrorCode.NO_SESSION,
            ErrorCode.NO_PROJECT,
            ErrorCode.NOT_FOUND,
            ErrorCode.FORBIDDEN,
        ),
    ),
    MethodSpec(
        name="trainset.get",
        summary="Fetch an assembled consist by id, cars already resolved. No poses (ADR 0007).",
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=TrainsetGetParams,
        result=TrainsetDTO,
        errors=(ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT, ErrorCode.NOT_FOUND),
    ),
    MethodSpec(
        name="view.capture",
        summary=(
            "Capture the app's view as a PNG, scaled down to `max_width` with its aspect ratio kept: the 3D "
            "view, or the whole window with `include_ui`. The app draws it, so it needs an app connection: a "
            "joined connection of either scope may ask, and a private one gets E_NOT_FOUND. One capture runs "
            "at a time (E_BUSY otherwise), and the app must answer within 10 s (E_BUSY). The app may say "
            "it cannot capture: a minimized window or no image yet gives E_BUSY, a PNG over 16 MiB even at "
            "the smallest width gives E_INTERNAL. The capture never moves the camera or changes the "
            "interface."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=ViewCaptureParams,
        result=ViewCaptureResult,
        blobs=(
            BlobSpec(
                "png",
                "<u1",
                "(n,)",
                "The encoded PNG, at most 16 MiB. Its width and height are in the result; the PNG's header "
                "is checked before it is returned.",
            ),
        ),
        errors=(
            ErrorCode.BAD_PARAMS,
            ErrorCode.NOT_FOUND,
            ErrorCode.NO_SESSION,
            ErrorCode.BUSY,
            ErrorCode.INTERNAL,
        ),
    ),
    MethodSpec(
        name="view.capture_result",
        summary=(
            "The app's answer to `view.capture_requested`, one part at a time: part `part` of `parts`, each "
            "one blob `png` of at most 512 KiB, in order. Only the app connection may send it, and it is "
            "answered at once, whatever the app is running. A part out of order, repeated or too large fails "
            "the capture (E_BAD_PARAMS), and so does a PNG that is not one, or is too wide or too big, once "
            "its last part has arrived. A refused part fails the capture with the same code and message. A "
            "part with `failure` set (part 0 of 1, no blob) fails it at once with that reason's code."
        ),
        stability=Stability.INTERNAL,
        mutates=False,
        params=ViewCaptureResultParams,
        result=ViewCaptureAck,
        blobs=(BlobSpec("png", "<u1", "(n,)", "One part of the PNG, at most 512 KiB."),),
        errors=(ErrorCode.BAD_PARAMS, ErrorCode.FORBIDDEN, ErrorCode.NOT_FOUND),
    ),
    MethodSpec(
        name="history.list",
        summary=(
            "List one page of the project's history journal, oldest first: each entry's sequence number, "
            "label, time and origin, whether it is applied (at or before the cursor), and whether it is "
            "tracked (an untracked entry was made by no command and cannot be stepped over). The page holds "
            "the entries with `seq < before_seq`, or the latest ones without it: `limit` of them, 200 by "
            "default and at most 1,000. Also the cursor, the revision and the `total` of the journal; the "
            "page's first `seq` is the `before_seq` of the page before it."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=HistoryListParams,
        result=HistoryListResult,
        errors=(ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT, ErrorCode.BAD_PARAMS),
    ),
    MethodSpec(
        name="history.goto",
        summary=(
            "Undo or redo until the last applied entry is `seq` (0: before every entry). Each step follows "
            "the rules of `history.undo` and `history.redo`, and all of them run in one transaction of the "
            "working copy: a failure leaves the document, the counters and the cursor as they were. A jump "
            "that would cross an untracked entry is refused as a whole with `E_HISTORY_BLOCKED`, whose "
            "message names that entry's label (key `history.blocked`, args `label` and `seq`). The revision "
            "rises by one and one `document.changed` is sent, naming everything the steps changed. A goto to "
            "the cursor changes nothing and sends nothing."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=HistoryGotoParams,
        result=HistoryStepResult,
        errors=(
            ErrorCode.NO_SESSION,
            ErrorCode.NO_PROJECT,
            ErrorCode.BAD_PARAMS,
            ErrorCode.HISTORY_BLOCKED,
            ErrorCode.INTERNAL,
            ErrorCode.BUSY,
        ),
    ),
    MethodSpec(
        name="history.undo",
        summary=(
            "Undo the last applied entry: its before-images are written back to the working copy and the "
            "rows it touched are loaded into memory. No command code runs; an undone import's source is "
            "dropped, and a source a step brings back is put back as it was or read again from the bodies "
            "the working copy keeps, never from the file it was imported from. Refused with `E_BAD_PARAMS` "
            "when nothing is applied, or when the entry was not made by a command (an untracked change, such "
            "as an import recorded by an earlier version). The revision rises and `document.changed` is sent."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=None,
        result=HistoryStepResult,
        errors=(
            ErrorCode.NO_SESSION,
            ErrorCode.NO_PROJECT,
            ErrorCode.BAD_PARAMS,
            ErrorCode.INTERNAL,
            ErrorCode.BUSY,
        ),
    ),
    MethodSpec(
        name="history.redo",
        summary=(
            "Redo the next entry: its after-images are written to the working copy and loaded into memory. "
            "A redone import's source comes back without its original file being read again. Refused with "
            "`E_BAD_PARAMS` when no entry is beyond the cursor. The revision rises and `document.changed` is "
            "sent."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=None,
        result=HistoryStepResult,
        errors=(
            ErrorCode.NO_SESSION,
            ErrorCode.NO_PROJECT,
            ErrorCode.BAD_PARAMS,
            ErrorCode.INTERNAL,
            ErrorCode.BUSY,
        ),
    ),
    *_FEATURE_METHODS_FLAT,
    MethodSpec(
        name="entity.set_status",
        summary=(
            "Set the status (`existing`, `new`, `modified` or `to_be_removed`) of design objects, in one "
            "history "
            "entry. Refused for a context object: context has no status."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=EntitySetStatusParams,
        result=EntityIdsResult,
        errors=(ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT, ErrorCode.BAD_PARAMS, ErrorCode.NOT_FOUND),
    ),
    MethodSpec(
        name="entity.set_stage",
        summary=(
            "Assign design objects to a construction stage, or to none (`stage_id` null), "
            "in one history entry. "
            "Refused for a context object."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=EntitySetStageParams,
        result=EntityIdsResult,
        errors=(ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT, ErrorCode.BAD_PARAMS, ErrorCode.NOT_FOUND),
    ),
    MethodSpec(
        name="entity.set_props",
        summary=(
            "Replace the property sets of one design object after validation (D53). A refusal names "
            "the key and "
            "the rule. The props are stored as canonical JSON (sorted keys, no NaN). One history entry."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=EntitySetPropsParams,
        result=EntityPropsResult,
        errors=(ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT, ErrorCode.BAD_PARAMS, ErrorCode.NOT_FOUND),
    ),
    MethodSpec(
        name="entity.props_schema",
        summary=(
            "The property sets of a design kind: the common sets (classification, material, manufacturer, "
            "product "
            "type and the free user properties) and the kind's own, with the limits a value meets."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=EntityPropsSchemaParams,
        result=PropsSchemaResult,
        errors=(ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT, ErrorCode.NOT_FOUND),
    ),
    MethodSpec(
        name="entity.get",
        summary=(
            "One design object's common columns: its kind, variant, lineage, status, stage and property sets "
            "(T-182). Refused with `E_BAD_PARAMS` for a context object, which has none of them."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=EntityGetParams,
        result=DesignObjectDTO,
        errors=(ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT, ErrorCode.BAD_PARAMS, ErrorCode.NOT_FOUND),
    ),
    MethodSpec(
        name="stage.create",
        summary=(
            "Add a construction stage at the end of the list. Dates are ISO `YYYY-MM-DD`, and the end is "
            "not before "
            "the start. One history entry."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=StageCreateParams,
        result=IdResult,
        errors=(ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT, ErrorCode.BAD_PARAMS, ErrorCode.INTERNAL),
    ),
    MethodSpec(
        name="stage.update",
        summary=(
            "Change a stage's name, planned dates or note. An absent date leaves it; null clears it. "
            "The end is not "
            "before the start. One history entry."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=StageUpdateParams,
        result=StageDTO,
        errors=(ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT, ErrorCode.BAD_PARAMS, ErrorCode.NOT_FOUND),
    ),
    MethodSpec(
        name="stage.reorder",
        summary=(
            "Set the order of the stages to the given sequence, which must hold every stage exactly once."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=StageReorderParams,
        result=StageListResult,
        errors=(ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT, ErrorCode.BAD_PARAMS),
    ),
    MethodSpec(
        name="stage.delete",
        summary=(
            "Delete a stage. While design objects refer to it, the call is refused unless "
            "`reassign_to` names "
            "another stage or is null (the objects become unstaged). The whole change is one history entry."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=StageDeleteParams,
        result=StageDeleteResult,
        errors=(ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT, ErrorCode.BAD_PARAMS, ErrorCode.NOT_FOUND),
    ),
    MethodSpec(
        name="stage.list",
        summary="List the construction stages in order, with the number of design objects in each.",
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=None,
        result=StageListResult,
        errors=(ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT),
    ),
    MethodSpec(
        name="alignment.list",
        summary=(
            "The project's alignments and the alignment designs of the active variant, each as a summary. "
            "A design is listed after the imported alignments, with `design` true and the imported alignment "
            "it was derived from, if any, in `source_alignment_id`."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=None,
        result=AlignmentListResult,
        errors=(ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT),
    ),
    MethodSpec(
        name="alignment.get",
        summary=(
            "One alignment or alignment design, by its entity id, as a summary. Designs are alignments "
            "to every "
            "reader (T-173): `alignment.frame_table` and `alignment.track_mesh` accept a design's id too. A "
            "design of another variant than the active one is not found."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=AlignmentGetParams,
        result=AlignmentSummary,
        errors=(ErrorCode.BAD_PARAMS, ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT, ErrorCode.NOT_FOUND),
    ),
    MethodSpec(
        name="design.create",
        summary=(
            "Create an alignment design in the active variant from its PIs, VPIs and cant settings, and "
            "return its id. A design with an error is refused with its sentence and nothing is stored; "
            "warnings come back with the new design. The design is `new`."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=DesignCreateParams,
        result=DesignCreateResult,
        errors=(
            ErrorCode.BAD_PARAMS,
            ErrorCode.NO_SESSION,
            ErrorCode.NO_PROJECT,
            ErrorCode.FORBIDDEN,
            ErrorCode.INTERNAL,
        ),
    ),
    MethodSpec(
        name="design.derive",
        summary=(
            "Derive an alignment design from an imported alignment (ADR 0015 §7). On success the design is "
            "stored in the active variant as `existing`, with its derivation report. When the import "
            "cannot be represented, nothing "
            "is stored and the reply carries the report: its sentences and its element lines. "
            "An import with heading kinks is refused with `design.derive_kinks`, naming the first (T-256). "
            "The tolerances default to 1 mm, 1 mm, 1e-7 and 0.1 mm; a position or station tolerance above "
            "0.1 m, a `sta_rel` above 0.01 or an `h_tol_m` above 0.05 m is refused with "
            "`design.derive_tolerance`. The report records `tolerance_m`."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=DesignDeriveParams,
        result=DesignDeriveResult,
        errors=(
            ErrorCode.BAD_PARAMS,
            ErrorCode.NO_SESSION,
            ErrorCode.NO_PROJECT,
            ErrorCode.NOT_FOUND,
            ErrorCode.FORBIDDEN,
            ErrorCode.INTERNAL,
        ),
    ),
    MethodSpec(
        name="design.edit",
        summary=(
            "Apply one edit to a design as one history entry (ADR 0013). A design with an error "
            "after the edit is refused with its sentence and nothing changes. Warnings are applied "
            "and returned. `keep_chainage` "
            "adds a chainage break at the span's end so the downstream displayed chainage "
            "stays; it defaults on "
            "for an existing or modified design and off for a new one. The first edit of an existing "
            "design makes "
            "it `modified`. The reply and `document.changed` carry the span before and after, and Δ. "
            "The tracks derived from the design are regenerated in the same command, so one undo restores "
            "them all; `spans` names every changed alignment. An edit that a derived track cannot follow is "
            "refused with its sentence. A derived track itself is refused: detach it to edit it."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=DesignEditParams,
        result=DesignEditResult,
        errors=(
            ErrorCode.BAD_PARAMS,
            ErrorCode.NO_SESSION,
            ErrorCode.NO_PROJECT,
            ErrorCode.NOT_FOUND,
            ErrorCode.FORBIDDEN,
            ErrorCode.INTERNAL,
        ),
    ),
    MethodSpec(
        name="design.delete",
        summary=("Delete an alignment design. Undo restores it with its id, its status and its lineage."),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=DesignDeleteParams,
        result=DesignDeleteResult,
        errors=(
            ErrorCode.NO_SESSION,
            ErrorCode.NO_PROJECT,
            ErrorCode.NOT_FOUND,
            ErrorCode.FORBIDDEN,
            ErrorCode.INTERNAL,
        ),
    ),
    MethodSpec(
        name="design.preview",
        summary=(
            "Evaluate one edit span-locally on the cached evaluation, for a ghost while a handle is "
            "dragged. It "
            "writes nothing. A preview is coalesced: a newer preview of the same design supersedes one "
            "that has "
            "not started, which is answered `superseded`. The ghost (`station`, `position`, "
            "`profile` blobs) and "
            "its readouts come back; a refused edit returns its issues and no ghost."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=DesignPreviewParams,
        result=DesignPreviewResult,
        blobs=(
            BlobSpec("station", "<f4", "(n,)", "Stations of the ghost along the span, after the edit [m]."),
            BlobSpec(
                "position",
                "<f4",
                "(n, 3)",
                "Track-plane centre of the ghost in Godot axes, relative to the project base point [m].",
            ),
            BlobSpec("profile", "<f4", "(n, 2)", "The profile of the span: station and height [m]."),
        ),
        errors=(
            ErrorCode.BAD_PARAMS,
            ErrorCode.NO_SESSION,
            ErrorCode.NO_PROJECT,
            ErrorCode.NOT_FOUND,
            ErrorCode.BUSY,
        ),
    ),
    MethodSpec(
        name="design.get",
        summary=(
            "A design with its derived values: each PI's position, deflection, tangent lengths "
            "and curve stations, "
            "and each VPI's grades and vertical curve, from the cached evaluation. Read-only."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=DesignGetParams,
        result=DesignGetResult,
        blobs=(
            BlobSpec(
                "pi_position",
                "<f4",
                "(n, 3)",
                "Each PI's position in Godot axes relative to the project base point [m], one row per PI.",
            ),
        ),
        errors=(ErrorCode.BAD_PARAMS, ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT, ErrorCode.NOT_FOUND),
    ),
    MethodSpec(
        name="design.add_parallel",
        summary=(
            "Derive a parallel track from a design of the active variant (ADR 0015 §8): its straights "
            "offset by the rule's spacing on `side` (+1 left, -1 right), its arcs concentric with the "
            "reference's, widened by the rule, and its transitions of the same kinds solved to keep them "
            "concentric. The profile and cant follow the reference. The new design is `new` and follows "
            "its reference: an edit of the reference regenerates it. Without `rule`, the project "
            "template's `track_spacing_m` and `widening` are the rule; a project with no template, or "
            "whose template has no spacing, is refused. With `extent` (T-244) the track is cut to that "
            "range of reference stations. A track that cannot be built is refused with "
            "sentences naming its PIs."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=DesignAddParallelParams,
        result=DesignAddParallelResult,
        errors=(
            ErrorCode.BAD_PARAMS,
            ErrorCode.NO_SESSION,
            ErrorCode.NO_PROJECT,
            ErrorCode.NOT_FOUND,
            ErrorCode.FORBIDDEN,
            ErrorCode.INTERNAL,
        ),
    ),
    MethodSpec(
        name="design.parallel_default",
        summary=(
            "The spacing rule `design.add_parallel` takes when it is given none: the project template's "
            "`track_spacing_m` and `widening` table, with the template's name. Without a default, `rule` is "
            "null and `missing` says why, with a stable key. Read-only."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=None,
        result=DesignParallelDefaultResult,
        errors=(ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT),
    ),
    MethodSpec(
        name="design.set_spacing_rule",
        summary=(
            "Replace a derived track's spacing rule and regenerate it, with the tracks derived from it, in "
            "one command. The reply's spans name every changed alignment. A rule the track cannot be built "
            "with is refused with its sentences, and nothing changes."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=DesignSetSpacingRuleParams,
        result=DesignSetSpacingRuleResult,
        errors=(
            ErrorCode.BAD_PARAMS,
            ErrorCode.NO_SESSION,
            ErrorCode.NO_PROJECT,
            ErrorCode.NOT_FOUND,
            ErrorCode.FORBIDDEN,
            ErrorCode.INTERNAL,
        ),
    ),
    MethodSpec(
        name="design.set_parallel_extent",
        summary=(
            "Set or clear the station extent of a derived track (T-244): the track is cut to the reference "
            "stations `extent.station_from` to `extent.station_to`, and clearing `extent` makes it the whole "
            "length again. Both ends must lie on reference straights, at least 1 m from their tangent "
            "points, at least 50 m apart and inside the reference. The track and the tracks derived from it "
            "are rebuilt in one command, and the reply's spans name every changed alignment. A refused "
            "extent is refused with its keyed sentence, and nothing changes."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=DesignSetParallelExtentParams,
        result=DesignSetParallelExtentResult,
        errors=(
            ErrorCode.BAD_PARAMS,
            ErrorCode.NO_SESSION,
            ErrorCode.NO_PROJECT,
            ErrorCode.NOT_FOUND,
            ErrorCode.FORBIDDEN,
            ErrorCode.INTERNAL,
        ),
    ),
    MethodSpec(
        name="design.detach",
        summary=(
            "Make a derived track an independent design: its geometry stays as it is, it can be edited, "
            "and it no longer follows its reference. Undo attaches it again."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=DesignDetachParams,
        result=DesignDetachResult,
        errors=(
            ErrorCode.BAD_PARAMS,
            ErrorCode.NO_SESSION,
            ErrorCode.NO_PROJECT,
            ErrorCode.NOT_FOUND,
            ErrorCode.FORBIDDEN,
            ErrorCode.INTERNAL,
        ),
    ),
    MethodSpec(
        name="design.set_line_speed",
        summary=(
            "Set or clear a design's line speed, in km/h, as one undoable command (T-190). The checks then "
            "use it as the speed of the design's curves and straights instead of the speed the rule pack "
            "permits. A value at or below 0, or above 400 km/h, is refused with the key "
            "`design.line_speed_refused` (args `value`, `max`). The reply carries the live checks of the "
            "whole design."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=DesignSetLineSpeedParams,
        result=DesignSetLineSpeedResult,
        errors=(
            ErrorCode.BAD_PARAMS,
            ErrorCode.NO_SESSION,
            ErrorCode.NO_PROJECT,
            ErrorCode.NOT_FOUND,
            ErrorCode.FORBIDDEN,
            ErrorCode.INTERNAL,
        ),
    ),
    MethodSpec(
        name="design.set_track_use",
        summary=(
            "Set a design's track category and its station ranges, both at once, as one undoable command "
            "(T-285). The checks then take the rule pack's limits for that category, and its station limits "
            "within the ranges. Without them the general limits apply. An unknown category is refused with "
            "the key `design.category_unknown`, a range that does not run upwards within the design with "
            "`design.station_range`. The reply carries the live checks of the whole design."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=DesignSetTrackUseParams,
        result=DesignSetTrackUseResult,
        errors=(
            ErrorCode.BAD_PARAMS,
            ErrorCode.NO_SESSION,
            ErrorCode.NO_PROJECT,
            ErrorCode.NOT_FOUND,
            ErrorCode.FORBIDDEN,
            ErrorCode.INTERNAL,
        ),
    ),
    MethodSpec(
        name="design.reference_station",
        summary=(
            "The station cross-reference of a derived track and its reference: for each of the derived "
            "track's stations, the station of the nearest point on the reference and the signed distance "
            "to it; with `inverse`, from the reference's stations to the derived track's. Read-only."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=DesignReferenceStationParams,
        result=DesignReferenceStationResult,
        errors=(ErrorCode.BAD_PARAMS, ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT, ErrorCode.NOT_FOUND),
    ),
    MethodSpec(
        name="design.export_landxml",
        summary=(
            "Write the evaluated alignments of the designs to a LandXML 1.2 file, with their chainage "
            "breaks as "
            "`StaEquation`. Read-only: it changes no document state. COYPU reads every spiral as a "
            "clothoid, so "
            "a file with Bloss or cubic-parabola transitions carries a warning, and so does a file "
            "with negative "
            "Křovák tokens, which COYPU does not read."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=DesignExportParams,
        result=DesignExportResult,
        errors=(
            ErrorCode.BAD_PARAMS,
            ErrorCode.NO_SESSION,
            ErrorCode.NO_PROJECT,
            ErrorCode.NOT_FOUND,
            ErrorCode.CRS_REQUIRED,
            ErrorCode.INTERNAL,
            ErrorCode.BUSY,
        ),
        effects=("file_write",),
    ),
    MethodSpec(
        name="template.list",
        summary=(
            "The project templates: the built-in ones, then the user's own from the per-user templates "
            "folder, each with its name, mode, source (`builtin` or `user`), file name, default CRS and "
            "number of tracks. A file that does not load is listed with its error, as "
            "`file:line:column: message`, and does not stop the others."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=None,
        result=TemplateListResult,
        errors=(ErrorCode.NO_SESSION,),
    ),
    MethodSpec(
        name="design.create_from_points",
        summary=(
            "Draw a new design through clicked points, as one command: the first and last points are the "
            "ends and the others PIs, each with the radius and the transitions of the template's defaults, "
            "the transition length from the template's rule at that radius. `template` defaults to the "
            "template the project was made from; without one the PIs are angle points. The profile has a "
            "VPI at each end only, at the ground height under the end point, or 0 where no terrain covers "
            "it. An infeasible design is refused with its sentence, which names the PI, and nothing is "
            "stored. The design is `new`."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=DesignCreateFromPointsParams,
        result=DesignCreateResult,
        errors=(
            ErrorCode.BAD_PARAMS,
            ErrorCode.NO_SESSION,
            ErrorCode.NO_PROJECT,
            ErrorCode.FORBIDDEN,
            ErrorCode.INTERNAL,
            ErrorCode.BUSY,
        ),
    ),
    MethodSpec(
        name="design.import_csv",
        summary=(
            "Read the PIs, the VPIs or both of a design from CSV files "
            "(`docs/data-contracts/design-csv.md`), as one command with exact undo. Without `design_id` a "
            "new design is made from `pis_path`, "
            "with VPIs from `vpis_path` or a flat profile between its ends. With one, the PIs or the VPIs "
            "it names are replaced. A missing value takes the existing design's value, then the default "
            "of the project's template. `keep_chainage` keeps the design's chainage breaks; it defaults on "
            "for an existing or modified design. A path is absolute and ends in `.csv`. A file with any "
            "refused line is refused with `E_BAD_PARAMS`, one `file:line: message` per line, and nothing "
            "changes; so is a file over 10 MiB or 100 000 lines, before it is parsed."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=DesignImportCsvParams,
        result=DesignImportCsvResult,
        errors=(
            ErrorCode.BAD_PARAMS,
            ErrorCode.NO_SESSION,
            ErrorCode.NO_PROJECT,
            ErrorCode.NOT_FOUND,
            ErrorCode.FORBIDDEN,
            ErrorCode.INTERNAL,
            ErrorCode.BUSY,
        ),
    ),
    MethodSpec(
        name="design.export_csv",
        summary=(
            "Write a design's PIs, VPIs or both to CSV files (`docs/data-contracts/design-csv.md`): `,` "
            "separators, `.` decimals, LF line ends, and every number as Python's `repr`, so that reading "
            "the files back gives an equal design. `order` (EN or NE) defaults to the project CRS's own axis "
            "order. Read-only: it changes no document state. A path is absolute, ends in `.csv`, lies in an "
            "existing folder and outside the repository, and an existing file is replaced. What a CSV cannot "
            "hold (explicit cant ramps, locks, a parabolic label) comes back as warnings."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=DesignExportCsvParams,
        result=DesignExportCsvResult,
        errors=(
            ErrorCode.BAD_PARAMS,
            ErrorCode.NO_SESSION,
            ErrorCode.NO_PROJECT,
            ErrorCode.NOT_FOUND,
            ErrorCode.INTERNAL,
            ErrorCode.BUSY,
        ),
        effects=("file_write",),
    ),
    MethodSpec(
        name="section.list",
        summary=(
            "The sections a design can be given: the built-in ones, the user's own from the per-user "
            "`sections` folder, and those only the project holds. A file that cannot be loaded is listed "
            "with its error. Read-only."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=None,
        result=SectionListResult,
        errors=(ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT),
    ),
    MethodSpec(
        name="section.assign",
        summary=(
            "Set a design's section regions, replacing its own: each names a section by the SHA-256 "
            "`section.list` gives, binds the section's target roles and may override parameters and blend "
            "from the region before. The project keeps each section's text. Refused as a whole, with the "
            "sentence, when a region cannot be swept. Undoable."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=SectionAssignParams,
        result=SectionAssignResult,
        errors=(
            ErrorCode.BAD_PARAMS,
            ErrorCode.NO_SESSION,
            ErrorCode.NO_PROJECT,
            ErrorCode.NOT_FOUND,
            ErrorCode.INTERNAL,
        ),
    ),
    MethodSpec(
        name="section.get_text",
        summary=(
            "A section's file as the project holds it, the built-in and the user's own included, with its "
            "parameters: each as typed, its value in SI units and its unit. `read_only` marks a section that "
            "is edited only as a copy (`section.duplicate`). Read-only."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=SectionGetTextParams,
        result=SectionGetTextResult,
        errors=(ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT, ErrorCode.NOT_FOUND),
    ),
    MethodSpec(
        name="section.update_parameters",
        summary=(
            "Set parameters of a section the project holds, as the form does: only their lines of the file "
            "change, and its comments and layout stay. The new text replaces the old in every region that "
            "names it. Refused, with the sentence and its line and column, for a unit error, a cycle or "
            "anything a section file may not hold; a refusal changes nothing. Undoable."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=SectionUpdateParametersParams,
        result=SectionEditResult,
        errors=(
            ErrorCode.BAD_PARAMS,
            ErrorCode.NO_SESSION,
            ErrorCode.NO_PROJECT,
            ErrorCode.NOT_FOUND,
            ErrorCode.INTERNAL,
        ),
    ),
    MethodSpec(
        name="section.replace_text",
        summary=(
            "Replace the text of a section the project holds, as the text editor does: the text is checked "
            "as a section file first, and replaces the old in every region that names it. Refused, with the "
            "sentence and its line and column, when it does not load; a refusal changes nothing. Undoable."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=SectionReplaceTextParams,
        result=SectionEditResult,
        errors=(
            ErrorCode.BAD_PARAMS,
            ErrorCode.NO_SESSION,
            ErrorCode.NO_PROJECT,
            ErrorCode.NOT_FOUND,
            ErrorCode.INTERNAL,
        ),
    ),
    MethodSpec(
        name="section.duplicate",
        summary=(
            "Copy a section into the project under a new name, `<name>_copy`, so that a built-in section can "
            "be edited: with `design_id`, that design's regions name the copy. Undoable."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=SectionDuplicateParams,
        result=SectionEditResult,
        errors=(
            ErrorCode.BAD_PARAMS,
            ErrorCode.NO_SESSION,
            ErrorCode.NO_PROJECT,
            ErrorCode.NOT_FOUND,
            ErrorCode.INTERNAL,
        ),
    ),
    MethodSpec(
        name="corridor.build",
        summary=(
            "Sweep a design's sections along it: a section at every round displayed chainage and every key "
            "station, the surfaces by link code and the cut and fill by average end area. The result is "
            "kept for `corridor.surface_mesh` and `corridor.volumes`, stamped with the document revision; "
            "it changes no document state. A build after an edit recomputes only the sections whose frames "
            "changed."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=CorridorBuildParams,
        result=CorridorBuildResult,
        errors=(
            ErrorCode.BAD_PARAMS,
            ErrorCode.NO_SESSION,
            ErrorCode.NO_PROJECT,
            ErrorCode.NOT_FOUND,
            ErrorCode.BUSY,
        ),
    ),
    MethodSpec(
        name="corridor.section",
        summary=(
            "One cross-section of a design at a station, evaluated now on the current design and terrain: "
            "its points, links, daylight, ground line, areas and targets. Read-only."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=CorridorSectionParams,
        result=CorridorSectionResult,
        errors=(
            ErrorCode.BAD_PARAMS,
            ErrorCode.NO_SESSION,
            ErrorCode.NO_PROJECT,
            ErrorCode.NOT_FOUND,
            ErrorCode.BUSY,
        ),
    ),
    MethodSpec(
        name="corridor.surface_mesh",
        summary=(
            "The mesh chunks of one surface of the built corridor, tile-local float32 in Godot axes, like "
            "`alignment.track_mesh`. `stale` says the corridor no longer matches the document. A reply over "
            "the frame limit (15 MiB) is refused with `E_BAD_PARAMS` before it is encoded; without "
            "`chunk_index` the message says to ask a chunk at a time. Read-only."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=CorridorSurfaceMeshParams,
        result=CorridorSurfaceMeshResult,
        errors=(
            ErrorCode.BAD_PARAMS,
            ErrorCode.NO_SESSION,
            ErrorCode.NO_PROJECT,
            ErrorCode.NOT_FOUND,
            ErrorCode.BUSY,
        ),
    ),
    MethodSpec(
        name="corridor.volumes",
        summary=(
            "The cut, fill and topsoil volumes of the built corridor, per region, in total and in bins of "
            "`bin_m` metres with the running mass haul. `stale` says the corridor no longer matches the "
            "document. Read-only."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=CorridorVolumesParams,
        result=CorridorVolumesResult,
        errors=(ErrorCode.BAD_PARAMS, ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT, ErrorCode.NOT_FOUND),
    ),
    *_PLACEMENT_METHODS,
    *_STRUCTURE_METHODS,
    MethodSpec(
        name="rules.list",
        summary=(
            "The rule packs (ADR 0021): the built-in example packs, then the packs imported into the "
            "project, each with its name, modes, hash and the modes it is active for. The built-in packs "
            "carry round example values, not taken from any standard: the user's own pack governs."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=None,
        result=RulesListResult,
        errors=(ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT),
    ),
    MethodSpec(
        name="rules.import",
        summary=(
            "Import a `coypu/rules/1` pack into the project as one undoable command: its text is stored by "
            "its hash. A pack that does not load is refused with `file:line:column: message` and the key "
            "`rules.refused` (args `line`, `column`, `reason`). Importing does not make it active."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=RulesImportParams,
        result=RulesImportResult,
        errors=(ErrorCode.BAD_PARAMS, ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT, ErrorCode.INTERNAL),
    ),
    MethodSpec(
        name="rules.set_active",
        summary=(
            "Make a pack the active one of a mode, as one undoable command: a built-in pack is stored in "
            "the project too. A null `hash` leaves the mode with no active pack, so its checks report "
            "`not_checked`. A pack that does not cover the mode is refused."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=RulesSetActiveParams,
        result=RulesSetActiveResult,
        errors=(
            ErrorCode.BAD_PARAMS,
            ErrorCode.NO_SESSION,
            ErrorCode.NO_PROJECT,
            ErrorCode.NOT_FOUND,
            ErrorCode.INTERNAL,
        ),
    ),
    MethodSpec(
        name="checks.run",
        summary=(
            "Run every check on the active variant's designs against the active packs, in a worker thread, "
            "with `job.progress` per design (phase `designs`). The result is cached by document revision: a "
            "second run of the same revision answers from the cache. When it finishes, `checks.updated` is "
            "sent to the session."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=ChecksRunParams,
        result=ChecksRunResult,
        errors=(
            ErrorCode.BAD_PARAMS,
            ErrorCode.NO_SESSION,
            ErrorCode.NO_PROJECT,
            ErrorCode.BUSY,
            ErrorCode.INTERNAL,
        ),
    ),
    MethodSpec(
        name="checks.issues",
        summary=(
            "The issues of the newest full check run, filtered by mode, family, severity and object, each "
            "with the user's note. `stale` is true until a run of the current revision finishes; "
            "`not_checked` names the checks that did not run, which never pass, each with its reason: a "
            "limit the active pack lacked, or a junction's legs. `parcels` lists the cadastral parcels the "
            "active variant's corridors cross, with the area of each within the corridor's footprint."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=ChecksIssuesParams,
        result=ChecksIssuesResult,
        errors=(ErrorCode.BAD_PARAMS, ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT),
    ),
    MethodSpec(
        name="checks.note",
        summary=(
            "Write the user's note on an issue, and whether it is accepted, as one undoable command. The "
            "note is an `issue_note` keyed by the issue's stable id, so it survives a re-run. An empty text "
            "that is not accepted removes the note."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=ChecksNoteParams,
        result=ChecksNoteResult,
        errors=(ErrorCode.BAD_PARAMS, ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT, ErrorCode.INTERNAL),
    ),
    *_JUNCTION_METHODS,
    *_MODEL_METHODS,
    *_ASSEMBLY_METHODS,
    *_MEASURE_METHODS,
)
METHODS: tuple[MethodSpec, ...] = _with_jobs(_with_read_only(_METHODS_AS_DECLARED))
JOB_METHODS = frozenset(spec.name for spec in METHODS if _takes_job_id(spec))
"""The methods that run as jobs (T-163): they take a `job_id`, and their reply carries `started_revision`."""


# --- event registry -------------------------------------------------------------------------------------
# Server-pushed events (ADR 0003). Each is an `evt` envelope with an empty `id`, the event's `method` and its
# payload in `result`. `tools/gen_protocol_docs.py` renders this table into `docs/protocol/ipc.md`.

EVENTS: tuple[EventSpec, ...] = (
    EventSpec(
        name="project.state",
        summary=(
            "Sent after a request that changes state, to every connection of the session: after each such "
            "request that completes without an error, and after a failed one that still made a change of the "
            "project (its `project_id`, `name`, `path` or `dirty` flag moved, or its contents changed). "
            "`session_revision` counts the requests that completed without an error, and the failed "
            "ones that "
            "made a change, across the session's connections. It is not the document's "
            "revision, which `project.get` and `document.changed` carry (T-166 B1). "
            "`epoch` rises by one when a `project.open` or a `project.new` completes without an error, "
            "whichever connection sent it, and only then: a save keeps it. "
            "`by_you` is true in the copy sent to the connection whose request made the change, and false in "
            "the copies sent to the others, which then refresh what they show. The copy for the requesting "
            "connection follows that request's response on that connection."
        ),
        stability=Stability.EXPERIMENTAL,
        payload=ProjectStateEvent,
    ),
    EventSpec(
        name="document.changed",
        summary=(
            "Sent to every connection of the session after each change to the document: a command, an undo, "
            "a "
            "redo, or a change made outside the commands. `revision` is the new document revision. `added`, "
            "`changed` and `removed` name the entities that changed, `sources` the sources whose cached "
            "tiles and "
            "meshes changed, and `alignments` and `tiles` the station ranges and tile ids to refetch. `full` "
            "means "
            "the change is not itemised, so the client reloads what it shows. A client refetches what the "
            "event "
            "names, and the Layers and Inspector panels show the state the revision names. `own` is true "
            "only in the copy sent to the connection whose request made the change (T-166 B1)."
        ),
        stability=Stability.EXPERIMENTAL,
        payload=DocumentChangedEvent,
    ),
    EventSpec(
        name="session.variant_changed",
        summary=(
            "Sent to every connection of the session when `variant.activate` changes the variant the "
            "session edits "
            "in. It is not a document change: the revision does not move, and no `document.changed` is sent."
        ),
        stability=Stability.EXPERIMENTAL,
        payload=VariantChangedEvent,
    ),
    EventSpec(
        name="checks.updated",
        summary=(
            "Sent to every connection of the session when a full check run (`checks.run`) finishes: the "
            "revision it checked and its issue counts by severity. `checks.issues` then lists them."
        ),
        stability=Stability.EXPERIMENTAL,
        payload=ChecksUpdatedEvent,
    ),
    EventSpec(
        name="session.ended",
        summary=(
            "Sent to every connection that joined the app's session when the app connection closes. The "
            "session is then over: each later request of those connections, except `session.ping`, is "
            "refused with E_NO_SESSION. Closing a joined connection does not send it."
        ),
        stability=Stability.EXPERIMENTAL,
        payload=SessionEndedEvent,
    ),
    EventSpec(
        name="view.capture_requested",
        summary=(
            "Asks the app to capture its view for a pending `view.capture`. The app answers with "
            "`view.capture_result`, one part at a time, under the same `request_id`. Only the app connection "
            "receives it."
        ),
        stability=Stability.INTERNAL,
        payload=ViewCaptureRequestedEvent,
    ),
    EventSpec(
        name="job.progress",
        summary=(
            "The progress of a request sent with a `job_id` (T-163), to the connection that sent it only, at "
            "most 10 times a second per job. `phase` is a stable word for the step it is in, `done` the "
            "units of that step finished, and `total` their count, null when it is not known. A progress "
            "event may be dropped; the request's reply is what ends the job."
        ),
        stability=Stability.EXPERIMENTAL,
        payload=JobProgressEvent,
    ),
    # T-211 B: the quantity engine's job event
    *QUANTITY_EVENTS,
    # T-312: a linked file's state
    *REFERENCE_EVENTS,
)
