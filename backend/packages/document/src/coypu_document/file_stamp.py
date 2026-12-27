"""Which file a project was read from, or last written to, and whether it is still there (T-342).

The project lock keeps a second Builder away, but not another program that puts another file in the project
file's place. A session therefore keeps a stamp of its file, and a save looks again before it replaces
anything. The size, the time and the file's id say quickly that nothing happened; only when one of them
differs is the content read, so a file that was merely touched or copied back is still the same file.
"""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class FileStamp:
    size: int
    mtime_ns: int
    file_id: int  # the inode; on Windows the file index
    sha256: str


class FileReplaced(Exception):
    """The project's file has another content than the session's project was read from or written to."""

    def __init__(self, found: str) -> None:
        super().__init__("the project file was replaced")
        self.found = found


def _is_as(status: os.stat_result, known: FileStamp) -> bool:
    return (status.st_size, status.st_mtime_ns, status.st_ino) == (known.size, known.mtime_ns, known.file_id)


def take(path: Path) -> FileStamp:
    """Blocking: the stamp of the file at `path`. Raises `OSError`."""
    with path.open("rb") as handle:
        # before the content: a file written meanwhile then differs from its stamp, and is read again
        status = os.fstat(handle.fileno())
        digest = hashlib.file_digest(handle, "sha256").hexdigest()
    return FileStamp(status.st_size, status.st_mtime_ns, status.st_ino, digest)


UNKNOWN = FileStamp(-1, -1, -1, "")
"""Fits no file, so a save over whatever is there asks first."""


def take_or_unknown(path: Path) -> FileStamp:
    """Blocking: the stamp of the file at `path`, or `UNKNOWN` when it is gone or cannot be read now."""
    try:
        return take(path)
    except OSError:
        return UNKNOWN


def look(path: Path, known: FileStamp | None) -> FileStamp | None:
    """Blocking: the stamp of the file at `path` now, or None when there is none. The content is read only
    when the file does not look like `known`. Raises `OSError` when the file cannot be read."""
    try:
        if known is not None and _is_as(path.stat(), known):
            return known
        return take(path)
    except FileNotFoundError:
        return None


@dataclass
class SaveGuard:
    """What one save may replace. `known` is the stamp of the project's file, or None when the save goes to
    another file, which is then not looked at. `overwrite` is the content the user agreed to lose. After the
    save, `written` is the stamp of the new file."""

    target: Path
    known: FileStamp | None = None
    overwrite: str | None = None
    written: FileStamp | None = field(default=None, init=False)

    def check(self) -> None:
        """Blocking: raises `FileReplaced` when the save would replace a content nobody agreed to lose. A
        missing file passes: nothing is lost."""
        if self.known is None:
            return
        found = look(self.target, self.known)
        if found is None:
            return
        if found.sha256 not in (self.known.sha256, self.overwrite):
            raise FileReplaced(found.sha256)
        self.known = found  # so that the next look reads no content again

    def note(self, temporary: Path) -> None:
        """Blocking: the stamp of the finished temporary file. A rename keeps all of it."""
        self.written = take(temporary)
