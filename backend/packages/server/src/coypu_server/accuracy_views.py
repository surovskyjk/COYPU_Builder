"""The map's scale and the setting-out table (T-309): `project.map_scale`, `design.setting_out` and
`design.export_setting_out`; and what the project and its sources say about their height systems.

The table's geometry is `coypu_design.setting_out`, its files `coypu_io_reports.setting_out_report`. The
export builds its file on a worker thread under the request's job token and renames it once it is complete
(ADR 0010), as `checks.export_report` does.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any, Final

import msgspec
import numpy as np

from coypu_design.alignment.alignment_design import ChainageBreak
from coypu_design.setting_out import LINES, MAX_ROWS, POINTS, SettingOutLine, rows_wanted, setting_out
from coypu_document import coypub
from coypu_document import settings as project_settings
from coypu_io_drawings import table_pdf
from coypu_io_reports import csv_writer, files, xlsx_writer
from coypu_io_reports import setting_out_report as report
from coypu_io_reports.labels import LANGUAGES
from coypu_io_reports.message_keys import MESSAGES as REPORT_MESSAGES
from coypu_io_reports.setting_out_labels import label
from coypu_kernel import heights
from coypu_kernel.crs import ProjectCRS
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.map_scale import MapScale, map_scale
from coypu_kernel.messages import MessageError, keyed
from coypu_model.sources import SourceDataset, SourceKind
from coypu_protocol import messages_accuracy as wire
from coypu_protocol.messages import ErrorCode
from coypu_protocol.spec import MessageRef
from coypu_server import design_commands, handlers
from coypu_server.design_cache import evaluation_of
from coypu_server.message_keys import MESSAGES, refusal
from coypu_server.session import ProjectState, Session, check_job, report_progress

CSV: Final = "csv"
XLSX: Final = "xlsx"
PDF: Final = "pdf"
FORMATS: Final = (CSV, XLSX, PDF)
MIN_INTERVAL_M: Final = 0.1
MAX_INTERVAL_M: Final = 10_000.0
MAX_OFFSET_M: Final = 1_000.0
MAX_OFFSETS: Final = 20
PDF_SHARES: Final = {
    "line": 25.0,
    "number": 9.0,
    "point": 22.0,
    "chainage": 24.0,
    "height": 18.0,
    "bearing": 22.0,
    "radius": 23.0,
    "cant": 15.0,
    "grade": 16.0,
    "distance": 21.0,
}
PLACE_SHARE: Final = 29.0  # of each coordinate's column
HEIGHTED: Final = frozenset({SourceKind.TERRAIN, SourceKind.MODELS})
"""The kinds whose heights are read as heights of the project."""
HandlerResult = tuple[dict[str, Any], dict[str, Any]]


def _refuse(code: ErrorCode, key: str, table: Mapping[str, str] = MESSAGES, **args: Any) -> Exception:
    return refusal(code, keyed(table, key, **args))


# --- heights ------------------------------------------------------------------------------------------------


def height_system(project: ProjectState) -> str | None:
    """The name of the system the project's heights are in: the setting, else the one its grid implies."""
    return project_settings.height_system(project.settings, None if project.crs is None else project.crs.epsg)


def source_heights(project: ProjectState, dataset: SourceDataset) -> tuple[str | None, MessageError | None]:
    """The height system a source gives, and the warning when its heights are read as the project's although
    the two differ or one is not known. A source without heights of its own has neither."""
    if dataset.kind not in HEIGHTED:
        return None, None
    code = dataset.settings.vertical_crs
    known = heights.of_code(code)
    name = known.name if known is not None else code
    ours = height_system(project)
    if name is None:
        return None, keyed(MESSAGES, "import.heights_unknown", name=dataset.name, project=ours or "?")
    if ours is None or name == ours:
        return name, None
    usual = heights.usual_difference(name, ours)
    if usual is None:
        return name, keyed(MESSAGES, "import.heights_differ", name=dataset.name, system=name, project=ours)
    low, high = usual
    return name, keyed(
        MESSAGES,
        "import.heights_differ_by",
        name=dataset.name,
        system=name,
        project=ours,
        low=low,
        high=high,
    )


def ref_of(error: MessageError) -> MessageRef:
    return MessageRef(key=error.key, args=dict(error.message_args), message=error.message)


# --- the map's scale ----------------------------------------------------------------------------------------


def _tracks(project: ProjectState) -> list[Alignment]:
    found = []
    for design_id, entry in design_commands.active_designs(project).items():
        try:
            found.append(evaluation_of(project.evaluations, design_id, entry.design).alignment)
        except Exception:  # noqa: BLE001 - a design that cannot be built has no middle
            continue
    return found or [entry.alignment for entry in project.alignments.values()]


def _middle(alignment: Alignment) -> tuple[float, float, float]:
    s = np.array([0.5 * (alignment.station_start + alignment.station_end)])
    e, n = alignment.horizontal.point(s)[0]
    return float(e), float(n), float(alignment.vertical.elevation(s)[0])


def scale_at(project: ProjectState, e: float, n: float, h: float) -> MapScale | None:
    return None if project.crs is None else map_scale(project.crs, e, n, h)


def handle_project_map_scale(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = handlers._require_project(session)
    req = handlers._convert(params, wire.ProjectMapScaleParams)
    given = (req.e, req.n, req.h)
    if any(value is not None and not math.isfinite(value) for value in given):
        raise _refuse(ErrorCode.BAD_PARAMS, "map_scale.no_projection")
    place = (0.0, 0.0, 0.0)
    if None in given:
        longest = max(_tracks(project), key=lambda item: item.length, default=None)
        base = project.base_point
        if longest is not None:
            place = _middle(longest)
        elif base is not None:
            place = (base.easting, base.northing, base.height)
        elif req.e is None or req.n is None:
            raise _refuse(ErrorCode.NOT_FOUND, "map_scale.no_place")
    e, n, h = (other if value is None else float(value) for value, other in zip(given, place, strict=True))
    scale = scale_at(project, e, n, h)
    if project.crs is None or scale is None:
        raise _refuse(ErrorCode.BAD_PARAMS, "map_scale.no_projection")
    reply = wire.ProjectMapScaleResult(
        e=e,
        n=n,
        h=h,
        projection_mm_per_km=scale.projection,
        height_mm_per_km=scale.height,
        combined_mm_per_km=scale.combined,
        earth_radius_m=scale.radius_m,
        crs=project.crs.name,
        height_system=height_system(project),
        height_system_set=project_settings.HEIGHT_SYSTEM in project.settings,
    )
    return msgspec.to_builtins(reply), {}


# --- the setting-out table ----------------------------------------------------------------------------------


def _track(project: ProjectState, design_id: str) -> tuple[str, Alignment, tuple[ChainageBreak, ...]]:
    entry = design_commands.active_entry(project, design_id)
    if entry is not None:
        alignment = evaluation_of(project.evaluations, design_id, entry.design).alignment
        return entry.design.name, alignment, tuple(entry.design.chainage_breaks)
    held = project.alignments.get(design_id)
    if held is None:
        raise _refuse(ErrorCode.NOT_FOUND, "setting_out.unknown_design", id=design_id)
    return held.alignment.name, held.alignment, held.chainage_breaks


def _lines(
    alignment: Alignment,
    breaks: tuple[ChainageBreak, ...],
    points: str,
    interval_m: float,
    lines: Sequence[str],
    offsets: Sequence[float],
) -> tuple[SettingOutLine, ...]:
    """The table of a request's choices, which are checked first."""
    if points not in POINTS:
        raise _refuse(ErrorCode.BAD_PARAMS, "setting_out.bad_points", points=points)
    unknown = next((item for item in lines if item not in LINES), None)
    if unknown is not None:
        raise _refuse(ErrorCode.BAD_PARAMS, "setting_out.bad_line", line=unknown)
    if not lines and not offsets:
        raise _refuse(ErrorCode.BAD_PARAMS, "setting_out.no_line")
    if len(offsets) > MAX_OFFSETS or any(not abs(y) <= MAX_OFFSET_M for y in offsets):
        raise _refuse(ErrorCode.BAD_PARAMS, "setting_out.bad_offsets", count=MAX_OFFSETS, limit=MAX_OFFSET_M)
    if not MIN_INTERVAL_M <= interval_m <= MAX_INTERVAL_M:
        raise _refuse(
            ErrorCode.BAD_PARAMS, "setting_out.bad_interval", low=MIN_INTERVAL_M, high=MAX_INTERVAL_M
        )
    if rows_wanted(alignment, points, interval_m, len(set(lines)) + len(offsets)) > MAX_ROWS:
        raise _refuse(ErrorCode.BAD_PARAMS, "setting_out.too_many", limit=MAX_ROWS)
    return setting_out(
        alignment, points=points, interval=interval_m, lines=lines, offsets=offsets, breaks=breaks
    )


def handle_design_setting_out(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = handlers._require_project(session)
    req = handlers._convert(params, wire.SettingOutParams)
    name, alignment, breaks = _track(project, req.design_id)
    lines = _lines(alignment, breaks, req.points, req.interval_m, req.lines, req.offsets)
    scale = scale_at(project, *_middle(alignment))
    reply = wire.SettingOutResult(
        design_id=req.design_id,
        name=name,
        crs="" if project.crs is None else project.crs.name,
        height_system=height_system(project),
        combined_mm_per_km=None if scale is None else scale.combined,
        lines=tuple(
            wire.SettingOutLineDTO(
                kind=line.kind,
                offset_m=line.offset_m,
                points=tuple(
                    wire.SettingOutPointDTO(
                        kinds=point.kinds,
                        station=point.station,
                        chainage=point.shown,
                        e=point.e,
                        n=point.n,
                        h=point.h,
                        bearing_gon=point.bearing_gon,
                        radius_m=point.radius_m,
                        cant_mm=point.cant_mm,
                        grade_permille=point.grade_permille,
                        distance_m=point.distance_m,
                    )
                    for point in line.points
                ),
            )
            for line in lines
        ),
    )
    return msgspec.to_builtins(reply), {}


def _target(req: wire.ExportSettingOutParams, crs: ProjectCRS | None) -> tuple[Path, str]:
    """The checked path and the format, by ADR 0010's write rules."""
    path = handlers._checked_output_path(req.path)
    chosen = req.format if req.format is not None else path.suffix.lower().removeprefix(".")
    if chosen not in FORMATS:
        raise _refuse(ErrorCode.BAD_PARAMS, "setting_out.bad_format", format=chosen)
    if req.language not in LANGUAGES:
        raise _refuse(ErrorCode.BAD_PARAMS, "report.bad_language", REPORT_MESSAGES, language=req.language)
    if req.order not in report.ORDERS:
        raise _refuse(ErrorCode.BAD_PARAMS, "setting_out.bad_order", order=req.order)
    if req.order not in report.orders(crs is not None and crs.is_krovak):
        grid = "" if crs is None else crs.name
        raise _refuse(ErrorCode.BAD_PARAMS, "setting_out.order_not_krovak", grid=grid)
    if not 0 <= req.decimals <= report.MAX_DECIMALS:
        raise _refuse(ErrorCode.BAD_PARAMS, "setting_out.bad_decimals", limit=report.MAX_DECIMALS)
    expected, text = f".{chosen}", str(path)
    if path.is_dir():
        raise _refuse(
            ErrorCode.BAD_PARAMS, "report.target_is_folder", REPORT_MESSAGES, path=text, expected=expected
        )
    if path.suffix.lower() != expected:
        raise _refuse(
            ErrorCode.BAD_PARAMS,
            "report.path_suffix",
            REPORT_MESSAGES,
            format=chosen,
            expected=expected,
            path=text,
        )
    if not path.parent.is_dir():
        raise _refuse(ErrorCode.BAD_PARAMS, "report.no_folder", REPORT_MESSAGES, path=text)
    if path.exists() and not req.overwrite:
        raise _refuse(ErrorCode.BAD_PARAMS, "report.overwrite_refused", REPORT_MESSAGES, path=text)
    return path, chosen


def pdf_document(
    lines: Sequence[SettingOutLine], info: report.SettingOutInfo, order: str, decimals: int, language: str
) -> table_pdf.TableDocument:
    """The table as the PDF's: a heading per line, then its points, with the line's own column left out."""
    columns = report.columns(order, decimals, language)[1:]
    rows: list[table_pdf.TableRow] = []
    for line in lines:
        rows.append(table_pdf.TableRow(group=report.line_name(line, language)))
        for row in report.rows((line,), order, decimals, language):
            rows.append(table_pdf.TableRow(tuple(csv_writer.cell_text(cell, language) for cell in row[1:])))
    title = label(language, "title")
    return table_pdf.TableDocument(
        title=f"{title}: {info.track}",
        facts=report.facts(info, order, language),
        columns=tuple(
            table_pdf.TableColumn(item.label, PDF_SHARES.get(item.key, PLACE_SHARE), item.key != "point")
            for item in columns
        ),
        rows=tuple(rows),
        page_label=label(language, "page", page="{page}", pages="{pages}"),
        footer=" – ".join(part for part in (info.project, title, info.track, info.date) if part),
    )


async def handle_design_export_setting_out(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = handlers._require_project(session)
    req = handlers._convert(params, wire.ExportSettingOutParams)
    path, chosen = _target(req, project.crs)
    if chosen == XLSX and not xlsx_writer.xlsx_available():
        raise _refuse(ErrorCode.BAD_PARAMS, "report.xlsx_unavailable", REPORT_MESSAGES)
    name, alignment, breaks = _track(project, req.design_id)
    lines = _lines(alignment, breaks, req.points, req.interval_m, req.lines, req.offsets)
    scale = scale_at(project, *_middle(alignment))
    now = coypub.now_iso()
    info = report.SettingOutInfo(
        project=project.name,
        track=name,
        date=now[:10],
        grid="" if project.crs is None else _grid(project),
        heights=height_system(project),
        scale_mm_per_km=None if scale is None else scale.combined,
    )

    def work() -> tuple[int, int | None]:
        report_progress("build", 0, 1)
        pages: int | None = None
        if chosen == PDF:
            document = pdf_document(lines, info, req.order, req.decimals, req.language)
            time = datetime.fromisoformat(now)
            data, pages = table_pdf.table_pdf(document, time=time, checkpoint=check_job)
        else:
            section = report.section(lines, info, req.order, req.decimals, req.language)
            if chosen == XLSX:
                data = xlsx_writer.xlsx_bytes((section,), checkpoint=check_job)
            else:
                data = csv_writer.section_bytes(section, req.language)
        report_progress("write", 0, 1)
        files.write_all(((path, data),), check_job)
        report_progress("write", 1, 1)
        return len(data), pages

    try:
        size, pages = await handlers._offload(session, work)
    except files.ReportWriteError as exc:
        raise _refuse(
            ErrorCode.INTERNAL, "report.cannot_write", REPORT_MESSAGES, path=str(exc.path), reason=exc.reason
        ) from None
    except MessageError as exc:  # the PDF writer without its extra
        raise refusal(ErrorCode.BAD_PARAMS, exc) from None
    warnings = [] if info.heights else [keyed(MESSAGES, "setting_out.no_height_system")]
    reply = wire.ExportSettingOutResult(
        path=str(path),
        bytes=size,
        format=chosen,
        language=req.language,
        order=req.order,
        rows=sum(len(line.points) for line in lines),
        pages=pages,
        warnings=tuple(item.message for item in warnings),
        warning_refs=tuple(ref_of(item) for item in warnings),
    )
    return msgspec.to_builtins(reply), {}


def _grid(project: ProjectState) -> str:
    assert project.crs is not None
    epsg = project.crs.epsg
    return project.crs.name if epsg is None else f"{project.crs.name} (EPSG:{epsg})"
