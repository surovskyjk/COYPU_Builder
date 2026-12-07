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
3. **FLOORS:** the parsed count × `STOREY_M`, if it lies within the bounds. A count over 133 gives more
   than 400 m, so it falls through to DEFAULT.
4. **DEFAULT:** `DEFAULT_HEIGHT_M`.

**Huge numbers.** A number too large for a float, such as an integer of 400 digits, gives None, never an
exception (Part A review decision 2).

**Levels.** The block's foot sits at the lowest draped height of its footprint vertices, so it never floats on
a slope. Its roof sits at the median draped height plus the building's height.

### Sampling the surface model (`io/mesh/buildings.py`)

- **The grid.** The samples form a regular grid inside the footprint, holes excluded, aligned to whole metres.
  - Spacing: 1 m, widened so that one footprint never takes more than 400 samples.
  - The anchor point is added when the grid gives no sample.
- **What counts.** A sample is valid only where both of these hold:
  - a surface-model source covers the point;
  - a bare-ground source covers the point.

  Its value is the height of the highest-ranked surface-model source there minus the height of the
  highest-ranked bare-ground source there, whatever the order of the two in the stack (Part A review
  decision 3).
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
  - An invalid footprint is repaired with `shapely.make_valid(..., method="structure")`, and only up to
    `MAX_REPAIR_VERTICES` vertices (Part A review decision 1).
  - A footprint the triangulation cannot handle (invalid after the repair, or too large to repair) skips its
    roof, with a warning count. Its walls are kept.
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
- **An unknown kind,** or a kind with no builder: `E_BAD_PARAMS`.
- **Limits:**
  - **Off the event loop.** The bake runs off the event loop (ADR 0003 addendum), and a test shows
    `session.ping` answering during a large bake.
  - **Caching.** Results are cached per tile and kind, beside `context.tile`'s cache, and dropped with it.
  - **Size.** The whole frame (header, JSON result and blobs) is capped at `MAX_FRAME_BYTES = 15 MiB`,
    with the same refusal as `context.tile` (T-150 A review decision 4).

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

## Part A — review decisions (architect, 2026-12-06)

The review of Part A (Sonnet, 2026-12-06) passed it with findings and no blocker. The geometry, the winding,
the height chain and the `context.mesh` contract were verified numerically; 20 of the reviewer's 25
mutations were killed. The client test that failed in the worker's run passed three times in isolation and
does not touch the delta (see the roadmap's F77). Decisions for fix round 1, which also merges Part A with
T-150 A's fix round:

1. **Crafted footprints.** `make_valid`'s default method is cubic on self-crossing rings: a 121-vertex star
   took 26 s, and 201 vertices did not finish in a minute, while the bake held a gate slot that the client's
   timeout cannot free.
   - Repair with `method="structure"`, computed once per building and shared by the roof and the sampler.
   - An invalid footprint over `MAX_REPAIR_VERTICES` is not repaired: its roof is skipped and its walls kept,
     counted with the other roofless buildings. The worker measures the worst case and sets the constant.
   - A tile's bake stops at `MESH_BAKE_DEADLINE_S = 20`, checked between buildings. The tile is refused
     with `E_BAD_PARAMS` and a message naming the limit, and the refusal is cached under the context
     fingerprint, so a repeated request does not bake again.
2. **Huge numbers.** `parse_length_m(10**400)` raised `OverflowError`, and one such attribute made the whole
   tile fail. A number too large for a float gives None, like any other garbage.
3. **The SURFACE rule with a bare-ground source ranked first.** With the stack's top surface required to be a
   surface model, a finer bare-ground source ranked above the surface model made the rule never fire, without
   a word. The rule now takes each surface from its own kind of source (the sampling rule above).
4. **Loop work and the merge with T-150 A's fix round.**
   - `context.mesh` checks its cache first, before any scan of the features or the size estimate; the
     re-check after the terrain wait stays.
   - It adopts T-150 A's fixed helpers: the per-tile index, `codec.frame_size` for the exact frame size, the
     byte size of cache entries under the 256 MiB cap, and the base point already in the fingerprint.
5. **Tests.** Each surviving mutation gets a killing test: the SURFACE `inputs`, the surface-model
   requirement, SURFACE before FLOORS, concurrent requests sharing one bake, and the re-check after the
   terrain wait. Also: a concave L-shape, a hole that crosses its shell, a terrain change that moves the
   feet, and regressions for decisions 1–3. The frame-cap test compares the constant with a literal.
6. **`inputs` for T-155.** The FLOORS rule's `inputs` gain `storey_m`, so that the client builds "4 × 3 m"
   from data. The protocol text documents `source_id`, `subclass` and each rule's `inputs` keys.
7. **Nits.**
   - Docstrings with stray quotes or wraps mid-sentence.
   - The DMR provider module's docstring names DMP 1G.
   - `MAX_ATTRIBUTE_NAME_LEN` is defined once.
   - Number patterns use `[0-9]`, not `\d`.
   - A floor count whose height passes 400 m falls through to the next rule, and this spec says so (Contract,
     the height chain).
8. **The track's winding** is outside T-151 and recorded as the roadmap's F76.

### Fix round 1, re-review (Sonnet, 2026-12-06), and decisions for fix round 2

The re-review passed fix round 1 with findings and no blocker. Decisions 1 to 4 held over the wire: 400
crafted stars were refused after 20.1 s while `session.ping` stayed under 5 ms, a repeat was refused in about
1 ms, and a new fingerprint cleared the refusal. Fix round 1 is committed. Decisions for fix round 2:

1. **Triangulation is capped, valid or not.** Shapely's constrained Delaunay triangulation is super-linear on a
   valid ring: a valid 48 002-vertex comb held a bake for 57 s, past the deadline, which is checked only
   between buildings.
   - `MAX_TRIANGULATE_VERTICES = 5_000` (in `io/mesh/context_mesh.py`). `triangulate_footprint`, the one entry
     point for every triangulation, gives None above it. A building's roof is then skipped and its walls kept,
     counted as `roofless`. The worker measures the worst shape it can find at the cap; it must stay under 1 s.
   - **Large areas (T-152's canopy, T-153's water)** are thinned first, not dropped. A shared helper
     `thin_rings(polygons, max_vertices=MAX_TRIANGULATE_VERTICES) -> tuple[polygons, float]` drops each vertex
     closer than a tolerance to the last vertex kept in its ring, with tolerances 0.5, 1, 2, 4, 8 and 16 m in
     turn, until the total fits. Each pass is one linear numpy sweep. An exterior ring keeps at least 3
     vertices; a hole that falls below 3 is dropped. It returns the rings and the tolerance used (0.0 when
     nothing was thinned). An area still over the cap at 16 m is skipped. Thinned rings then go through
     `footprint_geometry` and `triangulate_footprint` as usual. Buildings are not thinned.
   - The comments and docstrings that say a valid footprint is never capped are corrected.
2. **An oversize frame is a cached refusal** too, like a deadline refusal, so a repeat does not bake again. The
   estimate's comment allows about 2 roof triangles per vertex, which a repaired ring can reach.
3. **`BakedMesh.nbytes`** also counts the object summaries, about 600 bytes each as measured, so the 256 MiB
   cap holds what it says.
4. **Tests.** Each of the seven surviving mutations gets a killing test:
   - the deadline check inside the surface-sampling loop (a stack with a surface model);
   - the deadline's value (the builder sees a deadline 19 to 20 s ahead);
   - the drape on bare ground under a surface model (the feet at the ground, not on the model);
   - the repair cap's value (a literal bound, and the worst star at the cap repairs in under 0.5 s);
   - the frame size against a real frame;
   - the refusal check after a shared bake;
   - the release of the baking entry after a failed bake.

   Also: a cached refusal cleared by a new fingerprint, and a valid 40 000-vertex comb that bakes in under
   2 s with `roofless == 1`.
5. **Nits:** the `building_levels` docstring wrap, and the provider module's docstring that still counts two
   providers.
6. **Large invalid areas** (over `MAX_REPAIR_VERTICES` and invalid) still get no roof, canopy or water
   surface. A killable worker process is the principled bound for GEOS repair; it is recorded as the
   roadmap's F79, to revisit with real data.

## Part B — decisions before the work (architect, 2026-12-06)

**F75: JSON-based files are parsed in a worker process.** One `msgspec` call holds the GIL for its whole run.
After T-150 A's fix round, a 67 MB GeoJSON still stalled the event loop for up to 1.6 s. ADR 0003 puts work
that holds the GIL in a worker process. Part B adds that facility, and its two JSON readers use it: GeoJSON,
and the new CityJSON.

- **`io/jobs.py`** (new): `run_job(target: str, args: tuple, deadline_s: float) -> object`.
  - `target` is a `"module:function"` path inside `coypu_builder`. The function runs in a fresh child
    process: `multiprocessing.get_context("spawn")`, with a one-way `Pipe` back.
  - The child sends its result, or the text of its exception. The parent waits up to `deadline_s`. On
    timeout it terminates the child (then kills it), and raises `ValueError` naming the limit
    ("'<file>' took longer than <n> s to read").
  - The parent always joins the child: no child outlives a job.
  - The child gets only its arguments: no token and no session state. It opens no network connection.
- **Only a few objects cross the pipe.** The child returns a few large numpy arrays (coordinates and offsets)
  and one `bytes` blob of encoded attributes with an offsets array. Unpickling in the parent is then a few
  memory copies, not one Python object per feature, which would stall the loop again. The parent decodes
  each feature's attributes as it builds that feature.
- **When.**
  - A JSON file over `PROCESS_PARSE_BYTES = 8 MiB` is parsed through `run_job`, with
    `PARSE_DEADLINE_S = 120`.
  - A smaller file is parsed in the worker thread as today, so small imports and most tests pay no process
    start.
  - `parsed_once` caches either result for the import run.
- **Tests:**
  - `session.ping` answers with a p99 under 50 ms during the import of a 70 MB synthetic GeoJSON;
  - a parse past its deadline is refused naming the limit, and its child is gone;
  - an exception in the child becomes a clean refusal;
  - a small file never starts a process;
  - an autouse fixture asserts that `multiprocessing.active_children()` is empty after every test;
  - the results of a process parse and a thread parse of the same file are identical, feature for feature.
- **ADR 0003** gains one line when Part B lands, written by the architect: JSON parsing runs in a child process
  through `io/jobs.py`.
- **Later use.** The same facility can bound GEOS repair with a hard timeout (F79). That is not part of
  Part B.

### Fix round 2: outcome (2026-12-06)

- **The cap is 3 000.** The worker set `MAX_TRIANGULATE_VERTICES` to 3 000, not 5 000. At 5 000 a square
  with 990 holes took 1.24 s, over the 1 s bound. At 3 000 the worst shape takes 0.67 s.
- **`thin_rings`** brings a 30 000-vertex circle to 3 000 vertices at a 1 m tolerance, and a 77 000-vertex
  ring to 1 540 at 2 m in 0.08 s.
- **The size estimates.** An object summary is counted as 700 bytes (655 measured at most), and
  `MESH_BYTES_PER_VERTEX` is 288.
- **Mutations.** All 12 of the round's mutations are killed.
- **A cached refusal survives hiding and re-showing a source** when no request comes in between, because
  the fingerprint is the same. That is accepted: a refusal is deterministic for the same data. A deadline
  refusal under heavy load is the one exception; T-156's re-import clears it.

## Part B review (Sonnet, 2026-12-06): PASS WITH FINDINGS, and the fix-round decisions

The review found no blocker. F75 works from both entry points: during a 70 MB GeoJSON import, `session.ping`
had a p99 of 5.2 ms on the process path, against 111 ms on the thread path. A clean stop leaves no child.
It found eight should-fix items and 15 surviving mutations out of 42. The decisions follow, numbered as the
review numbers them.

**S1. The T-150 limits come before any expansion, and the thread path gets a deadline.**
- **CityJSON.**
  - Check `len(vertices)` against `MAX_VERTICES` right after `_vertices`.
  - Sum each building's referenced ring vertices, over all its geometries and parts, and call
    `check_feature_vertices` on that sum before any shapely object is built.
- **CityGML.** Keep a running per-building vertex sum as each `posList` or `pos` run is read. Call
  `check_feature_vertices` as soon as the sum passes the limit, not after the building closes.
- **A footprint-input cap.**
  - `MAX_FOOTPRINT_INPUT_VERTICES = 20_000` lives in `io/mesh/context_mesh.py`, next to `footprint_geometry`.
  - The two Part B readers apply it to the polygons they would pass to `footprint_geometry`. A building over
    it is skipped and counted in one warning, which names the cap.
  - `footprint_geometry` itself does not change for T-151 A's readers.
  - Measure the worst input under the cap with the S7 code: identical overlapping triangles, a comb, and
    many disjoint slivers. One building must take under 0.25 s. If it does not, lower the cap and report the
    value.
- **A cooperative deadline on the thread path.**
  - A parse that runs in the worker thread checks `time.monotonic()` against `PARSE_DEADLINE_S`: between
    buildings in both readers, and every 10 000 iterparse events in CityGML.
  - It refuses with the same message as the process path: `'<file>' took longer than <n> s to read`.
  - So no parse can hold the import slot for longer than the deadline plus one building.

**S2. A degenerate ring skips its polygon, not the file.**
- Open the ring first (`open_ring`), then require at least 3 vertices. GeoJSON already does this.
- A degenerate exterior skips the whole polygon, holes included. A hole is never promoted to an exterior.
- No shapely or GEOS exception escapes a reader. Building one polygon catches it, skips that polygon and
  counts it.
- Every refusal and warning names the file by its file name, as T-150's messages do, never by its full path.

**S3. A job child dies with its parent.**
- At the top of `_child`, start a daemon thread that runs `multiprocessing.parent_process().join()` and then
  `os._exit(3)`.
- A failed send on a broken pipe exits quietly, with no traceback on the shared stderr.
- **The test.**
  - A spawn process runs `run_job` on a probe that sleeps for 60 s, and reports the job child's pid.
  - The test hard-kills that process. The job child must be gone within 3 s.
  - Check whether the pid is alive with a method that cannot kill it. On Windows, `os.kill(pid, 0)`
    terminates the process, so it must not be used.
  - The test cleans up anything it started: the autouse fixture sees only the test process's own children.

**S4. The process path stops importing what it does not use.**
- Make the heavy imports lazy, as the review prototyped:
  - the registry in `io/vector/__init__`;
  - in `features.py`, the registry type under `TYPE_CHECKING`, and a lazy `GisExtraMissing`;
  - the registry, runner and jobs imports in `packed.py`;
  - the readers' registry imports under `TYPE_CHECKING`;
  - a lazy `GisExtraMissing` in `citygml.py`.
- **Do not move `footprint_geometry` to another module.** T-152 and T-153 are editing the mesh modules in
  parallel. CityJSON's child needs shapely anyway.
- **The test.** A fresh interpreter (`sys.executable`, a subprocess, not `run_job`) imports the GeoJSON
  reader module and `packed.py`. Neither `scipy` nor `shapely` may then be in `sys.modules`.
- **Size first.** `run_parse` checks `st_size` against the reader's byte cap before it spawns a child. An
  oversized file is refused at once.
- **Deferred.** The import dialog parses a large file twice, once for `inspect` and once for `run`. Sharing
  one parse goes to the roadmap as a finding.

**S5. The CRS: the authority axis order where the srsName asks for it, and a warning instead of a silent
offset.**
- **The srsName forms, in both readers:**
  - `urn:ogc:def:crs:EPSG::<n>`, a versioned `urn:ogc:def:crs:EPSG:<version>:<n>`, and
    `http://www.opengis.net/def/crs/EPSG/0/<n>`;
  - a compound `urn:ogc:def:crs,crs:EPSG::<h>,crs:EPSG::<v>` takes its first EPSG code;
  - a compound EPSG code takes its horizontal part;
  - two spellings of the same code are one CRS. Two different codes are still refused ("more than one
    CRS").
- **The order, in CityGML.**
  - A URN or URI srsName means the authority order. Ask pyproj for the CRS's first axis. If that axis is
    north, south or latitude, the native order is `NE`, otherwise `EN`.
  - The legacy `EPSG:<n>` form is `EN`.
  - The user's explicit `EN` or `NE` always wins.
- **The order, in CityJSON.** It stays `EN`.
- **The area-of-use check, in both readers, only when the order is `auto`.**
  - Take the centre of the file's raw extent. Read it in the chosen order and in the swapped order, and
    transform both to longitude and latitude.
  - If the chosen order lies outside the CRS's area of use and the swapped order lies inside it, add one
    warning. The warning names the file and the CRS, and says which order to choose in the import dialog.
  - There is no automatic swap: the rule stays predictable, and the user decides.

**S6. CityGML memory stays bounded.**
- Clear every element at its end event, unless it belongs to a Building that is still open. Remove it from
  its parent, so the retained tree is the open ancestors plus the current Building.
- The S1 deadline bounds the time, so there is no separate element cap.
- **The test.** A flat file of about 2 million empty elements is read with a `tracemalloc` peak under 64 MB.

**S7. `footprint_geometry` unions valid parts first.**
- Union the parts that are valid as given with `shapely.union_all`.
- Only invalid parts go through `make_valid` and the `MAX_REPAIR_VERTICES` cap.
- T-151 A's GeoJSON and Shapefile footprints then keep adjoining parts too. Name every existing T-151 A
  test whose result changes, and why.
- **The tests:**
  - a 5-part building of about 160 vertices with shared edges gives one footprint;
  - the 10 × 10 ground-square grid gives one footprint;
  - an invalid bow-tie part is still repaired, or skipped over the cap, as before.

**S8. A malformed number skips its polygon.** A `ValueError` from `float()` in a `posList` or `pos` skips that
polygon and is counted in one warning that names the file.

**S9. The tests that are missing.**
- **The F75 property, made deterministic.** The specified 70 MB ping test is too slow and too sensitive to
  load for the suite, so it is replaced. The review measured the property itself, as recorded above.
  - **Pin the constants:** `PROCESS_PARSE_BYTES == 8 * 2**20` and `PARSE_DEADLINE_S == 120`.
  - **A GIL test.**
    - A probe holds the GIL in one C call for at least 0.5 s: a `msgspec` decode of a JSON blob the probe
      generates, sized for that.
    - Through `run_job`, the parent's asyncio ticker sees a largest gap under 0.2 s.
    - Check by mutation that the test fails when `run_job` runs the target in a thread.
    - Replace the ticker test at `tests/test_jobs.py:169` with it.
- **J7.** A child that calls `os._exit(1)` gives a `ReaderFailure` saying that it ended without a result.
- **The probes.** `child_clock` and the new probes leave `jobs.py` for a small `io/job_probes.py`. Its
  docstring says that it exists for the tests. The package-only target rule stays as it is.
- **D2.** A CityJSON document nested past `MAX_NESTING` is refused.
- **G2–G5.**
  - An L-shaped `GroundSurface`, so that the convex fallback gives a different answer;
  - a CityJSON LOD0 test;
  - LOD0 wins over `GroundSurface`, in both readers.
- **L1–L5.** Lower the T-150 limits and the 1 GiB caps with `monkeypatch` to keep the fixtures small, and pin
  their real values in a separate test:
  - the per-feature vertex limit and the totals, in both readers;
  - the byte cap, in both readers.
- **R5.** Two different srsNames in one CityGML file are refused. The same code in two spellings is accepted.
- **Index.** A negative vertex index is skipped and counted.
- **The srsName forms.**
  - Every form in S5.
  - A lat/lon CityGML file with the `EPSG::4326` URN lands within 1 cm of pyproj.
  - The legacy `EPSG:<n>` form reads `EN`.
  - A wrong-order file gets the area-of-use warning.

**Nits.**
- **D3.**
  - The unknown-`uom` warning is counted once per file, not once per building.
  - These all mean metres: `m`, `metre`, `meter`, `#m`, `urn:ogc:def:uom:UCUM::m`, `urn:adv:uom:m` and
    `urn:ogc:def:uom:EPSG::9001`.
- **D9.** A malformed `semantics.values` ignores the semantics and takes the convex fallback with its count.
  It does not skip the building.
- **D10.** An `lod` of `0`, `0.0` or `"0"` is LOD0.
- **D11.** A ground surface given by `xlink:href` gets its own message: "ground surfaces given by xlink:href
  are not resolved". The reader's docstring states the limitation.
- **The pipe.** `recv_bytes` takes `maxlength = MAX_RESULT_BYTES = 1 << 30`. A larger result is a clean
  refusal.
- **Versions.** A CityJSON version `major.minor.patch` within 1.0 to 2.0, such as `2.0.1`, is accepted.
- **Docstrings.** Re-wrap the `jobs.py` and `conftest.py` docstrings that break mid-sentence.

**Accepted as they are.**
- **D12.** The per-building cost: about 250 000 simple buildings fit in the deadline.
- **D13.** The CityJSON decode memory. A child that runs out of memory ends without a result, and J7 covers
  that message.
- **`_resolve`.** Its targets are our own constants, never user input.

## Part B fix round 1, re-review (Sonnet, 2026-12-07): PASS WITH FINDINGS, and the decisions for fix round 2

S1–S9 and the nits are met in behaviour, and every round-0 probe now gives the right result:
- the 3.3 MB triangle file is refused in 1.3 s (round 0 did not finish in 240 s);
- a hard-killed parent takes its child with it in 0.2–0.3 s, and nothing is written to stderr;
- the GeoJSON child no longer imports scipy, and starts in 1.1 s;
- the flat CityGML file peaks at 87 MB, against 273 MB.

The clearing (`del parent[:]`) is proven correct on 300 generated files, 6 190 features, with no difference
from a whole-tree read. 56 of 71 mutants are killed. Round 2 closes the test gaps and three behaviours.

1. **F4: the footprint cap counts parts, and one polygon goes up to the triangulation cap.**
   - `MAX_FOOTPRINT_INPUT_VERTICES = 1 500` skips real single-polygon buildings: 1 501, 2 000 and 2 900
     vertices were skipped by both readers, although they cost 0.015 s to union.
   - The slow case is `shapely.union_all` over many disjoint parts. It is superlinear: 6 667 slivers take 5.8 s.
   - **The new caps:**
     - one building's footprint input may hold at most `MAX_FOOTPRINT_PARTS = 700` polygons;
     - and at most `MAX_TRIANGULATE_VERTICES` (3 000) vertices, the cap the bake already applies.
     - `MAX_FOOTPRINT_INPUT_VERTICES` goes. A footprint the bake would refuse is refused at import, under one
       constant.
   - **Measure the worst case at the limits:** 700 disjoint slivers; 700 adjoining strips with 3 000 vertices in
     all; one polygon of 3 000 vertices with many holes.
     - Report `footprint_geometry` and `triangulate_footprint` for each.
     - If `footprint_geometry` exceeds 0.25 s, lower the part cap and report the value.
   - **Tests, in both readers:**
     - a single polygon of 2 900 vertices is kept;
     - 701 parts are skipped and counted, and 700 are kept;
     - the cap is pinned by its literal.
2. **F1: the missing tests.** Each one kills the named mutant.
   - **G5:** a CityGML building with both a `lod0FootPrint` and a differently shaped `GroundSurface` takes the
     LOD0 shape.
   - **X3:** the CityGML twin of the CityJSON footprint-cap test, with the cap monkeypatched small.
   - **L2g:** the CityGML running totals refuse a file whose buildings together pass the limit.
   - **X43:** `<gml:pos>`-form rings count in the vertex budget. A `pos` ring past the limit is refused by the
     limit, not skipped by the cap.
   - **X42:** a Solid with `semantics.values: [0, 1]`, so the inner `try/except _Skip` is reached.
   - **X15:** the parent closes the pipe before the result is sent. The child exits with nothing on stderr.
   - **X21:** a file in EPSG:5513, whose axes are south and west, is read in the right order.
   - **X27, X28, X29:** the area-of-use warning.
     - A point outside both orders gives no warning.
     - The NE branch names EN as the choice, and swaps the right pair.
   - **The clearing:** the reviewer's 6-building file, with bare Buildings each following `<gml:x/>`, gives
     6 features. Its generator is in the reviewer's scratch folder; copy it, and inline the file as a
     test fixture.
3. **F2: D11, the linked ground in its usual form.**
   - The message "the ground surface is given by reference" also fires when the `xlink:href` is on a
     descendant of the `GroundSurface`. That is the common CityGML 2.0 form:
     `<GroundSurface><lod2MultiSurface><MultiSurface><surfaceMember xlink:href="#poly1"/>`.
   - Add a test with that form.
4. **F3: the GIL test has margin.**
   - Raise `GIL_COUNT` until the thread mutant's largest gap is about 0.9 s. Bound the test at 0.5 s.
   - Measure 5 runs of the correct code and 5 runs of the mutant, under the current load, and report them.
   - Fix the comment.
5. **The S6 memory test** reads 300 000 elements under `tracemalloc`, with a 12 MiB bound. The reviewer measured
   4.2 MB with the clearing, and 24.9 MB without it.
6. **The S1 timing test** takes the best of 3 repetitions per shape. The property is GEOS's superlinear union,
   which a work count cannot see.
7. **N1: each Polygon is visited once per building,** however many `lod` elements nest. The test: 40 nested
   `lod` elements over one Polygon count it once.
8. **N4:** only the length refusal from `recv_bytes` says "returned a result over N bytes". Any other `OSError`
   says that the job's pipe failed.
9. **N5:** CityJSON's warnings name the file, as CityGML's do.
10. **N6 and N9:** the docstrings in the reviewer's list no longer wrap a single word onto a line of its own.
11. **N7:** the `inspect` extent is reported after the axis swap, east first. The registry comment says so.
12. **Accepted, or moved elsewhere:**
    - **N2 moves to the roadmap (F83).** A source whose transformed extent lies far from the project base
      point warns, for every context import. A world-extent CRS cannot carry an area-of-use warning, so this
      is the general guard.
    - **N3 is accepted:** the CityJSON and CityGML children import scipy through `context_mesh`.
    - **N8 is the architect's:** the ADR 0003 "Parses" line names CityGML, and its check every 10 000 events.

## Part B fix round 3: no pickle from the child (architect, 2026-12-07)

**The finding.** The Commits session raised it, and the user held the commit for it.
- `run_job` reads the child's reply with `pickle.loads` in the backend.
- The child is the process that parses the untrusted file. If a crafted file takes the child over, for example
  through a memory-safety bug in a native parser, the child can send a pickle that runs code in the backend. The
  backend holds the session token and the project.
- Giving the child no token and no network does not protect the parent from what the child sends back.

**The decision:** nothing the child sends is ever unpickled. The reply crosses the pipe in a fixed binary form,
and the parent checks it in full before it builds anything from it.

1. **The reply format** (`io/jobs.py`, with the `ParsedFile` part in `io/vector/packed.py`):
   - **The reply:** a 4-byte magic `CBJ1`, a 4-byte little-endian header length, a UTF-8 JSON header, then the
     raw data sections in the header's order.
   - **The header** is a JSON object with:
     - `state`: `ok`, `value` or `error`;
     - `text`: for `value` and `error`;
     - `type`: for `ok`, one of `parsed`, `none`, `bool`, `int`, `float`, `str` or `bytes`.
   - **A `parsed` header** carries:
     - `declared_crs`: a string or null;
     - `messages`: a list of strings;
     - `counts`: an object of non-negative integers;
     - `axis_order`: `EN` or `NE`;
     - `arrays`: one entry per `PackedRaws` field, in its declared order, with `name`, `dtype`, `shape` and
       `nbytes`;
     - `records_nbytes`.
   - **A `bytes` result** is one section. The `int`, `float`, `bool`, `str` and `none` results live in the header,
     under `value`.
   - **What the child may return:** a `ParsedFile`, or None, a bool, an int, a float, a str or bytes. Any other
     type is the child's `error` reply, "the job returned a <type>, which cannot cross the pipe". The probes in
     `job_probes.py` keep working.
2. **The parent's checks.** Any check that fails raises
   `ReaderFailure("the job for '<name>' returned a malformed result")`, without the child's bytes in the message.
   - **The frame:**
     - the magic;
     - the header length, at most 16 MiB, and within the reply;
     - the JSON: decoded with the standard library, refusing NaN and Infinity, and the top level must be an
       object.
   - **The header:** only the known keys, each of its expected type.
   - **The arrays:**
     - the names are exactly the `PackedRaws` fields, in order;
     - each dtype is the field's own: `|u1` for `geometry`, `<f8` for `coords`, `<i8` for every other array;
     - `ndim` is 1, except `coords`, which is `(v, 2)`;
     - `nbytes` equals the product of the shape times the item size;
     - the sections add up to exactly the reply's length.
   - **The arrays are built** with `np.frombuffer` on the received bytes (copy them, so no view keeps the whole
     reply alive).
   - **Then `PackedRaws`' own invariants:**
     - each offset array starts at 0, never decreases, and ends at the length of what it indexes;
     - `feature_pieces`, `feature_polygons` and `record_offsets` have n + 1 entries;
     - `geometry` codes are 0, 1 or 2;
     - `polygon_start + polygon_rings` stays within the pieces;
     - `record_offsets` stays within `records`.

     Put these in one `check_packed` function in `packed.py`. The thread path does not need it, but its tests
     run it on every `pack_raws` result, so the checks cannot drift from the packer.
3. **No `pickle` in `io/jobs.py`.**
   - Drop the import.
   - Add a test that parses `jobs.py` with `ast` and finds no `pickle`, `marshal`, `shelve` or `dill` import.
   - The parent's arguments still reach the child through multiprocessing's own pickling. That direction is the
     trusted one. Say so in the module docstring, and correct `packed.py`'s docstring, which says the result
     "is pickled through a pipe".
4. **Tests.** Each check must have one, and each test must fail without its check.
   - **A hostile reply:**
     - a pickle whose REDUCE would call `os.system`, sent as the whole reply;
     - and the same pickle placed where the header should be.

     Both raise `ReaderFailure`, and nothing runs. Use a marker file the payload would create, and assert that
     it does not exist.
   - **Each frame check:**
     - a wrong magic;
     - a header length over the reply, and over 16 MiB;
     - a non-object header;
     - NaN in the header;
     - an unknown key.
   - **Each array check:**
     - a wrong name;
     - a wrong order;
     - a wrong dtype, for example `<f8` for an offset array, or `|O`;
     - a wrong ndim;
     - an `nbytes` that does not match its shape;
     - sections short of the reply, and sections beyond it.
   - **Each invariant:**
     - an offset that does not start at 0;
     - an offset that decreases;
     - an end that does not match;
     - a geometry code of 3;
     - a polygon beyond the pieces;
     - a record offset beyond `records`.
   - **The round trip:** a reply built from a real parse decodes to a `ParsedFile` equal to the thread parse,
     array for array. Use the existing process-against-thread test, which must still pass.
   - **The tests drive the parent's decoder directly** with crafted bytes. Expose it as `decode_reply(payload,
     name)`. One test sends a crafted reply through a real child, using a probe target that writes raw bytes to
     the pipe in place of `_child`'s encoder, so the real `run_job` path is covered too.
   - **Mutations to run:**
     - each check removed in turn;
     - `copy()` dropped;
     - the NaN refusal dropped.

     Report each one restored with a matching SHA-256.
5. **The cost.** Measure the parent's decode for the existing 70 MB GeoJSON probe, `big70.geojson`, regenerated
   in your scratch, never in the repository. Compare it with `pickle.loads` before. It must stay within a few
   hundred milliseconds. Report both numbers and the event-loop stall during the import.
6. **Scope.** Only `io/jobs.py`, `io/job_probes.py`, `io/vector/packed.py` and the tests. The ADR 0003 sentence is
   the architect's. No change to the readers' output or to any protocol message.
7. **Suites:**
   - both backend suites, with and without the `mcp` extra;
   - ruff;
   - `gen_protocol_docs --check`;
   - `make_golden`, with no change.
