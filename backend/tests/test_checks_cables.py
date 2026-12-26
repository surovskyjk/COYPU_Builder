"""The checks of the cables are part of the full check run and of its report, with their limits and sources
(T-317, F459)."""

from __future__ import annotations

from coypu_design.checks import run
from coypu_design.checks.outcomes import NOT_CHECKED
from coypu_server import check_view
from fixtures.synthetic.placement import bend_session, ok
from fixtures.synthetic.systems import activate, example_pack_text
from test_cable_commands import E0, N0, fed_session, place, trench

CABLE_CHECKS = {
    "cable.shallow",
    "cable.too_close",
    "cable.near_track",
    "cable.near_foundation",
    "cable.missing_end",
    "cable.missing_track",
    "cable.across_structure",
}


async def _checked(session) -> tuple[list[dict], dict, list[dict]]:
    """The full run's cable issues, what it did not check, and the cable rows of its report."""
    await ok(session, "checks.run", {})
    listed = await ok(session, "checks.issues", {})
    issues = [item for item in listed["issues"] if item["family"] == "cables"]
    missing = {
        item["limit"]: item["reason"] for item in listed["not_checked"] if item["check"] in CABLE_CHECKS
    }
    report = await ok(session, "checks.report", {})
    return issues, missing, [row for row in report["rows"] if row["family"] == "cables"]


async def _import(session, text: str) -> None:
    pack = await ok(session, "rules.import", {"text": text})
    await ok(session, "rules.set_active", {"mode": "heavy_rail", "hash": pack["hash"]})


async def _broken_line():
    """A trench 1.5 m beside the bend from 100 m to 600 m, that feeds a signal which
    is then deleted, and a lamp's foundation on it."""
    session, design_id = await bend_session((E0, N0))
    await activate(session, "heavy_rail")
    piece = trench(design_id, 100.0, 600.0, offset=1.5, parameters={"depth_m": 0.7})
    route = (await ok(session, "cable.add_route", {"pieces": [piece], "name": "Main"}))["id"]
    cabinet = await place(session, design_id, "feeding_cabinet", 100.0)
    signal = await place(session, design_id, "signal_post", 300.0)
    await place(session, design_id, "street_lamp", 250.0, y=1.5)
    spec = {"route_id": route, "from_id": cabinet, "to_id": signal, "name": "W1"}
    power = (await ok(session, "cable.add", {"cable": {**spec, "system": "power_lv"}}))["id"]
    return session, design_id, route, signal, power


async def test_the_full_run_finds_what_the_cable_panel_shows_at_its_place_with_its_source():
    session, design_id, route, signal, cable = await _broken_line()
    await ok(session, "object.delete", {"ids": [signal]})
    issues, missing, rows = await _checked(session)
    panel = (await ok(session, "cable.list"))["issues"]
    assert sorted(item["check"] for item in issues) == sorted(item["message"]["key"] for item in panel)
    held = {item["check"]: item for item in issues}
    assert held.keys() == {"cable.near_track", "cable.near_foundation", "cable.missing_end"}
    near = held["cable.near_track"]
    assert (near["rule"], near["limit"], near["unit"]) == ("cables.track_distance.min", 2.0, "m")
    assert near["value"] < 1.5 and near["key"] == "check.cable.near_track"
    assert near["objects"] == (design_id, route) and near["args"]["route"] == "Main"
    assert (round(near["s_from"], 3), round(near["s_to"], 3)) == (100.0, 600.0)
    assert round(held["cable.near_foundation"]["s_from"], 3) == 250.0
    assert held["cable.missing_end"]["objects"] == (design_id, route, cable)
    texts = {item["message"]["key"]: item["message"]["message"] for item in panel}
    assert {item["check"]: item["message"] for item in issues} == texts
    assert missing == {}
    result = {(row["check"], row["limit_name"]): row["result"] for row in rows}
    assert result == {
        ("cable.shallow", "cables.cover.min"): "passed",
        ("cable.shallow", "cables.under_track_cover.min"): NOT_CHECKED,
        ("cable.too_close", "cables.separation.min"): NOT_CHECKED,
        ("cable.near_track", "cables.track_distance.min"): "issue",
        ("cable.near_foundation", "cables.foundation_distance.min"): "issue",
        ("cable.missing_end", ""): "issue",
        ("cable.missing_track", ""): "passed",
        ("cable.across_structure", ""): NOT_CHECKED,
    }
    by_name = {row["limit_name"]: row for row in rows if row["limit_name"]}
    assert {row["mode"] for row in by_name.values()} == {"heavy_rail"}
    assert by_name["cables.cover.min"]["value"] >= by_name["cables.cover.min"]["limit"] == 0.4


async def test_a_pack_without_the_limits_names_them_only_where_there_are_routes():
    session, design_id, _route, _cabinet, _signals, _lamps = await fed_session()
    text = example_pack_text("example_heavy_rail.yaml")
    bare = "\n".join(line for line in text.splitlines() if "cables." not in line) + "\n"
    await _import(session, bare)
    issues, missing, rows = await _checked(session)
    assert issues == [] and set(missing.values()) == {"no_limit"} and len(missing) == 5
    held = {
        row["limit_name"]: (row["result"], row["reason"], row["missing"]) for row in rows if row["limit_name"]
    }
    assert held == {name: (NOT_CHECKED, "no_limit", name) for name in missing}
    empty, _id = await bend_session((E0, N0))
    await _import(empty, bare)
    assert await _checked(empty) == ([], {}, [])  # no cables, no rows


async def test_the_strictest_pack_governs_and_gives_the_row_and_the_source():
    """With a tram beside the railway, the railway's 2 m from a track is stricter than the tram's 1.5 m."""
    session, _design, _route, _signal, _cable = await _broken_line()
    await activate(session, "light_rail_tram")
    axis = {
        "pis": [{"e": E0, "n": N0 + 60.0}, {"e": E0 + 500.0, "n": N0 + 60.0}],
        "vpis": [{"station": 0.0, "height": 200.0}, {"station": 500.0, "height": 200.0}],
    }
    await ok(session, "design.create", {"name": "Tram", "mode": "light_rail_tram", **axis})
    issues, _missing, rows = await _checked(session)
    (near,) = [item for item in issues if item["check"] == "cable.near_track"]
    assert near["limit"] == 2.0
    (row,) = [row for row in rows if row["limit_name"] == "cables.track_distance.min"]
    assert (row["mode"], row["limit"], row["result"]) == ("heavy_rail", 2.0, "issue")


async def test_a_live_run_leaves_the_cables_to_the_full_run():
    session, design_id, *_rest = await _broken_line()
    view = check_view.session_view(session.project)
    found = run(view, check_view.active_packs(session.project), [(design_id, 0.0, 1000.0)])
    assert not [issue for issue in found.issues if issue.family == "cables"]
