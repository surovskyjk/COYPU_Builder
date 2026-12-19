"""T-250 contract 8 (F220): each variant's junctions.

`junction_network.derive` and `junction_views.network_of` take a variant, default the active one, and the
network cache is keyed by it. A plan, a schematic and a detail of a variant draw that variant's junctions: a
crossover placed in variant B is on B's plan and schematic, and not on those of the active variant A.
"""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from coypu_server import junction_network
from coypu_server.drawing_context import plan_members, prepare
from coypu_server.junction_views import network_of
from fixtures.synthetic.junctions import kralupy_tracks, place
from fixtures.synthetic.placement import ok
from test_document_edits import Wire

CROSSOVER = "heavy_rail_crossover_r300_1in9"
STATION = 1500.0
MODE = "heavy_rail"
SCHEMATIC = {"kind": "schematic", "rect": [20, 100, 780, 300], "scale_n": 1, "target": {"kind": "none"}}


def _twin(project, design_id: str, variant_id: str) -> str:
    """The design of `variant_id` that has the lineage of `design_id`."""
    lineage = project.design[design_id].lineage
    return next(
        row.id
        for row in project.design.values()
        if row.variant_id == variant_id
        and row.lineage == lineage
        and row.kind == project.design[design_id].kind
    )


async def _schematic_sheet(wire: Wire, title: str) -> str:
    set_id = (await wire.ok("sheet_set.create", {"name": title}))["sheet_set_id"]
    params = {"sheet_set_id": set_id, "title": title, "template": "a1_landscape", "style": "neutral"}
    sheet_id = (await wire.ok("sheet.create", params))["sheet_id"]
    await wire.ok("viewport.add", {"sheet_id": sheet_id, "viewport": SCHEMATIC})
    return sheet_id


@pytest.fixture(scope="module")
def two_variants(tmp_path_factory):
    """Variant A (active) with the Kralupy design and its parallel, and variant B, a copy of A with a
    crossover between its two tracks. Each variant has a schematic sheet."""

    async def build():
        path = Path(tmp_path_factory.mktemp("variant_junctions")) / "kralupy.coypub"
        session, main, parallel = await kralupy_tracks(path)
        project = session.project
        wire = Wire(project)
        variant_a = project.active_variant_id()
        sheet_a = await _schematic_sheet(wire, "Schematic A")
        variant_b = (await ok(session, "variant.create", {"name": "B"}))["id"]
        await ok(session, "variant.activate", {"id": variant_b})
        main_b = _twin(project, main, variant_b)
        parallel_b = _twin(project, parallel, variant_b)
        placed = await place(session, CROSSOVER, main_b, STATION, hand="left", second=parallel_b)
        sheet_b = next(
            row.id
            for row in project.design.values()
            if row.variant_id == variant_b and row.kind == project.design[sheet_a].kind
        )
        await ok(session, "variant.activate", {"id": variant_a})
        return session, variant_a, variant_b, placed["junction_id"], sheet_a, sheet_b

    return asyncio.run(build())


def _turnouts(derived: junction_network.DerivedNetwork) -> list[str]:
    return [
        node.id
        for node in derived.network.nodes
        if node.junction is not None and node.junction.kind == "turnout"
    ]


def test_derive_reads_the_variant_it_is_given_and_the_active_one_by_default(two_variants):
    session, variant_a, variant_b, _junction, _sheet_a, _sheet_b = two_variants
    project = session.project
    assert project.active_variant_id() == variant_a
    assert _turnouts(junction_network.derive(project, MODE)) == []
    assert _turnouts(junction_network.derive(project, MODE, variant_a)) == []
    assert len(_turnouts(junction_network.derive(project, MODE, variant_b))) == 2


def test_the_network_cache_is_keyed_by_the_variant(two_variants):
    session, _variant_a, variant_b, _junction, _sheet_a, _sheet_b = two_variants
    project = session.project
    active = network_of(project, MODE)
    other = network_of(project, MODE, variant_b)
    assert _turnouts(active) == [] and len(_turnouts(other)) == 2
    assert network_of(project, MODE) is active
    assert network_of(project, MODE, variant_b) is other


def test_a_plan_of_each_variant_draws_its_own_junctions(two_variants):
    session, variant_a, variant_b, junction, _sheet_a, _sheet_b = two_variants
    project = session.project
    assert [item.id for item in plan_members(project, variant_b)[2]] == [junction]
    assert plan_members(project, variant_a)[2] == ()


def test_a_schematic_of_each_variant_draws_its_own_junctions(two_variants):
    session, _variant_a, _variant_b, junction, sheet_a, sheet_b = two_variants
    project = session.project
    network_b = prepare(project, sheet_b).view.schematic_network(MODE)
    assert network_b is not None
    assert [item.id for item in network_b.junctions] == [junction]
    network_a = prepare(project, sheet_a).view.schematic_network(MODE)
    assert network_a is not None
    assert network_a.junctions == () and not any(node.kind == "turnout" for node in network_a.nodes)
