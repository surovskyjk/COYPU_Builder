"""Making the display tiles of a photogrammetric mesh (T-319), in a child process for a large one.

`ensure_tiles` answers at once when this computer already holds the tiles of the same files read with the same
settings. Otherwise it builds them in a temporary folder of the cache, which `tile_cache` moves to its place
when it is whole. A file over `jobs.PROCESS_PARSE_BYTES` is read in a child process, which a cancel ends.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import numpy as np

from coypu_io_gis.message_keys import MESSAGES
from coypu_io_gis.realitymesh import store
from coypu_io_gis.realitymesh.atlas import Pictures
from coypu_io_gis.realitymesh.glb_mesh import read_glb
from coypu_io_gis.realitymesh.obj_mesh import read_obj
from coypu_io_gis.realitymesh.placing import Placer, offset_beside, place_of, placer
from coypu_io_gis.realitymesh.raw import RawMesh, refuse, turned
from coypu_io_gis.realitymesh.tiles import MAX_SPAN_M, write_tiles
from coypu_io_gis.tile_cache import Meter, checked_answer, refusal_text, watched
from coypu_kernel.cancel import CancelToken
from coypu_kernel.messages import MessageError, keyed
from coypu_model.sources import ImportSettings

BUILD_VERSION = 2  # what the build makes of a file; bump it when that changes
BUILD_TARGET = "coypu_io_gis.realitymesh.build:build_job"
OBJ, GLB = "obj", "glb"
UP_AXIS = {OBJ: "Z", GLB: "Y"}  # what each format's files mostly mean, unless the import says otherwise
SPACE_PER_BYTE = 3.0  # the free disk a build needs, per byte of the mesh and its pictures
SPACE_MIN_BYTES = 64 * 1024 * 1024
BUILD_S_PER_MIB = 6.0  # the time a build may take per MiB, with a floor of ten minutes
BUILD_FLOOR_S = 600.0
_PLACE_ROWS = 1_000_000


def tiles_key(files: Sequence[tuple[str, str]], settings: ImportSettings, transform: Any, clip: Any) -> str:
    """The name of the tiles of a mesh: a SHA-256 over its files' names and digests and everything the place
    of its vertices depends on."""
    import pyproj

    clipped = None
    if clip is not None:
        import shapely

        clipped = hashlib.sha256(shapely.to_wkb(clip)).hexdigest()
    parts = {
        "build": BUILD_VERSION,
        "format": store.FORMAT,
        "files": [list(file) for file in files],
        "source_crs": transform.source_crs.crs.to_wkt(),
        "project_crs": transform.project_crs.crs.to_wkt(),
        "order": settings.coordinate_order,
        "unit": settings.linear_unit_m,
        "up": settings.up_axis,
        "insertion": settings.insertion_point,
        "rotation": settings.insertion_rotation_deg,
        "clip": clipped,
        "proj": pyproj.proj_version_str,
    }
    return hashlib.sha256(json.dumps(parts, sort_keys=True).encode("utf-8")).hexdigest()


def _placed(mesh: RawMesh, axis: str, place: Placer, name: str) -> np.ndarray:
    """The vertices in the project's coordinates, float64."""
    placed = np.empty((len(mesh.positions), 3))
    for start in range(0, len(placed), _PLACE_ROWS):
        rows = slice(start, start + _PLACE_ROWS)
        placed[rows] = place(turned(mesh.positions[rows], axis))
    if not bool(np.isfinite(placed).all()):
        raise refuse("realitymesh.not_in_crs", name)
    return placed


def _within(mesh: RawMesh, points: np.ndarray, clip: Any) -> None:
    """Keeps the triangles whose middle lies in the clip."""
    from shapely import contains_xy

    middle = points[mesh.triangles, :2].mean(axis=1)
    kept = contains_xy(clip, middle[:, 0], middle[:, 1])
    mesh.triangles, mesh.uv_triangles = mesh.triangles[kept], mesh.uv_triangles[kept]
    mesh.materials = mesh.materials[kept]


def build_job(
    path: str,
    name: str,
    form: str,
    folder: str,
    key: str,
    settings: ImportSettings,
    transform: Any,
    clip: Any,
    token: CancelToken | None = None,
) -> str:
    """Builds the tiles in `folder` and answers what it found as JSON: a refusal's key and values, or the
    triangles read and kept. It runs in a child process, or in this one for a small file."""
    from coypu_io_gis.jobs import default_token

    source, target = Path(path), Path(folder)
    size = source.stat().st_size
    if token is None:
        token = default_token(name, size)
    token.check()
    meter = Meter(target, token, read_share=40)
    meter.restart(size)
    try:
        mesh = (read_obj if form == OBJ else read_glb)(source, name, meter.read)
        read = len(mesh.triangles)
        pictures = Pictures(mesh.pictures, name)
        axis = settings.up_axis or UP_AXIS[form]
        middle = turned(np.array([(mesh.positions.min(axis=0) + mesh.positions.max(axis=0)) / 2]), axis)[0]
        offset = offset_beside(source)
        place = place_of(offset, middle, settings.linear_unit_m)
        points = _placed(mesh, axis, placer(place, offset, settings, transform, name), name)
        mesh.positions = np.zeros((0, 3))
        if clip is not None:
            _within(mesh, points, clip)
        kept = len(mesh.triangles)
        if kept:
            spans = points.max(axis=0) - points.min(axis=0)
            if float(spans.max()) > MAX_SPAN_M:
                raise refuse("realitymesh.too_wide", name, limit=MAX_SPAN_M / 1000.0)
            meter.restart(1.4 * kept)  # the coarse levels are some two fifths more
            summary, table = write_tiles(target, mesh, points, pictures, meter.build)
            store.write_index(target, key, summary, table)
    except MessageError as exc:
        return refusal_text(exc.key, exc.message_args)
    return json.dumps({"read": read, "kept": kept})


def _check_space(root: Path, size: int, name: str) -> None:
    needed = max(SPACE_MIN_BYTES, int(SPACE_PER_BYTE * size))
    free = shutil.disk_usage(root).free
    if free < needed:
        raise refuse("realitymesh.no_space", name, needed=needed / 1e9, free=free / 1e9)


def ensure_tiles(
    path: Path,
    name: str,
    form: str,
    key: str,
    size: int,
    settings: ImportSettings,
    transform: Any,
    clip: Any,
    unchanged: Callable[[], bool],
) -> store.TileStore | None:
    """The tiles named `key`, built from the mesh at `path` when this computer has none; None when the clip
    leaves no triangle. `size` is the bytes of the mesh and its pictures. `unchanged` says after the build
    whether the mesh and its companions are still the files `key` was made of: the tiles of others must not
    take it, so the import is refused. Raises a keyed `ValueError` for a file that cannot be read, and
    `Cancelled` when its job is."""
    from coypu_io_gis import jobs

    held = store.CACHE.opened(key)
    if held is not None:
        return held
    store.CACHE.evict()
    with store.CACHE.new_folder() as folder:
        _check_space(folder, size, name)
        limit = max(BUILD_FLOOR_S, BUILD_S_PER_MIB * (size / 2**20))
        args = (str(path), name, form, str(folder), key, settings, transform, clip)
        with watched(folder):
            if size > jobs.PROCESS_PARSE_BYTES:
                text = jobs.run_job(BUILD_TARGET, args, limit, name)
            else:
                text = build_job(*args, token=jobs.default_token(name, size))
        if not unchanged():
            raise refuse("realitymesh.changed", name)
        try:
            found, refused = checked_answer(text, "realitymesh.", ("read", "kept"))
        except ValueError:
            raise refuse("realitymesh.child_reply", name) from None
        if refused is not None:
            raise keyed(MESSAGES, refused[0], **refused[1])
        if not found["kept"]:
            return None
        built = store.CACHE.take(folder, key)
        if built is None or int(built.mesh.triangles) != found["kept"]:
            raise refuse("realitymesh.child_reply", name)
        return built
