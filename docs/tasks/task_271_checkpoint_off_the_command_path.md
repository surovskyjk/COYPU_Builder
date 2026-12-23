# T-271 — The working copy's checkpoint off the command path: no command pays for SQLite's WAL checkpoint (backend, client test)

**Milestone:** Phase 4, fix round. **Depends on:** T-267 (the working copy's `synchronous=NORMAL`), T-268 on
master.
**Findings:** F384 (now seen on CI), F385 (in part: the placement live test's array samples).
**ADRs:** 0014 (the document schema and the working copy; amended by T-267), 0003 (off-loop work), 0013 (commands
and their commits).
**Estimate:** small to medium, S–M, 3–5 h.

## Context

Every command commits its change set to the working copy, a SQLite database in WAL mode, and since T-267 a commit
is not flushed to the disk on its own. SQLite checkpoints the WAL into the database by itself every 1000 pages
(`wal_autocheckpoint`), and it does so inside the commit that crosses the mark: that command pays for the copy and
its flush. F384 measured it at 6.8 ms against 2 to 4 ms for a 400-mast commit on the development PC, and predicted
that the third of three 400-mast samples, which holds the checkpoint, would be the slowest on a slow disk.

On CI run 51144984643 (client Windows) that sample took 3059.6 ms against 199.6 and 153.8 ms, and the 5000-tree
commit after it 6713 ms (1833 ms on the next run of the same code). One slow checkpoint on a slow runner fails the
test, and a user on a slow disk would feel the same stall on an ordinary edit.

## Deliverables

- `backend/packages/document/src/coypu_document/working_copy.py`: the working connections turn the automatic
  checkpoint off, and `WorkingCopy` gains the checkpoint the session runs.
- The session's idle checkpoint (contract 2): in `coypu_server`, where the session knows a command has finished
  and its reply is sent; off the event loop (ADR 0003).
- `backend/tests/test_working_copy_durability.py` (extended) and a new backend test file for the idle checkpoint.
- `client/tests/integration/test_placement_live.gd`: the 400-mast samples (contract 4).
- `docs/adr/0014-document-schema-2.md`: a dated amendment under T-267's.

## Contract

1. **No automatic checkpoint.** The working copy's connections (`_working_connection`, the one helper T-267 made)
   set `PRAGMA wal_autocheckpoint=0`. No command's commit runs a checkpoint. The helper stays the only place
   that sets either pragma.
2. **The checkpoint runs when the session is idle.** After a command's reply is sent, once no request has arrived
   for an idle interval (about 250 ms; a named constant) and the WAL holds at least a threshold of pages (about
   1000, the old mark; a named constant), the session runs `PRAGMA wal_checkpoint(PASSIVE)` on a connection of its
   own, off the event loop. A request that arrives meanwhile is served at once: a passive checkpoint takes no
   writer lock, so the command commits beside it. At most one checkpoint runs at a time.
3. **The WAL stays bounded.** A burst of commands with no idle gap may grow the WAL past the threshold. If it
   passes a hard bound (a named constant, about 16 000 pages), the next idle moment runs a `RESTART` checkpoint
   instead. Save, Close, and the end of the session run a `TRUNCATE` checkpoint before they copy or close the
   file, so a saved project never depends on a WAL. Crash safety is as T-267 left it: an app crash loses
   nothing, and a power loss may lose the last commits, never the file.
4. **The placement live test.** The 400-mast array's commit takes 10 samples, with an undo between them, judged by
   `TimingBudget` against the unchanged `_ARRAY_LIMIT_MS` (T-209 D's rule: at least 10 samples). No budget is
   raised.

## Acceptance criteria

1. Backend tests, each named in the report:
   - both working connections read `wal_autocheckpoint` 0, and the helper is the only site that sets it (extend
     T-267's regex test);
   - a series of commands that writes more than 1000 WAL pages runs no checkpoint inside any command. Hook
     SQLite's checkpoint through a counting wrapper or read `wal_checkpoint` counters, and count none until idle;
   - after the idle interval the WAL is checkpointed: its pages are copied, and a new connection reads every
     commit;
   - a request arriving during an idle checkpoint is answered within its usual budget, measured with
     `timing_budget.py`;
   - past the hard bound the idle checkpoint is a `RESTART`; Save and Close leave no WAL file holding pages;
   - T-267's crash test still passes: a commit made just before a child process exits is read by the next
     connection.
2. Measured on the development PC and reported: the 400-mast commit's 10 samples and the 5000-tree commit, before
   and after, with the CPU clock reading. The checkpoint's own time, idle, is reported too.
3. Gates clean: ruff, the format check, `check_deps.py`, all four generators' `--check`, `extract_strings.py
   --check` and `check_strings.py`. The full backend suite, the scenario suite and the client unit suite are the
   architect's; you run the targeted files, `tests/e2e`, and `test_placement_live.gd` three times under the lock.
4. **Mutants**, each killed by a named test: the autocheckpoint left on; the idle checkpoint run inside the command;
   Save without the `TRUNCATE`.

## Out of scope

- The other single-sample timing tests (F385) and T-209's other parts.
- Any change to the saved file's format, to Save's backup copy, or to `synchronous`.

## As built

**Contract 1.** `_working_connection` sets `wal_autocheckpoint=0` beside `synchronous=NORMAL`, and a test finds
each pragma once in `backend/packages`, inside that function. Turning the pragma off was not enough: SQLite also
checkpoints, and deletes the log, when the last connection to a file closes. A command that commits on a worker's
own connection (an import) paid for that whenever the session had not yet opened its connection, for example
right after a project was made or opened. So `handlers._replace_project` now opens the session's connection when
it installs a project, after the pins and before the assignment, and it is held until the project is released.

**Contract 2: where the idle hook sits.** `coypu_server/idle_checkpoint.py` holds `IdleCheckpoint`, one per
`Session`. `app._handle_connection` notes each frame's arrival, and `app._reply_as` arms a timer as its last
step, after the reply and its events are queued: the one point every ordered request passes, inline or as a task.
The timer is due `IDLE_S` (0.25 s) after the later of the last reply and the last arrival. It starts nothing
while a request of the session still runs, since that request's reply arms it again.
`WorkingCopy.idle_checkpoint` then runs in a worker thread, outside `session.gate`, so it takes no slot from a
request. One runs at a time; one that falls due meanwhile is armed again afterwards.

The log's length is read from the WAL index header in `-shm` (`mxFrame` and `nBackfill`, a documented format),
because Python's `sqlite3` offers no way to ask for it without running a checkpoint, and the log file's size
does not shrink when the log starts again. The read is unbuffered and stops at byte 100: Windows holds SQLite's
locks from byte 120, and a buffered read was refused there. If the index cannot be read, a `PASSIVE` checkpoint
runs.

**Contract 3.** The threshold is `CHECKPOINT_PAGES` (1000 frames not yet copied) and the hard bound
`WAL_BOUND_PAGES` (16 000 frames). Past the bound a `PASSIVE` checkpoint runs first and then the `RESTART`: a
`RESTART` holds the writer lock while it copies, so it should have little left to copy. `WorkingCopy.publish`
runs `TRUNCATE` after its sweep and before the copy; `WorkingCopy.close`, which Close, a replaced project and the
session's end all use, runs it before the connection closes. An `InProcessSession` has no idle moment, so the
same rule runs after each of its calls; without that a long recipe's log would grow until it saved.

**A burst with no idle moment** is checkpointed all the same, `LATEST_S` (10 s) after its first reply and every
10 s from then on, beside its commands and by the same rule. The architect added this at the merge: with an
idle moment as the only occasion, a client that never leaves a gap of 250 ms would let the log grow, and a power
loss could take the whole burst. `test_a_burst_with_no_idle_moment_is_checkpointed_all_the_same` holds it.

**What a crash can lose.**

| | before (T-267) | after |
|---|---|---|
| the app crashes | nothing | nothing |
| the operating system crashes, or the power fails | the commits since the log was last flushed: at most about 1000 pages of them, as a checkpoint flushed it at that mark | the same up to 1000 pages, and up to 10 s of a burst with no idle moment |
| the working copy after either | consistent | consistent |
| the saved project file | unchanged | unchanged |

So the kind of loss is the same, and in a long burst the amount can be a little larger. This was reasoned from SQLite's
documented behaviour; only the app crash is tested.

**Contract 4.** `_ARRAY_SAMPLES` is 10 and `_ARRAY_LIMIT_MS` is unchanged. All ten live runs below passed, 4 of 4
cases each.

**Measurements.** On the development PC under the machine lock. In the main window the base (93687eb4's backend
with this task's client test) and the final tree took turns. The CPU clock read 132 to 138 % of base before it
and 132 to 139 % after. Milliseconds, Enter to the drawn layer:

| run | 400 masts, median of 10 | slowest | 5000 trees |
|---|---|---|---|
| base 1 / 2 / 3 | 222.0 / 218.3 / 237.7 | 414.3 / 379.3 / 515.1 | 2244 / 2000 / 2366 |
| final 1 / 2 / 3 | 222.4 / 244.8 / 215.6 | 354.1 / 365.0 / 423.5 | 1878 / 2181 / 2122 |

An earlier window had one base run (median 222.7, slowest 343.4, trees 2022) and three of this change without
the held connection (medians 234.3, 241.0 and 228.7, slowest 274.9, 271.8 and 295.7, trees 2007, 2035 and 2020).

**On this PC the change makes no measurable difference to either time.** The medians overlap, and the slowest
sample is the first in every run, on the base too, where no checkpoint falls. That is expected: a checkpoint
costs little on a fast disk. What the tests show is that no command runs one. Whether that removes the 3059.6 ms
sample CI saw can only be seen on such a runner.

The idle checkpoint itself took 25.5 to 44.5 ms for about 1106 pages, median 36.2 ms, in five runs of the final
tree, off the event loop. During one, 20 `stage.create` commands had a median of 1.35 ms and 20 pings 0.31 ms
(measured without the lock).
