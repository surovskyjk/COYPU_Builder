# T-292 — Checks that measure the object, not its box

**Milestone:** Phase 4, rules. **Findings:** F431, F437, F439, F442, F421, F378 (its false reports). **Depends on:** T-285 to T-287. **ADRs:** 0022, 0030.

## Contract, in this order (cut from the end)

1. **The outline (F431).** The track gauge check measures the item's own geometry in the plane across the track (the convex outline per primitive, not
   one box for the whole item), along the item's length. A ramp beside a skew crossing that is clear is not reported; one that is not clear is, with the
   right distance to 1 mm. The box stays as a fast first test. Give the cost for 1 000 objects before and after.
2. **Meant to stand on the track (F437).** An item may say `on_track: true` (buffer stops, wheel stops, crossing panels, track magnets and the like);
   the gauge and clash checks skip it against the track it stands on, and still check it against a neighbour track.
3. **Rule-placed furniture keeps clear (F439)** of masts, stairs, railings, signs and other furniture already there: move along the platform by up to half
   the spacing, else leave it out and say so in the result; railing bays share one post.
4. **Gradient boards (F442).** `gradient_from` in the signs rule: the least gradient that gets a board, and a board at each change of gradient beyond it.
5. **Sleeper type (F421).** The ballast check uses the section's `sleeper_type`, and the mass only without one.

## Acceptance criteria

1. Tests by formula for 1 (skew angles 0, 30 and 60°, a cylinder, a rotated plate), 2 to 5; the existing check tests pass, and each changed count in the
   scenarios' expected files is explained in the report (`-m scenario` once).
2. No new false report on the two scenarios and the sample project; the numbers of issues before and after in a table.

## As built

**1. The outline.** `checks/solids.py` gives each primitive its corners as convex solids (`primitive_corners`; one per segment of a sweep),
and a box carries them as its `hull`. `checks/clearance.py` keeps the test by boxes first. What passes it goes to `checks/measure.py`:
`Solids.floor` is a lower bound of a solid's distance from its corners alone, so most are cut nowhere. The others are cut at the
regular stations and at their corners' stations, and `solids.refined` finds the least distance between them: outside a convex part of
the outline the distance is convex along the track, so the slopes beside a gap bound it. The search ends within 0.2 mm. An outline that is
not convex is measured by its convex parts (`convex_parts`). A box, a text and an imported model are still measured as their box.
The cross-section's cuts, the free space and the equipment distance of a crossing use the same corners. The clash check still uses boxes.

Cost of the gauge check, 1 000 objects on a line with a curve of 300 m radius, one run on the development machine:

| Scene | Boxes | Before | After | Issues before and after |
|---|---|---|---|---|
| wayside items 3 m from the axis | 12 600 | 367 ms | 390 ms | 0 and 0 |
| the same items 2.2 m from the axis, many inside the gauge | 12 600 | 7.9 s | 9.9 s | 293 and 293 |
| turned ramps beside the track | 1 000 | 4.0 s | 5.3 s | 206 and 206 |

**2. On the track.** `on_track: true` in `coypu/item/1`: the buffer stops, the wheel stop and the five crossing decks. An object has
`CheckObject.on_track` when all its items say so and its anchor lies within 1.5 m of the axis. The gauge check and the cross-section skip it
on that design, and the clash check skips it against the bridge that carries the design. A tunnel's lining still counts.

**3. Furniture.** `platform_obstacles.standing_on` gives what stands on the platform to the run as `RuleInputs.standing`. An item moves by at
most half its spacing, else it is `not_placed` with `rule.furniture_blocked {within, station}`. The signs run before the furniture now,
so it keeps clear of a platform's new name boards. A move within the limit is not reported. An object placed later does not run the
furniture again. Two railing bays touch when `start` and `end` lie within 0.1 m, and the attach point `end` lies on the last post, so a bay
snapped to it shares the post.

**4. Gradient boards.** `gradient_from` is an optional plain number of the signs rule. `cz_line_signs` places gradient boards from 5.1 ‰.

**5. Sleeper type.** `concrete_mono`, `concrete_twin` and `slab_block` take the concrete limit, the others the timber limit; `none` or no type
goes by the mass.

**The projects.** `checks.run` gives the same issues, values and stations before and after, so no expected file changed:

| Project | Before | After |
|---|---|---|
| scenario 1 | 4 warnings | 4 warnings |
| scenario 2 | none | none |
| the building rules' sample | 3 errors | 3 errors |
