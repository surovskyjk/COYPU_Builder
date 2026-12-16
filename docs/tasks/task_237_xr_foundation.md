# T-237 — XR foundation: `coypu_xr`, VR mode, the rig, the simulated interface, the VR look, frame timing and comfort (client)

**Milestone:** P4.M4 Presentation and VR. **Depends on:** T-233 Part B (the floating origin with `follow`),
T-234 (`ViewLook`, whose `vr` entry this task fills).
**ADRs:** 0026 §2, §5, §7 and §8; 0011 (decisions 1, 2, 3 and 5); 0019; 0001.
**Estimate:** high, L, 8–10 h.

## Context

ADR 0026 brings review-only VR into the MVP: PC VR through OpenXR, with the headset streamed from the target
laptop.
- **VR is a launch mode.** The app started with Godot's `--xr-mode on` initialises OpenXR, and "Enter VR"
  switches the 3D view to the headset. Without it, the command is disabled and says why.
- **Development runs without a headset** through `MockXRInterface`, a scripted XR interface.
- **The VR look** is cheaper than the others: multiview stereo, MSAA 2×, fixed foveation through variable-rate
  shading, hard shadows with two cascades, no screen-space effects.
- **A frame-timing monitor** records the numbers the acceptance needs.
- **Comfort**: snap turns, and a vignette under acceleration.

The cab rig was built for this (T-124): `CabCamera` is posed from the lead car, and its child camera carries
only a local offset, so an `XROrigin3D` and an `XRCamera3D` can take their places.

This task builds the foundation. The review modes (cab, walk, table-top), the wrist panel and measuring are
T-238. Markups are T-239. Tuning and the headset sessions are T-240.

## Deliverables

- `client/addons/coypu_xr/`, new addon. Its `addon.cfg` uses `coypu_core`, `coypu_viewport` and
  `coypu_shell`, and `client/scene/main.gd` wires it in.
  - `xr_session.gd` (`XrSession`): availability, Enter VR and Leave VR (contract 2);
  - `xr_rig.gd` (`XrRig`): an `XROrigin3D` with an `XRCamera3D` and two `XRController3D`s (contract 3);
  - `xr_input.gd` (`XrInput`): the input names the rig reads, and edge detection;
  - `comfort.gd` (`XrComfort`) and `vignette.gdshader`: snap and smooth turns, the vignette (contract 6);
  - `frame_timing_monitor.gd` (`FrameTimingMonitor`): contract 5;
  - `xr_mirror.gd`: the left eye shown in the desktop 3D view;
  - `openxr_action_map.tres`: the engine's default OpenXR action map, with the standard interaction profiles the engine
    ships, bound to the names of contract 4. The docs name no device; a device-specific check goes to T-240's private
    session notes. (Amended 2026-12-16: the map keeps the Khronos generic controller and the hand-interaction
    profile; the vendors' profiles were taken out with their names. T-240 adds the reference headset's profile if
    its runtime needs one.)
  - `testing/mock_xr_interface.gd` (`MockXRInterface`): contract 7. It is registered only by the tests and by
    `--xr-mock`.
- `client/addons/coypu_viewport/view_looks/view_look.gd`: the `vr` look's values, read from
  `view_looks/vr_look.json` (contract 8).
- `client/project.godot`, the composition root:
  - `xr/openxr/enabled=false`, so `--xr-mode on` turns it on;
  - `xr/openxr/startup_alert=false`;
  - `xr/shaders/enabled=true`;
  - `xr/openxr/default_action_map` set to the action map above.
- `client/addons/coypu_core/core/cli_args.gd`: the user argument `--xr-mock`.
- The ribbon: "Enter VR" and "Leave VR" in the `view` group of the Home tab (`Ribbon.add_group`), with keys in `tr()`.
  They are icon buttons with the name first in the tooltip: with text, the Home tab was 1321 px wide at 1280 px.
  (Amended 2026-12-16.)
- `tools/run_dev.ps1`: a `-VR` switch that adds `--xr-mode on`.
- the manual chapter `30-vr-review.md` in `docs/manual/en/` and `docs/manual/cs/`, new:
  starting in VR mode, the supported OpenXR runtimes in generic words, comfort settings.
- Tests, new:
  - `client/tests/unit/test_mock_xr_interface.gd`, `test_xr_session.gd`, `test_xr_comfort.gd`,
    `test_frame_timing_monitor.gd`;
  - `client/tests/integration/test_xr_origin_follow.gd`.

## Contract

1. **Launch.**
   - `XrSession.available() -> bool` is true when the primary XR interface is initialised and its session is
     running. That interface is OpenXR, after `--xr-mode on`, or the mock.
   - `unavailable_reason() -> String` returns a `tr()` key, one of:
     - `xr.not_vr_mode`: started without `--xr-mode on`;
     - `xr.no_runtime`: OpenXR failed to initialise;
     - `xr.no_session`: the runtime is up but the headset is not ready.
2. **Enter and Leave.**
   - `XrSession.enter() -> bool`, when available:
     - stores the desktop rig and the look;
     - sets `CameraManager.follow_enabled` to false (T-233 contract 5);
     - places the `XrRig`;
     - sets the 3D view's `SubViewport.use_xr = true` and switches the look to `vr`;
     - emits `entered`.
   - `leave()` reverses each step and emits `left`. The runtime ending its session (stopping, or lost) leaves VR
     by itself.
   - While in VR, the desktop 3D view shows the left eye (`xr_mirror.gd`).
   - **Fallback**, if the verification finds that a `SubViewport` cannot drive XR and be mirrored: a second,
     hidden `SubViewport` with `use_xr` that shares the 3D view's `World3D`, and the desktop camera copying the
     head at a low update rate. Report it as a deviation.
3. **The rig.**
   - `XrRig` (extends `XROrigin3D`) has `mode` (`NONE` here; T-238 adds `CAB`, `WALK` and `TABLE`),
     `camera() -> XRCamera3D`, `hand(side: StringName) -> XRController3D`, and `place_at(anchor:
     PackedFloat64Array, yaw_rad: float)`.
   - `place_at` places the origin through `Origin.place`, so origin shifts move it.
   - On entering, the origin is placed 1.6 m below the desktop camera, at its yaw.
   - Each frame, the rig calls `Origin.follow(xr_origin.position + xr_origin.basis * camera().position)`, after its own
     update.
4. **Input names**, the same under OpenXR and the mock:
   - poses `aim` and `grip`;
   - buttons `trigger_click`, `grip_click`, `ax_button`, `by_button` and `menu_button`;
   - the thumbstick as Vector2 `primary`;
   - the analog floats `trigger` and `grip`.

   `XrInput` gives `just_pressed(side, name)`, `pressed(side, name)` and `axis(side) -> Vector2`.
5. **`FrameTimingMonitor`.**
   - `start(route_name: String)` and `stop() -> Dictionary`. While running, it records per frame:
     - `gpu_ms` and `cpu_render_ms`, the viewport's measured render times, with measuring switched on for that
       viewport;
     - `cpu_main_ms`: the process and physics time of the frame, measured by the monitor itself between a first and a
       last processing node. (Amended 2026-12-16: the engine's process-time monitor is the largest frame of the last
       second and includes drawing.)
     - `frame_ms`: the wall time between frames;
     - `draw_calls` and `primitives` of the frame;
     - `video_mem_mb`.
   - `stop()` returns, and writes to `user://xr_timing/<route>-<yyyymmdd-hhmmss>.json`:
     - for each series, `p50`, `p90`, `p99` and `max`, by nearest rank;
     - `frames`, `frames_over_22_2_ms`, and `frames_over_budget` against the thresholds given to `start`;
     - the look's switches, the per-eye size, the refresh rate the interface reports, and the build's version.
   - `live() -> Dictionary` gives the last second's p99s, for the panel (T-238 A).
6. **Comfort** (`XrComfort`, settings in `UserSettings`' `xr` section).
   - **Snap turn**: the right thumbstick's x past 0.7 turns by `snap_deg` (15, 30 or 45; default 30) about the
     head's vertical axis. It re-arms below 0.3.
   - **Smooth turn**: off by default; 90°/s when on.
   - **The view never rotates without the user's input.** The rig's yaw changes only through these turns, or
     through the cab's own motion (T-238 A).
   - **The vignette** narrows the view when the rig's horizontal acceleration exceeds 0.5 m/s². The
     acceleration is computed from its float64 positions over the last three frames, filtered with a 0.25 s
     time constant. Strength is `clamp((a − 0.5) / 1.0, 0, 1) · max_strength`, on by default, and can be switched
     off.
7. **`MockXRInterface`** (extends `XRInterfaceExtension`).
   - Name `"Mock"`. Two views. `eye_size` (default 2 064 × 2 208) and `ipd_m` (default 0.063) can be set, and the
     field of view per eye is 104° × 96°, symmetric.
   - Scripted: `set_head(t: Transform3D)`, `set_hand(side, aim: Transform3D, grip: Transform3D)`,
     `set_button(side, name, pressed)`, `set_axis(side, name, value)`, `set_float(side, name, value)`.
   - Controllers are `XRControllerTracker`s registered with `XRServer`.
   - `--xr-mock` registers it as the primary interface at startup, for the GPU proxy of T-240.
8. **The VR look** (`vr_look.json`, read by `ViewLook`). Its switches, with ADR 0026 §5's defaults:
   - `msaa`: 2;
   - `taa`: false;
   - `vrs_xr`: true;
   - `shadow_size`: 2 048;
   - `shadow_cascades`: 2;
   - `soft_shadows`: false;
   - `ssao`, `ssil`, `ssr`, `glow` and `volumetric_fog`: all false;
   - `render_scale`: 1.0;
   - `terrain_lod_scale`: 1.0;
   - `context_lod_scale`: 1.0;
   - `vegetation_far_m`: 200.

   Switching to `vr` and back restores every property, as T-234's contract 4 requires.

## Acceptance criteria

1. **Launch.**
   - Without `--xr-mode on` and without the mock, "Enter VR" is disabled, with the `xr.not_vr_mode` tooltip.
   - With the mock registered but its session not running, it shows `xr.no_session`.
   - With the session running, it is enabled.
2. **Enter and Leave** (with the mock, headless):
   - Entering sets `use_xr`, the `vr` look and the XR camera as current, and places the origin 1.6 m below the
     desktop camera within 1e-4 m, at its yaw within 0.01°.
   - Leaving restores the desktop rig's pose, the look and `use_xr`, property by property.
   - Ending the mock's session leaves VR by itself.
3. **Input.**
   - Each name of contract 4 set on the mock is read by `XrInput`.
   - A held button gives one `just_pressed`.
4. **Comfort.**
   - Snap turns rotate by exactly 30° about the head: the head's world position moves by less than 1 mm.
   - A held stick turns once.
   - A scripted 60 s of walking without turn input leaves the yaw unchanged within 1e-6 rad.
   - The vignette is 0 at 0.4 m/s², and rises with the acceleration above 0.5 m/s².
   - Switched off, it stays 0.
5. **Follow in VR.**
   - The mock's rig is moved 3 km along the Kralupy line in steps.
   - The head always stays within 1 024 m of `O`, and at least two shifts happen.
   - Every scene node keeps its position relative to the head within 1 mm across shifts, using T-233's check.
6. **Timing.**
   - On synthetic samples, the percentiles equal a nearest-rank reference written in the test, and the counts
     over 22.2 ms and over the budget are exact.
   - The JSON log has every field of contract 5.
7. **The VR look** matches `vr_look.json` property by property, and switching back restores the others.
8. **Stereo on the target PC** (no headset; recorded, not gated). The app started with `--xr-mock` and the
   Kralupy project renders the cab view in stereo at about 2k × 2k per eye in the VR look. The monitor's log of
   30 s is attached to the report. T-240 sets the gate.
9. **Mutants**, each killed by a named test:
   - a snap turn about the XR origin instead of the head;
   - a vignette that is strongest at rest;
   - "Enter VR" enabled without a running session;
   - the look not restored on Leave;
   - `CameraManager` still calling `follow` in VR;
   - percentiles by interpolation.

## Out of scope

- The wrist panel, cab ride, walkthrough, teleport, table-top and measuring (T-238).
- Markups (T-239).
- Tuning to the budget, and the headset sessions (T-240).
- A standalone headset build, and hand tracking (Phase 5).
- Editing in VR (D16).

## Verification

The Phase 4 conventions in `docs/tasks/README.md` apply to every check below.

- The client suite, isolated, with the new tests; `check_deps` for `coypu_xr`'s `addon.cfg`; `check_strings.py`.
- The app started normally, with no OpenXR start or error in its log, and started with `--xr-mock`.

## Report back

- Deviations first, including whether the fallback of contract 2 was needed.
- The 30 s stereo log of criterion 8, and the mutant table.
- **Verify first** (unconfirmed for Godot 4.7; spend the first hour here and report each result):
  - `--xr-mode on` overriding `xr/openxr/enabled=false`;
  - registering a GDScript `XRInterfaceExtension` as the primary interface, and whether that works in a
    headless run;
  - `SubViewport.use_xr`, and showing its left eye on the desktop;
  - `xr/shaders/enabled`'s cost to the desktop look's shader compile time;
  - `Viewport.vrs_mode = VRS_XR` under Forward+ with OpenXR;
  - `RenderingServer.viewport_set_measure_render_time` with `viewport_get_measured_render_time_gpu` and `_cpu`;
  - the frame's draw-call and primitive counters;
  - `XRControllerTracker`'s input names against the default OpenXR action map.
