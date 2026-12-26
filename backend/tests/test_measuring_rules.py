"""T-322 contracts 1 to 5 on the engine: both values of a fill and of a ballast bed, the sleepers' space, and
the solids between two stations.

The space a sleeper takes is integrated here on a fine grid over a body written down in the test, a timber
with its top drawn in, and the outline of the bed is asked point by point. The engine never does either."""

from __future__ import annotations

import math
from dataclasses import replace

import numpy as np
import pytest
from shapely import contains_xy
from shapely.geometry import Polygon

from coypu_design.earthworks import FLAG_NO_GROUND
from coypu_design.quantities.compare import compare
from coypu_design.quantities.engine import compute
from coypu_design.quantities.group import group
from coypu_design.quantities.measures_track import held_slots
from coypu_design.quantities.records import with_rules
from coypu_design.quantities.rules import DEFAULT_RULES, SLEEPERS, MeasureRules
from coypu_design.quantities.sleeper_space import CONCRETE_KG_M3, SleeperSpace, body, sleeper_space
from coypu_design.quantities.solids import corridor_solids
from coypu_design.quantities.split import split
from coypu_design.quantities.view import CorridorFact
from coypu_design.sections.evaluate import Clearance, CorridorDesign, SectionRegion
from coypu_design.sections.schema import SectionDefinitionError, SectionError, resolve
from coypu_design.sections.sweep import GROUNDS, sweep
from coypu_design.track.types import SLEEPER_TYPES, section_range
from coypu_document.settings import BALLAST_SLEEPERS, CHOICES, FILL_FROM, choice, stored_text
from coypu_kernel.messages import MessageError
from quantity_support import SLAB_SECTION, SLAB_TRACK, slab_view
from test_double_track_volumes import tracks
from test_quantities_counted_once import pack_section, view_of
from test_section_fill_break import canted_both
from test_section_fill_zones import ground, text
from test_sections import builtin, load, straight, whole

STRIPPED = MeasureRules("stripped_ground", "deducted")
TIMBER = """\
schema: coypu/section/1
name: timber_bed
mode: heavy_rail
parameters:
  crown: CROWN m
  top: TOP m
  sleeper_type: timber
  sleeper_length: 2.5 m
  sleeper_width: 0.24 m
  sleeper_height: 0.15 m
  sleeper_spacing: 0.6 m
  rail_height: 0.17 m
  fastening_height: 0.01 m
EXTRAcomponents:
  - id: bed
    side: both
    plane: track
    points:
      - {code: ballast_shoulder, dx: crown, dy: -top}
      - {code: ballast_toe, dx: crown + 0.4 m, dy: -0.7 m}
    links:
      - {from: 0, to: 1, code: formation}
areas:
  - code: ballast
    title: Ballast bed
    material: crushed rock
    points: [ballast_shoulder, ballast_toe, ballast_toe, ballast_shoulder]
"""


def timber(crown: float = 1.7, top: float = 0.18, extra: str = "") -> str:
    return TIMBER.replace("CROWN", str(crown)).replace("TOP", str(top)).replace("EXTRA", extra)


def corridor_view(section_text: str, line=None, heights=None):
    line = straight(200.0) if line is None else line
    section = load(section_text)
    design = CorridorDesign(line, (whole(line, section),), heights=heights or ground(196.0, 0.05))
    return view_of((SLAB_TRACK, design, ()))


def record(result, code: str):
    found = [item for item in result.records if item.code == code]
    assert len(found) == 1, code
    return found[0]


# --- the setting ------------------------------------------------------------------------------------------


def test_the_settings_take_the_rules_names_and_their_defaults_are_the_rules():
    assert CHOICES[FILL_FROM] == GROUNDS
    assert CHOICES[BALLAST_SLEEPERS] == SLEEPERS
    assert MeasureRules(choice({}, FILL_FROM), choice({}, BALLAST_SLEEPERS)) == DEFAULT_RULES
    held = {FILL_FROM: stored_text(FILL_FROM, "stripped_ground")}
    assert choice(held, FILL_FROM) == "stripped_ground"
    assert stored_text(FILL_FROM, None) is None


@pytest.mark.parametrize(("key", "value"), [(FILL_FROM, "deducted"), (BALLAST_SLEEPERS, "x"), (FILL_FROM, 1)])
def test_a_setting_refuses_what_is_no_choice_and_names_the_choices(key, value):
    with pytest.raises(MessageError) as caught:
        stored_text(key, value)
    assert caught.value.key == "setting.bad_value"
    assert CHOICES[key][1] in caught.value.message


# --- both numbers are known -------------------------------------------------------------------------------


def test_a_fill_and_a_bed_hold_both_values_and_the_rule_chooses():
    view = slab_view(SLAB_SECTION)
    by_default = compute(view, "v")
    fill, bed = record(by_default, "earthworks.fill"), record(by_default, "layer.ballast.volume")
    volumes = view.corridor(SLAB_TRACK).corridor.volumes
    assert (fill.value, fill.basis) == (volumes.fill_m3, "original_ground")
    assert [(item.basis, item.value) for item in fill.other] == [
        ("stripped_ground", volumes.fill_stripped_m3)
    ]
    assert volumes.fill_stripped_m3 > volumes.fill_m3
    assert (bed.basis, bed.other[0].basis, bed.sleepers) == ("included", "deducted", "drawn")
    assert bed.other[0].value < bed.value == pytest.approx(1000.0, rel=1e-12)
    for item in by_default.records:
        ruled = item.code in ("earthworks.fill", "layer.ballast.volume")
        assert bool(item.basis) == bool(item.other) == ruled, item.code

    view.rules = STRIPPED
    other = compute(view, "v")
    assert (record(other, "earthworks.fill").value, record(other, "layer.ballast.volume").value) == (
        fill.other[0].value,
        bed.other[0].value,
    )
    assert other.rules == STRIPPED
    assert with_rules(by_default, STRIPPED) == other
    assert with_rules(other, DEFAULT_RULES) == by_default


def test_groups_and_splits_carry_the_other_value():
    result = compute(slab_view(SLAB_SECTION), "v")
    parts = split(result.records, SLAB_TRACK, [333.3, 700.0])
    for code in ("earthworks.fill", "layer.ballast.volume"):
        whole_ = record(result, code)
        cut = [item for item in parts if item.code == code]
        assert len(cut) == 3
        assert math.fsum(item.value for item in cut) == pytest.approx(whole_.value, rel=1e-12)
        assert math.fsum(item.other[0].value for item in cut) == pytest.approx(
            whole_.other[0].value, rel=1e-12
        )
        total = next(item for item in group(parts, ()).total if item.code == code)
        assert (total.basis, total.other[0].basis) == (whole_.basis, whole_.other[0].basis)
        assert total.other[0].value == pytest.approx(whole_.other[0].value, rel=1e-12)
    plain = next(item for item in group(parts, ()).total if item.code == "earthworks.cut")
    assert (plain.basis, plain.other) == ("", ())


def test_a_comparison_never_sets_one_rule_against_the_other():
    view = slab_view(SLAB_SECTION)
    a = compute(view, "a")
    view.rules = STRIPPED
    b = compute(view, "b")
    found = compare(a, replace(b, variant_id="b"))
    assert all(item.difference == 0.0 for item in found.total)
    fill = next(item for item in found.total if item.code == "earthworks.fill")
    assert fill.a == record(b, "earthworks.fill").value


# --- the fill's zones -------------------------------------------------------------------------------------


def test_the_zones_take_the_fills_place_and_sum_to_it():
    view = corridor_view(text("berms"))
    volumes = view.corridor(SLAB_TRACK).corridor.volumes
    for rules, total in ((DEFAULT_RULES, volumes.fill_m3), (STRIPPED, volumes.fill_stripped_m3)):
        view.rules = rules
        result = compute(view, "v")
        codes = [item.code for item in result.records if item.code.startswith("earthworks.fill")]
        assert codes == ["earthworks.fill.capping", "earthworks.fill.core", "earthworks.fill.rest"]
        assert math.fsum(record(result, code).value for code in codes) == pytest.approx(total, abs=1e-9)


# --- the sleepers' space ----------------------------------------------------------------------------------


def taken_on_a_grid(section, points, code: str, top_of_sleeper: float = 0.18) -> float:
    """The part of one timber inside the bed, cell by cell: 2.5 m long, 0.15 m high under the rail seat and
    6 mm above it, 0.24 m wide at its foot and 6 mm less to each side at its top."""
    index = held_slots(section, points, code)
    bed = Polygon(np.column_stack([section.offset[index], section.height[index]]))
    dx, dy = 0.005, 0.0013
    x = np.arange(-1.25 + dx / 2.0, 1.25, dx)
    y = np.arange(-0.15 + dy / 2.0, 0.006, dy)
    u, v = np.meshgrid(x, y)
    offset, height, _elevation, roll = section.frame[4:8]
    e = offset + u * math.cos(roll) - (v - top_of_sleeper) * math.sin(roll)
    h = height + u * math.sin(roll) + (v - top_of_sleeper) * math.cos(roll)
    width = 0.24 - 2.0 * 0.006 * (v + 0.15) / 0.156
    return float((width * contains_xy(bed, e, h)).sum() * dx * dy)


@pytest.mark.parametrize(
    ("crown", "top"),
    [(1.7, 0.1), (1.7, 0.18), (1.7, 0.25), (0.9, 0.18), (1.0, 0.24)],
    ids=["buried", "level with the seat", "half out", "a bed shorter than the sleeper", "both"],
)
@pytest.mark.parametrize("canted", [False, True])
def test_only_the_part_of_a_sleeper_inside_the_bed_counts(crown, top, canted):
    line = canted_both() if canted else straight(200.0)
    view = corridor_view(timber(crown, top), line)
    result = compute(view, "v")
    bed = record(result, "layer.ballast.volume")
    sections = view.corridor(SLAB_TRACK).corridor.sections
    if canted:
        assert max(abs(float(item.frame[7])) for item in sections) > 0.07
    points = ("ballast_shoulder", "ballast_toe", "ballast_toe", "ballast_shoulder")
    some = sections[:: max(len(sections) // 5, 1)]
    each = float(np.mean([taken_on_a_grid(item, points, "ballast") for item in some]))
    metres = line.station_end - line.station_start
    assert bed.value - bed.other[0].value == pytest.approx(each * metres / 0.6, rel=0.012)


def test_a_sleeper_wholly_in_the_bed_takes_its_volume():
    view = corridor_view(timber(1.7, 0.1))
    bed = record(compute(view, "v"), "layer.ballast.volume")
    volume = 2.5 * 0.156 * (0.24 - 0.006)
    assert bed.value - bed.other[0].value == pytest.approx(volume * 200.0 / 0.6, rel=1e-9)
    assert bed.sleepers == "drawn"


def test_a_bed_a_slice_crosses_four_times_counts_only_what_is_inside_it():
    """A bed with a slot in its side is its foot and its crown, and nothing between."""
    form = section_range(0.0, 1.0, "heavy_rail", {"sleeper_spacing": 0.6})
    space = SleeperSpace(body(form, 0.75), 1.0, 1.0, "drawn", 0.0, (np.zeros((1, 3)),))

    def taken(*corners):
        x, y = np.array([corners], dtype=np.float64).transpose(2, 0, 1)
        return float(space.of_bed(x, y, np.array([0]))[0])

    def box(low, high):
        return ((-2.0, low), (2.0, low), (2.0, high), (-2.0, high))

    foot, crown = box(-0.7, -0.12), box(-0.05, 0.0)
    slotted = (*foot[:3], (-1.9, -0.12), (-1.9, -0.05), (2.0, -0.05), *crown[2:])
    assert min(taken(*foot), taken(*crown)) > 0.001
    assert taken(*slotted) == pytest.approx(taken(*foot) + taken(*crown), rel=1e-9)
    assert taken(*slotted) < taken(*box(-0.7, 0.0)) - 0.001


def test_a_sections_own_sleeper_volume_takes_the_drawn_ones_place():
    line = "  sleeper_volume: 0.05 m3\n"
    buried = record(compute(corridor_view(timber(1.7, 0.1, line)), "v"), "layer.ballast.volume")
    assert buried.sleepers == "section"
    assert buried.value - buried.other[0].value == pytest.approx(0.05 * 200.0 / 0.6, rel=1e-9)
    drawn, own = (
        record(compute(corridor_view(timber(1.7, 0.25, extra)), "v"), "layer.ballast.volume")
        for extra in ("", line)
    )
    share = 0.05 / (2.5 * 0.156 * (0.24 - 0.006))
    assert own.value == drawn.value
    assert own.value - own.other[0].value == pytest.approx(share * (drawn.value - drawn.other[0].value))


@pytest.mark.parametrize(
    ("name", "mass", "real"),
    [
        ("cz_hr_single_60e2_b91s1", 310.0, 0.125),
        ("cz_hr_single_49e1_b03", 252.0, 0.097),
        ("cz_hr_single_49e1_sb8", 270.0, 0.104),
    ],
)
def test_a_concrete_sleeper_takes_the_volume_of_its_mass(name, mass, real):
    """The volumes are those of the three sleepers' forms. Taken from the mass they are at most 6 % over, to
    the whole per cent the two rounded figures allow, where the drawn bodies were 15 to 37 % over."""
    section = pack_section(name)
    line = straight(200.0)
    view = view_of(
        (SLAB_TRACK, CorridorDesign(line, (whole(line, section),), heights=ground(196.0, 0.0)), ())
    )
    bed = record(compute(view, "v"), "layer.ballast.volume")
    assert bed.sleepers == "mass"
    parameters = resolve(section, {}).parameters
    assert parameters["sleeper_mass"] == mass
    space = sleeper_space(
        view.corridor(SLAB_TRACK).design,
        view.corridor(SLAB_TRACK).corridor.sections,
        {},
        (None,),
        section_range(0.0, 200.0, "heavy_rail", parameters),
        parameters,
    )
    taken = space.factor * space.slices.volume
    assert taken == pytest.approx(mass / CONCRETE_KG_M3, rel=1e-12)
    assert round(taken / real - 1.0, 2) in (0.01, 0.06)
    assert bed.value - bed.other[0].value <= taken * 200.0 / 0.6 * (1.0 + 1e-9)
    assert bed.value - bed.other[0].value > 0.8 * taken * 200.0 / 0.6


@pytest.mark.parametrize(
    ("kind", "extra", "volume", "source"),
    [
        ("steel_trough", "  sleeper_mass: 78.5 kg\n", 0.01, "mass"),
        ("steel_y", "  sleeper_mass: 157 kg\n", 0.02, "mass"),
        ("concrete_twin", "  sleeper_mass: 245 kg\n", 0.1, "mass"),
        ("concrete_twin", "  sleeper_mass: 245 kg\n  sleeper_volume: 0.09 m3\n", 0.09, "section"),
        ("timber", "  sleeper_mass: 80 kg\n", 2.5 * 0.156 * (0.24 - 0.006), "drawn"),
    ],
)
def test_whose_volume_a_sleeper_has(kind, extra, volume, source):
    """Steel is a shell the ballast fills, so only the steel is taken off; a timber's density varies."""
    text_ = timber(1.7, 0.1, extra).replace("sleeper_type: timber", f"sleeper_type: {kind}")
    bed = record(compute(corridor_view(text_), "v"), "layer.ballast.volume")
    assert bed.sleepers == source
    assert bed.value - bed.other[0].value == pytest.approx(volume * 200.0 / 0.6, rel=1e-6)


@pytest.mark.parametrize("given", ["0 m3", "-0.1 m3", "0.1 m", "30 m3"])
def test_a_sleeper_volume_that_is_no_volume_is_refused(given):
    with pytest.raises(SectionDefinitionError) as caught:
        load(timber(extra=f"  sleeper_volume: {given}\n"))
    assert caught.value.key == "section.sleeper_volume"


def test_an_override_of_the_sleeper_volume_to_none_is_refused():
    held = load(timber(extra="  sleeper_volume: 0.1 m3\n"))
    with pytest.raises(SectionError, match="above 0"):
        resolve(held, {"sleeper_volume": "0 m3"})


def test_sleepers_that_change_along_the_track_take_their_own_space_at_each_section():
    """T-320 with T-322: a table of the spacing and one of the volume change the deduction as they change the
    number of sleepers and the volume of one. The deep timber bed holds the whole sleeper."""
    line = straight(200.0)
    section = load(timber(1.7, 0.18, "  sleeper_volume: 0.1 m3\n"))

    def deducted(**tables) -> float:
        profiles = tuple((name, points) for name, points in tables.items())
        region = replace(whole(line, section), parameter_profiles=profiles)
        view = view_of((SLAB_TRACK, CorridorDesign(line, (region,), heights=ground(196.0, 0.0)), ()))
        bed = record(compute(view, "v"), "layer.ballast.volume")
        assert bed.sleepers == "section"
        return bed.value - bed.other[0].value

    plain = deducted()
    denser = deducted(sleeper_spacing=((0.0, "0.6 m"), (200.0, "0.5 m")))
    assert denser == pytest.approx(plain * 0.6 * math.log(0.6 / 0.5) / 0.1, rel=1e-4)
    larger = deducted(sleeper_volume=((0.0, "0.1 m3"), (200.0, "0.12 m3")))
    assert larger == pytest.approx(plain * 1.1, rel=1e-6)
    with pytest.raises(SectionError, match="at most 1 m3"):
        deducted(sleeper_volume=((0.0, "0.1 m3"), (200.0, "30 m3")))
    steps = deducted(sleeper_length=((0.0, "2.4 m"), (200.0, "2.6 m")))
    assert steps == pytest.approx(plain, rel=1e-3)  # the volume is given, and the body lies in the bed


# --- without ground, and in a structure -------------------------------------------------------------------


def test_the_layers_need_no_ground_and_the_earthworks_do():
    def none(e, n):
        size = np.shape(np.asarray(e, dtype=np.float64))
        return np.full(size, np.nan), np.zeros(size, dtype=np.int32)

    line = straight(200.0)
    region = whole(line, builtin("heavy_rail_ballasted_single"))
    known, without = (
        view_of((SLAB_TRACK, CorridorDesign(line, (region,), heights=heights), ()))
        for heights in (ground(196.0, 0.0), none)
    )
    with_ground = compute(known, "v")
    assert all(item.flags & FLAG_NO_GROUND for item in without.corridor(SLAB_TRACK).corridor.sections)
    bed, same = (record(result, "layer.ballast.volume") for result in (compute(without, "v"), with_ground))
    assert bed.value == pytest.approx(same.value, rel=1e-12) and bed.value > 100.0
    assert bed.other[0].value == pytest.approx(same.other[0].value, rel=1e-12)
    found = solids_of(without, 20.0, 60.0, station=30.0)["layer.ballast.volume"].measure
    assert found.volume == pytest.approx(0.2 * bed.value, rel=1e-9) and found.area is not None
    banked = corridor_view(text(), heights=none)
    fills = [item.value for item in compute(banked, "v").records if item.code.startswith("earthworks.")]
    assert fills and not any(fills)


def test_the_length_a_structure_clears_is_listed_as_not_measured():
    line = straight(200.0)
    region = whole(line, load(timber()))
    design = CorridorDesign(
        line, (region,), heights=ground(196.0, 0.0), structures=(Clearance(50.0, 80.0, "clear"),)
    )
    result = compute(view_of((SLAB_TRACK, design, ())), "v")
    (item,) = [item for item in result.not_measured if item.reason == "structure"]
    assert (item.entity_id, item.kind) == (SLAB_TRACK, "corridor")
    bed = record(result, "layer.ballast.volume")
    full = record(compute(corridor_view(timber()), "v"), "layer.ballast.volume").value
    assert item.length_m == pytest.approx(30.0, abs=3.0)
    assert bed.value == pytest.approx(full * (200.0 - item.length_m) / 200.0, rel=1e-9)


def test_a_track_with_no_sleepers_has_a_bed_no_rule_changes():
    bare = timber().replace("sleeper_type: timber", "sleeper_type: none")
    bed = record(compute(corridor_view(bare), "v"), "layer.ballast.volume")
    assert (bed.basis, bed.other, bed.sleepers) == ("", (), "")


def test_the_beds_of_two_tracks_each_give_up_their_own_sleepers():
    main, second = tracks(1, 4.0, 0.0, 1)
    section = pack_section("cz_hr_double_60e2_b91s1")
    region = SectionRegion(main.station_start, main.station_end, section, {"other_track": "t2"})
    design = CorridorDesign(main, (region,), targets={"t2": second}, heights=ground(198.0, 0.0, 0.0))
    result = compute(view_of((SLAB_TRACK, design, ())), "v")
    taken = []
    for code in ("layer.ballast.volume", "layer.ballast_2.volume"):
        bed = record(result, code)
        taken.append(bed.value - bed.other[0].value)
    form = section_range(0.0, 1.0, "heavy_rail", {"sleeper_spacing": 0.6})
    most = body(form, 0.7535).volume * (main.station_end - main.station_start) / 0.6
    assert taken[0] == pytest.approx(taken[1], rel=1e-6)
    assert 0.5 * most < taken[0] < 1.3 * most


@pytest.mark.parametrize(
    ("kind", "volume"),
    [
        ("concrete_mono", 0.14859),
        ("concrete_twin", 0.10839),
        ("timber", 0.10963),
        ("steel_trough", 0.05373),
        ("steel_y", 0.07123),
        ("slab_block", 0.06672),
    ],
)
def test_the_body_of_each_type_has_the_volume_of_the_one_the_app_draws(kind, volume):
    """The numbers are those of the client's `test_sleeper_volume.gd`, which measures the drawn mesh."""
    size = SLEEPER_TYPES[kind]
    parameters = {"sleeper_length": size.length_m}
    form = replace(section_range(0.0, 1.0, "heavy_rail", parameters), sleeper_type=kind)
    form = replace(form, sleeper_width_m=size.width_m, sleeper_height_m=size.height_m)
    assert body(form, 0.7535).volume == pytest.approx(volume, rel=0.005)


# --- the solids -------------------------------------------------------------------------------------------


def solids_of(view, *range_, rules=DEFAULT_RULES, station=None, junctions=None):
    fact: CorridorFact = view.corridor(SLAB_TRACK)
    found = corridor_solids(fact, "heavy_rail", rules, *range_, station, junctions)
    return {item.code: item for item in found}


@pytest.mark.parametrize("rules", [DEFAULT_RULES, STRIPPED])
def test_the_solids_of_the_whole_corridor_are_its_records(rules):
    view = corridor_view(text("a toe ditch"))
    view.rules = rules
    result = compute(view, "v")
    found = solids_of(view, 0.0, 200.0, rules=rules)
    volumes = view.corridor(SLAB_TRACK).corridor.volumes
    for item in result.records:
        if item.dimension == "volume":
            solid = found[item.code]
            assert solid.measure.volume == pytest.approx(item.value, abs=1e-9)
            assert solid.measure.basis == item.basis
            assert [m.basis for m in solid.other] == [other.basis for other in item.other]
            for m, other in zip(solid.other, item.other, strict=True):
                assert m.volume == pytest.approx(other.value, abs=1e-9)
    fill = found["earthworks.fill"]
    both = sorted([fill.measure.volume, fill.other[0].volume])
    assert both == pytest.approx([volumes.fill_m3, volumes.fill_stripped_m3], abs=1e-9)
    zones = [item for item in found.values() if item.kind == "fill_zone"]
    assert [item.title for item in zones] == ["Capping layer", "", ""]
    assert [item.material for item in zones] == ["crushed rock", "gravel", ""]
    assert math.fsum(item.measure.volume for item in zones) == pytest.approx(fill.measure.volume, abs=1e-9)


def test_a_layer_has_its_title_and_material_and_both_volumes():
    found = solids_of(corridor_view(timber()), 0.0, 200.0, station=50.0)
    bed = found["layer.ballast.volume"]
    assert (bed.title, bed.material, bed.kind, bed.name) == (
        "Ballast bed",
        "crushed rock",
        "layer",
        "ballast",
    )
    outline = (2.0 * 1.7 + 2.0 * 2.1) / 2.0 * (0.7 - 0.18)
    assert bed.measure.area == pytest.approx(outline, rel=1e-9)
    assert bed.measure.volume == pytest.approx(outline * 200.0, rel=1e-9)
    assert bed.other[0].area == pytest.approx(bed.other[0].volume / 200.0, rel=1e-9)


def test_the_ends_between_two_sections_are_interpolated_as_the_volumes_are():
    """Level ground under a corridor whose fill is linear in station would hide a wrong end, so the ground
    falls: the volume between two stations is the split's, and two neighbours sum to the whole."""

    def falling(e, n):
        e = np.asarray(e, dtype=np.float64)
        return 198.0 - 0.02 * e, np.zeros(len(e), dtype=np.int32)

    view = corridor_view(text(), heights=falling)
    result = compute(view, "v")
    a, b, c = 13.7, 91.2, 188.8
    for code in ("earthworks.fill.core", "earthworks.topsoil"):
        parts = {
            item.s_from: item.value
            for item in split(result.records, SLAB_TRACK, [a, b, c])
            if item.code == code
        }
        near, far = solids_of(view, a, b)[code], solids_of(view, b, c)[code]
        assert near.measure.volume == pytest.approx(parts[a], rel=1e-12)
        assert far.measure.volume == pytest.approx(parts[b], rel=1e-12)
        both = solids_of(view, a, c)[code].measure.volume
        assert both == pytest.approx(near.measure.volume + far.measure.volume, rel=1e-12)
        assert near.measure.volume < far.measure.volume


def test_only_the_regions_between_the_stations_are_measured():
    """The second region's section has another layer: a range in the first does not list it, and a place
    outside the range still has its area."""
    line = straight(200.0)
    other = load(timber(1.9).replace("code: ballast,", "code: x,").replace("code: ballast\n", "code: slab\n"))
    regions = (
        SectionRegion(0.0, 80.0, load(timber()), {}),
        SectionRegion(80.0, 200.0, other, {}),
    )
    view = view_of((SLAB_TRACK, CorridorDesign(line, regions, heights=ground(196.0, 0.0)), ()))
    first = solids_of(view, 10.0, 33.3, station=61.0)
    assert set(first) == {"layer.ballast.volume"}
    bed = first["layer.ballast.volume"].measure
    assert bed.volume == pytest.approx(bed.area * 23.3, rel=1e-9)
    assert set(solids_of(view, 10.0, 80.0)) == set(first)
    assert set(solids_of(view, 10.0, 80.5)) == {"layer.ballast.volume", "layer.slab.volume"}
    second = solids_of(view, 80.0, 200.0, station=61.0)
    assert set(second) == {"layer.slab.volume"} and second["layer.slab.volume"].measure.area is None


def test_a_junctions_range_is_no_part_of_the_bed():
    view = corridor_view(timber())
    ranges = {"": ((40.0, 60.0),)}
    bed = solids_of(view, 0.0, 200.0, junctions=ranges, station=50.0)["layer.ballast.volume"]
    free = solids_of(view, 0.0, 200.0, station=50.0)["layer.ballast.volume"]
    assert bed.measure.volume == pytest.approx(0.9 * free.measure.volume, rel=1e-9)
    assert bed.measure.area is None
    assert free.measure.area is not None


def test_a_built_in_section_gives_its_solids_without_titles():
    line = straight(200.0)
    design = CorridorDesign(
        line, (whole(line, builtin("heavy_rail_ballasted_single")),), heights=ground(198.0, 0.0)
    )
    corridor = sweep(design)
    found = corridor_solids(CorridorFact("x", design, corridor), "heavy_rail", DEFAULT_RULES, 0.0, 200.0)
    kinds = [item.kind for item in found]
    assert kinds == ["layer"] * (len(kinds) - 3) + ["fill", "cut", "topsoil"]
