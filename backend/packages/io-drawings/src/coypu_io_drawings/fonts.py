"""The bundled font of the drawings (ADR 0023 §8): Noto Sans, Regular and Bold, under the SIL Open Font
License.

The metrics are read once per process with fontTools; the drawing model takes them as plain data. The font
files and their licence ship inside this package, so `importlib.resources` finds them in an installed copy.
"""

from __future__ import annotations

import functools
import io
from collections.abc import Mapping
from importlib import resources
from typing import Final

from coypu_drafting.text import FaceMetrics, FontMetrics

FONT_FAMILY: Final = "Noto Sans"
FONT_PACKAGE: Final = "coypu_io_drawings"
FONT_FOLDER: Final = "fonts"
FACE_FILES: Final[Mapping[str, str]] = {
    "regular": "NotoSans-Regular.ttf",
    "bold": "NotoSans-Bold.ttf",
}
LICENCE_FILE: Final = "OFL.txt"


def font_bytes(face: str) -> bytes:
    """The TrueType bytes of a face ("regular" or "bold")."""
    return (resources.files(FONT_PACKAGE) / FONT_FOLDER / FACE_FILES[face]).read_bytes()


def licence_bytes() -> bytes:
    """The SIL Open Font License text that ships beside the faces."""
    return (resources.files(FONT_PACKAGE) / FONT_FOLDER / LICENCE_FILE).read_bytes()


def _face_metrics(data: bytes) -> FaceMetrics:
    from fontTools.ttLib import TTFont  # deferred: an optional dependency of the writers (ADR 0012)

    font = TTFont(io.BytesIO(data))
    units_per_em = int(font["head"].unitsPerEm)
    hhea = font["hhea"]
    os2 = font["OS/2"]
    hmtx = font["hmtx"]
    advances = {int(code): int(hmtx[glyph][0]) for code, glyph in font.getBestCmap().items()}
    notdef = font.getGlyphName(0)
    return FaceMetrics(
        units_per_em=units_per_em,
        ascender=int(hhea.ascent),
        descender=int(hhea.descent),
        cap_height=int(os2.sCapHeight),
        advances=advances,
        missing_advance=int(hmtx[notdef][0]),
    )


@functools.lru_cache(maxsize=1)
def load_font_metrics() -> FontMetrics:
    """The metrics of both faces, read once per process."""
    faces = {face: _face_metrics(font_bytes(face)) for face in FACE_FILES}
    return FontMetrics(family=FONT_FAMILY, faces=faces)
