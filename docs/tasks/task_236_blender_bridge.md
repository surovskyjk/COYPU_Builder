# T-236 — The Blender bridge: offline stills, panoramas and path renders, and encoding (backend and client)

**Milestone:** P4.M4 Presentation and VR. **Depends on:**
- T-228 (the glTF scene export, `gltf.export` and its writer in `io-mesh`);
- T-234 (`scene.sun`, the material families);
- T-235 Part B (`camera_path.bake`, the PNG sequences).

Part B needs Part A.
**ADRs:** 0025 §6, §7 and §8; 0028 §6 (the glTF scene); 0013 (jobs, cancellation); 0012 (packages); 0019.
**Estimate:** Part A high, L, 8–10 h; Part B medium, M, 5–7 h.

## Context

D48 and D50 ask for photoreal stills and video from an external open-source renderer, driven headless and never
linked. P4-D4 settles it: **Blender**, as an optional program the user installs, with nothing bundled.

The bridge:
- writes the scene as glTF (ADR 0028 §6) and a job file;
- starts `blender --background --factory-startup --python-exit-code 2 --python <bridge script> -- <job file>` as
  a child process;
- reads `COYPU_PROGRESS {json}` lines as job progress;
- checks the outputs afterwards.

The same bridge encodes a PNG sequence to MP4. The tests use a fake Blender, and a real-Blender test runs only
when `COYPU_BLENDER` names one. P4.M4's exit includes "a still renders through the bridge".

## Deliverables

**Part A: `io-render` and the methods.**
- `backend/packages/io-render/`, new I/O package (`coypu_io_render`, tier 5, above io-mesh), depending on
  `coypu-kernel`, `coypu-io-mesh` and `msgspec`, with no new third-party dependency. This task adds its `PINNED` line in
  `tools/check_deps.py`. Modules:
  - `discovery.py`: `find_blender`, `find_ffmpeg`, `BlenderInfo`, `version_of`;
  - `job.py`: `RenderJob`, the `coypu/render_job/1` file (contract 2), `write_job(folder, job)`;
  - `process.py`: `run_bridge(argv, job_path, on_progress, token, silence_timeout_s)`, which kills the process
    tree on cancel;
  - `outputs.py`: PNG size from the IHDR chunk, and the MP4 check (an `ftyp` box plus Blender's report);
  - `encode.py`: an encode through Blender or through a configured FFmpeg;
  - `materials.json`: material family → render parameters (noise scale and strength). The base colour, roughness and
    metallic come from `shared/materials.json` (T-228);
  - `bridge/coypu_blender_bridge.py`, package data with an MIT header: the only code Blender runs for us.
- `backend/packages/protocol/src/coypu_protocol/messages_render.py` and
  `backend/packages/server/src/coypu_server/render_commands.py`, new (the server's naming; T-208 D for the protocol
  module): `render.status`, `render.offline` and `render.encode`, registered in T-208 C's method map.
- Tests:
  - `backend/tests/fakes/fake_blender.py`;
  - `backend/tests/test_render_discovery.py`, `test_render_job.py`, `test_render_process.py`,
    `test_render_methods.py`;
  - `backend/tests/test_render_real_blender.py`, skipped unless `COYPU_BLENDER` is set;
  - `backend/tests/test_material_families.py`: the backend's family table and the client's
    `presentation_materials.json` name the same families.
- `docs/data-contracts/render.md`, new; the manual chapter `29-offline-rendering.md` in
  `docs/manual/en/` and `docs/manual/cs/`: installing Blender, the supported versions, privacy (the scene goes
  to a local process only).

**Part B: the client.**
- `client/addons/coypu_output/offline_section.gd`: the Offline section of the Output mode.
  - Blender's status (found, version, path picker) and the quality presets: draft (64 samples) and final (512
    samples, denoised).
  - The device: automatic, GPU or CPU.
  - Render a still from the current view, a panorama from the current position, or a camera path, as a
    `render.offline` job with progress and Cancel.
  - "Encode to MP4" on a finished PNG sequence from T-235 B, through `render.encode`.
- Settings: the Blender path and the FFmpeg path, in `UserSettings`.
- `client/tests/unit/test_offline_section.gd`, with a stub backend.
- **Methods.** Add the feature's tuple to `FEATURE_METHODS` (T-208 D), its server modules (`render_commands.py`) to T-208 C's map, and every new error sentence to its package's `message_keys` table (ADR 0019; T-184 C's walk checks every module).

## Contract

1. **Discovery.** `find_blender(explicit: str | None) -> BlenderInfo` looks in this order:
   1. the explicit path the client sends from the user's settings;
   2. `COYPU_BLENDER`;
   3. `PATH`;
   4. the platform's usual install folders.

   - `BlenderInfo` is `(found, path, version, supported, reason_key)`. The version comes from `--version`,
     with a 20 s timeout, cached by path and modification time.
   - `supported` means the version is 4.2 or newer. An older one is reported with
     `render.blender_too_old {version}`. A newer one is accepted, and its version recorded.
   - The runner takes an argv prefix (`[path]`, or `[python, fake_blender.py]` in the tests), so the fake needs
     no executable wrapper.
2. **The job file `coypu/render_job/1`** (JSON), written into a job folder under the project's cache. It holds:
   - `scene`: the GLB file name;
   - `origin`: float64 `[x, y, z]` in Godot axes relative to the base point. The bridge subtracts it from every
     root node's translation and every camera, in Python's float64, before Blender stores them in float32. The
     server sets it to the centre of the outputs' cameras, rounded to whole metres.
   - `outputs`, each one of:
     - `still {camera: {position, rotation, fov_deg}, width, height, path}`;
     - `frames {poses: "<file>", first, last, fps, width, height, folder}`, where the poses file holds
       `camera_path.bake`'s blobs as raw little-endian arrays plus a JSON header;
     - `panorama {position, heading_deg, width, path}`, rendered with the path tracer's equirectangular camera;
     - `encode {frames_folder, pattern, fps, path}`;
   - `sun {direction, azimuth_deg, elevation_deg, strength}` from `scene.sun`, and `sky {kind: "physical"}`;
   - `materials`: by material name, the family parameters;
   - `render {engine: "CYCLES", samples, denoise, device: "AUTO" | "GPU" | "CPU", seed: 0}`;
   - `silence_timeout_s` (default 120).

   Positions and rotations are in Godot axes (= glTF axes). The bridge converts to Blender's axes with the
   rule its glTF importer uses. The conversion lives in the script, once, and is tested by the real-Blender test.
3. **The progress protocol.** The script prints lines to stdout:
   - `COYPU_PROGRESS {"phase": "loading" | "rendering" | "writing" | "encoding", "done": int, "total": int | null}`,
     at least once per output and once per frame;
   - a last line `COYPU_RESULT {"outputs": [{"path", "kind", "width", "height", "frames"?}], "blender": "<version>"}`.

   Other lines go to the job log. Progress becomes `job.progress` events with the same phase words.
4. **The process.**
   - `job.cancel` kills the process tree within 2 s: a new process group on POSIX, `taskkill /T /F` on Windows.
   - A run that prints nothing for `silence_timeout_s` is stopped and reported as `render.silent {seconds}`.
   - Exit code 2 is `render.script_failed`, with the last 40 lines of stderr in the job log. Any other non-zero
     code is `render.blender_failed {code}`.
   - The job folder is deleted after a success unless `keep_job_folder` is set.
5. **Output checks.** Every output in `COYPU_RESULT` exists.
   - A PNG must have the requested size, read from its IHDR.
   - An MP4 must start with an `ftyp` box and match the frame count the script reported.
   - A missing or wrong output fails the job with `render.output_invalid {path, why}`.
6. **Methods.**
   - `render.status {blender_path?, ffmpeg_path?}` (read) returns `{blender: BlenderInfo, ffmpeg: {found, path,
     version, reason_key}}`.
   - `render.offline {job_id?, spec}` is a job. The spec is `{variant_id?, extent?, outputs, quality: {samples,
     denoise, device}}`, where outputs name stills by camera, panoramas by point, and paths by `camera_path` id
     and fps. The server:
     - exports the scene with T-228's writer;
     - takes the sun from `scene.sun` and the poses from `camera_path.bake`;
     - writes the job and runs the bridge.

     It returns `{outputs, blender_version, elapsed_s}`.
   - `render.encode {job_id?, frames_dir, fps, path, overwrite: false, encoder?: "blender" | "ffmpeg"}` is a job.
     - Without `encoder`, it uses Blender when found, else FFmpeg when configured. With neither, it is refused
       with `render.no_encoder`.
     - FFmpeg runs as `-framerate <fps> -i frame_%06d.png -c:v libx264 -pix_fmt yuv420p -crf 18`.
     - An existing `path` without `overwrite` is refused with `render.output_exists`.
7. **Privacy.** The scene and the job stay on the user's machine. Nothing is uploaded, and the job log holds no
   user name.

## Acceptance criteria

**Part A**
1. **Discovery.**
   - The order of contract 1 is honoured, each source tested with fakes on `PATH` and in temporary folders.
   - A 4.1 version is `unsupported` with its key, 4.2 and 5.0 are supported, and a missing Blender names the
     places looked in.
2. **The job file** round-trips through msgspec. The poses file holds the bake's arrays bit for bit. `origin`
   is the rounded centre of the cameras.
3. **The fake Blender**, driven by `FAKE_BLENDER_MODE`, covers:
   - `ok`: outputs of the right size;
   - `crash`: exit 2;
   - `silent`: no output for longer than a 1 s test timeout;
   - `bad_size`;
   - `spawn_child`: a child that ignores termination;
   - `slow`: 100 frames, 50 ms each.

   For each mode, the expected result or key, and `job.progress` events that rise monotonically.
4. **Cancel.** In `spawn_child` and `slow` modes, `job.cancel` ends both the fake and its child within 2 s, checked
   by their process ids, on Windows and on Linux CI.
5. **Methods.** With the fake:
   - `render.offline` on the Kralupy fixture with one still, one panorama and a 30-frame path writes all outputs
     and returns them;
   - the job file holds the scene from T-228's writer, the sun from `scene.sun` and the poses from the bake;
   - `render.encode` refuses an existing path without `overwrite`, and refuses without any encoder.
6. **Families.** `test_material_families.py` passes: the two tables name the same families.
7. **Real Blender** (skipped without `COYPU_BLENDER`).
   - A 320 × 180 still of a synthetic scene: a red cube 10 m in front of a camera at about 15 km from the base point,
     the path tracer with 16 samples on the CPU. The image has the right size, and its centre pixel is red (R > 0.6, G and
     B < 0.3). That shows the axes, the `origin` and the camera are right.
   - 30 frames encoded to an MP4 that passes contract 5.
8. **Budget.** With the fake, the bridge's own overhead (the job file, the poses file, starting, parsing
   progress, checking outputs) is at most 300 ms beyond the scene export, for a 300-frame path.
9. **Mutants**, each killed by a named test:
   - the job `origin` not subtracted;
   - Godot-to-Blender axes swapped (y and z);
   - the silence timer reset by stderr only;
   - cancel killing only the parent;
   - an output whose size is not checked.

**Part B**
10. With a stub backend:
    - the Offline section shows each `render.status` state (found, too old, missing) with its text;
    - it starts each kind of output with the spec of contract 6, shows progress, and cancels.
11. "Encode to MP4" is offered on a finished T-235 B sequence and disabled without an encoder, with the reason
    in its tooltip.
12. **A still through a real Blender**, on the target PC: the Kralupy scene in the final preset at 1 920 × 1 080,
    with the result opened and looked at, and its time recorded. If no Blender is installed yet, the report says
    so, and the run moves to T-243's gate after the user installs one.

## Out of scope

- Bundling Blender or FFmpeg (P4-D4).
- Render farms, other renderers, stereo panoramas, USD.
- Blender materials beyond the family table (no textures, no displacement).
- Editing the scene in Blender and reading it back.

## Verification

The Phase 4 conventions in `docs/tasks/README.md` apply to every check below.

- The backend and client suites on Windows and Linux CI, ruff, `check_deps` (after the architect's table line),
  `gen_protocol_docs --check`, `check_strings.py`, `uv lock --check` (no lock change expected).
- The real-Blender test locally when a Blender is installed.

## Report back

- Deviations first; the `check_deps` table line needed; the Blender version tested; the timings of criteria 8
  and 12; the mutant table.
- **Verify first:** Blender's glTF importer axis rule and its equirectangular camera settings in the oldest
  supported release (4.2 LTS). Name the API calls used in the bridge script.

## As built, Part A (2026-12-19)

The review accepted these readings of the contract, and these decisions:

- **A read-scope connection is refused `render.status`, `render.offline` and `render.encode`.** They declare the
  new effect `process_run`, because they run a program, at a path the client may give (ADR 0010, decision 3).
- The bridge imports `bpy` and `mathutils` plainly. `tools/check_deps.py` allows them under
  `coypu_io_render/bridge/` only, and a test refuses them anywhere else.
- `materials.json` copies the presentation look's families and their name patterns; `test_material_families.py`
  fails when the two drift apart.
- A bridge run has no wall-clock limit; a cancel kills its process tree.
- The real-Blender test passed on Blender 5.0. The Blender 4.2 paths and FFmpeg ran against fakes only (F230).

## As built, Part B (2026-12-21)

- **The Offline tab** is the Output mode's third tab. Its render job's progress row sits under the real-time
  queue's.
- **The program paths** are user settings, absolute or empty. `SettingsDialog.bind_programs` is wired from
  `OutputMode.setup`.
- **Output names** are `<project>_<variant>_offline-still_<time>.png` and `…offline-panorama…`, and a camera
  path's frames go to `<project>_<variant>_offline-video_<path>`, which a later range joins. Encode writes
  `<folder>.mp4` beside the frames.
- **Criterion 12.** A final still of `kralupy_smoke`, 1920 × 1080 at 512 samples on CPU, took 34 s through
  Blender 5.0. An earlier camera sat inside a mast (F269), and a frame over 120 s was stopped as silent (F268).
  T-254 fixes both.
