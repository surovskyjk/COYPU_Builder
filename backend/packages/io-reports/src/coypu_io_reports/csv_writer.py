"""The CSV report (ADR 0027 §8, T-213 contract 3), with the standard library's `csv` module.

A report is one file per section in a folder (`<stem>_<section>.csv`), or one file that holds every section,
each after a `# <section>` line and separated from the one before by a blank line. Within a section, the
tables follow each other, separated by a blank line, each with its header row.

Every file is UTF-8 with a byte-order mark, so that a spreadsheet program opens it with the right encoding,
and its rows end with CR LF as RFC 4180 asks, quoted only where a field needs it. An English report uses a
comma between fields and a decimal point; a Czech one uses a semicolon and a decimal comma, as Czech
spreadsheet programs expect (P4-D12). A number has no grouping: a float is written by `repr` and a `Decimal`
as it is (`cells.number_text`).

A text can come from a file someone else made (an imported list's item names, a shared project's names), and a
spreadsheet program runs a field that begins with `=`, `+`, `-` or `@` as a formula. Such a text, and one that
begins with a tab or a carriage return, is written after an apostrophe, which the program shows as text. Only
texts are guarded: a negative number is a number cell and stays as it is. The XLSX writer needs no guard,
since its text cells cannot hold a formula.
"""

from __future__ import annotations

import csv
import io
from collections.abc import Sequence
from pathlib import Path
from typing import Final

from coypu_io_reports.cells import number_text
from coypu_io_reports.labels import CZECH, ENGLISH
from coypu_io_reports.model import Cell, ReportSection

BOM: Final = "\ufeff"
ROW_END: Final = "\r\n"
SUFFIX: Final = ".csv"
SEPARATORS: Final = {ENGLISH: ",", CZECH: ";"}
DECIMAL_MARKS: Final = {ENGLISH: ".", CZECH: ","}
FORMULA_STARTS: Final = frozenset("=+-@\t\r")
TEXT_MARK: Final = "'"


def text_guarded_from_formulas(text: str) -> str:
    """The text after an apostrophe when a spreadsheet program would run it as a formula, else as it is."""
    if text[:1] in FORMULA_STARTS:
        return TEXT_MARK + text
    return text


def cell_text(cell: Cell, locale: str = ENGLISH) -> str:
    """A cell as its CSV field: a text guarded from formulas, a number with the language's decimal mark."""
    if isinstance(cell, str):
        return text_guarded_from_formulas(cell)
    text = number_text(cell)
    mark = DECIMAL_MARKS[locale]
    return text if mark == "." else text.replace(".", mark)


def _write_section(stream: io.StringIO, section: ReportSection, locale: str) -> None:
    writer = csv.writer(
        stream, delimiter=SEPARATORS[locale], quotechar='"', quoting=csv.QUOTE_MINIMAL, lineterminator=ROW_END
    )
    for index, table in enumerate(section.tables):
        if index:
            stream.write(ROW_END)
        writer.writerow([column.label for column in table.columns])
        for row in table.rows:
            writer.writerow([cell_text(cell, locale) for cell in row])


def section_bytes(section: ReportSection, locale: str = ENGLISH) -> bytes:
    """One section as a file of its own."""
    stream = io.StringIO(newline="")
    stream.write(BOM)
    _write_section(stream, section, locale)
    return stream.getvalue().encode("utf-8")


def report_bytes(sections: Sequence[ReportSection], locale: str = ENGLISH) -> bytes:
    """Every section in one file, each after its `# <section>` line, separated by a blank line."""
    stream = io.StringIO(newline="")
    stream.write(BOM)
    for index, section in enumerate(sections):
        if index:
            stream.write(ROW_END)
        stream.write(f"# {section.key}{ROW_END}")
        _write_section(stream, section, locale)
    return stream.getvalue().encode("utf-8")


def folder_name(stem: str, section: str) -> str:
    """The file name of a section in a folder report."""
    return f"{stem}_{section}{SUFFIX}"


def csv_files(
    sections: Sequence[ReportSection], target: Path, *, folder: bool, stem: str, locale: str = ENGLISH
) -> tuple[tuple[Path, bytes], ...]:
    """The files of a CSV report and their bytes: one per section in the folder `target`, or `target`
    alone."""
    if folder:
        return tuple(
            (target / folder_name(stem, section.key), section_bytes(section, locale)) for section in sections
        )
    return ((target, report_bytes(sections, locale)),)
