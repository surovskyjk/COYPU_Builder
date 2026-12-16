"""T-216 B, the dimension engine (contract B14; criterion 16): values are measured in model metres, anchors
resolve against the current document, and a lost anchor gives an issue and no geometry."""

from __future__ import annotations

import math

import numpy as np
import pytest

from annotation_support import (
    AnnotationView,
    bend_design,
    compose,
    neutral_style,
    one_sheet,
    plan_track,
    plan_vp,
)
from coypu_drafting.annotate.dimensions import DimensionEngine, plan_resolver, profile_point, section_point
from coypu_drafting.formats import format_chainage
from coypu_drafting.model import Angle, Dimension, Path, Text, TrackPoint, ViewportFrame, WorldBox, WorldPoint
from coypu_drafting.transform import ViewTransform
from coypu_kernel.lrs import to_xyz
from drafting_support import metrics

E0, N0 = 1000.0, 2000.0
DISTANCE = 123.456


def _transform(scale_n: int = 1000, theta_deg: float = 0.0) -> ViewTransform:
    frame = ViewportFrame(
        viewport_id="v1",
        kind="plan",
        rect=(20.0, 150.0, 800.0, 430.0),
        scale_n=scale_n,
        vertical_n=None,
        model_origin=(E0 + 50.0, N0 + 20.0),
        rotation_rad=math.radians(theta_deg),
        space="crs",
    )
    return ViewTransform(frame, frame.scale_n, frame.rotation_rad, frame.model_origin)


@pytest.fixture(scope="module")
def bend():
    _design, evaluation = bend_design(origin=(E0, N0), radius=400.0, transition_m=60.0)
    return evaluation


def _engine(evaluation, *, scale_n: int = 1000, theta_deg: float = 0.0, tracks=None) -> DimensionEngine:
    alignments = {"trk": evaluation.alignment} if tracks is None else tracks
    return DimensionEngine(
        _transform(scale_n, theta_deg),
        neutral_style(),
        metrics(),
        "v1",
        plan_resolver(alignments),
        tracks=alignments,
    )


def _aligned(offset_mm: float = 8.0, text: str | None = None) -> Dimension:
    angle = math.radians(20.0)
    return Dimension(
        id="d1",
        kind="linear_aligned",
        points=(
            WorldPoint(E0, N0),
            WorldPoint(E0 + DISTANCE * math.cos(angle), N0 + DISTANCE * math.sin(angle)),
        ),
        offset_mm=offset_mm,
        text=text,
    )


def _dimension_line(annotation, transform, dimension) -> np.ndarray:
    """The dimension line: the path between q1 and q2 of contract B14, found by its ends."""
    resolve = plan_resolver({})
    p1 = transform.to_paper(resolve(dimension.points[0]))
    p2 = transform.to_paper(resolve(dimension.points[1]))
    u = (p2 - p1) / np.hypot(*(p2 - p1))
    n = np.array([-u[1], u[0]])
    q1 = p1 + dimension.offset_mm * n
    q2 = p2 + (dimension.offset_mm - float((p2 - p1) @ n)) * n
    for item in annotation.paper_items:
        if isinstance(item, Path) and len(item.points) == 2:
            if np.max(np.abs(item.points - np.array([q1, q2]))) <= 1e-9:
                return item.points
    raise AssertionError("no dimension line between q1 and q2")


@pytest.mark.parametrize("scale_n", [1000, 500])
def test_an_aligned_dimension_of_123_456_m_reads_123_456_and_is_l_1000_over_n_long(bend, scale_n):
    engine = _engine(bend, scale_n=scale_n)
    dimension = _aligned()
    measured = engine.measure(dimension)
    assert abs(measured.value - DISTANCE) <= 1e-9
    annotation = engine.annotate([dimension])
    assert not annotation.issues
    texts = [item.text for item in annotation.paper_items if isinstance(item, Text)]
    assert texts == ["123.456"]
    line = _dimension_line(annotation, engine.transform, dimension)
    assert abs(float(np.hypot(*(line[1] - line[0]))) - DISTANCE * 1000.0 / scale_n) <= 1e-9
    assert all(item.key == "dim:v1:d1" for item in annotation.paper_items)
    assert all(item.layer == "annotation.dimension" for item in annotation.paper_items)
    assert annotation.obstacles


def test_a_text_override_replaces_the_value_and_its_brackets_stand_for_it(bend):
    annotation = _engine(bend).annotate([_aligned(text="<> m (check)")])
    assert [item.text for item in annotation.paper_items if isinstance(item, Text)] == ["123.456 m (check)"]


@pytest.mark.parametrize("theta_deg", [0.0, 30.0, -55.0])
def test_linear_h_and_v_in_a_turned_viewport_measure_the_projection_on_the_paper_axes(bend, theta_deg):
    delta = np.array([70.0, 45.0])
    points = (WorldPoint(E0, N0), WorldPoint(E0 + delta[0], N0 + delta[1]))
    theta = math.radians(theta_deg)
    engine = _engine(bend, theta_deg=theta_deg)
    horizontal = engine.measure(Dimension("h", "linear_horizontal", points, 6.0))
    vertical = engine.measure(Dimension("v", "linear_vertical", points, 6.0))
    assert abs(horizontal.value - abs(delta[0] * math.cos(theta) - delta[1] * math.sin(theta))) <= 1e-9
    assert abs(vertical.value - abs(delta[0] * math.sin(theta) + delta[1] * math.cos(theta))) <= 1e-9
    annotation = engine.annotate([Dimension("h", "linear_horizontal", points, 6.0)])
    lines = [
        item.points for item in annotation.paper_items if isinstance(item, Path) and len(item.points) == 2
    ]
    assert any(
        abs(float(line[1][1] - line[0][1])) <= 1e-9 and abs(float(line[1][0] - line[0][0])) > 1.0
        for line in lines
    )


def test_a_radius_dimension_equals_the_elements_radius(bend):
    rows = [s for s in bend.alignment.horizontal.segments]
    stations = bend.alignment.horizontal.stations
    index = next(i for i, segment in enumerate(rows) if segment.kind == "arc")
    middle = float(stations[index] + stations[index + 1]) / 2.0
    measured = _engine(bend).measure(Dimension("r", "radius", (TrackPoint("trk", middle, 0.0),), 10.0))
    assert abs(measured.value - 400.0) <= 1e-9
    assert measured.text == "R 400.000"
    straight = _engine(bend).annotate([Dimension("r", "radius", (TrackPoint("trk", 50.0, 0.0),), 10.0)])
    assert [issue.key for issue in straight.issues] == ["drawing.dimension_unmeasurable"]
    assert not straight.paper_items


def test_a_point_3_5_m_off_a_track_gives_an_offset_of_3_500(bend):
    alignment = bend.alignment
    station = 250.0
    point = np.asarray(alignment.horizontal.point(np.array([station])))[0]
    heading = float(alignment.horizontal.heading(np.array([station]))[0])
    off = point + 3.5 * np.array([-math.sin(heading), math.cos(heading)])
    dimension = Dimension(
        "o", "offset", (TrackPoint("trk", 100.0, 0.0), WorldPoint(float(off[0]), float(off[1]))), 5.0
    )
    engine = _engine(bend)
    measured = engine.measure(dimension)
    assert abs(measured.value - 3.5) <= 1e-9
    annotation = engine.annotate([dimension])
    assert [item.text for item in annotation.paper_items if isinstance(item, Text)] == ["3.500"]


def test_an_angle_dimension_measures_degrees_at_its_first_anchor(bend):
    points = (WorldPoint(E0, N0), WorldPoint(E0 + 10.0, N0), WorldPoint(E0, N0 + 25.0))
    measured = _engine(bend, theta_deg=17.0).measure(Dimension("a", "angle", points, 12.0))
    assert abs(measured.value - 90.0) <= 1e-9
    assert measured.text.endswith("°") and measured.text.startswith("90")


def test_a_station_dimension_reads_the_displayed_chainage_with_a_tick_and_a_leader_label(bend):
    engine = _engine(bend)
    annotation = engine.annotate([Dimension("s", "station", (TrackPoint("trk", 321.5, 0.0),), 0.0)])
    assert [request.text for request in annotation.label_requests] == [
        format_chainage(321.5, neutral_style().number_formats)
    ]
    assert annotation.label_requests[0].leader and annotation.label_requests[0].key == "dim:v1:s"
    assert len([item for item in annotation.paper_items if isinstance(item, Path)]) == 1


def test_after_the_track_moves_1_m_sideways_a_track_anchor_follows_it_and_a_world_anchor_does_not(bend):
    _design, moved = bend_design(origin=(E0, N0 + 1.0), radius=400.0, transition_m=60.0)
    station = 120.0
    on_track = TrackPoint("trk", station, 2.0)
    fixed = WorldPoint(E0 + 300.0, N0 - 40.0)
    before = plan_resolver({"trk": bend.alignment})
    after = plan_resolver({"trk": moved.alignment})
    assert np.max(np.abs((after(on_track) - before(on_track)) - np.array([0.0, 1.0]))) <= 1e-9
    assert np.array_equal(after(fixed), before(fixed))
    expected = to_xyz(moved.alignment, np.array([station]), 2.0)[0, :2]
    assert np.max(np.abs(after(on_track) - expected)) <= 1e-12
    dimension = Dimension("f", "linear_aligned", (on_track, fixed), 5.0)
    value_before = _engine(bend).measure(dimension).value
    value_after = _engine(moved).measure(dimension).value
    assert abs(value_before - value_after) > 0.1


def test_the_kinds_are_the_stored_names_and_a_short_name_is_refused_with_its_key(bend):
    from coypu_document.sheet_rows import DIMENSION_KINDS
    from coypu_drafting.annotate.dimensions import KINDS

    assert KINDS == frozenset(DIMENSION_KINDS)
    points = (WorldPoint(E0, N0), WorldPoint(E0 + 10.0, N0))
    for name in ("linear_h", "linear_v", "aligned"):
        annotation = _engine(bend).annotate([Dimension("x", name, points, 5.0)])
        assert [(issue.key, issue.args) for issue in annotation.issues] == [
            ("drawing.dimension_unmeasurable", {"dimension": "x"})
        ]
        assert not annotation.paper_items


@pytest.mark.parametrize(
    "anchor",
    [TrackPoint("gone", 100.0, 0.0), TrackPoint("trk", -50.0, 0.0), TrackPoint("trk", 1e6, 0.0)],
)
def test_a_lost_anchor_gives_the_issue_and_no_geometry(bend, anchor):
    dimension = Dimension("lost", "linear_aligned", (anchor, WorldPoint(E0, N0)), 5.0)
    annotation = _engine(bend).annotate([dimension])
    assert [(issue.key, issue.args) for issue in annotation.issues] == [
        ("drawing.dimension_anchor_lost", {"dimension": "lost"})
    ]
    assert not annotation.paper_items and not annotation.obstacles


def test_the_profile_and_section_resolvers_give_their_frames(bend):
    alignment = bend.alignment
    assert np.allclose(profile_point(alignment, 300.0, 210.0, 100.0, 190.0, 10.0), [200.0, 200.0])
    design_height = float(alignment.vertical.elevation(np.array([300.0]))[0])
    assert np.allclose(profile_point(alignment, 300.0, None, 0.0, 0.0, 1.0), [300.0, design_height])
    assert np.allclose(section_point(alignment, 300.0, -2.5, 201.0), [-2.5, 201.0])
    assert profile_point(alignment, -10.0, 1.0, 0.0, 0.0, 1.0) is None


def test_a_composed_plan_draws_its_dimensions_before_the_labels_and_reports_a_lost_anchor(bend):
    view = AnnotationView([plan_track(bend)])
    viewport = plan_vp(
        target=WorldBox(E0 - 50.0, N0 - 100.0, E0 + 500.0, N0 + 150.0),
        orientation=Angle(0.0),
        dimensions=(
            _aligned(),
            Dimension("lost", "linear_aligned", (TrackPoint("gone", 1.0, 0.0), WorldPoint(E0, N0)), 5.0),
        ),
    )
    composed = compose(view, one_sheet((viewport,)))
    keys = {getattr(item, "key", None) for item in composed.paper_items}
    assert "dim:v1:d1" in keys and "dim:v1:lost" not in keys
    assert ("drawing.dimension_anchor_lost", {"dimension": "lost"}) in [
        (i.key, i.args) for i in composed.issues
    ]
    text = next(item for item in composed.paper_items if isinstance(item, Text) and item.key == "dim:v1:d1")
    assert text.text == "123.456"
