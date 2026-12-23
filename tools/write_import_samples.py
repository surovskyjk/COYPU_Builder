"""Writes small synthetic data samples for the import dialog and the context capture.

The dialog's live test and its capture import them (T-136 Part C2). The surface is an analytic formula, so
nothing here is copied from real data. The grid is 64 x 64 cells of 2 m at S-JTSK-like coordinates, with
a no-data corner:

- sample_terrain_nocrs.tif: float32 heights with no coordinate system, so the inspection shows the no-CRS
  notice;
- sample_terrain_5514.tif: the same heights, declared as EPSG:5514;
- sample_ortho_5514.tif: three-band uint8 imagery over the same extent, declared as EPSG:5514.

The context samples (`context_kralupy`, T-155 Part C) are seeded, so a rerun writes the same bytes. They lie
on the synthetic cutting (`client/tests/fixtures/terrain/synthetic_tin.xml`, the terrain the capture imports)
where it covers the public Kralupy alignment (`backend/tests/fixtures/kralupy/kralupy_neratovice_092.xml`), so
every object stands on the ground, and they are synthetic:

- context_buildings.geojson: about 3 000 building footprints, WGS 84, as GeoJSON; 80 % carry a `height`;
- context_woods.geojson: woods covering at least 30 % of the corridor buffer, about 50 % as generated
  (one batch of 20 woods), as GeoJSON; most reach into the 150 m band;
- context_water.osm: 25 lakes and 15 watercourses, as OpenStreetMap XML (WGS 84), so the capture shows the
  OSM link; each lake is an ellipse whose ground is at or below the lowest ground of its shore
  (`_flat_water`), so its interior shows as water and not as rings;
- context_tree_rows.osm: 6 rows of trees (`natural=tree_row` lines) beside the track, as OpenStreetMap XML,
  for the selection check.
- context_base_map.dxf: a grid of ROADS lines with a NAMES label in each cell (T-183), as DXF in the
  project CRS, for the base-map capture;
- attached_drawing.dxf: a site plan beside the track on the cutting (T-283): kerbs, a fence, plots, houses
  with their numbers, and a siding drawn as line, arc and line, for the capture of an attached drawing.

The counts of the last run are 3 000 buildings, 20 woods (49 % of the corridor, 18 of them reaching the 150 m
band), 40 water items (25 lakes) and 6 tree rows. Seed 155.

The corridor buffer is the union of the centreline's chords, each buffered on its own (the same way as the
vegetation band), clipped to the cutting's footprint. Run through the backend's environment (rasterio and
shapely come with the `gis` extra; numpy, scipy and pyproj are base dependencies):

    uv run --directory backend python -X utf8 ../tools/write_import_samples.py <out_dir>

The output folder must lie outside the repository; the script refuses one inside it.
"""

from __future__ import annotations

import argparse
import functools
import json
import math
import re
import sys
from pathlib import Path
from typing import Any

import numpy as np
import rasterio
from rasterio.crs import CRS
from rasterio.transform import Affine, from_origin

REPOSITORY = Path(__file__).resolve().parents[1]
CELLS = 64
CELL_M = 2.0
WEST_E = -742000.0
SOUTH_N = -1040000.0
# The float32 minimum, the sample files' no-data value. It is exactly representable in float32.
NODATA = -3.4028234663852886e38
NODATA_CORNER_CELLS = 8
EPSG_S_JTSK = 5514

NOCRS_NAME = "sample_terrain_nocrs.tif"
TERRAIN_NAME = "sample_terrain_5514.tif"
ORTHO_NAME = "sample_ortho_5514.tif"


def surface() -> np.ndarray:
    """The analytic heights in metres, row 0 on the north edge, as float32."""
    cols = np.arange(CELLS, dtype=np.float64)
    rows = np.arange(CELLS, dtype=np.float64)
    east = WEST_E + (cols[np.newaxis, :] + 0.5) * CELL_M
    north = SOUTH_N + (CELLS - rows[:, np.newaxis] - 0.5) * CELL_M
    height = 210.0 + 6.0 * np.sin(2.0 * np.pi * east / 90.0) + 4.0 * np.cos(2.0 * np.pi * north / 70.0)
    return height.astype(np.float32)


def orthophoto_bands(heights: np.ndarray) -> np.ndarray:
    """Three uint8 bands, a colour ramp over the heights."""
    scaled = (heights - heights.min()) / (heights.max() - heights.min())
    red = 90.0 + 120.0 * scaled
    green = 150.0 - 60.0 * scaled
    blue = 80.0 + 40.0 * (1.0 - scaled)
    return np.clip(np.stack([red, green, blue]), 0.0, 255.0).astype(np.uint8)


def _transform() -> Affine:
    return from_origin(WEST_E, SOUTH_N + CELLS * CELL_M, CELL_M, CELL_M)


def write_terrain(path: Path, heights: np.ndarray, crs: CRS | None) -> None:
    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        width=CELLS,
        height=CELLS,
        count=1,
        dtype="float32",
        transform=_transform(),
        crs=crs,
        nodata=NODATA,
    ) as dst:
        dst.write(heights, 1)


def write_orthophoto(path: Path, bands: np.ndarray, crs: CRS) -> None:
    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        width=CELLS,
        height=CELLS,
        count=3,
        dtype="uint8",
        transform=_transform(),
        crs=crs,
    ) as dst:
        dst.write(bands)


SAMPLE_SEED = 155
CORRIDOR_BUFFER_M = 400.0
BUILDING_COUNT = 3000
BUILDING_HEIGHT_SHARE = 0.8
# The least share of the corridor buffer the woods cover (the spec's 30 %). The woods come in
# batches of 20 rings, and the first batch covers about 50 %, which is the share generated.
WOOD_COVER = 0.30
LAKE_COUNT = 25
WATERCOURSE_COUNT = 15
TRACK_CLEARANCE_M = 15.0
# A building keeps this far from the drawn water, beyond the water's half width (T-155 C fix 6).
WATER_MARGIN_M = 1.0
WATERCOURSE_HALF_LENGTH_M = 380.0
TREE_ROW_COUNT = 6
TREE_ROW_LENGTH_M = 240.0
TREE_ROW_OFFSET_M = 9.0
LANDXML_FIXTURE = REPOSITORY / "backend" / "tests" / "fixtures" / "kralupy" / "kralupy_neratovice_092.xml"
# The synthetic cutting the context capture imports as terrain (the same files as the terrain scenarios).
# Every context sample lies on it, so the ground under each object is the terrain's and no object
# hangs over nothing.
CUTTING_FIXTURE = REPOSITORY / "client" / "tests" / "fixtures" / "terrain" / "synthetic_tin.xml"
# A lake's ring and interior must stand on the cutting at or below the lowest ground of its shore, so the
# flat water covers all of it (the level rule of T-153 takes a low percentile of the shore, so a lake whose
# interior rises above its shore shows rings).
LAKE_SEMI_AXES_M = (5.0, 12.0)
LAKE_OFFSET_M = (20.0, 80.0)
LAKE_RING_VERTICES = 32
LAKE_INTERIOR_GRID = 9
LAKE_FLATNESS_M = 0.01
LAKE_ATTEMPTS = 20000
CONTEXT_BUILDINGS_NAME = "context_buildings.geojson"
CONTEXT_WOODS_NAME = "context_woods.geojson"
CONTEXT_WATER_NAME = "context_water.osm"
CONTEXT_TREE_ROWS_NAME = "context_tree_rows.osm"
CONTEXT_BASE_MAP_NAME = "context_base_map.dxf"
ATTACHED_DRAWING_NAME = "attached_drawing.dxf"
BASE_MAP_MARGIN_M = 250.0
BASE_MAP_CELL_M = 80.0
DRAWING_LENGTH_M = 600.0
EPSG_WGS84 = 4326


def centreline() -> np.ndarray:
    """The Kralupy alignment's centreline, (E, N) in the project CRS, from the public LandXML fixture."""
    from coypu_design.corridor import plan_centreline
    from coypu_io_landxml.reader import read_landxml, to_alignment
    from coypu_kernel.crs import ProjectCRS

    raw = read_landxml(LANDXML_FIXTURE)[0]
    alignment = to_alignment(raw, ProjectCRS(f"EPSG:{EPSG_S_JTSK}")).alignment
    return np.asarray(plan_centreline(alignment), dtype=np.float64)


def corridor_of(centre: np.ndarray) -> Any:
    """The corridor buffer: each chord of the centreline buffered on its own, then unioned."""
    import shapely

    chords = shapely.linestrings(np.stack([centre[:-1], centre[1:]], axis=1))
    return shapely.union_all(shapely.buffer(chords, CORRIDOR_BUFFER_M, quad_segs=8))


def cutting() -> tuple[np.ndarray, np.ndarray]:
    """The cutting's points, (E, N) in the project CRS, and their heights, from the synthetic terrain fixture.

    The LandXML order is N, E with the Křovák sign (positive values are Y west and X south), so
    E = -(second token) and N = -(first token), as the backend reads it.
    """
    text = CUTTING_FIXTURE.read_text(encoding="utf-8")
    triples = re.findall(r'<P id="\d+">\s*([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s*</P>', text)
    values = np.array([[float(first), float(second), float(height)] for first, second, height in triples])
    points = np.column_stack([-values[:, 1], -values[:, 0]])
    return points, values[:, 2]


def context_geometry() -> tuple[np.ndarray, Any, Any]:
    """The samples' centreline, corridor and the cutting's ground.

    The centreline is the part of the Kralupy alignment the cutting covers; the corridor is clipped to the
    cutting's footprint (the convex hull of its points); the ground is an interpolator of its heights.
    """
    import shapely
    from scipy.interpolate import LinearNDInterpolator

    points, heights = cutting()
    footprint = shapely.MultiPoint(points).convex_hull
    whole = centreline()
    centre = whole[shapely.contains_xy(footprint, whole[:, 0], whole[:, 1])]
    if len(centre) < 2:
        raise ValueError("the cutting covers no part of the alignment")
    corridor = shapely.intersection(corridor_of(centre), footprint)
    return centre, corridor, LinearNDInterpolator(points, heights)


def _inside(polygon: Any, points: np.ndarray) -> np.ndarray:
    import shapely

    return shapely.contains_xy(polygon, points[:, 0], points[:, 1])


def _uniform_in(polygon: Any, rng: np.random.Generator, count: int) -> np.ndarray:
    """`count` points uniform in the polygon's bounds and inside the polygon."""
    min_e, min_n, max_e, max_n = polygon.bounds
    found: list[np.ndarray] = []
    total = 0
    while total < count:
        candidates = np.column_stack(
            [rng.uniform(min_e, max_e, 4 * count), rng.uniform(min_n, max_n, 4 * count)]
        )
        kept = candidates[_inside(polygon, candidates)]
        found.append(kept)
        total += len(kept)
    return np.concatenate(found)[:count]


def _along_centre(centre: np.ndarray, rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray]:
    """A random centreline point and the unit normal of its chord (left of the direction of travel)."""
    index = int(rng.integers(0, len(centre) - 1))
    delta = centre[index + 1] - centre[index]
    length = float(np.hypot(delta[0], delta[1])) or 1.0
    return centre[index], np.array([-delta[1], delta[0]]) / length


def buildings(
    centre: np.ndarray, corridor: Any, rng: np.random.Generator
) -> list[tuple[list[list[float]], float | None]]:
    """`BUILDING_COUNT` rectangular footprints in the corridor, each kept clear of the track.

    Each is a (ring, height or None) pair. The water is not known here: see [off_water].
    """
    import shapely

    line = shapely.LineString(centre)
    placed: list[tuple[list[list[float]], float | None]] = []
    while len(placed) < BUILDING_COUNT:
        for centre_point in _uniform_in(corridor, rng, BUILDING_COUNT):
            if len(placed) >= BUILDING_COUNT:
                break
            _place_building(placed, centre_point, line, rng)
    return placed


def _place_building(
    placed: list[tuple[list[list[float]], float | None]],
    centre_point: np.ndarray,
    line: Any,
    rng: np.random.Generator,
) -> None:
    """Appends one footprint at `centre_point` unless it lies within the track clearance."""
    import shapely

    width, depth = rng.uniform(6.0, 18.0, 2)
    angle = float(rng.uniform(0.0, math.pi))
    ax, ay = math.cos(angle), math.sin(angle)
    corners = [
        (-width / 2, -depth / 2),
        (width / 2, -depth / 2),
        (width / 2, depth / 2),
        (-width / 2, depth / 2),
    ]
    ring = [
        [float(centre_point[0] + x * ax - y * ay), float(centre_point[1] + x * ay + y * ax)]
        for x, y in corners
    ]
    if shapely.Polygon(ring).distance(line) < TRACK_CLEARANCE_M:
        return
    height = round(float(rng.uniform(6.0, 18.0)), 1) if rng.uniform() < BUILDING_HEIGHT_SHARE else None
    placed.append((ring + [ring[0]], height))


def woods(centre: np.ndarray, corridor: Any, rng: np.random.Generator) -> list[list[list[float]]]:
    """Irregular woods in the corridor, until their union covers at least `WOOD_COVER` of the corridor buffer.

    The rings come in batches of 20, so the share generated is about 50 % (see `WOOD_COVER`).

    The written rings are not clipped to the corridor, so a wood can reach past the buffer. Only the coverage
    share clips them. Each ring is closed.
    """
    import shapely

    rings: list[list[list[float]]] = []
    covered = 0.0
    union: Any = shapely.Polygon()
    while covered < WOOD_COVER:
        for centre_point in _uniform_in(corridor, rng, 20):
            radius = float(rng.uniform(40.0, 150.0))
            sides = 12
            ring: list[list[float]] = []
            for k in range(sides):
                angle = 2.0 * math.pi * k / sides
                reach = radius * (1.0 + 0.2 * float(rng.uniform(-1.0, 1.0)))
                ring.append(
                    [
                        float(centre_point[0] + reach * math.cos(angle)),
                        float(centre_point[1] + reach * math.sin(angle)),
                    ]
                )
            rings.append(ring + [ring[0]])
            union = shapely.union(union, shapely.Polygon(ring).intersection(corridor))
        covered = float(union.area) / float(corridor.area)
    return rings


def _lake_shape(
    centre_point: np.ndarray, semi_a: float, semi_b: float, turn: float
) -> tuple[np.ndarray, np.ndarray]:
    """The ring of an ellipse (LAKE_RING_VERTICES points) and a grid inside it, (E, N), turned by `turn`."""
    angles = np.linspace(0.0, 2.0 * math.pi, LAKE_RING_VERTICES, endpoint=False)
    ring_x, ring_y = semi_a * np.cos(angles), semi_b * np.sin(angles)
    steps = np.linspace(-1.0, 1.0, LAKE_INTERIOR_GRID)
    grid_u, grid_v = np.meshgrid(steps, steps)
    inside = grid_u**2 + grid_v**2 <= 1.0
    inner_x, inner_y = semi_a * grid_u[inside], semi_b * grid_v[inside]
    cos_t, sin_t = math.cos(turn), math.sin(turn)

    def placed(x: np.ndarray, y: np.ndarray) -> np.ndarray:
        return np.column_stack(
            [centre_point[0] + x * cos_t - y * sin_t, centre_point[1] + x * sin_t + y * cos_t]
        )

    return placed(ring_x, ring_y), placed(inner_x, inner_y)


def _flat_water(ground: Any, ring: np.ndarray, interior: np.ndarray) -> bool:
    """True when the cutting stands on the whole lake at or below its shore's lowest ground.

    The tolerance is LAKE_FLATNESS_M.
    """
    shore = np.asarray(ground(ring), dtype=np.float64)
    inner = np.asarray(ground(interior), dtype=np.float64)
    if not (np.all(np.isfinite(shore)) and np.all(np.isfinite(inner))):
        return False
    return float(inner.max()) <= float(shore.min()) + LAKE_FLATNESS_M


def _lakes(centre: np.ndarray, corridor: Any, rng: np.random.Generator, ground: Any) -> list[dict[str, Any]]:
    """`LAKE_COUNT` lakes on the cutting: ellipses `LAKE_OFFSET_M` to the side of the track, on flat ground.

    A lake sits beside the track so the orbit view of the capture holds it. Each candidate must lie in the
    corridor and pass `_flat_water`.
    """
    lakes: list[dict[str, Any]] = []
    for _ in range(LAKE_ATTEMPTS):
        if len(lakes) == LAKE_COUNT:
            break
        origin, normal = _along_centre(centre, rng)
        offset = float(rng.uniform(*LAKE_OFFSET_M)) * float(rng.choice([-1.0, 1.0]))
        centre_point = origin + offset * normal
        if not _inside(corridor, centre_point[np.newaxis, :])[0]:
            continue
        semi_a, semi_b = (float(value) for value in rng.uniform(*LAKE_SEMI_AXES_M, 2))
        turn = float(rng.uniform(0.0, math.pi))
        ring, interior = _lake_shape(centre_point, semi_a, semi_b, turn)
        if not _flat_water(ground, ring, interior):
            continue
        closed = [(float(x), float(y)) for x, y in ring]
        lakes.append({"nodes": closed + [closed[0]], "tags": {"natural": "water", "water": "lake"}})
    if len(lakes) != LAKE_COUNT:
        raise RuntimeError(
            f"only {len(lakes)} of {LAKE_COUNT} flat lakes fit the cutting in {LAKE_ATTEMPTS} attempts"
        )
    return lakes


def water(centre: np.ndarray, corridor: Any, rng: np.random.Generator, ground: Any) -> list[dict[str, Any]]:
    """`LAKE_COUNT` lakes (closed ways) and `WATERCOURSE_COUNT` watercourses (open ways).

    Each item is a dict of `nodes` (E, N) and its OpenStreetMap `tags`. The lakes are those of `_lakes`.
    """
    items: list[dict[str, Any]] = _lakes(centre, corridor, rng, ground)
    for number in range(WATERCOURSE_COUNT):
        origin, normal = _along_centre(centre, rng)
        sides = 6
        nodes: list[tuple[float, float]] = []
        for k in range(sides + 1):
            t = -WATERCOURSE_HALF_LENGTH_M + 2.0 * WATERCOURSE_HALF_LENGTH_M * k / sides
            wobble = float(rng.uniform(-25.0, 25.0)) if 0 < k < sides else 0.0
            nodes.append(
                (
                    float(origin[0] + t * normal[0] + wobble * normal[1]),
                    float(origin[1] + t * normal[1] - wobble * normal[0]),
                )
            )
        waterway = "river" if number % 3 == 0 else "stream"
        items.append({"nodes": nodes, "tags": {"waterway": waterway}})
    return items


def drawn_water(items: list[dict[str, Any]]) -> Any:
    """The water the backend draws, as one shapely geometry.

    A lake is its polygon. A watercourse is its line buffered by half its drawn width plus `WATER_MARGIN_M`,
    mitred at the joins as the backend mitres a ribbon. The widths and the mitre limit are the backend's own
    (`coypu_model.water`), so the buildings keep off the water the viewer sees.
    """
    import shapely

    from coypu_model.water import DEFAULT_WIDTH_M, DEFAULT_WIDTHS_M, MITRE_LIMIT

    shapes = []
    for item in items:
        if item["tags"].get("natural") == "water":
            shapes.append(shapely.Polygon(item["nodes"]))
        else:
            width = DEFAULT_WIDTHS_M.get(item["tags"]["waterway"], DEFAULT_WIDTH_M)
            line = shapely.LineString(item["nodes"])
            shapes.append(
                line.buffer(width / 2.0 + WATER_MARGIN_M, join_style="mitre", mitre_limit=MITRE_LIMIT)
            )
    return shapely.union_all(shapes)


def tree_rows(centre: np.ndarray, rng: np.random.Generator) -> list[dict[str, Any]]:
    """`TREE_ROW_COUNT` open ways tagged `natural=tree_row`, beside the centreline.

    Each is `TREE_ROW_LENGTH_M` long and `TREE_ROW_OFFSET_M` from the centreline.
    """
    items: list[dict[str, Any]] = []
    for _ in range(TREE_ROW_COUNT):
        origin, normal = _along_centre(centre, rng)
        along = np.array([normal[1], -normal[0]])
        sides = 12
        nodes: list[tuple[float, float]] = []
        for k in range(sides + 1):
            t = -TREE_ROW_LENGTH_M / 2 + TREE_ROW_LENGTH_M * k / sides
            nodes.append(
                (
                    float(origin[0] + t * along[0] + TREE_ROW_OFFSET_M * normal[0]),
                    float(origin[1] + t * along[1] + TREE_ROW_OFFSET_M * normal[1]),
                )
            )
        items.append({"nodes": nodes, "tags": {"natural": "tree_row"}})
    return items


@functools.cache
def _transformer() -> Any:
    from pyproj import Transformer

    return Transformer.from_crs(f"EPSG:{EPSG_S_JTSK}", f"EPSG:{EPSG_WGS84}", always_xy=True)


def _wgs84(points: list[list[float]] | list[tuple[float, float]]) -> list[list[float]]:
    """(E, N) in S-JTSK to (lon, lat) in WGS 84, to seven decimals (about a centimetre)."""
    transformer = _transformer()
    array = np.asarray(points, dtype=np.float64)
    lon, lat = transformer.transform(array[:, 0], array[:, 1])
    return [[round(float(x), 7), round(float(y), 7)] for x, y in zip(lon, lat, strict=True)]


def _write_text(path: Path, text: str) -> None:
    """Writes `text` with LF line endings on every platform."""
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def context_layout() -> tuple[
    list[tuple[list[list[float]], float | None]],
    list[list[list[float]]],
    list[dict[str, Any]],
    list[dict[str, Any]],
]:
    """The footprints, wood rings, water items and tree rows, drawn in the order the samples are written.

    The woods, water and rows are drawn as before; [off_water] then keeps the buildings off the water.
    """
    rng = np.random.default_rng(SAMPLE_SEED)
    centre, corridor, ground = context_geometry()
    footprints = buildings(centre, corridor, rng)
    wood_rings = woods(centre, corridor, rng)
    items = water(centre, corridor, rng, ground)
    rows = tree_rows(centre, rng)
    footprints = off_water(centre, corridor, footprints, drawn_water(items))
    return footprints, wood_rings, items, rows


def off_water(
    centre: np.ndarray, corridor: Any, footprints: list[tuple[list[list[float]], float | None]], water: Any
) -> list[tuple[list[list[float]], float | None]]:
    """The footprints that do not meet `water`, topped up to `BUILDING_COUNT` on a second random stream.

    A footprint on the drawn water (`drawn_water`) is dropped and replaced by one drawn from
    `SAMPLE_SEED + 1`, kept clear of the track and of the water the same way.
    """
    import shapely

    line = shapely.LineString(centre)
    kept = [footprint for footprint in footprints if not shapely.Polygon(footprint[0]).intersects(water)]
    rng = np.random.default_rng(SAMPLE_SEED + 1)
    while len(kept) < BUILDING_COUNT:
        for centre_point in _uniform_in(corridor, rng, BUILDING_COUNT):
            if len(kept) >= BUILDING_COUNT:
                break
            before = len(kept)
            _place_building(kept, centre_point, line, rng)
            if len(kept) > before and shapely.Polygon(kept[-1][0]).intersects(water):
                kept.pop()
    return kept


def write_context(out_dir: Path) -> dict[str, int]:
    """Writes the three context samples into `out_dir` and returns their counts."""
    footprints, wood_rings, items, rows = context_layout()

    building_features = []
    for ring, height in footprints:
        properties: dict[str, Any] = {} if height is None else {"height": height}
        building_features.append(
            {
                "type": "Feature",
                "properties": properties,
                "geometry": {"type": "Polygon", "coordinates": [_wgs84(ring)]},
            }
        )
    _write_text(
        out_dir / CONTEXT_BUILDINGS_NAME,
        json.dumps({"type": "FeatureCollection", "features": building_features}),
    )
    wood_features = [
        {"type": "Feature", "properties": {}, "geometry": {"type": "Polygon", "coordinates": [_wgs84(ring)]}}
        for ring in wood_rings
    ]
    _write_text(
        out_dir / CONTEXT_WOODS_NAME, json.dumps({"type": "FeatureCollection", "features": wood_features})
    )
    _write_osm(out_dir / CONTEXT_WATER_NAME, items)
    _write_osm(out_dir / CONTEXT_TREE_ROWS_NAME, rows)
    return {
        "buildings": len(footprints),
        "woods": len(wood_rings),
        "water": len(items),
        "tree rows": len(rows),
    }


def write_base_map(path: Path) -> int:
    """A synthetic DXF base map (T-183 capture): a grid of ROADS lines and a NAMES label in each cell, over
    the centreline's box and a margin. Its coordinates are the project CRS's eastings and northings, which
    the DXF reader takes in native EN order. Returns the number of lines written. The file has LF endings."""
    import ezdxf

    centre = centreline()
    low = centre.min(axis=0) - BASE_MAP_MARGIN_M
    high = centre.max(axis=0) + BASE_MAP_MARGIN_M
    xs = np.arange(low[0], high[0] + 1.0, BASE_MAP_CELL_M)
    ys = np.arange(low[1], high[1] + 1.0, BASE_MAP_CELL_M)
    doc = ezdxf.new("R2013")
    doc.header["$INSUNITS"] = 6
    doc.layers.add("ROADS", color=1)
    doc.layers.add("NAMES", color=5)
    msp = doc.modelspace()
    for x in xs:
        column = [(float(x), float(low[1])), (float(x), float(high[1]))]
        msp.add_lwpolyline(column, dxfattribs={"layer": "ROADS"})
    for y in ys:
        row = [(float(low[0]), float(y)), (float(high[0]), float(y))]
        msp.add_lwpolyline(row, dxfattribs={"layer": "ROADS"})
    for i in range(len(xs) - 1):
        for j in range(len(ys) - 1):
            msp.add_text(
                f"B{i}-{j}",
                dxfattribs={
                    "layer": "NAMES",
                    "height": 4.0,
                    "insert": (float(xs[i]) + 8.0, float(ys[j]) + 8.0),
                },
            )
    _save_dxf(doc, path)
    return len(xs) + len(ys)


def _save_dxf(doc: Any, path: Path) -> None:
    """Saves with fixed header metadata and LF endings."""
    import ezdxf

    previous = ezdxf.options.write_fixed_meta_data_for_testing
    ezdxf.options.write_fixed_meta_data_for_testing = True
    try:
        doc.saveas(path)
    finally:
        ezdxf.options.write_fixed_meta_data_for_testing = previous
    path.write_bytes(path.read_bytes().replace(b"\r\n", b"\n"))


def write_attached_drawing(path: Path) -> int:
    """A synthetic site plan over `DRAWING_LENGTH_M` of the track where the cutting covers it (T-283 capture).
    Returns the number of entities written."""
    import ezdxf
    import shapely

    centre, _corridor, _ground = context_geometry()
    axis = shapely.LineString(centre)
    begin = max(0.0, 0.5 * (axis.length - DRAWING_LENGTH_M))
    stations = np.arange(begin, min(axis.length, begin + DRAWING_LENGTH_M), 10.0)
    points = shapely.get_coordinates(shapely.line_interpolate_point(axis, stations))
    along = np.gradient(points, axis=0)
    along /= np.hypot(along[:, 0], along[:, 1])[:, None]
    left = np.column_stack([-along[:, 1], along[:, 0]])

    doc = ezdxf.new("R2013")
    doc.header["$INSUNITS"] = 6
    for name, colour in (("KERB", 1), ("FENCE", 3), ("PLOT", 8), ("HOUSE", 30), ("NUMBER", 5), ("SIDING", 6)):
        doc.layers.add(name, color=colour)
    msp = doc.modelspace()

    def outline(layer: str, vertices: np.ndarray, close: bool = False) -> None:
        msp.add_lwpolyline([tuple(p) for p in vertices.tolist()], close=close, dxfattribs={"layer": layer})

    for offset in (24.0, 31.0):
        outline("KERB", points + offset * left)
    outline("FENCE", points - 16.0 * left)
    for index in range(0, len(points) - 3, 3):
        at, t, n = points[index], along[index], left[index]
        outline("PLOT", np.array([at + 34.0 * n, at + 74.0 * n]))
        corner = at + 8.0 * t + 42.0 * n
        outline(
            "HOUSE",
            np.array([corner, corner + 12.0 * t, corner + 12.0 * t + 9.0 * n, corner + 9.0 * n]),
            True,
        )
        insert = tuple((corner + 2.0 * t + 12.0 * n).tolist())
        msp.add_text(str(index // 3 + 1), dxfattribs={"layer": "NUMBER", "height": 3.0, "insert": insert})
    # The siding leaves beside the middle of the track: 60 m straight, an arc of 300 m radius, 80 m straight.
    middle = len(points) // 2
    start, t, n = points[middle] - 24.0 * left[middle], along[middle], left[middle]
    turn = math.radians(20.0)
    chord = 2.0 * 300.0 * math.sin(turn / 2.0)
    arc = start + 60.0 * t
    after = arc + chord * (math.cos(turn / 2.0) * t - math.sin(turn / 2.0) * n)
    last = after + 80.0 * (math.cos(turn) * t - math.sin(turn) * n)
    bulge = -math.tan(turn / 4.0)
    vertices = [(*start, 0.0), (*arc, bulge), (*after, 0.0), (*last, 0.0)]
    msp.add_lwpolyline(vertices, format="xyb", dxfattribs={"layer": "SIDING"})
    _save_dxf(doc, path)
    return len(msp)


def _write_osm(path: Path, items: list[dict[str, Any]]) -> None:
    """OpenStreetMap XML: one node per vertex, one way per item, with the item's tags."""
    lines = ['<?xml version="1.0" encoding="UTF-8"?>', '<osm version="0.6" generator="write_import_samples">']
    node_id = 1
    for way_id, item in enumerate(items, start=1):
        refs = []
        for lon, lat in _wgs84(item["nodes"]):
            lines.append(f'  <node id="{node_id}" lat="{lat}" lon="{lon}" version="1"/>')
            refs.append(node_id)
            node_id += 1
        lines.append(f'  <way id="{way_id}" version="1">')
        lines.extend(f'    <nd ref="{ref}"/>' for ref in refs)
        lines.extend(f'    <tag k="{key}" v="{value}"/>' for key, value in item["tags"].items())
        lines.append("  </way>")
    lines.append("</osm>")
    _write_text(path, "\n".join(lines) + "\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Write the synthetic import samples to a folder.")
    parser.add_argument("out_dir", type=Path, help="the folder to write into; created when missing")
    args = parser.parse_args(argv)
    out_dir = args.out_dir.resolve()
    if out_dir.is_relative_to(REPOSITORY):
        print("refused: the sample folder must lie outside the repository", file=sys.stderr)
        return 2
    out_dir.mkdir(parents=True, exist_ok=True)

    clean = surface()
    terrain = clean.copy()
    terrain[:NODATA_CORNER_CELLS, :NODATA_CORNER_CELLS] = NODATA
    crs = CRS.from_epsg(EPSG_S_JTSK)
    write_terrain(out_dir / NOCRS_NAME, terrain, None)
    write_terrain(out_dir / TERRAIN_NAME, terrain, crs)
    write_orthophoto(out_dir / ORTHO_NAME, orthophoto_bands(clean), crs)
    for name in (NOCRS_NAME, TERRAIN_NAME, ORTHO_NAME):
        print(f"wrote {name}")
    counts = write_context(out_dir)
    for name in (CONTEXT_BUILDINGS_NAME, CONTEXT_WOODS_NAME, CONTEXT_WATER_NAME, CONTEXT_TREE_ROWS_NAME):
        print(f"wrote {name}")
    lines = write_base_map(out_dir / CONTEXT_BASE_MAP_NAME)
    print(f"wrote {CONTEXT_BASE_MAP_NAME} ({lines} grid lines)")
    entities = write_attached_drawing(out_dir / ATTACHED_DRAWING_NAME)
    print(f"wrote {ATTACHED_DRAWING_NAME} ({entities} entities)")
    print("context counts: " + ", ".join(f"{kind} {count}" for kind, count in counts.items()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
