"""Making the display tiles of a scan (T-314): one pass over the file, in a child process for a large one.

`ensure_tiles` answers at once when this computer already holds the tiles of the same content read with the
same settings. Otherwise it builds them in a temporary folder of the cache and renames it when it is whole.
A file over `jobs.PROCESS_PARSE_BYTES` is read in a child process, which a cancel ends within the job poll.
The child cannot talk to its parent while it works, so it writes its percentage to a file in the temporary
folder, and the parent passes it on (`tile_cache.set_progress`).

Every point that passes the class filter, the no-data height and the clip is kept: nothing is thinned.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import numpy as np

from coypu_io_gis.message_keys import MESSAGES
from coypu_io_gis.pointcloud import store
from coypu_io_gis.pointcloud.octree import MAX_SPAN_M, CloudTooWide, Points, write_tiles
from coypu_io_gis.tile_cache import Meter, Stamps, checked_answer, refusal_text, stamps, watched
from coypu_kernel.cancel import CancelToken
from coypu_kernel.messages import MessageError, keyed
from coypu_model.sources import ImportSettings

BUILD_VERSION = 2  # what the build makes of a file; bump it when that changes
BUILD_TARGET = "coypu_io_gis.pointcloud.build:build_job"
SPACE_PER_BYTE = {"las": 3.0, "laz": 24.0, "text": 3.0}  # the free disk a build needs, per byte of the file
SPACE_MIN_BYTES = 64 * 1024 * 1024
BUILD_S_PER_MIB = 5.5  # the time a build may take per MiB, with a floor of ten minutes: a scan is large
BUILD_FLOOR_S = 600.0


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
    meter = Meter(target, token)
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
    return refusal_text(exc.key, exc.message_args)


def _answer(text: object, name: str) -> dict[str, Any]:
    """The child's answer, checked: it is refused unless it has exactly the form `build_job` writes."""
    try:
        found, refused = checked_answer(text, "pointcloud.", ("total", "selected", "valid"))
        if type(found.get("kept", 0)) is not int:
            raise ValueError
    except ValueError:
        raise keyed(MESSAGES, "pointcloud.child_reply", name=name) from None
    if refused is not None:
        raise keyed(MESSAGES, refused[0], **refused[1])
    return found


def _check_space(root: Path, path: Path, form: str, name: str) -> None:
    needed = max(SPACE_MIN_BYTES, int(SPACE_PER_BYTE[form] * path.stat().st_size))
    free = shutil.disk_usage(root).free
    if free < needed:
        raise keyed(MESSAGES, "pointcloud.no_space", name=name, needed=needed / 1e9, free=free / 1e9)


def ensure_tiles(
    path: Path,
    name: str,
    form: str,
    key: str,
    settings: ImportSettings,
    transform: Any,
    clip_polygon: Any,
    seen: Stamps,
) -> tuple[store.TileStore | None, dict[str, Any]]:
    """The tiles named `key`, built from the file at `path` when this computer has none; None with the counts
    of the read when no point is left. `form` is "las", "laz" or "text". `seen` is the file's `stamps` from
    before `key` was made of its content: when they differ after the build, another file was read, and its
    tiles must not take this key, so the import is refused. Raises a keyed `ValueError` for a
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
    with store.CACHE.new_folder() as folder:
        limit = max(BUILD_FLOOR_S, BUILD_S_PER_MIB * (size / 2**20))
        args = (str(path), name, form, str(folder), key, settings, transform, clip_polygon)
        with watched(folder):
            if size > jobs.PROCESS_PARSE_BYTES:
                text = jobs.run_job(BUILD_TARGET, args, limit, name)
            else:
                text = build_job(*args, token=jobs.default_token(name, size))
        if stamps([path]) != seen:
            raise keyed(MESSAGES, "pointcloud.changed", name=name)
        tally = _answer(text, name)
        if not tally.get("kept"):
            return None, tally
        built = store.CACHE.take(folder, key)
        if built is None or int(built.cloud.points) != tally["kept"]:
            raise keyed(MESSAGES, "pointcloud.child_reply", name=name)
        return built, tally
