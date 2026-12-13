"""T-189 criterion 1: rule packs (`coypu/rules/1`, ADR 0021 §1). The example packs load and say what they are;
hostile input is refused at its line and column; `limit()` picks the speed band, both sides of each boundary.
"""

from __future__ import annotations

import hashlib
import json
from importlib import resources

import pytest

from coypu_design.rules import LIMITS, RULES_SCHEMA_1, load_pack
from coypu_design.rules.pack import pack_hash
from coypu_params import DefinitionError

CATALOGUE = resources.files("coypu_design.rules") / "catalogue"
EXAMPLES = (
    "example_heavy_rail.yaml",
    "example_tram.yaml",
    "example_trolleybus.yaml",
    "example_road_service.yaml",
)
MODES = {
    "example_heavy_rail.yaml": ("heavy_rail",),
    "example_tram.yaml": ("light_rail_tram",),
    "example_trolleybus.yaml": ("trolleybus",),
    "example_road_service.yaml": ("road_service",),
}

PACK = """\
schema: coypu/rules/1
name: bands
modes: [heavy_rail, light_rail_tram]
common:
  cant.max: 150 mm
  vertical_radius.min: 2000 m
  gradient.max: 2 %
  cut_slope.max: 1:2
  x_note_speed: 30 km/h
bands:
  - v_max_kmh: 80
    limits:
      radius.min: 250 m
      element_length.min_straight: limits["radius.min"] / 10
  - v_max_kmh: 120
    limits:
      radius.min: 500 m
      vertical_radius.min: 5000 m
  - v_max_kmh: 160
    limits:
      radius.min: 1000 m
      element_length.min_curve: 1 s * V
"""


def _text(name: str) -> str:
    return (CATALOGUE / name).read_bytes().decode("utf-8")


def _refusal(text: str) -> DefinitionError:
    with pytest.raises(DefinitionError) as caught:
        load_pack(text, source="pack.yaml")
    return caught.value


def _line_of(text: str, fragment: str) -> int:
    return next(number for number, line in enumerate(text.splitlines(), start=1) if fragment in line)


# --- the example packs -------------------------------------------------------------------------------------


@pytest.mark.parametrize("name", EXAMPLES)
def test_every_example_pack_loads_its_hash_is_its_text_and_it_says_it_is_an_example(name):
    raw = (CATALOGUE / name).read_bytes()
    assert b"\r" not in raw
    text = raw.decode("utf-8")
    pack = load_pack(text, source=name)
    assert pack.hash == hashlib.sha256(raw).hexdigest() == pack_hash(text)
    assert pack.modes == MODES[name]
    head = " ".join(line.lstrip("# ") for line in text.splitlines()[:3])
    assert text.startswith("# An example rule pack")
    assert "not taken from any standard" in head
    assert "your own project governs" in head
    speeds = [band.v_max_kmh for band in pack.bands]
    assert speeds and speeds == sorted(set(speeds))
    for band in pack.bands:
        assert {"radius.min", "cant_deficiency.max", "gradient.max"} <= {*band.limits, *pack.common}


def test_the_schema_file_is_the_schema_the_loader_checks_against():
    on_disk = json.loads((resources.files("coypu_design.rules") / "rules_1.schema.json").read_bytes())
    assert on_disk == json.loads(json.dumps(RULES_SCHEMA_1))


# --- values, units and expressions -------------------------------------------------------------------------


def test_values_are_read_in_their_units_and_expressions_resolve():
    pack = load_pack(PACK)
    assert pack.common["cant.max"] == 150.0
    assert pack.common["gradient.max"] == pytest.approx(20.0, rel=1e-15)  # 2 % is 20 ‰
    assert pack.common["cut_slope.max"] == 0.5
    assert pack.bands[0].limits["element_length.min_straight"] == pytest.approx(25.0, rel=1e-15)
    assert pack.bands[2].limits["element_length.min_curve"] == pytest.approx(160.0 / 3.6, rel=1e-15)
    assert pack.common_extensions["x_note_speed"].value == pytest.approx(30.0 / 3.6, rel=1e-15)
    assert "x_note_speed" not in pack.common


# --- criterion 1: limit() picks the band -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("speed", "radius"),
    [
        (0.0, 250.0),
        (80.0, 250.0),
        (80.000001, 500.0),
        (120.0, 500.0),
        (120.000001, 1000.0),
        (160.0, 1000.0),
        (160.000001, None),
    ],
)
def test_limit_picks_the_band_on_both_sides_of_each_boundary(speed, radius):
    """Mutant: the band chosen by the lower speed (the band below) fails the right side of each boundary."""
    assert load_pack(PACK).limit("radius.min", "heavy_rail", speed) == radius


def test_a_band_overrides_a_common_limit_and_common_fills_the_rest():
    pack = load_pack(PACK)
    assert pack.limit("vertical_radius.min", "heavy_rail", 60.0) == 2000.0
    assert pack.limit("vertical_radius.min", "heavy_rail", 100.0) == 5000.0
    assert pack.limit("vertical_radius.min", "heavy_rail", 200.0) == 2000.0  # above every band: common only
    assert pack.limit("vertical_radius.min", "heavy_rail", None) == 2000.0
    assert pack.limit("radius.min", "heavy_rail", None) is None
    assert pack.limit("cant.max", "trolleybus", 60.0) is None  # a mode the pack does not cover
    assert pack.limit("track_spacing.min", "heavy_rail", 60.0) is None  # not defined: never a default


def test_every_named_limit_has_a_unit():
    assert {"radius.min", "cant_ramp.max_gradient", "track_spacing.max_search_m"} <= set(LIMITS)
    assert all(not name.startswith("gauge.") for name in LIMITS)


# --- hostile input -----------------------------------------------------------------------------------------


def test_an_unknown_limit_name_is_refused_at_its_key_and_an_extension_is_kept():
    text = PACK.replace("  cant.max: 150 mm", "  cant.maximum: 150 mm")
    error = _refusal(text)
    assert (error.line, error.column) == (_line_of(text, "cant.maximum"), 3)
    assert "'cant.maximum' is not a limit" in error.message and "x_" in error.message
    assert "x_note_speed" in load_pack(PACK).common_extensions


@pytest.mark.parametrize(
    ("old", "new", "wanted"),
    [
        ("radius.min: 250 m", "radius.min: 250 km/h", "a length"),
        ("cant.max: 150 mm", "cant.max: 150 ‰", "a length"),
        ("gradient.max: 2 %", "gradient.max: 2 m", "a ratio"),
        ("gradient.max: 2 %", 'gradient.max: "20"', "write the unit"),
        ("gradient.max: 2 %", "gradient.max: 20", "is not of type 'string'"),
        ("cant.max: 150 mm", "cant.max: -150 mm", "must not be negative"),
    ],
)
def test_a_value_of_the_wrong_unit_is_refused_at_its_line(old, new, wanted):
    text = PACK.replace(old, new)
    error = _refusal(text)
    assert error.line == _line_of(text, new)
    assert wanted in error.message


def test_speed_bands_out_of_order_are_refused():
    text = PACK.replace("v_max_kmh: 120", "v_max_kmh: 80")
    error = _refusal(text)
    assert error.line == _line_of(text, "v_max_kmh: 80") + 4  # the second band's v_max_kmh
    assert "must be above the band before it" in error.message
    descending = PACK.replace("v_max_kmh: 160", "v_max_kmh: 100")
    assert "bands/2/v_max_kmh" in _refusal(descending).message


def test_limits_that_refer_to_each_other_in_a_cycle_are_refused():
    text = PACK.replace(
        '      element_length.min_straight: limits["radius.min"] / 10',
        '      element_length.min_straight: limits["element_length.min_curve"]\n'
        '      element_length.min_curve: limits["element_length.min_straight"]',
    )
    assert "cycle" in _refusal(text).message


def test_a_2_mib_file_is_refused():
    text = PACK + "# " + "x" * (2 * 1024 * 1024) + "\n"
    error = _refusal(text)
    assert (error.line, error.column) == (1, 1)
    assert "the limit is 1048576 bytes" in error.message


def test_an_alias_bomb_is_refused():
    bomb = "schema: coypu/rules/1\nname: bomb\nmodes: [heavy_rail]\n"
    bomb += "a: &a [x, x, x, x, x, x, x, x, x]\n"
    for level in range(1, 9):
        bomb += (
            f"{chr(ord('a') + level)}: &{chr(ord('a') + level)} [*{chr(ord('a') + level - 1)}"
            + (f", *{chr(ord('a') + level - 1)}" * 8)
            + "]\n"
        )
    error = _refusal(bomb)
    assert error.line == 4
    assert "anchor" in error.message or "alias" in error.message


def test_a_definition_of_another_schema_is_refused():
    error = _refusal(PACK.replace("coypu/rules/1", "coypu/template/1"))
    assert error.line == 1 and "coypu/rules/1" in error.message


def test_the_schema_refuses_unknown_fields_and_a_bad_mode():
    assert _refusal(PACK.replace("name: bands", "name: bands\nvendor: x")).line >= 1
    assert "modes" in str(_refusal(PACK.replace("[heavy_rail, light_rail_tram]", "[monorail]")))
