"""What this computer knows about linked files (T-312, ADR 0032, points 3 and 4), in its own settings folder.

`references.json` in the configuration folder holds the folders of the named roots, the places of the files
that no link reaches, the links with `..` that a user of this computer made, and what the last look at each
file found (its size and time with its SHA-256, so an unchanged file is not hashed again). None of it is ever
written into a project or a pack, and only `reference.roots` answers a folder of it.

The file is read again before each change and written whole, under a name of its own first, so another backend
of this computer never reads half of it. A file that cannot be read counts as empty: the user locates the
files again, and no project is harmed.
"""

from __future__ import annotations

import json
import os
import tempfile
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from coypu_document import links
from coypu_protocol import paths

FILE_NAME = "references.json"
MAX_PLACES = 20_000
MAX_SEEN = 50_000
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


def load() -> LinkSettings:
    with _GUARD:
        path = settings_path()
        try:
            state = path.stat()
            mark = (str(path), state.st_mtime_ns, state.st_size)
            if not _LAST or _LAST[0][0] != mark:
                _LAST[:] = [(mark, _decoded(json.loads(path.read_text(encoding="utf-8"))))]
            return _copy(_LAST[0][1])
        except (OSError, ValueError, RecursionError):
            return LinkSettings()


def _newest(values: dict, limit: int) -> dict:
    return values if len(values) <= limit else dict(list(values.items())[-limit:])


def update(change: Callable[[LinkSettings], None]) -> LinkSettings:
    """Reads the settings, applies `change` and writes them back. Raises `OSError` when they cannot be
    written."""
    with _GUARD:
        settings = load()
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
        target = settings_path()
        target.parent.mkdir(parents=True, exist_ok=True)
        handle, temporary = tempfile.mkstemp(prefix=".references-", suffix=".tmp", dir=target.parent)
        try:
            with os.fdopen(handle, "wb") as sink:
                sink.write(json.dumps(data, ensure_ascii=False, indent=1).encode("utf-8"))
            os.replace(temporary, target)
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
