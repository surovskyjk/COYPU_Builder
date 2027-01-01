# Client feature addons

ADR 0012, decision 3. The Godot client is split into feature addons under `client/addons/coypu_<name>/`. Each
addon declares the addons it may use in its `addon.cfg`, and `tools/check_deps_client.py` checks every script
and scene against those declarations. The composition root (`client/scene/main.tscn`, `client/scene/main.gd`,
`client/project.godot`) stays at the client root, and so do the tests (`client/tests/`) and the capture tooling
(`client/tools/`).

## Addons

| Addon | Holds | Depends on |
|---|---|---|
| `coypu_core` | autoloads `Origin`, `EventBus`, `Backend`, `Session` (`core/`, with `cli_args.gd`); IPC (`ipc/`); the domain mirror (`domain_mirror/`); the timeline state and trainset kinematics (`playback/timeline_state.gd`, `playback/trainset_kinematics.gd`) | nothing |
| `coypu_viewport` | cameras (`cameras/`); the playback controller (`playback/playback_controller.gd`), the permitted speed of a track (`playback/permitted_speeds.gd`) and the track under the train as it is now (`playback/driven_line.gd`); the 3D scene: terrain, track, vehicles, context, gizmos, world (`scene/`); view capture and view-mode materials (`view/`, `view_modes/`) | `coypu_core` |
| `coypu_profile` | the Profile panel (`profile_panel.gd`), its edit layer for VPIs (`vpi_handles.gd`, `vpi_drag_tool.gd`) and the bands under it (`bands_strip.gd`) | `coypu_core`, `coypu_viewport` |
| `coypu_plan` | the plan view: its camera rig (`plan_view_mode.gd`) and its overlay of chainage, curve marks, scale bar and north arrow (`plan_annotations.gd`) | `coypu_core`, `coypu_viewport` |
| `coypu_checks` | the checks (T-190): the client's copy of the results and the packs (`checks_session.gd`), the issue list (`issue_list.gd`), the Checks group of the ribbon (`checks_group.gd`), the issues in the 3D and the plan view (`issue_overlay.gd`) and the Checks row of the bands (`limit_bands.gd`) | `coypu_core`, `coypu_viewport`, `coypu_profile` |
| `coypu_shell` | the UI: shell, ribbon, docks, presets, themes, dialogs, panels, widgets (`ui/`); user preferences (`settings/`); the icons (`assets/`) | `coypu_core`, `coypu_viewport`, `coypu_profile`, `coypu_checks` |
| `coypu_library` | the library and placement (T-193): the catalogue filter and favourites (`library_catalogue.gd`), the library panel and its cached thumbnails, the Place, Array and Scatter tools and their preview loop, the ghost, the object layer (one MultiMesh per mesh key per tile), the object gizmo and the object Inspector section, and the Import model dialog (`model_import_dialog.gd`, T-193 Part B); `library_editor.gd` wires them to the ribbon's Model tab | `coypu_core`, `coypu_viewport`, `coypu_shell` |
| `coypu_structures` | the structures (T-195): the Structure tool and its ghost (`structure_tool.gd`), the placed structures' meshes (`structure_meshes.gd`), the Inspector's Structures section (`structure_inspector_section.gd`) and the controller that wires them to the ribbon and the Inspector (`structure_editor.gd`). The profile draws the structures itself, from `alignment.ground_profile`; `main.gd` tells it when they change | `coypu_core`, `coypu_viewport`, `coypu_shell` |
| `coypu_systems` | systems by rule (T-198): the Systems group of the ribbon (`systems_group.gd`), the dialog per rule (`rule_dialog.gd`), the rule's ghost and its preview loops (`rule_ghost.gd`), the swept meshes drawn from `generator.mesh` (`swept_meshes.gd`), the rule's Inspector section (`rule_inspector_section.gd`) and its sentences (`systems_text.gd`); `systems_editor.gd` wires them to the ribbon's Model tab and the Inspector | `coypu_core`, `coypu_viewport`, `coypu_shell`, `coypu_library`, `coypu_checks` |
| `coypu_junctions` | placing and editing junctions (T-188): the placement tool's state machine and its preview loop (`junction_tool.gd`), the picks on the frame tables (`junction_picks.gd`), the ghost (`junction_ghost.gd`), the junction layer with its meshes, legs, flagged markers and outlines (`junction_layer.gd`), the plan view's symbols and labels (`junction_plan_marks.gd`), the family picker (`family_picker.gd`), the Inspector section (`junction_inspector_section.gd`) and the translated sentences of the backend's keys (`junction_messages.gd`); `junction_editor.gd` wires them to the ribbon's Junctions tab, the Layers panel and the topology dialog | `coypu_core`, `coypu_viewport`, `coypu_shell`, `coypu_alignment`, `coypu_plan` |
| `coypu_drainage` | the ditches, the pipes and the manholes (T-330): the Drainage group of the ribbon (`drainage_group.gd`), the Draw… tool (`drainage_draw_tool.gd`), the meshes with the pick of one element, the ghost and the selection's mark (`drainage_meshes.gd`), the table (`drainage_table.gd`), the Inspector's section (`drainage_inspector_section.gd`), the colours of a cross-section's parts (`drainage_cuts.gd`) and the words (`drainage_text.gd`); `drainage_editor.gd` wires them to the ribbon's Model tab, the 3D view and the Inspector | `coypu_core`, `coypu_viewport`, `coypu_shell`, `coypu_cables` |
| `coypu_measure` | the measure tool (T-202): the tool's modes, points, typed input and ghost loop (`measure_tool.gd`), the ghost line, markers and pointer cross (`measure_ghost.gd`), the panel with the snap settings and the results (`measure_panel.gd`) and the sentences of the values (`measure_text.gd`); `measure_editor.gd` wires them to the ribbon's Review tab and the 3D view. Every value is `measure.points`'s | `coypu_core`, `coypu_viewport`, `coypu_shell`, `coypu_library` |
| `coypu_labels` | the names in the 3D view (T-275): what may be named, from `label.list`, `label.model` and `label.names` (`label_store.gd`, `label_item.gd`), the layer that chooses and draws the labels (`label_layer.gd`, `label_art.gd`), and "Add label", picking and the Inspector's section (`label_editor.gd`, `label_card.gd`, `label_inspector_section.gd`) | `coypu_core`, `coypu_viewport`, `coypu_shell` |
| `coypu_navigation` | the map and the live figures (T-328), for the desktop and VR: the project's lines, stops and structures (`nav_model.gd`, `nav_track.gd`, `track_finder.gd`), the user's place (`nav_place.gd`), the figures and their words (`live_figures.gd`, `figure_set.gd`, `figure_text.gd`), the map and its imagery (`nav_map.gd`, `map_imagery.gd`), the desktop's card (`navigation_card.gd`, `figures_view.gd`, `map_button.gd`, `map_glyph.gd`); `navigation.gd` holds them and the user's choices. What they show and where a click goes is wired in `client/scene/navigation_wiring.gd` | `coypu_core`, `coypu_viewport`, `coypu_shell` |
| `coypu_tour` | the tutorial inside the app (T-323): the lessons as data (`lessons/*.json`, read by `tour_lessons.gd`), the names of targets, conditions and actions they use (`tour_registry.gd`), the course of a lesson (`guided_tour.gd`), the card and its place (`tour_card.gd`, `tour_placement.gd`), the ring (`tour_ring.gd`). What a feature alone knows is registered by the composition root (`client/scene/tour_wiring.gd`, `tour_work_steps.gd`) | `coypu_core`, `coypu_shell` |
| `coypu_trains` | several trains at once (T-295): reads the service plans, plays one and wires the picker, the Trains tab and the click on a train (`run_plans_editor.gd`), the tab (`run_plans_panel.gd`), the time-distance diagram (`plan_diagram.gd` the numbers, `plan_diagram_view.gd` the drawing), the dialog (`plan_dialog.gd`) and the words (`plan_text.gd`). The trains themselves are drawn by `coypu_viewport`'s `PlanPlayback` | `coypu_core`, `coypu_viewport`, `coypu_shell` |
| `coypu_xr` | VR (T-237): the session that enters and leaves VR (`xr_session.gd`), the XR rig with its camera, hands and comfort vignette (`xr_rig.gd`, `vignette.gdshader`), the controllers' inputs by the default action map's names (`xr_input.gd`, `openxr_action_map.tres`), the comfort turns and vignette (`comfort.gd`), the frame-timing monitor (`frame_timing_monitor.gd`), the left eye on the desktop (`xr_mirror.gd`), Enter VR and Leave VR in the ribbon's View group (`xr_ribbon_group.gd`), what each button does and the controllers' models and labels (`xr_actions.gd`, `hands/`), the welcome, the steps and the places (`guide/`), the restart in VR mode and the bar on the desktop (`desktop/`), and the scripted interface of the tests and `--xr-mock` (`testing/mock_xr_interface.gd`) | `coypu_core`, `coypu_viewport`, `coypu_shell`, `coypu_navigation`, `coypu_review` |
| `coypu_output` | real-time output (T-235): stills from an offscreen viewport over the 3D view's world (`realtime_still.gd`), 360° panoramas from six 90° faces (`panorama.gd`) turned equirectangular by `cube_to_equirect.gdshader`, whose mapping `cube_to_equirect.gd` holds and the tests check, the queue that makes them one at a time (`output_queue.gd`) the Output mode's panel (`output_mode.gd`), opened from the ribbon's Animate tab, and (Part B) the camera paths' list, timeline and preview (`camera_path_editor.gd`) and the video as a PNG sequence (`video_writer.gd`), which pose their camera on the rows `camera_path.bake` returns. The view's settling (`ViewSettle`) is `coypu_viewport`'s | `coypu_core`, `coypu_viewport`, `coypu_shell` |

Later feature addons (alignment, sections, junctions, library and placement, and so on) follow the same rules,
and `xr` is one more addon.

The layer order is `coypu_core` ← `coypu_viewport` ← `coypu_profile` ← `coypu_checks` ← `coypu_shell`; `coypu_plan`
sits on `coypu_viewport` beside them. The graph is acyclic.

## Layer choices

These are the places where the module had to go somewhere other than the first cut suggested, because its
imports demanded it.

- `core/user_settings.gd` moved to `coypu_shell/settings/`. It reads `UiPreset`, and core may not depend on shell.
- `playback/timeline_state.gd` and `playback/trainset_kinematics.gd` moved to `coypu_core`. The latter is the
  golden-validated domain mirror (`shared/golden/trainset_chain.json`), and both depend only on core.
  `playback/playback_controller.gd` stays in `coypu_viewport`: it drives `TrainsetNode` and the camera rigs, and core
  must not depend on the viewport.
- `view/` (ViewCapture) and `view_modes/` moved to `coypu_viewport`: they capture and style the 3D view.
- `ui/view/diagnostics_legend.gd` is a widget, so it stays in `coypu_shell`, which depends on the viewport.
- `assets/icons/` moved to `coypu_shell`. Only the ribbon and the two themes use them.
- `ui/profile_panel/profile_panel.gd` moved from `coypu_shell` to `coypu_profile` (T-175), with its edit layer and
  bands. The shell hosts it in its Profile tab, so the shell depends on the profile. The profile does not depend on
  `coypu_alignment`, nor the plan view on either: the composition root (`main.gd`) connects the alignment editor's
  edit mode to the profile, and the two views share the station cursor through `EventBus.station_hovered`.
- `coypu_junctions` (T-188) sits above the shell, as `coypu_library` does: the ribbon keeps the Junctions tab with an empty
  slot for the family picker (`Ribbon.family_slot`), the Layers panel a Junctions group the addon fills
  (`LayersPanel.set_junction_rows`), and the shell's dialogs the topology dialog, so the shell stays free of junction
  code. The addon uses `coypu_alignment` for the readout card it shares with the alignment tools, and `coypu_plan` for
  the plan view's projection and its label rectangles, so its symbols leave room for the plan's own labels. The legs'
  locked handles live where the handles do: `DesignSession.is_locked` and `AlignmentEditor.leg_lock_reason` in
  `coypu_alignment`, `VpiHandles.set_locked` in `coypu_profile`, joined by the composition root.
- `coypu_checks` (T-190) sits under the shell, which hosts its list and its ribbon group. Its Checks row joins the
  bands through `BandsStrip.add_row`, a seam of `coypu_profile`, and its overlay projects the frame tables itself
  rather than through `coypu_plan`. The composition root adds the overlay to the 3D view, the row to the profile,
  and goes to an issue (selection, station cursor, camera).
- `coypu_measure` (T-202) sits above the shell, as `coypu_library` does: the ribbon holds its Measure command on the
  Review tab, and the shell sends a ribbon key (M) through `Ribbon.command_invoked`, as a button does, so an addon's
  command reaches it. It uses `coypu_library` for the preview loop (one request in flight, newest wins) and the
  readout card the placement tools share.
- `coypu_output` (T-235) sits above the shell: the ribbon holds its Output command on the Animate tab, and the user's
  settings keep its results folder. It waits for the view through `ViewSettle` (`coypu_viewport`), which the composition
  root fills with every streaming source of the scene.

## Rules that the checker enforces

`python tools/check_deps_client.py` reads `client/addons/coypu_*/addon.cfg` and the scripts and scenes in each
addon. It exits 1 with a line per violation (file:line, the name or path used, and the rule broken) when:

1. a script uses another addon's `class_name` without declaring that addon;
2. a script reaches another addon's autoload without declaring it;
3. a script or scene refers to another addon's path (`preload`, `load`, `ext_resource`) without declaring it;
4. an addon refers to the composition root or to anything outside `res://addons/` (the bare `res://` is allowed:
   the backend is found beside the client);
5. an addon has no `addon.cfg`, its `depends` is not a list of addons, or the graph has a cycle.

Names in comments and in string literals are not uses. The checker prints the addon graph on every run.

`addon.cfg` format:

```
[addon]
depends=["coypu_core", "coypu_viewport"]
```

## Adding an addon or moving a file

The restructure is a script, `tools/restructure/apply_client.py`, driven by `tools/restructure/client_map.toml`.
The map records every client file's place: each file is under `[moves]` or covered by `[keep]`. A file the map
does not place stops the script before it changes anything. Add a new file by placing it in the map, then run the
script again. The script is idempotent.

To add an addon, add it under `[addons]` with its `depends` list, and move or keep its files in the map. Then
run `python tools/restructure/apply_client.py` and `python tools/check_deps_client.py`.

Class names do not change when a file moves. Only the `res://` paths in `.gd`, `.tscn`, `.tres`, `.import`,
`project.godot` and the tests change, and the script rewrites them.

## Landing procedure (ADR 0012, section 5)

This is the procedure that lands the restructure on a base. ADR 0012, section 5 removes the script once it has
landed. The mapping file stays in `tools/restructure/client_map.toml` as the record.

1. `python tools/restructure/apply_client.py --check`, to see the plan, the unplaced files and any map problem. It
   changes nothing.
2. For each unplaced file, add a `[moves]` entry to its addon, or a `[keep]` entry, in `client_map.toml`. For each
   map problem, fix the map.
3. `python tools/restructure/apply_client.py`. The second run must print `nothing to do`.
4. `godot --headless --path client --import`, with a fresh `APPDATA` and `LOCALAPPDATA`. It must change no tracked
   file: the script writes the `.import` hash that Godot writes.
5. `python tools/check_deps_client.py`, then the client suite.

The script rewrites `.gd`, `.tscn`, `.tres`, `.import`, `project.godot` and `.cfg`/`.json`/`.md` text in `client/`,
the Markdown listed in `[docs]`, and the layout block of `client/README.md` (between the `addons:begin` and
`addons:end` markers, which it inserts once).
