"""T-186 criterion 8: junction families (ADR 0020 §1).

Every catalogue family loads, carries its hash and the synthetic-example comment, and hostile or inconsistent
families are refused with a stable key. Derived quantities are checked against independent identities: the
tangent length t = R·tan(α/2) against R·n·(sqrt(1 + 1/n²) − 1), which is the same quantity written without a
tangent.
"""

from __future__ import annotations

import hashlib
import json
import math
from importlib import resources

import pytest

from coypu_design.junctions import FamilyError, JunctionPlacement, load_family, solve
from coypu_design.junctions.schema import JUNCTION_SCHEMA_1, SCHEMA_RESOURCE
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.geometry.horizontal import HorizontalAlignment
from coypu_kernel.geometry.line import Line

PACKAGE = "coypu_design.junctions"
SYNTHETIC_COMMENT = (
    "# Synthetic example: round textbook values for tests and demonstrations, not taken from any standard,\n"
    "# rule book or operator. Real junction types belong in the user's own catalogue files.\n"
)
EXPECTED = {
    "heavy_rail_turnout_r300_1in9",
    "heavy_rail_turnout_r500_1in12",
    "heavy_rail_turnout_r190_1in7_5",
    "heavy_rail_symmetrical_r500_1in9",
    "heavy_rail_crossover_r300_1in9",
    "heavy_rail_scissors_r300_1in9",
    "heavy_rail_diamond_1in9",
    "heavy_rail_single_slip_1in9_r190",
    "heavy_rail_double_slip_1in9_r190",
    "tram_turnout_r50_1in5",
    "tram_turnout_r25_1in4_metre",
    "tram_street_crossing",
    "tram_branch_crossing",
    "tram_crossover_r50",
}

TURNOUT = """schema: coypu/junction/1
name: test_turnout
kind: turnout
mode: heavy_rail
gauge_m: 1.435
radius_m: 300
crossing_ratio: 9
a_m: 17
b_m: 20
switch_length_m: 10
bearer:
  spacing_m: 0.6
  width_m: 0.26
  overhang_m: 0.5
  length_step_m: 0.1
  max_length_m: 6.0
rail:
  head_width_m: 0.07
  name: vignole_rail
  nose_offset_m: 0.1
"""


def _catalogue() -> dict[str, str]:
    folder = resources.files(PACKAGE) / "catalogue"
    return {
        f.name.removesuffix(".yaml"): f.read_bytes().decode("utf-8")
        for f in folder.iterdir()
        if f.name.endswith(".yaml")
    }


def _refusal(text: str) -> FamilyError:
    with pytest.raises(FamilyError) as caught:
        load_family(text)
    return caught.value


def test_the_catalogue_holds_exactly_the_listed_families():
    assert set(_catalogue()) == EXPECTED


@pytest.mark.parametrize("name", sorted(EXPECTED))
def test_every_catalogue_family_loads_with_its_hash_and_the_synthetic_comment(name):
    text = _catalogue()[name]
    family = load_family(text)
    assert family.name == name
    assert family.source_hash == hashlib.sha256(text.encode("utf-8")).hexdigest()
    assert text.startswith(SYNTHETIC_COMMENT)
    assert "\r" not in text
    if family.rail is not None:
        assert family.rail.name in {"vignole_rail", "grooved_rail"}
    if name.startswith("tram_") and family.rail is not None:
        assert family.rail.name == "grooved_rail"


def test_the_schema_document_equals_the_registered_schema():
    document = (resources.files(PACKAGE) / SCHEMA_RESOURCE).read_bytes().decode("utf-8")
    assert json.loads(document) == json.loads(json.dumps(JUNCTION_SCHEMA_1))


def test_a_equal_to_t_reads_as_the_tangent_length_by_an_independent_identity():
    family = load_family(_catalogue()["heavy_rail_turnout_r300_1in9"])
    n, radius = 9.0, 300.0
    expected = radius * n * (math.sqrt(1.0 + 1.0 / n**2) - 1.0)
    assert family.a_m == pytest.approx(expected, rel=0.0, abs=1e-12)
    assert family.b_m == pytest.approx(expected, rel=0.0, abs=1e-12)
    assert family.alpha == pytest.approx(math.asin(1.0 / math.sqrt(1.0 + n * n)), rel=0.0, abs=1e-15)


def test_the_minimum_crossover_spacing_is_two_b_sin_alpha():
    family = load_family(_catalogue()["heavy_rail_turnout_r500_1in12"])
    assert family.min_crossover_spacing_m == pytest.approx(2.0 * 30.0 / math.sqrt(1.0 + 144.0), abs=1e-12)


def test_the_symmetrical_family_tangent_uses_half_the_angle():
    family = load_family(_catalogue()["heavy_rail_symmetrical_r500_1in9"])
    half = math.atan(1.0 / 9.0) / 2.0
    # tan(x/2) = sin x / (1 + cos x), with x = α/2
    assert family.t == pytest.approx(500.0 * math.sin(half) / (1.0 + math.cos(half)), rel=0.0, abs=1e-12)


@pytest.mark.parametrize(
    ("change", "key"),
    [
        (("crossing_ratio: 9", "crossing_ratio: 1"), "family.ratio_not_above_one"),
        (("crossing_ratio: 9", "crossing_ratio: 0.5"), "family.ratio_not_above_one"),
        (("radius_m: 300", "radius_m: 0"), "family.radius_not_positive"),
        (("radius_m: 300", "radius_m: -300"), "family.radius_not_positive"),
        (("a_m: 17", "a_m: 16"), "family.a_below_tangent"),
        (("b_m: 20", "b_m: 16"), "family.b_below_tangent"),
        (("kind: turnout", "kind: roundabout"), "family.unknown_kind"),
        (("spacing_m: 0.6", "spacing_m: 0"), "family.bearer_spacing_not_positive"),
        (("spacing_m: 0.6", "spacing_m: -0.6"), "family.bearer_spacing_not_positive"),
        (("switch_length_m: 10\n", ""), "family.field_missing"),
    ],
)
def test_each_contract_refusal_has_its_key(change, key):
    text = TURNOUT.replace(*change)
    assert text != TURNOUT
    assert _refusal(text).key == key


def test_a_below_t_names_both_values():
    error = _refusal(TURNOUT.replace("a_m: 17", "a_m: 16"))
    t = 300.0 * 9.0 * (math.sqrt(1.0 + 1.0 / 81.0) - 1.0)
    assert error.message_args[0] == 16.0
    assert error.message_args[1] == pytest.approx(t, abs=1e-12)


def test_a_crossover_without_its_turnout_is_refused():
    text = "schema: coypu/junction/1\nname: x\nkind: crossover\nmode: heavy_rail\ngauge_m: 1.435\n"
    assert _refusal(text).key == "family.turnout_missing"


def test_legs_that_never_cross_are_refused():
    text = TURNOUT.replace("b_m: 20", "b_m: t").replace("radius_m: 300", "radius_m: 60")
    error = _refusal(text)
    assert error.key == "family.legs_do_not_cross"


def test_a_file_of_two_mebibytes_is_refused_by_the_cap():
    text = TURNOUT + "# " + "x" * (2 * 1024 * 1024) + "\n"
    error = _refusal(text)
    assert error.key == "family.definition"
    assert "limit" in error.message_args[2]


def test_an_alias_bomb_is_refused_at_its_anchor():
    lines = ['a0: &a0 ["x", "x"]']
    lines += [f"a{i}: &a{i} [*a{i - 1}, *a{i - 1}]" for i in range(1, 30)]
    text = TURNOUT + "\n".join(lines) + "\n"
    error = _refusal(text)
    assert error.key == "family.definition"
    assert "anchor" in error.message_args[2]


def test_a_newer_major_version_is_refused():
    error = _refusal(TURNOUT.replace("coypu/junction/1", "coypu/junction/2"))
    assert error.key == "family.definition"
    assert "newer" in error.message_args[2]


def test_another_kind_of_definition_is_refused():
    error = _refusal(TURNOUT.replace("coypu/junction/1", "coypu/section/1"))
    assert error.key == "family.definition"


def test_a_file_over_the_node_cap_is_refused():
    items = ", ".join("1" for _ in range(25_001))
    error = _refusal(TURNOUT + f"description: x\nextra: [{items}]\n")
    assert error.key == "family.definition"
    assert "nodes" in error.message_args[2]


def test_an_unknown_key_is_refused_by_the_schema():
    error = _refusal(TURNOUT + "colour: red\n")
    assert error.key == "family.definition"
    assert "colour" in error.message_args[2]


def test_a_metre_gauge_tram_turnout_gives_rails_one_metre_apart():
    family = load_family(_catalogue()["tram_turnout_r25_1in4_metre"])
    main = Alignment.flat(HorizontalAlignment((Line(10.0, 20.0, 0.4, 200.0),), station_start=0.0))
    solution = solve(family, JunctionPlacement("turnout", "main", 50.0, "left", 1), {"main": main})
    main_rails = [
        r for r in solution.components.rails if r.track == "main" and r.role in ("stock", "switch_blade")
    ]
    stock = next(r for r in main_rails if r.role == "stock")
    blade = next(r for r in main_rails if r.role == "switch_blade")
    assert abs(float(stock.points[0, 1]) - float(blade.points[0, 1])) == pytest.approx(1.0, abs=1e-12)
    leg_stock = next(r for r in solution.components.rails if r.track == "diverging" and r.role == "stock")
    leg_blade = next(
        r for r in solution.components.rails if r.track == "diverging" and r.role == "switch_blade"
    )
    # at the leg's start both leg rails lie on the main track's normal
    assert abs(float(leg_stock.points[0, 1]) - float(leg_blade.points[0, 1])) == pytest.approx(1.0, abs=1e-9)
