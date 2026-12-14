# T-199 — Client polish: framing beside panels, clipped text, derived-track locks, one preview sequence

**Milestone:** P3 polish. **Depends on:** integration 8 (T-174, T-175, T-178, T-182, T-188, T-190, T-193, T-195
and T-198 merged).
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
   - In `checks_sandbox_plan` the floating Profile panel covers most of the plan view. The plan view keeps to the
     free rectangle of item 1, like the 3D view.
10. **One way to await a reply.** T-196 made `Backend.request` wake its caller through a deferred per-request
    waker when the reply arrives, instead of polling every 20 ms. T-198's `SystemsEditor.backend_request` still
    keeps its own path that listens for `Backend.reply_received`. Remove that path and use `Backend.request`.
11. **Picking placed objects.** `LibraryEditor.pointer_hit` tests placed objects before the ground plane. On a
    project without terrain, trees standing at H 0 catch clicks far from where the user points. Test objects
    only near the pointer's hit on the terrain or the plane, or the terrain first, whichever the tests show is
    right.
12. **Stations in the Inspector.** A junction's station shows its full float (for example 3399.9639680445835)
    after the backend re-anchors it. Item 4's number-field rule covers it; check the junction section, the
    structure section and the systems section too.
13. **Live checks after a junction edit.** Since integration 8, `junction.place`, `junction.set` and
    `junction.delete` reply with `spans` and `checks`, as `design.edit` does. `checks_session.gd` reads live checks
    only from `design.*` replies, and marks them stale after a junction command. Read them from the junction
    replies too.
14. **Small windows.**
    - At 1280×720 with the Profile tab open, the 3D view shrinks to about 90 px, and the profile plot to about
      20 px under the band stack: Plan, ‰, Cant, H, Chain., Str., m³, the speed band and Checks.
    - Give the 3D view and the plot each a minimum height, and let the band strip scroll when it doesn't fit.
    - Lower the Profile tab's edit height for small windows.
    - Prove it at 1280×720 and 1600×900 in both presets.
    - T-170 B2b raised `test_vpi_drag_tool::test_a_refusal_wider_than_the_plot_wraps_inside_the_plot`'s panel
      from 430 px to 500 px, because the plot reached 0 px. Put it back to 430 px once the strip scrolls.
    - The Speeds row exists only in design edit mode, so an imported alignment shows no speed line. Show the
      bands' read-only rows (speeds, volumes, checks) for any alignment.
15. **The floating cross-section card** (Sandbox, T-180) gets only 132 px at 1280×720 with the Profile tab
    open. Collapse it to its header there, with a control to expand it, rather than scrolling the section
    inside a sliver.
16. **The status bar.** A long message, such as "Corridor built: … sections, … computed, … surfaces", is cut
    by the next status item. Elide it with "…" and give it the whole text as a tooltip; it must never be
    overdrawn.
17. **Names in Layers.** An import and the design derived from it are both listed as "Track 1". Name the
    derived design so the two can be told apart, for example by a "design" tag in the row, without renaming
    the user's data.

18. **One active tool.** Starting a tool (Measure, Library placement, Structures, Junctions, Systems, a PI or
    VPI drag tool) ends the one that is active, as Esc would. Today Measure starts beside another tool (T-202).
19. **The running-value card.** `PlacementCard.follow` keeps the card inside the free rectangle of item 1,
    clear of floating docks, and off the ghost it describes where there is room. Measure's own workaround
    (`MeasureEditor.card_spot`) is then removed, so every tool places its card one way.
20. **Shared tool pieces.** `PlacementCard` and `PlacementPreviewLoop` move from `coypu_library` to
    `coypu_shell` (or `coypu_core` for the loop), so `coypu_measure` no longer depends on `coypu_library`.
    Update both `addon.cfg` files; `tools/check_deps.py` must pass.

21. **Go to during a corridor build.** A corridor rebuild that is still running resets the view's focus to the
    track's start when it binds (`bind_corridor`), so it can undo a Go to the user just made (T-203 finding).
    A rebuild keeps the current focus.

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
7. The systems ghost keeps at least 30 updates a second through `Backend.request` alone, and no addon keeps its
   own reply path.
8. On a project without terrain, a click 100 m from every placed object selects nothing. A click on an
   object selects it.

9. Starting any tool while another is active leaves exactly one active. A named test covers Measure with
   Library placement.
10. With the Sandbox Inspector floating over the view, a tool's card never overlaps it. A named test covers
    Library placement and Measure.
11. `coypu_measure/addon.cfg` does not list `coypu_library`, and `check_deps.py` passes.

12. A Go to on an issue made while a corridor rebuild runs keeps its framing after the rebuild binds. A named
    test covers it.

## Decisions made during the work (2026-12-13)

- **Dropdowns keep their widths.** The variant switcher keeps its fixed width whatever the names
  (`test_variants_ui`). A user-chosen name is clipped and shown whole as a tooltip; only the fixed translated
  items must fit. An Inspector section stays within the narrowest Inspector, 240 px (`test_design_inspector`).
  An Inspector choice whose longest translated item does not fit the field puts its caption above the field.
  Captions wrap; they are never clipped. "As wide as the longest item" was tried and refused.
- **Precision.** Stations show to the millimetre in the project's station format (`Fmt.station` with a
  decimals argument). Lengths in metres show 3 decimals and cant 1, all through `Fmt`, so cs gets a decimal
  comma. Only the display is rounded; the value stays float64, and after a reply the field shows the
  backend's value.
- **Focus.** A rebuild of the focused alignment keeps the focus. A new or opened project resets it, even
  when its alignment has the same id (`Session.project_epoch()`).
- **Item 7** needed no change: every chapter heading already matched its file. **Item 16** was already in place.
- **cs.** The clipped-text test takes a locale. cs is checked once a cs catalogue exists (T-184).
- The band strip reads `alignment.bands` for any alignment, which already serves imported alignments as well as
  designs, so the read-only rows need no backend change.

## Decisions made during the work (2026-12-14)

- **One active tool.** Starting any tool ends the one that was active. A test walks every pair of the
  tools (42 pairs); it found that the Systems pick never ended.
- **A band row without data collapses to one line.**
- **Part D, from the closing captures.** The view's free area excludes the floating panels, the ribbon
  and the status bar (`ViewClearance`). Plan framing and the station focus use the free area, so an
  issue framed from the list is never under a panel. The side docks scroll sideways rather than clip.
- Leftovers are F109 in the roadmap.

## Out of scope

- Any backend change.
- New features.
- The profile window following Go to (it follows playback; a later task decides).
