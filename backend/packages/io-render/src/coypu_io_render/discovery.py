"""Where Blender and FFmpeg are (T-236 contract 1, ADR 0025 §7).

`find_blender` looks in a fixed order and stops at the first source that names a program:
1. the explicit path the client sends from the user's settings;
2. `COYPU_BLENDER`;
3. `PATH`;
4. the platform's usual install folders, the newest version first.

An explicit path or `COYPU_BLENDER` that names no file is reported as missing there: the user named it, so no
other Blender is used in its place. A program is run only when its file name is `blender` (or `ffmpeg`), so a
path from a client cannot start any other program. Its version comes from `--version`, run with a 20 s
deadline and cached by the path and the file's modification time. Blender 4.2, the oldest release the bridge
is tested on, is the floor; a newer release is accepted and its version recorded.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

from coypu_io_render.message_keys import MESSAGES
from coypu_kernel.messages import keyed

BLENDER_ENV: Final = "COYPU_BLENDER"
FFMPEG_ENV: Final = "COYPU_FFMPEG"
VERSION_TIMEOUT_S: Final = 20.0
MINIMUM_VERSION: Final = (4, 2)
_BLENDER_VERSION = re.compile(r"^\s*Blender\s+(\d+)\.(\d+)(?:\.(\d+))?", re.MULTILINE)
_FFMPEG_VERSION = re.compile(r"^\s*ffmpeg\s+version\s+(\S+)", re.MULTILINE | re.IGNORECASE)
_NO_WINDOW = 0x08000000  # CREATE_NO_WINDOW: a console program started from the app opens no window

VersionRunner = Callable[[Sequence[str], float], str]


@dataclass(frozen=True)
class BlenderInfo:
    """What `find_blender` found. `reason_key` names why Blender cannot be used (a key of `MESSAGES`), with
    its named values in `reason_args`; it is empty for a usable Blender. `looked_in` lists the places
    searched, in order."""

    found: bool
    path: str | None
    version: str | None
    supported: bool
    reason_key: str = ""
    reason_args: Mapping[str, Any] = field(default_factory=dict)
    looked_in: tuple[str, ...] = ()

    @property
    def usable(self) -> bool:
        return self.found and self.supported


@dataclass(frozen=True)
class FfmpegInfo:
    """What `find_ffmpeg` found, as `BlenderInfo` says it for Blender."""

    found: bool
    path: str | None
    version: str | None
    reason_key: str = ""
    reason_args: Mapping[str, Any] = field(default_factory=dict)
    looked_in: tuple[str, ...] = ()


def _run_version(argv: Sequence[str], timeout_s: float) -> str:
    """The text a program prints for `--version` (or `-version`), stdout and stderr together."""
    flags = _NO_WINDOW if sys.platform == "win32" else 0
    done = subprocess.run(
        list(argv),
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=timeout_s,
        check=False,
        creationflags=flags,
    )
    return (done.stdout + b"\n" + done.stderr).decode("utf-8", errors="replace")


_CACHE: dict[tuple[str, int], str | None] = {}
_CACHE_LOCK = threading.Lock()


def clear_cache() -> None:
    with _CACHE_LOCK:
        _CACHE.clear()


def _cached(path: Path, compute: Callable[[], str | None]) -> str | None:
    try:
        key = (str(path), path.stat().st_mtime_ns)
    except OSError:
        return compute()
    with _CACHE_LOCK:
        if key in _CACHE:
            return _CACHE[key]
    value = compute()
    with _CACHE_LOCK:
        _CACHE[key] = value
    return value


def parse_blender_version(text: str) -> str | None:
    """`4.2.3` from Blender's `--version` text, or None when it names no Blender version."""
    match = _BLENDER_VERSION.search(text)
    if match is None:
        return None
    major, minor, patch = match.group(1), match.group(2), match.group(3) or "0"
    return f"{int(major)}.{int(minor)}.{int(patch)}"


def version_tuple(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in re.findall(r"\d+", version)[:3])


def is_supported(version: str) -> bool:
    return version_tuple(version)[:2] >= MINIMUM_VERSION


def version_of(
    path: str | Path,
    argv_prefix: Sequence[str] | None = None,
    *,
    runner: VersionRunner = _run_version,
    timeout_s: float = VERSION_TIMEOUT_S,
) -> str:
    """Blender's version at `path`, from `<argv prefix> --version`, cached by the path and its modification
    time. Raises `OSError` or `subprocess.SubprocessError` when the program cannot be run, and `ValueError`
    when it prints no Blender version."""
    target = Path(path)
    prefix = list(argv_prefix) if argv_prefix is not None else [str(target)]
    failure: list[BaseException] = []

    def compute() -> str | None:
        try:
            return parse_blender_version(runner([*prefix, "--version"], timeout_s))
        except (OSError, subprocess.SubprocessError) as exc:
            failure.append(exc)
            return None

    version = _cached(target, compute)
    if failure:
        with _CACHE_LOCK:
            _CACHE.pop((str(target), _mtime(target)), None)
        raise failure[0]
    if version is None:
        raise keyed(MESSAGES, "render.blender_no_version", path=str(target), reason="--version")
    return version


def _mtime(path: Path) -> int:
    try:
        return path.stat().st_mtime_ns
    except OSError:
        return 0


def install_patterns(platform: str = sys.platform, env: Mapping[str, str] | None = None) -> list[str]:
    """The glob patterns of the platform's usual Blender install folders, most likely first."""
    env = os.environ if env is None else env
    if platform == "win32":
        drive = env.get("SystemDrive", "C:")
        roots = [env.get("ProgramFiles") or drive + "\\Program Files", env.get("ProgramW6432", "")]
        patterns = [
            str(Path(root) / "Blender Foundation" / "Blender*" / "blender.exe") for root in roots if root
        ]
        local = env.get("LOCALAPPDATA")
        if local:
            patterns.append(str(Path(local) / "Programs" / "Blender Foundation" / "Blender*" / "blender.exe"))
        steam = env.get("ProgramFiles(x86)")
        if steam:
            patterns.append(str(Path(steam) / "Steam" / "steamapps" / "common" / "Blender" / "blender.exe"))
        return list(dict.fromkeys(patterns))
    if platform == "darwin":
        home = env.get("HOME", "")
        found = ["/Applications/Blender*.app/Contents/MacOS/Blender"]
        if home:
            found.append(str(Path(home) / "Applications" / "Blender*.app" / "Contents" / "MacOS" / "Blender"))
        return found
    return [
        "/usr/bin/blender",
        "/usr/local/bin/blender",
        "/snap/bin/blender",
        "/var/lib/flatpak/exports/bin/org.blender.Blender",
        "/opt/blender*/blender",
    ]


def _glob(pattern: str) -> list[Path]:
    """The files `pattern` names, the newest version first (by the numbers in each file's folder name, such as
    `Blender 4.5`)."""
    path = Path(pattern)
    anchor = Path(path.anchor) if path.anchor else Path(".")
    relative = str(path.relative_to(anchor)) if path.anchor else pattern
    if not any(ch in relative for ch in "*?["):
        return [path] if path.is_file() else []
    found = [hit for hit in anchor.glob(relative) if hit.is_file()]
    return sorted(found, key=lambda hit: (version_tuple(hit.parent.name) or (0,), str(hit)), reverse=True)


def _named(path: Path, stem: str) -> bool:
    name = path.name.lower()
    return name == stem or name.split(".", 1)[0] == stem or name.endswith(f".{stem}")  # org.blender.Blender


def find_blender(
    explicit: str | None,
    *,
    env: Mapping[str, str] | None = None,
    which: Callable[[str], str | None] = shutil.which,
    patterns: Sequence[str] | None = None,
    runner: VersionRunner = _run_version,
    argv_prefix: Callable[[Path], Sequence[str]] | None = None,
) -> BlenderInfo:
    """The Blender to use, in the order of the module's docstring. `env`, `which`, `patterns` and `runner`
    default to the process's own; tests replace them. `argv_prefix` turns a found path into the argv that
    runs it (the path alone by default)."""
    env = os.environ if env is None else env
    looked: list[str] = []
    named: list[tuple[str, str]] = []
    if explicit:
        named.append(("explicit", explicit))
    if env.get(BLENDER_ENV):
        named.append((BLENDER_ENV, env[BLENDER_ENV]))
    for source, raw in named:
        looked.append(f"{source}: {raw}")
        path = Path(raw)
        if not path.is_file():
            return BlenderInfo(
                False, raw, None, False, "render.blender_not_found_at", {"path": raw}, tuple(looked)
            )
        return _checked_blender(path, looked, runner, argv_prefix)
    looked.append("PATH")
    on_path = which("blender")
    if on_path:
        return _checked_blender(Path(on_path), looked, runner, argv_prefix)
    for pattern in install_patterns(env=env) if patterns is None else patterns:
        looked.append(pattern)
        hits = _glob(pattern)
        if hits:
            return _checked_blender(hits[0], looked, runner, argv_prefix)
    return BlenderInfo(
        False, None, None, False, "render.blender_missing", {"places": "; ".join(looked)}, tuple(looked)
    )


def _checked_blender(
    path: Path,
    looked: list[str],
    runner: VersionRunner,
    argv_prefix: Callable[[Path], Sequence[str]] | None,
) -> BlenderInfo:
    text = str(path)
    if not _named(path, "blender"):
        return BlenderInfo(False, text, None, False, "render.not_blender", {"path": text}, tuple(looked))
    prefix = argv_prefix(path) if argv_prefix is not None else [text]
    try:
        version = version_of(path, prefix, runner=runner)
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        reason = type(exc).__name__
        return BlenderInfo(
            False,
            text,
            None,
            False,
            "render.blender_no_version",
            {"path": text, "reason": reason},
            tuple(looked),
        )
    if not is_supported(version):
        return BlenderInfo(
            True, text, version, False, "render.blender_too_old", {"version": version}, tuple(looked)
        )
    return BlenderInfo(True, text, version, True, "", {}, tuple(looked))


def find_ffmpeg(
    explicit: str | None,
    *,
    env: Mapping[str, str] | None = None,
    which: Callable[[str], str | None] = shutil.which,
    runner: VersionRunner = _run_version,
) -> FfmpegInfo:
    """The FFmpeg to use: the explicit path from the user's settings, then `COYPU_FFMPEG`, then `PATH`.
    Nothing is bundled, and the install folders are not searched: FFmpeg has none that is usual."""
    env = os.environ if env is None else env
    looked: list[str] = []
    named: list[tuple[str, str]] = []
    if explicit:
        named.append(("explicit", explicit))
    if env.get(FFMPEG_ENV):
        named.append((FFMPEG_ENV, env[FFMPEG_ENV]))
    candidate: Path | None = None
    for source, raw in named:
        looked.append(f"{source}: {raw}")
        if not Path(raw).is_file():
            return FfmpegInfo(False, raw, None, "render.ffmpeg_not_found_at", {"path": raw}, tuple(looked))
        candidate = Path(raw)
        break
    if candidate is None:
        looked.append("PATH")
        on_path = which("ffmpeg")
        if not on_path:
            return FfmpegInfo(
                False, None, None, "render.ffmpeg_missing", {"places": "; ".join(looked)}, tuple(looked)
            )
        candidate = Path(on_path)
    text = str(candidate)
    if not _named(candidate, "ffmpeg"):
        return FfmpegInfo(False, text, None, "render.not_ffmpeg", {"path": text}, tuple(looked))

    def compute() -> str | None:
        try:
            match = _FFMPEG_VERSION.search(runner([text, "-version"], VERSION_TIMEOUT_S))
        except (OSError, subprocess.SubprocessError):
            return None
        return match.group(1) if match else None

    version = _cached(candidate, compute)
    if version is None:
        with _CACHE_LOCK:
            _CACHE.pop((text, _mtime(candidate)), None)
        return FfmpegInfo(
            False, text, None, "render.ffmpeg_no_version", {"path": text, "reason": "-version"}, tuple(looked)
        )
    return FfmpegInfo(True, text, version, "", {}, tuple(looked))
