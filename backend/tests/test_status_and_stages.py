"""T-167 (D51, D52, ADR 0014 §5): the status of design objects and the construction stages.

Each refusal has its test and leaves the file as it was. One command over several ids is one history entry,
and undo restores every row. `status_after_edit` is the rule T-173 implements on an object's first edit
(acceptance 5)."""

from __future__ import annotations

import pytest

from coypu_document import migrations
from coypu_document.design_tables import status_after_edit
from test_variants import (  # noqa: F401 (the fixtures are the shared ones of the variant tests)
    design_rows,
    dump,
    opened,
    project_file,
    server,
    server_url,
    variant_ids,
    wall_kind,
)

pytestmark = pytest.mark.usefixtures("wall_kind")


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("existing", "modified"),
        ("modified", "modified"),
        ("new", "new"),
        ("to_be_removed", "to_be_removed"),
        (None, None),
    ],
)
def test_status_after_an_edit(before, after):
    assert status_after_edit(before) == after


def test_status_after_an_edit_refuses_a_value_that_is_not_a_status():
    with pytest.raises(ValueError):
        status_after_edit("removed")


def test_the_status_values_are_the_four_of_d51():
    assert migrations.STATUSES == ("existing", "new", "modified", "to_be_removed")


async def save(client) -> None:
    await client.ok("s", "project.save")


async def history_length(client) -> int:
    return len((await client.ok("hl", "history.list"))["entries"])


async def test_set_status_on_several_objects_is_one_history_entry_and_undoes_together(server_url, tmp_path):  # noqa: F811
    path, _ = await project_file(server_url, tmp_path, walls=3)
    base = variant_ids(path)["Base"]
    ids = [row["id"] for row in design_rows(path, base)]
    async with opened(server_url, path) as client:
        await save(client)
        before = dump(path)
        entries = await history_length(client)
        result = await client.ok("st", "entity.set_status", {"ids": ids[:2], "status": "to_be_removed"})
        assert result["ids"] == ids[:2]
        assert await history_length(client) == entries + 1
        await save(client)
        changed = {row["id"]: row["status"] for row in design_rows(path, base)}
        assert changed[ids[0]] == changed[ids[1]] == "to_be_removed"
        await client.ok("u", "history.undo")
        await save(client)
        assert dump(path) == before


async def test_a_command_that_changes_nothing_adds_no_history_entry_and_keeps_the_redo_entries(
    server_url,  # noqa: F811
    tmp_path,
):
    path, _ = await project_file(server_url, tmp_path, walls=2)
    base = variant_ids(path)["Base"]
    rows = design_rows(path, base)
    first, second = rows[0], rows[1]
    async with opened(server_url, path) as client:
        changed = "modified" if first["status"] != "modified" else "new"
        await client.ok("set", "entity.set_status", {"ids": [first["id"]], "status": changed})
        await client.ok("undo", "history.undo")
        before = len((await client.ok("h0", "history.list"))["entries"])
        await client.ok("same", "entity.set_status", {"ids": [second["id"]], "status": second["status"]})
        assert len((await client.ok("h1", "history.list"))["entries"]) == before
        await client.ok("redo", "history.redo")
        await client.ok("s", "project.save")
    statuses = {row["id"]: row["status"] for row in design_rows(path, base)}
    assert statuses[first["id"]] == changed
    assert statuses[second["id"]] == second["status"]


async def test_set_status_refuses_a_context_id_and_leaves_the_file_as_it_was(server_url, tmp_path):  # noqa: F811
    path, context = await project_file(server_url, tmp_path, walls=2)
    base = variant_ids(path)["Base"]
    ids = [row["id"] for row in design_rows(path, base)]
    async with opened(server_url, path) as client:
        await save(client)
        before = dump(path)
        refused, _ = await client.call(
            "c", "entity.set_status", {"ids": [ids[0], context["alignment"]], "status": "new"}
        )
        assert (refused.type, refused.error.code) == ("err", "E_BAD_PARAMS")
        assert "context object" in refused.error.message
        await save(client)
        assert dump(path) == before


async def test_set_status_refuses_a_bad_status_an_unknown_id_and_an_empty_or_repeated_list(
    server_url,  # noqa: F811
    tmp_path,
):
    path, _ = await project_file(server_url, tmp_path, walls=2)
    base = variant_ids(path)["Base"]
    ids = [row["id"] for row in design_rows(path, base)]
    async with opened(server_url, path) as client:
        await save(client)
        before = dump(path)
        cases = [
            ("bad", {"ids": [ids[0]], "status": "removed"}, "E_BAD_PARAMS"),
            ("unknown", {"ids": ["no-such-object"], "status": "new"}, "E_NOT_FOUND"),
            ("empty", {"ids": [], "status": "new"}, "E_BAD_PARAMS"),
            ("twice", {"ids": [ids[0], ids[0]], "status": "new"}, "E_BAD_PARAMS"),
        ]
        for request_id, params, code in cases:
            refused, _ = await client.call(request_id, "entity.set_status", params)
            assert (refused.type, refused.error.code) == ("err", code), request_id
        await save(client)
        assert dump(path) == before


async def test_stage_dates_are_iso_dates_and_the_end_is_not_before_the_start(server_url, tmp_path):  # noqa: F811
    path, _ = await project_file(server_url, tmp_path, walls=0)
    async with opened(server_url, path) as client:
        for request_id, params, reason in [
            ("bad-start", {"name": "A", "planned_start": "2026-02-30"}, "planned_start"),
            ("leap", {"name": "B", "planned_start": "2026-02-29"}, "planned_start"),
            ("week", {"name": "C", "planned_start": "2026-W01-1"}, "planned_start"),
            ("short", {"name": "D", "planned_start": "26-01-01"}, "planned_start"),
            ("bad-end", {"name": "E", "planned_end": "31.12.2026"}, "planned_end"),
            ("order", {"name": "F", "planned_start": "2026-06-01", "planned_end": "2026-05-31"}, "before"),
        ]:
            refused, _ = await client.call(request_id, "stage.create", params)
            assert (refused.type, refused.error.code) == ("err", "E_BAD_PARAMS"), request_id
            assert reason in refused.error.message
        created = await client.ok(
            "ok",
            "stage.create",
            {"name": "Foundations", "planned_start": "2026-03-01", "planned_end": "2026-03-01"},
        )
        assert created["id"]
        listed = await client.ok("l", "stage.list")
        assert [(item["name"], item["order"]) for item in listed["stages"]] == [("Foundations", 0)]


async def test_stage_update_keeps_absent_fields_and_clears_null_dates(server_url, tmp_path):  # noqa: F811
    path, _ = await project_file(server_url, tmp_path, walls=0)
    async with opened(server_url, path) as client:
        stage = await client.ok(
            "c", "stage.create", {"name": "Piers", "planned_start": "2026-04-01", "planned_end": "2026-04-30"}
        )
        kept = await client.ok("u1", "stage.update", {"id": stage["id"], "note": "first pass"})
        assert (kept["planned_start"], kept["planned_end"], kept["note"]) == (
            "2026-04-01",
            "2026-04-30",
            "first pass",
        )
        cleared = await client.ok("u2", "stage.update", {"id": stage["id"], "planned_end": None})
        assert (cleared["planned_start"], cleared["planned_end"]) == ("2026-04-01", None)
        open_ended = await client.ok(
            "u2b", "stage.update", {"id": stage["id"], "planned_start": "2026-05-01"}
        )
        assert open_ended["planned_start"] == "2026-05-01"
        await client.ok(
            "u2c",
            "stage.update",
            {"id": stage["id"], "planned_start": "2026-04-01", "planned_end": "2026-04-30"},
        )
        refused, _ = await client.call(
            "u3", "stage.update", {"id": stage["id"], "planned_start": "2026-05-01"}
        )
        assert (refused.type, refused.error.code) == ("err", "E_BAD_PARAMS")
        nothing, _ = await client.call("u4", "stage.update", {"id": stage["id"]})
        assert (nothing.type, nothing.error.code) == ("err", "E_BAD_PARAMS")
        missing, _ = await client.call("u5", "stage.update", {"id": "no-such-stage", "name": "x"})
        assert (missing.type, missing.error.code) == ("err", "E_NOT_FOUND")


async def test_stage_reorder_takes_a_permutation_and_undoes(server_url, tmp_path):  # noqa: F811
    path, _ = await project_file(server_url, tmp_path, walls=0)
    async with opened(server_url, path) as client:
        first = (await client.ok("a", "stage.create", {"name": "One"}))["id"]
        second = (await client.ok("b", "stage.create", {"name": "Two"}))["id"]
        third = (await client.ok("c", "stage.create", {"name": "Three"}))["id"]
        await save(client)
        before = dump(path)
        for request_id, ids in [
            ("short", [first, second]),
            ("twice", [first, first, third]),
            ("unknown", [first, second, "no-such-stage"]),
        ]:
            refused, _ = await client.call(request_id, "stage.reorder", {"ids": ids})
            assert (refused.type, refused.error.code) == ("err", "E_BAD_PARAMS"), request_id
        reordered = await client.ok("r", "stage.reorder", {"ids": [third, first, second]})
        assert [item["id"] for item in reordered["stages"]] == [third, first, second]
        assert [item["order"] for item in reordered["stages"]] == [0, 1, 2]
        await save(client)
        assert dump(path) != before
        await client.ok("u", "history.undo")
        await save(client)
        assert dump(path) == before


async def test_deleting_a_stage_renumbers_the_rest_from_zero_and_undoes(server_url, tmp_path):  # noqa: F811
    path, _ = await project_file(server_url, tmp_path, walls=0)
    async with opened(server_url, path) as client:
        first = (await client.ok("a", "stage.create", {"name": "One"}))["id"]
        middle = (await client.ok("b", "stage.create", {"name": "Two"}))["id"]
        last = (await client.ok("c", "stage.create", {"name": "Three"}))["id"]
        await save(client)
        before = dump(path)
        await client.ok("d", "stage.delete", {"id": middle})
        listed = (await client.ok("l", "stage.list"))["stages"]
        assert [(item["id"], item["order"]) for item in listed] == [(first, 0), (last, 1)]
        await save(client)
        stored = sorted((row[0], row[2]) for row in dump(path)["stage"])
        assert stored == sorted([(first, 0), (last, 1)])
        await client.ok("u", "history.undo")
        await save(client)
        assert dump(path) == before
        created = (await client.ok("e", "stage.create", {"name": "Four"}))["id"]
        listed = (await client.ok("l2", "stage.list"))["stages"]
        assert [item["order"] for item in listed] == [0, 1, 2, 3]
        assert listed[-1]["id"] == created


async def test_a_stage_in_use_is_deleted_only_with_reassign_to(server_url, tmp_path):  # noqa: F811
    path, _ = await project_file(server_url, tmp_path, walls=3)
    base = variant_ids(path)["Base"]
    ids = [row["id"] for row in design_rows(path, base)]
    async with opened(server_url, path) as client:
        used = (await client.ok("a", "stage.create", {"name": "Used"}))["id"]
        other = (await client.ok("b", "stage.create", {"name": "Other"}))["id"]
        await client.ok("set", "entity.set_stage", {"ids": ids[:2], "stage_id": used})
        await save(client)
        before = dump(path)
        refused, _ = await client.call("d1", "stage.delete", {"id": used})
        assert (refused.type, refused.error.code) == ("err", "E_BAD_PARAMS")
        assert "give reassign_to" in refused.error.message
        self_move, _ = await client.call("d2", "stage.delete", {"id": used, "reassign_to": used})
        assert (self_move.type, self_move.error.code) == ("err", "E_BAD_PARAMS")
        unknown, _ = await client.call("d3", "stage.delete", {"id": used, "reassign_to": "no-such-stage"})
        assert (unknown.type, unknown.error.code) == ("err", "E_NOT_FOUND")
        await save(client)
        assert dump(path) == before
        moved = await client.ok("d4", "stage.delete", {"id": used, "reassign_to": other})
        assert moved["reassigned"] == 2
        await save(client)
        staged = {row["id"]: row["stage_id"] for row in design_rows(path, base)}
        assert staged[ids[0]] == staged[ids[1]] == other
        assert staged[ids[2]] is None
        after = dump(path)
        await client.ok("u", "history.undo")
        await save(client)
        assert dump(path) == before
        await client.ok("r", "history.redo")
        await save(client)
        assert dump(path) == after


async def test_a_stage_in_use_can_be_unstaged_by_a_null_reassignment(server_url, tmp_path):  # noqa: F811
    path, _ = await project_file(server_url, tmp_path, walls=2)
    base = variant_ids(path)["Base"]
    ids = [row["id"] for row in design_rows(path, base)]
    async with opened(server_url, path) as client:
        used = (await client.ok("a", "stage.create", {"name": "Used"}))["id"]
        await client.ok("set", "entity.set_stage", {"ids": ids, "stage_id": used})
        released = await client.ok("d", "stage.delete", {"id": used, "reassign_to": None})
        assert released["reassigned"] == 2
        assert (await client.ok("l", "stage.list"))["stages"] == []
        await save(client)
        assert {row["stage_id"] for row in design_rows(path, base)} == {None}


async def test_set_stage_refuses_context_and_unknown_stages(server_url, tmp_path):  # noqa: F811
    path, context = await project_file(server_url, tmp_path, walls=1)
    base = variant_ids(path)["Base"]
    ids = [row["id"] for row in design_rows(path, base)]
    async with opened(server_url, path) as client:
        stage = (await client.ok("a", "stage.create", {"name": "Sheet"}))["id"]
        await save(client)
        before = dump(path)
        refused, _ = await client.call(
            "c", "entity.set_stage", {"ids": [context["alignment"]], "stage_id": stage}
        )
        assert (refused.type, refused.error.code) == ("err", "E_BAD_PARAMS")
        missing, _ = await client.call("m", "entity.set_stage", {"ids": ids, "stage_id": "no-such-stage"})
        assert (missing.type, missing.error.code) == ("err", "E_NOT_FOUND")
        await save(client)
        assert dump(path) == before
        await client.ok("ok", "entity.set_stage", {"ids": ids, "stage_id": stage})
        listed = await client.ok("l", "stage.list")
        assert listed["stages"][0]["objects"] == 1
