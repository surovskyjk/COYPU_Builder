# T-150 — Vector import core: context features from files, draped on the terrain

**Milestone:** P1.M5 (context models) · **Depends on:** T-130, T-131, T-132, T-145 · **Parts:** A (backend
core, GeoJSON and GeoPackage), B (Shapefile and OSM XML), C (the import dialog and the Layers panel)

## Context

M5 places the corridor among its surroundings: buildings, vegetation and water bodies (ADR 0009). Every M5
class starts as vector data, made of points, lines and polygons with attributes. It arrives:
- from a file the user supplies, such as a GeoPackage, GeoJSON, Shapefile or OpenStreetMap XML extract;
- later from an open-data provider (T-154: ČÚZK ZABAGED / RÚIAN and OpenStreetMap together, the user's
  decision of 2026-12-04).

T-150 is the shared core:
- the feature model;
- the readers;
- the classification of a feature into a kind;
- the draping on the terrain;
- the protocol that serves features to the client.

T-151 (buildings) runs next, by the user's order of 2026-12-04. It builds LOD1 blocks from these features,
with the height fallback chain.

## Preconditions

- **The M3 import framework** (`io/sources/registry.py`, `io/sources/runner.py`) is in place:
  - `SourceReader` and `SourceProvider`;
  - `run_import` with `kind` and `reimport_of`;
  - the `CrsTransform`, which applies the coordinate-token rule of `io/landxml/dialects.py`;
  - `clip_polygon`, for the corridor or a bbox;
  - `SourceDataset` with an `ObjectRecord` per object, and `reconcile`, which keeps GUIDs on re-import.
- **`SourceKind`** already has `BUILDINGS`, `VEGETATION` and `WATER`.
- **The `.coypub` file** embeds each source's files (`source_file`), and re-reads them through the reader on
  open (T-145).
- **The terrain stack** answers bare-ground heights: `TerrainStack.heights_and_source(e, n,
  bare_ground=True)`, which skips the surface models (F57).
- **The `gis` extra** already has shapely, pyshp and defusedxml. The readers need no new dependency:
  - GeoPackage is SQLite (stdlib) plus WKB (`shapely.from_wkb`);
  - GeoJSON is `json`;
  - Shapefile is pyshp;
  - OSM XML is defusedxml.

## Deliverables

| Path | Part | Action |
|---|---|---|
| `backend/src/coypu_builder/domain/context.py` | A | new: the feature model, classification, limits, the feature hash |
| `backend/src/coypu_builder/io/vector/__init__.py` | A | new: registers the vector readers |
| `backend/src/coypu_builder/io/vector/geojson.py` | A | new |
| `backend/src/coypu_builder/io/vector/geopackage.py` | A | new |
| `backend/src/coypu_builder/io/vector/shapefile.py` | B | new |
| `backend/src/coypu_builder/io/vector/osm_xml.py` | B | new |
| `backend/src/coypu_builder/io/sources/runner.py` | A | classification and filtering by kind for vector readers; the `layers` setting |
| `backend/src/coypu_builder/domain/sources.py` | A | `ImportSettings.layers` |
| `backend/src/coypu_builder/protocol/messages.py` | A | `context.tiles`, `context.tile`, the settings DTO's `layers` |
| `backend/src/coypu_builder/server/handlers.py` (or a new `server/context.py`) | A | the two methods, draping, caching |
| `backend/tests/test_context_*.py` | A, B | new; synthetic fixtures built by the tests themselves |
| `tools/gen_protocol_docs.py`, `docs/protocol/ipc.md` | A | regenerated |
| `client/ui/dialogs/import_dialog.gd` | C | the three kinds, and the layer choice |
| `client/ui/layers_panel/layers_panel.gd` | C | lists the context sources (no 3D display yet: T-155) |
| `client/tests/...` | C | dialog and panel tests |

## Contract

### The feature model (`domain/context.py`, pure: numpy only, no shapely and no I/O)

```python
class GeometryType(StrEnum):
    POINT = "point"
    LINE = "line"
    POLYGON = "polygon"


@dataclass(frozen=True)
class ContextFeature:
    key: str                  # the source's own stable key (below)
    geometry: GeometryType
    coords: np.ndarray        # float64 (n, 2): E, N in the project CRS
    parts: np.ndarray         # int32: the start of each part into `coords` (a line's part, or a polygon's ring)
    polygons: np.ndarray      # int32: the start of each polygon into `parts` (empty unless POLYGON)
    attributes: Mapping[str, str | int | float | bool]
    anchor: tuple[float, float]  # E, N of the point that places the feature in one tile (below)
    subclass: str = ""        # set by `classify`, e.g. "building", "wood", "tree", "river", "lake"
```

- **Polygons.**
  - Each polygon's first ring is its exterior, and the rings after it are holes.
  - Rings are stored open, without the repeated closing vertex.
  - A multi-polygon is one feature with several polygons; a multi-line is one feature with several parts.
- **Attributes:**
  - at most `MAX_ATTRIBUTES = 32`;
  - names of at most 64 characters;
  - text values cut to `MAX_ATTRIBUTE_TEXT = 256` characters;
  - nested values dropped, with a warning count.
- **Limits per source,** each refused with a plain `ValueError` that names the limit:
  - `MAX_FEATURES = 250_000`, counted after classification;
  - `MAX_VERTICES = 5_000_000`;
  - `MAX_FEATURE_VERTICES = 100_000`.
- **`feature_hash(feature) -> str`:** SHA-256 over the geometry type, the coordinates rounded to 1 mm, the
  part and polygon offsets, the subclass, and the attributes in sorted order. It is the `content_hash` that
  T-156 uses to tell changed features from unchanged ones.

### Classification (`domain/context.py`)

```python
def classify(kind: SourceKind, feature: ContextFeature, scheme: str) -> str | None:
    """The feature's subclass when it belongs to `kind` under `scheme`, else None (the feature is skipped)."""
```

**Scheme `"none"`.** Used for GeoJSON, GeoPackage and Shapefile. Every feature belongs to the kind the user
chose, and its subclass is `""`. The user picks the right file or layer.

**Scheme `"osm"`.** Used for OSM XML, and later for T-154's OSM provider. It works on the feature's tags. A
`building` tag gives a building only when its value is not `no`.

| Kind | Rule | Subclass |
|---|---|---|
| buildings | `building` present, not `no` | `building`, or the tag's value when it is not `yes` |
| vegetation | `landuse=forest` or `natural=wood` | `wood` |
| vegetation | `natural=scrub` | `scrub` |
| vegetation | `natural=tree` (point) | `tree` |
| vegetation | `natural=tree_row` (line) | `tree_row` |
| water | `natural=water` | the `water` tag's value, else `water` |
| water | `waterway` in `river`, `stream`, `canal`, `ditch` or `drain` (line) | the value |
| water | `landuse` in `reservoir` or `basin` | `reservoir` |

The table is data in the module, so T-152 and T-153 can extend it in one place.

### Readers (`io/vector/`)

- **Each reader:**
  - implements `SourceReader`;
  - has `kinds = {BUILDINGS, VEGETATION, WATER}`;
  - has a class attribute `attribute_scheme: str`;
  - passes every raw coordinate through the `CrsTransform` it is given, never through its own
    reprojection. The coordinate-token rule then holds for every format.
- **`read`** yields one `ImportedObject(key, content_hash, payload=ContextFeature)` per feature that
  intersects the clip polygon. Features are kept whole, not cut at the clip.
- **The runner** applies `classify` with the import's `kind` and the reader's scheme, drops the features that
  return None, and sets `subclass` on the rest. The `SourceReader` protocol is unchanged, so plugin readers
  keep working.

| Format | `format_id` | Suffixes | Declared CRS | Native order | Key |
|---|---|---|---|---|---|
| GeoJSON (RFC 7946) | `geojson` | `.geojson`, `.json` (sniffed: a `FeatureCollection` or `Feature`) | EPSG:4326, or a legacy `crs` member naming an EPSG code | EN | the feature's `id` when every feature has a unique one, else `feature:<index>` |
| GeoPackage | `gpkg` | `.gpkg` | `gpkg_spatial_ref_sys`: `organization:organization_coordsys_id`, else its WKT | EN | `<table>:<fid>` |
| Shapefile | `shapefile` | `.shp`, with `.dbf`, `.shx`, `.prj`, `.cpg` as companions | the `.prj` WKT, else none | EN | `record:<index>` |
| OSM XML | `osm-xml` | `.osm` | EPSG:4326 | EN | `node/<id>`, `way/<id>`, `relation/<id>` |

- **`inspect`** reports:
  - `counts`: features per geometry type, and per layer for GeoPackage, as `"layer:<name>"`;
  - the extent;
  - the declared CRS;
  - warnings such as skipped geometry types, empty geometries, or an unclosed ring.
- **GeoPackage layers.** `ImportSettings.layers: tuple[str, ...] | None = None` names the tables to read;
  None reads every feature table. The settings DTO and `import.inspect`'s suggested settings carry it.
- **Untrusted input:**
  - **GeoPackage** is opened read-only and immutable, through `Path.as_uri()` with `mode=ro&immutable=1`.
    It never loads extensions, and only the GeoPackage tables it needs are read. A geometry blob's GP
    header is checked, then stripped before `shapely.from_wkb`.
  - **GeoJSON** is refused above 512 MiB, and refused when nested deeper than 64 levels.
  - **OSM XML** is read with `defusedxml`'s iterparse, streaming, with DTDs and entities forbidden. It is
    refused above 1 GiB.
  - **Shapefile** records are counted against `MAX_FEATURES` before their geometry is read.
- **OSM relations (Part B).**
  - A `type=multipolygon` relation becomes one polygon feature: its `outer` ways joined into rings, with its
    `inner` ways as holes.
  - A ring that cannot be closed skips the relation, with a warning count.
  - Ways that are members of such a relation are not repeated as features of their own.

### Draping and the protocol (`context.tiles`, `context.tile`; experimental, `mutates: false`, no effects)

- **Tiles.** Features are served by the terrain's level-0 tile grid, 512 m tiles, reusing the grid code of
  `terrain.tiles`. Each feature belongs to the one tile that holds its `anchor`. The reader computes the
  anchor in `io/`, where shapely is allowed:
  - a point: itself;
  - a line: its point at half its length;
  - a polygon: shapely's `representative_point`.

  A feature is never split between tiles.
- **`context.tiles {kind: str | None}`** answers `{tiles: [{tx, ty, kind, features, vertices}]}`. It covers
  every context source of the project, or only those of `kind`.
- **`context.tile {tx, ty, kind}`** answers the features of that tile and kind:
  - The result:
    - `origin`: the tile's origin, in local Godot axes;
    - `features`: one `{id, source_id, subclass, geometry, parts, polygons, draped}` per feature, where
      `parts` and `polygons` are counts.
  - The blobs:
    - `xyz`: float32 (n, 3), tile-local, in Godot axes (`x = E − E0`, `y = H − H0`, `z = −(N − N0)`, minus the
      tile origin);
    - `part_offsets`: int32;
    - `polygon_offsets`: int32;
    - `feature_offsets`: int32 into `part_offsets`.
- **Heights.** Each vertex's height is the bare-ground terrain height at that point, sampled from the
  current terrain stack with `bare_ground=True`. Where no terrain covers a vertex:
  - its height is the base point's (local `y = 0`);
  - the feature's `draped` is false.

  T-151 to T-153 raise or lower objects from this draped footprint.
- **Caching.** Draped tiles are cached per tile and kind. The cache is dropped when the project's terrain
  sources or context sources change.
- **Size.** A tile whose blobs would exceed 16 MiB is refused with the error code `terrain.tile` uses for its
  own size limit. The message names the tile and the limit. The 512 m tile and the per-source limits keep
  real data far below it.

### Persistence

No new table. A context source is a `SourceDataset` with its files embedded, as terrain is.
- **On open,** its files are read again through the same reader and the same settings.
- **GUIDs** come back from the dataset's `ObjectRecord`s, matched by key.
- **Classification** runs again with the recorded kind.

### The client (Part C)

- **The import dialog:**
  - `KIND_CHOICES` and `IMPORT_AS_CHOICES` gain `buildings`, `vegetation` and `water`;
  - a GeoPackage with more than one feature table shows a layer checklist, filled from the inspect report's
    `"layer:<name>"` counts and sent as `settings.layers`.
- **The Layers panel** lists context sources under their kind, with their feature count. It has no 3D layer
  yet, and its show toggle is disabled with the tooltip "Shown in the 3D view from T-155".

## Invariants

- **Domain purity.** `domain/context.py` uses numpy only: no shapely, no file access, no protocol types
  (CLAUDE.md allows numpy, scipy, pyproj and networkx in `domain/`). Geometry work that needs shapely is
  done in `io/vector/`:
  - WKB parsing;
  - the clip test;
  - the anchor point;
  - ring repair checks.
- **float64 domain, float32 wire,** tile-local, in Godot axes (CLAUDE.md).
- **The coordinate-token rule** holds for every reader: tokens go through `CrsTransform` and
  `resolve_coordinates`.
- **Never special-case a fixture.**
- **Stations stay absolute metres.** No change to the LRS (`domain/lrs.py`), and no rail-only assumption in
  `domain/context.py`.
- **Privacy:**
  - fixtures are synthetic and built by the tests;
  - no real building, OSM or ZABAGED extract is committed;
  - no file is read from `${COYPU_DATA}`, except by tests that skip when it is unset.
- **Golden files** change only through `tools/make_golden.py`. An unexpected golden change is a finding.

## Acceptance criteria

**Part A**
1. A synthetic GeoJSON with each of the following imports as `buildings` with the expected counts, keys and
   coordinates in the project CRS:
   - a point, a line and a polygon with a hole;
   - a multi-polygon;
   - one feature with no geometry, skipped with a warning.
2. A synthetic GeoPackage, written by the test with `sqlite3` and the GP header, with two feature tables:
   - `layers` reads one table or both;
   - inspect reports `"layer:<name>"` counts and the CRS from `gpkg_spatial_ref_sys`.
3. **CRS.** A GeoJSON in EPSG:4326 reprojected into a Křovák project lands within 1 cm of pyproj's own
   transform. A GeoPackage in Křovák with positive tokens obeys the sign rule.
4. **Classification.** The `osm` scheme table gives the subclasses above, tested on tag dictionaries. A
   feature outside the kind is dropped.
5. **Limits.** Each of `MAX_FEATURES`, `MAX_VERTICES` and `MAX_FEATURE_VERTICES` is refused with a message
   that names it, tested with patched-down limits.
6. **Clip.** A corridor clip keeps the features that intersect it, whole, and drops the rest.
7. **Draping.** Over a synthetic terrain grid:
   - `context.tile` returns heights equal to the bare-ground surface at each vertex;
   - a surface-model source is ignored for draping;
   - a feature outside the terrain has `draped: false` and `y = 0`.
8. **Tiles.** `context.tiles` counts features and vertices per tile. A feature on a tile border appears in
   exactly one tile, the one holding its anchor point.
9. **Persistence.** Import, save, open: the same feature keys, GUIDs and `context.tile` blobs, bit for bit.
   A re-import (`reimport_of`) of an unchanged file keeps every GUID.
10. **Untrusted input.** All of these are refused cleanly, with no traceback and no file left behind:
    - a GeoPackage whose geometry blob has a bad GP header;
    - a GeoJSON nested 65 levels deep;
    - a GeoJSON over the size cap, through a patched cap.
11. **The protocol.** `gen_protocol_docs --check` passes, and the new methods are `mutates: false` with no
    effects, so a `read`-scope connection may call them.

**Part B**
1. A synthetic Shapefile written with pyshp loads, `.prj` included, and keys are `record:<index>`.
2. A synthetic OSM XML with the following imports per kind with the subclasses of the table, and no way is
   counted twice:
   - nodes, ways, and a multipolygon relation with an inner ring;
   - a building, a wood, a tree, a river and a lake.
3. An OSM XML with a DTD or an entity is refused.

**Part C**
1. The import dialog offers the three kinds. For a two-table GeoPackage it shows the layer checklist and sends
   `settings.layers`. Test it with real input: click, check, import.
2. The Layers panel lists an imported buildings source with its feature count, and its show toggle is
   disabled with the tooltip.
3. The client suite runs with executed equal to declared and 0 orphans.

## Out of scope

- 3D objects, meaning building blocks, trees and water surfaces, and the client's context scene: T-151 to
  T-153 and T-155.
- Online providers: T-154.
- The re-import report UI: T-156. T-150 only keeps the keys and hashes stable.
- OSM PBF: it needs a new dependency, so it waits for a real need.
- CityGML and CityJSON: T-151.
- Editing features.

## Verification

From `backend/`:
- `uv sync --extra gis --extra mcp`, then `uv run pytest -q -p no:cacheprovider`;
- `uv sync --extra gis`, then the same suite;
- re-sync with both extras;
- `uv run ruff check . ../tools`, `uv run ruff format --check . ../tools`;
- `uv run python ../tools/gen_protocol_docs.py --check`.

From the repo root (Part C):
`tools\godot\Godot_v4.7.2-stable_win64_console.exe --headless --path client -s addons/gdUnit4/bin/GdUnitCmdTool.gd -a tests --ignoreHeadlessMode`

## Report back

- Deviations first, each with its reason.
- The files changed.
- Each acceptance criterion with its test name.
- The test counts, with and without the `mcp` extra, and the client's counts for Part C.
- A mutation list, each restored with a matching SHA-256 and with the test that fails:
  - the classification table;
  - the clip;
  - the bare-ground flag in draping;
  - the anchor-point rule;
  - each limit;
  - the GP-header check;
  - the depth cap.
- The largest synthetic tile's blob size, and the time to drape and serve it.
