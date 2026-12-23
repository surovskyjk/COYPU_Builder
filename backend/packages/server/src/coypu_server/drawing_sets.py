"""`drawing.generate_set` (T-220, contract 3): a sheet set of a track's drawings from a `drawing_set/1`.

The handler reads on the event loop: the set definition (a built-in name or a held hash), the templates and
the style it names, and the variant's tracks, corridors, junctions, objects, platforms and stages as values
(`drawing_context.set_view`). It awaits the terrain first when the definition has cross-sections, whose
sections stand on the bare ground. The plan (`coypu_drafting.sets.plan_set`) runs on a worker thread. The
command then makes the set and all its sheets, and embeds the set definition, the templates and the style by
hash, as one change set: one history entry, so one undo removes them all. A project changed while the plan ran
is refused with `drawing.set_changed`, so a set is never made from a plan of an older project.

A sheet's number is the numbering's (`start` plus its place); the number as the numbering writes it
(`D-001`) is the sheet's user field `sheet.code`. A detail's parent is written as `"<sheet id>/v1"` once
the parent sheet has its id.

**Codes (T-263, contract 3).** A sheet's code is unique in its variant: when another set of the variant
already uses the numbering's prefix, the new set numbers on after the highest number used with it. `replace`
regenerates a set of the variant in the same command: its sheets are replaced by the new plan's, the set
keeps its id, its title-block values and (unless `name` is given) its name, and its sheets keep their codes
in order (`kept`), the sheets beyond them numbering on after the highest code used.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any, Final

import msgspec

from coypu_document import sheet_rows
from coypu_document.definitions import DefinitionRecord
from coypu_document.design_tables import DesignRow
from coypu_document.recorder import ENTITY, RowKey
from coypu_document.sheet_rows import SheetRecord, SheetRowError, SheetSetRecord
from coypu_drafting import model
from coypu_drafting.definitions import DrawingStyle, SheetTemplate
from coypu_drafting.sets import BUILTIN_SETS, DrawingSet, PlannedSheet, SetPlan, plan_set, with_index
from coypu_io_drawings.fonts import load_font_metrics
from coypu_kernel.messages import MessageError, keyed
from coypu_protocol import messages_drawings as wire
from coypu_protocol.spec import ErrorCode
from coypu_server import commands, handlers
from coypu_server.commands import CommandOutcome, command
from coypu_server.drawing_context import (
    CODE_FIELD,
    SET_DEFINITION,
    SET_KIND,
    SHEET_KIND,
    STYLE_DEFINITION,
    TEMPLATE_DEFINITION,
    builtin_set_record,
    content_key,
    drawing_set_of,
    embed_keys,
    issue_message,
    parsed_of,
    set_view,
    sheet_set_row,
    sheets_of_set,
)
from coypu_server.drawing_tables import index_scoped
from coypu_server.errors import ProtocolError
from coypu_server.message_keys import MESSAGES, refusal
from coypu_server.session import ProjectState, Session
from coypu_server.sheet_commands import _name, _new_row, _resolve, _store, _variant

METHOD: Final = "drawing.generate_set"
SECTION_KINDS: Final = ("cross_sections",)
"""The series whose plan reads the ground (the sections stand on the bare ground of the terrain)."""
NOT_FOUND_KEYS: Final = frozenset({"drawing_set.alignment_unknown", "drawing_set.reference_unknown"})


def _refuse(code: ErrorCode, key: str, **args: Any) -> ProtocolError:
    return refusal(code, keyed(MESSAGES, key, **args))


def _set_record(project: ProjectState, ref: str) -> DefinitionRecord:
    """The `drawing_set/1` a reference names: a built-in name, a held hash, or a built-in's hash."""
    if ref in BUILTIN_SETS:
        record = builtin_set_record(ref)
        if record is not None:
            return record
    held = project.definitions.get(ref)
    if held is not None:
        if held.kind != SET_DEFINITION:
            raise _refuse(
                ErrorCode.BAD_PARAMS,
                "drawing.definition_kind",
                ref=ref,
                expected=SET_DEFINITION,
                actual=held.kind,
            )
        return held
    for name in BUILTIN_SETS:
        record = builtin_set_record(name)
        if record is not None and record.sha256 == ref:
            return record
    raise _refuse(ErrorCode.NOT_FOUND, "drawing.definition_unknown", ref=ref)


class _Resolved:
    """The templates and the style of a set, resolved on the event loop: each reference's record, and its
    parse by hash. It is the plan's `SetDefinitions`."""

    def __init__(self, project: ProjectState, definition: DrawingSet) -> None:
        self.records: dict[str, DefinitionRecord] = {}
        self._refs: dict[tuple[str, str], DefinitionRecord] = {}
        wanted = [(STYLE_DEFINITION, definition.style)]
        wanted += [(TEMPLATE_DEFINITION, series.template) for series in definition.series]
        for kind, ref in wanted:
            if (kind, ref) not in self._refs:
                record = _resolve(project, ref, kind)
                self._refs[(kind, ref)] = record
                self.records[record.sha256] = record

    def template(self, ref: str) -> tuple[str, SheetTemplate]:
        record = self._refs[(TEMPLATE_DEFINITION, ref)]
        parsed = parsed_of(record)
        assert isinstance(parsed, SheetTemplate)
        return record.sha256, parsed

    def style(self, ref: str) -> tuple[str, DrawingStyle]:
        record = self._refs[(STYLE_DEFINITION, ref)]
        parsed = parsed_of(record)
        assert isinstance(parsed, DrawingStyle)
        return record.sha256, parsed


@dataclass(frozen=True)
class _Generate:
    """A planned set, ready for the command: the request, its variant, the set definition's record, the
    plan and the definitions it embeds."""

    req: wire.DrawingGenerateSetParams
    variant_id: str
    set_record: DefinitionRecord
    plan: SetPlan
    records: tuple[DefinitionRecord, ...]
    content: str


def coded_number(code: str, prefix: str) -> int | None:
    """The number of a code the numbering's `prefix` wrote (`D-012` is 12 for `D-`), or None."""
    rest = code[len(prefix) :] if code.startswith(prefix) else ""
    return int(rest) if rest.isascii() and rest.isdigit() else None


def set_numbers(
    project: ProjectState, variant_id: str, prefix: str, start: int, replaced: DesignRow | None
) -> tuple[int, tuple[int, ...]]:
    """Where a new set's numbers start, after the highest number the variant's other sheets use with the
    prefix (`start` when none does), and the numbers a regenerated set's sheets keep, in order."""
    kept: list[int] = []
    if replaced is not None:
        for _row, record in sheets_of_set(project, replaced):
            number = coded_number(record.fields.get(CODE_FIELD, ""), prefix)
            if number is None:
                break
            kept.append(number)
    used = list(kept)
    for row in project.design.values():
        if row.kind != SHEET_KIND or row.variant_id != variant_id:
            continue
        record = sheet_rows.sheet_of(row.data)
        if replaced is not None and record.sheet_set == replaced.id:
            continue
        number = coded_number(record.fields.get(CODE_FIELD, ""), prefix)
        if number is not None:
            used.append(number)
    first = max(start, max(used) + 1) if used else start
    return first, tuple(kept)


def _target_json(target: model.Target) -> dict[str, Any]:
    if isinstance(target, model.AlignmentRange):
        return {
            "kind": "alignment_range",
            "alignment_id": target.alignment_id,
            "s_from": target.s_from,
            "s_to": target.s_to,
        }
    if isinstance(target, model.WorldBox):
        return {"kind": "world_box", "e0": target.e0, "n0": target.n0, "e1": target.e1, "n1": target.n1}
    if isinstance(target, model.Stations):
        return {"kind": "stations", "alignment_id": target.alignment_id, "stations": list(target.stations)}
    return {"kind": "none"}


def viewport_record(viewport: model.Viewport, options: dict[str, Any]) -> sheet_rows.ViewportRecord:
    """A planned viewport as the row holds it, checked by the row reader."""
    orientation: Any = viewport.orientation
    if isinstance(orientation, model.Angle):
        orientation = float(orientation.degrees)
    raw = {
        "id": viewport.id,
        "kind": viewport.kind,
        "rect": list(viewport.rect),
        "scale_n": viewport.scale_n,
        "vertical_n": viewport.vertical_n,
        "target": _target_json(viewport.target),
        "orientation": orientation,
        "layers": list(viewport.layers),
        "statuses": list(viewport.statuses),
        "stage": None
        if viewport.stage is None
        else {"stage_id": viewport.stage.stage_id, "mode": viewport.stage.mode},
        "dimensions": [],
        "label_overrides": {},
        "options": options,
    }
    try:
        return sheet_rows.viewport_of(raw)
    except SheetRowError as exc:
        raise ProtocolError(ErrorCode.BAD_PARAMS, str(exc), key=exc.key, args=exc.message_args) from exc


def _label(req: Any) -> str:
    """The history's label, naming the set (T-263, contract 5)."""
    if isinstance(req, _Generate):
        name = req.plan.name
        verb = "Regenerate" if req.req.replace else "Generate"
    else:
        name = req.name or req.drawing_set
        verb = "Regenerate" if req.replace else "Generate"
    return f"{verb} the drawing set '{name}'"


def _issue_args(args: Any) -> dict[str, str | int | float]:
    return {
        key: value if isinstance(value, (str, int, float)) and not isinstance(value, bool) else str(value)
        for key, value in dict(args).items()
    }


@command(METHOD, wire.DrawingGenerateSetParams, _label)
def _generate(session: Session, project: ProjectState, job: _Generate) -> CommandOutcome:
    if content_key(project, job.variant_id) != job.content:
        raise _refuse(ErrorCode.BAD_PARAMS, "drawing.set_changed")
    plan = job.plan
    name = _name(plan.name, "sheet.set_name")
    keys: set[RowKey] = embed_keys(job.set_record, project)
    replaced = None if job.req.replace is None else sheet_set_row(project, job.req.replace, job.variant_id)
    if replaced is None:
        set_row = _new_row(
            SET_KIND, sheet_rows.sheet_set_text(SheetSetRecord(name=name, fields={})), job.variant_id
        )
    else:
        fields = sheet_rows.sheet_set_of(replaced.data).fields
        set_row = replace(replaced, data=sheet_rows.sheet_set_text(SheetSetRecord(name=name, fields=fields)))
        for old, _record in sheets_of_set(project, replaced):
            project.design.pop(old.id, None)
            keys.add((ENTITY, old.id))
    for record in job.records:
        keys |= embed_keys(record, project)
    keys |= _store(project, set_row)
    rows = [_new_row(SHEET_KIND, "", job.variant_id) for _sheet in plan.sheets]
    for position, (planned, row) in enumerate(zip(plan.sheets, rows, strict=True)):
        record = _sheet_record(set_row.id, position, planned, rows)
        keys |= _store(project, replace(row, data=sheet_rows.sheet_text(record)))
    reply = wire.DrawingGenerateSetResult(
        sheet_set_id=set_row.id,
        sheet_ids=tuple(row.id for row in rows),
        issues=tuple(
            wire.DrawingIssueDTO(
                key=issue.key,
                message=issue_message(issue),
                args=_issue_args(issue.args),
                viewport_id=issue.viewport_id,
            )
            for issue in plan.issues
        ),
    )
    return msgspec.to_builtins(reply), frozenset(keys)


def _sheet_record(set_id: str, position: int, planned: PlannedSheet, rows: list[Any]) -> SheetRecord:
    parents = {viewport_id: (sheet, parent) for viewport_id, sheet, parent in planned.parents}
    viewports = []
    for viewport in planned.viewports:
        options = dict(viewport.options)
        if viewport.id in parents:
            sheet, parent = parents[viewport.id]
            options["parent"] = f"{rows[sheet].id}/{parent}"
        viewports.append(viewport_record(viewport, options))
    return SheetRecord(
        sheet_set=set_id,
        position=position,
        number=planned.number,
        title=planned.title,
        template=planned.template,
        style=planned.style,
        fields={CODE_FIELD: planned.code},
        viewports=tuple(viewports),
        next_viewport=len(viewports) + 1,
    )


def _plan(
    view: Any,
    definition: DrawingSet,
    req: wire.DrawingGenerateSetParams,
    resolved: _Resolved,
    name: str | None,
    numbers: tuple[int, tuple[int, ...]],
) -> SetPlan:
    first, kept = numbers
    return plan_set(
        view,
        definition,
        req.alignment,
        req.s_from,
        req.s_to,
        resolved,
        load_font_metrics(),
        name=name,
        first=first,
        kept=kept,
    )


async def handle_drawing_generate_set(
    session: Session, params: dict[str, Any] | None
) -> handlers.HandlerResult:
    """Reads and resolves on the event loop, plans on a worker thread, then runs the command (see the
    module)."""
    project = handlers._require_project(session)
    req = handlers._convert(params, wire.DrawingGenerateSetParams)
    variant_id = _variant(project, req.variant)
    name = None if req.name is None else _name(req.name, "sheet.set_name")
    entry = project.design_entry(req.alignment)
    if entry is None or entry.row.variant_id != variant_id:
        raise _refuse(ErrorCode.NOT_FOUND, "drawing.set_alignment", id=req.alignment)
    replaced = None
    if req.replace is not None:
        replaced = sheet_set_row(project, req.replace, variant_id)
        if replaced is None:
            raise _refuse(ErrorCode.NOT_FOUND, "sheet.unknown_set", id=req.replace)
        if name is None:
            name = sheet_rows.sheet_set_of(replaced.data).name
    set_record = _set_record(project, req.drawing_set)
    definition = drawing_set_of(set_record.sha256, set_record.text)
    indexed = req.index_sheet
    if indexed is None:
        indexed = replaced is not None and any(
            index_scoped(record) for _row, record in sheets_of_set(project, replaced)
        )
    if indexed:
        style_record = _resolve(project, definition.style, STYLE_DEFINITION)
        definition = with_index(definition, parsed_of(style_record))
    numbering = definition.numbering
    numbers = set_numbers(project, variant_id, numbering.prefix, numbering.start, replaced)
    resolved = _Resolved(project, definition)
    terrain = None
    if any(series.kind in SECTION_KINDS for series in definition.series):
        terrain = await handlers._ensure_terrain(session, project)
        project = handlers._require_project(session)
    view = set_view(project, variant_id, req.alignment, terrain=terrain)
    content = content_key(project, variant_id)
    try:
        plan = await handlers._offload(session, _plan, view, definition, req, resolved, name, numbers)
    except MessageError as exc:
        code = ErrorCode.NOT_FOUND if exc.key in NOT_FOUND_KEYS else ErrorCode.BAD_PARAMS
        raise refusal(code, exc) from None
    project = handlers._require_project(session)
    job = _Generate(req, variant_id, set_record, plan, tuple(resolved.records.values()), content)
    result = commands.run(
        session, project, commands.COMMANDS[METHOD], job, handlers._journal_params(params), handlers._snapshot
    )
    return result, {}
