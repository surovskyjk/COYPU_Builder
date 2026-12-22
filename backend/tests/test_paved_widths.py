"""T-265 contract 1 (the backend half): `alignment.paved_widths`, the carriageway the 3D view draws a street
as.

- A trolleybus design with no section is the mode's default width over its whole range; with `trolleybus_road`
  assigned, its `carriageway_edge` points (the lane width either side); a section over part of it leaves the
  rest at the default width.
- A rail design has no spans; an unknown id is not found.
"""

from __future__ import annotations

import pytest

from coypu_protocol.messages import ErrorCode
from coypu_server import paved_widths
from coypu_server.session import Session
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


async def test_a_street_without_a_section_is_its_modes_default_width():
    session, ids = await _project()
    half = paved_widths.DEFAULT_WIDTH_M[paved_widths.Mode.TROLLEYBUS] / 2.0
    assert await _spans(session, ids["trolleybus"]) == [(0.0, pytest.approx(LENGTH_M), half, half)]


async def test_a_streets_section_gives_its_carriageway_edges_and_the_rest_the_default():
    session, ids = await _project()
    await _assign(session, ids["trolleybus"], 100.0, 400.0)
    half = paved_widths.DEFAULT_WIDTH_M[paved_widths.Mode.TROLLEYBUS] / 2.0
    spans = await _spans(session, ids["trolleybus"])
    assert [span[:2] for span in spans] == [(0.0, 100.0), (100.0, 400.0), (400.0, pytest.approx(LENGTH_M))]
    assert spans[0][2:] == (half, half) and spans[2][2:] == (half, half)
    assert spans[1][2] == pytest.approx(LANE_M, abs=1e-9) and spans[1][3] == pytest.approx(LANE_M, abs=1e-9)


async def test_a_rail_design_has_no_spans_and_an_unknown_id_is_not_found():
    session, ids = await _project()
    got = await ok(session, "alignment.paved_widths", {"alignment_id": ids["light_rail_tram"]})
    assert got["mode"] == "light_rail_tram" and got["spans"] in ((), [])
    error = await refused(session, "alignment.paved_widths", {"alignment_id": "no-such-id"})
    assert error.code == ErrorCode.NOT_FOUND
    assert error.key == "alignment.paved_widths_unknown"
