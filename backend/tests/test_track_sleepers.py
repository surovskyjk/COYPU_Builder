"""T-224 A, contract 2: the sleeper stations of a track, one rule for the IFC export and the client.


`shared/golden/sleepers.json` pins four cases (a plain track, an off-grid start, two closed excluded ranges
and a chunk boundary that falls exactly on a sleeper). The client's `SleeperField` reads the same file.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from coypu_design.track import (
    DEFAULT_SPACING_M,
    RAIL_FOOT_DEPTH_M,
    SLEEPER_DROP_M,
    SLEEPER_HEIGHT_M,
    SLEEPER_LENGTH_M,
    SLEEPER_TOP_ABOVE_BALLAST_M,
    SLEEPER_WIDTH_M,
    in_chunk,
    sleeper_grid,
    sleeper_stations,
)

GOLDEN = Path(__file__).resolve().parents[2] / "shared" / "golden" / "sleepers.json"
TOL = 1e-9


def _golden() -> dict:
    return json.loads(GOLDEN.read_text(encoding="utf-8"))


def _case(name: str) -> dict:
    return next(item for item in _golden()["cases"] if item["name"] == name)


@pytest.mark.parametrize("item", _golden()["cases"], ids=lambda item: item["name"])
def test_the_stations_of_each_golden_case_are_the_golden_stations(item):
    stations = sleeper_grid(
        item["station_start"],
        item["station_end"],
        item["spacing_m"],
        [tuple(pair) for pair in item["excluded"]],
    )
    assert len(stations) == len(item["stations"])
    assert np.allclose(stations, item["stations"], rtol=0.0, atol=TOL)


@pytest.mark.parametrize("item", _golden()["cases"], ids=lambda item: item["name"])
def test_every_station_is_station_start_plus_k_times_the_spacing(item):
    stations = sleeper_grid(
        item["station_start"],
        item["station_end"],
        item["spacing_m"],
        [tuple(pair) for pair in item["excluded"]],
    )
    start, spacing = item["station_start"], item["spacing_m"]
    k = np.rint((stations - start) / spacing)
    assert np.allclose(stations, start + k * spacing, rtol=0.0, atol=TOL)


@pytest.mark.parametrize("item", _golden()["cases"], ids=lambda item: item["name"])
def test_the_chunks_of_each_golden_case_partition_its_stations(item):
    stations = np.array(item["stations"], dtype=np.float64)
    seen = np.zeros(len(stations), dtype=int)
    for chunk in item["chunks"]:
        mask = in_chunk(stations, chunk["lo"], chunk["hi"], chunk["last"])
        assert list(np.flatnonzero(mask)) == chunk["indices"]
        seen += mask
    assert np.all(seen == 1)


def test_a_station_on_a_chunk_boundary_starts_the_next_chunk():
    # 417 * 0.6 is 250.2. Accumulating the pitch gives 250.19999999999834, which would drop the sleeper into
    # the first chunk:
    # this case kills the accumulated-station mutant.
    item = _case("chunk_boundary")
    stations = np.array(item["stations"], dtype=np.float64)
    boundary = item["chunks"][0]["hi"]
    assert stations[417] == pytest.approx(boundary, abs=TOL)
    assert not in_chunk(stations, 0.0, boundary, False)[417]
    assert in_chunk(stations, boundary, 500.0, True)[417]


def test_an_accumulated_pitch_would_move_a_sleeper_across_the_boundary():
    accumulated = 0.0
    for _ in range(417):
        accumulated += 0.6
    assert accumulated < 250.2 - 1e-12
    assert 417 * 0.6 == pytest.approx(250.2, abs=TOL)


def test_a_closed_excluded_range_removes_both_end_stations():
    # 61.2 = 102 * 0.6 is the closed end of [60, 61.2]: it has no sleeper. A range treated as open would keep
    # it:
    # this kills the open-range mutant.
    item = _case("excluded")
    stations = sleeper_grid(0.0, 120.0, 0.6, [(10.2, 20.4), (60.0, 61.2)])
    assert not np.any(np.isclose(stations, 61.2, rtol=0.0, atol=TOL))
    assert not np.any(np.isclose(stations, 60.0, rtol=0.0, atol=TOL))
    assert len(stations) == len(item["stations"]) == 180


def test_the_last_chunk_takes_the_track_end_and_others_do_not():
    stations = np.array([0.0, 50.0, 100.0])
    assert list(np.flatnonzero(in_chunk(stations, 0.0, 100.0, True))) == [0, 1, 2]
    assert list(np.flatnonzero(in_chunk(stations, 0.0, 100.0, False))) == [0, 1]


def test_a_spacing_that_is_not_positive_is_refused():
    with pytest.raises(ValueError):
        sleeper_grid(0.0, 10.0, 0.0)


def test_an_empty_track_has_no_stations():
    assert len(sleeper_grid(10.0, 5.0)) == 0


def test_the_default_spacing_and_sleeper_size_are_the_golden_constants():
    golden = _golden()
    assert DEFAULT_SPACING_M == golden["default_spacing_m"]
    sleeper = golden["sleeper"]
    assert SLEEPER_LENGTH_M == sleeper["length_m"]
    assert SLEEPER_WIDTH_M == sleeper["width_m"]
    assert SLEEPER_HEIGHT_M == sleeper["height_m"]
    assert RAIL_FOOT_DEPTH_M == sleeper["rail_foot_depth_m"]
    assert SLEEPER_TOP_ABOVE_BALLAST_M == sleeper["top_above_ballast_m"]
    assert SLEEPER_DROP_M == pytest.approx(sleeper["drop_m"], abs=TOL)


def test_kralupy_stations_are_the_grid_of_its_whole_track(kralupy):
    aln = kralupy.alignment
    stations = sleeper_stations(aln)
    expected = sleeper_grid(aln.station_start, aln.station_end, DEFAULT_SPACING_M)
    assert len(stations) == len(expected) == 30309
    assert np.array_equal(stations, expected)
    k = np.rint((stations - aln.station_start) / DEFAULT_SPACING_M)
    assert np.allclose(stations, aln.station_start + k * DEFAULT_SPACING_M, rtol=0.0, atol=TOL)
