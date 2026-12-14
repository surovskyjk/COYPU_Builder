"""T-167 with T-173: alignment designs are design rows, so the variant, status and stage commands handle them
through the built-in registration (`migrations.DESIGN_KINDS`), with no code of their own.

- `variant.create` copies a design with a new id, the same lineage and the identical `data`; editing the copy
  leaves the original as it was.
- `variant.compare` reports an edited design as `changed` in `data`, and an unedited one as `same`.
- `variant.delete` removes the variant's designs, and undo brings them back byte-identical. A run attached
  to one of them is detached, so the saved file opens; undo attaches it again.
- `entity.set_status` and `entity.set_stage` take a design, and an edit keeps the stage and applies the one
  status rule (`design_tables.status_after_edit`).
- A design made or derived while a variant is active belongs to it, and only the active variant's designs
  are served as current.
- A run's attachment key is the key of the design decoded from the saved row."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import pytest
from websockets.asyncio.client import connect

from coypu_document import coypub
from coypu_document.design_codec import design_key
from coypu_server.app import serve
from fixtures.synthetic.project_wire import Client, _kralupy
from test_design_commands import _run_csv, _runs_by_id

TABLES = ("variant", "stage", "entity", "blob", "source_dataset", "source_file")
"""The tables a save writes, compared row by row."""
SIMPLE: dict[str, Any] = {
    "name": "Simple",
    "pis": [
        {"e": 0.0, "n": 0.0},
        {
            "e": 0.0,
            "n": 1000.0,
            "radius": 300.0,
            "entry": {"kind": "clothoid", "length": 60.0},
            "exit": {"kind": "clothoid", "length": 60.0},
        },
        {"e": 800.0, "n": 1000.0},
    ],
    "vpis": [{"station": 0.0, "height": 200.0}, {"station": 1500.0, "height": 203.0}],
}
"""A feasible design made in the app: one curve between two straights, on a constant grade."""


@pytest.fixture
async def server():
    srv = await serve(host="127.0.0.1", port=0, allow_no_token=True)
    try:
        yield srv
    finally:
        srv.close()
        await srv.wait_closed()


@pytest.fixture
def server_url(server) -> str:
    port = server.sockets[0].getsockname()[1]
    return f"ws://127.0.0.1:{port}"


async def _project(server_url: str, path: Path, *, kralupy: bool = False) -> None:
    """A saved project, empty or with the Kralupy alignment as context. A reopened project holds its Base
    variant in memory, which the variant commands address."""
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        if kralupy:
            await _kralupy(client)
        await client.ok("s", "project.save", {"path": str(path)})


@asynccontextmanager
async def _opened(server_url: str, path: Path) -> AsyncIterator[Client]:
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("o", "project.open", {"path": str(path)})
        yield client


async def _rows(client: Client, path: Path) -> dict[str, dict[str, Any]]:
    """Save, then read every design row of the file by id, as a dict of its columns."""
    await client.ok("save", "project.save", {"path": str(path)})
    conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        found = conn.execute("SELECT * FROM entity WHERE variant_id IS NOT NULL").fetchall()
        return {row["id"]: dict(row) for row in found}
    finally:
        conn.close()


async def _dump(client: Client, path: Path) -> dict[str, list]:
    """Save, then the rows of each table a save writes, sorted, as the file holds them."""
    await client.ok("save", "project.save", {"path": str(path)})
    conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    try:
        dump: dict[str, list] = {}
        for table in TABLES:
            names = ", ".join(f'"{row[1]}"' for row in conn.execute(f"PRAGMA table_info({table})"))
            dump[table] = sorted(conn.execute(f"SELECT {names} FROM {table}").fetchall(), key=repr)
        return dump
    finally:
        conn.close()


async def _base(client: Client) -> str:
    return (await client.ok("vl", "variant.list"))["active"]


async def _move_end(client: Client, design_id: str, by: float) -> dict[str, Any]:
    """Move the end PI east by `by` metres: a feasible edit of `SIMPLE` that changes the design."""
    design = await client.ok("dg", "design.get", {"design_id": design_id})
    end = design["pis"][-1]
    edit = {"kind": "move_pi", "index": len(design["pis"]) - 1, "e": end["e"] + by, "n": end["n"]}
    return await client.ok("de", "design.edit", {"design_id": design_id, "edit": edit})


def _copy_of(rows: dict[str, dict[str, Any]], original: str, variant_id: str) -> dict[str, Any]:
    lineage = rows[original]["lineage"]
    (copy,) = [row for row in rows.values() if row["variant_id"] == variant_id and row["lineage"] == lineage]
    return copy


async def test_variant_create_copies_an_alignment_design_and_editing_the_copy_keeps_the_original(
    server_url, tmp_path
):
    path = tmp_path / "copy.coypub"
    await _project(server_url, path)
    async with _opened(server_url, path) as client:
        original = (await client.ok("c", "design.create", SIMPLE))["design_id"]
        variant_b = (await client.ok("v", "variant.create", {"name": "B"}))["id"]
        rows = await _rows(client, path)
        copy = _copy_of(rows, original, variant_b)
        before = rows[original]
        assert copy["id"] != original
        assert copy["kind"] == "alignment_design"
        assert copy["lineage"] == before["lineage"]
        assert copy["data"] == before["data"], "the copy holds the identical design JSON"
        assert json.loads(copy["data"])["design"]["pis"][2] == {
            "e": 800.0,
            "n": 1000.0,
            "radius": None,
            "entry": {"kind": "none", "length": 0.0},
            "exit": {"kind": "none", "length": 0.0},
            "locks": [],
        }

        await client.ok("a", "variant.activate", {"id": variant_b})
        await _move_end(client, copy["id"], 25.0)
        after = await _rows(client, path)
        assert after[original] == before
        assert after[copy["id"]]["data"] != copy["data"]
        assert json.loads(after[copy["id"]]["data"])["design"]["pis"][2]["e"] == 825.0


async def test_variant_compare_reports_an_edited_design_changed_in_data_and_an_unedited_one_same(
    server_url, tmp_path
):
    path = tmp_path / "compare.coypub"
    await _project(server_url, path)
    async with _opened(server_url, path) as client:
        base = await _base(client)
        edited = (await client.ok("c1", "design.create", SIMPLE))["design_id"]
        kept = (await client.ok("c2", "design.create", {**SIMPLE, "name": "Kept"}))["design_id"]
        variant_b = (await client.ok("v", "variant.create", {"name": "B"}))["id"]
        rows = await _rows(client, path)
        await client.ok("a", "variant.activate", {"id": variant_b})
        await _move_end(client, _copy_of(rows, edited, variant_b)["id"], 25.0)

        result = await client.ok("cmp", "variant.compare", {"a": base, "b": variant_b})
        by_lineage = {row["lineage"]: row for row in result["rows"]}
        assert by_lineage[rows[edited]["lineage"]] == {
            "lineage": rows[edited]["lineage"],
            "kind": "alignment_design",
            "state": "changed",
            "fields": ["data"],
        }
        assert by_lineage[rows[kept]["lineage"]] == {
            "lineage": rows[kept]["lineage"],
            "kind": "alignment_design",
            "state": "same",
            "fields": [],
        }


async def test_variant_delete_removes_its_designs_and_undo_restores_them_byte_identical(server_url, tmp_path):
    path = tmp_path / "delete.coypub"
    await _project(server_url, path)
    async with _opened(server_url, path) as client:
        base = await _base(client)
        original = (await client.ok("c", "design.create", SIMPLE))["design_id"]
        variant_b = (await client.ok("v", "variant.create", {"name": "B"}))["id"]
        await client.ok("a", "variant.activate", {"id": variant_b})
        copy = _copy_of(await _rows(client, path), original, variant_b)["id"]
        await _move_end(client, copy, 25.0)
        before = await _dump(client, path)

        deleted = await client.ok("d", "variant.delete", {"id": variant_b})
        assert deleted == {"id": variant_b, "removed_rows": 1}
        rows = await _rows(client, path)
        assert sorted(rows) == [original]
        assert rows[original]["variant_id"] == base
        listed = await client.ok("l", "alignment.list")
        assert [item["alignment_id"] for item in listed["alignments"]] == [original]

        await client.ok("u", "history.undo")
        assert await _dump(client, path) == before
        await client.ok("a2", "variant.activate", {"id": variant_b})
        restored = await client.ok("g", "design.get", {"design_id": copy})
        assert restored["pis"][-1]["e"] == 825.0


async def test_set_status_and_set_stage_work_on_an_alignment_design(server_url, tmp_path):
    path = tmp_path / "status.coypub"
    await _project(server_url, path)
    async with _opened(server_url, path) as client:
        design_id = (await client.ok("c", "design.create", SIMPLE))["design_id"]
        await client.ok("st", "entity.set_status", {"ids": [design_id], "status": "to_be_removed"})
        assert (await client.ok("g1", "design.get", {"design_id": design_id}))["status"] == "to_be_removed"
        stage_id = (await client.ok("sc", "stage.create", {"name": "Stage 1"}))["id"]
        await client.ok("ss", "entity.set_stage", {"ids": [design_id], "stage_id": stage_id})
        assert [stage["objects"] for stage in (await client.ok("sl", "stage.list"))["stages"]] == [1]

        edited = await _move_end(client, design_id, 25.0)
        assert edited["status"] == "to_be_removed", "the one status rule keeps a design to be removed"
        row = (await _rows(client, path))[design_id]
        assert (row["status"], row["stage_id"]) == ("to_be_removed", stage_id)

        await client.ok("st2", "entity.set_status", {"ids": [design_id], "status": "existing"})
        assert (await _move_end(client, design_id, 5.0))["status"] == "modified"
        await client.ok("u1", "history.undo")
        assert (await client.ok("g2", "design.get", {"design_id": design_id}))["status"] == "existing"
        await client.ok("u2", "history.undo")
        assert (await client.ok("g3", "design.get", {"design_id": design_id}))["status"] == "to_be_removed"


async def test_a_design_derived_while_variant_b_is_active_belongs_to_b(server_url, tmp_path):
    path = tmp_path / "derive.coypub"
    await _project(server_url, path, kralupy=True)
    async with _opened(server_url, path) as client:
        base = await _base(client)
        alignment_id = (await client.ok("i", "project.get"))["alignments"][0]["alignment_id"]
        variant_b = (await client.ok("v", "variant.create", {"name": "B"}))["id"]
        await client.ok("a", "variant.activate", {"id": variant_b})
        derived = await client.ok("d", "design.derive", {"alignment_id": alignment_id})
        assert derived["stored"] is True
        design_id = derived["design_id"]
        row = (await _rows(client, path))[design_id]
        assert (row["variant_id"], row["status"]) == (variant_b, "existing")
        assert json.loads(row["provenance"]) == {"derived_from": alignment_id}

        listed = [item["alignment_id"] for item in (await client.ok("l1", "alignment.list"))["alignments"]]
        assert listed == [alignment_id, design_id]
        await client.ok("a2", "variant.activate", {"id": base})
        listed = [item["alignment_id"] for item in (await client.ok("l2", "alignment.list"))["alignments"]]
        assert listed == [alignment_id]
        refused, _ = await client.call("g", "design.get", {"design_id": design_id})
        assert (refused.type, refused.error.code) == ("err", "E_NOT_FOUND")
        assert "another variant" in refused.error.message
        frames, _ = await client.call("f", "alignment.frame_table", {"alignment_id": design_id})
        assert (frames.type, frames.error.code) == ("err", "E_NOT_FOUND")


async def test_a_variant_delete_detaches_a_run_on_its_design_and_the_key_is_the_saved_rows(
    server_url, tmp_path, kralupy_project
):
    """A run attached to a design of a deleted variant is detached, so the saved file opens; undo attaches
    it again. The attachment key a save writes is the key of the design decoded from its saved row."""
    path = tmp_path / "runs.coypub"
    await _project(server_url, path, kralupy=True)
    csv = _run_csv(kralupy_project.kinematics_run(0), tmp_path / "kralupy_run.csv")
    async with _opened(server_url, path) as client:
        alignment_id = (await client.ok("i", "project.get"))["alignments"][0]["alignment_id"]
        variant_b = (await client.ok("v", "variant.create", {"name": "B"}))["id"]
        await client.ok("a", "variant.activate", {"id": variant_b})
        design_id = (await client.ok("d", "design.derive", {"alignment_id": alignment_id}))["design_id"]
        run_id = (await client.ok("k", "import.kinematics", {"path": str(csv), "alignment_id": design_id}))[
            "runs"
        ][0]["run_id"]

        await client.ok("s", "project.save", {"path": str(path)})
        document = coypub.read_document(path)
        stored_key = design_key(document.alignment_designs()[design_id].design)
        assert document.runs[run_id].attached_key == stored_key

        await client.ok("x", "variant.delete", {"id": variant_b})
        assert (await _runs_by_id(client))[run_id]["alignment_id"] is None
        await client.ok("s2", "project.save", {"path": str(path)})
        reopened = coypub.read_document(path)
        assert design_id not in reopened.design
        assert reopened.runs[run_id].alignment_id is None

        await client.ok("u", "history.undo")
        restored = (await _runs_by_id(client))[run_id]
        assert (restored["alignment_id"], restored["stale"]) == (design_id, False)


async def test_variant_compare_gives_the_span_of_a_changed_design_and_none_for_an_added_one(
    server_url, tmp_path
):
    """T-206 part A: a changed alignment design carries the span where the two variants differ (the start and
    the end in each), and an added one carries none."""
    path = tmp_path / "compare_span.coypub"
    await _project(server_url, path)
    async with _opened(server_url, path) as client:
        base = await _base(client)
        edited = (await client.ok("c1", "design.create", SIMPLE))["design_id"]
        variant_b = (await client.ok("v", "variant.create", {"name": "B"}))["id"]
        rows = await _rows(client, path)
        await client.ok("a", "variant.activate", {"id": variant_b})
        copy = _copy_of(rows, edited, variant_b)["id"]
        await _move_end(client, copy, 25.0)
        added = (await client.ok("c3", "design.create", {**SIMPLE, "name": "Added"}))["design_id"]

        result = await client.ok("cmp", "variant.compare", {"a": base, "b": variant_b})
        by_b = {obj["b_id"]: obj for obj in result["objects"] if obj["b_id"] is not None}
        span = by_b[copy]["span"]
        assert span is not None
        assert span["alignment_id"] == copy
        assert 0.0 <= span["before_start"] < span["before_end"] <= span["before_start"] + 1e6
        assert span["after_end"] - span["after_start"] == pytest.approx(
            span["before_end"] - span["before_start"] + span["delta"], abs=1e-6
        )
        assert span["delta"] > 0.0
        assert by_b[added]["span"] is None
        assert by_b[added]["a_id"] is None
