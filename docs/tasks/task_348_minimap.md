# T-348 Minimap of the approved main screen

**Status:** in review · **Depends on:** T-347, T-328 · **Area:** client (`coypu_navigation`, side cards and settings of `coypu_shell`)

The second part of the main screen Jakub approved on 2026-12-31: "Also add the minimap (like today) - it can be expandable (after hover, with
possibility to pin it somewhere or leave it open)", closed until it is pointed at.

## Contract

1. **Closed**, the map in the lower right corner is 150 px wide: the tracks, the place and the direction of view, and the chainage under it.
2. **It opens** to the card "Map and ride" when the pointer rests on it, when it is pressed, and when the keyboard reaches it (F6). It
   closes a moment after the pointer or the focus has left. It does not open while a mouse button is held: a view is being turned then.
3. **The card**: the title, zoom in, zoom out, more (…), the pin; the map with its scale; the chosen figures, name left and value right,
   two to a line; one sentence about the stop.
4. **The pin** opens a menu: *Keep open here*, *Pin to the right panel*, *Pin under the layers*, *Close when the pointer leaves*. The choice
   is kept in the user settings as `pin` of the section `navigation` (0 to 3; 0 closes by itself). Settings of older versions stay valid,
   and an older version ignores the new line.
5. In a panel the map is a side card (`SideCards`), under the Inspector or under the Layers.
6. **N** hides the map and shows it again, wherever it is pinned. Hidden, only its button stays in the corner, as before.
7. While a tool needs the view, the map in the corner is its button, as before. Pinned to a panel it stays.
8. The figures come from `LiveFigures` as before. Nothing is calculated here, and a value that does not exist is a dash.

## Decisions

- The default is closed, also for people who had the large card: that is what was approved. One choice in the pin menu brings it back.
- Turning the map with the view and hiding it moved from buttons into the menu "…", as the approved card has four buttons.
- The arrow to the north shows only when the map turns; otherwise north is up.
- The chainage stays among the figures (the picture has it only on the closed map), beside the words that say whose figures they are.
- The panel in VR keeps its own form.
- The command *Save As…* takes the icon `save-as` of the manual, added there on 2027-01-01 (commit 5e8b120, still version 1.0.0).

- In the floating style the left column of side cards starts under the camera buttons. Otherwise a map pinned there would cover them. This
  also moves the library and the quantities when they stand there.
- The scale has a plate only over imagery, where it could not be read otherwise.
- Opened by its button while a tool works, the card folds again when the pointer leaves it.

## Acceptance

- Both styles at 1280 × 720 and 1920 × 1080: closed, open and pinned, inside the free part of the view or the panel, nothing cut off in Czech.
- The pin and the figures are kept for the next start.
- Everything can be done by the keyboard.
