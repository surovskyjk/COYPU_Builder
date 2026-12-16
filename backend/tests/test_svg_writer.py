"""The SVG writer (T-219 B; ADR 0023 §9): each file parses, its paper size, its clips and layer groups, its
coordinates flipped against the composer, its texts, its images and hatches, its file names, its bytes and its
cancel. The sheets are the fixtures of `drawing_fixtures`."""

from __future__ import annotations

import base64
import hashlib
import re
import time as clock
from datetime import datetime
from pathlib import Path

import numpy as np
import pytest
from defusedxml import ElementTree

import drawing_fixtures as fx
from coypu_drafting import model
from coypu_drafting.text import em_mm, text_origin
from coypu_drafting.transform import ViewTransform
from coypu_io_drawings.fonts import load_font_metrics
from coypu_io_drawings.svg import sheet_paths, write_svg
from coypu_kernel.cancel import Cancelled, CancelToken
from timing_budget import assert_median_within_budget

NS = "{http://www.w3.org/2000/svg}"
COORDINATE_TOLERANCE_MM = 0.0001
METRICS = load_font_metrics()
WRITE_TIME = datetime(2026, 12, 15, 9, 30, 0)
NUMBER = re.compile(r"[-+]?\d+(?:\.\d+)?")


@pytest.fixture(scope="module")
def sheets() -> tuple[model.ComposedSheet, ...]:
    return fx.sheets()


@pytest.fixture(scope="module")
def written(tmp_path_factory: pytest.TempPathFactory, sheets):
    folder = tmp_path_factory.mktemp("svg-fixture")
    report = write_svg(sheets, folder / "set.svg", metrics=METRICS)
    roots = [ElementTree.fromstring(path.read_bytes()) for path in report.files]
    return report, roots


def _points(d: str) -> list[tuple[float, float]]:
    numbers = [float(value) for value in NUMBER.findall(d)]
    return list(zip(numbers[0::2], numbers[1::2], strict=False))


def _elements(root, tag: str):
    return list(root.iter(NS + tag))


def _composed_paths(sheet: model.ComposedSheet) -> list[np.ndarray]:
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


def test_each_file_parses_and_is_one_sheet(written, sheets) -> None:
    report, roots = written
    assert len(report.files) == len(sheets)
    assert report.sheets == len(sheets)
    for root in roots:
        assert root.tag == NS + "svg"


def test_width_and_height_are_the_paper_in_millimetres(written, sheets) -> None:
    _, roots = written
    for root, sheet in zip(roots, sheets, strict=True):
        width, height = sheet.paper
        assert float(root.get("width").removesuffix("mm")) == pytest.approx(width, abs=0.01)
        assert float(root.get("height").removesuffix("mm")) == pytest.approx(height, abs=0.01)
        view = [float(value) for value in root.get("viewBox").split()]
        assert view == pytest.approx([0.0, 0.0, width, height], abs=0.01)


def test_one_clip_per_viewport_with_items_and_one_group_per_layer_used(written, sheets) -> None:
    _, roots = written
    for root, sheet in zip(roots, sheets, strict=True):
        clips = [clip for clip in _elements(root, "clipPath") if clip.get("id", "").startswith("vp-")]
        viewports = [vp for vp in sheet.viewports if vp.model_items]
        assert len(clips) == len(viewports)
        groups = [group for group in _elements(root, "g") if group.get("id", "").startswith("layer-")]
        used = {item.layer for item in sheet.paper_items if hasattr(item, "layer")}
        used |= {item.layer for vp in sheet.viewports for item in vp.model_items}
        assert [group.get("data-layer") for group in groups] == [
            layer.name for layer in sheet.layers if layer.name in used
        ]


def test_the_coordinates_flipped_equal_the_composer_s_paper_points(written, sheets) -> None:
    _, roots = written
    generator = np.random.default_rng(20261215)
    for root, sheet in zip(roots, sheets, strict=True):
        height = sheet.paper[1]
        found = [_points(path.get("d")) for path in _elements(root, "path") if path.get("d")]
        expected = _composed_paths(sheet)
        chosen = generator.permutation(len(expected))[:50]
        for index in chosen:
            points = expected[index]
            wanted = [(float(x), float(height - y)) for x, y in points]
            assert any(
                len(candidate) == len(wanted)
                and max(
                    max(abs(a - b) for a, b in zip(p, q, strict=True))
                    for p, q in zip(candidate, wanted, strict=True)
                )
                <= COORDINATE_TOLERANCE_MM
                for candidate in found
            )


def test_the_text_count_equals_the_composed_texts_and_each_is_placed_by_the_composer(written, sheets) -> None:
    _, roots = written
    for root, sheet in zip(roots, sheets, strict=True):
        texts = [item for item in sheet.paper_items if isinstance(item, model.Text)]
        elements = _elements(root, "text")
        assert len(elements) == len(texts)
        height = sheet.paper[1]
        for element, item in zip(elements, texts, strict=True):
            origin = text_origin(item, METRICS)
            assert float(element.get("x")) == pytest.approx(origin[0], abs=COORDINATE_TOLERANCE_MM)
            assert float(element.get("y")) == pytest.approx(height - origin[1], abs=COORDINATE_TOLERANCE_MM)
            assert float(element.get("font-size")) == pytest.approx(
                em_mm(METRICS.faces[item.face], item.height_mm), abs=COORDINATE_TOLERANCE_MM
            )
            assert element.get("font-weight") == ("700" if item.face == "bold" else "400")
            assert element.text == item.text


def test_a_text_keeps_its_czech_content_and_disables_kerning(written) -> None:
    _, roots = written
    element = _elements(roots[0], "text")[0]
    assert element.text.startswith("bl Příliš")
    assert element.get("style") == "font-kerning:none"
    assert element.get("{http://www.w3.org/XML/1998/namespace}space") == "preserve"
    assert element.get("font-family") == "Noto Sans, sans-serif"


def test_a_dashed_status_item_carries_its_dash_array_in_millimetres(written, sheets) -> None:
    _, roots = written
    dashed = [element for element in _elements(roots[0], "path") if element.get("stroke-dasharray")]
    assert len(dashed) == 1
    assert dashed[0].get("stroke-dasharray") == "4.0000 1.5000"
    assert dashed[0].get("stroke") == "#c00000"
    assert dashed[0].get("stroke-width") == "0.2500"


def test_a_hatch_is_a_clip_of_its_polygon_holding_its_lines(written, sheets) -> None:
    _, roots = written
    root = roots[0]
    clip_ids = {clip.get("id") for clip in _elements(root, "clipPath")}
    hatch_groups = [
        group for group in _elements(root, "g") if group.get("clip-path", "").startswith("url(#hatch")
    ]
    assert hatch_groups
    referenced = {group.get("clip-path")[len("url(#") : -1] for group in hatch_groups}
    assert referenced <= clip_ids
    assert all(len(list(group)) > 0 for group in hatch_groups)


def test_the_base_map_is_an_embedded_png_placed_by_its_frame(written, sheets) -> None:
    _, roots = written
    images = _elements(roots[0], "image")
    assert len(images) == 1
    href = images[0].get("href")
    assert href.startswith("data:image/png;base64,")
    assert base64.b64decode(href.split(",", 1)[1]) == fx.png_bytes(16, 12)


def test_several_sheets_write_numbered_files_beside_the_target(tmp_path: Path, sheets) -> None:
    report = write_svg(sheets, tmp_path / "set.svg", metrics=METRICS)
    assert [path.name for path in report.files] == ["set-1.svg", "set-2.svg", "set-3.svg"]
    assert not (tmp_path / "set.svg").exists()


def test_one_sheet_writes_the_target_itself(tmp_path: Path, sheets) -> None:
    report = write_svg(sheets[:1], tmp_path / "plan.svg", metrics=METRICS)
    assert report.files == (tmp_path / "plan.svg",)


def test_a_sheet_file_name_holds_no_character_a_file_name_may_not(tmp_path: Path) -> None:
    names = sheet_paths(tmp_path / "set?a.svg", 2)
    assert [path.name for path in names] == ["set_a-1.svg", "set_a-2.svg"]


def test_equal_input_gives_equal_bytes(tmp_path: Path, sheets) -> None:
    digests = []
    for name in ("one", "two"):
        folder = tmp_path / name
        folder.mkdir()
        report = write_svg(sheets, folder / "set.svg", metrics=METRICS)
        digests.append([hashlib.sha256(path.read_bytes()).hexdigest() for path in report.files])
    assert digests[0] == digests[1]


def test_the_file_is_utf8_with_lf_line_endings(written) -> None:
    report, _ = written
    for path in report.files:
        data = path.read_bytes()
        assert b"\r" not in data
        assert data.startswith(b'<?xml version="1.0" encoding="UTF-8"?>\n')
        data.decode("utf-8")


def test_a_cancelled_write_leaves_no_file(tmp_path: Path, sheets) -> None:
    token = CancelToken()
    token.cancel()
    with pytest.raises(Cancelled):
        write_svg(sheets, tmp_path / "set.svg", metrics=METRICS, cancel=token)
    assert list(tmp_path.iterdir()) == []


def test_a_text_content_is_escaped(tmp_path: Path) -> None:
    text = model.Text(
        text="a < b & c",
        anchor=(10.0, 10.0),
        height_mm=2.5,
        rotation_rad=0.0,
        justify="bl",
        role="field",
        face="regular",
        layer="annotation",
    )
    sheet = fx._composed("sheet-escape", [], [text])
    report = write_svg([sheet], tmp_path / "e.svg", metrics=METRICS)
    root = ElementTree.fromstring(report.files[0].read_bytes())
    assert _elements(root, "text")[0].text == "a < b & c"


def test_the_budget_holds_for_twenty_sheets_of_a_hundred_thousand_vertices(tmp_path: Path) -> None:
    budget = fx.budget_sheets()
    samples: list[float] = []
    for index in range(3):
        folder = tmp_path / f"budget-{index}"
        folder.mkdir()
        started = clock.perf_counter()
        write_svg(budget, folder / "b.svg", metrics=METRICS)
        samples.append((clock.perf_counter() - started) * 1000.0)
    assert_median_within_budget(samples, 5_000.0, "SVG write of 20 sheets and 100 000 vertices")
