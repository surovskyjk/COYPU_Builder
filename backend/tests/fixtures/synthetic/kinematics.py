"""Hand-built kinematics data exercising T-111 edge cases: reversed direction, a long dwell, duplicate
source timestamps and a degenerate single-row run. Not derived from any real project.
"""

from __future__ import annotations

import numpy as np

from coypu_builder.domain.kinematics import KinematicsRun, Stop


def reversed_run_raw() -> dict[str, np.ndarray]:
    """200 m travelled backwards (station descending) at 10 m/s — raw arrays, for `normalise_run`."""
    return {
        "station_m": np.linspace(1200.0, 1000.0, 21),
        "time_s": np.linspace(0.0, 20.0, 21),
        "speed_ms": np.full(21, 10.0),
        "accel_ms2": np.zeros(21),
    }


def dwell_run(dwell_s: float = 120.0) -> KinematicsRun:
    """Accelerate over 500 m, sit at a `dwell_s` dwell, then depart another 400 m."""
    t0 = np.array([0.0, 10.0, 20.0, 30.0, 40.0, 50.0])
    s0 = np.array([0.0, 100.0, 200.0, 300.0, 400.0, 500.0])
    v0 = np.array([0.0, 10.0, 10.0, 10.0, 10.0, 0.0])

    t_dwell_end = t0[-1] + dwell_s
    t1 = t_dwell_end + np.array([10.0, 20.0, 30.0, 40.0])
    s1 = np.array([600.0, 700.0, 800.0, 900.0])
    v1 = np.array([10.0, 10.0, 10.0, 10.0])

    time_s = np.concatenate([t0, [t_dwell_end], t1])
    station_m = np.concatenate([s0, [500.0], s1])
    speed_ms = np.concatenate([v0, [0.0], v1])
    accel_ms2 = np.zeros_like(time_s)

    return KinematicsRun(
        station_m=station_m,
        time_s=time_s,
        speed_ms=speed_ms,
        accel_ms2=accel_ms2,
        stops=(Stop(station_m=500.0, dwell_s=dwell_s, name="mid_stop"),),
        name="synthetic_dwell_run",
    )


def duplicate_time_run() -> KinematicsRun:
    """A zero-length time interval (two rows sharing a timestamp) that must collapse before interpolation."""
    return KinematicsRun(
        station_m=np.array([0.0, 50.0, 50.0, 100.0, 150.0]),
        time_s=np.array([0.0, 5.0, 5.0, 10.0, 15.0]),
        speed_ms=np.array([0.0, 10.0, 10.0, 10.0, 10.0]),
        accel_ms2=np.zeros(5),
        name="synthetic_duplicate_time_run",
    )


def single_row_run() -> KinematicsRun:
    return KinematicsRun(
        station_m=np.array([250.0]),
        time_s=np.array([0.0]),
        speed_ms=np.array([0.0]),
        accel_ms2=np.array([0.0]),
        name="synthetic_single_row_run",
    )


STOP_STATION_M = 500.0
"""The COYPU-shaped fixture's stop: its dwell row sits here, its approach row one metre before it."""

COYPU_DWELL_S = 30.0


def coypu_dwell_raw(reverse: bool = False) -> dict[str, np.ndarray]:
    """A COYPU-shaped stop, for `normalise_run`.

    The row before the stop still moves at 0.95 m/s, and the stop row carries the departure values
    (acceleration 1.33 m/s^2, 0.9 kN tractive force), as the Kralupy source does at its Neratovice stop. The
    step into the stop is one metre at the 0.5 m/s creep floor (2 s) plus a 30 s dwell. Forward runs ascend
    from 480 m, reverse runs descend from 600 m. Not derived from any real project.
    """
    if reverse:
        stations = [600.0, 501.0, STOP_STATION_M, 499.0, 480.0]
    else:
        stations = [480.0, 499.0, STOP_STATION_M, 501.0, 600.0]
    return {
        "station_m": np.array(stations),
        "time_s": np.array([0.0, 10.0, 10.0 + 2.0 + COYPU_DWELL_S, 43.2, 60.0]),
        "speed_ms": np.array([10.0, 0.95, 0.0, 1.63, 20.0]),
        "accel_ms2": np.array([0.0, -0.45, 1.33, 1.33, 0.5]),
        "f_traction_kn": np.array([0.0, 5.0, 0.9, 68.0, 40.0]),
        "f_braking_kn": np.array([0.0, 21.8, 0.0, 0.0, 0.0]),
        "f_resistance_kn": np.array([1.0, 1.0, 0.5, 2.0, 3.0]),
        "dwell_s": np.array([0.0, 0.0, COYPU_DWELL_S, 0.0, 0.0]),
    }


def two_stop_raw() -> dict[str, np.ndarray]:
    """Two stops on one forward run: a 30 s stop at 100 m whose dwell row runs at 0.3 m/s, and a 20 s stop at
    200 m beside a 56.8 s step. Not derived from any real project."""
    return {
        "station_m": np.array([0.0, 99.0, 100.0, 101.0, 199.0, 200.0, 300.0]),
        "time_s": np.array([0.0, 10.0, 42.0, 43.2, 100.0, 122.0, 150.0]),
        "speed_ms": np.array([10.0, 0.95, 0.3, 1.63, 20.0, 0.0, 20.0]),
        "accel_ms2": np.array([0.0, -0.45, 1.33, 1.33, 0.5, 1.33, 0.5]),
        "f_traction_kn": np.array([0.0, 5.0, 0.9, 68.0, 40.0, 0.9, 40.0]),
        "f_braking_kn": np.array([0.0, 21.8, 0.0, 0.0, 0.0, 0.0, 0.0]),
        "f_resistance_kn": np.array([1.0, 1.0, 0.5, 2.0, 3.0, 0.5, 3.0]),
        "dwell_s": np.array([0.0, 0.0, 30.0, 0.0, 0.0, 20.0, 0.0]),
    }


def station_passed_twice_raw() -> dict[str, np.ndarray]:
    """A forward run through station 20 twice, with a 30 s dwell row on each pass. Not derived from any real
    project."""
    return {
        "station_m": np.array([0.0, 19.0, 20.0, 21.0, 50.0, 21.0, 20.0, 100.0]),
        "time_s": np.array([0.0, 10.0, 42.0, 43.2, 100.0, 101.0, 133.0, 200.0]),
        "speed_ms": np.array([10.0, 0.95, 0.0, 1.63, 20.0, 1.63, 0.0, 20.0]),
        "accel_ms2": np.array([0.0, -0.45, 1.33, 1.33, 0.5, 1.33, 1.33, 0.5]),
        "f_traction_kn": np.array([0.0, 5.0, 0.9, 68.0, 40.0, 68.0, 0.9, 40.0]),
        "f_braking_kn": np.array([0.0, 21.8, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0]),
        "f_resistance_kn": np.array([1.0, 1.0, 0.5, 2.0, 3.0, 2.0, 0.5, 3.0]),
        "dwell_s": np.array([0.0, 0.0, 30.0, 0.0, 0.0, 0.0, 30.0, 0.0]),
    }


def flat_standstill_csv_raw() -> dict[str, np.ndarray]:
    """A CSV-shaped standstill at 20 m: three 5 s steps with no station change, so the CSV path finds three
    stops there. Raw arrays for `normalise_run` without a dwell column. Not derived from any real project."""
    return {
        "station_m": np.array([20.0, 20.0, 20.0, 20.0, 20.0, 30.0]),
        "time_s": np.array([0.0, 2.0, 7.0, 12.0, 17.0, 40.0]),
        "speed_ms": np.array([0.0, 0.0, 0.0, 0.0, 0.0, 10.0]),
        "accel_ms2": np.zeros(6),
    }


def duplicate_time_after_dwell_raw() -> dict[str, np.ndarray]:
    """A COYPU-shaped stop whose dwell row shares its timestamp with the next row, which sits 3 m away. The
    collapse keeps that next row, which is beyond the station tolerance of the stop. Not derived from any real
    project."""
    return {
        "station_m": np.array([480.0, 499.0, 500.0, 503.0, 600.0]),
        "time_s": np.array([0.0, 10.0, 42.0, 42.0, 60.0]),
        "speed_ms": np.array([10.0, 0.95, 0.0, 1.0, 20.0]),
        "accel_ms2": np.zeros(5),
        "f_traction_kn": np.zeros(5),
        "f_braking_kn": np.zeros(5),
        "f_resistance_kn": np.zeros(5),
        "dwell_s": np.array([0.0, 0.0, 30.0, 0.0, 0.0]),
    }
