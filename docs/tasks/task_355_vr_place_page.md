# T-355 The page Place of the panel in VR, for a try in the headset

The manual asks for one VR panel as a proposal that is judged in the headset (Builder, "VR"). This is that panel, working, on its own branch.
Until it is judged in a headset it is a proposal, and no other page is rearranged.

## Contract

- **Choosing a place**: the page "Go" becomes "Place". It shows the line as a strip (`XrLineStrip`): the curvature on a zero line with right
  curves above, the stops as rings with their names, the train as a triangle under the line, and a handle. A press or a drag of the ray
  moves the handle; a press near a stop or on its name
  takes the stop, and a thin line joins each name to its ring. Above the strip stand the chainage, the stop or the two stops it is between,
  and the train's speed and chainage. **Go here** is the page's one main button, and nothing moves before it is pressed.
- **The handle** stands with the train until the user points. After Go here in the cab it goes with the train again.
- **The list and the number pad** are second ways, each a page opened from Place. The list shows five places at a time.
- **The ways and the playback** keep their buttons, names and meaning: Cab, In front, Walk, Table; Play, slower, faster.
- **Sizes**: a text has 1.2°, only notes have 1.0°, a target has 2.5° (`CoypuTokens.VR_*`). The tabs and the buttons of the places become texts.
- **States**: chosen is the soft fill with the accent's line, pointed at is a line in the ink, the main button is filled. A warning at the
  foot has its triangle.
- Nothing is calculated here: the curvature is the frame table's, and the chainage and the speed are the playback's.

## Acceptance

- `test_vr_place_page.gd`: pointing, dragging, a stop, the handle and the train, no line, the names, the way to a page without a tab.
- `test_vr_first_use.gd`: every target, every caption in English and Czech, and every page's height. `test_vr_tour.gd` takes its tour through it.
- Pictures of the panel itself in Czech. The simulated headset of the capture scripts does not run without a graphics card.

## Decisions

- The manual's picture puts "Go here", "Cab" and "Table" in one row. Here a row holds one kind of thing: where, how to see it, and time. So
  all of today's commands stay on the page.
- "Put it here" stays in the row of tabs, and Recentre and Leave VR at the foot, as now.
- The page says the two stops a place is between, not the distance to the nearest one: the client calculates no track values.
- A note after 20 minutes, which the manual wants too, is new behaviour and is not part of this.
