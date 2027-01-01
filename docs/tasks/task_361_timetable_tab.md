# T-361 The Timetable tab as in the COYPU manual

The last of the three tabs under the 3D view that Jakub approved in pictures on 2027-01-01. Until now its twelve controls took three rows
over the table at 1280 x 720, so that only three stops were in sight.

## Contract

- **One row** over the table: the switch *Line* / *Vehicle*, the line, its direction, the days, the command used most (*Add trips…*, or
  *Make duties…* for the vehicles) and the menu *⋯*. *In a window* stands in the row of the tabs (`tab_head()`, see T-359).
- **The menu** has every other command: the submenus *Timetable*, *Line* and *Trips*, then *Show as trains…*, and what is shown: the issues,
  arrivals and departures, vehicles and notes, the own window. What does not apply now is disabled, so each command keeps its place.
- **The table** is the same `SheetGrid`. A refused text has the sign of an error before it, on the soft ground of an error, in ink.
- **The line under the table** has the reason or the description of the cell, the button *Issues* while there are any, and the trips, the
  vehicles and the vehicle hours. The day, the duties and the kilometres are in its tooltip.
- `TimetablePanel.tabs()` is now `tab_button(index)`; the tutorial points at it. No shortcut, file format or calculated value changes.

## Acceptance

- The tests of the timetable, its live test and the tutorial's lesson *Trains and timetables* pass.
- New tests: the switch, every command in the menu, the way to the first line, the issues under the table, one row in 660 px.
- Pictures at 1280 wide in light and dark, in Czech and German, in the dock and in the window.

## Decisions

- The choices shorten with an ellipsis where the room is narrow. The number of the line is always in sight.
- A list of issues has the sign of each issue, and the button the sign of the worst.
- In a wide dock and in the window the list of issues opens by itself, as before.
