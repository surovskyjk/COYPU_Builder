"""The output checks after a run (T-236 contract 5, ADR 0025 §7).

Every output the job asks for, and every output the script reports, must exist:
- a PNG must have the requested size, read from its IHDR chunk;
- an MP4 must start with an `ftyp` box, and its video track's sample count (the `stsz` box) must match the
  frame count the script reported and the frames it was given.

A missing or wrong output fails the job with `render.output_invalid {path, why}`.
"""

from __future__ import annotations

import struct
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from coypu_io_render.job import (
    EncodeOutput,
    FramesOutput,
    PanoramaOutput,
    RenderJob,
    StillOutput,
    resolve,
)
from coypu_io_render.message_keys import MESSAGES
from coypu_io_render.process import BridgeResult
from coypu_kernel.messages import MessageError, keyed

PNG_SIGNATURE: Final = b"\x89PNG\r\n\x1a\n"
_CONTAINERS: Final = {b"moov", b"trak", b"mdia", b"minf", b"stbl"}


@dataclass(frozen=True)
class CheckedOutput:
    """One checked output: its kind, its file or folder, its size and, for a sequence or a video, its
    frames."""

    kind: str
    path: Path
    width: int
    height: int
    frames: int | None = None


def png_size(path: Path) -> tuple[int, int] | None:
    """The width and height of the PNG at `path` from its IHDR chunk; None when it is not a PNG."""
    try:
        with open(path, "rb") as source:
            head = source.read(24)
    except OSError:
        return None
    if len(head) < 24 or head[:8] != PNG_SIGNATURE or head[12:16] != b"IHDR":
        return None
    width, height = struct.unpack(">II", head[16:24])
    return int(width), int(height)


def _boxes(data: bytes, start: int, end: int) -> Iterator[tuple[bytes, int, int]]:
    """The ISO base media boxes between `start` and `end`: (type, body start, box end)."""
    at = start
    while at + 8 <= end:
        size, kind = struct.unpack_from(">I4s", data, at)
        header = 8
        if size == 1 and at + 16 <= end:
            (size,) = struct.unpack_from(">Q", data, at + 8)
            header = 16
        elif size == 0:
            size = end - at
        if size < header or at + size > end:
            return
        yield kind, at + header, at + size
        at += size


def _video_samples(data: bytes, start: int, end: int) -> int | None:
    for kind, body, box_end in _boxes(data, start, end):
        if kind == b"trak":
            handler = _find(data, body, box_end, (b"mdia", b"hdlr"))
            if handler is not None and data[handler + 8 : handler + 12] == b"vide":
                stsz = _find(data, body, box_end, (b"mdia", b"minf", b"stbl", b"stsz"))
                if stsz is not None and stsz + 12 <= box_end:
                    (count,) = struct.unpack_from(">I", data, stsz + 8)
                    return int(count)
        elif kind in _CONTAINERS:
            found = _video_samples(data, body, box_end)
            if found is not None:
                return found
    return None


def _find(data: bytes, start: int, end: int, path: tuple[bytes, ...]) -> int | None:
    for kind, body, box_end in _boxes(data, start, end):
        if kind == path[0]:
            return body if len(path) == 1 else _find(data, body, box_end, path[1:])
    return None


def mp4_frames(path: Path) -> tuple[bool, int | None]:
    """Whether the file at `path` starts with an `ftyp` box, and its video track's sample count (None when
    the file holds no readable `stsz` box, as a fragmented MP4 does)."""
    try:
        data = path.read_bytes()
    except OSError:
        return False, None
    if len(data) < 8 or data[4:8] != b"ftyp":
        return False, None
    return True, _video_samples(data, 0, len(data))


def invalid(path: Path | str, why: str) -> MessageError:
    return keyed(MESSAGES, "render.output_invalid", path=str(path), why=why)


def check_png(path: Path, width: int, height: int) -> None:
    if not path.is_file():
        raise invalid(path, "missing")
    size = png_size(path)
    if size is None:
        raise invalid(path, "not a PNG file")
    if size != (width, height):
        raise invalid(path, f"{size[0]} × {size[1]} pixels, not {width} × {height}")


def check_mp4(path: Path, frames: int, reported: int | None) -> None:
    if not path.is_file():
        raise invalid(path, "missing")
    is_mp4, samples = mp4_frames(path)
    if not is_mp4:
        raise invalid(path, "not an MP4 file")
    if reported is not None and reported != frames:
        raise invalid(path, f"{reported} frames reported, not {frames}")
    if samples is not None and samples != frames:
        raise invalid(path, f"{samples} frames, not {frames}")


def frame_name(index: int) -> str:
    return f"frame_{index:06d}.png"


def check_outputs(
    job: RenderJob, folder: Path, result: BridgeResult, encode_frames: dict[int, int] | None = None
) -> tuple[CheckedOutput, ...]:
    """Checks every output of `job` (paths relative to `folder`) against the files and against `result`, in
    the job's order: each must be on disk with its size and in the script's report. `encode_frames` gives, by
    output index, the number of frames an encode was given."""
    reported = {str(resolve(folder, item.path)): item for item in result.outputs}
    checked: list[CheckedOutput] = []
    for index, output in enumerate(job.outputs):
        if isinstance(output, StillOutput | PanoramaOutput):
            path = resolve(folder, output.path)
            width = output.width
            height = output.height if isinstance(output, StillOutput) else output.width // 2
            check_png(path, width, height)
            if str(path) not in reported:
                raise invalid(path, "not reported")
            kind = "still" if isinstance(output, StillOutput) else "panorama"
            checked.append(CheckedOutput(kind, path, width, height))
        elif isinstance(output, FramesOutput):
            target = resolve(folder, output.folder)
            for frame in range(output.first, output.last + 1):
                check_png(target / frame_name(frame), output.width, output.height)
            count = output.last - output.first + 1
            item = reported.get(str(target))
            if item is None:
                raise invalid(target, "not reported")
            if item.frames is not None and item.frames != count:
                raise invalid(target, f"{item.frames} frames reported, not {count}")
            checked.append(CheckedOutput("frames", target, output.width, output.height, count))
        elif isinstance(output, EncodeOutput):
            path = resolve(folder, output.path)
            item = reported.get(str(path))
            if item is None:
                raise invalid(path, "not reported")
            expected = (encode_frames or {}).get(index, item.frames if item.frames is not None else 0)
            check_mp4(path, expected, item.frames)
            checked.append(CheckedOutput("video", path, item.width, item.height, expected))
    for name in reported:
        if not Path(name).exists():
            raise invalid(name, "missing")
    return tuple(checked)
