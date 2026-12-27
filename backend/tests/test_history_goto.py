"""T-182: `history.goto` and the paging of `history.list`.

- A jump of 50 entries on the Kralupy project with design edits gives the same file, the same tables and the
  same `project.get` as 50 single undos, and a jump forward the same as 50 redos; each jump is one
  `document.changed` and one revision.
- A jump across an untracked entry is refused with `E_HISTORY_BLOCKED`, naming the entry, and nothing moves.
- A failure injected at the 25th step leaves the document, the counters and the cursor as they were: the steps
  are one transaction.
- The budgets: a jump of 50 entries under 1 s; `history.list` of a 10,000-entry journal under 50 ms.
"""

from __future__ import annotations

import shutil
import sqlite3
import statistics
import time
from pathlib import Path
from typing import Any

import pytest
from websockets.asyncio.client import connect

from coypu_document import history
from coypu_protocol.messages import HISTORY_PAGE_DEFAULT, HISTORY_PAGE_MAX
from coypu_server import handlers, steps
from coypu_server.app import serve
from fixtures.synthetic.project_wire import Client, _kralupy

JUMP = 50
EDITS = JUMP + 4  # the journal holds a few entries on each side of the jump
GOTO_BUDGET_S = 1.0
LIST_BUDGET_MS = 50.0
LONG_JOURNAL = 10_000
VOLATILE_PROJECT_COLUMNS = ("revision", "saved_at")
"""The project row's columns a jump and single steps set differently: a jump raises the revision by one, the
steps by one each; and a save stamps its time."""

_built: dict[str, Any] = {}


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


def _end_move(design: dict[str, Any], distance: float) -> dict[str, Any]:
    """A move of the end PI along the last straight by `distance` metres: a feasible edit of a derived
    design."""
    pis = design["pis"]
    end, previous = pis[-1], pis[-2]
    dx, dy = end["e"] - previous["e"], end["n"] - previous["n"]
    length = (dx * dx + dy * dy) ** 0.5
    return {
        "kind": "move_pi",
        "index": len(pis) - 1,
        "e": end["e"] + distance * dx / length,
        "n": end["n"] + distance * dy / length,
    }


def _edit(design: dict[str, Any], index: int) -> dict[str, Any]:
    """The `index`th edit of the journal: a VPI's height, a curve's cant or the end point, in turn."""
    if index % 3 == 0:
        vpi = 1 + index % (len(design["vpis"]) - 2)
        return {"kind": "move_vpi", "index": vpi, "height": design["vpis"][vpi]["height"] + 0.05}
    if index % 3 == 1:
        curves = [position for position, pi in enumerate(design["pis"]) if pi["radius"] is not None]
        return {
            "kind": "set_cant",
            "pi_index": curves[index % len(curves)],
            "cant_mm": float(20 + index % 80),
        }
    return _end_move(design, 0.25 if index % 2 else -0.25)


async def _build_journal(server_url: str, path: Path) -> str:
    """A saved Kralupy project with a derived design and `EDITS` design edits after it; returns the design
    id."""
    async with connect(server_url) as ws:
        client = Client(ws)
        client.timeout = 120
        await client.new_project()
        await _kralupy(client)
        alignment_id = (await client.ok("g", "project.get"))["alignments"][0]["alignment_id"]
        derived = await client.ok("d", "design.derive", {"alignment_id": alignment_id})
        assert derived["stored"] is True, derived["report"]
        design_id = derived["design_id"]
        made = 0
        for index in range(EDITS * 3):
            if made == EDITS:
                break
            design = await client.ok("get", "design.get", {"design_id": design_id})
            reply, _ = await client.call(
                f"e{index}", "design.edit", {"design_id": design_id, "edit": _edit(design, index)}
            )
            made += reply.type == "res"
        assert made == EDITS
        await client.ok("s", "project.save", {"path": str(path)})
    return design_id


@pytest.fixture
async def journal(server_url, tmp_path_factory, tmp_path) -> tuple[Path, str]:
    """A copy of the journal file (built once per run) and its design id."""
    if "path" not in _built:
        source = tmp_path_factory.mktemp("goto_journal") / "journal.coypub"
        _built["design"] = await _build_journal(server_url, source)
        _built["path"] = source
    path = tmp_path / "journal.coypub"
    shutil.copyfile(_built["path"], path)
    return path, _built["design"]


async def _open(server_url: str, ws, path: Path) -> Client:
    client = Client(ws)
    client.timeout = 120
    await client.new_project()
    await client.ok("o", "project.open", {"path": str(path)})
    return client


def _tables(path: Path) -> dict[str, list]:
    """Every table of a saved file, row by row and sorted, with the project row's volatile columns left
    out."""
    conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    try:
        names = [
            row[0]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name")
        ]
        dump: dict[str, list] = {}
        for table in names:
            columns = [row[1] for row in conn.execute(f'PRAGMA table_info("{table}")')]
            if table == "project":
                columns = [column for column in columns if column not in VOLATILE_PROJECT_COLUMNS]
            listed = ", ".join(f'"{column}"' for column in columns)
            dump[table] = sorted(conn.execute(f'SELECT {listed} FROM "{table}"').fetchall(), key=repr)
        return dump
    finally:
        conn.close()


def _without_revision(info: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in info.items() if key not in ("revision", "saved_revision", "dirty")}


async def _state(client: Client, path: Path, design_id: str) -> dict[str, Any]:
    """What a jump must leave as single steps would: the saved tables, `project.get` without the revision, the
    design as served, the journal's listing and its cursor."""
    await client.ok("save", "project.save", {"path": str(path)})
    listing = await client.ok("hl", "history.list")
    return {
        "tables": _tables(path),
        "project": _without_revision(await client.ok("pg", "project.get")),
        "design": await client.ok("dg", "design.get", {"design_id": design_id}),
        "entries": listing["entries"],
        "cursor": listing["cursor"],
    }


def _strip_design_revision(state: dict[str, Any]) -> dict[str, Any]:
    design = {key: value for key, value in state["design"].items() if key != "revision"}
    return {**state, "design": design}


async def _changed_events(client: Client, method: str, params: dict[str, Any]) -> tuple[dict[str, Any], list]:
    """The reply of one call and the `document.changed` events it caused: a read after it flushes them."""
    client.events.clear()
    reply = await client.ok("call", method, params)
    await client.ok("flush", "project.get")
    return reply, [event for event in client.events if event.method == "document.changed"]


async def test_a_jump_of_fifty_equals_fifty_undos_and_fifty_redos_with_one_event_each(
    server_url, journal, tmp_path
):
    path, design_id = journal
    async with connect(server_url) as ws:
        client = await _open(server_url, ws, path)
        top = (await client.ok("h", "history.list"))["cursor"]
        assert top >= JUMP + 1
        start = _strip_design_revision(await _state(client, tmp_path / "snapshot.coypub", design_id))
        revision = (await client.ok("r0", "project.get"))["revision"]

        reply, events = await _changed_events(client, "history.goto", {"seq": top - JUMP})
        assert reply == {"revision": revision + 1, "cursor": top - JUMP}
        assert len(events) == 1
        assert events[0].result["revision"] == revision + 1
        assert design_id in events[0].result["changed"]
        jumped_back = _strip_design_revision(await _state(client, tmp_path / "snapshot.coypub", design_id))

        reply, events = await _changed_events(client, "history.goto", {"seq": top})
        assert reply == {"revision": revision + 2, "cursor": top}
        assert len(events) == 1
        jumped_forward = _strip_design_revision(await _state(client, tmp_path / "snapshot.coypub", design_id))
        assert jumped_forward == start

        for index in range(JUMP):
            await client.ok(f"u{index}", "history.undo")
        undone = _strip_design_revision(await _state(client, tmp_path / "snapshot.coypub", design_id))
        assert undone == jumped_back
        assert undone != start
        for index in range(JUMP):
            await client.ok(f"r{index}", "history.redo")
        assert _strip_design_revision(await _state(client, tmp_path / "snapshot.coypub", design_id)) == start


async def test_a_jump_to_the_start_and_a_jump_to_the_cursor(server_url, journal, tmp_path):
    """seq 0 is before every entry; a jump to the cursor moves nothing and sends no `document.changed`."""
    path, design_id = journal
    async with connect(server_url) as ws:
        client = await _open(server_url, ws, path)
        top = (await client.ok("h", "history.list"))["cursor"]
        revision = (await client.ok("r0", "project.get"))["revision"]
        reply, events = await _changed_events(client, "history.goto", {"seq": top})
        assert reply == {"revision": revision, "cursor": top}
        assert events == []
        assert (await client.ok("r1", "project.get"))["revision"] == revision

        reply, events = await _changed_events(client, "history.goto", {"seq": 0})
        assert reply == {"revision": revision + 1, "cursor": 0}
        assert len(events) == 1
        listing = await client.ok("h2", "history.list")
        assert listing["cursor"] == 0
        assert not any(entry["applied"] for entry in listing["entries"])
        for bad in (-1, top + 1):
            refused, _ = await client.call("bad", "history.goto", {"seq": bad})
            assert (refused.type, refused.error.code) == ("err", "E_BAD_PARAMS")


def _make_untracked(path: Path, seq: int) -> str:
    """Marks the entry `seq` of a saved file as untracked, the way T-166 B1 journalled an import; returns its
    label."""
    conn = sqlite3.connect(path)
    try:
        conn.execute(
            "UPDATE history SET change_set = ?, label = ? WHERE seq = ?",
            (history.untracked_change_set("import.landxml"), "Import LandXML", seq),
        )
        conn.commit()
        return conn.execute("SELECT label FROM history WHERE seq = ?", (seq,)).fetchone()[0]
    finally:
        conn.close()


async def test_a_jump_across_an_untracked_entry_is_refused_and_changes_nothing(server_url, journal, tmp_path):
    path, design_id = journal
    conn = sqlite3.connect(path)
    top = conn.execute("SELECT history_cursor FROM project").fetchone()[0]
    conn.close()
    blocking = top - JUMP // 2
    label = _make_untracked(path, blocking)
    async with connect(server_url) as ws:
        client = await _open(server_url, ws, path)
        before = await _state(client, tmp_path / "snapshot.coypub", design_id)
        revision = (await client.ok("r0", "project.get"))["revision"]
        client.events.clear()
        refused, _ = await client.call("g", "history.goto", {"seq": top - JUMP})
        assert refused.type == "err"
        assert refused.error.code == "E_HISTORY_BLOCKED"
        assert refused.error.key == handlers.HISTORY_BLOCKED_KEY
        assert refused.error.args == {"label": label, "seq": blocking, "keyed": "step.import.landxml"}
        assert label in refused.error.message
        await client.ok("flush", "project.get")
        assert [event for event in client.events if event.method == "document.changed"] == []
        assert (await client.ok("r1", "project.get"))["revision"] == revision
        assert await _state(client, tmp_path / "snapshot.coypub", design_id) == before

        # the entries after the untracked one are still reachable, and the listing marks it
        reply = await client.ok("near", "history.goto", {"seq": blocking})
        assert reply["cursor"] == blocking
        listing = await client.ok("h", "history.list")
        flags = {entry["seq"]: entry["tracked"] for entry in listing["entries"]}
        assert flags[blocking] is False
        assert all(tracked for seq, tracked in flags.items() if seq != blocking)
        # and a jump forward across it is refused too
        await client.ok("back", "history.goto", {"seq": blocking})
        refused, _ = await client.call("g2", "history.goto", {"seq": blocking - 1})
        assert refused.error.code == "E_HISTORY_BLOCKED"


async def test_a_failure_at_the_25th_step_leaves_everything_as_it_was(
    server_url, journal, tmp_path, monkeypatch
):
    path, design_id = journal
    async with connect(server_url) as ws:
        client = await _open(server_url, ws, path)
        top = (await client.ok("h", "history.list"))["cursor"]
        before = await _state(client, tmp_path / "snapshot.coypub", design_id)
        info_before = await client.ok("p0", "project.get")
        calls = {"steps": 0}
        apply_side = steps._apply_side

        def failing(conn, changes, side):
            calls["steps"] += 1
            if calls["steps"] == 25:
                raise RuntimeError("injected failure at the 25th step")
            apply_side(conn, changes, side)

        monkeypatch.setattr(steps, "_apply_side", failing)
        client.events.clear()
        refused, _ = await client.call("g", "history.goto", {"seq": top - JUMP})
        assert (refused.type, refused.error.code) == ("err", "E_INTERNAL")
        assert calls["steps"] == 25
        monkeypatch.setattr(steps, "_apply_side", apply_side)
        await client.ok("flush", "project.get")
        assert [event for event in client.events if event.method == "document.changed"] == []
        info_after = await client.ok("p1", "project.get")
        assert (info_after["revision"], info_after["dirty"]) == (
            info_before["revision"],
            info_before["dirty"],
        )
        assert await _state(client, tmp_path / "snapshot.coypub", design_id) == before
        # the journal still works: the same jump now succeeds
        assert (await client.ok("g2", "history.goto", {"seq": top - JUMP}))["cursor"] == top - JUMP


async def test_a_jump_of_fifty_entries_is_under_one_second(server_url, journal):
    path, _ = journal
    async with connect(server_url) as ws:
        client = await _open(server_url, ws, path)
        top = (await client.ok("h", "history.list"))["cursor"]
        times = []
        for round_index in range(3):
            started = time.perf_counter()
            await client.ok(f"b{round_index}", "history.goto", {"seq": top - JUMP})
            times.append(time.perf_counter() - started)
            await client.ok(f"f{round_index}", "history.goto", {"seq": top})
        print(f"\nhistory.goto of {JUMP} entries: {', '.join(f'{t * 1000:.0f} ms' for t in times)}")
        assert statistics.median(times) < GOTO_BUDGET_S


async def _long_journal(server_url: str, path: Path) -> None:
    """A saved empty project whose journal holds `LONG_JOURNAL` tracked entries with empty change sets, every
    hundredth of them untracked, and its cursor at the last one."""
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("s", "project.save", {"path": str(path)})
    rows = [
        (
            seq,
            "variant.rename",
            "{}",
            f"Entry {seq}",
            "2026-12-10T00:00:00+00:00",
            "app",
            None,
            history.untracked_change_set("import.landxml") if seq % 100 == 0 else "{}",
            seq,
        )
        for seq in range(1, LONG_JOURNAL + 1)
    ]
    conn = sqlite3.connect(path)
    try:
        conn.executemany("INSERT INTO history VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)
        conn.execute("UPDATE project SET revision = ?, history_cursor = ?", (LONG_JOURNAL, LONG_JOURNAL))
        conn.commit()
    finally:
        conn.close()


async def test_history_list_pages_a_long_journal_within_the_budget(server_url, tmp_path):
    path = tmp_path / "long.coypub"
    await _long_journal(server_url, path)
    async with connect(server_url) as ws:
        client = await _open(server_url, ws, path)
        times = []
        for index in range(7):
            started = time.perf_counter()
            listing = await client.ok(f"l{index}", "history.list")
            times.append((time.perf_counter() - started) * 1000.0)
        print(f"\nhistory.list of a {LONG_JOURNAL}-entry journal: median {statistics.median(times):.1f} ms")
        assert statistics.median(times) < LIST_BUDGET_MS
        seqs = [entry["seq"] for entry in listing["entries"]]
        assert seqs == list(range(LONG_JOURNAL - HISTORY_PAGE_DEFAULT + 1, LONG_JOURNAL + 1))
        assert (listing["total"], listing["cursor"]) == (LONG_JOURNAL, LONG_JOURNAL)
        assert all(entry["applied"] for entry in listing["entries"])
        assert [entry["seq"] for entry in listing["entries"] if not entry["tracked"]] == [
            seq for seq in seqs if seq % 100 == 0
        ]

        earlier = await client.ok("p2", "history.list", {"before_seq": seqs[0], "limit": 50})
        assert [entry["seq"] for entry in earlier["entries"]] == list(range(seqs[0] - 50, seqs[0]))
        capped = await client.ok("p3", "history.list", {"limit": 5000})
        assert len(capped["entries"]) == HISTORY_PAGE_MAX
        first = await client.ok("p4", "history.list", {"before_seq": 3})
        assert [entry["seq"] for entry in first["entries"]] == [1, 2]
        assert (await client.ok("p5", "history.list", {"before_seq": 1}))["entries"] == []
        for bad in ({"limit": 0}, {"before_seq": -1}):
            refused, _ = await client.call("bad", "history.list", bad)
            assert (refused.type, refused.error.code) == ("err", "E_BAD_PARAMS")


async def test_compare_names_each_objects_id_and_entity_get_reads_its_columns(server_url, journal):
    """The Compare dialog activates the variant that holds an object and selects it by id; the Inspector reads
    the object's status, stage and props (T-182's additions to T-167's read side)."""
    path, design_id = journal
    async with connect(server_url) as ws:
        client = await _open(server_url, ws, path)
        base = (await client.ok("vl", "variant.list"))["active"]
        other = (await client.ok("vc", "variant.create", {"name": "Variant B"}))["id"]
        compared = await client.ok("cmp", "variant.compare", {"a": base, "b": other})
        (row,) = compared["rows"]
        (found,) = compared["objects"]
        assert found["lineage"] == row["lineage"]
        assert found["a_id"] == design_id
        assert found["b_id"] not in (None, design_id)
        design = await client.ok("dg", "design.get", {"design_id": design_id})
        assert found["name"] == design["name"]
        counted = {state: compared[state] for state in ("added", "removed", "changed", "same")}
        assert counted == {"added": 0, "removed": 0, "changed": 0, "same": 1}

        got = await client.ok("eg", "entity.get", {"id": design_id})
        assert (got["id"], got["kind"], got["variant_id"]) == (design_id, "alignment_design", base)
        assert got["status"] == design["status"]
        assert (got["stage_id"], got["props"]) == (None, {})
        await client.ok("sp", "entity.set_props", {"id": design_id, "props": {"material": {"name": "steel"}}})
        assert (await client.ok("eg2", "entity.get", {"id": design_id}))["props"] == {
            "material": {"name": "steel"}
        }

        alignment_id = (await client.ok("pg", "project.get"))["alignments"][0]["alignment_id"]
        refused, _ = await client.call("ctx", "entity.get", {"id": alignment_id})
        assert (refused.type, refused.error.code) == ("err", "E_BAD_PARAMS")
        refused, _ = await client.call("unknown", "entity.get", {"id": "nothing"})
        assert (refused.type, refused.error.code) == ("err", "E_NOT_FOUND")
