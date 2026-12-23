"""T-279: the sleeper, fastening and rail types a section chooses, and the ranges of a track made from them.

The types and sizes come from a section's parameters, a track with no section takes its mode's default, one
rule places the sleepers across a change of spacing, and every consumer (the wire, the rails' mesh, the IFC
export's boxes and the quantities) reads the same ranges.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from coypu_design.quantities.engine import compute
from coypu_design.sections.schema import SectionError, resolve
from coypu_design.track import SLEEPER_DROP_M, SleeperRun, default_range, lay_out, run_stations, track_ranges
from coypu_design.track.types import (
    FASTENING_TYPES,
    RAIL_PROFILES,
    SLEEPER_TYPES,
    TYPE_VALUES,
    named_types,
    type_name,
    type_options,
)
from coypu_design.wbs.match import matches, parse_match
from coypu_io_mesh.profiles import rail_centre_m, typed_rail_profile
from coypu_io_mesh.track import bake_track_mesh, track_mesh_layout
from coypu_kernel.geometry.alignment import Alignment
from coypu_params import DefinitionError
from coypu_server import sections as corridor_sections
from quantity_support import SLAB_SECTION, slab_view
from test_document_edits import Wire
from test_sections import line_design

GOLDEN = Path(__file__).resolve().parents[2] / "shared" / "golden" / "sleepers.json"
RANGE_CASES = json.loads(GOLDEN.read_text(encoding="utf-8"))["range_cases"]
SECTION = """\
# A synthetic test section; its numbers are round and taken from nothing.
schema: coypu/section/1
name: typed_track
mode: heavy_rail
parameters:
  half_width: 3 m
  depth: 0.8 m
{types}
components:
  - id: formation
    side: both
    plane: level
    points:
      - {{dx: 0 m, dy: -depth}}
      - {{code: edge, dx: half_width, dy: -depth}}
    links:
      - {{from: 0, to: 1, code: formation}}
daylight:
  from: edge
  max_reach_m: 40
  cut:
    slope: "1:1.5"
  fill:
    slope: "1:1.5"
"""


def typed(*lines: str) -> str:
    return SECTION.format(types="\n".join(f"  {line}" for line in lines))


def load(*lines: str):
    return corridor_sections.loader().load(typed(*lines), source="typed_track.yaml")


# --- the names ----------------------------------------------------------------------------------------------


def test_every_type_name_has_its_own_number_and_reads_back_in_its_own_parameter_only():
    named = [*SLEEPER_TYPES, *FASTENING_TYPES, *RAIL_PROFILES]
    assert len(set(TYPE_VALUES.values())) == len(TYPE_VALUES) == len(set(named))
    for parameter, table in (
        ("sleeper_type", SLEEPER_TYPES),
        ("fastening_type", FASTENING_TYPES),
        ("rail_profile", RAIL_PROFILES),
    ):
        assert set(type_options(parameter)) == set(table)
        for name in table:
            assert type_name(parameter, TYPE_VALUES[name]) == name
    assert type_name("fastening_type", TYPE_VALUES["timber"]) is None
    assert type_name("rail_profile", TYPE_VALUES["none"]) is None


def test_a_section_names_its_types_as_plain_parameters():
    section = load("sleeper_type: timber", "fastening_type: rigid_plate", "rail_profile: rail_medium")
    assert named_types(resolve(section, {}).parameters) == ("timber", "rigid_plate", "rail_medium")
    changed = resolve(section, {"sleeper_type": "steel_y"}).parameters
    assert named_types(changed) == ("steel_y", "rigid_plate", "rail_medium")


@pytest.mark.parametrize("line", ["sleeper_type: elastic_clip", "rail_profile: none", 'fastening_type: "7"'])
def test_a_section_file_with_a_type_of_another_kind_is_refused_at_its_line(line):
    with pytest.raises(DefinitionError) as caught:
        load(line)
    assert "takes one of these names" in str(caught.value)
    assert ":8:" in str(caught.value) or "line 8" in str(caught.value)


def test_an_override_with_a_type_of_another_kind_is_refused():
    section = load("sleeper_type: timber")
    with pytest.raises(SectionError, match="takes one of these names: concrete_mono"):
        resolve(section, {"sleeper_type": "rail_heavy"})


# --- the ranges ---------------------------------------------------------------------------------------------


def test_a_track_with_no_section_is_one_default_range_with_the_box_it_had():
    (rail,) = track_ranges(100.0, 900.0, "heavy_rail")
    assert (rail.station_from, rail.station_to, rail.grid_start) == (100.0, 900.0, 100.0)
    assert (rail.sleeper_type, rail.fastening_type, rail.rail_profile) == (
        "concrete_mono",
        "tension_clamp",
        "rail_heavy",
    )
    assert not rail.explicit and rail.sleeper_drop_m == SLEEPER_DROP_M
    (tram,) = track_ranges(0.0, 10.0, "light_rail_tram")
    assert tram.sleeper_type == "concrete_twin"


def test_the_ranges_follow_the_regions_and_fill_the_gaps_with_the_default():
    timber = {"sleeper_type": TYPE_VALUES["timber"], "sleeper_spacing": 0.7}
    ranges = track_ranges(
        0.0, 400.0, "heavy_rail", [(50.0, 100.0, timber), (100.0, 200.0, timber), (300.0, 500.0, {})]
    )
    assert [(r.station_from, r.station_to, r.sleeper_type) for r in ranges] == [
        (0.0, 50.0, "concrete_mono"),
        (50.0, 200.0, "timber"),
        (200.0, 400.0, "concrete_mono"),
    ]
    assert ranges[1].sleeper_height_m == SLEEPER_TYPES["timber"].height_m and ranges[1].spacing_m == 0.7


def test_a_section_with_no_sleepers_has_no_fastening_unless_it_names_one():
    (slab,) = track_ranges(0.0, 10.0, "light_rail_tram", [(0.0, 10.0, {"sleeper_type": 0.0})])
    assert (slab.has_sleepers, slab.fastening_type) == (False, "none")


# --- the sleepers over a change of range --------------------------------------------------------------------


@pytest.mark.parametrize("case", RANGE_CASES, ids=[case["name"] for case in RANGE_CASES])
def test_the_runs_of_each_golden_case_have_the_golden_stations(case):
    entries = case["ranges"]
    runs = lay_out([SleeperRun(r["station_from"], r["station_to"], r["spacing_m"]) for r in entries])
    for run, entry in zip(runs, entries, strict=True):
        assert run.grid_start == pytest.approx(entry["grid_start"], abs=1e-9)
        got = run_stations(run, run is runs[-1], case["excluded"])
        assert np.allclose(got, entry["stations"], rtol=0.0, atol=1e-9) and len(got) == len(entry["stations"])


@pytest.mark.parametrize("cut", [20.1, 20.4, 20.7])
@pytest.mark.parametrize("after", [0.5, 0.6, 0.75])
def test_a_change_of_range_leaves_no_double_and_no_missing_sleeper(cut, after):
    runs = lay_out([SleeperRun(0.0, cut, 0.6), SleeperRun(cut, 60.0, after)])
    before, behind = (run_stations(run, run is runs[-1], ()) for run in runs)
    step = float(behind[0] - before[-1])
    assert step == pytest.approx(0.6, abs=1e-9)
    assert np.diff(behind) == pytest.approx(after)
    assert 60.0 - behind[-1] < after


# --- the rails ----------------------------------------------------------------------------------------------


@pytest.mark.parametrize("kind", sorted(RAIL_PROFILES))
def test_a_rail_keeps_the_gauge_and_the_track_plane_whatever_its_profile(kind):
    size = RAIL_PROFILES[kind]
    left, right = typed_rail_profile(1435.0, kind, size.height_m, size.head_width_m, size.foot_width_m)
    centre = rail_centre_m(1435.0, size.head_width_m)
    for profile, side in ((left, 1.0), (right, -1.0)):
        points = profile.points
        assert points[:, 1].max() == 0.0 and points[:, 1].min() == pytest.approx(-size.height_m)
        assert points[:2, 1] == pytest.approx([0.0, 0.0])  # the running surface comes first
        assert np.mean(points[:2, 0]) == pytest.approx(side * centre)
        x, y = points.T
        assert np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y) > 0.0  # counter-clockwise
    # the running heads' inner edges are one gauge apart
    head = [profile.points[:, 0] for profile in (left, right)]
    inner = centre - size.head_width_m / 2.0
    assert np.any(np.isclose(head[0], inner)) and np.any(np.isclose(head[1], -inner))
    assert 2.0 * inner == pytest.approx(1.435)


def _straight() -> Alignment:
    from test_track_mesh_chunks import clothoid_alignment

    return clothoid_alignment()


def test_each_side_of_a_change_of_rail_is_swept_with_its_own_profile():
    alignment = _straight()
    start, end = alignment.station_start, alignment.station_end
    middle = start + 130.0
    light = {"rail_profile": TYPE_VALUES["rail_light"]}
    ranges = track_ranges(start, end, "heavy_rail", [(middle, end, light)])
    layout = track_mesh_layout(alignment, ranges=ranges)
    assert [(span.station_from, span.station_to) for span in layout.spans] == [(start, middle), (middle, end)]
    plain = track_mesh_layout(alignment, ranges=[default_range(start, end, "heavy_rail")])
    assert len(layout.tubes(0, "rail_left")) == 2 and len(plain.tubes(0, "rail_left")) == 1
    for chunk in bake_track_mesh(alignment, ranges=ranges):
        counts = {
            name: (vertices, indices) for name, vertices, indices in layout.surface_counts(chunk.chunk_index)
        }
        assert counts[chunk.surface] == (len(chunk.vertices), len(chunk.indices))


# --- the wire -----------------------------------------------------------------------------------------------


HEAVY = "heavy_rail_ballasted_single"


async def test_the_wire_lists_the_ranges_of_the_designs_sections():
    wire = Wire()
    design_id, start, end = await line_design(wire)
    params = {"alignment_id": design_id, "metadata_only": True}
    (plain,) = (await wire.ok("alignment.track_mesh", params))["ranges"]
    assert (plain["station_from"], plain["station_to"]) == (start, end)
    assert plain["rail_centre_m"] == pytest.approx((1.435 + 0.072) / 2.0)
    before = (await wire.ok("alignment.track_mesh", {"alignment_id": design_id, "chunk_index": 0}))["chunks"]

    middle = start + 100.3
    sections = await wire.ok("section.list", {})
    ref = next(s["section_ref"] for s in sections["sections"] if s["name"] == HEAVY)
    regions = [
        {"station_from": start, "station_to": middle, "section_ref": ref},
        {
            "station_from": middle,
            "station_to": end,
            "section_ref": ref,
            "parameter_overrides": {
                "sleeper_type": "timber",
                "sleeper_spacing": "0.7 m",
                "rail_profile": "rail_light",
            },
        },
    ]
    await wire.ok("section.assign", {"design_id": design_id, "regions": regions})
    first, second = (await wire.ok("alignment.track_mesh", params))["ranges"]
    assert (first["sleeper_type"], first["station_to"]) == ("concrete_mono", middle)
    assert (second["sleeper_type"], second["spacing_m"]) == ("timber", 0.7)
    assert second["rail_profile"] == "rail_light"
    assert second["grid_start"] == pytest.approx(start + 0.6 * np.ceil(100.3 / 0.6))
    after = (await wire.ok("alignment.track_mesh", {"alignment_id": design_id, "chunk_index": 0}))["chunks"]
    counts = [{c["surface"]: c["vertex_count"] for c in reply} for reply in (before, after)]
    assert counts[1]["rail_left"] > counts[0]["rail_left"]  # two tubes meet inside the chunk

    # an edit of the section reaches the ranges, and an undo takes it back
    await wire.ok("history.undo", {})
    (again,) = (await wire.ok("alignment.track_mesh", params))["ranges"]
    assert again == plain


# --- the quantities -----------------------------------------------------------------------------------------


def test_a_section_quantity_names_its_types_and_a_price_item_can_choose_by_them():
    text = SLAB_SECTION.replace("  depth: 0.5 m\n", "  depth: 0.5 m\n  sleeper_type: concrete_twin\n")
    records = compute(slab_view(text), "v1", measures=("corridor",)).records
    sleepers = next(record for record in records if record.code == "section.sleepers")
    assert sleepers.facts["track_types"] == ("concrete_twin",)
    plain = compute(slab_view(), "v1", measures=("corridor",)).records
    assert all("track_types" not in record.facts for record in plain)
    facts = {**sleepers.facts, "quantity": sleepers.code}
    assert matches(parse_match({"quantity": "section.sleepers", "track_type": "concrete_*"}), facts)
    assert not matches(parse_match({"quantity": "section.sleepers", "track_type": "timber"}), facts)
    assert not matches(parse_match({"track_type": "concrete_mono"}), {"quantity": "track.length"})
