"""T-264 contract 1 in a session: the inputs the Posts and Catenary dialogs send, on the synthetic pack.

A posts generator places kilometre posts only, hectometre posts only or both (`roles`), and a role may place
another item than the rule's (`places`), even a role the rule leaves out. A catenary that avoids objects keeps
its masts off the structures on its track too, by the spec's `clearance`. The new inputs are kept in the file
only when they are set, survive a reopen, and come back in `object.list`'s generator, with T-261's offsets and
`avoid`."""

from __future__ import annotations

from pathlib import Path

from coypu_document import placement_rows
from coypu_server import placement_views
from coypu_server.session import Session
from fixtures.synthetic.placement import ok, refused, saved
from fixtures.synthetic.systems import by_role, design, new_project, objects, rule_params

PACK = Path(__file__).parent / "fixtures" / "synthetic" / "packs" / "basic"


async def _project() -> tuple[Session, str]:
    session = await new_project()
    await ok(session, "catalogue.import_pack", {"path": str(PACK), "activate": True})
    first = await design(session, "Track 1", [(0.0, 0.0, None), (1200.0, 0.0, None)], "heavy_rail")
    return session, first


def _posts(first: str, **inputs: object) -> dict:
    params = rule_params("pack_posts", [(first, 0.0, 1200.0)])
    params["spec"]["inputs"].update(inputs)
    return params


def _roles(found: dict) -> dict[str, int]:
    counts: dict[str, int] = {}
    for key in found:
        role = key.split("@", 1)[0]
        counts[role] = counts.get(role, 0) + 1
    return counts


async def test_posts_place_kilometres_hectometres_or_both_by_their_roles():
    session, first = await _project()
    both = await ok(session, "generator.create", _posts(first))
    kilometres = await ok(session, "generator.create", _posts(first, roles=["kilometre"]))
    hectometres = await ok(session, "generator.create", _posts(first, roles=["hectometre"]))
    assert _roles(objects(session, both["generator_id"])) == {"kilometre": 2, "hectometre": 11}
    assert _roles(objects(session, kilometres["generator_id"])) == {"kilometre": 2}
    found = objects(session, hectometres["generator_id"])
    assert _roles(found) == {"hectometre": 11}
    assert found[f"hectometre@{first}:1200"]["text"] == "1.2"


KILOMETRES_ONLY = """\
schema: coypu/layout/1
name: km_only_posts
kind: posts
mode: heavy_rail
parameters:
  offset: 2.5 m
places:
  kilometre: pack_km_post
limits: []
licence: CC0-1.0
attribution: COYPU Builder project
"""


def _refs(found: dict, role: str) -> set[str]:
    return {item["ref"] for key, item in found.items() if key.startswith(f"{role}@")}


async def test_a_role_places_another_item_and_a_role_the_rule_leaves_out_is_added():
    """`places` puts the hectometre post's item on the kilometre role, and a rule without hectometre posts
    gains them when the spec names their item."""
    session, first = await _project()
    plain = objects(session, (await ok(session, "generator.create", _posts(first)))["generator_id"])
    swapped = await ok(session, "generator.create", _posts(first, places={"kilometre": "pack_hm_post"}))
    assert _refs(objects(session, swapped["generator_id"]), "kilometre") == _refs(plain, "hectometre")
    await ok(session, "catalogue.import", {"text": KILOMETRES_ONLY})
    alone = rule_params("km_only_posts", [(first, 0.0, 1200.0)])
    assert _roles(objects(session, (await ok(session, "generator.create", alone))["generator_id"])) == {
        "kilometre": 2
    }
    alone["spec"]["inputs"]["places"] = {"hectometre": "pack_hm_post"}
    added = objects(session, (await ok(session, "generator.create", alone))["generator_id"])
    assert _roles(added) == {"kilometre": 2, "hectometre": 11}
    assert _refs(added, "hectometre") == _refs(plain, "hectometre")


async def test_a_role_the_kind_does_not_place_or_the_rule_lacks_is_refused():
    session, first = await _project()
    error = await refused(session, "generator.create", _posts(first, places={"mast": "pack_km_post"}))
    assert error.key == "rule.role" and error.message_args["role"] == "mast"
    catenary = rule_params("pack_catenary", [(first, 0.0, 600.0)])
    catenary["spec"]["inputs"]["roles"] = ["portal"]
    error = await refused(session, "generator.create", catenary)
    assert error.key == "rule.role" and error.message_args["role"] == "portal"


async def _masts(session: Session, first: str, **inputs: object) -> tuple[list[float], list]:
    params = rule_params("pack_catenary", [(first, 0.0, 600.0)])
    params["spec"]["inputs"].update(inputs)
    created = await ok(session, "generator.create", params)
    masts = by_role(objects(session, created["generator_id"]), "mast")
    return [item["placement"]["s"] for item in masts], list(created["moved"])


async def test_masts_keep_off_a_structure_on_their_track_by_the_clearance():
    """A noise wall from 225 to 255 m on the masts' side, its face 3.5 m from the axis: the masts stand 3 m
    from it, within the default clearance of 1 m, so the mast at 240 m moves off; with a clearance of 0.25 m
    the wall is far enough and nothing moves."""
    session, first = await _project()
    await ok(
        session,
        "structure.place",
        {
            "alignment_id": first,
            "s_from": 225.0,
            "s_to": 255.0,
            "family": "noise_wall_3m",
            "parameters": {"offset_m": 3.5},
        },
    )
    plain, moved = await _masts(session, first)
    assert any(abs(s - 240.0) <= 1e-6 for s in plain) and moved == []
    kept_off, moved = await _masts(session, first, avoid=True)
    assert not any(224.0 + 1e-6 < s < 256.0 - 1e-6 for s in kept_off)
    (move,) = moved
    assert move["key"] == "rule.mast_moved" and abs(move["args"]["from"] - 240.0) <= 1e-6
    near, moved = await _masts(session, first, avoid=True, clearance=0.25)
    assert near == plain and moved == []


async def test_a_structure_over_the_whole_width_keeps_masts_off_on_either_side():
    """A culvert spans the track: masts on the right keep off it as well as those on the left."""
    session, first = await _project()
    await ok(
        session,
        "structure.place",
        {"alignment_id": first, "s_from": 238.0, "s_to": 242.0, "family": "culvert_box_2x2"},
    )
    for side in (1, -1):
        stations, moved = await _masts(session, first, avoid=True, side=side)
        assert not any(237.0 + 1e-6 < s < 243.0 - 1e-6 for s in stations)
        assert len(moved) == 1


async def test_a_negative_clearance_is_refused_at_its_field():
    session, first = await _project()
    params = rule_params("pack_catenary", [(first, 0.0, 600.0)])
    params["spec"]["inputs"].update({"avoid": True, "clearance": -0.5})
    error = await refused(session, "generator.create", params)
    assert error.key == "rule.parameter" and error.message_args["parameter"] == "clearance"


async def test_the_inputs_are_kept_only_when_set_and_come_back_in_the_object_list(tmp_path):
    session, first = await _project()
    plain = await ok(session, "generator.create", _posts(first))
    text = session.project.design[plain["generator_id"]].data
    assert '"roles"' not in text and '"places"' not in text and '"clearance"' not in text
    inputs = {"roles": ["kilometre"], "places": {"kilometre": "pack_hm_post"}}
    posts = await ok(session, "generator.create", _posts(first, **inputs))
    offsets = [{"design": first, "s_from": 400.0, "s_to": 600.0, "offset": 4.5}]
    catenary = rule_params("pack_catenary", [(first, 0.0, 600.0)])
    catenary["spec"]["inputs"].update({"avoid": True, "clearance": 0.5, "offsets": offsets})
    masts = await ok(session, "generator.create", catenary)
    path = tmp_path / "plan.coypub"
    await saved(session, path)
    reopened = Session(session_id="reopened", expected_token=None, hello_received=True)
    await ok(reopened, "project.open", {"path": str(path)})
    stored = placement_rows.generator_of(reopened.project.design[posts["generator_id"]].data).spec
    assert stored.roles == ("kilometre",) and stored.places == (("kilometre", "pack_hm_post"),)
    assert stored.clearance is None
    listed, _ = placement_views.handle_object_list(reopened, {})
    generators = {item["id"]: item for item in listed["generators"]}
    shown = generators[posts["generator_id"]]["spec"]["inputs"]
    assert list(shown["roles"]) == ["kilometre"] and shown["places"] == {"kilometre": "pack_hm_post"}
    shown = generators[masts["generator_id"]]["spec"]["inputs"]
    assert shown["avoid"] is True and shown["clearance"] == 0.5
    assert [dict(item) for item in shown["offsets"]] == offsets


async def test_generator_set_changes_the_roles_and_the_clearance_in_one_step():
    session, first = await _project()
    created = await ok(session, "generator.create", _posts(first))
    spec = _posts(first, roles=["hectometre"])["spec"]
    await ok(session, "generator.set", {"id": created["generator_id"], "spec": spec})
    assert _roles(objects(session, created["generator_id"])) == {"hectometre": 11}
    await ok(session, "history.undo", {})
    assert _roles(objects(session, created["generator_id"])) == {"kilometre": 2, "hectometre": 11}
