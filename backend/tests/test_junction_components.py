"""T-186 criterion 7: junction components in the main track's LRS (ADR 0020 §6).

References are independent of the solver's path model: rail lines on a straight main track against the closed
form of a turnout's gauge faces, crossing points against a bisection on the kernel's evaluation of the leg (or
of a circle), and bearers against the family's grid and the rails they carry.
"""

from __future__ import annotations

import math
from functools import cache
from importlib import resources

import numpy as np
import pytest

from coypu_design.alignment.alignment_design import evaluate_full
from coypu_design.junctions import JunctionPlacement, RailLine, load_family, solve
from coypu_design.junctions.components import MAX_POINT_SPACING_M
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.geometry.arc import CircularArc
from coypu_kernel.geometry.horizontal import HorizontalAlignment
from coypu_kernel.geometry.line import Line
from coypu_kernel.lrs import project_xy

THETA = -0.7
X0, Y0 = 500.0, 800.0
S0 = 50.0
STATION = 200.0
G = 1.435


@cache
def family(name: str):
    text = (
        (resources.files("coypu_design.junctions") / "catalogue" / f"{name}.yaml")
        .read_bytes()
        .decode("utf-8")
    )
    return load_family(text)


def straight(x0=X0, y0=Y0, heading=THETA, length=500.0, start=S0) -> Alignment:
    return Alignment.flat(HorizontalAlignment((Line(x0, y0, heading, length),), station_start=start))


def unit(heading: float) -> np.ndarray:
    return np.array([math.cos(heading), math.sin(heading)])


def normal(heading: float) -> np.ndarray:
    return np.array([-math.sin(heading), math.cos(heading)])


def to_lrs(point: np.ndarray) -> tuple[float, float]:
    d = point - np.array([X0, Y0])
    return S0 + float(np.dot(d, unit(THETA))), float(np.dot(d, normal(THETA)))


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


def rails(solution, track: str, role: str) -> list[RailLine]:
    return [r for r in solution.components.rails if r.track == track and r.role == role]


def turnout(name: str = "heavy_rail_turnout_r500_1in12", hand: str = "left", direction: int = 1):
    return solve(
        family(name), JunctionPlacement("turnout", "main", STATION, hand, direction), {"main": straight()}
    )


def face_y(x: float, offset: float, n: float, radius: float, a: float, b: float) -> float:
    """A left-hand turnout's gauge face `offset` left of the leg, as y over x along a straight main track from
    the turnout start: the straight to a − t, the arc of R, then the straight at α."""
    alpha = math.atan2(1.0, n)
    t = radius * math.tan(alpha / 2.0)
    x1 = a - t
    rho = radius - offset
    x_arc_end = x1 + rho * math.sin(alpha)
    if x <= x1:
        return offset
    if x <= x_arc_end:
        return radius - math.sqrt(rho * rho - (x - x1) ** 2)
    ex, ey = x1 + radius * math.sin(alpha), radius - radius * math.cos(alpha)
    fx, fy = ex - offset * math.sin(alpha), ey + offset * math.cos(alpha)
    return fy + (x - fx) * math.tan(alpha)


# --- rail lines ---------------------------------------------------------------------------------------------


def test_a_turnout_s_rails_equal_the_closed_form_at_three_stations():
    n, radius, a, b = 12.0, 500.0, 21.0, 30.0
    alpha = math.atan2(1.0, n)
    solution = turnout()
    (main_stock,) = rails(solution, "main", "stock")
    (leg_stock,) = rails(solution, "diverging", "stock")
    leg_inner = np.vstack(
        [
            r.points
            for role in ("switch_blade", "closure", "crossing_nose")
            for r in rails(solution, "diverging", role)
        ]
    )
    main_inner = np.vstack(
        [
            r.points
            for role in ("switch_blade", "closure", "crossing_nose")
            for r in rails(solution, "main", role)
        ]
    )
    stations = (STATION + 0.1, STATION + a, STATION + a + 0.8 * b * math.cos(alpha))
    for target in stations:
        k = int(np.argmin(np.abs(main_stock.points[:, 0] - target)))
        assert main_stock.points[k, 1] == pytest.approx(-G / 2.0, abs=1e-9)
        k = int(np.argmin(np.abs(main_inner[:, 0] - target)))
        assert main_inner[k, 1] == pytest.approx(G / 2.0, abs=1e-9)
        for line, offset in ((leg_stock.points, G / 2.0), (leg_inner, -G / 2.0)):
            k = int(np.argmin(np.abs(line[:, 0] - target)))
            s, y = line[k]
            assert abs(s - target) <= MAX_POINT_SPACING_M
            assert y == pytest.approx(face_y(s - STATION, offset, n, radius, a, b), abs=1e-9)


@pytest.mark.parametrize(
    "name", ["heavy_rail_turnout_r300_1in9", "heavy_rail_turnout_r500_1in12", "tram_turnout_r50_1in5"]
)
@pytest.mark.parametrize(("hand", "direction"), [("left", 1), ("right", -1)])
def test_rail_lines_are_continuous_and_finely_sampled(name, hand, direction):
    solution = turnout(name, hand, direction)
    for track in ("main", "diverging"):
        pieces = [rails(solution, track, role) for role in ("switch_blade", "closure", "crossing_nose")]
        assert all(len(p) == 1 for p in pieces)
        blade, closure, nose = (p[0].points for p in pieces)
        assert np.hypot(*(blade[-1] - closure[0])) <= 1e-9
        assert np.hypot(*(closure[-1] - nose[0])) <= 1e-9
        (stock,) = rails(solution, track, "stock")
        assert np.hypot(*(stock.points[0] - blade[0])) == pytest.approx(G, abs=1e-9)
    for line in solution.components.rails:
        steps = np.hypot(*np.diff(line.points, axis=0).T)
        assert steps.max() <= MAX_POINT_SPACING_M + 1e-9
        assert line.points.flags.writeable is False


def test_wing_and_check_rails_lie_a_flangeway_inside_the_running_rails():
    solution = turnout("heavy_rail_turnout_r300_1in9")
    fam = family("heavy_rail_turnout_r300_1in9")
    flangeway = fam.rail.flangeway_m
    (check,) = rails(solution, "main", "check")
    assert np.allclose(check.points[:, 1], -G / 2.0 + flangeway, rtol=0.0, atol=1e-9)
    assert check.points[-1, 0] - check.points[0, 0] == pytest.approx(fam.rail.check_length_m, abs=1e-9)
    (wing,) = rails(solution, "main", "wing")
    assert np.allclose(wing.points[:, 1], G / 2.0 - flangeway, rtol=0.0, atol=1e-9)


def test_an_unknown_rail_role_is_refused():
    with pytest.raises(ValueError):
        RailLine("handrail", "main", np.zeros((2, 2)))


# --- crossing points ----------------------------------------------------------------------------------------


@pytest.mark.parametrize(("hand", "direction"), [("left", 1), ("right", 1), ("left", -1), ("right", -1)])
def test_a_turnout_s_crossing_point_matches_a_bisection_on_the_evaluated_leg(hand, direction):
    sigma = 1.0 if hand == "left" else -1.0
    solution = turnout("heavy_rail_turnout_r500_1in12", hand, direction)
    leg = evaluate_full(solution.legs[0].design).alignment.horizontal

    def face(u: float) -> np.ndarray:
        return leg.point(u)[0] - sigma * (G / 2.0) * normal(float(leg.heading(u)[0]))

    def f(u: float) -> float:
        return to_lrs(face(u))[1] - direction * sigma * G / 2.0

    u = bisect(f, 21.0, leg.length)
    s, y = to_lrs(face(u))
    crossing = solution.components.crossing_points[0]
    assert crossing[0] == pytest.approx(s, abs=1e-9)
    assert crossing[1] == pytest.approx(y, abs=1e-9)
    nose = np.array(solution.components.noses[0])
    assert np.hypot(*(nose - np.array(crossing))) == pytest.approx(
        family("heavy_rail_turnout_r500_1in12").rail.nose_offset_m, abs=1e-9
    )
    assert direction * (nose[0] - crossing[0]) > 0.0


def test_a_diamond_s_four_crossing_points_match_a_bisection_on_line_and_circle():
    kappa = 1.0 / 2500.0
    angle = math.atan2(1.0, 9.0)
    point = np.array([X0, Y0]) + (300.0 - S0) * unit(THETA)
    heading = THETA + angle
    before = 120.0
    h0 = heading - kappa * before
    start = point - np.array([math.sin(heading) - math.sin(h0), math.cos(h0) - math.cos(heading)]) / kappa
    second = Alignment.flat(
        HorizontalAlignment((CircularArc(float(start[0]), float(start[1]), h0, 240.0, kappa),))
    )
    solution = solve(
        family("heavy_rail_diamond_1in9"),
        JunctionPlacement("diamond", "main", 300.0, second="second"),
        {"main": straight(), "second": second},
    )
    centre = start + normal(h0) / kappa
    found = np.array(solution.components.crossing_points)
    assert found.shape == (4, 2)
    for y_face in (-G / 2.0, G / 2.0):
        for radius in (1.0 / kappa - G / 2.0, 1.0 / kappa + G / 2.0):

            def f(s: float, y_face=y_face, radius=radius) -> float:
                p = np.array([X0, Y0]) + (s - S0) * unit(THETA) + y_face * normal(THETA)
                return float(np.hypot(*(p - centre))) - radius

            s = bisect(f, 300.0 - 40.0, 300.0 + 40.0)
            distance = np.hypot(found[:, 0] - s, found[:, 1] - y_face).min()
            assert distance <= 1e-9
    assert len(solution.components.noses) == 2


# --- bearers ------------------------------------------------------------------------------------------------


def rail_offsets_at(solution, s: float) -> list[float]:
    out = []
    for line in solution.components.rails:
        ss, yy = line.points[:, 0], line.points[:, 1]
        lo, hi = min(ss[0], ss[-1]), max(ss[0], ss[-1])
        if lo <= s <= hi:
            order = np.argsort(ss)
            out.append(float(np.interp(s, ss[order], yy[order])))
    return out


def check_bearers(solution, zones: list[tuple[float, float]], fam, narrow_gaps: bool = False) -> None:
    """Each switch-and-crossing zone (lo, hi) in main-track stations has a bearer at every
    lo + (k + 1/2)·spacing that fits in it, and no bearer lies anywhere else. With `narrow_gaps`, two
    sleepers that meet in a gap too narrow for both overhangs may leave a rail beside that gap short of its
    overhang, never of its head."""
    rule, rail = fam.bearer, fam.rail
    reach = rail.head_width_m + rule.overhang_m
    bearers = solution.components.bearers
    expected = [
        lo + (k + 0.5) * rule.spacing_m
        for lo, hi in zones
        for k in range(math.floor((hi - lo) / rule.spacing_m + 1e-9))
    ]
    assert len(expected) > 3
    for b in bearers:
        assert min(abs(b.s - s) for s in expected) <= 1e-9, b
    for s in expected:
        here = sorted((b for b in bearers if abs(b.s - s) <= 1e-9), key=lambda b: b.y_centre)
        assert here
        for b in here:
            assert b.angle_rad == 0.0
            assert b.width == rule.width_m
            steps = b.length / rule.length_step_m
            assert abs(steps - round(steps)) <= 1e-9
            assert b.length <= rule.max_length_m + 1e-9
        meets = []
        for first, second in zip(here, here[1:], strict=False):
            assert first.y_centre + first.length / 2.0 <= second.y_centre - second.length / 2.0 + 1e-9
            ends = (first.y_centre + first.length / 2.0, second.y_centre - second.length / 2.0)
            if ends[1] - ends[0] < rule.length_step_m:
                meets.extend(ends)
        for y in rail_offsets_at(solution, s):
            covered = any(
                b.y_centre - b.length / 2.0 + reach - 1e-9 <= y <= b.y_centre + b.length / 2.0 - reach + 1e-9
                for b in here
            )
            if not covered and narrow_gaps and any(abs(y - m) < reach for m in meets):
                covered = any(
                    b.y_centre - b.length / 2.0 + rail.head_width_m - 1e-9
                    <= y
                    <= b.y_centre + b.length / 2.0 - rail.head_width_m + 1e-9
                    for b in here
                )
            assert covered, (s, y)
    assert rule.spacing_m >= rule.width_m


@pytest.mark.parametrize(
    "name", ["heavy_rail_turnout_r300_1in9", "heavy_rail_turnout_r500_1in12", "tram_turnout_r25_1in4_metre"]
)
def test_a_turnout_s_bearers_lie_on_the_grid_without_overlap_and_cover_every_rail(name):
    solution = turnout(name)
    ((_, lo, hi),) = solution.extent
    check_bearers(solution, [(lo, hi)], family(name))
    longest = max(b.length for b in solution.components.bearers)
    assert longest > min(b.length for b in solution.components.bearers)


def two_tracks(spacing: float) -> dict[str, Alignment]:
    shift = spacing * normal(THETA)
    return {"main": straight(), "second": straight(X0 + shift[0], Y0 + shift[1])}


@pytest.mark.parametrize("spacing", [4.0, 6.5])
def test_a_crossover_has_one_bearer_grid_over_its_whole_extent(spacing):
    solution = solve(
        family("heavy_rail_crossover_r300_1in9"),
        JunctionPlacement("crossover", "main", STATION, "left", 1, "second"),
        two_tracks(spacing),
        turnout_family=family("heavy_rail_turnout_r300_1in9"),
    )
    t = 300.0 * math.tan(math.atan2(1.0, 9.0) / 2.0)
    zones = [(STATION, STATION + spacing * 9.0 + 2.0 * t)]
    assert solution.extent[0][1:] == pytest.approx(zones[0], abs=1e-9)
    check_bearers(solution, zones, family("heavy_rail_turnout_r300_1in9"), narrow_gaps=True)


def legs_cross(solution, s: float) -> bool:
    """True near a scissors' crossing, where no gap between two tracks is left to cut."""
    return any(abs(s - at[0]) < 20.0 for at in solution.components.crossing_points[4:])


@pytest.mark.parametrize("name", ["heavy_rail_crossover_r300_1in9", "heavy_rail_scissors_r300_1in9"])
def test_a_bearer_ends_between_two_tracks_never_inside_one(name):
    solution = solve(
        family(name),
        JunctionPlacement(family(name).kind, "main", STATION, "left", 1, "second"),
        two_tracks(4.0),
        turnout_family=family("heavy_rail_turnout_r300_1in9"),
    )
    for b in solution.components.bearers:
        for centre in (0.0, 4.0):
            for end in (b.y_centre - b.length / 2.0, b.y_centre + b.length / 2.0):
                assert abs(end - centre) > G / 2.0 or legs_cross(solution, b.s), b


CATALOGUE = sorted(
    entry.name.removesuffix(".yaml")
    for entry in (resources.files("coypu_design.junctions") / "catalogue").iterdir()
    if entry.name.endswith(".yaml")
)


def crossing_tracks(name: str) -> dict[str, Alignment]:
    """Tracks the family fits: parallel ones for a crossover, one across the main for a crossing."""
    fam = family(name)
    if fam.angle is None:
        return two_tracks(4.0)
    ratio = {"tram_street_crossing": 0.0, "tram_branch_crossing": 2.0}.get(name, 9.0)
    heading = THETA + math.atan2(1.0, ratio)
    point = np.array([X0, Y0]) + (STATION - S0) * unit(THETA) - 150.0 * unit(heading)
    return {"main": straight(), "second": straight(float(point[0]), float(point[1]), heading)}


@pytest.mark.parametrize(("hand", "direction"), [("left", 1), ("right", 1), ("left", -1), ("right", -1)])
@pytest.mark.parametrize("name", CATALOGUE)
def test_the_rails_cover_each_track_over_the_whole_extent_once(name, hand, direction):
    fam = family(name)
    tracks = crossing_tracks(name)
    if fam.angle is None:  # the second track lies on the side the leg leaves to
        tracks = two_tracks(4.0 if (hand == "left") == (direction > 0) else -4.0)
    solution = solve(
        fam,
        JunctionPlacement(
            fam.kind, "main", STATION, hand, direction, "second" if fam.angle or fam.turnout else None
        ),
        tracks,
        turnout_family=None if fam.turnout is None else family(fam.turnout),
    )
    if fam.kind == "symmetrical_turnout":  # both routes are legs: no rail runs along the main track
        _, lo, hi = solution.extent[0]
        assert all(len(rail_offsets_at(solution, s)) >= 4 for s in np.linspace(lo + 0.3, hi - 0.3, 50))
        return
    for track, lo, hi in solution.extent:
        for side in (-1.0, 1.0):
            spans = []
            for line in solution.components.rails:
                if line.track != track or line.role in ("wing", "check"):
                    continue
                xy = (
                    np.array([X0, Y0])
                    + (line.points[:, :1] - S0) * unit(THETA)
                    + line.points[:, 1:] * normal(THETA)
                )
                s, y = project_xy(tracks[track], xy)
                if np.abs(y - side * fam.gauge_m / 2.0).max() <= 1e-6:
                    spans.append((float(s.min()), float(s.max())))
            spans.sort()
            assert spans, (track, side)
            assert spans[0][0] == pytest.approx(lo, abs=1e-6)
            assert spans[-1][1] == pytest.approx(hi, abs=1e-6)
            for (_, end), (start, _) in zip(spans, spans[1:], strict=False):
                assert start == pytest.approx(end, abs=1e-6), (track, side)


def test_a_wide_scissors_bearers_split_into_two_sleepers_that_cover_their_rails():
    solution = solve(
        family("heavy_rail_scissors_r300_1in9"),
        JunctionPlacement("scissors", "main", STATION, "left", 1, "second"),
        two_tracks(6.5),
        turnout_family=family("heavy_rail_turnout_r300_1in9"),
    )
    (_, lo, hi), _ = solution.extent
    # a bearer is cut between two tracks (T-300), here in a gap narrower than two overhangs near the crossing
    check_bearers(solution, [(lo, hi)], family("heavy_rail_turnout_r300_1in9"), narrow_gaps=True)
    stations = [b.s for b in solution.components.bearers]
    assert len(stations) > len(set(stations))


def test_a_scissors_bearers_split_without_overlap_where_the_gap_is_narrow():
    solution = solve(
        family("heavy_rail_scissors_r300_1in9"),
        JunctionPlacement("scissors", "main", STATION, "left", 1, "second"),
        two_tracks(4.5),
        turnout_family=family("heavy_rail_turnout_r300_1in9"),
    )
    (_, lo, hi), _ = solution.extent
    check_bearers(solution, [(lo, hi)], family("heavy_rail_turnout_r300_1in9"), narrow_gaps=True)
    stations = [b.s for b in solution.components.bearers]
    assert len(stations) > len(set(stations))
