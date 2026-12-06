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
