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
`--silence-limit MINUTES` and `--run-limit MINUTES` set the two hang guards (T-341): no output for
`SILENCE_LIMIT_MIN` minutes, or a run of `RUN_LIMIT_MIN` minutes in all. The longest quiet test takes about a
minute, and a whole run about half an hour. When a guard strikes, the runner ends Godot and every process this
run started, says which guard it was and which test was running, and exits with `EXIT_HUNG`.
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
run. Exit code 124 (`EXIT_HUNG`) means a hang guard ended the run.
"""

from __future__ import annotations

import argparse
import os
import queue
import random
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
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
EXIT_HUNG = 124  # as `timeout` gives it; none of gdUnit4's own codes
SILENCE_LIMIT_MIN = 20.0
RUN_LIMIT_MIN = 150.0
KILL_WAIT_S = 20.0
SUMMARY_HEADER = "Overall Summary:"
ANSI_COLOUR = re.compile(r"\x1b\[[0-9;]*m")
TEST_LINE = re.compile(r"(res://\S+\.gd) > (.+?) ([A-Z]{4,})\b")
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


class SuiteHung(Exception):
    """A hang guard ended the run: the one for the whole run, or else the one for silence. `output` is what
    had been written until then."""

    def __init__(self, whole_run: bool, output: bytes) -> None:
        super().__init__()
        self.whole_run = whole_run
        self.output = output


class _WindowsJob:
    """A Windows job object. It holds a process and everything that process starts from then on, so a backend
    whose starter has ended is found too. It is made before the process, which it takes in at once."""

    def __init__(self) -> None:
        import ctypes
        from ctypes import wintypes

        api = ctypes.WinDLL("kernel32", use_last_error=True)
        api.CreateJobObjectW.argtypes = [wintypes.LPVOID, wintypes.LPCWSTR]
        api.CreateJobObjectW.restype = wintypes.HANDLE
        api.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        api.OpenProcess.restype = wintypes.HANDLE
        api.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        api.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
        api.CloseHandle.argtypes = [wintypes.HANDLE]
        self._api = api
        self._job = api.CreateJobObjectW(None, None)

    def hold(self, pid: int) -> None:
        set_quota_and_terminate = 0x0100 | 0x0001
        process = self._api.OpenProcess(set_quota_and_terminate, False, pid)
        if process:
            self._api.AssignProcessToJobObject(self._job, process)
            self._api.CloseHandle(process)

    def terminate(self) -> None:
        self._api.TerminateJobObject(self._job, EXIT_HUNG)

    def close(self) -> None:
        if self._job:
            self._api.CloseHandle(self._job)
            self._job = None


def _posix_run_pids(root_pid: int | None, home: str) -> set[int]:
    """The processes of this run: those that descend from `root_pid` (None once it has ended, since its number
    may be another's by then), and those whose environment names this run's own `COYPU_BUILDER_HOME`, which
    finds a backend whose starter has already ended (Linux)."""
    listed = subprocess.run(
        ["ps", "-A", "-o", "pid=,ppid="], capture_output=True, text=True, timeout=KILL_WAIT_S, check=False
    )
    children: dict[int, list[int]] = {}
    for line in listed.stdout.splitlines():
        pid, parent = (int(word) for word in line.split())
        children.setdefault(parent, []).append(pid)
    found: set[int] = set()
    waiting = [] if root_pid is None else [root_pid]
    while waiting:
        pid = waiting.pop()
        found.add(pid)
        waiting += children.get(pid, [])
    mark = f"{HOME_VARIABLE}={home}".encode()
    for entry in Path("/proc").glob("[0-9]*/environ") if home else ():
        try:
            if mark in entry.read_bytes().split(b"\0"):
                found.add(int(entry.parent.name))
        except OSError:  # ended meanwhile, or another user's
            continue
    return found - {os.getpid()}


def _end_run(proc: subprocess.Popen[bytes], job: _WindowsJob | None, home: str) -> None:
    """Ends Godot and every process this run started, and nothing else."""
    if sys.platform == "win32":
        if proc.poll() is None:
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                capture_output=True,
                timeout=KILL_WAIT_S,
                check=False,
            )
        if job is not None:
            job.terminate()
    else:
        for _ in range(3):  # a process may start another between the listing and its end
            alive = _posix_run_pids(proc.pid if proc.poll() is None else None, home)
            if not alive:
                break
            for pid in alive:
                try:
                    os.kill(pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            time.sleep(0.2)
    if proc.poll() is None:
        proc.kill()
    proc.wait(KILL_WAIT_S)


def run_suite(
    command: Sequence[str],
    env: Mapping[str, str],
    silence_s: float = SILENCE_LIMIT_MIN * 60.0,
    limit_s: float = RUN_LIMIT_MIN * 60.0,
) -> tuple[int, bytes]:
    """Runs the command with stdin closed, streams its output, and returns (exit code, all output). Raises
    `SuiteHung`, with the run's processes ended, after `silence_s` without output or `limit_s` in all."""
    job = _WindowsJob() if sys.platform == "win32" else None
    proc = subprocess.Popen(
        list(command),
        cwd=str(REPO_ROOT),
        env=dict(env),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    if job is not None:
        job.hold(proc.pid)
    arrived: queue.SimpleQueue[bytes] = queue.SimpleQueue()

    def read() -> None:
        assert proc.stdout is not None
        while chunk := proc.stdout.read1(65536):
            arrived.put(chunk)
        arrived.put(b"")

    chunks: list[bytes] = []
    started = last = time.monotonic()

    def left() -> float:
        return min(last + silence_s, started + limit_s) - time.monotonic()

    try:
        threading.Thread(target=read, daemon=True).start()
        try:
            while chunk := arrived.get(timeout=max(left(), 0.0)):
                last = time.monotonic()
                chunks.append(chunk)
                sys.stdout.buffer.write(chunk)
                sys.stdout.buffer.flush()
            return proc.wait(max(left(), 0.0)), b"".join(chunks)
        except (queue.Empty, subprocess.TimeoutExpired):
            _end_run(proc, job, env.get(HOME_VARIABLE, ""))
            raise SuiteHung(started + limit_s <= last + silence_s, b"".join(chunks)) from None
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
        if job is not None:
            job.close()


def running_test(output: bytes) -> str:
    """The test that had started and not ended when `output` stopped, in words."""
    last = None
    for raw in output.splitlines():
        last = TEST_LINE.search(_plain(raw)) or last
    if last is None:
        return "no test had started"
    suite, name, state = last.groups()
    if state == "STARTED":
        return f"the running test was {suite} > {name}"
    return f"no test was running; the last one was {suite} > {name} ({state})"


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


def _minutes(text: str) -> float:
    value = float(text)
    if not 0.0 < value < float("inf"):
        raise argparse.ArgumentTypeError("a limit is a positive number of minutes")
    return value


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
    parser.add_argument(
        "--silence-limit",
        type=_minutes,
        default=SILENCE_LIMIT_MIN,
        metavar="MINUTES",
        help="end the run after this long without output (default: %(default)g)",
    )
    parser.add_argument(
        "--run-limit",
        type=_minutes,
        default=RUN_LIMIT_MIN,
        metavar="MINUTES",
        help="end the run after this long in all (default: %(default)g)",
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
        code, output = run_suite(
            gdunit_command(godot, gdunit_args, root / "reports"),
            env,
            silence_s=options.silence_limit * 60.0,
            limit_s=options.run_limit * 60.0 - (time.monotonic() - started),
        )
        ran = True
    except SuiteHung as hung:
        code, output = EXIT_HUNG, hung.output
        guard = (
            f"the run was not over after {options.run_limit:g} min (--run-limit)"
            if hung.whole_run
            else f"no output for {options.silence_limit:g} min (--silence-limit)"
        )
        say(f"\nrun_client_tests: HUNG: {guard}; {running_test(output)}. Godot and its backends were ended.")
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
