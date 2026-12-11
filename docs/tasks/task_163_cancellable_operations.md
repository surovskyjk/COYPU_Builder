# T-163 — Cancellable long operations: one cancel token, deadlines everywhere, a killable worker, no needless re-parse (F79, F81, F86, F90, F91)

**Milestone:** P2.M0 (runway). **Depends on:** T-164; Part B also on T-166 B2 (imports become commands).
**ADRs:** 0003 (threads and processes), 0013 §5 and §8 (revisions, background jobs).

## Context

The backend runs every parse off the event loop: in a thread through `_offload`, or in a child process over
`PROCESS_PARSE_BYTES` (8 MiB) through `coypu_io_gis.jobs.run_parse`. The protection is uneven.

**What already has a deadline.** GeoJSON, CityJSON, CityGML and INSPIRE buildings have `PARSE_DEADLINE_S`
(120 s) and a child that is terminated. Overpass scans are bounded. The mesh bake has a cooperative deadline.

**What has no deadline or cancel:**
- the OSM XML parse (F91: a crafted body inside the caps holds an open for about 14 minutes);
- LandXML, LAS, GeoTIFF and the `.coypub` open as a whole;
- the busy-server backoff, which is a plain `time.sleep` (F86). Cancel in the import dialog closes the dialog
  while the job runs on;
- GEOS repair: `make_valid` cannot be interrupted, so polygons over `MAX_REPAIR_VERTICES` (150) are dropped,
  not repaired (F79). `cuzk_atom.py` calls `make_valid` with no cap at all.

**The wire has no job ids, no progress and no cancel.** Cancellation happens only when a connection closes,
and even then the thread or child runs on.

**Two needless parses:**
- the import dialog parses a large file twice, once for `import.inspect` and again for `import.run` (F81);
- opening a project re-parses every embedded snapshot to detect a changed reading (F90): a 50 MB Overpass
  snapshot takes about 42 s to open.

ADR 0013 §8 says that kinematics re-runs, checks and quantities become jobs. Each is stamped with its
revision, can be cancelled, and is superseded by a newer revision, and they "use T-163's cancel-and-deadline
machinery". This task builds that machinery.

The task has two parts, one after another, in one worktree:
- **A, the internals:** the token, the deadlines, the worker, the backoff, parse sharing and open without
  re-parse, below the server. Part A does not edit `coypu_server`, so it can run beside T-166.
- **B, the wire and the client:** job ids, `job.cancel`, progress, the cancellable open and the import
  dialog's stopping state, after T-166 B2 has landed.

## Deliverables

**Part A:**
- `backend/packages/kernel/src/coypu_kernel/cancel.py` (new): the token. It is pure: `threading` and `time`
  only, no I/O.
- `coypu_io_gis`:
  - `jobs.py`: the child takes the token, and the worker of contract 4;
  - `fetch.py` and `providers/copernicus.py`: the backoff;
  - the readers, so each checks its token: `vector/osm_xml.py`, `terrain/las.py`, `terrain/raster.py`,
    `terrain/landxml_surface.py`, `geopackage.py`, `cityjson.py`, `citygml.py`, `inspire_bu.py`;
  - `sources/registry.py` and `runner.py`: the parse cache and the reading fingerprint;
  - `providers/cuzk_atom.py`: its uncapped `make_valid` goes through the worker.
- `coypu_io_landxml`: the reader checks the token.
- `coypu_io_mesh/context_mesh.py`: repair through the worker. The mesh bake's `check_deadline` becomes the
  token.
- `coypu_document`: a fingerprint stored with each snapshot source, with a migration if the schema needs it.
  Coordinate the schema version with T-166 A: if T-166 A has landed, add to schema 2; otherwise report
  before changing the version.
- Tests: `backend/tests/test_cancel_token.py`, `test_parse_deadlines.py`, `test_repair_worker.py`,
  `test_parse_cache.py`, `test_open_without_reparse.py` (all new).

**Part B:**
- `coypu_protocol`: `job_id` on long requests, `job.cancel`, the `job.progress` notification, and the error
  codes `E_CANCELLED` and `E_DEADLINE`.
- `coypu_server`:
  - a job registry in the session;
  - the handlers of `import.inspect`, `import.run`, re-import, `project.open` and the provider fetch run
    under a token;
  - `_reopen_source` uses the fingerprint.
- Client:
  - `coypu_core`: `Backend` and `Session` generate job ids and send `job.cancel`;
  - `coypu_shell`: the import dialog's stopping state, and the open's progress with a Cancel.
- Tests: `backend/tests/test_job_cancel.py`, plus client unit and integration tests.
- `docs/protocol/ipc.md`, regenerated; a "Jobs and cancel" section in `docs/data-contracts/import-framework.md`.

## Contract

1. **`CancelToken`** (`coypu_kernel.cancel`):
   - `CancelToken(deadline_s: float | None = None, label: str = "")`;
   - `.cancel()`, `.cancelled -> bool`;
   - `.check()`, which raises `Cancelled` or `DeadlineExceeded` (a subclass of `Cancelled`);
   - `.wait(seconds) -> bool`: sleeps, returns at once on cancel, and returns True when cancelled;
   - `.child(deadline_s)`: a token that is cancelled with its parent, with the earlier of the two deadlines;
   - `.remaining_s() -> float | None`.

   It is thread-safe. Its sentence names the label and the limit, as `too_slow` does today. The existing
   `check_deadline` functions and `MeshContext.deadline` are re-expressed on it, so there is one deadline
   mechanism.
2. **Deadlines.**
   - Every parse takes a token, with `PARSE_DEADLINE_S` as its default deadline:
     - LandXML, LAS, GeoTIFF, LandXML surfaces;
     - OSM XML (F91), GeoPackage, GeoJSON, CityJSON, CityGML, INSPIRE.
   - A reader checks its token at least every 50 ms of its own work: between elements, rows, features,
     buildings or blocks.
   - A child-process parse is terminated, then killed, on cancel, as on its deadline today.
   - A fetch checks its token between requests and while it waits.
3. **The backoff** waits with `token.wait`, never `time.sleep` (F86). A cancel during a 60 s wait ends it
   within 0.1 s.
4. **The repair worker** (F79).
   - **What runs there.** One long-lived child process, started on first use, runs GEOS work that cannot be
     interrupted in place: `make_valid` of polygons over `MAX_REPAIR_VERTICES`, and `cuzk_atom`'s repairs.
   - **Batches.** Work is sent in batches. Each batch has a hard timeout (default 5 s) and the caller's token.
   - **Overrun or cancel.** On either, the worker is killed and restarted, and that batch's polygons are
     dropped as today, with a warning naming the count.
   - **Results.** Polygons that were dropped before are now repaired when the worker answers in time.
   - **Fallback.** Small polygons stay in process, as today. The worker is a fallback for the large ones,
     not a new path for every polygon.
5. **Sharing one parse** (F81).
   - **The cache.** A session-scoped parse cache is keyed by path, size, `mtime_ns`, reader id and the reader
     options that change the result.
   - **What it holds.** `import.inspect` stores its parse there, and an `import.run` within 10 minutes reuses
     it. It holds at most 2 entries, and at most 512 MiB by the parse's estimate.
   - **Freshness.** A file changed on disk misses.
6. **Open without re-parse** (F90).
   - **The fingerprint.** On import, a snapshot source stores its reading fingerprint: the reader id, the
     reader's `READING_VERSION`, the content hash and the options.
   - **On open,** a source whose fingerprint matches the current reader loads its stored entities without
     parsing. A mismatch re-reads, as today, and the change report says why.
   - **Probe cost.** `osm_xml._classes` memoises its probe per tag set.
7. **Jobs on the wire (Part B).**
   - **Ids.** A long request may carry `job_id`, a client-made string. The server registers a token under it
     for the request's lifetime.
   - **Cancel.** `job.cancel {job_id}` cancels it, and the request fails with `E_CANCELLED`. A deadline
     fails it with `E_DEADLINE`. Each carries the sentence.
   - **Progress.** `job.progress {job_id, phase, done, total?}` is sent at most 10 times a second.
   - **A connection closing** cancels all its jobs, including threads and children, which stop within 1 s.
   - **The revision.** A job's reply carries the revision it started from (ADR 0013 §5).
8. **The open (Part B).**
   - `project.open` is a job. A source that misses its deadline or fails opens as unavailable, with its
     reason, and the project still opens.
   - Cancelling the open leaves the previous project, or none, exactly as before.
9. **The client (Part B).**
   - **Import dialog.** Cancel sends `job.cancel` and shows "Stopping…" until the request ends. Then the
     dialog closes.
   - **Opening a project.** It shows progress after 0.5 s, with a Cancel.
   - **No English matching.** The client matches no English text to recognise a cancel: it uses the codes.

## Invariants

- ADR 0003: a library that does not release the GIL or cannot be interrupted runs in a process.
- `coypu_kernel` stays pure. `check_deps` passes.
- Results do not change: the same file gives the same entities, GUIDs and change reports as before. The
  goldens are untouched.
- No new third-party dependency.

## Acceptance criteria

1. **The token.** Cancel and the deadline are observed by `check` and `wait`, across threads. A child token
   inherits its parent's cancel. Property tests run random cancels against concurrent waiters.
2. **Deadlines, one test per reader.** A body crafted to be slow and inside the caps is refused within its
   deadline plus 1 s. Use a test-only short deadline. This covers OSM XML (F91), LandXML, LAS, GeoTIFF,
   GeoPackage and the vector readers.
3. **The backoff.** A fetch waiting out a 503 with a 60 s Retry-After is cancelled within 0.1 s (F86).
4. **The worker.**
   - A crafted invalid polygon of 5000 vertices that took over 5 s in process is either repaired or dropped
     within 5.5 s, and the worker is restarted.
   - A large invalid wood polygon (2000 vertices, a figure-eight) is now repaired, through the worker. It was
     dropped before.
   - Killing the worker externally mid-batch is survived.
5. **Parse sharing.** Inspect then run on a 70 MB GeoJSON costs one parse, not two (count the parses), and
   about one parse's time. A touched file is parsed again.
6. **Open without re-parse.** The 50 MB Overpass snapshot project (built by the test from a synthetic body)
   opens in under 5 s, against about 42 s before. Report both numbers. A bumped `READING_VERSION` re-reads
   and reports it.
7. **Part B, the wire.**
   - `job.cancel` on an import parsing in a child ends it within 1 s, with `E_CANCELLED`, and no child
     process is left (check the process table).
   - Closing the connection does the same.
   - An open cancelled mid-source leaves the previous project open.
8. **Part B, the client.**
   - The import dialog's Cancel shows the stopping state and then closes.
   - The open shows its progress and cancels.
   - There are integration tests for both.
9. **Mutants**, each failing a test:
   - the backoff uses `time.sleep`;
   - a reader never checks its token;
   - the worker is not restarted after a kill;
   - the parse cache ignores `mtime_ns`;
   - the open skips the re-read on a fingerprint mismatch;
   - Part B: `job.cancel` does not reach the child.

## Out of scope

- The kinematics, check and quantity jobs themselves (T-170 B, Phase 2 and Phase 4 tasks). They use this
  machinery.
- Progress for every reader: `phase` and `done` are enough where a total is unknown.
- Crash recovery.

## Verification

- The full backend suite and the whole client suite, through `tools/run_client_tests.py`.
- `check_deps`, ruff, ruff format, `gen_protocol_docs --check`, and the goldens unchanged.
- A process-table check after the cancel tests: no orphan children.
- Each part ends with its own report.

## Report back (per part)

- Deviations first.
- Each criterion with its evidence and timings, before and after.
- The mutant table.
- The files changed, with the diff stat.
