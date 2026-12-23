# T-280 — Level crossings: a complete crossing by rule, generic and Czech (backend, client)

**Milestone:** Phase 4, assets. **Depends on:** T-197 (systems), T-270 (streets), T-273 (geometry). **ADRs:** 0016, 0021, 0022, 0030.
**Estimate:** large, L.

## Context

The crossing rule places a deck and two bare barrier arms. A crossing in a design also has its warning crosses, lights,
half or full barriers, road signs before it, road markings, a technology cabinet, and its geometry has limits to check.

## Contract

1. **The rule kind `crossing` grows** (a rule file of today keeps working):
   - **protection**: `crosses` (warning crosses only), `lights`, `lights_half_barriers`, `lights_full_barriers`,
     `gates_pedestrian`; several tracks are one crossing, from the first to the last rail;
   - **deck** by type: rubber panels, concrete panels, timber, asphalt with flange grooves; its panels, edge beams and
     ramps follow the road's angle and both road widths; flangeways stay open;
   - **per approach**: a warning cross (one or more tracks), the light box, the barrier's machine and arm with stripes and
     lamps, by the road's side and the distances of the rule pack; a mirrored set on the other side for wide roads;
   - **road signs before it**: the warning sign and the three distance boards at their distances, a stop line, a no
     overtaking line; roads shorter than a distance skip that sign and say so;
   - a technology cabinet beside the track; whistle boards on the track where the rule asks.
2. **Barriers move.** An object parameter `closed` (0 to 1) sets the arm's angle; in playback the crossing closes before
   the train arrives by a warning time and opens after it, lights flashing in turn (client only, from the run's stations; no
   document change). A switch in the settings of the playback turns it off.
3. **Checks**, limits from the rule pack: the angle of the crossing; the road's width and gradient on both approaches;
   the clear distance of barrier, cross and light from the track; the sight triangle for a crossing without lights:
   the length needed from the line speed and a road vehicle's time, against terrain, structures and trees where known,
   drawn on the plan when the crossing is selected; a platform or a turnout inside the crossing.
4. **Items**, built from T-273's primitives and materials, detailed enough to look at from the road: generic ones in the
   built-in catalogue; the Czech set in the Czech pack with sizes, colours and sources from the research notes.
5. **Interface**: "Level crossing…" on the Model tab: click a road and track intersection (candidates are marked), choose
   the protection, see the ghost, place; the Inspector edits it as one thing; the systems group in the Layers panel.
6. IFC classes and quantities for deck, barriers, signs, lights, cabinet.

## Acceptance criteria

1. Positions on a skew crossing (60°) of two tracks and a road against hand formulas within 1 mm; mirrored approaches; one
   undo step; a rule of today's form gives today's objects.
2. The checks fire and stay quiet at each limit's two sides; the sight triangle against the formula on flat ground and
   behind a hill.
3. The playback closing times against the run's times.
4. A capture `level_crossing_1280`: a road user's view, the driver's view, the plan with the sight triangle, a crossing
   closing with a train.

## Out of scope

Interlocking logic; tram and street crossings (T-270).

## As built

- **Rule.** `coypu_design/systems/level_crossing.py` runs when the rule or its generator names a `protection`; without
  one `crossings.py` runs as before, so a rule file and a generator of T-197 give the same objects. The inputs gained
  `protection` and `deck_type`, the rule file the same two keys; roles, lengths and times are optional parameters with
  defaults (`DEFAULTS`). The example is `example_level_crossing.yaml`.
- **Clearances** are square to the outer track: centres stand at the greater of the pack's `crossing.barrier_distance_m` (4 m when it has
  none) and `crossing.equipment_distance.min`, plus `BODY_M` (0.6 m), so no part of a post, light or arm is nearer than the limit. On a skew road each approach is solved for all its
  laterals and takes the furthest.
- **The road's strip** leaves out the stations between the ramps' starts (`alignment.paved_widths`: `level_crossings`), so
  the flangeways stay open.
- **Methods.** `crossing.candidates` (where roads cross tracks, tracks met within 15 m of the road as one place) and
  `crossing.sight` (the triangles), both read only.
- **Sight.** Length = line speed × the rule's `clear_time`, which holds the reaction. The ray is tested against the ground
  except within 6 m of either end. The ground only: structures, trees and buildings are not looked at.
- **Moving parts.** The arm is its own item with a pivot at its origin. `CrossingPlayback` draws the arm's one mesh in one
  node per arm, turned about its x axis, and the object layer leaves that object out meanwhile (`set_drawn_elsewhere` by
  owner). Two lens discs per light are lit in turn. No mesh is made per angle and the document does not change. The switch is
  a toggle on the playback bar, there while the run meets a crossing.
- **Layers.** A crossing's parts are one row, "Level crossings", under Objects.
- **Items.** 21 generic in the built-in catalogue, 8 Czech and one rule (`cz_level_crossing`) in the Czech pack; the
  limits it reads are T-285's. Prices and work breakdown lines for the generic ones.
- **Not in this task.** The checks and their limits (contract 3 except the sight triangle) are T-285; the street sign items
  are T-287: a project's rule names them under `places`.
- **Cut.** Lamps on the barrier arm that light up; a number plate on the Czech cross; the crossing board for the driver
  (T-281); the sight triangle against structures, trees and buildings.
