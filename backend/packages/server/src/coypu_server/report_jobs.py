"""The quantity and cost report's job (T-213, ADR 0027 §8): `report.export`.

The handler checks the request and reads the project on the event loop: the newest quantity result of the
variant (as `quantities.get` answers it, `stale` when it is not of the current history position), the estimate
with the active price list grouped by `group_by`, and with `compare_with` the comparison, as
`quantities.compare` makes it with the report's variant as `a`. The estimate and the comparison take a few
milliseconds on the scenario's model, as `estimate.get` does. The sections are then built and written on a
worker thread under the request's job token: each file beside its target, renamed once all are complete, so a
cancel leaves no file and no temporary file (ADR 0010, ADR 0013 §8).

The target follows ADR 0010's write rules: an absolute path outside the repository, a `.xlsx` or `.csv` file
or, for CSV, an existing folder that takes one `<stem>_<section>.csv` per section, the stem being the
project's name; an existing file is replaced only with `overwrite`.

The report's date is the date of `coypub.now_iso`, the clock a build or a test may fix.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Final

import msgspec

from coypu_design.cost.estimate import Estimate, estimate
from coypu_design.cost.pricelist import PriceList
from coypu_design.quantities.compare import Comparison, compare
from coypu_design.quantities.group import group
from coypu_design.quantities.records import with_rules
from coypu_document import coypub, migrations
from coypu_io_reports import csv_writer, files, model, xlsx_writer
from coypu_io_reports.labels import LANGUAGES
from coypu_io_reports.message_keys import MESSAGES
from coypu_kernel.messages import MessageError, keyed
from coypu_protocol import messages_cost as wire
from coypu_protocol.messages import ErrorCode
from coypu_protocol.spec import MessageRef
from coypu_server import cost_views, handlers, parcel_checks, quantity_jobs
from coypu_server.errors import ProtocolError
from coypu_server.message_keys import refusal
from coypu_server.session import ProjectState, Session, check_job, report_progress

CSV: Final = "csv"
XLSX: Final = "xlsx"
FORMATS: Final = (CSV, XLSX)
SUFFIXES: Final = {CSV: csv_writer.SUFFIX, XLSX: xlsx_writer.SUFFIX}
CSV_TARGETS: Final = ".csv, or an existing folder"
DEFAULT_STEM: Final = "report"
_NOT_IN_NAME: Final = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
HandlerResult = tuple[dict[str, Any], dict[str, Any]]


def _refuse(code: ErrorCode, key: str, **args: Any) -> ProtocolError:
    return refusal(code, keyed(MESSAGES, key, **args))


def _checked(req: wire.ReportExportParams) -> tuple[str, str, tuple[str, ...]]:
    """The format, the language and the sections in their order, each checked."""
    if req.format not in FORMATS:
        raise _refuse(ErrorCode.BAD_PARAMS, "report.bad_format", format=req.format)
    if req.language not in LANGUAGES:
        raise _refuse(ErrorCode.BAD_PARAMS, "report.bad_language", language=req.language)
    if not req.sections:
        raise _refuse(ErrorCode.BAD_PARAMS, "report.no_sections")
    try:
        sections = model.chosen_sections(req.sections)
    except KeyError as exc:
        raise _refuse(
            ErrorCode.BAD_PARAMS,
            "report.unknown_section",
            section=str(exc.args[0]),
            sections=", ".join(model.SECTIONS),
        ) from None
    if req.format == XLSX and not xlsx_writer.xlsx_available():
        raise _refuse(ErrorCode.BAD_PARAMS, "report.xlsx_unavailable")
    return req.format, req.language, sections


def file_stem(name: str) -> str:
    """The project's name as a file name's stem: a character no file name may hold becomes `_`."""
    stem = _NOT_IN_NAME.sub("_", name).strip(" .")
    return stem or DEFAULT_STEM


def targets(
    raw: str, report_format: str, sections: tuple[str, ...], stem: str, overwrite: bool
) -> tuple[Path, bool, tuple[Path, ...]]:
    """The checked target (ADR 0010): the path, whether it is a folder of CSV files, and the files it gets."""
    path = handlers._checked_output_path(raw)
    expected = SUFFIXES[report_format]
    folder = report_format == CSV and path.is_dir()
    if folder:
        written = tuple(path / csv_writer.folder_name(stem, section) for section in sections)
    else:
        shown = CSV_TARGETS if report_format == CSV else expected
        if path.is_dir():
            raise _refuse(ErrorCode.BAD_PARAMS, "report.target_is_folder", path=str(path), expected=expected)
        if path.suffix.lower() != expected:
            raise _refuse(
                ErrorCode.BAD_PARAMS,
                "report.path_suffix",
                format=report_format,
                expected=shown,
                path=str(path),
            )
        if not path.parent.is_dir():
            raise _refuse(ErrorCode.BAD_PARAMS, "report.no_folder", path=str(path))
        written = (path,)
    for target in written:
        if target.is_dir():
            raise _refuse(
                ErrorCode.BAD_PARAMS, "report.target_is_folder", path=str(target), expected=expected
            )
        if target.exists() and not overwrite:
            raise _refuse(ErrorCode.BAD_PARAMS, "report.overwrite_refused", path=str(target))
    return path, folder, written


def variant_name(project: ProjectState, variant_id: str) -> str:
    for variant in project.variants:
        if variant.id == variant_id:
            return variant.name
    if variant_id == migrations.base_variant_id(project.project_id):
        return "Base"
    return variant_id


def _pricelist(project: ProjectState, sections: tuple[str, ...]) -> PriceList | None:
    """The active list: needed by the priced sections, and read for the summary's totals when one is
    active."""
    if model.PRICED_SECTIONS & set(sections) or cost_views.active_hash(project) is not None:
        return cost_views.active_pricelist(project)
    return None


async def handle_report_export(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    """The report as a job (see the module): checked and read on the event loop, built and written on a worker
    thread."""
    project = handlers._require_project(session)
    req = handlers._convert(params, wire.ReportExportParams)
    report_format, language, sections = _checked(req)
    stem = file_stem(project.name)
    path, folder, _written = targets(req.path, report_format, sections, stem, req.overwrite)
    variant = quantity_jobs._read_variant(project, req.variant)
    result, stale = quantity_jobs._newest(project, variant)
    if result is None:
        raise _refuse(ErrorCode.NOT_FOUND, "report.no_quantities", variant=variant)
    keys = tuple(quantity_jobs._key(text) for text in req.group_by)
    other = None
    other_stale = False
    if "compare" in sections:
        if req.compare_with is None:
            raise _refuse(ErrorCode.BAD_PARAMS, "report.compare_needs_variant")
        handlers._variant_of(project, req.compare_with)
        other, other_stale = quantity_jobs._held(project, req.compare_with)
        other = with_rules(other, result.rules)  # T-322: a report names one set of measuring rules
    pricelist = _pricelist(project, sections)
    try:
        group((), keys)  # an unknown key is refused here, before anything is built
        priced: Estimate | None = None
        if pricelist is not None:
            priced = estimate(result, pricelist, group_by=keys, filters={})
        compared: Comparison | None = None
        if other is not None:
            compared = compare(result, other, keys, {}, pricelist=pricelist)
    except MessageError as exc:
        raise refusal(ErrorCode.BAD_PARAMS, exc) from exc
    info = model.ReportInfo(
        project=project.name,
        variant_name=variant_name(project, result.variant_id),
        date=coypub.now_iso()[:10],
        stale=stale,
        pricelist=pricelist,
        compare_name="" if other is None else variant_name(project, other.variant_id),
        compare_stale=other_stale,
        unmeasured=quantity_jobs.unmeasured_corridors(project, result),
    )

    held_sources = parcel_checks.parcel_sources(project) if "parcels" in sections else []
    corridors = parcel_checks.variant_corridors(project, result.variant_id) if held_sources else []

    def work() -> tuple[tuple[Path, int], ...]:
        report_progress("build", 0, 1)
        parcels = tuple(
            model.ParcelRow(row.number, row.zone, row.reference, row.area_m2)
            for row in parcel_checks.crossings(held_sources, parcel_checks.footprint(corridors))
        )  # T-259: the parcels the variant's corridors cross, made off the event loop
        built = model.build_sections(
            result,
            priced,
            compared,
            sections=sections,
            group_by=keys,
            locale=language,
            info=info,
            parcels=parcels,
        )
        report_progress("build", 1, 1)
        check_job()
        if report_format == CSV:
            data = csv_writer.csv_files(built, path, folder=folder, stem=stem, locale=language)
        else:
            sheets = (*built, *model.rules_section(result, language))
            data = ((path, xlsx_writer.xlsx_bytes(sheets, checkpoint=check_job)),)
        report_progress("write", 0, len(data))
        written = files.write_all(data, check_job)
        report_progress("write", len(written), len(data))
        return tuple((target, target.stat().st_size) for target in written)

    try:
        written = await handlers._offload(session, work)
    except files.ReportWriteError as exc:
        raise _refuse(
            ErrorCode.INTERNAL, "report.cannot_write", path=str(exc.path), reason=exc.reason
        ) from None
    except MessageError as exc:
        raise refusal(ErrorCode.BAD_PARAMS, exc) from None
    warnings: list[MessageError] = []
    if stale:
        warnings.append(
            keyed(MESSAGES, "report.stale", position=result.history_position, current=project.history_cursor)
        )
    reply = wire.ReportExportResult(
        files=tuple(
            wire.ReportFileDTO(path=str(target), bytes=size, section=section if folder else None)
            for (target, size), section in zip(written, sections if folder else (None,), strict=True)
        ),
        format=report_format,
        language=language,
        sections=sections,
        variant_id=result.variant_id,
        history_position=result.history_position,
        stale=stale,
        warnings=tuple(item.message for item in warnings),
        warning_refs=tuple(
            MessageRef(key=item.key, args=dict(item.message_args), message=item.message) for item in warnings
        ),
    )
    return msgspec.to_builtins(reply), {}
