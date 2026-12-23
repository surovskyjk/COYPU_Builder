"""The check report's handlers (T-293): `checks.report`, a read, and `checks.export_report`, a job.

Both read the rows the newest full run kept (`CheckResult.rules`), so they show what the issue list counts and
compute nothing again. The export builds the file on a worker thread under the request's job token and renames
it once it is complete (ADR 0010), as `report.export` does.

The title-block values of the files are those of the active variant's first sheet set that has any
(`TITLE_BLOCK`): a project keeps them nowhere else.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from pathlib import Path
from typing import Any, Final

import msgspec

from coypu_design.checks.outcomes import ISSUE, NOT_CHECKED, PASSED, RuleOutcome
from coypu_document import coypub
from coypu_io_drawings import table_pdf
from coypu_io_reports import check_xlsx, files, xlsx_writer
from coypu_io_reports.check_labels import label
from coypu_io_reports.check_report import FIELDS, CheckReport, CheckReportInfo, build_report
from coypu_io_reports.labels import LANGUAGES
from coypu_io_reports.message_keys import MESSAGES as REPORT_MESSAGES
from coypu_kernel.messages import MessageError, keyed
from coypu_protocol import messages_check_report as wire
from coypu_protocol.messages import ErrorCode
from coypu_protocol.spec import MessageRef
from coypu_server import check_view, handlers
from coypu_server.drawing_context import sheet_sets_of
from coypu_server.message_keys import MESSAGES, refusal
from coypu_server.rule_checks import CachedRun, same_builds
from coypu_server.session import ProjectState, Session, check_job, report_progress

XLSX: Final = "xlsx"
PDF: Final = "pdf"
FORMATS: Final = (XLSX, PDF)
FILLS: Final = {ISSUE: "#f8d7da", PASSED: "#d8f0dc", NOT_CHECKED: "#e9ecef"}
PDF_COLUMNS: Final = (
    ("result", 24.0, False),
    ("check", 34.0, False),
    ("pack", 24.0, False),
    ("rule", 38.0, False),
    ("limit", 14.0, True),
    ("value", 17.0, True),
    ("place", 29.0, False),
    ("issues", 13.0, True),
    ("source", 35.0, False),
    ("remark", 49.0, False),
)
"""The PDF's columns: the label's key, the width's share, and whether its text ends at the right."""
HandlerResult = tuple[dict[str, Any], dict[str, Any]]


def is_stale(project: ProjectState, cached: CachedRun) -> bool:
    """Whether the project, or a corridor build, is newer than the run."""
    return cached.result.revision != project.revision or not same_builds(
        cached.corridors, check_view.corridor_signature(project)
    )


def _count(rows: tuple[RuleOutcome, ...], result: str) -> int:
    return sum(row.result == result for row in rows)


def _row_dto(row: RuleOutcome, names: Mapping[str, str]) -> wire.CheckReportRowDTO:
    return wire.CheckReportRowDTO(
        check=row.check,
        family=row.family,
        result=row.result,
        mode=row.mode,
        limit_name=row.name,
        rule=row.rule,
        v_max_kmh=row.v_max_kmh,
        category=row.category,
        valid_from=row.valid_from,
        limit=row.limit,
        unit=row.unit,
        source=row.source,
        typical=row.typical,
        source_note=row.source_note,
        reason=row.reason,
        missing=row.missing,
        issues=row.issues,
        severity=row.severity,
        issue_id=row.issue,
        value=row.value,
        design_id=row.design,
        design_name=names.get(row.design, ""),
        s_from=row.s_from,
        s_to=row.s_to,
        left_out=row.left_out,
        left_out_reason=row.left_out_reason,
    )


def _modes_without_pack(project: ProjectState, cached: CachedRun) -> tuple[str, ...]:
    """The modes of the designs checked that had no active pack; an imported alignment needs none."""
    held = {pack.mode for pack in cached.packs}
    checked = {mode for item, mode in cached.modes.items() if item not in project.alignments}
    return tuple(sorted(checked - held))


def handle_checks_report(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    """The rows of the newest full run, with their totals and whether the run is older than the project."""
    project = handlers._require_project(session)
    handlers._convert(params, wire.ChecksReportParams)
    cached = project.check_result
    if not isinstance(cached, CachedRun):
        return msgspec.to_builtins(wire.ChecksReportResult()), {}
    rows = cached.result.rules
    names = _names(project)
    reply = wire.ChecksReportResult(
        rows=tuple(_row_dto(row, names) for row in rows),
        passed=_count(rows, PASSED),
        with_issues=_count(rows, ISSUE),
        not_checked=_count(rows, NOT_CHECKED),
        issue_count=len(cached.result.issues),
        revision=cached.result.revision,
        stale=is_stale(project, cached),
        rules_date=cached.rules_date,
        packs=tuple(
            wire.CheckReportPackDTO(mode=pack.mode, name=pack.name, hash=pack.hash) for pack in cached.packs
        ),
        modes_without_pack=_modes_without_pack(project, cached),
    )
    return msgspec.to_builtins(reply), {}


# --- checks.export_report ---------------------------------------------------------------------------------


def _refuse(code: ErrorCode, key: str, table: Mapping[str, str] = MESSAGES, **args: Any) -> Exception:
    return refusal(code, keyed(table, key, **args))


def _target(req: wire.ChecksExportReportParams) -> tuple[Path, str]:
    """The checked path and the format, by ADR 0010's write rules."""
    path = handlers._checked_output_path(req.path)
    chosen = req.format if req.format is not None else path.suffix.lower().removeprefix(".")
    if chosen not in FORMATS:
        raise _refuse(ErrorCode.BAD_PARAMS, "check_report.bad_format", format=chosen)
    if req.language not in LANGUAGES:
        raise _refuse(ErrorCode.BAD_PARAMS, "report.bad_language", REPORT_MESSAGES, language=req.language)
    expected = f".{chosen}"
    if path.is_dir():
        raise _refuse(
            ErrorCode.BAD_PARAMS,
            "report.target_is_folder",
            REPORT_MESSAGES,
            path=str(path),
            expected=expected,
        )
    if path.suffix.lower() != expected:
        raise _refuse(
            ErrorCode.BAD_PARAMS,
            "report.path_suffix",
            REPORT_MESSAGES,
            format=chosen,
            expected=expected,
            path=str(path),
        )
    if not path.parent.is_dir():
        raise _refuse(ErrorCode.BAD_PARAMS, "report.no_folder", REPORT_MESSAGES, path=str(path))
    if path.exists() and not req.overwrite:
        raise _refuse(ErrorCode.BAD_PARAMS, "report.overwrite_refused", REPORT_MESSAGES, path=str(path))
    return path, chosen


def _title_fields(project: ProjectState) -> dict[str, str]:
    for _row, record in sheet_sets_of(project, project.active_variant_id()):
        found = {key: record.fields[key].strip() for key in FIELDS if record.fields.get(key, "").strip()}
        if found:
            return found
    return {}


def _names(project: ProjectState) -> dict[str, str]:
    """The names of the designs and of the imported alignments, by id."""
    names = {alignment_id: str(item.alignment.name) for alignment_id, item in project.alignments.items()}
    names.update({key: entry.design.name for key, entry in check_view.active_designs(project).items()})
    return names


def pdf_document(report: CheckReport) -> table_pdf.TableDocument:
    """The report as the PDF's table: a heading per discipline, then its rules."""
    language = report.language
    rows: list[table_pdf.TableRow] = []
    for section in report.sections:
        rows.append(table_pdf.TableRow(group=section.title))
        for line in section.lines:
            parameter = f"{line.parameter} ({line.applies})" if line.applies else line.parameter
            typical = label(language, "typical") if line.typical else ""
            cells = (
                f"{line.result}: {line.severity}" if line.severity else line.result,
                line.check,
                line.pack,
                parameter,
                line.limit_text,
                line.value_text,
                line.place_text,
                str(line.row.issues) if line.row.issues else "",
                f"{line.row.source} ({typical})"
                if typical and line.row.source
                else line.row.source or typical,
                line.remark,
            )
            rows.append(table_pdf.TableRow(cells, fill=FILLS[line.row.result]))
    return table_pdf.TableDocument(
        title=report.title,
        facts=tuple((name, str(value)) for name, value in report.facts),
        columns=tuple(
            table_pdf.TableColumn(label(language, f"column.{key}"), share, right)
            for key, share, right in PDF_COLUMNS
        ),
        rows=tuple(rows),
        page_label=label(language, "page", page="{page}", pages="{pages}"),
        footer=" – ".join(part for part in (report.project, report.title, report.date) if part),
        notice=report.stale,
    )


async def handle_checks_export_report(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    """The report as a file (see the module)."""
    project = handlers._require_project(session)
    req = handlers._convert(params, wire.ChecksExportReportParams)
    path, chosen = _target(req)
    if chosen == XLSX and not xlsx_writer.xlsx_available():
        raise _refuse(ErrorCode.BAD_PARAMS, "report.xlsx_unavailable", REPORT_MESSAGES)
    cached = project.check_result
    if not isinstance(cached, CachedRun):
        raise _refuse(ErrorCode.NOT_FOUND, "check_report.no_run")
    rows = cached.result.rules
    stale = is_stale(project, cached)
    now = coypub.now_iso()
    info = CheckReportInfo(
        project=project.name,
        date=now[:10],
        rules_date=cached.rules_date,
        revision=int(cached.result.revision or 0),
        stale=stale,
        packs=tuple((pack.mode, pack.name, pack.hash) for pack in cached.packs),
        modes_without_pack=_modes_without_pack(project, cached),
        names=_names(project),
        fields=_title_fields(project),
    )

    def work() -> tuple[int, int | None]:
        report_progress("build", 0, 1)
        report = build_report(rows, info, req.language)
        check_job()
        pages: int | None = None
        if chosen == XLSX:
            data = check_xlsx.check_report_xlsx(report, checkpoint=check_job)
        else:
            time = datetime.fromisoformat(now)
            data, pages = table_pdf.table_pdf(pdf_document(report), time=time, checkpoint=check_job)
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
    warnings = [keyed(MESSAGES, "check_report.stale")] if stale else []
    reply = wire.ChecksExportReportResult(
        path=str(path),
        bytes=size,
        format=chosen,
        language=req.language,
        rows=len(rows),
        stale=stale,
        pages=pages,
        warnings=tuple(item.message for item in warnings),
        warning_refs=tuple(
            MessageRef(key=item.key, args=dict(item.message_args), message=item.message) for item in warnings
        ),
    )
    return msgspec.to_builtins(reply), {}
