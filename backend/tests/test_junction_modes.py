"""T-206 part B: a junction takes only designs of its family's mode. `junction.place` refuses a design of
another mode before it solves anything, with the keyed `junction.mode_mismatch`, and a saved project that
already holds such a junction still opens, with the junction flagged by the same key."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from coypu_server.session import Session
from fixtures.synthetic.junctions import crossing_design, place, save_dump
from fixtures.synthetic.placement import kralupy, ok, refused

TRAM_FAMILY = "tram_street_crossing"
TRAM = "light_rail_tram"
BUS = "trolleybus"
HEAVY = "heavy_rail"  # no street mode: a tram diamond refuses it as its second track (T-265)
CROSSING_STATION = 1000.0


async def _tram_main(session: Session) -> str:
    created = await ok(
        session,
        "design.create",
        {
            "name": "Tram main",
            "mode": TRAM,
            "pis": [{"e": 0.0, "n": 0.0}, {"e": 2000.0, "n": 0.0}],
            "vpis": [{"station": 0.0, "height": 200.0}, {"station": 2000.0, "height": 200.0}],
        },
    )
    return created["design_id"]


async def test_a_heavy_rail_design_as_the_second_track_of_a_tram_diamond_is_refused_with_its_key(tmp_path):
    path = tmp_path / "modes.coypub"
    session, _heavy = await kralupy(path)
    main = await _tram_main(session)
    street = await crossing_design(session, main, CROSSING_STATION, 60.0, mode=HEAVY)
    before = await save_dump(session, path)
    error = await refused(
        session,
        "junction.place",
        {"family": TRAM_FAMILY, "placement": {"main": main, "station": CROSSING_STATION, "second": street}},
    )
    assert error.key == "junction.mode_mismatch", error
    assert error.message_args == {
        "design": street,
        "design_mode": HEAVY,
        "family": TRAM_FAMILY,
        "family_mode": TRAM,
    }
    assert await save_dump(session, path) == before


async def test_a_heavy_rail_main_of_a_tram_family_is_refused_before_its_second_track_is_read(tmp_path):
    path = tmp_path / "modes.coypub"
    session, heavy = await kralupy(path)
    street = await crossing_design(session, heavy, 2000.0, 60.0, mode=BUS)
    error = await refused(
        session,
        "junction.place",
        {"family": TRAM_FAMILY, "placement": {"main": heavy, "station": 2000.0, "second": street}},
    )
    assert error.key == "junction.mode_mismatch"
    assert error.message_args["design"] == heavy


async def test_a_tram_diamond_of_two_tram_designs_is_placed(tmp_path):
    path = tmp_path / "modes.coypub"
    session, _heavy = await kralupy(path)
    main = await _tram_main(session)
    street = await crossing_design(session, main, CROSSING_STATION, 60.0, mode=TRAM)
    placed = await place(session, TRAM_FAMILY, main, CROSSING_STATION, second=street)
    assert placed["status"] == "ok"


async def test_a_saved_project_holding_a_mixed_mode_junction_opens_with_it_flagged(tmp_path):
    path = tmp_path / "mixed.coypub"
    session, _heavy = await kralupy(path)
    main = await _tram_main(session)
    street = await crossing_design(session, main, CROSSING_STATION, 60.0, mode=TRAM)
    placed = await place(session, TRAM_FAMILY, main, CROSSING_STATION, second=street)
    await ok(session, "project.save", {"path": str(path)})
    _set_mode(path, street, HEAVY)

    reopened = Session(session_id="reopen", expected_token=None, hello_received=True)
    await ok(reopened, "project.open", {"path": str(path)})
    listed = await ok(reopened, "junction.list")
    (junction,) = [item for item in listed["junctions"] if item["id"] == placed["junction_id"]]
    assert junction["status"] == "flagged"
    assert junction["reason"]["key"] == "junction.mode_mismatch"
    assert junction["reason"]["args"]["design"] == street
    assert junction["reason"]["args"]["design_mode"] == HEAVY


def _set_mode(path: Path, design_id: str, mode: str) -> None:
    """Rewrite the mode of one stored design, so the file holds a junction across two modes (what a project
    saved before the refusal existed holds)."""
    conn = sqlite3.connect(str(path))
    try:
        (data,) = conn.execute("SELECT data FROM entity WHERE id = ?", (design_id,)).fetchone()
        stored = json.loads(data)
        stored["design"]["mode"] = mode
        conn.execute("UPDATE entity SET data = ? WHERE id = ?", (json.dumps(stored), design_id))
        conn.commit()
    finally:
        conn.close()


async def test_an_edit_that_solves_a_mixed_mode_junction_again_flags_it_and_the_edit_still_applies(tmp_path):
    path = tmp_path / "resolve.coypub"
    session, _heavy = await kralupy(path)
    main = await _tram_main(session)
    street = await crossing_design(session, main, CROSSING_STATION, 60.0, mode=TRAM)
    placed = await place(session, TRAM_FAMILY, main, CROSSING_STATION, second=street)
    await ok(session, "project.save", {"path": str(path)})
    _set_mode(path, street, HEAVY)

    reopened = Session(session_id="resolve", expected_token=None, hello_received=True)
    await ok(reopened, "project.open", {"path": str(path)})
    edit = {"kind": "move_pi", "index": 1, "e": 2000.0, "n": 5.0}
    moved = await ok(reopened, "design.edit", {"design_id": main, "edit": edit})
    assert moved["spans"], "the edit applies although its junction cannot be solved"
    listed = await ok(reopened, "junction.list")
    (junction,) = [item for item in listed["junctions"] if item["id"] == placed["junction_id"]]
    assert junction["status"] == "flagged"
    assert junction["reason"]["key"] == "junction.mode_mismatch"
