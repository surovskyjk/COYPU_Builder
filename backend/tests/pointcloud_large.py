"""One import of a large scan as `test_pointcloud.py` measures it (T-314): a program of its own, so that the
memory it reads is that of the import and that of the child process that does the work.

    python pointcloud_large.py <file.las> <points>

It prints the seconds and the greatest memory (MB) of both processes, and fails when the display tiles do not
hold every point of the file once.
"""

from __future__ import annotations

import ctypes
import json
import sys
import threading
import time
from ctypes import wintypes
from pathlib import Path

import numpy as np


def memory_mb(pid: int) -> float:
    """The most memory a process has held at once, in MB: its peak working set. The address space that the
    numeric libraries reserve for their threads and never touch is not memory in use, so it is not counted."""
    if sys.platform != "win32":
        for line in Path(f"/proc/{pid}/status").read_text(encoding="ascii").splitlines():
            if line.startswith("VmHWM:"):
                return int(line.split()[1]) / 1000.0
        return 0.0

    class Counters(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("faults", wintypes.DWORD)] + [
            (name, ctypes.c_size_t)
            for name in ("peak_set", "set", "a", "b", "c", "d", "pagefile", "peak_pagefile")
        ]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.K32GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = kernel.OpenProcess(0x1000, False, pid)
    if not handle:
        return 0.0
    counters = Counters(cb=ctypes.sizeof(Counters))
    kernel.K32GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb)
    kernel.CloseHandle(handle)
    return counters.peak_set / 1e6


def main() -> None:
    import multiprocessing
    import os

    from coypu_io_gis.pointcloud import register_pointcloud_readers, store
    from coypu_io_gis.sources.runner import run_import
    from coypu_kernel.crs import ProjectCRS
    from coypu_model.sources import ImportSettings, SourceKind

    register_pointcloud_readers()
    path, count = Path(sys.argv[1]), int(sys.argv[2])
    peaks: dict[str, float] = {"child": 0.0}
    ended = threading.Event()

    def watch() -> None:
        while not ended.wait(0.1):
            for child in multiprocessing.active_children():
                if child.pid is not None:
                    peaks["child"] = max(peaks["child"], memory_mb(child.pid))

    watcher = threading.Thread(target=watch)
    watcher.start()

    def once() -> tuple[object, float]:
        began = time.monotonic()
        outcome = run_import(path, SourceKind.POINTCLOUD, ImportSettings(), ProjectCRS(5514), {})
        (cloud,) = outcome.payloads.values()
        return cloud, time.monotonic() - began

    try:
        cloud, first_s = once()
        store.forget()
        _again, second_s = once()
    finally:
        ended.set()
        watcher.join()
    held = store.opened(cloud.key)
    classes = np.zeros(256, dtype=np.int64)
    for index in range(held.tiles):
        classes += np.bincount(held.read(index).colour[:, 3], minlength=256)
    found = {
        "points": int(cloud.points),
        "in_tiles": int(held.table["count"].astype(np.int64).sum()),
        "classes": {str(code): int(classes[code]) for code in np.flatnonzero(classes)},
        "record": {str(code): n for code, n in cloud.classes.items()},
        "tiles": held.tiles,
        "first_s": round(first_s, 1),
        "second_s": round(second_s, 1),
        "child_mb": round(peaks["child"]),
        "parent_mb": round(memory_mb(os.getpid())),
    }
    print(json.dumps(found))
    if not found["points"] == found["in_tiles"] == count or found["classes"] != found["record"]:
        raise SystemExit("the tiles do not hold each point once")


if __name__ == "__main__":
    main()
