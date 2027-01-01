# T-400: Faults from the Windows tests

**Milestone:** P4.M4. **Depends on:** nothing. **ADRs:** 0003, 0019. **Beside it:** the redesign (T-345 to T-363) and the repairs of T-384 change
other parts of `fmt.gd` and `backend.gd`, so the edits there stay small. The fonts of part C come with T-345 and T-350.

## Context

Jakub ran the tests on Windows 11 on 2027-01-01 and reported faults that are on master too:

- **F700.** `Fmt.local_time` uses today's offset from UTC for every date. In winter the sun time `2026-06-21T13:00:00Z` reads 14:00 instead
  of 15:00 in Prague.
- **F701.** `test_network_guard`, "the guard is lifted for a network test and put back", fails on every run with `pytest -n`.
- **F702.** Godot 4.7.2 crashed in two first imports of the client, at `IBMPlexSans-Italic.ttf`.
- **F703.** The preview of a catenary runs at 16.5 updates a second on the laptop, 54.5 on GitHub's Windows computer. 30 are asked for.

## Preconditions

`Fmt.local_time` (T-182), the network guard (T-242 A), `test_systems_live.gd` (T-198).

## Deliverables

- A: `backend/packages/server/src/coypu_server/local_offsets.py` (new), `handlers.py`, `backend/packages/protocol/src/coypu_protocol/messages.py`,
  `docs/protocol/ipc.md` (generated), `client/addons/coypu_core/core/fmt.gd`, `core/backend.gd`; tests `backend/tests/test_local_offsets.py` (new),
  `client/tests/unit/test_fmt.gd`, `test_backend_hello.gd`
- B: `backend/tests/network_guard.py`, `test_network_guard.py`
- C: `client/project.godot`, `client/tests/unit/test_import_threads.gd` (new)
- D: `backend/packages/server/src/coypu_server/full_speed.py` (new), `backend/packages/cli/src/coypu_cli/__main__.py`, `backend/tests/test_full_speed.py`
  (new), `client/tests/integration/test_systems_live.gd`
- `.github/workflows/ci.yml`, asked for by Jakub on 2027-01-01: a new commit on a pull request ends the run of the older one
- Taken over unchanged from pull request 19 (T-344, F596 to F598), because GitHub's run of this branch failed by the first of them: `client/tests/unit/test_layers_basemap.gd`,
  `client/tests/integration/test_terrain_field.gd`, `backend/tests/test_items_assemblies.py`

## Contract

1. **A, local time.** A UTC time is shown with the offset that the computer's zone has at that time, not today.
   - Godot knows only today's offset. So `session.hello` with the role `app` answers `utc_offsets`: the changes of the computer's offset from 1990
     to 2070, oldest first, each `[unix second it holds from, minutes east of UTC]`. Every other hello gets an empty list.
   - `Fmt.set_utc_offsets(pairs)` takes them. `Fmt.local_time(iso, bias_minutes)` keeps its signature.
   - Today's offset is used, as before, until the hello has come, and when the list does not give today's offset for now: then the zone was
     changed while the app runs.
   - Before 1990 and after 2070 the first and the last offset hold.
2. **B, the guard.** A guard installed in a process that inherited a guarded environment puts back the proxies from before the first guard. The
   first guard leaves them in `COYPU_TEST_PROXIES_BEFORE_GUARD`.
3. **C, the import.** The engine imports files one after another: `editor/import/use_multiple_threads=false`.
4. **D, the preview.** The cause is measured, not guessed. The live test prints what a slow rate consists of: the time of a frame, and the median
   time of a snap's and of a preview's reply. `coypu-builder-backend serve` asks Windows not to throttle its speed (`keep_full_speed`), which never
   fails the start. Other systems, other commands and processes that the backend starts are left as they are.

## Invariants

No dependency is added. No limit or test is loosened. The protocol version stays: the field has a default. No user-visible text changes.

## Acceptance criteria

- With Prague's offsets, June reads two hours ahead of UTC and December one, whether today is in summer or winter.
- `test_network_guard.py` passes with and without `-n`.
- The client's first import makes the same files as before.
- `test_systems_live.gd` prints the new line, and reaches its 30 updates a second on Jakub's free laptop in every one of 4 runs.
- On Windows, the process reads back that its speed is controlled and not throttled.

## Out of scope

A faster rule or snap. `test_drainage` and the small points of the same report, which other threads have.

## Verification

From `backend/`: `uv run pytest tests/test_local_offsets.py tests/test_network_guard.py tests/test_full_speed.py`, the same with
`uv run --with pytest-xdist pytest -n 2`, the tests of the protocol, `uv run python ../tools/run_client_tests.py -a <suite>` for the suites above,
and the gates of `ci.yml`.

## Report back

What was measured for C and D, and what Jakub should run on Windows.

## As built

- **C.** It is a fault of Godot, [issue 111039](https://github.com/godotengine/godot/issues/111039), seen there with 4.7.2 on Windows too:
  files imported at the same time look up the defaults of their class without a lock. The setting can go once Builder uses a Godot that has
  the repair, expected in 4.8.
  - Reproduced on Linux with only the three fonts: 1 of 421 first imports ended in a segmentation fault, and its last line was
    `IBMPlexSans-Italic.ttf`, as on the laptop. With one thread none of 301 did, which alone proves little at that rate; that only one file is
    imported at a time does.
  - The client's whole first import takes 16.7 s with one thread and 17.0 s with several, on 4 processors.
- **A.** The offsets come from `datetime.astimezone()`: on Windows `time.localtime().tm_gmtoff` is wrong by 2^32 s from 2038-01-19 on. Windows
  applies today's rule to every year, so there a few weeks each autumn from 1990 to 1995 are an hour off.
- **D.** Windows slows the backend down to save power. It has no window of its own, so Windows may take it for background work
  ([SetProcessInformation](https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/nf-processthreadsapi-setprocessinformation): without
  a word from the process the system infers its class of service).
  - Jakub's free laptop reached 15.5 to 23 updates a second in 15 of 16 runs, on master too, so neither other work nor a branch is the cause. It
    drew every frame on time; the backend's work took twice as long as in the fast runs (preview 14 ms against 6, snap 6 against 3), and so did plain
    additions. The waits for a thread and for the event loop stayed small.
  - With the throttling of speed and timers switched off and a 1 ms timer asked for, it reached 38.0 and 41.5, in turn with slow runs. With the
    timer alone it stayed at 17.0 and 16.5.
  - What is built asks for the speed alone, because the work itself was slow and not the waits. On the laptop it reached the limit in 7 of 7
    runs (35.0 to 48.5 updates a second), 3 of them in turn with master, which gave 19.5 to 20.0. The app with its window in front was not measured.
  - The packets are not held back: both ends of the connection switch Nagle's algorithm off.
