"""Make the six images of the example materials (T-278): ballast, concrete, asphalt, grass, paving stones and
bricks, each 512 x 512 pixels, seamless on all four sides, from noise with a fixed seed.

    uv run python ../tools/make_example_textures.py            # from backend/: write the images of the pack
    uv run python ../tools/make_example_textures.py --check    # fail when a committed image differs

The images are this project's own work, released as CC0. They are the same bytes on every machine: the noise
is integer hashes with sums, products and square roots, which IEEE arithmetic fixes, and each PNG holds 16
colours in 4 bits a pixel, stored without compression, so no version of a compressor can change it.
"""

from __future__ import annotations

import argparse
import struct
import sys
import zlib
from collections.abc import Callable
from pathlib import Path

import numpy as np

SIDE = 512
FOLDER = (
    Path(__file__).resolve().parents[1]
    / "backend/packages/design/src/coypu_design/packs/example_materials/materials/images"
)
Field = np.ndarray
Palette = list[tuple[int, int, int]]


def _hash(x: Field, y: Field, seed: int) -> Field:
    """A number from 0 to 1 for each pair of integers."""
    h = x.astype(np.uint64) * np.uint64(0x9E3779B1) + y.astype(np.uint64) * np.uint64(0x85EBCA77)
    h = (h + np.uint64(seed) * np.uint64(0xC2B2AE3D)) & np.uint64(0xFFFFFFFF)
    for _round in range(2):
        h ^= h >> np.uint64(15)
        h = (h * np.uint64(0x2C1B3C6D)) & np.uint64(0xFFFFFFFF)
        h ^= h >> np.uint64(12)
    return h.astype(np.float64) / 4294967295.0


def _grid() -> tuple[Field, Field]:
    """The pixel centres, from 0 to 1 across and down."""
    line = (np.arange(SIDE, dtype=np.float64) + 0.5) / SIDE
    return np.meshgrid(line, line)


U, V = _grid()


def noise(cells: int, seed: int) -> Field:
    """Smooth noise with `cells` cells a side, from 0 to 1; it wraps around."""
    x, y = U * cells, V * cells
    ix, iy = np.floor(x).astype(np.int64), np.floor(y).astype(np.int64)
    fx, fy = x - ix, y - iy
    fx, fy = fx * fx * (3.0 - 2.0 * fx), fy * fy * (3.0 - 2.0 * fy)
    jx, jy = (ix + 1) % cells, (iy + 1) % cells
    top = _hash(ix, iy, seed) * (1.0 - fx) + _hash(jx, iy, seed) * fx
    low = _hash(ix, jy, seed) * (1.0 - fx) + _hash(jx, jy, seed) * fx
    return top * (1.0 - fy) + low * fy


def layers(cells: int, seed: int, count: int) -> Field:
    """`count` layers of noise, each twice as fine and half as strong, from 0 to 1."""
    total = np.zeros((SIDE, SIDE))
    weight = 0.0
    for index in range(count):
        share = 0.5**index
        total = total + share * noise(cells * 2**index, seed + index)
        weight += share
    return total / weight


def stones(cells: int, seed: int) -> tuple[Field, Field, Field, Field]:
    """A pile of stones, one a cell: each pixel's stone (a number from 0 to 1), its distance to the stone's
    edge, and its offset from the stone's middle across and down, in cells."""
    x, y = U * cells, V * cells
    ix, iy = np.floor(x).astype(np.int64), np.floor(y).astype(np.int64)
    first = np.full((SIDE, SIDE), 9.0)
    second = np.full((SIDE, SIDE), 9.0)
    stone = np.zeros((SIDE, SIDE))
    dx = np.zeros((SIDE, SIDE))
    dy = np.zeros((SIDE, SIDE))
    for oy in (-1, 0, 1):
        for ox in (-1, 0, 1):
            cx, cy = (ix + ox) % cells, (iy + oy) % cells
            px = ix + ox + 0.1 + 0.8 * _hash(cx, cy, seed)
            py = iy + oy + 0.1 + 0.8 * _hash(cx, cy, seed + 1)
            away = np.sqrt((x - px) * (x - px) + (y - py) * (y - py))
            nearer = away < first
            second = np.where(nearer, first, np.minimum(second, away))
            first = np.where(nearer, away, first)
            stone = np.where(nearer, _hash(cx, cy, seed + 2), stone)
            dx = np.where(nearer, x - px, dx)
            dy = np.where(nearer, y - py, dy)
    return stone, second - first, dx, dy


def ramp(dark: tuple[int, int, int], light: tuple[int, int, int], count: int = 16) -> Palette:
    """`count` colours from `dark` to `light`."""
    last = max(count - 1, 1)
    return [
        tuple((d * (last - i) + b * i) // last for d, b in zip(dark, light, strict=True))
        for i in range(count)
    ]  # type: ignore[misc]


def steps(value: Field, first: int, count: int) -> Field:
    """The palette index of a value from 0 to 1 among `count` colours from `first`, with a fine grain that
    hides the steps."""
    x, y = np.meshgrid(np.arange(SIDE), np.arange(SIDE))
    grain = _hash(x, y, 97)
    return first + np.clip(np.floor(value * (count - 1) + grain), 0, count - 1).astype(np.int64)


def ballast() -> tuple[Field, Palette]:
    stone, edge, dx, dy = stones(18, 11)
    shade = 0.30 + 0.34 * stone - 0.38 * (dx + dy) + 0.20 * (layers(48, 21, 2) - 0.5)
    shade = np.where(edge < 0.10, 0.02 + 1.6 * edge, shade)
    return steps(shade, 0, 16), ramp((44, 41, 38), (176, 168, 154))


def concrete() -> tuple[Field, Palette]:
    shade = 0.20 + 0.45 * layers(4, 31, 4) + 0.25 * noise(170, 41)
    pores = stones(26, 51)
    hole = (pores[0] > 0.72) & (pores[2] * pores[2] + pores[3] * pores[3] < 0.012)
    return steps(np.where(hole, 0.0, shade), 0, 16), ramp((118, 115, 109), (206, 203, 195))


def asphalt() -> tuple[Field, Palette]:
    stone, edge, _dx, _dy = stones(84, 61)
    chip = np.where(stone > 0.62, 0.35 + 0.65 * (stone - 0.62) / 0.38, 0.18 + 0.2 * stone)
    shade = np.where(edge < 0.16, 0.10, chip) + 0.18 * (layers(5, 71, 3) - 0.5)
    return steps(shade, 0, 16), ramp((38, 38, 41), (128, 127, 126))


def grass() -> tuple[Field, Palette]:
    """Blades laid one over another, each a short line of its own shade, darker at its root."""
    shade = 0.10 + 0.25 * layers(8, 81, 3)
    count = 5200
    number = np.arange(count)
    zero = np.zeros(count, dtype=np.int64)
    x0, y0 = _hash(number, zero, 82) * SIDE, _hash(number, zero + 1, 82) * SIDE
    lean = 1.7 * (_hash(number, zero + 2, 82) - 0.5)
    tone = 0.30 + 0.62 * _hash(number, zero + 3, 82)
    length = 16 + np.floor(22 * _hash(number, zero + 4, 82))
    for step in range(38):
        alive = step < length
        along = step / 38.0
        x = np.floor(x0 + lean * step * (0.6 + along)).astype(np.int64) % SIDE
        y = np.floor(y0 - step).astype(np.int64) % SIDE
        lit = tone * (0.45 + 0.75 * along)
        shade[y[alive], x[alive]] = lit[alive]
        shade[y[alive], (x[alive] + 1) % SIDE] = 0.85 * lit[alive]
    return steps(shade, 0, 16), ramp((30, 44, 18), (150, 172, 84))


def _blocks(columns: int, rows: int, joint_x: float, joint_y: float, seed: int) -> tuple[Field, Field]:
    """Blocks in rows, every second row moved by half a block: each pixel's block (a number from 0 to 1), and
    whether it lies in a joint. A joint is a share of a block."""
    row = np.floor(V * rows).astype(np.int64)
    across = U * columns + 0.5 * (row % 2)
    column = np.floor(across).astype(np.int64)
    x, y = across - column, V * rows - row
    wobble = 0.03 * (noise(64, seed + 9) - 0.5)
    joint = (np.minimum(x, 1.0 - x) + wobble < joint_x) | (np.minimum(y, 1.0 - y) + wobble < joint_y)
    return _hash(column % columns, row, seed), joint


def paving() -> tuple[Field, Palette]:
    block, joint = _blocks(8, 8, 0.045, 0.045, 101)
    face = steps(0.12 + 0.55 * block + 0.42 * (layers(24, 111, 3) - 0.25), 3, 13)
    filled = steps(layers(60, 121, 2), 0, 3)
    return np.where(joint, filled, face), ramp((66, 62, 56), (92, 87, 78), 3) + ramp(
        (112, 110, 108), (188, 185, 180), 13
    )


def bricks() -> tuple[Field, Palette]:
    block, joint = _blocks(4, 12, 0.02, 0.06, 131)
    face = steps(0.05 + 0.60 * block + 0.55 * (layers(32, 141, 3) - 0.3), 4, 12)
    mortar = steps(layers(50, 151, 2), 0, 4)
    return np.where(joint, mortar, face), ramp((158, 151, 140), (192, 186, 174), 4) + ramp(
        (104, 46, 32), (182, 96, 66), 12
    )


IMAGES: dict[str, Callable[[], tuple[Field, Palette]]] = {
    "ballast": ballast,
    "concrete": concrete,
    "asphalt": asphalt,
    "grass": grass,
    "paving_stones": paving,
    "bricks": bricks,
}


def _chunk(kind: bytes, body: bytes) -> bytes:
    return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))


def _stored(data: bytes) -> bytes:
    """A zlib stream of uncompressed blocks."""
    out = bytearray(b"\x78\x01")
    for at in range(0, len(data), 0xFFFF):
        part = data[at : at + 0xFFFF]
        last = at + 0xFFFF >= len(data)
        out += struct.pack("<BHH", int(last), len(part), 0xFFFF - len(part)) + part
    return bytes(out) + struct.pack(">I", zlib.adler32(data))


def png(index: Field, palette: Palette) -> bytes:
    """A PNG of 16 colours, 4 bits a pixel."""
    pixels = index.astype(np.uint8)
    packed = (pixels[:, 0::2] << 4) | pixels[:, 1::2]
    rows = np.hstack([np.zeros((SIDE, 1), dtype=np.uint8), packed]).tobytes()
    header = struct.pack(">IIBBBBB", SIDE, SIDE, 4, 3, 0, 0, 0)
    colours = bytes(value for colour in palette for value in colour)
    return b"".join(
        (
            b"\x89PNG\r\n\x1a\n",
            _chunk(b"IHDR", header),
            _chunk(b"PLTE", colours),
            _chunk(b"IDAT", _stored(rows)),
            _chunk(b"IEND", b""),
        )
    )


def build(name: str) -> bytes:
    """The bytes of the image `name` of `IMAGES`."""
    return png(*IMAGES[name]())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--check", action="store_true", help="fail when a committed image differs")
    args = parser.parse_args(argv)
    stale: list[str] = []
    for name in IMAGES:
        path = FOLDER / f"{name}_color.png"
        data = build(name)
        if args.check:
            if not path.is_file() or path.read_bytes() != data:
                stale.append(path.name)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            print(f"{path.name}: {len(data)} bytes")
    if stale:
        print("these images differ from what this tool makes: " + ", ".join(stale))
    return 1 if stale else 0


if __name__ == "__main__":
    sys.exit(main())
