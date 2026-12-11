"""The alignment design commands (T-173, ADR 0013 and ADR 0015): `design.create`, `design.derive`,
`design.edit` and `design.delete`. Each is a command: its executor changes the in-memory project and names the
row groups it touched, and `commands.run` records them in one history entry.

The edits themselves are T-172's (`coypu_design.alignment.edits`). This module adds the wire-to-domain
conversion, the refusals with their sentences, and the chainage break that keeps the km downstream of
an edit (ADR 0015 §6). `design.preview` and the readers of a design live in `design_views` and `handlers`.
"""

from __future__ import annotations

import math
import uuid
from dataclasses import replace
from typing import Any

import msgspec

from coypu_design.alignment import edits
from coypu_design.alignment.alignment_design import (
    NO_TRANSITION,
    PI,
    VPI,
    AlignmentDesign,
    ChainageBreak,
    CurveCant,
    EditResult,
    Evaluation,
    Infeasible,
    Issue,
    LockedEdit,
    TransitionSpec,
    evaluate_full,
)
from coypu_design.alignment.derive import Derivation, derive
from coypu_document import coypub, design_codec
from coypu_document.coypub import StoredDesign
from coypu_document.design_codec import design_key
from coypu_document.design_tables import DesignRow, status_after_edit
from coypu_document.recorder import ENTITY
from coypu_kernel.modes import Mode
from coypu_protocol import messages as wire
from coypu_protocol.messages import ErrorCode
from coypu_server.commands import SPANS_KEY, CommandOutcome, SpanChange, command
from coypu_server.design_cache import evaluation_of
from coypu_server.errors import ProtocolError
from coypu_server.session import DesignEntry, ProjectState, Session

# --- wire to domain ---------------------------------------------------------------------------------------


def transition_of(dto: wire.TransitionDTO | None) -> TransitionSpec:
    """A transition from its wire form; None is no transition (ADR 0015 §2)."""
    return NO_TRANSITION if dto is None else TransitionSpec(dto.kind, dto.length)


def ramp_of(dto: wire.RampDTO | None) -> tuple[float | None, str | None]:
    return (None, None) if dto is None else (dto.length, dto.shape)


def pi_of(dto: wire.PIDTO) -> PI:
    return PI(
        e=dto.e,
        n=dto.n,
        radius=dto.radius,
        entry=transition_of(dto.entry),
        exit=transition_of(dto.exit),
        locks=frozenset(dto.locks),
    )


def vpi_of(dto: wire.VPIDTO) -> VPI:
    return VPI(station=dto.station, height=dto.height, radius=dto.radius, kind=dto.kind)


def cant_of(dto: wire.CurveCantDTO) -> CurveCant:
    return CurveCant(dto.pi_index, dto.cant_mm, ramp_of(dto.ramp_in), ramp_of(dto.ramp_out))


def issue_dto(issue: Issue) -> wire.IssueDTO:
    return wire.IssueDTO(
        element=str(issue.element),
        index=int(issue.index),
        severity=str(issue.severity),
        sentence=str(issue.sentence),
    )


def transition_to_dto(spec: TransitionSpec) -> wire.TransitionDTO | None:
    return None if spec.kind == "none" else wire.TransitionDTO(kind=spec.kind, length=spec.length)


def ramp_to_dto(ramp: tuple[float | None, str | None]) -> wire.RampDTO | None:
    length, shape = ramp
    return None if length is None and shape is None else wire.RampDTO(length=length, shape=shape)


def pi_to_dto(pi: PI) -> wire.PIDTO:
    return wire.PIDTO(
        e=pi.e,
        n=pi.n,
        radius=pi.radius,
        entry=transition_to_dto(pi.entry),
        exit=transition_to_dto(pi.exit),
        locks=tuple(sorted(pi.locks)),
    )


def vpi_to_dto(vpi: VPI) -> wire.VPIDTO:
    return wire.VPIDTO(station=vpi.station, height=vpi.height, radius=vpi.radius, kind=vpi.kind)


def cant_to_dto(cant: CurveCant) -> wire.CurveCantDTO:
    return wire.CurveCantDTO(
        pi_index=cant.pi_index,
        cant_mm=cant.cant_mm,
        ramp_in=ramp_to_dto(cant.ramp_in),
        ramp_out=ramp_to_dto(cant.ramp_out),
    )


def _refusal(message: str) -> ProtocolError:
    return ProtocolError(ErrorCode.BAD_PARAMS, message)


def refusal_of(exc: Exception) -> ProtocolError:
    """The refusal of a design that cannot be built or an edit that cannot be applied. An infeasible design is
    refused with the sentences of its errors; warnings do not refuse (ADR 0015 §2)."""
    if isinstance(exc, Infeasible):
        sentences = [item.sentence for item in exc.items if item.severity == "error"]
        return _refusal("; ".join(sentences) or "the design is infeasible")
    if isinstance(exc, LockedEdit | IndexError | ValueError):
        return _refusal(str(exc))
    raise exc


# --- edits ------------------------------------------------------------------------------------------------


def apply_edit(design: AlignmentDesign, edit: Any, base: Evaluation) -> EditResult:
    """One edit on `design`, from the committed `base`. Refused with `ProtocolError` when it cannot be
    applied; nothing is changed."""
    try:
        return _apply(design, edit, base)
    except (Infeasible, LockedEdit, IndexError, ValueError) as exc:
        raise refusal_of(exc) from None


def _apply(design: AlignmentDesign, edit: Any, base: Evaluation) -> EditResult:
    if isinstance(edit, wire.MovePIEdit):
        return edits.move_pi(design, edit.index, edit.e, edit.n, base)
    if isinstance(edit, wire.InsertPIEdit):
        return edits.insert_pi(design, edit.index, pi_of(edit.pi), base)
    if isinstance(edit, wire.DeletePIEdit):
        return edits.delete_pi(design, edit.index, base)
    if isinstance(edit, wire.SetRadiusEdit):
        return edits.set_radius(design, edit.index, edit.radius, base)
    if isinstance(edit, wire.SetTransitionEdit):
        entry = None if edit.entry is None else transition_of(edit.entry)
        exit_ = None if edit.exit is None else transition_of(edit.exit)
        return edits.set_transition(design, edit.index, entry=entry, exit=exit_, base=base)
    if isinstance(edit, wire.MoveVPIEdit):
        return edits.move_vpi(design, edit.index, station=edit.station, height=edit.height, base=base)
    if isinstance(edit, wire.SetVerticalRadiusEdit):
        return edits.set_vertical_radius(design, edit.index, edit.radius, base)
    if isinstance(edit, wire.SetCantEdit):
        return edits.set_cant(
            design, edit.pi_index, edit.cant_mm, ramp_of(edit.ramp_in), ramp_of(edit.ramp_out), base
        )
    raise ValueError(f"unknown edit {type(edit).__name__}")


EDIT_LABELS: dict[type, str] = {
    wire.MovePIEdit: "Move PI",
    wire.InsertPIEdit: "Insert PI",
    wire.DeletePIEdit: "Delete PI",
    wire.SetRadiusEdit: "Set radius",
    wire.SetTransitionEdit: "Set transition",
    wire.MoveVPIEdit: "Move VPI",
    wire.SetVerticalRadiusEdit: "Set vertical radius",
    wire.SetCantEdit: "Set cant",
}


def edit_label(edit: Any) -> str:
    return f"Edit design: {EDIT_LABELS.get(type(edit), 'edit')}"


def displayed_station(breaks: tuple[ChainageBreak, ...], station: float) -> float:
    """Displayed chainage at `station`: the last break at or before it sets the offset (ADR 0015 §5). Without
    break the displayed chainage is the absolute station."""
    value = station
    for item in sorted(breaks, key=lambda b: b.station):
        if item.station <= station:
            value = item.ahead + (station - item.station)
    return value


def keep_chainage(before: AlignmentDesign, result: EditResult) -> AlignmentDesign:
    """The design with a chainage break at the span's new end, so the km downstream stay where they were (ADR
    0015 §6): its back value is the displayed chainage there, and its ahead value the chainage the span's
    old end had. Without a change in length the design is returned as it is."""
    span = result.span
    if span.delta == 0.0:
        return result.design
    new_station = span.after[1]
    old_station_chainage = displayed_station(before.chainage_breaks, span.before[1])
    others = tuple(item for item in result.design.chainage_breaks if item.station != new_station)
    back = displayed_station(others, new_station)
    breaks = sorted(
        (*others, ChainageBreak(new_station, back, old_station_chainage)), key=lambda b: b.station
    )
    return replace(result.design, chainage_breaks=tuple(breaks))


def span_dto(design_id: str, result: EditResult) -> wire.SpanDTO:
    span = result.span
    return wire.SpanDTO(
        alignment_id=design_id,
        before_start=float(span.before[0]),
        before_end=float(span.before[1]),
        after_start=float(span.after[0]),
        after_end=float(span.after[1]),
        delta=float(span.delta),
    )


def span_change(design_id: str, result: EditResult) -> SpanChange:
    span = result.span
    before = (float(span.before[0]), float(span.before[1]))
    after = (float(span.after[0]), float(span.after[1]))
    return SpanChange(design_id, before, after, float(span.delta))


def warnings_of(evaluation: Evaluation) -> tuple[wire.IssueDTO, ...]:
    return tuple(issue_dto(item) for item in evaluation.warnings)


# --- the project's designs --------------------------------------------------------------------------------


def active_entry(project: ProjectState, design_id: str) -> DesignEntry | None:
    """The alignment design with this id when it belongs to the session's active variant (T-167), else None.
    A design of another variant is not served as the current design."""
    entry = project.design_entry(design_id)
    if entry is None or entry.variant_id != project.active_variant_id():
        return None
    return entry


def active_designs(project: ProjectState) -> dict[str, DesignEntry]:
    """The alignment designs of the session's active variant, by id."""
    variant_id = project.active_variant_id()
    return {
        design_id: entry
        for design_id, entry in project.alignment_designs().items()
        if entry.variant_id == variant_id
    }


def entry_of(project: ProjectState, design_id: str) -> DesignEntry:
    """The design a design method acts on: one of the active variant. Refused with `E_NOT_FOUND` otherwise,
    saying so when the design is in another variant."""
    entry = active_entry(project, design_id)
    if entry is not None:
        return entry
    if project.design_entry(design_id) is not None:
        raise ProtocolError(
            ErrorCode.NOT_FOUND,
            f"design '{design_id}' belongs to another variant: activate that variant to use it",
        )
    raise ProtocolError(ErrorCode.NOT_FOUND, f"unknown design_id '{design_id}'")


def _store(project: ProjectState, row: DesignRow, stored: StoredDesign) -> str:
    """Put a design's row into the project, with its decoded entry beside it: the command holds the design the
    row encodes, so the next read need not decode the row. Returns the design's content key."""
    project.design[row.id] = row
    entry = DesignEntry(
        row=row,
        design=stored.design,
        source_alignment_id=stored.source_alignment_id,
        derivation=None if stored.derivation is None else dict(stored.derivation),
        status=stored.status,
        key=design_key(stored.design),
    )
    project.decoded_designs[row.id] = entry
    return entry.key


def keep_default(status: str) -> bool:
    """ADR 0015 §6: the chainage is kept by default for an existing or modified design, not a new one."""
    return status != "new"


def _sentence_of(exc: BaseException) -> str:
    return str(exc) or type(exc).__name__


# --- design.create ----------------------------------------------------------------------------------------


@command("design.create", wire.DesignCreateParams, lambda req: f"Create design {req.name}")
def _design_create(session: Session, project: ProjectState, req: wire.DesignCreateParams) -> CommandOutcome:
    """A new design in the current variant. Refused, with its sentence, when it has an error; warnings are
    returned with it (ADR 0015 §2)."""
    try:
        mode = Mode(req.mode)
    except ValueError:
        raise _refusal(f"unknown mode '{req.mode}'") from None
    design_id = str(uuid.uuid4())
    try:
        design = AlignmentDesign(
            id=design_id,
            name=req.name,
            mode=mode,
            station_start=0.0,
            pis=tuple(pi_of(pi) for pi in req.pis),
            vpis=tuple(vpi_of(vpi) for vpi in req.vpis),
            cant=tuple(cant_of(cant) for cant in req.cant),
        )
        evaluation = evaluate_full(design)
    except (Infeasible, LockedEdit, IndexError, ValueError) as exc:
        raise refusal_of(exc) from None
    stored = StoredDesign(
        design=design,
        variant_id=project.active_variant_id(),
        lineage=str(uuid.uuid4()),
        status="new",
    )
    key = _store(project, coypub.alignment_design_row(design_id, stored), stored)
    project.evaluations.put(design_id, key, evaluation)
    reply = wire.DesignCreateResult(
        design_id=design_id,
        revision=project.revision,
        status="new",
        warnings=warnings_of(evaluation),
    )
    return msgspec.to_builtins(reply), frozenset({(ENTITY, design_id)})


# --- design.derive ----------------------------------------------------------------------------------------


def derivation_dto(derivation: Derivation) -> wire.DerivationDTO:
    """The derivation report, as wire. A deviation that is not finite (an unmatched element) is None."""

    def finite(value: float) -> float | None:
        number = float(value)
        return number if math.isfinite(number) else None

    worst = derivation.max_deviation
    drift = finite(derivation.station_drift)
    return wire.DerivationDTO(
        max_position_m=finite(worst.position_m),
        max_station_m=finite(worst.station_m),
        max_height_m=finite(worst.height_m),
        max_cant_mm=finite(worst.cant_mm),
        station_drift_m=0.0 if drift is None else drift,
        unrepresented=tuple(derivation.unrepresented),
        element_report=tuple(derivation.element_report),
        notes=tuple(derivation.notes),
    )


@command("design.derive", wire.DesignDeriveParams, lambda req: "Derive a design from an import")
def _design_derive(session: Session, project: ProjectState, req: wire.DesignDeriveParams) -> CommandOutcome:
    """A design derived from an imported alignment (ADR 0015 §7). Stored with its report if the import can be
    represented; otherwise nothing is stored and the reply carries the report."""
    source = project.alignments.get(req.alignment_id)
    if source is None:
        raise ProtocolError(ErrorCode.NOT_FOUND, f"unknown alignment_id '{req.alignment_id}'")
    tolerances = {
        key: value
        for key, value in (
            ("pos_tol", req.pos_tol_m),
            ("sta_tol", req.sta_tol_m),
            ("sta_rel", req.sta_rel),
            ("h_tol", req.h_tol_m),
        )
        if value is not None
    }
    design_id = str(uuid.uuid4())
    try:
        derivation = derive(source.alignment, id=design_id, **tolerances)
    except ValueError as exc:
        raise _refusal(_sentence_of(exc)) from None
    report = derivation_dto(derivation)
    if derivation.design is None:
        reply = wire.DesignDeriveResult(stored=False, report=report)
        return msgspec.to_builtins(reply), frozenset()
    stored = StoredDesign(
        design=derivation.design,
        source_alignment_id=req.alignment_id,
        derivation=msgspec.to_builtins(report),
        variant_id=project.active_variant_id(),
        lineage=str(uuid.uuid4()),
        status="existing",
    )
    _store(project, coypub.alignment_design_row(design_id, stored), stored)
    reply = wire.DesignDeriveResult(
        stored=True, report=report, design_id=design_id, revision=project.revision, status="existing"
    )
    return msgspec.to_builtins(reply), frozenset({(ENTITY, design_id)})


# --- design.edit -----------------------------------------------------------------------------------------


@command("design.edit", wire.DesignEditParams, lambda req: edit_label(req.edit))
def _design_edit(session: Session, project: ProjectState, req: wire.DesignEditParams) -> CommandOutcome:
    """One edit of a design (ADR 0013 §1). An edit with an error is refused and changes nothing; warnings are
    applied and returned. The first edit of an existing design makes it modified, in the same command."""
    entry = entry_of(project, req.design_id)
    keep = keep_default(entry.status) if req.keep_chainage is None else req.keep_chainage
    base = evaluation_of(project.evaluations, req.design_id, entry.design)
    result = apply_edit(entry.design, req.edit, base)
    design = keep_chainage(entry.design, result) if keep else result.design
    if design == entry.design:
        reply = wire.DesignEditResult(
            design_id=req.design_id,
            revision=project.revision,
            status=entry.status,
            span=span_dto(req.design_id, result),
            keep_chainage=keep,
            warnings=warnings_of(result.evaluation),
        )
        return msgspec.to_builtins(reply) | {SPANS_KEY: ()}, frozenset()
    status = status_after_edit(entry.status) or entry.status  # D51: one rule decides it (T-167)
    evaluation = replace(result.evaluation, design=design)
    row = replace(entry.row, data=design_codec.data_text(design, entry.derivation), status=status)
    stored = StoredDesign(
        design, entry.source_alignment_id, entry.derivation, entry.variant_id, entry.lineage, status
    )
    project.evaluations.put(req.design_id, _store(project, row, stored), evaluation)
    reply = wire.DesignEditResult(
        design_id=req.design_id,
        revision=project.revision,
        status=status,
        span=span_dto(req.design_id, result),
        keep_chainage=keep,
        warnings=warnings_of(evaluation),
    )
    return msgspec.to_builtins(reply) | {SPANS_KEY: (span_change(req.design_id, result),)}, frozenset(
        {(ENTITY, req.design_id)}
    )


# --- design.delete ---------------------------------------------------------------------------------------


@command("design.delete", wire.DesignDeleteParams, lambda req: "Delete a design")
def _design_delete(session: Session, project: ProjectState, req: wire.DesignDeleteParams) -> CommandOutcome:
    """Delete a design. Undo restores it with its id, its status and its lineage (ADR 0013 §2). A run
    attached to it is detached (its alignment and attachment key cleared), so no run points at a design
    that is gone. Undo attaches the run again."""
    entry_of(project, req.design_id)
    del project.design[req.design_id]
    project.decoded_designs.pop(req.design_id, None)
    project.evaluations.drop(req.design_id)
    attached = [run_id for run_id, run in project.runs.items() if run.alignment_id == req.design_id]
    for run_id in attached:
        project.runs[run_id] = replace(project.runs[run_id], alignment_id=None, attached_key=None)
    reply = wire.DesignDeleteResult(design_id=req.design_id, revision=project.revision)
    rows = {(ENTITY, req.design_id), *((ENTITY, run_id) for run_id in attached)}
    return msgspec.to_builtins(reply), frozenset(rows)
