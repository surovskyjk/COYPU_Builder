"""T-210 (ADR 0027 §6): the read methods `wbs.list` and `wbs.effective`. An explicit node wins over every
rule; the first matching rule in file order wins over a later one; a subject that matches no rule is
unassigned; an object with no node of its own takes its generator's; a missing fact never matches. 5000
entities in one request take at most 100 ms (median of the repeats, scaled by `COYPU_TIMING_SCALE`)."""

from __future__ import annotations

import json
import time
from dataclasses import replace

import pytest

from coypu_design.wbs.template import template_hash
from coypu_document import settings as project_settings
from coypu_document.coypub import VariantRecord, WbsRecord
from coypu_document.definitions import record_of
from coypu_document.design_tables import DesignRow
from coypu_server import wbs_views
from coypu_server.errors import ProtocolError
from coypu_server.session import ProjectState
from timing_budget import assert_median_within_budget, measuring

TIMING_BUDGET_MS = 100
TIMING_ENTITIES = 5000
TIMING_REPEATS = 5

TEMPLATE = """schema: coypu/wbs/1
name: Views test
nodes:
  - code: "1"
    name: Earthworks
    children:
      - code: "1.1"
        name: Cut
  - code: "2"
    name: Track
  - code: "3"
    name: Structures
rules:
  - match:
      kind: object
      item: "Rail*"
    wbs: "2"
  - match:
      kind: object
      item: "Rail*"
    wbs: "1.1"
  - match:
      kind: object
      ifc_class: IfcRailway
    wbs: "2"
  - match:
      kind: structure
      structure_kind: bridge
    wbs: "3"
"""

RAIL_ITEM = record_of("item", "Rail_UIC60", "1", "schema: coypu/item/1\nifc:\n  class: IfcRailway\n")
BARE_ITEM = record_of("item", "Bollard", "1", "schema: coypu/item/1\nname: Bollard\n")
BRIDGE = record_of("structure", "Viaduct", "1", "schema: coypu/structure/1\nname: Viaduct\nkind: bridge\n")


@pytest.fixture(autouse=True)
def _no_session_needed(monkeypatch):
    """The views read the project a session holds; a test passes the project itself as the session."""
    monkeypatch.setattr(wbs_views.handlers, "_require_project", lambda session: session)


def _project() -> ProjectState:
    return ProjectState(project_id="project-1")


def _row(
    row_id: str, *, kind: str = "object", data: dict | None = None, wbs_id=None, parent=None
) -> DesignRow:
    return DesignRow(
        id=row_id,
        kind=kind,
        parent=parent,
        data=json.dumps(data or {}),
        variant_id="variant-1",
        lineage=row_id,
        status="new",
        wbs_id=wbs_id,
    )


def _node(project: ProjectState, node_id: str, code: str, parent: str | None = None) -> str:
    project.wbs = (*project.wbs, WbsRecord(node_id, parent, code, code))
    return node_id


def _activate(project: ProjectState, text: str = TEMPLATE) -> str:
    digest = template_hash(text)
    project.definitions[digest] = record_of("wbs", "Views test", "1", text)
    project.settings[project_settings.ACTIVE_WBS] = project_settings.canonical_text(digest)
    return digest


def _effective(project: ProjectState, ids: list[str]) -> dict[str, tuple[str | None, str]]:
    result, _blobs = wbs_views.handle_wbs_effective(project, {"ids": ids})
    return {item["id"]: (item["code"], item["why"]) for item in result["items"]}


def test_an_explicit_node_wins_over_every_rule():
    project = _project()
    _node(project, "n-track", "2")
    _node(project, "n-cut", "1.1")
    project.design = {
        "o1": _row("o1", data={"name": "Rail_UIC60"}, wbs_id="n-cut"),
    }
    _activate(project)
    assert _effective(project, ["o1"]) == {"o1": ("1.1", "explicit")}


def test_the_first_matching_rule_in_file_order_wins():
    project = _project()
    _node(project, "n-track", "2")
    _node(project, "n-cut", "1.1")
    project.design = {"o1": _row("o1", data={"name": "Rail_UIC60", "ref": "x"})}
    _activate(project)
    assert _effective(project, ["o1"]) == {"o1": ("2", "rule 0")}


def test_a_rule_whose_node_is_missing_is_skipped_for_the_next_one():
    project = _project()
    _node(project, "n-cut", "1.1")
    project.design = {"o1": _row("o1", data={"name": "Rail_UIC60"})}
    _activate(project)
    assert _effective(project, ["o1"]) == {"o1": ("1.1", "rule 1")}


def test_a_subject_matching_no_rule_is_unassigned():
    project = _project()
    project.design = {"o1": _row("o1", data={"name": "Bollard"})}
    _activate(project)
    assert _effective(project, ["o1"]) == {"o1": (None, "unassigned")}


def test_an_ifc_class_fact_matches_only_when_the_item_definition_states_it():
    project = _project()
    project.definitions[RAIL_ITEM.sha256] = RAIL_ITEM
    project.definitions[BARE_ITEM.sha256] = BARE_ITEM
    project.design = {
        "rail": _row("rail", data={"name": "Bollard", "ref": RAIL_ITEM.sha256}),
        "bollard": _row("bollard", data={"name": "Bollard", "ref": BARE_ITEM.sha256}),
    }
    _node(project, "n-track", "2")
    _activate(project)
    result = _effective(project, ["rail", "bollard"])
    assert result["rail"] == ("2", "rule 2")
    assert result["bollard"] == (None, "unassigned")


def test_a_structure_kind_fact_comes_from_the_family_definition():
    project = _project()
    project.definitions[BRIDGE.sha256] = BRIDGE
    project.design = {"s1": _row("s1", kind="structure", data={"family": BRIDGE.sha256})}
    _node(project, "n-structures", "3")
    _activate(project)
    assert _effective(project, ["s1"]) == {"s1": ("3", "rule 3")}


def test_an_object_with_no_node_of_its_own_takes_its_generators():
    project = _project()
    _node(project, "n-cut", "1.1")
    project.design = {
        "gen": _row("gen", kind="generator", data={"name": "Sleeper row"}, wbs_id="n-cut"),
        "o1": _row("o1", data={"name": "Bollard"}, parent="gen"),
    }
    _activate(project)
    assert _effective(project, ["o1"]) == {"o1": ("1.1", "explicit")}


def test_an_unknown_entity_is_not_found():
    project = _project()
    with pytest.raises(ProtocolError) as refused:
        wbs_views.handle_wbs_effective(project, {"ids": ["nope"]})
    assert refused.value.key == "wbs.unknown_entity"


def test_without_an_active_template_only_explicit_nodes_assign():
    project = _project()
    _node(project, "n-track", "2")
    project.design = {"o1": _row("o1", data={"name": "Rail_UIC60"}), "o2": _row("o2", wbs_id="n-track")}
    assert _effective(project, ["o1", "o2"]) == {"o1": (None, "unassigned"), "o2": ("2", "explicit")}


def _variant(project: ProjectState, variant_id: str = "variant-1") -> None:
    project.variants = (VariantRecord(variant_id, "Base", True, None, "2026-12-15T00:00:00+00:00", ""),)


def test_wbs_list_counts_only_the_rows_of_the_active_variant():
    project = _project()
    _variant(project)
    _node(project, "n-2", "3.2")
    project.design = {
        "o1": _row("o1", wbs_id="n-2"),
        "o2": _row("o2", wbs_id="n-2"),
        "o3": _row("o3", wbs_id="n-2"),
    }
    project.design["o3"] = replace(project.design["o3"], variant_id="variant-2")
    _activate(project)
    result, _blobs = wbs_views.handle_wbs_list(project, None)
    assert {node["code"]: node["explicit"] for node in result["nodes"]} == {"3.2": 2}


def test_wbs_list_sorts_naturally_and_counts_the_explicit_rows():
    project = _project()
    _variant(project)
    _node(project, "n-10", "3.10")
    _node(project, "n-2", "3.2")
    _node(project, "n-3", "3")
    project.design = {"o1": _row("o1", wbs_id="n-2"), "o2": _row("o2", wbs_id="n-2"), "o3": _row("o3")}
    digest = _activate(project)
    result, _blobs = wbs_views.handle_wbs_list(project, None)
    assert [node["code"] for node in result["nodes"]] == ["3", "3.2", "3.10"]
    explicit = {node["code"]: node["explicit"] for node in result["nodes"]}
    assert explicit == {"3": 0, "3.2": 2, "3.10": 0}
    assert result["template_hash"] == digest
    assert result["template_name"] == "Views test"


def test_wbs_list_without_a_template_names_none():
    project = _project()
    result, _blobs = wbs_views.handle_wbs_list(project, None)
    assert result["template_hash"] is None
    assert result["template_name"] is None
    assert len(result["nodes"]) == 0


def test_five_thousand_entities_take_at_most_one_hundred_milliseconds():
    project = _project()
    _node(project, "n-track", "2")
    _node(project, "n-cut", "1.1")
    project.definitions[RAIL_ITEM.sha256] = RAIL_ITEM
    project.design = {
        f"o{index}": _row(
            f"o{index}",
            data={"name": "Rail_UIC60", "ref": RAIL_ITEM.sha256} if index % 2 else {"name": "Bollard"},
        )
        for index in range(TIMING_ENTITIES)
    }
    _activate(project)
    ids = list(project.design)
    _effective(project, ids[:50])
    times_ms: list[float] = []
    with measuring():
        for _repeat in range(TIMING_REPEATS):
            started = time.perf_counter()
            _effective(project, ids)
            times_ms.append((time.perf_counter() - started) * 1000)
    print(f"\nwbs.effective 5000 entities (ms): {[round(t, 1) for t in times_ms]}")
    assert_median_within_budget(times_ms, TIMING_BUDGET_MS, "wbs.effective for 5000 entities")
