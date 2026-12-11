"""The restricted loader, the round-trip writer, the caps and the schema registry (T-171, ADR 0016 sections 1,
2, 4).

Timing bounds are generous: they catch a quadratic blow-up, not a slow machine. Each one is written into its
assertion message.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

from coypu_params import Schema, dump, load, loader
from coypu_params.errors import DefinitionError

HEADER = "schema: coypu/section/1\n"
EXAMPLE_SCHEMA = (
    Path(__file__).resolve().parents[1] / "packages/params/src/coypu_params/schemas/example_section.json"
)
HOSTILE_INPUT_BOUND_S = 20.0
MIB = 1024 * 1024


def refuse(text: str) -> DefinitionError:
    with pytest.raises(DefinitionError) as caught:
        load(text, source="case.yaml")
    assert caught.value.source == "case.yaml"
    return caught.value


def timed(text: str) -> tuple[float, object]:
    started = time.perf_counter()
    try:
        result: object = load(text, source="timed.yaml")
    except DefinitionError as error:
        result = error
    return time.perf_counter() - started, result


def assert_within_bound(elapsed: float) -> None:
    assert elapsed < HOSTILE_INPUT_BOUND_S, (
        f"the bound is {HOSTILE_INPUT_BOUND_S} s; this took {elapsed:.2f} s"
    )


# ---- Acceptance 1: banned constructs are refused, with the line ----


@pytest.mark.parametrize(
    ("text", "line", "message"),
    [
        (HEADER + "a: &x 1\n", 2, "anchor"),
        (HEADER + "a: 1\nb: *x\n", 3, "an alias (*x) is not allowed"),
        (HEADER + "base: {}\n<<: {}\n", 3, "merge key"),
        (HEADER + "a: !!str 1\n", 2, "tag"),
        (HEADER + "a: ! 1\n", 2, "tag"),
        (HEADER + "a: !!seq [1]\n", 2, "tag"),
        (HEADER + "a: !!map {b: 1}\n", 2, "tag"),
        (HEADER + "a: 1\n---\nb: 2\n", 3, "more than one"),
        (HEADER + "1: x\n", 2, "read as int"),
        (HEADER + "1.5: x\n", 2, "read as float"),
        (HEADER + "true: x\n", 2, "read as bool"),
        (HEADER + "~: x\n", 2, "read as null"),
        (HEADER + "? [a]\n: x\n", 2, "cannot be a key"),
        (HEADER + "a: yes\n", 2, "YAML 1.1 boolean"),
        (HEADER + "a: No\n", 2, "YAML 1.1 boolean"),
        (HEADER + "a: on\n", 2, "YAML 1.1 boolean"),
        (HEADER + "a: OFF\n", 2, "YAML 1.1 boolean"),
        (HEADER + "a: y\n", 2, "YAML 1.1 boolean"),
        (HEADER + "a: 010\n", 2, "octal"),
        (HEADER + "a: 0755\n", 2, "octal"),
        (HEADER + "a: -01\n", 2, "octal"),
        (HEADER + "a: .inf\n", 2, "not a finite number"),
        (HEADER + "a: -.inf\n", 2, "not a finite number"),
        (HEADER + "a: .NaN\n", 2, "not a finite number"),
        (HEADER + "a: 1_000\n", 2, "YAML 1.1 number form"),
        (HEADER + "a: 0b101\n", 2, "YAML 1.1 number form"),
        (HEADER + "a: 1\na: 2\n", 3, "duplicate key"),
        (HEADER + "a: 1234567890123456789\n", 2, "more than 18 digits"),
        (HEADER + "a: 0x1234567890123456789\n", 2, "more than 18 digits"),
        (HEADER + "a: 3.1415926535897932384\n", 2, "17 significant digits"),
        ("%TAG ! tag:example.com,2000:\n---\n" + HEADER, 1, "tag directives"),
        ("%YAML 1.1\n---\n" + HEADER, 1, "only YAML 1.2"),
        ("%YAML 1.3\n---\n" + HEADER, 1, "only YAML 1.2"),
        ("%YAML 1.10\n---\n" + HEADER, 1, "only YAML 1.2"),
        ("%FOO bar\n---\n" + HEADER, 1, "is not allowed"),
    ],
)
def test_banned_construct_is_refused_with_its_line(text, line, message):
    error = refuse(text)
    assert error.line == line, str(error)
    assert message in error.message, str(error)


@pytest.mark.parametrize(
    "text",
    [
        "name: A\nschema: coypu/section/1\n",
        "schema: section/1\n",
        "schema: coypu/section/0\n",
        "schema: coypu/Section/1\n",
        "schema: 1\n",
        "schema: {a: 1}\n",
        "- a\n- b\n",
        "{}\n",
        "# only a comment\n",
        "",
        "   \n\n",
    ],
)
def test_the_header_must_be_a_schema_key_first(text):
    refuse(text)


def test_the_header_error_points_at_the_first_key():
    error = refuse("name: A\nschema: coypu/section/1\n")
    assert (error.line, error.column) == (1, 1)


def test_a_malformed_yaml_document_is_refused_with_a_line():
    error = refuse(HEADER + "a: [1, 2\n")
    assert error.line == 3


def test_a_non_string_value_for_schema_is_refused():
    error = refuse("schema: 1\n")
    assert error.line == 1


def test_a_line_with_a_tab_indentation_is_refused():
    refuse(HEADER + "a:\n\tb: 1\n")


def test_a_mapping_on_the_document_start_line_is_refused_by_the_yaml_parser():
    error = refuse("--- schema: coypu/section/1\n")
    assert (error.line, error.column) == (1, 11)
    assert "mapping values are not allowed" in error.message


def test_a_flow_mapping_on_the_document_start_line_is_refused_at_that_position():
    error = refuse("--- {schema: coypu/section/1}\n")
    assert (error.line, error.column) == (1, 5)
    assert "text after ---" in error.message


@pytest.mark.parametrize("text", ["--- scalar\n", "--- 'quoted'\n"])
def test_a_scalar_on_the_document_start_line_is_refused_as_not_a_mapping(text):
    error = refuse(text)
    assert (error.line, error.column) == (1, 1)
    assert "mapping whose first key is 'schema'" in error.message


def test_a_nul_after_a_carriage_return_is_reported_on_its_line():
    error = refuse("schema: coypu/section/1\rname: a\rb: \x00\r")
    assert (error.line, error.column) == (3, 4)


@pytest.mark.parametrize("separator", ["\x85", "\u2028", "\u2029"], ids=["NEL", "LS", "PS"])
def test_a_unicode_line_separator_counts_as_a_line_break_for_positions(separator):
    error = refuse("schema: coypu/section/1" + separator + "a: \x00\n")
    assert (error.line, error.column) == (2, 4), str(error)


def test_crlf_input_loads_and_is_written_with_lf():
    definition = load(HEADER.replace("\n", "\r\n") + "width: 3\r\n", source="crlf.yaml")
    assert "\r" not in dump(definition)
    assert definition.data["width"] == 3


def test_a_byte_order_mark_is_accepted_and_not_written_back():
    definition = load("\ufeff" + HEADER + "a: 1\n", source="bom.yaml")
    assert dump(definition) == HEADER + "a: 1\n"


def test_yaml_11_boolean_words_are_strings_when_used_as_keys():
    data = load(HEADER + "yes: 1\non: 2\n", source="keys.yaml").data
    assert data["yes"] == 1 and data["on"] == 2


def test_a_key_that_is_a_yaml_11_boolean_word_is_loaded_as_a_string_only():
    data = load(HEADER + "'yes': 1\n", source="keys.yaml").data
    assert data == {"schema": "coypu/section/1", "yes": 1}


def test_an_integer_of_eighteen_digits_loads_and_nineteen_is_refused():
    assert load(HEADER + "a: 999999999999999999\n", source="big.yaml").data["a"] == 999999999999999999
    refuse(HEADER + "a: 1000000000000000000\n")


def test_a_float_of_seventeen_significant_digits_loads():
    assert load(HEADER + "a: 0.12345678901234567\n", source="float.yaml").data["a"] == 0.12345678901234567


def test_a_string_of_a_refused_number_is_cut_to_eighty_characters_in_the_message():
    error = refuse(HEADER + "a: 0" + "7" * 300 + "\n")
    assert "…" in error.message
    assert len(error.message) < 200


def test_a_tag_name_in_a_message_is_cut():
    error = refuse(HEADER + "a: !<" + "t" * 300 + "> 1\n")
    assert "…" in error.message and "t" * 81 not in error.message


def test_a_lone_surrogate_is_refused_as_a_definition_error():
    error = refuse(HEADER + "a: \ud800\n")
    assert error.line == 2


def test_a_hostile_key_is_refused_at_its_own_line():
    error = refuse(HEADER + "a: 1\n" + "b" * 300 + ": " + "&" + "x\n")
    assert error.line == 3


# ---- Valid YAML 1.2 core forms load ----


def test_valid_yaml_12_core_forms_load_with_their_types():
    text = (
        HEADER
        + "nulls: [~, null, Null, NULL]\n"
        + "bools: [true, false, True, FALSE]\n"
        + "ints: [0, -12, +7, 0o17, 0x1F]\n"
        + "floats: [1.5, .5, -2.5e-3, 1e3, 1., +0.25]\n"
        + "strings: [\"yes\", 'on', plain text, 1:12, 2020-01-01]\n"
        + "flow: {a: 1, b: [x, z]}\n"
        + "literal: |\n  line one\n  line two\n"
        + "empty:\n"
    )
    data = load(text, source="core.yaml").data
    assert data["nulls"] == [None, None, None, None]
    assert data["bools"] == [True, False, True, False]
    assert data["ints"] == [0, -12, 7, 15, 31]
    assert all(isinstance(value, int) and not isinstance(value, bool) for value in data["ints"])
    assert data["floats"] == pytest.approx([1.5, 0.5, -0.0025, 1000.0, 1.0, 0.25])
    assert all(isinstance(value, float) for value in data["floats"])
    assert data["strings"] == ["yes", "on", "plain text", "1:12", "2020-01-01"]
    assert data["flow"] == {"a": 1, "b": ["x", "z"]}
    assert data["literal"] == "line one\nline two\n"
    assert data["empty"] is None


def test_the_schema_value_is_parsed_into_kind_and_major():
    from coypu_params.loader import parse_schema_id

    definition = load(HEADER + "a: 1\n", source="id.yaml")
    assert (definition.schema.kind, definition.schema.major) == ("section", 1)
    assert str(definition.schema) == "coypu/section/1"
    assert parse_schema_id("coypu/junction-family/12").major == 12
    with pytest.raises(ValueError):
        parse_schema_id("coypu/section/01")


# ---- Acceptance 2: round trip (ADR 0016 section 4) ----

EXAMPLES = [
    (
        "# Section definition for a two-track formation\n"
        "schema: coypu/section/1\n"
        "name: Main line  # the base case\n"
        "width: 3.5\n"
        "height: 1.2\n"
        "\n"
        "# slopes are ratios\n"
        "slope: 1:12\n"
        'notes: "keep the quotes"\n'
    ),
    (
        "schema: coypu/section/1\n"
        "name: Subassembly\n"
        "layers:\n"
        "  - name: ballast\n"
        "    depth: 0.35\n"
        "  - name: subballast\n"
        "    depth: 0.15\n"
        "# trailing comment\n"
    ),
    ("schema: coypu/section/1\nname: |\n  multi line\n  name\nwidth: 1\n"),
    ("schema: coypu/section/1\nname: 'single quoted'\nwidth:\nheight: 2\n"),
    (
        "schema: coypu/section/1\n"
        "table:\n"
        "  # comment inside a mapping\n"
        "  rows: [1, 2, 3]\n"
        "  flags: {a: true, b: false}\n"
    ),
    ("# top\n%YAML 1.2\n---\n# inside the document\nschema: coypu/section/1\nname: x\n...\n"),
    ("---\nschema: coypu/section/1\nname: x\n"),
    ("schema: coypu/section/1\ntree:\n    inner: 1\n    list:\n    - a\n    - b\n"),
    ("schema: coypu/section/1\nlist:\n  - a\n  - b\n"),
]


@pytest.mark.parametrize("text", EXAMPLES)
def test_load_then_dump_gives_the_identical_text(text):
    assert dump(load(text, source="round.yaml")) == text


@pytest.mark.parametrize("text", EXAMPLES)
def test_no_comment_is_lost_on_a_dump(text):
    assert dump(load(text, source="round.yaml")).count("#") == text.count("#")


@pytest.mark.parametrize("text", EXAMPLES)
def test_a_file_the_writer_wrote_dumps_back_identically(text):
    once = dump(load(text, source="round.yaml"))
    assert dump(load(once, source="again.yaml")) == once


def test_a_header_comment_and_the_directives_and_the_document_end_are_kept_exactly():
    text = "# header\n%YAML 1.2\n---\nschema: coypu/section/1\nname: x\n...\n"
    assert dump(load(text, source="header.yaml")) == text


def test_a_four_space_mapping_indent_and_a_zero_offset_sequence_are_kept():
    text = "schema: coypu/section/1\nouter:\n    inner: 1\n    list:\n    - a\n    - b\n"
    assert dump(load(text, source="indent.yaml")) == text


def test_flow_spacing_is_normalised_once_and_then_stable():
    text = "schema: coypu/section/1\nflow: [1,2,3]\n"
    once = dump(load(text, source="flow.yaml"))
    assert once == "schema: coypu/section/1\nflow: [1, 2, 3]\n"
    assert dump(load(once, source="flow.yaml")) == once


def test_a_plus_sign_on_a_number_is_written_without_it():
    assert dump(load("schema: coypu/section/1\nn: +5\n", source="plus.yaml")).endswith("n: 5\n")


def test_a_multi_line_plain_scalar_is_joined_onto_one_line():
    text = "schema: coypu/section/1\nnote: this is\n  continued here\n"
    assert dump(load(text, source="joined.yaml")).endswith("note: this is continued here\n")


def test_changing_one_value_changes_only_that_token():
    definition = load(EXAMPLES[0], source="round.yaml")
    definition.set("/width", 4.25)
    assert dump(definition) == EXAMPLES[0].replace("width: 3.5", "width: 4.25")


def test_changing_a_value_in_a_sequence_keeps_the_rest():
    definition = load(EXAMPLES[1], source="round.yaml")
    definition.set(("layers", 1, "depth"), 0.2)
    assert dump(definition) == EXAMPLES[1].replace("depth: 0.15", "depth: 0.2")


def test_a_string_that_would_be_refused_as_plain_is_written_in_quotes():
    definition = load(EXAMPLES[3], source="round.yaml")
    definition.set("/name", "yes")
    text = dump(definition)
    assert 'name: "yes"' in text
    assert load(text, source="reloaded.yaml").data["name"] == "yes"


def test_a_string_that_reads_as_a_number_is_written_quoted_by_the_writer():
    definition = load(EXAMPLES[3], source="round.yaml")
    definition.set("/name", "10")
    assert load(dump(definition), source="reloaded.yaml").data["name"] == "10"


@pytest.mark.parametrize("value", [" x", "x ", "a: b", "x # y", "tab\there", "- a", "[1]", "~", "2020-01-01"])
def test_strings_that_need_care_read_back_unchanged(value):
    definition = load(EXAMPLES[3], source="round.yaml")
    definition.set("/name", value)
    assert load(dump(definition), source="reloaded.yaml").data["name"] == value


def test_set_adds_a_key_to_a_mapping():
    definition = load(EXAMPLES[0], source="round.yaml")
    definition.set("/span", 2.0)
    assert definition.data["span"] == 2.0


@pytest.mark.parametrize(
    ("path", "value", "message"),
    [
        ("/missing/child", 1, "no key"),
        ("", 1, "root"),
        ("/width", [1, 2], "only scalars"),
        ("/width", float("nan"), "finite"),
        ("/width", 10**20, "more than 18 digits"),
        ("/width", "bad\ud800", "not valid Unicode"),
        ("/schema", "coypu/section/2", "set by the file"),
        ("/<<", 1, "would not load back"),
        ("/width", "\x85", "would not read back"),
        ("not a pointer", 1, "JSON pointer"),
    ],
)
def test_set_refuses_with_a_definition_error_and_leaves_the_document_unchanged(path, value, message):
    definition = load(EXAMPLES[0], source="round.yaml")
    before = dump(definition)
    with pytest.raises(DefinitionError) as caught:
        definition.set(path, value)
    assert message in caught.value.message, str(caught.value)
    assert dump(definition) == before


def test_set_refuses_a_list_index_that_does_not_exist():
    definition = load(EXAMPLES[1], source="round.yaml")
    with pytest.raises(DefinitionError, match="no list item"):
        definition.set(("layers", 5, "depth"), 1.0)


def test_a_json_pointer_escape_names_a_key_with_a_literal_tilde_one():
    definition = load("schema: coypu/section/1\nx~1y: 1\n", source="escape.yaml")
    definition.set("/x~01y", 2)
    assert definition.data["x~1y"] == 2


# ---- Acceptance 4: caps and hostile inputs (ADR 0016 section 1) ----


def _nested(levels: int) -> str:
    return HEADER + "a: " + "[" * levels + "]" * levels + "\n"


def test_nesting_at_the_cap_is_accepted_and_one_more_is_refused():
    # the root mapping is one level; 31 inner lists make 32 in all
    assert load(_nested(loader.MAX_DEPTH - 1), source="depth.yaml").data["a"] is not None
    error = refuse(_nested(loader.MAX_DEPTH))
    assert error.line == 2
    assert "deeper than 32" in error.message


def test_a_deep_nesting_is_refused_within_the_time_bound():
    elapsed, outcome = timed(_nested(10_000))
    assert isinstance(outcome, DefinitionError)
    assert_within_bound(elapsed)


def test_an_alias_bomb_is_refused_at_its_first_anchor_within_the_time_bound():
    rows = ", ".join("x" for _ in range(50))
    text = HEADER + f"base: &base [{rows}]\n" + "".join(f"copy{i}: *base\n" for i in range(200))
    elapsed, outcome = timed(text)
    assert isinstance(outcome, DefinitionError) and outcome.line == 2
    assert_within_bound(elapsed)


def test_a_file_of_exactly_one_mebibyte_loads_within_the_time_bound():
    name = "x" * (MIB - len(HEADER) - len("name: \n"))
    elapsed, outcome = timed(HEADER + "name: " + name + "\n")
    assert not isinstance(outcome, DefinitionError), str(outcome)
    assert_within_bound(elapsed)


def test_one_byte_over_a_mebibyte_is_refused_at_once():
    elapsed, outcome = timed(HEADER + "name: " + "x" * MIB + "\n")
    assert isinstance(outcome, DefinitionError)
    assert "the limit is 1048576 bytes" in outcome.message
    assert_within_bound(elapsed)


def test_the_byte_cap_counts_bytes_not_characters():
    # 524 288 two-byte characters: under a character cap, over the byte cap by one byte
    body = "ě" * ((MIB - len(HEADER) - len("name: \n")) // 2 + 1)
    error = refuse(HEADER + "name: " + body + "\n")
    assert "bytes" in error.message


def test_a_huge_tag_name_is_refused_by_the_byte_cap_without_echoing_it():
    elapsed, outcome = timed(HEADER + "a: !<" + "t" * (2 * MIB) + "> 1\n")
    assert isinstance(outcome, DefinitionError)
    assert "ttttt" not in outcome.message
    assert_within_bound(elapsed)


def test_exactly_the_line_cap_of_comment_lines_loads_within_the_time_bound():
    elapsed, outcome = timed(HEADER + "#\n" * 24_999)
    assert not isinstance(outcome, DefinitionError), str(outcome)
    assert_within_bound(elapsed)


def test_twenty_five_thousand_and_one_comment_lines_are_refused_at_once():
    elapsed, outcome = timed(HEADER + "#\n" * 25_001)
    assert isinstance(outcome, DefinitionError)
    assert "more than 25000 lines" in outcome.message
    assert_within_bound(elapsed)


def test_exactly_twenty_five_thousand_and_one_lines_is_refused_by_the_line_cap():
    error = refuse(HEADER + "#\n" * 25_000)
    assert "more than 25000 lines" in error.message, str(error)


def test_the_error_reported_is_the_most_relevant_one_not_the_first_one_found():
    registry = Schema()
    registry.register(
        "pair",
        1,
        {
            "type": "object",
            "required": ["schema"],
            "properties": {
                "schema": {"const": "coypu/pair/1"},
                "b": {"type": "object", "properties": {"c": {"type": "number"}}},
                "a": {"type": "number"},
            },
        },
    )
    text = "schema: coypu/pair/1\nb:\n  c: wide\na: wide\n"
    with pytest.raises(DefinitionError) as caught:
        registry.validate(load(text, source="pair.yaml"))
    assert "/a:" in caught.value.message, str(caught.value)
    assert "/b/c" not in caught.value.message, str(caught.value)


def test_a_long_comment_run_inside_a_mapping_loads_within_the_time_bound():
    elapsed, outcome = timed(HEADER + "#\n" * 24_998 + "a: 1\n")
    assert not isinstance(outcome, DefinitionError), str(outcome)
    assert_within_bound(elapsed)


def test_a_long_comment_run_inside_a_sequence_loads_within_the_time_bound():
    text = HEADER + "list:\n" + "".join("  #\n  - 1\n" for _ in range(12_000))
    elapsed, outcome = timed(text)
    assert not isinstance(outcome, DefinitionError), str(outcome)
    assert_within_bound(elapsed)


def test_a_run_of_blank_lines_within_the_cap_loads_and_one_more_is_refused():
    elapsed, outcome = timed(HEADER + "\n" * 24_990 + "a: 1\n")
    assert not isinstance(outcome, DefinitionError), str(outcome)
    assert_within_bound(elapsed)
    error = refuse(HEADER + "\n" * 25_001)
    assert "more than 25000 lines" in error.message


def test_a_valid_file_at_the_node_cap_loads_within_the_time_bound():
    # 24 999 nodes: the root mapping, the header pair, the key "a", the list and 24 994 items, on one line
    items = ", ".join(["1"] * 24_994)
    elapsed, outcome = timed(HEADER + f"a: [{items}]\n")
    assert not isinstance(outcome, DefinitionError), str(outcome)
    assert_within_bound(elapsed)


def test_a_valid_file_at_both_caps_of_nodes_and_lines_loads_within_the_time_bound():
    # 24 999 nodes and 24 999 lines: one item per line, then three blank lines
    text = HEADER + "a:\n" + "  - 1\n" * 24_994 + "\n\n\n"
    elapsed, outcome = timed(text)
    assert not isinstance(outcome, DefinitionError), str(outcome)
    assert_within_bound(elapsed)


def test_a_flow_sequence_over_the_node_cap_is_refused_within_the_time_bound():
    elapsed, outcome = timed(HEADER + f"a: [{', '.join(['1'] * 25_000)}]\n")
    assert isinstance(outcome, DefinitionError)
    assert "more than 25000 nodes" in outcome.message
    assert_within_bound(elapsed)


def test_the_node_cap_is_exact(monkeypatch):
    monkeypatch.setattr(loader, "MAX_NODES", 60)
    # the root mapping, the two scalars of the header, the key "a" and the list: five before the items
    under = HEADER + "a: [" + ", ".join("1" for _ in range(55)) + "]\n"
    assert len(load(under, source="under.yaml").data["a"]) == 55
    error = refuse(HEADER + "a: [" + ", ".join("1" for _ in range(56)) + "]\n")
    assert "more than 60 nodes" in error.message


# ---- Schema registry, validation and migration (ADR 0016 section 2) ----


@pytest.fixture
def section_schema() -> Schema:
    registry = Schema()
    registry.register("section", 1, json.loads(EXAMPLE_SCHEMA.read_text(encoding="utf-8")))
    return registry


VALID_SECTION = HEADER + "name: Main\nwidth: 3.5\nheight: 1.2\n"


def test_a_valid_definition_returns_its_data(section_schema):
    data = section_schema.validate(load(VALID_SECTION, source="ok.yaml"))
    assert data == {"schema": "coypu/section/1", "name": "Main", "width": 3.5, "height": 1.2}


def test_a_type_error_names_the_json_pointer_and_its_line(section_schema):
    text = HEADER + "name: Main\nwidth: wide\nheight: 1.2\n"
    with pytest.raises(DefinitionError) as caught:
        section_schema.validate(load(text, source="bad.yaml"))
    assert caught.value.line == 3
    assert "/width" in caught.value.message


def test_an_out_of_range_value_is_refused_with_its_line(section_schema):
    text = HEADER + "name: Main\nwidth: -1\nheight: 1.2\n"
    with pytest.raises(DefinitionError) as caught:
        section_schema.validate(load(text, source="bad.yaml"))
    assert caught.value.line == 3
    assert "/width" in caught.value.message


def test_a_missing_required_key_is_refused(section_schema):
    with pytest.raises(DefinitionError) as caught:
        section_schema.validate(load(HEADER + "name: Main\nwidth: 1\n", source="bad.yaml"))
    assert "height" in caught.value.message


def test_an_unknown_key_is_refused_at_the_line_of_that_key(section_schema):
    with pytest.raises(DefinitionError) as caught:
        section_schema.validate(load(VALID_SECTION + "colour: red\n", source="bad.yaml"))
    assert caught.value.line == 5
    assert "unknown key 'colour'" in caught.value.message


def test_an_unknown_key_inside_a_nested_mapping_is_reported_at_its_own_line():
    registry = Schema()
    registry.register(
        "rule",
        1,
        {
            "type": "object",
            "required": ["schema", "outer"],
            "properties": {
                "schema": {"const": "coypu/rule/1"},
                "outer": {
                    "type": "object",
                    "properties": {"inner": {"type": "number"}},
                    "additionalProperties": False,
                },
            },
        },
    )
    text = "schema: coypu/rule/1\nouter:\n  inner: 1\n  stray: 2\n"
    with pytest.raises(DefinitionError) as caught:
        registry.validate(load(text, source="nested.yaml"))
    assert (caught.value.line, caught.value.column) == (4, 3)


def test_a_newer_major_version_is_refused_with_a_message(section_schema):
    with pytest.raises(DefinitionError) as caught:
        section_schema.validate(load("schema: coypu/section/2\nname: A\n", source="new.yaml"))
    assert "newer" in caught.value.message
    assert caught.value.line == 1


def test_an_unknown_kind_is_refused(section_schema):
    with pytest.raises(DefinitionError) as caught:
        section_schema.validate(load("schema: coypu/rule-pack/1\nname: A\n", source="kind.yaml"))
    assert "rule-pack" in caught.value.message


def _rename_to_span(data):
    renamed = dict(data)
    renamed["span"] = renamed.pop("width")
    return renamed


SPAN_SCHEMA_V2 = {
    "type": "object",
    "required": ["schema", "name", "span", "height"],
    "additionalProperties": False,
    "properties": {
        "schema": {"const": "coypu/section/2"},
        "name": {"type": "string"},
        "span": {"type": "number", "exclusiveMinimum": 0},
        "height": {"type": "number", "exclusiveMinimum": 0},
    },
}


def test_an_older_major_is_migrated_in_memory_and_the_file_is_untouched(section_schema):
    section_schema.register("section", 2, SPAN_SCHEMA_V2, migrate_from=_rename_to_span)
    definition = load(VALID_SECTION, source="old.yaml")
    data = section_schema.validate(definition)
    assert data["schema"] == "coypu/section/2"
    assert data["span"] == 3.5 and "width" not in data
    assert dump(definition) == VALID_SECTION


def test_an_older_file_is_checked_against_its_own_schema_before_migration(section_schema):
    section_schema.register("section", 2, SPAN_SCHEMA_V2, migrate_from=_rename_to_span)
    with pytest.raises(DefinitionError) as caught:
        section_schema.validate(load(HEADER + "name: Main\nwidth: wide\nheight: 1.2\n", source="old.yaml"))
    assert "/width" in caught.value.message and "/w:" not in caught.value.message
    assert caught.value.line == 3


def test_a_migration_that_raises_is_reported_as_a_definition_error(section_schema):
    section_schema.register(
        "section", 2, SPAN_SCHEMA_V2, migrate_from=lambda data: {**data, "span": data["no-such-key"]}
    )
    with pytest.raises(DefinitionError) as caught:
        section_schema.validate(load(VALID_SECTION, source="old.yaml"))
    assert "cannot be migrated" in caught.value.message and "KeyError" in caught.value.message


def test_a_migration_that_does_not_return_a_mapping_is_refused(section_schema):
    section_schema.register("section", 2, SPAN_SCHEMA_V2, migrate_from=lambda data: None)
    with pytest.raises(DefinitionError, match="did not return a mapping"):
        section_schema.validate(load(VALID_SECTION, source="old.yaml"))


def test_an_older_file_breaking_its_own_rule_is_refused_before_migration():
    registry = Schema()
    registry.register(
        "layers",
        1,
        {
            "type": "object",
            "required": ["schema", "layers"],
            "properties": {
                "schema": {"const": "coypu/layers/1"},
                "layers": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "required": ["depth"],
                        "properties": {"depth": {"type": "number", "minimum": 0}},
                    },
                },
            },
        },
    )
    registry.register(
        "layers",
        2,
        {"type": "object", "properties": {"schema": {"const": "coypu/layers/2"}}},
        migrate_from=lambda data: {**data},
    )
    text = "schema: coypu/layers/1\nlayers:\n  - depth: 1\n  - depth: -1\n"
    with pytest.raises(DefinitionError) as caught:
        registry.validate(load(text, source="v1.yaml"))
    assert "/layers/1/depth" in caught.value.message
    assert caught.value.line == 4


def test_an_older_major_without_a_migration_is_refused(section_schema):
    section_schema.register(
        "section",
        2,
        {"type": "object", "properties": {"schema": {"const": "coypu/section/2"}}},
    )
    with pytest.raises(DefinitionError) as caught:
        section_schema.validate(load(VALID_SECTION, source="old.yaml"))
    assert "cannot be migrated" in caught.value.message


def test_a_gap_in_the_registered_majors_is_refused(section_schema):
    section_schema.register(
        "section",
        3,
        {"type": "object", "properties": {"schema": {"const": "coypu/section/3"}}},
        migrate_from=lambda data: data,
    )
    with pytest.raises(DefinitionError):
        section_schema.validate(load(VALID_SECTION, source="gap.yaml"))


@pytest.mark.parametrize(
    ("kind", "major", "schema", "migrate", "reason"),
    [
        ("Section", 1, {}, None, "not a kind"),
        ("section", 0, {}, None, "from 1"),
        ("section", True, {}, None, "from 1"),
        ("section", 1, {"type": "nope"}, None, "not valid"),
        ("section", 1, {}, lambda data: data, "first major"),
    ],
)
def test_bad_registrations_are_refused(kind, major, schema, migrate, reason):
    with pytest.raises(ValueError, match=reason):
        Schema().register(kind, major, schema, migrate_from=migrate)


def test_registering_a_major_twice_is_refused(section_schema):
    with pytest.raises(ValueError, match="already registered"):
        section_schema.register("section", 1, {})
