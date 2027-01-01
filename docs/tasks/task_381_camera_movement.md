# T-381: Moving the view on the PC

**Milestone:** M12, the desktop's 3D view
**Decisions this implements:** [ADR 0026](../adr/0026-xr-and-precision.md) §2 (float64 anchors); no decision changes.
**Language of the work:** British English. Every new text in the interface has its Czech and German in `client/locale`.

## Context

The user finds panning and tilting the scene on the PC poor. The code explains why (`cameras/orbit_camera.gd`):

- Panning uses a fixed speed (`PAN_SPEED * distance`), so the ground does not stay under the pointer. It also moves along the screen's up
  direction, so a tilted view climbs or sinks as it is dragged, and the pivot ends in the air or under the ground.
- Turning goes about a pivot the user cannot see and did not choose, often far from what they look at.
- The wheel zooms to the middle of the view, not to the pointer, in visible steps of 10 %.
- The camera stops at the pivot's height, can pass through a hillside, and cannot look up at a bridge or the wires.
- There is no movement with the keyboard and none with a touchpad's gestures.

## Contract

1. **Grab the ground.** A pan holds the point under the pointer: at the end of a drag it is within 2 px of the pointer, at any tilt,
   distance and window size. The point is where the pick ray meets the scene, else the level through the pivot. The pivot keeps its height
   above the ground: panning never changes the camera's height above it by more than the ground's own shape does. Near the horizon the speed is
   limited so that one pixel never moves the view by more than a tenth of its distance. **Shift** and drag moves the view up and down.
2. **Turn about what you point at.** A turn uses the point under the pointer when the button goes down. A small mark shows it while the
   button is held. Nothing jumps when the button goes down or up. Empty sky: the present pivot.
3. **Zoom to the pointer**, for wheel and pinch: the point under the pointer stays within 2 px. The steps are eased over about 120 ms and add
   up when the wheel is turned quickly. Zooming in slows before a surface and never goes through it.
4. **Tilt** from straight down to 60° upwards. The camera keeps at least 1.5 m above the ground and outside the terrain; it slides over it.
   It may go under a bridge and into a tunnel that has an inside.
5. **Keys:** W, A, S, D move over the ground, Q and E down and up, the arrows turn and tilt, Shift is quick, Ctrl slow. The speed follows
   the height above the ground. They work only while the 3D view has the focus and never take a key another command uses: check the shortcut
   list, and name each clash and its answer in the report.
6. **Touchpad:** two fingers pan, a pinch zooms, two fingers with Alt turn.
7. **Settings** (group *Moving the view*): speed of turning, panning and zooming (25 to 300 %), turn the vertical direction round, glide on or
   off, zoom to the pointer or to the middle, and the buttons as they are now or as in common CAD programs.
8. **Glide:** a drag let go while moving runs out within 0.3 s. A click, a key or a fly-to stops it at once. Off when the system asks for less
   motion.
9. The following of the train stays: a pan while it follows keeps its offset. Fly-to, held points, the review viewpoints, camera paths and
   the captures show the same views as before.

The arithmetic goes into a class of its own (`cameras/view_motion.gd`, `ViewMotion`) without nodes, in float64 relative to the base point, so
that it is tested without a scene. `OrbitCamera` keeps its public methods and their meaning. The plan view gets points 3, 6 and 8 only.

## Acceptance criteria

1. Tests of `ViewMotion` for points 1 to 4 at distances of 2 m, 60 m, 2 km and 15 km, tilts of 2°, 20° and 80°, and 30 km from the base point.
2. Tests of the whole path from the mouse event to the view, with a moved render origin in the middle of a drag.
3. The work of a frame while dragging: one ray at the start of a drag, none for each frame; median of the camera's update at most 0.1 ms.
4. Before and after, measured the same way: how far the ground slips from the pointer in a pan of 400 px at 20° tilt.
5. The manual's chapters 04 and 11, in every language it has, and the Keyboard window follow.
6. All gates and the client's unit tests pass.

## Limits

No new dependency. The VR modes, the cab, the view in front of the train and the wayside camera stay as they are.
One thing of the cab may be done with it: finding F605, the 2 to 4 ms a frame that looking round there costs (`CabRide.view_cover`).
