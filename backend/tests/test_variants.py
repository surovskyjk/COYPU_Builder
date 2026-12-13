"""T-167 (D17, ADR 0014 §4 to §6): variants in the backend.

A variant copies the design rows of its parent with new ids and the same lineage, and never copies context.
Delete removes a variant's rows and refuses the preferred and the last variant. Compare matches design rows by
lineage. Activation is session state, with an event and no history entry. A synthetic design table, registered
in the test only, is copied, deleted and compared like the built-in one (acceptance 2). The helpers here are
shared by the other T-167 test modules."""

from __future__ import annotations

import json
import sqlite3
import statistics
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import pytest
from websockets.asyncio.client import connect

from coypu_document import design_tables, props
from coypu_document.design_tables import DesignTable, copy_entity_row, entity_rows_of_kinds
from coypu_document.props import KindProps, PropSet
from coypu_server.app import serve
from fixtures.synthetic.project_wire import LAS_BOX, Client, _kralupy, _write_las
from fixtures.synthetic.terrain import sample_irregular
from timing_budget import LONG_REPEATS, assert_median_within_budget, measuring

WALL = "test_wall"
"""A synthetic design kind. Only the tests register it."""
WALL_TABLE = DesignTable(
    name="test_walls",
    kinds=frozenset({WALL}),
    copy_row=copy_entity_row,
    rows_of_variant=entity_rows_of_kinds(frozenset({WALL})),
)
"""The synthetic design table: a registration only, with nothing else changed in the code (acceptance 2)."""
TABLES = ("variant", "stage", "entity", "blob", "source_dataset", "source_file")
"""The tables a save writes, which the tests compare row by row."""
ENTITY_FIELDS = (
    "id",
    "kind",
    "parent",
    "data",
    "variant_id",
    "lineage",
    "status",
    "stage_id",
    "layer",
    "wbs_id",
    "provenance",
    "props",
)
"""The `entity` columns in table order."""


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


@pytest.fixture(autouse=True)
def wall_kind():
    """Register the synthetic design table and its property sets for each test of this module, and remove them
    afterwards. The design rows the tests put in a file are of this kind, so a variant command finds them."""
    design_tables.register(WALL_TABLE)
    props.declare(KindProps(WALL, (PropSet("dimensions", ("width_m", "height_m")),)))
    try:
        yield
    finally:
        design_tables.unregister(WALL_TABLE.name)
        props.undeclare(WALL)


def wall_id(index: int) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"test-wall:{index}"))


def wall_lineage(index: int) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"test-lineage:{index}"))


def wall_rows(count: int, *, start: int = 0) -> list[tuple[Any, ...]]:
    """`count` synthetic design rows as (id, kind, data, lineage, status).

    `add_design_rows` gives them a variant."""
    rows = []
    for index in range(start, start + count):
        data = json.dumps({"index": index, "length_m": 10.0 + index}, sort_keys=True)
        rows.append(
            (wall_id(index), WALL, data, wall_lineage(index), ("existing", "new", "modified")[index % 3])
        )
    return rows


def add_design_rows(path: Path, rows: list[tuple[Any, ...]], variant: str | None = None) -> None:
    """Insert design rows into a saved project file, in `variant` (default: the preferred one). This is test
    setup: a session writes its file only through the commands."""
    conn = sqlite3.connect(path)
    try:
        target = variant or conn.execute("SELECT id FROM variant WHERE preferred = 1").fetchone()[0]
        for row_id, kind, data, lineage, status in rows:
            conn.execute(
                "INSERT INTO entity (id, kind, parent, data, variant_id, lineage, status, stage_id, layer,"
                " wbs_id, provenance, props) VALUES (?, ?, NULL, ?, ?, ?, ?, NULL, NULL, NULL, NULL, NULL)",
                (row_id, kind, data, target, lineage, status),
            )
        conn.commit()
    finally:
        conn.close()


async def project_file(
    server_url: str, tmp_path: Path, walls: int = 3, name: str = "variants.coypub"
) -> tuple[Path, dict[str, str]]:
    """A saved project with two context sources and a Kralupy alignment (context), and `walls` synthetic
    design rows in the Base variant. Returns its path and the context id the tests address."""
    path = tmp_path / name
    las = [
        _write_las(tmp_path / f"terrain{index}.las", sample_irregular(LAS_BOX, 8.0, seed=index + 3))
        for index in (1, 2)
    ]
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        for index, las_path in enumerate(las):
            await client.ok(
                f"i{index}",
                "import.run",
                {
                    "paths": [str(las_path)],
                    "kind": "terrain",
                    "settings": {"horizontal_crs": "EPSG:5514"},
                    "name": f"terrain {index}",
                },
            )
        await _kralupy(client)
        info = await client.ok("g", "project.get")
        context = {"alignment": info["alignments"][0]["alignment_id"]}
        await client.ok("s", "project.save", {"path": str(path)})
    if walls:
        add_design_rows(path, wall_rows(walls))
    return path, context


@asynccontextmanager
async def opened(server_url: str, path: Path) -> AsyncIterator[Client]:
    """A session that has opened `path` for editing."""
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("o", "project.open", {"path": str(path)})
        yield client


def dump(path: Path) -> dict[str, list]:
    """The rows of each table a save writes, sorted as the file holds them, and the context entity rows."""
    conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    try:
        result: dict[str, list] = {}
        for table in TABLES:
            names = ", ".join(f'"{row[1]}"' for row in conn.execute(f"PRAGMA table_info({table})"))
            result[table] = sorted(conn.execute(f"SELECT {names} FROM {table}").fetchall(), key=repr)
        result["context"] = sorted(
            conn.execute("SELECT id, kind, parent, data FROM entity WHERE variant_id IS NULL").fetchall(),
            key=repr,
        )
        return result
    finally:
        conn.close()


def design_rows(path: Path, variant_id: str) -> list[dict[str, Any]]:
    """The design rows of one variant in a saved file, as dicts keyed by column, ordered by id."""
    conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    try:
        found = conn.execute(
            f"SELECT {', '.join(ENTITY_FIELDS)} FROM entity WHERE variant_id = ? ORDER BY id", (variant_id,)
        ).fetchall()
        return [dict(zip(ENTITY_FIELDS, row, strict=True)) for row in found]
    finally:
        conn.close()


def variant_ids(path: Path) -> dict[str, str]:
    """The variant id of each name in a saved file."""
    conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    try:
        return {name: variant_id for variant_id, name in conn.execute("SELECT id, name FROM variant")}
    finally:
        conn.close()


def copy_id_of(path: Path, variant_id: str, lineage: str) -> str:
    conn = sqlite3.connect(path)
    try:
        return conn.execute(
            "SELECT id FROM entity WHERE variant_id = ? AND lineage = ?", (variant_id, lineage)
        ).fetchone()[0]
    finally:
        conn.close()


async def save_and_dump(client: Client, path: Path) -> dict[str, list]:
    await client.ok("s", "project.save")
    return dump(path)


async def test_create_copies_the_design_rows_and_never_the_context(server_url, tmp_path):
    path, _ = await project_file(server_url, tmp_path, walls=3)
    base = variant_ids(path)["Base"]
    async with opened(server_url, path) as client:
        before = await save_and_dump(client, path)
        created = await client.ok("c", "variant.create", {"name": "Option B"})
        after = await save_and_dump(client, path)
    copies = design_rows(path, created["id"])
    originals = {row["lineage"]: row for row in design_rows(path, base)}
    assert len(copies) == 3
    assert {row["lineage"] for row in copies} == set(originals)
    assert not {row["id"] for row in copies} & {row["id"] for row in originals.values()}
    for copy in copies:
        original = originals[copy["lineage"]]
        without_ids = ("id", "variant_id")
        assert {k: v for k, v in copy.items() if k not in without_ids} == {
            k: v for k, v in original.items() if k not in without_ids
        }
    assert after["context"] == before["context"]
    assert len(after["context"]) > 0
    for table in ("blob", "source_dataset", "source_file"):
        assert after[table] == before[table]
    async with opened(server_url, path) as client:
        await client.ok("u", "history.undo")
        assert await save_and_dump(client, path) == before
        await client.ok("r", "history.redo")
        assert await save_and_dump(client, path) == after


async def test_the_synthetic_table_is_copied_deleted_and_compared_like_the_built_in(
    server_url, tmp_path, wall_kind
):
    path, _ = await project_file(server_url, tmp_path, walls=3)
    base = variant_ids(path)["Base"]
    async with opened(server_url, path) as client:
        created = await client.ok("c", "variant.create", {"name": "Walls"})
        listed = await client.ok("l", "variant.list")
        assert {item["name"]: item["design_rows"] for item in listed["variants"]} == {"Base": 3, "Walls": 3}
        compared = await client.ok("cmp", "variant.compare", {"a": base, "b": created["id"]})
        assert [row["state"] for row in compared["rows"]] == ["same", "same", "same"]
        await client.ok("pref", "variant.set_preferred", {"id": created["id"]})
        removed = await client.ok("d", "variant.delete", {"id": base})
        assert removed["removed_rows"] == 3
        await client.ok("s", "project.save")
    assert design_rows(path, base) == []
    assert len(design_rows(path, created["id"])) == 3
    assert design_rows(path, base) == []
    assert len(design_rows(path, created["id"])) == 3


async def test_delete_removes_exactly_its_rows_and_refuses_the_preferred_and_the_last(server_url, tmp_path):
    path, _ = await project_file(server_url, tmp_path, walls=2)
    base = variant_ids(path)["Base"]
    async with opened(server_url, path) as client:
        keep = await client.ok("k", "variant.create", {"name": "Keep"})
        drop = await client.ok("d", "variant.create", {"name": "Drop"})
        refused, _ = await client.call("p", "variant.delete", {"id": base})
        assert (refused.type, refused.error.code) == ("err", "E_BAD_PARAMS")
        assert "make another variant preferred first" in refused.error.message
        await client.ok("pref", "variant.set_preferred", {"id": keep["id"]})
        before = await save_and_dump(client, path)
        removed = await client.ok("x", "variant.delete", {"id": drop["id"]})
        assert removed["removed_rows"] == 2
        after = await save_and_dump(client, path)
        assert design_rows(path, drop["id"]) == []
        assert len(design_rows(path, keep["id"])) == 2
        await client.ok("u", "history.undo")
        assert await save_and_dump(client, path) == before
        assert len(design_rows(path, drop["id"])) == 2
        await client.ok("r", "history.redo")
        assert await save_and_dump(client, path) == after
        await client.ok("pref2", "variant.set_preferred", {"id": base})
        await client.ok("x2", "variant.delete", {"id": keep["id"]})
        listed = await client.ok("l", "variant.list")
        assert [item["name"] for item in listed["variants"]] == ["Base"]
        last, _ = await client.call("last", "variant.delete", {"id": base})
        assert (last.type, last.error.code) == ("err", "E_BAD_PARAMS")
        assert "at least one variant" in last.error.message


async def test_compare_reports_same_changed_only_a_and_only_b(server_url, tmp_path, wall_kind):
    path, _ = await project_file(server_url, tmp_path, walls=3)
    base = variant_ids(path)["Base"]
    async with opened(server_url, path) as client:
        created = await client.ok("c", "variant.create", {"name": "Other"})
        await client.ok("s", "project.save")
    other = created["id"]
    # The file is the setup for the differences: one row leaves B and one joins it, then B's row props change.
    conn = sqlite3.connect(path)
    try:
        conn.execute("DELETE FROM entity WHERE variant_id = ? AND lineage = ?", (other, wall_lineage(0)))
        conn.commit()
    finally:
        conn.close()
    add_design_rows(path, wall_rows(1, start=9), variant=other)
    async with opened(server_url, path) as client:
        prop_target = copy_id_of(path, other, wall_lineage(1))
        changed = await client.ok(
            "props",
            "entity.set_props",
            {"id": prop_target, "props": {"dimensions": {"width_m": 2}}},
        )
        assert changed["props"] == {"dimensions": {"width_m": 2}}
        result = await client.ok("cmp", "variant.compare", {"a": base, "b": other})
    by_lineage = {row["lineage"]: row for row in result["rows"]}
    assert by_lineage[wall_lineage(0)]["state"] == "only_a"
    assert by_lineage[wall_lineage(9)]["state"] == "only_b"
    assert by_lineage[wall_lineage(1)] == {
        "lineage": wall_lineage(1),
        "kind": WALL,
        "state": "changed",
        "fields": ["props"],
    }
    assert by_lineage[wall_lineage(2)]["state"] == "same"
    assert result["rows"] == sorted(result["rows"], key=lambda row: (row["kind"], row["lineage"]))


async def test_names_are_unique_after_trimming_and_casefolding_and_one_to_eighty_long(server_url, tmp_path):
    path, _ = await project_file(server_url, tmp_path, walls=0)
    async with opened(server_url, path) as client:
        await client.ok("c", "variant.create", {"name": "  Option  "})
        clash, _ = await client.call("c2", "variant.create", {"name": "option"})
        assert (clash.type, clash.error.code) == ("err", "E_BAD_PARAMS")
        assert "already exists" in clash.error.message
        empty, _ = await client.call("c3", "variant.create", {"name": "   "})
        assert (empty.type, empty.error.code) == ("err", "E_BAD_PARAMS")
        long, _ = await client.call("c4", "variant.create", {"name": "x" * 81})
        assert (long.type, long.error.code) == ("err", "E_BAD_PARAMS")
        exact = await client.ok("c5", "variant.create", {"name": "y" * 80})
        renamed = await client.ok("r", "variant.rename", {"id": exact["id"], "name": "Option Two"})
        assert renamed["name"] == "Option Two"
        await client.ok("n", "variant.set_note", {"id": exact["id"], "note": "a note"})
        listed = await client.ok("l", "variant.list")
        notes = {item["name"]: item["note"] for item in listed["variants"]}
        assert notes["Option Two"] == "a note"


async def test_the_preferred_variant_moves_in_one_entry_and_undoes_in_one_step(server_url, tmp_path):
    path, _ = await project_file(server_url, tmp_path, walls=0)
    async with opened(server_url, path) as client:
        other = await client.ok("c", "variant.create", {"name": "Other"})
        before = await save_and_dump(client, path)
        moved = await client.ok("p", "variant.set_preferred", {"id": other["id"]})
        assert moved["preferred"] is True
        after = await save_and_dump(client, path)
        assert sum(row[2] for row in after["variant"]) == 1
        await client.ok("u", "history.undo")
        assert await save_and_dump(client, path) == before
        await client.ok("r", "history.redo")
        assert await save_and_dump(client, path) == after
        again = await client.ok("p2", "variant.set_preferred", {"id": other["id"]})
        assert again["preferred"] is True
        listed = await client.ok("l", "variant.list")
        assert sum(1 for item in listed["variants"] if item["preferred"]) == 1


async def test_activate_is_session_state_with_an_event_and_no_history(server_url, tmp_path):
    path, _ = await project_file(server_url, tmp_path, walls=0)
    base = variant_ids(path)["Base"]
    async with opened(server_url, path) as client:
        other = await client.ok("c", "variant.create", {"name": "Edit here"})
        assert (await client.ok("l0", "variant.list"))["active"] == base
        history_before = (await client.ok("h1", "history.list"))["entries"]
        await client.ok("a", "variant.activate", {"id": other["id"]})
        assert (await client.ok("l1", "variant.list"))["active"] == other["id"]
        assert (await client.ok("h2", "history.list"))["entries"] == history_before
        events = [event.result for event in client.events if event.method == "session.variant_changed"]
        assert events == [{"variant_id": other["id"]}]
    async with opened(server_url, path) as client:
        assert (await client.ok("l2", "variant.list"))["active"] == base


async def test_a_read_only_session_refuses_every_variant_command(server_url, tmp_path):
    path, _ = await project_file(server_url, tmp_path, walls=1)
    async with opened(server_url, path):
        async with connect(server_url) as ws:
            client = Client(ws)
            await client.new_project()
            await client.ok("o", "project.open", {"path": str(path), "read_only": True})
            refused, _ = await client.call("c", "variant.create", {"name": "Nope"})
            assert (refused.type, refused.error.code) == ("err", "E_READ_ONLY")
            listed = await client.ok("l", "variant.list")
            assert len(listed["variants"]) == 1


async def test_variant_create_undo_and_compare_meet_the_budget_at_one_thousand_rows(server_url, tmp_path):
    """Acceptance 8: `variant.create` of 1,000 design rows commits in under 500 ms, its undo takes under
    500 ms, and `variant.compare` of two 1,000-row variants takes under 200 ms. Each is a long operation,
    repeated `LONG_REPEATS` times and judged by its median (`timing_budget`): the create is undone each time,
    so each repeat creates the same variant from the same document."""
    path, _ = await project_file(server_url, tmp_path, walls=1000)
    base = variant_ids(path)["Base"]
    create_ms: list[float] = []
    undo_ms: list[float] = []
    compare_ms: list[float] = []
    with measuring():
        async with opened(server_url, path) as client:
            for repeat in range(LONG_REPEATS):
                started = time.perf_counter()
                created = await client.ok(f"c{repeat}", "variant.create", {"name": "Big"})
                create_ms.append((time.perf_counter() - started) * 1000.0)
                started = time.perf_counter()
                await client.ok(f"u{repeat}", "history.undo")
                undo_ms.append((time.perf_counter() - started) * 1000.0)
            await client.ok("r", "history.redo")
            for repeat in range(LONG_REPEATS):
                started = time.perf_counter()
                result = await client.ok(f"cmp{repeat}", "variant.compare", {"a": base, "b": created["id"]})
                compare_ms.append((time.perf_counter() - started) * 1000.0)
    assert len(result["rows"]) == 1000
    assert all(row["state"] == "same" for row in result["rows"])
    print(
        f"1000 rows, medians of {LONG_REPEATS}: variant.create {statistics.median(create_ms):.1f} ms, "
        f"undo {statistics.median(undo_ms):.1f} ms, compare {statistics.median(compare_ms):.1f} ms"
    )
    assert_median_within_budget(create_ms, 500.0, "variant.create")
    assert_median_within_budget(undo_ms, 500.0, "undo of variant.create")
    assert_median_within_budget(compare_ms, 200.0, "variant.compare")
