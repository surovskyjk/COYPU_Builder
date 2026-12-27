"""The pictures of a mesh's display tiles (T-319). A photogrammetric mesh has a few large pictures, and the
triangles of one place take their colour from pieces strewn over them. Each tile gets one picture of its own:
the pieces its triangles use, copied side by side (`compose`), at the pictures' own detail when they fit
within the tile's limit and at a half, a quarter or less when they do not.

A piece is a chart: the triangles that share picture coordinates. The source's pictures are decoded when a
tile needs them, reduced while they are read where the format can, and kept within `CACHE_BYTES`.
"""

from __future__ import annotations

import io
import math
import warnings
from collections import OrderedDict
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from coypu_io_gis.realitymesh.raw import (
    MAX_PICTURE_BYTES,
    MAX_PICTURE_SIDE_PX,
    Look,
    Picture,
    refuse,
)

CACHE_BYTES = 420_000_000
PAD_PX = 2  # around each piece, so that the smaller pictures of the graphics card do not mix neighbours
SWATCH_PX = 4  # a colour without a picture
JPEG_QUALITY = 88
MAX_HALVINGS = 16
MAX_REPEATS = 64


def picture_bytes(picture: Picture) -> bytes:
    size = picture.path.stat().st_size if picture.size is None else picture.size
    if size > MAX_PICTURE_BYTES:
        raise refuse("realitymesh.picture_too_large", picture.path.name, picture=picture.name)
    with picture.path.open("rb") as handle:
        handle.seek(picture.offset)
        return handle.read(size)


def _opened(picture: Picture, mesh: str):
    """The picture, its size checked before a pixel is decoded."""
    from PIL import Image

    try:
        data = picture_bytes(picture)
    except OSError:
        raise refuse("realitymesh.no_picture", mesh, picture=picture.name) from None
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", Image.DecompressionBombWarning)
            found = Image.open(io.BytesIO(data), formats=("JPEG", "PNG"))
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise refuse("realitymesh.bad_picture", mesh, picture=picture.name) from None
    if max(found.size) > MAX_PICTURE_SIDE_PX or min(found.size) < 1:
        raise refuse(
            "realitymesh.picture_pixels",
            mesh,
            picture=picture.name,
            width=found.size[0],
            height=found.size[1],
            limit=MAX_PICTURE_SIDE_PX,
        )
    return found


def sizes_of(pictures: Sequence[Picture], mesh: str) -> np.ndarray:
    """The width and the height of each picture, (k, 2)."""
    found = np.zeros((len(pictures), 2), dtype=np.int32)
    for number, picture in enumerate(pictures):
        found[number] = _opened(picture, mesh).size
    return found


class Pictures:
    """The source's pictures at their halvings: `at(picture, 2)` is a quarter as wide."""

    def __init__(self, pictures: Sequence[Picture], mesh: str, cache_bytes: int = CACHE_BYTES) -> None:
        self._pictures = pictures
        self._mesh = mesh
        self._most = cache_bytes
        self._held: OrderedDict[tuple[int, int], np.ndarray] = OrderedDict()
        self._bytes = 0
        self.sizes = sizes_of(pictures, mesh)

    def size_at(self, picture: int, halvings: int) -> tuple[int, int]:
        width, height = self.sizes[picture]
        return max(1, math.ceil(width / 2**halvings)), max(1, math.ceil(height / 2**halvings))

    def at(self, picture: int, halvings: int) -> np.ndarray:
        """The pixels (h, w, 3)."""
        key = (picture, halvings)
        found = self._held.get(key)
        if found is not None:
            self._held.move_to_end(key)
            return found
        finer = self._held.get((picture, halvings - 1))
        width, height = self.size_at(picture, halvings)
        self._make_room(3 * width * height)
        found = self._decoded(picture, halvings) if finer is None else _reduced(finer, 1)
        self._held[key] = found
        self._bytes += found.nbytes
        return found

    def _make_room(self, needed: int) -> None:
        """Before a picture is decoded, which takes twice its size for a moment, not after."""
        while self._held and self._bytes + needed > self._most:
            _key, gone = self._held.popitem(last=False)
            self._bytes -= gone.nbytes

    def _decoded(self, picture: int, halvings: int) -> np.ndarray:
        from PIL import Image

        source = _opened(self._pictures[picture], self._mesh)
        wanted = self.size_at(picture, halvings)
        try:
            if source.format == "JPEG" and halvings:
                source.draft("RGB", wanted)  # never smaller than asked
            pixels = source if source.mode == "RGB" else source.convert("RGB")
            if pixels.size != wanted:
                pixels = pixels.resize(wanted, Image.Resampling.BOX)
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
            name = self._pictures[picture].name
            raise refuse("realitymesh.bad_picture", self._mesh, picture=name) from None
        return np.asarray(pixels)


def _reduced(pixels: np.ndarray, halvings: int) -> np.ndarray:
    from PIL import Image

    height, width = pixels.shape[:2]
    size = (max(1, math.ceil(width / 2**halvings)), max(1, math.ceil(height / 2**halvings)))
    return np.asarray(Image.fromarray(pixels).resize(size, Image.Resampling.BOX))


# --- the pieces ---------------------------------------------------------------------------------------------


def charts_of(triangles: np.ndarray, count: int) -> np.ndarray:
    """The chart of each of `count` vertices, numbered from 0: two vertices a triangle joins are in one."""
    label = np.arange(count, dtype=np.int64)
    while True:
        corners = label[triangles]
        least = np.repeat(corners.min(axis=1), 3)
        before = label.copy()
        np.minimum.at(label, corners.ravel(), least)
        label = np.minimum(label, label[label])
        label = label[label]
        if np.array_equal(label, before):
            return np.unique(label, return_inverse=True)[1].reshape(-1)


@dataclass(frozen=True)
class Composed:
    """A tile's picture (h, w, 3) and the vertices' coordinates in it."""

    pixels: np.ndarray
    uvs: np.ndarray


def _packed(
    widths: np.ndarray, heights: np.ndarray, side: int
) -> tuple[np.ndarray, np.ndarray, int, int] | None:
    """The left and the top of each rectangle in rows of falling height, and the size they need; None when
    they do not fit within `side`."""
    area = float((widths.astype(np.float64) * heights).sum())
    if area > side * side or int(widths.max()) > side or int(heights.max()) > side:
        return None
    width = side
    while width // 2 >= int(widths.max()) and (width // 2) ** 2 >= 1.15 * area:
        width //= 2
    while width <= side:
        order = np.lexsort((-widths, -heights))
        lefts, tops = np.zeros(len(widths), np.int64), np.zeros(len(widths), np.int64)
        x = y = row = 0
        wide, high = widths[order].tolist(), heights[order].tolist()
        for at, w, h in zip(order.tolist(), wide, high, strict=True):
            if x + w > width:
                x, y, row = 0, y + row, 0
            lefts[at], tops[at] = x, y
            x += w
            row = max(row, h)
        if y + row <= side:
            return lefts, tops, width, y + row
        width *= 2
    return None


class _Pieces:
    """The rectangles of the pictures that a tile's charts use."""

    def __init__(self, uvs: np.ndarray, charts: np.ndarray, looks: np.ndarray, table: Sequence[Look]) -> None:
        count = len(looks)
        low, high = np.full((count, 2), np.inf), np.full((count, 2), -np.inf)
        np.minimum.at(low, charts, uvs)
        np.maximum.at(high, charts, uvs)
        # a chart outside the picture repeats it: it is counted from the repeat it starts in
        shift = np.where((low < 0.0) | (high > 1.0), np.floor(low), 0.0)
        picture = np.array([-1 if table[look].picture is None else table[look].picture for look in looks])
        self.low, self.high = low - shift, high - shift
        self.shift = shift
        self.picture = picture
        self.look = looks
        self.repeats = (self.high > 1.0).any(axis=1)
        self.piece = np.arange(count)
        self._join_overlapping()

    def _join_overlapping(self) -> None:
        """Where the charts of one picture together take more than the part of it they lie in, that part is
        one piece: many walls may show the same bricks. The charts without a picture share a swatch."""
        for picture in np.unique(self.picture).tolist():
            members = np.flatnonzero(self.picture == picture)
            if picture < 0:
                _looks, first, inverse = np.unique(self.look[members], return_index=True, return_inverse=True)
                self.piece[members] = members[first][inverse.reshape(-1)]
                continue
            low, high = self.low[members].min(axis=0), self.high[members].max(axis=0)
            spans = self.high[members] - self.low[members]
            if len(members) > 1 and spans.prod(axis=1).sum() >= (high - low).prod():
                self.piece[members] = members[0]
                self.low[members[0]], self.high[members[0]] = low, high
                self.repeats[members[0]] = bool(self.repeats[members].any())


def _flattened(pieces: _Pieces, table: Sequence[Look], pictures: Pictures) -> list[Look]:
    """The looks with a plain colour for each picture that a piece repeats more than `MAX_REPEATS` times, or
    for every picture used when none does: too many pieces then fill the tile's picture."""
    spans = (pieces.high - pieces.low).max(axis=1)
    used = np.unique(pieces.picture[pieces.picture >= 0])
    wide = np.unique(pieces.picture[(pieces.picture >= 0) & (spans > MAX_REPEATS)])
    flat = set((wide if len(wide) else used).tolist())
    colours = {}
    for picture in flat:
        mean = pictures.at(picture, MAX_HALVINGS - 1).reshape(-1, 3).mean(axis=0)
        colours[picture] = tuple(round(float(part)) for part in mean)
    return [look if look.picture not in flat else Look(None, colours[look.picture]) for look in table]


def compose(
    uvs: np.ndarray,
    charts: np.ndarray,
    looks: np.ndarray,
    table: Sequence[Look],
    pictures: Pictures,
    limit_px: int,
) -> Composed:
    """The picture of a tile: `uvs` (n, 2) the vertices' coordinates in the source's pictures, `charts` each
    one's chart, `looks` the look of each chart."""
    pieces = _Pieces(uvs, charts, looks, table)
    used = np.unique(pieces.piece)
    picture = pieces.picture[used]
    side = 2 * limit_px
    for halvings in range(MAX_HALVINGS):
        sizes = np.array([(1, 1) if p < 0 else pictures.size_at(p, halvings) for p in picture.tolist()])
        first = np.floor(pieces.low[used] * sizes).astype(np.int64) - PAD_PX
        last = np.ceil(pieces.high[used] * sizes).astype(np.int64) + PAD_PX
        first[picture < 0], last[picture < 0] = 0, SWATCH_PX
        spans = np.maximum(last - first, 1)
        placed = _packed(spans[:, 0], spans[:, 1], side)
        if placed is not None:
            break
    else:  # a picture repeated thousands of times: from there it is its mean colour
        return compose(uvs, charts, looks, _flattened(pieces, table, pictures), pictures, limit_px)
    lefts, tops, width, height = placed
    pixels = np.zeros((height, width, 3), dtype=np.uint8)
    for at in np.argsort(picture, kind="stable").tolist():  # picture by picture, so each is decoded once
        x, y, (w, h) = int(lefts[at]), int(tops[at]), spans[at].tolist()
        if picture[at] < 0:
            pixels[y : y + h, x : x + w] = table[pieces.look[used[at]]].colour
            continue
        source = pictures.at(int(picture[at]), halvings)
        there_h, there_w = source.shape[:2]
        columns, rows = np.arange(first[at, 0], last[at, 0]), np.arange(first[at, 1], last[at, 1])
        if pieces.repeats[used[at]]:
            columns, rows = columns % there_w, rows % there_h
        else:
            columns, rows = np.clip(columns, 0, there_w - 1), np.clip(rows, 0, there_h - 1)
        pixels[y : y + h, x : x + w] = source[rows[:, None], columns[None, :]]
    slot = np.searchsorted(used, pieces.piece)[charts]
    inside = (uvs - pieces.shift[charts]) * sizes[slot] - first[slot]
    inside[picture[slot] < 0] = SWATCH_PX / 2
    corner = np.column_stack([lefts[slot], tops[slot]])
    composed = ((corner + inside) / (width, height)).astype(np.float32)
    return Composed(_fitted(pixels, limit_px), composed)


def _fitted(pixels: np.ndarray, limit_px: int) -> np.ndarray:
    from PIL import Image

    height, width = pixels.shape[:2]
    if max(width, height) <= limit_px:
        return pixels
    share = limit_px / max(width, height)
    size = max(1, round(width * share)), max(1, round(height * share))
    return np.asarray(Image.fromarray(pixels).resize(size, Image.Resampling.BOX))


def encoded(pixels: np.ndarray) -> bytes:
    from PIL import Image

    out = io.BytesIO()
    Image.fromarray(pixels).save(out, "JPEG", quality=JPEG_QUALITY, subsampling=0)
    return out.getvalue()
