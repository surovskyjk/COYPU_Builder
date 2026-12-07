# T-152 — Vegetation: canopy volumes far away, instanced trees near the track

**Milestone:** P1.M5 (context models). **Depends on:** T-150 Part A, and T-151 Part A (`context.mesh` and
`MESH_BUILDERS`). **One part.**

## Context

The user decided on 2026-12-04:
- woodland is a canopy volume at a distance, its polygon raised to a height taken from the surface model when
  there is one;
- close to the track, it becomes instanced low-poly trees;
- single trees come from points.

T-152 adds the vegetation builder behind T-151's `context.mesh`. The client draws its surfaces and instances
in T-155.

## Preconditions

- **From T-150:** the `ContextFeature`s of kind `vegetation`, with the subclasses of T-150's `osm` table
  (`wood`, `scrub`, `tree`, `tree_row`), or `""` under the `"none"` scheme.
- **From T-151:** `MeshSurface`, `InstanceSet`, `ContextMesh`, `MeshContext` (terrain stack, tile bounds,
  alignments, source settings) and `MESH_BUILDERS`; and the surface-model sampling helper, whose valid-sample
  rule T-152 reuses.
- **The alignments** of the project are in `MeshContext`. The distance from a point to the nearest
  alignment's centreline is computed in `io/` with shapely, from the alignment's dense polyline in the
  project CRS.

## Deliverables

| Path | Action |
|---|---|
| `backend/src/coypu_builder/domain/vegetation.py` | new, pure: the canopy height rule, tree placement, the seeded sizes and kinds |
| `backend/src/coypu_builder/io/mesh/vegetation.py` | new: the band split (shapely), the canopy surfaces, the instance sets; registered in `MESH_BUILDERS` |
| `backend/src/coypu_builder/domain/sources.py` | `ImportSettings.near_band_m` and `tree_spacing_m` |
| `backend/src/coypu_builder/protocol/messages.py` | the two settings fields in the settings DTO |
| `backend/tests/test_vegetation_*.py` | new, synthetic |
| `docs/protocol/ipc.md` | regenerated |

## Contract

### Constants and settings

```python
CANOPY_DEFAULT_M = {"wood": 18.0, "scrub": 3.0, "": 15.0}
TREE_DEFAULT_M = 12.0
NEAR_BAND_M = 150.0       # ImportSettings.near_band_m overrides it, 0..1000
TREE_SPACING_M = 7.0      # ImportSettings.tree_spacing_m overrides it, 3..30
ROW_SPACING_M = 8.0       # trees along a tree_row
MAX_TREES_PER_TILE = 60_000
```

### Height (`domain/vegetation.py`)

- **The canopy height of a polygon.** The surface model's height above the bare ground, sampled inside the
  polygon, with T-151's grid and valid-sample rule.
  - With enough valid samples, it is their 75th percentile, clamped to `[2, 60]` m.
  - Otherwise it is the polygon's `height` attribute (parsed with `domain.buildings.parse_length_m`).
  - Otherwise `CANOPY_DEFAULT_M` by subclass.
  - The rule used is recorded per object as `height_rule` (`surface`, `attribute` or `default`), as for
    buildings.
- **A single tree:**
  - its height is its `height` attribute, else the surface model's height at its point (one sample), else
    `TREE_DEFAULT_M`;
  - its crown radius is `0.3 × height`, clamped to `[1, 8]` m.

### The band near the track (`io/mesh/vegetation.py`)

- **The band** is the union of the buffers of every alignment's centreline by `near_band_m`, clipped to the
  tile's bounds.
- **A woodland polygon** splits into:
  - its part inside the band, filled with trees;
  - its part outside, drawn as canopy.

  Neither part extends past the polygon.
- **No alignment, or `near_band_m = 0`:** everything is canopy.

### Canopy surfaces

- **`canopy_top`** (material `canopy`): the polygon's outside-band part, thinned with T-151's `thin_rings`
  and triangulated with its helper (T-151 A, decisions of fix round 2).
  Each vertex sits at its own draped ground height plus the canopy height, so the top follows the terrain.
- **`canopy_edge`** (material `canopy_edge`): a skirt of quads along every ring of that part, from the ground to
  the canopy top. Its normals face out of the polygon.
- **One canopy object per woodland feature:** `{id, source_id, subclass, height_m, height_rule, area_m2,
  trees}`, where `trees` is the number of trees placed inside the band.

### Tree instances

- **Placement inside the band** is a deterministic jittered grid, seeded by the feature's GUID:
  - spacing `tree_spacing_m`, jitter ±40 % of it;
  - points outside the polygon are rejected.

  Re-importing an unchanged feature places the same trees.
- **Each tree:**
  - height: the canopy height × a seeded factor in `[0.8, 1.2]`;
  - crown radius as for single trees;
  - yaw: a seeded rotation;
  - base: at its draped ground height.
- **Points (`tree`):** one tree each.
- **Lines (`tree_row`):** trees every `ROW_SPACING_M` along the line, the first at half a spacing from its start.
- **The model,** one `InstanceSet` per model:
  - from `leaf_type`: `needleleaved` gives `tree_conifer`; `broadleaved`, `mixed` or absent give
    `tree_broadleaf`;
  - `scrub` gives `shrub`.
- **The transform** is a uniform scale (the height of a unit model), the yaw, and the origin at the base.
  - Tile-local, in Godot axes, float32, as a 3×4 matrix (`basis` columns, then `origin`).
  - `object_index` points at the woodland, tree or row object the tree belongs to.
- **The cap.** Above `MAX_TREES_PER_TILE`, the spacing in that tile is widened by √(placed / cap) until it
  fits, and the tile's result carries `thinned: true`.

## Invariants

- **Purity.** `domain/vegetation.py` uses numpy only (it seeds `numpy.random.default_rng`); shapely stays in
  `io/`.
- **Determinism.** Tree placement and sizes depend only on the feature's GUID, its geometry, the terrain and
  the settings. Two bakes of the same project give identical blobs.
- **The client draws, it never places** a tree.
- **No rail-only assumption.** The band uses alignments of any `Mode`.
- **Privacy.** Fixtures are synthetic and built by the tests.
- **Golden files** change only through `tools/make_golden.py`.

## Acceptance criteria

1. **Canopy height.**
   - Over a synthetic surface model 20 m above the ground, a wood gets ≈ 20 m and `surface`.
   - With no surface model, it gets 18 m and `default`.
   - Scrub gets 3 m.
   - A `height` attribute is used only when the surface gives too few valid samples.
2. **The band.**
   - A 600 m × 600 m wood crossed by a straight alignment, with `near_band_m = 150`: the canopy's area equals
     the wood minus the 300 m band within 1 %.
   - Tree positions lie within the band and inside the wood.
   - `near_band_m = 0` places no trees.
3. **Placement.**
   - The tree count is within 10 % of the band area / spacing².
   - Two bakes are bit-identical.
   - A changed GUID gives a different layout.
   - A tree row of 80 m gives 10 trees.
4. **Instances.**
   - The transforms are valid: their scale equals the tree's height, and their basis is orthogonal up to the
     scale.
   - `object_index` is in range.
   - `leaf_type` picks the model.
5. **The cap.** A tile that would exceed `MAX_TREES_PER_TILE` stays within it and reports `thinned: true`.
6. **The protocol.**
   - `context.mesh {kind: vegetation}` returns `canopy_top`, `canopy_edge` and the instance sets.
   - Its objects carry their GUIDs.
   - The two settings survive save and open, and `gen_protocol_docs --check` passes.
7. **Off the loop.** `session.ping` answers during the bake of a tile with 50 000 trees.

## Out of scope

- **The client's tree meshes, materials, wind and visibility ranges:** T-155.
- **Species, seasons and LOD impostors:** beyond Phase 1.
- **Hedges as their own class:** a `tree_row` covers them for now.

## Verification

As T-151. From `backend/`, both extras and `gis` alone, then ruff, `gen_protocol_docs --check`, and
`make_golden.py` with no change.

## Report back

- Deviations first, each with its reason.
- The files changed.
- Each acceptance criterion with its test name.
- The test counts, with and without the `mcp` extra.
- **A mutation list,** each restored with a matching SHA-256 and with the test that fails:
  - the canopy rule order;
  - the band split;
  - the seed;
  - the jitter bound;
  - the row spacing;
  - the cap;
  - the model choice.
- **Measurements:** the bake time and blob size of the largest synthetic tile.

## Decisions at launch (architect, 2026-12-06)

- **The deadline:** `check_deadline` between features, and every 1 000 trees in a placement loop.
- **Invalid woods:** an invalid polygon over `MAX_REPAIR_VERTICES` is not repaired; it counts in `skipped`
  (F79). The canopy top goes through `thin_rings` and the triangulation cap. The band split runs only on
  valid geometry.
- **No alignment:** all canopy, no trees.
- **ZABAGED woods** (T-154 A) carry a `height` from a height class and a `leaf_type`. The rule order already
  handles them.
- **The two settings** are refused out of range with `E_BAD_PARAMS`, naming the field.
- **The bake** of a 50 000-tree tile uses the existing off-loop path of `context.mesh`.

## Review (Sonnet, 2026-12-06): FAIL, and the decisions for fix round 1

The review passed purity, determinism across processes and seeds, the protocol docs and lint. It found one
blocker, seven should-fix items, and 22 survivors among 36 mutations.

**B1. The band is no longer clipped to a tile.**
- **The cause.** A feature belongs to the one tile that holds its anchor, and is baked whole there. A wood
  that runs past that tile's edge kept a band clipped to the anchor tile, so its in-band part past the edge
  became canopy.
- **The decision: anchor ownership stays for Phase 1.** A wood, a row or a river is baked whole in its anchor
  tile.
  - `_band` drops the tile intersection.
  - `_split` clips the band to the wood's own bounds (`shapely.clip_by_rect(band, *geometry.bounds)`), then
    takes the intersection and the difference. This is the reviewer's verified prototype.
- **The streaming seam goes to T-155 B.** The client measures each tile's distance to the anchor tile only,
  so a long forest anchored out of range would vanish.
  - The tile listing gains the extent of the tile's content: the union of its members' bounds.
  - The client measures to that extent.
  - That backend change and the client change are written in task_155, Part B.
- **Per-tile spanning is deferred to the roadmap (F82).** In that model a wood is split across every tile it
  touches, with per-tile culling and a per-tile tree budget.
- **The test.** A wood that spans two real tiles, built with `mesh_context(tx, ty, ...)`, gets trees across
  the whole band and no canopy inside it.

**S5. A world-anchored tree grid, which also bounds the candidates.**
- **The grid.** Cell `(i, j) = floor(E / spacing), floor(N / spacing)` in absolute projected metres.
  - The jitter, the size factor and the yaw of a cell come from an integer hash of the feature's GUID
    words, `i` and `j`. Use SHA-256 or a splitmix-style integer mix, vectorised in numpy, with no
    `default_rng` stream.
  - So moving the track keeps every tree whose cell is still in the band, and the layout is the same in any
    future per-tile bake.
- **Bounded before allocation.**
  - Count the cells of the in-band part's bounds before allocating any.
  - If that count is over the tile budget, widen the spacing first, by the √ rule, so no candidate array is
    built larger than the budget allows.
  - Build candidates in strips of rows, with `check_deadline` per strip.
- **The test.** Move the alignment 1 m: at least 90 % of the interior trees keep their position.

**S1. Alignments are part of the context fingerprint.**
- `AlignmentEntry` gains `generation: int = field(default_factory=next_generation)`.
- `_context_fingerprint` adds `tuple((id, entry.generation) for id, entry in self.alignments.items())`.
- The `context.mesh` method text says the cache also follows the alignments.
- `server/session.py` is outside Deliverables; that is accepted.
- **The test.** Bake, import an alignment, and bake again: the trees appear.

**S2. Rows are counted before they are built.** Compute the tree count from the length, cap it at the
remaining budget, then build `spacing / 2 + spacing * np.arange(count)`. Check the deadline in the row path.
- **The test.** A 1e9 m row under `tracemalloc` peaks under 50 MB.

**S3. A MultiPoint places one tree per point.** It is one object, with one instance per point.

**S4. Bound one feature's work.**
- `check_deadline` runs inside the per-polygon loops of `_canopy` and `_rings_of`.
- **A cap on canopy parts.** `MAX_CANOPY_PARTS = 1_000` polygons per wood after the band split.
  - Keep the largest by area, ties by index.
  - Count the rest in `roofless`.
- **The test.** The reviewer's 25 000-vertex comb wood bakes in under 5 s.
- The many-tiny-woods case (8 000 woods in 16.5 s) is accepted for now. T-155 C measures it with real data.

**The cap order (deviation 2): the reviewer's rule.**
- Authored trees go first: points, then rows, ordered by the distance of their anchor to the nearest
  centreline, then by GUID.
- A row is kept whole or refused whole.
- Woodland trees are widened. If the widened grid still does not fit, they are thinned by a uniform stride,
  never cut at the tail.
- `thinned` is true in any of these cases.

**`crown_m`: the transform carries the crown.**
- The basis is no longer a uniform scale.
  - The `y` column's length is the tree's height.
  - The `x` and `z` columns' lengths are its crown radius: 0.3 × height, clamped to [1, 8] m, for every
    tree, woodland and row trees included.
  - The columns stay orthogonal, with the yaw about the vertical.
- So the client's unit models are 1 m tall with a crown radius of 1 m, and the client never computes a size.
- Acceptance criterion 4 is amended to match.
- `crown_m` stays in the single-tree summary.

**No trees on the track.**
- Subtract a corridor of `TRACK_CLEARANCE_M = 6.0` on each side of every alignment's centreline from the
  in-band area before placing trees. It applies to every `Mode`.
- The canopy is outside the band, so the corridor does not touch it.
- **The test.** No tree within 6 m of the centreline.

**Heights.** The clamp `[2, 60]` m applies to every rule, so it now covers attribute heights too.

**S6. Tests for the survivors.**
- **Geometry and placement:**
  - the tile clip (00, via B1's test);
  - no tree in a hole (02);
  - the skirt top and bottom heights (20, 21);
  - the tree base at the ground (22).
- **The cap:**
  - the point and row caps and their order (07, 08);
  - the widening (09).
- **Seeds:** the yaw seeds of single, row and woodland trees (10–12).
- **The height rules:**
  - the 75th percentile, on a field with spread (15, 16);
  - the clamp against literal 2 and 60, not the constant (17, 18);
  - the valid-sample fraction (19);
  - the row height attribute (32);
  - the woodland factor in [0.8, 1.2] (33);
  - single trees: attribute before surface (35).
- **The protocol:**
  - the DTO defaults equal the domain constants (26, 27);
  - `thinned` is `True` on the wire (28).

**S7. The documentation.**
- The method text lists the summary keys of each object type:
  - a woodland: `height_m`, `height_rule`, `inputs`, `area_m2`, `trees`;
  - a single tree: `height_m`, `height_rule`, `crown_m`;
  - a row: `length_m`, `trees`.
- The text takes the cap from `MAX_TREES_PER_TILE`, formatted in, and a test ties the two.

**Shared helpers with T-153.** This round owns the move, and T-153's fix round adapts to it.
- `SurfaceAccumulator`, `feature_polygons`, `footprint_samples` and `surface_values` move from
  `io/mesh/buildings.py` into `io/mesh/context_mesh.py`, beside `MeshSurface`, `footprint_geometry` and
  `thin_rings`. Builders import them from there, never from each other.
- `solid_on_left` stays with `wall_quads` in `buildings.py`.
- One helper, `area_surface(polygons, ...) -> (shell, triangles | None)`, holds the chain `thin_rings` →
  `footprint_geometry` → `triangulate_footprint` that the canopy and T-153's water areas both repeat.
- The registry test asserts `MESH_BUILDERS[kind] is builder` per kind, with no set equality.
- **Shared test helpers.** `_star`, `Flat`, `_square` and the like go to one module, `tests/mesh_fixtures.py`.
  T-153's tests then import them from there.

**Nits.**
- The `_canopy` docstring: a canopy top that cannot be made keeps its skirt. Make the code do that.
- Replace the `π` with `pi`.

**For T-155 B, not this round:** the import dialog's fields for `near_band_m` and `tree_spacing_m`.

## Fix round 1, re-review (Sonnet, 2026-12-07): PASS WITH FINDINGS, and the decisions for fix round 2

The decisions of round 1 are met:
- B1, S2, S3 and S4;
- the cap order;
- the crown in the transform;
- the 6 m clearance;
- the height clamp;
- S7;
- the shared helpers.

What the probes show:
- A wood across the tile edge gets its trees up to E 900. Before, they stopped at E 512.
- A billion-metre row is refused at no memory cost. Before, it took 4.8 GB.
- When the track moves 1 m, 99 % of the trees stay where they were. Before, none did.

20 of the 22 first-round survivors are killed. Round 2 closes what the decisions left open.

1. **F1: only vegetation follows the alignments.**
   - S1 put the alignment generations into the shared context fingerprint. That has two effects:
     - an added alignment drops every baked mesh and the tile index. A dense buildings tile took 1.36 s to
       bake again;
     - the vegetation digest in `context.tiles` does not change, because `_index_stamp` keeps only the terrain
       revision and the base point. A client that compares digests keeps stale trees, which breaks the task_155
       contract: "the digest changes whenever the tile's mesh would".
   - **The shape** is the one the reviewer prototyped, about 25 lines:
     - `_context_fingerprint` goes back to how it was, and `AlignmentEntry.generation` stays.
     - `ProjectState.alignment_stamp()` returns `(alignment_id, generation)` for each alignment.
     - `server/context.py` has:
       - `ALIGNMENT_KINDS = {VEGETATION}`;
       - `alignment_token(stamp)`, a short sha256;
       - `listed_digest(digest, kind, token)`, which returns the digest unchanged for the other kinds and
         `sha256(digest + token)` for vegetation.
     - `handle_context_tiles` lists `listed_digest(...)`.
     - `handle_context_mesh` reads the alignments and the token together, before the cache lookup. Vegetation's
       cache key carries the token; the other kinds keep their keys.
     - Nothing changes in `ContextCache`, `TileEntry`, `build_index` or `_tile_digest`. Stale vegetation entries
       leave through the existing LRU and the byte cap.
   - **Tests:**
     - (a) List, add an alignment, list again: every vegetation digest changes, and the buildings and water
       digests are equal.
     - (b) Bake all three kinds, then add an alignment: the buildings and water builders are not called again,
       and vegetation's is.
     - (c) A rename keeps every digest.
     - (d) Replace `alignments["a"]` by a different entry under the same id: the vegetation digest changes.
2. **F2: the world-grid hash mixes its salt first.**
   - The salt is XORed into the row index, so `seeded_units(g, s, i, j) == seeded_units(g, 0, i, j ^ s)`. The
     east jitter of cell (i, j) is then the north jitter of cell (i, j ^ 3). The east and north values are
     mirror copies: the two streams share every value.
   - **The fix:** `key = word1 ^ np.uint64((salt * _GOLDEN_GAMMA) & 0xFFFF_FFFF_FFFF_FFFF)`, then
     `bits = _mix(word0 ^ _mix(a ^ _mix(b ^ key)))`.
   - Every layout changes once, which is harmless in Phase 1.
   - **The test, P2:**
     - over a 100 × 100 block of cells, the east and north values have no value in common;
     - 100 rows of one column give 100 distinct values.
3. **F3: tests for the decided behaviours.** The reviewer ran each test against the current code (it passes) and
   against its mutant (it fails).
   - **P1, the S5 test:** bake the 500 m wood with the track at N 270, and again at N 280. Every tree more than
     12 m from an edge of either band is in both sets.
     - It is a 10 m move, not 1 m: at 1 m the cell index of the bounds does not change, so the test could not
       catch N02, seeds relative to the part's bounds.
     - It runs in about 0.05 s.
   - **P3:** the same cell gives different factors and yaws in woods `"wood-a"` and `"wood-b"`. This kills R12.
   - **P4:** with a cap of 1, a far point with GUID `"a-far"` and a near point with GUID `"z-near"`, the near one
     wins. This kills N18.
   - **P5:** `TRACK_CLEARANCE_M == 6.0`, `JITTER == 0.4` and `SIZE_FACTOR_RANGE == (0.8, 1.2)` are pinned as
     literals. This kills N04 and N22.
   - **P6:** a 30 m × 5 km diagonal strip beside a diagonal track. Its grid exceeds the candidate bound, it holds
     fewer than 3 000 trees, and `thinned` is true. This kills N30.
   - **The deadline:** `check_deadline` raises on its 50th call inside the comb bake, and the timeout propagates.
     This kills N15 and N16 together.
4. **`near_band_m` below the clearance.**
   - If `near_band_m` is below the clearance, the far canopy starts inside the 6 m clearance, as a volume over
     the track.
   - The effective near band is `max(near_band_m, TRACK_CLEARANCE_M)`. T-155 B's dialog shows 6 m as the
     minimum.
   - **The test:** at `near_band_m = 4`, no canopy vertex lies within 6 m of a centreline.
5. **F4: the documentation of `thinned` and `skipped`.** The method text says:
   - `thinned` is true when the tile's candidates were widened or cut by a stride, or when an authored tree was
     refused at the cap;
   - `skipped` counts invalid woods, which have no object, and points and rows refused at the cap, whose object
     remains with `trees` 0;
   - a refused object has `height_m` 0.0 and `height_rule` "".
   Regenerate `ipc.md` with the tool.
6. **The nits:**
   - The docstring says `[0, 2*pi)` and no longer has the `π` (F5).
   - `_band`'s docstring points to `_split`, where the band is clipped per wood.
   - The clip to the wood's bounds (R00) stays, with a comment that it is only for speed: 3.5 s against 4.0 s
     for 3 000 woods.
7. **Recorded, not changed:**
   - **The candidate bound per pass is accepted.** The passes shrink geometrically: the worst real total is
     about 1.3 times one pass. Memory is bounded per pass, and the deadline is checked per chunk.
   - **F6, for T-155 C.** The union of a self-overlapping centreline is slow to buffer: 3.5–6.9 s for a 20 km
     loop. Buffer each line first, then union them.
