"""T-213 (ADR 0027 §8, contract 3, criteria 2 and 5): the CSV report.

A file starts with a UTF-8 byte-order mark, separates fields with a comma (a semicolon in Czech) and ends each
row with CR LF. A single file holds every section after its `# <section>` line, the sections and the tables of
a section separated by a blank line; a folder holds one `<stem>_<section>.csv` per section. Parsed back with
`csv`, the files give the same values: a float by its `repr`, so the engine's last bit survives, a `Decimal`
as it is, and a label with a comma and a quote. A Czech CSV parsed with a semicolon and a decimal comma gives
the English one's values.

A text a spreadsheet program would run as a formula (one that begins with `=`, `+`, `-`, `@`, a tab or a CR)
is written after an apostrophe; every other text round-trips as it is, and a number, a negative one included,
is never guarded.
"""

from __future__ import annotations

import csv
import io
from decimal import Decimal
from pathlib import Path

from coypu_io_reports.csv_writer import (
    BOM,
    FORMULA_STARTS,
    cell_text,
    csv_files,
    folder_name,
    report_bytes,
    section_bytes,
    text_guarded_from_formulas,
)
from coypu_io_reports.model import MONEY, QUANTITY, Column, ReportSection, ReportTable
from test_reports_model import LIST_NAME, sections

Parsed = dict[str, list[list[list[str]]]]


def parse_report(data: bytes, locale: str = "en") -> Parsed:
    """A single-file report as {section: [table: [row]]}, the header row first in each table."""
    text = data.decode("utf-8")
    assert text.startswith(BOM)
    rows = csv.reader(io.StringIO(text[len(BOM) :], newline=""), delimiter="," if locale == "en" else ";")
    found: Parsed = {}
    current: list[list[list[str]]] | None = None
    for row in rows:
        if len(row) == 1 and row[0].startswith("# "):
            current = found.setdefault(row[0][2:], [[]])
        elif not row:
            if current is not None and current[-1]:
                current.append([])
        else:
            assert current is not None
            current[-1].append(row)
    return {key: [rows for rows in tables if rows] for key, tables in found.items()}


def parse_section(data: bytes, locale: str = "en") -> list[list[list[str]]]:
    """A section's own file as its tables."""
    text = data.decode("utf-8")
    assert text.startswith(BOM)
    tables: list[list[list[str]]] = [[]]
    for row in csv.reader(
        io.StringIO(text[len(BOM) :], newline=""), delimiter="," if locale == "en" else ";"
    ):
        if not row:
            tables.append([])
        else:
            tables[-1].append(row)
    return tables


def _expected(section) -> list[list[list[str]]]:
    return [
        [[item.label for item in picked.columns], *[[cell_text(cell) for cell in row] for row in picked.rows]]
        for picked in section.tables
    ]


def test_the_file_has_a_bom_commas_and_crlf_row_ends():
    data = report_bytes(sections())
    assert data.startswith(b"\xef\xbb\xbf# summary\r\n")
    text = data.decode("utf-8")
    assert "\n" not in text.replace("\r\n", "")
    assert text.endswith("\r\n")
    lines = text[1:].split("\r\n")
    headers = [index for index, line in enumerate(lines) if line.startswith("# ")]
    assert [lines[index] for index in headers] == [f"# {item.key}" for item in sections()]
    assert all(lines[index - 1] == "" for index in headers[1:])  # a blank line before each later section
    assert lines[headers[1] + 1] == "Track,Quantity code,Quantity code,Dimension,Unit,Quantity,Records"


def test_a_single_file_parses_back_into_every_sections_values():
    built = sections()
    parsed = parse_report(report_bytes(built))
    assert list(parsed) == [item.key for item in built]
    for section in built:
        assert parsed[section.key] == _expected(section), section.key


def test_floats_are_written_by_repr_and_decimals_as_they_are():
    parsed = parse_report(report_bytes(sections()))
    groups = parsed["quantities"][0]
    by_code = {(row[0], row[1]): row[5] for row in groups[1:]}
    assert by_code[("t1", "earthworks.cut")] == "0.30000000000000004"
    assert float(by_code[("t1", "earthworks.cut")]) == 0.1 + 0.2
    assert cell_text(1e-07) == "1e-07" and cell_text(1234567.125) == "1234567.125"  # no grouping
    assert cell_text(Decimal("1250.40")) == "1250.40" and cell_text(Decimal("0.000000")) == "0.000000"
    assert cell_text(Decimal("1E+3")) == "1000" and cell_text(12) == "12"


def test_a_label_with_a_comma_and_a_quote_round_trips():
    data = report_bytes(sections())
    assert b'"Report list, ""quoted"", with a comma"' in data
    captions = parse_report(data)["summary"][0]
    assert [LIST_NAME, ""] == {row[0]: row[1:] for row in captions}["Price list"]
    lines = parse_report(data)["estimate"][0]
    assert {row[3] for row in lines[1:]} == {'Track, plain "line"', "'=SUM(A1)"}


def test_a_folder_holds_one_file_per_section(tmp_path: Path):
    built = sections()
    files = csv_files(built, tmp_path, folder=True, stem="plan", locale="en")
    assert [path.name for path, _data in files] == [f"plan_{item.key}.csv" for item in built]
    assert folder_name("plan", "estimate") == "plan_estimate.csv"
    for (path, data), section in zip(files, built, strict=True):
        assert path.parent == tmp_path
        assert data == section_bytes(section)
        assert data.startswith(b"\xef\xbb\xbf") and not data.startswith(b"\xef\xbb\xbf#")
        assert parse_section(data) == _expected(section)
    single = csv_files(built, tmp_path / "all.csv", folder=False, stem="plan")
    assert single == ((tmp_path / "all.csv", report_bytes(built)),)


def test_a_czech_file_uses_semicolons_and_decimal_commas_and_holds_the_same_values():
    built = sections()
    english = parse_report(report_bytes(built))
    czech_bytes = report_bytes(sections(locale="cs"), "cs")
    assert b";" in czech_bytes and b"0,30000000000000004" in czech_bytes
    czech = parse_report(czech_bytes, "cs")
    numbers = 0
    for section in built:
        for picked, en_table, cs_table in zip(
            section.tables, english[section.key], czech[section.key], strict=True
        ):
            for row, en_row, cs_row in zip(picked.rows, en_table[1:], cs_table[1:], strict=True):
                for cell, en_cell, cs_cell in zip(row, en_row, cs_row, strict=True):
                    if isinstance(cell, str):
                        continue
                    numbers += 1
                    assert cs_cell.replace(",", ".") == en_cell == cell_text(cell)
                    assert cs_cell == en_cell.replace(".", ",")
    assert numbers > 100
    assert czech["summary"][0][0] == ["Údaj", "Hodnota", "Jednotka"]


def test_a_text_a_spreadsheet_would_run_is_written_after_an_apostrophe():
    for text, written in (
        ("=SUM(A1)", "'=SUM(A1)"),
        ("@cmd", "'@cmd"),
        ("-", "'-"),
        ("+x", "'+x"),
        ("\tx", "'\tx"),
        ("\rx", "'\rx"),
    ):
        assert cell_text(text) == written and cell_text(text, "cs") == written
        assert text_guarded_from_formulas(text) == written
    for text in ("", "a-b", "x=1", "'quoted", " =padded", 'Track, plain "line"', "1.5"):
        assert cell_text(text) == text
    assert FORMULA_STARTS == frozenset("=+-@\t\r")


def _guard_section() -> ReportSection:
    columns = (
        Column("name", "Name"),
        Column("track", "@cmd"),
        Column("value", "Value", QUANTITY),
        Column("amount", "Amount", MONEY),
    )
    rows = (
        ("=SUM(A1)", "@cmd", -0.30000000000000004, Decimal("-12.50")),
        ("-", "+x", -1e-07, Decimal("-0.000001")),
        ('plain, "quoted"', "t1", 2.5, Decimal("3.00")),
    )
    return ReportSection("estimate", "Estimate", (ReportTable("lines", columns, rows),))


def test_a_guarded_report_writes_the_marked_texts_and_leaves_negative_numbers_exact():
    section = _guard_section()
    english = parse_section(section_bytes(section))[0]
    assert english[1] == ["'=SUM(A1)", "'@cmd", "-0.30000000000000004", "-12.50"]
    assert english[2] == ["'-", "'+x", "-1e-07", "-0.000001"]
    assert english[3] == ['plain, "quoted"', "t1", "2.5", "3.00"]
    assert english[0][1] == "@cmd"  # a header is the label table's own text, not a cell
    czech = parse_section(section_bytes(section, "cs"), "cs")[0]
    assert czech[1] == ["'=SUM(A1)", "'@cmd", "-0,30000000000000004", "-12,50"]
    assert czech[2] == ["'-", "'+x", "-1e-07", "-0,000001"]
    assert float(czech[1][2].replace(",", ".")) == -(0.1 + 0.2)
    assert Decimal(czech[1][3].replace(",", ".")) == Decimal("-12.50")


def test_every_text_that_needs_no_guard_round_trips_as_it_is():
    built = sections()
    parsed = parse_report(report_bytes(built))
    plain = guarded = 0
    for section in built:
        for picked, table in zip(section.tables, parsed[section.key], strict=True):
            for row, read in zip(picked.rows, table[1:], strict=True):
                for cell, text in zip(row, read, strict=True):
                    if not isinstance(cell, str):
                        continue
                    if cell[:1] in FORMULA_STARTS:
                        guarded += 1
                        assert text == "'" + cell
                    else:
                        plain += 1
                        assert text == cell
    assert plain > 100 and guarded > 0
