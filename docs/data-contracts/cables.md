# Cables: routes, cables, the connect rule, the checks and the wiring scheme (T-282)

[ADR 0031](../adr/0031-cables-and-wiring.md). The pure code is
`backend/packages/design/src/coypu_design/cables/`, the rows
`backend/packages/document/src/coypu_document/cable_rows.py`, the commands and reads
`backend/packages/server/src/coypu_server/cable_*.py`, the drawings
`backend/packages/drafting/src/coypu_drafting/views/{cables,wiring}.py` and `wiring_layout.py`. The wire methods are
in [the protocol reference](../protocol/ipc.md). The client is the addon `client/addons/coypu_cables/`.

## Route types: `coypu/cable_route/1`

A definition in the restricted YAML of [the definition language](definition-language.md), named by the SHA-256 of
its UTF-8 bytes. A project keeps the text of every type its routes name in the `definition` table, of kind
`cable_route`. The built-in types are synthetic, with round values.

| `form` | Parameters (metres, except the counts) |
|---|---|
| `trench` | `width_m`, `depth_m`, `bed_m` (the sand under the cables), `sand_cover_m` (the sand over them), `tile_m` (0: none), `tape_depth_m` (0: none), `spacing_m` (between two cables) |
| `duct` | as `trench` without tiles, with `pipes` and `pipe_diameter_m` |
| `trough` | `width_m`, `depth_m`, `wall_m`, `lid_m`, `spacing_m`; its lid is at the surface |
| `under_track` | `sleeper_depth_m` (the top of rail to the sleepers' underside), `depth_m` (from there to the top of the pipes), `pipes`, `pipe_diameter_m`, `spacing_m` |
| `aerial` | `height_m`, `pole_spacing_m`, `spacing_m` |

A piece may override any parameter. Parts that do not fit into the trench or the trough are refused
(`cable.parts_too_large`).

## Routes

An entity of kind `cable_route`: a name and its pieces, in order.

| `kind` | Members |
|---|---|
| `along` | `alignment_id`, `s_from`, `s_to` (either may be the larger: the route runs from the first to the second), `offset` (left positive) |
| `cross` | `alignment_id`, `s_from`, `y_from`, `y_to` |
| `points` | `points`: (E, N) pairs in the project's reference system |

`level` says what the depth is measured from. `track` is the plane `surface_z` metres above the top of rail (a
negative number); `ground` is the bare ground, sampled every 5 m. Without ground an `along` or a `cross` piece
takes its track level, a `points` piece the level where the pieces beside it end, and the stretch is marked
`no_ground`. A cable's line lies in the type's bed, below that surface; an `under_track` line is measured from the
top of rail.

A route's *chainage* is metres along the cables' line in space, from the first piece's start. The gap between two
pieces is a straight line that belongs to the later piece. The line has a point at least every metre along a
design, and its length along a design is summed on the design's own arc length, so a line and an arc on a grade
agree with the closed formula within 1 mm.

## Cables

An entity of kind `cable`: `route_id`, `system`, `name`, `type` (free text), `cores`, `from_id` and `to_id` (placed
objects, or empty), `from_m` and `to_m` (chainages that replace the ends' own), `slack_m`, `extra_pct`,
`current_a`.

    length = (|chainage(to) − chainage(from)| + 2 · slack_m) · (1 + extra_pct / 100)

An end's chainage is that of the route's point nearest to its object in plan; an open end is the route's end.

Systems: `power_mv`, `power_lv`, `traction_feeder`, `return`, `lighting`, `heating`, `earthing`, `signalling`,
`telecom`. This is also the order of the cables across a trench.

`cable.connect` takes a cabinet, a route, a system and either `object_ids` or a `role` on a design's range. With
`each` it adds a cable from the cabinet to each object; with `loop`, one from the cabinet to the first object, one
between each two, and one back. A pair already joined on the route by a cable of the system gets none.

An object's role comes from the IFC class of its item: `cabinet`, `chamber`, `signal`, `lamp`, `lubricator`,
`mast`, else `object`.

## Checks

`cable.list` gives them as `issues`, and in `not_checked` the limits no active rule pack has. The full check run has
them too (T-317, family `cables` in `rules-and-checks.md`), and so the check report.

| Key | When | Limit |
|---|---|---|
| `cable.shallow` | the cover over a cable or a pipe is below the limit | `cables.cover.min`, `cables.under_track_cover.min` |
| `cable.too_close` | a power and a control cable share a stretch closer than the limit | `cables.separation.min` |
| `cable.near_track` | an `along` piece lies closer to the axis than the limit | `cables.track_distance.min` |
| `cable.near_foundation` | a route passes a mast, a signal or a lamp closer than the limit; an object one of its cables ends at is left out | `cables.foundation_distance.min` |
| `cable.missing_end` | a cable has no object at an end | |
| `cable.across_structure` | a buried piece runs through a bridge's or a tunnel's range | |
| `cable.missing_track` | a piece lost its design or its stations | |

## 3D scene

`cable.scene` gives one mesh per route, kind and 512 m tile, float32 in Godot axes relative to the group's origin,
its triangles clockwise seen from outside. Kinds: `trough`, `pole` (always shown); `trench`, `pipe`, `cable`,
`cable_lines` (the Cables layer and X-ray). `cable_lines` holds pairs of points.

## Cross-section and drawings

`corridor.section` gives the parts a section cuts in `cables`, back to front: `trench`, `sand`, `tiles`, `tape`,
`pipe`, `trough`, `lid`, and each `cable` with its `system`. A piece along the design is cut at its station, a
crossing within half a metre of it.

A plan draws a line for each system of a route, on the layer `cable.<system>`, or the route's own line on
`cable.route` when it is empty, with one label for each. The systems of a route are drawn 0.8 mm apart. The viewport
kind `wiring_scheme` takes the options `systems` (a list), `row_mm` and `column_mm`; without a cable it reports
`drawing.wiring_empty`, and one too large for its frame is scaled down and reports `drawing.wiring_crowded`, then
`drawing.wiring_cut`.

## Quantities

The family `cables` (see [quantities](quantities.md)): of each piece `cable.trench.excavation`, `cable.trench.sand`
[m³], `cable.trench.tiles`, `cable.trench.tape`, `cable.pipe`, `cable.trough` [m], `cable.trough.excavation` [m³]
and `cable.pole` [count]; of each cable `cable.laid.<system>.length` [m], with its type and cores in the record's
facts. The sand is the bed's volume less the pipes'; the cables' own volume is not taken out.
