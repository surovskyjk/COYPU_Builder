# T-296 — The one long frame in VR

**Milestone:** Phase 4, VR. **Finding:** F445 (high), with F349 and F420. **Depends on:** T-240's proxy. **ADRs:** 0027.

In every proxy run of 2026-12-23 one to six frames take 62 to 148 ms against a limit of 22.2, while the 99th percentiles are far inside their budgets (GPU 4.7 ms, main 5.0 ms).
It is not the PC's memory: after a restart, with 23 GB free, the longest frame was 148 ms (2 of 18 892 frames over 22.2 ms). In a headset this is a visible jerk.

## Contract

1. **Name it.** The route log keeps the ten longest frames, each with its time, segment, station, the main, render and GPU milliseconds, and what ran in it: tiles attached, meshes and
   materials built, pipelines compiled (`RenderingServer.get_rendering_info` and the pipeline compilation monitors), replies handled, nodes added, the app's own clocks. The console summary prints
   the three longest. Cheap enough to stay on.
2. **Remove the cause.** Likely ones, to be proved or ruled out: a shader or pipeline compiled when something first comes into view (warm it up while the project loads), a mode change of the route
   (cab to walk, a teleport), a level crossing or a vehicle built on first use, a big reply decoded on the main thread, a terrain tile's collision shape. Work on the main thread is split
   or moved, not hidden by a looser limit. The threshold stays 22.2 ms.
3. If time is left: F349 (one terrain attach a frame in VR).

## Acceptance criteria

1. Two runs of the proxy in a row with the longest frame under 22.2 ms, or, if a rest remains, the frames named with their cause and size in the report.
2. Unit tests for the log's selection of the longest frames, and for the warm-up.
3. The other gates are not worse (state all values before and after).

A run is `tools/run_vr_proxy.ps1 -Screen <n>`, about 4.5 minutes, under the machine lock. A search uses a shorter route of its own.

## As built

- **The log.** `coypu_xr/long_frames.gd` (`LongFrames`) keeps the ten longest frames, and `FrameTimingMonitor.longest()` gives them. Each has its time, segment, station and main,
  render and GPU milliseconds, and its wall time in five spans that add up to it: `process_ms`, `deferred_ms`, `draw_ms`, `physics_ms`, `rest_ms`. It also has the
  changes of the counters (pipelines by kind, nodes, resources, buffer and texture memory), what was attached (`StreamingClock.count`: terrain, imagery and context tiles, track
  chunks) and the backend's replies. The route log holds them as `longest_frames`, lists every frame that compiled a pipeline as `compilations`, and the console prints three.
- **The PC beside it.** `tools/run_vr_proxy.ps1` samples the processor, the threads waiting, the free memory and the pages read once a second (`pc_load.csv`), prints them beside the three longest
  frames, and marks a frame whose second had the processor at 90 % or more, or under 1 000 MB free. The gate is unchanged.
- **Ruled out: shaders and pipelines.** A run with an empty shader and pipeline cache of the engine (every proxy run has one) and an empty cache of the graphics driver (the engine's program under a
  new name; the driver then wrote a new cache file) compiled pipelines in 4 frames of the whole route. The longest of the four was 12.4 ms. So no warm-up was built, and there is no test for one.
- **The likely cause: other programs filling the processor.** The 148 ms frame came 6 minutes after the PC started, with main at most 9.6, render 1.6 and GPU 5.2 ms in its segment, so none
  of them held it. Twenty busy processes beside the short route gave the same picture on purpose: 35 frames over 22.2 ms, the longest 111 ms, with nothing attached, compiled or answered
  in the ten longest, and main at 4 to 11 ms in them. Without them the same route's longest frames were 18.4 and 18.5 ms.
- **How it happens.** The engine's main thread has Windows' multimedia priority 19, which Windows takes away for part of the time. Sampled every 13 ms in a loaded run, the
  main thread was ready but not running in 7.5 % of the samples, and in 259 of those 273 its priority was 3, below every ordinary program. A higher priority class did not help: the engine's process is
  above normal by itself (33 long frames), and a run set to high (32) was found at above normal again. The app has no setting for the main thread's priority, so nothing in the app was changed; the manual (chapter 30) and the session checklist say to keep the PC quiet.
- **Not proved.** The 148 ms frame itself was not logged, so its cause is an inference from the same signature. The runs of the night before had another picture, up to 54 ms of
  main and 46 ms of render in the walk and the table-top, on a PC with 11 to 414 MB free: memory being read back from the disk.
- **The runs of the finished tree.** Full route, on a PC that other work shared. Cold caches, the processor full in 39 of 270 seconds: two frames over 22.2 ms (24.9 entering the
  table-top and 23.1 after a teleport), each in a full second. The next, never full: none over, the longest 17.2 ms. In both, main p99 (8.18 and 8.55 ms of 8.0) and
  streaming p99 (2.36 and 2.37 ms of 2.0) missed; on the quieter PC of 07:26 they were 5.04 and 1.60 ms.
- **Open.** Two quiet runs in a row, all gates met. F349 was left out.
