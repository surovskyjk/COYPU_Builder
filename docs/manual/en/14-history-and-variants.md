# 14. History, variants and construction stages

[Česky](../cs/14-history-and-variants.md) · [Contents](index.md)

Every change to a project is one entry in its **history**. A design can exist in several **variants**, and
each design object has a **status**, a **construction stage** and **properties**. This chapter shows where
you see and change them.

## The History tab

The first tabs of the bottom panel are **Ride**, **Profile** and **History**. The History tab lists the
project's changes, the oldest at the top:

| Column | Shows |
|---|---|
| **Change** | What the change did, for example "Edit design: Move VPI" or "Add a stage" |
| **Time** | When it was made, in your computer's time zone |
| **By** | Who made it, when it was not you in the app: "Assistant" or "Command line" |

- The first row, **Start of the history**, stands for the project before any change.
- The row of the change the project is at is highlighted, and the list scrolls to it.
- The changes after it are the ones you have undone. They are dimmed; you can redo them.
- A change marked **(cannot be undone)** was saved by an older version of the application. Its tooltip says
  "This change cannot be undone; earlier changes are kept as they are."

**Going to a change.** Select a row and press Enter, or double-click it. The project goes to the state just
after that change in one step: the later changes are undone, or the undone ones up to it are redone. The
views follow once. Choose **Start of the history** to undo everything.

You cannot go past a change marked **(cannot be undone)**. If the row you chose lies on the other side of
one, nothing changes; the status bar names the change that stops the history.

The tab lists the latest 200 changes. When there are more, its second row is **Show earlier changes…**;
press Enter on it, or double-click it, to list the 200 before them.

Ctrl+Z and Ctrl+Y still undo and redo one change at a time, as long as no text field has the focus.

## Variants

A **variant** is one version of the project's designs. Every project has at least one, and one variant is
**preferred**: the project opens on it. You work in one variant at a time; the views show its designs.

The status bar shows the variant you work in after the coordinate system, for example **Variant: Base**. Click it
to open the **Variants** dialog.

The menu **Variants ▾** on the **Project** tab lists the project's variants, the preferred one marked "(preferred)", and
below them **Variants…** and **Stages…**. Choosing a variant switches to it: the views show its designs, and the camera stays
where it is.

### The Variants dialog

The dialog lists each variant with its **Name**, **Note**, the variant it was **Copied from**, when it was
**Created**, and how many **Design objects** it holds. The buttons act on the selected variant:

| Button | Does |
|---|---|
| **New** | Asks for a name and makes a copy of the selected variant with its design objects |
| **Rename…** | Asks for a new name |
| **Note…** | Asks for a note, for example why the variant exists |
| **Make preferred** | Makes the selected variant the one the project opens on |
| **Delete…** | Asks first, saying how many design objects go with the variant, then deletes it. You cannot delete the preferred variant |
| **Compare with** | Opens the Compare dialog for the selected variant and the one chosen beside the button |

Each action is one change in the history, so Ctrl+Z takes it back. If the application refuses an action, for
example a name that another variant already has, the reason shows under the list.

### The Compare dialog

The Compare dialog shows how the design objects of two variants differ. At the top are the counts:

- **Added**: objects the second variant has and the first does not;
- **Removed**: objects the first variant has and the second does not;
- **Changed**: objects both have, with different values;
- **The same**: objects both have, unchanged.

Below is one row per object: its name, its kind, the change and the **Changed fields** (geometry, status,
stage, properties and so on). The **Show** dropdown shows one kind of change at a time.

Select a row and press Enter, or double-click it: the application switches to the variant that holds the
object (the second one; the first one for a removed object), selects the object and flies the camera to it.

## Status, stage and properties of a design object

When you select a design, the Inspector shows three more sections below its usual fields:

- **Status**: Existing, New, Modified or To be removed.
- **Stage**: the construction stage the object is built or removed in, or **No stage**. The button **…**
  beside it opens the **Stages…** dialog.
- **Properties**, under **More properties**: the object's classification, material, manufacturer and product type, and the user
  properties it has. A yes/no property is a check box, and a number shows its unit after the field.

A change of the status or the stage is saved as soon as you choose it. A property is saved when you press
Enter or leave the field; a check box is saved at once. Escape puts the saved value back. If the application
refuses a value, the field shows the saved value again and the reason shows under it in red.

The stage of a rule that places objects (an array, the masts of an overhead line, a stop's platforms) is
also the stage of the objects it places, now and whenever it places them again. An object given a stage of
its own afterwards keeps it until you set the rule's stage again. One **Undo** takes the whole change back.

An imported alignment and a context object (a building, a wood, water) have none of these sections.

### The Stages dialog

The dialog lists the construction stages in order, with the number of design objects in each:

| Button | Does |
|---|---|
| **New…** | Asks for a name and adds a stage at the end |
| **Rename…** | Asks for a new name |
| **Up**, **Down** | Moves the selected stage one place earlier or later |
| **Delete…** | Asks first. When the stage has objects, you choose the stage that receives them, or **No stage** |

Each action is one change in the history.

## Keyboard

- F6 moves to the bottom dock; the tab bar has the focus, and the Left and Right keys switch the tab. Tab
  moves into the History list, where Up, Down and Enter work.
- Every dialog of this chapter closes with Escape, and the focus goes back where it was.
- Ctrl+Z and Ctrl+Y undo and redo outside text fields; in a text field they act on the text.

---

Previous: [Starting a design](13-starting-a-design.md) · [Contents](index.md) · Next: [The profile editor and the
plan view](15-profile-and-plan-view.md)
