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

Points 1 to 4 are built, point 5 (`reality_mesh`) is cut. The contract page is `docs/data-contracts/point-clouds.md`.

- **Source.** Kind `pointcloud`, with the readers `las-cloud` (LAS, LAZ) and `text-cloud` (`x y z`, `x y z i`, `x y z r g b`,
  `x y z i r g b`). It must be chosen under Import as: a LAS file without a kind is terrain, as before. One record per file
  (`coypu_model/pointclouds.py`): counts, bounds, classes, ranges, the key of the display tiles.
- **Display cache.** `<cache>/pointclouds/<SHA-256>/`, at most 20 GB. The octree is built with a sorted spool on the disk, each
  point in exactly one tile, in steps of 0.1 mm from a float64 origin.
- **Wire.** `pointcloud.list`, `.tiles` (a job), `.tile`, `.section` and `.pick`. The last two are beyond the specification: the
  section and the snap need every point, which the client does not hold.
- **Client.** The addon `coypu_pointclouds`. `PointCloudTree.choose` picks the tiles on a worker thread. Discs are 1.6 times as wide
  as the distance between points, because a scan's points are strewn, not in a grid. The colour, the size and the budget are under
  the tree of the Layers panel, not in the Settings dialog, so they are at hand; the budget is kept in the settings.
- **Cross-section.** The points are drawn over the design, with a switch and the distance in a row of their own. At the panel's size
  a pixel is about 5 cm, too coarse to compare rails, so the view now zooms with Ctrl+wheel and pans with the middle button.
- **Measure tool.** "Points of the scan" takes the scan's point under the pointer; the other snaps then leave it alone.
- **Measured** (synthetic): 20 million points in 39 to 51 s, at a peak working set of 305 MB in the reading process and 267 MB in its
  parent; the second time 1 s. 3 million points at 1280 × 800: 2.3 to 3.0 ms of GPU time and 0.8 ms of render CPU time a frame.

Not built: a point in VR's hands (the scan is drawn there, with at most 1 million points), a scan in the drawings' sections, and the
points in checks and exports.

### Repairs after the review (2026-12-26)

- **A file that changes while it is read** put its tiles under the old content's key. `tile_cache.stamps` notes path, size and
  time before the hash; `ensure_tiles` compares them before the cache takes the folder and refuses with `pointcloud.changed`.
  The rebuild on open does the same. `test_display_tile_links.py`, for both kinds and for a mesh's picture.
- **`BUILD_VERSION` is 2** for scans and meshes, so no tile made before these repairs is used for a new import.
- **Reload** of a linked scan or mesh deletes its tiles and reads it again, also when nothing changed (`tile_caches.py`).
- **Decimal commas** beside tabs or blanks were read as columns. The first 64 KB decide the form for the whole file: commas
  in every number are decimals, commas in some of them are refused (`pointcloud.decimal_comma`).
- **Preparing** runs beside the listing. A list no longer waits for tiles; a job whose cloud is gone, hidden or changed, or
  whose project was left, is cancelled without a message.
- An offset and the sign rule: a LAS file's offset is a part of its absolute coordinates, so nothing was to be mended.
