"""T-321: `corridor.section` names the areas of a cross-section with their size and polygon, and the radius of
the axis there, so the panel can say what lies under the pointer and why the ballast bed has its shape."""

from __future__ import annotations

from dataclasses import replace

import numpy as np
import pytest

from coypu_design.quantities.measures_track import polygon_areas
from coypu_design.sections.evaluate import section_at
from coypu_server.section_areas import curve_radius, section_areas
from coypu_server.sections import section_dto
from test_double_track_volumes import laid, partial, tracks

CZECH = "cz_hr_double_60e2_b91s1"


def _shoelace(ring) -> float:
    x, y = np.asarray(ring, dtype=np.float64).T
    return abs(float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))) / 2.0


def test_each_area_comes_with_its_polygon_and_the_size_the_quantities_measure():
    design = laid(CZECH, *tracks(1, 4.0, 0.0, 1), -3.0)
    section = section_at(design, 800.0)
    rows = section_areas(design, section)
    named = design.regions[0].section.areas
    assert [row.code for row in rows] == [area.code for area in named]
    assert "ballast" in [row.code for row in rows]
    for row, area in zip(rows, named, strict=True):
        assert row.area_m2 == pytest.approx(
            float(polygon_areas([section], area.points, area.code)[0]), abs=1e-12
        )
        assert _shoelace(row.polygon) == pytest.approx(row.area_m2, abs=1e-9)
    dto = section_dto("d", design, section, 0)
    assert dto.areas == rows
    assert dto.curve_radius_m == curve_radius(section)


def test_where_the_second_track_is_missing_its_bed_is_the_other_half_of_the_one_bed():
    design = partial(CZECH, 1, "start", -3.0)
    both, alone = (
        {row.code: row.area_m2 for row in section_areas(design, section_at(design, s))}
        for s in (200.0, 1000.0)
    )
    assert alone["ballast"] == pytest.approx(alone["ballast_2"], abs=1e-9)
    assert alone["ballast"] < both["ballast"] < 2.0 * alone["ballast"]


def test_the_radius_is_that_of_the_tighter_side_and_zero_on_a_straight():
    section = section_at(laid(CZECH, *tracks(1, 4.0, 0.0, 1), -3.0), 800.0)
    assert curve_radius(replace(section, bends=(0.0, 0.0))) == 0.0
    assert curve_radius(replace(section, bends=(0.0, -1.0 / 350.0))) == pytest.approx(350.0, abs=1e-9)
    assert curve_radius(replace(section, bends=(1.0 / 500.0, 1.0 / 350.0))) == pytest.approx(350.0, abs=1e-9)
