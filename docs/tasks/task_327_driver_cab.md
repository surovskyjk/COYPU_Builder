# T-327: The driver's cab

**Milestone:** P4.M4. **Depends on:** T-161, T-238, T-310, T-313. **ADR:** 0007, 0025, 0026. Make visuals look better.
Riding in the train should feel like sitting in a real European cab, in VR and on the PC. Today the cab view hides the leading car and shows
nothing in its place, and a car seen from the inside is a box with rows of simple seats.

## Contract, in this order (cut from the end)

1. **The cab.** Every look with a cab ([`VehicleLook.cabs`]) gets one that is modelled from the car's own shell, so the windscreen and the
   pillars one looks past are those seen from outside: a desk, the driver's seat, side windows, a back wall with a door, the power and brake
   controller, the direction switch, two gauges, a radio, the vigilance pedal and the emergency brake. A road vehicle has a wheel and pedals.
   `Car.BODY_LAYER` stays out of the cab camera (T-161); what the cab shows is drawn by nodes of its own.
2. **The driver's display**, drawn by the client in the manner of an ETCS display and marked on it as *an illustration, not a certified
   display*: the speed dial, the permitted speed, the distance to the next lower speed or stop, a planning strip with gradients, and the time.

   | Value | Source | When there is none |
   |---|---|---|
   | speed, acceleration, forces | `run.get` (`RunTable`) | the gauge says *No forces* |
   | permitted speed | `speeds.get` for the run's own tier, at most the design's line speed, for a run not out of date (`PermittedSpeeds`, as on the map, T-328) | *No permitted speed*, and no mark on the dial |
   | next stop | the run's stops | the line is left out |
   | gradients | the alignment's frame table | an empty strip |
   | time | the playback's clock, named *Run time*, or the plan's | – |

3. **Switches**: headlights, cab light, wipers, sun blind, display brightness. The mouse and the pointing hand's trigger press them, by one
   and the same picking in the cab's own axes; each has an effect one sees. The power and brake levers follow the run and move nothing.
4. **In front of the train**: a fourth viewpoint, ahead of the leading car with nothing in view but the line, on the PC and in VR.
5. **Inside the cars**: seats, tables, luggage racks, doors, gangways and lights, drawn only for the car the camera is in and its neighbours.

## Interfaces

- `CabLayout.of(spec) -> CabLayout`: `eye`, `floor_y`, `desk_y`, `kind`; `CabCamera.eye_offset(spec)` keeps its signature and reads it.
- `Car.show_inside(on)`, `Car.is_inside_shown()`, `Car.inside()`, `Car.cab() -> CabInterior`, `Car.show_to_cab(on)`, `Car.set_lamp_level(level)`,
  `Car.holds(point)`.
- `CabRide`: decides each frame which insides are drawn, asks for the permitted speeds, draws the display and takes the presses, for the PC and VR alike.
- `CabSwitches`: the state, `press(id)`, `changed(id)`. `CabInterior.control_at(from, direction) -> StringName` in the car's axes.
- `CabReadings.read(...) -> Dictionary`: pure; every value shown on the desk comes from it.
- `CameraManager.Mode.FRONT` and `XrRig.Mode.FRONT`.

## Limits

ADR 0007 and 0026 stand: no request from `_process`; VR keeps 9.0 ms, 2 500 draw calls and 4 M triangles. The cab adds at most 25 draw calls and
60 000 triangles, a car's inside at most 90 000 triangles and 2 draw calls. The display is drawn anew at most five times a second and only while the cab
is shown. No downloaded models, no maker names, no logos. A budget of T-310 for a car seen from outside does not change.

## Acceptance criteria

1. Every catalogue set whose leading car has a cab: the eye is inside the shell, looks through glass, and sees the track 15 m ahead over the desk.
2. `CabReadings` over made-up runs, both directions: the next lower speed, the stop, the gradients' signs, and nothing where the project has nothing.
3. Every switch pressed by a mouse event and by a controller's trigger; its effect read from the scene.
4. The view in front of the train has no part of the train in its frustum, on both sides of the rig (PC, VR).
5. Pictures of each kind of cab, by day and in the evening, of the inside of a car and of the view in front. Chapters 04, 05, 11 and 30 (en, cs).

## Deliverables

`client/addons/coypu_viewport/scene/cab/` (new), `scene/vehicles/vehicle_saloon.gd`, `cameras/ride_camera.gd`, `cameras/front_camera.gd` (new); the
vehicle scripts, the camera manager and the cab camera of `coypu_viewport`; the ribbon and an icon of `coypu_shell`; the cab mode, panel, actions, pointer
and rig of `coypu_xr`; `RunTable` of `coypu_core`; `VideoWriter` of `coypu_output`; `client/scene/main.gd`, `client/project.godot`; the picture stage
`client/tools/capture/cab_stage.tscn` with its made-up line `cab_line.gd`; the names of the cameras in `scenario.gd`, `capture_driver.gd` and `kralupy_m2.json`; ADR 0026; `.gitignore`; tests; the translations; chapters 02, 04, 05, 11, 28 and 30, and the index.

## Pictures

`client/tools/capture/cab_stage.tscn` needs no backend and no graphics card, so it also runs under `xvfb-run` with Mesa:
`godot --path client res://tools/capture/cab_stage.tscn -- --out=<folder> --size=1280x720 --shots=emu_generic/cab/day/pitch=-9,emu_generic/front/day`.
A shot is `<catalogue file>/<cab|front|saloon|outside>/<day|evening>/key=value…`.

## As built

- A cab is modelled from the car's own shell, once per kind of car, and built one part a frame after a train comes, so entering it halts nothing.
- The driver's seat is in the middle of a train's or a tram's cab and on the left of a road vehicle's. The PC's camera looks 9° down, so that the desk's
  keys are in the picture, and up to 20° where a panel floats over the lower part of the view (Sandbox), so that the keys stand over it. That is reckoned
  as the cab is entered and with F, not while a panel opens. Dragging looks round, up to 150° to each side, and F looks ahead. In VR the view never turns by itself.
- The headlights begin dimmed, as they burned before; *full* is 1.7 times as bright. The switches keep their positions when another train comes.
- The clock on the display is the run's or the plan's and is named so. Builder has no time of the day.
- The gauges show force and acceleration, not brake pressure: the project has no brake pressure.
- A road vehicle has the wheel, the driver's display, the keys and the emergency button, but no gauges, radio or list of stops.
- The mouse wheel narrows the view down to 18°, to read the display from the seat; F undoes it. In VR one leans in.
- By day the headlights change nothing one sees from the seat but their key; in the evening they light the track.
- Kinds of car are built in parts of 8 to 55 ms right after a train is loaded; in VR those are single long frames at the load, not on entering.
- The radio says *no connection*, and the emergency brake, the direction switch and the pedal are only to be seen.
- The permitted speed is the track's, for the tier of the run and at most the design's line speed, by one rule for the desk and for the figures of the train
  on the map (`PermittedSpeeds`). It is shown for a run that is not out of date, an imported one included, and no text says that the run was computed with it. The dial
  marks a speed as too high only on a run Builder computed for the design as it stands. A run without a tier, or of one without computed speeds (TTP), has none.
  While the backend does not say what the line speed is, there is none either, and it is asked again after 2 s, then after pauses that double up to 30 s.
- Exported videos *with the run, in the cab* and their preview keep the eye of T-124 and show nothing of the train, whichever view was open. The fittings are on
  `Car.INSIDE_LAYER`, the bogies on their car's `BODY_LAYER`, `Car.mask_of` gives both cameras their mask, and the insides are not drawn for a camera that leaves
  that layer out.
- A leading car without a front cab (a coach, a wagon, `cab_ends` *none* or *rear*) has no driver's seat: the Cab view leaves the whole train out, as before.
- The multiple unit's nose got a window on each side, in the rear part of its black mask: its cab lies wholly in the nose, before the first window of the side
  wall, and would have had no side window. The windscreen is that of T-310. The locomotive's nose is as it was: its driver looks out through the window of the door.
- The models of the vehicles and of their insides are let go when the project changes.
- The gradients on the display are those of the track as it is now, and *Run out of date* stands over the dial when the card of T-328 says so: `DrivenLine` is the one
  source for both, `Fmt.distance` the one rounding of a distance. The speed, the stops, the time and the train's own place stay the run's.
- `CabRide.view_cover()` tells what of the desktop's view the desk and the walls take up, found with rays from the eye in cells of 1/24 × 1/15 of the view.
  Through `ViewClearance` every 2D overlay of the view keeps off it: the names (T-275) with their leaders, and the marks of the checks. It errs by up to a
  cell towards the window. The sun blind counts as glass.

## Out of scope

Driving the train; sounds; weather; cabs of wagons and coaches; a certified or complete ETCS display.
