"""The IFC export's view of the session's project (ADR 0024, T-222 contract 6).

`snapshot_of` reads the project on the event loop and copies what an export reads into frozen values, so the
export runs on a worker thread against the state at the job's start (ADR 0013 §8). Designs take their role
from their mode: a road design is a carriageway, every other design a track. Other design rows (junctions,
objects, structures) are listed with no role, so an export reports them as unmapped until a later task maps
them."""

from __future__ import annotations

import json
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from coypu_design.alignment.alignment_design import Infeasible
from coypu_document import migrations
from coypu_io_ifc import spatial
from coypu_io_ifc.errors import refuse
from coypu_io_ifc.view import BreakInfo, EntityInfo, ProjectInfo, StageInfo, TerrainTileInfo, VariantInfo
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.terrain_surface import TerrainStack
from coypu_protocol.spec import ErrorCode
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
NO_ROLE = ""


@dataclass(frozen=True)
class SnapshotIfcView:
    """An `IfcExportView` over values copied from the project at the job's start. `stack` is the project's
    terrain
    stack, built before the job starts, or None when the project has no terrain (T-225)."""

    project_info: ProjectInfo
    variant_info: VariantInfo
    revision: int
    items: tuple[EntityInfo, ...]
    stage_infos: tuple[StageInfo, ...] = ()
    stack: TerrainStack | None = None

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


def _entity(project: ProjectState, row: Any) -> EntityInfo:
    name, mode, role = row.kind, None, NO_ROLE
    geometry: dict[str, Any] = {}
    if row.kind == migrations.ALIGNMENT_DESIGN_KIND:
        entry = project.design_entry(row.id)
        if entry is not None:
            name, mode = entry.design.name, entry.design.mode.value
            role = "carriageway" if entry.design.mode.value in spatial.ROAD_MODES else "track"
            geometry = _design_geometry(project, row.id)
    elif row.kind == JUNCTION_KIND:
        role = JUNCTION_KIND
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
    )


def _stage_infos(project: ProjectState) -> tuple[StageInfo, ...]:
    return tuple(
        StageInfo(stage.id, stage.name, stage.order, stage.planned_start, stage.planned_end, stage.note)
        for stage in project.stages
    )


def snapshot_of(
    project: ProjectState, variant_id: str | None, stack: TerrainStack | None = None
) -> SnapshotIfcView:
    """The export's view of `variant_id`, default the preferred variant, with the terrain `stack` the job
    reads
    (None when the export takes no terrain).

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
    items = tuple(_entity(project, row) for row in sorted(rows, key=lambda row: row.id))
    return SnapshotIfcView(
        project_info=_project_info(project),
        variant_info=VariantInfo(chosen, name),
        revision=project.cursor_revision,
        items=items,
        stage_infos=_stage_infos(project),
        stack=stack,
    )


def entity_of(project: ProjectState, row_id: str) -> EntityInfo | None:
    """The export's view of one design row, or None when the project has no such row."""
    row = project.design.get(row_id)
    return None if row is None else _entity(project, row)
