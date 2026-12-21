"""A fake Blender for the bridge's tests (T-236 criterion 3): a small program that answers `--version`, reads
the job file after `--`, follows the progress protocol and writes outputs of the right size.

It runs as `python fake_blender.py <Blender's arguments>`, so it needs no executable wrapper.
`FAKE_BLENDER_MODE` picks what it does:
- `ok`: every output, of the requested size;
- `crash`: some lines on stderr, then exit 2, as Blender does when the bridge script raises;
- `exit3`: exit 3, as a Blender that fails on its own;
- `silent`: prints nothing and sleeps for a minute;
- `bad_size`: every PNG one pixel wider than asked;
- `spawn_child`: starts a child that ignores termination, then reports progress slowly for a minute;
- `slow`: as `ok`, with 50 ms per frame;
- `no_result`: as `ok`, without the `COYPU_RESULT` line;
- `silent_frame`: as `ok`, with every frame silent for `FAKE_BLENDER_SILENCE_S` seconds (60 by default)
  between its announcement and the next progress line, as Cycles is while it samples;
- `silent_after_frame`: as `ok`, silent for `FAKE_BLENDER_SILENCE_S` seconds after each still's last
  `rendering` line, outside any frame.

Run with FFmpeg's arguments (`-version`, or `-framerate ... -i ... <output>`), it is a fake FFmpeg.

`FAKE_BLENDER_VERSION` is the version `--version` prints (4.2.0 by default). `FAKE_BLENDER_PIDS` names a file
the fake writes its own process id into, then its child's, one per line. `FAKE_BLENDER_MP4_FRAMES` makes an
encode write a video of that many frames, whatever it was given. `FAKE_BLENDER_WORK` names a file the fake
writes the seconds of its own work into (from its first statement to its result line), which a real Blender
would spend starting and rendering. Standard library only.
"""

from __future__ import annotations

import time

STARTED = time.perf_counter()

import json  # noqa: E402 - after the start time: the imports stand for Blender's own start
import os  # noqa: E402
import re  # noqa: E402
import struct  # noqa: E402
import subprocess  # noqa: E402
import sys  # noqa: E402
import zlib  # noqa: E402
from pathlib import Path  # noqa: E402

PROGRESS = "COYPU_PROGRESS "
RESULT = "COYPU_RESULT "
CHILD = (
    "import signal, sys, time\n"
    "for name in ('SIGTERM', 'SIGINT', 'SIGBREAK', 'SIGHUP'):\n"
    "    if hasattr(signal, name):\n"
    "        signal.signal(getattr(signal, name), signal.SIG_IGN)\n"
    "time.sleep(60)\n"
)


def progress(phase: str, done: int, total: int | None) -> None:
    print(PROGRESS + json.dumps({"phase": phase, "done": done, "total": total}), flush=True)


def png(width: int, height: int) -> bytes:
    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

    rows = (b"\x00" + b"\x00" * (3 * width)) * height
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(rows, 1))
        + chunk(b"IEND", b"")
    )


def box(kind: bytes, body: bytes) -> bytes:
    return struct.pack(">I", 8 + len(body)) + kind + body


def mp4(frames: int) -> bytes:
    """An MP4 skeleton: `ftyp`, then a video track whose `stsz` box counts `frames` samples."""
    hdlr = box(b"hdlr", b"\x00\x00\x00\x00" + b"\x00\x00\x00\x00" + b"vide" + b"\x00" * 13)
    stsz = box(b"stsz", b"\x00\x00\x00\x00" + struct.pack(">II", 0, frames) + b"\x00\x00\x00\x10" * frames)
    track = box(b"trak", box(b"mdia", hdlr + box(b"minf", box(b"stbl", stsz))))
    return box(b"ftyp", b"isom\x00\x00\x02\x00isomiso2avc1mp41") + box(b"moov", track) + box(b"mdat", b"")


def resolve(folder: Path, name: str) -> Path:
    path = Path(name)
    return path if path.is_absolute() else folder / path


def write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def record_pid(pid: int) -> None:
    target = os.environ.get("FAKE_BLENDER_PIDS")
    if target:
        with open(target, "a", encoding="ascii") as out:
            out.write(f"{pid}\n")


def poses_count(path: Path) -> int:
    data = path.read_bytes()
    (length,) = struct.unpack_from("<I", data, 0)
    header = json.loads(data[4 : 4 + length].decode("utf-8"))
    assert header["schema"] == "coypu/render_poses/1", header
    return int(header["frame_count"])


def frames_in(folder: Path, pattern: str) -> int:
    match = re.fullmatch(r"(.*)%0(\d+)d(.*)", pattern)
    assert match is not None, pattern
    expression = re.compile(
        re.escape(match.group(1)) + r"\d{" + match.group(2) + "}" + re.escape(match.group(3))
    )
    return sum(1 for entry in folder.iterdir() if expression.fullmatch(entry.name))


def run(job_path: Path, mode: str) -> int:
    folder = job_path.parent
    job = json.loads(job_path.read_text(encoding="utf-8"))
    widen = 1 if mode == "bad_size" else 0
    delay = 0.05 if mode == "slow" else 0.0
    silence = float(os.environ.get("FAKE_BLENDER_SILENCE_S", "60"))
    progress("loading", 0, 1)
    progress("loading", 1, 1)
    units = sum(
        output["last"] - output["first"] + 1
        if output["kind"] == "frames"
        else int(output["kind"] != "encode")
        for output in job["outputs"]
    )
    rendered = 0
    reported = []
    for written, output in enumerate(job["outputs"], start=1):
        kind = output["kind"]
        if kind in ("still", "panorama"):
            width = output["width"]
            height = output["height"] if kind == "still" else width // 2
            progress("rendering", rendered, units)
            if mode == "silent_frame":
                time.sleep(silence)
            write(resolve(folder, output["path"]), png(width + widen, height))
            rendered += 1
            progress("rendering", rendered, units)
            if mode == "silent_after_frame":
                time.sleep(silence)
            reported.append({"path": output["path"], "kind": kind, "width": width, "height": height})
        elif kind == "frames":
            count = poses_count(resolve(folder, output["poses"]))
            assert 0 <= output["first"] <= output["last"] < count, (output, count)
            target = resolve(folder, output["folder"])
            frame_png = png(output["width"] + widen, output["height"])
            for frame in range(output["first"], output["last"] + 1):
                progress("rendering", rendered, units)
                time.sleep(silence if mode == "silent_frame" else delay)
                write(target / f"frame_{frame:06d}.png", frame_png)
                rendered += 1
            progress("rendering", rendered, units)
            reported.append(
                {
                    "path": output["folder"],
                    "kind": "frames",
                    "width": output["width"],
                    "height": output["height"],
                    "frames": output["last"] - output["first"] + 1,
                }
            )
        elif kind == "encode":
            given = frames_in(resolve(folder, output["frames_folder"]), output["pattern"])
            frames = int(os.environ.get("FAKE_BLENDER_MP4_FRAMES", given))
            progress("encoding", 0, given)
            for frame in range(given):
                progress("encoding", frame + 1, given)
            write(resolve(folder, output["path"]), mp4(frames))
            reported.append(
                {"path": output["path"], "kind": "video", "width": 16, "height": 16, "frames": frames}
            )
        progress("writing", written, len(job["outputs"]))
    print(f"Read prefs: {Path.home() / 'prefs' / 'userpref.blend'}", flush=True)
    print("Fra:1 Mem:1.00M | Finished", flush=True)
    if mode == "no_result":
        return 0
    work = os.environ.get("FAKE_BLENDER_WORK")
    if work:
        Path(work).write_bytes(f"{time.perf_counter() - STARTED:.6f}".encode("ascii"))
    print(RESULT + json.dumps({"outputs": reported, "blender": "4.2.0"}), flush=True)
    return 0


def ffmpeg(argv: list[str]) -> int:
    """FFmpeg's part: `-framerate <fps> [-start_number <n>] -i <folder>/frame_%06d.png ... <output>`. Its
    status goes to stderr as lines that end in a carriage return, as FFmpeg's do."""
    pattern = Path(argv[argv.index("-i") + 1])
    frames = frames_in(pattern.parent, pattern.name)
    for frame in range(1, frames + 1):
        sys.stderr.write(f"frame={frame:5d} fps=0.0 q=0.0 size=0kB\r")
        sys.stderr.flush()
    sys.stderr.write("\n")
    write(Path(argv[-1]), mp4(int(os.environ.get("FAKE_BLENDER_MP4_FRAMES", frames))))
    return 0


def main(argv: list[str]) -> int:
    mode = os.environ.get("FAKE_BLENDER_MODE", "ok")
    if "-version" in argv:
        print("ffmpeg version 6.1-fake Copyright (c) the fake's authors", flush=True)
        return 0
    if "-framerate" in argv:
        return ffmpeg(argv)
    if "--version" in argv:
        print(
            f"Blender {os.environ.get('FAKE_BLENDER_VERSION', '4.2.0')}\n\tbuild date: 2026-01-01", flush=True
        )
        return 0
    record_pid(os.getpid())
    job_path = Path(argv[argv.index("--") + 1])
    print("Blender 4.2.0 (fake)", flush=True)
    if mode == "crash":
        for line in range(45):
            print(f"Traceback line {line}", file=sys.stderr, flush=True)
        return 2
    if mode == "exit3":
        return 3
    if mode == "silent":
        time.sleep(60)
        return 0
    if mode == "spawn_child":
        child = subprocess.Popen(
            [sys.executable, "-c", CHILD],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        record_pid(child.pid)
        for step in range(300):
            progress("rendering", step, 300)
            time.sleep(0.2)
        return 0
    return run(job_path, mode)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
