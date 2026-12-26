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
