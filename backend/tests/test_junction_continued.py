"""T-206 part C: a junction's second track may be a design that continues from a generated leg. The solver
measures the junction's extent along the leg and the continuation as one path, so a diamond that starts on the
leg and ends on the continuation is placed, and its exclusion covers both designs. The same placement on a
design that does not continue from a leg is refused, because the continuation alone changes element inside the
crossing."""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from coypu_kernel.lrs import to_xyz
from coypu_server import junction_core
from coypu_server.session import Session
from fixtures.synthetic.junctions import place, save_dump
from fixtures.synthetic.placement import kralupy, ok, refused

TRAM = "light_rail_tram"
TURNOUT = "tram_turnout_r50_1in5"
CROSSING = "tram_branch_crossing"
TRACK_LENGTH_M = 2000.0
TURNOUT_STATION = 500.0
SPACING_M = 3.0
PROBE_M = 5.5  # the far track's station beside the branch's start, where the diamond is tried
BRANCH_PI1_M = 4.0
BRANCH_RADIUS_M = 25.0
BRANCH_HEADING_DEG = 20.0
BRANCH_LENGTH_M = 80.0
BRANCH_VPI_M = 60.0


async def _tram_tracks(session: Session) -> tuple[str, str]:
    """A tram main on a straight east-west, and its parallel track on the left (north)."""
    main = await ok(
        session,
        "design.create",
        {
            "name": "Tram main",
            "mode": TRAM,
            "pis": [{"e": 0.0, "n": 0.0}, {"e": TRACK_LENGTH_M, "n": 0.0}],
            "vpis": [{"station": 0.0, "height": 200.0}, {"station": TRACK_LENGTH_M, "height": 200.0}],
        },
    )
    parallel = await ok(
        session,
        "design.add_parallel",
        {"reference_id": main["design_id"], "side": 1, "rule": {"d": SPACING_M}, "name": "Tram far"},
    )
    return main["design_id"], parallel["design_id"]


async def _branch(session: Session, leg_id: str, *, continues: bool) -> str:
    """A branch with a curve after its first straight, from the leg's end. `continues` links it to the leg."""
    leg = await ok(session, "design.get", {"design_id": leg_id})
    leg_end, leg_before = leg["pis"][-1], leg["pis"][-2]
    heading = math.atan2(leg_end["n"] - leg_before["n"], leg_end["e"] - leg_before["e"])
    first = {
        "e": leg_end["e"] + BRANCH_PI1_M * math.cos(heading),
        "n": leg_end["n"] + BRANCH_PI1_M * math.sin(heading),
        "radius": BRANCH_RADIUS_M,
    }
    turned = math.radians(BRANCH_HEADING_DEG)
    second = {
        "e": first["e"] + BRANCH_LENGTH_M * math.cos(turned),
        "n": first["n"] + BRANCH_LENGTH_M * math.sin(turned),
    }
    params: dict[str, Any] = {
        "name": "Tram branch" if continues else "Tram branch alone",
        "mode": TRAM,
        "pis": [{"e": leg_end["e"], "n": leg_end["n"]}, first, second],
        "vpis": [{"station": 0.0, "height": 200.0}, {"station": BRANCH_VPI_M, "height": 200.0}],
    }
    if continues:
        params["continues"] = {"leg": leg_id, "end": "end"}
    created = await ok(session, "design.create", params)
    return created["design_id"]


def _station_nearest(session: Session, design: str, east: float, north: float) -> tuple[float, float]:
    """The station of the design's point nearest to (east, north), and its distance from it."""
    project = session.project
    assert project is not None
    entry = project.design_entry(design)
    assert entry is not None
    alignment = junction_core.evaluation(project, entry).alignment
    stations = np.linspace(alignment.station_start, alignment.station_end, 200001)
    xyz = to_xyz(alignment, stations, 0.0)
    distance = np.hypot(xyz[:, 0] - east, xyz[:, 1] - north)
    index = int(np.argmin(distance))
    return float(stations[index]), float(distance[index])


async def _turnout_leg_and_branch(session: Session) -> tuple[str, str, str, dict[str, float]]:
    """A tram turnout on the main track, its diverging leg, and the branch that continues from the leg's end.
    The result is the far track, the leg, the branch, and the probe point on the far track."""
    main, far = await _tram_tracks(session)
    placed = await place(session, TURNOUT, main, TURNOUT_STATION, hand="left")
    leg_id = placed["legs"]["diverging"]
    leg = await ok(session, "design.get", {"design_id": leg_id})
    leg_end = leg["pis"][-1]
    probe = {"e": leg_end["e"] + PROBE_M, "n": SPACING_M}
    return far, leg_id, await _branch(session, leg_id, continues=True), probe


async def test_a_diamond_from_a_continuing_branch_is_placed_and_its_exclusion_covers_both_designs(tmp_path):
    session, _heavy = await kralupy(tmp_path / "continued.coypub")
    far, leg_id, branch, probe = await _turnout_leg_and_branch(session)
    station, distance = _station_nearest(session, far, probe["e"], probe["n"])
    assert distance < 0.5, distance
    placed = await place(session, CROSSING, far, station, second=branch)
    assert placed["status"] == "ok", placed.get("warnings")

    junction = await ok(session, "junction.get", {"id": placed["junction_id"]})
    tracks = {extent["track"] for extent in junction["junction"]["extent"]}
    assert {leg_id, branch} <= tracks, tracks
    project = session.project
    assert project is not None
    assert junction_core.excluded_on(project, leg_id), "the leg's exclusion must cover the crossing"
    assert junction_core.excluded_on(project, branch), "the continuation's exclusion must cover the crossing"


async def test_the_same_diamond_on_a_design_that_does_not_continue_from_a_leg_is_refused(tmp_path):
    path = tmp_path / "alone.coypub"
    session, _heavy = await kralupy(path)
    far, leg_id, _continued, probe = await _turnout_leg_and_branch(session)
    alone = await _branch(session, leg_id, continues=False)
    station, _distance = _station_nearest(session, far, probe["e"], probe["n"])
    before = await save_dump(session, path)
    error = await refused(
        session,
        "junction.place",
        {"family": CROSSING, "placement": {"main": far, "station": station, "second": alone}},
    )
    assert error.key == "junction.main_not_uniform", error
    assert error.message_args["track"] == alone, error.message_args
    assert await save_dump(session, path) == before
