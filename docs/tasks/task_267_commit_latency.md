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

(to be written by the worker)
