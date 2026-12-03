# T-158 — The backend sometimes takes over 30 s to stop on Linux (F67)

**Milestone:** P1.M4 (found while committing T-144 B and T-146 A, 2026-12-03) · **Depends on:** T-126, T-146 A

## Context

Twice on the Ubuntu CI runner, a test that starts `python -m coypu_builder serve` and sends it SIGTERM
timed out after 30 s waiting for the process to exit. The test's own 90 s watchdog then killed it with
SIGKILL.
- `test_serve_still_serves_when_the_discovery_record_cannot_be_written`, CI run 47141147291. The push
  changed no backend file.
- `test_cli_serve_end_to_end`, CI run 47187176748.

Both are in `backend/tests/test_ipc_security.py`, and both stop the backend with `_stop_cleanly`, which sends
SIGTERM. Re-runs passed. The F67 note says to find the cause if it recurs, and it has.

**The shutdown path,** in `backend/src/coypu_builder/__main__.py: _serve`:
1. `signal.signal(SIGTERM, request_stop)` sets an `asyncio.Event` through `call_soon_threadsafe`.
2. `stop.wait()` returns.
3. `remove_record(pid)`.
4. `server.close()` and `await server.wait_closed()`.
5. `shutdown_store_work()`, which drains the store's deletions for at most 2 s.
6. `asyncio.run` then shuts down the default executor. In Python 3.13 that waits for every thread of
   `asyncio.to_thread`, with a long default timeout.

**Candidates,** none proven:
- a `to_thread` job still running, such as a terrain build, a provider fetch or `live_records`;
- `wait_closed()` waiting on a connection handler that never ends;
- the signal arriving while the loop is blocked;
- a non-daemon thread.

CI is the only Linux available, so the cause must be found from CI's logs.

## Deliverables

| Path | Action |
|---|---|
| `backend/src/coypu_builder/__main__.py` | the diagnostics and the shutdown deadline below |
| `backend/tests/test_ipc_security.py` | on a stop timeout, dump the backend's thread stacks and stderr into the failure message |
| `backend/tests/test_serve_shutdown.py` | new: the deadline, the stack dump, and the clean path |
| a test helper, if more than one test file needs the dump (place it beside the existing backend-spawning helpers) | |

## Contract

1. **Stack dumps on demand.**
   - On POSIX, `serve` calls `faulthandler.register(signal.SIGUSR1, all_threads=True)` once at start.
     `kill -USR1 <pid>` then writes every thread's stack to stderr.
   - On Windows there is no SIGUSR1, so the dump is only the deadline's (item 2).
2. **A shutdown deadline.** Once `stop` is set, the rest of the shutdown has `SHUTDOWN_DEADLINE_S` = 15 s.
   - If it has not finished, the backend:
     - writes one line to stderr, "shutdown took longer than 15 s; thread stacks follow";
     - dumps every thread's stack with `faulthandler.dump_traceback(all_threads=True)`;
     - removes its discovery record, if it still exists;
     - exits with `os._exit(3)`.
   - Implement it with a daemon `threading.Timer` started when `stop` is set, so it fires even if the event
     loop is blocked.
   - The exit code 3 says "stopped by the deadline". A clean stop still exits 0.
3. **The default executor gets a bounded wait.** Shut it down explicitly with a timeout inside the
   deadline. A job still running after that is reported by the deadline's dump, not waited on for minutes.
4. **The tests tell us where it hangs.**
   - `test_ipc_security.py`'s spawned-backend tests, on a stop timeout, send SIGUSR1 on POSIX and wait 1 s.
   - They then put the backend's stderr in the assertion message. The stderr holds no token: the startup
     line goes to stdout, and the token is never printed to stderr. Check that, and redact if needed.
   - After this task, a hang on CI shows the stacks in the CI log.
   - The tests also accept exit code 3 as "stopped", but report it as a warning naming the deadline. They do
     not fail on it, so CI stays green while the dump is collected.
5. **No change to the protocol or to any method.**

## Acceptance criteria

1. A unit test drives `_serve`'s shutdown with a fake stuck job: a `to_thread` that sleeps past the deadline.
   The backend exits with code 3 within 15 s plus a margin, its stderr holds the stack-dump header and the
   name of the sleeping function, and the discovery record is gone.
2. A clean stop still exits 0, quickly, with no dump.
3. On POSIX, `kill -USR1` on a running backend writes a stack dump to stderr and the backend keeps serving.
   The test skips on Windows.
4. The IPC tests still pass on Windows. On a forced timeout, simulated with a seam, their failure message
   carries the backend's stderr.
5. No token appears in any stderr the tests capture. Assert it with the test's own token.
6. No regressions:
   - `uv run pytest` with and without the `mcp` extra;
   - ruff check and format on `.` and `../tools`;
   - `gen_protocol_docs --check`;
   - the hygiene tests.

## Out of scope

- Fixing the root cause, if the dumps point somewhere this task cannot reach. A follow-up does that, once a
  CI log shows the stacks.
- Changing the client's supervisor (T-116).

## Report back

- Any deviation first, with its reason.
- The files changed.
- Each acceptance criterion with its test name.
- The test counts with and without the extra.
- What you could infer about the cause from reading the code, ranked.
- A mutation list. For each item below, the removal and the test that fails, each restored with a matching
  SHA-256:
  - the deadline timer;
  - the executor bound;
  - the SIGUSR1 registration;
  - the stderr capture in the IPC tests.

## Verified (the architect, 2026-12-03)

The worker sent a placeholder hand-back early, then the real report.

**Deviations accepted:**
- the deadline's report is written on its own daemon thread, and the deadline waits at most 2 s for it,
  because a stderr pipe nobody drains could block the dump;
- `ShutdownDeadline` takes an `RLock`, because `arm()` can run in a signal handler;
- the deadline also covers `asyncio.run`'s 300 s `Runner.close` wait;
- the executor wait is `min(10 s, the deadline's remaining time)`;
- `tests/backend_process.py` holds the spawn and stop helpers;
- spawned backends write stderr to a file, not a pipe.

**The worker's leading hypothesis:** `asyncio.run` waits up to 300 s for a `to_thread` job still running at
shutdown. The bound and the deadline now cover it. If CI shows an exit code 3 with a stack dump, the dump
names the job.

**The SIGUSR1 test is POSIX-only,** so it runs only on CI's Ubuntu job.
