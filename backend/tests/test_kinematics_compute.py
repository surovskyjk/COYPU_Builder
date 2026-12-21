"""T-170 Part B2: `kinematics.compute` and `speeds.get`, the shared engines as a service of the session.

A compute reads its inputs at one revision, runs the engines in a child process as a job, and publishes the
runs in `run.list` and `run.get` with `origin` "computed" and the revision, and the tiers in `speeds.get`. It
is derived data: nothing is journalled, the project stays clean, the session keeps it by the hash of its
inputs, and a newer revision marks it stale until a new compute finishes.

Most tests run a short synthetic corridor. The Kralupy archive is computed once per module, for the timing and
for the archive's own inputs, and the original Kralupy file once, against the B1 pins.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import multiprocessing
import time
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from websockets.asyncio.client import connect

from coypu_io_coypu.archive import read_coypu
from coypu_io_coypu.catalogue.vehicles import Catalogue
from coypu_io_coypu.engine_adapter import NOT_COYPU_COMPARABLE_WARNING
from coypu_io_coypu.engine_job import EngineRequest, EngineResult, compute
from coypu_kinematics.speeds import CANT_DESIGN_TIERS, CantSpeedResult, TierSpeeds
from coypu_kinematics.table import bake_run_table
from coypu_kinematics.vehicle import TractionBand, VehicleDynamics
from coypu_protocol.discovery import pid_alive
from coypu_protocol.messages import JOB_METHODS, METHODS, ErrorCode
from coypu_server import app as app_module
from coypu_server import computed_runs
from coypu_server.app import serve
from coypu_server.session import ComputedSet
from engine_fixtures import (
    KRALUPY_DIR,
    VEHICLE_A,
    VEHICLE_B,
    as_landxml,
    clothoid_corridor,
    coypu_style_rows,
)
from test_document_edits import Wire
from test_job_cancel import _ok, _reply, _send

KRALUPY_XML = KRALUPY_DIR / "kralupy_neratovice_092.xml"
KRALUPY_COYPU = KRALUPY_DIR / "kralupy_neratovice_092.coypu"
PINS = json.loads((Path(__file__).parent / "fixtures" / "engines" / "kralupy_pins.json").read_text("utf-8"))
HELLO = {"client": "pytest", "client_version": "0"}
SERVICE_BUDGET_S = 0.5
CANCEL_WITHIN_S = 1.0


def _sha256(values: np.ndarray) -> str:
    return hashlib.sha256(np.ascontiguousarray(values, dtype=np.float64).tobytes()).hexdigest()


async def _synthetic_wire(tmp_path: Path, vehicles=(VEHICLE_A, VEHICLE_B)) -> tuple[Wire, str, list[str]]:
    """A project with the synthetic clothoid corridor and one trainset per COYPU-style vehicle, whose rows the
    session keeps as an archive import would."""
    path = tmp_path / "corridor.xml"
    path.write_bytes(as_landxml(clothoid_corridor()))
    wire = Wire()
    await wire.ok("project.new", {"crs": "EPSG:5514"})
    imported = await wire.ok("import.landxml", {"path": str(path)})
    alignment_id = imported["alignments"][0]["alignment_id"]
    trainset_ids = []
    for raw in vehicles:
        trainset = await wire.ok("trainset.create", {"spec_key": "generic_bemu", "name": raw["name"]})
        wire.project.engine_sources.vehicle_rows[trainset["trainset_id"]] = coypu_style_rows(raw)
        trainset_ids.append(trainset["trainset_id"])
    return wire, alignment_id, trainset_ids


@pytest.fixture(scope="module")
def kralupy_compute():
    """The Kralupy archive imported, then computed once on the I150 tier, as the client's Compute runs asks:
    the wire, the reply and the seconds the request took."""

    async def run() -> tuple[Wire, dict[str, Any], float]:
        wire = Wire()
        await wire.ok("project.new", {})
        await wire.ok("import.coypu", {"path": str(KRALUPY_COYPU)})
        alignment_id = (await wire.ok("project.get"))["alignments"][0]["alignment_id"]
        wire.before = (await wire.ok("project.get"), await wire.ok("history.list"))
        started = time.perf_counter()
        reply = await wire.ok("kinematics.compute", {"alignment_id": alignment_id, "job_id": "k-1"})
        return wire, reply, time.perf_counter() - started

    return asyncio.run(run())


# --- the protocol -------------------------------------------------------------------------------------------


def test_compute_is_a_job_that_changes_no_document_and_speeds_get_is_a_read():
    specs = {spec.name: spec for spec in METHODS}
    assert "kinematics.compute" in JOB_METHODS
    assert not specs["kinematics.compute"].mutates
    assert {ErrorCode.CANCELLED, ErrorCode.DEADLINE} <= set(specs["kinematics.compute"].errors)
    assert not specs["speeds.get"].mutates
    assert [blob.name for blob in specs["speeds.get"].blobs] == [
        "station",
        "speed",
        "cant",
        "cant_deficiency",
    ]


# --- acceptance 6, computing: Kralupy, its own inputs, and the time it takes --------------------------------


def test_kralupy_computes_from_the_archives_own_inputs(kralupy_compute):
    wire, reply, _elapsed = kralupy_compute
    assert reply["settings"] == "archive"
    assert reply["cached"] is False
    assert [tier["tier"] for tier in reply["tiers"]] == list(CANT_DESIGN_TIERS)
    assert all(tier["converged"] for tier in reply["tiers"])
    # both archive vehicles are certified for 150 mm, so each runs I150 in both directions, on the
    # archive's active pattern; a run's name is its vehicle's, and its tier and pattern are its own (T-255)
    assert sorted(
        (run["name"], run["tier"], run["pattern"], run["direction"]) for run in reply["runs"]
    ) == sorted(
        [
            ("DMU BR 650 (CD 840)", "I150", "Os", 1),
            ("DMU BR 650 (CD 840)", "I150", "Os", -1),
            ("Generic BEMU", "I150", "Os", 1),
            ("Generic BEMU", "I150", "Os", -1),
        ]
    )
    archive = read_coypu(KRALUPY_COYPU)
    text = next(text for name, text in archive.raw_assets.items() if name.endswith(".xml"))
    expected = compute(
        EngineRequest(
            landxml_text=text.encode("utf-8"),
            vehicles=(archive.vehicle_rows(0), archive.vehicle_rows(1)),
            stops=archive.train_stop_rows(),
            settings=archive.settings,
            tiers=("I150",),
        )
    )
    computed = wire.project.computed.current[reply["alignment_id"]]
    for got, want in zip(computed.result.speeds.tiers, expected.speeds.tiers, strict=True):
        assert got.speed_ms.tobytes() == want.speed_ms.tobytes(), got.tier
        assert got.cant_deficiency_mm.tobytes() == want.cant_deficiency_mm.tobytes(), got.tier
    for got, want in zip(computed.result.runs, expected.runs, strict=True):
        assert got.time_s.tobytes() == want.time_s.tobytes(), got.name


def test_kralupy_returns_within_the_child_and_the_engines_own_time_plus_half_a_second(kralupy_compute):
    """Acceptance 6: the service adds at most 0.5 s to the child. The child's own cost, its start-up and the
    transfer of the result, is `child_s - engine_s`, reported here; the architect's call of a child process
    (contract 6) brings it."""
    _wire, reply, elapsed = kralupy_compute
    service_s = elapsed - reply["child_s"]
    child_cost_s = reply["child_s"] - reply["engine_s"]
    print(
        f"\nKralupy compute: {elapsed:.2f} s in all, engines {reply['engine_s']:.2f} s, child "
        f"{reply['child_s']:.2f} s (start-up and transfer {child_cost_s:.2f} s), service {service_s:.3f} s"
    )
    assert reply["engine_s"] > 0.0
    assert service_s <= SERVICE_BUDGET_S


def test_the_compute_reply_carries_the_revision_it_read_and_changes_no_document(kralupy_compute):
    """Derived data (ADR 0013 §4): the compute journals nothing and changes neither the revision nor the
    unsaved state of the project."""
    wire, reply, _elapsed = kralupy_compute
    project_before, history_before = wire.before
    assert reply["revision"] == reply["started_revision"] == wire.project.revision
    assert all(run["revision"] == reply["revision"] for run in reply["runs"])
    project_after = asyncio.run(wire.ok("project.get"))
    assert (project_after["dirty"], project_after["revision"]) == (
        project_before["dirty"],
        project_before["revision"],
    )
    assert asyncio.run(wire.ok("history.list")) == history_before


# --- acceptance 6, reading ----------------------------------------------------------------------------------


def test_run_list_serves_the_imported_runs_then_the_computed_ones(kralupy_compute):
    wire, reply, _elapsed = kralupy_compute
    listed = asyncio.run(wire.ok("run.list"))["runs"]
    origins = [run["origin"] for run in listed]
    assert origins == ["imported"] * 2 + ["computed"] * 4
    computed = [run for run in listed if run["origin"] == "computed"]
    assert computed == reply["runs"]
    assert all(run["stale"] is False and run["trainset_id"] for run in computed)
    assert all(run["revision"] is None for run in listed if run["origin"] == "imported")


def test_run_get_serves_a_computed_run_as_an_imported_one_is_served(kralupy_compute):
    wire, reply, _elapsed = kralupy_compute
    for summary in reply["runs"]:
        got, blobs, _events = asyncio.run(wire.call("run.get", {"run_id": summary["run_id"], "dt": 0.1}))
        assert got.type == "res", got.error
        run, _computed = computed_runs.computed_run(wire.project, summary["run_id"])
        table = bake_run_table(run, dt=0.1)
        assert blobs["station"].tobytes() == table.station.astype(np.float32).tobytes()
        assert blobs["speed"].tobytes() == table.speed.astype(np.float32).tobytes()
        assert blobs["f_traction"].tobytes() == table.f_traction.astype(np.float32).tobytes()
        assert (got.result["origin"], got.result["revision"], got.result["stale"]) == (
            "computed",
            reply["revision"],
            False,
        )
        assert got.result["row_count"] == len(table)
    imported = asyncio.run(wire.ok("run.list"))["runs"][0]
    got = asyncio.run(wire.ok("run.get", {"run_id": imported["run_id"]}))
    assert (got["origin"], got["revision"]) == ("imported", None)


def test_speeds_get_serves_every_tier_as_float32(kralupy_compute):
    wire, reply, _elapsed = kralupy_compute
    got, blobs, _events = asyncio.run(wire.call("speeds.get", {"alignment_id": reply["alignment_id"]}))
    assert got.type == "res", got.error
    assert got.result["tiers"] == reply["tiers"]
    assert (got.result["revision"], got.result["stale"], got.result["mode"]) == (
        reply["revision"],
        False,
        "design",
    )
    tiers = wire.project.computed.current[reply["alignment_id"]].result.speeds.tiers
    for summary, tier in zip(got.result["tiers"], tiers, strict=True):
        part = slice(summary["offset"], summary["offset"] + summary["count"])
        assert blobs["station"][part].tobytes() == tier.station_m.astype(np.float32).tobytes()
        assert blobs["speed"][part].tobytes() == tier.speed_ms.astype(np.float32).tobytes()
        assert blobs["cant"][part].tobytes() == tier.cant_mm.astype(np.float32).tobytes()
        assert (
            blobs["cant_deficiency"][part].tobytes() == tier.cant_deficiency_mm.astype(np.float32).tobytes()
        )
    assert all(blob.dtype == np.float32 for blob in blobs.values())
    assert sum(summary["count"] for summary in got.result["tiers"]) == len(blobs["speed"])


async def test_speeds_get_before_any_compute_is_not_found_with_its_key(tmp_path):
    wire, alignment_id, _ids = await _synthetic_wire(tmp_path)
    reply, _blobs, _events = await wire.call("speeds.get", {"alignment_id": alignment_id})
    assert (reply.type, reply.error.code, reply.error.key) == (
        "err",
        ErrorCode.NOT_FOUND,
        "speeds.not_computed",
    )


# --- the inputs (contract 2 and 3) --------------------------------------------------------------------------


async def test_an_imported_file_computes_from_its_own_text_and_matches_the_b1_pins(tmp_path):
    """The original Kralupy file, imported, computes from the bytes the import read with COYPU's default
    settings, so its cant design is the one B1 pinned for the original file."""
    wire, _alignment_id, _ids = await _synthetic_wire(tmp_path, vehicles=(VEHICLE_A,))
    imported = await wire.ok("import.landxml", {"path": str(KRALUPY_XML)})
    alignment_id = imported["alignments"][0]["alignment_id"]
    assert wire.project.engine_sources.texts[alignment_id].text == KRALUPY_XML.read_bytes()
    reply = await wire.ok("kinematics.compute", {"alignment_id": alignment_id, "tiers": ["I150"]})
    assert reply["settings"] == "defaults"
    pins = PINS["sources"]["original"]["design"]
    result = wire.project.computed.current[alignment_id].result
    for tier in result.speeds.tiers:
        assert tier.converged, tier.tier
        assert tier.iteration_count == pins["tiers"][tier.tier]["iterationCount"]
        assert _sha256(tier.cant_deficiency_mm) == pins["tiers"][tier.tier]["cDefSha256"], tier.tier
        assert _sha256(tier.cant_mm) == pins["cantPossibleSha256"]


async def test_an_alignment_without_its_source_text_computes_from_the_writers_text(tmp_path, monkeypatch):
    """Contract 2's other branch: the text is `write_landxml` of the alignment. Here the corridor's kept text
    is dropped, and the compute reads the text the writer gives, bit for bit."""
    wire, alignment_id, _ids = await _synthetic_wire(tmp_path, vehicles=(VEHICLE_A,))
    seen: list[bytes] = []
    real = computed_runs.run_engines

    def spy(request):
        seen.append(request.landxml_text)
        return real(request)

    monkeypatch.setattr(computed_runs, "run_engines", spy)
    await wire.ok("kinematics.compute", {"alignment_id": alignment_id, "tiers": ["I150"]})
    del wire.project.engine_sources.texts[alignment_id]
    await wire.ok("kinematics.compute", {"alignment_id": alignment_id, "tiers": ["I150"]})
    from coypu_io_landxml.writer import write_landxml

    written = write_landxml([wire.project.alignments[alignment_id].alignment], wire.project.crs)
    assert seen == [(tmp_path / "corridor.xml").read_bytes(), written]


async def test_the_stops_are_the_archives_km_while_they_are_its_own_else_metres_over_1000(tmp_path):
    wire, alignment_id, _ids = await _synthetic_wire(tmp_path)
    project = wire.project
    km_rows = ((0.5, 30.0, "A"),)
    project.stops = (computed_runs.Stop(500.0000000000001, 30.0, "A"),)
    project.engine_sources.stop_rows = km_rows
    project.engine_sources.stops = project.stops
    params = computed_runs.KinematicsComputeParams(alignment_id=alignment_id)
    assert computed_runs.compute_inputs(project, params).request.stops == km_rows
    project.stops = (computed_runs.Stop(1234.5, 20.0, "B"),)
    assert computed_runs.compute_inputs(project, params).request.stops == ((1.2345, 20.0, "B"),)


async def test_a_builder_catalogue_vehicle_computes_and_its_runs_are_not_coypu_comparable(
    tmp_path, monkeypatch
):
    """Contract 3 and 5: a trainset with no COYPU rows runs on its catalogue vehicle through `rows_from_spec`,
    and each of its runs carries the warning with its key. The shipped catalogue has no dynamics, so the test
    gives its vehicle some."""
    wire, alignment_id, _ids = await _synthetic_wire(tmp_path, vehicles=())
    catalogue = Catalogue()
    spec = computed_runs._catalogue()["generic_bemu"]
    dynamics = VehicleDynamics(
        mass_t=120.0,
        rotating_mass_factor=1.08,
        max_speed_ms=120.0 / 3.6,
        brake_decel_ms2=0.6,
        davis_a=1.5,
        davis_b=0.01,
        davis_c=0.0004,
        traction_bands=(TractionBand(0.0, 120.0 / 3.6, 100.0, 0.0, 0.0),),
    )
    catalogue[spec.key] = replace(spec, dynamics=dynamics)
    monkeypatch.setattr(computed_runs, "_catalogue_singleton", catalogue)
    await wire.ok("trainset.create", {"spec_key": "generic_bemu"})
    reply = await wire.ok("kinematics.compute", {"alignment_id": alignment_id, "tiers": ["I150"]})
    assert len(reply["runs"]) == 2
    for run in reply["runs"]:
        assert NOT_COYPU_COMPARABLE_WARNING in run["warnings"]
        assert "run.not_coypu_comparable" in [ref["key"] for ref in run["warning_refs"]]


async def test_a_vehicle_that_cannot_run_is_left_out_with_a_keyed_warning_and_none_is_e_empty(tmp_path):
    wire, alignment_id, ids = await _synthetic_wire(tmp_path, vehicles=(VEHICLE_A,))
    await wire.ok("trainset.create", {"spec_key": "tram_generic"})  # the shipped catalogue has no dynamics
    reply = await wire.ok("kinematics.compute", {"alignment_id": alignment_id, "tiers": ["I150"]})
    assert [ref["key"] for ref in reply["warning_refs"]] == ["kinematics.vehicle_unusable"]
    assert {run["trainset_id"] for run in reply["runs"]} == set(ids)
    del wire.project.engine_sources.vehicle_rows[ids[0]]
    got, _blobs, _events = await wire.call("kinematics.compute", {"alignment_id": alignment_id})
    assert (got.error.code, got.error.key) == (ErrorCode.EMPTY, "kinematics.no_vehicles")


async def test_vehicle_ids_choose_the_trainsets_and_an_unknown_one_is_not_found(tmp_path):
    wire, alignment_id, ids = await _synthetic_wire(tmp_path)
    reply = await wire.ok(
        "kinematics.compute", {"alignment_id": alignment_id, "vehicle_ids": [ids[1]], "tiers": ["I130"]}
    )
    assert {run["trainset_id"] for run in reply["runs"]} == {ids[1]}
    assert {(run["name"], run["tier"]) for run in reply["runs"]} == {("Gate Vehicle B", "I130")}
    message = await wire.refused(
        "kinematics.compute", {"alignment_id": alignment_id, "vehicle_ids": ["nope"]}, ErrorCode.NOT_FOUND
    )
    assert message == "unknown vehicle_id 'nope'"


async def test_a_vehicle_below_a_tiers_ceiling_gets_no_run_for_it(tmp_path):
    wire, alignment_id, ids = await _synthetic_wire(tmp_path)
    reply = await wire.ok("kinematics.compute", {"alignment_id": alignment_id, "tiers": ["I150"]})
    assert {run["trainset_id"] for run in reply["runs"]} == {ids[0]}  # vehicle B is certified for 130 mm


@pytest.mark.parametrize(
    ("params", "expected"),
    [
        ({"mode": "fast"}, "mode must be one of design, asBuilt, not 'fast'"),
        ({"tiers": ["I200"]}, "unknown speed tier 'I200'; expected one of I100, I130, I150, K"),
    ],
)
async def test_a_bad_mode_or_tier_is_refused(tmp_path, params, expected):
    wire, alignment_id, _ids = await _synthetic_wire(tmp_path)
    assert await wire.refused("kinematics.compute", {"alignment_id": alignment_id, **params}) == expected


async def test_an_unknown_alignment_is_not_found(tmp_path):
    wire, _alignment_id, _ids = await _synthetic_wire(tmp_path)
    message = await wire.refused("kinematics.compute", {"alignment_id": "nope"}, ErrorCode.NOT_FOUND)
    assert message == "unknown alignment_id 'nope'"


async def test_a_design_computes_from_its_evaluated_alignment(tmp_path):
    wire, _alignment_id, _ids = await _synthetic_wire(tmp_path, vehicles=(VEHICLE_A,))
    imported = await wire.ok("import.landxml", {"path": str(KRALUPY_XML)})
    derived = await wire.ok("design.derive", {"alignment_id": imported["alignments"][0]["alignment_id"]})
    assert derived["stored"] is True, derived["report"]
    design_id = derived["design_id"]
    reply = await wire.ok("kinematics.compute", {"alignment_id": design_id, "tiers": ["I150"]})
    assert reply["alignment_id"] == design_id
    assert reply["runs"] and all(run["alignment_id"] == design_id for run in reply["runs"])


# --- the cache ----------------------------------------------------------------------------------------------


async def test_the_same_inputs_are_served_from_the_cache_without_running_the_engines(tmp_path, monkeypatch):
    wire, alignment_id, _ids = await _synthetic_wire(tmp_path)
    first = await wire.ok("kinematics.compute", {"alignment_id": alignment_id, "tiers": ["I150"]})

    def no_engines(_request):
        raise AssertionError("the engines ran for inputs the session holds")

    monkeypatch.setattr(computed_runs, "run_engines", no_engines)
    second = await wire.ok("kinematics.compute", {"alignment_id": alignment_id, "tiers": ["I150"]})
    assert (second["cached"], second["engine_s"], second["child_s"]) == (True, 0.0, 0.0)
    assert [run["run_id"] for run in second["runs"]] == [run["run_id"] for run in first["runs"]]
    monkeypatch.undo()
    third = await wire.ok("kinematics.compute", {"alignment_id": alignment_id, "tiers": ["I130"]})
    assert third["cached"] is False
    assert {run["run_id"] for run in third["runs"]}.isdisjoint(run["run_id"] for run in first["runs"])


def test_the_cache_keeps_the_newest_results_up_to_its_size():
    from coypu_server.session import COMPUTED_RESULTS, ComputedRuns

    cache = ComputedRuns()
    result = _result(converged=True)
    for index in range(COMPUTED_RESULTS + 2):
        cache.keep(f"k{index}", result)
    assert list(cache.results) == [f"k{index}" for index in range(2, COMPUTED_RESULTS + 2)]
    assert cache.cached("k2") is result
    assert list(cache.results)[-1] == "k2"


# --- acceptance 6, stale ------------------------------------------------------------------------------------


async def _stale_flags(wire: Wire, alignment_id: str) -> tuple[list[bool], bool, bool]:
    listed = [run for run in (await wire.ok("run.list"))["runs"] if run["origin"] == "computed"]
    got = await wire.ok("run.get", {"run_id": listed[0]["run_id"]})
    speeds = await wire.ok("speeds.get", {"alignment_id": alignment_id})
    return [run["stale"] for run in listed], got["stale"], speeds["stale"]


async def test_a_later_edit_marks_the_computed_results_stale_until_a_new_compute_and_again_after(tmp_path):
    wire, alignment_id, _ids = await _synthetic_wire(tmp_path)
    first = await wire.ok("kinematics.compute", {"alignment_id": alignment_id, "tiers": ["I150"]})
    assert await _stale_flags(wire, alignment_id) == ([False, False], False, False)
    await wire.ok("alignment.update", {"alignment_id": alignment_id, "name": "renamed"})
    assert await _stale_flags(wire, alignment_id) == ([True, True], True, True)
    second = await wire.ok("kinematics.compute", {"alignment_id": alignment_id, "tiers": ["I150"]})
    assert second["revision"] > first["revision"]
    assert await _stale_flags(wire, alignment_id) == ([False, False], False, False)
    await wire.ok("alignment.update", {"alignment_id": alignment_id, "name": "renamed again"})
    assert await _stale_flags(wire, alignment_id) == ([True, True], True, True)


async def test_an_undo_and_a_redo_mark_them_stale_too(tmp_path):
    wire, alignment_id, _ids = await _synthetic_wire(tmp_path)
    await wire.ok("alignment.update", {"alignment_id": alignment_id, "name": "renamed"})
    await wire.ok("kinematics.compute", {"alignment_id": alignment_id, "tiers": ["I150"]})
    await wire.ok("history.undo")
    assert (await _stale_flags(wire, alignment_id))[0] == [True, True]


# --- T-200 item 3: a compute replaces the earlier computed runs of its trainsets and directions -------------


async def _imported_run(wire: Wire, alignment_id: str, tmp_path: Path) -> str:
    """A short run imported from a CSV onto the alignment: an imported run, which no compute replaces."""
    path = tmp_path / "imported_run.csv"
    rows = [
        "stationM,timeS,speedMs,accelMs2,forceTracKN,forceBrakeKN,forceResKN",
        "0.0,0.0,10.0,0.0,,,",
        "100.0,10.0,10.0,0.0,,,",
        "200.0,20.0,10.0,0.0,,,",
    ]
    path.write_bytes(("\n".join(rows) + "\n").encode("utf-8"))
    imported = await wire.ok("import.kinematics", {"path": str(path), "alignment_id": alignment_id})
    return imported["runs"][0]["run_id"]


async def _listed(wire: Wire) -> tuple[list[str], dict[str, bool]]:
    """The imported run ids, and each computed run's id with its stale flag."""
    runs = (await wire.ok("run.list"))["runs"]
    imported = [run["run_id"] for run in runs if run["origin"] == "imported"]
    return imported, {run["run_id"]: run["stale"] for run in runs if run["origin"] == "computed"}


async def test_a_second_compute_replaces_the_first_and_one_undo_serves_the_first_again(tmp_path):
    """Acceptance 3: two computes, with an edit between them, leave one current set of computed runs; one undo
    serves the first set again, current, and a redo the second. The imported run stays through all of it.
    The second is of another tier, so it does not replace the first's runs (T-255): they stay, stale, while
    the document is at the second's position, and the second's are stale at the first's."""
    wire, alignment_id, _ids = await _synthetic_wire(tmp_path)
    imported = await _imported_run(wire, alignment_id, tmp_path)
    first = await wire.ok("kinematics.compute", {"alignment_id": alignment_id, "tiers": ["I150"]})
    first_ids = {run["run_id"]: False for run in first["runs"]}
    assert await _listed(wire) == ([imported], first_ids)
    await wire.ok("alignment.update", {"alignment_id": alignment_id, "name": "renamed"})
    second = await wire.ok("kinematics.compute", {"alignment_id": alignment_id, "tiers": ["I130"]})
    second_ids = {run["run_id"]: False for run in second["runs"]}
    assert first_ids.keys().isdisjoint(second_ids)
    assert await _listed(wire) == ([imported], {**dict.fromkeys(first_ids, True), **second_ids})
    await wire.ok("history.undo")
    assert await _listed(wire) == ([imported], {**first_ids, **dict.fromkeys(second_ids, True)})
    speeds = await wire.ok("speeds.get", {"alignment_id": alignment_id})
    assert (speeds["tiers"], speeds["stale"]) == (first["tiers"], False)
    got = await wire.ok("run.get", {"run_id": next(iter(first_ids))})
    assert (got["stale"], got["revision"]) == (False, first["revision"])
    await wire.ok("history.redo")
    assert await _listed(wire) == ([imported], {**dict.fromkeys(first_ids, True), **second_ids})
    await wire.ok("alignment.update", {"alignment_id": alignment_id, "name": "renamed again"})
    assert await _listed(wire) == ([imported], dict.fromkeys([*first_ids, *second_ids], True))


async def test_a_compute_replaces_only_its_own_trainsets_runs_at_one_history_position(tmp_path):
    """The runs of a trainset that a compute was not for stay, and so do the runs of its trainset on another
    tier (T-255); the runs with its trainset, direction, tier and pattern are replaced."""
    wire, alignment_id, (a, b) = await _synthetic_wire(tmp_path)

    async def compute(trainset_id: str, tier: str, **more: Any) -> set[str]:
        params = {"alignment_id": alignment_id, "vehicle_ids": [trainset_id], "tiers": [tier], **more}
        return {run["run_id"] for run in (await wire.ok("kinematics.compute", params))["runs"]}

    a_150 = await compute(a, "I150")
    b_130 = await compute(b, "I130")
    assert set((await _listed(wire))[1]) == a_150 | b_130
    a_130 = await compute(a, "I130")
    listed = (await _listed(wire))[1]
    assert set(listed) == a_150 | b_130 | a_130 and not any(listed.values())
    # other stops are another compute of the same five, so its runs replace a's I150 runs
    a_150_again = await compute(a, "I150", stops=[{"station_m": 500.0, "dwell_s": 30.0, "name": "Halt"}])
    assert a_150_again.isdisjoint(a_150)
    listed = (await _listed(wire))[1]
    assert set(listed) == b_130 | a_130 | a_150_again and not any(listed.values())
    summaries = {run["run_id"]: run for run in (await wire.ok("run.list"))["runs"]}
    assert sorted((summaries[i]["trainset_id"], summaries[i]["direction"]) for i in a_130) == sorted(
        [(a, 1), (a, -1)]
    )
    assert len(wire.project.computed.sets) == 3  # the first compute had no run left, so it went


def _result(*, converged: bool) -> EngineResult:
    stations = np.array([0.0, 10.0])
    tiers = tuple(
        TierSpeeds(
            tier, stations, np.array([20.0, 20.0]), np.zeros(2), np.zeros(2), converged or tier != "K", 7
        )
        for tier in CANT_DESIGN_TIERS
    )
    return EngineResult(speeds=CantSpeedResult(mode="design", tiers=tiers), runs=())


def test_a_result_computed_for_an_older_revision_never_replaces_a_newer_one():
    from coypu_server.session import ComputedRuns

    cache = ComputedRuns()
    newer = ComputedSet("a", "k2", 5, _result(converged=True), (), (), "defaults")
    older = ComputedSet("a", "k1", 4, _result(converged=True), (), (), "defaults")
    assert cache.publish(newer)
    assert not cache.publish(older)
    assert cache.current["a"] is newer


# --- contract 5: the unconverged warning --------------------------------------------------------------------


def test_an_unconverged_tier_has_a_keyed_warning_that_names_it_and_its_iterations():
    refs = computed_runs.speed_refs(_result(converged=False))
    assert [(ref.key, ref.args) for ref in refs] == [("speeds.unconverged", {"tier": "K", "iterations": 7})]
    assert "tier K" in refs[0].message and "7 iterations" in refs[0].message
    assert computed_runs.speed_refs(_result(converged=True)) == ()


async def test_speeds_get_carries_the_unconverged_warning_beside_the_tiers(tmp_path):
    wire, alignment_id, _ids = await _synthetic_wire(tmp_path)
    project = wire.project
    position = computed_runs.position_of(project)
    computed = ComputedSet(alignment_id, "k", project.revision, _result(converged=False), (), (), "defaults")
    assert project.computed.publish(replace(computed, position=position))
    got = await wire.ok("speeds.get", {"alignment_id": alignment_id})
    assert [tier["converged"] for tier in got["tiers"]] == [True, True, True, False]
    assert [ref["key"] for ref in got["warning_refs"]] == ["speeds.unconverged"]
    assert got["warnings"] == [ref["message"] for ref in got["warning_refs"]]


# --- contract 6: a cancel kills the child and discards the result -------------------------------------------


@pytest.fixture
async def server_url():
    srv = await serve(host="127.0.0.1", port=0, allow_no_token=True)
    try:
        yield f"ws://127.0.0.1:{srv.sockets[0].getsockname()[1]}"
    finally:
        srv.close()
        await srv.wait_closed()


def _job_children() -> list:
    from coypu_io_mesh import repair

    worker = repair.worker_pid()
    return [child for child in multiprocessing.active_children() if child.pid != worker]


async def test_job_cancel_kills_the_engines_child_within_1_s_and_publishes_nothing(server_url):
    async with connect(server_url) as ws:
        await _ok(ws, "hello", "session.hello", HELLO)
        await _ok(ws, "new", "project.new", {})
        await _ok(ws, "import", "import.coypu", {"path": str(KRALUPY_COYPU)})
        alignment_id = (await _ok(ws, "get", "project.get"))["alignments"][0]["alignment_id"]
        await _send(ws, "compute", "kinematics.compute", {"alignment_id": alignment_id, "job_id": "c-1"})
        async with asyncio.timeout(60.0):
            while not _job_children():
                await asyncio.sleep(0.02)
        [child] = _job_children()
        await asyncio.sleep(0.5)
        assert child.is_alive()
        start = time.perf_counter()
        await _send(ws, "cancel", "job.cancel", {"job_id": "c-1"})
        cancel = await _reply(ws, "cancel")
        computed = await _reply(ws, "compute")
        replied_s = time.perf_counter() - start
        while pid_alive(child.pid) and time.perf_counter() - start < CANCEL_WITHIN_S + 5.0:
            await asyncio.sleep(0.01)
        gone_s = time.perf_counter() - start
        listed = await _ok(ws, "list", "run.list")
        await _send(ws, "speeds", "speeds.get", {"alignment_id": alignment_id})
        speeds = await _reply(ws, "speeds")
    print(f"\ncompute cancel: reply in {replied_s * 1000:.0f} ms, child gone in {gone_s * 1000:.0f} ms")
    assert cancel.type == "res" and cancel.result == {"cancelled": True}
    assert (computed.type, computed.error.code) == ("err", ErrorCode.CANCELLED)
    assert (computed.error.key, computed.error.args) == (
        app_module.CANCELLED_KEY,
        {"method": "kinematics.compute"},
    )
    assert replied_s < CANCEL_WITHIN_S
    assert gone_s < CANCEL_WITHIN_S
    assert _job_children() == []
    assert [run["origin"] for run in listed["runs"]] == ["imported", "imported"]
    assert (speeds.type, speeds.error.code) == ("err", ErrorCode.NOT_FOUND)


async def _phases(wire: Wire, alignment_id: str, clock=None) -> list[tuple[str, int, int | None]]:
    from coypu_server import session as session_module

    phases: list[tuple[str, int, int | None]] = []
    job = session_module.Job("p-1", object(), "kinematics.compute", session_module.CancelToken(600.0, "t"))
    job.notify = lambda phase, done, total: phases.append((phase, done, total))
    if clock is not None:
        job.clock = clock
    reset = session_module.set_current_job(job)
    try:
        await computed_runs.compute(
            wire.session,
            wire.project,
            computed_runs.KinematicsComputeParams(alignment_id=alignment_id, tiers=("I150",)),
            _offload_inline,
        )
    finally:
        session_module.reset_current_job(reset)
    return phases


async def test_a_compute_reports_computing_as_its_first_progress_and_it_is_never_held_back(tmp_path):
    """The first progress is "computing" 0 of 1, as the engines start. With the job's own throttle (at most
    one progress per interval) it is the one the client sees, so the client can say that the engines run;
    with reports 10 s apart none is dropped and the compute ends with 1 of 1."""
    wire, alignment_id, _ids = await _synthetic_wire(tmp_path, vehicles=(VEHICLE_A,))
    assert (await _phases(wire, alignment_id))[0] == ("computing", 0, 1)
    wire.project.computed.results.clear()
    spaced = await _phases(wire, alignment_id, iter(range(0, 1000, 10)).__next__)
    assert spaced == [("computing", 0, 1), ("computing", 1, 1)]


async def _offload_inline(_session, fn, *args):
    return fn(*args)


async def test_a_cancel_that_arrives_as_the_engines_return_discards_their_result(tmp_path):
    """Contract 6: the engines' result that comes back after its job was cancelled is neither kept in the
    cache nor published, and the compute ends with `Cancelled`."""
    from coypu_kernel.cancel import Cancelled
    from coypu_server import session as session_module

    wire, alignment_id, _ids = await _synthetic_wire(tmp_path, vehicles=(VEHICLE_A,))
    job = session_module.Job("c-late", object(), "kinematics.compute", session_module.CancelToken(600.0, "t"))

    async def engines_then_cancel(_session, _fn, *_args):
        job.token.cancel()  # the cancel lands while the engines' reply is on its way
        return _result(converged=True), 0.1

    reset = session_module.set_current_job(job)
    try:
        with pytest.raises(Cancelled):
            await computed_runs.compute(
                wire.session,
                wire.project,
                computed_runs.KinematicsComputeParams(alignment_id=alignment_id, tiers=("I150",)),
                engines_then_cancel,
            )
    finally:
        session_module.reset_current_job(reset)
    assert wire.project.computed.results == {}
    assert wire.project.computed.current == {}
