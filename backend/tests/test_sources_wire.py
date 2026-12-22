"""T-266 contract 2 on the wire: `CheckIssueDTO` carries an issue's `rule`, `source`, `typical` and
`source_note`; a BCF topic made from an issue says its Rule and Source under its sentence; the MCP resource
`coypu://issues` lists the three fields.

The app exports check issues as BCF topics (`review_bcf`) and through the MCP resource; there is no tabular
check report, so these are the exports that carry the rule and its source (T-266, As built).
"""

from __future__ import annotations

from coypu_design.checks.issues import Issue
from coypu_mcp import resources as mcp_resources
from coypu_server.check_view import issue_dto
from coypu_server.review_bcf import TYPICAL_SOURCE, issue_description


def _issue(**fields) -> Issue:
    base = Issue.make(
        "cant.max",
        "alignment",
        objects=("d",),
        s_from=10.0,
        s_to=20.0,
        value=160.0,
        limit=150.0,
        unit="mm",
        args={"design": "d", "pi": 1},
        rule="cant.max",
    )
    from dataclasses import replace

    return replace(base, **fields)


def test_the_issue_dto_carries_the_rule_and_its_source():
    dto = issue_dto(_issue(source="Rule book A, art. 1", typical=False, source_note="the maximum"), {})
    assert (dto.rule, dto.source, dto.typical, dto.source_note) == (
        "cant.max",
        "Rule book A, art. 1",
        False,
        "the maximum",
    )
    plain = issue_dto(_issue(rule=""), {})
    assert (plain.rule, plain.source, plain.typical, plain.source_note) == ("", "", False, "")


def test_a_bcf_description_says_the_rule_and_the_source_under_the_sentence():
    text = issue_description("Cant above its maximum", _issue(source="Rule book A, art. 1", source_note="n"))
    assert text.split("\n") == [
        "Cant above its maximum (check.cant.max)",
        "Rule: cant.max",
        "Source: Rule book A, art. 1; n",
    ]


def test_a_bcf_description_says_typical_value_for_a_typical_limit():
    text = issue_description("x", _issue(source="", typical=True, source_note="no source gives it"))
    assert text.split("\n")[1:] == ["Rule: cant.max", f"Source: {TYPICAL_SOURCE}; no source gives it"]


def test_a_bcf_description_of_an_issue_without_a_rule_is_the_sentence_and_key_only():
    assert issue_description("x", _issue(rule="")) == "x (check.cant.max)"
    assert issue_description("x", _issue(source="")) == "x (check.cant.max)\nRule: cant.max"


def test_the_mcp_issue_resource_lists_the_rule_and_its_source():
    assert {"rule", "source", "typical"} <= set(mcp_resources._ISSUE_FIELDS)
