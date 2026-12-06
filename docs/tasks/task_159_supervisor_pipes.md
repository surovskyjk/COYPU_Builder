# T-159 — The client drains the backend's pipes (F77)

**Milestone:** P1.M5 (found in the T-151 A review, 2026-12-06) · **Depends on:** T-126

## Context

The client's supervisor (`client/ipc/process_supervisor.gd`) starts the backend with
`OS.execute_with_pipe(executable, args)`. It reads the stdio pipe until the startup line and never reads
again. It never reads the stderr pipe at all.

An investigation (2026-12-06) measured this on Windows with Godot 4.7.2:
- **Two pipes.** `execute_with_pipe` returns `{stdio, stderr, pid}`, with stderr a separate pipe.
- **The block.** A child that writes to an unread pipe blocks after about 4 KiB, with or without `uv run`
  in front, and on stdout after the startup line as well as on stderr.
- **The loop freezes.**
  - A worker thread blocked in `logging` holds the handler's lock.
  - The next log call on the event-loop thread then never returns, and the loop stops.
  - The client's heartbeat gives up about 90 s later, restarts the backend, and the fresh backend answers
    `E_NO_PROJECT`.
- **What fills it.** `serve` configures no logging, so Python's last-resort handler writes every WARNING to
  stderr. Others:
  - `server/app.py` logs a 1.1 KiB traceback per failed request;
  - `uv` writes a warning or a sync listing before Python starts;
  - T-151 A's first round added a warning per bake.
- **A second defect.** With blocking pipes, `get_line` during startup blocks the main thread for the whole
  backend start (3.2 s measured for a 3 s start). A backend that hangs before printing freezes the frame
  loop, so `port_wait_timeout_sec` can never fire.
- **What the investigation could not show.** In a 42-test terrain run the committed backend wrote nothing to
  stderr, so it is not shown that the pipe caused the one unexplained `E_NO_PROJECT` (F77). Keeping the
  pipe's tail when the backend dies answers that the next time.

The backend's own IPC tests give it a file for stderr (`backend/tests/backend_process.py`), which is why
neither CI job ever saw this.

## Deliverables

| Path | Action |
|---|---|
| `client/ipc/process_supervisor.gd` | non-blocking pipes, the startup accumulator, the drain, the ring and its dump |
| `client/tests/unit/test_process_supervisor.gd` | the accumulator and the ring, as units |
| `client/tests/integration/test_supervisor_pipes.gd` | new: the acceptance tests below, against fake backends |
| `client/tests/integration/test_token_hygiene.gd` | update its comment about blocking pipe reads, if the code it describes changes |
| `backend/tests/test_ipc_security.py` | a normal session writes nothing to stderr beyond the known startup lines |

## Contract

1. **Non-blocking pipes.** `start()` calls `OS.execute_with_pipe(executable, build_args(args), false)` and
   keeps both `stdio` and `stderr`.
   - On Windows, an idle non-blocking `get_buffer` returns 0 bytes at once, and `get_error()` reports
     `ERR_FILE_CANT_READ`. That is normal, not a failure.
   - Linux was not measured. CI's client job runs there, so the code must treat an empty read, an error code
     and a short read alike, on both systems.
2. **The startup line.** The non-blocking `get_line()` returns partial lines, so the supervisor reads with
   `get_buffer` into an accumulator and parses only a complete line, ending in `\n`.
   - Bytes after that newline go to the ring.
   - `port_wait_timeout_sec` now works: a backend that prints nothing fails with `backend_failed` after the
     timeout, and the frame loop never stalls.
3. **The drain.** Every frame, in both phases:
   - the supervisor reads stderr, and stdio once the startup line is in, until a read returns nothing or 64 KiB
     have been read that frame;
   - the bytes go to a ring that keeps the last `OUTPUT_RING_BYTES = 64 KiB`, raw, with the two pipes
     interleaved in arrival order;
   - `stop()` drains once more before it ends the process.
4. **The dump.** When the backend exits unexpectedly (`backend_crashed`) or fails to start (`backend_failed`):
   - The supervisor writes the ring to `backend-<pid>.log` in its log folder.
   - The session token is replaced with `<token>` in the assembled text, at dump time only, so a token split
     across two reads is still caught.
   - The log folder:
     - is `log_dir`, a property tests can point at `user://`;
     - by default is `COYPU Builder/logs` under `LOCALAPPDATA` on Windows;
     - by default is `coypu-builder/logs` under `XDG_STATE_HOME` (or `~/.local/state`) elsewhere;
     - is never the runtime folder, which holds the token records.
   - Only the newest 5 logs are kept.
   - The failure signal's reason gains the ring's last 2 KiB, token scrubbed.
   - A clean `stop()` writes no log.
5. **`last_output() -> String`.** The ring as text, token scrubbed, for tests and diagnostics.
6. **The backend says little on stderr.** Nothing per request or per bake goes to stderr. T-151 A's per-bake
   warning moves into the reply (its fix round). A backend test runs a normal session (hello, open, a
   terrain tile, an import, a context tile) and asserts that stderr holds nothing beyond the known startup
   lines.

## Invariants

- The token never appears in a log, a failure reason, `last_output()` or a command line.
- No log is written into the repository or the runtime folder. A log can hold local paths, so it stays a
  local file.
- ADR 0003's supervision is unchanged: the heartbeat, the kill and the restart. The architect adds one line
  to ADR 0003: the supervisor drains both pipes.

## Acceptance criteria

The fake backends are scripts the test writes to `user://` and runs through `uv run --no-sync --project
../backend python <script>`, never `python -c`, whose arguments reach the child mangled. Each test fails on
today's supervisor:
- `test_a_backend_that_writes_64_KiB_to_stderr_keeps_running`: the fake records its progress and reaches
  64 KiB.
- The same for stdout after the startup line.
- `test_a_startup_line_written_in_two_parts_is_assembled`: the halves arrive 1 s apart.
- `test_a_backend_that_prints_nothing_fails_after_port_wait_timeout_without_freezing_frames`, with
  `port_wait_timeout_sec = 1.0`; it counts frames during the wait.
- `test_a_crash_keeps_the_ring_and_scrubs_the_token`: the fake prints "boom" and the token it was given to
  stderr, then exits. The log holds "boom", not the token, and `backend_crashed` fired.
- `test_the_ring_is_bounded`: after 200 KiB, the ring holds at most 64 KiB, ending with the last chunk.
- `test_only_the_newest_five_logs_are_kept`.
- A clean stop writes no log.
- Unit tests for the accumulator: a partial chunk, then the rest; two lines in one chunk; bytes after the
  newline.
- The backend test of item 6.
- The full client suite passes, with no orphan, and so does the full backend suite.

## Out of scope

- A log viewer in the UI.
- Configuring the backend's logging to a file. The drain covers what logging cannot: uv's output, C
  libraries writing to fd 2, and fatal interpreter errors.

## Verification

- Client: the targeted files, then the full suite, isolated (F73).
- Backend: `uv run pytest`, ruff, and `gen_protocol_docs --check`.
- Mutations:
  - blocking pipes again;
  - no drain of stderr;
  - no drain of stdout after startup;
  - no token scrub;
  - a ring without a bound;
  - a log written on a clean stop.

## Report back

- Deviations first.
- Each acceptance criterion with its test.
- The counts.
- The mutation table.
- What a dump looks like, from a fake crash, with the token scrubbed.

## Review decisions (architect, 2026-12-06)

The review (Sonnet, 2026-12-06) passed T-159 with findings and no blocker on Windows. The reviewer re-ran the F77
experiment against the patched supervisor: 1 MiB on either pipe, or on both, drained with frame gaps of 16 ms or
less, and a silent backend failed at its timeout without a frame stall. Decisions for fix round 1:

1. **POSIX liveness (should fix, unverified on Linux).** Godot reaps a child only inside
   `OS.is_process_running`, `OS.get_process_exit_code` and `OS.kill`. A `/proc/<pid>` test sees an exited,
   unreaped child (a zombie) as alive, so a backend that exits by itself might never be noticed. On POSIX,
   `is_running()` uses `OS.is_process_running(_pid)` for the direct child; `/proc` stays for the grandchildren
   in `_kill_process_tree`. CI's Linux client job proves it. The flood tests write at least 256 KiB, because a
   Linux pipe holds 64 KiB and a 64 KiB flood passes there with no drain at all.
2. **A wedged backend keeps its log too.** The F77 case is a backend that stops answering, not one that dies:
   `Backend._handle_connection_lost` stops it, and `stop()` wrote no log. `stop()` takes a flag that dumps the
   ring first. `_handle_connection_lost` sets it when the process is still running; `shutdown()` never does.
   This edits `client/core/backend.gd`, which the Deliverables did not list.
3. **The token on the startup-failure path (verified leak).** `_fail_startup` cleared `_waiting_for_port`
   before `stop()`. The final drain then put a just-arrived startup line, with the live token, into the ring,
   the log and the failure reason. `_fail_startup` no longer clears the flag, because `stop()` does it. An
   unfinished first line is never kept, even past 64 KiB: it is dropped.
4. **Deterministic log names.** The prune test failed because file times have 1 s resolution, and ties sorted
   arbitrarily.
   - Logs are named `backend-<13-digit Unix ms>-<pid>.log`. The stamp is the larger of now and the last stamp
     plus 1, so the names from one process stay in order.
   - The prune sorts by name and keeps the newest 5. The test needs no sleeps.
5. **Smaller fixes.**
   - The ring is cut at a line boundary within its last 4 KiB when there is one, so a cut leaves no tail of a
     token. Otherwise it is cut at a UTF-8 boundary.
   - `_process` checks `is_running()` first, then drains, then emits, so no output written just before an exit
     is lost.
   - The log file holds the raw bytes, scrubbed as bytes; Python's stderr into a Windows pipe is in the ANSI
     code page. Text for `last_output()` and the failure reason is decoded without engine errors.
   - A crash with no output writes no log.
   - The pipes test removes its fake backend script from `user://` afterwards.
6. **Tests.** Each surviving mutation gets a killing test:
   - the scrub at dump time, by a fake that writes half the token, waits, then writes the rest;
   - the final drain in `stop()`;
   - the UTF-8 cut, at an odd offset;
   - the drain budget per frame, both too small and none;
   - the output tail in the failure reason;
   - the bytes after the startup newline.

   Also: the startup-failure leak (decision 3), the wedged-backend log (decision 2) and the line-boundary cut.
7. **Accepted as they are.**
   - `backend_crashed` carries no reason.
   - The token scrub in the failure reason's tail stays as defence in depth.
   - The backend test's long `--basetemp` limit is not a defect.
