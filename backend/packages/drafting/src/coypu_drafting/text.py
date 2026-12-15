"""Text metrics (ADR 0023 §8; contract A5). The composer and every writer measure text with the same advances.

The em size of a text is `height_mm · units_per_em / cap_height`, so the cap height is the text height.
Kerning is off: a width is the sum of the advances. Metrics are plain data; `io-drawings` reads them from
the font files.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final

from coypu_drafting.message_keys import MESSAGES
from coypu_drafting.model import Text, TextRole
from coypu_kernel.messages import keyed

if TYPE_CHECKING:
    from coypu_drafting.definitions import DrawingStyle

ELLIPSIS: Final = "…"
LABEL_ALLOWANCE_MM: Final = 0.5


@dataclass(frozen=True)
class FaceMetrics:
    """One face: its units per em, the ascender and descender (the descender is negative), the cap height, the
    advance of each code point (`advances`) and the advance of a missing glyph, all in font units."""

    units_per_em: int
    ascender: int
    descender: int
    cap_height: int
    advances: Mapping[int, int]
    missing_advance: int

    def __post_init__(self) -> None:
        if self.units_per_em <= 0 or self.cap_height <= 0:
            raise keyed(MESSAGES, "drafting.face_metrics")
        if self.descender > 0:
            raise keyed(MESSAGES, "drafting.face_descender")


@dataclass(frozen=True)
class FontMetrics:
    """A family and its faces, by name: "regular" and "bold"."""

    family: str
    faces: Mapping[str, FaceMetrics]


@dataclass(frozen=True)
class FittedText:
    text: str
    height_mm: float
    cut: bool


def em_mm(face: FaceMetrics, height_mm: float) -> float:
    """The em size in millimetres of a text whose cap height is `height_mm`."""
    return height_mm * face.units_per_em / face.cap_height


def text_width(metrics: FontMetrics, text: str, height_mm: float, face: str) -> float:
    """The width in millimetres: the sum of the advances at the em size, with no kerning."""
    typeface = metrics.faces[face]
    units = sum(typeface.advances.get(ord(char), typeface.missing_advance) for char in text)
    return units * em_mm(typeface, height_mm) / typeface.units_per_em


def missing_codepoints(metrics: FontMetrics, text: str, face: str) -> tuple[int, ...]:
    """The code points of `text` that the face does not carry, in order of first appearance."""
    advances = metrics.faces[face].advances
    found: list[int] = []
    for char in text:
        code = ord(char)
        if code not in advances and code not in found:
            found.append(code)
    return tuple(found)


def _justify_fractions(justify: str) -> tuple[float, float]:
    vertical = {"b": 0.0, "m": 0.5, "t": 1.0}[justify[0]]
    horizontal = {"l": 0.0, "c": 0.5, "r": 1.0}[justify[1]]
    return horizontal, vertical


def text_origin(text: Text, metrics: FontMetrics) -> tuple[float, float]:
    """The start of the baseline, given the anchor, the justification and the rotation.

    `b` aligns the baseline with the anchor, `m` the middle of the cap height, `t` the top of the cap
    height.
    """
    width = text_width(metrics, text.text, text.height_mm, text.face)
    fraction_x, fraction_y = _justify_fractions(text.justify)
    offset_x = fraction_x * width
    offset_y = fraction_y * text.height_mm
    cos, sin = math.cos(text.rotation_rad), math.sin(text.rotation_rad)
    rotated_x = cos * offset_x - sin * offset_y
    rotated_y = sin * offset_x + cos * offset_y
    return (text.anchor[0] - rotated_x, text.anchor[1] - rotated_y)


def text_box(text: Text, metrics: FontMetrics) -> tuple[tuple[float, float], ...]:
    """The four corners of a text's rotated rectangle: from the descender to the cap height plus 0.5 mm, and
    the advance width. Corners are in counter-clockwise order from the baseline start."""
    face = metrics.faces[text.face]
    width = text_width(metrics, text.text, text.height_mm, text.face)
    depth = text.height_mm * (-face.descender) / face.cap_height
    top = text.height_mm + LABEL_ALLOWANCE_MM
    origin_x, origin_y = text_origin(text, metrics)
    cos, sin = math.cos(text.rotation_rad), math.sin(text.rotation_rad)
    corners = ((0.0, -depth), (width, -depth), (width, top), (0.0, top))
    return tuple((origin_x + cos * x - sin * y, origin_y + sin * x + cos * y) for x, y in corners)


def fit_text(
    text: str,
    width_mm: float,
    role: str,
    style: DrawingStyle,
    metrics: FontMetrics,
    *,
    max_height_mm: float | None = None,
) -> FittedText:
    """Fit `text` into `width_mm`: shrink the role's height down to its minimum, then cut the text and end it
    with an ellipsis. `max_height_mm` caps the height first (a title-block cell's inside height)."""
    spec: TextRole = style.text_roles[role]
    height = spec.height_mm
    floor = spec.min_height_mm
    if max_height_mm is not None:
        height = min(height, max_height_mm)
        floor = min(floor, max_height_mm)
    width = text_width(metrics, text, height, spec.face)
    if width <= width_mm:
        return FittedText(text, height, False)
    needed = height * width_mm / width if width > 0.0 else height
    if needed >= floor:
        return FittedText(text, needed, False)
    cut = ""
    for length in range(len(text) - 1, -1, -1):
        candidate = text[:length] + ELLIPSIS
        if text_width(metrics, candidate, floor, spec.face) <= width_mm:
            cut = candidate
            break
    if cut == "" and text_width(metrics, ELLIPSIS, floor, spec.face) <= width_mm:
        cut = ELLIPSIS
    return FittedText(cut, floor, True)
