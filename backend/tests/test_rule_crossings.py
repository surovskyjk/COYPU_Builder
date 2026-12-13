"""T-197, criterion 6: a synthetic road crossing a rail line at 70°. The crossing equals a bisection reference
(1e-9), the barriers stand `barrier_distance_m` either side of the rail centreline along the road (1e-9), and
parallel alignments are refused with `rule.no_intersection`, leaving the revision unchanged."""

from __future__ import annotations

import math

import numpy as np
import pytest

from coypu_design.systems.layout import MODE, NO_INTERSECTION, STATION_RANGE
from coypu_kernel.lrs import project_xy
from coypu_server import placement_scene
from fixtures.synthetic.placement import ok, refused
from fixtures.synthetic.systems import activate, design, new_project, objects, rule_params

ANGLE = math.radians(70.0)
CROSS_AT = 300.0  # the rail's station of the crossing: its first leg runs east from station 0
LEG = 200.0  # the road runs this far from its start to the crossing
BARRIER_DISTANCE = 6.0  # crossing.barrier_distance_m of the example heavy-rail pack
ROAD_WIDTH = 6.0
RAIL = [(0.0, 0.0, None), (600.0, 0.0, 1000.0), (1200.0, 150.0, None)]


def _road_pis(offset: float = 0.0) -> list[tuple[float, float, float | None]]:
    """A road on a 70° straight through the crossing, then a curve of R 150 away from it."""
    c, s = math.cos(ANGLE), math.sin(ANGLE)
    start = (CROSS_AT - LEG * c + offset, -LEG * s)
    bend = (CROSS_AT + LEG * c + offset, LEG * s)
    turn = ANGLE + math.radians(40.0)
    end = (bend[0] + LEG * math.cos(turn), bend[1] + LEG * math.sin(turn))
    return [(*start, None), (*bend, 150.0), (*end, None)]


async def _scene(road_pis, road_mode: str = "road_service"):
    session = await new_project()
    rail = await design(session, "Rail", RAIL, "heavy_rail")
    road = await design(session, "Road", road_pis, road_mode)
    await activate(session, "heavy_rail")
    project = session.project
    return (
        session,
        rail,
        road,
        placement_scene.alignment_of(project, rail),
        placement_scene.alignment_of(project, road),
    )


def _bisection(rail, road, low: float, high: float) -> float:
    """The rail station where the rail's point crosses the road's centreline, by bisection alone."""

    def g(s: float) -> float:
        return float(project_xy(road, rail.horizontal.point(np.array([s])))[1][0])

    g_low = g(low)
    assert (g_low < 0.0) != (g(high) < 0.0)
    while high - low > 1e-13:
        middle = 0.5 * (low + high)
        if (g(middle) < 0.0) == (g_low < 0.0):
            low, g_low = middle, g(middle)
        else:
            high = middle
    return 0.5 * (low + high)


async def test_the_crossing_equals_a_bisection_and_the_barriers_stand_along_the_road():
    """Criterion 6: the deck stands on the rail at the crossing, equal to a bisection reference (1e-9); the
    barriers stand at ±barrier_distance_m along the road from the crossing's road station (1e-9)."""
    session, rail_id, road_id, rail, road = await _scene(_road_pis())
    created = await ok(
        session,
        "generator.create",
        rule_params("example_crossing", [(rail_id, rail.station_start, rail.station_end)], road=road_id),
    )
    assert created["created"] == 3 and len(created["not_placed"]) == 0
    found = objects(session, created["generator_id"])
    crossing = f"{rail_id}+{road_id}"
    assert set(found) == {f"deck@{crossing}", f"barrier@{crossing}:before", f"barrier@{crossing}:after"}

    deck = found[f"deck@{crossing}"]["placement"]
    reference = _bisection(rail, road, CROSS_AT - 20.0, CROSS_AT + 20.0)
    assert deck["alignment_id"] == rail_id
    assert deck["s"] == pytest.approx(reference, abs=1e-9)
    assert deck["s"] == pytest.approx(CROSS_AT, abs=1e-6)
    deck_length = found[f"deck@{crossing}"]["parameters"]["length"]
    assert deck_length == pytest.approx(ROAD_WIDTH / math.sin(ANGLE), abs=1e-9)

    point = rail.horizontal.point(np.array([reference]))
    road_station = float(project_xy(road, point)[0][0])
    assert road_station == pytest.approx(road.station_start + LEG, abs=1e-6)
    before = found[f"barrier@{crossing}:before"]["placement"]
    after = found[f"barrier@{crossing}:after"]["placement"]
    assert before["alignment_id"] == after["alignment_id"] == road_id
    assert before["s"] - road_station == pytest.approx(-BARRIER_DISTANCE, abs=1e-9)
    assert after["s"] - road_station == pytest.approx(BARRIER_DISTANCE, abs=1e-9)
    assert before["y"] < 0.0 < after["y"] and after["heading_offset"] == math.pi


async def test_parallel_alignments_are_refused_and_the_revision_is_unchanged():
    """Criterion 6 and 7: a road that runs beside the rail never crosses it: `rule.no_intersection`."""
    session = await new_project()
    rail_id = await design(session, "Rail", [(0.0, 0.0, None), (1000.0, 0.0, None)], "heavy_rail")
    road_id = await design(session, "Road", [(0.0, 20.0, None), (1000.0, 20.0, None)], "road_service")
    await activate(session, "heavy_rail")
    revision = session.project.revision
    rail = placement_scene.alignment_of(session.project, rail_id)
    error = await refused(
        session,
        "generator.create",
        rule_params("example_crossing", [(rail_id, rail.station_start, rail.station_end)], road=road_id),
    )
    assert error.key == NO_INTERSECTION
    assert session.project.revision == revision


async def test_the_road_must_be_a_road():
    session, rail_id, _road_id, rail, _road = await _scene(_road_pis())
    other = await design(session, "Other", _road_pis(offset=50.0), "heavy_rail")
    revision = session.project.revision
    error = await refused(
        session,
        "generator.create",
        rule_params("example_crossing", [(rail_id, rail.station_start, rail.station_end)], road=other),
    )
    assert error.key == MODE
    assert session.project.revision == revision


async def test_a_barrier_that_falls_off_the_road_is_reported_not_placed():
    """A road that starts 3 m before the rail: the barrier before the crossing would stand off its start, so
    the run reports it (`rule.station_range`) and places the deck and the other barrier."""
    c, s = math.cos(ANGLE), math.sin(ANGLE)
    short = [(CROSS_AT - 3.0 * c, -3.0 * s, None), (CROSS_AT + LEG * c, LEG * s, None)]
    session, rail_id, road_id, rail, _road = await _scene(short)
    created = await ok(
        session,
        "generator.create",
        rule_params("example_crossing", [(rail_id, rail.station_start, rail.station_end)], road=road_id),
    )
    crossing = f"{rail_id}+{road_id}"
    (missing,) = created["not_placed"]
    assert missing["slot"] == f"barrier@{crossing}:before" and missing["key"] == STATION_RANGE
    assert set(objects(session, created["generator_id"])) == {f"deck@{crossing}", f"barrier@{crossing}:after"}
