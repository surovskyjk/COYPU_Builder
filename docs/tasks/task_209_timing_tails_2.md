# T-209 — Timing tails, second pass: the attributed tails, the derived track's round trips, and moving the handlers out of `handlers.py`

**Milestone:** margin under the existing targets, during Phase 4.
**Depends on:** T-208 (the step-named timings, the profiling hook and the feature map); T-184 Part C's sweep, for
Part C.
**Findings:** F106, F107, F115, F126.
**ADRs:** 0003 (off-loop work), 0007 (span-local deltas), 0013 §6–8 (previews, commits, jobs).
**Estimate:** Part A medium, M, 6–8 h; Part B medium, M, 5–7 h; Part C high, L, 8–10 h; Part D low, S, 2–3 h.

## Context

T-208 was cut down while it ran (2026-12-15).
- **It kept:**
  - the protocol feature modules (Part D);
  - the step-named timing record and the profiling hook (Part A);
  - a lazy map for new feature modules (Part C, narrowed).
- **It moved here:**
  - the warm-up of the modules that requests import on first use: T-208 never got the machine lock for its trace;
  - the tail fixes;
  - the derived track's round trips;
  - moving the existing handlers out of `handlers.py`.

T-208's profiled run of the e2e slow selection put the remaining tails here:

| Request | Steps over 300 ms | Top of the profile |
|---|---|---|
| `corridor.build` | P2-3, P3-5, P3-8: 0.9 to 4.5 s | `sections/evaluate.py` `_assemble`, `terrain_surface.py` `_search` |
| `generator.create` | P3-4 catenary: about 2.1 s | the generator's outputs, `checks/objects.py` `contains` (numpy `roll`) |
| `design.edit` | P3-4 moving the track, P3-7 the radius: 0.8 to 1.4 s | the junction and check passes of the edit |
| `object.place` | P3-2 the signal: about 0.8 s | the checks of the placed object |
| `checks.run` | P3-7: about 0.5 s | `checks/objects.py` `contains` |

These are profiled times: the hook costs about 2×. The unprofiled run's medians and maxima are in T-208's report.
Re-measure before and after each fix.

## Deliverables

### A. The attributed tails (F115)

- Fix each tail whose cause is local to one step:
  - a point-in-polygon test vectorised over all points, instead of one `roll` per point;
  - the terrain search done once per sweep, not once per point;
  - a corridor section assembled once per template and station.
- Report each tail that needs a design change: the step, the time, the profile's top five functions and the
  change it needs.
- **The warm-up.** Record the modules each request imports for the first time in an e2e slow run (compare
  `sys.modules` before and after each request). Add the ones that the frame-rate and commit methods import to
  `warm_up.MODULES`. Check that `session.hello` is still answered at once while the warm-up runs.

### B. The derived track's span patch in fewer round trips (F107)

T-208 found the critical path:
- The client already asks for both listings when the change arrives, and the requests run in parallel.
- The derived track still waits for its listing, then its pages, then the splice.

Two ways remain:
1. Ask for the derived track's pages from the cached chunk list, in parallel with the new listing. Check them
   against the listing when it arrives, and refetch only the chunks that changed.
2. Change the protocol, so that the commit's reply or one request carries both spans. That needs an amendment to
   ADR 0013 first. Report it before you build it.

Pick by measurement. No view shows a derived track that is out of step with its source for more than one frame.

### D. Single-sample timing tests judged by median and tail (F126)

These client tests judge one sample against a budget, so one slow sample on a CI runner fails the run. Each takes
several samples and judges them with `TimingBudget.assert_within_budget`. A test whose single check guards a hang
rather than a speed may stay, with a comment that says so.
- `tests/integration/test_alignment_editing_live.gd` (about line 153);
- `tests/integration/test_assembly_editor_live.gd` (about lines 219 and 239, a p95);
- `tests/integration/test_job_cancel_live.gd` (about lines 112 and 212; these may be hang guards);
- `tests/integration/test_placement_live.gd` (about lines 405 and 472). The place timing and the live-issue
  timing of `test_checks_live.gd` were converted on 2026-12-15;
- `tests/integration/test_profile_editing_live.gd` (about line 123);
- `tests/integration/test_run_compute_live.gd` (about line 145);
- `tests/unit/test_history_panel.gd` (about line 384), `tests/unit/test_trainset_kinematics.gd` (about line 365)
  and `tests/unit/test_camera_follow.gd` (about line 180).

### C. The existing handlers, moved to feature modules (F106)

- Move the handlers from `coypu_server/handlers.py` into feature modules, registered in T-208's map
  (`coypu_server/features.py`):
  - The frame-rate methods (`alignment.frame_table`, `run.get` and the preview methods) stay eager.
  - The rest load on their first call, or in the warm-up after READY.
- Tests that reference `handlers.<name>` follow their handler.
- Run it in a window where no other task edits `handlers.py`, and after T-184 C's sweep.

## Acceptance criteria

1. **A.** In an unprofiled e2e slow run:
   - `design.edit` and `generator.create` stay under 1000 ms at their maximum;
   - every sample over 300 ms is either fixed or listed with its profile.
2. **B.** The derived-track commit's median is ≤ 200 ms over 100 commits, with every sample within 300 ms, using
   `client/tests/helpers/timing_budget.gd`.
3. **C.**
   - Backend start-up to READY is ≤ 2 s, measured with `backend/tests/timing_budget.py`.
   - The first call of each method after warm-up costs no import.
   - The protocol docs and the MCP tool list are byte-identical.
4. **D.** Each listed test takes at least 10 samples and calls `TimingBudget.assert_within_budget`, or carries a
   comment naming the hang it guards. No budget is raised.
5. **Mutants**, each killed by a named test:
   - a moved handler missing from the map;
   - a frame-rate method made lazy;
   - the tail fix reverted, if a test can pin it.
6. **Suites.**
   - The full backend suite, then the full client suite.
   - No previously passing test is removed, skipped or loosened.
