"""T-156 A2, the A1 carry-overs of the grid window rule: the east-side mirror (W4), grids of one to fifteen
finite cells (W7), thin strip grids (W18), and the bounded memory of the window: the running sixteen nearest
cells are kept over row bands, so a window grown over a large hole costs a band, not the whole window.
Synthetic grids only."""

from __future__ import annotations

import math
import tracemalloc

import numpy as np
import pytest

from coypu_builder.domain.terrain import TerrainGrid
from coypu_builder.io.sources import runner


def _brute_grid_median(grid: TerrainGrid, east: float, north: float) -> float:
    rows, cols = np.nonzero(np.isfinite(grid.heights))
    cell_east = grid.origin_e + (cols + 0.5) * grid.cell_e
    cell_north = grid.origin_n - (rows + 0.5) * grid.cell_n
    nearest = np.argsort((cell_east - east) ** 2 + (cell_north - north) ** 2)[:16]
    return float(np.median(grid.heights[rows[nearest], cols[nearest]]))


def test_the_east_side_mirror_of_the_grown_window_gives_the_brute_force_sixteen_nearest_cells():
    """The west-side window test mirrored about the grid's centre line (x = 20 - x, column c = 19 - c):
    the sixteenth cell lies beyond the window's east edge, so the window must grow to be exact (W4)."""
    rng = np.random.default_rng(9)
    heights = rng.uniform(0.0, 100.0, (20, 20))
    x, y = 20.0 - 9.02, -1.1
    window = [(r, c) for r in range(0, 4) for c in range(8, 13)]
    nearest = sorted(window, key=lambda rc: math.hypot(rc[1] + 0.5 - x, -(rc[0] + 0.5) - y))[:16]
    for rc in window:
        if rc not in nearest:
            heights[rc] = np.nan
    grid = TerrainGrid(origin_e=0.0, origin_n=0.0, cell_e=1.0, cell_n=1.0, heights=heights)
    assert runner._grid_median(grid, x, y) == pytest.approx(_brute_grid_median(grid, x, y), abs=1e-9)


@pytest.mark.parametrize("count", range(1, 16))
def test_a_grid_with_one_to_fifteen_finite_cells_gives_the_median_of_all_of_them(count):
    rng = np.random.default_rng(count)
    heights = np.full((9, 11), np.nan)
    heights.flat[rng.choice(heights.size, size=count, replace=False)] = rng.uniform(0.0, 100.0, count)
    grid = TerrainGrid(origin_e=0.0, origin_n=0.0, cell_e=1.0, cell_n=1.0, heights=heights)
    expected = float(np.median(heights[np.isfinite(heights)]))
    for east, north in [(0.3, -0.4), (10.6, -8.2), (5.5, -4.5), (0.0, 0.0)]:
        assert runner._grid_median(grid, east, north) == pytest.approx(expected, abs=1e-9)


@pytest.mark.parametrize("shape", [(1, 400), (400, 1), (2, 300)])
def test_a_thin_strip_grid_gives_the_brute_force_sixteen_nearest_cells(shape):
    rng = np.random.default_rng(shape[0] * 1000 + shape[1])
    heights = rng.uniform(0.0, 100.0, shape)
    heights[rng.uniform(size=shape) < 0.4] = np.nan
    grid = TerrainGrid(origin_e=1000.0, origin_n=2000.0, cell_e=2.0, cell_n=1.5, heights=heights)
    rows, cols = shape
    queries = [(rng.uniform(0, rows), rng.uniform(0, cols)) for _ in range(60)] + [
        (0.0, 0.0),
        (rows - 1, cols - 1),
    ]
    for row, col in queries:
        east = grid.origin_e + (col + 0.37) * grid.cell_e
        north = grid.origin_n - (row + 0.41) * grid.cell_n
        assert runner._grid_median(grid, east, north) == pytest.approx(
            _brute_grid_median(grid, east, north), abs=1e-9
        ), (row, col)


def _scattered(seed: int) -> TerrainGrid:
    rng = np.random.default_rng(seed)
    heights = rng.uniform(0.0, 100.0, (60, 50))
    heights[rng.uniform(size=heights.shape) < 0.3] = np.nan
    heights[:8, :8] = np.nan
    heights[40:52, 30:45] = np.nan
    return TerrainGrid(origin_e=1000.0, origin_n=2000.0, cell_e=2.0, cell_n=1.5, heights=heights)


@pytest.mark.parametrize("band", [50, 150, 1 << 20])
def test_the_row_band_size_does_not_change_the_answer(monkeypatch, band):
    grid = _scattered(3)
    rng = np.random.default_rng(4)
    queries = [(rng.uniform(0, 60), rng.uniform(0, 50)) for _ in range(120)]
    expected = [
        _brute_grid_median(grid, grid.origin_e + c * grid.cell_e, grid.origin_n - r * grid.cell_n)
        for r, c in queries
    ]
    monkeypatch.setattr(runner, "_BAND_CELLS", band)
    for (row, col), want in zip(queries, expected, strict=True):
        east = grid.origin_e + col * grid.cell_e
        north = grid.origin_n - row * grid.cell_n
        assert runner._grid_median(grid, east, north) == pytest.approx(want, abs=1e-9), (row, col)


def test_a_dense_grid_is_exact_in_at_most_two_windows():
    rng = np.random.default_rng(12)
    grid = TerrainGrid(
        origin_e=0.0, origin_n=0.0, cell_e=1.0, cell_n=1.0, heights=rng.uniform(0.0, 100.0, (300, 300))
    )
    steps = [
        runner._grid_median_steps(grid, 150.0 + offset, -150.0 - offset)[1] for offset in (0.0, 0.31, 0.77)
    ]
    assert max(steps) <= 2


def test_an_all_nodata_grid_grows_its_window_in_eleven_steps_to_the_whole_grid():
    """From the centre cell of a 4096 x 4096 grid the window's radius doubles from 2 to 2048: 11 windows,
    and only then covers the grid; no cell is finite, so the answer is NaN."""
    grid = TerrainGrid(
        origin_e=0.0, origin_n=0.0, cell_e=1.0, cell_n=1.0, heights=np.full((4096, 4096), np.nan)
    )
    value, steps = runner._grid_median_steps(grid, 2048.5, -2048.5)
    assert math.isnan(value)
    assert steps == 11


def test_a_window_grown_over_a_large_hole_stays_within_a_band_of_memory():
    """The query sits in a disc of nodata of radius 1500 in a 4000 x 4000 grid, so its window has to cover the
    disc's edge and holds millions of finite cells. Read in one band the window takes about 400 MiB of index
    arrays; in row bands it takes about 56 MiB (measured), so the bound of 128 MiB separates the two."""
    size = 4000
    heights = np.ones((size, size))
    rows, cols = np.ogrid[:size, :size]
    centre = size / 2
    heights[(rows - centre) ** 2 + (cols - centre) ** 2 < 1500.0**2] = np.nan
    grid = TerrainGrid(origin_e=0.0, origin_n=float(size), cell_e=1.0, cell_n=1.0, heights=heights)
    tracemalloc.start()
    try:
        value, steps = runner._grid_median_steps(grid, centre + 0.5, size - centre - 0.5)
        _current, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert value == pytest.approx(1.0)
    assert steps > 1
    assert peak < 128 * 1024 * 1024
