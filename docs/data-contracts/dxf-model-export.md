# DXF model export

`export.model_dxf` (T-283) writes the project's active variant as one DXF of release 2018 in true coordinates,
with no sheet: what a surveyor or another design office asks for. The sheet export (`drawing.export`) writes
paper drawings instead ([drawings](drawings.md)). The collector is `coypu_server/dxf_model.py`, the writer
`coypu_io_drawings/model_dxf.py`.

## 1. Coordinates

- The unit is the metre (`$INSUNITS` 6). X is the easting and Y the northing in the project's coordinate system,
  in 64 bits, with no shift.
- `dimension` is `2d` (every height is 0) or `3d` (true heights).
- Equal input and an equal `time` give equal bytes. Without `time` the file carries the moment of the export.

## 2. Entities

| Content | 2D | 3D |
|---|---|---|
| Alignments | LINE, ARC, and a LWPOLYLINE for each transition | one 3D POLYLINE |
| Stationing | a tick (LINE) and a TEXT every `stationing_m` | the same, at the track's height |
| Rails, track centre lines, junction rails | LWPOLYLINE | 3D POLYLINE |
| Corridor break lines and earthwork toes | LWPOLYLINE by point code | 3D POLYLINE |
| Structures | the outline | the outline |
| Objects | an INSERT for each object, one block for each outline | the same, at the object's height |
| Names | TEXT | TEXT |
| Contours | LWPOLYLINE at the contour's level (its elevation is 0 in 2D) | 3D POLYLINE |
| Terrain | — | 3DFACE |

- The ends of a line and of an arc are the kernel's own, so they differ from the design by rounding only. A
  sampled line keeps within `tolerance_m` of the design (0.0005 to 0.1 m), with at most 5 m between its
  vertices.
- An object's INSERT carries invisible attributes: `NAME`, `TYPE`, `STATION`, `TRACK` and `ID`.
- Rails end where the rails of a junction run, so no rail is drawn twice.

## 3. Layers

`export.model_dxf_layers` lists the keys, each with its default name in English or Czech, its colour and whether
it is on. The request's `layers` rename, recolour and switch them. A corridor's break lines add the point's code
to the name (`BREAKLINE_<code>`). The three ground layers are off until they are asked for; the triangles need
`3d`.

A name that DXF does not allow, two colours for one name, and a colour that is not `#rrggbb` are refused.

## 4. Extent and limits

- `alignment_id` with `station_from` and `station_to` limits the export to a stretch of one track; without them
  the whole variant is written. Objects outside the stretch are left out.
- The ground reaches `margin_m` beyond the tracks, at most 2 000 m. The contours are drawn from at most 1 000 000
  nodes and the triangles from 125 000. A larger area is drawn from a coarser grid, and the reply says so.
- A file holds at most 5 000 000 vertices, the limit of the DXF reader.

## 5. The reply

`written` counts the entities of each layer. `left_out` names what is not in the file and why, each with a
message key and up to 100 of the entities as `objects` (T-291): nothing is dropped in silence. The export is a job, a cancel leaves no file, and it changes nothing
in the document.
