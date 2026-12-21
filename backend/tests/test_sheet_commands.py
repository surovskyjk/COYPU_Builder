"""T-215 B (contract 15, criteria 12 and 16): the sheet commands, run through the feature map on a synthetic
project. Each command's undo restores the design rows and the definitions byte for byte, and its redo restores
its result. A refusal changes nothing. The numbers and positions of a set stay contiguous. A viewport id is
never reused. A built-in style, changed in one pen, imports under a new hash that `sheet.set` then uses."""

from __future__ import annotations

import re
from typing import Any

from coypu_document import sheet_rows
from coypu_drafting.definitions import BUILTIN_STYLES
from coypu_drafting.sets import BUILTIN_SETS
from coypu_io_drawings.catalogue import read_catalogue
from coypu_protocol.spec import ErrorCode
from coypu_server.drawing_context import (
    SET_DEFINITION,
    STYLE_DEFINITION,
    TEMPLATE_DEFINITION,
    builtin_record,
    builtin_set_record,
)
from fixtures.synthetic.placement import bend_session
from test_document_edits import Wire


async def _wire() -> tuple[Wire, str]:
    session, design_id = await bend_session()
    return Wire(session.project), design_id


def _state(wire: Wire) -> tuple[dict, dict]:
    return dict(wire.project.design), dict(wire.project.definitions)


async def _refusal(wire: Wire, method: str, params: dict[str, Any]):
    reply, _blobs, _events = await wire.call(method, params)
    assert reply.type == "err", reply
    return reply.error


async def _undone(wire: Wire, method: str, params: dict[str, Any]) -> dict:
    """Runs one command, undoes it and redoes it: the rows and definitions come back to the same values."""
    before = _state(wire)
    reply = await wire.ok(method, params)
    after = _state(wire)
    assert after != before, f"{method} changed nothing"
    await wire.ok("history.undo")
    assert _state(wire) == before, f"undo of {method} did not restore the rows"
    await wire.ok("history.redo")
    assert _state(wire) == after, f"redo of {method} did not restore its result"
    return reply


async def _sheet_set(wire: Wire, name: str = "Set A") -> str:
    return (await wire.ok("sheet_set.create", {"name": name}))["sheet_set_id"]


async def _sheet(wire: Wire, set_id: str, title: str = "Plan", **extra: Any) -> dict:
    params = {"sheet_set_id": set_id, "title": title, "template": "a1_landscape", "style": "neutral"}
    return await wire.ok("sheet.create", {**params, **extra})


async def _listed(wire: Wire, set_id: str) -> list[dict]:
    listing = await wire.ok("sheet_set.list", {})
    (found,) = [item for item in listing["sets"] if item["id"] == set_id]
    return list(found["sheets"])


async def test_each_command_undoes_to_the_rows_it_started_from_and_redoes_to_its_result():
    wire, design_id = await _wire()
    set_id = await _sheet_set(wire)
    plan = (await _sheet(wire, set_id, "Plan"))["sheet_id"]
    legend = (await _sheet(wire, set_id, "Legend"))["sheet_id"]
    viewport = {
        "kind": "plan",
        "rect": [20, 20, 380, 240],
        "scale_n": 500,
        "target": {"kind": "alignment_range", "alignment_id": design_id, "s_from": 0.0, "s_to": 3000.0},
    }
    added = await _undone(wire, "viewport.add", {"sheet_id": plan, "viewport": viewport})
    viewport_id = added["viewport_id"]
    await _undone(wire, "viewport.set", {"sheet_id": plan, "viewport_id": viewport_id, "scale_n": 1000})
    await _undone(wire, "viewport.delete", {"sheet_id": plan, "viewport_id": viewport_id})
    await _undone(wire, "sheet.set", {"sheet_id": plan, "title": "Plan of the bend", "fields": {"a": "b"}})
    await _undone(wire, "sheet.reorder", {"sheet_set_id": set_id, "sheet_ids": [legend, plan]})
    await _undone(wire, "sheet.delete", {"sheet_id": legend})
    await _undone(wire, "sheet_set.set", {"sheet_set_id": set_id, "name": "Set B"})
    await _undone(wire, "sheet_set.delete", {"sheet_set_id": set_id})


async def test_the_command_labels_are_the_english_labels_of_the_history():
    wire, _ = await _wire()
    await _sheet_set(wire, "Set A")
    history = await wire.ok("history.list", {})
    labels = [entry["label"] for entry in history["entries"]]
    assert "Add a sheet set 'Set A'" in labels


async def test_the_default_number_is_the_next_and_a_taken_number_is_refused():
    wire, _ = await _wire()
    set_id = await _sheet_set(wire)
    assert (await _sheet(wire, set_id, "A"))["number"] == 1
    assert (await _sheet(wire, set_id, "B"))["number"] == 2
    error = await _refusal(
        wire,
        "sheet.create",
        {
            "sheet_set_id": set_id,
            "title": "C",
            "template": "a1_landscape",
            "style": "neutral",
            "number": 1,
        },
    )
    assert error.key == "sheet.number_taken"
    assert error.args == {"number": 1}


async def test_a_position_inserts_and_the_positions_stay_contiguous():
    wire, _ = await _wire()
    set_id = await _sheet_set(wire)
    await _sheet(wire, set_id, "A")
    await _sheet(wire, set_id, "B")
    await _sheet(wire, set_id, "C", position=0)
    listed = await _listed(wire, set_id)
    assert [item["title"] for item in listed] == ["C", "A", "B"]
    assert [item["position"] for item in listed] == [0, 1, 2]


async def test_a_reorder_must_name_every_sheet_once():
    wire, _ = await _wire()
    set_id = await _sheet_set(wire)
    first = (await _sheet(wire, set_id, "A"))["sheet_id"]
    second = (await _sheet(wire, set_id, "B"))["sheet_id"]
    error = await _refusal(wire, "sheet.reorder", {"sheet_set_id": set_id, "sheet_ids": [first, first]})
    assert error.key == "sheet.reorder_set"
    assert [item["id"] for item in await _listed(wire, set_id)] == [first, second]


async def test_a_viewport_id_is_never_reused_within_its_sheet():
    wire, _ = await _wire()
    set_id = await _sheet_set(wire)
    sheet = (await _sheet(wire, set_id))["sheet_id"]
    legend = {"kind": "legend", "rect": [20, 20, 120, 60], "scale_n": 1}
    first = await wire.ok("viewport.add", {"sheet_id": sheet, "viewport": legend})
    await wire.ok("viewport.delete", {"sheet_id": sheet, "viewport_id": first["viewport_id"]})
    second = await wire.ok("viewport.add", {"sheet_id": sheet, "viewport": legend})
    assert (first["viewport_id"], second["viewport_id"]) == ("v1", "v2")


async def test_a_refused_command_changes_nothing():
    wire, _ = await _wire()
    set_id = await _sheet_set(wire)
    before = _state(wire)
    error = await _refusal(
        wire,
        "sheet.create",
        {
            "sheet_set_id": set_id,
            "title": "X",
            "template": "no-such-template",
            "style": "neutral",
        },
    )
    assert error.key == "drawing.definition_unknown"
    assert _state(wire) == before


async def test_a_built_in_template_is_embedded_by_hash_on_first_use():
    wire, _ = await _wire()
    set_id = await _sheet_set(wire)
    sheet = (await _sheet(wire, set_id))["sheet_id"]
    digest = builtin_record(TEMPLATE_DEFINITION, "a1_landscape").sha256
    assert digest in wire.project.definitions
    assert sheet_rows.sheet_of(wire.project.design[sheet].data).template == digest
    listed = (await wire.ok("drawing.templates", {}))["templates"]
    assert any(item["hash"] == digest and item["builtin"] for item in listed)


async def test_the_built_in_drawing_sets_are_listed_beside_the_templates_and_styles():
    """T-254 contract 4 (F272): `drawing.templates` lists each built-in drawing set with `builtin: true`, by
    the hash `drawing.generate_set` takes, once, whether or not the project holds a copy."""
    wire, _ = await _wire()
    expected = {builtin_set_record(name).sha256: builtin_set_record(name).name for name in BUILTIN_SETS}
    assert expected

    def sets_listed(listed: list[dict]) -> dict[str, str]:
        found = [item for item in listed if item["kind"] == SET_DEFINITION and item["builtin"]]
        assert len(found) == len({item["hash"] for item in found})
        return {item["hash"]: item["name"] for item in found}

    assert sets_listed((await wire.ok("drawing.templates", {}))["templates"]) == expected
    record = builtin_set_record("default")
    wire.project.definitions[record.sha256] = record
    assert sets_listed((await wire.ok("drawing.templates", {}))["templates"]) == expected


async def test_an_edited_built_in_style_imports_under_a_new_hash_and_a_sheet_set_uses_it():
    wire, _ = await _wire()
    set_id = await _sheet_set(wire)
    sheet = (await _sheet(wire, set_id))["sheet_id"]
    builtin = builtin_record(STYLE_DEFINITION, "neutral").sha256
    text = read_catalogue(BUILTIN_STYLES["neutral"])
    colour = re.search(r"#[0-9a-fA-F]{6}", text)
    assert colour is not None
    replacement = "#00ff00" if colour.group(0).lower() == "#ff0000" else "#ff0000"
    changed = text[: colour.start()] + replacement + text[colour.end() :]
    imported = await wire.ok("drawing.import_definition", {"text": changed})
    assert imported["hash"] != builtin
    assert imported["kind"] == STYLE_DEFINITION
    assert imported["builtin"] is False
    await wire.ok("sheet.set", {"sheet_id": sheet, "style": imported["hash"]})
    assert sheet_rows.sheet_of(wire.project.design[sheet].data).style == imported["hash"]


async def test_a_broken_definition_is_refused_with_its_line_and_column():
    wire, _ = await _wire()
    error = await _refusal(wire, "drawing.import_definition", {"text": "schema: coypu/sheet/1\npaper: [\n"})
    assert error.code == ErrorCode.BAD_PARAMS
    assert {"line", "column"} <= set(error.args)
    assert error.args["line"] >= 1


async def test_a_sheet_of_a_set_that_does_not_exist_is_refused():
    wire, _ = await _wire()
    error = await _refusal(
        wire,
        "sheet.create",
        {
            "sheet_set_id": "no-such-set",
            "title": "X",
            "template": "a1_landscape",
            "style": "neutral",
        },
    )
    assert error.key == "sheet.unknown_set"


async def test_sheets_and_their_viewports_survive_a_save_and_a_reopen(tmp_path):
    wire, design_id = await _wire()
    set_id = await _sheet_set(wire)
    sheet = (await _sheet(wire, set_id, "Plan"))["sheet_id"]
    await wire.ok(
        "viewport.add",
        {
            "sheet_id": sheet,
            "viewport": {
                "kind": "plan",
                "rect": [20, 20, 380, 240],
                "scale_n": 500,
                "target": {
                    "kind": "alignment_range",
                    "alignment_id": design_id,
                    "s_from": 0.0,
                    "s_to": 3000.0,
                },
            },
        },
    )
    before = await wire.ok("sheet.get", {"sheet_id": sheet})
    path = tmp_path / "sheets.coypub"
    await wire.ok("project.save", {"path": str(path)})
    await wire.ok("project.open", {"path": str(path)})
    after = await wire.ok("sheet.get", {"sheet_id": sheet})
    assert after == before
