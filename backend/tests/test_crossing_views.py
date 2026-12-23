"""T-280, criterion 2 and contract 5: `crossing.sight` against its formula on flat ground and behind a hill,
`crossing.candidates`, and the road's strip, which leaves the deck's stations out."""

from __future__ import annotations

import math

import numpy as np
import pytest

from coypu_design.systems.crossing_sight import intersections, needed_length
from coypu_server import crossing_views, placement_commands, placement_scene
from fixtures.synthetic.placement import ok, refused
from fixtures.synthetic.systems import ORIGIN, activate, design, new_project, rule_params

APART = 4.5
CROSS_AT = 600.0
SPEED = 90.0  # km/h: 25 m/s
CLEAR_TIME = 12.0


async def _scene():
    """Two tracks running east, crossed at right angles by a road running north at 600 m."""
    session = await new_project()
    first = await design(session, "Track 1", [(0.0, 0.0, None), (1000.0, 0.0, None)], "heavy_rail")
    second = await design(session, "Track 2", [(0.0, APART, None), (1000.0, APART, None)], "heavy_rail")
    road = await design(session, "Road", [(CROSS_AT, -200.0, None), (CROSS_AT, 200.0, None)], "road_service")
    await activate(session, "heavy_rail")
    params = rule_params("example_level_crossing", [(first, 0.0, 1000.0), (second, 0.0, 1000.0)], road=road)
    created = await ok(session, "generator.create", params)
    return session, first, second, road, created["generator_id"]


def _sight(session, generator_id, ground=None):
    row, record = placement_commands.generator_row(session.project, generator_id)
    reply, _blobs = crossing_views.sight_work(session.project, row.id, record, ground)
    return {(item["approach"], item["design_id"], item["direction"]): item for item in reply["sights"]}


async def test_the_sight_length_is_the_speed_times_the_time_on_flat_ground():
    session, first, second, _road, generator_id = await _scene()
    reply = await ok(session, "crossing.sight", {"generator_id": generator_id})
    assert list(reply["sights"]) == [] and set(reply["no_speed"]) == {first, second}
    await ok(session, "design.set_line_speed", {"design_id": first, "line_speed_kmh": SPEED})
    reply = await ok(session, "crossing.sight", {"generator_id": generator_id})
    assert reply["terrain"] is False and reply["clear_time_s"] == CLEAR_TIME
    assert list(reply["no_speed"]) == [second]
    needed = SPEED / 3.6 * CLEAR_TIME
    assert needed == pytest.approx(300.0) and needed_length(SPEED, CLEAR_TIME) == needed
    assert len(reply["sights"]) == 4
    for item in reply["sights"]:
        assert item["needed_m"] == pytest.approx(needed)
        assert item["seen_m"] == pytest.approx(item["length_m"]) == pytest.approx(300.0)
        assert not any(item["hidden"])

    # the eye of the approach from the south: 5 m from the first track, in the middle of the right lane
    base = session.project.base_point
    before = next(item for item in reply["sights"] if item["approach"] == "before" and item["direction"] == 1)
    eye, near, far = before["outline"][0], before["outline"][1], before["outline"][-1]
    assert eye[0] == pytest.approx(ORIGIN[0] + CROSS_AT + 1.5 - base.easting, abs=1e-3)
    assert eye[2] == pytest.approx(-(ORIGIN[1] - 5.0 - base.northing), abs=1e-3)
    assert far[0] - near[0] == pytest.approx(300.0, abs=1e-3)


async def test_a_track_that_ends_gives_a_shorter_triangle():
    session, first, _second, _road, generator_id = await _scene()
    await ok(session, "design.set_line_speed", {"design_id": first, "line_speed_kmh": 180.0})
    found = _sight(session, generator_id)
    assert found["before", first, 1]["needed_m"] == pytest.approx(600.0)
    assert found["before", first, 1]["length_m"] == pytest.approx(400.0)  # the track ends at 1000 m
    assert found["before", first, -1]["length_m"] == pytest.approx(600.0)


async def test_a_hill_hides_the_track_behind_it():
    """A bank whose face is 40 m east of the road, from 2 m to 30 m south of the first track. The line from
    the eye (1.5 m right of the road, 5 m south) to the track's point at x passes the face at
    y = -5·(x - 40)/(x - 1.5): south of -2 m, so into the bank, from x = 65.67 m on."""
    session, first, _second, _road, generator_id = await _scene()
    await ok(session, "design.set_line_speed", {"design_id": first, "line_speed_kmh": SPEED})
    east, north = ORIGIN[0] + CROSS_AT, ORIGIN[1]

    def ground(e: np.ndarray, n: np.ndarray) -> np.ndarray:
        x, y = e - east, n - north
        return np.where((x >= 40.0) & (x <= 42.0) & (y <= -2.0) & (y >= -30.0), 250.0, 190.0)

    found = _sight(session, generator_id, ground)
    east_look = found["before", first, 1]
    points = [point[0] - east_look["outline"][1][0] for point in east_look["outline"][1:]]
    hidden = [x for x, is_hidden in zip(points, east_look["hidden"], strict=True) if is_hidden]
    assert min(hidden) == pytest.approx(70.0, abs=1e-6) and max(hidden) == pytest.approx(300.0, abs=1e-6)
    assert east_look["seen_m"] == pytest.approx(65.0, abs=1e-6)
    assert found["before", first, -1]["seen_m"] == pytest.approx(300.0)
    assert found["after", first, 1]["seen_m"] == pytest.approx(300.0)

    # ground the project does not know hides nothing
    unknown = _sight(session, generator_id, lambda e, n: np.full(len(e), np.nan))
    assert unknown["before", first, 1]["seen_m"] == pytest.approx(300.0)


async def test_the_candidates_name_each_crossing_once():
    session, first, second, road, generator_id = await _scene()
    other = await design(session, "Road 2", [(200.0, -60.0, None), (260.0, 40.0, None)], "road_service")
    found = {item["road_id"]: item for item in (await ok(session, "crossing.candidates"))["candidates"]}
    assert set(found) == {road, other}
    here = found[road]
    assert here["generator_id"] == generator_id and here["mode"] == "heavy_rail"
    assert [track["design_id"] for track in here["tracks"]] == [first, second]
    assert here["tracks"][0]["station"] == pytest.approx(CROSS_AT, abs=1e-6)
    assert here["tracks"][0]["angle_deg"] == pytest.approx(90.0, abs=1e-6)
    assert here["road_width"] > 2.0
    base = session.project.base_point
    assert here["position"][0] == pytest.approx(ORIGIN[0] + CROSS_AT - base.easting, abs=1e-6)
    assert here["position"][2] == pytest.approx(-(ORIGIN[1] + APART / 2.0 - base.northing), abs=1e-6)
    there = found[other]
    assert there["generator_id"] is None
    assert there["tracks"][0]["angle_deg"] == pytest.approx(math.degrees(math.atan2(100.0, 60.0)), abs=1e-3)

    # the candidate's own ranges make the rule's inputs
    tracks = [(item["design_id"], item["s_from"], item["s_to"]) for item in there["tracks"]]
    await ok(session, "generator.create", rule_params("example_level_crossing", tracks, road=other))


async def test_a_road_that_crosses_a_track_twice_gives_both():
    session = await new_project()
    rail = await design(session, "Rail", [(0.0, 0.0, None), (1000.0, 0.0, None)], "heavy_rail")
    road = await design(
        session,
        "Road",
        [(100.0, -150.0, None), (300.0, 150.0, 60.0), (500.0, -150.0, None)],
        "road_service",
    )
    lines = [placement_scene.alignment_of(session.project, item) for item in (rail, road)]
    first, second = intersections(lines[0], lines[1])
    assert first == pytest.approx(200.0, abs=1e-6) and second == pytest.approx(400.0, abs=1e-6)


async def test_the_roads_strip_leaves_the_deck_out_and_undo_brings_it_back():
    session, _first, _second, road, generator_id = await _scene()
    got = await ok(session, "alignment.paved_widths", {"alignment_id": road})
    listed = await ok(session, "object.list", {})
    ramps = {item["id"] for item in listed["objects"] if (item["slot"] or "").startswith("ramp@")}
    assert got["level_crossings"][0] == generator_id and set(got["level_crossings"][1:]) == ramps
    assert len(ramps) == 2 and list(got["gaps"]) == []
    before, after = got["spans"][0], got["spans"][-1]
    # the ramps start 1.5 m before the beams, 1.8 m from the outer tracks; the road's axis meets them square
    assert before["station_to"] == pytest.approx(200.0 - 3.3, abs=1e-3)
    assert after["station_from"] == pytest.approx(200.0 + APART + 3.3, abs=1e-3)
    await ok(session, "history.undo")
    got = await ok(session, "alignment.paved_widths", {"alignment_id": road})
    assert len(got["spans"]) == 1 and list(got["level_crossings"]) == []


async def test_a_sight_is_asked_of_a_level_crossing_alone():
    session, first, _second, _road, _generator = await _scene()
    made = await ok(session, "generator.create", rule_params("example_catenary", [(first, 0.0, 500.0)]))
    error = await refused(session, "crossing.sight", {"generator_id": made["generator_id"]})
    assert error.key == "rule.inputs"
    error = await refused(session, "crossing.sight", {"generator_id": "nothing"})
    assert error.key == "generator.unknown" or error.code.value == "E_NOT_FOUND"
