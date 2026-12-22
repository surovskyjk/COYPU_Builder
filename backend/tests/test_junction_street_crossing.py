"""T-265 contract 3: `tram_street_crossing` crosses a street of any street mode, over its own carriageway.

- A tram design crossing a trolleybus design gets the crossing: rails and bearers on the tram track only, over
  the street's carriageway width (its section's `carriageway_edge` points, or the mode's default width with no
  section), so the extent on the tram track reaches half the width over sin α either side of the crossing; no
  crossing point, no nose, no node, and the trolleybus network is unchanged.
- A service road crosses the same way; a road crossing a road is refused (`junction.mode_mismatch`): the
  family's main track is a tram's, since it lays rails on it.
"""

from __future__ import annotations

import math

import pytest

from coypu_server import junction_core, paved_widths
from coypu_server.session import Session
from fixtures.synthetic.junctions import crossing_design, place
from fixtures.synthetic.placement import ok, refused

FAMILY = "tram_street_crossing"
TRAM = "light_rail_tram"
BUS = "trolleybus"
ROAD = "road_service"
STATION = 1000.0
ANGLE_DEG = 60.0
LANE_M = 2.25  # the service road's lane width in scenario 2: a 4.5 m carriageway


async def _project(main_mode: str = TRAM) -> tuple[Session, str]:
    session = Session(session_id="street", expected_token=None, hello_received=True)
    await ok(session, "project.new", {"crs": "EPSG:5514"})
    created = await ok(
        session,
        "design.create",
        {
            "name": "Main",
            "mode": main_mode,
            "pis": [{"e": 0.0, "n": 0.0}, {"e": 2000.0, "n": 0.0}],
            "vpis": [{"station": 0.0, "height": 200.0}, {"station": 2000.0, "height": 200.0}],
        },
    )
    return session, created["design_id"]


async def _assign_road_section(session: Session, design_id: str, lane_m: float) -> None:
    listed = await ok(session, "section.list")
    (ref,) = [item["section_ref"] for item in listed["sections"] if item["name"] == "trolleybus_road"]
    info = {a["alignment_id"]: a for a in (await ok(session, "project.get"))["alignments"]}[design_id]
    region = {
        "station_from": info["station_start"],
        "station_to": info["station_end"],
        "section_ref": ref,
        "parameter_overrides": {"lane_width": f"{lane_m} m"},
    }
    await ok(session, "section.assign", {"design_id": design_id, "regions": [region]})


def _extent(session: Session, junction_id: str):
    record = junction_core.row_of(session.project, junction_id)[1]
    solved = junction_core.solve_record(session.project, junction_id, record)
    return {track: (lo, hi) for track, lo, hi in solved.solution.extent}, solved


@pytest.mark.parametrize(("mode", "lane_m"), [(BUS, LANE_M), (BUS, None), (ROAD, LANE_M), (ROAD, None)])
async def test_a_tram_crosses_a_street_over_the_streets_own_carriageway(mode, lane_m):
    session, tram = await _project()
    street = await crossing_design(session, tram, STATION, ANGLE_DEG, mode=mode)
    if lane_m is not None:
        await _assign_road_section(session, street, lane_m)
    width = 2.0 * lane_m if lane_m is not None else paved_widths.DEFAULT_WIDTH_M[paved_widths.Mode(mode)]
    before = await ok(session, "network.get", {"mode": mode})

    placed = await place(session, FAMILY, tram, STATION, second=street)
    assert placed["status"] == "ok"
    assert not placed["legs"] and not placed["node_ids"]
    extents, solved = _extent(session, placed["junction_id"])
    reach = 0.5 * width / math.sin(math.radians(ANGLE_DEG))
    lo, hi = extents[tram]
    assert lo == pytest.approx(STATION - reach, abs=1e-6)
    assert hi == pytest.approx(STATION + reach, abs=1e-6)
    assert set(extents) == {tram, street}
    components = solved.solution.components
    assert components.rails and {rail.track for rail in components.rails} == {tram}
    assert components.bearers
    assert components.crossing_points == () and components.noses == ()
    assert solved.solution.nodes == ()
    after = await ok(session, "network.get", {"mode": mode})
    assert after["nodes"] == before["nodes"] and after["links"] == before["links"]
    for network_mode in (TRAM, mode):
        assert (await ok(session, "topology.validate", {"mode": network_mode}))["warning_refs"] == ()


async def test_a_street_width_change_solves_the_crossing_again():
    session, tram = await _project()
    street = await crossing_design(session, tram, STATION, ANGLE_DEG, mode=BUS)
    await _assign_road_section(session, street, LANE_M)
    placed = await place(session, FAMILY, tram, STATION, second=street)
    narrow = _extent(session, placed["junction_id"])[0][tram]
    await _assign_road_section(session, street, 2.0 * LANE_M)
    wide = _extent(session, placed["junction_id"])[0][tram]
    assert wide[1] - wide[0] == pytest.approx(2.0 * (narrow[1] - narrow[0]), abs=1e-6)


@pytest.mark.parametrize("street_mode", [BUS, ROAD])
async def test_a_road_crossing_a_road_is_refused_with_the_mode_key(street_mode):
    session, road = await _project(ROAD)
    street = await crossing_design(session, road, STATION, ANGLE_DEG, mode=street_mode)
    error = await refused(
        session,
        "junction.place",
        {"family": FAMILY, "placement": {"main": road, "station": STATION, "second": street}},
    )
    assert error.key == "junction.mode_mismatch"
    assert error.message_args["design"] == road
