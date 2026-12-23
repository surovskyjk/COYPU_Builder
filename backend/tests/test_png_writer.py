"""The PNG writer (T-284, contract 5): the picture's size and resolution, and what lies where on it, measured
against the paper scene the PDF draws."""

from __future__ import annotations

import io
import struct
from pathlib import Path as FilePath

import numpy as np
import pytest

from coypu_drafting.model import (
    ComposedSheet,
    ComposedViewport,
    Fill,
    Image,
    Layer,
    Linetype,
    Path,
    Pen,
    Text,
    ViewportFrame,
)
from coypu_drafting.text import text_width
from coypu_io_drawings.fonts import load_font_metrics
from coypu_io_drawings.png import clip_polygon, dashed, pixel_size, write_png
from coypu_kernel.cancel import Cancelled, CancelToken
from coypu_kernel.messages import MessageError

PIL_IMAGE = pytest.importorskip("PIL.Image")
PAPER = (100.0, 60.0)
BLACK = Pen("black", 1.0, "#000000")
THIN = Pen("thin", 0.13, "#000000")
DASHES = Pen("dashes", 1.0, "#ff0000", linetype=Linetype("dashes", (4.0, -4.0)))
LAYERS = tuple(Layer(name, pen) for name, pen in (("black", BLACK), ("thin", THIN), ("dashes", DASHES)))


def line(*points, layer="black", closed=False, fill=None) -> Path:
    return Path(points=np.array(points, dtype=np.float64), closed=closed, layer=layer, fill=fill)


def composed(*items, viewports=()) -> ComposedSheet:
    return ComposedSheet(
        sheet_id="s",
        paper=PAPER,
        layers=LAYERS,
        pens=(BLACK, THIN, DASHES),
        linetypes=(),
        paper_items=tuple(items),
        viewports=tuple(viewports),
        unplaced=(),
        issues=(),
        digest="",
    )


def drawn(tmp_path: FilePath, sheet: ComposedSheet, dpi: int = 300) -> np.ndarray:
    target = tmp_path / "sheet.png"
    write_png([sheet], target, metrics=load_font_metrics(), dpi=dpi)
    with PIL_IMAGE.open(target) as image:
        return np.asarray(image.convert("RGB"))


def at(picture: np.ndarray, x_mm: float, y_mm: float) -> tuple[int, ...]:
    """The colour at a paper point in millimetres from the bottom left corner."""
    height, width = picture.shape[:2]
    column = min(int(x_mm / PAPER[0] * width), width - 1)
    row = min(int((PAPER[1] - y_mm) / PAPER[1] * height), height - 1)
    return tuple(int(value) for value in picture[row, column])


def extent(picture: np.ndarray) -> tuple[float, float, float, float]:
    """The box of everything drawn: left, bottom, right, top in paper millimetres."""
    rows, columns = np.nonzero(picture.min(axis=2) < 128)
    height, width = picture.shape[:2]
    return (
        columns.min() / width * PAPER[0],
        PAPER[1] - (rows.max() + 1) / height * PAPER[1],
        (columns.max() + 1) / width * PAPER[0],
        PAPER[1] - rows.min() / height * PAPER[1],
    )


@pytest.mark.parametrize("dpi", [150, 300, 600])
def test_the_picture_has_the_papers_size_and_says_its_resolution(tmp_path, dpi):
    picture = drawn(tmp_path, composed(line((10, 10), (90, 10))), dpi)
    assert picture.shape[:2] == (round(60 * dpi / 25.4), round(100 * dpi / 25.4))
    data = (tmp_path / "sheet.png").read_bytes()
    where = data.index(b"pHYs") + 4
    assert struct.unpack(">IIB", data[where : where + 9]) == (round(dpi / 0.0254), round(dpi / 0.0254), 1)
    assert pixel_size((841.0, 594.0), 600) == (19866, 14031)
    assert extent(picture) == pytest.approx((10.0, 9.5, 90.0, 10.5), abs=25.4 / dpi)


def test_another_resolution_is_refused(tmp_path):
    with pytest.raises(MessageError) as caught:
        write_png([composed()], tmp_path / "x.png", metrics=load_font_metrics(), dpi=72)
    assert caught.value.key == "drawing.png_dpi"
    assert not list(tmp_path.iterdir())


def test_a_line_across_a_band_edge_has_no_gap_and_a_thin_one_is_grey(tmp_path):
    picture = drawn(tmp_path, composed(line((50, 5), (50, 55)), line((70, 5), (70, 55), layer="thin")))
    column = picture[:, picture.shape[1] // 2, 0]
    inside = column[int(6 / 60 * len(column)) : int(54 / 60 * len(column))]
    assert inside.max() == 0
    thin = picture[len(picture) // 2, int(0.69 * picture.shape[1]) : int(0.71 * picture.shape[1]), 0]
    assert thin.min() < 128
    ink = float(np.sum(255 - thin.astype(int))) / 255.0 * 25.4 / 300
    assert ink == pytest.approx(0.13, abs=0.03)


def test_a_fill_and_its_colour(tmp_path):
    square = line((20, 20), (40, 20), (40, 40), (20, 40), closed=True, fill=Fill("solid", "#3366cc"))
    picture = drawn(tmp_path, composed(square))
    assert at(picture, 30, 30) == (0x33, 0x66, 0xCC)
    assert at(picture, 45, 30) == (255, 255, 255)
    assert at(picture, 20, 30) == (0, 0, 0)


def test_the_dashes_are_the_patterns_lengths(tmp_path):
    pieces = dashed(np.array([(0.0, 0.0), (6.0, 0.0), (6.0, 14.0)]), (4.0, 4.0))
    lengths = [float(np.sum(np.hypot(*np.diff(piece, axis=0).T))) for piece in pieces]
    assert lengths == pytest.approx([4.0, 4.0, 4.0])
    picture = drawn(tmp_path, composed(line((10, 30), (90, 30), layer="dashes")))
    assert at(picture, 12, 30) == (255, 0, 0) and at(picture, 16, 30) == (255, 255, 255)
    assert at(picture, 20, 30) == (255, 0, 0)


@pytest.mark.parametrize("rotation", [0.0, np.pi / 2.0, np.radians(30.0)])
def test_a_text_stands_where_the_metrics_place_it(tmp_path, rotation):
    """The capital H is as high as the cap height, and "HHHH" as long as its advances less its bearings."""
    metrics = load_font_metrics()
    text = Text(
        text="HHHH",
        anchor=(50.0, 20.0),
        height_mm=7.0,
        rotation_rad=rotation,
        justify="bl",
        role="title",
        face="bold",
        layer="black",
    )
    left, bottom, right, top = extent(drawn(tmp_path, composed(text)))
    length = text_width(metrics, "HHHH", 7.0, "bold")
    if rotation == 0.0:
        assert (bottom, top) == pytest.approx((20.0, 27.0), abs=0.15)
        assert 50.0 < left < 51.5 and right - left == pytest.approx(length - 2.0 * (left - 50.0), abs=0.3)
    elif rotation == np.pi / 2.0:
        assert (left, right) == pytest.approx((43.0, 50.0), abs=0.15)
        assert 20.0 < bottom < 21.5 and top - bottom == pytest.approx(length, abs=2.5)
    else:
        assert top == pytest.approx(20.0 + length * 0.5 + 7.0 * np.cos(rotation), abs=0.8)
        assert left == pytest.approx(50.0 - 7.0 * 0.5, abs=1.2)


def _plan(*items, rotation: float = 0.0) -> ComposedViewport:
    frame = ViewportFrame(
        viewport_id="v1",
        kind="plan",
        rect=(20.0, 10.0, 40.0, 30.0),
        scale_n=1000,
        rotation_rad=rotation,
        model_origin=(0.0, 0.0),
        space="crs",
        vertical_n=None,
    )
    return ComposedViewport(frame=frame, model_items=tuple(items), model_bounds=None)


def test_a_viewport_clips_its_lines_fills_and_pictures(tmp_path):
    data = io.BytesIO()
    PIL_IMAGE.new("RGB", (8, 8), "#00ff00").save(data, "PNG")
    wide = line(
        (-500, -500), (500, -500), (500, 500), (-500, 500), closed=True, fill=Fill("solid", "#ffcc00")
    )
    items = (
        wide,
        Image(frame=(0.0, 0.0, 500.0, 500.0), png=data.getvalue(), layer="thin"),
        line((-500, 0), (500, 0)),
    )
    picture = drawn(tmp_path, composed(viewports=[_plan(*items)]))
    assert at(picture, 30, 15) == (255, 204, 0)  # the fill left of and below the picture
    assert at(picture, 50, 35) == (0, 255, 0)
    assert at(picture, 21, 25) == (0, 0, 0) and at(picture, 59, 25) == (0, 0, 0)
    for outside in ((18, 25), (62, 25), (40, 8), (40, 42)):
        assert at(picture, *outside) == (255, 255, 255)


def test_a_picture_is_the_right_way_up_and_turns_with_its_viewport(tmp_path):
    data = io.BytesIO()
    image = PIL_IMAGE.new("RGB", (2, 2), "#ffffff")
    image.putpixel((0, 0), (255, 0, 0))  # top left
    image.putpixel((1, 1), (0, 0, 255))  # bottom right
    image.save(data, "PNG")
    item = Image(frame=(30.0, 20.0, 50.0, 40.0), png=data.getvalue(), layer="thin")
    picture = drawn(tmp_path, composed(item))
    assert at(picture, 32, 38) == (255, 0, 0) and at(picture, 48, 22) == (0, 0, 255)


def test_a_polygon_is_cut_to_its_frame():
    ring = np.array([(-5.0, 5.0), (15.0, 5.0), (15.0, 15.0), (-5.0, 15.0)])
    cut = clip_polygon(ring, (0.0, 0.0, 10.0, 10.0))
    assert cut.min(axis=0) == pytest.approx((0.0, 5.0)) and cut.max(axis=0) == pytest.approx((10.0, 10.0))
    assert len(clip_polygon(ring, (100.0, 100.0, 5.0, 5.0))) == 0


def test_equal_sheets_give_equal_bytes_and_a_set_a_file_each(tmp_path):
    metrics = load_font_metrics()
    sheets = [composed(line((10, 10), (90, 50))), composed(line((10, 50), (90, 10)))]
    report = write_png(sheets, tmp_path / "set.png", metrics=metrics, dpi=150)
    assert [path.name for path in report.files] == ["set-1.png", "set-2.png"]
    first = [path.read_bytes() for path in report.files]
    write_png(sheets, tmp_path / "set.png", metrics=metrics, dpi=150)
    assert [path.read_bytes() for path in report.files] == first


def test_a_cancel_leaves_no_file(tmp_path):
    token = CancelToken()
    token.cancel()
    with pytest.raises(Cancelled):
        write_png([composed()], tmp_path / "x.png", metrics=load_font_metrics(), cancel=token)
    assert not list(tmp_path.iterdir())


def test_the_band_is_the_only_picture_in_memory():
    """An A0 sheet at 600 dpi has a band of 28087 × 256 pixels, drawn twice as fine: under 100 MB."""
    width, _height = pixel_size((1189.0, 841.0), 600)
    assert width * 2 * 256 * 2 * 3 < 100e6
