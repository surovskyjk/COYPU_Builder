"""Integration 7: the hooks a design change runs, in one order for `design.edit`, `design.set_spacing_rule`
and `design.import_csv` (`design_commands.store_and_follow` and `follow_changes`):

- the tracks derived from the design are rebuilt (T-178);
- the design and its derived tracks are stored with their section regions moved (T-179);
- the junctions on the changed designs are solved again, with their legs and the designs continuing from them
  (T-187);
- the placed objects and generators follow every span, the legs' and the continuations' included (T-191);
- one revision is committed, with the live checks (T-189).

On Kralupy's long straight (PI 3's curve ends at about 1087.6, PI 4's starts at about 3471.3), a sideways move
of PI 3 turns the straight, so a turnout on it, its leg and a design continuing from the leg all move."""

from __future__ import annotations

import math

import numpy as np

from coypu_document import junction_rows
from coypu_server import junction_core, placement_scene
from coypu_server.session import Session
from fixtures.synthetic.junctions import place, point_on, station_end
from fixtures.synthetic.placement import kralupy, ok

TURNOUT = "heavy_rail_turnout_r500_1in12"
TURNOUT_STATION = 3000.0
UPSTREAM_PI = 3
DOWNSTREAM_PI = 4
SIDEWAYS_M = 5.0
LEG_START_TOL_M = 1e-6


def _project(session: Session):
    project = session.project
    assert project is not None
    return project


def _record(session: Session, junction_id: str) -> junction_rows.JunctionRecord:
    return junction_core.row_of(_project(session), junction_id)[1]


def _turned_pi(session: Session, design: str) -> tuple[float, float]:
    """PI 3 moved sideways off the straight to PI 4, so the straight turns about PI 4."""
    entry = _project(session).design_entry(design)
    assert entry is not None
    a, b = entry.design.pis[UPSTREAM_PI], entry.design.pis[DOWNSTREAM_PI]
    length = math.hypot(b.e - a.e, b.n - a.n)
    return a.e - SIDEWAYS_M * (b.n - a.n) / length, a.n + SIDEWAYS_M * (b.e - a.e) / length


def _leg_starts_on_its_main_track(session: Session, design: str, junction_id: str, leg_id: str) -> float:
    record = _record(session, junction_id)
    toe = np.array(point_on(session, design, record.placement.station))
    return float(np.max(np.abs(np.array(point_on(session, leg_id, 0.0)) - toe)))


async def test_a_csv_import_onto_a_main_track_solves_its_junction_again_in_the_same_command(tmp_path):
    path = tmp_path / "k.coypub"
    session, design = await kralupy(path)
    placed = await place(session, TURNOUT, design, TURNOUT_STATION, hand="left")
    leg_id = placed["legs"]["diverging"]
    leg_before = _project(session).design_entry(leg_id).design
    pis_path = tmp_path / "pis.csv"
    await ok(session, "design.export_csv", {"design_id": design, "pis_path": str(pis_path)})
    lines = pis_path.read_bytes().decode("utf-8").split("\n")
    header = next(i for i, line in enumerate(lines) if line and not line.startswith("#"))
    columns = lines[header].split(",")
    rows = [i for i, line in enumerate(lines) if i > header and line and not line.startswith("#")]
    cells = lines[rows[UPSTREAM_PI]].split(",")
    e, n = _turned_pi(session, design)
    cells[columns.index("e")], cells[columns.index("n")] = repr(e), repr(n)
    lines[rows[UPSTREAM_PI]] = ",".join(cells)
    pis_path.write_bytes("\n".join(lines).encode("utf-8"))
    cursor = (await ok(session, "history.list"))["cursor"]

    await ok(session, "design.import_csv", {"design_id": design, "pis_path": str(pis_path)})

    assert (await ok(session, "history.list"))["cursor"] == cursor + 1  # one command
    assert _record(session, placed["junction_id"]).status == "ok"
    assert _project(session).design_entry(leg_id).design != leg_before  # the leg was solved again
    assert _leg_starts_on_its_main_track(session, design, placed["junction_id"], leg_id) <= LEG_START_TOL_M
    await ok(session, "history.undo")
    assert _project(session).design_entry(leg_id).design == leg_before


async def test_an_array_to_the_end_of_a_continuation_follows_it_when_its_main_track_is_edited(tmp_path):
    path = tmp_path / "k.coypub"
    session, design = await kralupy(path)
    placed = await place(session, TURNOUT, design, TURNOUT_STATION, hand="left")
    leg_id = placed["legs"]["diverging"]
    end = station_end(session, leg_id)
    e0, n0, h = point_on(session, leg_id, end)
    e1, n1, _ = point_on(session, leg_id, end - 10.0)
    ue, un = (e0 - e1) / 10.0, (n0 - n1) / 10.0
    turn = math.radians(10.0)
    ve, vn = ue * math.cos(turn) - un * math.sin(turn), ue * math.sin(turn) + un * math.cos(turn)
    siding = {
        "name": "Siding",
        "pis": [
            {"e": e0, "n": n0},
            {"e": e0 + 100.0 * ue, "n": n0 + 100.0 * un, "radius": 300.0},
            {"e": e0 + 100.0 * ue + 200.0 * ve, "n": n0 + 100.0 * un + 200.0 * vn},
        ],
        "vpis": [{"station": 0.0, "height": h}, {"station": 290.0, "height": h}],
        "continues": {"leg": leg_id, "end": "end"},
    }
    siding_id = (await ok(session, "design.create", siding))["design_id"]
    alignment = placement_scene.alignment_of(_project(session), siding_id)
    assert alignment is not None
    spec = {
        "kind": "array",
        "alignment": siding_id,
        "s_from": alignment.station_start + 5.0,
        "s_to": alignment.station_end,
        "spacing": 20.0,
        "offset_y": 3.0,
    }
    params = {"kind": "array", "ref": "catenary_mast_assembly", "spec": spec}
    created = await ok(session, "generator.create", params)
    old_end = alignment.station_end

    e, n = _turned_pi(session, design)
    edit = {"kind": "move_pi", "index": UPSTREAM_PI, "e": e, "n": n}
    edited = await ok(session, "design.edit", {"design_id": design, "edit": edit})

    assert {span["alignment_id"] for span in edited["spans"]} == {design, leg_id, siding_id}
    after = placement_scene.alignment_of(_project(session), siding_id)
    assert after is not None and abs(after.station_end - old_end) > 1e-3  # the carried siding changed length
    listed = (await ok(session, "object.list", {"generator": created["generator_id"]}))["generators"]
    (generator,) = (g for g in listed if g["id"] == created["generator_id"])
    assert abs(generator["spec"]["s_to"] - after.station_end) <= 1e-6
    assert list(generator["flags"]) == []  # not flagged off its track
