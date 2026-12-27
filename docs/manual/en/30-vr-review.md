# 30. Reviewing in VR

[Contents](index.md) · [Česky](../cs/30-vr-review.md)

COYPU Builder can show its 3D view in a VR headset, so you can stand beside the track at its true scale. This
build has the headset's view of the 3D scene, the controllers, the comfort settings, a frame-timing log, a panel
on your wrist, a pointer, riding in the cab, walking along the line, a model of the scene on a table,
measuring, and markups. A markup is the one thing VR adds to the project: it becomes a review topic, as Add topic
does on the desktop. Nothing else in the project changes when you review it in VR, and the 2D panels stay on the
desktop.

## What you need

- A PC VR headset with an **OpenXR runtime**, the software that comes with the headset or its PC app. Builder
  works with any runtime that follows the OpenXR standard, wired or streamed over Wi-Fi. Make that runtime the
  system's active OpenXR runtime, in the runtime's own settings.
- A graphics card that can draw the view twice, once per eye, about 2,000 × 2,000 pixels each, at the headset's
  refresh rate.

## Starting in VR mode

VR is a way of starting the application, not a setting: OpenXR starts with the application or not at all.

1. Start the headset's OpenXR runtime and put the headset where it can see you.
2. Start Builder in VR mode. From `<checkout>`, run `tools\run_dev.ps1 -VR`. It starts the backend and the client
   as usual, and adds Godot's `--xr-mode on` to the client's command line. If you start the client yourself, put
   `--xr-mode on` before the `--` that starts Builder's own arguments.
3. Open your project as usual, on the desktop.
4. Put the headset on, then press **Enter VR** at the end of the **View** group on the **Home** tab.

**Enter VR** is greyed out while VR cannot start, and its tooltip says why:

| The tooltip says | What to do |
|---|---|
| VR needs the app started in VR mode | Close Builder and start it again with `-VR` (or `--xr-mode on`). |
| No OpenXR runtime started | Start the headset's OpenXR runtime, make it the active one, and start Builder in VR mode again. |
| The headset is not ready | Put the headset on and wake it. The button comes on as soon as the headset is ready. |

Started without VR mode, Builder does not look for a headset at all and starts no OpenXR runtime.

## In VR

When you enter VR, you stand where the desktop camera was, facing the way it looked: your eyes are at the camera's
place, and the floor is 1.6 m below it. The 3D view on the desktop shows what your left eye sees, so whoever sits at
the PC can follow. The desktop look changes to the VR look, which keeps the lines and edges of the engineering look,
draws the land around the line as the [presentation look](28-presentation-and-output.md#the-surroundings) does in a
lighter form, and holds the headset's frame rate. Your own look choice is kept for the desktop.

Press **Leave VR**, on the same place on the ribbon, to return. The desktop camera, its view and your look are
as they were before you entered. Taking the headset off, or quitting the OpenXR runtime, leaves VR by itself.

## The refresh rate

Builder is made to run at 90 frames a second. When you enter VR, it asks the OpenXR runtime for 90 Hz if the
runtime lists 90 Hz among the rates the headset can run at, and it writes the rate it got to the console, for
example `XrSession: refresh rate 90.0 Hz; asked for 90.0 Hz: yes; listed [72.0, 90.0]`.

Some runtimes list no rates, or do not let an application choose one. The console then says that the rate is
the runtime's own setting: set the headset to 90 Hz in the runtime's settings, before you start Builder. A
headset that cannot run at 90 Hz keeps the rate it has.

## The controllers

Builder reads both controllers: their place in your hands, the triggers, the grips, the buttons and the
thumbsticks.

- **Left hand**: the wrist panel (below). Turn your left palm towards your face to see it, or press the left
  menu button to pin it in view; press it again to let it go.
- **Right hand**: a ray from the controller points at things. Pointed at the wrist panel, it works the panel's
  buttons with the trigger, as a mouse does. Pointed at the scene, it shows what it meets: the ground, the track,
  a structure, a platform, a placed object such as a mast, a building or a junction. The ray reaches 200 m.
- **Right thumbstick**: to the side, it turns the view (see Comfort). Forward, in the walk, it aims a teleport.
- **Grips**: on the table, they take hold of the model (see The model on the table).

## The wrist panel

The panel above your left wrist has the controls of a review:

- **Play** and **Pause**, **−** and **+**: the run's playback and its speed, the same as the transport on the
  desktop. The speed shows between the two buttons.
- **The number pad** and **Go**: type a chainage in kilometres, such as 13.45, and press **Go**. In the cab the
  train moves there; in the walk you stand beside the track there.
- **Cab**, **Walk** and **Table**: where you stand, or the model on the table (below). **Cab** is greyed out until
  a run with a trainset is loaded on the desktop.
- **Measure**: switches measuring on and off (below).
- **Markup**: switches markups on and off (below).
- **1:200** to **1:5 000**: the model's scale on the table, with the scale in use beside them. They work on the
  table only.
- **Clear** and the measurement: the distance you measured, its horizontal part and the height difference.
- **Recentre**: in the cab, puts your eyes back at the driver's eye point, facing ahead.
- **Leave VR**: the same as **Leave VR** on the ribbon.
- At the bottom, the frame time of the last second, for the graphics card and for the processor.

## Riding in the cab

**Cab** puts you in the driver's place of the run's leading car, at the same eye point as the desktop's cab
camera. You ride with the car: its curves, its cant and its grade are shown as they are, and the vignette (see
Comfort) darkens the edges while the train speeds up or slows down. Your head moves freely in the cab. If you have
leaned or turned away, **Recentre** brings your eyes back to the eye point, facing the way the train runs. The
thumbstick turns you in your seat. The car's own body is not drawn around you, as in the desktop's cab view.

## Walking along the line

**Walk** puts you on the ground below where you are; from the cab, 3.5 m to the right of the track beside the
train. To move, push the right thumbstick forward and hold it: an arc leaves your right hand and shows where you
would land, blue where you can stand and red where you cannot. Let the thumbstick go to jump there. You can land
on the ground, the track bed, a structure such as a bridge deck, or a platform, where it is no steeper than 30°;
a wall or a steep bank stops the arc and is red. You land with your own feet on the spot you aimed at, facing the
same way as before; the view fades out and in for a tenth of a second. A chainage on the panel takes you to the
track there, 3.5 m to its right, facing along the line.

## The model on the table

**Table** puts the scene on a table in front of you, as a model at 1:500. The table stands 0.6 m in front of you,
its top at waist height, 0.9 m above the floor. At its centre is the place you stood, or, if you came from the
desktop's view, the centre of that view. You keep your own size: walk around the table and lean over it to look.

- **Move the model**: hold a grip and move that hand. The model follows the hand, as if you slid it across the
  table.
- **Scale and turn it**: hold both grips. Move your hands apart to make the model larger, closer together to make
  it smaller; turn them around each other to turn it. It scales and turns about the point between your hands.
  The scale goes from 1:100 to 1:20 000, and the buttons **1:200** to **1:5 000** on the panel set it directly.
- The model stays level: it only ever turns about the vertical.
- Only the part of the scene on and around the table is shown; what lies beyond is hidden, a whole tile at a time.
  The sun turns with the model, so its shadows fall as they do in the scene.
- A chainage on the panel moves the track at that place to the table's centre.

**Cab** or **Walk** takes you off the table at full scale again; **Walk** puts you on the ground at the place that
was at the table's centre.

## Measuring

Press **Measure** on the panel, then point at a spot with the right hand and pull the trigger: that is point A.
Point at a second spot and pull the trigger again: that is point B. A small marker shows each point, with a
line between them. The panel shows, to the millimetre, the distance from A to B, its horizontal part, and the
height of B above A (negative when B is lower). A third pull starts a new measurement from a new point A, and
**Clear** removes it. Measuring works in the cab, in the walk and on the table; the points stay where they are
in the scene while you move. Press **Measure** again to stop measuring; the measurement stays until you press
**Clear** or leave VR.

## Markups

A markup marks something you want looked at, where you see it. It becomes a review topic of the project, the
same as **Add topic** on the desktop (see [Review topics](27-review-topics.md)), so it is in the topic list and
goes out in a BCF file like any other.

1. Press **Markup** on the panel. Markup and Measure take turns: one switches the other off.
2. Point at the thing with the right hand, a mast for example, and pull the trigger. A red pin appears where the
   ray met it, and the panel shows the markup's page. Builder keeps, at that moment, what you pointed at, the
   pin's place, where your head was and where it looked, and the picture your left eye saw.
3. On the page, choose **Issue**, **Comment** or **Question**, and one of the short texts: **Check the
   clearance**, **Check the position**, **Check the height**, **Something is missing here**, **Conflict with
   another element**, **This looks wrong** or **Note for later**. Write anything longer on the desktop later.
4. Press **Save**. The picture is sent first, then the topic is made. Its title is the category, the text and what
   you pointed at, with its chainage when it stands on a track, for example "Issue: Check the clearance, catenary
   at km 4.250". Its view is your head's at the moment of the trigger, even if you have moved since, and its
   picture is your left eye's, at most 1 920 pixels wide. Its author is the name kept in **Your name** on the
   desktop.

**Cancel** removes the pin and makes nothing. If the picture or the topic cannot be made, the pin goes, the page
says why, and nothing is left half-made; **Close** hides the page. A point on the ground or on the context makes a
topic with no object attached; the pin is still kept. Markup stays on after each markup, for the next one.

Every review topic of the project shows in VR as a marker: a coloured ball on a stem, red for an issue, blue for
a comment, yellow for a question and grey for another type, with its title above it. A topic stands at its pin
when it has one, otherwise at its first object; a topic with neither has no marker. A topic made, changed or
deleted on the desktop, by an undo or by importing a BCF file, shows at once. On the table the pins and the markers
keep their size in the room. The pin is kept in the project, not in BCF, which has no place for it.

## Comfort

Builder never turns or moves the view without you: only your head and your thumbstick turn it.

- **Snap turn** (the default): push the right thumbstick to the side to turn by a fixed angle, 30° unless you
  choose 15° or 45°. You turn about your own head, so you stay where you stand. Let the stick come back to the
  middle before the next turn.
- **Smooth turn**: the right thumbstick turns you steadily, 90° a second, while you hold it to the side. It is
  off by default; some people find it less comfortable.
- **The vignette**: while the view speeds up or slows down along the ground, the edges of the view darken, more
  for a stronger change of speed. At a steady speed, and at rest, there is no vignette. It is on by default.

The comfort settings are kept with the client's other settings, in the `[xr]` section of `settings.cfg` (see
[Getting it running from source](01-installation.md) for where it is). This build has no page for them in
**Settings** yet: to change them, close Builder and edit these lines.

```ini
[xr]
snap_deg=30
smooth_turn=false
vignette=true
```

`snap_deg` is 15, 30 or 45. A value that is not one of these, or a damaged line, gives the default.

## The frame-timing log

VR is comfortable only when every frame is ready in time. The frame-timing monitor records, for every frame, the
time the graphics card took, the time the render thread and the main thread took, the time between frames, the
draw calls, the primitives, the video memory in use, and the streaming time: what loading the terrain, the
context and the track around you took of the main thread. At the end of a recorded route it writes a log,
`xr_timing\<route>-<date>-<time>.json`, next to `settings.cfg`. The log gives each figure's median (p50), p90,
p99 and maximum, the number of frames, the frames over 22.2 ms (two refreshes at 90 Hz) and the frames over the
budget, with the look's switches, the size of each eye's image, the headset's refresh rate and the build's version.
In the headset, the wrist panel shows the monitor's last second.

### A recorded route

A route file plays the same review every time, so two measurements can be compared: a cab ride from a given time
of a run, a walk with teleports to given stations and a full turn in snap turns, and the model on the table, turned
and shown at two scales. `--xr-route <file>` among Builder's own arguments plays one once the project is shown,
entering VR if it is not entered yet. Its log, `xr_timing\<route>-<date>-<time>.json`, holds each part of the
route and the whole, the budget the route file gives with the check of each figure, the refresh rate Builder asked
for, and the frame cap it ran with. The route of scenario 1 is
`client\addons\coypu_xr\route\vr_route_scenario1.json`; it names its project by a path under `${COYPU_DATA}`.

`tools\run_vr_proxy.ps1 -Screen <monitor>` measures that route without a headset: it starts the backend and
Builder with the simulated headset described below, on the monitor you name, with vsync off and at most 90 frames
a second, plays the route, and prints each part's figures and the check of each. It needs `COYPU_DATA` set to your
data folder. `-AllowNetwork` lets the first run fetch the terrain the project needs; without it the run stays
offline.

### When a single frame is long

A single long frame is felt as a jerk. The route's log lists the ten longest frames (`longest_frames`): when and where
each came, how its time divides into the scripts (`process_ms`), the work put off to the frame's end (`deferred_ms`),
the drawing (`draw_ms`), the physics and the rest, and what ran in it: tiles attached, replies from the backend,
shaders compiled. The console prints the three longest, and `run_vr_proxy.ps1` prints beside each how busy the PC was in that
second.

A long frame in which nothing ran, marked `THE PC WAS FULL`, comes from other programs: when they use every
processor core, Windows makes Builder wait its turn. Before you review in VR, close programs that work hard in the
background, and after switching the PC on give it several minutes to finish starting.

## Without a headset

For development, `--xr-mock` among Builder's own arguments (after `--`) puts a simulated headset in place of
OpenXR: it reports two eyes of 2,064 × 2,208 pixels and a running session, so **Enter VR** works and the desktop
shows the left eye as a headset would get it. It needs no OpenXR runtime.

```powershell
tools\godot\Godot_v4.7.2-stable_win64.exe --path client -- --xr-mock
```

---

Previous: [Offline rendering with Blender](29-offline-rendering.md) · [Contents](index.md) · Next: [Doubling
a section of line](31-doubling-a-section.md)
