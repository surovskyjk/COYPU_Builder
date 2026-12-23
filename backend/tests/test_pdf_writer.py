"""The PDF writer (T-219 B; ADR 0023 §9 and §10): the structure, the geometry and the text against the
composer, the fonts, the bytes, the cancel, the budget and the refusal without reportlab. The sheets are the
fixtures of `drawing_fixtures`, read back by `pdf_probe`."""

from __future__ import annotations

import hashlib
import sys
import threading
import time as clock
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import pytest

import drawing_fixtures as fx
import pdf_probe
from coypu_drafting import model
from coypu_drafting.text import em_mm, text_origin, text_width
from coypu_drafting.transform import ViewTransform
from coypu_io_drawings import pdf as pdf_writer
from coypu_io_drawings.dxf import write_dxf
from coypu_io_drawings.fonts import load_font_metrics
from coypu_io_drawings.report import DrawingWriterUnavailable
from coypu_io_drawings.svg import write_svg
from coypu_kernel.cancel import Cancelled, CancelToken
from coypu_kernel.messages import MessageError
from timing_budget import assert_median_within_budget, assert_within_budget, measuring

WRITE_TIME = datetime(2026, 12, 15, 9, 30, 0)
PT_PER_MM = 72.0 / 25.4
TOLERANCE_MM = 0.001
WIDTH_TOLERANCE_MM = 0.01
PAPER_TOLERANCE_MM = 0.01
PEN_TOLERANCE = 1e-6
METRICS = load_font_metrics()
CZECH_LETTERS = set(fx.CZECH + fx.CZECH_UPPER) - {" "}


@pytest.fixture(scope="module")
def sheets() -> tuple[model.ComposedSheet, ...]:
    return fx.sheets()


@pytest.fixture(scope="module")
def written(tmp_path_factory: pytest.TempPathFactory, sheets) -> tuple[Path, Any, pdf_probe.PdfDocument]:
    folder = tmp_path_factory.mktemp("pdf-fixture")
    path = folder / "set.pdf"
    report = pdf_writer.write_pdf(sheets, path, metrics=METRICS, time=WRITE_TIME, compress=False)
    return path, report, pdf_probe.read_pdf(path.read_bytes())


def _pages(written) -> tuple[pdf_probe.PdfPage, ...]:
    return written[2].pages


def _composed_paths(sheet: model.ComposedSheet) -> list[np.ndarray]:
    """The paper points of every path a sheet shows, by the composer's own transform."""
    found: list[np.ndarray] = []
    for viewport in sheet.viewports:
        frame = viewport.frame
        transform = ViewTransform(frame, frame.scale_n, frame.rotation_rad, frame.model_origin)
        for item in viewport.model_items:
            if isinstance(item, model.Path):
                found.append(transform.to_paper(item.points))
    for item in sheet.paper_items:
        if isinstance(item, model.Path):
            found.append(np.asarray(item.points, dtype=np.float64))
    return found


def _matches(painted: list[pdf_probe.PathPaint], expected: np.ndarray) -> bool:
    for paint in painted:
        points = np.array(paint.subpaths[0], dtype=np.float64)
        if points.shape == expected.shape and np.max(np.abs(points - expected)) <= TOLERANCE_MM:
            return True
    return False


def _viewport_rectangles(sheet: model.ComposedSheet) -> list[tuple[float, float, float, float]]:
    rectangles = []
    for viewport in sheet.viewports:
        if viewport.model_items:
            x, y, width, height = viewport.frame.rect
            rectangles.append((x, y, x + width, y + height))
    return rectangles


def test_one_page_per_sheet_and_each_media_box_is_the_paper(written, sheets) -> None:
    pages = _pages(written)
    assert len(pages) == len(sheets)
    for page, sheet in zip(pages, sheets, strict=True):
        width, height = sheet.paper
        x0, y0, x1, y1 = page.media_box_mm
        assert x1 - x0 == pytest.approx(width, abs=PAPER_TOLERANCE_MM)
        assert y1 - y0 == pytest.approx(height, abs=PAPER_TOLERANCE_MM)


def test_each_viewport_with_model_items_has_one_clip_at_its_frame(written, sheets) -> None:
    for page, sheet in zip(_pages(written), sheets, strict=True):
        clipped = [clip.rectangle for clip in page.drawing().clips if clip.rectangle is not None]
        expected = _viewport_rectangles(sheet)
        assert len(clipped) == len(expected)
        for found, want in zip(clipped, expected, strict=True):
            assert found == pytest.approx(want, abs=TOLERANCE_MM)


def test_a_clip_does_not_leak_past_its_viewport(written, sheets) -> None:
    for page, sheet in zip(_pages(written), sheets, strict=True):
        drawing = page.drawing()
        paper_paths = [paint for paint in drawing.paths if not any(c.rectangle for c in paint.clips)]
        library = pdf_writer.symbol_library()
        expected_paper = sum(1 for item in sheet.paper_items if isinstance(item, model.Path)) + sum(
            len(library[item.name].paths) + len(library[item.name].circles)
            for item in sheet.paper_items
            if isinstance(item, model.Symbol)
        )
        assert len(paper_paths) == expected_paper
        for paint in paper_paths:
            assert all(clip.rectangle is None for clip in paint.clips)


def test_each_text_is_one_text_operator_in_paper_order(written, sheets) -> None:
    for page, sheet in zip(_pages(written), sheets, strict=True):
        texts = [item for item in sheet.paper_items if isinstance(item, model.Text)]
        shown = page.drawing().texts
        assert len(shown) == len(texts)
        for show, item in zip(shown, texts, strict=True):
            assert len(show.codes) == len(item.text)


def test_text_origins_and_advance_widths_are_the_composer_s(written, sheets) -> None:
    checked = 0
    for page, sheet in zip(_pages(written), sheets, strict=True):
        texts = [item for item in sheet.paper_items if isinstance(item, model.Text)]
        for show, item in zip(page.drawing().texts, texts, strict=True):
            origin = text_origin(item, METRICS)
            assert show.origin[0] == pytest.approx(origin[0], abs=TOLERANCE_MM)
            assert show.origin[1] == pytest.approx(origin[1], abs=TOLERANCE_MM)
            width = text_width(METRICS, item.text, item.height_mm, item.face)
            assert show.width_mm == pytest.approx(width, abs=WIDTH_TOLERANCE_MM)
            checked += 1
    assert checked == 19


def test_the_font_size_is_the_em_size_not_the_cap_height(written, sheets) -> None:
    for page, sheet in zip(_pages(written), sheets, strict=True):
        texts = [item for item in sheet.paper_items if isinstance(item, model.Text)]
        for show, item in zip(page.drawing().texts, texts, strict=True):
            expected = em_mm(METRICS.faces[item.face], item.height_mm)
            assert show.size_mm == pytest.approx(expected, abs=1e-6)
            assert abs(show.size_mm - item.height_mm) > 0.5


def test_both_faces_are_embedded_subsets_with_every_czech_letter_in_to_unicode(written, sheets) -> None:
    faces = {"regular": "NotoSans-Regular", "bold": "NotoSans-Bold"}
    for page, sheet in zip(_pages(written), sheets, strict=True):
        fonts = {font.base_font.split("+")[-1]: font for font in page.fonts.values()}
        texts = [item for item in sheet.paper_items if isinstance(item, model.Text)]
        for face, name in faces.items():
            letters = {ord(char) for item in texts if item.face == face for char in item.text}
            if not letters:
                continue
            font = fonts[name]
            assert font.embedded
            assert font.subset_tag is not None
            assert letters <= font.unicode
    assert {ord(char) for char in CZECH_LETTERS} <= {
        code for font in _pages(written)[0].fonts.values() for code in font.unicode
    }


def test_the_widths_array_of_the_embedded_font_gives_each_text_width(written, sheets) -> None:
    page = _pages(written)[0]
    drawing = page.drawing()
    for show in drawing.texts:
        summed = sum(show.font.width(code) for code in show.codes) / 1000.0 * show.size_mm
        assert summed == pytest.approx(show.width_mm, abs=WIDTH_TOLERANCE_MM)


def test_path_numbers_equal_the_composer_s_paper_points(written, sheets) -> None:
    generator = np.random.default_rng(20261215)
    for page, sheet in zip(_pages(written), sheets, strict=True):
        painted = page.drawing().paths
        expected = _composed_paths(sheet)
        chosen = generator.permutation(len(expected))[:50]
        for index in chosen:
            assert _matches(list(painted), expected[index])


def test_fifty_sampled_paths_of_a_dense_sheet_are_exact(tmp_path: Path) -> None:
    generator = np.random.default_rng(7)
    items: list[model.Path] = []
    for index in range(60):
        start = np.array([fx.PLAN_E + 10.0 * index, fx.PLAN_N + 5.0 * (index % 7)])
        points = start + generator.uniform(0.0, 40.0, size=(5, 2))
        items.append(fx._polyline([tuple(point) for point in points], f"dense:{index}", "track"))
    viewport = fx._plan_viewport("dense", (40.0, 160.0, 400.0, 200.0), 1000, items)
    sheet = fx._composed("sheet-dense", [viewport], [])
    path = tmp_path / "dense.pdf"
    pdf_writer.write_pdf([sheet], path, metrics=METRICS, time=WRITE_TIME, compress=False)
    painted = pdf_probe.read_pdf(path.read_bytes()).pages[0].drawing().paths
    expected = _composed_paths(sheet)
    chosen = generator.permutation(len(expected))[:50]
    assert len(chosen) == 50
    for index in chosen:
        assert _matches(list(painted), expected[index])


def test_the_dash_arrays_are_the_line_types_and_the_widths_the_pens(written, sheets) -> None:
    drawing = _pages(written)[0].drawing()
    dashed_linetype = next(linetype for linetype in sheets[0].linetypes if linetype.name == "dashed-025")
    dashed = [paint for paint in drawing.paths if paint.dash_mm]
    assert len(dashed) == 1
    assert dashed[0].dash_mm == pytest.approx(
        [abs(dash) for dash in dashed_linetype.dashes], abs=PEN_TOLERANCE
    )
    assert dashed[0].width_mm == pytest.approx(0.25, abs=PEN_TOLERANCE)
    assert dashed[0].stroke_rgb == pytest.approx((0xC0 / 255.0, 0.0, 0.0), abs=1e-6)
    assert all(paint.dash_mm == () for paint in drawing.paths if paint is not dashed[0])


def test_a_hatch_is_clipped_to_its_polygon_and_drawn_in_paper_millimetres(written, sheets) -> None:
    drawing = _pages(written)[0].drawing()
    viewport = next(vp for vp in sheets[0].viewports if vp.model_items)
    transform = ViewTransform(
        viewport.frame, viewport.frame.scale_n, viewport.frame.rotation_rad, viewport.frame.model_origin
    )
    ground = next(
        item for item in viewport.model_items if isinstance(item, model.Path) and item.key == "ground:patch"
    )
    polygon = transform.to_paper(ground.points)
    clipped_by_polygon = [
        paint
        for paint in drawing.paths
        if any(
            clip.rectangle is None
            and len(clip.subpaths[0]) == len(polygon)
            and np.max(np.abs(np.array(clip.subpaths[0]) - polygon)) <= TOLERANCE_MM
            for clip in paint.clips
        )
    ]
    assert clipped_by_polygon
    hatch_paint = next(paint for paint in clipped_by_polygon if len(paint.subpaths) > 1)
    spacing_mm = fx.style().hatches["ground"].spacing_mm
    first, second = (np.array(segment) for segment in hatch_paint.subpaths[:2])
    direction = (first[1] - first[0]) / np.linalg.norm(first[1] - first[0])
    normal = np.array([-direction[1], direction[0]])
    gap = abs(float(np.dot((second[0] + second[1]) / 2.0 - (first[0] + first[1]) / 2.0, normal)))
    assert gap == pytest.approx(spacing_mm, abs=TOLERANCE_MM)


def test_the_base_map_is_drawn_in_its_frame_on_paper(written, sheets) -> None:
    drawing = _pages(written)[0].drawing()
    assert len(drawing.images) == 1
    viewport = next(vp for vp in sheets[0].viewports if vp.model_items)
    transform = ViewTransform(
        viewport.frame, viewport.frame.scale_n, viewport.frame.rotation_rad, viewport.frame.model_origin
    )
    image = next(item for item in viewport.model_items if isinstance(item, model.Image))
    x0, y0, x1, y1 = image.frame
    expected = transform.to_paper(np.array([(x0, y0), (x1, y0), (x0, y1)]))
    for got, want in zip(drawing.images[0].corners, expected.tolist(), strict=True):
        assert got[0] == pytest.approx(want[0], abs=TOLERANCE_MM)
        assert got[1] == pytest.approx(want[1], abs=TOLERANCE_MM)


def test_a_symbol_is_expanded_at_its_insertion_point_and_rotation(written) -> None:
    drawing = _pages(written)[0].drawing()
    km_post = fx._symbols_and_arrows()[1]
    library = pdf_writer.symbol_library()
    shape = library["km_post"]
    angle = km_post.rotation_rad
    rotation = np.array([[np.cos(angle), -np.sin(angle)], [np.sin(angle), np.cos(angle)]])
    expected = np.asarray(shape.paths[0].points) * km_post.scale @ rotation.T + np.asarray(km_post.at)
    assert _matches(list(drawing.paths), expected)


def test_the_metadata_names_the_creator_and_the_sheets(written, sheets) -> None:
    info = written[2].info
    assert info["Creator"] == "COYPU Builder"
    assert info["Title"]
    for sheet in sheets:
        assert sheet.sheet_id in info["Subject"]


def test_equal_input_and_time_give_equal_bytes(tmp_path: Path, sheets) -> None:
    digests = []
    for name in ("one", "two"):
        folder = tmp_path / name
        folder.mkdir()
        pdf_writer.write_pdf(sheets, folder / "set.pdf", metrics=METRICS, time=WRITE_TIME)
        digests.append(hashlib.sha256((folder / "set.pdf").read_bytes()).hexdigest())
    assert digests[0] == digests[1]


def test_compression_is_on_by_default_and_off_for_the_test_output(tmp_path: Path, sheets) -> None:
    plain = tmp_path / "plain.pdf"
    packed = tmp_path / "packed.pdf"
    pdf_writer.write_pdf(sheets, plain, metrics=METRICS, time=WRITE_TIME, compress=False)
    pdf_writer.write_pdf(sheets, packed, metrics=METRICS, time=WRITE_TIME)
    assert packed.stat().st_size < plain.stat().st_size


def test_without_reportlab_the_pdf_is_refused_and_the_other_writers_still_work(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, sheets
) -> None:
    monkeypatch.setitem(sys.modules, "reportlab", None)
    monkeypatch.setitem(sys.modules, "reportlab.pdfgen", None)
    with pytest.raises(DrawingWriterUnavailable) as raised:
        pdf_writer.write_pdf(sheets, tmp_path / "set.pdf", metrics=METRICS, time=WRITE_TIME)
    assert raised.value.key == "drawing.pdf_unavailable"
    assert list(tmp_path.iterdir()) == []
    svg = write_svg(sheets, tmp_path / "set.svg", metrics=METRICS)
    assert svg.sheets == len(sheets)
    regions = fx.regions(sheets)
    dxf = write_dxf(sheets, regions, tmp_path / "set.dxf", time=WRITE_TIME)
    assert dxf.sheets == len(sheets)


def test_a_write_that_cannot_create_its_file_is_a_keyed_refusal(tmp_path: Path, sheets) -> None:
    with pytest.raises(MessageError) as raised:
        pdf_writer.write_pdf(sheets, tmp_path / "missing" / "set.pdf", metrics=METRICS, time=WRITE_TIME)
    assert raised.value.key == "drawing.cannot_write"
    assert list(tmp_path.iterdir()) == []


def test_a_cancelled_write_leaves_no_file_and_returns_within_half_a_second(tmp_path: Path) -> None:
    """Ten writes, each cancelled 20 ms later into it than the one before."""
    budget = fx.budget_sheets()
    waits_ms: list[float] = []
    with measuring():
        for number in range(1, 11):
            token = CancelToken()
            cancelled_at: list[float] = []

            def cancel(token: CancelToken = token, cancelled_at: list[float] = cancelled_at) -> None:
                cancelled_at.append(clock.perf_counter())
                token.cancel()

            timer = threading.Timer(0.02 * number, cancel)
            timer.start()
            with pytest.raises(Cancelled):
                pdf_writer.write_pdf(
                    budget, tmp_path / "cancelled.pdf", metrics=METRICS, time=WRITE_TIME, cancel=token
                )
            waits_ms.append((clock.perf_counter() - cancelled_at[0]) * 1000.0)
            assert list(tmp_path.iterdir()) == []
    assert_within_budget(waits_ms, 500.0, "a cancelled PDF write's return")


def test_the_budget_holds_for_twenty_sheets_of_a_hundred_thousand_vertices(tmp_path: Path) -> None:
    budget = fx.budget_sheets()
    samples: list[float] = []
    for index in range(3):
        folder = tmp_path / f"budget-{index}"
        folder.mkdir()
        started = clock.perf_counter()
        pdf_writer.write_pdf(budget, folder / "b.pdf", metrics=METRICS, time=WRITE_TIME)
        samples.append((clock.perf_counter() - started) * 1000.0)
    assert_median_within_budget(samples, 10_000.0, "PDF write of 20 sheets and 100 000 vertices")


def test_the_refusal_names_the_pdf_extra_and_its_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "reportlab.pdfgen", None)
    with pytest.raises(DrawingWriterUnavailable) as raised:
        pdf_writer._reportlab_canvas()
    assert raised.value.key == "drawing.pdf_unavailable"
    assert "uv sync --extra pdf" in raised.value.message
