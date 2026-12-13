"""T-191, criterion 3: generators. The array's march with a spacing table chosen by |R|, the last-station
rule, the same seed giving the same scatter, `min_distance` respected, matching by slot key, and a run with
unchanged inputs that writes nothing. Also the scatter budget and the mutants 'the spacing table read with
signed radius' and 'slots matched by position instead of key'."""

from __future__ import annotations

import math
import time

import numpy as np
import pytest

from coypu_design.placement import errors, generators
from coypu_design.placement.errors import PlacementError
from coypu_design.placement.generators import (
    ArraySpec,
    Existing,
    ScatterSpec,
    Slot,
    SpacingRow,
    march,
    match,
    run,
    scatter_points,
)
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.geometry.horizontal import HorizontalAlignment
from coypu_kernel.geometry.line import Line
from coypu_model.anchor import LrsAnchor, WorldAnchor
from fixtures.synthetic.placement import bend_design, bend_session, ok

TABLE = (SpacingRow(0.0, 40.0), SpacingRow(1000.0, 60.0))
SCATTER_BUDGET_S = 1.0


def _straight(length: float) -> Alignment:
    return Alignment.flat(HorizontalAlignment((Line(0.0, 0.0, 0.0, length),)))


def _reference_march(alignment: Alignment, s_from: float, s_to: float) -> list[float]:
    """The march by hand: |R| from the sampled heading's rate of change, not from the curvature call."""
    stations: list[float] = []
    s = s_from
    h = 1e-3
    while s <= s_to:
        stations.append(s)
        a, b = max(s - h, alignment.station_start), min(s + h, alignment.station_end)
        heading = np.unwrap(alignment.horizontal.heading(np.array([a, b])))
        kappa = (heading[1] - heading[0]) / (b - a)
        radius = math.inf if abs(kappa) < 1e-9 else 1.0 / abs(kappa)
        s += 60.0 if radius >= 1000.0 else 40.0
    return stations


def test_the_march_takes_the_table_row_by_absolute_radius():
    """Both curves of |R| 2000 (one left, one right) take the 60 m row and the R 500 curve the 40 m row.
    Kills the mutant that reads the table with the signed radius: the right curve would take 40 m."""
    _design, evaluation = bend_design()
    alignment = evaluation.alignment
    stations = march(alignment.horizontal, 0.0, alignment.station_end, TABLE)
    assert stations == pytest.approx(_reference_march(alignment, 0.0, alignment.station_end), abs=1e-9)
    kappa = alignment.horizontal.curvature(np.asarray(stations[:-1]))
    steps = np.diff(stations)
    right = kappa < -1e-6
    tight = kappa > 1.0 / 1000.0
    assert right.sum() >= 5 and tight.sum() >= 5
    assert np.all(steps[right] == 60.0)
    assert np.all(steps[tight] == 40.0)


def test_the_last_station_is_placed_only_at_or_before_s_to():
    alignment = _straight(100.0)
    assert march(alignment.horizontal, 0.0, 100.0, 25.0) == [0.0, 25.0, 50.0, 75.0, 100.0]
    assert march(alignment.horizontal, 0.0, 99.999, 25.0) == [0.0, 25.0, 50.0, 75.0]
    assert march(alignment.horizontal, 10.0, 10.0, 25.0) == [10.0]


def test_an_array_places_its_side_offset_and_turn():
    alignment = _straight(100.0)
    left = run(ArraySpec("t", 0.0, 50.0, 1, 3.0, 0.5, 25.0), alignment=alignment)
    right = run(ArraySpec("t", 0.0, 50.0, -1, 3.0, 0.5, 25.0), alignment=alignment)
    assert [slot.key for slot in left] == ["array:0", "array:1", "array:2"]
    assert left[1].placement == LrsAnchor("t", 25.0, 3.0, 0.5, 0.0)
    assert right[1].placement == LrsAnchor("t", 25.0, -3.0, 0.5, math.pi)


@pytest.mark.parametrize(
    ("spec", "key"),
    [
        (ArraySpec("t", 0.0, 50.0, 1, 0.0, 0.0, 0.0), errors.SPACING),
        (ArraySpec("t", 0.0, 50.0, 1, 0.0, 0.0, (SpacingRow(100.0, 40.0),)), errors.SPACING),
        (ArraySpec("t", 0.0, 500.0, 1, 0.0, 0.0, 25.0), errors.STATION_RANGE),
        (ArraySpec("t", 60.0, 50.0, 1, 0.0, 0.0, 25.0), errors.STATION_RANGE),
        (ArraySpec("t", 0.0, 50.0, 2, 0.0, 0.0, 25.0), errors.STATION_RANGE),
    ],
)
def test_a_bad_array_is_refused_with_its_key(spec, key):
    with pytest.raises(PlacementError) as caught:
        run(spec, alignment=_straight(100.0))
    assert caught.value.key == key


SQUARE = ((0.0, 0.0), (100.0, 0.0), (100.0, 100.0), (0.0, 100.0))


def _inside(points: np.ndarray, polygon) -> np.ndarray:
    """Ray casting point by point, independent of the generator's vectorised test."""
    out = []
    for x, y in points:
        inside = False
        for (x1, y1), (x2, y2) in zip(polygon, (*polygon[1:], polygon[0]), strict=True):
            if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
                inside = not inside
        out.append(inside)
    return np.asarray(out)


def test_the_same_seed_gives_the_same_scatter_and_another_seed_another():
    spec = ScatterSpec(SQUARE, 100.0, 2.0, 42)
    first = run(spec)
    again = run(spec)
    other = run(ScatterSpec(SQUARE, 100.0, 2.0, 43))
    assert first == again
    assert [slot.key for slot in first] == [f"scatter:{index}" for index in range(len(first))]
    assert [slot.placement for slot in first] != [slot.placement for slot in other]


def test_a_scatter_keeps_its_min_distance_count_and_polygon():
    """An L-shaped polygon of 0.75 ha at 200 per ha: 150 points, all inside, none closer than 4 m."""
    polygon = ((0.0, 0.0), (100.0, 0.0), (100.0, 50.0), (50.0, 50.0), (50.0, 100.0), (0.0, 100.0))
    points, yaw = scatter_points(ScatterSpec(polygon, 200.0, 4.0, 7))
    assert len(points) == 150
    assert _inside(points, polygon).all()
    gaps = np.hypot(*(points[:, None, :] - points[None, :, :]).transpose(2, 0, 1))
    np.fill_diagonal(gaps, np.inf)
    assert gaps.min() >= 4.0
    assert ((yaw >= 0.0) & (yaw < 2.0 * math.pi)).all()


def test_a_scatter_takes_its_heights():
    slots = run(ScatterSpec(SQUARE, 10.0, 0.0, 3), heights=lambda e, n: 100.0 + e + 2.0 * n)
    for slot in slots:
        placement = slot.placement
        assert isinstance(placement, WorldAnchor)
        assert placement.h == 100.0 + placement.e + 2.0 * placement.n


def test_a_crossing_polygon_is_refused():
    with pytest.raises(PlacementError) as caught:
        run(ScatterSpec(((0.0, 0.0), (10.0, 10.0), (10.0, 0.0), (0.0, 10.0)), 10.0, 0.0, 1))
    assert caught.value.key == errors.POLYGON


def test_five_thousand_trees_in_a_square_kilometre_within_a_second():
    """Criterion 7, scatter: 5000 points in 1 km2 with 5 m between them in at most 1 s."""
    spec = ScatterSpec(((0.0, 0.0), (1000.0, 0.0), (1000.0, 1000.0), (0.0, 1000.0)), 50.0, 5.0, 11)
    started = time.perf_counter()
    slots = run(spec)
    elapsed = time.perf_counter() - started
    print(f"scatter of {len(slots)} points in 1 km2: {elapsed * 1000.0:.1f} ms")
    assert len(slots) == 5000
    assert elapsed <= SCATTER_BUDGET_S


def test_match_pairs_objects_by_slot_key_not_by_position():
    """Kills the mutant that matches by position: after slot 0 is gone, slot 1 must keep its own object."""
    a = LrsAnchor("t", 0.0)
    b = LrsAnchor("t", 25.0)
    c = LrsAnchor("t", 50.0)
    previous = [Existing("array:0", "o0", a), Existing("array:1", "o1", b), Existing("array:2", "o2", c)]
    moved = LrsAnchor("t", 51.0)
    plan = match(previous, [Slot("array:1", b), Slot("array:2", moved), Slot("array:3", c)])
    assert [item.object_id for item in plan.keep] == ["o1"]
    assert [(old.object_id, slot.key) for old, slot in plan.update] == [("o2", "array:2")]
    assert [slot.key for slot in plan.create] == ["array:3"]
    assert [item.object_id for item in plan.delete] == ["o0"]


def test_match_of_unchanged_slots_keeps_everything():
    slots = [Slot(f"array:{i}", LrsAnchor("t", 10.0 * i)) for i in range(5)]
    previous = [Existing(slot.key, f"o{i}", slot.placement) for i, slot in enumerate(slots)]
    plan = match(previous, slots)
    assert len(plan.keep) == 5 and not plan.update and not plan.create and not plan.delete


# --- through the commands -----------------------------------------------------------------------------------


async def _array(session, design_id: str) -> dict:
    return await ok(
        session,
        "generator.create",
        {
            "kind": "array",
            "ref": "catenary_mast_h",
            "spec": {
                "kind": "array",
                "alignment": design_id,
                "s_from": 0.0,
                "s_to": 2000.0,
                "spacing": [
                    {"radius_min_m": 1000.0, "spacing_m": 60.0},
                    {"radius_min_m": 0.0, "spacing_m": 40.0},
                ],
                "offset_y": 3.0,
            },
        },
    )


async def test_regenerating_with_unchanged_inputs_writes_nothing():
    """`generator.set` with the same parameters and spec keeps every object and records no history entry."""
    session, design_id = await bend_session()
    created = await _array(session, design_id)
    assert created["created"] > 10
    revision = session.project.revision
    rows = dict(session.project.design)
    reply = await ok(session, "generator.set", {"id": created["generator_id"], "parameters": {}})
    assert (reply["kept"], reply["updated"], reply["created"], reply["deleted"]) == (
        created["created"],
        0,
        0,
        0,
    )
    assert session.project.revision == revision
    assert session.project.design == rows


async def test_a_deleted_generated_object_stays_deleted_after_regeneration():
    """Criterion 5: deleting a generated object suppresses its slot; running the generator again with new
    parameters makes no object there, and the other slots keep their GUIDs."""
    session, design_id = await bend_session()
    created = await _array(session, design_id)
    listed = (await ok(session, "object.list", {"generator": created["generator_id"]}))["objects"]
    by_slot = {obj["slot"]: obj for obj in listed}
    await ok(session, "object.delete", {"ids": [by_slot["array:3"]["id"]]})
    reply = await ok(session, "generator.set", {"id": created["generator_id"], "parameters": {"height": 9.0}})
    assert reply["updated"] == created["created"] - 1 and reply["created"] == 0
    after = {o["slot"]: o for o in (await ok(session, "object.list", {}))["objects"]}
    assert "array:3" not in after
    assert all(after[slot]["guid"] == by_slot[slot]["guid"] for slot in after)
    assert all(after[slot]["parameters"] == {"height": 9.0} for slot in after)


async def test_a_moved_generated_object_keeps_its_override_through_regeneration():
    session, design_id = await bend_session()
    created = await _array(session, design_id)
    listed = (await ok(session, "object.list", {}))["objects"]
    target = next(obj for obj in listed if obj["slot"] == "array:2")
    await ok(session, "object.move", {"ids": [target["id"]], "delta": {"dy": 1.5}})
    await ok(session, "generator.set", {"id": created["generator_id"], "parameters": {"height": 9.0}})
    after = (await ok(session, "object.get", {"id": target["id"]}))["object"]
    assert after["placement"]["y"] == target["placement"]["y"] + 1.5
    assert "placement" in after["overrides"]


async def test_a_generator_refuses_a_world_item_for_an_array_and_a_kind_that_differs():
    session, design_id = await bend_session()
    spec = {"kind": "array", "alignment": design_id, "s_from": 0.0, "s_to": 100.0, "spacing": 25.0}
    from fixtures.synthetic.placement import refused

    wrong_item = await refused(
        session, "generator.create", {"kind": "array", "ref": "tree_simple", "spec": spec}
    )
    assert wrong_item.key == errors.ANCHORING
    wrong_kind = await refused(
        session, "generator.create", {"kind": "scatter", "ref": "catenary_mast_h", "spec": spec}
    )
    assert wrong_kind.key == errors.GENERATOR_KIND


def test_run_needs_the_array_track():
    with pytest.raises(PlacementError) as caught:
        generators.run(ArraySpec("t", 0.0, 1.0))
    assert caught.value.key == errors.ALIGNMENT_MISSING
