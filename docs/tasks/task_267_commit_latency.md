# T-267 — Commits without a disk flush each, and timing tests with headroom on slow runners (backend, client)

**Milestone:** Phase 4, fix round. **Depends on:** T-266 on master.
**ADRs:** 0014 (document schema 2, the working copy), 0013 (commands and history).
**Estimate:** small to medium, S–M, 3–5 h.

## Context

Some Windows CI runners commit 5 to 10 times slower than others, while previews keep their rate (F372):

- a single place's median is 49.6 to 136 ms there, against 21.6 to 29.0 ms on other Windows runners and 21.7 to
  21.9 ms on Ubuntu;
- an array of 400 masts takes 1065.6 and 1068.0 ms there, against 170 to 271 ms on other Windows runners
  and 141 to 193 ms on Ubuntu. The two slow values are 2.4 ms apart, which may point to a fixed step.

Every command commits its change set to the working copy (ADR 0014 §2), a SQLite database in WAL mode, with
SQLite's default `synchronous=FULL`. FULL flushes the log to the disk at every commit. On the development PC
a commit took a median of 0.96 ms with FULL and 0.06 ms with NORMAL on one drive, and 0.41 against 0.08 ms on
another. A runner with a throttled disk pays far more for each flush. This is a lead, not a proof.

In WAL mode, `synchronous=NORMAL` keeps the database consistent after any crash. An app crash loses nothing
that was committed. A power loss or an operating-system crash may lose the last commits, but it never
corrupts the file. The saved project file is written by *Save*, which this task does not change. A later
recovery offer (ADR 0014 §2) stays possible.

Two timing tests failed on such runners, with no headroom for one slow sample:

- **F374.** `client/tests/integration/test_placement_live.gd` judges the 400-mast array's commit on one
  sample against the scaled 1000 ms budget. The project's rule needs a median and a tail. One sample is
  always its own median.
- **F381.** `backend/tests/test_quantities_job.py::test_a_running_job_reaches_a_checkpoint_at_least_every_half_second`
  holds the longest of a quantity run's 23 checkpoint stretches against the 0.5 s cancel bound. One stretch
  took 509 ms on a slow runner.

## Deliverables

- `backend/packages/document/src/coypu_document/working_copy.py`: the working copy's connections.
- A backend test of the working copy's pragmas, in the existing working-copy test file or a new
  `backend/tests/test_working_copy_durability.py`.
- `backend/packages/design/src/coypu_design/quantities/` (the engine and its measures): the checkpoints.
- `backend/tests/test_quantities_job.py`, only if its message or print needs the new stretch.
- `client/tests/integration/test_placement_live.gd`: the 400-mast samples.
- `docs/adr/0014-document-schema-2.md`: an amendment.
- This file's **As built**.

## Contract

1. **One place opens a working-copy connection.**
   - Both `WorkingCopy.open()` (the commands' connection) and `WorkingCopy.connect()` (another thread's)
     go through one helper.
   - That helper sets `PRAGMA synchronous=NORMAL` on the connection and nothing else changes.
   - A connection that writes the saved project file keeps SQLite's default, FULL. So do the backup
     destination of *Save* and every connection to a file that is not the working copy.
2. **The ADR.** ADR 0014 gets a paragraph headed "Amended 2026-12-22 (T-267)". It says:
   - the working copy commits with `synchronous=NORMAL`;
   - what that keeps: every commit across an app crash, and a consistent file across any crash;
   - what it may lose: the last commits on a power loss or an operating-system crash;
   - that saves are unchanged, and that the recovery offer stays possible.
3. **Where the 400-mast time goes (F372's fixed step).** On this machine, measure one 400-mast
   `generator.create` and say how its time splits. Name the steps:
   - computing the array;
   - writing the change set;
   - the commit itself, and whether an automatic WAL checkpoint runs inside it (`wal_autocheckpoint`,
     1000 pages by default);
   - the client's `object.list` and `object.instances` reads and its patch.

   Measure with FULL and with NORMAL. Put the numbers in the As built.

   Change the checkpoint policy only if a checkpoint inside the commit is the largest step. Then:
   - say so first;
   - make the smallest change that moves the checkpoint off the command's path;
   - keep the WAL bounded.

   Otherwise leave the policy as it is and record what you found.
4. **The 400-mast budget (F374).**
   - The test takes at least three samples of the 400-mast commit, for example a commit, an undo and the
     same array committed again. Each sample is the time from Enter to the drawn layer, as `commit_drawn`
     reports it today.
   - It judges them with `TimingBudget.assert_within_budget` against `_ARRAY_LIMIT_MS`, which stays 1000 ms.
   - It prints every sample, in the form of the existing `T-193 live:` lines.
   - The test's other assertions and prints stay.
5. **The quantity checkpoints (F381).**
   - Find the stretch between two checkpoints that is longest in a Kralupy quantity run.
   - Add a checkpoint inside it, so that on this machine the longest stretch is at most half the bound
     (250 ms).
   - The test keeps its bound, `CANCEL_WITHIN_S * timing_scale()`, unchanged.
   - Report the longest stretch before and after.

## Acceptance criteria

1. A test opens a working copy and reads `PRAGMA synchronous` on both `open()` and `connect()`. Both give 1
   (NORMAL).
2. The helper is the only place in `backend/packages` that sets `synchronous`; the report shows the search.
   The save tests pass unchanged.
3. A test runs a child process that commits through the working copy and then ends with `os._exit(0)`,
   without closing anything, as an app crash would. A new connection then sees that last commit.
   The test has a deadline.
4. Every golden and pin test passes unchanged.
5. The As built gives the measurements of contract 3, with FULL and NORMAL, for one place and for the
   400-mast array.
6. `test_placement_live.gd` passes three times in a row on this machine and prints every 400-mast sample.
7. `test_quantities_job.py` passes, and its print shows the longest stretch at most 250 ms on this machine.
8. The gates are clean: ruff, the format check, `check_deps.py`, `check_strings.py`, and the `--check` modes of
   the generators. So are the backend tests of `coypu_document`, the quantities and the server's history and
   save tests, and the client suite.

## Out of scope

- The recovery offer itself.
- Any change to *Save*, the project lock or the history table.
- The other single-sample timing tests; list any you find in the report.
- CI settings and runner choice.

## As built

**Contract 1.** `coypu_document/working_copy.py` gains `_working_connection(path)`, the one helper that opens
a connection which commits to the working copy. It connects as before (`isolation_level=None`) and sets
`PRAGMA synchronous=NORMAL`; `WorkingCopy.open()` and `WorkingCopy.connect()` both call it. Nothing else
changed: Save's sweep, `copy_working_to` (both ends), the temporary file `publish` writes, `_migrate`,
`_set_journal_mode` and `from_file`'s copy keep SQLite's default, FULL. The search of acceptance criterion 2
is a test (`test_the_working_copy_helper_is_the_only_place_that_sets_synchronous`): `PRAGMA synchronous`
occurs once in `backend/packages`, in the helper.

**Contract 2.** ADR 0014 has the paragraph "Amended 2026-12-22 (T-267)".

**Contract 3: where the time goes.** Measured on the development PC under the machine lock, on one of its
two local drives (the worktree's), with the CPU at 105 to 128 % of its base clock. The backend split comes
from an in-process bench of the client test's sequence (Kralupy LandXML imported, its longest alignment
derived, the array of 400 `catenary_mast_assembly` slots 3.5 m left of it from 50 m after its start, one
`signal_post` per place), 10 samples per row (two runs of 5), medians in ms. The
client split comes from one run of `test_placement_live.gd` per mode with temporary prints in
`object_layer.gd` and `library_editor.gd` and a timing connection factory in the helper, all removed after.

| step (median ms) | place, FULL | place, NORMAL | 400 masts, FULL | 400 masts, NORMAL |
|---|---|---|---|---|
| computing (the command's `execute`) | under 1 | under 1 | 14.3 | 14.4 |
| writing the change set: diff rows, write rows, encode and history row | 0.2 | 0.2 | 11.6 | 11.7 |
| the commit itself (`COMMIT`), bench | 1.04 | 0.11 | 3.14 | 1.82 |
| the commit itself when an autocheckpoint ran inside it | - | - | 6.38 | 6.75 (the undo's) |
| live checks on the reply path | 1.7 | 1.8 | 33.8 | 33.3 |
| `generator.create` / `object.place` request, bench | 5.5 | 7.3 | 71.0 | 64.7 |
| `object.list` read, bench / client | 0.1 / 7.2 | 0.1 / 7.2 | 2.2 / 12.6 | 2.3 / 12.4 |
| `object.instances` read, bench / client | 0.75 / 6.6 | 0.74 / 6.6 | 24.1 / 36.9 to 50.3 | 24.0 / 29.7 to 30.2 |
| the client's patch (`ObjectLayer.apply`) | 1.1 | 1.1 | 16.3 | 15.9 |
| Enter to the reply, client | - | - | 78.0 to 119.5 | 71.2 to 112.7 |
| Enter or click to the drawn layer, client | 28.7 | 22.0 | 150.1 to 185.3 | 129.3 to 170.7 |

WAL pages (4096 B each; `wal_autocheckpoint` is 1000): a place writes 4 to 11 pages, a 400-mast array 237 to
244, its undo 104 to 112. In the live test, with the test's order unchanged, the single 400-mast commit F374
judged ran at WAL frame 117 to 354, so no checkpoint ran inside it, in either mode. With three samples, the
third array (frames 805 to 1045) now runs the autocheckpoint inside its commit: 6.8 ms with NORMAL and 6.7 ms
with FULL, against 2.0 to 3.8 ms without. The 5000 trees' commit (1843 pages) runs one too, 23 to 25 ms.
The checkpoint is never the largest step: the live checks, the `object.instances` read and the client's patch
each take more. The policy is unchanged.

The two slow CI values, 1065.6 and 1068.0 ms, are not explained by a checkpoint: the commit they timed ran
none on this machine, and its page count is fixed by the test. What could not be settled here: whether
the runner's flush of that commit's roughly 1 MB of WAL (237 frames of 4120 B) is bound by a byte rate, which
would also give a nearly fixed time. Only a run on such a runner can show it; with NORMAL that flush is gone
from the commit.

**Contract 4.** `test_placement_live.gd` commits the array of 400 masts three times (`_ARRAY_SAMPLES`), with
an undo between the samples, so the third leaves the array committed as before. Each sample is Enter to the
drawn layer as `commit_drawn` reports it; each is printed (`T-193 live: an array of 400 masts committed and
drawn in ... ms (sample k of 3)`) and then all three, and `TimingBudget.assert_within_budget` judges them
against `_ARRAY_LIMIT_MS`. The constant is 500 ms, which CI's Windows scale of 2 makes the 1000 ms the
Context names; it is unchanged. The array steps moved into `_commit_the_400_mast_array()`. Three runs in a
row passed, 4 of 4 cases each: [170.6, 129.7, 137.5], [172.5, 122.4, 136.6] and [171.8, 130.4, 150.6] ms.

**Contract 5.** The longest stretch of a Kralupy quantity run was in
`coypu_design.sections.surfaces.region_surface_areas`: from `corridor_records`' checkpoint before the surface
areas to the first join's checkpoint, the world points of every section (3732 `_world` calls). It took 43.6,
91.2 and 42.8 ms in three runs. The checkpoint now also comes every `CHECKPOINT_JOINS` (256) sections of
that loop, so a run has 38 checkpoints instead of 23. The longest stretch after the change was 21.0, 59.5
and 20.7 ms, and `test_quantities_job.py` printed 22 ms; the 21 ms stretch is the vectorised tail from the
last join to the first region. The 59.5 ms one is a stretch of about 3 ms of work in the other runs, so a
stretch can also be lengthened by a wait for the interpreter's lock or the processor, which no checkpoint
removes. The bound, `CANCEL_WITHIN_S * timing_scale()`, is unchanged.
