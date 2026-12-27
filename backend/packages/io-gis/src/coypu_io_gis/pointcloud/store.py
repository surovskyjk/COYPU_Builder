"""The display tiles of point clouds on this computer (T-314, ADR 0032): where they are, and reading them.

One folder per cloud, `<cache>/pointclouds/<tiles key>/`, holds `index.json` (what the cloud is), `tiles.bin`
(the table, `octree.TILE` rows) and `points.bin` (the tiles' points in columns). The key is the SHA-256 of the
file's content and of every setting the points depend on, so the same scan in two projects is one folder. It
is derived data: never part of a project, safe to delete, and made again when it is missing. A folder is
written under a temporary name and renamed when it is whole. The cache keeps `CAP_BYTES`, the clouds used
longest ago leaving first.

A cache file is checked when it is opened: every count, offset and size against the files there are.
"""

from __future__ import annotations

import json
import math
import os
import shutil
import threading
import time
from collections import OrderedDict
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from coypu_io_gis.pointcloud.octree import POINT_BYTES, QUANTUM_M, TILE, Summary
from coypu_model.pointclouds import PointCloud
from coypu_protocol import paths

FORMAT = 1
CAP_BYTES = 20 * 10**9
MAX_TILES = 4_000_000
TEMP_PREFIX = "tmp-"
TEMP_MAX_AGE_S = 86_400.0
OPEN_CLOUDS = 16  # the tables kept in memory; a cloud of 100 million points has about 200 KB
_LOCK = threading.Lock()


class NotWhole(ValueError):
    """The folder does not hold what its index says, or the key names no folder."""


class TilesCutShort(OSError):
    """The file of the points ends before the tile does."""


def cache_root() -> Path:
    return paths.cache_dir() / "pointclouds"


def folder_of(key: str) -> Path:
    if len(key) != 64 or any(ch not in "0123456789abcdef" for ch in key):
        raise NotWhole
    return cache_root() / key


@dataclass(frozen=True, eq=False)
class TilePoints:
    """The points of one tile."""

    xyz: np.ndarray  # f8 (n, 3): E, N, H in the project's coordinates
    colour: np.ndarray  # u1 (n, 4): r, g, b and the class
    intensity: np.ndarray  # u2 (n,)


def _checked_table(folder: Path, tiles: int) -> np.ndarray:
    """The tile table, once its counts, offsets and parents are checked against the files."""
    if (folder / "tiles.bin").stat().st_size != tiles * TILE.itemsize:
        raise NotWhole
    table = np.fromfile(folder / "tiles.bin", dtype=TILE)
    counts = table["count"].astype(np.int64)
    if int(counts.min()) < 1:
        raise NotWhole
    order = np.argsort(table["offset"], kind="stable")
    ends = np.cumsum(counts[order] * POINT_BYTES)
    if not np.array_equal(table["offset"][order], np.concatenate(([0], ends[:-1]))):
        raise NotWhole
    if int(ends[-1]) != (folder / "points.bin").stat().st_size:
        raise NotWhole
    parents = table["parent"]
    if int(parents.min()) < -1 or bool((parents >= np.arange(tiles)).any()):
        raise NotWhole
    return table


class TileStore:
    """The tiles of one cloud, read from its folder. Raises `ValueError` for a folder that does not hold what
    it says."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        try:
            index = json.loads((folder / "index.json").read_text(encoding="utf-8"))
            origin = [float(value) for value in index["origin"]]
            tiles = index["tiles"]
            if index["format"] != FORMAT or type(tiles) is not int or not 0 < tiles <= MAX_TILES:
                raise NotWhole
            if len(origin) != 3 or not all(math.isfinite(value) for value in origin):
                raise NotWhole
            self.cloud = _cloud_of(index)
            self.table = _checked_table(folder, tiles)
            if int(self.table["count"].astype(np.int64).sum()) != int(self.cloud.points):
                raise NotWhole
        except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError) as exc:
            raise NotWhole from exc
        self.origin = np.array(origin, dtype=np.float64)

    @property
    def tiles(self) -> int:
        return len(self.table)

    def _metres(self, quanta: np.ndarray) -> np.ndarray:
        return self.origin + quanta.astype(np.float64) * QUANTUM_M

    def bounds(self, whole: bool = False) -> tuple[np.ndarray, np.ndarray]:
        """The low and the high corner (n, 3) of each tile's points, in the project's coordinates; with
        `whole`, of its points and those of every tile below it."""
        low, high = ("node_low", "node_high") if whole else ("low", "high")
        return self._metres(self.table[low]), self._metres(self.table[high])

    def read(self, index: int) -> TilePoints:
        """The points of one tile. Raises `IndexError` for a tile there is none of, `OSError` when the file
        cannot be read."""
        if not 0 <= index < len(self.table):
            raise IndexError(index)
        count = int(self.table["count"][index])
        with (self.folder / "points.bin").open("rb") as handle:
            handle.seek(int(self.table["offset"][index]))
            data = handle.read(count * POINT_BYTES)
        if len(data) != count * POINT_BYTES:
            raise TilesCutShort
        quanta = np.frombuffer(data, dtype="<i4", count=3 * count).reshape(count, 3)
        colour = np.frombuffer(data, dtype="u1", count=4 * count, offset=12 * count).reshape(count, 4)
        intensity = np.frombuffer(data, dtype="<u2", count=count, offset=16 * count)
        return TilePoints(self._metres(quanta), colour, intensity)


_OPEN: OrderedDict[str, TileStore] = OrderedDict()


def _cloud_of(index: dict) -> PointCloud:
    codes = sorted((int(code), int(count)) for code, count in index["classes"].items())
    low, high = index["low"], index["high"]
    return PointCloud(
        points=float(index["points"]),
        min_e=float(low[0]),
        min_n=float(low[1]),
        min_h=float(low[2]),
        max_e=float(high[0]),
        max_n=float(high[1]),
        max_h=float(high[2]),
        colour=1.0 if index["colour"] else 0.0,
        intensity_low=float(index["intensity"][0]),
        intensity_high=float(index["intensity"][1]),
        tiles_key=np.frombuffer(bytes.fromhex(index["key"]), dtype=np.uint8),
        class_codes=np.array([code for code, _count in codes], dtype=np.uint8),
        class_counts=np.array([count for _code, count in codes], dtype=np.int64),
    )


def write_index(folder: Path, key: str, summary: Summary, table: np.ndarray) -> None:
    """Writes the table and the index of a finished build into its folder."""
    table.tofile(folder / "tiles.bin")
    origin = np.asarray(summary.origin)
    index = {
        "format": FORMAT,
        "key": key,
        "origin": list(summary.origin),
        "quantum_m": QUANTUM_M,
        "tiles": len(table),
        "points": summary.points,
        "low": [float(v) for v in origin + summary.low * QUANTUM_M],
        "high": [float(v) for v in origin + summary.high * QUANTUM_M],
        "colour": summary.colour,
        "intensity": list(summary.intensity_range()),
        "classes": {str(code): int(summary.classes[code]) for code in np.flatnonzero(summary.classes)},
    }
    (folder / "index.json").write_bytes(json.dumps(index).encode("ascii"))


def opened(key: str) -> TileStore | None:
    """The tiles named `key`, or None when this computer has none, or none that are whole."""
    folder = folder_of(key)
    with _LOCK:
        held = _OPEN.get(key)
        if held is not None and (folder / "points.bin").exists():
            _OPEN.move_to_end(key)
            return held
        _OPEN.pop(key, None)
    if not (folder / "index.json").exists():
        return None
    try:
        store = TileStore(folder)
    except ValueError:
        return None
    try:
        os.utime(folder / "index.json")  # used now: the last to leave the cache
    except OSError:
        pass
    with _LOCK:
        _OPEN[key] = store
        while len(_OPEN) > OPEN_CLOUDS:
            _OPEN.popitem(last=False)
    return store


def forget() -> None:
    """Drops the tables kept in memory."""
    with _LOCK:
        _OPEN.clear()


def _size_of(folder: Path) -> int:
    return sum(item.stat().st_size for item in folder.iterdir() if item.is_file())


def evict(keep: Iterable[str] = (), cap_bytes: int = CAP_BYTES) -> list[str]:
    """Deletes the clouds used longest ago until the cache is within `cap_bytes`, never one of `keep` nor one
    whose table is in memory, and the folders of builds that ended a day ago without finishing."""
    root = cache_root()
    if not root.is_dir():
        return []
    kept = set(keep)
    with _LOCK:
        kept.update(_OPEN)
    found: list[tuple[float, str, int]] = []
    for folder in root.iterdir():
        try:
            if folder.name.startswith(TEMP_PREFIX):
                if time.time() - folder.stat().st_mtime > TEMP_MAX_AGE_S:
                    shutil.rmtree(folder, ignore_errors=True)
                continue
            found.append(((folder / "index.json").stat().st_mtime, folder.name, _size_of(folder)))
        except OSError:
            continue
    total = sum(size for _time, _name, size in found)
    gone: list[str] = []
    for _time, name, size in sorted(found):
        if total <= cap_bytes:
            break
        if name in kept:
            continue
        shutil.rmtree(root / name, ignore_errors=True)
        total -= size
        gone.append(name)
    return gone
