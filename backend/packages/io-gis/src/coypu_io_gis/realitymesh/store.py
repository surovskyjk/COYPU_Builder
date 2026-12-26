"""The display tiles of photogrammetric meshes on this computer (T-319, ADR 0032): where they are, and reading
them. The folder's rules are those of `tile_cache`.

A folder holds `index.json` (what the mesh is), `tiles.bin` (the table, `tiles.TILE` rows), `mesh.bin` (each
tile's positions, normals, picture coordinates and triangles) and `pictures.bin` (each tile's JPEG). A cache
file is checked when it is opened: every count, offset and size against the files there are.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from coypu_io_gis.realitymesh.tiles import TILE, TRIANGLE_BYTES, VERTEX_BYTES, Summary
from coypu_io_gis.tile_cache import NotWhole, TileCache, TilesCutShort
from coypu_model.realitymesh import RealityMesh

FORMAT = 1
CAP_BYTES = 20 * 10**9
MAX_TILES = 1_000_000
OPEN_MESHES = 16


@dataclass(frozen=True, eq=False)
class TileMesh:
    """One tile, relative to `origin` (E, N, H)."""

    origin: np.ndarray  # f8 (3,)
    positions: np.ndarray  # f4 (n, 3)
    normals: np.ndarray  # f4 (n, 3)
    uvs: np.ndarray  # f4 (n, 2)
    triangles: np.ndarray  # i4 (t, 3)


def _follows(offsets: np.ndarray, sizes: np.ndarray, whole: int) -> bool:
    """Whether the parts fill a file of `whole` bytes, one after the other."""
    order = np.argsort(offsets, kind="stable")
    ends = np.cumsum(sizes[order])
    return np.array_equal(offsets[order], np.concatenate(([0], ends[:-1]))) and int(ends[-1]) == whole


def _checked_table(folder: Path, tiles: int) -> np.ndarray:
    if (folder / "tiles.bin").stat().st_size != tiles * TILE.itemsize:
        raise NotWhole
    table = np.fromfile(folder / "tiles.bin", dtype=TILE)
    vertices, triangles = table["vertices"].astype(np.int64), table["triangles"].astype(np.int64)
    if int(vertices.min()) < 3 or int(triangles.min()) < 1:
        raise NotWhole
    sizes = vertices * VERTEX_BYTES + triangles * TRIANGLE_BYTES
    if not _follows(table["mesh_offset"].astype(np.int64), sizes, (folder / "mesh.bin").stat().st_size):
        raise NotWhole
    pictures = table["picture_bytes"].astype(np.int64)
    whole = (folder / "pictures.bin").stat().st_size
    if not _follows(table["picture_offset"].astype(np.int64), pictures, whole):
        raise NotWhole
    parents = table["parent"]
    if int(parents[0]) != -1 or bool((parents[1:] < 0).any()) or bool((parents >= np.arange(tiles)).any()):
        raise NotWhole
    if not all(bool(np.isfinite(table[name]).all()) for name in ("origin", "low", "high", "step")):
        raise NotWhole
    return table


class TileStore:
    """The tiles of one mesh, read from its folder. Raises `ValueError` for a folder that does not hold what
    it says."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        try:
            index = json.loads((folder / "index.json").read_text(encoding="utf-8"))
            tiles = index["tiles"]
            if index["format"] != FORMAT or type(tiles) is not int or not 0 < tiles <= MAX_TILES:
                raise NotWhole
            self.mesh = _record_of(index)
            self.table = _checked_table(folder, tiles)
            finest = self.table["step"] == 0.0
            if int(self.table["triangles"][finest].astype(np.int64).sum()) != int(self.mesh.triangles):
                raise NotWhole
        except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError) as exc:
            raise NotWhole from exc

    @property
    def tiles(self) -> int:
        return len(self.table)

    def _row(self, index: int) -> np.void:
        if not 0 <= index < len(self.table):
            raise IndexError(index)
        return self.table[index]

    def _bytes(self, name: str, offset: int, size: int) -> bytes:
        with (self.folder / name).open("rb") as handle:
            handle.seek(offset)
            data = handle.read(size)
        if len(data) != size:
            raise TilesCutShort
        return data

    def read(self, index: int) -> TileMesh:
        """One tile's triangles. Raises `IndexError` for a tile there is none of, `OSError` when the file
        cannot be read."""
        row = self._row(index)
        n, t = int(row["vertices"]), int(row["triangles"])
        data = self._bytes("mesh.bin", int(row["mesh_offset"]), n * VERTEX_BYTES + t * TRIANGLE_BYTES)
        floats = np.frombuffer(data, dtype="<f4", count=8 * n)
        triangles = np.frombuffer(data, dtype="<i4", offset=n * VERTEX_BYTES).reshape(t, 3)
        if int(triangles.min()) < 0 or int(triangles.max()) >= n:
            raise TilesCutShort
        return TileMesh(
            np.array(row["origin"]),
            floats[: 3 * n].reshape(n, 3),
            floats[3 * n : 6 * n].reshape(n, 3),
            floats[6 * n :].reshape(n, 2),
            triangles,
        )

    def picture(self, index: int) -> bytes:
        """One tile's picture, a JPEG."""
        row = self._row(index)
        return self._bytes("pictures.bin", int(row["picture_offset"]), int(row["picture_bytes"]))

    def bounds(self) -> tuple[np.ndarray, np.ndarray]:
        """The low and the high corner (n, 3) of each tile and of those below it, in the project's
        coordinates."""
        origins = self.table["origin"]
        return origins + self.table["low"], origins + self.table["high"]


def _record_of(index: dict) -> RealityMesh:
    low, high = index["low"], index["high"]
    return RealityMesh(
        triangles=float(index["triangles"]),
        min_e=float(low[0]),
        min_n=float(low[1]),
        min_h=float(low[2]),
        max_e=float(high[0]),
        max_n=float(high[1]),
        max_h=float(high[2]),
        tiles_key=np.frombuffer(bytes.fromhex(index["key"]), dtype=np.uint8),
        picture_sizes=np.array(index["pictures"], dtype=np.int32).reshape(-1, 2),
    )


def write_index(folder: Path, key: str, summary: Summary, table: np.ndarray) -> None:
    """Writes the table and the index of a finished build into its folder."""
    table.tofile(folder / "tiles.bin")
    index = {
        "format": FORMAT,
        "key": key,
        "tiles": len(table),
        "triangles": summary.triangles,
        "low": [float(value) for value in summary.low],
        "high": [float(value) for value in summary.high],
        "pictures": summary.sizes.tolist(),
    }
    if not all(math.isfinite(value) for value in (*index["low"], *index["high"])):
        raise NotWhole
    (folder / "index.json").write_bytes(json.dumps(index).encode("ascii"))


CACHE = TileCache("realitymeshes", "mesh.bin", TileStore, CAP_BYTES, OPEN_MESHES)
