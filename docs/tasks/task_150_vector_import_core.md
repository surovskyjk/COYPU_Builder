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
  yet, and its show toggle is disabled with the tooltip "Not shown in the 3D view yet" (the architect,
  2026-12-06: no task number in the UI).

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

## Part A — review decisions (architect, 2026-12-06)

The review of Part A (Sonnet, 2026-12-06) returned FAIL. It found three blockers and six majors, all
reproduced by probes. The architect's verification had passed both suites (1540 pytest with the `mcp` extra,
1452 without), ruff, the protocol docs and the golden files. Decisions, all for fix round 1:

1. **Nested WKB (blocker).** A GeometryCollection or multi-geometry nested 10 000 deep crashes the backend in
   GEOS with a stack overflow that no `except` catches.
   - An iterative WKB header walker runs before `shapely.from_wkb`.
   - It refuses a depth over `MAX_WKB_DEPTH = 8`, counts that overrun the blob, and a vertex total over
     `MAX_FEATURE_VERTICES`.
   - Rule for every later reader: no recursion on untrusted nesting depth.
2. **The base point (blocker).** The draped-tile cache ignored the Project Base Point, so a tile cached before
   an alignment import set the base point kept a wrong origin and wrong heights. `base_point` joins the
   context fingerprint.
3. **`polygon_offsets` (blocker).** A polygon feature followed by a line or a point gave a polygon span that
   swallowed the other feature's parts.
   - Within a tile, features are now ordered polygons first, then lines, then points.
   - Polygons are therefore contiguous: polygon j spans `[polygon_offsets[j], polygon_offsets[j+1])`, and
     `polygon_offsets[q]` is the first part after the last polygon.
4. **The frame size.** The client's websocket inbound buffer is 16 MiB, and a message over it closes the
   connection. The whole frame (header, JSON result and blobs) is now capped at `MAX_FRAME_BYTES = 15 MiB`,
   and the exact size comes from `server/codec.py: frame_size`. `context.mesh` (T-151) uses the same rule.
5. **Crafted GeoPackage schemas.**
   - Every `gpkg_*` table read must be a real table, never a view: a view over a recursive CTE hung an inspect
     for good.
   - A progress handler stops any read after 60 s.
   - `SQLITE_LIMIT_LENGTH` is 64 MiB.
   - `configure_reader` (no trusted schema, defensive mode) applies.
6. **Event-loop work.** Each request scanned every feature of the project on the loop: 1.2–1.6 s at 250 000
   features. `ContextCache` now holds a per-tile index, built once per fingerprint, and off the loop above
   5 000 features.
7. **Memory before the limits.**
   - A GeoPackage's row count is checked against `MAX_FEATURES` before any geometry is read.
   - Running totals stop a read at the limits.
8. **GeoJSON.**
   - The size cap falls from 512 MiB to 128 MiB, about 5 M vertices, which `MAX_VERTICES` would refuse anyway.
     A 131 MB file peaked at 1.7 GB.
   - The depth scan visits containers only.
   - One `import.run` parses the file once.
   - The GIL stall of that one parse is F75, to be moved to a worker process with CityJSON in T-151 B.
9. **Cache fingerprints.** Fingerprints now use a monotonic `generation` per source entry, not `id()`, which
   CPython reuses (shown in 1 993 of 2 000 model trials). This applies to terrain, imagery and context.
10. **Compression.** The server turns websocket compression off. A default Python client (the MCP link, the
    tests) negotiated permessage-deflate, which cost about 1 s of loop time for a 12 MB frame. Godot never
    negotiates it.
11. **Tests.** 17 of the reviewer's 35 mutations survived. Each gets a killing test, except `immutable=1`.
12. **Bad features.** One malformed feature no longer aborts an import. A degenerate polygon, a non-finite or
    overflowing coordinate, or a wrong-typed coordinate is skipped with a counted warning.
13. **Nits:**
    - docstrings that wrapped mid-sentence;
    - the 64-character wording;
    - `ContextCache` capped at 256 MiB;
    - a misnamed constant.

**Part B, told mid-task.** OSM tags are classified before attributes are cut to 32. Relation-type members are
not followed.

**Part C needs no change.**

## Part C — review decisions (architect, 2026-12-06)

The review of Part C (Sonnet, 2026-12-06) passed it with findings and no blocker. It used captures at
1280 × 680 and 1600 × 900, and ran 20 mutations, 16 of them killed. Decisions for fix round 1:

1. **The disabled eye was invisible on the Engineering preset.**
   - **Cause:** a Godot `Tree` draws a disabled button in its own white and ignores `set_button_color`, and
     the eye icon is a white stroke.
   - **Fix:** the icon itself is tinted to the theme's dimmed colour, and cached per icon and colour.
2. **The feature count.** A long source name hid its feature count, so the source's tooltip carries the count
   too.
3. **Wording in the dialog:**
   - The dialog's title becomes "Import data".
   - The terrain-and-imagery note shows only beside that choice.
   - The format labels name GeoPackage, GeoJSON, Shapefile and OSM XML.
   - For a vector file, the Inspect step says it does not tell what it holds, and where to change the kind.
   - The re-import note says "features" for the context kinds.
4. **Detect keeps choosing Buildings for a vector file**, with that sentence. No question is added.
5. **Tests.**
   - Dead code is removed, and the two unpinned rules are asserted.
   - The live test picks the Import-as item by a real click, which the reviewer proved works, instead of
     emitting the popup's signal.
6. **Long layer names.** A long layer name is cut with an ellipsis, with the full name in its tooltip, so
   the dialog keeps its width.
7. **The tooltip wording.** The tooltip says "Not shown in the 3D view yet". A task number does not belong in
   the UI.

**Re-review of fix round 1** (Sonnet, 2026-12-06): passed with findings, 19 of 20 mutations killed.
Fix round 2:
- The Inspect step shows the kind alone. The sentence about vector files is its own note under the grid,
  shown only when the kind was left to Detect.
- The tint test also checks each pixel's alpha against the source icon.
- A missing icon gives a row without one.
- The live test settles the window before it reads a click position.

## Part B — review decisions (architect, 2026-12-06)

The review of Part B (Sonnet, 2026-12-06) passed it with findings and no blocker. The readers behave
correctly on honest files; every gap is in crafted or extreme ones, all reproduced by probes. 16 of the
reviewer's 34 mutations survived. Decisions for fix round 1, which runs on top of Part A's fixed helpers:

1. **Bounded OSM elements.**
   - `nd`, `tag` and `member` are read on their own `end` events and cleared at once.
   - Nesting deeper than `OSM_MAX_DEPTH = 4` is refused.
   - Caps per element: node references per way at `MAX_FEATURE_VERTICES`, members per relation at
     `OSM_MAX_MEMBERS = 20 000`, tags per element at `OSM_MAX_TAGS = 1 000`.
   - Way node references are stored in `array('q')`, and every way's references, tagged or not, count
     against `MAX_VERTICES`.
2. **No quadratic assembly.** OSM rings are joined through an endpoint map and a deque, linear in the member
   ways. Holes in both readers are assigned through an STRtree of the exteriors, to the smallest one that
   contains them. Timed tests cover 30 000 shuffled ways, 2 000 outer and 2 000 inner rings, and a Shapefile
   record of 12 000 exterior–hole pairs.
3. **Shapefile headers are untrusted.** The `.shx` size and every record's declared length are checked
   against the files before pyshp reads anything: a 400-byte file made pyshp allocate 4 GB. Any other pyshp
   exception becomes "'<file>' is not a readable shapefile". Our own `ValueError` passes through, and
   `MemoryError` is never caught.
4. **No leaked file handles.** The reader opens `.shp`, `.shx` and `.dbf` itself and closes them, so a
   refused file can be deleted at once on Windows.
5. **OSM relation semantics.**
   - A relation inherits its outer way's tags only when it has no tags besides `type`.
   - A member way is consumed only when it is untagged, when its classifications are a subset of the
     relation's, or when the relation took its tags from it. A pond inside a forest stays water.
   - The limits count per kind: an import counts only the features of its kind, which the runner passes in a
     context variable; inspect refuses only when one kind exceeds them, and names it.
6. **`.cpg` and `.prj`.**
   - A non-text codec is refused cleanly.
   - `ANSI <n>` maps to `cp<n>`; an unknown code page falls back to detection with a warning.
   - `.cpg` is capped at 64 bytes and `.prj` at 64 KiB.
   - A `.prj` must start with a WKT keyword before pyproj sees it.
7. **Tests.** Each surviving mutation gets a killing test. Vacuous assertions are removed, and the
   streaming-limit tests prove the early stop for each limit.
8. **Merging with Part A.**
   - `signed_area` stays, made translation-invariant for S-JTSK magnitudes.
   - `screen_finite` and the way-level zero-area skip go, in favour of `build_features(..., skipped)`.
   - Each reader parses a file once per import through `parsed_once`.
9. **Shapefile edge cases.**
   - Shape and record counts that disagree: the shorter is read, with a warning.
   - Rings nest by containment, not by orientation, so OGC-oriented files read correctly.
   - DBF dates become ISO text.
   - pyshp's warnings become notes without the path.
10. **Wording and classification.**
    - A closed way is a polygon only when its tags imply an area; a closed waterway or tree row is a closed
      line.
    - An unclosed building way is skipped with a counted warning.
    - `OsmRule` gains `reads`, the tag keys a rule looks at, and the reader's priority keys derive from it.
    - Messages: "names over 64 characters", "1 inner ring skipped", and a way whose node "does not come
      before it in the file".

### Fix round 1 (2026-12-06): what the worker reported and the architect decided

The worker implemented decisions 1 to 10 and Part A's three leftovers:
- The deadline test now fails by assertion (in 140 s on a loaded machine) instead of hanging.
- A test proves that a client offering `permessage-deflate` gets no extension.
- Overlong lines are rewrapped.

28 of 29 mutations are killed. The probes improved as follows:

| File | Before | After |
|---|---|---|
| 3 M node references | 18.7 s, 1.4 GB | 5.7 s, 88 MB, refused |
| 3 M members | 24.8 s, 1.9 GB | 5.0 s, 89 MB, refused |
| 400-byte header bomb | 2.2 GB | 86 MB, refused |
| 2 000 outer and 2 000 inner rings | 17.8 s | 5.7 s |

Decisions on the open points:
1. **`OSM_MAX_MEMBERS` stays 20 000.** Decision 2's timed test is resized to 20 000 shuffled ways (3.1 s). A
   relation that a corridor query returns stays far below the cap.
2. **The backward branch of the ring join stays.** A fuzz of 20 000 random way sets found no input where it
   changes a result, because a ring always closes on a forward step. The mutation is recorded as equivalent.
3. **Hole and containment tests probe a ring's first vertex,** not its representative point. The
   representative point of an enclosing ring can fall inside a ring it encloses, which gave the wrong depth.
   A nested-exteriors test pins it.

### Fix round 1, re-review (Sonnet, 2026-12-06): FAIL, and decisions for fix round 2

Round 1 is committed (c0457ed): the hold arrived after the commit. The re-review confirmed that every
first-review probe is now refused fast. It failed the round on two crash-class holes and one correctness bug,
each reproduced by a probe:

- **A relation's expansion is unbounded.** A 0.5 MB file whose relation repeats one 5 000-node way 4 000
  times took 22 s and 2 GB before the vertex limit fired.
- **Ring nesting is quadratic.** 8 000 concentric rings in one Shapefile record, a 672 KB file, took 94 s and
  3.4 GB.
- **Touching rings.** A valid hole or nested ring that touches its parent at its own first vertex gets the
  wrong host or depth.

Decisions for fix round 2:

1. **Relations.** Repeated member references are de-duplicated. The member ways' node references are then
   summed before any expansion and refused over `MAX_FEATURE_VERTICES`.
2. **Nesting.**
   - Envelope candidates are counted first and refused over `MAX_NESTING_PAIRS = 1 000 000`.
   - The predicate runs vectorised on the candidate arrays.
   - The Shapefile per-feature vertex check runs before any ring is built.
   - Refusals keep their limit's name and value.
3. **Touching rings.** A candidate pair is `intersects`. A probe `within` the shell is inside; a probe on the
   shell's boundary is decided by `covers(shell, ring)`. Tests cover the touching hole, island and nested
   ring in both readers.
4. **OSM memory.**
   - A way with fewer than two references is not stored.
   - Each stored way and relation counts at least 1 against `MAX_VERTICES`.
   - A way keeps only the tag keys its classification reads, plus at most 32 others.
5. **Ids and order.** A repeated node, way or relation id is refused. A way that names an unseen node adds the
   hint that OSM XML must list nodes before ways and relations; T-154 C asks Overpass for one sorted output.
6. **Same-kind outer ways** are consumed, so a lake relation does not import its outer way again. Inner ways
   keep round 1's rule.
7. **Smaller fixes.**
   - The `.shx` and `.shp` walks stop at `min(shapes, records)`.
   - `signed_area` is computed once per ring.
   - The dead backward join branch goes.
   - pyshp's warning capture runs under a lock.
   - An unknown shape type is named.
   - The unused `_landuse_subclass` goes.
8. **Tests.** Each of the re-review's 16 surviving mutations gets a killing test, among them a privacy test
   that the pyshp note carries no part of the temp folder. The 20 000-way timing test becomes a linearity
   ratio, because it ran at 4.4–4.8 s against a 5 s bound under load.

### Fix round 2, re-review (Sonnet, 2026-12-06): PASS WITH FINDINGS, and decisions for fix round 3

Every round-2 decision is met. The Windows CI failure is fixed in mechanism, and the memory bombs are gone: a
way repeated 4 000 times now takes 0.22 s and 86 MB, against 24.8 s and 1 950 MB before. Round 2 is
committed, because it is clearly better than round 1. Round 2 also brought three regressions of its own
(F1–F3) and left one amplification open (F4). Fix round 3 covers them.

1. **F1. Bound the boundary `covers` work.**
   - `_inside_pairs` runs `covers` on every candidate pair whose probe vertex lies on the shell's boundary.
     Each call costs the vertices of both rings.
   - Evidence: 1 000 rings of 100 vertices sharing one corner, a 1.6 MB Shapefile, take 162 s. The OSM path
     shows the same.
   - Add `MAX_TOUCHING_VERTICES = 1_000_000` next to `MAX_NESTING_PAIRS`. It bounds the sum, over those
     pairs, of both rings' vertex counts.
   - Over it, `_inside_pairs` returns `None`, and the callers' named refusal follows.
   - Test: about 300 rings sharing a corner are refused naming the limit, in under 2 s.
2. **F2. Coincident rings.**
   - A ring that equals another covers it and is covered by it, so each made the other a hole.
   - A pair on the boundary is inside only if the shell covers the probe and the probe does not cover the
     shell (the reviewer's verified fix). That second `covers` counts against the same budget.
   - This restores round 1's results:
     - a square repeated in one Shapefile record is one polygon;
     - an OSM inner way identical to its outer way is skipped with its warning.
   - Tests for both readers, and for a duplicate pair beside a third ring.
3. **F3. No `.shx`, more shapes than records.** In that branch, walk `limit + 1` shapes. A file with more
   shapes than records warns: "more than N shape(s)". Take the reviewer's proposed test (`proposed/test_gaps.py`).
4. **F4. Charge each relation's expansion.**
   - The summed member vertices of a relation go to the same running count as nodes and ways, right after
     the per-relation check and before any join.
   - So one long way named by many relations reaches `MAX_VERTICES` instead of taking hours.
   - Test: lower `MAX_VERTICES` with `monkeypatch`, and refuse naming it.
5. **F5. Zero area by rule, not by rounding.**
   - "An outer ring of zero area" means `abs(area) <= ZERO_AREA_RELATIVE * sum(abs(terms))`, with
     `ZERO_AREA_RELATIVE = 1e-9`. The terms are the shoelace terms after the translation to the first vertex.
   - One function in `features.py` decides it. The OSM and Shapefile readers call it instead of `== 0.0`.
   - The CI ring crosses itself and its true area is 0, so it is now skipped by the rule.
   - Its test asserts that the same verdict comes from every rotation and reversal of the ring: different
     summation orders, which stand in for different platforms.
   - Diagonal and axis-aligned collinear holes get the same verdict.
   - A 100 m × 1 mm sliver in metres is kept.
6. **F6. Tests for the survivors:**
   - X25, the warning lock;
   - X26 and X27, the walk bounds of `.shx` and `.shp`;
   - X24, inner ways keep round 1's rule;
   - X03 and X04, the `_polygon_area` read threshold;
   - X08 and X10, the boundaries of the summed-member limit and of `MAX_NESTING_PAIRS`, at the limit and
     at the limit plus one.
7. **F7.** Delete the unreachable Shapefile host-stage refusal. The OSM one is reachable and stays.
8. **M61.**
   - Replace the whole-file linearity ratio test with the reviewer's deterministic tests on the pure
     `osm_xml._rings` (`proposed/test_join_linear.py`):
     - a counting list that bounds how many times each way is read (kills X31 in 3.9 s);
     - a ratio test on the function alone (kills X32).
   - Run both on the unmutated code first.
9. **The cost found in round 2's answers.**
   - `signed_area` uses slices, not `np.roll`.
   - `nesting_depths` builds one polygon array when its probes and shells are the same rings.
   - The targets are now honest:
     - B1: the refusal adds under 0.2 s over a parse-only run of the same file;
     - B2: 8 000 concentric rings are refused in under 2 s, unloaded.

### Fix round 3, re-review (Sonnet, 2026-12-07): PASS WITH FINDINGS, and the decisions for fix round 4

All nine round-3 decisions are met.
- F1 falls from 162 s to 3.2 s on the reviewer's nested-ring probe.
- The OSM case falls from 12.9 s to 1.2 s.
- The zero-area rule skips the CI ring for every start and direction.
- 26 of 36 mutants are killed.

Round 4 is small.

1. **G2: prepare the shells.**
   - The pair cap bounds how many pairs there are, and `MAX_TOUCHING_VERTICES` bounds the `covers` work.
     Neither bounds `within` and `intersects`, which cost the shell's vertex count per pair.
   - So one record with a 50 000-vertex shell and 16 000 islands takes 21.6 s. That is a legitimate lake,
     so it must be read, not refused.
   - **The fix:** call `shapely.prepare` on the shell polygons once, after they are built. Then test with the
     shell first: `contains(shell, point)` and `intersects(shell, point)`.
     - Do this in the shared nesting and host code, so both readers benefit.
     - The reviewer measured 21.6 s → 2.5 s, and 23.5 s → 4.6 s for a 20 000-vertex shell with 26 000 islands.
   - **The test is deterministic:**
     - wrap the predicates with a monkeypatch;
     - assert that every call's first argument is a prepared shell;
     - the existing corpus gives identical results.
   - Report the reviewer's probe before and after, and an OSM relation of the same shape.
2. **G1: the X32 join-ratio test retries.**
   - It passes if any of 3 attempts meets `best(16_000) < 9 * best(4_000)`.
   - A quadratic join fails all three, so the test still kills Y35.
3. **G3: tests for the survivors.**
   - A collinear diagonal hole, read through the Shapefile reader and through the OSM reader, is skipped as
     zero area. This kills Y24 and Y26.
   - The dedupe key:
     - a record with a square and with its rotation, its reverse, and its reversed rotation gives 1 polygon;
     - a hole that is repeated gives one hole.
     - This kills Y17 and Y18.
   - The `MAX_TOUCHING_VERTICES` boundary.
     - Monkeypatch the limit to exactly a record's touching count: the record is read. One less: it is refused.
     - The record is chosen so that the factor 2, and counting both rings of each pair, decide the count.
     - This kills Y02, Y03 and Y06.
   - The upper end of the zero-area rule, with rotated slivers:
     - a 100 m × 1 mm sliver rotated 30° is kept;
     - a 100 m × 10 nm sliver rotated 30° is zero.
     - This kills Y11 without relying on the F1 test.
4. **G4: a dropped duplicate ring is reported.**
   - The Shapefile reader names the reason "a ring that repeats another ring of its record".
   - The OSM reader drops outer ways whose node sequence repeats another outer way of the same feature, in any
     rotation or direction. It uses the same key and the same reason.
   - Add a test for each reader.
5. **G5: accepted.**
   - Without a `.shx`, a damaged shape just past the `.dbf` records refuses the import. The file is damaged.
   - With a `.shx`, shapes past the records are not walked.
6. **G6: small points.**
   - `signed_area` runs once per ring. `zero_area` takes the area that was already computed, or returns it.
     The readers keep calling the one shared function.
   - `typing.cast` is replaced with an explicit check. If the host stage ever returns `None`, it raises the
     named budget refusal, not a `TypeError`.
   - Refusal messages format their limits when they are raised, not at import time.
7. **X03: a note, no code.** The read threshold by shapely's area equals the exact area for every physically
   meaningful ring. It differs only on slivers that are kilometres long and picometres wide, within 1 % of the
   1e-6 m² threshold. The earlier claim "in every case" is withdrawn.
