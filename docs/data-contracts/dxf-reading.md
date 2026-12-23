# DXF reading: base maps and surveys

How a DXF drawing is read into a base-map source or a survey (terrain) source (T-183, D18). The code is
`io/gis/vector/dxf.py` (the reader for both kinds, through `DxfReader`), `io/gis/terrain/dxf_survey.py` (the
survey points), and `coypu_model/basemap.py` (the base-map records). The reader is `ezdxf` (MIT licence),
imported lazily inside the reader, and is locked in `backend/uv.lock` under the `gis` extra. The import kind
decides the reading: a `basemap` import gives the lines, points and texts, and a `terrain` import gives the
survey.

## 1. Reading

- ASCII and binary DXF, R12 to R2018, are read through `ezdxf.recover`. Each repair the recovery makes is
  counted in a source warning.
- Text is decoded by the drawing's `$DWGCODEPAGE` (for example ANSI_1250), which `ezdxf` does.
- A file that starts with a DWG signature is refused with the message "This is a DWG drawing. Save it as DXF in
  your CAD application, then import the DXF." No CAD product is named.
- Entities read: LINE, LWPOLYLINE and POLYLINE (2D and 3D, with bulges); ARC, CIRCLE, ELLIPSE and SPLINE,
  flattened to a chord tolerance of 0.05 m (the `arc_tolerance_m` option, 0.001 to 1 m); POINT; TEXT, MTEXT and
  ATTRIB, read as text (anchor, string, height and rotation); INSERT and MINSERT, expanded with their full
  transform; HATCH, by its boundary paths only; DIMENSION, through its block.
- Nesting of INSERTs is capped at 16 levels. A block that refers to itself is refused, naming the block.
- Any other entity (3DFACE, MESH, 3DSOLID, IMAGE and so on) is skipped, and a warning counts the skipped entities
  by type.
- Units: `$INSUNITS` gives the scale (millimetres, centimetres, metres, inches or feet). A drawing with no known
  unit is read as metres, with a warning. The `drawing_unit_m` option overrides the scale.
- Coordinates: `x, y` are the token pair, resolved by `coypu_io_landxml.dialects.resolve_coordinates` with
  `native_order="EN"` and the `coordinate_order` option. A Křovák drawing with positive values gives `E = -x`
  and `N = -y`. `z` is the height, scaled by the units. The project CRS is the drawing's CRS, and the import
  dialog says so.
- Colour: each entity's colour is resolved (by layer, by block, ACI or true colour) to sRGB.
- Limits: the file is at most 512 MB. The result is at most 5,000,000 vertices, 2,000,000 points and 200,000
  texts. Over a limit, the import is refused naming the limit, unless the clip brings it under.
- Clipping: the `clip` option defaults to the corridor buffer the other context sources use; `none` turns it off.
  Entities wholly outside are dropped, and lines are cut at the boundary.
- Cancellation: the cancel token is checked every 10,000 entities and through the import's deadline.
- Parse cache: the inspect and the import of one file parse it once, keyed on the file's content. A base map and a
  survey keep their parse in the project as products (T-181, T-200), keyed by the file's SHA-256, so a reopen of an
  unchanged file parses nothing.
- Re-import: the key of an object is its entity handle, and the record index only when a handle is missing. A
  CAD re-export that changes one entity keeps every other key, so the change report and the GUIDs survive.

## 2. Base-map source

- Records are grouped by DXF layer: polylines (each an `(n, 3)` array, n at least 2), points (with an optional
  label from the attribute named by the `label_attribute` option) and texts.
- The height mode is a display property of the source, read when the tiles are built and never baked at import.
  The source stores the 2D geometry, the file Z and the mode. `basemap.get` drapes at tile build against the
  project's current terrain, and the tile cache is keyed by the terrain state, so an import, removal, undo or redo of
  terrain rebuilds the tiles.
  - `file` uses Z;
  - `drape` samples the terrain under each vertex. It densifies segments longer than 5 m first, so a line
    follows the ground. With no terrain yet, it lies flat at the Project Base Point's height and the warning
    "No terrain yet: the base map lies flat at the base point's height until terrain is imported." is given;
  - `flat` uses one value (`flat_height_m`).
  The default is `drape` when every Z in the file is 0, with or without terrain; otherwise it is `file`. The import
  dialog offers all three modes.
- A vertex that no terrain covers lies at the Project Base Point's height in `drape` mode, and a warning counts
  those vertices. It does not keep its file Z: a zero Z would put the line far below the ground.
- The source settings hold `hidden_layers`. `source.update` changes it, so the change is a command and can be
  undone. A hidden layer is still in the record, and `basemap.get` lists it with its `hidden` flag.

## 3. Survey as terrain

- The points are POINT entities and the insertion points of INSERTs. A block's height comes from its Z, or from
  the attribute named by the `height_attribute` option.
- The breaklines are 3D polylines, densified at 1 m along their 3D length. Their vertices join the points.
- The `layers` option limits both to some layers.
- The surface comes from the TIN builder that the LAS reader uses, with its edge limit. Breaklines are not
  enforced as constraints: they only add vertices, and a source warning says so, so a triangle may cross them.
- A file with fewer than 3 points is refused, naming the count.

## 4. Before and after the import (T-283)

- `dxf.preview` reads a drawing with the coordinate system, axis order and unit of the import form and answers its
  layers with their colours and entity counts, its extent, and a plan picture with the project's designs. The
  picture holds the 4 000 longest lines, each thinned to 40 vertices. `distance_m` is the gap between the
  drawing's box and the designs' box: a wrong coordinate system or axis order shows as kilometres. The limits of
  section 1 hold.
- `dxf.files` compares each file of the project's DXF sources with the SHA-256 its import recorded: `same`,
  `changed` or `missing`. It is `unknown` in a project opened from its file, which keeps a drawing's name and not
  its folder. A refresh is `import.run` with `reimport_of` and the source's own paths and settings.
- `dxf.placement` turns one or two picked point pairs into a move: a shift, or a shift, a turn and one scale
  (`keep_size` drops the scale, and the middles of the pairs meet). With `snap_m` a picked point goes to the
  drawing's nearest vertex. The move is `settings.placement`, four numbers `(a, b, e0, n0)` applied after the CRS
  transform: `E' = a E - b N + e0`, `N' = b E + a N + n0`. A new move follows the one the source has. An
  `import.run` with `reimport_of` and that setting makes it, so it is one undo step, and a refresh keeps it.
- Every refusal of the reader has a message key (`dxf.*`), a file that is cut off included.

## 5. A drawn line as a design (T-283)

`dxf.line_at` finds the shown base-map line nearest a point, and `design.from_line` makes it a design, one undo
step. The recogniser is `coypu_design/alignment/from_line.py`.

- Runs of vertices on one circle within 1 mm are arcs: a bulge and a flattened ARC are found again this way. The
  rest is read from left to right as the longest straight or arc whose vertices stay within `tolerance_m`.
- An arc needs four vertices and no corner sharper than 40°. An arc that turns more than 120° becomes two PIs.
- A transition is not recognised. It is read as the arcs that fit it, and `deviation_m` says how well.
- The profile runs between the line's own heights at its ends when its source shows them, else between the ground
  heights there.
