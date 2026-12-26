"""The read-only placement methods (T-191, ADR 0022): `catalogue.list`, `object.list`, `object.get`,
`object.mesh` and `object.instances`, and the work of `object.preview`, whose coalescing handler is in
`handlers`.

Instances are grouped by mesh key for a MultiMesh: one 3 x 4 float32 transform per object and mesh, from the
item's frame (x forward, y left, z up) to Godot axes relative to the project base point. A mesh is sent once
per key, in the item's frame (`object.mesh`).
"""

from __future__ import annotations

import asyncio
import math
from collections.abc import Callable, Sequence
from dataclasses import replace
from typing import Any

import msgspec
import numpy as np

from coypu_design.placement import snap as snapping
from coypu_design.placement.assembly import Definitions, Instance
from coypu_design.placement.errors import GROUND_NOT_AVAILABLE, PlacementError
from coypu_design.placement.item import Item
from coypu_design.placement.pose import as_matrix
from coypu_document.design_tables import DesignRow
from coypu_document.placement_rows import GeneratorRecord, ObjectRecord
from coypu_kernel.crs import BasePoint
from coypu_model.anchor import LrsAnchor, Placement, WorldAnchor
from coypu_params.units import LENGTH
from coypu_protocol import messages as wire
from coypu_protocol.messages import ErrorCode
from coypu_server import item_titles, model_import
from coypu_server import placement_catalogue as catalogue
from coypu_server import placement_commands as commands_
from coypu_server import sections as corridor_sections
from coypu_server.context import tile_of, tile_origin
from coypu_server.errors import ProtocolError
from coypu_server.message_keys import no_project
from coypu_server.placement_scene import (
    GODOT_AXES,
    Library,
    attach_targets,
    generators_of,
    godot_rows,
    instance_matrices,
    mesh_keys,
    objects_of,
    poses,
    refusal,
    scene,
    tracks,
)
from coypu_server.session import ProjectState, Session
from coypu_server.sources_wire import parameter_source

HandlerResult = tuple[dict[str, Any], dict[str, np.ndarray]]
Ground = Callable[[float, float], float | None]


def require_project(session: Session) -> ProjectState:
    if not session.hello_received:
        raise ProtocolError(ErrorCode.NO_SESSION, "session.hello must be sent first")
    if session.project is None:
        raise no_project()
    return session.project


def convert(params: dict[str, Any] | None, kind: type) -> Any:
    try:
        return msgspec.convert(params or {}, type=kind)
    except msgspec.ValidationError as exc:
        raise ProtocolError(ErrorCode.BAD_PARAMS, str(exc)) from exc
    except (SystemError, OverflowError) as exc:
        raise ProtocolError(ErrorCode.BAD_PARAMS, "a number is out of range") from exc


def base_of(project: ProjectState) -> BasePoint:
    return project.base_point or BasePoint(0.0, 0.0, 0.0)


# --- catalogue.list -----------------------------------------------------------------------------------------


LIBRARY_GROUPS = {"IfcSign": "signs", "IfcSignal": "signals"}
"""The library group of an entry whose item, or whose assembly's root item, names none (T-286), by its IFC
class (T-281)."""


def _dimension(text: str, dimension: object) -> str:
    if dimension == LENGTH:
        return "length"
    if any(unit in text for unit in ("deg", "rad")):
        return "angle"
    return "number"


def entry_dto(library: Library, sha: str, definition: Definitions, source: str) -> wire.CatalogueEntryDTO:
    flat_root = library.placeable(sha).root
    assert flat_root is not None
    aspects = definition.aspects if isinstance(definition, Item) else None
    parameters = tuple(
        wire.ParameterDTO(
            item.name,
            0.0 if item.is_text else float(item.default),
            "text" if item.is_text else _dimension(item.text, item.dimension),
            item.text,
            parameter_source(definition.sources, item.name),
            item.max_length,
            tuple(aspects.states) if aspects is not None and item.name == aspects.parameter else (),
            item.limits,
        )
        for item in definition.parameters
    )
    flat = library.flattened(sha, library.placeable(sha).refs, {})
    named = definition.attach_points if isinstance(definition, Item) else flat.attach_points
    points = tuple(sorted(named))
    record = library.record(sha)
    title = item_titles.title_for(definition)
    shown = instance_matrices(flat, np.eye(4))
    rotation = GODOT_AXES @ shown[:, :3, :3]
    translation = shown[:, :3, 3] @ GODOT_AXES.T
    rows = np.concatenate([rotation, translation[:, :, None]], axis=2).reshape(-1, 12).astype(np.float32)
    return wire.CatalogueEntryDTO(
        name=definition.name,
        definition="item" if isinstance(definition, Item) else "assembly",
        kind=flat_root.kind,
        sha256=sha,
        source=source,
        licence=definition.licence,
        attribution=definition.attribution,
        anchoring=flat_root.anchoring,
        height_ref=flat_root.height_ref,
        follows=flat_root.follows,
        modes=tuple(flat_root.modes),
        parameters=parameters,
        attach_points=points,
        description=definition.description,
        mesh_keys=tuple(mesh_keys(library.project, flat)),
        instance_transforms=tuple(tuple(float(value) for value in row) for row in rows),
        text=record.text if record is not None and not isinstance(definition, Item) else "",
        group=flat_root.library.group or LIBRARY_GROUPS.get(flat_root.ifc_class or "", ""),
        keywords=flat_root.keywords,
        view=flat_root.library.view,
        title=None if title is None else wire.TitleDTO(title.en, title.cs),
        pack=item_titles.pack_of(definition),
    )


async def handle_catalogue_list(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    await asyncio.to_thread(catalogue.builtin)  # the first call parses every file, or waits for the warm-up
    project = require_project(session)
    req = convert(params, wire.CatalogueListParams)
    library = Library(project)
    entries: list[wire.CatalogueEntryDTO] = []
    seen: set[str] = set()
    for sha, record in sorted(project.definitions.items(), key=lambda pair: (pair[1].name, pair[0])):
        if record.kind not in ("item", "assembly"):
            # a junction family (T-187); a layout rule (T-197) is listed by `rule.list`; an imported model
            # (T-192) is placed through an item made of it
            continue
        entries.append(entry_dto(library, sha, library.parsed(record), catalogue.PROJECT))
        seen.add(sha)
    for sha, entry in catalogue.builtin().items():
        if sha not in seen:
            entries.append(entry_dto(library, sha, entry.definition, catalogue.BUILTIN))
    kept = [
        entry
        for entry in entries
        if (req.mode is None or req.mode in entry.modes)
        and (req.kind is None or req.kind in (entry.kind, entry.definition))
    ]
    return msgspec.to_builtins(wire.CatalogueListResult(entries=tuple(kept))), {}


# --- object.list and object.get -----------------------------------------------------------------------------


def object_dto(row: DesignRow, record: ObjectRecord) -> wire.ObjectDTO:
    return wire.ObjectDTO(
        id=row.id,
        guid=record.guid,
        name=record.name,
        ref=record.ref,
        definition=record.ref_kind,
        placement=commands_.placement_dto(record.placement),
        parameters=dict(record.parameters),
        generator=record.generator,
        slot=record.slot,
        overrides=tuple(record.overrides),
        flags=tuple(record.flags),
        status=row.status,
        variant_id=row.variant_id,
        text=record.text,
        materials=dict(record.materials),
    )


def _surroundings() -> Any:
    from coypu_server import rule_surroundings  # it reads the rule generators, which import this module

    return rule_surroundings


def generator_dto(
    project: ProjectState, row: DesignRow, record: GeneratorRecord, count: int
) -> wire.GeneratorDTO:
    return wire.GeneratorDTO(
        id=row.id,
        guid=record.guid,
        name=record.name,
        ref=record.ref,
        definition=record.ref_kind,
        spec=commands_.spec_dto(record.spec),
        parameters=dict(record.parameters),
        suppressed=tuple(record.suppressed),
        flags=tuple(record.flags),
        count=count,
        variant_id=row.variant_id,
        outdated=_surroundings().outdated(project, row, record),
    )


def handle_object_list(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = require_project(session)
    req = convert(params, wire.ObjectListParams)
    objects = objects_of(project)
    counts: dict[str, int] = {}
    for _row, record in objects:
        if record.generator is not None:
            counts[record.generator] = counts.get(record.generator, 0) + 1
    shown = [pair for pair in objects if req.generator is None or pair[1].generator == req.generator]
    reply = wire.ObjectListResult(
        objects=tuple(object_dto(row, record) for row, record in shown),
        generators=tuple(
            generator_dto(project, row, record, counts.get(row.id, 0))
            for row, record in generators_of(project)
            if req.generator is None or row.id == req.generator
        ),
    )
    return msgspec.to_builtins(reply), {}


def handle_object_get(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = require_project(session)
    req = convert(params, wire.ObjectGetParams)
    row, record = commands_.object_row(project, req.id)
    posed = scene(project, [(row, record)])
    flat = Library(project).flattened(record.ref, record.refs, record.parameter_map())
    points: list[wire.AttachPointDTO] = []
    if posed.ids:
        world = posed.worlds[0]
        for name, transform in sorted(flat.attach_points.items()):
            point = world @ as_matrix(transform)[:, 3]
            points.append(wire.AttachPointDTO(name, float(point[0]), float(point[1]), float(point[2])))
    reply = wire.ObjectGetResult(
        object=object_dto(row, record), mesh_keys=tuple(mesh_keys(project, flat)), attach_points=tuple(points)
    )
    return msgspec.to_builtins(reply), {}


# --- object.mesh and object.instances -----------------------------------------------------------------------


def handle_object_mesh(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = require_project(session)
    req = convert(params, wire.ObjectMeshParams)
    inputs = project.placement.inputs(req.key)
    if inputs is None:
        raise ProtocolError(ErrorCode.NOT_FOUND, f"unknown mesh key '{req.key}'")
    item_hash, parameters = inputs
    library = Library(project)
    record = library.record(item_hash)
    definition = None if record is None else library.parsed(record)
    if not isinstance(definition, Item):
        raise ProtocolError(ErrorCode.NOT_FOUND, f"the mesh key '{req.key}' names no item of the project")
    mesh = project.placement.mesh(req.key, definition, parameters, model_import.loader(project))
    reply = wire.ObjectMeshResult(
        key=req.key,
        item=item_hash,
        vertex_count=int(len(mesh.positions)),
        index_count=int(len(mesh.indices)),
        materials=mesh.materials,
        colors=dict(mesh.colors),
    )
    blobs = {
        "positions": mesh.positions,
        "normals": mesh.normals,
        "indices": mesh.indices,
        "material": mesh.material,
    }
    return msgspec.to_builtins(reply), blobs


def aspect_keys(library: Library, part: Instance) -> dict[str, str]:
    """The mesh key of each aspect an instance's item declares (T-281), its other parameters kept: what the
    client draws a signal with while a train runs. Empty for an item without aspects."""
    record = library.record(part.item_hash)
    definition = None if record is None else library.parsed(record)
    if not isinstance(definition, Item) or definition.aspects is None:
        return {}
    given = dict(part.parameters)
    found: dict[str, str] = {}
    for name in definition.aspects.states:
        given[definition.aspects.parameter] = name
        found[name] = library.project.placement.key_for(part.item_hash, tuple(sorted(given.items())))
    return found


def instances(
    project: ProjectState, tile: tuple[int, int] | None
) -> tuple[wire.ObjectInstancesResult, np.ndarray]:
    """The instance groups of the active variant's objects and their transforms, group by group.
    A group holds the objects of one mesh key in one 512 m context tile; its rows are relative to the
    tile's origin (ADR 0026 §3)."""
    base = base_of(project)
    posed = scene(project, objects_of(project))
    library = Library(project)
    aspects: dict[str, dict[str, str]] = {}
    by_group: dict[tuple[str, tuple[int, int]], tuple[list[str], list[np.ndarray]]] = {}
    for object_id, flat, world in zip(posed.ids, posed.flats, posed.worlds, strict=True):
        cell = tile_of((float(world[0, 3]), float(world[1, 3])))
        if tile is not None and cell != tuple(tile):
            continue
        matrices = instance_matrices(flat, world)
        for part, key, matrix in zip(flat.instances, mesh_keys(project, flat), matrices, strict=True):
            if key not in aspects:
                aspects[key] = aspect_keys(library, part)
            ids, held = by_group.setdefault((key, cell), ([], []))
            ids.append(object_id)
            held.append(matrix)
    groups: list[wire.InstanceGroupDTO] = []
    stacked: list[np.ndarray] = []
    first = 0
    for key, cell in sorted(by_group):
        ids, held = by_group[(key, cell)]
        origin = tile_origin(base, cell[0], cell[1])
        groups.append(
            wire.InstanceGroupDTO(
                mesh_key=key,
                first=first,
                count=len(ids),
                object_ids=tuple(ids),
                tile=cell,
                origin=origin,
                aspect_keys=aspects[key],
            )
        )
        stacked.extend(held)
        first += len(ids)
    if stacked:
        origins = np.array([group.origin for group in groups], dtype=np.float64)
        origins = np.repeat(origins, [group.count for group in groups], axis=0)
        rows = godot_rows(np.stack(stacked), base, origins)
    else:
        rows = np.zeros((0, 12), dtype="<f4")
    result = wire.ObjectInstancesResult(
        revision=project.revision, groups=tuple(groups), skipped=tuple(posed.skipped)
    )
    return result, rows


def handle_object_instances(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = require_project(session)
    req = convert(params, wire.ObjectInstancesParams)
    result, rows = instances(project, req.tile)
    return msgspec.to_builtins(result), {"transforms": rows}


# --- object.preview -----------------------------------------------------------------------------------------


def preview_height_ref(project: ProjectState, req: wire.ObjectPreviewParams) -> str:
    """The height reference a preview uses: the request's, else its definition's."""
    if req.snap.height_ref is not None:
        return req.snap.height_ref
    root = Library(project).placeable(req.ref).root
    assert root is not None
    return root.height_ref


def adjusted(placement: Placement, req: wire.ObjectPreviewParams) -> Placement:
    """A snapped placement turned by the request's `heading`, and on a track with the station, offset and
    height the request keeps (T-193's gizmo handles)."""
    for value in (req.heading, req.keep_s, req.keep_y, req.keep_z):
        if value is not None and not math.isfinite(value):
            raise ProtocolError(ErrorCode.BAD_PARAMS, "heading and the kept values must be finite")
    if isinstance(placement, WorldAnchor):
        return replace(placement, yaw=placement.yaw + float(req.heading))
    assert isinstance(placement, LrsAnchor)
    return LrsAnchor(
        placement.alignment_id,
        placement.s if req.keep_s is None else float(req.keep_s),
        placement.y if req.keep_y is None else float(req.keep_y),
        placement.z if req.keep_z is None else float(req.keep_z),
        placement.heading_offset + float(req.heading),
    )


def preview_work(
    project: ProjectState, req: wire.ObjectPreviewParams, ground: Ground | None
) -> HandlerResult:
    """The snapped placement of a ghost and its instance transforms. Nothing is changed."""
    for value in (req.pointer.e, req.pointer.n, req.pointer.h):
        if not math.isfinite(value):
            raise ProtocolError(ErrorCode.BAD_PARAMS, "the pointer needs finite coordinates")
    library = Library(project)
    placeable = library.placeable(req.ref)
    parameters = commands_.parameters_of(req.parameters)
    flat = library.flattened(placeable.sha256, placeable.refs, dict(parameters))
    root = flat.root
    request = snapping.SnapRequest(
        track=req.snap.track,
        station_step=float(req.snap.station_step),
        offset_step=float(req.snap.offset_step),
        height_ref=req.snap.height_ref,
        attach=req.snap.attach,
    )
    try:
        snapped = snapping.snap(
            (req.pointer.e, req.pointer.n, req.pointer.h),
            anchoring=root.anchoring,
            follows=root.follows,
            height_ref=root.height_ref,
            request=request,
            tracks=tracks(project),
            targets=attach_targets(project) if req.snap.attach else (),
            ground=ground,
            formation=None,  # no section model yet: a formation height is not available (T-191)
        )
    except PlacementError as exc:
        raise refusal(exc) from None
    keys: tuple[str, ...] = ()
    rows = np.zeros((0, 12), dtype="<f4")
    placement = None if snapped.placement is None else adjusted(snapped.placement, req)
    if placement is not None:
        world, ok = poses(project, [(placement, root.follows)])
        if ok[0]:
            keys = tuple(mesh_keys(project, flat))
            rows = godot_rows(instance_matrices(flat, world[0]), base_of(project))
    key, message = snapped.key, snapped.message
    unknown = corridor_sections.ground_unknown(project)
    if key == GROUND_NOT_AVAILABLE and unknown is not None:  # T-317
        key, message = unknown.key, unknown.message
    reply = wire.ObjectPreviewResult(
        seq=req.seq,
        placement=None if placement is None else commands_.placement_dto(placement),
        snap_kind=snapped.kind,
        height_ref=snapped.height_ref,
        height_available=snapped.height_available,
        key=key,
        message=message,
        track_id=snapped.track_id,
        s=snapped.s,
        y=snapped.y,
        target=snapped.target,
        mesh_keys=keys,
    )
    return msgspec.to_builtins(reply), {"transforms": rows}


# --- generator.preview --------------------------------------------------------------------------------------


def generator_preview_work(
    project: ProjectState, req: wire.GeneratorPreviewParams, heights: Sequence[float]
) -> HandlerResult:
    """The instances `generator.create` would make for the same inputs, grouped by mesh key in slot order.
    Nothing is changed (T-193)."""
    prepared = commands_.prepare_generator(project, req.kind, req.ref, req.spec, req.parameters, heights)
    placeable = prepared.placeable
    flat = Library(project).flattened(placeable.sha256, placeable.refs, dict(prepared.parameters))
    world, ok = poses(project, [(slot.placement, flat.root.follows) for slot in prepared.slots])
    keys = mesh_keys(project, flat)
    by_key: dict[str, tuple[list[str], list[np.ndarray]]] = {}
    for index, slot in enumerate(prepared.slots):
        if not ok[index]:
            continue
        for key, matrix in zip(keys, instance_matrices(flat, world[index]), strict=True):
            held_slots, held = by_key.setdefault(key, ([], []))
            held_slots.append(slot.key)
            held.append(matrix)
    groups: list[wire.SlotGroupDTO] = []
    stacked: list[np.ndarray] = []
    first = 0
    for key in sorted(by_key):
        held_slots, held = by_key[key]
        groups.append(wire.SlotGroupDTO(mesh_key=key, first=first, count=len(held), slots=tuple(held_slots)))
        stacked.extend(held)
        first += len(held)
    rows = godot_rows(np.stack(stacked), base_of(project)) if stacked else np.zeros((0, 12), dtype="<f4")
    reply = wire.GeneratorPreviewResult(
        seq=req.seq, slots=tuple(slot.key for slot in prepared.slots), groups=tuple(groups)
    )
    return msgspec.to_builtins(reply), {"transforms": rows}
