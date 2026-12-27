# ADR 0026 — XR review and precision: the floating origin, the VR performance budget, and testing without a headset

Status: accepted (2026-12-15). It **amends ADR 0011** (its placement,
the launch, and its decision 4) and **ADR 0004** (rebasing). It follows the Phase 2 definition's D16, D33 and
D49, and the user's Phase 4 facts: the target is the user's laptop with a standalone-capable headset streamed
from it (by cable, or over Wi-Fi through the headset vendor's link or a PC VR platform's streaming), its active
OpenXR runtime is a PC VR platform's, a standalone headset build is Phase 5, the acceptance is native refresh
without reprojection measured over cable, and development runs without the headset, through a simulated XR
interface, until 2–3 short sessions with the user at the end of P4.M4.

## Context

D16 asks for review-only VR: a cab ride, a walkthrough with teleport, a table-top model, measuring, and markups
that become BCF issues. ADR 0011 set the approach: PC VR through OpenXR, one more camera rig, a small panel in
the world, a floating origin before VR ships, and comfort rules. P4.M4's exit: scenario 1 reviewed on the
target headset at its native rate, and a VR markup opening as a BCF issue on its object.

What the code does today, read on the Phase 3 integration branch:
- The backend sends positions in Godot axes relative to the project base point (ADR 0004). Meshes are
  tile-local with float64 tile origins in the JSON header: terrain tiles, track chunks, corridor chunks.
- **Object instances are not.** `object.instances` sends float32 `[R | t]` rows relative to the base point.
  Eighteen kilometres out, float32 steps by about 2 mm.
- Frame tables and run tables hold float32 positions relative to the base point. The client interpolates them
  into `Vector3`s, which are float32 in a standard Godot build.
- `Origin` (the client autoload) holds the base point. Changing it would make every node fetch its data again in
  the new frame; the base point does not move (T-166 B2).
- The camera rigs, picking and handles all work in base-point-relative Godot space.

In a headset, the viewer stands at 1:1 next to a rail. At 0.5 m, 1 mm is about 7 arc minutes, several of the
headset's pixels. A camera far from the origin also makes every vertex jitter frame to frame, because the view
transform is computed in float32. So the precision has to be fixed at the camera, not in the data.

## Options compared

**Precision near the viewer.**

| Criterion | Move the base point and re-bake everything (ADR 0004's rebasing) | A client-side floating origin, nodes re-placed from float64 anchors | A double-precision Godot build |
|---|---|---|---|
| Jitter near the viewer | gone after the re-bake | gone | gone |
| Cost of a shift | a full refetch of every tile, seconds | re-placing a few hundred nodes, under 1 ms | none |
| Usable while walking in VR | no: a stall of seconds | yes | yes |
| Build and tooling | none | none | custom export templates, larger binaries (rejected in ADR 0004) |
| What must change | nothing more | every world node must know its float64 anchor; per-frame evaluators work in float64 | the build |
| Verdict | kept as a user command, not automatic | **chosen** | rejected again |

**How the app enters VR.**

| Criterion | OpenXR always on at start | A second client process for VR | Start the app in VR mode, then switch the 3D view |
|---|---|---|---|
| Starting the app without a headset | the runtime may start, and errors show | fine | fine |
| The desktop shell during VR | stays | a second window | stays, with the mirror in the 3D view |
| One app connection per session (ADR 0010) | yes | needs a second app role | yes |
| Verdict | rejected | rejected | **chosen** |

## Decision

### 1. Placement (amends ADR 0011's status)

VR review lands in P4.M4, as review only (D16). Editing in VR and a standalone headset are Phase 5. ADR 0011's
decisions 1 (PC VR through OpenXR), 2 (one more rig), 3 (a small panel in the world) and 5 (comfort) stand.
Decision 4 is replaced by §3 here.

### 2. Entering VR

- **VR mode is a launch mode.** The app started with Godot's `--xr-mode on` initialises OpenXR at startup, with
  the startup alert off. A desktop shortcut "VR review" does that. Without it, the "Enter VR" command says that the
  app must restart for it, asks about unsaved changes, and starts the app again in VR mode with the same project
  and view; if no runtime or no headset is found, it says which of the two is missing and what to do (T-313). A
  normal start still initialises no OpenXR.
- **Enter VR** switches the 3D view's `SubViewport` to the headset (`use_xr`), puts the XR rig in place, and
  switches the view's look to `vr` (§5). The desktop shell keeps running; the 3D view shows the left eye as a
  mirror. **Leave VR** restores the previous rig and look.
- **The runtime ends for good** (T-326), as when the user closes the VR software. The runtime then ends every program that
  still holds it some seconds later, and the engine lets go of it only with the process. So Builder leaves VR, has the
  backend keep the unsaved work (ADR 0014 §6), starts itself again as a normal desktop app and ends. The new process
  opens the same work at the same view without a question. It waits at most 2 s for the backend; the next start
  makes the copy when it does not answer. A session that only stops, or is lost with the runtime still there, is
  waited for as before.
- **Where VR begins** (T-326): on the ground beside the track, a few metres ahead of the bound train and turned to it;
  without a train, beside the track nearest to what the desktop looked at. Every place is checked against the cars, the
  structures, the platforms, the objects and the buildings. A VR that the runtime interrupted goes on where it was.
- The client uses whichever OpenXR runtime is active. Supported paths: the headset vendor's runtime, by cable or
  over Wi-Fi, and a PC VR platform's runtime with its own streaming. The acceptance (§6) is measured over cable.
- The new addon is `coypu_xr`: the rig, the controllers and their action map, the wrist panel, the VR tools,
  the comfort rules, the frame-timing monitor and the simulated interface (§7).

### 3. The floating origin (replaces ADR 0011's decision 4; amends ADR 0004's rebasing)

- **The render origin.** `Origin` gains a float64 render origin `O`, in Godot axes relative to the base point.
  Every position the scene draws is `p − O`, computed in float64 and only then turned into a `Vector3`.
- **Placing nodes.** A node in the world is placed through `Origin` from a float64 anchor: a tile origin, a
  chunk origin, an object group origin, a structure origin. `Origin` keeps a registry of placed nodes. When `O`
  moves, it re-places every registered node from its anchor, in the same frame. The placed nodes sit under one
  world node, `main.world_node()`, a Node3D under the SubViewport. The parent chain up to the world node has an
  identity transform; only the world node may be transformed (T-238's table-top is the one such case). The layers the
  editors hang beside the world node (the objects, the structures, the junctions, the cables) take its transform with it
  while the table-top is on (T-325), and `Origin`'s check allows a layer there that transform and no other.
- **Per-frame evaluators** (the trainset, the cameras, handles and gizmos, overlays, the XR rig) read their
  tables as float64 and subtract `O` before they build a `Vector3`. Picking adds `O` back before
  `Origin.from_godot`.
- **When it shifts.** When the active viewpoint (the desktop camera, or the XR origin plus the head) is farther
  than 1 024 m from `O`, `O` moves to the viewpoint, rounded to whole metres. The shift happens between
  `_process` and drawing, and emits `origin_shifted(delta)`. Rigs and physics follow their nodes.
- **Tile-local wire data.** Every float32 position the client places in the world must be tile-local with a
  float64 origin in the header, or relative to a float64 origin given with it. `object.instances` is regrouped
  by 512 m tile, each group with its float64 origin. `generator.mesh` already sends a float64 origin per chunk.
  The other display payloads are audited against the rule by a test, and each one that breaks it is changed.
- **Frame and run tables** stay float32 relative to the base point. They are interpolated in float64 and their
  error is static, not jitter: at most 1 mm within 16 km of the base point and 2 mm within 32 km. Corridors
  longer than 32 km from their base point are outside the MVP (F16).
- **The base point** stays fixed for a project: the first import sets it, and only that import's undo clears it
  (T-166 B2). There is no command to move it, and nothing re-bakes automatically. This amends ADR 0004's "rebasing
  for very long corridors".
- **The precision budget.** Within 1 km of `O`, every drawn position is within 0.25 mm of its float64 value, and
  a vertex's position in view space moves by less than 0.1 mm from frame to frame when the camera moves
  smoothly. A test measures both at the far end of the stretch, about 15 km from the base point.
- **Desktop picking and the selection (amended 2026-12-22, T-260).** No earlier ADR defined the client's
  selection, so it is recorded here, beside the picking rule.
  - `Session.selection()` (`SelectionState`, T-142) holds one `{kind, id}`. Its kinds are `source`,
    `alignment`, `junction`, `object` and `markup`, and now also these two:
    - `corridor`, with a detail `{design_id, station, link_code, region_id, offset, side}`. Its id is
      derived from the detail, so a click at another station is a new selection.
    - `structure`, with the structure's id.
  - **Pick shapes.** The corridor's surface chunks and the structures' meshes get pick shapes on their own
    physics layer (bit 20; the XR ray uses bit 19). They are built from the mesh the client already holds,
    with no second backend call. A chunk's shape is made the first time a ray comes near it, and it follows
    an origin shift in the same frame.
  - **What a corridor pick reads.** It names its station and offset from the chunk's UVs (offset, station
    minus the chunk's start), so the client computes no geometry (ADR 0001). Where `top` and another code
    hold the same face, the other code wins.
  - **The click.** One ray serves every pick source. The context picker compares the nearest hit of each
    source with its own by distance along the ray, and the nearest one selects.
  - **The cross-section view** selects the same `corridor` place for a click on a link, at the view's
    station.

### 4. Review tools (D16)

- **The wrist panel** (left hand), a `SubViewport` on a quad, pointed at with the right hand's ray: play and
  pause, speed, a station jump, the viewpoint (cab, in front, walk, table), the tools (measure, markup), and leave VR. Since
  T-313 it has pages, a list of the line's places, and can stand in the room; its targets are at least 2.5° wide and
  its text 1.0° high. For a left-handed user the two hands swap. Since T-328 a page holds the map and the live figures, the
  same as the desktop's card (`coypu_navigation`): the map is drawn flat, 30 times a second and only while it is seen, and a
  point on it takes the user there. It
  calls the same APIs the desktop does: `PlaybackController`, the camera rigs, the review commands. Its texts go
  through `tr()` and its numbers through `Fmt` (ADR 0019).
- **Cab ride**: the XR origin rides the lead car at the cab's eye point. The head moves freely from there.
  Since T-327 the cab is drawn round the head: its fittings by at most 25 draw calls and 60 000 triangles, the car's inside by 2 and 90 000, for the
  car one is in and its neighbours alone. The pointing hand's trigger presses the keys of the desk.
- **In front**: the same ride from a point ahead of the lead car, with nothing of the train in view (T-327).
- **Walkthrough**: teleport with an arc to valid ground, and snap turns. Valid ground is found by ray casts
  against collision built from the displayed terrain tiles and the nearby track, corridor and structure meshes.
  That collision is built from data the backend sent, as the heightfield mesh is (ADR 0007), and is used for
  pointing only. In a project without terrain a level surface at the height of the line VR is on is the ground, for a
  ray that meets nothing else (T-326). It is not drawn. The tour draws a made-up ground there while it runs, which is
  the same surface with gentle waves; neither is ever part of the project.
- **Table-top**: the scene, scaled down (1:500 by default), on a virtual table at waist height, which the user
  turns, moves and scales with both hands. The floating origin applies to the table's own frame.
  - The closest scale is the user's, down to 1:10, and the model ends exactly at the table's edge unless the user
    switches that off (T-340). The cut is a test in each surface's shader against two global parameters, in the shadow
    pass too; what lies wholly outside is hidden, and the pointer's ray counts only over the table. A new spatial
    shader needs nothing for it: its variant is made from its code. A pattern that takes its size from the world
    includes `drawn_place.gdshaderinc`, so that it is scaled down with the model.
  - Opening the table takes the scene up for the cut over some frames, under the black of the walk's jump, and the model
    then shows whole. What the renderer must compile for it is prepared a little a frame while VR is in another mode, and
    never while VR is off.
  - The cut sides of the ground are read from the tiles and meshes that are drawn, on a worker thread. They are a
    display, as the pointing collision is: nothing of them goes back to the backend.
- **Measuring**: two points picked by the ray. The panel shows the distance and its horizontal and vertical
  parts, from float64 positions.
- **Markups**: a pin at the ray's hit, on the object hit. It records the object's id, a category (issue,
  comment or question), a short text chosen from a list or added later on the desktop, the left eye's image as
  a snapshot, and the head's pose as the viewpoint. It becomes a review topic through the same command the
  desktop uses (ADR 0028 §5), so it exports to BCF.

- **A label points at the button that is drawn** (T-326). With the runtime's own controller model its named parts say
  where the buttons are; a model that does not name them all gives way to Builder's own.
- **What the buttons do** is one table, `XrActions` (T-313): the labels beside the controllers, the panel's Help, the
  manual's table and the tests read it. A new action of a controller is a row there and a binding in the action map.

### 5. The VR look and the performance budget

- **The target PC** is the user's laptop: a mid-range mobile GPU with 8 GB of video memory, an 8-core CPU and
  32 GB of RAM. The target is a PC-streamed headset at about 2k × 2k per eye, 90 Hz or more.
- **The rate is 90 Hz.** The frame budget is 11.1 ms. The app's own budget leaves room for the runtime's
  compositor and the video encoding of the link:
  - GPU time per frame: 99th percentile at most 9.0 ms;
  - CPU time per frame, main thread and render thread each: 99th percentile at most 9.0 ms;
  - no frame over 22.2 ms (two refreshes) during the scripted route, streaming included.

  80 Hz is the fallback, only with the user's agreement after the performance pass.
- **The VR look** (`vr`):
  - Forward+ with multiview stereo in one pass;
  - the runtime's recommended render size at scale 1.0;
  - MSAA 2× (4× if the budget allows), no TAA (ADR 0011);
  - fixed foveated rendering through variable-rate shading where the GPU supports it, its rates taken anew every frame
    (T-325: a render target made after the first frame, as at a second entry, has none otherwise and is black);
  - one directional shadow, two cascades, 2 048 px, hard;
  - no screen-space ambient occlusion, indirect light, reflections, volumetric fog or glow;
  - terrain and context LOD distances from a VR table;
  - the surroundings of the presentation look in their cheap form (T-318, ADR 0025 §3): trees with leaves to
    60 m and as flat pictures of two triangles to 1 000 m (this replaces the thinning beyond 200 m), leaves cut by
    alpha to coverage, a gradient sky that lights nothing, and a haze that is a term of each surface's shader.
- **The drawing distance** (ADR 0025 §3) is the user's, one each for the cab, the walk and the table: 20 000 m by
  default. It is the first thing to shorten when a scene misses the budget.
- **Scene budgets**, measured on the scenario-1 route: at most 2 500 draw calls and 4 million triangles per
  frame, and at most 5 GB of video memory.
- **Streaming** keeps its work off the main thread. Building and attaching new tiles takes at most 2 ms of the
  main thread per frame.
- **The frame-timing monitor** in `coypu_xr` records per-frame GPU and CPU times (Godot's measured render times),
  draw calls and triangles, and writes percentiles to a log at the end of a route. It is shown on the panel.

### 6. Acceptance

- Over the cable link at 90 Hz, on the scripted scenario-1 route (a 120 s cab ride, 60 s of walkthrough with
  teleports, and 30 s of table-top):
  - the app's monitor meets every number in §5;
  - the runtime's performance overlay shows no reprojected or synthesized frames, with its reprojection set so
    that a missed frame would show, and fewer than 1 % dropped frames.
- A VR markup on a mast exports to BCF, and the BCF opens in a fresh project as a topic on that mast (ADR 0028).
- The user confirms comfort: no unwanted rotation, a level horizon in the table-top, a usable panel.

### 7. Development and tests without a headset

- **`MockXRInterface`**: an `XRInterfaceExtension` in GDScript, registered in tests. It reports two views with a
  configurable per-eye size and eye distance, gives the head's pose from a script, and drives scripted
  controller trackers (poses and inputs such as the trigger and the grip) through `XRServer`.
- **Logic tests** run headless with it: entering and leaving VR, the rig, teleport targets, snap turns, the
  panel's actions, measuring, markups through to the review command, origin shifts while walking.
- **A GPU stereo proxy** runs on the laptop (not in CI): the scenario-1 route rendered through the mock interface
  in the VR look at the headset's per-eye size, measuring GPU time. It estimates the headroom before the headset
  sessions.
- **The headset sessions**, two or three, each under an hour, with checklists:
  1. the runtime, tracking, the rig, comfort, and a first measurement;
  2. the full review of scenario 1, markups to BCF, and the acceptance measurement;
  3. if needed, a check of the fixes.

### 8. Comfort (ADR 0011 decision 5, made concrete)

- The view never rotates without the user's input. Snap turns of 30° by default; smooth turning is off by
  default.
- In the cab, the train's own acceleration is shown as it is, with a comfort vignette that narrows the view
  while the acceleration exceeds 0.5 m/s² (on by default, can be turned off).
- The table-top stays level; only yaw, position and scale follow the hands.

## Alternatives rejected

- **Automatic base-point rebasing.** A full refetch stalls for seconds, which in VR is not acceptable.
- **A double-precision Godot build.** Rejected by ADR 0004 for its tooling cost, and unnecessary with tile-local
  data and a floating origin.
- **OpenXR always on.** Starting the app would start the VR runtime, and show errors without a headset.
- **Editing in VR.** Out of the MVP (D16).
- **Accepting reprojection** at a lower native rate. The user's acceptance excludes it.

## Consequences

- Every client feature that puts a node into the world places it through `Origin`. A generic test shifts the
  origin and checks that every visible node kept its place relative to the camera within 1 mm, so a node that
  bypasses `Origin` fails at once.
- Display payloads follow the tile-local rule, checked by an audit test on the protocol's message types.
- `coypu_xr` joins the client addons. Desktop features stay as they are; VR uses their public APIs.
- F16's budget for frame and run tables is documented as the MVP's limit.
