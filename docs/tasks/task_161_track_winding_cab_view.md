# T-161 — Track winding and the cab view

## Context

Phase 2 builds a parametric track bed on top of today's track mesh, so the mesh's conventions must be right
before authoring builds on them. Two findings are open:

- **F76 (medium, verify first).** `io/mesh/track.py` documents its triangles as *counter-clockwise seen from
  outside* (`TrackMesh.indices`).
  - Godot's front face is clockwise. Buildings, context meshes and terrain use that convention, verified by
    tests (F44, `test_buildings_mesh.py`).
  - A numeric probe found 2 880 of 2 880 track triangles counter-clockwise.
  - The client passes the indices unchanged and sets no cull mode. Either the rails and ballast are drawn
    from their back faces (and then lit and shadowed wrongly), or something else hides the error.
- **F66 (low).** The cab camera sits inside the lead car's placeholder body
  (`client/scene/vehicles/car_mesh_builder.gd`). The cab view's upper half is therefore a red wedge: the
  inside of the box.

## Preconditions

- HEAD as of T-156 B1 (`2ad1069`). T-156 B2, in another worktree, edits `client/cameras/camera_manager.gd`
  and `orbit_camera.gd` (fly-to framing). Do not edit those two files; the architect merges.
- Captures: `tools/capture.ps1` with the built-in scenarios (read `client/tools/capture/scenarios/`), using
  the main checkout's `tools/godot` binary.

## Deliverables

- `backend/src/coypu_builder/io/mesh/track.py` (and `sweep.py` or `profiles.py` only if the winding is
  decided there).
- `backend/tests/test_track_mesh.py`.
- `shared/golden/*` only through `tools/make_golden.py`, and only if a golden holds track indices. Report any
  change.
- `client/scene/track/*.gd`, only if the client needs to change.
- `client/scene/vehicles/car_mesh_builder.gd` and/or `car.gd`, and `client/cameras/cab_camera.gd`.
- `client/tests/unit/` tests for the cab-view change.
- `docs/protocol/` or `docs/data-contracts/`, wherever `alignment.track_mesh`'s winding is documented.

## Contract

- **Winding.** Every mesh the backend sends is clockwise seen from outside: Godot's front face. That covers
  the track's rails, sleepers if baked, and the ballast prism's top, flanks and any end caps.
  - "Outside" is the side a viewer looks from: above for the top surfaces, from the side for the rail flanks
    and the ballast flanks.
  - The mesh stays in Godot axes, tile- or chunk-local as today.
  - Normals stay consistent with the faces: they point outward.
- **Cab view.** The cab camera never draws the lead car's own body.
  - Use a visual layer that the cab camera's `cull_mask` leaves out, assigned to every mesh of every car's
    body (so whichever car is the lead works, and a reversed consist works too).
  - The orbit and wayside cameras still draw every car.
  - Name the layer in one constant that both sides read.

## Invariants

- The client computes no geometry the backend owns (CLAUDE.md). If the winding is wrong, the backend fixes
  it; the client does not flip indices.
- Golden tests prove geometry changes: stations bit-identical, key points to 1e-9. Reordering the indices
  must not move any vertex.
- Cant and frames stay in `lrs.frames`; this task touches no frame maths.

## Acceptance criteria

1. **Verify first.**
   - Take captures of the track from above, from the side and from below, the same views with and without
     `cull_disabled` forced on the track's material.
   - State what the current build draws and why.
   - If F76 is not real, say so with the evidence, and change only the docstring and the test that pins the
     true convention.
2. **If F76 is real:**
   - `track.py` emits clockwise triangles.
   - A test asserts that every triangle's normal from the winding agrees with the outward vertex normal and
     with "clockwise seen from outside". Model it on `test_buildings_mesh.py`'s winding test.
   - The default cull mode then draws the rails and ballast from outside. Show this with before and after
     captures from above, from the side and from the cab.
3. **No vertex moves.** Vertex positions, normals and UVs are bit-identical before and after; only the index
   order changes. Test it on the Kralupy fixture.
4. **Cab view.**
   - A cab capture on the Kralupy run shows the line ahead with no wedge.
   - Orbit and wayside captures still show every car.
   - A unit test asserts that the cab camera's cull mask leaves out the body layer, that the other cameras
     keep it, and that every body mesh of every car carries the layer.
5. **Mutants** on scratch copies, each failing a test:
   - the index order reversed again;
   - one ballast face family left counter-clockwise;
   - the body layer not set on one car;
   - the cab mask including the body layer.

## Out of scope

- A cab cut-out model, a real vehicle body, sleeper detail or any parametric cross-section (Phase 2).
- The orbit camera and the fly-to framing (T-156 B2).

## Verification

- `uv run --no-sync pytest -q tests/test_track_mesh.py tests/test_lrs_golden.py` and the touched modules.
- `uv run --no-sync ruff check . ../tools` and `ruff format --check`.
- The touched client suites in isolation, with fresh short app-data roots (`APPDATA` and `LOCALAPPDATA` set
  to a short scratch folder on D:).
- Captures under the shared suite lock (the folder the architect names; create it with `mkdir`, an `owner.txt`,
  remove it afterwards). Never run a capture beside a suite without the lock.
- No full suites: the architect runs them.
- LF byte checks.

## Report back

- Whether F76 is real, with the capture evidence.
- What changed, the tests, the mutant table, and the captures (one sentence each, with paths).
- Whether F76 and F66 can close.
- `git status --short` and the diff stat.
