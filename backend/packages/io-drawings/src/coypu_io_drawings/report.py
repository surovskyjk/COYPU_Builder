"""The report of a drawing write, and the refusal of a writer whose optional dependency is not installed.

ADR 0023 §9 and §10; T-219 contracts 1 and 7."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from coypu_io_drawings.message_keys import MESSAGES
from coypu_kernel.messages import MessageError, render


@dataclass(frozen=True)
class WriteReport:
    """What a write produced.

    `files` are the files it wrote, the target first and then its images. `sheets` counts the sheets written,
    and `entities` the entities written in model and paper space; block definitions are not counted."""

    files: tuple[Path, ...]
    sheets: int
    entities: int


class DrawingWriterUnavailable(MessageError):
    """A writer whose optional dependency is not installed. The key of the PDF writer is
    `drawing.pdf_unavailable`."""


def unavailable(key: str, args: Mapping[str, Any] | None = None) -> DrawingWriterUnavailable:
    values = dict(args or {})
    return DrawingWriterUnavailable(key, values, render(MESSAGES, key, values))
