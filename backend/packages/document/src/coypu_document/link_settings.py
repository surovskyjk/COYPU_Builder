"""What this computer knows about linked files (T-312, ADR 0032, points 3 and 4), in its own settings folder.

`references.json` in the configuration folder holds the folders of the named roots, the places of the files
that no link reaches, the links with `..` that a user of this computer made, and what the last look at each
file found (its size and time with its SHA-256, so an unchanged file is not hashed again). None of it is ever
written into a project or a pack, and only `reference.roots` answers a folder of it.

Several backends of this computer share the file. A change takes a guard file, reads the settings again and
writes them whole under a name of their own first, so no other backend reads half of them and no change of
another is lost. A file that cannot be opened is never replaced: the change is refused instead. A file that
opens and holds no settings is kept aside under another name, and the settings start empty.
"""

from __future__ import annotations

import json
import os
import tempfile
import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from coypu_document import links, lock
from coypu_protocol import paths

FILE_NAME = "references.json"
MAX_PLACES = 20_000
MAX_SEEN = 50_000
READ_RETRY_S = 1.0  # a read that meets another program's hold on the file is tried again for this long
RETRY_WAIT_S = 0.02
_GUARD = threading.RLock()


def settings_path() -> Path:
    return paths.config_dir() / FILE_NAME


@dataclass(frozen=True)
class Seen:
    """What the last look at a file found."""

    size: int
    modified: int  # nanoseconds, as `stat` gives it
    sha256: str


@dataclass
class LinkSettings:
    roots: dict[str, Path] = field(default_factory=dict)
    places: dict[str, str] = field(default_factory=dict)  # `place_key` -> the absolute path
    approved: dict[str, None] = field(default_factory=dict)  # `approval_key`s, oldest first
    seen: dict[str, Seen] = field(default_factory=dict)  # an absolute path -> the last look


def place_key(sha256: str, name: str) -> str:
    """A file without a link is known by its content and its name, so a copy of the project finds it too."""
    return f"{sha256}/{name}"


def approval_key(project_id: str, link: str) -> str:
    return f"{project_id}/{link}"


def _texts(raw: Any) -> dict[str, str]:
    if not isinstance(raw, dict):
        return {}
    return {key: value for key, value in raw.items() if isinstance(key, str) and isinstance(value, str)}


def _decoded(raw: Any) -> LinkSettings:
    if not isinstance(raw, dict):
        return LinkSettings()
    roots = {
        name: Path(folder)
        for name, folder in _texts(raw.get("roots")).items()
        if links.root_name_ok(name) and Path(folder).is_absolute()
    }
    listed = raw.get("approved")
    approved = {key: None for key in listed if isinstance(key, str)} if isinstance(listed, list) else {}
    seen: dict[str, Seen] = {}
    rows = raw.get("seen")
    for path, row in rows.items() if isinstance(rows, dict) else ():
        if (
            isinstance(row, list)
            and len(row) == 3
            and type(row[0]) is int
            and type(row[1]) is int
            and isinstance(row[2], str)
        ):
            seen[path] = Seen(row[0], row[1], row[2])
    return LinkSettings(roots, _texts(raw.get("places")), approved, seen)


_LAST: list[tuple[tuple[str, int, int], LinkSettings]] = []  # the file as last read, by path, time and size


def _copy(settings: LinkSettings) -> LinkSettings:
    return LinkSettings(
        dict(settings.roots), dict(settings.places), dict(settings.approved), dict(settings.seen)
    )


class DamagedSettings(ValueError):
    """The settings file opens, and holds no settings."""


def _retried[T](call: Callable[[], T]) -> T:
    """`call()`, tried again while another program holds the file."""
    ends = time.monotonic() + READ_RETRY_S
    while True:
        try:
            return call()
        except PermissionError:
            if time.monotonic() >= ends:
                raise
            time.sleep(RETRY_WAIT_S)


def _read(path: Path) -> LinkSettings:
    """The settings of `path`, empty when there is no file. Raises any other `OSError`, and
    `DamagedSettings`."""
    try:
        state = path.stat()
        mark = (str(path), state.st_mtime_ns, state.st_size)
        if not _LAST or _LAST[0][0] != mark:
            text = _retried(lambda: path.read_text(encoding="utf-8"))
            raw = json.loads(text)
            if not isinstance(raw, dict):
                raise DamagedSettings
            _LAST[:] = [(mark, _decoded(raw))]
        return _copy(_LAST[0][1])
    except FileNotFoundError:
        return LinkSettings()
    except (ValueError, RecursionError) as exc:
        raise DamagedSettings from exc


def load() -> LinkSettings:
    """The settings as they can be read now. Without a read, those of the last one, or none."""
    with _GUARD:
        path = settings_path()
        try:
            return _read(path)
        except DamagedSettings:
            return LinkSettings()
        except OSError:
            return _copy(_LAST[0][1]) if _LAST and _LAST[0][0][0] == str(path) else LinkSettings()


def _newest(values: dict, limit: int) -> dict:
    return values if len(values) <= limit else dict(list(values.items())[-limit:])


def update(change: Callable[[LinkSettings], None]) -> LinkSettings:
    """Reads the settings, applies `change` and writes them back, while no other process does. Raises
    `OSError` when they cannot be read or written, or when another process holds them for too long: nothing
    is changed then."""
    target = settings_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    with _GUARD, lock.guarded(target.with_name(f"{target.name}.guard")):
        try:
            settings = _read(target)
        except DamagedSettings:
            aside = target.with_name(f"{target.stem}.damaged-{uuid.uuid4().hex[:8]}{target.suffix}")
            _retried(lambda: os.replace(target, aside))
            settings = LinkSettings()
        change(settings)
        data = {
            "roots": {name: str(folder) for name, folder in sorted(settings.roots.items())},
            "places": _newest(settings.places, MAX_PLACES),
            "approved": list(_newest(settings.approved, MAX_PLACES)),
            "seen": {
                path: [seen.size, seen.modified, seen.sha256]
                for path, seen in _newest(settings.seen, MAX_SEEN).items()
            },
        }
        handle, temporary = tempfile.mkstemp(prefix=".references-", suffix=".tmp", dir=target.parent)
        try:
            with os.fdopen(handle, "wb") as sink:
                sink.write(json.dumps(data, ensure_ascii=False, indent=1).encode("utf-8"))
            _retried(lambda: os.replace(temporary, target))
        except BaseException:
            Path(temporary).unlink(missing_ok=True)
            raise
        _LAST.clear()  # the next read takes the new file, even one of the same time and size
        return settings


def seen_key(path: Path) -> str:
    return os.path.normcase(str(links.absolute(path)))


def remember(entries: dict[Path, Seen]) -> None:
    """Keeps what was just seen, as advice only: settings that cannot be written cost a hash next time."""
    if not entries:
        return

    def change(settings: LinkSettings) -> None:
        for path, seen in entries.items():
            settings.seen.pop(seen_key(path), None)
            settings.seen[seen_key(path)] = seen

    try:
        update(change)
    except OSError:
        pass
