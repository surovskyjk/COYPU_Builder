# The headset sessions (T-240, contract 3)

The checklists of the two or three sessions with the user, after the proxy gate (ADR 0026 §6 and §7). Each
session is under an hour. The user wears the headset. The worker runs the app, reads the logs and ticks the
list. Nothing changes the user's system settings except the user: the active OpenXR runtime, the headset's
refresh rate and the link are the user's to set.

The results go to [vr_acceptance.md](vr_acceptance.md), one entry per run. Words stay generic: "the headset
vendor's runtime", "the PC VR platform's runtime", "the cable link", "the wireless link". No device serials, no
account names, and no screenshot that shows either.

## Before each session

- [ ] The proxy gate's last three runs are recorded in [vr_acceptance.md](vr_acceptance.md) and meet it, or the
      architect has accepted the margin by which they miss.
- [ ] The build is the one the record names: its version from the About dialog or the log's `version`.
- [ ] `COYPU_DATA` points to the data folder; scenario 1's project opens on the desktop, with its terrain
      fetched. The route file is `client/addons/coypu_xr/route/vr_route_scenario1.json`.
- [ ] The laptop runs on mains power, with its power plan on performance, and nothing else heavy is running. It was
      switched on at least 15 minutes ago: a processor filled by other programs stops Builder for up to about 100 ms at a
      time (T-296, F445).
- [ ] Builder is started normally, `tools\run_dev.ps1`, with its console visible to the worker: the restart in VR mode
      is one of the checks. `tools\run_dev.ps1 -VR` starts in VR mode at once, if the restart fails.
- [ ] The worker knows where the logs land: `xr_timing\<route>-<date>-<time>.json`, next to `settings.cfg`.

## Session 1, the setup

### Connecting, with *Connect a headset…*

The user does this from the button beside **VR** (T-324); the worker watches and notes where the user stops. The window
changes nothing on the PC. Its own marks are what is checked: a mark that is wrong is a finding.

- [ ] **Step 1** names the runtime that is active on this PC. Another one is wanted: the window says where its setting
      is, and the user sets it.
- [ ] **Step 2**: the user chooses the headset and the way, and follows the list. Note each line that does not match what
      the headset or the PC shows: menus change. Note whether the cable is seen, and after the list whether the runtime
      is said to run.
- [ ] **Step 3**: the user presses *Test the connection* and then puts the headset on, within 20 seconds of the line *Put
      the headset on now*. The greeting is seen, and the window shows the runtime with its version, the headset's name, the
      size of an eye and the refresh rates. Then once with the headset left on the desk: it says that the headset sleeps or
      that nobody wore it. Note how long the runtime took to answer, cold and running; everything ends within 60 s.
- [ ] After each test no second Builder is left in the task list.
- [ ] **Step 4** names the controllers' kind. Two hands without controllers: the headset follows the bare hands.
- [ ] **Step 5**: memory, graphics memory, mains power. *Little memory is free*: restart the PC now, not later.
- [ ] *Copy the report*, and paste it into the session's notes. No name, no folder of the user and no serial number is in
      it.
- [ ] **Enter VR** from the window: Builder restarts with the same project and view.

### The first ten minutes

In this order, before anything else. After each point stands what a fault would mean.

- [ ] **Do not minimise the app's window**, and leave it on its screen. The headset's view is made to go on without
      it, but not every graphics driver has been tried. A headset view that freezes when the window goes: the window
      still holds the frames back.
- [ ] **The headset is on the head before VR is pressed.** Then once again with the headset on the desk: press VR, put
      it on, keep still. The welcome stands straight ahead both times. It stands aside or behind: the pose of the
      desk was taken, so the runtime calls the session focused too early.
- [ ] **The floor is at the feet.** Hold a controller to the real floor: it touches the ground in the view. The ground
      too high or too low: the runtime's own floor is set wrongly; set the room up again in the headset. The user
      hangs in the air although the desktop looked at the ground: the terrain there was not loaded yet.
- [ ] **The controllers are where the hands are**, turned the same way. Shifted by a few centimetres: the grip pose of
      the profile differs. None at all: the runtime gives no profile the app knows; note its name from the console.
- [ ] **Trigger, Y, stick.** The trigger presses *Show me how*, Y closes the panel in view, and the stick turns by 30°.
      One of them does nothing: its binding is missing for this controller. All do nothing: the session is not
      focused; close the headset's own menu.
- [ ] **Walk**: one jump, then look down. The arc comes from the hand; the feet stand on the ground. A red ring
      everywhere: the pointing collision has no terrain there.
- [ ] **Table**: grab, turn, scale. The model swims against the hand: the scale of the tracking is wrong.
- [ ] **Cab, with one eye closed in turn.** Let the train start: the dark edge is centred for each eye. It is off to
      one side, and to the other side for the other eye: the shade's angle is not counted from the eye.
- [ ] **Turn the head quickly** left and right in the walk. The world stands still. It judders or doubles: frames come
      late. Read the panel's *Settings* page: at 90 Hz each figure must stay below 11.1 ms. The figures are good and it
      judders still: the runtime's rate or the link.
- [ ] **Headset off for 30 s, then on again**, during a cab ride. The train has stopped, and VR goes on in the cab by
      itself. The bar on the desktop waits for ever: note whether *Restart in VR mode* is there, and the console.
- [ ] **The runtime's own recentre** (usually its button, held). The user stands as after *Recentre*, and a panel in
      the room comes along. The view jumps aside: the runtime moved its space without telling the app.
- [ ] **Leaving**: *Leave VR* on the panel. The desktop shows its view and its look again, and does not wait for the
      headset. It waits: the runtime ended the session first.

**Check first** (open questions from the proxy pass):
- [ ] **The refresh rate over the cable.** On entering VR the console prints the `XrSession: refresh rate` line.
      Note the rates the runtime lists, whether 90 Hz was asked for, and the rate read back. If the runtime lists
      no rates, note it: the user sets 90 Hz in the runtime's own settings and the worker checks the line again.
      Also note the rate the runtime's performance overlay shows; it must agree with the line.
- [ ] **The table-top's known limits** (F227): far nodes anchored at the base point hidden when the focus is far
      from it; visibility ranges and levels of detail acting as if near; shaders that use world positions
      (terrain, water, sleepers, base-map lines) at the table's scale; flicker at the footprint's edge; Recentre
      on the table. For each, note whether it shows and whether it matters.
- [ ] **The table-top's cost.** The proxy found the table-top's main thread the slowest part (the pointer's pick);
      watch the panel's timing at 1:500 and 1:2 000 while pointing at the model.

**The first five minutes** (T-313). The user does this alone, with only the headset's own help; the worker watches the
desktop's mirror and writes down every place where the user stops or asks:
- [ ] **From the desktop.** *Enter VR* in a normal start says that the app must restart, asks about unsaved changes, and
      comes back with the same project and view. VR begins by itself once the headset is on. With the headset
      disconnected, the app says after the restart that the headset did not answer, and what to do.
- [ ] **The hands.** A controller is seen in each hand, where the hand feels it, and at the same angle. Note whether it
      is the headset's own model or the neutral one. A pressed button and the stick move or light up. A controller put
      behind the back fades out, and the panel says so.
- [ ] **The labels.** They are readable at arm's length, each line ends at the right button, and they go after 20 s.
      Looking at a raised controller brings them back; X hides them, and keeps them when none show. Note any that cross or cover each other.
- [ ] **The welcome.** The panel stands in front at eye height. The five steps of *Show me how* are done without help;
      note the time and the step that took longest.
- [ ] **The panel.** Y opens and closes it, and so does the turned palm. Note whether the menu button reaches the app or
      the headset keeps it. *Put it here* and *To the wrist* work. Every button is hit at the first try; the text is
      read without leaning in; the taps on hover and press are felt and are not too strong.
- [ ] **Moving.** The ring shows where one will stand and the arrow which way one will face. A red ring gives its reason.
      *Walk* from the cab stands the user beside the train. Holding Y for about a second brings the user back from any mode.
- [ ] **For everyone.** Seated: the eyes are at a standing person's height after *Recentre*. Left-handed: every button of
      the table works mirrored. The three text sizes, the turning angles, and the darkening of the edges on and off.
- [ ] **Leaving.** *Leave VR* on the panel and in the bar above the desktop's 3D view; *Recentre* in the bar.

**The tour** (T-325). The user takes it alone, after *Show me how*, from *Take the tour* on the welcome. The worker reads
the step at the foot of the desktop's 3D view and writes down where the user stops, asks, or presses something else:
- [ ] **The card.** It is read without leaning in, at both ends of its 1.2 m to 1.6 m, and in all three text sizes. It
      stands still while it is looked at. Turn away: it comes after about a second, and its way is never felt as the world
      moving. It swims or pulls at the eyes: note in which step, and whether the head turned or walked. Its letters are
      clean when the head faces it; towards the edge of the view fewer pixels are shaded, and they turn ragged.
- [ ] **Both eyes see one card.** Close one eye in turn: it stays at its distance, before the marks and behind the hand.
- [ ] **The drawn button** is recognised on the real controller without asking, in both hands.
- [ ] **A second entry.** *Leave VR*, then enter again: both eyes show the scene at once, and so they do the third time.
      No name label of the desktop hangs in the view. After leaving, the desktop's view is not squeezed, and a click selects what it is on.
- [ ] **On the track.** The orange marker is found by the card's arrow, seated on a fixed chair too. Four jumps reach the 20 m; note how many it took.
- [ ] **The ride.** The next stop is found on the panel by its orange frame. The start and the stop cause no discomfort.
- [ ] **Measuring.** The user stands at the ends of the sleepers and looks down at the rails: this is no strain. The two
      points are set at the first try, and the distance is within 5 cm of what the card says.
- [ ] **A markup.** The frame is round the object, and the ray hits it at the first try. *Find it again*: the marker is seen.
      The topic is deleted on the card, and gone on the desktop.
- [ ] **The model.** The masts, the platforms and the structures stand on the table with the track, and nothing of them is
      left at full size around the user. The ring in the middle of the table is understood as the place where one will stand.
      The table is drawn behind the ground that lies below its top: this looks right to both eyes, and not like a hole.
- [ ] **Comfort.** Each change is noticed at once. The dark edges are tried in a ride. Sitting down: the card follows.
- [ ] **The breaks.** Headset off for a minute in the middle of a step, then on: the same step, the card before the eyes.
      *End* and *Leave VR* are each found within a few seconds when the worker asks for them.
- [ ] **The tap** at the end of a step is felt, and told apart from the tap of the ray on a button.

**The repairs of the first session** (T-326). Only a real headset and its software can show these:
- [ ] **Close the VR software in VR**, with unsaved changes in the project. Within a few seconds Builder is back on the desktop
      with the same project, view and changes, and says why. The VR software does not report that Builder did not quit
      in time. Then once more from the desktop, with Builder in VR mode and VR left.
- [ ] **The task list after that**, and after ending Builder there by force: no backend is left some seconds later. After the
      forced end the next start offers the unsaved work.
- [ ] **The backend's memory** in the task list, with the sample open: note it at the start, after ten minutes of play, and
      after VR was entered and left five times. It was 1.1 GB; about 200 MB is expected.
- [ ] **The sample.** One stands beside the track with the train in front, on the ground, in nothing. A jump lands, and a
      markup can be put on the ground.
- [ ] **The tour in the sample.** The made-up ground looks like ground, does not cover the rails, and is gone after *End*. The step down on
      to it and up again is not unpleasant.
- [ ] **The labels** end on the right button in both hands. Note whether the headset's own controller or Builder's is drawn; the
      console says when the headset's model does not name its buttons.

**The setup:**
- [ ] The active runtime is the headset vendor's, and the link is the cable link. The user confirms both.
- [ ] Tracking: the floor height looks right standing and kneeling; Recentre faces the user forward and keeps the
      floor.
- [ ] Each mode once: the cab ride, the walk with one teleport, the table-top. The wrist panel is readable and
      every button answers the pointer.
- [ ] Comfort: a snap turn turns by the set angle and nothing else turns; the vignette narrows while the train
      accelerates and can be turned off; the table stays level while it is moved, turned and scaled.
- [ ] One route run: `--xr-route` with the route file, the runtime's performance overlay on. Record the log's
      numbers against each threshold and the overlay's counts of reprojected, synthesized and dropped frames, as
      the user reads them out.
- [ ] The list of fixes: each item with what was seen, where, and how often.

**The PC VR platform's runtime, over its wireless link** (the user's current setting; a short run, not gated):
- [ ] The user makes the PC VR platform's runtime the active one and starts its wireless link.
- [ ] Builder starts in VR mode and enters VR; note the `XrSession: refresh rate` line.
- [ ] One shorter route run, the overlay on if the platform has one. Record the log's numbers and the rate.

**If the vendor's runtime is not available** (it does not start, or the cable link does not come up):
- [ ] Note what failed, in generic words, and what the user tried.
- [ ] Run the setup list above with the PC VR platform's runtime over its wireless link instead.
- [ ] Record the rate the console line gives and the monitor's numbers from one route run. They are not gated:
      the acceptance stays with the vendor's runtime over the cable, in session 2.

## The table's edge, close scales and the drawing distance (T-340)

Ten minutes, in any session. Nobody has seen this in a headset before; the pictures made without one are the only check.

- [ ] **Table**, **Tools**, **1:10**: rails, sleepers and fastenings are sharp and still when the head moves; the
      scale feels right.
- [ ] Hold both grips and turn, move and scale the model slowly, then fast, at 1:10 and at 1:500: it follows the hands and
      never jumps, trembles or tilts.
- [ ] Drag the model across an embankment or a cutting: the ground at the middle stays at the table's top, and the change of
      height is calm.
- [ ] Walk around the table: the model ends at the edge on all sides, the earth and the ballast close it, both eyes see the
      same edge, and it does not shimmer.
- [ ] While the model moves, the cut sides follow without a gap that disturbs.
- [ ] Point past the edge and at a cut side: nothing is hit. Point at the model from the side, over the edge: it is hit.
- [ ] **Settings** on the panel: **Cut at the table's edge** off and on again. The first switch is quick, without a long stop.
- [ ] In the cab and in the walk, change the **Drawing distance** through its three values: the end of the land is haze and
      no line, the horizon is believable, and the frame time on the same page falls with a shorter distance.
- [ ] Record the frame time at 1:10, 1:500 and 1:5 000 with the edge on and off.
- [ ] With an online map on the ground, drag the model off the table and partly back: no name stands beside the table.
- [ ] Open the table from the cab and from the walk: the view is black for a moment, without a jerk, and the model is there whole.
- [ ] Pull the model 30 cm to one side and back: the land is there at once, nothing is loaded again.

## Session 2, the acceptance

- [ ] Each fix from session 1 checked, in the headset, by what was seen then.
- [ ] The active runtime is the headset vendor's, over the cable link, at 90 Hz: the console line and the
      overlay both say 90 Hz.
- [ ] The overlay is set so that a reprojected or synthesized frame would show (its reprojection or frame
      synthesis indicator on, not hidden).
- [ ] The full route three times. After each run, record the log's numbers against each threshold of ADR 0026
      §5, and the overlay's counts of reprojected, synthesized and dropped frames. The acceptance needs every
      number met in each run, no reprojected or synthesized frame, and under 1 % dropped frames.
- [ ] A review of scenario 1:
  - [ ] a cab ride over the new bridge;
  - [ ] a walk to a junction, and to the bridge;
  - [ ] the table-top over the stretch;
  - [ ] two measurements, one along the track and one across it, read on the panel.
- [ ] The panel's **Map** page (T-328), on the wrist and placed in the room:
  - [ ] the names and the figures can be read without leaning in, and the arrow points where you look;
  - [ ] a pull of the trigger on the map takes you there on foot, sends the train there in the cab, and moves the model at the
        table; a hand that shakes a little still presses and does not drag;
  - [ ] a jump to a far place: is the step onto its ground, when it has loaded, comfortable?
  - [ ] the overlay's frame time with the page open against another page.
- [ ] One markup on a mast: its category and text chosen on the panel, then exported to BCF on the desktop.
- [ ] The BCF imported in a fresh project: the topic opens on that mast.
- [ ] One shorter route run with the PC VR platform's runtime active (the user switches it): its numbers are
      recorded, not gated.
- [ ] The user's comfort confirmation, asked as three questions and recorded in their words:
  - [ ] Did the view ever turn without your input?
  - [ ] Was the table level?
  - [ ] Could you use the panel?

If 90 Hz is missed after the tuning, record the numbers at 90 Hz and at 80 Hz. 80 Hz becomes the acceptance rate
only with the user's explicit agreement, recorded word for word in the acceptance record.

## Session 3, only if needed

- [ ] Each fix from session 2 checked in the headset.
- [ ] Any acceptance run of session 2 that did not meet its numbers, run again: three full routes over the cable
      at 90 Hz with the vendor's runtime, recorded as in session 2.
- [ ] The comfort questions again, if a fix touched the rig, the panel or the comfort settings.
