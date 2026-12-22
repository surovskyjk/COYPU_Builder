"""`drawing.generate_set` (T-220, contract 3; acceptance 4): one command makes a sheet set with all its sheets
and embeds the set definition, the templates and the style by hash; one undo removes them and a redo restores
identical rows.

T-263 (contracts 3 and 5; criteria 4 and 5): a second set with a prefix already used numbers on after it, a
regenerated set keeps its codes and its title block, the DXF's layouts are the codes with no " (2)", and the
history names the set."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import ezdxf
import pytest

from coypu_document import sheet_rows
from coypu_server import drawing_sets
from coypu_server.drawing_context import SET_DEFINITION, SET_KIND, SHEET_KIND, sheet_of_row
from coypu_server.inproc import InProcessError
from drawing_set_support import S_FROM, S_TO, Scenario, build

TIME = "2026-12-01T08:00:00+00:00"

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


PROFILES = """\
schema: coypu/drawing_set/1
name: "Profiles"
style: neutral
numbering: {prefix: "P-", start: 1, digits: 3}
sheets:
  - kind: profile
    template: a3_landscape
    title: "Profile {n}"
    scale: 1000
    vertical_scale: 100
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


def _highest_code(scenario: Scenario, prefix: str, but: str) -> int:
    """The highest number the variant's sheets outside the set `but` give with `prefix`; 0 when none."""
    numbers = [
        int(record.fields["sheet.code"][len(prefix) :])
        for row in scenario.project.design.values()
        if row.kind == SHEET_KIND
        for record in [sheet_rows.sheet_of(row.data)]
        if record.sheet_set != but and record.fields.get("sheet.code", "").startswith(prefix)
    ]
    return max(numbers, default=0)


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
    first = _highest_code(scenario, "D-", set_row.id) + 1  # a set made before numbers on (T-263)
    assert [record.number for record in records] == list(range(first, first + len(records)))
    assert [record.fields["sheet.code"] for record in records] == [
        f"D-{n:03d}" for n in range(first, first + len(records))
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


# --- T-263: codes, regenerating and names -----------------------------------------------------------------


def _codes(scenario: Scenario, sheet_ids: list[str]) -> list[str]:
    return [sheet_of_row(scenario.project, sheet_id)[1].fields["sheet.code"] for sheet_id in sheet_ids]


def test_two_profile_sets_number_on_and_their_dxf_layouts_are_their_codes(
    scenario: Scenario, tmp_path
) -> None:
    held = scenario.call("drawing.import_definition", {"text": PROFILES})["hash"]
    first = _generate(scenario, drawing_set=held, name="Profiles one")
    count = len(first["sheet_ids"])
    assert count >= 3
    assert _codes(scenario, first["sheet_ids"]) == [f"P-{n:03d}" for n in range(1, count + 1)]
    second = _generate(scenario, drawing_set=held, name="Profiles two")
    assert _codes(scenario, second["sheet_ids"]) == [f"P-{n:03d}" for n in range(count + 1, 2 * count + 1)]
    target = tmp_path / "profiles.dxf"
    sheet_ids = [*first["sheet_ids"], *second["sheet_ids"]]
    scenario.call(
        "drawing.export", {"sheet_ids": sheet_ids, "format": "dxf", "path": str(target), "time": TIME}
    )
    layouts = [name for name in ezdxf.readfile(target).layouts.names() if name != "Model"]
    assert sorted(layouts) == sorted(_codes(scenario, sheet_ids))
    assert not [name for name in layouts if "(" in name]
    for set_id in (first["sheet_set_id"], second["sheet_set_id"]):
        scenario.call("sheet_set.delete", {"sheet_set_id": set_id})


def test_a_regenerated_set_keeps_its_id_its_codes_its_title_block_and_is_one_named_undo(
    scenario: Scenario,
) -> None:
    held = scenario.call("drawing.import_definition", {"text": PROFILES})["hash"]
    made = _generate(scenario, drawing_set=held, name="Profiles kept")
    set_id = made["sheet_set_id"]
    codes = _codes(scenario, made["sheet_ids"])
    scenario.call("sheet_set.set_title_block", {"sheet_set_id": set_id, "title_block": {"drawn_by": "A"}})
    other = _generate(scenario, drawing_set=held, name="Profiles after")  # takes the codes after them
    before = _snapshot(scenario)
    entries = _history(scenario)["total"]
    again = _generate(scenario, drawing_set=held, replace=set_id)
    assert again["sheet_set_id"] == set_id
    assert set(again["sheet_ids"]).isdisjoint(made["sheet_ids"])
    assert _codes(scenario, again["sheet_ids"]) == codes
    row = scenario.project.design[set_id]
    assert sheet_rows.sheet_set_of(row.data).name == "Profiles kept"
    assert sheet_rows.sheet_set_of(row.data).fields == {"drawn_by": "A"}
    assert not [sheet_id for sheet_id in made["sheet_ids"] if sheet_id in scenario.project.design]
    history = _history(scenario)
    assert history["total"] == entries + 1
    assert history["entries"][-1]["label"] == "Regenerate the drawing set 'Profiles kept'"
    scenario.call("history.undo", {})
    assert _snapshot(scenario) == before
    for set_id_done in (set_id, other["sheet_set_id"]):
        scenario.call("sheet_set.delete", {"sheet_set_id": set_id_done})


def test_a_set_to_regenerate_that_is_not_one_is_refused(scenario: Scenario) -> None:
    error = _refusal(scenario, replace="no-such-set")
    assert (error.code, error.key) == ("E_NOT_FOUND", "sheet.unknown_set")


def test_the_history_names_the_generated_set(scenario: Scenario) -> None:
    result = _generate(scenario, name="Named in the history")
    assert _history(scenario)["entries"][-1]["label"] == "Generate the drawing set 'Named in the history'"
    assert scenario.design_id not in _history(scenario)["entries"][-1]["label"]
    scenario.call("sheet_set.delete", {"sheet_set_id": result["sheet_set_id"]})
