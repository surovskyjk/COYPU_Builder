"""T-175: `alignment.bands`, the rows under a longitudinal profile, and the VPI insert and delete edits the
profile editor sends.

Acceptance 1: on the design derived from Kralupy, every row matches the evaluated alignment (element
boundaries equal, R and A equal the design's, grades within 1e-12, cant values equal), and on the tram fixture
the side a curve turns to is right for left and right curves. The bands of the full Kralupy line take under
50 ms in process.
"""

from __future__ import annotations

import importlib.util
import json
import math
import statistics
import time
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from websockets.asyncio.client import connect

from coypu_design.alignment import derive
from coypu_design.alignment.alignment_design import (
    PI,
    VPI,
    AlignmentDesign,
    ChainageBreak,
    CurveCant,
    TransitionSpec,
    evaluate_full,
)
from coypu_design.alignment.bands import TICK_STEP_M, compute_bands
from coypu_design.alignment.edits import delete_vpi, insert_vpi
from coypu_design.earthworks import FormationTemplate, ground_profile
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.geometry.arc import CircularArc
from coypu_kernel.geometry.horizontal import HorizontalAlignment
from coypu_kernel.geometry.line import Line
from coypu_kernel.modes import Mode
from coypu_server.app import serve
from fixtures.synthetic.project_wire import Client, _kralupy

ROOT = Path(__file__).resolve().parents[2]
GOLDEN = ROOT / "shared" / "golden" / "bands.json"
BUDGET_MS = 50.0
SAMPLES = 21


def _make_golden_module():
    spec = importlib.util.spec_from_file_location("make_golden_for_bands", ROOT / "tools" / "make_golden.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


GOLDEN_TOLERANCE = 1e-12
"""Relative and absolute, for every float of the golden bands. The golden is written on one platform and read
on all of them, and the maths libraries of Linux and Windows differ in the last one or two units in the last
place."""


def _assert_matches_golden(actual, golden, where: str = "bands") -> None:
    """`actual` has the golden's shape, keys, strings, integers and flags exactly, and every float within
    GOLDEN_TOLERANCE of the golden's."""
    if isinstance(golden, dict):
        assert isinstance(actual, dict) and actual.keys() == golden.keys(), where
        for key, value in golden.items():
            _assert_matches_golden(actual[key], value, f"{where}.{key}")
    elif isinstance(golden, list):
        assert isinstance(actual, list) and len(actual) == len(golden), where
        for index, (item, value) in enumerate(zip(actual, golden, strict=True)):
            _assert_matches_golden(item, value, f"{where}[{index}]")
    elif isinstance(golden, float):
        assert isinstance(actual, float), f"{where}: {actual!r} is not a float"
        same = math.isclose(actual, golden, rel_tol=GOLDEN_TOLERANCE, abs_tol=GOLDEN_TOLERANCE)
        both_nan = math.isnan(actual) and math.isnan(golden)
        assert same or both_nan, f"{where}: {actual!r} != golden {golden!r}"
    else:
        assert type(actual) is type(golden) and actual == golden, f"{where}: {actual!r} != golden {golden!r}"


@pytest.fixture(scope="module")
def kralupy_design(kralupy):
    design = derive(kralupy.alignment).design
    assert design is not None
    return design, evaluate_full(design)


def _clo(length: float) -> TransitionSpec:
    return TransitionSpec("clothoid", length)


def _cant_design() -> AlignmentDesign:
    """A left curve with clothoids and a right curve with a Bloss entry, each with cant, and a vertical
    curve."""
    return AlignmentDesign(
        id="bands",
        name="bands",
        mode=Mode.HEAVY_RAIL,
        station_start=1000.0,
        pis=(
            PI(0.0, 0.0, None),
            PI(1200.0, 0.0, 600.0, _clo(90.0), _clo(70.0)),
            PI(2200.0, 500.0, 800.0, TransitionSpec("bloss", 100.0), _clo(80.0)),
            PI(3600.0, 300.0, None),
        ),
        vpis=(VPI(1000.0, 200.0), VPI(2300.0, 210.0, 12000.0), VPI(4500.0, 198.0)),
        cant=(CurveCant(1, 90.0), CurveCant(2, 60.0, (None, "bloss"), (120.0, None))),
        chainage_breaks=(ChainageBreak(2500.0, 2500.0, 2600.0),),
    )


# --- acceptance 1: every row matches the evaluated alignment ------------------------------------------------


def _check_rows_against_design(design: AlignmentDesign, evaluation) -> None:
    alignment = evaluation.alignment
    bands = compute_bands(alignment, evaluation)

    stations = list(alignment.horizontal.stations)
    assert [r.s0 for r in bands.horizontal] == stations[:-1]
    assert [r.s1 for r in bands.horizontal] == stations[1:]
    assert [r.kind for r in bands.horizontal] == [seg.kind for seg in alignment.horizontal.segments]

    curved = [pi for pi in design.pis if pi.radius is not None]
    arcs = [r for r in bands.horizontal if r.kind == "arc"]
    assert [r.radius for r in arcs] == [pi.radius for pi in curved]
    expected_a = []
    for pi in curved:
        if pi.entry.kind == "clothoid" and pi.entry.length > 0.0:
            expected_a.append(math.sqrt(pi.radius * pi.entry.length))
        if pi.exit.kind == "clothoid" and pi.exit.length > 0.0:
            expected_a.append(math.sqrt(pi.radius * pi.exit.length))
    assert [r.a for r in bands.horizontal if r.kind == "clothoid"] == expected_a
    assert all(r.a is None for r in bands.horizontal if r.kind != "clothoid")
    assert all(r.radius is None and r.direction == "straight" for r in bands.horizontal if r.kind == "line")

    vertical = alignment.vertical
    halves = vertical.curve_half_lengths()
    grades = [
        1000.0 * (b.height - a.height) / (b.station - a.station)
        for a, b in zip(design.vpis, design.vpis[1:], strict=False)
    ]
    rows = [r for r in bands.vertical if r.kind == "grade"]
    assert len(rows) == len(grades)
    for row, grade in zip(rows, grades, strict=True):
        assert abs(row.grade_permille - grade) <= 1e-12
    curves = [r for r in bands.vertical if r.kind != "grade"]
    inner = [i for i in range(1, len(design.vpis) - 1) if halves[i] > 0.0]
    assert [r.radius for r in curves] == [design.vpis[i].radius for i in inner]
    assert [r.s0 for r in curves] == [float(vertical.pvi_stations[i] - halves[i]) for i in inner]
    assert [r.s1 for r in curves] == [float(vertical.pvi_stations[i] + halves[i]) for i in inner]
    assert bands.vertical[0].s0 == alignment.station_start
    assert bands.vertical[-1].s1 == alignment.station_end
    for a, b in zip(bands.vertical, bands.vertical[1:], strict=False):
        assert a.s1 == b.s0
    assert [(r.station, r.height) for r in bands.vpis] == [(v.station, v.height) for v in design.vpis]

    cant = alignment.cant
    assert [r.s0 for r in bands.cant] == list(cant.stations[:-1])
    assert [r.s1 for r in bands.cant] == list(cant.stations[1:])
    assert [r.d0_mm for r in bands.cant] == list(cant.cant_mm[:-1])
    assert [r.d1_mm for r in bands.cant] == list(cant.cant_mm[1:])
    shapes = ["linear"] * len(bands.cant) if cant.ramp_shapes is None else [s.value for s in cant.ramp_shapes]
    assert [r.shape for r in bands.cant] == shapes
    assert bands.chainage_breaks == design.chainage_breaks


def test_every_row_of_the_kralupy_design_matches_the_evaluated_alignment(kralupy_design):
    design, evaluation = kralupy_design
    _check_rows_against_design(design, evaluation)


def test_every_row_of_a_design_with_cant_and_bloss_matches_the_evaluated_alignment():
    design = _cant_design()
    evaluation = evaluate_full(design)
    assert evaluation.alignment.cant.ramp_shapes is not None
    assert any(
        row[1] > 0.0
        for row in zip(evaluation.alignment.cant.stations, evaluation.alignment.cant.cant_mm, strict=True)
    )
    _check_rows_against_design(design, evaluation)
    sides = [
        r.direction for r in compute_bands(evaluation.alignment, evaluation).horizontal if r.kind == "arc"
    ]
    assert sides == ["left", "right"]


def test_ticks_fall_every_100_m_and_at_every_element_boundary_with_the_design_height(kralupy_design):
    _design, evaluation = kralupy_design
    alignment = evaluation.alignment
    bands = compute_bands(alignment, evaluation)
    ticks = np.array([t.station for t in bands.ticks])
    assert np.all(np.diff(ticks) > 0.0)
    round_stations = np.arange(0.0, alignment.station_end + 1e-9, TICK_STEP_M)
    for value in round_stations:
        assert np.min(np.abs(ticks - value)) <= 1e-9
    for value in alignment.horizontal.stations:
        assert float(value) in set(ticks.tolist())
    for row in bands.vertical:
        assert row.s0 in set(ticks.tolist()) and row.s1 in set(ticks.tolist())
    heights = alignment.vertical.elevation(ticks)
    assert [t.design_height for t in bands.ticks] == [float(h) for h in heights]
    assert all(t.ground_height is None for t in bands.ticks)


def test_the_ground_under_a_tick_is_the_ground_profile_s_centreline_ground(kralupy_design):
    _design, evaluation = kralupy_design
    alignment = evaluation.alignment

    def heights(e, n):
        h = 160.0 + 0.001 * (np.asarray(e) % 1000.0) + 0.002 * (np.asarray(n) % 700.0)
        h = np.where(np.asarray(e) % 5000.0 < 300.0, np.nan, h)
        return h, np.zeros(np.shape(e), dtype=np.int16)

    bands = compute_bands(alignment, evaluation, 2000.0, 9000.0, heights)
    stations = np.array([t.station for t in bands.ticks])
    profile = ground_profile(alignment, heights, stations, FormationTemplate())
    for tick, ground in zip(bands.ticks, profile.ground_h, strict=True):
        if math.isnan(ground):
            assert tick.ground_height is None
        else:
            assert tick.ground_height == float(ground)
    assert any(t.ground_height is None for t in bands.ticks)
    assert any(t.ground_height is not None for t in bands.ticks)


def test_a_range_keeps_whole_elements_that_overlap_it_and_refuses_one_outside(kralupy_design):
    _design, evaluation = kralupy_design
    alignment = evaluation.alignment
    bands = compute_bands(alignment, evaluation, 5000.0, 6000.0)
    assert bands.horizontal and all(r.s1 > 5000.0 and r.s0 < 6000.0 for r in bands.horizontal)
    assert bands.horizontal[0].s0 <= 5000.0 and bands.horizontal[-1].s1 >= 6000.0
    assert all(5000.0 <= t.station <= 6000.0 for t in bands.ticks)
    assert bands.ticks[0].station == 5000.0 and bands.ticks[-1].station == 6000.0
    with pytest.raises(ValueError):
        compute_bands(alignment, evaluation, -10.0, 100.0)
    with pytest.raises(ValueError):
        compute_bands(alignment, evaluation, 600.0, 600.0)


def test_the_tram_fixture_turns_left_and_its_mirror_turns_right(tram_alignments):
    alignments = list(tram_alignments.values())
    for alignment in alignments:
        arcs = [r for r in compute_bands(alignment).horizontal if r.kind == "arc"]
        assert arcs and all(r.direction == "left" for r in arcs)
        lines = [r for r in compute_bands(alignment).horizontal if r.kind == "line"]
        assert all(r.direction == "straight" for r in lines)
    street = next(a for a in alignments if a.name == "street")
    mirrored = []
    for seg in street.horizontal.segments:
        if isinstance(seg, CircularArc):
            mirrored.append(
                CircularArc(seg.start_x, -seg.start_y, -seg.heading_start, seg.length, -seg.curvature)
            )
        else:
            mirrored.append(Line(seg.start_x, -seg.start_y, -seg.heading_start, seg.length))
    horizontal = HorizontalAlignment(tuple(mirrored), street.horizontal.station_start)
    mirror = Alignment(horizontal, street.vertical, street.cant, mode=street.mode)
    arcs = [r for r in compute_bands(mirror).horizontal if r.kind == "arc"]
    assert [r.direction for r in arcs] == ["right"]
    assert arcs[0].radius == 1.0 / abs(street.horizontal.segments[1].curvature)


def test_a_tram_design_names_its_left_and_right_curves():
    design = AlignmentDesign(
        id="tram",
        name="tram",
        mode=Mode.LIGHT_RAIL_TRAM,
        station_start=0.0,
        pis=(PI(0.0, 0.0, None), PI(200.0, 0.0, 60.0), PI(300.0, 150.0, 50.0), PI(500.0, 150.0, None)),
        vpis=(VPI(0.0, 200.0), VPI(400.0, 200.0)),
    )
    evaluation = evaluate_full(design)
    arcs = [r for r in compute_bands(evaluation.alignment, evaluation).horizontal if r.kind == "arc"]
    assert [r.direction for r in arcs] == ["left", "right"]
    assert [r.radius for r in arcs] == [60.0, 50.0]


def test_the_bands_of_the_full_kralupy_line_take_under_50_ms(kralupy_design):
    _design, evaluation = kralupy_design
    times = []
    for _ in range(SAMPLES):
        started = time.perf_counter()
        compute_bands(evaluation.alignment, evaluation)
        times.append((time.perf_counter() - started) * 1000.0)
    median = statistics.median(times)
    print(f"T-175 bands, full Kralupy line: median {median:.2f} ms, max {max(times):.2f} ms")
    assert median < BUDGET_MS


def test_the_golden_bands_are_those_the_backend_computes():
    golden = json.loads(GOLDEN.read_text(encoding="utf-8"))
    _assert_matches_golden(json.loads(json.dumps(_make_golden_module().bands())), golden)


# --- the VPI edits the profile editor sends -------------------------------------------------------------


def _profile_design() -> AlignmentDesign:
    return replace(
        _cant_design(),
        vpis=(
            VPI(1000.0, 200.0),
            VPI(1800.0, 206.0, 9000.0),
            VPI(2800.0, 204.0, 15000.0),
            VPI(4000.0, 199.0),
        ),
        cant=(),
        chainage_breaks=(),
    )


def _changed_stations(before, after) -> np.ndarray:
    stations = np.linspace(before.station_start, before.station_end, 20001)
    changed = np.abs(before.vertical.elevation(stations) - after.vertical.elevation(stations)) > 0.0
    return stations[changed]


def test_inserting_a_vpi_on_its_grade_keeps_the_profile_and_deleting_it_restores_the_design():
    design = _profile_design()
    base = evaluate_full(design)
    grade = (design.vpis[2].height - design.vpis[1].height) / (
        design.vpis[2].station - design.vpis[1].station
    )
    station = 2300.0
    inserted = insert_vpi(design, 2, VPI(station, design.vpis[1].height + grade * (station - 1800.0)), base)
    assert [v.station for v in inserted.design.vpis] == [1000.0, 1800.0, 2300.0, 2800.0, 4000.0]
    assert inserted.span.delta == 0.0
    deleted = delete_vpi(inserted.design, 2, inserted.evaluation)
    assert deleted.design == design


def test_a_vpi_insert_or_delete_spans_every_station_whose_height_changes():
    design = _profile_design()
    base = evaluate_full(design)
    inserted = insert_vpi(design, 2, VPI(2300.0, 212.0), base)
    changed = _changed_stations(base.alignment, inserted.evaluation.alignment)
    assert changed.size > 0
    lo, hi = inserted.span.before
    assert lo <= changed.min() and changed.max() <= hi
    deleted = delete_vpi(design, 1, base)
    changed = _changed_stations(base.alignment, deleted.evaluation.alignment)
    lo, hi = deleted.span.before
    assert changed.size > 0 and lo <= changed.min() and changed.max() <= hi
    assert lo == base.alignment.station_start


def test_the_end_vpis_cannot_be_deleted_and_nothing_is_inserted_outside_them():
    design = _profile_design()
    with pytest.raises(ValueError):
        delete_vpi(design, 0)
    with pytest.raises(ValueError):
        delete_vpi(design, len(design.vpis) - 1)
    with pytest.raises(ValueError):
        insert_vpi(design, 0, VPI(900.0, 200.0))
    with pytest.raises(ValueError):
        insert_vpi(design, len(design.vpis), VPI(4100.0, 200.0))


# --- the wire ------------------------------------------------------------------------------------------


@pytest.fixture
async def server_url():
    srv = await serve(host="127.0.0.1", port=0, allow_no_token=True)
    try:
        yield f"ws://127.0.0.1:{srv.sockets[0].getsockname()[1]}"
    finally:
        srv.close()
        await srv.wait_closed()


async def test_alignment_bands_answers_for_a_design_and_an_import_and_refuses_a_bad_range(server_url):
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await _kralupy(client)
        info = await client.ok("g", "project.get")
        import_id = info["alignments"][0]["alignment_id"]
        derived = await client.ok("d", "design.derive", {"alignment_id": import_id})
        design_id = derived["design_id"]
        reply = await client.ok("b", "alignment.bands", {"alignment_id": design_id})
        assert reply["alignment_id"] == design_id
        assert reply["revision"] == derived["revision"]
        assert reply["horizontal"] and reply["vertical"] and reply["ticks"]
        assert all(tick["ground_height"] is None for tick in reply["ticks"])
        golden = json.loads(GOLDEN.read_text(encoding="utf-8"))["kralupy"]
        for band in ("horizontal", "vertical", "ticks"):
            _assert_matches_golden(reply[band], golden[band], band)
        imported = await client.ok("i", "alignment.bands", {"alignment_id": import_id, "station_to": 2000.0})
        assert imported["chainage_breaks"] == []
        assert all(row["s0"] < 2000.0 for row in imported["horizontal"])
        envelope, _blobs = await client.call(
            "x", "alignment.bands", {"alignment_id": design_id, "station_from": -5.0}
        )
        assert envelope.type == "err" and envelope.error.code == "E_BAD_PARAMS"
        envelope, _blobs = await client.call("y", "alignment.bands", {"alignment_id": "nothing"})
        assert envelope.type == "err" and envelope.error.code == "E_NOT_FOUND"


async def test_a_vpi_inserted_and_deleted_over_the_wire_is_one_history_entry_each(server_url):
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await _kralupy(client)
        info = await client.ok("g", "project.get")
        derived = await client.ok(
            "d", "design.derive", {"alignment_id": info["alignments"][0]["alignment_id"]}
        )
        design_id = derived["design_id"]
        before = await client.ok("get", "design.get", {"design_id": design_id})
        first, second = before["vpis"][0], before["vpis"][1]
        station = 0.5 * (first["station"] + second["station"])
        vpi = {"station": station, "height": 0.5 * (first["height"] + second["height"]) + 1.0}
        await client.ok(
            "ins",
            "design.edit",
            {"design_id": design_id, "edit": {"kind": "insert_vpi", "index": 1, "vpi": vpi}},
        )
        after = await client.ok("get2", "design.get", {"design_id": design_id})
        assert len(after["vpis"]) == len(before["vpis"]) + 1
        assert after["vpis"][1]["station"] == station
        await client.ok(
            "del", "design.edit", {"design_id": design_id, "edit": {"kind": "delete_vpi", "index": 1}}
        )
        again = await client.ok("get3", "design.get", {"design_id": design_id})
        assert again["vpis"] == before["vpis"]
        await client.ok("u", "history.undo")
        undone = await client.ok("get4", "design.get", {"design_id": design_id})
        assert undone["vpis"] == after["vpis"]
