"""The client test runner, `tools/run_client_tests.py` (T-160).

One fresh root per run, the per-user folders and `user://` under it, `LOCALAPPDATA` untouched, a 60 s port
wait, gdUnit4's exit code, and the root removed unless `--keep`. Godot itself is replaced by a fake, so these
tests run without it; one test runs the real process starter against a stub child that prints its environment.
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

RUNNER_PATH = Path(__file__).resolve().parents[2] / "tools" / "run_client_tests.py"


def _load_runner():
    spec = importlib.util.spec_from_file_location("run_client_tests", RUNNER_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


runner = _load_runner()
REAL_BUILD = runner.build_smoke_projects


@pytest.fixture(autouse=True)
def _no_smoke_builds(monkeypatch, tmp_path):
    """A run whose suites include the markup suite would build the kralupy_smoke projects (T-239): here the
    build is a fake that records its calls and answers a folder, unless a test replaces it."""
    builds: list = []

    def fake(root, env):
        builds.append(root)
        return tmp_path / "smoke-fake", ""

    monkeypatch.setattr(runner, "build_smoke_projects", fake)
    return builds


REAL_SCENARIO_BUILD = runner.build_scenario_1


@pytest.fixture(autouse=True)
def _no_scenario_builds(monkeypatch, tmp_path):
    """A run whose suites include the scenario 1 review would build scenario 1 (T-241 B): here the build is a
    fake that records its calls and answers a folder, unless a test replaces it."""
    builds: list = []

    def fake(root, env):
        builds.append(root)
        return tmp_path / "scenario-fake", ""

    monkeypatch.setattr(runner, "build_scenario_1", fake)
    return builds


BASE_ENV = {
    "PATH": "/usr/bin",
    "LOCALAPPDATA": "/real/local",
    "APPDATA": "/real/roaming",
    "XDG_DATA_HOME": "/real/xdg",
    "HOME": "/real/home",
}

SUMMARY_OUTPUT = (
    b"Statistics:\n 4 test cases | 0 errors | 0 failures | 0 flaky | 0 skipped | 0 orphans |\n"
    b"\x1b[38;2;30;144;255mOverall Summary:\x1b[0m\n"
    b" 4 test cases | 0 errors | 0 failures | 0 flaky | 0 skipped | 0 orphans |\n"
    b"Exit code: 0\n"
)


def test_the_windows_run_points_user_data_and_the_home_under_the_root(monkeypatch, tmp_path):
    monkeypatch.setattr(runner.sys, "platform", "win32")
    env = runner.environment_for(BASE_ENV, tmp_path)
    assert env["APPDATA"] == str(tmp_path / "appdata")
    assert env["COYPU_BUILDER_HOME"] == str(tmp_path / "home")
    assert env["COYPU_BUILDER_PORT_WAIT_SEC"] == "60"


def test_the_posix_run_points_user_data_under_the_root(monkeypatch, tmp_path):
    monkeypatch.setattr(runner.sys, "platform", "linux")
    env = runner.environment_for(BASE_ENV, tmp_path)
    assert env["XDG_DATA_HOME"] == str(tmp_path / "xdg-data")
    assert env["APPDATA"] == "/real/roaming"
    assert env["COYPU_BUILDER_HOME"] == str(tmp_path / "home")


@pytest.mark.parametrize("platform", ["win32", "linux"])
def test_local_app_data_and_the_rest_of_the_environment_are_left_alone(monkeypatch, tmp_path, platform):
    monkeypatch.setattr(runner.sys, "platform", platform)
    env = runner.environment_for(BASE_ENV, tmp_path)
    assert env["LOCALAPPDATA"] == "/real/local"
    assert env["PATH"] == "/usr/bin"
    assert env["HOME"] == "/real/home"
    assert BASE_ENV["APPDATA"] == "/real/roaming"  # the base mapping is not changed


def test_the_godot_process_reaches_no_host_but_loopback(tmp_path):
    # T-242: the backends the client starts inherit these, so none of them fetches from a real service. A
    # proxy of the caller's own is replaced, not kept.
    base = {**BASE_ENV, "HTTPS_PROXY": "http://proxy.example:8080", "NO_PROXY": "*"}
    env = runner.environment_for(base, tmp_path)
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
        assert env[name] == "http://127.0.0.1:9", name
    for name in ("NO_PROXY", "no_proxy"):
        assert env[name].split(",") == ["localhost", "127.0.0.1", "::1"], name


def test_the_gdunit_command_adds_the_headless_flag_once(tmp_path):
    command = runner.gdunit_command("godot", ["-a", "tests/unit"])
    assert command[:8] == [
        "godot",
        "--headless",
        "--language",
        "en",
        "--path",
        str(runner.CLIENT),
        "-s",
        runner.GDUNIT_TOOL,
    ]
    assert command[8:] == ["-a", "tests/unit", "--ignoreHeadlessMode"]
    again = runner.gdunit_command("godot", ["-a", "tests", "--ignoreHeadlessMode"])
    assert again.count("--ignoreHeadlessMode") == 1


def test_the_gdunit_reports_go_to_the_given_folder_under_the_root(tmp_path):
    command = runner.gdunit_command("godot", ["-a", "tests"], tmp_path / "reports")
    assert command[-3:] == ["-rd", str(tmp_path / "reports"), "--ignoreHeadlessMode"]


def test_a_run_points_gdunit_reports_under_its_own_root(monkeypatch, tmp_path):
    monkeypatch.setenv("GODOT", "fake-godot")
    calls: list = []
    monkeypatch.setattr(runner, "run_suite", _fake_suite(calls, 0))
    runner.main(["--keep", "--root", str(tmp_path), "-a", "tests"])
    command, env = calls[0]
    report_dir = Path(command[command.index("-rd") + 1])
    assert report_dir == Path(env["COYPU_BUILDER_HOME"]).parent / "reports"
    runner.remove_root(report_dir.parent)


def test_the_overall_summary_is_read_past_its_colour_codes():
    assert runner.overall_summary(SUMMARY_OUTPUT) == [
        "Overall Summary:",
        "4 test cases | 0 errors | 0 failures | 0 flaky | 0 skipped | 0 orphans |",
    ]
    assert runner.overall_summary(b"no summary here\n") == []


def test_the_summary_on_the_header_line_is_read_whole():
    output = (
        b"\x1b[38;2;30;144;255mOverall Summary:\x1b[0m\x1b[38;2;255;255;255m 40 test cases | 0 errors | "
        b"0 failures | 0 flaky | 0 skipped | 0 orphans |\x1b[0m\n"
        b"\x1b[38;2;233;150;122mExecuted test suites: (3/3)\x1b[0m\n"
    )
    assert runner.overall_summary(output) == [
        "Overall Summary: 40 test cases | 0 errors | 0 failures | 0 flaky | 0 skipped | 0 orphans |",
        "Executed test suites: (3/3)",
    ]


def test_a_fresh_root_is_short_and_unique_under_the_parent(tmp_path):
    first = runner.make_root(str(tmp_path))
    second = runner.make_root(str(tmp_path))
    assert first != second
    assert first.parent == tmp_path and first.name.startswith("coypu-t-")
    assert len(str(first)) < len(str(tmp_path)) + 24
    assert runner.remove_root(first) and not first.exists()
    assert runner.remove_root(second)


def test_no_godot_binary_exits_with_the_not_started_code(monkeypatch, capsys):
    monkeypatch.setenv("GODOT", "")
    monkeypatch.setattr(runner, "BUNDLED_GODOT", Path("/no/such/godot"))
    monkeypatch.setattr(runner.shutil, "which", lambda name: None)
    assert runner.main([]) == runner.EXIT_NOT_STARTED
    assert "no Godot binary" in capsys.readouterr().out


def _fake_suite(calls, code, output=SUMMARY_OUTPUT):
    def fake(command, env, **guards):
        calls.append((list(command), dict(env)))
        return code, output

    return fake


def test_the_run_returns_gdunits_exit_code_and_removes_its_root(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("GODOT", "fake-godot")
    calls: list = []
    monkeypatch.setattr(runner, "run_suite", _fake_suite(calls, 0))
    assert runner.main(["--root", str(tmp_path), "-a", "tests"]) == 0
    command, env = calls[0]
    assert command[0] == "fake-godot" and "-a" in command and command[-1] == "--ignoreHeadlessMode"
    root = Path(env["COYPU_BUILDER_HOME"]).parent
    assert root.parent == tmp_path and root.name.startswith("coypu-t-")
    assert not root.exists()
    out = capsys.readouterr().out
    assert "Overall Summary:" in out and "exit 0" in out and "removed" in out


def test_a_failing_suite_gives_its_exit_code(monkeypatch, tmp_path):
    monkeypatch.setenv("GODOT", "fake-godot")
    calls: list = []
    monkeypatch.setattr(runner, "run_suite", _fake_suite(calls, 1, b"Overall Summary:\n 1 test cases\n"))
    assert runner.main(["--root", str(tmp_path), "-a", "tests/unit"]) == 1


def test_keep_leaves_the_root_in_place(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("GODOT", "fake-godot")
    calls: list = []
    monkeypatch.setattr(runner, "run_suite", _fake_suite(calls, 0))
    assert runner.main(["--keep", "--root", str(tmp_path), "-a", "tests"]) == 0
    root = Path(calls[0][1]["COYPU_BUILDER_HOME"]).parent
    assert root.is_dir()
    assert "kept at" in capsys.readouterr().out
    runner.remove_root(root)


def test_the_port_wait_and_the_folders_reach_the_suite_environment(monkeypatch, tmp_path):
    monkeypatch.setenv("GODOT", "fake-godot")
    calls: list = []
    monkeypatch.setattr(runner, "run_suite", _fake_suite(calls, 0))
    runner.main(["--keep", "--root", str(tmp_path), "-a", "tests"])
    env = calls[0][1]
    assert env["COYPU_BUILDER_PORT_WAIT_SEC"] == "60"
    assert env["COYPU_BUILDER_HOME"].startswith(str(tmp_path))
    assert env.get("LOCALAPPDATA") == os.environ.get("LOCALAPPDATA")
    runner.remove_root(Path(env["COYPU_BUILDER_HOME"]).parent)


def test_a_godot_that_cannot_start_gives_the_not_started_code(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("GODOT", "fake-godot")

    def refuse(command, env, **guards):
        raise OSError("no such file")

    monkeypatch.setattr(runner, "run_suite", refuse)
    assert runner.main(["--root", str(tmp_path), "-a", "tests"]) == runner.EXIT_NOT_STARTED
    assert "could not start Godot" in capsys.readouterr().out
    assert not any(tmp_path.iterdir())


def test_no_summary_means_gdunit_ran_no_tests_and_the_run_fails(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("GODOT", "fake-godot")
    calls: list = []
    monkeypatch.setattr(runner, "run_suite", _fake_suite(calls, 0, b"Usage: GdUnitCmdTool [options]\n"))
    assert runner.main(["--root", str(tmp_path), "--", "--no-such-flag"]) == runner.EXIT_NOT_STARTED
    assert "gdUnit4 ran no tests (exit 0)" in capsys.readouterr().out


@pytest.mark.parametrize("code", [0, 100])
def test_a_summary_with_zero_cases_means_no_tests_ran_whatever_gdunit_returned(monkeypatch, tmp_path, code):
    monkeypatch.setenv("GODOT", "fake-godot")
    calls: list = []
    zero = b"Overall Summary: 0 test cases | 0 errors | 0 failures | 0 flaky | 0 skipped | 0 orphans |\n"
    monkeypatch.setattr(runner, "run_suite", _fake_suite(calls, code, zero))
    assert runner.main(["--root", str(tmp_path), "-a", "tests/unit"]) == runner.EXIT_NOT_STARTED


def test_a_leading_double_dash_is_dropped_before_gdunit(monkeypatch, tmp_path):
    monkeypatch.setenv("GODOT", "fake-godot")
    calls: list = []
    monkeypatch.setattr(runner, "run_suite", _fake_suite(calls, 0))
    runner.main(["--root", str(tmp_path), "--", "-a", "tests/unit"])
    command = calls[0][0]
    assert "--" not in command
    assert command[8:10] == ["-a", "tests/unit"]


def test_a_gdunit_failure_with_cases_passes_its_exit_code_through(monkeypatch, tmp_path):
    monkeypatch.setenv("GODOT", "fake-godot")
    calls: list = []
    failed = b"Overall Summary: 4 test cases | 0 errors | 2 failures | 0 flaky | 0 skipped | 0 orphans |\n"
    monkeypatch.setattr(runner, "run_suite", _fake_suite(calls, 100, failed))
    assert runner.main(["--root", str(tmp_path), "-a", "tests/unit"]) == 100


STUB_CHILD = """import json, os
keys = ("COYPU_BUILDER_HOME", "APPDATA", "XDG_DATA_HOME", "COYPU_BUILDER_PORT_WAIT_SEC")
print(json.dumps({key: os.environ.get(key) for key in keys}))
"""


def test_the_real_run_suite_hands_the_run_environment_to_its_child(tmp_path):
    # Not faked: a real child process reports the environment it was started with. Dropping `env=` from the
    # Popen call would give it the test's own environment, whose COYPU_BUILDER_HOME is the session's, not
    # the root's.
    stub = tmp_path / "stub_child.py"
    stub.write_bytes(STUB_CHILD.encode("utf-8"))
    root = tmp_path / "root"
    code, output = runner.run_suite([sys.executable, str(stub)], runner.environment_for(os.environ, root))
    assert code == 0
    seen = json.loads(output.decode("utf-8").strip().splitlines()[-1])
    assert seen["COYPU_BUILDER_HOME"] == str(root / "home")
    assert seen["COYPU_BUILDER_PORT_WAIT_SEC"] == "60"
    if sys.platform == "win32":
        assert seen["APPDATA"] == str(root / "appdata")
    else:
        assert seen["XDG_DATA_HOME"] == str(root / "xdg-data")


# The hang guards (T-341). The stand-in for Godot colours its lines as gdUnit4 does, starts a "backend" that
# starts another, and then says nothing, or never stops talking.
STUB_HANGS = """import os, subprocess, sys, time
sleeper = "import subprocess, sys, time; "
sleeper += "p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)']); "
sleeper += "print(p.pid, flush=True); time.sleep(120)"
backend = subprocess.Popen([sys.executable, "-c", sleeper], stdout=subprocess.PIPE, text=True)
grandchild = int(backend.stdout.readline())
print("PIDS", os.getpid(), backend.pid, grandchild, flush=True)
def line(name, state):
    grey, white, end = "\\x1b[38;2;128;128;128m", "\\x1b[38;2;250;235;215m", "\\x1b[0m"
    suite = "res://tests/unit/test_alpha.gd"
    green = "\\x1b[38;2;34;139;34m"
    print(f"  {white}{suite}{end}{grey} > {end}{white}{name}{end}{green} {state}{end}", flush=True)
line("test_one", "STARTED")
line("test_one", "PASSED")
line("test_two", "STARTED")
if sys.argv[1] == "orphan":
    backend.kill()
    os._exit(0)  # Godot is gone, and the grandchild still holds its output open
while True:
    time.sleep(0.05)
    if sys.argv[1] == "talks":
        print("still here", flush=True)
"""


def _is_alive(pid: int) -> bool:
    if sys.platform == "win32":
        listed = subprocess.run(
            ["tasklist", "/FI", f"PID eq {pid}", "/NH", "/FO", "CSV"],
            capture_output=True,
            text=True,
            check=False,
        )
        return f'"{pid}"' in listed.stdout
    state = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True, check=False)
    return state.stdout.strip()[:1] not in ("", "Z")


def _hung_run(tmp_path, monkeypatch, capsysbinary, how: str, *limits: str) -> tuple[int, str]:
    stub = tmp_path / "stub_godot.py"
    stub.write_bytes(STUB_HANGS.encode("utf-8"))
    monkeypatch.setenv("GODOT", "fake-godot")
    monkeypatch.setattr(runner, "gdunit_command", lambda *_: [sys.executable, str(stub), how])
    bystander = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
    try:
        code = runner.main(["--root", str(tmp_path / "runs"), *limits, "-a", "tests/unit"])
        assert bystander.poll() is None, "a process of another's was ended"
    finally:
        bystander.kill()
        bystander.wait()
    out = capsysbinary.readouterr().out.decode("utf-8")
    pids = [int(word) for word in out.split("PIDS ")[1].splitlines()[0].split()]
    assert len(pids) == 3
    until = time.monotonic() + 10.0
    while any(_is_alive(pid) for pid in pids) and time.monotonic() < until:
        time.sleep(0.1)
    assert [pid for pid in pids if _is_alive(pid)] == []
    assert not any((tmp_path / "runs").iterdir())
    return code, out


@pytest.mark.parametrize("how", ["silent", "orphan"])
def test_a_silent_run_is_ended_with_its_backends_and_names_its_test(monkeypatch, tmp_path, capsysbinary, how):
    code, out = _hung_run(tmp_path, monkeypatch, capsysbinary, how, "--silence-limit", "0.1")
    assert code == runner.EXIT_HUNG != 0
    assert "HUNG: no output for 0.1 min (--silence-limit)" in out
    assert "the running test was res://tests/unit/test_alpha.gd > test_two." in out
    assert "ran no tests" not in out


def test_a_run_that_never_ends_is_ended_though_it_talks(monkeypatch, tmp_path, capsysbinary):
    code, out = _hung_run(tmp_path, monkeypatch, capsysbinary, "talks", "--run-limit", "0.1")
    assert code == runner.EXIT_HUNG
    assert "HUNG: the run was not over after 0.1 min (--run-limit)" in out
    assert "the running test was res://tests/unit/test_alpha.gd > test_two." in out


def test_the_guards_are_twenty_and_a_hundred_and_fifty_minutes_by_default(monkeypatch, tmp_path):
    monkeypatch.setenv("GODOT", "fake-godot")
    seen: dict = {}

    def fake(command, env, **guards):
        seen.update(guards, command=command)
        return 0, SUMMARY_OUTPUT

    monkeypatch.setattr(runner, "run_suite", fake)
    assert runner.main(["--root", str(tmp_path), "-a", "tests/unit"]) == 0
    assert seen["silence_s"] == 1200.0
    assert 8900.0 < seen["limit_s"] <= 9000.0
    assert not any("limit" in part for part in seen["command"])


def test_the_running_test_is_told_from_the_last_one():
    started = b"\x1b[1m  res://tests/a.gd\x1b[0m > test_x:1 (2, 3) \x1b[32mSTARTED\x1b[0m\n"
    assert runner.running_test(started) == "the running test was res://tests/a.gd > test_x:1 (2, 3)"
    ended = started + started.replace(b"STARTED", b"FAILED") + b"Report: res://tests/a.gd\n"
    assert runner.running_test(ended) == (
        "no test was running; the last one was res://tests/a.gd > test_x:1 (2, 3) (FAILED)"
    )
    assert runner.running_test(b"Godot Engine\n") == "no test had started"


@pytest.mark.parametrize("value", ["0", "-1", "inf", "nan"])
def test_a_limit_that_is_no_limit_is_refused(value):
    with pytest.raises(SystemExit):
        runner.main([f"--silence-limit={value}", "-a", "tests/unit"])


def test_the_runner_file_is_lf_only():
    assert b"\r\n" not in RUNNER_PATH.read_bytes()


def _client_tree(root: Path) -> Path:
    """A client folder: three suite files, a helper that is no suite, and a file that is not `test_*.gd`."""
    for name in ("tests/unit/test_alpha.gd", "tests/unit/test_beta.gd", "tests/integration/test_gamma.gd"):
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_bytes(b"extends GdUnitTestSuite\n")
    (root / "tests/helpers").mkdir(parents=True)
    (root / "tests/helpers/helper.gd").write_bytes(b"extends RefCounted\n")
    (root / "tests/unit/notes.txt").write_bytes(b"not a suite\n")
    return root


def test_the_suite_files_are_the_test_files_sorted_by_path(tmp_path):
    client = _client_tree(tmp_path)
    assert runner.suite_files("tests", client) == [
        "tests/integration/test_gamma.gd",
        "tests/unit/test_alpha.gd",
        "tests/unit/test_beta.gd",
    ]


def test_reverse_order_runs_the_suite_files_in_reverse_path_order(tmp_path):
    client = _client_tree(tmp_path)
    assert runner.ordered_suites(["tests"], "reverse", 0, client) == [
        "tests/unit/test_beta.gd",
        "tests/unit/test_alpha.gd",
        "tests/integration/test_gamma.gd",
    ]


def test_default_order_keeps_the_directory_as_gdunit_lists_it(tmp_path):
    client = _client_tree(tmp_path)
    args = ["-a", "tests", "-c"]
    assert runner.arguments_in_order(args, "default", 0, client) == args


def test_a_shuffle_with_one_seed_gives_one_order_twice(tmp_path):
    client = _client_tree(tmp_path)
    for name in range(4, 14):
        (client / f"tests/unit/test_extra_{name}.gd").write_bytes(b"extends GdUnitTestSuite\n")
    first = runner.ordered_suites(["tests"], "shuffle", 20261215, client)
    second = runner.ordered_suites(["tests"], "shuffle", 20261215, client)
    assert first == second
    assert sorted(first) == runner.suite_files("tests", client)
    assert first != runner.suite_files("tests", client)
    assert runner.ordered_suites(["tests"], "shuffle", 7, client) != first


def test_order_applies_to_a_file_given_by_name_and_to_directories_together(tmp_path):
    client = _client_tree(tmp_path)
    args = [
        "-i",
        "tests/unit/test_beta.gd:skipped",
        "-a",
        "tests/unit",
        "-a",
        "tests/integration/test_gamma.gd",
    ]
    assert runner.arguments_in_order(args, "reverse", 0, client) == [
        "-i",
        "tests/unit/test_beta.gd:skipped",
        "-a",
        "tests/integration/test_gamma.gd",
        "-a",
        "tests/unit/test_beta.gd",
        "-a",
        "tests/unit/test_alpha.gd",
    ]


def test_order_without_suites_leaves_the_arguments_alone(tmp_path):
    client = _client_tree(tmp_path)
    assert runner.arguments_in_order(["-i", "x"], "reverse", 0, client) == ["-i", "x"]


def test_the_reverse_order_reaches_gdunit_and_the_run_names_it(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("GODOT", "fake-godot")
    monkeypatch.setattr(runner, "CLIENT", _client_tree(tmp_path / "client"))
    calls: list = []
    monkeypatch.setattr(runner, "run_suite", _fake_suite(calls, 0))
    assert runner.main(["--root", str(tmp_path / "run"), "--order", "reverse", "-a", "tests"]) == 0
    command = calls[0][0]
    added = [command[index + 1] for index, arg in enumerate(command) if arg == "-a"]
    assert added == [
        "tests/unit/test_beta.gd",
        "tests/unit/test_alpha.gd",
        "tests/integration/test_gamma.gd",
    ]
    assert "run_client_tests: order reverse, 3 suite files" in capsys.readouterr().out


def test_a_shuffle_without_a_seed_prints_the_seed_it_drew(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("GODOT", "fake-godot")
    monkeypatch.setattr(runner, "CLIENT", _client_tree(tmp_path / "client"))
    calls: list = []
    monkeypatch.setattr(runner, "run_suite", _fake_suite(calls, 0))
    runner.main(["--root", str(tmp_path / "run"), "--order", "shuffle", "-a", "tests"])
    assert "run_client_tests: order shuffle, 3 suite files, seed " in capsys.readouterr().out


def test_a_failing_case_does_not_end_its_file_by_default(monkeypatch, tmp_path):
    monkeypatch.setenv("GODOT", "fake-godot")
    calls: list = []
    monkeypatch.setattr(runner, "run_suite", _fake_suite(calls, 0))
    runner.main(["--root", str(tmp_path), "-a", "tests/unit"])
    command = calls[0][0]
    assert "-c" in command and command[-1] == "--ignoreHeadlessMode"


def test_fail_fast_restores_gdunits_default_of_ending_a_file_at_its_first_failure(monkeypatch, tmp_path):
    monkeypatch.setenv("GODOT", "fake-godot")
    calls: list = []
    monkeypatch.setattr(runner, "run_suite", _fake_suite(calls, 0))
    runner.main(["--root", str(tmp_path), "--fail-fast", "-a", "tests/unit"])
    assert "-c" not in calls[0][0]


def test_an_unknown_order_is_refused(tmp_path):
    with pytest.raises(SystemExit):
        runner.main(["--root", str(tmp_path), "--order", "sideways", "-a", "tests"])


# --- T-239: the kralupy_smoke builds ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("args", "needed"),
    [
        (["-a", "tests"], True),
        (["-a", "tests/integration"], True),
        (["-a", "tests/integration/test_vr_markup_bcf.gd"], True),
        (["-a", "tests/unit"], False),
        (["-a", "tests/integration/test_review_live.gd"], False),
        (["-c"], False),
    ],
)
def test_the_smoke_builds_are_needed_only_for_the_markup_suite(args, needed):
    assert runner.needs_smoke_projects(args) is needed


def test_a_run_of_the_markup_suite_names_the_built_projects(monkeypatch, tmp_path, _no_smoke_builds, capsys):
    monkeypatch.setenv("GODOT", "fake-godot")
    calls: list = []
    monkeypatch.setattr(runner, "run_suite", _fake_suite(calls, 0))
    assert runner.main(["--root", str(tmp_path / "run"), "-a", "tests/integration"]) == 0
    assert len(_no_smoke_builds) == 1
    assert calls[0][1][runner.SMOKE_VARIABLE] == str(tmp_path / "smoke-fake")
    assert f"{runner.SMOKE_VARIABLE}=" in capsys.readouterr().out


def test_a_run_without_the_markup_suite_builds_nothing(monkeypatch, tmp_path, _no_smoke_builds):
    monkeypatch.setenv("GODOT", "fake-godot")
    calls: list = []
    monkeypatch.setattr(runner, "run_suite", _fake_suite(calls, 0))
    runner.main(["--root", str(tmp_path / "run"), "-a", "tests/unit"])
    assert _no_smoke_builds == []
    assert runner.SMOKE_VARIABLE not in calls[0][1]


def test_a_failed_build_leaves_the_variable_unset_and_says_why(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("GODOT", "fake-godot")
    monkeypatch.delenv(runner.SMOKE_VARIABLE, raising=False)
    monkeypatch.setattr(runner, "build_smoke_projects", lambda root, env: (None, "the build of a exited 1"))
    calls: list = []
    monkeypatch.setattr(runner, "run_suite", _fake_suite(calls, 0))
    runner.main(["--root", str(tmp_path / "run"), "-a", "tests"])
    assert runner.SMOKE_VARIABLE not in calls[0][1]
    assert "the build of a exited 1" in capsys.readouterr().out


class _Done:
    def __init__(self, code: int, stderr: bytes = b"") -> None:
        self.returncode = code
        self.stderr = stderr


def test_the_builds_run_the_cli_through_uv_with_a_deadline(monkeypatch, tmp_path):
    commands: list = []

    def fake_run(command, **kwargs):
        commands.append((command, kwargs))
        return _Done(0)

    monkeypatch.setattr(runner.subprocess, "run", fake_run)
    monkeypatch.setattr(runner, "find_uv", lambda: "uv-here")
    folder, failure = REAL_BUILD(tmp_path, {"PATH": "/usr/bin"})
    assert failure == ""
    assert folder == tmp_path / "smoke"
    assert len(commands) == len(runner.SMOKE_PROJECTS) == 2
    for (command, kwargs), name in zip(commands, runner.SMOKE_PROJECTS, strict=True):
        assert command[:3] == ["uv-here", "run", "--no-sync"]
        assert command[command.index("coypu-builder-backend") + 1] == "build"
        assert command[command.index("-o") + 1] == str(tmp_path / "smoke" / name)
        assert str(runner.SMOKE_RECIPE) in command
        assert kwargs["timeout"] == runner.BUILD_DEADLINE_S


def test_a_build_past_its_deadline_or_failing_is_reported(monkeypatch, tmp_path):
    monkeypatch.setattr(runner, "find_uv", lambda: "uv-here")

    def late(command, **kwargs):
        raise runner.subprocess.TimeoutExpired(command, kwargs["timeout"])

    monkeypatch.setattr(runner.subprocess, "run", late)
    folder, failure = REAL_BUILD(tmp_path, {})
    assert folder is None and "deadline" in failure
    monkeypatch.setattr(runner.subprocess, "run", lambda command, **kwargs: _Done(1, b"step 1/9\nboom"))
    folder, failure = REAL_BUILD(tmp_path, {})
    assert folder is None and "exited 1" in failure and "boom" in failure
    monkeypatch.setattr(runner, "find_uv", lambda: None)
    assert REAL_BUILD(tmp_path, {})[0] is None


# --- T-241 B: scenario 1's built project ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("args", "needed"),
    [
        (["-a", "tests"], True),
        (["-a", "tests/integration"], True),
        (["-a", "tests/integration/test_scenario_1_review.gd"], True),
        (["-a", "tests/unit"], False),
        (["-a", "tests/integration/test_vr_markup_bcf.gd"], False),
        (["-c"], False),
    ],
)
def test_the_scenario_build_is_needed_only_for_the_scenario_review(args, needed):
    assert runner.needs_scenario_1(args) is needed


def test_a_run_of_the_scenario_review_names_the_built_folder(
    monkeypatch, tmp_path, _no_scenario_builds, capsys
):
    monkeypatch.setenv("GODOT", "fake-godot")
    calls: list = []
    monkeypatch.setattr(runner, "run_suite", _fake_suite(calls, 0))
    args = ["--root", str(tmp_path / "run"), "-a", "tests/integration/test_scenario_1_review.gd"]
    assert runner.main(args) == 0
    assert len(_no_scenario_builds) == 1
    assert calls[0][1][runner.SCENARIO_1_VARIABLE] == str(tmp_path / "scenario-fake")
    assert f"{runner.SCENARIO_1_VARIABLE}=" in capsys.readouterr().out


def test_a_run_without_the_scenario_review_builds_no_scenario(
    monkeypatch, tmp_path, _no_scenario_builds, _no_smoke_builds
):
    monkeypatch.setenv("GODOT", "fake-godot")
    monkeypatch.delenv(runner.SCENARIO_1_VARIABLE, raising=False)
    calls: list = []
    monkeypatch.setattr(runner, "run_suite", _fake_suite(calls, 0))
    runner.main(["--root", str(tmp_path / "run"), "-a", "tests/integration/test_vr_markup_bcf.gd"])
    assert _no_scenario_builds == []
    assert len(_no_smoke_builds) == 1
    assert runner.SCENARIO_1_VARIABLE not in calls[0][1]


def test_a_failed_scenario_build_leaves_the_variable_unset_and_says_why(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("GODOT", "fake-godot")
    monkeypatch.delenv(runner.SCENARIO_1_VARIABLE, raising=False)
    monkeypatch.setattr(
        runner, "build_scenario_1", lambda root, env: (None, "the build of scenario 1 exited 1")
    )
    calls: list = []
    monkeypatch.setattr(runner, "run_suite", _fake_suite(calls, 0))
    runner.main(["--root", str(tmp_path / "run"), "-a", "tests"])
    assert runner.SCENARIO_1_VARIABLE not in calls[0][1]
    assert "the build of scenario 1 exited 1" in capsys.readouterr().out


def test_the_scenario_build_runs_the_sample_writer_through_uv_with_a_deadline(monkeypatch, tmp_path):
    commands: list = []

    def fake_run(command, **kwargs):
        commands.append((command, kwargs))
        return _Done(0)

    monkeypatch.setattr(runner.subprocess, "run", fake_run)
    monkeypatch.setattr(runner, "find_uv", lambda: "uv-here")
    folder, failure = REAL_SCENARIO_BUILD(tmp_path, {"PATH": "/usr/bin"})
    assert failure == ""
    assert folder == tmp_path / runner.SCENARIO_1_FOLDER
    assert len(commands) == 1
    command, kwargs = commands[0]
    assert command[:3] == ["uv-here", "run", "--no-sync"]
    assert command[-2:] == [str(runner.SCENARIO_1_SCRIPT), str(tmp_path / runner.SCENARIO_1_FOLDER)]
    assert runner.SCENARIO_1_SCRIPT.is_file()
    assert kwargs["timeout"] == runner.SCENARIO_1_DEADLINE_S
    assert kwargs["env"] == {"PATH": "/usr/bin"}


def test_a_scenario_build_past_its_deadline_or_failing_is_reported(monkeypatch, tmp_path):
    monkeypatch.setattr(runner, "find_uv", lambda: "uv-here")

    def late(command, **kwargs):
        raise runner.subprocess.TimeoutExpired(command, kwargs["timeout"])

    monkeypatch.setattr(runner.subprocess, "run", late)
    folder, failure = REAL_SCENARIO_BUILD(tmp_path, {})
    assert folder is None and "deadline" in failure
    monkeypatch.setattr(runner.subprocess, "run", lambda command, **kwargs: _Done(1, b"assembled\nboom"))
    folder, failure = REAL_SCENARIO_BUILD(tmp_path, {})
    assert folder is None and "exited 1" in failure and "boom" in failure
    monkeypatch.setattr(runner, "find_uv", lambda: None)
    assert REAL_SCENARIO_BUILD(tmp_path, {})[0] is None
