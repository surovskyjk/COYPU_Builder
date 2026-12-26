"""T-178 Part A: derived parallel tracks (ADR 0015 §8).

The geometry is proved against independent references: the straights by the closed-form distance between
parallel lines, the arcs by their centres and radii, and the whole track by the kernel's projection of the
reference, sampled every metre. The commands are proved over IPC: a derived track follows an edit of its
reference in the same command and the same undo, a reference edit it cannot follow is refused as a whole, a
detached track keeps its geometry, and `variant.create` copies a reference with its derived tracks.
"""

from __future__ import annotations

import json
import math
import sqlite3
import time
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from websockets.asyncio.client import connect

from coypu_design.alignment import pi_solver
from coypu_design.alignment.alignment_design import (
    PI,
    VPI,
    AlignmentDesign,
    CurveCant,
    Infeasible,
    TransitionSpec,
    evaluate_full,
)
from coypu_design.alignment.derive import derive
from coypu_design.alignment.edits import move_pi
from coypu_design.alignment.parallel import (
    LEFT,
    RIGHT,
    SHIFT_TOL_M,
    CantOverride,
    DerivedTrack,
    SpacingOverride,
    SpacingRule,
    WideningRow,
    cross_stations,
    derive_parallel,
    derive_parallel_full,
    project_stations,
    regenerate,
    solve_length,
)
from coypu_document import coypub, design_codec
from coypu_io_landxml.reader import read_landxml, to_alignment
from coypu_kernel.crs import points_to_godot
from coypu_kernel.geometry.arc import CircularArc
from coypu_kernel.geometry.line import Line
from coypu_kernel.lrs import frames
from coypu_kernel.modes import Mode
from coypu_kernel.sampling import bake_frame_table
from coypu_server import templates as server_templates
from coypu_server.app import serve
from fixtures.synthetic.project_wire import Client, _kralupy
from test_design_commands import _end_move

D = 4.0
E = 0.2
WIDENING = (WideningRow(600.0, E),)
LINE_TOL_M = 1e-9  # the closed-form distance between a reference straight and its offset
SAMPLED_TOL_M = 1e-6  # criterion 1: the sampled spacing on straights and arcs
CENTRE_TOL_M = 1e-9  # criterion 2
RADIUS_TOL_M = 1e-9
TRANSITION_BAND_M = 0.005  # measured: the spacing over a transition stays within 1.9 mm below d
SYNTHETIC_PROFILE_M = 0.002  # 8.6 mm before T-309's second round
KRALUPY_PROFILE_M = 0.001  # T-178 item 5; 17.1 mm (left) and 17.3 mm (right) before T-309's second round
EXTENT_TOL_M = 1e-3  # a derived curve end against the independently projected reference curve end
OVERLAP_EPS_M = 1e-9  # vertical_design's
WIRE_STATION_TOL_M = 2.5e-3
WIRE_POSITION_TOL_M = 1e-3
LANDXML_POSITION_TOL_M = 1e-6
REGEN_TOL_M = 1e-9  # outside the derived span: frames of before at stations shifted by Δ
COMMIT_BUDGET_IPC_MS = 300.0


def _reference(station_start: float = 1000.0) -> AlignmentDesign:
    """Four curves: a clothoid curve to the left, a Bloss curve and a cubic-parabola curve to the right, then
    a clothoid curve to the left. R ≤ 600 m at the first two, so the widening applies there and not at the
    others. The second curve's cant has an explicit entry ramp."""
    return AlignmentDesign(
        id="reference",
        name="Reference",
        mode=Mode.HEAVY_RAIL,
        station_start=station_start,
        pis=(
            PI(0.0, 0.0, None),
            PI(1000.0, 0.0, 500.0, TransitionSpec("clothoid", 100.0), TransitionSpec("clothoid", 120.0)),
            PI(1800.0, 700.0, 600.0, TransitionSpec("bloss", 140.0), TransitionSpec("bloss", 140.0)),
            PI(
                2900.0,
                800.0,
                900.0,
                TransitionSpec("cubic_parabola", 110.0),
                TransitionSpec("cubic_parabola", 90.0),
            ),
            PI(3700.0, 300.0, 700.0, TransitionSpec("clothoid", 80.0), TransitionSpec("clothoid", 80.0)),
            PI(4900.0, 400.0, None),
        ),
        vpis=(
            VPI(station_start, 200.0),
            VPI(station_start + 500.0, 202.0, 20000.0),
            VPI(station_start + 4600.0, 214.0, 20000.0),
            VPI(station_start + 5200.0, 213.0),
        ),
        cant=(CurveCant(1, 80.0), CurveCant(2, 60.0, ramp_in=(140.0, "linear"))),
    )


def _derived(reference: AlignmentDesign, rule: SpacingRule, side: int):
    result = derive_parallel_full(reference, rule, side)
    assert not isinstance(result, Infeasible), result
    return result


def _arcs(alignment) -> list[CircularArc]:
    return [seg for seg in alignment.horizontal.segments if isinstance(seg, CircularArc)]


def _lines(alignment) -> list[Line]:
    return [seg for seg in alignment.horizontal.segments if isinstance(seg, Line)]


def _centre(arc: CircularArc) -> np.ndarray:
    h = arc.heading_start
    return np.array([arc.start_x - math.sin(h) / arc.curvature, arc.start_y + math.cos(h) / arc.curvature])


def _sampled(reference, derived):
    """Every metre of the reference: its station, the element kinds of both tracks there, the distance to the
    derived track (the kernel's projection), and the derived station."""
    rh, dh = reference.horizontal, derived.horizontal
    s = np.arange(rh.stations[0], rh.station_end, 1.0)
    sd, y = project_stations(dh, rh.point(s))
    ref_kind = np.array([rh.segments[i].kind for i in rh.segment_index(s)])
    der_kind = np.array([dh.segments[i].kind for i in dh.segment_index(sd)])
    return s, ref_kind, der_kind, np.abs(y), sd


# --- criterion 1 and 2: the geometry ----------------------------------------------------------------------


@pytest.mark.parametrize("side", [LEFT, RIGHT])
def test_offset_straights_are_parallel_at_the_spacing_in_closed_form(side):
    reference = evaluate_full(_reference()).alignment
    derived = _derived(_reference(), SpacingRule(D), side).alignment
    ref_lines, der_lines = _lines(reference), _lines(derived)
    assert len(ref_lines) == len(der_lines) == 5
    for ref, der in zip(ref_lines, der_lines, strict=True):
        assert abs(math.remainder(der.heading_start - ref.heading_start, 2 * math.pi)) < 1e-12
        normal = np.array([-math.sin(ref.heading_start), math.cos(ref.heading_start)])
        offset = float(np.dot([der.start_x - ref.start_x, der.start_y - ref.start_y], normal))
        assert offset == pytest.approx(side * D, abs=LINE_TOL_M)


@pytest.mark.parametrize("side", [LEFT, RIGHT])
@pytest.mark.parametrize("widening", [(), WIDENING], ids=["d", "d+e"])
def test_spacing_sampled_every_metre_on_straights_and_arcs(side, widening):
    """Criterion 1: d on the straights, and d + e in the arcs the widening applies to (R ≤ 600 m), within
    1e-6 m, where both tracks are on a straight or both on an arc. Over the transitions the spacing moves
    between the two (the deviation profile is in the report)."""
    reference = evaluate_full(_reference()).alignment
    derived = _derived(_reference(), SpacingRule(D, widening), side).alignment
    s, ref_kind, der_kind, distance, _ = _sampled(reference, derived)
    straight = (ref_kind == "line") & (der_kind == "line")
    assert straight.sum() > 2500
    np.testing.assert_allclose(distance[straight], D, rtol=0.0, atol=SAMPLED_TOL_M)
    arcs = _arcs(reference)
    arc = (ref_kind == "arc") & (der_kind == "arc")
    radius = np.abs(1.0 / reference.horizontal.curvature(s[arc]))
    expected = D + np.where(radius <= 600.0 + 1e-6, E if widening else 0.0, 0.0)
    assert len(arcs) == 4 and arc.sum() > 1000
    np.testing.assert_allclose(distance[arc], expected, rtol=0.0, atol=SAMPLED_TOL_M)
    transition = ~(straight | arc)
    band_top = D + (E if widening else 0.0) + SAMPLED_TOL_M
    assert np.all(distance[transition] >= D - TRANSITION_BAND_M)
    assert np.all(distance[transition] <= band_top)


@pytest.mark.parametrize("side", [LEFT, RIGHT])
@pytest.mark.parametrize("widening", [(), WIDENING], ids=["d", "d+e"])
def test_each_derived_arc_is_concentric_with_its_reference_arc(side, widening):
    """Criterion 2: the centres coincide within 1e-9 m, and the radius is R ∓ (d + e)."""
    reference = evaluate_full(_reference())
    derived = _derived(_reference(), SpacingRule(D, widening), side)
    ref_arcs, der_arcs = _arcs(reference.alignment), _arcs(derived.alignment)
    assert len(ref_arcs) == len(der_arcs) == 4
    for ref, der in zip(ref_arcs, der_arcs, strict=True):
        assert float(np.hypot(*(_centre(ref) - _centre(der)))) <= CENTRE_TOL_M
        radius = 1.0 / abs(ref.curvature)
        inside = side == math.copysign(1.0, ref.curvature)
        width = D + (E if widening and radius <= 600.0 + 1e-6 else 0.0)
        expected = radius - width if inside else radius + width
        assert 1.0 / abs(der.curvature) == pytest.approx(expected, abs=RADIUS_TOL_M)


def test_derived_pis_lie_on_the_bisector_at_d_over_cos_half_deflection():
    reference = _reference()
    design = _derived(reference, SpacingRule(D), LEFT).design
    for k in range(1, len(reference.pis) - 1):
        a, p, b = (np.array([q.e, q.n]) for q in reference.pis[k - 1 : k + 2])
        u_in, u_out = (p - a) / np.linalg.norm(p - a), (b - p) / np.linalg.norm(b - p)
        turn = math.acos(float(np.clip(np.dot(u_in, u_out), -1.0, 1.0)))
        moved = np.array([design.pis[k].e, design.pis[k].n]) - p
        assert float(np.linalg.norm(moved)) == pytest.approx(D / math.cos(turn / 2.0), abs=1e-9)
        n_in, n_out = np.array([-u_in[1], u_in[0]]), np.array([-u_out[1], u_out[0]])
        assert float(np.dot(moved, n_in)) == pytest.approx(D, abs=1e-9)
        assert float(np.dot(moved, n_out)) == pytest.approx(D, abs=1e-9)


@pytest.mark.parametrize("side", [LEFT, RIGHT])
def test_the_transitions_keep_their_kinds_and_their_shifts_meet_the_centre_condition(side):
    """p′ = p + e on the inside and p − e on the outside, each solved within SHIFT_TOL_M; the kinds are the
    reference's, and the lengths are solved, not copied."""
    reference = _reference()
    design = _derived(reference, SpacingRule(D, WIDENING), side).design
    points = np.array([[p.e, p.n] for p in reference.pis])
    for k in range(1, len(reference.pis) - 1):
        ref_pi, der_pi = reference.pis[k], design.pis[k]
        sigma, _ = pi_solver.deflection(points[k] - points[k - 1], points[k + 1] - points[k])
        e = E if ref_pi.radius <= 600.0 else 0.0
        sign = 1.0 if side == sigma else -1.0
        for ref_spec, der_spec in ((ref_pi.entry, der_pi.entry), (ref_pi.exit, der_pi.exit)):
            assert der_spec.kind == ref_spec.kind
            assert der_spec.length != ref_spec.length
            p_ref = pi_solver.shift_and_offset(ref_spec.kind, ref_spec.length, ref_pi.radius)[0]
            p_der = pi_solver.shift_and_offset(der_spec.kind, der_spec.length, der_pi.radius)[0]
            assert p_der == pytest.approx(p_ref + sign * e, abs=1e-9)


def test_the_length_solve_reaches_its_shift_within_the_tolerance():
    for kind in ("clothoid", "bloss", "cubic_parabola"):
        target = 0.75
        length = solve_length(kind, 480.0, target, 50.0, 2.0 * 480.0 * 0.5)
        assert length is not None
        assert abs(pi_solver.shift_and_offset(kind, length, 480.0)[0] - target) <= SHIFT_TOL_M
    assert solve_length("clothoid", 480.0, 50.0, 10.0, 20.0) is None
    assert solve_length("clothoid", 480.0, 0.0, 10.0, 20.0) == 0.0


def test_the_widening_row_with_the_smallest_radius_at_or_above_r_applies():
    rule = SpacingRule(D, (WideningRow(1000.0, 0.1), WideningRow(400.0, 0.3), WideningRow(600.0, 0.2)))
    assert rule.widening_at(350.0) == 0.3
    assert rule.widening_at(400.0) == 0.3
    assert rule.widening_at(500.0) == 0.2
    assert rule.widening_at(999.0) == 0.1
    assert rule.widening_at(1500.0) == 0.0


def test_the_stations_start_at_the_reference_start_and_the_cant_is_copied():
    reference = _reference()
    evaluation = _derived(reference, SpacingRule(D, cant=(CantOverride(3, 40.0),)), LEFT)
    design = evaluation.design
    assert evaluation.alignment.station_start == reference.station_start
    by_pi = {c.pi_index: c for c in design.cant}
    assert by_pi[1].cant_mm == 80.0 and by_pi[1].ramp_in == (None, None)
    assert by_pi[2].cant_mm == 60.0
    scaled = design.pis[2].entry.length * (140.0 / reference.pis[2].entry.length)
    assert by_pi[2].ramp_in == (scaled, "linear")
    assert by_pi[3].cant_mm == 40.0
    windows = {w[0]: w for w in evaluation.cant_windows}
    assert windows[1][3] - windows[1][2] == pytest.approx(design.pis[1].entry.length, abs=1e-9)


def _nearest_station(alignment, point: np.ndarray) -> float:
    """The station of the point of `alignment` nearest to `point`, by dense sampling and a parabola through
    the three samples about the minimum: independent of the Newton projection."""
    h = alignment.horizontal
    coarse = np.arange(h.stations[0], h.station_end, 1.0)
    best = coarse[np.argmin(np.hypot(*(h.point(coarse) - point).T))]
    fine = np.linspace(max(best - 1.0, h.stations[0]), min(best + 1.0, h.station_end), 2001)
    d2 = ((h.point(fine) - point) ** 2).sum(axis=1)
    i = int(np.clip(np.argmin(d2), 1, len(fine) - 2))
    a, b, c = d2[i - 1], d2[i], d2[i + 1]
    step = fine[1] - fine[0]
    return float(fine[i] + 0.5 * step * (a - c) / (a - 2 * b + c))


@pytest.mark.parametrize("side", [LEFT, RIGHT])
def test_the_vpis_sit_at_the_projected_stations_with_the_reference_heights(side):
    reference = evaluate_full(_reference())
    derived = _derived(_reference(), SpacingRule(D, WIDENING), side)
    ref_h = reference.alignment.horizontal
    own = [vpi for vpi in derived.design.vpis if not vpi.derived]
    assert len(derived.design.vpis) > len(own), "the joints of the plan have points of the derivation"
    for ref_vpi, der_vpi in zip(reference.design.vpis, own, strict=True):
        assert (der_vpi.height, der_vpi.kind) == (ref_vpi.height, ref_vpi.kind)
        assert (der_vpi.radius is None) == (ref_vpi.radius is None)
        point = ref_h.point(np.array([ref_vpi.station]))[0]
        assert der_vpi.station == pytest.approx(_nearest_station(derived.alignment, point), abs=1e-3)
    moved = [d.station - r.station for r, d in zip(reference.design.vpis, own, strict=True)]
    assert max(abs(x) for x in moved) > 0.01, "a VPI past the curves is not at the reference's station"


@pytest.mark.parametrize("side", [LEFT, RIGHT])
def test_the_profile_at_projected_cross_sections_is_reported(side):
    """Item 5 of the geometry: the heights at the projected cross-sections, on a profile that climbs through
    curves of 80 degrees. `tests/accuracy/test_parallel_heights.py` holds the same by a second method."""
    reference = evaluate_full(_reference()).alignment
    derived = _derived(_reference(), SpacingRule(D), side).alignment
    s, _, _, _, sd = _sampled(reference, derived)
    worst = float(np.abs(reference.vertical.elevation(s) - derived.vertical.elevation(sd)).max())
    assert 0.0 < worst <= SYNTHETIC_PROFILE_M


# --- criterion 4: refusals --------------------------------------------------------------------------------


def test_a_widening_that_needs_a_negative_transition_length_is_refused_naming_the_pi():
    short = _reference()
    pis = list(short.pis)
    pis[1] = replace(pis[1], entry=TransitionSpec("clothoid", 30.0))
    reference = replace(short, pis=tuple(pis))
    result = derive_parallel(reference, SpacingRule(D, WIDENING), RIGHT)
    assert isinstance(result, Infeasible)
    (item,) = [i for i in result.items if "negative transition length" in i.sentence]
    assert item.index == 1 and "PI 1" in item.sentence and "0.2 m" in item.sentence


def test_a_spacing_larger_than_the_smallest_inner_radius_is_refused_naming_the_pi():
    result = derive_parallel(_reference(), SpacingRule(520.0), LEFT)
    assert isinstance(result, Infeasible)
    named = [i for i in result.items if "reaches the centre" in i.sentence]
    assert [i.index for i in named] == [1]
    assert "PI 1" in named[0].sentence and "500 m" in named[0].sentence


def test_a_curve_without_transitions_takes_no_widening_on_the_inside():
    plain = _reference()
    pis = list(plain.pis)
    pis[1] = replace(pis[1], entry=TransitionSpec("none", 0.0), exit=TransitionSpec("none", 0.0))
    reference = replace(plain, pis=tuple(pis), cant=())
    assert not isinstance(derive_parallel(reference, SpacingRule(D), LEFT), Infeasible)
    result = derive_parallel(reference, SpacingRule(D, WIDENING), LEFT)
    assert isinstance(result, Infeasible)
    assert any("needs an entry transition" in i.sentence and i.index == 1 for i in result.items)


def test_station_range_overrides_are_refused_for_now_and_bad_rules_raise():
    result = derive_parallel(
        _reference(), SpacingRule(D, overrides=(SpacingOverride(1500.0, 1800.0, 5.0),)), LEFT
    )
    assert isinstance(result, Infeasible)
    assert "overrides" in result.items[0].sentence
    for bad in (lambda: SpacingRule(0.0), lambda: SpacingRule(math.nan), lambda: WideningRow(600.0, -0.1)):
        with pytest.raises(ValueError):
            bad()
    with pytest.raises(ValueError):
        derive_parallel(_reference(), SpacingRule(D), 0)


def test_a_third_track_derives_from_the_second_at_twice_the_spacing():
    second = _derived(_reference(), SpacingRule(D), LEFT)
    third = _derived(second.design, SpacingRule(D), LEFT).alignment
    reference = evaluate_full(_reference()).alignment
    s, ref_kind, der_kind, distance, _ = _sampled(reference, third)
    straight = (ref_kind == "line") & (der_kind == "line")
    np.testing.assert_allclose(distance[straight], 2 * D, rtol=0.0, atol=SAMPLED_TOL_M)
    for ref, der in zip(_arcs(reference), _arcs(third), strict=True):
        assert float(np.hypot(*(_centre(ref) - _centre(der)))) <= CENTRE_TOL_M


def test_the_station_cross_reference_and_its_inverse():
    reference = evaluate_full(_reference()).alignment
    derived = _derived(_reference(), SpacingRule(D), LEFT).alignment
    s = np.array([1100.0, 1500.0, 1950.0, 5000.0])
    to_reference, offsets = cross_stations(derived.horizontal, reference.horizontal, s)
    np.testing.assert_allclose(np.abs(offsets), D, rtol=0.0, atol=1e-6)
    assert np.all(offsets > 0.0), "the derived track lies to the left of the reference"
    back, inverse_offsets = cross_stations(reference.horizontal, derived.horizontal, to_reference)
    np.testing.assert_allclose(back, s, rtol=0.0, atol=1e-6)
    assert np.all(inverse_offsets < 0.0)


# --- the derived record in the row ------------------------------------------------------------------------


def test_the_derived_record_round_trips_in_the_row_and_a_plain_design_has_none():
    design = _reference()
    plain = design_codec.data_text(design, None)
    assert "derived" not in json.loads(plain)
    assert design_codec.derived_from_text(plain) is None
    record = DerivedTrack(
        "lineage-1",
        RIGHT,
        SpacingRule(D, WIDENING, (SpacingOverride(1.0, 2.0, 5.0),), (CantOverride(2, 35.0),)),
    )
    text = design_codec.data_text(design, None, record)
    assert design_codec.derived_from_text(text) == record
    assert design_codec.data_text(design_codec.data_from_text(text, design.id)[0], None, record) == text
    value = json.loads(text)
    value["derived"]["side"] = 2
    with pytest.raises(design_codec.DesignCodecError):
        design_codec.derived_from_text(json.dumps(value))
    value["derived"] = {"reference": "x", "side": 1}
    with pytest.raises(design_codec.DesignCodecError):
        design_codec.derived_from_text(json.dumps(value))


# --- the commands over IPC ------------------------------------------------------------------------------


@pytest.fixture
async def server():
    srv = await serve(host="127.0.0.1", port=0, allow_no_token=True)
    try:
        yield srv
    finally:
        srv.close()
        await srv.wait_closed()


@pytest.fixture
def server_url(server) -> str:
    port = server.sockets[0].getsockname()[1]
    return f"ws://127.0.0.1:{port}"


def _pi_dto(pi: PI) -> dict[str, Any]:
    out: dict[str, Any] = {"e": pi.e, "n": pi.n, "radius": pi.radius}
    for label, spec in (("entry", pi.entry), ("exit", pi.exit)):
        if spec.kind != "none":
            out[label] = {"kind": spec.kind, "length": spec.length}
    return out


def _create_params(design: AlignmentDesign) -> dict[str, Any]:
    return {
        "name": design.name,
        "pis": [_pi_dto(pi) for pi in design.pis],
        "vpis": [{"station": v.station, "height": v.height, "radius": v.radius} for v in design.vpis],
        "cant": [{"pi_index": c.pi_index, "cant_mm": c.cant_mm} for c in design.cant],
    }


RULE = {"d": D, "widening": [{"max_radius_m": 600.0, "e_m": E}]}


@asynccontextmanager
async def _opened(server_url: str, path: Path) -> AsyncIterator[Client]:
    """A saved and reopened empty project: the variant commands address its Base variant."""
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("s", "project.save", {"path": str(path)})
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("o", "project.open", {"path": str(path)})
        yield client


async def _pair(client: Client, side: int = LEFT) -> tuple[str, str]:
    reference = (await client.ok("c", "design.create", _create_params(_reference(0.0))))["design_id"]
    added = await client.ok(
        "p", "design.add_parallel", {"reference_id": reference, "side": side, "rule": RULE}
    )
    assert added["status"] == "new"
    return reference, added["design_id"]


def _rows(path: Path) -> dict[str, dict[str, Any]]:
    conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        found = conn.execute("SELECT * FROM entity WHERE variant_id IS NOT NULL").fetchall()
        return {row["id"]: dict(row) for row in found}
    finally:
        conn.close()


async def _saved_rows(client: Client, path: Path) -> dict[str, dict[str, Any]]:
    await client.ok("save", "project.save", {"path": str(path)})
    return _rows(path)


def _designs(path: Path) -> dict[str, coypub.StoredDesign]:
    return coypub.read_document(path).alignment_designs()


async def test_add_parallel_stores_a_derived_design_with_its_record(server_url, tmp_path):
    path = tmp_path / "add.coypub"
    async with _opened(server_url, path) as client:
        reference, derived = await _pair(client)
        got = await client.ok("g", "design.get", {"design_id": derived})
        assert got["derived"] == {
            "reference_id": reference,
            "side": 1,
            "rule": {"d": D, "widening": [{"max_radius_m": 600.0, "e_m": E}], "overrides": [], "cant": []},
        }
        assert got["name"] == "Reference (left)"
        assert (await client.ok("g2", "design.get", {"design_id": reference}))["derived"] is None
        rows = await _saved_rows(client, path)
    stored = _designs(path)
    assert stored[derived].derived == DerivedTrack(rows[reference]["lineage"], LEFT, SpacingRule(D, WIDENING))
    expected = derive_parallel(stored[reference].design, SpacingRule(D, WIDENING), LEFT)
    assert stored[derived].design == replace(expected, id=derived, name="Reference (left)")


async def test_add_parallel_needs_a_rule_and_refuses_an_infeasible_track(server_url, tmp_path):
    path = tmp_path / "refuse.coypub"
    async with _opened(server_url, path) as client:
        reference = (await client.ok("c", "design.create", _create_params(_reference(0.0))))["design_id"]
        for params in (
            {"reference_id": reference, "side": 1},
            {"reference_id": reference, "side": 0, "rule": RULE},
            {"reference_id": reference, "side": 1, "rule": {"d": 520.0}},
        ):
            reply, _ = await client.call("p", "design.add_parallel", params)
            assert reply.type == "err" and reply.error.code == "E_BAD_PARAMS", params
        reply, _ = await client.call("p", "design.add_parallel", {"reference_id": reference, "side": 1})
        assert "spacing rule" in reply.error.message
        reply, _ = await client.call(
            "p", "design.add_parallel", {"reference_id": reference, "side": 1, "rule": {"d": 520.0}}
        )
        assert "PI 1" in reply.error.message
        assert len(await _saved_rows(client, path)) == 1


@asynccontextmanager
async def _templated(server_url: str, template: str, monkeypatch, tmp_path: Path) -> AsyncIterator[Client]:
    """A new project made from the built-in template `template`, with the user's own templates folder empty,
    so the machine's files do not take part."""
    folder = tmp_path / "user_templates"
    folder.mkdir(exist_ok=True)
    monkeypatch.setattr(server_templates, "user_templates_dir", lambda: folder)
    async with connect(server_url) as ws:
        client = Client(ws)
        hello, _ = await client.call("hello", "session.hello", {"client": "pytest", "client_version": "0"})
        assert hello.type == "res", hello.error
        await client.ok("n", "project.new", {"template": template})
        yield client


async def test_add_parallel_without_a_rule_takes_the_templates_spacing_and_widening(
    server_url, tmp_path, monkeypatch
):
    template = server_templates.find_template("heavy_rail_double").template
    assert template is not None and template.track_spacing_m is not None and len(template.widening) >= 2
    expected_rule = SpacingRule(
        template.track_spacing_m, tuple(WideningRow(row.max_radius_m, row.e_m) for row in template.widening)
    )
    async with _templated(server_url, "heavy_rail_double", monkeypatch, tmp_path) as client:
        default = await client.ok("d", "design.parallel_default")
        assert default["template"] == "heavy_rail_double"
        assert default["missing"] is None
        assert default["rule"] == {
            "d": template.track_spacing_m,
            "widening": [{"max_radius_m": row.max_radius_m, "e_m": row.e_m} for row in template.widening],
            "overrides": [],
            "cant": [],
        }
        reference = (await client.ok("c", "design.create", _create_params(_reference(0.0))))["design_id"]
        added = await client.ok("p", "design.add_parallel", {"reference_id": reference, "side": RIGHT})
        got = await client.ok("g", "design.get", {"design_id": added["design_id"]})
        assert got["derived"]["rule"] == default["rule"]
        assert got["derived"]["side"] == RIGHT
        assert got["name"] == "Reference (right)"
        path = tmp_path / "templated.coypub"
        await client.ok("s", "project.save", {"path": str(path)})
    stored = _designs(path)
    assert stored[added["design_id"]].derived.rule == expected_rule
    built = derive_parallel(stored[reference].design, expected_rule, RIGHT)
    expected = replace(built, id=added["design_id"], name="Reference (right)")
    assert stored[added["design_id"]].design == expected


@pytest.mark.parametrize(
    ("template", "key", "words"),
    [
        (None, "design.parallel.no_template", ("without a template",)),
        ("heavy_rail_single", "design.parallel.no_track_spacing", ("'heavy_rail_single'", "track_spacing_m")),
    ],
    ids=["no_template", "no_spacing"],
)
async def test_add_parallel_without_a_rule_is_refused_with_no_template_or_no_spacing(
    server_url, tmp_path, monkeypatch, template, key, words
):
    async with AsyncExitStack() as stack:
        if template is None:
            ws = await stack.enter_async_context(connect(server_url))
            client = Client(ws)
            await client.new_project()
        else:
            client = await stack.enter_async_context(_templated(server_url, template, monkeypatch, tmp_path))
        default = await client.ok("d", "design.parallel_default")
        assert default["rule"] is None
        assert default["template"] == template
        assert default["missing"]["key"] == key
        assert default["missing"]["args"] == ({} if template is None else {"template": template})
        reference = (await client.ok("c", "design.create", _create_params(_reference(0.0))))["design_id"]
        reply, _ = await client.call("p", "design.add_parallel", {"reference_id": reference, "side": LEFT})
        assert reply.type == "err" and reply.error.code == "E_BAD_PARAMS"
        assert reply.error.message == default["missing"]["message"]
        for word in words:
            assert word in reply.error.message
        listed = await client.ok("l", "alignment.list")
        assert [entry["alignment_id"] for entry in listed["alignments"]] == [reference]


def _move(design: dict[str, Any], index: int, by: float) -> dict[str, Any]:
    pi = design["pis"][index]
    return {"kind": "move_pi", "index": index, "e": pi["e"] + by, "n": pi["n"]}


def _frames_outside(old, new, span: dict[str, float]) -> None:
    """The frames before the span are those of before; beyond it they are those of before at stations shifted
    by Δ (ADR 0015 §6)."""
    head = np.arange(old.station_start, span["before_start"], 7.0)
    tail = np.arange(span["before_end"] + 1e-6, old.station_end, 7.0)
    assert head.size > 10 and tail.size > 10
    a, b = frames(old, head), frames(new, head)
    np.testing.assert_array_equal(a.origin, b.origin)
    a, b = frames(old, tail), frames(new, tail + span["delta"])
    np.testing.assert_allclose(b.origin, a.origin, rtol=0.0, atol=REGEN_TOL_M)
    np.testing.assert_allclose(b.cant_mm, a.cant_mm, rtol=0.0, atol=REGEN_TOL_M)


async def test_moving_a_reference_pi_regenerates_the_derived_span_and_one_undo_restores_both(
    server_url, tmp_path
):
    """Criterion 3: one command changes both tracks; the derived track changes only over its own span, which
    maps onto the reference's changed span; one undo restores both rows bit for bit."""
    path = tmp_path / "regen.coypub"
    async with _opened(server_url, path) as client:
        reference, derived = await _pair(client)
        before_rows = await _saved_rows(client, path)
        before = _designs(path)
        design = await client.ok("g", "design.get", {"design_id": reference})
        reply = await client.ok("e", "design.edit", {"design_id": reference, "edit": _move(design, 2, 6.0)})
        spans = {span["alignment_id"]: span for span in reply["spans"]}
        assert set(spans) == {reference, derived}
        assert reply["span"] == spans[reference]
        after_rows = await _saved_rows(client, path)
        assert after_rows[reference]["data"] != before_rows[reference]["data"]
        assert after_rows[derived]["data"] != before_rows[derived]["data"]
        after = _designs(path)
        await client.ok("u", "history.undo")
        assert await _saved_rows(client, path) == before_rows
        await client.ok("r", "history.redo")
        assert await _saved_rows(client, path) == after_rows

    expected = derive_parallel(after[reference].design, SpacingRule(D, WIDENING), LEFT)
    assert after[derived].design.pis == expected.pis
    old_ref = evaluate_full(before[reference].design).alignment
    new_ref = evaluate_full(after[reference].design).alignment
    old_der = evaluate_full(before[derived].design).alignment
    new_der = evaluate_full(after[derived].design).alignment
    _frames_outside(old_ref, new_ref, spans[reference])
    _frames_outside(old_der, new_der, spans[derived])
    span = spans[derived]
    assert span["after_end"] == pytest.approx(span["before_end"] + span["delta"], abs=1e-9)
    assert span["delta"] == pytest.approx(new_der.length - old_der.length, abs=1e-9)
    ends = np.array([span["before_start"], span["before_end"]])
    on_reference, _ = cross_stations(old_der.horizontal, old_ref.horizontal, ends)
    reach = max(
        spans[reference]["before_start"] - on_reference[0], on_reference[1] - spans[reference]["before_end"]
    )
    assert reach < 25.0, f"the derived span reaches {reach:.1f} m past the reference's"


async def test_a_reference_edit_the_derived_track_cannot_follow_is_refused_and_changes_nothing(
    server_url, tmp_path
):
    """Criterion 4: the reference alone could take the shorter transition, but the right-hand track (outside
    the left curve at PI 1) would need a negative transition length for its widening."""
    path = tmp_path / "follow.coypub"
    async with _opened(server_url, path) as client:
        reference, derived = await _pair(client, RIGHT)
        before = await _saved_rows(client, path)
        revision = (await client.ok("g", "project.get"))["revision"]
        edit = {"kind": "set_transition", "index": 1, "entry": {"kind": "clothoid", "length": 30.0}}
        reply, _ = await client.call("e", "design.edit", {"design_id": reference, "edit": edit})
        assert reply.type == "err" and reply.error.code == "E_BAD_PARAMS"
        assert "Reference (right)" in reply.error.message and "PI 1" in reply.error.message
        assert "negative transition length" in reply.error.message
        assert (await client.ok("g2", "project.get"))["revision"] == revision
        assert await _saved_rows(client, path) == before
        preview = await client.ok("pv", "design.preview", {"design_id": reference, "edit": edit, "seq": 1})
        assert preview["feasible"] is True, "the reference alone can take the edit"


async def test_a_derived_track_is_not_edited_and_a_detached_one_keeps_its_geometry(server_url, tmp_path):
    """Criterion 6: detach keeps the design bit for bit, makes it editable, and it no longer follows the
    reference; undo attaches it again."""
    path = tmp_path / "detach.coypub"
    async with _opened(server_url, path) as client:
        reference, derived = await _pair(client)
        got = await client.ok("g", "design.get", {"design_id": derived})
        reply, _ = await client.call("e", "design.edit", {"design_id": derived, "edit": _move(got, 2, 3.0)})
        assert reply.type == "err" and "detach it to edit it" in reply.error.message
        preview = await client.ok(
            "pv", "design.preview", {"design_id": derived, "edit": _move(got, 2, 3.0), "seq": 1}
        )
        assert preview["feasible"] is False

        attached = await _saved_rows(client, path)
        await client.ok("d", "design.detach", {"design_id": derived})
        detached = await _saved_rows(client, path)
        assert (
            json.loads(detached[derived]["data"])["design"] == json.loads(attached[derived]["data"])["design"]
        )
        assert "derived" not in json.loads(detached[derived]["data"])
        assert (await client.ok("g2", "design.get", {"design_id": derived}))["derived"] is None

        ref = await client.ok("g3", "design.get", {"design_id": reference})
        moved = await client.ok("e2", "design.edit", {"design_id": reference, "edit": _move(ref, 2, 6.0)})
        assert [span["alignment_id"] for span in moved["spans"]] == [reference]
        after_reference_edit = await _saved_rows(client, path)
        assert after_reference_edit[derived] == detached[derived]
        edited = await client.ok("e3", "design.edit", {"design_id": derived, "edit": _move(got, 2, 3.0)})
        assert edited["status"] == "new"

        await client.ok("u1", "history.undo")
        await client.ok("u2", "history.undo")
        await client.ok("u3", "history.undo")
        assert await _saved_rows(client, path) == attached
        reply, _ = await client.call("d2", "design.detach", {"design_id": reference})
        assert reply.type == "err" and "not a derived track" in reply.error.message


async def test_set_spacing_rule_rebuilds_the_track_and_its_followers(server_url, tmp_path):
    path = tmp_path / "rule.coypub"
    async with _opened(server_url, path) as client:
        reference, second = await _pair(client)
        third = (
            await client.ok(
                "p3", "design.add_parallel", {"reference_id": second, "side": 1, "rule": {"d": D}}
            )
        )["design_id"]
        reply = await client.ok("r", "design.set_spacing_rule", {"design_id": second, "rule": {"d": 5.0}})
        assert [span["alignment_id"] for span in reply["spans"]] == [second, third]
        whole = reply["spans"][0]
        assert whole["before_start"] == 0.0
        same = await client.ok("r2", "design.set_spacing_rule", {"design_id": second, "rule": {"d": 5.0}})
        assert same["spans"] == []
        bad, _ = await client.call(
            "r3", "design.set_spacing_rule", {"design_id": second, "rule": {"d": 520.0}}
        )
        assert bad.type == "err" and "PI 1" in bad.error.message
        await _saved_rows(client, path)
    stored = _designs(path)
    reference_alignment = evaluate_full(stored[reference].design).alignment
    third_alignment = evaluate_full(stored[third].design).alignment
    s, ref_kind, der_kind, distance, _ = _sampled(reference_alignment, third_alignment)
    straight = (ref_kind == "line") & (der_kind == "line")
    np.testing.assert_allclose(distance[straight], 9.0, rtol=0.0, atol=SAMPLED_TOL_M)


async def test_a_triple_track_follows_one_reference_edit_in_one_command(server_url, tmp_path):
    path = tmp_path / "triple.coypub"
    async with _opened(server_url, path) as client:
        reference, second = await _pair(client)
        third = (
            await client.ok(
                "p3", "design.add_parallel", {"reference_id": second, "side": 1, "rule": {"d": D}}
            )
        )["design_id"]
        before = await _saved_rows(client, path)
        design = await client.ok("g", "design.get", {"design_id": reference})
        reply = await client.ok("e", "design.edit", {"design_id": reference, "edit": _move(design, 3, -5.0)})
        assert [span["alignment_id"] for span in reply["spans"]] == [reference, second, third]
        await client.ok("u", "history.undo")
        assert await _saved_rows(client, path) == before


def _assert_same_profile(found: tuple[VPI, ...], expected: tuple[VPI, ...]) -> None:
    """An edit keeps the values of before where they are the same place, so the last bits may differ."""
    assert [(v.kind, v.derived) for v in found] == [(v.kind, v.derived) for v in expected]
    for was, now in zip(found, expected, strict=True):
        assert was.station == pytest.approx(now.station, abs=1e-6)
        assert was.height == pytest.approx(now.height, abs=1e-9)
        assert was.radius == (None if now.radius is None else pytest.approx(now.radius, rel=1e-9))


async def test_inserting_and_deleting_a_reference_vpi_regenerates_the_derived_profile_in_one_command(
    server_url, tmp_path
):
    """T-175's VPI insert and delete are reference edits like the others: the derived track takes the new VPI
    count in the same command, its profile is the one derived from the new reference, and undo restores
    both."""
    path = tmp_path / "vpi_count.coypub"
    async with _opened(server_url, path) as client:
        reference, derived = await _pair(client)
        before = await _saved_rows(client, path)
        vpi = {"station": 2500.0, "height": 209.0}
        edit = {"kind": "insert_vpi", "index": 2, "vpi": vpi}
        reply = await client.ok("i", "design.edit", {"design_id": reference, "edit": edit})
        assert [span["alignment_id"] for span in reply["spans"]] == [reference, derived]
        await _saved_rows(client, path)
        inserted = _designs(path)
        assert len(inserted[reference].design.vpis) == 5
        expected = derive_parallel(inserted[reference].design, SpacingRule(D, WIDENING), LEFT)
        _assert_same_profile(inserted[derived].design.vpis, expected.vpis)
        assert [v.height for v in inserted[derived].design.vpis if not v.derived][2] == 209.0
        edit = {"kind": "delete_vpi", "index": 2}
        reply = await client.ok("d", "design.edit", {"design_id": reference, "edit": edit})
        assert [span["alignment_id"] for span in reply["spans"]] == [reference, derived]
        await _saved_rows(client, path)
        deleted = _designs(path)
        assert sum(not v.derived for v in deleted[derived].design.vpis) == 4
        expected = derive_parallel(deleted[reference].design, SpacingRule(D, WIDENING), LEFT)
        _assert_same_profile(deleted[derived].design.vpis, expected.vpis)
        await client.ok("u1", "history.undo")
        await client.ok("u2", "history.undo")
        assert await _saved_rows(client, path) == before


async def test_the_station_cross_reference_is_served(server_url, tmp_path):
    path = tmp_path / "xref.coypub"
    async with _opened(server_url, path) as client:
        reference, derived = await _pair(client)
        reply = await client.ok(
            "x", "design.reference_station", {"design_id": derived, "stations": [100.0, 500.0, 2000.0]}
        )
        assert reply["reference_id"] == reference
        np.testing.assert_allclose(reply["offsets"], [D, D, D + E], rtol=0.0, atol=1e-6)
        back = await client.ok(
            "y",
            "design.reference_station",
            {"design_id": derived, "stations": reply["stations"], "inverse": True},
        )
        np.testing.assert_allclose(back["stations"], [100.0, 500.0, 2000.0], rtol=0.0, atol=1e-6)
        refused, _ = await client.call(
            "z", "design.reference_station", {"design_id": reference, "stations": [1.0]}
        )
        assert refused.type == "err"


async def test_deleting_a_reference_detaches_its_tracks_and_undo_attaches_them(server_url, tmp_path):
    path = tmp_path / "delete.coypub"
    async with _opened(server_url, path) as client:
        reference, derived = await _pair(client)
        before = await _saved_rows(client, path)
        await client.ok("d", "design.delete", {"design_id": reference})
        rows = await _saved_rows(client, path)
        assert reference not in rows
        assert "derived" not in json.loads(rows[derived]["data"])
        await client.ok("u", "history.undo")
        assert await _saved_rows(client, path) == before


async def test_variant_create_copies_a_reference_with_its_track_pointing_at_the_copy(server_url, tmp_path):
    path = tmp_path / "variant.coypub"
    async with _opened(server_url, path) as client:
        reference, derived = await _pair(client)
        variant_b = (await client.ok("v", "variant.create", {"name": "B"}))["id"]
        rows = await _saved_rows(client, path)
        lineage = {row_id: row["lineage"] for row_id, row in rows.items()}
        copies = {
            original: next(
                row_id
                for row_id, row in rows.items()
                if row["variant_id"] == variant_b and row["lineage"] == lineage[original]
            )
            for original in (reference, derived)
        }
        assert rows[copies[derived]]["data"] == rows[derived]["data"]
        await client.ok("a", "variant.activate", {"id": variant_b})
        got = await client.ok("g", "design.get", {"design_id": copies[derived]})
        assert got["derived"]["reference_id"] == copies[reference]
        ref = await client.ok("g2", "design.get", {"design_id": copies[reference]})
        reply = await client.ok(
            "e", "design.edit", {"design_id": copies[reference], "edit": _move(ref, 2, 6.0)}
        )
        assert [span["alignment_id"] for span in reply["spans"]] == [copies[reference], copies[derived]]
        after = await _saved_rows(client, path)
        assert after[derived] == rows[derived] and after[reference] == rows[reference]
        assert after[copies[derived]]["data"] != rows[copies[derived]]["data"]


# --- criterion 5: Kralupy ---------------------------------------------------------------------------------


@pytest.fixture(scope="module", params=[LEFT, RIGHT], ids=["left", "right"])
def kralupy_pair(kralupy, request):
    """The Kralupy reference and its track on each side: both derive (the right-hand one only since each
    vertical curve's extent is projected, T-178's amended item 5)."""
    reference = evaluate_full(derive(kralupy.alignment).design)
    derived = _derived(reference.design, SpacingRule(D), request.param)
    return reference, derived, request.param


def _kralupy_profile_worst(kralupy_pair) -> float:
    reference, derived, _ = kralupy_pair
    s, _, _, _, sd = _sampled(reference.alignment, derived.alignment)
    return float(
        np.abs(reference.alignment.vertical.elevation(s) - derived.alignment.vertical.elevation(sd)).max()
    )


def test_kralupy_derives_with_concentric_arcs_and_the_spacing_on_its_straights(kralupy_pair):
    reference, derived, _ = kralupy_pair
    s, ref_kind, der_kind, distance, _ = _sampled(reference.alignment, derived.alignment)
    straight = (ref_kind == "line") & (der_kind == "line")
    np.testing.assert_allclose(distance[straight], D, rtol=0.0, atol=SAMPLED_TOL_M)
    arc = (ref_kind == "arc") & (der_kind == "arc")
    np.testing.assert_allclose(distance[arc], D, rtol=0.0, atol=SAMPLED_TOL_M)
    worst = max(
        float(np.hypot(*(_centre(ref) - _centre(der))))
        for ref, der in zip(_arcs(reference.alignment), _arcs(derived.alignment), strict=True)
    )
    assert worst <= CENTRE_TOL_M


@pytest.mark.parametrize("index", [2, 8])
def test_kralupy_regenerates_only_over_the_span_of_its_reference_edit(kralupy_pair, index):
    """Criterion 3 on real geometry: moving one reference PI by 1 m changes the derived track over a span that
    maps onto the reference's own, though the derived PI beyond it moves along its unchanged offset straight
    and rebuilds that straight by rounding; outside the span the derived frames are those of before."""
    reference, derived, side = kralupy_pair
    pi = reference.design.pis[index]
    edit = move_pi(reference.design, index, pi.e + 1.0, pi.n, reference)
    result = regenerate(derived, edit.evaluation, SpacingRule(D), side)
    assert not isinstance(result, Infeasible) and result is not None
    span, ref_span = result.span, edit.span
    ends, _ = cross_stations(
        derived.alignment.horizontal, reference.alignment.horizontal, np.array(span.before)
    )
    assert abs(ends[0] - ref_span.before[0]) < 25.0 and abs(ends[1] - ref_span.before[1]) < 25.0
    assert span.delta == pytest.approx(
        result.evaluation.alignment.length - derived.alignment.length, abs=1e-9
    )
    old, new = derived.alignment, result.evaluation.alignment
    head = np.arange(old.station_start, span.before[0], 7.0)
    assert head.size > 100 or index == 2, "a PI past the first curves leaves the head of the track as it was"
    if head.size:
        np.testing.assert_array_equal(frames(new, head).origin, frames(old, head).origin)
    tail = np.arange(span.before[1] + 1e-6, old.station_end, 7.0)
    assert tail.size > 100
    a, b = frames(old, tail), frames(new, tail + span.delta)
    np.testing.assert_allclose(b.origin, a.origin, rtol=0.0, atol=REGEN_TOL_M)
    np.testing.assert_allclose(b.cant_mm, a.cant_mm, rtol=0.0, atol=REGEN_TOL_M)


def test_kralupy_profile_at_projected_cross_sections_is_measured(kralupy_pair):
    """T-178 item 5's 1 mm: near 16.8 km the profile changes grade by up to 11 % within 100 m through curves
    of R = 300 m to 500 m."""
    assert _kralupy_profile_worst(kralupy_pair) <= KRALUPY_PROFILE_M


def _curve_extents(alignment) -> list[tuple[int, float, float, float]]:
    """(index, station, begin, end) of each vertical curve of `alignment`, as evaluated."""
    vertical = alignment.vertical
    halves = vertical.curve_half_lengths()
    return [
        (i, float(s), float(s - h), float(s + h))
        for i, (s, h) in enumerate(zip(vertical.pvi_stations, halves, strict=True))
        if h > 0.0
    ]


def test_kralupy_vertical_curves_do_not_overlap_and_are_not_clipped(kralupy_pair):
    """Each derived vertical curve ends before the next begins (within the profile validator's 1e-9 m), and
    no curve is shortened by the evaluation's overlap clip."""
    _, derived, _ = kralupy_pair
    vertical = derived.alignment.vertical
    halves = vertical.curve_half_lengths()
    gaps = np.diff(vertical.pvi_stations) - halves[:-1] - halves[1:]
    assert float(gaps.min()) >= -OVERLAP_EPS_M
    by_station = {round(float(c.station), 6): c.length / 2.0 for c in vertical.curves}
    for _, station, begin, end in _curve_extents(derived.alignment):
        assert (end - begin) / 2.0 == pytest.approx(by_station[round(station, 6)], abs=1e-9)
    assert len(by_station) >= 10


def test_kralupy_vertical_curves_lie_between_the_projected_reference_curve_ends(kralupy_pair):
    """A curve projected as one is the longest symmetric one about its VPI between the reference curve's
    begin and end, projected onto the derived track by an independent nearest-point search: one end meets its
    projected end within 1e-3 m, the other lies inside. A curve cut at the joints of the plan (T-309) is part
    of a row of touching curves that covers it, one of which stands for its VPI."""
    reference, derived, _ = kralupy_pair
    ref_h = reference.alignment.horizontal
    vpis = derived.design.vpis
    found = [(vpis[i], b, e) for i, _, b, e in _curve_extents(derived.alignment)]
    whole = cut = 0
    for i, station, begin, end in _curve_extents(reference.alignment):
        at, projected_begin, projected_end = (
            _nearest_station(derived.alignment, point)
            for point in ref_h.point(np.array([station, begin, end]))
        )
        own = [(b, e) for vpi, b, e in found if not vpi.derived and abs(vpi.station - at) <= EXTENT_TOL_M]
        if own:
            [(b, e)] = own
            assert b >= projected_begin - EXTENT_TOL_M and e <= projected_end + EXTENT_TOL_M
            assert min(abs(b - projected_begin), abs(e - projected_end)) <= EXTENT_TOL_M
            whole += 1
            continue
        # the ends of two curves nearer than KNOT_GAP_M to each other are one
        row = [(v, b, e) for v, b, e in found if e > projected_begin + 0.2 and b < projected_end - 0.2]
        assert sum(not vpi.derived for vpi, _, _ in row) == 1, f"curve {i}: one piece stands for its VPI"
        assert row[0][1] <= projected_begin + 0.2 and row[-1][2] >= projected_end - 0.2
        assert all(a[2] == pytest.approx(b[1], abs=1e-6) for a, b in zip(row, row[1:], strict=False))
        cut += 1
    assert whole > 0 and cut > 0


async def test_kralupy_parallel_track_is_served_and_exports_to_landxml(server_url, tmp_path):
    """Criterion 5: the derived track's frame table is served like any design's, and it exports to LandXML and
    reads back to its evaluated alignment."""
    path = tmp_path / "kralupy.coypub"
    out = tmp_path / "parallel.xml"
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await _kralupy(client)
        info = await client.ok("g", "project.get")
        derived_reply = await client.ok(
            "d", "design.derive", {"alignment_id": info["alignments"][0]["alignment_id"]}
        )
        reference = derived_reply["design_id"]
        derived = (
            await client.ok(
                "p", "design.add_parallel", {"reference_id": reference, "side": 1, "rule": {"d": D}}
            )
        )["design_id"]
        right = await client.ok(
            "p2", "design.add_parallel", {"reference_id": reference, "side": -1, "rule": {"d": D}}
        )
        await client.ok("p3", "design.delete", {"design_id": right["design_id"]})
        reply, blobs = await client.call(
            "f", "alignment.frame_table", {"alignment_id": derived, "spacing_m": 5.0}
        )
        assert reply.type == "res", reply.error
        exported = await client.ok(
            "x",
            "design.export_landxml",
            {"design_ids": [derived], "path": str(out), "krovak_tokens": "positive"},
        )
        assert exported["design_count"] == 1
        design = await client.ok("dg", "design.get", {"design_id": reference})
        started = time.perf_counter()
        edited = await client.ok("e", "design.edit", {"design_id": reference, "edit": _end_move(design, 2.0)})
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        assert [span["alignment_id"] for span in edited["spans"]] == [reference, derived]
        await client.ok("s", "project.save", {"path": str(path)})
    assert elapsed_ms < COMMIT_BUDGET_IPC_MS, f"the edit with its derived track took {elapsed_ms:.0f} ms"

    document = coypub.read_document(path)
    exported_design = derive_parallel(
        evaluate_full(derive(_reference_alignment(document, reference)).design).design, SpacingRule(D), LEFT
    )
    assert not isinstance(exported_design, Infeasible)
    evaluated = evaluate_full(
        replace(exported_design, name=document.alignment_designs()[derived].design.name)
    )
    expected = bake_frame_table(evaluated.alignment, spacing_m=5.0)
    np.testing.assert_allclose(blobs["station"], expected.station, rtol=0.0, atol=WIRE_STATION_TOL_M)
    np.testing.assert_allclose(
        blobs["position"],
        points_to_godot(np.asarray(expected.origin, dtype=np.float64), document.base_point, dtype=np.float32),
        rtol=0.0,
        atol=WIRE_POSITION_TOL_M,
    )
    imported = to_alignment(read_landxml(out)[0], document.crs).alignment
    stations = np.linspace(evaluated.alignment.station_start, evaluated.alignment.station_end, 400)
    np.testing.assert_allclose(
        frames(imported, stations).origin,
        frames(evaluated.alignment, stations).origin,
        rtol=0.0,
        atol=LANDXML_POSITION_TOL_M,
    )


def _reference_alignment(document: coypub.ProjectDocument, reference_id: str):
    """The imported alignment the reference design was derived from."""
    source = document.alignment_designs()[reference_id].source_alignment_id
    return document.alignments[source].alignment
