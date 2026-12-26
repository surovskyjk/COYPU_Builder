"""A section's parameters with values along the track (T-320, contracts 1 to 4): resolved for many stations at
once, given as a table of points, eased where they step, refused with their sentences, and kept wherever a
region goes. The volumes are held against the integrals of the polygons worked out here."""

from __future__ import annotations

import math
import random
import time
from dataclasses import replace

import numpy as np
import pytest

from coypu_design.quantities.engine import compute
from coypu_design.quantities.split import split
from coypu_design.sections.evaluate import CorridorDesign, SectionRegion, check_regions, section_at
from coypu_design.sections.profiles import MAX_POINTS
from coypu_design.sections.schema import RowResolver, SectionError, resolve
from coypu_design.sections.sweep import Rebuild, key_stations, sweep
from coypu_document import design_codec
from coypu_kernel.cancel import Cancelled, CancelToken
from coypu_params import compile_expr
from coypu_params.units import DIMENSIONLESS, LENGTH, Quantity
from test_corridor_sweep import flat_ground, flat_section
from test_document_edits import Wire
from test_quantities_counted_once import area_of, values_of, view_of
from test_section_overlaps import CASES, polygons
from test_sections import builtin, line_design, load, straight
from timing_budget import assert_within_budget

SLAB = """\
schema: coypu/section/1
name: slab
mode: heavy_rail
parameters:
  half: 2 m
  deep: 0.5 m
  kind: "1"
  length_of_run: 10 m
components:
  - id: slab
    side: both
    plane: level
    points:
      - {code: middle, dx: 0 m, dy: 0 m}
      - {code: formation_edge, dx: half, dy: 0 m}
      - {code: bottom, dx: half, dy: -deep}
    links:
      - {from: 0, to: 1, code: formation}
      - {from: 1, to: 2, code: side}
areas:
  - {code: slab, points: [middle, formation_edge, bottom, bottom, formation_edge]}
quantities:
  mass: length * half * 1 kg / 1 m^2
"""


def on_a_line(
    text: str = SLAB, length: float = 1000.0, overrides=(), profiles=(), **fields
) -> CorridorDesign:
    alignment = straight(length)
    a, b = alignment.station_start, alignment.station_end
    region = SectionRegion(a, b, load(text), (), overrides, parameter_profiles=profiles, **fields)
    return CorridorDesign(alignment, (region,))


# --- contract 1: many stations at once ---------------------------------------------------------------------


@pytest.mark.parametrize(("source", "name"), CASES, ids=[name for _load, name in CASES])
def test_many_stations_at_once_give_the_numbers_of_each_alone(source, name):
    """To the bit, for every number, link and slope of every shipped section, with the station variables of
    curves on both hands and straights mixed."""
    section = source(name)
    rng = random.Random(name)
    count = 40
    curve = [rng.choice([0.0, 1.0, -1.0]) for _ in range(count)]
    cant = [side * rng.choice([0.0, 0.05, 0.123]) for side in curve]
    radius = [abs(side) * rng.choice([180.0, 300.0, 470.0, 900.0]) for side in curve]
    given = {
        "curve_side": np.array(curve),
        "cant_side": np.sign(cant),
        "cant_m": np.array(cant),
        "curve_radius": np.array(radius),
    }
    from coypu_design.sections.rows import Rows

    dimensions = {"cant_m": LENGTH, "curve_radius": LENGTH}
    rows = {k: Rows(v, dimensions.get(k, DIMENSIONLESS)) for k, v in given.items()}
    together = RowResolver.of(section).values(rows)
    for i in range(count):
        station = (float(given["cant_side"][i]), curve[i], cant[i], radius[i])
        alone = resolve(section, station=station)
        assert {k: _at(v, i) for k, v in together.parameters.items()} == dict(alone.parameters)
        for many, one in zip(together.components, alone.components, strict=True):
            assert [_at(v, i) for v in many.dx] == list(one.dx) and [_at(v, i) for v in many.dy] == list(
                one.dy
            )
            assert [(_at(a, i), _at(b, i)) for a, b in many.tilt] == list(one.tilt)


def _at(value, i: int) -> float:
    return float(value[i]) if isinstance(value, np.ndarray) else float(value)


@pytest.mark.parametrize("name", ["half", "deep"])
def test_a_sweep_and_a_section_alone_agree_to_the_bit_along_a_table(name):
    design = on_a_line(profiles={name: ((100.0, "1 m"), (700.3, "3.7 m"))})
    corridor = sweep(design, spacing_m=25.0)
    for section in corridor.sections:
        alone = section_at(design, section.station)
        assert section.offset.tolist() == alone.offset.tolist()
        assert section.height.tolist() == alone.height.tolist()
        assert dict(section.parameters) == dict(alone.parameters)


def test_a_cancel_of_a_section_that_changes_everywhere_is_answered_within_a_tenth_of_a_second():
    design = on_a_line(length=20000.0, profiles={"half": ((0.0, "2 m"), (20000.0, "4 m"))})
    token, waits = CancelToken(), []

    def progress(done: int, _total: int) -> None:
        if not waits:
            token.cancel()
            waits.append(time.perf_counter())

    with pytest.raises(Cancelled):
        sweep(design, spacing_m=1.0, token=token, progress=progress)
    assert_within_budget([(time.perf_counter() - waits[0]) * 1000.0], 100.0, "a cancelled sweep's end")


# --- contract 2: values along the track --------------------------------------------------------------------


@pytest.mark.parametrize(
    ("station", "value"), [(0.0, 2.0), (200.0, 2.0), (300.0, 2.5), (400.0, 3.0), (401.0, 2.99), (1000.0, 2.5)]
)
def test_a_value_is_linear_between_its_points_and_constant_beyond_them(station, value):
    """In the unit of the number, whatever each point is written in."""
    design = on_a_line(profiles={"half": ((200.0, "2 m"), (400.0, "300 cm"), (450.0, "2500 mm"))})
    section = section_at(design, station)
    assert section.parameters["half"] == pytest.approx(value, abs=1e-12)
    assert section.point("slab.L.1")[0] == pytest.approx(value, abs=1e-12)


def test_the_volume_the_mass_and_the_layer_follow_the_table():
    """A slab 4 m wide that grows to 8 m between 200 and 400 m, 0.5 m deep: 4, a trapezium, then 8."""
    design = on_a_line(profiles={"half": ((200.0, "2 m"), (400.0, "4 m"))})
    held = values_of(view_of(("t", design, ())), "t")
    half = 2.0 * 200.0 + 3.0 * 200.0 + 4.0 * 600.0  # of the width, integrated along the line
    assert held["layer.slab.volume"] == pytest.approx(half * 2.0 * 0.5, rel=1e-6)
    assert held["section.mass"] == pytest.approx(half, rel=1e-6)


def test_the_earthworks_follow_the_table():
    """On flat ground the fill's area is linear in the formation's half width, so its volume is that of the
    two constant widths, shared by the length each stands for."""
    one = {
        width: sweep(replace(on_a_line(flat_section("s", width)), heights=flat_ground), spacing_m=100.0)
        for width in ("2 m", "4 m")
    }
    narrow, wide = (corridor.sections[3].fill_area for corridor in one.values())
    table = {"half_width": ((200.0, "2 m"), (400.0, "4 m"))}
    design = replace(on_a_line(flat_section("s", "9 m"), profiles=table), heights=flat_ground)
    volumes = sweep(design, uniform=False).volumes
    assert wide > narrow > 0.0
    assert volumes.fill_m3 == pytest.approx(narrow * 200.0 + (narrow + wide) / 2.0 * 200.0 + wide * 600.0)


def test_points_outside_the_region_count_and_their_stations_need_not_be_in_it():
    alignment = straight(1000.0)
    table = {"half": ((-100.0, "1 m"), (900.0, "3 m"))}
    region = SectionRegion(300.0, 600.0, load(SLAB), parameter_profiles=table)
    section = section_at(CorridorDesign(alignment, (region,)), 400.0)
    assert section.parameters["half"] == pytest.approx(2.0, abs=1e-12)


def test_the_points_are_key_stations_and_a_changing_stretch_is_not_spaced_coarsely():
    table = {"half_width": ((200.3, "2 m"), (400.7, "4 m"))}
    design = replace(on_a_line(flat_section("s", "2 m"), profiles=table), heights=flat_ground)
    assert {200.3, 400.7} <= set(np.round(key_stations(design), 9))
    stations = np.array(sweep(design, uniform=False).stations)
    gaps = np.diff(stations)
    inside = (stations[:-1] >= 200.3) & (stations[1:] <= 400.7)
    assert gaps[inside].max() <= 1.0 + 1e-9 and gaps[~inside].max() > 4.0


def test_a_transition_blends_the_values_as_they_are_at_the_station():
    alignment = straight(1000.0)
    grows = {"half": ((0.0, "2 m"), (1000.0, "4 m"))}
    first = SectionRegion(0.0, 500.0, load(SLAB), parameter_profiles=grows)
    second = SectionRegion(500.0, 1000.0, load(SLAB), (), {"half": "1 m"}, transition_m=100.0)
    section = section_at(CorridorDesign(alignment, (first, second)), 550.0)
    # half way through the change: half of the 3.1 m the first region holds there, half of the 1 m
    assert section.point("slab.L.1")[0] == pytest.approx(0.5 * 3.1 + 0.5 * 1.0, abs=1e-9)


def test_only_the_stations_a_table_changes_are_built_again():
    before = on_a_line(profiles={"half": ((200.0, "2 m"), (400.0, "4 m"), (600.0, "4 m"))})
    table = {"half": ((200.0, "2 m"), (400.0, "3 m"), (600.0, "4 m"))}
    after = replace(before, regions=(replace(before.regions[0], parameter_profiles=table),))
    old = sweep(before, spacing_m=10.0)
    new = sweep(after, spacing_m=10.0, rebuild=Rebuild(old, (0.0, 0.0), 0.0))
    fresh = sweep(after, spacing_m=10.0)
    assert [s.offset.tolist() for s in new.sections] == [s.offset.tolist() for s in fresh.sections]
    held = {id(section) for section in old.sections}
    kept = [section.station for section in new.sections if id(section) in held]
    assert kept == [s for s in old.stations if 0.0 < s <= 200.0 or s >= 600.0]


REFUSED = [
    ({"wide": ((0.0, "1 m"),)}, {}, "section.profile_unknown"),
    ({"half": ((0.0, "1 m"),)}, {"half": "3 m"}, "section.profile_overridden"),
    ({"half": ()}, {}, "section.profile_count"),
    ({"half": tuple((float(k), "1 m") for k in range(MAX_POINTS + 1))}, {}, "section.profile_count"),
    ({"half": ((10.0, "1 m"), (10.0, "2 m"))}, {}, "section.profile_order"),
    ({"half": ((10.0, "1 m"), (5.0, "2 m"))}, {}, "section.profile_order"),
    ({"half": ((10.0, "deep * 2"),)}, {}, "section.profile_names"),
    ({"half": ((10.0, "1 m +"),)}, {}, "section.profile_value"),
    ({"half": ((10.0, "1 kg"),)}, {}, "section.profile_dimension"),
    ({"half": ((10.0, "2"),)}, {}, "section.profile_dimension"),
]


@pytest.mark.parametrize(
    ("profiles", "overrides", "key"), REFUSED, ids=[f"{k}-{key}" for k, (_p, _o, key) in enumerate(REFUSED)]
)
def test_a_table_that_cannot_stand_is_refused_with_its_sentence(profiles, overrides, key):
    design = on_a_line(overrides=overrides, profiles=profiles)
    with pytest.raises(SectionError) as caught:
        section_at(design, 500.0)
    assert caught.value.key == key and "region 1" in str(caught.value)


def test_a_table_the_section_cannot_take_is_refused_at_its_point():
    table = ((100.0, "1:1.5"), (700.1234, "0"))
    alignment = straight(1000.0)
    region = SectionRegion(
        0.0, 1000.0, builtin("heavy_rail_ballasted_single"), parameter_profiles={"cut_slope": table}
    )
    with pytest.raises(SectionError) as caught:
        section_at(CorridorDesign(alignment, (region,)), 500.0)
    assert caught.value.key == "section.profile_refused"
    assert "'cut_slope' at 700.123 m" in str(caught.value)


@pytest.mark.parametrize("share", ["1.5", "-0.1"])
def test_a_share_beyond_none_or_all_is_refused(share):
    alignment = straight(1000.0)
    region = SectionRegion(
        0.0, 1000.0, builtin("heavy_rail_ballasted_double"), {"other_track": "o"}, {"bed_split": share}
    )
    with pytest.raises(SectionError) as caught:
        section_at(CorridorDesign(alignment, (region,), targets={"o": straight(1000.0)}), 500.0)
    assert caught.value.key == "section.share_range"


@pytest.mark.parametrize(
    ("name", "value", "key"),
    [("track_spacing", "5 m", "section.profile_spacing"), ("sleeper_type", "timber", "section.profile_type")],
)
def test_the_spacing_of_the_real_track_and_a_type_take_no_table(name, value, key):
    alignment = straight(1000.0)
    section = builtin("heavy_rail_ballasted_double")
    region = SectionRegion(
        0.0, 1000.0, section, {"other_track": "o"}, parameter_profiles={name: ((0.0, value),)}
    )
    with pytest.raises(SectionError) as caught:
        section_at(CorridorDesign(alignment, (region,), targets={"o": straight(1000.0)}), 500.0)
    assert caught.value.key == key


# --- contract 4: a step is eased ---------------------------------------------------------------------------

EASED = (
    SLAB.replace('  kind: "1"\n', '  kind: "1"\n  bump: "if kind > 1.5 then 1 m else 0 m"\n')
    .replace("dx: half,", "dx: half + bump,")
    .replace("components:\n", "ease:\n  bump: length_of_run\ncomponents:\n", 1)
)


def bumps(points, stations) -> list[float]:
    design = on_a_line(EASED, profiles={"kind": points})
    return [section_at(design, s).parameters["bump"] for s in stations]


def test_a_step_is_spread_on_the_side_where_the_value_is_smaller():
    """`kind` passes 1.5 at 500 m on its way up and at 700 m on its way down."""
    points = ((400.0, "1"), (600.0, "2"), (800.0, "1"))
    found = bumps(points, [489.9, 490.0, 495.0, 500.0, 500.1, 600.0, 700.0, 705.0, 710.0, 711.0])
    assert found == pytest.approx([0.0, 0.0, 0.5, 1.0, 1.0, 1.0, 1.0, 0.5, 0.0, 0.0], abs=1e-6)


def test_where_two_ramps_overlap_the_larger_value_holds():
    """Two bumps with 4 m of nothing between them, less than a ramp: the ramps cross in the middle."""
    step = "if kind > 1.5 or kind < 0.5 then 1 m else 0 m"
    text = EASED.replace("if kind > 1.5 then 1 m else 0 m", step)
    points = {"kind": ((400.0, "2"), (500.0, "1.5"), (504.0, "0.5"), (600.0, "0"))}
    design = on_a_line(text, profiles=points)
    found = [section_at(design, s).parameters["bump"] for s in (499.0, 501.0, 502.0, 503.0, 505.0)]
    assert found == pytest.approx([1.0, 0.9, 0.8, 0.9, 1.0], abs=1e-6)


def test_the_ends_of_a_ramp_are_key_stations_and_its_volume_is_exact():
    design = on_a_line(EASED, profiles={"kind": ((400.0, "1"), (600.0, "2"))})
    corridor = sweep(design, uniform=False)
    assert {490.0, 500.0} <= {round(s, 5) for s in corridor.stations}
    held = values_of(view_of(("t", design, ())), "t")
    assert held["layer.slab.volume"] == pytest.approx(2.0 * 0.5 * (2.0 * 1000.0 + 500.0 + 5.0), rel=1e-5)


def parts_of(design, code: str, breakpoints, ranges=()) -> tuple[float, list[float]]:
    """A quantity's whole value on track `t`, and its parts split at `breakpoints`."""
    records = [
        record
        for record in compute(view_of(("t", design, ranges)), "base", measures=("track", "corridor")).records
        if record.code == code
    ]
    parts = sorted(split(records, "t", breakpoints), key=lambda part: part.s_from)
    return math.fsum(record.value for record in records), [part.value for part in parts]


def test_a_split_shares_a_quantity_by_its_own_course():
    """A half width from 1 to 3 m over 2 km holds 1 500 m² in its first kilometre and 2 500 in its second."""
    design = on_a_line(length=2000.0, profiles={"half": ((0.0, "1 m"), (2000.0, "3 m"))})
    whole, parts = parts_of(design, "section.mass", [1000.0])
    assert (whole, *parts) == pytest.approx((4000.0, 1500.0, 2500.0), rel=1e-9)
    # cut again off the middle, and at a station between two sections
    whole, parts = parts_of(design, "section.mass", [250.0, 1004.3])
    first, second = (s + s * s / 2000.0 for s in (250.0, 1004.3))
    assert parts == pytest.approx([first, second - first, 4000.0 - second], rel=1e-9)
    assert math.fsum(parts) == pytest.approx(whole, rel=1e-12)


def test_a_split_shares_the_sleepers_by_their_spacing():
    """667 mm up to 900 m and 500 mm from 1 000 m: 1 349.3 sleepers, 100 m between the two, 2 000."""
    table = {"sleeper_spacing": ((900.0, "667 mm"), (1000.0, "500 mm"))}
    alignment = straight(2000.0)
    region = SectionRegion(0.0, 2000.0, builtin("heavy_rail_ballasted_single"), parameter_profiles=table)
    whole, parts = parts_of(CorridorDesign(alignment, (region,)), "section.sleepers", [1000.0])
    between = 100.0 / 0.167 * math.log(0.667 / 0.5)
    assert parts == pytest.approx([900.0 / 0.667 + between, 2000.0], abs=1.0)
    assert math.fsum(parts) == pytest.approx(whole, abs=1e-6)


def test_a_split_leaves_a_junction_out_of_the_part_it_lies_in():
    design = on_a_line(
        SLAB.replace("  mass: length * half * 1 kg / 1 m^2", "  ballast: length * half * 1 kg / 1 m^2"),
        length=2000.0,
        profiles={"half": ((0.0, "1 m"), (2000.0, "3 m"))},
    )
    _whole, plain = parts_of(design, "section.ballast", [1000.0])
    assert plain == pytest.approx([1500.0, 2500.0], rel=1e-9)
    whole, parts = parts_of(design, "section.ballast", [1000.0], ((200.0, 400.0),))
    assert parts == pytest.approx([1500.0 - 260.0, 2500.0], rel=1e-6)
    assert math.fsum(parts) == pytest.approx(whole, rel=1e-12)


@pytest.mark.parametrize(
    ("line", "key"),
    [
        ("nothing: 1 m", "section.ease_unknown"),
        ("bump: 1 kg", "section.ease_length"),
        ("bump: -1 m", "section.ease_length"),
    ],
)
def test_an_ease_that_cannot_stand_is_refused_when_the_file_is_read(line, key):
    from coypu_params import DefinitionError

    with pytest.raises(DefinitionError) as caught:
        load(EASED.replace("bump: length_of_run", line))
    assert caught.value.key == key


def test_a_region_whose_value_makes_the_length_of_a_ramp_negative_is_refused():
    with pytest.raises(SectionError) as caught:
        check_regions(on_a_line(EASED, overrides=(("length_of_run", "-1 m"),)))
    assert caught.value.key == "section.ease_length"
    assert caught.value.message_args == {"name": "bump"}


# --- where a region goes, its table goes -------------------------------------------------------------------

TABLE = {"cut_slope": [{"station": 10.0, "value": "1:1.5"}, {"station": 400.0, "value": "1:2"}]}


async def with_a_table(wire: Wire) -> tuple[str, float, float, dict]:
    design_id, start, end = await line_design(wire)
    listed = (await wire.ok("section.list"))["sections"]
    ref = next(s["section_ref"] for s in listed if s["name"] == "heavy_rail_ballasted_single")
    region = {"station_from": start, "station_to": end, "section_ref": ref, "parameter_profiles": TABLE}
    held = (await wire.ok("section.assign", {"design_id": design_id, "regions": [region]}))["regions"][0]
    return design_id, start, end, held


async def regions_of(wire: Wire, design_id: str) -> list[dict]:
    return (await wire.ok("design.get", {"design_id": design_id}))["section_regions"]


async def test_the_table_travels_over_the_wire_the_history_and_the_file(tmp_path):
    wire = Wire()
    design_id, _start, _end, held = await with_a_table(wire)
    assert held["parameter_profiles"] == TABLE and held["parameter_overrides"] == {}
    plain = {**held, "parameter_profiles": {}}
    await wire.ok("section.assign", {"design_id": design_id, "regions": [plain]})
    assert (await regions_of(wire, design_id))[0]["parameter_profiles"] == {}
    await wire.ok("history.undo")
    assert (await regions_of(wire, design_id))[0]["parameter_profiles"] == TABLE
    path = tmp_path / "along.coypub"
    await wire.ok("project.save", {"path": str(path)})
    opened = Wire()
    await opened.ok("project.open", {"path": str(path)})
    assert await regions_of(opened, design_id) == [held]


async def test_the_server_refuses_a_table_with_the_sentences_key():
    wire = Wire()
    design_id, _start, _end, held = await with_a_table(wire)
    bad = {**held, "parameter_profiles": {"cut_slope": [{"station": 0.0, "value": "1 m"}]}}
    reply, _blobs, _events = await wire.call("section.assign", {"design_id": design_id, "regions": [bad]})
    assert reply.error.code == "E_BAD_PARAMS" and reply.error.key == "section.profile_dimension"
    assert reply.error.args["name"] == "cut_slope"
    assert await regions_of(wire, design_id) == [held]


def test_a_row_without_a_table_is_the_row_it_was():
    record = design_codec.RegionRecord(0.0, 10.0, "a" * 64)
    row = design_codec.region_to_builtin(record)
    assert "parameter_profiles" not in row
    assert design_codec.region_from_builtin(row, 0) == record
    held = replace(record, profiles=(("half", ((0.0, "1 m"), (5.0, "2 m"))),))
    row = design_codec.region_to_builtin(held)
    assert row["parameter_profiles"] == {"half": [[0.0, "1 m"], [5.0, "2 m"]]}
    assert design_codec.region_from_builtin(row, 0) == held
    for wrong in ({}, {"half": []}, {"half": [[0.0]]}, {"half": [[0.0, 1.0]]}, []):
        with pytest.raises(design_codec.DesignCodecError):
            design_codec.region_from_builtin({**row, "parameter_profiles": wrong}, 0)


@pytest.mark.parametrize(
    ("before", "after", "stations"),
    [
        ((100.0, 300.0), (100.0, 350.0), (50.0, 200.0, 450.0)),  # longer: what lies beyond moves out
        ((100.0, 390.0), (100.0, 190.0), (50.0, 200.0)),  # shorter: the point the span no longer holds goes
        ((400.0, 500.0), (400.0, 480.0), (50.0, 200.0, 400.0)),  # behind the points: they stay
    ],
)
def test_the_points_follow_the_alignment(before, after, stations):
    from coypu_server.design_commands import SpanChange, follow_regions

    record = design_codec.RegionRecord(
        0.0, 1000.0, "a" * 64, profiles=(("half", ((50.0, "1 m"), (200.0, "2 m"), (400.0, "3 m"))),)
    )
    change = SpanChange("a", before, after, after[1] - before[1])
    end = 1000.0 + after[1] - before[1]
    (kept,) = follow_regions((record,), change, 0.0, end)
    assert [s for s, _value in kept.profiles[0][1]] == pytest.approx(stations)


def test_an_expression_in_bulk_refuses_what_one_refuses():
    """A division by nothing at one station is said, not carried as an infinity."""
    from coypu_design.sections.rows import Rows, evaluate_rows
    from coypu_params import ExpressionError

    rows = Rows(np.array([1.0, 0.0]), DIMENSIONLESS)
    with pytest.raises(ExpressionError):
        evaluate_rows(compile_expr("1 / a"), {"a": rows})
    guarded = evaluate_rows(compile_expr("if a > 0 then 1 / a else 7"), {"a": rows})
    assert guarded.value.tolist() == [1.0, 7.0]
    for text in ("sqrt(a + 2) * 3 - abs(a - 1)", "clamp(a, 0.2, 0.7)", "lerp(3, 8, a)", "min(a, 0.5) / 3"):
        many = evaluate_rows(compile_expr(text), {"a": rows})
        one = [compile_expr(text).evaluate({"a": Quantity(v, DIMENSIONLESS)}).value for v in (1.0, 0.0)]
        assert many.value.tolist() == one


def test_the_slabs_polygon_is_the_one_drawn_here():
    """The area the volumes above rest on, from the section's points by plane geometry."""
    section = section_at(on_a_line(), 10.0)
    (shape,) = polygons(load(SLAB), section).values()
    assert area_of(shape) == pytest.approx(2.0, abs=1e-12)
