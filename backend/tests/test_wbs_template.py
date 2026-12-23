"""T-210 (ADR 0027 §6): the `coypu/wbs/1` template. The shipped example loads and its schema file is the
schema the code holds; every refusal of the tree and the rules is a `WbsDefinitionError` with its message
key; the natural order of the codes puts `3.2` before `3.10`."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from coypu_design.wbs import schema as wbs_schema
from coypu_design.wbs.template import WbsDefinitionError, load_template, natural_key, template_hash
from coypu_params.errors import DefinitionError

EXAMPLE = Path(wbs_schema.__file__).parent / "catalogue" / "example_wbs.yaml"
SCHEMA_FILE = Path(wbs_schema.__file__).parent / "wbs_1.schema.json"

BASE = """schema: coypu/wbs/1
name: Test WBS
nodes:
  - code: "1"
    name: Earthworks
    children:
      - code: "1.1"
        name: Cut
  - code: "2"
    name: Track
rules:
  - match:
      kind: object
      item: "Rail*"
    wbs: "1.1"
"""


def _with(old: str, new: str) -> str:
    assert BASE.count(old) == 1, old
    return BASE.replace(old, new)


def test_the_example_loads_with_its_nodes_and_rules():
    text = EXAMPLE.read_text(encoding="utf-8")
    template = load_template(text, source="example")
    assert template.name == "Example WBS (synthetic)"
    assert len(template.nodes) == 13
    assert len(template.rules) == 46
    assert template.hash == template_hash(text)
    assert len(template.hash) == 64


def test_the_example_file_has_no_carriage_return_bytes():
    assert b"\r" not in EXAMPLE.read_bytes()


def test_the_schema_file_is_the_schema_the_code_holds():
    assert json.loads(SCHEMA_FILE.read_text(encoding="utf-8")) == json.loads(
        json.dumps(wbs_schema.WBS_SCHEMA_1)
    )


def test_the_schema_file_has_no_carriage_return_bytes():
    assert b"\r" not in SCHEMA_FILE.read_bytes()


def test_a_valid_template_loads_with_the_codes_it_names():
    template = load_template(BASE)
    assert [node.code for node in template.nodes] == ["1", "1.1", "2"]
    assert template.nodes[1].parent == "1"
    assert template.codes == frozenset({"1", "1.1", "2"})
    assert len(template.rules) == 1
    assert template.rules[0].code == "1.1"


def test_a_child_code_outside_its_parent_is_refused():
    text = _with('      - code: "1.1"', '      - code: "9.1"')
    with pytest.raises(WbsDefinitionError) as refused:
        load_template(text)
    assert refused.value.key == "wbs.code_outside_parent"


def test_a_duplicate_code_is_refused():
    text = _with('  - code: "2"\n    name: Track', '  - code: "1"\n    name: Track')
    with pytest.raises(WbsDefinitionError) as refused:
        load_template(text)
    assert refused.value.key == "wbs.duplicate_code"


def test_a_rule_naming_an_unknown_code_is_refused():
    text = _with('    wbs: "1.1"', '    wbs: "7"')
    with pytest.raises(WbsDefinitionError) as refused:
        load_template(text)
    assert refused.value.key == "wbs.unknown_code"


def test_a_rule_with_a_quantity_is_refused():
    text = _with('      item: "Rail*"', '      item: "Rail*"\n      quantity: "Cut*"')
    with pytest.raises(WbsDefinitionError) as refused:
        load_template(text)
    assert refused.value.key == "wbs.match_quantity"


def test_a_file_of_another_kind_is_refused_by_the_registry():
    text = BASE.replace("schema: coypu/wbs/1", "schema: coypu/rule_pack/1")
    with pytest.raises(DefinitionError, match="rule_pack"):
        load_template(text)


def test_a_template_of_another_major_version_is_refused_as_not_a_template():
    text = BASE.replace("schema: coypu/wbs/1", "schema: coypu/wbs/2")
    with pytest.raises(WbsDefinitionError) as refused:
        load_template(text)
    assert refused.value.key == "wbs.not_a_template"


def test_a_code_with_a_space_is_refused_by_the_schema():
    text = _with('  - code: "2"', '  - code: "2 x"')
    with pytest.raises(DefinitionError):
        load_template(text)


def test_a_code_longer_than_thirty_two_characters_is_refused_by_the_schema():
    long_code = "A" * 33
    text = _with('  - code: "2"', f'  - code: "{long_code}"')
    with pytest.raises(DefinitionError):
        load_template(text)


def test_an_unknown_match_key_is_refused_by_the_schema():
    text = _with("      kind: object", "      colour: red")
    with pytest.raises(DefinitionError, match="colour"):
        load_template(text)


def test_a_structure_kind_outside_the_allowed_values_is_refused_by_the_schema():
    text = _with('      kind: object\n      item: "Rail*"', "      structure_kind: viaduct")
    with pytest.raises(DefinitionError, match="viaduct"):
        load_template(text)


@pytest.mark.parametrize(
    ("codes", "expected"),
    [
        (
            ["10", "2", "3.10", "3.2", "3.1.2", "3.1", "3", "A1"],
            ["2", "3", "3.1", "3.1.2", "3.2", "3.10", "10", "A1"],
        ),
        (["1.10", "1.9", "1.10.1"], ["1.9", "1.10", "1.10.1"]),
    ],
)
def test_the_natural_order_compares_digit_runs_by_value(codes, expected):
    assert sorted(codes, key=natural_key) == expected


@pytest.mark.parametrize(
    ("text", "key", "line"),
    [
        (_with('  - code: "2"\n    name: Track', '  - code: "1"\n    name: Track'), "wbs.duplicate_code", 9),
        (_with('      - code: "1.1"', '      - code: "9.1"'), "wbs.code_outside_parent", 7),
        (_with('    wbs: "1.1"', '    wbs: "7"'), "wbs.unknown_code", 15),
        (
            _with('      item: "Rail*"', '      item: "Rail*"\n      quantity: "Cut*"'),
            "wbs.match_quantity",
            15,
        ),
    ],
    ids=["duplicate", "outside_parent", "unknown_rule_target", "rule_quantity"],
)
def test_each_tree_and_rule_refusal_names_its_key_and_its_line(text, key, line):
    with pytest.raises(WbsDefinitionError) as refused:
        load_template(text)
    assert refused.value.key == key
    assert refused.value.line == line


def test_a_two_mebibyte_file_is_refused_by_the_loaders_one_mebibyte_cap_at_its_first_line():
    text = BASE + "# " + "x" * (2 * 1024 * 1024) + "\n"
    with pytest.raises(DefinitionError, match="the limit is 1048576 bytes") as refused:
        load_template(text)
    assert refused.value.line == 1


def test_a_yaml_anchor_and_so_every_alias_is_refused_at_the_anchor_line():
    text = BASE.replace("name: Test WBS", "name: &t Test WBS")
    with pytest.raises(DefinitionError, match=r"an anchor \(&t\) is not allowed") as refused:
        load_template(text)
    assert refused.value.line == 2
