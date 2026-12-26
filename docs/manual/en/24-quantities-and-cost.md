# 24. Quantities and cost

[Contents](index.md) · [Česky](../cs/24-quantities-and-cost.md)

Builder measures the design: the length of each track, the volumes of the earthworks, the areas of the surfaces,
the layers of the track bed, the structures and the placed objects. Each measured amount has a code, for example
`track.length` or `item.catenary_mast_h.count`, and the backend adds them up per group. With a price list active
it also prices them into an estimate. The client only shows the backend's numbers: it never adds or rounds a
quantity or an amount itself.

No material is counted twice: the cut and the fill end at the bottom of the sub-ballast, the topsoil and each
layer of the track bed have their own codes, and where a turnout lies its own rails, sleepers and ballast are
counted instead of the track's.

- **Ballast** is the volume of the bed's outline in the section, so it includes the space the sleepers take. If
  your price list measures ballast without the sleepers, take their volume off. Under a turnout or a crossing the
  bed is as wide as its bearers and the section's shoulder at both ends; a neighbouring track's bed is not
  counted again. It has the code `layer.ballast.volume`, like the track's, and belongs to the junction.
- **Sleepers, kerbs and other pieces** that a section counts by its length are rounded up to whole pieces for each
  section region, and the estimate prices the whole pieces.

## The Quantities group

The **Review** tab holds the **Quantities** group after the **Topics** group:

| Control | What it does |
|---|---|
| **Price list** | Chooses the active price list: **No price list**, a list of the project, one of the shipped examples, or **Import price list…**, which reads a list from a YAML file and makes it active. |
| **Compute quantities** | Measures the design of the active variant. While it runs the button reads **Cancel** with its progress, and a press cancels it; the previous quantities stay. |
| The dot | Shown when the quantities are out of date: an edit, an undo or a new price list came after the last computation. Its tooltip says "Quantities are out of date: compute again". |
| **Table** | Opens or closes the Quantities panel. |
| **▾** | A menu with **Work breakdown…**, the WBS editor, and **Export report…**, the report export. |

In the Sandbox style the button is shorter and reads **Compute**. Choosing a price list is one step of the
history, so it makes the quantities out of date too, and one Ctrl+Z goes back to the previous list.

## The Quantities panel

**Table** or **Compute quantities** opens the panel under the **Layers** panel, and the left column widens while it
is open; in the Sandbox style it floats right of the Layers card. The panels that open beside the Layers and the
Inspector panels (the library, the quantities, the review topics and the cross-section) share their column: none
covers another. The panel's top part has the bars, its lower part three tabs.

- **Group by.** Up to three keys, each a dropdown: WBS (all levels, or level 1, 2 or 3), track, station range,
  status, stage, mode and code. **None** ends the grouping there.
- **Filters.** The status, stage and mode chips each keep only the quantities they name; chips of one kind add
  up, chips of different kinds narrow each other. The track list keeps one track's quantities.
- **Station ranges.** While **Station range** is one of the keys, a bar of breakpoints shows above the tabs (see
  below).
- **Out of date.** A line under the bars repeats the group's dot.

### The Quantities tab

A tree with one level per key and the codes under the last level. The columns are **Code**, **Description**,
**Quantity** and **Unit**, and with a price list active **Unit price** and **Amount**. A code priced by several
items of the list shows one row per item under it. The last row, **Total**, is the backend's total of all
quantities that pass the filters, with its codes under it. Amounts are shown exactly as the backend writes them,
in the currency of the price list.

A footer counts the elements that could not be measured: an object whose kind declares no measure, or a pier
with no ground under it.

A design with a section whose corridor is not measured has a row of its own above the groups, in the warning colour:
**the corridor is not built**, **the corridor is out of date** or **a terrain is not available**. Its layers and its
earthworks are in no total, and the estimate lacks them too. The export to Excel and PDF and a quantity table on a sheet
have the same row. Build the corridor ([chapter 22](22-sections-and-earthworks.md)); the quantities then show as out
of date, and **Compute quantities** measures it.

Below the table, a line names each design whose second track is missing on a stretch, or lies elsewhere than its section
declares, with both spacings ([chapter 22](22-sections-and-earthworks.md)). Read it before you order: it says whether
the volumes follow the real track.

### The Estimate tab

The estimate of the grouping: each group's subtotal with the price list's lines under it, the **Priced total**,
the list's adjustments (for example a contingency as a percentage), and the **Total**. The **Unpriced** section
lists the codes the price list does not price; their number is in the tab's title, for example **Estimate · 2
unpriced**.

### The Compare tab

**Compare with**, at the top of the tab, picks another variant of the project; **None** ends the comparison. The
table holds the quantities of the shown variant (**A**) and of the chosen one (**B**), grouped as the panel groups
them. The columns are **Code**, **A**, **B**, **Difference** (B − A, as the backend computes it) and
**Change**, and with a price list active **ΔAmount**, the amount of B less the amount of A. Under each code are its
pairs: an object and its copy in the other variant. **Change** marks a row as the Compare dialog marks an object:
**Added** when it is only in B, **Removed** when it is only in A, **Changed**, or **The same**. A side that is out
of date is said above the table; compute that variant again.

### Station ranges

With **Station range** among the keys, the quantities can be cut at stations of one track:

- **Ranges on** chooses the track.
- Type a station and press **Add**, or press **At cursor** to add the station the cursor last pointed
  at on that track in the profile or the view.
- Each breakpoint is a chip with its station in km; press it to remove it.

A length or an area is split in proportion to the length of each range, a volume section by section, and a
placed object goes to the range that holds it, so the ranges add up to the total. Records on other tracks fall in
**No station**. The breakpoints are yours, not the project's: Builder keeps them per project in your settings and
they never enter the project file or its history.

### Empty panel

- *Open a project to see its quantities*: no project is open.
- *Compute quantities to see them*: the active variant has not been measured yet. Press **Compute quantities**.
- *Choose a price list to see costs*, on the Estimate tab: no price list is active.

## Selecting

Click a row to select what it measures: every element of that group and code is marked in the 3D view, and
the first of them is selected. A level row selects everything under it, and the Total row everything that
passes the filters. **Select in view** frames all of them. The other way round, selecting an object in the view
highlights every row that holds it; the grouping stays as it is.

## Keyboard

The panel is a focus region (see [Keyboard](11-keyboard.md)): **Tab** and **Shift+Tab** move between the
grouping bar, the filters and the table, the arrow keys move in the table, **Enter** on a row selects it in the
view, and **Esc** returns the keys to where they were before the panel took them. The group's controls take no
keyboard focus.

## Price lists and the WBS

A price list prices quantity codes in one currency; the shipped example is synthetic and in EUR. The work
breakdown structure (WBS) that the WBS keys group by comes from a WBS template applied to the project; elements
the template does not place are shown as **Unassigned**.

## The WBS editor

**▾ › Work breakdown…** opens the project's WBS as a tree, with the number of objects assigned to each node.

- **Add** adds a node beside the selected one (or at the top), **Add under** a node under it. The form under the
  tree suggests the next free code; type a name and press **Create**.
- **Rename** (or F2, or a double click) changes the selected node's code or name; the codes under it follow.
- **Move.** Drag a node onto another to put it under it, or between two to put it beside them. With the
  keyboard: **Alt+Up** and **Alt+Down** move it to the nearest free code before or after its own, **Alt+Right**
  puts it under the node before it, and **Alt+Left** beside its parent.
- **Delete** (or the Delete key) removes the node and the nodes under it. While objects are assigned to them,
  Builder says how many and offers **Move its objects to**: choose a node and press **Move and delete**.
- **Apply template ▾** applies the shipped example (made up) or a WBS template file: the nodes the project lacks
  are added and the template's rules place the objects.
- **Assign selection** assigns the selected objects (the objects of the Quantities panel's selected row, or the
  object selected in the view) to the selected node. **Clear assignment** leaves them to the template's rules
  again.

Each of these is one step of the history: Ctrl+Z, in the editor too, undoes it.

The **Inspector** of a placed object, a junction or a design has a **WBS** row: the node the object falls under,
and why (*assigned here*, *by the template's rule n*, or *no node*). Its list assigns the object to another
node, or to **By the template's rules**.

## Exporting a report

**▾ › Export report…**, or **Export report…** under the table, writes the quantities and the estimate to a file:

- **Format**: **CSV**, one file with every section, or **XLSX (Excel)**, one workbook with a sheet per section.
- **Sections**: Summary, Quantities, Estimate, Unpriced, Comparison and Records; Quantities and Estimate are
  ticked at first. Comparison needs a variant chosen in **Compare with**.
- **Parcels**: the parcels the earthworks footprint crosses, from a ČÚZK parcels source
  ([chapter 6](06-terrain-and-imagery.md#the-cadastral-map-and-the-parcels)); empty without one.
- **Group by** and **Compare with** are the panel's.
- **File**: type the path or press **Browse…**.

An existing file is replaced only after you confirm it. When the report is written, the dialog lists the files
and their sizes, with **Open folder**. The labels of the report are in the app's language. XLSX needs the backend's
spreadsheet support; without it the dialog says so, and CSV still works.

---

Previous: [Measuring](23-measure.md) · [Contents](index.md) · Next: [Drawings](25-drawings.md)
