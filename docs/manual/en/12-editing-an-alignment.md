# 12. Editing an alignment

[Contents](index.md) · [Česky](../cs/12-editing-an-alignment.md)

You can change the plan of an alignment without touching its LandXML file. You make an **alignment design**
from the imported alignment, and the design holds the points of intersection (PIs), the curve radii, the
transition curves and the cant. The import itself is kept. Every change to a design is one edit that the
backend checks before it stores it, so an edit that would make the track impossible is refused and the
design stays as it was.

This chapter covers the editing of the plan (the PIs and their curves) and of the cant. Vertical
intersection points (VPIs) can be edited in the Inspector and dragged in the profile; [chapter
15](15-profile-and-plan-view.md) describes the profile editor and the plan view.

## Making a design

1. Select an imported alignment in the Layers panel or in the 3D view.
2. On the ribbon's **Track and junctions** tab, press **Derive design…**. The **Derive design** dialog opens.
3. Choose the **Position tolerance**: 1 mm (the default), 5, 10 or 50 mm, or **Other…** for any value up to
   100 mm. The design is kept only when it stays within that distance of the import everywhere. The station
   tolerance is the same, and the height tolerance grows with it.
4. Press **Derive**. The design appears as a new alignment and becomes the selection.
5. If the import cannot be written as a design within the tolerance, the dialog lists the reasons, one
   sentence each, and stays open. Nothing is stored in that case; you can try a larger tolerance.

A design that already exists is shown with **Edit design**, and the imported alignment it came from stays
in the project.

### Choosing a tolerance

Some files are not quite consistent: an element's length and its stations can disagree by a millimetre or
two. Such a file is refused at 1 mm and derives at 5 mm. A design derived with more than 1 mm says so: the
Inspector shows **Derived within** with the tolerance, and the derivation's report carries a note that names
it. Keep the tolerance as small as the file allows.

### Kinks

A kink is a jump in the heading between two consecutive elements of more than 0.01°, where the track would
turn without a curve. A design of PIs and curves cannot have one, so Builder tells you about kinks when it
imports the file and again when you derive:

- The import warns once and lists the station and the angle of the first ten kinks, and how many more there
  are. The warning is in the Inspector's **Warnings** row of the imported alignment.
- **Run checks** lists every kink of an imported alignment as a warning, **Heading kinks of an import**,
  with its station.
- **Derive design…** refuses an alignment with a kink and names the first one, its station and its angle,
  and how many there are. A larger tolerance does not help: correct the file at the kink, then import it
  again.

The threshold of 0.01° is the project setting `import.kink_deg`. It takes a value above 0 and at most 10°,
and it applies to the imports, checks and derivations that follow.

## Entering and leaving edit mode

Select the design and press **Edit design** in the ribbon. The PI handles appear in the 3D view and the
Inspector shows the values of the selected PI.

Press **Edit design** again, or press Esc, to leave. If you are dragging a PI when you press Esc, the drag is
cancelled first and nothing is sent; a second Esc leaves edit mode.

## Dragging a PI

- Each inner PI has a yellow sphere; the two end PIs have green boxes. The tangent lines between the PIs are
  dashed, and the small markers on a curve show where its transition curves and circular arc begin and end.
- Press a handle and move the pointer. The PI follows the pointer, and a **ghost line** shows the track the
  design would have. The readout card next to the pointer shows the new length, the change in length, the
  radius, the clothoid parameter A and the deflection.
- Hold **Shift** to move the PI only along its incoming tangent, or **Ctrl** to move it only along its
  outgoing tangent.
- Release the button to send the edit. The track is redrawn when the backend has stored it.

The ghost line is orange when the edit is refused. The card then shows the reason in one sentence, and the
design does not change. The same sentence appears in the status line.

## Adding and removing PIs

- **Ctrl+click** on a dashed tangent line inserts a new PI at that point. Its radius and transition curves
  are left for you to set in the Inspector.
- Select an inner PI and press **Delete** to remove it. The two end PIs of an alignment cannot be deleted;
  their Delete button is disabled and says why.

## Values in the Inspector

With a design selected, the Inspector shows its numbers. Type a value and press Enter, or leave the field:
the edit is sent then, and an unchanged value sends nothing. A refused value shows the reason under its
field, and the field returns to the value the backend holds.

For a PI you can set:

- **E** and **N**, the position of the PI in the project coordinates;
- **Radius**, the radius of the circular arc (empty for a straight);
- the **Entry** and **Exit** transition curves: their kind (none, clothoid, cubic parabola or bloss) and
  their length;
- the **Cant** of the curve in millimetres, with the length and shape of the ramp in and out.

For a VPI you can set its station, its height and its vertical radius.

## Keep chainage

**Keep chainage** decides what happens to the stations after an edit that changes the length of the track.
When it is on, a chainage break is placed at the end of the edited part, so the stations beyond it keep the
values they showed before the edit, and the change in length appears as that break. When it is off, every
station after the edit moves by the change in length. An existing design starts with it on, and a new design
starts with it off. The check box sits on the readout card and in the Inspector, and both show the same
setting.

## Undo and redo

Each edit is one step of the project's history. Undo and redo restore the design and its track exactly as
they were, so you can try an edit and go back to the previous plan. Use the undo and redo commands of the
application.

## Limits of this build

- Editing covers the plan and the cant of a design. The terrain and the imagery are not changed.
- When an edit keeps the length, only the parts of the track it touches are redrawn. When it changes the
  length, the track from the edit onwards is redrawn.
- The design is stored in the project. The command line writes it back to LandXML
  ([chapter 8](08-command-line-tools.md#export--the-exports-of-a-saved-project)); the window has no command for it.

---

Previous: [Keyboard](11-keyboard.md) · [Contents](index.md) · Next: [Starting a design](13-starting-a-design.md)
