"""T-285 on the wire: the bundled rule packs in `rules.list` and `rules.details`, the date the packs are read
at, a design's track category and station ranges, the crossings a rule placed, and the sentence of every new
check. The packs' values are read from the packs."""

from __future__ import annotations

import importlib.util
import math
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from coypu_design.checks import run as run_checks
from coypu_design.checks.registry import checks
from coypu_design.rules import CATEGORIES
from coypu_document import design_codec
from coypu_document.design_codec import DesignCodecError
from coypu_server import check_view, crossing_records, design_commands
from coypu_server.commands import SpanChange
from coypu_server.session import Session
from fixtures.synthetic.placement import ok, refused, saved
from fixtures.synthetic.systems import ORIGIN, activate, design, new_project, rule_params
from test_checks_building import HEAVY, _bed, _busy, bend, line, packs, view_of
from test_checks_building import _platform as platform_at

CZECH = {"heavy_rail": "CZ heavy rail", "light_rail_tram": "CZ tram", "trolleybus": "CZ trolleybus"}


async def graded(session: Session, name: str, mode: str, grade: float, length: float = 600.0) -> str:
    """A straight design rising `grade` ‰ over its whole length."""
    e0, n0 = ORIGIN
    created = await ok(
        session,
        "design.create",
        {
            "name": name,
            "mode": mode,
            "pis": [{"e": e0, "n": n0}, {"e": e0 + length, "n": n0}],
            "vpis": [
                {"station": 0.0, "height": 200.0},
                {"station": length, "height": 200.0 + grade * length / 1000.0},
            ],
        },
    )
    return created["design_id"]


async def bundled(session: Session, mode: str) -> dict[str, Any]:
    packs_now = (await ok(session, "rules.list"))["packs"]
    (pack,) = (item for item in packs_now if item["source"] == "bundled" and mode in item["modes"])
    return pack


async def activate_czech(session: Session, mode: str) -> dict[str, Any]:
    pack = await bundled(session, mode)
    await ok(session, "rules.set_active", {"mode": mode, "hash": pack["hash"]})
    return pack


async def issues(session: Session, check: str) -> list[dict[str, Any]]:
    await ok(session, "checks.run")
    return [item for item in (await ok(session, "checks.issues"))["issues"] if item["check"] == check]


# --- the bundled packs ----------------------------------------------------------------------------------


async def test_the_chooser_offers_the_bundled_packs_for_their_modes():
    session = await new_project()
    listed = (await ok(session, "rules.list"))["packs"]
    names = {(item["name"], tuple(item["modes"])) for item in listed if item["source"] == "bundled"}
    assert names == {(name, (mode,)) for mode, name in CZECH.items()}
    assert all(item["error"] is None and item["description"] for item in listed)


@pytest.mark.parametrize("mode", sorted(CZECH))
async def test_a_bundled_pack_made_active_is_kept_in_the_project_and_listed_once(mode):
    session = await new_project()
    pack = await activate_czech(session, mode)
    reply = await ok(session, "rules.list")
    (item,) = (item for item in reply["packs"] if item["hash"] == pack["hash"])
    assert (item["source"], item["active_for"]) == ("bundled", (mode,))
    assert session.project.rules.packs == (pack["hash"],)
    details = await ok(session, "rules.details", {"hash": pack["hash"]})
    assert (details["source"], details["name"]) == ("bundled", CZECH[mode])
    assert details["limits"] and all(item["source"] for item in details["limits"])


async def test_the_details_name_the_date_and_the_category_of_a_limit():
    session = await new_project()
    tram = await ok(session, "rules.details", {"hash": (await bundled(session, "light_rail_tram"))["hash"]})
    rows = {item["key"]: item for item in tram["limits"]}
    assert rows["gradient.max"]["valid_from"] == ""
    assert rows["dated.2027-01-01.gradient.max"]["valid_from"] == "2027-01-01"
    rail = await ok(session, "rules.details", {"hash": (await bundled(session, "heavy_rail"))["hash"]})
    siding = [item for item in rail["limits"] if item["category"] == "siding"]
    assert siding and all(item["key"] == f"categories.siding.{item['name']}" for item in siding)


# --- the date -------------------------------------------------------------------------------------------


async def test_the_date_of_the_project_chooses_the_dated_limit_and_an_undo_restores_it():
    session = await new_project()
    await activate_czech(session, "light_rail_tram")
    await graded(session, "Hill", "light_rail_tram", 85.0)
    await ok(session, "project.set_setting", {"key": "rules.date", "value": "2026-12-31"})
    (issue,) = await issues(session, "gradient.max")
    assert (issue["limit"], issue["rule"], issue["severity"]) == (80.0, "gradient.max", "error")
    await ok(session, "project.set_setting", {"key": "rules.date", "value": "2027-01-01"})
    assert await issues(session, "gradient.max") == []
    await ok(session, "history.undo")
    assert len(await issues(session, "gradient.max")) == 1


@pytest.mark.parametrize("value", ["1.1.2027", "2027-02-30", "20270101", 2027, "2027-01-01T00:00:00Z"])
async def test_a_date_that_is_no_calendar_date_is_refused(value):
    session = await new_project()
    error = await refused(session, "project.set_setting", {"key": "rules.date", "value": value})
    assert error.key == "setting.bad_value"


async def test_the_rule_list_gives_the_date_the_project_sets():
    """T-289: the field of the project settings shows it; without one it is empty and today's date is read."""
    session = await new_project()
    assert (await ok(session, "rules.list"))["rules_date"] is None
    await ok(session, "project.set_setting", {"key": "rules.date", "value": "2027-01-01"})
    assert (await ok(session, "rules.list"))["rules_date"] == "2027-01-01"
    await ok(session, "project.set_setting", {"key": "rules.date", "value": None})
    assert (await ok(session, "rules.list"))["rules_date"] is None


# --- the category and the station ranges ----------------------------------------------------------------


def _use(design_id: str, category: str | None = None, ranges: Any = ()) -> dict[str, Any]:
    return {"design_id": design_id, "category": category, "station_ranges": ranges}


async def test_the_track_use_is_stored_and_undone_byte_for_byte(tmp_path):
    session = await new_project()
    design_id = await graded(session, "Line", "heavy_rail", 0.0)
    path = tmp_path / "use.coypub"
    before = await saved(session, path)
    reply = await ok(
        session, "design.set_track_use", _use(design_id, "siding", [[300.0, 400.0], [100.0, 200.0]])
    )
    assert reply["category"] == "siding" and reply["station_ranges"] == ((100.0, 200.0), (300.0, 400.0))
    after = await saved(session, path)
    assert after != before
    got = await ok(session, "design.get", {"design_id": design_id})
    assert (got["category"], got["station_ranges"]) == ("siding", ((100.0, 200.0), (300.0, 400.0)))
    await ok(session, "history.undo")
    assert await saved(session, path) == before
    await ok(session, "history.redo")
    assert await saved(session, path) == after
    revision = session.project.revision
    await ok(session, "design.set_track_use", _use(design_id, "siding", [[100.0, 200.0], [300.0, 400.0]]))
    assert session.project.revision == revision
    await ok(session, "design.set_track_use", _use(design_id))
    assert await saved(session, path) == before


async def test_ranges_that_meet_are_joined_and_held_to_the_design():
    session = await new_project()
    design_id = await graded(session, "Line", "heavy_rail", 0.0)
    ranges = [[200.0, 400.0], [100.0, 200.0], [500.0, 600.0004]]
    reply = await ok(session, "design.set_track_use", _use(design_id, None, ranges))
    assert reply["station_ranges"] == ((100.0, 400.0), (500.0, 600.0))


@pytest.mark.parametrize(
    ("category", "ranges", "key"),
    [
        ("branch", [], "design.category_unknown"),
        (None, [[200.0, 200.0]], "design.station_range"),
        (None, [[-1.0, 200.0]], "design.station_range"),
        (None, [[200.0, 601.0]], "design.station_range"),
        (None, [[float(k), k + 0.5] for k in range(65)], "design.station_ranges_max"),
    ],
)
async def test_a_track_use_that_is_not_valid_is_refused_with_its_key(category, ranges, key):
    session = await new_project()
    design_id = await graded(session, "Line", "heavy_rail", 0.0)
    revision = session.project.revision
    error = await refused(session, "design.set_track_use", _use(design_id, category, ranges))
    assert error.key == key and error.args and session.project.revision == revision


async def test_the_category_and_the_station_change_the_limits_live():
    session = await new_project()
    await activate_czech(session, "heavy_rail")
    design_id = await graded(session, "Line", "heavy_rail", 5.0)
    assert await issues(session, "gradient.station.max") == []
    await ok(session, "design.set_track_use", _use(design_id, None, [[100.0, 300.0]]))
    (issue,) = await issues(session, "gradient.station.max")
    assert issue["limit"] == HEAVY["gradient.station.max"] and issue["severity"] == "error"
    assert (issue["s_from"], issue["s_to"]) == pytest.approx((100.0, 300.0))
    bent = await design(
        session, "Bend", [(0.0, 900.0, None), (500.0, 900.0, 250.0), (900.0, 1100.0, None)], "heavy_rail"
    )
    await ok(session, "design.set_line_speed", {"design_id": bent, "line_speed_kmh": 60.0})
    assert len(await issues(session, "radius.min")) == 1
    reply = await ok(session, "design.set_track_use", _use(bent, "siding"))
    assert not [item for item in reply["checks"]["issues_in_span"] if item["check"] == "radius.min"]
    assert await issues(session, "radius.min") == []


def test_the_station_ranges_follow_an_edit_as_the_regions_do():
    change = SpanChange("d", (100.0, 200.0), (100.0, 230.0), 30.0)
    ranges = ((0.0, 50.0), (150.0, 300.0), (400.0, 500.0))
    moved = design_commands.follow_ranges(ranges, change, 0.0, 500.0)
    assert moved == ((0.0, 50.0), (150.0, 330.0), (430.0, 500.0))
    shorter = SpanChange("d", (100.0, 200.0), (100.0, 120.0), -80.0)
    assert design_commands.follow_ranges(((190.0, 210.0),), shorter, 0.0, 420.0) == ()


@pytest.mark.parametrize("ranges", ["[[5.0,4.0]]", "[[1.0,3.0],[2.0,4.0]]", "[[1.0]]", '"x"'])
def test_a_row_with_bad_station_ranges_does_not_decode(ranges):
    with pytest.raises(DesignCodecError):
        design_codec.station_ranges_from_text(
            f'{{"derivation":null,"design":{{}},"station_ranges":{ranges}}}'
        )


# --- level crossings ------------------------------------------------------------------------------------


async def test_a_crossing_placed_by_rule_is_read_with_its_protection_and_its_width():
    session = await new_project()
    rail = await design(session, "Rail", [(0.0, 0.0, None), (400.0, 0.0, None)], "heavy_rail")
    turn = math.radians(60.0)
    start, end = [(200.0 + k * math.cos(turn), k * math.sin(turn), None) for k in (-150.0, 150.0)]
    road = await design(session, "Road", [start, end], "road_service")
    await activate_czech(session, "heavy_rail")
    await ok(session, "design.set_line_speed", {"design_id": rail, "line_speed_kmh": 100.0})
    (issue,) = await issues(session, "crossing.protection")
    assert issue["value"] == 100.0 and issue["severity"] == "error" and road in issue["objects"]
    await activate(session, "heavy_rail")
    made = await ok(
        session,
        "generator.create",
        rule_params("example_crossing", [(rail, 0.0, 400.0)], road=road, parameters={"road_width": 4.5}),
    )
    (record,) = crossing_records.crossing_records(session.project)
    assert (record.rail, record.road, record.protection, record.road_width) == (rail, road, "barriers", 4.5)
    assert record.id in {item.generator for item in _objects(session)}, made
    await activate_czech(session, "heavy_rail")
    assert await issues(session, "crossing.protection") == []
    (angle,) = await issues(session, "crossing.angle")
    assert angle["value"] == pytest.approx(60.0, abs=1e-6) and angle["typical"] is True
    (width,) = await issues(session, "crossing.road_width")
    assert width["value"] == 4.5 and width["severity"] == "warning"


@pytest.mark.parametrize(
    ("protection", "read"),
    [("crosses", "crosses"), ("lights", "lights"), ("lights_half_barriers", "barriers"), ("", "barriers")],
)
async def test_a_whole_crossing_is_read_by_its_own_protection_and_only_its_equipment_keeps_clear(
    protection, read
):
    session = await new_project()
    rail = await design(session, "Rail", [(0.0, 0.0, None), (1000.0, 0.0, None)], "heavy_rail")
    turn = math.radians(60.0)
    start, end = [(500.0 + k * math.cos(turn), k * math.sin(turn), None) for k in (-300.0, 300.0)]
    road = await design(session, "Road", [start, end], "road_service")
    await activate_czech(session, "heavy_rail")
    await ok(session, "design.set_line_speed", {"design_id": rail, "line_speed_kmh": 100.0})
    params = rule_params("example_level_crossing", [(rail, 0.0, 1000.0)], road=road)
    if protection:
        params["spec"]["inputs"]["protection"] = protection
    await ok(session, "generator.create", params)
    (record,) = crossing_records.crossing_records(session.project)
    assert record.protection == read
    assert len(await issues(session, "crossing.protection")) == (1 if read == "crosses" else 0)
    roles = {item.slot.partition("@")[0] for item in _objects(session)}
    assert any(role.startswith("deck") for role in roles) and any(role.startswith("cross") for role in roles)
    assert await issues(session, "crossing.equipment_distance") == []


def _objects(session: Session) -> list[Any]:
    from coypu_document import placement_rows

    rows = session.project.design.values()
    return [placement_rows.object_of(row.data) for row in rows if row.kind == placement_rows.OBJECT_KIND]


@pytest.mark.parametrize(
    ("roles", "protection"),
    [
        (("deck", "barrier"), "barriers"),
        (("deck", "cross", "light"), "lights"),
        (("cross",), "crosses"),
        ((), "crosses"),
    ],
)
def test_the_protection_follows_the_roles_a_rule_places(roles, protection):
    assert crossing_records.protection_of(roles) == protection


# --- the sentences --------------------------------------------------------------------------------------


def _every_issue() -> dict[str, Any]:
    heavy = packs()
    grade = {"d": ((100.0, 400.0),)}
    curve = bend(200.0)
    views = [
        _busy(),
        view_of(line("d", grade=9.0), line("e", n=4.0), stations={**grade, "e": ((100.0, 400.0),)}),
        view_of(curve, stations={"d": ((900.0, 1100.0),)}, objects=(platform_at(1.6, 0.4, 950.0, 1050.0),)),
        _bed({"ballast_min_depth: 350 mm": "ballast_min_depth: 200 mm"}),
        _bed({"ballast_crown: 1.7 m": "ballast_crown: 1.5 m"}),
    ]
    found: dict[str, Any] = {}
    for view in views:
        for issue in run_checks(view, heavy).issues:
            found.setdefault(issue.check, issue)
    return found


def test_every_new_check_has_its_sentence():
    found = _every_issue()
    wanted = {check.id for check in checks() if check.optional}
    # two checks the views above cannot break: no Czech source limits one, and one needs a crossing's object;
    # the cables' and the drainage's checks read networks, which these views do not have (T-317:
    # `test_checks_cables.py`, T-330: `test_drainage_commands.py`)
    networks = {check for check in wanted if check.startswith(("cable.", "drainage."))}
    assert wanted - networks - set(found) <= {"gradient.at_platform.max", "crossing.equipment_distance"}
    assert wanted - networks <= set(check_view._MESSAGES)
    assert networks <= set(check_view.DESIGN_MESSAGES)
    for check in sorted(wanted & set(found)):
        text = check_view.message_of(found[check])
        assert not text.startswith(check) and "{" not in text


def test_the_categories_are_those_the_method_names():
    assert CATEGORIES == ("main", "regional", "siding", "tram")


# --- the capture's project ------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def sample() -> ModuleType:
    path = Path(__file__).resolve().parents[2] / "tools" / "write_building_rules_sample.py"
    spec = importlib.util.spec_from_file_location("write_building_rules_sample", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


async def test_the_captures_project_breaks_three_building_rules(sample, tmp_path):
    session = Session(session_id="sample", expected_token=None, hello_received=True)
    await ok(session, "project.open", {"path": str(await sample.write(tmp_path))})
    await ok(session, "checks.run")
    found = {item["check"]: item["severity"] for item in (await ok(session, "checks.issues"))["issues"]}
    for check in ("gradient.station.max", "platform.edge_height", "crossing.protection"):
        assert found[check] == "error"


def test_the_captures_project_is_refused_inside_the_repository(sample, capsys):
    assert sample.main([str(sample.REPOSITORY / "tools" / "building_rules_sample")]) == 2
    assert "outside the repository" in capsys.readouterr().err
