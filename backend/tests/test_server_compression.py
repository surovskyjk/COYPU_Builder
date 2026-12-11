"""T-150 F10: the server turns websocket compression off, so a client that offers permessage-deflate gets no
extension.

A default websockets client offers permessage-deflate, so the handshake is the proof: the negotiated
extensions of the connection are empty. Removing `compression=None` from `coypu_server/app.py` makes the
server
accept it, and this test then fails.
"""

from __future__ import annotations

import pytest
from websockets.asyncio.client import connect

from coypu_server.app import serve


@pytest.fixture
async def server_url():
    srv = await serve(host="127.0.0.1", port=0, allow_no_token=True)
    try:
        yield f"ws://127.0.0.1:{srv.sockets[0].getsockname()[1]}"
    finally:
        srv.close()
        await srv.wait_closed()


async def test_a_client_offering_permessage_deflate_negotiates_no_extension(server_url):
    async with connect(server_url) as websocket:
        assert websocket.protocol.extensions == []
