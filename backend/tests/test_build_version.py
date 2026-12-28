"""The version that rises with each build (T-343, docs/data-contracts/launcher.md)."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from coypu_cli.__main__ import main
from coypu_kernel import __version__
from coypu_protocol import PROTOCOL_VERSION, build_version
from coypu_server import handlers
from coypu_server.inproc import InProcessSession

AGREED = re.compile(r"\d+\.\d+\.\d+(\+[0-9a-f]{8})?")
needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="needs git")


def _git(folder: Path, *args: str) -> str:
    identity = ["-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false"]
    env = {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}
    done = subprocess.run(
        ["git", *identity, "-C", str(folder), *args], check=True, capture_output=True, text=True, env=env
    )
    return done.stdout.strip()


def _commit(folder: Path) -> None:
    _git(folder, "commit", "-q", "--allow-empty", "-m", "change")


@pytest.fixture
def checkout(tmp_path: Path) -> Path:
    folder = tmp_path / "checkout"
    folder.mkdir()
    _git(folder, "init", "-q")
    _commit(folder)
    return folder


@needs_git
def test_each_commit_gives_a_higher_version(checkout):
    major, minor, _patch = __version__.split(".")
    for build in (1, 2, 3):
        commit = _git(checkout, "rev-parse", "HEAD")[:8]
        assert build_version.version_of(checkout) == f"{major}.{minor}.{build}+{commit}"
        _commit(checkout)


@needs_git
def test_a_variable_of_a_git_hook_does_not_name_another_repository(checkout, tmp_path, monkeypatch):
    expected = build_version.version_of(checkout)
    monkeypatch.setenv("GIT_DIR", str(tmp_path / "elsewhere"))
    assert build_version.version_of(checkout) == expected != __version__


@needs_git
def test_a_shallow_copy_cannot_know_its_build(checkout, tmp_path):
    _commit(checkout)
    shallow = tmp_path / "shallow"
    _git(tmp_path, "clone", "-q", "--depth", "1", checkout.as_uri(), str(shallow))
    assert _git(shallow, "rev-list", "--count", "HEAD") == "1"
    assert build_version.version_of(shallow) == __version__


def test_without_a_checkout_the_version_is_the_plain_one(tmp_path):
    assert build_version.version_of(None) == __version__
    assert build_version.version_of(tmp_path) == __version__


@pytest.mark.parametrize("error", [FileNotFoundError("git"), subprocess.TimeoutExpired("git", 3.0)])
def test_without_a_git_that_answers_the_version_is_the_plain_one(tmp_path, monkeypatch, error):
    def fail(*_args, **_kwargs):
        raise error

    monkeypatch.setattr(subprocess, "run", fail)
    assert build_version.version_of(tmp_path) == __version__


@needs_git
def test_a_git_in_the_current_folder_is_not_run(tmp_path, monkeypatch):
    for name in ("git", "git.exe"):
        planted = tmp_path / name
        planted.write_text("")
        planted.chmod(0o755)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PATH", os.pathsep.join(["", ".", os.environ["PATH"]]))
    program = Path(build_version._git_program())
    assert program.is_absolute()
    assert program.parent != tmp_path


def test_the_hello_gives_the_build_version(monkeypatch):
    """A shallow checkout, as in CI, gives the plain version, so a made-up one tells the two apart."""
    monkeypatch.setattr(handlers, "build_version", lambda: "0.1.7+abcdef01")
    session = InProcessSession()
    try:
        hello = session.call("session.hello", {"client": "t", "client_version": "0", "token": ""})
    finally:
        session.close()
    assert hello["server_version"] == "0.1.7+abcdef01"


def test_the_launcher_finds_the_read_only_switch():
    """The agreed way to see that a build has the switch, without running it: neither path nor text moves."""
    source = Path(__file__).parents[2] / "client/addons/coypu_core/core/cli_args.gd"
    assert '"--read-only"' in source.read_text(encoding="utf-8")


def test_the_command_prints_the_agreed_line(capsys):
    with pytest.raises(SystemExit) as ended:
        main(["--version"])
    assert ended.value.code == 0
    version = build_version.build_version()
    assert AGREED.fullmatch(version)
    assert capsys.readouterr().out == f"coypu-builder-backend {version} (protocol {PROTOCOL_VERSION})\n"
