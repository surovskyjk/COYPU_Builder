from dataclasses import replace

import numpy as np
import pytest

from coypu_builder.domain.kinematics import RunDirection, Stop, bake_run_table, normalise_run
from coypu_builder.domain.kinematics.table import StopTime
from coypu_builder.io.coypu.kinematics_csv import read_stops_csv
from fixtures.synthetic.kinematics import (
    COYPU_DWELL_S,
    STOP_STATION_M,
    coypu_dwell_raw,
    duplicate_time_after_dwell_raw,
    duplicate_time_run,
    dwell_run,
    flat_standstill_csv_raw,
    reversed_run_raw,
    single_row_run,
    station_passed_twice_raw,
    two_stop_raw,
)


def _assert_clean(table):
    assert np.all(np.isfinite(table.station))
    assert np.all(np.isfinite(table.speed))
    assert np.all(np.isfinite(table.accel))
    assert np.all(table.speed >= 0.0)
    assert len(table) == len(table.station) == len(table.speed) == len(table.accel)


# --- AC6: no NaN, no infinity, no negative speed --------------------------------------------------------


def test_kralupy_run_bakes_clean(kralupy_project, kralupy_stops_csv):
    stops = read_stops_csv(kralupy_stops_csv)
    run = kralupy_project.kinematics_run(0, stops=stops)
    table = bake_run_table(run)
    _assert_clean(table)
    assert table.direction == RunDirection.FORWARD
    assert len(table) > 1
    assert table.duration == pytest.approx(run.time_s[-1])


def test_dwell_run_bakes_clean_with_no_speed_spike():
    run = dwell_run(dwell_s=120.0)
    table = bake_run_table(run)
    _assert_clean(table)

    # Every row whose nominal time falls inside the [approach-end, dwell-end] window must stay within the
    # range spanned by the two source samples bracketing the dwell (0.0 m/s on both sides) — linear
    # interpolation between two source knots cannot overshoot them, so this also proves there is no spike.
    grid_t = np.arange(len(table)) * table.dt
    in_dwell = (grid_t >= 50.0) & (grid_t <= 50.0 + 120.0)
    assert np.any(in_dwell)
    assert np.all(table.speed[in_dwell] <= 10.0 + 1e-9)
    assert np.allclose(table.station[in_dwell], 500.0, atol=1e-6)


def test_duplicate_time_run_bakes_clean():
    table = bake_run_table(duplicate_time_run())
    _assert_clean(table)


def test_single_row_run_bakes_clean():
    run = single_row_run()
    table = bake_run_table(run)
    _assert_clean(table)
    assert len(table) == 1
    assert table.duration == 0.0
    assert table.station[0] == pytest.approx(250.0)


# --- AC7: interpolating the baked table back at the source times reproduces source stations -------------


def test_baked_table_reproduces_source_stations_outside_dwells(kralupy_project, kralupy_stops_csv):
    stops = read_stops_csv(kralupy_stops_csv)
    run = kralupy_project.kinematics_run(0, stops=stops)
    table = bake_run_table(run)

    grid_t = np.arange(len(table)) * table.dt
    grid_t[-1] = table.duration
    reconstructed = np.interp(run.time_s, grid_t, table.station)
    error = np.abs(reconstructed - run.station_m)

    # Linear resampling reconstructs any point exactly, UNLESS the two baked grid points bracketing it
    # straddle a kink (an adjacent-segment slope change) sharp enough that dt=0.05 s doesn't resolve it.
    # That only happens where the source's own 1 m grid is coarsest relative to how fast speed is
    # changing: leaving standstill at the very start of the run, and the single sample on each side of
    # every dwell (arriving at creep speed / departing back to line speed) — i.e. next to a stop, not at
    # one. Those ~20 points (out of 18 186) peak at ~1.4 cm; everywhere else is at least 25x tighter.
    station_index = {float(s): i for i, s in enumerate(run.station_m)}
    near_transition = {0, 1}
    for stop in run.stops:
        i = station_index[stop.station_m]
        near_transition.update({i - 1, i, i + 1})
    near_transition_mask = np.zeros(len(run.station_m), dtype=bool)
    near_transition_mask[sorted(near_transition)] = True

    assert np.max(error[~near_transition_mask]) < 0.01
    assert np.max(error[near_transition_mask]) < 0.02


def test_reversed_run_bakes_correctly():
    raw = reversed_run_raw()
    run = normalise_run(raw["station_m"], raw["time_s"], raw["speed_ms"], raw["accel_ms2"])
    table = bake_run_table(run)

    _assert_clean(table)
    assert table.direction == RunDirection.REVERSE
    assert table.station[0] == pytest.approx(1200.0)
    assert table.station[-1] == pytest.approx(1000.0)


# --- T-149: dwell plateaus and stop times -------------------------------------------------------------


def _grid(table, duration: float) -> np.ndarray:
    grid = np.arange(len(table), dtype=np.float64) * table.dt
    grid[-1] = duration
    return grid


def _in_stand(grid: np.ndarray, stop_time: StopTime) -> np.ndarray:
    return (grid >= stop_time.arrive_s) & (grid < stop_time.depart_s)


def _stop_index(table, station_m: float) -> int:
    return next(i for i, stop in enumerate(table.stops) if stop.station_m == station_m)


def _assert_plateau_on_stand(table, grid: np.ndarray, stop_time: StopTime, station_m: float) -> None:
    stand = _in_stand(grid, stop_time)
    assert np.any(stand)
    assert np.all(table.station[stand] == station_m)
    assert np.all(table.speed[stand] == 0.0)
    assert np.all(table.accel[stand] == 0.0)
    for column in (table.f_traction, table.f_braking, table.f_resistance):
        if column is not None:
            assert np.all(column[stand] == 0.0)


# AC1: Kralupy, vehicle 0, Neratovice (376 m). Source rows 375 (46.32 s, 0.949 m/s), 376 (78.32 s, 0 m/s).


def test_kralupy_neratovice_stop_stands_for_the_dwell(kralupy_project):
    run = kralupy_project.kinematics_run(0)
    table = bake_run_table(run)
    grid = _grid(table, run.time_s[-1])

    t376 = run.time_s[376]
    assert run.station_m[375] == 375.0 and run.station_m[376] == 376.0
    times = table.stop_times[_stop_index(table, 376.0)]
    assert times is not None
    assert times.depart_s == pytest.approx(t376, abs=1e-12)
    assert times.arrive_s == pytest.approx(t376 - 30.0, abs=1e-12)
    assert times.arrive_s == pytest.approx(48.32, abs=0.01)
    assert times.depart_s == pytest.approx(78.32, abs=0.01)

    _assert_plateau_on_stand(table, grid, times, 376.0)


def test_kralupy_neratovice_approach_rises_to_the_stop_and_slows_to_zero(kralupy_project):
    run = kralupy_project.kinematics_run(0)
    table = bake_run_table(run)
    grid = _grid(table, run.time_s[-1])
    arrive = table.stop_times[_stop_index(table, 376.0)].arrive_s

    approach = (grid >= run.time_s[375]) & (grid < arrive)
    assert np.count_nonzero(approach) > 10
    station = table.station[approach]
    speed = table.speed[approach]
    assert np.all(np.diff(station) >= 0.0)
    assert station[0] == pytest.approx(375.0, abs=0.05)  # the first grid point at or after row 375's time
    assert np.all(station > 375.0) and np.all(station < 376.0)
    assert np.all(np.diff(speed) <= 0.0)
    assert speed[0] == pytest.approx(0.949, abs=0.03)  # one grid step (0.05 s) after row 375 at -0.45 m/s^2
    assert speed[-1] < 0.05 and np.all(speed >= 0.0)


def test_kralupy_departure_takes_the_dwell_rows_own_values_at_depart(kralupy_project):
    run = kralupy_project.kinematics_run(0)
    table = bake_run_table(run)
    depart = table.stop_times[_stop_index(table, 376.0)].depart_s
    row = int(np.searchsorted(run.time_s, depart))
    assert run.time_s[row] == depart
    grid = _grid(table, run.time_s[-1])
    first_after = int(np.searchsorted(grid, depart))  # the first grid point at or after depart
    assert grid[first_after] >= depart and grid[first_after - 1] < depart
    # The last stand row still holds the stand's zero acceleration; the first row after it carries the
    # departure's acceleration (1.33 m/s^2 at row 376), not the stand's zero.
    assert table.accel[first_after - 1] == 0.0
    assert table.accel[first_after] == pytest.approx(run.accel_ms2[row], abs=1e-2)
    assert table.station[first_after] == pytest.approx(376.0, abs=0.05)  # one grid step of departure travel


# AC2: every stop of both Kralupy runs has times, in order, with the dwell as the stand's length.


@pytest.mark.parametrize("vehicle", [0, 1])
def test_every_kralupy_stop_has_times_in_increasing_order(kralupy_project, vehicle):
    run = kralupy_project.kinematics_run(vehicle)
    table = bake_run_table(run)
    assert len(table.stop_times) == len(table.stops) == 6
    previous_arrive = -1.0
    for stop, times in zip(table.stops, table.stop_times, strict=True):
        assert times is not None
        assert times.depart_s - times.arrive_s == pytest.approx(stop.dwell_s, abs=1e-9)
        assert times.arrive_s > previous_arrive
        previous_arrive = times.arrive_s


# AC3: outside the dwell intervals the baked columns are today's np.interp of the source, bit for bit.


@pytest.mark.parametrize("vehicle", [0, 1])
def test_kralupy_outside_dwell_intervals_is_bit_identical_to_np_interp(kralupy_project, vehicle):
    run = kralupy_project.kinematics_run(vehicle)
    table = bake_run_table(run)
    duration = float(run.time_s[-1])

    n_intervals = round(duration / 0.05)
    assert len(table) == n_intervals + 1
    assert table.dt == duration / n_intervals
    assert table.duration == pytest.approx(duration, abs=1e-9)

    grid = _grid(table, duration)
    outside = np.ones(len(grid), dtype=bool)
    for stop_time in table.stop_times:
        assert stop_time is not None
        dwell_row = int(np.searchsorted(run.time_s, stop_time.depart_s))
        outside &= ~((grid >= run.time_s[dwell_row - 1]) & (grid <= run.time_s[dwell_row]))
    assert np.count_nonzero(outside) > 0

    for got, source in (
        (table.station, run.station_m),
        (table.speed, run.speed_ms),
        (table.accel, run.accel_ms2),
        (table.f_traction, run.f_traction_kn),
        (table.f_braking, run.f_braking_kn),
        (table.f_resistance, run.f_resistance_kn),
    ):
        assert got is not None and source is not None
        expected = np.interp(grid, run.time_s, source)
        assert np.array_equal(got[outside], expected[outside])


# AC4: a COYPU-shaped stop, forward and reverse, through the .coypu path (dwell array) and the CSV path.


def _coypu_run(reverse: bool = False, with_dwell_array: bool = True):
    raw = coypu_dwell_raw(reverse=reverse)
    return normalise_run(
        raw["station_m"],
        raw["time_s"],
        raw["speed_ms"],
        raw["accel_ms2"],
        f_traction_kn=raw["f_traction_kn"],
        f_braking_kn=raw["f_braking_kn"],
        f_resistance_kn=raw["f_resistance_kn"],
        dwell_s=raw["dwell_s"] if with_dwell_array else None,
    )


def test_coypu_shaped_stop_gives_an_exact_plateau_with_no_speed_spike():
    run = _coypu_run()
    table = bake_run_table(run)
    grid = _grid(table, 60.0)

    assert table.stop_times == (StopTime(arrive_s=12.0, depart_s=42.0),)
    _assert_plateau_on_stand(table, grid, table.stop_times[0], STOP_STATION_M)

    approach = (grid >= 10.0) & (grid < 12.0)
    assert np.count_nonzero(approach) > 10
    assert np.all(table.speed[approach] <= 0.95 + 1e-12)
    assert np.all(table.speed[approach] >= 0.0)
    assert np.all(np.diff(table.station[approach]) >= 0.0)
    assert np.all(table.station[approach] <= STOP_STATION_M)
    assert np.all(table.speed <= 20.0 + 1e-12)


def test_csv_path_without_a_dwell_column_gives_the_same_plateau_and_times():
    coypu_table = bake_run_table(_coypu_run(with_dwell_array=True))
    csv_run = _coypu_run(with_dwell_array=False)
    assert csv_run.stops == (Stop(station_m=STOP_STATION_M, dwell_s=COYPU_DWELL_S),)

    csv_table = bake_run_table(csv_run)
    assert csv_table.stop_times == coypu_table.stop_times
    for got, expected in (
        (csv_table.station, coypu_table.station),
        (csv_table.speed, coypu_table.speed),
        (csv_table.accel, coypu_table.accel),
        (csv_table.f_traction, coypu_table.f_traction),
        (csv_table.f_braking, coypu_table.f_braking),
        (csv_table.f_resistance, coypu_table.f_resistance),
    ):
        assert np.array_equal(got, expected)


def test_reverse_run_gives_its_plateau():
    run = _coypu_run(reverse=True)
    assert run.direction == RunDirection.REVERSE
    table = bake_run_table(run)
    grid = _grid(table, 60.0)

    assert table.direction == RunDirection.REVERSE
    assert table.stop_times == (StopTime(arrive_s=12.0, depart_s=42.0),)
    _assert_plateau_on_stand(table, grid, table.stop_times[0], STOP_STATION_M)

    approach = (grid >= 10.0) & (grid < 12.0)
    assert np.all(table.speed[approach] <= 0.95 + 1e-12)
    assert np.all(np.diff(table.station[approach]) <= 0.0)
    assert np.all(table.station[approach] >= STOP_STATION_M)


def test_stop_with_no_dwell_row_has_no_times_and_no_plateau_and_no_exception():
    base = _coypu_run()
    missing = Stop(station_m=700.0, dwell_s=COYPU_DWELL_S)  # no source row at 700 m
    too_long = Stop(station_m=STOP_STATION_M, dwell_s=45.0)  # the step into 500 m is 32 s, not 45 s
    not_a_stop = Stop(station_m=STOP_STATION_M, dwell_s=0.0)  # no dwell at all
    run = replace(base, stops=(missing, too_long, not_a_stop))

    table = bake_run_table(run)
    assert table.stop_times == (None, None, None)
    assert len(table.stops) == 3
    grid = _grid(table, 60.0)
    # No stand is made, so the bake is today's plain np.interp of the source, everywhere.
    assert np.array_equal(table.speed, np.interp(grid, run.time_s, run.speed_ms))
    assert np.array_equal(table.station, np.interp(grid, run.time_s, run.station_m))
    assert np.all(table.speed[np.abs(grid - 11.0) < 1e-9] > 0.5)


def test_stop_with_zero_dwell_and_empty_stops_have_no_times():
    base = _coypu_run()
    assert bake_run_table(replace(base, stops=())).stop_times == ()
    zero = bake_run_table(replace(base, stops=(Stop(station_m=STOP_STATION_M, dwell_s=0.0),)))
    assert zero.stop_times == (None,)


def test_stop_at_station_zero_stands_at_station_zero_not_at_some_other_zero():
    # The station column's stand is the dwell station, so a stop at 0 m must stand at 0 m, and the zero stand
    # of the other columns must not be mistaken for it.
    raw = coypu_dwell_raw()
    raw["station_m"] = raw["station_m"] - STOP_STATION_M
    run = normalise_run(
        raw["station_m"],
        raw["time_s"],
        raw["speed_ms"],
        raw["accel_ms2"],
        f_traction_kn=raw["f_traction_kn"],
        f_braking_kn=raw["f_braking_kn"],
        f_resistance_kn=raw["f_resistance_kn"],
        dwell_s=raw["dwell_s"],
    )
    table = bake_run_table(run)
    grid = _grid(table, 60.0)
    stop = _stop_index(table, 0.0)
    stand = _in_stand(grid, table.stop_times[stop])
    assert np.any(stand)
    assert np.all(table.station[stand] == 0.0)
    assert np.all(table.speed[stand] == 0.0)
    approach = (grid >= 10.0) & (grid < 12.0)
    assert np.all(table.station[approach] < 0.0) and np.all(table.station[approach] >= -1.0)


def test_dwell_equal_to_its_step_puts_the_arrival_knot_after_the_previous_row():
    # The step into the stop is 32 s and the dwell is 32 s: the arrival is exactly row 1's time (10 s).
    raw = coypu_dwell_raw()
    raw["dwell_s"] = np.array([0.0, 0.0, 32.0, 0.0, 0.0])
    run = normalise_run(
        raw["station_m"],
        raw["time_s"],
        raw["speed_ms"],
        raw["accel_ms2"],
        f_traction_kn=raw["f_traction_kn"],
        f_braking_kn=raw["f_braking_kn"],
        f_resistance_kn=raw["f_resistance_kn"],
        dwell_s=raw["dwell_s"],
    )
    table = bake_run_table(run)
    assert table.stop_times == (StopTime(arrive_s=10.0, depart_s=42.0),)
    grid = _grid(table, 60.0)
    late_stand = (grid >= 10.0 + 1e-9) & (grid < 42.0)
    assert np.any(late_stand)
    assert np.all(table.station[late_stand] == STOP_STATION_M)
    assert np.all(table.speed[late_stand] == 0.0)
    at_row_one = np.nonzero(np.abs(grid - 10.0) < 1e-9)[0]
    assert at_row_one.size >= 1
    assert table.station[at_row_one[0]] == pytest.approx(499.0, abs=1e-9)
    assert table.speed[at_row_one[0]] == pytest.approx(0.95, abs=1e-9)


def test_dwell_of_one_float_gets_no_stand_and_the_bake_is_todays():
    # A dwell this small leaves no float strictly between its arrival knot and its departure knot.
    raw = coypu_dwell_raw()
    raw["dwell_s"] = np.array([0.0, 0.0, 1e-15, 0.0, 0.0])
    run = normalise_run(
        raw["station_m"],
        raw["time_s"],
        raw["speed_ms"],
        raw["accel_ms2"],
        f_traction_kn=raw["f_traction_kn"],
        f_braking_kn=raw["f_braking_kn"],
        f_resistance_kn=raw["f_resistance_kn"],
        dwell_s=raw["dwell_s"],
    )
    table = bake_run_table(run)
    assert table.stop_times == (None,)
    grid = _grid(table, 60.0)
    for column, source in ((table.station, run.station_m), (table.speed, run.speed_ms)):
        assert np.array_equal(column, np.interp(grid, run.time_s, source))


# --- T-149 review round 3: the station tolerance, one row per stop, and the pinned stand values -------------


def _run_from(raw: dict[str, np.ndarray], *, with_dwell_array: bool = True):
    return normalise_run(
        raw["station_m"],
        raw["time_s"],
        raw["speed_ms"],
        raw["accel_ms2"],
        f_traction_kn=raw.get("f_traction_kn"),
        f_braking_kn=raw.get("f_braking_kn"),
        f_resistance_kn=raw.get("f_resistance_kn"),
        dwell_s=raw.get("dwell_s") if with_dwell_array else None,
    )


def _shifted_kralupy_run(kralupy_project, shift_m: float):
    run = kralupy_project.kinematics_run(0)
    return replace(run, stops=tuple(replace(stop, station_m=stop.station_m + shift_m) for stop in run.stops))


@pytest.mark.parametrize("shift_m", [0.3, -0.4, 0.9, 1.4])
def test_kralupy_stops_within_the_station_tolerance_all_stand(kralupy_project, shift_m):
    reference = bake_run_table(kralupy_project.kinematics_run(0)).stop_times
    table = bake_run_table(_shifted_kralupy_run(kralupy_project, shift_m))
    assert table.stop_times == reference
    assert len(table.stop_times) == 6 and all(times is not None for times in table.stop_times)
    grid = _grid(table, kralupy_project.kinematics_run(0).time_s[-1])
    _assert_plateau_on_stand(table, grid, table.stop_times[0], 376.0)


@pytest.mark.parametrize("shift_m", [1.6, -1.6, 2.0])
def test_kralupy_stops_beyond_the_station_tolerance_none_stands(kralupy_project, shift_m):
    table = bake_run_table(_shifted_kralupy_run(kralupy_project, shift_m))
    assert table.stop_times == (None,) * 6


def test_a_dwell_row_serves_a_stop_only_within_the_station_tolerance():
    # The dwell row sits at 101.4 m: a stop 1.4 m away takes it, one 1.6 m away does not.
    stations, times = [0, 100.4, 101.4, 102.4, 300], [0, 10, 42, 43, 100]
    raw = _raw_run(stations, times, [10, 1, 0, 1, 10], [0, 0, 30, 0, 0])
    near = replace(_run_from(raw), stops=(Stop(station_m=100.0, dwell_s=30.0),))
    far = replace(_run_from(raw), stops=(Stop(station_m=99.8, dwell_s=30.0),))
    assert bake_run_table(near).stop_times == (StopTime(arrive_s=12.0, depart_s=42.0),)
    assert bake_run_table(far).stop_times == (None,)


def _raw_run(station_m, time_s, speed_ms, dwell_s) -> dict[str, np.ndarray]:
    n = len(station_m)
    return {
        "station_m": np.array(station_m, dtype=float),
        "time_s": np.array(time_s, dtype=float),
        "speed_ms": np.array(speed_ms, dtype=float),
        "accel_ms2": np.zeros(n),
        "dwell_s": np.array(dwell_s, dtype=float),
    }


def test_reverse_run_two_stops_both_stand():
    # Down the line: the stop at 300 m is passed first, then the one at 200 m.
    raw = _raw_run(
        [600, 301, 300, 299, 201, 200, 199, 100],
        [0, 10, 42, 43.2, 100, 132, 133.2, 200],
        [10, 0.95, 0, 1.6, 10, 0, 1.6, 10],
        [0, 0, 30, 0, 0, 30, 0, 0],
    )
    run = _run_from(raw)
    assert run.direction == RunDirection.REVERSE
    table = bake_run_table(run)
    by_station = {stop.station_m: times for stop, times in zip(table.stops, table.stop_times, strict=True)}
    assert by_station == {
        300.0: StopTime(arrive_s=12.0, depart_s=42.0),
        200.0: StopTime(arrive_s=102.0, depart_s=132.0),
    }
    grid = _grid(table, 200.0)
    _assert_plateau_on_stand(table, grid, by_station[300.0], 300.0)
    _assert_plateau_on_stand(table, grid, by_station[200.0], 200.0)


def test_zero_dwell_stop_does_not_consume_the_row():
    # A zero-dwell stop at the same station as a real one comes first in `stops`: the real stop keeps its row.
    stations, times = [0, 99, 100, 101, 300], [0, 10, 42, 43, 100]
    raw = _raw_run(stations, times, [10, 1, 0, 1, 10], [0, 0, 30, 0, 0])
    run = replace(
        _run_from(raw), stops=(Stop(station_m=100.0, dwell_s=0.0), Stop(station_m=100.0, dwell_s=30.0))
    )
    table = bake_run_table(run)
    assert table.stop_times == (None, StopTime(arrive_s=12.0, depart_s=42.0))


def test_the_first_stop_in_station_order_takes_a_shared_dwell_row():
    # One dwell row at 101.4 m, within 1.5 m of the stops at 100 m and 102 m: the first in station order wins.
    stations, times = [0, 100.4, 101.4, 102.4, 300], [0, 10, 42, 43, 100]
    raw = _raw_run(stations, times, [10, 1, 0, 1, 10], [0, 0, 30, 0, 0])
    run = replace(
        _run_from(raw), stops=(Stop(station_m=100.0, dwell_s=30.0), Stop(station_m=102.0, dwell_s=30.0))
    )
    table = bake_run_table(run)
    assert table.stop_times == (StopTime(arrive_s=12.0, depart_s=42.0), None)


def test_two_stops_on_one_dwell_row_give_the_second_none():
    raw = coypu_dwell_raw()
    raw["station_m"] = raw["station_m"] - 489.0  # the dwell row now lies at 11 m
    run = replace(
        _run_from(raw), stops=(Stop(station_m=11.0, dwell_s=30.0), Stop(station_m=11.0, dwell_s=20.0))
    )
    table = bake_run_table(run)
    assert table.stop_times == (StopTime(arrive_s=12.0, depart_s=42.0), None)
    grid = _grid(table, 60.0)
    stand = (grid >= 12.0 + 1e-9) & (grid < 42.0)
    assert np.any(stand)
    assert np.all(table.station[stand] == 11.0)
    assert np.all(table.speed[stand] == 0.0)


def test_station_passed_twice_gives_each_stop_its_own_row():
    table = bake_run_table(_run_from(station_passed_twice_raw()))
    assert table.stop_times == (
        StopTime(arrive_s=12.0, depart_s=42.0),
        StopTime(arrive_s=103.0, depart_s=133.0),
    )
    grid = _grid(table, 200.0)
    _assert_plateau_on_stand(table, grid, table.stop_times[1], 20.0)


def test_flat_csv_standstill_gives_three_stops_three_rows():
    run = normalise_run(
        flat_standstill_csv_raw()["station_m"],
        flat_standstill_csv_raw()["time_s"],
        flat_standstill_csv_raw()["speed_ms"],
        flat_standstill_csv_raw()["accel_ms2"],
    )
    assert len(run.stops) == 3
    table = bake_run_table(run)
    assert table.stop_times == (
        StopTime(arrive_s=2.0, depart_s=7.0),
        StopTime(arrive_s=7.0, depart_s=12.0),
        StopTime(arrive_s=12.0, depart_s=17.0),
    )


def test_stops_with_20_and_30_second_dwells_both_stand():
    # A 20 s stop beside a 30 s stop: the shortest dwell sets the search, so a `max` drops the 20 s stop.
    table = bake_run_table(_run_from(two_stop_raw()))
    assert table.stop_times == (
        StopTime(arrive_s=12.0, depart_s=42.0),
        StopTime(arrive_s=102.0, depart_s=122.0),
    )


def test_dwell_row_at_0_3_m_per_s_stands_at_zero_speed():
    # The 30 s stop's dwell row runs at 0.3 m/s; its stand must still read 0 m/s, as must the 20 s stand's.
    table = bake_run_table(_run_from(two_stop_raw()))
    grid = _grid(table, 150.0)
    _assert_plateau_on_stand(table, grid, table.stop_times[0], 100.0)
    _assert_plateau_on_stand(table, grid, table.stop_times[1], 200.0)


def test_duplicate_timestamp_after_a_dwell_row_collapses_it_and_the_stop_reports_none():
    table = bake_run_table(_run_from(duplicate_time_after_dwell_raw()))
    assert table.stop_times == (None,)


def test_grid_sample_exactly_at_arrival_reads_the_previous_row_when_dwell_equals_step():
    raw = coypu_dwell_raw()
    raw["dwell_s"] = np.array([0.0, 0.0, 32.0, 0.0, 0.0])
    table = bake_run_table(_run_from(raw), dt=1.0)
    assert table.dt == 1.0
    assert table.stop_times == (StopTime(arrive_s=10.0, depart_s=42.0),)
    assert table.station[10] == 499.0 and table.speed[10] == 0.95  # grid t = 10.0, the row before the stop
    assert table.station[11] == STOP_STATION_M and table.speed[11] == 0.0
