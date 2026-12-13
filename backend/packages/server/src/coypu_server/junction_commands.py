"""The junction commands (T-187, ADR 0020): `junction.family_import`, `junction.place`, `junction.set` and
`junction.delete`. Each changes the active variant's rows and names the groups it touched, so `commands.run`
records it as one history entry and an undo restores every row byte for byte.

A placed junction is a `junction` design row (`coypu_document.junction_rows`); its legs are generated
alignment designs (`junction_follow`). The family it was placed with is kept in the project's `definition`
table by its SHA-256, and so is a crossover's turnout family. A refusal carries the solver's key and named
arguments and leaves nothing behind.
"""

from __future__ import annotations

import math
from dataclasses import replace

import msgspec

from coypu_design.junctions import FamilyError, JunctionInfeasible, JunctionPlacement
from coypu_document.recorder import DEFINITION, ENTITY, RowKey
from coypu_protocol import messages as wire
from coypu_protocol.messages import ErrorCode
from coypu_server import design_commands, junction_core, junction_follow, placement_commands
from coypu_server.commands import CORRIDOR_SPANS_KEY, SPANS_KEY, CommandOutcome, SpanChange, command
from coypu_server.junction_core import FamilyEntry, Solved
from coypu_server.session import ProjectState, Session

# --- wire and domain --------------------------------------------------------------------------------------


def placement_of(dto: wire.JunctionPlacementDTO, family: FamilyEntry) -> JunctionPlacement:
    if not math.isfinite(dto.station):
        raise junction_core.refused("junction.bad_station", (dto.station,))
    return JunctionPlacement(
        kind=dto.kind or family.family.kind,
        main=dto.main,
        station=float(dto.station),
        hand=dto.hand,
        direction=int(dto.direction),
        second=dto.second,
    )


def placement_dto(placement: JunctionPlacement) -> wire.JunctionPlacementDTO:
    return wire.JunctionPlacementDTO(
        main=placement.main,
        station=float(placement.station),
        kind=placement.kind,
        hand=placement.hand,
        direction=int(placement.direction),
        second=placement.second,
    )


def keep_families(project: ProjectState, *entries: FamilyEntry | None) -> set[RowKey]:
    """The families a junction was solved with, kept in the project; the groups of those it did not hold."""
    keys: set[RowKey] = set()
    for entry in entries:
        if entry is not None and entry.sha256 not in project.definitions:
            project.definitions[entry.sha256] = entry.record
            keys.add((DEFINITION, entry.sha256))
    return keys


def solved_or_refused(
    project: ProjectState,
    family: FamilyEntry,
    placement: JunctionPlacement,
    *,
    junction_id: str | None = None,
) -> Solved:
    turnout = junction_core.turnout_for(project, family)
    try:
        return junction_core.solve_placement(project, family, turnout, placement, junction_id=junction_id)
    except JunctionInfeasible as exc:
        raise junction_core.refusal_of(exc) from None


def _followed(
    project: ProjectState, applied: junction_follow.Applied, modes: set[str] | None = None
) -> tuple[set[RowKey], tuple[SpanChange, ...]]:
    """The junctions downstream of the legs and designs the command moved, solved again; then what follows
    every span, as a design command runs it (`design_commands.follow_solved`): the placed objects and the
    generators, the signals generators of the changed junctions' modes (T-197), and the structures (T-195).
    `modes` stands in for the modes of a junction the command deleted. Returns the row groups and the ranges
    whose corridor sections the structures changed."""
    applied.add(junction_follow.propagate(project, applied.spans))
    if modes is None:
        rules = placement_commands.rule_generators()
        modes = rules.junction_modes(project, (identity for _group, identity in applied.keys))
    keys, corridor = design_commands.follow_solved(project, tuple(applied.spans), modes)
    return applied.keys | keys, corridor


def _with_spans(reply: msgspec.Struct, applied: junction_follow.Applied, corridor: tuple) -> dict:
    """A junction command's reply as a design command's: the spans it moved, which `commands.run` moves into
    `document.changed`, and the corridor ranges the structures changed, which it adds to the next builds."""
    spans = tuple(applied.spans)
    wired = msgspec.structs.replace(reply, spans=tuple(design_commands.span_dto_of(span) for span in spans))
    return msgspec.to_builtins(wired) | {SPANS_KEY: spans, CORRIDOR_SPANS_KEY: corridor}


# --- junction.family_import -------------------------------------------------------------------------------


@command("junction.family_import", wire.JunctionFamilyImportParams, lambda req: "Import a junction family")
def _family_import(
    session: Session, project: ProjectState, req: wire.JunctionFamilyImportParams
) -> CommandOutcome:
    try:
        entry = junction_core.entry_of(req.text, "import", junction_core.PROJECT)
    except FamilyError as exc:
        raise junction_core.refusal_of(exc) from None
    keys = keep_families(project, entry)
    reply = wire.JunctionFamilyImportResult(
        name=entry.family.name,
        kind=entry.family.kind,
        sha256=entry.sha256,
        revision=project.revision,
        added=bool(keys),
    )
    return msgspec.to_builtins(reply), frozenset(keys)


# --- junction.place ---------------------------------------------------------------------------------------


def _place_label(req: wire.JunctionPlaceParams) -> str:
    return f"Place junction {req.family if len(req.family) != 64 else req.family[:8]}"


@command("junction.place", wire.JunctionPlaceParams, _place_label)
def _junction_place(session: Session, project: ProjectState, req: wire.JunctionPlaceParams) -> CommandOutcome:
    family = junction_core.resolve(project, req.family)
    placement = placement_of(req.placement, family)
    solved = solved_or_refused(project, family, placement)
    row = junction_follow.new_junction_row(project)
    probe = junction_follow.record_of_solve(family.sha256, None, row.id, solved, ())
    junction_follow.check_acyclic(project, row.id, row, probe)
    keys = keep_families(project, family, solved.turnout)
    record, applied, _moved = junction_follow.write_solved(project, row, None, solved)
    followed, corridor = _followed(project, applied)
    keys |= followed
    reply = wire.JunctionPlaceResult(
        junction_id=row.id,
        revision=project.revision,
        status=record.status,
        legs=dict(record.legs),
        node_ids=record.node_ids,
        warnings=tuple(ref.message for ref in applied.warnings),
        warning_refs=tuple(applied.warnings),
        station=float(record.placement.station),
    )
    return _with_spans(reply, applied, corridor), frozenset(keys)


# --- junction.set -----------------------------------------------------------------------------------------


@command("junction.set", wire.JunctionSetParams, lambda req: "Change a junction")
def _junction_set(session: Session, project: ProjectState, req: wire.JunctionSetParams) -> CommandOutcome:
    row, record = junction_core.row_of(project, req.id)
    family = (
        junction_core.family_by_hash(project, record.family_hash)
        if req.family is None
        else junction_core.resolve(project, req.family)
    )
    if family is None:
        raise junction_core.refused("junction.unknown_family", (record.family_hash,), ErrorCode.NOT_FOUND)
    old_kind = record.placement.kind
    if req.family is not None and family.family.kind != old_kind:
        raise junction_core.refused("junction.kind_mismatch", (old_kind, family.family.kind))
    placement = record.placement
    if req.station is not None:
        if not math.isfinite(req.station):
            raise junction_core.refused("junction.bad_station", (req.station,))
        placement = replace(placement, station=float(req.station))
    if req.hand is not None:
        placement = replace(placement, hand=req.hand)
    if req.direction is not None:
        placement = replace(placement, direction=int(req.direction))
    solved = solved_or_refused(project, family, placement, junction_id=row.id)
    keys = keep_families(project, family, solved.turnout)
    new_record, applied, moved = junction_follow.write_solved(project, row, record, solved)
    followed, corridor = _followed_with_legs(project, applied, moved)
    keys |= followed
    reply = wire.JunctionSetResult(
        junction_id=row.id,
        revision=project.revision,
        status=new_record.status,
        legs=dict(new_record.legs),
        warnings=tuple(ref.message for ref in applied.warnings),
        warning_refs=tuple(applied.warnings),
    )
    return _with_spans(reply, applied, corridor), frozenset(keys)


def _followed_with_legs(
    project: ProjectState, applied: junction_follow.Applied, moved
) -> tuple[set[RowKey], tuple[SpanChange, ...]]:
    """After a junction's own legs moved: the designs continuing from them, then everything downstream."""
    for leg_id, (before, after) in sorted(moved.items()):
        for entry in junction_follow.continuations_of(project, leg_id):
            done, _alignment = junction_follow.carry_continuation(project, entry, before, after)
            applied.add(done)
    return _followed(project, applied)


# --- junction.delete --------------------------------------------------------------------------------------


@command("junction.delete", wire.JunctionDeleteParams, lambda req: "Delete a junction")
def _junction_delete(
    session: Session, project: ProjectState, req: wire.JunctionDeleteParams
) -> CommandOutcome:
    row, record = junction_core.row_of(project, req.id)
    rules = placement_commands.rule_generators()
    modes = rules.junction_modes(project, (row.id,))
    applied = junction_follow.Applied()
    deleted: list[str] = []
    detached: list[str] = []
    for _key, leg_id in record.legs:
        if project.design_entry(leg_id) is None:
            continue
        detached.extend(entry.row.id for entry in junction_follow.continuations_of(project, leg_id))
        applied.keys |= junction_follow.detach_continuations(project, leg_id, applied)
        applied.keys |= junction_follow.drop_design(project, leg_id)
        deleted.append(leg_id)
    project.design.pop(row.id, None)
    applied.keys.add((ENTITY, row.id))
    # T-197: the network lost the junction's nodes, so the signals of its mode run again
    keys, corridor = _followed(project, applied, modes)
    reply = wire.JunctionDeleteResult(
        junction_id=row.id,
        revision=project.revision,
        deleted_legs=tuple(deleted),
        detached=tuple(sorted(detached)),
        warnings=tuple(ref.message for ref in applied.warnings),
        warning_refs=tuple(applied.warnings),
    )
    return _with_spans(reply, applied, corridor), frozenset(keys)
