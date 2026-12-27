"""The timetable's CSV file and XLSX workbook, both ways (T-311), over the rows of `timetable_grid`.

**CSV** is written as the reports are (`csv_writer`): UTF-8 with a byte-order mark, a comma and a decimal
point in English, a semicolon and a decimal comma in Czech, and a text a spreadsheet program would run as a
formula after an apostrophe. It is read with either separator, or with tabs, as a table pasted out of a
spreadsheet has them.

**XLSX** holds a sheet for the day types, one for each line and one for the duties. Times are spreadsheet
times, so they can be calculated with. No cell holds a formula, and none is run when a workbook is read: the
value the program stored beside it is taken.

**Limits.** A file comes from anyone, so its size, its rows and what a workbook unpacks to are bounded before
it is read (`MAX_BYTES`, `MAX_ROWS`, `MAX_UNPACKED`), and nothing is ever unpacked onto the disk.
"""

from __future__ import annotations

import csv
import io
from collections.abc import Callable, Iterable, Sequence
from datetime import date, datetime, time, timedelta
from typing import Any, Final
from zipfile import ZIP_DEFLATED, BadZipFile, ZipFile

from coypu_design.timetable.model import Timetable
from coypu_io_reports import timetable_grid as grid
from coypu_io_reports.csv_writer import (
    BOM,
    DECIMAL_MARKS,
    FORMULA_STARTS,
    ROW_END,
    SEPARATORS,
    TEXT_MARK,
    text_guarded_from_formulas,
)
from coypu_io_reports.timetable_cells import refusal
from coypu_io_reports.timetable_grid import Clock, Sheet, Span
from coypu_io_reports.timetable_reader import ReadTimetable, Row, read_rows
from coypu_io_reports.xlsx_writer import (
    CREATOR,
    FIXED_DATE,
    INTEGER_FORMAT,
    QUANTITY_FORMAT,
    _fixed_zip,
    _Modules,
    _set_number,
    _set_text,
)
from coypu_kernel.messages import MessageError

MAX_BYTES: Final = 32 * 1024 * 1024
MAX_UNPACKED: Final = 256 * 1024 * 1024
MAX_RATIO: Final = 200
"""A part of an archive that unpacks to more than this many times its size, and over a megabyte, is refused:
the parts of a workbook and of a feed do not repeat themselves that much."""
MAX_PARTS: Final = 2_000
MAX_ROWS: Final = 200_000
MAX_COLUMNS: Final = 5_200
SNIFFED_LINES: Final = 30
CLOCK_FORMAT: Final = "[h]:mm"
CLOCK_SECONDS_FORMAT: Final = "[h]:mm:ss"
SPAN_FORMAT: Final = "[mm]:ss"
NAME_WIDTH: Final = 28.0
CELL_WIDTH: Final = 9.0
SHEET_NAME_CHARS: Final = 31
_ILLEGAL_IN_NAME: Final = str.maketrans({mark: "_" for mark in "[]:*?/\\'"})


# --- CSV ----------------------------------------------------------------------------------------------------


def _csv_cell(cell: grid.Cell, mark: str) -> str:
    if cell is None:
        return ""
    if isinstance(cell, Clock):
        return grid.clock_text(cell.seconds)
    if isinstance(cell, Span):
        return grid.span_text(cell.seconds)
    if isinstance(cell, str):
        return text_guarded_from_formulas(cell)
    text = repr(cell).replace(".", mark)
    return text


def csv_bytes(sheets: Sequence[Sheet], language: str) -> bytes:
    stream = io.StringIO(newline="")
    stream.write(BOM)
    writer = csv.writer(stream, delimiter=SEPARATORS[language], lineterminator=ROW_END)
    for index, sheet in enumerate(sheets):
        if index:
            stream.write(ROW_END)
        for row in sheet.rows:
            if row:
                writer.writerow([_csv_cell(cell, DECIMAL_MARKS[language]) for cell in row])
            else:
                stream.write(ROW_END)
    return stream.getvalue().encode("utf-8")


def _decoded(data: bytes) -> str:
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        encodings: tuple[str, ...] = ("utf-16",)
    else:
        encodings = ("utf-8-sig", "cp1250")
    for encoding in encodings:
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise refusal("not_text")


def _unguarded(text: str) -> str:
    return text[1:] if text[:1] == TEXT_MARK and text[1:2] in FORMULA_STARTS else text


def _separator(text: str) -> str:
    lines = text.splitlines()[:SNIFFED_LINES]
    return max("\t;,", key=lambda mark: sum(line.count(mark) for line in lines))


def csv_rows(data: bytes, sheet: str = "") -> list[Row]:
    """The rows of a file; refused when it is too long or not a text."""
    if len(data) > MAX_BYTES:
        raise refusal("too_large", limit=MAX_BYTES // 1024 // 1024)
    text = _decoded(data)
    if "\x00" in text:
        raise refusal("not_text")
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=_separator(text))
    rows: list[Row] = []
    try:
        for cells in reader:
            if len(rows) >= MAX_ROWS:
                raise refusal("too_many_rows", limit=MAX_ROWS)
            _bounded(cells)
            rows.append(Row(sheet, reader.line_num, tuple(_unguarded(cell) for cell in cells)))
    except csv.Error as wrong:
        raise refusal("not_readable", reason=str(wrong)) from None
    return rows


def _bounded(cells: Sequence[Any]) -> None:
    if len(cells) > MAX_COLUMNS:
        raise refusal("too_many_columns", limit=MAX_COLUMNS)


# --- XLSX ---------------------------------------------------------------------------------------------------


def checked_archive(data: bytes) -> ZipFile:
    """The archive, when what it says it unpacks to is within the limits. A part never unpacks to more than it
    says, since `ZipFile` stops reading there."""
    if len(data) > MAX_BYTES:
        raise refusal("too_large", limit=MAX_BYTES // 1024 // 1024)
    try:
        archive = ZipFile(io.BytesIO(data))
    except (BadZipFile, ValueError, NotImplementedError, OSError):
        raise refusal("not_an_archive") from None
    parts = archive.infolist()
    packed = [part for part in parts if part.file_size > max(MAX_RATIO * part.compress_size, 1024 * 1024)]
    if len(parts) > MAX_PARTS or packed or sum(part.file_size for part in parts) > MAX_UNPACKED:
        raise refusal("unpacks_too_large", limit=MAX_UNPACKED // 1024 // 1024)
    if any(part.flag_bits & 0x1 for part in parts):
        raise refusal("encrypted")
    return archive


def _set_cell(cell: Any, value: grid.Cell, illegal: Any) -> None:
    if isinstance(value, str):
        _set_text(cell, value, illegal)
    elif isinstance(value, Clock | Span):
        _set_number(cell, value.seconds / grid.DAY_S)
        cell.number_format = (
            SPAN_FORMAT
            if isinstance(value, Span)
            else CLOCK_SECONDS_FORMAT
            if value.seconds % 60
            else CLOCK_FORMAT
        )
    elif value is not None:
        _set_number(cell, value)
        cell.number_format = INTEGER_FORMAT if isinstance(value, int) else QUANTITY_FORMAT


def _name(title: str, taken: set[str]) -> str:
    base = title.translate(_ILLEGAL_IN_NAME)[:SHEET_NAME_CHARS]
    name, number = base, 2
    while name.casefold() in taken:
        tail = f" {number}"
        name, number = base[: SHEET_NAME_CHARS - len(tail)] + tail, number + 1
    taken.add(name.casefold())
    return name


def xlsx_bytes(sheets: Sequence[Sheet], title: str, checkpoint: Callable[[], None] = lambda: None) -> bytes:
    """The workbook, the same bytes for equal sheets. Raises `ImportError` when openpyxl is not installed."""
    modules = _Modules()
    workbook = modules.Workbook()
    workbook.remove(workbook.active)
    bold = modules.Font(bold=True)
    taken: set[str] = set()
    for sheet in sheets:
        page = workbook.create_sheet(_name(sheet.title, taken))
        for at, row in enumerate(sheet.rows, start=1):
            checkpoint()
            for column, value in enumerate(row, start=1):
                if value is None or value == "":
                    continue
                cell = page.cell(row=at, column=column)
                _set_cell(cell, value, modules.ILLEGAL_CHARACTERS_RE)
                if column == 1:
                    cell.font = bold
        widest = max((len(row) for row in sheet.rows), default=1)
        for column in range(1, widest + 1):
            width = NAME_WIDTH if column == 1 else CELL_WIDTH
            page.column_dimensions[modules.get_column_letter(column)].width = width
        if sheet.header != (0, 0):
            page.freeze_panes = page.cell(row=sheet.header[0] + 1, column=sheet.header[1] + 1)
        page.page_setup.orientation = "landscape"
        page.page_setup.paperSize = page.PAPERSIZE_A4
    properties = workbook.properties
    properties.creator, properties.title, properties.lastModifiedBy = CREATOR, title, None
    properties.created = properties.modified = FIXED_DATE
    buffer = io.BytesIO()
    modules.ExcelWriter(workbook, ZipFile(buffer, "w", ZIP_DEFLATED, allowZip64=True)).save()
    return _fixed_zip(buffer.getvalue())


EPOCH: Final = datetime(1899, 12, 30)
MAX_TYPED_DAYS: Final = 10_000


def _read_cell(value: Any) -> Any:
    """A spreadsheet's date or duration as a clock time, whatever number of days it was typed as. A date of
    our time stays a text."""
    if isinstance(value, timedelta):
        return Clock(round(value.total_seconds())) if value >= timedelta(0) else str(value)
    if isinstance(value, datetime):
        past = round((value - EPOCH).total_seconds())
        if past < 61 * grid.DAY_S:
            past -= grid.DAY_S  # openpyxl adds the 29th of February 1900 that a spreadsheet counts
        return Clock(past) if 0 <= past < MAX_TYPED_DAYS * grid.DAY_S else str(value)
    if isinstance(value, time):
        return Clock(value.hour * 3600 + value.minute * 60 + value.second + (value.microsecond >= 500_000))
    if isinstance(value, bool | date):
        return str(value)
    return value


def xlsx_rows(data: bytes) -> list[Row]:
    """The rows of every sheet, an empty one between two sheets."""
    from openpyxl import load_workbook

    checked_archive(data).close()
    try:
        workbook = load_workbook(io.BytesIO(data), read_only=True, data_only=True, keep_links=False)
    except Exception as wrong:  # openpyxl raises what its XML and its parts raise
        raise refusal("not_readable", reason=type(wrong).__name__) from None
    found: list[Row] = []
    try:
        for page in workbook.worksheets:
            found.extend(_page_rows(page.title, page.iter_rows(values_only=True), len(found)))
            found.append(Row(page.title, 0, ()))
    except (BadZipFile, SyntaxError, ValueError, KeyError, TypeError, OverflowError) as wrong:
        if isinstance(wrong, MessageError):
            raise
        raise refusal("not_readable", reason=type(wrong).__name__) from None
    finally:
        workbook.close()
    return found


def _page_rows(title: str, rows: Iterable[tuple[Any, ...]], held: int) -> list[Row]:
    found = []
    for at, cells in enumerate(rows, start=1):
        if held + at > MAX_ROWS:
            raise refusal("too_many_rows", limit=MAX_ROWS)
        while cells and cells[-1] is None:
            cells = cells[:-1]
        _bounded(cells)
        found.append(Row(title, at, tuple(_read_cell(cell) for cell in cells)))
    return found


def read_csv(data: bytes, stored: Timetable | None = None) -> ReadTimetable:
    return read_rows(csv_rows(data), stored)


def read_xlsx(data: bytes, stored: Timetable | None = None) -> ReadTimetable:
    return read_rows(xlsx_rows(data), stored)
