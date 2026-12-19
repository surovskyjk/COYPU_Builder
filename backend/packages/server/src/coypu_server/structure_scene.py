"""Structures in the session (T-195): the family library, the structure rows of the active variant, what they
do to a design's corridor, and their layouts.

**Families.** The built-in families are package data of `coypu_design.structures` (`catalogue/*.yaml`), read
once through `importlib.resources`; the project's own are the `definition` rows of kind `structure`. A
structure names its family by the SHA-256 of its text, and the project keeps that text, so a project opens
with no catalogue installed and lays out exactly what was placed.

**Layouts** are the pure `coypu_design.structures.layout`, given the design's evaluation, the bare ground
under its centreline and, for a culvert or a wall, the corridor's sections there, evaluated on the current
design.
"""

from __future__ import annotations

import functools
import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from importlib import resources

import numpy as np

from coypu_design.earthworks import section_line
from coypu_design.sections.evaluate import Clearance, CorridorDesign, CrossSection, section_at
from coypu_design.sections.schema import SectionError
from coypu_design.sections.sweep import sweep
from coypu_design.structures import earthworks as structure_earthworks
from coypu_design.structures.family import StructureError, StructureFamily, load_family, resolve
from coypu_design.structures.layout import PROFILE_STEP_M, Layout, layout
from coypu_design.structures.schema import CULVERT, KIND, WALL
from coypu_document import structure_rows
from coypu_document.definitions import DefinitionRecord, record_of
from coypu_document.design_tables import DesignRow
from coypu_document.structure_rows import STRUCTURE_KIND, StructureRecord
from coypu_kernel.geometry.alignment import Alignment
from coypu_protocol.messages import ErrorCode
from coypu_server.errors import ProtocolError
from coypu_server.placement_scene import alignment_of
from coypu_server.session import ProjectState

CATALOGUE_PACKAGE = "coypu_design.structures"
BUILTIN, PROJECT = "builtin", "project"
SCHEMA_VERSION = "1"
STATION_OUTSIDE = "structure.station_outside"
ALIGNMENT_MISSING = "structure.alignment_missing"
UNKNOWN_FAMILY = "structure.unknown_family"
UNKNOWN_STRUCTURE = "structure.unknown_structure"
MODEL_NOT_AVAILABLE = "structure.model_not_available"
NO_TRACK = "structure.no_track"

Heights = Callable[[np.ndarray, np.ndarray], tuple[np.ndarray, np.ndarray]]
"""`TerrainStack.heights_and_source` on bare ground, or None without terrain."""


def refused(code: ErrorCode, key: str, message: str, **args: str | int | float) -> ProtocolError:
    return ProtocolError(code, message, key=key, args=args)


def refusal(exc: StructureError, code: ErrorCode = ErrorCode.BAD_PARAMS) -> ProtocolError:
    return ProtocolError(code, exc.message, key=exc.key, args=exc.args_map)


@dataclass(frozen=True)
class FamilyEntry:
    record: DefinitionRecord
    family: StructureFamily
    source: str


def _entry(text: str, source: str, name: str) -> FamilyEntry:
    family = load_family(text, source=name)
    return FamilyEntry(record_of(KIND, family.name, SCHEMA_VERSION, text), family, source)


@functools.cache
def builtin_families() -> tuple[FamilyEntry, ...]:
    """The built-in families, by file name. The text is the file's bytes as UTF-8, so its SHA-256 is the same
    on every platform."""
    folder = resources.files(CATALOGUE_PACKAGE).joinpath("catalogue")
    files = sorted((item for item in folder.iterdir() if item.name.endswith(".yaml")), key=lambda i: i.name)
    return tuple(_entry(item.read_bytes().decode("utf-8"), BUILTIN, item.name) for item in files)


def project_families(project: ProjectState) -> tuple[FamilyEntry, ...]:
    """The families the project keeps that are not built in, by SHA-256."""
    builtin = {entry.record.sha256 for entry in builtin_families()}
    found = []
    for sha, record in sorted(project.definitions.items()):
        if record.kind != KIND or sha in builtin:
            continue
        try:
            found.append(_entry(record.text, PROJECT, record.name))
        except StructureError:
            continue
    return tuple(found)


def families(project: ProjectState) -> tuple[FamilyEntry, ...]:
    return (*project_families(project), *builtin_families())


def family_by_ref(project: ProjectState, ref: str) -> FamilyEntry:
    """A family by its SHA-256, the project's own copy first, else by its name. Refused with `E_NOT_FOUND`
    when none matches."""
    record = project.definitions.get(ref)
    if record is not None and record.kind == KIND:
        return _entry(record.text, PROJECT, record.name)
    listed = families(project)
    for entry in listed:
        if entry.record.sha256 == ref:
            return entry
    for entry in listed:
        if entry.family.name == ref:
            return entry
    raise refused(ErrorCode.NOT_FOUND, UNKNOWN_FAMILY, f"no structure family '{ref}'", ref=ref)


def resolved(entry: FamilyEntry, overrides: dict[str, float]) -> dict[str, float]:
    try:
        return resolve(entry.family, overrides)
    except StructureError as exc:
        raise refusal(exc) from None


# --- the rows ---------------------------------------------------------------------------------------------


def structures_of(
    project: ProjectState, alignment_id: str | None = None, variant_id: str | None = None
) -> list[tuple[DesignRow, StructureRecord]]:
    """The structures of a variant (the active one by default), by id; those on one design when given."""
    variant = project.active_variant_id() if variant_id is None else variant_id
    found = []
    for _id, row in sorted(project.design.items()):
        if row.kind != STRUCTURE_KIND or row.variant_id != variant:
            continue
        record = structure_rows.structure_of(row.data)
        if alignment_id is None or record.alignment_id == alignment_id:
            found.append((row, record))
    return found


def structure_row(project: ProjectState, structure_id: str) -> tuple[DesignRow, StructureRecord]:
    row = project.design.get(structure_id)
    if row is None or row.kind != STRUCTURE_KIND:
        raise refused(
            ErrorCode.NOT_FOUND, UNKNOWN_STRUCTURE, f"unknown structure '{structure_id}'", id=structure_id
        )
    if row.variant_id != project.active_variant_id():
        raise refused(
            ErrorCode.NOT_FOUND,
            UNKNOWN_STRUCTURE,
            f"structure '{structure_id}' belongs to another variant: activate that variant to use it",
            id=structure_id,
        )
    return row, structure_rows.structure_of(row.data)


def family_of(project: ProjectState, record: StructureRecord) -> FamilyEntry | None:
    """The family a structure was placed from; None for a model (T-192)."""
    if record.family is None:
        return None
    return family_by_ref(project, record.family)


def placed(project: ProjectState, record: StructureRecord) -> tuple[FamilyEntry, dict[str, float]] | None:
    """A family structure's family and resolved parameters; None for a model."""
    entry = family_of(project, record)
    if entry is None:
        return None
    return entry, resolved(entry, record.parameter_map())


def is_shown(record: StructureRecord) -> bool:
    """A structure whose range left its track, or whose track is gone, is kept but not laid out."""
    return STATION_OUTSIDE not in record.flags and ALIGNMENT_MISSING not in record.flags


def clearances_of(
    project: ProjectState, design_id: str, variant_id: str | None = None
) -> tuple[Clearance, ...]:
    """What the structures on a design do to its corridor sweep (contract 3), in station order: those of
    `variant_id` (the active variant by default; a design's own variant, T-218 B contract 10)."""
    found: list[Clearance] = []
    for _row, record in structures_of(project, design_id, variant_id):
        if not is_shown(record):
            continue
        both = placed(project, record)
        if both is None:
            continue
        entry, params = both
        found.extend(structure_earthworks.clearances(entry.family, params, record.s_from, record.s_to))
    return tuple(sorted(found, key=lambda c: (c.station_from, c.station_to, c.effect, c.side)))


def inputs_of(project: ProjectState, design_id: str, variant_id: str | None = None) -> tuple:
    """What the structures on a design add to its corridor's inputs: each one's row, so a placement, a change
    or a deletion makes a built corridor stale, and an undo makes it current again. The structures are those
    of `variant_id` (the active variant by default)."""
    return tuple((row.id, row.data) for row, _record in structures_of(project, design_id, variant_id))


# --- layouts ----------------------------------------------------------------------------------------------


def centreline_ground(alignment: Alignment, heights: Heights | None) -> Callable[[np.ndarray], np.ndarray]:
    """The bare ground under the centreline at stations: NaN everywhere without terrain."""

    def ground(stations: np.ndarray) -> np.ndarray:
        s = np.asarray(stations, dtype=np.float64)
        if heights is None:
            return np.full(len(s), np.nan)
        e, n, _ae, _an, _rail = section_line(alignment, s)
        h, _source = heights(e, n)
        return np.asarray(h, dtype=np.float64)

    return ground


def corridor_sections(
    design: CorridorDesign | None, family: StructureFamily, s_from: float, s_to: float
) -> tuple[tuple[float, float] | None, Sequence[CrossSection]]:
    """The corridor's toes at a culvert's middle, or its sections over a wall, evaluated now on `design` (the
    corridor with the structure's own clearance); nothing for another kind or without sections."""
    if design is None or family.kind not in (CULVERT, WALL):
        return None, ()
    try:
        if family.kind == CULVERT:
            section = section_at(design, 0.5 * (s_from + s_to))
            left, right = section.daylight_offset
            if not (math.isfinite(left) and math.isfinite(right)):
                return None, ()
            return (float(left), float(right)), ()
        grid = np.unique(
            np.concatenate([np.arange(s_from, s_to, PROFILE_STEP_M, dtype=np.float64), [s_from, s_to]])
        )
        return None, sweep(design, stations=grid).sections
    except SectionError:
        return None, ()


def layout_for(
    family: StructureFamily,
    params: dict[str, float],
    alignment: Alignment,
    heights: Heights | None,
    s_from: float,
    s_to: float,
    corridor: CorridorDesign | None,
) -> Layout:
    """The layout of a structure (raises `StructureError`). `corridor` is the design's corridor without this
    structure; the structure's own clearance is added to it for a wall."""
    own = structure_earthworks.clearances(family, params, s_from, s_to)
    if corridor is not None:
        kept = tuple(c for c in corridor.structures if c not in own)
        corridor = replace(corridor, structures=(*kept, *own))
    toes, sections = corridor_sections(corridor, family, s_from, s_to)
    return layout(
        family,
        params,
        alignment,
        centreline_ground(alignment, heights),
        s_from,
        s_to,
        toes=toes,
        sections=sections,
    )


def track_of(project: ProjectState, alignment_id: str) -> Alignment:
    """The alignment of a design of the active variant, refused when there is none."""
    entry = project.design_entry(alignment_id)
    if entry is None or entry.variant_id != project.active_variant_id():
        raise refused(
            ErrorCode.NOT_FOUND,
            NO_TRACK,
            f"no design '{alignment_id}' in the active variant",
            alignment_id=alignment_id,
        )
    alignment = alignment_of(project, alignment_id)
    if alignment is None:
        raise refused(ErrorCode.BAD_PARAMS, NO_TRACK, "the design cannot be built", alignment_id=alignment_id)
    return alignment
