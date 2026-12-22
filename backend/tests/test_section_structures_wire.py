"""T-262 contract 3, criterion 5: `corridor.section` at a station inside a structure returns the structure's
parts cut by the section plane, one closed polygon each, with the structure's id, family, part and material.

The design is `test_structure_authoring`'s synthetic straight 2 000 m line, level at the rail's 200 m, on a
level analytic ground. The references are closed forms from the built-in families' own values: a deck is its
family's polyline at the formation (the rail less `formation_depth_m`), a pier stands from its foundation to
the soffit, a bored tunnel's lining is its profile at the rail, and a cut-and-cover box is four slabs about
the rail with the backfill from its roof up to the ground.
"""

from __future__ import annotations

import time

import numpy as np
import pytest

from coypu_server.structure_scene import builtin_families
from test_corridor_sweep import use_ground
from test_document_edits import Wire
from test_structure_authoring import RAIL, level, straight_with_corridor

EXACT = 1e-9


def family(name: str):
    return next(entry.family for entry in builtin_families() if entry.family.name == name)


async def place(
    wire: Wire, design_id: str, family_name: str, s_from: float, s_to: float, **parameters
) -> str:
    placed = await wire.ok(
        "structure.place",
        {
            "alignment_id": design_id,
            "s_from": s_from,
            "s_to": s_to,
            "family": family_name,
            "parameters": parameters,
        },
    )
    return placed["structure_id"]


def parts_of(reply: dict) -> dict[str, list[dict]]:
    found: dict[str, list[dict]] = {}
    for part in reply["structures"]:
        found.setdefault(part["part"], []).append(part)
    return found


def rect(y0: float, y1: float, h0: float, h1: float) -> list[tuple[float, float]]:
    lo, hi = min(y0, y1), max(y0, y1)
    return [(lo, h0), (hi, h0), (hi, h1), (lo, h1)]


def assert_ring(polygon, expected, tol: float = EXACT) -> None:
    got = np.asarray(polygon, dtype=np.float64)
    want = np.asarray(expected, dtype=np.float64)
    assert got.shape == want.shape
    assert float(np.max(np.abs(got - want))) <= tol


async def test_inside_a_bridge_the_section_returns_its_deck_and_at_a_pier_the_pier(monkeypatch):
    use_ground(monkeypatch, level(190.0))
    wire = Wire()
    design_id = await straight_with_corridor(wire)
    bridge_id = await place(wire, design_id, "bridge_beam_spans_max30", 900.0, 1100.0)
    bridge = family("bridge_beam_spans_max30")
    formation = RAIL - 0.8
    at_pier = await wire.ok("corridor.section", {"design_id": design_id, "station": 1000.0})
    parts = parts_of(at_pier)
    assert set(parts) == {"deck", "pier"}
    (deck,) = parts["deck"]
    assert (deck["id"], deck["kind"], deck["family"], deck["material"]) == (
        bridge_id,
        "bridge",
        "bridge_beam_spans_max30",
        "concrete",
    )
    assert deck["name"]
    assert_ring(deck["polygon"], [(y, formation + z) for y, z in bridge.deck])
    (pier,) = parts["pier"]
    # 180 m between the abutments in six spans of 30 m: a pier at 1000 m, its top the soffit 2 m under the
    # formation, its foot the 190 m ground less the foundation's 4 m
    half = 0.5 * bridge.pier_length_m
    assert_ring(pier["polygon"], rect(-half, half, 190.0 - 4.0, formation - bridge.deck_depth_m))
    between = await wire.ok("corridor.section", {"design_id": design_id, "station": 1015.0})
    assert set(parts_of(between)) == {"deck"}
    outside = await wire.ok("corridor.section", {"design_id": design_id, "station": 1200.0})
    assert outside["structures"] == []


async def test_inside_a_bored_tunnel_the_section_returns_its_lining_at_the_rail(monkeypatch):
    use_ground(monkeypatch, level(240.0))
    wire = Wire()
    design_id = await straight_with_corridor(wire)
    tunnel_id = await place(wire, design_id, "tunnel_single_track", 800.0, 1200.0)
    reply = await wire.ok("corridor.section", {"design_id": design_id, "station": 1000.0})
    (lining,) = reply["structures"]
    assert (lining["id"], lining["part"], lining["material"], lining["kind"]) == (
        tunnel_id,
        "lining",
        "concrete",
        "tunnel",
    )
    profile = family("tunnel_single_track").profile
    assert_ring(lining["polygon"], [(y, RAIL + z) for y, z in profile])


async def test_inside_a_cut_and_cover_box_the_section_returns_its_slabs_and_the_backfill(monkeypatch):
    use_ground(monkeypatch, level(215.0))
    wire = Wire()
    design_id = await straight_with_corridor(wire)
    await place(wire, design_id, "cut_and_cover_box", 800.0, 1200.0)
    reply = await wire.ok("corridor.section", {"design_id": design_id, "station": 1000.0})
    parts = {part["part"]: part for part in reply["structures"]}
    assert set(parts) == {"roof", "floor", "wall.L", "wall.R", "backfill"}
    # inner 9 m wide and 7.5 m high, its floor 1 m under the rail, walls 0.8 m, slabs 1 m
    floor, roof, outer = RAIL - 1.0, RAIL - 1.0 + 7.5, 4.5 + 0.8
    assert_ring(parts["roof"]["polygon"], rect(-outer, outer, roof, roof + 1.0))
    assert_ring(parts["floor"]["polygon"], rect(-outer, outer, floor - 1.0, floor))
    assert_ring(parts["wall.L"]["polygon"], rect(4.5, outer, floor, roof))
    assert_ring(parts["wall.R"]["polygon"], rect(-outer, -4.5, floor, roof))
    backfill = np.asarray(parts["backfill"]["polygon"])
    assert parts["backfill"]["material"] == "backfill"
    assert backfill[:, 0].min() == pytest.approx(-outer) and backfill[:, 0].max() == pytest.approx(outer)
    assert backfill[:, 1].min() == pytest.approx(roof + 1.0) and backfill[:, 1].max() == pytest.approx(215.0)
    x, y = backfill.T
    area = 0.5 * abs(float(np.sum(x * np.roll(y, -1)) - np.sum(np.roll(x, -1) * y)))
    assert area == pytest.approx(2.0 * outer * (215.0 - roof - 1.0), rel=1e-9)
    for part in parts.values():
        assert len(part["polygon"]) >= 3 and part["polygon"][0] != part["polygon"][-1]


async def test_a_retaining_wall_and_a_noise_wall_return_their_wall_and_panel(monkeypatch):
    use_ground(monkeypatch, level(190.0))
    wire = Wire()
    design_id = await straight_with_corridor(wire)
    await place(wire, design_id, "retaining_wall_l", 900.0, 1100.0)
    await place(wire, design_id, "noise_wall_3m", 1300.0, 1500.0)
    wall = parts_of(await wire.ok("corridor.section", {"design_id": design_id, "station": 1000.0}))
    assert set(wall) == {"wall"}
    ring = np.asarray(wall["wall"][0]["polygon"])
    assert ring[:, 0].min() > 0.0 and ring[:, 0].max() - ring[:, 0].min() == pytest.approx(0.4)
    noise = parts_of(await wire.ok("corridor.section", {"design_id": design_id, "station": 1400.0}))
    assert set(noise) == {"panel"}
    panel = np.asarray(noise["panel"][0]["polygon"])
    assert panel[:, 1].max() - panel[:, 1].min() == pytest.approx(3.0)


async def test_a_section_without_structures_answers_with_none_and_one_with_a_bridge_does_not_hang(
    monkeypatch,
):
    use_ground(monkeypatch, level(190.0))
    wire = Wire()
    design_id = await straight_with_corridor(wire)
    plain = await wire.ok("corridor.section", {"design_id": design_id, "station": 1000.0})
    assert plain["structures"] == []
    await place(wire, design_id, "bridge_beam_spans_max30", 900.0, 1100.0)
    started = time.perf_counter()
    reply = await wire.ok("corridor.section", {"design_id": design_id, "station": 1000.0})
    assert time.perf_counter() - started < 30.0  # a hang guard, unscaled
    assert reply["structures"]
