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
- the proxy variables point at a closed loopback port, loopback excepted (`BLOCKED_PROXY`), so a backend
  the client starts reaches no host but loopback (T-242);
- the interface is English whatever the machine's language (`--language en`), since the suites compare
  English texts; a test of another language sets the locale itself and restores it (T-307);
- gdUnit4's reports go to `reports` under the root (`-rd`), so runs do not share `client/reports`.

Options: `--root DIR` creates the run root inside DIR (default: the system temp folder); `--keep` keeps
the root after the run. `--order default|reverse|shuffle` sets the order of the suites given with `-a`:
`default` (the default) leaves gdUnit4's order; `reverse` runs the suite files in reverse path order;
`shuffle` runs them in a seeded random order, `--seed N` naming the seed (one is drawn and printed when it
is not given). The suites are listed by their `test_*.gd` files, sorted by path, before the order is applied.
`--fail-fast` restores gdUnit4's default of ending a suite file at its first failed case: by default every
case of a file runs and is reported (`-c`), so one failure does not hide the others (F111).
Every other argument goes to gdUnit4's command line; `--ignoreHeadlessMode` is added for you. A leading
`--` is dropped, so `-- -a tests` works too.
The Godot binary is `$GODOT`, else `tools/godot/Godot_v4.7.2-stable_win64_console.exe`, else `godot` on PATH.

When the suites include `tests/integration/test_vr_markup_bcf.gd` (T-239), the runner first builds T-231 A's
`kralupy_smoke` recipe twice into the run root, by the CLI through `uv run`, each build with a deadline of
`BUILD_DEADLINE_S`, and names their folder in `COYPU_TEST_SMOKE_PROJECTS`. A build that fails or runs out
of time is reported and leaves the variable unset, so that suite fails and says why.

When the suites include `tests/integration/test_scenario_1_review.gd` (T-241 B), the runner first writes
scenario 1's built project into the run root with `tools/write_scenario_1_sample.py`, through `uv run`, with a
deadline of `SCENARIO_1_DEADLINE_S`, and names its folder in `COYPU_TEST_SCENARIO_1`. A run that does not
select that suite builds nothing. A failure is reported as the smoke builds' is.

The exit code is gdUnit4's. The output is streamed as it arrives, and gdUnit4's Overall Summary is printed
again at the end, with the wall time and the root. Exit code 2 means the suite could not be started, or that
gdUnit4 ran no tests (no Overall Summary, or 0 test cases): the runner then fails rather than pass an empty
run.
"""

from __future__ import annotations

import argparse
import os
import random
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
CONTINUE_FLAG = "-c"
LANGUAGE = "en"
ADD_FLAGS = ("-a", "--add")
SUITE_PATTERN = "test_*.gd"
ORDERS = ("default", "reverse", "shuffle")
HOME_VARIABLE = "COYPU_BUILDER_HOME"
PORT_WAIT_VARIABLE = "COYPU_BUILDER_PORT_WAIT_SEC"
PORT_WAIT_SEC = "60"
BLOCKED_PROXY = "http://127.0.0.1:9"
PROXY_VARIABLES = ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy")
NO_PROXY_VARIABLES = ("NO_PROXY", "no_proxy")
LOOPBACK_HOSTS = "localhost,127.0.0.1,::1"
EXIT_NOT_STARTED = 2
SUMMARY_HEADER = "Overall Summary:"
ANSI_COLOUR = re.compile(r"\x1b\[[0-9;]*m")
BACKEND = REPO_ROOT / "backend"
SMOKE_RECIPE = BACKEND / "tests" / "fixtures" / "recipes" / "kralupy_smoke" / "recipe.yaml"
SMOKE_SUITE = "tests/integration/test_vr_markup_bcf.gd"
SMOKE_VARIABLE = "COYPU_TEST_SMOKE_PROJECTS"
SMOKE_PROJECTS = ("kralupy_smoke_a.coypub", "kralupy_smoke_b.coypub")
SMOKE_TIME = "2026-12-15T10:00:00Z"
BUILD_DEADLINE_S = 300
SCENARIO_1_SUITE = "tests/integration/test_scenario_1_review.gd"
SCENARIO_1_VARIABLE = "COYPU_TEST_SCENARIO_1"
SCENARIO_1_SCRIPT = REPO_ROOT / "tools" / "write_scenario_1_sample.py"
SCENARIO_1_FOLDER = "scenario_1"
SCENARIO_1_DEADLINE_S = 1200  # the hang guard of the assembly and the build, unscaled


def find_godot() -> str | None:
    override = os.environ.get("GODOT", "").strip()
    if override:
        return override
    if BUNDLED_GODOT.is_file():
        return str(BUNDLED_GODOT)
    return shutil.which("godot")


def environment_for(base: Mapping[str, str], root: Path) -> dict[str, str]:
    """The environment of one run: `user://` and the per-user folders under `root`, the port wait at 60 s,
    and the proxies at `BLOCKED_PROXY` but for loopback."""
    env = dict(base)
    env[HOME_VARIABLE] = str(root / "home")
    env[PORT_WAIT_VARIABLE] = PORT_WAIT_SEC
    env.update(dict.fromkeys(PROXY_VARIABLES, BLOCKED_PROXY))
    env.update(dict.fromkeys(NO_PROXY_VARIABLES, LOOPBACK_HOSTS))
    if sys.platform == "win32":
        env["APPDATA"] = str(root / "appdata")
    else:
        env["XDG_DATA_HOME"] = str(root / "xdg-data")
    return env


def suite_files(directory: str, client: Path | None = None) -> list[str]:
    """The `test_*.gd` files under `directory` (a path relative to the client folder), as client-relative
    paths, sorted by path. gdUnit4 runs a file's cases in its own order, so the files are the unit of
    ordering."""
    client = CLIENT if client is None else client
    return sorted(path.relative_to(client).as_posix() for path in (client / directory).rglob(SUITE_PATTERN))


def ordered_suites(additions: Sequence[str], order: str, seed: int, client: Path | None = None) -> list[str]:
    """The suites the `-a` values name, in the order asked for. A directory is expanded to its suite files;
    a file stands for itself. `reverse` reverses the sorted list; `shuffle` permutes it with
    `random.Random(seed)`, so one seed gives one order every time; `default` keeps the list as it was
    written."""
    client = CLIENT if client is None else client
    files: list[str] = []
    for item in additions:
        if (client / item).is_dir():
            files.extend(suite_files(item, client))
        else:
            files.append(item)
    if order == "reverse":
        files.reverse()
    elif order == "shuffle":
        random.Random(seed).shuffle(files)
    return files


def arguments_in_order(
    gdunit_args: Sequence[str], order: str, seed: int, client: Path | None = None
) -> list[str]:
    """`gdunit_args` with its `-a` suites in the order asked for. The other arguments keep their places, and
    the suites come after them. With `default`, or with no `-a`, the arguments come back unchanged."""
    if order == "default":
        return list(gdunit_args)
    others: list[str] = []
    additions: list[str] = []
    args = list(gdunit_args)
    index = 0
    while index < len(args):
        if args[index] in ADD_FLAGS and index + 1 < len(args):
            additions.append(args[index + 1])
            index += 2
            continue
        others.append(args[index])
        index += 1
    if not additions:
        return list(gdunit_args)
    for name in ordered_suites(additions, order, seed, client):
        others += ["-a", name]
    return others


def gdunit_command(godot: str, gdunit_args: Sequence[str], report_dir: Path | None = None) -> list[str]:
    args = list(gdunit_args)
    if report_dir is not None:
        args += ["-rd", str(report_dir)]
    if HEADLESS_FLAG not in args:
        args.append(HEADLESS_FLAG)
    return [godot, "--headless", "--language", LANGUAGE, "--path", str(CLIENT), "-s", GDUNIT_TOOL, *args]


def selects_suite(gdunit_args: Sequence[str], suite_path: str, client: Path | None = None) -> bool:
    """Whether the suites the `-a` values name include `suite_path` (client-relative): the file itself, or a
    directory that holds it."""
    client = CLIENT if client is None else client
    suite = (client / suite_path).resolve()
    args = list(gdunit_args)
    for index, arg in enumerate(args[:-1]):
        if arg not in ADD_FLAGS:
            continue
        named = (client / args[index + 1]).resolve()
        if named == suite or (named.is_dir() and suite.is_relative_to(named)):
            return True
    return False


def needs_smoke_projects(gdunit_args: Sequence[str], client: Path | None = None) -> bool:
    """Whether the suites the `-a` values name include the one that opens the `kralupy_smoke` builds."""
    return selects_suite(gdunit_args, SMOKE_SUITE, client)


def needs_scenario_1(gdunit_args: Sequence[str], client: Path | None = None) -> bool:
    """Whether the suites the `-a` values name include the one that reviews scenario 1's built project."""
    return selects_suite(gdunit_args, SCENARIO_1_SUITE, client)


def find_uv() -> str | None:
    """`uv` on PATH, else its WinGet link (CLAUDE.md)."""
    found = shutil.which("uv")
    if found:
        return found
    local = os.environ.get("LOCALAPPDATA", "")
    link = Path(local) / "Microsoft" / "WinGet" / "Links" / "uv.exe" if local else None
    return str(link) if link is not None and link.is_file() else None


def build_smoke_projects(root: Path, env: Mapping[str, str]) -> tuple[Path | None, str]:
    """Builds the `kralupy_smoke` recipe twice under `root`, by the CLI through `uv run`, each build with a
    deadline. Returns the folder and "", or None and why it failed."""
    uv = find_uv()
    if uv is None:
        return None, "no uv to build the kralupy_smoke projects with"
    folder = root / "smoke"
    folder.mkdir(parents=True, exist_ok=True)
    for name in SMOKE_PROJECTS:
        command = [
            uv,
            "run",
            "--no-sync",
            "--project",
            str(BACKEND),
            "coypu-builder-backend",
            "build",
            str(SMOKE_RECIPE),
            "-o",
            str(folder / name),
            "--time",
            SMOKE_TIME,
            "--force",
        ]
        try:
            done = subprocess.run(
                command,
                cwd=str(BACKEND),
                env=dict(env),
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=BUILD_DEADLINE_S,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return None, f"the build of {name} ran past its {BUILD_DEADLINE_S} s deadline"
        except OSError as exc:
            return None, f"the build of {name} could not start: {exc}"
        if done.returncode != 0:
            tail = done.stderr.decode("utf-8", errors="replace").strip().splitlines()[-3:]
            return None, f"the build of {name} exited {done.returncode}: {' / '.join(tail)}"
    return folder, ""


def build_scenario_1(root: Path, env: Mapping[str, str]) -> tuple[Path | None, str]:
    """Writes scenario 1's built project under `root` with `tools/write_scenario_1_sample.py`, through
    `uv run`, with a deadline. Returns the folder and "", or None and why it failed."""
    uv = find_uv()
    if uv is None:
        return None, "no uv to build scenario 1 with"
    folder = root / SCENARIO_1_FOLDER
    command = [
        uv,
        "run",
        "--no-sync",
        "--project",
        str(BACKEND),
        "python",
        "-X",
        "utf8",
        str(SCENARIO_1_SCRIPT),
        str(folder),
    ]
    try:
        done = subprocess.run(
            command,
            cwd=str(BACKEND),
            env=dict(env),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=SCENARIO_1_DEADLINE_S,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return None, f"the build of scenario 1 ran past its {SCENARIO_1_DEADLINE_S} s deadline"
    except OSError as exc:
        return None, f"the build of scenario 1 could not start: {exc}"
    if done.returncode != 0:
        tail = done.stderr.decode("utf-8", errors="replace").strip().splitlines()[-3:]
        return None, f"the build of scenario 1 exited {done.returncode}: {' / '.join(tail)}"
    return folder, ""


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
    parser.add_argument(
        "--order", choices=ORDERS, default="default", help="the order of the suites given with -a"
    )
    parser.add_argument("--seed", type=int, default=None, help="the seed of --order shuffle")
    parser.add_argument(
        "--fail-fast", action="store_true", help="end a suite file at its first failed case, as gdUnit4 does"
    )
    options, gdunit_args = parser.parse_known_args(argv)
    if gdunit_args[:1] == ["--"]:
        gdunit_args = gdunit_args[1:]

    godot = find_godot()
    if godot is None:
        say("run_client_tests: no Godot binary; set GODOT, or run tools/install_godot.ps1")
        return EXIT_NOT_STARTED

    seed = options.seed if options.seed is not None else random.randrange(2**32)
    if options.order != "default":
        gdunit_args = arguments_in_order(gdunit_args, options.order, seed)
        suites = sum(1 for arg in gdunit_args if arg in ADD_FLAGS)
        say(
            f"run_client_tests: order {options.order}, {suites} suite files"
            + (f", seed {seed}" if options.order == "shuffle" else "")
        )
    if not options.fail_fast and CONTINUE_FLAG not in gdunit_args:
        gdunit_args = [*gdunit_args, CONTINUE_FLAG]

    root = make_root(options.root)
    code = EXIT_NOT_STARTED
    output = b""
    started = time.monotonic()
    ran = False
    try:
        env = environment_for(os.environ, root)
        say(f"run_client_tests: root {root}; {HOME_VARIABLE}={env[HOME_VARIABLE]}")
        say(f"run_client_tests: {PORT_WAIT_VARIABLE}={PORT_WAIT_SEC}")
        if needs_smoke_projects(gdunit_args):
            built = time.monotonic()
            folder, failure = build_smoke_projects(root, env)
            if folder is None:
                say(f"run_client_tests: {failure}; {SMOKE_VARIABLE} is not set")
            else:
                env[SMOKE_VARIABLE] = str(folder)
                say(f"run_client_tests: {SMOKE_VARIABLE}={folder} ({time.monotonic() - built:.1f} s)")
        if needs_scenario_1(gdunit_args):
            built = time.monotonic()
            folder, failure = build_scenario_1(root, env)
            if folder is None:
                say(f"run_client_tests: {failure}; {SCENARIO_1_VARIABLE} is not set")
            else:
                env[SCENARIO_1_VARIABLE] = str(folder)
                say(f"run_client_tests: {SCENARIO_1_VARIABLE}={folder} ({time.monotonic() - built:.1f} s)")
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
