# T-245 — Presentation follow-ups: context shadows, denser vegetation, the model families and the look's background (backend and client)

**Milestone:** P4.M4 Presentation and VR. **Depends on:** T-234 on master.
**ADRs:** 0025 §3 (the presentation look), 0011 (the x-ray fade and its alpha path), 0009 (context sources).
**Estimate:** medium, M, 5–7 h.

## Context

T-234 built the presentation look and left two of its items open:

- **Context shadows (F175).** The context buildings and trees cast no shadow. `context_materials.gd` writes
  `ALPHA` for the x-ray fade (`ALPHA = alpha; ALPHA_HASH_SCALE = 1.0`), and a material that writes `ALPHA` is
  drawn in the transparent pass, which casts no shadow. With those two lines removed, T-234's worker saw long
  building shadows in the morning frame. They cannot simply go: the x-ray fade (ADR 0011, T-144 B) and its MSAA
  flavour (F87) need them.
- **Denser vegetation** (ADR 0025 §3). The client can only thin the trees it is sent, and a look switch sends no
  request (T-234 criterion 4). So the backend sends a second, interleaved set of trees once, and the engineering
  look does not draw it.

## Deliverables

- **Client:** `client/addons/coypu_viewport/scene/context/context_materials.gd` and the context field: the
  opaque variant of contract 1, and the set filter of contract 2; `view_look.gd` drives both.
- **Backend:** `coypu_model/vegetation.py` and `coypu_io_mesh/vegetation.py`: the extra set of contract 2, and
  its field on the vegetation instances on the wire.
- **Tests:** `backend/tests/test_vegetation_extra_set.py`; `client/tests/unit/test_context_shadows.gd`; the
  context tests that count instances.
- **Capture:** `presentation_kralupy.json` gains a context-shadow check (criterion 1).

## Contract

1. **Shadows.** Each context material has an opaque variant that writes no `ALPHA`. The context field uses it
   while the look is `presentation` and the x-ray fade is off, and today's material otherwise. The MSAA flavour
   has the same pair. A switch swaps materials only; it adds or removes no node.
2. **The extra set.**
   - A woodland's trees today stand on the world grid of `spacing` (cell `floor(E / spacing)`,
     `floor(N / spacing)`). The extra set is the same grid shifted by half a cell in E and in N, with its own hash
     salt for the jitter, size and yaw.
   - Each instance carries `set`: 0 for today's trees, 1 for the extra set.
   - The tile's cap counts both sets. Today's set is placed first, so it never changes; the extra set fills what
     the cap leaves.
   - Tree rows and single trees have no extra set.
   - The engineering and VR looks draw set 0; presentation draws both. The filter is the client's; a switch
     sends no request.
3. **The model families** (added 2026-12-16, T-226). The IFC context models draw with the material keys `ifc_wall`,
   `ifc_slab`, `ifc_railing` and the rest of `coypu_io_mesh.models.FAMILIES`. The presentation look gives each a
   procedural family of `presentation_materials.json`, as it does for the other context keys.
4. **The background** (added 2026-12-16, F188). The presentation look owns `background_color`, so entering it from any
   look gives the same frame, and leaving it restores the colour it found.

## Acceptance criteria

1. **Shadows.**
   - In `presentation_morning_orbit`, a building chosen by the capture check casts a shadow on the ground: the
     ground's mean luminance on the shadow side is at most 0.6 × that on the sun side.
   - The x-ray tests and captures pass unchanged.
   - Engineering shots of the existing scenarios differ from before by a mean absolute difference of at most
     0.5/255 per channel.
2. **The extra set.**
   - On the context fixture, the extra set doubles the woodland trees within 5 % wherever the cap allows.
   - Set 0's positions, sizes and yaws are bit-identical to master's.
   - A tile at its cap holds no extra tree.
3. **Budget.** The presentation cab shot of `presentation_kralupy` runs at 30 fps or more, with both sets drawn.
4. **Mutants**, each killed by a named test: the opaque variant used with x-ray on; the extra set placed before
   set 0; the engineering look drawing set 1.
5. **The model families.** In presentation, every key of `FAMILIES` resolves to a procedural family; a test lists them.
6. **The background.** Presentation entered from engineering and from VR gives the same `background_color`; each
   look left restores its own.

## Out of scope

- Shadows of context objects other than buildings and trees.
- A user setting for the density.

## Verification

The Phase 4 conventions in `docs/tasks/README.md` apply. The backend and client suites, the gates, the x-ray and
context captures, and `presentation_kralupy` under the lock.

## Report back

Deviations first; the criterion numbers; the mutant table; the frames looked at.

## As built (2026-12-19)

The review accepted these readings of the contract:

- Context materials are opaque only in presentation, and only with neither x-ray nor the diagnostics on.
- The extra vegetation set is placed only where set 0 kept its spacing, in separate `_extra` nodes that the look
  shows or hides.
- The `ifc_*` families are mapped in `presentation_materials.json`, but no picture uses the table yet (F217).
- The presentation background is engineering's colour.
- `presentation_kralupy`'s shadow check passed at 0.578 against 0.6, a thin margin.
- The engineering readback counts the hidden set-1 nodes (1928 against 976).
- `context_wayside` and `context_orbit_check_river` do not repeat: 10 to 13 of 255 between two runs on one tree.
