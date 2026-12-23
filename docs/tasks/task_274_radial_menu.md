# T-274 — The right-click menu: a ring of icons around the cursor in the 3D view and the plan (client)

**Milestone:** Phase 4, interface. **Depends on:** T-268. **ADRs:** 0013 (commands), 0019 (texts), 0025 (looks).
**Estimate:** medium, M.

## Context

Everything a user can do in the 3D view is reached from the ribbon, the Inspector or a key. A right click on what
the user is looking at should answer "what can I do here?" at once: a ring of icons around the cursor, chosen by
what is under it.

## Contract

1. **Opening.** A right click without a drag (under 5 px and 300 ms) in the 3D view or the plan opens the ring at
   the cursor. A right drag keeps what it does today. The Menu key and Shift+F10 open it for the selection, at its
   place on the screen or at the view's centre. A tool in progress (drawing, placing, measuring) keeps its own right
   click. The ring stays inside the view near an edge.
2. **The ring.** Up to eight items around a small hub, each an icon on a round button with its name on hover and
   focus; the hub names what was hit ("Track 1 · km 12.345", "Signal", "Terrain", "Nothing here"). An item may open a
   second ring of its children, with a way back. It opens with a short animation (under 120 ms; none with reduced
   motion). A click, Enter, or the release of a held right button chooses; Escape, a click outside or a second right
   click closes. Arrow keys walk the ring and digits 1 to 8 choose. It works at both themes and at 100 to 200 % UI scale.
3. **Providers.** `RadialMenu.register(provider)`: a provider is a callable that gets the context (the hit's kind and
   id, its base position, the station and offset on the nearest design when there is one, the selection, the view) and
   returns items `{id, text, icon, enabled, why, action, children, order}`. Each feature registers its own items;
   the menu knows no feature. A disabled item shows why in its tooltip.
4. **The first items**, each calling the existing command or panel:
   - on anything: Frame it, Properties (Inspector), Hide, Show only this, Copy coordinates;
   - on a design or a run's track: Edit alignment, Cross-section here, Profile here, Add ▸ (signal, mast, sign, platform,
     structure from the library, at this station), Set speed here where the editor offers it;
   - on an object: Edit, Move, Duplicate, Delete, Array…; on a structure or a junction: Edit, Delete;
   - on the ground or empty space: Add ▸ (asset from the library here, tree, place label once T-275 registers it), Measure
     from here, Drive view to here;
   - always: Snapshot (saves the view as T-236's image output does, with no dialog, and says where in the status bar)
     and New review topic here.
5. **No dead ends.** An item whose feature needs something missing (no terrain, no active design) is disabled with
   the reason, never absent without a word when the user would look for it.

## Deliverables

`client/addons/coypu_shell/ui/radial_menu/` (the control, its registry, the icons as SVG in the project's style), its
wiring in one block of `main.gd` and the features' own registrations, tests, `docs/manual/*/04-viewport-and-navigation.md`,
the keyboard chapter.

## Acceptance criteria

1. Unit tests: the item layout for 1 to 8 items and near each corner; keyboard walk; second ring and back; disabled with a
   reason; a drag opens nothing; a tool in progress keeps its click; providers sorted and errors in one provider do
   not hide the others.
2. An integration test: a right click on a design's track lists its items, and "Cross-section here" opens the section
   at that station; Delete on an object is one undo step.
3. A capture `radial_menu_1280` with the ring on a track, on an object, and on the ground.

## Out of scope

The sheets page's own menus; the ring in VR (note what it would need).

## As built (2026-12-23)

- **The control** (`coypu_shell/ui/radial_menu/`): `RadialMenu` draws the ring itself and reads the pointer and the
  keys in its own `_input`; `RadialItems` holds the providers and makes the rings; `RadialLayout` is the geometry;
  `RadialContext` is what was hit; `RadialInput` sits in the 3D view and tells a right click (5 px, 300 ms) from
  a drag.
  - `register(provider)` and `add_guard(guard)` are the whole interface for a feature. Items as in the contract, and
    `danger` marks one that deletes. Groups with the same `id` are joined, so several features fill one **Add** ring.
  - More than eight items: seven and a **More** ring. A button's whole sector is the target, not only its disc.
  - A held button opens the ring after 300 ms, and its release chooses in the direction of the movement.
- **Wiring** (`scene/radial_menu_wiring.gd`, `scene/radial_pick.gd`): the menu is on a canvas layer of its own, added
  after every editor, because the last node reads input first. Otherwise Esc would also leave edit mode.
  - The desktop had no pick for a track or the terrain. `RadialPick` finds the track (within 2.4 m of the axis
    close by, 9 px from afar) in float64 on the frame tables. Of tracks at one place the edited one wins, then the
    selected one, then a design. The terrain hides what lies behind it, as for a click.
  - An object is taken when a triangle of it is hit. When only its bounds are hit, a track there wins, so a mast's
    bracket does not cover the track below it.
  - The hit is selected, as a click does; the ground leaves the selection.
- **Items**: one file per feature (`<feature>_radial_items.gd`).
  - **Add** sorts the library's items by the words of their names (signal, mast or pole, sign or board, vegetation),
    so a new item of a pack shows by itself. Signals, masts and signs go 3.1, 3.6 and 2.8 m to the right of the
    stations' direction, unless the click was more than 2 m beside the axis.
  - **Move** picks the object up (`LibraryEditor.start_move`); a click puts it down, which is one `object.move`.
  - **Hide** acts on the layer of the hit and names it, because only a source's object can be hidden by itself; that
    has **Hide this object**. **Show only** is a view setting, taken back from the same place.
  - **Snapshot** writes a still in the view's own look and shape to the results folder, or to the user's pictures
    while none is chosen.
  - "Drive view to here" is **View from here**: the camera stands there at eye height.
- **In VR** the ring needs a mesh in the world instead of a canvas, opened at the pointer's hit and chosen with the
  stick's direction. The providers and `RadialContext` can stay as they are.
