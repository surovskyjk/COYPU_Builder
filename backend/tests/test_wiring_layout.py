"""T-282 criterion 3 on the wiring scheme's layout: a small layout pinned row by row, the same for the network
in any order, and no two lines that cross on random trees with loops back to the cabinet."""

from __future__ import annotations

import random

import pytest

from coypu_design.cables.cable import SYSTEMS
from coypu_drafting.formats import CABLE_SYSTEMS
from coypu_drafting.wiring_layout import (
    GROUP_ROWS,
    TURN,
    WiringFeed,
    WiringLayout,
    WiringNetwork,
    WiringNode,
    wiring_layout,
)

ORDER = ("power_lv", "signalling", "lighting")


def node(name: str, role: str, station: float | None) -> WiringNode:
    return WiringNode(name, name.upper(), role, station)


def feed(name: str, system: str, a: str, b: str) -> WiringFeed:
    return WiringFeed(name, name, system, a, b)


def small() -> WiringNetwork:
    """A cabinet with three signals, out of order, and a loop through two lamps; its signal b feeds d, and
    one cable's far end is open."""
    nodes = [node("x", "cabinet", 100.0), node("l1", "lamp", 250.0), node("l2", "lamp", 450.0)]
    nodes += [node(name, "signal", s) for name, s in (("c", 400.0), ("a", 200.0), ("b", 300.0), ("d", 350.0))]
    feeds = [feed(f"s{k}", "signalling", "x", k) for k in "cab"] + [feed("sd", "signalling", "b", "d")]
    feeds += [feed("l1", "lighting", "x", "l1"), feed("l2", "lighting", "l1", "l2")]
    feeds += [feed("l3", "lighting", "l2", "x"), feed("e", "power_lv", "x", "")]
    return WiringNetwork(tuple(nodes), tuple(feeds), ORDER)


def test_a_small_network_is_laid_out_by_system_and_by_station():
    found = wiring_layout(small())
    assert [group.system for group in found.groups] == list(ORDER)
    rows = {place.node.id: (place.column, place.row) for place in found.nodes if not place.root}
    g = GROUP_ROWS
    assert rows["open:to:e"] == (1, pytest.approx(g))
    signal = 1.0 + 2 * g
    assert [rows[k] for k in "abdc"] == [
        (1, pytest.approx(signal)),
        (1, pytest.approx(signal + 1.0)),
        (2, pytest.approx(signal + 1.0)),
        (1, pytest.approx(signal + 2.0)),
    ]
    lamp = signal + 3.0 + g
    assert rows["l1"] == (1, pytest.approx(lamp)) and rows["l2"] == (2, pytest.approx(lamp))
    back = next(line for line in found.feeds if line.feed.id == "l3")
    expected = [(2, lamp), (2 + TURN, lamp), (2 + TURN, lamp + 1.0), (0, lamp + 1.0)]
    assert [tuple(p) for p in back.points] == [pytest.approx(p) for p in expected]
    (root,) = [place for place in found.nodes if place.root]
    assert root.node.id == "x"
    assert (root.row, root.last_row) == (pytest.approx(g), pytest.approx(lamp + 1.0))


def test_the_layout_does_not_depend_on_the_order_of_the_rows():
    network = small()
    shuffled = random.Random(7)
    for _ in range(5):
        nodes, feeds = list(network.nodes), list(network.feeds)
        shuffled.shuffle(nodes)
        shuffled.shuffle(feeds)
        assert wiring_layout(WiringNetwork(tuple(nodes), tuple(feeds), ORDER)) == wiring_layout(network)


def crossings(layout: WiringLayout) -> list[tuple[str, str]]:
    parts = [
        (line.feed.id, a, b)
        for line in layout.feeds
        for a, b in zip(line.points, line.points[1:], strict=False)
    ]
    flat = [(name, a[1], *sorted((a[0], b[0]))) for name, a, b in parts if a[1] == b[1]]
    steep = [(name, a[0], *sorted((a[1], b[1]))) for name, a, b in parts if a[0] == b[0]]
    return [
        (one, two)
        for one, row, x0, x1 in flat
        for two, x, y0, y1 in steep
        if one != two and x0 < x < x1 and y0 < row < y1
    ]


@pytest.mark.parametrize("loops", [0, 1, 3])
def test_no_line_crosses_another_on_random_trees_with_loops_to_the_cabinet(loops):
    for seed in range(60):
        pick = random.Random(seed)
        nodes = [node("x", "cabinet", 0.0)]
        nodes += [node(f"n{k}", "signal", float(pick.randint(0, 900))) for k in range(1, 15)]
        ids = [item.id for item in nodes]
        feeds = [
            feed(f"f{k}", "power_lv", ids[pick.randrange(max(0, k - 4), k)], ids[k]) for k in range(1, 15)
        ]
        feeds += [feed(f"back{k}", "power_lv", ids[pick.randrange(1, 15)], "x") for k in range(loops)]
        found = wiring_layout(WiringNetwork(tuple(nodes), tuple(feeds), ORDER))
        assert len(found.feeds) == len(feeds) and len(found.nodes) == len(nodes)
        assert crossings(found) == [], seed


def test_a_cabinet_fed_by_another_hangs_on_its_line_and_every_system_has_a_name():
    nodes = (node("main", "cabinet", 500.0), node("sub", "cabinet", 100.0), node("s", "signal", 50.0))
    feeds = (feed("w1", "power_lv", "main", "sub"), feed("w2", "power_lv", "sub", "s"))
    found = wiring_layout(WiringNetwork(nodes, feeds, ORDER))
    assert [(place.node.id, place.column) for place in found.nodes] == [("main", 0), ("sub", 1), ("s", 2)]
    assert tuple(CABLE_SYSTEMS) == SYSTEMS
    assert wiring_layout(WiringNetwork(nodes, (), ORDER)) == WiringLayout()
