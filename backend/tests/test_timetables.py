"""T-311 A, criterion 1: the timetables' model and commands. A set, an edit and a delete undo and redo byte
for byte; the refusals name their keys; the duties are the fewest on cases counted by hand; the check finds a
duty that overlaps, a trip that is too fast and a stop that is passed; and a plan of a window has its trains.
"""

from __future__ import annotations

import time
from dataclasses import replace
from typing import Any

import numpy as np
import pytest

from coypu_design.timetable import checks, model
from coypu_design.timetable.duties import chains
from coypu_design.timetable.plan import repeated
from coypu_design.timetable.resolved import Resolved
from coypu_document.design_tables import copy_id
from coypu_kernel.messages import MessageError
from coypu_kinematics.run import Stop, normalise_run
from coypu_protocol.messages import METHODS
from coypu_server import timetable_views
from fixtures.synthetic.timetables import LAYOVER_S, clock, duration_s, stops, tram_line, trip
from test_run_plans import _refusal, _state, _undone, _wire
from timing_budget import assert_within_budget, measuring

METHODS_OF_TIMETABLES = {
    "timetable.list": False,
    "timetable.get": False,
    "timetable.set": True,
    "timetable.edit": True,
    "timetable.delete": True,
    "timetable.running_times": False,
    "timetable.generate": False,
    "timetable.make_blocks": False,
    "timetable.check": False,
    "timetable.to_plan": True,
    "timetable.import": True,
    "timetable.export": False,
}


def _shuttle(trips: list[tuple[str, str, str]], blocks: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """A line between A, B and C, whose trips are given as (id, direction and time, day)."""
    names = ("A", "B", "C")
    line = {
        "id": "x",
        "number": "2",
        "directions": [
            {"stops": [{"name": name, "run_s": 0 if at == 0 else 300} for at, name in enumerate(order)]}
            for order in (names, names[::-1])
        ],
    }
    return {
        "name": "Shuttle",
        "day_types": [{"code": "W"}],
        "lines": [line],
        "trips": [
            {
                "id": name,
                "line_id": "x",
                "direction": int(where),
                "number": index,
                "day_types": ["W"],
                "departure_s": clock(at),
            }
            for index, (name, where, at) in enumerate(trips, start=1)
        ],
        "blocks": blocks or [],
    }


def _resolved(raw: dict[str, Any]) -> Resolved:
    return Resolved(model.timetable_of(raw))


def _issues(raw: dict[str, Any], runs: Any = None, **asked: float) -> list[checks.Issue]:
    given = {"min_layover_s": 0.0, "min_gap_s": 0.0} | asked
    return checks.issues_of(_resolved(raw), runs or {}, **given)


# --- the model ----------------------------------------------------------------------------------------------


def test_the_stored_form_reads_its_own_data_back_and_sorts_its_parts():
    raw = tram_line()
    whole = model.timetable_of(raw)
    assert (len(whole.trips), len(whole.blocks), len(whole.lines[0].directions[0].stops)) == (220, 11, 24)
    assert model.timetable_of(model.timetable_data(whole)) == whole
    turned = raw | {"trips": raw["trips"][::-1], "blocks": raw["blocks"][::-1]}
    turned["blocks"] = [block | {"trips": block["trips"][::-1]} for block in turned["blocks"]]
    assert model.timetable_of(turned) == whole
    starts = [trip.departure_s for trip in whole.trips if trip.direction == 0]
    assert starts == sorted(starts)


def test_times_equal_to_the_planned_ones_are_stored_as_none_and_others_move_the_departure():
    raw = tram_line()
    offsets = model.planned_offsets(model.timetable_of(raw).lines[0].directions[0])
    assert offsets[1] == model.TripTime(75, 90), "the dwell of the first stop counts nothing"
    assert offsets[-1].arrival_s == offsets[-1].departure_s == duration_s()
    at = clock("6:00")
    times = [
        {"arrival_s": at + stop.arrival_s + 0.2, "departure_s": at + stop.departure_s} for stop in offsets
    ]
    same = trip(901, 0, 0, "W", times=times)
    short = trip(903, 0, 0, "W", times=[None, None, *times[2:]])
    held = {one.number: one for one in model.timetable_of(raw | {"trips": [same, short], "blocks": []}).trips}
    assert (held[901].times, held[901].departure_s) == (None, at)
    assert held[903].times is not None and held[903].departure_s == at + offsets[2].departure_s


def test_the_model_refuses_with_keys():
    good = _shuttle([("a", "0", "6:00")], [{"id": "b", "number": "1", "day_type": "W", "trips": ["a"]}])
    (line,), (one,), (duty,) = good["lines"], good["trips"], good["blocks"]
    cases: list[tuple[dict[str, Any], str]] = [
        ({"name": " "}, "timetable.bad_line"),
        ({"day_types": []}, "timetable.bad_count"),
        ({"day_types": [{"code": "two words"}]}, "timetable.bad_code"),
        ({"day_types": [{"code": "W"}, {"code": "W"}]}, "timetable.twice"),
        ({"lines": [line, line | {"id": "y"}]}, "timetable.twice"),
        ({"lines": [line | {"mode": "boat"}]}, "timetable.bad_mode"),
        ({"lines": [line | {"colour": "red"}]}, "timetable.bad_colour"),
        ({"lines": [line | {"directions": [{"stops": [{"name": "A"}]}]}]}, "timetable.bad_count"),
        ({"trips": [one | {"line_id": "z"}]}, "timetable.trip_without_line"),
        ({"trips": [one | {"direction": 2}]}, "timetable.bad_direction"),
        ({"trips": [one | {"number": -1}]}, "timetable.bad_trip_number"),
        ({"trips": [one | {"day_types": ["S"]}]}, "timetable.unknown_day_type"),
        ({"trips": [one | {"departure_s": 108_001}]}, "timetable.bad_time"),
        ({"trips": [one | {"departure_s": float("nan")}]}, "timetable.not_number"),
        ({"trips": [one | {"times": [[1, 1]]}]}, "timetable.bad_times"),
        ({"trips": [one | {"times": [[1, 1], None, None]}]}, "timetable.trip_too_short"),
        ({"trips": [one] * (model.MAX_TRIPS + 1)}, "timetable.bad_count"),
        ({"trips": [one, one]}, "timetable.twice"),
        ({"blocks": [duty | {"trips": ["gone"]}]}, "timetable.unknown_trip"),
        ({"blocks": [duty | {"trips": ["a", "a"]}]}, "timetable.twice"),
        ({"blocks": [duty | {"day_type": "S"}]}, "timetable.unknown_day_type"),
    ]
    for change, key in cases:
        with pytest.raises(MessageError) as refused:
            model.timetable_of(good | change)
        assert refused.value.key == key, change


# --- the duties ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("trips", "layover", "vehicles"),
    [
        # there and back three times, ten minutes each way with five at the end: one vehicle does it all
        ([("a", "0", "6:00"), ("b", "1", "6:15"), ("c", "0", "6:30"), ("d", "1", "6:45")], 300, 1),
        # the same trips when ten minutes are asked at the end: only d can follow another trip, a, whose
        # vehicle is free at C from 6:20 on; so a and d share one, and b and c need one each
        ([("a", "0", "6:00"), ("b", "1", "6:15"), ("c", "0", "6:30"), ("d", "1", "6:45")], 600, 3),
        # two leave each end at once, and again at 6:20: the two that arrive at each end cover the second pair
        (
            [("a", "0", "6:00"), ("b", "0", "6:01"), ("c", "1", "6:00"), ("d", "1", "6:01")]
            + [("e", "0", "6:20"), ("f", "0", "6:21"), ("g", "1", "6:20"), ("h", "1", "6:21")],
            300,
            4,
        ),
    ],
)
def test_the_duties_are_the_fewest_on_cases_counted_by_hand(trips, layover, vehicles):
    resolved = _resolved(_shuttle(trips))
    found = chains(resolved, resolved.on_day("W"), layover)
    assert len(found) == vehicles
    assert sorted(one.id for vehicle in found for one in vehicle) == sorted(name for name, *_ in trips)


def test_the_vehicle_that_came_first_leaves_first_and_trainsets_do_not_mix():
    raw = _shuttle([("a", "0", "6:00"), ("b", "0", "6:05"), ("c", "1", "6:30"), ("d", "1", "6:35")])
    resolved = _resolved(raw)
    assert [[one.id for one in held] for held in chains(resolved, resolved.on_day("W"), 0)] == [
        ["a", "c"],
        ["b", "d"],
    ]
    raw["trips"][0]["trainset_id"] = "long"
    raw["trips"][3]["trainset_id"] = "long"
    resolved = _resolved(raw)
    assert [[one.id for one in held] for held in chains(resolved, resolved.on_day("W"), 0)] == [
        ["a", "d"],
        ["b", "c"],
    ]


# --- the checks ---------------------------------------------------------------------------------------------


def test_a_clean_timetable_has_no_issue_and_its_summary():
    whole = Resolved(model.timetable_of(tram_line()))
    assert checks.issues_of(whole, {}, LAYOVER_S, 60.0) == []
    work, rest = checks.summary_of(whole, {}, LAYOVER_S)
    assert (work.trips, work.vehicles, work.blocks) == (140, 7, 7)
    assert (rest.trips, rest.vehicles, rest.blocks) == (80, 4, 4)
    assert work.kilometres == pytest.approx(140 * 23 * 0.4)
    turn = duration_s() + LAYOVER_S
    assert work.vehicle_hours == pytest.approx(7 * (20 * turn + 900) / 3600)


def test_the_check_finds_each_fault_of_a_duty():
    def duty(*trips: str, **more: Any) -> list[dict[str, Any]]:
        return [{"id": "b", "number": "7", "day_type": "W", "trips": list(trips)} | more]

    cases = [
        ([("a", "0", "6:00"), ("b", "1", "6:08")], duty("a", "b"), "duty_overlap", {"seconds": 120}),
        ([("a", "0", "6:00"), ("b", "0", "6:30")], duty("a", "b"), "duty_does_not_join", {"end": "C"}),
        ([("a", "0", "6:00"), ("b", "1", "6:12")], duty("a", "b"), "layover_short", {"seconds": 120}),
        ([("a", "0", "6:00"), ("b", "1", "6:20")], duty("a"), "trip_without_duty", {"number": 2}),
        ([("a", "0", "6:00")], duty("a", pull_out_s=clock("6:01")), "depot_out_late", {"duty": "7"}),
        ([("a", "0", "6:00")], duty("a", pull_in_s=clock("6:09")), "depot_in_early", {"duty": "7"}),
        ([("a", "0", "6:00")], [], "no_duties", {"count": 1}),
        (
            [("a", "0", "6:00")],
            duty("a") + [duty("a")[0] | {"id": "c", "number": "8"}],
            "trip_in_two_duties",
            {"first": "7", "second": "8"},
        ),
    ]
    for trips, blocks, key, args in cases:
        (issue,) = _issues(_shuttle(trips, blocks), min_layover_s=180.0)
        assert issue.key == f"timetable.{key}"
        assert args.items() <= issue.args.items(), issue.args


def test_the_check_finds_a_wrong_time_a_number_twice_and_close_vehicles():
    raw = _shuttle([("a", "0", "6:00")])
    at = clock("6:00")
    wrong = [
        ([[at, at], [at + 60, at + 30], [at + 90, at + 90]], "arrival_after_departure"),
        ([[at, at], [at - 60, at + 30], [at + 90, at + 90]], "time_goes_back"),
    ]
    for times, key in wrong:
        raw["trips"][0]["times"] = times
        issue = _issues(raw)[0]
        assert (issue.key, issue.trip_id, issue.stop_index) == (f"timetable.{key}", "a", 1)
        assert issue.severity == "error"
    raw = _shuttle([("a", "0", "6:00"), ("b", "0", "6:00")])
    raw["trips"][1]["number"] = 1
    issues = _issues(raw, min_gap_s=60.0)
    assert [issue.key for issue in issues[:1]] == ["timetable.number_twice"]
    close = [issue for issue in issues if issue.key == "timetable.vehicles_close"]
    assert [issue.args["stop"] for issue in close] == ["A", "C"] and close[0].severity == "note"


def _calls() -> list[checks.RunStop]:
    """A run A, B, C whose legs take 280 s and 310 s, with 20 s at B."""
    return [
        checks.RunStop(0.0, 30.0, 40.0, "A"),
        checks.RunStop(500.0, 320.0, 340.0, "B"),
        checks.RunStop(1200.0, 650.0, 660.0, "C"),
    ]


def test_the_check_finds_a_trip_faster_than_its_run_and_measures_a_passed_stop():
    raw = _shuttle([("a", "0", "6:00")])
    (issue,) = [one for one in _issues(raw, {("x", 0): _calls()}) if one.severity == "warning"]
    assert (issue.key, issue.stop_index, issue.args["seconds"]) == ("timetable.faster_than_run", 2, 10.0)
    at = clock("6:00")
    # past B the run needs 610 s less the 20 s it stands there: 590 s are enough, 585 s are 5 s too few
    for arrival, short in ((590, None), (585, 5.0)):
        raw["trips"][0]["times"] = [[at, at], None, [at + arrival, at + arrival]]
        found = [one for one in _issues(raw, {("x", 0): _calls()}) if one.severity == "warning"]
        assert [one.args["seconds"] for one in found] == ([] if short is None else [short])


def test_the_length_of_a_trip_is_its_runs_then_its_stations_then_unknown():
    raw = _shuttle([("a", "0", "6:00"), ("b", "1", "6:20")])
    (day,) = checks.summary_of(_resolved(raw), {("x", 0): _calls()}, 0.0)
    assert (day.kilometres, day.trips_without_length) == (pytest.approx(1.2), 1)
    for stop, station in zip(raw["lines"][0]["directions"][1]["stops"], (900.0, 400.0, 0.0), strict=True):
        stop["station"] = station
    (day,) = checks.summary_of(_resolved(raw), {("x", 0): _calls()}, 0.0)
    assert (day.kilometres, day.trips_without_length) == (pytest.approx(2.1), 0)


# --- the commands -------------------------------------------------------------------------------------------


def test_the_commands_change_the_document_and_the_reads_do_not():
    specs = {spec.name: spec.mutates for spec in METHODS if spec.name.startswith("timetable.")}
    assert specs == METHODS_OF_TIMETABLES


async def _line(tmp_path: Any) -> tuple[Any, str, list[str]]:
    wire, _design, runs = await _wire(tmp_path)
    return wire, (await wire.ok("timetable.set", {"timetable": tram_line()}))["id"], runs


async def test_set_edit_and_delete_undo_and_redo_byte_for_byte_and_survive_a_reopen(tmp_path):
    wire, _design, _runs = await _wire(tmp_path)
    made = (await _undone(wire, "timetable.set", {"timetable": tram_line()}))["id"]
    got = (await wire.ok("timetable.get", {"id": made}))["timetable"]
    revision = wire.project.revision
    await wire.ok("timetable.set", {"id": made, "timetable": got})
    assert wire.project.revision == revision, "the same timetable again makes no history entry"

    put = got["trips"][0] | {"departure_s": clock("4:35"), "note": "later"}
    added = {"line_id": "line-1", "number": 9001, "day_types": ["W"], "departure_s": clock("25:10")}
    reply = await _undone(
        wire, "timetable.edit", {"id": made, "put_trips": [put, added], "drop_trips": [got["trips"][3]["id"]]}
    )
    assert reply["trip_ids"][0] == put["id"] and len(reply["trip_ids"][1]) == 36
    after = (await wire.ok("timetable.get", {"id": made}))["timetable"]
    held = {one["id"]: one for one in after["trips"]}
    assert held[put["id"]]["departure_s"] == clock("4:35") and held[reply["trip_ids"][1]]["number"] == 9001
    assert got["trips"][3]["id"] not in held, "the dropped trip is gone"
    assert all(got["trips"][3]["id"] not in block["trips"] for block in after["blocks"]), "and left its duty"

    (entry,) = (await wire.ok("timetable.list"))["timetables"]
    assert (entry["name"], entry["trips"], entry["blocks"]) == ("Harbour line", 220, 11)
    path, rows = str(tmp_path / "again.coypub"), _state(wire)
    await wire.ok("project.save", {"path": path})
    await wire.ok("project.open", {"path": path})
    assert _state(wire) == rows
    assert (await wire.ok("timetable.get", {"id": made}))["timetable"] == after
    await _undone(wire, "timetable.delete", {"id": made})
    assert (await wire.ok("timetable.list"))["timetables"] == []


async def test_a_line_that_goes_takes_its_trips_and_an_edit_that_fails_changes_nothing(tmp_path):
    wire, made, _runs = await _line(tmp_path)
    before = _state(wire)
    got = (await wire.ok("timetable.get", {"id": made}))["timetable"]
    short = got["lines"][0] | {
        "directions": [
            part | {"stops": part["stops"][:-1] if at == 0 else part["stops"]}
            for at, part in enumerate(got["lines"][0]["directions"])
        ]
    }
    timed = got["trips"][0] | {
        "times": [{"arrival_s": 20_000 + 90 * at, "departure_s": 20_000 + 90 * at} for at in range(24)]
    }
    refused = [
        ({"put_trips": [got["trips"][0] | {"line_id": "gone"}]}, "timetable.trip_without_line"),
        ({"drop_trips": ["gone"]}, "timetable.nothing_to_drop"),
        ({"drop_blocks": ["gone"]}, "timetable.nothing_to_drop"),
        ({"lines": [short], "put_trips": [timed]}, "timetable.bad_times"),
        ({"day_types": [{"code": "W"}]}, "timetable.unknown_day_type"),
        ({"name": ""}, "timetable.bad_line"),
    ]
    for change, key in refused:
        assert (await _refusal(wire, "timetable.edit", {"id": made} | change)).key == key
    assert _state(wire) == before
    for method in ("timetable.get", "timetable.delete", "timetable.check", "timetable.edit"):
        assert (await _refusal(wire, method, {"id": "gone"})).key == "timetable.unknown"
    await _undone(wire, "timetable.edit", {"id": made, "lines": []})
    after = (await wire.ok("timetable.get", {"id": made}))["timetable"]
    assert after["trips"] == [] and all(block["trips"] == [] for block in after["blocks"])


async def test_an_edit_of_one_cell_is_quick(tmp_path):
    wire, made, _runs = await _line(tmp_path)
    (first, *_rest) = (await wire.ok("timetable.get", {"id": made}))["timetable"]["trips"]
    spent = []
    for minute in range(20):
        put = first | {"departure_s": clock("4:00") + 60 * minute}
        with measuring():
            start = time.perf_counter()
            await wire.ok("timetable.edit", {"id": made, "put_trips": [put]})
            spent.append((time.perf_counter() - start) * 1000)
    assert_within_budget(spent, 100.0, "one cell of a timetable")


async def test_generated_trips_and_made_duties_are_not_stored_until_they_are_put(tmp_path):
    wire, made, _runs = await _line(tmp_path)
    ask = {"id": made, "line_id": "line-1", "direction": 1, "day_types": ["S", "W"], "number_from": 5002}
    window = {"first_s": clock("7:00"), "last_s": clock("8:05"), "headway_s": 600}
    before = _state(wire)
    trips = (await wire.ok("timetable.generate", ask | window))["trips"]
    assert [one["departure_s"] for one in trips] == [clock(f"7:{at}0") for at in range(6)] + [clock("8:00")]
    assert [one["number"] for one in trips] == list(range(5002, 5016, 2))
    assert trips[0]["day_types"] == ["W", "S"] and trips[0]["times"] is None
    for change, key in (
        ({"headway_s": 5}, "timetable.bad_headway"),
        ({"last_s": clock("6:00")}, "timetable.last_before_first"),
        ({"number_step": 0}, "timetable.bad_numbers"),
        ({"day_types": []}, "timetable.no_day_type"),
        ({"line_id": "gone"}, "timetable.unknown_line"),
        ({"direction": 2}, "timetable.no_direction"),
    ):
        assert (await _refusal(wire, "timetable.generate", ask | window | change)).key == key
    ask = {"id": made, "day_type": "W", "min_layover_s": LAYOVER_S}
    proposal = await wire.ok("timetable.make_blocks", ask)
    assert _state(wire) == before, "neither method stores anything"
    assert len(proposal["blocks"]) == 7 and len(proposal["replaces"]) == 7
    await wire.ok(
        "timetable.edit",
        {"id": made, "put_blocks": proposal["blocks"], "drop_blocks": proposal["replaces"]},
    )
    for method in ("timetable.make_blocks", "timetable.check"):
        assert (await _refusal(wire, method, ask | {"min_layover_s": -1.0})).key == "timetable.bad_least"
    checked = await wire.ok("timetable.check", {"id": made, "min_layover_s": LAYOVER_S})
    assert (checked["issues"], checked["issue_count"]) == ([], 0)
    assert [(day["vehicles"], day["blocks"]) for day in checked["summary"]] == [(7, 7), (4, 4)]


# --- the runs -----------------------------------------------------------------------------------------------


async def _with_run(tmp_path: Any) -> tuple[Any, str, str, list[dict[str, Any]]]:
    """A timetable whose one direction is filled from the Kralupy project's first imported run."""
    wire, _design, runs = await _wire(tmp_path)
    times = await wire.ok("timetable.running_times", {"run_id": runs[0]})
    line = {"id": "k", "number": "092", "directions": [{"stops": times["stops"], "run": times["run"]}]}
    table = {"name": "Local", "day_types": [{"code": "W"}], "lines": [line]}
    made = (await wire.ok("timetable.set", {"timetable": table}))["id"]
    return wire, made, runs[0], times["stops"]


async def test_running_times_fill_a_line_that_is_not_faster_than_its_run(tmp_path):
    wire, made, run_id, calls = await _with_run(tmp_path)
    run = await wire.ok("run.get", {"run_id": run_id})
    assert [stop["name"] for stop in calls] == [stop["name"] for stop in run["stops"]]
    assert calls[0]["run_s"] == 0.0 and all(stop["run_s"] == int(stop["run_s"]) for stop in calls)
    clock_s = 0.0
    for call, stop in zip(calls[1:], run["stops"][1:], strict=True):
        clock_s += call["run_s"]
        assert 0.0 <= clock_s - (stop["arrive_s"] - run["stops"][0]["depart_s"]) < 1.0
        clock_s += call["dwell_s"]
    ask = {"id": made, "line_id": "k", "day_types": ["W"], "first_s": 25_200, "last_s": 28_800}
    trips = (await wire.ok("timetable.generate", ask | {"headway_s": 1200}))["trips"]
    await wire.ok("timetable.edit", {"id": made, "put_trips": trips})
    checked = await wire.ok("timetable.check", {"id": made})
    assert [issue["key"] for issue in checked["issues"]] == ["timetable.no_duties"]
    length = abs(calls[-1]["station"] - calls[0]["station"]) / 1000
    assert checked["summary"][0]["kilometres"] == pytest.approx(4 * length)
    got = (await wire.ok("timetable.get", {"id": made}))["timetable"]
    assert got["lines"][0]["directions"][0]["run"]["run_id"] == run_id
    faster = [
        {"arrival_s": time["arrival_s"] - 60 * at, "departure_s": time["departure_s"] - 60 * at}
        for at, time in enumerate(_planned(got["lines"][0]["directions"][0]["stops"], 25_200))
    ]
    await wire.ok("timetable.edit", {"id": made, "put_trips": [trips[0] | {"times": faster}]})
    found = (await wire.ok("timetable.check", {"id": made}))["issues"][0]
    assert found["key"] == "timetable.faster_than_run" and 59.0 <= found["args"]["seconds"] <= 61.0
    assert found["trip_id"] == trips[0]["id"] and "faster" in found["message"]


def _planned(line_stops: list[dict[str, Any]], departure_s: float) -> list[dict[str, float]]:
    """The planned times as the wire's text defines them."""
    times, clock_s = [], departure_s
    for at, stop in enumerate(line_stops):
        arrival = departure_s if at == 0 else clock_s + stop["run_s"]
        inner = 0 < at < len(line_stops) - 1
        clock_s = arrival + (stop["dwell_s"] if inner else 0.0)
        times.append({"arrival_s": arrival, "departure_s": clock_s})
    return times


def test_a_run_that_starts_beside_its_first_stop_is_matched_by_station():
    station = np.linspace(100.0, 1300.0, 1201)
    run = normalise_run(station, (station - 100.0) / 10.0, np.full(1201, 10.0), np.zeros(1201))
    run = replace(run, stops=(Stop(700.0, 0.0, "B"),))
    calls = timetable_views.calls_of(run)
    assert (calls[0].station, calls[-1].station, calls[-1].arrival_s) == (100.0, 1300.0, 120.0)


async def test_a_plan_of_a_window_has_a_train_for_each_of_its_trips(tmp_path):
    wire, made, run_id, calls = await _with_run(tmp_path)
    ask = {"id": made, "line_id": "k", "day_types": ["W"], "first_s": clock("6:00"), "last_s": clock("9:00")}
    trips = (await wire.ok("timetable.generate", ask | {"headway_s": 600}))["trips"]
    extra = trips[0] | {"id": "extra", "number": 999, "departure_s": clock("7:03")}
    whole = _planned(calls, clock("7:33"))
    part = extra | {"id": "part", "number": 997, "times": [None, *whole[1:]]}
    await wire.ok("timetable.edit", {"id": made, "put_trips": [*trips, extra, part]})
    window = {"id": made, "day_type": "W", "from_s": clock("7:00"), "to_s": clock("8:00")}
    plan = await _undone_plan(wire, window)
    assert (plan["trains"], plan["services"]) == (7, 2), "7:00 to 7:50 every ten minutes, and 7:03"
    assert (plan["part_only"], plan["without_run"]) == (["part"], []), "it has a run, but not all of it"
    run = await wire.ok("run.get", {"run_id": run_id})
    assert plan["start_s"] == pytest.approx(clock("7:00") - run["stops"][0]["depart_s"])
    (entry,) = (await wire.ok("run_plan.list"))["plans"]
    first = entry["plan"]["services"][0]
    assert (first["departure_s"], first["repeat_s"], first["trains"]) == (0.0, 600.0, 6)
    assert entry["runs"][0]["run_id"] == run_id and entry["plan"]["name"] == "Local W 7:00–8:00"
    again = await wire.ok("timetable.to_plan", window | {"plan_id": plan["plan_id"], "to_s": clock("7:30")})
    assert again["plan_id"] == plan["plan_id"] and again["trains"] == 4
    (entry,) = (await wire.ok("run_plan.list"))["plans"]
    assert entry["plan"]["name"] == "Local W 7:00–7:30", "the name says the window it holds now"
    assert (await _plan_named(wire, plan["plan_id"], "Morning", window))["plan"]["name"] == "Morning"
    short = window | {"from_s": clock("7:31"), "to_s": clock("7:39")}
    assert (await _refusal(wire, "timetable.to_plan", short)).key == "timetable.only_parts"
    refused = await _refusal(wire, "timetable.to_plan", window | {"to_s": clock("7:00")})
    assert refused.key == "timetable.bad_window"
    late = window | {"from_s": clock("20:00"), "to_s": clock("21:00")}
    assert (await _refusal(wire, "timetable.to_plan", late)).key == "timetable.nothing_to_play"


async def _plan_named(wire: Any, plan_id: str, name: str, window: dict[str, Any]) -> dict[str, Any]:
    """The plan of another window once a person gave it a name."""
    (entry,) = (await wire.ok("run_plan.list"))["plans"]
    await wire.ok("run_plan.set", {"id": plan_id, "plan": entry["plan"] | {"name": name}})
    await wire.ok("timetable.to_plan", window | {"plan_id": plan_id})
    (entry,) = (await wire.ok("run_plan.list"))["plans"]
    return entry


async def _undone_plan(wire: Any, params: dict[str, Any]) -> dict[str, Any]:
    before = _state(wire)
    reply = await wire.ok("timetable.to_plan", params)
    await wire.ok("history.undo")
    assert _state(wire) == before
    await wire.ok("history.redo")
    return reply


async def test_a_timetable_keeps_its_runs_when_they_are_gone_and_moves_with_a_variant(tmp_path):
    wire, design_id, runs = await _wire(tmp_path)
    await wire.ok("kinematics.compute", {"alignment_id": design_id, "tiers": ["I100"], "directions": [1]})
    computed = next(run for run in (await wire.ok("run.list"))["runs"] if run["origin"] == "computed")
    times = await wire.ok("timetable.running_times", {"run_id": computed["run_id"]})
    line = {"id": "d", "number": "1", "directions": [{"stops": stops(), "run": times["run"]}]}
    table = {"name": "On a design", "day_types": [{"code": "W"}], "lines": [line]}
    made = (await wire.ok("timetable.set", {"timetable": table}))["id"]
    assert not any(run["stale"] for run in (await wire.ok("run.list"))["runs"]), "no input of the engines"
    copy = (await wire.ok("variant.create", {"name": "Copy"}))["id"]
    await wire.ok("variant.activate", {"id": copy})
    moved = (await wire.ok("timetable.get", {"id": copy_id(copy, made)}))["timetable"]
    run = moved["lines"][0]["directions"][0]["run"]
    assert (run["alignment_id"], run["run_id"]) == (copy_id(copy, design_id), None)
    # the run waits for a compute, and the table that holds it can still be stored
    await wire.ok("timetable.edit", {"id": copy_id(copy, made), "lines": moved["lines"], "name": "Still"})
    moved["lines"][0]["directions"][0]["run"] = times["run"] | {"run_id": "gone"}
    refused = await _refusal(wire, "timetable.edit", {"id": copy_id(copy, made), "lines": moved["lines"]})
    assert refused.key == "run_plan.unknown_run"


def test_departures_become_the_fewest_repeated_services():
    assert repeated([0, 5, 15, 25, 35]) == [(0, 5, 2), (15, 10, 3)]
    assert repeated([0, 180, 600, 780, 1200, 1380]) == [(0, 600, 3), (180, 600, 3)]
    assert repeated([600, 0, 1200, 1500]) == [(0, 600, 3), (1500, None, 1)]
    assert repeated([7, 7]) == [(7, None, 1), (7, None, 1)]
    assert repeated([]) == []


def test_a_time_at_the_end_of_a_trip_has_no_dwell():
    """The stand at the first stop served and at the last is the turnaround's: equal trips store equally."""
    raw = tram_line()
    (first, *_rest) = raw["trips"]
    planned = model.timetable_of(raw)
    offsets = model.planned_offsets(planned.lines[0].directions[0])
    times = [[one.arrival_s, one.departure_s] for one in model.planned_times(offsets, first["departure_s"])]
    first["times"] = [
        {"arrival_s": arrive - (30 if at == 0 else 0), "departure_s": leave + (30 if at == 23 else 0)}
        for at, (arrive, leave) in enumerate(times)
    ]
    assert model.timetable_of(raw) == planned
