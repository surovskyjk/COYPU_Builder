"""T-263 in the drawing model: a set's title block, the built-in templates' identification, and a title that
wraps (contracts 1, 4 and 7; criteria 1 and 7).

A sheet's own title-block value wins, and an empty or missing one takes its set's. The date of issue of a
sheet with no revision row may come from the sheet or the set. A missing field names its set and its count of
sheets, and over a set (`merged_missing`) it is one issue per set and field. Every built-in template prints
the sheet's code as its identification number and `sheet.of` as its sheet field. A title too long for one
line wraps to two before it is cut."""

from __future__ import annotations

import dataclasses

import pytest

from coypu_drafting.compose import compose_sheet
from coypu_drafting.message_keys import MESSAGES as DRAWING_MESSAGES
from coypu_drafting.model import DrawingIssue, Text
from coypu_drafting.text import text_width
from coypu_drafting.titleblock import merged_missing
from coypu_kernel.messages import render
from drafting_support import StubView, definitions, metrics, sheet, titled
from test_drafting_standards import _cell_texts

MISSING = "drawing.titleblock_missing"
MISSING_SET = "drawing.titleblock_missing_set"
TEMPLATES = (
    "a0_landscape",
    "a1_landscape",
    "a2_landscape",
    "a3_landscape",
    "a3x3_landscape",
    "a4_landscape",
    "a4_portrait",
)


def _template(name: str = "a1_landscape"):
    return definitions().template(definitions().builtin[name])


def _without(record, *keys: str):
    return dataclasses.replace(record, fields={k: v for k, v in record.fields.items() if k not in keys})


def _compose(record, set_fields=None):
    return compose_sheet(StubView((record,), set_fields=set_fields), record, definitions(), metrics())


def _missing(composed) -> dict[str, dict]:
    return {issue.args["field"]: dict(issue.args) for issue in composed.issues if issue.key == MISSING}


def test_the_sets_value_fills_a_field_the_sheet_does_not_give():
    record = _without(titled(sheet()), "approved_by")
    composed = _compose(record, {"approved_by": "S. Approver"})
    assert "approved_by" not in _missing(composed)
    assert _cell_texts(composed, _template())["approved_by"]["value"].text == "S. Approver"


def test_a_sheets_own_value_wins_and_an_empty_one_takes_the_sets():
    own = titled(sheet(fields={"approved_by": "O. Own"}))
    assert _cell_texts(_compose(own, {"approved_by": "S. Approver"}), _template())["approved_by"][
        "value"
    ].text == ("O. Own")
    blank = titled(sheet(fields={"approved_by": "   "}))
    composed = _compose(blank, {"approved_by": "S. Approver"})
    assert _cell_texts(composed, _template())["approved_by"]["value"].text == "S. Approver"
    assert "approved_by" not in _missing(composed)


def test_a_field_neither_gives_names_its_set_and_one_sheet():
    record = _without(titled(sheet()), "approved_by")
    assert _missing(_compose(record, {"drawn_by": "S. Drafter"}))["approved_by"] == {
        "field": "approved_by",
        "label": "Approved by",
        "set": "Set one",
    }


def test_no_value_is_invented_for_an_empty_sheet_and_an_empty_set():
    composed = _compose(sheet(), {})
    texts = _cell_texts(composed, _template())
    required = {key for key, spec in _template().fields.items() if spec.required and spec.source == "user"}
    for key in required:
        assert "value" not in texts.get(key, {}), key
    assert required <= set(_missing(composed))


def test_the_date_of_issue_of_a_sheet_with_no_revision_comes_from_the_sheet_or_the_set():
    bare = dataclasses.replace(titled(sheet()), revisions=())
    assert "sheet.date" in _missing(_compose(bare))
    from_set = _compose(bare, {"sheet.date": "2026-12-01"})
    assert "sheet.date" not in _missing(from_set)
    shown = _cell_texts(from_set, _template())["sheet.date"]["value"].text
    assert shown and "2026" in shown and "12" in shown
    own = dataclasses.replace(bare, fields={**bare.fields, "sheet.date": "2026-11-02"})
    assert (
        "11"
        in _cell_texts(_compose(own, {"sheet.date": "2026-12-01"}), _template())["sheet.date"]["value"].text
    )
    revised = titled(sheet())  # its revision's date wins over the set's
    texts = _cell_texts(_compose(revised, {"sheet.date": "2026-12-01"}), _template())
    assert "2026" in texts["sheet.date"]["value"].text and "12" not in texts["sheet.date"]["value"].text


def _issue(field: str) -> DrawingIssue:
    return DrawingIssue(MISSING, {"field": field, "label": field, "set": "S"})


def test_over_a_set_a_missing_field_is_one_issue_with_the_count_of_its_sheets():
    other = DrawingIssue("drawing.text_cut", {"field": "sheet.title"})
    merged = merged_missing(
        [
            ("s1", "set-a", _issue("approved_by")),
            ("s1", "set-a", _issue("drawn_by")),
            ("s2", "set-a", other),
            ("s2", "set-a", _issue("approved_by")),
            ("s3", "set-a", _issue("approved_by")),
            ("s4", "set-b", _issue("approved_by")),
        ]
    )
    assert [
        (sheet_id, issue.key, issue.args.get("field"), issue.args.get("sheets")) for sheet_id, issue in merged
    ] == [
        ("s1", MISSING_SET, "approved_by", 3),
        ("s1", MISSING_SET, "drawn_by", 1),
        ("s2", "drawing.text_cut", "sheet.title", None),
        ("s4", MISSING_SET, "approved_by", 1),
    ]


def test_a_sheets_own_issue_says_this_sheet_and_the_sets_says_how_many_of_its_sheets():
    """T-268 contract 6 (F358): a sheet does not count itself; over a set the count stays, in its own key."""
    record = _without(titled(sheet()), "approved_by")
    (own,) = [
        issue
        for issue in _compose(record, {"drawn_by": "S. Drafter"}).issues
        if issue.key == MISSING and issue.args["field"] == "approved_by"
    ]
    assert render(DRAWING_MESSAGES, own.key, own.args) == (
        "the title block's field Approved by (approved_by) has no value on this sheet (Set one)"
    )
    texts = [
        render(DRAWING_MESSAGES, issue.key, issue.args)
        for _sheet_id, issue in merged_missing(
            [("s1", "a", _issue("approved_by")), ("s2", "a", _issue("approved_by")), ("s3", "b", _issue("x"))]
        )
    ]
    assert texts == [
        "the title block's field approved_by (approved_by) has no value on 2 of the set's sheets (S)",
        "the title block's field x (x) has no value on 1 of the set's sheets (S)",
    ]
    assert "sheet(s)" not in DRAWING_MESSAGES[MISSING] + DRAWING_MESSAGES[MISSING_SET]


@pytest.mark.parametrize("name", TEMPLATES)
def test_every_built_in_template_prints_the_code_as_its_identification_and_sheet_of_as_its_sheet(name):
    template = _template(name)
    cells = [cell.field for cell in template.cells if cell.field]
    assert cells.count("sheet.code") == 1 and cells.count("sheet.of") == 1
    assert "sheet.number" not in cells
    assert template.fields["sheet.code"].label == "Identification number"
    assert template.fields["sheet.of"].label == "Sheet"
    record = titled(sheet(template=name, number=4, fields={"sheet.code": "P-004"}))
    texts = _cell_texts(_compose(record), template)
    assert texts["sheet.code"]["value"].text == "P-004"
    assert texts["sheet.of"]["value"].text == "1/1"


LONG_TITLE = "Plan of the main track between the station throat and the junction"


def test_a_title_too_long_for_one_line_wraps_to_two_and_is_not_cut():
    record = titled(sheet(title=LONG_TITLE))
    composed = _compose(record)
    assert not [
        issue for issue in composed.issues if issue.key in ("drawing.text_cut", "drawing.text_too_long")
    ]
    cell = next(cell for cell in _template().cells if cell.field == "sheet.title")
    lines = [
        item
        for item in composed.paper_items
        if isinstance(item, Text)
        and item.layer == "title_block"
        and item.role == "title"
        and cell.x_mm <= item.anchor[0] <= cell.x_mm + cell.w_mm
        and cell.y_mm <= item.anchor[1] <= cell.y_mm + cell.h_mm
    ]
    assert len(lines) == 2
    first, second = sorted(lines, key=lambda item: -item.anchor[1])
    assert f"{first.text} {second.text}" == LONG_TITLE
    assert first.height_mm == second.height_mm >= 3.5
    for line in lines:
        assert text_width(metrics(), line.text, line.height_mm, line.face) <= cell.w_mm - 2.0


def test_a_short_title_stays_on_one_line():
    composed = _compose(titled(sheet(title="Plan 1")))
    titles = [item for item in composed.paper_items if isinstance(item, Text) and item.role == "title"]
    assert [item.text for item in titles if item.layer == "title_block"] == ["Plan 1"]
