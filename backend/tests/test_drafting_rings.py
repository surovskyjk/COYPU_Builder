"""A polygon with a hole (T-294, F397): a lined tunnel's ring and a box are one path whose fill leaves the
hole out, in the composed sheet, on the wire and in the four files."""

from __future__ import annotations

from types import SimpleNamespace
from xml.etree import ElementTree

import ezdxf
import numpy as np
import pytest

from coypu_drafting.compose import digest_of
from coypu_drafting.hatch import hatch_lines
from coypu_drafting.hatching import hatched, thickness_m
from coypu_drafting.model import Fill, Path
from coypu_drafting.rings import keyhole, signed_area
from coypu_io_drawings.catalogue import builtin_definitions
from coypu_io_drawings.dxf import write_dxf
from coypu_io_drawings.fonts import load_font_metrics
from coypu_io_drawings.pdf import write_pdf
from coypu_io_drawings.svg import write_svg
from coypu_server.drawing_views import _path, _Wire
from test_png_writer import at, composed, drawn

SQUARE = np.array([(10.0, 10.0), (50.0, 10.0), (50.0, 50.0), (10.0, 50.0)])
HOLE = np.array([(20.0, 20.0), (40.0, 20.0), (40.0, 40.0), (20.0, 40.0)])
ROUND = np.array(
    [(30.0 + 8.0 * np.cos(a), 30.0 + 8.0 * np.sin(a)) for a in np.linspace(0.0, 2.0 * np.pi, 24)[:-1]]
)
WALL, INSIDE, OUTSIDE = (15.0, 33.0), (30.0, 33.0), (70.0, 33.0)
PLAIN_DIGEST = "211b659a4e54ee9bd9a05ad330061b2de1aac312c3b1c39bf0f7018c211bedf5"  # before T-294


def ring(fill: Fill | None = None, hole: np.ndarray = HOLE, layer: str = "black") -> Path:
    return Path(points=SQUARE, closed=True, layer=layer, fill=fill, holes=(hole,), key="ring")


def concrete() -> Fill:
    catalogue = builtin_definitions()
    pattern = catalogue.style(catalogue.builtin["neutral"]).hatches["reinforced_concrete"]
    return Fill("hatch", pattern.pen.colour, pattern)


@pytest.mark.parametrize("hole", [HOLE, HOLE[::-1], ROUND, ROUND[::-1]])
def test_a_keyhole_ring_has_the_outlines_area_less_the_holes(hole):
    joined = keyhole(SQUARE, [hole])
    assert len(joined) == len(SQUARE) + len(hole) + 2
    assert signed_area(joined) == pytest.approx(1600.0 - abs(signed_area(hole)))
    assert keyhole(SQUARE, []) is not None and np.array_equal(keyhole(SQUARE, []), SQUARE)


def test_the_hatch_and_the_thickness_leave_the_hole_out():
    segments = hatch_lines([SQUARE, ROUND], concrete().hatch, 1.0)
    away = np.hypot(*(segments.mean(axis=1) - 30.0).T)
    assert len(segments) > 20 and np.all(away > 7.5)
    assert thickness_m(SQUARE) == pytest.approx(40.0)
    # 1200 square metres of wall in a perimeter of 240 metres: the wall is about 10 m, not 40.
    assert thickness_m(SQUARE, [HOLE]) == pytest.approx(60.0 - np.sqrt(60.0**2 - 1200.0))


def test_a_thin_ring_is_filled_solid_by_its_walls_thickness():
    catalogue = builtin_definitions()
    style = catalogue.style(catalogue.builtin["neutral"])
    thin = Path(points=SQUARE, closed=True, layer="structure.box", holes=(HOLE,))
    (at_20000,) = hatched((thin,), style, 20000)  # a wall of 0.5 mm in a box of 2 mm
    assert at_20000.fill.kind == "solid" and len(at_20000.holes) == 1
    (at_500,) = hatched((thin,), style, 500)
    assert at_500.fill.kind == "hatch"


def test_a_path_without_holes_keeps_its_digest_and_a_hole_changes_it():
    plain = composed(Path(points=SQUARE, closed=True, layer="black"))
    assert digest_of(plain) == PLAIN_DIGEST
    assert digest_of(composed(ring())) != digest_of(plain)


@pytest.mark.parametrize("fill", ["solid", "hatch"])
def test_the_wire_sends_the_fill_as_one_ring_and_each_outline(fill):
    sent = ring(Fill("solid", "#808080") if fill == "solid" else concrete())
    out = _Wire(None)
    _path(out, sent, composed(sent), None, None)
    closed = [path for path in out.paths if path.closed and not path.filled]
    assert [path.count for path in closed] == [4, 4]
    filled = [path for path in out.paths if path.filled]
    assert [path.count for path in filled] == ([10] if fill == "solid" else [])
    points = out.blob().reshape(-1, 2)
    if fill == "solid":
        assert signed_area(points[:10].astype(np.float64)) == pytest.approx(1200.0)
    else:
        assert len(out.paths) > 10


def test_the_png_leaves_the_hole_white(tmp_path):
    picture = drawn(tmp_path, composed(ring(Fill("solid", "#ff0000"), ROUND)))
    assert at(picture, *WALL) == (255, 0, 0)
    assert at(picture, *INSIDE) == at(picture, *OUTSIDE) == (255, 255, 255)
    assert at(picture, 30.0, 22.1) == (0, 0, 0)  # the hole's own line


def test_the_svg_and_the_pdf_fill_and_clip_by_the_even_odd_rule(tmp_path):
    pytest.importorskip("reportlab")
    metrics = load_font_metrics()
    solid, lines = composed(ring(Fill("solid", "#ff0000"))), composed(ring(concrete()))
    for name, sheet in (("solid", solid), ("hatch", lines)):
        (svg,) = write_svg([sheet], tmp_path / f"{name}.svg", metrics=metrics).files
        root = ElementTree.fromstring(svg.read_bytes())
        rule = "fill-rule" if name == "solid" else "clip-rule"
        (path,) = [item for item in root.iter() if item.get(rule) == "evenodd" and "path" in item.tag][:1]
        assert path.get("d").count("M") == path.get("d").count("Z") == 2
    (pdf,) = write_pdf([solid], tmp_path / "solid.pdf", metrics=metrics, compress=False).files
    assert b"\nf*" in pdf.read_bytes()
    (pdf,) = write_pdf([lines], tmp_path / "hatch.pdf", metrics=metrics, compress=False).files
    assert b"W*" in pdf.read_bytes()


def test_the_dxf_hatch_has_the_hole_as_a_boundary_and_a_line_round_each(tmp_path):
    for fill in (Fill("solid", "#ff0000"), concrete()):
        (target,) = write_dxf([composed(ring(fill))], [], tmp_path / "ring.dxf").files
        doc = ezdxf.readfile(target)
        layout = doc.layouts.get("s")
        (hatch,) = layout.query("HATCH")
        outer, inner = hatch.paths
        assert np.allclose([v[:2] for v in outer.vertices], SQUARE)
        assert np.allclose([v[:2] for v in inner.vertices], HOLE)
        assert outer.path_type_flags & 1 and inner.path_type_flags & 16
        assert len(layout.query("LWPOLYLINE")) == 2
        assert not doc.audit().errors


def test_a_sheets_section_gives_a_structures_hole_to_its_path():
    """The cross-section clips the ring and the hole to its window and gives them as one path."""
    from coypu_drafting.views import cross_section

    class Cell(SimpleNamespace):
        def model(self, y, h):
            return np.column_stack([y, h])

    drawer = object.__new__(cross_section._Cell)
    drawer.cell = Cell(station=100.0, section=None)
    structure = SimpleNamespace(id="s1", outline=lambda _station, _section: (("box", SQUARE, (HOLE,)),))
    drawer.track = SimpleNamespace(structures=(structure,))
    given = []
    drawer.path = lambda *args, **kwargs: given.append((args, kwargs))
    drawer.structures(0.0, 30.0)
    ((args, kwargs),) = given
    assert args[0] == "structure.box" and args[2][:, 0].max() == 30.0
    (hole,) = kwargs["holes"]
    assert hole[:, 0].min() == 20.0 and hole[:, 0].max() == 30.0
