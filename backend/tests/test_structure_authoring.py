"""T-257 through the protocol: placing with parameters, editing a placed bridge, importing a structure
family, region overrides reaching the section, and the new structures on plan and section sheets.

The design is a synthetic straight east-going line of 2 000 m, level at the rail's 200 m, with the built-in
single-track section over all of it, on an analytic ground: a level 190 m (a fill of 9.2 m under the
formation edge at 3 m, 199.2 m) or a level 215 m (a cut). The references are the same corridor without the
structure, the closed form of equal spans, and the slope a region override gives.
"""

from __future__ import annotations

import math

import numpy as np

from coypu_server import drawing_context
from test_corridor_sweep import Ground, use_ground
from test_document_edits import Wire

E0, N0 = -740000.0, -1040000.0
LENGTH = 2000.0
RAIL = 200.0
FILL_GROUND = 190.0
CUT_GROUND = 215.0
SPAN_TOL = 1e-9
EXACT = 1e-9
SYNTHETIC_FAMILY = """# A made-up structure family for a test: round values, from no standard or rule book.
schema: coypu/structure/1
name: noise_wall_2m_example
description: A lower noise wall, made up for a test.
kind: wall
form: noise
modes:
  - heavy_rail
parameters:
  side: 1
  offset_m: 4.5
  height_m: 2
  thickness_m: 0.2
  post_spacing_m: 5
  post_width_m: 0.3
"""


def level(height: float):
    return lambda e, n: np.full(np.shape(e), height)


async def straight_with_corridor(wire: Wire, overrides: dict[str, str] | None = None) -> str:
    await wire.ok(
        "project.new", {"crs": "EPSG:5514", "base_point": {"easting": E0, "northing": N0, "height": RAIL}}
    )
    created = await wire.ok(
        "design.create",
        {
            "name": "Line",
            "pis": [{"e": E0, "n": N0, "radius": None}, {"e": E0 + LENGTH, "n": N0, "radius": None}],
            "vpis": [{"station": 0.0, "height": RAIL}, {"station": LENGTH, "height": RAIL}],
        },
    )
    design_id = created["design_id"]
    listed = (await wire.ok("section.list"))["sections"]
    single = next(s["section_ref"] for s in listed if s["name"] == "heavy_rail_ballasted_single")
    region = {
        "station_from": 0.0,
        "station_to": LENGTH,
        "section_ref": single,
        "parameter_overrides": overrides or {},
    }
    await wire.ok("section.assign", {"design_id": design_id, "regions": [region]})
    return design_id


def side_path(section: dict, mark: str) -> list[tuple[float, float]]:
    """One side's daylight path of a `corridor.section` reply, from its start point to its daylight point."""
    found = sorted(
        (int(key.rsplit(".", 1)[1]), k)
        for k, key in enumerate(section["key"])
        if key.startswith(f"daylight.{mark}.")
    )
    return [(section["offset"][k], section["height"][k]) for _j, k in found]


def shoelace(points) -> float:
    x, y = np.asarray(points, dtype=np.float64).T
    return 0.5 * abs(float(np.sum(x * np.roll(y, -1)) - np.sum(np.roll(x, -1) * y)))


async def build(wire: Wire, design_id: str) -> dict:
    await wire.ok("corridor.build", {"design_id": design_id, "spacing_m": 5.0, "uniform": True})
    return (await wire.ok("corridor.volumes", {"design_id": design_id}))["volumes"]


# --- contract 1: the families' parameters ------------------------------------------------------------------


async def test_the_families_carry_their_form_and_each_parameters_unit_range_and_default():
    wire = Wire()
    await straight_with_corridor(wire)
    families = {f["name"]: f for f in (await wire.ok("structure.list"))["families"]}
    noise = families["noise_wall_3m"]
    assert (noise["kind"], noise["form"], noise["source"]) == ("wall", "noise", "builtin")
    specs = {spec["name"]: spec for spec in noise["specs"]}
    assert specs["side"]["choices"] == [1.0, -1.0] and specs["side"]["default"] == 1.0
    assert (specs["height_m"]["unit"], specs["height_m"]["low"], specs["height_m"]["strict"]) == (
        "m",
        0.0,
        True,
    )
    assert families["cut_and_cover_box"]["form"] == "cut_and_cover"
    assert families["underpass_box_road"]["form"] == "underpass"
    assert families["tunnel_single_track"]["form"] == "bored"
    for family in families.values():
        assert [spec["name"] for spec in family["specs"]] == sorted(family["parameters"])


# --- criterion 1: a right-side wall placed with its side ---------------------------------------------------


async def test_a_right_side_wall_placed_with_side_minus_1_replaces_the_right_slope_only(monkeypatch):
    use_ground(monkeypatch, level(FILL_GROUND))
    wire = Wire()
    design_id = await straight_with_corridor(wire)
    plain = await build(wire, design_id)
    before = await wire.ok("corridor.section", {"design_id": design_id, "station": 1000.0})
    placed = await wire.ok(
        "structure.place",
        {
            "alignment_id": design_id,
            "s_from": 900.0,
            "s_to": 1100.0,
            "family": "retaining_wall_l",
            "parameters": {"side": -1.0},
        },
    )
    got = await wire.ok("structure.get", {"id": placed["structure_id"]})
    assert got["structure"]["parameters"] == {"side": -1.0}
    walled = await build(wire, design_id)
    after = await wire.ok("corridor.section", {"design_id": design_id, "station": 1000.0})
    assert after["daylight_kind"] == ["fill", "wall"]
    assert after["daylight_offset"][0] == before["daylight_offset"][0]  # the left slope as it was
    right = side_path(before, "R")  # the right slope the wall replaces, from the formation edge to the toe
    edge = right[0]
    assert (after["daylight_offset"][1], after["daylight_height"][1]) == (edge[0], FILL_GROUND)
    slope = shoelace([*right, (edge[0], FILL_GROUND)])  # between the slope and the level ground under it
    assert slope > 0.0
    assert abs(after["fill_area"] - (before["fill_area"] - slope)) <= 1e-9 * before["fill_area"]
    removed = slope * (200.0 + 5.0)  # the walled range and half a 5 m pair at each end
    assert abs((plain["fill_m3"] - walled["fill_m3"]) - removed) <= 1e-9 * removed
    assert walled["cut_m3"] == plain["cut_m3"]


# --- criterion 2: editing a bridge ------------------------------------------------------------------------


async def test_editing_a_bridges_end_and_max_span_moves_its_piers_and_one_undo_puts_them_back(monkeypatch):
    use_ground(monkeypatch, level(185.0))
    wire = Wire()
    design_id = await straight_with_corridor(wire)
    placed = await wire.ok(
        "structure.place",
        {"alignment_id": design_id, "s_from": 500.0, "s_to": 800.0, "family": "bridge_beam_spans_max30"},
    )
    sid = placed["structure_id"]
    first = (await wire.ok("structure.get", {"id": sid}))["layout"]
    await wire.ok("structure.set", {"id": sid, "s_to": 860.0, "parameters": {"max_span_m": 25.0}})
    edited = (await wire.ok("structure.get", {"id": sid}))["layout"]
    # the deck from the abutments' inner faces, 510 to 850 m, in equal spans of at most 25 m
    count = math.ceil((850.0 - 510.0) / 25.0)
    span = (850.0 - 510.0) / count
    assert len(edited["spans"]) == count and all(abs(s - span) <= SPAN_TOL for s in edited["spans"])
    stations = [pier["station"] for pier in edited["piers"]]
    assert np.allclose(stations, [510.0 + span * k for k in range(1, count)], rtol=0.0, atol=SPAN_TOL)
    await wire.ok("history.undo")
    back = (await wire.ok("structure.get", {"id": sid}))["layout"]
    assert back["spans"] == first["spans"] and back["piers"] == first["piers"]
    assert (await wire.ok("structure.get", {"id": sid}))["structure"]["parameters"] == {}


# --- criterion 5: region overrides ------------------------------------------------------------------------


async def test_a_regions_parameter_override_reaches_the_sections_evaluation(monkeypatch):
    use_ground(monkeypatch, level(CUT_GROUND))
    plain_wire, override_wire = Wire(), Wire()
    plain_id = await straight_with_corridor(plain_wire)
    override_id = await straight_with_corridor(override_wire, {"cut_slope": "1:2"})
    plain = await plain_wire.ok("corridor.section", {"design_id": plain_id, "station": 1000.0})
    steep = await override_wire.ok("corridor.section", {"design_id": override_id, "station": 1000.0})
    assert plain["daylight_kind"] == steep["daylight_kind"] == ["cut", "cut"]
    assert steep["parameters"]["cut_slope"] == 0.5 and plain["parameters"]["cut_slope"] == 1.0 / 1.5
    for side, mark, sign in ((0, "L", 1.0), (1, "R", -1.0)):
        start = side_path(plain, mark)[-2][1]  # where the slope starts, past the ditch
        rise = CUT_GROUND - start
        widened = steep["daylight_offset"][side] - plain["daylight_offset"][side]
        assert abs(widened - sign * rise * (2.0 - 1.5)) <= EXACT


# --- contract 9: family import ----------------------------------------------------------------------------


async def test_an_imported_structure_family_is_listed_as_imported_and_places(monkeypatch):
    use_ground(monkeypatch, level(FILL_GROUND))
    wire = Wire()
    design_id = await straight_with_corridor(wire)
    imported = await wire.ok("catalogue.import", {"text": SYNTHETIC_FAMILY})
    assert (imported["name"], imported["definition"]) == ("noise_wall_2m_example", "structure")
    assert imported["added"] == [imported["sha256"]]
    families = {f["name"]: f for f in (await wire.ok("structure.list"))["families"]}
    mine = families["noise_wall_2m_example"]
    assert (mine["source"], mine["sha256"], mine["form"]) == ("project", imported["sha256"], "noise")
    assert families["noise_wall_3m"]["source"] == "builtin"  # the built-ins stay as they are
    placed = await wire.ok(
        "structure.place",
        {
            "alignment_id": design_id,
            "s_from": 300.0,
            "s_to": 400.0,
            "family": imported["sha256"],
            "parameters": {"side": -1.0},
        },
    )
    await build(wire, design_id)
    got = await wire.ok("structure.get", {"id": placed["structure_id"]})
    layout = got["layout"]
    assert got["structure"]["family_name"] == "noise_wall_2m_example"
    assert [row[1] for row in layout["wall"]] == [-4.5] * len(layout["wall"])
    assert len(layout["posts"]) == 21  # 20 spans of 5 m
    again = await wire.ok("catalogue.import", {"text": SYNTHETIC_FAMILY})
    assert again["added"] == [] and again["sha256"] == imported["sha256"]
    reply, _blobs, _events = await wire.call(
        "catalogue.import", {"text": SYNTHETIC_FAMILY.replace("  post_spacing_m: 5\n", "")}
    )
    assert reply.type == "err" and reply.error.key == "structure.parameter_missing"


async def test_undoing_an_import_takes_the_family_out_of_the_list():
    wire = Wire()
    await straight_with_corridor(wire)
    await wire.ok("catalogue.import", {"text": SYNTHETIC_FAMILY})
    await wire.ok("history.undo")
    names = {f["name"] for f in (await wire.ok("structure.list"))["families"]}
    assert "noise_wall_2m_example" not in names and "noise_wall_3m" in names


# --- criterion 6: the new structures on the sheets --------------------------------------------------------


async def test_the_new_structures_reach_the_plan_and_the_section_sheets(monkeypatch):
    def ground(e, n):
        s = np.asarray(e, dtype=np.float64) - E0
        hill = (s > 550.0) & (s < 950.0)
        box = (s > 1150.0) & (s < 1450.0)
        return np.where(hill, 230.0, np.where(box, 212.0, FILL_GROUND))

    use_ground(monkeypatch, ground)
    wire = Wire()
    design_id = await straight_with_corridor(wire)
    ranges = {
        "noise_wall_3m": (200.0, 300.0),
        "tunnel_single_track": (600.0, 900.0),
        "cut_and_cover_box": (1200.0, 1400.0),
        "underpass_box_single_track": (1700.0, 1710.0),
    }
    ids = {}
    for family, (s0, s1) in ranges.items():
        placed = await wire.ok(
            "structure.place", {"alignment_id": design_id, "s_from": s0, "s_to": s1, "family": family}
        )
        ids[family] = placed["structure_id"]
    await build(wire, design_id)
    project = wire.session.project
    heights = Ground(ground).heights_and_source
    variant = project.active_variant_id()
    kinds = {}
    for item in drawing_context.plan_structures_of(project, variant, heights):
        kinds.setdefault(item.id, set()).add(item.kind)
    assert kinds[ids["noise_wall_3m"]] == {"noise_wall"}
    assert kinds[ids["tunnel_single_track"]] == {"tunnel", "portal"}
    assert kinds[ids["cut_and_cover_box"]] == {"box", "portal"}
    assert kinds[ids["underpass_box_single_track"]] == {"box"}
    track = drawing_context.section_track_of(project, variant, design_id, heights)
    assert track is not None
    by_id = {structure.id: structure for structure in track.structures}
    from coypu_design.sections.evaluate import section_at

    for family, station, expected in (
        ("noise_wall_3m", 250.0, {"noise_wall"}),
        ("cut_and_cover_box", 1300.0, {"box"}),
        ("tunnel_single_track", 605.0, {"portal"}),
        ("underpass_box_single_track", 1705.0, {"box"}),
    ):
        outline = by_id[ids[family]].outline
        assert outline is not None
        drawn = outline(station, section_at(track.design, station))
        assert {kind for kind, _ring, _holes in drawn} == expected, family
    gotten = await wire.ok("structure.get", {"id": ids["cut_and_cover_box"]})
    assert gotten["layout"]["backfill_m3"] > 0.0
    assert gotten["layout"]["headwalls"] == [1210.0, 1390.0]
