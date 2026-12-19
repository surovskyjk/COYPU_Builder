"""`drawing.generate_set` (T-220, contract 3; acceptance 4): one command makes a sheet set with all its sheets
and embeds the set definition, the templates and the style by hash; one undo removes them and a redo restores
identical rows."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest

from coypu_document import sheet_rows
from coypu_server import drawing_sets
from coypu_server.drawing_context import SET_DEFINITION, SET_KIND, SHEET_KIND, sheet_of_row
from coypu_server.inproc import InProcessError
from drawing_set_support import S_FROM, S_TO, Scenario, build

TOO_MANY = """\
schema: coypu/drawing_set/1
name: "Too many"
style: neutral
numbering: {prefix: "", start: 1, digits: 1}
sheets:
  - kind: profile
    template: a4_portrait
    title: "Profile {from}"
    scale: 1
    vertical_scale: 1
"""
SMALL = """\
schema: coypu/drawing_set/1
name: "Small set"
style: neutral_cs
numbering: {prefix: "S", start: 5, digits: 2}
sheets:
  - kind: cover
    template: a4_portrait
    title: "{set}"
  - kind: profile
    template: a2_landscape
    title: "{n}: {from} - {to}"
    scale: 2000
    vertical_scale: 200
    bands: [stations, gradient]
"""


@pytest.fixture(scope="module")
def scenario(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Scenario]:
    built = build(tmp_path_factory.mktemp("generate_set"))
    try:
        yield built
    finally:
        built.close()


def _generate(scenario: Scenario, **params: Any) -> dict[str, Any]:
    request = {"drawing_set": "default", "alignment": scenario.design_id, "s_from": S_FROM, "s_to": S_TO}
    return scenario.call("drawing.generate_set", {**request, **params})


def _refusal(scenario: Scenario, **params: Any) -> InProcessError:
    with pytest.raises(InProcessError) as caught:
        _generate(scenario, **params)
    return caught.value


def _snapshot(scenario: Scenario) -> dict[str, Any]:
    """Every sheet-set and sheet row, and every definition the project holds, as plain values."""
    project = scenario.project
    rows = {
        row_id: (row.kind, row.data, row.variant_id, row.lineage, row.status, row.parent)
        for row_id, row in project.design.items()
        if row.kind in (SET_KIND, SHEET_KIND)
    }
    definitions = {
        digest: (record.kind, record.name, record.text) for digest, record in project.definitions.items()
    }
    return {"rows": rows, "definitions": definitions}


def _history(scenario: Scenario) -> dict[str, Any]:
    return scenario.call("history.list", {})


def test_one_command_makes_the_set_and_one_undo_removes_it_and_redo_restores_identical_rows(
    scenario: Scenario,
) -> None:
    before = _snapshot(scenario)
    entries = _history(scenario)["total"]
    result = _generate(scenario)
    after = _snapshot(scenario)
    assert _history(scenario)["total"] == entries + 1
    added = set(after["rows"]) - set(before["rows"])
    assert added == {result["sheet_set_id"], *result["sheet_ids"]}
    assert len(result["sheet_ids"]) >= 12
    scenario.call("history.undo", {})
    assert _snapshot(scenario) == before
    scenario.call("history.redo", {})
    assert _snapshot(scenario) == after


def test_the_sheets_are_the_plan_in_order_with_their_numbers_titles_and_definitions(
    scenario: Scenario,
) -> None:
    result = _generate(scenario, name="Track 1 drawings")
    project = scenario.project
    set_row = project.design[result["sheet_set_id"]]
    assert sheet_rows.sheet_set_of(set_row.data).name == "Track 1 drawings"
    records = [sheet_of_row(project, sheet_id)[1] for sheet_id in result["sheet_ids"]]
    assert [record.sheet_set for record in records] == [set_row.id] * len(records)
    assert [record.position for record in records] == list(range(len(records)))
    assert [record.number for record in records] == list(range(1, len(records) + 1))
    assert [record.fields["sheet.code"] for record in records] == [
        f"D-{n:03d}" for n in range(1, len(records) + 1)
    ]
    assert records[0].title == "Track 1 drawings"
    kinds = [record.viewports[0].kind for record in records]
    assert kinds[0] == "legend" and kinds[-1] == "schematic" and "detail" in kinds
    embedded = {record.template for record in records} | {records[0].style}
    for digest in embedded:
        assert digest in project.definitions
    held = [record for record in project.definitions.values() if record.kind == SET_DEFINITION]
    assert [record.name for record in held] == ["Track drawings (example)"]
    for record in records:
        if record.viewports[0].kind == "detail":
            parent_id, viewport_id = record.viewports[0].options["parent"].split("/")
            assert viewport_id == "v1"
            assert sheet_of_row(project, parent_id)[1].viewports[0].kind == "plan"


def test_a_set_definition_held_by_hash_is_generated_and_its_numbering_and_style_followed(
    scenario: Scenario,
) -> None:
    imported = scenario.call("drawing.import_definition", {"text": SMALL})
    assert (imported["kind"], imported["name"]) == ("drawing_set", "Small set")
    result = _generate(scenario, drawing_set=imported["hash"])
    records = [sheet_of_row(scenario.project, sheet_id)[1] for sheet_id in result["sheet_ids"]]
    assert [record.number for record in records][:2] == [5, 6]
    assert records[1].fields["sheet.code"] == "S06"
    assert records[1].title.startswith("S06: km 5,000 - km ")  # the Czech example style's chainage
    assert records[1].viewports[0].options["bands"] == "stations,gradient"


def test_a_bad_set_definition_is_refused_at_import_with_its_key_and_position(scenario: Scenario) -> None:
    with pytest.raises(InProcessError) as caught:
        scenario.call("drawing.import_definition", {"text": SMALL.replace("kind: cover", "kind: index")})
    assert caught.value.key == "drawing_set.kind"
    assert (caught.value.message_args["line"], caught.value.message_args["column"]) == (6, 11)


def test_more_than_500_sheets_is_refused_and_nothing_changes(scenario: Scenario) -> None:
    imported = scenario.call("drawing.import_definition", {"text": TOO_MANY})
    before = _snapshot(scenario)
    error = _refusal(scenario, drawing_set=imported["hash"])
    assert (error.code, error.key) == ("E_BAD_PARAMS", "drawing.set_too_large")
    assert _snapshot(scenario) == before


def test_unknown_references_are_refused(scenario: Scenario) -> None:
    assert _refusal(scenario, drawing_set="no_such_set").key == "drawing.definition_unknown"
    assert _refusal(scenario, alignment="no-such-design").key == "drawing.set_alignment"
    assert _refusal(scenario, variant="no-such-variant").key == "sheet.unknown_variant"
    assert _refusal(scenario, s_from=-500.0, s_to=-100.0).key == "drawing_set.range_empty"
    assert _refusal(scenario, name="  ").key == "sheet.set_name"


def test_a_project_changed_while_the_plan_runs_is_refused(
    scenario: Scenario, monkeypatch: pytest.MonkeyPatch
) -> None:
    keys = iter(("before", "after"))
    monkeypatch.setattr(drawing_sets, "content_key", lambda project, variant_id: next(keys))
    before = _snapshot(scenario)
    assert _refusal(scenario).key == "drawing.set_changed"
    assert _snapshot(scenario) == before
