"""The stage table of an IFC export (T-247 contract 3).

The export child times its stages by `time.perf_counter`: the payload read (`read`); the build of each track's
pieces, by kind (`build/<design id>/rails`, `build/<design id>/corridor`); the entities made from them
(`entities/<design id>/<kind>`); the alignments, the junctions, the work schedule and the terrain; and the
file's write (`write`). The table is off unless `COYPU_IFC_STAGE_LOG` names a file. The child then writes the
table there as JSON when the export ends, with its resident memory when the job started and its peak. It is
the child's own log: nothing of it goes on the wire or into the job's report.
"""

from __future__ import annotations

import json
import os
import sys
import time
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final, TypeVar

STAGE_LOG_VARIABLE: Final = "COYPU_IFC_STAGE_LOG"
"""The environment variable that names the file the export child writes its stage table to."""
READ: Final = "read"
WRITE: Final = "write"
ALIGNMENTS: Final = "alignments"
JUNCTIONS: Final = "junctions"
SCHEDULE: Final = "schedule"
TERRAIN: Final = "terrain"
RAILS: Final = "rails"
CORRIDOR: Final = "corridor"
OBJECTS: Final = "objects"
STRUCTURES: Final = "structures"
QUANTITIES: Final = "quantities"
"""T-224 B's stages: the placed objects, the structures' bodies and products, and the quantity sets (with
the records, when the job computes them)."""

T = TypeVar("T")


def build_stage(design_id: str, kind: str) -> str:
    return f"build/{design_id}/{kind}"


def entities_stage(design_id: str, kind: str) -> str:
    return f"entities/{design_id}/{kind}"


@dataclass
class StageClock:
    """The seconds spent in each stage, by name, in the order the stages first ran. A stage that runs more
    than once adds up."""

    seconds: dict[str, float] = field(default_factory=dict)

    def add(self, name: str, elapsed: float) -> None:
        self.seconds[name] = self.seconds.get(name, 0.0) + elapsed

    def spent(self, name: str) -> float:
        return self.seconds.get(name, 0.0)

    @contextmanager
    def stage(self, name: str) -> Iterator[None]:
        started = time.perf_counter()
        try:
            yield
        finally:
            self.add(name, time.perf_counter() - started)

    def timed(self, name: str, items: Iterable[T]) -> Iterator[T]:
        """The items of `items`, the time taken to produce each one added to `name`: the build of a piece
        that a generator makes when it is asked for."""
        iterator = iter(items)
        while True:
            started = time.perf_counter()
            try:
                item = next(iterator)
            except StopIteration:
                self.add(name, time.perf_counter() - started)
                return
            self.add(name, time.perf_counter() - started)
            yield item


_CLOCK: ContextVar[StageClock | None] = ContextVar("coypu_ifc_stage_clock", default=None)


@contextmanager
def recording(clock: StageClock) -> Iterator[StageClock]:
    """Makes `clock` the one `current` gives inside the block: the export child's."""
    token = _CLOCK.set(clock)
    try:
        yield clock
    finally:
        _CLOCK.reset(token)


def current() -> StageClock:
    """The stage clock in effect, or a new one that nobody reads."""
    clock = _CLOCK.get()
    return StageClock() if clock is None else clock


def memory_bytes() -> tuple[int | None, int | None]:
    """This process's resident memory and its peak, in bytes: the working set and the peak working set on
    Windows, `VmRSS` and `VmHWM` on Linux (which, unlike `ru_maxrss`, a spawned child does not inherit from
    its parent), and only the peak resident set size elsewhere. None where the system does not say."""
    try:
        if sys.platform.startswith("linux"):
            values: dict[str, int] = {}
            with open("/proc/self/status", encoding="ascii") as status:
                for line in status:
                    name, _, rest = line.partition(":")
                    if name in ("VmRSS", "VmHWM"):
                        values[name] = int(rest.split()[0]) * 1024
            return values.get("VmRSS"), values.get("VmHWM")
        if sys.platform == "win32":
            return _windows_memory()
        import resource

        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return None, int(peak) * (1 if sys.platform == "darwin" else 1024)
    except (OSError, ValueError, AttributeError, ImportError):
        return None, None


def _windows_memory() -> tuple[int | None, int | None]:
    import ctypes
    from ctypes import wintypes

    class Counters(ctypes.Structure):
        _fields_ = [
            ("cb", wintypes.DWORD),
            ("PageFaultCount", wintypes.DWORD),
            ("PeakWorkingSetSize", ctypes.c_size_t),
            ("WorkingSetSize", ctypes.c_size_t),
            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
            ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
            ("PagefileUsage", ctypes.c_size_t),
            ("PeakPagefileUsage", ctypes.c_size_t),
        ]

    counters = Counters()
    counters.cb = ctypes.sizeof(Counters)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    psapi = ctypes.WinDLL("psapi", use_last_error=True)
    psapi.GetProcessMemoryInfo.argtypes = (wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD)
    psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
    if not psapi.GetProcessMemoryInfo(kernel32.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
        return None, None
    return int(counters.WorkingSetSize), int(counters.PeakWorkingSetSize)


def write_log(clock: StageClock, idle_bytes: int | None) -> None:
    """Writes the stage table to the file `COYPU_IFC_STAGE_LOG` names, when it names one. A log that cannot be
    written is left out: the table is a measurement, never a reason for an export to fail."""
    target = os.environ.get(STAGE_LOG_VARIABLE)
    if not target:
        return
    _resident, peak = memory_bytes()
    table = {
        "stages": [[name, seconds] for name, seconds in clock.seconds.items()],
        "idle_bytes": idle_bytes,
        "peak_bytes": peak,
    }
    try:
        Path(target).write_bytes(json.dumps(table, allow_nan=False).encode("utf-8"))
    except OSError:
        pass
