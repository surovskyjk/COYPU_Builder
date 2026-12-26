# Sections, corridors and corridor volumes (T-179)

What a section file says, how a section is evaluated at a station, how the corridor sweep places its sections,
and how its surfaces and volumes are formed. The code is `coypu_design/sections/` (pure: numpy and the kernel,
no I/O, no protocol). The server reads the schema and the built-in files with `importlib.resources` and passes
their text in. Stations are absolute metres (`coordinate-conventions.md`).

## The file: `section/1`

A section is a definition file (`definition-language.md`), loaded through `coypu_params` with its caps. A file
the loader refuses raises `DefinitionError` with a line and a column. The schema is
`coypu_design/sections/section_1.schema.json`.

- `schema: coypu/section/1`, `name` (an identifier), `mode` (`heavy_rail`, `light_rail_tram`, `trolleybus`,
  `road_service`), optional `title` and `note`.
- `parameters`: name to expression, with units (`0.8 m`, `4 %`, `1:1.5`, `formation_depth + 0.2 m`). Up to 200.
  An expression may use the parameters before or after it; a cycle is refused, naming it.
- `ease` (optional, T-320): parameter name to a length (below, *A step made gradual*).
- `components`, in order. Each has:
  - `id`;
  - `side`: `left`, `right`, or `both`, mirrored;
  - `attach`: `axis`, or the code of a point that an earlier component holds on the same side;
  - `plane`: `track` or `level`;
  - optional `target: <role>`, which needs `attach: axis`;
  - `points`: `dx` and `dy` as length expressions, each with an optional `code`, and optional targets (T-260):
    - `target_offset: {to, side, min?, max?}`, with `side` `left` or `right` and the bounds as length
      expressions, `min` not above `max`;
    - `target_level: {to}`.
    - `extend_to: {component, link}` instead of a target (T-303): a link, by its index, between two points
      of an earlier component that is on every side this one is. With `within: true` (T-317) the point stops at the
      link's end where the line would pass it.
    - `moves_with: {component, point}` (T-317), beside a target or alone: a point, by its index, of a later
      or an earlier component on the same side whose sideways move by the cant this point takes over.
    - `meets: {component, point}` (T-317), and nothing else: the point lies on a point of an earlier component
      that is on one side. The formations of two tracks share their ridge so at any difference of their levels.
    - `tilt: {rising, falling}` (T-320), on a point of a `track` component: how far, from 0 to 1, the line from the
      point before it turns with the cant, where the cant lifts that side and where it lowers it. Without it the
      line turns whole. `falling: "0"` keeps the inner crown level; 0 and 0 keep a slope's angle against the level.
    - `falls_to: {component, point, back?}` (T-320): the point stands on its own line at the level of the named point of
      another component, wherever that is, and at the previous point where the named one is not lower. Only a point
      between two others takes it, in a component attached to an axis. The next point lies level with it, at its own offset
      or, with `back` from 0 to 1, that share of the way back to where the line starts.
    - `to` is a name (letters, digits, `_`, `.`, `-`; at most 64), bound in the region.
  - `links`: `from` and `to` as `attach` or a point index, each with a `code`, and an optional `when` (T-317), a
    number: where it is 0 the link is not laid.
  - `ends_at` (T-320): a list of component ids. The component is cut where its line first meets one of theirs, all
    lines taken as first placed. What lies beyond is closed onto the cut, so no piece shows and every key stays.
- `daylight` (optional): `from` (the code of the start points), `max_reach_m` (from the axis),
  `sample_spacing_m` (default 0.5), optional `topsoil_depth`, then:
  - `cut`: a `slope`, with an optional `ditch` (`width`, `depth`, `slope_in`, `slope_out`), and optional
    benches (T-257): `bench_every_m` and `bench_width` together, with an optional `bench_slope` (default 0, a
    level bench), a bench after every `bench_every_m` of rise;
  - `fill`: a `slope`, with optional `berm_every_m` and `berm_width`, and an optional `toe_ditch` (T-257;
    `width`, `depth`, `slope_in`, `slope_out`) dug beyond the toe;
    - optionally a break (T-262): `break_height` (a length) and `lower_slope` (a slope, as `slope`), both or
      neither. A fill higher than `break_height` below the daylight's start runs at `slope` down to the break
      and at `lower_slope` from there to the ground; a lower fill is one slope. Both pieces are `slope` links,
      `daylight.<L|R>.fill.0` and `daylight.<L|R>.fill.1`: the upper one is driven by the parameters of
      `slope` and `break_height`, the lower one by those of `lower_slope` and `break_height`
      (`link_parameters`). A break and berms in one rule are refused;
    - optionally `zones` (T-322), 1 to 8, from the top down: `{code, depth, title?, material?}`. `depth` is an expression, the
      depth of the zone's lower face below the top of the fill, deeper than the zone above it; the last zone has none and is the rest
      (`earthworks.md`). Zones stand in the shared `fill` only and hold for both sides. The refusals are `section.fill_zone_twice`,
      `section.fill_zone_depth`, `section.fill_zone_order` and `section.fill_zones_side`;
  - optional `left` and `right` (T-257): each a block of its own `cut` and `fill`. A side without one uses the
    shared `cut` and `fill`; `from`, `max_reach_m`, `sample_spacing_m` and `topsoil_depth` are shared.

  A slope is a gradient: `1:1.5` rises 1 m in 1.5 m. Every value is an expression of the section's parameters
  and of the station variables,
  and the built-in sections give their slopes, ditch, berms and topsoil as parameters (`cut_slope`,
  `fill_slope`, `ditch_width`, `ditch_depth`, `ditch_slope_in`, `ditch_slope_out`, `berm_every`, `berm_width`,
  `topsoil_depth`) with their geometry unchanged.
- `areas` (optional, T-211): a list of `{code, points}`. `points` names the section's point codes in the order
  of a closed polygon. A code named more than once takes the section's points of that code in turn: the first
  occurrence the first point of that code in component order, the second occurrence the next one, and so on.
  The polygon's area is evaluated at every swept section (ADR 0027 §3). Up to 32 areas of up to 100 points. An area
  may have a `title` and a `material` (T-322), which a list of the corridor's solids shows.
- `quantities` (optional, T-211): name to expression, with `length` (the region's length in metres) and the
  section's parameters in scope. Each value must be a length, an area, a volume, a mass or a count (a
  dimensionless value). Up to 64 quantities.
- `sources` (optional, T-266, ADR 0030): parameter name to its source, a string (the reference) or
  `{ref, typical, note}`, where `typical: true` marks a value no cited source gives. `ref` is at most 200
  characters, `note` 500, and a file holds at most 1024 entries. A key that is not a parameter of the file is
  refused at its line (`sources.unknown_key`). A file without `sources` sweeps and hashes as before; the loaded
  `Section` holds them as `sources`, and `section.list` sends them.
- `other_track` (optional, T-261): `{target, side, spacing}`. `target` is the role a component follows,
  `side` (`left`, `right` or, since T-317, `either`) the side the other track lies on, and `spacing` the name of
  a length parameter, the declared spacing. On the right, every component's `left` and `right` swap, so a section written with
  the other track on the left serves both. With `either` the section is written for the left, and at each station
  the side is that of the bound track. At each station the swept section takes `spacing` from the bound
  track's real offset (its `target` offset), so the parameters that depend on it follow the real track; a
  region's override of `spacing` is the declared value the check compares with (`rules-and-checks.md`,
  `earthworks.double_track`). The loader refuses a `target` no component follows, a `spacing` that is not a
  parameter, and one that is not a length.
  - **The other track missing** (T-317, `evaluate.py`). Where the section line misses it, one track is laid: the
    section is resolved with a spacing of 0 and the other track's components stand on the section's own track,
    so the outer half of each track's bed and formation makes one bed. Codes, keys and areas stay, so surfaces
    and quantities run through; the section sets flag 16. A side that follows the track is the one it has where
    it does exist. The stations get the track's own end and 1 mm to either side of it.
  - A section that binds a role without an `other_track` block keeps its declared spacing, and leaves the
    components of a missing track out.

**Station variables (T-262).** Every expression of a section, a parameter's included, and a region's override
may read four names whose values are the evaluated station's:

- `cant_side`: +1 where the left rail is higher, −1 where the right rail is, 0 with no cant. It is the sign of
  the track plane's roll where the cant is above 0 (`lrs.frames`: a positive roll lifts the left rail).
- `curve_side`: +1 in a left-hand curve or its transition, −1 in a right-hand one, 0 on a straight: the sign
  of the curvature, 0 where its magnitude is below 1e-12 per metre.
- `cant_m`: the applied cant in metres, signed as `cant_side` (a length).
- `curve_radius` (T-320): the local radius in metres, 0 on a straight, by the rule of `curve_side`. In a transition
  it falls from far above any limit to the arc's.
- `other_curve_side` and `other_curve_radius` (T-320): the same two of the section's `other_track`, by that track's own
  axis where the section line meets it, with the side seen along the section's own track. Where there is none, they are
  the own track's. A double section gives each of its beds its own radius with them.

They are 0 when a section is loaded or resolved without a station (the parameter form's values), so a section
must also make sense on a straight. A section that reads none of them is evaluated once per region, as before;
one that reads them is evaluated for many stations at once (`rows.py`, T-320: each value is an array with a number
per station, equal to the bit to that of the station alone), and its frames' fingerprint holds them. The sweep's quiet
test keeps its stations: the variables change only where the cant or
the curvature changes, which are kept stations already. A parameter may not take one of the names
(`section.station_name`). In a section written for one side and laid on the other (`other_track`), a sign is seen from
the section: with `side: either`, the sides turn with the mirror.

**A step made gradual (T-320).** `ease: {bed_widening_here: 5 m}` spreads each step of a parameter along the track, one
that a station variable makes in it. The ramp lies on the side of the step where the value is smaller, so the larger
value stands wherever the expression asks for it. Overlapping ramps take the larger value. The ramp's ends are key
stations. A value given by a region, constant or by a table, is not eased; neither is the step between two regions, which
`transition_m` makes gradual. The length is that of the region at its own station variables 0. Refused, each with its line: a name
that is no parameter (`section.ease_unknown`), a text parameter or the other track's spacing (`section.ease_stepless`), and a
length that is none or below 0 (`section.ease_length`).

**The bed of a track in a curve (T-320).** The ballasted sections read these parameters; none is known to the code of
the evaluator, so a user's section may do it another way. Only the check `track.welded_radius` reads names
(`rules-and-checks.md`).

| Parameter | Means |
|---|---|
| `welded_rail` | 1 for welded rail, 0 for jointed track; the bed changes in a curve only with 1 |
| `bed_widening`, `bed_heaping` | how much wider the crown is on the outer side, and how much higher at its edge; it rises from the sleeper's end |
| `radius_basic` | below it the crown is wider |
| `radius_widened` | below it the crown is raised too |
| `radius_heaped` | below it sleepers need anchors |
| `radius_anchor_3`, `radius_anchor_2`, `radius_anchor_1` | the least radius with an anchor on every third, every second and every sleeper |
| `radius_steel_y` | the least radius on steel Y sleepers, which take no anchors |
| `bed_run_out` | the length over which the bed goes from one shape to the next |
| `bed_split` | double track: 0 one bed, 1 two beds, and any value between; one outside 0 to 1 is refused (`section.share_range`) |
| `common_bed_to` | double track: the spacing beyond which `bed_split` is 1 by default |

- A steel Y sleeper takes neither the wider nor the raised crown.
- The radii are those of the section's own sleepers, spacing and rail. They do not follow an edited one: the check notes it.
- The formation's edge and all that hangs from it move out with the toe, so the path keeps its width.
- In cant the outer crown lies in the track plane and the inner one, beyond the sleeper's end, level. The slopes of
  the Czech sections keep their angle against the level; those of the examples turn with the track as before.
- **Between two tracks** each bed's crown ends `bed_split` of the way from the middle to its own edge. The higher bed keeps its own
  crown and runs down with the ballast slope onto the lower one, whose level is carried on to meet it. Each side's
  slope runs to the other bed's slope or to the formation, whichever is first.

**The track's types (T-279).** A section chooses its track's look with plain parameters; `coypu_design.track.types`
holds the names and their default sizes. All are optional.

| Parameter | Takes |
|---|---|
| `sleeper_type` | `concrete_mono`, `concrete_twin`, `timber`, `steel_trough`, `steel_y`, `slab_block`, `none` |
| `sleeper_volume` | the volume of one sleeper, above 0 and at most 1 m³ (T-322), for a ballast bed measured without them; else that of its mass, else the drawn body's (`quantities.md`) |
| `fastening_type` | `elastic_clip`, `tension_clamp`, `rigid_plate`, `none` |
| `rail_profile` | `rail_heavy`, `rail_medium`, `rail_light`, `rail_grooved` |
| `sleeper_length`, `sleeper_width`, `sleeper_height`, `sleeper_spacing` | a length each; the type's own when absent or not above 0 |
| `fastening_height` | the height between the rail seat and the rail's foot; the type's own when absent |
| `rail_height`, `rail_head_width`, `rail_foot_width` | a length each; the profile's own when absent or not above 0 |

The ballast drawn under the track follows the section too (T-290): `ballast_shoulder` (from the sleeper's end) or
`ballast_crown` (the half width from the axis), and `ballast_run` or `ballast_slope` for its sides. `track-mesh.md` gives the
rule, and says how the second track of a double section takes the section's types. Where the section has a `ballast` area, the
drawn bed is that area's outline at each station (T-320), and those sizes stand in only where it has none.

A type name is a constant in every expression of a section, so it is written like any parameter's value
(`sleeper_type: timber`), a region overrides it like any other, and it may stand in an `if`. A file or an override
that gives one of the three type parameters anything but one of its names is refused with the names it takes
(`section.track_type`). A section that names no type takes its mode's for each: heavy rail one-piece concrete sleepers with tension
clamps on the heavy profile, a tram twin-block sleepers with elastic clips on the medium one. A section with `sleeper_type: none`
has no fastening unless it names one.

The ranges of a track (`track_ranges`) are its section regions with these values, and the mode's default where no region
lies; `track-mesh.md` says how they reach the 3D view, the exports and the quantities.

The loader refuses, each with a sentence and a position:

- a unit error: a length where a ratio is needed, or the reverse;
- an unknown parameter;
- a cycle;
- an attach to a code that no earlier component holds;
- a link index out of range;
- a `from` code no component holds;
- more samples per side than 10 000;
- an area of fewer than three points, or a point code the section holds fewer times than the area names it
  (`section.area_points`);
- a quantity whose dimension is not a length, an area, a volume, a mass or a count (`section.quantity_unit`);
- a fill rule with only one of `break_height` and `lower_slope` (`section.fill_break_pair`), or with both and
  `berm_every_m` (`section.fill_break_berms`), naming the side (`shared`, `left` or `right`);
- a parameter named `cant_side`, `curve_side`, `curve_radius`, `other_curve_side`,
  `other_curve_radius` or `cant_m` (`section.station_name`);
- a `tilt` beside a target, `moves_with` or `meets`, or on a component that is not in the track plane
  (`section.tilt_place`), a `falls_to` beside another placing (`section.falls_to_place`) or to a point no component holds
  (`section.falls_to_unknown`), and an `ends_at` that names no other component (`section.ends_at_unknown`);
- a `sleeper_type`, `fastening_type` or `rail_profile` that is not one of its names (`section.track_type`).

A quantity whose value has no number under a region's overrides is refused when the region is evaluated
(`section.quantity_value`).

A file without `areas` or `quantities` sweeps and hashes exactly as before. A section's key is the SHA-256 of
its text.

**Built-in sections** (`catalogue/*.yaml`) are synthetic examples:

- `heavy_rail_ballasted_single`;
- `heavy_rail_ballasted_double`, whose second track follows the role `other_track`, on either side, at the
  declared `track_spacing` of 4 m. Its two formations meet at one shared point halfway between the
  tracks. Its two beds are one up to a spacing of `common_bed_to` and two beyond it, or what `bed_split` says (T-320);
- `tram_embedded`;
- `tram_grass`;
- `trolleybus_road`.

The two ballasted examples have `welded_rail` 0, so their beds keep one shape in every curve.
Each file says it is an example. Its numbers are round values, not taken from any standard. Each has its
`areas` and `quantities` (T-211), which the quantity engine measures (`quantities.md`).

## Regions

A design's regions are `(station_from, station_to, section, bindings, parameter_overrides, parameter_profiles,
transition_m)`, in station order, not overlapping, and on the alignment.

- **Bindings** map each target role to an alignment id. A derived track (T-178) is an ordinary alignment and is
  bound by its id. An unbound role is refused.
  - **A point target's name** (T-260) is bound to an alignment id, or to a context source id with lines: a DXF
    base map's polylines, or a GIS source's line features. An unbound name is not refused: its points keep
    their untargeted values (below).
- **`daylight_surface`** (T-260): `stack`, the default and not written to the file; a terrain source id; or
  another design's id, whose built corridor's `top` surface the daylight meets. A design's own id, an unknown
  id and a source that is not terrain are refused with `section.daylight_surface`.
- **Overrides** replace a parameter's expression. They keep its dimension.
- **Tables along the track** (T-320). `parameter_profiles` maps a parameter to 1 to 200 points `(station, value)`.
  - The value is linear between two points and constant before the first and after the last.
  - Stations rise strictly. They may lie outside the region: a region cut in two keeps its values so.
  - A value is an expression like an override's, of constants only; it keeps the parameter's dimension.
  - The other parameters are worked out again at each station from the value there, so all that depends on it follows.
  - Each point inside the region is a key station, and where a value changes the stations stand as close as in a transition.
  - **Refused**, each naming the parameter: an unknown one, one of the station's names, one that is overridden as well, one that
    is a text (a sleeper type), the other track's spacing, a wrong dimension, no point or more than 200, and stations that do
    not rise (`section.profile_*`).
- **Transitions.** A region with `transition_m > 0` starts where the region before it ends. Over its first
  `transition_m`, every number of the two sections varies linearly: the parameters, the point offsets, and the
  daylight values. The two sections must hold the same components, built the same way, with the same bindings.
  A component in only one of them is refused, naming it. Insert a region of its own instead (ADR 0018 §5).
  Each side's numbers are those at the station itself, so a table goes on through a transition (T-320); the region before
  holds its table's value from its end on.

## A section at a station (`section_at`)

The plane is Phase 1's (`earthworks.md`). A point is `(offset, height)`. The offset is horizontal along
`(-sin θ, cos θ)`, positive to the left of travel. The height is absolute.

- **Cant** comes from `lrs.frames` only. Its frame gives the track-plane centre, whose height depends on the
  rotation pivot, and its roll.
  - A `track` point on the axis is `centre + R(roll) · (side · dx, dy)`.
  - A `level` point on the axis is `(0, elevation) + (side · dx, dy)`.
  - An attached point is placed relative to its attach point. It is rotated by the attach point's frame roll
    only when its own plane is `track`.
  - With `LOW_RAIL`, the low rail head stays on the profile. With `CENTERLINE`, the track-plane centre does.
- **Targets.** A component with `target: role` is placed on the bound alignment, where the section line crosses
  it. That crossing is solved on the target's own stations, by Newton's method from its nearest point, and is
  never read at this station number. The component uses the target's own level, roll and pivot.
  - A line that does not cross the target within its stations leaves that target's components out.
  - It sets flag 16.
- **Point targets** (T-260).
  - `target_offset` sets the point's `dx` to the horizontal distance, across the section line on `side`, from
    the point's attach point to the bound line, clamped to `min` and `max`.
  - `target_level` sets its `dy` to the line's height there minus the attach point's height.
  - **Missing.** Where the section line meets no line, or a level target meets a line with no height there,
    the point keeps its untargeted value and the section sets flag 64.
  - **The aim of each line** is computed once per station before the section is placed, so a target changes
    nothing in a section that has none: the built-in sections' results are bit-identical.
- **A slope that ends on a link** (T-303). With `extend_to`, a point's `dx` and `dy` give only a direction: its
  line runs from the component's previous point (the attach point for the first one) and ends where it meets the
  link's line, which counts as endless. Both are taken as they lie in the section, so a slope in the tilted track
  plane ends on the level formation at any cant. Where they do not meet ahead, the point keeps its offsets. The
  ballast slopes of the built-in and Czech sections end on the formation so, and the cess runs from the
  formation's edge back to the slope.
- **A point that moves with the toe** (T-317). The path beside the track keeps, in a canted curve, the width it
  has on a straight. Where a point `moves_with` another, Builder places that other point twice, with the station's
  cant and with none, and moves the first one outwards by the difference, along the line it lies on: the
  formation's edge slides along the crossfall, and what is attached to it (ditch, trough, daylight) goes with
  it. It only widens: where the cant draws the toe in, the point stays. At a station without cant nothing moves,
  so an uncanted track's sections are bit-identical.
- **The order of placing** (T-320): the points with their `tilt`, then `extend_to`, `meets` and `moves_with`, then
  `falls_to`, and last the cuts of `ends_at`. A link that is closed onto one point stays in the section with no length, so
  surfaces and quantities run through where a notch opens.
- **No two areas overlap** (T-317): `test_section_overlaps.py` sweeps every section that ships at -150 to 150 mm
  of cant and allows 1 cm². `test_bed_shapes.py` (T-320) adds the spacing, the split and the radius: no gap, no vertical
  face in a bed, and no jump of the area.
- **Keys.** Every point and link carries a key such as `ballast.L.2`, `daylight.R.0`, or
  `axis.alignment.track`, so the sweep can join the same point across sections.
- **Earthworks** generalise Phase 1.
  - **Ground samples.** The ground is sampled at Phase 1's offsets (multiples of `sample_spacing_m` up to
    `max_reach_m`, and the reach), plus every break of the datum and of the two daylight rules. It is linear in
    between.
  - **The datum** is the bottom the earth is worked to, between the outermost left and right `from` points: the
    upper envelope of the `subgrade` links where the section has them, and of its `formation` links elsewhere.
    So the fill ends under the sub-ballast and the cut reaches down to its underside; a step between the two
    stands vertical at the `from` point (T-297). A structure that stands on the formation still reads the
    formation (`earthwork_datum`).
  - **The daylight.** Each side is classed cut or fill by the ground at its start point. It is walked outward
    on its rule (ditch then cut slope, or fill slope with berms) to the first sample where the rule meets the
    ground. The crossing is interpolated.
  - **Benches and toe ditches (T-257).** A cut's benches are links coded `berm`, the slope between them
    `slope`, the cut's ditch `ditch`. A fill's toe ditch adds its points after the toe, coded `ditch`: its
    inner face falls `depth` at `slope_in`, its bottom runs `width`, and its outer face rises at `slope_out`
    to the ground, the ground beyond the last sample taken as level. The area between the ground and the
    ditch is added to the section's cut and fill, and its width to the topsoil strip.
  - **Areas.** Cut and fill are integrated between the two daylights and split at every zero crossing. The
    topsoil strip is `topsoil_depth` times the width integrated. Each cubic metre is counted once (T-297): the
    cut is measured from the ground lowered by `topsoil_depth`, so the strip inside it is topsoil and not cut,
    and the fill up from the original ground, so a refill of the strip under an embankment is not counted. The
    section holds the fill from the stripped ground beside it, with its first moment (T-322, `earthworks.md`).
  - **Flags** are Phase 1's:
    - 1: no ground under the axis;
    - 2: a side open within the reach, with its areas computed to the reach;
    - 4: partial ground;
    - 32: inside a bridge's or a tunnel's cleared range (T-195, [structures](structures.md)). The section has
      no earthworks there: no daylight, both areas 0.
    - 64: a point's target is missing (T-260).
  - **The ground** is the region's `daylight_surface`: the stack, one terrain source alone, or another
    design's finished surface. Where it holds no data the side is open, as with no terrain.
  - **Daylight links** are added after the components', coded `ditch`, `slope` or `berm`.

A file reproducing Phase 1's default template gives Phase 1's areas, flags and volumes. On Kralupy at 10 m they
agree within 1e-6 relative.

## The sweep

- **Stations.** Every round *displayed* chainage of `spacing_m` (default 1 m), from the design's chainage
  breaks (ADR 0015 §5); without breaks, Phase 1's `station_grid`, bit for bit. Every key station is added:
  - the horizontal element boundaries;
  - the vertical key stations;
  - the cant key stations;
  - the region boundaries and transition ends;
  - the points of the tables along the track and the ends of the ramps (T-320).

  A round station within 1e-6 m of a key station is that key station. At a boundary between regions, each
  region has its own section.
- **Explicit stations.** `stations=` evaluates exactly those.
- **Limits.** At most 200 000 sections; the spacing is at least 0.1 m.
- **Jobs.** The sweep checks a `CancelToken` before each chunk of 512 sections, and reports `progress(done,
  total)` after each chunk. A cancelled sweep raises `Cancelled` and returns nothing. On Kralupy, the double
  section at 1 m (18 280 sections) builds in about 6 s, and stops within 0.1 s of a cancel.
- **Span rebuilds** (ADR 0013 §7). After an edit with changed span `[s0', s1']` and change in length `Δ`, a
  station outside the span reuses the previous corridor's section from the same station (before the span) or
  from `station − Δ` (after it). The reused section must have the same region content and transition fraction,
  and the same frames (the section line, the alignment's frame, and each target's crossing and frame). A target
  that changed on its own is therefore rebuilt. The result counts the sections it computed. With the downstream
  km kept (ADR 0015 §6), only the span is rebuilt. An edited table rebuilds the stations whose values changed (T-320), and
  a section in a transition is reused only where the region before it is unchanged too.

## Surfaces

Between consecutive sections of one region, each link both hold under the same key becomes a quad of two
triangles. A link with no length in one of the two gives one triangle there (T-320), so a bed that opens or closes along
the track is closed at its tip.

- `top` takes the `top` links and every daylight link. Any other code takes its own links.
- **Chunks** run every 250 m from the first section, and keep their index even when empty. A remainder past
  the last full chunk that holds the middle of no pair of sections is folded into that chunk (T-262, as F279
  did for the track): a corridor a hair longer than a chunk, whose end merges with the 250 m grid station, has
  one chunk, not a second one with no triangle.
- **Vertices** are float64, in domain axes, relative to the chunk's tile origin (the rounded axis point of its
  middle section).
- **Triangles** are counter-clockwise seen from their normal, and point up where they are not vertical.
- **No surface joins a pair across a region boundary or with a section a structure clears** (flag 32, T-180), so
  the surfaces stop at a bridge or a tunnel as the volumes do.
- **One chunk alone** (`chunk_index`) pairs only the sections around its bounds, and is the same, array for array,
  as that chunk of the whole surface.
- **Changed chunks.** A chunk is unchanged from a previous build when it spans the same stations and is made of
  the same section objects, which `sweep.Rebuild` reuses (`changed_chunks`, T-180). A rebuild names the others.

The server maps vertices to Godot axes and float32, as it does for `alignment.track_mesh`.

## Volumes

Cut, fill and topsoil are computed by average end area between consecutive sections of one region, along the
centroid's path in a curve (T-309, `earthworks.md`), per region and in total.

- An abrupt change of section counts each side with its own area.
- A pair with a no-ground section (flag 1) is never used.
- The runs of no-ground sections are reported as `no_ground_spans`.
- A pair with a section a structure clears (flag 32) is never used either, the same way. Its runs are reported
  as `structure_spans` (T-195).
- A walled side (a wall, T-195) ends at a vertical face from the formation edge down or up to the ground, so the
  walled section's areas are the volume's.
- **Bins** (T-180, the profile's Volumes row). With `bin_m`, the bins run from the multiple of `bin_m` at or
  before the first section to the last one. Each pair the totals use gives its average end area to the bins it
  spans, in proportion to its length in each, so the bins sum to the totals. Each bin gives its cut, its fill,
  and the mass haul at its end: the cut less the fill from the corridor's start. A pair the totals do not use
  gives nothing, so a bin inside a structure or with no ground is zero.

## Storage

- **Regions** live in the design row's `data` (ADR 0014 §5), as `"section_regions"`: a list of
  `{station_from, station_to, section, bindings, overrides, transition_m}`, in station order, and where the region has
  tables, `parameter_profiles`: name to a list of `[station, value]` (T-320; a file without tables is byte for byte as before). `section` is the
  SHA-256 of the section file's text, in lower-case hex. A design without sections has no such member, so its
  row is byte for byte the row it was before T-179.
- **Section texts** live in ADR 0014's `definition` table (schema 2, so no migration): one row per text, keyed
  by its SHA-256, of kind `section`, with the file's `name` and media type `application/yaml`. A text is added
  the first time a design uses it. It stays when the file it came from changes or is deleted, so a project
  always sweeps the exact text its regions name. A file holds at most 1024 definitions of at most 1 MiB each,
  and a row whose text does not match its SHA-256 is refused on open.
- **Edits.** `section.assign` writes the design row and any new definition row in one command, so an undo
  takes both back. The edits of a section's text (below) do the same: the new text is a new definition, every
  region of the project that named the old text names the new one, and the old text leaves the project when
  nothing names it. A design edit moves the region boundaries at or past the old end of its changed span by
  `Δ`, with the ground beyond (ADR 0015 §6), keeps those before or inside it, and keeps every boundary on the
  alignment; a region left with no length is dropped. The points of a table move with the ground in the same way; those
  inside a span that got shorter and now lie beyond the points after it are dropped (T-320).

## On the wire

- `section.list` lists the built-in sections (package data, read with `importlib.resources`), the user's own
  (the `*.yaml` files of the `sections` folder in the per-user config folder, at most 256, each at most
  1 MiB), and the sections only the project holds. Each entry gives `name`, `source` (`builtin`, `user` or
  `project`), `section_ref` (the SHA-256), `title`, `mode`, `roles`, `parameters`, and `error`
  (`source:line:column: message`) for a file that cannot be loaded.
- T-266: each `section.list` entry also gives `sources`, the file's `sources` map by parameter name, each
  `{ref, typical, note}`. The catalogue's items, assemblies and layout rules give each parameter's `source`
  (their `parameters/<name>` entry) the same way.
- `section.assign {design_id, regions}` replaces a design's regions. Every region is checked as the sweep
  would check it; a refusal changes nothing. A region carries `parameter_profiles`, each point as
  `{station, value}` (T-320), in and out.
- `section.get_text {section_ref}` gives a section's text exactly as stored, whether it is read-only (a built-in),
  with its name, title, mode and source, and its parameters: name, expression as typed, value in SI units, and
  unit (T-180). Read-only.
- `section.update_parameters {section_ref, parameters}` (a command) sets the expressions of named parameters. It
  rewrites only the token of each one's line, so every other line, comments included, is kept byte for byte.
- `section.replace_text {section_ref, text}` (a command) checks a whole new text and puts it in place of the old.
- `section.duplicate {section_ref, design_id?}` (a command) copies a section, a built-in one included, into the
  project under a new name, and with `design_id` points that design's regions that use it at the copy.
- A refusal of any of these names the `line` and `column` of the text and the sentence, and changes nothing.
  An undo restores the previous text byte for byte, also after a save and a reopen.
- `corridor.build {design_id, station_from?, station_to?, spacing_m = 1}` is a job (T-163): it runs in a worker
  thread under the job's token, reports `job.progress` in the phase `sections`, and keeps nothing when it is
  cancelled. It changes no document state: the corridor is a result, kept by design id with the inputs it was
  built from, and its reply carries the document `revision` it was built at. A build with the same request and
  terrain reuses the previous build's sections as the span rebuild above does, from the changed spans of the
  design edits since. The reply lists the surfaces' `codes`, the `chunk_count`, and `changed_chunks`: the chunks
  whose meshes differ from the previous build's, or null when every chunk is new (the first build, another
  chunk count). A client refetches only those.
- `corridor.section {design_id, station}` evaluates one section now, on the current design and terrain.
  Offsets are across the line, left positive, and heights are absolute; a missing ground height is null.
- `corridor.surface_mesh {design_id, code, chunk_index?}` serves the chunks of one surface like
  `alignment.track_mesh`: blobs `vertices_<i>`, `normals_<i>` and `uvs_<i>` (float32, tile-local, Godot axes
  `x = E, y = H, z = −N`) and `indices_<i>` (int32, clockwise seen from the normal side, as Godot culls).
  A whole surface of a long corridor can exceed the frame limit, so the client asks one chunk at a time. A
  reply over the limit is refused with `E_BAD_PARAMS` before it is encoded; without `chunk_index` the message
  gives its size and the limit and says to ask `chunk_index` 0 to `chunk_count − 1` instead.
- **The gauge in the section** (T-203 Part B). `corridor.section` also gives `gauge`: the mode's gauge outline
  at the station, widened on a curve as the gauge check widens it, and mapped through the station's frame so
  the cant tilts it as it tilts the section's points; and `objects`: each object whose cut lies at the station,
  as `{id, polygon, infringes}` in the same plane, `infringes` where its cut comes within `clearance.min` of
  the outline. Both are empty when the active pack of the design's mode names no gauge.
- `corridor.volumes {design_id, bin_m?}` gives the volumes per region and in total, and with `bin_m` (1 to
  10000 m) the bins above.
- **Targets and picking** (T-260).
  - `section.targets {design_id}` lists, by name, what a region of the design can aim at:
    - `alignments`: the imported alignments and the active designs, each with `has_level`;
    - `lines`: the context sources with lines (a base map, water, vegetation, buildings);
    - `surfaces`: `stack`, the terrain sources, and the other designs with regions, each with `built`.
    It is read-only.
  - `section.list` gives each section's `point_targets` and `level_targets` names beside its `roles`.
  - Each region on the wire carries its `daylight_surface`.
  - `corridor.section` gives `link_parameters`: per link, the names of the section's parameters that drive
    it. These are its points' expressions, those of the points it hangs from, and a daylight link's rule
    (its side's own rule where the section gives the side one, else the shared rule), closed over the
    parameters they name, in the section's order. It also gives `notes`:
    `section.no_surface_data` and `section.target_missing`, keyed messages (ADR 0019).
  - `corridor.build` gives `notes`, one `section.target_missing` for each run of consecutive sections with
    flag 64, with its `station_from` and `station_to`. The checks report the same ranges split by target name
    and region as `earthworks.target_missing` warnings (T-262, `rules-and-checks.md`), from the names each
    section keeps in `CrossSection.missing_targets`.
- **Structures in the section** (T-262). `corridor.section` at a station where a shown structure stands also
  gives `structures`: the parts of the structure that the section cuts, each
  `{id, name, kind, family, part, material, polygon}`, the polygon closed, as `(offset, height)` in the
  section's plane, its first point not repeated (`coypu_design.structures.outline.section_parts`):
  - a bridge: its `deck` (the family's polyline at the formation, the rail less `formation_depth_m`), a `pier`
    within half the pier's width of its station, from its foot to the soffit, and an `abutment` within its
    thickness of its inner face;
  - a bored tunnel: its `lining`, the family's profile at the rail, inside the lining's range. A family that
    gives no `lining_thickness_m` gives the lining's face only, so the polygon is the face; with it (T-269) the
    lining is a ring, the face and the face offset outwards by the thickness, sent as two `lining` parts, its
    halves either side of the middle of the face's across extent;
  - a cut-and-cover box, inside its cleared range: its `roof`, `floor`, `wall.L` and `wall.R`, and the
    `backfill` from the roof up to the section's ground across the box's width where the ground lies above it;
  - a tunnel's portals, of either form (T-269): within a headwall's thickness out from its station, its
    `headwall`, its outline with the tunnel's opening (the inside's bounding box) a notch from its foot; and
    where the section's line crosses a wing wall's footprint, `wing.L` or `wing.R`, from one side of the
    crossing to the other, from the wing's foot to its top;
  - an underpass: its `deck` and `floor`, and its wing walls as a portal's are cut; a culvert (T-269): within
    half its opening's width of its centre line, its `barrel`, cut along that line from end to end (a box's
    full height, a pipe's chord at the section's distance from its axis); a noise wall: its `panel`; a
    retaining wall: its `wall`.

  Every part is `concrete` but the backfill (`backfill`). A section with no structure around it gives an empty
  list, and the rest of the reply is unchanged. The structures asked are those whose range holds the station,
  widened by `outline.section_reach` (T-269): a tunnel's headwalls and wing walls reach past its portals, a
  culvert's barrel past a range narrower than it, and an underpass with wing walls is asked at every station
  (its wings stand at its ends, which only its layout places).
- **A neighbouring track's structures** (T-269). The parts also include the shown bridges and bored tunnels
  of the variant's other designs whose axis the section's line crosses within 25 m of its own axis, at most
  10° off parallel either way (`structure_views.beside`). Each is cut at its own design's station there, as
  above, and its offsets are moved by its axis' offset in the section, mirrored for a design that runs the
  other way. Its parts carry its own `id`, so a twin bridge's second deck is filled and picked as the first
  is. A cut-and-cover box on another design is left out: its backfill needs its own design's section.
- **A bridge's deck** (T-269). Strictly inside a shown bridge's cleared range, `corridor.section`'s points and
  links are the section's track bed alone: its points on the `track` plane (the rails, the sleepers and the
  ballast) and the links between them, so no formation, sub-ballast, cess or earthworks layer shows over the
  deck. In each run of linked points the lowest (the ballast's toe) moves along its link from the point above
  it to the deck's top, the rail less the family's `formation_depth_m`, or straight down onto it where that
  point is not above the deck. The ground, the areas and the flags stay; the sweep, its surfaces, the volumes
  and the quantities keep the section as it is. On an abutment and outside the bridge the reply is as before.
- **Staleness** (ADR 0013 §5). `corridor.surface_mesh` and `corridor.volumes` say `stale: true` when the
  design, its regions, a bound alignment or the terrain changed since the build. An undo back to the inputs
  the corridor was built from makes it current again. A read of a design with no build is refused with
  `E_NOT_FOUND`.
- **The ground profile** (contract 7). `alignment.ground_profile` of a design with sections and a current
  corridor that covers the profile's stations takes its cut and fill from the corridor, and says
  `basis: "corridor"` (`earthworks.md`).

## Feature lines (T-216 A, `coypu_design.sections.lines`)

`feature_lines(sections, frames, codes)` gives, for each point code, the polylines of that code's points in world
coordinates: each point is its section's centre plus its offset along the section's across vector, at its height
(within 1e-9 m of the section's own point). `feature_runs` gives the same runs with their stations.

A run breaks where a section lacks the key, and where a section carries a structure flag (`FLAG_NO_GROUND` or
`FLAG_STRUCTURE`); a key that resumes after a break starts a new run, and a run of fewer than two points is dropped.
The `DAYLIGHT` code gives the daylight polylines per side (one run per side and unbroken stretch), broken at
flagged sections and where a side has no daylight point. `frames` is the array of section lines (centre E, centre N, across E, across N) that
`section_frames` makes from the sections; a shape other than (n, 4) is refused with `feature_lines.frames_shape`.
