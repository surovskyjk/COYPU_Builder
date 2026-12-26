"""T-318: the buildings as the looks draw them (`coypu_io_mesh/building_shell.py`): the choice of a roof by
the plan, the outward faces, the facade numbers, and the limits that keep a dense tile in one frame."""

from __future__ import annotations

import numpy as np
import pytest

from coypu_io_mesh import building_shell as shell
from coypu_io_mesh.building_shell import RoofForm, roof_form
from test_buildings_mesh import _build, _draped, _polygon, _square_with_hole

HOUSE = [(0.0, 0.0), (12.0, 0.0), (12.0, 8.0), (0.0, 8.0)]
IDS = [f"building-{k}" for k in range(60)]


def _ring(*points: tuple[float, float]) -> list[list[np.ndarray]]:
    return [[np.array(points, dtype=np.float64)]]


def _shell_of(ring, key="g1", heights=None, height="7"):
    feature = _polygon([ring], attributes={"height": height})
    mesh = _build([_draped(feature, heights=heights, key=key)])
    return mesh.surfaces[2], mesh


def test_a_house_takes_a_pitched_roof_and_both_forms_occur():
    forms = {roof_form(_ring(*HOUSE), 7.0, key)[0] for key in IDS}
    assert forms == {RoofForm.GABLED, RoofForm.HIPPED}


def test_a_square_house_is_hipped_more_often_than_a_long_one():
    def hipped(ring):
        return sum(roof_form(_ring(*ring), 7.0, key)[0] is RoofForm.HIPPED for key in IDS)

    assert hipped([(0, 0), (9, 0), (9, 9), (0, 9)]) > hipped([(0, 0), (20, 0), (20, 9), (0, 9)]) + 5


@pytest.mark.parametrize(
    ("polygons", "height", "why"),
    [
        (_ring((0, 0), (12, 0), (12, 4), (5, 4), (5, 10), (0, 10)), 7.0, "an L"),
        (_ring((0, 0), (40, 0), (40, 22), (0, 22)), 7.0, "too wide"),
        (_ring(*HOUSE), 30.0, "too high"),
        (_ring(*HOUSE), 2.5, "too low"),
        (_ring((0, 0), (12, 0), (4, 8), (0, 8)), 7.0, "no rectangle"),
        (_ring((0, 0), (12, 0), (6, 9)), 7.0, "a triangle"),
        (_ring((0, 0), (12, 0), (12, 2), (0, 2)), 7.0, "too narrow"),
        (_ring(*HOUSE) + _ring(*HOUSE), 7.0, "two parts"),
    ],
)
def test_every_other_plan_takes_a_flat_roof(polygons, height, why):
    assert roof_form(polygons, height, "b") == (RoofForm.FLAT, None), why


def test_a_point_on_a_wall_and_the_rings_direction_do_not_change_the_roof():
    extra = [(0.0, 0.0), (6.0, 0.05), (12.0, 0.0), (12.0, 8.0), (0.0, 8.0)]
    form, corners = roof_form(_ring(*HOUSE), 7.0, "b")
    assert roof_form(_ring(*extra), 7.0, "b") == (form, corners)
    turned, back = roof_form(_ring(*HOUSE[::-1]), 7.0, "b")
    assert turned is form and sorted(back) == sorted(corners)


def test_the_roof_belongs_to_the_buildings_id_alone():
    alone, _ = _shell_of(HOUSE, key="g7")
    feature = _polygon([HOUSE], attributes={"height": "7"})
    others = [_draped(_polygon([[(50, 0), (60, 0), (60, 9), (50, 9)]]), key="g1"), _draped(feature, key="g7")]
    both = _build(others).surfaces[2]
    start = both.object_ranges[1]
    own = both.positions[both.indices[start:]]
    np.testing.assert_allclose(own, alone.positions[alone.indices], atol=1e-5)


@pytest.mark.parametrize("key", IDS[:12])
def test_every_face_is_drawn_from_outside_and_the_top_is_the_blocks(key):
    surface, mesh = _shell_of(HOUSE, key=key)
    corners = surface.positions[surface.indices.reshape(-1, 3)].astype(np.float64)
    normals = surface.normals[surface.indices.reshape(-1, 3)[:, 0]]
    faces = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
    assert np.all(np.sum(faces * normals, axis=1) < 0.0)  # clockwise seen from outside
    walls = np.abs(surface.facade[:, 2]) > 0.0
    outward = surface.positions[walls] - surface.positions[walls].mean(axis=0)
    assert np.all(np.sum(outward[:, [0, 2]] * surface.normals[walls][:, [0, 2]], axis=1) > 0.0)
    top = surface.positions[surface.facade[:, 3] != shell.COVER_CHIMNEY, 1].max()
    assert top == pytest.approx(mesh.surfaces[1].positions[:, 1].max() + shell.ROOF_THICKNESS_M, abs=1e-3)


def test_the_facade_numbers_measure_the_wall_and_one_wall_holds_the_door():
    surface, _mesh = _shell_of([(0, 0), (30, 0), (30, 20), (0, 20)], heights=np.array([100, 101, 101, 100]))
    walls = surface.facade[np.abs(surface.facade[:, 2]) > 0.0].reshape(-1, 4, 4)
    assert sorted(np.abs(walls[:, 0, 2])) == [20.0, 20.0, 30.0, 30.0]
    assert [wall[0, 2] for wall in walls if wall[0, 2] < 0.0] == [-30.0]
    for wall in walls:
        length = abs(wall[0, 2])
        assert sorted({float(x) for x in wall[:, 0]}) == [-0.5 * length, 0.5 * length]
        # The ground floor is on the highest ground, 101 m; the foot 1 m lower, the top 7 m over the median.
        assert (wall[:, 1].min(), wall[:, 1].max()) == (-1.0, 6.5)
        assert np.all(wall[:, 3] == 6.5)


def test_a_flat_roof_sinks_behind_its_parapet_and_a_courtyard_has_one_too():
    surface = _build([_draped(_square_with_hole())]).surfaces[2]
    covers = surface.facade[surface.facade[:, 2] == 0.0]
    heights = surface.positions[surface.facade[:, 2] == 0.0][:, 1]
    floor = heights[covers[:, 3] == shell.COVER_FLAT]
    assert np.allclose(floor, heights.max() - shell.PARAPET_M, atol=1e-4)
    level = surface.normals[:, 1] > 0.9
    cap = level & (surface.facade[:, 3] == shell.COVER_EDGE) & (surface.facade[:, 2] == 0.0)
    assert cap.sum() == 4 * 8  # a strip along each edge of the outline and of the courtyard


def test_a_plan_too_narrow_for_a_parapet_has_a_level_roof():
    surface, mesh = _shell_of([(0, 0), (20, 0), (20, 0.9), (0, 0.9)])
    flat = surface.positions[surface.facade[:, 3] == shell.COVER_FLAT][:, 1]
    assert np.allclose(flat, mesh.surfaces[1].positions[:, 1].max())


def test_a_dense_tile_turns_to_plain_blocks_and_then_leaves_the_shell_out(monkeypatch):
    houses = [
        _draped(_polygon([[(x, 0), (x + 9, 0), (x + 9, 8), (x, 8)]]), key=f"b{x}") for x in range(0, 200, 20)
    ]
    full = _build(houses).surfaces[2]
    monkeypatch.setattr(shell, "DETAILED_MAX_VERTICES", 100)
    plain = _build(houses).surfaces[2]
    assert len(plain.positions) < len(full.positions)
    last = plain.indices[plain.object_ranges[-2] :]
    assert len(last) == 3 * (8 + 2)  # four walls and a flat roof
    monkeypatch.setattr(shell, "SHELL_MAX_BYTES", 1000)
    assert [surface.name for surface in _build(houses).surfaces] == ["walls", "roofs"]
