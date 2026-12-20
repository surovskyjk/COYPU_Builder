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
from types import SimpleNamespace

import numpy as np
import pytest

from coypu_design.checks import run as run_checks
from coypu_design.placement import follow
from coypu_document import junction_rows
from coypu_server import check_view, commands, junction_core, junction_follow
from coypu_server.session import Session
from fixtures.synthetic.junctions import (
    STRAIGHT_STATION,
    kralupy_tracks,
    place,
    point_on,
    save_dump,
    station_end,
)
from fixtures.synthetic.placement import call, kralupy, ok, refused
from test_checks_live import _spacing_pack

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


# --- integration 8: the junction commands run the design commands' follow ---------------------------------


WALL = "retaining_wall_l"
SHORT_TURNOUT = "heavy_rail_turnout_r300_1in9"


def _raw_replies(monkeypatch, *methods: str) -> list[dict]:
    """The replies of `methods` as their executors return them, before `commands.run` takes its keys out."""
    replies: list[dict] = []
    run = commands.run

    def recording(session, project, cmd, req, raw, snapshot):
        if cmd.name in methods:
            execute = cmd.execute

            def recorded(session_, project_, req_):
                result, keys = execute(session_, project_, req_)
                replies.append(dict(result))
                return result, keys

            cmd = replace(cmd, execute=recorded)
        return run(session, project, cmd, req, raw, snapshot)

    monkeypatch.setattr(commands, "run", recording)
    return replies


async def _structure_on(session: Session, design_id: str) -> tuple[float, float, tuple]:
    (found,) = [
        s for s in (await ok(session, "structure.list"))["structures"] if s["alignment_id"] == design_id
    ]
    return found["s_from"], found["s_to"], tuple(found["flags"])


async def test_a_wall_on_a_carried_siding_follows_its_span_and_the_reply_carries_both_span_keys(
    tmp_path, monkeypatch
):
    """`junction.set` moves the turnout, so the siding continuing from its leg is carried: the wall on the
    siding follows the siding's span as after a design edit (here the siding moves whole, so its stations
    stay), and the reply carries the spans and the corridor ranges as `design.edit`'s does, with `spans` and
    the live checks on the wire."""
    session, design = await kralupy(tmp_path / "k.coypub")
    placed = await place(session, SHORT_TURNOUT, design, 3000.0, hand="left")
    leg_id = placed["legs"]["diverging"]
    siding = (await ok(session, "design.create", _siding(session, leg_id)))["design_id"]
    await ok(
        session, "structure.place", {"alignment_id": siding, "s_from": 150.0, "s_to": 190.0, "family": WALL}
    )
    raw = _raw_replies(monkeypatch, "junction.set")
    reply = await ok(session, "junction.set", {"id": placed["junction_id"], "station": 3040.0})
    (executed,) = raw
    assert commands.SPANS_KEY in executed and commands.CORRIDOR_SPANS_KEY in executed
    (span,) = [change for change in executed[commands.SPANS_KEY] if change.alignment_id == siding]
    assert [wire["alignment_id"] for wire in reply["spans"]] == [
        change.alignment_id for change in executed[commands.SPANS_KEY]
    ]
    assert "checks" in reply
    moved = follow.Span(siding, span.before, span.delta)
    s_from, s_to, flags = await _structure_on(session, siding)
    assert abs(s_from - follow.remap(150.0, moved)) <= 1e-9 and abs(s_to - follow.remap(190.0, moved)) <= 1e-9
    assert flags == ()


async def test_a_family_change_that_shortens_a_leg_carries_the_wall_on_it_through_the_legs_span(
    tmp_path, monkeypatch
):
    """The phase 1 edge case: `junction.set` to a shorter family regenerates the leg 17.8 m shorter. A wall
    near the old leg's end no longer stays past the new end: it follows the leg's span, the whole leg remapped
    over its new length (`junction_follow._span`), as a structure follows a design edit, so it lands inside
    the leg unflagged, and its new range reaches the next corridor build. Undo restores the file."""
    path = tmp_path / "k.coypub"
    session, design = await kralupy(path)
    placed = await place(session, TURNOUT, design, STRAIGHT_STATION)
    leg_id = placed["legs"]["diverging"]
    end = station_end(session, leg_id)
    await ok(
        session,
        "structure.place",
        {"alignment_id": leg_id, "s_from": end - 12.0, "s_to": end - 2.0, "family": WALL},
    )
    before = await save_dump(session, path)
    raw = _raw_replies(monkeypatch, "junction.set")
    reply = await ok(session, "junction.set", {"id": placed["junction_id"], "family": SHORT_TURNOUT})
    assert reply["legs"]["diverging"] == leg_id
    new_end = station_end(session, leg_id)
    assert new_end < end - 2.0 - 10.0  # the old range lies past the new end
    (executed,) = raw
    (span,) = [change for change in executed[commands.SPANS_KEY] if change.alignment_id == leg_id]
    moved = follow.Span(leg_id, span.before, span.delta)
    s_from, s_to, flags = await _structure_on(session, leg_id)
    assert abs(s_from - follow.remap(end - 12.0, moved)) <= 1e-9
    assert abs(s_to - follow.remap(end - 2.0, moved)) <= 1e-9
    assert 0.0 < s_from < s_to <= new_end and flags == ()
    corridor = [(change.alignment_id, change.after) for change in executed[commands.CORRIDOR_SPANS_KEY]]
    assert corridor == [(leg_id, (s_from, s_to))]
    await ok(session, "history.undo")
    assert await save_dump(session, path) == before


async def test_a_group_of_a_junction_change_and_a_design_edit_appends_their_spans_and_ranges_at_its_end(
    tmp_path, monkeypatch
):
    """Integration 8 with T-200: inside a `group` block a junction command and a design command commit as one
    entry when the block ends, and then their spans go into `document.changed` and, with the ranges of the
    structures they moved, into the corridor builds of their designs, as one commit of either would."""
    session, design = await kralupy(tmp_path / "k.coypub")
    placed = await place(session, TURNOUT, design, STRAIGHT_STATION)
    leg_id = placed["legs"]["diverging"]
    end = station_end(session, leg_id)
    await ok(
        session,
        "structure.place",
        {"alignment_id": leg_id, "s_from": end - 12.0, "s_to": end - 2.0, "family": WALL},
    )
    project = _project(session)
    builds = {design_id: SimpleNamespace(spans=[]) for design_id in (design, leg_id)}
    project.corridors.update(builds)
    cursor = await _history(session)
    raw = _raw_replies(monkeypatch, "junction.set", "design.edit")
    async with commands.group("a junction and an edit"):
        await ok(session, "junction.set", {"id": placed["junction_id"], "family": SHORT_TURNOUT})
        await ok(session, "design.edit", _move_upstream(session, design, MOVE_M))
        assert all(build.spans == [] for build in builds.values())  # nothing is committed inside the block
    assert await _history(session) == cursor + 1
    spans = [span for reply in raw for span in reply[commands.SPANS_KEY]]
    ranges = [span for reply in raw for span in reply.get(commands.CORRIDOR_SPANS_KEY, ())]
    assert [span.alignment_id for span in ranges] == [leg_id]  # the wall the family change moved
    assert {span.alignment_id for span in spans} >= {design, leg_id}
    assert session.pending_change is not None and list(session.pending_change.spans) == spans
    for design_id, build in builds.items():
        assert build.spans == [span for span in (*spans, *ranges) if span.alignment_id == design_id]


async def test_a_family_change_live_check_with_the_memo_gives_the_spacing_issues_of_a_run_without_it(
    tmp_path, monkeypatch
):
    """Integration 8 with T-196: the junction commands run the live checks, and the spacing check keeps each
    pair's samples in the project's memo. A family change regenerates the leg 17.8 m shorter; the live check
    of `junction.set`, run with the memo `junction.place` filled, gives the spacing issues, ids and values of
    a run without the memo on the same span: the leg against the parallel track. The main track, which the
    turnout joins, is not compared with its leg (ADR 0021 §2, amended 2026-12-20, T-252)."""
    session, design, _parallel = await kralupy_tracks(tmp_path / "k.coypub")
    imported = await ok(session, "rules.import", {"text": _spacing_pack()})
    await ok(session, "rules.set_active", {"mode": "heavy_rail", "hash": imported["hash"]})
    placed = await place(session, TURNOUT, design, STRAIGHT_STATION)
    leg_id = placed["legs"]["diverging"]
    project = _project(session)
    assert any(leg_id in pair for pair in project.check_memo)  # the place's live check filled it
    runs: list[tuple] = []
    live = check_view.live

    def recording(project_, spans, keys):
        spans, keys = tuple(spans), tuple(keys)
        reply = live(project_, spans, keys)
        view = check_view.session_view(project_)
        span = check_view.live_span(project_, spans, keys)
        runs.append((reply, run_checks(view, check_view.active_packs(project_), span, memo=None)))
        return reply

    monkeypatch.setattr(check_view, "live", recording)
    await ok(session, "junction.set", {"id": placed["junction_id"], "family": SHORT_TURNOUT})
    ((reply, full),) = runs
    got = [issue for issue in reply["issues_in_span"] if issue["check"] == "track_spacing.min"]
    want = [issue for issue in full.issues if issue.check == "track_spacing.min"]
    assert sum(leg_id in issue["objects"] for issue in got) == 1  # beside the parallel track
    assert not [issue for issue in got if sorted(issue["objects"]) == sorted([leg_id, design])]
    assert [issue["id"] for issue in got] == [issue.id for issue in want]
    for a, b in zip(got, want, strict=True):
        assert (a["s_from"], a["s_to"], a["value"]) == pytest.approx((b.s_from, b.s_to, b.value), abs=1e-6)
