# 15. The profile editor and the plan view

[Contents](index.md) · [Česky](../cs/15-profile-and-plan-view.md)

When a design is in edit mode ([chapter 12](12-editing-an-alignment.md)), the Profile tab under the 3D view
becomes the editor of its vertical alignment, and a strip of bands under the profile lists the design's
elements. The **Plan view** shows the same design from above, with north up, as a drawing of the plan.

## The profile in edit mode

Entering edit mode opens the Profile tab and makes it taller. The profile then shows:

- a round handle at each vertical intersection point (VPI), at its station and height;
- the grade lines between the VPIs, thin and dashed;
- a short tick where each vertical curve begins and ends.

Leaving edit mode returns the tab to its usual height, and the profile behaves as it did before.

## Dragging a VPI

- Press a VPI handle and move the pointer. The VPI follows the pointer in station and height, and a
  **ghost line** shows the profile the design would have.
- The readout in the bottom right corner of the profile shows the grade into the VPI (**in**), the grade out
  of it (**out**), the length of its vertical curve and **Δ**, how far the VPI has moved up or down.
- Hold **Shift** to keep the station, so the VPI moves only up and down. Hold **Ctrl** to keep the height,
  so it moves only along the line.
- Release the button to send the edit. The profile and the bands are redrawn when the backend has stored it.
- Press **Esc** during a drag to cancel it. Nothing is sent.

If the edit would be refused, for example because two vertical curves would overlap, the ghost turns orange
and the readout shows the reason in one sentence instead. Releasing then changes nothing, and the sentence
also appears in the status line.

## The vertical radius

Hold **Alt** and drag a VPI sideways to change the radius of its vertical curve. Moving the pointer away from
the VPI makes the curve longer, and towards it shorter; the readout shows the radius asked for. The radius can
also be typed in the Inspector.

## Adding and removing VPIs

- **Ctrl+click** on a dashed grade line inserts a VPI there, on the line, so the profile keeps its shape
  until you move it.
- Click a VPI to select it, then press **Delete** to remove it. The first and the last VPI cannot be
  removed.

## The bands

The bands share the stations of the profile: a station is at the same place in the profile and in every
band. Plan is above the profile, the others under it, each with its name and unit in the left column:

| Band | Shows |
|---|---|
| Stations | A label every 100 m, with the kilometres marked |
| Plan | The curvature diagram above the profile: straights on the line, right curves above it, left curves below, with R |
| Gradients | Each grade in per mille with its length, and the radius of each vertical curve |
| Cant | The cant diagram, with the cant in millimetres where it is constant |
| Heights | The design height at each tick, and the ground height under it, or a dash where there is no terrain |
| Kilometrage | The chainage breaks, as the stations either side |
| Structures | Each bridge, tunnel, culvert and wall as a bar over its range, with its kind (see [Structures](19-structures.md)) |
| Speeds | The permissible speed of each cant design tier and the line speed (see [The Speeds band in the profile](05-kinematic-playback.md#the-speeds-band-in-the-profile)) |

Press **Bands ▾** in the row of the tabs to show or hide each band. The choice is kept for the next session. Until
you choose, edit mode shows all of them but the stations, and the profile otherwise only Plan. When
labels would overlap, the less important ones are left out first: a 100 m label before a 500 m label, and
that before a kilometre. Zoom the profile in to see them all. The text never gets smaller than the rest of
the application's text.

## The plan view

Press **Plan view** on the ribbon's **Track and junctions** tab. The 3D view becomes a drawing of the plan, seen from
straight above:

- North is up. The **↺** and **↻** buttons under the north arrow turn the drawing a quarter turn at a time,
  and **N** puts north up again. The drawing cannot be turned by other angles.
- Drag with the middle mouse button, or hold **Space** and drag with the left button, to move the drawing.
  In the plan view Space does not start or stop the run; use the play button of the **Ride** tab.
- The mouse wheel zooms in and out about the point under the pointer.
- The track is drawn as its centre line with the outline of its formation. Ticks mark every 100 m, or every
  500 m or kilometre when zoomed out, and the stations are labelled every 500 m or every kilometre.
- Each curve has its TS, SC, CS and ST marks, and a label with its radius and the lengths of its transition
  curves. A scale bar sits in the bottom left corner and the north arrow in the top right.

In edit mode the PI handles of [chapter 12](12-editing-an-alignment.md) work in the plan view as they do in
3D: a drag there sends the same edit. To go back to 3D, choose another camera: **Orbit**, **Wayside** or
**Cab** over the view. The selection and the station cursor are kept.

## The shared cursor

Move the pointer over the track in the plan view, and the profile marks that station. Move it over the
profile, and the plan view marks the same station on the track.

## Undo and redo

A VPI drag, an inserted or removed VPI, and a new vertical radius are each one step of the project's history.
Undo and redo restore the profile and the bands exactly as they were.

## Limits of this build

- The plan view has no keyboard shortcut of its own. Use the ribbon and the buttons under the north arrow.
- The 3D corridor is hidden in the plan view, and the track is drawn as lines instead.
- The Heights band shows ground heights only where the project has terrain.

---

Previous: [History, variants and construction stages](14-history-and-variants.md) · [Contents](index.md) · Next:
[Parallel tracks](16-parallel-tracks.md)
