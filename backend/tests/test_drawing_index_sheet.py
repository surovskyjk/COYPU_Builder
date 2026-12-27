"""The index sheet of a generated set and the document's tables in a real project (T-284, contracts 2 and 3;
acceptance 2): the index follows a renamed, an added and a moved sheet, regenerating keeps it, and the tables
of the document's own objects list what the project holds."""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import Any

import pytest

from coypu_drafting.sets import (
    BUILTIN_SETS,
    BuiltinSetDefinitions,
    index_layout,
    load_drawing_set,
    with_index,
)
from coypu_drafting.views.table import rows_per_block
from coypu_io_drawings.catalogue import builtin_definitions, read_catalogue
from coypu_server.drawing_context import sheet_of_row
from drawing_set_support import S_FROM, Scenario, build

PROFILE_SET = {"drawing_set": "default", "s_from": S_FROM, "s_to": S_FROM + 600.0}


@pytest.fixture(scope="module")
def scenario(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Scenario]:
    built = build(tmp_path_factory.mktemp("index_sheet"))
    try:
        yield built
    finally:
        built.close()


def _generate(scenario: Scenario, **params: Any) -> dict[str, Any]:
    request = {**PROFILE_SET, "alignment": scenario.design_id, **params}
    return scenario.call("drawing.generate_set", request)


def _rows(composed: dict[str, Any], viewport: str) -> list[dict[str, str]]:
    found: dict[int, dict[str, str]] = {}
    for text in composed["texts"]:
        match = re.fullmatch(rf"table:{viewport}:(\d+):(\w+)", text["key"] or "")
        if match:
            found.setdefault(int(match[1]), {})[match[2]] = text["text"]
    return [found[index] for index in sorted(found)]


def _compose(scenario: Scenario, sheet_id: str) -> dict[str, Any]:
    return scenario.call("drawing.compose", {"sheet_id": sheet_id})


@pytest.fixture(scope="module")
def made(scenario: Scenario) -> dict[str, Any]:
    return _generate(scenario, index_sheet=True, name="Indexed")


def test_the_index_is_the_second_sheet_and_lists_every_sheet_of_the_set(scenario, made):
    index = made["sheet_ids"][1]
    composed = _compose(scenario, index)
    listed = _rows(composed, "v1")
    records = [sheet_of_row(scenario.project, sheet)[1] for sheet in made["sheet_ids"]]
    assert [row["title"] for row in listed] == [record.title for record in records]
    assert [row["code"] for row in listed] == [record.fields["sheet.code"] for record in records]
    assert records[1].title == "List of sheets"
    plan = next(
        row for row, record in zip(listed, records, strict=True) if record.viewports[0].kind == "plan"
    )
    assert plan["scale"].startswith("1:") and plan["paper"]
    data = _rows(composed, "v2")
    assert {"item": "Set", "value": "Indexed"} in data


def test_the_key_plan_draws_each_plan_sheets_frame_with_its_number(scenario, made):
    composed = _compose(scenario, made["sheet_ids"][1])
    records = [sheet_of_row(scenario.project, sheet)[1] for sheet in made["sheet_ids"]]
    plans = [record.fields["sheet.code"] for record in records if record.viewports[0].kind == "plan"]
    numbers = [text["text"] for text in composed["texts"] if ":number:" in (text["key"] or "")]
    assert plans and numbers == plans


def test_the_index_follows_a_renamed_an_added_and_a_moved_sheet(scenario, made):
    index, renamed = made["sheet_ids"][1], made["sheet_ids"][2]
    before = _compose(scenario, index)
    assert _compose(scenario, index)["cached"] is True
    scenario.call("sheet.set", {"sheet_id": renamed, "title": "A new name"})
    after = _compose(scenario, index)
    assert after["cached"] is False and after["digest"] != before["digest"]
    assert _rows(after, "v1")[2]["title"] == "A new name"
    # What the index lists of a sheet beside its number and title, and the frame its key plan draws of it.
    revision = {"rev": "C", "date": "2026-12-20", "description": "", "by": ""}
    scenario.call("sheet.set", {"sheet_id": renamed, "revisions": [revision]})
    revised = _compose(scenario, index)
    assert _rows(revised, "v1")[2]["revision"] == "C"
    viewport = sheet_of_row(scenario.project, renamed)[1].viewports[0]
    rect = [*viewport.rect[:3], viewport.rect[3] / 2.0]
    scenario.call("viewport.set", {"sheet_id": renamed, "viewport_id": viewport.id, "rect": rect})
    assert _compose(scenario, index)["digest"] != revised["digest"]
    added = scenario.call(
        "sheet.create",
        {
            "sheet_set_id": made["sheet_set_id"],
            "title": "Added",
            "template": "a3_landscape",
            "style": "neutral",
        },
    )["sheet_id"]
    assert _rows(_compose(scenario, index), "v1")[-1]["title"] == "Added"
    order = [added, *made["sheet_ids"]]
    scenario.call("sheet.reorder", {"sheet_set_id": made["sheet_set_id"], "sheet_ids": order})
    assert _rows(_compose(scenario, index), "v1")[0]["title"] == "Added"
    scenario.call("sheet.delete", {"sheet_id": added})
    assert [row["title"] for row in _rows(_compose(scenario, index), "v1")].count("Added") == 0


@pytest.mark.parametrize(("sheets", "paper", "share"), [(15, "A3", 0.5), (38, "A3", 0.66), (120, "A1", 0.5)])
def test_the_index_takes_the_first_paper_of_the_set_that_holds_the_whole_list(sheets, paper, share):
    definitions = BuiltinSetDefinitions(builtin_definitions())
    style = definitions.style("neutral")[1]
    definition = with_index(
        load_drawing_set(read_catalogue(BUILTIN_SETS["default"]), source="default"), style
    )
    series = next(series for series in definition.series if series.kind == "index")
    digest, viewports = index_layout(definition, series, definitions, style, sheets)
    template = definitions.template(digest)[1]
    assert template.paper.size == paper
    listed = viewports[0].rect
    assert listed[2] == pytest.approx(share * (template.drawing_area.w_mm - 12.0))
    blocks = int((listed[2] + 5.0) / 125.0)
    assert rows_per_block(listed[3], style) * blocks >= sheets


def test_regenerating_a_set_keeps_its_index_and_a_set_without_one_gets_none(scenario):
    made = _generate(scenario, index_sheet=True, name="Kept")
    again = _generate(scenario, replace=made["sheet_set_id"])
    assert len(again["sheet_ids"]) == len(made["sheet_ids"])
    plain = _generate(scenario, name="Plain")
    assert len(plain["sheet_ids"]) == len(made["sheet_ids"]) - 1
    without = _generate(scenario, replace=made["sheet_set_id"], index_sheet=False)
    assert len(without["sheet_ids"]) == len(plain["sheet_ids"])


TABLE = {"kind": "table", "scale_n": 1, "target": {"kind": "none"}}


def test_the_documents_tables_list_what_the_project_holds(scenario):
    set_id = scenario.call("sheet_set.create", {"name": "Tables"})["sheet_set_id"]
    sheet = scenario.call(
        "sheet.create",
        {"sheet_set_id": set_id, "title": "Tables", "template": "a1_landscape", "style": "neutral"},
    )["sheet_id"]
    sources = ("junctions", "structures", "objects", "quantities")
    for index, source in enumerate(sources):
        rect = [30.0 + 195.0 * index, 160.0, 190.0, 400.0]
        options = {"source": source, "wbs_level": "1"}
        scenario.call(
            "viewport.add", {"sheet_id": sheet, "viewport": {**TABLE, "rect": rect, "options": options}}
        )
    composed = _compose(scenario, sheet)
    junctions = _rows(composed, "v1")
    assert [row["type"] for row in junctions] == ["Turnout", "Turnout"]
    assert [row["station"] for row in junctions] == ["km 5.400000", "km 7.600000"]
    assert {row["hand"] for row in junctions} == {"Right"}
    # A 1:12 turnout diverges by atan(1/12) = 4.8 degrees.
    assert {row["angle"] for row in junctions} == {"4.8"}
    bridge = _rows(composed, "v2")
    assert [(row["type"], row["station_from"], row["length"]) for row in bridge] == [
        ("Bridge", "km 6.000000", "120.00")
    ]
    empty = [issue for issue in composed["issues"] if issue["key"] == "drawing.table_empty"]
    assert "v4" in [issue["viewport_id"] for issue in empty]  # no quantities are computed yet
    scenario.call("quantities.compute", {"job_id": "tables"})
    scenario.project  # noqa: B018
    scenario.model.session.settle()
    after = _compose(scenario, sheet)
    assert after["cached"] is False
    rows = _rows(after, "v4")
    # T-322: the measuring rules first, then the quantities
    assert [row["item"] for row in rows[:2]] == [
        "Fill: from the original ground",
        "Ballast bed: with its sleepers",
    ]
    assert rows[2:] and all(row["quantity"] and row["unit"] for row in rows[2:])


def test_a_table_of_a_range_lists_the_junctions_in_it(scenario):
    set_id = scenario.call("sheet_set.create", {"name": "Ranges"})["sheet_set_id"]
    sheet = scenario.call(
        "sheet.create",
        {"sheet_set_id": set_id, "title": "Range", "template": "a3_landscape", "style": "neutral"},
    )["sheet_id"]
    target = {
        "kind": "alignment_range",
        "alignment_id": scenario.design_id,
        "s_from": 5000.0,
        "s_to": 6000.0,
    }
    viewport = {**TABLE, "rect": [20, 145, 390, 142], "options": {"source": "junctions"}, "target": target}
    scenario.call("viewport.add", {"sheet_id": sheet, "viewport": viewport})
    assert [row["station"] for row in _rows(_compose(scenario, sheet), "v1")] == ["km 5.400000"]
