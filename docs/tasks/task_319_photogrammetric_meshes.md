# T-319: Photogrammetric meshes as sources

**Depends on** T-312 (external references), T-314 (point clouds), the mesh readers of `coypu_io_mesh`. **ADRs:** 0012, 0019, 0032.
Point 5 of T-314 was cut; this is that point with what the point clouds taught. Photogrammetry programs write a scanned street or station as one or more textured triangle meshes, some hundred megabytes large. Engineers place a design in front of them.

## Contract

1. **Source kind `reality_mesh`.** Readers for `.obj` (with its `.mtl` and pictures as companions) and `.glb`, on the import framework: the same dialog, coordinate settings, transform and storage (embedded or linked) as every source. A record per file, as `PointCloud` is: triangles, bounds (E, N, H, float64), pictures with their sizes, the key of the display tiles.
2. **Place.** In this order: an offset file beside the mesh, as photogrammetry programs write it (three numbers in a `.txt` or `.xyz` of the same name, or the `SRS` and `SRSOrigin` of a `metadata.xml`); the mesh's own coordinates when they already lie in the project's system; else an insertion point and a rotation the user gives in the import dialog. The dialog says which one it uses and shows the resulting east, north and height. Up axis: Y for `.glb`, Z for `.obj`, with a choice. All arithmetic on places is float64 in the backend.
3. **Display tiles** in this computer's cache, never in the project, made by a job in a child process like the point clouds', keyed by content and settings: the mesh cut by a quadtree in plan into tiles of at most 60 000 triangles, each vertex relative to its tile's float64 origin; coarse levels for the distance (vertices merged on a grid are enough, no new dependency), and pictures reduced to at most 2048 px per tile of the finest level, less in the coarse ones. A seam between levels may show a gap of the coarse level's grid step and no more.
4. **Wire:** `realitymesh.list`, `.tiles`, `.tile` (binary: positions, normals, texture coordinates, indices, a JPEG or PNG), after the pattern of `pointcloud.*`.
5. **Client:** an addon of its own, `coypu_realitymesh`. Tiles come and go with the camera within a budget of triangles and of picture memory; the source has an eye in the Layers panel and an opacity; the measure tool snaps to its surface; it is drawn as context, never as an item, and takes the light of the scene once (a photo has its shadows already, so it is drawn mostly unlit).
6. **Limits**, stated in the docs and refused by key: file size, triangles, pictures and their pixels, paths out of the mesh's folder in a `.mtl`, counts a file claims and does not hold, coordinates that are no numbers.

## Not in scope
Terrain or volumes from a mesh, clipping holes for the design, tilesets of other programs, checks against the mesh.

## Acceptance criteria
1. A synthetic mesh (made in the test, 200 000 triangles, two pictures) imports as `.obj` and `.glb` by each of the three ways of placing, and a named vertex lies within 1 mm of its true coordinates on the wire, 20 km from the base point.
2. Linked, changed, missing and packed as ADR 0032 says, tested on one project file.
3. A mesh of 5 million triangles becomes tiles in a process that stays under 1.5 GB, and a second open takes under 2 s.
4. Every refusal of point 6 has a test, and none leaves a source or a folder behind.
5. A picture of the sample beside a design from 10 m, 100 m and 1 km, judged by the worker; the draw calls and triangles in view are reported.
6. Manual chapters 6 and 38 (en, cs), the Czech texts, `docs/data-contracts/reality-meshes.md`, As built.
