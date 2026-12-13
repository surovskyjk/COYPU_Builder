"""T-170 Part B1 acceptance 3: the adapter's Kralupy outputs, pinned, with no COYPU checkout needed.

The pins are the outputs of the design cant run and of the vehicle runs on the Kralupy alignment.
They are taken twice: from the file as COYPU exported it, and from the file Builder writes back.
They run in CI on every platform.

- The discrete outputs (per-tier speed limits, cant deficiency and iteration counts, cant table) are
  pinned by the SHA-256 of their raw float64 bytes, the iteration counts exactly. An unconverged tier
  fails first, with its reason, before any hash is compared.
- The vehicle runs are pinned by a summary, not a hash: total time, maximum and sums of speed and time,
  the dwell total and each array's length. Their continuous arrays can differ in the last bits between
  platforms, so each summary value must agree within the relative tolerance stored with the pins.

The pins are generated, never written by hand:

    uv run python tests/test_engine_pins.py --regen

run from `backend/`, rewrites `tests/fixtures/engines/kralupy_pins.json`.
"""

from __future__ import annotations

import hashlib
import json
import math
import sys
from pathlib import Path

import numpy as np
import pytest

from coypu_io_coypu.engine_adapter import (
    KINEMATICS_RESULT_KEYS,
    TIER_PROFILE_KEYS,
    build_data_storage,
    run_cant_design,
    vehicle_outcomes,
)
from coypu_io_coypu.engine_defaults import default_settings
from coypu_kinematics.run import RunDirection
from coypu_kinematics.speeds import CANT_DESIGN_TIERS, CantSpeedResult
from engine_fixtures import (
    COYPU_STYLE_VEHICLES,
    coypu_style_rows,
    kralupy_builder_text,
    kralupy_original_text,
    kralupy_stops,
)

PINS_PATH = Path(__file__).parent / "fixtures" / "engines" / "kralupy_pins.json"
SCHEMA = 1
REL_TOL = 1e-9
ABS_TOL = 1e-12
SUMMARY_FIELDS = ("totalTimeS", "maxSpeedMs", "sumSpeedMs", "sumTimeS", "dwellTotalS")
SOURCES = {"original": kralupy_original_text, "builder": kralupy_builder_text}
DIRECTIONS = (RunDirection.FORWARD, RunDirection.REVERSE)


def _sha256(values) -> str:
    raw = np.ascontiguousarray(np.asarray(values, dtype=np.float64))
    return hashlib.sha256(raw.tobytes()).hexdigest()


def _require_converged(result: CantSpeedResult) -> None:
    for tier in result.tiers:
        if not tier.converged:
            raise AssertionError(
                f"tier {tier.tier} did not converge after {tier.iteration_count} iterations "
                "within the engine's time budget, so its pins cannot be compared; rerun on an idle machine"
            )


def _design_pins(storage: dict, result: CantSpeedResult) -> dict:
    lxml = storage["LandXML"]
    tiers = {}
    for tier in CANT_DESIGN_TIERS:
        key = TIER_PROFILE_KEYS[tier]
        tiers[tier] = {
            "iterationCount": result.tier(tier).iteration_count,
            "speedLimitsSha256": _sha256(storage[f"speedLimits{key}"]),
            "cDefSha256": _sha256(lxml[f"cDef{key}"]),
        }
    return {"cantPossibleSha256": _sha256(lxml["cantPossible"]), "tiers": tiers}


def _summary(arrays: dict) -> dict:
    speed = arrays["kinematicsSpeedM"]
    time = arrays["kinematicsTimeS"]
    return {
        "lengths": {name: int(len(arrays[name])) for name in KINEMATICS_RESULT_KEYS},
        "totalTimeS": float(time[-1]),
        "maxSpeedMs": float(np.max(speed)),
        "sumSpeedMs": float(np.sum(speed)),
        "sumTimeS": float(np.sum(time)),
        "dwellTotalS": float(np.sum(arrays["kinematicsDwellTimesS"])),
    }


def pins_from_storage(storage: dict) -> dict:
    """The pins of one storage: the design run first, then every vehicle, tier and direction."""
    result = run_cant_design(storage, "design")
    _require_converged(result)
    design = _design_pins(storage, result)
    vehicles = []
    for outcome in vehicle_outcomes(storage, CANT_DESIGN_TIERS, DIRECTIONS):
        entry = {
            "tier": outcome.tier,
            "direction": outcome.direction.name,
            "vehicleIndex": outcome.vehicle_index,
            "status": outcome.status,
            "reason": outcome.reason,
        }
        if outcome.pass_ is not None:
            entry["summary"] = _summary(outcome.pass_.arrays)
        vehicles.append(entry)
    return {"design": design, "vehicles": vehicles}


def kralupy_storage(text: bytes) -> dict:
    rows = [coypu_style_rows(raw) for raw in COYPU_STYLE_VEHICLES]
    return build_data_storage(text, rows, kralupy_stops(), default_settings())


def compute_pins(text: bytes) -> dict:
    return pins_from_storage(kralupy_storage(text))


def regen() -> None:
    payload = {
        "schema": SCHEMA,
        "relTol": REL_TOL,
        "absTol": ABS_TOL,
        "sources": {name: compute_pins(make()) for name, make in SOURCES.items()},
    }
    PINS_PATH.parent.mkdir(parents=True, exist_ok=True)
    PINS_PATH.write_bytes((json.dumps(payload, indent=2, sort_keys=True) + "\n").encode("utf-8"))
    print(f"wrote {PINS_PATH.name}")


@pytest.fixture(scope="module")
def pinned() -> dict:
    payload = json.loads(PINS_PATH.read_text(encoding="utf-8"))
    assert payload["schema"] == SCHEMA, "the pins file has another schema; regenerate it with --regen"
    return payload


@pytest.mark.parametrize("source", list(SOURCES))
def test_kralupy_design_pins_match(source, pinned):
    live = compute_pins(SOURCES[source]())["design"]
    expected = pinned["sources"][source]["design"]
    assert live["cantPossibleSha256"] == expected["cantPossibleSha256"], f"{source}: cantPossible differs"
    for tier in CANT_DESIGN_TIERS:
        assert live["tiers"][tier] == expected["tiers"][tier], f"{source} {tier}: a discrete output differs"


@pytest.mark.parametrize("source", list(SOURCES))
def test_kralupy_vehicle_runs_match_their_summaries(source, pinned):
    live = compute_pins(SOURCES[source]())["vehicles"]
    expected = pinned["sources"][source]["vehicles"]
    assert [(v["tier"], v["direction"], v["vehicleIndex"]) for v in live] == [
        (v["tier"], v["direction"], v["vehicleIndex"]) for v in expected
    ], f"{source}: the candidates differ"
    runs = 0
    for got, want in zip(live, expected, strict=True):
        label = f"{source} {got['tier']} {got['direction']} v{got['vehicleIndex']}"
        assert (got["status"], got["reason"]) == (want["status"], want["reason"]), (
            f"{label}: status or reason"
        )
        if "summary" not in want:
            assert "summary" not in got, f"{label}: a run that was pinned as absent"
            continue
        runs += 1
        assert got["summary"]["lengths"] == want["summary"]["lengths"], f"{label}: an array length differs"
        for field in SUMMARY_FIELDS:
            assert math.isclose(
                got["summary"][field],
                want["summary"][field],
                rel_tol=pinned["relTol"],
                abs_tol=pinned["absTol"],
            ), f"{label}: {field} {got['summary'][field]!r} is not within {pinned['relTol']} of the pin"
    assert runs > 0, f"{source}: no vehicle run was pinned"


if __name__ == "__main__":
    if "--regen" not in sys.argv:
        raise SystemExit("usage: uv run python tests/test_engine_pins.py --regen")
    regen()
