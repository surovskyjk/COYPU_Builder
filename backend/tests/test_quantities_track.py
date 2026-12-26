"""The measures of tracks and corridors (T-211 Part A, contract 2, acceptance criterion 2)."""

from __future__ import annotations

import math
from dataclasses import dataclass, replace

import numpy as np
import pytest

from coypu_design.earthworks import FLAG_NO_GROUND, FLAG_STRUCTURE
from coypu_design.quantities.engine import compute
from coypu_design.quantities.measures_track import layer_volume, polygon_areas
from coypu_design.sections.volumes import average_end_area
from quantity_support import SLAB_LENGTH_M, SLAB_TRACK, build_kralupy, slab_view

POINTS = ("ballast_shoulder", "ballast_toe", "ballast_toe", "ballast_shoulder")
CODES = ("ballast_shoulder", "ballast_toe", "ballast_toe", "ballast_shoulder")


@dataclass(frozen=True)
class Slice:
    """A stand-in for one cross-section: the fields the layer measure reads."""

    station: float
    flags: int
    code: tuple[str, ...]
    offset: np.ndarray
    height: np.ndarray
    bends: tuple[float, float] = (0.0, 0.0)


def rectangle(station: float, flags: int = 0) -> Slice:
    """A 2 m wide, 0.5 m deep rectangle at `station`, with the layer's four points in the area's order."""
    return Slice(
        station=station,
        flags=flags,
        code=CODES,
        offset=np.array([-1.0, -1.0, 1.0, 1.0]),
        height=np.array([0.0, -0.5, -0.5, 0.0]),
    )


def by_code(records, code):
    return [record for record in records if record.code == code]


def test_track_length_is_the_station_range_of_the_track():
    records = compute(slab_view(), "v1", measures=("track",)).records
    assert len(records) == 1
    record = records[0]
    assert record.code == "track.length"
    assert record.dimension == "length"
    assert record.value == pytest.approx(SLAB_LENGTH_M, rel=1e-12)
    assert (record.track_id, record.s_from, record.s_to) == (SLAB_TRACK, 0.0, SLAB_LENGTH_M)
    assert record.mode == "heavy_rail"
    assert record.source == "track.length"
    assert record.facts["kind"] == "alignment_design"


def test_the_earthworks_are_the_corridor_volumes_of_the_region_to_1e_9():
    view = slab_view()
    result = compute(view, "v1", measures=("corridor",))
    region = view.corridor(SLAB_TRACK).corridor.volumes.regions[0]
    expected = {
        "earthworks.cut": region.cut_m3,
        "earthworks.fill": region.fill_m3,
        "earthworks.topsoil": region.topsoil_m3,
    }
    for code, value in expected.items():
        (record,) = by_code(result.records, code)
        assert record.value == pytest.approx(value, rel=1e-9, abs=1e-9)
        assert record.source == "corridor.volume"
        assert (record.s_from, record.s_to) == (0.0, SLAB_LENGTH_M)


def test_a_two_by_half_metre_ballast_area_on_a_thousand_metres_is_a_thousand_cubic_metres():
    """Acceptance criterion 2: a synthetic 2 m x 0.5 m ballast area on a 1 000 m straight gives
    `layer.ballast.volume` = 1 000 m3 to 1e-9."""
    result = compute(slab_view(), "v1", measures=("corridor",))
    (record,) = by_code(result.records, "layer.ballast.volume")
    assert record.value == pytest.approx(1000.0, rel=1e-9)
    assert record.dimension == "volume"
    assert record.source.endswith(".area.ballast")
    assert (record.track_id, record.s_from, record.s_to) == (SLAB_TRACK, 0.0, SLAB_LENGTH_M)


def test_a_section_quantity_is_per_region_with_the_region_length_in_scope():
    view = slab_view()
    result = compute(view, "v1", measures=("corridor",))
    section = view.corridor(SLAB_TRACK).design.regions[0].section
    (rail,) = by_code(result.records, "section.rail_length")
    (sleepers,) = by_code(result.records, "section.sleepers")
    assert rail.value == pytest.approx(2.0 * SLAB_LENGTH_M, rel=1e-12)
    assert rail.dimension == "length"
    assert rail.source == f"section:{section.sha256}.rail_length"
    assert sleepers.value == math.ceil(SLAB_LENGTH_M / 0.6)
    assert sleepers.dimension == "count"
    assert sleepers.source == f"section:{section.sha256}.sleepers"


def test_the_surfaces_are_per_region_with_their_area_and_span():
    result = compute(slab_view(), "v1", measures=("corridor",))
    surfaces = [record for record in result.records if record.code.startswith("surface.")]
    assert surfaces
    for record in surfaces:
        assert record.dimension == "area"
        assert record.value > 0.0
        assert record.source == "corridor.surface"
        assert (record.s_from, record.s_to) == (0.0, SLAB_LENGTH_M)


def test_a_track_without_a_current_corridor_has_no_corridor_records():
    view = slab_view()
    view.corridor_facts = {}
    result = compute(view, "v1")
    assert {record.code for record in result.records} == {"track.length"}
    assert result.section_hashes == ()


def test_the_section_hashes_of_a_run_are_the_sections_its_corridors_read():
    view = slab_view()
    result = compute(view, "v1")
    expected = view.corridor(SLAB_TRACK).design.regions[0].section.sha256
    assert result.section_hashes == (expected,)


def test_a_structure_span_is_never_in_a_layer_volume():
    """Mutant A: a structure span counted in `layer.*` volumes. The pairs that reach the structured
    section are skipped, so only the first pair counts: 1 m3."""
    sections = [
        rectangle(0.0),
        rectangle(1.0),
        rectangle(2.0, FLAG_STRUCTURE),
        rectangle(3.0),
    ]
    assert layer_volume(sections, POINTS, "ballast") == pytest.approx(1.0, rel=1e-12)


def test_a_layer_volume_needs_no_ground():
    """A layer lies on the formation: where the ground is not known it is as thick as elsewhere (T-322)."""
    sections = [rectangle(0.0), rectangle(1.0, FLAG_NO_GROUND), rectangle(2.0)]
    assert layer_volume(sections, POINTS, "ballast") == pytest.approx(2.0, rel=1e-12)


def test_a_polygon_that_is_not_known_ends_a_layer_volume():
    lost = replace(rectangle(1.0), offset=np.full(4, np.nan))
    sections = [rectangle(0.0), lost, rectangle(2.0), rectangle(3.0)]
    assert layer_volume(sections, POINTS, "ballast") == pytest.approx(1.0, rel=1e-12)


def test_a_layer_volume_of_constant_areas_is_the_area_times_the_length():
    sections = [rectangle(float(s)) for s in (0.0, 0.5, 2.0, 4.0)]
    areas = polygon_areas(sections, POINTS, "ballast")
    assert np.allclose(areas, 1.0)
    assert layer_volume(sections, POINTS, "ballast") == pytest.approx(4.0, rel=1e-12)
    assert average_end_area(
        np.array([0.0, 4.0]), np.array([1.0, 1.0]), np.array([True, True])
    ) == pytest.approx(4.0, rel=1e-12)


@pytest.fixture(scope="module")
def kralupy(tmp_path_factory):
    model = build_kralupy(tmp_path_factory.mktemp("kralupy_track"))
    try:
        yield model
    finally:
        model.close()


def test_the_kralupy_earthworks_are_the_corridor_volumes_of_each_region(kralupy):
    """Acceptance criterion 2 on Kralupy: on the design and on its parallel track, the earthworks of each
    section region equal that corridor's volumes of the region to 1e-9 relative."""
    view = kralupy.view()
    result = compute(view, kralupy.project.active_variant_id(), measures=("corridor",))
    design_volumes = view.corridor(kralupy.design_id).corridor.volumes.regions
    assert len(design_volumes) == 2
    for track_id in (kralupy.design_id, kralupy.parallel_id):
        volumes = view.corridor(track_id).corridor.volumes.regions
        assert volumes
        for index, region in enumerate(volumes):
            for code, value in (
                ("earthworks.cut", region.cut_m3),
                ("earthworks.fill", region.fill_m3),
                ("earthworks.topsoil", region.topsoil_m3),
            ):
                (record,) = [
                    item
                    for item in by_code(result.records, code)
                    if item.track_id == track_id
                    and (item.s_from, item.s_to) == (region.station_from, region.station_to)
                ]
                assert record.value == pytest.approx(value, rel=1e-9, abs=1e-9), (track_id, index, code)


def test_the_kralupy_layers_follow_the_section_areas_of_their_regions(kralupy):
    result = compute(kralupy.view(), kralupy.project.active_variant_id(), measures=("corridor",))
    single = [
        item for item in by_code(result.records, "layer.ballast.volume") if item.track_id == kralupy.design_id
    ]
    double = [
        item
        for item in by_code(result.records, "layer.ballast_2.volume")
        if item.track_id == kralupy.design_id
    ]
    parallel = [
        item
        for item in by_code(result.records, "layer.ballast.volume")
        if item.track_id == kralupy.parallel_id
    ]
    assert sorted((record.s_from, record.s_to) for record in single) == [
        (1000.0, 9000.0),
        (9000.0, 17000.0),
    ]
    assert [(record.s_from, record.s_to) for record in double] == [(9000.0, 17000.0)]
    assert len(parallel) == 1
    for record in single + double + parallel:
        assert record.value > 0.0
