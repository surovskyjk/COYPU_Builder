"""The points a parallel track's derivation sets in its profile (T-309's second round): what the checks, the
file, an edit and a project of an earlier version make of them. How well they keep the height is measured by
the second method in `tests/accuracy/test_parallel_heights.py`."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from dataclasses import replace

import numpy as np
import pytest

from accuracy.test_parallel_heights import beside, line
from coypu_design.alignment.alignment_design import VPI, evaluate_full
from coypu_design.alignment.edits import move_vpi, set_vertical_radius
from coypu_design.alignment.parallel import SpacingRule, outdated_by, regenerate
from coypu_design.checks import StaticView, run
from coypu_design.rules import load_pack
from coypu_document import design_codec
from coypu_server.session import Session
from fixtures.synthetic.placement import ok

PACK = """\
schema: coypu/rules/1
name: test limits
modes: [heavy_rail]
common:
  vertical_radius.min: {radius} m
bands:
  - v_max_kmh: 300
    limits:
      gradient.max: {grade} ‰
"""


def _issues(evaluation, grade: float, radius: float) -> list:
    result = run(StaticView({"d": evaluation}), load_pack(PACK.format(grade=grade, radius=radius)))
    return [i for i in result.issues if i.check in ("gradient.max", "vertical_radius.min")]


def test_a_derived_track_has_as_many_findings_as_its_main_track():
    """Two grades and a vertical curve cut at a joint: the derivation adds curves of its own, and
    each grade line and each curve is still one finding."""
    main = line(300.0, 90.0, 200.0, 100.0, curve=("ts", 3000.0, -0.02))
    track = beside(main, 1, 4.0)
    assert sum(vpi.derived for vpi in track.design.vpis) >= 5
    assert _issues(track, 45.0, 2500.0) == [], "the small angles are no finding"
    expected = [(i.check, round(i.value)) for i in _issues(main, 15.0, 4000.0)]
    found = [(i.check, round(i.value)) for i in _issues(track, 15.0, 4000.0)]
    assert [c for c, _ in found] == [c for c, _ in expected] and len(expected) == 3
    steepest = max(i.value for i in _issues(track, 15.0, 4000.0) if i.check == "gradient.max")
    assert steepest == pytest.approx(40.0, abs=0.6)


def test_a_grade_line_is_checked_where_its_arc_makes_it_steepest():
    track = beside(line(25.0, 75.0, 100.0, 10.0, grade=0.06), 1, 3.0)
    [issue] = _issues(track, 62.0, 100.0)
    assert issue.value == pytest.approx(60.0 * 25.0 / 22.0, abs=0.2)


def test_a_point_the_designer_edits_is_the_designers():
    track = beside(line(300.0, 90.0, 200.0, 100.0), 1, 4.0)
    vpi = track.design.vpis[2]
    assert vpi.derived
    moved = move_vpi(track.design, 2, height=vpi.height + 0.1).design.vpis
    assert not moved[2].derived and moved[1].derived
    rounded = set_vertical_radius(track.design, 2, 5000.0).design.vpis
    assert not rounded[2].derived


def test_the_file_keeps_which_points_are_derived_and_an_old_file_has_none():
    design = beside(line(300.0, 90.0, 200.0, 100.0), 1, 4.0).design
    held = design_codec.design_to_builtin(design)
    assert design_codec.design_from_builtin(held, design.id) == design
    assert "derived" not in held["vpis"][0], "a design without derived points keeps its text and its hash"
    for item in held["vpis"]:
        item.pop("derived", None)
    assert not any(vpi.derived for vpi in design_codec.design_from_builtin(held, design.id).vpis)


def _as_before(track, main):
    """The track as an earlier version derived it: points only where the main track has them."""
    ends = (track.design.vpis[0], track.design.vpis[-1])
    assert len(main.design.vpis) == 2
    return evaluate_full(replace(track.design, vpis=tuple(VPI(v.station, v.height) for v in ends)))


def test_a_track_of_an_earlier_version_is_known_by_its_heights():
    main = line(300.0, 90.0, 500.0, 100.0)
    track = beside(main, 1, 4.0)
    assert outdated_by(track, main, SpacingRule(4.0), 1) == 0.0
    old = _as_before(track, main)
    assert outdated_by(old, main, SpacingRule(4.0), 1) == pytest.approx(0.0816, abs=1e-3)
    level = line(300.0, 90.0, 500.0, 100.0, grade=0.0)
    assert outdated_by(beside(level, 1, 4.0), level, SpacingRule(4.0), 1) == 0.0


def test_an_edit_of_the_reference_derives_an_old_track_anew_and_its_span_covers_what_moved():
    main = line(300.0, 90.0, 500.0, 100.0)
    old = _as_before(beside(main, 1, 4.0), main)
    raised = move_vpi(main.design, 1, height=main.design.vpis[1].height + 0.5).evaluation
    result = regenerate(old, raised, SpacingRule(4.0), 1)
    fresh = beside(raised, 1, 4.0).alignment.vertical
    now = result.evaluation.alignment.vertical
    stations = np.linspace(0.0, old.alignment.station_end, 500)
    np.testing.assert_allclose(now.elevation(stations), fresh.elevation(stations), atol=1e-6)
    moved = stations[np.abs(now.elevation(stations) - old.alignment.vertical.elevation(stations)) > 1e-6]
    assert result.span.before[0] <= moved[0] and result.span.before[1] >= moved[-1]


@pytest.mark.parametrize("side", [1, -1])
@pytest.mark.parametrize("transition", [10.0, 0.0])
def test_the_gradient_of_a_derived_track_never_turns_at_a_point(side, transition):
    """An export with a strict rule for the joints of a profile (IFC, 1e-9) takes it: every turn of the
    gradient is a vertical curve, and the curves that touch leave no grade line between them."""
    main = line(25.0, 75.0, 100.0, transition, grade=0.06, curve=("ts", 300.0, -0.02))
    vertical = beside(main, side, 3.0).alignment.vertical
    turns = np.abs(np.diff(vertical.grades))
    half = vertical.curve_half_lengths()[1:-1]
    assert np.all((half > 0.0) | (turns < 1e-9))
    begins, ends = vertical.pvi_stations[1:-1] - half, vertical.pvi_stations[1:-1] + half
    gaps = begins[1:] - ends[:-1]
    assert np.all((np.abs(gaps) < 1e-6) | (gaps > 0.01)), "no curves that overlap or nearly touch"


async def test_an_old_project_opens_with_a_word_and_is_derived_again_on_request(tmp_path):
    """Nothing is derived on opening. The open names the track, the track says how far it is off, the same
    rule sent again derives it as one step of the history, and undo gives the old heights back."""
    session = Session(session_id="old", expected_token=None, hello_received=True)
    await ok(session, "project.new", {"crs": "EPSG:5514"})
    main = line(300.0, 90.0, 500.0, 100.0)
    corner = {"kind": "clothoid", "length": 100.0}
    pis = [{"e": p.e, "n": p.n} for p in main.design.pis]
    pis[1] |= {"radius": 300.0, "entry": corner, "exit": corner}
    vpis = [{"station": v.station, "height": v.height} for v in main.design.vpis]
    created = await ok(session, "design.create", {"name": "Main", "pis": pis, "vpis": vpis})
    rule = {"d": 4.0}
    request = {"reference_id": created["design_id"], "side": 1, "rule": rule, "name": "Second"}
    track = (await ok(session, "design.add_parallel", request))["design_id"]
    fresh = await ok(session, "design.get", {"design_id": track})
    assert "outdated_mm" not in fresh["derived"]
    path = tmp_path / "old.coypub"
    await ok(session, "project.save", {"path": str(path)})
    held = json.loads(session.project.design[track].data)
    held["design"]["vpis"] = [held["design"]["vpis"][0], held["design"]["vpis"][-1]]
    await ok(session, "project.new", {})
    with closing(sqlite3.connect(path)) as conn, conn:  # the row as an earlier version wrote it
        conn.execute("UPDATE entity SET data = ? WHERE id = ?", (json.dumps(held), track))

    opened = await ok(session, "project.open", {"path": str(path)})
    [word] = [w for w in opened["warnings"] if "Second" in w]
    assert "82 mm" in word and "Derive again" in word
    old = await ok(session, "design.get", {"design_id": track})
    assert len(old["vpis"]) == 2 and old["derived"]["outdated_mm"] == pytest.approx(81.6, abs=1.0)
    reply = await ok(session, "design.set_spacing_rule", {"design_id": track, "rule": rule})
    assert [span["alignment_id"] for span in reply["spans"]] == [track]
    again = await ok(session, "design.get", {"design_id": track})
    assert again["vpis"] == fresh["vpis"] and "outdated_mm" not in again["derived"]
    history = await ok(session, "history.list")
    assert history["entries"][-1]["label"] == "Set the spacing of a track"
    await ok(session, "history.undo")
    assert (await ok(session, "design.get", {"design_id": track}))["vpis"] == old["vpis"]
