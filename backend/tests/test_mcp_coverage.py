"""T-232 criterion 1: every method of the registry is an MCP tool or excluded with a reason (ADR 0028 §4).

The record of the exposed tools is the generated list in `docs/mcp.md`, and the exclusions are `EXCLUDED`, by
exact name. A method the registry gains fails `test_every_method_is_exposed_or_excluded` by name until it is
placed: by running `tools/gen_mcp_doc.py`, which lists it, or by excluding it with a reason. The fake
registries below are the rule's own mutants.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

pytest.importorskip("mcp")

from coypu_mcp import tools  # noqa: E402
from coypu_mcp.exclusions import EXCLUDED, REASONS, coverage_problems  # noqa: E402
from coypu_mcp.tool_list import listed_methods, rewrite  # noqa: E402
from coypu_protocol.messages import METHODS, Stability  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
MCP_DOC = REPO / "docs" / "mcp.md"
GENERATOR = REPO / "tools" / "gen_mcp_doc.py"


def _doc() -> str:
    with open(MCP_DOC, encoding="utf-8", newline="") as handle:
        return handle.read()


def _registry() -> list[tuple[str, str]]:
    return [(spec.name, spec.stability.value) for spec in METHODS]


def test_every_method_is_exposed_or_excluded():
    assert coverage_problems(_registry(), EXCLUDED, listed_methods(_doc())) == []


def test_the_generated_list_in_the_docs_is_current():
    doc = _doc()
    assert rewrite(doc) == doc, "run `uv run python ../tools/gen_mcp_doc.py` from backend/"


def test_the_listed_tools_are_the_generated_table_with_their_tool_names():
    listed = listed_methods(_doc())
    assert listed == {spec.method: spec.tool for spec in tools.visible_tools(True)}
    assert len(listed) == len(tools.ALL_TOOLS)


def test_the_reasons_are_the_closed_set_of_the_spec():
    assert set(REASONS) == {"session", "client_event", "binary_display", "internal"}
    assert set(EXCLUDED.values()) <= set(REASONS)


def test_every_internal_method_is_excluded_as_internal():
    internal = {spec.name for spec in METHODS if spec.stability is Stability.INTERNAL}
    recovery = {"project.close", "recovery.list", "recovery.open", "recovery.delete"}  # T-326
    assert internal == {"view.capture_result", "review.attach_snapshot"} | recovery
    assert {name for name, reason in EXCLUDED.items() if reason == "internal"} == internal


def test_job_cancel_stays_exposed_and_the_session_methods_are_excluded():
    assert tools.tool_named("job_cancel") is not None
    assert EXCLUDED["session.hello"] == EXCLUDED["session.ping"] == "session"


def test_the_generator_check_passes_and_a_stale_page_fails_it(tmp_path, monkeypatch, capsys):
    spec = importlib.util.spec_from_file_location("gen_mcp_doc", GENERATOR)
    assert spec is not None and spec.loader is not None
    generator = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(generator)
    assert generator.main(["--check"]) == 0
    stale = tmp_path / "mcp.md"
    with open(stale, "w", encoding="utf-8", newline="") as handle:
        handle.write(_doc().replace("| `project_get` | `project.get` |", "| `project_got` | `project.get` |"))
    monkeypatch.setattr(generator, "DOCS_PATH", stale)
    assert generator.main(["--check"]) == 1
    assert "project_got" in capsys.readouterr().out
    assert generator.main([]) == 0
    assert generator.main(["--check"]) == 0


# --- the rule's mutants: fake registries and fake lists ---------------------------------------------------

_FAKE_REGISTRY = [("a.read", "experimental"), ("a.hidden", "experimental"), ("a.app_only", "internal")]
_FAKE_EXCLUDED = {"a.hidden": "binary_display", "a.app_only": "internal"}
_FAKE_LISTED = ["a.read"]


def test_the_fake_registry_is_covered():
    assert coverage_problems(_FAKE_REGISTRY, _FAKE_EXCLUDED, _FAKE_LISTED) == []


def test_a_new_method_fails_until_it_is_placed_and_the_problem_names_it():
    registry = [*_FAKE_REGISTRY, ("a.new_method", "experimental")]
    problems = coverage_problems(registry, _FAKE_EXCLUDED, _FAKE_LISTED)
    assert len(problems) == 1
    assert problems[0].startswith("a.new_method: neither exposed nor excluded")
    assert coverage_problems(registry, _FAKE_EXCLUDED, [*_FAKE_LISTED, "a.new_method"]) == []
    assert coverage_problems(registry, {**_FAKE_EXCLUDED, "a.new_method": "client_event"}, _FAKE_LISTED) == []


def test_a_method_both_exposed_and_excluded_fails_by_name():
    problems = coverage_problems(_FAKE_REGISTRY, _FAKE_EXCLUDED, [*_FAKE_LISTED, "a.hidden"])
    assert problems == ["a.hidden: both exposed and excluded"]


def test_an_excluded_name_the_registry_lacks_fails_by_name():
    problems = coverage_problems(_FAKE_REGISTRY, {**_FAKE_EXCLUDED, "a.gone": "session"}, _FAKE_LISTED)
    assert problems == ["a.gone: excluded, but the registry has no such method"]


def test_a_reason_outside_the_closed_set_fails_by_name():
    problems = coverage_problems(_FAKE_REGISTRY, {**_FAKE_EXCLUDED, "a.hidden": "too big"}, _FAKE_LISTED)
    assert len(problems) == 1
    assert problems[0].startswith("a.hidden: the reason 'too big' is not one of")


def test_an_internal_method_needs_the_internal_reason_and_is_never_listed():
    wrong = coverage_problems(_FAKE_REGISTRY, {**_FAKE_EXCLUDED, "a.app_only": "client_event"}, _FAKE_LISTED)
    assert wrong == ["a.app_only: stability internal, so its reason must be 'internal'"]
    excluded = {"a.hidden": "binary_display"}
    listed = coverage_problems(_FAKE_REGISTRY, excluded, [*_FAKE_LISTED, "a.app_only"])
    assert listed == ["a.app_only: stability internal, so it is never exposed"]


def test_a_listed_name_the_registry_lacks_fails_by_name():
    problems = coverage_problems(_FAKE_REGISTRY, _FAKE_EXCLUDED, [*_FAKE_LISTED, "a.removed"])
    assert problems == ["a.removed: listed as a tool, but the registry has no such method"]
