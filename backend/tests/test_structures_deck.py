"""T-252 contract 3, the bridges: the bridge family's deck reach on each side (`deck_left_m`, `deck_right_m`).

`deck_of` is the one function every reader of a placed deck calls: the meshes and the IFC bodies, the deck
area, the clash check's profile and the drawings' plan. At the family's defaults it gives the family's own
polyline, so the meshes of every bridge are bit for bit those of the family without the parameters. A reach
of 1.975 m on one side scales that side's points across to it and leaves the other side as it is, and the
abutment walls stay under the deck.
"""

from __future__ import annotations

from importlib import resources

import numpy as np
import pytest

from coypu_design.quantities.measures_structures import deck_width
from coypu_design.quantities.view import StructureFact
from coypu_design.structures.family import (
    DECK_LEFT,
    DECK_RIGHT,
    StructureError,
    deck_extent,
    deck_of,
    load_family,
    resolve,
)
from coypu_design.structures.layout import layout
from coypu_design.structures.mesh import bridge_parts, structure_mesh
from test_structures_layout import CATALOGUE, family, level_ground, track

BRIDGE = "bridge_beam_spans_max30.yaml"
REACH_LINES = (
    "  # how far the deck reaches left and right of the axis: its polyline's own reach below\n"
    "  deck_left_m: 4.5\n"
    "  deck_right_m: 4.5\n"
)
INNER_M = 1.975  # scenario 1: midway between tracks 4 m apart, less 25 mm
S0, S1 = 1100.0, 1400.0


def _text(name: str = BRIDGE) -> str:
    path = resources.files("coypu_design.structures") / "catalogue" / name
    return path.read_bytes().decode("utf-8")


def _without_reach():
    """The bridge family as it was before T-252: the same text without the two parameters."""
    text = _text()
    assert REACH_LINES in text
    return load_family(text.replace(REACH_LINES, ""), source=BRIDGE)


def _laid(item, params):
    return layout(item, params, track(), level_ground(185.0), S0, S1)


def _same_mesh(a, b) -> None:
    assert np.array_equal(a.vertices, b.vertices)
    assert np.array_equal(a.normals, b.normals)
    assert np.array_equal(a.indices, b.indices)


@pytest.mark.parametrize("name", [name for name in CATALOGUE if family(name).kind == "bridge"])
def test_at_its_defaults_a_bridge_family_gives_its_own_deck(name):
    item = family(name)
    assert deck_of(item, resolve(item)) is item.deck
    assert deck_of(item) is item.deck


def test_the_bridges_meshes_and_deck_area_are_bit_for_bit_those_without_the_parameters():
    new, old = family(BRIDGE), _without_reach()
    assert new.sha256 != old.sha256
    new_params, old_params = resolve(new), resolve(old)
    assert new_params == {**old_params, DECK_LEFT: 4.5, DECK_RIGHT: 4.5}
    laid = _laid(new, new_params)
    assert laid == _laid(old, old_params)
    _same_mesh(structure_mesh(new, new_params, track(), laid), structure_mesh(old, old_params, track(), laid))
    new_parts = bridge_parts(new, new_params, track(), laid)
    old_parts = bridge_parts(old, old_params, track(), laid)
    _same_mesh(new_parts.deck, old_parts.deck)
    for a, b in zip(new_parts.abutments, old_parts.abutments, strict=True):
        _same_mesh(a, b)
    fact_new = StructureFact("b", new, "t", "heavy_rail", S0, S1, new_params, laid)
    fact_old = StructureFact("b", old, "t", "heavy_rail", S0, S1, old_params, laid)
    assert deck_width(fact_new) == deck_width(fact_old) == 9.0


def test_a_left_reach_scales_the_left_side_across_and_keeps_the_right_side_and_the_depth():
    item = family(BRIDGE)
    params = resolve(item, {DECK_LEFT: INNER_M})
    deck = deck_of(item, params)
    assert deck_extent(deck) == (-4.5, pytest.approx(INNER_M, abs=1e-12))
    for (y, z), (y0, z0) in zip(deck, item.deck, strict=True):
        assert z == z0
        assert y == (y0 if y0 <= 0.0 else pytest.approx(y0 * INNER_M / 4.5, abs=1e-12))
    fact = StructureFact("b", item, "t", "heavy_rail", S0, S1, params, _laid(item, params))
    assert deck_width(fact) == pytest.approx(4.5 + INNER_M, abs=1e-12)


def test_the_placed_mesh_reaches_as_far_as_the_deck_and_its_abutments_stay_under_it():
    item = family(BRIDGE)
    params = resolve(item, {DECK_RIGHT: INNER_M})
    laid = _laid(item, params)
    parts = bridge_parts(item, params, track(), laid)
    across = parts.deck.vertices[:, 1]  # the track runs east along y = 0: north is left
    assert across.max() == pytest.approx(4.5, abs=1e-9)
    assert across.min() == pytest.approx(-INNER_M, abs=1e-9)
    for wall in parts.abutments:
        assert wall.vertices[:, 1].max() == pytest.approx(4.5, abs=1e-9)
        assert wall.vertices[:, 1].min() == pytest.approx(-INNER_M, abs=1e-9)


def test_two_decks_on_tracks_4_m_apart_leave_50_mm_between_them():
    item = family(BRIDGE)
    _right, left = deck_extent(deck_of(item, resolve(item, {DECK_LEFT: INNER_M})))
    right_of_second, _left = deck_extent(deck_of(item, resolve(item, {DECK_RIGHT: INNER_M})))
    gap = (4.0 + right_of_second) - left
    assert gap == pytest.approx(0.05, abs=1e-12)


def test_a_reach_that_is_not_positive_is_refused_by_key():
    with pytest.raises(StructureError) as refused:
        resolve(family(BRIDGE), {DECK_LEFT: 0.0})
    assert refused.value.key == "structure.parameter"
