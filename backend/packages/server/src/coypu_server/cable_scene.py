"""The cables in the session (T-282, ADR 0031): the route types, the rows of the active variant, the objects a
cable can end at, and every route laid out on the designs and the ground as they are now.

A type is found by its SHA-256 or its name: the project's own types first, then the built-in ones, which are
package data of `coypu_design.cables` (`catalogue/*.yaml`). A route names each type by the SHA-256 of its
text, and the project keeps that text, so it opens and lays out the same with no catalogue installed.
"""

from __future__ import annotations

import functools
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from importlib import resources
from typing import Any, Final

import numpy as np

from coypu_design.cables.cable import run_of
from coypu_design.cables.checks import (
    CableFact,
    CableIssue,
    CableView,
    Foundation,
    StructureRange,
    check,
)
from coypu_design.cables.path import RoutePath, lay_out
from coypu_design.cables.route_type import RouteType, load_route_type
from coypu_design.cables.schema import KIND
from coypu_design.placement.item import Item
from coypu_document import cable_rows
from coypu_document.cable_rows import CABLE_KIND, ROUTE_KIND, CableRecord, RouteRecord
from coypu_document.definitions import DefinitionRecord, record_of
from coypu_document.design_tables import DesignRow
from coypu_document.placement_rows import OBJECT_KIND, ObjectRecord
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.messages import MessageError, keyed
from coypu_model.anchor import LrsAnchor
from coypu_protocol.spec import ErrorCode
from coypu_server.errors import ProtocolError
from coypu_server.message_keys import MESSAGES, refusal
from coypu_server.placement_scene import Library, alignment_of, objects_of, scene
from coypu_server.session import ProjectState

Heights = Callable[[np.ndarray, np.ndarray], tuple[np.ndarray, np.ndarray]]
SCHEMA_VERSION: Final = "1"
BUILTIN: Final = "builtin"
PROJECT: Final = "project"
ROLE_OF_CLASS: Final[Mapping[str, str]] = {
    "IfcElectricDistributionBoard": "cabinet",
    "IfcDistributionChamberElement": "chamber",
    "IfcSignal": "signal",
    "IfcLightFixture": "lamp",
    "IfcDiscreteAccessory.RAIL_LUBRICATION": "lubricator",
    "IfcColumn": "mast",
}
"""The role a cable's end has, by the IFC class of its item, alone or with its predefined type, in the order
an assembly's parts are read."""
ROLES: Final = (*dict.fromkeys(ROLE_OF_CLASS.values()), "object")
FOUNDATION_CLASSES: Final = frozenset({"IfcColumn", "IfcFooting", "IfcSignal", "IfcLightFixture"})
BURIED_STRUCTURES: Final = ("bridge", "tunnel")


def refuse(code: ErrorCode, key: str, **args: Any) -> ProtocolError:
    return refusal(code, keyed(MESSAGES, key, **args))


# --- the types --------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class TypeEntry:
    record: DefinitionRecord
    type: RouteType
    source: str


def entry_of(text: str, source: str, name: str) -> TypeEntry:
    """A type from its text; a keyed `MessageError` for one that cannot be used."""
    found = load_route_type(text, source=name)
    return TypeEntry(record_of(KIND, found.name, SCHEMA_VERSION, text), found, source)


@functools.cache
def builtin_types() -> tuple[TypeEntry, ...]:
    folder = resources.files("coypu_design.cables").joinpath("catalogue")
    files = sorted((item for item in folder.iterdir() if item.name.endswith(".yaml")), key=lambda i: i.name)
    return tuple(entry_of(item.read_bytes().decode("utf-8"), BUILTIN, item.name) for item in files)


@functools.lru_cache(maxsize=256)
def _project_type(sha256: str, text: str, name: str) -> TypeEntry | None:
    try:
        return entry_of(text, PROJECT, name)
    except MessageError:
        return None


def types_of(project: ProjectState) -> tuple[TypeEntry, ...]:
    """The project's own types, by SHA-256, then the built-in ones, by name."""
    builtin = {entry.record.sha256 for entry in builtin_types()}
    own = [
        _project_type(sha, record.text, record.name)
        for sha, record in sorted(project.definitions.items())
        if record.kind == KIND and sha not in builtin
    ]
    return (*(entry for entry in own if entry is not None), *builtin_types())


def type_by_ref(project: ProjectState, ref: str) -> TypeEntry:
    listed = types_of(project)
    for entry in listed:
        if entry.record.sha256 == ref:
            return entry
    for entry in listed:
        if entry.type.name == ref:
            return entry
    raise refuse(ErrorCode.NOT_FOUND, "cable.unknown_type", ref=ref)


# --- the rows ---------------------------------------------------------------------------------------------


def _rows(project: ProjectState, kind: str, variant_id: str | None) -> list[DesignRow]:
    variant = project.active_variant_id() if variant_id is None else variant_id
    return [
        row for _id, row in sorted(project.design.items()) if row.kind == kind and row.variant_id == variant
    ]


def routes_of(project: ProjectState, variant_id: str | None = None) -> list[tuple[DesignRow, RouteRecord]]:
    """The cable routes of a variant (the active one by default), by id."""
    return [(row, cable_rows.route_of(row.data)) for row in _rows(project, ROUTE_KIND, variant_id)]


def cables_of(project: ProjectState, variant_id: str | None = None) -> list[tuple[DesignRow, CableRecord]]:
    return [(row, cable_rows.cable_of(row.data)) for row in _rows(project, CABLE_KIND, variant_id)]


def row_of(project: ProjectState, row_id: str, kinds: Sequence[str]) -> DesignRow:
    """A route's or a cable's row of the active variant; refused with `cable.unknown`."""
    row = project.design.get(row_id)
    if row is None or row.kind not in kinds or row.variant_id != project.active_variant_id():
        raise refuse(ErrorCode.NOT_FOUND, "cable.unknown", id=row_id)
    return row


# --- the objects at the ends -------------------------------------------------------------------------------


@dataclass(frozen=True)
class EndObject:
    """A placed object as a cable's end."""

    id: str
    name: str
    role: str
    position: tuple[float, float, float]
    alignment_id: str = ""
    station: float | None = None
    founded: bool = False
    title: str = ""  # the name as a drawing prints it (T-291)


def _title(name: str, definition: DefinitionRecord | None) -> str:
    """An object's name on a drawing: the name of its library item, which a name starts with until the user
    gives another, in words ("street_lamp 3" is "Street lamp 3"); any other name as it is."""
    item = "" if definition is None else definition.name
    rest = name[len(item) :]
    if not item or not name.startswith(item) or (rest and not rest.startswith(" ")):
        return name
    words = item.replace("_", " ").strip()
    return words[:1].upper() + words[1:] + rest


def _classes(library: Library, flat: Any) -> frozenset[str]:
    found = set()
    for sha in {instance.item_hash for instance in flat.instances}:
        record = library.record(sha)
        item = None if record is None else library.parsed(record)
        if isinstance(item, Item) and item.ifc_class is not None:
            found |= {item.ifc_class, f"{item.ifc_class}.{item.ifc_predefined_type}"}
    return frozenset(found)


def end_objects(project: ProjectState, variant_id: str | None = None) -> dict[str, EndObject]:
    """The placed objects of a variant that have a pose, by id, each with its role."""
    objects: list[tuple[DesignRow, ObjectRecord]] = objects_of(project, variant_id)
    if not objects:
        return {}
    posed = scene(project, objects)
    records = {row.id: record for row, record in objects}
    library = Library(project)
    known: dict[int, frozenset[str]] = {}
    out: dict[str, EndObject] = {}
    for object_id, flat, world in zip(posed.ids, posed.flats, posed.worlds, strict=True):
        classes = known.setdefault(id(flat), _classes(library, flat))
        record = records[object_id]
        anchor = record.placement if isinstance(record.placement, LrsAnchor) else None
        out[object_id] = EndObject(
            id=object_id,
            name=record.name,
            role=next((role for name, role in ROLE_OF_CLASS.items() if name in classes), "object"),
            position=(float(world[0, 3]), float(world[1, 3]), float(world[2, 3])),
            alignment_id="" if anchor is None else anchor.alignment_id,
            station=None if anchor is None else float(anchor.s),
            founded=bool(classes & FOUNDATION_CLASSES),
            title=_title(record.name, library.record(record.ref)),
        )
    return out


def is_object(project: ProjectState, object_id: str) -> bool:
    row = project.design.get(object_id)
    return row is not None and row.kind == OBJECT_KIND and row.variant_id == project.active_variant_id()


# --- the routes laid out -----------------------------------------------------------------------------------


@dataclass(eq=False)
class CableNetwork:
    """The cables of a variant taken on the event loop: the rows, the types, the designs and the objects. Its
    paths are laid out on first use (`routes`), which a worker thread may do."""

    rows: list[tuple[DesignRow, RouteRecord]]
    cable_rows: list[tuple[DesignRow, CableRecord]]
    types: dict[str, RouteType]
    alignments: dict[str, Alignment]
    objects: dict[str, EndObject]
    structures: tuple[StructureRange, ...] = ()
    limits: Mapping[str, float | None] = field(default_factory=dict)
    heights: Heights | None = None
    _paths: dict[str, RoutePath] | None = None

    @property
    def paths(self) -> dict[str, RoutePath]:
        if self._paths is None:
            heights = self.heights
            ground = None if heights is None else (lambda e, n: heights(e, n)[0])
            self._paths = {
                row.id: lay_out(record.pieces, self.types, self.alignments, ground)
                for row, record in self.rows
            }
        return self._paths

    def named_tracks(self) -> frozenset[str]:
        """The designs the objects at the cables' ends stand on."""
        ends = {end for _row, record in self.cable_rows for end in (record.cable.from_id, record.cable.to_id)}
        return frozenset(
            item.alignment_id for item in self.objects.values() if item.alignment_id and item.id in ends
        )

    def facts(self) -> tuple[CableFact, ...]:
        """Every cable whose route is there, with its run."""
        found = []
        for row, record in self.cable_rows:
            path = self.paths.get(record.cable.route_id)
            if path is None:
                continue
            ends = [self.objects.get(record.cable.from_id), self.objects.get(record.cable.to_id)]
            at = [None if end is None else (end.position[0], end.position[1]) for end in ends]
            run = run_of(record.cable, path, at[0], at[1])
            found.append(CableFact(row.id, record.cable, run, ends[0] is not None, ends[1] is not None))
        return tuple(found)

    def view(self) -> CableView:
        """What the checks read, the routes laid out."""
        joined = {
            end for _row, record in self.cable_rows for end in (record.cable.from_id, record.cable.to_id)
        }
        founded = tuple(
            Foundation(item.id, item.name, item.position[0], item.position[1])
            for item in self.objects.values()
            if item.founded and item.id not in joined  # a cable has to reach the object it feeds
        )
        names = {row.id: record.name for row, record in self.rows}
        return CableView(self.paths, self.facts(), self.alignments, founded, self.structures, names)

    def issues(self) -> tuple[tuple[CableIssue, ...], tuple[str, ...]]:
        return check(self.view(), self.limits)


def _structure_ranges(project: ProjectState, variant_id: str | None) -> tuple[StructureRange, ...]:
    from coypu_server import structure_scene

    found = []
    for row, record in structure_scene.structures_of(project, None, variant_id):
        if not structure_scene.is_shown(record):
            continue
        try:
            both = structure_scene.placed(project, record)
        except ProtocolError:
            continue
        if both is not None and both[0].family.kind in BURIED_STRUCTURES:
            kind = both[0].family.kind
            found.append(
                StructureRange(row.id, record.name, kind, record.alignment_id, record.s_from, record.s_to)
            )
    return tuple(found)


def network_of(
    project: ProjectState,
    heights: Heights | None,
    variant_id: str | None = None,
    limits: Mapping[str, float | None] | None = None,
    also: Sequence[str] = (),
) -> CableNetwork:
    """The cables of a variant (the active one by default), ready to be laid out. A route that names a type
    the project does not hold is left out. `also` names designs to read beside those of the routes."""
    rows = routes_of(project, variant_id)
    types = {entry.record.sha256: entry.type for entry in types_of(project)}
    rows = [(row, record) for row, record in rows if all(piece.type in types for piece in record.pieces)]
    designs = {piece.alignment_id for _row, record in rows for piece in record.pieces if piece.alignment_id}
    designs |= set(also)
    if limits is not None:  # the checks read every track beside a route
        variant = project.active_variant_id() if variant_id is None else variant_id
        designs |= {
            design_id
            for design_id, entry in project.alignment_designs().items()
            if entry.variant_id == variant
        }
    alignments = {}
    for design_id in sorted(designs):
        alignment = alignment_of(project, design_id)
        if alignment is not None:
            alignments[design_id] = alignment
    return CableNetwork(
        rows=rows,
        cable_rows=cables_of(project, variant_id),
        types=types,
        alignments=alignments,
        objects=end_objects(project, variant_id),
        structures=() if limits is None else _structure_ranges(project, variant_id),
        limits=limits or {},
        heights=heights,
    )
