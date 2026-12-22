"""The `areas` and `quantities` members of section/1 (T-211 Part A, contract 4, acceptance criterion 4)."""

from __future__ import annotations

import dataclasses
import hashlib
import math

import numpy as np
import pytest

from coypu_design.earthworks import FLAG_STRUCTURE
from coypu_design.message_keys import MESSAGES
from coypu_design.quantities.measures_track import slots
from coypu_design.sections import surfaces
from coypu_design.sections.evaluate import CorridorDesign
from coypu_design.sections.schema import SectionDefinitionError, quantities_of
from coypu_design.sections.surfaces import _codes_of, _quads, region_surface_areas, surface_codes
from coypu_design.sections.sweep import sweep
from coypu_kernel.messages import MessageError
from coypu_params.units import DIMENSIONLESS, LENGTH
from quantity_support import SLAB_SECTION
from test_sections import BUILT_IN, LOADER, PHASE_ONE, builtin, catalogue_text, straight, whole


def flat_ground(e, n):
    return np.full(len(e), 190.0), np.zeros(len(e), dtype=np.int16)


def bindings_for(name: str) -> dict:
    return {"bindings": {"other_track": "t2"}} if name.endswith("double") else {}


def sweep_builtin(section, name: str):
    alignment = straight(1000.0, 200.0)
    other = straight(1000.0, 200.0)
    region = whole(alignment, section, **bindings_for(name))
    targets = {"t2": other} if name.endswith("double") else {}
    design = CorridorDesign(alignment, (region,), targets=targets, heights=flat_ground)
    return sweep(design, spacing_m=5.0)


def assert_same_corridor(left, right):
    assert left.volumes.cut_m3 == right.volumes.cut_m3
    assert left.volumes.fill_m3 == right.volumes.fill_m3
    assert left.volumes.topsoil_m3 == right.volumes.topsoil_m3
    assert np.array_equal(
        np.array([s.station for s in left.sections]), np.array([s.station for s in right.sections])
    )
    for a, b in zip(left.sections, right.sections, strict=True):
        assert np.array_equal(a.offset, b.offset, equal_nan=True)
        assert np.array_equal(a.height, b.height, equal_nan=True)
        assert a.cut_area == b.cut_area
        assert a.fill_area == b.fill_area
        assert a.topsoil_area == b.topsoil_area
        assert a.flags == b.flags


@pytest.mark.parametrize("name", BUILT_IN)
def test_a_built_in_section_loads_with_its_areas_and_quantities(name):
    section = builtin(name)
    assert section.areas, name
    assert section.quantities, name
    for area in section.areas:
        assert len(area.points) >= 3


@pytest.mark.parametrize("name", BUILT_IN)
def test_a_built_in_section_sweeps_to_the_same_volumes_and_arrays_without_its_members(name):
    """Acceptance criterion 4 (the members change nothing that is swept): the section with its areas and
    quantities sweeps bit for bit as the same section without them."""
    section = builtin(name)
    bare = dataclasses.replace(section, areas=(), quantities=())
    assert_same_corridor(sweep_builtin(section, name), sweep_builtin(bare, name))


def test_a_file_without_either_member_loads_with_none_and_hashes_its_bytes():
    section = LOADER.load(PHASE_ONE, source="phase_one.yaml")
    assert section.areas == ()
    assert section.quantities == ()
    assert section.sha256 == hashlib.sha256(PHASE_ONE.encode("utf-8")).hexdigest()


def test_the_catalogue_text_of_a_built_in_is_what_the_section_hashes():
    text = catalogue_text("heavy_rail_ballasted_single")
    assert builtin("heavy_rail_ballasted_single").sha256 == hashlib.sha256(text.encode("utf-8")).hexdigest()


def test_an_area_of_fewer_than_three_points_is_refused_with_its_key():
    text = SLAB_SECTION.replace(
        "points: [ballast_shoulder, ballast_toe, ballast_toe, ballast_shoulder]",
        "points: [ballast_shoulder, ballast_toe]",
    )
    with pytest.raises(SectionDefinitionError) as caught:
        LOADER.load(text, source="slab.yaml")
    assert caught.value.key == "section.area_points"
    assert caught.value.key in MESSAGES


def test_an_area_naming_a_code_the_section_lacks_is_refused_with_its_key():
    text = SLAB_SECTION.replace(
        "points: [ballast_shoulder, ballast_toe, ballast_toe, ballast_shoulder]",
        "points: [ballast_shoulder, ballast_toe, ballast_toe, ballast_missing]",
    )
    with pytest.raises(SectionDefinitionError) as caught:
        LOADER.load(text, source="slab.yaml")
    assert caught.value.key == "section.area_points"
    assert caught.value.message_args["code"] == "ballast_missing"


def test_an_area_naming_a_code_more_times_than_the_section_holds_it_is_refused():
    text = SLAB_SECTION.replace(
        "points: [ballast_shoulder, ballast_toe, ballast_toe, ballast_shoulder]",
        "points: [ballast_shoulder, ballast_toe, ballast_toe, ballast_toe]",
    )
    with pytest.raises(SectionDefinitionError) as caught:
        LOADER.load(text, source="slab.yaml")
    assert caught.value.key == "section.area_points"


def test_a_quantity_of_a_dimension_that_is_no_record_dimension_is_refused_with_its_key():
    text = SLAB_SECTION.replace("  sleepers: length / 0.6 m", "  sleepers: length / 1 s")
    with pytest.raises(SectionDefinitionError) as caught:
        LOADER.load(text, source="slab.yaml")
    assert caught.value.key == "section.quantity_unit"
    assert caught.value.message_args["name"] == "sleepers"


def test_quantities_are_evaluated_per_region_with_the_length_in_scope_and_their_dimensions():
    section = LOADER.load(SLAB_SECTION, source="slab.yaml")
    values = quantities_of(section, {}, 1000.0)
    assert set(values) == {"rail_length", "sleepers"}
    assert values["rail_length"].value == pytest.approx(2000.0, rel=1e-12)
    assert values["rail_length"].dimension == LENGTH
    assert values["sleepers"].value == pytest.approx(1000.0 / 0.6, rel=1e-12)
    assert values["sleepers"].dimension == DIMENSIONLESS


def test_a_section_without_quantities_has_none():
    section = LOADER.load(PHASE_ONE, source="phase_one.yaml")
    assert quantities_of(section, {}, 1000.0) == {}


def test_a_quantity_with_no_number_under_an_override_is_refused_with_its_key():
    text = """\
schema: coypu/section/1
name: ratio
mode: heavy_rail
parameters:
  half_width: 3 m
components:
  - id: formation
    side: both
    plane: level
    points:
      - {dx: 0 m, dy: 0 m}
      - {code: formation_edge, dx: half_width, dy: 0 m}
    links:
      - {from: 0, to: 1, code: formation}
quantities:
  ratio: 1 m / half_width
daylight:
  from: formation_edge
  max_reach_m: 60
  sample_spacing_m: 0.5
  topsoil_depth: 0.2 m
  cut: {slope: "1:1.5"}
  fill: {slope: "1:1.5"}
"""
    section = LOADER.load(text, source="ratio.yaml")
    assert quantities_of(section, {}, 1000.0)["ratio"].value == pytest.approx(1.0 / 3.0, rel=1e-12)
    with pytest.raises(MessageError) as caught:
        quantities_of(section, {"half_width": "0 m"}, 1000.0)
    assert caught.value.key == "section.quantity_value"


def test_a_formation_surface_area_is_its_width_times_its_length():
    """A level formation of half-width 3 m over 1 000 m on flat ground: its surface is 6 m wide along
    the track, so its area is 6 000 m2."""
    text = """\
schema: coypu/section/1
name: formation_only
mode: heavy_rail
parameters:
  half_width: 3 m
  depth: 1 m
components:
  - id: formation
    side: both
    plane: level
    points:
      - {dx: 0 m, dy: -depth}
      - {code: formation_edge, dx: half_width, dy: -depth}
    links:
      - {from: 0, to: 1, code: formation}
daylight:
  from: formation_edge
  max_reach_m: 60
  sample_spacing_m: 0.5
  topsoil_depth: 0.2 m
  cut: {slope: "1:1.5"}
  fill: {slope: "1:1.5"}
"""
    section = LOADER.load(text, source="formation.yaml")
    alignment = straight(1000.0, 200.0)
    design = CorridorDesign(alignment, (whole(alignment, section),), heights=flat_ground)
    corridor = sweep(design, spacing_m=10.0)
    areas = region_surface_areas(corridor.sections)
    assert areas[(0, "formation")] == pytest.approx(6000.0, rel=1e-9)


def test_the_area_points_are_taken_in_order_and_each_code_occurrence_takes_the_next_point_of_that_code():
    codes = ("shoulder", "toe", "shoulder", "toe")
    assert slots(codes, ("shoulder", "toe", "toe", "shoulder"), "ballast") == [0, 1, 3, 2]


def test_slots_refuses_an_area_that_names_a_code_more_often_than_the_section_holds_it():
    codes = ("shoulder", "toe")
    with pytest.raises(MessageError) as caught:
        slots(codes, ("shoulder", "shoulder"), "ballast")
    assert caught.value.key == "section.area_points"


def per_quad_surface_areas(sections) -> dict:
    """The per-quad reference of `region_surface_areas` (T-211 A, before F163's vectorisation): every join and
    every surface cut quad by quad, each join's area summed with `math.fsum`."""
    parts: dict = {}
    codes = surface_codes(sections)
    for i in range(len(sections) - 1):
        a, b = sections[i], sections[i + 1]
        if a.region != b.region or not b.station > a.station:
            continue
        if (a.flags | b.flags) & FLAG_STRUCTURE:
            continue
        for code in codes:
            quads, _offsets = _quads(a, b, _codes_of(code))
            if len(quads) == 0:
                continue
            first = np.linalg.norm(np.cross(quads[:, 1] - quads[:, 0], quads[:, 2] - quads[:, 0]), axis=1)
            second = np.linalg.norm(np.cross(quads[:, 2] - quads[:, 0], quads[:, 3] - quads[:, 0]), axis=1)
            parts.setdefault((a.region, code), []).append(float(math.fsum(0.5 * (first + second))))
    return {key: math.fsum(values) for key, values in parts.items()}


@pytest.mark.parametrize("name", BUILT_IN)
def test_the_vectorised_surface_areas_match_the_per_quad_reference(name):
    """F163: the vectorised areas give the same surfaces, and the same values to 1e-9 relative, as the
    per-quad computation they replace. A surface with no triangle has no key in either."""
    sections = sweep_builtin(builtin(name), name).sections
    vectorised = region_surface_areas(sections)
    reference = per_quad_surface_areas(sections)
    assert vectorised.keys() == reference.keys()
    assert reference
    for key, value in reference.items():
        assert vectorised[key] == pytest.approx(value, rel=1e-9), key


def test_a_surface_with_no_triangle_has_no_key_and_one_section_alone_has_no_surface():
    section = LOADER.load(SLAB_SECTION, source="slab.yaml")
    alignment = straight(1000.0, 200.0)
    design = CorridorDesign(alignment, (whole(alignment, section),), heights=flat_ground)
    sections = list(sweep(design, spacing_m=10.0).sections)
    areas = region_surface_areas(sections)
    assert set(areas) == {(0, "slope"), (0, "top")}
    assert region_surface_areas(sections[:1]) == {}


def test_the_surface_areas_reach_a_checkpoint_at_least_every_checkpoint_joins_sections(monkeypatch):
    """T-267 (F381): the world points of every section were the longest stretch of a quantity run without a
    checkpoint, so one also comes every `CHECKPOINT_JOINS` sections there. The areas are unchanged."""
    section = LOADER.load(SLAB_SECTION, source="slab.yaml")
    alignment = straight(3000.0, 200.0)
    design = CorridorDesign(alignment, (whole(alignment, section),), heights=flat_ground)
    sections = list(sweep(design, spacing_m=10.0).sections)
    assert len(sections) > surfaces.CHECKPOINT_JOINS
    original = surfaces._world
    worlds = [0]

    def counted(*args, **kwargs):
        worlds[-1] += 1
        return original(*args, **kwargs)

    monkeypatch.setattr(surfaces, "_world", counted)
    areas = region_surface_areas(sections, checkpoint=lambda: worlds.append(0))
    assert len(worlds) > 2
    assert max(worlds) <= surfaces.CHECKPOINT_JOINS, worlds
    assert areas == region_surface_areas(sections)
