# 4. The window, the cameras and the view modes

[Contents](index.md) · [Česky](../cs/04-viewport-and-navigation.md)

This chapter describes the parts of the window, the four cameras, the view modes and the **Settings**
window. The screenshots show the light theme with the panels beside the 3D view, which is how COYPU Builder starts.

## The parts of the window

![The main window with the ribbon at the top, the Layers panel on the left, the 3D view in the middle, the Inspector panel on the right, the Ride tab below the 3D view and the status bar at the bottom](../img/02-main-window.png)

| Part | Where | What it does |
|---|---|---|
| Ribbon | top | The commands, on the tabs **Project**, **Track and junctions**, **Model**, **Review**, **Run** and **Drawings**. Above them the project's name, **Undo** and **Redo**. Every button has a tooltip with its full name and its shortcut. |
| **Layers** | left | What the project holds, in groups with a visibility eye each: tracks and roads, junctions, structures, objects, the corridor, terrain, imagery and the other imported data, and labels. Below them the **Terrain opacity** slider. |
| 3D view | middle | The line, the train and everything around them. |
| **Inspector** | right | The properties of what is selected, in the **Layers** panel or in the view; with nothing selected, the project. |
| **Ride** / **Profile** / **History** | below the 3D view | Tabs; those that do not fit are in the menu **More ▾**. The first three: the run and its playback controls ([chapter 5](05-kinematic-playback.md)), the profile of the alignment over the ground ([chapter 6](06-terrain-and-imagery.md#the-profile-tab), and [15](15-profile-and-plan-view.md) for editing it), and the project's changes ([chapter 14](14-history-and-variants.md#the-history-tab)). |
| Status bar | bottom | Whether the project is saved, its coordinate system, the variant, the train, messages, and on the right the attribution of the terrain and imagery on screen and the number of open issues. |

The smallest window size is 1280 × 680 pixels.

### The ribbon

Click a tab to see its commands. An arrow **▾** in a name opens a menu, and an arrow beside a button holds the commands that go
with it. With the panels over the 3D view the tabs are one menu button that names the current tab.

| Tab | What it is for | Described in |
|---|---|---|
| **Project** | Files, importing and exporting, variants and the settings (see the next table) | this chapter and chapters 3, 6, 7 and 14 |
| **Track and junctions** | Designs, turnouts and other junctions, the corridor and the cross-section | [12](12-editing-an-alignment.md), [13](13-starting-a-design.md), [21](21-junctions.md), [22](22-sections-and-earthworks.md) |
| **Model** | The library, placing objects, labels, structures, systems by rule, cables, drainage and IFC | [18](18-library-and-placement.md), [19](19-structures.md), [20](20-systems.md), [37](37-cables.md), [42](42-drainage.md), [26](26-ifc.md) |
| **Review** | Checks, review topics, quantities and measuring | [17](17-checks.md), [27](27-review-topics.md), [24](24-quantities-and-cost.md), [23](23-measure.md) |
| **Run** | Computing runs, the train's livery, pictures and video | [5](05-kinematic-playback.md), [28](28-presentation-and-output.md) |
| **Drawings** | Sheets, and the model as a DXF | [25](25-drawings.md), [9](09-file-formats.md#the-model-as-a-dxf) |

**Enter VR…** ([chapter 30](30-vr-review.md)) is at the right end of every tab. The cameras and the **View ▾** menu are over the 3D
view, whichever tab is open.

The **Project** tab:

| Button | Beside it or in its menu | Shortcut | Described in |
|---|---|---|---|
| **New** | — | **Ctrl+N** | [Chapter 3](03-projects-and-alignments.md#saving-and-opening-projects) |
| **Open…** | **Recent**, **Open run…** | **Ctrl+O** | [Chapter 3](03-projects-and-alignments.md#saving-and-opening-projects) |
| **Save** | **Save As…**, **Pack…** | **Ctrl+S**, **Ctrl+Shift+S** | [Chapter 3](03-projects-and-alignments.md#saving-and-opening-projects), [chapter 38](38-working-in-a-team.md#packing-a-project) |
| **Import…** | **Import pack…**, **Import IFC alignments…** | **Ctrl+I** | [Chapter 6](06-terrain-and-imagery.md), [chapter 33](33-catalogue-packs.md#importing-a-pack), [chapter 26](26-ifc.md) |
| **References** | — | — | [Chapter 38](38-working-in-a-team.md#the-references-window) |
| **Export ▾** | the envelope (**Ctrl+E**), IFC, glTF, DXF, the setting-out table, the sheets, the quantities and the review topics | — | [Chapter 7](07-corridor-envelope.md) and the chapter of each |
| **Variants ▾** | the project's variants, **Variants…**, **Stages…** | — | [Chapter 14](14-history-and-variants.md#variants) |
| **Settings…** | — | **Ctrl+,** | [Settings](#settings) |
| **Help ▾** | **Find a command…** (**Ctrl+K**), the tutorial, the manual, **Connect a headset…** | — | [Chapter 41](41-walkthrough.md) |

When the window is too narrow for a tab, the last commands of its row move into **More ▾**. They come back as the window widens.

**Select** on the **Model** tab is on while no tool is. Click it to end the tool in use, as **Esc** does.

Shortcuts do not work while you type in a text field, while a dialog or a menu is open, or while a project is
being opened or saved.

### The command field

The field **Command, object or km** at the right end of the header finds things by their name. Click it, or press **Ctrl+K**, also while
you type in another field, and write a part of the name, with or without accents. With the panels over the 3D view there is no header, and **Ctrl+K**
and **Find a command…** in the **Help** menu open it.

| It finds | What Enter or a click does |
|---|---|
| A chainage, such as *km 6.363* or *6.363* | Shows the place on the selected track, or else on the one the view shows |
| Commands | The same as the command's button. At the right you read the tab and the menu where it is. |
| Objects | Selects the object as in the **Layers** panel, and shows where it is. Imported data is only selected. |
| Stops of the run that is played | Shows the place. The train and the time do not move. |

**Up** and **Down** choose another result. **Esc** clears the text, and a second **Esc** closes the field. A command that cannot be used
now is grey, and the line under the list says why.

### The status bar

From left to right:

- **Saved** (green), **Not saved** (grey) when the project has changes that are not in its file, or **Ready** (green)
  with no project or one that was never saved. While the backend is not connected it reads **Calculation service:** with
  *starting*, *connecting* or *reconnecting* (orange), *disconnected* or *failed* (red); see
  [Troubleshooting](10-troubleshooting.md). Hold the pointer over it to see the backend's version and
  protocol number.
- The coordinate system of the project, for example *EPSG:5514*.
- **Variant:** the variant you work in. Click it to open the **Variants** dialog.
- **Train:** the run that is played. Click it to choose another one.
- When a linked file changed or is not found: for example *1 reference changed*. Click it to see which one
  ([chapter 38](38-working-in-a-team.md#what-the-state-means)).
- A message field: *Saved …*, import results and error sentences.
- On the right, as soon as terrain or imagery is shown: the attribution of the data on screen, or
  *N data sources* when the sources have no attribution text. Click it, or press **Ctrl+Shift+D**, to open the
  **Data sources** window ([chapter 6](06-terrain-and-imagery.md#attribution-and-the-data-sources-window)).
- At the right end, after the checks have run: the number of open issues, for example *4 issues*, with *out of date* when the
  project has changed since. Click it to open their list ([chapter 17](17-checks.md)).

The name of the project is in the header, or with the panels over the 3D view at the left of the status bar. Its tooltip shows the file path, or *Not saved yet*, and the alignments with their length.

### The Layers panel

- Point at the row of a group, a source or a kind of objects and its eye appears; click it to hide or show the row. The eye beside **Tracks**, **Terrain** or **Imagery**
  hides or shows the whole group. The eye of something hidden is always drawn. Hiding a group is a view setting only; it does not change
  the project.
- Click a row to select it, for example an alignment, a bridge, a platform or a source; the **Inspector** then shows its properties.
- A warning sign at a row says that the checks found something about it. Rest the pointer on the sign to read what, and click it
  to open the list of issues of that object ([chapter 17](17-checks.md)).
- Point at a group heading and click the arrow at its right to fold or unfold the group. In a low window the terrain, the imagery and the labels
  start folded.
- Click a group heading to clear the selection; the **Inspector** then shows the project.
- Drag the **Terrain opacity** slider (0 to 100 %, in steps of 5 %) to make the terrain see-through.

The source rows, their eyes and the right-click menu are described in
[chapter 6](06-terrain-and-imagery.md#the-layers-panel-and-the-sources).

### The Inspector panel

The header says what is selected, its kind and its name. With nothing selected it shows the **Project**: **Name**, **File**, **CRS**, **Base point** and **Contents**
(the numbers of alignments, runs and sources). The alignment view is described in
[chapter 3](03-projects-and-alignments.md#looking-at-an-alignment), the source view in
[chapter 6](06-terrain-and-imagery.md#the-inspector-for-a-source). **More properties** opens further rows, such as
internal identifiers, the IFC class or the work breakdown; **Fewer properties** closes them again.

Each row has its name, its value and its unit. A value in a frame can be changed; a value on a grey ground only says what is.

Below the properties, **Checks** shows up to three open issues, those of the selected object first. Press the kilometre under an issue
to go there, and **All issues** to open the whole list ([chapter 17](17-checks.md)).

## The four cameras

Choose the camera with the buttons at the top left of the 3D view or with the keys **1**, **2**, **3** and **4**. All four
follow the train of the run; without a run, only **Orbit** is useful.

### Orbit (1)

The free camera. It turns around a point that follows the leading vehicle of the train with a slight delay.

| Action | Mouse |
|---|---|
| Rotate around the point | drag with the left button |
| Zoom in and out | mouse wheel; each notch changes the distance by the same share, so zooming works at 5 m as well as at 5 km |
| Move the view sideways | drag with the middle button; the shift is kept while the point goes on following the train |

The camera stays between about 1 m and 20 km from the point and never goes below the horizontal plane
through it.

### Wayside (2)

An observer who stands beside the track and watches the train pass: 8 m to the side of the track and 2.5 m
above the rail. When the train has passed the observer, the observer moves to a new place 300 m further along
the line.

![The Wayside camera: the track seen from beside it, with the train approaching in the distance](../img/04-wayside.png)

### Cab (3)

You sit in the driver's seat of the leading vehicle. Trains, locomotives, trams, trolleybuses, buses and service cars
each have a cab of their kind, with a windscreen, a desk, a seat and side windows. The view tilts with the vehicle, so
you see the cant in curves. A leading vehicle without a cab, such as a coach or a wagon, has no driver's seat: you then see the line from its
front without the train. Drag with the left button to look around. The mouse wheel leans you
in on what is in the middle of the view, to read the display; **F** looks ahead and sits back again. In the Sandbox style, where the
timeline floats over the view, you look a little further down, so that the keys of the desk stand above it.

![The driver's cab: the track through the windscreen, the desk with gauges, the driver's display, the list of stops and five keys](../img/04-cab.png)

**The driver's display** shows the values of the run at the train's place:

- the speed on a dial, with the permitted speed as a mark on its edge;
- the distance to what comes next: a lower permitted speed, or the next stop;
- a strip of the 4 km ahead with the gradients, the changes of the permitted speed and the stops;
- the chainage, the gradient and the time of the run, or the plan's time when an operating plan is played.

After you change the track, the gradients are at once those of the track as it is now, the same as on
[the map's card](#the-map-and-the-live-figures). The speed, the stops and the time stay those of the run you loaded, and **Run out of date** stands over
the dial.

The permitted speed is the track's: the one computed for the track ([chapter 5](05-kinematic-playback.md#the-speeds-band-in-the-profile))
for the cant design tier of the run, and never above the line speed of the design. It does not say that the run was computed with it: a run
imported from elsewhere may go faster. The dial therefore marks a speed as too high, in orange, only for a run that Builder computed for the
design as it is now. A run that is out of date has no permitted speed, nor has one whose tier has no computed speeds; the display then says
so. The gauges show the tractive and
braking force, when the run has forces, and the acceleration. The display is an illustration of what a driver
sees. It is not a certified display, and it is no proof of what a real one would show.

**The keys on the desk** work with a click. Point at a key to read its name and its position; each click moves it on
by one:

| Key | Positions |
|---|---|
| **Headlights** | off, dimmed, full |
| **Cab light** | off, on |
| **Wipers** | off, slow, fast |
| **Sun blind** | up, a little down, half down |
| **Display** | three steps of brightness |

Builder plays a run that is already computed. The power and brake lever therefore moves with the run and cannot be
moved by hand, and the emergency brake, the direction switch, the pedal and the radio are there only to be seen. The
head lamps light the track in the evening; by day you see no difference from the seat. A road vehicle has a steering
wheel, the driver's display and the keys, but no gauges, radio or list of stops.

### In front (4)

The view from a point 1.5 m in front of the train, 1.6 m above its floor. Nothing of the train is in the picture. Drag
to look around; **F** looks ahead again.

![The camera in front of the train: the track with nothing in the way](../img/04-front.png)

## The right-click ring

Click with the **right** button anywhere in the 3D view or in the plan view. A ring of icons opens around the
pointer with what you can do at that place. The middle of the ring names what you clicked, for example
*Track 1, km 12.345*, and selects it. Hold the pointer over an icon to read its name.

![The right-click ring on a track: the track's name and chainage in the middle, eight round buttons around it, and the name Cross-section here beside the button under the pointer](../img/04-radial-menu.png)

| You clicked | The ring offers |
|---|---|
| a track or its corridor | **Edit alignment** (or **Make an editable design…** for an imported track), **Add ▸**, **Cross-section here**, **Profile here**, **Line speed…** |
| a placed object | **Edit its values**, **Move**, **Duplicate**, **Array…**, **Delete** |
| a structure or a junction | **Edit**, **Delete**, **Cross-section here**, **Profile here** |
| a building, a tree or water of a source | **Hide this object**, **Override height…** |
| the ground | **Add ▸**, **Measure from here**, **View from here** |
| anything | **View ▸**, **New review topic here…**, **Snapshot** |

- **Add ▸** opens a second ring: a signal, a mast, a sign, a platform or a structure at the station you clicked,
  or a tree on the ground. **From the library…** offers everything else. One click adds the object, and
  **Ctrl+Z** takes it away again. A signal, a mast or a sign stands to the right of the track; click more than
  2 m beside the axis to choose the place yourself.
- **Move** picks the object up: it follows the pointer until you click. **Esc** leaves it where it was.
- **View ▸** frames the place, shows its properties, copies its coordinates, hides its layer, or shows that
  layer alone. Then **Show the other layers again** is in its place.
- **Snapshot** writes a picture of the view at once, with no window to fill in. It goes into the results folder
  of the **Output** panel, or into your pictures while you have not chosen one. The status bar shows its path.
- A dimmed icon cannot be used there. Its name says why.

Click the middle to go back from a second ring. A click outside the ring, a second right click or **Esc**
closes it. You can also hold the right button, move towards an icon and release. A right **drag** opens
nothing, and while you draw, place or measure, the right button belongs to that tool. The keys are in
[chapter 11](11-keyboard.md#the-right-click-ring).

## View modes

The menu **View ▾** beside the cameras names the current mode, such as **View: X-ray ▾**; the realistic mode has no name there. Click it to open the menu, or
press **V** to switch to the next mode. The mode changes only the 3D view; the panels stay the same.

![The view mode menu, open below the mode button: the modes Realistic, Wireframe, X-ray, Diagnostics and Checks, then Curvature, Cant and Gradient, then Ramp and Limits, then the look](../img/04-view-mode-menu.png)

| Mode | What you see |
|---|---|
| **Realistic** | The normal picture. |
| **Wireframe** | The edges of all surfaces instead of filled surfaces. |
| **X-ray** | The terrain becomes see-through in a circle around the point the camera looks at, so you can see the track where it runs in a cutting or a tunnel. The circle grows with the camera's distance (60 % of it, between 40 m and 1500 m). |
| **Diagnostics** | The track is coloured by curvature, cant or gradient, and drawn on top of everything; the terrain turns grey. A legend appears in the lower left corner of the 3D view. |
| **Checks** | The scene is dimmed and shows only a marker at each issue the checks found ([chapter 17](17-checks.md#checks-in-the-view-and-in-the-bands)). |

The second part of the menu chooses what **Diagnostics** shows: **Curvature**, **Cant** or **Gradient**. The
third part chooses how it is coloured. The last part, **Look**, is described in
[chapter 28](28-presentation-and-output.md#the-presentation-look). How **Diagnostics** is coloured:

- **Ramp** — a continuous colour scale over the line's own range. Curvature: red for a left curve, blue for a
  right curve, white for straight track; the legend also names the tightest curve (*tightest curve R = … m*).
  Cant: from light (no cant) to dark (the largest cant of the line). Gradient: green for falling, brown for
  rising.
- **Limits** — three bands against the limits set in **Settings**: grey *within 80 %*, amber *80–100 %*,
  red *over the limit*. For curvature, the limit is the minimum radius: the track is red where the radius is
  smaller.

![Diagnostics with Curvature and Ramp: the track coloured red and blue in its curves, and the legend with the scale from −0.0033 to +0.0028 1/m](../img/04-diagnostics-curvature.png)

![Diagnostics with Gradient and Limits: the legend shows the three bands and the limit of 12.5 ‰](../img/04-diagnostics-limits.png)

When a line has none of the chosen quantity (for example no cant at all), the legend says *This line has no
cant.* The values come from the alignment data; the client only colours them.

The mode, the quantity and the colouring are remembered for the next start.

## The ground grid and the background

Where no terrain lies under the place you look at, the engineering look draws a level grid to stand on: a line
every 10 m and a stronger one every 100 m, at the round values of the project's map coordinates. It fades with
distance, and lines too close to tell apart are left out.

![A track without a terrain on the ground grid, with the kilometre labels above it](../img/04-ground-grid.png)

- The grid lies at the project's height, or a multiple of 5 m above or below it, just under what the camera
  looks at. It is a help for the eye, not a surface: everything is drawn in front of it, and nothing can be
  measured on it.
- **Show ground grid**, the last entry of the view mode menu, switches it off and on. The choice is remembered.
- A still or a video shows the grid only while it is switched on. The presentation look, VR and the exports never
  contain it.

The background is a quiet gradient, darker in the **Dark** theme than in the others.

## Names in the 3D view

The 3D view names what is around you, on small cards beside their places: the tracks with their kilometres, the train
of the ride with its chainage, structures, junctions, platforms and crossings, and the named water and buildings of your
sources. A line leads from each card to its place. You can add names of your own.

![The 3D view with name cards over a track: a station, a village, a bridge, a crossing, a stream and the kilometres](../img/04-place-labels.png)

- Cards never cover each other. The more important and the nearer one stays, and others appear as you move closer. A
  card fades when the terrain hides its place. In the cab no card lies over the desk or the walls.
- In the **Layers** panel, the eye of **Labels** hides all of them, and the eye of a row under it one kind, such as
  **Kilometres** or **Train**.
- Click a card to select what it names. Double-click it to move the view there.

To add a name, open the **Model** tab, click **Label** and click the place. Type the name, choose what it is and press
**Enter**; **Esc** ends. On a track the label joins the design at that station and follows its edits. Hold **Alt** as you
click to keep it on the ground instead.

Select a label to change it in the **Inspector**: its text and second line, its category, **Seen from** (how far away
it still shows), its height above the place and its colour. **Delete label** removes it. Every change can be undone.
A label whose design was deleted is not in the view: the Layers panel lists it under **Labels**, with a warning mark.

## The map and the live figures

A small map in the lower right corner of the 3D view shows where you are and your chainage. It comes with the project's first
track. Rest the pointer on it, or go to it with **F6**, and it opens to the card **Map and ride**: a larger map and, under it, what
the track does where you are. It closes when you leave it.

The button with the pin keeps the card open: **Keep open here** in the corner, **Pin to the right panel** under the Inspector, or
**Pin under the layers**. **Close when the pointer leaves** returns to the small map. The choice is kept for the next start.

**N** hides the map and shows it again; hidden, or where the view is too small for it, only its button stays in the corner. In a view
that is too small the button opens the choice of the figures, because fewer of them need less room. While you draw, place or measure
something in the view, the map in the corner folds to its button; it comes back when the tool ends. It also folds while the
tutorial's card has no other place.

In the [cab](#cab-3) the map stands in the upper right corner, over the desk and beside the middle of the view. A card that you keep open in the
corner opens there only where it fits over the desk; in a smaller window, such as 1280 × 800, the small map stays, and you open the card with the
pointer or with **F6**. Outside the cab the card is again as you left it.

![The map with the train, the direction of view and the stops, and the live figures under it](../img/04-map.png)

On the map are the tracks and roads, the stops of the run, the bridges and other structures, the train in orange,
and you in blue with an arrow and a cone in the direction you look. A blue arrow at the map's edge says that your eye is
outside it, that way.
North is up; when the map turns with the view, the red tip points north. The bar at the top is the scale. Where the project
has imagery, it lies under the lines, and whose it is stands at the foot of the card.

| Action | How |
|---|---|
| Move the view to a place | click it; near a track you go to the track, and in the cab the train goes there |
| Zoom in and out | the wheel, or **+** and **−** |
| Look around on the map | drag it; the button with the ring brings it back to you |
| Turn the map with the view, or keep north up | the button with the three dots, **The map turns with the view** |
| See the name and the chainage of a stop or a track | rest the pointer on it |
| Use the map from the keyboard | **F6** opens the map and goes to it: the arrows look around, **+** and **−** zoom, **Enter** moves the view to the map's middle, **Home** goes back to you |

The figures are the chainage, the speed, the permitted speed, the gradient, the curve, the cant, the cant deficiency or
excess, and the next stop with its distance and time. The button with the three dots chooses which ones show, and adds the
acceleration, the height and the coordinates. From 100 m up, distances are rounded to ten metres, as on the driver's display. The choice is kept, and it is the same [in VR](30-vr-review.md#the-panel).

The same menu says whose figures they are. **Automatic** shows the train's while the view rides or goes with the train, and
those of the nearest place on a track while you look elsewhere. **The train** and **My place** keep to one of them.

- The train's gradient is positive uphill in the direction it runs, and left and right are the driver's. Those of
  a place are along the increasing chainage.
- The cant deficiency is computed for the run by Builder's own engine, at the train's speed and with the track's own cant.
  A cant excess is named so. Some files bring a track without any cant. For such a track Builder takes the cant designed for
  the run's speed tier, once the speeds are [computed](05-kinematic-playback.md#the-speeds-band-in-the-profile) and while they
  are up to date: the cant is then called **Designed cant**, with the tier beside it, and the deficiency says
  **(designed, I150)**. Without such a design it says **(without cant)**, and the value is what the train would feel on
  a track with no cant.
- After you change the track, the curve, the cant, the gradient, the height and the coordinates are at once those of the track
  as it is now. The speed, the acceleration and the stops are still those of the run you loaded, so the title says **The train
  (run out of date)**. After a change of the curves or the cant, the cant deficiency is a dash until the run is loaded anew: choose
  another run and then this one, or compute the runs again.
- At the end of its run the train still stands at its last stop, and the card says so.
- The permitted speed is the one computed for the track ([chapter 5](05-kinematic-playback.md#the-speeds-band-in-the-profile)), and
  never above the line speed of the design. The train's is that of the cant design tier of its run, as on the driver's display, and it does not
  say that the run was computed with it. A place's is that of the tier I100, whatever run plays.
- A dash (–) means that the value does not exist: a place has no speed, and a track without computed speeds
  has no permitted one, and neither has a run that is out of date or whose tier has no computed speeds.
- The chainage is the distance along the track from its start value. Where the kilometrage of a line jumps, the drawings
  follow the jump and this figure does not.

## Settings

Click **Settings…** on the **Project** tab (or press **Ctrl+,**). The list on the left has the pages; click one, or use
the arrow keys. Changes apply at once, the language excepted, and the line at the bottom says where they are kept.
**Close**, **Esc** or a click outside closes the window. The **Date for rules** and the time of the sun count only
after **Set** or **Enter**; the other values also when you close the window. It opens again at the page you left.

![The Settings window: the list of eight pages on the left, and the page Appearance with the language, the theme, the colours, the panels and a sample](../img/04-settings.png)

| Page | What you set there |
|---|---|
| **Appearance** | The language, the theme, the colours and the place of the panels, the same choices as in the menu [**Appearance ▾**](#the-appearance), with a sample that shows them together. |
| **3D view** | **Anti-aliasing** (**Off**, **MSAA 2×**, **MSAA 4×**, **MSAA 8×**; first **MSAA 4×**) smooths jagged edges; higher settings use more video memory. **Temporal anti-aliasing** (first off) smooths shimmering edges further; it can blur motion. **Drawing distance**: see [below](#the-drawing-distance). |
| **Sun** | The time of the sun in this project ([chapter 28](28-presentation-and-output.md#the-sun)). |
| **VR** | The choices for the headset ([chapter 30](30-vr-review.md#for-everyone)). |
| **Diagnostics limits** | The limits that colour the view, for each mode of line, and the **Date for rules** of this project: a date such as `2027-01-01`, or empty for today, the day the checks read the rule packs' limits at ([chapter 17](17-checks.md)). |
| **Named folders** | Where this computer has the folders the team knows by name ([chapter 38](38-working-in-a-team.md)). |
| **Online maps** | The OpenStreetMap server that online imports ask. |
| **Other programs** | The program files of **Blender** and **FFmpeg** ([chapter 29](29-offline-rendering.md)). |

### The language

**As the system** (the first choice), **English**, **Čeština** or **Deutsch**. A change shows after you close COYPU Builder and start it again;
the window says so. In German, the names in the library, the texts of reports and drawings and this manual are in English.
The error messages, the results of the checks and the names of steps in **History** are translated as well; a few rare
messages, such as those about a damaged file, stay English. Names from your data are never translated.

### The Diagnostics limits

**Max cant [mm]**, **Min radius [m]** and **Max gradient [‰]** are set for each mode of line. 0 means no limit. A value is
kept when you press **Enter** or leave the field.

The default limits are placeholders, not values taken from a standard; set your own:

| Mode | Max cant [mm] | Min radius [m] | Max gradient [‰] |
|---|---|---|---|
| **Heavy rail** | 160 | 150 | 40 |
| **Tram** | 150 | 20 | 80 |
| **Trolleybus** | 0 | 15 | 80 |
| **Service road** | 0 | 15 | 120 |

These limits only colour the view. The limits the checks use come from the rule pack ([chapter 17](17-checks.md)).

The row of the mode of the drawn alignment is printed in bold and marked *(in use)*. The mode of an alignment
is shown in the **Inspector** ([chapter 3](03-projects-and-alignments.md#looking-at-an-alignment)).

All settings, the camera choice excepted, are kept in the client's settings file (see
[chapter 1](01-installation.md#where-settings-and-data-live)), not in the project. **Date for rules** and the sun
time are the project's own: they are kept in it and can be undone.

### The drawing distance

The drawing distance says how far the land, the track and the objects are drawn. Choose **Near** (1,500 m), **Medium**
(5,000 m), **Far** (20,000 m) or a distance of your own from 500 to 20,000 m, for the **3D view**, the **Cab**, **Walk** and the
**Table in VR** each. A typed distance counts
when you press **Enter** or leave the field. At its end the land fades into haze,
which has the colour of the horizon, so there is no hard edge. In the 3D view the distance counts from the point you
look at, however far out you zoom; in the cab and in the walk it counts from your eyes. The camera beside the track
(**Wayside**) uses the distance of **Walk**. The plan view is always drawn whole. The default is **Far** everywhere.

A shorter distance loads less land, needs less memory and draws faster; if the view or the headset stutters, try
**Medium** or **Near** first. Cables, names, trees and buildings, which end sooner than the land, follow the setting.
It changes only what you see, in pictures and videos too: choose **Far** before you make those. Measuring, checks and
the exports of data always use the whole project.

### The appearance

**Appearance ▾** is at the right end of every tab of the ribbon. Its window stays open while you try the choices; each
shows at once, the language excepted, and is kept on this computer, never in a project. **Esc** or a click outside closes it.

| Choice | Values |
|---|---|
| **Language** | the languages of the interface, as in **Settings…** |
| **Theme** | **Light**, **Paper** (warm and softer), **Dark**, **Contrast** (black lines and text on white) or **As the system**, which follows the light or dark mode of your computer |
| **Accent colour** | **Blue**, **Teal**, **Violet** or **Graphite**: what is selected and what you can press |
| **Chart colours** | **Calm**, **Colours** or **Black and white**, for the longitudinal profile and the strip along the line |
| **Panels** | **Beside the 3D view** (the first choice) or **Over the 3D view**, which also shows the **Panel translucency**, from 40 % to 100 % opaque, first 72 % |

Warnings and errors have the same colours in every choice. Labels in the 3D view follow the theme; the panels in VR stay dark.

![The menu Appearance open at the right end of the ribbon: rows for the language, the theme, the accent colour, the chart colours and the panels](../img/04-appearance.png)

### Panels over the 3D view

With the panels **Over the 3D view** the ribbon becomes one floating bar at the top with the names beside the icons;
some commands show only their icons, with the names in their tooltips. What has no room is in **More ▾**. The panels lie on
the 3D view.

![Panels over the 3D view in the dark theme: a floating command bar at the top, translucent Layers and Inspector cards over the 3D view with terrain and aerial imagery, and the Ride tab as a floating bar at the bottom. Attribution on the right of the status bar.](../img/04-sandbox.png)

---

Previous: [Projects, alignments and the Project Base Point](03-projects-and-alignments.md) · Next:
[Playing a train run](05-kinematic-playback.md)
