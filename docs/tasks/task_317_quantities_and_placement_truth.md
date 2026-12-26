# T-317: Quantities and placement that tell the truth

**Milestone:** Phase 4, engineering. **Depends on:** T-297, T-303, T-304. **Closes:** F470, F472, F477, F478, F480, F482, F456, F459.
The audits of T-302 to T-304 left eight places where a number or a position is wrong or silent. An engineer who finds one of them stops trusting the rest.

## Contract, in this order (cut from the end)

1. **F470. A missing corridor is said.** A design with a section but no built corridor is named in the quantities (its own row state, in the reply, the panel, XLSX and PDF) and by the checks, instead of being left out or blamed on the terrain.
2. **F477. No ballast twice.** The built-in double section's two beds meet in one shared middle point, as the Czech double does. A test over every built-in and pack section: no two areas of one section overlap by more than 1 cm² at any cant from -150 to 150 mm.
3. **F478. The formation widens in a canted curve.** The path beside the track keeps the width it has on straight track, on the outer side too: the formation's edge, the ditch and the cable trough move out with the ballast's toe. Decided so because the path is a working space, not a leftover. The slopes and the formation's crossfall stay. The quantities follow. Chapter 22 and the pack's README say it.
4. **F480. Signals and boards along a platform** stand behind its rear edge when the platform is narrower than 6 m, else at the nearer end of the platform; the rule says which. Never inside the platform, never on its warning strip.
5. **F472. One answer about missing terrain.** Structures, placed objects, corridors and quantities use one function for "is the ground here known", and report the same state when one of several terrain sources is unavailable.
6. **F482. Rules look again.** A rule whose surroundings changed since it ran (a track beside it, a platform, a structure) is marked out of date with the reason, and one command runs all such rules again, in one undo step. A portal's mast offset is measured from the outermost track it spans.
7. **F456. The Czech pack's wires meet their cantilevers**, proven by T-300's test over the pack's rules; mend what does not.
8. **F459. The checks of cables join the check run** and its report, with their limits and sources.

## Limits

- Golden files change only through `tools/make_golden.py`; each change is listed with its reason and size.
- Values and sources of the Czech pack stay as they are; a missing value is reported, not made up.
- Speed: a corridor of 10 km and a check run of the sample project take at most 5 % longer.

## Acceptance criteria

1. One test per finding that fails at the base.
2. A table in the report: quantities of the sample tram line and of the Czech double-track example before and after, with the cause of each difference.
3. Chapters 17, 20, 22 and 24 (en, cs) where they describe the changed behaviour.

## As built

1. **F470.** `quantity_jobs` lists a design with regions and no current corridor in `not_measured` as `<design>/corridor`, reason `corridor_not_built` or
   `corridor_stale`, or as `<design>/earthworks`, `no_terrain`. The panel, the workbook, the PDF and a quantity table on a sheet show the row; the estimate
   lacks its layers. The earthworks checks give the same three reasons in `not_checked`, and `sections.corridor_reason` is the one source of them.
2. **F477.** `heavy_rail_ballasted_double` meets its second bed halfway; the two formations share one ridge at any difference of the tracks' levels (`meets: {component, point}`, in the Czech doubles too). Its `track_spacing` follows the bound
   track on either side (`side: either`). `test_section_overlaps.py` sweeps every section that ships, at cants of 0 to 150 mm to either hand. It also found the cable
   trough inside the Czech sub-ballast (0.096 to 0.100 m² of each section) and the platform's body inside the station sections' layers; both are outlined apart now.
3. **F478.** A section's point may say `moves_with: {component, point}` (`section_1.schema.json`). `evaluate._shift` places the leader with the station's cant and
   without, and moves the point out by the difference; never inwards. Ditch, trough and daylight follow, because they are attached to it. Without
   cant the numbers are those of before, bit for bit. A formation edge of the built-in single section goes from 3.5 m to 4.31 m at 150 mm, of the Czech one
   from 3.0 m to 3.50 m.
4. **F480.** `free_space.py` puts signals, boards and posts behind the rear edge of a platform narrower than `WIDE_PLATFORM_M` (6 m), else 0.5 m past its
   nearer end; `moved` says `rule.behind_platform` or `rule.platform_end`. Posts always stand behind.
5. **F472.** `sections.known_ground` and `sections.ground_unknown` answer for structures, objects, cables, crossings, drawings and the IFC file. While a terrain
   is not available none of them reads the ground that is left, and the note is `ground.terrain_not_available`. A design's start, the bands, the labels'
   names and the ground line of the profile still show the ground that is left: they measure nothing.
6. **F482.** Each run of a rule stamps its generator with digests of what lies beside its tracks (`rule_surroundings.py`, `GeneratorRecord.around`).
   `object.list` compares them and gives `outdated` with `track`, `platform` or `structure`; `generator.rerun_outdated` runs those rules as one entry. The
   Inspector says it and has the button; the Systems group has **Rerun (n)** while there is one. A portal's `mast_offset` counts from the outermost track.
7. **F456.** The Czech cantilever's arm did not reach the wire where the mast's offset or the stagger differed from the item's own. The assembly
   takes `wire_offset`, and the arm is as long as the offset and the stagger ask. `test_rule_catenary_pack.py` runs T-300's test over the pack's rules on
   straight, curve, cant and both sides.
8. **F459.** `checks/cables.py` runs the seven checks of `cables/checks.py` as the family `cables` of a full run, with the strictest limit of the active packs
   and its source. The Czech packs give no cable limit, so a project with cables shows five rows "not checked".

**The double sections, second repair (2026-12-26).** (1) The two Czech doubles have an `other_track` block with `side: either`: side, spacing, level
and cant are the bound track's. (2) Where the bound track is missing, `evaluate.py` resolves the section with a spacing of 0 and lays the
second track's components on the section's own track, so one track is laid and every area and slot keeps its code; `sweep.py` adds the track's end
as a station. (3) `common_bed_to`, `extend_to.within` and a link's `when` make two beds beyond the spacing where they no longer touch.
(4) `sections/second_track.py` finds the facts; the assignment, the build, the section's view, `quantities.get` and the check run
say them. `test_double_track_volumes.py` compares with polygons of its own, `test_second_track_said.py` holds the sentences. Left: under cant
two beds at different levels still meet in a vertical step in the drawn section.

**Left.** Platforms drawn by a station section are not seen by rule 4. `earthworks.double_track` and `earthworks.target_missing` give nothing without a build, as
before. The two-track portal placed by hand has its droppers over the track's axis, not at the stagger; no rule of the pack places it.
