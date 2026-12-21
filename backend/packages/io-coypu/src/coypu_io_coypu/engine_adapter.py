"""Builder's adapter to the shared COYPU engines: cant design, permissible speeds and vehicle runs.

The engines (`coypu_engines.geometry_engine`, `coypu_engines.vehicle_engine`) take one `dataStorage` dict
and fill it in place, in COYPU's units. This module builds that dict from LandXML text, COYPU's vehicle rows
and the stops, runs the engines the way COYPU's GUI and batch runner do, and returns SI values. Each engine
call is named after the COYPU function it follows, so both code bases read side by side:

- `gui.runCantDesign` (gui.py lines 4691 to 4727) for the cant design, with `runCalculationLoop` for the
  design and `runCalculationLoopI` for the as-built loop;
- `simulation_runner.buildSimulationStorage`, `runProfileEvaluation` and `collectProfileResults` for the
  vehicle runs (simulation_runner.py lines 52 to 125);
- `profile_state.isProfilePermitted` for the tier gating (profile_state.py lines 85 to 93);
- `vehicle_catalog.CatalogVehicle.toVehicleSettings` (vehicle_catalog.py lines 115 to 132) for the vehicle
  settings.

These are COYPU v0.4.0 functions (MIT). The engines are never edited and no engine internals are reached into,
beyond the `dataStorage` keys COYPU itself uses.

The result is bit-identical to COYPU's only for converged tiers: an unconverged descent stops on a wall clock,
so its result depends on the machine. Such a tier is still returned, with a warning that names it.
"""

from __future__ import annotations

import copy
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any

import numpy as np

from coypu_engines import geometry_engine, vehicle_engine
from coypu_io_coypu.engine_defaults import (
    DEFAULT_MAX_CANT_DEFICIENCY_MM,
    DEFAULT_SPEED_LIMIT_PLOT,
    default_settings,
)
from coypu_io_coypu.engine_inputs import parse as parse_engine_inputs
from coypu_kinematics.run import KinematicsRun, RunDirection, Stop, normalise_run
from coypu_kinematics.speeds import CANT_DESIGN_MODES, CANT_DESIGN_TIERS, CantSpeedResult, TierSpeeds
from coypu_kinematics.vehicle import CoypuVehicleRows

KMH_PER_MS = 3.6
"""COYPU's speed unit is km/h. The engine's speed arrays are divided by this to give m/s."""

TIER_PROFILE_KEYS = {"I100": "100", "I130": "130", "I150": "150", "K": "K"}
"""The engine's suffix for each tier. The `cDef` and `speedLimits` keys use this suffix, while `converged_`,
`iterationCount_` and `util_` use the tier name, as the engine does."""

TIER_CANT_DEFICIENCY_MM = {"I100": 100.0, "I130": 130.0, "I150": 150.0, "K": 240.0}
"""The cant deficiency ceiling each tier designs against, from COYPU's
`profile_state.PROFILE_CANT_DEFICIENCY_MM`."""

PUBLISHED_TIER = "TTP"
"""COYPU's published line speed tier: the archive's `stationSpeedLimits` and `speedLimits`. It is not a cant
design tier: it runs no cant design, and every vehicle is permitted on it
(`profile_state.isProfilePermitted`)."""

PUBLISHED_SPEED_KEYS = ("stationSpeedLimits", "speedLimits")
"""The storage keys of `PUBLISHED_TIER` (`profile_state.PROFILE_STORAGE_KEYS["TTP"]`): COYPU keeps them beside
`settingsData`, and Builder's kept settings carry them under the same keys."""

RUN_TIERS = (PUBLISHED_TIER, *CANT_DESIGN_TIERS)
"""Every tier a vehicle run may take, in COYPU's order (`profile_state.PROFILE_KEYS`)."""

VEHICLE_OVERRIDE_KEYS = ("manualSpeedLimits", "unlimited")
"""A vehicle whose `speedLimitPlot` starts with one of these keeps its own profile and is not gated by a
tier."""

OWN_PROFILE_WARNING_PREFIX = "runs its own speed profile"
OWN_PROFILE_WARNING = OWN_PROFILE_WARNING_PREFIX + " '{profile}' on every tier, so tier {tier} does not apply"
"""The warning of a run of a vehicle pinned to its own profile, which COYPU permits on every tier."""

SIMULATION_LANDXML_KEYS = ("stationHorizontal", "curvature", "stationVertical", "slope")
"""The LandXML arrays the vehicle engine reads (`simulation_runner.SIMULATION_LANDXML_KEYS`)."""

KINEMATICS_RESULT_KEYS = vehicle_engine.KINEMATICS_RESULT_KEYS

WARNING_NOT_CERTIFIED = "profileNotCertified"
NOT_COYPU_COMPARABLE_WARNING = (
    "not COYPU-comparable: a Builder catalogue vehicle, which COYPU never simulated, so its run has no COYPU "
    "result to match"
)


class SettingsError(ValueError):
    """The vehicles or the settings cannot drive the engines. The message says what is missing."""


@dataclass(frozen=True)
class VehiclePass:
    """The raw arrays of one vehicle in one tier and direction, exactly as the vehicle engine wrote them."""

    tier: str
    direction: RunDirection
    vehicle_index: int
    arrays: dict[str, np.ndarray]
    warnings: tuple[str, ...] = ()
    comparable_to_coypu: bool = True
    vehicle_name: str = ""
    stops: tuple[Stop, ...] = ()


def coypu_vehicle_settings(rows: CoypuVehicleRows) -> dict[str, Any]:
    """COYPU's vehicle settings dict for one vehicle, as `CatalogVehicle.toVehicleSettings` builds it.

    A `trainRes` or `trainTrac` that the rows do not carry (None) is left out, so COYPU sees it missing, as it
    is in the archive. An empty one (()) is written as an empty list. A `speedLimitPlot` the rows carry is
    written verbatim; the 150 tier is only the default for a vehicle that carries none.
    """
    settings: dict[str, Any] = {
        "trainMaxSpeed": float(rows.max_speed_kmh),
        "trainBrakeDecel": float(rows.brake_decel_ms2),
        "maxCantDeficiencyMm": float(rows.max_cant_deficiency_mm),
        "trainParam": [list(rows.train_param)],
        "trainInitialSpeed": float(rows.initial_speed_kmh),
        "trainFinalSpeed": float(rows.final_speed_kmh),
        "runReversed": False,
        "directionLabels": {"forward": "", "reverse": ""},
        "speedLimitPlot": (
            list(rows.speed_limit_plot)
            if rows.speed_limit_plot is not None
            else list(DEFAULT_SPEED_LIMIT_PLOT)
        ),
        "comparableToCoypu": bool(rows.comparable_to_coypu),
    }
    if rows.train_res is not None:
        settings["trainRes"] = [list(rows.train_res)] if rows.train_res else []
    if rows.train_trac is not None:
        settings["trainTrac"] = [list(band) for band in rows.train_trac]
    return settings


def _vehicle_name(vehicle: Mapping[str, Any]) -> str:
    param = vehicle.get("trainParam") or [[""]]
    return str(param[0][0]) if param and param[0] else ""


def _max_cant_deficiency(vehicle: Mapping[str, Any]) -> float:
    # profile_state.vehicleMaxCantDeficiency: the stated ceiling, the conventional one when it is absent or
    # invalid
    try:
        return float(vehicle.get("maxCantDeficiencyMm", DEFAULT_MAX_CANT_DEFICIENCY_MM))
    except (TypeError, ValueError):
        return DEFAULT_MAX_CANT_DEFICIENCY_MM


def _is_overridden(vehicle: Mapping[str, Any]) -> bool:
    # profile_state.isVehicleOverridden
    plot = vehicle.get("speedLimitPlot") or []
    return bool(plot) and plot[0] in VEHICLE_OVERRIDE_KEYS


def is_profile_permitted(tier: str, vehicle: Mapping[str, Any]) -> bool:
    """True when the vehicle is certified for the tier's cant deficiency ceiling, or runs its own profile.

    COYPU's `profile_state.isProfilePermitted`. A vehicle certified for less than the ceiling gets no run for
    the tier at all, because an uncertified train must not contribute a plausible-looking trajectory. The
    published line speed (`TTP`) has no ceiling, so every vehicle is permitted on it.
    """
    if _checked_tier(tier) == PUBLISHED_TIER or _is_overridden(vehicle):
        return True
    return _max_cant_deficiency(vehicle) >= TIER_CANT_DEFICIENCY_MM[tier]


def _checked_tier(tier: str) -> str:
    if tier not in RUN_TIERS:
        raise SettingsError(f"unknown speed tier {tier!r}; expected one of {RUN_TIERS}")
    return tier


def tier_storage_keys(tier: str) -> tuple[str, str]:
    """The storage keys of a tier's stations and speeds (`profile_state.PROFILE_STORAGE_KEYS`)."""
    if _checked_tier(tier) == PUBLISHED_TIER:
        return PUBLISHED_SPEED_KEYS
    key = TIER_PROFILE_KEYS[tier]
    return f"stationSpeed{key}", f"speedLimits{key}"


def tier_of_plot(plot: Sequence[str] | None) -> str | None:
    """The tier whose storage keys a vehicle's `speedLimitPlot` names
    (`profile_state.profileKeyFromStorageKeys`); None for its own profile or an unknown pair."""
    pair = tuple(plot or ())
    return next((tier for tier in RUN_TIERS if tier_storage_keys(tier) == pair), None)


def has_published_speed(holder: Mapping[str, Any] | None) -> bool:
    """True when `holder` (kept settings, or a `dataStorage`) carries both arrays of the published line speed
    with values (`profile_state.hasProfileData` for `TTP`)."""
    for key in PUBLISHED_SPEED_KEYS:
        values = (holder or {}).get(key)
        if values is None or len(values) == 0:
            return False
    return True


def build_data_storage(
    landxml_text: str | bytes,
    vehicles: Sequence[CoypuVehicleRows],
    stops: Sequence[Sequence[Any]],
    settings: Mapping[str, Any] | None,
    *,
    alignment_index: int = 0,
) -> dict[str, Any]:
    """The `dataStorage` dict the engines read: the alignment's engine inputs, the vehicles and the stops.

    `stops` are COYPU's stop rows, `[station_km, dwell_s]` with an optional name. The station is in km, on the
    LandXML basis that COYPU stores. `settings` is COYPU's settings dict; `None` gives COYPU v0.4.0's
    defaults. The published line speed the settings carry (`PUBLISHED_SPEED_KEYS`) is moved beside
    `settingsData`, where COYPU keeps it.
    """
    if not vehicles:
        raise SettingsError("at least one vehicle is needed to run the engines")
    settings_data = copy.deepcopy(dict(settings)) if settings is not None else default_settings()
    published = {
        key: np.asarray(settings_data.pop(key), dtype=float)
        for key in PUBLISHED_SPEED_KEYS
        if key in settings_data
    }
    settings_data["vehicles"] = [coypu_vehicle_settings(rows) for rows in vehicles]
    settings_data["trainStops"] = [_stop_row(row) for row in stops]
    storage: dict[str, Any] = {
        "LandXML": parse_engine_inputs(landxml_text, alignment_index),
        "settingsData": settings_data,
    }
    storage.update(published)
    return storage


def _stop_row(row: Sequence[Any]) -> list[Any]:
    if len(row) < 2:
        raise SettingsError("a stop needs a station in km and a dwell time in seconds")
    return [float(row[0]), float(row[1]), *row[2:]]


def run_cant_design(storage: dict[str, Any], mode: str) -> CantSpeedResult:
    """Run the cant design of the storage's alignment and return every tier in SI units.

    `mode` is `design` (COYPU's `runCalculationLoop`) or `asBuilt` (`runCalculationLoopI`). The storage is
    filled in place, as COYPU fills its dict, so the vehicle runs can follow with `run_vehicles`.
    """
    if mode not in CANT_DESIGN_MODES:
        raise SettingsError(f"unknown cant design mode {mode!r}; expected one of {CANT_DESIGN_MODES}")
    calculator = geometry_engine.GeometryCalculator(storage)
    if mode == "asBuilt":
        calculator.runCalculationLoopI()
    else:
        calculator.runCalculationLoop()

    lxml = storage["LandXML"]
    station_m = np.array(lxml["stationCantPossible"], dtype=float) * 1000.0
    cant_mm = np.array(lxml["cantPossible"], dtype=float)
    tiers: list[TierSpeeds] = []
    warnings: list[str] = []
    for tier in CANT_DESIGN_TIERS:
        key = TIER_PROFILE_KEYS[tier]
        converged = bool(lxml[f"converged_{tier}"])
        iteration_count = int(lxml[f"iterationCount_{tier}"])
        tiers.append(
            TierSpeeds(
                tier=tier,
                station_m=np.array(station_m, dtype=float),
                speed_ms=np.array(storage[f"speedLimits{key}"], dtype=float) / KMH_PER_MS,
                cant_mm=np.array(cant_mm, dtype=float),
                cant_deficiency_mm=np.array(lxml[f"cDef{key}"], dtype=float),
                converged=converged,
                iteration_count=iteration_count,
            )
        )
        if not converged:
            warnings.append(
                f"the cant design of tier {tier} did not converge after {iteration_count} iterations "
                "within the engine's time budget, so its speeds are provisional"
            )
    return CantSpeedResult(mode=mode, tiers=tuple(tiers), warnings=tuple(warnings))


def _simulation_base(storage: Mapping[str, Any], tiers: Sequence[str] = ()) -> dict[str, Any]:
    """simulation_runner.buildSimulationStorage: only what the vehicle engine reads, deep copied. The arrays
    of every cant design tier must be there, and the published line speed's too when `tiers` asks for `TTP`,
    with values: an absent array would let the engine fall back to the vehicle's own top speed."""
    source_lxml = storage.get("LandXML", {}) or {}
    base: dict[str, Any] = {
        "settingsData": copy.deepcopy(storage["settingsData"]),
        "LandXML": {
            key: copy.deepcopy(source_lxml[key]) for key in SIMULATION_LANDXML_KEYS if key in source_lxml
        },
    }
    needed = [key for tier in CANT_DESIGN_TIERS for key in tier_storage_keys(tier)]
    if PUBLISHED_TIER in tiers:
        needed.extend(PUBLISHED_SPEED_KEYS)
    for storage_key in needed:
        values = storage.get(storage_key)
        published = storage_key in PUBLISHED_SPEED_KEYS
        if values is None or (published and len(values) == 0):
            remedy = "carry the published line speed" if published else "run the cant design"
            raise SettingsError(f"{storage_key} is missing; {remedy} before the vehicle runs")
        base[storage_key] = copy.deepcopy(values)
    # the published line speed travels as COYPU's buildSimulationStorage carries it: when it is there
    for storage_key in PUBLISHED_SPEED_KEYS:
        if storage.get(storage_key) is not None:
            base[storage_key] = copy.deepcopy(storage[storage_key])
    return base


PRODUCED = "produced"
"""The vehicle engine wrote its arrays for this vehicle, tier and direction."""

NOT_CERTIFIED = "notCertified"
"""A gate decision: the tier's ceiling is above the vehicle's certification, so no run is taken."""

REFUSED = "refused"
"""The engine wrote no arrays for a certified vehicle. The outcome's reason is the engine's own warning."""


@dataclass(frozen=True)
class VehicleOutcome:
    """What happened to one vehicle in one tier and direction: a produced run, a gate decision or a refusal.

    `reason` is the warning COYPU reports: `profileNotCertified` for a gate decision, and the engine's
    warning for a refusal (`zeroSpeedSection`, `noTrackData`). A produced run carries the warning it has
    (such as `train_too_long`, which still produces arrays), or None when it has none.
    """

    tier: str
    direction: RunDirection
    vehicle_index: int
    status: str
    reason: str | None
    pass_: VehiclePass | None = None


def vehicle_outcomes(
    storage: Mapping[str, Any],
    tiers: Sequence[str],
    directions: Sequence[RunDirection],
) -> list[VehicleOutcome]:
    """Every vehicle's outcome in each tier and direction: a produced run, a gate decision or a refusal.

    COYPU's `runProfileEvaluation`: a fresh copy per tier and direction, the vehicle put on the tier's speed
    profile (a vehicle pinned to its own profile keeps it), the kinematics then the speed limit times. A
    vehicle not certified for a tier is a gate decision and runs nothing. The engine may refuse a certified
    vehicle by writing no arrays, and then its warning is the reason. The published line speed (`TTP`) needs
    its two arrays in the storage; a run of a vehicle on its own profile says so in its warnings.
    """
    settings = storage["settingsData"]
    vehicles = list(settings.get("vehicles") or [])
    if not vehicles:
        raise SettingsError("at least one vehicle is needed to run the engines")
    base = _simulation_base(storage, tiers)
    stops = _reference_stops(settings)
    outcomes: list[VehicleOutcome] = []
    for tier in tiers:
        keys = list(tier_storage_keys(tier))
        for direction in directions:
            profile_storage = copy.deepcopy(base)
            profile_storage["settingsData"]["runReversed"] = direction == RunDirection.REVERSE
            for vehicle in profile_storage["settingsData"]["vehicles"]:
                vehicle["runReversed"] = direction == RunDirection.REVERSE
                if not _is_overridden(vehicle):
                    vehicle["speedLimitPlot"] = list(keys)
            calculator = vehicle_engine.VehicleCalculator(profile_storage)
            calculator.calculateKinematics()
            calculator.speedLimitsToTime()
            for index, vehicle in enumerate(vehicles):
                if not is_profile_permitted(tier, vehicle):
                    outcomes.append(
                        VehicleOutcome(tier, direction, index, NOT_CERTIFIED, WARNING_NOT_CERTIFIED)
                    )
                    continue
                warning = profile_storage.get(f"kinematicsWarning_{index}")
                reason = str(warning) if warning else None
                arrays = {name: profile_storage.get(f"{name}_{index}") for name in KINEMATICS_RESULT_KEYS}
                if any(value is None for value in arrays.values()):
                    outcomes.append(VehicleOutcome(tier, direction, index, REFUSED, reason))
                    continue
                notes = [reason] if reason else []
                if _is_overridden(vehicle):
                    notes.append(OWN_PROFILE_WARNING.format(profile=vehicle["speedLimitPlot"][0], tier=tier))
                pass_ = VehiclePass(
                    tier=tier,
                    direction=direction,
                    vehicle_index=index,
                    arrays={name: np.array(value) for name, value in arrays.items()},
                    warnings=tuple(notes),
                    comparable_to_coypu=bool(vehicle.get("comparableToCoypu", True)),
                    vehicle_name=_vehicle_name(vehicle),
                    stops=stops,
                )
                outcomes.append(VehicleOutcome(tier, direction, index, PRODUCED, reason, pass_))
    return outcomes


def _reference_stops(settings: Mapping[str, Any]) -> tuple[Stop, ...]:
    stops = []
    for row in settings.get("trainStops") or []:
        name = str(row[2]) if len(row) > 2 else ""
        stops.append(Stop(station_m=float(row[0]) * 1000.0, dwell_s=float(row[1]), name=name))
    return tuple(stops)


@dataclass(frozen=True)
class VehicleRuns:
    """The vehicle runs in SI units, and one warning sentence for each vehicle the engine refused. `tiers`
    names each run's tier, parallel to `runs`; `not_certified` the (vehicle index, tier) pairs the gate gave
    no run, once per pair."""

    runs: tuple[KinematicsRun, ...]
    warnings: tuple[str, ...]
    tiers: tuple[str, ...] = ()
    not_certified: tuple[tuple[int, str], ...] = ()


def run_vehicles(
    storage: Mapping[str, Any],
    tiers: Sequence[str],
    directions: Sequence[RunDirection],
) -> VehicleRuns:
    """The vehicle runs in SI units: one per produced run, and a warning sentence per refused vehicle.

    `vehicle_outcomes` decides which vehicles run. A produced run's `name` is the vehicle's name, and its
    tier is in `tiers`. A run for a Builder catalogue vehicle carries the "not COYPU-comparable" warning. A
    refused vehicle has no run, so its sentence names it, the tier and the direction, and the engine's reason.
    A vehicle not certified for a tier is a gate decision, which COYPU reports with the `profileNotCertified`
    warning: it gets no sentence, and its pair is in `not_certified`. The arrays are normalised by
    `normalise_run`, which makes the time start at zero and takes the stops from the dwell times.
    """
    vehicles = list(storage["settingsData"].get("vehicles") or [])
    runs: list[KinematicsRun] = []
    run_tiers: list[str] = []
    warnings: list[str] = []
    not_certified: dict[tuple[int, str], None] = {}
    for outcome in vehicle_outcomes(storage, tiers, directions):
        if outcome.status == REFUSED:
            name = _vehicle_name(vehicles[outcome.vehicle_index])
            direction = "forward" if outcome.direction == RunDirection.FORWARD else "reverse"
            warnings.append(
                f"{name} ({outcome.tier}, {direction}) was refused by the engine, which wrote no arrays "
                f"(its reason: {outcome.reason or 'none given'}), so it has no run"
            )
        elif outcome.status == NOT_CERTIFIED:
            not_certified[(outcome.vehicle_index, outcome.tier)] = None
        elif outcome.pass_ is not None:
            runs.append(_run_from_pass(outcome.pass_))
            run_tiers.append(outcome.tier)
    return VehicleRuns(
        runs=tuple(runs), warnings=tuple(warnings), tiers=tuple(run_tiers), not_certified=tuple(not_certified)
    )


def _run_from_pass(run_pass: VehiclePass) -> KinematicsRun:
    arrays = run_pass.arrays
    run = normalise_run(
        arrays["kinematicsStationM"],
        arrays["kinematicsTimeS"],
        arrays["kinematicsSpeedM"],
        arrays["kinematicsAcceleration"],
        f_traction_kn=arrays["kinematicsForceTractionKN"],
        f_braking_kn=arrays["kinematicsForceBrakingKN"],
        f_resistance_kn=arrays["kinematicsForceResistanceKN"],
        dwell_s=arrays["kinematicsDwellTimesS"],
        stops=run_pass.stops,
        name=run_pass.vehicle_name,
        vehicle_index=run_pass.vehicle_index,
    )
    warnings = list(run.warnings) + list(run_pass.warnings)
    if not run_pass.comparable_to_coypu:
        warnings.append(NOT_COYPU_COMPARABLE_WARNING)
    return replace(run, warnings=tuple(warnings))


def stops_from_builder(stops: Sequence[Stop]) -> list[list[Any]]:
    """Builder's stops as COYPU stop rows: `station_m / 1000` in km, with the dwell and the name."""
    return [[stop.station_m / 1000.0, stop.dwell_s, stop.name] for stop in stops]
