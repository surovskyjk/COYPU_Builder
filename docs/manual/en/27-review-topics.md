# 27. Review topics

[Contents](index.md) · [Česky](../cs/27-review-topics.md)

A review topic is a note about the design that is kept in the project: a title, a status, who should look at it,
the objects it is about, the view it was written in with a picture of that view, and a thread of comments.
Topics are exchanged with other BIM tools as BCF files, so a reviewer who works in another program can read them,
answer them and send them back. Topics are not part of a variant: every variant shows the same topics.

## The Topics group

The **Review** tab holds the **Topics** group after the **Checks** group:

| Button | What it does |
|---|---|
| **Add topic** | Takes the current view and opens a small dialog for a new topic. |
| **Topics** | Opens or closes the review panel. The number on it is the count of open topics. |
| **Import BCF…** | Reads a BCF file into the project. |
| **Export BCF…** | Writes topics, and optionally the open check issues, to a BCF file. While an export runs the button shows its progress, and a press cancels it. |

## Adding a topic

Select the object the topic is about, set the view so that it shows what you mean, and press **Add topic**. The
view is taken at that moment: the camera of the 3D view, or of the plan view when the plan view is shown (an
orthogonal camera), and a picture of it, at most 1920 pixels wide. The dialog shows the picture and asks for:

- the **title** (required);
- the **type** (Issue, Request, Comment, Clash or Remark) and the **priority** (Low, Normal, High or Critical);
- the **labels**, separated by commas;
- the **description**, the **assignee** and the **due date**, written as year-month-day, for example 2027-03-31;
- **your name**, which every topic and comment you write carries. It is kept for the next time. Without a name
  your topics carry "unknown".

**Attach the selection** adds the selected object to the topic as its component; clear it to add none. **Add
topic** sends the topic with its picture. One **Ctrl+Z** removes it again.

## The review panel

**Topics** opens the panel under the **Inspector**; in the Sandbox style it floats left of the Inspector. Its top
part lists the topics, newest first. Each row has a dot in the colour of the status, the title, the number of
comments, the type, the priority and the date of the last change. The lists above it show only one status or one
label, and the field beside them finds a part of a title. Select rows and press **Delete** to delete topics; one
Ctrl+Z brings them back.

Click a row, or press **Enter** on it, to open the topic below the list:

- **The fields.** Edit the title, the type, the status, the priority, the labels, the assignee, the due date and
  the description in place. An edit is saved when you press Enter or leave the field, and each saved edit is one
  step of the history, so Ctrl+Z undoes it. Clear the assignee or the due date to remove it.
- **Components.** The objects the topic is about. Click one to select it and fly to it. A component a BCF file
  named but this project does not hold is shown greyed as its IFC GlobalId; its tooltip says that no object of
  the project has it.
- **Show issue.** A topic made from a check issue has this button: it opens the issue list at that issue.
- **Viewpoints.** A picture for each view the topic keeps. Click one to go to that view (see below).
- **Comments.** The comments in the order they were written, each with its author and time. A comment written
  with a view has **Its view**, which goes to it.
- **Add comment.** Write in the field and press **Add comment**, or **Ctrl+Enter**. With **With the current
  view** checked, the current camera and its picture are added to the comment as a viewpoint.

## Going to a viewpoint

A click on a viewpoint shows its camera: a perspective camera in the 3D view, which then stands where the camera
stood and looks the same way, an orthogonal one in the plan view, centred under it at its scale. The first
object of the viewpoint is selected, and the topic's picture is shown in a corner of the view to compare with
what the project shows now. Press **Esc** to return to the view you had before and close the picture.

The 3D view's orbit camera does not roll and does not look up from below the horizon or straight down, so a
camera from another program that does is shown as near as the orbit camera can come.

## Keyboard

The panel is a focus region (see [Keyboard](11-keyboard.md)): **Tab** and **Shift+Tab** move between the list,
the fields and the comment field. **Enter** on a row opens it, **Ctrl+Enter** in the comment field sends the
comment, and **Esc** returns the keys to where they were before the panel took them.

## Importing a BCF file

**Import BCF…** reads a `.bcf` or `.bcfzip` file of BCF 3.0. The import is one step of the history: one Ctrl+Z
undoes all of it. The status bar then says how many topics were added, updated and left unchanged, and how
many comments and viewpoints were added. A topic the project already holds is updated when the file's copy is
newer, and comments and viewpoints are added, never removed. Components are matched to the project's objects by
their IFC GlobalId, the one the IFC export writes; the count of those that name no object of the project is
reported too. A picture that is not a PNG of at most 15 MiB is left out and counted.

## Exporting a BCF file

**Export BCF…** opens a dialog:

- **All topics** or **The selected topics** (the rows selected in the panel);
- **Include open check issues**: each issue of the newest check run that is not accepted is written as a topic of
  its own, with the view of its stations. The same issue always gets the same topic, so a reviewer's answer comes
  back to it;
- the file, typed or chosen with **Browse…**. A file that exists is replaced only after you confirm.

The export runs in the background; the **Export BCF…** button shows its progress and cancels it when pressed. A
cancelled export leaves no file. The file is BCF 3.0. Positions are written in the project's coordinate
reference system, so the cameras land in the right place in any program that reads the IFC export of the same
project.

## Pictures

A topic's picture is a PNG of the view, at most 1920 pixels wide. A picture larger than 15 MiB is not sent, and
the status bar says so. The pictures are kept in the project once, however many topics show them.

---

Previous: [Quantities and cost](24-quantities-and-cost.md) · [Contents](index.md) · Next: [Presentation and
output](28-presentation-and-output.md)
