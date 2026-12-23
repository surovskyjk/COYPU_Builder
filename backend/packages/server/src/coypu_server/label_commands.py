"""The place labels' commands (T-275): `label.add`, `label.set` and `label.delete`, each one history entry,
and the follow of a design's edit in the same entry as the edit.

A label is a design row of the active variant (`coypu_document.label_rows`), checked by
`coypu_design.place_label.label_of`. A label on a design names a design of the active variant at a station on
it. Its station is remapped through the changed span of every edit, as a placed object's is (ADR 0022 §6); one
whose station leaves the design, or whose design is deleted, is kept and flagged.

The handlers of `label.add` and `label.set` read the ground under a world anchor off the event loop first.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass, replace
from typing import Any

import msgspec

from coypu_design.place_label import GROUND, KIND, LrsAnchor, PlaceLabel, WorldAnchor, label_of
from coypu_design.placement import errors, follow
from coypu_document import label_rows
from coypu_document.design_tables import DesignRow
from coypu_document.label_rows import LabelRecord
from coypu_document.recorder import ENTITY, RowKey
from coypu_kernel.ids import new_id
from coypu_kernel.messages import MessageError, keyed
from coypu_protocol import messages_labels as wire
from coypu_protocol.spec import ErrorCode
from coypu_server import commands, handlers, placement_scene
from coypu_server.commands import CommandOutcome, SpanChange, command
from coypu_server.label_views import ground_under, label_row
from coypu_server.message_keys import MESSAGES, refusal
from coypu_server.session import ProjectState, Session

HandlerResult = tuple[dict[str, Any], dict[str, Any]]


@dataclass(frozen=True)
class LabelRequest:
    """A checked label with what its handler read off the loop; `id` is None for a new one."""

    label: PlaceLabel
    id: str | None = None


def _checked(raw: wire.PlaceLabelDTO) -> PlaceLabel:
    try:
        return label_of(msgspec.to_builtins(raw))
    except MessageError as exc:
        raise refusal(ErrorCode.BAD_PARAMS, exc) from exc


async def _on_ground(session: Session, project: ProjectState, label: PlaceLabel) -> PlaceLabel:
    """The label with the ground's height, where it asks for it and terrain lies there."""
    anchor = label.anchor
    if not isinstance(anchor, WorldAnchor) or label.height_ref != GROUND:
        return label
    height = float((await ground_under(session, project, [(anchor.e, anchor.n)]))[0])
    return replace(label, anchor=replace(anchor, h=height)) if math.isfinite(height) else label


def _check_design(project: ProjectState, label: PlaceLabel) -> None:
    anchor = label.anchor
    if not isinstance(anchor, LrsAnchor):
        return
    design_id = str(anchor.alignment_id)
    entry = project.design_entry(design_id)
    alignment = placement_scene.alignment_of(project, design_id)
    if entry is None or entry.variant_id != project.active_variant_id() or alignment is None:
        raise refusal(ErrorCode.NOT_FOUND, keyed(MESSAGES, "place_label.unknown_design", id=design_id))
    if follow.outside(anchor.s, alignment.station_start, alignment.station_end):
        start, end = alignment.station_start, alignment.station_end
        raise refusal(
            ErrorCode.BAD_PARAMS,
            keyed(MESSAGES, "place_label.station_outside", station=anchor.s, start=start, end=end),
        )


def _result(row_id: str, project: ProjectState) -> dict[str, Any]:
    return msgspec.to_builtins(wire.LabelRevisionResult(id=row_id, revision=project.revision))


@command("label.add", LabelRequest, lambda req: f"Add the label '{req.label.text}'")
def _label_add(session: Session, project: ProjectState, req: LabelRequest) -> CommandOutcome:
    _check_design(project, req.label)
    row = DesignRow(
        id=str(new_id()),
        kind=KIND,
        parent=None,
        data=label_rows.record_text(LabelRecord(req.label)),
        variant_id=project.active_variant_id(),
        lineage=str(new_id()),
        status="new",
        layer=req.label.layer or None,
    )
    project.design[row.id] = row
    return _result(row.id, project), frozenset({(ENTITY, row.id)})


@command("label.set", LabelRequest, lambda req: f"Change the label '{req.label.text}'")
def _label_set(session: Session, project: ProjectState, req: LabelRequest) -> CommandOutcome:
    row, _record = label_row(project, req.id or "")
    _check_design(project, req.label)
    data = label_rows.record_text(LabelRecord(req.label))
    if data == row.data:
        return _result(row.id, project), frozenset()
    project.design[row.id] = replace(row, data=data, layer=req.label.layer or None)
    return _result(row.id, project), frozenset({(ENTITY, row.id)})


@command("label.delete", wire.LabelIdParams, lambda req: "Delete a label")
def _label_delete(session: Session, project: ProjectState, req: wire.LabelIdParams) -> CommandOutcome:
    row, _record = label_row(project, req.id)
    project.design.pop(row.id, None)
    return _result(row.id, project), frozenset({(ENTITY, row.id)})


def _run(session: Session, project: ProjectState, name: str, req: LabelRequest, raw: Any) -> HandlerResult:
    return commands.run(session, project, commands.COMMANDS[name], req, raw, handlers._snapshot), {}


async def handle_label_add(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = handlers._require_project(session)
    req = handlers._convert(params, wire.LabelAddParams)
    label = await _on_ground(session, project, _checked(req.label))
    return _run(session, project, "label.add", LabelRequest(label), params)


async def handle_label_set(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = handlers._require_project(session)
    req = handlers._convert(params, wire.LabelSetParams)
    label = await _on_ground(session, project, _checked(req.label))
    return _run(session, project, "label.set", LabelRequest(label, req.id), params)


def handle_label_delete(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    return handlers.command_handler("label.delete")(session, params)


# --- follow -------------------------------------------------------------------------------------------------


def _on_design(project: ProjectState, design_id: str) -> list[tuple[DesignRow, LabelRecord]]:
    found = []
    for _id, row in sorted(project.design.items()):
        if row.kind != KIND:
            continue
        record = label_rows.record_of(row.data)
        anchor = record.label.anchor
        if isinstance(anchor, LrsAnchor) and anchor.alignment_id == design_id:
            found.append((row, record))
    return found


def _store(project: ProjectState, row: DesignRow, record: LabelRecord) -> set[RowKey]:
    data = label_rows.record_text(record)
    if data == row.data:
        return set()
    project.design[row.id] = replace(row, data=data)
    return {(ENTITY, row.id)}


def follow_spans(project: ProjectState, spans: Iterable[SpanChange]) -> set[RowKey]:
    """Every label on an edited design, its station carried through the edit. Call it after the designs are
    stored."""
    keys: set[RowKey] = set()
    for change in spans:
        alignment = placement_scene.alignment_of(project, change.alignment_id)
        span = follow.Span(change.alignment_id, change.before, change.delta)
        for row, record in _on_design(project, change.alignment_id):
            moved = follow.follow_placement(record.label.anchor, span)
            assert isinstance(moved, LrsAnchor)
            out = alignment is None or follow.outside(moved.s, alignment.station_start, alignment.station_end)
            flags = {flag for flag in record.flags if flag != errors.STATION_OUTSIDE}
            if out:
                flags.add(errors.STATION_OUTSIDE)
            updated = LabelRecord(replace(record.label, anchor=moved), tuple(sorted(flags)))
            keys |= _store(project, row, updated)
    return keys


def detach_design(project: ProjectState, design_id: str) -> set[RowKey]:
    """The labels on a design that is deleted: kept and flagged, so an undo finds them as they were."""
    keys: set[RowKey] = set()
    for row, record in _on_design(project, design_id):
        flags = tuple(sorted({*record.flags, errors.ALIGNMENT_MISSING}))
        keys |= _store(project, row, replace(record, flags=flags))
    return keys
