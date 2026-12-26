"""T-166 B1 review round: the failure paths of the command engine, its event-loop discipline, the memory of an
undo and a redo, the journal's columns, the working copy's journal mode, and the origin of a journal entry.

The fixtures and helpers are those of test_commands_undo (a saved project with a terrain source and a Kralupy
alignment) and of test_context_changes (the buildings imports and the context overrides). Pytest injects the
fixtures by parameter name, so each test that takes one is a redefinition to ruff (F811): the file allows
it."""

# ruff: noqa: F811

from __future__ import annotations

import asyncio
import json
import sqlite3
import time
from pathlib import Path

import pytest
from websockets.asyncio.client import connect

import test_context_changes as tcc
from coypu_document import coypub, history, migrations, recorder
from coypu_server import commands, handlers
from fixtures.synthetic.project_wire import LAS_BOX, Client, _kralupy, _write_las
from fixtures.synthetic.terrain import sample_irregular
from test_commands_undo import (  # noqa: F401 (fixtures and helpers)
    IMPORT_ENTRIES,
    SPEC_KEY,
    _dump,
    _memory,
    _opened,
    _state,
    edit_file,
    server,
    server_url,
)
from test_context_changes import (  # noqa: F401 (vector_readers is autouse: the buildings imports need it)
    _call,
    _import,
    _open,
    _overrides,
    _set_override,
    _tile_polygon_ids,
    vector_readers,
)


@pytest.fixture
def untracked_import(monkeypatch):
    """`import.run` as an untracked change, the way T-166 B1 recorded it: the untracked path stays for changes
    that have no inverse, so its guarantees are tested on the method that used to take it. The recorded path
    of an import has the same guarantees in test_import_undo."""

    async def not_recorded(*_args, **_kwargs) -> None:
        return None

    monkeypatch.setattr(commands, "RECORDED_METHODS", commands.RECORDED_METHODS - {"import.run"})
    monkeypatch.setattr(handlers, "_record_command", not_recorded)


async def _open_file(ws, path: Path) -> None:
    """Hello and open, as a connection that did not create the project does."""
    reply, _ = await _call(ws, "h", "session.hello", {"client": "pytest", "client_version": "0"})
    assert reply.type == "res", reply.error
    reply, _ = await _call(ws, "o", "project.open", {"path": str(path)})
    assert reply.type == "res", reply.error


def _record_of(path: Path, table: str) -> list[tuple]:
    conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    try:
        return conn.execute(f"SELECT * FROM {table}").fetchall()
    finally:
        conn.close()


# --- A1: a failed write of an untracked change
# --------------------------------------------------------------------


async def test_a_failed_untracked_write_answers_once_leaves_no_gap_and_a_save_writes_the_source(
    server_url, edit_file, tmp_path, monkeypatch, untracked_import
):
    path, ids = edit_file
    houses = tcc._three_houses(tmp_path, "fail.geojson", (8.0, 9.0, 10.0))
    async with _opened(server_url, path) as c:
        before = await c.ok("h0", "history.list")
        real = coypub.insert_rows

        def boom(conn, document, saved_at, *, working=False):
            raise sqlite3.OperationalError("database or disk is full")

        monkeypatch.setattr(coypub, "insert_rows", boom)
        reply, _ = await c.call(
            "imp",
            "import.run",
            {
                "paths": [str(houses)],
                "kind": "buildings",
                "settings": {"horizontal_crs": "EPSG:5514"},
                "name": "fail",
            },
        )
        monkeypatch.setattr(coypub, "insert_rows", real)
        assert (reply.type, reply.error.code) == ("err", "E_INTERNAL")
        assert "database or disk is full" in reply.error.message
        assert "working.coypub" not in reply.error.message
        assert "\n" not in reply.error.message
        after = await c.ok("h1", "history.list")
        assert [e["seq"] for e in after["entries"]] == [e["seq"] for e in before["entries"]]
        assert after["cursor"] == before["cursor"]
        await c.ok("c", "alignment.update", {"alignment_id": ids["alignment"], "name": "after the failure"})
        seqs = [e["seq"] for e in (await c.ok("h2", "history.list"))["entries"]]
        assert seqs == list(range(1, len(seqs) + 1)), seqs  # no gap
        target = tmp_path / "after-failure.coypub"
        await c.ok("s", "project.save", {"path": str(target)})
    saved_sources = _record_of(target, "source_dataset")
    assert len(saved_sources) == len(_record_of(path, "source_dataset")) + 1


async def test_a_persistent_write_failure_keeps_the_connection_and_the_next_write_recovers(
    server_url, edit_file, tmp_path, monkeypatch, untracked_import
):
    path, ids = edit_file
    houses = tcc._three_houses(tmp_path, "persist.geojson", (8.0, 9.0, 10.0))
    real = coypub.insert_rows

    def boom(conn, document, saved_at, *, working=False):
        raise sqlite3.OperationalError("database or disk is full")

    async with _opened(server_url, path) as c:
        c.timeout = 20
        monkeypatch.setattr(coypub, "insert_rows", boom)
        imported, _ = await c.call(
            "imp",
            "import.run",
            {
                "paths": [str(houses)],
                "kind": "buildings",
                "settings": {"horizontal_crs": "EPSG:5514"},
                "name": "persist",
            },
        )
        assert imported.type == "err" and imported.error.code == "E_INTERNAL"
        refused, _ = await c.call("cmd", "alignment.update", {"alignment_id": ids["alignment"], "name": "x"})
        assert (refused.type, refused.error.code) == ("err", "E_INTERNAL")
        assert "could not write the working copy" in refused.error.message
        pong, _ = await c.call("ping", "session.ping", {"client_time_ms": 1})
        assert pong.type == "res"  # the reader is still answering
        monkeypatch.setattr(coypub, "insert_rows", real)
        await c.ok("cmd2", "alignment.update", {"alignment_id": ids["alignment"], "name": "recovered"})
        seqs = [e["seq"] for e in (await c.ok("h", "history.list"))["entries"]]
        assert seqs == list(range(1, len(seqs) + 1)), seqs


async def test_an_untracked_write_runs_off_the_event_loop_and_a_ping_is_answered_within_100_ms(
    server_url, edit_file, tmp_path, monkeypatch, untracked_import
):
    path, ids = edit_file
    houses = tcc._three_houses(tmp_path, "slow.geojson", (8.0, 9.0, 10.0))
    real = coypub.insert_rows

    def slow(conn, document, saved_at, *, working=False):
        time.sleep(0.6)  # a slow disk: blocking the loop here would stall every connection
        return real(conn, document, saved_at, working=working)

    async with _opened(server_url, path) as c, connect(server_url) as other_ws:
        other = Client(other_ws)
        assert (await other.call("hello", "session.hello", {"client": "pytest", "client_version": "0"}))[
            0
        ].type == "res"
        monkeypatch.setattr(coypub, "insert_rows", slow)
        pending = asyncio.ensure_future(
            c.call(
                "imp",
                "import.run",
                {
                    "paths": [str(houses)],
                    "kind": "buildings",
                    "settings": {"horizontal_crs": "EPSG:5514"},
                    "name": "slow",
                },
            )
        )
        await asyncio.sleep(0.1)
        started = time.perf_counter()
        pong, _ = await asyncio.wait_for(other.call("ping", "session.ping", {"client_time_ms": 1}), 5.0)
        latency = time.perf_counter() - started
        assert pong.type == "res"
        assert not pending.done()  # the write was still running
        imported, _ = await pending
        monkeypatch.setattr(coypub, "insert_rows", real)
        assert imported.type == "res", imported.error
    assert latency < 0.1, f"a ping took {latency * 1000:.0f} ms while the untracked write ran"


# --- A2: a failed command
# ----------------------------------------------------------------------------------------


async def test_a_failed_command_leaves_no_entry_the_project_clean_and_earlier_entries_undoable(
    server_url, edit_file, monkeypatch
):
    path, ids = edit_file
    journal = history
    async with _opened(server_url, path) as c:
        await c.ok("s0", "project.save")
        memory_at_start = await _memory(c)
        await c.ok("a", "source.update", {"source_id": ids["source"], "name": "First"})
        before_list = await c.ok("h0", "history.list")
        real = journal.append
        calls = {"n": 0}

        def fail_once(conn, entry):
            calls["n"] += 1
            if calls["n"] == 1:
                raise RuntimeError("disk full (injected, once)")
            real(conn, entry)

        monkeypatch.setattr(journal, "append", fail_once)
        reply, _ = await c.call("x", "alignment.update", {"alignment_id": ids["alignment"], "name": "ZZZ"})
        monkeypatch.setattr(journal, "append", real)
        assert (reply.type, reply.error.code) == ("err", "E_INTERNAL")
        assert await c.ok("h1", "history.list") == before_list
        project = await c.ok("g1", "project.get")
        assert project["dirty"] is True  # the source rename is still unsaved
        assert all(alignment["name"] != "ZZZ" for alignment in project["alignments"])
        await c.ok("s1", "project.save")
        assert (await c.ok("g2", "project.get"))["dirty"] is False  # a failed command does not dirty it
        await c.ok("u", "history.undo")  # the earlier entry still undoes: the rename goes back
        assert await _memory(c) == memory_at_start


# --- A3: a step decodes before it commits
# -----------------------------------------------------------------------


async def test_a_decode_failure_during_undo_changes_neither_memory_nor_the_cursor(
    server_url, edit_file, monkeypatch
):
    path, ids = edit_file
    async with _opened(server_url, path) as c:
        await c.ok("a", "alignment.update", {"alignment_id": ids["alignment"], "name": "Step"})
        state = await _state(c, path)
        cursor = (await c.ok("h0", "history.list"))["cursor"]
        real = coypub.decode_entity

        def broken(*args, **kwargs):
            raise ValueError("injected decode failure")

        monkeypatch.setattr(coypub, "decode_entity", broken)
        reply, _ = await c.call("u", "history.undo")
        monkeypatch.setattr(coypub, "decode_entity", real)
        assert (reply.type, reply.error.code) == ("err", "E_INTERNAL")
        assert (await c.ok("h1", "history.list"))["cursor"] == cursor
        assert await _state(c, path) == state
        await c.ok("u2", "history.undo")  # the same undo works once the decode does
        assert (await c.ok("h2", "history.list"))["cursor"] == cursor - 1


# --- the seven mutants the review found to survive
# ---------------------------------------------------------------


async def test_the_override_row_of_a_command_is_recorded_and_saved(server_url, tmp_path, vector_readers):  # noqa: F811
    async with connect(server_url) as ws:
        await _open(ws)
        await _import(ws, "i", "buildings", tcc._three_houses(tmp_path, "a.geojson", (9.0, 9.0, 9.0)))
        ids = await _tile_polygon_ids(ws)
        await _set_override(ws, ids[0], hidden=True, note="a shed")
        target = tmp_path / "override.coypub"
        saved, _ = await _call(ws, "s", "project.save", {"path": str(target)})
        assert saved.type == "res", saved.error
    assert len(_record_of(target, "entity")) > 0
    async with connect(server_url) as ws:
        await _open_file(ws, target)
        assert ids[0] in await _overrides(ws)


async def test_undo_and_redo_of_an_override_restore_it_in_memory_and_in_the_file(
    server_url,
    tmp_path,
    vector_readers,  # noqa: F811
):
    async with connect(server_url) as ws:
        await _open(ws)
        await _import(ws, "i", "buildings", tcc._three_houses(tmp_path, "a.geojson", (9.0, 9.0, 9.0)))
        oid = (await _tile_polygon_ids(ws))[0]
        await _set_override(ws, oid, hidden=True, height_m=12.0, note="n")
        with_override = await _overrides(ws)
        assert with_override[oid]["height_m"] == pytest.approx(12.0)
        await _call(ws, "u1", "history.undo")
        assert await _overrides(ws) == {}
        await _call(ws, "r1", "history.redo")
        assert await _overrides(ws) == with_override
        await _set_override(ws, oid)  # the override is cleared
        assert await _overrides(ws) == {}
        await _call(ws, "u2", "history.undo")  # the clear is undone: the override is back in memory
        assert await _overrides(ws) == with_override
        target = tmp_path / "override-undo.coypub"
        await _call(ws, "s", "project.save", {"path": str(target)})
    async with connect(server_url) as ws:
        await _open_file(ws, target)
        assert await _overrides(ws) == with_override


async def test_undo_of_a_trainset_create_drops_it_from_memory_and_redo_brings_it_back(server_url, edit_file):
    path, _ids = edit_file
    async with _opened(server_url, path) as c:
        made = await c.ok("t", "trainset.create", {"spec_key": SPEC_KEY})
        trainset_id = made["trainset_id"]
        await c.ok("tg", "trainset.get", {"trainset_id": trainset_id})
        await c.ok("u", "history.undo")
        gone, _ = await c.call("tg2", "trainset.get", {"trainset_id": trainset_id})
        assert gone.type == "err", "undo of trainset.create left the trainset in memory"
        await c.ok("r", "history.redo")
        await c.ok("tg3", "trainset.get", {"trainset_id": trainset_id})


async def test_a_livery_paints_every_car_undo_takes_it_back_and_the_file_keeps_it(
    server_url, edit_file, tmp_path
):
    """T-310: the livery is the consist's own, so it is undone, redone and saved with it."""
    path, _ids = edit_file
    target = tmp_path / "painted.coypub"
    async with _opened(server_url, path) as c:
        made = await c.ok("t", "trainset.create", {"spec_key": SPEC_KEY})
        trainset_id = made["trainset_id"]

        async def worn() -> set[str]:
            read = await c.ok("g", "trainset.get", {"trainset_id": trainset_id})
            return {car["livery"] for car in read["cars"]}

        assert await worn() == {""}
        painted = await c.ok("l", "trainset.set_livery", {"trainset_id": trainset_id, "livery": "lined"})
        assert [car["livery"] for car in painted["cars"]] == ["lined"] * len(made["cars"])
        assert [{**car, "livery": ""} for car in painted["cars"]] == made["cars"], "only the livery changes"
        await c.ok("u", "history.undo")
        assert await worn() == {""}
        await c.ok("r", "history.redo")
        assert await worn() == {"lined"}
        for params, code in (
            ({"trainset_id": trainset_id, "livery": "tartan"}, "E_BAD_PARAMS"),
            ({"trainset_id": "nobody", "livery": "band"}, "E_NOT_FOUND"),
        ):
            refused, _ = await c.call("b", "trainset.set_livery", params)
            assert refused.type == "err" and refused.error.code == code
        assert await worn() == {"lined"}
        await c.ok("s", "project.save", {"path": str(target)})
    async with _opened(server_url, target) as c:
        read = await c.ok("g", "trainset.get", {"trainset_id": trainset_id})
        assert {car["livery"] for car in read["cars"]} == {"lined"}


async def test_undo_and_redo_of_a_source_update_restore_the_record_and_the_shown_flag_in_memory(
    server_url, edit_file
):
    path, ids = edit_file
    async with _opened(server_url, path) as c:
        before = await _memory(c)
        await c.ok("c", "source.update", {"source_id": ids["source"], "name": "Renamed", "shown": False})
        changed = await _memory(c)
        assert changed != before
        await c.ok("u", "history.undo")
        assert await _memory(c) == before
        await c.ok("r", "history.redo")
        assert await _memory(c) == changed


async def test_undo_and_redo_each_count_one_revision(server_url, edit_file):
    path, ids = edit_file
    async with _opened(server_url, path) as c:
        r0 = (await c.ok("g0", "project.get"))["revision"]
        await c.ok("c", "alignment.update", {"alignment_id": ids["alignment"], "name": "R"})
        r1 = (await c.ok("g1", "project.get"))["revision"]
        undone = await c.ok("u", "history.undo")
        r2 = (await c.ok("g2", "project.get"))["revision"]
        redone = await c.ok("r", "history.redo")
        r3 = (await c.ok("g3", "project.get"))["revision"]
        assert (r1, r2, r3) == (r0 + 1, r0 + 2, r0 + 3), (r0, r1, r2, r3)
        assert undone["revision"] == r2 and redone["revision"] == r3


async def test_an_untracked_write_after_an_undo_drops_the_redo_entries(
    server_url, edit_file, tmp_path, vector_readers
):  # noqa: F811
    path, ids = edit_file
    houses = tcc._three_houses(tmp_path, "drop.geojson", (8.0, 9.0, 10.0))
    async with _opened(server_url, path) as c:
        before = len((await c.ok("h0", "history.list"))["entries"])  # the entries the file already holds
        await c.ok("c1", "source.update", {"source_id": ids["source"], "name": "undone"})
        await c.ok("u", "history.undo")
        imported, _ = await c.call(
            "imp",
            "import.run",
            {
                "paths": [str(houses)],
                "kind": "buildings",
                "settings": {"horizontal_crs": "EPSG:5514"},
                "name": "drop",
            },
        )
        assert imported.type == "res", imported.error
        refused, _ = await c.call("r", "history.redo")
        assert (refused.type, refused.error.code) == ("err", "E_BAD_PARAMS")
        entries = (await c.ok("h", "history.list"))["entries"]
        # the undone rename is dropped: the import takes its place, and nothing follows it
        assert len(entries) == before + 1, [(e["seq"], e["label"]) for e in entries]
        assert (entries[-1]["label"], entries[-1]["applied"]) == ("Import a source", True)


# --- the whole-document guard, lifted from the review
# --------------------------------------------------------------


async def test_no_command_leaves_memory_and_working_copy_apart(
    server_url, tmp_path, monkeypatch, vector_readers
):  # noqa: F811
    """After every command, undo and redo, the working copy equals the in-memory document for EVERY row group
    (not only the declared ones): an undeclared change would show up here."""
    houses = tcc._three_houses(tmp_path, "guard.geojson", (8.0, 9.0, 10.0))
    las = _write_las(tmp_path / "t.las", sample_irregular(LAS_BOX, 8.0, seed=3))
    problems: list[tuple[str, list[str]]] = []

    def check(session, label):
        project = session.project
        document = handlers._snapshot(project)
        conn = project.working.open()
        diff = recorder.make_changes(conn, document, handlers._memory_keys(document))
        if diff:
            problems.append((label, [change.key for change in diff]))

    real_run, real_step, real_record = commands.run, handlers._history_step, commands.record_offloaded

    def run(session, project, cmd, *args, **kwargs):
        out = real_run(session, project, cmd, *args, **kwargs)
        check(session, "after " + cmd.name)
        return out

    async def step(session, project, direction):
        out = await real_step(session, project, direction)
        check(session, f"after {direction}")
        return out

    async def record(session, project, plan, offload):
        await real_record(session, project, plan, offload)
        check(session, "after " + ",".join(plan.names))

    async with connect(server_url) as ws:
        c = Client(ws)
        await c.new_project()
        terrain = await c.ok(
            "i1",
            "import.run",
            {
                "paths": [str(las)],
                "kind": "terrain",
                "settings": {"horizontal_crs": "EPSG:5514"},
                "name": "terrain",
            },
        )
        buildings = await c.ok(
            "i2",
            "import.run",
            {
                "paths": [str(houses)],
                "kind": "buildings",
                "settings": {"horizontal_crs": "EPSG:5514"},
                "name": "houses",
            },
        )
        await _kralupy(c)
        info = await c.ok("g", "project.get")
        alignment_id = info["alignments"][0]["alignment_id"]
        tile, _ = await c.call("tl", "context.tile", {"kind": "buildings", "tx": tcc.TX, "ty": tcc.TY})
        object_id = [f["id"] for f in tile.result["features"] if f["geometry"] == "polygon"][0]
        monkeypatch.setattr(commands, "run", run)
        monkeypatch.setattr(handlers, "_history_step", step)
        monkeypatch.setattr(commands, "record_offloaded", record)
        steps = [
            ("source.update", {"source_id": terrain["source_id"], "name": "T2", "shown": False}),
            ("source.update", {"source_id": terrain["source_id"], "surface_model": True}),
            ("source.update", {"source_id": buildings["source_id"], "attribution": "x", "licence": "y"}),
            ("alignment.update", {"alignment_id": alignment_id, "name": "A2", "profile_idealised": True}),
            ("trainset.create", {"spec_key": SPEC_KEY}),
            ("context.override", {"object_id": object_id, "hidden": True, "note": "n"}),
            ("context.override", {"object_id": object_id}),
            ("source.remove", {"source_id": buildings["source_id"]}),  # a removal and its undo (T-166 B2)
            ("source.remove", {"source_id": terrain["source_id"]}),
        ]
        for method, params in steps:
            reply, _ = await c.call("c", method, params)
            assert reply.type == "res", (method, reply.error)
        for k in range(len(steps)):
            await c.ok(f"u{k}", "history.undo")
        for k in range(len(steps)):
            await c.ok(f"r{k}", "history.redo")
    assert not problems, problems


# --- acceptance 3: a save, a reopen, and an undo back to the opened state
# ------------------------------------


async def test_after_a_save_and_a_reopen_undo_goes_all_the_way_back_to_the_opened_state(
    server_url, edit_file
):
    path, ids = edit_file
    async with _opened(server_url, path) as c:
        opened = await _state(c, path)
        await c.ok("a", "source.update", {"source_id": ids["source"], "name": "A", "shown": False})
        await c.ok(
            "b",
            "alignment.update",
            {"alignment_id": ids["alignment"], "name": "B", "profile_idealised": True},
        )
        await c.ok("t", "trainset.create", {"spec_key": SPEC_KEY})
        await c.ok("s", "project.save")
    async with _opened(server_url, path) as c:
        for step in range(3):
            await c.ok(f"u{step}", "history.undo")
        assert await _state(c, path) == opened
        steps = 0  # the two imports that made the file undo too (T-166 B2), then the journal is at its start
        while True:
            reply, _ = await c.call(f"i{steps}", "history.undo")
            if reply.type == "err":
                break
            steps += 1
        assert steps == IMPORT_ENTRIES, steps
        assert (await c.ok("h", "history.list"))["cursor"] == 0


# --- D: the journal's columns and origin, the working copy's journal mode
# -----------------------------------------


async def test_an_undo_and_a_redo_keep_every_entity_column_the_document_does_not_model(
    server_url, edit_file, tmp_path
):
    path, ids = edit_file
    holder = sqlite3.connect(path)
    holder.execute("UPDATE entity SET status = 'modified', props = ? WHERE kind = 'alignment'", ('{"k": 1}',))
    holder.commit()
    holder.close()
    target = tmp_path / "columns.coypub"
    async with _opened(server_url, path) as c:
        await c.ok("c", "alignment.update", {"alignment_id": ids["alignment"], "name": "Changed"})
        await c.ok("u", "history.undo")
        await c.ok("r", "history.redo")
        await c.ok("s", "project.save", {"path": str(target)})
    row = (
        sqlite3.connect(target)
        .execute("SELECT status, props FROM entity WHERE kind = 'alignment'")
        .fetchone()
    )
    assert row == ("modified", '{"k": 1}')
    rows = [row for row in _record_of(target, "history") if row[1] == "alignment.update"]
    change_set = json.loads(rows[-1][7])
    after = [image for image in change_set["entity:" + ids["alignment"]]["after"] if image[0] == "entity"][0]
    assert {"status", "props", "variant_id", "lineage", "layer"} <= set(after[1])


def test_the_listing_reads_no_change_set():
    conn = sqlite3.connect(":memory:")
    for statement in migrations.NEW_TABLES:
        if statement.startswith("CREATE TABLE history"):
            conn.execute(statement)
    conn.execute(
        "INSERT INTO history (seq, command, params, label, time, origin, variant_id, change_set, revision)"
        " VALUES (1, 'x', '{}', 'L', 't', 'mcp', NULL, 'this is not JSON', 1)"
    )
    assert history.summaries(conn) == (history.Summary(seq=1, label="L", time="t", origin="mcp"),)


async def test_a_saved_file_is_in_rollback_journal_mode_and_leaves_no_wal_companion(
    server_url, edit_file, tmp_path
):
    path, ids = edit_file
    target = tmp_path / "rollback.coypub"
    async with _opened(server_url, path) as c:
        await c.ok("a", "alignment.update", {"alignment_id": ids["alignment"], "name": "W"})
        await c.ok("s", "project.save", {"path": str(target)})
    header = target.read_bytes()[18:20]
    assert header == b"\x01\x01", header  # file format write and read versions: 1, the rollback journal
    assert not target.with_name(target.name + "-wal").exists()
    assert not target.with_name(target.name + "-shm").exists()


async def test_the_journal_origin_is_mcp_for_the_mcp_connection_and_app_otherwise(server_url, edit_file):
    pytest.importorskip("mcp")
    from coypu_mcp.link import CLIENT_NAME

    path, ids = edit_file
    async with connect(server_url) as ws:
        c = Client(ws)
        hello, _ = await c.call("h", "session.hello", {"client": CLIENT_NAME, "client_version": "0"})
        assert hello.type == "res", hello.error
        await c.ok("o", "project.open", {"path": str(path)})
        await c.ok("a", "alignment.update", {"alignment_id": ids["alignment"], "name": "via mcp"})
        mcp_origin = (await c.ok("h1", "history.list"))["entries"][-1]["origin"]
    assert mcp_origin == "mcp"
    async with _opened(server_url, path) as c:
        await c.ok("a2", "alignment.update", {"alignment_id": ids["alignment"], "name": "via app"})
        app_origin = (await c.ok("h2", "history.list"))["entries"][-1]["origin"]
    assert app_origin == "app"


def test_a_working_copy_runs_in_wal_mode_and_a_published_file_does_not(tmp_path):
    """T-166 B1, item D: the working copy is in WAL (ADR 0014 §2); a published file is in the rollback journal
    and has no `-wal` or `-shm` companion beside it."""
    from coypu_document.working_copy import WorkingCopy

    saved_at = "2026-12-01T00:00:00+00:00"
    document = coypub.ProjectDocument(
        project_id="p-wal",
        name="wal",
        created_at=saved_at,
        saved_at=None,
        crs=None,
        base_point=None,
        alignments={},
        runs={},
        trainsets={},
        stops=(),
        sources={},
    )
    working = WorkingCopy.fresh(tmp_path, document, saved_at)
    conn = working.open()
    try:
        assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    finally:
        conn.close()
    target = tmp_path / "published.coypub"
    working.publish(target, "wal", saved_at)
    assert target.read_bytes()[18:20] == b"\x01\x01"
    assert not target.with_name(target.name + "-wal").exists()
    assert not target.with_name(target.name + "-shm").exists()


async def test_every_t157_edit_undoes_back_to_the_opened_state_after_a_save_and_a_reopen(
    server_url, edit_file
):
    """T-166 B1, acceptance: each edit kind of a source, an alignment and a trainset is undone after a save
    and a reopen, and the undo of all of them leads back to the state the project was opened in."""
    path, ids = edit_file
    edits = [
        ("source.update", {"source_id": ids["source"], "name": "Renamed"}),
        ("source.update", {"source_id": ids["source"], "shown": False}),
        ("source.update", {"source_id": ids["source"], "surface_model": True}),
        ("alignment.update", {"alignment_id": ids["alignment"], "name": "Edited"}),
        ("alignment.update", {"alignment_id": ids["alignment"], "profile_idealised": True}),
        ("trainset.create", {"spec_key": SPEC_KEY}),
    ]
    async with _opened(server_url, path) as c:
        opened = await _state(c, path)
        for n, (method, params) in enumerate(edits):
            await c.ok(f"e{n}", method, params)
        await c.ok("s", "project.save")
    async with _opened(server_url, path) as c:
        for n in range(len(edits)):
            await c.ok(f"u{n}", "history.undo")
        assert await _state(c, path) == opened
        for step in range(IMPORT_ENTRIES):  # then the imports that made the file (T-166 B2)
            await c.ok(f"i{step}", "history.undo")
        refused, _ = await c.call("u-extra", "history.undo")
        assert refused.type == "err"  # nothing left to undo
