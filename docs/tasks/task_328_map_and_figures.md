# T-328: A map and live figures, on the desktop and in VR

**Milestone:** P4.M4. **Depends on:** T-313, T-325. **ADR:** 0007, 0012, 0026. **Beside it:** T-326 (VR repairs), T-327 (the driver's cab, whose
display reads this task's source) and T-340 (the table) work in `coypu_xr` too, so shared files get small changes only.

In the 3D view one sees a stretch of track and not where on the line it is, which way one looks, or what the track does there. The numbers
exist (the clock and the speed in the timeline, the curvature, the cant and the gradient in the baked tables), but nowhere together, and in VR not at
all. After this task the user always knows where they are, which way they look and what the track does there, in VR and on the desktop.

## Contract

1. **Cant deficiency is baked by the backend.** `run.get` carries one more float32 blob, `cant_deficiency` [mm], one value per row:
   `C·V²·|κ| − D` with the track's own cant `D` and cant base, `C = 11.8` at 1500 mm. Positive is a deficiency, negative an excess. It is left
   out when the project does not hold an alignment for the run. The client interpolates it as the other columns and calculates none.
2. **One source.** `LiveFigures.now() -> FigureSet` gives every figure of one place: the train, or the nearest place on the track to a point.
   The desktop's card, the panel in VR and later the cab's display read it; none has numbers of its own. A value that does not exist is NAN
   in the set and a dash on the screen.
3. **The figures.** Chainage, speed, acceleration, gradient, curve radius with its direction, cant, cant deficiency or excess, permitted speed,
   next stop with distance and time, height, coordinates. The user chooses which show. The choice is one for the desktop and VR, and it is kept.
4. **Whose figures.** *Automatic* (the default): the train's while the view rides with it or follows it, else those of the nearest place on the
   track. *The train* and *My place* fix it. In VR, walking and at the table are the nearest place; the cab is the train.
5. **The map** (`NavMap`, one control for both): the tracks and roads, the stops, the structures, the trains, the user with the direction of view,
   north and a scale bar, over the project's imagery where there is some, with its attribution. It zooms, is dragged, turns with the view or
   stays north up, and is hidden and shown. A click or a point on it moves the view there.
6. **On the desktop** the map and the figures are one card in the lower right corner of the 3D view; hidden, a small button stands there. **In VR** they are a
   page of the panel, *Map*, beside *Go*, which *Put it here* places in the room with the rest of the panel.
7. **Where a click goes.** Desktop: the orbit camera holds the place; the plan is moved; in the cab a click on the train's track sends the train there, and off it the orbit camera goes. VR: walking, the user stands there (beside the
   track when it is on the line); in the cab the train goes there, and off its track the user stands there on foot; at the table the model's middle does. In no mode the walk begins there.

## Limits

- ADR 0026: nothing moves the view but the user; the map is drawn in 2D and renders no second picture of the scene. The panel's texts are at least
  1.0° high and its targets 2.5° wide.
- No request in every frame: imagery and permitted speeds are asked for once, when the map or a figure first needs them. Imagery comes one tile at a time, only while the map is seen, and is kept in a bounded store.
- The nearest place is found without a walk over all rows of the table.
- Figures along the track are given as the train travels (a climb is positive, left is the driver's left). Of a place without a train they are along
  the increasing chainage.

## Acceptance criteria

1. The baked column against the formula by hand: both turns, two cant bases, a straight with cant, a stand, a station past the end; over the wire against the track's own columns.
2. The figures against a track worked by hand: both directions of travel, before, at and after a stop, a straight, a run without the column, a stale run, no run,
   no track. The nearest place equals that of a full search on a line that crosses itself.
3. The map: a point goes to the screen and back in both orientations and at every zoom; a click calls with the place it lies on; the user outside the map shows at its edge.
4. The choice of figures, the zoom, the orientation and whether the map shows are kept over a restart.
5. Live on the Kralupy line: the card follows the run, a click moves the view, and in VR a point on the map moves a walking user, the train and the table.
6. Pictures of the desktop (both styles, both languages) and of the panel through the mock's eye, looked at. Budgets: the panel's page within ADR 0026.
7. The manual (chapters 4, 5 and 30, en and cs), the checks for a headset, ADR 0026 and the table of the addons say what is built.

## As built

- The addon is `coypu_navigation`. `Navigation` holds the model of the project (`NavModel`), its imagery (`MapImagery`), the figures (`LiveFigures`) and
  the user's choices; `NavigationCard` and `coypu_xr`'s `XrMapPage` are two views of it. The composition root joins them (`client/scene/navigation_wiring.gd`).
- **For the cab's display (T-327):** read `navigation().navigation().figures`: `now()` for what the user chose, `of_train(playback)` for the train whatever the
  view shows. `FigureText` writes a figure in the user's language.
- The permitted speed is `speeds.get`'s, for the cant design tier of the bound run and else I100, and never above `design.get`'s line speed. A track without computed speeds has a dash: its line speed alone would overstate what a sharp curve permits. The backend calls
  computed speeds stale after any change of the document, so the ones read are kept until the track itself changes, and stale ones are not taken.
- The backend chooses the cant of the deficiency and says which in `run.get`'s `cant_source`: `track`, the track's own; `design`, for a track without
  cant anywhere, the one designed for the run's tier (`cant_tier`) by a compute that is not stale, which the blob `cant` then holds; `none`, no cant.
  The card shows the designed cant for both figures and marks them. A place without a train shows the track's own cant. After a compute `LiveFigures`
  reads the bound run anew if it was without cant.
- *The train* takes its figures of the track from the project's table, not from the one it was bound with. While that table is missing after an edit they are
  dashes, and `LiveFigures` asks for it once if it does not come within a second. Speed, acceleration and stops are the run's; when the backend calls the run stale,
  or its track has other curves, cant or gradients than when it was bound, the title says *(stale run)*.
- A run's column belongs to the track it was read with. When an edit changes the curvature or the cant, the figure is a dash until the run is bound again; `Session` drops the run tables of a changed track, so the run is then read anew.
- At the end of a run the train stands at its last stop when that lies within 2 m.
- **Chainage breaks are left out.** The figure is the absolute station, against ADR 0015 §5, as in every other readout of the client. The drawings take the breaks in
  the backend (`displayed_station`). The client gets them only in `alignment.bands`, which samples the terrain and is read for the one track of the profile or the plan. What is
  missing: the breaks beside each track's frame table, and one function for every chainage the client writes.
- The map stands around the centre of the desktop's view, not around the eye, which can be kilometres away; the eye is drawn where it is, or at the map's edge.
- Imagery is read from the terrain's own list. When the map would need more than 40 tiles, it shows the lines alone.
- The desktop's card leaves the framing of a fly-to as it was: `UiShell.free_view_rect()` does not count it, `view_exclusions()` does. Where the view is low, the
  figures stand beside the map; where there is no room, a button stands in the corner and offers fewer figures.
- While a tool takes the pointer in the 3D view (the radial menu's guard), the card folds to its button, so that it never lies over what one has to click.
- In the cab on the desktop the card stands in the upper right corner when it ends over the desk (`CabRide.desk_top`) and leaves the middle half of the view's
  width free; the map gets smaller for that, down to its least size. Else it folds to its button, in the same corner. It follows the user's looking round. What the
  user opens or closes in the cab holds for the cab until the app's scene is made anew, and is not written to the settings.
- The card of the tutorial (T-323) goes round the map's place, folded or not; where it has no other place the map folds. The tutorial's small button stands over the
  card in the cab.
- **N** is the map's key, and the card is a focus region (F6).
- In VR a jump to a far place can come before its ground is loaded. The user stands at the height of the nearest track, and steps on the ground when it
  comes, unless they have jumped on (`XrMapJump`). Only the height changes then, so who has walked meanwhile stays there.
- The credit of the imagery stands under the map in VR, on as many lines as it needs; the map gives way. Up to four lines fit under the map's buttons (about 120 characters).
- The card and the panel's page put the figures into words when `LiveFigures` has made a new set, and the credit when the map's ground is drawn.
- The panel's tabs have smaller text (1.0°) and share the row by the length of their captions, to make room for the fifth.
- Pictures: `client/tools/capture/scenarios/navigation_1280.json` and `navigation_vr_1280.json`, each with a Czech twin.

## Out of scope

The cab's own display (T-327). A map with a base map's vector layers. A route or a search on the map. Junctions on the map.
