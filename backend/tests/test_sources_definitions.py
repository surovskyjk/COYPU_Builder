"""T-266 contract 1 and criterion 2: the optional `sources:` map of the five kinds (ADR 0030).

A key names a value the file defines: a section's parameter; a rule pack's common limit, a band's as
`bands.<v_max_kmh>.<limit>`, or an outline as `gauges.<name>`; an item's, an assembly's or a layout rule's
field by its path (`parameters/height`). An entry is a string (the reference) or a map of `ref`, `typical` and
`note`. A key that names no value is refused with `sources.unknown_key` at its line; a file without `sources`
loads as before with the same SHA-256, and the built-in example files are unchanged.
"""

from __future__ import annotations

import hashlib
from importlib import resources
from pathlib import Path

import pytest

from coypu_design.message_keys import MESSAGES
from coypu_design.placement.assembly import load_assembly
from coypu_design.placement.errors import PlacementError
from coypu_design.placement.item import load_item
from coypu_design.rules import load_pack
from coypu_design.sections.schema import SectionDefinitionError
from coypu_design.sources import MAX_NOTE, MAX_REF, UNKNOWN_KEY, KeyedDefinitionError, Source
from coypu_design.systems.layout import RuleError, load_layout
from coypu_params import DefinitionError
from test_item_drawing_member import HASHES_BEFORE_DRAWING
from test_sections import load as load_section

PACK = Path(__file__).parent / "fixtures" / "synthetic" / "packs" / "basic"
BUILT_IN_DIGEST = "977014c6e0400bd8b217fbafe3066c8b00022ddf4ef436e6791dd0c39d0c7714"
"""The SHA-256 over every built-in example section, rule pack, item, assembly and layout rule (name and
digest per file). They stay
byte-identical: T-320 last changed it, with the ballast beds that follow the curve and the track spacing."""

SECTION = """\
schema: coypu/section/1
name: sourced
mode: heavy_rail
parameters:
  width: 3 m
  slope: "1:1.5"
components:
  - id: deck
    side: both
    plane: level
    points:
      - code: edge
        dx: width
        dy: 0 m
"""
RULES = """\
schema: coypu/rules/1
name: sourced rules
modes: [heavy_rail]
common:
  cant.max: 150 mm
bands:
  - v_max_kmh: 160
    limits:
      radius.min: 800 m
gauges:
  outline:
    - [-1, 0.1]
    - [1, 0.1]
    - [1, 3]
    - [-1, 3]
"""


def _text(folder: str, name: str) -> str:
    return (PACK / folder / name).read_bytes().decode("utf-8")


def _with(text: str, block: str) -> str:
    return text.rstrip("\n") + "\nsources:\n" + block


def _line_of(text: str, needle: str) -> int:
    """The line of `needle` in the `sources:` map, which comes last."""
    lines = text.split("\n")
    start = lines.index("sources:")
    return next(i for i, line in enumerate(lines, 1) if i > start and needle in line)


# --- a string entry and a map entry load ---------------------------------------------------------------


def test_a_section_reads_a_string_entry_and_a_map_entry():
    text = _with(SECTION, '  width: "Rule book A, art. 2"\n  slope: {typical: true, note: "no source"}\n')
    section = load_section(text)
    assert section.sources == {
        "width": Source("Rule book A, art. 2"),
        "slope": Source("", True, "no source"),
    }


def test_a_rule_pack_reads_common_band_and_gauge_keys():
    block = (
        '  cant.max: "Book C, table 1"\n'
        '  bands.160.radius.min: {ref: "Book C, table 3", note: "the band to 160 km/h"}\n'
        '  gauges.outline: {ref: "Annex B", note: "read off the dimensioned drawing"}\n'
    )
    pack = load_pack(_with(RULES, block))
    assert pack.sources["cant.max"] == Source("Book C, table 1")
    assert pack.source_of("bands.160.radius.min") == Source("Book C, table 3", False, "the band to 160 km/h")
    assert pack.source_of("gauges.outline") == Source("Annex B", False, "read off the dimensioned drawing")
    assert pack.limit_key("radius.min", "heavy_rail", 120.0) == "bands.160.radius.min"
    assert pack.limit_key("cant.max", "heavy_rail", 120.0) == "cant.max"
    assert pack.limit_key("cant.max", "tram", 120.0) == ""


def test_an_item_an_assembly_and_a_layout_read_their_entries_by_field_path():
    item = load_item(
        _with(_text("items", "pack_canopy.yaml"), '  parameters/width: "Book I, art. 1"\n'), source="i.yaml"
    )
    assert item.sources == {"parameters/width": Source("Book I, art. 1")}
    assembly_text = _text("assemblies", "pack_mast.yaml")
    assembly = load_assembly(_with(assembly_text, "  name: {typical: true}\n"), source="a.yaml")
    assert assembly.sources == {"name": Source("", True, "")}
    layout_text = _text("layouts", "pack_catenary.yaml")
    first = next(line.split(":")[0].strip() for line in layout_text.split("parameters:\n", 1)[1].split("\n"))
    layout = load_layout(_with(layout_text, f'  parameters/{first}: "Book L"\n'), source="l.yaml")
    assert layout.sources == {f"parameters/{first}": Source("Book L")}


# --- a key that names no value -------------------------------------------------------------------------


def test_a_section_key_that_names_no_parameter_is_refused_at_its_line():
    text = _with(SECTION, '  width: "Book A"\n  depth: "Book B"\n')
    with pytest.raises(SectionDefinitionError) as caught:
        load_section(text)
    assert caught.value.key == UNKNOWN_KEY
    assert caught.value.message_args == {"name": "depth"}
    assert caught.value.line == _line_of(text, "depth:")
    assert MESSAGES[UNKNOWN_KEY].format(name="depth") in str(caught.value)


@pytest.mark.parametrize("key", ["radius.min", "bands.100.radius.min", "gauges.other", "bands.160.cant.max"])
def test_a_rule_pack_key_that_names_no_value_is_refused_at_its_line(key):
    """`radius.min` is a band's only; the pack has no 100 km/h band, no outline `other`, and its band does not
    give `cant.max`."""
    text = _with(RULES, f'  {key}: "Book"\n')
    with pytest.raises(KeyedDefinitionError) as caught:
        load_pack(text)
    assert isinstance(caught.value, DefinitionError)
    assert (caught.value.key, caught.value.message_args) == (UNKNOWN_KEY, {"name": key})
    assert caught.value.line == _line_of(text, f"  {key}:")


@pytest.mark.parametrize(
    "key", ["parameters/no_such", "schema", "sources/x", "geometry/99", "parameters//width"]
)
def test_an_item_key_that_names_no_field_is_refused_at_its_line(key):
    text = _with(_text("items", "pack_canopy.yaml"), f'  {key}: "Book"\n')
    with pytest.raises(PlacementError) as caught:
        load_item(text, source="i.yaml")
    assert caught.value.key == UNKNOWN_KEY
    assert caught.value.args_map["name"] == key
    assert caught.value.args_map["line"] == _line_of(text, f"  {key}:")


def test_an_assembly_and_a_layout_key_that_names_no_field_are_refused():
    assembly = _with(_text("assemblies", "pack_mast.yaml"), '  parameters/no_such: "Book"\n')
    with pytest.raises(PlacementError) as caught:
        load_assembly(assembly, source="a.yaml")
    assert (caught.value.key, caught.value.args_map["name"]) == (UNKNOWN_KEY, "parameters/no_such")
    layout = _with(_text("layouts", "pack_catenary.yaml"), '  parameters/no_such: "Book"\n')
    with pytest.raises(RuleError) as caught_rule:
        load_layout(layout, source="l.yaml")
    assert (caught_rule.value.key, caught_rule.value.args_map["name"]) == (UNKNOWN_KEY, "parameters/no_such")
    assert caught_rule.value.args_map["line"] == _line_of(layout, "parameters/no_such:")


# --- the limits of an entry ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    "entry",
    [
        '""',
        f'"{"x" * (MAX_REF + 1)}"',
        f'{{ref: "Book", note: "{"x" * (MAX_NOTE + 1)}"}}',
        '{note: "a note without a reference or typical"}',
        '{typical: false, note: "not typical and no reference"}',
        '{ref: "Book", page: 3}',
    ],
)
def test_an_entry_out_of_its_limits_is_refused_by_the_schema(entry):
    with pytest.raises(DefinitionError):
        load_section(_with(SECTION, f"  width: {entry}\n"))


def test_a_reference_and_a_note_at_their_limits_load():
    entry = f'{{ref: "{"r" * MAX_REF}", note: "{"n" * MAX_NOTE}"}}'
    section = load_section(_with(SECTION, f"  width: {entry}\n"))
    assert section.sources["width"] == Source("r" * MAX_REF, False, "n" * MAX_NOTE)


# --- a file without sources ----------------------------------------------------------------------------


def test_a_file_without_sources_loads_as_before_with_its_sha256():
    section = load_section(SECTION)
    assert section.sources == {}
    assert section.sha256 == hashlib.sha256(SECTION.encode("utf-8")).hexdigest()
    pack = load_pack(RULES)
    assert pack.sources == {} and pack.hash == hashlib.sha256(RULES.encode("utf-8")).hexdigest()
    text = _text("items", "pack_canopy.yaml")
    item = load_item(text, source="i.yaml")
    assert item.sources == {} and item.sha256 == hashlib.sha256(text.encode("utf-8")).hexdigest()


def test_the_built_in_example_files_are_unchanged_and_cite_no_source():
    digest = hashlib.sha256()
    for package in ("sections", "rules", "placement", "systems"):
        folder = resources.files("coypu_design").joinpath(package, "catalogue")
        for entry in sorted(folder.iterdir(), key=lambda item: item.name):
            if not entry.name.endswith((".yaml", ".yml")):
                continue
            data = entry.read_bytes()
            # a typical value says so (T-320); a reference to a document belongs in a pack
            assert b"\n    ref:" not in data, entry.name
            if package == "placement" and entry.name not in HASHES_BEFORE_DRAWING:
                continue  # a starter item added since (T-281)
            digest.update(
                f"{package}/{entry.name}:".encode() + hashlib.sha256(data).hexdigest().encode() + b"\n"
            )
    assert digest.hexdigest() == BUILT_IN_DIGEST


def test_the_section_schema_file_and_the_rule_schema_take_the_same_sources_map():
    import json

    from coypu_design.rules.schema import RULES_SCHEMA_1
    from coypu_design.sections.schema import SCHEMA_FILE
    from coypu_design.sources import SOURCES_SCHEMA

    section_schema = json.loads(resources.files("coypu_design.sections").joinpath(SCHEMA_FILE).read_bytes())
    assert section_schema["properties"]["sources"] == {"$ref": "#/$defs/sources"}
    found = dict(section_schema["$defs"]["sources"])
    found.pop("$comment")
    assert found == json.loads(json.dumps(SOURCES_SCHEMA))
    assert RULES_SCHEMA_1["$defs"]["sources"] == SOURCES_SCHEMA
