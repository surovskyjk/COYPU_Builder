# 16. Parallel tracks

[Contents](index.md) · [Česky](../cs/16-parallel-tracks.md)

A second track is derived from a design, its reference. The derived track keeps a spacing rule and follows
every change of the reference: drag a PI of the reference, and the derived track moves with it in the same
change, which one Ctrl+Z undoes. The derived track is a design of its own, with its own stations, and it can
be exported like any design.

## Adding a parallel track

Select a design, or open it in edit mode (see [Editing an alignment](12-editing-an-alignment.md)). On the
**Construct** tab, in the Alignment group, press **Parallel track…**. The dialog asks for:

| Field | Meaning |
|---|---|
| **Side** | left or right of the reference's direction of travel |
| **Spacing (m)** | the distance between the two tracks' centre lines on straights |

The spacing starts at the project template's `track_spacing_m`, and the line under it names the template. If
you keep that value, the track also takes the template's widening table. If you change it, the template's
widening rows are kept with your spacing. A project made without a template, or whose template gives no
spacing, starts with the field empty: enter a spacing.

Press **Add**. The new track is named after its reference, for example `Main line (left)`, in the Layers
panel. It opens in edit mode, with its reference drawn beside it. If the track cannot be built, the dialog
says why and names the PI, for example when the spacing is larger than a curve's radius, or when a widening
needs a longer transition than the straight allows.

## How the derived track is built

- Its straights are the reference's straights, moved sideways by the spacing.
- Its curves have the same centres as the reference's curves. In a curve whose radius is at most a widening
  row's radius, the spacing grows by that row's widening (the row with the smallest radius that still
  covers the curve applies).
- Its transitions are of the same kinds as the reference's, with lengths solved so the curves stay concentric.
- Its profile keeps both tracks level: straight across from each point of the reference, the derived track has the
  same height. On a grade in a curve the inner track is shorter, so its gradient is a little steeper there. So its
  profile has vertical curves of its own along the transitions, and a short rounding at each end of a curve without
  transitions. They belong to the derivation, and the checks do not divide a grade at them: it is reported once.
- Its cant is the reference's, curve by curve, unless you give a curve a cant of its own.

## Editing the spacing

Open the derived track in edit mode. The Inspector shows **Parallel track**: the design it is derived from,
the side, and the spacing rule:

- **Spacing**: the distance on straights.
- **Widening in curves**: one row per radius, **R ≤** and the widening **e**, in metres. **Add widening row**
  adds a row; **×** removes one.
- **Cant per curve**: one field per curve. Empty means the reference's cant, shown greyed in the field; a
  value is this track's own cant.

Each change rebuilds the track at once, as one change that Ctrl+Z undoes. A rule the track cannot be built
with is refused with the reason under the fields, and the old values come back.

## A track from an older project

Earlier versions kept the heights only at the reference's own VPIs: on 40 ‰ in a curve of R 300 m the two tracks could
be 8 cm apart in height. Opening such a project changes nothing, but it names each track concerned. Open the track in
edit mode: the Inspector says how many millimetres it is off. Press **Derive again** to compute its heights anew. The
corridor and the quantities along it are then marked out of date, the History panel lists the step, and
Ctrl+Z takes it back. Any change of the reference or of the spacing derives the track anew as well.

## The derived track in the 3D view

The derived track's PIs are drawn in blue-grey and cannot be dragged. Pointing at one shows the reason,
*Derived from "Main line"; detach it to edit.*, with the PI's station and the station of the reference
opposite it. Pressing one starts no drag.

While the reference is in edit mode, its derived tracks are drawn beside it, and each drag of a reference PI
updates them when you release it.

## Detaching

**Detach** in the Inspector makes the derived track an independent design. It keeps its geometry exactly,
its PIs can be dragged, and it no longer follows the reference. Ctrl+Z attaches it again.

Deleting a reference detaches its derived tracks in the same change.

---

Previous: [The profile editor and the plan view](15-profile-and-plan-view.md) · [Contents](index.md) · Next:
[Checks](17-checks.md)
