"""T-210 (ADR 0027 §6): the WBS commands, run on a project held in memory. Each executor checks every refusal
before it changes the project, returns its result, and names the row groups it touched (which
`commands.run` records for undo and redo). A rename or a move takes the descendants' codes with it; a
delete of a node in use is refused unless its rows are reassigned; a template applies once and keeps the
nodes the project already has."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest

from coypu_document import settings as project_settings
from coypu_document.definitions import record_of
from coypu_document.design_tables import DesignRow
from coypu_document.recorder import DEFINITION, ENTITY, SETTING, WBS
from coypu_protocol.messages import ErrorCode
from coypu_protocol.messages_wbs import (
    EntitySetWbsParams,
    ProjectSetSettingParams,
    WbsApplyTemplateParams,
    WbsCreateParams,
    WbsDeleteParams,
    WbsMoveParams,
    WbsUpdateParams,
)
from coypu_server import wbs_commands  # noqa: F401 (registers the commands)
from coypu_server.commands import COMMANDS
from coypu_server.errors import ProtocolError
from coypu_server.session import ProjectState

EXAMPLE = (
    Path(__file__).resolve().parents[1] / "packages/design/src/coypu_design/wbs/catalogue/example_wbs.yaml"
)


def _run(name: str, project: ProjectState, params):
    return COMMANDS[name].execute(None, project, params)


def _project() -> ProjectState:
    return ProjectState(project_id="project-1")


def _row(
    row_id: str, *, wbs_id: str | None = None, kind: str = "object", parent: str | None = None
) -> DesignRow:
    data = json.dumps({"name": "Rail_UIC60"}) if kind == "object" else "{}"
    return DesignRow(
        id=row_id,
        kind=kind,
        parent=parent,
        data=data,
        variant_id="variant-1",
        lineage=row_id,
        status="new",
        wbs_id=wbs_id,
    )


def _tree(project: ProjectState) -> dict[str, str]:
    """The codes by node id."""
    return {node.id: node.code for node in project.wbs}


def _create(project: ProjectState, code: str, name: str, parent_id: str | None = None) -> str:
    result, _keys = _run("wbs.create", project, WbsCreateParams(code=code, name=name, parent_id=parent_id))
    return result["id"]


def _refused(callable_, key: str, code: ErrorCode = ErrorCode.BAD_PARAMS) -> ProtocolError:
    with pytest.raises(ProtocolError) as refused:
        callable_()
    assert refused.value.key == key, refused.value.key
    assert refused.value.code == code
    return refused.value


def test_create_adds_a_top_node_and_names_its_row_group():
    project = _project()
    result, keys = _run("wbs.create", project, WbsCreateParams(code="1", name="Earthworks"))
    assert [(node.code, node.name, node.parent_id) for node in project.wbs] == [("1", "Earthworks", None)]
    assert keys == frozenset({(WBS, result["id"])})


def test_create_under_a_parent_takes_the_parents_code_as_its_prefix():
    project = _project()
    parent = _create(project, "3", "Junctions")
    child = _create(project, "3.2", "Points", parent)
    assert _tree(project)[child] == "3.2"
    assert next(node for node in project.wbs if node.id == child).parent_id == parent


def test_create_refuses_a_code_outside_its_parent_before_it_changes_anything():
    project = _project()
    parent = _create(project, "3", "Junctions")
    before = tuple(project.wbs)
    _refused(
        lambda: _run("wbs.create", project, WbsCreateParams(code="4.1", name="x", parent_id=parent)),
        "wbs.code_outside_parent",
    )
    assert tuple(project.wbs) == before


def test_create_refuses_a_code_already_in_the_tree():
    project = _project()
    _create(project, "1", "Earthworks")
    _refused(lambda: _run("wbs.create", project, WbsCreateParams(code="1", name="Again")), "wbs.code_taken")


@pytest.mark.parametrize("code", ["", "a b", "-x", "A" * 33])
def test_create_refuses_a_malformed_code(code):
    _refused(lambda: _run("wbs.create", _project(), WbsCreateParams(code=code, name="x")), "wbs.bad_code")


@pytest.mark.parametrize("name", ["", "   ", "bad\x07name"])
def test_create_refuses_a_name_that_is_empty_or_holds_a_control_character(name):
    _refused(lambda: _run("wbs.create", _project(), WbsCreateParams(code="1", name=name)), "wbs.bad_name")


def test_create_refuses_an_unknown_parent_as_not_found():
    _refused(
        lambda: _run("wbs.create", _project(), WbsCreateParams(code="1.1", name="x", parent_id="nope")),
        "wbs.unknown_node",
        ErrorCode.NOT_FOUND,
    )


def test_update_renames_the_node_and_takes_the_descendants_prefix_along():
    project = _project()
    parent = _create(project, "3", "Junctions")
    child = _create(project, "3.1", "Points", parent)
    grandchild = _create(project, "3.1.2", "Stock rails", child)
    result, keys = _run("wbs.update", project, WbsUpdateParams(id=parent, code="7"))
    assert result["code"] == "7"
    assert _tree(project) == {parent: "7", child: "7.1", grandchild: "7.1.2"}
    assert keys == frozenset({(WBS, parent), (WBS, child), (WBS, grandchild)})


def test_update_with_only_a_name_changes_no_code_and_names_only_the_node():
    project = _project()
    parent = _create(project, "3", "Junctions")
    _child = _create(project, "3.1", "Points", parent)
    _result, keys = _run("wbs.update", project, WbsUpdateParams(id=parent, name="Switches"))
    assert keys == frozenset({(WBS, parent)})
    assert _tree(project)[parent] == "3"


def test_update_refuses_a_clash_and_changes_nothing():
    project = _project()
    first = _create(project, "3", "Junctions")
    child = _create(project, "3.1", "Points", first)
    _create(project, "7", "Other")
    before = tuple(project.wbs)
    _refused(lambda: _run("wbs.update", project, WbsUpdateParams(id=first, code="7")), "wbs.code_taken")
    assert tuple(project.wbs) == before
    assert _tree(project)[child] == "3.1"


def test_update_of_an_unknown_node_is_not_found():
    _refused(
        lambda: _run("wbs.update", _project(), WbsUpdateParams(id="nope", name="x")),
        "wbs.unknown_node",
        ErrorCode.NOT_FOUND,
    )


def test_move_puts_the_subtree_under_its_new_parent_with_the_new_prefixes():
    project = _project()
    earthworks = _create(project, "1", "Earthworks")
    cut = _create(project, "1.1", "Cut", earthworks)
    track = _create(project, "2", "Track")
    result, keys = _run("wbs.move", project, WbsMoveParams(id=earthworks, code="2.5", parent_id=track))
    assert result["code"] == "2.5"
    assert _tree(project) == {earthworks: "2.5", cut: "2.5.1", track: "2"}
    assert next(node for node in project.wbs if node.id == earthworks).parent_id == track
    assert (WBS, cut) in keys


def test_move_under_its_own_descendant_is_refused():
    project = _project()
    parent = _create(project, "3", "Junctions")
    child = _create(project, "3.1", "Points", parent)
    _refused(
        lambda: _run("wbs.move", project, WbsMoveParams(id=parent, code="3.1.9", parent_id=child)),
        "wbs.move_into_self",
    )
    assert _tree(project)[parent] == "3"


def test_delete_of_an_unused_subtree_removes_every_node_in_it():
    project = _project()
    parent = _create(project, "3", "Junctions")
    child = _create(project, "3.1", "Points", parent)
    other = _create(project, "4", "Structures")
    result, keys = _run("wbs.delete", project, WbsDeleteParams(id=parent))
    assert result == {"id": parent, "removed": 2, "reassigned": 0}
    assert set(_tree(project)) == {other}
    assert keys == frozenset({(WBS, parent), (WBS, child)})


def test_delete_of_a_node_in_use_is_refused_with_the_count():
    project = _project()
    node = _create(project, "3", "Junctions")
    project.design = {"o1": _row("o1", wbs_id=node), "o2": _row("o2", wbs_id=node), "o3": _row("o3")}
    error = _refused(lambda: _run("wbs.delete", project, WbsDeleteParams(id=node)), "wbs.in_use")
    assert error.message_args == {"count": 2}
    assert set(_tree(project)) == {node}


def test_delete_of_a_node_another_variant_uses_is_refused_because_the_tree_is_shared():
    project = _project()
    node = _create(project, "3", "Junctions")
    project.design = {"o1": _row("o1", wbs_id=node)}
    project.design["o1"] = replace(project.design["o1"], variant_id="variant-2")
    error = _refused(lambda: _run("wbs.delete", project, WbsDeleteParams(id=node)), "wbs.in_use")
    assert error.message_args == {"count": 1}


def test_delete_with_a_reassignment_moves_the_rows_and_names_them():
    project = _project()
    node = _create(project, "3", "Junctions")
    target = _create(project, "9", "Other")
    project.design = {"o1": _row("o1", wbs_id=node), "o2": _row("o2")}
    result, keys = _run("wbs.delete", project, WbsDeleteParams(id=node, reassign_to=target))
    assert result == {"id": node, "removed": 1, "reassigned": 1}
    assert project.design["o1"].wbs_id == target
    assert project.design["o2"].wbs_id is None
    assert (ENTITY, "o1") in keys
    assert (ENTITY, "o2") not in keys


def test_delete_refuses_a_reassignment_into_the_node_being_deleted():
    project = _project()
    parent = _create(project, "3", "Junctions")
    child = _create(project, "3.1", "Points", parent)
    project.design = {"o1": _row("o1", wbs_id=parent)}
    _refused(
        lambda: _run("wbs.delete", project, WbsDeleteParams(id=parent, reassign_to=child)),
        "wbs.reassign_into_subtree",
    )
    assert set(_tree(project)) == {parent, child}


def test_apply_template_creates_the_missing_nodes_in_file_order_and_records_the_definition():
    project = _project()
    text = EXAMPLE.read_text(encoding="utf-8")
    result, keys = _run("wbs.apply_template", project, WbsApplyTemplateParams(text=text))
    assert result["created"] == 13
    assert len(project.wbs) == 13
    assert result["hash"] in project.definitions
    assert project.definitions[result["hash"]].kind == "wbs"
    assert project.settings[project_settings.ACTIVE_WBS] == project_settings.canonical_text(result["hash"])
    assert (DEFINITION, result["hash"]) in keys
    assert (SETTING, project_settings.ACTIVE_WBS) in keys


def test_apply_template_keeps_the_nodes_the_project_already_has():
    project = _project()
    existing = _create(project, "1", "My own earthworks")
    text = EXAMPLE.read_text(encoding="utf-8")
    result, _keys = _run("wbs.apply_template", project, WbsApplyTemplateParams(text=text))
    assert result["created"] == 12
    kept = next(node for node in project.wbs if node.id == existing)
    assert kept.name == "My own earthworks"


def test_applying_the_same_template_twice_changes_nothing_the_second_time():
    project = _project()
    text = EXAMPLE.read_text(encoding="utf-8")
    _run("wbs.apply_template", project, WbsApplyTemplateParams(text=text))
    before = tuple(project.wbs)
    result, keys = _run("wbs.apply_template", project, WbsApplyTemplateParams(text=text))
    assert result["created"] == 0
    assert tuple(project.wbs) == before
    assert keys == frozenset()


def test_apply_template_by_hash_uses_the_definition_the_project_holds():
    project = _project()
    text = EXAMPLE.read_text(encoding="utf-8")
    first, _keys = _run("wbs.apply_template", project, WbsApplyTemplateParams(text=text))
    project.wbs = ()
    again, _keys = _run("wbs.apply_template", project, WbsApplyTemplateParams(hash=first["hash"]))
    assert again["created"] == 13


def test_apply_template_refuses_a_hash_the_project_does_not_hold():
    _refused(
        lambda: _run("wbs.apply_template", _project(), WbsApplyTemplateParams(hash="0" * 64)),
        "wbs.template_unknown",
        ErrorCode.NOT_FOUND,
    )


def test_apply_template_refuses_both_or_neither_of_text_and_hash():
    text = EXAMPLE.read_text(encoding="utf-8")
    _refused(
        lambda: _run("wbs.apply_template", _project(), WbsApplyTemplateParams(text=text, hash="0" * 64)),
        "wbs.apply_one_of",
    )
    _refused(lambda: _run("wbs.apply_template", _project(), WbsApplyTemplateParams()), "wbs.apply_one_of")


def test_apply_template_by_builtin_name_applies_the_example_the_backend_ships():
    """T-251 contract 3: the client names the example; the backend reads it from its package."""
    project = _project()
    result, keys = _run("wbs.apply_template", project, WbsApplyTemplateParams(builtin="example"))
    assert result["created"] == 13
    by_text = _project()
    expected, _keys = _run(
        "wbs.apply_template", by_text, WbsApplyTemplateParams(text=EXAMPLE.read_text(encoding="utf-8"))
    )
    assert result["hash"] == expected["hash"]
    assert [(node.code, node.name) for node in project.wbs] == [
        (node.code, node.name) for node in by_text.wbs
    ]
    assert project.settings[project_settings.ACTIVE_WBS] == project_settings.canonical_text(result["hash"])
    assert (DEFINITION, result["hash"]) in keys


def test_apply_template_refuses_an_unknown_builtin_name_before_it_changes_the_project():
    project = _project()
    refused = _refused(
        lambda: _run("wbs.apply_template", project, WbsApplyTemplateParams(builtin="nonexistent")),
        "wbs.builtin_unknown",
        ErrorCode.NOT_FOUND,
    )
    assert refused.message_args == {"name": "nonexistent"}
    assert refused.message == "the backend ships no WBS template named 'nonexistent'"
    assert project.wbs == ()
    assert project.definitions == {}


@pytest.mark.parametrize(
    "fields",
    [
        {"text": "unused", "builtin": "example"},
        {"hash": "0" * 64, "builtin": "example"},
        {"text": "unused", "hash": "0" * 64, "builtin": "example"},
    ],
    ids=["text-and-builtin", "hash-and-builtin", "all-three"],
)
def test_apply_template_refuses_builtin_beside_another_field(fields):
    project = _project()
    _refused(
        lambda: _run("wbs.apply_template", project, WbsApplyTemplateParams(**fields)), "wbs.apply_one_of"
    )
    assert project.wbs == ()


def test_apply_template_refuses_an_invalid_template_before_it_changes_the_project():
    project = _project()
    _refused(
        lambda: _run(
            "wbs.apply_template",
            project,
            WbsApplyTemplateParams(text="schema: coypu/wbs/1\nname: x\nnodes: []\nrules: [\n"),
        ),
        "wbs.definition",
    )
    assert project.wbs == ()
    assert project.definitions == {}


def test_entity_set_wbs_assigns_design_rows_and_names_only_the_ones_that_changed():
    project = _project()
    node = _create(project, "3", "Junctions")
    project.design = {"o1": _row("o1"), "o2": _row("o2", wbs_id=node)}
    _result, keys = _run("entity.set_wbs", project, EntitySetWbsParams(ids=("o1", "o2"), wbs_id=node))
    assert project.design["o1"].wbs_id == node
    assert keys == frozenset({(ENTITY, "o1")})


def test_entity_set_wbs_with_null_clears_the_explicit_assignment():
    project = _project()
    node = _create(project, "3", "Junctions")
    project.design = {"o1": _row("o1", wbs_id=node)}
    result, keys = _run("entity.set_wbs", project, EntitySetWbsParams(ids=("o1",), wbs_id=None))
    assert project.design["o1"].wbs_id is None
    assert result == {"changed": 1}
    assert keys == frozenset({(ENTITY, "o1")})


def test_entity_set_wbs_refuses_an_unknown_row_before_it_changes_any():
    project = _project()
    node = _create(project, "3", "Junctions")
    project.design = {"o1": _row("o1")}
    _refused(
        lambda: _run("entity.set_wbs", project, EntitySetWbsParams(ids=("o1", "nope"), wbs_id=node)),
        "wbs.unknown_entity",
        ErrorCode.NOT_FOUND,
    )
    assert project.design["o1"].wbs_id is None


def test_entity_set_wbs_refuses_an_unknown_node():
    project = _project()
    project.design = {"o1": _row("o1")}
    _refused(
        lambda: _run("entity.set_wbs", project, EntitySetWbsParams(ids=("o1",), wbs_id="nope")),
        "wbs.unknown_node",
        ErrorCode.NOT_FOUND,
    )


def test_set_setting_stores_a_value_and_removing_it_drops_the_row():
    project = _project()
    digest = "a" * 64
    project.definitions[digest] = record_of("wbs", "Test", "1", "x")
    _result, keys = _run(
        "project.set_setting", project, ProjectSetSettingParams(key="wbs.active", value=digest)
    )
    assert project.settings["wbs.active"] == project_settings.canonical_text(digest)
    assert keys == frozenset({(SETTING, "wbs.active")})
    _result, keys = _run(
        "project.set_setting", project, ProjectSetSettingParams(key="wbs.active", value=None)
    )
    assert "wbs.active" not in project.settings
    assert keys == frozenset({(SETTING, "wbs.active")})


def test_set_setting_with_the_value_it_already_holds_names_nothing():
    project = _project()
    project.definitions["a" * 64] = record_of("wbs", "Test", "1", "x")
    _run("project.set_setting", project, ProjectSetSettingParams(key="wbs.active", value="a" * 64))
    _result, keys = _run(
        "project.set_setting", project, ProjectSetSettingParams(key="wbs.active", value="a" * 64)
    )
    assert keys == frozenset()


def test_set_setting_refuses_an_unknown_key():
    _refused(
        lambda: _run("project.set_setting", _project(), ProjectSetSettingParams(key="colour", value="red")),
        "setting.unknown_key",
    )


def test_set_setting_refuses_an_active_template_the_project_does_not_hold():
    _refused(
        lambda: _run(
            "project.set_setting", _project(), ProjectSetSettingParams(key="wbs.active", value="b" * 64)
        ),
        "wbs.template_unknown",
        ErrorCode.NOT_FOUND,
    )
