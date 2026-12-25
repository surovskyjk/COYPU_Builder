# T-314: Point clouds and photogrammetric meshes in the view

**Milestone:** Phase 4, context. **Depends on:** T-131, T-141, T-192. **Beside:** T-312 (linked files). **ADRs:** 0007, 0009, 0026, 0032.
A LAS file is read today only as ground points of a terrain; a scan of a station or a photogrammetric model cannot be seen at all. Engineers check a design against exactly these.

## Contract, in this order (cut from the end)

1. **A source kind `pointcloud`** for LAS and LAZ (through `laspy`, already in the `gis` extra) and for text files of `x y z [intensity | r g b]`, imported through the same dialog with the same coordinate settings, transform and clip as every source. The import keeps every point it is given within the clip; nothing is thinned in the source.
2. **A display cache**, per computer, by the content's SHA-256 and the settings: an octree of tiles, each with a float64 origin and float32 (or quantised) positions, colour, intensity and class, written in one pass over the file with bounded memory (a file of 2 GB must not need 2 GB). It is derived data: it is never stored in a project, and is made again when missing.
   The project holds one record of the source. `pointcloud.tiles` (the tree) and `pointcloud.tile` (one tile, binary) serve it.
3. **Drawing.** The client streams the tiles the view needs within a budget of points (default 3 million, a setting; 1 million in VR), round points whose size follows the spacing, coloured by own colour, height, intensity or class, with a switch per class. Under the layer and X-ray rules of the other context, moved with the render origin.
4. **Use.** Measuring and snapping to a point, with its true float64 coordinates. In the cross-section view, the points within a chosen distance of the section (default 0.25 m) are drawn over the design.
5. **A textured mesh** (`.obj` with its material and picture, `.glb`) as a source kind `reality_mesh`: placed by an insertion point in the project's coordinates or by the offset file photogrammetry programs write beside it, cut into tiles with a coarse level, with its texture. Drawn as context, never as an item. Limits on size are stated.

## Limits

Files are read in a child process as other heavy imports are, cancellable, with progress. Any count, offset or size in a file is checked before memory is taken. Heights and coordinates of a point agree with the file's within 0.5 mm at 20 km from the base point. Do not touch how `las` serves as terrain.

## Acceptance criteria

1. A synthetic cloud of 20 million points (made by the test, slow mark) imports in under 3 min with under 700 MB of memory, and a second open uses the cache. The tree holds each point once; the counts per class equal the file's.
2. Hostile files: a false count, a false offset, NaN, a scale of 0, a cut file. Each is refused with a keyed reason.
3. Client: tiles chosen by the budget, none loaded twice, all freed when hidden; frame time with 3 million points at 1280 × 800. Captures: a synthetic scan of a platform with a track, from the orbit and in the cross-section, coloured by height and by class.
4. The contract page `docs/data-contracts/point-clouds.md` and a section in chapter 6 of the manual (en, cs).

## As built
