"""The check report as a workbook (T-293), through openpyxl, the `xlsx` extra.

A summary sheet, then one sheet per discipline with a frozen, filtered header row and wrapped cells. Limits,
values and stations are numbers with their own bits, as in the quantity report (`xlsx_writer`), and every
other cell is a text, never a formula. A slope is written as its ratio (height over run), and the remark gives
it as 1:n. The bytes repeat for equal input.
"""

from __future__ import annotations

import io
from collections.abc import Callable
from typing import Any, Final
from zipfile import ZIP_DEFLATED, ZipFile

from coypu_design.checks.outcomes import ISSUE, NOT_CHECKED, PASSED
from coypu_io_reports.check_labels import label
from coypu_io_reports.check_report import SLOPES, CheckLine, CheckReport, CheckSection
from coypu_io_reports.xlsx_writer import (
    CREATOR,
    FIXED_DATE,
    INTEGER_FORMAT,
    _fixed_zip,
    _Modules,
    _set_number,
    _set_text,
)

COLUMNS: Final[tuple[tuple[str, int], ...]] = (
    ("result", 16),
    ("severity", 12),
    ("check", 32),
    ("mode", 16),
    ("pack", 30),
    ("rule", 32),
    ("applies", 22),
    ("limit", 11),
    ("unit", 10),
    ("value", 13),
    ("design", 24),
    ("from", 12),
    ("to", 12),
    ("issues", 8),
    ("source", 44),
    ("typical", 12),
    ("remark", 44),
)
"""The columns of a discipline's sheet: the label's key, and the width in characters."""
FILLS: Final = {ISSUE: "F8D7DA", PASSED: "D8F0DC", NOT_CHECKED: "E9ECEF"}
VALUE_FORMAT: Final = "0.0##"
STATION_FORMAT: Final = "0.000"
SHEET_NAME_CHARS: Final = 31
_ILLEGAL_IN_NAME: Final = str.maketrans({mark: "_" for mark in "[]:*?/\\"})


def _cells(line: CheckLine) -> tuple[str | float | int | None, ...]:
    row = line.row
    remark = line.remark
    if row.name in SLOPES and line.limit_text:
        remark = "; ".join(part for part in (line.limit_text, remark) if part)
    return (
        line.result,
        line.severity,
        line.check,
        line.mode,
        line.pack,
        line.parameter,
        line.applies,
        row.limit,
        row.unit,
        row.value,
        line.design,
        row.s_from,
        row.s_to,
        row.issues,
        row.source,
        line.typical,
        remark,
    )


def _write(sheet: Any, section: CheckSection, language: str, modules: Any, check: Callable[[], None]) -> None:
    from openpyxl.styles import Alignment, PatternFill

    illegal = modules.ILLEGAL_CHARACTERS_RE
    bold = modules.Font(bold=True)
    wrapped = Alignment(wrap_text=True, vertical="top")
    fills = {result: PatternFill("solid", fgColor=colour) for result, colour in FILLS.items()}
    for index, (key, width) in enumerate(COLUMNS, start=1):
        cell = sheet.cell(row=1, column=index)
        _set_text(cell, label(language, f"column.{key}"), illegal)
        cell.font = bold
        cell.alignment = wrapped
        sheet.column_dimensions[modules.get_column_letter(index)].width = width
    for row_index, line in enumerate(section.lines, start=2):
        check()
        for index, value in enumerate(_cells(line), start=1):
            if value is None or value == "":
                continue
            cell = sheet.cell(row=row_index, column=index)
            cell.alignment = wrapped
            if isinstance(value, str):
                _set_text(cell, value, illegal)
                continue
            _set_number(cell, value)
            station = COLUMNS[index - 1][0] in ("from", "to")
            whole = isinstance(value, int)
            cell.number_format = INTEGER_FORMAT if whole else STATION_FORMAT if station else VALUE_FORMAT
        sheet.cell(row=row_index, column=1).fill = fills[line.row.result]
    last = modules.get_column_letter(len(COLUMNS))
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = f"A1:{last}{len(section.lines) + 1}"
    sheet.page_setup.orientation = "landscape"
    sheet.page_setup.paperSize = sheet.PAPERSIZE_A4
    sheet.page_setup.fitToWidth = 1
    sheet.page_setup.fitToHeight = 0
    sheet.sheet_properties.pageSetUpPr = _fit_to_page()
    sheet.print_title_rows = "1:1"


def _fit_to_page() -> Any:
    from openpyxl.worksheet.properties import PageSetupProperties

    return PageSetupProperties(fitToPage=True)


def _summary(sheet: Any, report: CheckReport, modules: Any) -> None:
    from openpyxl.styles import Alignment

    illegal = modules.ILLEGAL_CHARACTERS_RE
    title = sheet.cell(row=1, column=1)
    _set_text(title, report.title, illegal)
    title.font = modules.Font(bold=True, size=14)
    row_index = 2
    if report.stale:
        cell = sheet.cell(row=row_index, column=1)
        _set_text(cell, report.stale, illegal)
        cell.font = modules.Font(bold=True, color="B02A37")
        row_index += 1
    for name, value in report.facts:
        cell = sheet.cell(row=row_index, column=1)
        _set_text(cell, name, illegal)
        cell.font = modules.Font(bold=True)
        target = sheet.cell(row=row_index, column=2)
        target.alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)
        if isinstance(value, int):
            _set_number(target, value)
        else:
            _set_text(target, value, illegal)
        row_index += 1
    sheet.column_dimensions["A"].width = 40
    sheet.column_dimensions["B"].width = 70


def sheet_name(title: str, taken: set[str]) -> str:
    """A discipline's title as a sheet's name: without the marks a name may not have, at most 31 characters,
    and not one already taken."""
    base = title.translate(_ILLEGAL_IN_NAME)[:SHEET_NAME_CHARS]
    name, number = base, 2
    while name.casefold() in taken:
        tail = f" {number}"
        name = base[: SHEET_NAME_CHARS - len(tail)] + tail
        number += 1
    taken.add(name.casefold())
    return name


def check_report_xlsx(report: CheckReport, *, checkpoint: Callable[[], None] = lambda: None) -> bytes:
    """The workbook. `checkpoint` is called before each row, so a cancel stops the writer there. Raises
    `ImportError` when openpyxl is not installed."""
    modules = _Modules()
    workbook = modules.Workbook()
    workbook.remove(workbook.active)
    taken: set[str] = set()
    _summary(
        workbook.create_sheet(sheet_name(label(report.language, "sheet.summary"), taken)), report, modules
    )
    for section in report.sections:
        checkpoint()
        sheet = workbook.create_sheet(sheet_name(section.title, taken))
        _write(sheet, section, report.language, modules, checkpoint)
    properties = workbook.properties
    properties.creator = CREATOR
    properties.title = report.title
    properties.lastModifiedBy = None
    properties.created = FIXED_DATE
    properties.modified = FIXED_DATE
    checkpoint()
    buffer = io.BytesIO()
    archive = ZipFile(buffer, "w", ZIP_DEFLATED, allowZip64=True)
    modules.ExcelWriter(workbook, archive).save()
    return _fixed_zip(buffer.getvalue())
