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
