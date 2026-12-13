"""T-186 criteria 1-4, 6 and 9: the junction solver (ADR 0020 §2-§7).

Every geometric check has an independent reference: the closed forms of ADR 0020 §2 written out here from the
crossing ratio (α = atan(1/n), t = R·tan(α/2)), or a bisection on the kernel's own evaluation of the tracks.
Legs are read back through `evaluate_full`, so the solver's internal path model is never its own reference.
"""

from __future__ import annotations

import math
import statistics
import time
from dataclasses import replace
from functools import cache
from importlib import resources

import numpy as np
import pytest

from coypu_design.alignment.alignment_design import EditSpan, evaluate_full
from coypu_design.alignment.derive import derive
from coypu_design.alignment.edits import move_pi
from coypu_design.alignment.parallel import LEFT, SpacingRule, derive_parallel_full
from coypu_design.junctions import JunctionInfeasible, JunctionPlacement, load_family, remap, solve
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.geometry.arc import CircularArc
from coypu_kernel.geometry.cant import CantProfile
from coypu_kernel.geometry.clothoid import Clothoid
from coypu_kernel.geometry.horizontal import HorizontalAlignment
from coypu_kernel.geometry.line import Line
from coypu_kernel.lrs import project_xy
from timing_budget import assert_within_budget, measuring

THETA = 0.3
X0, Y0 = 1000.0, 2000.0
S0 = 100.0


@cache
def family(name: str):
    text = (
        (resources.files("coypu_design.junctions") / "catalogue" / f"{name}.yaml")
        .read_bytes()
        .decode("utf-8")
    )
    return load_family(text)


def straight(x0=X0, y0=Y0, heading=THETA, length=600.0, start=S0) -> Alignment:
    return Alignment.flat(HorizontalAlignment((Line(x0, y0, heading, length),), station_start=start))


def unit(heading: float) -> np.ndarray:
    return np.array([math.cos(heading), math.sin(heading)])


def normal(heading: float) -> np.ndarray:
    return np.array([-math.sin(heading), math.cos(heading)])


def angle_gap(a: float, b: float) -> float:
    return abs(math.remainder(a - b, 2.0 * math.pi))


def line_gap(a: float, b: float) -> float:
    """The angle between two undirected lines."""
    return abs(math.remainder(a - b, math.pi))


def leg_alignment(solution, index: int = 0) -> Alignment:
    return evaluate_full(solution.legs[index].design).alignment


def closed_turnout(n: float, radius: float, a: float, b: float):
    alpha = math.atan2(1.0, n)
    t = radius * math.tan(alpha / 2.0)
    return alpha, t


def bisect(f, lo: float, hi: float, tol: float = 1e-13) -> float:
    f_lo = f(lo)
    assert f_lo * f(hi) < 0.0
    while hi - lo > tol:
        mid = 0.5 * (lo + hi)
        f_mid = f(mid)
        if f_mid == 0.0:
            return mid
        if (f_mid > 0.0) == (f_lo > 0.0):
            lo, f_lo = mid, f_mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


# --- criterion 1: turnout geometry --------------------------------------------------------------------------

TURNOUTS = {
    # name: (n, R, a, b); a = b = "t" for the first
    "heavy_rail_turnout_r300_1in9": (9.0, 300.0, None, None),
    "heavy_rail_turnout_r500_1in12": (12.0, 500.0, 21.0, 30.0),
}


@pytest.mark.parametrize("name", sorted(TURNOUTS))
@pytest.mark.parametrize("hand", ["left", "right"])
@pytest.mark.parametrize("direction", [1, -1])
def test_a_turnout_leg_matches_its_closed_form(name, hand, direction):
    n, radius, a, b = TURNOUTS[name]
    alpha, t = closed_turnout(n, radius, a, b)
    a = t if a is None else a
    b = t if b is None else b
    sigma = 1.0 if hand == "left" else -1.0
    station = 400.0
    main = straight()
    solution = solve(
        family(name), JunctionPlacement("turnout", "main", station, hand, direction), {"main": main}
    )
    leg = leg_alignment(solution).horizontal

    travel = THETA + (math.pi if direction < 0 else 0.0)
    u, nrm = unit(travel), sigma * normal(travel)
    p0 = np.array([X0, Y0]) + (station - S0) * unit(THETA)
    length = (a - t) + radius * alpha + (b - t)
    assert leg.length == pytest.approx(length, abs=1e-9)

    assert np.hypot(*(leg.point(0.0)[0] - p0)) <= 1e-9
    assert angle_gap(float(leg.heading(0.0)[0]), travel) <= 1e-12

    inside = np.linspace(a - t, a - t + radius * alpha, 9)[1:-1]
    assert np.max(np.abs(leg.curvature(inside) - sigma / radius)) <= 1e-12
    if a - t > 1e-6:
        assert np.max(np.abs(leg.curvature(np.linspace(0.0, a - t, 5)[1:-1]))) == 0.0
    if b - t > 1e-6:
        assert np.max(np.abs(leg.curvature(np.linspace(length - (b - t), length, 5)[1:-1]))) == 0.0

    centre = p0 + a * u
    end = centre + b * (math.cos(alpha) * u + math.sin(alpha) * nrm)
    assert np.hypot(*(leg.point(length)[0] - end)) <= 1e-9
    assert angle_gap(float(leg.heading(length)[0]), travel + sigma * alpha) <= 1e-12

    offset = float(np.dot(leg.point(length)[0] - p0, normal(THETA)))
    assert abs(offset) == pytest.approx(b * math.sin(alpha), abs=1e-9)
    assert solution.legs[0].start == ("main", station)


def test_a_symmetrical_turnout_turns_half_the_angle_each_way():
    n, b = 9.0, 20.0
    alpha = math.atan2(1.0, n)
    solution = solve(
        family("heavy_rail_symmetrical_r500_1in9"),
        JunctionPlacement("symmetrical_turnout", "main", 400.0),
        {"main": straight()},
    )
    assert len(solution.legs) == 2
    headings = sorted(
        float(leg_alignment(solution, i).horizontal.heading(leg_alignment(solution, i).length)[0])
        for i in (0, 1)
    )
    assert headings[0] == pytest.approx(THETA - alpha / 2.0, abs=1e-12)
    assert headings[1] == pytest.approx(THETA + alpha / 2.0, abs=1e-12)
    ends = [leg_alignment(solution, i).horizontal.point(leg_alignment(solution, i).length)[0] for i in (0, 1)]
    assert np.hypot(*(ends[0] - ends[1])) == pytest.approx(2.0 * b * math.sin(alpha / 2.0), abs=1e-9)


# --- criterion 2: curved turnouts --------------------------------------------------------------------------


def main_arc(kappa: float) -> Alignment:
    return Alignment.flat(HorizontalAlignment((CircularArc(X0, Y0, THETA, 400.0, kappa),), station_start=S0))


@pytest.mark.parametrize("kappa", [1.0 / 1200.0, -1.0 / 1200.0])
@pytest.mark.parametrize("hand", ["left", "right"])
def test_a_curved_turnout_adds_the_main_curvature(kappa, hand):
    name = "heavy_rail_turnout_r190_1in7_5"
    radius, a, b = 190.0, 13.0, 17.0
    alpha, t = closed_turnout(7.5, radius, a, b)
    sigma = 1.0 if hand == "left" else -1.0
    main = main_arc(kappa)
    station = 200.0
    solution = solve(family(name), JunctionPlacement("turnout", "main", station, hand, 1), {"main": main})
    leg = leg_alignment(solution).horizontal
    first, arc = a - t, radius * alpha
    inside = np.linspace(first, first + arc, 9)[1:-1]
    assert np.max(np.abs(leg.curvature(inside) - (sigma / radius + kappa))) <= 1e-12
    assert np.max(np.abs(leg.curvature(np.linspace(0.0, first, 5)[1:-1]) - kappa)) <= 1e-12
    assert np.max(np.abs(leg.curvature(np.linspace(first + arc, leg.length, 5)[1:-1]) - kappa)) <= 1e-12

    _, y = project_xy(main, leg.point(leg.length))
    assert abs(float(y[0]) - sigma * b * math.sin(alpha)) <= 0.005


def test_a_leg_radius_below_the_minimum_is_refused_naming_it():
    kappa = 1.0 / 650.0
    with pytest.raises(JunctionInfeasible) as caught:
        solve(
            family("heavy_rail_turnout_r190_1in7_5"),
            JunctionPlacement("turnout", "main", 200.0, "left"),
            {"main": main_arc(kappa)},
        )
    assert caught.value.key == "junction.leg_radius_too_small"
    assert caught.value.message_args[0] == pytest.approx(1.0 / (1.0 / 190.0 + kappa), abs=1e-9)
    assert caught.value.message_args[1] == 150.0


def test_a_main_radius_below_the_minimum_is_refused():
    with pytest.raises(JunctionInfeasible) as caught:
        solve(
            family("heavy_rail_turnout_r190_1in7_5"),
            JunctionPlacement("turnout", "main", 200.0, "right"),
            {"main": main_arc(1.0 / 500.0)},
        )
    assert caught.value.key == "junction.main_radius_too_small"
    assert caught.value.message_args == pytest.approx((500.0, 600.0))


def test_a_family_that_cannot_be_curved_is_refused_on_an_arc():
    with pytest.raises(JunctionInfeasible) as caught:
        solve(
            family("heavy_rail_turnout_r300_1in9"),
            JunctionPlacement("turnout", "main", 200.0),
            {"main": main_arc(1.0 / 1200.0)},
        )
    assert caught.value.key == "junction.curved_not_allowed"


def test_a_transition_inside_the_extent_is_refused_naming_the_stations():
    clothoid = Clothoid(
        X0 + 100.0 * math.cos(THETA), Y0 + 100.0 * math.sin(THETA), THETA, 50.0, 0.0, 1.0 / 1200.0
    )
    main = Alignment.flat(HorizontalAlignment((Line(X0, Y0, THETA, 100.0), clothoid), station_start=S0))
    with pytest.raises(JunctionInfeasible) as caught:
        solve(
            family("heavy_rail_turnout_r190_1in7_5"),
            JunctionPlacement("turnout", "main", S0 + 80.0),
            {"main": main},
        )
    assert caught.value.key == "junction.main_not_uniform"
    track, stations = caught.value.message_args
    assert track == "main"
    assert stations[0] == pytest.approx(S0 + 100.0, abs=1e-9)


# --- criterion 3: crossovers and scissors -------------------------------------------------------------------


def parallel_pair(spacing: float, side: float = 1.0) -> dict[str, Alignment]:
    shift = side * spacing * normal(THETA)
    return {"main": straight(), "second": straight(X0 + shift[0], Y0 + shift[1], start=S0 + 37.0)}


@pytest.mark.parametrize(("hand", "direction"), [("left", 1), ("right", 1), ("left", -1), ("right", -1)])
def test_a_crossover_joins_both_tracks_tangentially_with_centres_d_over_tan_alpha_apart(hand, direction):
    spacing = 4.5
    sigma = 1.0 if hand == "left" else -1.0
    travel = THETA + (math.pi if direction < 0 else 0.0)
    side = sigma * (1.0 if direction > 0 else -1.0)
    tracks = parallel_pair(spacing, side)
    n, radius = 9.0, 300.0
    alpha, t = closed_turnout(n, radius, None, None)
    a = t
    station = 350.0
    solution = solve(
        family("heavy_rail_crossover_r300_1in9"),
        JunctionPlacement("crossover", "main", station, hand, direction, "second"),
        tracks,
        turnout_family=family("heavy_rail_turnout_r300_1in9"),
    )
    assert len(solution.legs) == 1
    leg = leg_alignment(solution).horizontal
    p0 = np.array([X0, Y0]) + (station - S0) * unit(THETA)
    start, end = leg.point(0.0)[0], leg.point(leg.length)[0]
    second_origin = np.array([X0, Y0]) + side * spacing * normal(THETA)

    assert np.hypot(*(start - p0)) <= 1e-9
    assert angle_gap(float(leg.heading(0.0)[0]), travel) <= 1e-12
    assert abs(float(np.dot(end - second_origin, normal(THETA)))) <= 1e-9
    assert line_gap(float(leg.heading(leg.length)[0]), THETA) <= 1e-12

    # the centres: where the leg's middle straight meets each track's line
    middle = leg.length / 2.0
    q, w = leg.point(middle)[0], unit(float(leg.heading(middle)[0]))
    along = []
    for origin in (np.array([X0, Y0]), second_origin):
        lam = float(np.dot(origin - q, normal(THETA))) / float(np.dot(w, normal(THETA)))
        along.append(float(np.dot(q + lam * w - p0, unit(travel))))
    assert along[0] == pytest.approx(a, abs=1e-9)
    assert along[1] - along[0] == pytest.approx(spacing / math.tan(alpha), abs=1e-9)
    assert float(np.dot(end - p0, unit(travel))) == pytest.approx(along[1] + a, abs=1e-9)
    assert solution.legs[0].end[0] == "second"


def test_a_crossover_on_tracks_too_close_is_refused_with_the_minimum_spacing():
    alpha, t = closed_turnout(9.0, 300.0, None, None)
    with pytest.raises(JunctionInfeasible) as caught:
        solve(
            family("heavy_rail_crossover_r300_1in9"),
            JunctionPlacement("crossover", "main", 350.0, "left", 1, "second"),
            parallel_pair(3.0),
            turnout_family=family("heavy_rail_turnout_r300_1in9"),
        )
    assert caught.value.key == "junction.tracks_too_close"
    assert caught.value.message_args[0] == pytest.approx(3.0, abs=1e-9)
    assert caught.value.message_args[1] == pytest.approx(2.0 * t * math.sin(alpha), abs=1e-12)


def test_a_crossover_on_tracks_that_are_not_parallel_is_refused():
    tracks = {
        "main": straight(),
        "second": straight(X0 - 4.5 * math.sin(THETA), Y0 + 4.5 * math.cos(THETA), THETA + 0.01),
    }
    with pytest.raises(JunctionInfeasible) as caught:
        solve(
            family("heavy_rail_crossover_r300_1in9"),
            JunctionPlacement("crossover", "main", 150.0, "left", 1, "second"),
            tracks,
            turnout_family=family("heavy_rail_turnout_r300_1in9"),
        )
    assert caught.value.key in ("junction.tracks_not_parallel", "junction.tracks_too_close")


def test_a_crossover_needs_its_turnout_family():
    with pytest.raises(JunctionInfeasible) as caught:
        solve(
            family("heavy_rail_crossover_r300_1in9"),
            JunctionPlacement("crossover", "main", 350.0, "left", 1, "second"),
            parallel_pair(4.5),
        )
    assert caught.value.key == "junction.turnout_family_missing"
    with pytest.raises(JunctionInfeasible) as caught:
        solve(
            family("heavy_rail_crossover_r300_1in9"),
            JunctionPlacement("crossover", "main", 350.0, "left", 1, "second"),
            parallel_pair(4.5),
            turnout_family=family("heavy_rail_turnout_r500_1in12"),
        )
    assert caught.value.key == "junction.turnout_family_mismatch"


@pytest.mark.parametrize("hand", ["left", "right"])
def test_a_scissors_crosses_its_legs_halfway_between_the_tracks_at_twice_alpha(hand):
    spacing = 4.5
    sigma = 1.0 if hand == "left" else -1.0
    alpha, _ = closed_turnout(9.0, 300.0, None, None)
    solution = solve(
        family("heavy_rail_scissors_r300_1in9"),
        JunctionPlacement("scissors", "main", 350.0, hand, 1, "second"),
        parallel_pair(spacing, sigma),
        turnout_family=family("heavy_rail_turnout_r300_1in9"),
    )
    assert [leg.role for leg in solution.legs] == ["connecting", "connecting_2"]
    crossing = next(node for node in solution.nodes if node.role == "crossing")
    position = np.array(crossing.position[:2])
    assert float(np.dot(position - np.array([X0, Y0]), normal(THETA))) == pytest.approx(
        sigma * spacing / 2.0, abs=1e-9
    )
    legs = [leg_alignment(solution, i).horizontal for i in (0, 1)]
    (_, u1), (_, u2) = crossing.on
    for leg, u in zip(legs, (u1, u2), strict=True):
        assert np.hypot(*(leg.point(u)[0] - position)) <= 1e-9
    h1, h2 = float(legs[0].heading(u1)[0]), float(legs[1].heading(u2)[0])
    assert line_gap(h1, h2) == pytest.approx(2.0 * alpha, abs=1e-12)
    assert [node.role for node in solution.nodes] == [
        "turnout",
        "turnout_2",
        "turnout_3",
        "turnout_4",
        "crossing",
    ]


# --- criterion 4: diamonds and slips ------------------------------------------------------------------------


def crossing_track(
    point: np.ndarray, heading: float, kappa: float = 0.0, before: float = 150.0, length: float = 300.0
):
    """A track through `point` with `heading` there: a line, or an arc of curvature kappa."""
    if kappa == 0.0:
        start = point - before * unit(heading)
        return Alignment.flat(HorizontalAlignment((Line(float(start[0]), float(start[1]), heading, length),)))
    h0 = heading - kappa * before
    start = point - np.array([math.sin(heading) - math.sin(h0), math.cos(h0) - math.cos(heading)]) / kappa
    return Alignment.flat(
        HorizontalAlignment((CircularArc(float(start[0]), float(start[1]), h0, length, kappa),))
    )


CROSS_AT = 400.0


def diamond_tracks(angle: float, kappa: float = 0.0) -> dict[str, Alignment]:
    point = np.array([X0, Y0]) + (CROSS_AT - S0) * unit(THETA)
    return {"main": straight(), "second": crossing_track(point, THETA + angle, kappa)}


def test_a_diamond_sits_on_the_true_intersection_of_a_line_and_an_arc():
    kappa = 1.0 / 3000.0
    tracks = diamond_tracks(math.atan2(1.0, 9.0), kappa)
    solution = solve(
        family("heavy_rail_diamond_1in9"),
        JunctionPlacement("diamond", "main", CROSS_AT - 20.0, second="second"),
        tracks,
    )
    arc = tracks["second"].horizontal.segments[0]
    centre = np.array([arc.start_x, arc.start_y]) + normal(arc.heading_start) / kappa
    main = tracks["main"].horizontal

    def f(s: float) -> float:
        return float(np.hypot(*(main.point(s)[0] - centre))) - 1.0 / kappa

    s_ref = bisect(f, CROSS_AT - 30.0, CROSS_AT + 30.0)
    (node,) = solution.nodes
    assert node.on[0][0] == "main"
    assert node.on[0][1] == pytest.approx(s_ref, abs=1e-9)
    assert np.hypot(*(np.array(node.position[:2]) - main.point(s_ref)[0])) <= 1e-9
    assert len(node.routes) == 2
    assert solution.legs == ()


def test_a_diamond_accepts_an_angle_inside_its_tolerance():
    angle = math.atan2(1.0, 9.0) + math.radians(0.3)
    solution = solve(
        family("heavy_rail_diamond_1in9"),
        JunctionPlacement("diamond", "main", CROSS_AT, second="second"),
        diamond_tracks(angle),
    )
    assert solution.nodes[0].role == "crossing"


def test_a_diamond_with_the_wrong_angle_is_refused_with_the_measured_ratio():
    with pytest.raises(JunctionInfeasible) as caught:
        solve(
            family("heavy_rail_diamond_1in9"),
            JunctionPlacement("diamond", "main", CROSS_AT, second="second"),
            diamond_tracks(math.atan2(1.0, 5.0)),
        )
    assert caught.value.key == "junction.angle_mismatch"
    degrees, ratio = caught.value.message_args
    assert ratio == pytest.approx(5.0, abs=1e-9)
    assert degrees == pytest.approx(math.degrees(math.atan2(1.0, 5.0)), abs=1e-9)


def test_a_diamond_just_outside_its_tolerance_is_refused():
    angle = math.atan2(1.0, 9.0) + math.radians(0.7)
    with pytest.raises(JunctionInfeasible) as caught:
        solve(
            family("heavy_rail_diamond_1in9"),
            JunctionPlacement("diamond", "main", CROSS_AT, second="second"),
            diamond_tracks(angle),
        )
    assert caught.value.key == "junction.angle_mismatch"


@pytest.mark.parametrize(("degrees", "accepted"), [(35.0, True), (25.0, False), (90.0, True)])
def test_the_tram_street_crossing_takes_thirty_to_ninety_degrees(degrees, accepted):
    tracks = diamond_tracks(math.radians(degrees))
    placement = JunctionPlacement("diamond", "main", CROSS_AT, second="second")
    if accepted:
        assert solve(family("tram_street_crossing"), placement, tracks).nodes[0].kind.value == "crossing"
    else:
        with pytest.raises(JunctionInfeasible) as caught:
            solve(family("tram_street_crossing"), placement, tracks)
        assert caught.value.key == "junction.angle_mismatch"
        assert caught.value.message_args[0] == pytest.approx(degrees, abs=1e-9)


@pytest.mark.parametrize(
    ("name", "kind", "legs", "routes"),
    [
        ("heavy_rail_single_slip_1in9_r190", "single_slip", 1, 3),
        ("heavy_rail_double_slip_1in9_r190", "double_slip", 2, 4),
    ],
)
@pytest.mark.parametrize("direction", [1, -1])
def test_slip_routes_are_tangent_arcs_of_the_slip_radius(name, kind, legs, routes, direction):
    tracks = diamond_tracks(math.atan2(1.0, 9.0))
    solution = solve(
        family(name), JunctionPlacement(kind, "main", CROSS_AT, direction=direction, second="second"), tracks
    )
    (node,) = solution.nodes
    assert node.kind.value == "slip"
    assert len(node.routes) == routes
    assert len(solution.legs) == legs
    headings = {"main": THETA, "second": THETA + math.atan2(1.0, 9.0)}
    for i, generated in enumerate(solution.legs):
        leg = leg_alignment(solution, i).horizontal
        inside = np.linspace(0.0, leg.length, 9)[1:-1]
        assert np.max(np.abs(np.abs(leg.curvature(inside)) - 1.0 / 190.0)) <= 1e-12
        for (track_id, s), u in ((generated.start, 0.0), (generated.end, leg.length)):
            line = tracks[track_id].horizontal
            foot = line.point(s)[0]
            assert np.hypot(*(leg.point(u)[0] - foot)) <= 1e-9
            assert line_gap(float(leg.heading(u)[0]), headings[track_id]) <= 1e-12
        assert generated.start[0] != generated.end[0]


def test_a_single_slip_takes_the_route_leaving_the_main_track_in_its_direction():
    tracks = diamond_tracks(math.atan2(1.0, 9.0))
    forward = solve(
        family("heavy_rail_single_slip_1in9_r190"),
        JunctionPlacement("single_slip", "main", CROSS_AT, direction=1, second="second"),
        tracks,
    )
    backward = solve(
        family("heavy_rail_single_slip_1in9_r190"),
        JunctionPlacement("single_slip", "main", CROSS_AT, direction=-1, second="second"),
        tracks,
    )
    assert forward.legs[0].start[0] == "main"
    assert forward.legs[0].start[1] < CROSS_AT
    assert backward.legs[0].end[0] == "main"
    assert backward.legs[0].end[1] > CROSS_AT


# --- determinism, warnings, refusals ------------------------------------------------------------------------


def test_the_same_inputs_give_identical_solutions_whatever_the_track_order():
    tracks = parallel_pair(4.5)
    placement = JunctionPlacement("scissors", "main", 350.0, "left", 1, "second")
    args = (family("heavy_rail_scissors_r300_1in9"), placement)
    first = solve(*args, tracks, turnout_family=family("heavy_rail_turnout_r300_1in9"))
    again = solve(
        *args, dict(reversed(list(tracks.items()))), turnout_family=family("heavy_rail_turnout_r300_1in9")
    )
    assert first == again
    assert first.family_hash == family("heavy_rail_scissors_r300_1in9").source_hash


def test_a_leg_curving_against_the_cant_is_warned():
    main = main_arc(1.0 / 1200.0)
    canted = replace(main, cant=CantProfile(np.array([S0, S0 + 400.0]), np.array([80.0, 80.0])))
    fam = family("heavy_rail_turnout_r190_1in7_5")
    against = solve(fam, JunctionPlacement("turnout", "main", 200.0, "right"), {"main": canted})
    assert [key for key, _ in against.warnings] == ["junction.reverse_cant"]
    assert against.warnings[0][1] == ("diverging", 80.0)
    along = solve(fam, JunctionPlacement("turnout", "main", 200.0, "left"), {"main": canted})
    assert along.warnings == ()
    assert solve(fam, JunctionPlacement("turnout", "main", 200.0, "right"), {"main": main}).warnings == ()


@pytest.mark.parametrize(
    ("placement", "key"),
    [
        (JunctionPlacement("diamond", "main", 300.0), "junction.kind_mismatch"),
        (JunctionPlacement("turnout", "main", 300.0, direction=0), "junction.bad_direction"),
        (JunctionPlacement("turnout", "main", 300.0, hand="up"), "junction.bad_hand"),
        (JunctionPlacement("turnout", "main", math.nan), "junction.bad_station"),
        (JunctionPlacement("turnout", "elsewhere", 300.0), "junction.track_missing"),
        (JunctionPlacement("turnout", "main", 690.0), "junction.outside_track"),
    ],
)
def test_bad_placements_are_refused_with_their_keys(placement, key):
    with pytest.raises(JunctionInfeasible) as caught:
        solve(family("heavy_rail_turnout_r300_1in9"), placement, {"main": straight()})
    assert caught.value.key == key


def test_remap_follows_the_span_and_delta_rule():
    span = EditSpan("main", (200.0, 300.0), (200.0, 310.0), 10.0)
    at = {150.0: 150.0, 250.0: 200.0 + 50.0 * 110.0 / 100.0, 400.0: 410.0}
    for before, after in at.items():
        assert remap(JunctionPlacement("turnout", "main", before), span).station == pytest.approx(
            after, abs=1e-12
        )
    other = JunctionPlacement("turnout", "other", 400.0)
    assert remap(other, span) is other


# --- Kralupy: criterion 3's parallel crossover, criterion 6, criterion 9 ------------------------------------


@pytest.fixture(scope="module")
def kralupy_design(kralupy):
    reference = evaluate_full(derive(kralupy.alignment).design)
    parallel = derive_parallel_full(reference.design, SpacingRule(4.0), LEFT)
    return reference, parallel


def test_a_crossover_to_the_kralupy_parallel_track_solves(kralupy_design):
    reference, parallel = kralupy_design
    tracks = {"reference": reference, "parallel": parallel}
    solution = solve(
        family("heavy_rail_crossover_r300_1in9"),
        JunctionPlacement("crossover", "reference", 2000.0, "left", 1, "parallel"),
        tracks,
        turnout_family=family("heavy_rail_turnout_r300_1in9"),
    )
    leg = leg_alignment(solution).horizontal
    _, y_start = project_xy(reference.alignment, leg.point(0.0))
    _, y_end = project_xy(parallel.alignment, leg.point(leg.length))
    assert abs(float(y_start[0])) <= 1e-9
    assert abs(float(y_end[0])) <= 1e-9
    assert [node.role for node in solution.nodes] == ["turnout", "turnout_2"]


def test_a_kralupy_turnout_survives_an_upstream_pi_move(kralupy_design):
    reference, _ = kralupy_design
    design = reference.design
    fam = family("heavy_rail_turnout_r300_1in9")
    placement = JunctionPlacement("turnout", design.id, 2000.0, "right", 1)
    before = solve(fam, placement, {design.id: reference})
    pi = design.pis[2]
    edit = move_pi(design, 2, pi.e + 5.0, pi.n, reference)
    moved = remap(placement, edit.span)
    assert moved.station != placement.station
    after = solve(fam, moved, {design.id: edit.evaluation})
    start = leg_alignment(after).horizontal.point(0.0)
    s, y = project_xy(edit.evaluation.alignment, start)
    assert abs(float(y[0])) <= 1e-9
    assert float(s[0]) == pytest.approx(moved.station, abs=1e-9)
    assert before.legs[0].design != after.legs[0].design


def test_a_kralupy_edit_that_brings_a_transition_into_the_extent_is_refused_with_stations(kralupy_design):
    reference, _ = kralupy_design
    design = reference.design
    fam = family("heavy_rail_turnout_r300_1in9")
    placement = JunctionPlacement("turnout", design.id, 1100.0, "right", 1)
    solve(fam, placement, {design.id: reference})
    pi, after = design.pis[3], design.pis[4]
    u = np.array([after.e - pi.e, after.n - pi.n])
    u /= np.hypot(*u)
    edit = move_pi(design, 3, pi.e + 30.0 * u[0], pi.n + 30.0 * u[1], reference)
    moved = remap(placement, edit.span)
    with pytest.raises(JunctionInfeasible) as caught:
        solve(fam, moved, {design.id: edit.evaluation})
    assert caught.value.key == "junction.main_not_uniform"
    track, stations = caught.value.message_args
    assert track == design.id
    h = edit.evaluation.alignment.horizontal
    boundaries = {round(float(s), 6) for s in h.stations}
    assert stations and all(round(s, 6) in boundaries for s in stations)
    assert any(moved.station < s < moved.station + 40.0 for s in stations)


def test_a_kralupy_turnout_on_a_vertical_curve_is_warned(kralupy_design):
    reference, _ = kralupy_design
    design = reference.design
    solution = solve(
        family("heavy_rail_turnout_r300_1in9"),
        JunctionPlacement("turnout", design.id, 2850.0),
        {design.id: reference},
    )
    assert ("junction.vertical_curve_in_extent", (design.id, pytest.approx(2860.0, abs=1.0))) in [
        (key, args) for key, args in solution.warnings
    ]


def times_ms(run, count: int = 50) -> list[float]:
    run()
    times = []
    for _ in range(count):
        start = time.perf_counter()
        run()
        times.append((time.perf_counter() - start) * 1000.0)
    return times


def test_solving_with_components_on_kralupy_meets_the_budget(kralupy_design):
    reference, parallel = kralupy_design
    point = reference.alignment.horizontal.point(2000.0)[0]
    heading = float(reference.alignment.horizontal.heading(2000.0)[0]) + math.atan2(1.0, 9.0)
    cross = crossing_track(point, heading)
    tracks = {"ref": reference, "par": parallel, "cross": cross}
    turnout = family("heavy_rail_turnout_r300_1in9")
    budgets = {
        "turnout": (
            5.0,
            lambda: solve(turnout, JunctionPlacement("turnout", "ref", 2000.0, "right"), tracks),
        ),
        "scissors": (
            20.0,
            lambda: solve(
                family("heavy_rail_scissors_r300_1in9"),
                JunctionPlacement("scissors", "ref", 2000.0, "left", 1, "par"),
                tracks,
                turnout_family=turnout,
            ),
        ),
        "double_slip": (
            20.0,
            lambda: solve(
                family("heavy_rail_double_slip_1in9_r190"),
                JunctionPlacement("double_slip", "ref", 2000.0, second="cross"),
                tracks,
            ),
        ),
    }
    with measuring():
        measured = {name: times_ms(run) for name, (_, run) in budgets.items()}
    medians = {name: round(statistics.median(times), 2) for name, times in measured.items()}
    print("junction solve medians (ms):", medians)
    for name, (budget, _) in budgets.items():
        assert_within_budget(measured[name], budget, f"{name} solve", inclusive=True)
