"""Scenario 1's built project for the client test and the captures,
tools/write_scenario_1_sample.py (T-241 B).

The CLI's build is faked here: the tests check the command it is given (the scenario's recipe, the default
seed, the scenario's `--time`), its deadline, the failures it reports, and that an output folder inside the
repository is refused. The real build runs in the client run that selects the scenario's suite.
"""

from __future__ import annotations

import importlib.util
import subprocess
from pathlib import Path
from types import ModuleType

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def sample() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "write_scenario_1_sample", REPO_ROOT / "tools" / "write_scenario_1_sample.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _done(code: int, stderr: bytes = b"") -> subprocess.CompletedProcess[bytes]:
    return subprocess.CompletedProcess(args=[], returncode=code, stdout=b"", stderr=stderr)


def test_the_build_is_the_clis_with_the_scenarios_time_and_a_deadline(sample, tmp_path):
    calls: list = []

    def run(command, **kwargs):
        calls.append((command, kwargs))
        return _done(0)

    project = sample.write(tmp_path, run=run)
    assert project == tmp_path / "scenario_1.coypub"
    assert (tmp_path / "scenario_1" / "recipe.yaml").is_file()
    assert len(calls) == 1
    command, kwargs = calls[0]
    assert command[1:6] == ["-X", "utf8", "-m", "coypu_cli", "build"]
    assert Path(command[6]) == tmp_path / "scenario_1" / "recipe.yaml"
    assert command[command.index("-o") + 1] == str(project)
    assert command[command.index("--time") + 1] == "2026-12-19T12:00:00"
    assert "--id-seed" not in command
    assert kwargs["timeout"] == sample.BUILD_DEADLINE_S
    assert Path(kwargs["cwd"]) == REPO_ROOT / "backend"


def test_a_failed_or_late_build_is_reported(sample, tmp_path):
    with pytest.raises(sample.BuildFailed, match="exited 3: .*the last line"):
        sample.write(tmp_path, run=lambda command, **kwargs: _done(3, b"first\nthe last line"))

    def late(command, **kwargs):
        raise subprocess.TimeoutExpired(command, kwargs["timeout"])

    with pytest.raises(sample.BuildFailed, match="deadline"):
        sample.write(tmp_path / "again", run=late)


def test_an_output_folder_inside_the_repository_is_refused(sample, capsys):
    assert sample.main([str(REPO_ROOT / "backend" / "scenario_1_sample")]) == sample.EXIT_USAGE
    assert "outside the repository" in capsys.readouterr().err
    assert not (REPO_ROOT / "backend" / "scenario_1_sample").exists()


def test_a_failed_build_exits_1(sample, tmp_path, monkeypatch, capsys):
    def failing(out_dir):
        raise sample.BuildFailed("the build exited 1: boom")

    monkeypatch.setattr(sample, "write", failing)
    assert sample.main([str(tmp_path / "out")]) == sample.EXIT_FAILED
    assert "boom" in capsys.readouterr().err
