# 5. Playing a train run

[Contents](index.md) · [Česky](../cs/05-kinematic-playback.md)

A **run** is a computed train journey: for every moment, where the train is on the line and how fast it goes,
plus the stops with their dwell times. COYPU Builder replays a run exactly as it was computed: the train is at the
right station at the right time, its vehicles follow the curves, and the cant and the gradient tilt them.

Runs come from two places:

- a COYPU project (`.coypu`) brings the runs COYPU computed, when you open it with **Open run…**
  ([chapter 3](03-projects-and-alignments.md#opening-a-coypu-run-coypu));
- **Compute runs** computes them in Builder, with the same engines ([below](#computing-runs)).

Until the project has a run, the **Ride** tab under the 3D view says *Compute runs on the Run tab, or open a COYPU run, to play
a train here*.

## Which run is played

A COYPU project can hold several runs; the **Inspector** shows their number under **Contents** (for example
*1 alignment · 2 runs · 0 sources*). The window starts with the first run. To play another one, choose it in the
run picker: click the train in the status bar, or the last button of the row in the **Ride** tab ([below](#runs-grouped-by-vehicle)).

Every vehicle of the COYPU project becomes a train of the project, named as COYPU named it, whether COYPU
saved a run for it or not. The train is drawn from Builder's built-in vehicle catalogue when the name matches
one of its vehicles: *DMU BR 650 (CD 840)*, *Generic BEMU*, *Generic low-floor tram* and other generic sets
(an electric unit, a locomotive with coaches, a freight train, trams, a trolleybus, a bus and a service car).
Any other vehicle is drawn as a generic consist of its length. The engines always run a vehicle with the driving
data COYPU stored for it, so the drawing does not change its runs (see also
[Troubleshooting](10-troubleshooting.md#the-ride-tab-stays-empty-after-open-run)).

### How the vehicles look

Each vehicle is a model that Builder makes from its dimensions and its colour: a shaped body with doors and a cab,
bogies, wheels that turn with the distance run, couplers or gangways that bend in a curve and, on an electric
vehicle, a pantograph raised to just under the usual height of the contact wire (5.5 m). You can look through the
windows at the seats, the handrails and the driver's desk. The display over the windscreen and beside the doors
shows the last stop of the run, or the name of the vehicle when the run has no stops. When the camera is inside a
vehicle, its seats, tables, luggage racks, doors, gangways and lights are drawn in full.

The white lamps at the front of the train and the red ones at its back show which way it goes. When the sun is low
or down, the lights inside go on and the head lamps light the track. You choose the time of the sun
in the Settings window ([chapter 28](28-presentation-and-output.md#the-sun)).

The models are generic kinds of vehicles, not copies of real ones, and the numbers on them are made up. The length,
width and height come from the catalogue, so a body never takes more room than the catalogue gives it. A train is
drawn in full detail within 30 m of the camera, more simply within 150 m and as a plain shape beyond. The VR look
starts with the second step.

**Livery ▾** on the **Run** tab paints the train you see in one of six patterns: **Band**,
**Sweep**, **Halves**, **Ribbon**, **Lined** or **Slats**. The pattern keeps the vehicle's own colour, and **Usual for
the vehicle** brings back the one Builder chose. The choice is saved with the vehicle in the project, and **Undo**
takes it back.

![Four vehicles, seen from the front at an angle: an electric unit, a locomotive with coaches, a low-floor tram, and a railcar in the evening with its lights on](../img/05-vehicles.png)

A COYPU project saved without its runs opens too: its alignment, its stops, its settings and its vehicles
come in, and the status bar says *the archive saved no run for …, so they come without runs; compute them
with Compute runs*. A project that saved only part of a run is refused, because the run cannot be trusted.

## Computing runs

Builder can also compute runs itself, with the same engines COYPU uses. The command is **Compute runs** on
the ribbon's **Run** tab (with the panels over the 3D view it reads **Compute**).

1. Select an alignment in the **Layers** panel. A project with one alignment needs no selection.
2. Click **Compute runs**. The **Compute runs** dialog opens with the alignment's name and what to compute:
   - **Vehicles**: every train of the project, each with where its driving data comes from (*from the
     archive* or *Builder catalogue*). **All** and **None** choose every train or none. The tooltip of a
     train names the tiers it is permitted on. **Add vehicle…** puts a vehicle of the built-in catalogue into the
     project, those of the alignment's mode first, so a line you drew can be run too. The catalogue's values are
     round and made up;
   - **Tiers**: the cant design tiers **I100**, **I130**, **I150** and **K**, with the design tier of the
     COYPU project's settings chosen (I150 when there are none). **TTP**, the published line speed, is offered
     when the COYPU project carries it; on TTP the engines run no cant design, and every vehicle is permitted;
   - **Stopping pattern**: **Os** stops at every stop, **Sp** and **Ex** at the stops their pattern lists. The
     pattern the COYPU project had active is chosen;
   - **Directions**: **Forward** and **Reverse**, both chosen.
3. The line under the choices says how many runs the choice makes, for example *This makes 6 runs: 2 vehicles
   × 2 tiers × 2 directions, less 2 runs of vehicles on tiers they are not permitted on*. It follows every
   change at once.
4. Click **Compute**. The dialog shows the progress: *Computing runs: reading the inputs…*, then *Computing
   runs: the engines are running…*, with **Cancel** beside it. The ribbon command reads **Stop computing**
   while the engines run.
5. When the compute ends, the dialog closes and the status bar says how many runs it made, for example *4 runs
   computed in 8.1 s*.

![The Compute runs dialog over the Kralupy line after The archive's scenarios: two vehicles from the archive, tier I150 of I100 to K, the Os pattern and Forward chosen, and the count line This makes 2 runs: 2 vehicles × 1 tier × 1 direction](../img/05-compute-dialog.png)

To stop a compute, click **Cancel** in the dialog or **Stop computing** on the ribbon. The engines stop at
once, the runs stay as they were, and the dialog says so.

When the COYPU project holds a scenario matrix (the runs COYPU's batch computed for each vehicle, tier,
pattern and direction), **The archive's scenarios** fills the choice from it: the matrix's vehicles, tiers,
pattern and directions. Compute then makes the runs the matrix names.

What the engines compute:

- the permissible speeds of the alignment for the chosen cant design tiers;
- for each chosen vehicle, a run on each chosen tier in each chosen direction, stopping as the pattern says.
  A vehicle certified for less cant than a tier gets no run on it, and the status bar counts such pairs. A
  vehicle with its own speed profile in COYPU runs that profile on every tier, and its run says so in a
  warning.

The vehicles and the settings are those of the COYPU project you opened, so a run computed from an opened
COYPU project matches what COYPU computes. A vehicle from Builder's own catalogue is computed too, but its
runs carry the warning *not COYPU-comparable*: COYPU never ran that vehicle. Builder's catalogue vehicles have
no driving data yet, so for now they are left out, and the status bar says how many were.

The first compute takes a few seconds more than the engines alone, because they start in a separate
process. Computing again with nothing changed is immediate: Builder keeps the last results of the session.
Computed runs are not saved in the project file; compute them again after opening the project.

The project file keeps what the engines read: the imported LandXML text of the alignment, the COYPU vehicles
and the settings and stops of the archive. So a compute after opening the project gives bit for bit the same
runs and speeds as before it was saved. Renaming an imported alignment changes nothing here. Once its
geometry changes, the engines read Builder's own LandXML of it; an undo back to the imported alignment reads the imported text
again. The text is not kept when the file holds several alignments, when the alignment is the optimised
geometry of a COYPU archive, when the file is over the size a kept text may have, or when the project was
saved by an earlier version of Builder. Then the engines read Builder's own LandXML, and the status bar adds
*The engines read Builder's own geometry, not the imported file, so the runs may not match COYPU's bit for
bit.*

### Computed and stale runs in the run picker

The run picker lists the computed runs after the imported ones, each with a mark
after its name:

- **computed**: the engines computed this run from the project as it is now;
- **computed, stale**: the project has changed since the run was computed (an edit, an undo or a redo). The
  run still plays, but it may no longer match the line. Click **Compute runs** again to update it;
- **stale** alone marks an imported run whose design has changed since it was attached, or is gone.

The mark's tooltip says the same in a sentence.

A run is known by its alignment, its vehicle, its direction, its tier and its pattern. A compute replaces
only the earlier computed runs with the same five; the imported runs stay, and so do the runs of the other
tiers and patterns. The runs belong to the step of the history they were computed at: an undo brings back
the runs computed before the last change, marked **computed** again, and a redo brings back the newer ones.

### Runs grouped by vehicle

When a vehicle has several runs, the picker lists the runs under a heading with the vehicle's name, and each
run reads its tier, its pattern and its direction, for example *I130 · Os · forward*, then its mark. The
closed picker reads the vehicle and the run, for example *DMU BR 650 (CD 840) · I130 · Os · forward*. A run
that cannot be played is listed greyed out, with the reason as its tooltip. Choose a run to play it; a
heading plays nothing.

![The run picker open over the Kralupy line: the runs of each vehicle under its name, each reading its tier, pattern and direction, the computed ones marked computed](../img/05-run-picker-groups.png)

With more than 12 runs, **Filter** beside the picker narrows the list to one vehicle, one tier or one
direction; the run that plays is always listed. Where the COYPU project's scenario matrix holds a run's
vehicle, tier, pattern and direction, the run's tooltip gives COYPU's time beside Builder's, for example
*Origin to destination: COYPU 18:42.1, Builder 18:42.1*.

### The Speeds band in the profile

While a design is open in the profile's edit mode (see
[The profile editor and the plan view](15-profile-and-plan-view.md)), the **Speeds** band under the other
bands draws the permissible speeds the engines computed for the design, in km/h:

- one line for each cant design tier (I100, I130, I150 and K) in its own colour, named above the band. A
  tier that did not converge is named *provisional*;
- the design's line speed as a dashed line, labelled for example *Line speed 120 km/h*;
- the number at the top left is the top of the band's speed axis, which starts at 0.

The tier list in the row of the tabs (**All tiers**, **Tier I150**, …) shows one tier or all of them. Point at the
band to read the station and the speed of the nearest line. The band follows the shared station cursor too,
and reads each tier's speed there.

When the design has no computed speeds, the band says *No speeds computed for this design.* and offers
**Compute speeds**, which computes the design as **Compute runs** does. After an edit, an undo or
a redo, the lines turn faint and the band says *Stale: compute again*, with **Compute speeds** beside it; an
undo back to the computed state makes them current again. Hide the band from the **Bands ▾** menu like any
other band.

## The Ride tab

![The Ride tab: the tabs, the transport buttons, the readout km, v and t, the playback rate and the button for the train, and below them the strip with the curves, the speed, the stops as rings with their names and the cursor at the train](../img/05-timeline.png)

The row beside the tabs, from left to right (the buttons show icons; their tooltips name them):

| Button (tooltip) | Key | Action |
|---|---|---|
| **To start (Home)** | **Home** | Go to the beginning of the run. |
| **Previous stop (Ctrl+Left)** | **Ctrl+Left** | Go to the arrival at the previous stop. |
| **Play (Space)** / **Pause (Space)** | **Space** | Play or pause. |
| **Next stop (Ctrl+Right)** | **Ctrl+Right** | Go to the arrival at the next stop. |
| **To end (End)** | **End** | Go to the end of the run. |
| readout | — | *km*: the station of the leading vehicle. *v*: its speed in km/h. *t*: the time since the start, and the time of the whole run where there is room. |
| rate list, **Playback rate ([ and ] step through them)** | **[** slower, **]** faster | Choose the playback rate. |
| **Train, loop and level crossings** | — | Opens the choice of the train with its **Filter**, **Loop the run**, which starts the run again when it ends, and **Level crossings close for the train**, which is there while the run meets a crossing. |

The playback rates are **0.25×**, **0.5×**, **1×**, **2×**, **4×**, **8×** and **16×**. At **1×** the run takes
as long as the real journey.

More keys:

| Key | Action |
|---|---|
| **Left** / **Right** | One second back / forward (hold the key to repeat). |
| **Shift+Left** / **Shift+Right** | Ten seconds back / forward. |

On a Czech keyboard, **[** and **]** are typed with **AltGr+F** and **AltGr+G**; Builder accepts them.

The keys do not work while a text field has the focus, while a dialog or a menu is open, or while a project is
being opened or saved. Click into the 3D view first if a field has the focus.

### The strip along the line

Under the row is the line the run goes over, from its lowest chainage on the left to its highest on the right:

- the black line is the curvature. It is on the zero line on straight track, above it in right curves and below it in left ones;
- each ring is a stop, with its name at the bottom where there is room for it. Hold the pointer over it to see its name, its
  station and its dwell time, for example *Neratovice — km 0.376, dwell 30 s*;
- the blue curve is the speed of the train there. It comes down to zero at each stop;
- the blue upright line with a handle is the train.

Hold the pointer anywhere else over the strip to see the time and the station at that point, for example
*10:00.0 · km 9.690*.

To move the train:

1. Click a place on the strip. The run jumps to the time the train first gets there.
2. Or drag along the strip. While you drag, a playing run pauses; when you release the mouse button, it plays on.

### At the end of the run

At the end the clock stops. **Play** then starts the run again from the beginning. With **Loop the run** on,
the run starts again by itself.

## Several trains at once

A **plan** plays several runs on one clock, for example the trams of both directions as they meet at a stop.
It is part of the project: every change of it is one undo step, and it is saved with the project. A plan
computes nothing. Each of its **services** is one of the project's runs, computed or imported, that starts
at a time you give and may repeat.

![Two trams stand at the platforms of a stop in opposite directions, with the plan named in the status bar](../img/05-several-trains.png)

1. Compute or import the runs, one for each direction. On a double track, compute the reverse run on the
   second track ([Computing runs](#computing-runs)).
2. Open the **Trains** tab in the bottom panel and click **Make a plan…**. Once there is a plan, the command is
   in the menu **⋯** in the row of the tabs.
3. Choose the **Forward run** and the **Reverse run** (or **None**), the **Time between departures** and the
   number of **Trains each way**, and click **Make**. The plan opens at its start.
4. Click **Edit…** to change it: each row is a service with its run, its first departure, its number of
   trains, the time between them and its colour. **Add a service** adds a row.

A plan of many trips is easier to make from a [timetable](39-timetables.md), where you type them in tables.

The clock of a plan runs from 0 to the arrival of its last train, and the transport buttons work as with one
run. Every train that is under way is drawn, at most 24 at a time; one that has not departed or has arrived
is hidden. The cameras, the readout, the Profile tab and the VR ride follow one of them. Click another train
in the 3D view or its line in the diagram, or choose it under **Followed train**, to follow that one. To play a
single run again, choose it in the run picker, which lists the plans under **Several trains**.

Level crossings and signals react to every train: a crossing closes for the first and opens after the last,
and a signal shows stop while a train is between it and the next signal.

After an edit of the line, compute the runs again: the plan takes the new run of the same track, vehicle,
direction, tier and pattern. A service whose run is gone is left out, and the status bar says so.

### The time-distance diagram

The **Trains** tab draws the plan as a timetable planner does: time goes across, distance goes up, and each
train is a line in its service's colour. The first two colours of a new plan follow the look of the app: blue
and black, or light blue and white in a dark look. A dashed line is a train that runs against the stationing; the left
side names the services. The train you follow has the wide line. A steep line is a fast train and a level one
stands. The grey bands are the stops. **Turn the axes** in the menu **⋯** puts the distance across and the
time down, and **Delete the plan** is there too.

The blue line is the clock: drag it, or click beside the lines, to move in time. One diagram shows one track
and the tracks derived from it; when the plan runs on several lines, choose the line in the menu **⋯**.

Warning signs mark what to look at. The left side lists the first three and **Show all** lists the rest; click
a time to go there:

- two trains that **meet on one track**, where no second track of the line lies beside it. Junctions are not
  taken into account, so a short passing loop has to be a track of the line;
- a train that follows another one on the same track **closer than the limit** of the plan (120 s unless you
  change **Mark followers under** in the plan). The time is measured from front to front at one place.

## Following the train with the cameras

All four cameras follow the train ([chapter 4](04-viewport-and-navigation.md#the-four-cameras)):

- **Orbit** keeps the leading vehicle in the middle, with a slight delay, while you rotate and zoom;
- **Wayside** watches the train from beside the track and moves ahead along the line after it has passed;
- **Cab** puts you in the driver's seat, with live values of the run on the desk;
- **In front** shows the line ahead from just in front of the train, with nothing in the way.

The [map and the live figures](04-viewport-and-navigation.md#the-map-and-the-live-figures) in the corner of the view say where the train
is and what the track does there.

## Following the run in the Profile tab

The **Profile** tab beside **Ride** shows the ground and the rail level around the train, with a cursor at
the leading vehicle that moves with the playback. Click into the profile to move the run to the moment when
the train first reaches the station you clicked. See [chapter 6](06-terrain-and-imagery.md#the-profile-tab).

---

Previous: [The window, the cameras and the view modes](04-viewport-and-navigation.md) · Next:
[Terrain, imagery and the ground profile](06-terrain-and-imagery.md)
