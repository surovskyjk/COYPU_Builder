"""The IFC export's view of the session's project (ADR 0024, T-222 contract 6; T-224 A contract 1 to 4).

`snapshot_of` reads the project on the event loop and copies what an export reads into frozen values, so the
export runs on a worker thread against the state at the job's start (ADR 0013 §8). Designs take their role
from their mode: a road design is a carriageway, every other design a track. The objects and the structures
(T-224 B) take their poses, parts and layouts from `ifc_elements`; any other design row is listed with no
role, so an export reports it as unmapped.

The geometry of the elements (T-224 A) is computed when the export asks for it, on its worker thread: the
snapshot keeps only what it needs (the alignments, the corridor's sections and the junctions' solved
components, all immutable), so the event loop does not bake a mesh.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from functools import partial
from typing import Any

import numpy as np

from coypu_design.alignment.alignment_design import Infeasible
from coypu_design.junctions import FamilyError, JunctionInfeasible
from coypu_design.quantities.records import QuantityResult
from coypu_design.sections.evaluate import CrossSection
from coypu_design.track import (
    SleeperRun,
    TrackRange,
    default_range,
    in_chunk,
    run_stations,
)
from coypu_document import migrations
from coypu_io_ifc import spatial
from coypu_io_ifc.errors import refuse
from coypu_io_ifc.view import (
    BoxPose,
    BreakInfo,
    EntityInfo,
    ItemMesh,
    JunctionPart,
    JunctionRail,
    ProjectInfo,
    StageInfo,
    TerrainTileInfo,
    TrackPiece,
    VariantInfo,
    WorldMesh,
)
from coypu_io_mesh.corridor_solids import course_solids, earthwork_solids
from coypu_io_mesh.junction_mesh import bearer_poses, rail_bodies
from coypu_io_mesh.track import rail_world, track_pieces
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.lrs import frames
from coypu_kernel.sampling import bake_stations
from coypu_kernel.terrain_surface import TerrainStack
from coypu_protocol.spec import ErrorCode
from coypu_server import ifc_elements, track_detail
from coypu_server.design_cache import evaluation_of
from coypu_server.errors import ProtocolError
from coypu_server.ifc_terrain import terrain_tiles as clip_terrain
from coypu_server.session import ProjectState

HEIGHT_SYSTEM_BY_EPSG = {5514: "Bpv"}
"""The height system a project's CRS implies.

Křovák, EPSG:5514, is the Czech Baltic height, Bpv. A project has no height system of its own, so the
export gives this one.
"""
JUNCTION_KIND = "junction"
STRUCTURE_KIND = "structure"
CABLE_ROUTE_KIND = "cable_route"
OBJECT_KIND = "object"
NO_ROLE = ""
_STATION_EPS_M = 1e-9


@dataclass(frozen=True)
class SnapshotIfcView:
    """An `IfcExportView` over values copied from the project at the job's start. `stack` is the project's
    terrain stack, built before the job starts, or None when the project has no terrain (T-225)."""

    project_info: ProjectInfo
    variant_info: VariantInfo
    revision: int
    items: tuple[EntityInfo, ...]
    stage_infos: tuple[StageInfo, ...] = ()
    stack: TerrainStack | None = None
    meshes: Mapping[str, ItemMesh] = field(default_factory=dict)
    quantity: ifc_elements.QuantitySource | None = None

    def project(self) -> ProjectInfo:
        return self.project_info

    def variant(self) -> VariantInfo:
        return self.variant_info

    def cursor_revision(self) -> int:
        return self.revision

    def entities(self) -> Sequence[EntityInfo]:
        return self.items

    def stages(self) -> Sequence[StageInfo]:
        return self.stage_infos

    def terrain_tiles(self, buffer_m: float) -> Sequence[TerrainTileInfo] | None:
        if self.stack is None:
            return None
        alignments: list[Alignment] = [
            item.alignment for item in self.items if item.role == "track" and item.alignment is not None
        ]
        return clip_terrain(self.stack, alignments, buffer_m)

    def item_meshes(self) -> Mapping[str, ItemMesh]:
        return self.meshes

    def quantities(self) -> QuantityResult | None:
        return None if self.quantity is None else self.quantity.quantities()


def preferred_variant_id(project: ProjectState) -> str:
    for variant in project.variants:
        if variant.preferred:
            return variant.id
    return migrations.base_variant_id(project.project_id)


def _crs_code(project: ProjectState) -> str | None:
    if project.crs is None or project.crs.epsg is None:
        return None
    return f"EPSG:{project.crs.epsg}"


def _project_info(project: ProjectState) -> ProjectInfo:
    epsg = None if project.crs is None else project.crs.epsg
    base = project.base_point
    return ProjectInfo(
        id=str(uuid.UUID(project.project_id)),
        name=project.name,
        crs_code=_crs_code(project),
        height_system=HEIGHT_SYSTEM_BY_EPSG.get(epsg) if epsg is not None else None,
        base_point=None if base is None else (base.easting, base.northing, base.height),
    )


def canonical_id(project: ProjectState, entity_id: str) -> str | None:
    """The id a design row holds for `entity_id`, read as a UUID, or None when no row has it."""
    try:
        wanted = uuid.UUID(entity_id)
    except ValueError:
        return None
    for row_id in project.design:
        if uuid.UUID(row_id) == wanted:
            return row_id
    return None


def _props(text: str | None) -> dict[str, Any]:
    if not text:
        return {}
    decoded = json.loads(text)
    return decoded if isinstance(decoded, dict) else {}


def _override_pair(project: ProjectState, row_id: str) -> tuple[str, str | None] | None:
    record = project.ifc_map.get(row_id)
    return None if record is None else (record.ifc_class, record.predefined_type)


def _reference_of(entry: Any) -> str | None:
    """The id of a derived track's reference design (its lineage), or None for a design that is not
    derived."""
    if entry.derived is None:
        return None
    try:
        return str(uuid.UUID(entry.derived.reference))
    except ValueError:
        return None


def _design_geometry(project: ProjectState, row_id: str) -> dict[str, Any]:
    """The alignment, chainage breaks, reference and generated flag of a design row (T-223 A); empty for a
    design that cannot be built, so its part is still written and its alignment is not."""
    entry = project.design_entry(row_id)
    if entry is None:
        return {}
    alignment = None
    try:
        alignment = evaluation_of(project.evaluations, row_id, entry.design).alignment
    except Infeasible:
        alignment = None
    reference = _reference_of(entry)
    return {
        "alignment": alignment,
        "breaks": tuple(
            BreakInfo(station=item.station, back=item.back, ahead=item.ahead)
            for item in entry.design.chainage_breaks
        ),
        "reference_track": reference,
        "generated": entry.generated is not None,
    }


# --- the element geometry (T-224 A) ------------------------------------------------------------------------


@dataclass(frozen=True)
class JunctionSolve:
    """A junction solved at the snapshot: its components' sides and head width, and its solved record."""

    solved: Any
    sides: tuple[int, ...]
    head_width_m: float


@dataclass(frozen=True)
class TrackCapture:
    """What a track's elements read, copied at the snapshot: its alignment, its section regions' ranges (by
    index), the ranges its junctions occupy and its structures clear, its built corridor's sections (None
    when it has no fresh corridor) and each region's areas (code and point codes).
    """

    alignment: Alignment
    regions: tuple[tuple[float, float], ...]
    junction_ranges: tuple[tuple[float, float], ...]
    structure_ranges: tuple[tuple[float, float], ...]
    sections: tuple[CrossSection, ...] | None
    areas: tuple[tuple[tuple[str, tuple[str, ...]], ...], ...]
    ranges: tuple[TrackRange, ...] = ()
    """The sleepers, fastenings and rails along the track (T-279); none is the mode's default."""

    def track_ranges(self) -> tuple[TrackRange, ...]:
        if self.ranges:
            return self.ranges
        alignment = self.alignment
        s0, s1 = float(alignment.station_start), float(alignment.station_end)
        return (replace(default_range(s0, s1, alignment.mode.value), grid_start=s0),)


@dataclass
class TrackElements:
    """The geometry of one track: its rails and sleepers, and its corridor bodies. Each call yields the pieces
    afresh, one at a time, so the export holds one piece's meshes at once (the baked base stations are kept).
    """

    capture: TrackCapture
    _base: np.ndarray | None = field(default=None, repr=False)

    def base_stations(self) -> np.ndarray:
        if self._base is None:
            self._base = bake_stations(self.capture.alignment, 1.0, 0.002)
        return self._base

    def rail_pieces(self) -> Iterator[TrackPiece]:
        return self._build_rails()

    def corridor_pieces(self) -> Iterator[TrackPiece]:
        return self._build_corridor()

    def _build_rails(self) -> Iterator[TrackPiece]:
        capture = self.capture
        alignment = capture.alignment
        s0, s1 = alignment.station_start, alignment.station_end
        pieces = track_pieces(s0, s1, regions=capture.regions, blocked=capture.junction_ranges)
        ranges = capture.track_ranges()
        stations = [
            run_stations(
                SleeperRun(
                    item.station_from,
                    item.station_to,
                    item.spacing_m if item.has_sleepers else 0.0,
                    item.grid_start,
                ),
                last=item is ranges[-1],
                excluded=capture.junction_ranges,
            )
            for item in ranges
        ]
        for piece in pieces:
            own = track_detail.range_at(ranges, (piece.lo + piece.hi) / 2.0)
            left, right = rail_world(
                alignment,
                piece.lo,
                piece.hi,
                base_stations=self.base_stations(),
                pivot=alignment.cant.pivot,
                track=own if own.explicit else None,
            )
            rails = (
                ("rail_left", _mesh(left.vertices, left.indices)),
                ("rail_right", _mesh(right.vertices, right.indices)),
            )
            last = piece.hi >= s1 - _STATION_EPS_M
            sleepers = tuple(
                pose
                for item, held in zip(ranges, stations, strict=True)
                for pose in _sleeper_poses(alignment, held[in_chunk(held, piece.lo, piece.hi, last)], item)
            )
            yield TrackPiece(
                key=piece.key,
                station_from=piece.lo,
                station_to=piece.hi,
                start=frames(alignment, np.array([piece.lo]), alignment.cant.pivot).origin[0].copy(),
                rails=rails,
                sleepers=sleepers,
                sleeper_type=own.sleeper_type if own.explicit else None,
                rail_type=own.rail_profile if own.explicit else None,
            )

    def _build_corridor(self) -> Iterator[TrackPiece]:
        capture = self.capture
        if capture.sections is None:
            return
        alignment = capture.alignment
        s0, s1 = alignment.station_start, alignment.station_end
        blocked = (*capture.junction_ranges, *capture.structure_ranges)
        pieces = track_pieces(s0, s1, regions=capture.regions, blocked=blocked)
        for piece in pieces:
            region_sections = [s for s in capture.sections if s.region == piece.region]
            if not region_sections:
                continue
            areas = dict(capture.areas[piece.region]) if piece.region < len(capture.areas) else {}
            courses = course_solids(region_sections, areas, piece.lo, piece.hi) if areas else {}
            earth = earthwork_solids(region_sections, piece.lo, piece.hi)
            yield TrackPiece(
                key=piece.key,
                station_from=piece.lo,
                station_to=piece.hi,
                start=frames(alignment, np.array([piece.lo]), alignment.cant.pivot).origin[0].copy(),
                courses=tuple((code, _solid_mesh(solid)) for code, solid in courses.items()),
                earthworks=tuple((kind, _solid_mesh(solid)) for kind, solid in earth.items()),
            )


def _mesh(vertices: np.ndarray, indices: np.ndarray) -> WorldMesh:
    return WorldMesh(
        np.asarray(vertices, dtype=np.float64), np.asarray(indices, dtype=np.int32).reshape(-1, 3)
    )


def _solid_mesh(solid: Any) -> WorldMesh:
    return WorldMesh(
        np.asarray(solid.vertices, dtype=np.float64), np.asarray(solid.triangles, dtype=np.int32)
    )


def _sleeper_poses(alignment: Alignment, stations: np.ndarray, item: TrackRange) -> tuple[BoxPose, ...]:
    """The sleeper boxes at `stations` with the size of their range: each sleeper's frame (the track's),
    dropped along its up axis so that its top is the range's rail seat (`TrackRange.sleeper_drop_m`).
    """
    if len(stations) == 0:
        return ()
    fr = frames(alignment, stations, alignment.cant.pivot)
    origins = fr.origin - item.sleeper_drop_m * fr.up
    return tuple(
        BoxPose(
            origin=origins[i].copy(),
            along=fr.tangent[i].copy(),
            across=fr.left[i].copy(),
            up=fr.up[i].copy(),
            width_m=item.sleeper_width_m,
            length_m=item.sleeper_length_m,
            height_m=item.sleeper_height_m,
        )
        for i in range(len(stations))
    )


def _junction_part(solve: JunctionSolve) -> JunctionPart:
    """The rails and bearers of a junction, in absolute project coordinates (T-187's components, meshed as the
    wire meshes them).
    """
    solved = solve.solved
    components = solved.solution.components
    main = solved.main
    bodies = rail_bodies(main, components, solve.sides, head_width_m=solve.head_width_m)
    rails = tuple(
        JunctionRail(role=body.role, track=body.track, mesh=_mesh(body.vertices, body.triangles))
        for body in bodies
    )
    bearers = tuple(
        BoxPose(
            origin=pose.origin,
            along=pose.along,
            across=pose.across,
            up=pose.up,
            width_m=pose.width_m,
            length_m=pose.length_m,
            height_m=pose.depth_m,
        )
        for pose in bearer_poses(main, components.bearers, main.cant.pivot)
    )
    return JunctionPart(rails=rails, bearers=bearers)


def _solve_junctions(project: ProjectState, variant: str) -> dict[str, JunctionSolve]:
    """Every junction of `variant` solved at the snapshot. A junction the solver refuses has no part."""
    from coypu_server import junction_core
    from coypu_server.junction_views import rail_sides

    solves: dict[str, JunctionSolve] = {}
    for junction_id, (row, record) in junction_core.rows(project).items():
        if row.variant_id != variant:
            continue
        try:
            solved = junction_core.solve_record(project, junction_id, record)
        except (FamilyError, JunctionInfeasible):  # a refused junction has no part; the others still export
            continue
        family = solved.family.family
        head = 0.072 if family.rail is None else float(family.rail.head_width_m)
        solves[junction_id] = JunctionSolve(solved, rail_sides(project, solved), head)
    return solves


def _junction_ranges_of(solves: dict[str, JunctionSolve], row_id: str) -> tuple[tuple[float, float], ...]:
    from coypu_server.junction_core import design_extent

    ranges: list[tuple[float, float]] = []
    wanted = uuid.UUID(row_id)
    for solve in solves.values():
        for track, lo, hi in design_extent(solve.solved):
            try:
                if uuid.UUID(track) == wanted:
                    ranges.append((float(lo), float(hi)))
            except ValueError:
                continue
    return tuple(ranges)


def _track_capture(
    project: ProjectState, row_id: str, alignment: Alignment | None, solves: dict[str, JunctionSolve]
) -> TrackCapture | None:
    from coypu_server import sections as corridor_sections
    from coypu_server.structure_scene import clearances_of

    if alignment is None:
        return None
    entry = project.design_entry(row_id)
    if entry is None:
        return None
    regions = tuple((float(r.station_from), float(r.station_to)) for r in entry.section_regions)
    structure = tuple((float(c.station_from), float(c.station_to)) for c in clearances_of(project, row_id))
    sections = None
    areas: list[tuple[tuple[str, tuple[str, ...]], ...]] = []
    for record in entry.section_regions:
        try:
            section = corridor_sections.section_by_ref(project, record.section)
            areas.append(tuple((area.code, tuple(area.points)) for area in section.areas))
        except ProtocolError:  # a region whose section is unknown has no areas; its track still has its rails
            areas.append(())
    build = project.corridors.get(row_id)
    if build is not None and not corridor_sections.is_stale(project, entry, build):
        sections = tuple(build.corridor.sections)
    return TrackCapture(
        alignment=alignment,
        regions=regions,
        junction_ranges=_junction_ranges_of(solves, row_id),
        structure_ranges=structure,
        sections=sections,
        areas=tuple(areas),
        ranges=track_detail.ranges_of(project, row_id, alignment),
    )


def _entity(
    project: ProjectState,
    row: Any,
    solves: dict[str, JunctionSolve] | None = None,
    extra: Mapping[str, Any] | None = None,
) -> EntityInfo:
    name, mode, role = row.kind, None, NO_ROLE
    geometry: dict[str, Any] = {}
    elements: dict[str, Any] = dict(extra or {})
    name = elements.pop("name", name)
    role = elements.pop("role", role)
    if row.kind == migrations.ALIGNMENT_DESIGN_KIND:
        entry = project.design_entry(row.id)
        if entry is not None:
            name, mode = entry.design.name, entry.design.mode.value
            role = "carriageway" if entry.design.mode.value in spatial.ROAD_MODES else "track"
            geometry = _design_geometry(project, row.id)
            if role == "track" and solves is not None and geometry.get("alignment") is not None:
                capture = _track_capture(project, row.id, geometry["alignment"], solves)
                if capture is not None:
                    track = TrackElements(capture)
                    elements = {"track_pieces": track.rail_pieces, "corridor_pieces": track.corridor_pieces}
    elif row.kind == JUNCTION_KIND:
        role = JUNCTION_KIND
        if solves is not None and row.id in solves:
            solve = solves[row.id]
            elements = {"junction_part": partial(_junction_part, solve)}
    stage = next((stage.name for stage in project.stages if stage.id == row.stage_id), None)
    return EntityInfo(
        id=str(uuid.UUID(row.id)),
        kind=row.kind,
        role=role,
        name=name,
        mode=mode,
        status=row.status,
        stage=stage,
        provenance=row.provenance,
        lineage=row.lineage,
        props={key: dict(value) for key, value in _props(row.props).items() if isinstance(value, dict)},
        override=_override_pair(project, row.id),
        stage_id=row.stage_id,
        **geometry,
        **elements,
    )


def _stage_infos(project: ProjectState) -> tuple[StageInfo, ...]:
    return tuple(
        StageInfo(stage.id, stage.name, stage.order, stage.planned_start, stage.planned_end, stage.note)
        for stage in project.stages
    )


def snapshot_of(
    project: ProjectState,
    variant_id: str | None,
    stack: TerrainStack | None = None,
    heights: Any = None,
) -> SnapshotIfcView:
    """The export's view of `variant_id`, default the preferred variant, with the terrain `stack` the job
    reads (None when the export takes no terrain) and the bare ground `heights` the structures and the
    quantities are laid out on (None without terrain).

    Refuses a variant the project lacks.
    """
    chosen = variant_id or preferred_variant_id(project)
    variant = next((item for item in project.variants if item.id == chosen), None)
    if variant is None and chosen != migrations.base_variant_id(project.project_id):
        raise ProtocolError(
            ErrorCode.NOT_FOUND,
            str(refuse("ifc.unknown_variant", id=chosen)),
            key="ifc.unknown_variant",
            args={"id": chosen},
        )
    name = "Base" if variant is None else variant.name
    rows = [row for row in project.design.values() if row.variant_id == chosen]
    solves = _solve_junctions(project, chosen)
    objects = ifc_elements.object_fields(project, chosen)
    extra = dict(objects.fields)
    for row in rows:
        if row.kind == STRUCTURE_KIND:
            extra[row.id] = ifc_elements.structure_fields(project, row, heights)
    if any(row.kind == CABLE_ROUTE_KIND for row in rows):
        extra |= ifc_elements.cable_fields(project, chosen, heights)
    items = tuple(
        _entity(project, row, solves, extra.get(row.id)) for row in sorted(rows, key=lambda row: row.id)
    )
    return SnapshotIfcView(
        project_info=_project_info(project),
        variant_info=VariantInfo(chosen, name),
        revision=project.cursor_revision,
        items=items,
        stage_infos=_stage_infos(project),
        stack=stack,
        meshes=objects.meshes,
        quantity=ifc_elements.quantity_source(project, chosen, heights),
    )


def needs_heights(project: ProjectState, variant_id: str | None) -> bool:
    """Whether the export of `variant_id` reads the bare ground: the variant has a structure or a cable
    route to lay out, or it
    is the active variant and its quantities are not held for the current history position."""
    from coypu_server import quantity_jobs

    chosen = variant_id or preferred_variant_id(project)
    laid_out = (STRUCTURE_KIND, CABLE_ROUTE_KIND)
    if any(row.kind in laid_out and row.variant_id == chosen for row in project.design.values()):
        return True
    active = chosen == project.active_variant_id()
    return active and quantity_jobs._cache_key(project) not in project.quantity_results


def entity_of(project: ProjectState, row_id: str) -> EntityInfo | None:
    """The export's view of one design row, or None when the project has no such row."""
    row = project.design.get(row_id)
    if row is None:
        return None
    extra = ifc_elements.object_identity(project, row) if row.kind == OBJECT_KIND else None
    return _entity(project, row, extra=extra)
