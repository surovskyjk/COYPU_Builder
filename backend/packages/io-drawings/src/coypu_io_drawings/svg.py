"""The SVG writer (ADR 0023 §9; T-219 B, contract 8).

One file per sheet, in millimetres: the `width` and `height` are the paper, and the `viewBox` is the same in
mm. Paper y is flipped (`y_svg = height − y`), so a path's coordinates are the composer's paper points
reflected. Each layer is a group, each viewport a `clipPath` with its items in a group clipped by it, and each
hatch a clip of its polygon with its lines. The text is named by its face and not embedded (ADR 0023 §8).
Equal input gives equal bytes.

Several sheets write `<stem>-<sheet number><suffix>` beside `path`. A composed sheet carries neither its
number nor its title, so the sheet number is its place in the sequence, counted from 1."""

from __future__ import annotations

import base64
import math
import re
from collections.abc import Sequence
from pathlib import Path
from typing import Final
from xml.sax.saxutils import escape

from coypu_drafting import model
from coypu_drafting.text import FontMetrics
from coypu_io_drawings._files import write_all
from coypu_io_drawings._paper import (
    CHECK_EVERY,
    CircleOp,
    HatchOp,
    ImageOp,
    PathOp,
    SheetScene,
    TextOp,
    build_scene,
    symbol_library,
)
from coypu_io_drawings.fonts import FONT_FAMILY
from coypu_io_drawings.report import WriteReport
from coypu_kernel.cancel import CancelToken

SVG_NAMESPACE: Final = "http://www.w3.org/2000/svg"
DECIMALS: Final = 4
UNSAFE_NAME: Final = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
UNSAFE_ID: Final = re.compile(r"[^A-Za-z0-9_.-]")
WEIGHTS: Final = {"regular": 400, "bold": 700}
Point = tuple[float, float]


def write_svg(
    composed_sheets: Sequence[model.ComposedSheet],
    path: Path,
    *,
    metrics: FontMetrics,
    cancel: CancelToken | None = None,
) -> WriteReport:
    """Writes each sheet as an SVG document (contract 8). One sheet writes `path`; several write numbered
    files beside it. Every file is written atomically, so a cancelled or failed write leaves none behind."""
    sheets = tuple(composed_sheets)
    token = cancel if cancel is not None else CancelToken()
    target = Path(path)
    targets = sheet_paths(target, len(sheets))
    payloads: list[tuple[Path, bytes]] = []
    entities = 0
    for sheet_target, sheet in zip(targets, sheets, strict=True):
        token.check()
        scene = build_scene(sheet, metrics, symbol_library(sheet), token)
        document = _Document(scene, token)
        payloads.append((sheet_target, document.render().encode("utf-8")))
        entities += document.entities
    files = write_all(payloads, token)
    return WriteReport(files=files, sheets=len(sheets), entities=entities)


def sheet_paths(target: Path, count: int) -> tuple[Path, ...]:
    """The file of each sheet: `target` itself for one sheet, else `<stem>-<number><suffix>` in its folder."""
    if count == 1:
        return (target,)
    names = [UNSAFE_NAME.sub("_", f"{target.stem}-{number}{target.suffix}") for number in range(1, count + 1)]
    return tuple(target.with_name(name) for name in names)


def _number(value: float) -> str:
    return format(round(float(value), DECIMALS) + 0.0, f".{DECIMALS}f")


def _identifier(text: str) -> str:
    return UNSAFE_ID.sub("_", text)


def _path_data(points: Sequence[Point], closed: bool) -> str:
    parts = [f"M{_number(points[0][0])} {_number(points[0][1])}"]
    parts += [f"L{_number(x)} {_number(y)}" for x, y in points[1:]]
    return " ".join(parts) + (" Z" if closed else "")


def _rings_data(rings: Sequence[Sequence[Point]], closed: bool) -> str:
    return " ".join(_path_data(ring, closed) for ring in rings)


def _stroke(pen: model.Pen) -> str:
    attributes = (
        f' stroke="{pen.colour}" stroke-width="{_number(pen.width_mm)}"'
        f' stroke-linecap="{pen.cap}" stroke-linejoin="{pen.join}"'
    )
    if pen.linetype is not None:
        dashes = " ".join(_number(abs(dash)) for dash in pen.linetype.dashes)
        attributes += f' stroke-dasharray="{dashes}"'
    return attributes


class _Document:
    """One sheet's document: its clips and hatch clips in `<defs>`, and its layer groups in drawing order."""

    def __init__(self, scene: SheetScene, token: CancelToken) -> None:
        self.scene = scene
        self.token = token
        self.width, self.height = scene.paper
        self.defs: list[str] = []
        self.hatches = 0
        self.entities = 0

    def tick(self) -> None:
        self.entities += 1
        if self.entities % CHECK_EVERY == 0:
            self.token.check()

    def render(self) -> str:
        for clip in self.scene.clips:
            x, y, width, height = clip.rect
            corners = ((x, y), (x + width, y), (x + width, y + height), (x, y + height))
            self.defs.append(
                f'<clipPath id="vp-{_identifier(clip.key)}">'
                f'<path d="{_path_data(self.flip(corners), True)}"/></clipPath>'
            )
        groups: list[str] = []
        for layer in self.scene.layers:
            ops = [op for op in self.scene.ops if op.layer == layer]
            if ops:
                groups.append(f'<g id="layer-{layer}" data-layer="{layer}">')
                groups.extend(self.layer_body(ops))
                groups.append("</g>")
        lines = [
            '<?xml version="1.0" encoding="UTF-8"?>',
            f'<svg xmlns="{SVG_NAMESPACE}" width="{_number(self.width)}mm" height="{_number(self.height)}mm"'
            f' viewBox="0 0 {_number(self.width)} {_number(self.height)}">',
        ]
        if self.defs:
            lines.append("<defs>" + "".join(self.defs) + "</defs>")
        lines.extend(groups)
        lines.append("</svg>")
        return "\n".join(lines) + "\n"

    def flip(self, points: Sequence[Point]) -> tuple[Point, ...]:
        return tuple((x, self.height - y) for x, y in points)

    def layer_body(self, ops: list[PathOp | CircleOp | TextOp | ImageOp]) -> list[str]:
        lines: list[str] = []
        start = 0
        while start < len(ops):
            clip_key = ops[start].clip
            end = start
            while end < len(ops) and ops[end].clip == clip_key:
                end += 1
            body = [self.element(op) for op in ops[start:end]]
            if clip_key is None:
                lines.extend(body)
            else:
                lines.append(f'<g clip-path="url(#vp-{_identifier(clip_key)})">')
                lines.extend(body)
                lines.append("</g>")
            start = end
        return lines

    def element(self, op: PathOp | CircleOp | TextOp | ImageOp) -> str:
        self.tick()
        if isinstance(op, PathOp):
            return self.path(op)
        if isinstance(op, CircleOp):
            x, y = self.flip((op.centre,))[0]
            return (
                f'<circle cx="{_number(x)}" cy="{_number(y)}" r="{_number(op.radius)}" fill="none"'
                f"{_stroke(op.pen)}/>"
            )
        if isinstance(op, TextOp):
            return self.text(op)
        return self.image(op)

    def path(self, op: PathOp) -> str:
        rings = [self.flip(ring) for ring in (op.points, *op.holes)]
        if op.hatch is not None:
            return self.hatch(op.hatch, rings) + self.outline(rings, op.closed, op.pen, "none")
        fill = op.solid if op.solid is not None and op.closed and len(op.points) >= 3 else None
        return self.outline(rings, op.closed, op.pen, fill or "none")

    def outline(self, rings: Sequence[Sequence[Point]], closed: bool, pen: model.Pen, fill: str) -> str:
        rule = ' fill-rule="evenodd"' if len(rings) > 1 else ""
        return f'<path d="{_rings_data(rings, closed)}" fill="{fill}"{rule}{_stroke(pen)}/>'

    def hatch(self, hatch: HatchOp, rings: Sequence[Sequence[Point]]) -> str:
        self.hatches += 1
        identifier = f"hatch-{self.hatches}"
        rule = ' clip-rule="evenodd"' if len(rings) > 1 else ""
        self.defs.append(
            f'<clipPath id="{identifier}"><path d="{_rings_data(rings, True)}"{rule}/></clipPath>'
        )
        lines: list[str] = []
        for segment in hatch.segments:
            self.tick()
            lines.append(
                f'<path d="{_path_data(self.flip(segment), False)}" fill="none"{_stroke(hatch.pen)}/>'
            )
        return f'<g clip-path="url(#{identifier})">' + "".join(lines) + "</g>"

    def text(self, op: TextOp) -> str:
        x, y = self.flip((op.origin,))[0]
        transform = ""
        if op.rotation_rad != 0.0:
            angle = -math.degrees(op.rotation_rad)
            transform = f' transform="rotate({_number(angle)} {_number(x)} {_number(y)})"'
        return (
            f'<text x="{_number(x)}" y="{_number(y)}" font-family="{FONT_FAMILY}, sans-serif"'
            f' font-size="{_number(op.em_mm)}" font-weight="{WEIGHTS[op.face]}" style="font-kerning:none"'
            f' xml:space="preserve" fill="{op.colour}"{transform}>{escape(op.text)}</text>'
        )

    def image(self, op: ImageOp) -> str:
        """The unit square of the image, top-left at the paper's P2 (the top-left corner of the frame): its x
        axis runs along P1 − P0 and its y axis down the frame, both with y flipped."""
        (x0, y0), (x1, y1), (x2, y2) = op.corners
        origin_x, origin_y = self.flip(((x2, y2),))[0]
        across = (x1 - x0, -(y1 - y0))
        down = (x0 - x2, -(y0 - y2))
        matrix = (
            f"matrix({_number(across[0])} {_number(across[1])} {_number(down[0])} {_number(down[1])}"
            f" {_number(origin_x)} {_number(origin_y)})"
        )
        encoded = base64.b64encode(op.png).decode("ascii")
        return (
            f'<image x="0" y="0" width="1" height="1" preserveAspectRatio="none" transform="{matrix}"'
            f' href="data:image/png;base64,{encoded}"/>'
        )
