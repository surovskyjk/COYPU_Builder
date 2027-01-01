# T-359 The Profile tab as in the COYPU manual

The first of the three tabs under the 3D view that Jakub approved in pictures on 2027-01-01 (Profile, Trains, Timetable). Until now the
tab had its controls and its legend over the drawing, its values in a column on the right, and seven bands under it.

## Contract

- **The row of the tabs** holds the controls of the chosen tab at its right end. A page of the bottom panel offers them with
  `tab_head() -> Control`, and `UiShell` places them, shows them only with their tab, and moves the tabs without room to *More*.
  On Profile they are the width of the window, the exaggeration and the bands; the factor shown and the speed tier when they apply.
- **The left column** names each row of the drawing and gives its values at the cursor, or at the pointer while it is over the drawing:
  - *Plan*: the radius in m and the side of the curve, *Transition*, or *Straight*, from `alignment.bands`.
  - *Rail and ground*: the rail, the ground, the gradient, the cut and the fill. Each has the line or the fill it is drawn with, so the
    column is also the legend. The gradient is the frame table's (`AlignmentTable`), or the band's while there is no table.
  - *Stationing*. A value that does not exist is a dash. The client calculates none of them.
- **The row Plan** (`PlanRow`) stands above the profile, over the same stations. Right curves are above the line and left curves below,
  as the manual wants it. The radius is written on the free side of the line.
- **The drawing**: the rail is a line in the accent colour, the ground a dashed line, cut grey, fill a light accent. No red and no
  orange. One cursor with a handle runs through both rows.
- **The other bands** are under the axis, each with its name and unit in the left column. While nobody has chosen, only *Plan* is shown,
  and all but the stations, which the axis has, while a design is edited. A saved choice holds for both.
- No command, shortcut or file format changes. `user://profile_panel.cfg` keeps its form; only the bands a person has switched are
  written from now on.

## Acceptance

- The tests of the profile, its bands, the tabs and the keyboard walk pass, with the new places.
- New tests: the sides of the curves, the values of the left column with and without data, the controls in the row of the tabs, the
  bands shown by default.
- Pictures at 1280 × 720 in light and dark, in Czech and German, and while a design is edited.

## Decisions

- *Ground − rail*, the source of the ground and the revision of the terrain left the column, which the approved picture does not have.
  They are in the tooltips of the ground's row and of the drawing.
- The line of the formation is drawn only where it stands clear of the rail, for example in the 1 km window.
- The name of the hatching (*no ground data*) is written in the hatched stretch. Beside the dash of the ground the left column says *no data*.
- The notes of a line without terrain and of an idealised profile stand under the axis, where they cover nothing.
- The exaggeration opens on *Fit*, and its button reads the factor shown, for example *≈ 70×*. At 10× the 5 km window is about 140 m
  high, so the line of the approved picture would be flat; the shape in that picture is about 45×.
- A radius is written only where its curve is wide enough for it. The left column has the radius of every curve.
- Beside a wide card of the left column the row has no room for the list of speed tiers, which is then left out.
- Somebody who has ever switched a band has a saved choice of every band, so they keep seeing the bands they had.
