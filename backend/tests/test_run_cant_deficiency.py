"""T-328: the cant deficiency of a train along a track, against the formula worked by hand. Its column in
`run.get` is tested in `test_server_runs.py`."""

from __future__ import annotations

import numpy as np
import pytest

from coypu_design.checks.speed import deficiency, deficiency_along
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.geometry.arc import CircularArc
from coypu_kernel.geometry.cant import CantProfile
from coypu_kernel.geometry.horizontal import HorizontalAlignment
from coypu_kernel.geometry.line import Line
from coypu_kernel.geometry.vertical import VerticalAlignment

RADIUS_M = 300.0
CANT_MM = 100.0
SPEED_MS = 20.0  # 72 km/h


def _track(turn: int, base_mm: float) -> Alignment:
    """100 m of straight, then 200 m of a left (+1) or a right (−1) curve, all with 100 mm of cant."""
    straight = Line(0.0, 0.0, 0.0, 100.0)
    arc = CircularArc(*straight.end, straight.heading_end, 200.0, turn / RADIUS_M)
    cant = CantProfile(np.array([0.0, 300.0]), np.full(2, CANT_MM), superelevation_base_mm=base_mm)
    return Alignment(
        name="t",
        horizontal=HorizontalAlignment((straight, arc)),
        vertical=VerticalAlignment.constant(200.0, 0.0, 300.0),
        cant=cant,
    )


@pytest.mark.parametrize("turn", [1, -1])
@pytest.mark.parametrize("base_mm", [1500.0, 1065.0])
def test_a_curve_a_straight_and_a_stand_by_hand(turn, base_mm):
    track = _track(turn, base_mm)
    found = deficiency_along(
        track, np.array([50.0, 200.0, 200.0, 301.5]), np.array([SPEED_MS, SPEED_MS, 0.0, SPEED_MS])
    )
    # 11.8 · 72² / 300 = 203.9 mm balances the speed at a base of 1500 mm, and in proportion to another base
    balance = 11.8 * 72.0**2 / RADIUS_M * base_mm / 1500.0
    assert found == pytest.approx([-CANT_MM, balance - CANT_MM, -CANT_MM, balance - CANT_MM], abs=1e-6)
    assert found[1] == pytest.approx(deficiency(72.0, RADIUS_M, CANT_MM, base_mm))
