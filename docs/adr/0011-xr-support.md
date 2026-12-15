# ADR 0011 — XR (VR) support

Status: decisions 1–5 accepted for Phase 4 by the user (2026-11-27). The target headset is a **Meta Quest 3**
as PC VR (Quest Link, Air Link, or Virtual Desktop), and XR stays in Phase 4. The seams under "Now" are
adopted for M4.

**Clarified 2026-12-15 (the user).** The Quest 3 is the reference headset: acceptance is measured on it. Builder
renders through OpenXR alone, so any PC VR headset with an OpenXR runtime is expected to work, but only the
reference headset is tested.

**Amended 2026-12-10 (the Phase 2 definition, D16 and D49):**
- VR is review-only in the advanced MVP: cab ride, walkthrough with teleport, a table-top model, measuring,
  and markups that become BCF issues.
- It lands in P4.M4, together with the floating origin and ADR 0004's base-point rebasing.
- Decisions 1–5 stand. Editing in VR and a standalone headset are Phase 5 backlog.

**Amended 2026-12-15 by ADR 0026:** its placement (ADR 0026 §1) is amended, its launch is as ADR 0026 §7 sets it,
and its decision 4 is replaced by the floating origin (ADR 0026 §3).

## Context

The user asked for VR support to be considered. The roadmap already names it as Phase 4, "Immersion":
OpenXR cab inspection and walkthrough. A railway corridor is a strong case for VR:
- riding in the cab at track speed, to judge sighting distances and how the line reads;
- standing on a platform or at the lineside;
- walking a cutting or a bridge at 1:1;
- a table-top model of the whole corridor for a design review.

Godot 4 ships OpenXR in the engine, so the cost lies in the design constraints, not the API. Those
constraints are cheap to respect now and expensive to retrofit.

## Decision

1. **PC VR first, through OpenXR.**
   - The Windows client renders for a tethered or streamed headset: SteamVR, Meta Quest Link or Air Link,
     Virtual Desktop.
   - It uses the Forward+ renderer and the same Python backend on the same machine.
   - A standalone headset build (Android, the Mobile renderer, the backend reached over the network) is
     out of scope. The backend cannot run on the headset, and that would make the IPC protocol a network
     API with its own security model (ADR 0010).
2. **XR is one more camera rig.** `CameraRig` (T-124) already separates the orbit, wayside and cab
   viewpoints. An XR rig places an `XROrigin3D` at a rig's viewpoint, for example the cab's eye point,
   and the head moves freely from there. Playback, the corridor and terrain streaming do not know which
   rig is active, except that terrain LOD and culling follow the active camera.
3. **The VR UI is small and in the world.**
   - The desktop shell stays desktop.
   - In VR, a wrist or floating panel (a `SubViewport` on a quad) offers play and pause, speed, a
     station jump and the choice of viewpoint.
   - It drives the same `PlaybackController` API as the timeline bar.
4. **Precision before VR ships.**
   - In float32, positions 18 km from the base point step by about 2 mm. At the cab's 0.5 m viewing
     distance in a headset, that can show as jitter.
   - Before an XR task ships, the client rebases its origin near the viewer: a floating origin over
     `Origin` (ADR 0004).
   - Phase 3's "base-point rebasing for very long corridors" therefore moves ahead of XR, or is built with
     it.
5. **Comfort rules.**
   - The view never rotates without the user's input.
   - In the cab, the train's own acceleration (about 1 m/s²) is accepted, with an optional comfort
     vignette.
   - Walking uses teleport, and turning uses snap turns by default.

## Now (M4 seams, at no extra cost)

- **T-141:** the transport (play, pause, speed, seek) stays an API on `PlaybackController`. The timeline
  bar is one client of it.
  - **The surface,** as built (2026-12-03): `play`, `pause`, `toggle`, `seek`, `seek_station`, `step`,
    `set_rate` (snapped to `RATES`, 0.25× to 16×), `faster`, `slower`, `set_loop`, `next_stop`,
    `previous_stop`; and the reads `is_bound`, `time`, `duration`, `rate`, `is_playing`, `loops`,
    `stop_times`, `lead_station`, `current_speed`. T-146's MCP tools and a later XR panel call these and
    nothing below them.
  - **The end of a run.** Without loop, the clock pauses when it reaches the end. `play` or `toggle` from the
    end starts again from 0.
  - **Stop times** come from the backend (`run.get`, T-149). A client never derives an arrival from the
    station column.
- **T-144:**
  - **Anti-aliasing:** MSAA is the default. TAA is optional, because it smears in VR.
  - **View modes:** they are stereo-safe, and no mode depends on a screen-space effect that breaks with two
    views. See-through terrain (x-ray, terrain opacity) never blends, and its picture never depends on
    draw order: every see-through shader writes depth on the samples it covers (`depth_draw_always`).
    Amended 2026-12-09 by T-155 C (F87): under MSAA, opaque-only depth let water hide the sleepers.
    - **Under MSAA it uses alpha-to-coverage,** which is per-sample hardware coverage. Amended 2026-12-03 by
      the T-144 B review: alpha-hash alone read as coarse noise.
    - **With MSAA off it falls back to alpha-hash.**
    - **The diagnostics track (T-144 C) is an overlay:** depth test off, the alpha pass at alpha 1, and a
      high render priority. Its surfaces share one colour where they overlap, so the drawing order does
      not show. Its minimum on-screen width is applied per eye in the vertex stage, with no screen-space
      pass.
  - **Shadows:** they are stable. Directional-shadow jitter is worse in VR.
- **Camera rigs:** every viewpoint a rig offers can be read as a transform, for example the cab's eye
  point, which is what an XR rig would anchor to.
- **Capture:** the capture harness and the tests stay desktop. XR is tested with an XR simulator when its
  task comes.

## Consequences

- No XR code lands in M4. Phase 4 starts from a rig, a small panel and a floating origin, not from a
  redesign.
- The target is the user's Meta Quest 3 as PC VR, and the work stays in Phase 4 (the user, 2026-11-27).
- A standalone headset would need its own ADR: a network backend and its security model.
