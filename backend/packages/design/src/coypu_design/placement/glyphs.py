"""The letters of the `text` primitive (T-273): flat outlines with holes, laid out in the (y, z) plane.

The outlines are data (`glyph_data.py`, Noto Sans Bold), so no font is read here. A text reads from the -x
side: it runs along -y, stands on z = 0, and a capital letter without a mark is exactly `height` tall. Marks
above it and tails below it reach further. Letters are placed by their advance widths, without kerning.
"""

from __future__ import annotations

import functools
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

import numpy as np

from coypu_design.placement import glyph_data

ALIGNS: Final = ("left", "centre", "right")
_CHARACTER_SPLIT: Final = re.compile(r";\s*")


class FaceError(ValueError):
    """A face that cannot be triangulated, such as one wound the wrong way. No glyph of the table is one."""


@dataclass(frozen=True, eq=False)
class Glyph:
    """One letter in font units: its advance and its faces, each an outer ring (counter-clockwise) followed by
    its holes (clockwise)."""

    advance: float
    faces: tuple[tuple[np.ndarray, ...], ...]


@dataclass(frozen=True, eq=False)
class Face:
    """A flat face with holes in the (y, z) plane: its rings, one after the other in `points`, and its
    triangles, counter-clockwise about +x."""

    points: np.ndarray
    rings: tuple[tuple[int, int], ...]
    triangles: np.ndarray


@functools.cache
def _records() -> dict[str, str]:
    out: dict[str, str] = {}
    for record in _CHARACTER_SPLIT.split(glyph_data.GLYPHS.replace("\n", " ")):
        if record:
            code, _, rest = record.partition(" ")
            out[chr(int(code, 16))] = rest
    return out


def characters() -> frozenset[str]:
    """Every character a text may hold."""
    return frozenset(_records())


def missing(text: str) -> str:
    """The first character of `text` that has no glyph, or an empty text."""
    known = _records()
    return next((character for character in text if character not in known), "")


@functools.cache
def glyph(character: str) -> Glyph:
    advance, _, rings = _records()[character].partition(" ")
    faces: list[list[np.ndarray]] = []
    for ring in rings.split("/") if rings else ():
        hole = ring.startswith("~")
        points = np.array([[float(v) for v in p.split(",")] for p in ring.lstrip("~").split(" ")])
        if hole:
            faces[-1].append(points)
        else:
            faces.append([points])
    return Glyph(float(advance), tuple(tuple(face) for face in faces))


def _cross(a: np.ndarray, b: np.ndarray, c: np.ndarray) -> float:
    return float((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]))


def _blocks(a: np.ndarray, b: np.ndarray, c: np.ndarray, d: np.ndarray) -> bool:
    """Whether the edge c-d keeps a from seeing b: they cross, or one of the four ends lies on the other's
    edge without being one of its ends."""
    if any(np.array_equal(p, q) for p in (a, b) for q in (c, d)):
        return False
    o1, o2, o3, o4 = _cross(a, b, c), _cross(a, b, d), _cross(c, d, a), _cross(c, d, b)
    return (o1 >= 0.0) != (o2 > 0.0) and (o3 >= 0.0) != (o4 > 0.0)


def _bridged(points: np.ndarray, rings: Sequence[tuple[int, int]]) -> list[int]:
    """One ring of point indices through the outer ring and every hole: each hole, from the rightmost on, is
    joined to the nearest point that sees it by an edge walked both ways."""
    ring = list(range(rings[0][0], rings[0][1]))
    holes = sorted((list(range(a, b)) for a, b in rings[1:]), key=lambda h: -float(points[h][:, 0].max()))
    for number, hole in enumerate(holes):
        start = max(range(len(hole)), key=lambda i: (points[hole[i]][0], -points[hole[i]][1]))
        p = points[hole[start]]
        edges = [(ring[i - 1], ring[i]) for i in range(len(ring))]
        for later in holes[number:]:
            edges += [(later[i - 1], later[i]) for i in range(len(later))]
        order = sorted(range(len(ring)), key=lambda i: float(np.hypot(*(points[ring[i]] - p))))
        for i in order:
            q = points[ring[i]]
            before, after = points[ring[i - 1]], points[ring[(i + 1) % len(ring)]]
            left_turn = _cross(before, q, after) > 0.0
            inside = (_cross(before, q, p) > 0.0, _cross(q, after, p) > 0.0)
            if not (all(inside) if left_turn else any(inside)):
                continue
            if not any(_blocks(p, q, points[a], points[b]) for a, b in edges):
                break
        else:
            raise FaceError
        ring = ring[: i + 1] + hole[start:] + hole[: start + 1] + ring[i:]
    return ring


def _ear(points: np.ndarray, ring: list[int], i: int) -> bool:
    ia, ib, ic = ring[i - 1], ring[i], ring[(i + 1) % len(ring)]
    a, b, c = points[ia], points[ib], points[ic]
    if _cross(a, b, c) <= 0.0:
        return False
    others = points[np.array(ring)]
    d1 = (b[0] - a[0]) * (others[:, 1] - a[1]) - (b[1] - a[1]) * (others[:, 0] - a[0])
    d2 = (c[0] - b[0]) * (others[:, 1] - b[1]) - (c[1] - b[1]) * (others[:, 0] - b[0])
    d3 = (a[0] - c[0]) * (others[:, 1] - c[1]) - (a[1] - c[1]) * (others[:, 0] - c[0])
    held = (d1 >= 0.0) & (d2 >= 0.0) & (d3 >= 0.0)
    corner = np.all(others == a, axis=1) | np.all(others == b, axis=1) | np.all(others == c, axis=1)
    return not bool(np.any(held & ~corner))


def triangulate_rings(points: np.ndarray, rings: Sequence[tuple[int, int]]) -> np.ndarray:
    """Counter-clockwise triangles of a face: its outer ring counter-clockwise, its holes clockwise, each a
    range of `points`. Ear clipping of the ring that joins them; every triangle has an area, so they cover
    the face exactly once."""
    ring = _bridged(points, rings)
    out: list[tuple[int, int, int]] = []
    at = 0
    misses = 0
    while len(ring) > 3:
        at %= len(ring)
        if _ear(points, ring, at):
            out.append((ring[at - 1], ring[at], ring[(at + 1) % len(ring)]))
            del ring[at]
            misses = 0
        else:
            at += 1
            misses += 1
            if misses > len(ring):
                raise FaceError
    out.append((ring[0], ring[1], ring[2]))
    return np.array(out, dtype=np.int64)


@functools.cache
def glyph_faces(character: str) -> tuple[Face, ...]:
    """A letter's faces in font units with y to the left, as the (y, z) plane is read from the -x side."""
    out: list[Face] = []
    for rings in glyph(character).faces:
        # y points left, so the letter is mirrored and each ring walked backwards to keep its winding.
        turned = [ring[::-1] * np.array([-1.0, 1.0]) for ring in rings]
        ends = np.cumsum([len(ring) for ring in turned])
        ranges = tuple((int(end) - len(ring), int(end)) for ring, end in zip(turned, ends, strict=True))
        points = np.vstack(turned)
        out.append(Face(points, ranges, triangulate_rings(points, ranges)))
    return tuple(out)


def text_faces(value: str, height: float, align: str, max_width: float | None) -> list[Face]:
    """The faces of a text of capital height `height` [m]: standing on z = 0, and starting at, centred on or
    ending at y = 0 by its drawn letters. A text wider than `max_width` is narrowed to it, not made lower."""
    placed: list[tuple[Face, float]] = []
    pen = 0.0
    for character in value:
        placed.extend((face, pen) for face in glyph_faces(character))
        pen -= glyph(character).advance
    if not placed:
        return []
    left = max(float(face.points[:, 0].max()) + at for face, at in placed)
    right = min(float(face.points[:, 0].min()) + at for face, at in placed)
    scale = height / glyph_data.CAP_HEIGHT
    narrow = scale
    if max_width is not None and (left - right) * scale > max_width:
        narrow = max_width / (left - right)
    origin = {"left": left, "centre": (left + right) / 2.0, "right": right}[align]
    size = np.array([narrow, scale])
    return [
        Face((face.points + np.array([at - origin, 0.0])) * size, face.rings, face.triangles)
        for face, at in placed
    ]
