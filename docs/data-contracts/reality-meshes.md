# Photogrammetric meshes: the source kind, the display tiles and their use (T-319)

[ADR 0032](../adr/0032-external-references.md). A textured triangle mesh that a photogrammetry program wrote is a source of
kind `reality_mesh`. The record is `backend/packages/model/src/coypu_model/realitymesh.py`, the readers, the tiles and the
search are `backend/packages/io-gis/src/coypu_io_gis/realitymesh/`, and the wire methods are `realitymesh.*` in
[the protocol reference](../protocol/ipc.md). The client is the addon `client/addons/coypu_realitymesh/`.

The import follows [the import framework](import-framework.md), and the tiles follow those of the
[point clouds](point-clouds.md): the same cache rules, child process, cancel and progress.

## Files

| Reader | Files | What it takes |
|---|---|---|
| `obj-mesh` | `.obj`, the `.mtl` files it names, their pictures (`map_Kd`, `.jpg` or `.png`) | vertices, picture coordinates, faces of three or more corners, colours |
| `glb-mesh` | `.glb`, version 2, with its pictures inside | triangles, strips and fans, with the nodes' transforms |

Left out: the colours of single vertices, normals (they are computed), every other map of a material, and glTF in several
files. A `.glb` that needs an extension, such as compressed geometry, is refused and says which. A mesh in several files is
several sources.

## The place

The vertices are small numbers near an origin. The first of these that applies gives the place:

1. **An offset file** beside the mesh: `<name>.txt` or `<name>.xyz` with three numbers (east, north, height), or a
   `metadata.xml` with `SRSOrigin` and its `SRS`. A `SRS` that names an EPSG code is the declared system. One that is no
   map projection (`ENU:…`, or longitude and latitude) is not used, with a warning, and the next points apply.
2. **The mesh's own coordinates**, when the middle of the mesh is more than 100 km from their origin. They are in the system
   the dialog's coordinate settings name.
3. **The insertion point and the rotation** of the import dialog, as for a model without a place.

`import.inspect` answers `place`: `how` (`offset`, `own` or `insertion`), the `point` (where the origin goes, or the middle of
a mesh with its own coordinates) and the offset file's name. Without `settings` the point is in the file's coordinates.
With them it is east, north and height in the horizontal system of the import, after the unit, the up axis, the coordinate
order and the sign rule. An insertion has a point once the settings give one. The dialog asks again at each change.

An offset and an insertion point are metres of the import's system, and the rules for coordinate tokens (order, sign of the
positive Křovák axes) apply to that point alone. The vertices are lengths from it: the linear unit scales them, and an
explicit order `NE` swaps those of a mesh with an offset file.

The up axis is Z for `.obj` and Y for `.glb`; the setting `up_axis` changes it. An `.obj` with Y up is turned as glTF is:
east is x and north is -z. With an offset file or own coordinates the axes are east, north and height, without a
rotation. The offset is added, and the coordinate system transformed, in float64.

## What a project holds

One record per file: triangles, bounds (E, N, H, float64), the pictures with their sizes in pixels, and the key of the
display tiles. The mesh stays in its own files, which the project stores or links as for every source. The `.mtl`, the
pictures and the offset file are companions: they are embedded, linked, packed and checked for changes with the mesh.

## The display tiles

They are derived data, kept per computer in `<cache>/realitymeshes/<key>/` and never in a project. The key is the SHA-256
of the content of every file, of the settings the place depends on, of both coordinate systems and of PROJ's version. A
missing or damaged folder is made again from the source's files, embedded or linked. The cache keeps 20 GB, the meshes used
longest ago leaving first.

The size and the time of the mesh and its companions are noted before they are hashed and compared after the tiles are
built. When they differ, the tiles are thrown away, so no other content can take the key. `reference.reload` of a linked
mesh deletes its tiles and makes them again, whether or not a file changed.

The tiles are a quadtree in plan. A triangle belongs to the square its middle lies in, so the finest tiles together are the
mesh, each triangle once and unchanged. A tile above others shows the same place with fewer triangles and **is drawn instead of
those below it**.

- A tile has at most 60 000 triangles, and its vertices are float32 from the tile's own float64 origin.
- In a coarse tile the vertices within one cell of a cubic grid become one of them, and triangles without an area go. The
  cells are powers of two of a metre from one origin, the same in every tile.
- `step` is the diagonal of the cell, 0 in the finest tiles. No vertex moves further, so a seam between a tile and a finer
  one is open by at most the coarser tile's step.
- Each tile has one JPEG: the pieces of the mesh's pictures that its triangles use, side by side. It has at most 2048 px a
  side in a finest tile and 1024 px in a coarse one. Pieces that do not fit are taken at a half, a quarter and so on.

Files over 8 MiB are read in a child process, which a cancel ends. 5 million triangles with a 0.36 GB `.obj` took 71 s and
1.1 GB of memory; the second import 1.7 s.

## Limits

| Refused | Key |
|---|---|
| a mesh file over 4 GB | `realitymesh.file_too_large` |
| over 20 million triangles, 60 million vertices, 4096 materials, 1000 pictures | `realitymesh.too_many_triangles`, `.too_many_vertices`, `.too_many_materials`, `.too_many_pictures` |
| a picture over 1 GB or over 16 384 px a side | `realitymesh.picture_too_large`, `.picture_pixels` |
| a material library over 16 MB | `realitymesh.library_too_large` |
| a library or a picture outside the mesh's folder | `realitymesh.path_outside` |
| a library or a picture that is not there, is no JPEG or PNG, or is damaged | `realitymesh.no_library`, `.no_picture`, `.picture_type`, `.bad_picture` |
| a count, an offset or a length the file does not hold | `realitymesh.false_count`, `.cut` |
| a triangle with a vertex that is not there | `realitymesh.bad_index`, `.bad_face` |
| a coordinate that is not a number, with its line in an `.obj` | `realitymesh.bad_numbers`, `.not_finite` |
| a `.glb` with a part in another file, or one that needs an extension | `realitymesh.outside`, `.extension` |
| an offset file without three numbers, or in another system than the import's | `realitymesh.bad_offset`, `.other_crs` |
| a `.glb` whose scene shows over 20 000 parts, or names over 50 000 nodes | `realitymesh.too_many_parts`, `.damaged` |
| a mesh, or a file beside it, that changes while it is read | `realitymesh.changed` |
| a mesh more than 50 km wide | `realitymesh.too_wide` |
| too little free disk space for the tiles | `realitymesh.no_space` |

The parts, triangles and vertices of a `.glb` are counted from what the file states for each use of a mesh, before any is
read. A picture repeated so often that no tile can hold it becomes its mean colour.

A refused file leaves no source in the project and no folder in the cache. The pictures are decoded one after another and
at most 420 MB of them are kept. One picture of 16 384 px a side needs about 1.9 GB while it is read.

## Drawing

`realitymesh.list` gives the meshes, `realitymesh.tiles` a mesh's tree (a job: it makes the tiles when they are missing) and
`realitymesh.tile` one tile with its picture. The client starts at the top and replaces the tile with the largest fault on the
screen (its `step`, or the size of its picture's pixels) by those below it, until the fault is under 1.5 pixels or the next
step would pass the budget. While tiles load, the nearest loaded tile above or below stands in, so there is no hole.

| **Mesh detail** | Triangles | Picture memory |
|---|---|---|
| Low, and always in VR | 1 million | 60 million pixels, about 0.3 GB |
| Medium | 3 million | 160 million pixels, about 0.9 GB |
| High | 8 million | 400 million pixels, about 2.1 GB |

The pictures already hold the light of the day they were taken, so the mesh is drawn mostly unlit: the scene's light changes
it a little, and the mesh throws no shadow. The source's opacity is a dither, as in the X-ray view, so the design inside
shows without sorting. The mesh is context: it cannot be selected in the view, edited or exported.

## Use

`realitymesh.pick` gives the point of the surface that a ray meets, in float64. It searches the finest tiles of the shown
meshes, not what a view has loaded. The measure tool takes the nearer of this point and the one of a scan.

## Not here yet

The mesh takes no part in the terrain, in volumes or in the checks, has no hole where the design goes, and the tilesets of
other programs are not read.
