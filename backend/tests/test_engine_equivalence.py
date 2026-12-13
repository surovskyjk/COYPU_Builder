"""T-170 Part B1 acceptance 1, 2 and 4: Builder's adapter gives COYPU's outputs, bit for bit. Opt-in.

Skipped unless `COYPU_SOURCE` (a COYPU checkout) and `COYPU_PYTHON` (its interpreter) are both set. The
checkout is only read: a driver runs in a subprocess under `COYPU_PYTHON` with `-B`, so no bytecode is written
into it, and it runs COYPU's own `readfile.ReadFile.Read` on each file, then `ParseLandXML`,
`GeometryCalculator`, `simulation_runner.buildSimulationStorage` and
`simulation_runner.runMultiProfilePipeline` on the same inputs. It also runs COYPU's
`VehicleCatalog.parseCatalogFile` on synthetic vehicle CSVs. Its files go into pytest's temporary folder.

Comparisons are bit-identical: the same dtype, shape and raw bytes. A tier that does not converge on either
side fails the gate with its case, its tier and its iteration count, because an unconverged descent stops on a
wall clock. Every vehicle candidate that COYPU does not produce must have a stated cause: a gate decision
(`profileNotCertified`) or an engine refusal (`zeroSpeedSection`). Any other absence fails the test.
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import subprocess
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from coypu_io_coypu.archive import read_coypu
from coypu_io_coypu.engine_adapter import (
    NOT_CERTIFIED,
    PRODUCED,
    REFUSED,
    TIER_CANT_DEFICIENCY_MM,
    WARNING_NOT_CERTIFIED,
    build_data_storage,
    run_cant_design,
    vehicle_outcomes,
)
from coypu_io_coypu.engine_defaults import DEFAULT_MAX_CANT_DEFICIENCY_MM, default_settings
from coypu_io_coypu.vehicles import read_vehicle_csv_rows
from coypu_kinematics.run import RunDirection
from coypu_kinematics.speeds import CANT_DESIGN_TIERS
from engine_fixtures import (
    COYPU_STYLE_VEHICLES,
    KRALUPY_DIR,
    SYNTHETIC_STOPS,
    VEHICLE_C,
    VEHICLE_D,
    as_landxml,
    bloss_corridor,
    clothoid_corridor,
    coypu_style_rows,
    cubic_corridor,
    edited_landxml,
    kralupy_builder_text,
    kralupy_original_text,
    kralupy_stops,
    mixed_vertical_corridor,
    straight_corridor,
    two_alignments_landxml,
    unsorted_duplicated_cant,
    uppercase_rot,
    vehicle_csv_texts,
    without_cant_stations,
    without_station_start,
)

COYPU_SOURCE = os.environ.get("COYPU_SOURCE", "")
COYPU_PYTHON = os.environ.get("COYPU_PYTHON", "")
pytestmark = pytest.mark.skipif(
    not (COYPU_SOURCE and COYPU_PYTHON),
    reason="COYPU_SOURCE and COYPU_PYTHON must both be set to run the COYPU equivalence gate",
)

MARKER = "COYPU-JSON "
TIER_KEYS = {"I100": "100", "I130": "130", "I150": "150", "K": "K"}
ENGINE_INPUT_KEYS = (
    "stationHorizontal",
    "geometryType",
    "curvature",
    "curvatureSign",
    "cant",
    "stationCant",
    "stationVertical",
    "slope",
)
KINEMATICS_KEYS = (
    "kinematicsStationM",
    "kinematicsSpeedM",
    "kinematicsTimeS",
    "kinematicsAcceleration",
    "kinematicsForceTractionKN",
    "kinematicsForceBrakingKN",
    "kinematicsForceResistanceKN",
    "kinematicsDwellTimesS",
)

ENGINE_REFUSAL_REASONS = ("zeroSpeedSection",)
"""The engine's own refusals a certified vehicle can meet. Each one must be shown by the design speeds."""

EXPECTED_REFUSALS = 10
"""The refusals here: all are in the uppercase-rot corridor, where a misread curve gives zero speed."""

DEFAULTED_WHEN_ABSENT: dict[str, Any] = {
    "maxCantDeficiencyMm": DEFAULT_MAX_CANT_DEFICIENCY_MM,
    "directionLabels": {"forward": "", "reverse": ""},
}
"""The keys `coypu_vehicle_settings` writes that a `.coypu` archive's vehicle entry may lack.

Each has the value the writer gives it. Any other key must be in COYPU's raw settings.
"""

BOTH_MODES = ("design", "asBuilt")

DRIVER = r"""
import copy
import hashlib
import json
import os
import sys

import numpy as np

sys.path.insert(0, sys.argv[1])
import default_values
import geometry_engine
import readfile
import simulation_runner
import vehicle_catalog

config = json.loads(open(sys.argv[2], encoding="utf-8").read())
ENGINE_INPUT_KEYS = ENGINE_INPUT_KEYS_PLACEHOLDER
TIERS = ("100", "130", "150", "K")
PROFILE_KEY_OF = {"I100": "100", "I130": "130", "I150": "150", "K": "K"}
TIER_OF = {"100": "I100", "130": "I130", "150": "I150", "K": "K"}
KINEMATICS_KEYS = KINEMATICS_KEYS_PLACEHOLDER
arrays = {}
report = {"cases": {}, "engineSha256": {}, "csv": {}, "numpy": np.__version__}

engine_dir = os.path.dirname(geometry_engine.__file__)
for name in ("geometry_engine.py", "vehicle_engine.py"):
    with open(os.path.join(engine_dir, name), "rb") as handle:
        report["engineSha256"][name] = hashlib.sha256(handle.read()).hexdigest()

for case in config["cases"]:
    cid = case["id"]
    text = readfile.ReadFile().Read(case["landxml"])
    if not isinstance(text, str) or text.startswith("Error"):
        report["cases"][cid] = {"error": str(text)}
        continue
    parsed = readfile.ReadFile().ParseLandXML(text, "EPSG:5514", case["alignmentIndex"])
    if "error" in parsed:
        report["cases"][cid] = {"error": parsed["error"]}
        continue
    for key in ENGINE_INPUT_KEYS:
        arrays[f"{cid}__input__{key}"] = np.asarray(parsed[key])

    base = case.get("settingsFull")
    settings = copy.deepcopy(base) if base is not None else copy.deepcopy(default_values.defVal)
    settings.update(case["overrides"])
    if case.get("vehicleSettings") is not None:
        vehicles = copy.deepcopy(case["vehicleSettings"])
    else:
        vehicles = []
        for raw in case["vehicles"]:
            vehicle = vehicle_catalog.CatalogVehicle(vehicleName=raw["name"])
            vehicle.maxSpeedKmh = raw["maxSpeedKmh"]
            vehicle.massTonnes = raw["massTonnes"]
            vehicle.lengthM = raw["lengthM"]
            vehicle.brakeDecelMs2 = raw["brakeDecelMs2"]
            vehicle.rotMassFactor = raw["rotMassFactor"]
            vehicle.maxCantDeficiencyMm = raw["maxCantDeficiencyMm"]
            vehicle.resCoefficients = list(raw["resCoefficients"])
            vehicle.tracBands = [tuple(band) for band in raw["tracBands"]]
            entry = vehicle.toVehicleSettings()
            if "initialSpeedKmh" in raw:
                entry["trainInitialSpeed"] = raw["initialSpeedKmh"]
            if "finalSpeedKmh" in raw:
                entry["trainFinalSpeed"] = raw["finalSpeedKmh"]
            if "speedLimitPlot" in raw:
                entry["speedLimitPlot"] = list(raw["speedLimitPlot"])
            vehicles.append(entry)
    settings["vehicles"] = vehicles
    settings["trainStops"] = [list(stop) for stop in case["stops"]]
    dataStorage = {"LandXML": parsed, "settingsData": settings}

    calculator = geometry_engine.GeometryCalculator(dataStorage)
    if case["mode"] == "asBuilt":
        calculator.runCalculationLoopI()
    else:
        calculator.runCalculationLoop()

    lxml = dataStorage["LandXML"]
    arrays[f"{cid}__cant__stationCantPossible"] = np.asarray(lxml["stationCantPossible"], dtype=float)
    arrays[f"{cid}__cant__cantPossible"] = np.asarray(lxml["cantPossible"], dtype=float)
    tiers = {}
    for tier in ("I100", "I130", "I150", "K"):
        key = PROFILE_KEY_OF[tier]
        arrays[f"{cid}__tier__{tier}__cDef"] = np.asarray(lxml[f"cDef{key}"], dtype=float)
        arrays[f"{cid}__tier__{tier}__speedLimits"] = np.asarray(
            dataStorage[f"speedLimits{key}"], dtype=float
        )
        tiers[tier] = {
            "converged": bool(lxml[f"converged_{tier}"]),
            "iterationCount": int(lxml[f"iterationCount_{tier}"]),
        }

    workerStorage = simulation_runner.buildSimulationStorage(dataStorage, list(case["stops"]))
    payload = simulation_runner.runMultiProfilePipeline(workerStorage, list(TIERS))
    passes = []
    for profileKey, directions in payload["resultsByProfile"].items():
        for directionKey, byVehicle in directions.items():
            for vehicleIndex, results in byVehicle.items():
                entry = {"tier": TIER_OF[profileKey],
                         "direction": directionKey,
                         "vehicleIndex": int(vehicleIndex),
                         "warning": results.get("kinematicsWarning")}
                present = [key for key in KINEMATICS_KEYS if results.get(key) is not None]
                entry["present"] = len(present) == len(KINEMATICS_KEYS)
                if entry["present"]:
                    for key in KINEMATICS_KEYS:
                        slot = f"{cid}__pass__{profileKey}__{directionKey}__{vehicleIndex}__{key}"
                        arrays[slot] = np.asarray(results[key], dtype=float)
                passes.append(entry)
    report["cases"][cid] = {
        "tiers": tiers,
        "passes": passes,
        "vehicleSettings": vehicles,
    }

for path in config["csvFiles"]:
    vehicle = vehicle_catalog.VehicleCatalog().parseCatalogFile(path)
    if vehicle is None:
        report["csv"][os.path.basename(path)] = None
        continue
    report["csv"][os.path.basename(path)] = {
        "vehicleName": vehicle.vehicleName,
        "rotMassFactor": vehicle.rotMassFactor,
        "massTonnes": vehicle.massTonnes,
        "lengthM": vehicle.lengthM,
        "brakeDecelMs2": vehicle.brakeDecelMs2,
        "maxSpeedKmh": vehicle.maxSpeedKmh,
        "maxCantDeficiencyMm": vehicle.maxCantDeficiencyMm,
        "resCoefficients": list(vehicle.resCoefficients),
        "tracBands": [list(band) for band in vehicle.tracBands],
    }

np.savez(config["outNpz"], **arrays)
print("COYPU-JSON " + json.dumps(report))
"""


def _driver_source() -> str:
    source = DRIVER.replace("ENGINE_INPUT_KEYS_PLACEHOLDER", repr(ENGINE_INPUT_KEYS))
    return source.replace("KINEMATICS_KEYS_PLACEHOLDER", repr(KINEMATICS_KEYS))


def _case(
    text: bytes,
    *,
    modes: tuple[str, ...] = BOTH_MODES,
    stops: list | tuple = SYNTHETIC_STOPS,
    vehicles: tuple[dict, ...] = COYPU_STYLE_VEHICLES,
    approach: str = "standard",
    overrides: dict | None = None,
    alignment_index: int = 0,
) -> dict[str, Any]:
    """One gate case: the LandXML, the stops, the vehicles, the settings and the modes it runs in."""
    settings: dict[str, Any] = {"designApproach": approach}
    settings.update(overrides or {})
    return {
        "text": text,
        "modes": list(modes),
        "stops": [list(stop) for stop in stops],
        "vehicles": [dict(vehicle) for vehicle in vehicles],
        "overrides": settings,
        "alignmentIndex": alignment_index,
        "full": None,
        "rows": None,
        "vehicleSettings": None,
    }


def _cases() -> dict[str, dict[str, Any]]:
    """id -> gate case. Each case is one LandXML text, run through COYPU and through Builder."""
    clothoid = as_landxml(clothoid_corridor())
    stops = kralupy_stops()
    archive = read_coypu(KRALUPY_DIR / "kralupy_neratovice_092.coypu")
    kralupy_archive = _case(kralupy_original_text(), stops=[list(row) for row in archive.train_stop_rows()])
    kralupy_archive.update(
        overrides={},
        full=copy.deepcopy(archive.settings),
        rows=[archive.vehicle_rows(0), archive.vehicle_rows(1)],
        vehicleSettings=copy.deepcopy(archive.settings["vehicles"]),
    )
    return {
        "kralupy_original": _case(kralupy_original_text(), stops=stops),
        "kralupy_as_builder": _case(kralupy_builder_text(), stops=stops),
        "kralupy_archive_own": kralupy_archive,
        "clothoid": _case(clothoid),
        "bloss": _case(as_landxml(bloss_corridor())),
        "cubic": _case(as_landxml(cubic_corridor())),
        "clothoid_limit": _case(clothoid, approach="limit", modes=("design",)),
        "clothoid_minmax": _case(clothoid, approach="minmax", modes=("design",)),
        "clothoid_t172_edit": _case(edited_landxml(280.0), modes=("design",)),
        "clothoid_missing_station_start": _case(without_station_start(clothoid), modes=("design",)),
        "clothoid_uppercase_rot": _case(uppercase_rot(clothoid), modes=("design",)),
        "clothoid_no_cant_stations": _case(without_cant_stations(clothoid)),
        "clothoid_unsorted_duplicated_cant": _case(unsorted_duplicated_cant(clothoid), modes=("asBuilt",)),
        "clothoid_settings_overrides": _case(
            clothoid,
            overrides={
                "iterationStep": 10.0,
                "balanceInflectionCants": True,
                "disableGeometryMaxD": True,
                "maxD": [120],
                "vInit": [100],
            },
        ),
        "clothoid_240mm_init_final_no_stops": _case(
            clothoid, vehicles=(*COYPU_STYLE_VEHICLES, VEHICLE_C), stops=[]
        ),
        "clothoid_unlimited_vehicle": _case(clothoid, vehicles=(*COYPU_STYLE_VEHICLES, VEHICLE_D)),
        "mixed_vertical_paracurve_circcurve": _case(as_landxml(mixed_vertical_corridor())),
        "two_alignments_index1": _case(two_alignments_landxml(), alignment_index=1),
        "straight_only": _case(as_landxml(straight_corridor())),
    }


def _bit_identical(left: np.ndarray, right: np.ndarray, label: str) -> int:
    left = np.asarray(left)
    right = np.asarray(right)
    assert left.dtype == right.dtype, f"{label}: dtype {left.dtype} vs {right.dtype}"
    assert left.shape == right.shape, f"{label}: shape {left.shape} vs {right.shape}"
    assert left.tobytes() == right.tobytes(), f"{label}: values differ"
    return int(left.size)


def _run_coypu(driver: Path, config_path: Path) -> tuple[dict, dict[str, np.ndarray]]:
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    result = subprocess.run(
        [COYPU_PYTHON, "-B", "-X", "utf8", str(driver), COYPU_SOURCE, str(config_path)],
        capture_output=True,
        text=True,
        timeout=3600,
        check=False,
        env=env,
    )
    assert result.returncode == 0, result.stderr[-3000:]
    lines = [line for line in result.stdout.splitlines() if line.startswith(MARKER)]
    assert lines, result.stdout[-2000:]
    report = json.loads(lines[-1][len(MARKER) :])
    with np.load(config_path.with_suffix(".npz"), allow_pickle=False) as archive:
        arrays = {key: archive[key] for key in archive.files}
    return report, arrays


@pytest.fixture(scope="module")
def gate(tmp_path_factory):
    """Run COYPU once over every case and CSV, then keep the cases for Builder's side of the comparison."""
    workdir = tmp_path_factory.mktemp("coypu-gate")
    driver = workdir / "coypu_driver.py"
    driver.write_text(_driver_source(), encoding="utf-8", newline="\n")
    cases = _cases()
    config_path = workdir / "gate_config.json"
    config: dict[str, Any] = {"cases": [], "csvFiles": [], "outNpz": str(config_path.with_suffix(".npz"))}
    specs: dict[str, dict[str, Any]] = {}
    for base, spec in cases.items():
        path = workdir / f"{base}.xml"
        path.write_bytes(spec["text"])
        for mode in spec["modes"]:
            cid = f"{base}__{mode}"
            config["cases"].append(
                {
                    "id": cid,
                    "landxml": str(path),
                    "alignmentIndex": spec["alignmentIndex"],
                    "mode": mode,
                    "overrides": spec["overrides"],
                    "settingsFull": spec["full"],
                    "vehicles": spec["vehicles"],
                    "vehicleSettings": spec["vehicleSettings"],
                    "stops": spec["stops"],
                }
            )
            specs[cid] = spec
    csv_paths: dict[str, Path] = {}
    for name, data in vehicle_csv_texts().items():
        csv_path = workdir / name
        csv_path.write_bytes(data)
        csv_paths[name] = csv_path
        config["csvFiles"].append(str(csv_path))
    config_path.write_text(json.dumps(config), encoding="utf-8", newline="\n")
    report, coypu_arrays = _run_coypu(driver, config_path)
    return {"specs": specs, "report": report, "arrays": coypu_arrays, "csvPaths": csv_paths}


def _builder_rows(spec: dict[str, Any]):
    if spec["rows"] is not None:
        return spec["rows"]
    return [coypu_style_rows(raw) for raw in spec["vehicles"]]


def _builder_settings(spec: dict[str, Any]) -> dict[str, Any]:
    base = copy.deepcopy(spec["full"]) if spec["full"] is not None else default_settings()
    base.update(copy.deepcopy(spec["overrides"]))
    return base


def _coypu_status(entry: dict) -> str:
    if entry["present"]:
        return PRODUCED
    if entry["warning"] == WARNING_NOT_CERTIFIED:
        return NOT_CERTIFIED
    return REFUSED


def _assert_absence_explained(label: str, outcome, storage: dict, result) -> str:
    """The stated cause of an absent candidate: a gate decision, or an engine refusal the speeds explain."""
    if outcome.status == NOT_CERTIFIED:
        vehicle = storage["settingsData"]["vehicles"][outcome.vehicle_index]
        ceiling = TIER_CANT_DEFICIENCY_MM[outcome.tier]
        assert float(vehicle["maxCantDeficiencyMm"]) < ceiling, (
            f"{label}: gated, but the vehicle's {vehicle['maxCantDeficiencyMm']} mm meets "
            f"the {ceiling} mm ceiling"
        )
        return "gate: maxCantDeficiencyMm below the tier ceiling"
    assert outcome.status == REFUSED, f"{label}: an absent candidate with status {outcome.status}"
    assert outcome.reason in ENGINE_REFUSAL_REASONS, (
        f"{label}: refused with no explained reason ({outcome.reason!r})"
    )
    assert np.any(result.tier(outcome.tier).speed_ms <= 0.0), (
        f"{label}: zeroSpeedSection, but the tier's design speeds are all positive"
    )
    return f"engine: {outcome.reason}, a zero design speed in the tier"


def _assert_settings_match(label: str, produced: dict, raw: dict) -> None:
    for key, value in raw.items():
        assert key in produced, f"{label}: COYPU has {key!r}, Builder's settings do not"
        assert produced[key] == value, f"{label}: {key!r} differs from COYPU's"
    for key in produced.keys() - raw.keys():
        assert key in DEFAULTED_WHEN_ABSENT, f"{label}: Builder writes {key!r}, which COYPU's settings lack"
        assert produced[key] == DEFAULTED_WHEN_ABSENT[key], f"{label}: defaulted {key!r} is not the writer's"


def test_the_coypu_engine_modules_are_the_package_modules(gate):
    package_dir = Path(__file__).resolve().parents[1] / "packages" / "engines" / "src" / "coypu_engines"
    for name, sha in gate["report"]["engineSha256"].items():
        expected = hashlib.sha256((package_dir / name).read_bytes()).hexdigest()
        assert sha == expected, f"COYPU's {name} differs from Builder's package module"


def test_gate_compares_the_input_stage_bit_for_bit(gate, capsys):
    compared = 0
    for cid, spec in gate["specs"].items():
        coypu = gate["report"]["cases"][cid]
        if "error" in coypu:
            pytest.fail(f"COYPU refused {cid}: {coypu['error']}")
        storage = build_data_storage(
            spec["text"],
            _builder_rows(spec),
            spec["stops"],
            _builder_settings(spec),
            alignment_index=spec["alignmentIndex"],
        )
        for key in ENGINE_INPUT_KEYS:
            compared += _bit_identical(
                storage["LandXML"][key], gate["arrays"][f"{cid}__input__{key}"], f"{cid} {key}"
            )
    print(f"input stage: {len(gate['specs'])} cases, {compared} values compared bit for bit")
    assert compared > 0


def test_gate_compares_the_cant_design_and_vehicle_runs_bit_for_bit(gate, capsys):
    compared_values = 0
    converged_tiers = 0
    passes_compared = 0
    vehicle_settings_compared = 0
    causes: Counter[str] = Counter()
    refusals: list[str] = []
    for cid, spec in gate["specs"].items():
        coypu = gate["report"]["cases"][cid]
        storage = build_data_storage(
            spec["text"],
            _builder_rows(spec),
            spec["stops"],
            _builder_settings(spec),
            alignment_index=spec["alignmentIndex"],
        )
        mode = cid.split("__")[-1]
        result = run_cant_design(storage, mode)
        coypu_vehicles = coypu["vehicleSettings"]
        builder_vehicles = storage["settingsData"]["vehicles"]
        assert len(coypu_vehicles) == len(builder_vehicles), f"{cid}: vehicle count differs"
        for index, (raw, expected) in enumerate(zip(coypu_vehicles, builder_vehicles, strict=True)):
            produced = json.loads(json.dumps(expected))
            produced.pop("comparableToCoypu")
            _assert_settings_match(f"{cid} vehicle {index}", produced, raw)
            vehicle_settings_compared += 1

        for tier in result.tiers:
            info = coypu["tiers"][tier.tier]
            label = f"{cid} {tier.tier}"
            assert tier.converged == info["converged"], f"{label}: convergence flag differs"
            if not info["converged"] or not tier.converged:
                pytest.fail(
                    f"{label}: the cant design did not converge after {info['iterationCount']} iterations, "
                    "so the tier has no bit-identical result to compare"
                )
            assert tier.iteration_count == info["iterationCount"], f"{label}: iteration count differs"
            converged_tiers += 1
            compared_values += _bit_identical(
                tier.cant_deficiency_mm, gate["arrays"][f"{cid}__tier__{tier.tier}__cDef"], f"{label} cDef"
            )
            compared_values += _bit_identical(
                tier.speed_ms,
                gate["arrays"][f"{cid}__tier__{tier.tier}__speedLimits"] / 3.6,
                f"{label} speedLimits",
            )
            compared_values += _bit_identical(
                tier.station_m,
                gate["arrays"][f"{cid}__cant__stationCantPossible"] * 1000.0,
                f"{label} station",
            )
        compared_values += _bit_identical(
            result.tiers[0].cant_mm, gate["arrays"][f"{cid}__cant__cantPossible"], f"{cid} cantPossible"
        )

        outcomes = vehicle_outcomes(
            storage, list(CANT_DESIGN_TIERS), [RunDirection.FORWARD, RunDirection.REVERSE]
        )
        by_key = {(o.tier, o.direction.name, o.vehicle_index): o for o in outcomes}
        coypu_by_key = {
            (entry["tier"], entry["direction"].upper(), entry["vehicleIndex"]): entry
            for entry in coypu["passes"]
        }
        evaluated = {tier for tier, _, _ in coypu_by_key}
        assert evaluated == set(CANT_DESIGN_TIERS), (
            f"{cid}: COYPU evaluates {sorted(evaluated)}, not every design tier"
        )
        candidates = {key for key in by_key if key[0] in evaluated}
        assert candidates == set(coypu_by_key), f"{cid}: the vehicle candidates differ"
        for key, entry in coypu_by_key.items():
            outcome = by_key[key]
            label = f"{cid} {key}"
            status = _coypu_status(entry)
            assert outcome.status == status, f"{label}: Builder says {outcome.status}, COYPU says {status}"
            assert outcome.reason == entry["warning"], (
                f"{label}: Builder reason {outcome.reason!r}, COYPU warning {entry['warning']!r}"
            )
            if status != PRODUCED:
                causes[_assert_absence_explained(label, outcome, storage, result)] += 1
                if status == REFUSED:
                    refusals.append(cid)
                continue
            direction_key = "forward" if outcome.direction == RunDirection.FORWARD else "reverse"
            profile = TIER_KEYS[outcome.tier]
            for array_key in KINEMATICS_KEYS:
                compared_values += _bit_identical(
                    outcome.pass_.arrays[array_key],
                    gate["arrays"][
                        f"{cid}__pass__{profile}__{direction_key}__{outcome.vehicle_index}__{array_key}"
                    ],
                    f"{label} {array_key}",
                )
            passes_compared += 1

    print(
        f"numpy: COYPU {gate['report']['numpy']}, Builder {np.__version__}; "
        f"cases: {len(gate['specs'])}; converged tiers compared: {converged_tiers}; "
        f"vehicle passes produced and compared: {passes_compared}; "
        f"absent candidates with a stated cause: {dict(causes)}; "
        f"vehicle settings compared: {vehicle_settings_compared}; values compared: {compared_values}"
    )
    assert converged_tiers > 0
    assert passes_compared > 0
    assert compared_values > 0
    assert len(refusals) == EXPECTED_REFUSALS, f"expected {EXPECTED_REFUSALS} refusals, got {len(refusals)}"
    assert set(refusals) == {"clothoid_uppercase_rot__design"}


CSV_FIELDS = ("rotMassFactor", "massTonnes", "lengthM", "brakeDecelMs2", "maxSpeedKmh", "maxCantDeficiencyMm")


def test_the_vehicle_csv_reader_matches_coypus_parse_catalog_file(gate, capsys):
    compared = 0
    for name, csv_path in gate["csvPaths"].items():
        coypu = gate["report"]["csv"][name]
        assert coypu is not None, f"COYPU's parseCatalogFile refused {name}"
        rows = read_vehicle_csv_rows(csv_path)
        assert rows.name == coypu["vehicleName"], f"{name}: name differs"
        assert rows.train_param[1:] == (coypu["rotMassFactor"], coypu["massTonnes"], coypu["lengthM"]), name
        assert list(rows.train_res[1:]) == coypu["resCoefficients"], f"{name}: Res coefficients differ"
        assert [list(band[1:]) for band in rows.train_trac] == coypu["tracBands"], f"{name}: bands differ"
        assert rows.brake_decel_ms2 == coypu["brakeDecelMs2"], f"{name}: brake deceleration differs"
        assert rows.max_speed_kmh == coypu["maxSpeedKmh"], f"{name}: top speed differs"
        assert rows.max_cant_deficiency_mm == coypu["maxCantDeficiencyMm"], f"{name}: ceiling differs"
        compared += len(CSV_FIELDS) + 3
    print(f"vehicle CSVs: {len(gate['csvPaths'])} files, {compared} fields compared")
    assert compared > 0
