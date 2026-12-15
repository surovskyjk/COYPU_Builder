"""Atomic file writing (ADR 0010, ADR 0013 §8; T-219 contract 6).

Every file is written to a temporary file beside its target. The targets are renamed only once every temporary
file is complete, so a cancelled or failed write leaves no target, no temporary file and no image. The IFC
export (`coypu_io_ifc.export`) writes the same way."""

from __future__ import annotations

import os
import tempfile
from collections.abc import Sequence
from pathlib import Path

from coypu_io_drawings.message_keys import MESSAGES
from coypu_kernel.cancel import CancelToken
from coypu_kernel.messages import MessageError, keyed


def write_all(files: Sequence[tuple[Path, bytes]], token: CancelToken) -> tuple[Path, ...]:
    """Writes each `(target, data)` and returns the targets.

    The token is checked before each temporary file and before the renames, so a cancel raises `Cancelled`
    with no target left behind. A rename that fails after others succeeded leaves those others in place, as
    the refusal says."""
    staged: list[tuple[str, Path]] = []
    try:
        for target, data in files:
            token.check()
            staged.append((_stage(target, data), target))
        token.check()
        for temporary, target in staged:
            try:
                os.replace(temporary, target)
            except OSError as error:
                raise _cannot_write(target, error) from None
    except BaseException:
        for temporary, _ in staged:
            _discard(temporary)
        raise
    return tuple(target for _, target in staged)


def _stage(target: Path, data: bytes) -> str:
    try:
        handle, temporary = tempfile.mkstemp(dir=target.parent, prefix=target.stem + "-", suffix=".tmp")
    except OSError as error:
        raise _cannot_write(target, error) from None
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(data)
    except OSError as error:
        _discard(temporary)
        raise _cannot_write(target, error) from None
    except BaseException:
        _discard(temporary)
        raise
    return temporary


def _discard(temporary: str) -> None:
    try:
        os.remove(temporary)
    except OSError:
        pass


def _cannot_write(path: Path, error: BaseException) -> MessageError:
    return keyed(MESSAGES, "drawing.cannot_write", path=str(path), reason=str(error))
