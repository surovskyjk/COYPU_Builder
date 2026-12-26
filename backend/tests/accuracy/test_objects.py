"""What stands beside a track (T-309, contract 1): the ends of a turnout, parallel tracks, a platform's edge,
an overhead wire, a mast's distance from the vehicle's outline, a break of the chainage, and the Kralupy line
from its file, each against the second method or a triangle worked out here."""

from __future__ import annotations

import math
import re
import xml.etree.ElementTree as ElementTree
from importlib import resources

import numpy as np
import pytest

from accuracy.cases import GRID_E, GRID_N, all_cases
from accuracy.check import within
from accuracy.reference import Chain, Element, Profile
from coypu_design.alignment.alignment_design import ChainageBreak, evaluate_full
from coypu_design.alignment.chainage import displayed_station
from coypu_design.alignment.parallel import SpacingRule, derive_parallel_full
from coypu_design.checks import run
from coypu_design.checks.clearance import CHECK
from coypu_design.junctions import JunctionPlacement, load_family, solve
from coypu_design.systems import platform, wires
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.geometry.horizontal import HorizontalAlignment
from coypu_kernel.geometry.line import Line
from coypu_model.anchor import LrsAnchor
from fixtures.synthetic.check_objects import ARC_STATION, curve, example_pack, of, upright, view

CASES = {case.name: case for case in all_cases()}


def canted_point(case, station: float, y: float, z: float) -> np.ndarray:
    """The place `y` across the track plane and `z` square to it, from the chain, the profile and the cant."""
    e, n, heading, bend = case.chain.at(station)
    step = 0.01
    pitch = math.atan(
        (case.profile.height(station + step) - case.profile.height(station - step)) / (2 * step)
    )
    cant = float(case.alignment.cant.cant(np.array([station]))[0]) / 1500.0
    tilt = -math.copysign(math.asin(cant), bend)
    left = np.array([-math.sin(heading), math.cos(heading), 0.0])
    up = np.array(
        [-math.sin(pitch) * math.cos(heading), -math.sin(pitch) * math.sin(heading), math.cos(pitch)]
    )
    centre = np.array([e, n, case.profile.height(station) + 0.75 * cant * math.cos(pitch)])
    across = left * math.cos(tilt) + up * math.sin(tilt)
    square = up * math.cos(tilt) - left * math.sin(tilt)
    return centre + y * across + z * square


@pytest.mark.parametrize("name", ["main_line", "reverse_clothoid", "tram"])
def test_a_platforms_edge_stays_at_its_offset_and_height_with_the_cant(name):
    case = CASES[name]
    stations = np.linspace(case.chain.station + 1.0, case.chain.end - 1.0, 60)
    anchor = LrsAnchor("t", float(stations[0]), 1.67, 0.55, 0.0)
    found = platform.edge(case.alignment, anchor, float(stations[-1] - stations[0]), stations)
    exact = np.array([canted_point(case, float(s), 1.67, 0.55) for s in stations])
    within("a platform's edge", 1e3 * float(np.linalg.norm(found - exact, axis=1).max()), 0.01)


@pytest.mark.parametrize("name", ["main_line", "reverse_clothoid", "tram"])
def test_a_contact_wire_is_where_a_leaning_collector_meets_it(name):
    """Measured level, the wire of a curve of 150 mm cant hung 0.55 m beside the middle of the collector."""
    case, height = CASES[name], 5.5
    joints = case.chain.joints()
    arcs = [k for k, element in enumerate(case.chain.elements) if element.kind == "arc"]
    stations = [0.5 * (joints[k] + joints[k + 1]) for k in arcs]
    offsets = wires.staggers(case.alignment, stations, 0.2)
    points = wires.supports(
        case.alignment, stations, *wires.leaned(case.alignment, stations, offsets, height)
    )
    worst_across = worst_height = 0.0
    for s, y, point in zip(stations, offsets, points, strict=True):
        bend = case.chain.at(s)[3]
        assert y * bend < 0.0, "the stagger lies to the outside"
        origin, across = canted_point(case, s, 0.0, 0.0), canted_point(case, s, 1.0, 0.0)
        square = canted_point(case, s, 0.0, 1.0)
        worst_across = max(worst_across, abs(float((point - origin) @ (across - origin)) - y))
        worst_height = max(worst_height, abs(float((point - origin) @ (square - origin)) - height))
    within("a contact wire across the collector", 1e3 * worst_across, 1.0)
    within("a contact wire's height over the rails", 1e3 * worst_height, 10.0)


@pytest.mark.parametrize("direction", [1, -1])
@pytest.mark.parametrize("hand", ["left", "right"])
def test_a_turnouts_end_is_the_triangles(hand, direction):
    """1:9, R 300 m on a straight in the grid: the leg ends at a + b·cos α along and b·sin α across."""
    path = resources.files("coypu_design.junctions") / "catalogue" / "heavy_rail_turnout_r300_1in9.yaml"
    family, heading = load_family(path.read_bytes().decode("utf-8")), 0.7
    line = HorizontalAlignment((Line(GRID_E, GRID_N, heading, 600.0),), station_start=100.0)
    placed = JunctionPlacement("turnout", "main", 400.0, hand=hand, direction=direction)
    solution = solve(family, placed, {"main": Alignment.flat(line)})
    leg = evaluate_full(solution.legs[0].design).alignment.horizontal
    angle, tangent = math.atan2(1.0, 9.0), 300.0 * math.tan(math.atan2(1.0, 9.0) / 2.0)
    run_heading = heading + (math.pi if direction < 0 else 0.0)
    side = 1.0 if hand == "left" else -1.0
    along, across = tangent * (1.0 + math.cos(angle)), side * tangent * math.sin(angle)
    start_e = GRID_E + 300.0 * math.cos(heading)
    start_n = GRID_N + 300.0 * math.sin(heading)
    e = start_e + along * math.cos(run_heading) - across * math.sin(run_heading)
    n = start_n + along * math.sin(run_heading) + across * math.cos(run_heading)
    found = leg.point(np.array([leg.station_end]))[0]
    within("a turnout's end", 1e3 * math.hypot(found[0] - e, found[1] - n), 0.01)
    turned = math.remainder(
        float(leg.heading(leg.station_end)[0]) - run_heading - side * angle, 2.0 * math.pi
    )
    within("a turnout's bearing at its end", abs(turned) * 200.0 / math.pi, 1e-6, "gon")


@pytest.mark.parametrize("name", ["main_line", "tram"])
def test_a_parallel_track_keeps_its_spacing_where_the_track_is_straight_or_round(name):
    """In a transition two clothoids are not a parallel curve: the least spacing there is stated apart."""
    case = CASES[name]
    spacing = 4.0 if name == "main_line" else 3.0
    derived = derive_parallel_full(case.design, SpacingRule(spacing), 1)
    middle, ramp = 0.0, 0.0
    line = derived.alignment.horizontal
    joints = case.chain.joints()
    for s in np.linspace(line.station_start, line.station_end, 240)[2:-2]:
        station, offset = case.chain.nearest(*(float(v) for v in line.point(np.array([s]))[0]))
        k = max(0, min(len(case.chain.elements), sum(1 for j in joints if j <= station)) - 1)
        inside = joints[k] + 1.0 < station < joints[k + 1] - 1.0
        if case.chain.elements[k].kind in ("line", "arc") and inside:
            middle = max(middle, abs(offset - spacing))
        else:
            ramp = max(ramp, abs(offset - spacing))
    within("the spacing on straights and arcs", 1e3 * middle, 1.0)
    within("the spacing in transitions", 1e3 * ramp, 10.0)


@pytest.mark.parametrize("cant", [0.0, 150.0])
def test_a_masts_distance_from_the_outline_is_the_triangles(cant):
    """R 300 m to the left; the example outline is 1.7 m wide between 1.1 and 3.6 m high, 0.1 m more
    in the curve."""
    turn, face = math.asin(cant / 1500.0), 1.85 if cant == 0.0 else 2.1
    corners = [(1.8, 1.1), (1.8, 3.6), (1.3, 4.6)]
    reach = max(y * math.cos(turn) + z * math.sin(turn) for y, z in corners)
    # the mast is 0.3 m long and square to the track at its middle: its ends are nearer to the bent axis
    near = 300.0 - math.hypot(300.0 - face, 0.15)
    evaluation = curve(cant)
    mast = upright("m", evaluation.alignment, ARC_STATION, face)
    [issue] = of(run(view({"d": evaluation}, [mast]), example_pack()), CHECK)
    within("a mast's distance from the outline", 1e3 * abs(issue.value - (near - reach)), 1.0)


def test_a_break_of_the_chainage_shifts_what_is_shown_and_nothing_else():
    breaks = (ChainageBreak(400_100.0, 400_100.0, 13_000.0), ChainageBreak(400_900.5, 13_800.5, 13_750.25))
    shown = [displayed_station(breaks, s) for s in (400_099.999, 400_100.0, 400_500.125, 401_000.0)]
    exact = [400_099.999, 13_000.0, 13_400.125, 13_849.75]
    worst = max(abs(a - b) for a, b in zip(shown, exact, strict=True))
    within("a chainage behind a break", 1e3 * worst, 0.001)


def test_the_kralupy_line_is_its_file(kralupy, kralupy_xml):
    """Each element is drawn from its file's own start point, so the file's rounding does not add up."""
    space = "{http://www.landxml.org/schema/LandXML-1.2}"
    line = ElementTree.parse(kralupy_xml).getroot().find(f".//{space}Alignment")

    def place(node, tag):
        x, y = (float(value) for value in node.find(space + tag).text.split()[:2])
        return -y, -x  # the file's X points south and its Y west

    alignment = kralupy.alignment
    ends = middles = 0.0
    for node in line.find(space + "CoordGeom"):
        s = float(node.get("staStart"))
        (e0, n0), (e1, n1) = place(node, "Start"), place(node, "End")
        hand = {"ccw": 1.0, "cw": -1.0}.get(node.get("rot"), 0.0)
        if node.tag == space + "Line":
            length = math.hypot(e1 - e0, n1 - n0)
            element = Element("line", length)
        elif node.tag == space + "Curve":
            radius = float(node.get("radius"))
            length = 2.0 * radius * math.asin(math.hypot(e1 - e0, n1 - n0) / 2.0 / radius)
            element = Element("arc", length, hand / radius, hand / radius)
        else:
            length = float(node.get("length"))
            ends_of = (node.get("radiusStart"), node.get("radiusEnd"))
            k0, k1 = (0.0 if radius == "INF" else hand / float(radius) for radius in ends_of)
            element = Element("clothoid", length, k0, k1)
        whole = element.step(length)  # the chord's own bearing gives the start heading
        heading = math.atan2(n1 - n0, e1 - e0) - math.atan2(whole.imag, whole.real)
        chain = Chain(e0, n0, heading, s, (element,))
        for part in (0.0, 0.25, 0.5, 0.75, 0.999999):
            e, n, _, _ = chain.at(s + part * length)
            found = alignment.horizontal.point(np.array([s + part * length]))[0]
            apart = math.hypot(found[0] - e, found[1] - n)
            if part in (0.0, 0.999999):
                ends = max(ends, apart)
            else:
                middles = max(middles, apart)
    within("Kralupy: the elements' ends", 1e3 * ends, 1.0)
    within("Kralupy: the points between", 1e3 * middles, 1.0)
    rows = line.find(f"{space}Profile/{space}ProfAlign")
    curves = {}
    for node in rows.iter(space + "ParaCurve"):
        s, _h = (float(value) for value in node.text.split())
        curves[s] = float(node.get("length"))
    points = [tuple(float(value) for value in node.text.split()) for node in rows.iter(space + "PVI")]
    vertices = []
    for k, (s, h) in enumerate(points):
        radius = 0.0
        if s in curves:
            (sa, ha), (sb, hb) = points[k - 1], points[k + 1]
            radius = curves[s] / abs((hb - h) / (sb - s) - (h - ha) / (s - sa))
        vertices.append((s, h, radius))
    profile = Profile(tuple(vertices))
    stations = np.linspace(points[0][0], points[-1][0], 4_000)
    # three vertical curves of the file overlap from 16 531 to 16 792 m, so there is no one height to compare
    stations = stations[(stations < 16_531.0) | (stations > 16_792.0)]
    found = alignment.vertical.elevation(stations)
    worst = max(abs(h - profile.height(float(s))) for h, s in zip(found, stations, strict=True))
    within("Kralupy: height", 1e3 * worst, 0.1)


def test_an_overlap_of_millimetres_is_not_told_as_none():
    """A parallel on the right of a reverse curve with no straight is refused for 10 mm of overlap."""
    refused = derive_parallel_full(CASES["reverse_clothoid"].design, SpacingRule(3.0), -1)
    assert re.search(r"overlap by 0\.0\d\d\d m", repr(refused))
    assert " 0.0 m" not in repr(refused)
