"""What the shipped layout rules place passes the checks of the pack they read (T-304): a two-track station
built only by rules, for the Czech heavy rail and tram packs and for the built-in example pack."""

from __future__ import annotations

from pathlib import Path

import pytest

import coypu_design
from coypu_server.inproc import InProcessSession
from coypu_server.placement_scene import objects_of
from station_of_rules import CROSSING, PLATFORM, STATION, new_session, place, road, track

CATALOGUE = Path(coypu_design.__file__).parent / "systems" / "catalogue"
HEAVY, TRAM = "heavy_rail", "light_rail_tram"
STOP = (200.0, 240.0)


def placed_issues(session: InProcessSession) -> list[tuple[str, str]]:
    """The issues that name an object a rule placed, each with its check and the object's slot role."""
    session.call("checks.run", {})
    slots = {row.id: (record.slot or "").split("@")[0] for row, record in objects_of(session.project)}
    issues = session.call("checks.issues", {"limit": 200})["issues"]
    return [
        (issue["check"], slots[name]) for issue in issues for name in issue["objects"] if name in slots
    ] + [(issue["check"], "crossing") for issue in issues if issue["check"].startswith("crossing.")]


def of_role(session: InProcessSession, role: str, design: str) -> dict[str, tuple[float, float, dict]]:
    """The slots of `role` on `design`: station, offset and parameters."""
    return {
        record.slot: (record.placement.s, record.placement.y, record.parameter_map())
        for _row, record in objects_of(session.project)
        if (record.slot or "").startswith(f"{role}@") and record.placement.alignment_id == design
    }


def _designs(session: InProcessSession) -> set[str]:
    return set(session.project.alignment_designs())


def of_ids(session: InProcessSession, role: str, variant: str) -> list[str]:
    """The ids of the objects of `role` in a variant."""
    return [
        row.id
        for row, record in objects_of(session.project)
        if row.variant_id == variant and (record.slot or "").startswith(f"{role}@")
    ]


def two_tracks(session: InProcessSession, mode: str, half: float, radius: float, kmh: float):
    return (
        track(session, "Track 1", mode, half, radius, kmh),
        track(session, "Track 2", mode, -half, radius, kmh),
    )


def turnout(session: InProcessSession, design: str, station: float) -> None:
    placement = {"main": design, "station": station, "hand": "right"}
    session.call("junction.place", {"family": "heavy_rail_turnout_r300_1in9", "placement": placement})


def crossing(session: InProcessSession, rule: str, left: str, right: str) -> None:
    ranges = [(design, CROSSING - 10.0, CROSSING + 10.0) for design in (left, right)]
    place(session, rule, ranges, 1, road=road(session, CROSSING))


@pytest.fixture(scope="module")
def czech():
    """The station by the rules of `cz_rail`, 5 m between its tracks: the session, its tracks and the runs."""
    session = new_session("cz_rail")
    left, right = two_tracks(session, HEAVY, 2.5, 500.0, 100.0)
    for design in (left, right):
        use = {"design_id": design, "category": "main", "station_ranges": [list(STATION)]}
        session.call("design.set_track_use", use)
    turnout(session, right, 450.0)
    runs = {}
    for design, side in ((left, 1), (right, -1)):
        place(session, "cz_platform", [(design, *PLATFORM)], side)
        if design == right:
            place(session, "cz_signals_main", [(design, 60.0, 640.0)], side)
            place(session, "cz_signals_shunting", [(design, 60.0, 640.0)], side)
        runs[design] = place(session, "cz_line_signs", [(design, 0.0, 1200.0)], side, station_name="Sample")
        place(session, "cz_catenary", [(design, 60.0, 420.0)], side)
        place(session, "cz_platform_furniture", [(design, *PLATFORM)], side)
    crossing(session, "cz_level_crossing", left, right)
    yield session, left, right, runs
    session.close()


def test_a_station_by_the_czech_rules_has_no_issue_about_what_they_place(czech):
    session, *_ = czech
    roles = {(record.slot or "").split("@")[0] for _row, record in objects_of(session.project)}
    wanted = {"platform", "signal", "speed", "warning", "station_name", "mast", "wire", "shelter", "light"}
    assert wanted | {"gradient", "barrier_arm", "deck_rubber"} <= roles
    assert placed_issues(session) == []


def test_a_signal_stands_outside_the_free_space_of_its_place(czech):
    session, _left, right, _runs = czech
    anchors = [
        record.placement
        for _row, record in objects_of(session.project)
        if (record.slot or "").startswith("signal@") and record.placement.alignment_id == right
    ]
    offsets = sorted(abs(anchor.y) for anchor in anchors)
    # the dwarf: the gauge outline's 2.2 m and half its 0.3 m; the main one: 3.0 m and half its 0.6 m head
    assert offsets == pytest.approx([2.35, 3.3], abs=2e-3)


def test_boards_between_two_tracks_go_to_the_outer_side_and_say_so(czech):
    session, left, right, runs = czech
    for design, side in ((left, 1.0), (right, -1.0)):
        boards = {**of_role(session, "speed", design), **of_role(session, "gradient", design)}
        assert len(boards) >= 5 and all(side * y > 2.5 for _s, y, _values in boards.values())
        turned = [item for item in runs[design]["moved"] if item["key"] == "rule.other_side"]
        assert turned and all(":down:" in item["slot"] for item in turned)
        up, down = (boards[f"speed@{design}:{way}:0"][0] for way in ("up", "down"))
        assert 0.5 <= down - up <= 2.0  # back from the board in its place, towards its train


def test_masts_beside_a_platform_stand_behind_it_and_reach_the_wire(czech):
    session, left, _right, _runs = czech
    masts = of_role(session, "mast", left).values()
    beside = [(y, values) for s, y, values in masts if PLATFORM[0] <= s <= PLATFORM[1]]
    others = [(y, values) for s, y, values in masts if s < PLATFORM[0] - 1.0]
    assert len(beside) == 2 and all(y > 1.69 + 3.0 for y, _values in beside)
    # the cantilever is made to its own mast's wire: 0.3 m of stagger to one side or the other (T-317)
    for y, values in (*beside, *others):
        assert abs(y - values["wire_offset"]) == pytest.approx(0.3, abs=1e-9)
        assert values["mast_offset"] == pytest.approx(y) and "reach" not in values
    assert others and all(y == pytest.approx(3.6) for y, _values in others)


def test_name_boards_and_furniture_keep_off_the_safe_strip(czech):
    session, left, _right, _runs = czech
    boards = of_role(session, "station_name", left).values()
    assert [y for _s, y, _values in boards] == pytest.approx([1.69 + 0.8 + 1.1] * 2, abs=2e-3)
    assert all(PLATFORM[0] < s < PLATFORM[1] for s, _y, _values in boards)


def test_the_station_ranges_move_the_signals_when_they_change():
    session = new_session("cz_rail")
    try:
        only = track(session, "Track", HEAVY, 0.0, 500.0, 100.0)
        turnout(session, only, 450.0)
        place(session, "cz_signals_main", [(only, 60.0, 640.0)], -1)

        def offset() -> float:
            ((_s, y, _values),) = of_role(session, "signal", only).values()
            return -y

        assert offset() == pytest.approx(2.9)  # the rule's own: 2.5 m and half the head are less
        use = {"design_id": only, "category": "main", "station_ranges": [list(STATION)]}
        session.call("design.set_track_use", use)
        assert offset() == pytest.approx(3.3, abs=2e-3)
        session.call("history.undo", {})
        assert offset() == pytest.approx(2.9)
    finally:
        session.close()


def test_a_platform_that_moves_leaves_the_masts_of_a_copied_variant():
    """Masts clear of both places of the platform keep their objects, so a comparison shows the platform."""
    session = new_session("cz_rail")
    try:
        only = track(session, "Track", HEAVY, 0.0, 500.0, 100.0)
        platform = place(session, "cz_platform", [(only, *PLATFORM)], 1)["generator_id"]
        place(session, "cz_catenary", [(only, 400.0, 800.0)], 1)
        copied = session.call("variant.create", {"name": "B"})
        variant = copied["variant"]["id"] if "variant" in copied else copied["id"]
        session.call("variant.activate", {"id": variant})
        rows = session.project.design
        design = next(i for i, row in rows.items() if row.variant_id == variant and i in _designs(session))
        twin = (variant, rows[platform].lineage)
        generator = next(i for i, row in rows.items() if (row.variant_id, row.lineage) == twin)
        before = set(of_ids(session, "mast", variant))
        inputs = {"tracks": [{"design": design, "s_from": 100.0, "s_to": 200.0}], "side": 1}
        spec = {"kind": "rule", "rule": "cz_platform", "inputs": inputs}
        session.call("generator.set", {"id": generator, "spec": spec})
        assert before and set(of_ids(session, "mast", variant)) == before
    finally:
        session.close()


def test_a_tram_stop_has_no_issue_about_what_the_rules_place():
    """`cz_tram` has no rule for a stop or masts of its own: the built-in ones serve trams here."""
    session = new_session("cz_tram", "cz_street")
    try:
        for name in ("catenary", "platform", "platform_furniture"):
            text = (CATALOGUE / f"example_{name}.yaml").read_text(encoding="utf-8")
            text = text.replace(f"mode: {HEAVY}", f"mode: {TRAM}").replace("name: example_", "name: tram_")
            session.call("catalogue.import", {"text": text})
        for design, side in zip(two_tracks(session, TRAM, 2.0, 60.0, 50.0), (1, -1), strict=True):
            place(session, "tram_platform", [(design, *STOP)], side)
            place(session, "cz_tram_signs", [(design, 0.0, 1200.0)], side, station_name="Sample")
            place(session, "tram_catenary", [(design, 60.0, 420.0)], side)
            place(session, "tram_platform_furniture", [(design, *STOP)], side)
        assert placed_issues(session) == []
    finally:
        session.close()


def test_a_station_by_the_built_in_rules_has_no_issue_about_what_they_place():
    session = new_session()
    try:
        packs = session.call("rules.list", {})["packs"]
        example = next(pack for pack in packs if pack["name"] == "example heavy rail")
        session.call("rules.set_active", {"mode": HEAVY, "hash": example["hash"]})
        left, right = two_tracks(session, HEAVY, 2.5, 600.0, 100.0)
        turnout(session, right, 540.0)
        place(session, "example_signals", [(right, 60.0, 640.0)], -1)
        for design, side in ((left, 1), (right, -1)):
            place(session, "example_catenary", [(design, 60.0, 420.0)], side)  # before its platform
            place(session, "example_platform", [(design, *PLATFORM)], side)
            place(session, "example_platform_furniture", [(design, *PLATFORM)], side)
        crossing(session, "example_level_crossing", left, right)
        assert placed_issues(session) == []
    finally:
        session.close()
