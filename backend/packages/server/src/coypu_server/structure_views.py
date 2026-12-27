"""The read-only structure methods (T-195): `structure.list`, `structure.get`, `structure.mesh`, and the work
of `structure.preview`, whose coalescing handler is in `handlers`; the structure rows of `alignment.bands`
and `alignment.ground_profile`; and the structure parts `corridor.section` returns (T-262), those of the
bridges and tunnels on the variant's other designs beside the section's included (T-269).

The work functions run on a worker thread, given the bare ground the handler took from the terrain stack on
the event loop. A mesh goes out as float32 in Godot axes, relative to an origin near it (tile-local), with its
triangles wound clockwise seen from outside, as Godot draws front faces.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Any, Final

import msgspec
import numpy as np

from coypu_design.sections.evaluate import CorridorDesign, CrossSection
from coypu_design.structures.earthworks import cleared_range
from coypu_design.structures.family import StructureError
from coypu_design.structures.layout import Layout, LayoutWarning
from coypu_design.structures.mesh import structure_mesh
from coypu_design.structures.outline import deck_top_at, section_parts, section_reach, track_bed_on_deck
from coypu_design.structures.schema import BRIDGE, CUT_AND_COVER, TUNNEL
from coypu_document.design_tables import DesignRow
from coypu_document.structure_rows import StructureRecord
from coypu_kernel.crs import BasePoint, to_local, vector_to_godot
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.lrs import frames, project_xy
from coypu_kernel.messages import MessageError
from coypu_protocol import messages as wire
from coypu_server import sections as corridor_sections
from coypu_server.errors import ProtocolError
from coypu_server.placement_scene import alignment_of
from coypu_server.session import ProjectState
from coypu_server.structure_commands import parameters_of
from coypu_server.structure_scene import (
    FamilyEntry,
    Heights,
    families,
    family_by_ref,
    is_shown,
    layout_for,
    placed,
    resolved,
    structure_row,
    structures_of,
    track_of,
)

HandlerResult = tuple[dict[str, Any], dict[str, np.ndarray]]
TILE_M = 512.0
BESIDE_REACH_M: Final = 25.0  # T-269: another design's axis this near a section's has its structures cut
BESIDE_TURN_DEG: Final = 10.0  # when it runs no further off parallel (either way) than this


def cleared_of(
    entry: FamilyEntry, params: dict[str, float], record: StructureRecord
) -> tuple[float, float] | None:
    return cleared_range(entry.family, params, record.s_from, record.s_to)


def _finite(value: float) -> float | None:
    return float(value) if math.isfinite(value) else None


def family_dto(entry: FamilyEntry) -> wire.StructureFamilyDTO:
    family = entry.family
    return wire.StructureFamilyDTO(
        name=family.name,
        sha256=entry.record.sha256,
        kind=family.kind,
        source=entry.source,
        modes=tuple(mode.value for mode in family.modes),
        description=family.description,
        parameters=dict(family.defaults),
        form=family.form,
        specs=tuple(
            wire.StructureParameterDTO(
                name=spec.name,
                default=spec.default,
                unit=spec.unit,
                low=spec.low,
                high=spec.high,
                strict=spec.strict,
                whole=spec.whole,
                choices=spec.choices,
            )
            for spec in family.specs()
        ),
    )


def structure_dto(
    project: ProjectState, row: DesignRow, record: StructureRecord, layout: Layout | None = None
) -> wire.StructureDTO:
    entry = None
    try:
        both = placed(project, record)
    except ProtocolError:
        both = None
    if both is not None:
        entry = both[0]
    cleared = None if entry is None else cleared_of(entry, both[1], record)
    length = record.s_to - record.s_from
    if layout is not None and layout.culvert is not None:
        length = layout.culvert.length_m
    elif entry is not None and entry.family.kind == "culvert":
        length = None
    return wire.StructureDTO(
        id=row.id,
        guid=record.guid,
        name=record.name,
        kind="" if entry is None else entry.family.kind,
        alignment_id=record.alignment_id,
        s_from=record.s_from,
        s_to=record.s_to,
        family=record.family,
        family_name="" if entry is None else entry.family.name,
        model=record.model,
        parameters=record.parameter_map(),
        flags=record.flags,
        cleared=cleared,
        length_m=length,
        status=row.status,
        variant_id=row.variant_id or "",
    )


def pier_dto(pier: Any) -> wire.StructurePierDTO:
    return wire.StructurePierDTO(
        station=float(pier.station),
        top_h=float(pier.top_h),
        bottom_h=_finite(pier.bottom_h),
        ground_h=_finite(pier.ground_h),
    )


def _points(rows: Sequence[tuple[float, float]]) -> tuple[tuple[float, float], ...]:
    return tuple((float(s), float(h)) for s, h in rows if math.isfinite(h))


def layout_dto(layout: Layout, unknown: MessageError | None = None) -> wire.StructureLayoutDTO:
    """`unknown` is why no ground is known now (`sections.ground_unknown`): the layout's first warning."""
    if unknown is not None:
        whole = LayoutWarning(unknown.key, unknown.message, layout.s_from, layout.s_to)
        layout = replace(layout, warnings=(whole, *layout.warnings))
    culvert = None
    if layout.culvert is not None:
        c = layout.culvert
        culvert = wire.CulvertDTO(
            station=c.station,
            skew_deg=math.degrees(c.skew_rad),
            left=c.end(c.u_left),
            right=c.end(c.u_right),
            length_m=c.length_m,
            invert_h=_finite(c.invert_h),
        )
    return wire.StructureLayoutDTO(
        kind=layout.kind,
        s_from=layout.s_from,
        s_to=layout.s_to,
        cleared=layout.cleared,
        spans=tuple(float(s) for s in layout.spans),
        piers=tuple(pier_dto(p) for p in layout.piers),
        abutments=layout.abutments,
        portals=layout.portals,
        soffit=_points(layout.soffit),
        crown=_points(layout.crown),
        culvert=culvert,
        wall=tuple((r.station, r.offset, r.bottom_h, r.top_h) for r in layout.wall),
        warnings=tuple(
            wire.StructureWarningDTO(
                w.key, w.message, w.station_from, w.station_to, {k: float(v) for k, v in w.args}
            )
            for w in layout.warnings
        ),
        warning_refs=tuple(wire.MessageRef(w.key, dict(w.args), w.message) for w in layout.warnings),
        headwalls=tuple(float(s) for s, _outward in layout.headwalls),
        posts=tuple(float(s) for s, _foot, _top in layout.posts),
        backfill_m3=layout.backfill_m3,
    )


# --- layouts of the placed structures ---------------------------------------------------------------------


def _corridor_of(project: ProjectState, alignment_id: str, heights: Heights | None) -> CorridorDesign | None:
    """The design's corridor for a culvert's toes and a wall's height; None without sections."""
    entry = project.design_entry(alignment_id)
    if entry is None or not entry.section_regions:
        return None
    try:
        return corridor_sections.corridor_design(project, entry, heights)
    except ProtocolError:
        return None


@dataclass(frozen=True)
class Placed:
    """A shown structure with what its layout needs, taken on the event loop."""

    row: DesignRow
    record: StructureRecord
    entry: FamilyEntry
    params: dict[str, float]
    alignment: Alignment
    corridor: CorridorDesign | None


def placed_on(project: ProjectState, alignment_id: str, heights: Heights | None) -> list[Placed]:
    """The shown structures on a design of the active variant, with their families."""
    alignment = alignment_of(project, alignment_id)
    if alignment is None:
        return []
    corridor: CorridorDesign | None = None
    needs_corridor = True
    found = []
    for row, record in structures_of(project, alignment_id):
        if not is_shown(record):
            continue
        both = placed(project, record)
        if both is None:
            continue
        entry, params = both
        if entry.family.kind in ("culvert", "wall") and needs_corridor:
            corridor, needs_corridor = _corridor_of(project, alignment_id, heights), False
        found.append(Placed(row, record, entry, params, alignment, corridor))
    return found


def placed_one(project: ProjectState, row: DesignRow, record: StructureRecord, heights: Heights | None):
    if not is_shown(record):
        return None
    both = placed(project, record)
    alignment = alignment_of(project, record.alignment_id)
    if both is None or alignment is None:
        return None
    entry, params = both
    corridor = (
        _corridor_of(project, record.alignment_id, heights)
        if entry.family.kind in ("culvert", "wall")
        else None
    )
    return Placed(row, record, entry, params, alignment, corridor)


def layout_of(item: Placed, heights: Heights | None) -> Layout | None:
    try:
        return layout_for(
            item.entry.family,
            item.params,
            item.alignment,
            heights,
            item.record.s_from,
            item.record.s_to,
            item.corridor,
        )
    except StructureError:
        return None


def reaching(items: Sequence[Placed], station: float) -> list[Placed]:
    """The placed structures a section at `station` can cut (T-262): those whose range holds it, widened by
    `section_reach` (T-269) for the headwalls, wing walls and barrels that stand outside a range."""
    found = []
    for item in items:
        lo, hi = section_reach(item.entry.family, item.params, item.record.s_from, item.record.s_to)
        if lo - 1e-9 <= station <= hi + 1e-9:
            found.append(item)
    return found


def on_decks(items: Sequence[Placed], station: float, section: CrossSection) -> CrossSection:
    """The section `corridor.section` draws at `station` (T-269, contract 3): on a bridge's deck, where the
    bridge removes the earthworks, its track bed alone with the ballast on the deck's top
    (`track_bed_on_deck`); elsewhere `section` itself."""
    for item in items:
        record = item.record
        top = deck_top_at(item.entry.family, item.params, item.alignment, record.s_from, record.s_to, station)
        if top is not None:
            return track_bed_on_deck(section, top)
    return section


@dataclass(frozen=True)
class Beside:
    """A structure on another design whose axis runs beside a section's (T-269): its station on its own
    design where the section crosses that axis, the offset of its axis in the section, and the sense of its
    offsets there (1 when its design runs the section's way, −1 when it runs the other way)."""

    item: Placed
    station: float
    shift: float
    sense: float


def placed_beside(project: ProjectState, alignment_id: str) -> list[Placed]:
    """The shown bridges and bored tunnels on the active variant's other designs (T-269): the structures a
    neighbouring track shares with a section's, whose parts need no section of their own design."""
    found = []
    for row, record in structures_of(project):
        if record.alignment_id == alignment_id or not is_shown(record):
            continue
        try:
            both = placed(project, record)
        except ProtocolError:
            continue
        alignment = alignment_of(project, record.alignment_id)
        if both is None or alignment is None:
            continue
        entry, params = both
        if entry.family.kind in (BRIDGE, TUNNEL) and entry.family.form != CUT_AND_COVER:
            found.append(Placed(row, record, entry, params, alignment, None))
    return found


def beside(items: Sequence[Placed], alignment: Alignment, station: float) -> list[Beside]:
    """Those of `items` (`placed_beside`) a section of `alignment` at `station` cuts (T-269): on a design
    whose axis the section's line crosses within `BESIDE_REACH_M` of its own, at most `BESIDE_TURN_DEG` off
    parallel, where the structure reaches (`section_reach`) at that design's station."""
    if not items:
        return []
    frame = frames(alignment, np.array([station], dtype=np.float64))
    origin = frame.origin[0, :2]
    heading = float(frame.heading[0])
    tangent = np.array([math.cos(heading), math.sin(heading)])
    left = np.array([-math.sin(heading), math.cos(heading)])
    parallel = math.cos(math.radians(BESIDE_TURN_DEG))
    found = []
    for item in items:
        horizontal = item.alignment.horizontal
        feet, _offsets = project_xy(item.alignment, origin[None, :])
        foot = float(feet[0])
        if not horizontal.stations[0] < foot < horizontal.stations[-1]:
            continue
        theirs = float(horizontal.heading(np.array([foot]))[0])
        along = math.cos(theirs) * tangent[0] + math.sin(theirs) * tangent[1]
        shift = float((horizontal.point(np.array([foot]))[0] - origin) @ left)
        if abs(along) < parallel or abs(shift) > BESIDE_REACH_M:
            continue
        lo, hi = section_reach(item.entry.family, item.params, item.record.s_from, item.record.s_to)
        if lo - 1e-9 <= foot <= hi + 1e-9:
            found.append(Beside(item, foot, shift, math.copysign(1.0, along)))
    return found


def _parts_dto(
    item: Placed,
    layout: Layout,
    station: float,
    section: CrossSection,
    shift: float = 0.0,
    sense: float = 1.0,
) -> list[wire.SectionStructureDTO]:
    family = item.entry.family
    out = []
    for part in section_parts(family, item.params, layout, item.alignment, station, section):
        if len(part.ring) < 3 or not np.isfinite(part.ring).all():
            continue
        out.append(
            wire.SectionStructureDTO(
                id=item.row.id,
                name=item.record.name,
                kind=str(family.kind),
                family=family.name,
                part=part.part,
                material=part.material,
                polygon=tuple((float(shift + sense * y), float(h)) for y, h in part.ring),
                holes=tuple(
                    tuple((float(shift + sense * y), float(h)) for y, h in hole) for hole in part.holes
                ),
            )
        )
    return out


def section_structures(
    items: Sequence[Placed],
    station: float,
    section: CrossSection,
    heights: Heights | None,
    near: Sequence[Beside] = (),
) -> tuple[wire.SectionStructureDTO, ...]:
    """The parts of `items` the section at `station` cuts (T-262, contract 3), each laid out now, then those
    of the structures beside it (`near`, T-269), each cut at its own design's station and moved into the
    section by its axis' offset; a structure that cannot be laid out gives none. Runs off the event loop."""
    out: list[wire.SectionStructureDTO] = []
    for item in reaching(items, station):
        layout = layout_of(item, heights)
        if layout is not None:
            out.extend(_parts_dto(item, layout, station, section))
    for other in near:
        layout = layout_of(other.item, heights)
        if layout is not None:
            out.extend(_parts_dto(other.item, layout, other.station, section, other.shift, other.sense))
    return tuple(out)


# --- structure.list and structure.get -----------------------------------------------------------------------


def list_result(project: ProjectState, req: wire.StructureListParams) -> wire.StructureListResult:
    return wire.StructureListResult(
        structures=tuple(
            structure_dto(project, row, record) for row, record in structures_of(project, req.alignment_id)
        ),
        families=tuple(family_dto(entry) for entry in families(project)),
    )


def get_work(
    project: ProjectState, item: Placed | None, row: DesignRow, record: StructureRecord, heights
) -> HandlerResult:
    layout = None if item is None else layout_of(item, heights)
    unknown = corridor_sections.ground_unknown(project)
    reply = wire.StructureGetResult(
        structure=structure_dto(project, row, record, layout),
        layout=None if layout is None else layout_dto(layout, unknown),
    )
    return msgspec.to_builtins(reply), {}


def get_request(project: ProjectState, req: wire.StructureGetParams, heights: Heights | None):
    row, record = structure_row(project, req.id)
    return row, record, placed_one(project, row, record, heights)


# --- meshes -------------------------------------------------------------------------------------------------


def mesh_payload(
    item_family: FamilyEntry,
    params: dict[str, float],
    alignment: Alignment,
    layout: Layout,
    base: BasePoint,
) -> tuple[wire.StructureMeshInfo, dict[str, np.ndarray]]:
    """A structure's mesh, tile-local float32 in Godot axes, wound clockwise from outside."""
    mesh = structure_mesh(item_family.family, params, alignment, layout)
    local = (
        vector_to_godot(to_local(mesh.vertices, base), dtype=np.float64)
        if len(mesh.vertices)
        else np.zeros((0, 3))
    )
    if len(local):
        origin = np.floor(local.mean(axis=0) / TILE_M) * TILE_M
    else:
        origin = np.zeros(3)
    vertices = (local - origin).astype(np.float32)
    normals = vector_to_godot(mesh.normals) if len(mesh.normals) else np.zeros((0, 3), dtype=np.float32)
    indices = np.asarray(mesh.indices, dtype=np.int32).reshape(-1, 3)[:, [0, 2, 1]].reshape(-1).copy()
    info = wire.StructureMeshInfo(
        origin=(float(origin[0]), float(origin[1]), float(origin[2])),
        vertex_count=int(len(vertices)),
        index_count=int(len(indices)),
    )
    blobs = {
        "vertices": np.ascontiguousarray(vertices, dtype=np.float32),
        "normals": np.ascontiguousarray(normals, dtype=np.float32),
        "indices": indices,
    }
    return info, blobs


def _base(project: ProjectState) -> BasePoint:
    return project.base_point or BasePoint(0.0, 0.0, 0.0)


def mesh_work(project: ProjectState, item: Placed | None, row: DesignRow, heights) -> HandlerResult:
    layout = None if item is None else layout_of(item, heights)
    kind = "" if item is None else item.entry.family.kind
    if item is None or layout is None:
        reply = wire.StructureMeshResult(id=row.id, kind=kind, revision=project.revision)
        return msgspec.to_builtins(reply), {}
    info, blobs = mesh_payload(item.entry, item.params, item.alignment, layout, _base(project))
    reply = wire.StructureMeshResult(id=row.id, kind=kind, revision=project.revision, mesh=info)
    return msgspec.to_builtins(reply), blobs


# --- structure.preview --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class PreviewInputs:
    entry: FamilyEntry
    params: dict[str, float]
    alignment: Alignment
    corridor: CorridorDesign | None
    base: BasePoint
    unknown: MessageError | None = None  # why no ground is known now (T-317)


def preview_inputs(
    project: ProjectState, req: wire.StructurePreviewParams, heights: Heights | None
) -> PreviewInputs:
    """What a preview needs, taken on the event loop: refused only for a family or a design that is not
    there."""
    entry = family_by_ref(project, req.family)
    params = resolved(entry, parameters_of(req.parameters))
    alignment = track_of(project, req.alignment_id)
    corridor = (
        _corridor_of(project, req.alignment_id, heights) if entry.family.kind in ("culvert", "wall") else None
    )
    unknown = corridor_sections.ground_unknown(project)
    return PreviewInputs(entry, params, alignment, corridor, _base(project), unknown)


def preview_work(
    inputs: PreviewInputs, req: wire.StructurePreviewParams, heights: Heights | None
) -> HandlerResult:
    """The ghost: a range the family cannot take is answered with its key, not refused, so the tool can show
    why while the pointer moves."""
    lo, hi = sorted((float(req.s_from), float(req.s_to)))
    try:
        layout = layout_for(
            inputs.entry.family, inputs.params, inputs.alignment, heights, lo, hi, inputs.corridor
        )
    except StructureError as exc:
        reply = wire.StructurePreviewResult(seq=req.seq, key=exc.key, message=exc.message, args=exc.args_map)
        return msgspec.to_builtins(reply), {}
    info, blobs = mesh_payload(inputs.entry, inputs.params, inputs.alignment, layout, inputs.base)
    reply = wire.StructurePreviewResult(seq=req.seq, layout=layout_dto(layout, inputs.unknown), mesh=info)
    return msgspec.to_builtins(reply), blobs


# --- alignment.bands and alignment.ground_profile -----------------------------------------------------------


def band_rows(project: ProjectState, alignment_id: str) -> tuple[wire.StructureBandDTO, ...]:
    """The Structures row of the bands (contract 5): each structure on the design, its kind and range."""
    rows = []
    for row, record in structures_of(project, alignment_id):
        try:
            entry = None if record.family is None else family_by_ref(project, record.family)
        except ProtocolError:
            entry = None
        rows.append(
            wire.StructureBandDTO(
                id=row.id,
                kind="" if entry is None else entry.family.kind,
                name=record.name,
                s0=record.s_from,
                s1=record.s_to,
                flags=record.flags,
            )
        )
    return tuple(sorted(rows, key=lambda r: (r.s0, r.s1, r.id)))


def in_range(
    rows: Sequence[wire.StructureBandDTO], s0: float, s1: float
) -> tuple[wire.StructureBandDTO, ...]:
    return tuple(r for r in rows if r.s1 >= s0 and r.s0 <= s1)


def profile_rows(items: Sequence[Placed], heights: Heights | None) -> tuple[wire.StructureProfileDTO, ...]:
    """Each shown structure as the profile draws it, every position from its layout (contract 5)."""
    rows = []
    for item in items:
        layout = layout_of(item, heights)
        if layout is None:
            continue
        low = tuple((w.station_from, w.station_to) for w in layout.warnings if w.key == "structure.low_cover")
        rows.append(
            wire.StructureProfileDTO(
                id=item.row.id,
                kind=layout.kind,
                name=item.record.name,
                s_from=layout.s_from,
                s_to=layout.s_to,
                cleared=layout.cleared,
                soffit=_points(layout.soffit),
                piers=tuple(pier_dto(p) for p in layout.piers),
                abutments=layout.abutments,
                portals=layout.portals,
                crown=_points(layout.crown),
                low_cover=low,
                wall_top=tuple((r.station, r.top_h) for r in layout.wall),
                flags=item.record.flags,
            )
        )
    return tuple(rows)


def cleared_ranges(items: Sequence[Placed]) -> tuple[tuple[float, float], ...]:
    found = []
    for item in items:
        cleared = cleared_of(item.entry, item.params, item.record)
        if cleared is not None:
            found.append(cleared)
    return tuple(sorted(found))
