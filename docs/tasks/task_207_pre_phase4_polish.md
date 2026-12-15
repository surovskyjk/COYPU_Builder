# T-207 — Polish before Phase 4: layout leftovers, every design drawn, test tooling and the exit capture

**Milestone:** the Phase 2 and Phase 3 exits, made presentable for the Phase 4 captures.
**Depends on:** wave 11 (T-206 and T-184 Part B landed).
**Findings:** F101, F105, F109, F111, F114, F116, F119.
**ADRs:** 0004 (client rendering), 0019 (strings), 0022 (anchoring).

## Context

The exit captures (T-204) and the T-199 review left small faults:

- in the layout, clipped text and stray scrollbars;
- a view that hides most of a project;
- test tooling that lets faults through to CI.

None blocks an exit criterion. Each would show in a Phase 4 capture or delay a landing.

## Deliverables

### A. Layout leftovers and framing (F109, F114, F119)

- **Re-framing.** The plan view keeps its focus framed after a layout change: a dock opened or closed, a panel
  floated, the window resized. It is framed on the same station and at the same scale it had before.
- **Go to a span.** The Compare dialog's Go to frames the changed span (T-206), so the span fills the view
  beside the open panels. It no longer only centres the span's middle.
- **The Inspector.** "Stages…" is not clipped, and the Inspector never scrolls sideways at 1280 × 800.
- **The Library dock.** It shows no horizontal scrollbar at 1280 × 800.
- **The variant picker.** It shows its whole label ("Base (preferred)") at 1280 and at 1600. A longer variant
  name is shortened with an ellipsis, and the whole name is in the tooltip.

### B. Every design is drawn (F114)

In the tram exit project, the plan view at 1500 m shows one track and the junction marker. It does not show:

- the far tram track;
- the branch;
- the cross street;
- the trolleybus link.

Find out why, and report the cause before you fix it.

- **The 3D and plan views.** Every design of a project whose mode has a track mesh is drawn, at any zoom where
  its chunks are in view.
- **The plan overlay.**
  - It draws the selected design's annotations, as now.
  - It draws every other design's centreline in a muted colour, so a design without a track mesh (a road or a
    trolleybus street) is seen too.
  - It computes no geometry: each centreline is its frame table's positions.
  - A design that is hidden in the Layers panel is not drawn.

### C. Test tooling (F101, F105, F111, F116)

- **`tools/run_client_tests.py --order reverse`** runs the suites in reverse file order. With `--order shuffle
  --seed N` it runs them in a seeded random order. The default order is unchanged.
- **`test_systems_live`.**
  - Its ghost-rate threshold goes through `timing_budget.gd`, so `COYPU_TIMING_SCALE` scales it.
  - Find why one failed assertion ends the suite and its other four cases never run, and fix it. A failure in
    one case must not hide the others.
- **`tests/test_repo_hygiene.py`.**
  - It also reads the files that `git ls-files --others --exclude-standard` lists, so a new file is checked
    before it is staged (F101).
  - It scans the contents of tracked and new text files for local absolute paths: a drive letter followed by a
    slash or backslash, a Windows user-profile folder, or a home folder (F116). Allowed are URLs, and
    placeholders spelled as such (`${COYPU_DATA}`, `/projects/...`).
  - Each allowed exception names its file and its reason.

### D. The exit capture (F114)

- **Select alignments by name.** The capture driver's `select_alignment` also takes a name. The exit
  scenarios use names, so a sample written again selects the same design.
- **Terrain.** `tools/write_exit_tour_samples.py` writes a synthetic terrain that covers the station stretch
  (stations 4000 to 5500) with round, made-up heights. The station scenarios import it, so their 3D shots have
  ground.
- **Shared helpers.** The helpers that `write_exit_tour_samples.py` imports from
  `backend/tests/e2e/test_exit_phase3.py` move into `backend/tests/e2e/steps.py`. The tests import them from
  there.

## Acceptance criteria

1. **A.**
   - A client test floats and docks the Library panel, and resizes the window. The plan view's framed station
     and scale are the same afterwards, within 1 px.
   - A client test goes to a compare row with a span. The span's two ends are inside the view, and the span
     fills at least half of the view's width.
   - The exit captures at 1280 and 1600 show no clipped label in the Inspector, the Library dock or the variant
     picker. Check them by eye, and with the driver's clipped-text report if one exists.
2. **B.**
   - In the tram exit capture, the plan view at 1500 m shows all six of its alignments. The 3D turnout shot
     shows both tram tracks.
   - A unit test gives the overlay three designs and hides one. It finds two muted centrelines and the selected
     design's annotations.
   - A mutant that draws only the selected design fails the test.
3. **C.**
   - `run_client_tests.py --order reverse -a tests/unit` exits 0. A test of the tool shows that the order is
     reversed, and that a seed gives the same shuffle twice.
   - A forced failure in `test_systems_live`'s first case leaves its other cases run and reported.
   - The hygiene test fails on a new, unstaged file that holds a drive-letter path, and passes once the path is
     replaced with `${COYPU_DATA}`.
   - The tree as it stands passes the hygiene test. Each match in it is fixed, or allowed with its reason.
4. **D.** The four `exit_tour` scenarios exit 0 twice in a row, with the samples written afresh each time. Both
   runs select the same designs, and the station's 3D shots show ground.
5. **Suites.**
   - The full backend suite.
   - The full client suite, run twice: in the default order, then with `--order reverse`.
   - No previously passing test is removed, skipped or weakened.

## Out of scope

- F118, the Kralupy curves under the example radius limits. It is a data question, for the Phase 4 scenario
  definition.
- F63, the panel focus model. It is a design question, for its own task.
- Timing work: T-208.

## Outcome (2026-12-15)

Landed with wave 12 (30bcd74). Met: the plan's re-framing after a layout change, the span framing of Go to, the
stage list and the Library dock at 1280 × 800, every rail design drawn in 3D and muted in the plan, the runner's
`--order` and `--seed` and its default `-c`, the hygiene scan for local paths, and the exit tour's four scenarios
on round ground (eight runs, all exit 0). The Track group's eye stands for "a design hidden in the Layers panel",
since the panel has no eye per design.

Not met, and recorded as findings: the variant picker's ellipsis (F135), and the exit tour shots of the six tram
designs, the second tram track and the station's track (F136).
