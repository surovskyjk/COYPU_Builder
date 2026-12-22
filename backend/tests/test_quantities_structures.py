"""The measures of structures (T-211 Part B, contract 5, acceptance criterion 5): the 300 m bridge of T-195's
acceptance on Kralupy gives its length, its piers and their heights from its layout to 1e-9 m; the tunnel's
portals, the wall's face and the culvert's length follow the same rules on written-down layouts."""

from __future__ import annotations

import math
from collections.abc import Iterator
from importlib import resources

import pytest

from coypu_design.quantities.engine import compute
from coypu_design.quantities.records import REASON_NO_GROUND
from coypu_design.quantities.view import KIND_STRUCTURE, EntityFact, StructureFact
from coypu_design.structures.family import load_family
from coypu_design.structures.layout import CulvertLayout, Layout, WallRow
from coypu_design.structures.schema import BRIDGE, CULVERT, TUNNEL, WALL
from quantity_support import Model, SyntheticView, build_kralupy, flat_ground

LENGTH_TOL_M = 1e-9
BRIDGE_FAMILY = "bridge_beam_spans_max30"
BRIDGE_S_FROM = 2000.0
BRIDGE_S_TO = 2300.0
STRUCTURE_ID = "structure-1"


def catalogue_family(name: str):
    text = (resources.files("coypu_design.structures") / "catalogue" / name).read_bytes().decode("utf-8")
    return load_family(text, source=name)


@pytest.fixture(scope="module")
def bridge(tmp_path_factory) -> Iterator[Model]:
    """Kralupy's design over 300 m of bridge, placed through the protocol."""
    model = build_kralupy(tmp_path_factory.mktemp("structures"), catenary=None, double=False)
    model.call(
        "structure.place",
        {
            "alignment_id": model.design_id,
            "s_from": BRIDGE_S_FROM,
            "s_to": BRIDGE_S_TO,
            "family": BRIDGE_FAMILY,
        },
    )
    model.call("corridor.build", {"design_id": model.design_id, "spacing_m": 5.0})
    yield model
    model.close()


def structure_records(model: Model, code_prefix: str):
    result = compute(model.view(flat_ground), model.project.active_variant_id(), measures=("structures",))
    return [record for record in result.records if record.code.startswith(code_prefix)]


def test_a_structure_span_is_not_counted_in_any_layer_volume(bridge):
    """Mutant A: a structure span counted in `layer.*` volumes. A pair of sections inside the bridge's cleared
    range is not used by any layer volume, and the pairs outside it are."""
    layout = the_layout(bridge)
    c0, c1 = layout.cleared
    layers = [
        record
        for record in compute(bridge.view(flat_ground), bridge.project.active_variant_id()).records
        if record.code.startswith("layer.")
        and record.track_id == bridge.design_id
        and record.pairs is not None
    ]
    assert layers, "the bridge's design has area layers"
    for layer in layers:
        stations, used = layer.pairs.stations, layer.pairs.used
        inside = [bool(used[k]) for k in range(len(used)) if c0 < 0.5 * (stations[k] + stations[k + 1]) < c1]
        assert inside and not any(inside), layer.code
        outside = [
            bool(used[k]) for k in range(len(used)) if not c0 < 0.5 * (stations[k] + stations[k + 1]) < c1
        ]
        assert any(outside), layer.code
        assert layer.value > 0.0


def the_layout(model: Model):
    (fact,) = model.view(flat_ground).structures()
    assert fact.layout.kind == BRIDGE
    return fact.layout


def test_a_300_m_bridge_has_a_length_of_300_m_on_its_range(bridge):
    (length,) = structure_records(bridge, "structure.bridge.length")
    assert length.value == pytest.approx(BRIDGE_S_TO - BRIDGE_S_FROM, abs=LENGTH_TOL_M)
    assert (length.s_from, length.s_to) == (BRIDGE_S_FROM, BRIDGE_S_TO)
    assert length.track_id == bridge.design_id
    assert length.dimension == "length"
    assert length.facts["structure_kind"] == BRIDGE
    assert length.source == f"structure:{BRIDGE_FAMILY}.length"


def test_a_pier_with_no_ground_is_listed_as_not_measured_with_its_key_and_reason(bridge):
    """Mutant C: a pier with no ground skipped without a listing, a quiet undercount of `pier.height`. With no
    heights every pier has no ground: each is listed with its key, its structure and the reason, and no height
    is measured for it. With the ground given, no pier is listed."""
    (fact,) = bridge.view().structures()
    layout = fact.layout
    assert layout.piers and all(not math.isfinite(pier.height) for pier in layout.piers)
    result = compute(bridge.view(), bridge.project.active_variant_id(), measures=("structures",))
    listed = [item for item in result.not_measured if item.kind == KIND_STRUCTURE]
    assert [(item.key, item.entity_id, item.reason) for item in listed] == [
        (f"{fact.entity_id}/pier/{index}", fact.entity_id, REASON_NO_GROUND)
        for index in range(len(layout.piers))
    ]
    assert [r for r in result.records if r.code == "structure.bridge.pier.height"] == []
    counts = [r for r in result.records if r.code == "structure.bridge.pier.count"]
    assert len(counts) == len(layout.piers)
    grounded = compute(bridge.view(flat_ground), bridge.project.active_variant_id(), measures=("structures",))
    assert [item for item in grounded.not_measured if item.kind == KIND_STRUCTURE] == []


def test_the_pier_count_equals_the_layouts_piers_and_their_heights_sum_to_its_heights(bridge):
    layout = the_layout(bridge)
    assert len(layout.piers) > 0
    counts = structure_records(bridge, "structure.bridge.pier.count")
    assert len(counts) == len(layout.piers)  # one count per pier, at its station
    assert sum(record.value for record in counts) == float(len(layout.piers))
    heights = structure_records(bridge, "structure.bridge.pier.height")
    assert len(heights) == len(layout.piers)
    assert sum(record.value for record in heights) == pytest.approx(
        math.fsum(pier.height for pier in layout.piers), abs=LENGTH_TOL_M
    )
    assert all(record.s_from == record.s_to for record in heights)


def test_the_bridge_deck_area_is_its_length_times_the_deck_width(bridge):
    (deck,) = structure_records(bridge, "structure.bridge.deck_area")
    family = catalogue_family(f"{BRIDGE_FAMILY}.yaml")
    across = [y for y, _z in family.deck]
    assert deck.value == pytest.approx((BRIDGE_S_TO - BRIDGE_S_FROM) * (max(across) - min(across)), rel=1e-12)
    assert deck.dimension == "area"


def structure_entity(structure_id: str) -> EntityFact:
    return EntityFact(structure_id, "structure", "base", None, None, None, False)


def synthetic(structures: tuple[StructureFact, ...]) -> SyntheticView:
    entities = tuple(structure_entity(fact.entity_id) for fact in structures)
    return SyntheticView(entity_facts=entities, structure_facts=structures)


def fact_of(family_file: str, layout: Layout, s_from: float, s_to: float, track: str = "track-1"):
    return StructureFact(
        entity_id=STRUCTURE_ID,
        family=catalogue_family(family_file),
        track_id=track,
        mode="heavy_rail",
        s_from=s_from,
        s_to=s_to,
        params={},
        layout=layout,
    )


def test_a_tunnel_has_one_portal_count_per_portal_at_the_tunnels_ends():
    layout = Layout(kind=TUNNEL, s_from=100.0, s_to=400.0, portals=((100.0, 0.0), (400.0, 0.0)))
    view = synthetic((fact_of("tunnel_single_track.yaml", layout, 100.0, 400.0),))
    records = compute(view, "v1", measures=("structures",)).records
    length = [r for r in records if r.code == "structure.tunnel.length"]
    portals = [r for r in records if r.code == "structure.tunnel.portal.count"]
    assert [r.value for r in length] == [300.0]
    assert [r.value for r in portals] == [1.0, 1.0]
    assert sorted(r.s_from for r in portals) == [100.0, 400.0]
    assert all(r.s_from == r.s_to for r in portals)


def test_a_wall_face_is_its_height_integrated_along_its_range():
    rows = (WallRow(0.0, 1.5, 0.0, 2.0), WallRow(100.0, 1.5, 0.0, 2.0), WallRow(150.0, 1.5, 0.0, 4.0))
    layout = Layout(kind=WALL, s_from=0.0, s_to=150.0, wall=rows)
    view = synthetic((fact_of("retaining_wall_l.yaml", layout, 0.0, 150.0),))
    (face,) = [
        r for r in compute(view, "v1", measures=("structures",)).records if r.code.endswith("face_area")
    ]
    assert face.code == "structure.wall.face_area"
    assert face.dimension == "area"
    assert face.value == pytest.approx(100.0 * 2.0 + 0.5 * (2.0 + 4.0) * 50.0, rel=1e-12)


def test_a_culvert_has_its_length_as_a_point_at_its_station():
    culvert = CulvertLayout(
        station=250.0,
        skew_rad=0.0,
        centre=(0.0, 0.0),
        direction=(1.0, 0.0),
        u_left=-2.0,
        u_right=2.0,
        length_m=12.5,
        invert_h=0.0,
    )
    layout = Layout(kind=CULVERT, s_from=240.0, s_to=262.5, culvert=culvert)
    view = synthetic((fact_of("culvert_box_2x2.yaml", layout, 240.0, 262.5),))
    (length,) = [r for r in compute(view, "v1", measures=("structures",)).records]
    assert length.code == "structure.culvert.length"
    assert length.value == pytest.approx(12.5, abs=LENGTH_TOL_M)
    assert length.s_from == length.s_to == 250.0


def test_a_lined_tunnel_has_its_linings_volume_over_the_linings_length_and_an_unlined_one_none():
    """T-269 contract 2: the ring's area across the track (`lining_area`, the outer face's less the face's)
    times the lining's length, the crown's stations from headwall to headwall."""
    from coypu_design.cost.pricelist import implied_dimensions
    from coypu_design.structures.family import lining_area, resolve

    text = (
        resources.files("coypu_design.structures") / "catalogue" / "tunnel_single_track.yaml"
    ).read_bytes()
    lined = load_family(
        text.decode("utf-8").replace("  cover_m: 8\n", "  cover_m: 8\n  lining_thickness_m: 0.4\n")
    )
    params = resolve(lined)
    layout = Layout(
        kind=TUNNEL,
        s_from=100.0,
        s_to=400.0,
        portals=((100.0, 115.0), (385.0, 400.0)),
        crown=((115.0, 207.0), (200.0, 207.0), (385.0, 207.0)),
    )
    fact = StructureFact(STRUCTURE_ID, lined, "track-1", "heavy_rail", 100.0, 400.0, params, layout)
    records = compute(synthetic((fact,)), "v1", measures=("structures",)).records
    (lining,) = [r for r in records if r.code == "structure.tunnel.lining"]
    assert lining_area(lined, params) > 0.4 * 2.0 * 9.0  # more than the floor and the walls alone
    assert lining.value == pytest.approx(lining_area(lined, params) * 270.0, rel=1e-12)
    assert (lining.dimension, lining.s_from, lining.s_to) == ("volume", 115.0, 385.0)
    assert implied_dimensions("structure.tunnel.lining") == frozenset({"volume"})
    unlined = fact_of("tunnel_single_track.yaml", layout, 100.0, 400.0)
    plain = compute(synthetic((unlined,)), "v1", measures=("structures",)).records
    assert not [r for r in plain if r.code == "structure.tunnel.lining"]
