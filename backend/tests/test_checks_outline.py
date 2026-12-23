"""T-292, contract 1 (F431): the gauge check measures the convex outline of an object's primitives, not their
boxes. Every distance here follows from a formula on a straight track, whose outline is 1.5 m wide each way
between 0.1 m and 0.6 m above the rail and turns at (1.7, 1.1): a ramp beside a skew crossing, a post of `n`
sides, a turned plate whose corner lies between two regular stations, and a bar that passes the outline's
corner nowhere near its own corners. On a canted curve the value is held against sections cut every 5 mm.

Mutants: measuring the boxes again fails the ramp at 30 and 60 degrees; leaving out the search between the
regular stations (`_Solids.between`) fails the turned plate and the bar."""

from __future__ import annotations

import math
from importlib import resources

import numpy as np
import pytest

from coypu_design.checks.clearance import CHECK, _Outline
from coypu_design.checks.objects import (
    CheckObject,
    Planes,
    box_arrays,
    cut_solid,
    is_convex,
    item_bounds,
    primitive_bounds,
    signed_distance,
    world_boxes,
)
from coypu_design.checks.registry import run
from coypu_design.checks.solids import SEARCH_M, convex_outline, convex_parts, refined
from coypu_design.placement.item import load_item, polygon_area
from coypu_design.placement.pose import as_matrix, matrix_of
from coypu_design.placement.primitives import primitive_mesh
from coypu_kernel.lrs import frames
from fixtures.synthetic.check_objects import ARC_STATION, curve, example_pack, of, plan_frame, straight, view

LOW_HALF = 1.5  # the example outline's half width between 0.1 m and 0.6 m above the top of rail
CORNER = np.array([1.7, 1.1])
CLEARANCE = 0.1
MM = 1e-3

HEAD = """schema: coypu/item/1
name: shape
kind: equipment
modes: [heavy_rail]
anchoring: lrs
height_ref: top_of_rail
follows: level
licence: CC0-1.0
attribution: COYPU Builder project
geometry:
"""


def _item(geometry: str):
    return load_item(HEAD + geometry, source="shape")


def _placed(item, alignment, s, y, z=0.0, turn=0.0, parameters=None, boxes_only=False) -> CheckObject:
    """The item beside the track at `s`: its origin `y` to the left and `z` up, turned by `turn` in plan."""
    origin, tangent, left = plan_frame(alignment, s)
    heading = math.atan2(tangent[1], tangent[0])
    pose = matrix_of(origin + y * left + np.array([0.0, 0.0, z]), [0.0, 0.0, heading + turn])
    bounds = item_bounds(item.resolve(parameters))
    boxes = world_boxes(pose, bounds)
    if boxes_only:
        boxes = tuple(type(box)(box.centre, box.axes, box.half) for box in boxes)
    return CheckObject("o", "guid-o", "placed", "equipment", boxes=boxes)


def _gauge(ev, item, *place, **more):
    return of(run(view({"d": ev}, [_placed(item, ev.alignment, *place, **more)]), example_pack()), CHECK)


def _ramp():
    text = (resources.files("coypu_design.placement") / "catalogue/crossing_ramp.yaml").read_text("utf-8")
    return load_item(text, source="crossing_ramp")


# --- the ramp of F431 ---------------------------------------------------------------------------------------


@pytest.mark.parametrize("angle", [0.0, 30.0, 60.0])
@pytest.mark.parametrize("gap", [-0.05, 0.05, 0.099, 0.101, 0.5])
def test_a_ramp_beside_a_skew_crossing_is_measured_to_its_own_edge(angle, gap):
    """The road meets the track `angle` from square, and the ramp's end runs along the track at `gap` from the
    outline, whatever the angle: its corners stick out of nothing but its box."""
    ev = straight()
    skew = math.tan(math.radians(angle))
    length, reach = 2.0 + 3.0 * skew, LOW_HALF + gap
    turn = -math.pi / 2.0 + math.radians(angle)  # +x of the ramp runs along the road, towards the track
    out = length * math.cos(math.radians(angle))
    found = _gauge(
        ev, _ramp(), 500.3, reach + out, 0.4, turn, parameters={"length": length, "skew": skew, "width": 6.0}
    )
    if gap >= CLEARANCE:
        assert found == []
        return
    (issue,) = found
    assert issue.value == pytest.approx(gap, abs=MM)


@pytest.mark.parametrize("angle", [30.0, 60.0])
def test_the_ramps_box_alone_would_be_reported(angle):
    ev = straight()
    skew = math.tan(math.radians(angle))
    length = 2.0 + 3.0 * skew
    place = (500.3, LOW_HALF + 0.5 + length * math.cos(math.radians(angle)), 0.4)
    turn = -math.pi / 2.0 + math.radians(angle)
    parameters = {"length": length, "skew": skew, "width": 6.0}
    assert _gauge(ev, _ramp(), *place, turn, parameters=parameters) == []
    assert len(_gauge(ev, _ramp(), *place, turn, parameters=parameters, boxes_only=True)) == 1


# --- a post and a plate -------------------------------------------------------------------------------------


@pytest.mark.parametrize("sides", [6, 16])
@pytest.mark.parametrize("turn", [0.0, 11.0, 45.0])
def test_a_post_is_the_prism_of_its_sides(sides, turn):
    """The corner nearest the track is the one nearest to the direction square to it."""
    radius, centre = 0.4, LOW_HALF + 0.42
    item = _item(f"  - cylinder: {{radius: {radius}, height: 0.5, segments: {sides}}}\n")
    corners = math.radians(turn) + 2.0 * math.pi * np.arange(sides) / sides
    expected = centre - radius * float(np.max(-np.sin(corners))) - LOW_HALF
    ev = straight()
    (issue,) = _gauge(ev, item, 500.0, centre, 0.05, math.radians(turn))
    assert issue.value == pytest.approx(expected, abs=MM)


@pytest.mark.parametrize("gap", [-0.04, 0.04])
@pytest.mark.parametrize("turn", [10.0, 30.0, 75.0])
def test_a_turned_plate_is_measured_at_its_corner_between_two_stations(turn, gap):
    along, thick = 5.0, 0.3
    item = _item(
        f"  - plate: {{outline: {{rectangle: {{width: {along}, height: 0.4}}}}, thickness: {thick}}}\n"
        "    rotation: [0, 0, 90]\n"
    )
    a = math.radians(turn)
    # turned by 90 degrees, the plate runs along x and its thickness lies between y = 0 and y = thick
    lowest = min(x * math.sin(a) + y * math.cos(a) for x in (-along / 2, along / 2) for y in (0.0, thick))
    ev = straight()
    (issue,) = _gauge(ev, item, 500.37, LOW_HALF + gap - lowest, 0.35, a)
    assert issue.value == pytest.approx(gap, abs=MM)
    assert issue.args["at"] == pytest.approx(500.37 - along / 2 * math.cos(a), abs=0.31)


def test_a_bar_that_passes_the_outlines_corner_is_measured_where_it_passes():
    """The bar runs 2 m along the track while it climbs past (1.7, 1.1) at 0.05 m, 0.875 m from its start: its
    distance is that of the corner from the bar's line in the section, less half the bar."""
    normal = math.radians(-10.0)  # between the normals of the two edges that meet at the corner
    n, d = np.array([math.cos(normal), math.sin(normal)]), np.array([-math.sin(normal), math.cos(normal)])
    start, end = CORNER + 0.05 * n - 0.7 * d, CORNER + 0.05 * n + 0.9 * d
    size = 0.0005
    profile = f"[[-{size}, -{size}], [{size}, -{size}], [{size}, {size}], [-{size}, {size}]]"
    path = f"[[0, {start[0]}, {start[1]}], [2, {end[0]}, {end[1]}]]"
    item = _item(f"  - sweep: {{profile: {profile}, path: {path}}}\n")
    ev = straight()
    (issue,) = _gauge(ev, item, 500.0, 0.0)
    assert issue.value == pytest.approx(0.05 - size, abs=MM)
    assert issue.args["at"] == pytest.approx(500.875, abs=0.1)


@pytest.mark.parametrize("cant", [0.0, 150.0])
def test_on_a_curve_the_value_is_the_least_of_sections_cut_every_5_mm(cant):
    ev = curve(cant)
    item = _item(
        "  - plate: {outline: {triangle: {width: 4, height: 1.2}}, thickness: 0.2}\n"
        "    rotation: [0, 20, 55]\n"
        "  - frustum: {radius_bottom: 0.3, radius_top: 0.1, height: 2, segments: 9}\n"
        "    translation: [1.4, 0.2, 0]\n"
        "    rotation: [15, 10, 0]\n"
    )
    place = (ARC_STATION + 0.21, 2.6, 0.3)
    (issue,) = _gauge(ev, item, *place)
    obj = _placed(item, ev.alignment, *place)
    pack = example_pack()
    outline = _Outline(np.asarray(pack.gauge("heavy_rail", 160.0)), pack.widening_of("heavy_rail", 160.0))
    fr = frames(ev.alignment, np.arange(ARC_STATION - 4.0, ARC_STATION + 5.0, 0.005))
    planes = Planes.of_frames(fr)
    least = np.inf
    for index in range(len(obj.arrays)):
        for station in range(len(fr.curvature)):
            polygon = cut_solid(obj.arrays.solid(index), planes, station)
            if polygon is not None:
                least = min(least, signed_distance(polygon, outline.at(float(fr.curvature[station]))))
    assert least - 2.0 * MM <= issue.value <= least + SEARCH_M  # half a step of 5 mm at a slope below 0.8


# --- the hulls and the search -------------------------------------------------------------------------------

EVERY_KIND = """  - box: {size: [1, 2, 3]}
  - cylinder: {radius: 0.3, height: 2, segments: 7}
    rotation: [20, 30, 0]
  - extrusion: {profile: [[0, 0], [2, 0], [2, 0.2], [0.2, 0.2], [0.2, 1], [0, 1]], length: 1.5}
  - sweep: {profile: [[-0.1, -0.1], [0.1, -0.1], [0, 0.2]], path: [[0, 0, 0], [2, 0, 0], [1.9, 2, 1]]}
    translation: [1, 1, 1]
  - frustum: {radius_bottom: 0.4, radius_top: 0, height: 1, segments: 9}
  - sphere: {radius: 0.5, segments: 9, rings: 5, from: 0, to: 120}
  - tube: {radius: 0.5, inner_radius: 0.3, height: 0.4, segments: 11}
  - plate: {outline: {triangle: {width: 1, height: 0.8}}, thickness: 0.05, corner: 0.1}
    rotation: [0, 0, 45]
  - plate: {outline: {rectangle: {width: 1, height: 0.8}}, thickness: 0.05}
"""


def test_a_hull_reaches_as_far_as_its_mesh_in_every_direction_and_never_out_of_its_box():
    rng = np.random.default_rng(292)
    directions = rng.normal(size=(60, 3))
    boxed = 0
    for primitive in _item(EVERY_KIND).resolve().primitives:
        bounds = primitive_bounds(primitive)
        arrays = box_arrays(world_boxes(np.eye(4), bounds))
        mesh = primitive_mesh(primitive)[0]
        assert (arrays.solids() @ directions.T).max(axis=0) == pytest.approx(
            (mesh @ directions.T).max(axis=0), abs=1e-9
        ), primitive.kind
        for local in bounds:
            boxed += local.hull is None
            if local.hull is not None:
                assert np.all(np.abs(local.hull.points) <= (np.array(local.hi) - local.lo) / 2.0 + 1e-9)
    assert boxed == 2  # the box and the rectangular plate are their own outline


def test_a_section_of_a_hull_is_its_convex_outline():
    square = np.array([[0.0, 0.0], [1.0, 0.0], [0.5, 0.0], [1.0, 1.0], [0.0, 1.0], [0.4, 0.4], [0.0, 0.0]])
    assert convex_outline(square).tolist() == [[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]]
    cylinder = _item("  - cylinder: {radius: 1, height: 2, segments: 8}\n").resolve().primitives[0]
    (box,) = world_boxes(as_matrix(cylinder.transform), primitive_bounds(cylinder))
    planes = Planes(*(np.array([v], dtype=np.float64) for v in ([0, 0, 1], [0, 0, 1], [1, 0, 0], [0, 1, 0])))
    section = cut_solid(box_arrays([box]).solid(0), planes, 0)
    assert len(section) == 8
    assert np.hypot(*section.T) == pytest.approx(np.ones(8))


def test_an_outline_that_is_not_convex_is_the_union_of_its_convex_parts():
    outline = np.asarray(example_pack().gauge("heavy_rail", 160.0))
    parts = [outline[part] for part in convex_parts(outline)]
    assert len(parts) == 2  # the low part and the wide one above it
    assert all(is_convex(part) for part in parts)
    assert sum(abs(polygon_area(part)) for part in parts) == pytest.approx(abs(polygon_area(outline)))
    assert len(convex_parts(np.array([[0, 0], [2, 0], [2, 1], [1, 2], [0, 1]], dtype=float))) == 1


def test_the_search_finds_the_least_of_a_convex_distance_and_stops_when_nothing_can_be_below():
    asked = []

    def distance(s: float) -> np.ndarray:
        asked.append(s)
        return np.array([1.0, 1.0]) * (0.02 + abs(s - 3.123) * 0.3)

    samples = np.array([0.0, 2.0, 5.0, 6.0])
    values = np.array([distance(s) for s in samples])
    asked.clear()
    found = refined(samples, values, distance, 0.1)
    assert min(value for _s, value in found) == pytest.approx(0.02, abs=SEARCH_M)
    assert len(asked) <= 3
    asked.clear()
    assert refined(samples, values + 1.0, distance, 0.1) == [] and not asked
