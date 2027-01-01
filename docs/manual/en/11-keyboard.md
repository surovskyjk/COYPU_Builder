# 11. Keyboard

[Česky](../cs/11-keyboard.md) · [Contents](index.md)

Every part of the window can be reached from the keyboard. The window has these **focus regions**, and at any
moment one of them holds the keys. The view is the default.

| Region | How to reach it | What it holds |
|---|---|---|
| **View** | Escape, or a click on the 3D view | The transport, the camera keys and the view keys |
| **Layers** | F6 | The layer tree and the opacity slider |
| **Inspector** | F6 | The fields and buttons of the selected object |
| **Ride** | F6 | The tabs under the view, and on **Ride** the transport buttons, the rate, the button for the train, and the strip |
| **Map** | F6 | The buttons of the map and of its figures, while the map or its button is shown |
| **Start** | F6 | The buttons of [the start card](02-quick-start.md#the-start-card), while no project is open |

F6 moves the focus to the next region and Shift+F6 to the previous one; the order wraps at both ends. The
focused region has a thin outline, also the view while it has the keys.

Tab moves between the controls of the region the focus is in, and it wraps at the end. Tab never leaves the
region. Escape returns the focus to the view from any region, and a click on the 3D view does the same.

## Keys by region

**View.** These act only while the view has the focus.

| Key | Does |
|---|---|
| Space | Plays the run, or pauses it |
| Left, Right | Steps the run back or forward by 1 s |
| Shift+Left, Shift+Right | Jumps back or forward by 10 s |
| Ctrl+Left, Ctrl+Right | Goes to the previous or next stop |
| Home, End | Goes to the start or the end of the run |
| `[`, `]` | Slows down or speeds up the playback rate |
| 1, 2, 3, 4 | Orbit, Wayside, Cab, In front camera |
| F | Follows the train with the camera; in the cab and in front of the train, looks ahead again |
| V | Cycles the view mode (Realistic, Wireframe, X-ray, Diagnostics, Checks) |
| B | Shows or hides the source boundaries |
| N | Shows or hides [the map and the live figures](04-viewport-and-navigation.md#the-map-and-the-live-figures) |
| Menu key, Shift+F10 | Opens [the right-click ring](#the-right-click-ring) for the selection |

Delete and Ctrl+Shift+D also work from the Layers region (see below). The arrow keys step the run only in the
view. In Layers and Inspector they move the selection or the focus inside the region.

**Layers.**

| Key | Does |
|---|---|
| Up, Down | Chooses a row; the choice becomes the selection the Inspector shows |
| Enter, double-click | On an alignment row, flies the camera to the alignment's start; on other rows nothing happens |
| Space | Shows or hides the row's eye (a layer, or a terrain or imagery source) |
| Shift+Enter | On a row with a warning sign, opens the list of issues of that object |
| Left | Folds an open group; on a row under a group, selects that group |
| Right | Unfolds a group that is folded |
| Delete | Removes the selected source, after asking |
| Ctrl+Shift+D | Opens the data sources panel, when the status bar shows its button |
| Letters | Type-ahead: selects the next row whose name starts with the letter |

A group you folded stays folded when the tree is rebuilt. The keys that move the run in the view (the arrows,
and Space as play) do nothing while Layers has the focus.

**Inspector.** Tab moves between the fields and buttons. Enter commits a text field. Escape abandons the
edit in progress and returns the focus to the view. F6 leaves a text field and discards what was typed in
it; press Enter first to keep the change.

**Ride.** Tab moves between the transport buttons, the rate list, the button **Train, loop and level crossings** and the strip.
On the strip, Left and Right step the run by 1 s. Enter on the button opens the choice of the train, the filter and the loop; Tab
moves between them and Escape closes them. On the run picker, Enter opens the list, Up and Down choose a run, and Enter confirms. The tables of the **Timetable** tab have
[keys of their own](39-timetables.md#typing), as a spreadsheet has.

## File, undo and settings shortcuts

These work in any region, except while a text field has the focus or a dialog or menu is open. **Ctrl+K** works from a text field too.

| Key | Does |
|---|---|
| F1 | The [manual](02-quick-start.md#the-start-card), from any window |
| Ctrl+K | [The command field](04-viewport-and-navigation.md#the-command-field): finds commands, objects, stops and chainages |
| Ctrl+N | New project |
| Ctrl+O | Open a project |
| Ctrl+S | Save the project |
| Ctrl+Shift+S | Save the project as |
| Ctrl+Z | Undoes the last change |
| Ctrl+Y, Ctrl+Shift+Z | Redoes the change you undid |
| Ctrl+I | Import sources |
| Ctrl+E | Export the envelope |
| Ctrl+, | Settings |
| M | The measure tool (see [Measuring](23-measure.md)) |
| Ctrl+Shift+P | Shows the Sheets page, or the 3D view again (see [Drawings](25-drawings.md)) |

On the Sheets page, Ctrl+0 frames the whole sheet, and Ctrl+= and Ctrl+- zoom in and out. The mouse wheel zooms
about the pointer, and the middle button, or Space with the left button, pans the sheet.

While a dialog or a menu is open, F6 does not move the focus, and the view keys do nothing. Close the dialog
or menu first.

## The right-click ring

Right-click in the 3D view, or press the **Menu** key or **Shift+F10**, to open it
([chapter 4](04-viewport-and-navigation.md#the-right-click-ring)). While it is open it takes every key.

| Key | Does |
|---|---|
| Right, Down | The next icon, clockwise |
| Left, Up | The previous icon |
| Enter, Space | Chooses the icon, or opens its own ring |
| 1 to 8 | Chooses the first to the eighth icon, clockwise from the top |
| Backspace | Goes back from a second ring |
| Escape | Closes the ring |

## Good to know

- A click on a transport button or on the strip does not take the keys from the view. After such a click
  the arrows and Space still act on the run.
- A click on a Layers row or eye, or on a control in the Inspector, moves the focus into that region. A click
  on the 3D view, or Escape, brings the keys back to the view.

---

Previous: [Troubleshooting](10-troubleshooting.md) · [Contents](index.md) · Next:
[Editing an alignment](12-editing-an-alignment.md)
