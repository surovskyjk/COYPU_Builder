"""T-236 criterion 1 (contract 1): where Blender and FFmpeg are found, and which Blender is supported.

The order is the explicit path, then `COYPU_BLENDER`, then `PATH`, then the install folders, each source
tested with a fake Blender (a launcher named `blender` that runs `tests/fakes/fake_blender.py`) on `PATH` and
in temporary folders. A 4.1 is unsupported with its key, 4.2 and 5.0 are supported, and a missing Blender
names the places looked in.
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

import pytest

from coypu_io_render import discovery
from fakes import launcher


@pytest.fixture(autouse=True)
def fresh_cache():
    discovery.clear_cache()
    yield
    discovery.clear_cache()


def _versions(text: str):
    """A version runner that answers `text` and counts its calls."""
    calls: list[tuple[list[str], float]] = []

    def run(argv, timeout_s):
        calls.append((list(argv), timeout_s))
        return text

    return run, calls


def _program(folder: Path, name: str = "blender") -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / (f"{name}.exe" if sys.platform == "win32" else name)
    path.write_bytes(b"not run: the tests' version runner answers for it")
    return path


def _sources(tmp_path: Path) -> dict[str, Path]:
    """One fake Blender per source, each with its own version."""
    return {
        "explicit": launcher(tmp_path / "explicit", version="4.2.1"),
        "env": launcher(tmp_path / "env", version="4.3.0"),
        "path": launcher(tmp_path / "on_path", version="4.4.0"),
        "install": launcher(tmp_path / "install" / "Blender 4.5", version="4.5.0"),
    }


def _install_pattern(tmp_path: Path, found: Path) -> str:
    return str(tmp_path / "install" / "Blender*" / found.name)


def test_the_four_sources_are_honoured_in_order(tmp_path, monkeypatch):
    fakes = _sources(tmp_path)
    monkeypatch.setenv("PATH", str(fakes["path"].parent))
    patterns = [_install_pattern(tmp_path, fakes["install"])]
    env = {discovery.BLENDER_ENV: str(fakes["env"])}

    first = discovery.find_blender(str(fakes["explicit"]), env=env, patterns=patterns)
    assert (first.path, first.version, first.supported) == (str(fakes["explicit"]), "4.2.1", True)
    second = discovery.find_blender(None, env=env, patterns=patterns)
    assert (second.path, second.version) == (str(fakes["env"]), "4.3.0")
    third = discovery.find_blender(None, env={}, patterns=patterns)
    assert Path(third.path).resolve() == fakes["path"].resolve()
    assert third.version == "4.4.0"
    fourth = discovery.find_blender(None, env={}, which=lambda _name: None, patterns=patterns)
    assert (fourth.path, fourth.version) == (str(fakes["install"]), "4.5.0")
    assert fourth.looked_in == ("PATH", patterns[0])


def test_the_newest_install_folder_wins(tmp_path):
    older = launcher(tmp_path / "install" / "Blender 4.2", version="4.2.0")
    newer = launcher(tmp_path / "install" / "Blender 4.10", version="4.10.0")
    found = discovery.find_blender(
        None, env={}, which=lambda _name: None, patterns=[_install_pattern(tmp_path, older)]
    )
    assert (found.path, found.version) == (str(newer), "4.10.0")


def test_an_explicit_path_that_names_no_file_is_missing_there_and_no_other_blender_is_used(tmp_path):
    other = launcher(tmp_path / "env", version="4.3.0")
    missing = str(tmp_path / "nowhere" / "blender.exe")
    info = discovery.find_blender(missing, env={discovery.BLENDER_ENV: str(other)})
    assert (info.found, info.supported, info.reason_key) == (False, False, "render.blender_not_found_at")
    assert dict(info.reason_args) == {"path": missing}
    assert info.looked_in == (f"explicit: {missing}",)


def test_a_program_not_named_blender_is_never_run(tmp_path):
    other = _program(tmp_path, "python")
    run, calls = _versions("Blender 4.2.0")
    info = discovery.find_blender(str(other), env={}, runner=run)
    assert (info.found, info.reason_key) == (False, "render.not_blender")
    assert calls == []


@pytest.mark.parametrize(
    ("text", "version", "supported"),
    [
        ("Blender 4.1.1\n\tbuild date: 2024-04-15", "4.1.1", False),
        ("Blender 4.2.0 LTS\n", "4.2.0", True),
        ("Blender 5.0\n", "5.0.0", True),
        ("Blender 5.0.0 (hash a37564c4df7a built 2025-11-18)", "5.0.0", True),
    ],
)
def test_the_floor_is_4_2_and_a_newer_release_is_accepted_and_recorded(tmp_path, text, version, supported):
    program = _program(tmp_path)
    run, calls = _versions(text)
    info = discovery.find_blender(str(program), env={}, runner=run)
    assert (info.found, info.version, info.supported) == (True, version, supported)
    assert calls == [([str(program), "--version"], discovery.VERSION_TIMEOUT_S)]
    assert discovery.VERSION_TIMEOUT_S == 20.0
    if supported:
        assert (info.reason_key, dict(info.reason_args), info.usable) == ("", {}, True)
    else:
        assert (info.reason_key, dict(info.reason_args)) == ("render.blender_too_old", {"version": "4.1.1"})
        assert not info.usable


def test_a_missing_blender_names_the_places_looked_in(tmp_path):
    patterns = [str(tmp_path / "a" / "Blender*" / "blender.exe"), str(tmp_path / "b" / "blender")]
    info = discovery.find_blender(None, env={}, which=lambda _name: None, patterns=patterns)
    assert (info.found, info.path, info.reason_key) == (False, None, "render.blender_missing")
    assert info.looked_in == ("PATH", *patterns)
    assert dict(info.reason_args) == {"places": "; ".join(("PATH", *patterns))}


def test_a_program_that_prints_no_version_is_reported(tmp_path):
    program = _program(tmp_path)
    run, _calls = _versions("something else entirely")
    info = discovery.find_blender(str(program), env={}, runner=run)
    assert (info.found, info.reason_key) == (False, "render.blender_no_version")


def test_the_version_is_cached_by_path_and_modification_time(tmp_path):
    program = _program(tmp_path)
    run, calls = _versions("Blender 4.2.0")
    discovery.find_blender(str(program), env={}, runner=run)
    discovery.find_blender(str(program), env={}, runner=run)
    assert len(calls) == 1
    stamp = program.stat().st_mtime_ns + 5_000_000_000
    os.utime(program, ns=(stamp, stamp))
    discovery.find_blender(str(program), env={}, runner=run)
    assert len(calls) == 2


def test_the_real_version_runner_runs_the_fake_on_path(tmp_path, monkeypatch):
    fake = launcher(tmp_path / "bin", version="4.2.7")
    monkeypatch.setenv("PATH", str(fake.parent))
    assert shutil.which("blender") is not None
    info = discovery.find_blender(None, env={})
    assert (info.found, info.version, info.supported) == (True, "4.2.7", True)


@pytest.mark.parametrize("platform", ["win32", "darwin", "linux"])
def test_each_platform_has_its_install_folders(platform, tmp_path):
    env = {"ProgramFiles": str(tmp_path / "programs"), "LOCALAPPDATA": str(tmp_path / "local")}
    patterns = discovery.install_patterns(platform, env)
    assert patterns
    expected = {
        "win32": "Blender Foundation",
        "darwin": "/Applications/Blender",
        "linux": "/usr/bin/blender",
    }[platform]
    assert any(expected in pattern for pattern in patterns), patterns


# --- FFmpeg -------------------------------------------------------------------------------------------------


def test_ffmpeg_is_found_from_the_setting_then_the_variable_then_path(tmp_path, monkeypatch):
    explicit = launcher(tmp_path / "explicit", name="ffmpeg")
    variable = launcher(tmp_path / "variable", name="ffmpeg")
    on_path = launcher(tmp_path / "on_path", name="ffmpeg")
    monkeypatch.setenv("PATH", str(on_path.parent))
    env = {discovery.FFMPEG_ENV: str(variable)}
    assert discovery.find_ffmpeg(str(explicit), env=env).path == str(explicit)
    assert discovery.find_ffmpeg(None, env=env).path == str(variable)
    found = discovery.find_ffmpeg(None, env={})
    assert Path(found.path).resolve() == on_path.resolve()
    assert (found.found, found.version) == (True, "6.1-fake")


def test_a_missing_ffmpeg_names_where_it_was_looked_for(tmp_path):
    info = discovery.find_ffmpeg(None, env={}, which=lambda _name: None)
    assert (info.found, info.reason_key, info.looked_in) == (False, "render.ffmpeg_missing", ("PATH",))
    run, calls = _versions("ffmpeg version 6.0")
    other = _program(tmp_path, "notffmpeg")
    refused = discovery.find_ffmpeg(str(other), env={}, runner=run)
    assert (refused.found, refused.reason_key, calls) == (False, "render.not_ffmpeg", [])
