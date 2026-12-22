"""T-256, contract 3 and acceptance 6: `tools/run_dev.ps1` parses, refuses a `-Screen` that is not a whole
number before it starts anything, and passes a screen index to Godot as the engine argument `--screen`. The
script itself is never run: each test runs a copy in its own folder, with `-DryRun` or with an argument it
refuses, and `COYPU_BUILDER_HOME` pointing into that folder, so no window opens and nothing outside it is
touched.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "tools" / "run_dev.ps1"
DEADLINE_S = 60.0

pytestmark = pytest.mark.skipif(
    sys.platform != "win32", reason="run_dev.ps1 is the Windows development script"
)


def _powershell() -> str:
    found = shutil.which("powershell") or shutil.which("pwsh")
    if found is None:
        pytest.skip("no PowerShell on this machine")
    return found


def _run(tmp_path: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """A copy of the script run from `tmp_path/tools`, with the app's home under `tmp_path/home`."""
    tools = tmp_path / "tools"
    tools.mkdir(exist_ok=True)
    shutil.copyfile(SCRIPT, tools / "run_dev.ps1")
    env = {**os.environ, "COYPU_BUILDER_HOME": str(tmp_path / "home")}
    command = [_powershell(), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass"]
    return subprocess.run(
        [*command, "-File", str(tools / "run_dev.ps1"), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        cwd=tmp_path,
        timeout=DEADLINE_S,
        check=False,
    )


def test_the_script_parses():
    path = str(SCRIPT).replace("'", "''")
    check = (
        "$e = $null; $t = $null; "
        f"[System.Management.Automation.Language.Parser]::ParseFile('{path}', [ref]$t, [ref]$e) | Out-Null; "
        "$e | ForEach-Object { $_.Message }; exit $e.Count"
    )
    result = subprocess.run(
        [_powershell(), "-NoProfile", "-NonInteractive", "-Command", check],
        capture_output=True,
        text=True,
        timeout=DEADLINE_S,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("screen", ["x", "-1", "1.5", "two", "1 2"])
def test_a_screen_that_is_not_a_whole_number_stops_before_anything_starts(tmp_path, screen):
    result = _run(tmp_path, "-Screen", screen)
    assert result.returncode == 2, result.stdout + result.stderr
    assert "-Screen takes the index of a screen" in result.stderr
    assert "nothing was started" in result.stderr
    assert "Starting backend" not in result.stdout
    assert not (tmp_path / "home").exists(), "a refused run created the app's folders"


def test_a_screen_index_goes_to_godot_as_an_engine_argument_with_the_backend_hidden(tmp_path):
    result = _run(tmp_path, "-Screen", "1", "-DryRun")
    assert result.returncode == 0, result.stdout + result.stderr
    (godot,) = [line for line in result.stdout.splitlines() if line.startswith("godot: ")]
    engine, _, user = godot.partition(" -- ")
    assert "--screen 1" in engine
    assert "--attach" in user and "--screen" not in user
    (log,) = [line for line in result.stdout.splitlines() if line.startswith("backend log: ")]
    folder = Path(log.removeprefix("backend log: "))
    assert folder.parent == tmp_path / "home" / "logs"
    assert re.fullmatch(r"run_dev-backend-\d{8}-\d{6}\.log", folder.name)
    assert "--exit-with-parent" in result.stdout
    assert not (tmp_path / "home").exists(), "a dry run created the app's folders"


def test_the_editor_takes_the_screen_too_and_no_screen_adds_none(tmp_path):
    editor = _run(tmp_path, "-Screen", "0", "-Editor", "-NoBackend", "-DryRun")
    assert editor.returncode == 0, editor.stdout + editor.stderr
    assert "--screen 0 --editor" in editor.stdout
    assert "backend" not in editor.stdout
    plain = _run(tmp_path, "-DryRun")
    assert plain.returncode == 0, plain.stdout + plain.stderr
    assert "--screen" not in plain.stdout
