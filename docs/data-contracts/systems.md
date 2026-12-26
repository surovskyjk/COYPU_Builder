# Systems by rule: layout rules and rule generators (T-197, ADR 0022 §5)

A **layout rule** places the objects of a system (catenary, platforms, trolleybus wires, signals, level
crossings, posts and signs) from a few user inputs, the designs it runs along, and the limits of the active rule pack. It
is a definition file, schema `coypu/layout/1`. A **rule generator** is a T-191 generator whose spec names a
rule: it runs the rule, and matches the run's slots to its objects by key, so the objects keep their GUIDs
and overrides as the inputs change.

The rule engine is pure domain code in `backend/packages/design/src/coypu_design/systems/`:

| Module | Content |
|---|---|
| `layout.py` | `load_layout(text, *, source) -> Layout`, refusing with `RuleError(key, ...)`; the schema and the kinds |
| `engine.py` | `run_rule(rule, inputs) -> RuleRun`; `RuleSpec`, `TrackRange`, `RuleInputs`, `ObjectSpec`, `NotPlaced` |
| `wires.py` | the span march, the stagger, the supports and each span's sag-free chord (catenary and trolleybus) |
| `catenary.py`, `platform.py`, `trolleybus.py`, `crossings.py`, `signals.py`, `posts.py`, `signs.py` | one module per kind |
| `speeds.py` | `speed_profile(pack, mode, alignment, line_speed_kmh)`: what a signs rule's speed boards show (T-287) |
| `catalogue/*.yaml` | one example rule per kind (package data, read with `importlib.resources`) |

`RuleError` carries a stable message key in `.key` and its values in `.args_map`. The server
(`coypu_server/rule_generators.py`) turns it into a refusal with the same key.

## Layout files

A rule is YAML text read by `coypu_params.loader.load`, so the definition-language caps apply: 1 MiB, 25,000
lines, 25,000 nodes, depth 32, and no anchors or aliases.

```yaml
schema: coypu/layout/1
name: example_catenary              # 1-80 characters
description: Masts along a track ...  # optional
kind: catenary                      # catenary, platform, trolleybus, signals, crossing, posts, platform_furniture or signs
mode: heavy_rail                    # the mode whose active pack the rule reads
parameters:                         # each one the kind declares, a length with its unit
  mast_offset: 3 m
  contact_height: 5.5 m
places:                             # role -> the item or assembly it places, by name or SHA-256
  mast: catenary_mast_assembly
  wire: contact_wire
limits:                             # the pack limits it reads; each must be one the kind reads
  - catenary.stagger_m
  - catenary.max_offset_m
  - catenary.max_span_m
  - catenary.min_span_m
licence: CC0-1.0
attribution: COYPU Builder project
```

| Kind | Modes | Roles | Parameters | Limits |
|---|---|---|---|---|
| `catenary` | rail | `mast`, `wire`; optional `portal`, `messenger` | `mast_offset`, `contact_height`; optional `system_height`, `ground_drop` | the four `catenary.*` |
| `platform` | rail | `section` | `width`; optional `edge_offset`, `height_above_rail` | `platform.edge_offset_m`, `platform.height_above_rail_m` |
| `trolleybus` | road | `pole`, `wire` | `wire_spacing_m`, `pole_offset`, `contact_height` | the four `catenary.*` |
| `signals` | rail | `signal` | `offset` | `signals.approach_distance_m`, or its type's (below) |
| `crossing` | rail | `deck`, `barrier`; with `protection`, the roles below | `road_width`, `barrier_offset`; with `protection`, the lengths and times below | `crossing.barrier_distance_m` |
| `signs` (T-287) | rail | optional `speed`, `warning`, `gradient`, `station_name` | `offset`, `warning_distance`; optional `speed_step`, `warning_drop` (speeds), `shortest_section`, `name_inset`, `gradient_from` (a plain number) | `cant_deficiency.max` |
| `posts` (T-261) | all | `kilometre`; optional `hectometre` | `offset`; optional `kilometre_every`, `hectometre_every` | none |

| `platform_furniture` (T-286) | rail | optional `shelter`, `light`, `clock`, `display`, `bench`, `bin` (one at least) | `edge_clearance`, `end_margin`; optional `<role>_every`, `<role>_offset` | none |

T-261: an optional role may be named in `places` or left out, and an optional parameter may be declared in
the file or left out; a generator may set an optional parameter either way. A signals rule may name
`signal_type: main` or `signal_type: shunting`: it then lists and reads `signals.<type>.approach_distance_m`
in place of the untyped limit, and any other kind that names a type is refused with `rule.signal_type`.

Rail modes are `heavy_rail` and `light_rail_tram`; road modes are `trolleybus` and `road_service`. A
parameter missing from the file is refused; the values in the file are the defaults a generator overrides.
Every kind is available (`rule.list` sends `available: true`). A kind this build knew but did not run would
load, list with `available: false`, and be refused with `rule.not_available {kind}`.

Refusals, each with its line and column where there is one:

| Key | When |
|---|---|
| `rule.too_large` | the text is over 1 MiB |
| `rule.definition` | not YAML, an anchor or alias, an unknown key, a missing field, a schema violation |
| `rule.wrong_kind` | the schema line declares another definition kind |
| `rule.unknown_kind` | `kind` is not one of the kinds above |
| `rule.mode` | the kind does not serve `mode` |
| `rule.unit` | a parameter is not a length (or, for a signs rule's two speeds, not a speed), or has no unit |
| `rule.parameter` | a parameter the kind does not declare, one missing, or a negative value |
| `rule.role` | a role the kind does not place, or one missing |
| `rule.unknown_limit` | a limit no rule pack holds, or one the kind does not read |
| `rule.signal_type` | a rule of another kind than `signals` names a `signal_type` (T-261) |
| `rule.texts` | a rule of another kind than `signs` names its `texts` (T-287) |

## Runs

`run_rule(rule, inputs)` reads `RuleInputs(spec, alignments, modes, limits, parameters, network=None)`:

- `spec`: `RuleSpec(rule, tracks, side, road, offsets, avoid)`. `tracks` are `TrackRange(design, s_from,
  s_to)` in absolute stations; `side` is 1 (left) or −1 (right); `road` is the road design of a crossing.
  T-261: `offsets` are `OffsetRange(design, s_from, s_to, offset)`, a support offset per station range, and
  `avoid` moves a support off the obstacles on its track (both below).
- `alignments` and `modes`: each design the spec names, evaluated, and its mode.
- `limits`: the active pack's value of each limit the rule reads, at the pack's top speed band, or `None`.
- `parameters`: the rule's parameters, with the generator's values over the file's.
- T-261: `role_parameters`, the parameters each placed definition declares by role (a value is passed to a
  definition only when it declares it; with no `role_parameters` none is passed, as before), and `obstacles`,
  `Obstacle(design, s_from, s_to, y_from, y_to, name)`: the platforms placed on the rule's tracks.
- T-286: `platforms`, a `PlatformRange(design, side, s_from, s_to, edge, height, width)` per platform a rule
  placed on the spec's designs, and `shapes`, the `RoleShape` of what each role places (its reach along x and
  y, and that of its lowest 2.6 m). Only a platform-furniture rule is given them.

It returns `RuleRun(slots, not_placed, moved)`: `ObjectSpec(role, ref, placement, parameters, text)` by slot
key, the slots it could not place, each `NotPlaced(slot, key, message, args)`, and the supports `avoid` moved,
each a `NotPlaced` with `rule.mast_moved {design, from, to}`. A run is deterministic. Refusals:

| Key | When |
|---|---|
| `rule.limit_missing {name, mode}` | the active pack lacks a limit the rule reads (there is never a default) |
| `rule.limits_inconsistent` | `max_offset ≤ stagger`, or not `0 < min_span ≤ max_span` |
| `rule.range_too_short {length, limit}` | a range shorter than `min_span` |
| `rule.span_below_min` | a curve allows no span of `min_span` |
| `rule.station_range` | a range outside its design, or `s_from ≥ s_to` |
| `rule.mode` | a track or road of the wrong mode |
| `rule.inputs` | no track, a bad side, two platform ranges on one design, a crossing without a road |
| `rule.no_intersection` | the road never crosses the rail's range, or runs parallel to it |
| `rule.not_available {kind}` | a kind this build does not run (none now) |
| `rule.mast_blocked {station}` | `avoid` finds no free place for a support (T-261) |
| `rule.platform_missing {design}` | no platform by rule lies on the furniture's side within its range (T-286) |
| `rule.sign_no_speed {design}` | a design has no line speed, and the pack no speed band (T-287) |
| `rule.sign_parameter {role, parameter}` | the item of a role lacks the text parameter the rule names (T-287) |

Slot keys are semantic, never positional across kinds:

| Kind | Slot keys |
|---|---|
| catenary | `mast@<design>:<k>`, `wire@<design>:<k>` and `messenger@<design>:<k>` (the span from mast k) |
| trolleybus | `pole@<design>:<k>`, `wire@<design>:<k>:left`, `wire@<design>:<k>:right` |
| platform | `platform@<design>` |
| crossing | `deck@<rail>+<road>`, `barrier@<rail>+<road>:before`, `barrier@<rail>+<road>:after` |
| signals | `signal@<node>:<k>` (`k` the route's index in the node's routes) |
| catenary portal (T-261) | `portal@<first>:<k>`, `wire@<first>:<k>`, `wire@<second>:<k>` |
| posts (T-261) | `kilometre@<design>:<m>`, `hectometre@<design>:<m>` (`m` the station in whole metres) |
| signs (T-287) | `speed@<design>:<up\|down>:<k>`, `warning@…:<k>` (of the board it announces), `gradient@…:<k>`, `station_name@<design>:<k>:<start\|end>` |

| platform furniture (T-286) | `<role>@<design>:<k>` (`k` along the platform) |

`k` counts along each design, over its ranges in station order, so a new mast renumbers only those after it.

### Catenary and trolleybus wires

The span at a support is the largest `L` that meets both `L ≤ max_span` and, with R the smallest radius met
over `[s, s + L]`, `L ≤ sqrt(8·R·(max_offset − stagger))`: the versine `L²/(8R)` and the stagger share the
offset budget. It is the fixed point of `L = bound(s, L)`, iterated from `max_span` until it changes by at most
1e-9, bisected when the iteration swings across a jump of the curvature. The curvature window is exact per
element: constant on a straight or an arc, the larger end on a transition.

The march starts at `s_from`. The last span is cut at `s_to`; if it is under `min_span`, the last two spans
are split evenly (or the last is set to `min_span` when the split would break the bound).

Stagger alternates ±`stagger` at successive supports on a straight; on a curve it lies to the outside.
The stagger and the contact height are measured in the canted track plane, where the vehicle's collector is
(T-309): in cant the support's point leans with the track, `systems/wires.py: leaned`. The mast or pole stands plumb. A
wire is one object per span, anchored at its first support (`LrsAnchor(design, s, y, contact_height,
heading_offset)`) and turned in plan to the next, with parameters `length` (plan length) and `rise`: the
`contact_wire` item sweeps a tube from `(0, 0, 0)` to `(length, 0, rise)`. Masts and poles stand on the
rule's side at `mast_offset` or `pole_offset`, turned by π on the right.

A support's definition takes those of `contact_height`, `system_height`, `ground_drop`, `stagger`, `mast_offset` and
`wire_offset` that it declares. `wire_offset` (T-300) is the distance across from the support to its contact
wire: the offset less the stagger towards the support. `catenary_mast_assembly` and `tram_pole_assembly` size
their arms with it, so the arm ends at the wire. A `messenger` role gets one object per span on the contact
wire's own anchor, with `length`, `rise` and `system_height`. The foundation's top lies the rule's
`ground_drop` below the rail; no terrain is read, so a run stays the same when the terrain changes.

Trolleybus wires are two such wires per span, `±wire_spacing_m / 2` across from the staggered line.

### Platforms

One `platform_section` per range: anchored on the left at `(s_from, edge_offset_m, height_above_rail_m)`, or
on the right at `(s_to, −edge_offset_m, height_above_rail_m)` turned by π; parameters `length` (the range's
length) and `width`. The item follows the **track plane**, so with cant its edge at a station is
`origin + y·left + z·up` of the canted frame (`platform.edge`). The anchor is an LRS anchor, so the section
follows design edits (T-191). The section item is a straight extrusion; drawing it swept along the curve is
the client's (T-198) and uses that edge.

### The furniture of a platform (T-286)

A range picks the platform on its design and side that covers most of it, and the furniture spreads over the
whole of that platform, from `a` to `b`, `L` long:

- **Along.** A role gets `n = max(1, round(L / every))` places at `s_k = a + (k + 0.5) · L / n`. An item keeps
  `end_margin` from both ends and 0.3 m from an item already placed and from what else stands on the platform
  (T-292: masts, stairs, railings, signs, other furniture; not what is lower than 5 cm or higher than 2.6 m).
  When its place is taken it goes to the nearest free one within half a space, the later of two as near. The
  roles are placed in the order shelter, light, clock, display,
  bench, bin.
- **Across.** The item's nearest face lies `<role>_offset` from the edge in plan, never nearer than
  `edge_clearance`. Its nearest face is that of everything it has, such as a lamp's arm; on a curve the bow of
  its straight length is added. An item that reaches past the platform's back is `not_placed` with
  `rule.platform_too_narrow {width, needed}`, and one with no free place there with
  `rule.furniture_blocked {within, station}`.
- **Up.** The origin lies on the platform's surface, which rolls with the cant; a `level` item stands plumb
  on it. Its front (−y) faces the track, so on the right it is turned by π.

A role may place a definition that stands in the world, which no other rule may.

### Level crossings

The crossing is solved on the rail's LRS: `g(s)` is the signed plan offset of the rail's point from the road
(`lrs.project_xy`). The range is sampled every 5 m (only samples whose foot lies inside the road), the first
sign change is bracketed, and Newton's method finds the root, bisecting whenever a step leaves the bracket,
to 1e-12. The deck stands on the rail there, `road_width / |sin θ|` long. The barriers stand on the road at
the crossing's road station ∓ `barrier_distance_m`, `barrier_offset` to the right before and to the left
after, turned by π. A barrier that would fall off the road is `not_placed` with `rule.station_range`. Only
the first crossing in the range is used.

**A whole crossing (T-280).** A rule with a `protection` (`crosses`, `lights`, `lights_half_barriers`,
`lights_full_barriers`, `gates_pedestrian`) and a `deck_type` (`rubber`, `concrete`, `timber`, `asphalt`) places the
parts below; a rule without one runs as above. A generator's inputs may set either (`protection`, `deck_type`).
Every named track is solved as above and the tracks form one crossing: the first in the road's direction is met from
`before`, the last from `after`. A slot is `<role>@<first track>+<road>[:<track>][:before|after][:left|:<n>]`.

- **Decks** (`deck_<type>`): one per track, along the rail, `skew` = −cot θ so the ends follow the road, `taper` from
  the road's two widths. **`infill`** paves between two decks, **`ramp`** leads the road up to the outer beams.
- **Approaches.** A post, a machine or a pivot stands so that no part of it is nearer to the outer track's centre than
  the greater of the pack's `crossing.barrier_distance_m` (4 m when it has none) and `crossing.equipment_distance.min`:
  its centre is at least that limit and 0.6 m away, measured square to the track. `post_clearance` is its distance from the road's edge. `after` mirrors `before` through the crossing.
- **Roles.** Only the machine and the arm (`barrier_machine`, `barrier_arm`) hold `barrier` in their role, and only `light`
  holds `light`, so an object's role tells the protection.
- **Moving arms.** An arm's parameter `closed` (0 open, 1 level) and `open_angle` give its angle. The client turns the
  arms and flashes the lamps in playback from the run's stations; the document keeps `closed: 0`.
- **Times**: `warning_time` before the train's front is on the deck the lights start; `arm_delay` later the arms
  take `arm_time` to come down.
- **Not placed**: a part off the road's or the track's end has the reason `rule.station_range`; the others are placed.
- **Sight** (`crossing.sight`): for each approach, track and direction the length `line speed · clear_time`, seen from
  `eye_distance` before the outer track and `eye_height` over the road to `target_height` over the rail, against the
  terrain. A track without a line speed is listed in `no_speed`. `crossing.candidates` lists where roads cross tracks.

### Signals

A signals rule reads the derived network of its mode (T-187, `network.get`): the server derives it from the
document's rows as they are when the rule runs, never from the revision-keyed cache, so a rerun inside a
command sees the junctions that command changed. `RuleInputs.network` is that `Network`; a run without one
is refused with `rule.inputs`.

- **Facing routes.** A `turnout` node lists its routes from the toe (`toe → main far side`, `toe → leg`; a
  symmetrical turnout `toe → each leg`), so every route of a turnout enters it facing the points. The routes that
  enter by one toe in one direction share one signal, which carries the first route's key: one per turnout, and
  one per turnout of a crossover or a scissors (T-297). A diamond (`crossing`) has no points and gets none; a slip's routes are not listed
  by their facing direction, so slips get none either. Buffer stops and connections are no junctions.
- **Which turnouts.** A route is signalled when its toe lies on one of the spec's track ranges: its design is
  a range's design and its station lies in `[s_from, s_to]`. The ranges pick the turnouts; the signal itself
  may stand outside the range, on the same design. A turnout on a leg is signalled when the spec names that
  leg's design.
- **Where.** The route's first link end `(link, "start" | "end")` is the toe side; the train runs along that
  link towards the node, in the direction `σ` (+1 towards increasing stations). The signal stands at
  `s_toe − σ·approach_distance_m`, measured along the toe's design (never as a chord), `offset` across on the
  rule's side as the approaching driver sees it (`y = σ·side·offset`), at `z = 0`, and turned by π when
  `σ = −1`, so its local +x points along the travel. It is an LRS object on that design.
- **Not placed.** A signal that would stand before its design's start (or past its end, against the
  stations) is `not_placed` with `rule.signal_before_start {design, station, start, end}`; it is never moved
  onto another design. When the toe has no link behind it (a turnout at its track's start), T-187 names the
  toe side `(design, "before" | "after")`, and the signal is not placed the same way.

### Packs' layout rules (T-261)

- **Platforms.** A platform takes its edge offset and its height above the rail from its own parameters
  `edge_offset` and `height_above_rail` when it has them, and from the active pack's `platform.*` limits
  when it does not, so platforms of different heights stand in one project under one pack. A parameter
  that has a value replaces its limit (`KindSpec.covers`), and that limit is not read. Its `section` role may
  place an assembly (a slab and a canopy); the section is passed `length` and `width`, and the edge offset
  and height when it declares them.
- **Portals.** A catenary rule that places a `portal` and runs on two track ranges spans both tracks: one
  portal per support, marched along the first range, anchored on the first track's centre. The second
  track's centre is where the section line across the first meets it (`track_offset`, left positive), and
  the masts stand `mast_offset` beyond the outer track on each side (`left_y`, `right_y`). A portal is passed
  `track_offset`, `left_y`, `right_y`, `mast_offset`, `contact_height`, `system_height`, `stagger` and
  `stagger_b`, those it declares; a mast is passed `contact_height`, `system_height`, `stagger` and
  `mast_offset` the same way. Each track gets its own contact wire per span. A section line that misses the
  second track refuses the run with `rule.no_intersection`.
- **Offsets per range.** A support at station `s` stands at the offset of the first of the spec's `offsets`
  on its design that holds `s`, else at `mast_offset`. A range with `s_from ≥ s_to` or outside its design is
  refused with `rule.station_range`.
- **Avoid objects.** With `avoid`, a support the march puts within `AVOID_MARGIN_M` (1 m) of an obstacle,
  along the track and across it, moves: back to the start of the obstacle's station range widened by the
  margin when the span from the previous support stays at least `min_span`, else forward past its end when
  the span stays within its bound. The widened range's ends are free. Each move is reported as
  `rule.mast_moved {design, from, to}` in the reply's `moved`; a support with no free place refuses the run
  with `rule.mast_blocked`.
- **Signals by type.** A signals rule that names its `signal_type` stands its signals
  `signals.<type>.approach_distance_m` before the points, so main and shunting signals of one project have
  their own approach limits.
- **Posts.** A posts rule places a kilometre post at every multiple of `kilometre_every` (1000 m) within each
  track range, ends included to 1e-6 m, and a hectometre post at every other multiple of `hectometre_every`
  (100 m) when it places hectometre posts. Each stands `offset` from the track centre on the rule's side,
  turned by π on the right. Its board text is its station in kilometres with no trailing zero (`3` at 3000 m,
  `3.1` at 3100 m), the object's `text`, which the client shows above the post; a post definition that
  declares `station` is passed the station in metres. A spacing that is not positive is refused with
  `rule.parameter`.

### Free space beside the tracks (T-304)

`systems/free_space.py` holds what a rule places to the limits the pack's checks read. A pack that gives none of
them changes nothing.

- **Offset.** Signals, the boards of a signs rule, posts and whistle boards stand at the greater of the rule's `offset`
  and the limit of their place plus the half of the object that faces the track. The limit is
  `free_space.station_half_width` where the object reaches into a station range, else `free_space.half_width`
  (neither for an object no higher than `free_space.low_height`), and the pack's gauge outline with its widening
  and `clearance.min` at the heights the object covers. The distance counts the cant, as the check does.
- **Next track.** A signal or a board that would stand inside these limits of another track of its mode goes to the
  other side of its own track, if that is free, and is listed in `moved` with `rule.other_side {design, station}`. It
  steps back along the track from another board in that place.
- **Platforms** (T-317). An object that would stand in a platform of any track of the variant, or nearer to it than
  0.3 m, stands behind its rear edge when the platform is narrower than `WIDE_PLATFORM_M` (6 m), listed in `moved`
  with `rule.behind_platform {design, station}`; else 0.5 m past the nearer end, with `rule.platform_end`. Posts
  always stand behind. A platform whose rear edge faces the object's own track, an island beyond the next track,
  sends it to the end too.
- **Masts.** A mast's `mast_offset` grows the same way. Beside a platform on its side it stands behind the platform,
  with every pack, unless the spec avoids obstacles or gives an offset there. A mast definition with a `reach` gets
  it longer by what its offset exceeds the rule file's own.
- **On a platform.** Furniture and name boards keep `platform.safe_strip.min` from the edge. A platform too narrow for a
  name board gets none (`rule.platform_too_narrow`).
- **Portals** (T-317). `left_y` and `right_y` count the `mast_offset` from the outermost track of their side, with
  that track's own free space and platforms.
- **Not handled.** A platform drawn by a station section, not placed by a rule, is not seen here: the clash check
  reports what stands in it.

### Signs (T-287)

A signs rule places boards for each direction of travel `σ`, `up` along rising stations and `down` against
them: `offset` across on the rule's side as that direction's driver sees it (`y = σ·side·offset`), turned by π
for `down`, so the face meets the train. A rule places the roles it names an item for; the spec's `roles`
narrow them.

- **The speed profile.** Each element of the horizontal alignment has one speed: the lowest the active pack's
  `cant_deficiency.max` allows over its length with the design's cant, capped by the design's line speed and
  the pack's top band. The rule rounds it down to `speed_step` (5 km/h unless set). A section faster than both
  its neighbours and shorter than `shortest_section` takes the faster neighbour's speed.
- **Speed boards** stand where the speed changes, for each direction, and show the speed beyond. Where it
  falls by at least `warning_drop` (any fall unless set), a **warning board** with the same speed stands
  `warning_distance` before it, against the travel, along the track.
- **Gradient boards** stand at each vertex of the profile where the gradient changes, for each direction, with
  the gradient beyond in per mille (positive when it climbs along the travel) and the length to the next
  change in whole metres. With `gradient_from`, a gradient less than that, up or down, gets no board (T-292).
- **Station name boards** stand at both ends of each platform a platform rule placed on the range,
  `name_inset` (0.5 m unless set) in from its back. The board stands across the platform, so a rule for a
  board 2.4 m wide sets more than 1.2 m. The name is the spec's `station_name`, else the name someone gave
  the platform's generator.
- **Texts.** The rule's `texts` say which text parameter of the item each text goes to, so any set of items
  fits: `speed`, `warning`, `gradient` and `station_name` go to `text` and `gradient_length` to `length_text`
  unless the file says otherwise. `divide: 10` writes 80 km/h as `8`, and `signed: false` drops a gradient's
  sign. An item with a number parameter `speed` (m/s), `gradient` or `length` is passed it too, as is a
  gradient board's `direction` (1 for a rise, -1 for a fall) and a name board's `floor_level` (0, since the
  board stands on the platform).
- **Not placed**, each with its reason: `rule.sign_outside` (off the design), `rule.sign_text` (the text is
  longer than the parameter takes) and `rule.sign_no_name` (a platform without a name).

A heavy-rail rule differs from `example_signs` in its mode and its items:

```yaml
schema: coypu/layout/1
name: my_line_signs
kind: signs
mode: heavy_rail
parameters:
  offset: 3 m
  warning_distance: 700 m
  speed_step: 5 km/h
places:
  speed: speed_board
  warning: speed_warning_board
  gradient: gradient_board
  station_name: station_name_board
texts:
  warning: {parameter: text, divide: 10}
  gradient: {parameter: text, signed: false}
limits:
  - cant_deficiency.max
licence: CC0-1.0
attribution: your name
```

## Rule generators

`generator.create {kind: "rule", ref: "", spec: {kind: "rule", rule, inputs: {tracks, side, road}},
parameters}`. `rule` names a project or built-in rule by name or SHA-256 (the project's first); `ref` is
empty or names the same rule. The row is a T-191 generator: `ref` is the rule's hash, `ref_kind` is `layout`,
`spec` is `{"kind": "rule", "rule": <sha>, "tracks": [[design, s_from, s_to]], "side", "road"}`, and `refs`
holds every definition the run's objects name. T-261: `inputs` may hold `offsets` (`[{design, s_from, s_to,
offset}]`) and `avoid`; the row writes them as `"offsets": [[design, s_from, s_to, offset]]` and `"avoid":
true` only when they are set, so an older row's text is unchanged. A signs rule's `station_name` (T-287) is
written the same way. The reply's `moved` lists the supports
`avoid` moved. An object row with a text (a post's board) writes `"text"`. A refusal changes nothing.

A rule generator runs again in the same command when an input changes, and its slots are matched by key:

- a `design.edit` of a design it reads: its ranges on that design are remapped through the edit's span
  (ADR 0015 §6), then it runs;
- `rules.set_active` for its rule's mode;
- `generator.set` of its parameters or inputs;
- a platform-furniture rule only (T-286): its platform changes. That is `generator.create`, `generator.set` and
  `generator.delete` of a platform rule, and `object.move`, `object.set` and `object.delete` of a platform. A
  furniture range that lay on a platform that moved clear of it, or to the other side, moves with it. In a
  design edit and a change of the pack the furniture runs after the platforms. Without its platform it is kept
  and flagged `rule.platform_missing`;
- a signals rule only: a junction of its mode changes, so the derived network does. That is
  `junction.place`, `junction.set` and `junction.delete`; a junction solved again or flagged inside a design
  command (`design_commands.follow_changes`: junctions first, then the placed objects and the generators,
  then the signals of the modes whose junction rows changed); and `design.delete` of a track that junctions
  stand on. A signals generator that `follow_spans` already ran in that command, because it reads an edited
  design, is not run twice. A flagged junction is left out of the network, so its signals go; they come back
  with new GUIDs when the junction solves again (an undo restores the old ones);
- a rule that reads the free space (T-304): the station ranges of a design it reads change
  (`design.set_track_use`); a catenary rule also runs when a platform generator on its designs is made, changed or
  deleted;
- a signs rule only (T-287): `design.set_line_speed` of a design it reads, and a platform generator on one of
  them made, changed or deleted. Within one command the signs generators run after the others, so they read
  the platforms as the command leaves them.

The derived network is the active variant's, so a signals generator of another variant is never rerun: it
keeps its objects until its own variant is active and one of its inputs changes.

A rerun that the rule refuses (the new pack lacks a limit, a range is now too short) keeps the objects and
flags the generator with the refusal's key; the next run that succeeds clears the flag. Deleting a design
flags the generator `placement.alignment_missing`.

**Out of date (T-317).** Some changes run no rule by themselves: a track added or moved beside the rule's own, a
platform beside a signal, a structure under a mast. Each run stamps its generator with a digest of what it read
(`rule_surroundings.py`): `track`, the offsets of the tracks of its mode within 12 m, at every 5 m of its ranges;
`platform`, the corners of the platforms beside them; `structure`, the structures of its tracks, for a rule that
avoids objects. `object.list` gives in `outdated` the reasons whose digest is no longer today's. The digests hold
geometry only, so a copied variant is as up to date as the first. A row written before T-317 has none and is
never reported.

`generator.rerun_outdated {}` runs every rule of the active variant that is out of date again, those that read the
platforms last, as one history entry, or none when there is nothing to run. Its reply names each rule with its
reasons, what it made, changed and removed, and `refused`, the key of a rule that refused: that one keeps its objects
and stays out of date.

### Previews and swept meshes (T-198)

`generator.preview {kind: "rule", ref, spec: {kind: "rule", rule, inputs}, parameters, seq}` is the ghost of a
rule generator: the run `generator.create` would make for the same inputs, prepared the same way so a refusal
carries the same key, and nothing written. Its result is that of a placement preview, the instances grouped by
mesh key with their slots in slot order, plus `not_placed` (`NotPlacedDTO(slot, key, message, args)`), the
places the run could not fill. A barrier off the road's end carries `args.station`. The client keeps at most
one preview in flight and sends `seq = max(previous + 1, Time.get_ticks_usec())`.

`generator.mesh {id}` returns the swept meshes of a generator whose rule sweeps a section; today only a
platform rule does. Each generated `platform_section` is one chunk,
`SweptMeshChunkDTO(chunk_index, tile_origin, vertex_count, index_count, object_id, slot)`, with the blobs
`vertices_<i>`, `normals_<i>`, `uvs_<i>`, `indices_<i>` and `material_<i>` laid out as `junction.mesh`'s,
tile-local. The result is `GeneratorMeshResult(generator_id, revision, materials, chunks)`, where a triangle's
`material_<i>` value indexes `materials`. The section's extrusion profile is carried along `platform.edge`,
in the canted track plane, at the track mesh's stations within the range and at both ends; a section on the
right is mirrored, and its profile reversed so its faces still point out. Any other generator is refused
with `generator.no_swept_mesh`. The object keeps its straight instance in `object.instances` for picking and
the Inspector; the client draws the swept chunk in its place and leaves the instance out of its MultiMesh.

`catalogue.import` takes a layout rule too (its schema line names `coypu/layout/`): it is kept in the
project's definitions by its hash, kind `layout`, and listed by `rule.list {mode?, kind?}`, not by
`catalogue.list`. `rule.list` sends the project's rules first, then the built-in ones.

## Example rules and items

`coypu_design/systems/catalogue/` holds `example_catenary`, `example_platform`, `example_trolleybus`,
`example_signals`, `example_crossing` and `example_signs` (a tram line's boards, T-287), and for trams
`example_tram_catenary` and `example_tram_platform` (T-300).
Their values are round, plausible numbers made up for these files;
each file opens with a comment saying so. They read the limits of the active pack; the four example packs of
T-189 carry round values for the `catenary`, `platform`, `signals` and `crossing` limits. The starter
catalogue gained `contact_wire`, `platform_section`, `crossing_deck` and `barrier_arm` (and already held
`signal_post`), and with T-300 `catenary_messenger_wire` and `tram_pole_assembly`.
