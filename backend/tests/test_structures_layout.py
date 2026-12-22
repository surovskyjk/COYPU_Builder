"""T-195 criterion 2: the structure families and the pure layout of each kind.

References are closed forms on a straight, level or graded synthetic track: equal spans are
`L / ceil(L / max)`, a pier runs from the soffit (rail less formation depth less deck depth) to the ground
less the foundation depth, a tunnel's cover is the ground less the crown, a culvert's ends lie at the toes
over the cosine of the skew plus the extension.
"""

from __future__ import annotations

import hashlib
import math
from dataclasses import replace
from importlib import resources

import numpy as np
import pytest

from coypu_design.alignment.alignment_design import PI, VPI, AlignmentDesign, evaluate_full
from coypu_design.sections.evaluate import CorridorDesign
from coypu_design.sections.sweep import sweep
from coypu_design.structures import earthworks as structure_earthworks
from coypu_design.structures.family import StructureError, load_family, resolve
from coypu_design.structures.layout import LOW_COVER, NO_CORRIDOR, TOO_LONG, layout, span_stations
from coypu_design.structures.mesh import structure_mesh
from coypu_kernel.modes import Mode
from test_sections import PHASE_ONE, load, whole

PACKAGE = resources.files("coypu_design.structures")
CATALOGUE = sorted(
    item.name for item in PACKAGE.joinpath("catalogue").iterdir() if item.name.endswith(".yaml")
)
HEADER = (
    "# An example structure family shipped with COYPU Builder. Its values are round, plausible numbers "
    "made up\n# for this file: they are not taken from any standard or rule book."
)
SPAN_TOL = 1e-9  # criterion 2


def family(name: str):
    text = PACKAGE.joinpath("catalogue", name).read_bytes().decode("utf-8")
    return load_family(text, source=name)


def track(length: float = 1000.0, grade: float = 0.0, start: float = 1000.0, elevation: float = 200.0):
    """A straight east-going track from station `start`, rising `grade` (m per m)."""
    design = AlignmentDesign(
        id="t",
        name="T",
        mode=Mode.HEAVY_RAIL,
        station_start=start,
        pis=(PI(0.0, 0.0, None), PI(length, 0.0, None)),
        vpis=(VPI(start, elevation), VPI(start + length, elevation + grade * length)),
    )
    return evaluate_full(design).alignment


def level_ground(height: float):
    return lambda s: np.full(len(np.asarray(s)), height)


# --- the families -----------------------------------------------------------------------------------------


@pytest.mark.parametrize("name", CATALOGUE)
def test_built_in_families_load_and_say_they_are_made_up_examples(name):
    raw = PACKAGE.joinpath("catalogue", name).read_bytes()
    text = raw.decode("utf-8")
    loaded = family(name)
    assert text.startswith(HEADER)
    assert b"\r" not in raw
    assert loaded.name == name.removesuffix(".yaml")
    assert loaded.sha256 == hashlib.sha256(raw).hexdigest()
    assert resolve(loaded) == loaded.defaults


def test_the_catalogue_has_its_bridges_tunnels_culverts_underpasses_and_walls():
    forms = sorted((family(name).kind, family(name).form) for name in CATALOGUE)
    assert forms == [
        ("bridge", "bridge"),
        ("bridge", "bridge"),
        ("culvert", "culvert"),
        ("culvert", "culvert"),
        ("culvert", "underpass"),
        ("culvert", "underpass"),
        ("tunnel", "bored"),
        ("tunnel", "bored"),
        ("tunnel", "bored"),  # T-269: `tunnel_single_track_lined`, with its lining's thickness
        ("tunnel", "cut_and_cover"),
        ("wall", "noise"),
        ("wall", "retaining"),
    ]


def test_a_family_missing_a_parameter_or_given_an_unknown_one_is_refused_by_key():
    text = PACKAGE.joinpath("catalogue", "bridge_beam_spans_max30.yaml").read_bytes().decode("utf-8")
    with pytest.raises(StructureError) as missing:
        load_family(text.replace("  max_span_m: 30\n", ""))
    assert missing.value.key == "structure.parameter_missing"
    with pytest.raises(StructureError) as unknown:
        resolve(load_family(text), {"pier_count": 3.0})
    assert unknown.value.key == "structure.unknown_parameter"
    with pytest.raises(StructureError) as bad:
        resolve(load_family(text), {"max_span_m": 0.0})
    assert bad.value.key == "structure.parameter"


# --- bridges ----------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("length", "max_span", "count"), [(280.0, 30.0, 10), (60.0, 30.0, 2), (61.0, 30.0, 3)]
)
def test_span_stations_are_equal_and_as_few_as_fit(length, max_span, count):
    supports = span_stations(1010.0, 1010.0 + length, max_span)
    spans = np.diff(supports)
    assert len(spans) == count == math.ceil(length / max_span - 1e-12)
    assert np.all(np.abs(spans - length / count) <= SPAN_TOL)
    assert np.all(spans <= max_span + SPAN_TOL)
    assert supports[0] == 1010.0 and abs(supports[-1] - (1010.0 + length)) <= SPAN_TOL


def test_a_bridge_has_equal_spans_and_piers_from_soffit_to_ground_less_foundation():
    bridge = family("bridge_beam_spans_max30.yaml")
    params = resolve(bridge)
    grade = 0.004
    alignment = track(grade=grade)
    ground = level_ground(185.0)
    s0, s1 = 1100.0, 1400.0
    laid = layout(bridge, params, alignment, ground, s0, s1)
    c0, c1 = s0 + 10.0, s1 - 10.0
    assert laid.cleared == (c0, c1)
    assert laid.abutments == ((s0, c0), (c1, s1))
    count = math.ceil((c1 - c0) / 30.0)
    assert len(laid.spans) == count == 10
    assert max(laid.spans) - min(laid.spans) <= SPAN_TOL
    assert abs(laid.spans[0] - (c1 - c0) / count) <= SPAN_TOL
    assert len(laid.piers) == count - 1
    below = 0.8 + 2.0  # the formation depth and the deck's depth
    for k, pier in enumerate(laid.piers, start=1):
        station = c0 + k * (c1 - c0) / count
        assert abs(pier.station - station) <= SPAN_TOL
        assert abs(pier.top_h - (200.0 + grade * (station - 1000.0) - below)) <= 1e-9
        assert pier.ground_h == 185.0
        assert pier.bottom_h == 185.0 - 4.0
    assert all(c0 < pier.station < c1 for pier in laid.piers)  # no pier stands at an abutment
    soffit = dict(laid.soffit)
    assert abs(soffit[c0] - (200.0 + grade * (c0 - 1000.0) - below)) <= 1e-9
    assert laid.warnings == ()


def test_a_bridge_family_limited_to_one_span_refuses_a_longer_deck():
    frame = family("bridge_frame_single_span.yaml")
    params = resolve(frame)
    alignment = track()
    laid = layout(frame, params, alignment, level_ground(190.0), 1100.0, 1132.0)
    assert laid.spans == (20.0,) and laid.piers == ()
    with pytest.raises(StructureError) as long:
        layout(frame, params, alignment, level_ground(190.0), 1100.0, 1140.0)
    assert long.value.key == TOO_LONG


def test_a_range_shorter_than_its_ends_or_off_the_track_is_refused():
    bridge = family("bridge_beam_spans_max30.yaml")
    params = resolve(bridge)
    alignment = track()
    with pytest.raises(StructureError) as short:
        layout(bridge, params, alignment, level_ground(190.0), 1100.0, 1115.0)
    assert short.value.key == structure_earthworks.TOO_SHORT
    with pytest.raises(StructureError) as outside:
        layout(bridge, params, alignment, level_ground(190.0), 900.0, 1200.0)
    assert outside.value.key == structure_earthworks.STATION_RANGE


# --- tunnels ----------------------------------------------------------------------------------------------


def test_a_tunnel_has_portals_and_warns_of_low_cover_only_where_the_ground_is_low():
    tunnel = family("tunnel_single_track.yaml")
    params = resolve(tunnel)
    alignment = track()
    crown = 200.0 + 7.0

    def ground(s):
        s = np.asarray(s, dtype=np.float64)
        return np.where((s >= 1300.0) & (s <= 1340.0), crown + 3.0, crown + 20.0)

    laid = layout(tunnel, params, alignment, ground, 1200.0, 1500.0)
    assert laid.portals == ((1200.0, 1215.0), (1485.0, 1500.0))
    assert laid.cleared == (1215.0, 1485.0)
    assert dict(laid.crown)[1250.0] == crown
    (low,) = laid.warnings
    assert low.key == LOW_COVER
    assert (low.station_from, low.station_to) == (1300.0, 1340.0)
    assert dict(low.args) == {"cover_m": 3.0, "needed_m": 8.0}
    deep = layout(tunnel, params, alignment, level_ground(crown + 20.0), 1200.0, 1500.0)
    assert deep.warnings == ()


# --- culverts ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize("skew", [0.0, 30.0, -20.0])
def test_a_culvert_runs_through_its_skew_out_to_the_toes_plus_its_extension(skew):
    culvert = family("culvert_box_2x2.yaml")
    params = resolve(culvert, {"skew_deg": skew})
    alignment = track()
    toes = (11.0, -9.0)
    laid = layout(culvert, params, alignment, level_ground(190.0), 1500.0, 1510.0, toes=toes)
    c = laid.culvert
    assert c is not None and c.station == 1505.0
    cos = math.cos(math.radians(skew))
    assert abs(c.u_left - (11.0 / cos + 1.0)) <= 1e-12
    assert abs(c.u_right - (-9.0 / cos - 1.0)) <= 1e-12
    assert abs(laid.length_m - (20.0 / cos + 2.0)) <= 1e-9
    left = np.array(c.end(c.u_left))
    centre = np.array(c.centre)
    # the track runs east: square to it is north, and a positive skew turns the culvert towards the east
    direction = (left - centre) / np.linalg.norm(left - centre)
    assert np.allclose(direction, [-math.sin(math.radians(skew)), math.cos(math.radians(skew))], atol=1e-12)
    across = abs(float(left[1] - centre[1]))
    assert abs(across - (11.0 + cos * 1.0)) <= 1e-9  # the toe, square to the track, plus the extension


def test_a_culvert_without_the_corridors_toes_says_so():
    culvert = family("culvert_pipe_1_2.yaml")
    laid = layout(culvert, resolve(culvert), track(), level_ground(190.0), 1500.0, 1502.0)
    assert laid.culvert is None and laid.warnings[0].key == NO_CORRIDOR


# --- walls ------------------------------------------------------------------------------------------------


def test_a_wall_stands_on_its_side_from_the_formation_edge_to_the_ground_plus_freeboard():
    wall = family("retaining_wall_l.yaml")
    params = resolve(wall)
    alignment = track()
    s0, s1 = 1200.0, 1260.0
    clear = structure_earthworks.clearances(wall, params, s0, s1)
    design = CorridorDesign(
        alignment,
        (whole(alignment, load(PHASE_ONE)),),
        heights=lambda e, n: (np.full(len(e), 190.0), np.zeros(len(e), dtype=np.int16)),
        structures=clear,
    )
    sections = sweep(design, stations=np.arange(1180.0, 1281.0, 10.0)).sections
    laid = layout(wall, params, alignment, level_ground(190.0), s0, s1, sections=sections)
    assert [row.station for row in laid.wall] == [1200.0 + 10.0 * k for k in range(7)]
    for row in laid.wall:
        assert row.offset == 3.0  # the formation edge of the left side
        assert row.bottom_h == 190.0
        assert abs(row.top_h - (200.0 - 0.8 + 0.5)) <= 1e-9  # the formation edge plus the freeboard


# --- meshes -----------------------------------------------------------------------------------------------


@pytest.mark.parametrize("name", CATALOGUE)
def test_every_family_meshes_with_unit_normals_and_triangles_in_range(name):
    item = family(name)
    params = resolve(item)
    alignment = track()
    s0, s1 = {"culvert": (1500.0, 1510.0)}.get(item.kind, (1100.0, 1400.0))
    if name == "bridge_frame_single_span.yaml":
        s0, s1 = 1100.0, 1130.0
    sections = ()
    if item.kind == "wall":
        design = CorridorDesign(
            alignment,
            (whole(alignment, load(PHASE_ONE)),),
            heights=lambda e, n: (np.full(len(e), 190.0), np.zeros(len(e), dtype=np.int16)),
            structures=structure_earthworks.clearances(item, params, s0, s1),
        )
        sections = sweep(design, stations=np.arange(s0, s1 + 1.0, 10.0)).sections
    laid = layout(item, params, alignment, level_ground(190.0), s0, s1, toes=(10.0, -10.0), sections=sections)
    mesh = structure_mesh(item, params, alignment, laid)
    assert mesh.triangle_count > 0
    assert np.all(np.isfinite(mesh.vertices))
    assert np.allclose(np.linalg.norm(mesh.normals, axis=1), 1.0, atol=1e-9)
    assert mesh.indices.min() >= 0 and mesh.indices.max() < len(mesh.vertices)


@pytest.mark.parametrize("reverse", [False, True])
def test_a_swept_outline_faces_out_whichever_way_the_family_draws_it(reverse):
    bridge = family("bridge_beam_spans_max30.yaml")
    if reverse:
        bridge = replace(bridge, deck=bridge.deck[::-1])
    params = resolve(bridge)
    alignment = track()
    laid = layout(bridge, params, alignment, level_ground(185.0), 1100.0, 1400.0)
    laid = replace(laid, piers=(), abutment_faces=())  # the deck alone
    mesh = structure_mesh(bridge, params, alignment, laid)
    centres = mesh.vertices.reshape(-1, 3, 3).mean(axis=1)
    out = centres - np.array([0.0, 0.0, 200.0 - 0.8 - 1.0])  # from the deck's middle, square to the track
    out[:, 0] = 0.0
    assert np.all(np.sum(out * mesh.normals[::3], axis=1) > 0.0)
