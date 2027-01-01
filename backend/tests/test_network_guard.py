"""A default run reaches no host but loopback (T-242 A, `network_guard`).

192.0.2.1 is TEST-NET-1 (RFC 5737), which no host answers, so a connect that the guard misses fails by a
timeout rather than by reaching anything; each such attempt has a short timeout.
"""

from __future__ import annotations

import asyncio
import os
import socket
import subprocess
import sys

import pytest

from network_guard import (
    BLOCKED_PROXY,
    NO_PROXY_VARIABLES,
    PROXY_VARIABLES,
    NetworkBlocked,
    NetworkGuard,
    is_loopback,
)

TEST_NET = "192.0.2.1"
PUBLIC_HOST = "example.com"


def test_a_default_run_sets_the_proxies_for_its_subprocesses_too():
    for name in PROXY_VARIABLES:
        assert os.environ.get(name) == BLOCKED_PROXY, name
    for name in NO_PROXY_VARIABLES:
        assert os.environ.get(name, "").split(",") == ["localhost", "127.0.0.1", "::1"], name
    shown = subprocess.run(
        [sys.executable, "-c", "import os; print(os.environ['HTTPS_PROXY'], os.environ['NO_PROXY'])"],
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )
    assert shown.stdout.split() == [BLOCKED_PROXY, "localhost,127.0.0.1,::1"]


def test_a_connect_to_a_host_that_is_not_loopback_is_refused():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(2.0)
        with pytest.raises(NetworkBlocked, match="`network` marker"):
            sock.connect((TEST_NET, 80))
        with pytest.raises(NetworkBlocked, match="`network` marker"):
            sock.connect_ex((TEST_NET, 80))
    with pytest.raises(OSError, match="`network` marker"):
        socket.create_connection((TEST_NET, 80), timeout=2.0)


def test_a_lookup_of_a_public_host_is_refused():
    with pytest.raises(NetworkBlocked, match="`network` marker"):
        socket.getaddrinfo(PUBLIC_HOST, 443)
    with pytest.raises(OSError, match="`network` marker"):
        socket.create_connection((PUBLIC_HOST, 443), timeout=2.0)


def test_an_event_loop_connect_to_a_host_that_is_not_loopback_is_refused():
    async def attempt() -> None:
        await asyncio.wait_for(asyncio.open_connection(TEST_NET, 80), timeout=2.0)

    with pytest.raises(NetworkBlocked, match="`network` marker"):
        asyncio.run(attempt())


def test_loopback_still_connects():
    with socket.create_server(("127.0.0.1", 0)) as server:
        port = server.getsockname()[1]
        with socket.create_connection(("127.0.0.1", port), timeout=5.0):
            pass
        with socket.create_connection(("localhost", port), timeout=5.0):
            pass

    async def round_trip() -> bytes:
        async def echo(reader, writer):
            writer.write(await reader.readexactly(4))
            await writer.drain()
            writer.close()

        server = await asyncio.start_server(echo, "127.0.0.1", 0)
        async with server:
            port = server.sockets[0].getsockname()[1]
            reader, writer = await asyncio.wait_for(asyncio.open_connection("127.0.0.1", port), 5.0)
            writer.write(b"ping")
            await writer.drain()
            answer = await asyncio.wait_for(reader.readexactly(4), 5.0)
            writer.close()
            return answer

    assert asyncio.run(round_trip()) == b"ping"


@pytest.mark.parametrize(
    ("host", "loopback"),
    [
        ("localhost", True),
        ("LOCALHOST.", True),
        ("127.0.0.1", True),
        ("127.5.6.7", True),
        ("::1", True),
        ("[::1]", True),
        ("::ffff:127.0.0.1", True),
        (b"127.0.0.1", True),
        ("192.0.2.1", False),
        ("example.com", False),
        ("localhost.example.com", False),
        ("0.0.0.0", False),
        (None, False),
    ],
)
def test_the_loopback_hosts(host, loopback):
    assert is_loopback(host) is loopback


def test_the_guard_is_lifted_for_a_network_test_and_put_back(network_guard):
    assert network_guard.active
    guarded = socket.getaddrinfo
    with network_guard.lifted():
        assert not network_guard.active
        assert socket.getaddrinfo is not guarded
        assert "connect" not in vars(socket.socket)
        assert os.environ.get("HTTPS_PROXY") != BLOCKED_PROXY
    assert network_guard.active
    with pytest.raises(NetworkBlocked):
        socket.getaddrinfo(PUBLIC_HOST, 443)
    assert os.environ["HTTPS_PROXY"] == BLOCKED_PROXY


def test_a_guard_under_a_guard_puts_back_what_was_there_before_the_first(network_guard):
    """A worker of `pytest -n` inherits the environment of a process whose guard is on (T-400)."""
    with network_guard.lifted(), pytest.MonkeyPatch.context() as patch:
        patch.setenv("HTTPS_PROXY", "http://127.0.0.1:3128")
        patch.delenv("HTTP_PROXY", raising=False)
        first, worker = NetworkGuard(), NetworkGuard()
        first.install()
        try:
            worker.install()
            try:
                for _ in range(2):
                    with worker.lifted():
                        assert os.environ["HTTPS_PROXY"] == "http://127.0.0.1:3128"
                        assert "HTTP_PROXY" not in os.environ
                    assert os.environ["HTTPS_PROXY"] == BLOCKED_PROXY
            finally:
                worker.remove()
        finally:
            first.remove()
