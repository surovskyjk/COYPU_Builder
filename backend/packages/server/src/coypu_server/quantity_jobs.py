"""The quantity methods (T-211 B, ADR 0027 §1 and §4): `quantities.compute`, a job, and `quantities.get`.

`quantities.compute` takes its facts on the event loop (`quantity_view.snapshot`, with the terrain's bare
ground for the structures), then runs the engine in a worker thread under the request's job: progress per
measure family, and a cancel stops it at the next checkpoint, with nothing cached. Its result is held in the
project by (variant, history position, WBS template hash), so an undo finds the result of the position it
reaches again (ADR 0013 §4). A finished run sends `quantities.updated`.

`quantities.get` answers the grouping of the result at the current history position, or else the newest result
of the variant, marked `stale`. `quantities.compare` (T-212 B) sets two variants' held results side by side,
with the amounts of the active price list when asked. None of the methods changes the document.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import msgspec

from coypu_design.message_keys import MESSAGES
from coypu_design.quantities import engine
from coypu_design.quantities.compare import AmountRow, CompareSum, compare
from coypu_design.quantities.group import GroupSum, group
from coypu_design.quantities.records import (
    CORRIDOR_REASONS,
    REASON_NO_TERRAIN,
    NotMeasured,
    Other,
    Quantity,
    QuantityResult,
    junction_beds,
    rule_totals,
    with_rules,
)
from coypu_design.quantities.rules import MeasureRules
from coypu_design.quantities.split import split
from coypu_kernel.messages import MessageError, keyed
from coypu_protocol import messages_quantities as wire
from coypu_protocol.messages import ErrorCode
from coypu_server import cost_views, handlers, quantity_view, wbs_views
from coypu_server import sections as corridor_sections
from coypu_server.errors import ProtocolError
from coypu_server.message_keys import refusal
from coypu_server.session import ProjectState, Session, check_job, report_progress

RESULTS_KEPT = 8
"""The results a project holds: the newest of its variants and positions, the oldest dropped first."""
HandlerResult = tuple[dict[str, Any], dict[str, Any]]


def _variant(project: ProjectState, requested: str | None) -> str:
    """The variant a request names: the active one, which the facts are taken from. Another variant is
    refused:
    activate it first."""
    active = project.active_variant_id()
    if requested is not None and requested != active:
        exc = keyed(MESSAGES, "quantities.variant_not_active", variant=requested)
        raise ProtocolError(ErrorCode.BAD_PARAMS, exc.message, key=exc.key, args=dict(exc.message_args))
    return active


def _cache_key(project: ProjectState, variant: str | None = None) -> tuple[str, int, str | None]:
    """What a result is held by (ADR 0027 §1): the variant, the history position and the WBS template. The
    variant is the active one unless another is named."""
    name = project.active_variant_id() if variant is None else variant
    return (name, project.history_cursor, wbs_views._active_hash(project))


def _hold(project: ProjectState, key: tuple[str, int, str | None], result: QuantityResult) -> None:
    results = project.quantity_results
    results.pop(key, None)
    results[key] = result
    while len(results) > RESULTS_KEPT:
        results.pop(next(iter(results)))


def _compute_reply(result: QuantityResult, *, cached: bool) -> dict[str, Any]:
    reply = wire.QuantitiesComputeResult(
        variant_id=result.variant_id,
        history_position=result.history_position,
        record_count=len(result.records),
        not_measured_count=len(result.not_measured),
        cached=cached,
        section_hashes=result.section_hashes,
    )
    return msgspec.to_builtins(reply)


def _run(view: quantity_view.DocumentView, variant: str) -> QuantityResult:
    """The engine's run, in a worker thread: its progress and its checkpoints go to the request's job."""
    return engine.compute(view, variant, progress=report_progress, checkpoint=check_job)


async def handle_quantities_compute(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    """The quantity records of the active variant as a job: a result held for this variant, history position
    and WBS template answers at once; else the engine runs in a worker thread on facts taken now."""
    project = handlers._require_project(session)
    req = handlers._convert(params, wire.QuantitiesComputeParams)
    variant = _variant(project, req.variant)
    held = held_now(project)
    if held is not None:
        return _compute_reply(held, cached=True), {}
    heights = await handlers._structure_heights(session, project)
    left_out = without_corridor(project)
    key = _cache_key(project)
    held = held_now(project)  # a command may have run while the terrain was built
    if held is not None:
        return _compute_reply(held, cached=True), {}
    view = quantity_view.snapshot(project, heights)
    result = await handlers._offload(session, _run, view, variant)
    if left_out:
        result = replace(
            result, not_measured=tuple(sorted((*result.not_measured, *left_out), key=lambda item: item.key))
        )
    check_job()
    if session.project is project:
        _hold(project, key, result)
        session.pending_quantities = wire.QuantitiesUpdatedEvent(
            variant_id=result.variant_id, history_position=result.history_position
        )
    return _compute_reply(result, cached=False), {}


def without_corridor(project: ProjectState) -> tuple[NotMeasured, ...]:
    """The active variant's designs with sections and no current corridor, whose layers and earthworks are
    not measured, each with the reason (T-317): a terrain of the project is not available (T-302, keyed
    `<design>/earthworks`), none is built, or the one built is out of date (`<design>/corridor`)."""
    variant = project.active_variant_id()
    found: list[NotMeasured] = []
    for row in project.design.values():
        entry = corridor_sections.entry_in(project, row.id, variant)
        if entry is None or not entry.section_regions:
            continue
        reason = corridor_sections.corridor_reason(project, entry)
        if reason:
            part = "earthworks" if reason == REASON_NO_TERRAIN else "corridor"
            found.append(NotMeasured(f"{row.id}/{part}", row.id, row.kind, reason))
    return tuple(found)


def unmeasured_corridors(project: ProjectState, result: QuantityResult) -> tuple[tuple[str, str], ...]:
    """The designs of a result whose corridor it does not hold (T-317), as (the design's name, the reason),
    by name: what a report and a sheet's table list in place of their quantities."""
    found = []
    for item in result.not_measured:
        if item.reason in CORRIDOR_REASONS:
            entry = project.design_entry(item.entity_id)
            found.append((item.entity_id if entry is None else entry.design.name, item.reason))
    return tuple(sorted(found))


def outgrown(project: ProjectState, held: QuantityResult) -> bool:
    """Whether a result of the current position lacks a corridor that is there by now (T-317): a build changes
    no row, so the history position does not tell. A corridor that is gone does not outgrow a result, which
    measured the same design with it."""
    waited = {item.entity_id for item in held.not_measured if item.reason in CORRIDOR_REASONS}
    if not waited:
        return False
    return not waited <= {item.entity_id for item in without_corridor(project)}


def held_now(project: ProjectState) -> QuantityResult | None:
    """The active variant's result at the current position, unless a corridor has been built since."""
    held = project.quantity_results.get(_cache_key(project))
    return None if held is None or outgrown(project, held) else held


def announce_outgrown(session: Session, project: ProjectState) -> None:
    """After a build: a client that shows a result without this corridor reads it again, marked stale."""
    held = project.quantity_results.get(_cache_key(project))
    if held is not None and outgrown(project, held):
        session.pending_quantities = wire.QuantitiesUpdatedEvent(
            variant_id=held.variant_id, history_position=held.history_position
        )


def _key(text: str) -> Any:
    """A grouping key as the engine takes it: `wbs`, `("wbs", depth)` for `wbs:<depth>`, or the name. A text
    the engine does not know is passed on as it is, and the engine refuses it by name."""
    if text.startswith("wbs:") and text[4:].lstrip("-").isdigit():
        return ("wbs", int(text[4:]))
    return text


def _key_texts(keys: tuple[Any, ...]) -> tuple[str, ...]:
    """The keys as the request names them: `wbs` or `wbs:<depth>`, and the others by name."""
    return tuple(key if isinstance(key, str) else f"{key[0]}:{key[1]}" for key in keys)


def _filters(items: tuple[wire.QuantityFilterDTO, ...]) -> dict[Any, object]:
    found: dict[Any, object] = {}
    for item in items:
        key = _key(item.key)
        if item.station_range is not None:
            found[key] = tuple(item.station_range)
        else:
            found[key] = list(item.values)
    return found


def _split(records: tuple[Quantity, ...], breakpoints: Any) -> tuple[Quantity, ...]:
    if breakpoints is None:
        return records
    return split(records, breakpoints.track, list(breakpoints.stations))


def _record_dto(record: Quantity) -> wire.QuantityRecordDTO:
    return wire.QuantityRecordDTO(
        entity_id=record.entity_id,
        lineage=record.lineage,
        code=record.code,
        dimension=record.dimension,
        value=record.value,
        track_id=record.track_id,
        s_from=record.s_from,
        s_to=record.s_to,
        status=record.status,
        stage_id=record.stage_id,
        wbs_code=record.wbs_code,
        mode=record.mode,
        source=record.source,
        basis=record.basis,
        other=_other_dto(record.other),
        sleepers=record.sleepers,
    )


def _other_dto(items: tuple[Other, ...]) -> tuple[wire.OtherValueDTO, ...]:
    return tuple(wire.OtherValueDTO(basis=item.basis, value=float(item.value)) for item in items)


def rules_dto(rules: MeasureRules) -> wire.MeasureRulesDTO:
    return wire.MeasureRulesDTO(fill_from=rules.fill_from, ballast_sleepers=rules.ballast_sleepers)


def _sum_dto(item: GroupSum) -> wire.QuantityGroupSumDTO:
    return wire.QuantityGroupSumDTO(
        code=item.code,
        dimension=item.dimension,
        value=float(item.value),
        count=int(item.count),
        basis=item.basis,
        other=_other_dto(item.other),
    )


def _not_measured_dto(item: NotMeasured) -> wire.QuantityNotMeasuredDTO:
    return wire.QuantityNotMeasuredDTO(
        key=item.key, entity_id=item.entity_id, kind=item.kind, reason=item.reason, length_m=item.length_m
    )


def _notes(project: ProjectState, variant: str) -> tuple[wire.QuantityNoteDTO, ...]:
    """The second tracks of the active variant's corridors (T-317), beside the volumes that rest on them."""
    if variant != project.active_variant_id():
        return ()
    return tuple(
        wire.QuantityNoteDTO(design, note.key, note.message, dict(note.args))
        for design, note in corridor_sections.second_tracks(project)
    )


def _newest(project: ProjectState, variant: str) -> tuple[QuantityResult | None, bool]:
    """The result of the variant at the current position when held (not stale), else the newest the variant
    holds (stale). A result of an earlier position is answered, marked stale."""
    current = project.quantity_results.get(_cache_key(project, variant))
    if current is not None:
        return current, variant == project.active_variant_id() and outgrown(project, current)
    for key in reversed(list(project.quantity_results)):
        if key[0] == variant:
            return project.quantity_results[key], True
    return None, True


def _read_variant(project: ProjectState, requested: str | None) -> str:
    """The variant a read names: the active one when null, else any variant of the project (NOT_FOUND
    otherwise). A variant that is not active may be read: it answers the result it held."""
    if requested is None:
        return project.active_variant_id()
    handlers._variant_of(project, requested)
    return requested


def handle_quantities_get(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    """The grouping of the newest quantity result of the named variant (see the module). A variant holding no
    result is refused with its key when it is not the active one; the active one is answered empty."""
    project = handlers._require_project(session)
    req = handlers._convert(params, wire.QuantitiesGetParams)
    variant = _read_variant(project, req.variant)
    keys = tuple(_key(text) for text in req.group_by)
    result, stale = _newest(project, variant)
    if result is None and variant != project.active_variant_id():
        exc = keyed(MESSAGES, "quantities.no_result", variant=variant)
        raise ProtocolError(ErrorCode.BAD_PARAMS, exc.message, key=exc.key, args=dict(exc.message_args))
    if result is None:
        empty = wire.QuantitiesGetResult(
            variant_id=variant,
            history_position=None,
            stale=True,
            keys=_key_texts(keys),
            groups=(),
            total=(),
            count=0,
            rules=rules_dto(quantity_view.measure_rules(project)),
            project_rules=rules_dto(quantity_view.measure_rules(project)),
        )
        return msgspec.to_builtins(empty), {}
    try:
        records = _split(result.records, req.breakpoints)
        grouping = group(records, keys, _filters(req.filters), variant_id=variant)
    except MessageError as exc:
        raise ProtocolError(
            ErrorCode.BAD_PARAMS, exc.message, key=exc.key, args=dict(exc.message_args)
        ) from exc
    reply = wire.QuantitiesGetResult(
        variant_id=result.variant_id,
        history_position=result.history_position,
        stale=stale,
        keys=_key_texts(keys),
        groups=tuple(
            wire.QuantityGroupDTO(
                labels=group_.labels,
                sums=tuple(_sum_dto(item) for item in group_.sums),
                count=group_.count,
            )
            for group_ in grouping.groups
        ),
        total=tuple(_sum_dto(item) for item in grouping.total),
        count=grouping.count,
        not_measured=tuple(_not_measured_dto(item) for item in result.not_measured),
        records=tuple(_record_dto(record) for record in records) if req.include_records else (),
        notes=_notes(project, variant),
        rules=rules_dto(result.rules),
        rule_totals=_other_dto(rule_totals(result.records)),
        junction_beds=junction_beds(result.records),
        sleepers=tuple(sorted({record.sleepers for record in result.records if record.sleepers})),
        project_rules=rules_dto(quantity_view.measure_rules(project)),
    )
    return msgspec.to_builtins(reply), {}


def _held(project: ProjectState, variant: str) -> tuple[QuantityResult, bool]:
    """The newest result a variant holds and whether it is stale; refused with `E_NOT_FOUND` and
    `quantities.compare_missing` when it holds none, the active variant included."""
    result, stale = _newest(project, variant)
    if result is None:
        raise refusal(ErrorCode.NOT_FOUND, keyed(MESSAGES, "quantities.compare_missing", variant=variant))
    return result, stale


def _compare_sum_dto(item: CompareSum) -> wire.QuantityCompareSumDTO:
    return wire.QuantityCompareSumDTO(
        code=item.code, dimension=item.dimension, a=item.a, b=item.b, difference=item.difference
    )


def _amount_dto(item: AmountRow) -> wire.QuantityCompareAmountDTO:
    text = cost_views.decimal_text
    return wire.QuantityCompareAmountDTO(
        labels=item.labels,
        code=item.code,
        name=item.name,
        unit=item.unit,
        quantity_a=text(item.quantity_a),
        quantity_b=text(item.quantity_b),
        amount_a=text(item.amount_a),
        amount_b=text(item.amount_b),
        difference=text(item.difference),
    )


def handle_quantities_compare(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    """Two variants' newest held results side by side (T-212 B, ADR 0027 §7): grouped, paired by lineage
    and code, and, with `with_amounts`, priced with the active list. Neither result is computed here."""
    project = handlers._require_project(session)
    req = handlers._convert(params, wire.QuantitiesCompareParams)
    handlers._variant_of(project, req.variant_a)
    handlers._variant_of(project, req.variant_b)
    result_a, stale_a = _held(project, req.variant_a)
    result_b, stale_b = _held(project, req.variant_b)
    rules = quantity_view.measure_rules(project)
    result_a, result_b = with_rules(result_a, rules), with_rules(result_b, rules)
    pricelist = cost_views.active_pricelist(project) if req.with_amounts else None
    keys = tuple(_key(text) for text in req.group_by)
    try:
        found = compare(result_a, result_b, keys, _filters(req.filters), pricelist=pricelist)
    except MessageError as exc:
        raise refusal(ErrorCode.BAD_PARAMS, exc) from exc
    total_a = None if found.estimate_a is None else found.estimate_a.total
    total_b = None if found.estimate_b is None else found.estimate_b.total
    reply = wire.QuantitiesCompareResult(
        variant_a=result_a.variant_id,
        variant_b=result_b.variant_id,
        history_position_a=result_a.history_position,
        history_position_b=result_b.history_position,
        stale=stale_a or stale_b,
        keys=_key_texts(keys),
        groups=tuple(
            wire.QuantityCompareGroupDTO(
                labels=group_.labels,
                sums=tuple(_compare_sum_dto(item) for item in group_.sums),
                rows=tuple(
                    wire.QuantityCompareRowDTO(
                        lineage=row.lineage,
                        code=row.code,
                        dimension=row.dimension,
                        a=row.a,
                        b=row.b,
                        difference=row.difference,
                    )
                    for row in group_.rows
                ),
            )
            for group_ in found.groups
        ),
        total=tuple(_compare_sum_dto(item) for item in found.total),
        amounts=tuple(_amount_dto(item) for item in found.amounts),
        pricelist_hash=None if pricelist is None else pricelist.hash,
        currency=None if pricelist is None else pricelist.currency,
        amount_total_a=None if total_a is None else cost_views.decimal_text(total_a),
        amount_total_b=None if total_b is None else cost_views.decimal_text(total_b),
        amount_total_difference=(
            None if total_a is None or total_b is None else cost_views.decimal_text(total_b - total_a)
        ),
        rules=rules_dto(rules),
    )
    return msgspec.to_builtins(reply), {}
