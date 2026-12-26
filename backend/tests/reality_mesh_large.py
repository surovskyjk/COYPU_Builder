"""One import of a mesh of 5 million triangles as `test_reality_mesh.py` measures it (T-319): a program of its
own, so that the memory it reads is that of the child process that does the work.

    python reality_mesh_large.py <file.obj or file.glb, which it writes>

It prints the seconds and the greatest memory (MB) of both processes.
"""

from __future__ import annotations

import json
import os
import sys
import threading
import time
from pathlib import Path


def main() -> None:
    import multiprocessing

    from coypu_io_gis.realitymesh import register_reality_mesh_readers, store
    from coypu_io_gis.sources.runner import run_import
    from coypu_kernel.crs import ProjectCRS
    from coypu_model.sources import ImportSettings, SourceKind
    from fixtures.synthetic.survey_mesh import WRITERS, survey
    from pointcloud_large import memory_mb

    register_reality_mesh_readers()
    path = Path(sys.argv[1])
    WRITERS[path.suffix[1:]](path, survey(1582, 800.0, 8192))
    peaks: dict[str, float] = {"child": 0.0}
    ended = threading.Event()

    def watch() -> None:
        while not ended.wait(0.1):
            for child in multiprocessing.active_children():
                if child.pid is not None:
                    peaks["child"] = max(peaks["child"], memory_mb(child.pid))

    watcher = threading.Thread(target=watch)
    watcher.start()
    settings = ImportSettings(horizontal_crs="EPSG:5514", insertion_point=(-740_000.0, -1_040_000.0, 200.0))

    def once() -> tuple[object, float]:
        began = time.monotonic()
        outcome = run_import(path, SourceKind.REALITY_MESH, settings, ProjectCRS(5514), {})
        (mesh,) = outcome.payloads.values()
        return mesh, time.monotonic() - began

    try:
        mesh, first_s = once()
        store.CACHE.forget()
        began = time.monotonic()
        held = store.CACHE.opened(mesh.key)
        open_s = time.monotonic() - began
        _again, second_s = once()
    finally:
        ended.set()
        watcher.join()
    finest = held.table["step"] == 0.0
    folder = store.CACHE.folder_of(mesh.key)
    print(
        json.dumps(
            {
                "triangles": int(mesh.triangles),
                "in_tiles": int(held.table["triangles"][finest].astype("i8").sum()),
                "all_levels": int(held.table["triangles"].astype("i8").sum()),
                "tiles": held.tiles,
                "file_mb": round(path.stat().st_size / 1e6),
                "cache_mb": round(sum(file.stat().st_size for file in folder.iterdir()) / 1e6),
                "first_s": round(first_s, 1),
                "second_s": round(second_s, 2),
                "open_s": round(open_s, 3),
                "child_mb": round(peaks["child"]),
                "parent_mb": round(memory_mb(os.getpid())),
            }
        )
    )


if __name__ == "__main__":
    main()
