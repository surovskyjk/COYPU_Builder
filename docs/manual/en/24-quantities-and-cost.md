# 24. Quantities and cost

[Contents](index.md) · [Česky](../cs/24-quantities-and-cost.md)

Builder measures the design: the length of each track, the volumes of the earthworks, the areas of the surfaces,
the layers of the track bed, the structures and the placed objects. Each measured amount has a code, for example
`track.length` or `item.catenary_mast_h.count`, and the backend adds them up per group. With a price list active
it also prices them into an estimate. The client only shows the backend's numbers: it never adds or rounds a
quantity or an amount itself.

## The Quantities group

The **Review** tab holds the **Quantities** group after the **Topics** group:

| Control | What it does |
|---|---|
| **Price list** | Chooses the active price list: **No price list**, a list of the project, one of the shipped examples, or **Import price list…**, which reads a list from a YAML file and makes it active. |
| **Compute quantities** | Measures the design of the active variant. While it runs the button reads **Cancel** with its progress, and a press cancels it; the previous quantities stay. |
| The dot | Shown when the quantities are out of date: an edit, an undo or a new price list came after the last computation. Its tooltip says "Quantities are out of date: compute again". |
| **Table** | Opens or closes the Quantities panel. |

In the Sandbox style the button is shorter and reads **Compute**. Choosing a price list is one step of the
history, so it makes the quantities out of date too, and one Ctrl+Z goes back to the previous list.

## The Quantities panel

**Table** or **Compute quantities** opens the panel under the **Layers** panel; in the Sandbox style it floats
right of the Layers card. Its top part has the bars, its lower part two tabs.

- **Group by.** Up to three keys, each a dropdown: WBS (all levels, or level 1, 2 or 3), track, station range,
  status, stage, mode and code. **None** ends the grouping there.
- **Filters.** The status, stage and mode chips each keep only the quantities they name; chips of one kind add
  up, chips of different kinds narrow each other. The track list keeps one track's quantities.
- **Out of date.** A line under the bars repeats the group's dot.

### The Quantities tab

A tree with one level per key and the codes under the last level. The columns are **Code**, **Description**,
**Quantity** and **Unit**, and with a price list active **Unit price** and **Amount**. A code priced by several
items of the list shows one row per item under it. The last row, **Total**, is the backend's total of all
quantities that pass the filters, with its codes under it. Amounts are shown exactly as the backend writes them,
in the currency of the price list.

A footer counts the elements that could not be measured: an object whose kind declares no measure, or a pier
with no ground under it.

### The Estimate tab

The estimate of the grouping: each group's subtotal with the price list's lines under it, the **Priced total**,
the list's adjustments (for example a contingency as a percentage), and the **Total**. The **Unpriced** section
lists the codes the price list does not price; their number is in the tab's title, for example **Estimate · 2
unpriced**.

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

---

Previous: [Measuring](23-measure.md) · [Contents](index.md) · Next: [Review topics](27-review-topics.md)
