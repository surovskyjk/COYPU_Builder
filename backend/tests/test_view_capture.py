"""T-146, Part B: `view.capture`, the app's live screenshot, over the IPC protocol.

A fake app connection (`role: "app"`) answers each `view.capture_requested` event with `view.capture_result`
parts. The tests cover the round trip, every refusal the spec names, the one-capture rule, the timeout and the
teardown paths. The timeout and the part sizes are shortened through their module constants, never by sleeps.
"""

from __future__ import annotations

import asyncio
import contextlib
import gc
import struct
import weakref
import zlib
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pytest
from websockets.asyncio.client import connect

from coypu_builder import PROTOCOL_VERSION
from coypu_builder.protocol.messages import METHODS, BlobRef, Envelope, ErrorCode, Stability
from coypu_builder.server import handlers, serve
from coypu_builder.server.codec import decode_frame, encode_frame, pack_blobs
from coypu_builder.server.handlers import PNG_SIGNATURE

TIMEOUT_S = 10.0


def png_bytes(width: int, height: int) -> bytes:
    """A small, valid PNG of black pixels, built by hand so the tests need no imaging library."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    raw = b"".join(b"\x00" + bytes(3 * width) for _ in range(height))
    stored = zlib.compress(raw, 0)  # no compression, so the size follows the pixels
    return PNG_SIGNATURE + chunk(b"IHDR", header) + chunk(b"IDAT", stored) + chunk(b"IEND", b"")


@pytest.fixture
async def server_url() -> AsyncIterator[str]:
    srv = await serve(host="127.0.0.1", port=0, allow_no_token=True)
    try:
        yield f"ws://127.0.0.1:{srv.sockets[0].getsockname()[1]}"
    finally:
        srv.close()
        await srv.wait_closed()


@dataclass
class Peer:
    """One WebSocket. Its events are kept apart from its replies, and its blobs are sent and read as bytes."""

    ws: Any
    events: list[Envelope] = field(default_factory=list)
    count: int = 0

    async def send(self, method: str, params: dict[str, Any] | None = None, png: bytes | None = None) -> str:
        self.count += 1
        request_id = str(self.count)
        refs, tail = pack_blobs({"png": np.frombuffer(png, dtype=np.uint8)}) if png is not None else ((), b"")
        frame = Envelope(
            v=PROTOCOL_VERSION, id=request_id, type="req", method=method, params=params, blobs=refs
        )
        await self.ws.send(encode_frame(frame, tail))
        return request_id

    async def call(
        self, method: str, params: dict[str, Any] | None = None, png: bytes | None = None
    ) -> tuple[Envelope, bytes]:
        return await self.reply(await self.send(method, params, png))

    async def reply(self, request_id: str) -> tuple[Envelope, bytes]:
        while True:
            envelope, tail = await self._next()
            if envelope.type == "evt":
                self.events.append(envelope)
            elif envelope.id == request_id:
                return envelope, tail

    async def event(self, method: str) -> Envelope:
        for index, envelope in enumerate(self.events):
            if envelope.method == method:
                return self.events.pop(index)
        while True:
            envelope, _tail = await self._next()
            if envelope.type == "evt":
                if envelope.method == method:
                    return envelope
                self.events.append(envelope)

    async def _next(self) -> tuple[Envelope, bytes]:
        receive = getattr(self.ws, "recv_unfiltered", self.ws.recv)
        return decode_frame(await asyncio.wait_for(receive(), TIMEOUT_S))


async def _connect(url: str, params: dict[str, Any], stack: list) -> Peer:
    ws = await connect(url, max_size=None)
    stack.append(ws)
    peer = Peer(ws)
    reply, _tail = await peer.call("session.hello", {"client": "pytest", "client_version": "0", **params})
    assert reply.type == "res", reply.error
    return peer


async def _app(url: str, stack: list) -> Peer:
    return await _connect(url, {"role": "app"}, stack)


async def _close_all(stack: list) -> None:
    for ws in stack:
        await ws.close()


def _code(reply: Envelope) -> str:
    assert reply.type == "err", reply.result
    return reply.error.code


async def _capture_request(app: Peer) -> Envelope:
    """The app's next `view.capture_requested` event: its request id names the capture to answer."""
    return await app.event("view.capture_requested")


ONE_SECOND = 3.0  # a refused part ends its capture at once: the caller must not wait out the timeout


async def _reply_at_once(asked: asyncio.Future) -> tuple[Envelope, bytes]:
    return await asyncio.wait_for(asked, ONE_SECOND)


async def _answer(app: Peer, request_id: str, png: bytes, part_bytes: int | None = None) -> list[Envelope]:
    """The app answers a capture with its PNG, part by part, and returns the answer to each part."""
    size = part_bytes or handlers.CAPTURE_PART_BYTES
    chunks = [png[start : start + size] for start in range(0, len(png), size)] or [b""]
    answers = []
    for index, chunk in enumerate(chunks):
        params = {"request_id": request_id, "part": index, "parts": len(chunks)}
        answer, _tail = await app.call("view.capture_result", params, png=chunk)
        answers.append(answer)
    return answers


# --- the round trip ---------------------------------------------------------------------------------


async def test_a_joined_connection_gets_the_apps_png_and_its_size(server_url, monkeypatch):
    stack: list = []
    try:
        app = await _app(server_url, stack)
        read = await _connect(server_url, {"join": "app", "scope": "read"}, stack)
        image = png_bytes(320, 200)
        asked = asyncio.ensure_future(read.call("view.capture", {"max_width": 800}))
        request = await _capture_request(app)
        assert request.result["max_width"] == 800
        assert request.result["include_ui"] is False
        answers = await _answer(app, request.result["request_id"], image)
        assert all(answer.type == "res" and answer.result == {} for answer in answers)
        reply, tail = await asked
        assert reply.type == "res", reply.error
        assert reply.result == {"width": 320, "height": 200}
        (ref,) = reply.blobs
        assert ref.name == "png" and ref.dtype == "<u1"
        assert tail[ref.offset : ref.offset + ref.length] == image
    finally:
        await _close_all(stack)


async def test_the_png_arrives_in_parts_and_is_reassembled_in_order(server_url, monkeypatch):
    monkeypatch.setattr(handlers, "CAPTURE_PART_BYTES", 300)
    stack: list = []
    try:
        app = await _app(server_url, stack)
        caller = await _connect(server_url, {"join": "app", "scope": "full"}, stack)
        image = png_bytes(64, 40)
        assert 2 * 300 < len(image) <= 32 * 300  # several parts, within the limit
        asked = asyncio.ensure_future(caller.call("view.capture", {"max_width": 320}))
        request = await _capture_request(app)
        await _answer(app, request.result["request_id"], image, part_bytes=300)
        reply, tail = await asked
        assert reply.type == "res", reply.error
        (ref,) = reply.blobs
        assert tail[ref.offset : ref.offset + ref.length] == image
        assert reply.result == {"width": 64, "height": 40}
    finally:
        await _close_all(stack)


async def test_each_request_id_is_a_fresh_unguessable_token(server_url):
    stack: list = []
    try:
        app = await _app(server_url, stack)
        caller = await _connect(server_url, {"join": "app", "scope": "read"}, stack)
        seen = []
        for _ in range(2):
            asked = asyncio.ensure_future(caller.call("view.capture", {}))
            request = await _capture_request(app)
            seen.append(request.result["request_id"])
            await _answer(app, request.result["request_id"], png_bytes(4, 4))
            await asked
        assert all(len(item) == 32 and int(item, 16) >= 0 for item in seen)
        assert seen[0] != seen[1]
    finally:
        await _close_all(stack)


# --- refusals ---------------------------------------------------------------------------------------


async def test_a_capture_that_is_not_a_png_is_refused_for_the_caller_and_the_app(server_url):
    stack: list = []
    try:
        app = await _app(server_url, stack)
        caller = await _connect(server_url, {"join": "app", "scope": "read"}, stack)
        asked = asyncio.ensure_future(caller.call("view.capture", {}))
        request = await _capture_request(app)
        (answer,) = await _answer(app, request.result["request_id"], b"not a picture at all")
        assert _code(answer) == ErrorCode.BAD_PARAMS.value
        assert "PNG" in answer.error.message
        reply, _tail = await asked
        assert _code(reply) == ErrorCode.BAD_PARAMS.value
    finally:
        await _close_all(stack)


async def test_a_png_with_a_broken_signature_is_refused_though_its_header_is_right(server_url):
    stack: list = []
    try:
        app = await _app(server_url, stack)
        caller = await _connect(server_url, {"join": "app", "scope": "read"}, stack)
        asked = asyncio.ensure_future(caller.call("view.capture", {}))
        request = await _capture_request(app)
        broken = b"\x88PNG\r\n\x1a\n" + png_bytes(8, 8)[8:]
        (answer,) = await _answer(app, request.result["request_id"], broken)
        assert _code(answer) == ErrorCode.BAD_PARAMS.value
        assert "PNG" in answer.error.message
        reply, _tail = await asked
        assert _code(reply) == ErrorCode.BAD_PARAMS.value
    finally:
        await _close_all(stack)


async def test_a_part_that_takes_the_png_over_the_limit_is_refused_as_it_arrives(server_url, monkeypatch):
    monkeypatch.setattr(handlers, "CAPTURE_MAX_BYTES", 64)
    stack: list = []
    try:
        app = await _app(server_url, stack)
        caller = await _connect(server_url, {"join": "app", "scope": "read"}, stack)
        asked = asyncio.ensure_future(caller.call("view.capture", {}))
        request = await _capture_request(app)
        request_id = request.result["request_id"]
        first, _tail = await app.call(
            "view.capture_result", {"request_id": request_id, "part": 0, "parts": 3}, png=b"a" * 40
        )
        assert first.type == "res"
        second, _tail = await app.call(
            "view.capture_result", {"request_id": request_id, "part": 1, "parts": 3}, png=b"b" * 40
        )
        assert _code(second) == ErrorCode.BAD_PARAMS.value
        assert "over" in second.error.message
        reply, _tail = await asked
        assert _code(reply) == ErrorCode.BAD_PARAMS.value
    finally:
        await _close_all(stack)


async def test_a_png_wider_than_max_width_is_refused(server_url):
    stack: list = []
    try:
        app = await _app(server_url, stack)
        caller = await _connect(server_url, {"join": "app", "scope": "read"}, stack)
        asked = asyncio.ensure_future(caller.call("view.capture", {"max_width": 320}))
        request = await _capture_request(app)
        await _answer(app, request.result["request_id"], png_bytes(400, 10))
        reply, _tail = await asked
        assert _code(reply) == ErrorCode.BAD_PARAMS.value
        assert "wide" in reply.error.message
    finally:
        await _close_all(stack)


async def test_a_png_taller_than_the_bound_is_refused(server_url, monkeypatch):
    monkeypatch.setattr(handlers, "CAPTURE_MAX_HEIGHT", 8)
    stack: list = []
    try:
        app = await _app(server_url, stack)
        caller = await _connect(server_url, {"join": "app", "scope": "read"}, stack)
        asked = asyncio.ensure_future(caller.call("view.capture", {}))
        request = await _capture_request(app)
        await _answer(app, request.result["request_id"], png_bytes(4, 9))
        reply, _tail = await asked
        assert _code(reply) == ErrorCode.BAD_PARAMS.value
    finally:
        await _close_all(stack)


async def test_a_png_over_the_size_limit_is_refused_as_its_parts_arrive(server_url, monkeypatch):
    monkeypatch.setattr(handlers, "CAPTURE_MAX_BYTES", 64)
    stack: list = []
    try:
        app = await _app(server_url, stack)
        caller = await _connect(server_url, {"join": "app", "scope": "read"}, stack)
        asked = asyncio.ensure_future(caller.call("view.capture", {}))
        request = await _capture_request(app)
        image = png_bytes(8, 8)
        assert len(image) > 64
        (answer,) = await _answer(app, request.result["request_id"], image)
        assert _code(answer) == ErrorCode.BAD_PARAMS.value
        assert "over" in answer.error.message
        reply, _tail = await asked
        assert _code(reply) == ErrorCode.BAD_PARAMS.value
    finally:
        await _close_all(stack)


async def test_a_part_over_the_part_limit_is_refused(server_url):
    stack: list = []
    try:
        app = await _app(server_url, stack)
        caller = await _connect(server_url, {"join": "app", "scope": "read"}, stack)
        asked = asyncio.ensure_future(caller.call("view.capture", {}))
        request = await _capture_request(app)
        too_big = b"\x89" * (handlers.CAPTURE_PART_BYTES + 1)
        params = {"request_id": request.result["request_id"], "part": 0, "parts": 1}
        answer, _tail = await app.call("view.capture_result", params, png=too_big)
        assert _code(answer) == ErrorCode.BAD_PARAMS.value
        reply, _tail = await asked
        assert _code(reply) == ErrorCode.BAD_PARAMS.value
    finally:
        await _close_all(stack)


async def test_a_part_count_outside_one_to_thirty_two_is_refused(server_url):
    stack: list = []
    try:
        app = await _app(server_url, stack)
        caller = await _connect(server_url, {"join": "app", "scope": "read"}, stack)
        asked = asyncio.ensure_future(caller.call("view.capture", {}))
        request = await _capture_request(app)
        params = {
            "request_id": request.result["request_id"],
            "part": 0,
            "parts": handlers.CAPTURE_MAX_PARTS + 1,
        }
        answer, _tail = await app.call("view.capture_result", params, png=b"x")
        assert _code(answer) == ErrorCode.BAD_PARAMS.value
        reply, _tail = await asked
        assert _code(reply) == ErrorCode.BAD_PARAMS.value
    finally:
        await _close_all(stack)


async def test_a_part_out_of_order_or_repeated_fails_the_capture(server_url, monkeypatch):
    monkeypatch.setattr(handlers, "CAPTURE_PART_BYTES", 50)
    stack: list = []
    try:
        app = await _app(server_url, stack)
        caller = await _connect(server_url, {"join": "app", "scope": "read"}, stack)
        image = png_bytes(64, 64)
        assert len(image) > 100
        asked = asyncio.ensure_future(caller.call("view.capture", {"max_width": 320}))
        request = await _capture_request(app)
        request_id = request.result["request_id"]
        skipped, _tail = await app.call(
            "view.capture_result", {"request_id": request_id, "part": 1, "parts": 3}, png=image[50:100]
        )
        assert _code(skipped) == ErrorCode.BAD_PARAMS.value
        reply, _tail = await asked
        assert _code(reply) == ErrorCode.BAD_PARAMS.value
        assert "out of order" in reply.error.message

        asked = asyncio.ensure_future(caller.call("view.capture", {"max_width": 320}))
        request = await _capture_request(app)
        request_id = request.result["request_id"]
        first, _tail = await app.call(
            "view.capture_result", {"request_id": request_id, "part": 0, "parts": 3}, png=image[:50]
        )
        assert first.type == "res"
        repeated, _tail = await app.call(
            "view.capture_result", {"request_id": request_id, "part": 0, "parts": 3}, png=image[:50]
        )
        assert _code(repeated) == ErrorCode.BAD_PARAMS.value
        reply, _tail = await asked
        assert _code(reply) == ErrorCode.BAD_PARAMS.value
    finally:
        await _close_all(stack)


async def test_a_wrong_request_id_is_not_found_and_the_real_capture_goes_on(server_url):
    stack: list = []
    try:
        app = await _app(server_url, stack)
        caller = await _connect(server_url, {"join": "app", "scope": "read"}, stack)
        asked = asyncio.ensure_future(caller.call("view.capture", {}))
        request = await _capture_request(app)
        wrong, _tail = await app.call(
            "view.capture_result", {"request_id": "0" * 32, "part": 0, "parts": 1}, png=png_bytes(2, 2)
        )
        assert _code(wrong) == ErrorCode.NOT_FOUND.value
        await _answer(app, request.result["request_id"], png_bytes(2, 2))
        reply, _tail = await asked
        assert reply.type == "res", reply.error
    finally:
        await _close_all(stack)


async def test_a_capture_part_from_a_connection_that_is_not_the_app_is_forbidden(server_url):
    stack: list = []
    try:
        app = await _app(server_url, stack)
        read = await _connect(server_url, {"join": "app", "scope": "read"}, stack)
        writes = await _connect(server_url, {"join": "app", "scope": "full"}, stack)
        for other in (read, writes):
            answer, _tail = await other.call(
                "view.capture_result", {"request_id": "0" * 32, "part": 0, "parts": 1}, png=png_bytes(2, 2)
            )
            assert _code(answer) == ErrorCode.FORBIDDEN.value
        assert (await app.call("session.ping", {}))[0].type == "res"
    finally:
        await _close_all(stack)


async def test_a_private_session_has_no_app_to_capture(server_url):
    stack: list = []
    try:
        private = await _connect(server_url, {}, stack)
        reply, _tail = await private.call("view.capture", {})
        assert _code(reply) == ErrorCode.NOT_FOUND.value
        assert "no app" in reply.error.message
    finally:
        await _close_all(stack)


async def test_a_capture_before_the_hello_is_refused(server_url):
    async with connect(server_url, max_size=None) as ws:
        peer = Peer(ws)
        reply, _tail = await peer.call("view.capture", {})
        assert _code(reply) == ErrorCode.NO_SESSION.value


async def test_a_width_outside_the_allowed_range_is_refused(server_url):
    stack: list = []
    try:
        await _app(server_url, stack)
        caller = await _connect(server_url, {"join": "app", "scope": "read"}, stack)
        for width in (319, 3841):
            reply, _tail = await caller.call("view.capture", {"max_width": width})
            assert _code(reply) == ErrorCode.BAD_PARAMS.value
    finally:
        await _close_all(stack)


# --- one capture at a time, timeout and teardown ----------------------------------------------


async def test_a_second_capture_while_one_waits_is_busy(server_url):
    stack: list = []
    try:
        app = await _app(server_url, stack)
        first = await _connect(server_url, {"join": "app", "scope": "read"}, stack)
        second = await _connect(server_url, {"join": "app", "scope": "read"}, stack)
        asked = asyncio.ensure_future(first.call("view.capture", {}))
        request = await _capture_request(app)
        reply, _tail = await second.call("view.capture", {})
        assert _code(reply) == ErrorCode.BUSY.value
        await _answer(app, request.result["request_id"], png_bytes(2, 2))
        assert (await asked)[0].type == "res"
    finally:
        await _close_all(stack)


async def test_a_silent_app_gives_busy_after_the_timeout(server_url, monkeypatch):
    monkeypatch.setattr(handlers, "CAPTURE_TIMEOUT_S", 0.2)
    stack: list = []
    try:
        await _app(server_url, stack)
        caller = await _connect(server_url, {"join": "app", "scope": "read"}, stack)
        reply, _tail = await caller.call("view.capture", {})
        assert _code(reply) == ErrorCode.BUSY.value
        assert "did not answer" in reply.error.message
    finally:
        await _close_all(stack)


async def test_after_a_timeout_the_capture_is_cleared_and_its_late_parts_are_refused(server_url, monkeypatch):
    monkeypatch.setattr(handlers, "CAPTURE_TIMEOUT_S", 0.2)
    stack: list = []
    try:
        app = await _app(server_url, stack)
        caller = await _connect(server_url, {"join": "app", "scope": "read"}, stack)
        reply, _tail = await caller.call("view.capture", {})
        assert _code(reply) == ErrorCode.BUSY.value
        late_request = await _capture_request(app)
        late, _tail = await app.call(
            "view.capture_result",
            {"request_id": late_request.result["request_id"], "part": 0, "parts": 1},
            png=png_bytes(2, 2),
        )
        assert _code(late) == ErrorCode.NOT_FOUND.value
        monkeypatch.setattr(handlers, "CAPTURE_TIMEOUT_S", 10.0)
        asked = asyncio.ensure_future(caller.call("view.capture", {}))
        request = await _capture_request(app)
        await _answer(app, request.result["request_id"], png_bytes(2, 2))
        assert (await asked)[0].type == "res"
    finally:
        await _close_all(stack)


async def test_a_caller_that_closes_drops_its_capture(server_url, monkeypatch):
    refs: list[weakref.ref] = []

    class Recorded(handlers.PendingCapture):
        def __init__(self, **kwargs: Any) -> None:
            super().__init__(**kwargs)
            refs.append(weakref.ref(self))

    monkeypatch.setattr(handlers, "PendingCapture", Recorded)
    stack: list = []
    try:
        app = await _app(server_url, stack)
        caller = await _connect(server_url, {"join": "app", "scope": "read"}, stack)
        asked = asyncio.ensure_future(caller.call("view.capture", {}))
        await _capture_request(app)
        asked.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await asked
        await stack[-1].close()  # the caller's socket: its request ends with it
        stack.pop()
        async with asyncio.timeout(TIMEOUT_S):
            while True:
                gc.collect()
                if refs and refs[0]() is None:
                    break
                await asyncio.sleep(0.01)
        again = await _connect(server_url, {"join": "app", "scope": "read"}, stack)
        asked = asyncio.ensure_future(again.call("view.capture", {}))
        request = await _capture_request(app)
        await _answer(app, request.result["request_id"], png_bytes(2, 2))
        assert (await asked)[0].type == "res"
    finally:
        await _close_all(stack)


async def test_the_app_closing_fails_the_capture_with_no_session(server_url):
    stack: list = []
    try:
        app = await _app(server_url, stack)
        caller = await _connect(server_url, {"join": "app", "scope": "read"}, stack)
        asked = asyncio.ensure_future(caller.call("view.capture", {}))
        await _capture_request(app)
        await app.ws.close()
        stack.remove(app.ws)
        reply, _tail = await asked
        assert _code(reply) == ErrorCode.NO_SESSION.value
        late, _tail = await caller.call("view.capture", {})
        assert _code(late) == ErrorCode.NO_SESSION.value
    finally:
        await _close_all(stack)


async def test_the_answer_to_a_part_is_not_held_behind_a_write_of_the_app(server_url, monkeypatch):
    order: list[str] = []
    real_new = handlers.handle_project_new

    async def slow_new(session, params):
        order.append("write started")
        await asyncio.sleep(0.5)
        order.append("write ended")
        return real_new(session, params)

    monkeypatch.setitem(handlers.DISPATCH, "project.new", slow_new)
    stack: list = []
    try:
        app = await _app(server_url, stack)
        caller = await _connect(server_url, {"join": "app", "scope": "read"}, stack)
        asked = asyncio.ensure_future(caller.call("view.capture", {}))
        request = await _capture_request(app)
        write_id = await app.send("project.new", {"crs": "EPSG:5514"})
        async with asyncio.timeout(TIMEOUT_S):
            while order != ["write started"]:
                await asyncio.sleep(0.01)
        answer, _tail = await app.call(
            "view.capture_result",
            {"request_id": request.result["request_id"], "part": 0, "parts": 1},
            png=png_bytes(2, 2),
        )
        assert answer.type == "res"
        assert order == ["write started"]  # the answer came while the write still ran
        assert (await asked)[0].type == "res"
        assert (await app.reply(write_id))[0].type == "res"
    finally:
        await _close_all(stack)


# --- the registry -----------------------------------------------------------------------------


def test_the_capture_methods_are_registered_with_their_stability():
    by_name = {spec.name: spec for spec in METHODS}
    assert by_name["view.capture"].stability is Stability.EXPERIMENTAL
    assert by_name["view.capture"].mutates is False
    assert by_name["view.capture"].effects == ()
    assert by_name["view.capture_result"].stability is Stability.INTERNAL
    assert by_name["view.capture_result"].mutates is False


# --- T-146, Part B, fix round: the checks each have a test that fails without them -----------------


@pytest.mark.parametrize("width", [320, 3840])
async def test_a_png_exactly_max_width_wide_is_accepted(server_url, width):
    stack: list = []
    try:
        app = await _app(server_url, stack)
        caller = await _connect(server_url, {"join": "app", "scope": "read"}, stack)
        asked = asyncio.ensure_future(caller.call("view.capture", {"max_width": width}))
        request = await _capture_request(app)
        await _answer(app, request.result["request_id"], png_bytes(width, 1))
        reply, _tail = await asked
        assert reply.type == "res", reply.error
        assert reply.result == {"width": width, "height": 1}
    finally:
        await _close_all(stack)


async def test_a_capture_of_the_largest_width_in_thirty_two_parts_is_accepted(server_url):
    stack: list = []
    try:
        app = await _app(server_url, stack)
        caller = await _connect(server_url, {"join": "app", "scope": "read"}, stack)
        image = png_bytes(3840, 1)
        asked = asyncio.ensure_future(caller.call("view.capture", {"max_width": 3840}))
        request = await _capture_request(app)
        request_id = request.result["request_id"]
        size = len(image)
        pieces = [image[index * size // 32 : (index + 1) * size // 32] for index in range(32)]
        assert all(pieces)
        for index, piece in enumerate(pieces):
            params = {"request_id": request_id, "part": index, "parts": 32}
            answer, _tail = await app.call("view.capture_result", params, png=piece)
            assert answer.type == "res", answer.error
        reply, tail = await asked
        assert reply.type == "res", reply.error
        assert reply.result == {"width": 3840, "height": 1}
        (ref,) = reply.blobs
        assert tail[ref.offset : ref.offset + ref.length] == image
    finally:
        await _close_all(stack)


async def test_a_valid_signature_with_a_wrong_ihdr_head_is_refused(server_url):
    stack: list = []
    try:
        app = await _app(server_url, stack)
        caller = await _connect(server_url, {"join": "app", "scope": "read"}, stack)
        asked = asyncio.ensure_future(caller.call("view.capture", {}))
        request = await _capture_request(app)
        good = png_bytes(4, 4)
        wrong_head = good[:8] + b"\x00\x00\x00\x0dIHDX" + good[16:]
        (answer,) = await _answer(app, request.result["request_id"], wrong_head)
        assert _code(answer) == ErrorCode.BAD_PARAMS.value
        assert "PNG" in answer.error.message
        reply, _tail = await asked
        assert _code(reply) == ErrorCode.BAD_PARAMS.value
    finally:
        await _close_all(stack)


async def test_a_png_of_zero_height_is_refused(server_url):
    stack: list = []
    try:
        app = await _app(server_url, stack)
        caller = await _connect(server_url, {"join": "app", "scope": "read"}, stack)
        asked = asyncio.ensure_future(caller.call("view.capture", {"max_width": 320}))
        request = await _capture_request(app)
        await _answer(app, request.result["request_id"], png_bytes(4, 0))
        reply, _tail = await asked
        assert _code(reply) == ErrorCode.BAD_PARAMS.value
        assert "high" in reply.error.message
    finally:
        await _close_all(stack)


async def test_include_ui_reaches_the_app_as_asked(server_url):
    stack: list = []
    try:
        app = await _app(server_url, stack)
        caller = await _connect(server_url, {"join": "app", "scope": "read"}, stack)
        for include_ui in (True, False):
            asked = asyncio.ensure_future(caller.call("view.capture", {"include_ui": include_ui}))
            request = await _capture_request(app)
            assert request.result["include_ui"] is include_ui
            await _answer(app, request.result["request_id"], png_bytes(2, 2))
            assert (await asked)[0].type == "res"
    finally:
        await _close_all(stack)


@pytest.mark.parametrize(
    ("failure", "code"),
    [("minimized", ErrorCode.BUSY), ("no_image", ErrorCode.BUSY), ("too_large", ErrorCode.INTERNAL)],
)
async def test_an_app_that_cannot_capture_fails_the_caller_at_once(server_url, failure, code):
    stack: list = []
    try:
        app = await _app(server_url, stack)
        caller = await _connect(server_url, {"join": "app", "scope": "read"}, stack)
        asked = asyncio.ensure_future(caller.call("view.capture", {}))
        request = await _capture_request(app)
        params = {"request_id": request.result["request_id"], "part": 0, "parts": 1, "failure": failure}
        answer, _tail = await app.call("view.capture_result", params)
        assert answer.type == "res" and answer.result == {}
        reply, _tail = await _reply_at_once(asked)
        assert _code(reply) == code.value
        assert reply.error.message == handlers.CAPTURE_FAILURES[failure][1]
    finally:
        await _close_all(stack)


async def test_a_failure_that_is_not_part_zero_of_one_fails_the_capture(server_url):
    stack: list = []
    try:
        app = await _app(server_url, stack)
        caller = await _connect(server_url, {"join": "app", "scope": "read"}, stack)
        asked = asyncio.ensure_future(caller.call("view.capture", {}))
        request = await _capture_request(app)
        params = {"request_id": request.result["request_id"], "part": 0, "parts": 2, "failure": "minimized"}
        answer, _tail = await app.call("view.capture_result", params)
        assert _code(answer) == ErrorCode.BAD_PARAMS.value
        reply, _tail = await _reply_at_once(asked)
        assert _code(reply) == ErrorCode.BAD_PARAMS.value
        assert reply.error.message == answer.error.message
    finally:
        await _close_all(stack)


async def test_a_failure_for_an_unknown_request_id_is_not_found_and_the_capture_goes_on(server_url):
    stack: list = []
    try:
        app = await _app(server_url, stack)
        caller = await _connect(server_url, {"join": "app", "scope": "read"}, stack)
        asked = asyncio.ensure_future(caller.call("view.capture", {}))
        request = await _capture_request(app)
        params = {"request_id": "0" * 32, "part": 0, "parts": 1, "failure": "minimized"}
        answer, _tail = await app.call("view.capture_result", params)
        assert _code(answer) == ErrorCode.NOT_FOUND.value
        await _answer(app, request.result["request_id"], png_bytes(2, 2))
        assert (await asked)[0].type == "res"
    finally:
        await _close_all(stack)


async def test_a_part_without_its_png_blob_fails_the_caller_with_the_same_refusal(server_url):
    stack: list = []
    try:
        app = await _app(server_url, stack)
        caller = await _connect(server_url, {"join": "app", "scope": "read"}, stack)
        asked = asyncio.ensure_future(caller.call("view.capture", {}))
        request = await _capture_request(app)
        params = {"request_id": request.result["request_id"], "part": 0, "parts": 1}
        answer, _tail = await app.call("view.capture_result", params)
        assert _code(answer) == ErrorCode.BAD_PARAMS.value
        reply, _tail = await _reply_at_once(asked)
        assert _code(reply) == ErrorCode.BAD_PARAMS.value
        assert reply.error.message == answer.error.message
    finally:
        await _close_all(stack)


async def test_a_blob_of_the_wrong_dtype_fails_the_caller_with_the_same_refusal(server_url):
    stack: list = []
    try:
        app = await _app(server_url, stack)
        caller = await _connect(server_url, {"join": "app", "scope": "read"}, stack)
        asked = asyncio.ensure_future(caller.call("view.capture", {}))
        request = await _capture_request(app)
        refs = (BlobRef(name="png", dtype="<f4", shape=(2,), offset=0, length=8),)
        params = {"request_id": request.result["request_id"], "part": 0, "parts": 1}
        frame = Envelope(
            v=PROTOCOL_VERSION, id="77", type="req", method="view.capture_result", params=params, blobs=refs
        )
        await app.ws.send(encode_frame(frame, bytes(8)))
        answer, _tail = await app.reply("77")
        assert _code(answer) == ErrorCode.BAD_PARAMS.value
        reply, _tail = await _reply_at_once(asked)
        assert reply.error.message == answer.error.message
    finally:
        await _close_all(stack)


async def test_a_blob_outside_the_frame_fails_the_caller_with_the_same_refusal(server_url):
    stack: list = []
    try:
        app = await _app(server_url, stack)
        caller = await _connect(server_url, {"join": "app", "scope": "read"}, stack)
        asked = asyncio.ensure_future(caller.call("view.capture", {}))
        request = await _capture_request(app)
        refs = (BlobRef(name="png", dtype="<u1", shape=(999,), offset=0, length=999),)
        params = {"request_id": request.result["request_id"], "part": 0, "parts": 1}
        frame = Envelope(
            v=PROTOCOL_VERSION, id="78", type="req", method="view.capture_result", params=params, blobs=refs
        )
        await app.ws.send(encode_frame(frame, b"ab"))
        answer, _tail = await app.reply("78")
        assert _code(answer) == ErrorCode.BAD_PARAMS.value
        assert "outside the frame" in answer.error.message
        reply, _tail = await _reply_at_once(asked)
        assert reply.error.message == answer.error.message
    finally:
        await _close_all(stack)


async def test_params_that_do_not_convert_fail_the_caller_with_the_same_refusal(server_url):
    stack: list = []
    try:
        app = await _app(server_url, stack)
        caller = await _connect(server_url, {"join": "app", "scope": "read"}, stack)
        asked = asyncio.ensure_future(caller.call("view.capture", {}))
        request = await _capture_request(app)
        params = {"request_id": request.result["request_id"], "part": "zero", "parts": 1}
        answer, _tail = await app.call("view.capture_result", params, png=png_bytes(2, 2))
        assert _code(answer) == ErrorCode.BAD_PARAMS.value
        reply, _tail = await _reply_at_once(asked)
        assert _code(reply) == ErrorCode.BAD_PARAMS.value
        assert reply.error.message == answer.error.message
    finally:
        await _close_all(stack)


async def test_an_unknown_id_with_a_bad_blob_is_not_found_and_leaves_the_capture(server_url):
    stack: list = []
    try:
        app = await _app(server_url, stack)
        caller = await _connect(server_url, {"join": "app", "scope": "read"}, stack)
        asked = asyncio.ensure_future(caller.call("view.capture", {}))
        request = await _capture_request(app)
        params = {"request_id": "0" * 32, "part": 0, "parts": 1}
        answer, _tail = await app.call("view.capture_result", params)
        assert _code(answer) == ErrorCode.NOT_FOUND.value
        assert not asked.done()
        await _answer(app, request.result["request_id"], png_bytes(2, 2))
        assert (await asked)[0].type == "res"
    finally:
        await _close_all(stack)
