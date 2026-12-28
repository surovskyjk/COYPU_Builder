"""The alignment design commands (T-173, ADR 0013 and ADR 0015): `design.create`, `design.derive`,
`design.edit` and `design.delete`. Each is a command: its executor changes the in-memory project and names the
row groups it touched, and `commands.run` records them in one history entry.

The edits themselves are T-172's (`coypu_design.alignment.edits`). This module adds the wire-to-domain
conversion, the refusals with their sentences, and the chainage break that keeps the km downstream of
an edit (ADR 0015 §6). `design.preview` and the readers of a design live in `design_views` and `handlers`.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import Any, Final

import msgspec

from coypu_design.alignment import edits, parallel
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
from coypu_design.alignment.chainage import displayed_station
from coypu_design.alignment.derive import Derivation, derive
from coypu_design.alignment.parallel import (
    CantOverride,
    DerivedTrack,
    ParallelExtent,
    SpacingOverride,
    SpacingRule,
    WideningRow,
)
from coypu_document import coypub, design_codec, migrations
from coypu_document import settings as project_settings
from coypu_document.coypub import StoredDesign
from coypu_document.design_codec import RegionRecord, design_key
from coypu_document.design_tables import DesignRow, status_after_edit
from coypu_document.recorder import ENTITY, RowKey
from coypu_kernel.ids import new_id
from coypu_kernel.messages import keyed
from coypu_kernel.modes import Mode
from coypu_params.template import Template
from coypu_protocol import messages as wire
from coypu_protocol.messages import ErrorCode
from coypu_server import placement_commands, structure_commands, templates
from coypu_server.commands import CORRIDOR_SPANS_KEY, SPANS_KEY, CommandOutcome, SpanChange, command
from coypu_server.design_cache import evaluation_of
from coypu_server.errors import ProtocolError
from coypu_server.message_keys import MESSAGES as SERVER_MESSAGES
from coypu_server.message_keys import refusal as server_refusal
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
    return VPI(station=dto.station, height=dto.height, radius=dto.radius, kind=dto.kind, derived=dto.derived)


def cant_of(dto: wire.CurveCantDTO) -> CurveCant:
    return CurveCant(dto.pi_index, dto.cant_mm, ramp_of(dto.ramp_in), ramp_of(dto.ramp_out))


def issue_dto(issue: Issue) -> wire.IssueDTO:
    return wire.IssueDTO(
        element=str(issue.element),
        index=int(issue.index),
        severity=str(issue.severity),
        sentence=str(issue.sentence),
        key=issue.key,
        args=dict(issue.args),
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
    return wire.VPIDTO(
        station=vpi.station, height=vpi.height, radius=vpi.radius, kind=vpi.kind, derived=vpi.derived
    )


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
        errors = [item for item in exc.items if item.severity == "error"]
        sentence = "; ".join(item.sentence for item in errors) or "the design is infeasible"
        if len(errors) == 1 and errors[0].key:
            # one keyed error keeps its key and raw values
            return ProtocolError(ErrorCode.BAD_PARAMS, sentence, key=errors[0].key, args=dict(errors[0].args))
        if len(errors) > 1:
            # several errors: one keyed reference per error, in order, so a client shows each through its key
            refs = [
                wire.MessageRef(key=item.key, args=dict(item.args), message=item.sentence) for item in errors
            ]
            return ProtocolError(ErrorCode.BAD_PARAMS, sentence, refs=refs)
        return _refusal(sentence)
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
    if isinstance(edit, wire.InsertVPIEdit):
        return edits.insert_vpi(design, edit.index, vpi_of(edit.vpi), base)
    if isinstance(edit, wire.DeleteVPIEdit):
        return edits.delete_vpi(design, edit.index, base)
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
    wire.InsertVPIEdit: "Insert VPI",
    wire.DeleteVPIEdit: "Delete VPI",
    wire.SetVerticalRadiusEdit: "Set vertical radius",
    wire.SetCantEdit: "Set cant",
}


def edit_label(edit: Any) -> str:
    return f"Edit design: {EDIT_LABELS.get(type(edit), 'edit')}"


def keep_chainage(before: AlignmentDesign, result: EditResult) -> AlignmentDesign:
    """The design with a chainage break at the span's new end, so the km downstream stay where they were (ADR
    0015 §6): its back value is the displayed chainage there, and its ahead value the chainage the span's
    old end had. Without a change in length the design is returned as it is."""
    span = result.span
    if span.delta == 0.0:
        return result.design
    new_station = float(span.after[1])
    old_station_chainage = float(displayed_station(before.chainage_breaks, span.before[1]))
    others = tuple(item for item in result.design.chainage_breaks if item.station != new_station)
    back = float(displayed_station(others, new_station))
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


def span_dto_of(change: SpanChange) -> wire.SpanDTO:
    return wire.SpanDTO(
        alignment_id=change.alignment_id,
        before_start=change.before[0],
        before_end=change.before[1],
        after_start=change.after[0],
        after_end=change.after[1],
        delta=change.delta,
    )


def span_change(design_id: str, result: EditResult) -> SpanChange:
    span = result.span
    before = (float(span.before[0]), float(span.before[1]))
    after = (float(span.after[0]), float(span.after[1]))
    return SpanChange(design_id, before, after, float(span.delta))


REGION_TOL_M = 1e-6  # a region boundary this close to the end of a span is at it (the sweep's tolerance)


def follow_regions(
    regions: tuple[RegionRecord, ...], change: SpanChange, start: float, end: float
) -> tuple[RegionRecord, ...]:
    """A design's section regions after an edit (T-179): a boundary at or past the old end of the changed span
    moves with the ground beyond it, by Δ (ADR 0015 §6); one before or inside the span stays. Each boundary is
    then kept on the alignment `[start, end]`, and a region left with no length is dropped. The stations of a
    parameter's values along the track (T-320) move in the same way, and may lie off the alignment."""
    if not regions:
        return regions
    s1, delta = change.before[1], change.delta

    def moved(station: float) -> float:
        shifted = station + delta if station >= s1 - REGION_TOL_M else station
        return min(max(shifted, start), end)

    kept = []
    for region in regions:
        lo, hi = moved(region.station_from), moved(region.station_to)
        if hi - lo > REGION_TOL_M:
            profiles = tuple((name, _followed(points, change)) for name, points in region.profiles)
            kept.append(replace(region, station_from=lo, station_to=hi, profiles=profiles))
    return tuple(kept)


def _followed(points: tuple[tuple[float, str], ...], change: SpanChange) -> tuple[tuple[float, str], ...]:
    """The points of one parameter's values along the track after an edit: those from the span's old end on
    move by Δ. In a span that became shorter they may pass points inside it, which are then dropped: the
    stations keep rising."""
    s1, delta = change.before[1], change.delta
    moved = [(station + delta, value) for station, value in points if station >= s1 - REGION_TOL_M]
    stays = [(station, value) for station, value in points if station < s1 - REGION_TOL_M]
    if moved:
        stays = [point for point in stays if point[0] < moved[0][0]]
    return (*stays, *moved)


def follow_ranges(
    ranges: tuple[tuple[float, float], ...], change: SpanChange, start: float, end: float
) -> tuple[tuple[float, float], ...]:
    """A design's station ranges after an edit (T-285), moved as `follow_regions` moves the regions."""
    s1, delta = change.before[1], change.delta

    def moved(station: float) -> float:
        shifted = station + delta if station >= s1 - REGION_TOL_M else station
        return min(max(shifted, start), end)

    found = ((moved(a), moved(b)) for a, b in ranges)
    return tuple((a, b) for a, b in found if b - a > REGION_TOL_M)


def regions_after(entry: DesignEntry, result: EditResult, evaluation: Evaluation) -> tuple[RegionRecord, ...]:
    alignment = evaluation.alignment
    change = span_change(entry.row.id, result)
    return follow_regions(entry.section_regions, change, alignment.station_start, alignment.station_end)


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
    """The alignment designs of the session's active variant, by id, in id order: the order a project keeps
    when it is reopened, so `project.get` lists the same designs before a save and after one."""
    variant_id = project.active_variant_id()
    return {
        design_id: entry
        for design_id, entry in sorted(project.alignment_designs().items(), key=lambda item: item[0])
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
        derived=stored.derived,
        section_regions=stored.section_regions,
        generated=stored.generated,
        continues=stored.continues,
        line_speed_kmh=stored.line_speed_kmh,
        category=stored.category,
        station_ranges=stored.station_ranges,
    )
    project.decoded_designs[row.id] = entry
    return entry.key


_KEEP: Any = object()


def store_entry(
    project: ProjectState,
    entry: DesignEntry,
    design: AlignmentDesign,
    status: str,
    *,
    derived: Any = _KEEP,
    continues: Any = _KEEP,
    regions: Any = _KEEP,
    line_speed_kmh: Any = _KEEP,
    category: Any = _KEEP,
    station_ranges: Any = _KEEP,
) -> str:
    """Store a new design for an existing design row, keeping its derivation, its lineage and its records (a
    derived track's, a generated leg's and a continuation's, T-187, its section regions, T-179, its line
    speed, T-190, and its track category and station ranges, T-285) unless given. Returns its content key."""
    derived = entry.derived if derived is _KEEP else derived
    continues = entry.continues if continues is _KEEP else continues
    regions = entry.section_regions if regions is _KEEP else regions
    speed = entry.line_speed_kmh if line_speed_kmh is _KEEP else line_speed_kmh
    category = entry.category if category is _KEEP else category
    stations = entry.station_ranges if station_ranges is _KEEP else station_ranges
    stored = StoredDesign(
        design,
        entry.source_alignment_id,
        entry.derivation,
        entry.variant_id,
        entry.lineage,
        status,
        derived,
        regions,
        entry.generated,
        continues,
        speed,
        category,
        stations,
    )
    data = design_codec.data_text(
        design,
        entry.derivation,
        derived,
        regions,
        generated=entry.generated,
        continues=continues,
        line_speed_kmh=speed,
        category=category,
        station_ranges=stations,
    )
    return _store(project, replace(entry.row, data=data, status=status), stored)


def _cable_commands() -> Any:
    """The cable commands (T-282), imported when first used, as `junction_follow` is."""
    from coypu_server import cable_commands as module

    return module


def _drainage_commands() -> Any:
    """The drainage commands (T-330), imported when first used, as `junction_follow` is."""
    from coypu_server import drainage_commands as module

    return module


def junction_follow() -> Any:
    """The junction follow (T-187), imported when first used: it builds on this module."""
    from coypu_server import junction_follow as module

    return module


MAX_NAME_CHARS: Final = 80


def design_name(text: str) -> str:
    """A design's name as it is kept (T-297): one trimmed line of 1 to `MAX_NAME_CHARS` characters without a
    control character, the rule of a place label's text. A file could not hold any other."""
    name = text.strip()
    if not 0 < len(name) <= MAX_NAME_CHARS or any(ord(c) < 32 or ord(c) == 127 for c in name):
        raise server_refusal(
            ErrorCode.BAD_PARAMS, keyed(SERVER_MESSAGES, "design.bad_name", limit=MAX_NAME_CHARS)
        )
    return name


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
    name = design_name(req.name)
    design_id = str(new_id())
    try:
        design = AlignmentDesign(
            id=design_id,
            name=name,
            mode=mode,
            station_start=0.0,
            pis=tuple(pi_of(pi) for pi in req.pis),
            vpis=tuple(vpi_of(vpi) for vpi in req.vpis),
            cant=tuple(cant_of(cant) for cant in req.cant),
        )
        evaluation = evaluate_full(design)
    except (Infeasible, LockedEdit, IndexError, ValueError) as exc:
        raise refusal_of(exc) from None
    continues = (
        None if req.continues is None else junction_follow().continues_of(project, design, req.continues)
    )
    stored = StoredDesign(
        design=design,
        variant_id=project.active_variant_id(),
        lineage=str(new_id()),
        status="new",
        continues=continues,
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
        tolerance_m=float(derivation.tolerance_m),
    )


DERIVE_LIMITS: Final = (
    ("pos_tol", "pos_tol_m", 0.1),
    ("sta_tol", "sta_tol_m", 0.1),
    ("sta_rel", "sta_rel", 0.01),
    ("h_tol", "h_tol_m", 0.05),
)
"""Each tolerance of `design.derive` (T-256 contract 2): its argument of `derive`, its wire name and the
largest value the server takes. The Derive dialog's largest choice, 100 mm, scales the defaults to 0.1 m,
0.1 m, 1e-5 and 10 mm."""


def derive_tolerances(req: wire.DesignDeriveParams) -> dict[str, float]:
    """The tolerances a `design.derive` gives, by `derive`'s argument names. One that is not above 0, not
    finite, or above its limit is refused with `design.derive_tolerance`."""
    tolerances: dict[str, float] = {}
    for argument, name, limit in DERIVE_LIMITS:
        value = getattr(req, name)
        if value is None:
            continue
        if not math.isfinite(value) or not 0.0 < value <= limit:
            raise server_refusal(
                ErrorCode.BAD_PARAMS,
                keyed(SERVER_MESSAGES, "design.derive_tolerance", name=name, value=value, limit=limit),
            )
        tolerances[argument] = float(value)
    return tolerances


@command("design.derive", wire.DesignDeriveParams, lambda req: "Derive a design from an import")
def _design_derive(session: Session, project: ProjectState, req: wire.DesignDeriveParams) -> CommandOutcome:
    """A design derived from an imported alignment (ADR 0015 §7). Stored with its report if the import can be
    represented; otherwise nothing is stored and the reply carries the report. An import with heading kinks
    above the project's threshold is refused with `design.derive_kinks` (T-256), and so is a tolerance out of
    its range, with `design.derive_tolerance`."""
    source = project.alignments.get(req.alignment_id)
    if source is None:
        raise ProtocolError(ErrorCode.NOT_FOUND, f"unknown alignment_id '{req.alignment_id}'")
    tolerances = derive_tolerances(req)
    design_id = str(new_id())
    kink_deg = project_settings.kink_deg(project.settings)
    try:
        derivation = derive(source.alignment, id=design_id, kink_deg=kink_deg, **tolerances)
    except ValueError as exc:
        raise _refusal(_sentence_of(exc)) from None
    if derivation.refusal is not None:
        raise server_refusal(ErrorCode.BAD_PARAMS, derivation.refusal)
    report = derivation_dto(derivation)
    if derivation.design is None:
        reply = wire.DesignDeriveResult(stored=False, report=report)
        return msgspec.to_builtins(reply), frozenset()
    stored = StoredDesign(
        # the import's own station equations: the design shows and exports the chainage of its file (T-309)
        design=replace(derivation.design, chainage_breaks=source.chainage_breaks),
        source_alignment_id=req.alignment_id,
        derivation=msgspec.to_builtins(report),
        variant_id=project.active_variant_id(),
        lineage=str(new_id()),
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
    applied and returned. The first edit of an existing design makes it modified, in the same command. The
    tracks derived from the design are regenerated in the same command (T-178), so they share its undo; an
    edit one of them cannot follow is refused as a whole, with that track's sentence."""
    entry = entry_of(project, req.design_id)
    refuse_derived_edit(project, entry)
    junction_follow().refuse_locked(entry)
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
    span = span_change(req.design_id, result)
    keys, changes, corridor = store_and_follow(project, entry, design, evaluation, status, span)
    own_span = span_dto(req.design_id, result)
    reply = wire.DesignEditResult(
        design_id=req.design_id,
        revision=project.revision,
        status=status,
        span=own_span,
        keep_chainage=keep,
        warnings=warnings_of(evaluation),
        spans=(own_span, *(span_dto_of(change) for change in changes[1:])),
    )
    return msgspec.to_builtins(reply) | {SPANS_KEY: changes, CORRIDOR_SPANS_KEY: corridor}, frozenset(keys)


# --- the hooks of a design change ---------------------------------------------------------------------------


def store_and_follow(
    project: ProjectState,
    entry: DesignEntry,
    design: AlignmentDesign,
    evaluation: Evaluation,
    status: str,
    span: SpanChange | None,
) -> tuple[set[RowKey], tuple[SpanChange, ...], tuple[SpanChange, ...]]:
    """Store a new design for `entry` and run what follows it, in one order for `design.edit` and
    `design.import_csv`: the tracks derived from it are rebuilt (T-178); it is stored with its section regions
    moved through `span` (T-179), and the derived tracks with theirs (`store_updates`); then `follow_changes`.
    Returns the row groups it touched, the spans, the design's own first (when there is one), and the ranges
    whose corridor sections the structures changed (T-195)."""
    followers = regenerated(project, entry, evaluation)
    alignment = evaluation.alignment
    regions = (
        entry.section_regions
        if span is None
        else follow_regions(entry.section_regions, span, alignment.station_start, alignment.station_end)
    )
    stations = (
        entry.station_ranges
        if span is None
        else follow_ranges(entry.station_ranges, span, alignment.station_start, alignment.station_end)
    )
    key = store_entry(project, entry, design, status, regions=regions, station_ranges=stations)
    project.evaluations.put(entry.row.id, key, evaluation)
    keys: set[RowKey] = {(ENTITY, entry.row.id), *store_updates(project, followers)}
    own = () if span is None else (span,)
    changes = (*own, *(span_change(u.entry.row.id, u.result) for u in followers))
    followed, changes, corridor = follow_changes(project, changes)
    return keys | followed, changes, corridor


def follow_changes(
    project: ProjectState, changes: tuple[SpanChange, ...]
) -> tuple[set[RowKey], tuple[SpanChange, ...], tuple[SpanChange, ...]]:
    """What follows the designs `changes` moved, once they are stored, in the same command: the junctions on
    them are solved again, with their legs and the designs continuing from those, each stored with its section
    regions moved (T-187, T-179); then the placed objects and the generators follow every span (T-191, T-197),
    the signals generators of the modes whose junctions were solved again run on the new network (T-197), and
    then the structures follow (T-195). `commands.run` then commits one revision, and adds the corridor
    spans, the structures' ranges among them, and the live checks (T-189). Returns the row groups it touched,
    all the spans, `changes` first, and the ranges whose corridor sections the structures changed."""
    junctions = junction_follow().propagate(project, changes)
    changes = (*changes, *junctions.spans)
    modes = placement_commands.rule_generators().junction_modes(
        project, (identity for _group, identity in junctions.keys)
    )
    followed, corridor = follow_solved(project, changes, modes)
    return set(junctions.keys) | followed, changes, corridor


def follow_solved(
    project: ProjectState, changes: tuple[SpanChange, ...], modes: set[str]
) -> tuple[set[RowKey], tuple[SpanChange, ...]]:
    """What follows the spans `changes` once the junctions on them are solved again, for the design commands
    (`follow_changes`) and the junction commands alike: the placed objects and the generators follow every
    span, the signals generators of `modes` (those of the junctions solved again) run on the new network, and
    then the cable routes, the drainage and the structures follow. Returns the row groups it touched and the
    ranges whose corridor sections the structures changed."""
    keys = placement_commands.follow_spans(project, changes)
    rules = placement_commands.rule_generators()
    keys |= rules.rerun_signals(project, modes, ran=(change.alignment_id for change in changes))
    keys |= _cable_commands().follow_spans(project, changes)  # T-282: the cable routes
    keys |= _drainage_commands().follow_spans(project, changes)  # T-330: the drainage's nodes
    moved, corridor = structure_commands.follow_spans(project, changes)
    return keys | moved, corridor


# --- design.delete ---------------------------------------------------------------------------------------


@command("design.delete", wire.DesignDeleteParams, lambda req: "Delete a design")
def _design_delete(session: Session, project: ProjectState, req: wire.DesignDeleteParams) -> CommandOutcome:
    """Delete a design. Undo restores it with its id, its status and its lineage (ADR 0013 §2). A run
    attached to it is detached (its alignment and attachment key cleared), so no run points at a design
    that is gone. Undo attaches the run again. The tracks derived from it are detached in the same command
    (T-178): they keep their geometry, and undo attaches them again."""
    entry = entry_of(project, req.design_id)
    junction_follow().refuse_locked(entry)
    followers = dependents_of(project, entry)
    del project.design[req.design_id]
    project.decoded_designs.pop(req.design_id, None)
    project.evaluations.drop(req.design_id)
    attached = [run_id for run_id, run in project.runs.items() if run.alignment_id == req.design_id]
    for run_id in attached:
        project.runs[run_id] = replace(project.runs[run_id], alignment_id=None, attached_key=None)
    for follower in followers:
        _store_derived(project, follower, follower.design, None, follower.status)
    reply = wire.DesignDeleteResult(design_id=req.design_id, revision=project.revision)
    flagged = junction_follow().track_deleted(project, req.design_id)  # T-187: kept with their legs, flagged
    rows = {
        (ENTITY, req.design_id),
        *((ENTITY, run_id) for run_id in attached),
        *((ENTITY, follower.row.id) for follower in followers),
        *placement_commands.detach_design(project, req.design_id),  # T-191: kept and flagged
        *flagged,
        *structure_commands.detach_design(project, req.design_id),  # T-195: kept and flagged
    }
    if flagged:  # T-197: the network lost the flagged junctions' nodes
        rows |= placement_commands.rule_generators().rerun_signals(project, {str(entry.design.mode)})
    return msgspec.to_builtins(reply), frozenset(rows)


# --- derived parallel tracks (T-178, ADR 0015 §8) ---------------------------------------------------------


def rule_of(dto: wire.SpacingRuleDTO) -> SpacingRule:
    """A spacing rule from its wire form. Refused with its sentence when the domain refuses it."""
    try:
        return SpacingRule(
            d=dto.d,
            widening=tuple(WideningRow(row.max_radius_m, row.e_m) for row in dto.widening),
            overrides=tuple(SpacingOverride(o.station_from, o.station_to, o.d) for o in dto.overrides),
            cant=tuple(CantOverride(c.pi_index, c.cant_mm) for c in dto.cant),
        )
    except ValueError as exc:
        raise _refusal(_sentence_of(exc)) from None


def rule_to_dto(rule: SpacingRule) -> wire.SpacingRuleDTO:
    return wire.SpacingRuleDTO(
        d=rule.d,
        widening=tuple(wire.WideningRowDTO(row.max_radius_m, row.e_m) for row in rule.widening),
        overrides=tuple(wire.SpacingOverrideDTO(o.station_from, o.station_to, o.d) for o in rule.overrides),
        cant=tuple(wire.CantOverrideDTO(c.pi_index, c.cant_mm) for c in rule.cant),
    )


def extent_of(dto: wire.ParallelExtentDTO | None) -> ParallelExtent | None:
    """The extent of a partial derived track from its wire form; None is the whole length (T-244)."""
    return None if dto is None else ParallelExtent(dto.station_from, dto.station_to)


def extent_to_dto(extent: ParallelExtent | None) -> wire.ParallelExtentDTO | None:
    if extent is None:
        return None
    return wire.ParallelExtentDTO(extent.station_from, extent.station_to)


def reference_of(project: ProjectState, entry: DesignEntry) -> DesignEntry | None:
    """The design a derived track follows: the alignment design of its variant with the lineage its record
    names, so the copy of both in another variant (T-167) follows the copied reference. None when the variant
    holds none."""
    if entry.derived is None:
        return None
    for other in project.alignment_designs().values():
        if other.variant_id == entry.variant_id and other.lineage == entry.derived.reference:
            return other
    return None


def dependents_of(project: ProjectState, entry: DesignEntry) -> list[DesignEntry]:
    """The tracks derived from `entry` in its variant, by id."""
    found = [
        other
        for other in project.alignment_designs().values()
        if other.variant_id == entry.variant_id
        and other.derived is not None
        and other.derived.reference == entry.lineage
        and other.row.id != entry.row.id
    ]
    return sorted(found, key=lambda other: other.row.id)


def derived_dto(project: ProjectState, entry: DesignEntry) -> wire.DerivedDTO | None:
    if entry.derived is None:
        return None
    reference = reference_of(project, entry)
    return wire.DerivedDTO(
        reference_id=None if reference is None else reference.row.id,
        side=entry.derived.side,
        rule=rule_to_dto(entry.derived.rule),
        extent=extent_to_dto(entry.derived.extent),
        outdated_mm=outdated_mm(project, entry) or None,
    )


OUTDATED_MM: Final = 1.0
"""A derived track whose heights differ less than this from today's derivation is up to date."""


def outdated_mm(project: ProjectState, entry: DesignEntry) -> float:
    """How far the heights of a derived track are from those of its derivation today, in millimetres; 0 when
    they agree within OUTDATED_MM, or when the track or its reference cannot be built (T-309)."""
    reference = reference_of(project, entry)
    if entry.derived is None or reference is None:
        return 0.0
    try:
        old = evaluation_of(project.evaluations, entry.row.id, entry.design)
        held = evaluation_of(project.evaluations, reference.row.id, reference.design)
        rule, side, extent = entry.derived.rule, entry.derived.side, entry.derived.extent
        found = 1e3 * parallel.outdated_by(old, held, rule, side, extent=extent)
    except (Infeasible, ValueError):  # a word about a track never keeps its project shut
        return 0.0
    return found if found >= OUTDATED_MM else 0.0


def outdated_warnings(project: ProjectState) -> tuple[str, ...]:
    """One sentence for each derived track an earlier version of Builder derived with other heights."""
    found = []
    for row in project.design.values():
        entry = project.design_entry(row.id) if row.kind == migrations.ALIGNMENT_DESIGN_KIND else None
        mm = 0.0 if entry is None else outdated_mm(project, entry)
        if entry is not None and mm > 0.0:
            text = keyed(SERVER_MESSAGES, "open.parallel_outdated", name=entry.design.name, mm=mm).message
            found.append(text)
    return tuple(found)


def refuse_derived_edit(project: ProjectState, entry: DesignEntry) -> None:
    """A derived track follows its reference, so its own geometry is not edited: it is detached first."""
    if entry.derived is None:
        return
    reference = reference_of(project, entry)
    source = "its reference" if reference is None else f"'{reference.design.name}'"
    raise _refusal(f"'{entry.design.name}' is derived from {source}: detach it to edit it")


@dataclass(frozen=True)
class DerivedUpdate:
    """A derived track rebuilt by a command: its entry before, its new design with its span and evaluation,
    its record and its status."""

    entry: DesignEntry
    result: EditResult
    derived: DerivedTrack | None
    status: str


def _follow_refusal(entry: DesignEntry, exc: Infeasible) -> ProtocolError:
    """The refusal of a derived track that cannot follow a reference change. One keyed error keeps its key and
    raw values, as a refusal of the track's own edit does (T-244: an extent's stations)."""
    errors = [item for item in exc.items if item.severity == "error"]
    reason = "; ".join(item.sentence for item in errors) or "it is infeasible"
    message = f"the derived track '{entry.design.name}' cannot follow this change: {reason}"
    if len(errors) == 1 and errors[0].key:
        return ProtocolError(ErrorCode.BAD_PARAMS, message, key=errors[0].key, args=dict(errors[0].args))
    return _refusal(message)


def regenerated(project: ProjectState, reference: DesignEntry, evaluation: Evaluation) -> list[DerivedUpdate]:
    """Every track derived from `reference`, directly or through another derived track, rebuilt after the
    reference changed to `evaluation` (ADR 0015 §8), each with its own span. Nothing is stored: a track that
    cannot follow refuses the whole command with its sentence."""
    updates: list[DerivedUpdate] = []
    queue: list[tuple[DesignEntry, Evaluation]] = [(reference, evaluation)]
    seen = {reference.row.id}
    while queue:
        ref_entry, new_reference = queue.pop(0)
        for follower in dependents_of(project, ref_entry):
            if follower.row.id in seen or follower.derived is None:
                continue
            seen.add(follower.row.id)
            old = evaluation_of(project.evaluations, follower.row.id, follower.design)
            old_reference = evaluation_of(project.evaluations, ref_entry.row.id, ref_entry.design)
            rule, side = follower.derived.rule, follower.derived.side
            result = parallel.regenerate(
                old, new_reference, rule, side, old_reference=old_reference, extent=follower.derived.extent
            )
            if isinstance(result, Infeasible):
                raise _follow_refusal(follower, result)
            if result is None:
                continue
            status = status_after_edit(follower.status) or follower.status
            updates.append(DerivedUpdate(follower, result, follower.derived, status))
            queue.append((follower, result.evaluation))
    return updates


def _store_derived(
    project: ProjectState,
    entry: DesignEntry,
    design: AlignmentDesign,
    derived: DerivedTrack | None,
    status: str,
    evaluation: Evaluation | None = None,
    regions: Any = _KEEP,
    station_ranges: Any = _KEEP,
) -> None:
    key = store_entry(
        project, entry, design, status, derived=derived, regions=regions, station_ranges=station_ranges
    )
    if evaluation is not None:
        project.evaluations.put(entry.row.id, key, replace(evaluation, design=design))


def store_updates(project: ProjectState, updates: list[DerivedUpdate]) -> set[tuple[str, str]]:
    """Store each rebuilt derived track, with its evaluation cached; the row groups they touched."""
    for update in updates:
        result = update.result
        regions = regions_after(update.entry, result, result.evaluation)
        alignment = result.evaluation.alignment
        change = span_change(update.entry.row.id, result)
        _store_derived(
            project,
            update.entry,
            result.design,
            update.derived,
            update.status,
            result.evaluation,
            regions,
            follow_ranges(
                update.entry.station_ranges, change, alignment.station_start, alignment.station_end
            ),
        )
    return {(ENTITY, update.entry.row.id) for update in updates}


NO_TEMPLATE_KEY = "design.parallel.no_template"
NO_SPACING_KEY = "design.parallel.no_track_spacing"
NO_TEMPLATE_SENTENCE = (
    "give the spacing rule of the parallel track: the project was made without a template, so there is no "
    "default spacing"
)


def default_rule(template: Template | None) -> tuple[SpacingRule | None, wire.MessageRef | None]:
    """The spacing rule of a parallel track given none (T-176): the template's `track_spacing_m` with its
    `widening` table. Without one, None and the keyed sentence that says why."""
    if template is None:
        return None, wire.MessageRef(NO_TEMPLATE_KEY, {}, NO_TEMPLATE_SENTENCE)
    if template.track_spacing_m is None:
        sentence = (
            f"give the spacing rule of the parallel track: the project's template '{template.name}' has no "
            "track_spacing_m"
        )
        return None, wire.MessageRef(NO_SPACING_KEY, {"template": template.name}, sentence)
    rows = tuple(WideningRow(row.max_radius_m, row.e_m) for row in template.widening)
    return SpacingRule(d=template.track_spacing_m, widening=rows), None


def project_template(project: ProjectState) -> Template | None:
    """The template the project was made from, read from its `definition` table; None without one."""
    return None if project.working is None else templates.recorded_template(project.working.open())


@command("design.add_parallel", wire.DesignAddParallelParams, lambda req: "Add a parallel track")
def _design_add_parallel(
    session: Session, project: ProjectState, req: wire.DesignAddParallelParams
) -> CommandOutcome:
    """A track derived from a design of the active variant (ADR 0015 §8): a new design that follows its
    reference. Without a rule it takes the project template's spacing and widening. Refused, with its
    sentences, when it cannot be built."""
    reference = entry_of(project, req.reference_id)
    try:
        parallel.check_side(req.side)
    except ValueError as exc:
        raise _refusal(_sentence_of(exc)) from None
    if req.rule is None:
        rule, missing = default_rule(project_template(project))
        if rule is None:
            assert missing is not None
            raise _refusal(missing.message)
    else:
        rule = rule_of(req.rule)
    extent = extent_of(req.extent)
    design_id = str(new_id())
    where = "left" if req.side == parallel.LEFT else "right"
    if req.name is not None:
        name = design_name(req.name)
    else:
        name = f"{reference.design.name[: MAX_NAME_CHARS - len(where) - 3]} ({where})"
    base = evaluation_of(project.evaluations, reference.row.id, reference.design)
    evaluation = parallel.derive_parallel_full(
        reference.design,
        rule,
        req.side,
        reference_evaluation=base,
        design_id=design_id,
        name=name,
        extent=extent,
    )
    if isinstance(evaluation, Infeasible):
        raise refusal_of(evaluation)
    stored = StoredDesign(
        design=evaluation.design,
        variant_id=reference.variant_id,
        lineage=str(new_id()),
        status="new",
        derived=DerivedTrack(reference=reference.lineage, side=req.side, rule=rule, extent=extent),
    )
    key = _store(project, coypub.alignment_design_row(design_id, stored), stored)
    project.evaluations.put(design_id, key, evaluation)
    reply = wire.DesignAddParallelResult(
        design_id=design_id, revision=project.revision, status="new", warnings=warnings_of(evaluation)
    )
    return msgspec.to_builtins(reply), frozenset({(ENTITY, design_id)})


def derived_entry_of(project: ProjectState, design_id: str) -> DesignEntry:
    """A derived track of the active variant; refused when the design is not one."""
    entry = entry_of(project, design_id)
    if entry.derived is None:
        raise _refusal(f"'{entry.design.name}' is not a derived track")
    return entry


@command("design.set_spacing_rule", wire.DesignSetSpacingRuleParams, lambda req: "Set the spacing of a track")
def _design_set_spacing_rule(
    session: Session, project: ProjectState, req: wire.DesignSetSpacingRuleParams
) -> CommandOutcome:
    """A derived track's new spacing rule: the track is rebuilt over its whole length, and the tracks derived
    from it follow, in one command. Refused with its sentences, changing nothing, when it cannot be built."""
    entry = derived_entry_of(project, req.design_id)
    assert entry.derived is not None
    rule = rule_of(req.rule)
    reference = reference_of(project, entry)
    if reference is None:
        raise _refusal(f"'{entry.design.name}' has lost its reference: detach it to keep it as it is")
    derived = replace(entry.derived, rule=rule)
    # the same rule again derives a track of an earlier version anew (T-309)
    if derived == entry.derived and outdated_mm(project, entry) == 0.0:
        reply = wire.DesignSetSpacingRuleResult(
            design_id=req.design_id, revision=project.revision, status=entry.status
        )
        return msgspec.to_builtins(reply) | {SPANS_KEY: ()}, frozenset()
    return _respace_track(project, req.design_id, entry, derived, wire.DesignSetSpacingRuleResult)


@command(
    "design.set_parallel_extent",
    wire.DesignSetParallelExtentParams,
    lambda req: "Set the extent of a track" if req.extent is not None else "Make a track whole",
)
def _design_set_parallel_extent(
    session: Session, project: ProjectState, req: wire.DesignSetParallelExtentParams
) -> CommandOutcome:
    """A derived track cut to a station extent of its reference, or made whole again (T-244): the track is
    rebuilt and the tracks derived from it follow, in one command, so one undo restores both. Refused with its
    keyed sentence, changing nothing, when it cannot be built."""
    entry = derived_entry_of(project, req.design_id)
    assert entry.derived is not None
    if reference_of(project, entry) is None:
        raise _refusal(f"'{entry.design.name}' has lost its reference: detach it to keep it as it is")
    derived = replace(entry.derived, extent=extent_of(req.extent))
    if derived == entry.derived:
        reply = wire.DesignSetParallelExtentResult(
            design_id=req.design_id, revision=project.revision, status=entry.status
        )
        return msgspec.to_builtins(reply) | {SPANS_KEY: ()}, frozenset()
    return _respace_track(project, req.design_id, entry, derived, wire.DesignSetParallelExtentResult)


def _respace_track(
    project: ProjectState,
    design_id: str,
    entry: DesignEntry,
    derived: DerivedTrack,
    reply_type: type,
) -> CommandOutcome:
    """The derived track `entry` rebuilt with its new record `derived` and the tracks derived from it, in one
    command (T-178). Its reply is of `reply_type`, which has the fields of `design.set_spacing_rule`'s."""
    reference = reference_of(project, entry)
    assert reference is not None
    old = evaluation_of(project.evaluations, design_id, entry.design)
    ref_eval = evaluation_of(project.evaluations, reference.row.id, reference.design)
    result = parallel.respace(old, ref_eval, derived.rule, derived.side, extent=derived.extent)
    if isinstance(result, Infeasible):
        raise refusal_of(result)
    if result is None:
        _store_derived(project, entry, entry.design, derived, entry.status, old)
        reply = reply_type(
            design_id=design_id, revision=project.revision, status=entry.status, warnings=warnings_of(old)
        )
        return msgspec.to_builtins(reply) | {SPANS_KEY: ()}, frozenset({(ENTITY, design_id)})
    status = status_after_edit(entry.status) or entry.status
    followers = regenerated(project, entry, result.evaluation)
    updates = [DerivedUpdate(entry, result, derived, status), *followers]
    keys = store_updates(project, updates)
    reply = reply_type(
        design_id=design_id,
        revision=project.revision,
        status=status,
        warnings=warnings_of(result.evaluation),
        spans=tuple(span_dto(u.entry.row.id, u.result) for u in updates),
    )
    followed, changes, corridor = follow_changes(
        project, tuple(span_change(u.entry.row.id, u.result) for u in updates)
    )
    keys |= followed
    return msgspec.to_builtins(reply) | {SPANS_KEY: changes, CORRIDOR_SPANS_KEY: corridor}, frozenset(keys)


@command("design.detach", wire.DesignDetachParams, lambda req: "Detach a parallel track")
def _design_detach(session: Session, project: ProjectState, req: wire.DesignDetachParams) -> CommandOutcome:
    """A derived track made independent: its design is kept bit for bit and only its record is dropped, so it
    can be edited and no longer follows its reference. Undo restores the record."""
    entry = derived_entry_of(project, req.design_id)
    _store_derived(project, entry, entry.design, None, entry.status)
    reply = wire.DesignDetachResult(design_id=req.design_id, revision=project.revision)
    return msgspec.to_builtins(reply), frozenset({(ENTITY, req.design_id)})


# --- the line speed (T-190) -------------------------------------------------------------------------------

MAX_LINE_SPEED_KMH = 400.0
LINE_SPEED_REFUSED_KEY = "design.line_speed_refused"


def _line_speed_of(value: float | None) -> float | None:
    """The line speed to store, or None to clear it. Refused, with its key, at or below 0, above the most a
    design may carry, or when it is not a finite number."""
    if value is None:
        return None
    if not math.isfinite(value) or value <= 0.0 or value > MAX_LINE_SPEED_KMH:
        raise ProtocolError(
            ErrorCode.BAD_PARAMS,
            f"a line speed must be above 0 and at most {MAX_LINE_SPEED_KMH:g} km/h, got {value:g}",
            key=LINE_SPEED_REFUSED_KEY,
            args={"value": value if math.isfinite(value) else str(value), "max": MAX_LINE_SPEED_KMH},
        )
    return float(value)


@command("design.set_line_speed", wire.DesignSetLineSpeedParams, lambda req: "Set the line speed")
def _design_set_line_speed(
    session: Session, project: ProjectState, req: wire.DesignSetLineSpeedParams
) -> CommandOutcome:
    """A design's line speed set or cleared: the design's row keeps it beside the design, so its geometry and
    its content key do not change. The checks read it as the speed of the design (ADR 0021 §5)."""
    entry = entry_of(project, req.design_id)
    speed = _line_speed_of(req.line_speed_kmh)
    reply = wire.DesignSetLineSpeedResult(
        design_id=req.design_id, revision=project.revision, line_speed_kmh=speed
    )
    if speed == entry.line_speed_kmh:
        return msgspec.to_builtins(reply), frozenset()
    store_entry(project, entry, entry.design, entry.status, line_speed_kmh=speed)
    signs = placement_commands.rule_generators().rerun_signs(project, (req.design_id,))  # T-287
    return msgspec.to_builtins(reply), frozenset({(ENTITY, req.design_id), *signs})
