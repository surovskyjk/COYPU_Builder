"""T-189 criteria 2, 4 and 8: the alignment-and-speed checks on synthetic designs with known violations, the
stable issue ids, and the permitted speed against the shared COYPU engine.

Each violation is built into one design, so each check gives exactly one issue, and its value and station
range are checked against closed forms of the geometry (tangent lengths, arc lengths, the speed formula), not
against the checks' own arithmetic.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import replace

import numpy as np
import pytest

from coypu_design.alignment.alignment_design import (
    PI,
    VPI,
    AlignmentDesign,
    CurveCant,
    TransitionSpec,
    curve_stations,
    evaluate_full,
)
from coypu_design.checks import StaticView, issue_id, permitted_speed, run
from coypu_design.checks.issues import BUCKET_M, NotChecked, bucket
from coypu_design.checks.speed import coefficient, curve_speed
from coypu_design.rules import load_pack
from coypu_engines.geometry_engine import GeometryCalculator
from coypu_kernel.modes import Mode
from fixtures.synthetic.check_objects import without_corridor

PACK = """\
schema: coypu/rules/1
name: test limits
modes: [heavy_rail]
common:
  cant.max: 150 mm
  cant_excess.max: 100 mm
  cant_ramp.max_gradient: 2 ‰
  vertical_radius.min: 2000 m
  element_length.min_curve: 20 m
  element_length.min_straight: 20 m
  x_min_speed_kmh: 80 km/h
  cut_slope.max: 1:1.25
  fill_slope.max: 1:1.25
  formation.min_width: 6 m
  drainage_gradient.min: 2 ‰
  drainage.flat_length.max: 200 m
  junction_spacing.min: 50 m
bands:
  - v_max_kmh: 100
    limits:
      radius.min: 300 m
      cant_deficiency.max: 100 mm
      gradient.max: 20 ‰
  - v_max_kmh: 160
    limits:
      radius.min: 800 m
      cant_deficiency.max: 100 mm
      gradient.max: 12 ‰
"""
C = 11.8  # the speed formula's coefficient at the 1500 mm base
L = 80.0  # every transition of the synthetic designs
DEFLECTION = math.radians(20.0)
TOL = 1e-6
DOWN = 0.005  # the grade after the summit


def _clothoid() -> TransitionSpec:
    return TransitionSpec("clothoid", L)


def _pis(deflection: float = DEFLECTION, r1: float = 1200.0, r2: float = 3000.0, start: float = 0.0):
    """A left curve at (1000, 0), then a right curve back to east, 1000 m on: two curves of `deflection`."""
    p1 = (1000.0, 0.0)
    p2 = (p1[0] + 1000.0 * math.cos(deflection), 1000.0 * math.sin(deflection))
    return (
        PI(start, 0.0, None),
        PI(*p1, r1, _clothoid(), _clothoid()),
        PI(*p2, r2, _clothoid(), _clothoid()),
        PI(p2[0] + 1000.0, p2[1], None),
    )


def _profile(end: float, grade1: float = 0.005, radius: float = 5000.0) -> tuple[VPI, ...]:
    """Up at `grade1` to a VPI at 1500 m with a curve of `radius`, then down at 5 ‰ to the end."""
    top = 100.0 + 1500.0 * grade1
    return (VPI(0.0, 100.0), VPI(1500.0, top, radius), VPI(end, top - DOWN * (end - 1500.0)))


def _design(pis=None, cant=None, grade1: float = 0.005, vradius: float = 5000.0) -> AlignmentDesign:
    pis = _pis() if pis is None else pis
    cant = (CurveCant(1, 100.0), CurveCant(2, 100.0)) if cant is None else cant
    flat = AlignmentDesign("d", "test", Mode.HEAVY_RAIL, 0.0, pis, (VPI(0.0, 100.0), VPI(1.0, 100.0)))
    end = evaluate_full(flat).alignment.station_end
    return replace(flat, vpis=_profile(end, grade1, vradius), cant=cant)


def _run(design: AlignmentDesign, pack_text: str = PACK, line_speed: float | None = None):
    view = StaticView(
        {design.id: evaluate_full(design)}, line_speeds={} if line_speed is None else {design.id: line_speed}
    )
    return run(view, load_pack(pack_text))


def _one(result, check: str):
    assert [issue.check for issue in result.issues] == [check], result.issues
    assert without_corridor(result.not_checked) == ()
    return result.issues[0]


def _arc(design: AlignmentDesign, k: int) -> tuple[float, float]:
    ts, st = curve_stations(evaluate_full(design), k)
    return ts + L, st - L


# --- criterion 2: a design inside every limit gives none ------------------------------------------------


def test_a_design_inside_every_limit_gives_no_issue_and_checks_everything():
    result = _run(_design())
    assert result.issues == ()
    assert without_corridor(result.not_checked) == ()
    assert result.pack_hash == {"heavy_rail": load_pack(PACK).hash}
    assert result.span is None


# --- criterion 2: one violation per check ------------------------------------------------------------


def test_radius_below_the_limit_of_the_band_its_speed_picks():
    """R 700 m with 100 mm of cant permits sqrt(700·200/11.8) = 108.9 km/h: the 160 km/h band, whose 800 m it
    breaks. Mutant: the band chosen by the lower speed (the 100 km/h band's 300 m) finds nothing."""
    design = _design(pis=_pis(r1=700.0))
    issue = _one(_run(design), "radius.min")
    sc, cs = _arc(design, 1)
    assert (issue.value, issue.limit, issue.unit) == (700.0, 800.0, "m")
    assert issue.s_from == pytest.approx(sc, abs=TOL) and issue.s_to == pytest.approx(cs, abs=TOL)
    assert issue.args["pi"] == 1 and issue.args["design"] == "d"
    assert issue.args["speed_kmh"] == pytest.approx(math.sqrt(700.0 * 200.0 / C), rel=1e-12)
    assert issue.objects == ("d",) and issue.family == "alignment" and issue.severity == "error"
    assert issue.key == "check.radius.min"
    # the arc length is R·Δ − L for two clothoids of length L
    assert cs - sc == pytest.approx(700.0 * DEFLECTION - L, abs=TOL)


def test_cant_above_its_maximum():
    design = _design(cant=(CurveCant(1, 160.0), CurveCant(2, 100.0)))
    issue = _one(_run(design), "cant.max")
    sc, cs = _arc(design, 1)
    assert (issue.value, issue.limit, issue.unit) == (160.0, 150.0, "mm")
    assert (issue.s_from, issue.s_to) == pytest.approx((sc, cs), abs=TOL)


def test_cant_deficiency_at_the_line_speed():
    """At 150 km/h, PI 1 (R 1200 m, D 100 mm) lacks C·V²/R − D = 121.25 mm. Mutant: the sign flipped gives
    D − C·V²/R, negative, and no issue."""
    design = _design()
    issue = _one(_run(design, line_speed=150.0), "cant_deficiency.max")
    assert issue.value == pytest.approx(C * 150.0**2 / 1200.0 - 100.0, rel=1e-12)
    assert issue.value == pytest.approx(121.25, rel=1e-12)
    assert (issue.limit, issue.unit, issue.args["pi"]) == (100.0, "mm", 1)
    assert (issue.s_from, issue.s_to) == pytest.approx(_arc(design, 1), abs=TOL)


def test_cant_excess_at_the_packs_minimum_speed():
    design = _design(cant=(CurveCant(1, 100.0), CurveCant(2, 140.0)))
    issue = _one(_run(design), "cant_excess.max")
    assert issue.value == pytest.approx(140.0 - C * 80.0**2 / 3000.0, rel=1e-12)
    assert (issue.limit, issue.args["pi"], issue.args["speed_kmh"]) == (100.0, 2, pytest.approx(80.0))
    assert (issue.s_from, issue.s_to) == pytest.approx(_arc(design, 2), abs=TOL)


def test_a_cant_ramp_steeper_than_its_limit():
    design = _design(cant=(CurveCant(1, 100.0, ramp_in=(40.0, None)), CurveCant(2, 100.0)))
    issue = _one(_run(design), "cant_ramp.max_gradient")
    sc, _cs = _arc(design, 1)
    assert issue.value == pytest.approx(100.0 / 40.0, rel=1e-12)
    assert (issue.limit, issue.unit, issue.args["ramp"], issue.args["shape"]) == (2.0, "‰", "in", "linear")
    assert (issue.s_from, issue.s_to) == pytest.approx((sc - 40.0, sc), abs=TOL)


def test_a_bloss_ramp_is_checked_at_its_steepest():
    design = _design(cant=(CurveCant(1, 100.0, ramp_out=(None, "bloss")), CurveCant(2, 100.0)))
    issue = _one(_run(design, PACK.replace("2 ‰", "1.6 ‰")), "cant_ramp.max_gradient")
    _sc, cs = _arc(design, 1)
    assert issue.value == pytest.approx(1.5 * 100.0 / L, rel=1e-12)
    assert (issue.args["ramp"], issue.args["shape"]) == ("out", "bloss")
    assert (issue.s_from, issue.s_to) == pytest.approx((cs, cs + L), abs=TOL)


def test_a_grade_steeper_than_its_limit():
    design = _design(grade1=0.015)
    issue = _one(_run(design), "gradient.max")
    half = 5000.0 * (0.015 + DOWN) / 2.0  # a circular curve: its length is R·|Δg|
    assert issue.value == pytest.approx(15.0, rel=1e-12)
    assert (issue.limit, issue.unit, issue.args["vpi"], issue.args["vpi_next"]) == (12.0, "‰", 0, 1)
    assert (issue.s_from, issue.s_to) == pytest.approx((0.0, 1500.0 - half), abs=TOL)


def test_a_vertical_radius_below_its_limit():
    design = _design(vradius=1500.0)
    issue = _one(_run(design), "vertical_radius.min")
    half = 1500.0 * (0.005 + DOWN) / 2.0
    assert issue.value == pytest.approx(1500.0, rel=1e-9)
    assert (issue.limit, issue.args["vpi"]) == (2000.0, 1)
    assert (issue.s_from, issue.s_to) == pytest.approx((1500.0 - half, 1500.0 + half), abs=TOL)


def test_an_arc_shorter_than_its_limit():
    deflection = 0.075
    design = _design(pis=_pis(deflection=deflection))
    issue = _one(_run(design), "element_length.min_curve")
    assert issue.value == pytest.approx(1200.0 * deflection - L, abs=TOL)
    assert (issue.limit, issue.args["pi"]) == (20.0, 1)
    assert (issue.s_from, issue.s_to) == pytest.approx(_arc(design, 1), abs=TOL)


def test_a_straight_between_two_curves_shorter_than_its_limit():
    """Curves without transitions: the tangent length is R·tan(Δ/2), so the straight between the curves is the
    distance between their PIs less both tangents, here 10 m."""
    radius, gap = 600.0, 10.0
    tangent = radius * math.tan(DEFLECTION / 2.0)
    distance = 2.0 * tangent + gap
    p1 = (1500.0, 0.0)
    p2 = (p1[0] + distance * math.cos(DEFLECTION), distance * math.sin(DEFLECTION))
    pis = (
        PI(0.0, 0.0, None),
        PI(*p1, radius),
        PI(*p2, radius),
        PI(p2[0] + 500.0, p2[1], None),
    )
    design = _design(pis=pis, cant=())
    issue = _one(_run(design), "element_length.min_straight")
    st1 = 1500.0 - tangent + radius * DEFLECTION
    assert issue.value == pytest.approx(gap, abs=TOL)
    assert (issue.limit, issue.args["pi"], issue.args["pi_next"]) == (20.0, 1, 2)
    assert (issue.s_from, issue.s_to) == pytest.approx((st1, st1 + gap), abs=TOL)


# --- criterion 2: a missing limit is never a pass ------------------------------------------------------


def test_a_limit_missing_from_the_pack_is_not_checked_never_passed():
    """Mutant: a missing limit treated as a pass leaves `not_checked` empty."""
    design = _design(pis=_pis(r1=700.0))
    without = PACK.replace("      radius.min: 300 m\n", "").replace("      radius.min: 800 m\n", "")
    result = _run(design, without)
    assert result.issues == ()
    assert without_corridor(result.not_checked) == (NotChecked("radius.min", "radius.min"),)


def test_cant_excess_without_a_minimum_speed_is_not_run():
    design = _design(cant=(CurveCant(1, 100.0), CurveCant(2, 140.0)))
    result = _run(design, PACK.replace("  x_min_speed_kmh: 80 km/h\n", ""))
    assert result.issues == ()
    assert without_corridor(result.not_checked) == (NotChecked("cant_excess.max", "x_min_speed_kmh"),)


def test_without_a_cant_deficiency_limit_the_band_limits_are_not_checked():
    """No `cant_deficiency.max`: the speed on a curve, and so its band, is unknown."""
    text = PACK.replace("      cant_deficiency.max: 100 mm\n", "")
    result = _run(_design(pis=_pis(r1=700.0)), text)
    assert result.issues == ()
    assert NotChecked("radius.min", "cant_deficiency.max") in without_corridor(result.not_checked)
    assert NotChecked("cant_deficiency.max", "cant_deficiency.max") in without_corridor(result.not_checked)


def test_a_mode_without_an_active_pack_reports_every_limit():
    tram = replace(_design(), mode=Mode.LIGHT_RAIL_TRAM)
    result = run(StaticView({"d": evaluate_full(tram)}), load_pack(PACK))
    assert result.issues == ()
    assert {check for check, *_rest in without_corridor(result.not_checked)} >= {
        "radius.min",
        "gradient.max",
        "track_spacing.min",
    }
    missing = [entry for entry in without_corridor(result.not_checked) if entry.check == "radius.min"]
    assert {(entry.reason, entry.mode) for entry in missing} == {("no_pack", "light_rail_tram")}


def test_without_any_pack_no_mode_is_named():
    """The panel says once that no pack is active at all; naming a mode there would say it twice."""
    result = run(StaticView({"d": evaluate_full(_design())}), {})
    assert {(entry.reason, entry.mode) for entry in without_corridor(result.not_checked)} == {
        ("no_limit", "")
    }


# --- criterion 4: stable ids ---------------------------------------------------------------------------


def test_the_issue_id_is_the_hash_of_the_check_the_sorted_objects_and_the_bucket():
    """Mutant: the id built over unsorted objects changes with their order."""
    text = json.dumps(["track_spacing.min", ["a", "b"], "123"], separators=(",", ":"))
    expected = hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
    assert issue_id("track_spacing.min", ["b", "a"], 1234.5) == expected
    assert issue_id("track_spacing.min", ["a", "b"], 1239.99) == expected
    assert issue_id("track_spacing.min", ["a", "b"], 1240.0) != expected
    assert bucket(None) == "none" and bucket(-0.5) == "-1"
    assert issue_id("x", ["a"], 1.0, sequence=1) != issue_id("x", ["a"], 1.0)


def _radius_issue(design: AlignmentDesign):
    return next(issue for issue in _run(design).issues if issue.check == "radius.min")


def test_an_edit_outside_an_issue_keeps_its_id():
    design = _design(pis=_pis(r1=700.0))
    before = _radius_issue(design)
    downstream = _design(pis=_pis(r1=700.0, r2=2500.0))
    after = _radius_issue(downstream)
    assert after.id == before.id and after.s_from == pytest.approx(before.s_from, abs=1e-9)


def test_an_issue_moved_within_its_bucket_keeps_its_id_and_further_changes_it():
    design = _design(pis=_pis(r1=700.0))
    before = _radius_issue(design)
    start_of_bucket = math.floor(before.s_from / BUCKET_M) * BUCKET_M
    # moving the start point back along the first straight by x moves every station on by x
    within = start_of_bucket + 9.5 - before.s_from
    moved = _radius_issue(_design(pis=_pis(r1=700.0, start=-within)))
    assert moved.s_from == pytest.approx(before.s_from + within, abs=1e-6)
    assert moved.id == before.id
    further = _radius_issue(_design(pis=_pis(r1=700.0, start=-(within + 1.0))))
    assert math.floor(further.s_from / BUCKET_M) != math.floor(before.s_from / BUCKET_M)
    assert further.id != before.id


# --- criterion 8 and contract item 7: the permitted speed agrees with COYPU --------------------------------


def test_the_permitted_speed_agrees_with_the_coypu_engine_on_200_seeded_inputs():
    """`calculateSpeed(D, I, kappa, round, vInit)` with rounding off (`round` 0) is
    sqrt(|D + I|/(11.8·|kappa|)); its `self` holds no state the formula reads."""
    engine = object.__new__(GeometryCalculator)
    rng = np.random.default_rng(189)
    worst = 0.0
    for _ in range(200):
        radius = float(rng.uniform(50.0, 10000.0))
        cant = float(rng.uniform(0.0, 180.0))
        deficiency = float(rng.uniform(0.0, 150.0))
        kappa = float(rng.choice((-1.0, 1.0))) / radius
        theirs = float(engine.calculateSpeed(cant, deficiency, kappa, 0, 0.0))
        ours = permitted_speed(radius, cant, deficiency)
        worst = max(worst, abs(ours - theirs) / theirs)
    print(f"\nCOYPU agreement: worst relative difference {worst:.2e} over 200 inputs")
    assert worst <= 1e-12


def test_the_coefficient_scales_with_the_base():
    assert coefficient() == 11.8
    assert coefficient(1435.0) == pytest.approx(11.8 * 1435.0 / 1500.0, rel=1e-15)
    assert permitted_speed(math.inf, 0.0, 100.0) == math.inf


def test_the_band_speed_on_a_curve_is_the_fastest_band_that_holds():
    pack = load_pack(PACK)
    # 1200 m and 100 mm: 100 km/h in the first band (capped), 142.6 km/h in the second, which holds
    assert curve_speed(pack, "heavy_rail", 1200.0, 100.0) == pytest.approx(math.sqrt(1200.0 * 200.0 / C))
    # 300 m and no cant: 50.4 km/h; the second band's 50.4 km/h is not above 100 km/h, so the first holds
    assert curve_speed(pack, "heavy_rail", 300.0, 0.0) == pytest.approx(math.sqrt(300.0 * 100.0 / C))
    assert curve_speed(pack, "heavy_rail", None, 0.0) == 160.0
