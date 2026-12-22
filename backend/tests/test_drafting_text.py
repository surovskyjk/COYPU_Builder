"""Text metrics (T-215 A, contract A5): widths from the advances, the nine justifications, fitting and missing
glyphs."""

from __future__ import annotations

import math
from importlib import resources

import pytest
from fontTools.ttLib import TTFont

from coypu_drafting.model import Text
from coypu_drafting.text import fit_text, missing_codepoints, text_origin, text_width
from drafting_support import definitions, metrics

CZECH = "Příliš žluťoučký kůň úpěl ďábelské ódy ĚŠČŘŽÝÁÍÉŮÚĎŤŇ"


def _independent_width(text: str, height_mm: float, file_name: str) -> float:
    """The width read with fontTools in the test itself: the advances of the cmap, at the em size of the
    cap."""
    with resources.as_file(resources.files("coypu_io_drawings") / "fonts" / file_name) as path:
        font = TTFont(path)
    units_per_em = font["head"].unitsPerEm
    cap_height = font["OS/2"].sCapHeight
    cmap = font.getBestCmap()
    advances = font["hmtx"].metrics
    units = sum(advances[cmap[ord(char)]][0] for char in text)
    em_mm = height_mm * units_per_em / cap_height
    return units * em_mm / units_per_em


def test_text_width_is_the_sum_of_the_advances_at_the_em_size() -> None:
    expected = _independent_width(CZECH, 2.5, "NotoSans-Regular.ttf")
    assert abs(text_width(metrics(), CZECH, 2.5, "regular") - expected) < 1e-9


def test_text_width_uses_the_cap_height_not_the_units_per_em() -> None:
    face = metrics().faces["regular"]
    wrong = sum(face.advances[ord(char)] for char in "ABC") * 2.5 / face.units_per_em
    assert abs(text_width(metrics(), "ABC", 2.5, "regular") - wrong) > 1e-3


def test_text_width_scales_with_the_height() -> None:
    assert math.isclose(
        text_width(metrics(), CZECH, 5.0, "bold"), 2.0 * text_width(metrics(), CZECH, 2.5, "bold")
    )


NINE = {
    "bl": (0.0, 0.0),
    "bc": (0.5, 0.0),
    "br": (1.0, 0.0),
    "ml": (0.0, 0.5),
    "mc": (0.5, 0.5),
    "mr": (1.0, 0.5),
    "tl": (0.0, 1.0),
    "tc": (0.5, 1.0),
    "tr": (1.0, 1.0),
}


@pytest.mark.parametrize("justify", sorted(NINE))
@pytest.mark.parametrize("rotation", [0.0, math.pi / 2])
def test_text_origin_matches_the_hand_computed_origin(justify: str, rotation: float) -> None:
    anchor = (50.0, 20.0)
    height = 2.5
    width = text_width(metrics(), "Abc", height, "regular")
    fraction_x, fraction_y = NINE[justify]
    offset_x, offset_y = fraction_x * width, fraction_y * height
    cos, sin = math.cos(rotation), math.sin(rotation)
    expected = (
        anchor[0] - (cos * offset_x - sin * offset_y),
        anchor[1] - (sin * offset_x + cos * offset_y),
    )
    text = Text("Abc", anchor, height, rotation, justify, "label", "regular", "annotation")
    origin = text_origin(text, metrics())
    assert abs(origin[0] - expected[0]) < 1e-9
    assert abs(origin[1] - expected[1]) < 1e-9


def test_a_missing_glyph_takes_the_missing_advance() -> None:
    face = metrics().faces["regular"]
    missing = "\U0010fffd"
    assert missing_codepoints(metrics(), "a" + missing, "regular") == (0x10FFFD,)
    expected = (face.advances[ord("a")] + face.missing_advance) * 2.5 / face.cap_height
    assert abs(text_width(metrics(), "a" + missing, 2.5, "regular") - expected) < 1e-9


def test_both_faces_read_the_same_czech_letters() -> None:
    for face in ("regular", "bold"):
        assert missing_codepoints(metrics(), CZECH, face) == ()


def test_fit_text_keeps_a_text_that_fits_at_its_height() -> None:
    style = definitions().style(definitions().builtin["neutral"])
    fitted = fit_text("Short", 100.0, "field", style, metrics())
    assert fitted.height_mm == style.text_roles["field"].height_mm
    assert not fitted.cut and fitted.text == "Short"


def test_fit_text_shrinks_to_the_minimum_then_cuts_with_an_ellipsis() -> None:
    style = definitions().style(definitions().builtin["neutral"])
    role = style.text_roles["field"]
    shrunk = fit_text("A reasonably long synthetic value", 60.0, "field", style, metrics())
    assert not shrunk.cut
    assert role.min_height_mm <= shrunk.height_mm < role.height_mm
    assert text_width(metrics(), shrunk.text, shrunk.height_mm, "regular") <= 60.0 + 1e-9

    cut = fit_text("A reasonably long synthetic value that will not fit", 12.0, "field", style, metrics())
    assert cut.cut
    assert cut.height_mm == role.min_height_mm
    assert cut.text.endswith("…")
    assert text_width(metrics(), cut.text, cut.height_mm, "regular") <= 12.0 + 1e-9


def test_fit_text_respects_a_height_cap() -> None:
    style = definitions().style(definitions().builtin["neutral"])
    capped = fit_text("Short", 100.0, "field", style, metrics(), max_height_mm=2.0)
    # The largest height of the EN ISO 3098 series within the cap (T-258).
    assert capped.height_mm == pytest.approx(1.8)
