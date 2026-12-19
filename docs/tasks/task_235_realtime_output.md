# T-235 — Real-time output: settling, stills, 360° panoramas, camera paths and video (backend and client)

**Milestone:** P4.M4 Presentation and VR. **Depends on:** T-234 (the looks and the sun), T-233 Part A
(placing through `Origin`). Part B needs Part A.
**ADRs:** 0025 §1, §4, §5 and §8; 0014 (variant entities), 0013 (commands), 0007 (baked tables), 0019, 0001.
**Estimate:** Part A medium, L, 7–9 h; Part B high, L, 8–10 h.

## Context

D20 asks for stills, camera-path videos and 360° panoramas. ADR 0025 makes them in the client, from the live
scene in the presentation look. Every frame is captured only once the view has **settled**: nothing streaming,
nothing waiting to be built.

**Camera paths** are variant entities edited by commands. The backend bakes a path into a pose table at a frame
rate, as frame tables are baked. The client and the Blender bridge (T-236) both read that table, and the client
never evaluates a spline.

What exists:
- `ViewCapture` (T-146 B) captures the 3D view for MCP;
- the capture harness waits for the terrain and context fields with their own `settled()`;
- the 3D view is one `SubViewport` (`main.world_viewport()`).

## Deliverables

**Part A: settling, stills, panoramas, the Output mode.**
- `client/addons/coypu_viewport/view/view_settle.gd` (`ViewSettle`), new: contract 1.
  - Every streaming source implements its two methods: the terrain, context and basemap fields, the track
    corridor, the corridor surfaces, the object layer, structure meshes, the junction layer and swept meshes.
  - The terrain and context fields' existing `settled()` is reused.
- `client/addons/coypu_output/`, new addon, with its `addon.cfg` using `coypu_core`, `coypu_viewport` and `coypu_shell` (for `UserSettings`):
  - `output_mode.gd`: the Output mode panel;
  - `output_queue.gd`;
  - `realtime_still.gd` (`RealtimeStill`);
  - `panorama.gd` (`Panorama360`), `cube_to_equirect.gdshader` and `cube_to_equirect.gd` (`CubeToEquirect`, the
    CPU reference of the mapping).
- The shell: an Output entry that opens the mode; the results folder as a user setting.
- `client/tools/capture/capture_driver.gd` and `scenario.gd`: a shot key `"wait_settled": true` that uses
  `ViewSettle`. The existing waits stay as they are.
- Tests:
  - `client/tests/unit/test_view_settle.gd`, `test_cube_to_equirect.gd`, `test_output_queue.gd`;
  - `client/tools/capture/scenarios/output_kralupy.json`: a still, a supersampled still and a panorama, including
    a colour-cube panorama check.

**Part B: camera paths and video.**
- Backend:
  - `backend/packages/design/src/coypu_design/camera_path.py` (pure): `CameraPathSpec`, validation, and
    `bake(spec, context, fps) -> PoseTable`;
  - `backend/packages/document/src/coypu_document/camera_path_rows.py`: a `DesignTable` registration for the `camera_path` kind;
  - `backend/packages/protocol/src/coypu_protocol/messages_camera_path.py` and
    `backend/packages/server/src/coypu_server/camera_path_commands.py`, new (the server's naming; T-208 D for the protocol module);
  - `docs/data-contracts/camera-path.md`, new;
  - the manual chapter `28-presentation-and-output.md` in `docs/manual/en/` and
    `docs/manual/cs/`: the presentation look, the sun, stills, 360° panoramas, camera paths and video.
- Client:
  - `client/addons/coypu_output/camera_path_editor.gd`: the list, the timeline with keyframes, "Add keyframe"
    from the current view, preview;
  - `video_writer.gd` (`VideoWriter`).
- Tests:
  - `backend/tests/test_camera_path_bake.py`, `test_camera_path_commands.py`;
  - `client/tests/unit/test_camera_path_preview.gd`, `test_video_writer.gd`.
- **`variant.compare`:** filters the `camera_path` kind out. `DesignTable` has no compare-exclusion flag, so the filter is
  in the method.
- **Methods.** Add the feature's tuple to `FEATURE_METHODS` (T-208 D), its server modules (`camera_path_commands.py` and `camera_path_views.py` (for `camera_path.bake`)) to T-208 C's map, and every new error sentence to its package's `message_keys` table (ADR 0019; T-184 C's walk checks every module).

## Contract

1. **`ViewSettle`** (Part A).
   - `register(source: Object)`, where a source has `settled() -> bool` and `settle_name() -> String`.
   - `settled() -> bool` is true when every registered source is settled.
   - `pending() -> PackedStringArray` names the sources that are not.
   - `wait_settled(timeout_s: float = 10.0) -> Dictionary` is awaited. It returns `{ok: true}` after two
     consecutive settled frames, or `{ok: false, pending: [...]}` at the timeout. Two frames are needed because a
     camera move starts requests only in the next `_process`.
   - Capture failures report the pending names under the key `output.not_settled {names}`.
2. **Stills** (Part A).
   - `RealtimeStill.capture(spec: Dictionary) -> Dictionary` is awaited. The spec is
     `{width, height, supersample: 1 | 2, look: "presentation" | "engineering", path}`.
   - It renders an offscreen `SubViewport` that shares the 3D view's `World3D`, with its own camera copying the
     active camera's pose and vertical field of view. The look is applied to that viewport only.
   - It waits for `wait_settled`, then two drawn frames. It reads the image, reduces it by the supersample factor
     with Lanczos, and writes a PNG.
   - It returns `{ok, path, width, height, settle_s, render_s}`.
   - Sizes go up to 7 680 × 4 320; times 2 they stay within 16 384. A size the GPU cannot allocate is refused
     with `output.still_too_large`, and the session stays usable.
   - Editing overlays are excluded unless the look's "Show editing overlays" is on.
3. **Panoramas** (Part A).
   - `Panorama360.capture({width, path, look}) -> Dictionary` makes six square renders of 90° from the active
     camera's position, each `width / 4` pixels.
   - `cube_to_equirect.gdshader` turns them into a `width × width/2` equirectangular image. The horizon is level,
     and the centre column faces the camera's heading.
   - `CubeToEquirect.direction_of(u, v) -> Vector3` and `face_of(direction) -> Dictionary {face, uv}` are the
     mapping the shader implements, in GDScript, for the tests.
4. **The Output mode** (Part A).
   - It lists stills and panoramas (Part B adds video, T-236 B adds offline output), each with its settings and
     a "Render" button.
   - A queue runs one item at a time, with progress and Cancel.
   - The results folder is chosen once and kept in `UserSettings`. File names are
     `<project>_<variant>_<kind>_<yyyymmdd-hhmmss>.png`.
   - Texts go through `tr()` and numbers through `Fmt`.
5. **`camera_path`** (Part B). A variant entity (ADR 0014), copied into a new variant. `variant.compare` filters the
   `camera_path` kind out (contract 5 and Deliverables). Its spec, a msgspec Struct stored as JSON:
   - common fields: `name`, `kind`, `fov_deg` (default 60, vertical) and `duration_s` (derived for
     `along_track` and `follow_run`);
   - `keyframes`: `[{t, position: [E, N, H], heading_deg, pitch_deg, roll_deg?, look_at?: [E, N, H], fov_deg?}]`
     - `t` strictly increasing from 0, at least 2 keyframes;
     - `heading_deg` is clockwise from grid north;
     - `look_at`, when given, replaces the heading and pitch;
     - positions are interpolated by centripetal Catmull-Rom, with the end points duplicated;
     - orientations by spherical interpolation of the keyframes' quaternions; the field of view linearly;
   - `along_track`: `{alignment_id, s_from, s_to, y, z, speed_mps, look_ahead_m, bank: false}`
     - the camera sits at `(s, y, z)` in the track frame, with cant applied only when `bank` is true;
     - it looks at `(s ± look_ahead_m, y, z)`, the sign following the direction of travel;
     - `s_to < s_from` drives backwards;
   - `follow_run`: `{run_id, view: "cab" | "chase", t_from, t_to, chase: {back_m, up_m, side_m}, eye: {height_m:
     1.6, setback_m: 0.6, side_m}}`
     - the cab eye point uses the same rule as the client's cab rig, whose constants become these defaults;
     - the chase camera rides the lead car's frame without roll.
6. **Commands** (Part B), each one history entry and undoable:
   - `camera_path.create {spec} -> {id, revision}`;
   - `camera_path.set {id, spec}`;
   - `camera_path.delete {id}`;
   - `camera_path.list -> {paths: [{id, name, kind, duration_s}]}` (read).
   - An `along_track` path whose alignment is gone, or a `follow_run` path whose run is gone, is kept. Baking it
     is refused with `camera_path.missing_source {id}`.
7. **`camera_path.bake {id, fps}`** (read, Part B).
   - `fps` is one of 24, 25, 30, 50 and 60. The frame count is `floor(duration_s · fps) + 1`, at most 36 000.
   - It returns `{id, revision, fps, frame_count, duration_s}` and the blobs:
     - `position`: `<f8` (n × 3), Godot axes relative to the base point;
     - `rotation`: `<f4` (n × 4), quaternions `(x, y, z, w)` in Godot axes, the camera looking down −Z;
     - `fov_deg`: `<f4` (n).
8. **Video** (Part B).
   - `VideoWriter.write({path_id, fps, width, height, look, folder}) -> Dictionary` bakes the path, then for each
     frame `k`:
     - poses the capture camera from row `k` through `Origin.local_of`;
     - seeks a bound run to `t_from + k / fps` with `PlaybackController.seek`;
     - waits for `wait_settled`, and writes `frame_<k:06d>.png`.
   - A `manifest.json` in the folder records the path id, revision, fps, size, look and frame count.
   - **Resume**: frames that exist are skipped when the manifest matches. A mismatch is refused with
     `output.video_resume_mismatch` unless `overwrite` is given.
   - The result is the PNG sequence. Encoding is T-236's `render.encode`, offered by T-236 B.
9. **Part A's open ends** (Part B; added 2026-12-18).
   - The Output mode's panel and the Measure panel never overlap: when both are open, the one opened later is
     placed beside the other, inside the view.
   - A terrain source counts as settled where it has no tile to load, so the view settles with the camera
     outside the terrain's extent. Today `wait_settled` times out there, naming the terrain.

## Acceptance criteria

**Part A**
1. **Settling.**
   - With fake sources, `wait_settled` returns `ok` only after two consecutive settled frames.
   - It fails at the timeout, naming the unsettled sources.
   - Every streaming source listed in Deliverables is registered, which a test checks against the scene's
     nodes.
2. **Stills** (capture scenario, target PC).
   - A 3 840 × 2 160 still of the Kralupy scene is written in at most 5 s after settling.
   - A supersampled 1 920 × 1 080 still has that size and less aliasing than a plain one, measured as the edge
     energy along a mast's silhouette.
   - 7 680 × 4 320 renders. With supersampling 2 it either renders or is refused with its key, and the report says
     which.
3. **Panoramas.**
   - `direction_of` and `face_of` round-trip 1 000 seeded directions within 1e-6 rad.
   - The colour-cube scene (six coloured quads around the camera) gives the expected face colour at 26 known
     directions of the equirectangular image.
   - A smooth sky gradient shows no seam: neighbouring pixels across face borders differ by at most 2/255.
4. **The queue** runs items in order, one at a time; Cancel stops the current item and leaves no partial file.

**Part B**
5. **Baking keyframes.**
   - The path passes through each keyframe within 1e-9 m at its time.
   - A reference centripetal Catmull-Rom written in the test agrees within 1e-9 m on unevenly spaced keyframes.
   - Orientations at keyframe times equal the keyframes' within 1e-9. The frame count follows contract 7.
6. **Along track.** On Kralupy, the positions equal `coypu_kernel.lrs.frames` positions plus the offset within
   1e-6 m at 20 sampled stations, and the view directions point at the look-ahead points within 1e-6 rad.
7. **Following a run.** The cab view's poses equal the client's cab rig on T-112's golden `shared/golden/trainset_chain.json` within 1 mm and
   0.01°.
8. **Commands.**
   - Each command undoes and redoes byte for byte, and survives save and reopen.
   - A new variant copies its paths.
   - A path whose alignment was deleted is listed, and baking it is refused with its key.
9. **The client never evaluates a spline.** With a stub backend whose bake returns a known table, the preview's
   camera poses equal the table rows, through `Origin.local_of`, within 1e-4 m.
10. **Video.**
    - A 10 s path at 30 fps writes 301 frames, `frame_000000` to `frame_000300`.
    - With a run bound, the trainset's lead position in frame `k` equals the run's at `t_from + k/30` within 1 mm.
    - Stopped after 100 frames and restarted, it writes only the missing frames. A different revision refuses to
      resume with its key.
11. **Budgets.**
    - Baking 36 000 frames takes at most 1 s.
    - Video runs at 2 frames per second or more at 1 920 × 1 080 on the target PC, with the view settled.
12. **Part A's open ends.** (Read 2026-12-19: neither clause reproduced on Part A's tree. Part B's guards hold
    them, and one of its unit tests fails on that tree. F218 is probably the terrain case.)
    - With the Output mode and Measure both open, in engineering at 1280 × 800, their rectangles are disjoint.
    - `wait_settled` returns within 2 s with the camera over a place outside the terrain's extent.
13. **Mutants**, each killed by a named test:
    - uniform instead of centripetal Catmull-Rom;
    - linear interpolation of quaternions without normalising;
    - one settled frame accepted instead of two;
    - a video frame captured before settling;
    - the run's clock not following the frame index;
    - the panorama's faces swapped (±X).

## Out of scope

- The offline path, encoding to MP4 and the Blender job (T-236).
- Stereo 360°, depth of field, motion blur.
- Recording a path by flying it live.
- Camera paths in VR.

## Verification

The Phase 4 conventions in `docs/tasks/README.md` apply to every check below.

- The backend and client suites, ruff, `check_deps`, `gen_protocol_docs --check`, `check_strings.py`.
- The capture scenario with each picture looked at, and the panoramas opened in an image viewer.

## Report back

- Deviations first. The still and video timings, the supersampling outcome at 7 680 × 4 320, the mutant table.
- **Verify first** (unconfirmed for Godot 4.7): the largest `SubViewport` the target GPU allocates with the
  presentation look, and reading an offscreen `SubViewport`'s texture in a windowed run.

## As built, Part A (2026-12-18)

The review accepted these readings of the contract:

- Five streaming sources count what they still load. `ViewSettle.register()` returns whether it took the
  source. A source that enters the scene later registers itself when it is added.
- A capture switches the look for its own duration. TAA gets 12 frames to settle. The panorama's faces are drawn
  with TAA off. A capture waits for drawn frames, not process frames.
- A panorama's seam is measured as the step across a face border minus the largest step inside a face.
- Files are written as `.part` and renamed when complete.
- The edge comparison moves the scenario's mast onto the camera's line of sight first.
- A still's memory is estimated as (56 + 17 × samples) bytes per pixel. A still over 5 GiB is refused before
  anything is allocated (F200).
- The Output entry is on the Animate tab, after the Runs group: the Home tab has no room at 1280 px (F187).
- A failed item's text is read through `Messages.text` (F192).

## As built, Part B (2026-12-19)

The review accepted these readings of the contract:

- A camera path's list entry carries its spec. The row stores canonical JSON, `{spec, track_is_design}`, since
  the design package is pure and uses no msgspec.
- The field of view is vertical; the chase camera stays level.
- Video sizes are 1280 × 720, 1920 × 1080 and 3840 × 2160. A video's folder has no time stamp, so rendering
  again resumes it.
- The Output mode has Pictures and Video tabs and is placed in a free corner of the view.
- `ViewSettle` uses `TerrainField.settled_where_loadable()`. The capture driver still uses `settled()` (F218).
- A path camera keeps the terrain and context streaming around it while it is in use; the integration keeps it
  ahead of T-238 B's `stream_camera()`.
- Measured: 36 000 frames bake in 26 to 44 ms of 1 s; video runs at 2.6 to 2.8 frames a second at 1920 × 1080,
  against 2.
- The following-a-run clip starts 3 s later than the along-track one, because that video moved the playback.
