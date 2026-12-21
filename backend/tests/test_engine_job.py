"""T-170 Part B2: the shared engines as a job in a child process.

`coypu_io_coypu.engine_job` runs the adapter in a `spawn` child through `coypu_io_gis.jobs.run_job`, which a
cancel kills (contract 6). The reply is a fixed binary form that the parent checks before it builds anything,
so these tests cover the round trip, the refusals of a bad reply, the cancel, and what the child imports.
"""

from __future__ import annotations

import json
import multiprocessing
import struct
import subprocess
import sys
import threading
import time

import numpy as np
import pytest

from coypu_io_coypu import engine_job
from coypu_io_coypu.archive import read_coypu
from coypu_io_coypu.engine_job import (
    ENGINE_JOB_TARGET,
    EngineReplyError,
    EngineRequest,
    compute,
    decode_result,
    encode_result,
    request_tiers,
)
from coypu_io_gis import jobs
from coypu_kernel.cancel import Cancelled, CancelToken
from coypu_kinematics.run import RunDirection
from coypu_kinematics.speeds import CANT_DESIGN_TIERS
from engine_fixtures import (
    KRALUPY_DIR,
    SYNTHETIC_STOPS,
    VEHICLE_A,
    VEHICLE_B,
    as_landxml,
    clothoid_corridor,
    coypu_style_rows,
)

CANCEL_WITHIN_S = 1.0


@pytest.fixture(scope="module")
def synthetic_request() -> EngineRequest:
    return EngineRequest(
        landxml_text=as_landxml(clothoid_corridor()),
        vehicles=(coypu_style_rows(VEHICLE_A), coypu_style_rows(VEHICLE_B)),
        stops=tuple(tuple(row) for row in SYNTHETIC_STOPS),
        tiers=("I130", "I150"),
    )


@pytest.fixture(scope="module")
def synthetic_result(synthetic_request):
    return compute(synthetic_request)


def _assert_same(a, b) -> None:
    """Every value of two results, the arrays bit for bit."""
    assert a.speeds.mode == b.speeds.mode
    assert a.speeds.warnings == b.speeds.warnings
    assert a.warnings == b.warnings
    assert (a.run_tiers, a.not_certified) == (b.run_tiers, b.not_certified)
    for tier_a, tier_b in zip(a.speeds.tiers, b.speeds.tiers, strict=True):
        assert (tier_a.tier, tier_a.converged, tier_a.iteration_count) == (
            tier_b.tier,
            tier_b.converged,
            tier_b.iteration_count,
        )
        for name in engine_job.TIER_ARRAYS:
            assert getattr(tier_a, name).tobytes() == getattr(tier_b, name).tobytes(), (tier_a.tier, name)
    assert len(a.runs) == len(b.runs)
    for run_a, run_b in zip(a.runs, b.runs, strict=True):
        assert (run_a.name, run_a.direction, run_a.vehicle_index, run_a.warnings, run_a.stops) == (
            run_b.name,
            run_b.direction,
            run_b.vehicle_index,
            run_b.warnings,
            run_b.stops,
        )
        for name in (*engine_job.RUN_ARRAYS, *engine_job.RUN_FORCES):
            value_a, value_b = getattr(run_a, name), getattr(run_b, name)
            assert (value_a is None) == (value_b is None), name
            if value_a is not None:
                assert value_a.tobytes() == value_b.tobytes(), (run_a.name, name)


# --- the reply round trip -----------------------------------------------------------------------------------


def test_a_result_round_trips_through_the_reply_bit_for_bit(synthetic_result):
    assert synthetic_result.runs, "the synthetic request must produce runs"
    decoded = decode_result(encode_result(synthetic_result))
    _assert_same(decoded, synthetic_result)
    assert decoded.engine_s == synthetic_result.engine_s


def test_the_runs_cover_the_asked_tiers_both_directions_and_the_gating(synthetic_result):
    names = sorted(
        (run.name, synthetic_result.run_tier(index), int(run.direction))
        for index, run in enumerate(synthetic_result.runs)
    )
    # vehicle A (150 mm) runs I130 and I150; vehicle B (130 mm) runs I130 only, and its I150 pair is named
    assert names == sorted(
        [
            ("Gate Vehicle A", "I130", 1),
            ("Gate Vehicle A", "I130", -1),
            ("Gate Vehicle A", "I150", 1),
            ("Gate Vehicle A", "I150", -1),
            ("Gate Vehicle B", "I130", 1),
            ("Gate Vehicle B", "I130", -1),
        ]
    )
    assert synthetic_result.not_certified == ((1, "I150"),)
    assert [tier.tier for tier in synthetic_result.speeds.tiers] == list(CANT_DESIGN_TIERS)


def test_the_child_gives_the_same_result_as_the_adapter_in_this_process(synthetic_request, synthetic_result):
    payload = jobs.run_job(ENGINE_JOB_TARGET, (synthetic_request,), 600.0, "engines")
    assert type(payload) is bytes
    _assert_same(decode_result(payload), synthetic_result)


def test_a_refusal_of_the_input_stage_comes_back_as_a_value_error_with_its_sentence():
    request = EngineRequest(landxml_text=b"<LandXML/>", vehicles=(coypu_style_rows(VEHICLE_A),))
    with pytest.raises(ValueError, match="no Alignment element"):
        jobs.run_job(ENGINE_JOB_TARGET, (request,), 600.0, "engines")


# --- a malformed reply is refused ---------------------------------------------------------------------------


def _split(payload: bytes) -> tuple[dict, bytes]:
    (length,) = struct.unpack_from("<I", payload, 4)
    return json.loads(payload[8 : 8 + length]), payload[8 + length :]


def _join(header: dict, body: bytes) -> bytes:
    text = json.dumps(header).encode("ascii")
    return b"CBK1" + struct.pack("<I", len(text)) + text + body


@pytest.fixture(scope="module")
def reply(synthetic_result) -> bytes:
    return encode_result(synthetic_result)


def test_a_wrong_magic_is_refused(reply):
    with pytest.raises(EngineReplyError, match="magic"):
        decode_result(b"CBJ1" + reply[4:])


def test_a_header_length_past_the_reply_is_refused(reply):
    with pytest.raises(EngineReplyError, match="header length"):
        decode_result(reply[:4] + struct.pack("<I", len(reply)) + reply[8:])


def test_a_header_that_is_not_json_is_refused():
    with pytest.raises(EngineReplyError, match="not JSON"):
        decode_result(b"CBK1" + struct.pack("<I", 3) + b"{x}")


@pytest.mark.parametrize("change", ["drop", "add"])
def test_a_header_with_other_fields_is_refused(reply, change):
    header, body = _split(reply)
    if change == "drop":
        del header["warnings"]
    else:
        header["extra"] = 1
    with pytest.raises(EngineReplyError, match="wrong fields"):
        decode_result(_join(header, body))


def test_trailing_bytes_after_the_arrays_are_refused(reply):
    with pytest.raises(EngineReplyError, match="bytes after"):
        decode_result(reply + b"\0" * 8)


def test_arrays_shorter_than_their_counts_are_refused(reply):
    with pytest.raises(EngineReplyError, match="ends before"):
        decode_result(reply[:-8])


def test_an_unknown_tier_or_tiers_out_of_order_are_refused(reply):
    header, body = _split(reply)
    header["tiers"][0]["tier"] = "X"
    with pytest.raises(EngineReplyError, match="tier is unknown"):
        decode_result(_join(header, body))
    header, body = _split(reply)
    header["tiers"][0], header["tiers"][1] = header["tiers"][1], header["tiers"][0]
    with pytest.raises(EngineReplyError, match="not the engine's tiers in order"):
        decode_result(_join(header, body))


def test_a_run_direction_other_than_one_or_minus_one_is_refused(reply):
    header, body = _split(reply)
    header["runs"][0]["direction"] = 0
    with pytest.raises(EngineReplyError, match="direction"):
        decode_result(_join(header, body))


@pytest.mark.parametrize("value", [-1, 1.5, "3", None])
def test_a_count_that_is_not_a_count_is_refused(reply, value):
    header, body = _split(reply)
    header["runs"][0]["count"] = value
    with pytest.raises(EngineReplyError, match="not a count"):
        decode_result(_join(header, body))


def test_a_non_finite_engine_time_is_refused(reply):
    header, body = _split(reply)
    text = json.dumps(header).replace(json.dumps(header["engine_s"]), "NaN", 1).encode("ascii")
    with pytest.raises(EngineReplyError, match="not JSON"):
        decode_result(b"CBK1" + struct.pack("<I", len(text)) + text + body)


def test_the_decoded_arrays_own_their_data(reply):
    decoded = decode_result(reply)
    assert decoded.runs[0].station_m.flags.owndata
    assert decoded.speeds.tiers[0].speed_ms.flags.owndata


# --- the tiers of a request ---------------------------------------------------------------------------------


def test_the_tiers_default_to_the_settings_design_tier_and_unknown_ones_are_refused():
    assert request_tiers(None, None) == ("I150",)
    assert request_tiers(None, {"profileDefault": ["I130"]}) == ("I130",)
    assert request_tiers(["K", "I100", "K"], None) == ("K", "I100")
    with pytest.raises(ValueError, match="unknown speed tier 'I200'"):
        request_tiers(["I200"], None)
    with pytest.raises(ValueError, match="at least one"):
        request_tiers([], None)


# --- the child ----------------------------------------------------------------------------------------------


def test_the_engines_job_is_a_job_target_and_the_engines_themselves_are_not():
    assert "coypu_io_coypu" in jobs.JOB_PACKAGES
    assert callable(jobs._resolve(ENGINE_JOB_TARGET))
    with pytest.raises(ValueError, match="outside the job packages"):
        jobs._resolve("coypu_engines.geometry_engine:GeometryCalculator")


def test_the_childs_imports_leave_out_scipy_and_the_archive_reader():
    """The child imports `engine_job` only. The package inits load their names on first use, so neither
    SciPy (through the trainset chain) nor the archive reader is imported, which saves seconds per compute."""
    code = (
        "import sys, coypu_io_coypu.engine_job; "
        "print(sorted(name for name in ('scipy', 'coypu_io_coypu.archive', 'coypu_kinematics.trainset') "
        "if name in sys.modules))"
    )
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "[]"


def test_the_package_names_still_load_on_first_use():
    import coypu_io_coypu
    import coypu_kinematics

    assert coypu_io_coypu.read_coypu is read_coypu
    assert coypu_kinematics.RunDirection is RunDirection
    with pytest.raises(AttributeError):
        _ = coypu_kinematics.no_such_name


def _job_children() -> list:
    from coypu_io_mesh import repair

    worker = repair.worker_pid()
    return [child for child in multiprocessing.active_children() if child.pid != worker]


def test_a_cancel_kills_the_engines_child_within_1_s():
    """A Kralupy compute runs for seconds in its child. Its token is cancelled once the child runs: the call
    raises `Cancelled` and the child is gone, both within 1 s."""
    archive = read_coypu(KRALUPY_DIR / "kralupy_neratovice_092.coypu")
    text = next(text for name, text in archive.raw_assets.items() if name.endswith(".xml"))
    request = EngineRequest(
        landxml_text=text.encode("utf-8"),
        vehicles=(archive.vehicle_rows(0), archive.vehicle_rows(1)),
        stops=archive.train_stop_rows(),
        settings=archive.settings,
        tiers=CANT_DESIGN_TIERS,
    )
    token = CancelToken(600.0, "engines")
    outcome: dict[str, object] = {}

    def run() -> None:
        try:
            outcome["value"] = jobs.run_job(ENGINE_JOB_TARGET, (request,), 600.0, "engines", token)
        except BaseException as exc:  # the test reads what the call raised
            outcome["error"] = exc

    thread = threading.Thread(target=run)
    thread.start()
    waited_until = time.monotonic() + 60.0
    while not _job_children():
        assert time.monotonic() < waited_until, "the engines' child never started"
        time.sleep(0.02)
    [child] = _job_children()
    time.sleep(0.5)  # into the child's start-up or its engines; either way it holds the job
    assert child.is_alive()
    start = time.perf_counter()
    token.cancel()
    thread.join(CANCEL_WITHIN_S + 5.0)
    returned_s = time.perf_counter() - start
    while child.is_alive() and time.perf_counter() - start < CANCEL_WITHIN_S + 5.0:
        time.sleep(0.01)
    gone_s = time.perf_counter() - start
    print(
        f"\nengines cancel: call returned in {returned_s * 1000:.0f} ms, child gone in {gone_s * 1000:.0f} ms"
    )
    assert isinstance(outcome.get("error"), Cancelled), outcome
    assert returned_s < CANCEL_WITHIN_S
    assert gone_s < CANCEL_WITHIN_S
    assert not child.is_alive()
    assert _job_children() == []


def test_a_run_with_its_forces_and_stops_crosses_the_pipe(synthetic_result):
    run = synthetic_result.runs[0]
    assert run.f_traction_kn is not None and run.stops
    decoded = decode_result(encode_result(synthetic_result)).runs[0]
    assert np.array_equal(decoded.f_traction_kn, run.f_traction_kn)
    assert decoded.stops == run.stops
