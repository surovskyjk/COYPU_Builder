"""The history steps (ADR 0013 §4, T-166 B1 and B2): undo, redo and the restore after a failed commit.

A step applies row images to the working copy, reads the touched groups back, and puts them in memory. The
transaction and the reads run on a worker thread (`step_blocking`, `restore_blocking`): an import's source is
rebuilt there, and its reader runs on the source's files, so the event loop never waits for it. The memory
is changed on the loop, after the transaction has committed (`apply_install`), so a failed step leaves memory
and the working copy as they were.

No command code runs. A group whose header alone changed (a rename, the shown flag) is read as its header: the
source's objects and files stay as memory holds them, so such a step takes no reader run and stays under the
budget of ADR 0013 §7.

A source whose objects or files a step brings back is the source an earlier import, removal or step replaced,
whenever its rows say so: the replaced entries are kept, a few at a time (`retire`), and one whose record
and files equal the rows is put back as it was, its payloads included, so no reader runs (ADR 0013 §4:
derived data is found again by its inputs). Otherwise the source is rebuilt from its rows through its
reader, as an open does. A step that drops a source's header drops its object and file rows with it.

A design row (an entity row that names a variant, T-167: an alignment design is one, T-173), a variant and a
construction stage are put back as the rows hold them; an alignment design's row is decoded on the worker
first, so a step whose row does not decode fails before it commits.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from typing import Any

from coypu_document import (
    cable_rows,
    coypub,
    design_tables,
    drainage_rows,
    history,
    junction_rows,
    migrations,
    placement_rows,
    recorder,
    structure_rows,
)
from coypu_document import cache as provider_cache
from coypu_document import engine_sources as kept_sources
from coypu_document.coypub import (
    StageRecord,
    StoredAlignment,
    StoredRun,
    StoredSource,
    VariantRecord,
    WbsRecord,
)
from coypu_document.definitions import DefinitionRecord
from coypu_document.design_tables import DesignRow
from coypu_document.recorder import (
    DEFINITION,
    ENTITY,
    IFC_MAP,
    PROJECT,
    SETTING,
    SOURCE,
    SOURCE_FILES,
    SOURCE_OBJECTS,
    STAGE,
    VARIANT,
    WBS,
    Change,
    RowKey,
)
from coypu_document.store import ProjectStore, StoredFile
from coypu_document.working_copy import WorkingCopy
from coypu_io_gis.catalogue import INSTALLED
from coypu_io_gis.sources.runner import ImportOutcome, pin_provider_source
from coypu_kernel.crs import BasePoint, ProjectCRS
from coypu_kinematics.trainset_def import Trainset
from coypu_model.context import ObjectOverride
from coypu_model.review import ReviewTopic
from coypu_model.sources import ProviderOrigin, SourceKind
from coypu_protocol.messages import ErrorCode
from coypu_server import reference_steps
from coypu_server.errors import ProtocolError
from coypu_server.session import (
    AlignmentEntry,
    EngineSources,
    ProjectState,
    RunEntry,
    SourceEntry,
    links_path,
    next_generation,
)

Reopen = Callable[..., tuple[SourceEntry, ImportOutcome | None]]
"""The handler's rebuild of one source from its stored record and files (`handlers._reopen_source`)."""

RETIRED_LIMIT = 4
"""How many replaced source entries a project keeps for a step to put back (`retire`)."""

_reopen: Reopen | None = None


def configure(reopen: Reopen) -> None:
    """Called once by the handlers, which own the reader's rebuild of a source (T-166 B2)."""
    global _reopen
    _reopen = reopen


@dataclass(frozen=True)
class View:
    """What a step reads of the project, copied on the event loop: the worker never touches the session."""

    name: str
    crs: ProjectCRS | None
    base_point: BasePoint | None
    alignments: dict[str, AlignmentEntry]
    sources: dict[str, SourceEntry]
    store: ProjectStore | None
    retired: tuple[SourceEntry, ...] = ()
    project_id: str = ""
    path: str | None = None  # the project file, whose folder the links start from (T-312)


def view_of(project: ProjectState) -> View:
    return View(
        name=project.name,
        crs=project.crs,
        base_point=project.base_point,
        alignments=dict(project.alignments),
        sources=dict(project.sources),
        store=project.store,
        retired=tuple(project.retired_sources),
        project_id=project.project_id,
        path=links_path(project),
    )


def retire(project: ProjectState, entry: SourceEntry) -> None:
    """Keeps a source entry that an import, a removal or a step replaced, so a step that brings its rows
    back puts it back as it was (T-166 B2). Only the newest `RETIRED_LIMIT` are kept: their payloads hold
    memory."""
    kept = [other for other in project.retired_sources if other is not entry]
    kept.append(entry)
    project.retired_sources = kept[-RETIRED_LIMIT:]


def _file_marks(files: Iterable[StoredFile]) -> tuple[tuple[object, ...], ...]:
    """What the payloads of a source depend on: the content of its files, not where it is kept (T-312)."""
    return tuple((f.name, f.sha256, f.size, f.companion_of, f.body_key) for f in files)


def _same_reading(entry: SourceEntry, stored: StoredSource) -> bool:
    return (
        entry.available
        and entry.dataset.id == stored.dataset.id
        and coypub.names_only(entry.dataset) == stored.dataset
        and _file_marks(entry.files) == _file_marks(stored.files)
    )


def _put_back(view: View, stored: StoredSource) -> SourceEntry | None:
    """The retired entry whose record and files are the rows' `stored`, with the rows' shown flag and
    report, or None. Its files are where they were: the copies the step has just extracted, at the same places
    (a group is named by its content), or a provider's cached bodies that are still there, so its payloads
    read what they read before."""
    for entry in reversed(view.retired):
        if not _same_reading(entry, stored):
            continue
        if not all(
            old.linked or new.linked or old.path == new.path or (old.path is not None and old.path.is_file())
            for old, new in zip(entry.files, stored.files, strict=True)
        ):
            continue
        return replace(
            entry,
            files=stored.files if stored.linked or any(f.linked for f in entry.files) else entry.files,
            info=stored.info,
            shown=stored.shown,
            changes=stored.changes,
            overrides={},
            generation=next_generation(),
            reading=None if stored.reading is None else stored.reading.bare(),  # the rows' reading (T-181)
        )
    return None


@dataclass(frozen=True)
class SourceStep:
    """What a step does to one source. `drop`: it is gone. `header`: only its record changed, so memory
    keeps its objects and files. `files`: the storage or the place of its files changed and not their content
    (T-312), so memory keeps its objects and payloads. `entry`: it was rebuilt from its stored record, with
    its reader's results."""

    kind: str
    stored: StoredSource | None = None
    entry: SourceEntry | None = None
    outcome: ImportOutcome | None = None


@dataclass
class Install:
    """The memory a step puts in place: the project's place, each entity by id (None when its row is absent),
    each source the step touched, and each variant and stage by id (None when its row is absent)."""

    place: tuple[ProjectCRS | None, BasePoint | None] | None = None
    entities: dict[str, Any] = field(default_factory=dict)
    sources: dict[str, SourceStep] = field(default_factory=dict)
    variants: dict[str, VariantRecord | None] = field(default_factory=dict)
    stages: dict[str, StageRecord | None] = field(default_factory=dict)
    definitions: dict[str, DefinitionRecord | None] = field(default_factory=dict)
    ifc_map: dict[str, Any] = field(default_factory=dict)
    wbs: dict[str, WbsRecord | None] = field(default_factory=dict)
    settings: dict[str, str | None] = field(default_factory=dict)


@dataclass(frozen=True)
class _Known:
    """A source as far as a decode needs it: its record, for an override's kind check."""

    dataset: Any


def read_state(conn: sqlite3.Connection, view: View, keys: Iterable[RowKey]) -> Install:
    """Reads the groups `keys` from the working copy, which holds the state a step wants, and decodes them
    into an install. Sources whose objects or files changed are rebuilt through the reader; the others take
    their header."""
    name = view.name
    install = Install()
    keys = list(keys)
    source_ids = {identity for group, identity in keys if group in (SOURCE, SOURCE_OBJECTS, SOURCE_FILES)}
    full = {identity for group, identity in keys if group in (SOURCE_OBJECTS, SOURCE_FILES)}
    texts: dict[str, str | None] = {}
    for source_id in sorted(source_ids):
        row = conn.execute("SELECT data FROM source_dataset WHERE id = ?", (source_id,)).fetchone()
        texts[source_id] = None if row is None else row[0]
    headers = {
        source_id: coypub.decode_source(name, source_id, text, (), (), INSTALLED)
        for source_id, text in texts.items()
        if text is not None
    }
    known: dict[str, Any] = {sid: entry for sid, entry in view.sources.items() if sid not in source_ids}
    known.update({sid: _Known(stored.dataset) for sid, stored in headers.items()})
    if any(group == PROJECT for group, _identity in keys):
        crs_text, base_text = conn.execute("SELECT crs, base_point FROM project").fetchone()
        install.place = coypub.decode_place(name, crs_text, base_text)
    for group, identity in keys:
        if group == VARIANT:
            install.variants[identity] = coypub.read_variant(conn, identity)
        elif group == STAGE:
            install.stages[identity] = coypub.read_stage(conn, identity)
        elif group == DEFINITION:
            install.definitions[identity] = coypub.read_definition(conn, identity)
        elif group == IFC_MAP:
            install.ifc_map[identity] = coypub.read_ifc_map(conn, identity)
        elif group == WBS:
            install.wbs[identity] = coypub.read_wbs(conn, identity)
        elif group == SETTING:
            install.settings[identity] = coypub.read_setting(conn, identity)
    for group, identity in keys:
        if group != ENTITY:
            continue
        design = design_tables.read_design_row(conn, identity)
        if design is not None:
            _check_design(design)
            install.entities[identity] = design
            continue
        row = coypub.read_entity(conn, identity)
        if row is None:
            install.entities[identity] = None
            continue
        kind, parent, text = row
        blobs = coypub.read_referenced_blobs(conn, name, [text])
        install.entities[identity] = coypub.decode_entity(name, identity, kind, parent, text, blobs, known)
    crs = view.crs if install.place is None else install.place[0]
    alignments = {alignment_id: entry.alignment for alignment_id, entry in view.alignments.items()}
    for identity, value in install.entities.items():
        if isinstance(value, StoredAlignment):
            alignments[identity] = value.alignment
        elif value is None:
            alignments.pop(identity, None)
    memo: dict[str, StoredFile] = {}
    for source_id in sorted(source_ids):
        text = texts[source_id]
        if text is None:
            install.sources[source_id] = SourceStep("drop")
            continue
        if source_id not in full:
            install.sources[source_id] = SourceStep("header", stored=headers[source_id])
            continue
        if view.store is None:
            raise ProtocolError(ErrorCode.INTERNAL, "the project has no working store")
        objects = coypub.read_objects(conn, name, source_id)
        files = coypub.read_file_rows(conn, name, source_id)
        stored = coypub.decode_source(name, source_id, text, objects, files, INSTALLED)
        stored = coypub.with_products(conn, stored)  # a rebuild takes its stored products, as an open does
        stored = reference_steps.restored(conn, view, stored)  # what a save left to a link (T-312)
        current = view.sources.get(source_id)
        if stored.linked:
            if current is not None and _same_reading(current, stored):
                install.sources[source_id] = SourceStep("files", stored=stored)
                continue
            kept = _put_back(view, stored)
            if kept is not None:
                install.sources[source_id] = SourceStep("entry", entry=kept)
                continue
        installed = INSTALLED.declared(stored.dataset.format_id)
        declared = () if installed is None else installed
        snapshot = isinstance(stored.dataset.origin, ProviderOrigin)
        if not stored.linked:
            extracted, damage = coypub.extract_stored_files(
                conn, name, source_id, stored.files, view.store, declared, snapshot
            )
            stored = replace(stored, files=extracted, damage=damage)
        linked_now = current is not None and any(file.linked for file in current.files)
        if linked_now and stored.damage is None and _same_reading(current, stored):
            install.sources[source_id] = SourceStep("files", stored=stored)
            continue
        kept = _put_back(view, stored) if stored.damage is None and not stored.linked else None
        if kept is not None:
            install.sources[source_id] = SourceStep("entry", entry=kept)
            continue
        if _reopen is None:
            raise ProtocolError(ErrorCode.INTERNAL, "the source reader is not configured")
        entry, outcome = reference_steps.reopened(_reopen, conn, view, stored, alignments, crs, memo)
        entry.changes = stored.changes  # the report the rows hold, as an open keeps it
        if entry.available and _ids(entry.dataset) == _ids(stored.dataset):
            # memory holds what the rows hold, so the next commit diffs nothing
            entry.dataset = stored.dataset
        install.sources[source_id] = SourceStep("entry", entry=entry, outcome=outcome)
    return install


def _check_design(row: DesignRow) -> None:
    """An alignment design's row must decode (T-173): refused before the step commits, so memory never takes
    a row the session cannot serve. The session decodes the row again when it serves the design. An object's
    or a generator's row must decode too (T-191), a junction's (T-187) and a structure's (T-195)."""
    if row.kind == junction_rows.JUNCTION_KIND:
        try:
            junction_rows.junction_of(row.data)
        except junction_rows.JunctionRowError as exc:
            raise ProtocolError(ErrorCode.INTERNAL, f"junction '{row.id}' does not decode: {exc}") from exc
        return
    if row.kind in structure_rows.STRUCTURE_KINDS:
        try:
            structure_rows.structure_of(row.data)
        except structure_rows.StructureRowError as exc:
            raise ProtocolError(ErrorCode.INTERNAL, f"{row.kind} '{row.id}' does not decode: {exc}") from exc
        return
    decoders = (
        (cable_rows.CABLE_KINDS, cable_rows),  # T-282
        (drainage_rows.DRAINAGE_KINDS, drainage_rows),  # T-330
        (placement_rows.PLACEMENT_KINDS, placement_rows),
    )
    rows = next((module for kinds, module in decoders if row.kind in kinds), None)
    if rows is not None:
        try:
            rows.record_of(row)
        except ValueError as exc:
            raise ProtocolError(ErrorCode.INTERNAL, f"{row.kind} '{row.id}' does not decode: {exc}") from exc
        return
    if row.kind != migrations.ALIGNMENT_DESIGN_KIND:
        return
    try:
        coypub.stored_design(row)
    except ValueError as exc:
        raise ProtocolError(ErrorCode.INTERNAL, f"design '{row.id}' does not decode: {exc}") from exc


def _ids(dataset: Any) -> tuple[str, ...]:
    return tuple(record.id for record in dataset.objects)


def step_blocking(
    working: WorkingCopy, changes: tuple[Change, ...], side: str, view: View, cursor: int, revision: int
) -> Install:
    """Blocking, on a worker thread: applies one side of each change, reads the touched groups back and
    moves the journal's counters, in one transaction. `side` is "before" (an undo) or "after" (a redo)."""
    return goto_blocking(working, ((changes, side),), view, cursor, revision)


def _apply_side(conn: sqlite3.Connection, changes: tuple[Change, ...], side: str) -> None:
    """Writes one side of each change of one entry: "before" (an undo) or "after" (a redo)."""
    groups = [(change.key, change.before if side == "before" else change.after) for change in changes]
    keys = {key for key, _images in groups}
    for (group, identity), images in list(groups):  # a dropped source leaves no object or file row
        if group == recorder.SOURCE and not images:
            groups.extend(
                ((part, identity), ())
                for part in (recorder.SOURCE_OBJECTS, recorder.SOURCE_FILES)
                if (part, identity) not in keys
            )
    recorder.apply_all(conn, groups)  # every delete before any insert (T-167's unique indexes)


def goto_blocking(
    working: WorkingCopy,
    walk: Iterable[tuple[tuple[Change, ...], str]],
    view: View,
    cursor: int,
    revision: int,
) -> Install:
    """Blocking, on a worker thread: the steps of `walk`, each an entry's changes and the side to write, in
    order, then one read of every group they touched and the journal's counters, all in one transaction
    (`history.goto`, T-182). A step that fails rolls every step back, so the working copy is as it was."""
    conn = working.connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        try:
            touched: dict[RowKey, None] = {}
            for changes, side in walk:
                _apply_side(conn, changes, side)
                touched.update((change.key, None) for change in changes)
            install = read_state(conn, view, list(touched))
            history.set_counters(conn, revision, cursor)
            conn.execute("COMMIT")
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
    finally:
        conn.close()
    return install


def restore_blocking(working: WorkingCopy, view: View, keys: Iterable[RowKey]) -> Install:
    """Blocking, on a worker thread: the groups `keys` as the working copy holds them, which is the state
    before a commit that failed. Nothing is written."""
    conn = working.connect()
    try:
        return read_state(conn, view, keys)
    finally:
        conn.close()


def apply_install(project: ProjectState, install: Install) -> None:
    """On the event loop: puts an install in memory. The sources come first, so an override finds its
    source. A moved base point drops what was derived in the old local frame."""
    if install.place is not None:
        moved = install.place != (project.crs, project.base_point)
        project.crs, project.base_point = install.place
        if moved:
            project.invalidate_terrain()
            project.invalidate_imagery()
    for source_id, step in install.sources.items():
        _apply_source(project, source_id, step)
    for variant_id, record in install.variants.items():
        _apply_variant(project, variant_id, record)
    for stage_id, stage in install.stages.items():
        _apply_stage(project, stage_id, stage)
    for node_id, node in install.wbs.items():
        _apply_wbs(project, node_id, node)
    for key, text in install.settings.items():
        if text is None:
            project.settings.pop(key, None)
        else:
            project.settings[key] = text
    for sha256, record in install.definitions.items():
        if record is None:
            project.definitions.pop(sha256, None)
        else:
            project.definitions[sha256] = record
    for identity, record in install.ifc_map.items():
        if record is None:
            project.ifc_map.pop(identity, None)
        else:
            project.ifc_map[identity] = record
    for identity, value in install.entities.items():
        _apply_entity(project, identity, value)


def _apply_variant(project: ProjectState, identity: str, record: VariantRecord | None) -> None:
    """Replaces the variant with the same id in place, or appends it, so the order the session lists them in
    is kept; None drops it (T-167)."""
    if record is None:
        project.variants = tuple(variant for variant in project.variants if variant.id != identity)
    elif any(variant.id == identity for variant in project.variants):
        project.variants = tuple(
            record if variant.id == identity else variant for variant in project.variants
        )
    else:
        project.variants = (*project.variants, record)


def _apply_stage(project: ProjectState, identity: str, stage: StageRecord | None) -> None:
    if stage is None:
        project.stages = tuple(item for item in project.stages if item.id != identity)
    elif any(item.id == identity for item in project.stages):
        project.stages = tuple(stage if item.id == identity else item for item in project.stages)
    else:
        project.stages = (*project.stages, stage)


def _apply_wbs(project: ProjectState, identity: str, node: WbsRecord | None) -> None:
    """Replaces the node with the same id in place, or appends it; None drops it (T-210)."""
    if node is None:
        project.wbs = tuple(item for item in project.wbs if item.id != identity)
    elif any(item.id == identity for item in project.wbs):
        project.wbs = tuple(node if item.id == identity else item for item in project.wbs)
    else:
        project.wbs = (*project.wbs, node)


def _apply_entity(project: ProjectState, identity: str, value: Any) -> None:
    if identity == coypub.STOPS_ROW_ID:
        project.stops = () if value is None else value
    elif identity == coypub.RULES_ROW_ID:
        project.rules = coypub.RulesSetting() if value is None else value
    elif identity == kept_sources.ROW_ID:
        project.engine_sources = EngineSources.from_stored(value)  # T-170 B2c: undone with its import
    elif value is None:
        _drop_entity(project, identity)
    elif isinstance(value, DesignRow):
        project.design[identity] = value
    elif isinstance(value, StoredAlignment):
        project.alignments[identity] = AlignmentEntry(
            value.alignment,
            value.warnings,
            value.profile_idealised,
            ifc_global_id=value.ifc_global_id,
            chainage_breaks=value.chainage_breaks,
        )
    elif isinstance(value, Trainset):
        project.trainsets[identity] = value
    elif isinstance(value, StoredRun):
        project.runs[identity] = RunEntry(
            value.run, value.source, value.alignment_id, value.trainset_id, value.attached_key
        )
    elif isinstance(value, coypub.IssueNote):
        project.issue_notes[identity] = value
    elif isinstance(value, ReviewTopic):
        project.review_topics[identity] = value
    elif isinstance(value, ObjectOverride):
        for entry in project.sources.values():
            if identity in entry.overrides:
                entry.overrides = {k: v for k, v in entry.overrides.items() if k != identity}
                entry.generation = next_generation()
        owner = project.sources.get(value.source_id)
        if owner is not None:
            owner.overrides = {**owner.overrides, identity: value}
            owner.generation = next_generation()


def _drop_entity(project: ProjectState, identity: str) -> None:
    if project.design.pop(identity, None) is not None:
        project.decoded_designs.pop(identity, None)
        project.evaluations.drop(identity)
    project.alignments.pop(identity, None)
    project.trainsets.pop(identity, None)
    project.runs.pop(identity, None)
    project.issue_notes.pop(identity, None)
    project.review_topics.pop(identity, None)
    for entry in project.sources.values():
        if identity in entry.overrides:
            entry.overrides = {k: v for k, v in entry.overrides.items() if k != identity}
            entry.generation = next_generation()


def _apply_source(project: ProjectState, source_id: str, step: SourceStep) -> None:
    old = project.sources.get(source_id)
    if step.kind == "drop":
        if old is None:
            return
        unpin_source(source_id, old)
        del project.sources[source_id]
        retire(project, old)
        _invalidate(project, old.dataset.kind)
    elif step.kind in ("header", "files"):
        if old is None or step.stored is None:
            return
        old_dataset, old_shown = old.dataset, old.shown
        old.dataset = replace(step.stored.dataset, origin=old_dataset.origin, objects=old_dataset.objects)
        old.shown = step.stored.shown
        # the rows' reading: its products are in the working copy (T-181)
        old.reading = None if step.stored.reading is None else step.stored.reading.bare()
        old.info = step.stored.info
        if step.kind == "files":
            old.files = step.stored.files
            old.changes = step.stored.changes
        apply_source_fields(project, source_id, old_dataset, old_shown)
        return
    elif step.kind == "entry" and step.entry is not None:
        entry = step.entry
        kept = {record.id for record in entry.dataset.objects}
        carried = {k: v for k, v in (old.overrides.items() if old is not None else ()) if k in kept}
        entry.overrides = {**carried, **entry.overrides}
        if old is not None:
            unpin_source(source_id, old)
            retire(project, old)
            _invalidate(project, old.dataset.kind)
        project.sources[source_id] = entry
        _invalidate(project, entry.dataset.kind)
        if step.outcome is not None and entry.available and isinstance(entry.dataset.origin, ProviderOrigin):
            pin_provider_source(step.outcome)
    if project.store is not None:
        project.store.prune(_used_groups(project))


def _invalidate(project: ProjectState, kind: SourceKind) -> None:
    if kind == SourceKind.TERRAIN:
        project.invalidate_terrain()
    elif kind == SourceKind.IMAGERY:
        project.invalidate_imagery()


def _used_groups(project: ProjectState) -> set:
    """The group folders the project's sources read from."""
    return {f.path.parent for entry in project.sources.values() for f in entry.files if f.path is not None}


def unpin_source(source_id: str, entry: SourceEntry) -> None:
    """Unpin, in its provider's cache, the file of one provider source (T-133)."""
    origin = entry.dataset.origin
    if isinstance(origin, ProviderOrigin):
        try:
            cache_dir = provider_cache.provider_cache_dir(origin.provider_id)
        except ValueError:
            return  # an unusable id never had a cache folder, so nothing is pinned under it
        provider_cache.ProviderCache(cache_dir).unpin(source_id)


def apply_source_fields(project: ProjectState, source_id: str, old_dataset: Any, old_shown: bool) -> None:
    """The caches a source's record and shown flag feed, after the entry holds the new values (T-157). A
    change of the surface model or of the shown flag rebuilds the terrain; a change of the shown flag or of an
    imagery source's opacity (T-259) rebuilds the imagery; an attribution change refreshes the attributions of
    a filled imagery cache. Shared by the source command and by undo and redo, so both leave the same
    caches."""
    entry = project.sources[source_id]
    new_dataset = entry.dataset
    surface_changed = old_dataset.settings.surface_model != new_dataset.settings.surface_model
    shown_changed = old_shown != entry.shown
    if (
        new_dataset.attribution != old_dataset.attribution
        and project.imagery.layers is not None
        and source_id in project.imagery.attributions
    ):
        project.imagery.attributions[source_id] = new_dataset.attribution  # the filled cache, in place
    if old_dataset.kind == SourceKind.TERRAIN and (surface_changed or shown_changed):
        project.invalidate_terrain()
    elif old_dataset.kind == SourceKind.IMAGERY and (
        shown_changed or old_dataset.settings.opacity != new_dataset.settings.opacity  # T-259
    ):
        project.invalidate_imagery()
