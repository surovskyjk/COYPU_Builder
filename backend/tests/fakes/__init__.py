"""Fake external programs for the tests (T-236): `fake_blender.py` stands in for Blender and for FFmpeg.

`PREFIX` is the argv prefix that runs the fake as Blender (the runner takes a prefix, so no wrapper is
needed). `launcher` writes a small program named `blender` or `ffmpeg` that runs the fake, for the tests that
find it on `PATH` or in a folder as the user's own Blender would be found.
"""

from __future__ import annotations

import contextlib
import os
import signal
import stat
import sys
from pathlib import Path

FAKE_BLENDER = Path(__file__).with_name("fake_blender.py")
PYTHON = getattr(sys, "_base_executable", "") or sys.executable
"""The interpreter itself, not a virtual environment's launcher: on Windows that launcher runs the interpreter
as its child in a job object, which would end the fake's children with it and hide a kill that misses them."""
PREFIX = [PYTHON, "-S", str(FAKE_BLENDER)]
WINDOWS = sys.platform == "win32"


def launcher(folder: Path, name: str = "blender", version: str = "4.2.0") -> Path:
    """A program `name` in `folder` that runs the fake, whose `--version` prints `version`."""
    folder.mkdir(parents=True, exist_ok=True)
    if WINDOWS:
        path = folder / f"{name}.cmd"
        body = f'@set FAKE_BLENDER_VERSION={version}\r\n@"{PYTHON}" -S "{FAKE_BLENDER}" %*\r\n'
        path.write_bytes(body.encode("utf-8"))
        return path
    path = folder / name
    body = f'#!/bin/sh\nFAKE_BLENDER_VERSION={version} exec "{PYTHON}" -S "{FAKE_BLENDER}" "$@"\n'
    path.write_bytes(body.encode("utf-8"))
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return path


def env_with(**values: str) -> dict[str, str]:
    """The process's environment with `values` set."""
    return {**os.environ, **values}


def end_recorded(pids_file: Path) -> None:
    """Ends every process the fake recorded in `pids_file` that still runs: only the fake and the child it
    started, so a test whose cancel failed does not leave them behind for the next test."""
    from coypu_protocol.discovery import pid_alive

    if not pids_file.exists():
        return
    for pid in (int(text) for text in pids_file.read_text(encoding="ascii").split()):
        if pid_alive(pid):
            with contextlib.suppress(OSError):
                os.kill(pid, getattr(signal, "SIGKILL", signal.SIGTERM))
