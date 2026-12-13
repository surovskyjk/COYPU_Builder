"""T-187 criteria 2 and 3: junctions regenerate inside the design commands that change their tracks.

On Kralupy's long straight (PI 3's curve ends at about 1087.6, PI 4's starts at about 3471.3):

- moving PI 3 upstream of a turnout along the straight's own line keeps the junction `ok`, with its station
  moved by the edit's Δ and its leg starting on the new main track; one history entry holds both;
- lengthening PI 4's entry transition into a turnout's extent flags it `junction.main_not_uniform`, keeps its
  legs, and one undo restores it byte for byte;
- a crossover follows an edit of its second track, and a design continuing from a leg end is carried with it,
  after `junction.set` and after a design edit;
- a junction made to depend on its own legs is refused with `junction.cycle`."""

from __future__ import annotations

import math
from dataclasses import replace
from pathlib import Path

import numpy as np

from coypu_document import junction_rows
from coypu_server import junction_core, junction_follow
from coypu_server.session import Session
from fixtures.synthetic.junctions import kralupy_tracks, place, point_on, save_dump, station_end
from fixtures.synthetic.placement import call, kralupy, ok, refused

TURNOUT = "heavy_rail_turnout_r500_1in12"
CROSSOVER = "heavy_rail_crossover_r300_1in9"
EDITED_PI = 2
UPSTREAM_PI = 3  # its curve ends where the long straight starts
DOWNSTREAM_PI = 4  # its curve starts where the long straight ends
MOVE_M = 5.0
FAR_STATION = 15000.0  # on the straight from about 14787 to 16011, past the span of an edit of PI 2
LEG_START_TOL_M = 1e-9


def _project(session: Session):
    project = session.project
    assert project is not None
    return project


def _pis(session: Session, design: str):
    entry = _project(session).design_entry(design)
    assert entry is not None
    return entry.design.pis


def _move_upstream(session: Session, design: str, metres: float) -> dict:
    """The design.edit that moves PI 2 back along its line to PI 3 by `metres`, the chainage not kept: the
    track past the span it changes (to about 4290, the reach of the next VPI) stays where it is, its stations
    moved by the edit's Δ."""
    pis = _pis(session, design)
    a, b = pis[EDITED_PI], pis[UPSTREAM_PI]
    length = math.hypot(b.e - a.e, b.n - a.n)
    e = a.e - metres * (b.e - a.e) / length
    n = a.n - metres * (b.n - a.n) / length
    edit = {"kind": "move_pi", "index": EDITED_PI, "e": e, "n": n}
    return {"design_id": design, "edit": edit, "keep_chainage": False}


def _record(session: Session, junction_id: str) -> junction_rows.JunctionRecord:
    return junction_core.row_of(_project(session), junction_id)[1]


async def _history(session: Session) -> int:
    return (await ok(session, "history.list"))["cursor"]


def _siding(session: Session, leg_id: str) -> dict:
    """design.create params of a straight continuing from the leg's end for 200 m."""
    end = station_end(session, leg_id)
    e, n, h = point_on(session, leg_id, end)
    e2, n2, _ = point_on(session, leg_id, end - 10.0)
    scale = 200.0 / math.hypot(e - e2, n - n2)
    return {
        "name": "Siding",
        "pis": [{"e": e, "n": n}, {"e": e + (e - e2) * scale, "n": n + (n - n2) * scale}],
        "vpis": [{"station": 0.0, "height": h}, {"station": 200.0, "height": h}],
        "continues": {"leg": leg_id, "end": "end"},
    }


def _anchor_gap(session: Session, design: str) -> float:
    project = _project(session)
    entry = project.design_entry(design)
    assert entry is not None and entry.continues is not None
    return junction_follow.anchor_distance(project, entry.design, entry.continues)


# --- criterion 2 ------------------------------------------------------------------------------------------


async def test_a_turnout_follows_a_pi_moved_upstream_in_the_same_history_entry(tmp_path):
    path = tmp_path / "k.coypub"
    session, design = await kralupy(path)
    placed = await place(session, TURNOUT, design, FAR_STATION, hand="left")
    leg_id = placed["legs"]["diverging"]
    toe_before = np.array(point_on(session, design, FAR_STATION))
    cursor = await _history(session)
    edited = await ok(session, "design.edit", _move_upstream(session, design, MOVE_M))
    delta = edited["span"]["delta"]
    assert abs(delta) > 1e-3
    assert edited["span"]["before_end"] < FAR_STATION  # the turnout lies past the span: it moves by Δ
    assert await _history(session) == cursor + 1

    record = _record(session, placed["junction_id"])
    assert record.status == "ok"
    assert abs(record.placement.station - (FAR_STATION + delta)) <= 1e-9
    assert record.leg_map() == {"diverging": leg_id}
    assert abs(record.extent[0][1] - record.placement.station) <= 1e-9
    leg_start = np.array(point_on(session, leg_id, 0.0))
    toe = np.array(point_on(session, design, record.placement.station))
    assert float(np.max(np.abs(leg_start - toe))) <= LEG_START_TOL_M
    assert float(np.max(np.abs(toe - toe_before))) <= 1e-6  # the same place on the ground
    # the turnout did not move on the ground, so its leg is not rewritten and has no span in the reply
    assert {span["alignment_id"] for span in edited["spans"]} == {design}

    await ok(session, "history.undo")
    record = _record(session, placed["junction_id"])
    assert record.placement.station == FAR_STATION and record.status == "ok"


async def test_a_transition_into_the_extent_flags_the_junction_and_one_undo_restores_it(tmp_path):
    path = tmp_path / "k.coypub"
    session, design = await kralupy(path)
    placed = await place(session, TURNOUT, design, 3400.0, hand="left")
    leg_id = placed["legs"]["diverging"]
    leg_before = _project(session).design_entry(leg_id).design
    before = await save_dump(session, path)
    cursor = await _history(session)
    entry = _pis(session, design)[DOWNSTREAM_PI].entry
    edit = {"kind": "set_transition", "index": DOWNSTREAM_PI, "entry": {"kind": entry.kind, "length": 150.0}}
    await ok(session, "design.edit", {"design_id": design, "edit": edit})
    assert await _history(session) == cursor + 1

    got = (await ok(session, "junction.get", {"id": placed["junction_id"]}))["junction"]
    assert got["status"] == "flagged"
    assert got["reason"]["key"] == "junction.main_not_uniform"
    assert got["legs"] == {"diverging": leg_id}
    assert _project(session).design_entry(leg_id).design == leg_before  # the last good legs are kept
    error = await refused(session, "junction.mesh", {"id": placed["junction_id"]})
    assert error.key == "junction.main_not_uniform"
    warnings = (await ok(session, "topology.validate", {"mode": "heavy_rail"}))["warning_refs"]
    assert [w["key"] for w in warnings] == ["topology.junction_flagged"]

    await ok(session, "history.undo")
    assert await save_dump(session, path) == before
    got = (await ok(session, "junction.get", {"id": placed["junction_id"]}))["junction"]
    assert got["status"] == "ok" and got["reason"] is None


async def test_a_crossover_follows_an_edit_of_its_second_track(tmp_path):
    path = tmp_path / "k.coypub"
    session, design, parallel = await kralupy_tracks(path)
    await ok(session, "design.detach", {"design_id": parallel})
    placed = await place(session, CROSSOVER, design, FAR_STATION, hand="left", second=parallel)
    stored = _record(session, placed["junction_id"])
    on_second = next(item for item in stored.extent if item[0] == parallel)

    edited = await ok(session, "design.edit", _move_upstream(session, parallel, MOVE_M))
    delta = edited["span"]["delta"]
    assert abs(delta) > 1e-3 and edited["span"]["before_end"] < on_second[1]
    record = _record(session, placed["junction_id"])
    assert record.status == "ok"
    assert record.placement.station == FAR_STATION  # its main track did not change
    moved = next(item for item in record.extent if item[0] == parallel)
    assert abs(moved[1] - on_second[1] - delta) < 1e-6 and abs(moved[2] - on_second[2] - delta) < 1e-6
    project = _project(session)
    fresh = junction_core.solve_placement(
        project,
        junction_core.family_by_hash(project, record.family_hash),
        None if record.turnout_hash is None else junction_core.family_by_hash(project, record.turnout_hash),
        record.placement,
        junction_id=placed["junction_id"],
    )
    assert record.extent == tuple((track, float(lo), float(hi)) for track, lo, hi in fresh.solution.extent)


# --- criterion 3: continuations ---------------------------------------------------------------------------


async def test_a_continuation_is_carried_after_junction_set_and_after_a_design_edit(tmp_path):
    path = tmp_path / "k.coypub"
    session, design = await kralupy(path)
    placed = await place(session, TURNOUT, design, 3000.0, hand="left")
    leg_id = placed["legs"]["diverging"]
    siding = (await ok(session, "design.create", _siding(session, leg_id)))["design_id"]
    start = np.array(point_on(session, siding, 0.0))

    await ok(session, "junction.set", {"id": placed["junction_id"], "station": 3010.0})
    assert _anchor_gap(session, siding) <= 1e-6
    moved = np.array(point_on(session, siding, 0.0))
    assert float(np.hypot(*(moved - start)[:2])) > 9.0
    assert (await ok(session, "design.get", {"design_id": siding}))["continues"]["flag"] is None

    # a sideways move of PI 3 turns the straight, so the turnout, its leg and the siding all move
    pis = _pis(session, design)
    a, b = pis[UPSTREAM_PI], pis[DOWNSTREAM_PI]
    length = math.hypot(b.e - a.e, b.n - a.n)
    e = a.e - 0.5 * (b.n - a.n) / length
    n = a.n + 0.5 * (b.e - a.e) / length
    cursor = await _history(session)
    edit = {"kind": "move_pi", "index": UPSTREAM_PI, "e": e, "n": n}
    edited = await ok(session, "design.edit", {"design_id": design, "edit": edit})
    assert await _history(session) == cursor + 1
    assert _record(session, placed["junction_id"]).status == "ok"
    assert {span["alignment_id"] for span in edited["spans"]} == {design, leg_id, siding}
    assert _anchor_gap(session, siding) <= 1e-6
    again = np.array(point_on(session, siding, 0.0))
    assert float(np.hypot(*(again - moved)[:2])) > 1e-3
    leg_end = np.array(point_on(session, leg_id, station_end(session, leg_id)))
    assert float(np.max(np.abs(again - leg_end))) <= 1e-6


async def test_a_continuation_that_cannot_follow_is_flagged(tmp_path, monkeypatch):
    session, design = await kralupy(tmp_path / "k.coypub")
    placed = await place(session, TURNOUT, design, 3000.0, hand="left")
    leg_id = placed["legs"]["diverging"]
    siding = (await ok(session, "design.create", _siding(session, leg_id)))["design_id"]

    def stuck(design, before, after, end):
        return design  # never moved: it no longer starts at the leg end

    monkeypatch.setattr(junction_follow, "_carried", stuck)
    await ok(session, "junction.set", {"id": placed["junction_id"], "station": 3010.0})
    continues = (await ok(session, "design.get", {"design_id": siding}))["continues"]
    assert continues["leg"] == leg_id
    assert continues["flag"] == junction_follow.NOT_ANCHORED


# --- the order of regeneration ----------------------------------------------------------------------------


async def test_a_junction_that_depends_on_its_own_legs_is_refused_as_a_cycle(tmp_path):
    path = tmp_path / "k.coypub"
    session, design = await kralupy(path)
    placed = await place(session, TURNOUT, design, 3000.0, hand="left")
    leg_id = placed["legs"]["diverging"]
    siding = (await ok(session, "design.create", _siding(session, leg_id)))["design_id"]
    project = _project(session)
    row, record = junction_core.row_of(project, placed["junction_id"])
    crafted = replace(record, placement=replace(record.placement, main=siding, station=50.0))

    caught = None
    try:
        junction_follow.check_acyclic(project, row.id, row, crafted)
    except Exception as exc:  # noqa: BLE001 - the refusal is checked below
        caught = exc
    assert caught is not None and getattr(caught, "key", None) == "junction.cycle"
    assert caught.message_args == {"junction": row.id}

    # the same cycle written into the document is refused by the next edit that reaches it
    junction_follow.put_junction(project, row, crafted)
    before = await save_dump(session, path)
    pis = _pis(session, siding)
    edit = {"kind": "move_pi", "index": 1, "e": pis[1].e + 1.0, "n": pis[1].n}
    error = await refused(session, "design.edit", {"design_id": siding, "edit": edit})
    assert error.key == "junction.cycle"
    assert await save_dump(session, path) == before


async def test_one_undo_of_a_placement_restores_the_file_and_the_ghost_answers_again(tmp_path: Path):
    path = tmp_path / "k.coypub"
    session, design = await kralupy(path)
    before = await save_dump(session, path)
    await place(session, TURNOUT, design, 3000.0, hand="left")
    await ok(session, "history.undo")
    assert await save_dump(session, path) == before
    reply, _blobs = await call(
        session,
        "junction.preview",
        {"family": TURNOUT, "placement": {"main": design, "station": 3000.0}, "seq": 1},
    )
    assert reply["feasible"]
