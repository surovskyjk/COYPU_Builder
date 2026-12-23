"""The plan view (T-216 A, contracts A1 to A4; acceptance criteria 1 to 4 and 8): true geometry of the track's
axis and rails, piece keys that agree across viewports, the along-alignment orientation, the overflow report,
the objects' symbols and hulls, and the junction rails and bearers. The view is a stub document holding kernel
alignments and solver output, so every check compares the composer against the source it reads."""

from __future__ import annotations

import math
import time
from collections.abc import Mapping

import numpy as np
import pytest

from coypu_design.alignment.alignment_design import ChainageBreak
from coypu_design.analysis.contours import Contour
from coypu_design.corridor import plan_centreline
from coypu_design.junctions.components import Bearer, JunctionComponents, RailLine
from coypu_design.placement.item import DrawingMember
from coypu_design.sections.evaluate import CrossSection
from coypu_drafting.compose import compose_sheet
from coypu_drafting.definitions import DrawingStyle
from coypu_drafting.model import (
    AlignmentRange,
    Angle,
    Path,
    Symbol,
    Viewport,
    ViewportFrame,
    WorldBox,
)
from coypu_drafting.transform import ViewTransform
from coypu_drafting.view import (
    PlanCorridor,
    PlanJunction,
    PlanObject,
    PlanTerrain,
    PlanTrack,
    SetLayout,
    ViewContent,
)
from coypu_drafting.views.plan import PlanComposer, plan_frame
from coypu_drafting.views.plan_layers import (
    bearer_corners,
    cells_between,
    contour_paths,
    convex_hull,
    junction_items,
    object_items,
    track_items,
)
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.geometry.arc import CircularArc
from coypu_kernel.geometry.horizontal import HorizontalAlignment
from coypu_kernel.geometry.line import Line
from coypu_kernel.lrs import to_xyz
from drafting_support import definitions, metrics, sheet
from timing_budget import assert_median_within_budget, measuring

GAUGE_MM = 1435.0


def straight(
    x0: float = 1000.0, y0: float = 2000.0, heading: float = 0.3, length: float = 1500.0
) -> Alignment:
    return Alignment.flat(HorizontalAlignment((Line(x0, y0, heading, length),), station_start=0.0))


def curve() -> Alignment:
    return Alignment.flat(
        HorizontalAlignment((CircularArc(1000.0, 2000.0, 0.0, 600.0, 1.0 / 400.0),), station_start=0.0)
    )


def track(alignment: Alignment, *, status: str = "new", stage: str | None = "stage1") -> PlanTrack:
    return PlanTrack(
        id="trk", lineage="lin", status=status, stage=stage, alignment=alignment, gauge_mm=GAUGE_MM
    )


def style() -> DrawingStyle:
    catalogue = definitions()
    return catalogue.style(catalogue.builtin["neutral"])


class PlanView:
    """A stub document with fixed plan members (the server's `SnapshotView` gives the same members)."""

    def __init__(
        self,
        tracks: tuple[PlanTrack, ...] = (),
        corridors: tuple[PlanCorridor, ...] = (),
        junctions: tuple[PlanJunction, ...] = (),
        objects: tuple[PlanObject, ...] = (),
        terrain: PlanTerrain | None = None,
        stages: tuple[str, ...] = ("stage0", "stage1", "stage2"),
    ) -> None:
        self._tracks = tracks
        self._corridors = corridors
        self._junctions = junctions
        self._objects = objects
        self._terrain = terrain
        self._stages = stages

    def project_fields(self) -> Mapping[str, str]:
        return {"project.name": "Synthetic project"}

    def variant_fields(self, variant_id: str) -> Mapping[str, str]:
        return {"variant.name": "Synthetic variant"}

    def set_layout(self, sheet_set_id: str) -> SetLayout:
        return SetLayout(sheet_set_id=sheet_set_id, name="Set one", fields={}, sheets=())

    def chainage_breaks(self, alignment_id: str) -> tuple[ChainageBreak, ...]:
        return ()

    def stage_order(self) -> tuple[str, ...]:
        return self._stages

    def plan_tracks(self) -> tuple[PlanTrack, ...]:
        return self._tracks

    def plan_corridors(self) -> tuple[PlanCorridor, ...]:
        return self._corridors

    def plan_junctions(self) -> tuple[PlanJunction, ...]:
        return self._junctions

    def plan_objects(self) -> tuple[PlanObject, ...]:
        return self._objects

    def plan_cables(self) -> tuple:
        return ()

    def plan_structures(self) -> tuple:
        return ()

    def plan_terrain(self) -> PlanTerrain | None:
        return self._terrain

    def plan_context(self, kinds, box) -> tuple:
        return ()

    def plan_basemap(self, box, width_px, height_px) -> None:
        return None


def plan_viewport(
    target=None,
    *,
    orientation="along_alignment",
    rect=(20.0, 20.0, 300.0, 200.0),
    scale_n: int = 1000,
    options: Mapping | None = None,
    stage=None,
) -> Viewport:
    return Viewport(
        id="v1",
        kind="plan",
        rect=rect,
        scale_n=scale_n,
        vertical_n=None,
        target=target if target is not None else AlignmentRange("trk", 100.0, 900.0),
        orientation=orientation,
        stage=stage,
        options=dict(options or {}),
    )


def _transform(frame: ViewportFrame) -> ViewTransform:
    return ViewTransform(frame, frame.scale_n, frame.rotation_rad, frame.model_origin)


def _compose_plan(view: PlanView, viewport: Viewport) -> ViewContent:
    frame, _issues = plan_frame(view, viewport)
    from coypu_drafting.view import ComposeContext

    ctx = ComposeContext(
        transform=_transform(frame),
        sheet=sheet(viewports=(viewport,)),
        template=definitions().template(definitions().builtin["a1_landscape"]),
        style=style(),
        metrics=metrics(),
        cancel=None,
        earlier=(),
        layout=view.set_layout("set1"),
    )
    return PlanComposer().compose(view, viewport, ctx)


# --- criterion 1: true geometry -------------------------------------------------------------------------


def test_the_axis_is_the_kernel_centreline_and_its_segments_are_short_with_a_chord_sag_under_2_mm():
    alignment = curve()
    items = track_items(track(alignment), None, rails=False)
    axis = [item for item in items if item.layer == "track.axis"]
    assert axis
    for item in axis:
        assert np.all(np.isfinite(item.points))
        segments = np.hypot(*np.diff(item.points, axis=0).T)
        assert segments.max() <= 5.0 + 1e-9
        assert _sag_at_density(alignment, item) <= 2e-3 + 1e-9


def _sag_at_density(alignment: Alignment, item: Path, factor: int = 10) -> float:
    """The largest distance from a kernel point sampled at `factor` times the piece's vertex density to the
    piece's polyline: the chord sag the piece's own vertices leave."""
    stations = _stations_of(alignment, item)
    fine = np.linspace(stations[0], stations[-1], factor * (len(stations) - 1) + 1)
    samples = np.asarray(alignment.horizontal.point(fine))
    a, b = item.points[:-1], item.points[1:]
    ab = b - a
    length2 = np.maximum((ab * ab).sum(axis=1), 1e-300)
    worst = 0.0
    for p in samples:
        t = np.clip(((p - a) * ab).sum(axis=1) / length2, 0.0, 1.0)
        nearest = a + ab * t[:, None]
        worst = max(worst, float(np.hypot(*(nearest - p).T).min()))
    return worst


def _stations_of(alignment: Alignment, item: Path) -> np.ndarray:
    """The stations of a piece's vertices, recovered by the kernel's projection of each vertex."""
    from coypu_kernel.sampling import bake_stations

    grid = bake_stations(alignment, spacing_m=5.0, max_chord_error_m=0.002)
    points = np.asarray(alignment.horizontal.point(grid))
    found = []
    for vertex in item.points:
        index = int(np.argmin(np.hypot(*(points - vertex).T)))
        assert np.hypot(*(points[index] - vertex)) <= 1e-9
        found.append(grid[index])
    return np.array(found)


def test_the_axis_vertices_equal_the_kernel_points_within_a_micrometre():
    alignment = curve()
    item = next(p for p in track_items(track(alignment), None, rails=False) if p.layer == "track.axis")
    stations = _stations_of(alignment, item)
    expected = np.asarray(alignment.horizontal.point(stations))
    assert np.allclose(item.points, expected, rtol=0.0, atol=1e-6)


def test_on_a_straight_without_cant_the_running_edges_are_one_gauge_apart_within_a_nanometre():
    alignment = straight()
    rails = [item for item in track_items(track(alignment), None) if item.layer == "track.rail"]
    left = next(item for item in rails if item.key.split(":")[2] == "left")
    right = next(item for item in rails if item.key.split(":")[2] == "right")
    count = min(len(left.points), len(right.points))
    distances = np.hypot(*(left.points[:count] - right.points[:count]).T)
    assert np.allclose(distances, GAUGE_MM / 1000.0, rtol=0.0, atol=1e-9)


# --- criterion 2: keys -----------------------------------------------------------------------------------


def test_two_viewports_give_bit_identical_points_for_every_key_they_share():
    alignment = straight(length=1500.0)
    trk = track(alignment)
    wide = {item.key: item for item in track_items(trk, cells_between(0.0, 1500.0))}
    narrow = {item.key: item for item in track_items(trk, cells_between(250.0, 640.0))}
    shared = set(wide) & set(narrow)
    assert shared
    for key in shared:
        assert np.array_equal(wide[key].points, narrow[key].points), key
    assert all(key.startswith("track.axis:lin:axis:") or key.startswith("track.rail:lin:") for key in shared)


def test_a_piece_key_names_the_layer_the_lineage_the_code_and_its_start_in_mm():
    item = next(p for p in track_items(track(straight()), [3], rails=False) if p.layer == "track.axis")
    assert item.key == "track.axis:lin:axis:300000"


# --- criterion 3: orientation --------------------------------------------------------------------------


def test_an_along_alignment_strip_on_a_straight_is_level_and_centred_in_its_frame():
    alignment = straight()
    view = PlanView(tracks=(track(alignment),))
    viewport = plan_viewport(AlignmentRange("trk", 100.0, 350.0), orientation="along_alignment")
    frame, issues = plan_frame(view, viewport)
    assert not issues
    transform = _transform(frame)
    start = transform.to_paper(np.asarray(alignment.horizontal.point(np.array([100.0])))[0])
    end = transform.to_paper(np.asarray(alignment.horizontal.point(np.array([350.0])))[0])
    assert abs(math.atan2(end[1] - start[1], end[0] - start[0])) <= 1e-9
    centreline = transform.to_paper(plan_centreline(alignment, 100.0, 350.0, max_chord_error_m=0.002))
    low, high = centreline.min(axis=0), centreline.max(axis=0)
    x, y, width, height = viewport.rect
    centre = np.array([x + width / 2.0, y + height / 2.0])
    assert np.allclose((low + high) / 2.0, centre, rtol=0.0, atol=1e-6)


def test_an_angle_orientation_turns_the_model_by_its_angle():
    view = PlanView(tracks=(track(straight()),))
    frame, _ = plan_frame(view, plan_viewport(orientation=Angle(30.0)))
    assert frame.rotation_rad == pytest.approx(math.radians(30.0), abs=1e-15)


def test_a_world_box_is_centred_in_its_frame():
    view = PlanView()
    viewport = plan_viewport(WorldBox(0.0, 0.0, 400.0, 200.0), orientation="north_up")
    frame, _ = plan_frame(view, viewport)
    assert frame.model_origin == pytest.approx((200.0, 100.0))
    assert frame.space == "crs"


# --- criterion 8: overflow ----------------------------------------------------------------------------


def test_an_over_long_range_reports_fits_to_within_a_decimetre_and_the_range_to_it_fits():
    alignment = straight(length=3000.0)
    view = PlanView(tracks=(track(alignment),))
    viewport = plan_viewport(AlignmentRange("trk", 100.0, 2500.0), orientation="along_alignment")
    _frame, issues = plan_frame(view, viewport)
    assert len(issues) == 1
    issue = issues[0]
    assert issue.key == "drawing.viewport_overflow"
    fits_to = float(issue.args["fits_to"])
    assert 100.0 < fits_to < 2500.0
    fitted = plan_viewport(AlignmentRange("trk", 100.0, fits_to), orientation="along_alignment")
    assert plan_frame(view, fitted)[1] == ()
    beyond = plan_viewport(AlignmentRange("trk", 100.0, fits_to + 0.2), orientation="along_alignment")
    assert plan_frame(view, beyond)[1] != ()


# --- criterion 4: objects and junctions ----------------------------------------------------------------


def _object(outline: np.ndarray, *, symbol: str | None = "signal", heading: float = 0.4) -> PlanObject:
    from coypu_design.placement.item import DrawingMember

    return PlanObject(
        id="obj1",
        lineage="lin",
        status="new",
        stage="stage1",
        position=(1005.25, 2010.5),
        heading=heading,
        drawing=DrawingMember(plan_symbol=symbol, layer="object"),
        outline=outline,
    )


def test_an_object_with_a_plan_symbol_is_drawn_at_its_position_and_heading():
    obj = _object(np.empty((0, 2)))
    frame = ViewportFrame("v1", "plan", (20.0, 20.0, 300.0, 200.0), 1000, None, (1000.0, 2000.0), 0.25, "crs")
    transform = _transform(frame)
    paths, symbols, missing = object_items(
        obj,
        frame.rotation_rad,
        lambda p: transform.to_paper(np.array(p)),
        lambda name: name in style().symbols,
    )
    assert paths == [] and missing == []
    (symbol,) = symbols
    assert isinstance(symbol, Symbol)
    assert np.allclose(symbol.at, transform.to_paper(np.array(obj.position)), rtol=0.0, atol=1e-9)
    assert symbol.rotation_rad == pytest.approx(obj.heading + frame.rotation_rad, abs=1e-12)


def test_an_object_without_a_symbol_is_the_convex_hull_of_its_outline():
    rng = np.random.default_rng(7)
    outline = rng.uniform(-3.0, 3.0, size=(40, 2)) + np.array([1000.0, 2000.0])
    obj = _object(outline, symbol=None)
    paths, symbols, _ = object_items(obj, 0.0, lambda p: np.array(p), lambda name: True)
    assert symbols == []
    (path,) = paths
    hull = path.points
    assert path.closed
    # every hull vertex is an outline point, and every outline point lies on the inner side of every edge
    for vertex in hull:
        assert np.min(np.hypot(*(outline - vertex).T)) <= 1e-9
    edges = np.roll(hull, -1, axis=0) - hull
    for point in outline:
        cross = edges[:, 0] * (point[1] - hull[:, 1]) - edges[:, 1] * (point[0] - hull[:, 0])
        assert np.all(cross >= -1e-9)
    assert len(hull) == len(convex_hull(outline))


def test_the_hull_of_a_square_with_a_centre_point_is_its_four_corners():
    square = np.array([[0.0, 0.0], [2.0, 0.0], [2.0, 2.0], [0.0, 2.0], [1.0, 1.0]])
    assert np.allclose(convex_hull(square), [[0.0, 0.0], [2.0, 0.0], [2.0, 2.0], [0.0, 2.0]])


def test_an_object_whose_symbol_the_style_lacks_is_reported():
    view = PlanView(objects=(_object(np.array([[0.0, 0.0], [1.0, 0.0], [0.0, 1.0]]), symbol="nope"),))
    content = _compose_plan(view, plan_viewport(WorldBox(0.0, 0.0, 2000.0, 4000.0), orientation="north_up"))
    assert any(issue.key == "drawing.plan_symbol_unknown" for issue in content.issues)


def test_junction_rails_equal_the_solution_and_bearers_keep_their_size():
    main = straight()
    s = np.linspace(100.0, 400.0, 31)
    y = np.full_like(s, 1.25)
    rail = RailLine(role="stock", track="main", points=np.column_stack([s, y]))
    bearer = Bearer(s=250.0, y_centre=0.0, length=2.6, width=0.24, angle_rad=0.0)
    components = JunctionComponents(rails=(rail,), bearers=(bearer,), crossing_points=(), noses=())
    junction = PlanJunction(
        id="j1", lineage="lin", status="new", stage="stage1", main=main, components=components
    )
    items = junction_items(junction)
    rails = [p for p in items if p.layer == "junction.rail.stock"]
    vertices = np.concatenate([p.points for p in rails])
    expected = np.asarray(to_xyz(main, s, y))[:, :2]
    for vertex in vertices:
        assert np.min(np.hypot(*(expected - vertex).T)) <= 1e-9
    (bearer_path,) = [p for p in items if p.layer == "junction.bearer"]
    corners = bearer_path.points
    assert np.hypot(*(corners[1] - corners[0])) == pytest.approx(2.6, abs=1e-9)
    assert np.hypot(*(corners[2] - corners[1])) == pytest.approx(0.24, abs=1e-9)
    local = bearer_corners(250.0, 0.0, 2.6, 0.24, 0.0)
    assert np.allclose(local[1] - local[0], [2.6, 0.0])


# --- the composer: content, layers and counts ---------------------------------------------------------


def test_a_plan_sheet_composes_its_track_layers_with_their_status_and_no_issues():
    alignment = straight()
    view = PlanView(tracks=(track(alignment, status="new", stage="stage1"),))
    viewport = plan_viewport(AlignmentRange("trk", 100.0, 900.0))
    the_sheet = sheet(viewports=(viewport,))
    composed = compose_sheet(view, the_sheet, definitions(), metrics())
    viewport_out = composed.viewports[0]
    layers = {item.layer for item in viewport_out.model_items}
    assert {"track.axis", "track.rail"} <= layers
    assert all(item.stage == "stage1" for item in viewport_out.model_items)
    assert not [issue for issue in composed.issues if issue.key == "drawing.view_unavailable"]
    again = compose_sheet(view, the_sheet, definitions(), metrics())
    assert again.digest == composed.digest


def test_a_stage_filter_keeps_only_its_stage_on_the_plan():
    tracks = (track(straight(), stage="stage2"),)
    view = PlanView(tracks=tracks)
    viewport = plan_viewport(AlignmentRange("trk", 100.0, 900.0), stage=None)
    from coypu_drafting.model import StageFilter

    filtered = plan_viewport(AlignmentRange("trk", 100.0, 900.0), stage=StageFilter("stage1", "up_to"))
    composed = compose_sheet(view, sheet(viewports=(filtered,)), definitions(), metrics())
    assert composed.viewports[0].model_items == ()
    assert (
        compose_sheet(view, sheet(viewports=(viewport,)), definitions(), metrics()).viewports[0].model_items
    )


def test_contours_of_a_plane_are_drawn_and_every_fifth_is_an_index_contour():
    def plane(e: np.ndarray, n: np.ndarray) -> np.ndarray:
        return 0.01 * e + 0.005 * n + 150.0

    view = PlanView(
        tracks=(track(straight()),),
        terrain=PlanTerrain(heights=plane, cell_m=5.0),
    )
    viewport = plan_viewport(
        WorldBox(950.0, 1950.0, 1100.0, 2100.0),
        orientation="north_up",
        options={"contour_interval_m": 0.5},
    )
    content = _compose_plan(view, viewport)
    layers = [item.layer for item in content.model_items if item.layer.startswith("terrain.")]
    assert "terrain.contour" in layers and "terrain.contour_index" in layers
    index_keys = [item.key for item in content.model_items if item.layer == "terrain.contour_index"]
    assert index_keys
    levels = {round(float(key.split(":")[1]) / 1000.0, 6) for key in index_keys}
    assert all(round(level / 0.5) % 5 == 0 for level in levels)


def test_contour_paths_name_each_line_by_its_edge_so_it_is_the_same_in_any_box():
    contour = Contour(
        level=2.5, points=np.array([[1.0, 2.0, 2.5], [3.0, 2.0, 2.5]]), closed=False, key=(0, 4, 4)
    )
    (path,) = contour_paths([contour], 0.5)
    assert path.layer == "terrain.contour_index"
    assert path.key == "terrain.contour_index:2500:0.4.4"
    minor = Contour(
        level=2.0, points=np.array([[1.0, 2.0, 2.0], [3.0, 2.0, 2.0]]), closed=False, key=(0, 4, 4)
    )
    (plain,) = contour_paths([minor], 0.5)
    assert plain.layer == "terrain.contour"


# --- criterion 1 on Kralupy, and cant -------------------------------------------------------------------


def _axis_items(alignment: Alignment) -> list[Path]:
    return [item for item in track_items(track(alignment), None, rails=False) if item.layer == "track.axis"]


def test_kralupy_axis_vertices_lie_on_the_kernel_centreline_and_sag_under_2_mm_at_10x_density(kralupy):
    alignment = kralupy.alignment
    for item in _axis_items(alignment):
        stations = _stations_of(alignment, item)
        kernel = np.asarray(alignment.horizontal.point(stations))
        assert np.allclose(item.points, kernel, rtol=0.0, atol=1e-6)
        assert _sag_at_density(alignment, item) <= 2e-3 + 1e-9


def test_kralupy_key_stations_are_vertices(kralupy):
    alignment = kralupy.alignment
    vertices = np.concatenate([item.points for item in _axis_items(alignment)])
    stations = alignment.horizontal.stations
    keys = stations[(stations > stations[0]) & (stations < alignment.horizontal.station_end)]
    assert keys.size > 0
    for station in keys:
        kernel = np.asarray(alignment.horizontal.point(np.array([station])))[0]
        assert np.min(np.hypot(*(vertices - kernel).T)) <= 1e-9, station


def test_running_edges_on_a_curve_with_150_mm_of_cant_are_gauge_times_cos_roll_apart():
    from coypu_kernel.geometry.cant import CantProfile, RotationPivot
    from coypu_kernel.geometry.vertical import VerticalAlignment
    from coypu_kernel.lrs import frames as track_frames

    horizontal = HorizontalAlignment(
        (CircularArc(1000.0, 2000.0, 0.0, 600.0, 1.0 / 400.0),), station_start=0.0
    )
    s_end = horizontal.station_end
    cant = CantProfile(stations=np.array([0.0, s_end]), cant_mm=np.array([150.0, 150.0]))
    alignment = Alignment(horizontal, VerticalAlignment.constant(0.0, 0.0, s_end), cant)
    items = track_items(track(alignment), None)
    left = np.concatenate(
        [p.points for p in items if p.layer == "track.rail" and p.key.split(":")[2] == "left"]
    )
    right = np.concatenate(
        [p.points for p in items if p.layer == "track.rail" and p.key.split(":")[2] == "right"]
    )
    stations = np.concatenate([_stations_of(alignment, p) for p in _axis_items(alignment)])
    rolls = track_frames(alignment, stations, RotationPivot.LOW_RAIL).roll
    assert np.all(np.abs(rolls) > 0.0)
    distances = np.hypot(*(left - right).T)
    assert distances.shape == rolls.shape
    assert np.allclose(distances, GAUGE_MM / 1000.0 * np.cos(rolls), rtol=0.0, atol=1e-9)


# --- the budget scenario (criterion 18): 1 km of double track at 1:1000 with its corridor and turnouts ---


def _section(station: float, centre: tuple[float, float], across: tuple[float, float]) -> CrossSection:
    """A four-point section (two rails' top, two formation edges), with the fields the feature lines read."""
    return CrossSection(
        station=station,
        region=0,
        transition=0.0,
        centre=centre,
        across=across,
        roll=0.0,
        offset=np.array([-2.5, -1.5, 1.5, 2.5]),
        height=np.zeros(4),
        code=("top", "top", "formation", "formation"),
        key=("top.L", "top.R", "formation.L", "formation.R"),
        plane=("", "", "", ""),
        links=np.zeros((0, 2)),
        link_code=(),
        link_key=(),
        daylight_offset=np.zeros(0),
        daylight_height=np.zeros(0),
        daylight_kind=("", ""),
        ground_offset=np.zeros(0),
        ground_height=np.zeros(0),
        ground_h=0.0,
        cut_area=0.0,
        fill_area=0.0,
        topsoil_area=0.0,
        flags=0,
        targets=(),
        parameters={},
        context=(),
        frame=np.zeros(1),
    )


def _a1_scenario() -> tuple[PlanView, Viewport]:
    """1 km of double track at 1:1000 with its corridor (a section every 25 m), two turnouts (synthetic
    junction components: one stock rail and two bearers each) and 50 objects with a plan symbol."""
    first = straight(length=1000.0)
    second = Alignment.flat(HorizontalAlignment((Line(1000.0, 2004.5, 0.3, 1000.0),), station_start=0.0))
    across = (-math.sin(0.3), math.cos(0.3))
    sections = []
    for station in np.arange(0.0, 1000.0 + 1e-9, 25.0):
        point = np.asarray(first.horizontal.point(np.array([station])))[0]
        sections.append(_section(float(station), (float(point[0]), float(point[1])), across))
    corridor = PlanCorridor(id="trk", lineage="lin", status="new", stage="stage1", sections=tuple(sections))
    turnouts = []
    for index, s0 in enumerate((300.0, 700.0)):
        points = np.column_stack([np.linspace(s0, s0 + 40.0, 9), np.full(9, 1.25)])
        bearers = (
            Bearer(s=s0 + 20.0, y_centre=0.0, length=2.6, width=0.24, angle_rad=0.0),
            Bearer(s=s0 + 30.0, y_centre=0.0, length=2.6, width=0.24, angle_rad=0.0),
        )
        components = JunctionComponents(
            rails=(RailLine(role="stock", track="main", points=points),),
            bearers=bearers,
            crossing_points=(),
            noses=(),
        )
        turnouts.append(
            PlanJunction(
                id=f"j{index}", lineage="lin", status="new", stage="stage1", main=first, components=components
            )
        )
    objects = []
    for index in range(50):
        station = 20.0 * index + 5.0
        point = np.asarray(first.horizontal.point(np.array([station])))[0]
        objects.append(
            PlanObject(
                id=f"o{index}",
                lineage="lin",
                status="new",
                stage="stage1",
                position=(float(point[0]), float(point[1])),
                heading=0.0,
                drawing=DrawingMember(plan_symbol="tick", layer="object"),
                outline=np.empty((0, 2)),
            )
        )
    view = PlanView(
        tracks=(
            track(first),
            PlanTrack(
                id="trk2", lineage="lin2", status="new", stage="stage1", alignment=second, gauge_mm=GAUGE_MM
            ),
        ),
        corridors=(corridor,),
        junctions=tuple(turnouts),
        objects=tuple(objects),
    )
    viewport = plan_viewport(AlignmentRange("trk", 0.0, 1000.0), rect=(20.0, 20.0, 1100.0, 400.0))
    return view, viewport


def test_the_a1_plan_sheet_has_its_layers_and_counts_and_composes_within_the_budget():
    view, viewport = _a1_scenario()
    the_sheet = sheet(viewports=(viewport,))
    samples: list[float] = []
    composed = None
    with measuring():
        for _ in range(3):
            started = time.perf_counter()
            composed = compose_sheet(view, the_sheet, definitions(), metrics())
            samples.append((time.perf_counter() - started) * 1000.0)
    assert composed is not None
    counts: dict[str, int] = {}
    for item in composed.viewports[0].model_items:
        counts[item.layer] = counts.get(item.layer, 0) + 1
    # pieces are 100 m cells: 10 per 1 km track, two tracks; each of the corridor's two `top` runs and two
    # `formation` runs is cut the same way; each turnout bearer is one closed path; a 40 m stock rail spans
    # one or two cells, depending on whether it starts on a cell boundary
    assert counts.get("track.axis") == 20
    assert counts.get("track.rail") == 40
    assert counts.get("corridor.top") == 20 and counts.get("corridor.formation") == 20
    assert 2 <= counts.get("junction.rail.stock", 0) <= 4
    # the bearers' layer has `max_n` 500 (T-218 B: a detail shows them), so a 1:1000 plan hides them
    assert counts.get("junction.bearer") is None
    symbols = [item for item in composed.paper_items if isinstance(item, Symbol) and item.name == "tick"]
    assert len(symbols) == 50
    assert not [issue for issue in composed.issues if issue.key == "drawing.viewport_overflow"]
    assert_median_within_budget(samples, 2000.0, "the A1 plan sheet at 1:1000 over 1 km of double track")


def test_a_base_map_the_session_cannot_give_is_reported_and_not_drawn():
    content = _compose_plan(PlanView(), plan_viewport(options={"base_map": True}))
    assert not [item for item in content.model_items if item.layer == "basemap"]
    assert [issue.key for issue in content.issues if issue.key == "drawing.basemap_unavailable"] == [
        "drawing.basemap_unavailable"
    ]
