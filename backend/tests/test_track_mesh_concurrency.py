"""T-196 contract 3: no head-of-line blocking. Chunk bakes run in worker threads through the server's offload,
their replies go out as they finish, each under its request id, and a small read sent while chunks bake is
answered within 50 ms: `design.reference_station` (criterion 4) and `design.preview`.

Each round asks for chunks no earlier round asked for (a new sample spacing is a new cache key), so every
request bakes. A round sends 8 `alignment.track_mesh` requests of several chunks each, then the small read,
and reads every reply: the small read's time is from its send to its reply, and it must come before the last
bake.
"""

from __future__ import annotations

import asyncio
import statistics
import time
from collections.abc import Callable
from typing import Any

import pytest
from websockets.asyncio.client import connect

from coypu_protocol import PROTOCOL_VERSION
from coypu_protocol.codec import decode_frame, encode_frame
from coypu_protocol.messages import Envelope
from coypu_server.app import serve
from coypu_server.session import MAX_EXECUTING, Session
from fixtures.synthetic.project_wire import Client, _kralupy
from timing_budget import assert_within_budget

BAKES_IN_FLIGHT = 8  # criterion 4
CHUNKS_PER_BAKE = 4  # so that each bake takes longer than the small read's budget
ROUNDS = 20  # criterion 4: the median of 20
SMALL_READ_BUDGET_MS = 50.0
CHUNK_LENGTH_M = 250.0


@pytest.fixture
async def server_url():
    srv = await serve(host="127.0.0.1", port=0, allow_no_token=True)
    try:
        yield f"ws://127.0.0.1:{srv.sockets[0].getsockname()[1]}"
    finally:
        srv.close()
        await srv.wait_closed()


async def _send(ws, request_id: str, method: str, params: dict[str, Any]) -> float:
    envelope = Envelope(v=PROTOCOL_VERSION, id=request_id, type="req", method=method, params=params)
    await ws.send(encode_frame(envelope))
    return time.perf_counter()


async def _pair(client: Client) -> tuple[str, str]:
    """Kralupy's derived design and its 4 m parallel track (T-178)."""
    await client.new_project()
    await _kralupy(client)
    info = await client.ok("g", "project.get")
    reference = (
        await client.ok("d", "design.derive", {"alignment_id": info["alignments"][0]["alignment_id"]})
    )["design_id"]
    derived = (
        await client.ok(
            "p", "design.add_parallel", {"reference_id": reference, "side": 1, "rule": {"d": 4.0}}
        )
    )["design_id"]
    return reference, derived


def _bake_params(alignment_id: str, round_index: int, bake: int) -> dict[str, Any]:
    first = bake * CHUNKS_PER_BAKE
    return {
        "alignment_id": alignment_id,
        "chunk_length_m": CHUNK_LENGTH_M,
        "spacing_m": 1.0 + 0.01 * (round_index + 1),  # a new cache key each round: every chunk bakes
        "chunk_indices": list(range(first, first + CHUNKS_PER_BAKE)),
    }


type SmallRead = Callable[[int], tuple[str, dict[str, Any]]]


async def _round(ws, round_index: int, alignment_id: str, small: SmallRead) -> tuple[float, list[str]]:
    """One round: the bakes, then the small read. The small read's time in ms, and the order of the
    replies."""
    for bake in range(BAKES_IN_FLIGHT):
        await _send(
            ws,
            f"b{round_index}_{bake}",
            "alignment.track_mesh",
            _bake_params(alignment_id, round_index, bake),
        )
    method, params = small(round_index)
    sent = await _send(ws, f"s{round_index}", method, params)
    small_ms = None
    order: list[str] = []
    async with asyncio.timeout(60):
        while len(order) < BAKES_IN_FLIGHT + 1:
            reply, _tail = decode_frame(await ws.recv())
            assert reply.type == "res", reply.error
            order.append(reply.id)
            if reply.id == f"s{round_index}":
                small_ms = (time.perf_counter() - sent) * 1000.0
    assert small_ms is not None
    return small_ms, order


async def _measure(ws, alignment_id: str, small: SmallRead, label: str) -> None:
    times: list[float] = []
    ahead: list[int] = []  # how many bakes were still to reply when the small read's reply came
    for round_index in range(ROUNDS):
        small_ms, order = await _round(ws, round_index, alignment_id, small)
        times.append(small_ms)
        ahead.append(len(order) - 1 - order.index(f"s{round_index}"))
    print(
        f"\n{label} with {BAKES_IN_FLIGHT} bakes in flight: max {max(times):.1f} ms; "
        f"bakes still to reply after it: median {statistics.median(ahead)}"
    )
    # the project's one timing rule (`timing_budget`): the median within 50 ms, 90 % within 75 ms
    assert_within_budget(times, SMALL_READ_BUDGET_MS, f"{label} with {BAKES_IN_FLIGHT} bakes in flight")
    # the reply did not wait behind the bakes: most of them answered after it
    assert statistics.median(ahead) >= BAKES_IN_FLIGHT // 2, ahead


async def test_reference_station_is_answered_within_50_ms_while_8_chunk_bakes_are_in_flight(server_url):
    """Criterion 4: the median of 20, with 8 bakes in flight on the derived track."""
    async with connect(server_url, max_size=None) as ws:
        client = Client(ws)
        _reference, derived = await _pair(client)
        params = {"design_id": derived, "stations": [500.0, 9000.0, 17000.0]}
        await _measure(
            ws, derived, lambda _round: ("design.reference_station", params), "design.reference_station"
        )


async def test_a_preview_is_answered_within_50_ms_while_8_chunk_bakes_are_in_flight(server_url):
    """Contract 3: a ghost is not held behind the bakes of the track it is drawn over, though both run off the
    event loop: the bakes never take the last of the connection's execution slots."""
    async with connect(server_url, max_size=None) as ws:
        client = Client(ws)
        reference, _derived = await _pair(client)
        pi = (await client.ok("get", "design.get", {"design_id": reference}))["pis"][1]
        edit = {"kind": "move_pi", "index": 1, "e": pi["e"] - 10.0, "n": pi["n"]}

        def preview(round_index: int) -> tuple[str, dict[str, Any]]:
            return "design.preview", {
                "design_id": reference,
                "edit": edit,
                "seq": round_index + 1,
                "step_m": 1.0,
            }

        await _measure(ws, reference, preview, "design.preview")


async def test_replies_carry_their_request_ids_and_go_out_as_they_finish(server_url):
    """Contract 3: a chunk list sent after a bake of many chunks, and a bake of one chunk behind both, are
    answered as they finish: the list before the bake it was sent after. Each reply is the one its id asked
    for, so their order does not matter."""
    async with connect(server_url, max_size=None) as ws:
        client = Client(ws)
        _reference, derived = await _pair(client)
        base = {"alignment_id": derived, "chunk_length_m": CHUNK_LENGTH_M, "spacing_m": 1.5}
        await _send(ws, "many", "alignment.track_mesh", {**base, "chunk_indices": list(range(0, 40))})
        await _send(ws, "list", "alignment.track_mesh", {**base, "metadata_only": True})
        await _send(ws, "one", "alignment.track_mesh", {**base, "chunk_index": 60})
        replies = {}
        order = []
        async with asyncio.timeout(60):
            while len(order) < 3:
                reply, tail = decode_frame(await ws.recv())
                assert reply.type == "res", reply.error
                order.append(reply.id)
                replies[reply.id] = (reply, {ref.name for ref in reply.blobs})
        assert order.index("list") < order.index("many"), order
        listed, list_blobs = replies["list"]
        assert {c["chunk_index"] for c in listed.result["chunks"]} == set(range(73)) and not list_blobs
        many, many_blobs = replies["many"]
        assert {c["chunk_index"] for c in many.result["chunks"]} == set(range(40))
        assert {name.split("_")[1] for name in many_blobs} == {str(i) for i in range(40)}
        one, one_blobs = replies["one"]
        assert {c["chunk_index"] for c in one.result["chunks"]} == {60}
        assert {name.split("_")[1] for name in one_blobs} == {"60"}


def test_bakes_leave_an_execution_slot_free():
    """Contract 3: the bakes of one session never hold every slot of its offload gate."""
    session = Session(session_id="slots", expected_token=None)
    assert session.bake_gate._value < MAX_EXECUTING  # noqa: SLF001 (the gate's size is what is tested)
    assert session.bake_gate._value >= 1  # noqa: SLF001
