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

**Editing (T-180).** `section.update_parameters`, `section.replace_text` and `section.duplicate` change a
section the project holds: its new text goes into the `definition` table under its new SHA-256, every region
that named the old one names the new one, in every variant, and the old text leaves the table when nothing
names it any more. A built-in section, or one the project does not hold, is edited only as a copy. A
refusal of the text is a `DefinitionError` with its line and column; it changes nothing.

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
from dataclasses import dataclass, field, replace
from importlib import resources
from pathlib import Path
from typing import Any, Final

import msgspec
import numpy as np

from coypu_design.earthworks import FLAG_NO_GROUND, FLAG_OPEN_SIDE, FLAG_PARTIAL
from coypu_design.quantities.records import (
    REASON_CORRIDOR_MISSING,
    REASON_CORRIDOR_STALE,
    REASON_NO_TERRAIN,
)
from coypu_design.sections import edit as section_edit
from coypu_design.sections.drivers import link_parameters
from coypu_design.sections.evaluate import (
    FLAG_POINT_TARGET_MISSING,
    STACK,
    CorridorDesign,
    CrossSection,
    Heights,
    SectionRegion,
    TargetLine,
    check_regions,
)
from coypu_design.sections.profiles import normalised
from coypu_design.sections.schema import LOAD_ERRORS, SCHEMA_FILE, Section, SectionError, SectionLoader
from coypu_design.sections.second_track import (
    MISSING,
    SPACING,
    SecondTrackFact,
    assigned_facts,
    facts_of,
)
from coypu_design.sections.sweep import Corridor, swept_areas
from coypu_design.sections.targets import AlignmentLine, PolylineLine, corridor_heights
from coypu_design.sections.volumes import Volumes, ZoneVolume, binned_volumes
from coypu_document.coypub import MAX_DEFINITION_BYTES, SECTION_DEFINITION_KIND
from coypu_document.definitions import YAML_MEDIA_TYPE, DefinitionRecord
from coypu_document.design_codec import RegionRecord
from coypu_document.recorder import DEFINITION, ENTITY
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.messages import MessageError, keyed, render
from coypu_kernel.terrain_surface import TerrainStack
from coypu_model.basemap import BaseMapPolyline
from coypu_model.context import ContextFeature, GeometryType
from coypu_model.sources import SourceKind
from coypu_params import DefinitionError
from coypu_protocol import messages as wire
from coypu_protocol import paths
from coypu_protocol.messages import ErrorCode
from coypu_server.commands import CommandOutcome, SpanChange, command
from coypu_server.design_cache import evaluation_of
from coypu_server.design_commands import active_entry, entry_of, store_entry
from coypu_server.errors import ProtocolError
from coypu_server.message_keys import MESSAGES, refusal
from coypu_server.section_areas import curve_radius, section_areas
from coypu_server.session import DesignEntry, ProjectState, Session
from coypu_server.sources_wire import sources_dto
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
        listed.append(_user_section(path.name, text))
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
        point_targets=tuple(sorted(section.point_targets)),
        level_targets=tuple(sorted(section.level_targets)),
        sources=sources_dto(section.sources),
    )


@functools.lru_cache(maxsize=2 * MAX_USER_SECTIONS)
def _user_section(name: str, text: str) -> Listed:
    """A section of the user's folder, parsed once for each name and text (T-297)."""
    return _load(name, USER, text)


def project_sections(project: ProjectState, known: Iterable[str]) -> tuple[Listed, ...]:
    held = set(known)
    return tuple(
        project.section_parses.parsed(record.text, functools.partial(_load, record.name, PROJECT))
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
    """The section with this SHA-256: the project's own copy first, parsed once per text (T-254), else the
    catalogue's. Refused with `E_NOT_FOUND` when neither holds it."""
    record = project.definitions.get(sha256)
    if record is not None:
        listed = project.section_parses.parsed(record.text, functools.partial(_load, record.name, PROJECT))
        if listed.section is None:
            raise ProtocolError(ErrorCode.INTERNAL, f"the project's section '{record.name}': {listed.error}")
        return listed.section
    for item in (*builtin_sections(), *user_sections()):
        if item.section is not None and item.section.sha256 == sha256:
            return item.section
    raise ProtocolError(ErrorCode.NOT_FOUND, f"no section has the SHA-256 '{sha256}': list them first")


def entry_in(project: ProjectState, design_id: str, variant_id: str | None = None) -> DesignEntry | None:
    """The alignment design with this id when it belongs to `variant_id` (the active variant by default), else
    None (T-218 B contract 10: a corridor reads its own variant's designs)."""
    if variant_id is None:
        return active_entry(project, design_id)
    entry = project.design_entry(design_id)
    return entry if entry is not None and entry.variant_id == variant_id else None


def alignment_by_id(
    project: ProjectState, alignment_id: str, variant_id: str | None = None
) -> Alignment | None:
    """An imported alignment, or the evaluation of a design of `variant_id` (the active variant by default);
    None for any other id."""
    entry = project.alignments.get(alignment_id)
    if entry is not None:
        return entry.alignment
    design = entry_in(project, alignment_id, variant_id)
    if design is None:
        return None
    return evaluation_of(project.evaluations, alignment_id, design.design).alignment


def _targets(
    project: ProjectState, regions: Iterable[SectionRegion], variant_id: str | None = None
) -> dict[str, Alignment]:
    ids = sorted({alignment_id for region in regions for _role, alignment_id in region.bindings})
    found = {alignment_id: alignment_by_id(project, alignment_id, variant_id) for alignment_id in ids}
    return {alignment_id: alignment for alignment_id, alignment in found.items() if alignment is not None}


def design_alignment(project: ProjectState, entry: DesignEntry) -> Alignment:
    return evaluation_of(project.evaluations, entry.row.id, entry.design).alignment


def _region(project: ProjectState, record: RegionRecord, section: Section | None = None) -> SectionRegion:
    return SectionRegion(
        record.station_from,
        record.station_to,
        section if section is not None else section_by_ref(project, record.section),
        record.bindings,
        record.overrides,
        record.transition_m,
        record.daylight_surface,
        record.profiles,
    )


def line_keys_of(regions: Iterable[SectionRegion]) -> list[str]:
    """The keys of the lines the regions' points aim at (T-260), sorted."""
    return sorted({region.line_key(name) for region in regions for name in region.section.point_targets})


def source_lines(entry: Any) -> tuple[tuple[np.ndarray, ...], bool]:
    """The lines of a source (T-260), each (n, 3) E, N, H, and whether their heights are the file's own: a
    base map's polylines (H NaN unless its height mode is `file`), a GIS source's line features (H NaN)."""
    payloads = list(entry.payloads.values())
    if entry.dataset.kind == SourceKind.BASEMAP:
        from coypu_server.basemap import FILE_HEIGHT_MODE, resolve_height_mode

        levelled = resolve_height_mode(entry.dataset.settings, payloads) == FILE_HEIGHT_MODE
        lines = []
        for payload in payloads:
            if isinstance(payload, BaseMapPolyline):
                points = payload.points.copy()
                if not levelled:
                    points[:, 2] = np.nan
                lines.append(points)
        return tuple(lines), levelled and bool(lines)
    lines = []
    for payload in payloads:
        if isinstance(payload, ContextFeature) and payload.geometry is GeometryType.LINE:
            starts = [*payload.parts.tolist(), len(payload.coords)]
            for a, b in zip(starts[:-1], starts[1:], strict=True):
                if b - a >= 2:
                    xy = payload.coords[a:b]
                    lines.append(np.column_stack([xy, np.full(len(xy), np.nan)]))
    return tuple(lines), False


def target_lines(
    project: ProjectState, regions: Iterable[SectionRegion], variant_id: str | None = None
) -> dict[str, TargetLine]:
    """The lines the regions' points aim at (T-260), by key: an alignment of the variant, or a source with
    lines. A key that names neither is left out: its points keep their own offsets."""
    found: dict[str, TargetLine] = {}
    for key in line_keys_of(regions):
        alignment = alignment_by_id(project, key, variant_id)
        if alignment is not None:
            found[key] = AlignmentLine(alignment)
            continue
        source = project.sources.get(key)
        if source is not None and source.available:
            lines, _levelled = source_lines(source)
            if lines:
                found[key] = PolylineLine(lines)
    return found


def daylight_surfaces(
    project: ProjectState, regions: Iterable[SectionRegion], stack: TerrainStack | None
) -> dict[str, Heights]:
    """The heights of each surface but the stack the regions' daylights run to (T-260, contract 1): a terrain
    source alone, or another design's built corridor's finished surface. A surface with no data is left out,
    so its regions find no ground."""
    found: dict[str, Heights] = {}
    for surface in sorted({region.daylight_surface for region in regions} - {STACK}):
        if surface in project.sources:
            only = getattr(stack, "only", None)
            single = only(surface) if only is not None else None
            if single is not None:
                found[surface] = lambda e, n, single=single: single.heights_and_source(e, n)
            continue
        build = project.corridors.get(surface)
        other = project.design_entry(surface)
        if build is not None and other is not None:
            found[surface] = corridor_heights(build.corridor.sections, design_alignment(project, other))
    return found


def surface_name(project: ProjectState, surface: str) -> str:
    """The name a daylight surface is shown by: a source's name, a design's, or the id."""
    if surface in project.sources:
        return project.sources[surface].dataset.name
    entry = project.design_entry(surface)
    return entry.design.name if entry is not None else surface


def check_surface(project: ProjectState, design_id: str, surface: str) -> None:
    """Refuses a daylight surface that is not the stack, a terrain source or another design (T-260), with
    `section.daylight_surface`."""
    if surface == STACK:
        return
    source = project.sources.get(surface)
    if source is not None and source.dataset.kind == SourceKind.TERRAIN:
        return
    if surface != design_id and project.design_entry(surface) is not None:
        return
    raise ProtocolError(
        ErrorCode.BAD_PARAMS,
        render(MESSAGES, "section.daylight_surface", {"surface": surface}),
        key="section.daylight_surface",
        args={"surface": surface},
    )


def corridor_design(
    project: ProjectState,
    entry: DesignEntry,
    heights: Heights | None = None,
    stack: TerrainStack | None = None,
) -> CorridorDesign:
    """The design's corridor as the domain sweeps it: its alignment, its regions with their sections from the
    project's `definition` rows, the alignments the regions bind, and the ground. The bound alignments and the
    structures' clearances are those of the design's own variant, so a sheet of another variant reads its own
    (T-218 B contract 10). The lines its points aim at and the surfaces its daylights run to come with it
    (T-260); a terrain source alone is read from `stack`, the terrain cache's stack by default. Refused with
    the sentence when the design has no regions or a region cannot be swept."""
    if not entry.section_regions:
        name = entry.design.name
        raise refusal(ErrorCode.BAD_PARAMS, keyed(MESSAGES, "corridor.no_sections", name=name))
    regions = tuple(_region(project, record) for record in entry.section_regions)
    if stack is None:
        stack = project.terrain.stack
    design = CorridorDesign(
        design_alignment(project, entry),
        regions,
        targets=_targets(project, regions, entry.variant_id),
        heights=heights,
        chainage_breaks=entry.design.chainage_breaks,
        pivot=entry.design.pivot,
        structures=clearances_of(project, entry.row.id, entry.variant_id),
        lines=target_lines(project, regions, entry.variant_id),
        surfaces=daylight_surfaces(project, regions, stack) if heights is not None else {},
    )
    try:
        check_regions(design)
    except SectionError as exc:
        raise _refusal(exc) from None
    return design


# --- section.assign ----------------------------------------------------------------------------------------


def region_dto(record: RegionRecord) -> wire.SectionRegionDTO:
    return wire.SectionRegionDTO(
        station_from=record.station_from,
        station_to=record.station_to,
        section_ref=record.section,
        bindings=dict(record.bindings),
        parameter_overrides=dict(record.overrides),
        transition_m=record.transition_m,
        daylight_surface=record.daylight_surface,
        parameter_profiles={
            name: tuple(wire.ProfilePointDTO(station, value) for station, value in points)
            for name, points in record.profiles
        },
    )


def _record(dto: wire.SectionRegionDTO) -> RegionRecord:
    return RegionRecord(
        float(dto.station_from),
        float(dto.station_to),
        dto.section_ref,
        tuple(sorted(dto.bindings.items())),
        tuple(sorted(dto.parameter_overrides.items())),
        float(dto.transition_m),
        dto.daylight_surface,
        normalised(
            {n: [(p.station, p.value) for p in points] for n, points in dto.parameter_profiles.items()}
        ),
    )


def _refusal(exc: SectionError) -> ProtocolError:
    """The refusal of regions that cannot be swept, with its key where the sentence has one."""
    args = getattr(exc, "message_args", {})
    return ProtocolError(ErrorCode.BAD_PARAMS, str(exc), key=getattr(exc, "key", ""), args=args)


def _assign_label(req: wire.SectionAssignParams) -> str:
    return "Clear the sections" if not req.regions else "Assign sections"


@command("section.assign", wire.SectionAssignParams, _assign_label)
def _section_assign(session: Session, project: ProjectState, req: wire.SectionAssignParams) -> CommandOutcome:
    """Replace a design's regions (contract 2). Every region is checked as the sweep would check it before
    anything changes; a refusal changes nothing. Each section the regions use that the project does not hold
    yet is added to the `definition` table in the same command."""
    entry = entry_of(project, req.design_id)
    records = tuple(_record(dto) for dto in req.regions)
    for record in records:
        check_surface(project, req.design_id, record.daylight_surface)
    sections = {record.section: section_by_ref(project, record.section) for record in records}
    regions = tuple(_region(project, r, sections[r.section]) for r in records)
    notes: tuple[wire.CorridorNoteDTO, ...] = ()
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
            raise _refusal(exc) from None
        notes = second_track_notes(assigned_facts(design))
    reply = wire.SectionAssignResult(
        design_id=req.design_id,
        revision=project.revision,
        regions=tuple(region_dto(r) for r in records),
        notes=notes,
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


# --- section.get_text and the edits (T-180) -----------------------------------------------------------------

REFUSED_KEY = "section.refused"
READ_ONLY_KEY = "section.read_only"


@functools.cache
def _builtin_refs() -> frozenset[str]:
    return frozenset(item.section.sha256 for item in builtin_sections() if item.section is not None)


def _source_of(project: ProjectState, sha256: str) -> str:
    if sha256 in _builtin_refs():
        return BUILTIN
    if sha256 not in project.definitions and any(
        item.section is not None and item.section.sha256 == sha256 for item in user_sections()
    ):
        return USER
    if sha256 in project.definitions:
        return PROJECT
    return USER


def is_read_only(project: ProjectState, sha256: str) -> bool:
    """A built-in section, or one the project does not hold, is edited only as a copy."""
    return sha256 in _builtin_refs() or sha256 not in project.definitions


def get_text(project: ProjectState, sha256: str) -> dict[str, Any]:
    section = section_by_ref(project, sha256)
    rows = section_edit.parameter_rows(section)
    reply = wire.SectionGetTextResult(
        section_ref=sha256,
        name=section.name,
        title=section.title,
        mode=section.mode,
        source=_source_of(project, sha256),
        read_only=is_read_only(project, sha256),
        text=section.text,
        parameters=tuple(wire.SectionParameterDTO(r.name, r.expression, r.value, r.unit) for r in rows),
    )
    return msgspec.to_builtins(reply)


def refused(exc: DefinitionError) -> ProtocolError:
    """A refused text as the client shows it: the sentence with the line and the column it names."""
    return ProtocolError(
        ErrorCode.BAD_PARAMS,
        str(exc),
        key=REFUSED_KEY,
        args={"line": exc.line, "column": exc.column, "sentence": exc.message},
    )


def _editable(project: ProjectState, sha256: str) -> DefinitionRecord:
    if sha256 in _builtin_refs():
        raise ProtocolError(
            ErrorCode.BAD_PARAMS,
            "a built-in section is read-only: duplicate it to edit it",
            key=READ_ONLY_KEY,
        )
    record = project.definitions.get(sha256)
    if record is None or record.kind != SECTION_KIND:
        section_by_ref(project, sha256)  # unknown everywhere: E_NOT_FOUND
        raise ProtocolError(
            ErrorCode.BAD_PARAMS,
            "the project does not hold this section: duplicate it to edit it",
            key=READ_ONLY_KEY,
        )
    return record


def _named(project: ProjectState, sha256: str) -> bool:
    return any(
        record.section == sha256
        for entry in project.alignment_designs().values()
        for record in entry.section_regions
    )


def _repoint(
    project: ProjectState, old: str, new: Section, design_ids: Iterable[str] | None = None
) -> tuple[list[str], set[tuple[str, str]]]:
    """Every region that names `old` names `new` instead, in the designs `design_ids` (every design of every
    variant when None). The regions of a design of the active variant are checked as `section.assign`
    checks them first; a refusal changes nothing."""
    entries = project.alignment_designs()
    wanted = set(entries) if design_ids is None else set(design_ids)
    changed: list[tuple[str, DesignEntry, tuple[RegionRecord, ...]]] = []
    for design_id in sorted(wanted & set(entries)):
        entry = entries[design_id]
        if not any(record.section == old for record in entry.section_regions):
            continue
        records = tuple(
            replace(record, section=new.sha256) if record.section == old else record
            for record in entry.section_regions
        )
        if active_entry(project, design_id) is not None:
            sections = {
                r.section: new if r.section == new.sha256 else section_by_ref(project, r.section)
                for r in records
            }
            regions = tuple(_region(project, r, sections[r.section]) for r in records)
            design = CorridorDesign(
                design_alignment(project, entry),
                regions,
                targets=_targets(project, regions),
                pivot=entry.design.pivot,
            )
            try:
                check_regions(design)
            except SectionError as exc:
                raise _refusal(exc) from None
        changed.append((design_id, entry, records))
    keys: set[tuple[str, str]] = set()
    for design_id, entry, records in changed:
        store_entry(project, entry, entry.design, entry.status, regions=records)
        keys.add((ENTITY, design_id))
    return [design_id for design_id, _entry, _records in changed], keys


def _store_text(
    project: ProjectState, old: str, text: str, design_ids: Iterable[str] | None, *, keep_old: bool
) -> CommandOutcome:
    try:
        section = section_edit.check(loader(), text, source=_source_name(project, old))
    except DefinitionError as exc:
        raise refused(exc) from None
    reply = wire.SectionEditResult(
        section_ref=section.sha256, previous_ref=old, revision=project.revision, designs=(), text=section.text
    )
    if section.sha256 == old:
        return msgspec.to_builtins(reply), frozenset()
    designs, keys = _repoint(project, old, section, design_ids)
    if section.sha256 not in project.definitions:
        project.definitions[section.sha256] = DefinitionRecord(
            section.sha256, SECTION_KIND, section.name, None, YAML_MEDIA_TYPE, section.text
        )
        keys.add((DEFINITION, section.sha256))
    if not keep_old and old in project.definitions and not _named(project, old):
        del project.definitions[old]
        keys.add((DEFINITION, old))
    reply = msgspec.structs.replace(reply, designs=tuple(designs))
    return msgspec.to_builtins(reply), frozenset(keys)


def _source_name(project: ProjectState, sha256: str) -> str:
    record = project.definitions.get(sha256)
    if record is not None:
        return record.name
    return section_by_ref(project, sha256).name


def _update_label(req: wire.SectionUpdateParametersParams) -> str:
    return "Set section parameters"


@command("section.update_parameters", wire.SectionUpdateParametersParams, _update_label)
def _section_update_parameters(
    session: Session, project: ProjectState, req: wire.SectionUpdateParametersParams
) -> CommandOutcome:
    """The form's change (T-180 contract 4): the parameters' lines of the file change and nothing else."""
    record = _editable(project, req.section_ref)
    try:
        text = section_edit.set_parameters(loader(), record.text, req.values, source=record.name)
    except DefinitionError as exc:
        raise refused(exc) from None
    return _store_text(project, req.section_ref, text, None, keep_old=False)


def _replace_label(req: wire.SectionReplaceTextParams) -> str:
    return "Edit a section as text"


@command("section.replace_text", wire.SectionReplaceTextParams, _replace_label)
def _section_replace_text(
    session: Session, project: ProjectState, req: wire.SectionReplaceTextParams
) -> CommandOutcome:
    """The text editor's Save (T-180 contract 4): the text is checked as a section file, then replaces the
    old one."""
    _editable(project, req.section_ref)
    return _store_text(project, req.section_ref, req.text, None, keep_old=False)


def _duplicate_label(req: wire.SectionDuplicateParams) -> str:
    return "Duplicate a section"


@command("section.duplicate", wire.SectionDuplicateParams, _duplicate_label)
def _section_duplicate(
    session: Session, project: ProjectState, req: wire.SectionDuplicateParams
) -> CommandOutcome:
    """A copy of any section under a new name, held by the project, so it can be edited; with `design_id`,
    that design's regions name the copy (T-180 contract 4: "Duplicate to edit")."""
    section = section_by_ref(project, req.section_ref)
    if req.design_id is not None:
        entry_of(project, req.design_id)
    taken = {item.section.name for item in catalogue(project) if item.section is not None}
    name = section_edit.copy_name(section.name, taken)
    try:
        text = section_edit.duplicate(
            loader(), section.text, name, f"{section.title} (copy)", source=section.name
        )
    except DefinitionError as exc:
        raise refused(exc) from None
    designs = () if req.design_id is None else (req.design_id,)
    return _store_text(project, req.section_ref, text, designs, keep_old=True)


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

    @functools.cached_property
    def second_tracks(self) -> tuple[SecondTrackFact, ...]:
        """What is to be said of its other tracks (T-317), read once: a build's sections do not change."""
        return facts_of(self.corridor.sections)


def inputs_of(project: ProjectState, entry: DesignEntry, terrain_revision: int) -> tuple:
    """What a corridor depends on: the design's content key, its regions, each bound alignment (a design by
    its content key, an imported alignment by its object, which an import replaces), the terrain, and the
    structures on the design (T-195), all in the design's own variant (T-218 B contract 10)."""
    bound: list[tuple[str, object]] = []
    for alignment_id in sorted({a for record in entry.section_regions for _role, a in record.bindings}):
        design = entry_in(project, alignment_id, entry.variant_id)
        imported = project.alignments.get(alignment_id)
        if design is not None:
            bound.append((alignment_id, design.key))
        elif imported is not None:
            bound.append((alignment_id, id(imported.alignment)))
        else:
            bound.append((alignment_id, None))
    structures = structure_inputs(project, entry.row.id, entry.variant_id)
    return (
        entry.key,
        entry.section_regions,
        tuple(bound),
        terrain_revision,
        structures,
        _aimed_inputs(project, entry),
    )


def _aimed_inputs(project: ProjectState, entry: DesignEntry) -> tuple:
    """What the points' lines and the daylight surfaces depend on (T-260): each line's alignment or source,
    and each design surface's built corridor. Empty for a design that names none, so its inputs are the
    inputs they were before T-260."""
    names: set[str] = set()
    surfaces: set[str] = set()
    for record in entry.section_regions:
        try:
            section = section_by_ref(project, record.section)
        except ProtocolError:
            continue
        bindings = dict(record.bindings)
        names.update(bindings.get(name, name) for name in section.point_targets)
        if record.daylight_surface != STACK:
            surfaces.add(record.daylight_surface)
    if not names and not surfaces:
        return ()
    parts: list[tuple[str, object]] = []
    for key in sorted(names):
        design = entry_in(project, key, entry.variant_id)
        source = project.sources.get(key)
        imported = project.alignments.get(key)
        if design is not None:
            parts.append((key, design.key))
        elif imported is not None:
            parts.append((key, id(imported.alignment)))
        else:
            parts.append((key, None if source is None else (source.generation, source.available)))
    for surface in sorted(surfaces):
        build = project.corridors.get(surface)
        parts.append((surface, None if build is None else (build.inputs, build.request)))
    return tuple(parts)


def built(project: ProjectState, design_id: str) -> CorridorBuild:
    found = project.corridors.get(design_id)
    if found is None:
        raise ProtocolError(
            ErrorCode.NOT_FOUND,
            f"no corridor is built for design '{design_id}': build it with corridor.build",
        )
    return found


def ground_note(project: ProjectState) -> wire.CorridorNoteDTO | None:
    """Why no earthworks are computed now (T-302): the first terrain source of the project that is shown and
    not available, so the terrain left is not the one the project was made with. None when every terrain
    is there; a hidden one is the user's own choice."""
    for source in project.sources.values():
        if not source.available and source.shown and source.dataset.kind == SourceKind.TERRAIN:
            return _note("corridor.terrain_not_available", {"name": source.dataset.name})
    return None


def known_ground(project: ProjectState, stack: TerrainStack | None) -> Heights | None:
    """The bare ground things are measured on, the one answer to "is the ground known here" (T-317): the
    corridors, the quantities, the structures, the placed objects and the cables all take it from here. None
    without terrain and while a terrain of the project is not available (`ground_note`): the terrain left
    would give heights the project was not made with."""
    if stack is None or not getattr(stack, "surfaces", True) or ground_note(project) is not None:
        return None
    return lambda e, n: stack.heights_and_source(e, n, bare_ground=True)


def ground_unknown(project: ProjectState) -> MessageError | None:
    """Why an object or a structure takes no height from the ground while a terrain of the project is not
    available (T-317), or None."""
    if ground_note(project) is None:
        return None
    return keyed(MESSAGES, "ground.terrain_not_available")


def is_stale(project: ProjectState, entry: DesignEntry, build: CorridorBuild) -> bool:
    """Whether the corridor no longer matches the document, or the project's terrain is not all there
    (`ground_note`): then no build is current, so the quantities, the checks and the exports take none."""
    if ground_note(project) is not None:
        return True
    return inputs_of(project, entry, project.terrain_cache().revision) != build.inputs


def corridor_reason(project: ProjectState, entry: DesignEntry) -> str:
    """Why a design has no current corridor (T-317), the one answer the quantities and the checks give:
    `no_terrain` (a terrain of the project is not available, so a build would not help), `corridor_not_built`,
    `corridor_stale` (the design, its section or the terrain changed since), or "" when it has one."""
    if ground_note(project) is not None:
        return REASON_NO_TERRAIN
    build = project.corridors.get(entry.row.id)
    if build is None:
        return REASON_CORRIDOR_MISSING
    return REASON_CORRIDOR_STALE if is_stale(project, entry, build) else ""


def _zones_dto(zones: tuple[ZoneVolume, ...]) -> tuple[wire.FillZoneVolumeDTO, ...]:
    return tuple(wire.FillZoneVolumeDTO(z.code, z.fill_m3, z.fill_stripped_m3) for z in zones)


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
                fill_stripped_m3=r.fill_stripped_m3,
                zones=_zones_dto(r.zones),
            )
            for r in volumes.regions
        ),
        fill_stripped_m3=volumes.fill_stripped_m3,
        zones=_zones_dto(volumes.zones),
        no_ground_spans=tuple((float(a), float(b)) for a, b in volumes.no_ground_spans),
        structure_spans=tuple((float(a), float(b)) for a, b in volumes.structure_spans),
    )


def bins_dto(corridor: Corridor, bin_m: float) -> tuple[wire.VolumeBinDTO, ...]:
    sections = corridor.sections
    bins = binned_volumes(
        corridor.stations,
        corridor.regions,
        swept_areas(sections, "cut_area"),
        swept_areas(sections, "fill_area"),
        np.array([s.flags for s in sections], dtype=np.int64),
        bin_m,
    )
    return tuple(
        wire.VolumeBinDTO(b.station_from, b.station_to, b.cut_m3, b.fill_m3, b.mass_haul_m3) for b in bins
    )


def _finite(value: float) -> float | None:
    return float(value) if np.isfinite(value) else None


def section_dto(
    design_id: str,
    design: CorridorDesign,
    section: CrossSection,
    terrain_revision: int,
    names: dict[str, str] | None = None,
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
        link_parameters=_link_parameters(design, section),
        notes=section_notes(design, section, names),
        areas=section_areas(design, section),
        curve_radius_m=curve_radius(section),
    )


def _link_parameters(design: CorridorDesign, section: CrossSection) -> tuple[tuple[str, ...], ...]:
    """Per link of `section`, the parameters of its region's section that drive it (T-260, contract 4)."""
    owner = design.regions[section.region].section
    kinds = {"L": section.daylight_kind[0], "R": section.daylight_kind[1]}
    out = []
    for key, code in zip(section.link_key, section.link_code, strict=True):
        parts = key.split(".")
        kind = kinds.get(parts[1], "") if len(parts) > 1 else ""
        out.append(link_parameters(owner, key, code, kind))
    return tuple(out)


def section_notes(
    design: CorridorDesign, section: CrossSection, names: dict[str, str] | None = None
) -> tuple[wire.CorridorNoteDTO, ...]:
    """The notes of one section (T-260): a daylight surface with no data where its region names one, and a
    point's target missing at this station."""
    notes = []
    region = design.regions[section.region]
    surface = region.daylight_surface
    if surface != STACK and section.flags & (FLAG_NO_GROUND | FLAG_OPEN_SIDE | FLAG_PARTIAL):
        name = (names or {}).get(surface, surface)
        notes.append(_note("section.no_surface_data", {"surface": name}))
    if section.flags & FLAG_POINT_TARGET_MISSING:
        notes.append(_note("section.target_missing", {}, section.station, section.station))
    return (*notes, *second_track_notes(facts_of([section])))


SECOND_TRACK_KEYS: Final = {
    (SPACING, True): "section.spacing_differs",
    (SPACING, False): "section.spacing_not_followed",
    (MISSING, True): "section.second_track_missing",
    (MISSING, False): "section.second_track_left_out",
}


def second_track_notes(facts: Iterable[SecondTrackFact]) -> tuple[wire.CorridorNoteDTO, ...]:
    """One sentence for each stretch where a double-track region's other track is not where its section
    declares it, or is missing (T-317), with the region's number from 1."""
    notes = []
    for fact in facts:
        args: dict[str, str | float] = {"region": fact.region + 1}
        if fact.declared is not None and fact.real is not None:
            args |= {"declared": float(fact.declared), "real": float(fact.real)}
        notes.append(_note(SECOND_TRACK_KEYS[(fact.kind, fact.follows)], args, fact.s_from, fact.s_to))
    return tuple(notes)


def second_tracks(project: ProjectState) -> tuple[tuple[str, wire.CorridorNoteDTO], ...]:
    """The same for every current corridor of the active variant, each with its design's id: what stands
    beside the quantities measured from them."""
    variant = project.active_variant_id()
    found = []
    for row in project.design.values():
        entry = entry_in(project, row.id, variant)
        build = project.corridors.get(row.id)
        if entry is None or not entry.section_regions or build is None or corridor_reason(project, entry):
            continue
        found.extend((row.id, note) for note in second_track_notes(build.second_tracks))
    return tuple(found)


def _note(
    key: str, args: dict[str, str | float], station_from: float | None = None, station_to: float | None = None
) -> wire.CorridorNoteDTO:
    full = dict(args)
    if station_from is not None:
        full.setdefault("station_from", float(station_from))
        full.setdefault("station_to", float(station_to if station_to is not None else station_from))
    return wire.CorridorNoteDTO(
        key=key,
        message=render(MESSAGES, key, full),
        args=full,
        station_from=station_from,
        station_to=station_to,
    )


def target_missing_notes(corridor: Corridor) -> tuple[wire.CorridorNoteDTO, ...]:
    """Each station range of a built corridor where a point's target is missing, once (T-260, contract 2):
    a run of consecutive sections with the flag, from its first station to its last."""
    notes = []
    start: float | None = None
    last = 0.0
    for section in corridor.sections:
        if section.flags & FLAG_POINT_TARGET_MISSING:
            if start is None:
                start = section.station
            last = section.station
        elif start is not None:
            notes.append(_note("section.target_missing", {}, start, last))
            start = None
    if start is not None:
        notes.append(_note("section.target_missing", {}, start, last))
    return tuple(notes)


def build_notes(project: ProjectState, corridor: Corridor) -> tuple[wire.CorridorNoteDTO, ...]:
    """The notes of a finished build: why it has no earthworks, if so (T-302), then its missing targets, and
    where a second track is missing or lies elsewhere than declared (T-317)."""
    missing = ground_note(project)
    return (
        *(() if missing is None else (missing,)),
        *target_missing_notes(corridor),
        *second_track_notes(facts_of(corridor.sections)),
    )


def profile_areas(corridor: Corridor) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """The corridor's stations, cut and fill areas and no-ground marks, for `alignment.ground_profile`."""
    sections = corridor.sections
    cut = np.array([s.cut_area for s in sections], dtype=np.float64)
    fill = np.array([s.fill_area for s in sections], dtype=np.float64)
    missing = np.array([bool(s.flags & FLAG_NO_GROUND) for s in sections], dtype=bool)
    return corridor.stations, cut, fill, missing


def current(project: ProjectState, design_id: str, variant_id: str | None = None) -> CorridorBuild | None:
    """The built corridor of a design with sections when it is current, for the ground profile's corridor
    basis (contract 7); None otherwise. The design must be of `variant_id` (the active variant by default): a
    drawing sheet passes its own (T-218 B contract 10)."""
    entry = entry_in(project, design_id, variant_id)
    if entry is None or not entry.section_regions:
        return None
    build = project.corridors.get(design_id)
    if build is None or is_stale(project, entry, build):
        return None
    return build
