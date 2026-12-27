"""Method dispatch: envelope params → domain calls → result fields + wire blobs (ADR 0003)."""

from __future__ import annotations

import asyncio
import contextlib
import hmac
import json
import logging
import math
import os
import re
import secrets
import sqlite3
import struct
import sys
import time
import unicodedata
from collections import Counter
from collections.abc import Awaitable, Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date
from functools import partial
from pathlib import Path
from typing import Any
from xml.etree.ElementTree import ParseError

import msgspec
import numpy as np

from coypu_design.alignment import parallel
from coypu_design.alignment.alignment_design import ChainageBreak, Infeasible, variant_span
from coypu_design.checks.registry import Context
from coypu_design.checks.sectional import gauge_section
from coypu_design.checks.speed import deficiency_along
from coypu_design.earthworks import (
    FLAG_NO_GROUND,
    FormationTemplate,
    GroundProfile,
    check_work_budget,
    ground_profile,
    section_line,
    station_grid,
    with_corridor_areas,
    with_structures,
)
from coypu_design.placement import generators as placement_generators
from coypu_design.placement.errors import PlacementError
from coypu_design.sections.evaluate import section_at
from coypu_design.sections.schema import SectionError
from coypu_design.sections.surfaces import changed_chunks, surface_chunks, surface_codes
from coypu_design.sections.sweep import MIN_SPACING_M, Corridor, Rebuild, sweep, swept_areas
from coypu_document import cache as provider_cache
from coypu_document import (
    camera_path_rows,
    coypub,
    definitions,
    design_tables,
    file_stamp,
    label_rows,
    migrations,
    placement_rows,
    props,
    recorder,
    recovery,
    run_plan_rows,
    timetable_rows,
    variants,
)
from coypu_document import engine_sources as kept_sources
from coypu_document import lock as project_lock
from coypu_document import settings as project_settings
from coypu_document import store as project_store
from coypu_document.coypub import StageRecord, VariantRecord
from coypu_document.design_tables import DesignRow
from coypu_document.links import SourceInfo
from coypu_document.store import (
    ProjectStore,
    StoredFile,
    base_name,
    member_suffix,
    oversize,
    quoted,
    staged_from_files,
    unsafe_reason,
)
from coypu_document.working_copy import WorkingCopy
from coypu_io_coypu.archive import MAP_BACK_WARNING_PREFIX, CoypuLine, CoypuProject, read_coypu
from coypu_io_coypu.catalogue.vehicles import Catalogue, load_catalogue, resolve
from coypu_io_coypu.geometry import (
    FALLBACK_WARNING,
    GATE_SEVERAL_ALIGNMENTS,
    optimised_alignment,
    simulated_stops_warning,
)
from coypu_io_coypu.kinematics_csv import read_kinematics_csv, read_stops_csv
from coypu_io_coypu.vehicles import generic_spec
from coypu_io_gis import crs_search
from coypu_io_gis.catalogue import INSTALLED
from coypu_io_gis.envelope import (
    EnvelopeOptions,
    GisExtraMissing,
    OverwriteRefused,
    check_overwrite,
    default_epsg,
    export_corridor_envelope,
    validate_output_crs,
)
from coypu_io_gis.imagery import layer_for_payload, register_imagery_readers
from coypu_io_gis.imagery.cuzk_wmts import tile_report
from coypu_io_gis.imagery.mesh_tiles import ImageryTile, compose_tile, height_range
from coypu_io_gis.message_keys import MESSAGES as GIS_MESSAGES
from coypu_io_gis.models import register_model_readers
from coypu_io_gis.models.ifc_reader import ALIGNMENTS_COUNT as IFC_ALIGNMENTS_COUNT
from coypu_io_gis.models.ifc_reader import FORMAT_ID as IFC_FORMAT_ID
from coypu_io_gis.pointcloud import register_pointcloud_readers
from coypu_io_gis.providers import is_snapshot, provider_known, provider_reader, register_builtin_providers
from coypu_io_gis.providers.fetch import HttpError
from coypu_io_gis.realitymesh import register_reality_mesh_readers
from coypu_io_gis.sources.hints import ProductHints, product_hints
from coypu_io_gis.sources.registry import PROVIDER_ID_FORM, InspectReport, plugin_report
from coypu_io_gis.sources.registry import providers as registered_providers
from coypu_io_gis.sources.registry import readers as registered_readers
from coypu_io_gis.sources.runner import (
    NOT_KEPT_WARNING,
    READ_AGAIN_WARNING,
    READING_DAMAGED,
    UNKNOWN_LICENCE,
    CrsRequired,
    HeightAt,
    ImportOutcome,
    NoAlignments,
    ReaderFailure,
    UnknownAlignment,
    changes_of,
    clip_polygon,
    find_provider,
    inspect_provider,
    inspect_source,
    outcome_refs,
    pin_provider_source,
    run_import,
    run_provider_import,
    run_snapshot_import,
    snapshot_cache_files,
    stored_payloads,
    warning_refs_of,
)
from coypu_io_gis.sources.warned import as_ref
from coypu_io_gis.terrain import register_builtin_readers
from coypu_io_gis.vector import register_vector_readers
from coypu_io_landxml import design_csv
from coypu_io_landxml.design_csv import PiRow, VpiRow
from coypu_io_landxml.reader import ConversionReport, LandXmlAlignment, read_landxml, to_alignment
from coypu_io_mesh import buildings as mesh_buildings  # noqa: F401 (registers the BUILDINGS builder)
from coypu_io_mesh import models as mesh_models  # noqa: F401 (registers the MODELS builder, T-226)
from coypu_io_mesh import vegetation as mesh_vegetation  # noqa: F401 (registers the VEGETATION builder)
from coypu_io_mesh import water as mesh_water  # noqa: F401 (registers the WATER builder)
from coypu_io_mesh.context_mesh import MESH_BUILDERS, MeshBakeTimeout
from coypu_io_mesh.terrain_tiles import (
    TerrainTile,
    bake_tile,
    check_level,
    tile_bounds,
    tile_edge,
    tiles_for_coverage,
)
from coypu_io_mesh.track import TrackMeshLayout, bake_track_chunks, merge_ranges, track_mesh_layout
from coypu_kernel.cancel import Cancelled, CancelToken
from coypu_kernel.crs import (
    BasePoint,
    ProjectCRS,
    basis_to_godot,
    points_to_godot,
    quaternion_from_matrix,
    vector_to_godot,
)
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.geometry.cant import RotationPivot
from coypu_kernel.ids import new_id
from coypu_kernel.imagery import DEFAULT_OVERLAY_OPACITY, ImageryLayer, bounds_meet, is_overlay
from coypu_kernel.lrs import frames
from coypu_kernel.messages import MessageError, keyed
from coypu_kernel.sampling import FrameTable, bake_frame_table, bake_stations
from coypu_kernel.terrain import TerrainGrid, TerrainPoints, TerrainTin
from coypu_kernel.terrain_surface import (
    StackSource,
    TerrainStack,
    precedence_key,
    source_resolution_m,
    stack_from_sources,
    surface_for_source,
)
from coypu_kinematics.run import KinematicsRun, Stop
from coypu_kinematics.table import StopTime, bake_run_table
from coypu_kinematics.trainset_def import Trainset
from coypu_kinematics.vehicle import (
    LIVERIES,
    CarSpec,
    CoypuVehicleRows,
    TractionBand,
    VehicleDynamics,
    VehicleSpec,
)
from coypu_model.context import NOTE_MAX, ContextFeature, ObjectOverride, refused_character
from coypu_model.context_models import CONTEXT_OBJECT_KINDS
from coypu_model.sources import (
    Anchor,
    BBoxClip,
    ChangedObject,
    ChangeReport,
    CorridorClip,
    FileOrigin,
    ImportSettings,
    ProviderOrigin,
    Reconciliation,
    SourceKind,
)
from coypu_protocol import PROTOCOL_VERSION
from coypu_protocol import messages as wire
from coypu_protocol.build_version import build_version
from coypu_protocol.codec import encode_frame, frame_size
from coypu_protocol.messages import (
    HISTORY_PAGE_MAX,
    READ_ONLY_EXEMPT,
    AlignmentBandsParams,
    AlignmentEnvelopeParams,
    AlignmentEnvelopeResult,
    AlignmentFrameTableParams,
    AlignmentFrameTableResult,
    AlignmentGetParams,
    AlignmentListResult,
    AlignmentSummary,
    AlignmentTrackMeshParams,
    AlignmentTrackMeshResult,
    AlignmentUpdateParams,
    AssemblyPreviewParams,
    AssemblyPreviewResult,
    BaseMapGetParams,
    BaseMapGetResult,
    BaseMapLayerInfo,
    BaseMapTileInfo,
    BasePointDTO,
    BBoxClipDTO,
    CarSpecDTO,
    CatalogueVehiclesResult,
    ChangedObjectDTO,
    ChangeReportWire,
    CompareObjectDTO,
    ContextFeatureInfo,
    ContextMeshParams,
    ContextMeshResult,
    ContextOverrideDTO,
    ContextOverrideParams,
    ContextOverrideResult,
    ContextOverridesParams,
    ContextOverridesResult,
    ContextTileInfo,
    ContextTileParams,
    ContextTileResult,
    ContextTilesParams,
    ContextTilesResult,
    ContinuesDTO,
    CorridorBuildParams,
    CorridorBuildResult,
    CorridorClipDTO,
    CorridorMeshChunkInfo,
    CorridorSectionParams,
    CorridorSurfaceMeshParams,
    CorridorSurfaceMeshResult,
    CorridorVolumesParams,
    CorridorVolumesResult,
    CoypuLineDTO,
    CrsSearchEntryDTO,
    CrsSearchParams,
    CrsSearchResult,
    DesignCreateFromPointsParams,
    DesignExportCsvParams,
    DesignExportCsvResult,
    DesignExportParams,
    DesignExportResult,
    DesignGetParams,
    DesignGetResult,
    DesignImportCsvParams,
    DesignObjectDTO,
    DesignParallelDefaultResult,
    DesignPreviewParams,
    DesignPreviewResult,
    DesignReferenceStationParams,
    DesignReferenceStationResult,
    EntityGetParams,
    EntityIdsResult,
    EntityPropsResult,
    EntityPropsSchemaParams,
    EntitySetPropsParams,
    EntitySetStageParams,
    EntitySetStatusParams,
    Envelope,
    ErrorCode,
    FileOriginDTO,
    FormationTemplateDTO,
    GeneratedDTO,
    GeneratorCreateParams,
    GeneratorPreviewParams,
    GeneratorPreviewResult,
    GeneratorSetParams,
    GroundProfileParams,
    GroundProfileResult,
    HistoryEntryDTO,
    HistoryGotoParams,
    HistoryListParams,
    HistoryListResult,
    HistoryStepResult,
    IdResult,
    ImageryTileInfo,
    ImageryTileParams,
    ImageryTileResult,
    ImageryTilesParams,
    ImageryTilesResult,
    ImportCoypuParams,
    ImportCoypuResult,
    ImportFormatProviderDTO,
    ImportFormatReaderDTO,
    ImportFormatsResult,
    ImportInspectParams,
    ImportInspectResult,
    ImportKinematicsParams,
    ImportKinematicsResult,
    ImportLandxmlParams,
    ImportLandxmlResult,
    ImportRunParams,
    ImportRunResult,
    ImportSettingsDTO,
    InstanceSetInfo,
    IssueDTO,
    KinematicsComputeParams,
    LineageDiffDTO,
    LockHolderDTO,
    MeshSurfaceInfo,
    MessageRef,
    ModelImportParams,
    ObjectPreviewParams,
    ObjectPreviewResult,
    ObjectRecordDTO,
    PluginInfoDTO,
    PluginsListResult,
    ProjectInfoResult,
    ProjectNewParams,
    ProjectOpenParams,
    ProjectSaveParams,
    ProjectStateEvent,
    PropSetDTO,
    PropsSchemaResult,
    ProviderOriginDTO,
    RuleSpecDTO,
    RunGetParams,
    RunGetResult,
    RunListResult,
    RunSummary,
    ScatterSpecDTO,
    SectionGetTextParams,
    SessionHelloParams,
    SessionHelloResult,
    SessionPingParams,
    SessionPingResult,
    SourceChangesParams,
    SourceChangesResult,
    SourceDatasetDTO,
    SourceGetParams,
    SourceListResult,
    SourcePlaceDTO,
    SourceRemoveParams,
    SourceRemoveResult,
    SourceSummary,
    SourceUpdateParams,
    SpeedsGetParams,
    StageCreateParams,
    StageDeleteParams,
    StageDeleteResult,
    StageDTO,
    StageListResult,
    StageReorderParams,
    StageUpdateParams,
    StopDTO,
    TemplateListResult,
    TerrainTileInfo,
    TerrainTileParams,
    TerrainTileResult,
    TerrainTilesParams,
    TerrainTilesResult,
    TrackMeshChunkInfo,
    TractionBandDTO,
    TrainsetCreateParams,
    TrainsetDTO,
    TrainsetGetParams,
    TrainsetSetLiveryParams,
    TrainsetSummary,
    VariantActivateResult,
    VariantCompareParams,
    VariantCompareResult,
    VariantCreateParams,
    VariantDeleteResult,
    VariantDTO,
    VariantIdParams,
    VariantListResult,
    VariantRenameParams,
    VariantSetNoteParams,
    VehicleDynamicsDTO,
    VehicleSpecDTO,
    ViewCaptureParams,
    ViewCaptureRequestedEvent,
    ViewCaptureResult,
    ViewCaptureResultParams,
)
from coypu_server import (
    assembly_editor,
    check_view,
    commands,
    computed_runs,
    design_commands,
    design_start,
    design_views,
    history_steps,
    input_checks,
    junction_core,
    junction_views,
    measure_views,
    model_import,
    placement_commands,
    placement_scene,
    placement_views,
    plain_messages,
    reference_files,  # T-312: the linked files (ADR 0032)
    reference_imports,
    reference_saves,
    reference_state,
    rule_checks,
    rule_generators,
    rule_meshes,
    steps,
    structure_commands,  # noqa: F401  (registers the structure commands, T-195)
    structure_views,
    track_detail,
)
from coypu_server import sections as corridor_sections
from coypu_server.basemap import (
    BASEMAP_MIN_PAGE_BYTES,
    BASEMAP_TILE_SLACK,
    BaseMapTiles,
    build_tiles,
    layer_counts,
    layer_table,
    select_page,
)
from coypu_server.commands import CommandOutcome
from coypu_server.context import (
    ALIGNMENT_KINDS,
    INDEX_OFF_LOOP_FEATURES,
    MAX_FRAME_BYTES,
    MESH_BAKE_DEADLINE_S,
    BakedMesh,
    ContextIndex,
    ContextItem,
    DrapedTile,
    MeshRefusal,
    alignment_token,
    build_index,
    drape_features,
    drape_tile,
    listed_digest,
    mesh_bytes_estimate,
    mesh_context,
    mesh_parts,
)
from coypu_server.context_import import reader_available, refuse_draped_models, taken_ids
from coypu_server.design_cache import evaluation_of
from coypu_server.errors import ProtocolError
from coypu_server.message_keys import MESSAGES as SERVER_MESSAGES
from coypu_server.message_keys import no_project, refusal, refusal_of
from coypu_server.reference_files import Looker
from coypu_server.session import (
    AlignmentEntry,
    ContextCache,
    DesignEntry,
    EngineSources,
    ImageryCache,
    PendingCapture,
    ProjectState,
    RunEntry,
    Session,
    SourceEntry,
    SourceWarning,
    TerrainCache,
    check_job,
    current_job,
    job_cancelled,
    links_path,
    next_generation,
    report_progress,
)
from coypu_server.track_mesh_cache import LayoutKey, design_content_key, layout_key

register_builtin_readers()
register_vector_readers()
register_imagery_readers()
register_model_readers()
register_pointcloud_readers(report_progress)
register_reality_mesh_readers()
register_builtin_providers()

log = logging.getLogger(__name__)

HandlerResult = tuple[dict[str, Any], dict[str, np.ndarray]]
# A handler is a plain function, or a coroutine function for work that must not block the event loop: the
# server runs those as tasks (ADR 0003, long calls never block the event loop).
Handler = Callable[[Session, "dict[str, Any] | None"], "HandlerResult | Awaitable[HandlerResult]"]


async def _offload[T](session: Session, fn: Callable[..., T], *args: Any) -> T:
    """Run blocking `fn` in a worker thread so the event loop keeps answering pings (ADR 0003 addendum), with
    at most `MAX_EXECUTING` such threads per connection."""
    async with session.gate:
        return await asyncio.to_thread(fn, *args)


def _convert(params: dict[str, Any] | None, kind: type) -> Any:
    try:
        return msgspec.convert(params or {}, type=kind)
    except msgspec.ValidationError as exc:
        raise ProtocolError(ErrorCode.BAD_PARAMS, str(exc)) from exc
    except (SystemError, OverflowError) as exc:  # msgspec refuses an integer too large for a float (F13)
        raise ProtocolError(ErrorCode.BAD_PARAMS, "a number is out of range") from exc


def _require_hello(session: Session) -> None:
    if not session.hello_received:
        raise ProtocolError(ErrorCode.NO_SESSION, "session.hello must be sent first")


def _require_project(session: Session) -> ProjectState:
    _require_hello(session)
    if session.project is None:
        raise no_project()
    return session.project


def _crs_str(crs: ProjectCRS | None) -> str | None:
    if crs is None:
        return None
    epsg = crs.epsg
    return f"EPSG:{epsg}" if epsg is not None else crs.name


def _base_point_dto(base: BasePoint | None) -> BasePointDTO | None:
    return BasePointDTO(base.easting, base.northing, base.height) if base is not None else None


def _alignment_summary(alignment_id: str, entry: AlignmentEntry) -> AlignmentSummary:
    return AlignmentSummary(
        alignment_id=alignment_id,
        name=entry.alignment.name,
        mode=entry.alignment.mode.value,
        station_start=entry.alignment.station_start,
        station_end=entry.alignment.station_end,
        length=entry.alignment.length,
        warnings=entry.warnings,
        profile_idealised=entry.profile_idealised,
    )


def _design_summary(project: ProjectState, design_id: str, entry: DesignEntry) -> AlignmentSummary:
    """A design as an alignment summary (T-173): its evaluated alignment's name, mode and stations, with the
    design flag and the imported alignment it was derived from."""
    alignment = evaluation_of(project.evaluations, design_id, entry.design).alignment
    return AlignmentSummary(
        alignment_id=design_id,
        name=alignment.name,
        mode=alignment.mode.value,
        station_start=float(alignment.station_start),
        station_end=float(alignment.station_end),
        length=float(alignment.length),
        design=True,
        source_alignment_id=entry.source_alignment_id,
        derived_tolerance_m=_derived_tolerance(entry),
    )


def _derived_tolerance(entry: DesignEntry) -> float | None:
    """The position tolerance a design was derived within, as its derivation report records it (T-256); None
    for a design not derived from an import, or derived before the report recorded it."""
    value = None if entry.derivation is None else entry.derivation.get("tolerance_m")
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) else None


def _alignment_list(project: ProjectState) -> tuple[AlignmentSummary, ...]:
    """The imported alignments, then the designs of the active variant (T-173, T-167)."""
    imported = tuple(
        _alignment_summary(alignment_id, entry) for alignment_id, entry in project.alignments.items()
    )
    return imported + tuple(
        _design_summary(project, design_id, entry)
        for design_id, entry in design_commands.active_designs(project).items()
    )


def _alignment_of(project: ProjectState, alignment_id: str) -> Alignment:
    """The alignment an `alignment.*` reader serves: an imported alignment, or the evaluation of a design
    (ADR 0015 decision 1, T-173) of the active variant. Refused with `E_NOT_FOUND` for any other id."""
    entry = project.alignments.get(alignment_id)
    if entry is not None:
        return entry.alignment
    design = design_commands.active_entry(project, alignment_id)
    if design is None:
        raise ProtocolError(ErrorCode.NOT_FOUND, f"unknown alignment_id '{alignment_id}'")
    return evaluation_of(project.evaluations, alignment_id, design.design).alignment


def _project_info(project: ProjectState, epoch: int) -> ProjectInfoResult:
    summaries = _alignment_list(project)
    return ProjectInfoResult(
        project_id=project.project_id,
        crs=_crs_str(project.crs),
        base_point=_base_point_dto(project.base_point),
        epoch=epoch,
        alignments=summaries,
        name=project.name,
        path=project.path,
        dirty=project.dirty,
        revision=project.revision,
        saved_revision=project.saved_revision,
        warnings=(*project.open_warnings, *_opened_warnings(project.sources)),
        read_only=project.read_only,
        holder=_holder_dto(project.lock_holder),
    )


def _holder_dto(holder: project_lock.LockHolder | None) -> LockHolderDTO | None:
    if holder is None:
        return None
    return LockHolderDTO(
        pid=holder.pid, host=holder.host, user=holder.user, time=holder.time, app_version=holder.app_version
    )


READ_ONLY_OPEN_WARNING = (
    "'{name}' is open read-only: {holder} holds its lock. Changes are refused; reopen the file to edit it "
    "once "
    "that process has closed it. If that process is gone, delete the lock file '{lock}' by hand."
)
"""The warning an open gives for a file another live process is editing (ADR 0014 §3). Raised again on each
open."""
WRITING_OPEN_WARNING = (
    "'{name}' is open read-only: its lock is being written by another process. Changes are refused; reopen "
    "the "
    "file to edit it once that process has finished."
)
"""The warning of an unreadable lock written in the last two seconds: another process is writing it now."""
UNWRITABLE_OPEN_WARNING = "This folder cannot be written, so '{name}' is open read-only."
"""The warning of a file whose folder takes no lock file: it is open read-only, with no holder named."""
READ_ONLY_FILE_WARNING = (
    "The file '{name}' is marked read-only, so it is open read-only. To edit it, save it under another name."
)
"""The warning of a project file that takes no write (T-297): said on opening, not at the first save."""
FOR_READING_WARNING = (
    "'{name}' was opened for reading: it takes no lock, so its changes are refused. Open it again without "
    "reading only to edit it."
)
"""The warning of a read-only open (`project.open` with `read_only`, the assistant's read-only open)."""
STALE_LOCK_WARNING = "'{name}': its lock was left by {holder}, which has stopped; the lock is taken over"
"""The warning an open or a save gives when it takes over the lock of a process of another user that has
stopped. This user's own is taken over in silence: every exit of the app ends its backend and leaves one."""
UNREADABLE_LOCK_HOLDER = "a process whose lock record is unreadable"
READ_ONLY_REFUSAL = "'{name}' is open read-only: {why}, so '{method}' is refused"


def _lock_warnings(name: str, acquisition: project_lock.Acquisition) -> tuple[str, ...]:
    if not acquisition.took_over or (
        acquisition.previous is not None and project_lock.own(acquisition.previous)
    ):
        return ()
    who = UNREADABLE_LOCK_HOLDER if acquisition.previous is None else acquisition.previous.describe()
    return (STALE_LOCK_WARNING.format(name=name, holder=who),)


def _acquire_lock(target: Path) -> project_lock.Acquisition:
    try:
        return project_lock.acquire(target)
    except project_lock.LockUnavailable as exc:
        raise ProtocolError(ErrorCode.BAD_PARAMS, str(exc)) from exc


def release_project_lock(project: ProjectState | None) -> None:
    """Release the project's own lock, if it holds one (ADR 0014 §3). Never raises."""
    if project is not None and project.lock is not None:
        project_lock.release(project.lock)
        project.lock = None


def read_only_refusal(
    session: Session, method: str, mutates: bool, params: dict[str, Any] | None = None
) -> ProtocolError | None:
    """The refusal of a change made while the session's project is read-only (`E_READ_ONLY`), or None when the
    call may proceed. Only a mutating method other than the exempt three is refused (ADR 0014 §3). A Save As
    to another path is allowed: the session then edits that file and holds its lock (T-166 B1)."""
    project = session.project
    if project is None or not project.read_only or not mutates or method in READ_ONLY_EXEMPT:
        return None
    if method == "project.save" and _is_save_as(project, params):
        return None
    return ProtocolError(
        ErrorCode.READ_ONLY,
        READ_ONLY_REFUSAL.format(name=project.name, why=project.read_only_why, method=method),
    )


def _is_save_as(project: ProjectState, params: dict[str, Any] | None) -> bool:
    """Whether a `project.save` names a path other than the project's own file."""
    raw = (params or {}).get("path")
    if not isinstance(raw, str) or project.path is None:
        return False
    return os.path.normcase(os.path.abspath(raw)) != os.path.normcase(os.path.abspath(project.path))


def _token_matches(expected: str, supplied: str) -> bool:
    """Constant-time comparison; an empty expected token matches nothing, so it never disables the check."""
    if not expected:
        return False
    return hmac.compare_digest(expected.encode("utf-8"), supplied.encode("utf-8"))


SESSION_ROLES = ("", "app")
SESSION_JOINS = ("", "app")
SESSION_SCOPES = ("full", "read")


def parse_session_hello(params: dict[str, Any] | None) -> SessionHelloParams:
    """The hello's params, checked: the shape, the values of `role`, `join` and `scope`, and the pairs that
    cannot be combined (T-146, Part C). A refusal here is `E_BAD_PARAMS`, before the token is looked at."""
    req = _convert(params, SessionHelloParams)
    if req.role not in SESSION_ROLES:
        raise ProtocolError(ErrorCode.BAD_PARAMS, f"role must be '' or 'app', got '{req.role}'")
    if req.join not in SESSION_JOINS:
        raise ProtocolError(ErrorCode.BAD_PARAMS, f"join must be '' or 'app', got '{req.join}'")
    if req.scope not in SESSION_SCOPES:
        raise ProtocolError(ErrorCode.BAD_PARAMS, f"scope must be 'full' or 'read', got '{req.scope}'")
    if req.role and req.join:
        raise ProtocolError(ErrorCode.BAD_PARAMS, "role and join cannot both be given")
    if req.role == "app" and req.scope != "full":
        raise ProtocolError(ErrorCode.BAD_PARAMS, "the app connection is always full scope")
    return req


def check_session_token(expected_token: str | None, supplied: str) -> None:
    """Refuses a hello whose token is not the server's (`E_UNAUTHORIZED`). `None` is the test-only
    no-token mode."""
    if expected_token is not None and not _token_matches(expected_token, supplied):
        raise ProtocolError(ErrorCode.UNAUTHORIZED, "unauthorized")


def session_hello_result(session: Session, req: SessionHelloParams) -> dict[str, Any]:
    """A hello that has passed its checks: the session is ready for this connection. The result says whether
    the connection shares the app's session and with what scope."""
    session.hello_received = True
    result = SessionHelloResult(
        session_id=session.session_id,
        protocol_version=PROTOCOL_VERSION,
        server_version=build_version(),
        joined=req.join == "app",
        scope=req.scope,
    )
    return msgspec.to_builtins(result)


def handle_session_hello(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    """The hello of a connection bound to `session`: the token, then the session is ready."""
    req = parse_session_hello(params)
    check_session_token(session.expected_token, req.token)
    return session_hello_result(session, req), {}


def handle_session_ping(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    _require_hello(session)
    req = _convert(params, SessionPingParams)
    result = SessionPingResult(client_time_ms=req.client_time_ms, server_time_ms=time.time_ns() // 1_000_000)
    return msgspec.to_builtins(result), {}


def _unpin_provider_source(source_id: str, entry: SourceEntry) -> None:
    """Unpin, in its provider's cache, the file of one provider source (T-133)."""
    origin = entry.dataset.origin
    if isinstance(origin, ProviderOrigin):
        try:
            cache_dir = provider_cache.provider_cache_dir(origin.provider_id)
        except ValueError:
            return  # an unusable id never had a cache folder, so nothing is pinned under it
        provider_cache.ProviderCache(cache_dir).unpin(source_id)


def release_provider_pins(project: ProjectState | None) -> None:
    """Unpin, in the provider caches, the files of every provider source of `project` (T-133).
    A replaced or closed project keeps none of them: the cache may then evict those files again."""
    if project is None:
        return
    for source_id, entry in project.sources.items():
        _unpin_provider_source(source_id, entry)


def release_working(project: ProjectState | None) -> None:
    """Close the working copy's connection, before its store folder is moved away (T-166 B1). Never raises."""
    if project is not None and project.working is not None:
        try:
            project.working.close()
        except sqlite3.Error:
            pass
        project.working = None


def drop_parses() -> None:
    """Empty the process's cache of parsed files (T-326): it holds up to 512 MB for an import that may follow
    its inspect, and with the project gone none does. A module nobody has loaded holds nothing."""
    registry = sys.modules.get("coypu_io_gis.sources.registry")
    if registry is not None:
        registry.PARSE_CACHE.clear()


def release_project(project: ProjectState | None) -> None:
    """Everything a closed project keeps outside the session: its provider pins, its working copy (T-166 B1),
    and its working store of imported files (T-145, A2). Never raises. Its project lock goes too (ADR 0014
    §3)."""
    if project is not None:
        drop_parses()
    release_provider_pins(project)
    release_project_lock(project)
    release_working(project)
    if project is not None and project.store is not None:
        project.store.discard()
        project.store = None


def note_for_recovery(session: Session, project: ProjectState) -> None:
    """Note in the project's store which state its file holds, so that unsaved work outlives this process
    (T-326). Only the app's session keeps such work, and a read-only project has none."""
    if session.app_send is None or project.store is None or project.read_only:
        return
    position = project.saved_position
    if position is None and not project.recovered:  # what an open read differently is not the user's work
        position = (project.history_cursor, project.cursor_revision)
    project.recovery_note, project.recovery_noted = recovery.note_session(
        project.store.root, project.name, project.path, position, project.links_from, project.file_stamp
    )


def renew_note(project: ProjectState) -> None:
    """Before a change of the project, and before its end: the store holds the session's note (T-326). One
    that could not be written is tried again. A stale working copy holds a change without a history entry, so
    the note then says that no file holds the project's state, whatever the position. Never raises."""
    note = project.recovery_note
    if note is None or project.store is None:
        return
    if project.working_copy_stale and project.dirty and note.position is not None:
        project.recovery_note = note = replace(note, position=None)
        project.recovery_noted = False
    if not project.recovery_noted:
        project.recovery_noted = recovery.write_note(project.store.root, note)


def forget_recovery(project: ProjectState) -> None:
    """The user has decided about the project's changes: nothing of it is kept (T-326)."""
    project.recovery_note = None
    if project.store is not None:
        recovery.forget_session(project.store.root)


def keep_and_release(project: ProjectState | None) -> recovery.Outcome:
    """Blocking: the end of an app's project that nobody was asked about (T-326): unsaved work moves to the
    recovery folder, then the project is released. A stale working copy is written from memory first. Work
    that cannot be moved stays in its store, which is never discarded with it. Never raises."""
    if project is None:
        return recovery.Outcome()
    renew_note(project)
    if project.recovery_note is not None and project.working_copy_stale and project.working is not None:
        try:
            commands.flush_working(project.working, _snapshot(project))
            project.working_copy_stale = False
        except Exception as exc:  # the copy then holds everything but the change that failed
            log.warning("the last change is not in the recovery copy: %s", type(exc).__name__)
    release_working(project)  # the log is in the file, and nothing holds the file open
    outcome = recovery.Outcome()
    note = project.recovery_note
    if project.store is not None and note is not None:
        outcome = recovery.keep_if_unsaved(project.store.root, note)
        unsaved = note.position != (project.history_cursor, project.cursor_revision)
        if unsaved and outcome == recovery.Outcome():  # the working copy itself is gone
            outcome = recovery.Outcome(unkept=recovery.LOST)
        if outcome.unkept:
            project.store.leave()
            project.store = None
    release_project(project)
    return outcome


def _replace_project(session: Session, project: ProjectState, pinned: tuple[ImportOutcome, ...] = ()) -> None:
    """Put `project` in place of the session's project (review decision 10).

    The old project's pins are released first, then the new project's sources are pinned, then the new
    project is assigned, and the old store is discarded last.
    An exception between these steps cannot leave the old project without its store, and source ids repeat
    across Save As copies, so the old pins go before the new ones.
    The new working copy's connection opens once the pins are made, so a failed pin leaves no file open in the
    store that is then discarded. It is held until the project is released: SQLite checkpoints when the last
    connection closes, so without it a command that commits on a worker's own connection would pay for that
    (T-271)."""
    old = session.project
    if old is not None:
        drop_parses()
    release_provider_pins(old)
    for outcome in pinned:
        pin_provider_source(outcome)  # on the event loop: a connection that closed mid-open pins nothing
    if project.working is not None:
        project.working.open()
    session.project = project
    if old is not None and project.lock is not None and old.lock is project.lock:
        old.lock = None  # a reopen of the same file keeps its lock: the new project holds it now
    release_project_lock(old)  # the old project's lock goes once it is no longer the session's
    release_working(old)  # its working copy's connection closes before its store folder is moved
    if old is not None and old.store is not None:
        old.store.discard()
        old.store = None


def handle_project_new(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    """A new project with a working copy of its own, written fresh (T-166 B1). Its store holds the copy. With
    a template (T-176), the copy's `definition` table records the template, and the CRS defaults to its."""
    _require_hello(session)
    req = _convert(params, ProjectNewParams)
    template = design_start.named_template(req.template) if req.template is not None else None
    crs_text = req.crs
    if not crs_text and template is not None and template.template is not None:
        epsg = template.template.crs_epsg
        crs_text = None if epsg is None else f"EPSG:{epsg}"
    crs = input_checks.project_crs(crs_text) if crs_text else None
    base = (
        BasePoint(req.base_point.easting, req.base_point.northing, req.base_point.height)
        if req.base_point is not None
        else None
    )
    project = ProjectState(project_id=str(new_id()), crs=crs, base_point=base)
    project.variants = (coypub.base_variant(project.project_id, project.created_at),)
    store = ProjectStore.create()
    try:
        document = _document_of(project, project.name)
        project.working = WorkingCopy.fresh(store.root, document, project.created_at)
        if template is not None:
            definitions.write_definition(project.working.open(), template.record())
    except BaseException:
        release_working(project)
        store.discard()
        raise
    project.store = store
    _replace_project(session, project)
    note_for_recovery(session, project)
    return _replaced(session)


def _replaced(session: Session) -> HandlerResult:
    """The reply of a request that replaced the session's project (F72). The handler raises the epoch on its
    success path, because the reply carries it: a request that fails before this point raises nothing."""
    session.epoch += 1
    return msgspec.to_builtins(_project_info(session.project, session.epoch)), {}


def handle_project_get(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = _require_project(session)
    return msgspec.to_builtins(_project_info(project, session.epoch)), {}


# --- the project file (T-145, Part A1): save, open and the dirty flag ------------------------------------

UNMARKED_METHODS = frozenset(
    {
        "session.hello",
        "project.new",
        "project.open",
        "project.save",
        "project.close",
        "recovery.open",
        "history.undo",
        "history.redo",
        "history.goto",
        "variant.activate",
        "review.attach_snapshot",
    }
)
"""Mutating methods that are not recorded as an untracked change: the hello changes only the session, the
project methods and the recovery's open replace, save or close the project, and the two history steps record
their own change in the working copy (ADR 0013 §4), so recording them again would drop the redo entries. The
variant activation changes only the session (T-167), so it has no history entry either. The snapshot upload
(T-229 A) changes only the session's uploads, for the same reason."""

SOURCE_UNAVAILABLE_WARNING = "'{name}': its files are not in this project file"
NOT_READ_REASON = "this computer has no reading of its linked file"  # T-312
_NO_FILES = "its files are not in this project file"  # the reason a source with no files shows (T-156 A2)
UNKNOWN_PROVIDER_REASON = "made by a newer version: the provider '{provider}' is unknown"
UNKNOWN_PROVIDER_ANY_REASON = "made by a newer version: an unknown provider"  # an id in no provider-id form
_PROVIDER_ID_FORM = PROVIDER_ID_FORM  # the form the registry and the project reader share
CACHED_TOO_LARGE_REASON = "its data in the download cache is larger than a source may hold"
LEGACY_REASON = "saved before its data was kept in the project; re-import it to fetch and keep its data"
LEGACY_WARNING = (
    "'{name}' was saved before its data was kept in the project; it was read from the download cache and is "
    "kept from the next save"
)
"""A snapshot saved before its bodies were kept, read from the cache: it stays changed until saved."""
FORMAT_MISMATCH_REASON = "the project file names another reader for this source"
KEPT_AS_READ_WARNING = (
    "'{name}' is not available, so it was saved as it was read: its records, origin and any bodies are kept; "
    "re-import or remove it"
)
"""The one warning a save gives for an unavailable source it wrote back as it was read (T-156 A2, fix 2)."""
NOT_AVAILABLE_WARNING = "'{name}' is not available: {reason}"
REASON_LIMIT = 300  # a reason given on open is at most this many characters (re-review item 2)
OTHER_TERRAIN_REASON = (
    "the service now gives other heights than the ones this project was made with; re-import it to use them, "
    "then build the corridors again"
)
"""The reason of a terrain whose files the cache no longer holds and the service now publishes differently
(T-302): it opens unavailable, since the project's volumes were not computed on it."""
READER_DIFFERS_WARNING = (
    "'{name}': this version of the program reads {count} of its objects differently from the version that "
    "imported it. Its files are the same, but volumes and heights can differ from earlier results: compare "
    "them before you save, since a save keeps the new reading"
)
SERVICE_DIFFERS_WARNING = (
    "'{name}': the service now gives {count} of its objects differently from when it was imported. The "
    "project shows the new data, and a save keeps it"
)
"""Warnings a session raises on open (A2 decision 6). They are never saved, so each open raises them again."""
CHANGED_ON_OPEN_WARNING = (
    "'{name}' was read differently by this version: {added} added, {changed} changed, {removed} removed. "
    "See its changes in the Layers panel."
)
"""The warning an open raises for a context file it read differently (T-156). Never saved, like the others."""
UNKNOWN_OVERRIDE_WARNING = (
    "a context override of object '{object_id}' names no object of '{name}' and is dropped"
)


async def mark_dirty(session: Session, method: str) -> str | None:
    """Called after a successful mutating method: the project now differs from its file. A command is recorded
    by its own path, and counts its revision there. Any other change (an import, until T-166 B2) is recorded
    as an untracked change, which writes the working copy in full on a worker thread (T-166 B1). Returns None,
    or the one sentence the reply carries when that write failed."""
    project = session.project
    if method in UNMARKED_METHODS or commands.is_command(method) or project is None:
        return None
    return await record_untracked_change(session, project, method)


async def record_untracked_change(session: Session, project: ProjectState, method: str) -> str | None:
    """Record a change the commands did not make. It never raises: a failed write leaves the counters where
    they were (no gap), flags the working copy stale, and returns one scrubbed sentence for the reply (T-166
    B1, item A1). The next write rewrites the copy from memory, so the change is not lost."""
    if project.working is None:
        return None
    try:
        plan = commands.untracked_plan(project, method, _snapshot)
        await _offload(session, commands.write_untracked, project.working, plan)
    except Exception as exc:
        commands.mark_stale(session, project)
        reason = _scrubbed(project, exc)
        log.error("could not record '%s' in the working copy: %s", method, type(exc).__name__)
        return f"could not record '{commands.UNTRACKED_LABELS.get(method, method)}': {reason}"
    commands.finish_untracked(session, project, plan)
    return None


async def _record_command(
    session: Session,
    project: ProjectState,
    method: str,
    params: dict[str, Any] | None,
    label: str,
    keys: Iterable[recorder.RowKey],
) -> None:
    """Records the change a coroutine command made in memory (an import, a source removal) as one undoable
    history entry, keyed by the row groups it touched (T-166 B2): the commit runs on a worker thread, and a
    failure restores memory from the working copy and raises, so the reply is an error and the history does
    not move."""
    _require_working(project)

    async def offload(fn: Callable[..., Any], *args: Any) -> Any:
        return await _offload(session, fn, *args)

    await commands.record_async(
        session,
        project,
        name=method,
        params=_journal_params(params),
        label=label,
        keys=keys,
        snapshot=_snapshot,
        offload=offload,
    )


_UNJOURNALLED_PARAMS = frozenset({"path", "paths", "stops_path", "query", "job_id"})
"""The parameters of an import the journal does not keep: the user's local paths and a provider's query, whose
endpoint can carry a key. The saved file holds the journal, and neither may reach it (T-156 A2). Nor does it
keep the client's `job_id`, which names the request, not the change (T-163)."""


def _journal_params(params: dict[str, Any] | None) -> dict[str, Any]:
    """The parameters of an import or a removal as the journal keeps them: what was asked, without where from.
    Undo and redo never read them (no command code runs)."""
    return {key: value for key, value in (params or {}).items() if key not in _UNJOURNALLED_PARAMS}


def _source_keys(source_id: str, entry: SourceEntry | None) -> set[recorder.RowKey]:
    """The row groups of one source: its header, its objects, its files, and the rows of its overrides."""
    keys: set[recorder.RowKey] = {
        (recorder.SOURCE, source_id),
        (recorder.SOURCE_OBJECTS, source_id),
        (recorder.SOURCE_FILES, source_id),
    }
    if entry is not None:
        keys |= {(recorder.ENTITY, object_id) for object_id in entry.overrides}
    return keys


SOURCE_GROUPS = (recorder.SOURCE, recorder.SOURCE_OBJECTS, recorder.SOURCE_FILES)
"""The row groups of one source: its header, its object rows and its file rows (T-166 B2)."""
_PLACE_KEY: recorder.RowKey = (recorder.PROJECT, recorder.PROJECT_KEY)
"""The project row's coordinate system and base point: an import that sets them changes this group."""


async def _history_step(session: Session, project: ProjectState, direction: str) -> HistoryStepResult:
    """Undo or redo the entry at the cursor (ADR 0013 §4, T-166 B2). The transaction and the reads of the
    touched groups run on a worker thread, a source's reader included; memory is changed on the loop only
    after the transaction has committed, so a step that fails leaves memory, the cursor and the working copy
    as they were. An untracked entry (a change no command made, such as an import of an earlier version) stops
    the journal."""
    working = _require_working(project)
    cursor = project.history_cursor
    if direction == "undo":
        if cursor == 0:
            raise ProtocolError(ErrorCode.BAD_PARAMS, "there is nothing to undo")
        target, side, new_cursor = cursor, "before", cursor - 1
    else:
        if not commands.has_entry(project, cursor + 1):
            raise ProtocolError(ErrorCode.BAD_PARAMS, "there is nothing to redo")
        target, side, new_cursor = cursor + 1, "after", cursor + 1
    entry = commands.entry_at(project, target)
    if entry.untracked:
        verb = "undone" if direction == "undo" else "redone"
        raise ProtocolError(
            ErrorCode.BAD_PARAMS,
            f"'{entry.label}' cannot be {verb}: it was not made by a command, "
            "and undoing it is not supported yet",
        )
    changes = recorder.decode(entry.change_set)
    revision = project.revision + 1
    try:
        cursor_revision = await _offload(session, commands.revision_at, working, new_cursor)
        install = await _offload(
            session, steps.step_blocking, working, changes, side, steps.view_of(project), new_cursor, revision
        )
    except ProtocolError:
        raise
    except Exception as exc:
        raise ProtocolError(
            ErrorCode.INTERNAL, f"could not step the history: {_scrubbed(project, exc)}"
        ) from exc
    steps.apply_install(project, install)
    project.revision = revision
    project.history_cursor = new_cursor
    project.cursor_revision = cursor_revision
    commands.mark_position(project)
    session.pending_change = commands.describe(revision, changes)
    return HistoryStepResult(revision=revision, cursor=new_cursor)


HISTORY_BLOCKED_KEY = "history.blocked"
"""The message key of a refused `history.goto` (T-182); its args are the blocking entry's `label` and
`seq`."""


async def _history_goto(session: Session, project: ProjectState, target: int) -> HistoryStepResult:
    """Undo or redo until the cursor is `target` (T-182), each step by the rules of `_history_step`, in one
    transaction of the working copy: the steps' images are written in order, the groups they touched are
    read once, and memory takes them only after the commit, so a failure leaves memory, the counters and the
    working copy as they were. An untracked entry in the way refuses the whole jump before anything is
    written. A jump to the cursor changes nothing: no revision and no `document.changed`."""
    working = _require_working(project)
    cursor = project.history_cursor
    if target == cursor:
        return HistoryStepResult(revision=project.revision, cursor=cursor)
    if target < 0 or (target > cursor and not commands.has_entry(project, target)):
        raise ProtocolError(ErrorCode.BAD_PARAMS, f"the history has no entry {target}")
    undoing = target < cursor
    entries = commands.entries_between(project, min(target, cursor), max(target, cursor))
    if undoing:
        entries = tuple(reversed(entries))
    for entry in entries:
        if entry.untracked:
            step, fields = history_steps.step_of(entry.command, entry.label)
            raise ProtocolError(
                ErrorCode.HISTORY_BLOCKED,
                f"'{entry.label}' cannot be stepped over: it was not made by a command, "
                "so the history stops there",
                key=HISTORY_BLOCKED_KEY,
                args={**fields, "label": entry.label, "seq": entry.seq, "keyed": step},
            )
    side = "before" if undoing else "after"
    walk = tuple((recorder.decode(entry.change_set), side) for entry in entries)
    revision = project.revision + 1
    try:
        cursor_revision = await _offload(session, commands.revision_at, working, target)
        install = await _offload(
            session, steps.goto_blocking, working, walk, steps.view_of(project), target, revision
        )
    except ProtocolError:
        raise
    except Exception as exc:
        raise ProtocolError(
            ErrorCode.INTERNAL, f"could not step the history: {_scrubbed(project, exc)}"
        ) from exc
    steps.apply_install(project, install)
    project.revision = revision
    project.history_cursor = target
    project.cursor_revision = cursor_revision
    commands.mark_position(project)
    session.pending_change = commands.describe(revision, _net_changes(walk))
    return HistoryStepResult(revision=revision, cursor=target)


def _net_changes(walk: Iterable[tuple[tuple[recorder.Change, ...], str]]) -> tuple[recorder.Change, ...]:
    """The steps of a jump as one change per row group: the images the group held before the first step that
    touched it, and after the last (T-182), so `document.changed` names the union, once."""
    net: dict[recorder.RowKey, tuple[tuple, tuple]] = {}
    for changes, side in walk:
        for change in changes:
            held, now = (change.after, change.before) if side == "before" else (change.before, change.after)
            net[change.key] = (net[change.key][0] if change.key in net else held, now)
    return tuple(recorder.Change(key, before, after) for key, (before, after) in net.items())


def _scrubbed(project: ProjectState, exc: BaseException) -> str:
    """The reason of a failed write, without the working copy's path (review decision 9)."""
    text = str(exc) or type(exc).__name__
    return project.store.scrub(text)[:REASON_LIMIT] if project.store is not None else text[:REASON_LIMIT]


async def settle_working(session: Session, project: ProjectState) -> None:
    """Before a write, command, undo, redo or save: a stale working copy is written in full from memory, so it
    holds what the session shows (T-166 B1, item A1). A failure raises, and the copy stays stale. The note
    for a recovery copy is written again if it is not there (T-326)."""
    renew_note(project)
    if not project.working_copy_stale or project.working is None:
        return
    try:
        await _offload(session, commands.flush_working, project.working, _snapshot(project))
    except Exception as exc:
        raise ProtocolError(
            ErrorCode.INTERNAL, f"could not write the working copy: {_scrubbed(project, exc)}"
        ) from exc
    project.working_copy_stale = False


def content_snapshot(session: Session) -> tuple | None:
    """The project's contents as the objects that hold them.
    A change replaces an object, so comparing the objects with `is` finds it.
    `source.update` and `alignment.update` are the exception (T-157): they change an entry in place, so the
    snapshot cannot see them. Both check every field before the first assignment, so a refused call changes
    nothing and needs no dirty check after it. See `mark_dirty_after_failure`.
    The last item is the document's revision, which a committed command raises.

    Its one user is `mark_dirty_after_failure`. A failed command is judged by the revision alone; the
    contents are compared for a mutating method that is neither a command nor in `UNMARKED_METHODS`. The
    issue notes are document changes (ADR 0021 §3) kept in a dict that `checks.note` changes in place, so the
    snapshot holds a copy of it (T-200). The rules setting (`project.rules`) is left out: a rule pack's text
    is a definition, held above by its hash, and the setting that names the active packs is replaced only by
    the commands `rules.import` and `rules.set_active`, whose change the revision shows."""
    project = session.project
    if project is None:
        return None
    return (
        dict(project.alignments),
        dict(project.runs),
        dict(project.trainsets),
        dict(project.design),
        dict(project.definitions),
        dict(project.issue_notes),
        dict(project.review_topics),
        project.stops,
        dict(project.sources),
        project.crs,
        project.base_point,
        project.revision,
    )


async def mark_dirty_after_failure(
    session: Session, method: str, before: tuple | None, recorded: bool
) -> bool:
    """A mutating method that failed marks the project dirty only if its contents changed before it failed.
    Returns whether the project changed, so the failure path can raise the session's revision (F70).

    `recorded` says the success path already handled the change (its entry, or its failed write), so it is
    never recorded twice. A command is never recorded here: `_commit` rolls its transaction back and loads the
    file's rows into memory when it fails, so memory matches the file (T-166 B1, item A2). A command whose
    entry committed before its request failed (a recorded import whose handler raised afterwards) did change
    the project, so it counts (T-166 B2)."""
    if recorded:
        return True
    project = session.project
    if before is None or project is None:
        return False
    if commands.is_command(method) and before[-1] != project.revision:
        return True
    if method in UNMARKED_METHODS or commands.is_command(method):
        return False
    after = content_snapshot(session) or ()
    for old, new in zip(before[:-1], after[:-1], strict=True):
        if isinstance(old, dict):
            if old.keys() != new.keys() or any(old[key] is not new[key] for key in old):
                await record_untracked_change(session, project, method)
                return True
        elif old is not new:
            await record_untracked_change(session, project, method)
            return True
    return False


def project_state_key(session: Session) -> tuple | None:
    """What the `project.state` event reports: it changes when the project is replaced, renamed, moved or
    dirtied, and when a completed request raises the session's revision (F70) or its epoch (F72), so each
    completed change is announced."""
    project = session.project
    if project is None:
        return None
    return (session.revision, session.epoch, project.project_id, project.name, project.path, project.dirty)


def project_state_event(
    project: ProjectState, *, session_revision: int, epoch: int, by_you: bool
) -> ProjectStateEvent:
    return ProjectStateEvent(
        project_id=project.project_id,
        name=project.name,
        path=project.path,
        dirty=project.dirty,
        session_revision=session_revision,
        epoch=epoch,
        by_you=by_you,
    )


def _project_file_path(raw: str, *, suffix_rule: bool = True) -> Path:
    """A save target: absolute and outside the repository (`_checked_output_path`), in a folder that exists
    and is not itself the file.
    `suffix_rule` asks for the `.coypub` name too; a save to the stored path does not, but every other check
    applies to it."""
    path = _checked_output_path(raw)
    if suffix_rule and path.suffix.lower() != coypub.SUFFIX:
        raise ProtocolError(
            ErrorCode.BAD_PARAMS, f"the project file must end in {coypub.SUFFIX}, got '{path.name}'"
        )
    if path.is_dir():
        raise ProtocolError(ErrorCode.BAD_PARAMS, f"'{path}' is a folder; give a file name")
    if not path.parent.is_dir():
        raise ProtocolError(ErrorCode.BAD_PARAMS, f"no such folder: {path.parent}")
    return path


def _document_of(project: ProjectState, name: str) -> coypub.ProjectDocument:
    """A snapshot of the project for the writer, taken on the event loop: the domain values are frozen, so
    copying the dicts is enough."""
    return coypub.ProjectDocument(
        project_id=project.project_id,
        name=name,
        created_at=project.created_at,
        saved_at=project.saved_at,
        crs=project.crs,
        base_point=project.base_point,
        alignments={
            alignment_id: coypub.StoredAlignment(
                entry.alignment,
                entry.warnings,
                entry.profile_idealised,
                entry.ifc_global_id,
                entry.chainage_breaks,
            )
            for alignment_id, entry in project.alignments.items()
        },
        runs={
            run_id: coypub.StoredRun(
                entry.run, entry.source, entry.alignment_id, entry.trainset_id, entry.attached_key
            )
            for run_id, entry in project.runs.items()
        },
        trainsets=dict(project.trainsets),
        stops=project.stops,
        sources={
            source_id: coypub.StoredSource(
                entry.dataset,
                _saved_warnings(entry),
                entry.resolution_m,
                entry.files,
                entry.shown,
                entry.changes,
                # a time the reader would refuse is saved as null (fix round 4)
                entry.fetched_at,  # the writer keeps only a time the reader accepts, else null (round 5)
                as_read=not entry.available,  # an unavailable source is saved as it was read (fix round 2)
                reading=entry.reading,
                info=entry.info,  # T-312
            )
            for source_id, entry in project.sources.items()
        },
        overrides={
            object_id: override
            for entry in project.sources.values()
            for object_id, override in entry.overrides.items()
        },
        variants=project.variants,
        revision=project.revision,
        history_cursor=project.history_cursor,
        rules=project.rules,
        issue_notes=dict(project.issue_notes),
        design=dict(project.design),
        stages=project.stages,
        wbs=project.wbs,
        settings=dict(project.settings),
        definitions=dict(project.definitions),
        engine_sources=project.engine_sources.stored(),
        ifc_map=dict(project.ifc_map),
        review_topics=dict(project.review_topics),
        review_snapshots=dict(project.review_snapshots),
    )


def _saved_warnings(entry: SourceEntry) -> tuple[str, ...]:
    """The warnings a file keeps: those of the source's import.
    What this session raised on open is not saved (A2 decision 6)."""
    if not entry.raised_on_open:
        return entry.warnings
    return entry.warnings[: len(entry.warnings) - len(entry.raised_on_open)]


def _regenerated(warning: str, name: str) -> bool:
    """A warning an open raises again, so a file from an earlier version does not keep it."""
    return (
        warning == SOURCE_UNAVAILABLE_WARNING.format(name=name)
        or warning.startswith(f"'{name}' is not available: ")
        or warning.startswith(f"'{name}' opened from the cache")
        or warning.startswith(f"'{name}' was saved before its data was kept")
        or warning.startswith(f"'{name}': the reader now reads ")  # before T-302
        or warning.startswith(f"'{name}': this version of the program reads ")
        or warning.startswith(f"'{name}': the service now gives ")
        or warning.startswith(f"'{name}' was read differently by this version: ")
        or warning.startswith(f"'{name}' was read again: ")
    )


def _failure_reason(exc: BaseException, store: ProjectStore) -> str:
    """Why a source is not available, as a plain sentence.

    An OS error's text can name a folder, so its errno text stands in for it.
    Every working copy's path in the text is replaced by the name its file was imported with, so no folder of
    the user's machine reaches a warning (review decision 9)."""
    text = exc.strerror if isinstance(exc, OSError) and exc.strerror else str(exc) or type(exc).__name__
    printable = "".join(character for character in text if character.isprintable())
    return store.scrub(printable)[:REASON_LIMIT]  # a reason is bounded, so crafted text cannot fill a warning


def _unavailable(stored: coypub.StoredSource, kept: tuple[str, ...], notice: str, reason: str) -> SourceEntry:
    """A source that opens without its payloads. It is kept on the next save, and left out of the stacks.
    `reason` is the plain-words reason the summary shows (T-156 A2)."""
    return SourceEntry(
        dataset=stored.dataset,
        payloads={},
        warnings=(*kept, notice),
        coverage=None,
        resolution_m=stored.resolution_m,
        available=False,
        files=stored.files,
        raised_on_open=(notice,),
        shown=stored.shown,
        fetched_at=stored.fetched_at,
        unavailable_reason=reason,
        reading=None if stored.reading is None else stored.reading.bare(),  # kept with its products
        info=stored.info,
    )


def _is_snapshot(provider_id: str) -> bool:
    """Whether a provider's source embeds its bodies (T-156 A2). A provider id no registered provider holds is
    not a snapshot: its source opens unavailable with the reason that it is unknown (fix round 2)."""
    try:
        return is_snapshot(find_provider(provider_id))
    except ValueError:
        return False


def _reopen_source(
    stored: coypub.StoredSource,
    alignments: dict[str, Alignment],
    crs: ProjectCRS | None,
    store: ProjectStore,
    memo: dict[str, StoredFile],
    token: CancelToken | None = None,
) -> tuple[SourceEntry, ImportOutcome | None]:
    """Blocking: one source of an opened file.

    A source that embeds its data and whose stored reading matches (T-181) takes its payloads from its
    stored products, with no parse. Otherwise the reader runs again on the extracted copies (or the provider
    re-runs from its query), with the recorded settings, clip and licence, and a source that embeds its data
    says why it was read again.
    It reconciles on the recorded objects, so their GUIDs stay.
    A failure leaves the source unavailable with its record, and the file still opens. `token` is checked
    before the source, between its products and between its files; a cancel raises `Cancelled`."""
    if token is not None:
        token.check()  # between sources: an open stays cancellable (T-181)
    dataset = stored.dataset
    name = quoted(dataset.name)  # a name read from the file is shown at most 80 characters (re-review item 5)
    kept = tuple(w for w in stored.warnings if not _regenerated(w, name))
    origin = dataset.origin
    if isinstance(origin, ProviderOrigin) and not provider_known(origin.provider_id):
        # a project from a newer build: its source is kept, unavailable, and is not read as a snapshot (fix 2)
        if _PROVIDER_ID_FORM.fullmatch(origin.provider_id):
            reason = UNKNOWN_PROVIDER_REASON.format(provider=origin.provider_id)
        else:  # an id the file wrote in another form is not shown
            reason = UNKNOWN_PROVIDER_ANY_REASON
        return _unavailable(
            stored, kept, NOT_AVAILABLE_WARNING.format(name=name, reason=reason), reason
        ), None
    snapshot = isinstance(origin, ProviderOrigin) and _is_snapshot(origin.provider_id)
    if isinstance(origin, FileOrigin) and not stored.files:
        return _unavailable(stored, kept, SOURCE_UNAVAILABLE_WARNING.format(name=name), _NO_FILES), None
    if snapshot and not stored.files and not origin.sha256:
        return _unavailable(stored, kept, SOURCE_UNAVAILABLE_WARNING.format(name=name), _NO_FILES), None
    if stored.linked:  # T-312: its products are in this computer's cache, never read from a file here
        stored = reference_files.with_cached_products(stored)
    if stored.damage is not None:  # a body that does not match its digest: only this source is unavailable
        notice = NOT_AVAILABLE_WARNING.format(name=name, reason=stored.damage)
        return _unavailable(stored, kept, notice, stored.damage), None
    if snapshot and dataset.format_id != provider_reader(origin.provider_id):
        # the reader is the provider's, never the one the file names (T-156 A2, fix round 2)
        notice = NOT_AVAILABLE_WARNING.format(name=name, reason=FORMAT_MISMATCH_REASON)
        return _unavailable(stored, kept, notice, FORMAT_MISMATCH_REASON), None
    legacy = snapshot and not stored.files  # saved before its bodies were kept: read from the cache, once
    bodies = stored.files
    fetched_at = stored.fetched_at
    if legacy:
        try:
            found = _cached_bodies(origin, store, memo)
        except _CachedTooLarge:  # nothing was copied: the distinct bodies are over the source cap
            notice = NOT_AVAILABLE_WARNING.format(name=name, reason=CACHED_TOO_LARGE_REASON)
            return _unavailable(stored, kept, notice, CACHED_TOO_LARGE_REASON), None
        if found is None:
            notice = NOT_AVAILABLE_WARNING.format(name=name, reason=LEGACY_REASON)
            return _unavailable(stored, kept, notice, LEGACY_REASON), None
        bodies, fetched_at = found
    again: str | None = None  # why a source that embeds its data is read again (T-181)
    if crs is not None and (isinstance(origin, FileOrigin) or (snapshot and not legacy)):
        loaded, again = _from_reading(stored, kept, bodies, alignments, crs, snapshot, token)
        if loaded is not None:
            return loaded
        if stored.linked:  # T-312: a cache without its reading is no news, and only a checked file is read
            again = None
            if any(file.path is None for file in stored.files):
                notice = NOT_AVAILABLE_WARNING.format(name=name, reason=NOT_READ_REASON)
                return _unavailable(stored, kept, notice, NOT_READ_REASON), None
    try:
        if crs is None:
            raise CrsRequired("the project has no coordinate reference system")
        if isinstance(origin, FileOrigin):
            staged = staged_from_files(stored.files)
            outcome = run_import(
                list(staged.read_paths),
                dataset.kind,
                dataset.settings,
                crs,
                alignments,
                format_id=dataset.format_id,
                previous=dataset,
                licence=dataset.licence,
                attribution=dataset.attribution,
                store=store,
                staged=staged,
                token=token,
            )
            origin_record = FileOrigin(paths=tuple(staged.names), sha256=tuple(staged.digests))
        elif snapshot:  # the bodies are read, never fetched (T-156 A2)
            staged = staged_from_files(bodies)
            outcome = run_snapshot_import(
                origin.provider_id,
                json.loads(origin.query),
                dataset.kind,
                dataset.settings,
                crs,
                alignments,
                staged=staged,
                format_id=dataset.format_id,
                previous=dataset,
                store=store,
                fetched_at=fetched_at,
                token=token,
            )
            origin_record = outcome.dataset.origin
        else:  # the files the import read, from the cache, else what the service gives now (T-302)
            outcome = run_provider_import(
                origin.provider_id,
                json.loads(origin.query),
                dataset.kind,
                dataset.settings,
                crs,
                alignments,
                format_id=dataset.format_id,
                previous=dataset,
                offline_sha256=origin.sha256,
            )
            origin_record = outcome.dataset.origin
        # The recorded name, attribution and licence are kept exactly, empty text included (review 1): the
        # runner would turn an empty licence into the reader's hint or "unknown".
        reread = replace(
            outcome.dataset,
            origin=origin_record,
            imported_at=dataset.imported_at,
            tool_version=dataset.tool_version,
            name=dataset.name,
            attribution=dataset.attribution,
            licence=dataset.licence,
        )
        changed = len(outcome.reconciliation.added) + len(outcome.reconciliation.changed)
        changed += len(outcome.reconciliation.removed)
        other_data = isinstance(origin, ProviderOrigin) and origin_record.sha256 != origin.sha256
        if changed and other_data and dataset.kind == SourceKind.TERRAIN:
            notice = NOT_AVAILABLE_WARNING.format(name=name, reason=OTHER_TERRAIN_REASON)
            return _unavailable(stored, kept, notice, OTHER_TERRAIN_REASON), None
        raised = list(outcome.warnings)
        not_kept = NOT_KEPT_WARNING.format(name=name, reason="")  # that warning already says it is read again
        if again is not None and not any(w.startswith(not_kept) for w in (*kept, *raised)):
            raised.append(READ_AGAIN_WARNING.format(name=name, reason=again))
        if legacy:
            raised.append(LEGACY_WARNING.format(name=name))
        context_file = isinstance(origin, FileOrigin) and dataset.kind in CONTEXT_OBJECT_KINDS
        if changed and not context_file:  # a context file's change is settled by `_settle_open` (T-156)
            text = SERVICE_DIFFERS_WARNING if other_data else READER_DIFFERS_WARNING
            raised.append(text.format(name=name, count=changed))
        raised_now = tuple(w for w in dict.fromkeys(raised) if w not in kept)
        coverage = clip_polygon(reread.settings.clip, alignments)
    except Cancelled:  # a cancel or the open's deadline ends the open, not this source (T-181)
        raise
    except Exception as exc:  # the file still opens: this source is kept, unavailable, with its reason
        reason = _failure_reason(exc, store)
        notice = NOT_AVAILABLE_WARNING.format(name=name, reason=reason)
        return _unavailable(stored, kept, notice, reason), None
    if coverage is not None:
        import shapely

        shapely.prepare(coverage)  # on the worker thread's result, before any other thread sees it
    entry = SourceEntry(
        dataset=reread,
        payloads=outcome.payloads,
        warnings=(*kept, *raised_now),
        coverage=coverage,
        resolution_m=stored.resolution_m if stored.resolution_m is not None else outcome.resolution_m,
        available=True,
        files=bodies,
        raised_on_open=raised_now,
        shown=stored.shown,
        fetched_at=outcome.fetched_at,  # a snapshot's run returns the time it was given, so this is the same
        legacy=legacy,
        reading=outcome.reading,
        info=stored.info,
    )
    return entry, outcome


def _from_reading(
    stored: coypub.StoredSource,
    kept: tuple[str, ...],
    bodies: tuple[StoredFile, ...],
    alignments: dict[str, Alignment],
    crs: ProjectCRS,
    snapshot: bool,
    token: CancelToken | None,
) -> tuple[tuple[SourceEntry, ImportOutcome] | None, str | None]:
    """Blocking: a source of an opened file from its stored reading (T-181, F90), with no parse: its entry
    and an outcome that reads nothing differently, as a re-read that changed nothing would give. Or None and
    the reason the source is read again, None when it never kept a reading. A product that fails a check, or
    a loader that fails, is the damaged reason: the open goes on and reads the source."""
    dataset = stored.dataset
    try:
        payloads, reason = stored_payloads(stored.reading, dataset, bodies, crs, alignments, token=token)
        if payloads is None:
            return None, reason
        coverage = clip_polygon(dataset.settings.clip, alignments)
    except Cancelled:
        raise
    except Exception:  # never the open's failure: the source is read again
        return None, READING_DAMAGED
    if coverage is not None:
        import shapely

        shapely.prepare(coverage)
    resolution = stored.resolution_m
    terrain = [p for p in payloads.values() if isinstance(p, (TerrainPoints, TerrainGrid, TerrainTin))]
    if resolution is None and dataset.kind == SourceKind.TERRAIN and terrain:
        resolution = source_resolution_m(terrain)  # as the parse gives it
    origin = dataset.origin
    cache_files = snapshot_cache_files(origin.provider_id, origin.sha256) if snapshot else ()
    keys = tuple(record.key for record in dataset.objects)
    outcome = ImportOutcome(
        dataset,
        payloads,
        Reconciliation((), (), keys, (), dataset.objects),
        (),
        resolution,
        cache_files=cache_files,
        files=bodies,
        fetched_at=stored.fetched_at,
    )
    entry = SourceEntry(
        dataset=dataset,
        payloads=payloads,
        warnings=kept,
        coverage=coverage,
        resolution_m=resolution,
        available=True,
        files=bodies,
        shown=stored.shown,
        fetched_at=stored.fetched_at,
        reading=None if stored.reading is None else stored.reading.bare(),  # the working copy holds them
        from_products=True,
        info=stored.info,
    )
    return (entry, outcome), None


steps.configure(_reopen_source)  # a step that brings a source back rebuilds it as an open does (T-166 B2)


class _CachedTooLarge(Exception):
    """The distinct cached bodies of a legacy snapshot are larger than a source may hold."""


def _cached_bodies(
    origin: ProviderOrigin, store: ProjectStore, memo: dict[str, StoredFile]
) -> tuple[tuple[StoredFile, ...], str | None] | None:
    """The bodies of a snapshot saved before its bodies were kept (T-156 A2, fix rounds 2 and 3), read from
    the cache by digest, and the newest fetch time of the cached responses (None when none is recorded).

    The distinct bodies' sizes are summed from the cache index first: over `MAX_SOURCE_BYTES`, nothing is
    copied and `_CachedTooLarge` is raised. Each distinct digest is verified and copied once per open, through
    `memo` (shared by every source of the open); a repeated digest takes the copy already made, under its own
    row name. None when the cache does not hold them all, or a copy is not the body it was read as. No request
    is made."""
    cache = provider_cache.ProviderCache(provider_cache.provider_cache_dir(origin.provider_id))
    entries = cache.by_sha256(origin.sha256)
    if entries is None:
        return None
    # the listed bodies, repeats included, as the writer counts the rows it saves (fix round 4)
    if sum(entry.size for entry in entries) > project_store.MAX_SOURCE_BYTES:
        raise _CachedTooLarge()
    files: list[StoredFile] = []
    for index, (digest, entry) in enumerate(zip(origin.sha256, entries, strict=True)):
        name = coypub.body_name(index, Path(entry.file).suffix.lower())
        placed = memo.get(digest)
        if placed is None:
            if not cache.verify(entry.file):
                return None
            # the cached body is written into the working copy's bodies by the next write (write_body)
            placed = StoredFile(name, digest, entry.size, None, cache.path(entry.file))
            memo[digest] = placed
        files.append(replace(placed, name=name))
    newest = max(
        (entry.fetched_at for entry in entries if provider_cache.fetched_at_ok(entry.fetched_at)),
        default=None,
    )
    return tuple(files), newest


def _reads_differently(stored: coypub.StoredSource, outcome: ImportOutcome | None) -> bool:
    """Whether a context file's re-read found a change (T-156). Terrain, imagery and every provider keep the
    behaviour of T-145, so they are not in this set."""
    if outcome is None or not isinstance(stored.dataset.origin, FileOrigin):
        return False
    if stored.dataset.kind not in CONTEXT_OBJECT_KINDS:
        return False
    recon = outcome.reconciliation
    return bool(recon.added or recon.changed or recon.removed)


def _height_at(stack: TerrainStack | None, base: BasePoint) -> HeightAt:
    """The draped height at each point of two arrays: the bare ground under it, or the base height where no
    terrain covers it, as `drape_tile` gives it (T-156)."""

    def height_at(east: np.ndarray, north: np.ndarray) -> np.ndarray:
        if stack is None:
            return np.full(len(east), base.height)
        found, _source = stack.heights_and_source(east, north, bare_ground=True)
        return np.where(np.isfinite(found), found, base.height)

    return height_at


def _settle_open(
    document: coypub.ProjectDocument, entries: dict[str, SourceEntry], outcomes: dict[str, ImportOutcome]
) -> tuple[tuple[str, ...], bool]:
    """Blocking, once every source is open: what the re-reads changed and what becomes of the user's overrides
    (T-156, A1).

    A context file that was read differently gets its change report, its warning, and the project becomes
    unsaved so the user decides whether to keep the change. Its overrides on objects that are gone are dropped
    and listed in the report. An override naming an object the file never held is dropped with a warning. An
    unavailable source, and a provider source, keep their overrides on objects the file held.
    Returns the project's open warnings and whether a report changed."""
    base = document.base_point or BasePoint(0.0, 0.0, 0.0)
    reread = {
        source_id
        for source_id, outcome in outcomes.items()
        if _reads_differently(document.sources[source_id], outcome)
    }
    stack = _build_terrain(_terrain_snapshot_of(entries))[0] if reread else None
    height_at = _height_at(stack, base)
    dropped = coypub.BoundedWarnings(
        "context overrides"
    )  # bounded: a crafted file cannot flood the reply (F1)
    warnings: list[str] = [*document.override_warnings, *document.report_warnings]
    grouped: dict[str, dict[str, ObjectOverride]] = {}  # the overrides by source, grouped once (F12)
    for object_id, ov in document.overrides.items():
        grouped.setdefault(ov.source_id, {})[object_id] = ov
    changed = False
    for source_id, stored in document.sources.items():
        entry = entries[source_id]
        name = quoted(stored.dataset.name)
        known = {record.id for record in stored.dataset.objects}
        wanted = grouped.get(source_id, {})
        for object_id in wanted:
            if object_id not in known:
                dropped.add(
                    f"names no object of '{name}'",
                    UNKNOWN_OVERRIDE_WARNING.format(object_id=coypub.shown_id(object_id), name=name),
                )
        entry.changes = stored.changes
        if source_id in reread:
            report = changes_of(
                outcomes[source_id],
                stored.dataset,
                {},
                [object_id for object_id in wanted if object_id in known],
                height_at,
            )
            entry.changes = report
            text = CHANGED_ON_OPEN_WARNING.format(
                name=name,
                added=report.added_count,
                changed=report.changed_count,
                removed=report.removed_count,
            )
            entry.warnings = (*entry.warnings, text)
            entry.raised_on_open = (*entry.raised_on_open, text)
            changed = True
        current = {record.id for record in entry.dataset.objects}
        entry.overrides = {
            object_id: ov
            for object_id, ov in wanted.items()
            if object_id in known and (source_id not in reread or object_id in current)
        }
    return (*warnings, *dropped.lines()), changed


def _open_blocking(
    path: Path, store: ProjectStore, links_from: Path | None, recovered: Recovered | None = None
) -> tuple[
    coypub.ProjectDocument,
    dict[str, SourceEntry],
    tuple[ImportOutcome, ...],
    tuple[str, ...],
    bool,
    WorkingCopy,
    file_stamp.FileStamp | None,
]:
    """Blocking: copy the file into the working copy and migrate the copy (T-166 B1), read the copy (its files
    extracted into `store`), re-read each source, and settle what the re-reads changed (T-156). The result is
    the session state the file holds, built on the worker thread and put in place on the event loop. Under a
    job (T-163 Part B) the open reports its progress source by source, and a cancel is seen before and after
    each source: a source the cancel cut short would open unavailable, so the open stops instead. The job's
    token goes into each source too (T-181), so a cancel is also seen between its files and products."""
    report_progress("reading", 0)
    from coypu_io_gis import jobs as parse_jobs  # deferred: numpy costs about a second at start-up (ADR 0012)

    token = parse_jobs.current_token()
    # before the copy: a file put in its place from here on is another file at the next save (T-342)
    if recovered is not None:  # a save goes to the user's own file, not to the recovery copy at `path`
        stamp = recovered.stamp
    else:
        try:
            stamp = file_stamp.take(path)
        except OSError as exc:
            reason = exc.strerror or type(exc).__name__  # the error's own text would name the folder
            raise refusal(
                ErrorCode.BAD_PARAMS,
                keyed(plain_messages.MESSAGES, "open.cannot_open", name=path.name, reason=reason),
            ) from exc
    working = WorkingCopy.from_file(path, store.root)
    document = coypub.read_document(working.path, store, readers=INSTALLED, name=path.name)
    alignments = {alignment_id: stored.alignment for alignment_id, stored in document.alignments.items()}
    entries: dict[str, SourceEntry] = {}
    outcomes: dict[str, ImportOutcome] = {}
    memo: dict[str, StoredFile] = {}  # each cached body is verified and copied once per open (fix round 3)
    # T-312: the files of a source without a reading here are looked at for a short time, never for longer
    looker = Looker(reference_files.context_of(document.project_id, links_from), reference_files.OPEN_LIMIT_S)
    total = len(document.sources)
    for done, (source_id, stored) in enumerate(document.sources.items()):
        check_job()
        report_progress("sources", done, total)
        entry, outcome = _reopen_source(stored, alignments, document.crs, store, memo, token=token)
        if stored.linked and not entry.available:
            states = looker.look_all(stored.dataset.format_id, stored.files)
            arguments = (alignments, document.crs, store, memo, token)
            entry, outcome = reference_state.read_linked(_reopen_source, stored, states, arguments)
        check_job()
        entries[source_id] = entry
        if outcome is not None:
            outcomes[source_id] = outcome
    looker.finish()
    report_progress("sources", total, total)
    open_warnings, changed = _settle_open(document, entries, outcomes)
    check_job()
    changed = changed or any(entry.legacy for entry in entries.values())  # unsaved until its bodies are kept
    pinned = tuple(
        outcome
        for source_id, outcome in outcomes.items()
        if entries[source_id].available
        and isinstance(document.sources[source_id].dataset.origin, ProviderOrigin)
    )  # pinned on the event loop, once the project replaces the session's
    return document, entries, pinned, open_warnings, changed, working, stamp


def _memory_keys(
    document: coypub.ProjectDocument, unchanged: frozenset[str] = frozenset()
) -> list[recorder.RowKey]:
    """The row groups the document holds: every entity that is an alignment, run, trainset or override,
    the stops, and every source's header, objects and files (T-166 B2), so an open that read a source
    differently finds it. The object rows of the `unchanged` sources, which an open took from their stored
    products, are the file's own and are not compared (T-181)."""
    keys: list[recorder.RowKey] = [(recorder.ENTITY, identity) for identity in document.alignments]
    keys += [(recorder.ENTITY, identity) for identity in document.design]
    keys += [(recorder.ENTITY, identity) for identity in document.runs]
    keys += [(recorder.ENTITY, identity) for identity in document.trainsets]
    keys += [(recorder.ENTITY, identity) for identity in document.overrides]
    keys += [(recorder.ENTITY, identity) for identity in document.issue_notes]
    keys += [(recorder.ENTITY, identity) for identity in document.review_topics]
    keys += [(recorder.IFC_MAP, identity) for identity in document.ifc_map]
    keys.append((recorder.ENTITY, coypub.STOPS_ROW_ID))
    keys.append((recorder.ENTITY, coypub.RULES_ROW_ID))
    keys.append(computed_runs.ENGINE_SOURCES_KEY)
    for identity in document.sources:
        skip = recorder.SOURCE_OBJECTS if identity in unchanged else None
        keys += [(group, identity) for group in SOURCE_GROUPS if group != skip]
    return keys


def _reconcile_working(
    working: WorkingCopy,
    document: coypub.ProjectDocument,
    changed: bool,
    unchanged: frozenset[str] = frozenset(),
) -> bool:
    """Blocking: after an open, the session holds what the re-reads made of the file. When that differs from
    the working copy, or the open changed the project, the copy is written in full, so a save writes what the
    session shows (T-166 B1). Returns whether the copy was written."""
    conn = working.connect()
    try:
        if not changed and not recorder.make_changes(conn, document, _memory_keys(document, unchanged)):
            return False
        working.write_all(conn, document, coypub.now_iso())
        return True
    finally:
        conn.close()


def _opened_warnings(entries: dict[str, SourceEntry]) -> tuple[str, ...]:
    return tuple(warning for entry in entries.values() for warning in entry.raised_on_open)


def _refuse_oversize(project: ProjectState) -> None:
    """Refuse a save that holds a source too large for a project file, before anything is written (review
    decision 3). The import warned about it, so the user knows what to change. The count of sources is checked
    by the writer, which writes nothing when it is over (re-review item 3)."""
    if len(project.sources) > coypub.MAX_SOURCES:
        raise ProtocolError(
            ErrorCode.BAD_PARAMS, f"could not save: a project file holds at most {coypub.MAX_SOURCES} sources"
        )
    for entry in project.sources.values():
        limit = oversize(entry.dataset.name, entry.files)
        if limit is not None:
            raise ProtocolError(ErrorCode.BAD_PARAMS, f"could not save: {limit}")


async def handle_project_save(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    """Writes off the event loop.
    The target is checked before anything is written; the snapshot is taken on the loop; a failed write
    leaves the previous file in place (the writer removes its temporary file)."""
    project = _require_project(session)
    req = _convert(params, ProjectSaveParams)
    if req.path is None:
        if project.path is None:
            raise ProtocolError(ErrorCode.BAD_PARAMS, "the project has not been saved yet; give a path")
        target = _project_file_path(project.path, suffix_rule=False)
    else:
        target = _project_file_path(req.path)
    _refuse_oversize(project)
    working = _require_working(project)
    store = project.store
    saved = False
    new_lock: project_lock.HeldLock | None = None
    lock_warnings: tuple[str, ...] = ()
    input_checks.writable(target)
    linked = reference_saves.links_of(project)  # T-312
    own = project.path is not None and await _offload(session, _same_file, target, Path(project.path))
    guard = file_stamp.SaveGuard(target, project.file_stamp if own else None, req.overwrite)
    try:
        with contextlib.suppress(OSError):  # held by the program that writes it: the rename waits for that
            await _offload(session, guard.check)  # before the work, and again right before the rename
        new_lock, lock_warnings = await _lock_for_save(session, project, target)
        saved_at = coypub.now_iso()
        # the working copy is copied with the backup API: no re-encode and no rewrite (ADR 0014 §2, T-166 B2)
        moved = await _offload(session, _publish_working, working, guard, saved_at, store, linked)
        saved = True
    except file_stamp.FileReplaced as exc:
        raise refusal(
            ErrorCode.FILE_REPLACED,
            keyed(SERVER_MESSAGES, "project.file_replaced", name=target.name, found=exc.found),
        ) from exc
    except coypub.ProjectFileError as exc:  # the target is in use by another program
        raise ProtocolError(ErrorCode.BAD_PARAMS, str(exc)) from exc
    except (OSError, sqlite3.Error) as exc:
        reason = str(exc) if store is None else store.scrub(str(exc))  # a working copy's path is not shown
        raise ProtocolError(ErrorCode.INTERNAL, f"could not save '{target.name}': {reason}") from exc
    finally:
        if new_lock is not None and not saved:
            project_lock.release(new_lock)
    if new_lock is not None:  # the file is now this project's: its lock moves here from the old file
        release_project_lock(project)
        project.lock = new_lock
        # a read-only session that saves as another file edits that file from now on (T-166 B1)
        project.read_only = False
        project.read_only_why = ""
        project.lock_holder = None
    if moved is not None:
        reference_saves.settle(project, moved)
    project.path = str(target)
    project.name = target.stem
    project.saved_at = saved_at
    project.file_stamp = guard.written
    project.saved_revision = project.revision  # the file now holds this revision
    # clean until the position moves
    project.saved_position = (project.history_cursor, project.cursor_revision)
    project.dirty = False
    project.recovered = False
    project.links_from = None
    note_for_recovery(session, project)
    _settle_saved(project)
    info = msgspec.to_builtins(_project_info(project, session.epoch))
    # an unavailable source is named; a stale lock taken over for this save is named too
    info["warnings"] = [*info["warnings"], *lock_warnings, *_kept_as_read_warnings(project)]
    if moved is not None and moved.warnings:
        reference_saves.say(info, moved)
    return info, {}


def _same_file(target: Path, own: Path) -> bool:
    """Blocking: whether a save to `target` writes the project's own file, by whatever spelling or link."""
    if os.path.normcase(os.path.abspath(target)) == os.path.normcase(os.path.abspath(own)):
        return True
    try:
        return target.samefile(own)
    except OSError:  # one of them is not there
        return False


async def _lock_for_save(
    session: Session, project: ProjectState, target: Path
) -> tuple[project_lock.HeldLock | None, tuple[str, ...]]:
    """The lock a save to `target` must take: None when the project already holds the target's lock (ADR 0014
    §3). A target another live process edits is refused with `E_BAD_PARAMS` and nothing is written. The
    acquisition may wait on a guard file, so it runs off the event loop (T-166 B1, item 6)."""
    if project.lock is not None and project.lock.path == project_lock.lock_path(target):
        return None, ()
    acquisition = await _offload(session, _acquire_lock, target)
    if acquisition.unwritable:
        raise ProtocolError(
            ErrorCode.BAD_PARAMS, f"could not save '{target.name}': this folder cannot be written"
        )
    if acquisition.held is None:
        if acquisition.writing:
            raise ProtocolError(
                ErrorCode.BAD_PARAMS,
                f"could not save '{target.name}': its lock is being written by another process",
            )
        holder = acquisition.holder.describe() if acquisition.holder is not None else UNREADABLE_LOCK_HOLDER
        raise ProtocolError(
            ErrorCode.BAD_PARAMS, f"could not save '{target.name}': it is open for editing by {holder}"
        )
    return acquisition.held, _lock_warnings(target.name, acquisition)


def _settle_saved(project: ProjectState) -> None:
    """After a save, a legacy source's bodies are kept in the file: its open notice is no longer owed, so the
    save's reply and the session do not repeat it (T-156 A2, fix round 3)."""
    for entry in project.sources.values():
        if entry.legacy:
            notice = LEGACY_WARNING.format(name=quoted(entry.dataset.name))
            entry.raised_on_open = tuple(w for w in entry.raised_on_open if w != notice)
            entry.warnings = tuple(w for w in entry.warnings if w != notice)
            entry.legacy = False


def _kept_as_read_warnings(project: ProjectState) -> list[str]:
    """One warning per unavailable source the save wrote back as it was read (T-156 A2, fix round 2). The save
    itself succeeds: an unavailable source never fails the whole project."""
    return [
        KEPT_AS_READ_WARNING.format(name=quoted(entry.dataset.name))
        for entry in project.sources.values()
        if not entry.available
    ]


def _require_working(project: ProjectState) -> WorkingCopy:
    if project.working is None:
        raise ProtocolError(ErrorCode.INTERNAL, "the project has no working copy")
    return project.working


def _publish_working(
    working: WorkingCopy,
    guard: file_stamp.SaveGuard,
    saved_at: str,
    store: ProjectStore | None,
    linked: reference_saves.ProjectLinks | None = None,
) -> reference_saves.Moved | None:
    """Blocking: touch the project's store, then copy the working copy to its target (ADR 0014 §2). The
    copy sweeps the arrays and bodies nothing names first, so the file holds only what the rows and the
    history use. With `linked` files, `reference_saves` also leaves their bytes to the links (T-312)."""
    if store is not None:
        store.touch()
    if linked is not None:
        return reference_saves.publish(working, guard.target, saved_at, linked, guard)
    working.publish(guard.target, guard.target.stem, saved_at, guard=guard)
    return None


async def handle_project_open(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    """Reads off the event loop. The lock comes first (ADR 0014 §3): the file is read while no other process
    can save it, so an editable project holds what the file holds. The new project is built completely, in a
    new working store, and replaces the session's project only then. A refused file or a failed read deletes
    that store and releases the lock this open took, and leaves the session as it was. The replaced project's
    store and pins are released after the replacement. A job (T-163 Part B): a cancel before the replacement
    leaves the session's project as it was, and a source that misses its deadline opens unavailable."""
    _require_hello(session)
    req = _convert(params, ProjectOpenParams)
    path = Path(req.path)
    if not path.is_absolute():
        raise ProtocolError(ErrorCode.BAD_PARAMS, f"path must be absolute, got '{req.path}'")
    input_checks.input_file(path)
    plugin_report()  # allow-listed plugin readers must be registered before a source is read again
    lock = await _open_lock(session, path, read_only=req.read_only)
    return await open_file(session, path, lock, links_from=path)


@dataclass(frozen=True)
class Recovered:
    """What an open of a recovery copy knows besides the copy (T-326): the project's name, the path a save
    writes to (None when a save has to ask), the stamp of the file there that the work began from (T-342) and
    what the user is told. The file is not read for it, so a slow drive does not hold the open."""

    name: str
    path: str | None
    stamp: file_stamp.FileStamp | None = None
    warnings: tuple[str, ...] = ()


async def open_file(
    session: Session,
    path: Path,
    lock: _OpenLock,
    *,
    links_from: Path | None,
    recovered: Recovered | None = None,
) -> HandlerResult:
    """The open of `path` once its lock is known: see `handle_project_open`. Links relative to the project are
    read from the folder of `links_from`. A `recovered` project is editable and unsaved whatever the lock."""
    store = ProjectStore.create()
    try:
        document, entries, outcomes, open_warnings, changed, working, stamp = await _offload(
            session, _open_blocking, path, store, links_from, recovered
        )
    except BaseException as exc:
        reason = store.scrub(str(exc))  # a working copy's path is never shown (review decision 9)
        shown = path.name
        if recovered is not None:  # the user knows the project's name, not the copy's file
            shown = recovered.name
            reason = reason.replace(path.name, shown)
        store.discard()
        _release_failed_open(lock)
        if isinstance(exc, coypub.ProjectFileError):
            raise ProtocolError(ErrorCode.BAD_PARAMS, reason) from exc
        if isinstance(exc, (OSError, sqlite3.Error)):
            raise ProtocolError(ErrorCode.INTERNAL, f"could not read '{shown}': {reason}") from exc
        raise
    read_only = lock.held is None and recovered is None
    changed = changed or recovered is not None
    file_path, name = (str(path), path.stem) if recovered is None else (recovered.path, recovered.name)
    told = lock.warnings if recovered is None else recovered.warnings
    try:
        for entry in entries.values():
            if entry.coverage is not None:
                import shapely

                shapely.prepare(entry.coverage)
        cursor_revision = commands.revision_at(working, document.history_cursor)
        project = ProjectState(
            project_id=document.project_id,
            crs=document.crs,
            base_point=document.base_point,
            alignments={
                alignment_id: AlignmentEntry(
                    stored.alignment,
                    stored.warnings,
                    stored.profile_idealised,
                    ifc_global_id=stored.ifc_global_id,
                    chainage_breaks=stored.chainage_breaks,
                )
                for alignment_id, stored in document.alignments.items()
            },
            runs={
                run_id: RunEntry(
                    stored.run, stored.source, stored.alignment_id, stored.trainset_id, stored.attached_key
                )
                for run_id, stored in document.runs.items()
            },
            trainsets=dict(document.trainsets),
            stops=document.stops,
            sources=entries,
            path=file_path,
            name=name,
            open_warnings=(*open_warnings, *told),
            created_at=document.created_at,
            saved_at=document.saved_at,
            store=store,
            variants=document.variants,
            design=dict(document.design),
            stages=document.stages,
            ifc_map=dict(document.ifc_map),
            wbs=document.wbs,
            settings=dict(document.settings),
            definitions=dict(document.definitions),
            rules=document.rules,
            issue_notes=dict(document.issue_notes),
            review_topics=dict(document.review_topics),
            review_snapshots=dict(document.review_snapshots),
            engine_sources=EngineSources.from_stored(document.engine_sources),
            # the file's revision, and one more when the re-reads changed an editable project: it is then
            # unsaved (T-156). A read-only session writes nothing, so it keeps the file's revision and is
            # clean.
            revision=document.revision + (1 if changed and not read_only else 0),
            saved_revision=document.revision,
            history_cursor=document.history_cursor,
            # the file's history position; a re-read that changed the project leaves it unsaved (T-166 B1)
            cursor_revision=cursor_revision,
            saved_position=None if changed else (document.history_cursor, cursor_revision),
            recovered=recovered is not None,
            links_from=None if links_from is None else str(links_from),
            file_stamp=stamp,
            working=working,
            lock=lock.held,
            read_only=read_only,
            read_only_why=lock.why,
            lock_holder=lock.holder,
        )
        project.dirty = not read_only and project.saved_position != (
            project.history_cursor,
            project.cursor_revision,
        )
        if not read_only:
            loaded = frozenset(i for i, entry in project.sources.items() if entry.from_products)
            document_now = _document_of(project, project.name)
            await _offload(session, _reconcile_working, working, document_now, changed, loaded)
        check_job()  # the last point a cancel stops the open: the session's project is replaced next
        project.open_warnings = (
            *project.open_warnings,
            *await _offload(session, design_commands.outdated_warnings, project),
        )
        _replace_project(session, project, outcomes)
        note_for_recovery(session, project)
        session.pending_reference_check = True  # after the reply: the open waits for no drive (T-312)
    except BaseException:
        _release_failed_open(lock)  # the new project was not put in place, so its lock goes too
        store.discard()  # and its store goes with it
        raise
    return _replaced(session)


@dataclass(frozen=True)
class _OpenLock:
    """The lock an open of a file takes (ADR 0014 §3). `held` is set when the project is editable. `reused` is
    true when it is the session's own lock, kept by a reopen of the same file: a failed open must not release
    it. `why` is the phrase a refusal of changes gives for a read-only project, and `warnings` are the open's
    own."""

    held: project_lock.HeldLock | None
    holder: project_lock.LockHolder | None
    why: str
    warnings: tuple[str, ...]
    reused: bool = False


NO_LOCK = _OpenLock(None, None, "", ())


async def _open_lock(session: Session, path: Path, *, read_only: bool) -> _OpenLock:
    """The lock an open of `path` takes. A read-only open takes none. Reopening the file the session already
    edits keeps the lock it holds. Otherwise the lock is acquired off the event loop, since a guard may be
    waited for."""
    if read_only:
        return _OpenLock(
            None, None, "it was opened for reading", (FOR_READING_WARNING.format(name=path.name),)
        )
    if input_checks.is_read_only(path):
        return _OpenLock(
            None, None, input_checks.READ_ONLY_FILE_WHY, (READ_ONLY_FILE_WARNING.format(name=path.name),)
        )
    current = session.project
    if current is not None and current.lock is not None and current.lock.path == project_lock.lock_path(path):
        return _OpenLock(current.lock, None, "", (), reused=True)
    acquisition = await _offload(session, _acquire_lock, path)
    if acquisition.held is not None:
        return _OpenLock(acquisition.held, None, "", _lock_warnings(path.name, acquisition))
    if acquisition.unwritable:
        return _OpenLock(
            None, None, "this folder cannot be written", (UNWRITABLE_OPEN_WARNING.format(name=path.name),)
        )
    if acquisition.writing:  # its record is still being written: the holder is not known yet (T-166 B1)
        why = "its lock is being written by another process"
        return _OpenLock(None, None, why, (WRITING_OPEN_WARNING.format(name=path.name),))
    holder = acquisition.holder
    holder_text = holder.describe() if holder is not None else UNREADABLE_LOCK_HOLDER
    why = f"{holder_text} holds its lock"
    warning = READ_ONLY_OPEN_WARNING.format(
        name=path.name, holder=holder_text, lock=project_lock.lock_path(path).name
    )
    return _OpenLock(None, holder, why, (warning,))


def _release_failed_open(lock: _OpenLock) -> None:
    """A failed open releases the lock it took, but not the session's own lock of a reopen."""
    if lock.held is not None and not lock.reused:
        project_lock.release(lock.held)


def _import_alignments(
    project: ProjectState,
    raws: list[LandXmlAlignment],
    crs_override: str | None,
    profile_idealised: bool = False,
) -> tuple[list[AlignmentSummary], list[str]]:
    """Shared by `import.landxml` and `import.coypu`: resolve the CRS, convert each raw alignment, register
    it on `project` and pick the project base point from the first one imported.
    `raws` must be non-empty; callers raise `E_EMPTY` themselves so the message can name the file vs. the
    archive asset.
    The flag says whether the vertical profile is idealised (T-137) and is stored on each alignment."""
    crs = input_checks.project_crs(crs_override) if crs_override else project.crs
    if crs is None:
        epsg = raws[0].epsg
        if epsg is None:
            raise ProtocolError(ErrorCode.CRS_REQUIRED, "file carries no CRS; pass crs")
        crs = input_checks.project_crs(f"EPSG:{epsg}")
    other_crs = input_checks.other_crs_warning(raws, crs)
    if project.crs is None:
        project.crs = crs

    summaries = []
    alignment_ids = []
    kink_deg = project_settings.kink_deg(project.settings)
    for raw in raws:
        conversion = to_alignment(raw, crs, kink_deg=kink_deg)
        if other_crs is not None and not summaries:  # once a file, on its first alignment
            conversion.report.warnings.insert(0, other_crs.message)
            conversion.report.keyed[other_crs.message] = other_crs
        aln = conversion.alignment
        alignment_id = str(new_id())
        project.alignments[alignment_id] = AlignmentEntry(
            aln,
            tuple(conversion.report.warnings),
            profile_idealised,
            chainage_breaks=tuple(
                ChainageBreak(item.station, item.back, item.ahead) for item in conversion.station_equations
            ),
        )
        alignment_ids.append(alignment_id)
        if project.base_point is None:
            start_en = aln.horizontal.point(np.array([aln.station_start]))[0]
            start_h = float(aln.vertical.elevation(np.array([aln.station_start]))[0])
            project.base_point = BasePoint.rounded(float(start_en[0]), float(start_en[1]), start_h)
        summaries.append(
            AlignmentSummary(
                alignment_id=alignment_id,
                name=aln.name,
                mode=aln.mode.value,
                station_start=aln.station_start,
                station_end=aln.station_end,
                length=aln.length,
                warnings=tuple(conversion.report.warnings),
                warning_refs=_conversion_refs(conversion.report),
                profile_idealised=profile_idealised,
            )
        )
    return summaries, alignment_ids


def _conversion_refs(report: ConversionReport) -> tuple[MessageRef, ...]:
    """The keyed references of an import's warnings, parallel to them: the kink warning with its key and
    values (T-256), every other warning with its English alone. Empty when no warning is keyed, as before."""
    if not report.keyed:
        return ()
    refs = []
    for text in report.warnings:
        warning = report.keyed.get(text)
        if warning is None:
            refs.append(MessageRef(key="", message=text))
        else:
            refs.append(MessageRef(key=warning.key, args=dict(warning.message_args), message=text))
    return tuple(refs)


def _stop_dto(stop: Stop, times: StopTime | None = None) -> StopDTO:
    return StopDTO(
        station_m=stop.station_m,
        dwell_s=stop.dwell_s,
        name=stop.name,
        stop_id=stop.stop_id,
        patterns=stop.patterns,
        arrive_s=None if times is None else times.arrive_s,
        depart_s=None if times is None else times.depart_s,
    )


def _line_dto(line: CoypuLine) -> CoypuLineDTO | None:
    if not (line.number or line.name or line.category):
        return None
    return CoypuLineDTO(number=line.number, name=line.name, category=line.category)


def _stops_from_coypu(coypu_project: CoypuProject) -> tuple[Stop, ...]:
    """The archive's stops: every stop record of a format 2 archive with its pattern membership, otherwise
    the legacy `[station_km, dwell_s, name]` rows of `trainStops`.
    The legacy rows are already decoded and there is no `io/` converter for that shape (only for the
    standalone stops CSV), so it is done here; see the T-114 closing report."""
    if coypu_project.stop_records:
        return coypu_project.record_stops()
    stops = []
    for row in coypu_project.stops:
        station_km, dwell_s = float(row[0]), float(row[1])
        name = str(row[2]) if len(row) > 2 else ""
        stops.append(Stop(station_m=station_km * 1000.0, dwell_s=dwell_s, name=name))
    return tuple(stops)


def _traction_band_dto(band: TractionBand) -> TractionBandDTO:
    return TractionBandDTO(
        v_bottom_ms=band.v_bottom_ms, v_top_ms=band.v_top_ms, b0=band.b0, b1=band.b1, b2=band.b2
    )


def _vehicle_dynamics_dto(dynamics: VehicleDynamics) -> VehicleDynamicsDTO:
    return VehicleDynamicsDTO(
        mass_t=dynamics.mass_t,
        rotating_mass_factor=dynamics.rotating_mass_factor,
        max_speed_ms=dynamics.max_speed_ms,
        brake_decel_ms2=dynamics.brake_decel_ms2,
        max_tractive_force_kn=dynamics.max_tractive_force_kn,
        davis_a=dynamics.davis_a,
        davis_b=dynamics.davis_b,
        davis_c=dynamics.davis_c,
        traction_bands=tuple(_traction_band_dto(b) for b in dynamics.traction_bands),
    )


def _car_spec_dto(car: CarSpec) -> CarSpecDTO:
    return CarSpecDTO(
        name=car.name,
        length_m=car.length_m,
        width_m=car.width_m,
        height_m=car.height_m,
        floor_height_m=car.floor_height_m,
        bogie_pivot_distance_m=car.bogie_pivot_distance_m,
        bogie_wheelbase_m=car.bogie_wheelbase_m,
        wheel_diameter_m=car.wheel_diameter_m,
        mesh=car.mesh,
        color=car.color,
        look=car.look,
        cab_ends=car.cab_ends,
        pantographs=car.pantographs,
        livery=car.livery,
    )


def _vehicle_spec_dto(spec: VehicleSpec) -> VehicleSpecDTO:
    return VehicleSpecDTO(
        key=spec.key,
        name=spec.name,
        mode=spec.mode.value,
        gauge_mm=spec.gauge_mm,
        cars=tuple(_car_spec_dto(c) for c in spec.cars),
        coupling_gap_m=spec.coupling_gap_m,
        aliases=spec.aliases,
        dynamics=_vehicle_dynamics_dto(spec.dynamics) if spec.dynamics is not None else None,
        provenance=spec.provenance,
    )


def _trainset_dto(trainset: Trainset) -> TrainsetDTO:
    return TrainsetDTO(
        trainset_id=trainset.id,
        spec_key=trainset.spec_key,
        name=trainset.name,
        mode=trainset.mode.value,
        gauge_mm=trainset.gauge_mm,
        coupling_gap_m=trainset.coupling_gap_m,
        length_m=trainset.length_m,
        cars=tuple(_car_spec_dto(c) for c in trainset.cars),
    )


def _trainset_summary(trainset: Trainset) -> TrainsetSummary:
    return TrainsetSummary(
        trainset_id=trainset.id,
        spec_key=trainset.spec_key,
        name=trainset.name,
        mode=trainset.mode.value,
        car_count=len(trainset.cars),
        length_m=trainset.length_m,
    )


def _run_stale(project: ProjectState, entry: RunEntry) -> bool:
    """A run attached to a design is stale when the design has changed since the attachment (the content
    key differs), or when the design is gone. An alignment's run, or a run on no design, is not stale. The
    key is the one the session computed from the design's row, in whichever variant the design is."""
    if entry.alignment_id is None or entry.attached_key is None:
        return False
    design = project.design_entry(entry.alignment_id)
    return design is None or design.key != entry.attached_key


def _run_summary(
    run_id: str, entry: RunEntry, stale: bool = False, identity: tuple[str | None, str | None] = (None, None)
) -> RunSummary:
    """An imported run's summary; `identity` is the tier and the pattern an archive's run has (T-255)."""
    run = entry.run
    return RunSummary(
        run_id=run_id,
        name=run.name,
        alignment_id=entry.alignment_id,
        trainset_id=entry.trainset_id,
        direction=int(run.direction),
        station_start=float(run.station_m[0]),
        station_end=float(run.station_m[-1]),
        duration_s=float(run.time_s[-1]),
        sample_count=len(run.station_m),
        stop_count=len(run.stops),
        warnings=run.warnings,
        stale=stale,
        tier=identity[0],
        pattern=identity[1],
    )


_catalogue_singleton: Catalogue | None = None


def _catalogue() -> Catalogue:
    """The vehicle catalogue is process-wide and immutable; load it once, not per session."""
    global _catalogue_singleton
    if _catalogue_singleton is None:
        _catalogue_singleton = load_catalogue()
    return _catalogue_singleton


def _trainset_for_vehicle(coypu_project: CoypuProject, index: int) -> Trainset:
    """Every vehicle of an archive becomes a trainset, named as COYPU names it (T-255): the catalogue entry
    its name matches gives the consist and the look, else a plain consist of its length (`generic_spec`).
    Its rows, which the import keeps, drive the engines either way."""
    name = coypu_project.vehicle_name(index) or f"Vehicle {index + 1}"
    spec = resolve(_catalogue(), name)
    if spec is None:
        spec = generic_spec(name, _vehicle_length_m(coypu_project, index))
    return Trainset.from_spec(spec, name=name)


def _vehicle_length_m(coypu_project: CoypuProject, index: int) -> float | None:
    try:
        return float(coypu_project.vehicle_settings()[index]["trainParam"][0][3])
    except (IndexError, KeyError, TypeError, ValueError):
        return None


async def handle_import_landxml(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = _require_project(session)
    req = _convert(params, ImportLandxmlParams)
    path = Path(req.path)
    input_checks.input_file(path)
    report_progress("reading", 0)
    raws, data = await _offload(session, _read_landxml_file, path)
    if not raws:
        raise ProtocolError(ErrorCode.EMPTY, "file carries no <Alignment> elements")
    check_job()  # a cancel stops the import here, before it changes the project (T-163 Part B)
    summaries, alignment_ids = _import_alignments(project, raws, req.crs, req.profile_idealised)
    reason = None
    if any(raw.unit.converts for raw in raws):  # COYPU would read the text as metres (T-309)
        data, reason = None, kept_sources.OTHER_UNIT
    computed_runs.keep_source_text(project, alignment_ids, data, reason)
    keys = {
        _PLACE_KEY,
        computed_runs.ENGINE_SOURCES_KEY,
        *((recorder.ENTITY, alignment_id) for alignment_id in alignment_ids),
    }
    await _record_command(session, project, "import.landxml", params, "Import LandXML", keys)
    return msgspec.to_builtins(ImportLandxmlResult(tuple(summaries))), {}


async def handle_model_import(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    """`model.import` (T-192): the model is read in the killable worker, its blob checked, stored once by its
    SHA-256 and named by a `model` definition row, in one history entry. A model the project holds with the
    same credit stores nothing. A refusal, a cancel or a failed worker changes nothing."""
    project = _require_project(session)
    req = _convert(params, ModelImportParams)
    licence, attribution = model_import.credit(req.licence, req.attribution)
    path = model_import.model_path(req.path)
    working = _require_working(project)
    report_progress("reading", 0)
    data = await _offload(session, model_import.parse_in_worker, path, req)
    blob = model_import.checked(data)
    check_job()  # a cancel stops the import here, before it changes the project (T-163 Part B)
    report_progress("storing", 0, 1)
    record = model_import.manifest(blob, model_import.model_name(path), licence, attribution)
    stored = record.sha256 not in project.definitions
    if stored:
        await _offload(session, model_import.write_blob, working, blob)
        project.definitions[record.sha256] = record
        keys = {(recorder.DEFINITION, record.sha256)}
        await _record_command(session, project, "model.import", params, "Import a model", keys)
    project.placement.keep_model(blob)
    report_progress("storing", 1, 1)
    kind = model_import.format_of(path)
    return model_import.import_result(blob, record, stored, project.revision, kind), {}


def _read_landxml_file(path: Path) -> tuple[list[LandXmlAlignment], bytes]:
    """Blocking: the alignments of a LandXML file, read under the parse token of the job it runs for, so a
    cancel of the job stops the read (T-163 Part B), and the file's bytes, which `kinematics.compute` reads as
    COYPU would (T-170 B2)."""
    from coypu_io_gis import jobs as parse_jobs  # deferred: numpy costs about a second at start-up (ADR 0012)

    token = parse_jobs.default_token(path.name)
    data = path.read_bytes()
    try:
        return read_landxml(data, token=token), data
    except ParseError as error:
        raise input_checks.not_xml(path.name, data, error) from None
    except MessageError as error:  # a unit of length Builder does not know (T-309)
        raise ProtocolError(ErrorCode.BAD_PARAMS, str(error), **_keyed_fields(error)) from None


@dataclass(frozen=True)
class _CoypuEngineSources:
    """COYPU's own inputs an archive holds for `kinematics.compute` (T-170 B2): the LandXML text of its one
    alignment (None for several, or for an optimised archive, with the reason in `text_reason`), each
    vehicle's rows by its index in the archive, the settings as the engines read them, the `trainStops` rows
    in km, and the cells of its scenario matrix (T-255)."""

    text: bytes | None
    text_reason: str | None
    vehicle_rows: tuple[CoypuVehicleRows | None, ...]
    settings: dict[str, Any]
    stop_rows: tuple[tuple[Any, ...], ...] | None  # None for an optimised archive: its stops moved
    scenarios: tuple[dict[str, Any], ...] = ()
    unsaved: tuple[str, ...] = ()  # the names of the vehicles whose runs the archive did not save
    trainsets: tuple[Trainset | None, ...] = ()  # the trainset made for each vehicle, by its index


def _read_coypu_bundle(path: Path):
    """Blocking: `_read_coypu_bundle_with_sources` without the engine sources."""
    return _read_coypu_bundle_with_sources(path)[:4]


def _archive_vehicle_rows(coypu_project: CoypuProject, index: int) -> CoypuVehicleRows | None:
    try:
        return coypu_project.vehicle_rows(index)
    except ValueError:
        return None  # a vehicle the engines cannot run; the compute leaves its trainset out with a warning


def _read_coypu_bundle_with_sources(path: Path):
    """Blocking: everything `import.coypu` reads from the archive, with no project state touched.
    Returns the LandXML alignments, the stops, per vehicle of the archive its trainset and per saved run the
    run with its vehicle's index, and the archive's format version, line and warnings only: the archive's
    raw assets and karto entry are released on return.
    An archive that is not a COYPU project is a bad parameter, and so is a run that cannot be read; a vehicle
    whose runs the archive did not save has none (T-255).

    An optimised archive whose geometry passes the gates (T-129) imports COYPU's optimised alignment; its
    runs stay on the active chainage and its stops are mapped onto it.
    Otherwise the original geometry is imported and the runs are mapped back to it (T-128)."""
    try:
        coypu_project = read_coypu(path)
    except ValueError as exc:
        raise ProtocolError(ErrorCode.BAD_PARAMS, str(exc)) from exc
    xml_texts = [text for name, text in coypu_project.raw_assets.items() if name.endswith(".xml")]
    if not xml_texts:
        raise ProtocolError(ErrorCode.EMPTY, "archive carries no embedded assets/*.xml LandXML")
    from coypu_io_gis import jobs as parse_jobs  # deferred: numpy costs about a second at start-up (ADR 0012)

    raws = [
        raw
        for text in xml_texts
        for raw in read_landxml(text.encode("utf-8"), token=parse_jobs.default_token(path.name))
    ]
    if not raws:
        raise ProtocolError(ErrorCode.EMPTY, "embedded LandXML carries no <Alignment> elements")

    warnings = list(coypu_project.warnings)
    optimised = None
    geometry_warnings: list[str] = []
    if coypu_project.chainage_map is not None:
        if len(raws) > 1:
            geometry_warnings = [FALLBACK_WARNING.format(gate=GATE_SEVERAL_ALIGNMENTS)]
        else:
            optimised, geometry_warnings = optimised_alignment(coypu_project, raws[0])
    on_active = optimised is not None
    if on_active:
        raws = [optimised, *raws[1:]]
        warnings = [warning for warning in warnings if not warning.startswith(MAP_BACK_WARNING_PREFIX)]
        stop_warning = simulated_stops_warning(coypu_project)
        geometry_warnings = [*geometry_warnings, *([stop_warning] if stop_warning else [])]
    warnings.extend(geometry_warnings)

    stops = _stops_from_coypu(coypu_project)
    try:
        saved = coypu_project.kinematics_runs(stops=stops, on_active_chainage=on_active)
    except ValueError as exc:
        raise ProtocolError(ErrorCode.BAD_PARAMS, str(exc)) from exc
    count = max(coypu_project.vehicle_count, len(coypu_project.vehicle_settings()))
    vehicles = [
        _trainset_for_vehicle(coypu_project, index) if index < len(coypu_project.vehicle_settings()) else None
        for index in range(count)
    ]
    runs = [(run, run.vehicle_index) for run in saved]
    shown_stops = coypu_project.map_stops_to_active(stops) if on_active else stops
    one_text = len(xml_texts) == 1 and len(raws) == 1
    sources = _CoypuEngineSources(
        text=xml_texts[0].encode("utf-8") if one_text and not on_active else None,
        text_reason=None
        if one_text and not on_active
        else (kept_sources.OPTIMISED if on_active else kept_sources.SEVERAL_ALIGNMENTS),
        vehicle_rows=tuple(_archive_vehicle_rows(coypu_project, index) for index in range(count)),
        settings=coypu_project.engine_settings(),
        stop_rows=None if on_active else coypu_project.train_stop_rows(),
        scenarios=tuple(cell.to_json() for cell in coypu_project.scenario_cells),
        unsaved=tuple(
            coypu_project.vehicle_name(index) or f"Vehicle {index + 1}"
            for index in coypu_project.unsaved_vehicles()
        ),
        trainsets=tuple(vehicles),
    )
    return (
        raws,
        shown_stops,
        runs,
        (coypu_project.format_version, _line_dto(coypu_project.line), tuple(warnings)),
        sources,
    )


async def handle_import_coypu(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = _require_project(session)
    req = _convert(params, ImportCoypuParams)
    path = Path(req.path)
    input_checks.input_file(path)
    report_progress("reading", 0)
    raws, stops, bundle, (format_version, line, archive_warnings), sources = await _offload(
        session, _read_coypu_bundle_with_sources, path
    )
    check_job()  # a cancel stops the import here, before it changes the project (T-163 Part B)
    # the archive's files are imported part by part, and the parts are one history entry (T-166 B2)
    async with commands.group("Import COYPU project"):
        result = await _import_coypu_parts(
            session, project, params, req, raws, stops, (sources.trainsets, bundle)
        )
        alignment_summaries, run_summaries, trainset_summaries, warnings = result
        check_job()
        # the archive's own inputs for `kinematics.compute` are a part of the same entry (T-170 B2c)
        _keep_coypu_sources(project, sources, alignment_summaries, run_summaries)
        identities = project.engine_sources.run_identities
        run_summaries = [
            msgspec.structs.replace(
                summary, tier=identities[summary.run_id][0], pattern=identities[summary.run_id][1]
            )
            for summary in run_summaries
        ]
        keys = {computed_runs.ENGINE_SOURCES_KEY}
        await _record_command(session, project, "import.coypu", params, "Import COYPU project", keys)
    warnings = [*archive_warnings, *warnings]
    keyed_refs = {
        ref.message: ref for summary in alignment_summaries for ref in summary.warning_refs if ref.key
    }
    refs = [keyed_refs.get(text, MessageRef(key="", message=text)) for text in warnings]
    if sources.unsaved:
        # one keyed warning per archive names every vehicle it saved no run for (T-255)
        not_saved = keyed(SERVER_MESSAGES, "coypu.runs_not_saved", vehicles=", ".join(sources.unsaved))
        warnings.append(not_saved.message)
        refs.append(
            MessageRef(key=not_saved.key, args=dict(not_saved.message_args), message=not_saved.message)
        )
    result = ImportCoypuResult(
        alignments=tuple(alignment_summaries),
        runs=tuple(run_summaries),
        trainsets=tuple(trainset_summaries),
        stops=tuple(_stop_dto(s) for s in stops),
        format_version=format_version,
        line=line,
        warnings=tuple(warnings),
        warning_refs=tuple(refs),
    )
    return msgspec.to_builtins(result), {}


def _keep_coypu_sources(
    project: ProjectState,
    sources: _CoypuEngineSources,
    alignments: list[AlignmentSummary],
    runs: list[RunSummary],
) -> None:
    """Keeps COYPU's own inputs of a completed `import.coypu` for `kinematics.compute` (T-170 B2): the text of
    its alignment, each vehicle's rows and index in the archive by the trainset made for it, the settings, the
    stop rows in km with the stops they became, the cells of its scenario matrix by its alignment, and the
    tier and the pattern of each imported run (T-255). It runs inside the import's group, and the caller
    records the `engine_sources` row with it, so they are saved with the import and undone with it
    (T-170 B2c)."""
    kept = project.engine_sources
    alignment_ids = [summary.alignment_id for summary in alignments]
    computed_runs.keep_source_text(project, alignment_ids, sources.text, sources.text_reason)
    for index, trainset in enumerate(sources.trainsets):
        if trainset is None:
            continue
        kept.vehicle_indices[trainset.id] = index
        rows = sources.vehicle_rows[index] if index < len(sources.vehicle_rows) else None
        if rows is not None:
            kept.vehicle_rows[trainset.id] = rows
    kept.settings = sources.settings
    kept.stop_rows = sources.stop_rows
    kept.stops = project.stops
    if sources.scenarios:
        for alignment_id in alignment_ids:
            kept.scenarios[alignment_id] = sources.scenarios
    for summary in runs:
        rows = kept.vehicle_rows.get(summary.trainset_id) if summary.trainset_id else None
        kept.run_identities[summary.run_id] = computed_runs.imported_identity(rows, kept.settings)


async def _import_coypu_parts(
    session: Session,
    project: ProjectState,
    params: dict[str, Any] | None,
    req: ImportCoypuParams,
    raws: list[LandXmlAlignment],
    stops: tuple[Stop, ...],
    bundle: tuple[tuple[Trainset | None, ...], list[tuple[KinematicsRun, int]]],
) -> tuple[list[AlignmentSummary], list[RunSummary], list[TrainsetSummary], list[str]]:
    """The parts of a COYPU archive, each recorded with the groups it touched: its LandXML alignments with
    the project's place, its stops, then its trainsets, one per vehicle of the archive, and the saved runs
    attached to their vehicles' trainsets (T-255). The caller's `commands.group` makes them one entry. A
    cancel is seen between the parts (T-163 Part B): it leaves the group, which restores memory from the
    working copy and records nothing."""
    label = "Import COYPU project"
    total = 3
    report_progress("storing", 0, total)
    alignment_summaries, alignment_ids = _import_alignments(project, raws, req.crs, req.profile_idealised)
    alignment_keys = {_PLACE_KEY, *((recorder.ENTITY, alignment_id) for alignment_id in alignment_ids)}
    await _record_command(session, project, "import.coypu", params, label, alignment_keys)
    sole_alignment_id = alignment_ids[0] if len(alignment_ids) == 1 else None
    check_job()
    report_progress("storing", 1, total)

    project.stops = stops
    stops_keys = {(recorder.ENTITY, coypub.STOPS_ROW_ID)}
    await _record_command(session, project, "import.coypu", params, label, stops_keys)
    check_job()
    report_progress("storing", 2, total)

    warnings: list[str] = []
    for summary in alignment_summaries:
        warnings.extend(summary.warnings)

    run_summaries = []
    trainset_summaries = []
    trainsets: dict[str, Trainset] = {}
    runs: dict[str, RunEntry] = {}
    vehicles, saved_runs = bundle
    for trainset in vehicles:  # memory takes the part only once all of it is made
        if trainset is not None:
            trainsets[trainset.id] = trainset
            trainset_summaries.append(_trainset_summary(trainset))
    for run, vehicle_index in saved_runs:
        trainset = vehicles[vehicle_index] if vehicle_index < len(vehicles) else None
        trainset_id = None if trainset is None else trainset.id
        run_id = str(new_id())
        entry = RunEntry(run=run, source="coypu", alignment_id=sole_alignment_id, trainset_id=trainset_id)
        runs[run_id] = entry
        run_summaries.append(_run_summary(run_id, entry))
        warnings.extend(run.warnings)
    project.trainsets.update(trainsets)
    project.runs.update(runs)
    run_keys = {(recorder.ENTITY, identity) for identity in (*trainsets, *runs)}
    await _record_command(session, project, "import.coypu", params, label, run_keys)
    check_job()  # the group's entry is written next: the last point a cancel stops the import
    report_progress("storing", total, total)
    return alignment_summaries, run_summaries, trainset_summaries, warnings


def _read_kinematics(path: Path, stops_path: Path | None):
    stops: tuple[Stop, ...] = ()
    if stops_path is not None:
        stops = read_stops_csv(stops_path)
    return read_kinematics_csv(path, stops=stops)


async def handle_import_kinematics(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = _require_project(session)
    req = _convert(params, ImportKinematicsParams)
    path = Path(req.path)
    input_checks.input_file(path)
    stops_path = None
    if req.stops_path is not None:
        stops_path = Path(req.stops_path)
        if not stops_path.is_file():
            raise ProtocolError(ErrorCode.NOT_FOUND, f"no such file: {stops_path}")
    attached_key = None
    if req.alignment_id is not None:
        # an alignment or a design (T-173): a design's run is attached with the design's content key, so
        # an edit later makes the attachment stale (run.list, run.get)
        design = design_commands.active_entry(project, req.alignment_id)
        if design is None and req.alignment_id not in project.alignments:
            raise ProtocolError(ErrorCode.NOT_FOUND, f"unknown alignment_id '{req.alignment_id}'")
        if design is not None:
            attached_key = design.key
    report_progress("reading", 0)
    run = await _offload(session, _read_kinematics, path, stops_path)
    check_job()  # a cancel stops the import here, before it changes the project (T-163 Part B)
    run_id = str(new_id())
    entry = RunEntry(run=run, source="csv", alignment_id=req.alignment_id, attached_key=attached_key)
    project.runs[run_id] = entry
    keys = {(recorder.ENTITY, run_id)}
    await _record_command(session, project, "import.kinematics", params, "Import kinematics", keys)

    result = ImportKinematicsResult(
        runs=(_run_summary(run_id, entry),),
        stops=tuple(_stop_dto(s) for s in run.stops),
        warnings=run.warnings,
    )
    return msgspec.to_builtins(result), {}


def _clip_from_dto(dto: CorridorClipDTO | BBoxClipDTO | None) -> CorridorClip | BBoxClip | None:
    if dto is None:
        return None
    if isinstance(dto, BBoxClipDTO):
        return BBoxClip(dto.min_e, dto.min_n, dto.max_e, dto.max_n)
    return CorridorClip(dto.buffer_m, tuple(dto.alignment_ids), dto.station_from, dto.station_to)


def _clip_to_dto(clip: CorridorClip | BBoxClip | None) -> CorridorClipDTO | BBoxClipDTO | None:
    if clip is None:
        return None
    if isinstance(clip, BBoxClip):
        return BBoxClipDTO(clip.min_e, clip.min_n, clip.max_e, clip.max_n)
    return CorridorClipDTO(clip.buffer_m, tuple(clip.alignment_ids), clip.station_from, clip.station_to)


def _settings_from_dto(dto: ImportSettingsDTO) -> ImportSettings:
    opacity = dto.opacity
    if opacity is not None and not (math.isfinite(opacity) and 0.0 <= opacity <= 1.0):
        raise refusal(ErrorCode.BAD_PARAMS, keyed(SERVER_MESSAGES, "source.opacity_range", opacity=opacity))
    try:
        return ImportSettings(
            horizontal_crs=dto.horizontal_crs,
            vertical_crs=dto.vertical_crs,
            coordinate_order=dto.coordinate_order,
            linear_unit_m=dto.linear_unit_m,
            clip=_clip_from_dto(dto.clip),
            point_classes=None if dto.point_classes is None else tuple(dto.point_classes),
            display_resolution_m=dto.display_resolution_m,
            nodata=dto.nodata,
            surface_model=dto.surface_model,
            layers=None if dto.layers is None else tuple(dto.layers),
            height_attribute=dto.height_attribute,
            floors_attribute=dto.floors_attribute,
            near_band_m=dto.near_band_m,
            tree_spacing_m=dto.tree_spacing_m,
            drawing_unit_m=dto.drawing_unit_m,
            height_mode=dto.height_mode,
            flat_height_m=dto.flat_height_m,
            label_attribute=dto.label_attribute,
            arc_tolerance_m=dto.arc_tolerance_m,
            hidden_layers=tuple(dto.hidden_layers),
            insertion_point=None if dto.insertion_point is None else tuple(dto.insertion_point),
            insertion_rotation_deg=dto.insertion_rotation_deg,
            opacity=opacity,
            placement=dto.placement,
            up_axis=dto.up_axis,
        )
    except ValueError as exc:
        raise ProtocolError(ErrorCode.BAD_PARAMS, str(exc), **_keyed_fields(exc)) from exc


def _settings_to_dto(settings: ImportSettings) -> ImportSettingsDTO:
    return ImportSettingsDTO(
        horizontal_crs=settings.horizontal_crs,
        vertical_crs=settings.vertical_crs,
        coordinate_order=settings.coordinate_order,
        linear_unit_m=settings.linear_unit_m,
        clip=_clip_to_dto(settings.clip),
        point_classes=settings.point_classes,
        display_resolution_m=settings.display_resolution_m,
        nodata=settings.nodata,
        surface_model=settings.surface_model,
        layers=settings.layers,
        height_attribute=settings.height_attribute,
        floors_attribute=settings.floors_attribute,
        near_band_m=settings.near_band_m,
        tree_spacing_m=settings.tree_spacing_m,
        drawing_unit_m=settings.drawing_unit_m,
        height_mode=settings.height_mode,
        flat_height_m=settings.flat_height_m,
        label_attribute=settings.label_attribute,
        arc_tolerance_m=settings.arc_tolerance_m,
        hidden_layers=settings.hidden_layers,
        insertion_point=settings.insertion_point,
        insertion_rotation_deg=settings.insertion_rotation_deg,
        opacity=settings.opacity,
        placement=settings.placement,
        up_axis=settings.up_axis,
    )


def _dataset_dto(entry: SourceEntry, project: ProjectState) -> SourceDatasetDTO:
    from coypu_server.accuracy_views import ref_of, source_heights  # it imports this module

    dataset = entry.dataset
    system, warning = source_heights(project, dataset)
    origin = dataset.origin
    origin_dto: FileOriginDTO | ProviderOriginDTO = (
        FileOriginDTO(origin.paths, origin.sha256)
        if isinstance(origin, FileOrigin)
        else ProviderOriginDTO(origin.provider_id, origin.query, origin.sha256)
    )
    return SourceDatasetDTO(
        id=dataset.id,
        kind=dataset.kind.value,
        name=dataset.name,
        format_id=dataset.format_id,
        origin=origin_dto,
        settings=_settings_to_dto(dataset.settings),
        declared_crs=dataset.declared_crs,
        effective_crs=dataset.effective_crs,
        transformation=dataset.transformation,
        transformation_accuracy_m=dataset.transformation_accuracy_m,
        licence=dataset.licence,
        attribution=dataset.attribution,
        imported_at=dataset.imported_at,
        tool_version=dataset.tool_version,
        objects=tuple(ObjectRecordDTO(o.key, o.id, o.content_hash) for o in dataset.objects),
        warnings=entry.warnings,
        resolution_m=entry.resolution_m,
        height_system=system,
        height_warning=None if warning is None else ref_of(warning),
    )


def _source_path(raw: str) -> Path:
    path = Path(raw)
    if not path.is_absolute():
        raise ProtocolError(ErrorCode.BAD_PARAMS, f"path must be absolute, got '{raw}'")
    input_checks.input_file(path)
    return path


def _source_paths(path: str | None, paths: tuple[str, ...] | None) -> list[Path]:
    """The one `path`, or every entry of `paths`; exactly one of the two must be given."""
    if (path is None) == (paths is None):
        raise ProtocolError(ErrorCode.BAD_PARAMS, "give exactly one of 'path', 'paths' and 'provider'")
    raw = [path] if path is not None else list(paths or ())
    if not raw:
        raise ProtocolError(ErrorCode.BAD_PARAMS, "'paths' must not be empty")
    if len(set(raw)) != len(raw):
        raise ProtocolError(ErrorCode.BAD_PARAMS, "'paths' lists a path twice")
    return [_source_path(item) for item in raw]


def _source_kind(raw: str) -> SourceKind:
    try:
        return SourceKind(raw)
    except ValueError as exc:
        known = ", ".join(k.value for k in SourceKind)
        raise ProtocolError(ErrorCode.BAD_PARAMS, f"unknown kind '{raw}' (one of: {known})") from exc


def _keyed_fields(exc: BaseException) -> dict[str, Any]:
    """The key and raw values of a keyed refusal (ADR 0019), for a `ProtocolError`; none if unkeyed."""
    if isinstance(exc, MessageError | HttpError):
        return {"key": exc.key, "args": dict(exc.message_args)}
    return {}


def _inspect_result(report: InspectReport, hints: ProductHints | None = None) -> ImportInspectResult:
    """The wire answer.
    `hints` are the file-name guesses of F53: they fill `licence_hint` only where the reader gave none, and
    they are the only source of `attribution_hint`."""
    licence_hint = report.licence_hint
    if licence_hint is None and hints is not None:
        licence_hint = hints.licence
    return ImportInspectResult(
        format_id=report.format_id,
        kind=report.kind.value,
        declared_crs=report.declared_crs,
        extent=None if report.extent is None else tuple(float(v) for v in report.extent),
        counts={str(k): int(v) for k, v in report.counts.items()},
        suggested_settings=_settings_to_dto(report.suggested),
        licence_hint=licence_hint,
        warnings=tuple(report.warnings),
        warning_refs=warning_refs_of(report),
        attribution_hint=None if hints is None else hints.attribution,
        schema=report.schema,
        place=None if report.place is None else SourcePlaceDTO(**vars(report.place)),
    )


def _check_source_choice(
    path: str | None, paths: tuple[str, ...] | None, provider: str | None, query: dict[str, Any] | None
) -> None:
    if provider is not None and (path is not None or paths is not None):
        raise ProtocolError(ErrorCode.BAD_PARAMS, "give exactly one of 'path', 'paths' and 'provider'")
    if provider is None and query is not None:
        raise ProtocolError(ErrorCode.BAD_PARAMS, "'query' belongs to a 'provider' request")


def _provider_query(query: dict[str, Any] | None) -> dict[str, Any]:
    return dict(query or {})


def _provider_error(exc: Exception) -> ProtocolError:
    """The error code for what a provider inspect or import raised: the same mapping as for files, plus the
    corridor-clip cases."""
    from pyproj.exceptions import ProjError  # deferred: pyproj is slow to import at start-up

    if isinstance(exc, ProtocolError):
        return exc
    if isinstance(exc, CrsRequired):
        return ProtocolError(ErrorCode.CRS_REQUIRED, str(exc))
    if isinstance(exc, UnknownAlignment):
        return ProtocolError(ErrorCode.NOT_FOUND, str(exc))
    if isinstance(exc, NoAlignments):
        return ProtocolError(ErrorCode.EMPTY, str(exc))
    if isinstance(exc, (GisExtraMissing, ReaderFailure)):
        return ProtocolError(ErrorCode.INTERNAL, str(exc))
    if isinstance(exc, (ValueError, OSError, ProjError)):
        return ProtocolError(ErrorCode.BAD_PARAMS, str(exc))
    return ProtocolError(ErrorCode.INTERNAL, f"import failed: {type(exc).__name__}: {exc}")


def _project_with_crs(session: Session) -> ProjectState:
    project = _require_project(session)
    if project.crs is None:
        raise ProtocolError(
            ErrorCode.CRS_REQUIRED,
            "project has no CRS; import an alignment or open the project with a crs first",
        )
    return project


async def _inspect_provider(session: Session, req: ImportInspectParams) -> HandlerResult:
    project = _project_with_crs(session)
    plugin_report()
    alignments = {alignment_id: entry.alignment for alignment_id, entry in project.alignments.items()}
    kind = None if req.kind is None else _source_kind(req.kind)
    try:
        _provider, report = await _offload(
            session,
            inspect_provider,
            req.provider,
            _provider_query(req.query),
            project.crs,
            alignments,
            kind,
        )
        result = msgspec.structs.replace(_inspect_result(report), storage="online")
    except Exception as exc:  # mapped to a wire error, never a dropped connection
        raise _provider_error(exc) from exc
    return msgspec.to_builtins(result), {}


def _refuse_unholdable(paths: Sequence[Path | str], reader_suffixes: Sequence[str]) -> None:
    """Refuse at inspect a file the project cannot hold, with the check `import.run` makes (re-review item 5).

    The refusal names the file, and the suffixes the reader accepts."""
    for path in paths:
        name = base_name(str(path))
        reason = unsafe_reason(name)
        if reason is not None:
            raise ProtocolError(ErrorCode.BAD_PARAMS, f"'{name}' cannot be held in a project file: {reason}")
        if member_suffix(name, name, is_input=True, reader_suffixes=reader_suffixes) is None:
            accepted = ", ".join(sorted(reader_suffixes))
            raise ProtocolError(
                ErrorCode.BAD_PARAMS,
                f"'{name}' cannot be held in a project file: rename it to end in one of {accepted}",
            )


def _refuse_alignments_only(paths: Sequence[Path], report: InspectReport) -> None:
    """Under Detect, an IFC file with alignments and no product is refused (T-250, F208): it is alignments for
    `import.ifc_alignments`, not a model with nothing in it."""
    alignments = report.counts.get(IFC_ALIGNMENTS_COUNT, 0)
    if report.format_id == IFC_FORMAT_ID and alignments > 0 and report.counts.get("products", 0) == 0:
        name = ", ".join(path.name for path in paths)
        raise refusal(
            ErrorCode.BAD_PARAMS,
            keyed(SERVER_MESSAGES, "import.ifc_alignments_only", name=name, count=alignments),
        )


async def handle_import_inspect(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    from pyproj.exceptions import ProjError  # deferred: pyproj is slow to import at start-up

    _require_hello(session)
    req = _convert(params, ImportInspectParams)
    _check_source_choice(req.path, req.paths, req.provider, req.query)
    if req.provider is not None:
        return await _inspect_provider(session, req)
    paths = _source_paths(req.path, req.paths)
    plugin_report()  # allow-listed plugin readers must be registered before one is looked up
    kind = None if req.kind is None else _source_kind(req.kind)
    report_progress("reading", 0)
    try:
        reader, report = await _offload(session, inspect_source, paths, req.format_id, kind)
        if kind is None:
            _refuse_alignments_only(paths, report)
        _refuse_unholdable(paths, reader.suffixes)  # the dialog refuses at its first step (re-review item 5)
        crs = None if session.project is None else session.project.crs
        if req.settings is not None and report.place is not None and crs is not None:  # T-319
            place = await _offload(session, reader.placed, paths[0], _settings_from_dto(req.settings), crs)
            report = replace(report, place=place)
        result = _inspect_result(report, product_hints(paths, report.kind))
        size, storage = await _offload(session, reference_imports.size_and_storage, paths, reader.format_id)
        result = msgspec.structs.replace(result, bytes=size, storage=storage)
    except ProtocolError:
        raise
    except (GisExtraMissing, ReaderFailure) as exc:
        raise ProtocolError(ErrorCode.INTERNAL, str(exc)) from exc
    except (ValueError, OSError, ProjError) as exc:
        raise ProtocolError(ErrorCode.BAD_PARAMS, str(exc), **_keyed_fields(exc)) from exc
    except Exception as exc:  # a plugin's malformed answer must not drop the connection
        raise ProtocolError(ErrorCode.INTERNAL, f"import failed: {type(exc).__name__}: {exc}") from exc
    await _held_for_a_test()
    check_job()  # a reader that swallowed the cancel still answers E_CANCELLED (T-163 Part B)
    return msgspec.to_builtins(result), {}


HOLD_INSPECT_ENV = "COYPU_TEST_HOLD_INSPECT"
"""A test seam (T-250, F186): set to 1, an `import.inspect` (a job, as every long request is) is held after
its parse until its job is cancelled, so a test's Cancel always comes while the inspection is busy. Never set
outside a test."""
HOLD_INSPECT_LIMIT_S = 120.0  # the hang guard: a held inspection that no Cancel reaches answers after this


async def _held_for_a_test() -> None:
    job = current_job()
    if job is None or os.environ.get(HOLD_INSPECT_ENV) != "1":
        return
    await asyncio.to_thread(job.token.wait, HOLD_INSPECT_LIMIT_S)


def _run_import_with_coverage(
    paths,
    kind,
    settings,
    project_crs,
    alignments,
    name,
    format_id,
    previous,
    licence,
    attribution,
    store,
    taken=frozenset(),
    linking: reference_imports.Linking | None = None,
):
    """Blocking: the import and the clip polygon it used (the source's coverage), from a snapshot of the
    alignments.
    Touches no project state.
    The inputs are copied into `store` before they are read, or read in place when `linking` says that the
    source is linked (T-312)."""
    if linking is not None:
        with linking.prepared(paths, format_id) as linked_paths:
            outcome = run_import(
                linked_paths,
                kind,
                settings,
                project_crs,
                alignments,
                name=name,
                format_id=format_id,
                previous=previous,
                licence=licence,
                attribution=attribution,
                store=store,
                taken_ids=taken,
                linked=True,
            )
            outcome = linking.linked(outcome, store)
        return outcome, clip_polygon(settings.clip, alignments)
    outcome = run_import(
        paths,
        kind,
        settings,
        project_crs,
        alignments,
        name=name,
        format_id=format_id,
        previous=previous,
        licence=licence,
        attribution=attribution,
        store=store,
        taken_ids=taken,
    )
    return outcome, clip_polygon(settings.clip, alignments)


def _run_provider_with_coverage(
    provider_id, query, kind, settings, project_crs, alignments, name, format_id, previous
):
    """Blocking: a provider import (fetch, read, reconcile) and the clip polygon the readers used."""
    outcome = run_provider_import(
        provider_id,
        query,
        kind,
        settings,
        project_crs,
        alignments,
        name=name,
        format_id=format_id,
        previous=previous,
    )
    return outcome, clip_polygon(outcome.dataset.settings.clip, alignments)


async def handle_import_run(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    from pyproj.exceptions import ProjError  # deferred: pyproj is slow to import at start-up

    project = _require_project(session)
    req = _convert(params, ImportRunParams)
    for field, sent in (("name", req.name), ("attribution", req.attribution), ("licence", req.licence)):
        if sent is not None:  # the names the client sends are stored as they are: a lone surrogate is refused
            _refuse_lone_surrogate(sent, field)
    _check_source_choice(req.path, req.paths, req.provider, req.query)
    if req.provider is not None and (req.attribution is not None or req.licence is not None):
        raise ProtocolError(ErrorCode.BAD_PARAMS, "attribution and licence come from the provider")
    paths = [] if req.provider is not None else _source_paths(req.path, req.paths)
    plugin_report()
    kind = _source_kind(req.kind)
    settings = _settings_from_dto(req.settings)
    previous: SourceEntry | None = None
    if req.reimport_of is not None:
        previous = project.sources.get(req.reimport_of)
        if previous is None:
            raise ProtocolError(ErrorCode.NOT_FOUND, f"unknown source_id '{req.reimport_of}'")
    if project.crs is None:
        raise ProtocolError(
            ErrorCode.CRS_REQUIRED,
            "project has no CRS; import an alignment or open the project with a crs first",
        )
    alignments = {alignment_id: entry.alignment for alignment_id, entry in project.alignments.items()}
    report_progress("reading", 0)
    reference_imports.check_choice(req.storage, req.place)
    if req.provider is not None:
        try:
            outcome, coverage = await _offload(
                session,
                _run_provider_with_coverage,
                req.provider,
                _provider_query(req.query),
                kind,
                settings,
                project.crs,
                alignments,
                req.name,
                req.format_id,
                previous.dataset if previous is not None else None,
            )
        except Exception as exc:  # mapped to a wire error, never a dropped connection
            raise _provider_error(exc) from exc
        return await _import_answer(session, project, outcome, coverage, previous, params)
    # F53: a file's confirmed values are recorded; a re-import without them keeps the previous dataset's.
    sent_attribution = (req.attribution or "").strip()
    sent_licence = (req.licence or "").strip()
    previous_licence = previous.dataset.licence if previous is not None else None
    attribution = sent_attribution or (previous.dataset.attribution if previous is not None else "")
    # The unknown placeholder is not a licence to keep: the reader's hint applies again.
    kept_licence = None if previous_licence in (None, UNKNOWN_LICENCE) else previous_licence
    licence = sent_licence or kept_licence
    if project.store is None:
        project.store = ProjectStore.create()  # the working copies of this project's files (T-145, A2)
    store = project.store
    linking = await _offload(
        session,
        reference_imports.linking_of,
        project.project_id,
        project.path,
        links_path(project),
        req,
        paths,
        previous,
    )
    store.pending += 1  # a group an import is still writing is not pruned (see ProjectStore.prune)
    try:
        outcome, coverage = await _offload(
            session,
            _run_import_with_coverage,
            paths,
            kind,
            settings,
            project.crs,
            alignments,
            req.name,
            req.format_id,
            previous.dataset if previous is not None else None,
            licence,
            attribution,
            store,
            taken_ids(project) if kind == SourceKind.MODELS else frozenset(),
            linking,
        )
    except CrsRequired as exc:
        raise ProtocolError(ErrorCode.CRS_REQUIRED, str(exc)) from exc
    except UnknownAlignment as exc:
        raise ProtocolError(ErrorCode.NOT_FOUND, str(exc)) from exc
    except NoAlignments as exc:
        raise ProtocolError(ErrorCode.EMPTY, str(exc)) from exc
    except (GisExtraMissing, ReaderFailure) as exc:
        raise ProtocolError(ErrorCode.INTERNAL, store.scrub(str(exc))) from exc
    except (ValueError, OSError, ProjError) as exc:
        raise ProtocolError(ErrorCode.BAD_PARAMS, store.scrub(str(exc)), **_keyed_fields(exc)) from exc
    except Exception as exc:  # a plugin's malformed answer must not drop the connection
        raise ProtocolError(
            ErrorCode.INTERNAL, f"import failed: {type(exc).__name__}: {store.scrub(str(exc))}"
        ) from exc
    finally:
        store.pending -= 1
        if job_cancelled():  # a cancelled import keeps none of the copies it made (T-163 Part B)
            store.prune(_used_groups(project))
    return await _import_answer(session, project, outcome, coverage, previous, params)


def _used_groups(project: ProjectState) -> set[Path]:
    """The group folders the project's sources read from."""
    return {f.path.parent for entry in project.sources.values() for f in entry.files if f.path is not None}


def _bodies_kept(earlier: SourceEntry | None, outcome) -> tuple[StoredFile, ...]:
    """The embedded bodies a re-import keeps (T-156 A2, fix round 2). A provider re-import fetches its bodies
    into the cache, so the new entry takes them from there at save. When the digests are unchanged, the
    earlier intact copies are carried forward, so a cache eviction cannot fail the next save. A damaged or
    unavailable earlier copy is never carried: the fresh fetch replaces it."""
    if outcome.files or earlier is None or not earlier.available or not earlier.files:
        return outcome.files
    if not (
        isinstance(earlier.dataset.origin, ProviderOrigin)
        and isinstance(outcome.dataset.origin, ProviderOrigin)
    ):
        return outcome.files
    if earlier.dataset.origin.sha256 != outcome.dataset.origin.sha256:
        return outcome.files
    return earlier.files


async def _with_snapshot_bodies(session: Session, project: ProjectState, outcome):
    """A snapshot keeps its response bodies in the working copy from its import on (T-166 B2, amendment
    item 3), so a save is a copy for every project. The bodies come from the provider cache the import has
    just filled, checked against their digests. When the cache does not hold them all, the outcome is kept as
    it is and an open reads them from the cache, as it reads a legacy snapshot. Bodies larger than a source
    may hold refuse the import, before anything is stored."""
    origin = outcome.dataset.origin
    if (
        outcome.files
        or project.store is None
        or not isinstance(origin, ProviderOrigin)
        or not origin.sha256
        or not _is_snapshot(origin.provider_id)
    ):
        return outcome
    try:
        found = await _offload(session, _cached_bodies, origin, project.store, {})
    except _CachedTooLarge:  # the save refused such a snapshot before T-166 B2; now the import does
        name = quoted(outcome.dataset.name)
        raise ProtocolError(
            ErrorCode.BAD_PARAMS, f"could not import '{name}': {CACHED_TOO_LARGE_REASON}"
        ) from None
    if found is None:
        return outcome
    return replace(outcome, files=found[0])


def _store_import(project: ProjectState, outcome, coverage) -> SourceEntry:
    """On the event loop: put an import into the project. A re-import replaces the entry; the entry keeps the
    user's hiding (T-157) and each override whose object the import still has (T-156). The others are orphaned
    and dropped: `changes_of` reports them."""
    if coverage is not None:
        import shapely

        shapely.prepare(coverage)  # here on the loop, so worker threads never prepare it concurrently
    dataset = outcome.dataset
    earlier = project.sources.get(dataset.id)
    if earlier is not None:
        steps.retire(project, earlier)  # its undo brings it back without a reader run (T-166 B2)
    current = {record.id for record in dataset.objects}
    overrides = {} if earlier is None else {i: ov for i, ov in earlier.overrides.items() if i in current}
    entry = SourceEntry(
        dataset,
        outcome.payloads,
        outcome.warnings,
        coverage,
        outcome.resolution_m,
        files=_bodies_kept(earlier, outcome),
        shown=True if earlier is None else earlier.shown,
        overrides=overrides,
        fetched_at=outcome.fetched_at,
        info=SourceInfo() if earlier is None else earlier.info,  # T-312
    )
    # the parse's reading goes into the source's row; a snapshot whose bodies the import could not keep
    # opens from the cache, as a legacy one does, so it keeps none (T-181)
    entry.reading = outcome.reading if entry.files else None
    project.sources[dataset.id] = entry
    if project.store is not None:
        # A re-import leaves no earlier copy behind (review decision 12).
        project.store.prune(_used_groups(project))
    if dataset.kind == SourceKind.IMAGERY:
        project.invalidate_imagery()  # an imagery-only import keeps the terrain stack (T-134)
    elif dataset.kind == SourceKind.TERRAIN:
        project.invalidate_terrain()  # context features change no terrain; their cache follows their entries
    pin_provider_source(outcome)  # on the loop: a connection that closed mid-import pins nothing
    return entry


async def _import_answer(
    session: Session,
    project: ProjectState,
    outcome,
    coverage,
    previous: SourceEntry | None,
    params: dict[str, Any] | None = None,
    *,
    method: str = "import.run",
    label: str | None = None,
) -> HandlerResult:
    """The answer to an import (T-156). It stores the import; a re-import also reports what changed against
    `previous`, with each anchor at the height the project's terrain now gives. A new import has no report.
    The import is then recorded as one history entry with its source's groups (T-166 B2), the report
    included, so its undo brings back the previous source, its GUIDs, overrides and report, and its redo this
    one."""
    earlier = project.sources.get(outcome.dataset.id)
    keys = _source_keys(outcome.dataset.id, earlier)
    if previous is not None:
        keys |= _source_keys(previous.dataset.id, previous)
    check_job()  # a reader that swallowed the cancel still stops here (T-163 Part B)
    outcome = await _with_snapshot_bodies(session, project, outcome)
    # the last point a cancel stops the import: from here it changes the project, and is recorded
    if job_cancelled() and project.store is not None:
        project.store.prune(_used_groups(project))
    check_job()
    report_progress("storing", 0)
    entry = _store_import(project, outcome, coverage)
    reference_imports.known(project, entry.files)  # T-312: the import has just read its linked files
    base = project.base_point or BasePoint(0.0, 0.0, 0.0)
    changes = None
    if previous is not None:
        try:
            stack = (await _ensure_terrain(session, project)).stack
        except ProtocolError:
            stack = None  # the anchors then sit at the base height; the import itself stands
        report = changes_of(
            outcome, previous.dataset, previous.payloads, previous.overrides, _height_at(stack, base)
        )
        entry.changes = report
        changes = _changes_wire(report, base)
    if label is None:
        label = "Re-import a source" if previous is not None else "Import a source"
    await _record_command(session, project, method, params, label, keys)
    recon = outcome.reconciliation
    dataset = outcome.dataset
    from coypu_server.accuracy_views import ref_of, source_heights  # it imports this module

    heights = source_heights(project, dataset)[1]
    said = () if heights is None else (ref_of(heights),)
    result = ImportRunResult(
        source_id=dataset.id,
        name=dataset.name,
        effective_crs=dataset.effective_crs,
        transformation=dataset.transformation,
        transformation_accuracy_m=dataset.transformation_accuracy_m,
        added=len(recon.added),
        changed=len(recon.changed),
        unchanged=len(recon.unchanged),
        removed=len(recon.removed),
        warnings=(*outcome.warnings, *(ref.message for ref in said)),
        warning_refs=(*outcome_refs(outcome), *said),  # each importer warning keyed (T-250, F214)
        changes=changes,
    )
    return msgspec.to_builtins(result), {}


def _finest_layer_m(source_id: str, entry: SourceEntry) -> float:
    """The finest declared resolution of an imagery source's layers; a source with no payload is the coarsest.
    Reads no pixels: a layer only describes its payload."""
    finest = math.inf
    for record in entry.dataset.objects:
        payload = entry.payloads.get(record.id)
        if payload is None:
            continue
        try:
            layer = layer_for_payload(source_id, payload)
        except ValueError:
            continue
        finest = min(finest, float(layer.resolution_m))
    return finest


def _source_order(project: ProjectState) -> list[tuple[str, SourceEntry]]:
    """The sources as `source.list` answers them (T-157): terrain in precedence order (`precedence_key`,
    hidden and unavailable sources included), then imagery in composition order (the finest layer first, the
    newest import first among equals), then every other kind in import order."""
    terrain: list[tuple[tuple[float, bool, int], str, SourceEntry]] = []
    imagery: list[tuple[tuple[float, int], str, SourceEntry]] = []
    other: list[tuple[str, SourceEntry]] = []
    for recency, (source_id, entry) in enumerate(project.sources.items()):
        kind = entry.dataset.kind
        if kind == SourceKind.TERRAIN:
            from_provider = isinstance(entry.dataset.origin, ProviderOrigin)
            key = precedence_key(entry.resolution_m, from_provider, recency)
            terrain.append((key, source_id, entry))
        elif kind == SourceKind.IMAGERY:
            imagery.append(((_finest_layer_m(source_id, entry), -recency), source_id, entry))
        else:
            other.append((source_id, entry))
    terrain.sort(key=lambda item: item[0])
    imagery.sort(key=lambda item: item[0])
    ordered = [(source_id, entry) for _, source_id, entry in terrain]
    ordered += [(source_id, entry) for _, source_id, entry in imagery]
    return ordered + other


def _read_only(entry: SourceEntry) -> tuple[str, ...]:
    """The fields `source.update` refuses for this source (T-157): a provider's attribution, licence and
    surface-model flag come from the provider, and a surface-model flag applies to terrain only."""
    provider = isinstance(entry.dataset.origin, ProviderOrigin)
    fields: list[str] = []
    if provider:
        fields += ["attribution", "licence"]
    if provider or entry.dataset.kind != SourceKind.TERRAIN:
        fields.append("surface_model")
    return tuple(fields)


def _opacity_change(dataset: Any, opacity: float) -> dict[str, Any]:
    """The settings change of `source.update`'s opacity (T-259): a finite number from 0 to 1, for imagery
    and for a photogrammetric mesh (T-319)."""
    if dataset.kind not in (SourceKind.IMAGERY, SourceKind.REALITY_MESH):
        raise refusal(
            ErrorCode.BAD_PARAMS, keyed(SERVER_MESSAGES, "source.opacity_not_imagery", name=dataset.name)
        )
    if not (math.isfinite(opacity) and 0.0 <= opacity <= 1.0):
        raise refusal(ErrorCode.BAD_PARAMS, keyed(SERVER_MESSAGES, "source.opacity_range", opacity=opacity))
    return {} if opacity == dataset.settings.opacity else {"opacity": float(opacity)}


def _imagery_drawing(source_id: str, entry: SourceEntry) -> tuple[float | None, bool]:
    """An imagery source's opacity as it is drawn and whether it is an overlay (T-259); (None, False) for a
    source of another kind. A payload no factory takes is not an overlay."""
    if entry.dataset.kind == SourceKind.REALITY_MESH:  # T-319
        return 1.0 if entry.dataset.settings.opacity is None else entry.dataset.settings.opacity, False
    if entry.dataset.kind != SourceKind.IMAGERY:
        return None, False
    overlay = False
    for payload in entry.payloads.values():
        try:
            overlay = overlay or is_overlay(layer_for_payload(source_id, payload))
        except ValueError:
            continue
    stored = entry.dataset.settings.opacity
    default = DEFAULT_OVERLAY_OPACITY if overlay else 1.0
    return (default if stored is None else min(1.0, max(0.0, stored))), overlay


def _source_summary(entry: SourceEntry) -> SourceSummary:
    dataset = entry.dataset
    terrain = dataset.kind == SourceKind.TERRAIN
    opacity, overlay = _imagery_drawing(dataset.id, entry)
    return SourceSummary(
        id=dataset.id,
        kind=dataset.kind.value,
        name=dataset.name,
        format_id=dataset.format_id,
        object_count=len(dataset.objects),
        imported_at=dataset.imported_at,
        attribution=dataset.attribution,
        licence=dataset.licence,
        surface_model=dataset.settings.surface_model,
        available=entry.available,
        shown=entry.shown,
        resolution_m=entry.resolution_m if terrain else None,
        read_only=_read_only(entry),
        unavailable_reason=entry.unavailable_reason,
        fetched_at=entry.fetched_at,
        layers=_basemap_layers(entry),
        hidden_layers=dataset.settings.hidden_layers,
        opacity=opacity,
        overlay=overlay,
    )


def handle_source_list(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = _require_project(session)
    summaries = tuple(_source_summary(entry) for _, entry in _source_order(project))
    return msgspec.to_builtins(SourceListResult(sources=summaries)), {}


def _source_entry(project: ProjectState, source_id: str) -> SourceEntry:
    entry = project.sources.get(source_id)
    if entry is None:
        raise ProtocolError(ErrorCode.NOT_FOUND, f"unknown source_id '{source_id}'")
    return entry


def handle_source_get(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = _require_project(session)
    req = _convert(params, SourceGetParams)
    return msgspec.to_builtins(_dataset_dto(_source_entry(project, req.source_id), project)), {}


def _refuse_lone_surrogate(text: str, field: str) -> None:
    """A lone surrogate cannot be stored in a project file, so the intake refuses it (T-156 A2, round 5)."""
    if any(unicodedata.category(character) == "Cs" for character in text):
        raise ProtocolError(ErrorCode.BAD_PARAMS, f"{field} must not hold a lone surrogate")


def _checked_text(raw: str, field: str, *, minimum: int, maximum: int, visible: bool = False) -> str:
    """The stored form of a user's text (T-157): stripped, `minimum` to `maximum` characters, and none of
    the refused characters (a control, a line or paragraph separator, a bidi control). A name (`visible`)
    also needs one character that is neither whitespace nor a format character (Cf), so text of
    zero-width characters is refused. Raises `E_BAD_PARAMS` otherwise."""
    text = raw.strip()
    if not minimum <= len(text) <= maximum:
        raise ProtocolError(
            ErrorCode.BAD_PARAMS, f"{field} must be {minimum} to {maximum} characters, got {len(text)}"
        )
    _refuse_lone_surrogate(text, field)
    if any(refused_character(character) for character in text):
        raise ProtocolError(
            ErrorCode.BAD_PARAMS,
            f"{field} must not hold a control character, a line or paragraph separator, or a bidirectional "
            "control character",
        )
    if visible and not any(not c.isspace() and unicodedata.category(c) != "Cf" for c in text):
        raise ProtocolError(ErrorCode.BAD_PARAMS, f"{field} must hold at least one visible character")
    return text


READ_ONLY_WORDS = {"attribution": "attribution", "licence": "licence", "surface_model": "surface-model flag"}


def _read_only_refusal(entry: SourceEntry, field_name: str) -> str:
    """The sentence `source.update` gives for a field the source's `read_only` names (review decision 6).
    A surface-model flag of a source that is not terrain is named as absent; any other field as the
    provider's."""
    name = entry.dataset.name
    if field_name == "surface_model" and entry.dataset.kind != SourceKind.TERRAIN:
        return f"'{name}' is not a terrain source, so it has no surface-model flag"
    return f"'{name}': its {READ_ONLY_WORDS[field_name]} comes from its provider and cannot be changed"


def _source_update_label(req: SourceUpdateParams) -> str:
    if req.name is not None:
        return "Rename source"
    if req.shown is not None:
        return "Show source" if req.shown else "Hide source"
    if req.surface_model is not None:
        return "Change surface model"
    if req.opacity is not None:
        return "Change opacity"
    return "Change source licence or attribution"


@commands.command("source.update", SourceUpdateParams, _source_update_label)
def _source_update(session: Session, project: ProjectState, req: SourceUpdateParams) -> CommandOutcome:
    """Every given field is checked before anything changes, so a refused call leaves the project as it was
    (T-157). A name, attribution or licence replaces the dataset's record on the same entry and gives no new
    revision; the surface-model flag and the shown flag give a new terrain revision (see `source.update`).
    The entry is changed in place, which `content_snapshot` cannot see, so every check comes before the first
    assignment (review decision 8). The change is a command (T-166 B1): its row group is the source's
    record."""
    entry = _source_entry(project, req.source_id)
    given_fields = (
        req.name,
        req.attribution,
        req.licence,
        req.surface_model,
        req.shown,
        req.hidden_layers,
        req.opacity,
    )
    if all(value is None for value in given_fields):
        raise ProtocolError(ErrorCode.BAD_PARAMS, "nothing to change: give at least one field")
    read_only = _read_only(entry)
    given = (("attribution", req.attribution), ("licence", req.licence), ("surface_model", req.surface_model))
    for field_name, value in given:
        if value is not None and field_name in read_only:
            raise ProtocolError(ErrorCode.BAD_PARAMS, _read_only_refusal(entry, field_name))
    dataset = entry.dataset
    changes: dict[str, Any] = {}
    if req.name is not None:
        changes["name"] = _checked_text(req.name, "name", minimum=1, maximum=120, visible=True)
    if req.attribution is not None:
        changes["attribution"] = _checked_text(req.attribution, "attribution", minimum=0, maximum=500)
    if req.licence is not None:
        changes["licence"] = _checked_text(req.licence, "licence", minimum=0, maximum=120)
    surface_changed = req.surface_model is not None and req.surface_model != dataset.settings.surface_model
    settings_changes: dict[str, Any] = {}
    if surface_changed:
        settings_changes["surface_model"] = req.surface_model
    if req.hidden_layers is not None:
        if dataset.kind != SourceKind.BASEMAP:
            raise ProtocolError(ErrorCode.BAD_PARAMS, "hidden_layers is for a base map, and this is not one")
        names = tuple(req.hidden_layers)
        known = {layer.name for layer in layer_table(entry.payloads.values())}
        missing = [name for name in names if name not in known]
        if missing:
            raise ProtocolError(ErrorCode.BAD_PARAMS, f"'{dataset.name}' has no layer named '{missing[0]}'")
        if names != dataset.settings.hidden_layers:
            settings_changes["hidden_layers"] = names
    if req.opacity is not None:  # T-259
        settings_changes.update(_opacity_change(dataset, req.opacity))
    if settings_changes:
        try:
            changes["settings"] = replace(dataset.settings, **settings_changes)
        except ValueError as exc:
            raise ProtocolError(ErrorCode.BAD_PARAMS, str(exc)) from exc
    shown_changed = req.shown is not None and req.shown != entry.shown
    old_shown = entry.shown

    # The first change: every check above has passed, so nothing below can refuse (review decision 8).
    if changes:
        entry.dataset = replace(dataset, **changes)
    if shown_changed:
        entry.shown = req.shown
    steps.apply_source_fields(project, req.source_id, dataset, old_shown)
    return msgspec.to_builtins(_source_summary(entry)), frozenset({(commands.SOURCE, req.source_id)})


async def handle_source_remove(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    """Removes the source from the project (T-157). The file on disk is untouched until the next save; the
    working copies no source uses any more are discarded, as an import does. The removal is an undoable
    command (T-166 B2): its undo brings the source back from the file bodies the working copy keeps."""
    project = _require_project(session)
    req = _convert(params, SourceRemoveParams)
    entry = _source_entry(project, req.source_id)
    kind = entry.dataset.kind
    keys = _source_keys(req.source_id, entry)
    _unpin_provider_source(req.source_id, entry)
    del project.sources[req.source_id]
    steps.retire(project, entry)
    if kind == SourceKind.TERRAIN:
        project.invalidate_terrain()
    elif kind == SourceKind.IMAGERY:
        project.invalidate_imagery()
    if project.store is not None:
        project.store.prune(_used_groups(project))
    await _record_command(session, project, "source.remove", params, "Remove a source", keys)
    return msgspec.to_builtins(SourceRemoveResult(source_id=req.source_id, kind=kind.value)), {}


def _godot_anchor(anchor: Anchor | None, base: BasePoint) -> tuple[float, float, float] | None:
    """An anchor (E, N, H) as the wire has it: Godot axes relative to the base point, float32 (T-156)."""
    if anchor is None:
        return None
    x, y, z = points_to_godot(np.array([anchor], dtype=np.float64), base, dtype=np.float32)[0]
    return (float(x), float(y), float(z))


def _changed_wire(item: ChangedObject, base: BasePoint) -> ChangedObjectDTO:
    return ChangedObjectDTO(
        key=item.key, id=item.id, subclass=item.subclass, anchor=_godot_anchor(item.anchor, base)
    )


def _changes_wire(report: ChangeReport, base: BasePoint) -> ChangeReportWire:
    return ChangeReportWire(
        added=tuple(_changed_wire(item, base) for item in report.added),
        changed=tuple(_changed_wire(item, base) for item in report.changed),
        removed=tuple(_changed_wire(item, base) for item in report.removed),
        added_count=report.added_count,
        changed_count=report.changed_count,
        removed_count=report.removed_count,
        unchanged_count=report.unchanged_count,
        orphaned_count=report.orphaned_count,
        orphaned_overrides=report.orphaned_overrides,
        truncated=report.truncated,
    )


def handle_source_changes(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    """A source's last change report (T-156): its last re-import, or its last open that read it
    differently."""
    project = _require_project(session)
    req = _convert(params, SourceChangesParams)
    entry = _source_entry(project, req.source_id)
    base = project.base_point or BasePoint(0.0, 0.0, 0.0)
    changes = None if entry.changes is None else _changes_wire(entry.changes, base)
    return msgspec.to_builtins(SourceChangesResult(changes=changes)), {}


def _owner_of(project: ProjectState, object_id: str) -> tuple[str, SourceEntry]:
    """The source that holds object `object_id` (T-156); E_NOT_FOUND when no source does."""
    for source_id, entry in project.sources.items():
        if any(record.id == object_id for record in entry.dataset.objects):
            return source_id, entry
    raise ProtocolError(ErrorCode.NOT_FOUND, f"unknown object_id '{object_id}'")


def _override_dto(override: ObjectOverride) -> ContextOverrideDTO:
    return ContextOverrideDTO(
        object_id=override.object_id,
        source_id=override.source_id,
        hidden=override.hidden,
        height_m=override.height_m,
        note=override.note,
    )


@commands.command("context.override", ContextOverrideParams, lambda req: "Edit a context object")
def _context_override(session: Session, project: ProjectState, req: ContextOverrideParams) -> CommandOutcome:
    """Set or clear the user's decision about one context object (T-156). All three fields at their defaults
    remove it. The source's tiles change revision, so every cached tile and mesh of it is built again. The row
    group is the object's override row (T-166 B1)."""
    source_id, entry = _owner_of(project, req.object_id)
    kind = entry.dataset.kind
    if kind not in CONTEXT_OBJECT_KINDS:
        raise ProtocolError(
            ErrorCode.BAD_PARAMS,
            f"'{req.object_id}' is an object of a {kind.value} source, which takes no override",
        )
    if req.height_m is not None and kind != SourceKind.BUILDINGS:
        raise ProtocolError(ErrorCode.BAD_PARAMS, "only a building has a height to override")
    note = _checked_text(req.note, "note", minimum=0, maximum=NOTE_MAX)
    try:
        override = ObjectOverride(req.object_id, source_id, req.hidden, req.height_m, note)
    except ValueError as exc:
        raise ProtocolError(ErrorCode.BAD_PARAMS, str(exc)) from exc
    # The writer keeps no more than the reader reads (F3): a new override past the limit is refused.
    held = sum(len(source.overrides) for source in project.sources.values())
    if not override.is_default and req.object_id not in entry.overrides and held >= coypub.MAX_OVERRIDE_ROWS:
        raise ProtocolError(
            ErrorCode.BAD_PARAMS,
            f"the project holds {coypub.MAX_OVERRIDE_ROWS} context overrides, the most it keeps; "
            "clear one first",
        )
    # Every check has passed: the change comes last, and it is one new dict and one new generation.
    overrides = {object_id: ov for object_id, ov in entry.overrides.items() if object_id != req.object_id}
    if not override.is_default:
        overrides[req.object_id] = override
    entry.overrides = overrides
    entry.generation = next_generation()
    answer = None if override.is_default else _override_dto(override)
    return msgspec.to_builtins(ContextOverrideResult(override=answer)), frozenset(
        {(commands.ENTITY, req.object_id)}
    )


def handle_context_overrides(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = _require_project(session)
    req = _convert(params, ContextOverridesParams)
    if req.source_id is not None:
        entries = [_source_entry(project, req.source_id)]
    else:
        entries = list(project.sources.values())
    listed = tuple(_override_dto(ov) for entry in entries for ov in entry.overrides.values())
    return msgspec.to_builtins(ContextOverridesResult(overrides=listed)), {}


def handle_plugins_list(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    _require_hello(session)
    infos, warnings = plugin_report()
    result = PluginsListResult(
        plugins=tuple(
            PluginInfoDTO(i.name, i.group, i.distribution, i.version, i.state, i.error) for i in infos
        ),
        warnings=warnings,
    )
    return msgspec.to_builtins(result), {}


def handle_crs_search(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    _require_hello(session)
    req = _convert(params, CrsSearchParams)
    try:
        found = crs_search.search(req.query, limit=req.limit, kind=req.kind)
    except ValueError as exc:
        raise ProtocolError(ErrorCode.BAD_PARAMS, str(exc)) from exc
    result = CrsSearchResult(
        results=tuple(
            CrsSearchEntryDTO(entry.code, entry.name, entry.kind, entry.area, entry.deprecated)
            for entry in found
        )
    )
    return msgspec.to_builtins(result), {}


def _default_query(provider: Any) -> dict[str, Any]:
    """What `normalise_query({})` gives, as JSON; `{}` if it gives nothing usable.
    A provider needing an open import raises `ValueError` outside one, so it has no default to show."""
    normalise = getattr(provider, "normalise_query", None)
    if normalise is None:
        return {}
    try:
        as_builtins = msgspec.to_builtins(dict(normalise({})))
        msgspec.json.encode(as_builtins)
    except Exception:  # plugin boundary: whatever a plugin's normalise_query does, the list still answers
        return {}
    return as_builtins


def _provider_dto(provider: Any) -> ImportFormatProviderDTO | None:
    notices = getattr(provider, "notices", ())
    if isinstance(notices, str):
        notices = (notices,)
    description = str(getattr(provider, "description", ""))
    try:
        return ImportFormatProviderDTO(
            provider_id=provider.provider_id,
            title=str(getattr(provider, "title", provider.provider_id)),
            description=description,
            description_key=plain_messages.whole_key(description, GIS_MESSAGES),
            kinds=tuple(sorted(str(kind.value) for kind in provider.kinds)),
            licence=str(provider.licence),
            attribution=str(provider.attribution),
            notices=tuple(str(notice) for notice in notices),
            default_query=_default_query(provider),
            server=str(getattr(provider, "server", "")),  # T-156 B2: its allow-listed host; "" for Overpass
        )
    except Exception:
        # Plugin boundary: a provider with broken attributes is left out; plugin_report says why.
        return None


def _reader_dto(reader: Any) -> ImportFormatReaderDTO | None:
    try:
        return ImportFormatReaderDTO(
            format_id=str(reader.format_id),
            kinds=tuple(sorted(str(kind.value) for kind in reader.kinds)),
            suffixes=tuple(str(suffix) for suffix in reader.suffixes),
            available=reader_available(reader),
        )
    except Exception:  # plugin boundary: a reader with broken attributes is left out, plugin_report says why
        return None


def handle_import_formats(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    _require_hello(session)
    plugin_report()
    readers = tuple(
        dto
        for dto in (_reader_dto(reader) for reader in sorted(registered_readers(), key=lambda r: r.format_id))
        if dto is not None
    )
    providers = tuple(
        dto
        for dto in (
            _provider_dto(provider)
            for provider in sorted(registered_providers(), key=lambda p: p.provider_id)
        )
        if dto is not None
    )
    return msgspec.to_builtins(ImportFormatsResult(readers=readers, providers=providers)), {}


def _station_range(
    alignment: Alignment, station_from: float | None, station_to: float | None
) -> tuple[float, float] | None:
    """The range a frame table is asked for (T-173): None for the whole table. A missing end is the
    alignment's end. An inverted range, or one outside the alignment, is refused with its sentence."""
    if station_from is None and station_to is None:
        return None
    low = alignment.station_start if station_from is None else float(station_from)
    high = alignment.station_end if station_to is None else float(station_to)
    if not (np.isfinite(low) and np.isfinite(high)) or low > high:
        raise ProtocolError(ErrorCode.BAD_PARAMS, "station_from must not exceed station_to")
    if low < alignment.station_start or high > alignment.station_end:
        raise ProtocolError(
            ErrorCode.BAD_PARAMS,
            f"stations must lie in the alignment, from {alignment.station_start} to {alignment.station_end}",
        )
    return low, high


def _frame_table_range(
    alignment: Alignment, spacing_m: float, pivot: RotationPivot | None, station_range: tuple[float, float]
) -> FrameTable:
    """The rows of the whole frame table that fall in the range (T-173). The whole table's stations are taken
    as `bake_frame_table` takes them, and the range keeps the ones inside it, so each row is bit-identical to
    the whole table's."""
    stations = bake_stations(alignment, spacing_m)
    low, high = station_range
    chosen = stations[(stations >= low) & (stations <= high)]
    if len(chosen) == 0:
        raise ProtocolError(ErrorCode.BAD_PARAMS, "the range holds no station at this spacing")
    fr = frames(alignment, chosen, pivot)
    seg = alignment.horizontal.segment_index(chosen).astype(np.int32)
    return FrameTable(
        fr.station,
        fr.origin,
        fr.tangent,
        fr.left,
        fr.up,
        fr.heading,
        fr.roll,
        fr.pitch,
        fr.cant_mm,
        fr.curvature,
        fr.gradient,
        fr.elevation,
        seg,
    )


def _station_blobs(station: np.ndarray) -> dict[str, np.ndarray]:
    """The stations in 32 bits, and what those leave out: together they are the stations (T-309)."""
    coarse = station.astype(np.float32)
    return {"station": coarse, "station_rest": (station - coarse.astype(np.float64)).astype(np.float32)}


async def handle_alignment_frame_table(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = _require_project(session)
    req = _convert(params, AlignmentFrameTableParams)
    alignment = _alignment_of(project, req.alignment_id)
    pivot = RotationPivot(req.pivot) if req.pivot else None
    base = project.base_point or BasePoint(0.0, 0.0, 0.0)
    station_range = _station_range(alignment, req.station_from, req.station_to)

    def work() -> HandlerResult:
        if station_range is None:
            table = bake_frame_table(alignment, spacing_m=req.spacing_m, pivot=pivot)
        else:
            table = _frame_table_range(alignment, req.spacing_m, pivot, station_range)
        position = points_to_godot(table.origin, base, dtype=np.float32)
        rotation = quaternion_from_matrix(basis_to_godot(table.tangent, table.left, table.up)).astype(
            np.float32
        )
        blobs = {
            **_station_blobs(table.station),
            "position": position,
            "rotation": rotation,
            "roll": table.roll.astype(np.float32),
            "pitch": table.pitch.astype(np.float32),
            "cant_mm": table.cant_mm.astype(np.float32),
            "curvature": table.curvature.astype(np.float32),
            "gradient": table.gradient.astype(np.float32),
            "elevation": table.elevation.astype(np.float32),
            "segment_index": table.segment_index,
        }
        result = AlignmentFrameTableResult(
            alignment_id=req.alignment_id,
            row_count=len(table),
            station_start=float(table.station[0]),
            station_end=float(table.station[-1]),
        )
        return msgspec.to_builtins(result), blobs

    return await _offload(session, work)


def _track_mesh_source(project: ProjectState, alignment_id: str) -> tuple[Alignment, str | None]:
    """The alignment `alignment.track_mesh` bakes, and its content key when it is a design's (T-185). An
    import's key is the hash of its content, taken on the worker thread (None here)."""
    entry = project.alignments.get(alignment_id)
    if entry is not None:
        return entry.alignment, None
    design = project.design_entry(alignment_id)
    if design is None:
        raise ProtocolError(ErrorCode.NOT_FOUND, f"unknown alignment_id '{alignment_id}'")
    key = design.key
    evaluation = project.evaluations.get(alignment_id, key)
    if evaluation is None:
        evaluation = evaluation_of(project.evaluations, alignment_id, design.design)
    return evaluation.alignment, design_content_key(key)


def _requested_chunks(req: AlignmentTrackMeshParams) -> list[int] | None:
    """The chunk indices a request names, ascending and without repeats; None for every chunk."""
    if req.chunk_index is not None and req.chunk_indices is not None:
        raise ProtocolError(ErrorCode.BAD_PARAMS, "give chunk_index or chunk_indices, not both")
    if req.chunk_indices is not None:
        return sorted(set(req.chunk_indices))
    if req.chunk_index is not None:
        return [req.chunk_index]
    return None


def _track_chunk_infos(
    layout: TrackMeshLayout, base: BasePoint
) -> tuple[tuple[TrackMeshChunkInfo, ...], ...]:
    """Every chunk's info, one per surface, from the layout alone: no geometry is baked (T-185)."""
    origins = points_to_godot(layout.tile_origins, base, dtype=np.float64)
    infos = []
    for chunk_index in range(layout.chunk_count):
        station_start, station_end = layout.station_range(chunk_index)
        origin = origins[chunk_index]
        infos.append(
            tuple(
                TrackMeshChunkInfo(
                    chunk_index=chunk_index,
                    surface=surface,
                    station_start=station_start,
                    station_end=station_end,
                    tile_origin=(float(origin[0]), float(origin[1]), float(origin[2])),
                    vertex_count=vertex_count,
                    index_count=index_count,
                )
                for surface, vertex_count, index_count in layout.surface_counts(chunk_index)
            )
        )
    return tuple(infos)


def _track_chunk_blobs(layout: TrackMeshLayout, chunk_index: int) -> dict[str, np.ndarray]:
    blobs: dict[str, np.ndarray] = {}
    for chunk in bake_track_chunks(layout, [chunk_index]):
        suffix = f"{chunk.chunk_index}_{chunk.surface}"
        blobs[f"vertices_{suffix}"] = chunk.vertices
        blobs[f"normals_{suffix}"] = chunk.normals
        blobs[f"uvs_{suffix}"] = chunk.uvs
        blobs[f"indices_{suffix}"] = chunk.indices
    return blobs


async def handle_alignment_track_mesh(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = _require_project(session)
    req = _convert(params, AlignmentTrackMeshParams)
    alignment, content_key = _track_mesh_source(project, req.alignment_id)
    if req.chunk_length_m <= 0.0:
        raise ProtocolError(ErrorCode.BAD_PARAMS, f"chunk_length_m must be > 0, got {req.chunk_length_m}")
    if req.spacing_m <= 0.0:
        raise ProtocolError(ErrorCode.BAD_PARAMS, f"spacing_m must be > 0, got {req.spacing_m}")
    requested = _requested_chunks(req)
    base = project.base_point or BasePoint(0.0, 0.0, 0.0)
    cache = project.track_meshes
    # T-187: the rails inside the junctions on the track are the junctions' own
    excluded = merge_ranges(
        junction_core.excluded_on(project, req.alignment_id), alignment.station_start, alignment.station_end
    )
    ranges = track_detail.ranges_of(project, req.alignment_id, alignment)
    beds = track_detail.beds_under(project, req.alignment_id, alignment)

    def work() -> HandlerResult:
        content = content_key or cache.content_key(alignment)
        origin = (base.easting, base.northing, base.height)
        rails = tuple((item.station_from, item.station_to, item.rail_key) for item in ranges)
        rails += tuple((span.station_from, span.station_to, span.key) for span in beds)
        key: LayoutKey = layout_key(content, req.chunk_length_m, req.spacing_m, origin, excluded, rails)

        def build() -> tuple[TrackMeshLayout, tuple[tuple[TrackMeshChunkInfo, ...], ...]]:
            layout = track_mesh_layout(
                alignment,
                chunk_length_m=req.chunk_length_m,
                spacing_m=req.spacing_m,
                excluded=excluded,
                ranges=ranges,
                beds=beds,
            )
            return layout, _track_chunk_infos(layout, base)

        layout, infos_by_chunk = cache.layout(key, build)
        if req.metadata_only or requested is None:
            chosen = list(range(layout.chunk_count))
        else:
            chosen = requested
            unknown = [index for index in chosen if not 0 <= index < layout.chunk_count]
            if unknown:
                named = ", ".join(str(index) for index in unknown)
                raise ProtocolError(
                    ErrorCode.NOT_FOUND,
                    f"no chunk with chunk_index {named}: the alignment has {layout.chunk_count} chunks",
                )

        infos: list[TrackMeshChunkInfo] = []
        blobs: dict[str, np.ndarray] = {}
        for chunk_index in chosen:
            infos.extend(infos_by_chunk[chunk_index])
            if not req.metadata_only:
                # a chunk is keyed by the ranges that touch it, so one no junction reaches is kept
                touching = layout.excluded_in(chunk_index)
                chunk_key = layout_key(
                    content,
                    req.chunk_length_m,
                    req.spacing_m,
                    origin,
                    touching,
                    layout.rails_in(chunk_index),
                )
                blobs.update(
                    cache.chunk(
                        chunk_key, chunk_index, lambda index=chunk_index: _track_chunk_blobs(layout, index)
                    )
                )

        result = AlignmentTrackMeshResult(
            alignment_id=req.alignment_id,
            chunks=tuple(infos),
            excluded=layout.excluded,
            ranges=tuple(
                track_detail.range_dto(item, alignment.cant.gauge_mm, track_detail.beds_key(beds))
                for item in ranges
            ),
        )
        return msgspec.to_builtins(result), blobs

    if req.metadata_only:  # the chunk list bakes nothing, so it never waits behind a bake
        return await _offload(session, work)
    # T-196: the bakes queue for their own gate, so they never hold every slot of the offload's
    async with session.bake_gate:
        return await _offload(session, work)


# --- section.* / corridor.* (T-179, Part B) ---------------------------------------------------------------


def handle_section_list(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    """The built-in sections, the user's own and the project's own (contract 6). Read-only."""
    return corridor_sections.section_list(_require_project(session)), {}


def handle_section_get_text(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    """A section's text and its parameters, for the form and the text editor (T-180). Read-only."""
    project = _require_project(session)
    req = _convert(params, SectionGetTextParams)
    return corridor_sections.get_text(project, req.section_ref), {}


MIN_BIN_M = 1.0
MAX_BIN_M = 10_000.0


def _bare_ground(stack: TerrainStack):
    return lambda e, n: stack.heights_and_source(e, n, bare_ground=True)


def _earthworks_ground(project: ProjectState, cache: TerrainCache):
    """The bare ground a corridor is built on: the terrain stack's, or no ground anywhere while a terrain of
    the project is not available (T-302), so no volume comes from the terrain left without it."""
    return corridor_sections.known_ground(project, cache.stack) or _bare_ground(TerrainStack(()))


def _rebuild_of(previous: corridor_sections.CorridorBuild) -> Rebuild:
    """What the next sweep may reuse of the previous build: the hull of the spans the edits since changed,
    and their total change in length. With no span (an undo, a target or nothing changed), nothing moved
    along the line, and the sweep keeps every section whose frames are unchanged."""
    spans = previous.spans
    if not spans:
        first = previous.corridor.sections[0].station
        return Rebuild(previous.corridor, changed=(first - 1.0, first - 1.0), delta=0.0)
    lo = min(span.after[0] for span in spans)
    hi = max(span.after[1] for span in spans)
    return Rebuild(previous.corridor, changed=(lo, hi), delta=float(sum(span.delta for span in spans)))


async def handle_corridor_build(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    """A job (contract 4): the sweep runs in a worker thread under the job's token, and reports its progress.
    A cancelled build raises `Cancelled` from the worker and keeps nothing: the corridor is stored only once
    the sweep returns. A build with the previous one's request and terrain reuses its sections where their
    frames and region content are unchanged (`sweep.Rebuild`)."""
    project = _require_project(session)
    req = _convert(params, CorridorBuildParams)
    entry = design_commands.entry_of(project, req.design_id)
    if not (math.isfinite(req.spacing_m) and req.spacing_m >= MIN_SPACING_M):
        raise ProtocolError(
            ErrorCode.BAD_PARAMS, f"spacing_m must be at least {MIN_SPACING_M:g} m, got {req.spacing_m}"
        )
    cache = await _ensure_terrain(session, project)
    design = corridor_sections.corridor_design(project, entry, _earthworks_ground(project, cache))
    inputs = corridor_sections.inputs_of(project, entry, cache.revision)
    request = (req.station_from, req.station_to, req.spacing_m)
    previous = project.corridors.get(req.design_id)
    rebuild = None
    if previous is not None and previous.request == request and previous.terrain_revision == cache.revision:
        rebuild = _rebuild_of(previous)  # the sweep keeps a section only on unchanged frames and content
    revision = project.revision
    job = current_job()
    token = None if job is None else job.token

    def work() -> tuple[Corridor, tuple[int, ...] | None]:
        built = sweep(
            design,
            station_from=req.station_from,
            station_to=req.station_to,
            spacing_m=req.spacing_m,
            token=token,
            progress=lambda done, total: report_progress("sections", done, total),
            rebuild=rebuild,
            revision=revision,
            uniform=req.uniform,
        )
        changed = None
        if rebuild is not None:
            changed = changed_chunks(
                rebuild.previous.sections,
                built.sections,
                previous_plan=rebuild.previous.chunks,
                plan=built.chunks,
                fresh=built.fresh,
            )
        return built, changed

    try:
        corridor, changed = await _offload(session, work)
    except SectionError as exc:
        raise ProtocolError(ErrorCode.BAD_PARAMS, str(exc)) from None
    check_job()
    project.corridors[req.design_id] = corridor_sections.CorridorBuild(
        corridor, inputs, cache.revision, request
    )
    if session.project is project and project.quantity_results:
        from coypu_server import quantity_jobs  # T-317: a result may lack this corridor; it builds on us

        quantity_jobs.announce_outgrown(session, project)
    result = CorridorBuildResult(
        design_id=req.design_id,
        revision=revision,
        section_count=len(corridor.sections),
        recomputed=corridor.recomputed,
        station_start=float(corridor.sections[0].station),
        station_end=float(corridor.sections[-1].station),
        spacing_m=req.spacing_m,
        codes=surface_codes(corridor.sections),
        chunk_count=len(corridor.chunks.keys),
        volumes=corridor_sections.volumes_dto(corridor.volumes),
        terrain_revision=cache.revision,
        changed_chunks=changed,
        chunk_keys=corridor.chunks.keys,
        notes=corridor_sections.build_notes(project, corridor),
    )
    return msgspec.to_builtins(result), {}


async def handle_corridor_section(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    """One cross-section, evaluated now on the current design and terrain (contract 5). Read-only."""
    from coypu_server import cable_views, drainage_views  # T-282, T-330: they build on this module

    project = _require_project(session)
    req = _convert(params, CorridorSectionParams)
    entry = design_commands.entry_of(project, req.design_id)
    if not math.isfinite(req.station):
        raise ProtocolError(ErrorCode.BAD_PARAMS, f"station must be finite, got {req.station}")
    cache = await _ensure_terrain(session, project)
    bare = _earthworks_ground(project, cache)
    design = corridor_sections.corridor_design(project, entry, bare)
    packs = check_view.active_packs(project)
    gauged = str(entry.design.mode) in packs
    view = check_view.session_view(project, detached=True) if gauged else None
    # T-262: the shown structures a section there can cut, taken on the event loop
    structures = structure_views.reaching(
        structure_views.placed_on(project, req.design_id, bare), req.station
    )
    others = structure_views.placed_beside(project, req.design_id)  # T-269: a neighbouring track's
    cables = cable_views.crossing(project, req.design_id, bare)  # T-282
    drainage = drainage_views.crossing(project, req.design_id, bare)  # T-330

    def work() -> HandlerResult:
        try:
            section = section_at(design, req.station)
        except SectionError as exc:
            raise ProtocolError(ErrorCode.BAD_PARAMS, str(exc)) from None
        names = {
            r.daylight_surface: corridor_sections.surface_name(project, r.daylight_surface)
            for r in design.regions
        }
        shown = structure_views.on_decks(structures, req.station, section)  # T-269: a deck's track bed
        reply = corridor_sections.section_dto(req.design_id, design, shown, cache.revision, names)
        near = structure_views.beside(others, design.alignment, req.station)
        if structures or near:
            parts = structure_views.section_structures(structures, req.station, section, bare, near)
            reply = msgspec.structs.replace(reply, structures=parts)
        if cables is not None:
            laid = cable_views.section_cables(cables, req.design_id, req.station)
            reply = msgspec.structs.replace(reply, cables=laid)
        if drainage is not None:
            cut = drainage_views.section_drainage(drainage, req.design_id, req.station)
            reply = msgspec.structs.replace(reply, drainage=cut)
        if view is not None:
            found = gauge_section(Context(view, packs, None), req.design_id, req.station)
            cuts = tuple(
                wire.SectionCutDTO(id=cut.id, polygon=cut.polygon, infringes=cut.infringes)
                for cut in found.cuts
            )
            reply = msgspec.structs.replace(reply, gauge=found.outline, objects=cuts)
        return msgspec.to_builtins(reply), {}

    return await _offload(session, work)


async def handle_corridor_surface_mesh(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    """The chunks of one surface of the built corridor, tile-local float32 in Godot axes, wound clockwise
    as `alignment.track_mesh` is (contract 4). The triangulation runs in a worker thread. A reply over
    MAX_FRAME_BYTES is refused before it is encoded; without `chunk_index` the error says to page by chunk."""
    project = _require_project(session)
    req = _convert(params, CorridorSurfaceMeshParams)
    entry = design_commands.entry_of(project, req.design_id)
    build = corridor_sections.built(project, req.design_id)
    sections = build.corridor.sections
    if req.code not in surface_codes(sections):
        raise ProtocolError(ErrorCode.NOT_FOUND, f"the corridor has no surface '{req.code}'")
    plan = build.corridor.chunks
    count = len(plan.keys)
    if req.chunk_index is not None and req.chunk_index not in plan.keys:
        raise ProtocolError(ErrorCode.NOT_FOUND, f"no chunk with chunk_index {req.chunk_index}")
    base = project.base_point or BasePoint(0.0, 0.0, 0.0)
    stale = corridor_sections.is_stale(project, entry, build)

    def work() -> HandlerResult:
        infos: list[CorridorMeshChunkInfo] = []
        blobs: dict[str, np.ndarray] = {}
        for chunk in surface_chunks(sections, req.code, chunk_index=req.chunk_index, plan=plan):
            origin = points_to_godot(chunk.tile_origin[None, :], base, dtype=np.float64)[0]
            infos.append(
                CorridorMeshChunkInfo(
                    chunk_index=chunk.chunk_index,
                    station_start=chunk.station_start,
                    station_end=chunk.station_end,
                    tile_origin=(float(origin[0]), float(origin[1]), float(origin[2])),
                    vertex_count=len(chunk.vertices),
                    index_count=len(chunk.indices),
                )
            )
            i = chunk.chunk_index
            blobs[f"vertices_{i}"] = vector_to_godot(chunk.vertices, dtype=np.float32)
            blobs[f"normals_{i}"] = vector_to_godot(chunk.normals, dtype=np.float32)
            blobs[f"uvs_{i}"] = chunk.uvs.astype(np.float32)
            blobs[f"indices_{i}"] = chunk.indices.reshape(-1, 3)[:, [0, 2, 1]].reshape(-1).astype(np.int32)
        result = CorridorSurfaceMeshResult(
            design_id=req.design_id,
            code=req.code,
            revision=build.corridor.revision or 0,
            stale=stale,
            chunk_count=count,
            chunks=tuple(infos),
        )
        reply = msgspec.to_builtins(result)
        size = frame_size(reply, blobs, method="corridor.surface_mesh")
        if size > MAX_FRAME_BYTES:
            message = _surface_too_large(req.code, req.chunk_index, max(plan.keys, default=-1) + 1, size)
            raise ProtocolError(ErrorCode.BAD_PARAMS, message)
        return reply, blobs

    return await _offload(session, work)


def _surface_too_large(code: str, chunk_index: int | None, count: int, size: int) -> str:
    limit = f"more than the limit of {MAX_FRAME_BYTES} bytes"
    if chunk_index is None:
        return (
            f"the whole surface '{code}' would need {size} bytes, {limit}; "
            f"request it a chunk at a time, chunk_index 0 to {count - 1}"
        )
    return f"chunk {chunk_index} of the surface '{code}' would need {size} bytes, {limit}"


def handle_corridor_volumes(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    """The volumes of the built corridor, per region and in total (contract 4). Read-only."""
    project = _require_project(session)
    req = _convert(params, CorridorVolumesParams)
    if not (math.isfinite(req.bin_m) and MIN_BIN_M <= req.bin_m <= MAX_BIN_M):
        raise ProtocolError(
            ErrorCode.BAD_PARAMS, f"bin_m must be {MIN_BIN_M:g} to {MAX_BIN_M:g} m, got {req.bin_m}"
        )
    entry = design_commands.entry_of(project, req.design_id)
    build = corridor_sections.built(project, req.design_id)
    corridor = build.corridor
    result = CorridorVolumesResult(
        design_id=req.design_id,
        revision=corridor.revision or 0,
        stale=corridor_sections.is_stale(project, entry, build),
        stale_reason=corridor_sections.ground_note(project),
        section_count=len(corridor.sections),
        station_start=float(corridor.sections[0].station),
        station_end=float(corridor.sections[-1].station),
        volumes=corridor_sections.volumes_dto(corridor.volumes),
        bin_m=req.bin_m,
        bins=corridor_sections.bins_dto(corridor, req.bin_m),
    )
    return msgspec.to_builtins(result), {}


# --- alignment.ground_profile (T-137, Part A) ------------------------------------------------------------

GROUND_PROFILE_MIN_SPACING_M = 1.0
GROUND_PROFILE_MAX_SPACING_M = 100.0


def _formation_template(dto: FormationTemplateDTO | None) -> FormationTemplate:
    if dto is None:
        return FormationTemplate()
    try:
        return FormationTemplate(
            formation_width_m=dto.formation_width_m,
            formation_depth_m=dto.formation_depth_m,
            cut_slope=dto.cut_slope,
            fill_slope=dto.fill_slope,
            sample_spacing_m=dto.sample_spacing_m,
            max_half_width_m=dto.max_half_width_m,
        )
    except ValueError as exc:
        raise ProtocolError(ErrorCode.BAD_PARAMS, str(exc)) from exc


def _template_dto(template: FormationTemplate) -> FormationTemplateDTO:
    """The effective template as the wire struct, defaults included (echoed in the result)."""
    return FormationTemplateDTO(
        formation_width_m=template.formation_width_m,
        formation_depth_m=template.formation_depth_m,
        cut_slope=template.cut_slope,
        fill_slope=template.fill_slope,
        sample_spacing_m=template.sample_spacing_m,
        max_half_width_m=template.max_half_width_m,
    )


def _profile_stations(alignment, req: GroundProfileParams) -> np.ndarray:
    """The round-chainage stations from `station_from` to `station_to` at `spacing_m`, from the domain
    `station_grid`."""
    if not (
        math.isfinite(req.spacing_m)
        and GROUND_PROFILE_MIN_SPACING_M <= req.spacing_m <= GROUND_PROFILE_MAX_SPACING_M
    ):
        raise ProtocolError(
            ErrorCode.BAD_PARAMS,
            f"spacing_m must be between {GROUND_PROFILE_MIN_SPACING_M:g} and "
            f"{GROUND_PROFILE_MAX_SPACING_M:g} m, got {req.spacing_m}",
        )
    start = alignment.station_start if req.station_from is None else req.station_from
    end = alignment.station_end if req.station_to is None else req.station_to
    if not (math.isfinite(start) and math.isfinite(end) and start < end):
        raise ProtocolError(
            ErrorCode.BAD_PARAMS, f"station_from must be below station_to, got {start} and {end}"
        )
    if start < alignment.station_start or end > alignment.station_end:
        raise ProtocolError(
            ErrorCode.BAD_PARAMS,
            f"stations must lie in the alignment, from {alignment.station_start} to {alignment.station_end}",
        )
    return station_grid(start, end, req.spacing_m)


FLAG_SURFACE_MODEL = 8  # bit 8 (F57): with flag 1, a surface model covers the centreline; earthworks skip it


def _surface_model_marks(
    stack: TerrainStack, alignment, stations: np.ndarray, profile: GroundProfile
) -> tuple[np.ndarray, np.ndarray]:
    """The profile's `source` and `flags`, with each flag-1 station under which a surface model answers at
    the centreline given flag 8 and that surface model's index.
    The areas and volumes stay those of flag 1: the earthworks sampled bare ground only (F57)."""
    source = profile.source.copy()
    flags = profile.flags.copy()
    model = np.asarray(stack.surface_model, dtype=bool)
    gap = np.nonzero(flags & FLAG_NO_GROUND)[0]
    if gap.size == 0 or not model.any():
        return source, flags
    centre_e, centre_n, _across_e, _across_n, _rail_h = section_line(alignment, stations[gap])
    heights, index = stack.heights_and_source(centre_e, centre_n)
    covered = np.isfinite(heights) & (index >= 0)
    covered[covered] = model[index[covered]]
    rows = gap[covered]
    flags[rows] |= FLAG_SURFACE_MODEL
    source[rows] = index[covered]
    return source, flags


def _with_corridor(profile: GroundProfile, build: corridor_sections.CorridorBuild) -> GroundProfile:
    """The profile's cut and fill from the design's built corridor when it covers the profile's stations
    (contract 7); else the template's, as before."""
    stations, cut, fill, missing = corridor_sections.profile_areas(build.corridor)
    try:
        sections = build.corridor.sections
        ends = (swept_areas(sections, "cut_area"), swept_areas(sections, "fill_area"))
        return with_corridor_areas(profile, stations, cut, fill, missing, *ends)
    except ValueError:
        return profile


def _without_earthworks(profile: GroundProfile) -> GroundProfile:
    """The profile with its ground line and no cut or fill, as over no ground (T-302)."""
    none = np.zeros(len(profile.station))
    unmeasured = np.ones(len(profile.station), dtype=bool)
    return replace(with_corridor_areas(profile, profile.station, none, none, unmeasured), basis=profile.basis)


async def handle_alignment_ground_profile(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    """Read-only, off the event loop.
    The terrain stack is the analysis surface of the revision current when the request was ordered
    (`_ensure_terrain`); the sampling runs in a worker thread (ADR 0003 addendum).
    The work budget is checked before the terrain is built or queried.
    Earthworks sample bare ground only; a station that only a surface model covers is flag 1 with flag 8
    (F57)."""
    project = _require_project(session)
    req = _convert(params, GroundProfileParams)
    alignment = _alignment_of(project, req.alignment_id)
    stations = _profile_stations(alignment, req)
    template = _formation_template(req.template)
    try:
        check_work_budget(len(stations), template)
    except ValueError as exc:
        raise ProtocolError(ErrorCode.BAD_PARAMS, str(exc)) from exc
    cache = await _ensure_terrain(session, project)
    stack = cache.stack
    attributions = {
        source_id: project.sources[source_id].dataset.attribution
        for source_id in cache.source_ids
        if source_id in project.sources
    }
    source_names = tuple(
        project.sources[source_id].dataset.name if source_id in project.sources else source_id
        for source_id in cache.source_ids
    )
    warnings = _rendered_warnings(project, cache)
    missing = corridor_sections.ground_note(project)  # T-302: the line is drawn, no volume is computed
    if missing is not None:
        warnings = (missing.message, *warnings)
    build = corridor_sections.current(project, req.alignment_id)
    bare = corridor_sections.known_ground(project, stack)
    placed = structure_views.placed_on(project, req.alignment_id, bare)  # T-195: a design's structures

    def work() -> HandlerResult:
        profile = ground_profile(
            alignment, lambda e, n: stack.heights_and_source(e, n, bare_ground=True), stations, template
        )
        if build is not None:
            profile = _with_corridor(profile, build)
        if missing is not None:
            profile = _without_earthworks(profile)
        profile = with_structures(profile, structure_views.cleared_ranges(placed))
        source, flags = _surface_model_marks(stack, alignment, stations, profile)
        blobs = {
            "station": profile.station,
            "rail_h": profile.rail_h,
            "ground_h": profile.ground_h,
            "source": np.where(source < 0, 255, source).astype(np.uint8),
            "cut_area": profile.cut_area,
            "fill_area": profile.fill_area,
            "flags": flags,
        }
        result = GroundProfileResult(
            alignment_id=req.alignment_id,
            row_count=len(stations),
            station_start=float(stations[0]),
            station_end=float(stations[-1]),
            cut_volume_m3=profile.cut_volume_m3,
            fill_volume_m3=profile.fill_volume_m3,
            no_ground_spans=profile.no_ground_spans,
            terrain_revision=cache.revision,
            template=_template_dto(template),
            source_ids=cache.source_ids,
            source_names=source_names,
            attributions=attributions,
            warnings=warnings,
            basis=profile.basis,
            structures=structure_views.profile_rows(placed, bare),
        )
        return msgspec.to_builtins(result), blobs

    return await _offload(session, work)


# --- alignment.bands (T-175) -----------------------------------------------------------------------------


async def handle_alignment_bands(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    """Read-only, off the event loop. The bands of an imported alignment or a design (`design_views.bands`);
    the ground under each tick is sampled on the terrain stack current when the request was ordered, bare
    ground only, at the centreline, as `alignment.ground_profile` samples it."""
    project = _require_project(session)
    req = _convert(params, AlignmentBandsParams)
    alignment = _alignment_of(project, req.alignment_id)
    entry = design_commands.active_entry(project, req.alignment_id)
    evaluation = (
        evaluation_of(project.evaluations, req.alignment_id, entry.design)
        if entry is not None and req.alignment_id not in project.alignments
        else None
    )
    held = project.alignments.get(req.alignment_id)
    breaks = held.chainage_breaks if held is not None else ()
    revision = project.revision
    cache = await _ensure_terrain(session, project)
    stack = cache.stack
    structure_rows = structure_views.band_rows(project, req.alignment_id)  # T-195: the Structures row

    def work() -> HandlerResult:
        try:
            result = design_views.bands(
                req.alignment_id,
                alignment,
                evaluation,
                req.station_from,
                req.station_to,
                lambda e, n: stack.heights_and_source(e, n, bare_ground=True),
                revision,
                cache.revision,
                breaks,
            )
        except ValueError as exc:
            raise ProtocolError(ErrorCode.BAD_PARAMS, str(exc)) from exc
        shown = structure_views.in_range(structure_rows, result.station_from, result.station_to)
        return msgspec.to_builtins(msgspec.structs.replace(result, structures=shown)), {}

    return await _offload(session, work)


@commands.command(
    "alignment.update",
    AlignmentUpdateParams,
    lambda req: "Rename alignment" if req.name is not None else "Set alignment profile",
)
def _alignment_update(session: Session, project: ProjectState, req: AlignmentUpdateParams) -> CommandOutcome:
    """A name or the idealised flag of an alignment (T-157). Nothing geometric changes: the alignment's
    frames and track mesh are the same before and after. The entry is changed in place, so the name is checked
    before the first assignment (review decision 8). The row group is the alignment's entity (T-166 B1)."""
    entry = project.alignments.get(req.alignment_id)
    if entry is None:
        raise ProtocolError(ErrorCode.NOT_FOUND, f"unknown alignment_id '{req.alignment_id}'")
    if req.name is None and req.profile_idealised is None:
        raise ProtocolError(ErrorCode.BAD_PARAMS, "nothing to change: give at least one field")
    name = None if req.name is None else _checked_text(req.name, "name", minimum=1, maximum=120, visible=True)
    # The first change: the name has passed its checks, so nothing below can refuse (review decision 8).
    if name is not None:
        entry.alignment = replace(entry.alignment, name=name)
    if req.profile_idealised is not None:
        entry.profile_idealised = req.profile_idealised
    return msgspec.to_builtins(_alignment_summary(req.alignment_id, entry)), frozenset(
        {(commands.ENTITY, req.alignment_id)}
    )


# --- terrain display tiles (T-132) -----------------------------------------------------------------------

MAX_LISTED_TILES = 5000  # about 140-170 bytes each as JSON: keeps a `terrain.tiles` answer under 1 MB


def _source_coverage(coverage, bounds: tuple[float, float, float, float]):
    """The area a source is expected to cover: its clip polygon cut to the extent of its data, else that
    extent. None when the clip and the data do not meet."""
    if coverage is None:
        return bounds
    from shapely import box

    area = coverage.intersection(box(*bounds))
    return None if area.is_empty else area


def _clip_test(coverage):
    """A source's clip polygon as the `inside(e, n)` callable that `tin_from_points` expects; None when the
    source was imported without a clip."""
    if coverage is None:
        return None
    from shapely import intersects_xy

    def inside(e: np.ndarray, n: np.ndarray) -> np.ndarray:
        return intersects_xy(coverage, e, n)

    return inside


def _terrain_snapshot(project: ProjectState) -> tuple[tuple, ...]:
    return _terrain_snapshot_of(project.sources)


def _terrain_snapshot_of(sources: Mapping[str, SourceEntry]) -> tuple[tuple, ...]:
    """`(source_id, name, payloads, clip polygon, resolution_m, recency, from_provider, surface_model)` of
    each terrain source, oldest first: what a worker thread builds from, taken on the event loop so an import
    cannot change the dicts under it.
    `recency` is the import order; precedence is decided from it, the resolution and `from_provider` in
    `_build_terrain` (T-133, ADR 0009 decision 6).
    `surface_model` is the dataset's setting (F57)."""
    snapshot = []
    for recency, (source_id, entry) in enumerate(sources.items()):
        if entry.dataset.kind != SourceKind.TERRAIN or not entry.available or not entry.shown:
            continue  # unavailable (T-145, A2) and hidden (T-157) sources stay out of the stack
        payloads = [
            entry.payloads[o.id]
            for o in entry.dataset.objects
            if isinstance(entry.payloads.get(o.id), (TerrainPoints, TerrainGrid, TerrainTin))
        ]
        if payloads:
            from_provider = isinstance(entry.dataset.origin, ProviderOrigin)
            snapshot.append(
                (
                    source_id,
                    entry.dataset.name,
                    payloads,
                    entry.coverage,
                    entry.resolution_m,
                    recency,
                    from_provider,
                    entry.dataset.settings.surface_model,
                )
            )
    return tuple(snapshot)


SEAM_SPACING_M = 10.0  # distance between the points that sample a seam
MAX_SEAM_POINTS = 4000  # per source: a long boundary is sampled more sparsely, not more often


def _seam_points(area, resolution_m: float | None) -> np.ndarray | None:
    """Points along the boundary of a source's coverage, a little inside it (twice its resolution, so the
    source has data there): where it meets the sources below it.
    None when the coverage is too thin."""
    import shapely

    geometry = shapely.box(*area) if isinstance(area, tuple) else area
    inset = max(2.0 * (resolution_m or 1.0), 1.0)
    inner = geometry.buffer(-inset)
    if inner.is_empty:
        return None
    parts = [part for part in shapely.get_parts(inner.boundary) if part.length > 0.0]
    total = sum(part.length for part in parts)
    if total <= 0.0:
        return None
    spacing = max(SEAM_SPACING_M, total / MAX_SEAM_POINTS)
    found = []
    for part in parts:
        count = max(2, int(part.length / spacing))
        distances = np.linspace(0.0, part.length, count, endpoint=False)
        found.append(shapely.get_coordinates(shapely.line_interpolate_point(part, distances)))
    return np.vstack(found)


def _seam_warnings(
    stack: TerrainStack, names: dict[str, str], resolutions: dict[str, float | None], areas
) -> list[SourceWarning]:
    """For each source and each source below it: the height step along the boundary of the upper one's
    coverage, where both have data (mean and 95th percentile of the absolute difference).
    The tiles are not blended (Phase 1); this tells a user how large the step they will see is."""
    out: list[SourceWarning] = []
    ids = stack.source_ids
    for upper, upper_id in enumerate(ids):
        area = areas.get(upper_id)
        points = None if area is None else _seam_points(area, resolutions.get(upper_id))
        if points is None:
            continue
        upper_h = stack.surfaces[upper].heights(points[:, 0], points[:, 1])
        for lower in range(upper + 1, len(ids)):
            lower_h = stack.surfaces[lower].heights(points[:, 0], points[:, 1])
            both = np.isfinite(upper_h) & np.isfinite(lower_h)
            if not both.any():
                continue
            step = np.abs(upper_h[both] - lower_h[both])
            template = (
                "seam between '{0}' and '{1}' (heights are not blended): |dH| mean "
                f"{step.mean():.2f} m, 95th percentile {np.percentile(step, 95):.2f} m "
                f"over {int(both.sum())} points along the boundary of '{{0}}'"
            )
            out.append(SourceWarning(template, (upper_id, ids[lower]), (names[upper_id], names[ids[lower]])))
    return out


def _build_terrain(snapshot) -> tuple[TerrainStack, tuple, tuple[SourceWarning, ...]]:
    """Blocking: the stack, per-source coverage and warnings.
    A source that cannot be triangulated is skipped with a warning.
    A source's point triangles are cut to its import clip (centroid test) and to edges of at most 30 m.
    The surfaces are ordered by declared resolution, finest first; within a resolution band a user's own file
    comes before a provider, then the newest import (`stack_from_sources`).
    The height step at each seam between two sources is reported.
    Runs in a worker thread (the triangulation releases the GIL)."""
    sources: list[StackSource] = []
    coverage = []
    warnings: list[SourceWarning] = []
    names: dict[str, str] = {}
    resolutions: dict[str, float | None] = {}
    areas: dict[str, object | None] = {}
    for source_id, name, payloads, clip, resolution, recency, from_provider, surface_model in snapshot:
        try:
            surface = surface_for_source(payloads, inside=_clip_test(clip))
        except ValueError as exc:
            reason = str(exc).replace("{", "{{").replace("}", "}}")  # the reason is text, never a template
            warnings.append(SourceWarning(f"terrain source '{{0}}' skipped: {reason}", (source_id,), (name,)))
            continue
        if resolution is None:
            resolution = source_resolution_m(payloads)  # a source that was set without an import
        sources.append(StackSource(source_id, surface, resolution, recency, from_provider, surface_model))
        names[source_id], resolutions[source_id] = name, resolution
        area = _source_coverage(clip, surface.bounds())
        areas[source_id] = area
        if area is not None:
            coverage.append(area)
    stack = stack_from_sources(sources)
    stack.warm_up()  # the locators are built here, once, not by several baking threads at their first query
    warnings.extend(_seam_warnings(stack, names, resolutions, areas))
    return stack, tuple(coverage), tuple(warnings)


async def _build_into(session: Session, project: ProjectState, cache: TerrainCache, snapshot) -> None:
    try:
        async with project.terrain_build_lock:  # one Qhull at a time, so a superseded build is not doubled
            async with session.gate:
                stack, coverage, warnings = await asyncio.to_thread(_build_terrain, snapshot)
    except BaseException:
        cache.build = None
        raise
    # `cache` is this revision's own object: if the sources changed meanwhile it is no longer the project's
    # current cache, so filling it cannot make stale data current.
    cache.stack, cache.coverage, cache.warnings = stack, coverage, warnings
    cache.source_ids = stack.source_ids


def _rendered_warnings(project: ProjectState, cache: TerrainCache) -> tuple[str, ...]:
    """The terrain build's warnings with each source's current name (T-157): a rename shows at once, and the
    text of an unchanged name is what the build wrote."""
    names = {source_id: entry.dataset.name for source_id, entry in project.sources.items()}
    return tuple(warning.render(names) for warning in cache.warnings)


async def _ensure_terrain(session: Session, project: ProjectState) -> TerrainCache:
    """The terrain cache current when the request was ordered, with its stack built off the event loop.
    The answer is for that revision even if an import supersedes it while it builds (the client then fetches
    with the old revision, gets `E_NOT_FOUND` and lists again).
    Concurrent callers for one revision share one build, and builds are serialised per project."""
    cache = project.terrain_cache()
    if cache.stack is None:
        if cache.build is None:
            snapshot = _terrain_snapshot(project)  # taken now, before any await
            cache.build = asyncio.ensure_future(_build_into(session, project, cache, snapshot))
            cache.build.add_done_callback(lambda f: f.cancelled() or f.exception())
        try:
            await asyncio.shield(cache.build)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            raise ProtocolError(
                ErrorCode.INTERNAL, f"terrain build failed: {type(exc).__name__}: {exc}"
            ) from exc
    return cache


async def _bake(session: Session, cache: TerrainCache, level: int, ix: int, iy: int) -> TerrainTile:
    """The tile, from the cache or baked in a worker thread.
    Concurrent requests for one tile of one revision share one bake."""
    tile = cache.get_tile(level, ix, iy)
    if tile is not None:
        return tile
    key = (level, ix, iy)
    future = cache.baking.get(key)
    if future is None:
        future = asyncio.ensure_future(_bake_into(session, cache, level, ix, iy))
        cache.baking[key] = future
        future.add_done_callback(lambda f: f.cancelled() or f.exception())
    return await asyncio.shield(future)


async def _bake_into(session: Session, cache: TerrainCache, level: int, ix: int, iy: int) -> TerrainTile:
    key = (level, ix, iy)
    try:
        async with session.gate:
            tile = await asyncio.to_thread(bake_tile, cache.stack, level, ix, iy)
        cache.put_tile(tile)
        return tile
    finally:
        cache.baking.pop(key, None)


def _level_keys(cache: TerrainCache, level: int) -> tuple[tuple[int, int], ...]:
    keys = cache.level_keys.get(level)
    if keys is None:
        keys = tuple(tiles_for_coverage(level, cache.coverage))
        cache.level_keys[level] = keys
    return keys


def _tile_origin_godot(base: BasePoint, origin: tuple[float, float, float]) -> tuple[float, float, float]:
    x, y, z = points_to_godot(np.array([origin], dtype=np.float64), base, dtype=np.float64)[0]
    return (float(x), float(y), float(z))


def _level(raw: int) -> int:
    try:
        return check_level(raw)
    except ValueError as exc:
        raise ProtocolError(ErrorCode.BAD_PARAMS, str(exc)) from exc


async def handle_terrain_tiles(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = _require_project(session)
    req = _convert(params, TerrainTilesParams)
    level = _level(req.level)
    base = project.base_point or BasePoint(0.0, 0.0, 0.0)  # as of this request's place in the order
    cache = await _ensure_terrain(session, project)
    keys = _level_keys(cache, level)
    if len(keys) > MAX_LISTED_TILES:
        raise ProtocolError(
            ErrorCode.BAD_PARAMS,
            f"level {level} has {len(keys)} tiles, more than the {MAX_LISTED_TILES} one answer lists; "
            "ask for a coarser level",
        )
    # tile_origin and valid_fraction come from the baked heights, so the first listing of a level bakes all
    # of its tiles (about 10 ms each at L0 for Kralupy), in worker threads; the metadata is kept for the
    # revision.
    missing = [key for key in keys if (level, *key) not in cache.meta]
    if missing:
        results = await asyncio.gather(
            *(_bake(session, cache, level, ix, iy) for ix, iy in missing), return_exceptions=True
        )
        for result in results:
            if isinstance(result, BaseException):
                raise result
    infos = []
    for ix, iy in keys:
        origin, valid_fraction = cache.meta[(level, ix, iy)]
        infos.append(
            TerrainTileInfo(
                level=level,
                ix=ix,
                iy=iy,
                edge_m=tile_edge(level),
                tile_origin=_tile_origin_godot(base, origin),
                valid_fraction=valid_fraction,
            )
        )
    result = TerrainTilesResult(
        level=level,
        revision=cache.revision,
        tiles=tuple(infos),
        warnings=_rendered_warnings(project, cache),
        source_ids=cache.source_ids,
    )
    return msgspec.to_builtins(result), {}


async def handle_terrain_tile(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = _require_project(session)
    req = _convert(params, TerrainTileParams)
    level = _level(req.level)
    base = project.base_point or BasePoint(0.0, 0.0, 0.0)
    stale = ProtocolError(
        ErrorCode.NOT_FOUND, f"terrain revision {req.revision} is out of date; list the tiles again"
    )
    if req.revision != project.terrain_cache().revision:  # no build for a request that is already stale
        raise stale
    cache = await _ensure_terrain(session, project)
    if req.revision != cache.revision:
        raise stale
    if (req.ix, req.iy) not in set(_level_keys(cache, level)):
        raise ProtocolError(ErrorCode.NOT_FOUND, f"no terrain tile {level}/{req.ix}/{req.iy}")
    tile = await _bake(session, cache, level, req.ix, req.iy)
    result = TerrainTileResult(
        level=tile.level,
        ix=tile.ix,
        iy=tile.iy,
        edge_m=tile.edge_m,
        tile_origin=_tile_origin_godot(base, tile.origin),
        valid_fraction=tile.valid_fraction,
        revision=cache.revision,
        source_ids=cache.source_ids,
    )
    return msgspec.to_builtins(result), {"heights": tile.heights, "source_index": tile.source_index}


# --- context tiles (T-150, Part A) ------------------------------------------------------------------------


def _context_kind(raw: str) -> SourceKind:
    kind = _source_kind(raw)
    if kind not in CONTEXT_OBJECT_KINDS:
        raise ProtocolError(
            ErrorCode.BAD_PARAMS, f"'{raw}' is not a context kind (buildings, vegetation, water or models)"
        )
    return kind


def _index_stamp(cache: ContextCache) -> tuple:
    """The terrain revision and the base point of the cache's fingerprint: what every tile's digest covers
    besides its own features (T-155, decision 5). The rest of the fingerprint is per source, and each tile
    covers its own."""
    return cache.fingerprint[:2]


async def _context_index(session: Session, project: ProjectState, cache: ContextCache) -> ContextIndex:
    """The tile index of the project's fingerprint, built once. A large index is built in a worker thread, and
    concurrent requests share that build (T-150, F6)."""
    if cache.index is not None:
        return cache.index
    if cache.indexing is None:
        entries = list(project.sources.items())
        features = sum(
            len(entry.dataset.objects) for _, entry in entries if entry.dataset.kind in CONTEXT_OBJECT_KINDS
        )
        if features <= INDEX_OFF_LOOP_FEATURES:
            cache.index = build_index(entries, _index_stamp(cache))
            return cache.index
        cache.indexing = asyncio.ensure_future(_build_index(session, cache, entries))
        cache.indexing.add_done_callback(lambda f: f.cancelled() or f.exception())
    try:
        return await asyncio.shield(cache.indexing)
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        raise ProtocolError(ErrorCode.INTERNAL, f"context index failed: {type(exc).__name__}: {exc}") from exc


async def _build_index(session: Session, cache: ContextCache, entries: list) -> ContextIndex:
    try:
        async with session.gate:
            index = await asyncio.to_thread(build_index, entries, _index_stamp(cache))
        cache.index = index
        return index
    finally:
        cache.indexing = None


async def handle_context_tiles(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = _require_project(session)
    req = _convert(params, ContextTilesParams)
    kind = None if req.kind is None else _context_kind(req.kind)
    cache = project.context_cache()
    index = await _context_index(session, project, cache)
    token = alignment_token(
        project.alignment_stamp()
    )  # read after the index, with no await before the listing
    tiles = tuple(
        ContextTileInfo(
            tx=tx,
            ty=ty,
            kind=item_kind,
            features=len(index.tiles[(item_kind, tx, ty)].features),
            vertices=index.tiles[(item_kind, tx, ty)].vertices,
            digest=listed_digest(index.tiles[(item_kind, tx, ty)].digest, item_kind, token),
            origin=index.tiles[(item_kind, tx, ty)].origin,
            extent=index.tiles[(item_kind, tx, ty)].extent,
            edge_m=tile_edge(0),
        )
        for item_kind, tx, ty in index.listed(None if kind is None else kind.value)
    )
    return msgspec.to_builtins(ContextTilesResult(tiles=tiles)), {}


async def _drape(
    session: Session,
    cache,
    key: tuple[str, int, int],
    features: list[ContextFeature],
    stack,
    base: BasePoint,
) -> DrapedTile:
    """The draped tile, from the cache or draped in a worker thread. Concurrent requests for one tile share
    one drape."""
    tile = cache.get_tile(key)
    if tile is not None:
        return tile
    future = cache.baking.get(key)
    if future is None:
        future = asyncio.ensure_future(_drape_into(session, cache, key, features, stack, base))
        cache.baking[key] = future
        future.add_done_callback(lambda f: f.cancelled() or f.exception())
    try:
        return await asyncio.shield(future)
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        raise ProtocolError(ErrorCode.INTERNAL, f"context drape failed: {type(exc).__name__}: {exc}") from exc


async def _drape_into(
    session: Session, cache, key: tuple[str, int, int], features: list[ContextFeature], stack, base: BasePoint
) -> DrapedTile:
    try:
        async with session.gate:
            tile = await asyncio.to_thread(drape_tile, features, stack, base, key[1], key[2])
        cache.put_tile(key, tile)
        return tile
    finally:
        cache.baking.pop(key, None)


async def handle_context_tile(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = _require_project(session)
    req = _convert(params, ContextTileParams)
    kind = _context_kind(req.kind)
    refuse_draped_models(kind)
    base = project.base_point or BasePoint(0.0, 0.0, 0.0)  # as of this request's place in the order
    cache = project.context_cache()
    index = await _context_index(session, project, cache)
    key = (kind.value, req.tx, req.ty)
    entry = index.tiles.get(key)
    features = entry.features if entry is not None else ()
    name = f"context tile {kind.value} {req.tx}/{req.ty}"
    estimate = entry.estimate if entry is not None else 0
    if estimate > MAX_FRAME_BYTES:
        raise ProtocolError(
            ErrorCode.BAD_PARAMS,
            f"{name} would need {estimate} bytes, more than the limit of {MAX_FRAME_BYTES} bytes (15 MiB); "
            "the source is too dense for one tile",
        )
    tile = cache.get_tile(key)
    if tile is None:
        terrain = await _ensure_terrain(session, project)
        tile = await _drape(session, cache, key, list(features), terrain.stack, base)
    infos = tuple(
        ContextFeatureInfo(
            id=entry.ids[index],
            source_id=entry.source_ids[index],
            subclass=feature.subclass,
            geometry=feature.geometry.value,
            parts=len(feature.parts),
            polygons=len(feature.polygons),
            draped=tile.draped[index],
        )
        for index, feature in enumerate(features)
    )
    result = msgspec.to_builtins(
        ContextTileResult(kind=kind.value, tx=req.tx, ty=req.ty, origin=tile.origin, features=infos)
    )
    blobs = {
        "xyz": tile.xyz,
        "part_offsets": tile.part_offsets,
        "polygon_offsets": tile.polygon_offsets,
        "feature_offsets": tile.feature_offsets,
    }
    size = frame_size(result, blobs)
    if size > MAX_FRAME_BYTES:
        raise ProtocolError(
            ErrorCode.BAD_PARAMS,
            f"{name} would need {size} bytes, more than the limit of {MAX_FRAME_BYTES} bytes (15 MiB); "
            "the source is too dense for one tile",
        )
    return result, blobs


# --- base map (T-183, Part A) -------------------------------------------------------------------------------


def _basemap_entry(project: ProjectState, source_id: str) -> SourceEntry:
    entry = _source_entry(project, source_id)
    if entry.dataset.kind != SourceKind.BASEMAP:
        raise ProtocolError(ErrorCode.BAD_PARAMS, f"'{source_id}' is not a base map")
    if not entry.available:
        raise ProtocolError(
            ErrorCode.BAD_PARAMS, f"'{entry.dataset.name}' is not available: its file is missing"
        )
    return entry


def _basemap_layers(entry: SourceEntry) -> tuple[BaseMapLayerInfo, ...]:
    """The DXF layers of a base map, by name, with the primitives each holds and whether it is hidden."""
    if entry.dataset.kind != SourceKind.BASEMAP:
        return ()
    payloads = list(entry.payloads.values())
    counts = layer_counts(payloads)
    hidden = set(entry.dataset.settings.hidden_layers)
    return tuple(
        BaseMapLayerInfo(
            name=layer.name,
            colour=layer.colour,
            count=counts.get(layer.name, 0),
            hidden=layer.name in hidden,
        )
        for layer in layer_table(payloads)
    )


async def _basemap_tiles(session: Session, project: ProjectState, entry: SourceEntry) -> BaseMapTiles:
    """The tiles of a base map, built for the terrain revision, the base point and this entry, and kept on the
    entry until one of them changes. The build runs off the event loop under the session's gate."""
    has_terrain = any(
        other.dataset.kind == SourceKind.TERRAIN and other.available and other.shown
        for other in project.sources.values()
    )
    base = project.base_point or BasePoint(0.0, 0.0, 0.0)
    terrain = await _ensure_terrain(session, project) if has_terrain else None
    revision = terrain.revision if terrain is not None else None
    key = (revision, (base.easting, base.northing, base.height), entry.generation)
    if entry.basemap_cache is not None and entry.basemap_cache[0] == key:
        return entry.basemap_cache[1]
    payloads = list(entry.payloads.values())
    stack = terrain.stack if terrain is not None else None
    async with session.gate:
        tiles = await asyncio.to_thread(build_tiles, payloads, entry.dataset.settings, stack, base)
    entry.basemap_cache = (key, tiles)
    return tiles


def _cat(parts: list[np.ndarray], dtype: Any, width: int | None) -> np.ndarray:
    if not parts:
        return np.zeros((0,) if width is None else (0, width), dtype=dtype)
    joined = np.vstack(parts) if width is not None else np.concatenate(parts)
    return np.ascontiguousarray(joined, dtype=dtype)


def _basemap_page(
    entry: SourceEntry, tiles: BaseMapTiles, keys: list[tuple[int, int]], next_offset: int | None
) -> tuple[dict[str, Any], dict[str, np.ndarray]]:
    """One page of a base map: the named tiles, in order, as a reply and its blobs."""
    infos: list[BaseMapTileInfo] = []
    line_xyz: list[np.ndarray] = []
    line_rgba: list[np.ndarray] = []
    segments: list[np.ndarray] = []
    segment_layer: list[np.ndarray] = []
    point_xyz: list[np.ndarray] = []
    point_rgba: list[np.ndarray] = []
    point_layer: list[np.ndarray] = []
    text_xyz: list[np.ndarray] = []
    text_rgba: list[np.ndarray] = []
    text_layer: list[np.ndarray] = []
    text_height: list[np.ndarray] = []
    text_rotation: list[np.ndarray] = []
    vertices = segs = points = texts = 0
    for key in keys:
        tile = tiles.tiles[key]
        infos.append(
            BaseMapTileInfo(
                tx=tile.tx,
                ty=tile.ty,
                origin=tile.origin,
                vertex_start=vertices,
                vertex_count=len(tile.line_xyz),
                segment_start=segs,
                segment_count=len(tile.segments),
                point_start=points,
                point_count=len(tile.point_xyz),
                text_start=texts,
                text_count=len(tile.text_xyz),
                texts=tile.strings,
            )
        )
        line_xyz.append(tile.line_xyz)
        line_rgba.append(tile.line_rgba)
        segments.append(tile.segments + np.int32(vertices))
        segment_layer.append(tile.segment_layer)
        point_xyz.append(tile.point_xyz)
        point_rgba.append(tile.point_rgba)
        point_layer.append(tile.point_layer)
        text_xyz.append(tile.text_xyz)
        text_rgba.append(tile.text_rgba)
        text_layer.append(tile.text_layer)
        text_height.append(tile.text_height)
        text_rotation.append(tile.text_rotation)
        vertices += len(tile.line_xyz)
        segs += len(tile.segments)
        points += len(tile.point_xyz)
        texts += len(tile.text_xyz)
    blobs = {
        "line_xyz": _cat(line_xyz, np.float32, 3),
        "line_rgba": _cat(line_rgba, np.uint8, 4),
        "segments": _cat(segments, np.int32, 2),
        "segment_layer": _cat(segment_layer, np.uint16, None),
        "point_xyz": _cat(point_xyz, np.float32, 3),
        "point_rgba": _cat(point_rgba, np.uint8, 4),
        "point_layer": _cat(point_layer, np.uint16, None),
        "text_xyz": _cat(text_xyz, np.float32, 3),
        "text_rgba": _cat(text_rgba, np.uint8, 4),
        "text_layer": _cat(text_layer, np.uint16, None),
        "text_height": _cat(text_height, np.float32, None),
        "text_rotation": _cat(text_rotation, np.float32, None),
    }
    result = msgspec.to_builtins(
        BaseMapGetResult(
            source_id=entry.dataset.id,
            height_mode=tiles.height_mode,
            layers=_basemap_layers(entry),
            tiles=tuple(infos),
            warnings=tiles.warnings,
            total_tiles=len(tiles.order),
            next_offset=next_offset,
        )
    )
    return result, blobs


async def handle_basemap_get(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = _require_project(session)
    req = _convert(params, BaseMapGetParams)
    if req.offset < 0:
        raise ProtocolError(ErrorCode.BAD_PARAMS, "offset must not be negative")
    if not BASEMAP_MIN_PAGE_BYTES <= req.max_bytes <= MAX_FRAME_BYTES:
        raise ProtocolError(
            ErrorCode.BAD_PARAMS,
            f"max_bytes must lie between {BASEMAP_MIN_PAGE_BYTES} and {MAX_FRAME_BYTES} bytes",
        )
    entry = _basemap_entry(project, req.source_id)
    tiles = await _basemap_tiles(session, project, entry)
    total = len(tiles.order)
    if req.offset > total:
        raise ProtocolError(
            ErrorCode.BAD_PARAMS, f"offset {req.offset} is past the {total} tiles of the base map"
        )
    empty, _ = _basemap_page(entry, tiles, [], None)
    budget = req.max_bytes - frame_size(empty, {})
    costs = {key: tiles.tiles[key].nbytes + BASEMAP_TILE_SLACK for key in tiles.order}
    keys, next_offset = select_page(tiles.order, costs, req.offset, budget)
    while True:
        result, blobs = _basemap_page(entry, tiles, keys, next_offset)
        size = frame_size(result, blobs)
        if size <= req.max_bytes or len(keys) == 1:
            break
        keys = keys[:-1]
        next_offset = req.offset + len(keys)
    if size > MAX_FRAME_BYTES:
        raise ProtocolError(
            ErrorCode.BAD_PARAMS,
            f"base map '{entry.dataset.name}' tile {keys[0]} would need {size} bytes, more than the limit of "
            f"{MAX_FRAME_BYTES} bytes (15 MiB); the drawing is too large for one reply",
        )
    return result, blobs


# --- context mesh (T-151, Part A) ---------------------------------------------------------------------------


def _bake_mesh(
    kind: SourceKind,
    builder: Any,
    items: list[ContextItem],
    stack: TerrainStack,
    base: BasePoint,
    tx: int,
    ty: int,
    alignments: list[Alignment],
    settings: dict[str, ImportSettings],
    part: int = 0,
    parts: int = 1,
    left_out: int = 0,
) -> BakedMesh | MeshRefusal:
    """The mesh of one kind on one tile, as `context.mesh` answers it: one part of `parts` (T-246), with
    `left_out` products counted as skipped. Runs in a worker thread: the drape, the
    surface sampling and the extrusion are all in the builder, which stops past MESH_BAKE_DEADLINE_S (the
    deadline starts here, and its MeshBakeTimeout propagates). A whole frame over the limit is a refusal,
    not an error, so that it is cached like a deadline refusal."""
    deadline = time.monotonic() + MESH_BAKE_DEADLINE_S
    context = mesh_context(stack, base, tx, ty, alignments, settings, deadline=deadline)
    mesh = builder(drape_features(items, stack, base), context)
    blobs: dict[str, np.ndarray] = {}
    surfaces = []
    for surface in mesh.surfaces:
        surfaces.append(
            MeshSurfaceInfo(
                name=surface.name,
                material=surface.material,
                vertices=len(surface.positions),
                triangles=len(surface.indices) // 3,
            )
        )
        blobs[f"{surface.name}.positions"] = surface.positions
        blobs[f"{surface.name}.normals"] = surface.normals
        blobs[f"{surface.name}.indices"] = surface.indices
        blobs[f"{surface.name}.object_ranges"] = surface.object_ranges
        if surface.facade is not None:  # T-318: a building's shell
            blobs[f"{surface.name}.facade"] = surface.facade
    instances = []
    for instance_set in mesh.instances:
        instances.append(
            InstanceSetInfo(
                name=instance_set.name, model=instance_set.model, count=len(instance_set.transforms)
            )
        )
        blobs[f"{instance_set.name}.transforms"] = instance_set.transforms
        blobs[f"{instance_set.name}.object_index"] = instance_set.object_index
        blobs[f"{instance_set.name}.set"] = instance_set.sets()
    result = ContextMeshResult(
        kind=kind.value,
        tx=tx,
        ty=ty,
        origin=context.origin,
        surfaces=tuple(surfaces),
        instances=tuple(instances),
        objects=tuple(dict(summary) for summary in mesh.objects),
        skipped=mesh.skipped + left_out,
        roofless=mesh.roofless,
        thinned=mesh.thinned,
        part=part,
        parts=parts,
    )
    body = msgspec.to_builtins(result)
    size = frame_size(body, blobs, method="context.mesh")
    if size > MAX_FRAME_BYTES:
        return MeshRefusal(
            f"context mesh {kind.value} {tx}/{ty} would need {size} bytes, more than the limit of "
            f"{MAX_FRAME_BYTES} bytes (15 MiB); the tile is too dense"
        )
    return BakedMesh(body, blobs)


def _refused(refusal: MeshRefusal) -> ProtocolError:
    return ProtocolError(ErrorCode.BAD_PARAMS, refusal.message)


async def _mesh_baked(
    session: Session, cache, key: tuple[str, int, int], name: str, bake: Callable[[], BakedMesh | MeshRefusal]
) -> BakedMesh:
    """The baked mesh, from the cache or baked in a worker thread. Concurrent requests for one mesh share one
    bake, and each of them takes its answer through the refusal check below, so a refusal of a shared bake is
    `E_BAD_PARAMS` for every request."""
    built = cache.get_tile(key)
    if built is None:
        future = cache.baking.get(key)
        if future is None:
            future = asyncio.ensure_future(_mesh_bake_into(session, cache, key, name, bake))
            cache.baking[key] = future
            future.add_done_callback(lambda f: f.cancelled() or f.exception())
        try:
            built = await asyncio.shield(future)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            raise ProtocolError(
                ErrorCode.INTERNAL, f"context mesh failed: {type(exc).__name__}: {exc}"
            ) from exc
    if isinstance(built, MeshRefusal):
        raise _refused(built)
    return built


async def _mesh_bake_into(
    session: Session, cache, key: tuple[str, int, int], name: str, bake: Callable[[], BakedMesh | MeshRefusal]
) -> BakedMesh | MeshRefusal:
    """Bakes the mesh and caches the answer: the mesh, or the refusal of a bake that overran its deadline. Any
    other failure is not cached; the baking entry is released either way, so the next request bakes again."""
    try:
        async with session.gate:
            try:
                built = await asyncio.to_thread(bake)
            except MeshBakeTimeout:
                built = MeshRefusal(
                    f"{name} took longer than {MESH_BAKE_DEADLINE_S} s to build; the file may be crafted"
                )
        cache.put_tile(key, built)
        return built
    finally:
        cache.baking.pop(key, None)


async def handle_context_mesh(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = _require_project(session)
    req = _convert(params, ContextMeshParams)
    kind = _context_kind(req.kind)
    builder = MESH_BUILDERS.get(kind)
    if builder is None:
        raise ProtocolError(ErrorCode.BAD_PARAMS, f"'{kind.value}' has no mesh builder yet")
    base = project.base_point or BasePoint(0.0, 0.0, 0.0)  # as of this request's place in the order
    cache = project.context_cache()
    # The alignments and their stamp are read together, before the cache is consulted. A kind whose mesh
    # follows the alignments (vegetation) keys its tiles by the stamp's token, so a tile baked before an
    # alignment changed is not served after it (T-152, F1). The other kinds keep their keys.
    alignments = [entry.alignment for entry in project.alignments.values()]
    token = alignment_token(project.alignment_stamp())
    mesh_name = f"mesh.{kind.value}@{token}" if kind.value in ALIGNMENT_KINDS else f"mesh.{kind.value}"
    # T-246: a dense models tile is answered in parts, each cached under its own key; part 0 keeps the key
    key = (mesh_name if req.part == 0 else f"{mesh_name}#{req.part}", req.tx, req.ty)
    name = f"context mesh {kind.value} {req.tx}/{req.ty}"
    built = cache.get_tile(key)  # the cache first: a warm answer looks up no feature and sizes nothing
    if isinstance(built, MeshRefusal):
        raise _refused(built)
    if built is None:
        index = await _context_index(session, project, cache)
        entry = index.tiles.get((kind.value, req.tx, req.ty))
        split = mesh_parts(kind, list(entry.items(kind)) if entry is not None else [])
        if not 0 <= req.part < len(split.parts):
            raise refusal(
                ErrorCode.BAD_PARAMS,
                keyed(SERVER_MESSAGES, "context.mesh_part", name=name, parts=len(split.parts), part=req.part),
            )
        items = list(split.parts[req.part])
        if len(split.parts) > 1:
            name = f"{name} part {req.part}"
        estimate = mesh_bytes_estimate([item.feature for item in items])
        if estimate > MAX_FRAME_BYTES:
            raise ProtocolError(
                ErrorCode.BAD_PARAMS,
                f"{name} could need {estimate} bytes, more than the limit of {MAX_FRAME_BYTES} bytes "
                "(15 MiB); the tile is too dense",
            )
        terrain = await _ensure_terrain(session, project)
        settings = {source_id: entry.dataset.settings for source_id, entry in project.sources.items()}
        bake = partial(
            _bake_mesh,
            kind,
            builder,
            items,
            terrain.stack,
            base,
            req.tx,
            req.ty,
            alignments,
            settings,
            part=req.part,
            parts=len(split.parts),
            left_out=split.left_out if req.part == 0 else 0,
        )
        built = await _mesh_baked(session, cache, key, name, bake)
    return built.body, built.blobs


# --- imagery display tiles (T-134, Part A) -----------------------------------------------------------------


def _notices_for(origin: object) -> tuple[str, ...]:
    """The licence notices of a source: its provider's `notices`. A file source has none."""
    if not isinstance(origin, ProviderOrigin):
        return ()
    for provider in registered_providers():
        if provider.provider_id == origin.provider_id:
            notices = getattr(provider, "notices", ())
            if isinstance(notices, str):
                notices = (notices,)
            return tuple(notices)
    return ()


def _prepare_imagery(project: ProjectState) -> ImageryCache:
    """On the event loop, with no await: the imagery cache current now, with its layers, attributions and
    notices read from the sources as they are now.
    The layers are in precedence order: finest declared resolution first, the newest import first among
    equals (the sort is stable and the sources are read newest first)."""
    imagery = project.imagery_cache()
    if imagery.layers is not None:
        return imagery
    attributions: dict[str, str] = {}
    notices: dict[str, tuple[str, ...]] = {}
    for source_id, entry in project.sources.items():
        if entry.dataset.kind in (SourceKind.TERRAIN, SourceKind.IMAGERY) and entry.shown:
            # A hidden source shows nothing in the view, so it has no attribution or notice (review 3).
            attributions[source_id] = entry.dataset.attribution
            notices[source_id] = _notices_for(entry.dataset.origin)
    layers: list[ImageryLayer] = []
    for source_id, entry in reversed(list(project.sources.items())):
        if entry.dataset.kind != SourceKind.IMAGERY or not entry.available or not entry.shown:
            continue  # a hidden imagery source takes no part in draping (T-157)
        for record in entry.dataset.objects:
            payload = entry.payloads.get(record.id)
            if payload is not None:
                layer = layer_for_payload(source_id, payload)
                if entry.dataset.settings.opacity is not None:  # T-259: the user's opacity
                    layer.opacity = entry.dataset.settings.opacity  # type: ignore[attr-defined]
                layers.append(layer)
    layers.sort(key=lambda layer: layer.resolution_m)
    imagery.layers = tuple(layers)
    imagery.attributions = attributions
    imagery.notices = notices
    return imagery


async def _ensure_imagery(session: Session, imagery: ImageryCache, terrain: TerrainCache) -> ImageryCache:
    """`imagery` with its relief ramp built off the event loop, from the stack of `terrain` (built by
    `_ensure_terrain`).
    Concurrent callers for one revision share one build."""
    if imagery.range_ready:
        return imagery
    if imagery.build is None:
        imagery.build = asyncio.ensure_future(_range_into(session, imagery, terrain.stack))
        imagery.build.add_done_callback(lambda f: f.cancelled() or f.exception())
    try:
        await asyncio.shield(imagery.build)
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        raise ProtocolError(ErrorCode.INTERNAL, f"relief ramp failed: {type(exc).__name__}: {exc}") from exc
    return imagery


async def _range_into(session: Session, imagery: ImageryCache, stack) -> None:
    try:
        async with session.gate:
            value = await asyncio.to_thread(height_range, stack)
    except BaseException:
        imagery.build = None
        raise
    imagery.heights_range = value
    imagery.range_ready = True


async def _compose(
    session: Session, imagery: ImageryCache, terrain: TerrainCache, level: int, ix: int, iy: int
) -> tuple[ImageryTile, bool]:
    """The imagery tile and whether it is complete, from the cache or composed in a worker thread.
    Concurrent requests for one tile of one revision share one composition, as `_bake` does for terrain.
    A tile is complete unless a streamed layer could not load one of its tiles; only complete tiles are
    cached."""
    tile = imagery.get_tile(level, ix, iy)
    if tile is not None:
        return tile, True
    key = (level, ix, iy)
    future = imagery.composing.get(key)
    if future is None:
        future = asyncio.ensure_future(_compose_into(session, imagery, terrain, level, ix, iy))
        imagery.composing[key] = future
        future.add_done_callback(lambda f: f.cancelled() or f.exception())
    return await asyncio.shield(future)


def _compose_blocking(
    layers: tuple[ImageryLayer, ...] | None, stack, heights_range, level: int, ix: int, iy: int
) -> tuple[ImageryTile, bool]:
    """Runs in a worker thread: the tile, and whether every streamed tile of it was loaded."""
    with tile_report() as report:
        tile = compose_tile(layers, stack, heights_range, level, ix, iy)
    return tile, report.missing == 0


def _gate_for(session: Session, layers: tuple[ImageryLayer, ...] | None) -> asyncio.Semaphore:
    """The gate a composition of `layers` passes through: `net_gate` when a layer waits for the network
    (F50), else `session.gate`.
    No layers, or none marked `network_bound`, means `session.gate`."""
    if any(getattr(layer, "network_bound", False) for layer in layers or ()):
        return session.net_gate
    return session.gate


async def _compose_into(
    session: Session, imagery: ImageryCache, terrain: TerrainCache, level: int, ix: int, iy: int
) -> tuple[ImageryTile, bool]:
    key = (level, ix, iy)
    try:
        async with _gate_for(session, imagery.layers):
            tile, complete = await asyncio.to_thread(
                _compose_blocking, imagery.layers, terrain.stack, imagery.heights_range, level, ix, iy
            )
        if complete:  # a degraded composition is answered, but not kept: the next request tries again
            imagery.put_tile(tile)
        return tile, complete
    finally:
        imagery.composing.pop(key, None)


async def handle_imagery_tiles(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = _require_project(session)
    req = _convert(params, ImageryTilesParams)
    level = _level(req.level)
    imagery = _prepare_imagery(project)  # as of this request's place in the order, as for the terrain
    terrain = await _ensure_terrain(session, project)
    imagery = await _ensure_imagery(session, imagery, terrain)
    keys = _level_keys(terrain, level)
    # a listed tile costs about 70 bytes plus 40 per imagery layer: the answer stays under 1 MB
    limit = min(MAX_LISTED_TILES, 900_000 // (70 + 40 * len(imagery.layers)))
    if len(keys) > limit:
        raise ProtocolError(
            ErrorCode.BAD_PARAMS,
            f"level {level} has {len(keys)} tiles, more than the {limit} one answer lists for "
            f"{len(imagery.layers)} imagery layers; ask for a coarser level",
        )
    tiles = []
    for ix, iy in keys:
        bounds = tile_bounds(level, ix, iy)
        covering = tuple(
            dict.fromkeys(layer.source_id for layer in imagery.layers if bounds_meet(layer.bounds(), bounds))
        )
        tiles.append(ImageryTileInfo(level=level, ix=ix, iy=iy, edge_m=tile_edge(level), source_ids=covering))
    result = ImageryTilesResult(
        level=level,
        revision=imagery.revision,
        terrain_revision=terrain.revision,
        tiles=tuple(tiles),
        attributions=dict(imagery.attributions),
        notices=dict(imagery.notices),
        **_imagery_warnings(imagery.warnings, imagery.layers),
    )
    return msgspec.to_builtins(result), {}


def _imagery_warnings(
    held: tuple[str, ...], layers: tuple[ImageryLayer, ...] | None
) -> dict[str, tuple[Any, ...]]:
    """The `warnings` and the parallel `warning_refs` of an imagery listing: the cache's own, then what the
    layers reported while they rendered, keyed where the layer keys them (T-259: an overlay out of scale)."""
    refs: list[MessageRef] = [as_ref(text) for text in held]
    for layer in layers or ():
        keyed_refs = getattr(layer, "warning_refs", None)
        if callable(keyed_refs):
            refs.extend(keyed_refs())
            continue
        collect = getattr(layer, "warning_messages", None)
        if callable(collect):
            refs.extend(as_ref(text) for text in collect())
    return {"warnings": tuple(ref.message for ref in refs), "warning_refs": tuple(refs)}


async def handle_imagery_tile(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = _require_project(session)
    req = _convert(params, ImageryTileParams)
    level = _level(req.level)
    stale = ProtocolError(
        ErrorCode.NOT_FOUND, f"imagery revision {req.revision} is out of date; list the tiles again"
    )
    imagery = _prepare_imagery(project)
    if req.revision != imagery.revision:  # no composition for a request that is already stale
        raise stale
    terrain = await _ensure_terrain(session, project)
    if (req.ix, req.iy) not in set(_level_keys(terrain, level)):
        raise ProtocolError(ErrorCode.NOT_FOUND, f"no terrain tile {level}/{req.ix}/{req.iy}")
    imagery = await _ensure_imagery(session, imagery, terrain)
    tile, complete = await _compose(session, imagery, terrain, level, req.ix, req.iy)
    result = ImageryTileResult(
        level=tile.level,
        ix=tile.ix,
        iy=tile.iy,
        edge_m=tile.edge_m,
        revision=imagery.revision,
        has_alpha=tile.alpha is not None,
        source_ids=tile.source_ids,
        complete=complete,
    )
    blobs: dict[str, np.ndarray] = {"image": np.frombuffer(tile.jpeg, dtype=np.uint8)}
    if tile.alpha is not None:
        blobs["alpha"] = tile.alpha
    return msgspec.to_builtins(result), blobs


def _repository_root() -> Path | None:
    """The nearest ancestor of the `coypu_builder` package that holds `.git`; None outside a checkout."""
    for parent in Path(__file__).resolve().parents:
        if (parent / ".git").exists():
            return parent
    return None


def _checked_output_path(raw: str) -> Path:
    """Envelope output must be an absolute path outside the repository: the server must not be steerable into
    overwriting tracked files (golden data, editor settings) through a relative or in-tree path."""
    path = Path(raw)
    if not path.is_absolute():
        raise refusal(ErrorCode.BAD_PARAMS, keyed(SERVER_MESSAGES, "output.path_not_absolute", path=raw))
    root = _repository_root()
    if root is not None and path.resolve().is_relative_to(root):
        raise refusal(
            ErrorCode.BAD_PARAMS,
            keyed(SERVER_MESSAGES, "output.path_in_repository", root=str(root), path=raw),
        )
    return path


async def handle_alignment_envelope(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    from pyproj.exceptions import ProjError  # deferred: pyproj is slow to import at start-up

    project = _require_project(session)
    req = _convert(params, AlignmentEnvelopeParams)
    if project.crs is None:
        raise refusal(ErrorCode.CRS_REQUIRED, keyed(SERVER_MESSAGES, "envelope.no_project_crs"))
    if req.alignment_ids is None:
        entries = list(project.alignments.values())
        if not entries:
            raise refusal(ErrorCode.EMPTY, keyed(SERVER_MESSAGES, "envelope.no_alignments"))
    else:
        if not req.alignment_ids:
            raise refusal(ErrorCode.BAD_PARAMS, keyed(SERVER_MESSAGES, "envelope.alignment_ids_empty"))
        entries = []
        for alignment_id in req.alignment_ids:
            entry = project.alignments.get(alignment_id)
            if entry is None:
                raise refusal(
                    ErrorCode.NOT_FOUND,
                    keyed(SERVER_MESSAGES, "envelope.unknown_alignment", alignment_id=alignment_id),
                )
            entries.append(entry)
    if req.cap not in ("round", "flat"):
        raise refusal(ErrorCode.BAD_PARAMS, keyed(GIS_MESSAGES, "envelope.cap", cap=req.cap))
    out_path = _checked_output_path(req.path)
    if default_epsg(out_path, project.crs) is None and req.epsg is None:
        raise refusal(ErrorCode.BAD_PARAMS, keyed(SERVER_MESSAGES, "envelope.epsg_required"))
    alignments = [e.alignment for e in entries]
    project_crs = project.crs

    def work():
        if req.epsg is not None:
            validate_output_crs(req.epsg)
        check_overwrite(out_path, req.overwrite)
        options = EnvelopeOptions(
            buffer_m=req.buffer_m,
            station_from=req.station_from,
            station_to=req.station_to,
            cap="flat" if req.cap == "flat" else "round",
        )
        return export_corridor_envelope(
            alignments, options, project_crs, out_path, req.epsg, overwrite=req.overwrite
        )

    try:
        result = await _offload(session, work)
    except GisExtraMissing as exc:
        raise ProtocolError(ErrorCode.INTERNAL, str(exc), key=exc.key, args=exc.message_args) from exc
    except (ValueError, ProjError) as exc:
        raise refusal_of(ErrorCode.BAD_PARAMS, exc) from exc
    except OverwriteRefused as exc:
        raise refusal(
            ErrorCode.BAD_PARAMS,
            keyed(SERVER_MESSAGES, "envelope.overwrite_refused", path=str(out_path), names=exc.names),
        ) from exc
    except OSError as exc:
        raise refusal(
            ErrorCode.BAD_PARAMS,
            keyed(SERVER_MESSAGES, "envelope.cannot_write", path=str(out_path), reason=str(exc)),
        ) from exc

    wire = AlignmentEnvelopeResult(
        files=[str(f) for f in result.files],
        epsg=result.epsg,
        area_m2=result.area_m2,
        vertex_count=result.vertex_count,
        bounds=list(result.bounds),
    )
    return msgspec.to_builtins(wire), {}


def run_summaries(project: ProjectState) -> tuple[RunSummary, ...]:
    """The imported runs, then the computed ones (T-170 B2)."""
    identities = project.engine_sources.run_identities
    summaries = tuple(
        _run_summary(run_id, entry, _run_stale(project, entry), identities.get(run_id, (None, None)))
        for run_id, entry in project.runs.items()
    )
    return summaries + computed_runs.computed_summaries(project)


def handle_run_list(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = _require_project(session)
    return msgspec.to_builtins(RunListResult(runs=run_summaries(project))), {}


CANT_OF_TRACK = "track"
CANT_OF_DESIGN = "design"
CANT_NONE = "none"
"""The cant a run's cant deficiency is worked out with (T-328), `run.get`'s `cant_source`."""


def handle_run_get(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    """An imported or a computed run, baked the same way (T-170 B2)."""
    project = _require_project(session)
    req = _convert(params, RunGetParams)
    if req.dt <= 0.0:
        raise ProtocolError(ErrorCode.BAD_PARAMS, f"dt must be > 0, got {req.dt}")
    entry = project.runs.get(req.run_id)
    origin = computed_runs.IMPORTED_ORIGIN
    revision = None
    if entry is not None:
        run = entry.run
        alignment_id = entry.alignment_id
        stale = _run_stale(project, entry)
        computed = None
        tier = project.engine_sources.run_identities.get(req.run_id, (None, None))[0]
    else:
        found = computed_runs.computed_run(project, req.run_id)
        if found is None:
            raise ProtocolError(ErrorCode.NOT_FOUND, f"unknown run_id '{req.run_id}'")
        run, computed = found
        alignment_id = computed.alignment_id
        stale = computed_runs.is_stale(project, computed)
        origin = computed_runs.COMPUTED_ORIGIN
        revision = computed.revision
        tier = computed.tier(computed.run_ids.index(req.run_id))

    table = bake_run_table(run, dt=req.dt)
    blobs: dict[str, np.ndarray] = {
        "station": table.station.astype(np.float32),
        "speed": table.speed.astype(np.float32),
        "accel": table.accel.astype(np.float32),
    }
    if table.f_traction is not None:
        blobs["f_traction"] = table.f_traction.astype(np.float32)
    if table.f_braking is not None:
        blobs["f_braking"] = table.f_braking.astype(np.float32)
    if table.f_resistance is not None:
        blobs["f_resistance"] = table.f_resistance.astype(np.float32)
    try:
        track = _alignment_of(project, alignment_id) if alignment_id is not None else None
    except ProtocolError:
        track = None  # the run outlived its alignment
    cant_source = cant_tier = None
    if track is not None:
        cant = None
        cant_source = CANT_OF_TRACK
        if not np.any(track.cant.cant_mm):
            design = computed_runs.designed_cant(project, alignment_id, tier, computed)
            cant_source = CANT_NONE
            if design is not None:
                cant = np.interp(table.station, design.station_m, np.abs(design.cant_mm))
                blobs["cant"] = cant.astype(np.float32)
                cant_source, cant_tier = CANT_OF_DESIGN, design.tier
        blobs["cant_deficiency"] = deficiency_along(track, table.station, table.speed, cant).astype(
            np.float32
        )

    result = RunGetResult(
        run_id=req.run_id,
        dt=table.dt,
        row_count=len(table),
        duration_s=table.duration,
        direction=int(table.direction),
        stops=tuple(_stop_dto(s, t) for s, t in zip(table.stops, table.stop_times, strict=True)),
        stale=stale,
        origin=origin,
        revision=revision,
        cant_source=cant_source,
        cant_tier=cant_tier,
    )
    return msgspec.to_builtins(result), blobs


async def handle_kinematics_compute(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    """The shared engines on one alignment, in a child process, as a job (T-170 B2)."""
    project = _require_project(session)
    req = _convert(params, KinematicsComputeParams)
    reply = await computed_runs.compute(session, project, req, _offload)
    return msgspec.to_builtins(reply), {}


def handle_speeds_get(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    """The alignment's last computed cant design, every tier (T-170 B2)."""
    project = _require_project(session)
    reply, blobs = computed_runs.speeds(project, _convert(params, SpeedsGetParams))
    return msgspec.to_builtins(reply), blobs


def handle_catalogue_vehicles(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    _require_hello(session)
    vehicles = tuple(_vehicle_spec_dto(spec) for spec in _catalogue().values())
    return msgspec.to_builtins(CatalogueVehiclesResult(vehicles=vehicles)), {}


@commands.command("trainset.create", TrainsetCreateParams, lambda req: "Add a trainset")
def _trainset_create(session: Session, project: ProjectState, req: TrainsetCreateParams) -> CommandOutcome:
    if req.units < 1:
        raise ProtocolError(ErrorCode.BAD_PARAMS, f"units must be >= 1, got {req.units}")
    spec = resolve(_catalogue(), req.spec_key)
    if spec is None:
        raise ProtocolError(ErrorCode.NOT_FOUND, f"unknown catalogue vehicle '{req.spec_key}'")
    trainset = Trainset.from_spec(spec, units=req.units, name=req.name)
    project.trainsets[trainset.id] = trainset
    return msgspec.to_builtins(_trainset_dto(trainset)), frozenset({(commands.ENTITY, trainset.id)})


@commands.command("trainset.set_livery", TrainsetSetLiveryParams, lambda req: "Change a livery")
def _trainset_set_livery(
    session: Session, project: ProjectState, req: TrainsetSetLiveryParams
) -> CommandOutcome:
    if req.livery and req.livery not in LIVERIES:
        raise refusal(
            ErrorCode.BAD_PARAMS,
            keyed(SERVER_MESSAGES, "trainset.unknown_livery", livery=req.livery, known=", ".join(LIVERIES)),
        )
    trainset = project.trainsets.get(req.trainset_id)
    if trainset is None:
        raise refusal(ErrorCode.NOT_FOUND, keyed(SERVER_MESSAGES, "trainset.unknown", id=req.trainset_id))
    painted = trainset.with_livery(req.livery)
    project.trainsets[trainset.id] = painted
    changed = painted != trainset
    keys = frozenset({(commands.ENTITY, trainset.id)}) if changed else frozenset()
    return msgspec.to_builtins(_trainset_dto(painted)), keys


def command_handler(method: str) -> Handler:
    """The handler of a command: its params are converted, and the command is recorded (T-166 B1)."""
    command = commands.COMMANDS[method]

    def handle(session: Session, params: dict[str, Any] | None) -> HandlerResult:
        project = _require_project(session)
        req = _convert(params, command.params)
        result = commands.run(session, project, command, req, params, _snapshot)
        return result, {}

    return handle


def _snapshot(project: ProjectState) -> coypub.ProjectDocument:
    return _document_of(project, project.name)


def handle_history_list(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    """One page of the journal, oldest first (T-182): the latest entries, or those before `before_seq`.
    `applied` marks the entries at or before the cursor, and `tracked` those a command made."""
    project = _require_project(session)
    req = _convert(params, HistoryListParams)
    if req.limit < 1:
        raise ProtocolError(ErrorCode.BAD_PARAMS, f"limit must be at least 1, got {req.limit}")
    if req.before_seq is not None and req.before_seq < 0:
        raise ProtocolError(ErrorCode.BAD_PARAMS, f"before_seq must not be negative, got {req.before_seq}")
    cursor = project.history_cursor
    page, total = commands.history_page(project, req.before_seq, min(req.limit, HISTORY_PAGE_MAX))
    named = ((entry, history_steps.step_of(entry.command, entry.label)) for entry in page)
    items = tuple(
        HistoryEntryDTO(
            seq=entry.seq,
            label=entry.label,
            time=entry.time,
            origin=entry.origin,
            applied=entry.seq <= cursor,
            tracked=entry.tracked,
            key=key,
            args=args,
        )
        for entry, (key, args) in named
    )
    result = HistoryListResult(entries=items, cursor=cursor, revision=project.revision, total=total)
    return msgspec.to_builtins(result), {}


async def handle_history_undo(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = _require_project(session)
    answer = await _history_step(session, project, "undo")
    reference_state.watch_step(session, project)
    return msgspec.to_builtins(answer), {}


async def handle_history_redo(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = _require_project(session)
    answer = await _history_step(session, project, "redo")
    reference_state.watch_step(session, project)
    return msgspec.to_builtins(answer), {}


async def handle_history_goto(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = _require_project(session)
    req = _convert(params, HistoryGotoParams)
    answer = await _history_goto(session, project, req.seq)
    reference_state.watch_step(session, project)
    return msgspec.to_builtins(answer), {}


def handle_trainset_get(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = _require_project(session)
    req = _convert(params, TrainsetGetParams)
    trainset = project.trainsets.get(req.trainset_id)
    if trainset is None:
        raise ProtocolError(ErrorCode.NOT_FOUND, f"unknown trainset_id '{req.trainset_id}'")
    # The id asked for, which is the project's key: an old file may hold another one inside the trainset.
    dto = msgspec.structs.replace(_trainset_dto(trainset), trainset_id=req.trainset_id)
    return msgspec.to_builtins(dto), {}


# --- variants, status, stages and property sets (T-167) ---------------------------------------------------

STAGE_NAME_MAX = 120  # a stage name is 1 to 120 characters after trimming
STAGE_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")  # ISO YYYY-MM-DD, checked as a date below


def _working_connection(project: ProjectState) -> sqlite3.Connection:
    """The working copy's connection, read by the variant rules: it holds the design rows the session
    shows."""
    if project.working is None:
        raise ProtocolError(ErrorCode.INTERNAL, "the project has no working copy")
    return project.working.open()


def _variant_of(project: ProjectState, variant_id: str) -> VariantRecord:
    for variant in project.variants:
        if variant.id == variant_id:
            return variant
    raise ProtocolError(ErrorCode.NOT_FOUND, f"unknown variant_id '{variant_id}'")


def _active_variant_id(project: ProjectState) -> str:
    """The variant the session edits in: the one it activated, else the preferred one (T-167)."""
    return project.active_variant_id()


def _design_rows_of(project: ProjectState, variant_id: str) -> tuple[DesignRow, ...]:
    """The design rows of one variant, read through the registry (an unlisted kind is refused, not missed)."""
    try:
        return design_tables.rows_of_variant(_working_connection(project), variant_id)
    except design_tables.UnregisteredDesignRows as exc:
        raise ProtocolError(ErrorCode.INTERNAL, str(exc)) from exc


def _check_free_variant_name(project: ProjectState, name: str, except_id: str | None) -> None:
    try:
        variants.check_free_name(project.variants, name, except_id)
    except variants.VariantRefusal as exc:
        raise ProtocolError(ErrorCode.BAD_PARAMS, str(exc)) from exc


def _variant_dtos(project: ProjectState) -> tuple[VariantDTO, ...]:
    counts = Counter(row.variant_id for row in project.design.values())
    return tuple(
        VariantDTO(
            id=variant.id,
            name=variant.name,
            preferred=variant.preferred,
            parent_id=variant.parent_id,
            created=variant.created,
            note=variant.note,
            design_rows=counts[variant.id],
        )
        for variant in project.variants
    )


def _variant_dto(project: ProjectState, variant_id: str) -> dict[str, Any]:
    dto = next(item for item in _variant_dtos(project) if item.id == variant_id)
    return msgspec.to_builtins(dto)


def _replace_variant(project: ProjectState, record: VariantRecord) -> None:
    project.variants = tuple(record if variant.id == record.id else variant for variant in project.variants)


@commands.command("variant.create", VariantCreateParams, lambda req: "Create a variant")
def _variant_create(session: Session, project: ProjectState, req: VariantCreateParams) -> CommandOutcome:
    """A new variant: a copy of the design rows of its parent (T-167 item 2). Context is not a design row,
    so it is never copied."""
    name = _checked_text(req.name, "name", minimum=1, maximum=variants.NAME_MAX, visible=True)
    _check_free_variant_name(project, name, None)
    note = _checked_text(req.note, "note", minimum=0, maximum=variants.NOTE_MAX)
    parent = _variant_of(project, req.parent_id if req.parent_id is not None else _active_variant_id(project))
    variant_id = str(new_id())
    copies = design_tables.copy_rows(_working_connection(project), parent.id, variant_id)
    record = VariantRecord(variant_id, name, False, parent.id, coypub.now_iso(), note)
    project.variants = (*project.variants, record)
    project.design.update((row.id, row) for row in copies)
    keys = frozenset({(commands.VARIANT, variant_id), *((commands.ENTITY, row.id) for row in copies)})
    return msgspec.to_builtins(IdResult(id=variant_id)), keys


@commands.command("variant.rename", VariantRenameParams, lambda req: "Rename a variant")
def _variant_rename(session: Session, project: ProjectState, req: VariantRenameParams) -> CommandOutcome:
    record = _variant_of(project, req.id)
    name = _checked_text(req.name, "name", minimum=1, maximum=variants.NAME_MAX, visible=True)
    _check_free_variant_name(project, name, record.id)
    if name == record.name:
        return _variant_dto(project, record.id), frozenset()
    _replace_variant(project, replace(record, name=name))
    return _variant_dto(project, record.id), frozenset({(commands.VARIANT, record.id)})


@commands.command("variant.set_note", VariantSetNoteParams, lambda req: "Edit a variant's note")
def _variant_set_note(session: Session, project: ProjectState, req: VariantSetNoteParams) -> CommandOutcome:
    record = _variant_of(project, req.id)
    note = _checked_text(req.note, "note", minimum=0, maximum=variants.NOTE_MAX)
    if note == record.note:
        return _variant_dto(project, record.id), frozenset()
    _replace_variant(project, replace(record, note=note))
    return _variant_dto(project, record.id), frozenset({(commands.VARIANT, record.id)})


@commands.command("variant.set_preferred", VariantIdParams, lambda req: "Make a variant preferred")
def _variant_set_preferred(session: Session, project: ProjectState, req: VariantIdParams) -> CommandOutcome:
    record = _variant_of(project, req.id)
    if record.preferred:
        return _variant_dto(project, record.id), frozenset()
    project.variants = variants.prefer(project.variants, record.id)
    keys = frozenset({(commands.VARIANT, variant.id) for variant in project.variants})
    return _variant_dto(project, record.id), keys


@commands.command("variant.delete", VariantIdParams, lambda req: "Delete a variant")
def _variant_delete(session: Session, project: ProjectState, req: VariantIdParams) -> CommandOutcome:
    """A variant and all its design rows, in one command. The preferred variant and the last one are refused
    before anything changes. Its children are moved up to its parent, so no variant names a deleted one. A
    run attached to one of its designs is detached, as `design.delete` detaches it, so no run names a row
    that is gone; undo attaches it again."""
    record = _variant_of(project, req.id)
    if len(project.variants) == 1:
        raise ProtocolError(ErrorCode.BAD_PARAMS, "a project keeps at least one variant, so this one stays")
    if record.preferred:
        raise ProtocolError(
            ErrorCode.BAD_PARAMS,
            f"'{record.name}' is the preferred variant: make another variant preferred first",
        )
    rows = _design_rows_of(project, record.id)
    children = tuple(variant for variant in project.variants if variant.parent_id == record.id)
    project.variants = tuple(
        replace(variant, parent_id=record.parent_id) if variant.parent_id == record.id else variant
        for variant in project.variants
        if variant.id != record.id
    )
    for row in rows:
        project.design.pop(row.id, None)
        project.decoded_designs.pop(row.id, None)
        project.evaluations.drop(row.id)
    removed = {row.id for row in rows}
    attached = [run_id for run_id, run in project.runs.items() if run.alignment_id in removed]
    for run_id in attached:
        project.runs[run_id] = replace(project.runs[run_id], alignment_id=None, attached_key=None)
    if project.active_variant == record.id:
        project.active_variant = None
    keys = frozenset(
        {
            (commands.VARIANT, record.id),
            *((commands.VARIANT, child.id) for child in children),
            *((commands.ENTITY, row.id) for row in rows),
            *((commands.ENTITY, run_id) for run_id in attached),
        }
    )
    return msgspec.to_builtins(VariantDeleteResult(id=record.id, removed_rows=len(rows))), keys


def handle_variant_list(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = _require_project(session)
    result = VariantListResult(active=_active_variant_id(project), variants=_variant_dtos(project))
    return msgspec.to_builtins(result), {}


def handle_variant_activate(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    """The session's edit variant (T-167 item 2): session state, so no history entry and no revision. The
    `session.variant_changed` event is sent only when the variant moves."""
    project = _require_project(session)
    req = _convert(params, VariantIdParams)
    record = _variant_of(project, req.id)
    if _active_variant_id(project) != record.id:
        project.active_variant = record.id
        session.pending_variant = record.id
    return msgspec.to_builtins(VariantActivateResult(id=record.id)), {}


NOT_COMPARED = frozenset({camera_path_rows.KIND, label_rows.KIND, run_plan_rows.KIND, timetable_rows.KIND})


def handle_variant_compare(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = _require_project(session)
    req = _convert(params, VariantCompareParams)
    _variant_of(project, req.a)
    _variant_of(project, req.b)
    # T-235 B: a camera path is a variant's view of the design, not a part of it, so it is not compared; nor
    # is a place label (T-275) or a service plan (T-295)
    rows_a = tuple(row for row in _design_rows_of(project, req.a) if row.kind not in NOT_COMPARED)
    rows_b = tuple(row for row in _design_rows_of(project, req.b) if row.kind not in NOT_COMPARED)
    try:
        diffs = variants.compare(rows_a, rows_b)
    except ValueError as exc:
        raise ProtocolError(ErrorCode.INTERNAL, str(exc)) from exc
    by_a = {row.lineage: row for row in rows_a}
    by_b = {row.lineage: row for row in rows_b}
    rows = tuple(
        LineageDiffDTO(lineage=diff.lineage, kind=diff.kind, state=diff.state, fields=diff.fields)
        for diff in diffs
    )
    objects = tuple(
        CompareObjectDTO(
            lineage=diff.lineage,
            a_id=by_a[diff.lineage].id if diff.lineage in by_a else None,
            b_id=by_b[diff.lineage].id if diff.lineage in by_b else None,
            name=_design_name(by_b.get(diff.lineage) or by_a[diff.lineage]),
            span=_compared_span(project, diff, by_a, by_b),
        )
        for diff in diffs
    )
    states = Counter(diff.state for diff in diffs)
    result = VariantCompareResult(
        a=req.a,
        b=req.b,
        rows=rows,
        objects=objects,
        added=states[variants.STATE_ONLY_B],
        removed=states[variants.STATE_ONLY_A],
        changed=states[variants.STATE_CHANGED],
        same=states[variants.STATE_SAME],
    )
    return msgspec.to_builtins(result), {}


def _compared_span(
    project: ProjectState, diff: variants.LineageDiff, by_a: dict[str, DesignRow], by_b: dict[str, DesignRow]
) -> wire.SpanDTO | None:
    """Where a changed alignment design differs between the two variants (T-206, ADR 0015 §6): the span rule
    of an edit, over the two designs' element lists. None for an added, removed or unchanged object, and for
    any object that is not an alignment design."""
    if diff.state != variants.STATE_CHANGED or diff.lineage not in by_a or diff.lineage not in by_b:
        return None
    row_a, row_b = by_a[diff.lineage], by_b[diff.lineage]
    if row_a.kind != migrations.ALIGNMENT_DESIGN_KIND or row_b.kind != migrations.ALIGNMENT_DESIGN_KIND:
        return None
    design_a = coypub.stored_design(row_a).design
    design_b = coypub.stored_design(row_b).design
    try:
        span = variant_span(
            evaluation_of(project.evaluations, row_a.id, design_a),
            evaluation_of(project.evaluations, row_b.id, design_b),
        )
    except Infeasible:
        return None
    if span is None:
        return None
    return wire.SpanDTO(
        alignment_id=row_b.id,
        before_start=float(span.before[0]),
        before_end=float(span.before[1]),
        after_start=float(span.after[0]),
        after_end=float(span.after[1]),
        delta=float(span.delta),
    )


def _design_name(row: DesignRow) -> str:
    """The name of a design object whose kind has one (an alignment design's), else "" (T-182)."""
    if row.kind != migrations.ALIGNMENT_DESIGN_KIND:
        return ""
    try:
        return coypub.stored_design(row).design.name
    except ValueError:
        return ""


def _is_context(project: ProjectState, object_id: str) -> bool:
    """True for a context entity: an alignment, a trainset, a run, an object override or the stops row."""
    if object_id in (coypub.STOPS_ROW_ID, *project.alignments, *project.trainsets, *project.runs):
        return True
    return any(object_id in entry.overrides for entry in project.sources.values())


def _design_ids(project: ProjectState, ids: Sequence[str]) -> tuple[str, ...]:
    """The ids of design objects, checked before a command changes anything: a context id is refused,
    an unknown id is not found."""
    if not ids:
        raise ProtocolError(ErrorCode.BAD_PARAMS, "give at least one object")
    if len(set(ids)) != len(ids):
        raise ProtocolError(ErrorCode.BAD_PARAMS, "an object is listed more than once")
    for object_id in ids:
        if object_id in project.design:
            continue
        if _is_context(project, object_id):
            raise ProtocolError(
                ErrorCode.BAD_PARAMS, f"'{object_id}' is a context object: only design objects take this"
            )
        raise ProtocolError(ErrorCode.NOT_FOUND, f"unknown design object '{object_id}'")
    return tuple(ids)


@commands.command("entity.set_status", EntitySetStatusParams, lambda req: "Set an object's status")
def _entity_set_status(session: Session, project: ProjectState, req: EntitySetStatusParams) -> CommandOutcome:
    ids = _design_ids(project, req.ids)
    if req.status not in migrations.STATUSES:
        raise ProtocolError(ErrorCode.BAD_PARAMS, f"status must be one of {', '.join(migrations.STATUSES)}")
    for object_id in ids:
        project.design[object_id] = replace(project.design[object_id], status=req.status)
    keys = frozenset((commands.ENTITY, object_id) for object_id in ids)
    return msgspec.to_builtins(EntityIdsResult(ids=ids)), keys


@commands.command("entity.set_stage", EntitySetStageParams, lambda req: "Assign objects to a stage")
def _entity_set_stage(session: Session, project: ProjectState, req: EntitySetStageParams) -> CommandOutcome:
    """A generator's stage reaches the objects it made (T-265): each takes it now, and a run gives its new
    objects the generator's stage (`placement_commands._new_row`). An object staged on its own after keeps
    its own stage until its generator is staged again."""
    ids = _design_ids(project, req.ids)
    if req.stage_id is not None:
        _stage_of(project, req.stage_id)
    staged = set(ids)
    generators = {
        object_id for object_id in ids if project.design[object_id].kind == placement_rows.GENERATOR_KIND
    }
    if generators:
        staged.update(
            row.id
            for row in project.design.values()
            if row.kind == placement_rows.OBJECT_KIND and row.parent in generators
        )
    for object_id in sorted(staged):
        project.design[object_id] = replace(project.design[object_id], stage_id=req.stage_id)
    keys = frozenset((commands.ENTITY, object_id) for object_id in staged)
    return msgspec.to_builtins(EntityIdsResult(ids=ids)), keys


@commands.command("entity.set_props", EntitySetPropsParams, lambda req: "Edit an object's properties")
def _entity_set_props(session: Session, project: ProjectState, req: EntitySetPropsParams) -> CommandOutcome:
    (object_id,) = _design_ids(project, (req.id,))
    row = project.design[object_id]
    try:
        canonical = props.validate(row.kind, req.props)
    except props.PropsRefusal as exc:
        raise ProtocolError(ErrorCode.BAD_PARAMS, str(exc)) from exc
    project.design[object_id] = replace(row, props=canonical)
    result = EntityPropsResult(id=object_id, props=json.loads(canonical))
    return msgspec.to_builtins(result), frozenset({(commands.ENTITY, object_id)})


def handle_entity_props_schema(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    """The declaration of a design kind: its property sets and the limits of a value (D53)."""
    _require_project(session)
    req = _convert(params, EntityPropsSchemaParams)
    if req.kind not in design_tables.design_kinds():
        raise ProtocolError(ErrorCode.NOT_FOUND, f"'{req.kind}' is not a design kind")
    sets = tuple(
        PropSetDTO(name=item.name, fields=item.fields, free=item.free) for item in props.sets_of(req.kind)
    )
    result = PropsSchemaResult(
        kind=req.kind,
        sets=sets,
        user_max=props.USER_MAX,
        text_max=props.TEXT_MAX,
        key_pattern=props.KEY_PATTERN.pattern,
    )
    return msgspec.to_builtins(result), {}


def handle_entity_get(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    """One design object's common columns (T-182): what the Inspector's Status, Stage and Properties show."""
    project = _require_project(session)
    req = _convert(params, EntityGetParams)
    (object_id,) = _design_ids(project, (req.id,))
    row = project.design[object_id]
    result = DesignObjectDTO(
        id=row.id,
        kind=row.kind,
        variant_id=row.variant_id,
        lineage=row.lineage,
        status=row.status,
        stage_id=row.stage_id,
        props=json.loads(row.props) if row.props else {},
    )
    return msgspec.to_builtins(result), {}


def _stage_of(project: ProjectState, stage_id: str) -> StageRecord:
    for stage in project.stages:
        if stage.id == stage_id:
            return stage
    raise ProtocolError(ErrorCode.NOT_FOUND, f"unknown stage_id '{stage_id}'")


def _stage_date(raw: str | None, field: str) -> str | None:
    """A planned date as ISO `YYYY-MM-DD`, or None for no date."""
    if raw is None:
        return None
    if STAGE_DATE.fullmatch(raw):
        try:
            date.fromisoformat(raw)
        except ValueError:
            pass
        else:
            return raw
    raise ProtocolError(ErrorCode.BAD_PARAMS, f"{field} must be a date as YYYY-MM-DD, got '{raw}'")


def _check_span(start: str | None, end: str | None) -> None:
    if start is not None and end is not None and end < start:
        raise ProtocolError(ErrorCode.BAD_PARAMS, "planned_end is before planned_start")


def _stage_dtos(project: ProjectState) -> tuple[StageDTO, ...]:
    counts = Counter(row.stage_id for row in project.design.values() if row.stage_id is not None)
    ordered = sorted(project.stages, key=lambda stage: (stage.order, stage.id))
    return tuple(
        StageDTO(
            id=stage.id,
            name=stage.name,
            order=stage.order,
            planned_start=stage.planned_start,
            planned_end=stage.planned_end,
            note=stage.note,
            objects=counts[stage.id],
        )
        for stage in ordered
    )


@commands.command("stage.create", StageCreateParams, lambda req: "Add a stage")
def _stage_create(session: Session, project: ProjectState, req: StageCreateParams) -> CommandOutcome:
    name = _checked_text(req.name, "name", minimum=1, maximum=STAGE_NAME_MAX, visible=True)
    start = _stage_date(req.planned_start, "planned_start")
    end = _stage_date(req.planned_end, "planned_end")
    _check_span(start, end)
    note = _checked_text(req.note, "note", minimum=0, maximum=variants.NOTE_MAX)
    order = max((stage.order for stage in project.stages), default=-1) + 1
    stage = StageRecord(str(new_id()), name, order, start, end, note)
    project.stages = (*project.stages, stage)
    return msgspec.to_builtins(IdResult(id=stage.id)), frozenset({(commands.STAGE, stage.id)})


@commands.command("stage.update", StageUpdateParams, lambda req: "Edit a stage")
def _stage_update(session: Session, project: ProjectState, req: StageUpdateParams) -> CommandOutcome:
    stage = _stage_of(project, req.id)
    dates_given = req.planned_start is not msgspec.UNSET or req.planned_end is not msgspec.UNSET
    if req.name is None and req.note is None and not dates_given:
        raise ProtocolError(ErrorCode.BAD_PARAMS, "nothing to change: give at least one field")
    name = stage.name
    if req.name is not None:
        name = _checked_text(req.name, "name", minimum=1, maximum=STAGE_NAME_MAX, visible=True)
    start = stage.planned_start
    if req.planned_start is not msgspec.UNSET:
        start = _stage_date(req.planned_start, "planned_start")
    end = stage.planned_end
    if req.planned_end is not msgspec.UNSET:
        end = _stage_date(req.planned_end, "planned_end")
    _check_span(start, end)
    note = stage.note
    if req.note is not None:
        note = _checked_text(req.note, "note", minimum=0, maximum=variants.NOTE_MAX)
    updated = replace(stage, name=name, planned_start=start, planned_end=end, note=note)
    project.stages = tuple(updated if item.id == stage.id else item for item in project.stages)
    dto = next(item for item in _stage_dtos(project) if item.id == stage.id)
    return msgspec.to_builtins(dto), frozenset({(commands.STAGE, stage.id)})


@commands.command("stage.reorder", StageReorderParams, lambda req: "Reorder the stages")
def _stage_reorder(session: Session, project: ProjectState, req: StageReorderParams) -> CommandOutcome:
    current = {stage.id for stage in project.stages}
    if len(req.ids) != len(set(req.ids)) or set(req.ids) != current:
        raise ProtocolError(ErrorCode.BAD_PARAMS, "ids must name every stage exactly once")
    by_id = {stage.id: stage for stage in project.stages}
    project.stages = tuple(replace(by_id[stage_id], order=index) for index, stage_id in enumerate(req.ids))
    keys = frozenset((commands.STAGE, stage_id) for stage_id in req.ids)
    return msgspec.to_builtins(StageListResult(stages=_stage_dtos(project))), keys


@commands.command("stage.delete", StageDeleteParams, lambda req: "Delete a stage")
def _stage_delete(session: Session, project: ProjectState, req: StageDeleteParams) -> CommandOutcome:
    """A stage, and the move of its objects to another stage or to none, in one command. While objects
    refer to the stage and no `reassign_to` is given, the delete is refused."""
    stage = _stage_of(project, req.id)
    users = tuple(row for row in project.design.values() if row.stage_id == stage.id)
    if req.reassign_to is msgspec.UNSET:
        if users:
            raise ProtocolError(
                ErrorCode.BAD_PARAMS,
                f"stage '{stage.name}' holds {len(users)} objects: give reassign_to, another stage or null",
            )
        target = None
    elif req.reassign_to is None:
        target = None
    else:
        if req.reassign_to == stage.id:
            raise ProtocolError(ErrorCode.BAD_PARAMS, "reassign_to must name another stage")
        _stage_of(project, req.reassign_to)
        target = req.reassign_to
    remaining = sorted(
        (item for item in project.stages if item.id != stage.id), key=lambda item: (item.order, item.id)
    )
    renumbered = tuple(replace(item, order=index) for index, item in enumerate(remaining))
    moved = {item.id for old, item in zip(remaining, renumbered, strict=True) if old.order != item.order}
    project.stages = renumbered
    for row in users:
        project.design[row.id] = replace(row, stage_id=target)
    keys = frozenset(
        {
            (commands.STAGE, stage.id),
            *((commands.STAGE, stage_id) for stage_id in moved),
            *((commands.ENTITY, row.id) for row in users),
        }
    )
    return msgspec.to_builtins(StageDeleteResult(id=stage.id, reassigned=len(users))), keys


def handle_stage_list(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = _require_project(session)
    return msgspec.to_builtins(StageListResult(stages=_stage_dtos(project))), {}


# --- the live screenshot (T-146, Part B) -------------------------------------------------------------------

CAPTURE_TIMEOUT_S = 10.0  # the app has this long to answer `view.capture_requested` (E_BUSY after it)
CAPTURE_PART_BYTES = 512 * 1024  # one `view.capture_result` part: the backend's inbound frame limit is 1 MiB
CAPTURE_MAX_PARTS = 32
CAPTURE_MAX_BYTES = 16 * 1024 * 1024  # the whole PNG
CAPTURE_MIN_WIDTH = 320
CAPTURE_MAX_WIDTH = 3840
CAPTURE_MAX_HEIGHT = (
    16384  # a sane bound on the PNG's height; its width is bounded by the request's max_width
)
NO_APP_MESSAGE = "no app is attached to this session, so there is no view to capture"
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_IHDR_HEAD = b"\x00\x00\x00\x0dIHDR"  # the length of the IHDR chunk, then its type
_PNG_HEADER_LEN = 24  # the signature, the IHDR head, then the width and the height


async def handle_view_capture(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    """A joined or app connection asks for the app's view. The app is asked through its frame sender, and the
    request waits for its parts: `accept_capture_part` resolves it. Its `finally` clears the capture however
    the wait ends (answer, refusal, timeout, a closed caller or a closed app)."""
    _require_hello(session)
    req = _convert(params, ViewCaptureParams)
    if not CAPTURE_MIN_WIDTH <= req.max_width <= CAPTURE_MAX_WIDTH:
        raise ProtocolError(
            ErrorCode.BAD_PARAMS,
            f"max_width must be from {CAPTURE_MIN_WIDTH} to {CAPTURE_MAX_WIDTH}, got {req.max_width}",
        )
    if session.app_send is None or session.ended:
        raise ProtocolError(ErrorCode.NOT_FOUND, NO_APP_MESSAGE)
    if session.capture is not None:
        raise ProtocolError(ErrorCode.BUSY, "a capture is already running; ask again when it has finished")
    pending = PendingCapture(
        request_id=secrets.token_hex(16),
        max_width=req.max_width,
        ready=asyncio.get_running_loop().create_future(),
    )
    session.capture = pending
    try:
        session.app_send(_capture_requested_frame(pending, req.include_ui))
        async with asyncio.timeout(CAPTURE_TIMEOUT_S):
            await pending.ready
    except TimeoutError:
        raise ProtocolError(ErrorCode.BUSY, "the app did not answer") from None
    finally:
        if session.capture is pending:
            session.capture = None
    if pending.refusal is not None:
        raise pending.refusal
    width, height = pending.size
    result = ViewCaptureResult(width=width, height=height)
    return msgspec.to_builtins(result), {"png": np.frombuffer(pending.png or b"", dtype=np.uint8)}


def _capture_requested_frame(pending: PendingCapture, include_ui: bool) -> bytes:
    event = ViewCaptureRequestedEvent(
        request_id=pending.request_id, max_width=pending.max_width, include_ui=include_ui
    )
    envelope = Envelope(
        v=PROTOCOL_VERSION,
        id="",
        type="evt",
        method="view.capture_requested",
        result=msgspec.to_builtins(event),
    )
    return encode_frame(envelope)


def handle_view_capture_result(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    """The registry entry of `view.capture_result`. The server answers that method itself (`app.py`), because
    its part arrives as a blob, which a handler does not receive, so this entry only refuses a call that
    reaches it another way."""
    raise ProtocolError(
        ErrorCode.FORBIDDEN, "view.capture_result is answered by the server's connection loop"
    )


def handle_job_cancel(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    """The registry entry of `job.cancel` (T-163 Part B). The server answers it in the connection's read loop
    (`app.py`), never behind the request it cancels, and only the connection that sent a request may cancel
    it; this entry only refuses a call that reaches it another way."""
    raise ProtocolError(ErrorCode.BAD_PARAMS, "job.cancel is answered by the server's connection loop")


# What the caller of `view.capture` gets when the app says it cannot capture (T-146, Part B).
CAPTURE_FAILURES: dict[str, tuple[ErrorCode, str]] = {
    "minimized": (
        ErrorCode.BUSY,
        "the app's window is minimized, so it draws nothing; restore it and ask again",
    ),
    "no_image": (ErrorCode.BUSY, "the app has no image of its view yet; ask again in a moment"),
    "too_large": (ErrorCode.INTERNAL, "the app's PNG is over 16 MiB even at the smallest width"),
}


def capture_awaits(session: Session, request_id: str) -> bool:
    """Whether the capture that is running names `request_id` and has not ended yet (T-146, Part B)."""
    pending = session.capture
    return pending is not None and not pending.ready.done() and pending.request_id == request_id


def read_capture_part(params: dict[str, Any] | None) -> ViewCaptureResultParams:
    return _convert(params, ViewCaptureResultParams)


def fail_capture(session: Session, request_id: str, error: ProtocolError) -> None:
    """Ends the capture that `request_id` names with `error`: its caller gets that code and message at once.
    Any other id leaves the capture alone."""
    pending = session.capture
    if pending is None or pending.ready.done() or pending.request_id != request_id:
        return
    pending.refusal = error
    pending.ready.set_result(None)
    session.capture = None


def accept_capture_part(session: Session, req: ViewCaptureResultParams, chunk: bytes | None) -> None:
    """One part of the app's PNG (T-146, Part B). The parts come in order, each at most
    `CAPTURE_PART_BYTES`, and the whole at most `CAPTURE_MAX_BYTES`. The last part runs the PNG checks on the
    whole. A refusal raises; the caller of this function ends the capture with it. A failure part (`failure`
    set) ends the capture at once with that reason's code and message, and is not an error for its sender."""
    pending = session.capture
    if pending is None or pending.ready.done() or pending.request_id != req.request_id:
        raise ProtocolError(ErrorCode.NOT_FOUND, "no capture waits for this request_id")
    if req.failure:
        if (req.part, req.parts) != (0, 1) or chunk is not None:
            raise ProtocolError(ErrorCode.BAD_PARAMS, "a capture failure is part 0 of 1, with no png blob")
        code, message = CAPTURE_FAILURES[req.failure]
        fail_capture(session, req.request_id, ProtocolError(code, message))
        return
    if chunk is None:
        raise ProtocolError(ErrorCode.BAD_PARAMS, "view.capture_result needs one png blob of bytes")
    _take_part(pending, req.part, req.parts, chunk)
    if len(pending.chunks) == pending.parts:
        png = b"".join(pending.chunks)
        pending.size = _png_size(png, pending.max_width)
        pending.png = png
        pending.chunks = []
        pending.ready.set_result(None)


def _take_part(pending: PendingCapture, part: int, parts: int, chunk: bytes) -> None:
    if not 1 <= parts <= CAPTURE_MAX_PARTS:
        raise ProtocolError(ErrorCode.BAD_PARAMS, f"parts must be from 1 to {CAPTURE_MAX_PARTS}, got {parts}")
    if pending.parts == 0:
        pending.parts = parts
    elif parts != pending.parts:
        raise ProtocolError(ErrorCode.BAD_PARAMS, f"the parts were {pending.parts}, now they say {parts}")
    expected = len(pending.chunks)
    if part != expected:
        raise ProtocolError(ErrorCode.BAD_PARAMS, f"part {part} came out of order; part {expected} was due")
    if len(chunk) > CAPTURE_PART_BYTES:
        raise ProtocolError(
            ErrorCode.BAD_PARAMS, f"part {part} is {len(chunk)} bytes; a part is at most {CAPTURE_PART_BYTES}"
        )
    if pending.total + len(chunk) > CAPTURE_MAX_BYTES:
        raise ProtocolError(ErrorCode.BAD_PARAMS, f"the PNG is over {CAPTURE_MAX_BYTES} bytes")
    pending.chunks.append(chunk)
    pending.total += len(chunk)


def _png_size(png: bytes, max_width: int) -> tuple[int, int]:
    """The width and the height of a PNG, read from its IHDR header, which is not decoded (T-146, Part B)."""
    if len(png) > CAPTURE_MAX_BYTES:
        raise ProtocolError(ErrorCode.BAD_PARAMS, f"the PNG is over {CAPTURE_MAX_BYTES} bytes")
    if len(png) < _PNG_HEADER_LEN or not png.startswith(PNG_SIGNATURE) or png[8:16] != _IHDR_HEAD:
        raise ProtocolError(ErrorCode.BAD_PARAMS, "the app did not send a PNG")
    width, height = struct.unpack(">II", png[16:_PNG_HEADER_LEN])
    if not 1 <= width <= max_width:
        raise ProtocolError(
            ErrorCode.BAD_PARAMS, f"the PNG is {width} pixels wide; at most {max_width} were asked for"
        )
    if not 1 <= height <= CAPTURE_MAX_HEIGHT:
        raise ProtocolError(ErrorCode.BAD_PARAMS, f"the PNG is {height} pixels high; that is out of range")
    return width, height


def abandon_capture(session: Session, message: str) -> None:
    """The app connection has closed, so the capture waiting on it fails with E_NO_SESSION (T-146, Part B)."""
    pending = session.capture
    session.capture = None
    if pending is not None and not pending.ready.done():
        pending.refusal = ProtocolError(ErrorCode.NO_SESSION, message)
        pending.ready.set_result(None)


def handle_alignment_list(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    """Every alignment the reader serves: the imported ones, then the designs (T-173)."""
    project = _require_project(session)
    return msgspec.to_builtins(AlignmentListResult(alignments=_alignment_list(project))), {}


def handle_alignment_get(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = _require_project(session)
    req = _convert(params, AlignmentGetParams)
    if req.alignment_id in project.alignments:
        summary = _alignment_summary(req.alignment_id, project.alignments[req.alignment_id])
    else:
        entry = design_commands.active_entry(project, req.alignment_id)
        if entry is None:
            raise ProtocolError(ErrorCode.NOT_FOUND, f"unknown alignment_id '{req.alignment_id}'")
        summary = _design_summary(project, req.alignment_id, entry)
    return msgspec.to_builtins(summary), {}


def handle_design_get(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    """A design and its derived values, from the cached evaluation (T-173, ADR 0015 §9)."""
    project = _require_project(session)
    req = _convert(params, DesignGetParams)
    entry = design_commands.entry_of(project, req.design_id)
    design = entry.design
    evaluation = evaluation_of(project.evaluations, req.design_id, design)
    base = project.base_point or BasePoint(0.0, 0.0, 0.0)
    positions, pi_info = design_views.pi_details(evaluation, base)
    reply = DesignGetResult(
        design_id=req.design_id,
        revision=project.revision,
        status=entry.status,
        keep_chainage_default=design_commands.keep_default(entry.status),
        name=design.name,
        mode=design.mode.value,
        base_mm=design.base_mm,
        pis=tuple(design_commands.pi_to_dto(pi) for pi in design.pis),
        vpis=tuple(design_commands.vpi_to_dto(vpi) for vpi in design.vpis),
        cant=tuple(design_commands.cant_to_dto(cant) for cant in design.cant),
        pi_info=tuple(pi_info),
        vpi_info=tuple(design_views.vpi_details(evaluation)),
        issues=tuple(design_commands.issue_dto(item) for item in evaluation.warnings),
        derived=design_commands.derived_dto(project, entry),
        generated=None
        if entry.generated is None
        else GeneratedDTO(junction=entry.generated.junction, role=entry.generated.role),
        continues=None
        if entry.continues is None
        else ContinuesDTO(leg=entry.continues.leg, end=entry.continues.end, flag=entry.continues.flag),
        line_speed_kmh=entry.line_speed_kmh,
        category=entry.category,
        station_ranges=entry.station_ranges,
        section_regions=tuple(corridor_sections.region_dto(r) for r in entry.section_regions),
    )
    return msgspec.to_builtins(reply), {"pi_position": positions}


REFERENCE_STATIONS_MAX = 65536  # stations per design.reference_station call


def handle_design_reference_station(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    """The station cross-reference of a derived track and its reference (T-178): each station of one, mapped
    to the station of the nearest point on the other, with the signed distance to it. Computed on the two
    tracks' evaluated alignments, the ones their frame tables are baked from."""
    project = _require_project(session)
    req = _convert(params, DesignReferenceStationParams)
    entry = design_commands.derived_entry_of(project, req.design_id)
    reference = design_commands.reference_of(project, entry)
    if reference is None:
        raise ProtocolError(ErrorCode.NOT_FOUND, f"'{entry.design.name}' has lost its reference")
    if len(req.stations) > REFERENCE_STATIONS_MAX:
        raise ProtocolError(
            ErrorCode.BAD_PARAMS, f"at most {REFERENCE_STATIONS_MAX} stations can be mapped at once"
        )
    stations = np.asarray(req.stations, dtype=np.float64)
    if not np.all(np.isfinite(stations)):
        raise ProtocolError(ErrorCode.BAD_PARAMS, "every station must be a finite number")
    derived = evaluation_of(project.evaluations, req.design_id, entry.design).alignment.horizontal
    base = evaluation_of(project.evaluations, reference.row.id, reference.design).alignment.horizontal
    source, target = (base, derived) if req.inverse else (derived, base)
    mapped, offsets = parallel.cross_stations(source, target, stations)
    reply = DesignReferenceStationResult(
        design_id=req.design_id,
        reference_id=reference.row.id,
        stations=tuple(float(s) for s in mapped),
        offsets=tuple(float(y) for y in offsets),
    )
    return msgspec.to_builtins(reply), {}


def handle_design_parallel_default(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    """The spacing rule `design.add_parallel` takes when it is given none (T-178): the project template's, or
    the keyed reason there is none. The client's dialog shows it as the default, and never reads the
    template itself."""
    project = _require_project(session)
    template = design_commands.project_template(project)
    rule, missing = design_commands.default_rule(template)
    reply = DesignParallelDefaultResult(
        template=None if template is None else template.name,
        rule=None if rule is None else design_commands.rule_to_dto(rule),
        missing=missing,
    )
    return msgspec.to_builtins(reply), {}


def _refusal_issue(edit: Any, sentence: str, error: BaseException | None = None) -> IssueDTO:
    """The issue of a refused preview: it names the vertical or horizontal element the edit touches, and
    carries the key and raw values of its sentence when the refusal is keyed (ADR 0019)."""
    key = getattr(error, "key", "")
    args = dict(getattr(error, "message_args", {}))
    vpi = design_views.vpi_index_of(edit)
    if vpi is not None:
        return IssueDTO(element="VPI", index=vpi, severity="error", sentence=sentence, key=key, args=args)
    pi = design_views.pi_index_of(edit)
    if pi is not None:
        return IssueDTO(element="PI", index=pi, severity="error", sentence=sentence, key=key, args=args)
    return IssueDTO(element="CANT", index=0, severity="error", sentence=sentence, key=key, args=args)


def _preview_work(project: ProjectState, req: DesignPreviewParams, base: BasePoint) -> HandlerResult:
    """The preview of one edit, computed on a copy: the design, its evaluation cache and the document are not
    changed (ADR 0015 §8). A refused edit answers with its issue and no ghost."""
    entry = design_commands.entry_of(project, req.design_id)
    try:
        design_commands.refuse_derived_edit(project, entry)
        evaluation = evaluation_of(project.evaluations, req.design_id, entry.design)
        result = design_commands.apply_edit(entry.design, req.edit, evaluation)
    except ProtocolError as exc:
        reply = DesignPreviewResult(
            seq=req.seq, feasible=False, issues=(_refusal_issue(req.edit, exc.message, exc),)
        )
        return msgspec.to_builtins(reply), {}
    span = result.span
    ghost = design_views.ghost(result.evaluation.alignment, span.after[0], span.after[1], req.step_m, base)
    readout = design_views.readouts(result, req.edit)
    reply = DesignPreviewResult(
        seq=req.seq,
        issues=tuple(design_commands.issue_dto(item) for item in result.evaluation.warnings),
        span=design_commands.span_dto(req.design_id, result),
        length_m=readout.length_m,
        delta_m=readout.delta_m,
        radius_m=readout.radius_m,
        clothoid_a_m=readout.clothoid_a_m,
        deflection_rad=readout.deflection_rad,
        grade_in=readout.grade_in,
        grade_out=readout.grade_out,
        vertical_curve_m=readout.vertical_curve_m,
    )
    blobs = {"station": ghost.station, "position": ghost.position, "profile": ghost.profile}
    return msgspec.to_builtins(reply), blobs


async def handle_design_preview(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    """A preview of a design edit (T-173, ADR 0015 §8). Previews of a project are evaluated one at a time, and
    a preview that a newer one of the same design has superseded is answered `superseded` without evaluation:
    a burst of drags evaluates at most the one in progress and the newest."""
    project = _require_project(session)
    req = _convert(params, DesignPreviewParams)
    design_commands.entry_of(project, req.design_id)
    if not (math.isfinite(req.step_m) and req.step_m > 0.0):
        raise ProtocolError(ErrorCode.BAD_PARAMS, f"step_m must be > 0, got {req.step_m}")
    project.preview_seq[req.design_id] = max(project.preview_seq.get(req.design_id, req.seq), req.seq)
    base = project.base_point or BasePoint(0.0, 0.0, 0.0)
    async with project.preview_lock:
        if project.preview_seq.get(req.design_id) != req.seq:
            return msgspec.to_builtins(DesignPreviewResult(seq=req.seq, superseded=True)), {}
        return await _offload(session, _preview_work, project, req, base)


async def handle_design_export(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    """The designs as one LandXML file (T-173, ADR 0015 §10): their chainage breaks as `StaEquation`, and the
    warnings of what COYPU will not read as written (F99, F100). The file is written as `project.save` writes
    one: absolute, outside the repository, in an existing folder, and replacing a file of the same name."""
    project = _require_project(session)
    req = _convert(params, DesignExportParams)
    if not req.design_ids:
        raise ProtocolError(ErrorCode.BAD_PARAMS, "design_ids must not be empty")
    if req.krovak_tokens not in ("positive", "negative"):
        raise ProtocolError(ErrorCode.BAD_PARAMS, "krovak_tokens must be 'positive' or 'negative'")
    if project.crs is None:
        raise ProtocolError(ErrorCode.BAD_PARAMS, "the project has no CRS; set one before exporting")
    entries = [design_commands.entry_of(project, design_id) for design_id in req.design_ids]
    out_path = _checked_output_path(req.path)
    if not out_path.parent.is_dir():
        raise ProtocolError(ErrorCode.BAD_PARAMS, f"the folder of '{out_path}' does not exist")
    crs = project.crs
    designs = [entry.design for entry in entries]

    def work() -> tuple[bytes, tuple[str, ...], int]:
        alignments = [
            evaluation_of(project.evaluations, design_id, entry.design).alignment
            for design_id, entry in zip(req.design_ids, entries, strict=True)
        ]
        data, warnings, equations = design_views.landxml_file(
            alignments,
            designs,
            crs,
            req.krovak_tokens,
            project_settings.height_system(project.settings, crs.epsg),
        )
        out_path.write_bytes(data)
        return data, warnings, equations

    try:
        _, warnings, equations = await _offload(session, work)
    except ValueError as exc:
        raise ProtocolError(ErrorCode.BAD_PARAMS, str(exc)) from exc
    reply = DesignExportResult(
        path=str(out_path),
        design_count=len(designs),
        station_equations=equations,
        warnings=warnings,
    )
    return msgspec.to_builtins(reply), {}


# --- starting a design: templates, drawing and CSV (T-176) -------------------------------------------------


def handle_template_list(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    """The built-in templates and the user's own, each with its load error when it has one."""
    _require_hello(session)
    entries = tuple(design_start.template_dto(entry) for entry in design_start.templates.list_templates())
    return msgspec.to_builtins(TemplateListResult(templates=entries)), {}


async def _ground_heights(session: Session, project: ProjectState, points: Sequence[tuple[float, float]]):
    """The bare-ground height under each point, 0 where no terrain covers it or the project has none."""
    if not points:
        return ()
    if not _terrain_snapshot(project):
        return tuple(0.0 for _ in points)
    cache = await _ensure_terrain(session, project)
    stack = cache.stack
    if stack is None or not stack.surfaces:
        return tuple(0.0 for _ in points)
    east = np.array([point[0] for point in points], dtype=np.float64)
    north = np.array([point[1] for point in points], dtype=np.float64)
    heights, _ = stack.heights_and_source(east, north, bare_ground=True)
    return tuple(float(h) if math.isfinite(float(h)) else 0.0 for h in heights)


async def handle_design_create_from_points(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    """A design drawn through clicked points (T-176, contract item 3), as one command."""
    project = _require_project(session)
    req = _convert(params, DesignCreateFromPointsParams)
    for e, n in req.points:
        if not (math.isfinite(e) and math.isfinite(n)):
            raise ProtocolError(ErrorCode.BAD_PARAMS, "every point needs finite coordinates")
    template = design_start.template_for(project, req.template)
    ends = [req.points[0], req.points[-1]] if len(req.points) >= 2 else []
    heights = await _ground_heights(session, project, ends)
    request = design_start.DrawRequest(req, template, (heights[0], heights[1]) if heights else (0.0, 0.0))
    command = commands.COMMANDS["design.create_from_points"]
    return commands.run(session, project, command, request, params, _snapshot), {}


async def handle_design_import_csv(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    """The PIs and VPIs of a design from CSV files (T-176, contract item 6). The files are read and checked
    off the event loop, then the change runs as one command."""
    project = _require_project(session)
    req = _convert(params, DesignImportCsvParams)
    if req.pis_path is None and req.vpis_path is None:
        raise ProtocolError(ErrorCode.BAD_PARAMS, "give pis_path, vpis_path or both")
    if req.design_id is None and req.pis_path is None:
        raise ProtocolError(ErrorCode.BAD_PARAMS, "a new design needs pis_path")
    if req.design_id is not None:
        design_commands.entry_of(project, req.design_id)
    paths_in = {
        field: design_start.csv_path(raw, field)
        for field, raw in (("pis_path", req.pis_path), ("vpis_path", req.vpis_path))
        if raw is not None
    }
    for path in paths_in.values():
        if not path.is_file():
            raise ProtocolError(ErrorCode.NOT_FOUND, f"no such file: {path}")
    crs = project.crs

    def read() -> tuple[tuple[PiRow, ...] | None, tuple[VpiRow, ...] | None]:
        pis_rows = design_csv.read_pis_csv(paths_in["pis_path"], crs=crs) if "pis_path" in paths_in else None
        vpis_rows = design_csv.read_vpis_csv(paths_in["vpis_path"]) if "vpis_path" in paths_in else None
        return pis_rows, vpis_rows

    try:
        pis_rows, vpis_rows = await _offload(session, read)
    except design_csv.DesignCsvError as exc:
        raise ProtocolError(ErrorCode.BAD_PARAMS, str(exc)) from None
    except OSError as exc:
        raise ProtocolError(ErrorCode.BAD_PARAMS, f"the file cannot be read: {exc.strerror}") from None
    template = design_start.template_for(project, None)
    ends: list[tuple[float, float]] = []
    if req.design_id is None and vpis_rows is None and pis_rows:
        ends = [(pis_rows[0].e, pis_rows[0].n), (pis_rows[-1].e, pis_rows[-1].n)]
    heights = await _ground_heights(session, project, ends)
    name = design_start.name_of(paths_in.get("pis_path") or paths_in["vpis_path"])
    request = design_start.CsvImportRequest(
        req, pis_rows, vpis_rows, template, (heights[0], heights[1]) if heights else (0.0, 0.0), name
    )
    command = commands.COMMANDS["design.import_csv"]
    return commands.run(session, project, command, request, params, _snapshot), {}


async def handle_design_export_csv(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    """A design's PIs and VPIs as CSV files (T-176, contract item 6). Read-only. Each file is written as
    `project.save` writes one: absolute, outside the repository, in an existing folder."""
    project = _require_project(session)
    req = _convert(params, DesignExportCsvParams)
    if req.pis_path is None and req.vpis_path is None:
        raise ProtocolError(ErrorCode.BAD_PARAMS, "give pis_path, vpis_path or both")
    if req.order is not None and req.order not in design_csv.ORDERS:
        raise ProtocolError(ErrorCode.BAD_PARAMS, f"order must be EN or NE, got '{req.order}'")
    entry = design_commands.entry_of(project, req.design_id)
    targets: dict[str, Path] = {}
    for field, raw in (("pis_path", req.pis_path), ("vpis_path", req.vpis_path)):
        if raw is None:
            continue
        path = _checked_output_path(str(design_start.csv_path(raw, field)))
        if not path.parent.is_dir():
            raise ProtocolError(ErrorCode.BAD_PARAMS, f"the folder of '{path}' does not exist")
        targets[field] = path
    order = req.order or design_csv.native_order(project.crs)
    design = entry.design
    crs = project.crs

    def work() -> tuple[str, ...]:
        warnings: list[str] = []
        if "pis_path" in targets:
            warnings += design_csv.write_pis_csv(targets["pis_path"], design, crs=crs, order=order)
        if "vpis_path" in targets:
            warnings += design_csv.write_vpis_csv(targets["vpis_path"], design)
        return tuple(warnings)

    try:
        warnings = await _offload(session, work)
    except (OSError, ValueError) as exc:
        raise ProtocolError(ErrorCode.BAD_PARAMS, str(exc)) from exc
    reply = DesignExportCsvResult(
        pis_path=str(targets["pis_path"]) if "pis_path" in targets else None,
        vpis_path=str(targets["vpis_path"]) if "vpis_path" in targets else None,
        order=order,
        warnings=warnings,
    )
    return msgspec.to_builtins(reply), {}


# --- placement (T-191, ADR 0022) ------------------------------------------------------------------------


async def _ground_sampler(session: Session, project: ProjectState) -> placement_views.Ground | None:
    """The bare-ground height at one point, None where no terrain covers it; None without known ground
    (`sections.known_ground`)."""
    if not _terrain_snapshot(project):
        return None
    known = corridor_sections.known_ground(project, (await _ensure_terrain(session, project)).stack)
    if known is None:
        return None

    def ground(e: float, n: float) -> float | None:
        heights, _ = known(np.array([e]), np.array([n]))
        value = float(heights[0])
        return value if math.isfinite(value) else None

    return ground


async def handle_object_preview(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    """The ghost of an item at the pointer (T-191). Previews are evaluated one at a time, and one that a
    newer one has superseded is answered `superseded`, as `design.preview` does."""
    project = _require_project(session)
    req = _convert(params, ObjectPreviewParams)
    cache = project.placement
    cache.preview_seq = max(cache.preview_seq, req.seq)
    reference = placement_views.preview_height_ref(project, req)
    ground = await _ground_sampler(session, project) if reference == "ground" else None
    async with cache.preview_lock:
        if cache.preview_seq != req.seq:
            return msgspec.to_builtins(ObjectPreviewResult(seq=req.seq, superseded=True)), {}
        return await _offload(session, placement_views.preview_work, project, req, ground)


# --- measure.points (T-202) ---------------------------------------------------------------------------------


async def handle_measure_points(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    """The measure tool's points (T-202). A ghost's request (`seq` above 0) is evaluated one at a time, and
    one that a newer one has superseded is answered `superseded`, as `object.preview` does."""
    project = _require_project(session)
    req = _convert(params, wire.MeasurePointsParams)
    snapping = any(point.snap for point in req.points)
    ground = await _ground_sampler(session, project) if snapping and req.snap.height_ref == "ground" else None
    if req.seq <= 0:
        return await _offload(session, measure_views.points_work, project, req, ground)
    state = project.measure_preview
    state.seq = max(state.seq, req.seq)
    async with state.lock:
        if state.seq != req.seq:
            return msgspec.to_builtins(wire.MeasurePointsResult(seq=req.seq, superseded=True)), {}
        return await _offload(session, measure_views.points_work, project, req, ground)


# --- structures (T-195) -------------------------------------------------------------------------------------


async def _structure_heights(session: Session, project: ProjectState):
    """The known bare ground of the terrain stack current when the request was ordered, or None
    (`sections.known_ground`)."""
    return corridor_sections.known_ground(project, (await _ensure_terrain(session, project)).stack)


def handle_structure_list(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = _require_project(session)
    req = _convert(params, wire.StructureListParams)
    return msgspec.to_builtins(structure_views.list_result(project, req)), {}


async def handle_structure_get(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    """One structure with its layout, laid out off the event loop."""
    project = _require_project(session)
    req = _convert(params, wire.StructureGetParams)
    structure_views.structure_row(project, req.id)  # refused before the terrain is built
    heights = await _structure_heights(session, project)
    row, record, item = structure_views.get_request(project, req, heights)
    return await _offload(session, structure_views.get_work, project, item, row, record, heights)


async def handle_structure_mesh(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = _require_project(session)
    req = _convert(params, wire.StructureMeshParams)
    structure_views.structure_row(project, req.id)
    heights = await _structure_heights(session, project)
    row, _record, item = structure_views.get_request(project, wire.StructureGetParams(req.id), heights)
    return await _offload(session, structure_views.mesh_work, project, item, row, heights)


async def handle_structure_preview(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    """The ghost of a structure over a range (T-195). Previews are evaluated one at a time, and one that a
    newer one has superseded is answered `superseded`, as `object.preview` does."""
    project = _require_project(session)
    req = _convert(params, wire.StructurePreviewParams)
    state = project.structure_preview
    state.seq = max(state.seq, req.seq)
    heights = await _structure_heights(session, project)
    async with state.lock:
        if state.seq != req.seq:
            return msgspec.to_builtins(wire.StructurePreviewResult(seq=req.seq, superseded=True)), {}
        inputs = structure_views.preview_inputs(project, req, heights)
        return await _offload(session, structure_views.preview_work, inputs, req, heights)


async def handle_assembly_preview(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    """The assembly editor's view of a text (T-194). Previews are evaluated one at a time, and one that a
    newer one has superseded is answered `superseded`, as `object.preview` does."""
    project = _require_project(session)
    req = _convert(params, AssemblyPreviewParams)
    cache = project.placement
    cache.assembly_seq = max(cache.assembly_seq, req.seq)
    async with cache.preview_lock:
        if cache.assembly_seq != req.seq:
            return msgspec.to_builtins(AssemblyPreviewResult(seq=req.seq, superseded=True)), {}
        return await _offload(session, assembly_editor.preview_work, project, req)


async def _scatter_heights(session: Session, project: ProjectState, spec: Any) -> tuple[float, ...]:
    """The ground under a scatter's points, in their seeded order; nothing for an array."""
    if not isinstance(spec, ScatterSpecDTO):
        return ()
    unknown = corridor_sections.ground_unknown(project)
    if unknown is not None:  # T-317: objects set on another ground would stay there once it is back
        raise refusal(ErrorCode.BAD_PARAMS, unknown)
    domain = placement_commands.spec_of(spec)
    try:
        points, _yaw = await _offload(session, placement_generators.scatter_points, domain)
    except PlacementError as exc:
        raise placement_scene.refusal(exc) from None
    return tuple(await _ground_heights(session, project, [(float(e), float(n)) for e, n in points]))


async def handle_generator_preview(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    """The ghost of a generator (T-193): what `generator.create` would make, with nothing written. Previews
    are evaluated one at a time, and one that a newer one has superseded is answered `superseded`."""
    project = _require_project(session)
    req = _convert(params, GeneratorPreviewParams)
    cache = project.placement
    cache.generator_seq = max(cache.generator_seq, req.seq)
    heights = await _scatter_heights(session, project, req.spec)
    async with cache.preview_lock:
        if cache.generator_seq != req.seq:
            return msgspec.to_builtins(GeneratorPreviewResult(seq=req.seq, superseded=True)), {}
        if isinstance(req.spec, RuleSpecDTO):
            return await _offload(session, rule_generators.preview_work, project, req)
        return await _offload(session, placement_views.generator_preview_work, project, req, heights)


async def handle_generator_create(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = _require_project(session)
    req = _convert(params, GeneratorCreateParams)
    heights = await _scatter_heights(session, project, req.spec)
    request = placement_commands.GeneratorRequest(req, heights)
    return commands.run(
        session, project, commands.COMMANDS["generator.create"], request, params, _snapshot
    ), {}


async def handle_generator_set(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = _require_project(session)
    req = _convert(params, GeneratorSetParams)
    spec: Any = req.spec
    if spec is None:
        row = project.design.get(req.id)
        if row is not None and row.kind == placement_rows.GENERATOR_KIND:
            spec = placement_commands.spec_dto(placement_rows.generator_of(row.data).spec)
    heights = await _scatter_heights(session, project, spec)
    request = placement_commands.GeneratorRequest(req, heights)
    return commands.run(session, project, commands.COMMANDS["generator.set"], request, params, _snapshot), {}


DISPATCH: dict[str, Handler] = {
    "session.hello": handle_session_hello,
    "session.ping": handle_session_ping,
    "job.cancel": handle_job_cancel,
    "project.new": handle_project_new,
    "project.get": handle_project_get,
    "project.save": handle_project_save,
    "project.open": handle_project_open,
    "import.landxml": handle_import_landxml,
    "import.coypu": handle_import_coypu,
    "import.kinematics": handle_import_kinematics,
    "import.inspect": handle_import_inspect,
    "import.run": handle_import_run,
    "source.list": handle_source_list,
    "source.get": handle_source_get,
    "source.update": command_handler("source.update"),
    "history.list": handle_history_list,
    "history.undo": handle_history_undo,
    "history.redo": handle_history_redo,
    "history.goto": handle_history_goto,
    "source.remove": handle_source_remove,
    "source.changes": handle_source_changes,
    "context.override": command_handler("context.override"),
    "context.overrides": handle_context_overrides,
    "plugins.list": handle_plugins_list,
    "crs.search": handle_crs_search,
    "import.formats": handle_import_formats,
    "alignment.frame_table": handle_alignment_frame_table,
    "alignment.track_mesh": handle_alignment_track_mesh,
    "alignment.ground_profile": handle_alignment_ground_profile,
    "alignment.bands": handle_alignment_bands,
    "alignment.update": command_handler("alignment.update"),
    "terrain.tiles": handle_terrain_tiles,
    "terrain.tile": handle_terrain_tile,
    "context.tiles": handle_context_tiles,
    "context.tile": handle_context_tile,
    "basemap.get": handle_basemap_get,
    "context.mesh": handle_context_mesh,
    "imagery.tiles": handle_imagery_tiles,
    "imagery.tile": handle_imagery_tile,
    "alignment.envelope": handle_alignment_envelope,
    "run.list": handle_run_list,
    "run.get": handle_run_get,
    "kinematics.compute": handle_kinematics_compute,
    "speeds.get": handle_speeds_get,
    "catalogue.vehicles": handle_catalogue_vehicles,
    "trainset.create": command_handler("trainset.create"),
    "trainset.set_livery": command_handler("trainset.set_livery"),
    "trainset.get": handle_trainset_get,
    "variant.create": command_handler("variant.create"),
    "variant.rename": command_handler("variant.rename"),
    "variant.set_note": command_handler("variant.set_note"),
    "variant.set_preferred": command_handler("variant.set_preferred"),
    "variant.delete": command_handler("variant.delete"),
    "variant.list": handle_variant_list,
    "variant.activate": handle_variant_activate,
    "variant.compare": handle_variant_compare,
    "entity.set_status": command_handler("entity.set_status"),
    "entity.set_stage": command_handler("entity.set_stage"),
    "entity.set_props": command_handler("entity.set_props"),
    "entity.props_schema": handle_entity_props_schema,
    "entity.get": handle_entity_get,
    "stage.create": command_handler("stage.create"),
    "stage.update": command_handler("stage.update"),
    "stage.reorder": command_handler("stage.reorder"),
    "stage.delete": command_handler("stage.delete"),
    "stage.list": handle_stage_list,
    "view.capture": handle_view_capture,
    "view.capture_result": handle_view_capture_result,
    "alignment.list": handle_alignment_list,
    "alignment.get": handle_alignment_get,
    "design.create": command_handler("design.create"),
    "design.derive": command_handler("design.derive"),
    "design.edit": command_handler("design.edit"),
    "design.delete": command_handler("design.delete"),
    "design.add_parallel": command_handler("design.add_parallel"),
    "design.set_spacing_rule": command_handler("design.set_spacing_rule"),
    "design.set_parallel_extent": command_handler("design.set_parallel_extent"),
    "design.detach": command_handler("design.detach"),
    "design.set_line_speed": command_handler("design.set_line_speed"),
    "design.reference_station": handle_design_reference_station,
    "design.parallel_default": handle_design_parallel_default,
    "design.preview": handle_design_preview,
    "design.get": handle_design_get,
    "design.export_landxml": handle_design_export,
    "template.list": handle_template_list,
    "design.create_from_points": handle_design_create_from_points,
    "design.import_csv": handle_design_import_csv,
    "design.export_csv": handle_design_export_csv,
    "section.list": handle_section_list,
    "section.assign": command_handler("section.assign"),
    "section.get_text": handle_section_get_text,
    "section.update_parameters": command_handler("section.update_parameters"),
    "section.replace_text": command_handler("section.replace_text"),
    "section.duplicate": command_handler("section.duplicate"),
    "corridor.build": handle_corridor_build,
    "corridor.section": handle_corridor_section,
    "corridor.surface_mesh": handle_corridor_surface_mesh,
    "corridor.volumes": handle_corridor_volumes,
    "catalogue.list": placement_views.handle_catalogue_list,
    "catalogue.import": command_handler("catalogue.import"),
    "object.preview": handle_object_preview,
    "object.place": command_handler("object.place"),
    "object.move": command_handler("object.move"),
    "object.set": command_handler("object.set"),
    "object.delete": command_handler("object.delete"),
    "generator.preview": handle_generator_preview,
    "generator.create": handle_generator_create,
    "generator.set": handle_generator_set,
    "generator.delete": command_handler("generator.delete"),
    "generator.rerun_outdated": command_handler("generator.rerun_outdated"),
    "object.list": placement_views.handle_object_list,
    "object.get": placement_views.handle_object_get,
    "object.mesh": placement_views.handle_object_mesh,
    "object.instances": placement_views.handle_object_instances,
    "rule.list": rule_generators.handle_rule_list,
    "generator.mesh": rule_meshes.handle_generator_mesh,
    "rules.list": rule_checks.handle_rules_list,
    "rules.import": command_handler("rules.import"),
    "rules.set_active": command_handler("rules.set_active"),
    "checks.run": rule_checks.handle_checks_run,
    "checks.issues": rule_checks.handle_checks_issues,
    "checks.note": command_handler("checks.note"),
    "junction.families": junction_views.handle_junction_families,
    "junction.family_import": command_handler("junction.family_import"),
    "junction.preview": junction_views.handle_junction_preview,
    "junction.place": command_handler("junction.place"),
    "junction.set": command_handler("junction.set"),
    "junction.delete": command_handler("junction.delete"),
    "junction.list": junction_views.handle_junction_list,
    "junction.get": junction_views.handle_junction_get,
    "network.get": junction_views.handle_network_get,
    "topology.validate": junction_views.handle_topology_validate,
    "junction.mesh": junction_views.handle_junction_mesh,
    "model.import": handle_model_import,
    "model.make_item": command_handler("model.make_item"),
    "structure.list": handle_structure_list,
    "structure.get": handle_structure_get,
    "structure.preview": handle_structure_preview,
    "structure.place": command_handler("structure.place"),
    "structure.set": command_handler("structure.set"),
    "structure.delete": command_handler("structure.delete"),
    "structure.mesh": handle_structure_mesh,
    "assembly.preview": handle_assembly_preview,
    "assembly.edit": assembly_editor.handle_assembly_edit,
    "assembly.format": assembly_editor.handle_assembly_format,
    "measure.points": handle_measure_points,
}
