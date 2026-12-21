"""T-255: newer COYPU archives. An archive opens without saved runs, every archive vehicle is a trainset with
its rows, `kinematics.compute` takes the directions, the stopping pattern and the published line speed, a
computed run is identified by its alignment, trainset, direction, tier and pattern, and `coypu.scenarios`
lists the archive's scenario matrix beside the computed runs.

Every archive here is synthesised at test time from the repository's Kralupy fixture by rewriting its
`project.json`; the published line speed and the scenario matrix are synthetic. COYPU's own times come from
the runs the fixture saved, which COYPU computed.
"""

from __future__ import annotations

import copy
import json
import zipfile
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from coypu_engines import vehicle_engine
from coypu_io_coypu.archive import read_coypu
from coypu_io_coypu.engine_adapter import (
    OWN_PROFILE_WARNING_PREFIX,
    build_data_storage,
    run_cant_design,
)
from coypu_io_coypu.engine_defaults import default_settings
from coypu_io_coypu.vehicles import GENERIC_SPEC_KEY
from coypu_protocol.messages import ErrorCode, KinematicsComputeParams
from coypu_server import computed_runs
from engine_fixtures import VEHICLE_A, VEHICLE_B, coypu_style_rows
from test_document_edits import Wire
from test_kinematics_compute import _synthetic_wire

FIXTURES = Path(__file__).parent / "fixtures"
KRALUPY_COYPU = FIXTURES / "kralupy" / "kralupy_neratovice_092.coypu"
VEHICLE_NAMES = ("DMU BR 650 (CD 840)", "Generic BEMU")
RUN_PREFIXES = (
    "kinematicsStationM",
    "kinematicsTimeS",
    "kinematicsSpeedM",
    "kinematicsAcceleration",
    "kinematicsForceTractionKN",
    "kinematicsForceBrakingKN",
    "kinematicsForceResistanceKN",
    "kinematicsDwellTimesS",
)
STOP_MATCH_TOLERANCE_M = 2.0  # COYPU's batch_metrics.STOP_MATCH_TOLERANCE_M
ORIGIN_DEST_WITHIN_S = 0.5

# A synthetic published line speed: stations in km, speeds in km/h, as COYPU keeps them in `stopsData`
PUBLISHED_STATIONS_KM = [0.0, 0.6, 0.6, 2.5]
PUBLISHED_SPEEDS_KMH = [70.0, 70.0, 90.0, 90.0]


def _empty_array() -> dict[str, Any]:
    return {"__ndarray__": True, "dtype": "float64", "values": []}


def _fixture() -> tuple[dict[str, Any], dict[str, bytes]]:
    with zipfile.ZipFile(KRALUPY_COYPU) as source:
        payload = json.loads(source.read("project.json"))
        assets = {name: source.read(name) for name in source.namelist() if name != "project.json"}
    return payload, assets


def _stop_records(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """The fixture's trainStops as format 2 stop records: every stop in Os, the first, the third and the last
    in Sp, the first and the last in Ex."""
    rows = payload["stopsData"]["trainStops"]
    last = len(rows) - 1
    return [
        {
            "stopId": f"s{index + 1}",
            "stopName": name,
            "stationingKm": km,
            "dwellTimeS": dwell,
            "stopInOs": True,
            "stopInSp": index in (0, 2, last),
            "stopInEx": index in (0, last),
        }
        for index, (km, dwell, name) in enumerate(rows)
    ]


def make_archive(
    tmp_path: Path,
    *,
    runs: str = "saved",
    records: bool = False,
    matrix: list[dict[str, Any]] | None = None,
    published: bool = False,
    rename: dict[int, str] | None = None,
    legacy: bool = False,
    name: str = "archive.coypu",
) -> Path:
    """The Kralupy fixture rewritten. `runs`: "saved" as the fixture, "absent" (no run arrays), "empty" (empty
    arrays), "missing" (vehicle 0's time array absent) or "short" (vehicle 0's speed shorter than its
    stations). `records` gives it format 2 stop records, `matrix` a scenario matrix, `published` a published
    line speed, `rename` new vehicle names by index, and `legacy` COYPU's one vehicle on the settings' own
    keys."""
    payload, assets = _fixture()
    storage = payload["calculationCache"]["dataStorage"]
    count = int(storage["num_vehicles"])
    if runs in ("absent", "empty"):
        for prefix in RUN_PREFIXES:
            for index in range(count):
                if runs == "absent":
                    storage.pop(f"{prefix}_{index}", None)
                else:
                    storage[f"{prefix}_{index}"] = _empty_array()
    elif runs == "missing":
        storage.pop("kinematicsTimeS_0")
    elif runs == "short":
        storage["kinematicsSpeedM_0"]["values"] = storage["kinematicsSpeedM_0"]["values"][:-5]
    if records:
        payload["formatVersion"] = 2
        payload["stopsData"]["stopRecords"] = _stop_records(payload)
        payload["stopsData"]["activeStopPattern"] = "Os"
    if matrix is not None:
        storage["scenarioMatrix"] = {"cells": matrix}
    if published:
        payload["stopsData"]["stationSpeedLimits"] = list(PUBLISHED_STATIONS_KM)
        payload["stopsData"]["speedLimits"] = list(PUBLISHED_SPEEDS_KMH)
    settings = payload["vehicleConfiguration"]["settingsData"]
    for index, new_name in (rename or {}).items():
        settings["vehicles"][index]["trainParam"][0][0] = new_name
    if legacy:
        first = settings.pop("vehicles")[0]
        settings.update(first)
        storage["num_vehicles"] = 1
    target = tmp_path / name
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as out:
        out.writestr("project.json", json.dumps(payload, ensure_ascii=False))
        for asset, data in assets.items():
            out.writestr(asset, data)
    return target


async def _imported(path: Path) -> tuple[Wire, dict[str, Any], str]:
    wire = Wire()
    await wire.ok("project.new", {})
    result = await wire.ok("import.coypu", {"path": str(path)})
    return wire, result, result["alignments"][0]["alignment_id"]


def _keyed(refs: list[dict[str, Any]], key: str) -> list[dict[str, Any]]:
    return [ref for ref in refs if ref["key"] == key]


# --- acceptance 1: an archive without saved runs opens ------------------------------------------------------


@pytest.mark.parametrize("runs", ["absent", "empty"])
async def test_an_archive_without_runs_imports_its_alignment_stops_vehicles_and_one_warning(tmp_path, runs):
    """Kills the mutant "the import refuses an archive without runs"."""
    wire, result, _alignment_id = await _imported(make_archive(tmp_path, runs=runs))
    assert len(result["alignments"]) == 1
    assert [stop["name"] for stop in result["stops"]][0] == "Neratovice" and len(result["stops"]) == 6
    assert [trainset["name"] for trainset in result["trainsets"]] == list(VEHICLE_NAMES)
    assert result["runs"] == []
    [ref] = _keyed(result["warning_refs"], "coypu.runs_not_saved")
    assert ref["args"] == {"vehicles": ", ".join(VEHICLE_NAMES)}
    assert ref["message"] in result["warnings"]
    assert len(result["warnings"]) == len(result["warning_refs"])
    assert (await wire.ok("run.list"))["runs"] == []


async def test_an_archive_with_its_runs_has_no_runs_not_saved_warning(tmp_path):
    _wire, result, _alignment_id = await _imported(make_archive(tmp_path))
    assert len(result["runs"]) == 2
    assert _keyed(result["warning_refs"], "coypu.runs_not_saved") == []


@pytest.mark.parametrize(
    ("runs", "expected"), [("missing", "missing required arrays"), ("short", "differ in length")]
)
async def test_a_partial_run_refuses_the_archive_as_before(tmp_path, runs, expected):
    wire = Wire()
    await wire.ok("project.new", {})
    message = await wire.refused("import.coypu", {"path": str(make_archive(tmp_path, runs=runs))})
    assert expected in message
    assert (await wire.ok("project.get"))["alignments"] == []


# --- acceptance 2: every archive vehicle is a trainset with its rows ----------------------------------------


async def test_every_archive_vehicle_is_a_trainset_with_its_rows_and_its_index(tmp_path):
    path = make_archive(tmp_path, runs="absent")
    wire, result, _alignment_id = await _imported(path)
    archive = read_coypu(path)
    kept = wire.project.engine_sources
    ids = [trainset["trainset_id"] for trainset in result["trainsets"]]
    assert [kept.vehicle_indices[trainset_id] for trainset_id in ids] == [0, 1]
    for index, trainset_id in enumerate(ids):
        assert kept.vehicle_rows[trainset_id] == archive.vehicle_rows(index)
    # both names match catalogue entries, which give the consists
    assert [wire.project.trainsets[i].spec_key for i in ids] == ["dmu_br650_cd840", "generic_bemu"]


async def test_a_vehicle_no_catalogue_entry_matches_is_a_plain_consist_of_its_length(tmp_path):
    path = make_archive(tmp_path, runs="absent", rename={1: "Synthetic railcar"})
    wire, result, _alignment_id = await _imported(path)
    trainset = wire.project.trainsets[result["trainsets"][1]["trainset_id"]]
    assert (trainset.name, trainset.spec_key, len(trainset.cars)) == (
        "Synthetic railcar",
        GENERIC_SPEC_KEY,
        2,
    )
    assert trainset.length_m == pytest.approx(52.9, abs=1e-9)
    assert result["trainsets"][1]["trainset_id"] in wire.project.engine_sources.vehicle_rows


async def test_a_legacy_archive_of_one_vehicle_on_the_settings_keys_gives_its_trainset(tmp_path):
    wire, result, _alignment_id = await _imported(make_archive(tmp_path, runs="absent", legacy=True))
    assert [trainset["name"] for trainset in result["trainsets"]] == [VEHICLE_NAMES[0]]
    [ref] = _keyed(result["warning_refs"], "coypu.runs_not_saved")
    assert ref["args"] == {"vehicles": VEHICLE_NAMES[0]}
    assert len(wire.project.engine_sources.vehicle_rows) == 1


async def test_a_saved_run_attaches_to_its_vehicles_trainset_and_has_the_archives_tier_and_pattern(tmp_path):
    wire, result, _alignment_id = await _imported(make_archive(tmp_path))
    by_id = {trainset["trainset_id"]: trainset["name"] for trainset in result["trainsets"]}
    assert [by_id[run["trainset_id"]] for run in result["runs"]] == list(VEHICLE_NAMES)
    assert [(run["tier"], run["pattern"]) for run in result["runs"]] == [("I150", "Os"), ("I150", "Os")]
    listed = (await wire.ok("run.list"))["runs"]
    assert [(run["tier"], run["pattern"]) for run in listed] == [("I150", "Os"), ("I150", "Os")]


async def test_a_save_and_a_reopen_keep_the_trainsets_their_rows_indices_and_scenarios(tmp_path):
    path = make_archive(tmp_path, records=True, matrix=_matrix())
    wire, _result, alignment_id = await _imported(path)
    before = copy.deepcopy(wire.project.engine_sources)
    trainsets = {i: (t.name, t.spec_key, t.cars) for i, t in wire.project.trainsets.items()}
    listed = await wire.ok("coypu.scenarios", {"alignment_id": alignment_id})
    target = tmp_path / "saved.coypub"
    await wire.ok("project.save", {"path": str(target)})
    await wire.ok("project.new", {})
    await wire.ok("project.open", {"path": str(target)})
    reopened = wire.project.engine_sources
    assert {i: (t.name, t.spec_key, t.cars) for i, t in wire.project.trainsets.items()} == trainsets
    assert repr(reopened.vehicle_rows) == repr(before.vehicle_rows) and len(reopened.vehicle_rows) == 2
    assert reopened.vehicle_indices == before.vehicle_indices
    assert reopened.run_identities == before.run_identities and len(reopened.run_identities) == 2
    assert reopened.scenarios == before.scenarios and len(reopened.scenarios[alignment_id]) == 4
    assert reopened.settings == before.settings
    assert await wire.ok("coypu.scenarios", {"alignment_id": alignment_id}) == listed


async def test_a_compute_on_an_archive_without_runs_equals_the_compute_on_the_fixture_bit_for_bit(tmp_path):
    computed = []
    for path in (KRALUPY_COYPU, make_archive(tmp_path, runs="absent")):
        wire, _result, alignment_id = await _imported(path)
        reply = await wire.ok("kinematics.compute", {"alignment_id": alignment_id})
        assert len(reply["runs"]) == 4
        computed.append(wire.project.computed.current[alignment_id])
    original, unsaved = computed
    assert len(unsaved.result.runs) == len(original.result.runs) == 4
    for got, want in zip(unsaved.result.runs, original.result.runs, strict=True):
        assert (got.name, got.direction) == (want.name, want.direction)
        assert got.time_s.tobytes() == want.time_s.tobytes()
        assert got.station_m.tobytes() == want.station_m.tobytes()
        assert got.speed_ms.tobytes() == want.speed_ms.tobytes()


# --- acceptance 3: the compute's choices and a run's identity -----------------------------------------------


async def _listed(wire: Wire) -> dict[str, dict[str, Any]]:
    return {run["run_id"]: run for run in (await wire.ok("run.list"))["runs"] if run["origin"] == "computed"}


async def test_two_tiers_both_directions_two_vehicles_make_eight_runs_and_one_tier_replaces_only_its_four(
    tmp_path,
):
    """Kills the mutant "a computed run's identity without its tier"."""
    wire, alignment_id, (a, b) = await _synthetic_wire(tmp_path)
    first = await wire.ok("kinematics.compute", {"alignment_id": alignment_id, "tiers": ["I100", "I130"]})
    assert sorted(
        (run["trainset_id"], run["tier"], run["pattern"], run["direction"]) for run in first["runs"]
    ) == (
        sorted(
            (trainset_id, tier, "Os", direction)
            for trainset_id in (a, b)
            for tier in ("I100", "I130")
            for direction in (1, -1)
        )
    )
    assert set(await _listed(wire)) == {run["run_id"] for run in first["runs"]}
    second = await wire.ok("kinematics.compute", {"alignment_id": alignment_id, "tiers": ["I130"]})
    assert len(second["runs"]) == 4
    kept_i100 = {run["run_id"] for run in first["runs"] if run["tier"] == "I100"}
    listed = await _listed(wire)
    assert set(listed) == kept_i100 | {run["run_id"] for run in second["runs"]}
    assert len(listed) == 8 and not any(run["stale"] for run in listed.values())
    # an edit and its undo serve the same eight again, current
    await wire.ok("alignment.update", {"alignment_id": alignment_id, "name": "renamed"})
    assert all(run["stale"] for run in (await _listed(wire)).values())
    await wire.ok("history.undo")
    again = await _listed(wire)
    assert set(again) == set(listed) and not any(run["stale"] for run in again.values())


async def test_a_not_permitted_pair_gives_no_run_and_a_keyed_warning_naming_it(tmp_path):
    wire, alignment_id, (a, _b) = await _synthetic_wire(tmp_path)
    reply = await wire.ok("kinematics.compute", {"alignment_id": alignment_id, "tiers": ["I130", "I150"]})
    pairs = sorted((run["name"], run["tier"]) for run in reply["runs"])
    assert ("Gate Vehicle B", "I150") not in pairs and ("Gate Vehicle B", "I130") in pairs
    assert {run["trainset_id"] for run in reply["runs"] if run["tier"] == "I150"} == {a}
    [ref] = _keyed(reply["warning_refs"], "kinematics.not_certified")
    assert ref["args"] == {"vehicle": "Gate Vehicle B", "tier": "I150"}
    assert ref["message"] in reply["warnings"]


async def test_a_vehicle_on_its_own_profile_runs_every_tier_and_its_run_says_so(tmp_path):
    own = {**VEHICLE_B, "name": "Own Profile B", "speedLimitPlot": ["unlimited", "unlimited"]}
    wire, alignment_id, (a, b) = await _synthetic_wire(tmp_path, vehicles=(VEHICLE_A, own))
    reply = await wire.ok("kinematics.compute", {"alignment_id": alignment_id, "tiers": ["I100", "I150"]})
    own_runs = [run for run in reply["runs"] if run["trainset_id"] == b]
    assert sorted((run["tier"], run["direction"]) for run in own_runs) == sorted(
        [("I100", 1), ("I100", -1), ("I150", 1), ("I150", -1)]
    )
    for run in own_runs:
        [ref] = _keyed(run["warning_refs"], "kinematics.own_profile")
        assert ref["args"] == {"profile": "unlimited", "tier": run["tier"]}
        assert any(text.startswith(OWN_PROFILE_WARNING_PREFIX) for text in run["warnings"])
    assert all(not run["warnings"] for run in reply["runs"] if run["trainset_id"] == a)
    assert _keyed(reply["warning_refs"], "kinematics.not_certified") == []


async def test_the_directions_choose_the_runs_and_a_bad_choice_is_refused_with_its_key(tmp_path):
    wire, alignment_id, _ids = await _synthetic_wire(tmp_path)
    reply = await wire.ok(
        "kinematics.compute", {"alignment_id": alignment_id, "tiers": ["I100"], "directions": [-1]}
    )
    assert {run["direction"] for run in reply["runs"]} == {-1} and len(reply["runs"]) == 2
    for params, key in (
        ({"directions": [2]}, "kinematics.bad_directions"),
        ({"directions": [1, 1]}, "kinematics.bad_directions"),
        ({"directions": []}, "kinematics.bad_directions"),
        ({"pattern": "Xx"}, "kinematics.bad_pattern"),
        ({"tiers": ["TTP"]}, "kinematics.no_published_speed"),
    ):
        got, _blobs, _events = await wire.call("kinematics.compute", {"alignment_id": alignment_id, **params})
        assert (got.error.code, got.error.key) == (ErrorCode.BAD_PARAMS, key), params


async def test_the_published_line_speed_runs_every_vehicle_as_coypus_rule_runs_it(tmp_path):
    """`TTP` is the published line speed: no cant design ceiling, so vehicle B (130 mm) runs on it too, and
    each run is the engine's run with the vehicle put on COYPU's `stationSpeedLimits` and `speedLimits`."""
    wire, alignment_id, ids = await _synthetic_wire(tmp_path)
    settings = default_settings()
    settings["stationSpeedLimits"] = list(PUBLISHED_STATIONS_KM)
    settings["speedLimits"] = list(PUBLISHED_SPEEDS_KMH)
    wire.project.engine_sources.settings = settings
    reply = await wire.ok("kinematics.compute", {"alignment_id": alignment_id, "tiers": ["TTP"]})
    assert sorted((run["trainset_id"], run["tier"], run["direction"]) for run in reply["runs"]) == sorted(
        (trainset_id, "TTP", direction) for trainset_id in ids for direction in (1, -1)
    )
    scenarios = await wire.ok("coypu.scenarios", {"alignment_id": alignment_id})
    assert scenarios["tiers"][0] == "TTP"
    assert all("TTP" in vehicle["permitted_tiers"] for vehicle in scenarios["vehicles"])

    # COYPU's rule, straight on the engine: runProfileEvaluation with the published pair
    inputs = computed_runs.compute_inputs(
        wire.project, KinematicsComputeParams(alignment_id=alignment_id, tiers=("TTP",), directions=(1,))
    )
    request = inputs.request
    storage = build_data_storage(request.landxml_text, request.vehicles, request.stops, request.settings)
    run_cant_design(storage, "design")
    profile = copy.deepcopy(storage)
    for vehicle in profile["settingsData"]["vehicles"]:
        vehicle["speedLimitPlot"] = ["stationSpeedLimits", "speedLimits"]
    calculator = vehicle_engine.VehicleCalculator(profile)
    calculator.calculateKinematics()
    calculator.speedLimitsToTime()
    computed = wire.project.computed.current[alignment_id]
    forward = {
        computed.trainset_ids[index]: run
        for index, run in enumerate(computed.result.runs)
        if run.direction == 1
    }
    for index, trainset_id in enumerate(ids):
        want = np.asarray(profile[f"kinematicsTimeS_{index}"], dtype=float)
        assert forward[trainset_id].time_s.tobytes() == (want - want[0]).tobytes()
        assert np.max(forward[trainset_id].speed_ms) <= max(PUBLISHED_SPEEDS_KMH) / 3.6 + 1e-9


async def test_a_pattern_takes_its_stops_from_the_archives_records_in_their_stored_order(tmp_path):
    wire, _result, alignment_id = await _imported(make_archive(tmp_path, runs="absent", records=True))
    project = wire.project

    def stops(pattern: str | None) -> tuple:
        params = KinematicsComputeParams(alignment_id=alignment_id, pattern=pattern)
        return computed_runs.compute_inputs(project, params).request.stops

    rows = [tuple(row) for row in _fixture()[0]["stopsData"]["trainStops"]]
    assert stops(None) == stops("Os") == tuple(rows)
    assert stops("Sp") == (rows[0], rows[2], rows[5])
    assert stops("Ex") == (rows[0], rows[5])
    keys = {
        stops_key
        for stops_key in (
            computed_runs.compute_inputs(
                project, KinematicsComputeParams(alignment_id=alignment_id, pattern=p)
            ).key()
            for p in ("Os", "Sp", "Ex")
        )
    }
    assert len(keys) == 3, "another pattern is another cache entry"


# --- acceptance 4: the archive's scenarios ------------------------------------------------------------------


def _cell(index: int, direction: str, **values: Any) -> dict[str, Any]:
    cell = {
        "profileKey": "150",
        "vehicleIndex": index,
        "vehicleName": VEHICLE_NAMES[index],
        "patternKey": "Os",
        "direction": direction,
        "status": "ok",
        "rawTotalRunS": None,
        "rawOriginDestS": None,
        "rawRunningS": None,
        "dwellTotalS": None,
        "originStopId": None,
        "destinationStopId": None,
        "sections": [],
    }
    cell.update(values)
    return cell


def _coypu_times(stations_m, times_s, stops) -> tuple[float, float, str, str]:
    """COYPU's `summarizeCell` on one run: its total, and from the departure at the first reachable stop of
    the pattern to the arrival at the last, the stops ordered by the run's direction (`batch_metrics`)."""
    stations = np.asarray(stations_m, dtype=float)
    times = np.asarray(times_s, dtype=float)
    sign = 1.0 if stations[-1] >= stations[0] else -1.0

    def time_at(km: float) -> float | None:
        index = int(np.argmin(np.abs(stations - km * 1000.0)))
        return None if abs(stations[index] - km * 1000.0) > STOP_MATCH_TOLERANCE_M else float(times[index])

    ordered = sorted(stops, key=lambda stop: sign * float(stop[0]))
    reachable = [stop for stop in ordered if time_at(stop[0]) is not None]
    first, last = reachable[0], reachable[-1]
    departure = time_at(first[0])
    arrival = max(0.0, time_at(last[0]) - float(last[1]))
    return float(times[-1]), arrival - departure, first[3], last[3]


def _matrix(times: dict[tuple[int, str], tuple] | None = None) -> list[dict[str, Any]]:
    cells = []
    for index, direction in ((1, "forward"), (0, "forward"), (0, "reverse"), (1, "reverse")):
        total, between, origin, destination = (times or {}).get((index, direction), (None, None, None, None))
        cells.append(
            _cell(
                index,
                direction,
                rawTotalRunS=total,
                rawOriginDestS=between,
                originStopId=origin,
                destinationStopId=destination,
            )
        )
    return cells


def _coypu_matrix_times() -> dict[tuple[int, str], tuple]:
    """The four cells' COYPU times. Forward: the runs COYPU saved in the fixture. Reverse: COYPU's
    `runProfileEvaluation` on the shared engines (the archive saved no reverse run)."""
    payload, assets = _fixture()
    archive = read_coypu(KRALUPY_COYPU)
    records = _stop_records(payload)
    stops = [(r["stationingKm"], r["dwellTimeS"], r["stopName"], r["stopId"]) for r in records]
    times: dict[tuple[int, str], tuple] = {}
    for index in (0, 1):
        saved = archive.kinematics(index)
        times[(index, "forward")] = _coypu_times(saved["station_m"], saved["time_s"], stops)
    text = next(data for name, data in assets.items() if name.endswith(".xml"))
    storage = build_data_storage(
        text,
        [archive.vehicle_rows(0), archive.vehicle_rows(1)],
        archive.train_stop_rows(),
        archive.settings,
    )
    run_cant_design(storage, "design")
    profile = copy.deepcopy(storage)
    profile["settingsData"]["runReversed"] = True
    for vehicle in profile["settingsData"]["vehicles"]:
        vehicle["runReversed"] = True
        vehicle["speedLimitPlot"] = ["stationSpeed150", "speedLimits150"]
    calculator = vehicle_engine.VehicleCalculator(profile)
    calculator.calculateKinematics()
    calculator.speedLimitsToTime()
    for index in (0, 1):
        times[(index, "reverse")] = _coypu_times(
            profile[f"kinematicsStationM_{index}"], profile[f"kinematicsTimeS_{index}"], stops
        )
    return times


@pytest.fixture(scope="module")
def coypu_matrix_times() -> dict[tuple[int, str], tuple]:
    return _coypu_matrix_times()


async def test_the_archives_scenarios_are_listed_and_after_the_presets_compute_each_names_its_run(
    tmp_path, coypu_matrix_times
):
    path = make_archive(tmp_path, runs="absent", records=True, matrix=_matrix(coypu_matrix_times))
    wire, result, alignment_id = await _imported(path)
    ids = [trainset["trainset_id"] for trainset in result["trainsets"]]
    listed = await wire.ok("coypu.scenarios", {"alignment_id": alignment_id})
    assert [(c["vehicle_index"], c["direction"]) for c in listed["cells"]] == [
        (1, 1),
        (0, 1),
        (0, -1),
        (1, -1),
    ]
    assert [c["trainset_id"] for c in listed["cells"]] == [ids[1], ids[0], ids[0], ids[1]]
    assert all(c["run_id"] is None and (c["tier"], c["pattern"]) == ("I150", "Os") for c in listed["cells"])
    assert (listed["tiers"], listed["patterns"], listed["active_pattern"], listed["design_tier"]) == (
        ["I100", "I130", "I150", "K"],
        ["Os", "Sp", "Ex"],
        "Os",
        "I150",
    )
    assert [(v["source"], v["vehicle_index"]) for v in listed["vehicles"]] == [("archive", 0), ("archive", 1)]
    assert await wire.ok("run.list") == {"runs": []}, "reading the matrix makes no run"

    # the preset: the matrix's vehicles, tiers, pattern and directions
    reply = await wire.ok(
        "kinematics.compute",
        {
            "alignment_id": alignment_id,
            "vehicle_ids": ids,
            "tiers": ["I150"],
            "pattern": "Os",
            "directions": [1, -1],
        },
    )
    assert len(reply["runs"]) == 4
    cells = (await wire.ok("coypu.scenarios", {"alignment_id": alignment_id}))["cells"]
    runs = {run["run_id"]: run for run in reply["runs"]}
    differences = []
    for cell in cells:
        run = runs[cell["run_id"]]
        assert (run["trainset_id"], run["direction"], run["tier"], run["pattern"]) == (
            cell["trainset_id"],
            cell["direction"],
            cell["tier"],
            cell["pattern"],
        )
        difference = cell["origin_dest_s"] - cell["raw_origin_dest_s"]
        differences.append((cell["vehicle_name"], cell["direction"], difference))
        assert abs(difference) <= ORIGIN_DEST_WITHIN_S, cell
        assert abs(cell["total_run_s"] - cell["raw_total_run_s"]) <= ORIGIN_DEST_WITHIN_S, cell
    print(f"T-255 origin-to-destination, Builder less COYPU, s: {differences}")


async def test_an_unknown_alignment_has_no_scenarios_and_a_catalogue_trainset_is_listed_as_one(tmp_path):
    wire, _result, alignment_id = await _imported(make_archive(tmp_path, runs="absent"))
    created = await wire.ok("trainset.create", {"spec_key": "generic_bemu", "name": "From the catalogue"})
    listed = await wire.ok("coypu.scenarios", {"alignment_id": alignment_id})
    assert listed["cells"] == []
    catalogue = next(v for v in listed["vehicles"] if v["trainset_id"] == created["trainset_id"])
    assert (catalogue["source"], catalogue["vehicle_index"]) == ("catalogue", None)
    assert catalogue["permitted_tiers"] == []  # the shipped catalogue has no dynamics, so it cannot run
    got, _blobs, _events = await wire.call("coypu.scenarios", {"alignment_id": "nope"})
    assert (got.error.code, got.error.key) == (ErrorCode.NOT_FOUND, "coypu.scenarios.unknown_alignment")


def test_a_cell_of_an_unknown_tier_or_direction_is_skipped_with_a_warning(tmp_path):
    matrix = _matrix()
    matrix[0]["profileKey"] = "200"
    matrix[1]["direction"] = "sideways"
    archive = read_coypu(make_archive(tmp_path, runs="absent", matrix=matrix))
    assert len(archive.scenario_cells) == 2
    assert any("2 scenario matrix cell(s)" in warning for warning in archive.warnings)


def test_the_published_line_speed_is_kept_in_the_engine_settings_only_when_both_arrays_hold_values(tmp_path):
    with_it = read_coypu(make_archive(tmp_path, runs="absent", published=True, name="with.coypu"))
    assert with_it.engine_settings()["stationSpeedLimits"] == PUBLISHED_STATIONS_KM
    assert with_it.engine_settings()["speedLimits"] == PUBLISHED_SPEEDS_KMH
    without = read_coypu(make_archive(tmp_path, runs="absent", name="without.coypu"))
    assert "stationSpeedLimits" not in without.engine_settings()


async def test_the_published_line_speed_of_an_archive_is_a_tier_every_vehicle_runs(tmp_path):
    wire, _result, alignment_id = await _imported(make_archive(tmp_path, runs="absent", published=True))
    listed = await wire.ok("coypu.scenarios", {"alignment_id": alignment_id})
    assert listed["tiers"] == ["TTP", "I100", "I130", "I150", "K"]
    assert all(v["permitted_tiers"][0] == "TTP" for v in listed["vehicles"])


def test_rows_of_a_vehicle_on_its_own_profile_are_listed_as_permitted_everywhere():
    from coypu_io_coypu.engine_adapter import coypu_vehicle_settings, is_profile_permitted

    own = coypu_vehicle_settings(
        coypu_style_rows({**VEHICLE_B, "speedLimitPlot": ["unlimited", "unlimited"]})
    )
    assert all(is_profile_permitted(tier, own) for tier in ("TTP", "I100", "I130", "I150", "K"))
    certified = coypu_vehicle_settings(coypu_style_rows(VEHICLE_B))
    assert [is_profile_permitted(t, certified) for t in ("TTP", "I100", "I130", "I150", "K")] == [
        True,
        True,
        True,
        False,
        False,
    ]
