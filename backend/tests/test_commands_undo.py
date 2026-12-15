"""T-166 Part B1 (ADR 0013): every converted command undoes and redoes to the same file and the same memory.
A new change after an undo drops the redo entries, and undo and redo refuse at the ends of the journal.
A seeded random run of commands, undos and redos tracks a replay model for 500 steps, for each of three seeds.
The file is compared as the tables a save writes; the history journal and the counters are left out."""

from __future__ import annotations

import random
import sqlite3
import statistics
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import pytest
from websockets.asyncio.client import connect

from coypu_io_gis.providers import clip_to_query
from coypu_server.app import serve
from fixtures.synthetic.project_wire import LAS_BOX, Client, _kralupy, _write_las
from fixtures.synthetic.terrain import sample_irregular
from test_context_changes import (  # the buildings helpers of the context tests (T-156)
    _call,
    _import,
    _open,
    _overrides,
    _set_override,
    _three_houses,
    _tile_polygon_ids,
    vector_readers,  # noqa: F401 (autouse: the buildings import needs its readers)
)
from test_project_sources import isolated_providers  # noqa: F401 (the provider cache is private to the test)
from test_provider_overpass import _cell_box, _inset_clip, _kralupy_cell, overpass  # noqa: F401 (fixtures)
from timing_budget import assert_within_budget, measuring

TABLES = ("entity", "blob", "source_dataset", "source_object", "source_file", "file_body", "variant")
SPEC_KEY = "generic_bemu"
NAMES = ("Alpha", "Bravo", "Charlie", "Delta", "Echo")
IMPORT_ENTRIES = 2
"""The entries of the imports that made `edit_file`: its terrain source and its Kralupy alignment."""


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


@pytest.fixture
async def edit_file(server_url, tmp_path) -> tuple[Path, dict[str, str]]:
    """A saved project with a terrain source and a Kralupy alignment: what the commands edit. Returns its path
    and
    the ids the commands address."""
    las = _write_las(tmp_path / "terrain.las", sample_irregular(LAS_BOX, 8.0, seed=3))
    path = tmp_path / "edit.coypub"
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        imported = await client.ok(
            "i",
            "import.run",
            {
                "paths": [str(las)],
                "kind": "terrain",
                "settings": {"horizontal_crs": "EPSG:5514"},
                "name": "terrain",
            },
        )
        await _kralupy(client)
        info = await client.ok("g", "project.get")
        ids = {"source": imported["source_id"], "alignment": info["alignments"][0]["alignment_id"]}
        await client.ok("s", "project.save", {"path": str(path)})
    return path, ids


@asynccontextmanager
async def _opened(server_url: str, path: Path) -> AsyncIterator[Client]:
    """A session that has opened `path` for editing."""
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("o", "project.open", {"path": str(path)})
        yield client


def _dump(path: Path) -> dict[str, list]:
    """The rows of each table a save writes, sorted, as the file holds them."""
    conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    try:
        dump: dict[str, list] = {}
        for table in TABLES:
            names = ", ".join(row[1] for row in conn.execute(f"PRAGMA table_info({table})"))
            dump[table] = sorted(conn.execute(f"SELECT {names} FROM {table}").fetchall(), key=repr)
        return dump
    finally:
        conn.close()


async def _memory(client: Client) -> dict[str, Any]:
    """What the session holds in memory, as the methods that read it answer: the sources with their records
    and
    shown flags, and the context overrides. `project.get` alone does not show these (T-166 B1, item C)."""
    listed = await client.ok("ml", "source.list")
    overrides = await client.ok("mo", "context.overrides", {"source_id": None})
    return {
        "sources": sorted(listed["sources"], key=lambda item: item["id"]),
        "overrides": sorted(overrides["overrides"], key=lambda item: item["object_id"]),
    }


async def _state(client: Client, path: Path) -> tuple[dict[str, list], dict[str, Any]]:
    """What the file holds after a save and what the session holds: the two must agree after every step."""
    await client.ok("s", "project.save")
    info = await client.ok("g", "project.get")
    drop = ("revision", "saved_revision", "dirty", "path", "name", "epoch", "saved_at", "warnings")
    held = {key: value for key, value in info.items() if key not in drop}
    held["memory"] = await _memory(client)
    return _dump(path), held


def _commands(ids: dict[str, str]) -> list[tuple[str, dict[str, Any]]]:
    return [
        ("source.update", {"source_id": ids["source"], "name": "Renamed terrain"}),
        ("alignment.update", {"alignment_id": ids["alignment"], "name": "Renamed alignment"}),
        ("alignment.update", {"alignment_id": ids["alignment"], "profile_idealised": True}),
        ("trainset.create", {"spec_key": SPEC_KEY}),
    ]


def _random_command(rng: random.Random, ids: dict[str, str]) -> tuple[str, dict[str, Any]]:
    choice = rng.randrange(3)
    if choice == 0:
        return "source.update", {"source_id": ids["source"], "name": rng.choice(NAMES)}
    if choice == 1:
        return "alignment.update", {"alignment_id": ids["alignment"], "name": rng.choice(NAMES)}
    return "trainset.create", {"spec_key": SPEC_KEY, "units": rng.randrange(1, 3), "name": rng.choice(NAMES)}


# --- each command: execute, undo, redo
# -----------------------------------------------------------------------


@pytest.mark.parametrize("index", range(4))
async def test_a_command_undoes_and_redoes_to_the_same_file_and_the_same_memory(server_url, edit_file, index):
    path, ids = edit_file
    method, params = _commands(ids)[index]
    async with _opened(server_url, path) as client:
        before = await _state(client, path)
        await client.ok("c", method, params)
        changed = await _state(client, path)
        assert changed != before, f"{method} changed nothing"
        await client.ok("u", "history.undo")
        assert await _state(client, path) == before
        await client.ok("r", "history.redo")
        assert await _state(client, path) == changed


async def test_a_new_change_after_an_undo_drops_the_redo_entries(server_url, edit_file):
    path, ids = edit_file
    async with _opened(server_url, path) as client:
        await client.ok("c1", "source.update", {"source_id": ids["source"], "name": "one"})
        await client.ok("u", "history.undo")
        await client.ok("c2", "source.update", {"source_id": ids["source"], "name": "two"})
        refused, _ = await client.call("r", "history.redo")
        assert (refused.type, refused.error.code) == ("err", "E_BAD_PARAMS")
        listed = await client.ok("h", "history.list")
        # the two entries of the import come first, then the one change that is kept
        assert [entry["seq"] for entry in listed["entries"]] == [1, 2, 3]
        assert listed["cursor"] == 3


async def test_undo_at_the_start_and_redo_at_the_end_are_refused(server_url, edit_file):
    path, ids = edit_file
    async with _opened(server_url, path) as client:
        for step in range(IMPORT_ENTRIES):  # the imports that made the file are commands too (T-166 B2)
            await client.ok(f"u{step}", "history.undo")
        nothing, _ = await client.call("u", "history.undo")
        assert (nothing.type, nothing.error.code) == ("err", "E_BAD_PARAMS")
        assert (await client.ok("h", "history.list"))["cursor"] == 0
        for step in range(IMPORT_ENTRIES):
            await client.ok(f"r{step}", "history.redo")
        await client.ok("c", "source.update", {"source_id": ids["source"], "name": "one"})
        nothing, _ = await client.call("r", "history.redo")
        assert (nothing.type, nothing.error.code) == ("err", "E_BAD_PARAMS")


async def test_history_list_shows_each_entry_with_its_label_and_applied_state(server_url, edit_file):
    path, ids = edit_file
    async with _opened(server_url, path) as client:
        await client.ok("c1", "source.update", {"source_id": ids["source"], "name": "one"})
        await client.ok("c2", "alignment.update", {"alignment_id": ids["alignment"], "name": "two"})
        await client.ok("u", "history.undo")
        listed = await client.ok("h", "history.list")
        assert listed["cursor"] == 3
        assert [entry["applied"] for entry in listed["entries"]] == [True, True, True, False]
        assert all(entry["label"] for entry in listed["entries"])


# --- a seeded random sequence against a replay model
# ----------------------------------------------------------


# seed 1 runs by default; the others take minutes each and run with -m slow (T-200)
@pytest.mark.parametrize(
    "seed", [1, pytest.param(2, marks=pytest.mark.slow), pytest.param(3, marks=pytest.mark.slow)]
)
async def test_500_random_commands_undos_and_redos_track_a_replay_model(server_url, edit_file, seed):
    path, ids = edit_file
    rng = random.Random(seed)
    async with _opened(server_url, path) as client:
        states = [await _state(client, path)]
        cursor = 0
        for step in range(500):
            roll = rng.random()
            if roll < 0.5:
                method, params = _random_command(rng, ids)
                reply, _ = await client.call(f"c{step}", method, params)
                assert reply.type == "res", f"step {step}: {reply.error}"
                now = await _state(client, path)
                if now != states[cursor]:  # a command that changes nothing leaves no entry
                    del states[cursor + 1 :]
                    states.append(now)
                    cursor += 1
            elif roll < 0.75:
                if cursor == 0:  # the opened state: an undo now would undo the imports the commands address
                    continue
                reply, _ = await client.call(f"u{step}", "history.undo")
                if cursor == 0:
                    assert reply.type == "err", f"step {step}: undo at the start"
                else:
                    assert reply.type == "res", f"step {step}: {reply.error}"
                    cursor -= 1
            else:
                reply, _ = await client.call(f"r{step}", "history.redo")
                if cursor == len(states) - 1:
                    assert reply.type == "err", f"step {step}: redo at the end"
                else:
                    assert reply.type == "res", f"step {step}: {reply.error}"
                    cursor += 1
            assert await _state(client, path) == states[cursor], f"step {step} (seed {seed})"


# --- timings: a commit and an undo or redo take under 50 ms at the median ----------------------------------


async def test_a_commit_and_an_undo_or_redo_take_under_50_ms_at_the_median(server_url, edit_file):
    path, ids = edit_file
    commits, steps = [], []
    with measuring():
        async with _opened(server_url, path) as client:
            for index in range(25):
                started = time.perf_counter()
                await client.ok(
                    f"c{index}", "source.update", {"source_id": ids["source"], "name": f"name {index}"}
                )
                commits.append((time.perf_counter() - started) * 1000.0)
            for index in range(25):
                started = time.perf_counter()
                await client.ok(f"u{index}", "history.undo")
                steps.append((time.perf_counter() - started) * 1000.0)
            for index in range(25):
                started = time.perf_counter()
                await client.ok(f"r{index}", "history.redo")
                steps.append((time.perf_counter() - started) * 1000.0)
    assert_within_budget(commits, 50.0, "commit")
    assert_within_budget(steps, 50.0, "undo or redo")


# --- the T-156 guarantees through undo: GUIDs, overrides and the change report (item 4) ---------------------


async def test_overrides_guids_and_the_change_report_survive_undo_and_redo_of_an_unrelated_command(
    server_url,
    tmp_path,
    vector_readers,  # noqa: F811 (the vector readers the buildings import needs)
):
    async with connect(server_url) as ws:
        await _open(ws)
        first = await _import(ws, "i", "buildings", _three_houses(tmp_path, "a.geojson", (9.0, 9.0, 9.0)))
        source_id = first["source_id"]
        learned = await _import(
            ws, "r0", "buildings", _three_houses(tmp_path, "b.geojson", (10.0, 10.0, 10.0)), source_id
        )
        report = learned["changes"]
        assert report["changed_count"] == 3
        ids = await _tile_polygon_ids(ws)
        assert len(ids) == 3
        await _set_override(ws, ids[0], hidden=True, note="a shed")
        await _set_override(ws, ids[1], height_m=15.0)
        overrides = await _overrides(ws)
        assert set(overrides) == {ids[0], ids[1]}

        rename, _ = await _call(ws, "rn", "source.update", {"source_id": source_id, "name": "Renamed houses"})
        assert rename.type == "res", rename.error
        for step in ("u1", "r1"):  # the rename undone, then redone: nothing else moves
            method = "history.undo" if step == "u1" else "history.redo"
            stepped, _ = await _call(ws, step, method)
            assert stepped.type == "res", stepped.error
            assert await _overrides(ws) == overrides
            assert set(await _tile_polygon_ids(ws)) == set(ids[1:])  # ids[0] is hidden; the GUIDs are kept
            kept, _ = await _call(ws, f"c{step}", "source.changes", {"source_id": source_id})
            assert kept.result["changes"] == report


async def test_undo_of_an_override_restores_the_override_before_it(server_url, tmp_path, vector_readers):  # noqa: F811
    async with connect(server_url) as ws:
        await _open(ws)
        imported = await _import(ws, "i", "buildings", _three_houses(tmp_path, "a.geojson", (9.0, 9.0, 9.0)))
        ids = await _tile_polygon_ids(ws)
        await _set_override(ws, ids[1], height_m=15.0)  # seq 2
        await _set_override(ws, ids[1], height_m=20.0)  # seq 3
        assert (await _overrides(ws, imported["source_id"]))[ids[1]]["height_m"] == pytest.approx(20.0)
        await _call(ws, "u1", "history.undo")
        assert (await _overrides(ws, imported["source_id"]))[ids[1]]["height_m"] == pytest.approx(15.0)
        await _call(ws, "u2", "history.undo")
        assert ids[1] not in await _overrides(ws, imported["source_id"])
        await _call(ws, "r1", "history.redo")
        await _call(ws, "r2", "history.redo")
        assert (await _overrides(ws, imported["source_id"]))[ids[1]]["height_m"] == pytest.approx(20.0)


# --- item 7: a T-157 edit on Kralupy with two context sources, at the median of 25 runs ---------------------


@pytest.fixture
async def kralupy_with_snapshot_file(server_url, tmp_path, overpass, isolated_providers) -> tuple[Path, dict]:  # noqa: F811
    """A saved project holding the Kralupy alignment, a terrain source and an OSM snapshot (an Overpass import
    of the Kralupy cell, served from the loopback fake). Returns its path and the ids the edits address."""
    base, _script, _sleeps = overpass
    las = _write_las(tmp_path / "terrain.las", sample_irregular(LAS_BOX, 8.0, seed=3))
    path = tmp_path / "snapshot_edit.coypub"
    clip = _inset_clip(_cell_box(*_kralupy_cell()))
    osm = {
        "provider": "osm-overpass",
        "query": {"clip": clip_to_query(clip), "endpoint": base},
        "kind": "buildings",
        "settings": {"horizontal_crs": "EPSG:5514"},
    }
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        terrain = await client.ok(
            "t",
            "import.run",
            {
                "paths": [str(las)],
                "kind": "terrain",
                "settings": {"horizontal_crs": "EPSG:5514"},
                "name": "terrain",
            },
        )
        await _kralupy(client)
        snapshot = await client.ok("o", "import.run", osm)
        info = await client.ok("g", "project.get")
        ids = {
            "source": terrain["source_id"],
            "snapshot": snapshot["source_id"],
            "alignment": info["alignments"][0]["alignment_id"],
        }
        await client.ok("s", "project.save", {"path": str(path)})
    return path, ids


async def test_a_t157_edit_with_kralupy_and_two_context_sources_is_under_50_ms_at_the_median(
    server_url, kralupy_with_snapshot_file
):
    path, ids = kralupy_with_snapshot_file
    commits, undos, redos = [], [], []
    async with _opened(server_url, path) as client:
        for index in range(25):
            started = time.perf_counter()
            params = {"source_id": ids["source"], "name": f"name {index}"}
            await client.ok(f"c{index}", "source.update", params)
            commits.append(time.perf_counter() - started)
        for index in range(25):
            started = time.perf_counter()
            await client.ok(f"u{index}", "history.undo")
            undos.append(time.perf_counter() - started)
        for index in range(25):
            started = time.perf_counter()
            await client.ok(f"r{index}", "history.redo")
            redos.append(time.perf_counter() - started)
    print(
        "item 7 (Kralupy + OSM snapshot + terrain, median of 25): "
        f"commit {statistics.median(commits) * 1000:.1f} ms, "
        f"undo {statistics.median(undos) * 1000:.1f} ms, "
        f"redo {statistics.median(redos) * 1000:.1f} ms"
    )
    assert statistics.median(commits) < 0.05
    assert statistics.median(undos) < 0.05
    assert statistics.median(redos) < 0.05
