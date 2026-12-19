"""T-250 contract 9 (F186): the test seam that holds an inspection until its Cancel.

With `COYPU_TEST_HOLD_INSPECT=1`, an `import.inspect` answers only once its job is cancelled, so the client's
cancel test needs no delay to be sure its Cancel comes while the inspection is busy. Without it, the
inspection answers as before.
"""

from __future__ import annotations

import asyncio

import pytest
from websockets.asyncio.client import connect

from coypu_protocol.messages import ErrorCode
from coypu_server import handlers
from coypu_server.app import serve
from test_context_changes import _three_houses
from test_job_cancel import HELLO, _ok, _reply, _send

HELD_FOR_S = 0.5  # how long the test watches the held inspection give no answer


@pytest.fixture
async def server_url():
    srv = await serve(host="127.0.0.1", port=0, allow_no_token=True)
    try:
        yield f"ws://127.0.0.1:{srv.sockets[0].getsockname()[1]}"
    finally:
        srv.close()
        await srv.wait_closed()


def _inspect(path, job_id: str | None) -> dict:
    body = {"path": str(path), "kind": "buildings"}
    return body if job_id is None else {**body, "job_id": job_id}


async def test_a_held_inspection_answers_only_when_its_job_is_cancelled(server_url, monkeypatch, tmp_path):
    monkeypatch.setenv(handlers.HOLD_INSPECT_ENV, "1")
    houses = _three_houses(tmp_path, "houses.geojson", (8.0, 9.0, 10.0))
    async with connect(server_url) as ws:
        await _ok(ws, "hello", "session.hello", HELLO)
        await _ok(ws, "new", "project.new", {"crs": "EPSG:5514"})
        await _send(ws, "inspect", "import.inspect", _inspect(houses, "held"))
        with pytest.raises(TimeoutError):
            await _reply(ws, "inspect", timeout=HELD_FOR_S)
        await _send(ws, "cancel", "job.cancel", {"job_id": "held"})
        assert (await _reply(ws, "cancel")).result == {"cancelled": True}
        inspected = await _reply(ws, "inspect", timeout=5.0)
    assert (inspected.type, inspected.error.code) == ("err", ErrorCode.CANCELLED)


async def test_without_the_seam_the_inspection_answers_at_once(server_url, monkeypatch, tmp_path):
    monkeypatch.delenv(handlers.HOLD_INSPECT_ENV, raising=False)
    houses = _three_houses(tmp_path, "houses.geojson", (8.0, 9.0, 10.0))
    async with connect(server_url) as ws:
        await _ok(ws, "hello", "session.hello", HELLO)
        await _ok(ws, "new", "project.new", {"crs": "EPSG:5514"})
        async with asyncio.timeout(10.0):
            assert (await _ok(ws, "a", "import.inspect", _inspect(houses, "free")))["counts"]
