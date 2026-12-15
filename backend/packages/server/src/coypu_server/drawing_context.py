"""The server's side of the drawings (T-215 B, ADR 0023 §1 and §2): the sheet rows as drafting types, the
view a
composition reads, the definitions by hash, and the keys a composition is cached by (contract 17).

`prepare` reads the document on the event loop and returns everything a composition needs as values, so the
composition itself runs on a worker thread with no reference to the live project. The rows a composition reads
are copied into those values (the viewports, the set's sheets, the chainage breaks of the designs its
viewports
name), so an edit made meanwhile cannot change a composition half way.
"""

from __future__ import annotations

import functools
import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Final

from coypu_document import sheet_rows
from coypu_document.definitions import DefinitionRecord, record_of
from coypu_document.design_tables import DesignRow
from coypu_document.recorder import DEFINITION, RowKey
from coypu_document.sheet_rows import SheetRecord, SheetSetRecord
from coypu_drafting import model
from coypu_drafting.definitions import (
    BUILTIN_STYLES,
    BUILTIN_TEMPLATES,
    DrawingDefinitionError,
    DrawingDefinitions,
    DrawingStyle,
    SheetTemplate,
    load_drawing_style,
    load_sheet_template,
)
from coypu_drafting.view import SetLayout, SheetInfo, ViewportInfo
from coypu_io_drawings.catalogue import builtin_definitions, read_catalogue
from coypu_kernel.messages import keyed
from coypu_params.errors import DefinitionError
from coypu_params.loader import load
from coypu_protocol.spec import ErrorCode
from coypu_server.errors import ProtocolError
from coypu_server.message_keys import MESSAGES, refusal
from coypu_server.session import ProjectState

SHEET_KIND: Final = sheet_rows.SHEET_KIND
SET_KIND: Final = sheet_rows.SHEET_SET_KIND
SHEET_KINDS: Final = sheet_rows.SHEET_KINDS
TEMPLATE_DEFINITION: Final = "sheet"
STYLE_DEFINITION: Final = "drawing_style"
SET_DEFINITION: Final = "drawing_set"
DEFINITION_VERSION: Final = "1"
MAX_SET_NAME: Final = 200

CompositionKey = tuple[str, str, str, str, str, str]


def canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def digest_of(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _refuse(code: ErrorCode, key: str, **args: Any) -> ProtocolError:
    return refusal(code, keyed(MESSAGES, key, **args))


# --- definitions ---------------------------------------------------------------------------------


@functools.lru_cache(maxsize=1)
def builtins() -> DrawingDefinitions:
    """The built-in templates and styles, parsed once per process (ADR 0023 §2)."""
    return builtin_definitions()


@functools.lru_cache(maxsize=256)
def _parsed(kind: str, digest: str, text: str) -> SheetTemplate | DrawingStyle:
    """A held definition, parsed once: its text is the one its digest names, so the parse is kept by
    digest."""
    source = f"{kind} {digest[:12]}"
    if kind == TEMPLATE_DEFINITION:
        return load_sheet_template(text, source=source)
    return load_drawing_style(text, source=source)


def parsed_of(record: DefinitionRecord) -> SheetTemplate | DrawingStyle:
    """A sheet template or a drawing style, parsed from its record (once per digest)."""
    return _parsed(record.kind, record.sha256, record.text)


class SheetDefinitions:
    """The sheet templates and drawing styles a composition reads, by SHA-256: the project's held ones, else
    the
    built-in ones. It is the `DrawingDefinitions` a composer reads (`template` and `style`)."""

    def __init__(self, held: Mapping[str, DefinitionRecord]) -> None:
        self._held = held

    def _get(self, kind: str, digest: str) -> SheetTemplate | DrawingStyle:
        record = self._held.get(digest)
        if record is not None and record.kind == kind:
            return _parsed(kind, digest, record.text)
        builtin = builtins()
        return builtin.template(digest) if kind == TEMPLATE_DEFINITION else builtin.style(digest)

    def template(self, digest: str) -> SheetTemplate:
        found = self._get(TEMPLATE_DEFINITION, digest)
        assert isinstance(found, SheetTemplate)
        return found

    def style(self, digest: str) -> DrawingStyle:
        found = self._get(STYLE_DEFINITION, digest)
        assert isinstance(found, DrawingStyle)
        return found

    def has(self, kind: str, digest: str) -> bool:
        record = self._held.get(digest)
        if record is not None and record.kind == kind:
            return True
        return digest in _builtin_digests(kind)


@functools.lru_cache(maxsize=2)
def _builtin_digests(kind: str) -> frozenset[str]:
    names = BUILTIN_TEMPLATES if kind == TEMPLATE_DEFINITION else BUILTIN_STYLES
    return frozenset(builtins().builtin[name] for name in names)


@functools.cache
def builtin_record(kind: str, name: str) -> DefinitionRecord | None:
    """The record of a built-in name (`a1_landscape`, `neutral`, ...) of `kind`, with its text; None when no
    built-in has that name."""
    table = BUILTIN_TEMPLATES if kind == TEMPLATE_DEFINITION else BUILTIN_STYLES
    filename = table.get(name)
    if filename is None:
        return None
    text = read_catalogue(filename)
    parsed = _parsed(kind, builtins().builtin[name], text)
    return record_of(kind, parsed.name, DEFINITION_VERSION, text)


def definition_of(text: str) -> DefinitionRecord:
    """The record of an imported definition of one of the three kinds, read by its `schema`. A refusal is the
    loader's keyed sentence with its line and column (ADR 0019)."""
    try:
        definition = load(text, source="the imported definition")
        kind = definition.schema.kind
        if kind == TEMPLATE_DEFINITION:
            parsed = load_sheet_template(text, source="the imported definition")
            return record_of(kind, parsed.name, DEFINITION_VERSION, text)
        if kind == STYLE_DEFINITION:
            parsed_style = load_drawing_style(text, source="the imported definition")
            return record_of(kind, parsed_style.name, DEFINITION_VERSION, text)
        if kind == SET_DEFINITION:
            return _set_definition(definition, text)
    except DrawingDefinitionError as exc:
        raise ProtocolError(
            ErrorCode.BAD_PARAMS,
            str(exc),
            key=exc.key,
            args={**exc.message_args, "line": exc.line, "column": exc.column},
        ) from exc
    except DefinitionError as exc:
        raise _refuse(
            ErrorCode.BAD_PARAMS,
            "drawing.definition",
            line=exc.line,
            column=exc.column,
            message=exc.message,
        ) from exc
    raise _refuse(
        ErrorCode.BAD_PARAMS, "drawing.definition_schema", schema=f"coypu/{kind}/{definition.schema.major}"
    )


def _set_definition(definition: Any, text: str) -> DefinitionRecord:
    """A `drawing_set/1` file: the schema, and a name. Its layout is checked when T-220 reads it."""
    if definition.schema.major != 1:
        raise _refuse(
            ErrorCode.BAD_PARAMS,
            "drawing.definition_schema",
            schema=f"coypu/{SET_DEFINITION}/{definition.schema.major}",
        )
    name = definition.data.get("name")
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= MAX_SET_NAME:
        raise _refuse(ErrorCode.BAD_PARAMS, "drawing.set_name")
    return record_of(SET_DEFINITION, name.strip(), DEFINITION_VERSION, text)


def held_definition(project: ProjectState, digest: str, kind: str) -> DefinitionRecord | None:
    """The definition the project holds under `digest`, when it is of `kind`."""
    record = project.definitions.get(digest)
    return record if record is not None and record.kind == kind else None


def embed_keys(record: DefinitionRecord, project: ProjectState) -> set[RowKey]:
    """Embeds `record` in the project's definitions when its digest is new, and gives the row key it
    writes."""
    if record.sha256 in project.definitions:
        return set()
    project.definitions[record.sha256] = record
    return {(DEFINITION, record.sha256)}


# --- rows as drafting types ----------------------------------------------------------------------


def _target(target: sheet_rows.TargetRecord) -> model.Target:
    if isinstance(target, sheet_rows.RangeTarget):
        return model.AlignmentRange(target.alignment_id, target.s_from, target.s_to)
    if isinstance(target, sheet_rows.BoxTarget):
        return model.WorldBox(target.e0, target.n0, target.e1, target.n1)
    if isinstance(target, sheet_rows.StationsTarget):
        return model.Stations(target.alignment_id, target.stations)
    return model.NoTarget()


def _anchor(anchor: sheet_rows.AnchorRecord) -> model.Anchor:
    if isinstance(anchor, sheet_rows.TrackAnchor):
        return model.TrackPoint(anchor.track_id, anchor.s, anchor.y, anchor.h)
    return model.WorldPoint(anchor.e, anchor.n, anchor.h)


def viewport_model(viewport: sheet_rows.ViewportRecord) -> model.Viewport:
    orientation: Any = viewport.orientation
    if not isinstance(orientation, str):
        orientation = model.Angle(float(orientation))
    stage = None
    if viewport.stage is not None:
        stage = model.StageFilter(viewport.stage.stage_id, viewport.stage.mode)
    return model.Viewport(
        id=viewport.id,
        kind=viewport.kind,
        rect=viewport.rect,
        scale_n=viewport.scale_n,
        vertical_n=viewport.vertical_n,
        target=_target(viewport.target),
        orientation=orientation,
        layers=viewport.layers,
        statuses=viewport.statuses,
        stage=stage,
        dimensions=tuple(
            model.Dimension(
                id=item.id,
                kind=item.kind,
                points=tuple(_anchor(point) for point in item.points),
                offset_mm=item.offset_mm,
                text=item.text,
            )
            for item in viewport.dimensions
        ),
        label_overrides={
            key: model.LabelOverride(
                offset_mm=item.offset_mm, rotation_rad=item.rotation_rad, hidden=item.hidden
            )
            for key, item in viewport.label_overrides
        },
        options=dict(viewport.options),
    )


def sheet_model(row: DesignRow, record: SheetRecord) -> model.Sheet:
    return model.Sheet(
        id=row.id,
        sheet_set_id=record.sheet_set,
        variant_id=row.variant_id,
        number=record.number,
        title=record.title,
        template=record.template,
        style=record.style,
        fields=dict(record.fields),
        revisions=tuple(
            model.RevisionRow(item.rev, item.date, item.description, item.by) for item in record.revisions
        ),
        viewports=tuple(viewport_model(viewport) for viewport in record.viewports),
    )


def _info_target(target: sheet_rows.TargetRecord) -> tuple[str | None, tuple[float, float] | None]:
    if isinstance(target, sheet_rows.RangeTarget):
        return target.alignment_id, (target.s_from, target.s_to)
    if isinstance(target, sheet_rows.StationsTarget):
        return target.alignment_id, None
    return None, None


# --- the rows of a variant -----------------------------------------------------------------------


def sheet_sets_of(project: ProjectState, variant_id: str) -> list[tuple[DesignRow, SheetSetRecord]]:
    """The sheet sets of a variant, by id."""
    found = [
        (row, sheet_rows.sheet_set_of(row.data))
        for _row_id, row in sorted(project.design.items())
        if row.kind == SET_KIND and row.variant_id == variant_id
    ]
    return found


def sheets_of_set(project: ProjectState, set_row: DesignRow) -> list[tuple[DesignRow, SheetRecord]]:
    """The sheets of a set in their order: by position, then by id."""
    found = [
        (row, sheet_rows.sheet_of(row.data))
        for _row_id, row in sorted(project.design.items())
        if row.kind == SHEET_KIND and row.variant_id == set_row.variant_id
    ]
    members = [item for item in found if item[1].sheet_set == set_row.id]
    return sorted(members, key=lambda item: (item[1].position, item[0].id))


def set_layout(project: ProjectState, set_row: DesignRow, record: SheetSetRecord) -> SetLayout:
    """The set as a composition reads it (`DrawingView.set_layout`): its name, its fields and its sheets."""
    sheets = []
    for index, (row, sheet) in enumerate(sheets_of_set(project, set_row), start=1):
        viewports = []
        for viewport in sheet.viewports:
            alignment_id, span = _info_target(viewport.target)
            viewports.append(ViewportInfo(viewport.id, viewport.kind, alignment_id, span))
        sheets.append(
            SheetInfo(
                id=row.id,
                number=sheet.number,
                title=sheet.title,
                index=index,
                viewports=tuple(viewports),
            )
        )
    return SetLayout(
        sheet_set_id=set_row.id,
        name=record.name,
        fields=dict(record.fields),
        sheets=tuple(sheets),
    )


def layout_digest(layout: SetLayout) -> str:
    """The digest of a set layout: every member a composition reads from it (contract 17)."""
    plain = {
        "name": layout.name,
        "fields": dict(sorted(layout.fields.items())),
        "sheets": [
            {
                "id": info.id,
                "number": info.number,
                "title": info.title,
                "index": info.index,
                "viewports": [[v.id, v.kind, v.alignment_id, v.range] for v in info.viewports],
            }
            for info in layout.sheets
        ],
    }
    return digest_of(canonical(plain))


def _rows_digest(project: ProjectState, variant_id: str) -> str:
    """The digest of the variant's design rows other than sheet sets and sheets: each row's id and the digest
    of its data, with the columns a composition reads (status, stage, layer, WBS node, provenance,
    properties)."""
    rows = []
    for row in project.design.values():
        if row.variant_id != variant_id or row.kind in SHEET_KINDS:
            continue
        rows.append(
            [
                row.id,
                row.kind,
                digest_of(row.data),
                row.status,
                row.stage_id,
                row.layer,
                row.wbs_id,
                row.provenance,
                None if row.props is None else digest_of(row.props),
            ]
        )
    rows.sort(key=lambda item: item[0])
    return digest_of(canonical(rows))


def content_key(project: ProjectState, variant_id: str) -> str:
    """The content key of a variant (contract 17): its rows, its names and the terrain and context revisions.
    The
    rows' digest is memoised per history position; the rest is read now."""
    rows = project.drawings.rows_digest(
        (project.history_cursor, project.cursor_revision),
        variant_id,
        lambda: _rows_digest(project, variant_id),
    )
    names = {record.id: record.name for record in project.variants}
    return digest_of(
        canonical(
            {
                "variant": variant_id,
                "variant_name": names.get(variant_id, ""),
                "project": project.name,
                "rows": rows,
                "terrain": project.terrain.revision,
                "context": repr(project.context.fingerprint),
            }
        )
    )


def composition_key(row: DesignRow, record: SheetRecord, layout: SetLayout, content: str) -> CompositionKey:
    """The key a composition of `row` is cached by (contract 17)."""
    return (row.id, digest_of(row.data), record.template, record.style, layout_digest(layout), content)


# --- the view a composition reads ----------------------------------------------------------------


class SnapshotView:
    """What a composition reads (`coypu_drafting.view.DrawingView`), as values taken on the event loop."""

    def __init__(
        self,
        project_name: str,
        variant_name: str,
        layout: SetLayout,
        breaks: Mapping[str, tuple[float, ...]],
    ) -> None:
        self._project_name = project_name
        self._variant_name = variant_name
        self._layout = layout
        self._breaks = dict(breaks)

    def project_fields(self) -> Mapping[str, str]:
        return {"project.name": self._project_name}

    def variant_fields(self, variant_id: str) -> Mapping[str, str]:
        return {"variant.name": self._variant_name}

    def set_layout(self, sheet_set_id: str) -> SetLayout:
        return self._layout

    def chainage_breaks(self, alignment_id: str) -> tuple[float, ...]:
        return self._breaks.get(alignment_id, ())


def _breaks_of(project: ProjectState, alignment_ids: frozenset[str]) -> dict[str, tuple[float, ...]]:
    found: dict[str, tuple[float, ...]] = {}
    for alignment_id in sorted(alignment_ids):
        entry = project.design_entry(alignment_id)
        if entry is not None:
            found[alignment_id] = tuple(float(item.station) for item in entry.design.chainage_breaks)
    return found


TARGET_MISSING: Final = "drawing.target_missing"


@dataclass(frozen=True, eq=False)
class Prepared:
    """A composition's inputs as values: the sheet, its set's view, its definitions and the keys it is
    cached by."""

    sheet_id: str
    key: CompositionKey
    sheet: model.Sheet
    view: SnapshotView
    definitions: SheetDefinitions
    variant_id: str
    missing: tuple[model.DrawingIssue, ...] = ()


def prepare(project: ProjectState, sheet_id: str) -> Prepared:
    """Reads a sheet and everything it is composed from, on the event loop (ADR 0003)."""
    found = sheet_of_row(project, sheet_id)
    if found is None:
        raise _refuse(ErrorCode.NOT_FOUND, "sheet.unknown_sheet", id=sheet_id)
    row, record = found
    set_row = project.design.get(record.sheet_set)
    if set_row is None or set_row.kind != SET_KIND or set_row.variant_id != row.variant_id:
        raise _refuse(ErrorCode.NOT_FOUND, "sheet.unknown_set", id=record.sheet_set)
    set_record = sheet_rows.sheet_set_of(set_row.data)
    layout = set_layout(project, set_row, set_record)
    content = content_key(project, row.variant_id)
    definitions = SheetDefinitions(project.definitions)
    for kind, digest in ((TEMPLATE_DEFINITION, record.template), (STYLE_DEFINITION, record.style)):
        if not definitions.has(kind, digest):
            raise _refuse(ErrorCode.NOT_FOUND, "drawing.definition_unknown", ref=digest)
    view = SnapshotView(
        project.name,
        _variant_name(project, row.variant_id),
        layout,
        _breaks_of(project, sheet_rows.alignment_ids(record)),
    )
    key = composition_key(row, record, layout, content)
    return Prepared(
        sheet_id=row.id,
        key=key,
        sheet=sheet_model(row, record),
        view=view,
        definitions=definitions,
        variant_id=row.variant_id,
        missing=missing_targets(project, row.variant_id, record),
    )


def _design_held(project: ProjectState, variant_id: str, design_id: str) -> bool:
    entry = project.design_entry(design_id)
    return entry is not None and entry.row.variant_id == variant_id


def missing_targets(
    project: ProjectState, variant_id: str, record: SheetRecord
) -> tuple[model.DrawingIssue, ...]:
    """One `drawing.target_missing` for each design a viewport names (its target's alignment, an anchor's
    track) that the variant no longer holds. The row keeps the id; the composition runs (contract 14)."""
    issues = []
    for viewport in record.viewports:
        target = target_design(viewport.target)
        names = [] if target is None else [target]
        names += [
            anchor.track_id
            for dimension in viewport.dimensions
            for anchor in dimension.points
            if isinstance(anchor, sheet_rows.TrackAnchor)
        ]
        for design_id in dict.fromkeys(names):
            if not _design_held(project, variant_id, design_id):
                issues.append(
                    model.DrawingIssue(
                        TARGET_MISSING,
                        {"id": design_id, "viewport": viewport.id},
                        viewport.id,
                    )
                )
    return tuple(issues)


def target_design(target: sheet_rows.TargetRecord) -> str | None:
    if isinstance(target, (sheet_rows.RangeTarget, sheet_rows.StationsTarget)):
        return target.alignment_id
    return None


def _variant_name(project: ProjectState, variant_id: str) -> str:
    for variant in project.variants:
        if variant.id == variant_id:
            return variant.name
    return ""


def sheet_of_row(project: ProjectState, sheet_id: str) -> tuple[DesignRow, SheetRecord] | None:
    """The sheet with this id and its record; None when no sheet has the id."""
    row = project.design.get(sheet_id)
    if row is None or row.kind != SHEET_KIND:
        return None
    return row, sheet_rows.sheet_of(row.data)


def sheet_set_row(project: ProjectState, set_id: str, variant_id: str) -> DesignRow | None:
    row = project.design.get(set_id)
    if row is None or row.kind != SET_KIND or row.variant_id != variant_id:
        return None
    return row
