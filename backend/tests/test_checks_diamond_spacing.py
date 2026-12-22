"""T-242: a diamond's tracks (ADR 0021 §2, amended 2026-12-21), on synthetic layouts.

- The two designs a diamond crosses give no spacing issue near the crossing, and the same two designs with no
  diamond give one there.
- A leg that one of them continues from gives none near the crossing either, also when the diamond's extent
  reaches onto the leg, and the same layout with no diamond gives one on the leg.
- A design that crosses and then runs on parallel too close is still an issue, from where it turns parallel.
"""

from __future__ import annotations

from dataclasses import replace

import numpy as np
import pytest

from coypu_design.alignment.alignment_design import PI, VPI, AlignmentDesign, evaluate_full
from coypu_design.checks import JunctionExtent, StaticView, run
from coypu_design.junctions.family import DIAMOND, TURNOUT
from coypu_design.rules import load_pack
from coypu_kernel.modes import Mode

PACK = """\
schema: coypu/rules/1
name: diamond tracks
modes: [heavy_rail]
common:
  track_spacing.min: 4 m
  track_spacing.max_search_m: 10 m
bands:
  - v_max_kmh: 160
    limits:
      radius.min: 250 m
      cant_deficiency.max: 300 mm
"""
SPACING = "track_spacing.min"
PARALLEL_AT = 3.0  # where the crossing design of the last layout runs on, under the 4 m limit
HALF_EXTENT_M = 10.0


def _design(design_id: str, points: list[tuple[float, float, float | None]]) -> AlignmentDesign:
    pis = tuple(PI(e, n, radius) for e, n, radius in points)
    stub = (VPI(0.0, 100.0), VPI(1.0, 100.0))
    flat = AlignmentDesign(design_id, design_id, Mode.HEAVY_RAIL, 0.0, pis, stub)
    end = evaluate_full(flat).alignment.station_end
    return replace(flat, vpis=(VPI(0.0, 100.0), VPI(end, 100.0)))


def _evaluated(*designs: AlignmentDesign) -> dict:
    return {design.id: evaluate_full(design) for design in designs}


def _crossing_station(evaluations: dict, design_id: str) -> float:
    """The station where a design crosses the line y = 0 (the track `b` of every layout), to a centimetre."""
    h = evaluations[design_id].alignment.horizontal
    stations = np.arange(float(h.stations[0]), float(h.station_end), 0.01)
    return float(stations[np.argmin(np.abs(h.point(stations)[:, 1]))])


def _diamond(evaluations: dict, crossing: str, b_station: float) -> tuple[JunctionExtent, ...]:
    s = _crossing_station(evaluations, crossing)
    return (
        JunctionExtent("d", "b", b_station - HALF_EXTENT_M, b_station + HALF_EXTENT_M, DIAMOND),
        JunctionExtent("d", crossing, s - HALF_EXTENT_M, s + HALF_EXTENT_M, DIAMOND),
    )


def _spacing(view: StaticView) -> list:
    return [issue for issue in run(view, load_pack(PACK)).issues if issue.check == SPACING]


# --- two designs a diamond crosses ------------------------------------------------------------------------


def _crossing() -> dict:
    """Track `b` (y = 0) and design `a`, a straight that crosses it at 500 m at 36.9 degrees."""
    return _evaluated(
        _design("b", [(0.0, 0.0, None), (1000.0, 0.0, None)]),
        _design("a", [(300.0, -150.0, None), (700.0, 150.0, None)]),
    )


def test_a_diamonds_two_tracks_give_no_spacing_issue_near_the_crossing():
    evaluations = _crossing()
    view = StaticView(evaluations, junction_extents=_diamond(evaluations, "a", 500.0))
    assert _spacing(view) == []


def test_the_same_two_designs_without_the_diamond_give_their_crossing():
    (issue,) = _spacing(StaticView(_crossing()))
    assert frozenset(issue.objects) == {"a", "b"}
    assert issue.value == pytest.approx(0.0, abs=2.0)


# --- a diamond known by its kind (T-265, contract 6) --------------------------------------------------------


def _with_far_track() -> dict:
    """The crossing of `_crossing` and a third design `z`, a straight 200 m to the left of `b`."""
    return {**_crossing(), **_evaluated(_design("z", [(0.0, 200.0, None), (1000.0, 200.0, None)]))}


def test_a_diamond_with_an_extent_on_a_third_design_is_known_by_its_kind():
    """An unusual shape: the diamond's extents lie on three designs, none continuing from a leg, so its shape
    is not two crossed tracks; its kind still names it a diamond, and its crossing gives no issue."""
    evaluations = _with_far_track()
    extents = (*_diamond(evaluations, "a", 500.0), JunctionExtent("d", "z", 490.0, 510.0, DIAMOND))
    assert _spacing(StaticView(evaluations, junction_extents=extents)) == []


def test_a_junction_of_another_kind_shaped_like_a_diamond_is_not_one():
    evaluations = _crossing()
    extents = tuple(replace(extent, kind=TURNOUT) for extent in _diamond(evaluations, "a", 500.0))
    (issue,) = _spacing(StaticView(evaluations, junction_extents=extents))
    assert frozenset(issue.objects) == {"a", "b"}


# --- a leg that a crossing design continues from ----------------------------------------------------------


def _leg_layout() -> dict:
    """Track `t` (y = -10) with a turnout's straight leg `leg` from (300, -10) to (390, -1), and `a`, which
    continues from the leg's end in the same line and crosses track `b` (y = 0) at 400 m."""
    return _evaluated(
        _design("t", [(0.0, -10.0, None), (1000.0, -10.0, None)]),
        _design("b", [(0.0, 0.0, None), (1000.0, 0.0, None)]),
        _design("leg", [(300.0, -10.0, None), (390.0, -1.0, None)]),
        _design("a", [(390.0, -1.0, None), (500.0, 10.0, None)]),
    )


def _leg_view(evaluations: dict, *, with_diamond: bool, over_the_join: bool = False) -> StaticView:
    turnout = (JunctionExtent("j", "t", 290.0, 400.0, TURNOUT),)
    crossing = _diamond(evaluations, "a", 400.0) if with_diamond else ()
    if over_the_join:  # the crossing's extent reaches back over the join onto the leg's last metre
        end = float(evaluations["leg"].alignment.horizontal.station_end)
        crossing = (*crossing, JunctionExtent("d", "leg", end - 1.0, end, DIAMOND))
    return StaticView(
        evaluations, junction_extents=turnout + crossing, legs={"leg": "j"}, continuations={"a": "leg"}
    )


@pytest.mark.parametrize("over_the_join", [False, True])
def test_a_leg_a_crossing_design_continues_from_gives_no_spacing_issue_near_the_crossing(over_the_join):
    assert _spacing(_leg_view(_leg_layout(), with_diamond=True, over_the_join=over_the_join)) == []


def test_the_same_leg_without_the_diamond_gives_its_spacing_and_the_crossings():
    pairs = {frozenset(issue.objects) for issue in _spacing(_leg_view(_leg_layout(), with_diamond=False))}
    assert pairs == {frozenset({"leg", "b"}), frozenset({"a", "b"})}


# --- a pair that runs on parallel too close past the crossing ---------------------------------------------


def _runs_on() -> dict:
    """Track `b` (y = 0) and design `c`, which crosses it near 290 m and turns, on an arc of 500 m, to run on
    parallel 3 m to its left."""
    return _evaluated(
        _design("b", [(0.0, 0.0, None), (1000.0, 0.0, None)]),
        _design("c", [(200.0, -30.0, None), (300.0, PARALLEL_AT, 500.0), (1000.0, PARALLEL_AT, None)]),
    )


def test_a_pair_that_runs_on_parallel_too_close_past_the_crossing_is_still_an_error():
    evaluations = _runs_on()
    h = evaluations["c"].alignment.horizontal
    crossing_x = float(h.point(np.array([_crossing_station(evaluations, "c")]))[0, 0])
    (issue,) = _spacing(StaticView(evaluations, junction_extents=_diamond(evaluations, "c", crossing_x)))
    assert frozenset(issue.objects) == {"b", "c"} and issue.args["design"] == "b"
    assert issue.severity == "error"
    assert issue.value == pytest.approx(PARALLEL_AT, abs=1e-3)
    # b is sampled (the lower id): the run starts where the arc has turned c parallel, past the crossing
    assert issue.s_from > crossing_x + HALF_EXTENT_M
    assert issue.s_to == pytest.approx(1000.0, abs=1e-6)
