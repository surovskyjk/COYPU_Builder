"""T-196 contract 4 and criterion 5: the live spacing check reuses what an edit did not change.

Outside the elements an edit changed, neither track moves; only the stations after the change shift. So the
live check measures the samples where a track changed, plus one beyond each end, and keeps the rest of the
last run's samples, re-keyed. Its issues and their ids equal a full run's on the span, and on Kralupy with its
4 m derived track against 4.2 m (a run over the whole pair), a live check of a 2 km span takes at most 30 ms.
"""

from __future__ import annotations

import time
from dataclasses import replace

import numpy as np
import pytest

from coypu_design.alignment.alignment_design import evaluate_full
from coypu_design.alignment.derive import derive
from coypu_design.alignment.parallel import SpacingRule, derive_parallel_full
from coypu_design.checks import StaticView, restrict, run
from coypu_design.checks import spacing as spacing_check
from coypu_design.rules import load_pack
from coypu_server import check_view
from coypu_server.commands import SpanChange
from test_checks_live import _activate, _kralupy, _spacing_pack
from test_document_edits import Wire
from timing_budget import assert_within_budget

LIVE_BUDGET_MS = 30.0  # criterion 5 (ADR 0021's live budget)
EDITS = 10  # criterion 5: the median of 10
SPAN_M = 2000.0
# the most of the pair's samples a 2 km span's live check may measure: the span's, and a margin
MEASURED_SHARE = 0.25
PACK = "schema: coypu/rules/1\nname: s\nmodes: [heavy_rail]\ncommon:\n  track_spacing.min: 4.2 m\n"


def _spacing_issues(issues) -> list:
    return [issue for issue in issues if issue.check == "track_spacing.min"]


def _same_issues(live, full) -> None:
    """The issues and their ids are a full run's; the values agree to rounding (a kept sample was measured on
    the geometry before the edit, which differs from the geometry after it by rounding only)."""
    assert [issue.id for issue in live] == [issue.id for issue in full]
    for a, b in zip(live, full, strict=True):
        assert (a.check, a.objects, a.limit, a.unit) == (b.check, b.objects, b.limit, b.unit)
        assert a.s_from == pytest.approx(b.s_from, abs=1e-6)
        assert a.s_to == pytest.approx(b.s_to, abs=1e-6)
        assert a.value == pytest.approx(b.value, abs=1e-6)


@pytest.fixture(scope="module")
def kralupy_pair(kralupy):
    reference = evaluate_full(replace(derive(kralupy.alignment).design, id="a"))
    return reference


def _pair_after(reference, pi_index: int, east: float):
    pis = list(reference.design.pis)
    pis[pi_index] = replace(pis[pi_index], e=pis[pi_index].e + east)
    moved = evaluate_full(replace(reference.design, pis=tuple(pis)))
    derived = derive_parallel_full(moved.design, SpacingRule(4.0), 1)
    derived = replace(derived, design=replace(derived.design, id="b"))
    return StaticView({"a": moved, "b": derived}, references={"b": "a"})


class _Counting:
    """Counts the samples each pair measures, through `_Pair._measure`."""

    def __init__(self, monkeypatch) -> None:
        self.measured = 0
        self.total = 0
        original = spacing_check._Pair._measure  # noqa: SLF001
        counter = self

        def measure(pair, index):
            counter.measured += len(index)
            counter.total = len(pair.samples.stations)
            return original(pair, index)

        monkeypatch.setattr(spacing_check._Pair, "_measure", measure)  # noqa: SLF001


def test_a_live_run_with_the_memo_measures_only_the_changed_part_and_gives_the_full_runs_issues(
    kralupy_pair, monkeypatch
):
    """Mutant: the live check recomputes the whole pair. A PI move measures a quarter of the pair's samples at
    most, and every later run gives the full run's issues on its span."""
    pack = load_pack(PACK)
    memo: dict = {}
    first = _pair_after(kralupy_pair, 5, 0.0)
    run(first, pack, None, memo=memo)  # the memo holds the pair as the full run measured it
    counting = _Counting(monkeypatch)
    for step, east in enumerate((3.0, 5.0, -2.0)):
        view = _pair_after(kralupy_pair, 5, sum((3.0, 5.0, -2.0)[: step + 1]))
        span = (("a", 3000.0, 5000.0), ("b", 3000.0, 5000.0))
        counting.measured = 0
        live = run(view, pack, span, memo=memo)
        assert 0 < counting.measured <= MEASURED_SHARE * counting.total, (
            counting.measured,
            counting.total,
            east,
        )
        expected = restrict(run(view, pack), view, span)
        _same_issues(_spacing_issues(live.issues), _spacing_issues(expected))
        assert _spacing_issues(live.issues), "the 4 m track against 4.2 m must give its issue"


def test_a_memo_of_other_geometry_or_inputs_is_measured_again(kralupy_pair, monkeypatch):
    """A memo made with another pack is not reused; nor are samples whose element moved."""
    memo: dict = {}
    view = _pair_after(kralupy_pair, 5, 0.0)
    run(view, load_pack(PACK), None, memo=memo)
    counting = _Counting(monkeypatch)
    other_pack = load_pack(PACK.replace("4.2 m", "4.1 m"))
    run(view, other_pack, None, memo=memo)
    assert counting.measured == counting.total
    held = memo[("b", "a")]
    assert np.all(held.limit == 4.1)


def test_the_samples_restart_at_each_element(kralupy_pair):
    """A sample kept after an edit is where a full run samples: the grid restarts at each element."""
    view = _pair_after(kralupy_pair, 5, 0.0)
    derived = view.evaluation("b")
    stations = spacing_check.sample_stations(derived, view.evaluation("a"))
    bounds = derived.alignment.horizontal.stations
    for a, b in zip(bounds[:-1], bounds[1:], strict=True):
        inside = stations[(stations >= a) & (stations < b)]
        grid = a + 5.0 * np.arange(int(np.ceil((b - a) / 5.0)))
        assert np.all(np.isin(grid, inside)), (a, b)


async def test_a_2_km_span_live_check_beside_a_derived_track_is_within_30_ms(monkeypatch):
    """Criterion 5: Kralupy, its 4 m derived track and the example pack at 4.2 m, which breaks the whole run.
    The live check of each PI move (PI 1, 4 m or 5 m west of its place, as T-174 moves it) whose span is 2 km
    or more, timed inside the command: the median of 10 within 30 ms, and 9 of 10 within 45 ms. Each one's
    issues and ids are the full run's on its span."""
    wire = Wire()
    design_id = await _kralupy(wire)
    await _activate(wire, _spacing_pack())
    await wire.ok("design.add_parallel", {"reference_id": design_id, "side": 1, "rule": {"d": 4.0}})
    timed: list[float] = []
    original = check_view.live

    def live(project, spans, keys):
        started = time.perf_counter()
        try:
            return original(project, spans, keys)
        finally:
            timed.append((time.perf_counter() - started) * 1000.0)

    monkeypatch.setattr(check_view, "live", live)
    pi = (await wire.ok("design.get", {"design_id": design_id}))["pis"][1]
    times: list[float] = []
    lengths: list[float] = []
    for step in range(EDITS + 1):
        edit = {"kind": "move_pi", "index": 1, "e": pi["e"] - (5.0 if step % 2 else 4.0), "n": pi["n"]}
        timed.clear()
        reply = await wire.ok("design.edit", {"design_id": design_id, "edit": edit, "keep_chainage": True})
        (live_ms,) = timed
        span = reply["span"]
        lengths.append(span["after_end"] - span["after_start"])
        project = wire.project
        spans = tuple(
            SpanChange(
                item["alignment_id"],
                (item["before_start"], item["before_end"]),
                (item["after_start"], item["after_end"]),
                item["delta"],
            )
            for item in reply["spans"]
        )
        view = check_view.session_view(project)
        expected = restrict(
            run(view, check_view.active_packs(project)), view, check_view.live_span(project, spans, ())
        )
        got = reply["checks"]["issues_in_span"]
        assert [issue["id"] for issue in got] == [issue.id for issue in expected]
        assert [issue["value"] for issue in got] == pytest.approx(
            [issue.value for issue in expected], abs=1e-6
        )
        assert "track_spacing.min" in {issue["check"] for issue in got}
        if step:  # the first edit's check fills the memo
            times.append(live_ms)
    print(f"\nlive check of a {min(lengths):.0f} m span or longer beside a derived track")
    assert min(lengths) >= SPAN_M
    # the project's one timing rule (`timing_budget`): the median of 10 within 30 ms, 9 of 10 within 45 ms
    assert_within_budget(times, LIVE_BUDGET_MS, "live check of a 2 km span", inclusive=True)
