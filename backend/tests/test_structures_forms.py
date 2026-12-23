"""T-257 contracts 5 to 8 in the domain: noise walls, tunnel portals, cut-and-cover boxes and underpasses.

References are closed forms on the straight, level synthetic track of `test_structures_layout` (east from
station 1000 m at E = 0, the rail at 200 m): a headwall stands at each portal's inner end, a wing wall's
middle lies half its length out along its splay, a cut-and-cover backfill is the box's outer width times the
integral of the ground above its roof, an underpass's invert is the rail less the formation depth, the deck
slab and the clear height, and a noise wall stands on the fill slope that falls 1 in 1.5 from the formation
edge (3 m, 199.2 m).
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from coypu_design.sections.evaluate import CorridorDesign, section_at
from coypu_design.sections.sweep import sweep
from coypu_design.structures import earthworks as structure_earthworks
from coypu_design.structures.family import StructureError, load_family, resolve
from coypu_design.structures.layout import LOW_COVER, NO_CORRIDOR, layout, post_stations
from coypu_design.structures.mesh import box_parts, structure_mesh, tunnel_portals, underpass_parts
from coypu_design.structures.outline import draws_in_section, section_outline
from coypu_design.structures.structure_plan import structure_plan_parts
from test_sections import PHASE_ONE, load, whole
from test_structures_layout import PACKAGE, family, level_ground, track

EXACT = 1e-9
RAIL = 200.0
EDGE = (3.0, 199.2)  # the single-track section's left formation edge
FILL_SLOPE = 1.0 / 1.5


def unique_vertices(mesh) -> np.ndarray:
    return np.unique(np.round(mesh.vertices, 9), axis=0)


def assert_sound(mesh) -> None:
    assert mesh.triangle_count > 0
    assert np.all(np.isfinite(mesh.vertices))
    assert np.allclose(np.linalg.norm(mesh.normals, axis=1), 1.0, atol=1e-9)


def assert_closed_outward(mesh) -> None:
    """A closed body whose normals face out: its signed volume (divergence theorem) is positive."""
    tris = mesh.vertices.reshape(-1, 3, 3)
    volume = np.sum(np.einsum("ij,ij->i", tris[:, 0], np.cross(tris[:, 1], tris[:, 2]))) / 6.0
    assert volume > 0.0


def assert_ring(ring, expected) -> None:
    assert np.allclose(np.asarray(ring), np.asarray(expected, dtype=np.float64), rtol=0.0, atol=EXACT)


def fill_corridor(alignment, structures=(), height: float = 190.0):
    def heights(e, n):
        return np.full(len(e), height), np.zeros(len(e), dtype=np.int16)

    return CorridorDesign(
        alignment, (whole(alignment, load(PHASE_ONE)),), heights=heights, structures=structures
    )


# --- the families -----------------------------------------------------------------------------------------


def test_each_form_lists_its_parameters_with_unit_range_and_default():
    noise = family("noise_wall_3m.yaml")
    assert (noise.kind, noise.form) == ("wall", "noise")
    specs = {spec.name: spec for spec in noise.specs()}
    assert sorted(specs) == ["height_m", "offset_m", "post_spacing_m", "post_width_m", "side", "thickness_m"]
    assert (specs["side"].choices, specs["side"].unit, specs["side"].default) == ((1.0, -1.0), "", 1.0)
    assert (specs["height_m"].unit, specs["height_m"].low, specs["height_m"].strict) == ("m", 0.0, True)
    assert specs["height_m"].default == 3.0 and specs["height_m"].high is None
    tunnel = {spec.name: spec for spec in family("tunnel_single_track.yaml").specs()}
    assert (tunnel["wing_splay_deg"].unit, tunnel["wing_splay_deg"].high) == ("deg", 80.0)
    bridge = family("bridge_beam_spans_max30.yaml")
    assert bridge.rule_of("max_spans").whole is True and bridge.rule_of("deck_left_m").strict is True


def test_a_family_of_an_unknown_form_or_with_half_a_headwall_is_refused_by_key():
    text = PACKAGE.joinpath("catalogue", "noise_wall_3m.yaml").read_bytes().decode("utf-8")
    with pytest.raises(StructureError) as bad_form:
        load_family(text.replace("form: noise\n", "form: bored\n"))
    assert bad_form.value.key == "structure.form"
    tunnel = PACKAGE.joinpath("catalogue", "tunnel_single_track.yaml").read_bytes().decode("utf-8")
    with pytest.raises(StructureError) as half:
        load_family(tunnel.replace("  headwall_height_m: 9\n", ""))
    assert (
        half.value.key == "structure.parameter_missing" and half.value.args_map["name"] == "headwall_height_m"
    )
    with pytest.raises(StructureError) as missing:
        load_family(text.replace("  post_spacing_m: 4\n", ""))
    assert missing.value.key == "structure.parameter_missing"
    with pytest.raises(StructureError) as side:
        resolve(load_family(text), {"side": 0.0})
    assert side.value.key == "structure.parameter"


def test_a_family_without_a_form_keeps_its_kinds_default_form():
    text = PACKAGE.joinpath("catalogue", "retaining_wall_l.yaml").read_bytes().decode("utf-8")
    assert "form:" not in text
    assert load_family(text).form == "retaining"
    assert family("culvert_box_2x2.yaml").form == "culvert"
    assert family("bridge_frame_single_span.yaml").form == "bridge"


# --- tunnel portals (contract 6) --------------------------------------------------------------------------


def test_a_portal_has_a_headwall_at_its_inner_end_and_the_lining_starts_there():
    tunnel = family("tunnel_single_track.yaml")
    params = resolve(tunnel)
    alignment = track()
    laid = layout(tunnel, params, alignment, level_ground(RAIL + 27.0), 1200.0, 1500.0)
    assert laid.headwalls == ((1215.0, -1.0), (1485.0, 1.0))
    crown = [s for s, _h in laid.crown]
    assert (min(crown), max(crown)) == (1215.0, 1485.0)  # the lining from headwall to headwall
    assert laid.cleared == (1215.0, 1485.0)
    lining = structure_mesh(tunnel, params, alignment, laid)
    assert_sound(lining)
    walls = dict(tunnel_portals(tunnel, params, alignment, laid))
    assert sorted(walls) == ["headwall.0", "headwall.1", "wing.0.L", "wing.0.R", "wing.1.L", "wing.1.R"]
    head = unique_vertices(walls["headwall.0"])
    # 1 m thick out from station 1215 (E = 215), 14 m wide, from the profile's floor to 9 m above the rail
    assert (head[:, 0].min(), head[:, 0].max()) == pytest.approx((214.0, 215.0), abs=EXACT)
    assert (head[:, 1].min(), head[:, 1].max()) == pytest.approx((-7.0, 7.0), abs=EXACT)
    assert (head[:, 2].min(), head[:, 2].max()) == pytest.approx((RAIL - 1.0, RAIL + 9.0), abs=EXACT)
    # the opening is left open: no headwall vertex lies strictly inside the profile's bounding box
    inside = (
        (np.abs(head[:, 1]) < 4.5 - EXACT)
        & (head[:, 2] > RAIL - 1.0 + EXACT)
        & (head[:, 2] < RAIL + 7.0 - EXACT)
    )
    assert not inside.any()
    splay = math.radians(30.0)
    for key, outward, sign in (("wing.0.L", -1.0, 1.0), ("wing.0.R", -1.0, -1.0), ("wing.1.R", 1.0, -1.0)):
        corners = unique_vertices(walls[key])
        assert len(corners) == 8
        face = 214.0 if outward < 0 else 1486.0 - 1000.0
        expected = (face + outward * 4.0 * math.cos(splay), sign * (6.5 + 4.0 * math.sin(splay)))
        assert corners[:, :2].mean(axis=0) == pytest.approx(expected, abs=EXACT)
    for mesh in walls.values():
        assert_sound(mesh)
        assert_closed_outward(mesh)


def test_the_cover_check_stays_with_the_portals():
    tunnel = family("tunnel_double_track.yaml")
    params = resolve(tunnel)
    crown = RAIL + 8.5

    def ground(s):
        s = np.asarray(s, dtype=np.float64)
        return np.where((s >= 1300.0) & (s <= 1340.0), crown + 3.0, crown + 20.0)

    laid = layout(tunnel, params, track(), ground, 1200.0, 1500.0)
    (low,) = laid.warnings
    assert low.key == LOW_COVER and (low.station_from, low.station_to) == (1300.0, 1340.0)
    assert dict(low.args) == {"cover_m": 3.0, "needed_m": 10.0}


def test_a_tunnel_without_headwalls_lines_its_portals_as_before():
    text = PACKAGE.joinpath("catalogue", "tunnel_single_track.yaml").read_bytes().decode("utf-8")
    for name in ("headwall_width_m: 14", "headwall_height_m: 9", "headwall_thickness_m: 1"):
        text = text.replace(f"  {name}\n", "")
    bare = load_family(text)
    laid = layout(bare, resolve(bare), track(), level_ground(RAIL + 27.0), 1200.0, 1500.0)
    assert laid.headwalls == ()
    crown = [s for s, _h in laid.crown]
    assert (min(crown), max(crown)) == (1200.0, 1500.0)
    assert tunnel_portals(bare, resolve(bare), track(), laid) == ()


# --- cut-and-cover (contract 7) ---------------------------------------------------------------------------


def test_a_cut_and_cover_box_is_backfilled_to_the_ground_within_1_percent_of_the_analytic_volume():
    box = family("cut_and_cover_box.yaml")
    params = resolve(box)
    alignment = track()
    roof_top = RAIL - 1.0 + 7.5 + 1.0  # the inner floor 1 m below the rail, 7.5 m inside, a 1 m roof

    def ground(s):
        return 212.0 + 3.0 * np.sin(np.asarray(s, dtype=np.float64) / 40.0)

    laid = layout(box, params, alignment, ground, 1200.0, 1500.0)
    lo, hi = laid.cleared
    assert (lo, hi) == (1210.0, 1490.0)
    outer = 9.0 + 2.0 * 0.8
    integral = (212.0 - roof_top) * (hi - lo) - 3.0 * 40.0 * (math.cos(hi / 40.0) - math.cos(lo / 40.0))
    analytic = outer * integral
    print(f"\ncut-and-cover backfill: {laid.backfill_m3:.3f} m3, analytic {analytic:.3f} m3")
    assert abs(laid.backfill_m3 - analytic) <= 0.01 * analytic
    assert dict(laid.crown)[1300.0] == pytest.approx(roof_top, abs=EXACT)
    clear = structure_earthworks.clearances(box, params, 1200.0, 1500.0)
    assert [(c.station_from, c.station_to, c.effect) for c in clear] == [(1210.0, 1490.0, "clear")]


def test_a_cut_and_cover_box_warns_where_its_cover_is_thin_and_backfills_nothing_above_the_ground():
    box = family("cut_and_cover_box.yaml")
    params = resolve(box)
    roof_top = RAIL + 7.5

    def ground(s):
        s = np.asarray(s, dtype=np.float64)
        return np.where(s < 1350.0, roof_top + 0.5, roof_top - 2.0)

    laid = layout(box, params, track(), ground, 1200.0, 1500.0)
    assert {w.key for w in laid.warnings} == {LOW_COVER}
    # 0.5 m of cover on the 1 m grid up to 1349 m, then none: the last step is a trapezoid to nothing
    assert laid.backfill_m3 == pytest.approx(10.6 * (0.5 * (1349.0 - 1210.0) + 0.25), abs=1e-6)


def test_a_cut_and_cover_box_meshes_its_roof_floor_and_walls_and_its_portals():
    box = family("cut_and_cover_box.yaml")
    params = resolve(box)
    alignment = track()
    laid = layout(box, params, alignment, level_ground(220.0), 1200.0, 1500.0)
    parts = dict(box_parts(box, params, alignment, laid))
    assert sorted(parts) == ["floor", "roof", "wall.L", "wall.R"]
    roof = unique_vertices(parts["roof"])
    assert (roof[:, 2].min(), roof[:, 2].max()) == pytest.approx((RAIL + 6.5, RAIL + 7.5), abs=EXACT)
    assert (roof[:, 1].min(), roof[:, 1].max()) == pytest.approx((-5.3, 5.3), abs=EXACT)
    assert (roof[:, 0].min(), roof[:, 0].max()) == pytest.approx((210.0, 490.0), abs=EXACT)
    left = unique_vertices(parts["wall.L"])
    assert (left[:, 1].min(), left[:, 1].max()) == pytest.approx((4.5, 5.3), abs=EXACT)
    floor = unique_vertices(parts["floor"])
    assert (floor[:, 2].min(), floor[:, 2].max()) == pytest.approx((RAIL - 2.0, RAIL - 1.0), abs=EXACT)
    assert len(tunnel_portals(box, params, alignment, laid)) == 6
    whole_mesh = structure_mesh(box, params, alignment, laid)
    assert_sound(whole_mesh)


# --- underpasses (contract 8) -----------------------------------------------------------------------------


@pytest.mark.parametrize("name", ["underpass_box_single_track.yaml", "underpass_box_road.yaml"])
@pytest.mark.parametrize("skew", [0.0, 20.0])
def test_an_underpass_hangs_its_box_below_the_formation_out_to_the_toes_with_wing_walls(name, skew):
    item = family(name)
    params = resolve(item, {"skew_deg": skew})
    alignment = track()
    toes = (11.0, -9.0)
    laid = layout(item, params, alignment, level_ground(190.0), 1500.0, 1510.0, toes=toes)
    c = laid.culvert
    assert c is not None and laid.form == "underpass"
    cos = math.cos(math.radians(skew))
    assert c.u_left == pytest.approx(11.0 / cos + params["extension_m"], abs=EXACT)
    assert c.u_right == pytest.approx(-9.0 / cos - params["extension_m"], abs=EXACT)
    invert = RAIL - params["formation_depth_m"] - params["deck_thickness_m"] - params["clear_height_m"]
    assert c.invert_h == pytest.approx(invert, abs=EXACT)
    parts = dict(underpass_parts(item, params, laid))
    assert sorted(parts) == [
        "deck",
        "floor",
        "wall.L",
        "wall.R",
        "wing.0.L",
        "wing.0.R",
        "wing.1.L",
        "wing.1.R",
    ]
    deck = unique_vertices(parts["deck"])
    deck_top = RAIL - params["formation_depth_m"]
    assert (deck[:, 2].min(), deck[:, 2].max()) == pytest.approx(
        (deck_top - params["deck_thickness_m"], deck_top)
    )
    # the deck runs the culvert's length along its centre line, and is the clear width plus both walls wide
    direction = np.asarray(c.direction)
    centre = np.asarray(c.centre)
    along = (deck[:, :2] - centre) @ direction
    across = (deck[:, :2] - centre) @ np.array([-direction[1], direction[0]])
    assert (along.min(), along.max()) == pytest.approx((c.u_right, c.u_left), abs=1e-9)
    outer = 0.5 * params["clear_width_m"] + params["wall_thickness_m"]
    assert (across.min(), across.max()) == pytest.approx((-outer, outer), abs=1e-9)
    for mesh in parts.values():
        assert_sound(mesh)
        assert_closed_outward(mesh)
    assert structure_earthworks.clearances(item, params, 1500.0, 1510.0) == ()


def test_an_underpass_without_the_corridors_toes_says_so_as_a_culvert_does():
    item = family("underpass_box_single_track.yaml")
    laid = layout(item, resolve(item), track(), level_ground(190.0), 1500.0, 1510.0)
    assert laid.culvert is None and laid.warnings[0].key == NO_CORRIDOR


# --- noise walls (contract 5) -----------------------------------------------------------------------------


def test_a_noise_wall_stands_on_the_fill_slope_at_its_offset_with_posts_at_equal_spacing():
    wall = family("noise_wall_3m.yaml")
    params = resolve(wall)
    alignment = track()
    s0, s1 = 1200.0, 1262.0
    assert structure_earthworks.clearances(wall, params, s0, s1) == ()  # it retains nothing
    design = fill_corridor(alignment)
    sections = sweep(design, stations=np.arange(1180.0, 1281.0, 10.0)).sections
    laid = layout(wall, params, alignment, level_ground(190.0), s0, s1, sections=sections)
    foot = EDGE[1] - (4.0 - EDGE[0]) * FILL_SLOPE
    assert [row.station for row in laid.wall] == [1200.0 + 10.0 * k for k in range(7)]
    for row in laid.wall:
        assert (row.offset, row.bottom_h, row.top_h) == pytest.approx((4.0, foot, foot + 3.0), abs=EXACT)
    stations = [s for s, _f, _t in laid.posts]
    assert len(stations) == 17 and stations[0] == s0 and stations[-1] == s1  # 16 spans of 3.875 m
    assert np.allclose(np.diff(stations), 62.0 / 16, atol=1e-12)
    assert all(abs(f - foot) <= EXACT for _s, f, _t in laid.posts)
    mesh = structure_mesh(wall, params, alignment, laid)
    assert_sound(mesh)
    right = resolve(wall, {"side": -1.0, "offset_m": 2.0})
    on_formation = layout(wall, right, alignment, level_ground(190.0), s0, s1, sections=sections)
    section = section_at(design, 1230.0)
    assert on_formation.wall[3].offset == -2.0
    assert on_formation.wall[3].bottom_h == pytest.approx(np.interp(-2.0, *_sorted(section)), abs=EXACT)


def _sorted(section):
    from coypu_design.sections.evaluate import earthwork_datum

    xs, hs = earthwork_datum(section)
    order = np.argsort(xs, kind="stable")
    return xs[order], hs[order]


def test_a_noise_wall_leaves_the_corridors_earthworks_as_they_are():
    wall = family("noise_wall_3m.yaml")
    alignment = track()
    stations = np.arange(1180.0, 1281.0, 10.0)
    clear = structure_earthworks.clearances(wall, resolve(wall), 1200.0, 1260.0)
    plain = sweep(fill_corridor(alignment), stations=stations)
    walled = sweep(fill_corridor(alignment, clear), stations=stations)
    assert (plain.volumes.cut_m3, plain.volumes.fill_m3) == (walled.volumes.cut_m3, walled.volumes.fill_m3)
    for before, after in zip(plain.sections, walled.sections, strict=True):
        assert tuple(after.daylight_offset) == tuple(before.daylight_offset)
        assert after.fill_area == before.fill_area


def test_a_noise_wall_without_a_corridor_stands_at_the_rail_and_says_so():
    wall = family("noise_wall_3m.yaml")
    laid = layout(wall, resolve(wall), track(), level_ground(190.0), 1200.0, 1260.0)
    assert laid.warnings[0].key == NO_CORRIDOR
    assert all(row.bottom_h == RAIL for row in laid.wall)


def test_posts_fall_at_both_ends_and_at_most_the_spacing_apart():
    assert post_stations(0.0, 8.0, 4.0).tolist() == [0.0, 4.0, 8.0]
    assert post_stations(0.0, 8.5, 4.0).tolist() == pytest.approx([0.0, 8.5 / 3, 17.0 / 3, 8.5])
    assert post_stations(0.0, 3.0, 4.0).tolist() == [0.0, 3.0]


# --- sheets: section outlines and plan parts (criterion 6) -----------------------------------------------


def test_the_section_sheet_outlines_a_noise_wall_a_box_a_headwall_and_an_underpass():
    alignment = track()
    design = fill_corridor(alignment)
    section = section_at(design, 1230.0)
    wall = family("noise_wall_3m.yaml")
    params = resolve(wall)
    laid = layout(
        wall,
        params,
        alignment,
        level_ground(190.0),
        1200.0,
        1260.0,
        sections=sweep(design, stations=np.arange(1200.0, 1261.0, 10.0)).sections,
    )
    ((kind, ring, holes),) = section_outline(wall, params, laid, 1230.0, section)
    foot = EDGE[1] - (4.0 - EDGE[0]) * FILL_SLOPE
    assert kind == "noise_wall" and holes == ()
    assert_ring(ring, [[4.0, foot], [4.2, foot], [4.2, foot + 3.0], [4.0, foot + 3.0]])
    assert section_outline(wall, params, laid, 1270.0, section) == ()

    box = family("cut_and_cover_box.yaml")
    box_params = resolve(box)
    box_laid = layout(box, box_params, alignment, level_ground(220.0), 1200.0, 1500.0)
    ((outer_kind, outer, (inner,)),) = section_outline(box, box_params, box_laid, 1300.0, section)
    assert outer_kind == "box"
    assert_ring(outer, [[-5.3, 198.0], [5.3, 198.0], [5.3, 207.5], [-5.3, 207.5]])
    assert_ring(inner, [[-4.5, 199.0], [4.5, 199.0], [4.5, 206.5], [-4.5, 206.5]])
    ((head_kind, head, _opening),) = section_outline(box, box_params, box_laid, 1205.0, section)
    assert head_kind == "portal"
    assert_ring(head, [[-7.0, 199.0], [7.0, 199.0], [7.0, 208.5], [-7.0, 208.5]])

    under = family("underpass_box_single_track.yaml")
    under_params = resolve(under)
    under_laid = layout(
        under, under_params, alignment, level_ground(190.0), 1500.0, 1510.0, toes=(11.0, -9.0)
    )
    (deck_kind, deck, _), (_floor_kind, _floor, _) = section_outline(
        under, under_params, under_laid, 1505.0, section
    )
    assert deck_kind == "box"
    assert_ring(deck, [[-10.0, 198.4], [12.0, 198.4], [12.0, 199.2], [-10.0, 199.2]])
    assert section_outline(under, under_params, under_laid, 1520.0, section) == ()
    assert not draws_in_section(family("retaining_wall_l.yaml"), resolve(family("retaining_wall_l.yaml")))


def test_the_plan_draws_posts_portal_walls_box_faces_and_an_underpass():
    alignment = track()
    design = fill_corridor(alignment)
    wall = family("noise_wall_3m.yaml")
    params = resolve(wall)
    sections = sweep(design, stations=np.arange(1200.0, 1261.0, 10.0)).sections
    laid = layout(wall, params, alignment, level_ground(190.0), 1200.0, 1260.0, sections=sections)
    ((kind, lines, posts),) = structure_plan_parts(wall, params, alignment, laid)
    assert kind == "noise_wall" and len(lines) == 1 and len(posts) == len(laid.posts) == 16
    assert lines[0][:, 1].tolist() == [4.0] * 7

    box = family("cut_and_cover_box.yaml")
    box_params = resolve(box)
    box_laid = layout(box, box_params, alignment, level_ground(220.0), 1200.0, 1500.0)
    (faces, portals) = structure_plan_parts(box, box_params, alignment, box_laid)
    assert faces[0] == "box" and [line[0, 1] for line in faces[1]] == [-5.3, 5.3]
    assert portals[0] == "portal" and len(portals[2]) == 6
    assert_ring(portals[2][0], [[1210.0, -7.0], [1209.0, -7.0], [1209.0, 7.0], [1210.0, 7.0]])

    under = family("underpass_box_road.yaml")
    under_params = resolve(under, {"skew_deg": 0.0})
    under_laid = layout(
        under, under_params, alignment, level_ground(190.0), 1500.0, 1510.0, toes=(11.0, -9.0)
    )
    ((under_kind, _lines, parts),) = structure_plan_parts(under, under_params, alignment, under_laid)
    assert under_kind == "box" and len(parts) == 5
    # square to the track: the box runs across it, 8 m clear plus two 0.8 m walls along the track
    assert np.ptp(parts[0][:, 0]) == pytest.approx(9.6, abs=EXACT)
    assert (parts[0][:, 1].min(), parts[0][:, 1].max()) == pytest.approx((-10.0, 12.0), abs=EXACT)


# --- criterion 1: a right-side retaining wall -------------------------------------------------------------


def test_a_right_side_wall_replaces_the_right_slope_only_and_the_volume_uses_it():
    from coypu_design.sections.evaluate import WALL as WALL_EFFECT
    from coypu_design.sections.evaluate import Clearance

    wall = family("retaining_wall_l.yaml")
    params = resolve(wall, {"side": -1.0})
    clear = structure_earthworks.clearances(wall, params, 1200.0, 1400.0)
    assert clear == (Clearance(1200.0, 1400.0, WALL_EFFECT, -1),)
    alignment = track()
    stations = np.arange(1100.0, 1501.0, 5.0)
    plain = sweep(fill_corridor(alignment), stations=stations)
    walled = sweep(fill_corridor(alignment, clear), stations=stations)
    fill = EDGE[1] - 190.0
    slope_triangle = 0.5 * fill * (1.5 * fill)
    for before, after in zip(plain.sections, walled.sections, strict=True):
        if 1200.0 <= after.station <= 1400.0:
            assert after.daylight_kind == ("fill", "wall")
            assert (after.daylight_offset[0], after.daylight_height[0]) == (
                before.daylight_offset[0],
                before.daylight_height[0],
            )  # the left slope as it was
            assert (after.daylight_offset[1], after.daylight_height[1]) == (-3.0, 190.0)
            assert abs(after.fill_area - (before.fill_area - slope_triangle)) <= 1e-9 * before.fill_area
        else:
            assert after.fill_area == before.fill_area
    removed = slope_triangle * (200.0 + 5.0)  # and half a 5 m pair at each end
    assert abs((plain.volumes.fill_m3 - walled.volumes.fill_m3) - removed) <= 1e-9 * removed
