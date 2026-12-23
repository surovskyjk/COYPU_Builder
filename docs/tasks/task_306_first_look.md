# T-306 — The first look: ground, light and a start page

**Milestone:** Phase 4, interface. **Depends on:** T-237, T-245, T-268, T-301. **ADRs:** 0010, 0019, 0023.

An audit of this morning found that nearly every picture of the default look is a track floating in black, and that an empty start is a black field whose only hint names neither New nor drawing.

## Contract, in this order (cut from the end)

1. **A start page in the 3D view** while no project is open: New project…, Open…, Open the sample, the recent projects (up to five, with a missing file marked), and Manual. One card, keyboard and pointer, in both styles, gone as soon as a
   project opens. The sample is the synthetic one the repository ships; the manual opens the local file of the interface's language, or the text says where it is. F1 opens the manual's index anywhere.
   T-299 changes New project's fields and what is disabled without a project: only call its command.
2. **A ground to stand on.** In the default (engineering) look without terrain: a level grid at the project's height, 10 m lines with stronger 100 m lines, fading with distance, never in front of the track, no z-fighting with a corridor or a
   terrain, off as soon as a terrain covers the place, a switch in the Look settings, and never in an export or a still unless it is on. One draw call; nothing in VR unless it is on there.
3. **A background that is not black.** The default look gets a quiet vertical gradient, light in the light style and dark in the dark one, with the present labels, track and selection colours still readable on it (at least 3 : 1 for lines, 4.5 : 1
   for text without a card). An existing user setting stays as it is. Captures that compare pictures keep their own background.
4. **The presentation look's sky** at midday in June is blue, not grey-brown (sun height decides; the evening stays warm).

## Acceptance criteria

1. Client unit tests per item (what shows when, the recent list, F1, the grid's switch and height, contrast by formula). The capture and golden-picture tests that change are named with the reason.
2. Captures at 1280 × 800: the empty start in both styles, a design without terrain from above and from the cab, with terrain, and the presentation look at 12:00 and 20:00. Before and after, judged.
3. The frame time of the Kralupy cab run does not grow by more than 0.2 ms.

## As built

- **Start card** (`coypu_shell/ui/start_page/start_page.gd`): shown once the scene has asked the backend and no project is open
  (`Session.project_id()` is empty), centred in the free 3D view in both styles. Each button calls `ProjectFiles`; the new
  `open_run_file(path)` opens a run without the picker. A recent project whose file is gone is marked, and a click takes it off the list.
- **The sample** is the run the quick start opens (`kralupy_neratovice_092.coypu`). The repository ships no synthetic project ready to
  open: the scenarios are recipes that take a build. The button is absent where the file is.
- **F1** (`manual_help.gd`): the main window and every other window, once per press. The language is the one the interface shows, so
  English until a Czech translation is loaded, whatever the system's locale. The status line always names the file.
  The card is a focus region of its own (F6), and takes the keys from the view as it appears.
- **Ground grid** (`coypu_viewport/view_looks/ground_grid.*`): one quad, drawn first among the see-through surfaces and at the far end
  of the depth range, so nothing opaque is ever behind it. Lines lie at round E and N, and follow a shifted render origin.
  Its height is the project's, less 0.9 m of build-up, **in steps of 5 m** to the level under what the camera looks at: at the fixed height
  the cab of the sample run was already under the grid. A step is eased. `TerrainField.covers` hides it over a shown terrain.
  The switch is **Show ground grid** in the Look section of the view mode menu, kept in `[view] ground_grid`, on by default.
- **Background** (`background_gradient.*`): a sky shader without a sun, with reflections disabled, so no surface is lit differently. The
  marks over the view are bright, so 3 : 1 bounds the light style's gradient to a slate (relative luminance under 0.065). A paler
  one needs dark outlines on every mark first. The corridor's translucent selection fill lies on surfaces and is not counted.
- **Captures** keep the plain background and no grid, unless a scenario or a shot sets `"first_look": true`; `"project": "none"`
  starts one without a project. So no picture comparison and no measured scene fraction moves.
- **Presentation sky**: from 10° to 30° of sun height the air changes from the engine's own values to less haze and more blue. The
  lower hemisphere is darkened by the sky's added energy, so the ground keeps its colour. Below 10° nothing changed.
- **VR** keeps the plain background and has no grid and no switch for one.
- **Tests changed**: `test_view_look` (the engineering background is the gradient; the ground colour as shown), `test_view_state` and `test_xray` (18
  menu entries). New: `test_first_look`.
