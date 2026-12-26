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

## As built
The reference is [reality-meshes.md](../data-contracts/reality-meshes.md); this lists what the contract left open.

- **Places in the code.** `coypu_io_gis/realitymesh/` (readers, places, tiles, store, pick), the record in `coypu_model/realitymesh.py`, the views in `coypu_server/realitymesh_views.py`, the client addon `coypu_realitymesh`. The cache, the child process and the refusals that T-314 had are now `coypu_io_gis/tile_cache.py`, used by both kinds.
- **The `.glb` reader is its own.** `coypu_io_mesh` only writes `.glb`, and `coypu_io_model.gltf` reads a file whole and stops at 512 MB. The new one maps the file; the node transforms and the strips and fans still come from `coypu_io_model.gltf`.
- **Own coordinates** are recognised by size: the mesh's middle lies more than 100 km from its origin. A file cannot say which system they are in, so the dialog's coordinate settings name it.
- **Companions keep their names.** Two pictures of the same content, or one content under two names, are both kept: for `.obj` and `.glb` the project stores a companion under a digest that includes its name.
- **Tiles replace each other** (a point cloud's add up). A coarse tile's vertices are merged in cells of a power of two of a metre, the same grid in every tile, so `step` (the cell's diagonal) is the widest gap of a seam.
- **One picture per tile**, packed from the pieces its triangles use. Without this a tile would need several of the mesh's large pictures.
- **`realitymesh.pick`** is a method the contract does not list: the measure tool needs the surface itself, and a view holds coarse tiles.
- **Opacity** is a dither, so the design inside needs no sorting; at half opacity its pattern can be seen close up.
- **Mended for both kinds:** a linked file that moved with its project could not be found when the display tiles were missing while the project's reading was in the cache; and a project without a base point answered with an internal error. `source_inputs.py`, tested in `test_display_tile_links.py`.
- **Mended on the way:** the VR pointer's dot, a white ball of 1 m, stood at the render origin of the desktop view and covered a part of a far view.

| Measured | `.obj` | `.glb` |
|---|---|---|
| 5 005 448 triangles, file | 358 MB | 114 MB |
| first import | 70.7 s | 40.9 s |
| memory of the child process | 1144 MB | 1304 MB |
| second import | 1.7 s | 0.1 s |

The sample (`tools/write_mesh_sample.py`, scenario `reality_meshes_1280`, Medium detail):

| From | Mesh tiles | Mesh triangles | Draw calls in view | Triangles in view |
|---|---|---|---|---|
| 1 km | 2 | 74 472 | 8 | 102 632 |
| 100 m | 45 | 1 178 500 | 53 | 1 243 360 |
| 10 m | 24 | 522 828 | 29 | 669 766 |

Not built: colours of single vertices, glTF in several files, compressed geometry. One picture of 16 384 px a side needs 1.9 GB while it is read.

### Repairs after the review (2026-12-26)

The race of the cache, **Reload** and the cancelled preparing are described in T-314; they hold for a mesh and its companions.

- **The sign rule** applied to the sum of point and vertices turned a mesh by 180° for a positive Křovák point. It now
  applies to the point alone (`placing._origin`). An offset file's numbers are metres: the unit scales only the mesh.
- **The dialog's place follows the settings.** `import.inspect` takes `settings` and answers the place they give, so the client
  computes nothing. The insertion fields appear when a unit makes the coordinates local, and keep what was typed.
- **Small `.glb` files that repeat themselves** are refused by what they state, before anything is read: 50 000 nodes, 20 000
  parts, then the triangles and vertices of all uses. The loops look for a cancel.
- **A picture repeated thousands of times** becomes its mean colour. The refusal had an empty message.
- **Tabs** part the keywords of `.obj` and `.mtl` files.
- **`metadata.xml`** in a local system or in longitude and latitude is not used, with a warning; in another map projection
  than the import's it is refused, and the message names the system to choose.
