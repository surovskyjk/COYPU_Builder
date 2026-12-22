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
from test_structure_authoring import E0, LENGTH, N0, RAIL, level, straight_with_corridor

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


# --- T-269: portals, culverts and a bridge's track bed in `corridor.section` -------------------------------


async def test_a_portals_headwall_and_its_wing_walls_are_cut_inside_and_outside_the_tunnels_range(
    monkeypatch,
):
    """2 m portals: the headwall stands from 802 m out to 801 m, and its wing walls reach past the range's
    start at 800 m, 8 m long splayed 30 degrees from the headwall's outer face."""
    use_ground(monkeypatch, level(240.0))
    wire = Wire()
    design_id = await straight_with_corridor(wire)
    tunnel_id = await place(wire, design_id, "tunnel_single_track", 800.0, 1200.0, portal_length_m=2.0)
    headwall = parts_of(await wire.ok("corridor.section", {"design_id": design_id, "station": 801.5}))
    (wall,) = headwall["headwall"]
    assert (wall["id"], wall["material"], wall["kind"]) == (tunnel_id, "concrete", "tunnel")
    ring = np.asarray(wall["polygon"], dtype=np.float64)
    x, y = ring.T
    area = 0.5 * abs(float(np.sum(x * np.roll(y, -1)) - np.sum(np.roll(x, -1) * y)))
    assert area == pytest.approx(14.0 * 10.0 - 9.0 * 8.0, rel=1e-9)  # the opening left out
    outside = parts_of(await wire.ok("corridor.section", {"design_id": design_id, "station": 797.0}))
    assert set(outside) == {"wing.L", "wing.R"}
    tan = np.tan(np.radians(30.0))
    for side, sign in (("L", 1.0), ("R", -1.0)):
        (wing,) = outside[f"wing.{side}"]
        across = np.asarray(wing["polygon"])[:, 0]
        middle = sign * (6.5 + (801.0 - 797.0) * tan)
        half = 0.5 / np.cos(np.radians(30.0))
        assert (across.min(), across.max()) == pytest.approx((middle - half, middle + half), abs=1e-6)
    beyond = await wire.ok("corridor.section", {"design_id": design_id, "station": 790.0})
    assert beyond["structures"] == []


async def test_a_culvert_is_cut_at_its_barrel_beyond_its_own_range_and_not_beyond_its_width(monkeypatch):
    use_ground(monkeypatch, level(190.0))
    wire = Wire()
    design_id = await straight_with_corridor(wire)
    culvert_id = await place(wire, design_id, "culvert_box_2x2", 1300.0, 1301.0)
    for station in (1300.5, 1301.4):  # the crossing, and 0.9 m from it outside the 1 m range
        reply = await wire.ok("corridor.section", {"design_id": design_id, "station": station})
        (barrel,) = reply["structures"]
        assert (barrel["id"], barrel["part"], barrel["material"]) == (culvert_id, "barrel", "concrete")
        ring = np.asarray(barrel["polygon"], dtype=np.float64)
        assert ring[:, 1].max() - ring[:, 1].min() == pytest.approx(2.0)
        assert ring[:, 1].min() == pytest.approx(190.0) and ring[:, 0].min() < -3.0 < 3.0 < ring[:, 0].max()
    beyond = await wire.ok("corridor.section", {"design_id": design_id, "station": 1301.6})
    assert beyond["structures"] == []


GEOMETRY = ("offset", "height", "code", "key", "plane", "links", "link_code")


async def test_on_a_bridges_deck_the_section_draws_its_track_bed_and_on_an_abutment_as_before(monkeypatch):
    use_ground(monkeypatch, level(190.0))
    wire = Wire()
    design_id = await straight_with_corridor(wire)
    before = {
        station: await wire.ok("corridor.section", {"design_id": design_id, "station": station})
        for station in (905.0, 1000.0, 1200.0)
    }
    assert "formation" in before[1000.0]["link_code"]
    await place(wire, design_id, "bridge_beam_spans_max30", 900.0, 1100.0)
    deck = await wire.ok("corridor.section", {"design_id": design_id, "station": 1000.0})
    assert set(deck["plane"]) == {"track"}
    assert not {"formation", "subgrade"} & set(deck["link_code"])
    assert deck["daylight_offset"] == [None, None] and deck["cut_area"] == deck["fill_area"] == 0.0
    linked = sorted({k for pair in deck["links"] for k in pair})
    assert min(deck["height"][k] for k in linked) == pytest.approx(RAIL - 0.8, abs=1e-6)
    assert min(deck["height"]) == pytest.approx(RAIL - 0.8, abs=1e-6)
    assert deck["code"].count("rail_head") == 2
    (slab,) = parts_of(deck)["deck"]
    assert max(h for _y, h in slab["polygon"]) == pytest.approx(RAIL - 0.8, abs=1e-9)  # the deck's top
    for station in (905.0, 1200.0):  # on an abutment and beyond the bridge: as before
        after = await wire.ok("corridor.section", {"design_id": design_id, "station": station})
        assert {name: after[name] for name in GEOMETRY} == {name: before[station][name] for name in GEOMETRY}


async def _beside(wire: Wire, name: str, north: float, reverse: bool = False) -> str:
    ends = [{"e": E0, "n": N0 + north, "radius": None}, {"e": E0 + LENGTH, "n": N0 + north, "radius": None}]
    created = await wire.ok(
        "design.create",
        {
            "name": name,
            "pis": ends[::-1] if reverse else ends,
            "vpis": [{"station": 0.0, "height": RAIL}, {"station": LENGTH, "height": RAIL}],
        },
    )
    return created["design_id"]


async def test_a_neighbouring_tracks_bridge_is_cut_beside_the_sections_own_moved_by_its_axis(monkeypatch):
    """T-269: the section cuts the bridges of the variant's other designs whose axis runs beside its own: at
    their own station where its line crosses them, moved by their axis' offset, mirrored for a design that
    runs the other way; one farther than `BESIDE_REACH_M` and one beyond its range give none."""
    use_ground(monkeypatch, level(190.0))
    wire = Wire()
    design_id = await straight_with_corridor(wire)
    own = await place(wire, design_id, "bridge_beam_spans_max30", 900.0, 1100.0)
    left = await _beside(wire, "Left", 4.0)
    right = await _beside(wire, "Right", -6.0, reverse=True)
    far = await _beside(wire, "Far", 40.0)
    beside = {
        await place(wire, left, "bridge_beam_spans_max30", 900.0, 1100.0): (4.0, 1.0),
        await place(wire, right, "bridge_beam_spans_max30", LENGTH - 1100.0, LENGTH - 900.0): (-6.0, -1.0),
    }
    await place(wire, far, "bridge_beam_spans_max30", 900.0, 1100.0)
    bridge = family("bridge_beam_spans_max30")
    formation = RAIL - 0.8
    reply = await wire.ok("corridor.section", {"design_id": design_id, "station": 1015.0})
    decks = {part["id"]: part for part in parts_of(reply)["deck"]}
    assert set(decks) == {own, *beside}
    assert_ring(decks[own]["polygon"], [(y, formation + z) for y, z in bridge.deck])
    for structure_id, (shift, sense) in beside.items():
        assert decks[structure_id]["kind"] == "bridge" and decks[structure_id]["material"] == "concrete"
        expected = [(shift + sense * y, formation + z) for y, z in bridge.deck]
        assert_ring(decks[structure_id]["polygon"], expected, tol=1e-6)
    outside = await wire.ok("corridor.section", {"design_id": design_id, "station": 1200.0})
    assert outside["structures"] == []
