# 4. The window, the cameras and the view modes

[Contents](index.md) · [Česky](../cs/04-viewport-and-navigation.md)

This chapter describes the parts of the window, the three cameras, the four view modes and the **Settings**
window. The screenshots show the default **Engineering** interface style.

## The parts of the window

![The main window with the ribbon at the top, the Layers panel on the left, the 3D view in the middle, the Inspector panel on the right, the Timeline tab below the 3D view and the status bar at the bottom](../img/02-main-window.png)

| Part | Where | What it does |
|---|---|---|
| Ribbon | top | All commands, in the groups **File**, **Import**, **Corridor**, **View** and **Application**. Every button has a tooltip with its full name and its shortcut. |
| **Layers** | left | The **Track**, **Terrain** and **Imagery** groups with their visibility eyes, one row per alignment and per imported source, and the **Terrain opacity** slider. |
| 3D view | middle | The track, the train, the terrain and the imagery. |
| **Inspector** | right | The properties of what is selected in the **Layers** panel; with nothing selected, the project. |
| **Timeline** / **Profile** | below the 3D view | Two tabs: the playback controls of the run ([chapter 5](05-kinematic-playback.md)) and the ground profile under the alignment ([chapter 6](06-terrain-and-imagery.md#the-profile-tab)). |
| Status bar | bottom | The state of the backend, the project name, its coordinate system, the alignments, messages, and on the right the attribution of the terrain and imagery on screen. |

The smallest window size is 1280 × 680 pixels.

### The ribbon

| Group | Button | Shortcut | Described in |
|---|---|---|---|
| **File** | **New**, **Open…**, **Save**, **Save As…**, **Open run…**, **Recent** | **Ctrl+N**, **Ctrl+O**, **Ctrl+S**, **Ctrl+Shift+S** | [Chapter 3](03-projects-and-alignments.md#saving-and-opening-projects) |
| **File** | **Import pack…** | — | [Chapter 33](33-catalogue-packs.md#importing-a-pack) |
| **Import** | **Import…** | **Ctrl+I** | [Chapter 6](06-terrain-and-imagery.md) |
| **Corridor** | **Export envelope…** | **Ctrl+E** | [Chapter 7](07-corridor-envelope.md) |
| **View** | **Orbit**, **Wayside**, **Cab** | **1**, **2**, **3** | [Cameras](#the-three-cameras) |
| **View** | the mode button (**Realistic ▾**) | **V** cycles the modes | [View modes](#view-modes) |
| **View** | **Source boundaries** | **B** | [Chapter 6](06-terrain-and-imagery.md#source-boundaries) |
| **Application** | **Settings…** | **Ctrl+,** | [Settings](#settings) |

When the window is too narrow for the whole **File** group, as at 1280 pixels, its last commands move into
its **More ▾** menu: first **Import pack…**, then **Open run…**, then **Save As…**. They come back as the window
widens. **Import pack…** is also on the **Model** tab, in the **Library** group. The **Model** tab holds the
library, the snapping and IFC; the **Equip** tab beside it holds the cables and the systems by rule.

Shortcuts do not work while you type in a text field, while a dialog or a menu is open, or while a project is
being opened or saved.

### The status bar

From left to right:

- **Backend: ready** (green) when the backend is connected. Other states are *spawning*, *connecting*,
  *handshaking* and *reconnecting* (orange) and *disconnected* or *failed* (red); see
  [Troubleshooting](10-troubleshooting.md). Hold the pointer over it to see the backend's version and
  protocol number.
- **Project:** the project name; the tooltip shows the file path, or *Not saved yet*.
- **CRS:** the coordinate system of the project, for example *EPSG:5514*.
- **Alignment:** the name and length of the alignment (with several: **Alignments:** their number and total
  length; with none: **Alignments: none**).
- A message field: *Saved …*, import results and error sentences.
- On the right, as soon as terrain or imagery is shown: the attribution of the data on screen, or
  *N data sources* when the sources have no attribution text. Click it, or press **Ctrl+Shift+D**, to open the
  **Data sources** window ([chapter 6](06-terrain-and-imagery.md#attribution-and-the-data-sources-window)).

### The Layers panel

- Click the eye beside **Track**, **Terrain** or **Imagery** to hide or show the whole group. This is a view
  setting only; it does not change the project.
- Click an alignment or a source row to select it; the **Inspector** then shows its properties.
- Click a group heading to clear the selection; the **Inspector** then shows the project.
- Drag the **Terrain opacity** slider (0 to 100 %, in steps of 5 %) to make the terrain see-through.

The source rows, their eyes and the right-click menu are described in
[chapter 6](06-terrain-and-imagery.md#the-layers-panel-and-the-sources).

### The Inspector panel

With nothing selected it shows the **Project**: **Name**, **File**, **CRS**, **Base point** and **Contents**
(the numbers of alignments, runs and sources). The alignment view is described in
[chapter 3](03-projects-and-alignments.md#looking-at-an-alignment), the source view in
[chapter 6](06-terrain-and-imagery.md#the-inspector-for-a-source). **Details ▸** opens further rows, such as
internal identifiers; **Details ▾** closes them again.

## The three cameras

Choose the camera with the buttons in the **View** group or with the keys **1**, **2** and **3**. All three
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

The driver's view from the leading vehicle: 1.6 m above its floor, near its front end. The view tilts with
the vehicle, so you see the cant in curves.

![The Cab camera: the track ahead, seen from the leading vehicle](../img/04-cab.png)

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

The mode button in the **View** group shows the current mode (**Realistic ▾**). Click it to open the menu, or
press **V** to switch to the next mode. The mode changes only the 3D view; the panels stay the same.

![The view mode menu, open below the mode button: the modes Realistic, Wireframe, X-ray and Diagnostics, then Curvature, Cant and Gradient, then Ramp and Limits](../img/04-view-mode-menu.png)

| Mode | What you see |
|---|---|
| **Realistic** | The normal picture. |
| **Wireframe** | The edges of all surfaces instead of filled surfaces. |
| **X-ray** | The terrain becomes see-through in a circle around the point the camera looks at, so you can see the track where it runs in a cutting or a tunnel. The circle grows with the camera's distance (60 % of it, between 40 m and 1500 m). |
| **Diagnostics** | The track is coloured by curvature, cant or gradient, and drawn on top of everything; the terrain turns grey. A legend appears in the lower left corner of the 3D view. |

The second part of the menu chooses what **Diagnostics** shows: **Curvature**, **Cant** or **Gradient**. The
third part chooses how it is coloured:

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

## Names in the 3D view

The 3D view names what is around you, on small cards that stand on their places: the tracks with their kilometres,
structures, junctions, platforms and crossings, and the named water and buildings of your sources. You can add names of
your own.

![The 3D view with name cards over a track: a station, a village, a bridge, a crossing, a stream and the kilometres](../img/04-place-labels.png)

- Cards never cover each other. The more important and the nearer one stays, and others appear as you move closer. A
  card fades when the terrain hides its place.
- In the **Layers** panel, the eye of **Labels** hides all of them, and the eye of a row under it one kind, such as
  **Kilometres**.
- Click a card to select what it names. Double-click it to move the view there.

To add a name, open the **Model** tab, click **Label** and click the place. Type the name, choose what it is and press
**Enter**; **Esc** ends. On a track the label joins the design at that station and follows its edits. Hold **Alt** as you
click to keep it on the ground instead.

Select a label to change it in the **Inspector**: its text and second line, its category, **Seen from** (how far away
it still shows), its height above the place and its colour. **Delete label** removes it. Every change can be undone.

## Settings

Click **Settings…** in the **Application** group (or press **Ctrl+,**). Changes apply at once; **Close**
closes the window.

![The Settings window: interface style, panel translucency, rendering options and the Diagnostics limits table](../img/04-settings.png)

| Setting | Choices | Default |
|---|---|---|
| **Interface style** | **Engineering**: a light theme with a ribbon and docked panels around the 3D view. **Sandbox**: the 3D view fills the window and the panels float over it as translucent cards. | **Engineering** |
| **Panel translucency** | 40 % to 100 % opaque; applies to the floating panels of the **Sandbox** style. | 72 % for **Sandbox** |
| **Anti-aliasing** | **Off**, **MSAA 2×**, **MSAA 4×**, **MSAA 8×**. Smooths jagged edges in the 3D view; higher settings use more video memory. | **MSAA 4×** |
| **Temporal anti-aliasing** | on or off. Smooths shimmering edges further; it can blur motion. | off |
| **Date for rules** | a date such as `2027-01-01`, or empty for today: the day the checks read the rule packs' limits at ([chapter 17](17-checks.md)) | empty |
| **Diagnostics limits** | **Max cant (mm)**, **Min radius (m)** and **Max gradient (‰)** for each mode of line: **Heavy rail**, **Tram**, **Trolleybus**, **Service road**. 0 means no limit. A value is kept when you press **Enter** or leave the field. | see below |

The default limits are placeholders, not values taken from a standard; set your own:

| Mode | Max cant (mm) | Min radius (m) | Max gradient (‰) |
|---|---|---|---|
| **Heavy rail** | 150 | 300 | 12.5 |
| **Tram** | 100 | 25 | 70 |
| **Trolleybus** | 0 | 15 | 80 |
| **Service road** | 0 | 15 | 120 |

The row of the mode of the drawn alignment is printed in bold and marked *(in use)*. The mode of an alignment
is shown in the **Inspector** ([chapter 3](03-projects-and-alignments.md#looking-at-an-alignment)).

All settings, the camera choice excepted, are kept in the client's settings file (see
[chapter 1](01-installation.md#where-settings-and-data-live)), not in the project. **Date for rules** and the sun
time are the project's own: they are kept in it and can be undone.

### The Sandbox style

In the **Sandbox** style the ribbon becomes one floating bar at the top with icons and short labels
(**Import**, **Envelope**, **Sources**, **Settings**, …); the **File** commands show only their icons, with the
names in their tooltips. The panels float over the 3D view.

![The Sandbox style: a floating command bar at the top, translucent Layers and Inspector cards over the 3D view with terrain and aerial imagery, and the timeline as a floating bar at the bottom. Attribution at the right end of the status bar.](../img/04-sandbox.png)

---

Previous: [Projects, alignments and the Project Base Point](03-projects-and-alignments.md) · Next:
[Playing a train run](05-kinematic-playback.md)
