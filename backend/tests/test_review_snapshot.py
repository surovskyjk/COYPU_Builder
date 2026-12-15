"""T-229 A (ADR 0028 §5): a snapshot is a PNG sent in parts. Six parts of a 3 MiB PNG give the SHA-256 of
the whole file, and the project holds the same bytes, which survive a save and a reopen. An upload refused out
of order, repeated, oversized, over the part count or not a PNG is refused under its key; an out-of-order part
keeps the upload, a broken one drops it. An upload no command names within its time is gone, and its last part
sets the time."""

from __future__ import annotations

import hashlib
import random
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import numpy as np
import pytest
from websockets.asyncio.client import connect

from coypu_protocol import PROTOCOL_VERSION
from coypu_protocol.codec import encode_frame, pack_blobs
from coypu_protocol.messages import Envelope
from coypu_server import review_commands
from coypu_server.app import serve
from fixtures.synthetic.project_wire import Client

PART = 512 * 1024
INBOUND_BUFFER = 16 * 1024 * 1024  # the client's websocket inbound buffer, as the other protocol tests set it
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
PIER = {
    "kind": "perspective",
    "position": [1.0, 2.0, 3.0],
    "direction": [0.0, 0.0, -1.0],
    "up": [0.0, 1.0, 0.0],
    "field_of_view": 60.0,
}


def _png(size: int, seed: int) -> bytes:
    """A PNG-looking byte string of `size` bytes: its signature and an IHDR, then seeded bytes."""
    body = random.Random(seed).randbytes(size - 16)
    return PNG_SIGNATURE + b"\x00\x00\x00\x0dIHDR" + body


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
def clock(monkeypatch) -> list[float]:
    """The upload clock: a test moves `now[0]` forward to let an upload expire."""
    now = [1000.0]
    monkeypatch.setattr(review_commands, "CLOCK", lambda: now[0])
    return now


@asynccontextmanager
async def _session(server_url: str, path: Path | None = None) -> AsyncIterator[Client]:
    async with connect(server_url, max_size=INBOUND_BUFFER) as ws:
        client = Client(ws)
        await client.new_project()
        if path is not None:
            await client.ok("o", "project.open", {"path": str(path)})
        yield client


async def _part(client: Client, upload_id: str, part: int, parts: int, data: bytes):
    """One part of an upload, sent as the blob `png`. Returns the reply envelope."""
    refs, tail = pack_blobs({"png": np.frombuffer(data, dtype=np.uint8)})
    params = {"upload_id": upload_id, "part": part, "parts": parts}
    envelope = Envelope(
        v=PROTOCOL_VERSION,
        id=f"{upload_id}-{part}",
        type="req",
        method="review.attach_snapshot",
        params=params,
        blobs=refs,
    )
    await client.ws.send(encode_frame(envelope, tail))
    while True:
        reply, _ = await client._frame()
        if reply.type != "evt":
            return reply


async def _upload(client: Client, upload_id: str, data: bytes) -> str:
    """The whole of `data` in parts of 512 KiB; returns its SHA-256 from the last part."""
    count = -(-len(data) // PART)
    digest = None
    for index in range(count):
        reply = await _part(client, upload_id, index, count, data[index * PART : (index + 1) * PART])
        assert reply.type == "res", reply.error
        digest = reply.result.get("sha256")
    assert digest is not None
    return digest


async def test_six_parts_of_a_three_mebibyte_png_give_the_digest_of_the_whole(server_url):
    data = _png(3 * 1024 * 1024, seed=1)
    async with _session(server_url) as client:
        expected = hashlib.sha256(data).hexdigest()
        count = 6
        for index in range(count - 1):
            reply = await _part(client, "big", index, count, data[index * PART : (index + 1) * PART])
            assert reply.type == "res" and reply.result == {"sha256": None}
        last = await _part(client, "big", count - 1, count, data[(count - 1) * PART :])
        assert last.result == {"sha256": expected}
        created = await client.ok(
            "c", "review.create", {"title": "Pier 3", "viewpoint": {"camera": PIER, "snapshot": expected}}
        )
        reply, blobs = await client.call("s", "review.snapshot", {"sha256": expected})
        assert reply.type == "res"
        assert blobs["png"].tobytes() == data
        topic = await client.ok("g", "review.get", {"id": created["id"]})
        assert topic["viewpoints"][0]["snapshot"] == expected


async def test_snapshot_bytes_survive_a_save_and_a_reopen(server_url, tmp_path):
    data = _png(PART + 17, seed=2)
    path = tmp_path / "snap.coypub"
    async with _session(server_url) as client:
        digest = await _upload(client, "one", data)
        await client.ok(
            "c", "review.create", {"title": "Pier", "viewpoint": {"camera": PIER, "snapshot": digest}}
        )
        await client.ok("s", "project.save", {"path": str(path)})
    async with _session(server_url, path) as client:
        _, blobs = await client.call("s", "review.snapshot", {"sha256": digest})
        assert blobs["png"].tobytes() == data


async def test_an_upload_out_of_order_is_refused_and_keeps_the_upload(server_url):
    data = _png(3 * PART, seed=3)
    async with _session(server_url) as client:
        early = await _part(client, "ooo", 2, 3, data[2 * PART :])
        assert early.error.key == "review.part_out_of_order"
        assert early.error.args == {"part": 2, "next": 0}
        first = await _part(client, "ooo", 0, 3, data[:PART])
        assert first.type == "res"
        skipped = await _part(client, "ooo", 2, 3, data[2 * PART :])
        assert skipped.error.key == "review.part_out_of_order"
        assert skipped.error.args == {"part": 2, "next": 1}
        second = await _part(client, "ooo", 1, 3, data[PART : 2 * PART])
        assert second.type == "res"
        last = await _part(client, "ooo", 2, 3, data[2 * PART :])
        assert last.result == {"sha256": hashlib.sha256(data).hexdigest()}


async def test_a_repeated_part_is_refused(server_url):
    data = _png(2 * PART, seed=4)
    async with _session(server_url) as client:
        assert (await _part(client, "rep", 0, 2, data[:PART])).type == "res"
        again = await _part(client, "rep", 0, 2, data[:PART])
        assert again.error.key == "review.part_out_of_order"


async def test_an_oversized_part_is_refused(server_url):
    data = _png(PART + 1, seed=5)
    async with _session(server_url) as client:
        reply = await _part(client, "big-part", 0, 1, data)
        assert reply.error.key == "review.part_too_large"


@pytest.mark.parametrize(
    ("part", "parts"), [(0, 33), (0, 0), (-1, 2), (2, 2)], ids=["33", "zero", "negative", "beyond"]
)
async def test_a_part_count_outside_one_to_thirty_two_is_refused(server_url, part, parts):
    async with _session(server_url) as client:
        reply = await _part(client, f"count-{part}-{parts}", part, parts, _png(64, seed=6))
        assert reply.error.key == "review.bad_parts"


async def test_a_file_that_is_not_a_png_is_refused_and_dropped(server_url):
    async with _session(server_url) as client:
        reply = await _part(client, "gif", 0, 1, b"GIF89a" + bytes(100))
        assert reply.error.key == "review.not_png"
        retry = await _part(client, "gif", 0, 1, _png(100, seed=7))
        assert retry.type == "res"


async def test_a_png_without_its_header_chunk_is_refused(server_url):
    async with _session(server_url) as client:
        reply = await _part(client, "noihdr", 0, 1, PNG_SIGNATURE + b"\x00" * 64)
        assert reply.error.key == "review.not_png"


async def test_an_unused_upload_is_gone_once_its_time_has_run_out(server_url, clock):
    data = _png(64, seed=8)
    async with _session(server_url) as client:
        digest = await _upload(client, "idle", data)
        clock[0] += review_commands.UPLOAD_TTL_S + 1.0
        reply, _ = await client.call(
            "c", "review.create", {"title": "Late", "viewpoint": {"camera": PIER, "snapshot": digest}}
        )
        assert reply.error.key == "review.snapshot_unknown"


async def test_the_last_part_sets_the_time_an_upload_is_kept_for(server_url, clock):
    data = _png(2 * PART, seed=9)
    async with _session(server_url) as client:
        assert (await _part(client, "timed", 0, 2, data[:PART])).type == "res"
        clock[0] += review_commands.UPLOAD_TTL_S - 1.0
        digest = (await _part(client, "timed", 1, 2, data[PART:])).result["sha256"]
        clock[0] += review_commands.UPLOAD_TTL_S - 1.0
        reply = await client.ok(
            "c", "review.create", {"title": "Kept", "viewpoint": {"camera": PIER, "snapshot": digest}}
        )
        assert reply["id"]


FIFTEEN_MIB = 15 * 1024 * 1024


async def test_a_png_of_exactly_fifteen_mebibytes_is_kept_and_reads_back(server_url):
    data = _png(FIFTEEN_MIB, seed=10)
    async with _session(server_url) as client:
        digest = await _upload(client, "exact", data)
        assert digest == hashlib.sha256(data).hexdigest()
        await client.ok(
            "c", "review.create", {"title": "Exact", "viewpoint": {"camera": PIER, "snapshot": digest}}
        )
        _, blobs = await client.call("s", "review.snapshot", {"sha256": digest})
        assert blobs["png"].tobytes() == data


async def test_a_png_just_over_fifteen_mebibytes_is_refused_and_dropped(server_url):
    data = _png(FIFTEEN_MIB + 1, seed=11)
    count = -(-len(data) // PART)
    async with _session(server_url) as client:
        for index in range(count - 1):
            reply = await _part(client, "over", index, count, data[index * PART : (index + 1) * PART])
            assert reply.type == "res", reply.error
        last = await _part(client, "over", count - 1, count, data[(count - 1) * PART :])
        assert last.error.key == "review.snapshot_too_large", last.error
        assert last.error.args == {"limit": FIFTEEN_MIB}
        reply, _ = await client.call(
            "c",
            "review.create",
            {"title": "Late", "viewpoint": {"camera": PIER, "snapshot": hashlib.sha256(data).hexdigest()}},
        )
        assert reply.error.key == "review.snapshot_unknown"
