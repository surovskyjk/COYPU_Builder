"""The XLSX report (ADR 0027 §8, T-213 contract 4), through openpyxl, the `xlsx` extra.

openpyxl is imported inside the functions that write, never at module import, so the package loads without
it; `xlsx_available` says whether it is installed.

One sheet per section, named by the section's key in English. A sheet holds the section's tables one below
the other, a blank row between two, each with a bold header row; the first header row is frozen. Every cell
holds a value, never a formula: a text cell is written as text even when it begins with `=`, and a number is
written as a number. openpyxl writes a number with 16 significant digits, which can change a float's last
bit, so a number's text is set here (`cells.number_text`: a float by `repr`, a `Decimal` as it is) and the
cell is marked numeric. Column widths are fixed by the column's kind, and so are the number formats: `0.000`
for quantities and `#,##0.00` for money, with the price list's decimals.

The file's bytes repeat. Its document properties carry a fixed date and no user name, and its zip entries are
written again with the date 1980-01-01, since openpyxl stamps the clock into both.
"""

from __future__ import annotations

import importlib.util
import io
from collections.abc import Callable, Sequence
from datetime import datetime
from decimal import Decimal
from typing import Any, Final
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from coypu_io_reports.cells import number_text
from coypu_io_reports.model import (
    FIXED,
    INTEGER,
    MONEY,
    PERCENT,
    PRICE,
    QUANTITY,
    TEXT,
    VALUE,
    Cell,
    Column,
    ReportSection,
)

SUFFIX: Final = ".xlsx"
FIXED_DATE: Final = datetime(1980, 1, 1)
ZIP_DATE: Final = (1980, 1, 1, 0, 0, 0)
CREATOR: Final = "COYPU Builder"
QUANTITY_FORMAT: Final = "0.000"
INTEGER_FORMAT: Final = "0"
PERCENT_FORMAT: Final = "General"
PRICE_PLACES: Final = 8
"""The most decimals a unit price may have (`pricelist/1`); a price shows the list's decimals and up to
these."""
WIDTHS: Final = {TEXT: 24, INTEGER: 10, QUANTITY: 16, MONEY: 18, PRICE: 16, PERCENT: 10, VALUE: 44, FIXED: 16}
"""The width of a column of each kind, in characters."""
CHECK_EVERY: Final = 256
"""The rows written between two checkpoints."""


def xlsx_available() -> bool:
    """True when openpyxl, the `xlsx` extra, is installed."""
    return importlib.util.find_spec("openpyxl") is not None


def money_format(decimals: int) -> str:
    """`#,##0.00` for two decimals, `#,##0` for none."""
    return "#,##0" if decimals <= 0 else "#,##0." + "0" * decimals


def price_format(decimals: int) -> str:
    """A unit price shows the list's decimals, and the further places a price holds."""
    if decimals <= 0:
        return money_format(0)
    return money_format(decimals) + "#" * max(0, PRICE_PLACES - decimals)


def number_format(column: Column, value: Cell) -> str | None:
    """The number format of a cell of `column`: by the column's kind, or by the value's type in a `VALUE`
    column. None for a text."""
    if isinstance(value, str):
        return None
    kind = column.kind
    if kind == VALUE:
        if isinstance(value, Decimal):
            return money_format(column.decimals)
        return QUANTITY_FORMAT if isinstance(value, float) else INTEGER_FORMAT
    if kind == MONEY:
        return money_format(column.decimals)
    if kind == PRICE:
        return price_format(column.decimals)
    if kind == FIXED:
        return "0" if column.decimals <= 0 else "0." + "0" * column.decimals
    if kind == QUANTITY:
        return QUANTITY_FORMAT
    if kind == PERCENT:
        return PERCENT_FORMAT
    return INTEGER_FORMAT


def _set_text(cell: Any, text: str, illegal: Any) -> None:
    cell.value = illegal.sub("", text)
    cell.data_type = "s"  # a text that begins with `=` stays a text: no formula is ever written


def _set_number(cell: Any, value: int | float | Decimal) -> None:
    cell.value = number_text(value)
    cell.data_type = "n"


def _fill(sheet: Any, section: ReportSection, check: Callable[[], None], modules: Any) -> None:
    bold = modules.Font(bold=True)
    illegal = modules.ILLEGAL_CHARACTERS_RE
    widths: dict[int, int] = {}
    row_index = 1
    for table_index, table in enumerate(section.tables):
        if table_index:
            row_index += 1
        for column_index, column in enumerate(table.columns, start=1):
            cell = sheet.cell(row=row_index, column=column_index)
            _set_text(cell, column.label, illegal)
            cell.font = bold
            widths[column_index] = max(widths.get(column_index, 0), WIDTHS[column.kind])
        row_index += 1
        for count, row in enumerate(table.rows):
            if count % CHECK_EVERY == 0:
                check()
            for column_index, (column, value) in enumerate(zip(table.columns, row, strict=True), start=1):
                if isinstance(value, str) and not value:
                    continue
                cell = sheet.cell(row=row_index, column=column_index)
                if isinstance(value, str):
                    _set_text(cell, value, illegal)
                    continue
                _set_number(cell, value)
                cell.number_format = number_format(column, value)
            row_index += 1
    sheet.freeze_panes = "A2"
    for column_index, width in sorted(widths.items()):
        sheet.column_dimensions[modules.get_column_letter(column_index)].width = width


def _fixed_zip(data: bytes) -> bytes:
    """The archive written again, entry by entry in its order, with the fixed date and attributes."""
    out = io.BytesIO()
    with ZipFile(io.BytesIO(data)) as source, ZipFile(out, "w", ZIP_DEFLATED) as target:
        for name in source.namelist():
            info = ZipInfo(name, date_time=ZIP_DATE)
            info.compress_type = ZIP_DEFLATED
            info.create_system = 0
            info.external_attr = 0
            target.writestr(info, source.read(name))
    return out.getvalue()


class _Modules:
    """The parts of openpyxl the writer uses, imported when it runs."""

    def __init__(self) -> None:
        from openpyxl import Workbook
        from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
        from openpyxl.styles import Font
        from openpyxl.utils import get_column_letter
        from openpyxl.writer.excel import ExcelWriter

        self.Workbook = Workbook
        self.ILLEGAL_CHARACTERS_RE = ILLEGAL_CHARACTERS_RE
        self.Font = Font
        self.get_column_letter = get_column_letter
        self.ExcelWriter = ExcelWriter


def _no_check() -> None:
    return None


def xlsx_bytes(sections: Sequence[ReportSection], *, checkpoint: Callable[[], None] | None = None) -> bytes:
    """The workbook of `sections`, one sheet each. `checkpoint` is called between sections and between runs of
    rows, so a cancel stops the writer there. Raises `ImportError` when openpyxl is not installed."""
    check = checkpoint if checkpoint is not None else _no_check
    modules = _Modules()
    workbook = modules.Workbook()
    workbook.remove(workbook.active)
    for section in sections:
        check()
        _fill(workbook.create_sheet(section.sheet or section.key), section, check, modules)
    properties = workbook.properties
    properties.creator = CREATOR
    properties.lastModifiedBy = None
    properties.created = FIXED_DATE
    properties.modified = FIXED_DATE
    check()
    buffer = io.BytesIO()
    archive = ZipFile(buffer, "w", ZIP_DEFLATED, allowZip64=True)
    modules.ExcelWriter(workbook, archive).save()  # not `save_workbook`, which stamps the clock as modified
    return _fixed_zip(buffer.getvalue())
