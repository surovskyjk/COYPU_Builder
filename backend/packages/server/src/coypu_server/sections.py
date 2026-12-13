"""Sections and corridors in the session (T-179 Part B, ADR 0018): the section catalogue, `section.assign`,
and what `corridor.*` builds and serves.

**Catalogue.** The built-in sections are package data of `coypu_design.sections`, read through
`importlib.resources`; the user's own are the `*.yaml` files of the per-user `sections` folder
(`coypu_protocol.paths.config_dir`); the project's own are the `definition` rows of kind `section` that are
neither. A section is named by the SHA-256 of its text, so a region keeps the exact text it was swept with,
whatever happens to the file it came from.

**Assignment.** `section.assign` replaces a design's regions. The design row's `data` holds them
(`design_codec.RegionRecord`), and each section's text goes into the `definition` table the first time a
design uses it. Both are row groups of the command (`ENTITY` and `DEFINITION`), so an undo takes both back.

**Corridors.** A built corridor is a result, not document state: it is kept by design id with the inputs it
was built from (`inputs_of`). A read compares them with the current inputs, and reports the corridor
`stale` when the design, its regions, a target or the terrain changed (ADR 0013 §5). A build after a design
edit reuses the sections whose frames did not change: the changed spans the edits reported since the last
build (`commands.SpanChange`) say where the old stations moved, and the sweep checks every reused section's
frames (`sweep.Rebuild`).
"""

from __future__ import annotations

import functools
from collections.abc import Iterable
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path
from typing import Any

import msgspec
import numpy as np

from coypu_design.earthworks import FLAG_NO_GROUND
from coypu_design.sections.evaluate import CorridorDesign, CrossSection, Heights, SectionRegion, check_regions
from coypu_design.sections.schema import LOAD_ERRORS, SCHEMA_FILE, Section, SectionError, SectionLoader
from coypu_design.sections.sweep import Corridor
from coypu_design.sections.volumes import Volumes
from coypu_document.coypub import MAX_DEFINITION_BYTES, SECTION_DEFINITION_KIND
from coypu_document.definitions import YAML_MEDIA_TYPE, DefinitionRecord
from coypu_document.design_codec import RegionRecord
from coypu_document.recorder import DEFINITION, ENTITY
from coypu_kernel.geometry.alignment import Alignment
from coypu_protocol import messages as wire
from coypu_protocol import paths
from coypu_protocol.messages import ErrorCode
from coypu_server.commands import CommandOutcome, SpanChange, command
from coypu_server.design_cache import evaluation_of
from coypu_server.design_commands import active_entry, entry_of, store_entry
from coypu_server.errors import ProtocolError
from coypu_server.session import DesignEntry, ProjectState, Session
from coypu_server.structure_scene import clearances_of
from coypu_server.structure_scene import inputs_of as structure_inputs

CATALOGUE_PACKAGE = "coypu_design.sections"
CATALOGUE_FOLDER = "catalogue"
USER_FOLDER = "sections"
MAX_USER_SECTIONS = 256
SECTION_KIND = SECTION_DEFINITION_KIND
BUILTIN, USER, PROJECT = "builtin", "user", "project"


@functools.cache
def loader() -> SectionLoader:
    schema = resources.files(CATALOGUE_PACKAGE).joinpath(SCHEMA_FILE).read_bytes().decode("utf-8")
    return SectionLoader(schema)


@dataclass(frozen=True)
class Listed:
    """One file of the catalogue: its text and the section it loads to, or why it does not load."""

    name: str
    source: str
    text: str | None
    section: Section | None
    error: str | None


def _load(name: str, source: str, text: str) -> Listed:
    try:
        section = loader().load(text, source=name)
    except LOAD_ERRORS as exc:
        return Listed(name, source, text, None, str(exc))
    return Listed(name, source, text, section, None)


@functools.cache
def builtin_sections() -> tuple[Listed, ...]:
    """The built-in sections, by file name. The text is the file's bytes as UTF-8, so its SHA-256 is the same
    on every platform."""
    folder = resources.files(CATALOGUE_PACKAGE).joinpath(CATALOGUE_FOLDER)
    files = sorted((item for item in folder.iterdir() if item.name.endswith(".yaml")), key=lambda i: i.name)
    return tuple(_load(item.name, BUILTIN, item.read_bytes().decode("utf-8")) for item in files)


def user_folder() -> Path:
    return paths.config_dir() / USER_FOLDER


def user_sections() -> tuple[Listed, ...]:
    """The user's own sections: the first `MAX_USER_SECTIONS` `*.yaml` files of the per-user folder, by name.
    A file over the loader's size cap is listed with its error and not read."""
    folder = user_folder()
    if not folder.is_dir():
        return ()
    listed: list[Listed] = []
    for path in sorted(folder.glob("*.yaml"))[:MAX_USER_SECTIONS]:
        try:
            if path.stat().st_size > MAX_DEFINITION_BYTES:
                listed.append(Listed(path.name, USER, None, None, f"{path.name}:1:1: the file is over 1 MiB"))
                continue
            text = path.read_bytes().decode("utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            listed.append(Listed(path.name, USER, None, None, f"{path.name}:1:1: {exc}"))
            continue
        listed.append(_load(path.name, USER, text))
    return tuple(listed)


def _info(listed: Listed) -> wire.SectionInfo:
    section = listed.section
    if section is None:
        return wire.SectionInfo(name=listed.name, source=listed.source, section_ref=None, error=listed.error)
    return wire.SectionInfo(
        name=section.name,
        source=listed.source,
        section_ref=section.sha256,
        title=section.title,
        mode=section.mode,
        roles=tuple(sorted(section.roles)),
        parameters=tuple(name for name, _expr in section.parameters),
    )


def project_sections(project: ProjectState, known: Iterable[str]) -> tuple[Listed, ...]:
    held = set(known)
    return tuple(
        _load(record.name, PROJECT, record.text)
        for sha, record in sorted(project.definitions.items())
        if record.kind == SECTION_KIND and sha not in held
    )


def catalogue(project: ProjectState) -> tuple[Listed, ...]:
    listed = (*builtin_sections(), *user_sections())
    known = (item.section.sha256 for item in listed if item.section is not None)
    return (*listed, *project_sections(project, known))


def section_list(project: ProjectState) -> dict[str, Any]:
    infos = tuple(_info(item) for item in catalogue(project))
    return msgspec.to_builtins(wire.SectionListResult(sections=infos))


def section_by_ref(project: ProjectState, sha256: str) -> Section:
    """The section with this SHA-256: the project's own copy first, else the catalogue's. Refused with
    `E_NOT_FOUND` when neither holds it."""
    record = project.definitions.get(sha256)
    if record is not None:
        listed = _load(record.name, PROJECT, record.text)
        if listed.section is None:
            raise ProtocolError(ErrorCode.INTERNAL, f"the project's section '{record.name}': {listed.error}")
        return listed.section
    for item in (*builtin_sections(), *user_sections()):
        if item.section is not None and item.section.sha256 == sha256:
            return item.section
    raise ProtocolError(ErrorCode.NOT_FOUND, f"no section has the SHA-256 '{sha256}': list them first")


def alignment_by_id(project: ProjectState, alignment_id: str) -> Alignment | None:
    """An imported alignment, or the evaluation of a design of the active variant; None for any other id."""
    entry = project.alignments.get(alignment_id)
    if entry is not None:
        return entry.alignment
    design = active_entry(project, alignment_id)
    if design is None:
        return None
    return evaluation_of(project.evaluations, alignment_id, design.design).alignment


def _targets(project: ProjectState, regions: Iterable[SectionRegion]) -> dict[str, Alignment]:
    ids = sorted({alignment_id for region in regions for _role, alignment_id in region.bindings})
    found = {alignment_id: alignment_by_id(project, alignment_id) for alignment_id in ids}
    return {alignment_id: alignment for alignment_id, alignment in found.items() if alignment is not None}


def design_alignment(project: ProjectState, entry: DesignEntry) -> Alignment:
    return evaluation_of(project.evaluations, entry.row.id, entry.design).alignment


def corridor_design(
    project: ProjectState, entry: DesignEntry, heights: Heights | None = None
) -> CorridorDesign:
    """The design's corridor as the domain sweeps it: its alignment, its regions with their sections from the
    project's `definition` rows, the alignments the regions bind, and the ground. Refused with the sentence
    when the design has no regions or a region cannot be swept."""
    if not entry.section_regions:
        raise ProtocolError(
            ErrorCode.BAD_PARAMS, f"design '{entry.row.id}' has no sections: assign them with section.assign"
        )
    regions = tuple(
        SectionRegion(
            record.station_from,
            record.station_to,
            section_by_ref(project, record.section),
            record.bindings,
            record.overrides,
            record.transition_m,
        )
        for record in entry.section_regions
    )
    design = CorridorDesign(
        design_alignment(project, entry),
        regions,
        targets=_targets(project, regions),
        heights=heights,
        chainage_breaks=entry.design.chainage_breaks,
        pivot=entry.design.pivot,
        structures=clearances_of(project, entry.row.id),
    )
    try:
        check_regions(design)
    except SectionError as exc:
        raise ProtocolError(ErrorCode.BAD_PARAMS, str(exc)) from None
    return design


# --- section.assign ----------------------------------------------------------------------------------------


def _region_dto(record: RegionRecord) -> wire.SectionRegionDTO:
    return wire.SectionRegionDTO(
        station_from=record.station_from,
        station_to=record.station_to,
        section_ref=record.section,
        bindings=dict(record.bindings),
        parameter_overrides=dict(record.overrides),
        transition_m=record.transition_m,
    )


def _record(dto: wire.SectionRegionDTO) -> RegionRecord:
    return RegionRecord(
        float(dto.station_from),
        float(dto.station_to),
        dto.section_ref,
        tuple(sorted(dto.bindings.items())),
        tuple(sorted(dto.parameter_overrides.items())),
        float(dto.transition_m),
    )


def _assign_label(req: wire.SectionAssignParams) -> str:
    return "Clear the sections" if not req.regions else "Assign sections"


@command("section.assign", wire.SectionAssignParams, _assign_label)
def _section_assign(session: Session, project: ProjectState, req: wire.SectionAssignParams) -> CommandOutcome:
    """Replace a design's regions (contract 2). Every region is checked as the sweep would check it before
    anything changes; a refusal changes nothing. Each section the regions use that the project does not hold
    yet is added to the `definition` table in the same command."""
    entry = entry_of(project, req.design_id)
    records = tuple(_record(dto) for dto in req.regions)
    sections = {record.section: section_by_ref(project, record.section) for record in records}
    regions = tuple(
        SectionRegion(
            r.station_from, r.station_to, sections[r.section], r.bindings, r.overrides, r.transition_m
        )
        for r in records
    )
    if regions:
        design = CorridorDesign(
            design_alignment(project, entry),
            regions,
            targets=_targets(project, regions),
            pivot=entry.design.pivot,
        )
        try:
            check_regions(design)
        except SectionError as exc:
            raise ProtocolError(ErrorCode.BAD_PARAMS, str(exc)) from None
    reply = wire.SectionAssignResult(
        design_id=req.design_id, revision=project.revision, regions=tuple(_region_dto(r) for r in records)
    )
    if records == entry.section_regions:
        return msgspec.to_builtins(reply), frozenset()
    store_entry(project, entry, entry.design, entry.status, regions=records)  # keeps T-187's records
    keys: set[tuple[str, str]] = {(ENTITY, req.design_id)}
    for sha, section in sections.items():
        if sha not in project.definitions:
            project.definitions[sha] = DefinitionRecord(
                sha, SECTION_KIND, section.name, None, YAML_MEDIA_TYPE, section.text
            )
            keys.add((DEFINITION, sha))
    return msgspec.to_builtins(reply), frozenset(keys)


# --- built corridors ---------------------------------------------------------------------------------------


@dataclass
class CorridorBuild:
    """A built corridor and what it was built from. `inputs` is compared with `inputs_of` to mark it stale;
    `spans` are the changed spans of the design edits since it was built, for the next build's reuse."""

    corridor: Corridor
    inputs: tuple
    terrain_revision: int
    request: tuple[float | None, float | None, float]
    spans: list[SpanChange] = field(default_factory=list)


def inputs_of(project: ProjectState, entry: DesignEntry, terrain_revision: int) -> tuple:
    """What a corridor depends on: the design's content key, its regions, each bound alignment (a design by
    its content key, an imported alignment by its object, which an import replaces), the terrain, and the
    structures on the design (T-195)."""
    bound: list[tuple[str, object]] = []
    for alignment_id in sorted({a for record in entry.section_regions for _role, a in record.bindings}):
        design = active_entry(project, alignment_id)
        imported = project.alignments.get(alignment_id)
        if design is not None:
            bound.append((alignment_id, design.key))
        elif imported is not None:
            bound.append((alignment_id, id(imported.alignment)))
        else:
            bound.append((alignment_id, None))
    structures = structure_inputs(project, entry.row.id)
    return (entry.key, entry.section_regions, tuple(bound), terrain_revision, structures)


def built(project: ProjectState, design_id: str) -> CorridorBuild:
    found = project.corridors.get(design_id)
    if found is None:
        raise ProtocolError(
            ErrorCode.NOT_FOUND,
            f"no corridor is built for design '{design_id}': build it with corridor.build",
        )
    return found


def is_stale(project: ProjectState, entry: DesignEntry, build: CorridorBuild) -> bool:
    return inputs_of(project, entry, project.terrain_cache().revision) != build.inputs


def volumes_dto(volumes: Volumes) -> wire.CorridorVolumesDTO:
    return wire.CorridorVolumesDTO(
        cut_m3=volumes.cut_m3,
        fill_m3=volumes.fill_m3,
        topsoil_m3=volumes.topsoil_m3,
        regions=tuple(
            wire.RegionVolumesDTO(
                region=r.region,
                station_from=r.station_from,
                station_to=r.station_to,
                cut_m3=r.cut_m3,
                fill_m3=r.fill_m3,
                topsoil_m3=r.topsoil_m3,
            )
            for r in volumes.regions
        ),
        no_ground_spans=tuple((float(a), float(b)) for a, b in volumes.no_ground_spans),
        structure_spans=tuple((float(a), float(b)) for a, b in volumes.structure_spans),
    )


def _finite(value: float) -> float | None:
    return float(value) if np.isfinite(value) else None


def section_dto(
    design_id: str, design: CorridorDesign, section: CrossSection, terrain_revision: int
) -> wire.CorridorSectionResult:
    left, right = section.daylight_offset
    left_h, right_h = section.daylight_height
    return wire.CorridorSectionResult(
        design_id=design_id,
        station=section.station,
        region=section.region,
        section_ref=design.regions[section.region].section.sha256,
        transition=section.transition,
        roll=section.roll,
        offset=tuple(float(v) for v in section.offset),
        height=tuple(float(v) for v in section.height),
        code=section.code,
        key=section.key,
        plane=section.plane,
        links=tuple((int(a), int(b)) for a, b in np.asarray(section.links).reshape(-1, 2)),
        link_code=section.link_code,
        daylight_offset=(_finite(left), _finite(right)),
        daylight_height=(_finite(left_h), _finite(right_h)),
        daylight_kind=section.daylight_kind,
        ground_offset=tuple(float(v) for v in section.ground_offset),
        ground_height=tuple(_finite(v) for v in section.ground_height),
        ground_h=_finite(section.ground_h),
        cut_area=section.cut_area,
        fill_area=section.fill_area,
        topsoil_area=section.topsoil_area,
        flags=int(section.flags),
        targets=tuple(
            wire.SectionTargetDTO(role=role, station=station, offset=offset, height=height)
            for role, station, offset, height in section.targets
        ),
        parameters={name: float(value) for name, value in section.parameters.items()},
        terrain_revision=terrain_revision,
    )


def profile_areas(corridor: Corridor) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """The corridor's stations, cut and fill areas and no-ground marks, for `alignment.ground_profile`."""
    sections = corridor.sections
    cut = np.array([s.cut_area for s in sections], dtype=np.float64)
    fill = np.array([s.fill_area for s in sections], dtype=np.float64)
    missing = np.array([bool(s.flags & FLAG_NO_GROUND) for s in sections], dtype=bool)
    return corridor.stations, cut, fill, missing


def current(project: ProjectState, design_id: str) -> CorridorBuild | None:
    """The built corridor of a design with sections when it is current, for the ground profile's corridor
    basis (contract 7); None otherwise."""
    entry = active_entry(project, design_id)
    if entry is None or not entry.section_regions:
        return None
    build = project.corridors.get(design_id)
    if build is None or is_stale(project, entry, build):
        return None
    return build
