"""A default test run reaches no host but loopback (T-242 A).

An open re-reads a source of an online provider from its service (F58), so a test without a synthetic service
could fetch real data. The conftest installs this guard for the whole session unless the run selects the
`network` marker, and lifts it for a test marked `network`:

- the proxy variables point at a closed loopback port, and `NO_PROXY` names the loopback hosts, in
  `os.environ`, so the CLI subprocesses a test starts fail to reach any other host too;
- `socket.getaddrinfo`, `socket.socket.connect`, `socket.socket.connect_ex` and the event loops'
  `sock_connect` refuse a host that is not loopback with `NetworkBlocked`, an `OSError` that names the marker.

`getaddrinfo` also lets through no host and the unspecified addresses, which a server binds to.

A process started under the guard, such as a worker of `pytest -n`, inherits the blocked proxies. So the guard
leaves the values it replaced in `SAVED_VARIABLE`, and the guard of such a process puts those back (T-400).
"""

from __future__ import annotations

import asyncio.proactor_events
import asyncio.selector_events
import ipaddress
import json
import os
import socket
from contextlib import contextmanager
from typing import Final

BLOCKED_PROXY: Final = "http://127.0.0.1:9"
PROXY_VARIABLES: Final = ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy")
NO_PROXY_VARIABLES: Final = ("NO_PROXY", "no_proxy")
SAVED_VARIABLE: Final = "COYPU_TEST_PROXIES_BEFORE_GUARD"
LOOPBACK_HOSTS: Final = ("localhost", "127.0.0.1", "::1")
_UNSPECIFIED: Final = ("", "0.0.0.0", "::")
_LOOPS: Final = (asyncio.proactor_events.BaseProactorEventLoop, asyncio.selector_events.BaseSelectorEventLoop)
_INHERITED: Final = object()


class NetworkBlocked(OSError):
    pass


def proxy_environment() -> dict[str, str]:
    env = dict.fromkeys(PROXY_VARIABLES, BLOCKED_PROXY)
    env.update(dict.fromkeys(NO_PROXY_VARIABLES, ",".join(LOOPBACK_HOSTS)))
    return env


def is_loopback(host: object) -> bool:
    if isinstance(host, (bytes, bytearray)):
        host = bytes(host).decode("ascii", "replace")
    if not isinstance(host, str):
        return False
    name = host.strip("[]").rstrip(".").lower()
    if name == "localhost" or name.endswith(".localhost"):
        return True
    try:
        address = ipaddress.ip_address(name.split("%", 1)[0])
    except ValueError:
        return False
    mapped = getattr(address, "ipv4_mapped", None)
    return address.is_loopback or (mapped is not None and mapped.is_loopback)


def _refuse(host: object) -> NetworkBlocked:
    return NetworkBlocked(
        f"a test run reaches no host but loopback, and {host!r} is not: mark the test with the `network` "
        "marker and run it with -m network"
    )


def _check_address(address: object) -> None:
    if isinstance(address, tuple) and address:
        if not is_loopback(address[0]):
            raise _refuse(address[0])
    elif not isinstance(address, (str, bytes)):
        raise _refuse(address)


class NetworkGuard:
    def __init__(self) -> None:
        self.active = False
        self._saved_env: dict[str, str | None] = {}
        self._saved: list[tuple[object, str, object]] = []

    def install(self) -> None:
        if self.active:
            return
        inherited = os.environ.get(SAVED_VARIABLE)
        if inherited is None:
            names = (*PROXY_VARIABLES, *NO_PROXY_VARIABLES)
            self._saved_env = {name: os.environ.get(name) for name in names}
            os.environ[SAVED_VARIABLE] = json.dumps(self._saved_env)
        else:
            self._saved_env = json.loads(inherited)
        os.environ.update(proxy_environment())
        getaddrinfo = socket.getaddrinfo
        connect = socket.socket.connect
        connect_ex = socket.socket.connect_ex

        def guarded_getaddrinfo(host, *args, **kwargs):
            if host is not None and not is_loopback(host) and host not in _UNSPECIFIED:
                raise _refuse(host)
            return getaddrinfo(host, *args, **kwargs)

        def guarded_connect(sock, address):
            _check_address(address)
            return connect(sock, address)

        def guarded_connect_ex(sock, address):
            _check_address(address)
            return connect_ex(sock, address)

        self._patch(socket, "getaddrinfo", guarded_getaddrinfo)
        self._patch(socket.socket, "connect", guarded_connect)
        self._patch(socket.socket, "connect_ex", guarded_connect_ex)
        for loop in _LOOPS:
            sock_connect = loop.sock_connect

            async def guarded_sock_connect(self_, sock, address, _original=sock_connect):
                _check_address(address)
                return await _original(self_, sock, address)

            self._patch(loop, "sock_connect", guarded_sock_connect)
        self.active = True

    def remove(self) -> None:
        if not self.active:
            return
        for owner, name, original in reversed(self._saved):
            if original is _INHERITED:
                delattr(owner, name)
            else:
                setattr(owner, name, original)
        self._saved.clear()
        for name, value in self._saved_env.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
        os.environ.pop(SAVED_VARIABLE, None)
        self.active = False

    @contextmanager
    def lifted(self):
        if not self.active:
            yield
            return
        self.remove()
        try:
            yield
        finally:
            self.install()

    def _patch(self, owner: object, name: str, value: object) -> None:
        self._saved.append((owner, name, vars(owner).get(name, _INHERITED)))
        setattr(owner, name, value)
