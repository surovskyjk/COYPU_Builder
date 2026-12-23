# T-272 — Fix round after P4-13: the sheet list at 1280 px, plurals in the client, the Inspector's rows, the zoom box, the timing tests that judge one sample, and the crossings' panels (client, backend tests)

**Milestone:** Phase 4, fix round. **Depends on:** T-221 Part B, T-269, T-270 and T-271 on master.
**Findings:** F359, F385, F389, F390, F391, the cross-section legend of T-269's review, and two of T-270's
(the rails over a crossing panel, the strip piece between two gaps; see Part C). **Part D of T-209** is folded
in here.
**ADRs:** 0025 (rendering and output, with the client's fit rules at 1280 px), 0019 (localisation), 0020
(junction families: the street crossing), and CLAUDE.md's timing-test rule.
**Estimate:** medium, M, 6–8 h in three parts that can be built in any order.

## Context

Review and the CI runs since T-267 left small faults in the client and a group of timing tests that judge a
single sample, so one slow sample on a CI runner fails a run (CI run 51144984643, client Windows: one of three
samples). None needs a design decision. This task clears them in one pass.

## Deliverables

### A. The client's look (F359, F389, F390, F391)

- **F359, the sheet list at 1280 px.** A sheet or set name shows about 12 to 14 characters. Make the list show at
  least 24 characters of an average name at 1280 px, by a wider list (`LIST_W_PX` with it), narrower status
  columns (icons with a tooltip instead of words), or both. The page's toolbar and the paper keep their fit at
  1280 and 1600 px.
- **F389, plurals.** Every count summary in the client that puts a count before a plural noun goes through
  `TranslationServer.translate_plural` with its singular and plural forms, as T-268 did for the Import pack
  dialog. Find them by search, not from a list. Among them are the quantities panel, the WBS and review editors,
  the IFC and envelope export dialogs, the change report and the history panel. The report lists each line
  changed. Regenerate `coypu.pot`, and add the Czech forms to the Czech catalogue where one exists for that string.
- **F390, the zoom box.** While the Generate dialog is open on the Sheets page, the toolbar's zoom-percent box is
  empty. Find out why, say whether it is older than T-268, and make it always show the paper's zoom.
- **F391, the Inspector's rows.** `test_inspector_fits` guards the section rows only. Extend it to each Inspector
  section the captures show (project, alignment, junction, object, structure, run, sheet), at 1280 and 1600 px:
  no row is clipped at the card's edge. Clipped rows get an ellipsis and a tooltip, or wrap.
- **The cross-section panel's legend.** With two bridges in the section the legend has two rows, and its box
  covers the piers' feet below the ground (`structures_authoring`, shot `structures_section_bridge`). The
  panel's `fit()` in `cross_section_view.gd` leaves room for the legend's height, however many rows it has.

### B. Timing tests that judge one sample (T-209 D, F385)

- The client tests T-209 Part D lists (in `docs/tasks/task_209_timing_tails_2.md`), and the client and backend
  tests F385 lists (in `ROADMAP.md`). Each speed check takes at least 10 samples and is judged by
  `TimingBudget.assert_within_budget` (client) or `timing_budget.py` (backend). A check that guards a hang, not a
  speed, stays one sample and says so in a comment, and stays unscaled, as CLAUDE.md asks.
- `test_placement_live.gd`'s 400-mast samples are T-271's; leave them. Its 5000-tree commit is in scope.
- No budget is raised. A test that cannot meet its budget with 10 samples on the development PC is reported
  with its numbers, not changed.
- Record in the report, per test: the samples, the median against the budget, and the time the test adds.

### C. The crossings' panels (T-270's review)

- **Rails over a panel.** At close range the rails over a crossing panel render dashed: the rail head is 5 mm
  over the panel, too little for the depth buffer at about 26 m. Lower the panel (`PANEL_BELOW_HEAD_M`) so the
  rails show whole in the `tutorial_tram_1280` close-up, and say what value you chose and why. The risers follow.
- **The strip between two gaps.** Where two gaps of one street are closer than a named length (about 1 m), the
  piece of strip between them is left out and the two gaps become one, so no 0.49 m sliver is drawn between the
  tracks of a double line (scenario 2: 96.697 to 97.189 m). Backend in `paved_widths`, with a test.

## Acceptance criteria

1. Part A: a test per item. The sheet list's characters at 1280 px are measured by a test, not judged by eye. A
   unit test per changed summary shows the singular and plural forms. A test shows the zoom box filled with the
   Generate dialog open. The extended fit test covers each section named.
2. Part B: each converted test is named with its samples and budget; each hang guard is named with its comment.
3. Part C: a test that two gaps 0.49 m apart become one; the `tutorial_tram_1280` capture taken again, the
   rails whole over both panels.
4. Captures under the lock, with `COYPU_CAPTURE_SCREEN=0`: `sheets`, `sheets_1600`, `inspector`,
   `structures_authoring`, `tutorial_tram_1280`. View each picture you name.
5. Gates clean: ruff, the format check, `check_deps.py`, all four generators' `--check`, `extract_strings.py
   --check` and `check_strings.py`. The full suites are the architect's; you run the files you touched, the
   `-m scenario` suite (scenario 2 changes) and `tests/e2e`.
6. **Mutants**, each killed by a named test: one plural form reverted to `tr` with a count; the gap merge
   switched off; one converted timing test back to a single sample (show the test's rule catches it, or
   explain why a single sample cannot be caught by a test, and say what guards it instead).

## Out of scope

- T-209 Parts A to C.
- The backend's plural forms (F388).
- The streets' side slopes (F364's remainder).

## As built

**Part A** (built on 31ef26da). F359 and F390 landed with T-284. Every client count summary goes through `translate_plural` in a small
static function, and `test_count_plurals.gd` holds each with 1 and 2; limits, pixel sizes and counts without a noun stay as they
were. There is no Czech client catalogue yet, so a test uses one with three forms made at run time. `CrossSectionView.fit()` fits
the section above `legend_height()`, at most three quarters of the canvas. `test_inspector_fits` shows the project, an alignment, a
junction, an object with a layout rule, a corridor surface and a structure at 1280 and 1600 px in both presets: no control ends past
the card, and a cut text has an ellipsis and its whole text in the tooltip. The Inspector has no run or sheet subject. An object's
rows flow, so a field takes the next line when its caption and tags leave no room.

**Part C and F433** (built on 31ef26da). Two tram gaps of one street closer than `GAP_JOIN_M` (1.0 m) are one gap with both crossings'
ids, so scenario 2's street has one gap, 94.158 to 99.727 m. No span is shorter than `MIN_SPAN_M` (1 mm): a region ending that
close to the next one, or to the street's end, is taken up to it. In a perspective view a check's band is 7 px wide up to 150 m from
the camera, then in proportion to 1 / distance, at least 1.5 px, and never wider than it is long on the screen; the plan keeps 7 px.

Not built: the rails over a panel. Lowering the panel from 5 to 15 mm changed nothing at 26, 12 and 6 m, so the depth buffer is not
the cause. The likely ones are a rail head under one pixel in a colour near the road's, and the strip's edge about 10 cm over the
panel, which hides the nearest rail. Next: the running band of T-279 on the crossing's rails, and a ramp from the strip to the panel.

**Part B** is open: the timing tests that judge one sample (F385).
