"""The plan of a drawing set (T-220, contract 2; acceptance 2 and 3) on Kralupy's design with its parallel
track, bridge, turnouts and platforms, and two construction stages: the plan strips, the stage plans, the
profiles, the cross-sections, the details, the cover and the schematic."""

from __future__ import annotations

import math
from collections.abc import Iterator

import numpy as np
import pytest

from coypu_design.corridor import plan_centreline
from coypu_drafting.model import AlignmentRange, StageFilter, Stations, ViewportFrame, WorldBox
from coypu_drafting.sets import (
    BUILTIN_SETS,
    CORRIDOR_MARGIN_M,
    BuiltinSetDefinitions,
    PlannedSheet,
    SetPlan,
    detail_fits,
    load_drawing_set,
    next_preferred_scale,
    plan_set,
    profile_ranges,
    strip_fits,
)
from coypu_drafting.transform import ViewTransform
from coypu_drafting.views.cross_section import MERGE_M
from coypu_drafting.views.plan import CHORD_M, plan_frame
from coypu_drafting.views.profile import profile_layout, profile_options
from coypu_io_drawings.catalogue import builtin_definitions, read_catalogue
from coypu_io_drawings.fonts import load_font_metrics
from coypu_kernel.lrs import project_xy
from drawing_set_support import PLATFORMS, S_FROM, S_TO, Scenario, build, plan_of, view_of

EXTEND_M = 200.0
SPACING_M = 100.0
INSIDE_MM = 1e-6
JUNCTION_DETAILS = """\
schema: coypu/drawing_set/1
name: "Junction details"
style: neutral
numbering: {prefix: "J-", start: 10, digits: 2}
sheets:
  - kind: detail
    template: a1_landscape
    title: "Junction {label} at {from}"
    scale: 500
    at: junctions
    margin_m: 5
"""


PLATFORM_DETAILS = """\
schema: coypu/drawing_set/1
name: "Platform details"
style: neutral
numbering: {prefix: "PD-", start: 1, digits: 2}
sheets:
  - kind: detail
    template: a1_landscape
    title: "Platform {label}"
    scale: 50
    at: platforms
    margin_m: 10
"""
PROFILES = """\
schema: coypu/drawing_set/1
name: "Profiles"
style: neutral
numbering: {prefix: "P-", start: 1, digits: 3}
sheets:
  - kind: profile
    template: a3_landscape
    title: "Profile {n}"
    scale: 1000
    vertical_scale: 100
"""


@pytest.fixture(scope="module")
def scenario(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Scenario]:
    built = build(tmp_path_factory.mktemp("set_plan"), stages=2)
    try:
        yield built
    finally:
        built.close()


@pytest.fixture(scope="module")
def definition():
    return load_drawing_set(read_catalogue(BUILTIN_SETS["default"]), source="drawing_set_default.yaml")


@pytest.fixture(scope="module")
def plan(scenario: Scenario, definition) -> SetPlan:
    return plan_of(scenario, definition)


def _series(plan: SetPlan, index: int) -> list[PlannedSheet]:
    return [sheet for sheet in plan.sheets if sheet.series == index]


def _ranges(sheets: list[PlannedSheet]) -> list[tuple[float, float]]:
    out = []
    for sheet in sheets:
        target = sheet.viewports[0].target
        assert isinstance(target, AlignmentRange)
        out.append((target.s_from, target.s_to))
    return out


def _alignment(scenario: Scenario):
    return next(
        track.alignment for track in view_of(scenario).plan_tracks() if track.id == scenario.design_id
    )


# --- acceptance 2: the plan strips --------------------------------------------------------------------------


def test_the_plan_strips_cover_the_extended_range_and_abut(scenario: Scenario, plan: SetPlan) -> None:
    alignment = _alignment(scenario)
    strips = _ranges(_series(plan, 1))
    assert len(strips) >= 3
    assert strips[0][0] == max(S_FROM - EXTEND_M, alignment.station_start)
    assert strips[-1][1] == min(S_TO + EXTEND_M, alignment.station_end)
    for (_a, end), (start, _b) in zip(strips, strips[1:], strict=False):
        assert abs(end - start) <= 1e-9
    assert all(b > a for a, b in strips)


def _corridor_points(scenario: Scenario, s_from: float, s_to: float) -> np.ndarray:
    """The plan points of the design's corridor sections in [s_from, s_to]: every section point and daylight
    point at its offset across the track."""
    points = []
    for corridor in view_of(scenario).plan_corridors():
        if corridor.id != scenario.design_id:
            continue
        for section in corridor.sections:
            if not s_from <= section.station <= s_to:
                continue
            offsets = np.concatenate(
                [np.asarray(section.offset), np.asarray(section.daylight_offset).ravel()]
            )
            offsets = offsets[np.isfinite(offsets)]
            centre, across = np.asarray(section.centre), np.asarray(section.across)
            points.append(centre + offsets[:, None] * across)
    return np.vstack(points)


def _half_width(scenario: Scenario, s_from: float, s_to: float) -> float:
    widest = 0.0
    for corridor in view_of(scenario).plan_corridors():
        if corridor.id != scenario.design_id:
            continue
        for section in corridor.sections:
            if s_from <= section.station <= s_to:
                offsets = np.concatenate(
                    [np.asarray(section.offset), np.asarray(section.daylight_offset).ravel()]
                )
                widest = max(widest, float(np.abs(offsets[np.isfinite(offsets)]).max()))
    return widest + CORRIDOR_MARGIN_M


def _paper(frame: ViewportFrame, points: np.ndarray) -> np.ndarray:
    return ViewTransform(frame, frame.scale_n, frame.rotation_rad, frame.model_origin).to_paper(points)


def test_each_strip_holds_its_centreline_and_corridor_in_the_plan_views_own_frame(
    scenario: Scenario, plan: SetPlan
) -> None:
    alignment = _alignment(scenario)
    view = view_of(scenario)
    for sheet in _series(plan, 1):
        viewport = sheet.viewports[0]
        target = viewport.target
        assert isinstance(target, AlignmentRange)
        frame, issues = plan_frame(view, viewport)
        assert not issues
        x, y, width, height = frame.rect
        inset = 20.0 * 1000.0 / frame.scale_n  # overlap_m of the frame free at each end
        centreline = plan_centreline(alignment, target.s_from, target.s_to, max_chord_error_m=CHORD_M)
        stations = np.linspace(target.s_from, target.s_to, 400)
        heading = np.asarray(alignment.horizontal.heading(stations))
        normal = np.column_stack([-np.sin(heading), np.cos(heading)])
        half = _half_width(scenario, target.s_from, target.s_to)
        middle = np.asarray(alignment.horizontal.point(stations))
        band = np.vstack([middle + half * normal, middle - half * normal])
        corridor = _corridor_points(scenario, target.s_from, target.s_to)
        for points in (centreline, band, corridor):
            paper = _paper(frame, points)
            assert paper[:, 0].min() >= x + inset - INSIDE_MM
            assert paper[:, 0].max() <= x + width - inset + INSIDE_MM
            assert paper[:, 1].min() >= y - INSIDE_MM
            assert paper[:, 1].max() <= y + height + INSIDE_MM


def test_each_strip_is_the_longest_within_1_m(scenario: Scenario, plan: SetPlan) -> None:
    alignment = _alignment(scenario)
    strips = _series(plan, 1)
    end = min(S_TO + EXTEND_M, alignment.station_end)
    for sheet in strips:
        viewport = sheet.viewports[0]
        target = viewport.target
        assert isinstance(target, AlignmentRange)
        half = _half_width(scenario, target.s_from, target.s_to)
        assert strip_fits(viewport, alignment, half, 20.0)
        if target.s_to >= end:
            continue  # the last strip ends at the range's end
        longer = AlignmentRange(target.alignment_id, target.s_from, target.s_to + 1.0)
        grown = type(viewport)(**{**viewport.__dict__, "target": longer})
        assert not strip_fits(grown, alignment, _half_width(scenario, target.s_from, target.s_to + 1.0), 20.0)


# --- acceptance 3: the other series -------------------------------------------------------------------------


def test_the_stage_plans_repeat_the_strips_once_per_stage_up_to_it(scenario: Scenario, plan: SetPlan) -> None:
    assert len(scenario.stages) == 2
    strips = _ranges(_series(plan, 1))
    stage_sheets = _series(plan, 2)
    assert len(stage_sheets) == 2 * len(strips)
    for index, stage_id in enumerate(scenario.stages):
        mine = stage_sheets[index * len(strips) : (index + 1) * len(strips)]
        assert _ranges(mine) == strips
        for sheet in mine:
            assert sheet.viewports[0].stage == StageFilter(stage_id, "up_to")
            assert sheet.title.startswith(f"Stage {index + 1}: ")
    assert all(sheet.viewports[0].stage is None for sheet in _series(plan, 1))


def test_the_profile_ranges_abut_over_the_range_each_as_long_as_its_area(
    scenario: Scenario, plan: SetPlan, definition
) -> None:
    sheets = _series(plan, 3)
    ranges = _ranges(sheets)
    assert ranges[0][0] == S_FROM and ranges[-1][1] == S_TO
    for (_a, end), (start, _b) in zip(ranges, ranges[1:], strict=False):
        assert abs(end - start) <= 1e-9
    viewport = sheets[0].viewports[0]
    style = builtin_definitions().style(builtin_definitions().builtin["neutral"])
    layout, _issues = profile_layout(viewport, style, profile_options(viewport))
    length = layout.area[2] * 1000.0 / 1000.0
    for a, b in ranges[:-1]:
        assert abs((b - a) - length) <= 1e-9
    assert viewport.vertical_n == 100 and viewport.scale_n == 1000
    assert viewport.options["bands"] == "stations,horizontal,cant,gradient,ground,design,difference"
    template = builtin_definitions().template(builtin_definitions().builtin["a1_landscape"])
    again = profile_ranges(S_FROM, S_TO, template, style, definition.series[3], scenario.design_id)
    assert again == ranges


def test_the_cross_section_stations_are_the_multiples_of_100_m_and_the_bridge_ends(
    scenario: Scenario, plan: SetPlan
) -> None:
    sheets = _series(plan, 4)
    assert len(sheets) >= 2
    stations: list[float] = []
    for sheet in sheets:
        target = sheet.viewports[0].target
        assert isinstance(target, Stations)
        stations.extend(target.stations)
    multiples = [S_FROM + SPACING_M * k for k in range(int((S_TO - S_FROM) / SPACING_M) + 1)]
    bridge_ends = [6000.0, 6120.0]
    expected = sorted(set(multiples) | set(bridge_ends))
    assert len(stations) == len(expected)
    for got, want in zip(stations, expected, strict=True):
        assert abs(got - want) <= MERGE_M
    cells = {sheet.viewports[0].options["cell_mm"] for sheet in sheets}
    sides = {sheet.viewports[0].options["side_m"] for sheet in sheets}
    assert len(cells) == 1 and len(sides) == 1  # one cell size for the whole series
    counts = [len(sheet.viewports[0].target.stations) for sheet in sheets]
    assert all(count == counts[0] for count in counts[:-1]) and counts[-1] <= counts[0]
    width_mm, height_mm = (float(part) for part in next(iter(cells)).split(","))
    _x, _y, width, height = sheets[0].viewports[0].rect
    assert counts[0] == math.floor(width / width_mm + 1e-9) * math.floor(height / height_mm + 1e-9)


def _platform_points(scenario: Scenario) -> list[np.ndarray]:
    view = view_of(scenario)
    alignment = _alignment(scenario)
    objects = {item.id: item for item in view.plan_objects()}
    found = []
    for platform in view.schematic_platforms():
        stations = np.linspace(platform.s_from, platform.s_to, 50)
        parts = [
            np.asarray(alignment.horizontal.point(stations)),
            np.asarray([objects[platform.id].position]),
        ]
        if len(objects[platform.id].outline):
            parts.append(np.asarray(objects[platform.id].outline).reshape(-1, 2))
        found.append(np.vstack(parts))
    return found


def test_each_platform_gets_one_detail_whose_box_holds_it(scenario: Scenario, plan: SetPlan) -> None:
    details = _series(plan, 5)
    platforms = _platform_points(scenario)
    assert len(platforms) == len(PLATFORMS) == len(details)
    assert [sheet.viewports[0].options["label"] for sheet in details] == ["A", "B"]
    assert not [issue for issue in plan.issues if issue.key == "drawing.detail_too_large"]
    boxes = [sheet.viewports[0].target for sheet in details]
    for points in platforms:
        holding = [
            box
            for box in boxes
            if isinstance(box, WorldBox)
            and points[:, 0].min() >= box.e0
            and points[:, 0].max() <= box.e1
            and points[:, 1].min() >= box.n0
            and points[:, 1].max() <= box.n1
        ]
        assert len(holding) == 1
    for sheet in details:
        viewport = sheet.viewports[0]
        assert (viewport.kind, viewport.scale_n, viewport.orientation) == ("detail", 200, "north_up")
        assert viewport.options["base"] == "plan"
        box = viewport.target
        _x, _y, width, height = viewport.rect
        assert box.e1 - box.e0 <= width * 200 / 1000.0 + 1e-9
        assert box.n1 - box.n0 <= height * 200 / 1000.0 + 1e-9


def test_a_detail_names_the_plan_strip_that_holds_its_centre_as_its_parent(
    scenario: Scenario, plan: SetPlan
) -> None:
    alignment = _alignment(scenario)
    for sheet in _series(plan, 5):
        (viewport_id, parent_index, parent_viewport), *rest = sheet.parents
        assert not rest and viewport_id == "v1" and parent_viewport == "v1"
        parent = plan.sheets[parent_index]
        assert parent.series == 1
        box = sheet.viewports[0].target
        centre = np.array([[(box.e0 + box.e1) / 2.0, (box.n0 + box.n1) / 2.0]])
        station = float(project_xy(alignment, centre)[0][0])
        target = parent.viewports[0].target
        assert target.s_from <= station <= target.s_to


def test_a_cluster_of_junctions_gets_one_detail(scenario: Scenario) -> None:
    definition = load_drawing_set(JUNCTION_DETAILS, source="junctions.yaml")
    plan = plan_of(scenario, definition)
    assert [sheet.title.split(" at ")[0] for sheet in plan.sheets] == ["Junction A", "Junction B"]
    assert [sheet.number for sheet in plan.sheets] == [10, 11]
    assert [sheet.code for sheet in plan.sheets] == ["J-10", "J-11"]
    assert all(sheet.parents == () for sheet in plan.sheets)  # the set has no plan to be their parent


def test_the_cover_and_the_schematic_are_one_sheet_each(scenario: Scenario, plan: SetPlan) -> None:
    (cover,) = _series(plan, 0)
    (schematic,) = _series(plan, 6)
    assert cover.viewports[0].kind == "legend" and cover.title == "Track drawings (example)"
    assert schematic.viewports[0].kind == "schematic"
    assert schematic.viewports[0].options["reference"] == scenario.design_id
    template = builtin_definitions().template(builtin_definitions().builtin["a3_landscape"])
    area = template.drawing_area
    assert cover.viewports[0].rect == (area.x_mm, area.y_mm, area.w_mm, area.h_mm)


def test_the_sheets_are_numbered_in_order_and_titled_from_their_series(plan: SetPlan) -> None:
    assert [sheet.number for sheet in plan.sheets] == list(range(1, len(plan.sheets) + 1))
    assert [sheet.code for sheet in plan.sheets] == [f"D-{n:03d}" for n in range(1, len(plan.sheets) + 1)]
    assert [sheet.series for sheet in plan.sheets] == sorted(sheet.series for sheet in plan.sheets)
    first = _series(plan, 1)[0]
    assert first.title == "Plan km 4.800 to km " + first.title.rsplit("km ", 1)[1]
    assert len({sheet.style for sheet in plan.sheets}) == 1


def test_the_plan_is_deterministic(scenario: Scenario, definition, plan: SetPlan) -> None:
    assert plan_of(scenario, definition) == plan


# --- T-263: a detail's scale and a set's numbers ----------------------------------------------------------


@pytest.mark.parametrize(
    ("scale_n", "expected"),
    [(1, 2), (2, 5), (5, 10), (7, 10), (50, 100), (100, 200), (200, 500), (500, 1000)],
)
def test_the_next_preferred_scale_is_the_next_of_1_2_and_5_times_a_power_of_ten(scale_n, expected) -> None:
    assert next_preferred_scale(scale_n) == expected


def test_a_detail_too_large_at_its_scale_takes_the_next_preferred_scale_that_fits_with_an_info_issue(
    scenario: Scenario,
) -> None:
    plan = plan_of(scenario, load_drawing_set(PLATFORM_DETAILS, source="platform_details.yaml"))
    assert [sheet.viewports[0].options["label"] for sheet in plan.sheets] == ["A", "B"]
    rescaled = [issue for issue in plan.issues if issue.key == "drawing.detail_rescaled"]
    assert [issue.args for issue in rescaled] == [
        {"label": label, "wanted": 50, "scale": sheet.viewports[0].scale_n}
        for label, sheet in zip("AB", plan.sheets, strict=True)
    ]
    assert not [issue for issue in plan.issues if issue.key == "drawing.detail_too_large"]
    for sheet in plan.sheets:
        viewport = sheet.viewports[0]
        assert viewport.scale_n in (100, 200, 500, 1000)
        box = viewport.target
        _x, _y, width, height = viewport.rect
        assert box.e1 - box.e0 <= width * viewport.scale_n / 1000.0 + 1e-9
        assert box.n1 - box.n0 <= height * viewport.scale_n / 1000.0 + 1e-9
    finer = {100: 50, 200: 100, 500: 200, 1000: 500}
    for points in _platform_points(scenario):
        holding = [
            sheet
            for sheet in plan.sheets
            if points[:, 0].min() >= sheet.viewports[0].target.e0
            and points[:, 0].max() <= sheet.viewports[0].target.e1
            and points[:, 1].min() >= sheet.viewports[0].target.n0
            and points[:, 1].max() <= sheet.viewports[0].target.n1
        ]
        assert len(holding) == 1  # not cut
        viewport = holding[0].viewports[0]
        assert detail_fits(points, 10.0, viewport.rect, viewport.scale_n)
        assert not detail_fits(points, 10.0, viewport.rect, finer[viewport.scale_n])


def _profiles(scenario: Scenario, **numbers) -> SetPlan:
    return plan_set(
        view_of(scenario),
        load_drawing_set(PROFILES, source="profiles.yaml"),
        scenario.design_id,
        S_FROM,
        S_TO,
        BuiltinSetDefinitions(builtin_definitions()),
        load_font_metrics(),
        **numbers,
    )


def test_a_set_numbers_from_the_first_number_it_is_given_and_a_regenerated_set_keeps_its_numbers(
    scenario: Scenario,
) -> None:
    own = _profiles(scenario)
    count = len(own.sheets)
    assert count >= 3
    assert [sheet.code for sheet in own.sheets] == [f"P-{n:03d}" for n in range(1, count + 1)]
    after = _profiles(scenario, first=count + 1)
    assert [sheet.code for sheet in after.sheets] == [f"P-{n:03d}" for n in range(count + 1, 2 * count + 1)]
    kept = _profiles(scenario, first=40, kept=(7, 9))
    assert [sheet.number for sheet in kept.sheets] == [7, 9, *range(40, 40 + count - 2)]
    assert [sheet.code for sheet in kept.sheets][:3] == ["P-007", "P-009", "P-040"]
