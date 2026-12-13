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
  - `through`: plain rails, such as a diamond's tracks or the middle of a connecting leg.

  A slip route's two rails are `closure` lines.
- `bearers`: `Bearer(s, y_centre, length, width, angle_rad=0)`, perpendicular to the main track.
  - They lie at `lo + (k + ½)·spacing` in each switch-and-crossing zone: one zone per turnout, and one for a
    scissors, diamond or slip.
  - Each covers every rail of its zone at its station, plus the head width and the overhang on each side. Its
    length is rounded up to `length_step_m`.
  - Past `max_length_m` a bearer is split at the widest gap between its rails, again until every piece fits.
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
