"""T-265 contract 1 (the backend half) and T-270 contracts 1 and 3: `alignment.paved_widths`, the carriageway
the 3D view draws a street as.

- A trolleybus design with no section takes the `carriageway_edge` points of the mode's section (the built-in
  `trolleybus_road`, or the project's own section of the mode before it); with `trolleybus_road` assigned,
  its own points (the lane width either side); a section over part of it leaves the rest at the mode's
  section's width. A mode with no section that gives edges takes the fixed width, and each span names its
  source. An imported street reads the mode's section too.
- A street a tram street crossing takes as its second track has a gap in its spans: the footprint of the
  solver's rails along the street, gauge faces and heads, `0.5 · width / tan(angle) + (gauge / 2 + head) ·
  sin(angle)` either side of the crossing for straight tracks, so no rail end lies under the strip at any
  angle, with the tram's rail head over the street's profile at its corners. Two crossings whose gaps
  overlap, or lie closer than `GAP_JOIN_M`, make one gap; without a crossing there is none.
- No span is shorter than `MIN_SPAN_M`, at a region's end or beside a gap.
- A rail design has no spans; an unknown id is not found.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from coypu_kernel.lrs import project_xy, to_xyz
from coypu_protocol.messages import ErrorCode
from coypu_server import junction_core, paved_widths
from coypu_server.session import Session
from fixtures.synthetic.junctions import CROSSING_HALF_LENGTH_M, crossing_design, place
from fixtures.synthetic.placement import ok, refused

LANE_M = 2.25
LENGTH_M = 600.0


async def _project() -> tuple[Session, dict[str, str]]:
    session = Session(session_id="paved", expected_token=None, hello_received=True)
    await ok(session, "project.new", {"crs": "EPSG:5514"})
    ids = {}
    for mode in ("trolleybus", "light_rail_tram"):
        created = await ok(
            session,
            "design.create",
            {
                "name": mode,
                "mode": mode,
                "pis": [{"e": 0.0, "n": 0.0}, {"e": LENGTH_M, "n": 0.0}],
                "vpis": [{"station": 0.0, "height": 200.0}, {"station": LENGTH_M, "height": 200.0}],
            },
        )
        ids[mode] = created["design_id"]
    return session, ids


async def _assign(session: Session, design_id: str, station_from: float, station_to: float) -> None:
    listed = await ok(session, "section.list")
    (ref,) = [item["section_ref"] for item in listed["sections"] if item["name"] == "trolleybus_road"]
    region = {
        "station_from": station_from,
        "station_to": station_to,
        "section_ref": ref,
        "parameter_overrides": {"lane_width": f"{LANE_M} m"},
    }
    await ok(session, "section.assign", {"design_id": design_id, "regions": [region]})


async def _spans(session: Session, alignment_id: str) -> list[tuple[float, float, float, float]]:
    got = await ok(session, "alignment.paved_widths", {"alignment_id": alignment_id})
    assert got["alignment_id"] == alignment_id
    return [(s["station_from"], s["station_to"], s["left_m"], s["right_m"]) for s in got["spans"]]


BUILTIN_LANE_M = 3.5  # trolleybus_road's own lane_width
PROJECT_LANE_M = 3.0  # the project's own trolleybus section, a copy of trolleybus_road with this lane width


async def test_a_street_without_a_section_takes_its_modes_section():
    session, ids = await _project()
    got = await ok(session, "alignment.paved_widths", {"alignment_id": ids["trolleybus"]})
    assert got["mode_section"] == "trolleybus_road"
    assert [span["source"] for span in got["spans"]] == [paved_widths.MODE_SECTION]
    half = BUILTIN_LANE_M
    assert await _spans(session, ids["trolleybus"]) == [(0.0, pytest.approx(LENGTH_M), half, half)]


async def test_a_streets_section_gives_its_carriageway_edges_and_the_rest_the_modes_section():
    session, ids = await _project()
    await _assign(session, ids["trolleybus"], 100.0, 400.0)
    got = await ok(session, "alignment.paved_widths", {"alignment_id": ids["trolleybus"]})
    assert [span["source"] for span in got["spans"]] == [
        paved_widths.MODE_SECTION,
        paved_widths.SECTION,
        paved_widths.MODE_SECTION,
    ]
    spans = await _spans(session, ids["trolleybus"])
    assert [span[:2] for span in spans] == [(0.0, 100.0), (100.0, 400.0), (400.0, pytest.approx(LENGTH_M))]
    assert spans[0][2:] == (BUILTIN_LANE_M, BUILTIN_LANE_M) and spans[2][2:] == (
        BUILTIN_LANE_M,
        BUILTIN_LANE_M,
    )
    assert spans[1][2] == pytest.approx(LANE_M, abs=1e-9) and spans[1][3] == pytest.approx(LANE_M, abs=1e-9)


async def test_a_table_cuts_the_street_at_its_points_and_keeps_the_widest_and_the_narrowest():
    """T-320: 2.25 m up to 200 m, 3.45 m from 300 m to 500 m, and 3 m from 501 m on."""
    session, ids = await _project()
    await _assign(session, ids["trolleybus"], 0.0, LENGTH_M)
    region = (await ok(session, "design.get", {"design_id": ids["trolleybus"]}))["section_regions"][0]
    points = [(200.0, "2.25 m"), (300.0, "3.45 m"), (500.0, "3.45 m"), (501.0, "3 m")]
    region["parameter_overrides"] = {}
    region["parameter_profiles"] = {"lane_width": [{"station": s, "value": v} for s, v in points]}
    await ok(session, "section.assign", {"design_id": ids["trolleybus"], "regions": [region]})
    spans = await _spans(session, ids["trolleybus"])
    assert spans[0] == (0.0, 200.0, pytest.approx(2.25), pytest.approx(2.25))
    (wide,) = [k for k, span in enumerate(spans) if span[:2] == (300.0, 500.0)]
    assert spans[wide][2:] == (pytest.approx(3.45), pytest.approx(3.45))
    assert spans[-1] == (501.0, pytest.approx(LENGTH_M), pytest.approx(3.0), pytest.approx(3.0))
    ramp = spans[1:wide]
    assert [a[1] for a in spans[:-1]] == [b[0] for b in spans[1:]]
    assert len(ramp) == 13 and [span[2] for span in ramp] == sorted(span[2] for span in ramp)
    for lo, hi, left, _right in ramp:  # each piece as wide as the street in it
        assert 2.25 + 0.012 * (lo - 200.0) - 1e-6 <= left <= 2.25 + 0.012 * (hi - 200.0) + 1e-6
    assert (ramp[0][2], ramp[-1][2]) == pytest.approx((2.25, 3.45), abs=1e-4)


async def _project_section(session: Session, lane_m: float) -> str:
    """A copy of `trolleybus_road` the project holds, with its lane width set; its name."""
    listed = await ok(session, "section.list")
    (ref,) = [item["section_ref"] for item in listed["sections"] if item["name"] == "trolleybus_road"]
    copied = await ok(session, "section.duplicate", {"section_ref": ref})
    await ok(
        session,
        "section.update_parameters",
        {"section_ref": copied["section_ref"], "values": {"lane_width": f"{lane_m} m"}},
    )
    names = {item["name"] for item in (await ok(session, "section.list"))["sections"]}
    (name,) = names - {item["name"] for item in listed["sections"]}
    return name


async def test_the_projects_own_section_of_the_mode_comes_before_the_built_in_one():
    """Contract 3: the project's section of the mode gives the width, not the fixed one, even where the two
    differ; an imported street of the mode reads it too."""
    session, ids = await _project()
    name = await _project_section(session, PROJECT_LANE_M)
    got = await ok(session, "alignment.paved_widths", {"alignment_id": ids["trolleybus"]})
    assert got["mode_section"] == name
    assert [(span["left_m"], span["right_m"], span["source"]) for span in got["spans"]] == [
        (
            pytest.approx(PROJECT_LANE_M, abs=1e-9),
            pytest.approx(PROJECT_LANE_M, abs=1e-9),
            paved_widths.MODE_SECTION,
        )
    ]
    fixed = paved_widths.DEFAULT_WIDTH_M[paved_widths.Mode.TROLLEYBUS] / 2.0
    assert fixed != pytest.approx(PROJECT_LANE_M)
    project = session.project
    entry = project.design_entry(ids["trolleybus"])
    alignment = junction_core.evaluation(project, entry).alignment
    (imported,) = paved_widths.import_spans(project, alignment)
    assert (imported.left_m, imported.right_m) == (
        pytest.approx(PROJECT_LANE_M, abs=1e-9),
        pytest.approx(PROJECT_LANE_M, abs=1e-9),
    )
    assert imported.source == paved_widths.MODE_SECTION
    assert (imported.station_from, imported.station_to) == (0.0, pytest.approx(LENGTH_M))


async def test_a_mode_whose_section_gives_no_edges_takes_the_fixed_width_and_says_so():
    """No section of `road_service` exists, built in or in the project, so its fixed width applies. A project
    section of the trolleybus mode whose points carry no `carriageway_edge` code comes before the built-in
    one and gives no edge, so the fixed width applies there too."""
    session, ids = await _project()
    created = await ok(
        session,
        "design.create",
        {
            "name": "Service",
            "mode": "road_service",
            "pis": [{"e": 0.0, "n": 100.0}, {"e": LENGTH_M, "n": 100.0}],
            "vpis": [{"station": 0.0, "height": 200.0}, {"station": LENGTH_M, "height": 200.0}],
        },
    )
    got = await ok(session, "alignment.paved_widths", {"alignment_id": created["design_id"]})
    half = paved_widths.DEFAULT_WIDTH_M[paved_widths.Mode.ROAD_SERVICE] / 2.0
    assert got["mode_section"] is None
    assert [(span["left_m"], span["right_m"], span["source"]) for span in got["spans"]] == [
        (half, half, paved_widths.FIXED)
    ]
    listed = await ok(session, "section.list")
    (ref,) = [item["section_ref"] for item in listed["sections"] if item["name"] == "trolleybus_road"]
    copied = await ok(session, "section.duplicate", {"section_ref": ref})
    text = (await ok(session, "section.get_text", {"section_ref": copied["section_ref"]}))["text"]
    assert paved_widths.EDGE_CODE in text
    await ok(
        session,
        "section.replace_text",
        {"section_ref": copied["section_ref"], "text": text.replace(paved_widths.EDGE_CODE, "lane_edge")},
    )
    got = await ok(session, "alignment.paved_widths", {"alignment_id": ids["trolleybus"]})
    bus_half = paved_widths.DEFAULT_WIDTH_M[paved_widths.Mode.TROLLEYBUS] / 2.0
    assert got["mode_section"] == "trolleybus_road_copy"
    assert [(span["left_m"], span["right_m"], span["source"]) for span in got["spans"]] == [
        (bus_half, bus_half, paved_widths.FIXED)
    ]


# --- the gap where a tram crosses (T-270, contract 1) -----------------------------------------------------

TRAM_STATION = 1000.0
ANGLE_DEG = 60.0
STEEPEST_DEG = 30.0 + 1e-9
GAP_M = 1e-6


async def _crossed(angle_deg: float = ANGLE_DEG) -> tuple[Session, str, str]:
    """A tram track from 0 to 2000 m and a trolleybus street crossing it at its 1000 m, at `angle_deg` (60
    degrees by default), through the street's own 300 m."""
    session = Session(session_id="gap", expected_token=None, hello_received=True)
    await ok(session, "project.new", {"crs": "EPSG:5514"})
    tram = await ok(
        session,
        "design.create",
        {
            "name": "Tram",
            "mode": "light_rail_tram",
            "pis": [{"e": 0.0, "n": 0.0}, {"e": 2000.0, "n": 0.0}],
            "vpis": [{"station": 0.0, "height": 200.0}, {"station": 2000.0, "height": 200.0}],
        },
    )
    street = await crossing_design(session, tram["design_id"], TRAM_STATION, angle_deg, mode="trolleybus")
    return session, tram["design_id"], street


def _rail_half_width(session: Session, junction_id: str) -> float:
    """Half the track's outer rail width: half the gauge plus a rail head, from the placed family."""
    project = session.project
    assert project is not None
    _row, record = junction_core.row_of(project, junction_id)
    family = junction_core.family_by_hash(project, record.family_hash)
    assert family is not None and family.family.rail is not None
    return 0.5 * family.family.gauge_m + family.family.rail.head_width_m


def _footprint(width: float, angle_deg: float, half_width: float) -> float:
    """The rails' reach along the street either side of the crossing, for straight tracks: the solver lays
    them `0.5 · width / sin(angle)` either side along the tram."""
    angle = math.radians(angle_deg)
    return 0.5 * width / math.tan(angle) + half_width * math.sin(angle)


async def test_a_street_crossed_by_a_tram_has_a_gap_over_the_crossings_extent_along_the_street():
    session, tram, street = await _crossed()
    before = await ok(session, "alignment.paved_widths", {"alignment_id": street})
    assert before["gaps"] in ((), [])
    assert [(s["station_from"], s["station_to"]) for s in before["spans"]] == [
        (0.0, pytest.approx(2.0 * CROSSING_HALF_LENGTH_M))
    ]
    placed = await place(session, "tram_street_crossing", tram, TRAM_STATION, second=street)
    got = await ok(session, "alignment.paved_widths", {"alignment_id": street})
    reach = _footprint(2.0 * BUILTIN_LANE_M, ANGLE_DEG, _rail_half_width(session, placed["junction_id"]))
    (gap,) = got["gaps"]
    assert gap["station_from"] == pytest.approx(CROSSING_HALF_LENGTH_M - reach, abs=GAP_M)
    assert gap["station_to"] == pytest.approx(CROSSING_HALF_LENGTH_M + reach, abs=GAP_M)
    assert list(gap["junction_ids"]) == [placed["junction_id"]] and list(gap["track_ids"]) == [tram]
    assert (gap["left_m"], gap["right_m"]) == (BUILTIN_LANE_M, BUILTIN_LANE_M)
    assert gap["rise_m"] == pytest.approx([0.0] * 4, abs=1e-6)  # the street is level with the tram
    spans = [(s["station_from"], s["station_to"]) for s in got["spans"]]
    assert spans == [
        (0.0, gap["station_from"]),
        (gap["station_to"], pytest.approx(2.0 * CROSSING_HALF_LENGTH_M)),
    ]
    await ok(session, "junction.delete", {"id": placed["junction_id"]})
    after = await ok(session, "alignment.paved_widths", {"alignment_id": street})
    assert after["gaps"] in ((), []) and after["spans"] == before["spans"]


async def test_a_gaps_rise_is_the_rail_head_over_the_streets_profile():
    session, tram, street = await _crossed()
    for index in (0, 1):
        await ok(
            session,
            "design.edit",
            {"design_id": street, "edit": {"kind": "move_vpi", "index": index, "height": 200.3}},
        )
    await place(session, "tram_street_crossing", tram, TRAM_STATION, second=street)
    (gap,) = (await ok(session, "alignment.paved_widths", {"alignment_id": street}))["gaps"]
    assert gap["rise_m"] == pytest.approx([-0.3] * 4, abs=1e-6)


async def test_two_crossings_whose_gaps_overlap_make_one_gap():
    session, tram, street = await _crossed()
    parallel = await ok(session, "design.add_parallel", {"reference_id": tram, "side": 1, "rule": {"d": 3.0}})
    first = await place(session, "tram_street_crossing", tram, TRAM_STATION, second=street)
    second = await place(session, "tram_street_crossing", parallel["design_id"], TRAM_STATION, second=street)
    got = await ok(session, "alignment.paved_widths", {"alignment_id": street})
    (gap,) = got["gaps"]
    reach = _footprint(2.0 * BUILTIN_LANE_M, ANGLE_DEG, _rail_half_width(session, first["junction_id"]))
    along = 3.0 / math.sin(math.radians(ANGLE_DEG))  # the parallel crosses the street this far along it
    assert gap["station_to"] - gap["station_from"] == pytest.approx(2.0 * reach + along, abs=GAP_M)
    assert sorted(gap["junction_ids"]) == sorted([first["junction_id"], second["junction_id"]])
    assert [(s["station_from"], s["station_to"]) for s in got["spans"]] == [
        (0.0, gap["station_from"]),
        (gap["station_to"], pytest.approx(2.0 * CROSSING_HALF_LENGTH_M)),
    ]


@pytest.mark.parametrize(("apart_m", "count"), [(0.49, 1), (1.5, 2)])
async def test_gaps_closer_than_the_joining_length_make_one_gap(apart_m: float, count: int):
    """T-272: a double track's two gaps 0.49 m apart are one gap from the first's start to the second's end,
    with no sliver of strip between them; 1.5 m apart they stay two, with the strip between them."""
    session, tram, street = await _crossed()
    first = await place(session, "tram_street_crossing", tram, TRAM_STATION, second=street)
    reach = _footprint(2.0 * BUILTIN_LANE_M, ANGLE_DEG, _rail_half_width(session, first["junction_id"]))
    along = 2.0 * reach + apart_m
    distance = along * math.sin(math.radians(ANGLE_DEG))
    parallel = await ok(
        session, "design.add_parallel", {"reference_id": tram, "side": 1, "rule": {"d": distance}}
    )
    second = await place(session, "tram_street_crossing", parallel["design_id"], TRAM_STATION, second=street)
    got = await ok(session, "alignment.paved_widths", {"alignment_id": street})
    gaps = got["gaps"]
    assert len(gaps) == count and len(got["spans"]) == count + 1
    assert gaps[-1]["station_to"] - gaps[0]["station_from"] == pytest.approx(along + 2.0 * reach, abs=GAP_M)
    ids = sorted([first["junction_id"], second["junction_id"]])
    assert sorted(item for gap in gaps for item in gap["junction_ids"]) == ids
    edges = [0.0, *(gap[key] for gap in gaps for key in ("station_from", "station_to"))]
    ends = [span[key] for span in got["spans"] for key in ("station_from", "station_to")]
    assert ends == [*edges, pytest.approx(2.0 * CROSSING_HALF_LENGTH_M)]


async def test_no_span_is_shorter_than_a_millimetre():
    """F396: a region that ends half a millimetre from the street's end, or from the next region, is taken up
    to it; one that ends 2 mm from the end keeps the span between. A piece shorter than a millimetre beside a
    gap is left out."""
    session, ids = await _project()
    end = (await _spans(session, ids["trolleybus"]))[0][1]
    await _assign(session, ids["trolleybus"], 0.0005, end - 0.0005)
    assert [span[:2] for span in await _spans(session, ids["trolleybus"])] == [(0.0, end)]
    await _assign(session, ids["trolleybus"], 0.0, end - 0.002)
    assert [span[:2] for span in await _spans(session, ids["trolleybus"])] == [
        (0.0, end - 0.002),
        (end - 0.002, end),
    ]
    (ref,) = [
        item["section_ref"]
        for item in (await ok(session, "section.list"))["sections"]
        if item["name"] == "trolleybus_road"
    ]
    regions = [
        {"station_from": lo, "station_to": hi, "section_ref": ref}
        for lo, hi in ((0.0, 200.0), (200.0005, end))
    ]
    await ok(session, "section.assign", {"design_id": ids["trolleybus"], "regions": regions})
    assert [span[:2] for span in await _spans(session, ids["trolleybus"])] == [(0.0, 200.0), (200.0, end)]
    span = paved_widths.PavedSpan(0.0, 50.0, 3.5, 3.5)
    gap = paved_widths.CrossingGap(10.0, 49.9995, 3.5, 3.5, (0.0, 0.0, 0.0, 0.0), (), ())
    assert [(s.station_from, s.station_to) for s in paved_widths.cut((span,), (gap,))] == [(0.0, 10.0)]


async def test_at_30_degrees_no_rail_end_lies_under_the_strip():
    """The architect's case for T-270: a 7 m street crossed at 30 degrees. Every point of the solver's rails,
    gauge face and head, lies inside the gap along the street, and none inside a span. 30 degrees is the
    family's least angle; the street is drawn a hair over it, as the plan geometry rounds it below."""
    session, tram, street = await _crossed(STEEPEST_DEG)
    placed = await place(session, "tram_street_crossing", tram, TRAM_STATION, second=street)
    got = await ok(session, "alignment.paved_widths", {"alignment_id": street})
    (gap,) = got["gaps"]
    half = _rail_half_width(session, placed["junction_id"])
    reach = _footprint(2.0 * BUILTIN_LANE_M, STEEPEST_DEG, half)
    assert gap["station_from"] == pytest.approx(CROSSING_HALF_LENGTH_M - reach, abs=GAP_M)
    assert gap["station_to"] == pytest.approx(CROSSING_HALF_LENGTH_M + reach, abs=GAP_M)
    project = session.project
    assert project is not None
    _row, record = junction_core.row_of(project, placed["junction_id"])
    solved = junction_core.solve_record(project, placed["junction_id"], record)
    rail_spec = solved.family.family.rail
    assert rail_spec is not None
    head = rail_spec.head_width_m
    rails = solved.solution.components.rails
    assert rails
    for rail in rails:
        s, y = rail.points[:, 0], rail.points[:, 1]
        for offset in (y, y + np.sign(y) * head):
            xyz = to_xyz(solved.tracks[tram], s, offset)
            along, across = project_xy(solved.tracks[street], xyz[:, :2])
            on_street = np.abs(across) <= BUILTIN_LANE_M
            assert on_street.any()
            assert np.all(along[on_street] >= gap["station_from"] - GAP_M)
            assert np.all(along[on_street] <= gap["station_to"] + GAP_M)
            for span in got["spans"]:
                inside = (along > span["station_from"] + GAP_M) & (along < span["station_to"] - GAP_M)
                assert not np.any(inside & on_street)


async def test_a_rail_design_has_no_spans_and_an_unknown_id_is_not_found():
    session, ids = await _project()
    got = await ok(session, "alignment.paved_widths", {"alignment_id": ids["light_rail_tram"]})
    assert got["mode"] == "light_rail_tram" and got["spans"] in ((), [])
    error = await refused(session, "alignment.paved_widths", {"alignment_id": "no-such-id"})
    assert error.code == ErrorCode.NOT_FOUND
    assert error.key == "alignment.paved_widths_unknown"
