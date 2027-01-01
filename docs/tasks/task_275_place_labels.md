# T-275 — Place labels: names in the 3D view for orientation (backend, client)

**Milestone:** Phase 4, orientation. **Depends on:** T-268. **ADRs:** 0013, 0014 (entities), 0022 (anchors), 0004.
**Estimate:** medium, M.

## Context

In a long corridor the 3D view gives few clues about where one is. The view shall name places: stations and stops,
structures, designs, the kilometre, and the user's own notes, as text that always faces the camera.

## Contract

1. **A label is an entity** `place_label`: text (up to 80 characters, two lines), an optional second line, a category
   (`place`, `station`, `stop`, `structure`, `road`, `water`, `note`), an anchor (world with a height reference, or a
   station and an offset on a design, as objects have), a height above it, a colour or the category's, an importance
   1 to 3, a layer. Commands `label.add`, `label.set`, `label.delete`, `label.list`, all undoable, in variants like other
   entities. A label on a design follows it.
2. **Labels made from the model**, not stored, each category switchable: designs (name, near the view's centre), the
   kilometre every 100 m, 500 m or 1 km by distance, structures, platforms and station objects, junctions, and the
   names the imported context data carries (streets, watercourses, buildings with a name) where present.
3. **Drawing.** A rounded card with a leader down to its place, constant size on the screen within limits, facing the
   camera, faded behind terrain and beyond its distance (by importance). Labels never overlap: the more important and
   nearer one stays, the other fades (no flicker: a small hysteresis). At most 60 are shown. Fonts of the theme with
   Czech letters. Placed through `Origin`, float64 anchors.
4. **Use.** A "Labels" group in the Layers panel with a row per category; "Add label" on the ribbon's Model tab places
   one with a click and asks the text in place; the Inspector edits a selected label; a click on a label selects it or
   what it names; a double click frames it. In T-274's ring, "Label here" registers when that menu is there (check at
   run time; do not depend on it).
5. **Budget.** With 500 labels in the project, the layer costs under 0.5 ms a frame and no more than 4 draw calls more
   than today (one text mesh atlas or a `MultiMesh`, or `Label3D` nodes kept few by the limit).

## Deliverables

The entity and its commands in the packages where entities live, a `features` module, `coypu_viewport/scene/labels/` or a
small addon of its own, tests, a data contract note in `entity-model.md`, a manual section in chapter 04 (en, cs), the
MCP tools if entity commands need them there.

## Acceptance criteria

1. Backend: add, set, delete, undo, a label following an edited design, the project round trip, the exact-set tests.
2. Client: placement with the origin shifted; the overlap rule and its hysteresis; the limit; categories hide.
3. A capture `place_labels_1280` with five categories visible, readable, none overlapping.

## Out of scope

Labels on sheets (they have their own); signs as assets (T-281).

## As built

Built in full. The entity is `coypu_design.place_label`, stored by `coypu_document.label_rows` as design rows of the kind
`place_label`; the commands are the `label.*` methods of `coypu_server.label_commands` and `label_views`; the client part
is the addon `coypu_labels` above the shell. The data contract is in `entity-model.md`, the manual section in chapter 04.

- **Text.** Two lines are two fields, `text` and `detail`, each one line of at most 80 characters.
- **Heights.** A world anchor given over the `ground` gets its `h` from the backend, from the bare ground, when the
  command runs. With no terrain there the given `h` stays.
- **Following.** A label on a design moves in the history entry of the edit that moves it, through the hook placed objects
  use. A deleted design leaves its labels, flagged and without a place, in `label.list` only: no panel lists them.
- **Names from the model.** `label.model` sends every design's axis each 100 m as a float64 blob, so the client places a
  track's name and its kilometres without a request while the view moves. `label.names` reads the names of water and
  buildings; the context data has no kind for streets, so street names wait for one. A junction is called "Junction", and
  a structure that has only its family's name is called by its kind, such as "Bridge". A junction's legs are not named.
- **Drawing.** Labels are canvas items over the view, from one atlas of cards, so they keep their size and stay sharp. The
  choice of the labels is spread over frames, with one terrain ray a frame. A label that is shown keeps its place until
  another one is clearly more important or nearer. The kilometres give way to every name, the round ones last.
- **In the cab.** Neither a card nor its leader lies over the desk or a wall (`ViewClearance.before_view`, T-327); such a label goes at once, without fading.
- **On a track.** "Add label" puts the label on a design within 3 m of the click; Alt keeps it on the ground.
- **The ribbon.** The Model tab had 26 px to spare at 1280 px, so the button reads "Label" (its tooltip "Add a place label")
  and "Import model…" became "Import…", an icon alone in the Sandbox style. The tab now has 11 px to spare.
- **The right-click ring.** `LabelEditor.register_in_ring` looks for a `RadialMenu` in the scene when it starts and gives
  it "Label here" in the "Add" group. Without a ring nothing happens.
- **Variants.** A new variant copies its labels onto its own designs. `variant.compare` leaves labels out.
- **Not in VR.** The layer draws over the desktop view only; the headset would need labels in the scene.
- **Pictures of the scene.** With the interface hidden, and in the stills and videos of the Output mode, there are no
  labels.
