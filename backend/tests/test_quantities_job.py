"""The quantity job and its read (T-211 Part B, contract 7, acceptance criteria 7 and 9): progress per measure
family, a cancel within half a second that gives `E_CANCELLED` and caches nothing, a design edit that makes
the result stale until a new run, an undo that finds the cached result again, and the server's records equal
to the engine's on the same document.

The cancel test drives a real server, so `job.progress` and `job.cancel` travel as a client sees them; the
others drive the dispatcher in process.
"""

from __future__ import annotations

import asyncio
import threading
import time
from typing import Any

import pytest
from websockets.asyncio.client import connect

from coypu_design.quantities import engine
from coypu_design.quantities.engine import FAMILIES, compute
from coypu_protocol import PROTOCOL_VERSION
from coypu_protocol.codec import decode_frame, encode_frame
from coypu_protocol.messages import Envelope, ErrorCode
from coypu_server import quantity_jobs
from coypu_server.app import serve
from fixtures.synthetic.project_wire import KRALUPY_COYPU
from quantity_support import ServerView
from test_document_edits import Wire
from timing_budget import assert_median_within_budget, measuring

HELLO = {"client": "pytest", "client_version": "0"}
CANCEL_WITHIN_S = 0.5
GATE_HANG_S = 30.0  # a hang guard, unscaled
SECTION_NAME = "heavy_rail_ballasted_single"


async def _send(ws, request_id: str, method: str, params: dict[str, Any] | None = None) -> None:
    await ws.send(
        encode_frame(Envelope(v=PROTOCOL_VERSION, id=request_id, type="req", method=method, params=params))
    )


async def _frame(ws, timeout: float = 120.0) -> Envelope:
    async with asyncio.timeout(timeout):
        envelope, _tail = decode_frame(await ws.recv_unfiltered())
    return envelope


async def _ok(ws, request_id: str, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    await _send(ws, request_id, method, params)
    while True:
        envelope = await _frame(ws)
        if envelope.id == request_id:
            assert envelope.type == "res", envelope.error
            return envelope.result


async def _kralupy_with_corridor(ws) -> str:
    """Kralupy derived, its single-track section over all of it, and its corridor built: the design's id."""
    await _ok(ws, "hello", "session.hello", HELLO)
    await _ok(ws, "new", "project.new", {"crs": "EPSG:5514"})
    await _ok(ws, "import", "import.coypu", {"path": str(KRALUPY_COYPU)})
    alignment_id = (await _ok(ws, "get", "project.get"))["alignments"][0]["alignment_id"]
    design_id = (await _ok(ws, "derive", "design.derive", {"alignment_id": alignment_id}))["design_id"]
    info = {a["alignment_id"]: a for a in (await _ok(ws, "get2", "project.get"))["alignments"]}[design_id]
    listed = (await _ok(ws, "sections", "section.list"))["sections"]
    section = next(s["section_ref"] for s in listed if s["name"] == SECTION_NAME)
    region = {
        "station_from": info["station_start"],
        "station_to": info["station_end"],
        "section_ref": section,
    }
    await _ok(ws, "assign", "section.assign", {"design_id": design_id, "regions": [region]})
    await _ok(ws, "build", "corridor.build", {"design_id": design_id, "spacing_m": 5.0, "uniform": True})
    return design_id


@pytest.fixture
async def server_url():
    srv = await serve(host="127.0.0.1", port=0, allow_no_token=True)
    try:
        yield f"ws://127.0.0.1:{srv.sockets[0].getsockname()[1]}"
    finally:
        srv.close()
        await srv.wait_closed()


async def test_the_run_reports_progress_per_measure_family_in_order_and_announces_itself(server_url):
    async with connect(server_url) as ws:
        await _kralupy_with_corridor(ws)
        await _send(ws, "run", "quantities.compute", {"job_id": "q-1"})
        progress: list[dict[str, Any]] = []
        announced: list[dict[str, Any]] = []
        while True:
            envelope = await _frame(ws)
            if envelope.type == "evt" and envelope.method == "job.progress":
                progress.append(envelope.result)
            elif envelope.type == "evt" and envelope.method == "quantities.updated":
                announced.append(envelope.result)
            elif envelope.id == "run":
                break
        assert envelope.type == "res", envelope.error
        result = envelope.result
        assert result["cached"] is False
        assert result["record_count"] > 0
        assert progress, "the run sent no progress"
        assert {event["job_id"] for event in progress} == {"q-1"}
        phases = [event["phase"] for event in progress]
        assert phases[0] == FAMILIES[0]
        assert phases == sorted(phases, key=FAMILIES.index)  # the families in the order the engine runs them
        assert all(event["total"] == len(FAMILIES) for event in progress)
        while not announced:  # the event follows the reply
            envelope = await _frame(ws, timeout=5.0)
            if envelope.type == "evt" and envelope.method == "quantities.updated":
                announced.append(envelope.result)
        assert announced[0]["variant_id"] == result["variant_id"]
        assert announced[0]["history_position"] == result["history_position"]


def _held_at_the_second_checkpoint(monkeypatch: pytest.MonkeyPatch) -> threading.Event:
    """Holds the engine's run at its second checkpoint, after the first family's progress, until the returned
    gate is set. A fast machine finishes the whole run in less time than a cancel takes to arrive, so without
    the gate the cancel could find no job (CI run 49741792082)."""
    gate = threading.Event()
    original = engine.compute

    def held(*args: Any, checkpoint: Any = None, **kwargs: Any) -> Any:
        calls = 0

        def gated() -> None:
            nonlocal calls
            calls += 1
            if calls == 2 and not gate.wait(GATE_HANG_S):
                raise TimeoutError("the test never opened the gate")
            if checkpoint is not None:
                checkpoint()

        return original(*args, checkpoint=gated, **kwargs)

    monkeypatch.setattr(engine, "compute", held)
    return gate


async def test_a_cancel_within_half_a_second_gives_cancelled_and_caches_nothing(server_url, monkeypatch):
    gate = _held_at_the_second_checkpoint(monkeypatch)
    async with connect(server_url) as ws:
        await _kralupy_with_corridor(ws)
        await _send(ws, "run", "quantities.compute", {"job_id": "q-2"})
        while True:
            envelope = await _frame(ws)
            if envelope.type == "evt" and envelope.method == "job.progress":
                break
        start = time.perf_counter()
        await _send(ws, "cancel", "job.cancel", {"job_id": "q-2"})
        replies: dict[str, Envelope] = {}
        while len(replies) < 2:
            envelope = await _frame(ws)
            if envelope.id in ("cancel", "run"):
                replies[envelope.id] = envelope
                gate.set()  # the job is cancelled while it is held; its next checkpoint stops it
        latency = time.perf_counter() - start
        got = await _ok(ws, "get", "quantities.get", {"group_by": []})
    print(f"\nquantity run cancel latency: {latency * 1000:.0f} ms")
    assert replies["cancel"].result == {"cancelled": True}
    assert (replies["run"].type, replies["run"].error.code) == ("err", ErrorCode.CANCELLED)
    assert latency < CANCEL_WITHIN_S
    assert got["stale"] is True and got["history_position"] is None and got["count"] == 0


async def test_a_running_job_reaches_a_checkpoint_at_least_every_half_second(server_url, monkeypatch):
    """The latency of a cancel is the longest stretch the run spends between two checkpoints, or from the last
    one to its end, so the half-second bound is held against that stretch: three runs, by their median."""
    stamps: list[float] = []
    original = engine.compute

    def timed(*args: Any, checkpoint: Any = None, **kwargs: Any) -> Any:
        def stamped() -> None:
            stamps.append(time.perf_counter())
            if checkpoint is not None:
                checkpoint()

        stamps.append(time.perf_counter())
        try:
            return original(*args, checkpoint=stamped, **kwargs)
        finally:
            stamps.append(time.perf_counter())

    monkeypatch.setattr(engine, "compute", timed)
    monkeypatch.setattr(quantity_jobs, "_hold", lambda *_: None)  # so that each run computes
    longest_ms: list[float] = []
    async with connect(server_url) as ws:
        await _kralupy_with_corridor(ws)
        with measuring():
            for run in range(3):
                stamps.clear()
                result = await _ok(ws, f"run-{run}", "quantities.compute", {"job_id": f"q-3-{run}"})
                assert result["record_count"] > 0
                assert len(stamps) > 2, "the run reached no checkpoint"
                longest_ms.append(1000.0 * max(b - a for a, b in zip(stamps, stamps[1:], strict=False)))
    assert_median_within_budget(longest_ms, 1000.0 * CANCEL_WITHIN_S, "longest stretch between checkpoints")


def _run_in_process(wire: Wire, job_id: str) -> Any:
    return wire.call("quantities.compute", {"job_id": job_id})


async def _kralupy_in_process(wire: Wire) -> str:
    await wire.ok("project.new", {"crs": "EPSG:5514"})
    await wire.ok("import.coypu", {"path": str(KRALUPY_COYPU)})
    alignment_id = (await wire.ok("project.get"))["alignments"][0]["alignment_id"]
    return (await wire.ok("design.derive", {"alignment_id": alignment_id}))["design_id"]


async def test_a_design_edit_makes_the_result_stale_and_an_undo_finds_the_cached_result_again():
    """Acceptance 7: after an edit the read says `stale` until a new run finishes; an undo returns to the
    position the cached result was computed at, and the run finds that result again (ADR 0013 §4)."""
    wire = Wire()
    design_id = await _kralupy_in_process(wire)
    first, _blobs, _events = await _run_in_process(wire, "q-a")
    assert first.type == "res", first.error
    position = first.result["history_position"]
    got = await wire.ok("quantities.get", {"group_by": ["track"]})
    assert got["stale"] is False and got["history_position"] == position

    await wire.ok("design.add_parallel", {"reference_id": design_id, "side": 1, "rule": {"d": 4.0}})
    stale = await wire.ok("quantities.get", {"group_by": ["track"]})
    assert stale["stale"] is True and stale["history_position"] == position
    fresh, _blobs, _events = await _run_in_process(wire, "q-b")
    assert fresh.result["cached"] is False and fresh.result["history_position"] > position
    current = await wire.ok("quantities.get", {"group_by": ["track"]})
    assert current["stale"] is False and current["history_position"] == fresh.result["history_position"]

    await wire.ok("history.undo")
    undone = await wire.ok("quantities.get", {"group_by": ["track"]})
    assert undone["stale"] is False and undone["history_position"] == position
    again, _blobs, _events = await _run_in_process(wire, "q-c")
    assert again.result["cached"] is True
    assert again.result["history_position"] == position


async def test_a_read_of_another_variant_answers_the_result_it_held_and_one_with_none_is_refused_by_key():
    """Results are held by variant: a read names any variant and answers its newest held result (stale unless
    it is the current history position); a non-active variant that holds none is refused, with its key."""
    wire = Wire()
    await _kralupy_in_process(wire)
    variant_a = wire.project.active_variant_id()
    await wire.ok("variant.create", {"name": "Option B"})
    variant_b = wire.project.variants[-1].id
    first, _blobs, _events = await _run_in_process(wire, "q-a")  # computed while A is the active variant
    assert first.type == "res", first.error
    assert first.result["variant_id"] == variant_a
    await wire.ok("variant.activate", {"id": variant_b})  # no history entry: A's result is still current
    position = first.result["history_position"]
    current = await wire.ok("quantities.get", {"variant": variant_a, "group_by": ["track"]})
    assert current["variant_id"] == variant_a and current["stale"] is False
    assert current["history_position"] == position

    await wire.ok("variant.create", {"name": "Option C"})
    variant_c = wire.project.variants[-1].id
    moved = await wire.ok("quantities.get", {"variant": variant_a, "group_by": ["track"]})
    assert moved["variant_id"] == variant_a and moved["stale"] is True
    assert moved["history_position"] == position

    refused, _blobs, _events = await wire.call("quantities.get", {"variant": variant_c, "group_by": []})
    assert (refused.type, refused.error.code) == ("err", "E_BAD_PARAMS"), refused
    assert refused.error.key == "quantities.no_result"
    assert refused.error.args == {"variant": variant_c}
    missing, _blobs, _events = await wire.call(
        "quantities.get", {"variant": "no-such-variant", "group_by": []}
    )
    assert (missing.type, missing.error.code) == ("err", "E_NOT_FOUND"), missing


async def test_the_server_records_equal_the_engine_records_on_the_same_document():
    wire = Wire()
    design_id = await _kralupy_in_process(wire)
    assert design_id
    reply, _blobs, _events = await _run_in_process(wire, "q-eq")
    assert reply.type == "res", reply.error
    got = await wire.ok("quantities.get", {"group_by": [], "include_records": True})
    engine_result = compute(ServerView(wire.session.project), wire.session.project.active_variant_id())
    served = {(r["entity_id"], r["code"], r["s_from"], r["s_to"]): r["value"] for r in got["records"]}
    expected = {(r.entity_id, r.code, r.s_from, r.s_to): r.value for r in engine_result.records}
    assert served.keys() == expected.keys()
    for key, value in expected.items():
        assert served[key] == pytest.approx(value, rel=1e-12, abs=1e-12), key
    assert got["count"] == len(engine_result.records)
