"""The encode of a PNG sequence to MP4 (T-236 contract 6, ADR 0025 §7): through Blender, so a user with
Blender needs nothing else, or through a configured FFmpeg.

The sequence is `frame_%06d.png` in one folder, contiguous from its first frame (T-235 B's sequences start at
any frame). Through Blender, the encode is a job of the bridge script with one `encode` output. Through FFmpeg
it runs as `-framerate <fps> -i frame_%06d.png -c:v libx264 -pix_fmt yuv420p -crf 18`, with its status lines
as `encoding` progress.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from pathlib import Path
from typing import Final

from coypu_io_render.job import FRAME_PATTERN, EncodeOutput, RenderJob, RenderSettings
from coypu_io_render.message_keys import MESSAGES
from coypu_io_render.process import ProgressFn, Scrubber, run_process
from coypu_kernel.cancel import CancelToken
from coypu_kernel.messages import keyed

FRAME_FILE: Final = re.compile(r"^frame_(\d{6})\.png$")
_FFMPEG_FRAME: Final = re.compile(r"frame=\s*(\d+)")


def frame_indices(folder: Path) -> list[int]:
    """The indices of the contiguous `frame_%06d.png` sequence in `folder`. Refused with `render.no_frames`
    when there is none, and with `render.frames_gap` when a frame is missing between the first and the
    last."""
    try:
        names = [entry.name for entry in folder.iterdir() if entry.is_file()]
    except OSError:
        names = []
    indices = sorted(int(match.group(1)) for name in names if (match := FRAME_FILE.match(name)))
    if not indices:
        raise keyed(MESSAGES, "render.no_frames", folder=str(folder))
    for expected, found in zip(range(indices[0], indices[-1] + 1), indices, strict=False):
        if expected != found:
            raise keyed(MESSAGES, "render.frames_gap", folder=str(folder), frame=expected)
    return indices


def blender_job(frames_dir: Path, fps: int, path: str, silence_timeout_s: float) -> RenderJob:
    """The bridge job that encodes the sequence in `frames_dir` into `path` (relative to the job folder)."""
    return RenderJob(
        outputs=(
            EncodeOutput(frames_folder=str(frames_dir), pattern=FRAME_PATTERN, fps=int(fps), path=path),
        ),
        render=RenderSettings(samples=1),
        silence_timeout_s=silence_timeout_s,
    )


def ffmpeg_argv(ffmpeg: str, frames_dir: Path, first: int, fps: int, path: Path) -> list[str]:
    return [
        ffmpeg,
        "-nostdin",
        "-y",
        "-framerate",
        str(int(fps)),
        "-start_number",
        str(int(first)),
        "-i",
        str(frames_dir / FRAME_PATTERN),
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-crf",
        "18",
        str(path),
    ]


def run_ffmpeg(
    argv: Sequence[str],
    frames: int,
    on_progress: ProgressFn | None,
    token: CancelToken | None,
    silence_timeout_s: float,
    log_path: Path,
) -> None:
    """Runs FFmpeg's encode. Its `frame=` status lines become `encoding` progress; a non-zero exit is refused
    with `render.ffmpeg_failed`."""
    scrub = Scrubber()
    with open(log_path, "w", encoding="utf-8", newline="\n") as log:
        if on_progress is not None:
            on_progress("encoding", 0, frames)

        def on_line(stream: str, text: str) -> None:
            match = _FFMPEG_FRAME.search(text)
            if match is not None and on_progress is not None:
                on_progress("encoding", min(int(match.group(1)), frames), frames)
            log.write(f"[{stream}] {scrub(text)}\n")

        code, _tail = run_process(
            argv, on_line=on_line, token=token, silence_timeout_s=silence_timeout_s, program="FFmpeg"
        )
    if code != 0:
        raise keyed(MESSAGES, "render.ffmpeg_failed", code=code)
