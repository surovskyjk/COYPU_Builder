"""`design.fit_points` and the short refusals of a drawing (T-299): what the user's points make, PI by PI."""

from __future__ import annotations

import math

import pytest

from coypu_design.alignment import draw_fit
from coypu_design.alignment.start import CurveDefaults
from coypu_server.inproc import InProcessError, InProcessSession

EAST, NORTH = -740000.0, -1040000.0


def _points(*offsets):
    return [[EAST + e, NORTH + n] for e, n in offsets]


ONE_CURVE = _points((0, 0), (300, 0), (600, 300))
TWO_CURVES = _points((0, 0), (300, 0), (600, 300), (900, 300))


@pytest.fixture
def session():
    opened = InProcessSession()
    yield opened
    opened.close()


def _plain(radius=100.0):
    return CurveDefaults(radius, "none", lambda _r: 0.0)


def test_the_largest_radius_is_the_tangent_over_the_half_angle():
    fit = draw_fit.fit_points([(0.0, 0.0), (100.0, 0.0), (100.0, 100.0)], _plain(50.0))
    assert fit.feasible and fit.pis[0].ok
    assert fit.pis[0].fits_m == pytest.approx(100.0, abs=1.0)
    assert fit.length_m == pytest.approx(200.0 - 2 * 50.0 + 50.0 * math.pi / 2)


def test_a_straight_between_two_pis_is_shared_in_half():
    fit = draw_fit.fit_points([(0.0, 0.0), (100.0, 0.0), (100.0, 100.0), (200.0, 100.0)], _plain(80.0))
    assert not fit.feasible
    assert [pi.ok for pi in fit.pis] == [False, False]
    assert [pi.fits_m for pi in fit.pis] == pytest.approx([50.0, 50.0], abs=1.0)
    assert fit.length_m == pytest.approx(300.0)


def test_only_the_pi_whose_own_radius_is_too_large_is_called_wrong():
    points = [(0.0, 0.0), (1000.0, 0.0), (2000.0, 0.0), (2000.0, 50.0)]
    points[2] = (2000.0, 100.0)
    points[3] = (2000.0, 130.0)
    fit = draw_fit.fit_points(points, _plain(200.0))
    assert [pi.ok for pi in fit.pis] == [True, False]


def test_a_radius_that_fits_is_one_the_design_takes(session):
    session.new_project(crs="EPSG:5514", template="heavy_rail_single")
    fit = session.call("design.fit_points", {"points": ONE_CURVE})
    assert (fit["radius_m"], fit["feasible"]) == (1000.0, False)
    (pi,) = fit["pis"]
    assert (pi["index"], pi["ok"]) == (1, False)

    def drawn(radius):
        plain = CurveDefaults(radius, "clothoid", lambda r: max(40.0, 0.05 * r))
        return draw_fit.fit_points([tuple(p) for p in ONE_CURVE], plain).feasible

    assert drawn(pi["fits_m"])
    assert not drawn(pi["fits_m"] + 2.0)


def test_no_points_give_the_radius_of_the_template(session):
    session.new_project(crs="EPSG:5514", template="tram")
    assert session.call("design.fit_points")["radius_m"] == 100.0
    session.new_project(crs="EPSG:5514")
    bare = session.call("design.fit_points", {"points": ONE_CURVE})
    assert (bare["radius_m"], bare["feasible"], bare["pis"]) == (None, True, [])
    assert bare["length_m"] == pytest.approx(300.0 + 300.0 * math.sqrt(2.0))


def test_a_refused_drawing_has_one_short_sentence_for_each_bad_pi(session):
    session.new_project(crs="EPSG:5514", template="heavy_rail_single")
    with pytest.raises(InProcessError) as one:
        session.call("design.create_from_points", {"name": "Main", "points": ONE_CURVE})
    fits = session.call("design.fit_points", {"points": ONE_CURVE})["pis"][0]["fits_m"]
    assert one.value.key == "design.draw_radius"
    assert f"PI 1: a radius of 1000 m does not fit; {fits:.0f} m does" in str(one.value)
    with pytest.raises(InProcessError) as two:
        session.call("design.create_from_points", {"name": "Main", "points": TWO_CURVES})
    assert "PI 1:" in str(two.value) and "PI 2:" in str(two.value)
    assert len(str(two.value)) < 200
    assert session.call("project.get")["alignments"] == []


def test_a_request_without_a_project_says_what_to_do(session):
    with pytest.raises(InProcessError) as refused:
        session.call("design.fit_points")
    assert (refused.value.code, refused.value.key) == ("E_NO_PROJECT", "project.none_open")
    assert "project.new" not in str(refused.value)


def test_a_corridor_without_a_section_names_the_design(session):
    session.new_project(crs="EPSG:5514", template="tram")
    points = _points((0, 0), (300, 0))
    design_id = session.call("design.create_from_points", {"name": "Main street", "points": points})[
        "design_id"
    ]
    with pytest.raises(InProcessError) as refused:
        session.call("corridor.build", {"design_id": design_id})
    assert refused.value.key == "corridor.no_sections"
    assert "Main street has no section yet" in str(refused.value)
    assert design_id not in str(refused.value)


def test_a_tram_line_drawn_here_runs_with_a_vehicle_of_the_catalogue(session):
    session.new_project(crs="EPSG:5514", template="tram", base_point=(EAST, NORTH, 250.0))
    points = _points((0, 0), (200, 0), (400, 80), (600, 80))
    design_id = session.call("design.create_from_points", {"name": "Main street", "points": points})[
        "design_id"
    ]
    made = session.call("trainset.create", {"spec_key": "tram_lowfloor_generic"})
    listed = session.call("coypu.scenarios", {"alignment_id": design_id})["vehicles"]
    assert [vehicle["trainset_id"] for vehicle in listed] == [made["trainset_id"]]
    assert listed[0]["permitted_tiers"]
    reply = session.call("kinematics.compute", {"alignment_id": design_id, "directions": [1]})
    (run,) = reply["runs"]
    length = run["station_end"] - run["station_start"]
    assert length == pytest.approx(600.0, abs=20.0)
    assert length / (70.0 / 3.6) < run["duration_s"] < 200.0
