"""T-254 item 12 (F289): the CLI writes UTF-8 to a stdout or a stderr that is a file or a pipe, for every
command, so `inspect`'s arrow no longer ends the run with a `UnicodeEncodeError` on a legacy code page. The
subprocess runs without `PYTHONUTF8` or `PYTHONIOENCODING`, and under a deadline."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
KRALUPY = BACKEND / "tests" / "fixtures" / "kralupy" / "kralupy_neratovice_092.xml"
DEADLINE_S = 120


def _plain_env() -> dict[str, str]:
    return {k: v for k, v in os.environ.items() if k not in ("PYTHONUTF8", "PYTHONIOENCODING")}


def test_inspect_writes_its_arrow_as_utf8_to_a_pipe():
    done = subprocess.run(
        [sys.executable, "-m", "coypu_cli", "inspect", str(KRALUPY)],
        capture_output=True,
        timeout=DEADLINE_S,
        check=False,
        cwd=BACKEND,
        env=_plain_env(),
    )
    assert done.returncode == 0, done.stderr.decode("utf-8", errors="replace")
    text = done.stdout.decode("utf-8")
    assert "station 0.000 \u2192 18184.972 m" in text


def test_stderr_is_utf8_too():
    """argparse names an unknown command on stderr: the arrow in it arrives as UTF-8, not escaped."""
    done = subprocess.run(
        [sys.executable, "-m", "coypu_cli", "no\u2192such"],
        capture_output=True,
        timeout=DEADLINE_S,
        check=False,
        cwd=BACKEND,
        env=_plain_env(),
    )
    assert done.returncode == 2
    assert "no\u2192such" in done.stderr.decode("utf-8"), done.stderr
