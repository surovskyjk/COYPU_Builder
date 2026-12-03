"""Baking a `KinematicsRun` into a time-uniform table the client indexes in O(1) at 60 Hz (ADR 0007)."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from coypu_builder.domain.kinematics.run import STATION_EPSILON_M_DEFAULT, KinematicsRun, RunDirection, Stop


@dataclass(frozen=True)
class StopTime:
    """When a train stands at a stop, on the table's time axis (which starts at 0): it is at the station from
    `arrive_s` until `depart_s`."""

    arrive_s: float
    depart_s: float


@dataclass(frozen=True)
class RunTable:
    """Time-uniform resample of a `KinematicsRun`; the client indexes it in O(1) at 60 Hz (ADR 0007)."""

    dt: float
    time_start: float  # always 0.0 for now, kept explicit for future partial tables
    station: np.ndarray  # (m,)
    speed: np.ndarray  # (m,)
    accel: np.ndarray  # (m,)
    f_traction: np.ndarray | None
    f_braking: np.ndarray | None
    f_resistance: np.ndarray | None
    direction: RunDirection
    stops: tuple[Stop, ...]
    stop_times: tuple[StopTime | None, ...]  # index-aligned with `stops`; None when the stop has no dwell row

    def __len__(self) -> int:
        return len(self.station)

    @property
    def duration(self) -> float:
        return self.time_start + self.dt * (len(self) - 1)


def _collapse_duplicate_times(time_s: np.ndarray, *columns: np.ndarray | None) -> list[np.ndarray | None]:
    """Keep the last sample of every run of equal (non-decreasing, possibly repeated) time values, so
    `np.interp` receives a strictly increasing x-array."""
    keep = np.concatenate([np.diff(time_s) > 0.0, [True]]) if len(time_s) > 1 else np.array([True])
    return [time_s[keep]] + [None if c is None else c[keep] for c in columns]


@dataclass(frozen=True)
class _Dwell:
    """A stop's dwell row `row` (index into the collapsed source arrays) and the stand it makes."""

    row: int
    times: StopTime


def _dwell_rows(
    time_u: np.ndarray, station_u: np.ndarray, stops: Sequence[Stop], direction: RunDirection
) -> list[_Dwell | None]:
    """Assign each stop a dwell row, one row per stop, in the order the stops lie along the run.

    A dwell row is a row `i >= 1` whose step `t[i] - t[i-1]` holds the stop's dwell. Stops are taken by
    station in the run's direction, ties in their order in `stops`. Each takes the nearest such row within
    `STATION_EPSILON_M_DEFAULT` that comes after the previous stop's row in time; a stop with none reports
    None.
    """
    dwells: list[_Dwell | None] = [None] * len(stops)
    order = sorted(
        (n for n, stop in enumerate(stops) if stop.dwell_s > 0.0),
        key=lambda n: (int(direction) * stops[n].station_m, n),
    )
    if len(time_u) < 2 or not order:
        return dwells
    shortest = min(stops[n].dwell_s for n in order)
    long_steps = np.flatnonzero(np.diff(time_u) >= shortest)
    rows = long_steps + 1
    steps = time_u[rows] - time_u[long_steps]
    row_station = station_u[rows]
    previous_row = 0
    for n in order:
        stop = stops[n]
        distance = np.abs(row_station - stop.station_m)
        eligible = np.flatnonzero(
            (rows > previous_row) & (steps >= stop.dwell_s) & (distance <= STATION_EPSILON_M_DEFAULT)
        )
        if eligible.size == 0:
            continue
        pick = int(eligible[np.argmin(distance[eligible])])
        row = int(rows[pick])
        depart = float(time_u[row])
        dwells[n] = _Dwell(row=row, times=StopTime(arrive_s=depart - stop.dwell_s, depart_s=depart))
        previous_row = row
    return dwells


def _arrival_knot(time_u: np.ndarray, dwell: _Dwell) -> float:
    """The time of a stop's arrival knot: `arrive_s`, moved up one float if it would sit on row `i-1`'s time,
    so that the knots stay strictly increasing."""
    return max(dwell.times.arrive_s, math.nextafter(float(time_u[dwell.row - 1]), math.inf))


def _drawable(time_u: np.ndarray, found: Sequence[_Dwell | None]) -> list[_Dwell | None]:
    """Drop the stands that cannot be drawn: a dwell of one float or less leaves no float strictly between its
    arrival knot and its departure knot. Such a stop gets no stand and no knots, so it reports None."""
    kept: list[_Dwell | None] = []
    for dwell in found:
        fits = dwell is not None and (
            math.nextafter(dwell.times.depart_s, -math.inf) > _arrival_knot(time_u, dwell)
        )
        kept.append(dwell if fits else None)
    return kept


def bake_run_table(run: KinematicsRun, dt: float = 0.05) -> RunTable:
    """Resample the run onto a uniform grid, with each stop's stand drawn as two knots before its dwell row.

    For a dwell row `i` the knots are `arrive` (the arrival, moved up one float if it would sit on `t[i-1]`)
    and `nextafter(depart, -inf)`, both holding the stand: the dwell row's station, 0 for every other column.
    Row `i` keeps its departure values at `depart`. `np.interp` then gives the approach from row `i-1` to the
    arrival, the exact stand on `[arrive, depart)`, and today's values everywhere else.
    """
    time_u, station_u, speed_u, accel_u, trac_u, brake_u, res_u = _collapse_duplicate_times(
        run.time_s,
        run.station_m,
        run.speed_ms,
        run.accel_ms2,
        run.f_traction_kn,
        run.f_braking_kn,
        run.f_resistance_kn,
    )

    duration = float(time_u[-1])
    n_intervals = max(1, round(duration / dt)) if duration > 0.0 and len(time_u) > 1 else 0
    dt_actual = duration / n_intervals if n_intervals > 0 else dt
    n_rows = n_intervals + 1

    grid_t = np.arange(n_rows, dtype=np.float64) * dt_actual
    grid_t[-1] = duration  # remove float round-off drift; the last row must land exactly on the source end

    dwells = _drawable(time_u, _dwell_rows(time_u, station_u, run.stops, run.direction))
    stop_times = tuple(None if d is None else d.times for d in dwells)

    by_row = {d.row: d for d in dwells if d is not None}
    rows = np.array(sorted(by_row), dtype=np.intp)
    arrive_t = np.array([_arrival_knot(time_u, by_row[row]) for row in rows.tolist()], dtype=np.float64)
    depart_t = np.nextafter(time_u[rows], -np.inf)
    at = np.repeat(rows, 2)
    time_ext = np.insert(time_u, at, np.column_stack([arrive_t, depart_t]).ravel())
    stand_station = np.repeat(station_u[rows], 2)
    stand_zero = np.zeros(at.size)

    def column(values: np.ndarray | None, stand: np.ndarray) -> np.ndarray | None:
        return None if values is None else np.interp(grid_t, time_ext, np.insert(values, at, stand))

    return RunTable(
        dt=dt_actual,
        time_start=0.0,
        station=column(station_u, stand_station),
        speed=column(speed_u, stand_zero),
        accel=column(accel_u, stand_zero),
        f_traction=column(trac_u, stand_zero),
        f_braking=column(brake_u, stand_zero),
        f_resistance=column(res_u, stand_zero),
        direction=run.direction,
        stops=run.stops,
        stop_times=stop_times,
    )
