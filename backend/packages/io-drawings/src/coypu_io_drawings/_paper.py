"""The paper scene of a composed sheet (ADR 0023 §9; T-219 B, contracts 7, 8 and 12).

`build_scene` turns a composed sheet into the primitives the two paper writers draw: each model item mapped to
paper through its viewport's transform (float64, `ViewTransform.to_paper`), each paper item as it is, every
symbol expanded, and every hatch cut into its lines at the hatch's angle, spacing and phase. The PDF and the
SVG writers draw this scene and nothing else, so the two files agree by construction. Paper is in millimetres
from the bottom-left corner."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Final

from coypu_drafting import model
from coypu_drafting.hatch import hatch_lines
from coypu_drafting.model import SymbolShape
from coypu_drafting.text import FontMetrics, em_mm, text_origin
from coypu_drafting.transform import ViewTransform
from coypu_io_drawings.catalogue import builtin_definitions
from coypu_io_drawings.message_keys import MESSAGES
from coypu_kernel.cancel import CancelToken
from coypu_kernel.messages import keyed

CHECK_EVERY: Final = 1000
PNG_SIGNATURE: Final = b"\x89PNG\r\n\x1a\n"
Point = tuple[float, float]


@dataclass(frozen=True, eq=False)
class HatchOp:
    """A hatch: its lines, each a pair of paper points in millimetres, in the pattern's pen."""

    pen: model.Pen
    segments: tuple[tuple[Point, Point], ...]


@dataclass(frozen=True, eq=False)
class PathOp:
    """A polyline or a closed polygon in paper millimetres. `solid` is a solid fill colour; `hatch` the hatch
    lines of a hatched polygon. `clip` names the viewport whose frame clips it, or None on paper. `holes` are
    the rings the fill leaves out, each stroked in the pen (T-294)."""

    layer: str
    points: tuple[Point, ...]
    closed: bool
    pen: model.Pen
    solid: str | None
    hatch: HatchOp | None
    clip: str | None
    holes: tuple[tuple[Point, ...], ...] = ()


@dataclass(frozen=True)
class CircleOp:
    """A circle of a symbol, in paper millimetres."""

    layer: str
    centre: Point
    radius: float
    pen: model.Pen
    clip: str | None


@dataclass(frozen=True)
class TextOp:
    """A text: its baseline start, rotation, face, em size in millimetres and colour."""

    layer: str
    text: str
    origin: Point
    rotation_rad: float
    face: str
    em_mm: float
    colour: str
    clip: str | None = None


@dataclass(frozen=True, eq=False)
class ImageOp:
    """An embedded raster placed on the unit square's corners: `corners` are the paper points of the image's
    bottom-left, bottom-right and top-left corners, so a model image in a rotated viewport is a
    parallelogram."""

    layer: str
    png: bytes
    corners: tuple[Point, Point, Point]
    clip: str | None


@dataclass(frozen=True)
class ClipOp:
    """A viewport's clip: its frame rectangle (x, y, width, height) in paper millimetres."""

    key: str
    rect: tuple[float, float, float, float]


@dataclass(frozen=True, eq=False)
class SheetScene:
    """The paper of one sheet: its size, its layers in drawing order, its viewport clips and its primitives in
    drawing order. Model primitives come first, one run per viewport, and paper primitives after them."""

    paper: tuple[float, float]
    layers: tuple[str, ...]
    clips: tuple[ClipOp, ...]
    ops: tuple[PathOp | CircleOp | TextOp | ImageOp, ...]


def symbol_library(sheet: model.ComposedSheet | None = None) -> Mapping[str, SymbolShape]:
    """The symbols a writer expands for `sheet`: the shapes the sheet carries from its style (T-258), over
    the built-in library (the neutral style's, ADR 0023 §2) for a name it does not carry."""
    library = _neutral_symbols()
    if sheet is None or not sheet.symbols:
        return library
    return {**library, **sheet.symbols}


@lru_cache(maxsize=1)
def _neutral_symbols() -> Mapping[str, SymbolShape]:
    definitions = builtin_definitions()
    return definitions.style(definitions.builtin["neutral"]).symbols


def check_png(name: str, data: bytes) -> None:
    """Refuses an image that is not a PNG file (contract 3)."""
    if len(data) < 24 or data[:8] != PNG_SIGNATURE or data[12:16] != b"IHDR":
        raise keyed(MESSAGES, "drawing.image_not_png", name=name)


def build_scene(
    sheet: model.ComposedSheet,
    metrics: FontMetrics,
    symbols: Mapping[str, SymbolShape],
    cancel: CancelToken | None = None,
) -> SheetScene:
    """The paper scene of `sheet`. Equal sheets give equal scenes."""
    layers = {layer.name: layer for layer in sheet.layers}
    builder = _Builder(layers, metrics, symbols, cancel)
    clips: list[ClipOp] = []
    for composed in sheet.viewports:
        if not composed.model_items:
            continue
        frame = composed.frame
        transform = ViewTransform(frame, frame.scale_n, frame.rotation_rad, frame.model_origin)
        clips.append(ClipOp(frame.viewport_id, frame.rect))
        for item in composed.model_items:
            builder.tick()
            if isinstance(item, model.Path):
                rings = [_pairs(transform.to_paper(ring)) for ring in item.rings]
                builder.add(_path_op(item, rings, layers, frame.viewport_id))
            else:
                left, bottom, right, top = _normal_box(item.frame)
                corners = transform.to_paper([(left, bottom), (right, bottom), (left, top)])
                builder.add(_image_op(item, _points3(corners), frame.viewport_id, layers))
    for item in sheet.paper_items:
        builder.tick()
        if isinstance(item, model.Path):
            builder.add(_path_op(item, [_pairs(ring) for ring in item.rings], layers, None))
        elif isinstance(item, model.Text):
            builder.add(builder.text(item))
        elif isinstance(item, model.Symbol):
            builder.extend(builder.symbol(item))
        else:
            left, bottom, right, top = _normal_box(item.frame)
            builder.add(_image_op(item, ((left, bottom), (right, bottom), (left, top)), None, layers))
    return SheetScene(
        paper=(float(sheet.paper[0]), float(sheet.paper[1])),
        layers=tuple(layer.name for layer in sheet.layers),
        clips=tuple(clips),
        ops=tuple(builder.ops),
    )


class _Builder:
    def __init__(
        self,
        layers: Mapping[str, model.Layer],
        metrics: FontMetrics,
        symbols: Mapping[str, SymbolShape],
        cancel: CancelToken | None,
    ) -> None:
        self.layers = layers
        self.metrics = metrics
        self.symbols = symbols
        self.cancel = cancel
        self.ops: list[PathOp | CircleOp | TextOp | ImageOp] = []
        self.count = 0

    def tick(self) -> None:
        self.count += 1
        if self.cancel is not None and self.count % CHECK_EVERY == 0:
            self.cancel.check()

    def add(self, op: PathOp | CircleOp | TextOp | ImageOp) -> None:
        self.ops.append(op)

    def extend(self, ops: Sequence[PathOp | CircleOp | TextOp | ImageOp]) -> None:
        self.ops.extend(ops)

    def text(self, item: model.Text) -> TextOp:
        layer = _layer(self.layers, item.layer)
        face = self.metrics.faces[item.face]
        return TextOp(
            layer=item.layer,
            text=item.text,
            origin=text_origin(item, self.metrics),
            rotation_rad=item.rotation_rad,
            face=item.face,
            em_mm=em_mm(face, item.height_mm),
            colour=layer.pen.colour,
        )

    def symbol(self, item: model.Symbol) -> list[PathOp | CircleOp]:
        layer = _layer(self.layers, item.layer)
        if item.name not in self.symbols:
            raise keyed(MESSAGES, "drawing.symbol_unknown", name=item.name)
        shape = self.symbols[item.name]
        cos, sin = math.cos(item.rotation_rad), math.sin(item.rotation_rad)
        at = (float(item.at[0]), float(item.at[1]))
        found: list[PathOp | CircleOp] = []
        for path in shape.paths:
            points = tuple(_place(at, item.scale, cos, sin, float(x), float(y)) for x, y in path.points)
            found.append(PathOp(item.layer, points, path.closed, layer.pen, None, None, None))
            self.tick()
        for centre_x, centre_y, radius in shape.circles:
            centre = _place(at, item.scale, cos, sin, centre_x, centre_y)
            found.append(CircleOp(item.layer, centre, item.scale * radius, layer.pen, None))
            self.tick()
        return found


def _layer(layers: Mapping[str, model.Layer], name: str) -> model.Layer:
    if name not in layers:
        raise keyed(MESSAGES, "drawing.layer_unknown", layer=name)
    return layers[name]


def _normal_box(box: model.Box) -> tuple[float, float, float, float]:
    x0, y0, x1, y1 = box
    return (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))


def _pairs(points: Any) -> tuple[Point, ...]:
    """The points of an (n, 2) array or a sequence of pairs, as float pairs."""
    rows = points.tolist() if hasattr(points, "tolist") else points
    return tuple((float(x), float(y)) for x, y in rows)


def _place(at: Point, scale: float, cos: float, sin: float, x: float, y: float) -> Point:
    """A symbol point in symbol millimetres, scaled, rotated and moved to its insertion point."""
    return (at[0] + scale * (cos * x - sin * y), at[1] + scale * (sin * x + cos * y))


def _points3(points: Any) -> tuple[Point, Point, Point]:
    first, second, third = _pairs(points)
    return (first, second, third)


def _path_op(
    item: model.Path, rings: Sequence[tuple[Point, ...]], layers: Mapping[str, model.Layer], clip: str | None
) -> PathOp:
    points, *holes = rings
    layer = _layer(layers, item.layer)
    pen = item.pen if item.pen is not None else layer.pen
    solid: str | None = None
    hatch: HatchOp | None = None
    if item.fill is not None and len(points) >= 3:
        if item.fill.kind == "solid":
            solid = item.fill.colour
        else:
            pattern = item.fill.hatch
            assert pattern is not None, "a hatch fill always carries its pattern (model.Fill)"
            segments = tuple(_pairs(segment) for segment in hatch_lines(rings, pattern, 1.0).tolist())
            hatch = HatchOp(pattern.pen, segments)
    return PathOp(item.layer, points, item.closed, pen, solid, hatch, clip, tuple(holes))


def _image_op(
    item: model.Image,
    corners: tuple[Point, Point, Point],
    clip: str | None,
    layers: Mapping[str, model.Layer],
) -> ImageOp:
    _layer(layers, item.layer)
    check_png(f"image on layer {item.layer}", item.png)
    return ImageOp(item.layer, item.png, corners, clip)
