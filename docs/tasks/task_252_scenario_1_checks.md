# T-252 — Scenario 1's checks: existing conditions, tracks a junction joins, and the scenario's inputs (backend)

**Milestone:** P4.M4 Presentation and VR, the MVP exit (D41, scenario 1). **Depends on:** T-241 A.
**ADRs:** 0021 (rules and checks, amended 2026-12-20: existing conditions, tracks a junction joins), 0015, 0018,
0020, 0028.
**Estimate:** medium, M, 6–8 h.

## Context

D41's first scenario says "Checks pass." T-241 A's build of scenario 1 ends with 43 errors and no warning. Its
criterion 3 (zero errors) is a strict `xfail`, and the README lists each error (F253). The limits are the example
pack's, and they stay as they are. The errors fall into three groups:

- **The product's rules** report what is not a fault:
  - `track_spacing.min` (7): the spacing check compares a junction's legs with the tracks the junction joins,
    and a siding with the track its turnout leaves, where they must be close.
  - `element_length.min_straight` (2): the crossovers' 2.99 m straight between their two turnouts is the
    junction family's geometry, not the line's.
  - `clearance.gauge` (1): the buffer stop stands inside the siding's gauge, as a buffer stop does.
- **The existing line** is not the project's design. Its own short elements and its cant deficiency at the
  scenario's line speed are conditions the project finds, not faults it makes:
  - `element_length.min_straight` (3) and `.min_curve` (2) on the existing track;
  - the existing track's part of `cant_deficiency.max`.
- **The scenario's inputs:**
  - The fixture has no cant, and the line speed of 80 km/h needs cant on curves of about 300 m. The second track
    takes its cant from the existing one (ADR 0015 §8), so it has none either (`cant_deficiency.max` on the
    second track).
  - The second track inherits two short elements from the existing one: a 3.47 m straight and a 19.86 m arc.
  - The two bridges' decks are 9 m wide on tracks 4 m apart, so they overlap by 2 m (`clash.objects`).
  - The double-track formation's ditches follow the flat existing profile, so they are flatter than 2 ‰ for
    366 to 1055 m (`drainage.gradient`, 12).

ADR 0021 is amended on 2026-12-20 with the two rules this task builds (contracts 1 and 2).

## Deliverables

- `backend/packages/design/src/coypu_design/checks/`: the registry's run (contract 1), `spacing.py` and
  `alignment.py` (contract 2), `earthworks.py` (contract 3's fill rule), with the tests beside each.
- The built-in double-track section's file (contract 3's `ditch_depth`).
- `backend/tests/fixtures/scenarios/scenario_1/`: `recipe.yaml`, `README.md` (the checks and the inputs),
  `expected.json`, and any file contract 3 adds there.
- `backend/tests/test_scenario_1.py`: criterion 3's `xfail` removed; the warnings' list read from the README.
- The synthetic bridge family in the design package's catalogue, only if contract 3's bridges need a parameter.
- `docs/protocol/ipc.md` and `docs/protocol/messages.md` (regenerated) if a key or an argument is added.

## Contract

1. **Existing conditions (ADR 0021, 2026-12-20).**
   - A finding of a check that reads only alignment designs (`Check.reads == {"alignment_design"}`), whose objects
     are all `existing` designs, is a `warning`, with `existing: true` in its args. Its key, id, value and limit are
     unchanged.
   - Checks that read anything else keep their severity, whatever the status of their objects: corridors,
     earthworks, drainage, objects, structures, junctions. A track spacing between an existing and a new track
     is an error as before.
   - The rule applies in one place, where a check's issues are collected, so the live checks and the full run
     agree. It reads the status of each design at the revision checked.
   - The client's issue list needs no change: it shows a warning as a warning. The `existing` argument is for
     the BCF export and later filters.
2. **Tracks a junction joins (ADR 0021, 2026-12-20).**
   - **Spacing.** A junction's generated legs are not compared with the designs the junction joins. A design
     that continues from a leg (T-187) is not compared with the leg's other track from the junction while their
     spacing grows. The comparison starts where the spacing reaches `track_spacing.min` or stops growing,
     whichever comes first. So a siding that runs on parallel 3 m from the track it left is still an issue.
   - **Element lengths.** `element_length.min_straight` and `element_length.min_curve` do not check a junction's
     generated legs. Their geometry is the junction family's (ADR 0020). The legs appear in `not_checked`
     with the reason `junction_geometry`, and every other check of a leg runs as before.
3. **The scenario's inputs.** Each input below is recorded in the README with its reason, as block 0's are.
   - **Cant and speed.** Block 0 gives each curve of the existing design a cant, an input of the existing line
     that the fixture lacks.
     - The cant is the least, in 5 mm steps, that keeps `cant_deficiency.max` at the line speed.
     - It stays within `cant.max`, within `cant_ramp.max_gradient` over the curve's transitions, and within
       `cant_excess.max` at `x_min_speed_kmh`.
     - The line speed of both tracks is the highest of 80, 70 and 60 km/h at which every curve of the second
       track has such a cant. The second track takes its cant from the existing one, as it does now.
   - **The second track's short elements.** Block 0 adjusts the existing design around the two elements the
     second track inherits, so that the second track meets `element_length.min_straight` and `.min_curve`.
     The adjustment moves the existing track by at most 15 mm anywhere; report the largest move. If no
     adjustment within 15 mm exists, stop at that point and report the elements and the moves needed.
     (Amended 2026-12-20: the cap was 10 mm, and the best move found was 10.21 mm. The architect raised it, and
     required clean geometry: a changed transition is removed or at least 20 m long, and no element of either
     track is made shorter than 20 m.)
   - **The bridges.** The decks of the two bridges must not overlap; never change `clash.tolerance`.
     - Use the family's own parameters if they allow it, such as a deck width or an eccentric deck. Each deck
       reaches the line midway between the tracks, less 25 mm.
     - If the family has no such parameter, add the smallest one to the synthetic family (its file and the
       catalogue's tests), say so in the report, and use it.
   - **The buffer stop.** Place it so that its body starts at the siding's end, as a buffer stop stands at the
     end of a track, and the siding's gauge ends there.
     - If placement cannot put an object beyond a track's end, stop. Report what refuses it, and the smallest
       product change that would allow it.
     - Change nothing in the gauge check without the architect's yes.
   - **Drainage.** The ditches of the double-track section get a fall of their own: no flat run longer than
     `drainage.flat_length.max`.
     - Do it with the section's regions: `parameter_overrides` of the ditch's depth, blended by
       `transition_m`, so the ditch bottoms fall at least `drainage_gradient.min` between high points.
     - The depth stays within the section file's own bounds. The README gives the high points and the depths.
     - The built-in double-track section gets a `ditch_depth` parameter, 0.5 m by default, so that every other
       corridor stays bit for bit. Saved projects keep their own copy of the section's text.
     - **Fill drains over its slope (ADR 0021, 2026-12-20).** A side whose section daylights in fill at a
       station breaks a flat run there, as a structure's cleared range does. In cut, the side's ditch invert,
       or its formation edge where it has no ditch, is checked as before.
4. **The test.** Criterion 3's test passes with zero errors. The warnings are exactly the README's list, each
   with its reason (`existing: true` ones listed as the existing line's conditions). `expected.json` is written
   again with `--update-expected`, and every changed number is read by hand against the build's outputs.

## Acceptance criteria

1. **Existing conditions.** Unit tests: an existing design with a short element gives a `warning` with
   `existing: true`, and the same design `new` gives an `error`; an existing and a new track too close give an
   `error`; a drainage finding on an existing design's corridor stays an `error`; a live check and the full run
   give the same severity; a flat run in fill gives no drainage issue, and the same run in cut gives one.
2. **Junctions.** Unit tests on synthetic layouts:
   - a crossover's legs give no spacing issue against the two tracks;
   - a siding that leaves its track and reaches 4 m gives none;
   - a siding that runs on parallel 3 m from its track gives one, from where its spacing stops growing;
   - a crossover's short straight gives no element-length issue and appears in `not_checked` as
     `junction_geometry`;
   - a short straight on a design that is not a leg still gives one.
3. **Scenario 1.**
   - `-m scenario tests/test_scenario_1.py` passes with criterion 3's `xfail` removed: zero errors.
   - The warnings match the README.
   - Every other criterion of T-241 A still passes; criterion 6's `xfail` stays (T-253 owns it).
   - The build's time stays within 5 min on the target PC.
4. **No limit moved.** `git diff` shows no change to any rule pack in the design package's catalogue, and none to
   any limit in the scenario's files.
5. **Mutants**, each killed by a test:
   - the existing-condition rule applied to every check;
   - the junction exclusion applied to every pair of designs;
   - the spacing exclusion without its "stops growing" end;
   - the cant of one curve 5 mm lower than the input;
   - a side in fill checked as one in cut.

## Out of scope

- The labels of the drawing set (T-253) and T-241 Part B.
- A drainage design of its own (ditch profiles as their own entity), if the section cannot give one; that is a
  finding.
- Accepting issues by note (ADR 0021 §3) from a recipe.

## Verification

The Phase 4 conventions in `docs/tasks/README.md` apply. The check tests, `tests/test_check*.py` and every file
that imports a module you changed, the scenario suite, the recipe tests, the e2e default set and the hygiene set;
the gates.

## Report back

Deviations first; the criterion numbers; the scenario's inputs as chosen (the line speed, the cants by curve, the
existing track's largest move, the bridges' parameters, the buffer stop's station, the ditch high points); the
warnings with their reasons; the mutant table.

## As built (2026-12-21)

- **The rules.** Existing conditions, the tracks a junction joins and drainage in fill, as ADR 0021's amendment
  says. Not-checked entries carry a `reason` and their `objects`, one entry per check, limit and reason.
  "Stops growing" means a growth under 1 mm per metre over at least 0.5 m of stations.
- **Bridges.** A bridge family has `deck_left_m` and `deck_right_m`, 4.5 m each by default. The two bridges'
  decks are 1.975 m wide on their facing sides, 50 mm apart.
- **The inputs.**
  - Line speed 70 km/h on both tracks: at 80 km/h two curves cannot reach the cant-deficiency limit within the
    cant ramp.
  - Cant on the existing line's curves at PIs 4, 5, 10, 11 and 12: 30, 5, 25, 60 and 65 mm.
  - The existing track is moved 10.7 mm at most, at PIs 13 and 14: new radii 1503.3 m and 526.1 m, PI 13's
    exit transition removed, every element at least 20 m.
  - The double-track section's `ditch_depth` (0.5 m by default) varies in a sawtooth over the four flat cut runs.
  - The buffer stop stands at `s: 249.99999999999`, as the siding is a hair shorter than 250 m (F281).
- **Result.** The final checks give 0 errors and 4 warnings, all on the existing line.
- **Findings** for T-254: the section parse per call (F278), an empty glTF chunk (F279), the not-built reason
  (F280) and the station at a track's end (F281).
