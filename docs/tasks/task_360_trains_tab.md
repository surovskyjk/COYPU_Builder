# T-360 The Trains tab as in the COYPU manual

The second of the three tabs under the 3D view that Jakub approved in pictures on 2027-01-01. Until now the tab had a column of controls
on the right, with the lists of plans, tracks and trains one under another, and red rings in the diagram.

## Contract

- **The row of the tabs** holds the choice of the plan, *Edit…* and the menu *⋯* (`RunPlansPanel.tab_head()`, see T-359). The menu has
  *Make a plan…*, *Turn the axes*, the track the diagram shows when there are several, and *Delete the plan*.
- **The left column** has the followed train, how the line of each service is drawn, the places to look at and the time. The first three
  places are listed; *Show all* lists the rest. Each place has its time as a link, which moves the clock there.
- **The diagram**: a train that runs against the stationing (`RunTable.direction() < 0`) has a dashed line, all others a solid one. The
  followed train has a wider line. Places to look at have the warning sign instead of a red ring. The clock has a handle.
- The first two colours the backend gives a new plan are drawn as the accent and the ink of the look. Every other colour is drawn as it is,
  and the file keeps every colour.
- Without a plan a note says what a plan is, with the button *Make a plan…*.
- No command, shortcut, file format or calculated value changes. The moving clock still repaints nothing.

## Acceptance

- The tests of the plans and of the walk by keyboard pass.
- New tests: three places and then all, the links, the menu, the change of the track, the time, and directions told without colours.
- Pictures at 1280 × 720 in light and dark, in Czech and German, with the axes both ways.

## Decisions

- *Turn the axes* and the choice of the track moved into the menu, one click further than before, as in the approved picture.
- The time and its value share one line, so that *Show all* needs no scrolling at 1280 × 720.
- Four services are named at most; the tooltip of *and … more* has the others.
- *Delete* stays without a question, because Undo brings the plan back.
