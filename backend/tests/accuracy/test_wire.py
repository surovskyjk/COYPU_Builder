"""What the client is given (T-309, contract 2): the frame table's stations and positions far from the base
point, in the 32 bits of the wire, against the second method."""

from __future__ import annotations

import numpy as np

from accuracy.cases import GRID_E, GRID_N, far_line, main_line
from accuracy.check import within
from coypu_kernel.crs import BasePoint, points_to_godot
from coypu_kernel.sampling import bake_frame_table
from coypu_server.handlers import _station_blobs


def test_the_stations_a_client_adds_up_are_the_stations_at_400_km():
    table = bake_frame_table(far_line().alignment, spacing_m=7.3)
    blobs = _station_blobs(table.station)
    assert {blob.dtype for blob in blobs.values()} == {np.dtype(np.float32)}
    alone = np.abs(blobs["station"].astype(np.float64) - table.station).max()
    assert alone > 0.01  # what one number of 32 bits leaves out this far along a line
    both = blobs["station"].astype(np.float64) + blobs["station_rest"].astype(np.float64)
    within("the stations a client reads at 400 km", 1e3 * float(np.abs(both - table.station).max()), 0.001)


def test_a_drawn_position_is_within_a_millimetre_up_to_16_km_from_the_base_point():
    base = BasePoint(GRID_E, GRID_N, 200.0)
    for name, case, need in (("near", main_line(), 0.4), ("30 km away", far_line(), 1.7)):
        chain = case.chain
        stations = [chain.station + (chain.end - chain.station) * k / 30 for k in range(31)]
        exact = np.array([[*chain.at(s)[:2], 0.0] for s in stations]) - [base.easting, base.northing, 0.0]
        points = np.column_stack([case.alignment.horizontal.point(np.array(stations)), np.zeros(31)])
        drawn = points_to_godot(points, base).astype(np.float64)
        apart = np.hypot(drawn[:, 0] - exact[:, 0], -drawn[:, 2] - exact[:, 1])
        within(f"a drawn position {name}", 1e3 * float(apart.max()), need)
