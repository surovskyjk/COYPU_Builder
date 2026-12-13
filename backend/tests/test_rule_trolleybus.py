"""T-197, criterion 4: trolleybus wires on a synthetic road design with one curve. The two wires are
`wire_spacing_m` apart at every support (1e-9), and the span bound of criterion 1 holds, with the example
trolleybus pack's catenary group."""

from __future__ import annotations

import math

import numpy as np
import pytest

from coypu_kernel.lrs import project_xy
from coypu_server import placement_scene
from fixtures.synthetic.placement import ok
from fixtures.synthetic.systems import (
    activate,
    by_role,
    design,
    example_pack_text,
    max_curvature,
    new_project,
    objects,
    pack_limits,
    remarch,
    rule_params,
    wire_ends,
)

ROAD = [(0.0, 0.0, None), (300.0, 0.0, 200.0), (500.0, 200.0, None)]
LIMITS = pack_limits(example_pack_text("example_trolleybus.yaml"))
WIRE_SPACING = 0.6  # the example rule's wire_spacing_m
POLE_OFFSET = 5.0


async def _road():
    session = await new_project()
    road = await design(session, "Road", ROAD, "trolleybus")
    await activate(session, "trolleybus")
    alignment = placement_scene.alignment_of(session.project, road)
    created = await ok(
        session,
        "generator.create",
        rule_params("example_trolleybus", [(road, alignment.station_start, alignment.station_end)], side=-1),
    )
    return session, road, alignment, objects(session, created["generator_id"])


def _wires(found: dict, road: str, suffix: str) -> list[dict]:
    chosen = [item for key, item in found.items() if key.startswith(f"wire@{road}:") and key.endswith(suffix)]
    return sorted(chosen, key=lambda item: int(item["slot"].split(":")[1]))


async def test_the_two_wires_are_wire_spacing_apart_at_every_support():
    """Criterion 4: at every support the left and the right wire are `wire_spacing_m` apart in plan (1e-9),
    and level with each other; the poles stand on one side."""
    session, road, alignment, found = await _road()
    left, right = _wires(found, road, ":left"), _wires(found, road, ":right")
    poles = by_role(found, "pole")
    assert len(left) == len(right) == len(poles) - 1 >= 15
    for a, b in zip(left, right, strict=True):
        assert a["slot"].rsplit(":", 1)[0] == b["slot"].rsplit(":", 1)[0]
        (start_a, end_a), (start_b, end_b) = wire_ends(alignment, a), wire_ends(alignment, b)
        for p, q in ((start_a, start_b), (end_a, end_b)):
            assert math.hypot(*(p[:2] - q[:2])) == pytest.approx(WIRE_SPACING, abs=1e-9)
            assert p[2] == pytest.approx(q[2], abs=1e-9)
    for pole in poles:
        assert pole["placement"]["y"] == -POLE_OFFSET and pole["placement"]["heading_offset"] == math.pi


async def test_the_span_bound_holds_on_the_road_curve():
    """Criterion 4: every span within max_span and at least min_span, within the versine bound on the curve;
    the centre of the pair stays within max_offset at mid-span; the march equals a re-march."""
    session, road, alignment, found = await _road()
    stations = [pole["placement"]["s"] for pole in by_role(found, "pole")]
    assert stations == pytest.approx(
        remarch(alignment, alignment.station_start, alignment.station_end, LIMITS), abs=1e-9, rel=0.0
    )
    budget = LIMITS["max_offset"] - LIMITS["stagger"]
    on_curve = 0
    for a, b in zip(stations, stations[1:], strict=False):
        assert LIMITS["min_span"] - 1e-9 <= b - a <= LIMITS["max_span"] + 1e-9
        kappa = max_curvature(alignment, a, b)
        if kappa > 0.0:
            assert b - a <= math.sqrt(8.0 * budget / kappa) + 1e-9
            on_curve += 1
    assert on_curve >= 5
    for a, b in zip(_wires(found, road, ":left"), _wires(found, road, ":right"), strict=True):
        middle = 0.25 * (sum(wire_ends(alignment, a)) + sum(wire_ends(alignment, b)))
        _s, offset = project_xy(alignment, np.asarray(middle)[None, :2])
        assert abs(float(offset[0])) <= LIMITS["max_offset"] + 1e-9
