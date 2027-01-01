# T-347 Header and ribbon of the approved main screen

**Status:** in review · **Depends on:** T-345, T-346 · **Area:** client (`coypu_shell`, `coypu_tour`, the addons that bring ribbon commands)

The first part of the main screen Jakub approved on 2026-12-31 (proposal 1, "Ribbon, as in the manual"). The minimap, the command field,
the side panels and the strip along the line follow as their own tasks. Every part works alone.

## Goal

The top of the window is one header row and one row of commands, as pages 13 to 16 and 33 of the COYPU manual draw them. Six tabs instead
of eight, one icon above one name, hairlines between the groups, and less used commands in menus. No command disappears, no shortcut
changes, and no command does anything else than before.

## Contract

1. **Header.** Builder's sign, "COYPU Builder", the tabs as text with a line under the open one, the project's name, Undo and Redo.
2. **Tabs.** `home` Project, `construct` Track and junctions, `model` Model, `review` Review, `animate` Run, `drawings` Drawings. The ids
   stay; `junctions` and `equip` go, their commands stand in `construct` and `model`.
3. **`RibbonRows.tabs()` is the one place of the arrangement**: per tab its groups, per group its entries. An entry is a command's id, a
   *split* `{front, more}` (a press runs the front command, the arrow opens the rest), a *menu* `{menu, of}`, or a *copy* `{copy}` of a
   command that stands on another tab.
4. **`RibbonMenu`** lists commands whose own buttons stay the one holder of their state: name, enabled or not and why, on or off. A choice
   does what a press of that button does. It also lists the choices of an `OptionButton` (rule packs, price lists, variants, families).
5. **`Ribbon.add_group(group, holder)`**: another addon brings its commands as `holder.ribbon_controls() -> {id: Control}`; `RibbonRows.tabs()` says
   where they stand.
6. **`Ribbon.stand_in(control)`** gives the control the user sees for a command: its button, or the menu that holds it. The tour points there.
7. A row that is wider than the window moves its last entries into "More ▾".
8. **Cameras and "View ▾"** stand at the top left of the 3D view (`Ribbon.view_bar()`), with the look, the overlays and the source
   boundaries in the menu. Keys 1 to 4 and V stay. Plan stays a command, on the tab Track and junctions.
9. **Select** ends the tool that is on, as the start of another tool does, and is shown as on while none is.
10. **A junction tool chooses a family of its own kind** when the chosen family is of another, so Turnout, Crossover and Diamond can always
    be pressed when the project knows a family for them. It takes the family it used last, else the first of the design's mode.
11. Enter VR stands at the right end on every tab. Help is the last command of Project.
12. The dark floating style (Sandbox) keeps its single row, with the same six tabs.

## Decisions

- *Save* and *Open* are split buttons, so saving stays one press. The approved picture shows only the arrow beside the name.
- "Vzhled" from the picture is not here yet: it comes with the choice of the theme. An empty button would mislead.
- The command field of the header comes with its own task.
- The group names under the row are gone, as in the picture. The hairlines keep the groups.
- The button keeps the name "Trakční vedení", as in the menu, the dialog and the manual. The picture had the shorter "Trakce".
- The view bar counts as covering the view for lessons and placement cards. A flight to an object centres it in the whole view when
  only the bar is over it, as before.
- In the plan the map in the corner keeps its room: the bar takes the place that was kept for the plan's furniture.
- The ribbon takes no keyboard focus, as before. The command field (T-348) will reach every command by keyboard.
- *Export ▾* also lists the exports of other tabs, because a person looks for them there.

## Acceptance

- Every command of the eight old tabs is reachable; a test compares the ids with the old list.
- Each tab fits 1280 px in English and Czech in both styles, with nothing cut off.
- Disabled commands say why, also in a menu. Without a project only the commands that work without one can be pressed.
- The lessons and the user manual name the new places, in both languages.
- Pictures before and after in light and dark, 1600 × 900 and 1280 × 720.
