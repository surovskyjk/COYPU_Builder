# T-313: VR that explains itself

**Milestone:** P4.M4. **Depends on:** T-237 to T-240, T-296. **ADRs:** 0011, 0026.
The user asks: does VR come with its own interface and show where the controllers are, and is it easy to use? Today: a panel above the left wrist, a ray from the right hand, cab, walk and table modes, measuring and marking. But **no controller is drawn**, nothing says which button does what, the panel must be discovered by
turning the wrist, VR can only be entered when the app was started for it, and only right-handed use is thought of. The first session with the headset is on the next day.

## Contract, in this order (cut from the end)

1. **Hands you can see.** In each hand a controller at its true pose. Use the runtime's own model through the engine where the runtime offers it (check what Godot 4.7.2 has built in; no plugin), else a neutral model made in code. Pressed buttons and the stick move or light up. Without tracking the model fades out and the panel says so.
2. **What each button does.** Short labels with a thin line to the button, for the present mode only: shown for the first 20 s in a mode, whenever the user looks at the raised controller for half a second, and always while *Help* is on. The table of actions per mode and hand is one data table, used by the labels, the panel's help page, the manual and the tests.
3. **A welcome.** On entering VR a panel stands 1.5 m in front at eye height: *Ride in the cab*, *Walk*, *Model on a table*, *Show me how* and the comfort choices. *Show me how* is five short steps (point and press, move, turn, open the panel, turn and scale the table); each waits for the user to do it, can be skipped, and is offered once.
4. **The panel.** Reached by the menu button as well as by the wrist, and it can be placed in the room. Targets at least 2.5° wide and text at least 1.0° high at the panel's distance; hover, press and disabled states; a short vibration on hover and press. Pages rather than small print: *Go*, *Tools*, *Look*, *Help*. *Go* lists places: stations, stops, bridges, junctions, the start.
5. **Moving.** The arc shows where you will stand and, by turning the stick, which way you will face; a place that is not allowed is marked with its reason. Leaving the cab puts you beside the train, not inside it. A lost or odd position has one way back: *Recentre*, also by holding the menu button.
6. **For everyone.** Left-handed use (the hands swap roles), seated use (the eye height is raised to a standing one), snap angle, vignette, text size. Kept in the settings and also shown in the desktop's Settings.
7. **From the desktop.** *Enter VR* works from a normal start: it says that the app must restart for it, asks to save, and restarts in VR mode with the same project and view. If no headset or runtime is found, it says which of the two is missing and what to do. The desktop shows what the wearer sees and offers *Recentre* and *Leave VR*.

## Limits

ADR 0026 stands: nothing turns the view but the user, the budgets of its §5 (the labels, models and panels add at most 0.6 ms of GPU time and 40 draw calls), no OpenXR in a normal start. Texts through `tr()` with their Czech, numbers through `Fmt`. No product name except where the manual already names the reference headset.

## Acceptance criteria

1. Unit tests with `MockXRInterface`: the action table against the real bindings (each action named exists and is used in that mode), labels' life, the five steps, both hands, angles of targets and text computed from the pixel sizes, restart arguments, every message when something is missing.
2. Pictures through the mock's eye: the welcome, labels in each mode, each panel page, the arc on allowed and refused ground, in English and Czech; judged for legibility at the headset's angular resolution (about 20 px per degree).
3. The proxy route's frame times before and after. Manual chapter 30 (en, cs) rewritten around the first five minutes, with the table of buttons, and `docs/xr/headset_sessions.md` with a check for each point.

## As built

- **One table.** `coypu_xr/xr_actions.gd` holds the eleven actions with their modes, hand and button. The labels, *Help*, the manual's table and `test_vr_actions.gd` read it.
- **Bindings.** The action map had no binding for the profile of the reference controllers and none for the menu button; both are there now, with the basic controller's profile too.
- **Hands** (`hands/`). The runtime's models come through the engine's render-model extension, asked for only on a running OpenXR session; until the runtime draws a hand, and in the tests, a model made in code stands there, in one draw. The plates and lines of a hand's labels are one mesh, and each label is one text. The labels stand on the outer side of a hand, and on the inner side once it is 24° or more to the side of the view, so they stay in sight.
- **The panel's button is Y** (B for a left-handed user), the upper button of the hand without the ray, because some headsets keep the menu button for themselves. The menu button does the same where it reaches the app. Held for 0.8 s, either is *Recentre*, in every mode. The lower button, X, is *Help*; the lower button of the pointing hand plays and pauses in the cab.
- **The panel** has the pages *Go*, *Tools*, *Settings* (the contract's *Look*) and *Help*, and one more for the chainage. It is 0.32 × 0.24 m at the wrist, 1 m or 1.5 m away in the room, and keeps the same angles at each.
- **The welcome and the steps** (`guide/`) come on entering, except when a recorded route plays, so the proxy measures the same as before.
- **Moving.** The arc is drawn with a ring and an arrow. The reasons are three: too steep, not a place to stand, too far. The train counts as a place where one cannot stand, although the pointing collision has no vehicles: the arc is cut against the boxes of the bound trainset only.
- **For everyone.** Six choices in the `[xr]` section of the settings, on the welcome, on *Settings*, and in the desktop's Settings (`vr_settings_row.gd`), which also has the switch for the runtime's own models.
- **From the desktop** (`desktop/`). The app restarts through the engine with `--xr-mode on` and its own new switches `--vr` and `--vr-resume`, because the engine does not list `--xr-mode` to the app. The view goes through a file in the user's folder that is read once. A runtime is looked for in the system's registry, without starting it. A bar above the 3D view has *Recentre* and *Leave VR*, or *Cancel* while the app waits for the headset.
- **Before the first session** (a repair round after a review by reading):
  - VR settles once the session is *focused* and the head has been calm for 0.25 s, not at the desk's pose. A leave
    the runtime caused keeps the mode, the place and the measurement, and VR goes on by itself; the user's own leave
    keeps nothing. The train stands while the headset is off.
  - A camera more than 3 m above the ground starts the user on the ground it looked at. Where that is the track, the user
    stands beside it, on the camera's side: a train may stand there.
  - The vignette's angle is counted from each eye (`VIEW`), not from between them.
  - The panel, its ray and the dot are drawn over everything, and a controller before the panel over the panel.
  - In VR the 3D view renders on whatever page the desktop shows, with the window minimised, and without the
    window's vsync, which would hold the frames to the monitor's rate.
  - A lost session, or 30 s of waiting, offers the restart in the bar. **Y** closes a panel shown by the palm, and
    **X** hides the labels in the first 20 s too.
- **Not done here:** the frame times (criterion 3), which are measured on a quiet PC, and the headset itself: how the runtime's own models look and whether its menu button reaches the app are checks of the first session.
