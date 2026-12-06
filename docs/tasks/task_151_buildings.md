# T-151 — Buildings: LOD1 blocks with recorded heights, and the context mesh protocol

**Milestone:** P1.M5 (context models). **Depends on:** T-150 Part A, and T-139/T-133 for the ČÚZK sheet
providers that a surface model can come from.

**Parts:**
- **A:** the height chain, LOD1 meshes, and the `context.mesh` protocol, which T-152 and T-153 reuse.
- **B:** CityJSON and CityGML files as building sources.

## Context

T-150 turns vector files into `ContextFeature`s, draped on the bare-ground terrain and served per 512 m tile.
T-151 makes buildings out of them.

**The height.** Each footprint becomes a LOD1 block: walls and a flat roof. Its height comes from the user's
fallback chain of 2026-12-04:
1. the height attribute;
2. else the surface model minus the terrain, sampled inside the footprint (ČÚZK DMP 1G − DMR 5G, or any
   terrain source marked as a surface model);
3. else floors × 3 m;
4. else a 9 m default.

Each building records which rule gave its height, so the Inspector (T-155) can say how sure it is.

**The context mesh protocol.** T-151 also defines `context.mesh`, one method that serves the baked geometry
of any context kind per tile. Buildings are its first kind. T-152 (vegetation) and T-153 (water) register
their own builders behind it and change no shared protocol code.

## Preconditions

- **T-150 Part A is committed:**
  - `ContextFeature`, `classify` and `feature_hash` in `domain/context.py`;
  - the GeoJSON and GeoPackage readers;
  - `context.tiles` and `context.tile`, with the tile grid, the anchor rule and the draping cache.
- **`TerrainStack`** (`domain/terrain_surface.py`):
  - `heights_and_source(e, n, bare_ground=...)`;
  - the per-surface `surface_model` flags.

  A point answered by a surface model gives the surface height. The same point with `bare_ground=True`
  gives the ground under it.
- **Shapely 2.1** (in the `gis` extra) has `constrained_delaunay_triangles`. It triangulates a roof with holes
  with no new dependency.
- **`io/mesh/`** already bakes the track and terrain tiles:
  - its winding and normal conventions;
  - the `vector_to_godot` axis mapping;
  - tile-local float32 output.

  Follow them.

## Deliverables

| Path | Part | Action |
|---|---|---|
| `backend/src/coypu_builder/domain/buildings.py` | A | new, pure (numpy only): attribute parsing, the height chain, the base and roof levels |
| `backend/src/coypu_builder/io/mesh/context_mesh.py` | A | new: the `ContextMesh` container, the builder registry, the polygon triangulation helper (shapely) |
| `backend/src/coypu_builder/io/mesh/buildings.py` | A | new: footprint sampling (shapely), extrusion into walls and roofs |
| `backend/src/coypu_builder/domain/sources.py` | A | `ImportSettings.height_attribute`, `floors_attribute` |
| `backend/src/coypu_builder/io/providers/cuzk_terrain.py` | A | `cuzk_dmp1g_provider()`: ČÚZK DMP 1G by map sheet, suggested as a surface model |
| `backend/src/coypu_builder/protocol/messages.py` | A | `context.mesh`, its result Structs, the two settings fields |
| `backend/src/coypu_builder/server/` (the module T-150 put the context methods in) | A | `context.mesh`: builder dispatch, caching beside `context.tile`'s, off the event loop |
| `backend/src/coypu_builder/io/vector/cityjson.py` | B | new |
| `backend/src/coypu_builder/io/vector/citygml.py` | B | new |
| `backend/tests/test_buildings_*.py`, `test_context_mesh_*.py` | A, B | new; synthetic fixtures built by the tests |
| `docs/protocol/ipc.md` | A | regenerated |

## Contract

### The height chain (`domain/buildings.py`)

```python
class HeightRule(StrEnum):
    ATTRIBUTE = "attribute"
    SURFACE = "surface"
    FLOORS = "floors"
    DEFAULT = "default"

STOREY_M = 3.0
DEFAULT_HEIGHT_M = 9.0
MIN_HEIGHT_M = 2.0       # a parsed or measured height below this is not trusted
MAX_HEIGHT_M = 400.0     # nor above this

HEIGHT_NAMES = ("height", "building:height", "vyska", "výška", "building_height")
FLOORS_NAMES = ("building:levels", "levels", "floors", "pocet_podlazi", "počet_podlaží",
                "pocetpodlazi", "pocet_nadzemnich_podlazi", "počet_nadzemních_podlaží")

@dataclass(frozen=True)
class BuildingHeight:
    height_m: float
    rule: HeightRule

def parse_length_m(value: str | int | float) -> float | None: ...
def parse_count(value: str | int | float) -> int | None: ...
def building_height(attributes, *, height_attribute: str | None, floors_attribute: str | None,
                    surface_heights_m: np.ndarray | None) -> BuildingHeight: ...
```

**Parsing a length** (`parse_length_m`):
- **Accepted:** a number; a number followed by `m` or ` m`; a number with `ft` or `'`, converted at
  0.3048 m; a decimal comma.
- **A list such as `12;15`:** the first value.
- **Refused, giving None:** anything else (`"tall"`, an empty string, NaN, a negative value).
- **Bounds:** a parsed height outside `[MIN_HEIGHT_M, MAX_HEIGHT_M]` does not count.

**Parsing a count** (`parse_count`): an integer from 1 to 200, or a float with no fractional part; else None.

**Attribute names.**
- Matching is case-insensitive.
- An explicit `height_attribute` or `floors_attribute` from the settings is the only name tried for its rule.
- Otherwise the names above are tried in order.

**The chain.** The first rule that gives a value wins:
1. **ATTRIBUTE:** the parsed height.
2. **SURFACE:** given `surface_heights_m`, the per-sample heights of the surface model above the bare ground
   inside the footprint.
   - It applies only when at least `max(5, 25 %)` of the samples are valid.
   - The height is their 90th percentile, if it lies within the bounds.
3. **FLOORS:** the parsed count × `STOREY_M`.
4. **DEFAULT:** `DEFAULT_HEIGHT_M`.

**Levels.** The block's foot sits at the lowest draped height of its footprint vertices, so it never floats on
a slope. Its roof sits at the median draped height plus the building's height.

### Sampling the surface model (`io/mesh/buildings.py`)

- **The grid.** The samples form a regular grid inside the footprint, holes excluded, aligned to whole metres.
  - Spacing: 1 m, widened so that one footprint never takes more than 400 samples.
  - The anchor point is added when the grid gives no sample.
- **What counts.** A sample is valid only where both of these hold:
  - the terrain stack's top surface at the point is a surface model;
  - a bare-ground surface lies under it.

  Its value is the surface height minus the bare-ground height.
- **No surface model.** When the project has none, the SURFACE rule is skipped for every building, at no cost.

### LOD1 meshes (`io/mesh/buildings.py`)

- **Walls.**
  - One quad per edge of every ring, holes included, from the foot to the roof.
  - Normals face out of the building, and inward-facing hole walls face into the courtyard.
  - Vertices are not shared between walls, so each wall has its flat normal.
- **Roofs.**
  - The footprint triangulated with `shapely.constrained_delaunay_triangles`, holes respected, at the
    roof's height.
  - Normals point up.
  - A footprint the triangulation cannot handle (invalid after `make_valid`) skips its roof, with a warning
    count. Its walls are kept.
- **Footprints only.** Point and line features of kind `buildings` are not extruded. `context.mesh` counts
  them as `skipped`.

### The context mesh protocol (`context.mesh`; experimental, `mutates: false`, no effects)

```python
@dataclass(frozen=True)
class MeshSurface:            # one material: the client draws it as one mesh
    name: str                 # e.g. "walls", "roofs"; T-152: "canopy"; T-153: "water"
    material: str             # a key the client maps to a material, e.g. "building_wall"
    positions: np.ndarray     # float32 (n, 3), tile-local Godot axes
    normals: np.ndarray       # float32 (n, 3)
    indices: np.ndarray       # uint32 (m,), triangles
    object_ranges: np.ndarray # int32 (objects + 1,): each object's start into `indices`, for picking

@dataclass(frozen=True)
class InstanceSet:            # T-152's trees; empty for buildings
    name: str
    model: str                # a key the client maps to a mesh, e.g. "tree_broadleaf"
    transforms: np.ndarray    # float32 (k, 12): a 3×4 basis-and-origin per instance, tile-local Godot axes
    object_index: np.ndarray  # int32 (k,): the object each instance belongs to

@dataclass(frozen=True)
class ContextMesh:
    surfaces: tuple[MeshSurface, ...]
    instances: tuple[InstanceSet, ...]
    objects: tuple[Mapping[str, object], ...]   # one summary per object, in `object_ranges` order
    skipped: int

ContextMeshBuilder = Callable[[Sequence[DrapedFeature], MeshContext], ContextMesh]
MESH_BUILDERS: dict[SourceKind, ContextMeshBuilder]   # BUILDINGS registered here; T-152 and T-153 add theirs
```

- **The context.** `MeshContext` carries what a builder may need:
  - the terrain stack;
  - the tile's origin and bounds;
  - the project's alignments, for T-152's band near the track;
  - each feature's source settings.

  It holds no protocol types.
- **The request.** `context.mesh {tx, ty, kind}` answers:
  - `{origin, surfaces: [{name, material, vertices, triangles}], instances: [{name, model, count}], objects,
    skipped}`;
  - blobs named `<surface>.positions`, `<surface>.normals`, `<surface>.indices`, `<surface>.object_ranges`,
    `<instances>.transforms` and `<instances>.object_index`.
- **A building's object summary:** `{id, source_id, subclass, height_m, height_rule, foot_y, roof_y}`, where
  `id` is the feature's GUID.
- **An unknown kind,** or a kind with no builder: `E_INVALID_PARAMS`.
- **Limits:**
  - **Off the event loop.** The bake runs off the event loop (ADR 0003 addendum), and a test shows
    `session.ping` answering during a large bake.
  - **Caching.** Results are cached per tile and kind, beside `context.tile`'s cache, and dropped with it.
  - **Size.** The blobs are capped at 16 MiB, with the same refusal as `context.tile`.

### The DMP 1G provider (`io/providers/cuzk_terrain.py`)

- **What it is.** `cuzk_dmp1g_provider()` is one more `CuzkTerrainProvider`:
  - id `cuzk-dmp1g`, title "ČÚZK DMP 1G";
  - `CuzkDataset.DMP1G` (already in `io/gis/cuzk_atom.py`), read with the LAS reader;
  - registered beside DMR 5G and DMR 4G.
- **Its suggested settings** set `surface_model = True`, and its description says so: "A surface model:
  buildings and vegetation included. It gives building and canopy heights, and bare-ground queries skip it."
  - The user can still change the flag (T-157).
  - With DMR 5G and DMP 1G both imported, SURFACE heights work from open data alone.
- **Tests** reuse the DMR 5G provider's offline fixtures and fakes. Nothing touches the network.

### Settings

`ImportSettings.height_attribute: str | None = None` and `floors_attribute: str | None = None`:
- They are stored with the source, travel in the settings DTO, and can be changed by a re-import.
- `import.inspect` suggests them when a candidate name above appears in the file's attributes.

### Part B: CityJSON and CityGML

- **CityJSON** (`cityjson`, `.city.json` / `.json`, sniffed by `"type": "CityJSON"`):
  - Versions 1.0 to 2.0, with `transform` (scale and translate) applied.
  - **The CRS** is taken from `metadata.referenceSystem`.
  - **The footprint** comes from LOD0, or else is the projection of the lowest ring of the LOD1 or LOD2
    geometry:
    - the outline of its `GroundSurface` semantic surfaces when they exist;
    - else the convex outline of the solid's vertices at its minimum z, with a warning count.
  - **The height** is the solid's z range, stored as the `height` attribute, so the chain's ATTRIBUTE rule
    applies.
  - **Keys** are the CityObject ids.
- **CityGML** (`citygml`, `.gml` / `.xml`, sniffed by the CityGML namespace, 2.0 or 3.0):
  - Read with defusedxml iterparse, streaming; DTDs and entities are forbidden.
  - It takes `bldg:Building`, and `bldg:BuildingPart` folded into its building:
    - the footprint from `lod0FootPrint`, else the `bldg:GroundSurface` polygons;
    - the height from `measuredHeight`, else the z range of the LOD1/LOD2 geometry.
  - **Keys** are the `gml:id`s.
- **Shared rules:**
  - Both readers are `SourceReader`s of kind `buildings` only, with the attribute scheme `"none"`.
  - Every coordinate goes through the `CrsTransform`.
  - Both refuse a file above 1 GiB, and apply T-150's limits.
  - Roof shapes are not kept: Phase 1 draws LOD1. LOD2 roofs and textures are later work.

## Invariants

- **Purity.** `domain/buildings.py` uses numpy only. Shapely stays in `io/`.
- **Float64 to float32.** The domain is float64 and the wire float32, tile-local, in Godot axes.
- **The coordinate-token rule** holds for every reader.
- **One place for each rule.** The chain lives in `building_height` only. The client never computes a height.
- **No rail-only assumption** in `domain/buildings.py`.
- **Privacy.** Fixtures are synthetic and built by the tests. No real building data is committed, and
  nothing is read from `${COYPU_DATA}`, except by tests that skip when it is unset.
- **Golden files** change only through `tools/make_golden.py`. An unexpected change is a finding.

## Acceptance criteria

**Part A**
1. **Parsing.**
   - `parse_length_m` accepts `"12"`, `"12 m"`, `"12.5m"`, `"12,5"`, `"40 ft"`, `"40'"` and `"12;15"`.
   - It refuses `"tall"`, `""`, `"-3"`, `"nan"` and `"1e9"`.
   - `parse_count` accepts 4 and `"4"`, and refuses 0, `"4.5"` and 500.
2. **The chain, one test per rule:**
   - a valid attribute wins over everything;
   - with no attribute, a synthetic surface model 15 m above a ground grid gives SURFACE ≈ 15 m;
   - with 3 valid samples out of 40, SURFACE is skipped;
   - floors give 3 m per storey;
   - nothing gives 9 m.
   - Explicit `height_attribute` and `floors_attribute` settings override the names.
3. **Levels.** On a 10 % slope:
   - the foot is at the lowest footprint vertex;
   - the roof is at the median vertex height plus the height.
4. **Meshes.** A square footprint with a square hole gives:
   - 8 walls;
   - a roof whose triangle area equals the footprint's area within 1e-6 relative;
   - outward wall normals on the exterior and inward ones on the hole;
   - up-facing roof normals;
   - every index within range.
5. **The protocol.**
   - `context.mesh` for buildings returns the surfaces `walls` and `roofs`, the object summaries in
     `object_ranges` order, and the GUIDs that `context.tile` reports.
   - Points and lines count as `skipped`.
   - An unknown kind is refused.
   - `gen_protocol_docs --check` passes.
6. **Off the loop and the cache.**
   - `session.ping` answers during a bake of 5 000 footprints.
   - A second call hits the cache.
   - Changing a terrain source drops it.
7. **The DMP 1G provider** is listed by `import.formats` / the provider list, and its suggested settings
   carry `surface_model: true`. A run against the offline fake fixture gives a terrain source that bare-ground
   queries skip.
8. **Persistence.**
   - Save, open: the same object summaries and blobs, bit for bit.
   - The settings `height_attribute` and `floors_attribute` survive the round trip.

**Part B**
1. **A synthetic CityJSON 2.0** with `transform`, one LOD1 and one LOD2 building (one with `GroundSurface`
   semantics), loads with the expected footprints, heights and keys. One with a bad `transform` is refused
   cleanly.
2. **A synthetic CityGML 2.0** loads with the expected footprints and heights: one building with
   `measuredHeight`, and one with two parts and LOD2 geometry only. A CityGML with a DTD is refused.
3. **CRS.** Each reader honours the file's declared CRS through the `CrsTransform`, and refuses a file that
   declares none.

## Out of scope

- **The client's display of buildings:** T-155.
- **Online building sources:** T-154.
- **LOD2 roof shapes, textures and building parts as separate blocks:** beyond Phase 1.
- **Bridges, overhangs, and `min_height` / `building:min_level`:** the block always stands on the ground.
- **Editing heights.** A re-import with other settings is the way to change them.

## Verification

From `backend/`:
- `uv sync --extra gis --extra mcp`, then `uv run pytest -q -p no:cacheprovider`;
- `uv sync --extra gis`, then the same suite;
- re-sync with both extras;
- `uv run ruff check . ../tools` and `uv run ruff format --check . ../tools`;
- `uv run python ../tools/gen_protocol_docs.py --check`;
- `uv run python ../tools/make_golden.py`, then `git status --short shared/golden`: no change.

## Report back

- Deviations first, each with its reason.
- The files changed.
- Each acceptance criterion with its test name.
- The test counts, with and without the `mcp` extra.
- **A mutation list,** each restored with a matching SHA-256 and with the test that fails:
  - each rule of the chain;
  - the percentile;
  - the valid-sample threshold;
  - the foot level;
  - the wall normal direction;
  - the hole walls;
  - the builder registry dispatch;
  - the cache drop.
- **Measurements:**
  - the bake time and blob size of the largest synthetic tile (5 000 footprints);
  - the time to sample the surface model for 1 000 footprints.
