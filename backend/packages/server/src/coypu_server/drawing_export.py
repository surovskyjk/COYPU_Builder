"""The export of sheets (T-220, contract 4): `drawing.export`, a job, and `export_sheets`, the function it
runs.

The handler checks the request and the target on the event loop (ADR 0010): the path is absolute, outside the
repository, in an existing folder, with the format's suffix, and no file the writer would make exists unless
`overwrite` (the target, or the SVG of each sheet). It then reads every sheet (`export_state`): a sheet whose
current composition is cached is served from the cache, and every other one is prepared for a composition
(`drawing_context.prepare`), with the terrain and the context awaited once for the sheets that read them.

`export_sheets` runs on a worker thread under the job's token. It composes the sheets the cache did not hold
(progress phase `composing`, sheets done of total), checks the DXF's image files, and writes the file (phase
`writing`): a PDF of one page per sheet, a DXF release 2018 at true scale whose model regions sit at the CRS
bounds of the project's tracks (`layout_regions`), or one SVG or PNG per sheet (T-284), the pictures drawn in
worker processes and counted as they are done (`png_pool`, T-294). Every file is written beside its target and
renamed once all are complete, so a cancel leaves no file. `time` fixes every date in the files. Each
composition made here is returned with its wire answer (`drawing_views.composition_of`), and the handler
stores it in the cache on the event loop, so the next export, or the app's view of the sheet, is served from
it. The export's issues name a title-block field the sheets of a set lack once, with the count of those sheets
(`titleblock.merged_missing`, T-263).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import Any, Final

import msgspec

from coypu_drafting.compose import compose_sheet
from coypu_drafting.model import Box, ComposedSheet, DrawingIssue, Image, LegendEntries, ModelRegion, Text
from coypu_drafting.regions import layout_regions
from coypu_drafting.titleblock import merged_missing
from coypu_io_drawings.dxf import write_dxf
from coypu_io_drawings.fonts import load_font_metrics
from coypu_io_drawings.message_keys import MESSAGES as WRITER_MESSAGES
from coypu_io_drawings.pdf import write_pdf
from coypu_io_drawings.png import SAMPLES, write_png
from coypu_io_drawings.svg import sheet_paths, write_svg
from coypu_kernel.cancel import CancelToken
from coypu_kernel.messages import MessageError, keyed
from coypu_protocol import messages_drawings as wire
from coypu_protocol.spec import ErrorCode
from coypu_server import handlers
from coypu_server.drawing_cache import Composition, CompositionKey, DrawingCache
from coypu_server.drawing_context import (
    GROUND_KINDS,
    SECTION_VIEW,
    Prepared,
    _base_of,
    composition_key_of,
    issue_message,
    plan_members,
    prepare,
    sheet_of_row,
    sheet_set_row,
    sheets_of_set,
    tracks_bounds,
)
from coypu_server.drawing_views import composition_of, set_legend_of
from coypu_server.errors import ProtocolError
from coypu_server.message_keys import MESSAGES, refusal
from coypu_server.session import ProjectState, Session, current_job, report_progress

FORMATS: Final = ("pdf", "dxf", "svg", "png")
SUFFIXES: Final = {"pdf": ".pdf", "dxf": ".dxf", "svg": ".svg", "png": ".png"}
PER_SHEET: Final = ("svg", "png")
"""The formats of one file per sheet."""
DEFAULT_DPI: Final = 300
CODE_FIELD: Final = "sheet.code"
TABLE_PREFIX: Final = "xsec:"
"""The key of a cross-section's point table text: `xsec:<station mm>:<index>:<offset|height>`."""
COMPOSING: Final = "composing"
WRITING: Final = "writing"
Progress = Callable[[str, int, int | None], None]


def _refuse(code: ErrorCode, key: str, **args: Any) -> ProtocolError:
    return refusal(code, keyed(MESSAGES, key, **args))


@dataclass(frozen=True, eq=False)
class ExportSheet:
    """One sheet of an export: its id, its layout name (its `sheet.code`, else its number), and either its
    cached composition or the values its composition is made from; `set_id` is its set's, by which its
    missing title-block fields are counted (T-263)."""

    sheet_id: str
    name: str
    cached: ComposedSheet | None
    prepared: Prepared | None
    set_id: str = ""


@dataclass(frozen=True, eq=False)
class ExportState:
    """What an export reads, as values taken on the event loop: the sheets by id, and the box of the
    project's tracks that the DXF's local regions sit beside."""

    sheets: Mapping[str, ExportSheet]
    crs_bounds: Box | None


@dataclass(frozen=True)
class ExportResult:
    """What an export wrote: its files (the target first), the sheets written, the labels placed and those
    left unplaced over all sheets (`label_counts`), the issues of each sheet, the composed sheets in order,
    and the compositions made here by their cache keys, for the caller to store on the event loop."""

    files: tuple[Path, ...]
    sheets: int
    placed: int
    unplaced: int
    issues: tuple[tuple[str, DrawingIssue], ...]
    composed: tuple[ComposedSheet, ...] = ()
    compositions: tuple[tuple[CompositionKey, Composition], ...] = ()


def _layout_name(project: ProjectState, sheet_id: str) -> str:
    found = sheet_of_row(project, sheet_id)
    if found is None:
        return sheet_id
    record = found[1]
    return record.fields.get(CODE_FIELD) or str(record.number)


def _set_of(project: ProjectState, sheet_id: str) -> str:
    found = sheet_of_row(project, sheet_id)
    return "" if found is None else found[1].sheet_set


def export_state(
    project: ProjectState,
    sheet_ids: Sequence[str],
    *,
    terrain: Any | None = None,
    context: Any | None = None,
    set_legends: Mapping[str, LegendEntries] | None = None,
) -> ExportState:
    """Reads the sheets of an export on the event loop: the cache serves each current composition, and every
    other sheet is prepared (`drawing_context.prepare`), a set-scoped legend with its set's entries from
    `set_legends` (T-258)."""
    cache: DrawingCache = project.drawings
    sheets: dict[str, ExportSheet] = {}
    tracks: dict[str, Any] = {}
    for sheet_id in sheet_ids:
        held = cache.lookup(composition_key_of(project, sheet_id))
        name = _layout_name(project, sheet_id)
        if held is not None and held.sheet is not None:
            sheets[sheet_id] = ExportSheet(sheet_id, name, held.sheet, None, _set_of(project, sheet_id))
            continue
        prepared = prepare(project, sheet_id, terrain=terrain, context=context)
        if set_legends is not None and sheet_id in set_legends:
            prepared = replace(prepared, set_legend=set_legends[sheet_id])
        for track in prepared.view.plan_tracks():
            tracks.setdefault(track.id, track)
        sheets[sheet_id] = ExportSheet(sheet_id, name, None, prepared, _set_of(project, sheet_id))
    if not tracks:
        found = sheet_of_row(project, sheet_ids[0]) if sheet_ids else None
        if found is not None:
            for track in plan_members(project, found[0].variant_id)[0]:
                tracks.setdefault(track.id, track)
    return ExportState(sheets=sheets, crs_bounds=tracks_bounds(tuple(tracks[key] for key in sorted(tracks))))


def target_files(path: Path, export_format: str, count: int) -> tuple[Path, ...]:
    """The files a writer makes for `count` sheets, besides the DXF's images: the target, or for SVG
    and PNG the file of each sheet (`sheet_paths`)."""
    if export_format in PER_SHEET:
        return sheet_paths(path, count)
    return (path,)


def dxf_image_files(
    path: Path, sheets: Sequence[ComposedSheet], regions: Sequence[ModelRegion]
) -> list[Path]:
    """The image files the DXF writer makes beside `path`: one per distinct model image (by its region's
    offset, frame and bytes) and one per paper image, numbered in the writer's order."""
    by_viewport = {(region.sheet_id, region.viewport_id): region for region in regions}
    seen: set[Any] = set()
    count = 0
    for sheet in sheets:
        for viewport in sheet.viewports:
            region = by_viewport.get((sheet.sheet_id, viewport.frame.viewport_id))
            if not viewport.model_items or region is None:
                continue
            for item in viewport.model_items:
                if isinstance(item, Image):
                    identity = (region.offset, item.frame, item.png)
                    if identity not in seen:
                        seen.add(identity)
                        count += 1
        count += sum(1 for item in sheet.paper_items if isinstance(item, Image))
    return [path.with_name(f"{path.stem}_{index}.png") for index in range(1, count + 1)]


def _check_free(files: Sequence[Path], overwrite: bool) -> None:
    for target in files:
        if target.is_dir():
            raise keyed(MESSAGES, "drawing.export_is_folder", path=str(target))
        if target.exists() and not overwrite:
            raise keyed(MESSAGES, "drawing.export_overwrite", path=str(target))


def label_counts(sheet: ComposedSheet) -> tuple[int, int]:
    """The labels of a composed sheet, placed and unplaced. A label is a keyed paper text (the title block's
    texts have no key); a point of a cross-section's table is one label, though its offset and its height
    are two texts, as its `unplaced` entry is one."""
    placed = {
        item.key.rsplit(":", 1)[0] if item.key.startswith(TABLE_PREFIX) else item.key
        for item in sheet.paper_items
        if isinstance(item, Text) and item.key
    }
    return len(placed), len(sheet.unplaced)


def _compose(entry: ExportSheet, cancel: CancelToken, metrics: Any) -> ComposedSheet:
    if entry.cached is not None:
        return entry.cached
    prepared = entry.prepared
    assert prepared is not None
    composed = compose_sheet(
        prepared.view,
        prepared.sheet,
        prepared.definitions,
        metrics,
        cancel=cancel,
        set_legend=prepared.set_legend,
    )
    return replace(composed, issues=(*composed.issues, *prepared.missing))


def _crs_bounds(state: ExportState, sheets: Sequence[ComposedSheet]) -> Box:
    """The box the local regions sit beside: the tracks' bounds joined with every plan's model bounds."""
    boxes = [] if state.crs_bounds is None else [state.crs_bounds]
    boxes += [
        viewport.model_bounds
        for sheet in sheets
        for viewport in sheet.viewports
        if viewport.frame.space == "crs" and viewport.model_bounds is not None
    ]
    if not boxes:
        return (0.0, 0.0, 0.0, 0.0)
    return (
        min(box[0] for box in boxes),
        min(box[1] for box in boxes),
        max(box[2] for box in boxes),
        max(box[3] for box in boxes),
    )


def export_sheets(
    state: ExportState,
    sheet_ids: Sequence[str],
    export_format: str,
    path: Path,
    *,
    overwrite: bool = False,
    time: datetime | None = None,
    cancel: CancelToken | None = None,
    progress: Progress | None = None,
    dpi: int = DEFAULT_DPI,
) -> ExportResult:
    """Composes and writes the sheets `sheet_ids` of `state` (see the module). Raises `Cancelled` with no file
    written when `cancel` is cancelled, and a keyed `MessageError` when a file would be replaced without
    `overwrite` or a writer refuses."""
    if export_format not in FORMATS:
        raise keyed(MESSAGES, "drawing.export_format", format=export_format)
    token = cancel if cancel is not None else CancelToken()
    report = progress if progress is not None else (lambda phase, done, total: None)
    target = Path(path)
    _check_free(target_files(target, export_format, len(sheet_ids)), overwrite)
    metrics = load_font_metrics()
    total = len(sheet_ids)
    report(COMPOSING, 0, total)
    composed: list[ComposedSheet] = []
    fresh: list[tuple[CompositionKey, Composition]] = []
    for index, sheet_id in enumerate(sheet_ids, start=1):
        token.check()
        entry = state.sheets[sheet_id]
        sheet = _compose(entry, token, metrics)
        composed.append(sheet)
        if entry.prepared is not None:
            made = composition_of(entry.prepared, sheet, token)
            if made is not None:
                fresh.append((entry.prepared.key, made))
        report(COMPOSING, index, total)
    token.check()
    steps = total if export_format == "png" else 1  # a picture takes a second or more (T-294)
    report(WRITING, 0, steps)
    if export_format == "dxf":
        regions = layout_regions(composed, _crs_bounds(state, composed))
        _check_free(dxf_image_files(target, composed, regions), overwrite)
        names = {sheet_id: state.sheets[sheet_id].name for sheet_id in sheet_ids}
        written = write_dxf(composed, regions, target, time=time, cancel=token, layout_names=names)
    elif export_format == "pdf":
        written = write_pdf(composed, target, metrics=metrics, time=time, cancel=token)
    elif export_format == "png":
        written = write_png(
            composed,
            target,
            metrics=metrics,
            dpi=dpi,
            cancel=token,
            progress=lambda done: report(WRITING, done, total),
        )
    else:
        written = write_svg(composed, target, metrics=metrics, cancel=token)
    report(WRITING, steps, steps)
    return ExportResult(
        files=written.files,
        sheets=len(composed),
        placed=sum(label_counts(sheet)[0] for sheet in composed),
        unplaced=sum(label_counts(sheet)[1] for sheet in composed),
        issues=tuple(
            merged_missing(
                (sheet.sheet_id, state.sheets[sheet.sheet_id].set_id, issue)
                for sheet in composed
                for issue in sheet.issues
            )
        ),
        composed=tuple(composed),
        compositions=tuple(fresh),
    )


# --- the job --------------------------------------------------------------------------------------------


def _time(text: str | None) -> datetime | None:
    if text is None:
        return None
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        raise _refuse(ErrorCode.BAD_PARAMS, "drawing.export_time", time=text) from None


def _sheet_ids(project: ProjectState, req: wire.DrawingExportParams) -> tuple[str, ...]:
    if req.sheet_ids and req.sheet_set_id is not None:
        raise _refuse(ErrorCode.BAD_PARAMS, "drawing.export_both")
    if req.sheet_ids:
        seen: set[str] = set()
        for sheet_id in req.sheet_ids:
            if sheet_id in seen:
                raise _refuse(ErrorCode.BAD_PARAMS, "drawing.export_duplicate", id=sheet_id)
            seen.add(sheet_id)
            if sheet_of_row(project, sheet_id) is None:
                raise _refuse(ErrorCode.NOT_FOUND, "sheet.unknown_sheet", id=sheet_id)
        return tuple(req.sheet_ids)
    if req.sheet_set_id is None:
        raise _refuse(ErrorCode.BAD_PARAMS, "drawing.export_no_sheets")
    row = project.design.get(req.sheet_set_id)
    set_row = None if row is None else sheet_set_row(project, req.sheet_set_id, row.variant_id)
    if set_row is None:
        raise _refuse(ErrorCode.NOT_FOUND, "sheet.unknown_set", id=req.sheet_set_id)
    ids = tuple(member.id for member, _record in sheets_of_set(project, set_row))
    if not ids:
        raise _refuse(ErrorCode.BAD_PARAMS, "drawing.export_no_sheets")
    return ids


def checked_target(raw: str, export_format: str, count: int, overwrite: bool) -> Path:
    """The target of an export, checked before anything is read or written (ADR 0010)."""
    if export_format not in FORMATS:
        raise _refuse(ErrorCode.BAD_PARAMS, "drawing.export_format", format=export_format)
    path = handlers._checked_output_path(raw)
    expected = SUFFIXES[export_format]
    if path.is_dir():
        raise _refuse(ErrorCode.BAD_PARAMS, "drawing.export_is_folder", path=str(path))
    if path.suffix.lower() != expected:
        raise _refuse(
            ErrorCode.BAD_PARAMS,
            "drawing.export_suffix",
            format=export_format,
            expected=expected,
            path=str(path),
        )
    if not path.parent.is_dir():
        raise _refuse(ErrorCode.BAD_PARAMS, "drawing.export_no_folder", path=str(path.parent))
    try:
        _check_free(target_files(path, export_format, count), overwrite)
    except MessageError as exc:
        raise refusal(ErrorCode.BAD_PARAMS, exc) from None
    return path


def _reads(project: ProjectState, sheet_ids: Sequence[str]) -> tuple[bool, bool]:
    """Whether the sheets read the terrain and the context (a plan or a profile), or the terrain alone (the
    cross-sections)."""
    ground = sections = False
    for sheet_id in sheet_ids:
        found = sheet_of_row(project, sheet_id)
        if found is None:
            continue
        for viewport in found[1].viewports:
            base = _base_of(viewport)
            ground |= base in GROUND_KINDS
            sections |= base == SECTION_VIEW
    return ground, sections


def _token() -> CancelToken:
    job = current_job()
    return job.token if job is not None else CancelToken()


def _issue_args(args: Mapping[str, Any]) -> dict[str, str | int | float]:
    return {
        key: value if isinstance(value, (str, int, float)) and not isinstance(value, bool) else str(value)
        for key, value in args.items()
    }


async def handle_drawing_export(session: Session, params: dict[str, Any] | None) -> handlers.HandlerResult:
    """`drawing.export` as a job (see the module): checked and read on the event loop, composed and written on
    a worker thread under the job's token."""
    project = handlers._require_project(session)
    req = handlers._convert(params, wire.DrawingExportParams)
    when = _time(req.time)
    if req.dpi not in SAMPLES:
        allowed = ", ".join(str(item) for item in SAMPLES)
        raise refusal(
            ErrorCode.BAD_PARAMS, keyed(WRITER_MESSAGES, "drawing.png_dpi", dpi=req.dpi, allowed=allowed)
        )
    sheet_ids = _sheet_ids(project, req)
    path = checked_target(req.path, req.format, len(sheet_ids), req.overwrite)
    ground, sections = _reads(project, sheet_ids)
    terrain = context = None
    if ground or sections:
        terrain = await handlers._ensure_terrain(session, project)
    if ground:
        context = await handlers._context_index(session, project, project.context_cache())
    project = handlers._require_project(session)
    sheet_ids = tuple(sheet_id for sheet_id in sheet_ids if sheet_of_row(project, sheet_id) is not None)
    if not sheet_ids:
        raise _refuse(ErrorCode.BAD_PARAMS, "drawing.export_no_sheets")
    set_legends: dict[str, LegendEntries] = {}
    for sheet_id in sheet_ids:
        if not project.drawings.holds(composition_key_of(project, sheet_id)):
            found = await set_legend_of(session, project, sheet_id)
            if found is not None:
                set_legends[sheet_id] = found
    project = handlers._require_project(session)
    state = export_state(project, sheet_ids, terrain=terrain, context=context, set_legends=set_legends)
    token = _token()
    try:
        result = await handlers._offload(
            session,
            lambda: export_sheets(
                state,
                sheet_ids,
                req.format,
                path,
                overwrite=req.overwrite,
                time=when,
                cancel=token,
                progress=report_progress,
                dpi=req.dpi,
            ),
        )
    except MessageError as exc:
        code = ErrorCode.INTERNAL if exc.key == "drawing.cannot_write" else ErrorCode.BAD_PARAMS
        raise refusal(code, exc) from None
    cache: DrawingCache = project.drawings
    for key, composition in result.compositions:
        cache.store(key, composition)
    reply = wire.DrawingExportResult(
        files=tuple(str(item) for item in result.files),
        sheets=result.sheets,
        unplaced=result.unplaced,
        issues=tuple(
            wire.DrawingExportIssueDTO(
                sheet_id=sheet_id, key=issue.key, message=issue_message(issue), args=_issue_args(issue.args)
            )
            for sheet_id, issue in result.issues
        ),
    )
    return msgspec.to_builtins(reply), {}
