"""T-197, criterion 7 and the command side of contract items 4, 5 and 8: `rule.list`, rule generators made and
set through `generator.create` and `generator.set`, layout rules imported through `catalogue.import`, and the
reruns a rule generator owes its inputs (a pack change, a parameter change). Every refusal names its key and
leaves the revision unchanged; undo restores the file byte for byte, and a reopen keeps every object."""

from __future__ import annotations

from importlib import resources

import pytest

from coypu_design.placement.errors import ALIGNMENT_MISSING
from coypu_design.systems import RuleSpec, TrackRange, layout
from coypu_document import placement_rows
from coypu_server import placement_scene, placement_views
from coypu_server.session import Session
from fixtures.synthetic.placement import bend_session, ok, refused, saved
from fixtures.synthetic.systems import (
    activate,
    by_role,
    example_pack_text,
    new_project,
    objects,
    rule_params,
)

BUILTIN = (
    "example_catenary",
    "example_crossing",
    "example_level_crossing",
    "example_platform",
    "example_platform_furniture",
    "example_signals",
    "example_signs",
    "example_tram_catenary",
    "example_tram_platform",
    "example_trolleybus",
)
MIN_SPAN = 20.0  # catenary.min_span_m of the example heavy-rail pack


def _example(name: str) -> str:
    return (resources.files("coypu_design.systems") / "catalogue" / f"{name}.yaml").read_bytes().decode()


def _pack_variant(name: str, *replacements: tuple[str, str]) -> str:
    text = example_pack_text("example_heavy_rail.yaml").replace("name: example heavy rail", f"name: {name}")
    assert f"name: {name}" in text
    for old, new in replacements:
        assert old in text, old
        text = text.replace(old, new)
    return text


async def _catenary(session: Session, design_id: str, s_from: float = 0.0, s_to: float = 1200.0) -> dict:
    return await ok(session, "generator.create", rule_params("example_catenary", [(design_id, s_from, s_to)]))


def _generator(session: Session, generator_id: str) -> dict:
    reply, _ = placement_views.handle_object_list(session, {"generator": generator_id})
    (found,) = [item for item in reply["generators"] if item["id"] == generator_id]
    return found


async def test_rule_list_names_the_built_in_rules_and_every_one_is_available():
    session = await new_project()
    rules = (await ok(session, "rule.list"))["rules"]
    assert tuple(item["name"] for item in rules) == BUILTIN
    by_name = {item["name"]: item for item in rules}
    assert [name for name, item in by_name.items() if not item["available"]] == []
    assert tuple(by_name["example_catenary"]["limits"]) == layout.SPAN_LIMITS
    assert by_name["example_catenary"]["places"] == {
        "mast": "catenary_mast_assembly",
        "wire": "contact_wire",
        "messenger": "catenary_messenger_wire",
    }
    assert all(item["source"] == "builtin" and item["licence"] == "CC0-1.0" for item in rules)
    rail = (await ok(session, "rule.list", {"mode": "heavy_rail"}))["rules"]
    assert [item["name"] for item in rail] == [
        "example_catenary",
        "example_crossing",
        "example_level_crossing",
        "example_platform",
        "example_platform_furniture",
        "example_signals",
    ]
    trolley = (await ok(session, "rule.list", {"mode": "trolleybus"}))["rules"]
    assert [item["name"] for item in trolley] == ["example_trolleybus"]
    kinds = (await ok(session, "rule.list", {"kind": "platform"}))["rules"]
    assert [item["name"] for item in kinds] == ["example_platform", "example_tram_platform"]


async def test_refusals_name_their_key_and_leave_the_revision_unchanged():
    """Criterion 7: a missing pack limit, a range shorter than the minimum span, an unknown rule, a range
    outside the design, a rule of another mode, and a non-rule kind with a rule spec are refused; nothing
    changes."""
    session, design_id = await bend_session()
    revision = session.project.revision

    missing = await refused(
        session, "generator.create", rule_params("example_catenary", [(design_id, 0, 900)])
    )
    assert missing.key == layout.LIMIT_MISSING
    assert missing.message_args["mode"] == "heavy_rail"
    assert session.project.revision == revision

    await activate(session, "heavy_rail")
    revision = session.project.revision
    cases = [
        (
            rule_params("example_catenary", [(design_id, 100.0, 100.0 + MIN_SPAN - 1.0)]),
            layout.RANGE_TOO_SHORT,
        ),
        (rule_params("no_such_rule", [(design_id, 0.0, 900.0)]), layout.UNKNOWN_RULE),
        (rule_params("example_catenary", [(design_id, 0.0, 99999.0)]), layout.STATION_RANGE),
        (rule_params("example_catenary", [(design_id, 500.0, 400.0)]), layout.STATION_RANGE),
        (rule_params("example_trolleybus", [(design_id, 0.0, 900.0)]), layout.LIMIT_MISSING),
        (rule_params("example_catenary", [(design_id, 0.0, 900.0)], side=0), layout.INPUTS),
        (rule_params("example_catenary", [("no-such-design", 0.0, 900.0)]), layout.TRACK_MISSING),
        (rule_params("example_catenary", []), layout.INPUTS),
        (
            rule_params("example_catenary", [(design_id, 0.0, 900.0)], parameters={"mast_height": 4.0}),
            layout.PARAMETER,
        ),
    ]
    for params, key in cases:
        error = await refused(session, "generator.create", params)
        assert error.key == key, (params, error.key, error.message)
        assert session.project.revision == revision
    trolley_pack = await refused(
        session, "generator.create", rule_params("example_trolleybus", [(design_id, 0.0, 900.0)])
    )
    assert trolley_pack.message_args["mode"] == "trolleybus"


async def test_an_imported_pack_without_the_catenary_limits_is_refused_with_the_missing_name():
    session, design_id = await bend_session()
    text = _pack_variant(
        "no wires",
        ("  catenary.stagger_m: 0.2 m\n", ""),
    )
    imported = await ok(session, "rules.import", {"text": text})
    await ok(session, "rules.set_active", {"mode": "heavy_rail", "hash": imported["hash"]})
    revision = session.project.revision
    error = await refused(session, "generator.create", rule_params("example_catenary", [(design_id, 0, 900)]))
    assert error.key == layout.LIMIT_MISSING
    assert error.message_args["name"] == "catenary.stagger_m"
    assert session.project.revision == revision


@pytest.mark.parametrize(
    ("change", "key"),
    [
        (lambda text: text + "#" * (layout.MAX_BYTES + 1) + "\n", layout.TOO_LARGE),
        (
            lambda text: text.replace("description:", "a: &a [1, 2]\nb: [*a, *a]\ndescription:"),
            layout.DEFINITION,
        ),
        (lambda text: text.replace("licence:", "colour: red\nlicence:"), layout.DEFINITION),
        (lambda text: text.replace("mast_offset: 3 m", "mast_offset: 3 kg"), layout.UNIT),
        (lambda text: text.replace("kind: catenary", "kind: footbridge"), layout.UNKNOWN_KIND),
        (lambda text: text.replace("catenary.stagger_m", "catenary.wobble_m"), layout.UNKNOWN_LIMIT),
        (lambda text: text.replace("  mast: ", "  pylon: "), layout.ROLE),
        (lambda text: text.replace("mode: heavy_rail", "mode: road_service"), layout.MODE),
    ],
)
async def test_a_hostile_layout_is_refused_on_import_with_its_key_and_place(change, key):
    """Criterion 7: `catalogue.import` and `load_layout` refuse a hostile layout with the same key; the import
    leaves the revision unchanged."""
    text = change(_example("example_catenary"))
    assert text != _example("example_catenary")
    with pytest.raises(layout.RuleError) as caught:
        layout.load_layout(text, source="hostile")
    assert caught.value.key == key
    session = await new_project()
    revision = session.project.revision
    error = await refused(session, "catalogue.import", {"text": text})
    assert error.key == key
    if key != layout.TOO_LARGE:
        assert error.message_args["line"] >= 1 and error.message_args["column"] >= 1
    assert session.project.revision == revision


async def test_an_imported_layout_is_listed_by_rule_list_not_by_catalogue_list():
    session, design_id = await bend_session()
    await activate(session, "heavy_rail")
    text = _example("example_catenary").replace("name: example_catenary", "name: my_catenary")
    text = text.replace("mast_offset: 3 m", "mast_offset: 3.5 m")
    imported = await ok(session, "catalogue.import", {"text": text})
    assert imported["definition"] == "layout"
    rules = (await ok(session, "rule.list"))["rules"]
    mine = [item for item in rules if item["source"] == "project"]
    assert [item["name"] for item in mine] == ["my_catenary"] and mine[0]["sha256"] == imported["sha256"]
    listed = await ok(session, "catalogue.list")
    names = {item["name"] for item in listed["entries"]}
    assert "my_catenary" not in names
    created = await ok(
        session, "generator.create", rule_params(imported["sha256"], [(design_id, 0.0, 900.0)])
    )
    masts = by_role(objects(session, created["generator_id"]), "mast")
    assert {mast["placement"]["y"] for mast in masts} == {3.5}
    assert _generator(session, created["generator_id"])["ref"] == imported["sha256"]


async def test_a_pack_change_reruns_the_generator_in_the_same_command():
    """Contract item 5: a new active pack with a shorter maximum span adds masts in `rules.set_active`'s own
    command; a pack that lacks a limit keeps the objects and flags the generator; the example pack again
    clears the flag. Each step undoes as one entry."""
    session, design_id = await bend_session()
    await activate(session, "heavy_rail")
    created = await _catenary(session, design_id)
    generator_id = created["generator_id"]
    first = objects(session, generator_id)

    short = await ok(
        session,
        "rules.import",
        {"text": _pack_variant("short spans", ("catenary.max_span_m: 60 m", "catenary.max_span_m: 40 m"))},
    )
    await ok(session, "rules.set_active", {"mode": "heavy_rail", "hash": short["hash"]})
    second = objects(session, generator_id)
    masts = by_role(second, "mast")
    assert len(masts) > len(by_role(first, "mast"))
    assert (
        max(b["placement"]["s"] - a["placement"]["s"] for a, b in zip(masts, masts[1:], strict=False))
        <= 40.0 + 1e-9
    )
    for key in first:
        if key in second:
            assert second[key]["guid"] == first[key]["guid"]

    lacking = await ok(
        session, "rules.import", {"text": _pack_variant("no spans", ("  catenary.max_span_m: 60 m\n", ""))}
    )
    await ok(session, "rules.set_active", {"mode": "heavy_rail", "hash": lacking["hash"]})
    assert objects(session, generator_id) == second
    assert tuple(_generator(session, generator_id)["flags"]) == (layout.LIMIT_MISSING,)

    await activate(session, "heavy_rail")
    assert not _generator(session, generator_id)["flags"]
    again = objects(session, generator_id)
    assert {key: item["placement"] for key, item in again.items()} == {
        key: item["placement"] for key, item in first.items()
    }

    await ok(session, "history.undo")
    assert tuple(_generator(session, generator_id)["flags"]) == (layout.LIMIT_MISSING,)


async def test_a_parameter_change_reruns_keeping_guids_and_undo_restores_the_file(tmp_path):
    session, design_id = await bend_session()
    await activate(session, "heavy_rail")
    path = tmp_path / "rules.coypub"
    created = await _catenary(session, design_id)
    generator_id = created["generator_id"]
    before = objects(session, generator_id)
    saved_before = await saved(session, path)

    reply = await ok(session, "generator.set", {"id": generator_id, "parameters": {"mast_offset": 4.0}})
    assert reply["kept"] + reply["updated"] == len(before) and reply["created"] == reply["deleted"] == 0
    after = objects(session, generator_id)
    assert {key: item["guid"] for key, item in after.items()} == {
        key: item["guid"] for key, item in before.items()
    }
    assert {mast["placement"]["y"] for mast in by_role(after, "mast")} == {4.0}

    error = await refused(
        session, "generator.set", {"id": generator_id, "parameters": {"mast_offset": -0.0, "x": 1.0}}
    )
    assert error.key == layout.PARAMETER

    await ok(session, "history.undo")
    assert await saved(session, path) == saved_before
    await ok(session, "history.redo")
    assert {mast["placement"]["y"] for mast in by_role(objects(session, generator_id), "mast")} == {4.0}


async def test_creating_undoes_byte_for_byte_and_a_reopen_keeps_every_object(tmp_path):
    session, design_id = await bend_session()
    await activate(session, "heavy_rail")
    path = tmp_path / "reopen.coypub"
    before = await saved(session, path)
    created = await _catenary(session, design_id, 0.0, 3000.0)
    generator_id = created["generator_id"]
    made = objects(session, generator_id)
    assert created["created"] == len(made) > 100
    await ok(session, "project.save", {"path": str(path)})

    reopened = Session(session_id="reopen", expected_token=None, hello_received=True)
    await ok(reopened, "project.open", {"path": str(path)})
    assert objects(reopened, generator_id) == made
    instances = await ok(reopened, "object.instances", {})
    shown = {object_id for group in instances["groups"] for object_id in group["object_ids"]}
    assert {item["id"] for item in made.values()} <= shown
    assert len(instances["skipped"]) == 0

    await ok(session, "history.undo")
    assert await saved(session, path) == before


async def test_a_deleted_design_flags_the_generator_and_undo_restores_it():
    session, design_id = await bend_session()
    await activate(session, "heavy_rail")
    created = await _catenary(session, design_id)
    generator_id = created["generator_id"]
    await ok(session, "design.delete", {"design_id": design_id})
    assert ALIGNMENT_MISSING in _generator(session, generator_id)["flags"]
    await ok(session, "history.undo")
    assert not _generator(session, generator_id)["flags"]
    assert placement_scene.alignment_of(session.project, design_id) is not None


async def test_a_rule_generators_history_entry_names_its_rule_and_an_arrays_is_unchanged():
    """T-254 contract 7 (F275): a rule generator has no `ref`, so its label names the rule; an array's label
    stays "Create array of <ref>"."""
    session, design_id = await bend_session()
    await activate(session, "heavy_rail")
    await _catenary(session, design_id)
    entries = (await ok(session, "history.list", {}))["entries"]
    assert entries[-1]["label"] == "Create rule example_catenary"
    array = {"kind": "array", "alignment": design_id, "s_from": 100.0, "s_to": 900.0, "spacing": 50.0}
    await ok(session, "generator.create", {"kind": "array", "ref": "signal_post", "spec": array})
    entries = (await ok(session, "history.list", {}))["entries"]
    assert entries[-1]["label"] == "Create array of signal_post"


def test_a_rule_spec_round_trips_through_its_row_and_a_malformed_one_is_refused():
    spec = RuleSpec(
        "a" * 64, (TrackRange("rail", 10.0, 900.5), TrackRange("rail", 1000.0, 1200.0)), -1, "road"
    )
    value = placement_rows.spec_value(spec)
    assert placement_rows.spec_of(value) == spec
    for broken in ({**value, "tracks": [["rail", 10.0]]}, {**value, "side": 2}, {**value, "tracks": "rail"}):
        with pytest.raises(placement_rows.PlacementRowError):
            placement_rows.spec_of(broken)
