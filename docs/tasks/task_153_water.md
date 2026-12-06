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
