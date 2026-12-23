# T-277 — Better trees and surfaces: low-poly species, and ballast, grass, asphalt and concrete that read as such (client)

**Milestone:** Phase 4, presentation. **Depends on:** T-234, T-250. **ADRs:** 0025 (looks), 0026.
**Estimate:** medium, M.

## Context

The vegetation layer draws one ellipsoid tree, one cone and one shrub, all the same green. The Presentation look's
materials are one value noise with a colour each. Both can look much better at the same cost.

## Contract

1. **Species, still low poly.** Each of the backend's models (`tree_broadleaf`, `tree_conifer`, `shrub`) draws one of
   several unit meshes, chosen by a hash of the instance's position, so a tree keeps its shape between runs:
   - broadleaf: a round lime, a spreading oak, an ovate maple, a slender birch with a pale trunk, a columnar poplar;
   - conifer: a tiered spruce with three to five skirts, a pine with a bare trunk and a flat crown, a slim fir;
   - shrub: two irregular bushes.

   Crowns are clusters of faceted lumps with a slightly irregular outline, not ellipsoids; trunks taper and branch once
   where it shows. At most 220 triangles each near, 60 beyond about 120 m, and a cross of two planes or 24 triangles beyond
   500 m. The unit frame stays (1 m tall, 1 m crown), so the transforms the backend sends keep their meaning.
2. **Colour.** Per-instance variation of hue and brightness (by the same hash, through the vertex colour or
   `INSTANCE_CUSTOM`), darker at the crown's base, lighter on top; a slight season setting only if it costs nothing.
   A gentle wind sway in the vertex shader in the Presentation look, off with reduced motion, in VR and in captures.
3. **Surfaces.** The Presentation look's families get patterns of their own in the shader, from world position, with
   no texture file: ballast as stones (cellular noise with a normal perturbation and per-stone tone), grass with blades'
   directional variation and patches, asphalt with aggregate and wear, concrete with faint panel joints and stains, gravel,
   timber grain, water as it is. Each fades to its mean colour with distance, so nothing shimmers. The Engineering look
   stays flat except the ballast's tone.
4. **Terrain.** Where no imagery is draped, the ground in the Presentation look varies by slope (grass on flats, earth on
   steep faces) with the same patterns.
5. **Cost.** No more draw calls than one per species, level and tile already implies; measure the frame time of the
   `presentation` capture scene before and after, and keep the GPU time within 15 % of the present one.

## Deliverables

`scene/context/tree_models.gd` and the vegetation's materials, `view_looks/*`, `io-render`'s tables only if a family is
added, tests, a picture in the presentation chapter.

## Acceptance criteria

1. Triangle limits, outward faces, unit bounds and determinism of the choice are tested; the glTF export's
   vegetation rule is unchanged.
2. The existing look, context and streaming tests pass.
3. A capture `vegetation_surfaces_1280`: a wood edge near and far, single trees near a track, the ballast close up,
   a street. Compare with the same views on the base and say honestly what improved.

## Out of scope

Image textures (T-278); new vegetation from the backend.

## As built

- **Trees.** `scene/context/tree_species.gd` shapes 8 broadleaf, 6 conifer and 2 shrub variants, each in three levels:
  142 to 219 triangles near, 46 to 54 from 120 m, 20 to 23 from 500 m. A `MultiMesh` draws one mesh, so the variants of
  a model share one: the tree shader reads each vertex's place, normal and colour from a small texture, in the rows of the
  instance's variant. The conifers have two forms in the mesh (skirts and pines), and the form a tree has not is drawn
  as empty triangles, so a conifer near costs 380 triangles of vertex work.
- The variant and the tone are a hash of the tree's place in its tile, in `INSTANCE_CUSTOM` b and a. A pick tests the
  variant's own proxy.
- The levels are the surface's detail levels. `ContextTile.update_levels` picks one for each 256 m cell node by its
  `lod_bias`, from the distance of the cell's nearest tree, every sixth frame. No node or draw call is added.
- **Wind.** `ViewLook.sways`: the presentation look alone, not in a capture run, not while an output holds the view
  (`ViewLook.hold_still`, from `RealtimeStill`), not when the system asks for less motion. The app has no setting of its
  own for that. No season: it was not free.
- **Surfaces.** `view_looks/surface_patterns.gdshaderinc` holds the patterns; the family shader and both terrain shaders
  include it. Each layer fades by the pixel's footprint. The names `canopy`, `foliage`, `shrub`, `building_roof` and
  `building_wall` have a pattern of their own within their family (`PresentationMaterials.PARTS`), so the table shared
  with the offline render is unchanged.
- **The design's surfaces.** Before this task only the context had the families; the track, roads, corridor, junctions,
  structures and items kept plain materials. `view_looks/presentation_surfaces.gd` swaps a mesh's materials for
  patterned twins, known by `resource_name`, and gives them back when the look changes. A stale corridor, a see-through
  surface and the sleepers (a shader of their own) keep theirs.
- **Terrain.** Grass up to about 1:1.4, bare earth from about 1:1, with a ragged edge between. A tile's skirt, which hangs
  with the normals of its edge, is earth too.
- **Cost.** The same cab ride through the woods, base and new twice each: GPU time p50 1.90 and 1.91 ms before, 1.87 and
  1.90 after; p95 2.44 and 2.42 before, 2.18 and 2.17 after. The still views draw the same number of calls within three and
  less than half of the triangles where there are woods.
- **Capture.** `vegetation_surfaces_1280`. Its project has no road, so its buildings stand for the street.
- **Left out.** The engineering look's ballast keeps its flat colour. The library's `tree_simple` item is unchanged.
- **Known limits.** The patterns lie in render space, so a move of the render origin (every 1024 m of a ride) shifts
  them, as the old noise did. The rail's worn band is found by the face's slope.
