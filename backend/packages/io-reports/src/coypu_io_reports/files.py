"""Writing a report's files (ADR 0010; T-213 contract 5).

Every file is written to a temporary file beside its target, and the targets are renamed only once every
temporary file is complete. `checkpoint` is called before each temporary file and before the renames, so a
cancel raised there leaves no target and no temporary file. A failure to write is a `ReportWriteError` that
names the file and the reason, which the server answers with the key `report.cannot_write`.
"""

from __future__ import annotations

import os
import tempfile
from collections.abc import Callable, Sequence
from pathlib import Path

TEMPORARY_SUFFIX = ".tmp"


class ReportWriteError(OSError):
    """A report file that could not be written: `path` and `reason`."""

    def __init__(self, path: Path, reason: str) -> None:
        super().__init__(str(path), reason)
        self.path = path
        self.reason = reason


def _stage(target: Path, data: bytes) -> str:
    try:
        handle, temporary = tempfile.mkstemp(
            dir=target.parent, prefix=f".{target.stem}-", suffix=TEMPORARY_SUFFIX
        )
    except OSError as error:
        raise ReportWriteError(target, str(error)) from None
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(data)
    except OSError as error:
        _discard(temporary)
        raise ReportWriteError(target, str(error)) from None
    except BaseException:
        _discard(temporary)
        raise
    return temporary


def _discard(temporary: str) -> None:
    try:
        os.remove(temporary)
    except OSError:
        pass


def write_all(files: Sequence[tuple[Path, bytes]], checkpoint: Callable[[], None]) -> tuple[Path, ...]:
    """Writes each `(target, data)` and returns the targets. A rename that fails after others succeeded leaves
    those others in place, and the error names the one that failed."""
    staged: list[tuple[str, Path]] = []
    try:
        for target, data in files:
            checkpoint()
            staged.append((_stage(target, data), target))
        checkpoint()
        for temporary, target in staged:
            try:
                os.replace(temporary, target)
            except OSError as error:
                raise ReportWriteError(target, str(error)) from None
    except BaseException:
        for temporary, _target in staged:
            _discard(temporary)
        raise
    return tuple(target for _temporary, target in staged)
