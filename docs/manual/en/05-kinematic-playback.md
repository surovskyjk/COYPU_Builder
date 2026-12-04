# 5. Playing a train run

[Contents](index.md) · [Česky](../cs/05-kinematic-playback.md)

A **run** is a train journey that COYPU simulated: for every moment, where the train is on the line and how
fast it goes, plus the stops with their dwell times. COYPU Builder does not simulate anything itself. It
replays the run exactly as COYPU computed it: the train is at the right station at the right time, its
vehicles follow the curves, and the cant and the gradient tilt them.

Runs come from a COYPU project (`.coypu`), opened with **Open run…** ([chapter 3](03-projects-and-alignments.md#opening-a-coypu-run-coypu)).
A LandXML alignment alone has no run, and the **Timeline** tab then says *Open a COYPU run to play it here*.

## Which run is played

A COYPU project can hold several runs; the **Inspector** shows their number under **Contents** (for example
*1 alignment · 2 runs · 0 sources*). The window plays the **first run** of the project, on the first
alignment. The other runs are kept in the project and saved with it.

The train is built from Builder's built-in vehicle catalogue, by the vehicle name that COYPU stored with the
run. The catalogue holds three vehicles: *DMU BR 650 (CD 840)*, *Generic BEMU* and *Generic low-floor tram*.
Vehicles are drawn as simple bodies from their dimensions, not as detailed models. If the vehicle of the first
run is not in the catalogue, no train is built and the timeline stays empty (see
[Troubleshooting](10-troubleshooting.md#the-timeline-stays-empty-after-open-run)).

## The Timeline tab

![The Timeline tab: transport buttons, the rate list showing 1×, the loop button, the readout 3:05.3 / 19:19.1, km 3.082, 104.7 km/h, and below it the scrub row with the speed curve and the stop markers; a tooltip names the stop Neratovice, km 0.376, dwell 30 s](../img/05-timeline.png)

The upper row, from left to right (the buttons show icons; their tooltips name them):

| Button (tooltip) | Key | Action |
|---|---|---|
| **To start (Home)** | **Home** | Go to the beginning of the run. |
| **Previous stop (Ctrl+Left)** | **Ctrl+Left** | Go to the arrival at the previous stop. |
| **Play (Space)** / **Pause (Space)** | **Space** | Play or pause. |
| **Next stop (Ctrl+Right)** | **Ctrl+Right** | Go to the arrival at the next stop. |
| **To end (End)** | **End** | Go to the end of the run. |
| rate list, **Playback rate ([ and ] step through them)** | **[** slower, **]** faster | Choose the playback rate. |
| **Loop the run** | — | Start the run again from the beginning when it ends. |

Then the readout: the time of the run and its total length (*minutes:seconds.tenths*, or
*hours:minutes:seconds* from one hour), the station of the leading vehicle (*km 3.082*) and its speed
(*104.7 km/h*). When the window is wide enough, the name of the run follows.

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

### The scrub row

The lower row is the time axis of the whole run:

- the faint curve is the speed of the train over time;
- each stop is an orange tick at the arrival and a shaded span until the departure. Hold the pointer over it
  to see the stop's name, its station and its dwell time, for example *Neratovice — km 0.376, dwell 30 s*;
- the blue line is the current time (the playhead).

Hold the pointer anywhere else over the row to see the time and the station at that point, for example
*10:00.0 · km 9.690*.

To move in time:

1. Click a point of the row to jump to that time.
2. Or drag along the row. While you drag, a playing run pauses; when you release the mouse button, it plays on.

### At the end of the run

At the end the clock stops. **Play** then starts the run again from the beginning. With the loop button on,
the run starts again by itself.

## Following the train with the cameras

All three cameras follow the train ([chapter 4](04-viewport-and-navigation.md#the-three-cameras)):

- **Orbit** keeps the leading vehicle in the middle, with a slight delay, while you rotate and zoom;
- **Wayside** watches the train from beside the track and moves ahead along the line after it has passed;
- **Cab** shows the line ahead from the leading vehicle.

## Following the run in the Profile tab

The **Profile** tab beside **Timeline** shows the ground and the rail level around the train, with a cursor at
the leading vehicle that moves with the playback. Click into the profile to move the run to the moment when
the train first reaches the station you clicked. See [chapter 6](06-terrain-and-imagery.md#the-profile-tab).

---

Previous: [The window, the cameras and the view modes](04-viewport-and-navigation.md) · Next:
[Terrain, imagery and the ground profile](06-terrain-and-imagery.md)
