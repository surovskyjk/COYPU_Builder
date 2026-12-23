"""T-280, criterion 1: a road crossing two tracks at 60°. Every place equals a formula worked by hand on
straight lines, the approaches mirror each other, one undo takes the whole crossing away, and the protection,
the deck and what is left out follow the generator's inputs."""

from __future__ import annotations

import math

import numpy as np
import pytest

from coypu_design.systems import layout, load_layout
from coypu_design.systems.engine import limits_of
from coypu_design.systems.layout import NO_INTERSECTION, PARAMETER, ROLE, STATION_RANGE, RuleError
from coypu_kernel.lrs import project_xy
from coypu_server import placement_scene
from coypu_server.rule_generators import builtin_rules
from fixtures.synthetic.placement import ok, refused, saved
from fixtures.synthetic.systems import activate, design, new_project, objects, rule_params

ANGLE = math.radians(60.0)
SIN, COT = math.sin(ANGLE), 1.0 / math.tan(ANGLE)
APART = 4.5  # the second track runs this far north of the first
CROSS_AT = 300.0  # the first track's station of the crossing
LEG = 200.0  # the road's station there
CLEAR = 6.0 + 0.6  # the example heavy-rail pack's barrier distance, and the furthest reach of a post's parts
POST = 3.0 + 1.0  # half the road and the post's clearance
SECOND = LEG + APART / SIN  # the road's station at the second track
MM = 1e-3


def _road(before: float = LEG, after: float = LEG) -> list[tuple[float, float, float | None]]:
    c, s = math.cos(ANGLE), math.sin(ANGLE)
    return [(CROSS_AT - before * c, -before * s, None), (CROSS_AT + after * c, after * s, None)]


async def _scene(road_pis=None):
    session = await new_project()
    first = await design(session, "Track 1", [(0.0, 0.0, None), (1000.0, 0.0, None)], "heavy_rail")
    second = await design(session, "Track 2", [(0.0, APART, None), (1000.0, APART, None)], "heavy_rail")
    road = await design(session, "Road", road_pis or _road(), "road_service")
    await activate(session, "heavy_rail")
    return session, first, second, road


def _params(tracks, road, *, parameters=None, **inputs):
    params = rule_params(
        "example_level_crossing", [(track, 0.0, 1000.0) for track in tracks], road=road, parameters=parameters
    )
    params["spec"]["inputs"].update(inputs)
    return params


async def _create(session, tracks, road, **kwargs):
    created = await ok(session, "generator.create", _params(tracks, road, **kwargs))
    crossing = f"{tracks[0]}+{road}"
    found = {
        slot.replace(f"@{crossing}", "", 1): item
        for slot, item in objects(session, created["generator_id"]).items()
    }
    return created, found


def _at(item) -> tuple[float, float, float]:
    place = item["placement"]
    return place["s"], place["y"], place["heading_offset"]


async def test_the_places_of_a_skew_crossing_equal_the_hand_formulas():
    session, first, second, road = await _scene()
    created, found = await _create(session, [first, second], road)
    assert list(created["not_placed"]) == []

    # the decks: at each crossing, as long as the road's width over the sine, their ends along the road
    for track, station in ((first, CROSS_AT), (second, CROSS_AT + APART * COT)):
        deck = found[f"deck_rubber:{track}"]
        assert deck["placement"]["alignment_id"] == track
        assert deck["placement"]["s"] == pytest.approx(station, abs=MM)
        assert deck["parameters"]["length"] == pytest.approx(6.0 / SIN, abs=MM)
        assert deck["parameters"]["skew"] == pytest.approx(COT, abs=1e-6)
        assert deck["parameters"]["taper"] == pytest.approx(0.0, abs=1e-9)
        assert deck["parameters"]["half_width"] == pytest.approx(1.6, abs=MM)
    infill = found[f"infill:{first}"]["parameters"]
    assert (infill["y_from"], infill["y_to"]) == pytest.approx((1.8, APART - 1.8), abs=MM)

    # the half barriers: the end in the road's middle is the nearest point on both sides
    line = LEG - CLEAR / SIN
    assert _at(found["barrier_arm:before"]) == pytest.approx((line, -POST, 0.0), abs=MM)
    assert _at(found["barrier_arm:after"]) == pytest.approx((SECOND + CLEAR / SIN, POST, math.pi), abs=MM)
    assert found["barrier_arm:before"]["placement"]["z"] == 1.0
    assert found["barrier_arm:before"]["parameters"]["length"] == pytest.approx(POST - 0.1, abs=MM)
    assert _at(found["barrier_machine:before"]) == _at(found["barrier_arm:before"])

    # the cross of several tracks and the light share a post 1 m on the road user's side of the arm, and the
    # stop line lies 1 m before that, over the right half of the road
    for role in ("cross_multi", "light"):
        assert _at(found[f"{role}:before"]) == pytest.approx((line - 1.0, -POST, 0.0), abs=MM)
    assert _at(found["stop_line:before"]) == pytest.approx((line - 2.0, -1.5, 0.0), abs=MM)
    assert found["stop_line:before"]["parameters"]["length"] == 3.0

    # the no-overtaking line: 30 m in three pieces from the stop line
    pieces = [found[f"no_overtaking:before:{index}"]["placement"]["s"] for index in range(3)]
    assert pieces == pytest.approx([line - 7.0, line - 17.0, line - 27.0], abs=MM)

    # the signs before it, at their distances along the road from the outer track
    for role, distance in (
        ("warning_sign_gated", 150.0),
        ("board_far", 150.0),
        ("board_middle", 100.0),
        ("board_near", 50.0),
    ):
        assert _at(found[f"{role}:before"]) == pytest.approx((LEG - distance, -POST, 0.0), abs=MM)
        assert _at(found[f"{role}:after"]) == pytest.approx((SECOND + distance, POST, math.pi), abs=MM)

    # the ramps end along the edge beams, 1.8 m from the outer tracks
    ramp = found["ramp:before"]
    length = 1.5 + 3.0 * COT
    assert ramp["placement"]["s"] == pytest.approx(LEG - 1.8 / SIN - length, abs=MM)
    assert ramp["parameters"]["length"] == pytest.approx(length, abs=MM)
    assert ramp["parameters"]["skew"] == pytest.approx(-COT, abs=1e-6)

    # the whistle boards, 200 m before the deck's end, right of the running direction, not between tracks
    half = 3.0 / SIN
    assert _at(found[f"whistle:{first}:up"]) == pytest.approx((CROSS_AT - half - 200.0, -3.0, 0.0), abs=MM)
    assert _at(found[f"whistle:{first}:down"]) == pytest.approx(
        (CROSS_AT + half + 200.0, -3.0, math.pi), abs=MM
    )
    assert found[f"whistle:{second}:up"]["placement"]["y"] == 3.0
    assert found[f"whistle:{second}:down"]["placement"]["y"] == 3.0
    # the cabinet stands left of the outer track there, beyond the deck's end on that side
    cabinet = found["cabinet"]["placement"]
    assert cabinet["alignment_id"] == second
    assert cabinet["y"] == 6.0
    assert cabinet["s"] == pytest.approx(CROSS_AT + APART * COT + 6.0 * COT + half + 3.0, abs=MM)


async def test_the_approaches_mirror_each_other_about_the_crossing():
    """Half a turn about the crossing's middle takes each thing of one approach to the other's."""
    session, first, second, road = await _scene()
    _created, found = await _create(session, [first, second], road, protection="lights_full_barriers")
    middle = LEG + SECOND
    pairs = [key for key in found if ":before" in key]
    assert len(pairs) > 12
    for key in pairs:
        s, y, turn = _at(found[key])
        s_other, y_other, turn_other = _at(found[key.replace(":before", ":after")])
        assert s + s_other == pytest.approx(middle, abs=MM), key
        assert y + y_other == pytest.approx(0.0, abs=MM), key
        assert abs(math.remainder(turn_other - turn, 2.0 * math.pi)) == pytest.approx(math.pi, abs=1e-9), key


async def test_full_barriers_close_both_halves_clear_of_the_tracks():
    """The two arms of an approach meet at the middle of the road on one line, and no end of them comes
    nearer to a track than the limit."""
    session, first, second, road = await _scene()
    _created, found = await _create(session, [first, second], road, protection="lights_full_barriers")
    line = LEG - CLEAR / SIN - POST * COT  # here the left post is the nearest point
    assert _at(found["barrier_arm:before"]) == pytest.approx((line, -POST, 0.0), abs=MM)
    assert _at(found["barrier_arm:before:left"]) == pytest.approx((line, POST, math.pi), abs=MM)
    axis = placement_scene.alignment_of(session.project, road)
    rail = placement_scene.alignment_of(session.project, first)
    for y in (-POST, 0.0, POST):
        heading = float(axis.horizontal.heading(np.array([line]))[0])
        point = axis.horizontal.point(np.array([line]))[0, :2]
        point = point + y * np.array([-math.sin(heading), math.cos(heading)])
        away = -float(project_xy(rail, point[None, :])[1][0])
        assert away >= CLEAR - MM, y


async def test_one_undo_takes_the_crossing_away(tmp_path):
    session, first, second, road = await _scene()
    before = await saved(session, tmp_path / "before.coypub")
    created, found = await _create(session, [first, second], road)
    assert created["created"] == len(found) > 30
    await ok(session, "history.undo")
    assert objects(session, created["generator_id"]) == {}
    assert await saved(session, tmp_path / "after.coypub") == before


@pytest.mark.parametrize(
    ("protection", "there", "absent"),
    [
        ("crosses", {"cross_multi", "warning_sign"}, {"light", "barrier_machine", "barrier_arm", "gate"}),
        ("lights", {"cross_multi", "light", "warning_sign"}, {"barrier_machine", "barrier_arm", "gate"}),
        ("lights_half_barriers", {"light", "barrier_arm", "warning_sign_gated"}, {"gate", "warning_sign"}),
        ("gates_pedestrian", {"gate", "cross_multi"}, {"light", "barrier_machine", "barrier_arm"}),
    ],
)
async def test_each_protection_places_its_own_things(protection, there, absent):
    session, first, second, road = await _scene()
    _created, found = await _create(session, [first, second], road, protection=protection)
    roles = {key.split(":")[0] for key in found}
    assert there <= roles and not absent & roles
    assert not any(key.endswith(":left") for key in found)


@pytest.mark.parametrize("deck_type", layout.DECK_TYPES)
async def test_the_deck_type_changes_the_deck_alone(deck_type):
    session, first, second, road = await _scene()
    _created, found = await _create(session, [first, second], road, deck_type=deck_type)
    decks = {key for key in found if key.startswith("deck_")}
    assert decks == {f"deck_{deck_type}:{first}", f"deck_{deck_type}:{second}"}


async def test_a_wide_road_gets_the_mirrored_set_and_the_deck_follows_both_widths():
    session, first, second, road = await _scene()
    _created, found = await _create(
        session, [first, second], road, parameters={"road_width": 6.0, "road_width_after": 9.0}
    )
    assert "light:after:left" in found and "light:before:left" not in found
    assert found["light:after:left"]["placement"]["y"] == pytest.approx(-5.5)
    # the road widens by 3 m over the deck, from beam to beam along the road
    rate = 3.0 / ((APART + 3.6) / SIN)
    first_deck, second_deck = (found[f"deck_rubber:{track}"]["parameters"] for track in (first, second))
    assert first_deck["length"] == pytest.approx((6.0 + rate * 1.8 / SIN) / SIN, abs=MM)
    assert second_deck["length"] == pytest.approx((9.0 - rate * 1.8 / SIN) / SIN, abs=MM)
    assert first_deck["taper"] == pytest.approx(rate / SIN**2, abs=1e-6)


async def test_a_short_road_leaves_a_sign_out_and_says_so():
    session, first, second, road = await _scene(_road(before=80.0))
    created, found = await _create(session, [first, second], road)
    missing = {item["slot"].split(":", 1)[0].split("@")[0]: item for item in created["not_placed"]}
    assert set(missing) == {"warning_sign_gated", "board_far", "board_middle"}
    assert all(item["key"] == STATION_RANGE for item in missing.values())
    assert "board_near:before" in found and "board_far:after" in found


async def test_the_inputs_are_kept_and_an_edit_changes_the_protection_as_one_thing():
    session, first, second, road = await _scene()
    params = _params([first, second], road, protection="lights", deck_type="timber")
    created = await ok(session, "generator.create", params)
    reply = await ok(session, "object.list", {"generator": created["generator_id"]})
    (row,) = reply["generators"]
    assert row["spec"]["inputs"]["protection"] == "lights"
    assert row["spec"]["inputs"]["deck_type"] == "timber"
    spec = {**row["spec"], "inputs": {**row["spec"]["inputs"], "protection": "lights_full_barriers"}}
    await ok(session, "generator.set", {"id": created["generator_id"], "spec": spec})
    slots = objects(session, created["generator_id"])
    assert sum(key.startswith("barrier_arm@") for key in slots) == 4
    await ok(session, "history.undo")
    assert not any(key.startswith("barrier_arm@") for key in objects(session, created["generator_id"]))


async def test_bad_inputs_are_refused_by_name():
    session, first, second, road = await _scene()
    error = await refused(session, "generator.create", _params([first], road, protection="moat"))
    assert error.key == PARAMETER
    params = _params([first], road, protection="lights")
    params["spec"]["rule"] = "example_crossing"
    assert (await refused(session, "generator.create", params)).key == ROLE
    # a road that ends between the tracks crosses the first alone
    session, first, second, road = await _scene(_road(after=3.0))
    assert (await refused(session, "generator.create", _params([first, second], road))).key == NO_INTERSECTION


def test_the_packs_distances_hold_the_posts_and_a_pack_without_one_has_a_default():
    rules = {entry.layout.name: entry.layout for entry in builtin_rules()}
    whole, deck = rules["example_level_crossing"], rules["example_crossing"]
    own, least = layout.BARRIER_DISTANCE, layout.EQUIPMENT_DISTANCE
    assert limits_of(whole, {own: None}) == {own: 4.0}
    assert limits_of(whole, {own: 5.0, least: 4.0}) == {own: 5.0, least: 4.0}
    with pytest.raises(RuleError) as missing:
        limits_of(deck, {own: None})
    assert missing.value.key == layout.LIMIT_MISSING


async def test_no_role_but_a_light_or_a_barrier_reads_as_one():
    """T-285's checks read a crossing's protection from its objects' roles."""
    session, first, second, road = await _scene()
    for protection, word in (("crosses", ""), ("lights", "light"), ("lights_full_barriers", "barrier")):
        _made, found = await _create(session, [first, second], road, protection=protection)
        roles = {slot.partition(":")[0] for slot in found}
        words = {part for part in ("barrier", "light", "signal") if any(part in role for role in roles)}
        assert words == ({"barrier", "light"} if word == "barrier" else {word} - {""})
        await ok(session, "generator.delete", {"id": _made["generator_id"]})


RULE = """schema: coypu/layout/1
name: a_crossing
kind: crossing
mode: heavy_rail
{extra}
parameters: {{road_width: 6 m}}
places: {{{places}}}
limits: [crossing.barrier_distance_m]
licence: CC0-1.0
attribution: a test
"""


def test_a_rule_file_names_what_its_protection_needs():
    lights = "deck_timber: a, cross: b, light: c"
    rule = load_layout(RULE.format(extra="protection: lights\ndeck_type: timber", places=lights), source="r")
    assert (rule.protection, rule.deck_type) == ("lights", "timber")
    with pytest.raises(RuleError) as missing:
        load_layout(RULE.format(extra="protection: lights", places=lights), source="r")
    assert missing.value.key == ROLE  # no deck_type: rubber, whose role is not named
    with pytest.raises(RuleError) as alone:
        load_layout(RULE.format(extra="deck_type: timber", places="deck: a, barrier: b"), source="r")
    assert alone.value.key == PARAMETER
