"""The `drawing_set/1` file (T-220, contract 1; acceptance 1): the example loads, and a mutated file is
refused with its `drawing_set.*` key at its line and column."""

from __future__ import annotations

import pytest

from coypu_drafting.definitions import DrawingDefinitionError
from coypu_drafting.formats import BAND_ROWS
from coypu_drafting.sets import BUILTIN_SETS, SERIES_KINDS, load_drawing_set
from coypu_io_drawings.catalogue import read_catalogue

SOURCE = "set.yaml"


def _example() -> str:
    return read_catalogue(BUILTIN_SETS["default"])


def _refusal(text: str) -> DrawingDefinitionError:
    with pytest.raises(DrawingDefinitionError) as caught:
        load_drawing_set(text, source=SOURCE)
    return caught.value


def _position(text: str, needle: str) -> tuple[int, int]:
    """The 1-based line and column of the first `needle` in `text`."""
    for number, line in enumerate(text.split("\n"), start=1):
        column = line.find(needle)
        if column >= 0:
            return number, column + 1
    raise AssertionError(needle)


def test_the_example_opens_with_a_comment_that_it_is_an_example() -> None:
    assert _example().startswith("# An example drawing set, synthetic")


def test_the_example_loads_with_the_series_scenario_1_needs() -> None:
    loaded = load_drawing_set(_example(), source="drawing_set_default.yaml")
    kinds = [series.kind for series in loaded.series]
    assert kinds == ["cover", "plan", "plan", "profile", "cross_sections", "detail", "schematic"]
    assert {*kinds, "index"} == set(SERIES_KINDS)  # the index sheet is added on request (T-284)
    plan, stage_plan, profile, sections, detail = loaded.series[1:6]
    assert (plan.scale_n, plan.extend_m, plan.per_stage) == (1000, 200.0, False)
    assert (stage_plan.scale_n, stage_plan.extend_m, stage_plan.per_stage) == (1000, 200.0, True)
    assert "{stage}" in stage_plan.title
    assert (profile.scale_n, profile.vertical_n, profile.bands) == (1000, 100, BAND_ROWS)
    assert (sections.scale_n, sections.spacing_m, sections.include) == (100, 100.0, ("structure_ends",))
    assert (detail.scale_n, detail.at, detail.base) == (200, "platforms", "plan")
    assert (loaded.numbering.prefix, loaded.numbering.start, loaded.numbering.digits) == ("D-", 1, 3)
    assert loaded.numbering.code(7) == "D-007"
    assert len(loaded.digest) == 64


def test_an_unknown_kind_is_refused_at_the_kind() -> None:
    text = _example().replace("kind: schematic", "kind: elevation")
    error = _refusal(text)
    assert error.key == "drawing_set.kind"
    assert error.message_args["kind"] == "elevation"
    line, column = _position(text, "elevation")
    assert (error.line, error.column) == (line, column)
    assert str(error).startswith(f"{SOURCE}:{line}:{column}: ")


def test_a_missing_scale_is_refused_at_its_series() -> None:
    text = _example().replace("    vertical_scale: 100\n", "")
    error = _refusal(text)
    assert error.key == "drawing_set.member_missing"
    assert error.message_args == {"kind": "profile", "member": "vertical_scale"}
    line, _column = _position(text, "  - kind: profile")
    assert error.line == line


def test_a_plan_without_its_scale_is_refused() -> None:
    text = _example().replace(
        '    title: "Plan {from} to {to}"\n    scale: 1000\n', '    title: "Plan {from} to {to}"\n'
    )
    error = _refusal(text)
    assert (error.key, error.message_args["member"], error.message_args["kind"]) == (
        "drawing_set.member_missing",
        "scale",
        "plan",
    )
    assert error.line == _position(text, 'title: "Plan {from}')[0] - 2


def test_a_title_with_an_unknown_field_is_refused_at_the_title() -> None:
    text = _example().replace('"Profile {from} to {to}"', '"Profile {from} to {km}"')
    error = _refusal(text)
    assert error.key == "drawing_set.title_field"
    assert error.message_args["field"] == "km"
    line, column = _position(text, '"Profile {from} to {km}"')
    assert (error.line, error.column) == (line, column)


def test_a_title_with_a_format_spec_is_refused() -> None:
    error = _refusal(_example().replace('"Profile {from} to {to}"', '"Profile {from:>10}"'))
    assert error.key == "drawing_set.title_field"


def test_a_member_of_another_kind_is_refused_at_the_member() -> None:
    text = _example().replace("    margin_m: 10\n", "    margin_m: 10\n    spacing_m: 50\n")
    error = _refusal(text)
    assert (error.key, error.message_args["member"]) == ("drawing_set.member_unknown", "spacing_m")
    line, column = _position(text, "spacing_m: 50")
    assert (error.line, error.column) == (line, column + len("spacing_m: "))  # at the member's value


@pytest.mark.parametrize(
    ("old", "new", "member"),
    [
        ("    scale: 100\n", "    scale: 0\n", "scale"),
        ("    spacing_m: 100\n", "    spacing_m: 0\n", "spacing_m"),
        ("    at: platforms\n", "    at: signals\n", "at"),
        ("    include: [structure_ends]\n", "    include: [bridges]\n", "include"),
        (
            "    orientation: along_alignment\n    per_stage",
            "    orientation: sideways\n    per_stage",
            "orientation",
        ),
        ("    bands: [stations, horizontal,", "    bands: [stations, chainage,", "bands"),
        ("    per_stage: true\n", "    per_stage: 1\n", "per_stage"),
        (
            "    extend_m: 200\n    orientation: along_alignment\n  - kind: plan",
            "    extend_m: -5\n    orientation: along_alignment\n  - kind: plan",
            "extend_m",
        ),
    ],
)
def test_a_bad_member_value_is_refused_with_its_member(old: str, new: str, member: str) -> None:
    text = _example()
    assert old in text, old
    error = _refusal(text.replace(old, new, 1))
    assert (error.key, error.message_args["member"]) == ("drawing_set.member_value", member)


def test_the_top_level_is_checked_by_the_schema() -> None:
    error = _refusal(_example().replace('numbering: {prefix: "D-", start: 1, digits: 3}\n', ""))
    assert error.key == "drawing_set.schema"
    error = _refusal(_example().replace("style: neutral\n", "style: neutral\ncolour: red\n"))
    assert error.key == "drawing_set.schema"


def test_a_file_of_another_kind_is_refused() -> None:
    error = _refusal(read_catalogue("sheet_a3_landscape.yaml"))
    assert error.key == "drawing_set.schema"
