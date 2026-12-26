# Point clouds: the source kind, the display tiles and their use (T-314)

[ADR 0032](../adr/0032-external-references.md). A laser scan or a photogrammetric cloud is a source of kind
`pointcloud`. The record is `backend/packages/model/src/coypu_model/pointclouds.py`, the readers, the tiles and the
searches are `backend/packages/io-gis/src/coypu_io_gis/pointcloud/`, and the wire methods are `pointcloud.*` in
[the protocol reference](../protocol/ipc.md). The client is the addon `client/addons/coypu_pointclouds/`.

The import follows [the import framework](import-framework.md): the same dialog, coordinate settings, transform, clip
and class filter as every source. Without a chosen kind a LAS file is still read as terrain.

## Files

| Reader | Files | What it takes |
|---|---|---|
| `las-cloud` | `.las`, `.laz`, every version and point format `laspy` reads | coordinates, colour, intensity, classification |
| `text-cloud` | `.xyz`, `.txt`, `.pts`, `.asc`, `.csv` | `x y z`, `x y z i`, `x y z r g b` or `x y z i r g b`, the same in every line |

In a text file, spaces, tabs, commas or semicolons part the columns, the same in the whole file. The first lines (up to
64 KB) decide it together: with semicolons a comma is a decimal comma; beside blanks it is one when every number of every
line has it, and otherwise the file is refused, since it could be read in two ways. A line that starts with `#` or `//` is skipped, as is a first line that is a heading or a lone number of points. A colour runs to
255, to 65535 or to 1, an intensity to 65535, to 1 or from -2048 to 2047; the first block of the file decides which.

**Every point within the clip and the chosen classes is kept.** Nothing is thinned.

## What a project holds

One record per file: the number of points, the bounds (E, N, H, float64), the classes with their counts, whether
the points have a colour, the range of the intensities, and the key of the display tiles. The points stay in the source's
own file, which the project stores or links as it does for every source.

## The display tiles

They are derived data, kept per computer in `<cache>/pointclouds/<key>/` and never in a project. The key is the SHA-256
of the file's content, of every setting the points depend on, of both coordinate systems and of PROJ's version, so the same
scan in two projects is one folder. A missing or damaged folder is made again from the source's file. The cache keeps
20 GB, the clouds used longest ago leaving first.

| File | Content |
|---|---|
| `index.json` | what the cloud is: its origin (E, N, H, float64), points, bounds, classes |
| `tiles.bin` | the table of the tiles, 72 bytes each: offset, count, level, parent, spacing, own bounds, bounds with the tiles below |
| `points.bin` | the points of each tile in columns: `xyz` int32 in 0.1 mm from the origin, `r g b class` uint8, intensity uint16 |

The tiles are an octree. The first level draws one point of each occupied cell of a 128 × 128 × 128 grid over the cloud,
the next the same with cells half as large, and so on; a node with at most 40 000 points left keeps them all.

- **Each point is in exactly one tile.** A tile is drawn with those above it, and all tiles together are the file.
- A tile holds at most 65 536 points. A fuller node is several tiles; the tiles below name the first of them.
- Storing moves a point by at most 0.05 mm. On the wire a point is float32 from its tile's float64 origin, so it is within
  0.5 mm of the file's coordinates 20 km from the base point.

A file over 8 MiB is read in a child process, which a cancel ends; its progress is the job's. The points go through a
sorted spool on the disk, so the memory needed does not grow with the file: 20 million points stay under 700 MB. Any
count, offset or size a file states is checked against the file before memory is taken for it.

| Refused | Key |
|---|---|
| a count of points the file does not hold | `pointcloud.false_count` |
| a start of the points beyond the file's end | `pointcloud.bad_offset` |
| a scale of 0, below 0 or not a number | `pointcloud.bad_scale` |
| a coordinate that is not a number | `pointcloud.bad_numbers`, `pointcloud.not_finite` |
| a file cut short, or damaged | `pointcloud.cut`, `pointcloud.damaged` |
| a line that is not a point, with its number | `pointcloud.bad_line` |
| commas beside blanks that can be read in two ways, with the line | `pointcloud.decimal_comma` |
| a file that changes while it is read | `pointcloud.changed` |
| a cloud more than 200 km from end to end | `pointcloud.too_wide` |
| too little free disk space for the tiles | `pointcloud.no_space` |

## Drawing

`pointcloud.list` gives the clouds, `pointcloud.tiles` a cloud's tree (a job: it makes the tiles when they are missing) and
`pointcloud.tile` one tile. The client chooses tiles on a worker thread. It starts at the top and always takes the tile whose
points lie farthest apart on the screen, until the next would pass the budget of points or the points are 1.2 pixels apart.
The budget is 3 million points, a choice from 0.5 to 12 million in the Layers panel, and at most 1 million in VR.

A point is round and as wide as the distance to its neighbours, so a surface closes. Its colour is its own, or shows its
height, its intensity or its class. Each class is a layer, `pointcloud.<code>`, with its eye. The X-ray zone thins the
points as it fades the other context. The tiles of a hidden cloud are freed at once.

## Use

- `pointcloud.section` gives the points within `distance_m` (0.25 m by default) of a cross-section of an alignment, as
  offset (left positive), height above `datum` and the way along the track. The cross-section view draws them over the
  design. `found` says how many there are when `limit` thinned them, `pending` how many clouds have no tiles yet.
- `pointcloud.pick` gives the point a ray meets, with its coordinates in float64: of the points beside the ray, those of
  the nearest surface, and of these the one nearest to the ray. The measure tool takes that point as it is.

Both search every point of the shown clouds, not only those a view has loaded, and leave out the hidden classes.

## Not here yet

The points take no part in the terrain, in the checks or in the exports. A textured mesh is another kind of source:
[photogrammetric meshes](reality-meshes.md).
