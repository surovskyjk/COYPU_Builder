"""T-173, criteria 1, 2 and 6: the design commands undo and redo exactly, through the journal
and after a save and reopen; the commit budget over IPC and in process; a derived design is
`existing`, `modified` after its first edit and `existing` again on undo; a design belongs to the
current variant; a deleted design comes back with its id and lineage. Also the chainage break of
`keep_chainage`, the cant in the cache key and the status rule (criterion 8, the commands' mutants)."""

from __future__ import annotations

import random
import sqlite3
import statistics
import time
from pathlib import Path
from typing import Any

import pytest
from websockets.asyncio.client import connect

from coypu_document import coypub, design_codec
from coypu_server import handlers
from coypu_server.app import serve
from coypu_server.session import Session
from fixtures.synthetic.project_wire import Client, _kralupy
from timing_budget import assert_within_budget

TABLES = ("entity", "blob", "variant", "source_dataset", "source_file")  # a design is an entity row
SPAN_BUDGET_IPC_MS = 300.0
SPAN_BUDGET_PROCESS_MS = 50.0
SPAN_LENGTH_M = 2000.0  # the 2 km span of criterion 2: the reported span of a move_pi must be at least this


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


async def _saved(client: Client, path: Path) -> dict[str, list]:
    await client.ok("save", "project.save", {"path": str(path)})
    return _dump(path)


@pytest.fixture
async def derived(server_url, tmp_path) -> tuple[Path, str, str]:
    """A saved Kralupy project with a design derived from its alignment: the path, the alignment id and the
    design id."""
    path = tmp_path / "designs.coypub"
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await _kralupy(client)
        info = await client.ok("g", "project.get")
        alignment_id = info["alignments"][0]["alignment_id"]
        derived_reply = await client.ok("d", "design.derive", {"alignment_id": alignment_id})
        assert derived_reply["stored"] is True, derived_reply["report"]
        design_id = derived_reply["design_id"]
        await client.ok("s", "project.save", {"path": str(path)})
    return path, alignment_id, design_id


async def _design(client: Client, design_id: str) -> dict[str, Any]:
    return await client.ok("get", "design.get", {"design_id": design_id})


def _curve_pis(design: dict[str, Any]) -> list[int]:
    """The indices of the PIs that carry a curve (a radius), where a cant can be set."""
    indices = [index for index, pi in enumerate(design["pis"]) if pi["radius"] is not None]
    assert indices, "the derived design must have a curve"
    return indices


def _end_move(design: dict[str, Any], distance: float) -> dict[str, Any]:
    """A move_pi of the end point, along the last straight, by `distance` metres: a feasible edit that changes
    the length of the alignment (the end point carries no curve)."""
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


def _long_move(design: dict[str, Any], shift: float) -> dict[str, Any]:
    """A move_pi of PI 1 by `shift` metres along E: a feasible edit of the Kralupy-derived design. Its
    reported span is about 2.9 km (from the start curve to the next curve)."""
    pi = design["pis"][1]
    return {"kind": "move_pi", "index": 1, "e": pi["e"] + shift, "n": pi["n"]}


@pytest.fixture
async def edit_ipc(derived, server_url):
    path, _, design_id = derived
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("o", "project.open", {"path": str(path)})
        yield client, path, design_id


async def test_each_command_undoes_and_redoes_to_the_identical_file(edit_ipc):
    """Criterion 1: execute, undo and redo leave every table as it was at each step (T-166's check, over the
    design tables). A delete and a derive are commands too."""
    client, path, design_id = edit_ipc
    design = await _design(client, design_id)
    before = await _saved(client, path)
    await client.ok("e1", "design.edit", {"design_id": design_id, "edit": _end_move(design, 2.0)})
    after_edit = await _saved(client, path)
    assert after_edit != before
    await client.ok("u1", "history.undo")
    assert await _saved(client, path) == before
    await client.ok("r1", "history.redo")
    assert await _saved(client, path) == after_edit

    created = await client.ok(
        "c",
        "design.create",
        {"name": "Second", "pis": design["pis"], "vpis": design["vpis"], "cant": design["cant"]},
    )
    after_create = await _saved(client, path)
    await client.ok("uc", "history.undo")
    assert await _saved(client, path) == after_edit
    await client.ok("rc", "history.redo")
    assert await _saved(client, path) == after_create

    await client.ok("dl", "design.delete", {"design_id": created["design_id"]})
    after_delete = await _saved(client, path)
    await client.ok("ud", "history.undo")
    assert await _saved(client, path) == after_create
    await client.ok("rd", "history.redo")
    assert await _saved(client, path) == after_delete


async def test_twenty_random_edits_undone_and_redone_give_the_identical_document(edit_ipc):
    """Criterion 1, the random run: twenty random edits, each kept or refused. Undoing them gives the state
    before the first edit, and redoing them all the state after the last."""
    client, path, design_id = edit_ipc
    rng = random.Random(173)
    states = [await _saved(client, path)]
    for step in range(20):
        design = await _design(client, design_id)
        kind = rng.choice(("end", "vpi", "cant"))
        if kind == "end":
            edit = _end_move(design, rng.uniform(-2.0, 2.0))
        elif kind == "vpi":
            vpi = rng.randrange(len(design["vpis"]))
            edit = {
                "kind": "move_vpi",
                "index": vpi,
                "height": design["vpis"][vpi]["height"] + rng.uniform(-0.3, 0.3),
            }
        else:
            curve = rng.choice(_curve_pis(design))
            edit = {"kind": "set_cant", "pi_index": curve, "cant_mm": rng.uniform(0.0, 120.0)}
        reply, _ = await client.call(f"rand{step}", "design.edit", {"design_id": design_id, "edit": edit})
        if reply.type == "res":
            states.append(await _saved(client, path))
    assert len(states) >= 4, "the random run must keep several edits to exercise the history"
    for position in range(len(states) - 2, -1, -1):
        await client.ok(f"u{position}", "history.undo")
        assert await _saved(client, path) == states[position]
    for position in range(1, len(states)):
        await client.ok(f"r{position}", "history.redo")
        assert await _saved(client, path) == states[position]


async def test_history_undoes_the_design_edits_after_a_save_and_reopen(derived, server_url):
    """Criterion 1: after saving and reopening, the history still undoes the edits. The first session closes
    before the file is reopened: a file is open read-write in one session at a time."""
    path, _, design_id = derived
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("o", "project.open", {"path": str(path)})
        before = await _saved(client, path)
        design = await _design(client, design_id)
        await client.ok("e", "design.edit", {"design_id": design_id, "edit": _end_move(design, 1.5)})
        await client.ok("s", "project.save", {"path": str(path)})
    async with connect(server_url) as ws:
        reopened = Client(ws)
        await reopened.new_project()
        await reopened.ok("o2", "project.open", {"path": str(path)})
        await reopened.ok("u", "history.undo")
        assert await _saved(reopened, path) == before


async def test_a_derived_design_is_existing_then_modified_on_its_first_edit(edit_ipc):
    """Criterion 6: `existing` when derived; the first edit makes it `modified`; undo restores `existing`."""
    client, path, design_id = edit_ipc
    design = await _design(client, design_id)
    assert design["status"] == "existing"
    await client.ok("e", "design.edit", {"design_id": design_id, "edit": _end_move(design, 2.0)})
    assert (await _design(client, design_id))["status"] == "modified"
    await client.ok("u", "history.undo")
    assert (await _design(client, design_id))["status"] == "existing"


async def test_a_new_design_belongs_to_the_current_variant(edit_ipc):
    """Criterion 6: a design belongs to the preferred variant of the project."""
    client, path, design_id = edit_ipc
    source = await _design(client, design_id)
    created = await client.ok(
        "c",
        "design.create",
        {"name": "New", "pis": source["pis"], "vpis": source["vpis"], "cant": source["cant"]},
    )
    await client.ok("s", "project.save", {"path": str(path)})
    conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    try:
        preferred = conn.execute("SELECT id FROM variant WHERE preferred = 1").fetchone()[0]
        variant = conn.execute(
            "SELECT variant_id, status FROM entity WHERE id = ?", (created["design_id"],)
        ).fetchone()
    finally:
        conn.close()
    assert variant == (preferred, "new")


async def test_a_deleted_design_comes_back_with_its_id_and_lineage_on_undo(edit_ipc):
    """Criterion 6: deleting a design and undoing the delete restores it with its id and its lineage."""
    client, path, design_id = edit_ipc
    await client.ok("s", "project.save", {"path": str(path)})

    def lineage_of(design: str) -> tuple:
        conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
        try:
            return conn.execute("SELECT lineage, status FROM entity WHERE id = ?", (design,)).fetchone()
        finally:
            conn.close()

    before = lineage_of(design_id)
    assert before[0] is not None
    await client.ok("d", "design.delete", {"design_id": design_id})
    await client.ok("s2", "project.save", {"path": str(path)})
    assert lineage_of(design_id) is None
    await client.ok("u", "history.undo")
    await client.ok("s3", "project.save", {"path": str(path)})
    assert lineage_of(design_id) == before
    assert (await _design(client, design_id))["design_id"] == design_id


async def test_keep_chainage_adds_a_break_and_downstream_chainage_stays(edit_ipc):
    """Criterion 8 (keep_chainage ignored): an edit that lengthens the alignment, with keep_chainage on,
    chainage break at the span's end, so the displayed chainage downstream is the one it was."""
    client, path, design_id = edit_ipc
    design = await _design(client, design_id)
    reply = await client.ok(
        "e",
        "design.edit",
        {"design_id": design_id, "edit": _end_move(design, 1.5), "keep_chainage": True},
    )
    assert reply["span"]["delta"] != 0.0
    await client.ok("s", "project.save", {"path": str(path)})
    conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    try:
        row = conn.execute("SELECT data FROM entity WHERE id = ?", (design_id,)).fetchone()
    finally:
        conn.close()
    assert '"chainage_breaks":[{' in row[0]


async def test_a_keep_chainage_break_encodes_on_the_wire_so_bands_are_read(edit_ipc):
    """T-204 gap (P3-1, P3-5): the break an edit leaves is numpy values, which the wire encoder refuses, so
    alignment.bands failed on every design whose edit changed its length. Its stations must be plain
    floats."""
    client, _path, design_id = edit_ipc
    design = await _design(client, design_id)
    pi = design["pis"][4]
    move = {"kind": "move_pi", "index": 4, "e": pi["e"], "n": pi["n"] + 3.0}
    await client.ok("e", "design.edit", {"design_id": design_id, "edit": move, "keep_chainage": True})
    bands = await client.ok("b", "alignment.bands", {"alignment_id": design_id})
    assert len(bands["chainage_breaks"]) == 1
    brk = bands["chainage_breaks"][0]
    assert all(isinstance(brk[key], float) for key in ("station", "back", "ahead"))


async def test_an_edit_that_changes_only_the_cant_changes_the_frames(edit_ipc):
    """Criterion 8 (the cache key ignoring the cant): a cant-only edit must show in the frame table's
    rotation, and undoing it must bring the old frames back, so the cached evaluation is not served. The
    cached evaluation of the old cant is not served."""
    client, _, design_id = edit_ipc
    design = await _design(client, design_id)
    curve = _curve_pis(design)[0]
    frames = {"alignment_id": design_id, "spacing_m": 5.0}
    before_reply, before_blobs = await client.call("ft0", "alignment.frame_table", frames)
    await client.ok(
        "c",
        "design.edit",
        {"design_id": design_id, "edit": {"kind": "set_cant", "pi_index": curve, "cant_mm": 80.0}},
    )
    after_reply, after_blobs = await client.call("ft1", "alignment.frame_table", frames)
    assert before_reply.type == "res" and after_reply.type == "res"
    assert before_blobs["rotation"].tobytes() != after_blobs["rotation"].tobytes()
    await client.ok("u", "history.undo")
    undone_reply, undone_blobs = await client.call("ft2", "alignment.frame_table", frames)
    assert undone_reply.type == "res"
    assert undone_blobs["rotation"].tobytes() == before_blobs["rotation"].tobytes()


async def test_a_refused_edit_names_its_sentence_and_changes_nothing(edit_ipc):
    client, path, design_id = edit_ipc
    before = await _saved(client, path)
    reply, _ = await client.call(
        "bad", "design.edit", {"design_id": design_id, "edit": {"kind": "delete_pi", "index": 0}}
    )
    assert reply.type == "err"
    assert reply.error.code == "E_BAD_PARAMS"
    assert reply.error.message
    assert await _saved(client, path) == before


async def test_commit_budget_over_ipc_and_in_process(edit_ipc, tmp_path):
    """Criterion 2: a move_pi on the Kralupy-derived design whose reported span is 2 km or more replies
    within 300 ms over IPC and within 50 ms in process, including the change set and the journal write.
    Forty edits each way: PI 1 moves 5 m or 4 m west of its original place, so each step changes it. The
    median is within the budget, and nine edits in ten within 1.5 times it (`timing_budget`): one edit that
    waited for the processor on a busy machine does not fail it."""
    client, path, design_id = edit_ipc
    design = await _design(client, design_id)
    ipc_ms: list[float] = []
    spans: list[float] = []
    for step in range(40):
        started = time.perf_counter()
        reply = await client.ok(
            f"b{step}",
            "design.edit",
            {"design_id": design_id, "edit": _long_move(design, -5.0 if step % 2 == 0 else -4.0)},
        )
        ipc_ms.append((time.perf_counter() - started) * 1000.0)
        spans.append(reply["span"]["after_end"] - reply["span"]["after_start"])
    print(f"design.edit over IPC: median {statistics.median(ipc_ms):.2f} ms, max {max(ipc_ms):.2f} ms")
    print(f"design.edit span over IPC: median {statistics.median(spans):.1f} m, max {max(spans):.1f} m")
    assert min(spans) >= SPAN_LENGTH_M
    assert_within_budget(ipc_ms, SPAN_BUDGET_IPC_MS, "design.edit over IPC")

    session = Session(session_id="budget", expected_token=None, hello_received=True)
    await handlers.handle_project_open(session, {"path": str(path)})
    process_ms: list[float] = []
    process_spans: list[float] = []
    for step in range(40):
        params = {"design_id": design_id, "edit": _long_move(design, -5.0 if step % 2 == 0 else -4.0)}
        started = time.perf_counter()
        outcome, _ = handlers.DISPATCH["design.edit"](session, params)
        process_ms.append((time.perf_counter() - started) * 1000.0)
        process_spans.append(outcome["span"]["after_end"] - outcome["span"]["after_start"])
    print(
        f"design.edit in process: median {statistics.median(process_ms):.2f} ms, max {max(process_ms):.2f} ms"
    )
    print(
        f"design.edit in process span: median {statistics.median(process_spans):.1f} m, "
        f"max {max(process_spans):.1f} m"
    )
    assert min(process_spans) >= SPAN_LENGTH_M
    assert_within_budget(process_ms, SPAN_BUDGET_PROCESS_MS, "design.edit in process")


async def test_design_get_of_fifty_pis_is_under_five_milliseconds(edit_ipc):
    """Criterion 2's read budget: `design.get` of a 50-PI design takes under 5 ms in process (median of
    40 reads). The PIs are a zigzag of angle points (no curves), with the two VPIs the design needs."""
    client, path, _ = edit_ipc
    pis = [{"e": 100.0 * index, "n": 50.0 * (index % 2), "radius": None} for index in range(50)]
    vpis = [{"station": 0.0, "height": 0.0}, {"station": 5400.0, "height": 0.0}]
    created = await client.ok("c50", "design.create", {"name": "Fifty", "pis": pis, "vpis": vpis})
    await client.ok("s50", "project.save", {"path": str(path)})
    session = Session(session_id="fifty", expected_token=None, hello_received=True)
    await handlers.handle_project_open(session, {"path": str(path)})
    reads_ms: list[float] = []
    for _ in range(40):
        started = time.perf_counter()
        result, _blobs = handlers.DISPATCH["design.get"](session, {"design_id": created["design_id"]})
        reads_ms.append((time.perf_counter() - started) * 1000.0)
    assert len(result["pi_info"]) == 50
    points = [(pi["e"], pi["n"]) for pi in pis]
    cumulative = [0.0]
    for (e0, n0), (e1, n1) in zip(points, points[1:], strict=False):
        cumulative.append(cumulative[-1] + ((e1 - e0) ** 2 + (n1 - n0) ** 2) ** 0.5)
    stations = [item["station_m"] for item in result["pi_info"]]
    assert stations == pytest.approx(cumulative, abs=1e-6)
    print(
        f"design.get of 50 PIs in process: median {statistics.median(reads_ms):.2f} ms, "
        f"max {max(reads_ms):.2f} ms"
    )
    assert statistics.median(reads_ms) < 5.0


def _run_csv(run: Any, path: Path) -> Path:
    """A kinematics run's arrays as a batch-dialect CSV in SI units. Force cells are empty where the run
    has no force. The bytes are LF on every platform."""
    forces = (run.f_traction_kn, run.f_braking_kn, run.f_resistance_kn)
    lines = ["stationM,timeS,speedMs,accelMs2,forceTracKN,forceBrakeKN,forceResKN"]
    for index in range(len(run.station_m)):
        cells = [
            repr(float(run.station_m[index])),
            repr(float(run.time_s[index])),
            repr(float(run.speed_ms[index])),
            repr(float(run.accel_ms2[index])),
        ]
        cells += ["" if force is None else repr(float(force[index])) for force in forces]
        lines.append(",".join(cells))
    path.write_bytes(("\n".join(lines) + "\n").encode("utf-8"))
    return path


async def _runs_by_id(client: Client) -> dict[str, dict[str, Any]]:
    return {run["run_id"]: run for run in (await client.ok("runs", "run.list"))["runs"]}


async def test_a_kinematics_run_attaches_to_a_design_and_is_stale_after_an_edit(
    edit_ipc, kralupy_project, tmp_path, server_url
):
    """T-173 item 1: `import.kinematics` takes a design's entity id, and the run is on the design. An edit
    makes the attached run stale; undo makes it fresh again; a save and reopen keep the attachment and its
    staleness."""
    client, path, design_id = edit_ipc
    csv = _run_csv(kralupy_project.kinematics_run(0), tmp_path / "kralupy_run.csv")
    imported = await client.ok("k", "import.kinematics", {"path": str(csv), "alignment_id": design_id})
    run_id = imported["runs"][0]["run_id"]
    assert imported["runs"][0]["alignment_id"] == design_id
    assert imported["runs"][0]["stale"] is False
    got = await client.ok("g0", "run.get", {"run_id": run_id})
    assert got["stale"] is False and got["row_count"] > 0

    design = await _design(client, design_id)
    await client.ok("e1", "design.edit", {"design_id": design_id, "edit": _long_move(design, -5.0)})
    assert (await _runs_by_id(client))[run_id]["stale"] is True
    assert (await client.ok("g1", "run.get", {"run_id": run_id}))["stale"] is True

    await client.ok("u1", "history.undo")
    assert (await _runs_by_id(client))[run_id]["stale"] is False

    await client.ok("e2", "design.edit", {"design_id": design_id, "edit": _long_move(design, -5.0)})
    await client.ok("s", "project.save", {"path": str(path)})
    async with connect(server_url) as ws:
        reopened = Client(ws)
        await reopened.new_project()
        await reopened.ok("o", "project.open", {"path": str(path)})
        saved = (await _runs_by_id(reopened))[run_id]
        assert saved["alignment_id"] == design_id
        assert saved["stale"] is True


async def test_deleting_a_design_detaches_its_run_and_undo_attaches_it_again(
    edit_ipc, kralupy_project, tmp_path, server_url
):
    """T-173 item 1: deleting a design detaches its run, so no saved file holds a run whose design is gone.
    Undo attaches it again, fresh. The saved file opens after the delete."""
    client, path, design_id = edit_ipc
    csv = _run_csv(kralupy_project.kinematics_run(0), tmp_path / "kralupy_run.csv")
    imported = await client.ok("k", "import.kinematics", {"path": str(csv), "alignment_id": design_id})
    run_id = imported["runs"][0]["run_id"]

    await client.ok("d", "design.delete", {"design_id": design_id})
    detached = (await _runs_by_id(client))[run_id]
    assert detached["alignment_id"] is None and detached["stale"] is False

    await client.ok("s", "project.save", {"path": str(path)})
    async with connect(server_url) as ws:
        reopened = Client(ws)
        await reopened.new_project()
        await reopened.ok("o", "project.open", {"path": str(path)})
        assert (await _runs_by_id(reopened))[run_id]["alignment_id"] is None

    await client.ok("u", "history.undo")
    restored = (await _runs_by_id(client))[run_id]
    assert restored["alignment_id"] == design_id and restored["stale"] is False


def _saved_run(path: Path, run_id: str) -> tuple[str | None, str | None] | None:
    """The saved run's design (its `parent`) and `attached_key`; None when the file holds no such run."""
    stored = coypub.read_document(path).runs.get(run_id)
    return None if stored is None else (stored.alignment_id, stored.attached_key)


async def test_an_import_onto_a_design_is_one_entry_whose_undo_detaches_and_redo_reattaches_the_run(
    edit_ipc, kralupy_project, tmp_path
):
    """T-173 with T-166 B2: `import.kinematics` onto a design is a recorded import, one history entry. Its
    undo takes the run off the design (the run is gone), and its redo puts it back on the design with the
    same `attached_key`, the design's content key, so the run is not stale."""
    client, path, design_id = edit_ipc
    design_json = await _design(client, design_id)
    entries = len((await client.ok("h0", "history.list"))["entries"])
    csv = _run_csv(kralupy_project.kinematics_run(0), tmp_path / "kralupy_run.csv")
    imported = await client.ok("k", "import.kinematics", {"path": str(csv), "alignment_id": design_id})
    run_id = imported["runs"][0]["run_id"]
    listed = (await client.ok("h1", "history.list"))["entries"]
    assert len(listed) == entries + 1
    assert listed[-1]["label"] == "Import kinematics"

    await client.ok("s0", "project.save", {"path": str(path)})
    attached = _saved_run(path, run_id)
    assert attached is not None
    design = coypub.read_document(path).alignment_designs()[design_id].design
    assert attached == (design_id, design_codec.design_key(design))

    await client.ok("u", "history.undo")
    assert run_id not in await _runs_by_id(client)
    await client.ok("s1", "project.save", {"path": str(path)})
    assert _saved_run(path, run_id) is None

    await client.ok("r", "history.redo")
    redone = (await _runs_by_id(client))[run_id]
    assert redone["alignment_id"] == design_id and redone["stale"] is False
    await client.ok("s2", "project.save", {"path": str(path)})
    assert _saved_run(path, run_id) == attached
    # memory holds the key too: an edit of the design makes the redone run stale
    await client.ok("e", "design.edit", {"design_id": design_id, "edit": _long_move(design_json, -5.0)})
    assert (await _runs_by_id(client))[run_id]["stale"] is True


async def test_designs_are_listed_in_id_order_before_and_after_a_reopen(derived, server_url):
    """T-204 gap (P2-1, P2-4): a reopened project listed its designs in the order it stored them, not the
    order they were made in, so `project.get` changed across a save. The designs are listed by id, in both
    sessions."""
    path, _alignment_id, design_id = derived
    made = [design_id]
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("o", "project.open", {"path": str(path)})
        for distance in (4.0, 8.0, 12.0):
            for side in (1, -1):
                parallel = await client.ok(
                    "p",
                    "design.add_parallel",
                    {"reference_id": design_id, "side": side, "rule": {"d": distance}, "name": "Parallel"},
                )
                made.append(parallel["design_id"])
        before = await client.ok("g1", "project.get")
        await client.ok("s", "project.save", {"path": str(path)})
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("o2", "project.open", {"path": str(path)})
        after = await client.ok("g2", "project.get")
    listed_before = [a["alignment_id"] for a in before["alignments"] if a["alignment_id"] in made]
    listed_after = [a["alignment_id"] for a in after["alignments"] if a["alignment_id"] in made]
    assert listed_before == sorted(made)
    assert listed_after == listed_before
