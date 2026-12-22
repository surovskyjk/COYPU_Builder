"""T-218 A: the cross-section view: its stations, its grid at one transform, the content of a cell, the point
table, the cut and fill and the layer areas, the dimensions, the flags, and the sections read from the
server's sweep cache on the Kralupy project.

References are the domain's own values (`section_at`, which `corridor.section` evaluates, `cut_area`,
`fill_area`, `polygon_areas`, `displayed_grid`) or closed forms, never the composer's own helpers. Synthetic
data only; nothing is fetched.
"""

from __future__ import annotations

import dataclasses
import functools
import math
import time
import types

import numpy as np
import pytest

from coypu_design.alignment.alignment_design import ChainageBreak
from coypu_design.earthworks import FLAG_NO_GROUND, FLAG_STRUCTURE
from coypu_design.quantities.measures_track import polygon_areas
from coypu_design.sections.evaluate import Clearance, CorridorDesign, SectionRegion, section_at
from coypu_design.sections.sweep import displayed_grid
from coypu_drafting.compose import compose_sheet
from coypu_drafting.definitions import DrawingDefinitions
from coypu_drafting.formats import format_number
from coypu_drafting.model import (
    AlignmentRange,
    Angle,
    ComposedSheet,
    Dimension,
    Path,
    Stations,
    Text,
    TrackPoint,
    Viewport,
)
from coypu_drafting.text import text_box
from coypu_drafting.transform import ViewTransform
from coypu_drafting.view import SectionStructure, SectionTrack
from coypu_drafting.views import cross_section as xs
from coypu_io_drawings.catalogue import builtin_definitions, read_catalogue
from coypu_io_drawings.fonts import load_font_metrics
from coypu_server import handlers
from coypu_server.drawing_context import prepare, sections_on_sheet
from coypu_server.session import TerrainCache
from drafting_support import StubView, metrics, sheet, titled
from test_corridor_sweep import Ground, kralupy_double_track, rolling
from test_document_edits import Wire
from test_sections import builtin, straight
from timing_budget import assert_median_within_budget, measuring

TRACK = "trk"
LINEAGE = "L1"
SCALE_N = 100
RECT = (20.0, 20.0, 780.0, 540.0)
GEOMETRY_TOL_M = 1e-9  # criterion 1
CELL_TOL_MM = 1e-9
AREA_REL = 1e-9  # criterion 2
BUDGET_MS = 1000.0  # criterion 6
BRIDGE = SectionStructure(
    id="b1", kind="bridge", name="Bridge one", station_from=290.0, station_to=370.0, cleared=(300.0, 360.0)
)


EVERY_CODE_KEY = 'cross_section:\n  table_codes: [daylight, formation_edge, "*"]\n'
"""T-253: the table T-218 A drew, which names every code; the tests of T-218 A's table run with it."""


@functools.lru_cache(maxsize=1)
def every_code_definitions() -> DrawingDefinitions:
    catalogue = builtin_definitions()
    catalogue.add_builtin(
        "every_code", read_catalogue("drawing_style_neutral.yaml") + EVERY_CODE_KEY, is_style=True
    )
    return catalogue


def style():
    catalogue = every_code_definitions()
    return catalogue.style(catalogue.builtin["every_code"])


def tilted(e, n):
    """A rolling ground with a cross slope, so the two sides of a section differ (the mirror mutant)."""
    e = np.asarray(e, dtype=np.float64)
    n = np.asarray(n, dtype=np.float64)
    return 198.0 + 3.0 * np.sin(e / 60.0) + 0.15 * n, np.zeros(e.shape, dtype=np.int16)


def ground_until(limit_e: float):
    """`tilted` up to `limit_e`, no ground beyond it (flag 1)."""

    def heights(e, n):
        h, source = tilted(e, n)
        return np.where(np.asarray(e) <= limit_e, h, np.nan), source

    return heights


def single_design(heights=tilted, *, structures=(), regions=None) -> CorridorDesign:
    alignment = straight(1000.0, 200.0)
    section = builtin("heavy_rail_ballasted_single")
    if regions is None:
        regions = (SectionRegion(alignment.station_start, alignment.station_end, section),)
    return CorridorDesign(alignment, tuple(regions), heights=heights, structures=tuple(structures))


def two_regions(heights=tilted) -> CorridorDesign:
    alignment = straight(1000.0, 200.0)
    section = builtin("heavy_rail_ballasted_single")
    regions = (
        SectionRegion(0.0, 500.0, section),
        SectionRegion(
            500.0, 1000.0, section, parameter_overrides=(("formation_half_width", "4 m"),), transition_m=40.0
        ),
    )
    return CorridorDesign(alignment, regions, heights=heights)


def track_of(design: CorridorDesign, *, structures=(), cached=()) -> SectionTrack:
    return SectionTrack(
        id=TRACK,
        lineage=LINEAGE,
        status="new",
        stage=None,
        design=design,
        structures=tuple(structures),
        cached=tuple(cached),
    )


class SectionView(StubView):
    def __init__(self, track: SectionTrack | None, breaks: tuple[ChainageBreak, ...] = ()) -> None:
        super().__init__()
        self._track = track
        self._breaks = breaks

    def chainage_breaks(self, alignment_id: str) -> tuple[ChainageBreak, ...]:
        return self._breaks

    def section_track(self, alignment_id: str) -> SectionTrack | None:
        return self._track if alignment_id == TRACK else None


def viewport(target, *, rect=RECT, scale_n: int = SCALE_N, options=None, dimensions=()) -> Viewport:
    return Viewport(
        id="v1",
        kind="cross_section",
        rect=rect,
        scale_n=scale_n,
        vertical_n=None,
        target=target,
        orientation="along_alignment",
        dimensions=tuple(dimensions),
        options=dict(options or {}),
    )


def transform_of(vp: Viewport) -> ViewTransform:
    frame, _issues = xs.section_frame(SectionView(None), vp)
    return ViewTransform(frame, frame.scale_n, frame.rotation_rad, frame.model_origin)


def layout_of(view: SectionView, vp: Viewport) -> xs.SectionLayout:
    _track, layout, _issues = xs.cross_section_layout(view, vp, transform_of(vp), style(), metrics())
    assert layout is not None
    return layout


def compose(view: SectionView, vp: Viewport) -> ComposedSheet:
    catalogue = every_code_definitions()
    record = dataclasses.replace(sheet(viewports=(vp,)), style=catalogue.builtin["every_code"])
    return compose_sheet(view, record, catalogue, metrics())


def cell_of_key(layout: xs.SectionLayout, key: str) -> xs.SectionCell:
    mm = int(key.split(":")[2])
    return next(cell for cell in layout.cells if xs.station_mm(cell.station) == mm)


def shoelace(points: np.ndarray) -> float:
    x, y = points[:, 0], points[:, 1]
    return 0.5 * abs(float(np.sum(x * np.roll(y, -1)) - np.sum(np.roll(x, -1) * y)))


def range_viewport(**kw) -> Viewport:
    return viewport(
        AlignmentRange(TRACK, 100.0, 320.0), options={"spacing_m": 20, **kw.pop("options", {})}, **kw
    )


# --- criterion 1: geometry, the grid, the transform ---------------------------------------------------------


def test_every_link_point_is_minus_y_and_h_minus_datum_at_its_cells_offset_within_a_nanometre():
    design = single_design()
    view = SectionView(track_of(design))
    vp = range_viewport()
    layout = layout_of(view, vp)
    composed = compose(view, vp)
    links = [
        i
        for i in composed.viewports[0].model_items
        if isinstance(i, Path) and i.layer.startswith("xsec.link")
    ]
    assert len(layout.cells) >= 6 and layout.overflow and links
    checked = 0
    for item in links:
        cell = cell_of_key(layout, item.key)
        reference = section_at(design, cell.station)  # what corridor.section sends
        k = int(item.key.split(":")[3])
        a, b = np.asarray(reference.links).reshape(-1, 2)[k]
        expected = np.array(
            [
                [cell.origin[0] - reference.offset[i], cell.origin[1] + reference.height[i] - cell.datum]
                for i in (a, b)
            ]
        )
        assert np.max(np.abs(item.points - expected)) <= GEOMETRY_TOL_M, item.key
        checked += 1
    assert checked == len(links)


def test_the_ground_vertices_inside_the_window_are_the_sections_samples_within_a_nanometre():
    design = single_design()
    view = SectionView(track_of(design))
    vp = range_viewport()
    layout = layout_of(view, vp)
    composed = compose(view, vp)
    left, right = layout.side_m
    for item in (i for i in composed.viewports[0].model_items if i.layer == "xsec.ground"):
        cell = cell_of_key(layout, item.key)
        reference = section_at(design, cell.station)
        y = cell.origin[0] - item.points[:, 0]
        h = item.points[:, 1] - cell.origin[1] + cell.datum
        inside = (y > -right + 1e-6) & (y < left - 1e-6)
        expected = np.interp(y[inside], reference.ground_offset, reference.ground_height)
        assert np.max(np.abs(h[inside] - expected)) <= GEOMETRY_TOL_M
        samples = np.asarray(reference.ground_offset)
        assert np.all(np.min(np.abs(samples[None, :] - y[inside][:, None]), axis=1) <= GEOMETRY_TOL_M)


def test_cells_do_not_overlap_lie_inside_the_frame_and_hold_their_own_items():
    design = single_design()
    view = SectionView(track_of(design))
    vp = range_viewport()
    layout = layout_of(view, vp)
    fx, fy, fw, fh = vp.rect
    rects = [cell.rect for cell in layout.cells]
    for x, y, w, h in rects:
        assert x >= fx - CELL_TOL_MM and y >= fy - CELL_TOL_MM
        assert x + w <= fx + fw + CELL_TOL_MM and y + h <= fy + fh + CELL_TOL_MM
    for i, a in enumerate(rects):
        for b in rects[i + 1 :]:
            assert (
                a[0] + a[2] <= b[0] + CELL_TOL_MM
                or b[0] + b[2] <= a[0] + CELL_TOL_MM
                or a[1] + a[3] <= b[1] + CELL_TOL_MM
                or b[1] + b[3] <= a[1] + CELL_TOL_MM
            )
    composed = compose(view, vp)
    transform = transform_of(vp)
    for item in composed.viewports[0].model_items:
        x, y, w, h = cell_of_key(layout, item.key).rect
        paper = transform.to_paper(item.points)
        assert np.all(paper[:, 0] >= x - CELL_TOL_MM) and np.all(paper[:, 0] <= x + w + CELL_TOL_MM), item.key
        assert np.all(paper[:, 1] >= y - CELL_TOL_MM) and np.all(paper[:, 1] <= y + h + CELL_TOL_MM), item.key


def test_the_grid_fills_down_each_column_from_the_top_then_the_next_column():
    view = SectionView(track_of(single_design()))
    vp = range_viewport()
    layout = layout_of(view, vp)
    cells = layout.cells
    assert [c.station for c in cells] == sorted(c.station for c in cells)
    rows = max(c.row for c in cells) + 1
    assert rows >= 2 and max(c.column for c in cells) >= 1
    w, h = layout.cell_mm
    fx, fy, _fw, fh = vp.rect
    for index, cell in enumerate(cells):
        assert (cell.column, cell.row) == divmod(index, rows)
        assert cell.rect[0] == pytest.approx(fx + cell.column * w, abs=CELL_TOL_MM)
        assert cell.rect[1] == pytest.approx(fy + fh - (cell.row + 1) * h, abs=CELL_TOL_MM)


def test_an_automatic_cell_is_the_widest_section_plus_4_m_and_the_range_plus_3_m_rounded_up_to_5_mm():
    design = single_design()
    view = SectionView(track_of(design))
    vp = range_viewport()
    layout = layout_of(view, vp)
    stations, _issues = xs.viewport_stations(vp, view.section_track(TRACK), ())
    sections = [section_at(design, station) for station in stations]  # the overflow included
    left = max(float(np.max(s.offset)) for s in sections) + 2.0
    right = max(float(-np.min(s.offset)) for s in sections) + 2.0
    assert layout.side_m == pytest.approx((left, right), abs=1e-12)
    width = (left + right) * 1000.0 / SCALE_N
    spans = []
    for s in sections:
        ground = (np.asarray(s.ground_offset) >= -right) & (np.asarray(s.ground_offset) <= left)
        heights = np.concatenate([s.height, np.asarray(s.ground_height)[ground]])
        spans.append(float(heights.max() - heights.min()))
    height = (max(spans) + 3.0) * 1000.0 / SCALE_N + 2.0 * layout.row_mm + 8.0
    assert layout.cell_mm == (math.ceil(width / 5.0) * 5.0, math.ceil(height / 5.0) * 5.0)


def test_a_cells_datum_is_its_lowest_height_minus_1_m_rounded_down_to_a_whole_metre():
    """Kills the mutant 'a cell datum not rounded'."""
    design = single_design()
    view = SectionView(track_of(design))
    vp = range_viewport()
    layout = layout_of(view, vp)
    left, right = layout.side_m
    labels = {}
    for item in compose(view, vp).paper_items:
        if isinstance(item, Text) and (item.key or "").startswith("xsec_datum:"):
            labels[int(item.key.split(":")[2])] = item.text
    for cell in layout.cells:
        s = section_at(design, cell.station)
        ground = (np.asarray(s.ground_offset) >= -right) & (np.asarray(s.ground_offset) <= left)
        lowest = min(float(np.min(s.height)), float(np.min(np.asarray(s.ground_height)[ground])))
        assert cell.datum == math.floor(lowest - 1.0) and float(cell.datum).is_integer()
        assert labels[xs.station_mm(cell.station)] == f"Datum {cell.datum:.2f}"


def test_a_turned_viewport_still_draws_its_sections_upright():
    view = SectionView(track_of(single_design()))
    vp = dataclasses.replace(range_viewport(), orientation=Angle(30.0))
    frame, issues = xs.section_frame(view, vp)
    assert (frame.rotation_rad, frame.model_origin, frame.space, issues) == (0.0, (0.0, 0.0), "local", ())


# --- criterion 2: the areas ---------------------------------------------------------------------------------


def _areas_by_cell(composed: ComposedSheet, layout: xs.SectionLayout, layer: str) -> dict[float, float]:
    found: dict[float, float] = {cell.station: 0.0 for cell in layout.cells}
    for item in composed.viewports[0].model_items:
        if item.layer == layer:
            assert item.closed and item.fill is not None and item.fill.hatch is not None
            found[cell_of_key(layout, item.key).station] += shoelace(item.points)
    return found


def _assert_areas_equal(composed: ComposedSheet, layout: xs.SectionLayout, sections: dict) -> None:
    cut = _areas_by_cell(composed, layout, "xsec.cut")
    fill = _areas_by_cell(composed, layout, "xsec.fill")
    for station, section in sections.items():
        for drawn, value in ((cut[station], section.cut_area), (fill[station], section.fill_area)):
            assert abs(drawn - value) <= AREA_REL * max(abs(value), 1.0), (station, drawn, value)


def test_cut_and_fill_polygons_have_the_sections_cut_area_and_fill_area():
    """Kills the mutant 'cut and fill down to the formation instead of the top surface'."""
    design = two_regions()
    stations = (100.0, 160.0, 180.0, 230.0, 380.0, 500.0, 510.0, 525.0, 600.0, 640.0)
    view = SectionView(track_of(design))
    vp = viewport(Stations(TRACK, stations), scale_n=200)
    layout = layout_of(view, vp)
    assert [c.station for c in layout.cells] == list(stations)
    sections = {s: section_at(design, s) for s in stations}
    assert any(sec.cut_area > 1.0 for sec in sections.values())
    assert any(sec.fill_area > 1.0 for sec in sections.values())
    assert any(0.0 < sec.transition < 1.0 for sec in sections.values())
    composed = compose(view, vp)
    _assert_areas_equal(composed, layout, sections)
    texts = {i.key: i.text for i in composed.paper_items if isinstance(i, Text)}
    formats = style().number_formats
    for cell in layout.cells:
        sec = sections[cell.station]
        cut = format_number(sec.cut_area, formats.area_decimals, formats)
        fill = format_number(sec.fill_area, formats.area_decimals, formats)
        assert texts[f"xsec_areas:v1:{xs.station_mm(cell.station)}"] == f"Cut {cut} m², fill {fill} m²"


def test_a_layer_area_is_outlined_and_labelled_with_its_records_area():
    design = single_design()
    view = SectionView(track_of(design))
    vp = range_viewport()
    layout = layout_of(view, vp)
    composed = compose(view, vp)
    area = design.regions[0].section.areas[0]
    # The formation layer under the track's layers is outlined on the same layer (T-258), with its own key.
    outlines = [
        i
        for i in composed.viewports[0].model_items
        if i.layer == "xsec.area" and i.key.startswith(f"xsec.area.{area.code}:")
    ]
    assert len(outlines) == len(layout.cells)
    labels = [i for i in composed.paper_items if isinstance(i, Text) and i.text.startswith(f"{area.code} ")]
    labels += [u for u in composed.unplaced if u.key.startswith("xsec_area:")]
    assert len(labels) == len(layout.cells)
    formats = style().number_formats
    for item in outlines:
        cell = cell_of_key(layout, item.key)
        record = float(polygon_areas([section_at(design, cell.station)], area.points, area.code)[0])
        assert abs(shoelace(item.points) - record) <= AREA_REL * record
        assert item.key.startswith(f"xsec.area.{area.code}:")
    texts = {
        format_number(
            float(polygon_areas([section_at(design, c.station)], area.points, area.code)[0]),
            formats.area_decimals,
            formats,
        )
        for c in layout.cells
    }
    assert {label.text.split(" ")[1] for label in labels} <= texts


def test_without_areas_no_cut_fill_or_layer_area_is_drawn():
    view = SectionView(track_of(single_design()))
    composed = compose(view, range_viewport(options={"areas": False}))
    layers = {i.layer for i in composed.viewports[0].model_items}
    assert not layers & {"xsec.cut", "xsec.fill", "xsec.area"}
    assert not [
        i for i in composed.paper_items if isinstance(i, Text) and (i.key or "").startswith("xsec_areas:")
    ]


# --- criterion 3: the point table ---------------------------------------------------------------------------


def _table_check(scale_n: int, cell_mm: str | None = None) -> tuple[int, int]:
    """Composes a range at `scale_n` and checks every cell's table: each text is its point's value in the
    style's format, every coded point is drawn or reported, and no two texts overlap or leave the cell. The
    number of points placed and left out."""
    design = single_design()
    view = SectionView(track_of(design))
    options = {} if cell_mm is None else {"cell_mm": cell_mm}
    vp = range_viewport(scale_n=scale_n, options=options)
    layout = layout_of(view, vp)
    composed = compose(view, vp)
    formats = style().number_formats
    table = [i for i in composed.paper_items if isinstance(i, Text) and (i.key or "").startswith("xsec:")]
    left_out = [u for u in composed.unplaced if u.key.startswith("xsec:")]
    placed = 0
    for cell in layout.cells:
        mm = xs.station_mm(cell.station)
        s = section_at(design, cell.station)
        mine = {i.key: i for i in table if (i.key or "").startswith(f"xsec:{mm}:")}
        codes: dict[str, int] = {}
        drawn: dict[str, int] = {}
        for index, code in enumerate(s.code):
            if not code:
                continue
            codes[code] = codes.get(code, 0) + 1
            offset, height = mine.get(f"xsec:{mm}:{index}:offset"), mine.get(f"xsec:{mm}:{index}:height")
            assert (offset is None) == (height is None)
            if offset is not None:
                assert offset.text == format_number(float(s.offset[index]), formats.length_decimals, formats)
                assert height.text == format_number(float(s.height[index]), formats.height_decimals, formats)
                drawn[code] = drawn.get(code, 0) + 1
                placed += 1
        reported = [u.key.split(":")[2] for u in left_out if u.key.startswith(f"xsec:{mm}:")]
        for code, count in codes.items():
            assert drawn.get(code, 0) + reported.count(code) == count, (cell.station, code)
        boxes = []
        for item in mine.values():
            corners = np.array(text_box(item, metrics()))
            boxes.append((*corners.min(axis=0), *corners.max(axis=0)))
        for i, a in enumerate(boxes):
            for b in boxes[i + 1 :]:
                assert (
                    a[2] <= b[0] + 1e-9 or b[2] <= a[0] + 1e-9 or a[3] <= b[1] + 1e-9 or b[3] <= a[1] + 1e-9
                )
            x, _y, w, _h = cell.rect
            assert a[0] >= x - 1e-9 and a[2] <= x + w + 1e-9
    return placed, len(left_out)


def test_table_texts_are_their_points_values_in_the_styles_format_and_never_overlap():
    placed, left_out = _table_check(SCALE_N)
    assert placed > 0 and left_out > 0  # a cess edge under its formation edge is always left out


def test_crowded_tables_leave_points_out_and_report_every_one():
    placed, left_out = _table_check(500, "60,60")
    assert placed > 0 and left_out > placed


def _box(item: Text) -> tuple[float, float, float, float]:
    corners = np.array(text_box(item, metrics()))
    low, high = corners.min(axis=0), corners.max(axis=0)
    return float(low[0]), float(low[1]), float(high[0]), float(high[1])


def _overlap(a, b) -> bool:
    return a[0] < b[2] - 1e-9 and b[0] < a[2] - 1e-9 and a[1] < b[3] - 1e-9 and b[1] < a[3] - 1e-9


def test_a_point_left_out_of_a_crowded_table_meets_a_text_placed_before_it_in_the_table_order():
    """Daylight, then formation edges, then the rest by growing |y|: a point is left out only when its texts
    would overlap a row title or a point placed before it, or leave the cell."""
    design = single_design()
    view = SectionView(track_of(design))
    vp = range_viewport(scale_n=500, options={"cell_mm": "60,60"})
    layout = layout_of(view, vp)
    composed = compose(view, vp)
    texts = {i.key: i for i in composed.paper_items if isinstance(i, Text) and i.key}
    transform = transform_of(vp)
    left_out = 0
    for cell in layout.cells:
        mm = xs.station_mm(cell.station)
        s = cell.section
        coded = [(k, c, float(s.offset[k]), float(s.height[k])) for k, c in enumerate(s.code) if c]
        placed: dict[str, list] = {"offset": [], "height": []}
        for row in placed:
            placed[row].append(_box(texts[f"xsec_band:v1:{mm}:{row}"]))
        template = {
            row: next(t for k, t in texts.items() if k.startswith(f"xsec:{mm}:") and k.endswith(row))
            for row in placed
        }
        x0, _y0, w, _h = cell.rect
        for index, _code, y, h in xs.table_order(coded):
            mine = {row: texts.get(f"xsec:{mm}:{index}:{row}") for row in placed}
            if mine["offset"] is not None:
                for row, item in mine.items():
                    assert not any(_overlap(_box(item), other) for other in placed[row])
                    placed[row].append(_box(item))
                continue
            left_out += 1
            px = float(transform.to_paper(cell.model(np.array([y]), np.array([h])))[0, 0])
            values = {"offset": f"{y:.2f}", "height": f"{h:.2f}"}
            boxes = {
                row: _box(
                    dataclasses.replace(template[row], text=values[row], anchor=(px, template[row].anchor[1]))
                )
                for row in placed
            }
            assert any(
                box[0] < x0 - 1e-9 or box[2] > x0 + w + 1e-9 or any(_overlap(box, o) for o in placed[row])
                for row, box in boxes.items()
            ), (cell.station, index)
    assert left_out > 0


def test_the_table_order_is_daylight_formation_edges_then_growing_abs_y():
    points = [
        (0, "rail_head", 0.75, 0.0),
        (1, "formation_edge", -3.5, 0.0),
        (2, "daylight", 9.0, 0.0),
        (3, "ballast_toe", -2.4, 0.0),
        (4, "rail_head", -0.75, 0.0),
        (5, "daylight", -7.0, 0.0),
    ]
    assert [p[0] for p in xs.table_order(points)] == [2, 5, 1, 0, 4, 3]


def test_without_a_point_table_no_table_text_is_drawn_and_the_cell_is_lower():
    view = SectionView(track_of(single_design()))
    with_table = layout_of(view, range_viewport())
    without = layout_of(view, range_viewport(options={"point_table": False}))
    assert without.row_mm == 0.0 and without.cell_mm[1] < with_table.cell_mm[1]
    composed = compose(view, range_viewport(options={"point_table": False}))
    assert not [i for i in composed.paper_items if isinstance(i, Text) and (i.key or "").startswith("xsec:")]


# --- criterion 4: the stations ------------------------------------------------------------------------------


def test_spacing_gives_displayed_grids_stations_after_a_chainage_break():
    breaks = (ChainageBreak(station=250.0, back=250.0, ahead=263.0),)
    view = SectionView(track_of(single_design()), breaks)
    vp = viewport(AlignmentRange(TRACK, 100.0, 480.0), options={"spacing_m": 20})
    stations, issues = xs.viewport_stations(vp, view.section_track(TRACK), breaks)
    assert stations == tuple(float(s) for s in displayed_grid(100.0, 480.0, 20.0, breaks)) and not issues
    layout = layout_of(view, vp)
    assert [c.station for c in layout.cells[: len(stations)]] == list(stations)[: len(layout.cells)]


def test_structure_ends_and_region_changes_add_their_stations_exactly():
    design = two_regions()
    track = track_of(design, structures=(BRIDGE,))
    vp = viewport(
        AlignmentRange(TRACK, 200.0, 600.0),
        options={"spacing_m": 50, "include": "structure_ends,region_changes"},
    )
    stations, _issues = xs.viewport_stations(vp, track, ())
    for exact in (290.0, 370.0, 500.0):
        assert exact in stations
    assert 0.0 not in stations and 1000.0 not in stations  # region bounds outside the range are not added
    bare, _ = xs.viewport_stations(
        viewport(AlignmentRange(TRACK, 200.0, 600.0), options={"spacing_m": 50}), track, ()
    )
    assert 290.0 not in bare and 370.0 not in bare


def test_stations_merge_within_half_a_metre_and_a_named_station_wins_over_the_grid():
    assert xs.merge_stations([(100.0, 1), (100.3, 0), (100.9, 1), (101.2, 1), (140.0, 1)]) == (
        100.3,
        100.9,
        140.0,
    )
    view = SectionView(track_of(single_design()))
    vp = viewport(Stations(TRACK, (300.0, 120.0, 120.4)), options={"extra_stations": "200.2, 450"})
    stations, issues = xs.viewport_stations(vp, view.section_track(TRACK), ())
    assert stations == (120.0, 200.2, 300.0, 450.0) and not issues


def test_stations_off_the_track_are_reported_and_not_drawn():
    view = SectionView(track_of(single_design()))
    composed = compose(view, viewport(Stations(TRACK, (-50.0, 100.0, 1200.0))))
    missing = sorted(i.args["station"] for i in composed.issues if i.key == "drawing.section_missing")
    assert missing == [-50.0, 1200.0]


def test_a_station_outside_every_region_is_reported():
    alignment = straight(1000.0, 200.0)
    design = single_design(regions=(SectionRegion(0.0, 400.0, builtin("heavy_rail_ballasted_single")),))
    assert design.alignment.station_end == alignment.station_end
    composed = compose(SectionView(track_of(design)), viewport(Stations(TRACK, (100.0, 600.0))))
    assert [i.args for i in composed.issues if i.key == "drawing.section_missing"] == [{"station": 600.0}]


def test_the_stations_that_do_not_fit_give_the_overflow_issue_with_the_first_and_the_count():
    view = SectionView(track_of(single_design()))
    vp = viewport(AlignmentRange(TRACK, 0.0, 1000.0), options={"spacing_m": 10})
    layout = layout_of(view, vp)
    composed = compose(view, vp)
    (overflow,) = [i for i in composed.issues if i.key == "drawing.sections_overflow"]
    assert overflow.args == {"first_station": layout.overflow[0], "count": 101 - len(layout.cells)}
    assert layout.overflow[0] == 10.0 * len(layout.cells)


def test_an_unknown_track_reports_that_it_has_no_sections():
    catalogue = every_code_definitions()
    record = dataclasses.replace(
        titled(sheet(viewports=(viewport(Stations(TRACK, (100.0,))),))), style=catalogue.builtin["every_code"]
    )
    composed = compose_sheet(SectionView(None), record, catalogue, metrics())
    assert [i.key for i in composed.issues] == ["drawing.sections_unavailable"]
    assert composed.issues[0].args == {"name": TRACK}  # no design to name it by: its id


def test_a_track_with_no_sections_is_named_by_its_design_name():
    """T-263, contract 5: the issue names the design, not its id."""

    class Named(SectionView):
        def plan_tracks(self) -> tuple:
            return (types.SimpleNamespace(id=TRACK, name="Main line"),)

    catalogue = every_code_definitions()
    record = dataclasses.replace(
        titled(sheet(viewports=(viewport(Stations(TRACK, (100.0,))),))), style=catalogue.builtin["every_code"]
    )
    (issue,) = compose_sheet(Named(None), record, catalogue, metrics()).issues
    assert (issue.key, issue.args) == ("drawing.sections_unavailable", {"name": "Main line"})


# --- the sections: from the sweep cache, else evaluated -----------------------------------------------------


def test_cached_sections_are_used_and_missing_ones_are_evaluated_as_corridor_section_does():
    design = two_regions()
    cached = tuple(section_at(design, s) for s in (100.0, 500.0))
    track = track_of(design, cached=cached)
    found = xs.sections_at(track, (100.0, 120.0, 500.0, 515.0))
    assert found[0] is cached[0] and found[2] is cached[1]
    for station, section in ((120.0, found[1]), (515.0, found[3])):
        reference = section_at(design, station)
        assert section is not None and section.region == reference.region
        assert np.max(np.abs(section.offset - reference.offset)) <= GEOMETRY_TOL_M
        assert np.max(np.abs(section.height - reference.height)) <= GEOMETRY_TOL_M
    assert found[2].region == 1  # where two regions meet, the next one's, as section_at takes it


# --- criterion 5: the flags ---------------------------------------------------------------------------------


def test_a_structure_section_is_labelled_and_has_no_earthworks():
    design = single_design(structures=(Clearance(300.0, 360.0, "clear"),))
    view = SectionView(track_of(design, structures=(BRIDGE,)))
    vp = viewport(Stations(TRACK, (280.0, 330.0)))
    layout = layout_of(view, vp)
    assert section_at(design, 330.0).flags & FLAG_STRUCTURE
    composed = compose(view, vp)
    mm = xs.station_mm(330.0)
    texts = {i.key: i.text for i in composed.paper_items if isinstance(i, Text)}
    assert texts[f"xsec_flag:v1:{mm}"] == "bridge Bridge one: no earthworks"
    assert f"xsec_areas:v1:{mm}" not in texts
    inside = [i for i in composed.viewports[0].model_items if cell_of_key(layout, i.key).station == 330.0]
    assert inside and not [i for i in inside if i.layer in ("xsec.cut", "xsec.fill")]
    other = [i for i in composed.viewports[0].model_items if cell_of_key(layout, i.key).station == 280.0]
    assert [i for i in other if i.layer in ("xsec.cut", "xsec.fill")]


def test_a_section_with_no_ground_is_labelled_and_draws_no_ground():
    design = single_design(heights=ground_until(500.0))
    view = SectionView(track_of(design))
    vp = viewport(Stations(TRACK, (400.0, 700.0)))
    layout = layout_of(view, vp)
    assert section_at(design, 700.0).flags & FLAG_NO_GROUND
    composed = compose(view, vp)
    texts = {i.key: i.text for i in composed.paper_items if isinstance(i, Text)}
    assert texts[f"xsec_flag:v1:{xs.station_mm(700.0)}"] == "No ground"
    assert f"xsec_flag:v1:{xs.station_mm(400.0)}" not in texts
    items = [i for i in composed.viewports[0].model_items if cell_of_key(layout, i.key).station == 700.0]
    layers = {i.layer for i in items}
    assert "xsec.ground" not in layers and not layers & {"xsec.cut", "xsec.fill"}
    assert "xsec.link.formation" in layers and "xsec.axis" in layers


def test_the_title_names_the_displayed_chainage_and_the_section_and_the_axis_marks_the_design_height():
    design = single_design()
    view = SectionView(track_of(design))
    vp = viewport(Stations(TRACK, (120.0,)))
    layout = layout_of(view, vp)
    composed = compose(view, vp)
    texts = {i.key: i.text for i in composed.paper_items if isinstance(i, Text)}
    assert texts["xsec_title:v1:120000"] == "km 0.120 (Heavy rail, ballasted, single track)"
    (cell,) = layout.cells
    marker = next(i for i in composed.viewports[0].model_items if i.key.endswith(":marker"))
    assert marker.layer == "xsec.axis" and marker.closed
    apex = cell.model(np.array([0.0]), np.array([200.0]))[0]
    assert np.min(np.linalg.norm(marker.points - apex, axis=1)) <= GEOMETRY_TOL_M


# --- dimensions ---------------------------------------------------------------------------------------------


def test_a_dimension_resolves_track_points_in_the_cell_of_its_station():
    design = single_design()
    left = TrackPoint(TRACK, 200.0, 3.5, 199.0)
    right = TrackPoint(TRACK, 200.0, -3.5, 199.0)
    dims = (
        Dimension("d1", "linear_horizontal", (left, right), 6.0),
        Dimension("d2", "linear_horizontal", (TrackPoint(TRACK, 210.0, 1.0, 199.0), right), 6.0),
        Dimension("d3", "radius", (TrackPoint(TRACK, 200.0, 0.0),), 6.0),
    )
    view = SectionView(track_of(design))
    vp = viewport(Stations(TRACK, (100.0, 200.0)), dimensions=dims)
    layout = layout_of(view, vp)
    composed = compose(view, vp)
    issues = {(i.key, i.args["dimension"]) for i in composed.issues if "dimension" in i.args}
    assert issues == {("drawing.dimension_anchor_lost", "d2"), ("drawing.dimension_unmeasurable", "d3")}
    seven = format_number(7.0, style().dimension.decimals, style().number_formats)
    assert any(isinstance(i, Text) and i.text == seven for i in composed.paper_items)
    cell = next(c for c in layout.cells if c.station == 200.0)
    transform = transform_of(vp)
    ends = transform.to_paper(cell.model(np.array([3.5, -3.5]), np.array([199.0, 199.0])))
    lines = [i.points for i in composed.paper_items if isinstance(i, Path) and len(i.points) == 2]
    assert any(
        abs(abs(float(line[1][0] - line[0][0])) - abs(float(ends[1][0] - ends[0][0]))) <= 1e-9
        and min(line[:, 0]) >= cell.rect[0]
        and max(line[:, 0]) <= cell.rect[0] + cell.rect[2]
        for line in lines
    )


# --- the server: the sweep cache, the snapshot and the handler, on Kralupy ----------------------------------


class SectionGround(Ground):
    """`test_corridor_sweep`'s analytic ground with the stack's `heights`, which `prepare` reads too."""

    def heights(self, e, n):
        return self.heights_and_source(e, n)[0]


def use_ground(monkeypatch, fn) -> None:
    """The project's terrain cache takes `fn` as its stack, as `test_corridor_sweep.use_ground` does."""

    async def ensure(session, project):
        cache = project.terrain_cache()
        cache.stack = SectionGround(fn)
        return cache

    monkeypatch.setattr(handlers, "_ensure_terrain", ensure)


async def _kralupy_sections(monkeypatch) -> tuple[Wire, str, float, float]:
    """Kralupy's double track with two regions and a 40 m transition between them, built at 20 m."""
    use_ground(monkeypatch, rolling)
    wire = Wire()
    reference = await kralupy_double_track(wire.ok)
    info = {a["alignment_id"]: a for a in (await wire.ok("project.get"))["alignments"]}[reference]
    start, end = info["station_start"], info["station_end"]
    (record,) = wire.project.design_entry(reference).section_regions
    region = {"section_ref": record.section, "bindings": dict(record.bindings)}
    middle = math.floor((start + end) / 2.0)
    first = {**region, "station_from": start, "station_to": float(middle)}
    second = {
        **region,
        "station_from": float(middle),
        "station_to": end,
        "parameter_overrides": {"formation_half_width": "4 m"},
        "transition_m": 40.0,
    }
    await wire.ok("section.assign", {"design_id": reference, "regions": [first, second]})
    await wire.ok("corridor.build", {"design_id": reference, "spacing_m": 20.0, "uniform": True})
    return wire, reference, start, end


async def _section_sheet(wire: Wire, viewport_dto: dict) -> str:
    set_id = (await wire.ok("sheet_set.create", {"name": "Sections"}))["sheet_set_id"]
    params = {"sheet_set_id": set_id, "title": "Sections", "template": "a1_landscape", "style": "neutral"}
    sheet_id = (await wire.ok("sheet.create", params))["sheet_id"]
    await wire.ok("viewport.add", {"sheet_id": sheet_id, "viewport": viewport_dto})
    return sheet_id


def _stations_dto(design_id: str, stations, *, scale_n: int, options=None) -> dict:
    return {
        "kind": "cross_section",
        "rect": [20, 70, 800, 500],
        "scale_n": scale_n,
        "target": {"kind": "stations", "alignment_id": design_id, "stations": list(stations)},
        "orientation": "along_alignment",
        "options": dict(options or {}),
    }


async def test_kralupy_cut_and_fill_on_50_stations_with_a_transition_equal_corridor_section(monkeypatch):
    wire, reference, start, end = await _kralupy_sections(monkeypatch)
    middle = math.floor((start + end) / 2.0)
    stations = sorted(
        {*np.linspace(start + 10.0, end - 10.0, 40).round(3).tolist(), *(middle + k * 4.0 for k in range(10))}
    )
    assert len(stations) == 50 and any(middle < s < middle + 40.0 for s in stations)
    sheet_id = await _section_sheet(wire, _stations_dto(reference, stations, scale_n=1000))
    terrain = await handlers._ensure_terrain(wire.session, wire.project)
    prepared = prepare(wire.project, sheet_id, terrain=terrain)
    composed = compose_sheet(prepared.view, prepared.sheet, prepared.definitions, load_font_metrics())
    vp = prepared.sheet.viewports[0]
    frame, _ = xs.section_frame(prepared.view, vp)
    transform = ViewTransform(frame, frame.scale_n, frame.rotation_rad, frame.model_origin)
    track, layout, issues = xs.cross_section_layout(
        prepared.view, vp, transform, prepared.definitions.style(prepared.sheet.style), load_font_metrics()
    )
    assert track is not None and layout is not None and not issues
    assert [c.station for c in layout.cells] == stations
    replies = {s: await wire.ok("corridor.section", {"design_id": reference, "station": s}) for s in stations}
    assert any(0.0 < r["transition"] < 1.0 for r in replies.values())
    assert any(r["cut_area"] > 1.0 for r in replies.values()) and any(
        r["fill_area"] > 1.0 for r in replies.values()
    )

    class Reply:
        def __init__(self, data):
            self.cut_area, self.fill_area = data["cut_area"], data["fill_area"]

    _assert_areas_equal(composed, layout, {s: Reply(r) for s, r in replies.items()})
    for cell in layout.cells:  # criterion 1 on the cached and evaluated sections alike
        reply = replies[cell.station]
        assert np.max(np.abs(cell.section.offset - np.array(reply["offset"]))) <= GEOMETRY_TOL_M
        assert np.max(np.abs(cell.section.height - np.array(reply["height"]))) <= GEOMETRY_TOL_M
    area = track.design.regions[0].section.areas[0]
    outlines = [
        i for i in composed.viewports[0].model_items if i.layer == "xsec.area" and f":{area.code}:" in i.key
    ]
    assert len(outlines) == len(stations)
    for item in outlines:
        cell = cell_of_key(layout, item.key)
        record = float(polygon_areas([cell.section], area.points, area.code)[0])
        assert abs(shoelace(item.points) - record) <= AREA_REL * record


async def test_the_snapshot_reads_the_current_sweep_and_none_once_it_is_stale(monkeypatch):
    wire, reference, start, _end = await _kralupy_sections(monkeypatch)
    sheet_id = await _section_sheet(wire, _stations_dto(reference, (start + 100.0,), scale_n=100))
    assert sections_on_sheet(wire.project, sheet_id)
    terrain = await handlers._ensure_terrain(wire.session, wire.project)
    track = prepare(wire.project, sheet_id, terrain=terrain).view.section_track(reference)
    assert track is not None and track.cached
    assert tuple(track.cached) == tuple(wire.project.corridors[reference].corridor.sections)
    assert track.lineage == wire.project.design_entry(reference).lineage
    wire.project.terrain = TerrainCache(fingerprint=wire.project.terrain.fingerprint)  # a new revision
    terrain = await handlers._ensure_terrain(wire.session, wire.project)
    stale = prepare(wire.project, sheet_id, terrain=terrain).view.section_track(reference)
    assert stale is not None and stale.cached == ()


async def test_structure_ends_on_kralupy_add_the_bridges_ends_exactly(monkeypatch):
    wire, reference, start, _end = await _kralupy_sections(monkeypatch)
    s0 = math.ceil(start)
    params = {
        "alignment_id": reference,
        "s_from": s0 + 500.0,
        "s_to": s0 + 600.0,
        "family": "bridge_beam_spans_max30",
    }
    await wire.ok("structure.place", params)
    target = {"kind": "alignment_range", "alignment_id": reference, "s_from": s0 + 400.0, "s_to": s0 + 700.0}
    dto = {
        "kind": "cross_section",
        "rect": [20, 70, 800, 500],
        "scale_n": 1000,
        "target": target,
        "orientation": "along_alignment",
        "options": {"spacing_m": 50, "include": "structure_ends"},
    }
    sheet_id = await _section_sheet(wire, dto)
    terrain = await handlers._ensure_terrain(wire.session, wire.project)
    prepared = prepare(wire.project, sheet_id, terrain=terrain)
    track = prepared.view.section_track(reference)
    assert track is not None and [(b.kind, b.station_from, b.station_to) for b in track.structures] == [
        ("bridge", s0 + 500.0, s0 + 600.0)
    ]
    stations, _issues = xs.viewport_stations(prepared.sheet.viewports[0], track, ())
    assert s0 + 500.0 in stations and s0 + 600.0 in stations
    composed = compose_sheet(prepared.view, prepared.sheet, prepared.definitions, load_font_metrics())
    flagged = [
        i for i in composed.paper_items if isinstance(i, Text) and (i.key or "").startswith("xsec_flag:")
    ]
    assert flagged and all(i.text.startswith("bridge ") for i in flagged)


async def test_drawing_compose_of_a_section_sheet_reads_the_terrain_and_composes(monkeypatch):
    wire, reference, start, _end = await _kralupy_sections(monkeypatch)
    sheet_id = await _section_sheet(
        wire, _stations_dto(reference, (start + 100.0, start + 200.0), scale_n=200)
    )
    reply, _blobs, _events = await wire.call("drawing.compose", {"sheet_id": sheet_id})
    assert reply.type == "res", reply.error
    keys = [issue["key"] for issue in reply.result["issues"]]
    assert "drawing.sections_unavailable" not in keys and "drawing.section_missing" not in keys


async def test_an_a1_sheet_of_20_sections_at_1_100_composes_within_1_s_with_the_sweep_cached(monkeypatch):
    wire, reference, start, _end = await _kralupy_sections(monkeypatch)
    cached = wire.project.corridors[reference].corridor.sections
    stations = [float(s.station) for s in cached[5:25]]
    options = {"cell_mm": "195,100", "side_m": "10,10"}
    sheet_id = await _section_sheet(wire, _stations_dto(reference, stations, scale_n=100, options=options))
    terrain = await handlers._ensure_terrain(wire.session, wire.project)
    fonts = load_font_metrics()
    samples: list[float] = []
    composed = None
    with measuring():
        for _ in range(5):
            began = time.perf_counter()
            prepared = prepare(wire.project, sheet_id, terrain=terrain)
            composed = compose_sheet(prepared.view, prepared.sheet, prepared.definitions, fonts)
            samples.append((time.perf_counter() - began) * 1000.0)
    assert composed is not None
    track = prepared.view.section_track(reference)
    assert track is not None
    assert all(a is b for a, b in zip(xs.sections_at(track, stations), cached[5:25], strict=True))
    titles = [
        i for i in composed.paper_items if isinstance(i, Text) and (i.key or "").startswith("xsec_title:")
    ]
    assert len(titles) == 20 and not [i for i in composed.issues if i.key == "drawing.sections_overflow"]
    assert_median_within_budget(
        samples, BUDGET_MS, "an A1 sheet of 20 sections at 1:100 (prepare and compose)"
    )
