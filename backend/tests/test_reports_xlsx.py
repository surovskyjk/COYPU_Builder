"""T-213 (ADR 0027 §8, contract 4, criteria 3 and 5): the XLSX report, read back with openpyxl.

One sheet per section, named by its key; the values equal the CSV's (a float to its last bit, although
openpyxl alone would write 16 digits); no cell holds a formula, not even a text that begins with `=`; the
number formats follow the column's kind; the header row is bold and frozen. Two workbooks of the same sections
are byte-identical, because the document properties and the zip entries carry the fixed date 1980-01-01, and
two of different dates differ only in the summary's date cell. A Czech workbook holds the English one's
numbers.
"""

from __future__ import annotations

import io
import re
import zipfile
from dataclasses import replace
from decimal import Decimal

import pytest

from coypu_design.cost.estimate import estimate
from coypu_design.cost.pricelist import load_pricelist
from coypu_io_reports.csv_writer import report_bytes, text_guarded_from_formulas
from coypu_io_reports.model import MONEY, PRICE, QUANTITY, build_sections
from coypu_io_reports.xlsx_writer import (
    FIXED_DATE,
    ZIP_DATE,
    money_format,
    price_format,
    xlsx_available,
    xlsx_bytes,
)
from test_reports_csv import parse_report
from test_reports_model import INFO, LIST, result, sections

openpyxl = pytest.importorskip("openpyxl", reason="the xlsx extra is not installed")


def _load(data: bytes):
    return openpyxl.load_workbook(io.BytesIO(data))


def _tables(sheet) -> list[list[list]]:
    """The sheet's tables: runs of rows separated by an empty row."""
    tables: list[list[list]] = [[]]
    for row in sheet.iter_rows():
        values = [cell.value for cell in row]
        if all(value is None for value in values):
            tables.append([])
        else:
            tables[-1].append(row)
    return [rows for rows in tables if rows]


def _equal(xlsx_value, csv_text: str) -> bool:
    if xlsx_value is None:
        return csv_text == ""
    if isinstance(xlsx_value, str):
        return text_guarded_from_formulas(xlsx_value) == csv_text  # the CSV alone guards a formula-like text
    if isinstance(xlsx_value, float) and not re.fullmatch(r"-?\d+(\.\d+)?", csv_text):
        return repr(xlsx_value) == csv_text  # a float in exponent form, as `repr` writes it
    return Decimal(repr(xlsx_value)) == Decimal(csv_text)


def test_openpyxl_is_installed_so_the_xlsx_tests_run():
    assert xlsx_available()


def test_one_sheet_per_section_with_the_csv_values():
    built = sections()
    workbook = _load(xlsx_bytes(built))
    assert workbook.sheetnames == [item.key for item in built]
    parsed = parse_report(report_bytes(built))
    for section in built:
        tables = _tables(workbook[section.key])
        assert len(tables) == len(parsed[section.key]), section.key
        for rows, expected in zip(tables, parsed[section.key], strict=True):
            assert len(rows) == len(expected), section.key
            for row, texts in zip(rows, expected, strict=True):
                values = [cell.value for cell in row][: len(texts)]
                values += [None] * (len(texts) - len(values))
                assert all(_equal(value, text) for value, text in zip(values, texts, strict=True)), (
                    section.key,
                    values,
                    texts,
                )


def test_a_float_keeps_its_last_bit():
    workbook = _load(xlsx_bytes(sections()))
    values = [cell.value for row in workbook["quantities"].iter_rows() for cell in row]
    assert 0.1 + 0.2 in values  # 0.30000000000000004, which 16 digits would write as 0.3
    assert any(type(value) is float and value == 0.1 + 0.2 for value in values)


def test_no_cell_holds_a_formula_and_numbers_are_numbers():
    built = sections()
    workbook = _load(xlsx_bytes(built))
    texts = []
    for sheet in workbook.worksheets:
        for row in sheet.iter_rows():
            for cell in row:
                assert cell.data_type != "f", (sheet.title, cell.coordinate, cell.value)
                if isinstance(cell.value, str):
                    texts.append(cell.value)
    assert "=SUM(A1)" in texts  # an item name that begins with `=` is kept as a text
    estimate = next(item for item in built if item.key == "estimate")
    subtotals = next(item for item in estimate.tables if item.key == "subtotals")
    sheet_subtotals = _tables(workbook["estimate"])[1]
    amounts = [row[2].value for row in sheet_subtotals[1:]]
    assert all(isinstance(value, float | int) for value in amounts)
    assert [Decimal(repr(value)) for value in amounts] == [row[2] for row in subtotals.rows]
    with zipfile.ZipFile(io.BytesIO(xlsx_bytes(built))) as archive:
        for name in archive.namelist():
            if name.startswith("xl/worksheets/"):
                assert b"<f>" not in archive.read(name) and b"<f " not in archive.read(name)


def test_number_formats_follow_the_column_kind_and_the_header_is_bold_and_frozen():
    built = sections()
    workbook = _load(xlsx_bytes(built))
    checked = {QUANTITY: 0, MONEY: 0, PRICE: 0}
    for section in built:
        sheet = workbook[section.key]
        assert sheet.freeze_panes == "A2"
        assert all(cell.font.bold for cell in next(sheet.iter_rows(min_row=1, max_row=1)) if cell.value)
        for picked, rows in zip(section.tables, _tables(sheet), strict=True):
            assert all(cell.font.bold for cell in rows[0] if cell.value is not None)
            for row in rows[1:]:
                for item, cell in zip(picked.columns, row, strict=False):
                    if cell.value is None or isinstance(cell.value, str):
                        continue
                    if item.kind == QUANTITY:
                        assert cell.number_format == "0.000", (section.key, item.key)
                    elif item.kind == MONEY:
                        assert cell.number_format == "#,##0.00", (section.key, item.key)
                    elif item.kind == PRICE:
                        assert cell.number_format == price_format(2), (section.key, item.key)
                    else:
                        continue
                    checked[item.kind] += 1
        assert all(sheet.column_dimensions[letter].width > 0 for letter in "ABC")
    assert all(count > 0 for count in checked.values()), checked
    assert money_format(2) == "#,##0.00" and money_format(0) == "#,##0" and money_format(3) == "#,##0.000"
    assert price_format(2) == "#,##0.00######"


def test_two_workbooks_of_the_same_sections_are_byte_identical():
    built = sections()
    assert xlsx_bytes(built) == xlsx_bytes(sections())


def test_the_document_properties_and_the_zip_entries_carry_the_fixed_date():
    data = xlsx_bytes(sections())
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        assert {info.date_time for info in archive.infolist()} == {ZIP_DATE}
        core = archive.read("docProps/core.xml").decode("utf-8")
    assert "<dcterms:created" in core and "<dcterms:modified" in core
    stamps = re.findall(r"<dcterms:(created|modified)[^>]*>([^<]*)<", core)
    assert sorted(stamps) == [("created", "1980-01-01T00:00:00Z"), ("modified", "1980-01-01T00:00:00Z")]
    assert "lastModifiedBy" not in core
    properties = _load(data).properties
    assert properties.created == FIXED_DATE and properties.modified == FIXED_DATE
    assert properties.creator == "COYPU Builder"


def test_two_dates_differ_only_in_the_summarys_date_cell():
    first = _load(xlsx_bytes(sections(info=INFO)))
    second = _load(xlsx_bytes(sections(info=replace(INFO, date="2027-01-31"))))
    differing = []
    for sheet in first.worksheets:
        other = second[sheet.title]
        assert sheet.max_row == other.max_row and sheet.max_column == other.max_column
        for row, other_row in zip(sheet.iter_rows(), other.iter_rows(), strict=True):
            for cell, other_cell in zip(row, other_row, strict=True):
                if cell.value != other_cell.value:
                    differing.append((sheet.title, cell.coordinate, cell.value, other_cell.value))
    assert differing == [("summary", "B6", "2026-12-16", "2027-01-31")]


def test_a_czech_workbook_holds_the_english_numbers():
    english = _load(xlsx_bytes(sections()))
    czech = _load(xlsx_bytes(sections(locale="cs")))
    numbers = 0
    for sheet, cs_sheet in zip(english.worksheets, czech.worksheets, strict=True):
        for row, cs_row in zip(sheet.iter_rows(), cs_sheet.iter_rows(), strict=True):
            for cell, cs_cell in zip(row, cs_row, strict=True):
                if isinstance(cell.value, int | float):
                    numbers += 1
                    assert cs_cell.value == cell.value and type(cs_cell.value) is type(cell.value)
                    assert cs_cell.number_format == cell.number_format
    assert numbers > 100
    assert czech["Souhrn"]["A1"].value == "Údaj"


def test_a_list_with_no_decimals_formats_money_without_places():
    whole = load_pricelist(LIST.replace("decimals: 2", "decimals: 0"), source="whole")
    found = result()
    built = build_sections(found, estimate(found, whole), None, sections=("summary", "estimate"))
    workbook = _load(xlsx_bytes(built))
    lines = _tables(workbook["estimate"])[0]
    amount = [cell.value for cell in lines[0]].index("Amount")
    assert {row[amount].number_format for row in lines[1:]} == {"#,##0"}
    totals = {row[0].value: row[1] for row in _tables(workbook["summary"])[0]}
    assert totals["Total with adjustments"].number_format == "#,##0"
