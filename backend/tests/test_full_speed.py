"""The backend asks Windows not to slow it down (T-400, F703)."""

from __future__ import annotations

import subprocess
import sys

import pytest

from coypu_server import full_speed

# Asks in a process of its own, so that the test run keeps its own state, and reads back what Windows holds.
_ASK_AND_READ = """
import ctypes
from ctypes import wintypes
from coypu_server.full_speed import keep_full_speed
done = keep_full_speed()
state = (wintypes.ULONG * 3)(1, 0, 0)
kernel32 = ctypes.WinDLL("kernel32")
kernel32.GetCurrentProcess.restype = wintypes.HANDLE
kernel32.GetProcessInformation.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD)
read = kernel32.GetProcessInformation(kernel32.GetCurrentProcess(), 4, state, ctypes.sizeof(state))
print(done, bool(read), state[1] & 1, state[2] & 1)
"""


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has the request")
def test_other_systems_have_nothing_to_ask():
    assert full_speed.keep_full_speed() is False


@pytest.mark.skipif(sys.platform != "win32", reason="only Windows slows a process without a window down")
def test_windows_agrees_to_full_speed():
    shown = subprocess.run(
        [sys.executable, "-c", _ASK_AND_READ], capture_output=True, text=True, timeout=60, check=True
    )
    done, *read_back = shown.stdout.split()
    assert done == "True", shown.stderr
    if sys.getwindowsversion().build >= 22621:  # an older Windows takes the request and cannot be asked
        assert read_back == ["True", "1", "0"]


def test_serve_asks_before_it_starts(monkeypatch):
    from coypu_cli import __main__ as cli

    asked = []
    monkeypatch.setattr(full_speed, "keep_full_speed", lambda: asked.append(True))

    def started(coroutine, *args, **kwargs):
        coroutine.close()
        assert asked == [True]
        asked.append("served")

    monkeypatch.setattr(cli.asyncio, "run", started)
    cli.main(["serve", "--port", "0"])
    assert asked == [True, "served"]
