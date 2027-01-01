# ADR 0025 — Rendering and output: the presentation look, stills, video, 360° panoramas and the Blender bridge

Status: accepted (2026-12-15). It follows the Phase 2 definition's D20,
D48 and D50, and the user's Phase 4 decision that the render bridge is Blender, as an optional program the user
installs: Builder hands it the scene and a script, and nothing is bundled. It builds on ADRs 0001, 0004, 0007
(baked tables), 0011 (stereo-safe looks), 0013 (jobs), 0014 (entities) and 0028 (the glTF scene export).

## Context

D20 asks for images and video: stills, camera-path videos and 360° panoramas. D48 asks for a real-time
presentation preset and an offline photoreal render for stills and video. D50 places the offline render in an
external open-source renderer, driven headless, installed beside Builder and never linked. P4.M4's exit
includes "a still renders through the bridge".

What exists:
- one 3D view in a `SubViewport`, with a `WorldEnvironment` and one directional light in the main scene;
- two UI presets, Engineering and Sandbox (D14), which are layouts and skins, not render qualities;
- `view.capture` (T-146 B), which captures the 3D view to a PNG for MCP;
- the capture harness for tests (T-125);
- terrain, context and track streaming, which fills the view over several frames after a jump.

## Options compared

**The offline renderer.** P4-D4 settles it: Blender. Recorded for the record:

| Criterion | Blender, external | A renderer bundled with Builder | Godot itself, offline settings |
|---|---|---|---|
| Photoreal quality (D48) | yes: path tracing, physical sky, denoising | depends on the renderer | no: real-time global illumination is approximate |
| Licence and size for us | none: a separate program the user installs | its licence and hundreds of MB in our package | none |
| Reads our scene | glTF 2.0, natively | depends | already |
| Headless and scriptable | yes | depends | yes |
| Verdict | **chosen (P4-D4)** | rejected | real-time path only |

**How video frames are made in real time.**

| Criterion | Real-time capture while playing | Fixed-step capture, waiting for streaming | Godot's movie mode in a second process |
|---|---|---|---|
| Every frame complete (tiles loaded) | no: frames drop and tiles pop in | yes | no: it cannot wait for streaming |
| Exact frame timing | no | yes | yes |
| Runs inside the app | yes | yes | needs a second client process |
| Verdict | rejected | **chosen** | rejected |

## Decision

### 1. Two paths, one scene

- **Real time**: the app's own 3D view, in the presentation look (§3). It makes stills, videos and 360°
  panoramas in the client, from the live scene.
- **Offline**: Blender, through the bridge (§7). It reads the scene export (glTF, ADR 0028) plus a job file with
  cameras, the sun and sky, and render settings.
- Both get the sun from the same backend function, and the camera paths from the same baked table, so a frame
  of a real-time video and the same frame rendered offline show the same view.

### 2. The sun

- `kernel.sun` (pure) computes the sun's azimuth and elevation from a position and a UTC time, accurate to
  0.01° between 1950 and 2100. The project's location comes from the base point through the project CRS.
- `scene.sun {utc}` returns the direction in Godot axes and the angles. The presentation look and the Blender
  job both use it. The time is a project setting with a fixed default (21 June 2026, 14:00 local time), so a
  still looks the same on every machine. Directions are turned from true north to the grid by the CRS's
  meridian convergence at the base point, which is several degrees in the Czech national grid.

### 3. The presentation look

- A **look** is the 3D view's render quality, separate from the UI preset (D14): `engineering` (today's view),
  `presentation`, and `vr` (ADR 0026). The Output mode switches to `presentation`; a user can also pick it for
  the normal view.
- The presentation look sets:
  - a physical sky with the sun from §2, and the sun light's direction and intensity from it. The sky's ground
    colour is a muted green, so the band past the loaded terrain reads as distant ground;
  - filmic tone mapping (AgX), with the exposure a fixed step table by sun elevation (3.8, 3.2, 2.6 and 2.1
    below 0°, 10°, 30° and 90°), applied again each time the sun is posed;
  - an ambient light of a fixed sky-tinted colour: the sky as the ambient source lit no shaded face in the
    Kralupy captures (T-234);
  - screen-space ambient occlusion and indirect light, screen-space reflections for water;
  - soft directional shadows with four cascades, reaching 600 m (engineering keeps Godot's 100 m);
  - procedural materials for ballast, concrete, steel, asphalt, grass and gravel (noise in the shader, no
    texture files), on the material names the backend sends. The terrain takes the grass family where its
    tiles carry no photo (undraped, or draped with the shaded relief only). Since T-277 the design's own
    surfaces (track, roads, corridor, junctions, structures, items) take their families too: the look swaps
    a mesh's materials for patterned ones and gives them back when it changes;
  - finished ground on (I6), editing overlays (handles, ghosts, issue markers, labels) off unless chosen. An
    overlay's own `visible` is never written: the 3D overlays draw on a render layer of their own, which a
    camera leaves out of its cull mask whenever it becomes current, and the issue markers gate their own
    drawing;
  - denser vegetation, and the far LOD distances and the context range doubled. The denser vegetation is a
    second, interleaved set of woodland trees that the engineering look does not draw (T-245);
  - the surroundings as they look (T-318), shared with the VR look: grassland from one image made in code, leafy
    trees that turn into pictures of themselves with the distance, water that mirrors the sky, a light haze, and
    each building drawn from the `shell` surface of `context.mesh`, whose roof the backend chooses by the plan.
    Picks, measures and exports keep the LOD1 blocks. A pattern takes its place from the drawn position plus the
    render origin (the global `coypu_world_shift`), so none moves when the origin does.
- The look is chosen in the view-mode menu of the Home tab's View group, with "Show editing overlays".
  A button of its own did not fit the ribbon at 1280 px (T-234).
- **The drawing distance** (T-340) is one setting in metres for each mode of looking, from 500 to 20 000, and 20 000 until
  the user chooses, which shows what was shown before there was a choice. `DrawDistance`
  in `coypu_viewport` holds it, and everything with a limit of its own reads it there: the camera's far plane, the choice
  and the freeing of terrain and context tiles, and, by the cube root of its ratio to the default, the limits of the
  cables, the names, the trees and the buildings. A view that looks at a place counts all of them from that place: its way
  there is added to the reach and to every shortened limit, up to the thing's own. In every look the land ends in a depth haze of the horizon's colour, a
  term of each surface's shader. A captured picture on the plain background keeps no haze. Seen from high above, the
  horizon's colour of the background reaches down to where the land ends, in steps of 0.02 of the sine; from less than
  0.01 of the reach above the land the background is as it was.
- It never changes the scene's content, only how it is drawn. It stays stereo-safe where ADR 0011 asks, but
  the VR look (ADR 0026) is a different, cheaper look.

### 4. Camera paths

- A **`camera_path`** is an entity of a variant (ADR 0014), edited by commands. Kinds:
  - `keyframes`: keyframes of time, position (E, N, H in float64), orientation (a quaternion, or a look-at
    point) and field of view; positions are interpolated by centripetal Catmull-Rom and orientations by
    spherical interpolation;
  - `along_track`: an alignment, a station range, an offset `(y, z)`, a speed and a look-ahead distance;
  - `follow_run`: a run and a trainset, with a chase offset or the cab eye.
- **The backend bakes a path** into a pose table at a frame rate: `camera_path.bake {id, fps}` returns float64
  positions relative to the base point and orientations per frame, as frame tables are baked (ADR 0007). The
  client and the Blender job read the same table. The client never evaluates a spline of its own.
- A path's keyframes are recorded in the client from the current view ("add keyframe"), and edited in a small
  path editor with a timeline.

### 5. Stills, video and 360° panoramas in real time

- **Settling.** Before a frame is captured, the view waits until it is complete: no terrain, context, track or
  object request is in flight, and no tile is waiting to be built. A view that does not settle within a timeout
  (10 s by default) fails the capture with a message naming what was still loading.
- **Stills**: a `SubViewport` at the requested size, up to 7 680 × 4 320, with an optional supersampling factor
  of 2 (rendered larger, then reduced), within Godot's 16 384-pixel texture limit. Saved as PNG. A size that
  does not fit the GPU's video memory is refused with a keyed message before rendering, never a crash.
- **Video**: the client plays the baked path at a fixed time step, settling before each frame, and writes a PNG
  per frame into a folder. Playback of a run, if any, follows the same clock. The PNG sequence is then encoded
  to MP4 (H.264) by an encoder on the user's machine: Blender's built-in encoder through the bridge, or an FFmpeg
  the user has configured. Without an encoder the PNG sequence is the result. No encoder is bundled.
- **360° panoramas**: six square renders of 90° from one point (a cube), converted to a 2:1 equirectangular
  image by a shader in the client. That is resampling an image, not computing geometry. Monoscopic only.
- **Files** are written by the client, to a folder the user picks. A video can be resumed: frames already
  written are skipped.
- **Budgets**: a 3 840 × 2 160 still in at most 5 s after settling; video at least 2 frames per second at
  1 920 × 1 080 on the target PC with the view settled.

### 6. What goes into the offline scene

- The scene export (ADR 0028 §6) of the variant: terrain inside an extent, context, tracks, corridor, junctions,
  objects, structures, with their materials by name.
- Materials map by name to a material table in the job file (base colour, roughness, metallic, and the
  parameters of a procedural noise), the same names the presentation look uses, so the two looks match in
  colour if not in light.

### 7. The Blender bridge

- **Discovery.** The path to Blender comes from the user's settings, then from `PATH`, then from the usual
  install folders. `render.status` reports whether it was found, its version, and why not. The floor is the
  oldest Blender release the bridge is tested on (4.2 LTS); a newer release is accepted and recorded.
- **Invocation.** `blender --background --factory-startup --python-exit-code 2 --python <bridge script> --
  <job file>`, as a child process of the backend.
  - `--factory-startup` keeps the user's own add-ons and preferences out of the run.
  - The bridge script is ours, MIT-licensed, shipped as package data of `io-render`. It is the only code Blender
    runs for us.
- **The job file** (JSON, written to a job folder): the scene GLB, its float64 `origin` (Blender keeps positions
  in float32, so the scene stays near its origin), the outputs (stills, a path table and its frame range, a
  panorama point), the camera settings, the sun angles and the sky, the material table, and the render settings: the engine (the path tracer by default), samples, denoising, resolution, and the device (GPU when one
  is usable, else CPU).
- **Progress.** The script prints one line per step, `COYPU_PROGRESS {json}`, which the job parses into
  `job.progress` events, and one `COYPU_RESULT {json}` line at the end listing what it wrote. A cancel kills the process tree within 2 s. A run that prints nothing for a timeout
  (120 s by default) is stopped and reported.
- **Outputs** are checked after the run: every expected file exists, is a PNG of the requested size, or an MP4
  that Blender reported as written.
- **Encoding only.** The same bridge encodes a PNG sequence to MP4, so a user with Blender needs nothing else.
- **Panoramas** use the path tracer's equirectangular camera. Camera paths become keyframed cameras from the baked table.
- **Tests** use a fake Blender: a small program that reads the job file, follows the progress protocol and
  writes outputs of the right size. A real-Blender test runs only when an environment variable names a Blender
  executable, and is skipped otherwise.

### 8. Packages and addons

- `kernel.sun` (pure).
- `io-render` (new, I/O, tier 5, above io-mesh): discovery, job files, the process, progress, output checks, the
  bridge script. It depends on `io-mesh` for the scene export. Same-tier imports are refused, so it sits above
  io-mesh.
- The client's `coypu_output` addon: the Output mode: stills, video and panoramas, each
  real-time or offline, a queue, progress and the results folder; the camera path editor.

## Alternatives rejected

- **A renderer bundled with Builder.** Its size and licence would ship with every install, for a feature only
  some users need (P4-D4).
- **An in-house path tracer.** Out of the MVP (N11).
- **Real-time video captured while playing.** Frames drop and streaming tiles appear mid-video.
- **USD as the scene format for the bridge.** Blender reads it, but glTF is already our internal and export
  format, so one writer serves both.
- **Client-side camera splines.** The client and Blender would interpolate differently, and ADR 0007 keeps
  evaluation in baked tables.
- **Bundling FFmpeg.** Its size and licence for a step Blender already does.

## Consequences

- The capture harness gains a "settled" wait that real-time output shares.
- Materials need stable names end to end: the backend's material ids, the presentation look's shader table, the
  glTF material names, and the Blender material table.
- A later task can add stereo 360°, render farms, or other offline renderers behind the same job file.
