"""T-244: partial derived tracks, a station extent of a derived track (ADR 0015 §8).

A derived track may cover only the reference stations [station_from, station_to]. Its geometry is the whole
derived track's over that range: each end is the reference point moved by the spacing along its straight, and
the stations start at the extent's first station. The refusals are keyed (ADR 0019). The commands are proved
over IPC: `design.add_parallel` takes an extent, `design.set_parallel_extent` widens, narrows and removes it
in one undoable command, and each state survives a save and a reopen.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from websockets.asyncio.client import connect

from coypu_design.alignment import parallel as P
from coypu_design.alignment.alignment_design import (
    PI,
    VPI,
    AlignmentDesign,
    CurveCant,
    Evaluation,
    Infeasible,
    TransitionSpec,
    evaluate_full,
)
from coypu_design.alignment.derive import derive
from coypu_design.alignment.edits import move_pi
from coypu_design.alignment.parallel import LEFT, DerivedTrack, ParallelExtent, SpacingRule, WideningRow
from coypu_document import coypub, design_codec
from coypu_kernel.modes import Mode
from coypu_server.app import serve
from coypu_server.errors import ProtocolError
from fixtures.synthetic.project_wire import Client

D = 4.0
E = 0.2
RULE = SpacingRule(D, widening=(WideningRow(600.0, E),))
RULE_DTO = {"d": D, "widening": [{"max_radius_m": 600.0, "e_m": E}]}
KRALUPY_RULE = SpacingRule(D)
"""The rule the Kralupy tests use, as in `test_parallel_tracks`: the widening row makes its right-hand track
infeasible."""
POSITION_TOL_M = 1e-9
STATION_TOL_M = 1e-9
LENGTH_TOL_M = 1e-9
KRALUPY_EXTENT = ParallelExtent(1100.0, 4150.0)
"""About 3 km of the Kralupy main design: the curve at PI 4 and its transitions, no vertical curve."""
KEY_ORDER = "design.parallel.extent_order"
KEY_OUTSIDE = "design.parallel.extent_outside"
KEY_STRAIGHT = "design.parallel.extent_not_on_straight"


def _synthetic(station_start: float = 1000.0) -> AlignmentDesign:
    """Four curves, as the T-178 tests build them; the second and third lie in a 2.3 km to 4.5 km extent."""
    ss = station_start
    return AlignmentDesign(
        id="reference",
        name="Reference",
        mode=Mode.HEAVY_RAIL,
        station_start=ss,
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
            VPI(ss, 200.0),
            VPI(ss + 500.0, 202.0, 20000.0),
            VPI(ss + 4600.0, 214.0, 20000.0),
            VPI(ss + 5200.0, 213.0),
        ),
        cant=(CurveCant(1, 80.0), CurveCant(2, 60.0, ramp_in=(140.0, "linear"))),
    )


def _straight(ref: Evaluation, lead: int) -> tuple[float, float]:
    """The reference station range of the straight that leaves PI `lead`."""
    for a, b, k in P._straights(ref):
        if k == lead:
            return a, b
    raise AssertionError(f"no straight leaves PI {lead}")


def _partial(
    ref: Evaluation, extent: ParallelExtent, side: int = LEFT, rule: SpacingRule = RULE
) -> Evaluation:
    result = P.derive_parallel_full(ref.design, rule, side, reference_evaluation=ref, extent=extent)
    assert not isinstance(result, Infeasible), [item.sentence for item in result.items]
    return result


def _key(result: Any) -> str:
    assert isinstance(result, Infeasible), "the extent was not refused"
    return result.items[0].key


@pytest.fixture(scope="module")
def kralupy_reference(kralupy) -> Evaluation:
    return evaluate_full(derive(kralupy.alignment).design)


@pytest.fixture(scope="module")
def synthetic_reference() -> Evaluation:
    return evaluate_full(_synthetic())


# --- geometry -----------------------------------------------------------------------------------------------


def test_the_partial_track_is_the_full_track_over_the_extent_within_a_nanometre_on_kralupy(kralupy_reference):
    whole = P.derive_parallel_full(
        kralupy_reference.design, KRALUPY_RULE, LEFT, reference_evaluation=kralupy_reference
    )
    part = _partial(kralupy_reference, KRALUPY_EXTENT, LEFT, KRALUPY_RULE)
    fh, ph = whole.alignment.horizontal, part.alignment.horizontal
    assert ph.station_start == pytest.approx(KRALUPY_EXTENT.station_from, abs=STATION_TOL_M)
    first = ph.point(np.array([ph.station_start]))[0]
    s0 = float(P.project_stations(fh, first[None, :])[0][0])
    last = float(P.project_stations(fh, ph.point(np.array([ph.station_end]))[0][None, :])[0][0])
    assert ph.length == pytest.approx(last - s0, abs=LENGTH_TOL_M)
    ts = np.arange(ph.station_start, ph.station_end, 1.0)
    np.testing.assert_allclose(
        ph.point(ts), fh.point(ts - ph.station_start + s0), rtol=0.0, atol=POSITION_TOL_M
    )


def test_the_partial_track_keeps_the_pis_and_curves_inside_the_extent_and_their_cant(synthetic_reference):
    extent = ParallelExtent(2300.0, 4500.0)
    whole = P.derive_parallel_full(
        synthetic_reference.design, RULE, LEFT, reference_evaluation=synthetic_reference
    )
    part = _partial(synthetic_reference, extent)
    assert len(part.design.pis) == 4, "the start, the two curves inside the extent, and the end"
    assert part.design.pis[1] == whole.design.pis[2]
    assert part.design.pis[2] == whole.design.pis[3]
    assert [c.pi_index for c in part.design.cant] == [1]
    assert part.design.cant[0].cant_mm == pytest.approx(60.0)
    assert part.alignment.horizontal.station_start == pytest.approx(extent.station_from, abs=STATION_TOL_M)


def test_a_partial_track_on_the_right_is_the_full_track_over_the_extent_too(kralupy_reference):
    whole = P.derive_parallel_full(
        kralupy_reference.design, KRALUPY_RULE, P.RIGHT, reference_evaluation=kralupy_reference
    )
    part = _partial(kralupy_reference, KRALUPY_EXTENT, P.RIGHT, KRALUPY_RULE)
    fh, ph = whole.alignment.horizontal, part.alignment.horizontal
    first = ph.point(np.array([ph.station_start]))[0]
    s0 = float(P.project_stations(fh, first[None, :])[0][0])
    ts = np.arange(ph.station_start, ph.station_end, 1.0)
    np.testing.assert_allclose(
        ph.point(ts), fh.point(ts - ph.station_start + s0), rtol=0.0, atol=POSITION_TOL_M
    )


def test_the_whole_track_is_unchanged_when_no_extent_is_given(synthetic_reference):
    before = P.derive_parallel_full(
        synthetic_reference.design, RULE, LEFT, reference_evaluation=synthetic_reference
    )
    again = P.derive_parallel_full(
        synthetic_reference.design, RULE, LEFT, reference_evaluation=synthetic_reference, extent=None
    )
    assert again.design == before.design


# --- refusals (contract 3) ----------------------------------------------------------------------------------


def test_a_reversed_extent_is_refused_with_its_key(synthetic_reference):
    result = P.derive_parallel_full(
        synthetic_reference.design,
        RULE,
        LEFT,
        reference_evaluation=synthetic_reference,
        extent=ParallelExtent(4500.0, 2300.0),
    )
    assert _key(result) == KEY_ORDER
    assert "4500.000 m" in result.items[0].sentence


def test_a_40_metre_extent_is_refused_with_its_key(synthetic_reference):
    result = P.derive_parallel_full(
        synthetic_reference.design,
        RULE,
        LEFT,
        reference_evaluation=synthetic_reference,
        extent=ParallelExtent(2300.0, 2340.0),
    )
    assert _key(result) == KEY_ORDER


def test_an_end_beyond_the_reference_is_refused_with_its_key(synthetic_reference):
    result = P.derive_parallel_full(
        synthetic_reference.design,
        RULE,
        LEFT,
        reference_evaluation=synthetic_reference,
        extent=ParallelExtent(2300.0, synthetic_reference.alignment.station_end + 10.0),
    )
    assert _key(result) == KEY_OUTSIDE


def test_an_end_inside_an_arc_is_refused_naming_the_station_and_the_straight(synthetic_reference):
    arc_start, arc_end = P._span(synthetic_reference, 2)
    station = 0.5 * (arc_start + arc_end)
    result = P.derive_parallel_full(
        synthetic_reference.design,
        RULE,
        LEFT,
        reference_evaluation=synthetic_reference,
        extent=ParallelExtent(2300.0, station),
    )
    assert _key(result) == KEY_STRAIGHT
    sentence = result.items[0].sentence
    assert f"{station:.3f} m" in sentence and "in a transition or an arc" in sentence
    assert any(f"{a:.3f} m to {b:.3f} m" in sentence for a, b, _ in P._straights(synthetic_reference))


def test_an_end_inside_a_transition_is_refused_with_its_key(synthetic_reference):
    tangent, _ = P._span(synthetic_reference, 2)
    result = P.derive_parallel_full(
        synthetic_reference.design,
        RULE,
        LEFT,
        reference_evaluation=synthetic_reference,
        extent=ParallelExtent(2300.0, tangent + 50.0),
    )
    assert _key(result) == KEY_STRAIGHT


def test_an_end_half_a_metre_from_a_tangent_point_is_refused_with_its_key(synthetic_reference):
    a, _ = _straight(synthetic_reference, 1)
    result = P.derive_parallel_full(
        synthetic_reference.design,
        RULE,
        LEFT,
        reference_evaluation=synthetic_reference,
        extent=ParallelExtent(a + 0.5, 4500.0),
    )
    assert _key(result) == KEY_STRAIGHT
    assert "within 1 m of a tangent" in result.items[0].sentence


def test_an_end_one_metre_from_a_tangent_point_is_on_the_straight(synthetic_reference):
    """The straight that leaves PI 3 carries no cant, so 1 m from its tangent point is on the straight: the
    reference check passes it, and the derived track has no ramp or curve there."""
    a, _ = _straight(synthetic_reference, 3)
    part = _partial(synthetic_reference, ParallelExtent(a + 1.0, a + 300.0))
    assert part.alignment.horizontal.station_start == pytest.approx(a + 1.0, abs=STATION_TOL_M)


def test_an_end_inside_a_cant_ramp_of_the_track_is_refused_with_the_key(synthetic_reference):
    """The first curve's cant ramp runs on past its tangent point in the derived track (a few metres further
    than the reference's), so a cut 1 m from the reference's tangent point lies in it and is refused."""
    a, _ = _straight(synthetic_reference, 1)
    result = P.derive_parallel_full(
        synthetic_reference.design,
        RULE,
        LEFT,
        reference_evaluation=synthetic_reference,
        extent=ParallelExtent(a + 1.0, 4500.0),
    )
    assert _key(result) == KEY_STRAIGHT
    assert "in a cant ramp of the track" in result.items[0].sentence


def test_an_end_in_a_vertical_curve_of_the_track_is_refused_on_kralupy(kralupy_reference):
    result = P.derive_parallel_full(
        kralupy_reference.design,
        KRALUPY_RULE,
        LEFT,
        reference_evaluation=kralupy_reference,
        extent=ParallelExtent(1100.0, 4200.0),
    )
    assert _key(result) == KEY_STRAIGHT
    assert "in a vertical curve of the track" in result.items[0].sentence


# --- regeneration (contract 4) and the keyed refusal -------------------------------------------------------


def test_a_reference_edit_outside_the_extent_keeps_the_ends_on_their_reference_stations(synthetic_reference):
    old = _partial(synthetic_reference, ParallelExtent(2300.0, 4500.0))
    moved = move_pi(synthetic_reference.design, 1, 1000.0, -60.0).design
    new_ref = evaluate_full(moved)
    result = P.regenerate(old, new_ref, RULE, LEFT, extent=ParallelExtent(2300.0, 4500.0))
    assert result is not None and not isinstance(result, Infeasible)
    part = result.evaluation
    ends = P.cross_stations(
        part.alignment.horizontal,
        new_ref.alignment.horizontal,
        np.array([part.alignment.horizontal.station_start, part.alignment.horizontal.station_end]),
    )[0]
    np.testing.assert_allclose(ends, [2300.0, 4500.0], rtol=0.0, atol=STATION_TOL_M)


def test_a_reference_curve_that_reaches_an_end_is_refused_with_the_key(synthetic_reference):
    """Moving PI 4 back along its straight brings its curve to the end at 4500 m: the partial track cannot
    follow."""
    extent = ParallelExtent(2300.0, 4500.0)
    old = _partial(synthetic_reference, extent)
    refusal = None
    for step in np.arange(0.0, 900.0, 5.0):
        moved = move_pi(synthetic_reference.design, 4, 3700.0 - 0.8 * step, 300.0 + 0.5 * step).design
        try:
            new_ref = evaluate_full(moved)
        except Infeasible:
            continue
        result = P.regenerate(old, new_ref, RULE, LEFT, extent=extent)
        if isinstance(result, Infeasible):
            refusal = result
            break
    assert refusal is not None, "no move of PI 4 brought its curve to the end"
    assert _key(refusal) == KEY_STRAIGHT


# --- the codec (contract 1 and the file) ----------------------------------------------------------------


def test_a_whole_track_record_has_no_extent_key_and_an_extent_round_trips():
    whole = DerivedTrack("ref-lineage", LEFT, RULE)
    assert "extent" not in design_codec.derived_to_builtin(whole)
    cut = replace(whole, extent=ParallelExtent(2300.0, 4500.0))
    stored = design_codec.derived_to_builtin(cut)
    assert stored["extent"] == [2300.0, 4500.0]
    assert design_codec.derived_from_builtin(stored) == cut
    assert design_codec.derived_from_builtin(design_codec.derived_to_builtin(whole)) == whole


def test_a_malformed_extent_in_a_file_is_refused():
    stored = design_codec.derived_to_builtin(DerivedTrack("ref-lineage", LEFT, RULE))
    stored["extent"] = [2300.0]
    with pytest.raises(design_codec.DesignCodecError):
        design_codec.derived_from_builtin(stored)


# --- over IPC --------------------------------------------------------------------------------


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


@asynccontextmanager
async def _opened(server_url: str, path: Path) -> AsyncIterator[Client]:
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("s", "project.save", {"path": str(path)})
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("o", "project.open", {"path": str(path)})
        yield client


async def _reference_and_track(client: Client, extent: dict | None = None) -> tuple[str, str]:
    reference = (await client.ok("c", "design.create", _create_params(_synthetic(0.0))))["design_id"]
    params: dict[str, Any] = {"reference_id": reference, "side": LEFT, "rule": RULE_DTO}
    if extent is not None:
        params["extent"] = extent
    added = await client.ok("p", "design.add_parallel", params)
    return reference, added["design_id"]


def _stored_extent(path: Path, design_id: str) -> ParallelExtent | None:
    return coypub.read_document(path).alignment_designs()[design_id].derived.extent


async def test_add_parallel_with_an_extent_stores_the_cut_and_serves_it(server_url, tmp_path):
    path = tmp_path / "extent.coypub"
    extent = {"station_from": 1300.0, "station_to": 3500.0}
    async with _opened(server_url, path) as client:
        reference, track = await _reference_and_track(client, extent)
        got = await client.ok("g", "design.get", {"design_id": track})
        assert got["derived"].get("extent") == extent
        whole_ref = (await client.ok("c2", "design.create", _create_params(_synthetic(0.0))))["design_id"]
        plain = await client.ok(
            "p2", "design.add_parallel", {"reference_id": whole_ref, "side": LEFT, "rule": RULE_DTO}
        )
        assert (await client.ok("g2", "design.get", {"design_id": plain["design_id"]}))["derived"].get(
            "extent"
        ) is None
        await client.ok("save", "project.save", {"path": str(path)})
    assert _stored_extent(path, track) == ParallelExtent(1300.0, 3500.0)
    assert _stored_extent(path, plain["design_id"]) is None


async def test_set_parallel_extent_narrows_widens_removes_and_undo_and_redo_restore_each_state(
    server_url, tmp_path
):
    path = tmp_path / "set.coypub"
    async with _opened(server_url, path) as client:
        reference, track = await _reference_and_track(client)
        narrow = {"station_from": 1300.0, "station_to": 3500.0}
        reply = await client.ok("n", "design.set_parallel_extent", {"design_id": track, "extent": narrow})
        assert reply["spans"], "the track's own span is reported"
        assert (await client.ok("g1", "design.get", {"design_id": track}))["derived"].get("extent") == narrow
        wide = {"station_from": 1250.0, "station_to": 3600.0}
        await client.ok("w", "design.set_parallel_extent", {"design_id": track, "extent": wide})
        assert (await client.ok("g2", "design.get", {"design_id": track}))["derived"].get("extent") == wide
        await client.ok("r", "design.set_parallel_extent", {"design_id": track, "extent": None})
        assert (await client.ok("g3", "design.get", {"design_id": track}))["derived"].get("extent") is None
        await client.ok("u1", "history.undo")
        assert (await client.ok("g4", "design.get", {"design_id": track}))["derived"].get("extent") == wide
        await client.ok("u2", "history.undo")
        assert (await client.ok("g5", "design.get", {"design_id": track}))["derived"].get("extent") == narrow
        await client.ok("u3", "history.undo")
        assert (await client.ok("g6", "design.get", {"design_id": track}))["derived"].get("extent") is None
        await client.ok("re", "history.redo")
        assert (await client.ok("g7", "design.get", {"design_id": track}))["derived"].get("extent") == narrow
        await client.ok("save", "project.save", {"path": str(path)})
    assert _stored_extent(path, track) == ParallelExtent(1300.0, 3500.0)


async def test_a_refused_extent_is_refused_with_its_key_and_changes_nothing(server_url, tmp_path):
    path = tmp_path / "refused.coypub"
    async with _opened(server_url, path) as client:
        _, track = await _reference_and_track(client)
        before = (await client.ok("g0", "design.get", {"design_id": track}))["derived"]
        reply, _ = await client.call(
            "bad",
            "design.set_parallel_extent",
            {"design_id": track, "extent": {"station_from": 3500.0, "station_to": 1300.0}},
        )
        assert reply.type == "err"
        assert reply.error.key == KEY_ORDER
        assert (await client.ok("g1", "design.get", {"design_id": track}))["derived"] == before
        in_arc, _ = await client.call(
            "arc",
            "design.set_parallel_extent",
            {"design_id": track, "extent": {"station_from": 1300.0, "station_to": 2000.0}},
        )
        assert in_arc.type == "err" and in_arc.error.key == KEY_STRAIGHT


async def test_a_reference_edit_the_partial_track_cannot_follow_is_refused_with_the_key(server_url, tmp_path):
    """Moving PI 4 of the reference brings its curve to the extent's end, so the partial track cannot follow:
    the edit is refused with the key of its straight (T-244), and the track and reference keep their state."""
    path = tmp_path / "follow.coypub"
    async with _opened(server_url, path) as client:
        # the reference starts at station 0 here, not 1000: 2.3 km to 4.5 km becomes 1.3 km to 3.5 km
        reference, track = await _reference_and_track(client, {"station_from": 1300.0, "station_to": 3500.0})
        before = (await client.ok("g0", "design.get", {"design_id": track}))["derived"]
        refusal = None
        for step in range(0, 900, 5):
            edit = {"kind": "move_pi", "index": 4, "e": 3700.0 - 0.8 * step, "n": 300.0 + 0.5 * step}
            reply, _ = await client.call("m", "design.edit", {"design_id": reference, "edit": edit})
            if reply.type == "err" and reply.error.key == KEY_STRAIGHT:
                refusal = reply
                break
        assert refusal is not None, "no move of PI 4 brought its curve to the end"
        assert "cannot follow this change" in refusal.error.message
        assert (await client.ok("g1", "design.get", {"design_id": track}))["derived"] == before


# --- junctions (contract 5): a crossover inside the extent solves, one past its end is refused --------

CROSSOVER = "heavy_rail_crossover_r300_1in9"


async def test_a_crossover_100_metres_inside_each_end_of_a_partial_track_solves_with_no_flag(tmp_path):
    from fixtures.synthetic.junctions import place
    from fixtures.synthetic.placement import kralupy, ok

    session, design = await kralupy(tmp_path / "partial.coypub")
    partial = (
        await ok(
            session,
            "design.add_parallel",
            {
                "reference_id": design,
                "side": 1,
                "rule": {"d": D},
                "name": "Partial",
                "extent": {
                    "station_from": KRALUPY_EXTENT.station_from,
                    "station_to": KRALUPY_EXTENT.station_to,
                },
            },
        )
    )["design_id"]
    for station in (KRALUPY_EXTENT.station_from + 100.0, KRALUPY_EXTENT.station_to - 100.0):
        placed = await place(session, CROSSOVER, design, station, hand="left", second=partial)
        assert placed["junction_id"]
        assert placed["warnings"] == (), placed["warnings"]
    network = await ok(session, "network.get", {"mode": "heavy_rail"})
    tracks = {link["alignment_id"] for link in network["links"]}
    assert partial in tracks and design in tracks
    assert (await ok(session, "topology.validate", {"mode": "heavy_rail"}))["warnings"] == ()


def _reach(error: ProtocolError) -> tuple[float, float]:
    """The stations a refused junction would reach: the raw values of its `junction.outside_track` refusal."""
    assert error.key == "junction.outside_track", error.message
    return float(error.message_args["lo"]), float(error.message_args["hi"])


async def test_a_crossover_reaching_10_metres_past_a_partial_track_is_refused_outside_track(tmp_path):
    from fixtures.synthetic.placement import kralupy, ok, refused

    session, design = await kralupy(tmp_path / "partial-end.coypub")
    partial = (
        await ok(
            session,
            "design.add_parallel",
            {
                "reference_id": design,
                "side": 1,
                "rule": {"d": D},
                "name": "Partial",
                "extent": {
                    "station_from": KRALUPY_EXTENT.station_from,
                    "station_to": KRALUPY_EXTENT.station_to,
                },
            },
        )
    )["design_id"]
    last = KRALUPY_EXTENT.station_to

    def placement(station: float) -> dict[str, Any]:
        return {
            "family": CROSSOVER,
            "placement": {"main": design, "station": station, "hand": "left", "second": partial},
        }

    probe = await refused(session, "junction.place", placement(last - 5.0))
    assert probe.key == "junction.outside_track"
    start, reach_end = _reach(probe)
    reach = reach_end - (last - 5.0)
    assert reach > 0.0 and start < last - 5.0
    station = last + 10.0 - reach
    error = await refused(session, "junction.place", placement(station))
    assert error.key == "junction.outside_track"
    _, reached = _reach(error)
    assert reached == pytest.approx(last + 10.0, abs=1e-6)
