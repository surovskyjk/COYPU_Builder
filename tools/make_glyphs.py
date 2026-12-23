"""Regenerate the letter outlines of the items' `text` primitive from the bundled Noto Sans Bold (T-273).

Run from backend/: `uv run --no-sync python ../tools/make_glyphs.py`. The table holds the Latin letters with
their diacritics (Czech, Slovak, Polish, German and the other languages of Latin-1 and Latin Extended-A), the
digits and common signs. Each outline is flattened to straight edges, its overlapping parts are joined, and it
is written in whole font units. The output is committed, so no font is read at run time. This tool is its only
writer, and a second run writes the same bytes.
"""

from __future__ import annotations

import io
import math
from pathlib import Path

from fontTools.pens.basePen import BasePen
from fontTools.ttLib import TTFont
from shapely import Polygon, unary_union

from coypu_io_drawings.fonts import font_bytes

ROOT = Path(__file__).resolve().parents[1]
FACE = "bold"
OUTPUT = ROOT / "backend/packages/design/src/coypu_design/placement/glyph_data.py"
CHARACTERS = (
    "".join(chr(code) for code in range(0x20, 0x7F))
    + "".join(chr(code) for code in range(0xA1, 0x180) if code != 0xAD)
    + "ȘșȚțẞ–—‘’‚“”„•…‰‹›€№™"
)
TOLERANCE = 7.0
"""How far a flattened curve may leave the outline, in font units (about 1 % of a capital's height)."""
LINE = 108

HEADER = '''"""The letter outlines of the `text` primitive, written by `tools/make_glyphs.py`. Do not edit.

The outlines come from Noto Sans Bold, Copyright 2022 The Noto Project Authors, licensed under the SIL Open
Font License, Version 1.1 (its text ships in `coypu_io_drawings/fonts/OFL.txt`).

One glyph a record: `<code point, hex> <advance> <contours>`, a contour being `x,y x,y ...` in font units, the
contours parted by `/`, a hole marked with `~` before it. A record ends with `;`.
"""

'''


class _FlatPen(BasePen):
    """Collects a glyph's contours as straight edges."""

    def __init__(self, glyphs: object) -> None:
        super().__init__(glyphs)
        self.contours: list[list[tuple[float, float]]] = []

    def _moveTo(self, pt: tuple[float, float]) -> None:
        self.contours.append([pt])

    def _lineTo(self, pt: tuple[float, float]) -> None:
        self.contours[-1].append(pt)

    def _qCurveToOne(self, control: tuple[float, float], end: tuple[float, float]) -> None:
        x0, y0 = self.contours[-1][-1]
        bend = math.hypot(x0 - 2 * control[0] + end[0], y0 - 2 * control[1] + end[1]) / 4.0
        steps = max(1, math.ceil(math.sqrt(bend / TOLERANCE)))
        for step in range(1, steps + 1):
            t = step / steps
            a, b, c = (1 - t) ** 2, 2 * t * (1 - t), t * t
            self.contours[-1].append(
                (a * x0 + b * control[0] + c * end[0], a * y0 + b * control[1] + c * end[1])
            )


def _area(points: list[tuple[float, float]]) -> float:
    return 0.5 * sum(
        x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(points, points[1:] + points[:1], strict=True)
    )


def _ring(points: list[tuple[float, float]], *, hole: bool) -> str:
    """A closed ring in whole units, without repeated or collinear points, from its least point on: the outer
    ones counter-clockwise, the holes clockwise."""
    whole: list[tuple[int, int]] = []
    for x, y in points:
        point = (round(x), round(y))
        if not whole or whole[-1] != point:
            whole.append(point)
    while len(whole) > 1 and whole[0] == whole[-1]:
        whole.pop()
    kept = [
        b
        for a, b, c in zip(whole[-1:] + whole[:-1], whole, whole[1:] + whole[:1], strict=True)
        if (b[0] - a[0]) * (c[1] - b[1]) != (b[1] - a[1]) * (c[0] - b[0])
    ]
    if (_area(kept) > 0.0) == hole:
        kept.reverse()
    start = kept.index(min(kept))
    return ("~" if hole else "") + " ".join(f"{x},{y}" for x, y in kept[start:] + kept[:start])


def _record(font: TTFont, character: str) -> str | None:
    name = font.getBestCmap().get(ord(character))
    if name is None:
        return None
    glyphs = font.getGlyphSet()
    pen = _FlatPen(glyphs)
    glyphs[name].draw(pen)
    # TrueType winds an outer contour clockwise and a hole counter-clockwise.
    outer = [Polygon(points) for points in pen.contours if len(points) > 2 and _area(points) < 0.0]
    holes = [Polygon(points) for points in pen.contours if len(points) > 2 and _area(points) > 0.0]
    shape = unary_union(outer).difference(unary_union(holes)) if outer else Polygon()
    parts = [] if shape.is_empty else list(getattr(shape, "geoms", [shape]))
    parts.sort(key=lambda part: part.bounds)
    rings: list[str] = []
    for part in parts:
        rings.append(_ring(list(part.exterior.coords), hole=False))
        rings.extend(sorted(_ring(list(ring.coords), hole=True) for ring in part.interiors))
    return f"{ord(character):x} {glyphs[name].width} {'/'.join(rings)};"


def _wrap(text: str) -> list[str]:
    """The records in lines of at most `LINE` characters, broken only at a space, which a reader restores."""
    lines: list[str] = []
    line = ""
    for word in text.split(" "):
        if line and len(line) + 1 + len(word) > LINE:
            lines.append(line)
            line = word
        else:
            line = f"{line} {word}" if line else word
    return [*lines, line]


def main() -> None:
    font = TTFont(io.BytesIO(font_bytes(FACE)))
    records = [record for c in sorted(set(CHARACTERS)) if (record := _record(font, c)) is not None]
    body: list[str] = []
    for record in records:
        body.extend(_wrap(record))
    text = (
        HEADER
        + f"UNITS_PER_EM = {font['head'].unitsPerEm}\n"
        + f"CAP_HEIGHT = {font['OS/2'].sCapHeight}\n"
        + 'GLYPHS = """\\\n'
        + "\n".join(body)
        + '\n"""\n'
    )
    OUTPUT.write_bytes(text.encode("utf-8"))
    print(f"{len(records)} glyphs, {len(text)} bytes")


if __name__ == "__main__":
    main()
