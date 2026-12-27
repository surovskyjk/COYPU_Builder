"""The IFC export's view of the placed objects and the structures (T-224 B contracts 5 and 6).

`object_fields` poses every object of a variant as the viewport does (`placement_scene`) and gives each its
GlobalId (its `guid`'s, ADR 0024 §4), its parts and its linear placement on its track: the distance from the
alignment's start, the offsets of its origin in the track frame there and its axes in that frame. The item
meshes are built once per mesh key in float64, wound counter-clockwise from outside as IFC reads them. A
platform rule's section takes the body the app draws swept along the track (`rule_meshes`), in place of its
straight item.

`structure_fields` lays out each structure on the snapshot's thread, as `structure.get` does, and leaves its
bodies to the export (`structure_bodies`), meshed in the job from the layout.

`quantity_source` gives the export the quantity records of the variant: the project's held result for the
current history position, else the facts the engine reads, so the job computes them. A variant that is not
the active one has none (the engine measures the active variant only).
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from functools import partial
from typing import Any, Final

import numpy as np

from coypu_design.placement.assembly import is_sha256
from coypu_design.placement.item import Item
from coypu_design.placement.pose import as_matrix
from coypu_design.placement.primitives import item_mesh
from coypu_design.quantities.records import QuantityResult
from coypu_design.structures import mesh as structure_mesh
from coypu_document import placement_rows
from coypu_io_ifc.guid import global_id
from coypu_io_ifc.mapping import assembly_ifc
from coypu_io_ifc.view import ItemMesh, ObjectPart, ObjectPose, StructureBodies, WorldMesh
from coypu_io_mesh.track import chunk_span
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.lrs import frames
from coypu_model.anchor import LrsAnchor
from coypu_server.errors import ProtocolError
from coypu_server.session import ProjectState

ITEM_ROLE: Final = "item"
ASSEMBLY_ROLE: Final = "assembly"
PLATFORM_KIND: Final = "platform"


# --- objects ----------------------------------------------------------------------------------------------


def _item_of(library: Any, item_hash: str) -> Item | None:
    record = library.record(item_hash)
    definition = None if record is None else library.parsed(record)
    return definition if isinstance(definition, Item) else None


def _item_mesh(project: ProjectState, key: str, item: Item, parameters: Any) -> ItemMesh:
    """An item's mesh in float64; one with an imported model takes the placement cache's float32 mesh."""
    from coypu_server import model_import

    resolved = item.resolve(dict(parameters))
    if any(primitive.kind == "model" for primitive in resolved.primitives):
        arrays = project.placement.mesh(key, item, parameters, model_import.loader(project))
        vertices = np.asarray(arrays.positions, dtype=np.float64)
        triangles = np.asarray(arrays.indices, dtype=np.int64).reshape(-1, 3)
    else:
        mesh = item_mesh(resolved)
        vertices = np.asarray(mesh.positions, dtype=np.float64)
        triangles = np.asarray(mesh.triangles, dtype=np.int64).reshape(-1, 3)
    return ItemMesh(key, vertices, np.ascontiguousarray(triangles[:, [0, 2, 1]], dtype=np.int32))


def _platform_generators(project: ProjectState, variant: str) -> frozenset[str]:
    """The generators of `variant` whose rule lays out a platform."""
    from coypu_server import placement_scene, rule_generators

    found = set()
    for row, record in placement_scene.generators_of(project, variant):
        definition = project.definitions.get(record.ref)
        if definition is None or definition.kind != rule_generators.DEFINITION_KIND:
            continue
        try:
            rule = rule_generators.parsed(definition)
        except (ProtocolError, ValueError):
            continue
        if rule.kind == PLATFORM_KIND:
            found.add(str(uuid.UUID(row.id)))
    return frozenset(found)


def linear_pose(alignment: Alignment, design_id: str, station: float, world: np.ndarray) -> ObjectPose:
    """The pose of an object anchored at `station` on a track: its distance from the alignment's start, the
    offsets of its origin in the track frame there (tangent, left, up) and its axes in that frame."""
    frame = frames(alignment, np.array([station]))
    axes = np.column_stack([frame.tangent[0], frame.left[0], frame.up[0]])
    offset = axes.T @ (world[:3, 3] - frame.origin[0])
    return ObjectPose(
        world=world,
        track=str(uuid.UUID(design_id)),
        distance=float(station - alignment.station_start),
        longitudinal=float(offset[0]),
        lateral=float(offset[1]),
        vertical=float(offset[2]),
        relative=axes.T @ world[:3, :3],
    )


def _world_mesh(vertices: np.ndarray, triangles: np.ndarray) -> WorldMesh:
    return WorldMesh(
        np.asarray(vertices, dtype=np.float64), np.asarray(triangles, dtype=np.int32).reshape(-1, 3)
    )


def _part_keys(names: list[str]) -> list[str]:
    """Each part's key: its path of names, or its index when it has none or repeats one."""
    seen: set[str] = set()
    keys = []
    for index, name in enumerate(names):
        key = name if name and name not in seen else str(index)
        seen.add(key)
        keys.append(key)
    return keys


def _declared(library: Any, record: Any) -> tuple[str, tuple[str, str | None] | None]:
    """An object's role and the class its definition declares: its item's, or its assembly's
    (`assembly_ifc`); None for an item that names no class, or a definition the project lacks."""
    if record.ref_kind == ITEM_ROLE:
        top = library.record(record.ref) if is_sha256(record.ref) else library.named((ITEM_ROLE,), record.ref)
        item = None if top is None else _item_of(library, top.sha256)
        if item is None or item.ifc_class is None:
            return ITEM_ROLE, None
        return ITEM_ROLE, (item.ifc_class, item.ifc_predefined_type)
    top = library.record(record.ref) if is_sha256(record.ref) else None
    return ASSEMBLY_ROLE, assembly_ifc(record.ref if top is None else top.name)


def object_identity(project: ProjectState, row: Any) -> dict[str, Any]:
    """The `EntityInfo` members that name one object without posing it: its GlobalId, its role, its name and
    the class it declares (`ifc.mapping`)."""
    from coypu_server import placement_scene

    record = placement_rows.object_of(row.data)
    try:
        role, declared = _declared(placement_scene.Library(project), record)
    except ProtocolError:
        role, declared = ITEM_ROLE, None
    return {"global_id": global_id(record.guid), "name": record.name, "role": role, "item_ifc": declared}


@dataclass
class ObjectFields:
    """The `EntityInfo` members of each object of a variant by its row id, and the item meshes they name."""

    fields: dict[str, dict[str, Any]]
    meshes: dict[str, ItemMesh]


def object_fields(project: ProjectState, variant: str) -> ObjectFields:
    """The objects of `variant`, posed (see the module). An object whose definition or track is missing has
    no pose, and the export counts it as deferred."""
    from coypu_server import placement_scene, rule_meshes

    library = placement_scene.Library(project)
    rows = placement_scene.objects_of(project, variant)
    platforms = _platform_generators(project, variant)
    flats: list[Any] = []
    for _row, record in rows:
        try:
            flats.append(library.flattened(record.ref, record.refs, record.parameter_map()))
        except ProtocolError:
            flats.append(None)
    posable = [(index, flat) for index, flat in enumerate(flats) if flat is not None]
    worlds, ok = placement_scene.poses(
        project, [(rows[index][1].placement, flat.root.follows) for index, flat in posable]
    )
    pose_of = {index: (worlds[k], bool(ok[k])) for k, (index, _flat) in enumerate(posable)}
    alignments: dict[str, Alignment | None] = {}
    fields: dict[str, dict[str, Any]] = {}
    meshes: dict[str, ItemMesh] = {}
    for index, (row, record) in enumerate(rows):
        flat = flats[index]
        generator = record.generator or row.parent
        canonical_generator = None if generator is None else str(uuid.UUID(generator))
        entry: dict[str, Any] = {
            "global_id": global_id(record.guid),
            "generator": canonical_generator,
            "slot": record.slot,
            "name": record.name,
        }
        if record.text:
            entry["text"] = record.text  # T-264: the post's board, `COYPU_Design.Text`
        fields[row.id] = entry
        is_item = record.ref_kind == ITEM_ROLE
        try:
            entry["role"], entry["item_ifc"] = _declared(library, record)
        except ProtocolError:
            entry["role"], entry["item_ifc"] = (ITEM_ROLE if is_item else ASSEMBLY_ROLE), None
        if flat is None:
            continue
        world, posed = pose_of[index]
        if not posed:
            continue
        anchor = record.placement
        if isinstance(anchor, LrsAnchor):
            if anchor.alignment_id not in alignments:
                alignments[anchor.alignment_id] = placement_scene.alignment_of(project, anchor.alignment_id)
            alignment = alignments[anchor.alignment_id]
            if alignment is None:
                continue
            station = float(np.clip(anchor.s, alignment.station_start, alignment.station_end))
            entry["pose"] = linear_pose(alignment, anchor.alignment_id, station, np.asarray(world))
        else:
            entry["pose"] = ObjectPose(world=np.asarray(world, dtype=np.float64))
        swept = None
        if canonical_generator in platforms and is_item:
            entry["platform"] = canonical_generator
            mesh = rule_meshes.object_mesh(project, library, record)
            if mesh is not None:
                swept = _world_mesh(mesh.vertices, np.asarray(mesh.indices).reshape(-1, 3)[:, [0, 2, 1]])
        parts = []
        keys = _part_keys([instance.part for instance in flat.instances])
        for key, instance in zip(keys, flat.instances, strict=True):
            item = _item_of(library, instance.item_hash)
            if item is None:
                continue
            mesh_key = project.placement.key_for(instance.item_hash, instance.parameters)
            if swept is None and mesh_key not in meshes:
                meshes[mesh_key] = _item_mesh(project, mesh_key, item, instance.parameters)
            parts.append(
                ObjectPart(
                    key="" if is_item else key,
                    name=item.name,
                    local=as_matrix(instance.local_transform),
                    mesh_key=None if swept is not None else mesh_key,
                    item_ifc=None if item.ifc_class is None else (item.ifc_class, item.ifc_predefined_type),
                    world_mesh=swept,
                )
            )
            if is_item:
                break
        entry["parts"] = tuple(parts)
    return ObjectFields(fields, meshes)


# --- structures -------------------------------------------------------------------------------------------


def _welded(mesh: Any) -> WorldMesh:
    """A structure mesh (three vertices of its own per triangle) as a shared-vertex mesh."""
    vertices = np.asarray(mesh.vertices, dtype=np.float64)
    if len(vertices) == 0:
        return WorldMesh(np.empty((0, 3)), np.empty((0, 3), dtype=np.int32))
    unique, inverse = np.unique(vertices, axis=0, return_inverse=True)
    return WorldMesh(unique, np.asarray(inverse, dtype=np.int32).reshape(-1, 3))


def structure_bodies(
    family: Any, params: Mapping[str, float], alignment: Alignment, layout: Any
) -> StructureBodies:
    """The bodies of a structure laid out by `layout`, by its family's kind (contract 6)."""
    kind = family.kind
    if kind == "bridge":
        parts = structure_mesh.bridge_parts(family, params, alignment, layout)
        return StructureBodies(
            deck=_welded(parts.deck),
            piers=tuple(_welded(mesh) for mesh in parts.piers),
            abutments=tuple(_welded(mesh) for mesh in parts.abutments),
            foundations=tuple(_welded(mesh) for mesh in parts.foundations),
        )
    if kind == "tunnel":
        crown = [s for s, _h in layout.crown]
        if len(crown) < 2:
            return StructureBodies()
        lining: tuple[tuple[str, WorldMesh], ...] = ()
        if family.profile:
            lining = tuple(
                (str(index), _welded(structure_mesh.tunnel_lining(family, alignment, layout, lo, hi, params)))
                for index, (lo, hi) in enumerate(chunk_span(min(crown), max(crown)))
            )
        elements = (
            *structure_mesh.tunnel_portals(family, params, alignment, layout),
            *structure_mesh.box_parts(family, params, alignment, layout),
        )
        return StructureBodies(lining=lining, elements=tuple((key, _welded(mesh)) for key, mesh in elements))
    if structure_role(family) == "underpass":
        parts = structure_mesh.underpass_parts(family, params, layout)
        return StructureBodies(elements=tuple((key, _welded(mesh)) for key, mesh in parts))
    return StructureBodies(body=_welded(structure_mesh.structure_mesh(family, params, alignment, layout)))


def structure_role(family: Any) -> str:
    """A structure's role in the IFC mapping: its family's kind, or for a noise wall and an underpass their
    form's role (T-257)."""
    if family.kind == "wall" and family.form == "noise":
        return "noise_wall"
    if family.kind == "culvert" and family.form == "underpass":
        return "underpass"
    return family.kind


def structure_fields(project: ProjectState, row: Any, heights: Any) -> dict[str, Any]:
    """The `EntityInfo` members of a structure row: its name, its family's kind as its role, its track and
    range, and its bodies to mesh in the job; only the name and track when it is not laid out."""
    from coypu_document import structure_rows
    from coypu_server import structure_views

    record = structure_rows.structure_of(row.data)
    entry: dict[str, Any] = {
        "name": record.name,
        "track": str(uuid.UUID(record.alignment_id)),
        "stations": (float(record.s_from), float(record.s_to)),
    }
    try:
        placed = structure_views.placed_one(project, row, record, heights)
    except ProtocolError:  # its family is unknown: it is not laid out
        placed = None
    if placed is None:
        return entry
    entry["role"] = structure_role(placed.entry.family)
    layout = structure_views.layout_of(placed, heights)
    if layout is not None:
        entry["structure_bodies"] = partial(
            structure_bodies, placed.entry.family, dict(placed.params), placed.alignment, layout
        )
    return entry


# --- cables -----------------------------------------------------------------------------------------------

CARRIERS: Final = ("trough", "pipe", "pole")
"""The solids of a cable route's carrier (T-282)."""


def cable_body(meshes: tuple[Any, ...], trench: Any = None) -> StructureBodies:
    """The bodies of a cable or a route: its carrier's solids joined, and its open trench (T-291)."""
    from coypu_design.cables.mesh import join
    from coypu_io_ifc.elements_structures import TRENCH

    def world(mesh: Any) -> WorldMesh:
        triangles = np.asarray(mesh.indices, dtype=np.int32).reshape(-1, 3)
        return WorldMesh(np.asarray(mesh.vertices, dtype=np.float64), triangles)

    return StructureBodies(
        body=world(join(list(meshes))) if meshes else None,
        elements=() if trench is None else ((TRENCH, world(trench)),),
    )


def cable_fields(project: ProjectState, variant: str, heights: Any) -> dict[str, dict[str, Any]]:
    """The `EntityInfo` members of each cable route and cable of `variant`, by its row (T-282 contract 7)."""
    from coypu_design.cables.mesh import cable_line, cable_tube, route_meshes, trench_solid
    from coypu_server.cable_scene import network_of

    network = network_of(project, heights, variant)
    found: dict[str, dict[str, Any]] = {}
    for row, record in network.rows:
        kinds = route_meshes(network.paths[row.id])
        carriers = [kind for kind in CARRIERS if kind in kinds]
        trench = trench_solid(network.paths[row.id])
        role = carriers[0] if len(carriers) == 1 and carriers[0] != "pole" else "route"
        if trench is not None and not carriers:
            role = "trench"
        found[row.id] = {"name": record.name, "role": role}
        if carriers or trench is not None:
            meshes = tuple(kinds[kind] for kind in carriers)
            found[row.id]["structure_bodies"] = partial(cable_body, meshes, trench)
    for row, record in network.cable_rows:
        found[row.id] = {"name": record.cable.name, "role": "cable"}
    facts = network.facts()
    ends = {item.id: np.array(item.position) for item in network.objects.values()}
    for fact in facts:
        path = network.paths[fact.cable.route_id]
        own = [other for other in facts if other.cable.route_id == fact.cable.route_id]
        tube = cable_tube(cable_line(path, fact, own, ends))
        if len(tube.vertices):
            found[fact.id]["structure_bodies"] = partial(cable_body, (tube,))
    return found


# --- quantities -------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class QuantitySource:
    """The quantity records an export reads: the held `result`, or the `facts` to compute them from."""

    variant: str
    result: QuantityResult | None = None
    facts: Any = None

    def quantities(self) -> QuantityResult | None:
        if self.result is not None:
            return self.result
        if self.facts is None:
            return None
        from coypu_design.quantities import engine

        return engine.compute(self.facts, self.variant)


def quantity_source(project: ProjectState, variant: str, heights: Any) -> QuantitySource:
    from coypu_server import quantity_jobs, quantity_view

    if variant != project.active_variant_id():
        return QuantitySource(variant)
    held = project.quantity_results.get(quantity_jobs._cache_key(project))
    if held is not None:
        return QuantitySource(variant, result=held)
    return QuantitySource(variant, facts=quantity_view.snapshot(project, heights))


# --- the GlobalIds of the export's paths (T-224 B contract 8) ---------------------------------------------

RAIL_SIDES: Final = ("left", "right")
EARTHWORK_KINDS: Final = ("cut", "fill", "topsoil")
JUNCTION_RAILS_MAX: Final = 64
"""More rail lines than any junction family draws."""
BRIDGE_ELEMENT_PITCH_M: Final = 5.0
"""Fewer metres per pier than any bridge family spans, so the bound on a bridge's elements holds."""


def _piece_keys(project: ProjectState, row_id: str, blocked: int) -> list[str]:
    """Every key a track's pieces can take (`<region>.<span>.<chunk>`): a span per blocked range and one
    more in each region, and the chunks of the longest region. A superset: an unused key costs a hash."""
    entry = project.design_entry(row_id)
    alignment = None if entry is None else _alignment(project, row_id)
    if entry is None or alignment is None:
        return []
    regions = [(r.station_from, r.station_to) for r in entry.section_regions] or [
        (alignment.station_start, alignment.station_end)
    ]
    longest = max(hi - lo for lo, hi in regions)
    chunks = len(chunk_span(0.0, max(longest, 0.0))) + 1
    return [f"{r}.{s}.{c}" for r in range(len(regions)) for s in range(blocked + 1) for c in range(chunks)]


def _alignment(project: ProjectState, row_id: str) -> Alignment | None:
    from coypu_server import placement_scene

    return placement_scene.alignment_of(project, row_id)


def _course_codes(project: ProjectState, row_id: str) -> set[str]:
    from coypu_server import sections as corridor_sections

    entry = project.design_entry(row_id)
    codes: set[str] = set()
    for record in () if entry is None else entry.section_regions:
        try:
            codes.update(
                area.code for area in corridor_sections.section_by_ref(project, record.section).areas
            )
        except ProtocolError:
            continue
    return codes


def _design_paths(project: ProjectState, row_id: str, junctions: int) -> list[str]:
    from coypu_io_ifc.elements_objects import lineside_path
    from coypu_server.structure_scene import structures_of

    design = uuid.UUID(row_id)
    blocked = junctions + len(structures_of(project, row_id, project.design[row_id].variant_id))
    paths = [f"part/track/{design}", lineside_path(row_id)]
    codes = sorted(_course_codes(project, row_id))
    for key in _piece_keys(project, row_id, blocked):
        paths.extend(f"rail/{design}/{key}/{side}" for side in RAIL_SIDES)
        paths.append(f"sleepers/{design}/{key}")
        paths.extend(f"earthworks/{design}/{kind}/{key}" for kind in EARTHWORK_KINDS)
        paths.extend(f"course/{design}/{code}/{key}" for code in codes)
    return paths


def _structure_paths(row: Any) -> list[str]:
    from coypu_document import structure_rows
    from coypu_io_ifc.elements_structures import (
        BRIDGE_PARTS,
        TUNNEL_ELEMENT_KEYS,
        bridge_element_path,
        bridge_part_path,
        lining_path,
        tunnel_element_path,
    )

    record = structure_rows.structure_of(row.data)
    length = max(float(record.s_to - record.s_from), 0.0)
    paths = []
    for part in BRIDGE_PARTS:
        paths.append(bridge_part_path(row.id, part))
        count = int(length / BRIDGE_ELEMENT_PITCH_M) + 3
        paths.extend(bridge_element_path(row.id, part, index) for index in range(count))
    chunks = len(chunk_span(0.0, length)) + 1
    paths.extend(lining_path(row.id, str(index)) for index in range(chunks))
    paths.extend(tunnel_element_path(row.id, key) for key in TUNNEL_ELEMENT_KEYS)
    return paths


def _object_paths(project: ProjectState, library: Any, row: Any) -> list[str]:
    from coypu_io_ifc.elements_objects import assembly_part_path

    record = placement_rows.object_of(row.data)
    if record.ref_kind == ITEM_ROLE:
        return []
    try:
        flat = library.flattened(record.ref, record.refs, record.parameter_map())
    except ProtocolError:
        return []
    return [
        assembly_part_path(row.id, key) for key in _part_keys([instance.part for instance in flat.instances])
    ]


def export_paths(project: ProjectState) -> dict[str, str]:
    """The GlobalId of every path the IFC export can write for the project's entities, each to the id of the
    entity that owns it (contract 8): a track's part, lineside part, rails, sleepers, courses and earthworks;
    a junction's part, rails and bearers; an assembly's parts; a platform's part (its generator); a bridge's
    parts and elements, a tunnel's lining, and a cable route's trench. The piece keys and element indices are
    bounded supersets of what an export writes, so a GlobalId of any export of the current document
    resolves."""
    from coypu_io_ifc.elements_objects import platform_path
    from coypu_io_ifc.elements_structures import trench_path
    from coypu_io_ifc.guid import global_id_for_path
    from coypu_server import placement_scene

    namespace = str(uuid.UUID(project.project_id))
    junctions: dict[str, int] = {}
    for row in project.design.values():
        if row.kind == "junction":
            junctions[row.variant_id] = junctions.get(row.variant_id, 0) + 1
    library = placement_scene.Library(project)
    table: dict[str, str] = {}
    for row_id, row in sorted(project.design.items()):
        try:
            canonical = uuid.UUID(row_id)
        except ValueError:
            continue
        if row.kind == "alignment_design":
            paths = _design_paths(project, row_id, junctions.get(row.variant_id, 0))
        elif row.kind == "junction":
            paths = [f"part/junction/{canonical}", f"junction/{canonical}/bearers"]
            paths.extend(f"junction/{canonical}/rail/{index}" for index in range(JUNCTION_RAILS_MAX))
        elif row.kind == "structure":
            paths = _structure_paths(row)
        elif row.kind == placement_rows.OBJECT_KIND:
            paths = _object_paths(project, library, row)
        elif row.kind == placement_rows.GENERATOR_KIND:
            paths = [platform_path(row_id)]
        elif row.kind == "cable_route":
            paths = [trench_path(row_id)]
        else:
            continue
        for path in paths:
            table.setdefault(global_id_for_path(namespace, path), row_id)
    return table


def object_guids(project: ProjectState) -> dict[uuid.UUID, str]:
    """Each object's id to its `guid`, the GlobalId the export gives it (ADR 0024 §4)."""
    found: dict[uuid.UUID, str] = {}
    for row_id, row in project.design.items():
        if row.kind != placement_rows.OBJECT_KIND:
            continue
        try:
            found[uuid.UUID(row_id)] = placement_rows.object_of(row.data).guid
        except (ValueError, placement_rows.PlacementRowError):
            continue
    return found
