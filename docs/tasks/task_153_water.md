# T-153 — Water bodies: flat water surfaces and draped watercourses

**Milestone:** P1.M5 (context models). **Depends on:** T-150 Part A, and T-151 Part A (`context.mesh` and
`MESH_BUILDERS`). **One part.**

## Context

T-153 adds the water builder behind T-151's `context.mesh`. Lakes, ponds, reservoirs and river areas become
flat water surfaces at a level taken from the terrain. Rivers, streams, canals and ditches drawn as lines
become ribbons that follow the ground. The client draws them in T-155.

## Preconditions

- **From T-150:** the `ContextFeature`s of kind `water`, with the subclasses of T-150's `osm` table: the
  `water` tag's value (`lake`, `pond`, `river`, `reservoir`, …), `river`, `stream`, `canal`, `ditch`, `drain`
  or `reservoir`; or `""` under the `"none"` scheme.
- **From T-151:** `MeshSurface`, `ContextMesh`, `MeshContext`, `MESH_BUILDERS`, and the polygon triangulation
  helper.

## Deliverables

| Path | Action |
|---|---|
| `backend/src/coypu_builder/domain/water.py` | new, pure: the level rule, the default widths, the ribbon geometry |
| `backend/src/coypu_builder/io/mesh/water.py` | new: shoreline sampling and triangulation (shapely); registered in `MESH_BUILDERS` |
| `backend/tests/test_water_*.py` | new, synthetic |
| `docs/protocol/ipc.md` | regenerated, if the result shape documentation changes |

## Contract

### Water areas (polygons)

- **The level** is the 10th percentile of the bare-ground heights sampled along the polygon's exterior ring,
  every 5 m and at every vertex.
  - A DTM is usually flat or interpolated over water, and the shore is the lowest dry ground, so a low
    percentile gives the water line without the outliers of a dam or a bank.
  - The rule is recorded as `level_rule: "shore"`.
  - When fewer than 3 shore samples are draped, the level is the anchor's draped height, else 0: `level_rule`
    is `"anchor"` or `"none"`.
- **The surface** (material `water`):
  - the polygon, holes included, thinned with T-151's `thin_rings` and triangulated with its helper (T-151 A,
    decisions of fix round 2);
  - flat at the level plus `WATER_LIFT_M = 0.05`;
  - normals up.
- **The object summary:** `{id, source_id, subclass, level_y, level_rule, area_m2}`.

### Watercourses (lines)

- **The width:**
  - the `width` attribute (parsed with `domain.buildings.parse_length_m`, clamped to `[0.5, 500]` m);
  - else the default for the subclass: `river` 20, `canal` 12, `stream` 4, `ditch` 1.5, `drain` 1.5, `""` 4.
- **The ribbon** (material `watercourse`):
  - Each line part is resampled every `RIBBON_STEP_M = 5` m, keeping its vertices.
  - Each sample is offset by ± width / 2 along the 2D normal of the line. Normals are mitred at joins, with
    the mitre clamped to 3 × the half-width.
  - Each ribbon vertex sits at its own draped ground height plus `WATER_LIFT_M`.
  - Normals are the up vector, tilted by the ribbon's slope.
- **A river line inside a water area** of the same project is still drawn; the area surface covers it from
  above.
- **The object summary:** `{id, source_id, subclass, width_m, width_rule, length_m}`, with `width_rule`
  `attribute` or `default`.

### Points

Point features of kind `water` (a spring, a well) are not drawn. They count as `skipped`.

## Invariants

- **Purity.** `domain/water.py` uses numpy only; shapely stays in `io/`.
- **The client draws** what the backend baked.
- **Flat water is flat:** every vertex of one area's surface has the same y.
- **Privacy.** Fixtures are synthetic. **Golden files** change only through `tools/make_golden.py`.

## Acceptance criteria

1. **The level.** A synthetic pond whose ground falls from 210 m at its edge to a flat 200 m inside, with one
   250 m dam vertex: the level ≈ 200–201 m, the dam ignored, `level_rule: "shore"`.
2. **Holes.** A lake with an island: the surface's triangle area equals the polygon's area within 1e-6
   relative, and no triangle covers the island.
3. **A ribbon** on a 5 % slope:
   - each sample's width equals the attribute's, within 1 mm;
   - each vertex is 0.05 m above its draped ground;
   - a sharp 120° bend keeps its mitre within the clamp.
4. **Widths.** The default widths per subclass; `width = "8 m"` gives 8 m and `attribute`.
5. **Fallbacks.** An area outside the terrain gets `level_rule: "none"` and level 0. Points are skipped.
6. **The protocol.**
   - `context.mesh {kind: water}` returns `water` and `watercourse` surfaces, with GUID-bearing objects in
     `object_ranges` order.
   - Save and open give identical blobs.
   - `gen_protocol_docs --check` passes.

## Out of scope

- **The client's water shader:** T-155.
- **Flowing levels along a river's length**, banks and bathymetry: beyond Phase 1.
- **Wetlands** (`natural=wetland`): not in T-150's table.

## Verification

As T-151.

## Report back

- Deviations first, each with its reason.
- The files changed.
- Each acceptance criterion with its test name.
- The test counts, with and without the `mcp` extra.
- **A mutation list,** each restored with a matching SHA-256 and with the test that fails:
  - the percentile;
  - the lift;
  - the mitre clamp;
  - the width rule order;
  - the hole handling.
- **Measurements:** the bake time of the largest synthetic tile.

## Decisions at launch (architect, 2026-12-06)

- **The deadline:** `check_deadline` between features, and every 1 000 samples in a ribbon or shoreline loop.
- **Bounds:**
  - `MAX_SHORE_SAMPLES = 20_000` per ring;
  - `MAX_RIBBON_SAMPLES = 50_000` per line.

  Above a bound, the spacing widens to fit, keeping the vertices up to the cap. A crafted feature bakes in
  under 2 s.
- **Invalid areas:** an invalid polygon over `MAX_REPAIR_VERTICES` is not repaired; it counts in `skipped`
  (F79).
- **Mitres** at sharp joins are clamped, never skipped. A 180° reversal gives no NaN and no infinite vertex.
- **Ribbon normals** are unit length.

## Review (Sonnet, 2026-12-07): PASS WITH FINDINGS, and the decisions for fix round 1

The contract is met and all six acceptance criteria have a passing test. Purity, layering, the float32 wire,
privacy and lint are clean. The review found two defects, some test gaps (16 of 36 mutations survived) and
six nits.

**The base of this round.** T-152's fix round moves the shared mesh helpers. This round starts from the main
tree after that move:
- `SurfaceAccumulator`, `feature_polygons` and the new `area_surface` come from `io/mesh/context_mesh.py`;
- the test helpers come from `tests/mesh_fixtures.py`.

`_area` becomes `shell, triangles = area_surface(rings)`. The shore keeps sampling the raw, unthinned exterior
ring.

**S1. The width range.**
- `domain/buildings.parse_length_m` gains keyword-only `min_m: float = MIN_HEIGHT_M` and
  `max_m: float = MAX_HEIGHT_M`. Its result is in range when `min_m <= metres <= max_m`. Buildings are
  unchanged.
- `water_width` calls `parse_length_m(raw, min_m=0.0, max_m=math.inf)` and then clamps to
  `[MIN_WIDTH_M, MAX_WIDTH_M]`.
- Negative values, NaN, infinity, booleans and text still fall back to the subclass default.
- `domain/buildings.py` is outside Deliverables; that is accepted.
- **The tests:**

  | Input | Result |
  |---|---|
  | `"1 m"` | 1.0, `attribute` |
  | `"0.2"` | 0.5 |
  | `"450"` | 450 |
  | `"1e5"` | 500 |
  | `-3` | the default |
  | `"wide"` | the default |

**S2. A ribbon is cut where it leaves the terrain.**
- The ribbon's ground query returns NaN off the terrain, not the base height.
- `_course` splits each part into runs of samples whose centre and both edges are on the terrain, and
  draws only those runs. A run of fewer than 2 samples is dropped.
- **The tests:**
  - a river that leaves a terrain covering E 0 to 100 draws no vertex past it;
  - no step between consecutive samples is larger than the terrain's own slope allows;
  - a river that leaves and re-enters the terrain draws two pieces.

**The `none` level is the base height, and the shore can fall back to a surface model.**
- **The shore rule.**
  - It samples the bare ground first.
  - With fewer than `MIN_SHORE_SAMPLES` there, it samples the whole terrain stack, surface models included.
    A surface model shows water at its level, and a Copernicus-only project has no bare ground.
  - In that case the rule is still `shore`, and `inputs` records `"terrain": "surface"`.
- **Then `anchor`.**
- **Then `none`,** whose level is the project base height, as draped features use, not 0 m.
- Acceptance criterion 5 is amended to match.
- **The tests:**
  - a surface-model-only project gives `shore` with `"terrain": "surface"`;
  - an area outside every terrain gives `none` at the base height.

**S3. Tests for the survivors:**
- a 5 000-vertex lake is drawn: it goes through `thin_rings` (mutation 29);
- the off-terrain ribbon (10, 11; S2);
- `bare_ground=True` with a surface model in the stack (30);
- a MultiLineString, and `length_m` over all its parts (24, 25);
- the winding of an area at mesh level (16);
- the literals 3.0, 20 000 and 50 000, pinned once (4, 23);
- the boundaries of the shore at exactly 3 samples, and of the tile budget at exactly its limit (2, 21);
- a deadline test that uses a line and two features, so the between-features and final checks are
  exercised (8, 9);
- a lake with an island at another height: the shore uses the exterior ring only (12);
- a river anchored in one tile that runs past its edge bakes whole there, with positions beyond 512 m
  (built with `mesh_context(tx, ty, ...)`).

**Nits.**
- **N1.** The method text says what `skipped` counts for water:
  - points;
  - lines past the tile's ribbon budget;
  - areas that cannot be made into a surface.
- **N2.**
  - `ribbon_normals` guards a zero-length segment (`np.where(lengths > 0, ...)`).
  - An interior sample within 1e-6 m of the next vertex is dropped.
  - **The test:** the reviewer's crafted line gives finite normals and no warning.
- **N3.** Sum the sample counts over all parts of a line before draping, so a line that will be skipped
  costs no terrain query.
- **N4.** A ribbon tilts along its line only. That is accepted: water lies level across its flow.
- **N6.**
  - `_Course.summary` is typed.
  - `_Area` and `_Course` become dataclasses. They are builder internals, so they need not be frozen.
- **N5** (float32 overflow above 1e150 m) is shared with every builder and is not this task's.
- **Use the shared surface helper (raised in the T-152 fix round).**
  - Water's `_area` repeats the `thin_rings`, `footprint_geometry` and `triangulate_footprint` chain itself.
    T-152 moved that chain into `io/mesh/context_mesh.py` as `area_surface`.
  - Water calls `area_surface`, and its own copy is deleted.
  - The tests use `tests/mesh_fixtures.py` for their ramps and grids.

## Fix round 1, re-review (Sonnet, 2026-12-07): PASS WITH FINDINGS, and the decisions for fix round 2

Both round-0 defects are fixed:
- widths parse in their own range: "1 m" gives 1.0, and "450" gives 450;
- a river that leaves the terrain ends at its edge, with no vertex past it and no step.

The shore chain, the `none` level, S3, N2, N3, N6 and `area_surface` are met. 26 of 36 mutants are killed.
Round 2 fixes one wrong label, closes the test gaps and settles two design points.

1. **F1: `inputs.terrain` says what gave the level.**
   - Today `surface` is set whenever fewer than 3 bare samples are found. So a lake off every terrain, or in a
     project with no surface model at all, is labelled `surface`.
   - **The fix:**
     - the whole-stack pass runs only when `any(stack.surface_model)`, which also saves a query per lake in a
       DTM-only project;
     - `surface` is set only when that pass gave the `shore` or the `anchor`;
     - a `none` lake has `inputs == {}`, as a building on its `default` rule has.
   - The anchor is queried only when it is needed, from the stack of the pass that needs it. The reviewer found
     the separate "same terrain" step vacuous: mutant #11 is equivalent.
   - **Tests:**
     - a DTM-only project with one bare shore sample gives `anchor` with `bare`;
     - a lake off every terrain gives `none` with `{}`;
     - **F3:** a surface-only project whose anchor lies on the surface model gives `anchor` at 207. This kills #10.
2. **D1: a project with no terrain at all draws its rivers flat.**
   - When the stack holds no terrain, a water line is drawn at the base height, as a `none` lake is. The world is
     flat, and buildings and other draped features already use the base height there.
   - Over a real terrain, the cut at its edge stands (S2).
   - **The test:** with an empty stack, the river is one object at the base height, and the lake is `none`.
3. **F2 and F4: tests for the cut ribbon and the boundaries.** The reviewer checked each against the code and its
   mutant.
   - A river at N 48, 6 m wide, on terrain up to N 50, is skipped: its edge is off the terrain. This kills #2.
   - A river leaving at E 100 reaches E 100: `max == 100.0`, not merely `<= 100`. This kills #4.
   - A run of one sample is dropped, and a run of two is drawn. Take the reviewer's test as written. This kills
     #5 and #6.
   - A direct `ribbon_normals` call with a repeated centre point stays finite with no warning, under
     `warnings.simplefilter("error")`. This kills #13.
   - Exactly 3 bare shore samples, with a surface model below, give `bare` and `shore`. This kills #28.
4. **Save and open covers a river again.** `test_save_and_open_give_the_same_water_objects_and_blobs` imports the
   terrain scene before the water. It asserts one river object with `width_m`, and compares the river's blobs
   after the open.
5. **F5: the method text** lists "water lines with no stretch on the terrain" among the `skipped` reasons.
   Regenerate `ipc.md` with the tool.
6. **N1: many-part lines are bounded.** A crafted line of 20 000 two-vertex parts bakes in 9.5 s.
   - All the parts of one feature are sampled in one terrain query.
   - `_course` checks the deadline in its parts loop.
   - One feature may hold at most `MAX_LINE_PARTS = 1_000` parts. A feature over that is skipped and counted.
   - **The test:** the 20 000-part line is skipped in under 2 s, and the limit is pinned by its literal.
7. **Accepted:**
   - **D2:** a cut ribbon stops up to about half its width before a terrain edge it crosses at an angle. That
     follows from "centre and both edges on the terrain".
   - **N2:** the width "0" gives 0.5 `attribute`.
   - **#3 and #31** are equivalent mutants.
