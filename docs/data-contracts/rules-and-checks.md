# Rules and checks: rule packs, issues and the check run

T-189, ADR 0021. A **rule pack** names the limits a design must meet: minimum radius, maximum cant, maximum
gradient, track spacing and the rest, per mode and per speed band. The **check engine** measures each design
against the active pack of its mode and reports **issues**. Live checks run inside every design command; the
full run is a job (`checks.run`). The methods are in `docs/protocol/ipc.md`.

The code: `coypu_design/rules` (the pack format), `coypu_design/checks` (the engine and the checks, pure),
`coypu_server/check_view.py` (the session's view of the document, the packs, the wire shapes) and
`coypu_server/rule_checks.py` (the methods).

## Rule packs: `coypu/rules/1`

A pack is a YAML file in the definition language (`definition-language.md`): the same size caps, no anchors,
aliases or tags, and every refusal names its line and column. Its schema is
`coypu_design/rules/rules_1.schema.json`.

```yaml
schema: coypu/rules/1
name: my line
description: optional text
modes: [heavy_rail]
common:                      # limits every band shares
  cant.max: 150 mm
  vertical_radius.min: 2000 m
  x_min_speed_kmh: 40 km/h   # an extension: kept, never checked against the limit names
bands:                       # ascending; a speed belongs to the first band whose v_max_kmh it does not pass
  - v_max_kmh: 80
    limits:
      radius.min: 250 m
      cant_deficiency.max: 130 mm
  - v_max_kmh: 160
    limits:
      radius.min: 1000 m
      element_length.min_curve: max(20 m, 1 s * V)   # V is the band's v_max
categories:                  # optional (T-285): the limits of a design's track category
  siding:
    radius.min: 150 m
dated:                       # optional (T-285), ascending: they replace the common limits from a date on
  - valid_from: "2030-01-01"
    limits:
      cant.max: 140 mm
gauges:                      # named (y, z) outlines in the track frame [m], for the gauge check (T-203)
  my_outline: [[-1.5, 0.0], [1.5, 0.0], [1.5, 3.5], [-1.5, 3.5]]
```

Two entries of `common` or of a band's `limits` are not values (T-203). `gauge.default: my_outline` names the
outline of `gauges` the gauge check uses; a name that is not one of them is refused at its line.
`gauge.widening: min(0.3 m, 30 m * 1 m / R)` is an expression in `R`, a curve's radius, giving the outline's
widening on that curve; it may read `limits[...]` and, in a band, `V`. It must be a length, and it is computed
once when the pack loads, so a mistake is refused at its line. A band's own entry wins over the common one.

- **Values carry units** and are expressions: `250 m`, `2 ‰`, `1:400`, `limits["radius.min"] / 10`,
  `1 s * V`. A value of the wrong dimension, a bare number, a negative value or a cycle of `limits[...]`
  references is refused at its line.
- **Limit names** are a closed list (`coypu_design/rules/schema.py: LIMITS`). An unknown name is refused at its
  key; a name starting `x_` is an extension, kept and offered to the checks that read it.
- **Bands** must be strictly ascending by `v_max_kmh`. `limit(name, mode, speed)` takes the band's value, then
  the common value; above the top band only the common value applies; for a mode the pack does not list the
  answer is "no limit".
- **A missing limit is never a pass.** A check whose limit the pack does not define reports
  `not_checked: (check, limit, reason, objects, mode)` with the reason `no_limit` and no objects, and no issue.
  Where some pack is active but none for the design's mode, the reason is `no_pack` and `mode` names the mode
  (T-297); `mode` is empty for every other reason. The
  element-length checks report a junction's generated legs, whose geometry is the junction family's, with the
  reason `junction_geometry` and the legs as the objects (T-252). One entry stands for each check, limit and
  reason, with the objects of every report of it.
- **Categories** (T-285). `categories.<name>` holds limits for the designs of one track category (`main`,
  `regional`, `siding` or `tram`). For such a design they win over the band's and the common limit of that name.
- **Dated limits** (T-285). `dated` is a list of at most 16 entries, ascending by `valid_from` (a quoted
  `YYYY-MM-DD`), each with `limits` that replace the common limits of those names from that day on. The project
  setting `rules.date` names the day the packs are read at; unset, it is the current date. `rules.list` gives it
  as `rules_date` (T-289). A band's or a category's limit still wins over a dated one.
- **The hash** of a pack is the SHA-256 of its UTF-8 text. The document stores the text of every pack it uses
  (definition kind `rules`), and the active pack per mode (the `rules_setting` row) by hash.
- **Sources** (T-266, ADR 0030). An optional top-level `sources:` map says where each value comes from. Its keys
  are a common limit (`cant.max`, `gauge.default`, an `x_` extension), a band's limit as
  `bands.<v_max_kmh>.<limit>` (`bands.160.radius.min`, the band's speed as the file writes it), a category's as
  `categories.<name>.<limit>`, a dated one as `dated.<YYYY-MM-DD>.<limit>` and a gauge as `gauges.<name>`. An entry is the reference as a string, or `{ref, typical, note}`; `typical: true` marks a value
  no cited source gives. `ref` is at most 200 characters, `note` 500, and a file holds at most 1024 entries. A key
  that names no value of the file is refused at its line with `sources.unknown_key`. A pack without `sources`
  hashes as before. `RulePack.limit_key(name, mode, speed)` gives the key a check compares against (the band's
  when the band defines the limit, else the common one) and `RulePack.source_of(key)` its entry.
- **`rules.details {hash}`** (T-266) gives a pack's name, description, modes, origin, its limits (`key`, `name`,
  `text` as written, `value` in SI or null for a value that is not a number, `unit`, `v_max_kmh` for a band,
  `source`, and `category` or `valid_from` for a category's or a dated one) and its gauges (`name`, `points`, `default`, `source`). Read-only; an unknown hash is `E_NOT_FOUND`.

| Limit | Unit | Read by |
|---|---|---|
| `radius.min` | m | `radius.min` |
| `cant.max` | mm | `cant.max` |
| `cant_deficiency.max` | mm | `cant_deficiency.max`, and the speed of a curve |
| `cant_excess.max` | mm | `cant_excess.max`, at the extension `x_min_speed_kmh` |
| `cant_ramp.max_gradient` | ‰ (mm of cant per m) | `cant_ramp.max_gradient` |
| `gradient.max` | ‰ | `gradient.max` |
| `vertical_radius.min` | m | `vertical_radius.min` |
| `element_length.min_curve` | m | `element_length.min_curve` |
| `element_length.min_straight` | m | `element_length.min_straight` |
| `track_spacing.min` | m | `track_spacing.min` |
| `track_spacing.max_search_m` | m | the pairing of `track_spacing.min` (default 10 m) |
| `clearance.min` | m | `clearance.gauge` (T-203): the least distance from an object to the gauge outline |
| `clash.tolerance` | m | `clash.objects` (T-203): the overlap two objects may have without a clash |
| `cut_slope.max`, `fill_slope.max` | ratio, rise per run (`1:2` is 0.5) | `earthworks.cut_slope`, `earthworks.fill_slope` (T-203 Part B) |
| `formation.min_width` | m | `earthworks.formation` (T-203 Part B) |
| `drainage_gradient.min` | ‰ | `drainage.gradient` (T-203 Part B) |
| `drainage.flat_length.max` | m | `drainage.gradient` (T-203 Part B) |
| `junction_spacing.min` | m | `junction.spacing` (T-203 Part B) |
| `catenary.stagger_m`, `catenary.max_offset_m`, `catenary.max_span_m`, `catenary.min_span_m` | m | the catenary and trolleybus layout rules (T-197, `systems.md`) |
| `platform.edge_offset_m`, `platform.height_above_rail_m` | m | the platform layout rule (T-197), when the rule's own `edge_offset` or `height_above_rail` has no value (T-261) |
| `track_spacing.station_min`, `radius.station.min`, `gradient.station.max` | m, m, ‰ | the checks of those names (T-285), within a design's station ranges |
| `radius.at_platform.min`, `radius.at_short_platform.min`, `platform.short_length.max` | m | `radius.at_platform.min` (T-285): the short platform's radius applies up to the length |
| `gradient.at_platform.max` | ‰ | `gradient.at_platform.max` (T-285) |
| `platform.edge_height.min`, `platform.edge_height.max` | m | `platform.edge_height` (T-285), above the top of rail |
| `platform.edge_offset.min`, `platform.edge_offset.min_curve` | m | `platform.edge_offset` (T-285), from the track's axis; the second one in a curve |
| `ballast.concrete.min_depth`, `ballast.timber.min_depth` | m | `ballast.depth` (T-285): concrete by the section's `sleeper_type` (`concrete_mono`, `concrete_twin`, `slab_block`); without one, a sleeper of 200 kg or more (T-292) |
| `ballast.min_crown` | m | `ballast.crown` (T-285) |
| `free_space.half_width`, `free_space.station_half_width`, `free_space.height`, `free_space.low_height` | m | `free_space.obstacle` (T-285): from the axis, up to the height; an object that stays below the low height, or that stands on a platform (T-304), is left out |
| `platform.safe_strip.min` | m | `platform.safe_strip` (T-304): from the platform's edge, for what stands on the platform |
| `track_end.buffer_stop_reach` | m | `track_end.buffer_stop` (T-285) |
| `crossing.max_speed`, `crossing.cross_only.max_speed` | km/h | `crossing.speed`, `crossing.protection` (T-285) |
| `crossing.angle.min` | degree | `crossing.angle` (T-285) |
| `crossing.road_width.min`, `crossing.equipment_distance.min` | m | `crossing.road_width`, `crossing.equipment_distance` (T-285) |
| `crossing.road_gradient.max`, `crossing.road_gradient.reach_m` | ‰, m | `crossing.road_gradient` (T-285) |
| `crossing.barrier_distance_m` | m | the level-crossing layout rule (T-197) |
| `signals.approach_distance_m` | m | the signal layout rule (T-197 Part B) |
| `signals.main.approach_distance_m`, `signals.shunting.approach_distance_m` | m | a signals rule that names its `signal_type` (T-261) |
| `cables.cover.min`, `cables.under_track_cover.min`, `cables.separation.min`, `cables.track_distance.min`, `cables.foundation_distance.min` | m | the cable checks (T-282, `cables.md`), read without a speed |

### The example packs

`coypu_design/rules/catalogue/` holds four example packs, one per mode family: heavy rail, tram, trolleybus
and service road. Their values are round and plausible. Each file opens with a comment saying it is an
example, not taken from any standard, and that the user's own pack governs. A project has **no active pack**
until the user picks one (`rules.set_active`) or imports their own (`rules.import`): with none, every check is
`not_checked`.

### The bundled packs (T-285)

`rules.list` also gives the rule packs of the catalogue packs bundled in `coypu_design/packs/`, with the source
`bundled`: their values name their sources. A bundled pack is stored in the project as it becomes active, as an
example pack is, and is listed once.

## Speed

The permitted speed of a curve is `V = sqrt(R · (D + I) / C)` in km/h, with `R` in m, the cant `D` and the cant
deficiency `I` in mm, and `C = 11.8` at a 1500 mm base (`C` scales with the base). It agrees with the shared
COYPU engine's `calculateSpeed` to 1e-12 relative.

A design without a line speed takes the speed of a curve from the pack: the fastest band whose
`cant_deficiency.max` permits a speed above the band before it, capped at that band's `v_max_kmh`. A straight
runs at the top band.

**The line speed (T-190).** A design may carry its own line speed, `line_speed_kmh`, set and cleared with
`design.set_line_speed` as one undoable command. It is stored in the design's row beside the design (the
`line_speed_kmh` member of the row's `data`, written only when there is one), so it changes neither the
geometry nor the design's content key, and `design.get` returns it. With a line speed every check of the design
reads it as the speed of each curve and straight: it chooses the band, and `cant_deficiency.max` measures
`C·V²/R − D` at it, so a curve too sharp for the line speed is an issue, which the speed the pack permits never
is. A value at or below 0, or above 400 km/h, is refused with the key `design.line_speed_refused` (args `value`
and `max`). The reply carries the live checks of the whole design. With no `cant_deficiency.max` the speed is unknown, and every band limit is
`not_checked` with the reason `cant_deficiency.max`. A check over a station range uses the arc's speed when
the range lies on one arc, and the straight speed otherwise.

## Checks

| Check | Family | Measures | Station range |
|---|---|---|---|
| `radius.min` | alignment | the arc radius | SC to CS |
| `cant.max` | alignment | the arc cant | SC to CS |
| `cant_deficiency.max` | alignment | `C·V²/R − D` at the curve speed | SC to CS |
| `cant_excess.max` | alignment | `D − C·V²/R` at `x_min_speed_kmh` | SC to CS |
| `cant_ramp.max_gradient` | alignment | `D/L` (linear), `1.5·D/L` (Bloss, its steepest) | the ramp |
| `gradient.max` | alignment | the tangent grade | between the vertical curves |
| `vertical_radius.min` | alignment | `2·half / |Δg|` | the vertical curve |
| `element_length.min_curve` | alignment | CS − SC | SC to CS |
| `element_length.min_straight` | alignment | the straight between two curves | ST to the next TS |
| `track_spacing.min` | clearance | the least distance to the partner track | one issue per run below the limit |
| `clearance.gauge` | clearance | an object's least signed distance to the widened gauge outline | the run of cuts below `clearance.min` |
| `clash.objects` | clashes | the penetration depth of two objects | where both stand on the design |
| `earthworks.cut_slope` | earthworks | a cut slope's rise per run | a run of sections steeper than `cut_slope.max` (full run) |
| `earthworks.fill_slope` | earthworks | a fill slope's rise per run | a run of sections steeper than `fill_slope.max` (full run) |
| `earthworks.formation` | earthworks | the width of the formation (its `formation` links) | a run narrower than `formation.min_width` (full run) |
| `drainage.gradient` | earthworks | the flat run of the formation or a side drain | a run flatter than `drainage_gradient.min` longer than `drainage.flat_length.max` (full run) |
| `earthworks.double_track` (T-261) | earthworks | the other track's real offset against the section's spacing | a run of sections more than 5 mm apart, a warning (full run, no pack limit) |
| `earthworks.target_missing` (T-262) | earthworks | the targets a section's points aim at (T-260) | a run of sections of one region that miss one target, a warning (full run, no pack limit) |
| `track.welded_radius` (T-320) | earthworks | the radius of a curve in welded rail | a run below one of the section's own radii (full run, no pack limit) |
| `junction.spacing` | alignment | the gap from the end of one junction to the start of the next on one track, street crossings left out (T-270) | a gap below `junction_spacing.min` |
| `junction.in_transition` | alignment | the overlap of a junction with a horizontal transition, a cant ramp or a vertical curve | any overlap over 1 mm (limit 0) |
| `junction.street_crossing_overlap` (T-270) | alignment | the overlap of a street crossing's extent on a rail track with another junction's there | any overlap over 1 mm (limit 0) |

**The building rules (T-285).** Each of these checks is **optional**: it runs where the active pack gives its
limit, and is silent, with no `not_checked`, where it does not. They run in the full run; those marked live also
run on a command's span.

| Check | Family | Measures | Station range |
|---|---|---|---|
| `track_spacing.station_min` | clearance | the distance to the partner track within a station range of either | a run below the limit |
| `radius.station.min` (live) | alignment | the radius within a station range | where it is below the limit |
| `gradient.station.max` (live) | alignment | the grade within a station range | where it is above the limit |
| `radius.at_platform.min` | alignment | the radius along a platform | where it is below the limit |
| `gradient.at_platform.max` | alignment | the grade along a platform | where it is above the limit |
| `platform.edge_height` | clearance | a platform edge's height above the top of rail | a run outside the limits |
| `platform.edge_offset` | clearance | a platform edge's distance from the axis, in the track plane | a run closer than the limit |
| `ballast.depth` | earthworks | the section's ballast under the sleeper | a run of sections thinner than the limit |
| `ballast.crown` | earthworks | the width of the section's ballast crown | a run of sections narrower than the limit |
| `free_space.obstacle` | clearance | an object's least distance from the axis, below the height | the object's cuts inside the space |
| `platform.safe_strip` | clearance | the least distance from the platform's edge of an object that stands on the platform | the object's cuts inside the strip |
| `track_end.buffer_stop` | clearance | a siding's free end with no object across the axis within the reach | the end |
| `crossing.speed` | alignment | the rail's line speed where a road crosses at grade | the crossing |
| `crossing.protection` | alignment | the line speed of a crossing with neither lights nor barriers | the crossing |
| `crossing.angle` | alignment | the angle of the two axes | the crossing |
| `crossing.road_width` | alignment | the clear width of the road | the crossing |
| `crossing.road_gradient` | alignment | the road's steepest grade within the reach of the axis | the crossing |
| `crossing.equipment_distance` | clearance | the distance of a crossing's object from the axis | the crossing |

**The drainage (T-330).** The nine checks of `drainage.md` are the family `drainage`. They run once in a full run, never
live, on the network of the variant, and none reads a limit. `drainage.gradient` is not one of them: it reads the
ditch of a corridor's section.

**The cables (T-317).** The seven checks of `cables.md` (`cable.shallow`, `cable.too_close`, `cable.near_track`,
`cable.near_foundation`, `cable.missing_end`, `cable.missing_track`, `cable.across_structure`) are the family
`cables`. They run once in a full run, never live, on the routes of the variant laid out on the ground. Each limit
is the strictest of the active packs of the designs' modes, read without a speed; its issues, its row of the report
and its source are of that pack. Where there are routes, a limit no pack gives is `not_checked` with `no_limit`. An
issue's stations are on the design its piece runs along, or on the nearest one; `args.route` is the route's name.

- **Tolerance.** A length is an issue 0.5 mm or more beyond its limit; a grade, an angle and a speed 1e-6.
- **Platforms** are those a platform rule placed and those a section draws (its `platform_edge` point).
- **A free end** is an end no junction joins of a design that is a siding by its category or that continues from
  a junction's leg. The end of any other design is where the model stops, not the track.
- **Level crossings.** A road design whose axis crosses a rail design's with less than 1 m between the two
  heights is a level crossing. A crossing placed by rule gives its protection (from the roles it places: a
  barrier, a light, else warning crosses) and its road width; one drawn as two axes counts as unprotected, and its
  road has the width of its own section there, or none.
- **The line speed.** The two speed checks need the design's own line speed; a design without one is not held to
  them.

**The track use (T-285).** `design.set_track_use {design_id, category, station_ranges}` sets a design's track
category and its station ranges together, as one undoable command. They are kept in the design's row beside the
design (the `category` and `station_ranges` members of the row's `data`, written only when there are some), so
the geometry and the content key do not change; `design.get` returns them. A range runs upwards within the
design, ranges that meet are joined, and they move with an edit as section regions do.

**Track spacing.** Two designs of one mode are a pair when one is derived from the other, or when their
boxes lie within `track_spacing.max_search_m`. The lower id of an underived pair, or the derived design, is
sampled every 5 m and at every key point of either design; each sample takes the perpendicular foot on the
other design and the limit of its own speed. A run of samples below the limit, less a 1 mm tolerance, is one
issue whose value is the least spacing and whose range runs between the last samples that met it. A junction's
generated legs are not paired with the tracks the junction joins, with its other legs, or with a design that
continues from one of its legs. A design that continues from a leg is paired with the junction's tracks and
compared only from the first sample where its spacing reaches the limit or stops growing (at most 1e-3 m per m,
over a step of at least 0.5 m), so a siding that turns parallel too close is an issue from there (T-252).

**Objects (T-203).** The object checks read `DocumentView.objects()`: placed and generated objects as world
boxes (each item's local bounds, kept by mesh key beside its mesh, placed by the object's pose), a platform
section as its extrusion profile swept over its stations, a bridge as its deck below the formation and a
tunnel as its lining ring, both swept over the structure's range. A generated object's `group` is its
generator; an object whose origin lies on another's attach point names it in `contacts`.

**Gauge.** Every object within 10 m of a design's axis is cut by the plane normal to the track at its ends,
every 1 m or less between them and at each box's centre, with the frame of `lrs.frames` (cant included). The
cut is compared with the outline `gauge.default` names, widened by `gauge.widening` at the cut's curvature
(on a straight, or without a widening, it is not widened; `args.widened` says which). A run of cuts closer
than `clearance.min`, or inside, is one issue: `objects` the object and the design, `value` the least signed
distance (negative inside), `key` `checks.gauge_infringement`.

What is cut is the outline of each primitive (T-292): an extrusion, a plate, a cylinder, a tube, a frustum, a
sphere and each segment of a sweep by its own corners (their convex hull), a box, a text and an imported model
by its box. The box is the fast first test. A solid that passes it is also cut at its corners' stations and
where its distance is least, so `value` is the least distance along the whole object to 0.2 mm, not the least
of the regular cuts. An object whose items are all `on_track` (`placement.md`), anchored on a design within
1.5 m of its axis, is not checked against that design, only against the others.

**Clash.** Pairs come from each design's station buckets, and from a 25 m world grid for objects near no
design (full runs only: such a clash has no stations and an empty `args.design`). Two boxes are measured by
the separating-axis test on all 15 axes; a box or a profile against a profile by cross-sections every 1 m or
less. A pair is an issue when its depth exceeds `clash.tolerance`, unless both share a `group` or either lists
the other in `contacts`: `objects` both, `value` the depth, `key` `checks.clash`. Two objects of one definition
are contacts too when the attach point `start` of one lies within 0.1 m of the `end` of the other, as two bays
of a railing that share a post (T-292). An `on_track` object makes no pair with the bridge that carries its
track.

**Earthworks and drainage (T-203 Part B).** They read the design's current corridor build (`corridor.build`,
T-179): the sections, their daylight links (`daylight.<side>.<cut|fill>.<j>`, code `slope`) and their formation
links (code `formation`). A design with no current build, or a stale one, reports `not_checked` with the reason
`checks.corridor_not_built` and never passes. Its `reason` is `corridor_not_built`, or since T-317 `corridor_stale`
for a build out of date and `no_terrain` while a terrain of the project is not available. T-261: the `not_checked` entry names the design in its
`objects`, one entry per design without a build. A design with no section regions of its own that another
active design's section binds as its other track is reported under the design that owns the regions, named
in `objects`, and only when that owner has no build; otherwise the owner's build covers it and it gives
nothing (`DocumentView.bound_by`).
- **Double track (T-261).** A section with an `other_track` (`sections.md`) places that track at its real
  offset at each station. For each section, `earthworks.double_track` compares that offset with where the
  section's `spacing` parameter would put it, on the named side: a run of sections where they differ by more
  than 5 mm (`SPACING_TOLERANCE_M`) is one warning on the design, valued at the largest difference, with the
  run's stations and `args {design, at, declared, real, role}`. A section that only binds a role is compared
  with its `track_spacing` parameter, on the left (T-317). It reads no pack limit. The assignment, the build, the
  section's view and `quantities.get` say the same in `notes` (`section.spacing_differs`,
  `section.spacing_not_followed`, `section.second_track_missing`, `section.second_track_left_out`), from the
  same facts (`coypu_design/sections/second_track.py`).
- **Welded rail in a curve (T-320).** Where the section's `welded_rail` is 1, `track.welded_radius` holds the alignment's
  own radius, in a transition too, against the section's parameters (`sections.md`): they depend on the sleeper, the
  rail and the spacing the section lays, so no pack gives them.
  - Below `radius_anchor_1`: an error, `check.track.welded_radius`.
  - Below `radius_anchor_2`, `radius_anchor_3` or `radius_heaped`: a note (`info`) that anchors are needed on every
    sleeper, every second or every third one, `check.track.welded_radius.anchor_1`, `.anchor_2` or `.anchor_3`.
  - On steel Y sleepers `radius_steel_y` is the only limit, and no anchors are asked for.
  - A region whose sleeper type, spacing or rail is not the one its section came with, while all the radii are, gets one note,
    `check.track.welded_radius.other_sleepers`: it names both, so that the radii are looked up again.
  - Each stretch is one issue, from where the radius passes the limit to where it leaves it, valued at its least radius.
  - A section with rails that lacks the parameters is `not_checked` with the reason `no_parameters`. Jointed track has nothing
    to check.
  - The second track of a double section is judged by its own radius at its own stations, and the issue names it, where
    it is a design with no section of its own.
- **Unmet targets (T-262).** A section whose point aims at a line that the section line does not meet there
  carries flag 64 and the section's names of the targets it missed (`CrossSection.missing_targets`). For each
  target name, `earthworks.target_missing` gives one warning per run of consecutive sections of one region
  that miss it, from the run's first station to its last, valued at the run's length in metres, with
  `args {design, target, region}` (the region counted from 1). These are the ranges `corridor.build` notes as
  `section.target_missing`, split by target and by region. A stretch without the second track a region binds is
  one more, with the role as the target (T-317). It reads no pack limit and reports nothing for a design without
  a build.
- **Slope convention.** A slope is its rise per run, `rise / run` in the section's own plane: a section file's
  `1:1.5` (rises 1 m in 1.5 m) is 0.667, and a pack's `cut_slope.max: 1:2` is 0.5. A slope is steeper than its
  limit when its rise per run is above the limit (by more than 1e-9). The formation template's `cut_slope` and
  `fill_slope` (`earthworks.py`) are horizontal : vertical, 1.5 meaning 1:1.5, so a template slope's rise per run
  is 1 over its value.
- **Formation width.** The offset between the outermost ends of a section's `formation` links, which the sweep
  builds the earthworks on; a width below `formation.min_width` is an issue.
- **Drainage level, per side.** Each side (`L`, `R`, from the link keys) has its own level: the lowest point of
  its `ditch` links when it has a ditch, else of its `formation` links on that side. The sides are never mixed.
  Between neighbouring sections a side's level changes at `|Δh| / Δs` per mille; a run of gaps below
  `drainage_gradient.min` that is longer than `drainage.flat_length.max` is one issue on that side, valued at its
  length, with `side` in its args. A section with no ground or inside a structure's cleared range breaks a run,
  and so does a side that daylights in fill there (a `daylight.<side>.fill.<j>` link), since fill drains over
  its slope (ADR 0021, 2026-12-20).
- **Junctions.** The junction checks read each junction's extent on its tracks, from its record (a crossover is
  on both of its tracks). Spacing is the gap from the end of one junction to the start of the next on one
  track; a junction in a transition overlaps a clothoid, cubic parabola or Bloss curve, a cant ramp (an interval
  over which the cant changes) or a vertical curve (its station ± half its length). A street crossing (a
  junction one of whose tracks is a street) takes no part in the spacing; its extent on a rail track
  overlapping another junction's there is `junction.street_crossing_overlap` (ADR 0021, 2026-12-22).
- **Not span-local.** The earthworks and drainage checks run only in the full run; the junction checks run live.

## Issues

| Field | Meaning |
|---|---|
| `id` | the first 16 hex digits of SHA-256 over `[check, sorted objects, floor(s_from / 10 m)]` |
| `check`, `family`, `severity`, `key`, `args` | what was found; `key` is `check.<check>` (`checks.gauge_infringement` and `checks.clash` for the object checks) and `args` fill its message |
| `objects` | the ids of the designs involved, sorted; an object check's object and design, or its two objects |
| `s_from`, `s_to` | the station range, in metres, on the design `args.design` |
| `value`, `limit`, `unit` | what was measured, against what |
| `rule` | the `sources` key of the pack entry the issue is compared against (T-266): `cant.max`, `bands.160.radius.min`, `gauges.ep_2_2_45` for a gauge infringement; `""` for an issue of no pack limit |
| `source`, `typical`, `source_note` | that entry in the pack that checked the issue's mode: the reference, whether the value is typical, the note; empty when the pack names no source |

The id stays the same while the issue stays in its 10 m bucket: an edit elsewhere, or a shift of less than the
bucket, keeps it, and with it the issue's note. When two issues of one check and objects start in one bucket,
the later ones in station order hash their bucket as `<bucket>#1`, `<bucket>#2`, so every id is unique. Every
issue is an `error`, except one against a `typical` limit, which is a `warning` (T-285; the tolerances
`clearance.min` and `clash.tolerance` are settings, not rule values, and make no warning), and an existing
condition (ADR 0021 §2, T-252): an issue of a check that reads only
alignment designs, all of whose objects are `existing` designs, is a `warning` with `existing: true` in its
`args`, and the same id, key, value and limit.

A **note** (`checks.note`) is an `issue_note` entity keyed by the issue id: up to 2000 characters of text and
an `accepted` flag. An empty, unaccepted note removes it. Notes are undoable and survive every rerun.

## When checks run

- **Live.** Each design command (`design.*`) checks the span it changed after the edit, plus the whole of any
  design it created, derived or detached, and returns `checks: {issues_in_span, not_checked, ranges}` in its
  reply. A placement, generator or structure command (`object.*`, `generator.*`, `structure.*`, T-203) does
  the same over the station ranges of the objects it touched, before and after it, on every design they come
  near. `ranges` lists what was checked as `{design_id, s_from, s_to}`.
  A span-local run gives exactly the issues of a full run that meet the span. A failure of a live check is
  logged and leaves the command's own reply intact.
- **Full.** `checks.run {job_id}` runs every check over the active designs in a worker thread, with
  `job.progress` per design. It is cancelled between designs and between chunks of spacing samples; a
  cancelled run records nothing. The result is cached by document revision: a second run at one revision is
  answered from the cache.
- **Report.** A full run also keeps one row for each rule (`CheckResult.rules`, `checks/outcomes.py`, T-293), and
  `checks.report` serves them: the check, the pack's entry with its limit and source, the worst value measured
  and its place, the issues, and the result `passed`, `issue` or `not_checked` with its reason. The checks say
  what they measured through `Context.measured` or `Context.applied`; a check that says neither has rows only
  for its issues, and else reads as not checked. A live run keeps no rows. `checks.export_report` writes the rows
  as XLSX or PDF.
- **Reading.** `checks.issues` filters the last full run by mode, family, severity or object, and says `stale`
  when the document has changed since. After a run the server sends `checks.updated {revision,
  counts_by_severity}`.

Budgets: a live check of a 2 km span of Kralupy takes at most 30 ms (median); a full run over Kralupy and a
derived track at most 2 s; a cancel is answered within 0.5 s. With the example systems on two tracks (T-203:
catenary, signals, platforms and a bridge), a live gauge and clash check of a 2 km span stays within 30 ms
(median), the full run within 2 s, and a placement commit with its live checks within 300 ms.
