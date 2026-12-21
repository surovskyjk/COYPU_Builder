# T-253 — Scenario 1's labels: the cross-section point table and runs of short elements (backend)

**Milestone:** P4.M4 Presentation and VR, the MVP exit (D41, scenario 1). **Depends on:** T-241 A.
**ADRs:** 0023 (drawings; §4 and §6 take this task's two rules once it lands: the point table's codes, labels on
runs of short elements).
**Estimate:** medium, M, 5–7 h.

## Context

T-241's criterion 6 asks that under 5 % of a drawing set's distinct labels stay unplaced (amended 2026-12-19, as
T-220 criterion 8 measures it). Scenario 1's set of 26 sheets places 1799 labels and leaves 265 distinct ones
unplaced, 12.8 % (F254). The criterion is a strict `xfail`. By sheet kind:

- **Cross-sections, 372 raw.** The point table (ADR 0023 §4; T-218 A contract A5) asks for an offset and a
  height at every coded point of the section. The double-track section holds both tracks' points in one window,
  so many points lie closer than a text's width at 1:100. The table drops each one that collides, and reports
  it unplaced.
- **Plans, 54.** These are the key point and element labels at the fixture's runs of short elements, at 1:1000
  and 1:5000. Kralupy's own set shows the same case near km 6.36 (F233).
- **Profile bands 21, schematic 1.**

A drawing's table of section points normally lists the points that matter for setting out and checking:
- the track axes;
- the formation edges;
- the ditch bottoms;
- the daylight points.

It does not list every vertex of the template. A label dropped because the table never asked for it is not an
unplaced label. A label the table asks for and cannot place is unplaced.

## Deliverables

- `backend/packages/drafting/src/coypu_drafting/views/cross_section.py` and the drawing style's definition (the
  style file and its schema, wherever the style's keys live) (contract 1).
- `backend/packages/drafting/src/coypu_drafting/annotate/` (`curves.py`, `labels.py` or wherever the plan's
  key point and element labels are made) and `views/plan.py` if needed (contract 2).
- `backend/tests/fixtures/scenarios/scenario_1/`: `drawing_set.yaml` only if contract 3 needs it, the README's
  section on labels, `expected.json`'s label and sheet counts.
- `backend/tests/test_scenario_1.py`: criterion 6's `xfail` removed.
- The tests beside each changed module.

## Contract

1. **The point table's codes.**
   - The drawing style names the codes the point table lists, in priority order, under a new key. Its default
     is the axis of each track, the formation edges, the ditch bottoms and the daylight points.
   - A coded point whose code the style does not name keeps its tick (`xsec.point`). It has no table entry,
     and it is not a label request.
   - A named point whose entry collides is unplaced, as now. Two named points whose texts would read the same
     (the same offset and height at the table's precision) give one entry.
   - A style that names every code gives today's table, so a user can ask for it.
2. **Labels on runs of short elements.**
   - Where consecutive key points of a plan's alignment lie closer than their labels need at the scale, they
     are labelled as one group. One label lists the run's stations and its elements' values, and its leader
     goes to the run's middle. Each key point keeps its tick.
   - No value is lost: every key point's station and every element's radius, parameter or length that the
     plan shows today appears in a placed label or in its group's label.
   - Labels never overlap, as ADR 0023 §6 requires.
   - Choose the threshold from the label's height at the scale, and say how you chose it.
3. **The bar.** On scenario 1's set:
   - the distinct unplaced share is under 5 % with the sheets, scales and windows of T-241 A's
     `drawing_set.yaml`. Change `drawing_set.yaml` only if a style key needs naming there, and say why;
   - Kralupy's own set (T-220 criterion 8) does not get worse than its 3.5 %;
   - report the shares before and after, by sheet kind, for both sets.
4. **ADR 0023.** The architect amends §4 and §6 with the two rules; your report gives the style key's name and
   the grouping threshold for that text.

## Acceptance criteria

1. **The table.** Unit tests:
   - a double-track section's table lists only the named codes;
   - an unnamed code has its tick and no entry, and is not in `unplaced`;
   - two named points with the same texts give one entry;
   - a style naming every code gives today's table (the existing cross-section tests pass unchanged with it).
2. **Groups.** Unit tests on a synthetic alignment with a run of three elements of 3.5 m between two long ones:
   - one group label holds every station and value of the run;
   - no two labels overlap;
   - an alignment with no short elements gives the labels it gives today.
3. **Scenario 1.**
   - `-m scenario tests/test_scenario_1.py` passes with criterion 6's `xfail` removed. Criterion 3's `xfail`
     stays (T-252 owns it).
   - The share is in the README, raw and distinct, by sheet kind.
4. **Kralupy.** T-220's drawing-set tests pass, and the measured share is not above 3.5 %.
5. **The budget.** Composing and writing scenario 1's set stays within ADR 0023's budget.
6. **Mutants**, each killed by a test:
   - the table lists every code again by default;
   - a group label drops one value;
   - the grouping threshold set to 0.

## Out of scope

- The checks of scenario 1 (T-252) and T-241 Part B.
- The title block's `sheet.code` (F257) and the station detail's sheet size (F258).
- A new sheet kind or scale.

## Verification

The Phase 4 conventions in `docs/tasks/README.md` apply. The drafting tests, `tests/test_drawing*.py`,
`tests/test_sheet*.py` and every file that imports a module you changed; the scenario suite; the recipe tests;
the hygiene set; the gates.

## Report back

Deviations first; the criterion numbers; the style key and its default codes; the grouping threshold and how you
chose it; the shares before and after for both sets, by sheet kind; the mutant table.

## As built (2026-12-21)

- **The style key** is `cross_section.table_codes`, with the default `[track_axis, formation_edge, ditch_bottom,
  daylight]` in the reader and the schema. The built-in style files are unchanged, and so are their hashes.
  `[daylight, formation_edge, "*"]` gives T-218 A's table.
- **A ditch bottom** is one point per side, at the middle of the ditch's lowest links.
- **The grouping threshold** is 2 × one key-point label's room along the axis (5.026 mm), 10.05 mm on paper.
  A group label tries 12 rows 4 mm apart outside the curve, then the other side, where its leader starts beyond
  the other rail.
- **Result.** On the landed tree, with T-252's geometry, scenario 1 leaves 35 of 1599 labels unplaced (2.2 %,
  none coincident). Kralupy leaves 2.5 %, from 3.5 %. The Kralupy export takes about 20 s of 60.
