"""The structure commands (T-195): `structure.place`, `structure.set` and `structure.delete`, and the follow
that every design command runs in the same history entry.

Structures are design rows of the active variant (`structure_rows`). A command names the rows it touched and
the family texts it added to the project, so `commands.run` records them in one entry and an undo restores
them byte for byte. Each also names the station ranges whose corridor sections it changed
(`commands.CORRIDOR_SPANS_KEY`), so the next `corridor.build` rebuilds them.

Follow (ADR 0022 §6): a design edit reports its changed spans. Every structure on an edited design has its
range remapped through its span (ADR 0015 §6) in the same command. A range that leaves the track is kept as
it is remapped and flagged `structure.station_outside`; it is never deleted.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable, Mapping
from dataclasses import replace

import msgspec

from coypu_design.placement import follow
from coypu_design.structures.earthworks import check_range
from coypu_design.structures.family import StructureError, load_family
from coypu_design.structures.layout import span_stations
from coypu_design.structures.schema import BRIDGE, KIND
from coypu_document import structure_rows
from coypu_document.definitions import record_of
from coypu_document.design_tables import DesignRow, status_after_edit
from coypu_document.recorder import DEFINITION, ENTITY, RowKey
from coypu_document.structure_rows import STRUCTURE_KIND, StructureRecord
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.ids import new_id
from coypu_protocol import messages as wire
from coypu_protocol.messages import ErrorCode
from coypu_server.commands import CORRIDOR_SPANS_KEY, CommandOutcome, SpanChange, command
from coypu_server.placement_scene import alignment_of
from coypu_server.session import ProjectState, Session
from coypu_server.structure_scene import (
    ALIGNMENT_MISSING,
    MODEL_NOT_AVAILABLE,
    SCHEMA_VERSION,
    STATION_OUTSIDE,
    FamilyEntry,
    family_by_ref,
    refusal,
    refused,
    resolved,
    structure_row,
    track_of,
)

NEW = "new"
EDGE_TOLERANCE_M = 1e-6
"""How far a remapped end may lie past its track's end and still be taken as the end."""
FAMILY_MISSING = "structure.family_missing"
MODE = "structure.mode"
PARAMETER = "structure.parameter"
CHANGE = "structure.change"


def parameters_of(raw: Mapping[str, float]) -> dict[str, float]:
    values = {str(name): float(value) for name, value in raw.items()}
    for name, value in sorted(values.items()):
        if not math.isfinite(value):
            raise refused(
                ErrorCode.BAD_PARAMS, PARAMETER, f"the parameter '{name}' must be finite", name=name
            )
    return values


def _flags(flags: Iterable[str], key: str, on: bool) -> tuple[str, ...]:
    held = set(flags)
    if on:
        held.add(key)
    else:
        held.discard(key)
    return tuple(sorted(held))


def _put(project: ProjectState, row: DesignRow, data: str, *, edited: bool = True) -> set[RowKey]:
    """Store a row with new data; nothing when the data is the same."""
    if row.data == data and row.id in project.design:
        return set()
    status = status_after_edit(row.status) if edited else row.status
    project.design[row.id] = replace(row, data=data, status=status)
    return {(ENTITY, row.id)}


def _range_span(alignment_id: str, lo: float, hi: float) -> SpanChange:
    return SpanChange(alignment_id, (float(lo), float(hi)), (float(lo), float(hi)), 0.0)


def check_placement(
    project: ProjectState,
    entry: FamilyEntry,
    params: Mapping[str, float],
    alignment_id: str,
    lo: float,
    hi: float,
) -> Alignment:
    """A family structure over `[lo, hi]` of a design of the active variant: the design serves one of the
    family's modes, and the range lies on it and suits the family. Returns the design's alignment."""
    alignment = track_of(project, alignment_id)
    design = project.design_entry(alignment_id)
    assert design is not None
    family = entry.family
    if design.design.mode not in family.modes:
        raise refused(
            ErrorCode.BAD_PARAMS,
            MODE,
            f"'{family.name}' does not serve {design.design.mode.value}",
            family=family.name,
            mode=design.design.mode.value,
        )
    try:
        check_range(family, params, lo, hi, alignment.station_start, alignment.station_end)
        if family.kind == BRIDGE:
            ends = params["abutment_length_m"]
            span_stations(lo + ends, hi - ends, params["max_span_m"], params.get("max_spans"))
    except StructureError as exc:
        raise refusal(exc) from None
    return alignment


@command(
    "structure.place",
    wire.StructurePlaceParams,
    lambda req: f"Place {req.name or req.family or 'a structure'}",
)
def _structure_place(
    session: Session, project: ProjectState, req: wire.StructurePlaceParams
) -> CommandOutcome:
    """A structure on a design of the active variant over a range, from a family with parameter overrides. A
    model reference (T-192) is refused until the model library is joined to this base."""
    if req.model is not None:
        raise refused(
            ErrorCode.BAD_PARAMS,
            MODEL_NOT_AVAILABLE,
            "placing a structure from an imported model is not available yet",
            model=req.model,
        )
    if req.family is None:
        raise refused(ErrorCode.BAD_PARAMS, FAMILY_MISSING, "give the structure's family")
    entry = family_by_ref(project, req.family)
    overrides = parameters_of(req.parameters)
    params = resolved(entry, overrides)
    lo, hi = float(req.s_from), float(req.s_to)
    check_placement(project, entry, params, req.alignment_id, lo, hi)
    sha = entry.record.sha256
    record = StructureRecord(
        guid=str(new_id()),
        name=req.name or entry.family.name,
        alignment_id=req.alignment_id,
        s_from=lo,
        s_to=hi,
        family=sha,
        parameters=tuple(sorted(overrides.items())),
    )
    keys: set[RowKey] = set()
    if sha not in project.definitions:
        project.definitions[sha] = entry.record
        keys.add((DEFINITION, sha))
    row = DesignRow(
        id=str(new_id()),
        kind=STRUCTURE_KIND,
        parent=None,
        data=structure_rows.structure_text(record),
        variant_id=project.active_variant_id(),
        lineage=str(new_id()),
        status=NEW,
    )
    project.design[row.id] = row
    keys.add((ENTITY, row.id))
    reply = wire.StructurePlaceResult(structure_id=row.id, guid=record.guid, revision=project.revision)
    spans = (_range_span(req.alignment_id, lo, hi),)
    return msgspec.to_builtins(reply) | {CORRIDOR_SPANS_KEY: spans}, frozenset(keys)


@command("structure.set", wire.StructureSetParams, lambda req: "Change a structure")
def _structure_set(session: Session, project: ProjectState, req: wire.StructureSetParams) -> CommandOutcome:
    """A structure's new range, parameter overrides or name, checked as a placement is. A range on its track
    clears the flags of a structure the follow had flagged."""
    row, record = structure_row(project, req.id)
    lo = record.s_from if req.s_from is None else float(req.s_from)
    hi = record.s_to if req.s_to is None else float(req.s_to)
    overrides = record.parameter_map() if req.parameters is None else parameters_of(req.parameters)
    if record.family is None:
        raise refused(
            ErrorCode.BAD_PARAMS, MODEL_NOT_AVAILABLE, "a structure from a model cannot be changed yet"
        )
    entry = family_by_ref(project, record.family)
    params = resolved(entry, overrides)
    check_placement(project, entry, params, record.alignment_id, lo, hi)
    updated = replace(
        record,
        s_from=lo,
        s_to=hi,
        parameters=tuple(sorted(overrides.items())),
        name=record.name if req.name is None else req.name,
        flags=_flags(_flags(record.flags, STATION_OUTSIDE, False), ALIGNMENT_MISSING, False),
    )
    keys = _put(project, row, structure_rows.structure_text(updated))
    reply = wire.StructureSetResult(id=row.id, revision=project.revision)
    spans = (_range_span(record.alignment_id, min(lo, record.s_from), max(hi, record.s_to)),)
    return msgspec.to_builtins(reply) | {CORRIDOR_SPANS_KEY: spans}, frozenset(keys)


@command("structure.delete", wire.StructureDeleteParams, lambda req: f"Delete {len(req.ids)} structure(s)")
def _structure_delete(
    session: Session, project: ProjectState, req: wire.StructureDeleteParams
) -> CommandOutcome:
    if not req.ids:
        raise refused(ErrorCode.BAD_PARAMS, CHANGE, "ids must not be empty")
    found = [structure_row(project, structure_id) for structure_id in dict.fromkeys(req.ids)]
    keys: set[RowKey] = set()
    spans = []
    for row, record in found:
        project.design.pop(row.id, None)
        keys.add((ENTITY, row.id))
        spans.append(_range_span(record.alignment_id, record.s_from, record.s_to))
    reply = wire.StructureDeleteResult(ids=tuple(row.id for row, _ in found), revision=project.revision)
    return msgspec.to_builtins(reply) | {CORRIDOR_SPANS_KEY: tuple(spans)}, frozenset(keys)


# --- follow -------------------------------------------------------------------------------------------------


# --- family import (T-257 contract 9) ---------------------------------------------------------------------

FAMILY_SCHEMA = re.compile(r"^schema:\s*coypu/structure/", re.MULTILINE)
PEEK_CHARS = 4096


def looks_like_family(text: str) -> bool:
    """Whether a definition's text declares `coypu/structure/...`, by its schema line (read without loading
    it, so a hostile file is refused by the family loader with the family's keys)."""
    return isinstance(text, str) and FAMILY_SCHEMA.search(text[:PEEK_CHARS]) is not None


def import_family(project: ProjectState, text: str) -> CommandOutcome:
    """A structure family kept in the project by its SHA-256, schema-checked as a built-in one is. The
    Structure tool lists it among the project's families; a family the project already holds adds nothing."""
    try:
        family = load_family(text, source="import")
    except StructureError as exc:
        raise refusal(exc) from None
    record = record_of(KIND, family.name, SCHEMA_VERSION, text)
    sha = record.sha256
    held = sha in project.definitions
    project.definitions[sha] = record
    keys: set[RowKey] = set() if held else {(DEFINITION, sha)}
    reply = wire.CatalogueImportResult(
        name=family.name,
        definition=KIND,
        sha256=sha,
        revision=project.revision,
        added=tuple(sorted(identity for _group, identity in keys)),
    )
    return msgspec.to_builtins(reply), frozenset(keys)


def _clamped(s: float, start: float, end: float) -> float:
    """A remapped end that lies past its track's end by no more than rounding is taken as the end."""
    if end < s <= end + EDGE_TOLERANCE_M:
        return end
    if start - EDGE_TOLERANCE_M <= s < start:
        return start
    return s


def follow_spans(
    project: ProjectState, spans: Iterable[SpanChange]
) -> tuple[set[RowKey], tuple[SpanChange, ...]]:
    """Every structure on an edited design, carried through the edit (ADR 0022 §6): its range remapped, and
    flagged when it leaves the track. Call it after the designs are stored. Returns the rows it changed and
    the ranges whose corridor sections the next build must rebuild."""
    keys: set[RowKey] = set()
    ranges: list[SpanChange] = []
    for change in spans:
        span = follow.Span(change.alignment_id, change.before, change.delta)
        alignment = alignment_of(project, change.alignment_id)
        for _id, row in sorted(project.design.items()):
            if row.kind != STRUCTURE_KIND:
                continue
            record = structure_rows.structure_of(row.data)
            if record.alignment_id != change.alignment_id:
                continue
            lo, hi = follow.remap(record.s_from, span), follow.remap(record.s_to, span)
            out = alignment is None
            if alignment is not None:
                lo = _clamped(lo, alignment.station_start, alignment.station_end)
                hi = _clamped(hi, alignment.station_start, alignment.station_end)
                out = follow.outside(lo, alignment.station_start, alignment.station_end) or follow.outside(
                    hi, alignment.station_start, alignment.station_end
                )
            updated = replace(record, s_from=lo, s_to=hi, flags=_flags(record.flags, STATION_OUTSIDE, out))
            written = _put(project, row, structure_rows.structure_text(updated))
            if written:
                keys |= written
                ranges.append(_range_span(change.alignment_id, lo, hi))
    return keys, tuple(ranges)


def detach_design(project: ProjectState, design_id: str) -> set[RowKey]:
    """The structures on a design that is deleted: kept, and flagged, so an undo finds them as they were."""
    keys: set[RowKey] = set()
    for _id, row in sorted(project.design.items()):
        if row.kind != STRUCTURE_KIND:
            continue
        record = structure_rows.structure_of(row.data)
        if record.alignment_id == design_id:
            flagged = replace(record, flags=_flags(record.flags, ALIGNMENT_MISSING, True))
            keys |= _put(project, row, structure_rows.structure_text(flagged), edited=False)
    return keys
