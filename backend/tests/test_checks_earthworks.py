"""T-203 Part B, the earthworks and drainage checks, on a corridor the sweep built (family `earthworks`).

A built cut or fill slope steeper than `cut_slope.max` or `fill_slope.max` gives one issue per run of
sections, a formation narrower than `formation.min_width` gives one per run, and a flat formation
(`drainage_gradient.min`) longer than `drainage.flat_length.max` gives one per flat run. A design without a
current corridor build, or a pack without the limit, is reported not checked and never passes. The checks are
not span-local: a live run leaves them out."""

from __future__ import annotations

from dataclasses import replace

import numpy as np
import pytest

from coypu_design.alignment.alignment_design import PI, VPI, AlignmentDesign, evaluate_full
from coypu_design.checks import StaticView, checks, run
from coypu_design.checks.earthworks import CORRIDOR_NOT_BUILT
from coypu_design.checks.issues import NotChecked
from coypu_design.earthworks import station_grid
from coypu_design.rules import load_pack
from coypu_design.sections.evaluate import CorridorDesign
from coypu_design.sections.sweep import sweep
from coypu_kernel.modes import Mode
from test_sections import PHASE_ONE, load, whole

LENGTH = 1000.0
BASE = {
    "cut_slope.max": "1:1.25",
    "fill_slope.max": "1:1.25",
    "formation.min_width": "6 m",
    "drainage_gradient.min": "2 ‰",
    "drainage.flat_length.max": "200 m",
}


def pack_of(limits: dict[str, str]):
    lines = "".join(f"  {name}: {value}\n" for name, value in limits.items())
    return load_pack(
        "schema: coypu/rules/1\nname: earthworks test\nmodes: [heavy_rail]\ncommon:\n"
        + lines
        + "bands:\n  - v_max_kmh: 160\n    limits:\n      radius.min: 300 m\n"
    )


def section_with(slope: str = "1:1.5", width_m: float = 6.0):
    text = PHASE_ONE.replace('cut: {slope: "1:1.5"}', f'cut: {{slope: "{slope}"}}')
    text = text.replace('fill: {slope: "1:1.5"}', f'fill: {{slope: "{slope}"}}')
    return load(text.replace("formation_width: 6 m", f"formation_width: {width_m:g} m"))


def ground(level: float):
    def heights(e, n):
        e = np.asarray(e, dtype=np.float64)
        return np.full(len(e), level), np.zeros(len(e), dtype=np.int16)

    return heights


def alignment(grade_permille: float = 0.0):
    design = AlignmentDesign(
        id="d",
        name="d",
        mode=Mode.HEAVY_RAIL,
        station_start=0.0,
        pis=(PI(0.0, 0.0, None), PI(LENGTH, 0.0, None)),
        vpis=(VPI(0.0, 200.0), VPI(LENGTH, 200.0 + grade_permille * LENGTH / 1000.0)),
    )
    return evaluate_full(design)


def built(evaluation, section, heights):
    line = evaluation.alignment
    design = CorridorDesign(line, (whole(line, section),), heights=heights)
    return sweep(design, stations=station_grid(line.station_start, line.station_end, 5.0))


def view_of(evaluation, corridor=None):
    corridors = {} if corridor is None else {"d": corridor}
    return StaticView({"d": evaluation}, corridors=corridors)


def of(result, check: str) -> list:
    return [issue for issue in result.issues if issue.check == check]


CUT_STEEP = (alignment(), section_with("1:1.5"), ground(205.0))  # a cut at 1:1.5: rises 0.667 per run
FILL_STEEP = (alignment(), section_with("1:1.5"), ground(190.0))  # a fill at 1:1.5


# --- slopes -------------------------------------------------------------------------------------------------


def test_a_cut_slope_steeper_than_its_limit_gives_one_issue_over_its_run():
    ev, section, heights = CUT_STEEP
    corridor = built(ev, section, heights)
    result = run(view_of(ev, corridor), pack_of({**BASE, "cut_slope.max": "1:2"}))
    (issue,) = of(result, "earthworks.cut_slope")
    assert issue.objects == ("d",)
    assert (issue.family, issue.severity, issue.unit) == ("earthworks", "error", "")
    assert issue.value == pytest.approx(1.0 / 1.5, rel=1e-6)
    assert issue.limit == pytest.approx(0.5)
    assert issue.s_from == pytest.approx(0.0, abs=1e-6)
    assert issue.s_to == pytest.approx(LENGTH, abs=1e-6)
    assert issue.args["kind"] == "cut"


def test_a_cut_slope_no_steeper_than_its_limit_gives_none():
    ev, section, heights = CUT_STEEP
    corridor = built(ev, section, heights)
    result = run(view_of(ev, corridor), pack_of(BASE))  # a rise of 0.667 per run is not above 0.8 (1:1.25)
    assert of(result, "earthworks.cut_slope") == []


def test_a_fill_slope_steeper_than_its_limit_gives_one_fill_issue_and_no_cut_issue():
    ev, section, heights = FILL_STEEP
    corridor = built(ev, section, heights)
    result = run(view_of(ev, corridor), pack_of({**BASE, "fill_slope.max": "1:2", "cut_slope.max": "1:2"}))
    (issue,) = of(result, "earthworks.fill_slope")
    assert issue.args["kind"] == "fill"
    assert issue.value == pytest.approx(1.0 / 1.5, rel=1e-6)
    assert of(result, "earthworks.cut_slope") == []  # a fill has no cut slope to be steep


# --- formation ----------------------------------------------------------------------------------------------


def test_a_formation_narrower_than_its_minimum_gives_one_issue_over_its_run():
    ev = alignment()
    corridor = built(ev, section_with(width_m=6.0), ground(205.0))
    result = run(view_of(ev, corridor), pack_of({**BASE, "formation.min_width": "7 m"}))
    (issue,) = of(result, "earthworks.formation")
    assert issue.value == pytest.approx(6.0, abs=1e-6)
    assert (issue.limit, issue.unit) == (pytest.approx(7.0), "m")
    assert (issue.s_from, issue.s_to) == pytest.approx((0.0, LENGTH), abs=1e-6)


def test_a_formation_as_wide_as_its_minimum_gives_none():
    ev = alignment()
    corridor = built(ev, section_with(width_m=6.0), ground(205.0))
    assert of(run(view_of(ev, corridor), pack_of(BASE)), "earthworks.formation") == []
    assert (
        of(
            run(view_of(ev, corridor), pack_of({**BASE, "formation.min_width": "5 m"})),
            "earthworks.formation",
        )
        == []
    )


# --- drainage -----------------------------------------------------------------------------------------------


def test_a_flat_formation_longer_than_the_flat_length_gives_one_issue_per_run():
    ev = alignment(0.0)
    corridor = built(ev, section_with(), ground(205.0))
    result = run(view_of(ev, corridor), pack_of(BASE))
    issues = of(result, "drainage.gradient")
    assert sorted(issue.args["side"] for issue in issues) == ["L", "R"]
    for issue in issues:
        assert issue.value == pytest.approx(LENGTH, abs=1e-6)
        assert (issue.limit, issue.unit) == (pytest.approx(200.0), "m")
        assert issue.args["gradient_min"] == pytest.approx(2.0)
        assert (issue.s_from, issue.s_to) == pytest.approx((0.0, LENGTH), abs=1e-6)


def test_a_formation_falling_at_its_minimum_gradient_gives_none():
    ev = alignment(10.0)  # falls 10 ‰: no flat run
    corridor = built(ev, section_with(), ground(205.0))
    assert of(run(view_of(ev, corridor), pack_of(BASE)), "drainage.gradient") == []


def test_a_flat_run_no_longer_than_the_flat_length_limit_gives_none():
    ev = alignment(0.0)
    corridor = built(ev, section_with(), ground(205.0))
    assert (
        of(
            run(view_of(ev, corridor), pack_of({**BASE, "drainage.flat_length.max": "2000 m"})),
            "drainage.gradient",
        )
        == []
    )


# --- not checked, never passed ------------------------------------------------------------------------------


def test_a_design_without_a_corridor_build_is_reported_not_checked_and_never_passes():
    ev, section, heights = CUT_STEEP
    result = run(view_of(ev), pack_of({**BASE, "cut_slope.max": "1:2"}))
    assert result.issues == ()
    # T-261: the entry names the design without a build
    assert (
        NotChecked("earthworks.cut_slope", CORRIDOR_NOT_BUILT, "corridor_not_built", ("d",))
        in result.not_checked
    )
    assert (
        NotChecked("drainage.gradient", CORRIDOR_NOT_BUILT, "corridor_not_built", ("d",))
        in result.not_checked
    )
    assert CORRIDOR_NOT_BUILT == "checks.corridor_not_built"
    assert {entry.reason for entry in result.not_checked if entry.limit == CORRIDOR_NOT_BUILT} == {
        "corridor_not_built"
    }


def test_a_pack_without_the_slope_limit_reports_it_not_checked():
    ev, section, heights = CUT_STEEP
    corridor = built(ev, section, heights)
    limits = {name: value for name, value in BASE.items() if name != "cut_slope.max"}
    result = run(view_of(ev, corridor), pack_of({**limits, "fill_slope.max": "1:1.25"}))
    assert NotChecked("earthworks.cut_slope", "cut_slope.max") in result.not_checked
    assert of(result, "earthworks.cut_slope") == []


# --- the earthworks checks are not span-local ---------------------------------------------------------------


def test_the_earthworks_checks_do_not_run_on_a_span():
    ev, section, heights = CUT_STEEP
    corridor = built(ev, section, heights)
    full = run(view_of(ev, corridor), pack_of({**BASE, "cut_slope.max": "1:2"}))
    live = run(view_of(ev, corridor), pack_of({**BASE, "cut_slope.max": "1:2"}), span=(("d", 0.0, 500.0),))
    assert of(full, "earthworks.cut_slope")
    assert live.issues == ()
    assert not any(check.startswith(("earthworks.", "drainage.")) for check, *_rest in live.not_checked)


def test_the_earthworks_and_drainage_checks_are_registered_in_their_family():
    by_id = {check.id: check for check in checks()}
    for name in (
        "earthworks.cut_slope",
        "earthworks.fill_slope",
        "earthworks.formation",
        "drainage.gradient",
    ):
        assert by_id[name].family == "earthworks"
        assert by_id[name].span_local is False


def one_sided_ditch_corridor(ev):
    """A built corridor whose left side has a ditch falling 10 per mille (its invert below the formation) and
    whose right side has only its flat formation edge: each side is read on its own."""
    base = built(ev, section_with(), ground(205.0))
    template = base.sections[0]
    sections = []
    for station in base.stations:
        invert = 99.0 - 0.01 * float(station)
        sections.append(
            replace(
                template,
                station=float(station),
                flags=0,
                offset=np.array([0.0, -3.0, 3.0, -4.5]),
                height=np.array([100.0, 100.0, 100.0, invert]),
                links=np.array([[0, 1], [0, 2], [1, 3]], dtype=np.int32),
                link_code=("formation", "formation", "ditch"),
                link_key=("formation.L.0", "formation.R.0", "daylight.L.cut.0"),
            )
        )
    return replace(base, sections=tuple(sections))


def test_a_ditch_on_one_side_only_gives_the_drainage_issue_on_the_side_without_one():
    ev = alignment(0.0)
    corridor = one_sided_ditch_corridor(ev)
    (issue,) = of(run(view_of(ev, corridor), pack_of(BASE)), "drainage.gradient")
    assert issue.args["side"] == "R"
    assert issue.value == pytest.approx(LENGTH, abs=1e-6)
