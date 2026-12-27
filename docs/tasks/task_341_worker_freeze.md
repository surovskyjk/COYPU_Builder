# T-341: The client's tests freeze

**Milestone:** P4.M4. **Depends on:** nothing. **ADRs:** 0007, 0011. **Beside it:** T-326 and T-340 change the VR files and the app's start and
end, so the edits there stay small.

## Context

Both client jobs of CI stood still for 6 hours inside `test_terrain_field.gd`, on ba3a5c60 and 6437b6e8, and blocked every open pull request.

## Preconditions

F547 (64679789) had made the ground's and the pointer's jobs high-priority tasks.

## Deliverables

- `client/project.godot`, `client/addons/coypu_viewport/scene/terrain/terrain_material.gd`, `client/tests/unit/test_picture_compression.gd`
- `tools/run_client_tests.py`, `backend/tests/test_run_client_tests.py`
- `client/addons/coypu_xr/desktop/headset_probe.gd`, `headset_facts.gd`, `client/tests/unit/test_headset_probe.gd`, `test_headset_helper.gd`

## Contract

1. **The freeze.** Its cause is measured, not guessed, and repaired. What F547 won is kept if it can be.
2. **The runner has two hang guards:** `--silence-limit` (20 minutes without output) and `--run-limit` (150 minutes in all), both in minutes.
   When one strikes, the runner ends Godot and what this run started, and nothing else, says which guard it was and which test was running,
   and exits with 124.
3. **The headset helper** never asks the engine again about a process it knows has ended, and leaves no zombie. Its tests ask in a way that
   is right on Windows and Linux.

## Invariants

Every script that starts a backend has a deadline. No test is skipped or weakened. Windows behaves as before.

## Acceptance criteria

- `test_terrain_field.gd` finishes in 10 of 10 runs in a row on 4 processors, where it froze before.
- The runner's guards are tested with small stand-in programs, on both systems.
- The five headset cases pass on Linux, and the engine's "is not a child of the calling process" is not in their output.

## Out of scope

Quitting with ordinary tasks still queued (Godot issue 126038), `.github/`, and a GPU compressor that is safe to use.

## Verification

From `backend/`: `uv run pytest tests/test_run_client_tests.py`, then `uv run python ../tools/run_client_tests.py -a <suite>` for the suites above and
for `tests/integration/test_terrain_field.gd`, and the lint steps of `ci.yml`.

## Report back

The counts of runs before and after, what is not proven, and what the user loses.

## As built

- **The cause is the engine's GPU texture compressor.** An imagery job calls `Image.compress`. With `compress_with_gpu` on, which is the engine's
  default, every such call goes to one long-lived task of the same worker pool, the "Betsy pump task", and waits for it, even in a headless run.
  While that task has nothing to do it yields, and the engine runs other tasks on its thread, on top of it. When one of them is an imagery job, the
  job waits for the compressor that lies under it on the same thread. Neither can go on, and every later picture waits as well. The main thread
  then waited for such a job in `TerrainField._exit_tree`.
- **How it is known.** The stacks of the frozen process show it: one worker is in the pump task, in its yield, in a script's job, in the compressor's
  wait; the others sleep. The jobs left at the end were imagery jobs, not ground jobs. A project of one script, with no code of ours, sticks the
  same way.
- **Why it came with F547.** High-priority ground jobs fill all four threads, so the compressor's thread is lent out often. Ordinary priority only
  hides it on 4 threads: the small project with 16 workers sticks with ordinary tasks alone.
- **The repair** is `rendering/textures/vram_compression/compress_with_gpu=false` in `project.godot`, so a picture is compressed on the worker that
  decoded it, and waits for nobody. The priorities of F547 stay, and so does the wait in `_exit_tree`, which is right once every job ends.
- **What it costs.** The processor's BC1 is a little coarser than the GPU's: 38.0, 35.6 and 30.7 dB against 44.9, 39.1 and 32.8 dB on three
  synthetic pictures. It takes about 1 ms for a 512 × 512 tile.
- **The other waits on the main thread** (`context_field.gd`, `reality_mesh_field.gd`, `point_cloud_field.gd`, `texture_store.gd`, `worker_image.gd`,
  `pointing_collision.gd`, `dxf_files.gd`) do not have the fault: none of their jobs compresses a picture or waits for another task. Before, they
  could be held up by a stuck picture that kept an ordinary place.
- **The runner** reads the output on a thread of its own and waits for it with a deadline. On Windows a job object holds Godot and all it starts.
  On Linux the run's processes are Godot's descendants and those whose environment names this run's own `COYPU_BUILDER_HOME`. The longest quiet
  test in the last green CI run took 67 s, and a whole client job 26 minutes.
- **The headset tests.** On Linux `OS.kill` collects the child itself and does not note that it ended, so a later question prints the error. The app
  did not ask after a kill; it did ask twice about a child that had ended by itself, which it no longer does. The tests look for the process in
  `/proc`, where a zombie would still show.
