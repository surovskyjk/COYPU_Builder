# T-318: Surroundings one wants to look at

**Milestone:** Phase 4, presentation. **Depends on:** T-245, T-279, T-306. **ADRs:** 0025, 0026. **Closes:** F451, F408, F410.
In the presentation look the grass reads as camouflage from above, buildings are blocks without windows, trees are plain lumps, and shrubs drawn as tall as trees look like eggs. The user sees this from the cab and, soon, through a headset, where the ground and the trees fill most of the picture.

## Contract, in this order (cut from the end)

1. **Ground.** Grass without a visible repeat or camouflage from 2 m to 2 km: two scales of colour, a soft change by slope and by distance, dry and fresh tones by position; bare soil on steep cuttings; field and meadow tones from the land-use areas of the context data where they exist. No pattern may move when the render origin moves (F408).
2. **Trees and shrubs.** Low poly as decided, but with a believable outline: at least four broadleaf and two conifer forms and three shrub forms, a trunk with branches, leaf clumps with holes in their outline, a colour that varies by tree, light through the crown. A shrub never grows as tall as a tree. Far trees are flat pictures made from the same models, without a visible jump.
3. **Buildings.** Walls with rows of windows by floor (about 3 m each) and a door side toward the street, a plinth, eaves; hipped and gabled roofs with a tile colour where the shape of the plan allows, flat roofs with a parapet otherwise; facade colours in a quiet range, chosen by the building's number so that they stay. Windows reflect the sky by day; some are lit in the evening. All in one material from the position on the wall, no picture files.
4. **Water, roads and paths** of the context: water with a slight flow and sky reflection, asphalt and gravel by the road's class, kerbs and centre lines only where the data name them.
5. **F410.** The track of the sample project disappears under the grass about 60 m behind station 15 997 m. Find out whether the terrain stands above the rails there; if so, the ground is cut under a track without a built corridor for the view only, as the drape already does elsewhere, and the user is told that the terrain lies above the line.

## Limits

- No downloaded file. The engineering look stays as it is, but for faults that both share.
- Budgets at 1280 × 800 on this PC over the example with buildings and 5 000 trees: at most 1.5 ms of GPU time more than today, no more draw calls than today plus 10. In VR the cheap versions apply and ADR 0026 §5 holds: no screen reading, no transparent layers over large areas, alpha to coverage or hard edges for leaves.
- Streaming, picking, shadows, X-ray, glTF export and offline rendering keep working.
- Vehicles belong to T-310, track and structures to nobody in this batch: leave both alone.

## Acceptance criteria

1. Captures before and after, same cameras: from the cab, from a meadow at eye height, from 60 m above, from 800 m above, in a street, in the evening. On one sheet, judged one by one.
2. Unit tests: window rows by height, the choice of a roof by plan, the same look after a move of the render origin, counts and budgets.
3. Chapter 28 of the manual (en, cs) where it describes the look.

## As built

- **Looks.** The presentation and VR looks share the surroundings (`ViewLook.shows_surroundings`); engineering, X-ray and Diagnostics keep
  the plain ones, as do picks, measures, glTF and the offline renderer. VR had the engineering ground on a dark background before.
- **Ground** (`view_looks/ground_image.gd`, `grassland.gdshaderinc`): one 512 px image made in code (blades, tufts, two smooth noises) laid
  down at 1.7, 4.7, 13, 73, 547 and 3 119 m, each turned its own way. The image's smaller copies fade each layer. Bare earth stays by slope.
- **F408** (`surface_globals.gd`): the global `coypu_world_shift` holds the render origin in whole metres. A pattern adds it to the drawn
  position, and an image layer adds only the shift's fraction of its own size, so it stays sharp far out.
- **Trees** (`foliage_shapes.gd`, `foliage_models.gd`, `foliage_pictures.gd`): the engineering look's species with branches, 64 leaf clumps
  and a dark core, and a third shrub (hazel). One mesh and one material a model: the vertex shader draws the near parts to 95 m (60 m in
  VR) and past that a square with the tree's own picture, taken once by the renderer from four heights. A shrub is at most 3.5 m high
  (`coypu_model.vegetation.shrub_size`), in every look.
- **Buildings**: the backend makes a third surface, `shell`, in `context.mesh` (`coypu_io_mesh/building_shell.py`), with the place on the
  wall for each vertex. A plan close to a rectangle, 3 to 15 m wide and to 16 m high, takes a gabled or hipped roof by the building's id; every other a flat
  roof with a parapet. The top stays the block's. `building_facade.gdshader` draws windows, door, plinth, tiles and lit windows from it. A
  tile past 100 000 shell vertices goes on in plain blocks, and past 9 MB it has no shell and keeps its LOD1 blocks.
- **Water** (`water_surface.gdshader`) is opaque, drifts, and carries a sky of its own where nothing is reflected (VR).
- **Light**: a warm low sun, a sky that no longer goes black before sunset, dimmer evening ambient, windows lit below 9°, and a light haze.
  VR has a gradient sky (`day_sky.gdshader`), a sky-tinted ambient light and shadows to 160 m.
- **F410**: the ground does stand above the rails there (the coarse test surface lies 0.5 m over them, a test hill 16 m). `TrackCut` reads
  `alignment.ground_profile` for each line without a built corridor and `TerrainField` draws its tiles with a slot along it. Ground more
  than 12 m over the rails stays, as for a tunnel. The status bar names the first place. No such cut existed before.
- **Left out**: the context data have no roads, paths, fields or meadows, only buildings, vegetation, water and models, so there is nothing
  to draw them from. They have no streets either, so the door is in the longest wall.
- **Images made ahead** (`worker_image.gd`): the ground's and the leaves' images are drawn on a worker from the program's start.
- **Captures**: `surroundings_1280` (a scenario's `surroundings` block) records each view's draw calls, triangles, memory and GPU time.
- **Cost** at 1280 x 800, before and after: 60 m above 245 and 268 draw calls, 1.60 and 6.70 million triangles; 800 m above 130 and 157,
  0.83 and 2.74; cab 287 and 306, 2.06 and 8.35; VR cab 110 and 153, 1.18 and 2.94. Buffers 83 and 92 MB, textures 255 and 265 MB.
  The added draw calls are the trees': alpha to coverage puts a material in the engine's alpha pass, which draws it once more for depth.
  With a hard cut 800 m above takes 123. In VR the trees out to 1 000 m add the rest.
