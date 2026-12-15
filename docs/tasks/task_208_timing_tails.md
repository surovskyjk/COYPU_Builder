# T-208 — Timing tails: commits named by step, the derived track's round trips, a lazy handler registry, and protocol feature modules

**Milestone:** margin for Phase 4 under the existing targets, and the module layout Phase 4's parallel workers build on.
**Depends on:** wave 11 (T-206 and T-184 Part B landed).
**Findings:** F106, F107, F115.
**ADRs:** 0003 (off-loop work), 0007 (span-local deltas), 0013 §6–8 (previews, commits, jobs).

## Context

T-205 bought most of the commit margin. Three measurements are still over their targets, or unexplained:

| What | Now | Target |
|---|---|---|
| The exit rehearsal's commits on the station project (F115) | `design.edit` median 71 ms, up to 2443 ms; `generator.create` median 450 ms, up to 3076 ms; one `object.place` at 717 ms | 300 ms to the patched view (ADR 0013 §7) |
| The derived-track commit in the client (F107) | median 239 ms; the backend's part is 23 to 30 ms | median ≤ 200 ms |
| Backend start-up to READY (F106) | 5.79 s | ≤ 2 s |

The rehearsal's timings name the kind of request, not the step, so its tails are not yet attributed.

## Scope cut during the work (2026-12-15)

The worker found Part C large:
- `handlers.py` has 6 847 lines and 143 dispatch entries;
- about 50 test files reference `handlers.<name>`;
- T-184 Part C edits the same file in parallel.

Part B needs either a cached-page scheme or a protocol change. So T-208 keeps:
- Part D, as written. The variants are its example feature.
- From Part A, the step-named timing record and the profiling hook (`COYPU_PROFILE_DIR`, off by default).
  Also the warm-up of the modules that requests imported on first use.
- Part C, narrowed to **a lazy map for feature modules**:
  - `coypu_server/features.py` holds `FEATURE_HANDLERS`, which maps a method to its module, its function
    and whether it is a command;
  - dispatch resolves an entry on its first call;
  - `commands.is_command` answers from the map without an import;
  - the existing handlers stay in `handlers.py`.

The tail fixes, Part B and the move of the existing handlers are T-209.

## Deliverables

### A. Commits named by step, and their tails attributed (F115)

- The e2e timing summary (`backend/tests/e2e/conftest.py`) names the step and the request of every sample, and
  prints the slowest ten.
- Profile each sample over 300 ms, server-side, with the profiling hook the commit path already has (T-205). If
  it has none, add one behind an environment variable.
- **Fix** each tail whose cause is local to one step, such as:
  - a re-solve of every junction where one changed;
  - a full check run where a span would do;
  - a generator that rebuilds outputs it could keep.
- **Report** each tail that needs a design change: the step, the time, the profile's top five functions and the
  change it needs.

### B. The derived track's span patch in fewer round trips (F107)

- The commit's reply already names the spans of both designs. The client then fetches:
  1. the chunk list;
  2. the track pages of the edited design;
  3. then those of the derived design.

  Fetch the two designs' pages in parallel, or fetch both spans in one request, whichever the measurement favours.
- No view shows a derived track that is out of step with its source for more than one frame.

### C. A lazy handler registry (F106)

- The registry maps each method to the module that implements it.
  - A module is imported on its method's first call.
  - The frame-rate methods (`alignment.frame_table`, `run.get` and the preview methods) stay eager.
- The warm-up after READY (T-201) still imports the rest in the background, so a first call after warm-up pays
  nothing.
- `tools/gen_protocol_docs.py` and the MCP tool list still see every method, without importing the modules.
  The mapping is the single source.
- The map also says whether a method is a command (ADR 0013), so `is_command` answers without importing the
  method's module.

### D. Protocol feature modules, for Phase 4

Almost every Phase 4 task adds methods and messages. Phase 4's workers run in parallel, so each feature keeps its
messages in its own module and touches the shared files at one line.

- `coypu_protocol/spec.py` holds the shared types: `MethodSpec`, `Stability`, `ErrorCode`, `EventSpec`,
  `ErrorInfo`, `MessageRef`, `IssueDTO` and `SpanDTO`. `messages.py` re-exports them, so every import that works
  today still works.
- `messages.py` builds `METHODS` from its own tuple and from `FEATURE_METHODS`: a list of feature modules
  (`coypu_protocol/messages_<feature>.py`), each with its own tuple of `MethodSpec`s. A feature module imports
  only `spec.py` and the DTOs it shares, never `messages.py`, so there is no import cycle.
- Move one existing feature as the example, the smallest that has its own DTOs (for example the variants).
  The protocol docs stay byte-identical.
- `docs/tasks/README.md` gains a short section, "Adding methods": add the tuple to `FEATURE_METHODS`, the
  server modules (`<feature>_commands.py`, `<feature>_views.py`) to Part C's map, and every new error sentence to
  the package's `message_keys` table.

## Acceptance criteria

1. **A.**
   - The summary prints step names.
   - Every e2e sample over 300 ms is fixed, or listed in the report with its profile.
   - The slow selection's `design.edit` and `generator.create` maxima fall below 1000 ms on the dev laptop, under
     the lock, with the CPU reading in the report.
2. **B.**
   - T-196's derived-track commit test: median ≤ 200 ms, and at least 90 % ≤ 300 ms. Run it 10 times alone, under
     the lock, together with a control run on the base in the same lock window.
   - A test shows that the derived design's pages are requested before the edited design's have all arrived.
3. **C.**
   - READY ≤ 2 s at the median of 10 starts, or at most half the base's median on the same machine in the same lock
     window when the CPU reading is under 90.
   - Every IPC method answers after a cold start; a test calls each once.
   - The protocol docs and the MCP list are unchanged.
   - `is_command` answers for every method without importing its module.
4. **D.**
   - A test imports a feature module alone, without `messages.py`, and finds its methods in `METHODS` after
     `messages.py` is imported.
   - The moved example feature's protocol docs are byte-identical.
   - A method listed in a feature module and missing from `METHODS` fails a test.
5. **Mutants**, each killed by a named test:
   - the client fetches the two designs one after the other again;
   - the registry imports a frame-rate method's module lazily;
   - the mapping misses a method;
   - `FEATURE_METHODS` drops a feature module.
6. **Suites.** The full backend suite, then the full client suite. No previously passing test is removed, skipped
   or weakened.

## Out of scope

- New targets. This task meets the existing ones.
- Track-mesh bakes in a process pool (T-205's out-of-scope note stands).

## Outcome (2026-12-15)

Landed with wave 12 (2d1583b):
- **D.** `coypu_protocol/spec.py` holds the shared types. `messages.py` re-exports them and builds `METHODS` with
  `FEATURE_METHODS`. The variants moved to `messages_variants.py` as the example. The protocol docs and the MCP
  tool list (72 tools) are byte-identical.
- **C.** `coypu_server/features.py`: `FeatureHandler(module, function, command=False)` and `FEATURE_HANDLERS`,
  empty in production, with `check_disjoint`. `app._handler_of` resolves a method from `DISPATCH`, then from the
  map, importing the module on the first call. `commands.is_command` reads the entry's flag. Undo, redo and
  history jumps need no map: they replay from the journal's before-images (ADR 0013 §2).
- **A.** The e2e timings name the step of every sample. `coypu_server/profiling.py` writes a profile of each
  request over `COYPU_PROFILE_OVER_MS` (300 ms) when `COYPU_PROFILE_DIR` is set.

Not done: the warm-up of the modules that first requests import. The worker never got the machine lock for its
trace, so it moved to T-209 A. "Adding methods" in `docs/tasks/README.md` gives the steps for a new method.
