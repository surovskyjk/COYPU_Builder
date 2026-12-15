"""Server-side profiles of slow requests (T-208, Part A): off unless `COYPU_PROFILE_DIR` names a folder.

A request that takes at least `COYPU_PROFILE_OVER_MS` (300 ms by default) is profiled while it runs. Its top
functions are written to `<folder>/<start time in ns>-<method>.txt`; the start time lets the timing summary of
the exit rehearsal match a sample to its profile. The profiler sees the event loop's thread, where the
commands do their work (`commands.run`); a function that runs in a worker thread is not in the profile."""

from __future__ import annotations

import cProfile
import io
import os
import pstats
import time
from dataclasses import dataclass
from pathlib import Path

ENV_DIR = "COYPU_PROFILE_DIR"
ENV_OVER_MS = "COYPU_PROFILE_OVER_MS"
DEFAULT_OVER_MS = 300.0
TOP_FUNCTIONS = 25


@dataclass
class RequestProfile:
    method: str
    folder: Path
    over_ms: float
    started_ns: int
    started: float
    profiler: cProfile.Profile

    def stop(self) -> None:
        self.profiler.disable()
        elapsed_ms = (time.perf_counter() - self.started) * 1000.0
        if elapsed_ms < self.over_ms:
            return
        stream = io.StringIO()
        stream.write(f"{self.method} {elapsed_ms:.1f} ms\n")
        stats = pstats.Stats(self.profiler, stream=stream)
        stats.sort_stats("tottime").print_stats(TOP_FUNCTIONS)
        self.folder.mkdir(parents=True, exist_ok=True)
        (self.folder / f"{self.started_ns}-{self.method}.txt").write_text(stream.getvalue(), encoding="utf-8")


def begin(method: str) -> RequestProfile | None:
    folder = os.environ.get(ENV_DIR)
    if not folder:
        return None
    try:
        over_ms = float(os.environ.get(ENV_OVER_MS, DEFAULT_OVER_MS))
    except ValueError:
        over_ms = DEFAULT_OVER_MS
    profiler = cProfile.Profile()
    started_ns = time.time_ns()
    started = time.perf_counter()
    try:
        profiler.enable()
    except ValueError:  # another request's profile is running: one profiler per process (Python 3.12+)
        return None
    return RequestProfile(method, Path(folder), over_ms, started_ns, started, profiler)


def end(profile: RequestProfile | None) -> None:
    if profile is not None:
        profile.stop()
