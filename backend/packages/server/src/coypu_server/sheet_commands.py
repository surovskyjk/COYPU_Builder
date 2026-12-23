"""The sheet commands (T-215 B, contract 15): `sheet_set.create`, `sheet_set.set`, `sheet_set.delete`,
`sheet_set.set_title_block` (T-263), `sheet.create`, `sheet.set`, `sheet.delete`, `sheet.reorder`,
`viewport.add`, `viewport.set`, `viewport.delete` and `drawing.import_definition`.

A sheet's code (`sheet.code`) is unique in its variant (T-263, contract 3): `sheet.create` and `sheet.set`
refuse a code another sheet of the variant has with `sheet.code_taken`.

A sheet set and a sheet are design rows of a variant (`coypu_document.sheet_rows`). Each command changes those
rows and embeds the `definition` rows of the templates and styles it names, and names the row keys it touched,
so `commands.run` records one history entry and an undo restores every row byte for byte. Every refusal is
checked before the project changes: a definition is resolved and embedded only once the command is sure to go
through. A set's sheets have contiguous positions from 0; a change of order rewrites the positions that move.

Each `handle_*` is the feature map's handler: it wraps `handlers.command_handler`, the shared command path.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import replace
from typing import Any

import msgspec

from coypu_document import sheet_rows
from coypu_document.definitions import DefinitionRecord
from coypu_document.design_tables import DesignRow
from coypu_document.recorder import ENTITY, RowKey
from coypu_document.sheet_rows import RevisionRecord, SheetRecord, SheetRowError, SheetSetRecord
from coypu_drafting.definitions import BUILTIN_STYLES, BUILTIN_TEMPLATES
from coypu_kernel.ids import new_id
from coypu_kernel.messages import MessageError, render
from coypu_protocol import messages_drawings as wire
from coypu_protocol.spec import ErrorCode
from coypu_server import handlers
from coypu_server.commands import CommandOutcome, command
from coypu_server.drawing_context import (
    CODE_FIELD,
    SET_KIND,
    SHEET_KIND,
    STYLE_DEFINITION,
    TEMPLATE_DEFINITION,
    builtin_record,
    definition_of,
    embed_keys,
    sheet_of_row,
    sheet_set_row,
    sheets_of_set,
)
from coypu_server.errors import ProtocolError
from coypu_server.message_keys import MESSAGES, refusal
from coypu_server.session import ProjectState, Session

FIELD_KEY = re.compile(r"[a-z][a-z0-9_.]{0,63}")
"""A user field's key: a letter, then letters, digits, `.` or `_`, at most 64 characters."""
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
DATE_FIELD = "sheet.date"
"""The date of issue a set may give its sheets that have no revision row (T-263)."""
CONTROL = re.compile(r"[\x00-\x1f\x7f]")
REV_CHARS = 16
REV_DESCRIPTION_CHARS = 200
REV_BY_CHARS = 80
VIEWPORT_ARGS = frozenset({"sheet_id", "viewport_id", "clear_stage", "clear_vertical"})
"""The members of a `viewport.set` that are not members of the viewport."""


def _refuse(code: ErrorCode, key: str, /, **args: Any) -> ProtocolError:
    """A keyed refusal. Its message may name an argument `key` (`sheet.field_key`) or `code`
    (`sheet.code_taken`), which `keyed` cannot take, so its error is made here (T-263)."""
    return refusal(code, MessageError(key, args, render(MESSAGES, key, args)))


def _shape(exc: SheetRowError) -> ProtocolError:
    return ProtocolError(ErrorCode.BAD_PARAMS, str(exc), key=exc.key, args=exc.message_args)


def _new_row(kind: str, data: str, variant_id: str) -> DesignRow:
    """A new design row: its own lineage, and the status `new` (contract 14)."""
    return DesignRow(
        id=str(new_id()),
        kind=kind,
        parent=None,
        data=data,
        variant_id=variant_id,
        lineage=str(new_id()),
        status="new",
    )


def _store(project: ProjectState, row: DesignRow) -> set[RowKey]:
    project.design[row.id] = row
    return {(ENTITY, row.id)}


def _put(project: ProjectState, row: DesignRow, data: str) -> set[RowKey]:
    """Stores a row with new data; no keys when the data is the same."""
    if row.data == data:
        return set()
    project.design[row.id] = replace(row, data=data)
    return {(ENTITY, row.id)}


def _name(text: str, key: str) -> str:
    name = text.strip()
    if not 1 <= len(name) <= sheet_rows.MAX_NAME_CHARS or CONTROL.search(name):
        raise _refuse(ErrorCode.BAD_PARAMS, key)
    return name


def _title(text: str) -> str:
    title = text.strip()
    if not 1 <= len(title) <= sheet_rows.MAX_TITLE_CHARS or CONTROL.search(title):
        raise _refuse(ErrorCode.BAD_PARAMS, "sheet.title")
    return title


def _fields(values: Mapping[str, str] | None) -> dict[str, str]:
    if values is None:
        return {}
    if len(values) > sheet_rows.MAX_FIELDS:
        raise _refuse(ErrorCode.BAD_PARAMS, "sheet.fields", limit=sheet_rows.MAX_FIELDS)
    checked: dict[str, str] = {}
    for key, value in values.items():
        if FIELD_KEY.fullmatch(key) is None:
            raise _refuse(ErrorCode.BAD_PARAMS, "sheet.field_key", key=key)
        if len(value) > sheet_rows.MAX_FIELD_CHARS or CONTROL.search(value):
            raise _refuse(ErrorCode.BAD_PARAMS, "sheet.field_value", key=key)
        checked[key] = value
    return checked


def _revisions(rows: Sequence[wire.RevisionDTO]) -> tuple[RevisionRecord, ...]:
    if len(rows) > sheet_rows.MAX_REVISIONS:
        raise _refuse(ErrorCode.BAD_PARAMS, "sheet.revision_count", limit=sheet_rows.MAX_REVISIONS)
    checked = []
    for row in rows:
        if (
            not 1 <= len(row.rev) <= REV_CHARS
            or DATE.fullmatch(row.date) is None
            or len(row.description) > REV_DESCRIPTION_CHARS
            or len(row.by) > REV_BY_CHARS
            or CONTROL.search(row.rev + row.description + row.by)
        ):
            raise _refuse(ErrorCode.BAD_PARAMS, "sheet.revision")
        checked.append(RevisionRecord(row.rev, row.date, row.description, row.by))
    return tuple(checked)


def _number(number: int) -> int:
    if not 1 <= number <= sheet_rows.MAX_NUMBER:
        raise _refuse(ErrorCode.BAD_PARAMS, "sheet.number_range", limit=sheet_rows.MAX_NUMBER)
    return number


def _variant(project: ProjectState, variant: str | None) -> str:
    if variant is None:
        return project.active_variant_id()
    if not any(record.id == variant for record in project.variants):
        raise _refuse(ErrorCode.NOT_FOUND, "sheet.unknown_variant", id=variant)
    return variant


def _set(project: ProjectState, set_id: str) -> DesignRow:
    row = project.design.get(set_id)
    if row is None or row.kind != SET_KIND:
        raise _refuse(ErrorCode.NOT_FOUND, "sheet.unknown_set", id=set_id)
    return row


def _sheet(project: ProjectState, sheet_id: str) -> tuple[DesignRow, SheetRecord]:
    found = sheet_of_row(project, sheet_id)
    if found is None:
        raise _refuse(ErrorCode.NOT_FOUND, "sheet.unknown_sheet", id=sheet_id)
    return found


def _resolve(project: ProjectState, ref: str, kind: str) -> DefinitionRecord:
    """The definition a template or style reference names: a built-in name, a held definition's hash, or a
    built-in's hash. Nothing is changed here: the caller embeds the record once the command is sure to run."""
    table = BUILTIN_TEMPLATES if kind == TEMPLATE_DEFINITION else BUILTIN_STYLES
    if ref in table:
        record = builtin_record(kind, ref)
        if record is not None:
            return record
    held = project.definitions.get(ref)
    if held is not None:
        if held.kind != kind:
            raise _refuse(
                ErrorCode.BAD_PARAMS, "drawing.definition_kind", ref=ref, expected=kind, actual=held.kind
            )
        return held
    for name in table:
        record = builtin_record(kind, name)
        if record is not None and record.sha256 == ref:
            return record
    raise _refuse(ErrorCode.NOT_FOUND, "drawing.definition_unknown", ref=ref)


def _ordered(project: ProjectState, set_row: DesignRow) -> list[tuple[DesignRow, SheetRecord]]:
    return sheets_of_set(project, set_row)


def _renumber(project: ProjectState, ordered: Sequence[tuple[DesignRow, SheetRecord]]) -> set[RowKey]:
    """Gives each sheet its place in `ordered` as its position, and stores those that moved."""
    keys: set[RowKey] = set()
    for index, (row, record) in enumerate(ordered):
        if record.position != index:
            keys |= _put(project, row, sheet_rows.sheet_text(replace(record, position=index)))
    return keys


def _plain(value: Any) -> dict[str, Any]:
    """A wire struct as the JSON object a sheet row holds: tuples are lists, as the row reader reads them."""
    return msgspec.json.decode(msgspec.json.encode(value))


def _viewport_of(raw: dict[str, Any]) -> sheet_rows.ViewportRecord:
    try:
        return sheet_rows.viewport_of(raw)
    except SheetRowError as exc:
        raise _shape(exc) from exc


def _marks(marks: tuple[wire.MarkDTO, ...]) -> tuple[sheet_rows.MarkRecord, ...]:
    try:
        return sheet_rows.marks_of(json.loads(msgspec.json.encode(marks)))
    except SheetRowError as exc:
        raise _shape(exc) from exc


def _number_taken(project: ProjectState, row: DesignRow, number: int) -> bool:
    """Whether another sheet of this sheet's set has the number."""
    record = sheet_rows.sheet_of(row.data)
    set_row = sheet_set_row(project, record.sheet_set, row.variant_id)
    if set_row is None:
        return False
    return any(
        other.number == number for other_row, other in _ordered(project, set_row) if other_row.id != row.id
    )


def _code_taken(project: ProjectState, variant_id: str, code: str, sheet_id: str | None) -> bool:
    """Whether a sheet of the variant other than `sheet_id` has the code."""
    if not code.strip():
        return False
    for row in project.design.values():
        if row.kind == SHEET_KIND and row.variant_id == variant_id and row.id != sheet_id:
            if sheet_rows.sheet_of(row.data).fields.get(CODE_FIELD, "").strip() == code.strip():
                return True
    return False


def _check_code(
    project: ProjectState, variant_id: str, fields: Mapping[str, str], sheet_id: str | None
) -> None:
    code = fields.get(CODE_FIELD, "")
    if _code_taken(project, variant_id, code, sheet_id):
        raise _refuse(ErrorCode.BAD_PARAMS, "sheet.code_taken", code=code.strip())


def _title_block(current: Mapping[str, str], given: Mapping[str, str]) -> dict[str, str]:
    """A set's title-block values with `given` applied: a value set, an empty one cleared (see the wire)."""
    if CODE_FIELD in given:
        raise _refuse(ErrorCode.BAD_PARAMS, "sheet_set.title_block_code")
    merged = dict(current)
    for key, value in _fields(given).items():
        if value.strip():
            merged[key] = value.strip()
        else:
            merged.pop(key, None)
    date = merged.get(DATE_FIELD)
    if date is not None and DATE.fullmatch(date) is None:
        raise _refuse(ErrorCode.BAD_PARAMS, "sheet_set.title_block_date", value=date)
    return _fields(merged)


# --- sheet sets ----------------------------------------------------------------------------------


@command("sheet_set.create", wire.SheetSetCreateParams, lambda req: f"Add a sheet set '{req.name.strip()}'")
def _sheet_set_create(
    session: Session, project: ProjectState, req: wire.SheetSetCreateParams
) -> CommandOutcome:
    variant_id = _variant(project, req.variant)
    record = SheetSetRecord(name=_name(req.name, "sheet.set_name"), fields=_fields(req.fields))
    row = _new_row(SET_KIND, sheet_rows.sheet_set_text(record), variant_id)
    keys = _store(project, row)
    return msgspec.to_builtins(wire.SheetSetIdResult(sheet_set_id=row.id)), frozenset(keys)


@command("sheet_set.set", wire.SheetSetSetParams, lambda req: "Change a sheet set")
def _sheet_set_set(session: Session, project: ProjectState, req: wire.SheetSetSetParams) -> CommandOutcome:
    row = _set(project, req.sheet_set_id)
    current = sheet_rows.sheet_set_of(row.data)
    name = current.name if req.name is None else _name(req.name, "sheet.set_name")
    fields = current.fields if req.fields is None else _fields(req.fields)
    keys = _put(project, row, sheet_rows.sheet_set_text(SheetSetRecord(name=name, fields=fields)))
    return msgspec.to_builtins(wire.SheetSetIdResult(sheet_set_id=row.id)), frozenset(keys)


@command(
    "sheet_set.set_title_block", wire.SheetSetTitleBlockParams, lambda req: "Fill a sheet set's title block"
)
def _sheet_set_title_block(
    session: Session, project: ProjectState, req: wire.SheetSetTitleBlockParams
) -> CommandOutcome:
    row = _set(project, req.sheet_set_id)
    current = sheet_rows.sheet_set_of(row.data)
    fields = _title_block(current.fields, req.title_block)
    keys = _put(project, row, sheet_rows.sheet_set_text(SheetSetRecord(name=current.name, fields=fields)))
    return msgspec.to_builtins(wire.SheetSetIdResult(sheet_set_id=row.id)), frozenset(keys)


@command("sheet_set.delete", wire.SheetSetDeleteParams, lambda req: "Delete a sheet set")
def _sheet_set_delete(
    session: Session, project: ProjectState, req: wire.SheetSetDeleteParams
) -> CommandOutcome:
    row = _set(project, req.sheet_set_id)
    members = [member for member, _record in _ordered(project, row)]
    keys: set[RowKey] = set()
    for gone in [*members, row]:
        project.design.pop(gone.id, None)
        keys.add((ENTITY, gone.id))
    reply = wire.SheetSetDeleteResult(sheet_set_id=row.id, sheets=len(members))
    return msgspec.to_builtins(reply), frozenset(keys)


# --- sheets --------------------------------------------------------------------------------------


@command("sheet.create", wire.SheetCreateParams, lambda req: f"Add a sheet '{req.title.strip()}'")
def _sheet_create(session: Session, project: ProjectState, req: wire.SheetCreateParams) -> CommandOutcome:
    set_row = _set(project, req.sheet_set_id)
    members = _ordered(project, set_row)
    title = _title(req.title)
    template = _resolve(project, req.template, TEMPLATE_DEFINITION)
    style = _resolve(project, req.style, STYLE_DEFINITION)
    taken = {record.number for _row, record in members}
    number = max(taken, default=0) + 1 if req.number is None else _number(req.number)
    if number in taken:
        raise _refuse(ErrorCode.BAD_PARAMS, "sheet.number_taken", number=number)
    if req.position is None:
        position = len(members)
    elif 0 <= req.position <= len(members):
        position = req.position
    else:
        raise _refuse(ErrorCode.BAD_PARAMS, "sheet.position", position=req.position, last=len(members))
    fields = _fields(req.fields)
    _check_code(project, set_row.variant_id, fields, None)
    record = SheetRecord(
        sheet_set=set_row.id,
        position=position,
        number=number,
        title=title,
        template=template.sha256,
        style=style.sha256,
        fields=fields,
    )
    row = _new_row(SHEET_KIND, sheet_rows.sheet_text(record), set_row.variant_id)
    keys = embed_keys(template, project) | embed_keys(style, project)
    keys |= _store(project, row)
    keys |= _renumber(project, [*members[:position], (row, record), *members[position:]])
    reply = wire.SheetIdResult(sheet_id=row.id, number=number)
    return msgspec.to_builtins(reply), frozenset(keys)


@command("sheet.set", wire.SheetUpdateParams, lambda req: "Change a sheet")
def _sheet_update(session: Session, project: ProjectState, req: wire.SheetUpdateParams) -> CommandOutcome:
    row, record = _sheet(project, req.sheet_id)
    title = record.title if req.title is None else _title(req.title)
    number = record.number if req.number is None else _number(req.number)
    if number != record.number and _number_taken(project, row, number):
        raise _refuse(ErrorCode.BAD_PARAMS, "sheet.number_taken", number=number)
    template = None if req.template is None else _resolve(project, req.template, TEMPLATE_DEFINITION)
    style = None if req.style is None else _resolve(project, req.style, STYLE_DEFINITION)
    fields = record.fields if req.fields is None else _fields(req.fields)
    if fields.get(CODE_FIELD, "") != record.fields.get(CODE_FIELD, ""):  # a set made before T-263 may repeat
        _check_code(project, row.variant_id, fields, row.id)
    revisions = record.revisions if req.revisions is None else _revisions(req.revisions)
    keys: set[RowKey] = set()
    for chosen in (template, style):
        if chosen is not None:
            keys |= embed_keys(chosen, project)
    updated = replace(
        record,
        title=title,
        number=number,
        template=record.template if template is None else template.sha256,
        style=record.style if style is None else style.sha256,
        fields=fields,
        revisions=revisions,
        marks=record.marks if req.marks is None else _marks(req.marks),
    )
    keys |= _put(project, row, sheet_rows.sheet_text(updated))
    reply = wire.SheetIdResult(sheet_id=row.id, number=number)
    return msgspec.to_builtins(reply), frozenset(keys)


@command("sheet.delete", wire.SheetIdParams, lambda req: "Delete a sheet")
def _sheet_delete(session: Session, project: ProjectState, req: wire.SheetIdParams) -> CommandOutcome:
    row, record = _sheet(project, req.sheet_id)
    keys: set[RowKey] = {(ENTITY, row.id)}
    project.design.pop(row.id, None)
    set_row = sheet_set_row(project, record.sheet_set, row.variant_id)
    if set_row is not None:
        rest = [item for item in _ordered(project, set_row) if item[0].id != row.id]
        keys |= _renumber(project, rest)
    return msgspec.to_builtins(wire.SheetIdResult(sheet_id=row.id)), frozenset(keys)


@command("sheet.reorder", wire.SheetReorderParams, lambda req: "Reorder the sheets of a set")
def _sheet_reorder(session: Session, project: ProjectState, req: wire.SheetReorderParams) -> CommandOutcome:
    set_row = _set(project, req.sheet_set_id)
    members = {row.id: (row, record) for row, record in _ordered(project, set_row)}
    if len(set(req.sheet_ids)) != len(req.sheet_ids) or set(req.sheet_ids) != set(members):
        raise _refuse(ErrorCode.BAD_PARAMS, "sheet.reorder_set")
    keys = _renumber(project, [members[sheet_id] for sheet_id in req.sheet_ids])
    reply = wire.SheetReorderResult(sheet_set_id=set_row.id, sheet_ids=tuple(req.sheet_ids))
    return msgspec.to_builtins(reply), frozenset(keys)


# --- viewports -----------------------------------------------------------------------------------


@command("viewport.add", wire.ViewportAddParams, lambda req: "Add a viewport")
def _viewport_add(session: Session, project: ProjectState, req: wire.ViewportAddParams) -> CommandOutcome:
    row, record = _sheet(project, req.sheet_id)
    if len(record.viewports) >= sheet_rows.MAX_VIEWPORTS:
        raise _refuse(ErrorCode.BAD_PARAMS, "sheet.viewport_limit", limit=sheet_rows.MAX_VIEWPORTS)
    viewport_id = f"v{record.next_viewport}"
    raw = _plain(req.viewport)
    raw["id"] = viewport_id
    viewport = _viewport_of(raw)
    updated = replace(
        record,
        viewports=(*record.viewports, viewport),
        next_viewport=record.next_viewport + 1,
    )
    keys = _put(project, row, sheet_rows.sheet_text(updated))
    reply = wire.ViewportIdResult(sheet_id=row.id, viewport_id=viewport_id)
    return msgspec.to_builtins(reply), frozenset(keys)


@command("viewport.set", wire.ViewportSetParams, lambda req: "Change a viewport")
def _viewport_set(session: Session, project: ProjectState, req: wire.ViewportSetParams) -> CommandOutcome:
    row, record = _sheet(project, req.sheet_id)
    current = record.viewport(req.viewport_id)
    if current is None:
        raise _refuse(ErrorCode.NOT_FOUND, "sheet.unknown_viewport", id=req.viewport_id)
    raw = sheet_rows.viewport_json(current)
    for key, value in _plain(req).items():
        if value is not None and key not in VIEWPORT_ARGS:
            raw[key] = value
    if req.clear_stage:
        raw["stage"] = None
    if req.clear_vertical:
        raw["vertical_n"] = None
    raw["id"] = current.id
    updated = replace(
        record,
        viewports=tuple(_viewport_of(raw) if item.id == current.id else item for item in record.viewports),
    )
    keys = _put(project, row, sheet_rows.sheet_text(updated))
    reply = wire.ViewportIdResult(sheet_id=row.id, viewport_id=current.id)
    return msgspec.to_builtins(reply), frozenset(keys)


@command("viewport.delete", wire.ViewportDeleteParams, lambda req: "Delete a viewport")
def _viewport_delete(
    session: Session, project: ProjectState, req: wire.ViewportDeleteParams
) -> CommandOutcome:
    row, record = _sheet(project, req.sheet_id)
    if record.viewport(req.viewport_id) is None:
        raise _refuse(ErrorCode.NOT_FOUND, "sheet.unknown_viewport", id=req.viewport_id)
    updated = replace(
        record,
        viewports=tuple(item for item in record.viewports if item.id != req.viewport_id),
    )
    keys = _put(project, row, sheet_rows.sheet_text(updated))
    reply = wire.ViewportIdResult(sheet_id=row.id, viewport_id=req.viewport_id)
    return msgspec.to_builtins(reply), frozenset(keys)


# --- definitions ---------------------------------------------------------------------------------


def _builtin_digests() -> frozenset[str]:
    """The digests of every built-in template and style of the catalogue."""
    found = [builtin_record(TEMPLATE_DEFINITION, name) for name in BUILTIN_TEMPLATES]
    found += [builtin_record(STYLE_DEFINITION, name) for name in BUILTIN_STYLES]
    return frozenset(record.sha256 for record in found if record is not None)


@command("drawing.import_definition", wire.DrawingImportParams, lambda req: "Import a drawing definition")
def _drawing_import(session: Session, project: ProjectState, req: wire.DrawingImportParams) -> CommandOutcome:
    record = definition_of(req.text)
    keys = embed_keys(record, project)
    reply = wire.DrawingImportResult(
        hash=record.sha256,
        kind=record.kind,
        name=record.name,
        builtin=record.sha256 in _builtin_digests(),
    )
    return msgspec.to_builtins(reply), frozenset(keys)


def _command_handler(method: str) -> Any:
    """The feature map's handler of a command: the shared command path of `handlers.command_handler`."""

    def handle(session: Session, params: dict[str, Any] | None) -> Any:
        return handlers.command_handler(method)(session, params)

    return handle


handle_sheet_set_create = _command_handler("sheet_set.create")
handle_sheet_set_set = _command_handler("sheet_set.set")
handle_sheet_set_delete = _command_handler("sheet_set.delete")
handle_sheet_set_title_block = _command_handler("sheet_set.set_title_block")
handle_sheet_create = _command_handler("sheet.create")
handle_sheet_set = _command_handler("sheet.set")
handle_sheet_delete = _command_handler("sheet.delete")
handle_sheet_reorder = _command_handler("sheet.reorder")
handle_viewport_add = _command_handler("viewport.add")
handle_viewport_set = _command_handler("viewport.set")
handle_viewport_delete = _command_handler("viewport.delete")
handle_drawing_import_definition = _command_handler("drawing.import_definition")
