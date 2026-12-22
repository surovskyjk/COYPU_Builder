"""T-263 (contracts 1 and 3; criteria 1, 2 and 4) through the feature map on a synthetic project: a sheet
set's title block is one undoable command that merges its values, refuses a sheet's code and a date of issue
that is not ISO, and changes nothing when it refuses; a composed sheet takes the set's values where it has
none of its own; a sheet code is unique in its variant."""

from __future__ import annotations

import dataclasses
from datetime import UTC, datetime
from typing import Any

from coypu_document import sheet_rows
from coypu_server.drawing_context import composition_key_of
from coypu_server.drawing_export import export_sheets, export_state
from fixtures.synthetic.placement import bend_session
from test_document_edits import Wire
from test_sheet_commands import _refusal, _sheet, _sheet_set, _state, _undone

METHOD = "sheet_set.set_title_block"
MISSING = "drawing.titleblock_missing_set"  # T-268: the export's, one per set and field


async def _wire() -> Wire:
    session, _design_id = await bend_session()
    return Wire(session.project)


async def _set_fields(wire: Wire, set_id: str) -> dict[str, str]:
    listing = await wire.ok("sheet_set.list", {})
    (found,) = [item for item in listing["sets"] if item["id"] == set_id]
    return dict(found["fields"])


async def test_the_title_block_is_one_undoable_history_entry():
    wire = await _wire()
    set_id = await _sheet_set(wire)
    await _sheet(wire, set_id)
    entries = (await wire.ok("history.list", {}))["total"]
    values = {"drawn_by": "A. Drafter", "approved_by": "B. Approver"}
    reply = await _undone(wire, METHOD, {"sheet_set_id": set_id, "title_block": values})
    assert reply == {"sheet_set_id": set_id}
    history = await wire.ok("history.list", {})
    assert history["total"] == entries + 1
    assert history["entries"][-1]["label"] == "Fill a sheet set's title block"
    assert await _set_fields(wire, set_id) == values


async def test_a_value_is_set_an_empty_one_cleared_and_a_field_not_given_kept():
    wire = await _wire()
    set_id = await _sheet_set(wire)
    await wire.ok(METHOD, {"sheet_set_id": set_id, "title_block": {"drawn_by": "A", "approved_by": "B"}})
    await wire.ok(
        METHOD, {"sheet_set_id": set_id, "title_block": {"approved_by": "  ", "sheet.date": "2026-12-01"}}
    )
    assert await _set_fields(wire, set_id) == {"drawn_by": "A", "sheet.date": "2026-12-01"}


async def test_a_code_a_date_that_is_not_iso_and_an_unknown_set_are_refused_and_change_nothing():
    wire = await _wire()
    set_id = await _sheet_set(wire)
    before = _state(wire)
    cases = [
        ({"sheet_set_id": set_id, "title_block": {"sheet.code": "X-1"}}, "sheet_set.title_block_code", {}),
        (
            {"sheet_set_id": set_id, "title_block": {"sheet.date": "1.12.2026"}},
            "sheet_set.title_block_date",
            {"value": "1.12.2026"},
        ),
        ({"sheet_set_id": "no-such-set", "title_block": {"drawn_by": "A"}}, "sheet.unknown_set", None),
        ({"sheet_set_id": set_id, "title_block": {"Bad Key": "A"}}, "sheet.field_key", None),
    ]
    for params, key, args in cases:
        error = await _refusal(wire, METHOD, params)
        assert error.key == key, params
        if args is not None:
            assert error.args == args
        assert _state(wire) == before


async def test_a_composed_sheet_takes_the_sets_values_where_it_has_none_and_its_own_wins():
    wire = await _wire()
    set_id = await _sheet_set(wire)
    own = (await _sheet(wire, set_id, "Own", fields={"approved_by": "O. Own"}))["sheet_id"]
    plain = (await _sheet(wire, set_id, "Plain"))["sheet_id"]
    before = composition_key_of(wire.project, plain)
    await wire.ok(METHOD, {"sheet_set_id": set_id, "title_block": {"approved_by": "S. Set", "drawn_by": "D"}})
    assert composition_key_of(wire.project, plain) != before  # the cache is not served after a fill
    texts: dict[str, list[str]] = {}
    issues: dict[str, set[str]] = {}
    for sheet_id in (own, plain):
        composed = await wire.ok("drawing.compose", {"sheet_id": sheet_id})
        texts[sheet_id] = [item["text"] for item in composed["texts"]]
        issues[sheet_id] = {
            issue["args"]["field"]
            for issue in composed["issues"]
            if issue["key"] == "drawing.titleblock_missing"
        }
    assert "O. Own" in texts[own] and "S. Set" not in texts[own]
    assert "S. Set" in texts[plain]
    for sheet_id in (own, plain):
        assert not {"approved_by", "drawn_by"} & issues[sheet_id]


def _code(code: str) -> dict[str, Any]:
    return {"fields": {"sheet.code": code}}


async def test_a_sheet_code_is_unique_in_its_variant():
    wire = await _wire()
    first_set = await _sheet_set(wire, "A")
    second_set = await _sheet_set(wire, "B")
    owner = (await _sheet(wire, first_set, "One", **_code("P-001")))["sheet_id"]
    error = await _refusal(
        wire,
        "sheet.create",
        {"sheet_set_id": second_set, "title": "Two", "template": "a1_landscape", "style": "neutral"}
        | _code(" P-001 "),
    )
    assert (error.key, error.args) == ("sheet.code_taken", {"code": "P-001"})
    other = (await _sheet(wire, second_set, "Two", **_code("P-002")))["sheet_id"]
    before = _state(wire)
    error = await _refusal(wire, "sheet.set", {"sheet_id": other} | _code("P-001"))
    assert error.key == "sheet.code_taken"
    assert _state(wire) == before
    await wire.ok("sheet.set", {"sheet_id": owner, "fields": {"sheet.code": "P-001", "drawn_by": "A"}})


async def test_a_project_whose_sheets_repeat_a_code_still_edits_them_but_not_into_another_repeat():
    """A set made before T-263 may repeat a code: editing such a sheet without changing its code is kept."""
    wire = await _wire()
    set_id = await _sheet_set(wire)
    first = (await _sheet(wire, set_id, "One", **_code("D-001")))["sheet_id"]
    second = (await _sheet(wire, set_id, "Two", **_code("D-002")))["sheet_id"]
    row = wire.project.design[second]
    record = sheet_rows.sheet_of(row.data)
    repeated = dataclasses.replace(record, fields={**record.fields, "sheet.code": "D-001"})
    wire.project.design[second] = dataclasses.replace(row, data=sheet_rows.sheet_text(repeated))
    await wire.ok("sheet.set", {"sheet_id": second, "title": "Two, renamed"})
    await wire.ok("sheet.set", {"sheet_id": first, "fields": {"sheet.code": "D-001", "drawn_by": "A"}})
    error = await _refusal(wire, "sheet.set", {"sheet_id": second} | _code("D-001 "))
    assert error.key == "sheet.code_taken"


async def test_a_neighbours_new_code_changes_a_sheets_composition_key():
    """A match line's label names the adjoining sheet's code, so the set layout's digest holds the codes."""
    wire = await _wire()
    set_id = await _sheet_set(wire)
    first = (await _sheet(wire, set_id, "One", **_code("D-001")))["sheet_id"]
    second = (await _sheet(wire, set_id, "Two", **_code("D-002")))["sheet_id"]
    before = composition_key_of(wire.project, second)
    await wire.ok("sheet.set", {"sheet_id": first} | _code("D-010"))
    assert composition_key_of(wire.project, second) != before


async def test_an_export_names_a_field_its_sets_sheets_lack_once_with_their_count(tmp_path):
    wire = await _wire()
    first_set = await _sheet_set(wire, "A")
    second_set = await _sheet_set(wire, "B")
    ids = [(await _sheet(wire, first_set, f"A{n}"))["sheet_id"] for n in range(3)]
    ids.append((await _sheet(wire, second_set, "B0"))["sheet_id"])
    await wire.ok(METHOD, {"sheet_set_id": first_set, "title_block": {"drawn_by": "D"}})
    await wire.ok("sheet.set", {"sheet_id": ids[0], "fields": {"approved_by": "O. Own"}})
    state = export_state(wire.project, ids)
    result = export_sheets(state, ids, "svg", tmp_path / "set.svg", time=datetime(2026, 12, 1, tzinfo=UTC))
    missing = [(sheet_id, issue.args) for sheet_id, issue in result.issues if issue.key == MISSING]
    by_set_field = {(args["set"], args["field"]): (sheet_id, args["sheets"]) for sheet_id, args in missing}
    assert len(by_set_field) == len(missing)  # one issue per set and field
    assert by_set_field[("A", "approved_by")] == (ids[1], 2)  # the first sheet that lacks it, and how many do
    assert ("A", "drawn_by") not in by_set_field
    assert by_set_field[("B", "drawn_by")] == (ids[3], 1)
    assert by_set_field[("B", "approved_by")] == (ids[3], 1)
