"""T-201: the start-up path loads no feature-only module, and the pings after READY stay quick.

ADR 0012 keeps the heavy dependencies out of `import coypu_server.app`. The module names are checked in a
fresh process, so the check does not depend on machine load. The warm-up (`coypu_server.warm_up`) loads them
after READY; the ping test shows that it does not hold up `session.ping` while it runs.
"""

from __future__ import annotations

import json
import logging
import statistics
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace

import pytest
from websockets.sync.client import connect as sync_connect

from backend_process import close_backend, finish_backend, redact, spawn_backend, stop_cleanly
from coypu_protocol import PROTOCOL_VERSION
from coypu_protocol.codec import decode_frame, encode_frame
from coypu_protocol.messages import Envelope
from coypu_server import warm_up

FEATURE_ONLY = (
    "networkx",
    "scipy",
    "numpy.testing",
    "numpy.f2py",
    "ezdxf",
    "ifcopenshell",
    "rasterio",
    "owslib",
    "urllib.request",
    "matplotlib",
    "pydoc",
    "pyproj",
    "ruamel",
    "jsonschema",
    "coypu_io_gis.jobs",
)
BACKEND_DEADLINE_S = 120.0  # a backend that has not reported READY by then is killed: a failure, not a wait
IO_DEADLINE_S = 20.0  # each websocket open and receive
PINGS = 20
PING_GAP_S = 0.1  # 20 pings with this gap span the first 2 s after READY
PING_MEDIAN_LIMIT_S = 0.1
PING_SHARE = 0.9  # at least this share of the pings is answered within PING_MEDIAN_LIMIT_S
TOKEN = "t" * 43  # a throwaway value; the backend under test generates its own token

_PROBE = """
import json, sys
import coypu_server.app
names = json.loads(sys.argv[1])
print(json.dumps([n for n in names if any(m == n or m.startswith(n + ".") for m in sys.modules)]))
"""


@pytest.fixture
def runtime_root(tmp_path, monkeypatch) -> Iterator[Path]:
    monkeypatch.delenv("COYPU_BUILDER_HOME", raising=False)
    for name in ("LOCALAPPDATA", "XDG_RUNTIME_DIR", "HOME", "USERPROFILE"):
        monkeypatch.setenv(name, str(tmp_path))
    yield tmp_path


def test_the_start_up_path_loads_no_feature_only_module():
    result = subprocess.run(
        [sys.executable, "-c", _PROBE, json.dumps(FEATURE_ONLY)],
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    loaded = json.loads(result.stdout.strip().splitlines()[-1])
    assert loaded == [], f"the start-up path loaded {loaded}; move each import to its first use (ADR 0012)"


def test_pings_during_the_warm_up_are_answered_quickly(runtime_root):
    proc = spawn_backend(runtime_root)
    guard = threading.Timer(BACKEND_DEADLINE_S, proc.kill)  # a hang ends the backend, and the read fails
    guard.start()
    token = TOKEN
    try:
        started = json.loads(proc.stdout.readline())  # READY: the warm-up starts once this line is out
        token = started["token"]
        url = f"ws://127.0.0.1:{started['port']}"
        latencies: list[float] = []
        with sync_connect(url, open_timeout=IO_DEADLINE_S) as ws:
            hello = Envelope(
                v=PROTOCOL_VERSION,
                id="hello",
                type="req",
                method="session.hello",
                params={"client": "pytest", "client_version": "0", "token": token},
            )
            ws.send(encode_frame(hello))
            reply, _tail = decode_frame(ws.recv(timeout=IO_DEADLINE_S))
            assert reply.type == "res", redact(str(reply.error), (token,))
            for index in range(PINGS):
                ping = Envelope(v=PROTOCOL_VERSION, id=f"p{index}", type="req", method="session.ping")
                sent = time.perf_counter()
                ws.send(encode_frame(ping))
                reply, _tail = decode_frame(ws.recv(timeout=IO_DEADLINE_S))
                latencies.append(time.perf_counter() - sent)
                assert reply.type == "res", redact(str(reply.error), (token,))
                time.sleep(PING_GAP_S)
        quick = sum(1 for latency in latencies if latency <= PING_MEDIAN_LIMIT_S)
        median = statistics.median(latencies)
        assert median <= PING_MEDIAN_LIMIT_S, f"median ping {median:.3f} s: {latencies}"
        assert quick >= PING_SHARE * PINGS, f"{quick} of {PINGS} pings within 0.1 s: {latencies}"
    finally:
        guard.cancel()
        stop_cleanly(proc)
        code = finish_backend(proc, secrets=(token, TOKEN))
        assert code == 0
        close_backend(proc)


# --- the warm-up, in process --------------------------------------------------------------------------------


def test_the_warm_up_imports_what_the_frame_paths_reach_first_and_the_catalogue_last(monkeypatch):
    loaded: list[str] = []
    monkeypatch.setattr(warm_up, "importlib", SimpleNamespace(import_module=loaded.append))
    monkeypatch.setattr(warm_up.placement_catalogue, "builtin", lambda: loaded.append("items"))
    monkeypatch.setattr(warm_up.crs_search, "catalogue", lambda: loaded.append("catalogue"))
    warm_up.load()
    assert loaded[:5] == ["scipy.special", "pyproj.database", "pyproj.enums", "ruamel.yaml", "jsonschema"]
    assert loaded[-1] == "catalogue"
    assert loaded[:-1] == [*warm_up.MODULES, "items"]


def test_the_warm_up_starts_one_thread_only(monkeypatch):
    started: list[object] = []

    class FakeThread:
        def __init__(self, **kwargs: object) -> None:
            started.append(kwargs)

        def start(self) -> None:
            pass

    monkeypatch.setattr(warm_up, "_started", False)
    monkeypatch.setattr(warm_up, "threading", SimpleNamespace(Thread=FakeThread))
    warm_up.start(lambda: None)
    warm_up.start(lambda: None)
    assert len(started) == 1
    assert started[0]["name"] == "coypu-warm-up"


def test_a_failed_warm_up_is_logged_and_not_raised(caplog):
    def broken() -> None:
        raise ImportError("a deferred module is missing")

    with caplog.at_level(logging.WARNING, logger="coypu_builder.warm_up"):
        warm_up._run(broken)
    assert "the start-up warm-up failed: ImportError" in caplog.text


def test_the_warm_up_hands_the_interpreter_over_often_and_puts_the_interval_back():
    # F448: seconds of YAML in a thread held each preview for the interpreter's 5 ms at every hand-over
    before = sys.getswitchinterval()
    seen: list[float] = []

    def broken() -> None:
        seen.append(sys.getswitchinterval())
        raise ImportError("a deferred module is missing")

    warm_up._run(lambda: seen.append(sys.getswitchinterval()))
    assert sys.getswitchinterval() == pytest.approx(before)
    warm_up._run(broken)
    assert seen == pytest.approx([warm_up.SWITCH_INTERVAL_S] * 2)
    assert warm_up.SWITCH_INTERVAL_S < before
    assert sys.getswitchinterval() == pytest.approx(before)
