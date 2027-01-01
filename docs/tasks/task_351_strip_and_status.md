# T-351 The strip along the line and the status bar

Part 5 of the approved main screen (ribbon, 2026-12-31). The approved picture shows the strip of the COYPU manual in the bottom
panel: the curvature on a zero line, the stations as rings, the speed under it, one cursor, and the stations' names. Before this
task the bottom panel drew the speed over time.

## Contract

- **The strip** (`TimelineScrub`) runs over the chainage of the run, always growing to the right.
  - The curvature comes from the baked frame table (`AlignmentTable.curvature_column`), the speed from the baked run. The client
    calculates neither. Right curves are above the line, left curves below.
  - A press or a drag seeks to the time the train is first at that chainage. The keys and their steps do not change.
  - The static content is built once per bound run. A frame of play moves only the cursor.
  - Names that do not fit are left out. The first and the last stay, and each ring's tooltip has its name.
- **The row of the tabs** holds, on the tab *Ride*, the transport, *km*, *v*, *t*, the rate, and a button that opens the train, its
  filter, the loop and the level crossings.
  - Where the tabs do not fit, the last ones move to the menu *More*. The chosen tab is always in the row.
- **The status bar**: saved or not, the coordinate system, the variant, the train, the message, the sources, and how many
  issues are open. The train opens its choice, the issues their list.
  - The project, its path and its tracks are in the tooltip of the project's name in the header.
- No command, shortcut, setting or file format changes.

## Acceptance

- The tests of the timeline bar, the keyboard walkthrough, playback and tour pass, with the new places and texts.
- `test_line_strip.gd`: the curvature's sides and its points, the speed's zero at a stop, a run against the chainage, names that do not overlap.
- Pictures at 1280 × 720 and 1600 × 1000, light and dark, in Czech.

## Decisions

- No *Stage* in the status bar: Builder has no choice of a stage for the 3D view, so the item would say nothing true.
- The word *View* is no longer in the status bar. The edge of the focused region says the same.
- In the Sandbox style, which has no header, the project's name stands in the status bar.
- Where the panel is narrow, the row leaves out the whole time, the time, the speed and the chainage, in this order. The buttons stay.
- The strip takes a run's chainage as growing or falling throughout, as `RunTable.time_at_station` does.
