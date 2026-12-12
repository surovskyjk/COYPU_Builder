# T-199 — Client polish: framing beside panels, clipped text, derived-track locks, one preview sequence

**Milestone:** P3 polish. **Depends on:** integration 7 (T-174, T-175, T-178, T-182, T-190 and T-193 merged).
**ADRs:** 0013 (ghosts and commits), 0012 (client addons), 0019 (localisation), 0001.

## Context

The reports of T-175, T-178, T-182, T-190, T-193 and integrations 5–6 found small client defects. Each is
cheap alone, but together they make the Sandbox preset and the Inspector feel unfinished. This task fixes them
together, since they share the shell's layout code. It changes no backend method.

## Deliverables and contract

1. **Framing beside panels.**
   - Today `UiShell._framing_offset_px` shifts a fly-to only sideways. In Sandbox edit mode the profile card
     covers the middle of the window, so every fly-to (Go to, PI and issue framing) lands behind it.
   - Compute the largest free rectangle of the 3D view from `UiShell.view_exclusions()`. Centre the target
     there, horizontally and vertically, in `OrbitCamera.hold_at`, `CameraManager.fly_to` and the plan view's
     centring.
   - Engineering's framing must not change by more than 1 px when no panel covers the view.
2. **The plan view in Sandbox.**
   - The plan overlay (labels, north arrow, scale bar) must not draw over the floating Inspector.
   - The scale bar must not sit under the status bar. Both keep to the free rectangle of item 1.
3. **Clipped text at 1280 px**, in en and cs:
   - the variant dropdown (T-182);
   - the ramp-shape dropdowns (T-174, T-177);
   - the Inspector's 130 px captions (T-193), for example "Side (1 left, -1 right)".

   Widen each dropdown to its longest translated item, or wrap the caption. Keep every ribbon tab within its
   limit: Engineering ≤ 1256 px, Sandbox ≤ 1280 px.
4. **Inspector.**
   - **Section order:** T-178's "Parallel track / Derived from" section comes right after the heading, before
     Status, Stage and Properties, because it decides whether the design can be edited.
   - **Number fields** show metres to the millimetre and stations in km to the metre's thousandth. The stored
     value stays full float64. Typing replaces the value, and the field shows the backend's value after the
     reply.
   - The library's licence column has readable contrast in the light theme: at least 4.5:1 against its row.
5. **Derived-track locks in the client.**
   - On a derived track, the PI handles in 3D and plan and the VPI handles in the profile are shown as locked.
   - A press on one shows the tooltip "Derived from "…"; detach it to edit" and sends nothing. The backend's
     refusal stays as the guard.
6. **One preview sequence per connection.**
   - The backend coalesces each preview method by the newest `seq` per connection. T-174's `PiDragTool`, T-175's
     VPI tools, T-193's `PlacementPreviewLoop` and T-178's tools each keep their own counter today.
   - Add one source in `coypu_core`, `Backend.next_preview_seq()`. It returns strictly increasing values from
     the monotonic clock, `max(previous + 1, Time.get_ticks_usec())`. Every preview sender uses it.
7. **Manual.** Chapter 14's heading reads "# 12." in both languages; make it "# 14.". Check that every
   chapter's heading number equals its file number.
8. **Test hygiene.**
   - An earlier client test leaves `Origin`'s base point at E = 1. Find it with a check after every test, and
     make it restore the base point. Add a suite-level check that fails when a test leaves the base point
     changed.
9. **Captures.**
   - Run `alignment_drag` in both presets, applying integration 6's fix pattern: check the PI's window point
     against `view_exclusions()`, and choose the Timeline tab if it is covered.
   - Also run `checks`, `plan_view`, `parallel_track` and `library_placement`. In Sandbox each must show its
     target in the free area.

## Acceptance criteria

1. In Sandbox edit mode, Go to on an issue, a PI framing and a plan centring each put the target's window point
   inside the free rectangle, at least 40 px from its edges. Named tests in `test_ui_shell_framing.gd`, plus
   the captures.
2. No dropdown or caption named in item 3 is clipped at 1280 px in en or cs. A test measures each text width
   against its control.
3. A press on a derived track's PI or VPI handle sends no command and shows the tooltip.
4. Two different tools' previews on one connection carry strictly increasing `seq`s. The mutant "each tool
   keeps its own counter" is killed by a named test.
5. A suite run leaves `Origin`'s base point unchanged after every test. The mutant "a test sets E = 1 and does
   not restore it" is caught by the new check.
6. The full client suite passes, and every ribbon tab stays within its limit.

## Out of scope

- Any backend change.
- New features.
- The profile window following Go to (it follows playback; a later task decides).
