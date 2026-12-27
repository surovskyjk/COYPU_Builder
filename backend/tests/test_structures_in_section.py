"""T-269: the structures in the cross-section, in the domain (`coypu_design.structures.outline`).

References are closed forms on the straight, level synthetic track of `test_structures_layout` (east
from station 1000 m at E = 0, so a station's E is the station less 1000 m and the section's offset is N; the
rail at 200 m):

- a headwall stands `headwall_thickness_m` out from its station, its opening the inside's bounding box;
- a wing wall's axis runs from its corner (the headwall's outer face, `headwall_width_m / 2` less half its
  thickness across) out along its splay, so a section at E cuts it about the axis's N there, `thickness /
  cos(splay)` wide across the track (a tunnel's wing makes its splay with the track);
- a culvert's barrel spans its ends `u * cos(skew)` across, its opening's height (a pipe's chord at the
  section's distance from its axis);
- a lining ring's area is the outer face's less the face's: a convex polygon offset outwards by `t` with its
  edges meeting at their mitres has the area `A + P t + t^2 sum(tan(a_i / 2))`, `a_i` its turning angles;
- on a bridge's deck the ballast's lowest point is the rail less the family's `formation_depth_m`.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from coypu_design.sections.evaluate import CLEAR, Clearance, CorridorDesign, section_at
from coypu_design.structures import earthworks as structure_earthworks
from coypu_design.structures.family import (
    StructureError,
    lining_area,
    lining_extent,
    lining_rings,
    load_family,
    offset_outwards,
    resolve,
)
from coypu_design.structures.layout import layout
from coypu_design.structures.mesh import structure_mesh, tunnel_lining, tunnel_portals, underpass_parts
from coypu_design.structures.outline import (
    deck_top_at,
    draws_in_section,
    section_outline,
    section_parts,
    section_reach,
    track_bed_on_deck,
)
from test_sections import builtin, whole
from test_structures_forms import assert_closed_outward, fill_corridor
from test_structures_layout import PACKAGE, family, level_ground, track

EXACT = 1e-9
RAIL = 200.0
THICKNESS = 0.5


def area(points) -> float:
    ring = np.asarray(points, dtype=np.float64)
    following = np.roll(ring, -1, axis=0)
    return 0.5 * float(np.sum(ring[:, 0] * following[:, 1] - following[:, 0] * ring[:, 1]))


def inside(point: tuple[float, float], polygon) -> bool:
    """Whether `point` lies strictly inside a closed polygon (the even-odd rule)."""
    y, z = point
    ring = np.asarray(polygon, dtype=np.float64)
    hit = False
    for (y0, z0), (y1, z1) in zip(ring, np.roll(ring, -1, axis=0), strict=True):
        if (z0 > z) != (z1 > z) and y < y0 + (z - z0) * (y1 - y0) / (z1 - z0):
            hit = not hit
    return hit


def parts(found) -> dict[str, list]:
    out: dict[str, list] = {}
    for part in found:
        out.setdefault(part.part, []).append(part)
    return out


def section(alignment, station: float, structures=()):
    return section_at(fill_corridor(alignment, structures), station)


def lined_tunnel(thickness: float = THICKNESS):
    text = PACKAGE.joinpath("catalogue", "tunnel_single_track.yaml").read_bytes().decode("utf-8")
    return load_family(text.replace("  cover_m: 8\n", f"  cover_m: 8\n  lining_thickness_m: {thickness}\n"))


def ballasted(alignment, structures=(), name: str = "heavy_rail_ballasted_single") -> CorridorDesign:
    """A built-in ballasted section over the whole track on a level ground at 190 m."""

    def heights(e, n):
        return np.full(len(e), 190.0), np.zeros(len(e), dtype=np.int16)

    return CorridorDesign(
        alignment, (whole(alignment, builtin(name)),), heights=heights, structures=structures
    )


# --- portals: the headwall and the wing walls (contract 1) --------------------------------------------------


def test_a_section_within_a_headwalls_thickness_cuts_it_with_the_opening_left_out():
    tunnel = family("tunnel_single_track.yaml")
    params = resolve(tunnel)
    alignment = track()
    laid = layout(tunnel, params, alignment, level_ground(RAIL + 27.0), 1200.0, 1500.0)
    assert laid.headwalls == ((1215.0, -1.0), (1485.0, 1.0))
    at = 1214.5  # within the start headwall, 1 m thick out from 1215
    found = parts(section_parts(tunnel, params, laid, alignment, at, section(alignment, at)))
    (headwall,) = found["headwall"]
    assert headwall.material == "concrete"
    # 14 m wide, from the profile's floor (1 m under the rail) to 9 m over it; the opening the profile's
    # bounding box, 9 m wide and from the floor to the crown at 7 m: a notch from the foot
    notch = [(-7, -1), (-4.5, -1), (-4.5, 7), (4.5, 7), (4.5, -1), (7, -1), (7, 9), (-7, 9)]
    assert np.allclose(headwall.ring, [(y, RAIL + z) for y, z in notch], rtol=0.0, atol=EXACT)
    assert abs(area(headwall.ring)) == pytest.approx(14.0 * 10.0 - 9.0 * 8.0, rel=1e-12)
    assert not inside((0.0, RAIL + 3.0), headwall.ring)  # the opening is left out
    assert inside((-5.5, RAIL + 3.0), headwall.ring) and inside((0.0, RAIL + 8.0), headwall.ring)
    for beyond in (1214.0 - 0.1, 1215.0 + 0.1):  # 0.1 m outside the headwall's thickness, either way
        found = parts(section_parts(tunnel, params, laid, alignment, beyond, section(alignment, beyond)))
        assert "headwall" not in found
    assert "lining" in parts(
        section_parts(tunnel, params, laid, alignment, 1215.1, section(alignment, 1215.1))
    )


def test_a_cut_and_cover_portal_cuts_its_headwall_about_the_boxs_inside():
    box = family("cut_and_cover_box.yaml")
    params = resolve(box)
    alignment = track()
    laid = layout(box, params, alignment, level_ground(RAIL + 12.0), 1200.0, 1500.0)
    found = parts(section_parts(box, params, laid, alignment, 1209.5, section(alignment, 1209.5)))
    (headwall,) = found["headwall"]
    assert "roof" not in found  # outside the cleared range the box itself is not cut
    # the inside 9 m wide from 1 m under the rail to 6.5 m over it; the headwall 14 m wide, 8.5 m high
    notch = [(-7, -1), (-4.5, -1), (-4.5, 6.5), (4.5, 6.5), (4.5, -1), (7, -1), (7, 8.5), (-7, 8.5)]
    assert np.allclose(headwall.ring, [(y, RAIL + z) for y, z in notch], rtol=0.0, atol=EXACT)


@pytest.mark.parametrize(("portal", "s_from"), [(15.0, 1200.0), (2.0, 1200.0)])
def test_a_section_along_a_wing_wall_cuts_it_at_the_offset_its_footprint_gives(portal, s_from):
    """Inside the structure's range (15 m portals) and outside it (2 m portals: the wings reach past the
    range's start)."""
    tunnel = family("tunnel_single_track.yaml")
    params = resolve(tunnel, {"portal_length_m": portal})
    alignment = track()
    laid = layout(tunnel, params, alignment, level_ground(RAIL + 27.0), s_from, 1500.0)
    headwall = s_from + portal  # facing out towards the start
    thick, half_width, length, splay = 1.0, 7.0, 8.0, 30.0
    corner_e = headwall - 1000.0 - thick
    corners = {"L": (corner_e, half_width - 0.5 * thick), "R": (corner_e, -(half_width - 0.5 * thick))}
    reach = length * math.cos(math.radians(splay))
    at = headwall - thick - 0.5 * reach  # the wing's middle along the track
    if portal == 2.0:
        assert at < s_from  # outside the range
        lo, _hi = section_reach(tunnel, params, s_from, 1500.0)
        assert lo <= at
    found = parts(section_parts(tunnel, params, laid, alignment, at, section(alignment, at)))
    across = thick / math.cos(math.radians(splay))
    for side, sign in (("L", 1.0), ("R", -1.0)):
        (wing,) = found[f"wing.{side}"]
        corner = (corners[side][0], corners[side][1])
        middle = corner[1] + sign * (corner[0] - (at - 1000.0)) * math.tan(math.radians(splay))
        ys = wing.ring[:, 0]
        assert (ys.min(), ys.max()) == pytest.approx((middle - 0.5 * across, middle + 0.5 * across), abs=1e-9)
        assert (wing.ring[:, 1].min(), wing.ring[:, 1].max()) == pytest.approx((RAIL - 1.0, RAIL + 9.0))
        assert wing.material == "concrete"
    # the layout's footprint starts at the corner, and the mesh builds the wing's box from it
    (footprint,) = [wing for wing in laid.wings if wing.name == "wing.0.L"]
    start = np.asarray(footprint.centre) - footprint.half_length * np.asarray(footprint.direction)
    assert start == pytest.approx(np.array([corner_e, half_width - 0.5 * thick]), abs=1e-9)
    assert (footprint.half_thickness, footprint.foot_h, footprint.top_h) == pytest.approx(
        (0.5, RAIL - 1, RAIL + 9)
    )
    (box,) = [mesh for name, mesh in tunnel_portals(tunnel, params, alignment, laid) if name == "wing.0.L"]
    assert box.vertices[:, 0].min() == pytest.approx(corner_e - reach - 0.5 * thick * 0.5, abs=1e-9)
    end = headwall - thick - reach - 0.5 * thick * math.sin(math.radians(splay)) - 0.1  # beyond its far end
    past = parts(section_parts(tunnel, params, laid, alignment, end, section(alignment, end)))
    assert not any(name.startswith("wing.") for name in past)


def test_an_underpass_cuts_its_wing_walls_at_its_ends_outside_its_range():
    under = family("underpass_box_single_track.yaml")
    params = resolve(under)
    alignment = track()
    laid = layout(under, params, alignment, level_ground(190.0), 1304.0, 1306.0, toes=(14.0, -12.0))
    # its ends at u = 15 (left) and -13 (right); each face's left wing (0.L, 1.L) from the corner 2.3 m west
    # of the crossing at E = 305, splayed 30 degrees out from its centre line (north-south)
    at = 1301.5
    assert section_reach(under, params, 1304.0, 1306.0) == (-math.inf, math.inf)
    found = parts(section_parts(under, params, laid, alignment, at, section(alignment, at)))
    assert "deck" not in found  # the barrel is 2.6 m from its axis, the section 3.5 m
    wings = sorted(found["wing.L"], key=lambda part: part.ring[:, 0].min())
    assert len(wings) == 2
    run = (305.0 - 2.3) - (at - 1000.0)  # west of the corner
    half = 0.3 / math.sin(math.radians(30.0))
    for wing, (end, outward) in zip(wings, ((-13.0, -1.0), (15.0, 1.0)), strict=True):
        middle = end + outward * run / math.tan(math.radians(30.0))
        assert (wing.ring[:, 0].min(), wing.ring[:, 0].max()) == pytest.approx(
            (middle - half, middle + half), abs=1e-9
        )
        invert = RAIL - 0.8 - 0.8 - 3.0
        assert (wing.ring[:, 1].min(), wing.ring[:, 1].max()) == pytest.approx(
            (invert - 0.6, invert + 3.0 + 0.8)
        )
    names = [name for name, _mesh in underpass_parts(under, params, laid)]
    assert [name for name in names if name.startswith("wing.")] == [wing.name for wing in laid.wings]


# --- the culvert's barrel (contract 1) ------------------------------------------------------------------


def test_a_section_at_a_culverts_station_cuts_its_barrel_and_one_beyond_its_width_none():
    culvert = family("culvert_box_2x2.yaml")
    params = resolve(culvert)
    alignment = track()
    laid = layout(culvert, params, alignment, level_ground(190.0), 1300.0, 1310.0, toes=(14.0, -12.0))
    assert laid.culvert is not None and laid.culvert.station == 1305.0
    for at in (1305.0, 1305.9):
        (barrel,) = section_parts(culvert, params, laid, alignment, at, section(alignment, at))
        assert (barrel.part, barrel.material) == ("barrel", "concrete")
        assert np.allclose(barrel.ring, [(-13, 190), (15, 190), (15, 192), (-13, 192)], rtol=0.0, atol=EXACT)
    assert section_parts(culvert, params, laid, alignment, 1306.1, section(alignment, 1306.1)) == ()
    lo, hi = section_reach(culvert, params, 1305.0, 1305.0 + 1e-3)
    assert lo <= 1304.0 and hi >= 1306.0  # a range narrower than the barrel still asks for it


def test_a_skewed_pipe_culvert_is_cut_at_its_chord():
    pipe = family("culvert_pipe_1_2.yaml")
    params = resolve(pipe, {"skew_deg": 20.0})
    alignment = track()
    laid = layout(pipe, params, alignment, level_ground(190.0), 1300.0, 1310.0, toes=(14.0, -12.0))
    cos = math.cos(math.radians(20.0))
    at = 1305.0 + 0.3 / cos  # 0.3 m from the pipe's axis, square to it
    (barrel,) = section_parts(pipe, params, laid, alignment, at, section(alignment, at))
    chord = math.sqrt(0.6**2 - 0.3**2)
    assert (barrel.ring[:, 1].min(), barrel.ring[:, 1].max()) == pytest.approx(
        (190.0 + 0.6 - chord, 190.0 + 0.6 + chord), abs=1e-9
    )
    assert (barrel.ring[:, 0].min(), barrel.ring[:, 0].max()) == pytest.approx(
        (laid.culvert.u_right * cos, laid.culvert.u_left * cos), abs=1e-9
    )
    assert section_parts(pipe, params, laid, alignment, 1305.0 + 0.7 / cos, section(alignment, 1305.7)) == ()


def test_a_bridge_and_a_wall_keep_their_range_and_a_structure_gives_nothing_where_it_does_not_reach():
    bridge = family("bridge_beam_spans_max30.yaml")
    params = resolve(bridge)
    assert section_reach(bridge, params, 1200.0, 1400.0) == (1200.0, 1400.0)
    wall = family("retaining_wall_l.yaml")
    assert section_reach(wall, resolve(wall), 1200.0, 1400.0) == (1200.0, 1400.0)
    tunnel = family("tunnel_single_track.yaml")
    tunnel_params = resolve(tunnel)
    alignment = track()
    laid = layout(tunnel, tunnel_params, alignment, level_ground(RAIL + 27.0), 1200.0, 1500.0)
    assert section_parts(tunnel, tunnel_params, laid, alignment, 1600.0, section(alignment, 1600.0)) == ()


# --- the lining's thickness (contract 2) --------------------------------------------------------------------


def mitred_area(polygon, t: float) -> float:
    ring = np.asarray(polygon, dtype=np.float64)
    if area(ring) < 0:
        ring = ring[::-1]
    edges = np.roll(ring, -1, axis=0) - ring
    perimeter = float(np.sum(np.hypot(*edges.T)))
    headings = np.arctan2(edges[:, 1], edges[:, 0])
    turns = np.mod(headings - np.roll(headings, 1) + math.pi, 2.0 * math.pi) - math.pi
    assert np.all(turns > 0.0)  # convex, counter-clockwise
    return abs(area(ring)) + perimeter * t + t * t * float(np.sum(np.tan(turns / 2.0)))


def test_a_lining_thickness_is_optional_positive_and_refused_otherwise():
    lined = lined_tunnel()
    assert resolve(lined)["lining_thickness_m"] == THICKNESS
    assert lined.rule_of("lining_thickness_m").strict is True
    for bad in (0.0, -0.3):
        with pytest.raises(StructureError) as refused:
            lined_tunnel(bad)
        assert refused.value.key == "structure.parameter"
    assert "lining_thickness_m" not in resolve(family("tunnel_single_track.yaml"))


def test_the_lined_example_family_is_the_single_track_tunnel_with_a_lining_half_a_metre_thick():
    lined, plain = family("tunnel_single_track_lined.yaml"), family("tunnel_single_track.yaml")
    assert resolve(lined) == {**resolve(plain), "lining_thickness_m": 0.5}
    assert (lined.profile, lined.kind, lined.form) == (plain.profile, plain.kind, plain.form)


def test_an_offset_rectangle_is_the_rectangle_grown_by_the_distance_on_every_side():
    grown = offset_outwards(((2.0, 0.0), (2.0, 3.0), (-2.0, 3.0), (-2.0, 0.0)), 0.25)
    assert np.allclose(grown, [(2.25, -0.25), (2.25, 3.25), (-2.25, 3.25), (-2.25, -0.25)], atol=EXACT)


def test_a_lined_tunnel_is_cut_as_a_ring_whose_area_is_the_outer_faces_less_the_faces():
    lined = lined_tunnel()
    params = resolve(lined)
    alignment = track()
    laid = layout(lined, params, alignment, level_ground(RAIL + 27.0), 1200.0, 1500.0)
    found = section_parts(lined, params, laid, alignment, 1300.0, section(alignment, 1300.0))
    (lining,) = [part for part in found if part.part == "lining"]
    (hole,) = lining.holes
    assert lining.material == "concrete"
    face = np.asarray(lined.profile, dtype=np.float64)
    expected = mitred_area(face, THICKNESS) - abs(area(face))
    assert abs(area(lining.ring)) - abs(area(hole)) == pytest.approx(expected, rel=1e-6)
    assert sorted(map(tuple, hole)) == pytest.approx(sorted((y, RAIL + z) for y, z in lined.profile))
    assert lining_area(lined, params) == pytest.approx(expected, rel=1e-9)
    for head in ((0.75, RAIL), (-0.75, RAIL)):  # the track is in the hole, so the client fills the ring
        assert inside(head, lining.ring) and inside(head, hole)
    # the outer face lies the thickness out: its across extent is the face's grown by at least `t`
    right, left = lining_extent(lined, params)
    assert right <= -4.5 - THICKNESS + EXACT and left >= 4.5 + THICKNESS - EXACT
    assert lining.ring[:, 1].max() > RAIL + 7.0 + THICKNESS - 1e-6  # over the crown
    assert lining.ring[:, 1].min() == pytest.approx(RAIL - 1.0 - THICKNESS, abs=EXACT)  # under the floor


def test_a_sheets_section_draws_a_lined_tunnel_as_the_same_ring():
    """T-294 (F397): the ring of the app's section, one outline with a hole on `structure.tunnel`."""
    lined = lined_tunnel()
    params = resolve(lined)
    alignment = track()
    laid = layout(lined, params, alignment, level_ground(RAIL + 27.0), 1200.0, 1500.0)
    assert draws_in_section(lined, params)
    cut = section(alignment, 1300.0)
    ((kind, ring, holes),) = section_outline(lined, params, laid, 1300.0, cut)
    (part,) = [p for p in section_parts(lined, params, laid, alignment, 1300.0, cut) if p.part == "lining"]
    assert kind == "tunnel" and len(holes) == 1
    assert np.allclose(ring, part.ring, rtol=0.0, atol=1e-6)
    assert np.allclose(holes[0], part.holes[0], rtol=0.0, atol=1e-6)


def test_without_a_thickness_the_lining_is_the_face_as_before():
    tunnel = family("tunnel_single_track.yaml")
    params = resolve(tunnel)
    alignment = track()
    laid = layout(tunnel, params, alignment, level_ground(RAIL + 27.0), 1200.0, 1500.0)
    (lining,) = section_parts(tunnel, params, laid, alignment, 1300.0, section(alignment, 1300.0))
    assert np.allclose(lining.ring, [(y, RAIL + z) for y, z in tunnel.profile], rtol=0.0, atol=EXACT)
    assert lining.holes == ()
    assert section_outline(tunnel, params, laid, 1300.0, section(alignment, 1300.0)) == ()
    assert lining_rings(tunnel, params) == (tunnel.profile, None)
    assert lining_area(tunnel, params) == 0.0


def test_a_lined_tunnels_mesh_is_a_closed_ring_with_the_rings_volume():
    lined = lined_tunnel()
    params = resolve(lined)
    alignment = track()
    laid = layout(lined, params, alignment, level_ground(RAIL + 27.0), 1200.0, 1500.0)
    body = tunnel_lining(lined, alignment, laid, 1300.0, 1400.0, params)
    assert_closed_outward(body)
    tris = body.vertices.reshape(-1, 3, 3)
    volume = np.sum(np.einsum("ij,ij->i", tris[:, 0], np.cross(tris[:, 1], tris[:, 2]))) / 6.0
    assert volume == pytest.approx(lining_area(lined, params) * 100.0, rel=1e-9)
    bare = family("tunnel_single_track.yaml")
    plain = tunnel_lining(bare, alignment, laid, 1300.0, 1400.0, resolve(bare))
    assert plain.vertices[:, 1].max() == pytest.approx(4.5, abs=EXACT)  # the face: N is the offset here
    assert body.vertices[:, 1].max() >= 4.5 + THICKNESS - EXACT
    assert structure_mesh(lined, params, alignment, laid).triangle_count > (
        structure_mesh(bare, resolve(bare), alignment, laid).triangle_count
    )


# --- the track bed on a bridge's deck (contract 3) ----------------------------------------------------------


def test_on_a_bridges_deck_the_section_keeps_its_track_bed_with_the_ballast_on_the_deck():
    bridge = family("bridge_beam_spans_max30.yaml")
    params = resolve(bridge)
    alignment = track()
    clear = structure_earthworks.clearances(bridge, params, 1200.0, 1400.0)
    assert clear == (Clearance(1210.0, 1390.0, CLEAR),)
    cut = section_at(ballasted(alignment, clear), 1300.0)
    assert "formation" in cut.link_code  # the earthworks section, as the sweep keeps it
    top = deck_top_at(bridge, params, alignment, 1200.0, 1400.0, 1300.0)
    assert top == pytest.approx(RAIL - 0.8, abs=EXACT)
    bed = track_bed_on_deck(cut, top)
    assert set(bed.plane) == {"track"} and "formation" not in bed.link_code
    assert bed.code.count("rail_head") == 2
    linked = sorted({int(k) for pair in np.asarray(bed.links).reshape(-1, 2) for k in pair})
    assert float(np.min(bed.height[linked])) == pytest.approx(RAIL - 0.8, abs=1e-6)
    assert float(np.min(bed.height)) == pytest.approx(RAIL - 0.8, abs=1e-6)
    # the toes move down their slope: the shoulder (1.7 m, 0.2 m under the rail) to the old toe (2.375 m,
    # 0.65 m under) carried on to 0.8 m under the rail
    toes = sorted(float(abs(y)) for y, h in zip(bed.offset, bed.height, strict=True) if abs(h - top) < 1e-9)
    assert toes == pytest.approx([1.7 + 0.675 * (0.6 / 0.45)] * 2, abs=1e-9)
    assert bed.cut_area == cut.cut_area and bed.flags == cut.flags
    assert np.array_equal(bed.ground_offset, cut.ground_offset)
    for station in (1205.0, 1210.0, 1390.0, 1500.0):  # on the abutments, at their faces, beyond the bridge
        assert deck_top_at(bridge, params, alignment, 1200.0, 1400.0, station) is None
    tunnel = family("tunnel_single_track.yaml")
    assert deck_top_at(tunnel, resolve(tunnel), alignment, 1200.0, 1400.0, 1300.0) is None


def test_the_track_bed_keeps_its_points_where_the_section_has_them_and_its_links_matched():
    alignment = track()
    cut = section_at(ballasted(alignment), 1300.0)
    bed = track_bed_on_deck(cut, RAIL - 0.8)
    assert len(bed.offset) == len(bed.code) == len(bed.key) == len(bed.plane) == len(bed.height)
    assert len(bed.link_code) == len(bed.link_key) == len(np.asarray(bed.links).reshape(-1, 2))
    kept = {key: (y, h) for key, y, h in zip(cut.key, cut.offset, cut.height, strict=True)}
    for key, plane, y, h in zip(bed.key, bed.plane, bed.offset, bed.height, strict=True):
        assert plane == "track" and key in kept
        if abs(h - (RAIL - 0.8)) > 1e-9:  # every point but the toes is where the section has it
            assert (y, h) == kept[key]
