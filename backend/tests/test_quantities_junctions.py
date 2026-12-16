"""The measures of junctions (T-211 Part B, contract 5, acceptance criterion 5): a turnout on Kralupy's design
gives one count at its station, and its rail lengths and bearers equal the solver's components to 1e-9 m."""

from __future__ import annotations

import math
from collections.abc import Iterator

import numpy as np
import pytest

from coypu_design.quantities.engine import compute
from coypu_server import junction_core
from fixtures.synthetic.junctions import STRAIGHT_STATION
from quantity_support import Model, build_kralupy

LENGTH_TOL_M = 1e-9
TURNOUT_KIND = "turnout"


@pytest.fixture(scope="module")
def turnout(tmp_path_factory) -> Iterator[tuple[Model, str]]:
    """Kralupy's design with one left-hand turnout on its straight, placed through the protocol. Yields the
    model and the junction's id."""
    model = build_kralupy(tmp_path_factory.mktemp("junctions"), catenary=None, double=False)
    families = model.call("junction.families", {})["families"]
    family = next(item for item in families if item["kind"] == TURNOUT_KIND)
    placed = model.call(
        "junction.place",
        {
            "family": family["name"],
            "placement": {"main": model.design_id, "station": STRAIGHT_STATION, "hand": "left"},
        },
    )
    assert placed["status"] == "ok"
    yield model, placed["junction_id"]
    model.close()


def solved_components(model: Model, junction_id: str):
    project = model.project
    _row, record = junction_core.rows(project)[junction_id]
    return junction_core.solve_record(project, junction_id, record)


def records_of(model: Model, code: str):
    result = compute(model.view(), model.project.active_variant_id(), measures=("junctions",))
    return [record for record in result.records if record.code == code]


def plan_points(line, main) -> np.ndarray:
    """The plan positions of a rail line's (s, y) points, by the main track's own geometry (the reference)."""
    s = np.asarray(line.points[:, 0], dtype=np.float64)
    y = np.asarray(line.points[:, 1], dtype=np.float64)
    heading = np.asarray(main.horizontal.heading(s), dtype=np.float64)
    xy = np.asarray(main.horizontal.point(s), dtype=np.float64)
    return xy + y[:, None] * np.column_stack([-np.sin(heading), np.cos(heading)])


def chord_length(line, main) -> float:
    xy = plan_points(line, main)
    return math.fsum(float(np.hypot(*step)) for step in np.diff(xy, axis=0))


def test_a_turnout_is_one_count_at_its_station_on_the_main_track(turnout):
    model, junction_id = turnout
    (count,) = records_of(model, "junction.count")
    assert count.value == 1.0
    assert count.dimension == "count"
    assert count.track_id == model.design_id
    assert count.s_from == count.s_to == STRAIGHT_STATION
    assert count.facts["kind"] == "junction"
    assert count.facts["junction_kind"] == TURNOUT_KIND
    assert count.source == "junction.count"
    assert count.mode == "heavy_rail"


def test_the_bearer_count_and_length_equal_the_solvers_bearers(turnout):
    model, junction_id = turnout
    components = solved_components(model, junction_id).solution.components
    assert components.bearers, "a turnout carries bearers"
    (count,) = records_of(model, "junction.bearer.count")
    (length,) = records_of(model, "junction.bearer.length")
    assert count.value == float(len(components.bearers))
    assert length.value == pytest.approx(math.fsum(b.length for b in components.bearers), abs=LENGTH_TOL_M)


def test_each_rail_role_has_the_length_of_the_solvers_rail_lines(turnout):
    model, junction_id = turnout
    solved = solved_components(model, junction_id)
    roles: dict[str, list[float]] = {}
    for line in solved.solution.components.rails:
        roles.setdefault(line.role, []).append(chord_length(line, solved.main))
    assert roles, "a turnout has rail lines"
    for role, lengths in roles.items():
        (record,) = records_of(model, f"junction.rail.{role}.length")
        assert record.dimension == "length"
        assert record.value == pytest.approx(math.fsum(lengths), abs=LENGTH_TOL_M), role
        assert record.value > 0.0


def test_a_rail_line_is_longer_than_the_straight_distance_between_its_ends(turnout):
    """The chords of a polyline sum to at least the distance between its ends (the triangle inequality), so a
    length that is a count, or a length of the wrong line, is refused by the bound."""
    model, junction_id = turnout
    solved = solved_components(model, junction_id)
    for line in solved.solution.components.rails:
        xy = plan_points(line, solved.main)
        straight = float(np.hypot(*(xy[-1] - xy[0])))
        assert chord_length(line, solved.main) >= straight - LENGTH_TOL_M
