"""T-282 criteria 1 and 3 on the pure package: a route's length against the closed formula, the types, the
rule that connects, the section of a trench, the checks and the measures."""

from __future__ import annotations

import math

import numpy as np
import pytest

from coypu_design.cables import checks
from coypu_design.cables.cable import LOOP, Cable, Consumer, connections, run_of
from coypu_design.cables.checks import (
    CableFact,
    CableView,
    Foundation,
    StructureRange,
    check,
)
from coypu_design.cables.measures import measures_of
from coypu_design.cables.mesh import cable_line, cable_tube, route_meshes, sweep
from coypu_design.cables.path import ALONG, CROSS, POINTS, Piece, lay_out
from coypu_design.cables.route_type import load_route_type
from coypu_design.cables.section import CABLE_RADIUS_M, Laid, cuts_of, parts_of, places, side_by_side
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.geometry.arc import CircularArc
from coypu_kernel.geometry.cant import CantProfile
from coypu_kernel.geometry.horizontal import HorizontalAlignment
from coypu_kernel.geometry.line import Line
from coypu_kernel.geometry.vertical import VerticalAlignment
from coypu_kernel.messages import MessageError
from coypu_server.cable_scene import builtin_types

RADIUS = 200.0
GRADE = 0.02
LENGTH_TOL = 1e-3  # criterion 1
LIMITS = {
    checks.COVER: 0.5,
    checks.UNDER_TRACK_COVER: 1.0,
    checks.SEPARATION: 0.05,
    checks.TRACK_DISTANCE: 2.0,
    checks.FOUNDATION_DISTANCE: 0.5,
}
TYPES = {entry.type.name: entry.type for entry in builtin_types()}


def track() -> Alignment:
    """100 m straight to the east, then 100 m of a left curve of 200 m, on a grade of 20 per mille."""
    horizontal = HorizontalAlignment(
        (Line(0.0, 0.0, 0.0, 100.0), CircularArc(100.0, 0.0, 0.0, 100.0, 1.0 / RADIUS))
    )
    vertical = VerticalAlignment(np.array([0.0, 200.0]), np.array([100.0, 100.0 + 200.0 * GRADE]))
    return Alignment(horizontal, vertical, CantProfile(np.array([0.0]), np.array([0.0])))


def along(s_from=0.0, s_to=200.0, offset=3.0, kind="trench_cable", **rest) -> Piece:
    return Piece(ALONG, kind, alignment_id="t", s_from=s_from, s_to=s_to, offset=offset, **rest)


def laid(*pieces, ground=None):
    return lay_out(pieces, TYPES, {"t": track()}, ground)


def cable(name="W1", system="power_lv", **rest) -> Cable:
    return Cable(name=name, system=system, route_id="r", **rest)


def fact(path, cable_id="c1", system="power_lv", has=(True, True), **rest) -> CableFact:
    item = cable(name=cable_id, system=system, **rest)
    return CableFact(cable_id, item, run_of(item, path, None, None), *has)


@pytest.mark.parametrize("offset", [3.0, -5.0])
def test_the_length_beside_a_line_and_an_arc_on_a_grade_is_the_closed_formula(offset):
    path = laid(along(20.0, 180.0, offset))
    straight = 80.0 * math.hypot(1.0, GRADE)
    curved = 80.0 * math.hypot(1.0 - offset / RADIUS, GRADE)
    assert path.length == pytest.approx(straight + curved, abs=LENGTH_TOL)


def test_a_cable_has_the_length_of_its_route_the_slack_and_the_percentage():
    path = laid(along(20.0, 80.0))
    item = cable(slack_m=2.0, extra_pct=10.0)
    s = 60.0 * math.hypot(1.0, GRADE)
    run = run_of(item, path, (30.0, 9.0), (70.0, -4.0))
    assert run.start == pytest.approx(10.0 * math.hypot(1.0, GRADE), abs=0.05)
    assert run.route_m == pytest.approx(s * 40.0 / 60.0, abs=0.05)
    assert run.length_m == pytest.approx((run.route_m + 4.0) * 1.1, abs=1e-9)
    assert run_of(item, path, None, None).route_m == pytest.approx(s, abs=LENGTH_TOL)


def test_a_crossing_joins_two_sides_and_lies_under_the_rail():
    cross = Piece(CROSS, "crossing_pipes", alignment_id="t", s_from=50.0, y_from=3.0, y_to=-3.0)
    path = laid(along(0.0, 50.0), cross, along(50.0, 100.0, -3.0))
    assert [s.form for s in path.stretches] == ["trench", "under_track", "trench"]
    values = TYPES["crossing_pipes"].values
    depth = values["sleeper_depth_m"] + values["depth_m"]
    assert depth == pytest.approx(1.5)
    middle = path.at(path.stretches[1].end - 3.0)
    assert middle[1] == pytest.approx(0.0, abs=0.01)
    assert 101.0 - middle[2] == pytest.approx(depth - values["pipe_diameter_m"] / 2.0, abs=0.12)
    ends = [(s.start, s.end) for s in path.stretches]
    assert ends[0][1] == ends[1][0] and ends[1][1] == ends[2][0]


def test_a_free_route_takes_the_ground_and_a_gone_design_is_reported():
    free = Piece(POINTS, "trench_cable", points=((0.0, 50.0), (30.0, 90.0)))
    gone = Piece(ALONG, "trench_cable", alignment_id="gone", s_to=10.0)
    path = laid(free, gone, ground=lambda e, n: 200.0 + 0.1 * np.asarray(e))
    assert path.length == pytest.approx(math.hypot(50.0, 3.0), abs=LENGTH_TOL)
    assert path.missing == (1,)
    assert path.stretches[0].surface[0] == pytest.approx(200.0)


def test_the_rule_connects_each_or_in_a_loop_and_nothing_twice():
    consumers = [Consumer("b", 20.0), Consumer("a", 10.0), Consumer("c", 30.0)]
    each = connections("x", consumers, ())
    assert each == (("x", "a"), ("x", "b"), ("x", "c"))
    assert connections("x", consumers, each) == ()
    ring = connections("x", consumers, (), LOOP)
    assert ring == (("x", "a"), ("a", "b"), ("b", "c"), ("c", "x"))
    assert connections("x", consumers, [(b, a) for a, b in ring], LOOP) == ()
    assert connections("x", consumers, [("x", "b")]) == (("x", "a"), ("x", "c"))


def test_the_section_cuts_the_trench_with_its_layers_and_cables():
    path = laid(along())
    cuts = cuts_of(path, "t", track(), 50.0)
    assert len(cuts) == 1
    parts = parts_of(cuts[0], [Laid("c1", "power_lv"), Laid("c2", "signalling")])
    assert [p.part for p in parts] == ["trench", "sand", "tiles", "tape", "cable", "cable"]
    values = TYPES["trench_cable"].values
    rings = [np.array(p.ring) for p in parts]
    surface = 101.0 - 0.7
    assert rings[0][:, 0].min() == pytest.approx(3.0 - values["width_m"] / 2.0)
    assert rings[0][:, 1].max() == pytest.approx(surface)
    assert rings[0][:, 1].min() == pytest.approx(surface - values["depth_m"])
    centres = [ring[:, 0].mean() for ring in rings[4:]]
    assert abs(centres[0] - centres[1]) == pytest.approx(values["spacing_m"])
    for ring in rings[4:]:
        assert rings[1][:, 1].min() < ring[:, 1].min() and ring[:, 1].max() < rings[1][:, 1].max()
        assert np.ptp(ring[:, 1]) == pytest.approx(2.0 * CABLE_RADIUS_M, rel=0.1)
    assert cuts_of(laid(along(60.0, 80.0)), "t", track(), 50.0) == ()


def view(path, facts=(), **rest) -> CableView:
    return CableView({"r": path}, facts, {"t": track()}, **rest)


def keys(found) -> list[str]:
    return [issue.key for issue in found[0]]


def _places(kind: str, lighting: int, signalling: int) -> tuple[list[float], list[float]]:
    cables = [Laid(f"l{k}", "lighting") for k in range(lighting)]
    cables += [Laid(f"s{k}", "signalling") for k in range(signalling)]
    found = places(TYPES[kind].form, TYPES[kind].values, side_by_side(cables))
    assert len(found) == lighting + signalling
    return found[:lighting], found[lighting:]


@pytest.mark.parametrize(
    "kind", ["trench_cable", "trench_footpath", "trench_deep", "crossing_pipes", "duct_three_pipes"]
)
@pytest.mark.parametrize(("lighting", "signalling"), [(1, 1), (5, 4), (1, 8), (8, 1)])
def test_power_and_control_cables_keep_their_distance_however_many_lie_there(kind, lighting, signalling):
    power, control = _places(kind, lighting, signalling)
    assert min(abs(a - b) for a in power for b in control) >= 0.1 - 1e-9  # the example packs' limit
    values = TYPES[kind].values
    edge = values["width_m"] / 2.0 if "width_m" in values else values["spacing_m"]
    assert max(abs(at) for at in power + control) <= edge - CABLE_RADIUS_M


def test_cables_of_one_kind_and_a_narrow_trough_share_the_width_evenly():
    alone, _none = _places("trench_cable", 9, 0)
    assert np.diff(alone) == pytest.approx([(0.35 - 4 * CABLE_RADIUS_M) / 8] * 8)
    power, control = _places("trough_concrete", 2, 2)
    assert control[0] - power[-1] == pytest.approx(0.04)
    assert control[-1] - power[0] <= 0.2 - 2 * 0.03 - 2 * CABLE_RADIUS_M + 1e-9


def test_a_sound_route_has_no_issue_and_a_pack_without_limits_says_so():
    path = laid(along(offset=4.0))
    sound = view(path, [fact(path), fact(path, "c2", "signalling")])
    assert check(sound, LIMITS) == ((), ())
    issues, missing = check(sound, {})
    assert issues == () and missing == tuple(checks.LIMITS)


def test_each_check_fires():
    shallow = laid(along(offset=4.0, parameters=(("depth_m", 0.45), ("tape_depth_m", 0.1))))
    assert keys(check(view(shallow), LIMITS)) == ["cable.shallow"]
    near = laid(along(offset=1.8))
    issues, _missing = check(view(near), LIMITS)
    assert [i.key for i in issues] == ["cable.near_track"]
    assert issues[0].args["value"] == pytest.approx(1.8 - 0.175)
    path = laid(along(offset=4.0))
    pair = [fact(path), fact(path, "c2", "signalling")]
    assert keys(check(view(path, pair), {**LIMITS, checks.SEPARATION: 0.3})) == ["cable.too_close"]
    same = [fact(path), fact(path, "c2", "lighting")]
    assert keys(check(view(path, same), {**LIMITS, checks.SEPARATION: 0.3})) == []
    assert keys(check(view(path, [fact(path, has=(True, False))]), LIMITS)) == ["cable.missing_end"]
    mast = Foundation("m", "Mast", 50.0, 4.4)
    assert keys(check(view(path, foundations=[mast]), LIMITS)) == ["cable.near_foundation"]
    far = Foundation("m", "Mast", 50.0, 5.0)
    assert keys(check(view(path, foundations=[far]), LIMITS)) == []
    bridge = StructureRange("b", "Bridge", "bridge", "t", 40.0, 60.0)
    assert keys(check(view(path, structures=[bridge]), LIMITS)) == ["cable.across_structure"]
    trough = laid(along(offset=4.0, kind="trough_concrete"))
    assert keys(check(view(trough, structures=[bridge]), LIMITS)) == []


def test_the_measures_of_a_trench_and_a_crossing():
    path = laid(along(0.0, 100.0))
    length = 100.0 * math.hypot(1.0, GRADE)
    found = {m.code: m.value for m in measures_of(path.stretches[0])}
    assert found["trench.excavation"] == pytest.approx(length * 0.35 * 0.8, rel=1e-6)
    assert found["trench.tape"] == pytest.approx(length, rel=1e-6)
    cross = laid(Piece(CROSS, "crossing_pipes", alignment_id="t", s_from=50.0, y_from=3.0, y_to=-3.0))
    assert {m.code: m.value for m in measures_of(cross.stretches[0])}["pipe"] == pytest.approx(12.0)


def test_the_meshes_face_out_and_the_cable_reaches_its_object():
    pieces = [
        along(0.0, 60.0),
        along(60.0, 120.0, 3.0, "trough_concrete"),
        along(120.0, 200.0, 3.0, "aerial_poles"),
    ]
    path = laid(*pieces)
    meshes = route_meshes(path)
    assert set(meshes) == {"trench", "trough", "pole"}
    item = fact(path, from_id="a")
    line = cable_line(path, item, [item], {"a": np.array([0.0, 6.0, 101.0])})
    assert np.allclose(line[0], [0.0, 6.0, 101.0])
    for mesh in [*meshes.values(), cable_tube(line)]:
        corners = mesh.vertices[mesh.indices.reshape(-1, 3)]
        turned = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
        normals = mesh.normals[mesh.indices.reshape(-1, 3)].sum(axis=1)
        assert (np.einsum("ij,ij->i", turned, normals) > 0.0).mean() > 0.99
    assert len(meshes["pole"].vertices) == 16 * 3


def test_a_type_is_refused_with_its_key():
    text = "schema: coypu/cable_route/1\nname: x\nform: trench\nparameters: {width_m: 0.35}\n"
    with pytest.raises(MessageError) as caught:
        load_route_type(text, source="x")
    assert caught.value.key == "cable.parameter_missing"


def test_a_capped_sweep_is_closed_and_wound_outwards():
    """T-291: the trench an export writes bounds its volume; the app's own sweep keeps its open ends."""
    line = np.array([[0.0, 0.0, 200.0], [10.0, 0.0, 200.0], [10.0, 20.0, 201.0]])
    box = [(-0.2, -0.8), (0.2, -0.8), (0.2, 0.0), (-0.2, 0.0)][::-1]
    for capped, faces in ((False, 4 * 2 * 2), (True, 4 * 2 * 2 + 2 * 2)):
        mesh = sweep(line, box, capped=capped)
        triangles = mesh.indices.reshape(-1, 3)
        assert len(triangles) == faces and len(mesh.normals) == len(mesh.vertices)
        a, b, c = (mesh.vertices[triangles[:, k]] for k in range(3))
        out = np.cross(b - a, c - a)
        assert np.all(np.einsum("ij,ij->i", out, mesh.normals[triangles[:, 0]]) > 0.0)
        # the area vectors of a closed surface sum to zero
        assert bool(np.abs(out.sum(axis=0)).max() < 1e-9) is capped
