# Junction families and solutions (T-186, ADR 0020)

A **junction family** is a parametric junction type in a definition file, schema `coypu/junction/1`. The solver
places one on evaluated tracks and returns a **junction solution**: the generated legs, the topology nodes and
the components. Everything here is pure domain code in `backend/packages/design/src/coypu_design/junctions/`:

| Module | Content |
|---|---|
| `schema.py`, `junction_1.schema.json` | the schema, registered with `coypu_params`; the JSON file is the same schema for editors and other tools |
| `family.py` | `load_family(text) -> JunctionFamily`, refusing with `FamilyError(key, args)` |
| `solve.py` | `solve(family, placement, tracks, *, turnout_family=None) -> JunctionSolution`, refusing with `JunctionInfeasible(key, args)`; `remap(placement, edit_span)` |
| `components.py` | rail lines, bearers, crossing points and noses in the main track's LRS |
| `network.py` | `apply_junctions(network, solutions) -> Network` |
| `catalogue/*.yaml` | the 13 built-in synthetic families (package data, read with `importlib.resources`) |

Both error types carry a stable message key in `.key` and its values in `.message_args`, and `args == (key,
message_args)`.

## Family files

A family is YAML text read by `coypu_params.loader.load`, so the definition-language caps apply: 1 MiB, 25,000
lines, 25,000 nodes, depth 32, and no anchors or aliases. A refusal there, or by the schema, is
`family.definition` with `(line, column, message)`.

```yaml
schema: coypu/junction/1
name: heavy_rail_turnout_r500_1in12       # 1-80 characters
description: A simple turnout ...          # optional
kind: turnout                              # see the table below
mode: heavy_rail                           # a Mode value
gauge_m: 1.435
radius_m: 500                              # R, turnouts
crossing_ratio: 12                         # n, crossing angle α = atan(1/n), turnouts
a_m: 21                                    # start to centre; a number, or "t" for the tangent length
b_m: 30                                    # centre to end; a number, or "t"
switch_length_m: 15                        # turnouts
bearer: {spacing_m: 0.6, width_m: 0.26, overhang_m: 0.5, length_step_m: 0.1, max_length_m: 6.0}
rail:
  head_width_m: 0.07
  name: vignole_rail                       # a generic name, never a standard's profile designation
  nose_offset_m: 0.1                       # crossing point to the start of the nose
  flangeway_m: 0.04                        # optional: wing rails
  check_length_m: 6.0                      # optional, with flangeway_m: check rails
curved: {min_main_radius_m: 600, min_leg_radius_m: 150}   # optional: the turnout may lie on an arc
turnout: heavy_rail_turnout_r300_1in9      # crossovers and scissors: the turnout family they use
angle: {ratio: 9, tolerance_deg: 0.5}      # diamonds and slips; or {min_deg: 30, max_deg: 90}
slip_radius_m: 190                         # slips
```

| `kind` | Needs |
|---|---|
| `turnout`, `symmetrical_turnout` | `radius_m`, `crossing_ratio`, `a_m`, `b_m`, `switch_length_m`, `bearer`, `rail` |
| `crossover`, `scissors` | `turnout` (the turnout family is passed to `solve` as `turnout_family`) |
| `diamond` | `angle`, `b_m` (half the extent along each track), `bearer`, `rail` |
| `single_slip`, `double_slip` | as `diamond`, plus `slip_radius_m` |

The tangent length is `t = R·tan(θ/2)`, where θ is the arc's turn: `α` for a turnout and `α/2` for each leg of
a symmetrical turnout.

Refusals (`FamilyError.key`, with its values):

| Key | When |
|---|---|
| `family.not_text` | the input is not text |
| `family.definition` | the caps, YAML errors, a newer major version, another definition kind, a schema violation |
| `family.unknown_kind` | `kind` is not in the table |
| `family.field_missing` | a field the kind needs is absent (`name`, `kind`) |
| `family.turnout_missing` | a crossover or scissors without `turnout` |
| `family.ratio_not_above_one` | `crossing_ratio ≤ 1` |
| `family.radius_not_positive` | `radius_m ≤ 0` or `slip_radius_m ≤ 0` |
| `family.a_below_tangent`, `family.b_below_tangent` | `a < t` or `b < t` (`value`, `t`) |
| `family.length_not_positive` | a length or width that must be positive is not |
| `family.bearer_spacing_not_positive` | `bearer.spacing_m ≤ 0` |
| `family.bearer_wider_than_spacing` | bearers would overlap |
| `family.angle_range_empty` | `min_deg > max_deg` |
| `family.legs_do_not_cross` | `b` ends the turnout before its inner rails cross (`b`, the shortest `b`) |

`JunctionFamily.source_hash` is the SHA-256 of the text, so a solution records exactly which definition built
it (`JunctionSolution.family_hash`).

## Geometry

Every quantity is in metres and radians, float64. A placement is

```python
JunctionPlacement(kind, main, station, hand="left", direction=1, second=None)
```

- `station` is an absolute station of the main track.
- `direction` (+1 or −1) says whether the junction extends towards increasing or decreasing stations.
- `hand` is the side the leg leaves to, seen in that direction. Diamonds and slips ignore it.
- `second` is the other track of a crossover, scissors, diamond or slip.

`tracks` maps a track id to its evaluated `Alignment`, to an `(alignment, design)` pair, or to an evaluation
with `.alignment`. The order of `tracks` never changes the result.

### Turnout

```
        main track, direction of travel →                         leg end E
                                                                 .
  S ─────────────── C ─────────────────────── main end           .    b·sin α
  |<---- a - t --->|<-- t -->|                                  .
  |                 \  arc R, turning α         straight at α  .
  |<------------ a ------------->|<---------- b ---------->|
                                 C = S + a·u   (the centre: both straights meet here)
```

- The leg leaves the main track tangentially at S, runs straight for `a − t`, turns through `α` on an arc of
  `R`, and runs straight to `E = C + b·(cos α, sin α)` in the track's frame (u along the travel, the second axis
  towards the hand).
- At E, the leg's heading is the main track's plus or minus `α`, and its offset from the main track is
  `b·sin α`.
- **Symmetrical turnout.** Two legs, `diverging` and `diverging_2`, one to each side. Each turns `α/2` on an
  arc of `R`, with `t = R·tan(α/4)`.
- **Curved turnout.** On a main-track arc of curvature `κm`, each leg element's curvature gains `κm`: the arc
  becomes `±1/R + κm`, and the straights become arcs of `κm`. The lengths stay the same.
  - Refused when the family has no `curved` block (`junction.curved_not_allowed`), when `1/|κm|` is below
    `min_main_radius_m` (`junction.main_radius_too_small`), or when a leg radius falls below
    `min_leg_radius_m` (`junction.leg_radius_too_small`, with the leg radius and the minimum).

### Crossover and scissors

```
  second ═══════════════════════ C2 ══════ E ═══════════════
                                 /
                         straight at α
                                /
  main   ═══ S ════ C1 ═══════/══════════════════════════════
              |<-a->|<-- d / tan α -->|
```

- On two parallel straights `d` apart, the connecting leg runs: arc R, straight at `α`, arc R. Its centres C1
  and C2 are `d / tan α` apart along the tracks, and its end E is `a` past C2.
- Refused when `d < 2·b·sin α` (`junction.tracks_too_close`, with `d` and that minimum), when the tracks are
  not parallel within 1 mm (`junction.tracks_not_parallel`), when either track is not a straight over the
  extent, or when the second track lies on the other side.
- **Scissors.** A second connecting leg, `connecting_2`, runs from the second track back to the main track over
  the same extent. The two legs cross halfway between the tracks at `2α`, at a `crossing` node.

### Diamond and slips

- The crossing point is the intersection of the two tracks nearest to `station`, solved to 1e-9 m. Either
  track may be curved for a diamond.
- The crossing angle must suit the family's `angle`: within `tolerance_deg` of `atan(1/ratio)`, or inside
  `[min_deg, max_deg]`. Otherwise `junction.angle_mismatch`, with the measured angle in degrees and the
  measured ratio `1/tan`.
- A slip needs two straights. Each slip route is an arc of `slip_radius_m` tangent to both tracks in an obtuse
  sector.
- A single slip has the route that leaves the main track in the placement's direction. A double slip has both
  routes.

Any extent must lie on one line or one arc of each track. Otherwise the solver refuses with
`junction.main_not_uniform`, giving the track and the stations where the element changes, or with
`junction.outside_track`.

## Solution

```python
JunctionSolution(legs, nodes, components, extent, warnings, family_hash)
```

| Field | Content |
|---|---|
| `legs` | `GeneratedLeg(role, design, start, end)`. `role` is `diverging`, `connecting`, `connecting_2` or `slip_route`; `design` an `AlignmentDesign` with `station_start` 0, every PI locked, and two VPIs from the height of the track at its start to the height at its end; `start` and `end` are `(track id, station)`, or `(None, leg length)` for a free end |
| `nodes` | `JunctionNode(role, kind, position, on, routes)`, below |
| `components` | `JunctionComponents`, below |
| `extent` | `(track id, lo, hi)` per track the junction occupies |
| `warnings` | `(key, args)`: `junction.reverse_cant` (leg key, the cant in mm) when a leg curves against the main track's cant; `junction.vertical_curve_in_extent` (track id, VPI station) |
| `family_hash` | the family's `source_hash` |

A leg is named in `on` and `routes` by its **key**: its role, with `_2`, `_3` and so on for a later leg of the
same role (`leg_keys`).

Nodes:

| Junction | Node roles | `kind` | Routes |
|---|---|---|---|
| turnout | `turnout` | turnout | toe→main far side, toe→leg |
| symmetrical turnout | `turnout` | turnout | toe→`diverging`, toe→`diverging_2` |
| crossover | `turnout`, `turnout_2` | turnout | as a turnout, on each track |
| scissors | `turnout` … `turnout_4`, `crossing` | turnout, crossing | the crossing: along each leg |
| diamond | `crossing` | crossing | along each track |
| single, double slip | `slip` | slip | along each track, plus 1 or 2 slip routes |

- `position` is (E, N, H).
- `on` lists the `(track id or leg key, station)` pairs where the node cuts a design.
- A route is a pair of `(track id or leg key, "before" or "after")`.

## Components

Every coordinate is `(s, y)` in the main track's LRS: `s` an absolute station, `y` the offset, left positive.

- `rails`: `RailLine(role, track, points)`, a gauge-face polyline with points at most 0.25 m apart along the
  face. Roles:
  - `stock`, `switch_blade`, `closure`, `crossing_nose`: blade, closure and nose chain with no gap;
  - `wing`, `check`: only when the family gives `flangeway_m` (and `check_length_m`);
  - `through`: plain rails, such as a diamond's tracks, the middle of a connecting leg, or
    a crossover's tracks beyond their turnouts. A track's rails cover the junction's whole extent.

  A slip route's two rails are `closure` lines.
- `bearers`: `Bearer(s, y_centre, length, width, angle_rad=0)`, perpendicular to the main track.
  - They lie at `lo + (k + ½)·spacing` in each switch-and-crossing zone: one zone per turnout, and one for a
    scissors, diamond or slip.
  - Each covers every rail of its zone at its station, plus the head width and the overhang on each side. Its
    length is rounded up to `length_step_m`.
  - Past `max_length_m` a bearer is split at the widest gap between two tracks, again until every piece
    fits. A gap inside one track's gauge, or one too narrow for two sleeper ends, is cut last (T-300).
    The pieces are rounded away from their neighbours, so they never overlap. Across a gap narrower than two
    overhangs, neighbours meet at its middle.
- `crossing_points`: the theoretical crossing points, where two gauge faces meet, solved to 1e-9 m.
- `noses`: where each nose starts, `nose_offset_m` from its crossing point along the bisector of the V.

## Network

`apply_junctions(network, solutions)` takes the network of plain tracks and the solutions keyed by junction id.

- **Nodes.** Each junction node becomes `Node("<junction>/<role>")`, with
  `Junction(kind, {"junction", "role", "routes"})`. Its routes are pairs of link ends `(link id, "start" or
  "end")`. A slip node also has `"slip_routes"`, the leg keys of its slip routes.
- **Cut links.** A cut link is replaced by pieces `<link>@<node the piece starts at>`.
- **Leg links.** Each leg that is not a slip route adds links `<junction>/<leg key>`, cut the same way at nodes
  on it. A free leg end gets the node `<junction>/<leg key>/start` or `/end`.
- **Ids.** All ids derive from the network's ids and the junction and leg ids, so a re-solve with an unchanged
  placement gives the same network. `coypu_model.topology.graph.validate` returns `[]` for every kind.
- **Symmetrical turnout.** One placed mid-track leaves the main track running on past its toe, with no route
  through it, so its node has degree 4. One placed where the main track's link ends has degree 3.

## Mapping through an edit

`remap(placement, edit_span)` moves the station by ADR 0015's rule:

- unchanged before the span;
- proportional inside it;
- shifted by `Δ` beyond it.

An edit of another track returns the placement unchanged. Solving again is the caller's job.

## Storage (T-187)

A placed junction lives in the document; the server modules are `coypu_server/junction_*.py` and the rows
`coypu_document/junction_rows.py`.

- **The junction row.** An `entity` row of kind `junction` that names its variant. Its `data` is canonical
  JSON (sorted keys, no NaN), so an undo restores it byte for byte:

  | Field | Content |
  |---|---|
  | `family_hash` | SHA-256 of the family's text |
  | `turnout_hash` | the turnout family of a crossover or a scissors, else `null` |
  | `placement` | `{kind, main, station, hand, direction, second}`; the tracks are the document's design ids, never a `Design.id` read from a derived design |
  | `status` | `ok`, or `flagged` when the last solve failed |
  | `reason` | `{key, args}` of that failure, or `null` |
  | `legs` | leg key → the id of its generated design |
  | `node_ids` | `<junction id>/<node role>` |
  | `extent` | `[[track id, lo, hi], …]` in stations |

- **Family texts.** Each family a junction uses is stored once in the `definition` table, kind `junction`, by
  the SHA-256 of its text. A project opens and solves its junctions with no catalogue installed. Placement and
  catalogue records keep their own definition kinds; the catalogue lists only those.
- **Legs.** Each leg is an `alignment_design` row of the junction's variant whose `data` holds
  `generated: {junction, role}`. A solve writes the legs by key: a kept key keeps its design id, a new key makes
  a new design, a dropped key drops its design.
- **Continuations.** A design made with `design.create {continues: {leg, end}}` starts at that leg end, within
  1 mm, and holds `continues: {leg, end, flag}`. When the leg moves, the design's first two PIs are carried by
  the end's move and turn and its first VPI by the end's rise. When it cannot follow, its `flag` is
  `design.continues_not_anchored`. Deleting the junction detaches it, with the warning
  `junction.continuation_detached`.
- **Variant copies** remap the track, leg and continuation ids to their copies.

### Regeneration

Every design command that changes designs (edits, `design.set_spacing_rule`, imports, T-178's derived tracks)
calls the propagation after it stores them, inside the same command and history entry:

- The junctions on a changed design, as `main` or `second`, are solved again at their placement mapped by
  `remap` through the main track's span.
- A success rewrites the legs that changed and keeps the junction `ok`. A failure keeps the last good legs and
  flags the junction with the solver's key.
- A moved leg carries the designs that continue from it, and regenerates the tracks derived from it. The
  junctions on those follow in turn.
- The order is topological over designs → junctions → legs → continuations and derived tracks. A cycle refuses
  the command with `junction.cycle`.

A generated leg belongs to its junction. Every edit and every deletion of it is refused with
`design.locked_by_junction {junction, design}`.

**Symmetrical turnouts.** A symmetrical turnout is accepted only with its toe at its main track's end, within
1 mm. Otherwise it is refused with `junction.symmetrical_not_at_track_end {station, track_end}`. It is solved
on the main track continued straight past its end. A turnout placed on a leg must lie beyond what the leg's
junction occupies:

- the whole leg for a crossover's connecting leg;
- for a turnout's leg, from its start to the last nose plus half the check rail.

Otherwise it is refused with `junction.inside_junction`.

### Derived network

`network.get {mode}` builds the network of a mode from the active variant's designs of that mode, which
include derived tracks and continuations. Each design is one link, `<design id>`, from `<design id>/start` to
`<design id>/end`. `apply_junctions` then adds the `ok` junctions, with their legs named by their design ids.

- Free ends within 1 mm whose outward headings are opposite within 1e-6 rad become one `connection` node.
- Any other free end becomes a `buffer_stop`.
- Two free ends within 1 m that are not joined are reported as `topology.ends_not_joined`.
- A flagged junction is left out and reported as `topology.junction_flagged`.

Positions are `(E, N, H)` in the project CRS. The network is cached per variant and mode at the document
revision.

`topology.validate` keys each sentence of `coypu_model.topology.graph.validate`
(`topology.duplicate_id`, `dangling_start`, `dangling_end`, `zero_length`, `undeclared_junction`,
`degree_mismatch`, or `topology.issue` for a sentence it does not know). It adds `topology.station_outside`
for a link whose station range leaves its design.

### Meshes

- **`junction.mesh {id}`** builds one chunk. It contains:
  - rails, each an extruded rail silhouette beside its gauge face;
  - bearers, as boxes under the rails;
  - a material index per triangle into `materials`: the rail roles, then `bearer`.

  Everything is mapped through the main track's `lrs.frames`, so the rail heads lie in its track plane, with
  cant and pivot. The blobs are:
  - `vertices_0`, `normals_0` and `uvs_0`, which are float32, tile-local and in Godot axes; `uvs_0[:, 1]` is
    the main track's station;
  - `indices_0` (`<i4`), wound clockwise;
  - `material_0` (`<u2`);
  - `seats_0` (T-290), 10 float32 for each fastening: the seat on the bearer's top under the rail's axis, tile-local;
    the unit direction across the rail; the up direction; and 1 for a fastening on both sides of the rail, 0 for one on
    the side the direction points to.

  The reply's `track` is the main track's `TrackRangeDTO` at the junction, its rail's head and foot those the junction is
  drawn with. A bearer has a seat for each running rail it lies under. A side of a rail with another rail nearer than
  two fastenings need has none, and a rail with no free side has no seat; a check rail has none of its own. A
  junction on a track without sleepers (in paving) has no bearers in the mesh; the IFC export and the quantities
  keep them.

  A flagged junction is refused with its key.
- **`alignment.track_mesh`** leaves out a design's rails inside the extents of the junctions on it. A generated
  leg leaves out its whole length. The ends of those ranges become ring stations, and each rail is swept as one
  tube per run outside them. The ballast runs through. The reply's `excluded` lists the merged ranges. The
  backend bakes no sleepers, so a client that places sleepers must skip these ranges too.
- **The chunk cache.** A chunk's cache key holds only the ranges that overlap it. Placing a junction therefore
  re-bakes only the chunks its extent touches. A range that only meets a chunk boundary does not touch that
  chunk.

## Built-in catalogue

These 13 synthetic families each open with the synthetic-example comment. They use round values and no
standard's designations.

- **Heavy rail** (1.435 m gauge):
  - `heavy_rail_turnout_r300_1in9` (`a = b = t`);
  - `heavy_rail_turnout_r500_1in12` (`b > t`);
  - `heavy_rail_turnout_r190_1in7_5` (curved);
  - `heavy_rail_symmetrical_r500_1in9`;
  - `heavy_rail_crossover_r300_1in9`;
  - `heavy_rail_scissors_r300_1in9`;
  - `heavy_rail_diamond_1in9`;
  - `heavy_rail_single_slip_1in9_r190`;
  - `heavy_rail_double_slip_1in9_r190`.
- **Tram**:
  - `tram_turnout_r50_1in5`;
  - `tram_turnout_r25_1in4_metre` (1.000 m gauge);
  - `tram_street_crossing` (30° to 90°);
  - `tram_crossover_r50`.

Real junction types belong in the user's own family files.
