# T-240 — VR performance pass and the headset sessions (client, with the user)

**Milestone:** P4.M4 Presentation and VR (its last task). **Depends on:**
- T-238 Part B (all review modes);
- T-239 (markups);
- T-241 Part A (a scenario-1 project to review);
- T-237's `FrameTimingMonitor` and `--xr-mock`.

**ADRs:** 0026 §5 (the budget and the VR look), §6 (acceptance), §7 (testing without a headset) and §8
(comfort); 0011.
**Estimate:** medium, M, 6–8 h, plus 2–3 sessions with the user of under an hour each.

## Context

ADR 0026's acceptance is native refresh without reprojection, measured over the cable link, on the target laptop
(8 GB mobile GPU), with the target headset streamed from it. The budget at 90 Hz:
- GPU p99 at most 9.0 ms;
- CPU p99 at most 9.0 ms, on the main thread and on the render thread;
- no frame over 22.2 ms;
- at most 2 500 draw calls, 4 million triangles and 5 GB of video memory;
- streaming at most 2 ms of the main thread per frame.

The rest of the 11.1 ms goes to the runtime's compositor and the link's video encoding.

**Development has run without a headset** so far. This task:
1. scripts one route through scenario 1, so every measurement is comparable;
2. runs that route through the **GPU stereo proxy** (`--xr-mock`, the headset's per-eye size, the VR look) to
   tune the look and the scene to a margin below the budget;
3. holds **two or three headset sessions** with the user, each under an hour, with checklists.

**Defaults accepted by the user (P4-D11):**
- the rate is 90 Hz. 80 Hz is used only with the user's agreement, after the tuning;
- the acceptance is measured with the headset vendor's own OpenXR runtime active over the cable link. A second,
  shorter run checks the app with the PC VR platform's runtime active (the user's current setting). The user changes
  the active runtime themself.

## Deliverables

- `client/addons/coypu_xr/route/xr_route.gd` (`XrRoute`): plays a route file (contract 1), driving modes,
  teleports, table gestures and playback on a timer. The head is the mock's in the proxy and the user's in the
  headset.
- `client/addons/coypu_xr/route/vr_route_scenario1.json`: the route (contract 1), a VR test asset.
- `tools/run_vr_proxy.ps1`: starts the app with `--xr-mock`, the scenario-1 project and the route, then prints
  the monitor's summary. Run on the target PC, never in CI.
- Tuning changes, each measured before and after with the proxy:
  - `vr_look.json`;
  - the VR LOD tables;
  - vegetation thinning;
  - streaming time slicing;
  - draw-call reductions such as merged static meshes and shared materials.
- Refresh rate: `XrSession` asks the OpenXR interface for 90 Hz when the runtime lists it, and logs the rate it
  got. When the runtime cannot be asked, the manual's VR chapter says where the user sets it.
- `docs/xr/headset_sessions.md`, new: the three checklists (contract 3), in generic words: no device serials, no
  account names.
- `docs/xr/vr_acceptance.md`, new: the results, filled in during the sessions (contract 4).
- `client/tests/unit/test_xr_route.gd`: the route player with the mock, headless.

## Contract

1. **The route** (`coypu/xr_route/1`, JSON):
   - `project`: the scenario-1 project built from T-241's recipe: the CI-sized one for the tests, the real-data
     one (inputs under `${COYPU_DATA}`) for the proxy gate and the sessions. Never a local path;
   - `segments`, in order:
     1. `cab`: 120 s from a start time of the run, at rate 1;
     2. `walk`: 60 s with five teleports at given stations and offsets, including one at the stretch's far end, about 14 km from the
        base point, and a 360° snap-turn sequence;
     3. `table`: 30 s at 1:500, a 90° yaw sweep, then presets 2 000 and 500.
   - `thresholds`: the budget of ADR 0026 §5.

   `XrRoute` starts `FrameTimingMonitor` per segment and in total, and writes one log with the segments and the
   whole.
2. **The proxy gate** (before session 1). On the target PC, three runs of the route through `--xr-mock` at
   2 064 × 2 208 per eye in the VR look, with frames capped at 90 per second. In the median run:
   - GPU p99 at most 8.0 ms, a margin of 1 ms for the compositor and the encoding;
   - CPU p99 at most 8.0 ms on each thread;
   - no frame over 22.2 ms;
   - at most 2 500 draw calls, 4 million triangles and 5 GB of video memory;
   - streaming at most 2 ms per frame at its p99.

   A missed number is tuned first, in this order: the look's switches (MSAA 4× to 2×, shadow size, vegetation
   distance), the LOD tables, then the scene's draw calls. Each change is recorded with its effect. If the gate
   cannot be met, the report says by how much, before any session.
3. **The sessions.** Each is under an hour. The user wears the headset; the worker runs the app, reads the logs
   and keeps the checklist. Nothing changes the user's system settings except the user.
   1. **Session 1, the setup:**
      - the active runtime and the link by cable;
      - the rate reported;
      - tracking and the rig (floor height, recentre);
      - each mode once, and comfort (snap turn, vignette, a level table);
      - one route run with the monitor and the runtime's performance overlay;
      - a list of fixes.
   2. **Session 2, the acceptance:**
      - the fixes checked;
      - the full route three times over the cable at 90 Hz with the headset vendor's runtime;
      - the overlay set so that reprojected or synthesized frames would show;
      - a review of scenario 1: a cab ride, a walk to a junction and to a bridge, the table-top, two
        measurements;
      - one markup on a mast, exported to BCF, imported in a fresh project and shown there;
      - one shorter route run with the PC VR platform's runtime active;
      - the user's comfort confirmation.
   3. **Session 3, only if needed:** checks of the fixes from session 2.

   Between sessions, the worker fixes and re-measures with the proxy.
4. **The acceptance record** (`docs/xr/vr_acceptance.md`) holds, per run:
   - the date, the build's version, the runtime path (in generic words), the rate, and the per-eye size;
   - the monitor's numbers against each threshold;
   - the overlay's counts of reprojected, synthesized and dropped frames, as the user reads them out;
   - the comfort checklist's answers.

   The hardware is described generically (a laptop with an 8 GB mobile GPU, 32 GB of memory). Screenshots
   showing account names or device identifiers are not kept.

## Acceptance criteria

1. **The route player** (headless, mock):
   - the segments run in order, for their durations within one frame;
   - the teleports land within 1 cm of their targets;
   - the log has every segment and the total, in T-237's format.
2. **The proxy gate** of contract 2 is met. The three runs' logs are attached to the report, with the tuning
   table: each change, and its effect on GPU p99, CPU p99 and draw calls.
3. **The headset acceptance** (session 2, over the cable at 90 Hz), ADR 0026 §6:
   - the app's monitor meets every number of ADR 0026 §5 in each of the three route runs;
   - the overlay shows no reprojected or synthesized frames, and fewer than 1 % dropped frames;
   - the markup on a mast opens as a topic on that mast in the fresh project;
   - the user confirms comfort: no unwanted rotation, a level table, a usable panel.
4. **The PC VR platform's runtime:** with it active, the route runs, and its numbers are recorded. They are not
   gated.
5. **If 90 Hz is missed** after tuning, the report gives the numbers at 90 Hz and at 80 Hz. 80 Hz becomes the
   acceptance rate only with the user's explicit agreement, recorded verbatim in the acceptance record.
6. **No regressions.** The desktop's capture scenarios and the client suite pass after the tuning. The tuning
   changes only the `vr` look and VR-only tables, never the engineering or presentation looks.

## Out of scope

- The wireless links, beyond starting one once if time allows. They are not measured.
- A standalone headset build (Phase 5).
- Tuning the desktop looks.
- Features found missing in the sessions: they go to the fix rounds (T-245 onwards) or Phase 5, as the architect
  decides.

## Verification

The Phase 4 conventions in `docs/tasks/README.md` apply to every check below.

- The client suite and the capture scenarios.
- The proxy runs and the headset sessions as above.
- The local-path scan over the new docs.

## Report back

- Deviations first; the proxy logs and the tuning table; the session dates and results; open fixes; the
  rate accepted and, if it is not 90 Hz, the user's words.
- **Verify first** (unconfirmed for Godot 4.7 and the runtimes): asking the OpenXR interface for a display
  refresh rate over the cable link, and reading back the rate the runtime uses.

## As built: Part A (9da37e2)

- **Route player.** `--xr-route <route.json>` plays a route (`coypu/xr_route/1`,
  `client/addons/coypu_xr/route/xr_route.gd`) once the project is shown: teleports, table-top views and
  pointing, each held for its frames. Under `--xr-mock` it quits after the route with the monitor's summary.
  `vr_route_scenario1.json` is scenario 1's route.
- **Proxy.** `tools/run_vr_proxy.ps1` runs the route on the desktop at 90 frames a second with vsync off and
  `-Screen` for the window's monitor. Exit codes 0 (met), 6 (missed), 1, 2, 4 and 5 (setup errors). The gate
  was met in three runs: GPU p99 4.7 ms, main-thread p99 5.4 ms against 8.0 ms, the longest frame 14.1 ms,
  streaming p99 1.7 ms against 2.0 ms. The first run gave GPU p99 9.8 ms and main-thread p99 29.7 ms.
- **The fixes it took.** An object pick bounded by the reach, with a 64 m cell index
  (`ObjectLayer.pick_ray`'s `max_m`); the pointer asks for its reach once; the pointing collision shares
  the 2 ms streaming budget (`StreamingClock`, `coypu_viewport/scene/streaming_clock.gd`), which the monitor
  reports as `streaming_ms`. MSAA 4× was not adopted: the proxy's GPU time barely moved, so the proxy may not
  show its cost on the headset.
- **Refresh rate.** The session asks the runtime for 90 Hz and reads back the rate it uses; the mock answers
  the same calls, so the tests cover the path. Over the cable it is checked in session 1.
- **Sessions.** `docs/xr/headset_sessions.md` holds the checklists of sessions 1 to 3, and
  `docs/xr/vr_acceptance.md` the acceptance table. Session 1 checks the refresh-rate line first, then F227's
  table-top limits, the table-top pointing cost at 1:500 and 1:2000, and the headset's GPU time against the
  proxy's.
- **Open.** F349: a terrain tile's surface costs about 1.45 ms of the main thread and the tile selection runs
  every frame.
