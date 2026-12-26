"""T-217: the longitudinal profile view. The model frame and the paper scales (criteria 1 and 2), the VPI and
grade labels (3), cut and fill (5), structures (6), the datum and the overflows (8), the grid, the options,
dimensions, the server's snapshot members, and the budget of an A1 profile (9). The bands are in
`test_drafting_bands.py` and the continuation across sheets in `test_drafting_profile_continuation.py`."""

from __future__ import annotations

import math
import time
from dataclasses import replace

import numpy as np
import pytest

from coypu_design.alignment.alignment_design import VPI, ChainageBreak
from coypu_design.earthworks import section_line, station_grid
from coypu_drafting.annotate.chainage import chainage_stations
from coypu_drafting.compose import compose_sheet
from coypu_drafting.formats import style_label
from coypu_drafting.model import Dimension, Symbol, Text, TrackPoint
from coypu_drafting.text import text_box
from coypu_drafting.view import ProfileStructure, SetLayout
from coypu_drafting.views.profile import (
    auto_datum,
    auto_height_step,
    cut_fill_regions,
    profile_options,
    tangent_and_ordinate,
    true_area,
    vpi_curve,
)
from coypu_server.drawing_context import SnapshotView, plan_on_sheet, prepare
from drafting_support import definitions, metrics, sheet, titled
from fixtures.synthetic.placement import bend_session
from profile_support import (
    LINEAGE,
    RECT,
    TRACK,
    VPIS,
    ProfileView,
    compose_one,
    holed_ground,
    issue_keys,
    label_text,
    model_paths,
    neutral_style,
    profile_design,
    profile_vp,
    texts,
    track_of,
    transform_of,
    wavy_ground,
)
from test_document_edits import Wire
from timing_budget import assert_median_within_budget, measuring

EXAGGERATION = 10.0  # 1:1000 over 1:100
BUDGET_MS = 1000.0


@pytest.fixture(scope="module")
def evaluation():
    return profile_design()[1]


def _label(key: str, values: dict) -> str:
    style = neutral_style()
    return style_label(style.labels, key, values, style.number_formats)


def _design_datum(composed, s_from: float, evaluation) -> float:
    (line,) = model_paths(composed, "profile.design")
    station = float(line.points[0, 0]) + s_from
    height = float(evaluation.alignment.vertical.elevation(np.array([station]))[0])
    return height - float(line.points[0, 1]) / EXAGGERATION


# --- criteria 1 and 2: the model frame and the paper ------------------------------------------------------


def test_the_design_line_is_the_kernel_height_in_the_model_frame_within_a_nanometre(evaluation):
    composed = compose_one(
        ProfileView(evaluation), profile_vp(s_from=100.0, s_to=800.0, options={"datum_m": 190})
    )
    (line,) = model_paths(composed, "profile.design")
    vertical = evaluation.alignment.vertical
    stations = line.points[:, 0] + 100.0
    assert len(stations) >= 20
    assert np.max(np.abs(line.points[:, 1] - (vertical.elevation(stations) - 190.0) * EXAGGERATION)) <= 1e-9
    for key in vertical.key_stations():
        if 100.0 <= key <= 800.0:
            assert np.min(np.abs(line.points[:, 0] - (key - 100.0))) <= 1e-9, key
    assert abs(line.points[0, 0]) <= 1e-9 and abs(line.points[-1, 0] - 700.0) <= 1e-9


def test_at_100_stations_the_design_line_lies_within_1_mm_of_true_height(evaluation):
    composed = compose_one(
        ProfileView(evaluation), profile_vp(s_from=100.0, s_to=800.0, options={"datum_m": 190})
    )
    (line,) = model_paths(composed, "profile.design")
    probe = np.linspace(100.0, 800.0, 100)
    drawn = np.interp(probe - 100.0, line.points[:, 0], line.points[:, 1]) / EXAGGERATION + 190.0
    true = evaluation.alignment.vertical.elevation(probe)
    assert np.max(np.abs(drawn - true)) <= 0.001 + 1e-12


def test_100_m_of_station_spans_100_mm_and_1_m_of_height_10_mm_from_the_areas_bottom_left(evaluation):
    composed = compose_one(ProfileView(evaluation), profile_vp(options={"datum_m": 190}))
    transform = transform_of(composed)
    frame = composed.viewports[0].frame
    origin = transform.to_paper(np.array([0.0, 0.0]))
    along = transform.to_paper(np.array([100.0, 0.0])) - origin
    up = transform.to_paper(np.array([0.0, 1.0 * EXAGGERATION])) - origin
    assert abs(along[0] - 100.0) <= 1e-9 and abs(along[1]) <= 1e-9
    assert abs(up[1] - 10.0) <= 1e-9 and abs(up[0]) <= 1e-9
    assert abs(origin[0] - frame.rect[0]) <= 1e-9 and abs(origin[1] - frame.rect[1]) <= 1e-9
    assert frame.rotation_rad == 0.0 and frame.space == "local"


def test_the_frame_is_the_profile_area_right_of_the_header_and_above_the_bands():
    composed = compose_one(ProfileView(profile_design()[1]), profile_vp())
    x, y, width, height = RECT
    bands = sum(neutral_style().profile.band_heights_mm.values())
    assert composed.viewports[0].frame.rect == pytest.approx(
        (x + 40.0, y + bands, width - 40.0, height - bands)
    )


# --- criterion 3: the VPIs ---------------------------------------------------------------------------------


def test_a_vpi_curves_tangent_and_ordinate_are_the_analytic_values(evaluation):
    bands = ProfileView(evaluation).profile_bands(TRACK, 0.0, 3000.0)
    assert bands is not None
    vpis = evaluation.design.vpis
    checked = 0
    for before, vpi, after in zip(vpis[:-2], vpis[1:-1], vpis[2:], strict=True):
        g1 = (vpi.height - before.height) / (vpi.station - before.station)
        g2 = (after.height - vpi.height) / (after.station - vpi.station)
        row = vpi_curve(bands.vertical, vpi.station)
        assert row is not None and row.radius == pytest.approx(vpi.radius)
        tangent, ordinate = tangent_and_ordinate(row)
        expected = vpi.radius * abs(g2 - g1) / 2.0
        assert abs(tangent - expected) <= 1e-9
        assert abs(ordinate - expected * expected / (2.0 * vpi.radius)) <= 1e-9
        checked += 1
    assert checked == 3


def test_a_vpi_label_prints_the_vpis_height_and_its_curves_t_and_f(evaluation):
    composed = compose_one(ProfileView(evaluation), profile_vp())
    g1, g2, radius = 5.0 / 500.0, -7.0 / 700.0, 8000.0
    tangent = radius * abs(g2 - g1) / 2.0
    values = {
        "station": 500.0,
        "height": 205.0,
        "radius": radius,
        "tangent": tangent,
        "ordinate": tangent * tangent / (2.0 * radius),
    }
    assert label_text(composed, "vpi:p1:500000") == _label("label.vpi", values)
    assert "H = 205.00" in _label("label.vpi", values) and "T = 80.00" in _label("label.vpi", values)
    assert label_text(composed, "vpi:p1:0") == _label("label.vpi_plain", {"station": 0.0, "height": 200.0})


def test_the_points_a_derivation_set_are_not_labelled():
    vpis = tuple(replace(vpi, derived=vpi.station == 1200.0) for vpi in VPIS)
    composed = compose_one(ProfileView(profile_design(vpis=vpis)[1]), profile_vp())
    keys = {str(getattr(item, "key", "")) for item in composed.paper_items}
    assert not any(key.startswith("vpi:p1:1200000") for key in keys)
    assert {"vpi:p1:0", "vpi:p1:500000"} <= keys, "the designer's points keep their labels"


@pytest.mark.parametrize("derived", [False, True])
def test_the_short_pieces_a_derivation_made_are_no_missing_labels(derived):
    added = [VPI(300.0 + 6.0 * i, 200.0 + 0.001 * i * i, 400.0, derived=derived) for i in range(8)]
    vpis = (VPI(0.0, 200.0), *added, VPI(3000.0, 200.0))
    composed = compose_one(ProfileView(profile_design(vpis=vpis)[1]), profile_vp())
    assert bool(composed.unplaced) is not derived


def test_a_vpi_label_stands_upright_above_the_design_line_on_a_vertical_leader(evaluation):
    composed = compose_one(ProfileView(evaluation), profile_vp())
    (label,) = texts(composed, "vpi:p1:500000")
    assert label.label_anchor is not None
    assert abs(label.rotation_rad - math.pi / 2.0) <= 1e-12
    box = np.array(text_box(label, metrics()))
    anchor = np.array(label.label_anchor)
    assert box[:, 1].min() >= anchor[1] + 3.0 - 1e-9
    (leader,) = [
        item for item in composed.paper_items if getattr(item, "key", None) == "vpi:p1:500000:leader"
    ]
    assert abs(leader.points[0, 0] - leader.points[-1, 0]) <= 1e-9


def test_the_datum_names_the_projects_height_system(evaluation, monkeypatch):
    fields = {"project.name": "Synthetic project", "project.height_system": "Bpv"}
    monkeypatch.setattr(ProfileView, "project_fields", lambda _self: fields)
    composed = compose_one(ProfileView(evaluation), profile_vp(options={"datum_m": 190}))
    assert label_text(composed, "datum:p1") == _label("label.datum", {"datum": 190.0})
    assert label_text(composed, "height_system:p1") == "Bpv"


def test_every_vpi_in_range_has_a_marker_at_its_station_and_height(evaluation):
    composed = compose_one(ProfileView(evaluation), profile_vp(options={"datum_m": 190}))
    transform = transform_of(composed)
    # The legend's sample of the marker (T-258) is on the legend layer, not the profile's.
    markers = [
        item
        for item in composed.paper_items
        if isinstance(item, Symbol) and item.name == "vpi" and item.layer != "legend"
    ]
    assert len(markers) == 2
    for marker, vpi in zip(markers, evaluation.design.vpis[:2], strict=True):
        expected = transform.to_paper(np.array([vpi.station, (vpi.height - 190.0) * EXAGGERATION]))
        assert np.allclose(marker.at, expected, atol=1e-9, rtol=0.0)


def test_a_grade_label_reads_its_grade_and_length_turned_with_the_exaggerated_slope(evaluation):
    composed = compose_one(ProfileView(evaluation), profile_vp())
    (label,) = texts(composed, "grade:p1:0")
    assert label.text == _label("label.grade", {"grade": 10.0, "length": 420.0})
    slope = math.atan(0.010 * EXAGGERATION)
    assert abs(math.sin(label.rotation_rad - slope)) <= 1e-9


def test_the_tangent_polygon_runs_through_the_vpis_in_the_dashed_line_type(evaluation):
    composed = compose_one(
        ProfileView(evaluation), profile_vp(s_from=0.0, s_to=700.0, options={"datum_m": 190})
    )
    (polygon,) = model_paths(composed, "profile.tangent")
    expected = np.array([[0.0, 100.0], [500.0, 150.0], [700.0, 150.0 - 200.0 * 0.1]])
    assert np.allclose(polygon.points, expected, atol=1e-9, rtol=0.0)
    style = neutral_style()
    assert style.layer("profile.tangent").pen.linetype is not None


# --- criterion 5: cut and fill -----------------------------------------------------------------------------


def _expected_areas(stations, ground, design) -> tuple[float, float]:
    """∫max(ground − design, 0) ds and ∫max(design − ground, 0) ds, both lines linear between samples."""
    cut = fill = 0.0
    for i in range(len(stations) - 1):
        length = stations[i + 1] - stations[i]
        a, b = ground[i] - design[i], ground[i + 1] - design[i + 1]
        if a >= 0.0 and b >= 0.0:
            cut += (a + b) / 2.0 * length
        elif a <= 0.0 and b <= 0.0:
            fill -= (a + b) / 2.0 * length
        else:
            t = a / (a - b)
            first, second = a * t * length / 2.0, b * (1.0 - t) * length / 2.0
            cut += max(first, 0.0) + max(second, 0.0)
            fill -= min(first, 0.0) + min(second, 0.0)
    return cut, fill


def _area(paths) -> float:
    total = 0.0
    for path in paths:
        x, y = path.points[:, 0], path.points[:, 1]
        total += abs(float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))) / 2.0
    return total


def test_the_cut_and_fill_areas_in_true_metres_are_the_integrals_over_the_same_samples(evaluation):
    s_from, s_to = 100.0, 800.0
    composed = compose_one(ProfileView(evaluation), profile_vp(s_from=s_from, s_to=s_to))
    stations = station_grid(s_from, s_to, 1.0)
    e, n, _ae, _an, design = section_line(evaluation.alignment, stations)
    ground = wavy_ground(e, n)[0]
    cut_expected, fill_expected = _expected_areas(stations, ground, design)
    cut, fill = model_paths(composed, "profile.cut"), model_paths(composed, "profile.fill")
    assert cut and fill and cut_expected > 100.0 and fill_expected > 100.0
    cut_area = sum(true_area(path.points, EXAGGERATION) for path in cut)
    fill_area = sum(true_area(path.points, EXAGGERATION) for path in fill)
    assert abs(cut_area - cut_expected) <= 1e-9 * cut_expected
    assert abs(fill_area - fill_expected) <= 1e-9 * fill_expected
    assert abs(_area(cut) / EXAGGERATION - cut_expected) <= 1e-9 * cut_expected
    assert all(path.fill is not None and path.fill.hatch is not None for path in cut + fill)
    assert {path.fill.hatch.name for path in cut} == {"cut"} and {path.fill.hatch.name for path in fill} == {
        "fill"
    }


def test_cut_and_fill_boundaries_meet_at_the_crossings_where_ground_equals_design():
    stations = np.array([0.0, 10.0, 20.0, 30.0])
    design = np.array([100.0, 100.0, 100.0, 100.0])
    ground = np.array([101.0, 99.0, 99.5, 102.0])
    cut, fill = cut_fill_regions(stations, ground, design)
    assert len(cut) == 2 and len(fill) == 1
    first_crossing, second_crossing = 5.0, 20.0 + 10.0 * 0.5 / 2.5
    for ring in (cut[0], fill[0]):
        at = ring[np.abs(ring[:, 0] - first_crossing) <= 1e-12]
        assert len(at) == 2 and np.allclose(at[:, 1], 100.0, atol=1e-12)
    for ring in (fill[0], cut[1]):
        at = ring[np.abs(ring[:, 0] - second_crossing) <= 1e-12]
        assert len(at) == 2 and np.allclose(at[:, 1], 100.0, atol=1e-12)
    cut_area = sum(true_area(ring, 1.0) for ring in cut)
    assert abs(cut_area - _expected_areas(stations, ground, design)[0]) <= 1e-12


def test_in_a_composition_each_crossing_is_one_vertex_of_a_cut_and_a_fill_region(evaluation):
    composed = compose_one(
        ProfileView(evaluation), profile_vp(s_from=100.0, s_to=800.0, options={"datum_m": 190})
    )
    cut, fill = model_paths(composed, "profile.cut"), model_paths(composed, "profile.fill")

    def ends(paths) -> set[float]:
        return {
            round(float(x), 6) for path in paths for x in (path.points[:, 0].min(), path.points[:, 0].max())
        }

    shared = (ends(cut) & ends(fill)) - {0.0, 700.0}
    assert len(shared) >= 2
    for path in cut + fill:
        for x in (path.points[:, 0].min(), path.points[:, 0].max()):
            if round(float(x), 6) in shared:
                at = path.points[np.abs(path.points[:, 0] - x) <= 1e-9]
                assert np.ptp(at[:, 1]) <= 1e-9


def test_the_ground_is_broken_where_there_is_no_ground(evaluation):
    composed = compose_one(
        ProfileView(evaluation, heights=holed_ground), profile_vp(s_from=600.0, s_to=900.0)
    )
    lines = model_paths(composed, "profile.ground")
    assert len(lines) == 2
    for line in lines:
        stations = line.points[:, 0] + 600.0
        assert not np.any((stations > 680.0 + 1e-6) & (stations < 760.0 - 1e-6))
    assert np.all(np.diff(line.points[:, 0]) <= 1.0 + 1e-9)


def test_without_ground_there_is_no_ground_line_and_no_cut_or_fill(evaluation):
    composed = compose_one(ProfileView(evaluation, heights=None), profile_vp())
    for layer in ("profile.ground", "profile.cut", "profile.fill"):
        assert model_paths(composed, layer) == []
    assert len(model_paths(composed, "profile.design")) == 1


# --- criterion 6: structures -------------------------------------------------------------------------------


def _bridge(evaluation, s0: float = 300.0, s1: float = 362.5) -> ProfileStructure:
    stations = np.linspace(s0, s1, 9)
    soffit = evaluation.alignment.vertical.elevation(stations) - 1.5
    return ProfileStructure(
        id="br1",
        lineage="lin-br1",
        status="new",
        stage=None,
        kind="bridge",
        name="B1",
        s0=s0,
        s1=s1,
        line=np.column_stack([stations, soffit]),
    )


def _tunnel(evaluation) -> ProfileStructure:
    stations = np.linspace(520.0, 640.0, 13)
    crown = evaluation.alignment.vertical.elevation(stations) + 7.0
    return ProfileStructure(
        id="tu1",
        lineage="lin-tu1",
        status="new",
        stage=None,
        kind="tunnel",
        name="T1",
        s0=520.0,
        s1=640.0,
        line=np.column_stack([stations, crown]),
    )


def test_a_bridges_span_ends_lie_at_its_s0_and_s1_from_soffit_to_design(evaluation):
    s_from = 100.0
    view = ProfileView(evaluation, structures=(_bridge(evaluation),))
    composed = compose_one(view, profile_vp(s_from=s_from, s_to=800.0, options={"datum_m": 190}))
    paths = {path.key: path for path in model_paths(composed, "profile.structure")}
    vertical = evaluation.alignment.vertical
    for name, station in (("end0", 300.0), ("end1", 362.5)):
        (end,) = [path for key, path in paths.items() if key.endswith(f"br1:{name}:100000:800000")]
        assert np.max(np.abs(end.points[:, 0] - (station - s_from))) <= 1e-9
        top = (float(vertical.elevation(np.array([station]))[0]) - 190.0) * EXAGGERATION
        assert abs(end.points[1, 1] - top) <= 1e-9
        assert abs(end.points[0, 1] - (top - 1.5 * EXAGGERATION)) <= 1e-9
    (deck,) = [path for key, path in paths.items() if ":br1:deck:" in key]
    assert abs(deck.points[0, 0] - 200.0) <= 1e-9 and abs(deck.points[-1, 0] - 262.5) <= 1e-9
    text = label_text(composed, "structure:p1:br1")
    values = {"kind": _label("structure.bridge", {}), "name": "B1", "from": 300.0, "to": 362.5}
    assert text == _label("label.structure", values)


def test_a_tunnel_is_its_closed_outline_in_the_dashed_line_type(evaluation):
    view = ProfileView(evaluation, structures=(_tunnel(evaluation),))
    composed = compose_one(view, profile_vp())
    (outline,) = model_paths(composed, "profile.structure")
    assert outline.closed and outline.pen is not None and outline.pen.linetype is not None
    assert outline.points[:, 0].min() == pytest.approx(520.0, abs=1e-9)
    assert outline.points[:, 0].max() == pytest.approx(640.0, abs=1e-9)
    assert label_text(composed, "structure:p1:tu1") is not None


def test_a_bridge_cut_by_the_range_keeps_only_the_end_inside_it(evaluation):
    view = ProfileView(evaluation, structures=(_bridge(evaluation, 650.0, 750.0),))
    composed = compose_one(view, profile_vp(s_from=0.0, s_to=700.0))
    keys = [path.key for path in model_paths(composed, "profile.structure")]
    assert any(":br1:end0:" in key for key in keys) and not any(":br1:end1:" in key for key in keys)


# --- criterion 8: the datum and the overflows --------------------------------------------------------------


def test_the_automatic_datum_is_a_whole_metre_at_least_2_m_below_the_lowest_height(evaluation):
    composed = compose_one(ProfileView(evaluation), profile_vp(s_from=100.0, s_to=800.0))
    datum = _design_datum(composed, 100.0, evaluation)
    stations = station_grid(100.0, 800.0, 1.0)
    e, n, _ae, _an, design = section_line(evaluation.alignment, stations)
    lowest = min(float(design.min()), float(wavy_ground(e, n)[0].min()))
    assert abs(datum - round(datum)) <= 1e-9
    assert lowest - 3.0 < datum <= lowest - 2.0
    assert label_text(composed, "datum:p1") == _label("label.datum", {"datum": round(datum)})


def test_from_1_to_500_the_automatic_datum_is_a_multiple_of_5_m():
    assert auto_datum(203.7, 500) == 200.0
    assert auto_datum(201.9, 500) == 195.0
    assert auto_datum(201.9, 499) == 199.0
    assert auto_datum(202.0, 100) == 200.0


def test_heights_above_the_area_give_the_overflow_issue_and_are_still_drawn(evaluation):
    x, y, width, _height = RECT
    viewport = profile_vp(rect=(x, y, width, 136.0), options={"datum_m": 199})
    composed = compose_one(ProfileView(evaluation, heights=None), viewport)
    (issue,) = [issue for issue in composed.issues if issue.key == "drawing.profile_overflow"]
    assert issue.args["top"] == pytest.approx(202.0) and issue.args["height"] == pytest.approx(
        204.6, abs=1e-9
    )
    (line,) = model_paths(composed, "profile.design")
    assert line.points[:, 1].max() == pytest.approx(5.6 * EXAGGERATION, abs=1e-9)


def test_a_range_wider_than_the_area_gives_the_viewport_overflow_with_fits_to(evaluation):
    composed = compose_one(ProfileView(evaluation), profile_vp(s_from=0.0, s_to=1000.0))
    (issue,) = [issue for issue in composed.issues if issue.key == "drawing.viewport_overflow"]
    assert issue.args["fits_to"] == pytest.approx(760.0)
    (line,) = model_paths(composed, "profile.design")
    assert line.points[-1, 0] == pytest.approx(1000.0)


def test_bands_taller_than_the_frame_are_dropped_and_reported(evaluation):
    x, y, width, _height = RECT
    composed = compose_one(ProfileView(evaluation), profile_vp(rect=(x, y, width, 110.0)))
    assert "drawing.profile_bands_dropped" in issue_keys(composed)
    assert composed.viewports[0].frame.rect[3] == pytest.approx(110.0)
    assert texts(composed, "band:") == []


def test_a_profile_of_an_unknown_alignment_is_reported_and_draws_nothing(evaluation):
    composed = compose_one(ProfileView(evaluation), profile_vp(track_id="other"))
    assert "drawing.profile_target" in issue_keys(composed)
    assert composed.viewports[0].model_items == ()


# --- the grid and the options ------------------------------------------------------------------------------


def test_the_height_step_is_the_smallest_of_1_2_5_10_m_lines_10_mm_apart():
    assert [auto_height_step(n) for n in (100, 150, 200, 400, 500, 1000, 2000, 5000)] == [
        1.0,
        2.0,
        2.0,
        5.0,
        5.0,
        10.0,
        20.0,
        50.0,
    ]


def test_vertical_grid_lines_stand_at_displayed_chainage_multiples_across_a_break():
    breaks = (ChainageBreak(250.0, 250.0, 1230.0),)
    design, evaluation = profile_design(breaks=breaks)
    composed = compose_one(
        ProfileView(evaluation), profile_vp(s_from=0.0, s_to=700.0, options={"datum_m": 190})
    )
    vertical = [path for path in model_paths(composed, "profile.grid") if ":s" in (path.key or "")]
    xs = sorted(float(path.points[0, 0]) for path in vertical)
    expected = sorted(float(s) for s in chainage_stations(0.0, 700.0, 100.0, breaks))
    assert np.allclose(xs, expected, atol=1e-9) and 320.0 in [round(x, 6) for x in xs]


def test_horizontal_grid_lines_stand_every_height_step_from_the_datum(evaluation):
    composed = compose_one(ProfileView(evaluation), profile_vp(options={"datum_m": 190}))
    horizontal = [path for path in model_paths(composed, "profile.grid") if ":h" in (path.key or "")]
    heights = sorted(float(path.points[0, 1]) / EXAGGERATION + 190.0 for path in horizontal)
    assert heights == pytest.approx([190.0 + k for k in range(len(heights))], abs=1e-9)
    assert len(heights) == 33  # 324 mm of area at 10 mm per metre
    scale = {text.text for text in texts(composed, "height_scale:p1:")}
    assert {_label("label.height", {"height": 190.0 + k}) for k in range(33)} == scale


def test_options_choose_the_bands_the_header_the_grid_and_the_datum():
    viewport = profile_vp(
        options={
            "bands": "design, stations, nonsense",
            "header_mm": 20,
            "grid.major_m": 50,
            "datum_m": "auto",
        }
    )
    options = profile_options(viewport)
    assert options.bands == ("design", "stations")
    assert options.header_mm == 20.0 and options.major_m == 50.0 and options.datum_m is None
    nested = profile_options(
        profile_vp(options={"grid": {"major_m": 25, "height_step_m": 2}, "ground": False})
    )
    assert nested.major_m == 25.0 and nested.height_step_m == 2.0 and nested.ground is False
    assert profile_options(profile_vp()).bands[0] == "stations"


def test_the_layers_of_the_profile_are_in_the_style_and_the_design_is_protected():
    style = neutral_style()
    for name in ("grid", "cut", "fill", "ground", "tangent", "structure", "design", "band"):
        assert style.has_layer(f"profile.{name}")
    assert style.layer("profile.design").protect


def test_a_model_items_key_names_its_layer_the_lineage_a_code_and_the_range_in_mm(evaluation):
    composed = compose_one(ProfileView(evaluation), profile_vp(s_from=100.0, s_to=800.0))
    (line,) = model_paths(composed, "profile.design")
    assert line.key == f"profile.design:{LINEAGE}:line:100000:800000"


def test_a_profile_in_the_czech_style_composes_with_its_titles(evaluation):
    the_sheet = replace(titled(sheet(viewports=(profile_vp(),))), style=definitions().builtin["neutral_cs"])
    composed = compose_sheet(ProfileView(evaluation), the_sheet, definitions(), metrics())
    assert label_text(composed, "band:stations:title") == "Staničení"
    assert not [key for key in issue_keys(composed) if key != "drawing.viewport_overflow"]


# --- dimensions --------------------------------------------------------------------------------------------


def test_a_vertical_dimension_between_track_points_measures_true_height(evaluation):
    dimension = Dimension(
        id="d1",
        kind="linear_vertical",
        points=(TrackPoint(TRACK, 500.0, 0.0, None), TrackPoint(TRACK, 500.0, 0.0, 196.5)),
        offset_mm=5.0,
    )
    composed = compose_one(ProfileView(evaluation), profile_vp(dimensions=(dimension,)))
    assert not [issue for issue in composed.issues if issue.key.startswith("drawing.dimension")]
    found = [
        item.text for item in composed.paper_items if isinstance(item, Text) and "d1" in (item.key or "")
    ]
    found += [item.text for item in composed.unplaced if "d1" in (item.key or "")]
    design_height = float(evaluation.alignment.vertical.elevation(np.array([500.0]))[0])
    assert abs(design_height - 196.5 - 8.1) <= 1e-9 and found == ["8.100"]


# --- the server's snapshot ---------------------------------------------------------------------------------


async def test_the_servers_snapshot_gives_a_profile_its_track_bands_and_bridge():
    session, design_id = await bend_session()
    wire = Wire(session.project)
    await wire.ok(
        "structure.place",
        {"alignment_id": design_id, "s_from": 600.0, "s_to": 700.0, "family": "bridge_beam_spans_max30"},
    )
    set_id = (await wire.ok("sheet_set.create", {"name": "Set A"}))["sheet_set_id"]
    sheet_id = (
        await wire.ok(
            "sheet.create",
            {"sheet_set_id": set_id, "title": "Profile", "template": "a1_landscape", "style": "neutral"},
        )
    )["sheet_id"]
    target = {"kind": "alignment_range", "alignment_id": design_id, "s_from": 0.0, "s_to": 700.0}
    viewport = {"kind": "profile", "rect": list(RECT), "scale_n": 1000, "vertical_n": 100, "target": target}
    await wire.ok("viewport.add", {"sheet_id": sheet_id, "viewport": viewport})
    assert plan_on_sheet(wire.project, sheet_id)
    prepared = prepare(wire.project, sheet_id)
    view = prepared.view
    assert view.profile_track(design_id) is not None and view.profile_track("nothing") is None
    bands = view.profile_bands(design_id, 0.0, 700.0)
    assert bands is not None and bands.ticks and all(tick.ground_height is None for tick in bands.ticks)
    assert view.profile_ground(design_id, np.array([0.0, 1.0])) is None
    (bridge,) = view.profile_structures(design_id)
    assert (bridge.kind, bridge.s0, bridge.s1) == ("bridge", 600.0, 700.0)
    assert bridge.line[0, 0] == pytest.approx(600.0) and bridge.line[-1, 0] == pytest.approx(700.0)
    composed = compose_sheet(view, prepared.sheet, definitions(), metrics())
    layers = {item.layer for item in composed.viewports[0].model_items}
    assert {"profile.design", "profile.tangent", "profile.structure", "profile.grid"} <= layers


def test_the_servers_profile_ground_is_the_terrain_under_the_centreline(evaluation):
    layout = SetLayout(sheet_set_id="set1", name="Set", fields={}, sheets=())
    view = SnapshotView("P", "V", layout, {}, tracks=(track_of(evaluation),), ground=wavy_ground)
    stations = np.array([0.0, 250.0, 1700.0])
    e, n, _ae, _an, _rail = section_line(evaluation.alignment, stations)
    assert np.array_equal(view.profile_ground(TRACK, stations), wavy_ground(e, n)[0])
    bands = view.profile_bands(TRACK, 0.0, 700.0)
    assert bands is not None and all(tick.ground_height is not None for tick in bands.ticks)
    assert view.profile_bands(TRACK, 700.0, 0.0) is None


# --- criterion 9: the budget -------------------------------------------------------------------------------


def _budget_scene(evaluation):
    """1 km at 1:1000 / 1:100 with the seven bands, the ground, cut and fill and a bridge, on an A1. 1000 mm
    of station is wider than an A1's drawing area, so the viewport spans the whole area and reports the
    overflow."""
    view = ProfileView(evaluation, structures=(_bridge(evaluation, 1300.0, 1360.0),))
    viewport = profile_vp(s_from=1000.0, s_to=2000.0, rect=(20.0, 145.0, 811.0, 439.0))
    return view, sheet(viewports=(viewport,))


def test_a_1_km_profile_with_seven_bands_on_an_a1_composes_within_the_budget(evaluation):
    view, the_sheet = _budget_scene(evaluation)
    compose_sheet(view, the_sheet, definitions(), metrics())
    samples: list[float] = []
    composed = None
    with measuring():
        for _ in range(5):
            started = time.perf_counter()
            composed = compose_sheet(view, the_sheet, definitions(), metrics())
            samples.append((time.perf_counter() - started) * 1000.0)
    assert composed is not None
    layers = {item.layer for item in composed.viewports[0].model_items}
    assert {"profile.design", "profile.ground", "profile.cut", "profile.fill", "profile.structure"} <= layers
    rows = {(text.key or "").split(":")[1] for text in texts(composed, "band:")}
    assert set(neutral_style().profile.band_heights_mm) <= rows
    print(f"profile A1 1 km: median {sorted(samples)[len(samples) // 2]:.1f} ms of {samples}")
    assert_median_within_budget(
        samples, BUDGET_MS, "a 1 km profile at 1:1000/1:100 with seven bands on an A1"
    )


def test_vpis_with_no_curve_are_plain_labels():
    vpis = (VPI(0.0, 200.0), VPI(400.0, 204.0), VPI(1000.0, 200.0))
    _design, evaluation = profile_design(vpis=vpis)
    composed = compose_one(ProfileView(evaluation), profile_vp())
    assert label_text(composed, "vpi:p1:400000") == _label(
        "label.vpi_plain", {"station": 400.0, "height": 204.0}
    )
