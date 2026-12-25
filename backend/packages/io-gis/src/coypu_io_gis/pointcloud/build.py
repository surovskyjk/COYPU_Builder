"""Making the display tiles of a scan (T-314): one pass over the file, in a child process for a large one.

`ensure_tiles` answers at once when this computer already holds the tiles of the same content read with the
same settings. Otherwise it builds them in a temporary folder of the cache and renames it when it is whole.
A file over `jobs.PROCESS_PARSE_BYTES` is read in a child process, which a cancel ends within the job poll.
The child cannot talk to its parent while it works, so it writes its percentage to a file in the temporary
folder, and the parent passes it on (`set_progress`).

Every point that passes the class filter, the no-data height and the clip is kept: nothing is thinned.
"""

from __future__ import annotations

import hashlib
import json
import math
import shutil
import tempfile
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import copy_context
from pathlib import Path
from typing import Any

import numpy as np

from coypu_io_gis.message_keys import MESSAGES
from coypu_io_gis.pointcloud import store
from coypu_io_gis.pointcloud.octree import MAX_SPAN_M, CloudTooWide, Points, write_tiles
from coypu_kernel.cancel import CancelToken
from coypu_kernel.messages import MessageError, keyed
from coypu_model.sources import ImportSettings

BUILD_VERSION = 1  # what the build makes of a file; bump it when that changes
BUILD_TARGET = "coypu_io_gis.pointcloud.build:build_job"
SPACE_PER_BYTE = {"las": 3.0, "laz": 24.0, "text": 3.0}  # the free disk a build needs, per byte of the file
SPACE_MIN_BYTES = 64 * 1024 * 1024
BUILD_S_PER_MIB = 5.5  # the time a build may take per MiB, with a floor of ten minutes: a scan is large
BUILD_FLOOR_S = 600.0
PROGRESS_FILE = "progress"
_PROGRESS_POLL_S = 0.5
_READ_SHARE = 50  # per cent of the work that is reading the file; the rest is sorting and writing

Progress = Callable[[str, int, int | None], None]
_progress: Progress | None = None


def set_progress(report: Progress | None) -> None:
    """Who hears of a build's progress: `report("tiles", per cent, 100)`, from a thread of the build's own
    context. The server gives its job's reporter at start-up."""
    global _progress
    _progress = report


def tiles_key(digest: str, settings: ImportSettings, transform: Any, clip_polygon: Any) -> str:
    """The name of the tiles of a file: a SHA-256 over its content's digest and everything its points depend
    on (the coordinate settings, both coordinate systems, the class filter, the clip and PROJ's version)."""
    import pyproj

    clip = None
    if clip_polygon is not None:
        import shapely

        clip = hashlib.sha256(shapely.to_wkb(clip_polygon)).hexdigest()
    parts = {
        "build": BUILD_VERSION,
        "format": store.FORMAT,
        "file": digest,
        "source_crs": transform.source_crs.crs.to_wkt(),
        "project_crs": transform.project_crs.crs.to_wkt(),
        "order": settings.coordinate_order,
        "native": transform.native_order,
        "unit": settings.linear_unit_m,
        "nodata": settings.nodata,
        "classes": None if settings.point_classes is None else sorted(settings.point_classes),
        "clip": clip,
        "proj": pyproj.proj_version_str,
    }
    return hashlib.sha256(json.dumps(parts, sort_keys=True).encode("utf-8")).hexdigest()


def _blocks(
    path: Path,
    name: str,
    form: str,
    settings: ImportSettings,
    transform: Any,
    clip_polygon: Any,
    tally: dict[str, Any],
    check: Callable[[int], None],
) -> Iterator[Points]:
    """The file's points in the project's coordinates, filtered and clipped, with what was left out counted
    in `tally`."""
    from coypu_io_gis.pointcloud.las_points import las_blocks
    from coypu_io_gis.pointcloud.text_points import text_blocks

    read = text_blocks if form == "text" else las_blocks
    wanted = None if settings.point_classes is None else np.asarray(settings.point_classes, dtype=np.int64)
    if clip_polygon is not None:
        from shapely import contains_xy
    present: set[int] = set()
    for xyz, cls, intensity, rgb in read(path, name, check):
        tally["total"] += len(xyz)
        present.update(int(code) for code in np.unique(cls))
        tally["present"] = sorted(present)
        keep = np.isfinite(xyz).all(axis=1)
        if not keep.all():
            raise keyed(MESSAGES, "pointcloud.bad_numbers", name=name)
        if wanted is not None:
            keep &= np.isin(cls, wanted)
        tally["selected"] += int(keep.sum())
        if settings.nodata is not None:
            keep &= xyz[:, 2] != settings.nodata
        tally["valid"] += int(keep.sum())
        world = transform(xyz[keep])
        if clip_polygon is not None:
            inside = contains_xy(clip_polygon, world[:, 0], world[:, 1])
            world = world[inside]
            keep[np.flatnonzero(keep)[~inside]] = False
        if not len(world):
            continue
        if not bool(np.isfinite(world).all()):
            raise keyed(MESSAGES, "pointcloud.not_in_crs", name=name)
        yield Points(
            world,
            cls[keep],
            None if intensity is None else intensity[keep],
            None if rgb is None else rgb[keep],
        )


class _Meter:
    """Counts the work done and writes the percentage to the build's folder."""

    def __init__(self, folder: Path, token: CancelToken) -> None:
        self._path = folder / PROGRESS_FILE
        self._token = token
        self._shown = -1
        self.total = 1.0
        self.done = 0.0

    def read(self, units: int) -> None:
        self._step(units, 0, _READ_SHARE)

    def build(self, units: int) -> None:
        self._step(units, _READ_SHARE, 100 - _READ_SHARE)

    def restart(self, total: float) -> None:
        self.total, self.done = max(1.0, total), 0.0

    def _step(self, units: int, base: int, share: int) -> None:
        self._token.check()
        self.done += units
        percent = base + int(share * min(1.0, self.done / self.total))
        if percent != self._shown:
            self._shown = percent
            try:
                self._path.write_bytes(str(percent).encode("ascii"))
            except OSError:  # the parent is reading it: the next step writes a newer one
                pass


def build_job(
    path: str,
    name: str,
    form: str,
    folder: str,
    key: str,
    settings: ImportSettings,
    transform: Any,
    clip_polygon: Any,
    token: CancelToken | None = None,
) -> str:
    """Builds the tiles in `folder` and answers what it found as JSON: a refusal's key and values, or the
    points read, selected, valid and kept. It runs in a child process, or in this one for a small file."""
    from coypu_io_gis.jobs import default_token

    source, target = Path(path), Path(folder)
    if token is None:
        token = default_token(name, source.stat().st_size)
    token.check()
    meter = _Meter(target, token)
    tally: dict[str, Any] = {"total": 0, "selected": 0, "valid": 0, "present": []}
    try:
        if form == "text":
            meter.restart(source.stat().st_size)
        else:
            from coypu_io_gis.pointcloud.las_points import check_header

            meter.restart(check_header(source, name))

        def blocks() -> Iterator[Points]:
            kept = 0
            for block in _blocks(source, name, form, settings, transform, clip_polygon, tally, meter.read):
                kept += len(block.xyz)
                yield block
            meter.restart(2 * kept)

        built = write_tiles(target, blocks(), meter.build)
        if built is not None:
            summary, table = built
            store.write_index(target, key, summary, table)
            tally["kept"] = summary.points
    except CloudTooWide:
        return _refusal(keyed(MESSAGES, "pointcloud.too_wide", name=name, limit=MAX_SPAN_M / 1000.0))
    except MessageError as exc:
        return _refusal(exc)
    return json.dumps(tally)


def _refusal(exc: MessageError) -> str:
    return json.dumps({"refused": exc.key, "args": exc.message_args})


def _answer(text: object, name: str) -> dict[str, Any]:
    """The child's answer, checked: it is refused unless it has exactly the form `build_job` writes."""
    damaged = keyed(MESSAGES, "pointcloud.child_reply", name=name)
    if type(text) is not str:
        raise damaged
    try:
        found = json.loads(text)
        if "refused" in found:
            key, args = found["refused"], found["args"]
            if not key.startswith("pointcloud.") or any(
                type(value) not in (str, int, float) or (type(value) is float and not math.isfinite(value))
                for value in args.values()
            ):
                raise damaged
            refusal = keyed(MESSAGES, key, **args)
        else:
            refusal = None
            counts = [found[field] for field in ("total", "selected", "valid")] + [found.get("kept", 0)]
            if any(type(value) is not int or value < 0 for value in counts):
                raise damaged
    except (ValueError, KeyError, TypeError, AttributeError, IndexError):
        raise damaged from None
    if refusal is not None:
        raise refusal
    return found


@contextmanager
def _watched(folder: Path) -> Iterator[None]:
    """Passes the percentage that a build writes to `folder` on, while the block runs. The thread has ended
    when the block has, so nothing holds the folder open."""
    if _progress is None:
        yield
        return
    ended = threading.Event()
    watcher = threading.Thread(target=copy_context().run, args=(_watch, folder, ended, _progress))
    watcher.start()
    try:
        yield
    finally:
        ended.set()
        watcher.join()


def _watch(folder: Path, ended: threading.Event, report: Progress) -> None:
    shown = -1
    while not ended.wait(_PROGRESS_POLL_S):
        try:
            percent = min(100, max(0, int((folder / PROGRESS_FILE).read_bytes()[:3])))
        except (OSError, ValueError):
            continue
        if percent != shown:
            shown = percent
            report("tiles", percent, 100)


def _check_space(root: Path, path: Path, form: str, name: str) -> None:
    needed = max(SPACE_MIN_BYTES, int(SPACE_PER_BYTE[form] * path.stat().st_size))
    free = shutil.disk_usage(root).free
    if free < needed:
        raise keyed(MESSAGES, "pointcloud.no_space", name=name, needed=needed / 1e9, free=free / 1e9)


def ensure_tiles(
    path: Path, name: str, form: str, key: str, settings: ImportSettings, transform: Any, clip_polygon: Any
) -> tuple[store.TileStore | None, dict[str, Any]]:
    """The tiles named `key`, built from the file at `path` when this computer has none; None with the counts
    of the read when no point is left. `form` is "las", "laz" or "text". Raises a keyed `ValueError` for a
    file that cannot be read, and `Cancelled` when its job is."""
    from coypu_io_gis import jobs

    held = store.opened(key)
    if held is not None:
        return held, {"kept": int(held.cloud.points)}
    root = store.cache_root()
    root.mkdir(parents=True, exist_ok=True)
    size = path.stat().st_size
    store.evict()
    _check_space(root, path, form, name)
    folder = Path(tempfile.mkdtemp(prefix=store.TEMP_PREFIX, dir=root))
    try:
        limit = max(BUILD_FLOOR_S, BUILD_S_PER_MIB * (size / 2**20))
        args = (str(path), name, form, str(folder), key, settings, transform, clip_polygon)
        with _watched(folder):
            if size > jobs.PROCESS_PARSE_BYTES:
                text = jobs.run_job(BUILD_TARGET, args, limit, name)
            else:
                text = build_job(*args, token=jobs.default_token(name, size))
        tally = _answer(text, name)
        if not tally.get("kept"):
            return None, tally
        (folder / PROGRESS_FILE).unlink(missing_ok=True)
        target = store.folder_of(key)
        if target.exists():  # a folder that was not whole, or a build that finished beside this one
            shutil.rmtree(target, ignore_errors=True)
        try:
            folder.rename(target)
        except OSError:
            if store.opened(key) is None:
                raise
        built = store.opened(key)
        if built is None or int(built.cloud.points) != tally["kept"]:
            raise keyed(MESSAGES, "pointcloud.child_reply", name=name)
        return built, tally
    finally:
        shutil.rmtree(folder, ignore_errors=True)
