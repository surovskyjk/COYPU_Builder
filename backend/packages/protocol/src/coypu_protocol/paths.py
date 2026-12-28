"""The per-user folders of the backend: config, runtime discovery records, caches and logs (T-160).

Unset, every folder is the platform's own. On Windows the config is in `%APPDATA%\\COYPU Builder`, and the
runtime, cache and logs are in `%LOCALAPPDATA%\\COYPU Builder`. Elsewhere they are the XDG folders
(`$XDG_CONFIG_HOME/coypu-builder`, `$XDG_RUNTIME_DIR/coypu-builder`, `~/.cache/coypu-builder`,
`$XDG_STATE_HOME/coypu-builder`). The recovery copies of unsaved work (T-326) are in `recovery` beside the
cache on Windows, and in `$XDG_DATA_HOME/coypu-builder/recovery` elsewhere: they are the user's work, not a
cache.

With `COYPU_BUILDER_HOME` set to a folder, every one of them lies under it, in `config/`, `runtime/`,
`cache/`, `logs/` and `recovery/`. Parallel test runs use this, so no test touches the user's own folders. The
client reads the same variable for its discovery folder and its failure logs.

`domain/` does not import this module: it is an `io`/`server`-level concern.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

HOME_ENV = "COYPU_BUILDER_HOME"
APP_DIR_WINDOWS = "COYPU Builder"
APP_DIR_POSIX = "coypu-builder"


def _is_windows() -> bool:
    return sys.platform == "win32"


def home() -> Path | None:
    """The folder `COYPU_BUILDER_HOME` names, or None when the variable is unset or empty."""
    raw = os.environ.get(HOME_ENV, "")
    return Path(raw) if raw else None


def _local_app_data() -> Path:
    base = os.environ.get("LOCALAPPDATA")
    return Path(base) if base else Path.home() / "AppData" / "Local"


def config_dir() -> Path:
    """The folder of `config.toml`."""
    override = home()
    if override is not None:
        return override / "config"
    if _is_windows():
        base = os.environ.get("APPDATA")
        return (Path(base) if base else Path.home() / "AppData" / "Roaming") / APP_DIR_WINDOWS
    xdg = os.environ.get("XDG_CONFIG_HOME")
    root = Path(xdg) if xdg and Path(xdg).is_absolute() else Path.home() / ".config"
    return root / APP_DIR_POSIX


def runtime_dir() -> Path:
    """The folder of the discovery records (`coypu_protocol/discovery.py` creates it user-only)."""
    override = home()
    if override is not None:
        return override / "runtime"
    if _is_windows():
        return _local_app_data() / APP_DIR_WINDOWS / "runtime"
    xdg = os.environ.get("XDG_RUNTIME_DIR")
    if xdg:
        return Path(xdg) / APP_DIR_POSIX
    return Path.home() / ".cache" / APP_DIR_POSIX / "runtime"


def cache_dir() -> Path:
    """The cache root: each cache is one sub-folder of it (`providers`, `cuzk-atom`, `projects`)."""
    override = home()
    if override is not None:
        return override / "cache"
    if _is_windows():
        return _local_app_data() / APP_DIR_WINDOWS / "cache"
    return Path.home() / ".cache" / APP_DIR_POSIX


def recovery_dir() -> Path:
    """The folder of the recovery copies of unsaved work (`coypu_document/recovery.py`)."""
    override = home()
    if override is not None:
        return override / "recovery"
    if _is_windows():
        return _local_app_data() / APP_DIR_WINDOWS / "recovery"
    xdg = os.environ.get("XDG_DATA_HOME")
    root = Path(xdg) if xdg and Path(xdg).is_absolute() else Path.home() / ".local" / "share"
    return root / APP_DIR_POSIX / "recovery"


def logs_dir() -> Path:
    """The folder of the logs."""
    override = home()
    if override is not None:
        return override / "logs"
    if _is_windows():
        return _local_app_data() / APP_DIR_WINDOWS / "logs"
    state = os.environ.get("XDG_STATE_HOME")
    base = Path(state) if state else Path.home() / ".local" / "state"
    return base / APP_DIR_POSIX / "logs"
