"""The PNG writer (T-284, contract 5): a sheet as a picture at 150, 300 or 600 dots per inch.

It draws the paper scene the PDF and the SVG draw (`_paper.build_scene`): the same lines in the same pens, the
same texts at the same origins with the same advances, clipped to the same frames. One file per sheet, named
as the SVG names its files, of the paper's size, with its resolution written in it (`pHYs`), so that a program
which reads it places the sheet at its true size.

The picture is drawn band by band, each band `SAMPLES` times finer in both directions and then averaged, which
smooths the thin lines. One band is in memory at a time, so an A0 sheet at 600 dpi takes about 100 MB and not
the 5 GB of the whole picture. Pillow draws; it is imported when the first picture is written. Equal input
gives equal bytes with one version of Pillow and zlib.

The sheets of a set are drawn in a few worker processes (`png_pool`, T-294), with the same bytes.
"""

from __future__ import annotations

import io
import math
import struct
import zlib
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

import numpy as np

from coypu_drafting import model
from coypu_drafting.rings import keyhole
from coypu_drafting.text import FontMetrics
from coypu_io_drawings._files import write_all
from coypu_io_drawings._paper import (
    PNG_SIGNATURE,
    CircleOp,
    ImageOp,
    PathOp,
    SheetScene,
    TextOp,
    build_scene,
    symbol_library,
)
from coypu_io_drawings.fonts import font_bytes
from coypu_io_drawings.message_keys import MESSAGES
from coypu_io_drawings.png_pool import Picture, draw_all
from coypu_io_drawings.report import WriteReport
from coypu_io_drawings.svg import sheet_paths
from coypu_kernel.cancel import CancelToken
from coypu_kernel.messages import keyed

SAMPLES: Final = {150: 4, 300: 3, 600: 2}
"""The resolutions a sheet can be written at, each with how many times finer it is drawn."""
MM_PER_INCH: Final = 25.4
BAND_PX: Final = 256
MAX_CHUNK: Final = 256
"""A longer polyline is drawn in runs of this many points, so that a band draws only the runs it meets."""
CIRCLE_STEP_PX: Final = 2.0
PAPER_COLOUR: Final = "#ffffff"

Rect = tuple[float, float, float, float]


@dataclass(frozen=True, eq=False)
class _Shape:
    """One thing to draw: its extent down the sheet in samples, and the call that draws it into a band whose
    first row of samples is given."""

    top: float
    bottom: float
    draw: Callable[[Any, Any, int], None]


def picture(sheet: model.ComposedSheet, metrics: FontMetrics, dpi: int, token: CancelToken) -> Picture:
    """A sheet's PNG file and the number of its primitives."""
    scene = build_scene(sheet, metrics, symbol_library(sheet), token)
    return _Raster(scene, metrics, dpi, token).png(), len(scene.ops)


def write_png(
    composed_sheets: Sequence[model.ComposedSheet],
    path: Path,
    *,
    metrics: FontMetrics,
    dpi: int = 300,
    cancel: CancelToken | None = None,
    progress: Callable[[int], None] | None = None,
    workers: int | None = None,
) -> WriteReport:
    """Writes each sheet as a PNG file. One sheet writes `path`; several write numbered files beside it. Every
    file is written atomically, so a cancelled or failed write leaves none behind. `progress` is told the
    number of sheets drawn after each, and `workers` is the number of processes that draw them
    (`png_pool.worker_count` when None; 0 draws them here)."""
    if dpi not in SAMPLES:
        raise keyed(MESSAGES, "drawing.png_dpi", dpi=dpi, allowed=", ".join(str(item) for item in SAMPLES))
    sheets = tuple(composed_sheets)
    token = cancel if cancel is not None else CancelToken()
    drawn = draw_all(
        sheets,
        metrics,
        dpi,
        token,
        lambda sheet: picture(sheet, metrics, dpi, token),
        workers=workers,
        progress=progress,
    )
    targets = sheet_paths(Path(path), len(sheets))
    files = write_all([(target, data) for target, (data, _) in zip(targets, drawn, strict=True)], token)
    return WriteReport(files=files, sheets=len(sheets), entities=sum(entities for _, entities in drawn))


def pixel_size(paper: tuple[float, float], dpi: int) -> tuple[int, int]:
    """The width and the height in pixels of a paper in millimetres."""
    return max(1, round(paper[0] * dpi / MM_PER_INCH)), max(1, round(paper[1] * dpi / MM_PER_INCH))


def _chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def clip_segments(starts: np.ndarray, ends: np.ndarray, rect: Rect) -> tuple[np.ndarray, np.ndarray]:
    """The parts of the segments inside `rect` (Liang and Barsky), and which of them are not empty."""
    low = np.zeros(len(starts))
    high = np.ones(len(starts))
    delta = ends - starts
    for axis, first, last in ((0, rect[0], rect[0] + rect[2]), (1, rect[1], rect[1] + rect[3])):
        step = delta[:, axis]
        still = np.abs(step) < 1e-12
        outside = still & ((starts[:, axis] < first) | (starts[:, axis] > last))
        safe = np.where(still, 1.0, step)
        a, b = (first - starts[:, axis]) / safe, (last - starts[:, axis]) / safe
        low = np.where(still, low, np.maximum(low, np.minimum(a, b)))
        high = np.where(still, high, np.minimum(high, np.maximum(a, b)))
        high = np.where(outside, -1.0, high)
    stops = np.where((high == 1.0)[:, None], ends, starts + high[:, None] * delta)
    parts = np.stack([starts + low[:, None] * delta, stops], axis=1)
    return parts, high > low


def clip_polyline(points: np.ndarray, rect: Rect | None) -> list[np.ndarray]:
    """The runs of a polyline inside `rect`, in order; the polyline itself without one or when it lies
    inside."""
    if rect is None or len(points) < 2:
        return [points]
    first, last = np.array(rect[:2]), np.array(rect[:2]) + np.array(rect[2:])
    if np.all(points >= first) and np.all(points <= last):
        return [points]
    parts, kept = clip_segments(points[:-1], points[1:], rect)
    runs: list[list[np.ndarray]] = []
    for index in np.nonzero(kept)[0]:
        a, b = parts[index]
        if runs and kept[index - 1] and np.array_equal(runs[-1][-1], a):
            runs[-1].append(b)
        else:
            runs.append([a, b])
    return [np.array(run) for run in runs]


def clip_polygon(points: np.ndarray, rect: Rect | None) -> np.ndarray:
    """A polygon cut to a rectangle (Sutherland and Hodgman), the cut edges on its sides."""
    if rect is None:
        return points
    ring = points
    for axis, bound, side in (
        (0, rect[0], 1.0),
        (0, rect[0] + rect[2], -1.0),
        (1, rect[1], 1.0),
        (1, rect[1] + rect[3], -1.0),
    ):
        if len(ring) == 0:
            break
        depth = side * (ring[:, axis] - bound)
        if np.all(depth >= 0.0):
            continue
        out: list[np.ndarray] = []
        for index in range(len(ring)):
            before, now = depth[index - 1], depth[index]
            if (before >= 0.0) != (now >= 0.0):
                out.append(ring[index - 1] + before / (before - now) * (ring[index] - ring[index - 1]))
            if now >= 0.0:
                out.append(ring[index])
        ring = np.array(out).reshape(-1, 2)
    return ring


def dashed(points: np.ndarray, dashes: Sequence[float]) -> list[np.ndarray]:
    """The dashes of a polyline: the pattern's lengths by turns drawn and left out, from its start."""
    steps = np.hypot(*np.diff(points, axis=0).T)
    along = np.concatenate([[0.0], np.cumsum(steps)])
    total, period = float(along[-1]), float(sum(dashes))
    if total <= 0.0 or period <= 0.0:
        return [points]
    offsets = np.cumsum([0.0, *dashes])
    out: list[np.ndarray] = []
    for turn in range(math.ceil(total / period)):
        for index in range(0, len(dashes), 2):
            a, b = turn * period + offsets[index], min(turn * period + offsets[index + 1], total)
            if a >= total:
                break
            inner = points[(along > a) & (along < b)]
            ends = [np.array([np.interp(s, along, points[:, axis]) for axis in (0, 1)]) for s in (a, b)]
            out.append(np.vstack([ends[0], inner, ends[1]]))
    return out


class _Raster:
    """One sheet's picture. Shapes are held in samples: x to the right, y down from the paper's top edge."""

    def __init__(self, scene: SheetScene, metrics: FontMetrics, dpi: int, token: CancelToken) -> None:
        from PIL import Image, ImageDraw, ImageFont

        self.image, self.drawing, self.font_module = Image, ImageDraw, ImageFont
        self.metrics, self.token, self.dpi = metrics, token, dpi
        self.samples = SAMPLES[dpi]
        self.scale = self.samples * dpi / MM_PER_INCH
        self.width, self.height = pixel_size(scene.paper, dpi)
        self.paper_height = scene.paper[1]
        self.clips = {clip.key: clip.rect for clip in scene.clips}
        self.fonts: dict[tuple[str, float], Any] = {}
        self.shapes: list[_Shape] = []
        for count, op in enumerate(scene.ops):
            if count % 256 == 0:
                token.check()
            rect = None if op.clip is None else self.clips[op.clip]
            if isinstance(op, PathOp):
                self.path(op, rect)
            elif isinstance(op, CircleOp):
                self.circle(op, rect)
            elif isinstance(op, TextOp):
                self.text(op)
            else:
                self.picture(op, rect)

    # --- the display list ---------------------------------------------------------------------------------

    def sampled(self, points: Any) -> np.ndarray:
        found = np.asarray(points, dtype=np.float64).reshape(-1, 2) * self.scale
        found[:, 1] = self.paper_height * self.scale - found[:, 1]
        return found

    def fill(self, points: np.ndarray, colour: str) -> None:
        if len(points) < 3:
            return
        ring = self.sampled(points)

        def draw(_band: Any, pencil: Any, top: int) -> None:
            pencil.polygon([(x, y - top) for x, y in ring.tolist()], fill=colour)

        self.shapes.append(_Shape(float(ring[:, 1].min()), float(ring[:, 1].max()), draw))

    def stroke(self, points: np.ndarray, pen: model.Pen, rect: Rect | None) -> None:
        lines = [points] if pen.linetype is None else dashed(points, [abs(d) for d in pen.linetype.dashes])
        wide = max(1, round(pen.width_mm * self.scale))
        for line in lines:
            for run in clip_polyline(line, rect):
                for start in range(0, max(len(run) - 1, 1), MAX_CHUNK):
                    self.run(self.sampled(run[start : start + MAX_CHUNK + 1]), wide, pen)

    def run(self, line: np.ndarray, wide: int, pen: model.Pen) -> None:
        if len(line) < 2:
            return
        reach = wide / 2.0 + 1.0
        ends = [line[0], line[-1]] if pen.cap == "round" and wide > 2 else []

        def draw(_band: Any, pencil: Any, top: int) -> None:
            shifted = [(x, y - top) for x, y in line.tolist()]
            pencil.line(shifted, fill=pen.colour, width=wide, joint="curve" if wide > 2 else None)
            for x, y in ends:
                box = (x - wide / 2.0, y - top - wide / 2.0, x + wide / 2.0, y - top + wide / 2.0)
                pencil.ellipse(box, fill=pen.colour)

        self.shapes.append(_Shape(float(line[:, 1].min()) - reach, float(line[:, 1].max()) + reach, draw))

    def path(self, op: PathOp, rect: Rect | None) -> None:
        points = np.array(op.points, dtype=np.float64).reshape(-1, 2)
        holes = [np.array(hole, dtype=np.float64).reshape(-1, 2) for hole in op.holes]
        if op.hatch is not None:
            for segment in op.hatch.segments:
                self.stroke(np.array(segment, dtype=np.float64), op.hatch.pen, rect)
        elif op.solid is not None and op.closed and len(points) >= 3:
            self.fill(clip_polygon(keyhole(points, holes), rect), op.solid)
        for ring in (points, *holes):
            self.stroke(np.vstack([ring, ring[:1]]) if op.closed else ring, op.pen, rect)

    def circle(self, op: CircleOp, rect: Rect | None) -> None:
        count = max(12, math.ceil(2.0 * math.pi * op.radius * self.scale / CIRCLE_STEP_PX))
        angles = np.linspace(0.0, 2.0 * math.pi, count + 1)
        ring = np.array(op.centre) + op.radius * np.column_stack([np.cos(angles), np.sin(angles)])
        self.stroke(ring, op.pen, rect)

    def font(self, face: str, size: float) -> Any:
        key = (face, round(size, 3))
        if key not in self.fonts:
            stream = io.BytesIO(font_bytes(face))
            basic = self.font_module.Layout.BASIC
            self.fonts[key] = self.font_module.truetype(stream, key[1], layout_engine=basic)
        return self.fonts[key]

    def text(self, op: TextOp) -> None:
        """A text, glyph by glyph at the font's own advances, as the PDF places it. A turned text is drawn
        level on a picture of its own and turned about the start of its baseline."""
        face = self.metrics.faces[op.face]
        size = op.em_mm * self.scale
        font = self.font(op.face, size)
        unit = size / face.units_per_em
        places, x = [], 0.0
        for character in op.text:
            places.append((x, character))
            x += face.advances.get(ord(character), face.missing_advance) * unit
        origin = self.sampled([op.origin])[0]
        above, below = 1.3 * size, 0.5 * size
        if op.rotation_rad == 0.0:

            def level(_band: Any, pencil: Any, top: int) -> None:
                for offset, character in places:
                    at = (origin[0] + offset, origin[1] - top)
                    pencil.text(at, character, font=font, fill=op.colour, anchor="ls")

            self.shapes.append(_Shape(origin[1] - above, origin[1] + below, level))
            return
        cos, sin = math.cos(op.rotation_rad), math.sin(op.rotation_rad)
        mask = self.image.new("L", (math.ceil(x + size), math.ceil(above + below)), 0)
        pencil = self.drawing.Draw(mask)
        for offset, character in places:
            pencil.text((size / 2.0 + offset, above), character, font=font, fill=255, anchor="ls")
        corners = np.array(
            [[-size / 2.0, -above], [x + size / 2.0, -above], [x + size / 2.0, below], [-size / 2.0, below]]
        )
        # Samples run down the sheet, so a turn to the left is clockwise in their axes.
        turned = origin + corners @ np.array([[cos, -sin], [sin, cos]])
        left, high = np.floor(turned.min(axis=0)).astype(int)
        right, low = np.ceil(turned.max(axis=0)).astype(int)
        shift = (left - origin[0], high - origin[1])
        back = (
            cos,
            -sin,
            cos * shift[0] - sin * shift[1] + size / 2.0,
            sin,
            cos,
            sin * shift[0] + cos * shift[1] + above,
        )
        extent = (int(right - left), int(low - high))
        stamp = mask.transform(extent, self.image.Transform.AFFINE, back, self.image.Resampling.BICUBIC)

        def slanted(band: Any, _pencil: Any, top: int) -> None:
            band.paste(op.colour, (int(left), int(high) - top), stamp)

        self.shapes.append(_Shape(float(high), float(low), slanted))

    def picture(self, op: ImageOp, rect: Rect | None) -> None:
        source = self.image.open(io.BytesIO(op.png)).convert("RGBA")
        p0, p1, p2 = (self.sampled([corner])[0] for corner in op.corners)
        corners = np.array([p0, p1, p2, p1 + p2 - p0])
        first, last = corners.min(axis=0), corners.max(axis=0)
        if rect is not None:
            box = self.sampled([(rect[0], rect[1]), (rect[0] + rect[2], rect[1] + rect[3])])
            first, last = np.maximum(first, box.min(axis=0)), np.minimum(last, box.max(axis=0))
        first = np.maximum(np.floor(first), 0.0)
        last = np.minimum(np.ceil(last), (self.width * self.samples, self.height * self.samples))
        if np.any(last <= first):
            return
        # The unit square's corner (0, 0) is the picture's top left, P2; x runs to P1 − P0 and y to P0 − P2.
        across, down = p1 - p0, p0 - p2
        inverse = np.linalg.inv(np.column_stack([across, down])) * np.array([[source.width], [source.height]])

        def draw(band: Any, _pencil: Any, top: int) -> None:
            start = max(first[1], float(top))
            stop = min(last[1], float(top + band.height))
            if stop <= start:
                return
            offset = inverse @ (np.array([first[0], start]) - p2)
            data = (*inverse[0], offset[0], *inverse[1], offset[1])
            extent = (int(last[0] - first[0]), int(stop - start))
            affine, smooth = self.image.Transform.AFFINE, self.image.Resampling.BILINEAR
            piece = source.transform(extent, affine, data, smooth)
            band.paste(piece, (int(first[0]), int(start) - top), piece)

        self.shapes.append(_Shape(float(first[1]), float(last[1]), draw))

    # --- the picture --------------------------------------------------------------------------------------

    def rows(self) -> Iterable[np.ndarray]:
        """The picture's bands from the top, each (rows, width, 3) bytes."""
        tops = np.array([shape.top for shape in self.shapes])
        bottoms = np.array([shape.bottom for shape in self.shapes])
        for start in range(0, self.height, BAND_PX):
            self.token.check()
            count = min(BAND_PX, self.height - start)
            top, bottom = start * self.samples, (start + count) * self.samples
            band = self.image.new("RGB", (self.width * self.samples, count * self.samples), PAPER_COLOUR)
            pencil = self.drawing.Draw(band)
            for index in np.nonzero((bottoms >= top) & (tops <= bottom))[0] if len(tops) else ():
                self.shapes[index].draw(band, pencil, top)
            yield np.asarray(band.reduce(self.samples), dtype=np.uint8)

    def png(self) -> bytes:
        """The file: 8-bit RGB, each row stored as its difference from the row above."""
        per_metre = round(self.dpi / MM_PER_INCH * 1000.0)
        packer = zlib.compressobj(6)
        parts = [
            PNG_SIGNATURE,
            _chunk(b"IHDR", struct.pack(">IIBBBBB", self.width, self.height, 8, 2, 0, 0, 0)),
            _chunk(b"pHYs", struct.pack(">IIB", per_metre, per_metre, 1)),
        ]
        before = np.zeros((1, 3 * self.width), dtype=np.uint8)
        for band in self.rows():
            flat = band.reshape(len(band), -1)
            up = np.full((len(flat), 3 * self.width + 1), 2, dtype=np.uint8)
            up[:, 1:] = flat - np.vstack([before, flat[:-1]])
            before = flat[-1:].copy()
            packed = packer.compress(up.tobytes())
            if packed:
                parts.append(_chunk(b"IDAT", packed))
        parts.append(_chunk(b"IDAT", packer.flush()))
        parts.append(_chunk(b"IEND", b""))
        return b"".join(parts)
