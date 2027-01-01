"""T-330 criteria 1 and 3 on the pure package: lengths and levels against the closed formula, the parts, the
systems, each check, the meshes and the cut of a section."""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest
from scipy.integrate import quad

import coypu_design.drainage as drainage
from coypu_design.drainage import checks
from coypu_design.drainage.checks import DrainageView, StructureRange, check
from coypu_design.drainage.cross_section import parts_at
from coypu_design.drainage.levels import Barrel, Site, lay_out, place_nodes, plan_length, surely_within
from coypu_design.drainage.mesh import solids
from coypu_design.drainage.network import (
    ALONG,
    CULVERT,
    DITCH,
    DITCH_LEVEL,
    DRAIN,
    INLET,
    JOINT,
    MANHOLE,
    OUTFALL,
    PIPE,
    SECTION_DITCH,
    SOAKAWAY,
    TRACK,
    Level,
    Link,
    Node,
    loops,
    systems,
)
from coypu_design.drainage.part import load_part, resolve
from coypu_design.drainage.section_ditch import DitchLine, stretches
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.geometry.cant import CantProfile
from coypu_kernel.geometry.clothoid import Clothoid
from coypu_kernel.geometry.horizontal import HorizontalAlignment
from coypu_kernel.geometry.line import Line
from coypu_kernel.geometry.vertical import VerticalAlignment
from coypu_kernel.messages import MessageError

GRADE = 0.012
LENGTH_TOL = 1e-3  # criterion 1
CATALOGUE = Path(drainage.__file__).parent / "catalogue"
PARTS = {
    part.name: part for part in (load_part(p.read_text(encoding="utf-8")) for p in CATALOGUE.glob("*.yaml"))
}


def track() -> Alignment:
    """200 m on a grade of 12 per mille: a straight of 50 m, then a clothoid of 150 m to a radius of 300 m."""
    horizontal = HorizontalAlignment(
        (Line(0.0, 0.0, 0.0, 50.0), Clothoid(50.0, 0.0, 0.0, 150.0, 0.0, 1.0 / 300.0))
    )
    vertical = VerticalAlignment(np.array([0.0, 200.0]), np.array([100.0, 100.0 + 200.0 * GRADE]))
    return Alignment(horizontal, vertical, CantProfile(np.array([0.0]), np.array([0.0])))


def node(kind=MANHOLE, s=0.0, y=4.0, depth=-1.5, **rest) -> Node:
    rest.setdefault("name", f"{kind}{s:g}")
    return Node(kind=kind, alignment_id="t", s=s, y=y, invert=Level(TRACK, depth), **rest)


def free(e, n, invert, kind=MANHOLE, **rest) -> Node:
    return Node(name=f"{kind}{e:g}", kind=kind, e=e, n=n, invert=Level("absolute", invert), **rest)


def link(a, b, kind=PIPE, **rest) -> Link:
    return Link(name=f"{a}-{b}", kind=kind, from_id=a, to_id=b, **rest)


def flat(level=100.0):
    return lambda e, n: np.full(len(np.asarray(e)), level)


def ditch(bottoms, step=25.0, edge=0.5) -> DitchLine:
    """A ditch 6 m from the axis with a bottom at each `step`; None where there is none."""
    count = len(bottoms)
    low = np.array([np.nan if b is None else b for b in bottoms])
    kind = np.where(np.isnan(low), -1, 0)
    return DitchLine(np.arange(count) * step, np.full(count, 6.0), low, low + edge, kind)


def site(left=None, ground=None, **rest) -> Site:
    ditches = {} if left is None else {"t": (left, ditch([None] * 9))}
    return Site({"t": track()}, ditches, ground=ground, **rest)


SIZES = {PIPE: "pipe_300", DRAIN: "drain_150", DITCH: "ditch_trapezoid", MANHOLE: "manhole_1000"} | {
    INLET: "inlet_500",
    OUTFALL: "outfall_headwall",
    SOAKAWAY: "soakaway_crates",
}


def view(nodes, links, on=None, structures=()) -> DrainageView:
    on = on or site()
    forms = {}
    for held in (nodes, links):
        for key, item in held.items():
            if item.kind in SIZES:
                part = PARTS[SIZES[item.kind]]
                forms[key] = (part.form, resolve(part, dict(item.parameters)))
    layout = lay_out(nodes, links, forms, on)
    return DrainageView(nodes, links, layout, on.alignments, {"t": "Track"}, structures), forms


def found(nodes, links, on=None, structures=()) -> set[str]:
    return {issue.key for issue in check(view(nodes, links, on, structures)[0])}


def exact(y0, y1, s0=20.0, s1=180.0) -> float:
    """The plan length of a line beside the track, by an integration of its own."""

    def speed(s):
        curvature = max(s - 50.0, 0.0) / 150.0 / 300.0
        y = y0 + (y1 - y0) * (s - s0) / (s1 - s0)
        return math.hypot(1.0 - curvature * y, (y1 - y0) / (s1 - s0))

    return quad(speed, s0, 50.0, epsabs=1e-10)[0] + quad(speed, 50.0, s1, epsabs=1e-10)[0]


# --- criterion 1 -------------------------------------------------------------------------------------------


@pytest.mark.parametrize(("y0", "y1"), [(4.0, 4.0), (-4.0, -4.0), (3.0, 9.0), (6.0, -6.0)])
@pytest.mark.parametrize("downhill", [True, False])
def test_a_link_beside_a_clothoid_on_a_grade_has_the_closed_formulas_length_and_levels(y0, y1, downhill):
    nodes = {"a": node(s=20.0, y=y0), "b": node(s=180.0, y=y1)}
    ends = ("b", "a") if downhill else ("a", "b")
    laid = view(nodes, {"p": link(*ends, course=ALONG)})[0].layout.links["p"]
    assert laid.length == pytest.approx(exact(y0, y1), abs=LENGTH_TOL)
    fall = 160.0 * GRADE * (1.0 if downhill else -1.0)
    assert laid.invert_from - laid.invert_to == pytest.approx(fall, abs=1e-9)
    assert laid.gradient == pytest.approx(1000.0 * fall / exact(y0, y1), abs=1e-3)
    level, _s = laid.at(laid.length / 2.0)
    assert level[2] == pytest.approx((laid.invert_from + laid.invert_to) / 2.0, abs=1e-9)
    steps = np.linalg.norm(np.diff(laid.line[:, :2], axis=0), axis=1)
    assert float(steps.sum()) == pytest.approx(laid.length, abs=LENGTH_TOL)


def test_a_straight_link_has_the_distance_between_its_nodes_and_its_drops():
    nodes = {"a": node(s=20.0), "b": node(s=180.0)}
    laid = view(nodes, {"p": link("b", "a", drop_from_m=0.2, drop_to_m=0.5)})[0].layout.links["p"]
    alignment = track()
    ends = [
        np.asarray(alignment.horizontal.point(s)) + 4.0 * np.array([-math.sin(h), math.cos(h)])
        for s in (20.0, 180.0)
        for h in np.atleast_1d(alignment.horizontal.heading(s))
    ]
    assert laid.length == pytest.approx(float(np.linalg.norm(ends[1] - ends[0])), abs=LENGTH_TOL)
    assert laid.invert_from == pytest.approx(100.0 + 180.0 * GRADE - 1.5 + 0.2, abs=1e-9)
    assert laid.invert_to == pytest.approx(100.0 + 20.0 * GRADE - 1.5 + 0.5, abs=1e-9)


@pytest.mark.parametrize("course", ["straight", "along"])
def test_a_link_taken_as_short_without_laying_it_out_is_short(course):
    on = site()
    taken = 0
    for s0, s1 in [(20.0, 180.0), (180.0, 20.0), (60.0, 60.0), (60.0, 61.0)]:
        for y0, y1 in [(4.0, 4.0), (-60.0, 30.0), (0.0, 90.0), (-90.0, -90.0)]:
            a, b, joined = node(s=s0, y=y0), node(s=s1, y=y1), link("a", "b", course=course)
            placed = place_nodes({"a": a, "b": b}, on)
            length = plan_length(joined, placed["a"], placed["b"], on)
            for limit in np.linspace(1.0, 800.0, 200):
                if surely_within(joined, a, b, on, float(limit)):
                    taken += 1
                    assert length <= limit
    assert taken > 1000
    assert not surely_within(
        link("a", "b"), free(0.0, 0.0, 1.0), free(1.0, 0.0, 1.0), on, 1e9
    )  # says nothing


def test_a_ditch_through_plan_points_has_the_length_of_its_line():
    nodes = {"a": free(0.0, 0.0, 99.0), "b": free(30.0, 40.0, 98.0, OUTFALL)}
    laid = view(nodes, {"d": link("a", "b", DITCH, points=((30.0, 0.0),))})[0].layout.links["d"]
    assert laid.length == pytest.approx(70.0, abs=1e-9)
    assert laid.at(30.0)[0][2] == pytest.approx(99.0 - 30.0 / 70.0, abs=1e-9)


def test_depths_are_those_below_the_surface_and_a_culvert_takes_its_barrel():
    on = site(ground=flat(), barrels={"c": Barrel(((0.0, 0.0), (0.0, 12.0)), (98.0, 97.9))})
    nodes = {"a": free(0.0, 13.0, 99.0), "b": free(0.0, 25.0, 98.0), "o": free(0.0, -1.0, 97.0, OUTFALL)}
    links = {"p": link("b", "a"), "c": link("a", "o", CULVERT, structure_id="c")}
    layout = view(nodes, links, on)[0].layout
    assert layout.links["p"].depths == pytest.approx((1.0, 2.0))
    assert layout.nodes["a"].depth == pytest.approx(1.0)
    barrel = layout.links["c"]
    assert (barrel.invert_from, barrel.invert_to) == pytest.approx((97.9, 98.0))
    assert barrel.length == pytest.approx(12.0)


# --- parts and the network ---------------------------------------------------------------------------------


def test_the_built_in_parts_cover_every_form_and_a_wrong_one_is_refused():
    assert len(PARTS) == 14
    assert {p.form for p in PARTS.values()} == {
        "ditch", "channel", "drain", "pipe", "manhole", "inlet", "soakaway", "outfall"
    }  # fmt: skip
    text = PARTS["pipe_300"].text
    cases = {
        "drainage.parameter_missing": text.replace("  wall_m", "  # wall_m"),
        "drainage.parameter": text.replace("inner_diameter_m: 0.3", "inner_diameter_m: 0"),
        "drainage.parts_too_large": text.replace("inner_diameter_m: 0.3", "inner_diameter_m: 3"),
        "drainage.parameter_unknown": text.replace("  wall_m", "  porosity: 0.4\n  wall_m"),
        "drainage.definition": text.replace("form: pipe", "form: hose"),
        "drainage.shaft_plan": PARTS["manhole_1000"].text.replace("  inner_diameter_m", "  # d"),
    }
    for key, wrong in cases.items():
        with pytest.raises(MessageError) as error:
            load_part(wrong)
        assert error.value.key == key
    with pytest.raises(MessageError, match="no parameter"):
        resolve(PARTS["pipe_300"], {"headwall_width_m": 1.0})


def test_systems_are_joined_links_with_the_outfalls_they_run_into():
    nodes = {k: free(0, 0, 0) for k in "abcd"} | {"o": free(0, 0, 0, OUTFALL), "x": free(0, 0, 0, OUTFALL)}
    links = {"1": link("a", "b"), "2": link("b", "o"), "3": link("x", "c")}
    first, second = systems(nodes, links)
    assert (first.nodes, first.links, first.outlets) == (("a", "b", "o"), ("1", "2"), ("o",))
    assert (second.nodes, second.outlets) == (("c", "x"), ())  # water leaves its outfall, it is no way out


def test_a_loop_is_one_knot_of_links():
    links = {"1": link("a", "b"), "2": link("b", "c"), "3": link("c", "a"), "4": link("c", "d")}
    assert loops(links) == (("1", "2", "3"),)
    assert loops({k: v for k, v in links.items() if k != "3"}) == ()


def test_stretches_run_downhill_from_every_high_point_to_every_low_one():
    line = ditch([99.0, 98.5, 98.0, 98.4, 99.2, 98.9, None, 98.0, 98.0])
    found = [(s.upper, s.lower) for s in stretches(line, (), None, None)]
    assert found == [(0.0, 50.0), (100.0, 50.0), (100.0, 125.0), (175.0, 200.0)]
    assert stretches(line, ((0.0, 50.0), (50.0, 100.0), (100.0, 125.0), (175.0, 200.0)), None, None) == ()


# --- contract 7: each check fires and does not --------------------------------------------------------------


def test_a_system_without_an_outfall_or_a_soakaway_has_no_outlet():
    nodes = {"a": free(0, 0, 99.0), "b": free(50, 0, 98.0)}
    links = {"p": link("a", "b")}
    assert found(nodes, links) == {checks.NO_OUTLET}
    for kind in (OUTFALL, SOAKAWAY):
        assert found(nodes | {"b": free(50, 0, 98.0, kind)}, links) == set()


def test_water_that_runs_in_a_circle_is_a_loop():
    nodes = {"a": free(0, 0, 99.0), "b": free(50, 0, 98.0), "c": free(50, 50, 97.0)}
    nodes["o"] = free(90, 50, 96.0, OUTFALL)
    links = {"1": link("a", "b"), "2": link("b", "c"), "3": link("c", "o")}
    assert checks.LOOP not in found(nodes, links)
    assert checks.LOOP in found(nodes, links | {"4": link("c", "a")})


def test_a_link_that_rises_runs_back():
    nodes = {"a": free(0, 0, 98.0), "o": free(50, 0, 98.0, OUTFALL)}
    links = {"p": link("a", "o")}
    assert found(nodes, links) == set()  # level is not back
    assert found(nodes | {"a": free(0, 0, 97.9)}, links) == {checks.RUNS_BACK}


def test_a_v_shaped_ditch_has_a_low_point_until_an_inlet_or_an_outfall_stands_there():
    on = site(ditch([99.0, 98.5, 98.0, 98.4, 99.2]))
    at_ditch = {"alignment_id": "t", "y": 6.0, "invert": Level(DITCH_LEVEL)}
    ends = {k: Node(k, JOINT, s=s, **at_ditch) for k, s in (("a", 0.0), ("b", 100.0))}
    links = {
        "l": link("a", "m", SECTION_DITCH, side="L", course=ALONG),
        "r": link("b", "m", SECTION_DITCH, side="L", course=ALONG),
    }
    joint = ends | {"m": Node("m", JOINT, s=50.0, **at_ditch)}
    assert found(joint, links, on) == {checks.LOW_POINT, checks.NO_OUTLET}
    for kind in (INLET, OUTFALL):
        with_way_out = ends | {"m": Node("m", kind, s=50.0, **at_ditch)}
        assert checks.LOW_POINT not in found(with_way_out, links, on)
    through = {"d": link("a", "b", SECTION_DITCH, side="L", course=ALONG)}
    issues = check(view(ends, through, on)[0])
    sag = next(i for i in issues if i.key == checks.LOW_POINT)
    assert (sag.s_from, sag.args["value"]) == pytest.approx((50.0, 1.0))


def test_a_pipe_whose_crown_or_a_manhole_whose_top_is_over_the_ground_is_above_ground():
    on = site(ground=flat())
    nodes = {"a": free(0, 0, 99.0), "o": free(50, 0, 98.0, OUTFALL)}
    links = {"p": link("a", "o")}
    assert found(nodes, links, on) == set()
    assert found(nodes | {"a": free(0, 0, 99.9)}, links, on) == {checks.ABOVE_GROUND}
    proud = free(0, 0, 99.0, top=Level("absolute", 100.3))
    assert found(nodes | {"a": proud}, links, on) == {checks.ABOVE_GROUND}
    out_at_the_end = free(50, 0, 98.9, OUTFALL)
    bank = site(ground=lambda e, n: np.where(np.asarray(e) > 48.0, 98.9, 100.0))
    assert found(nodes | {"o": out_at_the_end}, links, bank) == set()


def test_a_pipe_comes_to_light_where_an_open_ditch_starts_and_not_where_one_ends():
    on = site(ground=lambda e, n: np.where(np.abs(np.asarray(e) - 50.0) < 4.0, 98.0, 100.0))
    nodes = {"a": free(0, 0, 98.5), "m": free(50, 0, 98.0), "o": free(50, 60, 97.0, OUTFALL)}
    links = {"p": link("a", "m"), "d": link("m", "o", DITCH)}
    assert checks.ABOVE_GROUND not in found(nodes, links, on)
    nodes |= {"b": free(50, -60, 99.0), "z": free(90, 0, 97.0, OUTFALL)}
    links = {"p": link("a", "m"), "d": link("b", "m", DITCH), "q": link("m", "z")}
    assert checks.ABOVE_GROUND in found(nodes, links, on)


def test_a_node_off_its_track_has_lost_it():
    nodes = {"a": node(s=150.0), "o": node(OUTFALL, s=20.0)}
    links = {"p": link("a", "o")}
    assert found(nodes, links) == set()
    assert found(nodes | {"a": node(s=250.0)}, links) == {checks.LOST_TRACK}
    assert found(nodes, links | {"c": link("a", "o", CULVERT, structure_id="gone")}) == {checks.LOST_TRACK}


def test_a_ditch_without_a_corridor_or_without_a_ditch_says_so():
    at_ditch = {"alignment_id": "t", "y": 6.0, "invert": Level(DITCH_LEVEL)}
    nodes = {"a": Node("a", JOINT, s=0.0, **at_ditch), "o": Node("o", OUTFALL, s=50.0, **at_ditch)}
    links = {"d": link("a", "o", SECTION_DITCH, side="L", course=ALONG)}
    assert found(nodes, links, site(ditch([99.0, 98.5, 98.0]))) == set()
    issues = check(view(nodes, links)[0])
    assert [i.key for i in issues] == [checks.NO_CORRIDOR]  # one for the design, not one for each
    assert found(nodes, links, site(ditch([99.0, None, 98.0]))) == {checks.NO_DITCH}


def test_a_link_through_a_bridge_or_against_a_retaining_wall_is_cut():
    bridge = StructureRange("s", "B1", "bridge", "t", 90.0, 110.0)
    nodes = {"a": node(s=150.0), "o": node(OUTFALL, s=20.0)}
    links = {"p": link("a", "o", course=ALONG)}
    assert found(nodes, links, structures=(bridge,)) == {checks.CUT_BY_STRUCTURE}
    short = {"a": node(s=80.0), "o": node(OUTFALL, s=20.0)}
    assert found(short, links, structures=(bridge,)) == set()
    aside = {"a": node(s=150.0, y=25.0), "o": node(OUTFALL, s=20.0, y=25.0)}
    assert found(aside, links, structures=(bridge,)) == set()

    face = (np.array([90.0, 110.0]), np.array([4.0, 4.0]))
    wall = StructureRange("w", "W1", "wall", "t", 90.0, 110.0, side="L", face=face)
    assert found(nodes, links, structures=(wall,)) == {checks.CUT_BY_STRUCTURE}
    before = {"a": node(s=150.0, y=2.0), "o": node(OUTFALL, s=20.0, y=2.0)}
    assert found(before, links, structures=(wall,)) == set()


def test_a_sections_ditch_is_cut_by_a_wall_on_its_side_only():
    on = site(ditch([99.0, 98.8, 98.6, 98.4, 98.2, 98.0]))
    at_ditch = {"alignment_id": "t", "y": 6.0, "invert": Level(DITCH_LEVEL)}
    nodes = {"a": Node("a", JOINT, s=0.0, **at_ditch), "o": Node("o", OUTFALL, s=125.0, **at_ditch)}
    links = {"d": link("a", "o", SECTION_DITCH, side="L", course=ALONG)}
    walls = {side: StructureRange("w", "W", "wall", "t", 40.0, 60.0, side=side) for side in "LR"}
    assert found(nodes, links, on, (walls["L"],)) == {checks.CUT_BY_STRUCTURE}
    assert found(nodes, links, on, (walls["R"],)) == set()


# --- meshes and the cut ------------------------------------------------------------------------------------


def volume(mesh) -> float:
    a, b, c = (mesh.vertices[mesh.indices[k::3]] for k in range(3))
    return float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6.0)


def whole():
    nodes = {
        "m": free(0, 0, 98.0),
        "i": free(40, 0, 97.6, INLET),
        "o": free(80, 0, 97.0, OUTFALL),
        "s": free(80, 40, 96.0, SOAKAWAY),
        "j": free(0, 40, 99.0, JOINT),
    }
    links = {
        "p": link("m", "i"),
        "q": link("i", "o"),
        "d": link("j", "s", DITCH),
        "r": link("j", "m", DRAIN),
    }
    return view(nodes, links, site(ground=flat()))


def test_every_solid_faces_outwards_and_names_its_element():
    held, forms = whole()
    drawn = solids(held.layout, forms)
    kinds = {(s.kind, s.id) for s in drawn}
    assert {("pipe", "p"), ("trench", "p"), ("manhole", "m"), ("cover", "m"), ("grating", "i")} <= kinds
    assert {("outfall", "o"), ("bore", "o"), ("soakaway", "s"), ("ditch", "d"), ("flow", "d")} <= kinds
    assert {("drain", "r"), ("arrow", "p"), ("arrow", "d")} <= kinds
    assert not any(s.id == "j" for s in drawn)
    for solid in drawn:
        mesh = solid.mesh
        assert np.isfinite(mesh.vertices).all()
        assert np.allclose(np.linalg.norm(mesh.normals, axis=1), 1.0, atol=1e-6), solid.kind
        a, b, c = (mesh.vertices[mesh.indices[k::3]] for k in range(3))
        face = np.cross(b - a, c - a)
        size = np.linalg.norm(face, axis=1)
        normal = mesh.normals[mesh.indices[0::3]]
        assert (np.einsum("ij,ij->i", face, normal)[size > 1e-9] > 0.0).all(), solid.kind
        if solid.kind in ("manhole", "outfall", "soakaway", "cover", "grating"):
            assert volume(mesh) > 0.0


def test_a_shaft_has_the_volume_of_its_part():
    held, forms = whole()
    mesh = next(s.mesh for s in solids(held.layout, forms) if s.kind == "manhole")
    v = forms["m"][1]
    side = (v["inner_diameter_m"] + 2.0 * v["wall_m"]) / 2.0
    height = 2.0 + v["sump_m"] + v["base_m"]
    assert volume(mesh) == pytest.approx(math.pi * side**2 * height, rel=0.02)


def test_a_section_cuts_a_pipe_square_and_draws_one_that_lies_in_its_plane_lengthwise():
    on = site(ground=flat(101.0))
    nodes = {"a": node(s=0.0), "b": node(s=48.0), "o": node(OUTFALL, s=48.0, y=-8.0)}
    held, forms = view(nodes, {"p": link("a", "b"), "x": link("b", "o")}, on)
    cut = {p.part: np.array(p.ring) for p in parts_at(held.layout, forms, track(), 30.0) if p.id == "p"}
    v = forms["p"][1]
    assert set(cut) == {"trench", "surround", "pipe", "bore"}
    invert = 100.0 + 30.0 * GRADE - 1.5
    assert cut["bore"][:, 1].min() == pytest.approx(invert, abs=1e-6)
    assert np.ptp(cut["trench"][:, 0]) == pytest.approx(v["trench_width_m"])
    assert cut["trench"][:, 1].max() == pytest.approx(101.0)
    assert cut["trench"][:, 1].min() == pytest.approx(invert - v["wall_m"] - v["bed_m"], abs=1e-6)
    across = parts_at(held.layout, forms, track(), 48.0)
    pipe = np.array(next(p.ring for p in across if p.id == "x" and p.part == "pipe"))
    assert (pipe[:, 0].min(), pipe[:, 0].max()) == pytest.approx((-8.0, 4.0))
    assert {p.part for p in across if p.id == "b"} == {"shaft", "bore", "cover"}
    assert {p.part for p in across if p.id == "o"} == {"headwall"}


def test_the_network_and_its_levels_name_nothing_of_a_railway():
    folder = Path(drainage.__file__).parent
    for name in ("network.py", "levels.py"):
        words = (folder / name).read_text(encoding="utf-8").lower()
        assert not [w for w in ("rail", "sleeper", "ballast", "cess", "trackbed") if w in words.split()]
