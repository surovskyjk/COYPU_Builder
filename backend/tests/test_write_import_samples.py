"""The synthetic context samples of tools/write_import_samples.py (T-155 Part C).

The samples are seeded, counted, kept clear of the track, and refused inside the repository. The generator
writes into pytest's temporary folder, outside the repository, as the capture does.
"""

from __future__ import annotations

import importlib.util
import json
import xml.etree.ElementTree as ET
from pathlib import Path
from types import ModuleType
from typing import Any

import numpy as np
import pytest
import shapely

from coypu_model.water import DEFAULT_WIDTHS_M, MITRE_LIMIT

REPO_ROOT = Path(__file__).resolve().parents[2]
CONTEXT_FILES = (
    "context_buildings.geojson",
    "context_woods.geojson",
    "context_water.osm",
    "context_tree_rows.osm",
)
# The woods are at least WOOD_COVER of the corridor buffer (the spec's 30 %), and about 50 % as generated
# (one batch of 20 rings). This upper bound, 70 %, keeps the synthetic woods from becoming a dense mat.
WOOD_COVER_MAX = 0.70


@pytest.fixture(scope="module")
def generator() -> ModuleType:
    pytest.importorskip("rasterio")
    spec = importlib.util.spec_from_file_location(
        "write_import_samples", REPO_ROOT / "tools" / "write_import_samples.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def written(generator: ModuleType, tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, dict[str, int]]:
    out = tmp_path_factory.mktemp("context_samples")
    return out, generator.write_context(out)


def _layout(generator: ModuleType) -> tuple[Any, Any, list[Any], list[Any]]:
    """The centreline, corridor, footprints and wood rings, as `context_layout` draws them."""
    centre, corridor, _ = generator.context_geometry()
    footprints, rings, _, _ = generator.context_layout()
    return centre, corridor, footprints, rings


def test_the_generator_refuses_a_folder_inside_the_repository(generator: ModuleType) -> None:
    inside = REPO_ROOT / "tools" / "samples_that_must_not_be_written"
    assert generator.main([str(inside)]) == 2
    assert not inside.exists()


def test_a_rerun_writes_the_same_bytes(generator: ModuleType, tmp_path: Path) -> None:
    first = tmp_path / "first"
    second = tmp_path / "second"
    first.mkdir()
    second.mkdir()
    generator.write_context(first)
    generator.write_context(second)
    for name in CONTEXT_FILES:
        assert (first / name).read_bytes() == (second / name).read_bytes(), name


def test_the_counts_are_the_documented_ones(
    written: tuple[Path, dict[str, int]], generator: ModuleType
) -> None:
    _, counts = written
    assert counts["buildings"] == generator.BUILDING_COUNT == 3000
    assert counts["woods"] == 20
    assert counts["water"] == generator.LAKE_COUNT + generator.WATERCOURSE_COUNT == 40
    assert counts["tree rows"] == generator.TREE_ROW_COUNT == 6


def _drawn_water_oracle(items: list[dict[str, Any]]) -> Any:
    """The water the backend draws, built here from the written items and the backend's width table alone.

    It does not use the generator's water function, so a generator mutant cannot change the expected result.
    Each watercourse is its line buffered by half its drawn width plus 1 m, mitred at the joins.
    """
    shapes = []
    for item in items:
        if item["tags"].get("natural") == "water":
            shapes.append(shapely.Polygon(item["nodes"]))
        else:
            width = DEFAULT_WIDTHS_M[item["tags"]["waterway"]]
            line = shapely.LineString(item["nodes"])
            shapes.append(line.buffer(width / 2.0 + 1.0, join_style="mitre", mitre_limit=MITRE_LIMIT))
    return shapely.union_all(shapes)


def test_no_building_meets_the_water_the_backend_draws(generator: ModuleType) -> None:
    footprints, _, items, _ = generator.context_layout()
    assert len(footprints) == generator.BUILDING_COUNT
    assert sum(item["tags"].get("natural") == "water" for item in items) == generator.LAKE_COUNT
    assert sum("waterway" in item["tags"] for item in items) == generator.WATERCOURSE_COUNT
    water = _drawn_water_oracle(items)
    for ring, _ in footprints:
        assert not shapely.Polygon(ring).intersects(water)


def test_the_building_footprints_are_pairwise_distinct(generator: ModuleType) -> None:
    footprints, _, _, _ = generator.context_layout()
    distinct = {tuple(map(tuple, ring)) for ring, _ in footprints}
    assert len(distinct) == len(footprints) == generator.BUILDING_COUNT


def test_the_woods_cover_the_share_of_the_corridor_and_some_reach_the_track_band(
    generator: ModuleType,
) -> None:
    centre, corridor, _, rings = _layout(generator)
    union = shapely.union_all([shapely.Polygon(ring).intersection(corridor) for ring in rings])
    share = float(union.area) / float(corridor.area)
    assert generator.WOOD_COVER <= share <= WOOD_COVER_MAX
    line = shapely.LineString(centre)
    assert any(shapely.Polygon(ring).distance(line) < 150.0 for ring in rings)


def test_the_buildings_keep_the_track_clearance_and_about_the_share_carry_a_height(
    generator: ModuleType,
) -> None:
    centre, _, footprints, _ = _layout(generator)
    line = shapely.LineString(centre)
    assert all(shapely.Polygon(ring).distance(line) >= generator.TRACK_CLEARANCE_M for ring, _ in footprints)
    with_height = sum(1 for _, height in footprints if height is not None)
    assert abs(with_height / len(footprints) - generator.BUILDING_HEIGHT_SHARE) < 0.05


def test_the_water_file_holds_the_lakes_and_the_watercourses_as_osm_ways(
    written: tuple[Path, dict[str, int]],
) -> None:
    out, _ = written
    ways = ET.parse(out / "context_water.osm").getroot().findall("way")
    tags = [{tag.get("k"): tag.get("v") for tag in way.findall("tag")} for way in ways]
    assert sum(1 for way in tags if way.get("water") == "lake") == 25
    assert sum(1 for way in tags if way.get("waterway") in {"river", "stream"}) == 15


def test_the_tree_rows_are_open_lines_tagged_as_tree_rows(written: tuple[Path, dict[str, int]]) -> None:
    out, _ = written
    ways = ET.parse(out / "context_tree_rows.osm").getroot().findall("way")
    assert len(ways) == 6
    for way in ways:
        assert way.find("tag[@k='natural']").get("v") == "tree_row"  # type: ignore[union-attr]
        refs = [nd.get("ref") for nd in way.findall("nd")]
        assert len(refs) == 13
        assert refs[0] != refs[-1]


def test_every_building_and_wood_stands_on_the_cutting(generator: ModuleType) -> None:
    _, _, footprints, rings = _layout(generator)
    footprint = shapely.MultiPoint(generator.cutting()[0]).convex_hull
    assert all(footprint.contains(shapely.Polygon(ring).centroid) for ring, _ in footprints)
    assert all(footprint.contains(shapely.Polygon(ring).centroid) for ring in rings)


def test_the_lakes_stand_flat_on_the_cutting_with_their_interior_at_or_below_the_shore(
    generator: ModuleType,
) -> None:
    rng = np.random.default_rng(generator.SAMPLE_SEED)
    centre, corridor, ground = generator.context_geometry()
    lakes = generator._lakes(centre, corridor, rng, ground)
    assert len(lakes) == generator.LAKE_COUNT
    for lake in lakes:
        shore = np.asarray(ground(np.asarray(lake["nodes"][:-1], dtype=float)), dtype=float)
        sampled = generator._uniform_in(shapely.Polygon(lake["nodes"]), rng, 60)
        inner = np.asarray(ground(sampled), dtype=float)
        assert np.all(np.isfinite(shore)) and np.all(np.isfinite(inner))
        # Twice the grid's tolerance: the random points are not the grid the lake was accepted on.
        assert float(inner.max()) <= float(shore.min()) + 2.0 * generator.LAKE_FLATNESS_M


def test_the_buildings_are_wgs84_features_near_the_kralupy_alignment(
    written: tuple[Path, dict[str, int]],
) -> None:
    out, _ = written
    collection = json.loads((out / "context_buildings.geojson").read_text(encoding="utf-8"))
    assert collection["type"] == "FeatureCollection"
    lon, lat = collection["features"][0]["geometry"]["coordinates"][0][0]
    assert 14.0 < lon < 14.8
    assert 49.9 < lat < 50.6


def test_the_attached_drawing_is_a_site_plan_with_a_siding(generator: ModuleType, tmp_path: Path) -> None:
    ezdxf = pytest.importorskip("ezdxf")
    path = tmp_path / "attached.dxf"
    count = generator.write_attached_drawing(path)
    drawing = ezdxf.readfile(path).modelspace()
    assert len(drawing) == count
    layers = {entity.dxf.layer for entity in drawing}
    assert layers == {"KERB", "FENCE", "PLOT", "HOUSE", "NUMBER", "SIDING"}
    (siding,) = drawing.query('LWPOLYLINE[layer=="SIDING"]')
    vertices = np.array(siding.get_points("xyb"), dtype=np.float64)
    chord = float(np.hypot(*(vertices[2, :2] - vertices[1, :2])))
    bulge = abs(float(vertices[1, 2]))
    assert chord * (1 + bulge * bulge) / (4 * bulge) == pytest.approx(300.0, abs=1e-6)
