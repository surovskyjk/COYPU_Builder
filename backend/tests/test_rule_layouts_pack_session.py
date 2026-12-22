"""T-261 criteria 2 to 4 in a session: the synthetic pack imported and made active, then its layout rules run
by `generator.create` on synthetic straight tracks.

Two platforms of 0.55 m and 0.76 m stand in one project, the higher a slab and canopy assembly; a portal spans
two tracks with their offset and the contact height; a catenary that avoids objects moves its masts off a
platform, and the reply reports each move; posts carry their station; the generator's offsets per range and
`avoid` are kept in the file and survive a reopen."""

from __future__ import annotations

from pathlib import Path

from coypu_design.systems.engine import OffsetRange
from coypu_document import placement_rows
from coypu_server.session import Session
from fixtures.synthetic.placement import ok, refused, saved
from fixtures.synthetic.systems import by_role, design, new_project, objects, rule_params

PACK = Path(__file__).parent / "fixtures" / "synthetic" / "packs" / "basic"
SPACING = 4.0


async def _project() -> tuple[Session, str, str]:
    session = await new_project()
    await ok(session, "catalogue.import_pack", {"path": str(PACK), "activate": True})
    first = await design(session, "Track 1", [(0.0, 0.0, None), (1200.0, 0.0, None)], "heavy_rail")
    second = await design(session, "Track 2", [(0.0, SPACING, None), (1200.0, SPACING, None)], "heavy_rail")
    return session, first, second


async def test_platforms_of_055_and_076_stand_in_one_project_each_by_rule():
    """Criterion 2: two platform rules under one active pack (whose own value is 0.3 m) place a 0.55 m slab
    and a 0.76 m slab and canopy assembly, each at its own edge."""
    session, first, second = await _project()
    low = await ok(session, "generator.create", rule_params("pack_platform_low", [(first, 100.0, 300.0)]))
    high = await ok(session, "generator.create", rule_params("pack_platform_high", [(second, 500.0, 700.0)]))
    (slab,) = objects(session, low["generator_id"]).values()
    (canopy,) = objects(session, high["generator_id"]).values()
    assert slab["definition"] == "item" and canopy["definition"] == "assembly"
    assert slab["placement"]["z"] == 0.55 and slab["placement"]["y"] == 1.65
    assert canopy["placement"]["z"] == 0.76 and canopy["placement"]["y"] == 1.7
    assert canopy["parameters"] == {"length": 200.0, "width": 4.0}
    held = {record.name for record in session.project.definitions.values()}
    assert {"pack_platform_canopy", "pack_platform_slab", "pack_canopy"} <= held


async def test_a_portal_spans_two_tracks_by_rule_with_the_contact_height():
    """Criterion 3: the portal rule on both tracks; each portal takes the tracks' offset and the contact and
    system heights of the rule, and each track gets its own wires."""
    session, first, second = await _project()
    tracks = [(first, 0.0, 600.0), (second, 0.0, 600.0)]
    created = await ok(session, "generator.create", rule_params("pack_portal_rule", tracks))
    found = objects(session, created["generator_id"])
    portals = by_role(found, "portal")
    assert len(portals) == 11
    for portal in portals:
        values = portal["parameters"]
        assert abs(values["track_offset"] - SPACING) <= 1e-6
        assert abs(values["left_y"] - (SPACING + 3.0)) <= 1e-6 and abs(values["right_y"] + 3.0) <= 1e-6
        assert values["contact_height"] == 5.6 and values["system_height"] == 1.4
    assert len([key for key in found if key.startswith(f"wire@{first}:")]) == 10
    assert len([key for key in found if key.startswith(f"wire@{second}:")]) == 10


async def test_masts_move_off_a_platforms_range_and_the_moves_are_reported(tmp_path):
    """Criterion 3: a platform from 225 to 255 m on the masts' side; with `avoid`, the mast the span rule put
    at 240 m moves off it, and the reply names the move. The inputs survive a save and a reopen."""
    session, first, _second = await _project()
    await ok(session, "generator.create", rule_params("pack_platform_low", [(first, 225.0, 255.0)]))
    params = rule_params("pack_catenary", [(first, 0.0, 600.0)])
    plain = await ok(session, "generator.create", params)
    before = by_role(objects(session, plain["generator_id"]), "mast")
    assert any(abs(item["placement"]["s"] - 240.0) <= 1e-6 for item in before)
    assert list(plain["moved"]) == []
    params["spec"]["inputs"]["avoid"] = True
    params["spec"]["inputs"]["offsets"] = [{"design": first, "s_from": 400.0, "s_to": 600.0, "offset": 4.5}]
    created = await ok(session, "generator.create", params)
    masts = by_role(objects(session, created["generator_id"]), "mast")
    stations = [item["placement"]["s"] for item in masts]
    assert not any(224.0 + 1e-6 < s < 256.0 - 1e-6 for s in stations)
    (move,) = created["moved"]
    assert move["key"] == "rule.mast_moved" and abs(move["args"]["from"] - 240.0) <= 1e-6
    assert move["args"]["to"] in stations
    offsets = {(item["placement"]["s"] >= 400.0, item["placement"]["y"]) for item in masts}
    assert offsets == {(True, 4.5), (False, 3.0)}
    assert all(item["parameters"] == {"contact_height": 5.6, "system_height": 1.4} for item in masts)
    path = tmp_path / "plan.coypub"
    await saved(session, path)
    reopened = Session(session_id="reopened", expected_token=None, hello_received=True)
    await ok(reopened, "project.open", {"path": str(path)})
    stored = placement_rows.generator_of(reopened.project.design[created["generator_id"]].data)
    assert stored.spec.avoid is True
    assert stored.spec.offsets == (OffsetRange(first, 400.0, 600.0, 4.5),)


async def test_an_offset_range_backwards_is_refused():
    session, first, _second = await _project()
    params = rule_params("pack_catenary", [(first, 0.0, 600.0)])
    params["spec"]["inputs"]["offsets"] = [{"design": first, "s_from": 500.0, "s_to": 400.0, "offset": 4.5}]
    error = await refused(session, "generator.create", params)
    assert error.key == "rule.station_range"


async def test_posts_every_1000_m_and_100_m_carry_their_station():
    """Criterion 4: posts on 0 to 1200 m: kilometre posts at 0 and 1000 m, hectometre posts at the other
    hundreds, each with its station in kilometres as its text."""
    session, first, _second = await _project()
    created = await ok(session, "generator.create", rule_params("pack_posts", [(first, 0.0, 1200.0)]))
    found = objects(session, created["generator_id"])
    texts = {key: item["text"] for key, item in found.items()}
    assert texts[f"kilometre@{first}:0"] == "0" and texts[f"kilometre@{first}:1000"] == "1"
    assert texts[f"hectometre@{first}:100"] == "0.1" and texts[f"hectometre@{first}:1200"] == "1.2"
    assert len([key for key in found if key.startswith("kilometre@")]) == 2
    assert len([key for key in found if key.startswith("hectometre@")]) == 11
    assert found[f"hectometre@{first}:1100"]["parameters"] == {"station": 1100.0}
