"""T-173, criterion 3 and the preview rules of ADR 0015 §8: a preview writes nothing (not the document,
not the revision, not the design); its ghost and readouts come back with the reply; a refused edit
answers with its issue and no ghost. Fifty previews sent back to back, without waiting, evaluate at
most two; the others answer `superseded`. The backend time of a preview is measured in process
(median of 100) and over IPC."""

from __future__ import annotations

import sqlite3
import statistics
import time
from pathlib import Path
from typing import Any

import pytest
from websockets.asyncio.client import connect

from coypu_protocol import PROTOCOL_VERSION
from coypu_protocol.codec import encode_frame
from coypu_protocol.messages import Envelope
from coypu_server import handlers
from coypu_server.app import serve
from coypu_server.session import Session
from fixtures.synthetic.project_wire import Client, _kralupy

TABLES = ("entity", "blob", "variant", "source_dataset", "source_file")  # a design is an entity row
PREVIEW_BUDGET_MS = 16.0
BURST = 50
SAMPLES = 100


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


def _end_move(design: dict[str, Any], distance: float) -> dict[str, Any]:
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
    """A move_pi of PI 1 by `shift` metres along E: the 2 km span of criterion 3. Its reported span is about
    2.9 km for shifts between 4 m and 5 m west."""
    pi = design["pis"][1]
    return {"kind": "move_pi", "index": 1, "e": pi["e"] + shift, "n": pi["n"]}


@pytest.fixture
async def derived(server_url, tmp_path) -> tuple[Path, str]:
    path = tmp_path / "preview.coypub"
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await _kralupy(client)
        info = await client.ok("g", "project.get")
        reply = await client.ok("d", "design.derive", {"alignment_id": info["alignments"][0]["alignment_id"]})
        assert reply["stored"] is True, reply["report"]
        await client.ok("s", "project.save", {"path": str(path)})
    return path, reply["design_id"]


async def test_a_preview_writes_nothing_and_returns_its_ghost_and_readouts(derived, server_url):
    path, design_id = derived
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("o", "project.open", {"path": str(path)})
        design = await client.ok("get", "design.get", {"design_id": design_id})
        before = await client.ok("i", "project.get")
        saved_before = await _saved(client, path)
        reply, blobs = await client.call(
            "p1", "design.preview", {"design_id": design_id, "edit": _end_move(design, 2.0), "seq": 1}
        )
        assert reply.type == "res", reply.error
        result = reply.result
        assert result["feasible"] is True
        assert result["span"]["delta"] != 0.0
        assert result["length_m"] > 0.0
        after = await client.ok("i2", "project.get")
        assert after["revision"] == before["revision"]
        assert after["dirty"] == before["dirty"]
        assert await _saved(client, path) == saved_before
        assert (await client.ok("get2", "design.get", {"design_id": design_id})) == design
        station = blobs["station"]
        position = blobs["position"]
        assert station.shape[0] > 2 and position.shape == (station.shape[0], 3)
        assert (station[1:] > station[:-1]).all()


async def test_a_refused_preview_answers_with_its_issue_and_no_ghost(derived, server_url):
    path, design_id = derived
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("o", "project.open", {"path": str(path)})
        reply, blobs = await client.call(
            "bad",
            "design.preview",
            {"design_id": design_id, "edit": {"kind": "delete_pi", "index": 0}, "seq": 1},
        )
        assert reply.type == "res"
        assert reply.result["feasible"] is False
        assert reply.result["issues"][0]["severity"] == "error"
        assert blobs == {}


async def test_fifty_previews_back_to_back_evaluate_at_most_two(derived, server_url):
    """Criterion 3: fifty previews sent without waiting. The replies not `superseded` are the evaluated
    ones; at most two of them, and the newest is one of them."""
    path, design_id = derived
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("o", "project.open", {"path": str(path)})
        design = await client.ok("get", "design.get", {"design_id": design_id})
        for seq in range(1, BURST + 1):
            envelope = Envelope(
                v=PROTOCOL_VERSION,
                id=f"burst{seq}",
                type="req",
                method="design.preview",
                params={"design_id": design_id, "edit": _long_move(design, -4.0 - 0.02 * seq), "seq": seq},
            )
            await client.ws.send(encode_frame(envelope))
        replies: dict[str, Any] = {}
        while len(replies) < BURST:
            reply, _ = await client._frame()
            if reply.type == "res":
                replies[reply.id] = reply.result
        evaluated = [seq for seq in range(1, BURST + 1) if not replies[f"burst{seq}"].get("superseded")]
        print(f"50 back-to-back previews: evaluated {evaluated}")
        assert len(evaluated) <= 2
        assert BURST in evaluated
        assert all(
            replies[f"burst{seq}"]["superseded"] for seq in range(1, BURST + 1) if seq not in evaluated
        )


async def test_the_preview_budget_in_process_and_over_ipc(derived, server_url):
    """Criterion 3: the backend time of a preview, the median of 100, under 16 ms. Measured in process (the
    handler, from the request to the reply) and over IPC (the round trip, which includes the framing)."""
    path, design_id = derived
    session = Session(session_id="preview", expected_token=None, hello_received=True)
    await handlers.handle_project_open(session, {"path": str(path)})
    design = handlers.DISPATCH["design.get"](session, {"design_id": design_id})[0]
    process_ms: list[float] = []
    process_spans: list[float] = []
    for index in range(SAMPLES):
        params = {
            "design_id": design_id,
            "edit": _long_move(design, -4.0 - 0.01 * (index % 7)),
            "seq": index + 1,
        }
        started = time.perf_counter()
        outcome, _ = await handlers.handle_design_preview(session, params)
        process_ms.append((time.perf_counter() - started) * 1000.0)
        assert outcome["feasible"] is True, outcome["issues"]
        process_spans.append(outcome["span"]["after_end"] - outcome["span"]["after_start"])
    print(
        f"design.preview in process: median {statistics.median(process_ms):.2f} ms, "
        f"max {max(process_ms):.2f} ms"
    )
    print(
        f"design.preview span: median {statistics.median(process_spans):.1f} m, "
        f"min {min(process_spans):.1f} m"
    )
    assert min(process_spans) >= 2000.0
    assert statistics.median(process_ms) < PREVIEW_BUDGET_MS

    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("o", "project.open", {"path": str(path)})
        ipc_ms: list[float] = []
        for index in range(SAMPLES):
            started = time.perf_counter()
            await client.ok(
                f"ip{index}",
                "design.preview",
                {
                    "design_id": design_id,
                    "edit": _long_move(design, -4.0 - 0.01 * (index % 7)),
                    "seq": index + 1,
                },
            )
            ipc_ms.append((time.perf_counter() - started) * 1000.0)
        print(f"design.preview over IPC: median {statistics.median(ipc_ms):.2f} ms, max {max(ipc_ms):.2f} ms")
