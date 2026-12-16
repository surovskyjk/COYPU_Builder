"""The three writers agree (T-219 B, contract 12): on the fixture sheets, the PDF, the SVG and the DXF's paper
space give the same paper coordinates for the sampled paths, within 0.001 mm. The DXF is read with ezdxf, and
its model items are mapped to paper by each VIEWPORT entity's own transformation."""

from __future__ import annotations

import dataclasses
import re
from datetime import datetime

import ezdxf
import numpy as np
import pytest
from defusedxml import ElementTree

import drawing_fixtures as fx
import pdf_probe
from coypu_drafting import model
from coypu_drafting.transform import ViewTransform
from coypu_io_drawings.dxf import write_dxf
from coypu_io_drawings.fonts import load_font_metrics
from coypu_io_drawings.pdf import write_pdf
from coypu_io_drawings.svg import write_svg

NS = "{http://www.w3.org/2000/svg}"
NUMBER = re.compile(r"[-+]?\d+(?:\.\d+)?")
TOLERANCE_MM = 0.001
DXF_TOLERANCE_MM = 1e-9
WRITE_TIME = datetime(2026, 12, 15, 9, 30, 0)
LAYOUT_NAMES = {"sheet-plan": "1 Plan", "sheet-detail": "2 Detail", "sheet-profile": "3 Profile"}
METRICS = load_font_metrics()
SAMPLE_SIZE = 50
PAPER_LAYER = "coypu.viewports"


@dataclasses.dataclass(frozen=True)
class Sample:
    """A path the sheet shows: its paper points; for a model path, its points in the DXF's model space
    (the model points plus the region's offset) and its viewport."""

    paper: np.ndarray
    dxf_model: np.ndarray | None
    viewport: str | None


@pytest.fixture(scope="module")
def sheets() -> tuple[model.ComposedSheet, ...]:
    return fx.sheets()


@pytest.fixture(scope="module")
def outputs(tmp_path_factory: pytest.TempPathFactory, sheets):
    folder = tmp_path_factory.mktemp("agree")
    regions = fx.regions(sheets)
    pdf_path = folder / "set.pdf"
    write_pdf(sheets, pdf_path, metrics=METRICS, time=WRITE_TIME, compress=False)
    svg = write_svg(sheets, folder / "set.svg", metrics=METRICS)
    dxf_path = folder / "set.dxf"
    write_dxf(sheets, regions, dxf_path, time=WRITE_TIME, layout_names=LAYOUT_NAMES)
    return {
        "pdf": pdf_probe.read_pdf(pdf_path.read_bytes()),
        "svg": [ElementTree.fromstring(path.read_bytes()) for path in svg.files],
        "dxf": ezdxf.readfile(str(dxf_path)),
        "regions": regions,
    }


def _samples(sheet: model.ComposedSheet, regions) -> list[Sample]:
    offsets = {(region.sheet_id, region.viewport_id): region.offset for region in regions}
    found: list[Sample] = []
    for viewport in sheet.viewports:
        frame = viewport.frame
        transform = ViewTransform(frame, frame.scale_n, frame.rotation_rad, frame.model_origin)
        offset = np.asarray(offsets.get((sheet.sheet_id, frame.viewport_id), (0.0, 0.0)))
        for item in viewport.model_items:
            if isinstance(item, model.Path):
                model_points = np.asarray(item.points, dtype=np.float64) + offset
                found.append(Sample(transform.to_paper(item.points), model_points, frame.viewport_id))
    for item in sheet.paper_items:
        if isinstance(item, model.Path):
            found.append(Sample(np.asarray(item.points, dtype=np.float64), None, None))
    return found


def _chosen(sheet: model.ComposedSheet, regions) -> list[Sample]:
    samples = _samples(sheet, regions)
    generator = np.random.default_rng(20261215)
    return [samples[index] for index in generator.permutation(len(samples))[:SAMPLE_SIZE]]


def _close(points: np.ndarray, expected: np.ndarray, tolerance: float) -> bool:
    return points.shape == expected.shape and float(np.max(np.abs(points - expected))) <= tolerance


def _pdf_paths(page: pdf_probe.PdfPage) -> list[np.ndarray]:
    return [np.array(paint.subpaths[0], dtype=np.float64) for paint in page.drawing().paths]


def _svg_paths(root, height: float) -> list[np.ndarray]:
    found: list[np.ndarray] = []
    for element in root.iter(NS + "path"):
        d = element.get("d")
        if d:
            numbers = [float(value) for value in NUMBER.findall(d)]
            points = np.array(list(zip(numbers[0::2], numbers[1::2], strict=True)), dtype=np.float64)
            points[:, 1] = height - points[:, 1]
            found.append(points)
    return found


def _dxf_points(entities) -> list[np.ndarray]:
    return [
        np.array([(x, y) for x, y, *_ in entity.get_points(format="xyb")], dtype=np.float64)
        for entity in entities
        if entity.dxftype() == "LWPOLYLINE"
    ]


def _dxf_viewport(doc, sheet: model.ComposedSheet, viewport_id: str):
    """The VIEWPORT entity of a viewport: the sheet's viewports with model items, in order, on the layer."""
    layout = doc.layouts.get(LAYOUT_NAMES[sheet.sheet_id])
    drawn = [entity for entity in layout.query("VIEWPORT") if entity.dxf.layer == PAPER_LAYER]
    order = [viewport.frame.viewport_id for viewport in sheet.viewports if viewport.model_items]
    return drawn[order.index(viewport_id)]


def _dxf_model_to_paper(doc, sheet: model.ComposedSheet, viewport_id: str, points: np.ndarray) -> np.ndarray:
    viewport = _dxf_viewport(doc, sheet, viewport_id)
    mapped = viewport.get_transformation_matrix().transform_vertices(
        [(float(x), float(y), 0.0) for x, y in points]
    )
    return np.array([(vertex.x, vertex.y) for vertex in mapped], dtype=np.float64)


def test_the_pdf_the_svg_and_the_dxf_give_the_same_paper_points(outputs, sheets) -> None:
    regions = outputs["regions"]
    doc = outputs["dxf"]
    checked = 0
    for index, sheet in enumerate(sheets):
        pdf_paths = _pdf_paths(outputs["pdf"].pages[index])
        svg_paths = _svg_paths(outputs["svg"][index], sheet.paper[1])
        layout = doc.layouts.get(LAYOUT_NAMES[sheet.sheet_id])
        paper_dxf = _dxf_points(layout.query("LWPOLYLINE"))
        model_dxf = _dxf_points(doc.modelspace())
        for sample in _chosen(sheet, regions):
            assert any(_close(path, sample.paper, TOLERANCE_MM) for path in pdf_paths)
            assert any(_close(path, sample.paper, TOLERANCE_MM) for path in svg_paths)
            if sample.dxf_model is None:
                assert any(_close(path, sample.paper, DXF_TOLERANCE_MM) for path in paper_dxf)
            else:
                assert any(_close(path, sample.dxf_model, DXF_TOLERANCE_MM) for path in model_dxf)
                mapped = _dxf_model_to_paper(doc, sheet, sample.viewport, sample.dxf_model)
                assert _close(mapped, sample.paper, TOLERANCE_MM)
            checked += 1
    assert checked == sum(len(_samples(sheet, regions)) for sheet in sheets)


def test_a_point_moved_by_a_hundredth_of_a_millimetre_is_outside_the_agreement(outputs, sheets) -> None:
    sample = _chosen(sheets[0], outputs["regions"])[0]
    pdf_paths = _pdf_paths(outputs["pdf"].pages[0])
    assert any(_close(path, sample.paper, TOLERANCE_MM) for path in pdf_paths)
    assert not any(_close(path, sample.paper + np.array([0.01, 0.0]), TOLERANCE_MM) for path in pdf_paths)
