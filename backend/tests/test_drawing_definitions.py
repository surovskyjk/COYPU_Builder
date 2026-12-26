"""The sheet and drawing-style definitions (T-215 A, contracts A6 and A7): papers, parity, formats,
refusals."""

from __future__ import annotations

import pytest

from coypu_drafting.definitions import (
    DrawingDefinitionError,
    DrawingDefinitions,
    load_drawing_style,
    load_sheet_template,
)
from coypu_drafting.formats import format_date, parse_label, render_label
from coypu_io_drawings.catalogue import read_catalogue
from coypu_kernel.messages import MessageError
from drafting_support import definitions

A_SIZES = {
    "a0_landscape": (1189.0, 841.0),
    "a1_landscape": (841.0, 594.0),
    "a2_landscape": (594.0, 420.0),
    "a3_landscape": (420.0, 297.0),
    "a4_portrait": (210.0, 297.0),
}

CUSTOM_SHEET = """\
schema: coypu/sheet/1
name: custom
paper: {width_mm: 297, height_mm: 1189}
margins_mm: {left: 10, right: 10, top: 10, bottom: 10}
frame: {pen: frame}
title_block:
  cells: []
revision_table:
  position: {x_mm: 20, y_mm: 20}
  columns:
    - {name: rev, width_mm: 10}
    - {name: date, width_mm: 20}
    - {name: description, width_mm: 100}
    - {name: by, width_mm: 20}
  row_height_mm: 6
  max_rows: 4
fields: {}
drawing_area: {x_mm: 10, y_mm: 10, w_mm: 277, h_mm: 1169}
"""


@pytest.mark.parametrize("name", sorted(A_SIZES))
def test_each_template_has_the_a_size_and_landscape_swaps_it(name: str) -> None:
    template = definitions().template(definitions().builtin[name])
    width, height = A_SIZES[name]
    assert abs(template.paper.width_mm - width) <= 0.01
    assert abs(template.paper.height_mm - height) <= 0.01


def test_a_custom_paper_of_297_by_1189_millimetres_loads() -> None:
    template = load_sheet_template(CUSTOM_SHEET, source="custom.yaml")
    assert (template.paper.width_mm, template.paper.height_mm) == (297.0, 1189.0)
    assert template.paper.size == "custom"


def test_both_styles_declare_the_same_label_keys_layers_pens_and_statuses() -> None:
    defs = definitions()
    english = defs.style(defs.builtin["neutral"])
    czech = defs.style(defs.builtin["neutral_cs"])
    # the Czech names the area codes and the VPI symbol, which the English shows as they are (T-315)
    more = {key for key in czech.labels if key.startswith("area.")} | {"legend.symbol.vpi"}
    assert set(english.labels) == set(czech.labels) - more
    assert [layer.name for layer in english.layers] == [layer.name for layer in czech.layers]
    assert set(english.pens) == set(czech.pens)
    assert set(english.statuses) == set(czech.statuses)
    assert set(english.text_roles) == set(czech.text_roles)
    assert set(english.symbols) == set(czech.symbols)


def test_the_chainage_is_km_13_000_in_english_and_czech() -> None:
    defs = definitions()
    english = defs.style(defs.builtin["neutral"])
    czech = defs.style(defs.builtin["neutral_cs"])
    chainage = {"station": 13000.0}
    assert (
        render_label("label.chainage", english.labels["label.chainage"], chainage, english.number_formats)
        == "km 13.000"
    )
    assert (
        render_label("label.chainage", czech.labels["label.chainage"], chainage, czech.number_formats)
        == "km 13,000"
    )


def test_a_length_of_1234_5_metres_is_1234_50_and_1234_comma_50() -> None:
    defs = definitions()
    english = defs.style(defs.builtin["neutral"])
    czech = defs.style(defs.builtin["neutral_cs"])
    length = {"length": 1234.5}
    assert (
        render_label("label.length", english.labels["label.length"], length, english.number_formats)
        == "L = 1234.50"
    )
    assert (
        render_label("label.length", czech.labels["label.length"], length, czech.number_formats)
        == "L = 1234,50"
    )


def test_the_czech_date_is_15_12_2026_and_the_english_one_is_iso() -> None:
    defs = definitions()
    english = defs.style(defs.builtin["neutral"]).number_formats.date_format
    czech = defs.style(defs.builtin["neutral_cs"]).number_formats.date_format
    assert format_date("2026-12-15", czech) == "15.12.2026"
    assert format_date("2026-12-15", english) == "2026-12-15"


def test_a_non_iso_value_is_shown_as_it_is() -> None:
    czech = "%d.%m.%Y"
    for value in ("15/12/2026", "2026-02-30", "20261215", "15.12.2026"):
        assert format_date(value, czech) == value


def test_a_percent_pair_is_a_literal_percent_sign_and_year_two_digits_is_y() -> None:
    assert format_date("2026-12-05", "%d%%, %y") == "05%, 26"


def test_a_refused_date_directive_names_it_and_points_at_its_value() -> None:
    base = _style_text()
    text = base.replace('date_format: "%Y-%m-%d"', 'date_format: "%B"')
    error = _refusal(text, sheet=False)
    line = text.splitlines()[error.line - 1]
    assert error.key == "drawing_style.date_format"
    assert "%B" in str(error)
    assert error.column == line.index('"%B"') + 1


def test_a_label_brace_is_literal_when_doubled_and_a_field_takes_no_attribute() -> None:
    assert parse_label("label.datum", "A {{B}}") == ("A {B}",)
    with pytest.raises(MessageError) as refused:
        parse_label("label.radius", "R {radius.__class__}")
    assert refused.value.key == "drawing_style.label_field"


def test_a_chainage_field_takes_no_format_spec() -> None:
    with pytest.raises(MessageError) as refused:
        parse_label("label.chainage", "{station:.1f}")
    assert refused.value.key == "drawing_style.label_field"


def _style_text() -> str:
    return read_catalogue("drawing_style_neutral.yaml")


def _sheet_text() -> str:
    return read_catalogue("sheet_a1_landscape.yaml")


def _line_of(text: str, fragment: str) -> int:
    return text.count("\n", 0, text.index(fragment)) + 1


def _expected_line(base: str, old: str, new: str) -> int | None:
    """The line of the first inserted line of `new`, or None when the mutant only removes text."""
    base_lines = base.split("\n")
    fresh = [line for line in new.split("\n") if line and line not in base_lines]
    return _line_of(base.replace(old, new), fresh[0]) if fresh else None


SHEET_MUTANTS = [
    ("sheet.schema", 'name: "A1 landscape (example)"', 'name: "A1 landscape (example)"\ncolour: red'),
    ("sheet.schema", 'name: "A1 landscape (example)"', "name: 5"),
    (
        "sheet.schema",
        "paper: {size: A1, orientation: landscape}",
        "paper: {size: A5, orientation: landscape}",
    ),
    (
        "sheet.field_unknown",
        "{x_mm: 651, y_mm: 10, w_mm: 45, h_mm: 14, field: drawn_by",
        "{x_mm: 651, y_mm: 10, w_mm: 45, h_mm: 14, field: reviewed_by",
    ),
    ("sheet.cell_outside", "{x_mm: 651, y_mm: 38, w_mm: 120", "{x_mm: 2000, y_mm: 38, w_mm: 120"),
    ("sheet.overlap", "{x_mm: 771, y_mm: 38, w_mm: 60", "{x_mm: 651, y_mm: 38, w_mm: 60"),
    (
        "sheet.field_unknown",
        "project.name: {label: Project, source: derived}",
        "project.name: {label: Project, source: user}",
    ),
    ("sheet.schema", "margins_mm: {left: 20", "margins_mm: {left: -5"),
    (
        "sheet.schema",
        "    - {x_mm: 651, y_mm: 10, w_mm: 45, h_mm: 14, field: drawn_by, role: field, justify: ml}",
        "    - {x_mm: 651, y_mm: 10, w_mm: 45, h_mm: 14, field: drawn_by, justify: ml}",
    ),
    ("sheet.schema", "frame: {pen: frame}", "frame: {pen: frame, weight: 2}"),
]

STYLE_MUTANTS = [
    (
        "drawing_style.schema",
        'name: "Neutral (English, example)"',
        'name: "Neutral (English, example)"\nextra: 1',
    ),
    ("drawing_style.schema", 'decimal_sign: "."', 'decimal_sign: "x"'),
    ("drawing_style.pen_unknown", "{name: track, pen: thick", "{name: track, pen: fat"),
    ("drawing_style.linetype_unknown", "linetype: dashed, marker: cross", "linetype: dashd, marker: cross"),
    (
        "drawing_style.status_missing",
        '  new: {colour: "#000000", width_factor: 1.0, linetype: null, marker: none, marker_spacing_mm: 0}\n',
        "",
    ),
    ("drawing_style.schema", "thin: {width_mm: 0.13", "thin: {width_mm: 0"),
    (
        "drawing_style.pen_unknown",
        "ground: {angle_deg: 45, spacing_mm: 1.5, cross: false, pen: grey}",
        "ground: {angle_deg: 45, spacing_mm: 1.5, cross: false, pen: silver}",
    ),
    ("drawing_style.role_unknown", "text_role: dimension", "text_role: headline"),
    ("drawing_style.label_field", '"R = {radius:.0f}"', '"R = {radius:.0f"'),
    ("drawing_style.label_field", '"R = {radius:.0f}"', '"R = {radius.__class__}"'),
    ("drawing_style.label_field", 'label.chainage: "{station}"', 'label.chainage: "{station:.1f}"'),
    (
        "drawing_style.label_key",
        '  label.scale_mixed: "mixed scales"',
        '  label.bogus: "x"\n  label.scale_mixed: "mixed scales"',
    ),
    (
        "drawing_style.layer_unknown",
        "  - {name: legend, pen: thin, protect: false, plot: true, legend: false}\n",
        "",
    ),
    ("drawing_style.schema", "dashed: {per_width: [12.0, -3.0]}", "dashed: {per_width: [12.0, 0]}"),
    ("drawing_style.label_field", 'label.length: "L = {length}"', 'label.length: "L = {width}"'),
    ("drawing_style.schema", "width_factor: 0.5", "width_factor: 0"),
    ("drawing_style.schema", 'decimal_sign: "."', 'decimal_sign: ";"'),
    ("drawing_style.schema", "max_n: 2000", "max_n: 0"),
    ("drawing_style.schema", "points: [[0, 6], [-2.5, -4], [0, -2], [2.5, -4]]", "points: [[0, 6]]"),
    ("drawing_style.schema", "terminator: arrow", "terminator: 7"),
    ("drawing_style.date_format", 'date_format: "%Y-%m-%d"', 'date_format: "%B %d"'),
    ("drawing_style.date_format", 'date_format: "%Y-%m-%d"', 'date_format: "%-d"'),
]


def _refusal(text: str, *, sheet: bool) -> DrawingDefinitionError:
    with pytest.raises(DrawingDefinitionError) as refused:
        if sheet:
            load_sheet_template(text, source="mutant.yaml")
        else:
            load_drawing_style(text, source="mutant.yaml")
    return refused.value


@pytest.mark.parametrize(
    ("key", "old", "new"), SHEET_MUTANTS, ids=[f"sheet{i}" for i in range(len(SHEET_MUTANTS))]
)
def test_a_mutated_sheet_file_is_refused_with_its_key_line_and_column(key: str, old: str, new: str) -> None:
    base = _sheet_text()
    assert base.count(old) == 1, old
    text = base.replace(old, new)
    error = _refusal(text, sheet=True)
    assert error.key == key
    expected = _expected_line(base, old, new)
    assert (error.line >= 1) if expected is None else (error.line == expected)
    assert error.column >= 1
    assert error.source == "mutant.yaml"
    assert str(error).startswith("mutant.yaml:")


@pytest.mark.parametrize(
    ("key", "old", "new"), STYLE_MUTANTS, ids=[f"style{i}" for i in range(len(STYLE_MUTANTS))]
)
def test_a_mutated_style_file_is_refused_with_its_key_line_and_column(key: str, old: str, new: str) -> None:
    base = _style_text()
    assert base.count(old) == 1, old
    text = base.replace(old, new)
    error = _refusal(text, sheet=False)
    assert error.key == key
    expected = _expected_line(base, old, new)
    assert (error.line >= 1) if expected is None else (error.line == expected)
    assert error.column >= 1


def test_a_refusal_points_at_the_offending_line() -> None:
    base = _style_text()
    old, new = "{name: track, pen: thick", "{name: track, pen: fat"
    error = _refusal(base.replace(old, new), sheet=False)
    assert error.line == _line_of(base, old)


def test_a_file_of_another_kind_is_refused() -> None:
    error = _refusal(_style_text(), sheet=True)
    assert error.key == "sheet.schema"


def test_a_drawing_set_definition_name_is_not_loaded_here() -> None:
    defs = DrawingDefinitions()
    with pytest.raises(DrawingDefinitionError):
        defs.add_style(_sheet_text(), source="wrong.yaml")


PLAN_TOE_LAYER = "  - {name: corridor.ballast_toe, pen: corridor_line, protect: false, plot: true}\n"


def test_the_neutral_style_declares_the_plan_corridor_codes_in_order() -> None:
    style = load_drawing_style(_style_text(), source="neutral.yaml")
    assert style.plan_corridor_codes == ("top", "formation", "ballast_toe", "ballast_shoulder")


def test_a_plan_corridor_code_without_its_corridor_layer_is_refused() -> None:
    text = _style_text()
    assert text.count(PLAN_TOE_LAYER) == 1
    error = _refusal(text.replace(PLAN_TOE_LAYER, ""), sheet=False)
    assert error.key == "drawing_style.layer_unknown"
    assert error.source == "mutant.yaml"
