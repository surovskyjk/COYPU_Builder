"""The bridge's child process (T-236 contracts 3 and 4, ADR 0025 §7 and ADR 0013 §8).

`run_bridge` starts `<argv prefix> --background --factory-startup --python-exit-code 2 --python <bridge
script> -- <job file>`, reads its output and ends it:
- a `COYPU_PROGRESS {json}` line on stdout becomes a call of `on_progress(phase, done, total)`, on the calling
  thread, so a job's progress reaches its client as `job.progress`;
- the last `COYPU_RESULT {json}` line is the run's result; every other line goes to the job log, `job.log` in
  the job folder, with the user's home folder and name taken out;
- a cancel of `token` (or its deadline) kills the process tree at once: the child runs in its own process
  group on POSIX, and `taskkill /T /F` ends it with its children on Windows;
- a run that prints nothing, on stdout or stderr, for its silence limit is killed and refused with
  `render.silent`, which names the limit. Outside a frame the limit is `silence_timeout_s`. A frame renders
  from a `rendering` progress line whose `done` is below its `total` (the bridge announces each frame so,
  before it renders it) to the next progress line, and Blender prints nothing while Cycles samples it (F268):
  its limit is the job's remaining deadline, at most `FRAME_SILENCE_MAX_S`, taken when the frame starts;
- exit code 2 is `render.script_failed`, with the last 40 lines of stderr in the job log; any other non-zero
  code is `render.blender_failed`.

`run_process` is the same machinery for any program (FFmpeg's encode uses it). Only the process started here
and its descendants are ever stopped.
"""

from __future__ import annotations

import collections
import contextlib
import getpass
import json
import os
import queue
import re
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import IO, Any, Final

from coypu_io_render.job import FRAME_SILENCE_MAX_S
from coypu_io_render.message_keys import MESSAGES
from coypu_kernel.cancel import CancelToken
from coypu_kernel.messages import keyed

BRIDGE_SCRIPT: Final = Path(__file__).resolve().parent / "bridge" / "coypu_blender_bridge.py"
PROGRESS_PREFIX: Final = "COYPU_PROGRESS "
RENDERING: Final = "rendering"
RESULT_PREFIX: Final = "COYPU_RESULT "
LOG_FILE: Final = "job.log"
STDERR_TAIL: Final = 40
POLL_S: Final = 0.05
EOF_GRACE_S: Final = 2.0
KILL_WAIT_S: Final = 5.0
SCRIPT_FAILED_CODE: Final = 2
_WINDOWS = sys.platform == "win32"
_NEW_GROUP = 0x00000200  # CREATE_NEW_PROCESS_GROUP
_NO_WINDOW = 0x08000000  # CREATE_NO_WINDOW

ProgressFn = Callable[[str, int, "int | None"], None]
LineFn = Callable[[str, str], None]


@dataclass(frozen=True)
class OutputReport:
    """One output the script says it wrote: its path (as the job names it), its kind, its size and, for a
    sequence or a video, its frame count."""

    path: str
    kind: str
    width: int
    height: int
    frames: int | None = None


@dataclass(frozen=True)
class BridgeResult:
    outputs: tuple[OutputReport, ...]
    blender: str
    elapsed_s: float
    log_path: Path


def bridge_argv(prefix: Sequence[str], job_path: Path) -> list[str]:
    """The whole command line that runs the bridge script on `job_path` with the program `prefix` names."""
    return [
        *prefix,
        "--background",
        "--factory-startup",
        "--python-exit-code",
        str(SCRIPT_FAILED_CODE),
        "--python",
        str(BRIDGE_SCRIPT),
        "--",
        str(job_path),
    ]


class Scrubber:
    """Takes the user's home folder and name out of a log line (contract 7: the job log holds no user
    name)."""

    def __init__(self) -> None:
        home = str(Path.home())
        self._homes = sorted({home, home.replace("\\", "/")}, key=len, reverse=True) if len(home) > 3 else []
        try:
            user = getpass.getuser()
        except (OSError, KeyError, ImportError):
            user = ""
        self._user = re.compile(rf"(?<=[\\/]){re.escape(user)}(?=[\\/]|$)", re.IGNORECASE) if user else None

    def __call__(self, text: str) -> str:
        for home in self._homes:
            text = text.replace(home, "~")
        return self._user.sub("<user>", text) if self._user is not None else text


def _read(pipe: IO[bytes], stream: str, events: queue.Queue) -> None:
    """Puts each line of `pipe` on `events` as it comes; a line ends at a newline or a carriage return, so a
    program that redraws one status line (FFmpeg) is heard."""
    pending = b""
    try:
        while True:
            chunk = pipe.read1(65536) if hasattr(pipe, "read1") else pipe.read(1)  # type: ignore[attr-defined]
            if not chunk:
                break
            pending += chunk
            parts = re.split(rb"\r\n|\r|\n", pending)
            pending = parts.pop()
            for part in parts:
                events.put((stream, part.decode("utf-8", errors="replace")))
            if not parts:
                events.put((stream, None))  # output without a line end still counts as output
    except (OSError, ValueError):
        pass
    finally:
        if pending:
            events.put((stream, pending.decode("utf-8", errors="replace")))
        events.put((stream, EOFError))


def _popen(argv: Sequence[str], cwd: Path | None) -> subprocess.Popen:
    kwargs: dict[str, Any] = {}
    if _WINDOWS:
        kwargs["creationflags"] = _NEW_GROUP | _NO_WINDOW
    else:
        kwargs["start_new_session"] = True  # its own process group, so the whole tree can be killed
    return subprocess.Popen(
        list(argv),
        cwd=str(cwd) if cwd is not None else None,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        **kwargs,
    )


def kill_tree(process: subprocess.Popen) -> None:
    """Ends `process` and every process it started, at once, and waits for `process`."""
    if process.poll() is None:
        if _WINDOWS:
            with contextlib.suppress(OSError, subprocess.SubprocessError):
                subprocess.run(
                    ["taskkill", "/T", "/F", "/PID", str(process.pid)],
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    timeout=KILL_WAIT_S,
                    check=False,
                    creationflags=_NO_WINDOW,
                )
        else:
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.killpg(process.pid, signal.SIGKILL)
    with contextlib.suppress(OSError):
        process.kill()  # the parent alone, if the tree kill could not reach it
    with contextlib.suppress(subprocess.TimeoutExpired):
        process.wait(KILL_WAIT_S)


def run_process(
    argv: Sequence[str],
    *,
    on_line: LineFn,
    token: CancelToken | None,
    silence_timeout_s: float,
    cwd: Path | None = None,
    program: str = "Blender",
    silence_limit: Callable[[], float] | None = None,
) -> tuple[int, list[str]]:
    """Runs `argv` to its end and returns its exit code and the last lines of its stderr. Each line of output
    goes to `on_line(stream, text)` on this thread. Raises `Cancelled` (or `DeadlineExceeded`) when `token`
    ends the run, and `render.silent` when it prints nothing for its silence limit; in both cases the process
    tree is killed first. The limit is `silence_limit()` when given, read at each poll, else
    `silence_timeout_s`."""
    if token is not None:
        token.check()
    try:
        process = _popen(argv, cwd)
    except OSError as exc:
        raise keyed(
            MESSAGES, "render.cannot_start", program=program, reason=exc.strerror or str(exc)
        ) from None
    events: queue.Queue = queue.Queue()
    readers = [
        threading.Thread(target=_read, args=(process.stdout, "stdout", events), daemon=True),
        threading.Thread(target=_read, args=(process.stderr, "stderr", events), daemon=True),
    ]
    for reader in readers:
        reader.start()
    tail: collections.deque[str] = collections.deque(maxlen=STDERR_TAIL)
    open_streams = {"stdout", "stderr"}
    last_output = time.monotonic()
    exited_at: float | None = None
    try:
        while True:
            if not open_streams:
                with contextlib.suppress(subprocess.TimeoutExpired):
                    process.wait(POLL_S)  # both pipes are closed: returns as soon as the process ends
                stream, text = "", None
            else:
                try:
                    stream, text = events.get(timeout=POLL_S)
                except queue.Empty:
                    stream, text = "", None
            if stream:
                if text is EOFError:
                    open_streams.discard(stream)
                else:
                    last_output = time.monotonic()
                    if text is not None:
                        if stream == "stderr":
                            tail.append(text)
                        on_line(stream, text)
            if token is not None and (token.cancelled or token.expired()):
                kill_tree(process)
                token.check()
            now = time.monotonic()
            if process.poll() is not None:
                exited_at = exited_at if exited_at is not None else now
                if not open_streams or now - exited_at > EOF_GRACE_S:
                    break
            else:
                limit = silence_limit() if silence_limit is not None else silence_timeout_s
                if now - last_output > limit:
                    kill_tree(process)
                    raise keyed(MESSAGES, "render.silent", seconds=round(limit, 3))
    except BaseException:
        kill_tree(process)
        raise
    finally:
        for pipe in (process.stdout, process.stderr):
            with contextlib.suppress(OSError):
                if pipe is not None:
                    pipe.close()
    return int(process.returncode), list(tail)


def _report(payload: Any) -> tuple[tuple[OutputReport, ...], str]:
    outputs = tuple(
        OutputReport(
            path=str(item["path"]),
            kind=str(item["kind"]),
            width=int(item["width"]),
            height=int(item["height"]),
            frames=int(item["frames"]) if item.get("frames") is not None else None,
        )
        for item in payload["outputs"]
    )
    return outputs, str(payload.get("blender", ""))


def run_bridge(
    argv: Sequence[str],
    job_path: Path,
    on_progress: ProgressFn | None,
    token: CancelToken | None,
    silence_timeout_s: float,
    frame_silence_max_s: float = FRAME_SILENCE_MAX_S,
) -> BridgeResult:
    """Runs the bridge script on `job_path` with the program `argv` names (an argv prefix: `[blender]`, or
    `[python, fake_blender.py]` in the tests). See the module's docstring for what it does with the run;
    `frame_silence_max_s` caps the silence limit of a frame."""
    started = time.perf_counter()
    folder = job_path.parent
    log_path = folder / LOG_FILE
    scrub = Scrubber()
    result: list[Any] = []
    frame: list[float] = []  # the silence limit of the frame that renders now; empty outside a frame

    def frame_limit() -> float:
        remaining = token.remaining_s() if token is not None else None
        return frame_silence_max_s if remaining is None else min(remaining, frame_silence_max_s)

    def limit() -> float:
        return frame[0] if frame else silence_timeout_s

    with open(log_path, "w", encoding="utf-8", newline="\n") as log:

        def on_line(stream: str, text: str) -> None:
            if stream == "stdout" and text.startswith(PROGRESS_PREFIX):
                try:
                    payload = json.loads(text[len(PROGRESS_PREFIX) :])
                    phase, done = str(payload["phase"]), int(payload["done"])
                    total = payload.get("total")
                    total = int(total) if total is not None else None
                except (ValueError, KeyError, TypeError):
                    log.write(f"[{stream}] {scrub(text)}\n")
                    return
                frame.clear()
                if phase == RENDERING and total is not None and done < total:
                    frame.append(frame_limit())
                if on_progress is not None:
                    on_progress(phase, done, total)
                return
            if stream == "stdout" and text.startswith(RESULT_PREFIX):
                result.append(text[len(RESULT_PREFIX) :])
                return
            log.write(f"[{stream}] {scrub(text)}\n")

        code, tail = run_process(
            bridge_argv(argv, job_path),
            on_line=on_line,
            token=token,
            silence_timeout_s=silence_timeout_s,
            cwd=folder,
            silence_limit=limit,
        )
        if code == SCRIPT_FAILED_CODE:
            log.write(f"--- the last {len(tail)} lines of stderr ---\n")
            log.writelines(f"{scrub(line)}\n" for line in tail)
            raise keyed(MESSAGES, "render.script_failed")
        if code != 0:
            raise keyed(MESSAGES, "render.blender_failed", code=code)
    if not result:
        raise keyed(MESSAGES, "render.no_result")
    try:
        outputs, blender = _report(json.loads(result[-1]))
    except (ValueError, KeyError, TypeError) as exc:
        raise keyed(MESSAGES, "render.bad_result", reason=type(exc).__name__) from None
    return BridgeResult(outputs, blender, time.perf_counter() - started, log_path)
