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
