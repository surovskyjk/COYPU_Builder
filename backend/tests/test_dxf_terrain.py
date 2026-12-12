"""T-183 Part B: a DXF survey as terrain. The points are POINT entities (and block insertion points), the
breaklines
are 3D polylines densified at 1 m, the surface comes from the TIN builder, and a survey of fewer than 3 points
is
refused.

The surveys are written at test time into the pytest folder, so the repository holds no survey. Each height is
an
analytic plane, so the expected value is the plane's and not the reader's.
"""

from __future__ import annotations

from pathlib import Path

import ezdxf
import numpy as np
import pytest

from coypu_io_gis.sources import registry
from coypu_io_gis.sources.runner import run_import
from coypu_io_gis.vector import register_vector_readers
from coypu_kernel.crs import ProjectCRS
from coypu_kernel.terrain import TerrainPoints
from coypu_kernel.terrain_surface import surface_for_source
from coypu_model.sources import ImportSettings, SourceKind

UTM = "EPSG:32633"
PLANE = (100.0, 0.01, -0.02)  # z = 100 + 0.01 x - 0.02 y


def plane(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    return PLANE[0] + PLANE[1] * x + PLANE[2] * y


@pytest.fixture(autouse=True)
def readers(monkeypatch):
    monkeypatch.setattr(registry, "_READERS", {})
    register_vector_readers()


def write_survey(path: Path, grid: np.ndarray, *, layer: str = "SURVEY", breaklines=()) -> None:
    doc = ezdxf.new("R2013")
    doc.header["$INSUNITS"] = 6
    msp = doc.modelspace()
    for x, y in grid:
        msp.add_point(
            (float(x), float(y), float(plane(np.array(x), np.array(y)))), dxfattribs={"layer": layer}
        )
    for vertices in breaklines:
        msp.add_polyline3d(
            [(float(x), float(y), float(plane(np.array(x), np.array(y)))) for x, y in vertices],
            dxfattribs={"layer": "BREAK"},
        )
    doc.saveas(path)


def terrain_points(outcome) -> np.ndarray:
    """Every point of the survey: each point and each breakline vertex is its own terrain object."""
    clouds = [p.points for p in outcome.payloads.values() if isinstance(p, TerrainPoints)]
    return np.vstack(clouds) if clouds else np.zeros((0, 3))


def survey(path: Path, **settings):
    return run_import(
        path,
        SourceKind.TERRAIN,
        ImportSettings(horizontal_crs=UTM, **settings),
        ProjectCRS(UTM),
        {},
        format_id="dxf",
    )


def grid_points(count_side: int, spacing: float, origin: tuple[float, float]) -> np.ndarray:
    axis = np.arange(count_side) * spacing
    xs, ys = np.meshgrid(axis + origin[0], axis + origin[1])
    return np.column_stack([xs.ravel(), ys.ravel()])


def test_a_ten_thousand_point_plane_is_read_and_the_tin_is_within_5mm(tmp_path):
    grid = grid_points(100, 5.0, (1000.0, 2000.0))
    path = tmp_path / "survey_plane.dxf"
    write_survey(path, grid)
    outcome = survey(path)
    assert len(terrain_points(outcome)) == 10_000
    surface = surface_for_source(list(outcome.payloads.values()))
    rng = np.random.default_rng(183)
    lo, hi = grid[:, 0].min() + 6.0, grid[:, 0].max() - 6.0
    xs = rng.uniform(lo, hi, 500)
    ys = rng.uniform(grid[:, 1].min() + 6.0, grid[:, 1].max() - 6.0, 500)
    heights = surface.heights(xs, ys)
    assert np.all(np.isfinite(heights))
    assert np.max(np.abs(heights - plane(xs, ys))) <= 0.005


def test_a_breakline_adds_its_vertices_and_a_warning_says_it_is_not_a_constraint(tmp_path):
    grid = grid_points(4, 10.0, (1000.0, 2000.0))
    path = tmp_path / "survey_break.dxf"
    write_survey(path, grid, breaklines=[[(1000.0, 2005.0), (1050.0, 2005.0)]])
    outcome = survey(path)
    # The 16 grid points, then the breakline. It is densified at 1 m along its 3D length (50 m across and
    # 0.5 m up, 50.0025 m), so 51 pieces and 52 vertices.
    length = float(np.linalg.norm([50.0, 0.0, 0.5]))
    assert len(terrain_points(outcome)) == 16 + int(np.ceil(length)) + 1
    assert any("not enforced as constraints" in warning for warning in outcome.warnings)


def test_a_survey_with_fewer_than_three_points_is_refused_with_the_count(tmp_path):
    path = tmp_path / "survey_two.dxf"
    write_survey(path, np.array([[1000.0, 2000.0], [1010.0, 2000.0]]))
    with pytest.raises(ValueError, match=r"has 2 point\(s\) inside the import; a survey needs at least 3"):
        survey(path)


def test_the_layers_option_keeps_the_survey_points_of_the_named_layer_only(tmp_path):
    path = tmp_path / "survey_layers.dxf"
    doc = ezdxf.new("R2013")
    doc.header["$INSUNITS"] = 6
    msp = doc.modelspace()
    for i in range(3):
        msp.add_point((1000.0 + i, 2000.0, 100.0), dxfattribs={"layer": "SURVEY"})
        msp.add_point((1100.0 + i, 2000.0, 100.0), dxfattribs={"layer": "OTHER"})
    doc.saveas(path)
    outcome = survey(path, layers=("SURVEY",))
    points = terrain_points(outcome)
    assert len(points) == 3
    assert np.all(points[:, 0] < 1100.0)
