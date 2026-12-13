"""T-203's limits in a rule pack: `gauge.default` names one of the pack's outlines, `gauge.widening` is a
length computed from a curve's radius `R`, and `clash.tolerance` is a length. Each is refused at its line when
it is not, and the example packs give round synthetic values for all three."""

from __future__ import annotations

from importlib import resources

import pytest

from coypu_design.rules import LIMITS, load_pack
from coypu_params import DefinitionError

CATALOGUE = resources.files("coypu_design.rules") / "catalogue"
EXAMPLES = {
    "example_heavy_rail.yaml": "heavy_rail",
    "example_tram.yaml": "light_rail_tram",
    "example_trolleybus.yaml": "trolleybus",
    "example_road_service.yaml": "road_service",
}

PACK = """\
schema: coypu/rules/1
name: gauge
modes: [heavy_rail]
gauges:
  narrow: [[-1.0, 0.0], [1.0, 0.0], [1.0, 3.0], [-1.0, 3.0]]
  wide: [[-2.0, 0.0], [2.0, 0.0], [2.0, 4.0], [-2.0, 4.0]]
common:
  clearance.min: 0.1 m
  clash.tolerance: 0.01 m
  gauge.default: narrow
  gauge.widening: min(0.2 m, 20 m * 1 m / R)
bands:
  - v_max_kmh: 80
    limits:
      radius.min: 250 m
  - v_max_kmh: 160
    limits:
      radius.min: 1000 m
      gauge.default: wide
      gauge.widening: 0.05 m + limits["clearance.min"] * 0 + 10 m * 1 m / R
"""


def _refusal(text: str) -> DefinitionError:
    with pytest.raises(DefinitionError) as caught:
        load_pack(text, source="pack.yaml")
    return caught.value


def _line_of(text: str, fragment: str) -> int:
    return next(number for number, line in enumerate(text.splitlines(), start=1) if fragment in line)


@pytest.mark.parametrize("name", sorted(EXAMPLES))
def test_every_example_pack_names_an_outline_a_clearance_and_a_clash_tolerance(name):
    mode = EXAMPLES[name]
    pack = load_pack((CATALOGUE / name).read_bytes().decode("utf-8"), source=name)
    outline = pack.gauge(mode, None)
    assert outline is not None and len(outline) >= 4
    assert pack.limit("clearance.min", mode, None) is not None
    assert pack.limit("clash.tolerance", mode, None) == pytest.approx(0.01)


def test_clash_tolerance_is_a_named_length():
    assert LIMITS["clash.tolerance"][1] == "m"
    error = _refusal(PACK.replace("clash.tolerance: 0.01 m", "clash.tolerance: 5 km/h"))
    assert "a length" in error.message


def test_the_band_gives_its_own_outline_and_widening_and_common_fills_the_rest():
    pack = load_pack(PACK, source="pack.yaml")
    assert pack.gauge_name("heavy_rail", 60.0) == "narrow"
    assert pack.gauge_name("heavy_rail", 120.0) == "wide"
    assert pack.gauge("heavy_rail", 120.0) == ((-2.0, 0.0), (2.0, 0.0), (2.0, 4.0), (-2.0, 4.0))
    assert pack.gauge("light_rail_tram", 60.0) is None
    slow = pack.widening_of("heavy_rail", 60.0)
    fast = pack.widening_of("heavy_rail", 120.0)
    assert slow is not None and fast is not None
    assert slow.at(400.0) == pytest.approx(0.05)  # 20 m² / 400 m
    assert slow.at(50.0) == pytest.approx(0.2)  # capped
    assert slow.at(-400.0) == pytest.approx(0.05)  # a right curve's radius by its size
    assert fast.at(200.0) == pytest.approx(0.1)


def test_a_pack_without_a_widening_has_none():
    text = PACK.replace("  gauge.widening: min(0.2 m, 20 m * 1 m / R)\n", "").replace(
        '      gauge.widening: 0.05 m + limits["clearance.min"] * 0 + 10 m * 1 m / R\n', ""
    )
    pack = load_pack(text, source="pack.yaml")
    assert pack.widening_of("heavy_rail", 60.0) is None
    assert pack.widening_of("heavy_rail", 120.0) is None


@pytest.mark.parametrize(
    ("old", "new", "wanted"),
    [
        ("gauge.default: narrow", "gauge.default: missing", "must name one of the pack's gauges"),
        ("gauge.default: wide", "gauge.default: 3 m", "must name one of the pack's gauges"),
        ("gauge.widening: min(0.2 m, 20 m * 1 m / R)", "gauge.widening: 20 m / R", "must be a length"),
        ("gauge.widening: min(0.2 m, 20 m * 1 m / R)", "gauge.widening: 0.1 m + S", "gauge.widening"),
        ("gauge.widening: min(0.2 m, 20 m * 1 m / R)", "gauge.widening: min(0.2 m,", "gauge.widening"),
    ],
)
def test_a_wrong_outline_name_or_widening_is_refused_at_its_line(old, new, wanted):
    text = PACK.replace(old, new)
    assert text != PACK
    error = _refusal(text)
    assert error.line == _line_of(text, new)
    assert wanted in error.message
