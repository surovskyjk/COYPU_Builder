"""T-213 (ADR 0027 §8, contracts 1 and 2): the report's sections, built purely from a quantity result, its
estimate and a comparison.

The sections come in their fixed order, each once. Every cell is a text, an integer, a float or a `Decimal`; a
unit and a currency are columns of their own; the estimate's amounts are the `Decimal`s the estimate rounded,
untouched; every estimate total is shown beside its grouping. The labels resolve through the keyed tables,
whose English and Czech tables hold the same keys and fields (criterion 5), and a Czech report changes no
number. The package imports no spreadsheet library at module import (criterion 7).

The data here is synthetic: a few records with round values, and a small price list. The other report tests
import it.
"""

from __future__ import annotations

import string
import subprocess
import sys
from decimal import Decimal

import pytest

from coypu_design.cost.estimate import estimate
from coypu_design.cost.pricelist import load_pricelist
from coypu_design.quantities.compare import compare
from coypu_design.quantities.records import Other, Quantity, QuantityResult
from coypu_design.quantities.rules import MeasureRules
from coypu_io_reports import labels
from coypu_io_reports.model import (
    DEFAULT_SECTIONS,
    ENTITIES_PER_ROW,
    KINDS,
    SECTIONS,
    SI_UNITS,
    ReportInfo,
    build_sections,
    rules_section,
)

LIST_NAME = 'Report list, "quoted", with a comma'
LIST = f"""schema: coypu/pricelist/1
name: '{LIST_NAME}'
currency: EUR
decimals: 2
items:
  - code: TR
    name: 'Track, plain "line"'
    unit: m
    unit_price: "125.40"
    match:
      quantity: track.length
  - code: CUT
    name: =SUM(A1)
    unit: m3
    unit_price: "12.345"
    match:
      quantity: earthworks.cut
adjustments:
  - code: RISK
    name: Risk
    percent: 10
    applies_to: running
"""
PRICELIST = load_pricelist(LIST, source="report test")
SLOPE_ENTITIES = ENTITIES_PER_ROW + 5
UNPRICED_CODE = "surface.slope.area"


def _records(shift: float = 0.0) -> tuple[Quantity, ...]:
    records = [
        Quantity(
            "t1", "L-t1", "track.length", "length", 1000.0 + shift, "t1", 0.0, 1000.0, "new", None, "1.1"
        ),
        Quantity("t2", "L-t2", "track.length", "length", 250.5, "t2", 10.0, 260.5, "new", None, "1.2"),
        Quantity("c1", "L-c1", "earthworks.cut", "volume", 0.1, "t1", 0.0, 500.0, "new", None, "2.1"),
        Quantity("c2", "L-c2", "earthworks.cut", "volume", 0.2, "t1", 500.0, 1000.0, "new", None, "2.1"),
        Quantity("old", "L-old", "track.length", "length", 75.0, "t1", 0.0, 75.0, "existing", None, None),
    ]
    records += [
        Quantity(f"s{index:02d}", f"L-s{index:02d}", UNPRICED_CODE, "area", 1.5, None, None, None, "new")
        for index in range(SLOPE_ENTITIES)
    ]
    return tuple(records)


def result(variant: str = "variant-a", shift: float = 0.0, position: int = 7) -> QuantityResult:
    return QuantityResult(
        variant_id=variant,
        history_position=position,
        records=_records(shift),
        not_measured=(),
        wbs_template_hash=None,
        section_hashes=(),
    )


GROUP_BY = ("track", "code")
INFO = ReportInfo(
    project="Synthetic project",
    variant_name="Option A",
    date="2026-12-16",
    stale=True,
    pricelist=PRICELIST,
    compare_name="Option B",
)


def sections(
    *, chosen: tuple[str, ...] = SECTIONS, locale: str = "en", info: ReportInfo = INFO, group_by=GROUP_BY
):
    found = result()
    other = result("variant-b", shift=12.25, position=9)
    priced = estimate(found, PRICELIST, group_by=group_by)
    compared = compare(found, other, group_by, pricelist=PRICELIST)
    return build_sections(
        found, priced, compared, sections=chosen, group_by=group_by, locale=locale, info=info
    )


def table(built, section: str, key: str):
    (found,) = [item for item in built if item.key == section]
    (picked,) = [item for item in found.tables if item.key == key]
    return picked


def column(picked, key: str) -> list:
    index = [item.key for item in picked.columns].index(key)
    return [row[index] for row in picked.rows]


def test_the_sections_come_in_their_fixed_order_each_once():
    built = sections(chosen=("records", "summary", "compare", "records", "quantities"))
    assert [item.key for item in built] == ["summary", "quantities", "compare", "records"]
    assert DEFAULT_SECTIONS == ("quantities", "estimate")
    assert [item.key for item in sections(chosen=DEFAULT_SECTIONS)] == ["quantities", "estimate"]
    with pytest.raises(KeyError):
        sections(chosen=("quantities", "charts"))


def test_a_section_that_needs_the_estimate_or_the_comparison_is_refused_without_it():
    found = result()
    for name in ("estimate", "unpriced"):
        with pytest.raises(ValueError, match=name):
            build_sections(found, None, None, sections=(name,))
    with pytest.raises(ValueError, match="compare"):
        build_sections(found, None, None, sections=("compare",))
    assert [item.key for item in build_sections(found, None, None, sections=("summary", "records"))] == [
        "summary",
        "records",
    ]


def test_every_cell_is_a_value_and_every_row_fits_its_header():
    for section in sections():
        for picked in section.tables:
            assert picked.columns, (section.key, picked.key)
            for item in picked.columns:
                assert item.kind in KINDS
            for row in picked.rows:
                assert len(row) == len(picked.columns), (section.key, picked.key)
                for cell in row:
                    assert type(cell) in (str, int, float, Decimal), (section.key, picked.key, cell)


def test_a_unit_is_a_column_of_its_own_and_numbers_are_not_texts():
    built = sections()
    groups = table(built, "quantities", "groups")
    assert column(groups, "column.unit") == [SI_UNITS[item] for item in column(groups, "column.dimension")]
    assert all(type(value) is float for value in column(groups, "column.quantity"))
    lines = table(built, "estimate", "lines")
    assert set(column(lines, "column.currency")) == {"EUR"}
    assert all(type(value) is Decimal for value in column(lines, "column.amount"))


def test_the_quantities_are_the_engines_floats_unrounded():
    groups = table(sections(), "quantities", "groups")
    by_code = {(row[0], row[1]): row[5] for row in groups.rows}  # track, code -> quantity
    assert by_code[("t1", "earthworks.cut")] == 0.1 + 0.2  # 0.30000000000000004, the fsum of the two records
    assert by_code[("no station", UNPRICED_CODE)] == 1.5 * SLOPE_ENTITIES


def test_the_estimate_cells_are_the_estimates_own_decimals():
    found = result()
    priced = estimate(found, PRICELIST, group_by=GROUP_BY)
    built = build_sections(found, priced, None, sections=("estimate",), group_by=GROUP_BY)
    lines = table(built, "estimate", "lines")
    assert column(lines, "column.amount") == [line.amount for line in priced.lines]
    assert [str(value) for value in column(lines, "column.amount")] == [
        str(line.amount) for line in priced.lines
    ]
    assert column(lines, "column.quantity") == [line.quantity for line in priced.lines]
    subtotals = table(built, "estimate", "subtotals")
    assert column(subtotals, "column.subtotal") == [item.amount for item in priced.subtotals]
    totals = table(built, "estimate", "totals")
    assert column(totals, "column.amount") == [priced.priced_total, priced.total]


def test_every_estimate_total_is_shown_beside_its_grouping():
    built = sections()
    totals = table(built, "estimate", "totals")
    assert column(totals, "column.grouping") == ["track, code", "track, code"]
    captions = table(built, "summary", "captions")
    rows = {row[0]: row[1] for row in captions.rows}
    assert rows["Grouping"] == "track, code"
    ungrouped = table(sections(group_by=()), "estimate", "totals")
    assert column(ungrouped, "column.grouping") == ["none", "none"]
    wbs = table(sections(group_by=(("wbs", 1),)), "estimate", "totals")
    assert column(wbs, "column.grouping")[0] == "wbs:1"


def test_the_summary_names_the_project_the_list_and_a_stale_result():
    captions = table(sections(), "summary", "captions")
    rows = {row[0]: (row[1], row[2]) for row in captions.rows}
    assert rows["Project"] == ("Synthetic project", "")
    assert rows["Variant"] == ("Option A", "")
    assert rows["Variant id"] == ("variant-a", "")
    assert rows["History position"] == (7, "")
    assert rows["Report date"] == ("2026-12-16", "")
    assert rows["Stale"][0] == labels.EN["value.stale"]
    assert rows["Price list"] == (LIST_NAME, "")
    assert rows["Price list SHA-256"] == (PRICELIST.hash, "")
    priced = estimate(result(), PRICELIST, group_by=GROUP_BY)
    assert rows["Total with adjustments"] == (priced.total, "EUR")
    assert rows["Compared with"] == ("Option B", "")
    fresh = table(sections(info=ReportInfo(pricelist=PRICELIST)), "summary", "captions")
    assert "Stale" not in {row[0] for row in fresh.rows}


def test_the_unpriced_rows_name_at_most_twenty_entities_then_count_the_rest():
    unpriced = table(sections(), "unpriced", "unpriced")
    (row,) = unpriced.rows
    assert row[:5] == (UNPRICED_CODE, "area", "m2", Decimal("37.500000"), SLOPE_ENTITIES)
    named = row[5].split("; ")
    assert named[:ENTITIES_PER_ROW] == [f"s{index:02d}" for index in range(ENTITIES_PER_ROW)]
    assert named[ENTITIES_PER_ROW:] == [f"+{SLOPE_ENTITIES - ENTITIES_PER_ROW}"]
    labelled = ReportInfo(pricelist=PRICELIST, entity_labels={"s00": "Slope 0"})
    (row,) = table(sections(info=labelled), "unpriced", "unpriced").rows
    assert row[5].startswith("Slope 0; s01")


def test_the_comparison_has_b_minus_a_and_the_amounts():
    built = sections()
    total = table(built, "compare", "total")
    by_code = {row[0]: row[3:] for row in total.rows}
    assert by_code["track.length"] == (1325.5, 1337.75, 12.25)
    amount_totals = table(built, "compare", "amount_totals")
    (row,) = amount_totals.rows
    assert row[4] == row[3] - row[2]


def test_the_records_section_holds_every_record_with_empty_cells_for_missing_values():
    records = table(sections(), "records", "records")
    assert len(records.rows) == len(_records())
    first, slope = records.rows[0], records.rows[-1]
    assert first[:6] == ("t1", "L-t1", "track.length", "length", "m", 1000.0)
    assert slope[6:9] == ("", "", "")


def test_codes_and_names_are_kept_and_labels_come_from_the_table():
    built = sections()
    lines = table(built, "estimate", "lines")
    assert set(column(lines, "column.item_name")) == {'Track, plain "line"', "=SUM(A1)"}
    for section in built:
        assert section.title == labels.EN[f"section.{section.key}"]
        for picked in section.tables:
            for item in picked.columns:
                if item.key == "key.wbs_depth":
                    continue
                assert item.label == labels.EN[item.key]


def test_the_czech_report_has_the_czech_labels_and_the_same_numbers():
    english, czech = sections(), sections(locale="cs")
    for en_section, cs_section in zip(english, czech, strict=True):
        assert cs_section.title == labels.CS[f"section.{cs_section.key}"]
        for en_table, cs_table in zip(en_section.tables, cs_section.tables, strict=True):
            assert [item.label for item in cs_table.columns] == [
                labels.CS[item.key] for item in cs_table.columns
            ]
            for en_row, cs_row in zip(en_table.rows, cs_table.rows, strict=True):
                assert [cell for cell in en_row if not isinstance(cell, str)] == [
                    cell for cell in cs_row if not isinstance(cell, str)
                ]
    groups = table(czech, "quantities", "groups")
    assert "bez staničení" in column(groups, "key.track")
    assert table(czech, "summary", "captions").rows[0][0] == "Projekt"


def _fields(text: str) -> set[str]:
    return {name for _literal, name, _spec, _conv in string.Formatter().parse(text) if name}


def test_the_label_tables_have_the_same_keys_and_fields():
    assert set(labels.TABLES) == {"en", "cs"}
    assert set(labels.EN) == set(labels.CS)
    for key in labels.EN:
        assert _fields(labels.EN[key]) == _fields(labels.CS[key]), key
        assert labels.CS[key].strip(), key
    with pytest.raises(KeyError):
        labels.tr("column.code", "de")


def test_importing_the_package_loads_no_spreadsheet_library():
    code = (
        "import sys\n"
        "import coypu_io_reports, coypu_io_reports.csv_writer, coypu_io_reports.xlsx_writer\n"
        "import coypu_io_reports.files, coypu_io_reports.labels, coypu_io_reports.message_keys\n"
        "print(sorted(name for name in sys.modules if name.split('.')[0] in ('openpyxl', 'xlsxwriter')))\n"
    )
    done = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, timeout=120, check=False
    )
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "[]"


# --- the measuring rules (T-322) ----------------------------------------------------------------------------


def _beds(rules: MeasureRules) -> QuantityResult:
    """A track's ballast of 100 m3, 90 without its sleepers, and a turnout's own bed of 8 m3."""
    values = {"included": 100.0, "deducted": 90.0}
    basis = rules.ballast_sleepers
    other = tuple(Other(name, value) for name, value in values.items() if name != basis)
    code = "layer.ballast.volume"
    records = (
        Quantity("t1", "L-t1", code, "volume", values[basis], "t1", 0.0, 50.0, basis=basis, other=other),
        Quantity("j1", "L-j1", code, "volume", 8.0, "t1", 20.0, 30.0, facts={"junction": "turnout"}),
    )
    return QuantityResult("variant-a", 7, records, (), None, (), rules)


@pytest.mark.parametrize(
    ("locale", "without", "beds", "own"),
    [
        (
            "en",
            "without the space its sleepers take",
            "the turnouts' own beds of 8.000 m3 hold their bearers' space",
            "with the space their bearers take",
        ),
        (
            "cs",
            "bez prostoru pražců",
            "vlastní lože výhybek o objemu 8,000 m3 obsahují prostor svých pražců",
            "včetně prostoru výhybkových pražců",
        ),
    ],
)
def test_a_report_says_how_much_of_the_ballast_still_holds_its_bearers(locale, without, beds, own):
    found = _beds(MeasureRules(ballast_sleepers="deducted"))
    quantities, records = build_sections(
        found, None, None, sections=("quantities", "records"), locale=locale, info=INFO
    )
    (row,) = quantities.tables[0].rows
    assert row[-1] == f"{without}; {beds}" and 98.0 in row
    assert {line[-1] for line in records.tables[0].rows} == {without, own}
    (sheet,) = rules_section(found, locale)
    assert [line[1:3] for line in sheet.tables[0].rows] == [(without, 98.0), (own, 8.0)]


def test_by_the_default_rules_no_table_has_a_column_more():
    found = _beds(MeasureRules())
    for section in build_sections(found, None, None, sections=("quantities", "records"), info=INFO):
        for table in section.tables:
            assert "Measured" not in [column.label for column in table.columns]
