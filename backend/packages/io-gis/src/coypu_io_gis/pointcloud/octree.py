"""The display tiles of a point cloud (T-314): an octree built with bounded memory, whatever the file's size.

**Which point is in which tile.** The cloud's cube is cut into 128 x 128 x 128 cells at level 0. The middle
point of each occupied cell, in Morton order, is drawn at level 0. The points left are cut into cells half as
large, each cube into eight nodes, and so on. A node with at most `LEAF_POINTS` points left keeps them all. So
**each point is in exactly one tile**, a coarse level is an even thinning of the whole cloud, and drawing a
level with all the levels above it shows every point down to that level's spacing.

**How it stays small.** The points go through a spool on disk, quantised to 0.1 mm as whole numbers from the
cloud's own float64 origin. A count of the points per cell then cuts the cloud into subtrees of at most
`CHUNK_POINTS` points, the spool is sorted into them, and each is read and built alone. A sampling cell of any
level lies inside one subtree, so the result does not depend on the cut. Nodes above the subtrees gather
their points as the subtrees pass, and no more than one tile of each open node is held.

A tile holds at most `TILE_POINTS` points; a node with more is several tiles in Morton order, each compact.
Pure numpy on files this module writes; it reads no point-cloud format.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import BinaryIO

import numpy as np

QUANTUM_M = 1e-4  # a stored coordinate's unit: 0.05 mm is the most a point moves by being stored
LEAF_POINTS = 40_000  # a node with at most this many points left keeps them all
TILE_POINTS = 65_536  # the most points of one tile
CHUNK_POINTS = 2_000_000  # the most points held in memory at once
BLOCK_POINTS = 1_000_000  # the points of one block of the spool
MAX_SPAN_M = 200_000.0  # the most a cloud may reach from its first point: what an int32 of 0.1 mm holds
SAMPLE_BITS = 7  # 2^7 = 128 sampling cells along a node's edge
_CODE_BITS = 21  # the bits of each axis in a Morton code
_GRID_BITS = 7  # the depth of the counting grid that cuts the cloud into subtrees

SPOOL = np.dtype([("xyz", "<i4", (3,)), ("rgb", "<u2", (3,)), ("intensity", "<u2"), ("cls", "u1")])
"""One point of the spool: E, N, H from the origin in quanta, its colour as read, its intensity and class."""
TILE = np.dtype(
    [
        ("offset", "<i8"),  # the byte where the tile starts in points.bin
        ("count", "<i4"),
        ("level", "<i4"),
        ("parent", "<i4"),  # the index of the first tile of the node above, -1 at the top
        ("spacing", "<f4"),  # the distance between neighbouring points, in metres, about
        ("low", "<i4", (3,)),  # the tile's own points' bounds, in quanta
        ("high", "<i4", (3,)),
        ("node_low", "<i4", (3,)),  # the bounds of its points and of every tile below it
        ("node_high", "<i4", (3,)),
    ]
)
POINT_BYTES = 12 + 4 + 2  # xyz i32, then r, g, b, class u8, then intensity u16, each its own column


class CloudTooWide(ValueError):
    """The cloud reaches further than `MAX_SPAN_M` from its first point."""


class SpoolCutShort(OSError):
    """The points put aside on the disk while the tiles are built did not come back whole."""


@dataclass(frozen=True)
class Points:
    """A block of points in the project's coordinates, already filtered and clipped."""

    xyz: np.ndarray  # f8 (n, 3): E, N, H
    cls: np.ndarray  # u1 (n,)
    intensity: np.ndarray | None = None  # u2 (n,)
    rgb: np.ndarray | None = None  # u2 (n, 3), as read: 8-bit values or 16-bit ones, the same for all blocks


@dataclass
class Summary:
    """What a build learned of the cloud."""

    origin: tuple[float, float, float]
    low: np.ndarray  # i8 (3,), quanta
    high: np.ndarray
    points: int = 0
    classes: np.ndarray = field(default_factory=lambda: np.zeros(256, dtype=np.int64))
    colour: bool = False
    rgb_max: int = 0
    intensities: np.ndarray = field(default_factory=lambda: np.zeros(65536, dtype=np.int64))
    tiles: int = 0

    def intensity_range(self) -> tuple[int, int]:
        """The intensities that 2 % and 98 % of the points are below; (0, 0) without intensities."""
        if self.intensities[1:].sum() == 0:
            return 0, 0
        run = np.cumsum(self.intensities)
        low = int(np.searchsorted(run, 0.02 * run[-1]))
        high = int(np.searchsorted(run, 0.98 * run[-1]))
        return low, max(high, low + 1)


Check = Callable[[int], None]
"""Called as the build goes on with the points done in this step: it may raise, to stop the build."""


def spool_points(blocks: Iterable[Points], spool: BinaryIO) -> Summary | None:
    """Writes the points of `blocks` to `spool` as `SPOOL` records; None when there are none. The caller's
    generator checks for a cancel."""
    found: Summary | None = None
    for block in blocks:
        count = len(block.xyz)
        if not count:
            continue
        if found is None:
            origin = np.floor(block.xyz[0])
            found = Summary(
                (float(origin[0]), float(origin[1]), float(origin[2])),
                np.full(3, np.iinfo(np.int64).max),
                np.full(3, np.iinfo(np.int64).min),
            )
        local = block.xyz - np.asarray(found.origin)
        if not bool((np.abs(local) <= MAX_SPAN_M).all()):  # a NaN fails the comparison too
            raise CloudTooWide
        records = np.zeros(count, dtype=SPOOL)
        records["xyz"] = np.rint(local / QUANTUM_M).astype(np.int32)
        records["cls"] = block.cls
        found.low = np.minimum(found.low, records["xyz"].min(axis=0))
        found.high = np.maximum(found.high, records["xyz"].max(axis=0))
        if block.intensity is not None:
            records["intensity"] = block.intensity
        if block.rgb is not None:
            records["rgb"] = block.rgb
            found.colour = True
            found.rgb_max = max(found.rgb_max, int(block.rgb.max()))
        found.points += count
        found.classes += np.bincount(records["cls"], minlength=256)
        found.intensities += np.bincount(records["intensity"], minlength=65536)
        records.tofile(spool)
    return found


def _spread(values: np.ndarray) -> np.ndarray:
    """The low 21 bits of each value, two empty bits between each two."""
    x = values.astype(np.uint64) & np.uint64(0x1FFFFF)
    for shift, mask in (
        (32, 0x1F00000000FFFF),
        (16, 0x1F0000FF0000FF),
        (8, 0x100F00F00F00F00F),
        (4, 0x10C30C30C30C30C3),
        (2, 0x1249249249249249),
    ):
        x = (x | (x << np.uint64(shift))) & np.uint64(mask)
    return x


@dataclass(frozen=True)
class _Cube:
    """The cloud's cube: its low corner, and its edge as a power of two of quanta."""

    low: np.ndarray
    edge_bits: int

    @property
    def code_bits(self) -> int:
        return min(self.edge_bits, _CODE_BITS)

    @property
    def last_level(self) -> int:
        """The level whose sampling cells are the finest a code can tell apart."""
        return max(0, self.code_bits - SAMPLE_BITS)

    def codes(self, xyz: np.ndarray) -> np.ndarray:
        """The Morton code of each point, `code_bits` bits an axis."""
        shift = np.int64(self.edge_bits - self.code_bits)
        cells = (xyz.astype(np.int64) - self.low) >> shift
        return (
            (_spread(cells[:, 0]) << np.uint64(2))
            | (_spread(cells[:, 1]) << np.uint64(1))
            | _spread(cells[:, 2])
        )

    def spacing(self, level: int) -> float:
        return QUANTUM_M * float(1 << self.edge_bits) / (1 << (SAMPLE_BITS + level))


@dataclass(frozen=True)
class _Chunk:
    """A subtree built in memory: the node at `depth` with the Morton prefix `prefix`."""

    depth: int
    prefix: int
    count: int
    start: int  # its first point in the sorted spool


def _cut(counts: np.ndarray, bits: int) -> list[_Chunk]:
    """The subtrees of at most `CHUNK_POINTS` points, in Morton order; one at the grid's own depth may hold
    more, and is then built in pieces."""
    pyramid = [counts]
    for _ in range(bits):
        pyramid.append(pyramid[-1].reshape(-1, 8).sum(axis=1))
    pyramid.reverse()  # pyramid[d][p]: the points of node p at depth d
    chunks: list[_Chunk] = []
    start = 0
    stack = [(0, 0)]
    while stack:
        depth, prefix = stack.pop()
        count = int(pyramid[depth][prefix])
        if count == 0:
            continue
        if count <= CHUNK_POINTS or depth == bits:
            chunks.append(_Chunk(depth, prefix, count, start))
            start += count
            continue
        stack.extend((depth + 1, prefix * 8 + child) for child in range(7, -1, -1))
    return chunks


def _sort_spool(
    spool: BinaryIO, target: BinaryIO, cube: _Cube, chunks: list[_Chunk], bits: int, total: int, check: Check
) -> None:
    """Copies the spool to `target` with each chunk's points together, a block at a time."""
    chunk_of = np.zeros(8**bits, dtype=np.int32)
    for index, chunk in enumerate(chunks):
        width = 8 ** (bits - chunk.depth)
        chunk_of[chunk.prefix * width : (chunk.prefix + 1) * width] = index
    written = np.array([chunk.start for chunk in chunks], dtype=np.int64)
    spool.seek(0)
    shift = np.uint64(3 * (cube.code_bits - bits))
    left = total
    while left > 0:
        records = np.fromfile(spool, dtype=SPOOL, count=min(BLOCK_POINTS, left))
        if not len(records):
            raise SpoolCutShort
        left -= len(records)
        owner = chunk_of[(cube.codes(records["xyz"]) >> shift).astype(np.int64)]
        order = np.argsort(owner, kind="stable")
        records, owner = records[order], owner[order]
        edges = np.concatenate(([0], np.flatnonzero(np.diff(owner)) + 1, [len(owner)]))
        for a, b in zip(edges[:-1], edges[1:], strict=True):
            index = int(owner[a])
            target.seek(int(written[index]) * SPOOL.itemsize)
            records[a:b].tofile(target)
            written[index] += b - a
        check(len(records))


class _Writer:
    """Writes the tiles' points and keeps their table."""

    def __init__(self, sink: BinaryIO, cube: _Cube, rgb_shift: int) -> None:
        self._sink = sink
        self._cube = cube
        self._rgb_shift = np.uint16(rgb_shift)
        self._offset = 0
        self.rows: list[tuple] = []
        self.nodes: list[tuple[int, int]] = []  # (level, node prefix) of each tile

    def write(self, records: np.ndarray, level: int, prefix: int, leaf: bool) -> None:
        """The records of one node, already in Morton order, as one tile or several."""
        parts = -(-len(records) // TILE_POINTS)
        for part in np.array_split(np.arange(len(records)), parts):
            self._tile(records[part[0] : part[-1] + 1], level, prefix, leaf)

    def _tile(self, records: np.ndarray, level: int, prefix: int, leaf: bool) -> None:
        xyz = np.ascontiguousarray(records["xyz"])
        low, high = xyz.min(axis=0), xyz.max(axis=0)
        attributes = np.empty((len(records), 4), dtype=np.uint8)
        attributes[:, :3] = records["rgb"] >> self._rgb_shift
        attributes[:, 3] = records["cls"]
        xyz.tofile(self._sink)
        attributes.tofile(self._sink)
        np.ascontiguousarray(records["intensity"]).tofile(self._sink)
        spacing = self._cube.spacing(level)
        if leaf:  # it keeps every point, so its level does not say how dense they are
            density = 1.0 / _surface_per_point(xyz, low, high)
            if level > 0:  # the tiles above have drawn about one point of each of their cells here
                density += 1.0 / (2.0 * spacing) ** 2
            spacing = max(density**-0.5, 1e-3)
        self.rows.append((self._offset, len(records), level, spacing, low, high))
        self.nodes.append((level, prefix))
        self._offset += len(records) * POINT_BYTES

    def table(self) -> np.ndarray:
        """The tiles as `TILE` rows, coarse levels first, with their parents and the bounds of all below."""
        order = sorted(range(len(self.rows)), key=lambda i: (self.nodes[i][0], self.nodes[i][1], i))
        table = np.zeros(len(order), dtype=TILE)
        first: dict[tuple[int, int], int] = {}
        for index, row_index in enumerate(order):
            offset, count, level, spacing, low, high = self.rows[row_index]
            node = self.nodes[row_index]
            first.setdefault(node, index)
            parent = -1 if level == 0 else first[(level - 1, node[1] >> 3)]
            table[index] = (offset, count, level, parent, spacing, low, high, low, high)
        for index in range(len(table) - 1, -1, -1):  # a child always comes after its parent
            parent = int(table["parent"][index])
            if parent >= 0:
                row = table[parent]
                row["node_low"] = np.minimum(row["node_low"], table["node_low"][index])
                row["node_high"] = np.maximum(row["node_high"], table["node_high"][index])
        return table


@dataclass
class _Open:
    """A node above the subtrees, gathering its points as they pass."""

    prefix: int
    parts: list[np.ndarray] = field(default_factory=list)
    count: int = 0


class _Upper:
    """The open nodes above the subtrees, one per level."""

    def __init__(self, writer: _Writer) -> None:
        self._writer = writer
        self._open: dict[int, _Open] = {}

    def add(self, level: int, prefix: int, records: np.ndarray) -> None:
        node = self._open.get(level)
        if node is None or node.prefix != prefix:
            self.close(level)
            node = self._open[level] = _Open(prefix)
        node.parts.append(records)
        node.count += len(records)
        if node.count >= TILE_POINTS:
            self._flush(level, node)

    def _flush(self, level: int, node: _Open) -> None:
        if node.count:
            self._writer.write(np.concatenate(node.parts), level, node.prefix, False)
        node.parts, node.count = [], 0

    def close(self, level: int) -> None:
        node = self._open.pop(level, None)
        if node is not None:
            self._flush(level, node)

    def close_all(self) -> None:
        for level in sorted(self._open):
            self.close(level)


def _surface_per_point(xyz: np.ndarray, low: np.ndarray, high: np.ndarray) -> float:
    """The surface the points (in quanta) lie on, over their number, in square metres. The surface is counted
    in cells that hold several points each, so two surfaces one over the other both count."""
    sides = np.sort((high.astype(np.float64) - low) * QUANTUM_M)
    mean = (max(float(sides[2] * sides[1]), 1e-6) / len(xyz)) ** 0.5
    cell = max(3.0 * mean, 2.0 * QUANTUM_M)
    at = ((xyz.astype(np.int64) - low) * QUANTUM_M / cell).astype(np.int64)
    spans = at.max(axis=0) + 1
    occupied = len(np.unique((at[:, 0] * spans[1] + at[:, 1]) * spans[2] + at[:, 2]))
    return max(occupied * cell * cell / len(xyz), 1e-6)


def _middle_of_runs(keys: np.ndarray) -> np.ndarray:
    """The index of the middle element of each run of equal `keys` (sorted)."""
    starts = np.concatenate(([0], np.flatnonzero(keys[1:] != keys[:-1]) + 1))
    ends = np.concatenate((starts[1:], [len(keys)]))
    return (starts + ends) >> 1


def _build_chunk(records: np.ndarray, chunk: _Chunk, cube: _Cube, writer: _Writer, upper: _Upper) -> None:
    codes = cube.codes(records["xyz"])
    order = np.argsort(codes, kind="stable")
    records, codes = records[order], codes[order]
    bits = cube.code_bits
    last = cube.last_level
    for level in range(last + 1):
        node_shift = np.uint64(3 * max(bits - level, 0))
        if level < chunk.depth:
            leaf = np.full(len(codes), level == last)  # the finest cells: what is left stays here
        else:  # the nodes are whole in this subtree: one with few points left keeps them all
            nodes = codes >> node_shift
            edges = np.concatenate(([0], np.flatnonzero(nodes[1:] != nodes[:-1]) + 1, [len(nodes)]))
            sizes = np.diff(edges)
            leaf = np.repeat((sizes <= LEAF_POINTS) | (level == last), sizes)
        chosen = leaf.copy()
        cells = codes >> np.uint64(3 * max(bits - level - SAMPLE_BITS, 0))
        middle = _middle_of_runs(cells)
        chosen[middle] = True
        picked, picked_codes, picked_leaf = records[chosen], codes[chosen], leaf[chosen]
        nodes = picked_codes >> node_shift
        edges = np.concatenate(([0], np.flatnonzero(nodes[1:] != nodes[:-1]) + 1, [len(nodes)]))
        for a, b in zip(edges[:-1], edges[1:], strict=True):
            if level < chunk.depth:
                upper.add(level, int(nodes[a]), picked[a:b])
            else:
                writer.write(picked[a:b], level, int(nodes[a]), bool(picked_leaf[a]))
        records, codes = records[~chosen], codes[~chosen]
        if not len(codes):
            return


def build_tiles(
    spool: BinaryIO, sorted_spool: BinaryIO, sink: BinaryIO, summary: Summary, check: Check
) -> np.ndarray:
    """The tiles of the points in `spool`: their points go to `sink`, and the table (`TILE` rows) is returned.
    `sorted_spool` is scratch space of the spool's size. `check` is called twice for each point, in blocks."""
    span = int((summary.high - summary.low).max()) + 1
    cube = _Cube(summary.low.astype(np.int64), max(1, (span - 1).bit_length()))
    bits = min(_GRID_BITS, cube.code_bits)
    counts = np.zeros(8**bits, dtype=np.int64)
    shift = np.uint64(3 * (cube.code_bits - bits))
    if summary.points > CHUNK_POINTS:
        spool.seek(0)
        left = summary.points
        while left > 0:
            records = np.fromfile(spool, dtype=SPOOL, count=min(BLOCK_POINTS, left))
            if not len(records):
                raise SpoolCutShort
            left -= len(records)
            counts += np.bincount((cube.codes(records["xyz"]) >> shift).astype(np.int64), minlength=8**bits)
            check(0)
        chunks = _cut(counts, bits)
        _sort_spool(spool, sorted_spool, cube, chunks, bits, summary.points, check)
        source = sorted_spool
    else:
        chunks = [_Chunk(0, 0, summary.points, 0)]
        source = spool
    writer = _Writer(sink, cube, 8 if summary.rgb_max > 255 else 0)
    upper = _Upper(writer)
    for chunk in chunks:
        done = 0
        while done < chunk.count:  # a subtree over the limit, points on points, is built in pieces
            size = min(CHUNK_POINTS, chunk.count - done)
            source.seek((chunk.start + done) * SPOOL.itemsize)
            records = np.fromfile(source, dtype=SPOOL, count=size)
            if len(records) != size:
                raise SpoolCutShort
            _build_chunk(records, chunk, cube, writer, upper)
            done += size
            check(size)
    upper.close_all()
    summary.tiles = len(writer.rows)
    return writer.table()


def write_tiles(folder: Path, blocks: Iterable[Points], check: Check) -> tuple[Summary, np.ndarray] | None:
    """Builds the tiles of `blocks` in `folder`: `points.bin` and the table. None for no points."""
    spool_path, sorted_path = folder / "spool.tmp", folder / "sorted.tmp"
    with (
        spool_path.open("w+b") as spool,
        sorted_path.open("w+b") as sorted_spool,
        (folder / "points.bin").open("wb") as sink,
    ):
        summary = spool_points(blocks, spool)
        if summary is None:
            return None
        table = build_tiles(spool, sorted_spool, sink, summary, check)
    spool_path.unlink()
    sorted_path.unlink()
    return summary, table
