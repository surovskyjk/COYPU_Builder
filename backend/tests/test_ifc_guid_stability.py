"""T-227 acceptance 2: the GlobalIds of the IFC export are stable (ADR 0024 §4).

The acceptance fixture (`ifc_fixture`) is exported again and again from one session, each export after
one edit of the edits table, which is undone before the next. Every export runs in this process
(`run_job` is replaced, so the export's own code is what runs), with `uuid.uuid5` watched, so each
GlobalId made from a path is known by its path. The GlobalIds of a file are read from its bytes: the
first attribute of every rooted entity.

- Two exports with the fixed header time are byte-identical, and an edit followed by its undo gives the
  bytes of the file before it.
- Moving an object, changing its parameters, adding a stage and setting a class override change no
  GlobalId: none is taken away, and the only new ones are the new stage's task with the sequence link
  from the stage before it, and the property set of the overridden object's new class.
- Moving a PI of the main design changes only GlobalIds whose path names that design or the track
  derived from it, or an object placed along either (the catenary array along the design follows the
  new length, so its last mast may go).
- Regenerating the catenary array keeps every mast's GlobalId.
- Deleting an object takes away only its own GlobalIds: the object's, and those whose path names it.

Every other GlobalId is present in both files.
"""

from __future__ import annotations

import hashlib
import re
import uuid
from dataclasses import dataclass
from importlib import import_module
from typing import Any

import pytest

import ifc_fixture
from coypu_io_gis import jobs
from coypu_io_ifc.guid import entity_id_of, global_id

ifcopenshell = pytest.importorskip("ifcopenshell")

ROOTED = re.compile(rb"=IFC[A-Z0-9]+\('([0-9A-Za-z_$]{22})'")
"""A rooted entity's line: its first attribute is its GlobalId."""
MOVE_DELTA_M = 0.5
PI_INDEX = 2
PI_SHIFT_M = 0.5
MAST_HEIGHT_M = 9.0
SEQUENCE_PREFIX = "rel/sequence/"
"""The path of the link from a stage's task to the next one's, named by the stage before."""


@dataclass(frozen=True)
class Export:
    """One export: its bytes' digest and size, and its GlobalIds."""

    digest: str
    size: int
    gids: frozenset[str]


def _in_process(target: str, args: tuple, _deadline_s: float, _label: str | None = None, _token: Any = None):
    module, _, name = target.partition(":")
    return getattr(import_module(module), name)(*args)


def global_ids_of(data: bytes) -> frozenset[str]:
    """The GlobalIds of an IFC file's bytes, each the GlobalId of a UUID."""
    found = set()
    for match in ROOTED.finditer(data):
        text = match.group(1).decode("ascii")
        try:
            entity_id_of(text)
        except ValueError:
            continue
        found.add(text)
    return frozenset(found)


def changed(before: frozenset[str], after: frozenset[str]) -> tuple[frozenset[str], frozenset[str]]:
    """The GlobalIds the edit took away and those it added."""
    return before - after, after - before


def naming(
    gids: frozenset[str], paths: dict[str, str], ids: tuple[str, ...], seeds: frozenset[str] = frozenset()
) -> frozenset[str]:
    """The GlobalIds of `gids` that name one of `ids` or `seeds` (GlobalIds): the GlobalId of an id or a
    seed itself, one whose path holds an id in either text form of a UUID or a seed, and, in turn, one
    whose path holds a GlobalId already found (the relationship `rel/contains/<GlobalId>` of a product
    that names it)."""
    forms = {form for entity_id in ids for form in (str(uuid.UUID(entity_id)), uuid.UUID(entity_id).hex)}
    named = {global_id(entity_id) for entity_id in ids} | set(seeds)
    found = {gid for gid in gids if gid in named}
    texts = forms | named
    growing = True
    while growing:
        growing = False
        for gid in gids - found:
            path = paths.get(gid)
            if path is not None and any(text in path for text in texts):
                found.add(gid)
                texts.add(gid)
                growing = True
    return frozenset(found)


def along(session: Any, tracks: tuple[str, ...]) -> frozenset[str]:
    """The GlobalIds of the objects placed along `tracks`, generated ones included."""
    return frozenset(
        global_id(item["guid"])
        for item in session.call("object.list", {})["objects"]
        if item["placement"].get("kind") == "lrs" and item["placement"].get("alignment_id") in tracks
    )


@pytest.fixture(scope="module")
def runs(tmp_path_factory):
    """Exports the fixture after each edit of the table, from one session, in this process."""
    project = ifc_fixture.cached(tmp_path_factory)
    ids = ifc_fixture.ids_of(project)
    out_dir = tmp_path_factory.mktemp("guid_stability")
    paths: dict[str, str] = {}
    real = uuid.uuid5

    def watched(namespace: uuid.UUID, name: str) -> uuid.UUID:
        made = real(namespace, name)
        paths[global_id(str(made))] = name
        return made

    results: dict[str, Export] = {}
    extra: dict[str, Any] = {}
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(jobs, "run_job", _in_process)
        patch.setattr(uuid, "uuid5", watched)
        session = ifc_fixture.open_copy(project, out_dir / "session")
        try:

            def export(name: str) -> Export:
                out = out_dir / name / "fixture.ifc"  # the header holds the file's name
                out.parent.mkdir()
                ifc_fixture.export(session, ids, out)
                data = out.read_bytes()
                if name == "baseline":
                    extra["baseline_file"] = out
                else:
                    out.unlink()
                results[name] = Export(hashlib.sha256(data).hexdigest(), len(data), global_ids_of(data))
                return results[name]

            def undo(count: int) -> None:
                for _ in range(count):
                    session.call("history.undo", {})
                session.settle()

            export("baseline")
            export("again")
            session.call("object.move", {"ids": [ids.track_objects[4]], "delta": {"dy": MOVE_DELTA_M}})
            undo(1)
            export("undone")
            session.call("object.move", {"ids": [ids.track_objects[4]], "delta": {"dy": MOVE_DELTA_M}})
            session.call("object.set", {"id": ids.track_objects[2], "parameters": {"height": MAST_HEIGHT_M}})
            extra["stage"] = session.call("stage.create", {"name": "Late works"})["id"]
            overridden = session.call("object.get", {"id": ids.world_objects[3]})["object"]
            extra["overridden"] = global_id(overridden["guid"])
            session.call(
                "entity.set_ifc",
                {
                    "ids": [ids.world_objects[3]],
                    "ifc_class": "IfcBuildingElementProxy",
                    "predefined_type": "ELEMENT",
                },
            )
            export("no_change_edits")
            undo(4)
            tracks = (ids.design, ids.parallel)
            extra["along"] = along(session, tracks)
            pi = session.call("design.get", {"design_id": ids.design})["pis"][PI_INDEX]
            session.call(
                "design.edit",
                {
                    "design_id": ids.design,
                    "edit": {"kind": "move_pi", "index": PI_INDEX, "e": pi["e"] + PI_SHIFT_M, "n": pi["n"]},
                },
            )
            export("pi_moved")
            extra["along"] |= along(session, tracks)
            undo(1)
            listed = session.call("object.list", {"generator": ids.array})["objects"]
            extra["masts"] = tuple((item["id"], item["guid"]) for item in listed)
            session.call("generator.set", {"id": ids.array, "parameters": {"height": MAST_HEIGHT_M}})
            export("regenerated")
            undo(1)
            deleted = session.call("object.get", {"id": ids.world_objects[5]})["object"]
            extra["deleted"] = (deleted["id"], deleted["guid"])
            session.call("object.delete", {"ids": [ids.world_objects[5]]})
            export("deleted")
            undo(1)
        finally:
            session.close()
    extra["ids"] = ids
    extra["paths"] = paths
    extra["project_file"] = project
    return results, extra


def test_the_global_ids_read_from_the_bytes_are_those_of_the_rooted_entities(runs):
    """The reading the other tests rely on, against ifcopenshell, on the baseline export."""
    results, extra = runs
    file = ifcopenshell.open(str(extra["baseline_file"]))
    assert results["baseline"].gids == frozenset(root.GlobalId for root in file.by_type("IfcRoot"))


def test_two_exports_with_the_fixed_time_are_byte_identical(runs):
    results, _extra = runs
    assert (results["again"].digest, results["again"].size) == (
        results["baseline"].digest,
        results["baseline"].size,
    )


def test_an_edit_followed_by_its_undo_gives_the_same_bytes(runs):
    results, _extra = runs
    assert results["undone"].digest == results["baseline"].digest


def test_moving_an_object_its_parameters_a_stage_and_an_override_change_no_global_id(runs):
    results, extra = runs
    removed, added = changed(results["baseline"].gids, results["no_change_edits"].gids)
    assert not removed, sorted(extra["paths"].get(gid, gid) for gid in removed)[:20]
    assert global_id(extra["stage"]) in added
    new = naming(added, extra["paths"], (extra["stage"],), frozenset({extra["overridden"]}))
    linked = {gid for gid in added if extra["paths"].get(gid, "").startswith(SEQUENCE_PREFIX)}
    assert len(linked) <= 1
    assert not added - new - linked, sorted(extra["paths"].get(gid, gid) for gid in added - new - linked)


def test_moving_a_pi_changes_only_the_global_ids_of_the_design_and_its_derived_track(runs):
    results, extra = runs
    ids = extra["ids"]
    removed, added = changed(results["baseline"].gids, results["pi_moved"].gids)
    either = removed | added
    outside = either - naming(either, extra["paths"], (ids.design, ids.parallel), extra["along"])
    assert not outside, sorted(extra["paths"].get(gid, gid) for gid in outside)[:20]


def test_regenerating_the_catenary_array_keeps_every_masts_global_id(runs):
    results, extra = runs
    masts = extra["masts"]
    assert masts
    after = results["regenerated"].gids
    assert {global_id(guid) for _id, guid in masts} <= after
    assert changed(results["baseline"].gids, after) == (frozenset(), frozenset())


def test_deleting_an_object_takes_away_only_its_own_global_ids(runs):
    results, extra = runs
    object_id, guid = extra["deleted"]
    removed, added = changed(results["baseline"].gids, results["deleted"].gids)
    assert global_id(guid) in removed
    others = removed - naming(removed, extra["paths"], (object_id, guid))
    assert not others, sorted(extra["paths"].get(gid, gid) for gid in others)[:20]
    assert not added


def test_the_naming_follows_a_relationship_to_the_product_it_names():
    design = str(uuid.UUID(int=7))
    rail = global_id(str(uuid.UUID(int=8)))
    relation = global_id(str(uuid.UUID(int=9)))
    other = global_id(str(uuid.UUID(int=10)))
    paths = {
        rail: f"rail/{design}/p1/left",
        relation: f"rel/contains/{rail}",
        other: "rail/elsewhere/p1/left",
    }
    assert naming(frozenset({rail, relation, other}), paths, (design,)) == frozenset({rail, relation})


def test_the_naming_follows_a_property_set_to_the_seed_it_names():
    product = global_id(str(uuid.UUID(int=11)))
    pset = global_id(str(uuid.UUID(int=12)))
    defines = global_id(str(uuid.UUID(int=13)))
    paths = {pset: f"pset/{product}/Pset_ColumnCommon", defines: f"rel/defines/{pset}"}
    assert naming(frozenset({pset, defines}), paths, (), frozenset({product})) == frozenset({pset, defines})
    assert naming(frozenset({pset, defines}), paths, ()) == frozenset()


def test_the_comparison_sees_a_global_id_renamed_at_the_same_count():
    """The negative control of the comparison: one GlobalId replaced by another keeps the count, and is
    a change."""
    before = frozenset({global_id(str(uuid.UUID(int=index))) for index in range(5)})
    renamed = (before - {global_id(str(uuid.UUID(int=0)))}) | {global_id(str(uuid.UUID(int=99)))}
    assert len(renamed) == len(before)
    assert changed(before, renamed) == (
        frozenset({global_id(str(uuid.UUID(int=0)))}),
        frozenset({global_id(str(uuid.UUID(int=99)))}),
    )


def test_the_reading_skips_a_quoted_text_that_is_no_global_id():
    data = (
        b"#1=IFCWALL('3vB2YO$MX4xv5uCqZZG05x',$);\n#2=IFCPROPERTYSINGLEVALUE('PlannedConstructionXyz',$);\n"
    )
    assert global_ids_of(data) == frozenset({"3vB2YO$MX4xv5uCqZZG05x"})
