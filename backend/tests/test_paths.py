"""The per-user folders (T-160).

With `COYPU_BUILDER_HOME` set, every folder lies under it. Unset, each one is the platform's own folder,
unchanged. The platform is faked through `paths._is_windows`, so both layouts run on any machine, and the
environment is set per test so the session's own home never leaks in.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from coypu_builder import paths
from coypu_builder.config import config_path
from coypu_builder.io.gis import cuzk_atom
from coypu_builder.io.project import store
from coypu_builder.io.providers import cache as provider_cache
from coypu_builder.server import discovery

PLATFORMS = ("windows", "posix")
REAL_STORES_ROOT = store.stores_root  # the conftest fixture replaces the function; the formula is tested here
FOLDERS = {
    "config": lambda: paths.config_dir(),
    "runtime": lambda: paths.runtime_dir(),
    "cache": lambda: paths.cache_dir(),
    "logs": lambda: paths.logs_dir(),
}


def _platform(monkeypatch, tmp_path: Path, name: str) -> None:
    monkeypatch.setattr(paths, "_is_windows", lambda: name == "windows")
    for variable in ("APPDATA", "LOCALAPPDATA", "XDG_CONFIG_HOME", "XDG_RUNTIME_DIR", "XDG_STATE_HOME"):
        monkeypatch.delenv(variable, raising=False)
    if name == "windows":
        monkeypatch.setenv("APPDATA", str(tmp_path / "roaming"))
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    else:
        monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg-config"))
        monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path / "xdg-runtime"))
        monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "xdg-state"))


def _is_under(path: Path, root: Path) -> bool:
    return path.is_relative_to(root)


def test_home_is_none_when_the_variable_is_unset_or_empty(monkeypatch):
    monkeypatch.delenv(paths.HOME_ENV, raising=False)
    assert paths.home() is None
    monkeypatch.setenv(paths.HOME_ENV, "")
    assert paths.home() is None


def test_home_is_the_folder_the_variable_names(monkeypatch, tmp_path):
    monkeypatch.setenv(paths.HOME_ENV, str(tmp_path / "home"))
    assert paths.home() == tmp_path / "home"


@pytest.mark.parametrize("platform", PLATFORMS)
@pytest.mark.parametrize("folder", sorted(FOLDERS))
def test_with_the_variable_every_folder_lies_under_it(monkeypatch, tmp_path, platform, folder):
    _platform(monkeypatch, tmp_path, platform)
    home = tmp_path / "coypu-home"
    monkeypatch.setenv(paths.HOME_ENV, str(home))
    assert _is_under(FOLDERS[folder](), home)


@pytest.mark.parametrize("platform", PLATFORMS)
def test_with_the_variable_the_config_file_lies_under_it(monkeypatch, tmp_path, platform):
    _platform(monkeypatch, tmp_path, platform)
    home = tmp_path / "coypu-home"
    monkeypatch.setenv(paths.HOME_ENV, str(home))
    assert config_path() == home / "config" / "config.toml"


def test_with_the_variable_the_sub_folders_are_fixed(monkeypatch, tmp_path):
    _platform(monkeypatch, tmp_path, "windows")
    home = tmp_path / "coypu-home"
    monkeypatch.setenv(paths.HOME_ENV, str(home))
    assert paths.config_dir() == home / "config"
    assert paths.runtime_dir() == home / "runtime"
    assert paths.cache_dir() == home / "cache"
    assert paths.logs_dir() == home / "logs"


def test_an_empty_variable_leaves_the_platform_folders_alone(monkeypatch, tmp_path):
    _platform(monkeypatch, tmp_path, "windows")
    monkeypatch.setenv(paths.HOME_ENV, "")
    assert paths.config_dir() == tmp_path / "roaming" / "COYPU Builder"
    assert paths.runtime_dir() == tmp_path / "local" / "COYPU Builder" / "runtime"
    assert paths.cache_dir() == tmp_path / "local" / "COYPU Builder" / "cache"
    assert paths.logs_dir() == tmp_path / "local" / "COYPU Builder" / "logs"


def test_without_the_variable_the_windows_folders_are_the_existing_ones(monkeypatch, tmp_path):
    _platform(monkeypatch, tmp_path, "windows")
    monkeypatch.delenv(paths.HOME_ENV, raising=False)
    assert config_path() == tmp_path / "roaming" / "COYPU Builder" / "config.toml"
    assert paths.runtime_dir() == tmp_path / "local" / "COYPU Builder" / "runtime"
    assert paths.cache_dir() == tmp_path / "local" / "COYPU Builder" / "cache"
    assert paths.logs_dir() == tmp_path / "local" / "COYPU Builder" / "logs"


def test_without_the_variable_the_posix_folders_are_the_existing_ones(monkeypatch, tmp_path):
    _platform(monkeypatch, tmp_path, "posix")
    monkeypatch.delenv(paths.HOME_ENV, raising=False)
    assert config_path() == tmp_path / "xdg-config" / "coypu-builder" / "config.toml"
    assert paths.runtime_dir() == tmp_path / "xdg-runtime" / "coypu-builder"
    assert paths.cache_dir() == Path.home() / ".cache" / "coypu-builder"
    assert paths.logs_dir() == tmp_path / "xdg-state" / "coypu-builder" / "logs"


def test_without_the_variable_the_posix_fallbacks_are_the_home_folders(monkeypatch, tmp_path):
    _platform(monkeypatch, tmp_path, "posix")
    monkeypatch.delenv(paths.HOME_ENV, raising=False)
    monkeypatch.delenv("XDG_CONFIG_HOME")
    monkeypatch.delenv("XDG_RUNTIME_DIR")
    monkeypatch.delenv("XDG_STATE_HOME")
    assert config_path() == Path.home() / ".config" / "coypu-builder" / "config.toml"
    assert paths.runtime_dir() == Path.home() / ".cache" / "coypu-builder" / "runtime"
    assert paths.logs_dir() == Path.home() / ".local" / "state" / "coypu-builder" / "logs"


def test_the_caches_and_the_discovery_folder_follow_the_override(monkeypatch, tmp_path):
    _platform(monkeypatch, tmp_path, "windows")
    home = tmp_path / "coypu-home"
    monkeypatch.setenv(paths.HOME_ENV, str(home))
    assert provider_cache.providers_cache_root() == home / "cache" / "providers"
    assert cuzk_atom.default_cache_dir() == home / "cache" / "cuzk-atom"
    assert REAL_STORES_ROOT() == home / "cache" / "projects"
    assert discovery._base_dir() == home / "runtime"


def test_the_domain_package_never_imports_the_paths():
    domain = Path(__file__).resolve().parents[1] / "src" / "coypu_builder" / "domain"
    offenders = [
        path.name
        for path in domain.rglob("*.py")
        if "coypu_builder.paths" in path.read_text(encoding="utf-8")
        or "from coypu_builder import paths" in path.read_text(encoding="utf-8")
    ]
    assert offenders == []


def test_the_session_home_lies_under_pytests_basetemp(tmp_path_factory):
    # The conftest's autouse fixture sets the variable for the whole session. Without it, home() is None and
    # the tests below would write to the platform folders (T-160).
    home = paths.home()
    assert home is not None
    assert home.resolve().is_relative_to(tmp_path_factory.getbasetemp().resolve())
