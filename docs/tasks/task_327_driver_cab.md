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
   | speed, acceleration, forces | `run.get` (`RunTable`) | no force gauge |
   | permitted speed | `speeds.get` for the run's own tier, not stale | *No permitted speed*, and no mark on the dial |
   | next stop | the run's stops | the line is left out |
   | gradients | the alignment's frame table | an empty strip |
   | time | the playback's clock, named *Run time*, or the plan's | – |

3. **Switches**: headlights, cab light, wipers, sun blind, display brightness. The mouse and the pointing hand's trigger press them, by one
   and the same picking in the cab's own axes; each has an effect one sees. The power and brake levers follow the run and move nothing.
4. **In front of the train**: a fourth viewpoint, ahead of the leading car with nothing in view but the line, on the PC and in VR.
5. **Inside the cars**: seats, tables, luggage racks, doors, gangways and lights, drawn only for the car the camera is in and its neighbours.

## Interfaces

- `CabLayout.of(spec) -> CabLayout`: `eye`, `floor_y`, `desk`, `kind`; `CabCamera.eye_offset(spec)` keeps its signature and reads it.
- `Car.show_inside(Car.Inside)`: `NONE`, `PASSENGER`, `CAB`. `Car.cab() -> CabInterior`.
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

## Out of scope

Driving the train; sounds; weather; cabs of wagons and coaches; a certified or complete ETCS display.
