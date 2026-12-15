"""The embedded Noto Sans faces (T-215 A, contract A5): they load, cover the Czech letters, ship their licence
and are
found through importlib.resources. The bytes are pinned by SHA-256 so a changed file fails here."""

from __future__ import annotations

import hashlib
from importlib import resources

import pytest
from fontTools.ttLib import TTFont

from coypu_io_drawings.fonts import FACE_FILES, font_bytes, licence_bytes, load_font_metrics

PINNED = {
    "NotoSans-Regular.ttf": ("478c558ea716033cd60c03438f628dfa75694dcf6b5f6d505a2f05fd2b4f3823", 621_572),
    "NotoSans-Bold.ttf": ("1df075a380fc7cb898acf64c1f7b3b4dd780de3caa860178bf929de35817a913", 631_484),
    "OFL.txt": ("cee9892f9f0cc8fe882c9e9537ee6a89621d86ee7ceaf70b02e2b2b1c25c061a", 4_396),
}
CZECH_LOWER = "ěščřžýáíéůúďťňóõ"
CZECH_UPPER = "ĚŠČŘŽÝÁÍÉŮÚĎŤŇÓ"


@pytest.mark.parametrize("name", sorted(PINNED))
def test_each_shipped_file_matches_its_pinned_digest_and_size(name: str) -> None:
    data = (resources.files("coypu_io_drawings") / "fonts" / name).read_bytes()
    digest, size = PINNED[name]
    assert len(data) == size
    assert hashlib.sha256(data).hexdigest() == digest


def test_importlib_finds_both_faces_and_the_licence() -> None:
    for name in (*FACE_FILES.values(), "OFL.txt"):
        assert (resources.files("coypu_io_drawings") / "fonts" / name).is_file(), name
    assert b"SIL OPEN FONT LICENSE" in licence_bytes().upper()


def test_both_faces_load_and_report_their_metrics() -> None:
    metrics = load_font_metrics()
    assert metrics.family == "Noto Sans"
    for face in ("regular", "bold"):
        assert metrics.faces[face].units_per_em == 1000
        assert metrics.faces[face].cap_height == 714


@pytest.mark.parametrize("face", ["regular", "bold"])
def test_the_cmap_covers_every_czech_letter_and_capital(face: str) -> None:
    font = TTFont(_path(face))
    cmap = font.getBestCmap()
    for char in CZECH_LOWER + CZECH_UPPER + " .,-":
        assert ord(char) in cmap, char


def _path(face: str):
    import io

    return io.BytesIO(font_bytes(face))
