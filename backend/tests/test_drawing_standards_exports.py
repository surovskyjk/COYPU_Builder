"""The exports of sheets to drawing standards (T-258): a notes viewport's lines are text in PDF, DXF and SVG
(criterion 1); a section's hatches are DXF USER patterns of several families (criterion 3); the PDF holds one
optional content group per drawn layer, named by its legend label, a `plot: false` layer hidden in print, and
its title is the sheet's code and title (criterion 7); an imported style's symbol is the same shape in the
preview and in the three exports (criterion 7); and the base map is drawn first, under the design, in the
composition and in the PDF and SVG (criterion 8)."""

from __future__ import annotations

import dataclasses
import io
import re
from datetime import datetime

import ezdxf
import numpy as np
import pytest
from defusedxml import ElementTree
from PIL import Image as PilImage

import pdf_probe
from coypu_drafting.compose import compose_sheet
from coypu_drafting.model import ComposedSheet, Image, Path, Symbol, Text
from coypu_drafting.regions import layout_regions
from coypu_io_drawings.catalogue import builtin_definitions, read_catalogue
from coypu_io_drawings.dxf import write_dxf
from coypu_io_drawings.pdf import write_pdf
from coypu_io_drawings.svg import write_svg
from coypu_server.drawing_views import _symbol, _Wire
from drafting_support import StubView, metrics, sheet, titled
from test_drafting_plan import PlanView, plan_viewport, straight, track
from test_drafting_schematic import SchematicView, _branching, schematic_viewport
from test_drafting_standards import NOTES, _double_sections, _notes_sheet

WRITE_TIME = datetime(2026, 12, 15, 9, 30, 0)
TOLERANCE_MM = 0.001
NS = "{http://www.w3.org/2000/svg}"
NUMBER = re.compile(r"[-+]?\d+(?:\.\d+)?")
SQUARE = ((-1.7, -1.7), (1.7, -1.7), (1.7, 1.7), (-1.7, 1.7))
"""The imported style's turnout: a square, unlike the built-in triangle."""


def _regions(composed: ComposedSheet):
    return layout_regions([composed], (-1.0e6, -1.0e6, 1.0e6, 1.0e6))


def _note_lines(composed: ComposedSheet) -> list[str]:
    return [item.text for item in composed.paper_items if isinstance(item, Text) and item.layer == "notes"]


# --- criterion 1: notes as text in the three writers --------------------------------------------------------


@pytest.fixture(scope="module")
def notes_sheet() -> ComposedSheet:
    return _notes_sheet(NOTES)


def test_a_notes_viewport_is_text_in_pdf_dxf_and_svg(notes_sheet, tmp_path):
    pytest.importorskip("reportlab")
    lines = _note_lines(notes_sheet)
    assert len(lines) > 6
    texts = [item for item in notes_sheet.paper_items if isinstance(item, Text)]
    write_pdf([notes_sheet], tmp_path / "n.pdf", metrics=metrics(), time=WRITE_TIME, compress=False)
    shown = pdf_probe.read_pdf((tmp_path / "n.pdf").read_bytes()).pages[0].drawing().texts
    assert len(shown) == len(texts)
    for show, item in zip(shown, texts, strict=True):
        assert len(show.codes) == len(item.text)
    write_dxf(
        [notes_sheet],
        _regions(notes_sheet),
        tmp_path / "n.dxf",
        time=WRITE_TIME,
        layout_names={notes_sheet.sheet_id: "Notes"},
    )
    layout = ezdxf.readfile(tmp_path / "n.dxf").layouts.get("Notes")
    dxf_texts = [entity.dxf.text for entity in layout.query("TEXT")]
    for line in lines:
        assert line in dxf_texts
    report = write_svg([notes_sheet], tmp_path / "n.svg", metrics=metrics())
    root = ElementTree.fromstring(report.files[0].read_bytes())
    svg_texts = [element.text for element in root.iter(NS + "text")]
    for line in lines:
        assert line in svg_texts


# --- criterion 3: USER patterns of several families ---------------------------------------------------------


def test_a_sections_hatches_are_user_patterns_with_a_line_per_family(tmp_path):
    composed = _double_sections()
    write_dxf(
        [composed],
        _regions(composed),
        tmp_path / "x.dxf",
        time=WRITE_TIME,
        layout_names={composed.sheet_id: "X"},
    )
    doc = ezdxf.readfile(tmp_path / "x.dxf")
    hatches = [entity for entity in doc.modelspace() if entity.dxftype() == "HATCH"]
    assert hatches
    families = {
        item.fill.hatch.name: item.fill.hatch.families
        for item in composed.viewports[0].model_items
        if isinstance(item, Path) and item.fill is not None and item.fill.hatch is not None
    }
    counts = sorted({len(entity.pattern.lines) for entity in hatches})
    assert all(entity.dxf.pattern_name == "USER" for entity in hatches)
    assert counts == sorted({len(found) for found in families.values()})
    assert max(counts) >= 2
    ballast = families["ballast"]
    scale = composed.viewports[0].frame.scale_n / 1000.0
    several = [entity for entity in hatches if len(entity.pattern.lines) == len(ballast)]
    assert several
    lines = several[0].pattern.lines
    relative = ballast[1].angle_deg - ballast[0].angle_deg
    assert lines[0].angle == pytest.approx(0.0, abs=1e-9)
    assert lines[1].angle == pytest.approx(relative, abs=1e-9)
    for line, family in zip(lines, ballast, strict=True):
        assert list(line.dash_length_items) == pytest.approx([value * scale for value in family.dashes])
        assert float(np.hypot(line.offset[0], line.offset[1])) == pytest.approx(
            float(np.hypot(family.shift_mm, family.spacing_mm)) * scale, abs=1e-9
        )


# --- criterion 7: PDF layers, the print flag and the title --------------------------------------------------


def _resolve(document: pdf_probe.PdfDocument, value):
    return pdf_probe._resolve(value, document.objects)


def _groups(document: pdf_probe.PdfDocument) -> tuple[dict, dict[str, dict]]:
    catalog = _resolve(document, document.trailer["Root"])
    properties = _resolve(document, catalog["OCProperties"])
    groups = {}
    for reference in _resolve(document, properties["OCGs"]):
        group = _resolve(document, reference)
        name = _resolve(document, group["Name"])
        groups[name.decode("latin-1") if isinstance(name, bytes) else str(name)] = group
    return properties, groups


def _hidden_style() -> tuple[object, str]:
    text = read_catalogue("drawing_style_neutral.yaml").replace(
        "  - {name: notes, pen: text, protect: false, plot: true, legend: false}",
        "  - {name: notes, pen: text, protect: false, plot: false, legend: false}",
    )
    catalogue = builtin_definitions()
    return catalogue, catalogue.add_builtin("hidden_notes", text, is_style=True)


def test_the_pdf_has_one_optional_content_group_per_drawn_layer_and_hides_an_unplotted_one_in_print(tmp_path):
    pytest.importorskip("reportlab")
    catalogue, digest = _hidden_style()
    record = dataclasses.replace(_notes_record(), style=digest)
    composed = compose_sheet(StubView(), record, catalogue, metrics())
    path = tmp_path / "layers.pdf"
    write_pdf([composed], path, metrics=metrics(), time=WRITE_TIME, compress=False)
    data = path.read_bytes()
    document = pdf_probe.read_pdf(data)
    properties, groups = _groups(document)
    drawn = {item.layer for item in composed.paper_items}
    labels = {layer.name: layer.label or layer.name for layer in composed.layers}
    assert sorted(groups) == sorted(labels[name] for name in drawn)
    for name in drawn:
        group = groups[labels[name]]
        usage = _resolve(document, group["Usage"])
        state = _resolve(document, _resolve(document, usage["Print"])["PrintState"])
        assert state.text == ("OFF" if name == "notes" else "ON"), name
    default = _resolve(document, properties["D"])
    events = [_resolve(document, entry) for entry in _resolve(document, default["AS"])]
    assert sorted(_resolve(document, event["Event"]).text for event in events) == [
        "Print",
        "View",
    ]
    content = document.pages[0].content
    marks = re.findall(rb"/OC /(oc\d+) BDC", content)
    assert len(set(marks)) == len(drawn)
    assert content.count(b"BDC") == content.count(b"EMC")


def _notes_record():
    from test_drafting_standards import _notes_viewport

    return titled(sheet(viewports=(_notes_viewport(NOTES),)))


def test_the_pdf_title_is_the_sheets_code_and_title(tmp_path):
    pytest.importorskip("reportlab")
    composed = _notes_sheet(NOTES)
    assert composed.code == "EX-001" and composed.title == "Synthetic plan"
    path = tmp_path / "title.pdf"
    write_pdf([composed], path, metrics=metrics(), time=WRITE_TIME, compress=False)
    title = pdf_probe.read_pdf(path.read_bytes()).info["Title"]
    assert "EX-001" in title and "Synthetic plan" in title


# --- criterion 7: an imported style's symbol everywhere -----------------------------------------------------


@pytest.fixture(scope="module")
def square_turnout() -> ComposedSheet:
    text = read_catalogue("drawing_style_neutral.yaml").replace(
        "      - {points: [[-1.2, -1.0], [1.2, 0], [-1.2, 1.0]], closed: true}",
        "      - {points: [[-1.7, -1.7], [1.7, -1.7], [1.7, 1.7], [-1.7, 1.7]], closed: true}",
    )
    catalogue = builtin_definitions()
    digest = catalogue.add_builtin("square_turnout", text, is_style=True)
    viewport = schematic_viewport(rect=(20.0, 150.0, 500.0, 150.0))
    record = dataclasses.replace(titled(sheet(viewports=(viewport,))), style=digest)
    composed = compose_sheet(SchematicView(_branching()), record, catalogue, metrics())
    return composed, catalogue.style(digest)


def _placed(symbol: Symbol) -> np.ndarray:
    cos, sin = np.cos(symbol.rotation_rad), np.sin(symbol.rotation_rad)
    rotation = np.array([[cos, -sin], [sin, cos]])
    return np.asarray(symbol.at) + symbol.scale * (np.asarray(SQUARE) @ rotation.T)


def _same_ring(found: np.ndarray, wanted: np.ndarray) -> bool:
    found = np.asarray(found, dtype=np.float64).reshape(-1, 2)
    if len(found) == len(wanted) + 1 and np.allclose(found[0], found[-1], atol=TOLERANCE_MM):
        found = found[:-1]
    if found.shape != wanted.shape:
        return False
    return any(np.max(np.abs(np.roll(found, k, axis=0) - wanted)) <= TOLERANCE_MM for k in range(len(wanted)))


def test_an_imported_styles_symbol_is_the_same_shape_in_the_preview_and_the_exports(square_turnout, tmp_path):
    pytest.importorskip("reportlab")
    composed, style = square_turnout
    symbols = [
        item for item in composed.paper_items if isinstance(item, Symbol) and item.name == "schematic.turnout"
    ]
    assert symbols
    assert composed.symbols["schematic.turnout"].paths[0].points == SQUARE
    wanted = [_placed(symbol) for symbol in symbols]
    # The preview: the shape expanded into paths, as the client draws them.
    out = _Wire(None)
    for symbol in symbols:
        _symbol(out, symbol, composed, style)
    offsets = np.cumsum([0, *(path.count for path in out.paths)])
    preview = [np.vstack(out.chunks)[offsets[k] : offsets[k + 1]] for k in range(len(out.paths))]
    for ring in wanted:
        assert any(_same_ring(found, ring) for found in preview)
    # PDF.
    write_pdf([composed], tmp_path / "s.pdf", metrics=metrics(), time=WRITE_TIME, compress=False)
    painted = pdf_probe.read_pdf((tmp_path / "s.pdf").read_bytes()).pages[0].drawing().paths
    for ring in wanted:
        assert any(_same_ring(np.array(paint.subpaths[0]), ring) for paint in painted)
    # SVG, its y flipped.
    report = write_svg([composed], tmp_path / "s.svg", metrics=metrics())
    root = ElementTree.fromstring(report.files[0].read_bytes())
    height = composed.paper[1]
    rings = []
    for element in root.iter(NS + "path"):
        numbers = [float(value) for value in NUMBER.findall(element.get("d", ""))]
        rings.append(np.array([(x, height - y) for x, y in zip(numbers[0::2], numbers[1::2], strict=False)]))
    for ring in wanted:
        assert any(_same_ring(found, ring) for found in rings)
    # DXF: the block holds the imported shape.
    write_dxf(
        [composed],
        _regions(composed),
        tmp_path / "s.dxf",
        time=WRITE_TIME,
        layout_names={composed.sheet_id: "S"},
    )
    doc = ezdxf.readfile(tmp_path / "s.dxf")
    block = doc.blocks.get("schematic.turnout")
    shapes = [
        np.array([(p[0], p[1]) for p in entity.get_points("xy")]) for entity in block.query("LWPOLYLINE")
    ]
    assert any(_same_ring(shape, np.asarray(SQUARE)) for shape in shapes)


# --- criterion 8: the base map under the design -------------------------------------------------------------


def _half_clear_png(width: int, height: int) -> bytes:
    pixels = np.zeros((height, width, 4), dtype=np.uint8)
    pixels[:, : width // 2] = (40, 120, 40, 255)
    buffer = io.BytesIO()
    PilImage.fromarray(pixels).save(buffer, format="PNG")
    return buffer.getvalue()


class MapView(PlanView):
    def plan_basemap(self, box, width_px, height_px):
        return _half_clear_png(width_px, height_px)


@pytest.fixture(scope="module")
def mapped() -> ComposedSheet:
    view = MapView(tracks=(track(straight()),))
    viewport = plan_viewport(options={"base_map": True}, rect=(20.0, 150.0, 400.0, 200.0))
    from drafting_support import definitions

    return compose_sheet(view, titled(sheet(viewports=(viewport,))), definitions(), metrics())


def test_with_base_map_the_map_is_drawn_first_and_the_design_over_it(mapped, tmp_path):
    pytest.importorskip("reportlab")
    items = mapped.viewports[0].model_items
    assert isinstance(items[0], Image) and items[0].layer == "basemap"
    assert not [item for item in items[1:] if isinstance(item, Image)]
    assert [item for item in items[1:] if isinstance(item, Path)]
    names = [layer.name for layer in mapped.layers]
    assert names[:3] == ["frame", "title_block", "basemap"]
    # PDF: the image is placed before any of the viewport's paths is painted.
    path = tmp_path / "map.pdf"
    write_pdf([mapped], path, metrics=metrics(), time=WRITE_TIME, compress=False)
    content = pdf_probe.read_pdf(path.read_bytes()).pages[0].content
    clip_at = content.index(b"W* n")
    image_at = content.index(b" Do")
    assert clip_at < image_at
    # Nothing is stroked in the viewport before the map; the design's lines follow it.
    assert b"\nS\n" not in content[clip_at:image_at]
    assert b"\nS\n" in content[image_at:]
    # SVG: the image element comes before the clipped group's paths.
    report = write_svg([mapped], tmp_path / "map.svg", metrics=metrics())
    text = report.files[0].read_text(encoding="utf-8")
    image = text.index("<image")
    after = text[image:]
    assert "<path" in after
    # The image keeps its transparency: the PNG the writers embed is the composed one, RGBA.
    decoded = PilImage.open(io.BytesIO(items[0].png))
    assert decoded.mode == "RGBA"
    alpha = np.asarray(decoded)[:, :, 3]
    assert (alpha == 0).any() and (alpha == 255).any()
