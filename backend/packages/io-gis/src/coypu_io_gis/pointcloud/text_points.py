"""The points of a text file: `x y z`, then an intensity, or `r g b`, or both (T-314).

One point a line, with 3, 4, 6 or 7 columns, the same in every line: `x y z`, `x y z i`, `x y z r g b` or
`x y z i r g b`. The columns are parted by spaces, tabs, commas or semicolons, the same in the whole file.
With semicolons a comma is a decimal comma. With blanks it is one when every number of the first lines is
written so, and a file that has it in some of them only is refused: it could be read in two ways. A line that
starts with `#` or `//` is skipped, and so is a first line that is a heading or a lone number of points. The
file is read in blocks, so its size does not matter, and a line that cannot be read is refused with its
number.

A colour runs from 0 to 255, or to 65535, or from 0 to 1. An intensity runs to 65535, or from 0 to 1, or from
-2048 to 2047 as some scanners write it. Which one the file uses is read from its first block.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from io import BytesIO
from pathlib import Path

import numpy as np

from coypu_io_gis.message_keys import MESSAGES
from coypu_kernel.messages import MessageError, keyed

BLOCK_BYTES = 32 * 1024 * 1024
MAX_LINE_BYTES = 4096
HEAD_BYTES = 64 * 1024
COLUMNS = (3, 4, 6, 7)


def _refuse_line(name: str, line: int, text: bytes) -> MessageError:
    shown = text.strip()[:60].decode("ascii", errors="replace")
    return keyed(MESSAGES, "pointcloud.bad_line", name=name, line=line, text=shown)


BLANKS, COMMAS, SEMICOLONS, DECIMAL_COMMAS = "blanks", "commas", "semicolons", "decimal commas"
_NUMBERS_ONLY = re.compile(rb"[0-9.,;eE+\-\s]*[0-9][0-9.,;eE+\-\s]*")
_WITH_COMMA = re.compile(rb"[+-]?[0-9]+,[0-9]+([eE][+-]?[0-9]+)?")
_COMMA_INSIDE = re.compile(rb"[0-9],[+-]?[0-9]")


class _TwoWays(ValueError):
    """A line (its number) whose commas can be read in two ways."""

    def __init__(self, line: int) -> None:
        super().__init__(line)
        self.line = line


def _style_of(head: bytes) -> str:
    """How the first lines part their numbers, decided from all of them together. Raises `_TwoWays`."""
    lines = []
    for number, line in enumerate(head.splitlines(), start=1):
        text = _bare(line)
        if text and _NUMBERS_ONLY.fullmatch(text):
            lines.append((number, text))
    if any(b";" in text for _number, text in lines):
        return SEMICOLONS
    if not any(b"," in text for _number, text in lines):
        return BLANKS
    columns = [(number, text.split()) for number, text in lines]
    beside = [
        number for number, words in columns if len(words) > 1 and _COMMA_INSIDE.search(b" ".join(words))
    ]
    if not beside:
        return COMMAS
    for number, words in columns:
        if len(words) > 1 and not all(_WITH_COMMA.fullmatch(word) for word in words):
            raise _TwoWays(number)
    return DECIMAL_COMMAS


def _bare(line: bytes) -> bytes:
    """The line without its comment."""
    return line.split(b"#")[0].split(b"//")[0].strip()


def _plain(block: bytes, style: str) -> bytes:
    """The block with its columns parted by spaces and its decimals written with a point."""
    if style == SEMICOLONS:
        return block.replace(b",", b".").replace(b";", b" ")
    if style == DECIMAL_COMMAS:
        return block.replace(b",", b".")
    return block.replace(b",", b" ") if style == COMMAS else block


def _numbers(line: bytes, style: str) -> list[float] | None:
    try:
        return [float(word) for word in _plain(line, style).split()]
    except ValueError:
        return None


def _is_comment(line: bytes) -> bool:
    return line.lstrip().startswith((b"#", b"//"))


def _skipped(head: bytes, style: str) -> tuple[int, int, list[list[float]]]:
    """How many bytes and lines come before the first point, and the numbers of the first lines after them."""
    at = lines = 0
    heading = False
    rows: list[list[float]] = []
    for line in head.splitlines(keepends=True):
        text = line.strip()
        found = None if not text or _is_comment(text) else _numbers(text, style)
        if not rows:
            if not text or _is_comment(text):
                at, lines = at + len(line), lines + 1
                continue
            if (found is None or len(found) == 1) and not heading:  # one heading, or a lone count
                heading = True
                at, lines = at + len(line), lines + 1
                continue
        if not text or _is_comment(text):
            continue
        if found is None:
            break
        rows.append(found)
        if len(rows) >= 20:
            break
    return at, lines, rows


def looks_like_points(path: Path) -> bool:
    """Whether the first lines of the file are points: two or more of them alike (or one alone), each of 3,
    4, 6 or 7 numbers."""
    try:
        with path.open("rb") as handle:
            head = handle.read(HEAD_BYTES)
    except OSError:
        return False
    if b"\0" in head:
        return False
    if len(head) == HEAD_BYTES:
        head = head[: head.rfind(b"\n") + 1]
    try:
        _at, _lines, rows = _skipped(head, _style_of(head))
    except _TwoWays:
        return True  # points, whose reading then says what is wrong with them
    return bool(rows) and len(rows[0]) in COLUMNS and all(len(row) == len(rows[0]) for row in rows)


def _first_bad(block: bytes, columns: int, first_line: int, name: str, style: str) -> MessageError:
    """The refusal of the first line of `block` that is not `columns` finite numbers."""
    line = b""
    for index, line in enumerate(block.splitlines()):
        text = line.split(b"#")[0].strip()
        if not text or _is_comment(text):
            continue
        found = _numbers(text, style)
        if found is None or len(found) != columns:
            return _refuse_line(name, first_line + index, line)
    return _refuse_line(name, first_line, line)


def _line_of(block: bytes, row: int) -> int:
    """The line of `block`, from 0, that holds its point `row`."""
    for index, line in enumerate(block.splitlines()):
        if line.strip() and not _is_comment(line):
            if row == 0:
                return index
            row -= 1
    return 0


def _parsed(block: bytes, columns: int, first_line: int, name: str, style: str) -> np.ndarray:
    plain = _plain(block, style)
    if b"//" in plain:
        plain = plain.replace(b"//", b"#")
    if not plain.strip():
        return np.zeros((0, columns))
    try:
        rows = np.loadtxt(BytesIO(plain), dtype=np.float64, comments="#", ndmin=2)
    except ValueError:
        raise _first_bad(block, columns, first_line, name, style) from None
    if len(rows) and rows.shape[1] != columns:
        raise _first_bad(block, columns, first_line, name, style)
    return rows.reshape(-1, columns)


def _colour_factor(values: np.ndarray) -> float:
    unit = float(values.max(initial=0.0)) <= 1.0 and bool((values != np.floor(values)).any())
    return 255.0 if unit else 1.0


def _intensity_scale(values: np.ndarray) -> tuple[float, float]:
    """(factor, shift) of the intensities, from the first block."""
    if float(values.min(initial=0.0)) < 0.0:
        return 1.0, 2048.0
    unit = float(values.max(initial=0.0)) <= 1.0 and bool((values != np.floor(values)).any())
    return (65535.0, 0.0) if unit else (1.0, 0.0)


def _whole(values: np.ndarray) -> np.ndarray:
    return np.clip(np.rint(np.nan_to_num(values)), 0, 65535).astype(np.uint16)


def text_blocks(
    path: Path, name: str, check: Callable[[int], None]
) -> Iterator[tuple[np.ndarray, np.ndarray, np.ndarray | None, np.ndarray | None]]:
    """(xyz f8, class u1, intensity u2 or None, rgb u2 or None) per block, in the file's own coordinates.
    `check` is called with the bytes of each block."""
    with path.open("rb") as handle:
        head = handle.read(HEAD_BYTES)
        if len(head) == HEAD_BYTES and b"\n" in head:
            head = head[: head.rfind(b"\n") + 1]
        try:
            style = _style_of(head)
        except _TwoWays as exc:
            raise keyed(MESSAGES, "pointcloud.decimal_comma", name=name, line=exc.line) from None
        at, line, rows = _skipped(head, style)
        if not rows or len(rows[0]) not in COLUMNS:
            raise keyed(MESSAGES, "pointcloud.not_text", name=name)
        columns = len(rows[0])
        handle.seek(at)
        rest = b""
        factor: float | None = None
        scale: tuple[float, float] | None = None
        while True:
            read = handle.read(BLOCK_BYTES)
            block = rest + read
            if not block:
                return
            if read:
                end = block.rfind(b"\n") + 1
                if len(block) - end > MAX_LINE_BYTES and end == 0:
                    raise _refuse_line(name, line + 1, block[:MAX_LINE_BYTES])
                block, rest = block[:end], block[end:]
            else:
                rest = b""
            points = _parsed(block, columns, line + 1, name, style)
            if not bool(np.isfinite(points[:, :3]).all()):
                bad = int(np.flatnonzero(~np.isfinite(points[:, :3]).all(axis=1))[0])
                at_line = line + 1 + _line_of(block, bad)
                raise keyed(MESSAGES, "pointcloud.not_finite", name=name, line=at_line)
            intensity = rgb = None
            if columns in (4, 7):
                scale = scale or _intensity_scale(points[:, 3])
                intensity = _whole(points[:, 3] * scale[0] + scale[1])
            if columns in (6, 7):
                if factor is None and len(points):
                    factor = _colour_factor(points[:, -3:])
                rgb = _whole(points[:, -3:] * (factor or 1.0))
            if len(points):
                yield points[:, :3], np.zeros(len(points), dtype=np.uint8), intensity, rgb
            line += block.count(b"\n")
            check(len(block))
