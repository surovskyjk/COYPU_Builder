"""T-170 Part B1 without COYPU: the adapter's tier gating, warnings, SI conversions and archive round trip.

These run the shared engines on the synthetic corridors from `engine_fixtures.py` and on the Kralupy `.coypu`
archive, so they need no COYPU checkout. The bit-identical comparison with COYPU lives in
`test_engine_equivalence.py`.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from coypu_engines import geometry_engine
from coypu_io_coypu.archive import read_coypu, vehicle_rows_from_settings
from coypu_io_coypu.engine_adapter import (
    NOT_COYPU_COMPARABLE_WARNING,
    TIER_CANT_DEFICIENCY_MM,
    TIER_PROFILE_KEYS,
    SettingsError,
    build_data_storage,
    coypu_vehicle_settings,
    is_profile_permitted,
    run_cant_design,
    run_vehicles,
    stops_from_builder,
)
from coypu_io_coypu.engine_defaults import DEFAULT_MAX_CANT_DEFICIENCY_MM, default_settings
from coypu_io_coypu.vehicles import rows_from_spec
from coypu_kernel.modes import Mode
from coypu_kinematics.run import RunDirection, Stop
from coypu_kinematics.speeds import CANT_DESIGN_TIERS, CantSpeedResult, TierSpeeds
from coypu_kinematics.vehicle import CarSpec, CoypuVehicleRows, TractionBand, VehicleDynamics, VehicleSpec
from engine_fixtures import (
    COYPU_STYLE_VEHICLES,
    KRALUPY_DIR,
    as_landxml,
    clothoid_corridor,
    coypu_style_rows,
    uppercase_rot,
)

FIXTURES = Path(__file__).parent / "fixtures" / "kralupy"


def vehicle(name: str = "Adapter Vehicle", *, max_cd: float = 150.0) -> CoypuVehicleRows:
    return CoypuVehicleRows(
        name=name,
        train_param=(name, 1.05, 120.0, 100.0),
        train_res=(name, 1.5, 0.01, 0.0004),
        train_trac=((name, 0.0, 60.0, 120.0, 0.0, 0.0), (name, 60.0, 120.0, 90.0, 0.0, 0.0)),
        max_speed_kmh=120.0,
        brake_decel_ms2=0.7,
        max_cant_deficiency_mm=max_cd,
    )


def catalogue_spec(name: str = "Catalogue Vehicle") -> VehicleSpec:
    dynamics = VehicleDynamics(
        mass_t=120.0,
        rotating_mass_factor=1.05,
        max_speed_ms=120.0 / 3.6,
        brake_decel_ms2=0.7,
        davis_a=1.5,
        davis_b=0.01,
        davis_c=0.0004,
        traction_bands=(
            TractionBand(v_bottom_ms=0.0, v_top_ms=16.0, b0=120.0, b1=0.0, b2=0.0),
            TractionBand(v_bottom_ms=16.0, v_top_ms=120.0 / 3.6, b0=90.0, b1=0.0, b2=0.0),
        ),
    )
    car = CarSpec(
        name="car",
        length_m=100.0,
        width_m=2.9,
        height_m=3.8,
        floor_height_m=1.1,
        bogie_pivot_distance_m=10.0,
        bogie_wheelbase_m=2.5,
        wheel_diameter_m=0.9,
    )
    return VehicleSpec(
        key="catalogue_vehicle",
        name=name,
        mode=Mode.HEAVY_RAIL,
        gauge_mm=1435.0,
        cars=(car,),
        dynamics=dynamics,
    )


def corridor_text() -> bytes:
    return as_landxml(clothoid_corridor())


def storage_for(vehicles: list[CoypuVehicleRows], stops=(), settings=None) -> dict:
    return build_data_storage(corridor_text(), vehicles, list(stops), settings)


def test_a_vehicle_is_permitted_only_for_the_tiers_whose_ceiling_it_meets():
    certified_120 = {"maxCantDeficiencyMm": 120.0, "speedLimitPlot": ["stationSpeed150", "speedLimits150"]}
    assert is_profile_permitted("I100", certified_120) is True
    assert is_profile_permitted("I130", certified_120) is False
    assert is_profile_permitted("I150", certified_120) is False
    assert is_profile_permitted("K", certified_120) is False


def test_a_vehicle_certified_for_exactly_a_ceiling_is_permitted_for_it():
    assert is_profile_permitted("I150", {"maxCantDeficiencyMm": 150.0}) is True
    assert is_profile_permitted("K", {"maxCantDeficiencyMm": 150.0}) is False
    assert is_profile_permitted("K", {"maxCantDeficiencyMm": 240.0}) is True


def test_the_tier_ceilings_are_COYPUs_profile_state_values():
    assert TIER_CANT_DEFICIENCY_MM == {"I100": 100.0, "I130": 130.0, "I150": 150.0, "K": 240.0}


def test_a_vehicle_without_a_stated_ceiling_gets_the_conventional_one():
    assert DEFAULT_MAX_CANT_DEFICIENCY_MM == 150.0
    assert is_profile_permitted("I150", {}) is True
    assert is_profile_permitted("K", {}) is False


def test_an_invalid_stated_ceiling_falls_back_to_the_conventional_one():
    assert is_profile_permitted("I150", {"maxCantDeficiencyMm": "wide"}) is True
    assert is_profile_permitted("K", {"maxCantDeficiencyMm": None}) is False


@pytest.mark.parametrize("plot", [["manualSpeedLimits", "x"], ["unlimited", "x"]])
def test_a_vehicle_on_its_own_profile_is_not_gated_by_any_tier(plot):
    uncertified = {"maxCantDeficiencyMm": 80.0, "speedLimitPlot": plot}
    assert all(is_profile_permitted(tier, uncertified) for tier in CANT_DESIGN_TIERS)


def test_an_unknown_tier_is_refused():
    with pytest.raises(SettingsError, match="unknown speed tier 'I200'"):
        is_profile_permitted("I200", {})


def test_a_coypu_vehicle_dictionary_has_the_keys_toVehicleSettings_writes():
    settings = coypu_vehicle_settings(vehicle())
    for key in (
        "trainMaxSpeed",
        "trainBrakeDecel",
        "maxCantDeficiencyMm",
        "trainParam",
        "trainRes",
        "trainTrac",
    ):
        assert key in settings
    assert settings["speedLimitPlot"] == ["stationSpeed150", "speedLimits150"]
    assert settings["trainTrac"][0] == ["Adapter Vehicle", 0.0, 60.0, 120.0, 0.0, 0.0]
    assert settings["comparableToCoypu"] is True


def test_a_vehicle_that_carries_a_speed_limit_plot_keeps_it_verbatim_and_the_150_tier_is_only_a_default():
    unlimited = coypu_vehicle_settings(
        CoypuVehicleRows(
            name="Pinned",
            train_param=("Pinned", 1.05, 120.0, 100.0),
            train_res=("Pinned", 1.5, 0.01, 0.0004),
            train_trac=(("Pinned", 0.0, 120.0, 90.0, 0.0, 0.0),),
            max_speed_kmh=120.0,
            brake_decel_ms2=0.7,
            max_cant_deficiency_mm=80.0,
            speed_limit_plot=("unlimited",),
        )
    )
    assert unlimited["speedLimitPlot"] == ["unlimited"]
    assert is_profile_permitted("K", unlimited) is True
    assert coypu_vehicle_settings(vehicle())["speedLimitPlot"] == ["stationSpeed150", "speedLimits150"]


def test_an_absent_train_res_or_train_trac_stays_missing_and_an_empty_one_is_written_empty():
    absent = CoypuVehicleRows(
        name="A",
        train_param=("A", 1.0, 10.0, 20.0),
        train_res=None,
        train_trac=None,
        max_speed_kmh=100.0,
        brake_decel_ms2=0.5,
        max_cant_deficiency_mm=150.0,
    )
    settings = coypu_vehicle_settings(absent)
    assert "trainRes" not in settings
    assert "trainTrac" not in settings
    empty = CoypuVehicleRows(
        name="A",
        train_param=("A", 1.0, 10.0, 20.0),
        train_res=(),
        train_trac=(),
        max_speed_kmh=100.0,
        brake_decel_ms2=0.5,
        max_cant_deficiency_mm=150.0,
    )
    settings = coypu_vehicle_settings(empty)
    assert settings["trainRes"] == []
    assert settings["trainTrac"] == []


def test_the_archive_reader_keeps_a_missing_key_as_none_and_a_present_empty_key_as_empty():
    base = {"trainParam": [["V", 1.0, 10.0, 20.0]], "trainMaxSpeed": 100.0, "trainBrakeDecel": 0.5}
    missing = vehicle_rows_from_settings({"vehicles": [base]}, 0)
    assert missing is not None
    assert missing.train_res is None
    assert missing.train_trac is None
    assert missing.speed_limit_plot is None
    present_empty = vehicle_rows_from_settings({"vehicles": [{**base, "trainRes": [], "trainTrac": []}]}, 0)
    assert present_empty is not None
    assert present_empty.train_res == ()
    assert present_empty.train_trac == ()


def test_the_storage_needs_at_least_one_vehicle():
    with pytest.raises(SettingsError, match="at least one vehicle"):
        build_data_storage(corridor_text(), [], [], None)


def test_the_stops_are_kept_as_km_seconds_and_name_and_a_short_stop_is_refused():
    storage = storage_for([vehicle()], stops=[[0.5, 30.0, "Stop A"], [1.1, 45]])
    assert storage["settingsData"]["trainStops"] == [[0.5, 30.0, "Stop A"], [1.1, 45.0]]
    with pytest.raises(SettingsError, match="a station in km"):
        storage_for([vehicle()], stops=[[0.5]])


def test_builder_stops_become_coypu_rows_in_km_with_the_dwell_and_the_name():
    rows = stops_from_builder([Stop(station_m=1500.0, dwell_s=30.0, name="Stop A")])
    assert rows == [[1.5, 30.0, "Stop A"]]


def test_the_default_settings_are_used_when_none_are_given():
    storage = storage_for([vehicle()])
    assert storage["settingsData"]["designApproach"] == default_settings()["designApproach"]


def test_the_cant_design_gives_every_tier_in_SI_units_and_converges_on_the_synthetic_corridor():
    storage = storage_for([vehicle()])
    result = run_cant_design(storage, "design")
    assert isinstance(result, CantSpeedResult)
    assert result.mode == "design"
    assert [tier.tier for tier in result.tiers] == list(CANT_DESIGN_TIERS)
    assert result.warnings == ()
    assert result.unconverged_tiers == ()
    for tier in result.tiers:
        assert tier.converged is True
        assert tier.iteration_count >= 1
        raw_kmh = storage[f"speedLimits{TIER_PROFILE_KEYS[tier.tier]}"]
        assert np.array_equal(tier.speed_ms, np.array(raw_kmh, dtype=float) / 3.6)
        assert (
            tier.station_m.shape == tier.cant_mm.shape == tier.cant_deficiency_mm.shape == tier.speed_ms.shape
        )
        assert np.all(np.diff(tier.station_m) >= 0.0)


def test_the_as_built_cant_design_runs_and_reports_its_mode():
    result = run_cant_design(storage_for([vehicle()]), "asBuilt")
    assert result.mode == "asBuilt"
    assert [tier.tier for tier in result.tiers] == list(CANT_DESIGN_TIERS)


def test_an_unknown_cant_design_mode_is_refused():
    with pytest.raises(SettingsError, match="unknown cant design mode"):
        run_cant_design(storage_for([vehicle()]), "tenders")


def test_a_tier_that_does_not_converge_within_the_budget_is_flagged_with_a_warning(monkeypatch):
    monkeypatch.setattr(geometry_engine, "ITERATION_TIME_BUDGET_S", 0.0)
    result = run_cant_design(storage_for([vehicle()]), "design")
    assert result.unconverged_tiers, "a zero budget should leave at least one tier unconverged"
    assert len(result.warnings) == len(result.unconverged_tiers)
    for tier_name in result.unconverged_tiers:
        assert any(f"tier {tier_name} did not converge" in warning for warning in result.warnings)


def test_a_vehicle_run_needs_the_cant_design_to_have_been_run_first():
    storage = storage_for([vehicle()])
    with pytest.raises(SettingsError, match="run the cant design before the vehicle runs"):
        run_vehicles(storage, ["I100"], [RunDirection.FORWARD])


def test_the_vehicle_runs_are_gated_by_tier_named_by_vehicle_and_carry_their_tier():
    certified = vehicle("Certified", max_cd=150.0)
    limited = vehicle("Limited", max_cd=120.0)
    storage = storage_for([certified, limited])
    run_cant_design(storage, "design")
    result = run_vehicles(storage, ["I100", "I130"], [RunDirection.FORWARD])
    pairs = [(run.name, tier) for run, tier in zip(result.runs, result.tiers, strict=True)]
    assert ("Certified", "I100") in pairs and ("Limited", "I100") in pairs
    assert ("Certified", "I130") in pairs
    assert ("Limited", "I130") not in pairs
    assert result.not_certified == ((1, "I130"),)
    assert result.warnings == (), "a gated vehicle is a gate decision, not a refusal, so it has no sentence"


def test_a_vehicle_the_engine_refuses_yields_a_warning_sentence_and_no_run():
    # The uppercase rot reads the curve as clockwise, so its design speed is zero and the engine writes no
    # arrays
    storage = build_data_storage(
        uppercase_rot(corridor_text()),
        [coypu_style_rows(raw) for raw in COYPU_STYLE_VEHICLES],
        [[0.5, 30.0, "Stop A"]],
        None,
    )
    run_cant_design(storage, "design")
    result = run_vehicles(storage, ["I100"], [RunDirection.FORWARD])
    assert result.runs == ()
    assert len(result.warnings) == 2
    for sentence in result.warnings:
        assert "was refused by the engine" in sentence
        assert "(I100, forward)" in sentence
        assert "its reason: zeroSpeedSection" in sentence


def test_a_builder_catalogue_run_carries_the_not_comparable_warning_and_a_COYPU_run_does_not():
    comparable = vehicle("Comparable")
    catalogue = rows_from_spec(catalogue_spec("Catalogue"))
    storage = storage_for([comparable, catalogue])
    run_cant_design(storage, "design")
    runs = {run.name: run for run in run_vehicles(storage, ["I100"], [RunDirection.FORWARD]).runs}
    assert NOT_COYPU_COMPARABLE_WARNING in runs["Catalogue"].warnings
    assert NOT_COYPU_COMPARABLE_WARNING not in runs["Comparable"].warnings


def test_a_run_has_its_arrays_in_SI_and_its_stops_from_the_storage():
    storage = storage_for([vehicle()], stops=[[0.5, 30.0, "Stop A"]])
    run_cant_design(storage, "design")
    [run] = run_vehicles(storage, ["I100"], [RunDirection.FORWARD]).runs
    assert run.time_s[0] == 0.0
    assert np.all(np.diff(run.time_s) >= 0.0)
    assert np.max(run.speed_ms) <= 120.0 / 3.6 + 1e-9
    assert len(run.stops) == 1
    assert run.stops[0].station_m == pytest.approx(500.0)
    assert run.stops[0].dwell_s == pytest.approx(30.0)


def test_the_builder_catalogue_vehicle_converts_to_coypu_rows_in_km_per_hour():
    rows = rows_from_spec(catalogue_spec("Catalogue"))
    assert rows.name == "Catalogue"
    assert rows.train_param == ("Catalogue", 1.05, 120.0, 100.0)
    assert rows.train_res == ("Catalogue", 1.5, 0.01, 0.0004)
    assert rows.max_speed_kmh == pytest.approx(120.0)
    assert rows.train_trac[0][0] == "Catalogue"
    assert rows.train_trac[0][1:] == pytest.approx((0.0, 57.6, 120.0, 0.0, 0.0))
    assert rows.max_cant_deficiency_mm == DEFAULT_MAX_CANT_DEFICIENCY_MM
    assert rows.comparable_to_coypu is False


def test_the_builder_catalogue_vehicle_without_davis_coefficients_is_refused():
    spec = catalogue_spec()
    bare = VehicleSpec(
        key=spec.key,
        name=spec.name,
        mode=spec.mode,
        gauge_mm=spec.gauge_mm,
        cars=spec.cars,
        dynamics=VehicleDynamics(
            mass_t=120.0,
            rotating_mass_factor=1.05,
            max_speed_ms=33.3,
            brake_decel_ms2=0.7,
        ),
    )
    with pytest.raises(ValueError, match="no Davis resistance coefficients"):
        rows_from_spec(bare)


def _tier_speeds(**overrides) -> TierSpeeds:
    base = {
        "tier": "I100",
        "station_m": np.array([0.0, 1.0]),
        "speed_ms": np.array([10.0, 11.0]),
        "cant_mm": np.array([0.0, 100.0]),
        "cant_deficiency_mm": np.array([0.0, 20.0]),
        "converged": True,
        "iteration_count": 3,
    }
    base.update(overrides)
    return TierSpeeds(**base)


def test_a_tier_result_refuses_an_unknown_tier_and_arrays_of_different_lengths():
    assert _tier_speeds().tier == "I100"
    with pytest.raises(ValueError, match="unknown speed tier 'I200'"):
        _tier_speeds(tier="I200")
    with pytest.raises(ValueError, match="arrays differ in length"):
        _tier_speeds(speed_ms=np.array([10.0]))


def test_a_cant_result_finds_a_tier_by_name_and_lists_the_unconverged_ones():
    tiers = tuple(_tier_speeds(tier=name, converged=name != "K") for name in CANT_DESIGN_TIERS)
    result = CantSpeedResult(mode="design", tiers=tiers)
    assert result.tier("I130").tier == "I130"
    assert result.unconverged_tiers == ("K",)
    with pytest.raises(KeyError, match="no result for speed tier 'I200'"):
        result.tier("I200")


def test_a_cant_result_refuses_an_unknown_mode():
    with pytest.raises(ValueError, match="unknown cant design mode 'tenders'"):
        CantSpeedResult(mode="tenders", tiers=())


def test_the_kralupy_archive_gives_its_vehicle_rows_and_stops_in_COYPU_units():
    project = read_coypu(FIXTURES / "kralupy_neratovice_092.coypu")
    rows = project.vehicle_rows(0)
    assert rows is not None
    assert isinstance(rows, CoypuVehicleRows)
    assert rows.max_speed_kmh > 0.0
    stops = project.train_stop_rows()
    assert len(stops) > 0
    for km, dwell, name in stops:
        assert isinstance(km, float)
        assert isinstance(dwell, float)
        assert isinstance(name, str)


def test_the_kralupy_archive_vehicle_rows_equal_its_raw_settings_except_the_two_defaults():
    project = read_coypu(KRALUPY_DIR / "kralupy_neratovice_092.coypu")
    for index, raw in enumerate(project.settings["vehicles"]):
        rows = project.vehicle_rows(index)
        assert rows is not None
        assert rows.train_param == tuple(raw["trainParam"][0])
        assert rows.train_res == tuple(raw["trainRes"][0])
        assert rows.train_trac == tuple(tuple(band) for band in raw["trainTrac"])
        assert rows.max_speed_kmh == raw["trainMaxSpeed"]
        assert rows.brake_decel_ms2 == raw["trainBrakeDecel"]
        assert rows.initial_speed_kmh == raw["trainInitialSpeed"]
        assert rows.final_speed_kmh == raw["trainFinalSpeed"]
        assert rows.speed_limit_plot == tuple(raw["speedLimitPlot"])
        # Neither key is in the archive's entry, so the rows carry COYPU's default and the writer adds the
        # label
        assert "maxCantDeficiencyMm" not in raw
        assert "directionLabels" not in raw
        assert rows.max_cant_deficiency_mm == DEFAULT_MAX_CANT_DEFICIENCY_MM == 150.0
        settings = coypu_vehicle_settings(rows)
        assert settings["directionLabels"] == {"forward": "", "reverse": ""}
        assert settings["maxCantDeficiencyMm"] == 150.0
