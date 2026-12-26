# T-320: Sections that change along the track

**Milestone:** Phase 4, engineering. **Depends on:** T-261, T-262, T-303, T-317. **ADR:** 0018. **Closes:** F535, F536, F541.
The user's decision of 2026-12-26: a predefined section keeps editable parameters, a parameter may change gradually along the track, two
separate ballast beds are a choice that comes in gradually, and the bed's shape follows the curve, the welded rail and the sleeper.
This is the backend. T-321 builds the editor against the same contract at the same time, T-322 changes how volumes are counted.

## Contract, in this order (cut from the end)

1. **Fast first (F541).** A section that depends on the station (the real spacing, a station variable, and from now on a value along the
   track) is resolved for many stations at once, not once per station. Results of every existing design stay equal: to the bit where no
   arithmetic is reordered, else to 1e-12 m. Kralupy's double track at scale 1: at most 6.5 s at 1 m (now 10), at most 3.5 s spaced
   adaptively (now 7.3). A cancel is answered within 0.1 s.
2. **Values along the track.** A region gives a parameter a table of stations and values:
   - `SectionRegionDTO.parameter_profiles: dict[str, tuple[ProfilePointDTO, ...]] = {}`, `ProfilePointDTO(station: float, value: str)`.
     `value` is an expression without names, with its unit, as the file writes it (`1.7 m`, `5 %`, `1:1.5`, `0.5`).
   - Between two points the value is linear in the evaluated number; before the first and after the last point it stays. 1 to 200 points,
     stations strictly rising. A point outside the region is kept and counts.
   - Every parameter that is computed from it follows, and so do points, areas, quantities, daylight and checks.
   - Refused, each with a keyed message: an unknown parameter; one that is also in `parameter_overrides`; the spacing parameter of
     `other_track` (it follows the real track); a parameter that names a type; another dimension; stations that do not rise.
   - Stored with the region's row under `parameter_profiles` only when there is one, so older rows and files stay as they are. It
     travels wherever overrides do: split, merge and copy of regions, variants, history, recipes, recalculation of stale corridors.
   - Its points are key stations of the sweep, and a stretch where a value changes is never spaced coarsely. The transition of two
     regions (`transition_m`) blends the values as they are at the station.
3. **The curve's radius.** A new station variable `curve_radius`: the local radius in metres, 0 on a straight, by the same rule as
   `curve_side`. In a transition curve it is the radius at that station.
4. **Steps that come in gradually.** A section file may say `ease: {<parameter>: <length>}`. Such a parameter's value may step along the
   track; the step is spread over that length, on the side where the shape is the smaller one, so the full shape stands wherever the
   parameter asks for it. Overlapping ramps take the larger value.
5. **One bed or two.** The double sections take `bed_split` from 0 (one bed) to 1 (two beds, each with its own crown and slope). Between
   them the notch opens gradually: the inner edge of each crown moves from the middle to its own crown's width, and its slope runs down
   until it meets the other bed's slope or the formation. Every value between is a valid shape without a gap or an overlap.
   The default keeps today's rule (two beds beyond `common_bed_to`), and an override or a table over stations sets it freely.
6. **Two beds in cant (F536).** Between the tracks the higher bed runs down with the ballast slope onto the lower bed's crown. No vertical
   step is left, at any cant and any difference of the tracks' levels.
7. **The bed in a curve.** The heavy-rail sections take these parameters:

   | Parameter | Means |
   |---|---|
   | `welded_rail` | 1 for welded rail without joints, 0 for jointed track |
   | `bed_widening`, `bed_heaping` | how much the outer crown is widened, and how much its edge is raised |
   | `radius_basic` | at this radius and above, the basic bed |
   | `radius_widened` | from here to `radius_basic` the outer crown is widened; below it, also raised |
   | `radius_heaped`, `radius_anchor_3`, `radius_anchor_2`, `radius_anchor_1` | the least radius without sleeper anchors, and with an anchor on every third, every second and every sleeper |
   | `bed_run_out` | the length over which one shape changes into the next |

   Widening and raising stand on the outer side only, and only with `welded_rail` 1 and a sleeper that takes them. The raised crown
   rises from the sleeper's end to its edge. In cant the inner crown beyond the sleeper's end lies level. The formation keeps its path
   (`moves_with`). The Czech sections get their sources' numbers, each with its source. The built-in examples get the parameters
   with values that leave their shape as it is.
8. **A check** `track.welded_radius`: where `welded_rail` is 1, a curve below `radius_anchor_1` is an error, one that needs anchors is a
   note that says on which sleepers, each with its stations. A section without these parameters is not checked and says so.

## Limits

- Pure packages stay pure. No rail-only word enters `kernel.lrs` or the generic evaluator: beds are section files, not code.
- The volumes of designs that use none of this do not change. A Czech section in a curve or in cant changes by contracts 6 and 7: every
  such change is listed with its size and its cause.
- Goldens change only through their tools, each change explained.

## Acceptance criteria

1. One test per contract point that fails at the base, with volumes checked against polygons computed in the test by other means.
2. A property test over every shipped section: cant −150 to 150 mm, spacing 3.5 to 12 m, `bed_split` 0 to 1, radius 150 m to straight on
   either hand: no gap, no overlap over 1 cm², no vertical face in the bed, continuity (a small change of any input moves the area by a
   small amount).
3. The timing of contract 1 at `COYPU_TIMING_SCALE` 1, before and after.
4. `docs/data-contracts/sections.md`, ADR 0018 (amended) and the packs' README describe what is built. Chapter 22 is T-321's.

## Verification

The section, corridor, quantity, drawing and IFC tests, the accuracy tests, both scenarios, the lint, the dependency and the catalogue gates.

## Report back

The table of changed volumes; the timings; what an editor must know that the contract does not say.

## As built

1. **Fast.** `sections/rows.py` evaluates an expression for a block of stations in arrays, equal to the bit to one station alone;
   `schema.RowResolver` resolves a section so, and `evaluate.py` places, groups and measures a chunk of 512 stations at once. The
   names of a section's points and links are shared between sections. `kernel.lrs.project_xy` finds its seeds without a third array.
   Kralupy's example double track goes from 9.5 to 6.5 s at 1 m and from 6.6 to 3.8 s adaptive, the Czech one from 10.8 to 7.0 and from 7.7 to 3.5 s
   (medians of three, other work on the PC). `corridor.section` takes 29 to 34 ms on a double (41 to 49 before) and 13 to 16 on a single (12 before). A single track takes 6 to 20 % longer, for its new points. The arithmetic gives the old results, to the bit.
2. **Values along the track.** `sections/profiles.py` holds the tables, their refusals (`section.profile_*`) and the ramps. The document's
   `RegionRecord.profiles` carries them, so every command, variant and undo step that copies a record copies them. A design edit moves the points
   with the ground (`design_commands.follow_regions`). A region's quantities are means along it (`quantities/along.py`), and a split by km shares each by its own course. An edited table
   rebuilds only the stations whose values changed. A section in a transition is built again when the region before it changed; before, it was not.
3. **`curve_radius`** is a fourth station variable; the names are reserved in every section file.
4. **`ease`** gives one length per parameter and region, read with the station variables at 0. A value the region sets itself is not eased.
5. **Three general rules** in a section file carry contracts 5 to 7, and the evaluator knows no ballast: `tilt: {rising, falling}`, `falls_to:
   {component, point, back?}` and `ends_at: [components]` (`sections.md`). A link closed onto one point keeps its key; its surface ends in a triangle.
   - **One bed or two.** `bed_split` is a parameter of the three double sections. Its default is 0 up to `common_bed_to` and 1 beyond it.
   - **Two beds in cant.** The higher bed keeps its own crown and falls with the ballast slope onto the lower one, whose level is carried on to it.
   - **In a curve.** The ten parameters of contract 7 stand in every ballasted section. The Czech ones take their values, each with its
     source, from their own sleeper, rail and spacing; the examples have `welded_rail` 0. The crown has a point at the sleeper's end.
   - The Czech slopes keep 1:1.25 against the level in cant; before, they turned with the track. In the station sections only the open side changes.
   - The two example sections have new content hashes, named by scenario 1's recipe, the smoke recipe and the guide for assistants.
6. **`track.welded_radius`** (`checks/welded.py`) reads the radius every metre: an error, or a note per anchor pattern with the stations where the
   radius passes the limit. A railed section without the parameters is `not_checked` with the new reason `no_parameters`. Steel Y sleepers have
   `radius_steel_y`. Where the sleepers, spacing or rail are changed and the radii are not, one note per region says so.
7. **Changed volumes.** Every section that is not Czech keeps cut and fill to the bit; the ballast of the example with two tracks changes in cant by
   up to 0.5 %, and elsewhere by at most 7.3e-5 m² a section. The Czech sections change below 480 m (or their own radius) and in cant: over Kralupy the fill grows by 0.06 to 0.16 %, the ballast by 0.2 to 0.7 %.
8. **The drawn bed is the section's** (second hand-in). `track/beds.py` gives the outline of a `ballast` area at each ring of the track mesh, for the section's
   own track and its second one, through `evaluate.place_sections`: the evaluator without daylight and ground. It evaluates the section at nodes at most 10 m apart, finer where
   the outline does not run straight between them, and both tracks read the same nodes (`track/bed_shapes.py`): within 0.5 mm of the section at every ring. Kralupy's track has 22 % more triangles in as many draw calls. `TrackRangeDTO.beds_key` tells the client of a change that no plain size shows.
9. **Each track's own radius.** `other_curve_side` and `other_curve_radius` are two more station variables, and the double sections' second bed reads them.
   `track.welded_radius` judges a second track at its own stations and names it, where it is a design with no section of its own.
10. **The search for the ramps** reads the whole region, so what it finds is kept for the next design of the same track (`evaluate._Kept`). A section asked for
    before that searches only near its station, with the same result to the bit. A build looks for a cancel during all of it. It takes the second track's stations from nodes 10 m apart, exact to a few millimetres.
11. **A slope that changes along the track** is placed once and only its daylight rule is split: 200 m of it add under 1 s to Kralupy's build, for 2.2 s before.
    Paved widths are cut at a table's points and where a side moves by 0.1 m. A junction's bearer bed reads its shoulder at each row.
12. **Known.** The tilt of the formation in a single Czech section still turns in one step at a transition's start.
