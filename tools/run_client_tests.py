"""Runs the client's gdUnit4 suites in an isolated, per-run root (T-160).

    uv run --no-sync python ../tools/run_client_tests.py -a tests          # from backend/
    python tools/run_client_tests.py --root <scratch folder> -a tests/unit  # from the repository root

Every run gets a fresh, short root, so any number of runs can go side by side, and none of them touches the
user's folders:

- `user://` (the project's own settings and test files) goes under the root: `APPDATA` on Windows,
  `XDG_DATA_HOME` elsewhere;
- the per-user folders of the client and of the backend it spawns go under `COYPU_BUILDER_HOME`;
- `LOCALAPPDATA` is left alone, so `uv` is still found through its WinGet fallback;
- the backend's port wait is 60 s (`COYPU_BUILDER_PORT_WAIT_SEC`);
- gdUnit4's reports go to `reports` under the root (`-rd`), so runs do not share `client/reports`.

Options: `--root DIR` creates the run root inside DIR (default: the system temp folder); `--keep` keeps
the root after the run. Every other argument goes to gdUnit4's command line; `--ignoreHeadlessMode` is
added for you. A leading `--` is dropped, so `-- -a tests` works too.
The Godot binary is `$GODOT`, else `tools/godot/Godot_v4.7.2-stable_win64_console.exe`, else `godot` on PATH.

The exit code is gdUnit4's. The output is streamed as it arrives, and gdUnit4's Overall Summary is printed
again at the end, with the wall time and the root. Exit code 2 means the suite could not be started, or that
gdUnit4 ran no tests (no Overall Summary, or 0 test cases): the runner then fails rather than pass an empty
run.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Mapping, Sequence
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
CLIENT = REPO_ROOT / "client"
BUNDLED_GODOT = REPO_ROOT / "tools" / "godot" / "Godot_v4.7.2-stable_win64_console.exe"
GDUNIT_TOOL = "addons/gdUnit4/bin/GdUnitCmdTool.gd"
HEADLESS_FLAG = "--ignoreHeadlessMode"
HOME_VARIABLE = "COYPU_BUILDER_HOME"
PORT_WAIT_VARIABLE = "COYPU_BUILDER_PORT_WAIT_SEC"
PORT_WAIT_SEC = "60"
EXIT_NOT_STARTED = 2
SUMMARY_HEADER = "Overall Summary:"
ANSI_COLOUR = re.compile(r"\x1b\[[0-9;]*m")


def find_godot() -> str | None:
    override = os.environ.get("GODOT", "").strip()
    if override:
        return override
    if BUNDLED_GODOT.is_file():
        return str(BUNDLED_GODOT)
    return shutil.which("godot")


def environment_for(base: Mapping[str, str], root: Path) -> dict[str, str]:
    """The environment of one run: `user://` and the per-user folders under `root`, the port wait at 60 s."""
    env = dict(base)
    env[HOME_VARIABLE] = str(root / "home")
    env[PORT_WAIT_VARIABLE] = PORT_WAIT_SEC
    if sys.platform == "win32":
        env["APPDATA"] = str(root / "appdata")
    else:
        env["XDG_DATA_HOME"] = str(root / "xdg-data")
    return env


def gdunit_command(godot: str, gdunit_args: Sequence[str], report_dir: Path | None = None) -> list[str]:
    args = list(gdunit_args)
    if report_dir is not None:
        args += ["-rd", str(report_dir)]
    if HEADLESS_FLAG not in args:
        args.append(HEADLESS_FLAG)
    return [godot, "--headless", "--path", str(CLIENT), "-s", GDUNIT_TOOL, *args]


def make_root(parent: str | None) -> Path:
    base = Path(parent).resolve() if parent else Path(tempfile.gettempdir()).resolve()
    base.mkdir(parents=True, exist_ok=True)
    return Path(tempfile.mkdtemp(prefix="coypu-t-", dir=str(base)))


def remove_root(root: Path) -> bool:
    """Removes the run root, retrying while Godot or a backend still holds a file. True when it is gone."""
    for _ in range(5):
        shutil.rmtree(root, ignore_errors=True)
        if not root.exists():
            return True
        time.sleep(1)
    return False


def run_suite(command: Sequence[str], env: Mapping[str, str]) -> tuple[int, bytes]:
    """Runs the command with stdin closed, streams its output, and returns (exit code, all output)."""
    proc = subprocess.Popen(
        list(command),
        cwd=str(REPO_ROOT),
        env=dict(env),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    chunks: list[bytes] = []
    try:
        assert proc.stdout is not None
        for raw in proc.stdout:
            chunks.append(raw)
            sys.stdout.buffer.write(raw)
            sys.stdout.buffer.flush()
        return proc.wait(), b"".join(chunks)
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()


def _plain(raw: bytes) -> str:
    return ANSI_COLOUR.sub("", raw.decode("utf-8", errors="replace")).strip()


def overall_summary(output: bytes) -> list[str]:
    """gdUnit4's Overall Summary, its counts and the line after them, or [] when there is none.

    gdUnit4 writes the counts on the header's own line, after the colour codes, so the header is matched
    by its start and the line is returned whole."""
    lines = [_plain(raw) for raw in output.splitlines()]
    for index in range(len(lines) - 1, -1, -1):
        if lines[index].startswith(SUMMARY_HEADER):
            return [lines[index], *lines[index + 1 : index + 2]]
    return []


def test_cases(summary: Sequence[str]) -> int | None:
    """The test case count in gdUnit4's Overall Summary, or None when there is no summary."""
    match = re.search(r"(\d+) test cases", " ".join(summary))
    return int(match.group(1)) if match else None


def say(text: str) -> None:
    encoding = sys.stdout.encoding or "utf-8"
    print(text.encode(encoding, errors="replace").decode(encoding, errors="replace"), flush=True)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run the client gdUnit4 suites in an isolated per-run root.", allow_abbrev=False
    )
    parser.add_argument("--root", metavar="DIR", help="create the run root inside DIR (default: temp folder)")
    parser.add_argument("--keep", action="store_true", help="keep the run root after the run")
    options, gdunit_args = parser.parse_known_args(argv)
    if gdunit_args[:1] == ["--"]:
        gdunit_args = gdunit_args[1:]

    godot = find_godot()
    if godot is None:
        say("run_client_tests: no Godot binary; set GODOT, or run tools/install_godot.ps1")
        return EXIT_NOT_STARTED

    root = make_root(options.root)
    code = EXIT_NOT_STARTED
    output = b""
    started = time.monotonic()
    ran = False
    try:
        env = environment_for(os.environ, root)
        say(f"run_client_tests: root {root}; {HOME_VARIABLE}={env[HOME_VARIABLE]}")
        say(f"run_client_tests: {PORT_WAIT_VARIABLE}={PORT_WAIT_SEC}")
        code, output = run_suite(gdunit_command(godot, gdunit_args, root / "reports"), env)
        ran = True
    except OSError as exc:
        say(f"run_client_tests: could not start Godot: {exc}")
    finally:
        wall = time.monotonic() - started
        if options.keep:
            disposition = f"kept at {root}"
        else:
            disposition = "removed" if remove_root(root) else f"not fully removed: {root}"

    summary = overall_summary(output)
    say("run_client_tests: Overall Summary (gdUnit4)")
    for line in summary or ["no Overall Summary in the output"]:
        say(line)
    exit_code = code
    cases = test_cases(summary)
    if ran and (cases is None or cases == 0):
        say(f"run_client_tests: gdUnit4 ran no tests (exit {code}): see its output above")
        exit_code = EXIT_NOT_STARTED
    say(f"run_client_tests: exit {exit_code}, wall {wall:.1f} s, root {disposition}")
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
