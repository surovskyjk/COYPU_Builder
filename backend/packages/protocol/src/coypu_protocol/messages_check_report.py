"""The check report (T-293, ADR 0030 §6): `checks.report`, a read, and `checks.export_report`, a job.

`CHECK_REPORT_METHODS` joins the method table through `messages.FEATURE_METHODS`. The rows are those the
newest full run of `checks.run` kept: one for each rule of the active packs, whether it passed, gave issues or
could not be checked. This module imports `spec.py` only.
"""

from __future__ import annotations

import msgspec

from coypu_protocol.spec import ErrorCode, MessageRef, MethodSpec, Stability


class ChecksReportParams(msgspec.Struct, frozen=True):
    pass


class CheckReportRowDTO(msgspec.Struct, frozen=True):
    """One rule. `rule` is the pack entry's key, as in an issue; it is empty for a check that compares against
    no entry, and for a limit the pack does not give."""

    check: str
    family: str
    result: str  # "issue", "passed" or "not_checked"
    mode: str = ""  # empty for the check of the imported alignments
    limit_name: str = ""
    rule: str = ""
    v_max_kmh: float | None = None  # the speed band the entry is of
    category: str = ""  # the track category the entry is of
    valid_from: str = ""  # the ISO date a dated entry applies from
    limit: float | None = None
    unit: str = ""  # of `limit` and `value`; empty for a ratio
    source: str = ""
    typical: bool = False  # the source is a typical value, not a rule's own
    source_note: str = ""
    # why nothing was checked: "no_limit" (`missing` names the limit), "corridor_not_built",
    # "corridor_stale" or "no_terrain" (T-317: a corridor out of date, a terrain not available),
    # "no_parameters" (T-320: a section without the parameters the check reads),
    # "junction_geometry", "other_speed" (no design has the entry's speed or category), or "nothing"
    reason: str = ""
    missing: str = ""
    issues: int = 0
    severity: str = ""  # the worst of the issues
    issue_id: str = ""  # the issue shown: the one furthest beyond the limit
    value: float | None = None  # the worst value measured; null where the check has no one value
    design_id: str = ""  # where that value is: a design, or an imported alignment
    design_name: str = ""
    s_from: float | None = None
    s_to: float | None = None
    left_out: tuple[str, ...] = ()  # the ids of what the check left out, with the reason
    left_out_reason: str = ""


class CheckReportPackDTO(msgspec.Struct, frozen=True):
    mode: str
    name: str
    hash: str


class ChecksReportResult(msgspec.Struct, frozen=True):
    rows: tuple[CheckReportRowDTO, ...] = ()
    passed: int = 0  # the rows with each result
    with_issues: int = 0
    not_checked: int = 0
    issue_count: int = 0  # the issues of `checks.issues`, the sum of the rows' `issues`
    revision: int | None = None  # of the run; null when no full run was made
    stale: bool = True  # the project, or a corridor build, is newer than the run
    rules_date: str = ""  # the ISO date the packs were read at
    packs: tuple[CheckReportPackDTO, ...] = ()
    modes_without_pack: tuple[str, ...] = ()  # modes with designs and no active pack: nothing is checked


class ChecksExportReportParams(msgspec.Struct, frozen=True):
    path: str  # absolute, outside the repository, ending in .xlsx or .pdf
    format: str | None = None  # "xlsx" or "pdf"; null takes the path's suffix
    language: str = "en"  # "en" or "cs"
    overwrite: bool = False
    job_id: str | None = None  # names the request for `job.cancel` and `job.progress`


class ChecksExportReportResult(msgspec.Struct, frozen=True):
    path: str
    bytes: int
    format: str
    language: str
    rows: int
    stale: bool
    pages: int | None = None  # of a PDF
    warnings: tuple[str, ...] = ()
    warning_refs: tuple[MessageRef, ...] = ()


_READ_ERRORS = (ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT, ErrorCode.BAD_PARAMS, ErrorCode.INTERNAL)

CHECK_REPORT_METHODS: tuple[MethodSpec, ...] = (
    MethodSpec(
        name="checks.report",
        summary=(
            "The check report of the newest full run (`checks.run`): one row for each rule of the active "
            "packs, with its limit, its source and whether that is a typical value, the worst value measured "
            "and where, the number of issues, and the result: `issue`, `passed`, or `not_checked` with the "
            "reason. The rows' issues sum to those of `checks.issues`. Without a run the rows are empty and "
            "`revision` is null; `stale` is true when the project is newer than the run. Read-only."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=ChecksReportParams,
        result=ChecksReportResult,
        errors=_READ_ERRORS,
    ),
    MethodSpec(
        name="checks.export_report",
        summary=(
            "Write the check report of the newest full run as an XLSX workbook (a summary, then a sheet for "
            "each discipline) or as a PDF (A4 landscape), with labels in `language`, English or Czech. "
            "`path` is absolute and outside the repository; an existing file is replaced only with "
            "`overwrite`. The file is written beside its target and renamed on success. Without a run it is "
            "refused with `check_report.no_run`; a run older than the project is written with a line saying "
            "so and the warning `check_report.stale`. It changes nothing in the document."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=ChecksExportReportParams,
        result=ChecksExportReportResult,
        effects=("file_write",),
        errors=(*_READ_ERRORS, ErrorCode.NOT_FOUND, ErrorCode.BUSY),
    ),
)
