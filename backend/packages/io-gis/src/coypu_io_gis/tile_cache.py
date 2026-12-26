"""What the display tiles of a scan (T-314) and of a photogrammetric mesh (T-319) share: a folder of this
computer's cache per source and key, and the progress of the build that fills it.

One folder per source, `<cache>/<name>/<key>/`, holds an `index.json` and the tiles' own files. The key is a
SHA-256 over the content and the settings, so the same file in two projects is one folder. It is derived data:
never part of a project, safe to delete, and made again when it is missing. A folder is written under a
temporary name and renamed when it is whole. A cache keeps its `cap_bytes`, the sources used longest ago
leaving first.
"""

from __future__ import annotations

import json
import math
import os
import shutil
import tempfile
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from contextvars import copy_context
from pathlib import Path
from typing import Any

from coypu_kernel.cancel import CancelToken
from coypu_protocol import paths

TEMP_PREFIX = "tmp-"
TEMP_MAX_AGE_S = 86_400.0
PROGRESS_FILE = "progress"
_PROGRESS_POLL_S = 0.5


class NotWhole(ValueError):
    """The folder does not hold what its index says, or the key names no folder."""


class TilesCutShort(OSError):
    """A file of the tiles ends before the tile does."""


Stamps = tuple[tuple[str, int, int] | None, ...]


def stamps(files: Iterable[Path]) -> Stamps:
    """The path, the size and the time of each file, None for one that is not there. Taken before a file is
    hashed and compared after its tiles are built, they tell whether it was the same file all the while."""
    found: list[tuple[str, int, int] | None] = []
    for file in files:
        try:
            seen = file.stat()
        except OSError:
            found.append(None)
        else:
            found.append((str(file), seen.st_size, seen.st_mtime_ns))
    return tuple(found)


class TileCache[T]:
    """The folders of one kind of display tiles, and the sources opened from them. `open_folder` reads a
    folder and raises `ValueError` for one that is not whole, `data_file` is its largest file."""

    def __init__(
        self, name: str, data_file: str, open_folder: Callable[[Path], T], cap_bytes: int, most_open: int
    ) -> None:
        self._name = name
        self._data_file = data_file
        self._open_folder = open_folder
        self._cap_bytes = cap_bytes
        self._most_open = most_open
        self._open: OrderedDict[str, T] = OrderedDict()
        self._lock = threading.Lock()

    def root(self) -> Path:
        return paths.cache_dir() / self._name

    def folder_of(self, key: str) -> Path:
        if len(key) != 64 or any(ch not in "0123456789abcdef" for ch in key):
            raise NotWhole
        return self.root() / key

    def opened(self, key: str) -> T | None:
        """The tiles named `key`, or None when this computer has none, or none that are whole."""
        folder = self.folder_of(key)
        with self._lock:
            held = self._open.get(key)
            if held is not None and (folder / self._data_file).exists():
                self._open.move_to_end(key)
                return held
            self._open.pop(key, None)
        if not (folder / "index.json").exists():
            return None
        try:
            found = self._open_folder(folder)
        except ValueError:
            return None
        try:
            os.utime(folder / "index.json")  # used now: the last to leave the cache
        except OSError:
            pass
        with self._lock:
            self._open[key] = found
            while len(self._open) > self._most_open:
                self._open.popitem(last=False)
        return found

    def drop(self, key: str) -> None:
        """Deletes the tiles named `key`: they are made again when they are asked for."""
        folder = self.folder_of(key)
        with self._lock:
            self._open.pop(key, None)
        shutil.rmtree(folder, ignore_errors=True)

    def forget(self) -> None:
        """Drops the tables kept in memory."""
        with self._lock:
            self._open.clear()

    def evict(self, keep: Iterable[str] = (), cap_bytes: int | None = None) -> list[str]:
        """Deletes the sources used longest ago until the cache is within `cap_bytes`, never one of `keep` nor
        one whose table is in memory, and the folders of builds that ended a day ago without finishing."""
        root = self.root()
        if not root.is_dir():
            return []
        most = self._cap_bytes if cap_bytes is None else cap_bytes
        kept = set(keep)
        with self._lock:
            kept.update(self._open)
        found: list[tuple[float, str, int]] = []
        for folder in root.iterdir():
            try:
                if folder.name.startswith(TEMP_PREFIX):
                    if time.time() - folder.stat().st_mtime > TEMP_MAX_AGE_S:
                        shutil.rmtree(folder, ignore_errors=True)
                    continue
                found.append(((folder / "index.json").stat().st_mtime, folder.name, _size_of(folder)))
            except OSError:
                continue
        total = sum(size for _time, _name, size in found)
        gone: list[str] = []
        for _time, name, size in sorted(found):
            if total <= most:
                break
            if name in kept:
                continue
            shutil.rmtree(root / name, ignore_errors=True)
            total -= size
            gone.append(name)
        return gone

    @contextmanager
    def new_folder(self) -> Iterator[Path]:
        """A temporary folder for a build; what `take` has not moved away is deleted at the end."""
        self.root().mkdir(parents=True, exist_ok=True)
        folder = Path(tempfile.mkdtemp(prefix=TEMP_PREFIX, dir=self.root()))
        try:
            yield folder
        finally:
            shutil.rmtree(folder, ignore_errors=True)

    def take(self, folder: Path, key: str) -> T | None:
        """Moves a finished build to its place and opens it. None when it is not whole."""
        (folder / PROGRESS_FILE).unlink(missing_ok=True)
        target = self.folder_of(key)
        if target.exists():  # a folder that was not whole, or a build that finished beside this one
            shutil.rmtree(target, ignore_errors=True)
        try:
            folder.rename(target)
        except OSError:
            if self.opened(key) is None:
                raise
        return self.opened(key)


def _size_of(folder: Path) -> int:
    return sum(item.stat().st_size for item in folder.iterdir() if item.is_file())


# --- the progress of a build -------------------------------------------------------------------------------

Progress = Callable[[str, int, int | None], None]
_progress: Progress | None = None


def set_progress(report: Progress | None) -> None:
    """Who hears of a build's progress: `report("tiles", per cent, 100)`, from a thread of the build's own
    context. The server gives its job's reporter at start-up."""
    global _progress
    _progress = report


class Meter:
    """Counts the work done and writes the percentage to the build's folder: the child process that builds
    cannot talk to its parent while it works. `read_share` is the per cent of the work that is reading."""

    def __init__(self, folder: Path, token: CancelToken, read_share: int = 50) -> None:
        self._path = folder / PROGRESS_FILE
        self._token = token
        self._read_share = read_share
        self._shown = -1
        self.total = 1.0
        self.done = 0.0

    def read(self, units: int) -> None:
        self._step(units, 0, self._read_share)

    def build(self, units: int) -> None:
        self._step(units, self._read_share, 100 - self._read_share)

    def restart(self, total: float) -> None:
        self.total, self.done = max(1.0, total), 0.0

    def _step(self, units: int, base: int, share: int) -> None:
        self._token.check()
        self.done += units
        percent = base + int(share * min(1.0, self.done / self.total))
        if percent != self._shown:
            self._shown = percent
            try:
                self._path.write_bytes(str(percent).encode("ascii"))
            except OSError:  # the parent is reading it: the next step writes a newer one
                pass


@contextmanager
def watched(folder: Path) -> Iterator[None]:
    """Passes the percentage that a build writes to `folder` on, while the block runs. The thread has ended
    when the block has, so nothing holds the folder open."""
    if _progress is None:
        yield
        return
    ended = threading.Event()
    watcher = threading.Thread(target=copy_context().run, args=(_watch, folder, ended, _progress))
    watcher.start()
    try:
        yield
    finally:
        ended.set()
        watcher.join()


def _watch(folder: Path, ended: threading.Event, report: Progress) -> None:
    shown = -1
    while not ended.wait(_PROGRESS_POLL_S):
        try:
            percent = min(100, max(0, int((folder / PROGRESS_FILE).read_bytes()[:3])))
        except (OSError, ValueError):
            continue
        if percent != shown:
            shown = percent
            report("tiles", percent, 100)


# --- the answer of a child process -------------------------------------------------------------------------


def refusal_text(key: str, args: dict[str, Any]) -> str:
    return json.dumps({"refused": key, "args": args})


def checked_answer(
    text: object, prefix: str, counts: tuple[str, ...]
) -> tuple[dict[str, Any], tuple[str, dict[str, Any]] | None]:
    """A build's answer, checked: the counts it found, or (`{}`, (key, args)) for its refusal. Raises
    `ValueError` unless it has exactly the form a build writes."""
    if type(text) is not str:
        raise ValueError
    try:
        found = json.loads(text)
        if "refused" in found:
            key, args = found["refused"], found["args"]
            if not key.startswith(prefix) or any(
                type(value) not in (str, int, float) or (type(value) is float and not math.isfinite(value))
                for value in args.values()
            ):
                raise ValueError
            return {}, (key, args)
        for field in counts:
            if type(found[field]) is not int or found[field] < 0:
                raise ValueError
    except (KeyError, TypeError, AttributeError, IndexError) as exc:
        raise ValueError from exc
    return found, None
