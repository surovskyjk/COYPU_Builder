# T-141 — The timeline bar: transport, scrub, stops and readout; hover and click-to-seek on the Profile tab

**Milestone:** P1.M4 (second task) · **Depends on:** T-123, T-137, T-140, T-145, T-149 (the stop times) · **Blocks:** T-146 (its
playback tools drive the same transport)

## Context

Since T-123 a run plays, but only through temporary keys in `client/scene/main.gd`:
- Space plays and pauses;
- Home and End jump to the start and the end;
- `[` and `]` halve and double the rate.

The bottom slot's Timeline tab still shows the T-140 placeholder sentence. The T-137 B review moved a hover
readout and click-to-seek on the Profile tab to this task.

The architect's M4 defaults (ROADMAP, M4, 2026-11-27) apply:
- **The axis and the readout.** A time axis with a station readout.
- **Rates** from 0.25× to 16×.
- **Stop markers** from the run's stops.
- **Keys.** Space plays and pauses; the arrow keys step.
- **The VR seam.** ADR 0011's seam for this task: **the transport (play, pause, speed, seek) stays an API on
  `PlaybackController`, and the timeline bar is one client of it.** T-146's MCP tools and a later XR panel
  are other clients.

The user's notation decision stands: stations read "km 13.000", with a decimal point, in English.

This task is client only. The backend does not change.

## Preconditions

- **The playback.**
  - `client/playback/timeline_state.gd` (`TimelineState`) is the clock: `seek`, `play`, `pause`, `set_rate`
    (clamped to 0.25–16), `set_loop`, `advance` and one `changed` signal.
  - `client/playback/playback_controller.gd` (`PlaybackController`) advances it each frame, and poses the
    trainset from `RunTable.station_at(t)`.
  - It also emits `EventBus.playback_time_changed` and `playback_state_changed`.
- **The run table.** `client/domain_mirror/run_table.gd` (`RunTable`):
  - holds the `run.get` columns (`station`, `speed`, `accel`, and the optional forces) as float32 on a uniform
    `dt`;
  - its `direction()` is +1 or −1;
  - its `stops()` are `StopDTO` dictionaries: `station_m`, `dwell_s`, `name`, `stop_id`, `patterns`;
  - a stop carries no time.
- **The wiring.** `main.gd._wire_playback` builds the `TimelineState` and the `PlaybackController` for
  `Session.runs()[0]`. It hands the controller to the camera rig and to `profile_panel().bind_playback`. A bare
  LandXML import has no run, so there is no playback.
- **The shell.**
  - `client/ui/shell/ui_shell.gd` hosts the bottom slot's `TabContainer` (Timeline and Profile, T-137 B), in
    both presets: the docked Engineering slot and the floating Sandbox pill.
  - The File shortcuts are gated by `_file_shortcuts_allowed()`: they never fire while a text field has the
    focus, while a dialog or a popover is open, or while a project switch is in flight (T-145 B).
- **The Profile tab.** `client/ui/profile_panel/profile_panel.gd` (`ProfilePanel`):
  - its cursor follows `PlaybackController.lead_station()`;
  - `set_cursor`, `readout_at` and `plot_rect` exist;
  - its station text is `"km %.3f"`.
- **Read first:**
  - `docs/adr/0007-evaluation-locality.md` (baked tables, interpolated per frame);
  - `docs/adr/0011-xr-support.md` ("Now");
  - `docs/tasks/task_123_client_playback.md`;
  - `docs/tasks/task_137_ground_profile.md` (review decisions 10 and 11);
  - `docs/tasks/task_140_ui_shell.md`;
  - `docs/tasks/task_145_project_file.md` (Part B decisions).

## Deliverables

| Path | Action |
|---|---|
| `client/playback/playback_controller.gd` | the transport API (Contract) |
| `client/domain_mirror/run_table.gd` | `time_at_station`, `stop_times` |
| `client/ui/timeline_bar/timeline_bar.gd` | new: the Timeline tab's content |
| `client/ui/timeline_bar/timeline_scrub.gd` | new: the time axis, the speed trace, the stop markers and the playhead |
| `client/ui/shell/ui_shell.gd` | the Timeline tab hosts the bar; the transport keys and their gate |
| `client/ui/profile_panel/profile_panel.gd` | the hover readout and click-to-seek |
| `client/scene/main.gd` | the temporary playback keys go; the bar is bound to the playback |
| `client/assets/icons/*` and `client/assets/icons/LICENSE` | new transport icons (play, pause, to start, to end, previous and next stop, loop); the set has none. Original line artwork on the 24 px grid, as LICENSE describes |
| `client/tests/unit/test_timeline_bar.gd`, `test_run_table.gd`, `test_playback_controller.gd`, `test_profile_panel.gd` | new or extended |
| `client/tests/integration/test_playback.gd` | the transport driven live |
| `client/tools/capture/scenarios/timeline.json`, `capture_driver.gd`, `scenario.gd` | the timeline scenario and any keys it needs |
| `client/README.md` | the timeline bar, its keys and the scenario |

## Contract

### `RunTable` (lookups on the baked table)

These are lookups on the baked run table, like `station_at`. They compute no geometry or kinematics.
- **`time_at_station(s: float) -> float`.**
  - It returns the first time at which the lead station reaches `s`, linearly interpolated between the two
    samples that bracket it.
  - **Direction.** For direction +1, "reaches" means `station >= s − STATION_TOL_M`. For −1, it means
    `station <= s + STATION_TOL_M`. `STATION_TOL_M` is 0.01 m: the column is float32, whose step near 100 km
    is about 8 mm, so a float32 station can round just below a float64 `s` (architect, 2026-12-03).
  - **Not reached.** It returns `NAN` when the run never reaches `s`, that is when `s` is outside the run's
    station range.
  - **Speed.** It is O(log n) on a station column that does not decrease (or not increase, for −1). The dwell
    plateaus keep the column monotonic.
- **`stop_times() -> Array[Dictionary]`.**
  - It gives one entry per stop that the run reaches: `{stop: <StopDTO dict>, arrive_s, depart_s}`.
    - **From the backend (T-149, architect 2026-12-03).** When the StopDTO carries `arrive_s` and `depart_s`,
      they are used as given. `run.get` sets them from the source's dwell rows.
    - **Otherwise:** `arrive_s` is `time_at_station(station_m)`, and `depart_s` is
      `min(arrive_s + dwell_s, duration)`.
    - **Why.** Before T-149 the baked table smeared each dwell over the last grid metre, so the first time the
      lead reached a stop's station was its departure. The backend knows each stop's arrival and departure
      exactly, so the client does not derive them.
  - Entries come in time order. A stop the run never reaches is left out.

### `PlaybackController` — the transport (ADR 0011)

Every client drives playback through these: the bar, the keys, the Profile tab, and later MCP and XR. None of
them touches `TimelineState` directly.

```gdscript
func is_bound() -> bool
func time() -> float
func duration() -> float
func rate() -> float
func is_playing() -> bool
func play() -> void
func pause() -> void
func toggle() -> void
func seek(t: float) -> void                 # clamped to [0, duration]
func seek_station(s: float) -> void         # time_at_station; outside the run → the nearer end
func step(seconds: float) -> void           # seek(time() + seconds); does not change playing
func set_rate(x: float) -> void             # snapped to the nearest of RATES
func faster() -> void                       # next entry of RATES, if any
func slower() -> void                       # previous entry of RATES, if any
func stop_times() -> Array[Dictionary]      # the bound run's, cached at bind
func next_stop() -> void                    # seek to the first arrive_s after time() + 0.05
func previous_stop() -> void                # seek to the last arrive_s before time() − 0.05, else 0
const RATES := [0.25, 0.5, 1.0, 2.0, 4.0, 8.0, 16.0]
```

- **Unbound.** Every transport method is a no-op until `bind`. `is_bound()` says which.
- **`lead_station()` and `current_speed()`** stay as they are.
- **After a seek** they are current in the same call, not only from the next frame. The readout and the
  Profile cursor must not lag one frame behind a seek while paused.

### The timeline bar (the Timeline tab)

Two rows, in both presets.
- **The transport row:**
  - **Buttons, each an icon with a tooltip:** to start, previous stop, play/pause (one button that toggles its
    icon), next stop, to end.
  - **Rate:** a menu of the `RATES` entries, shown as "0.25×", "0.5×", "1×" up to "16×".
  - **Loop:** a toggle.
  - **The readout:** time "m:ss.s / m:ss.s" (with "h:mm:ss" from one hour), station "km 13.482", speed
    "72.4 km/h", and the run's name.
    - **Width.** Each value uses tabular figures, or has a fixed minimum width, so the row does not jitter while
      playing.
- **The scrub row:**
  - **The time axis** has tick labels in "m:ss", spaced so that labels never overlap.
  - **The speed trace** is the run's speed against time, drawn faintly behind the axis. It is computed once per
    bind as a polyline, never per frame.
  - **Stop markers:**
    - a tick at `arrive_s`;
    - a shaded span from `arrive_s` to `depart_s`;
    - a tooltip that names the stop, its station and its dwell, e.g. "Kralupy nad Vltavou — km 13.000, dwell
      30 s". An unnamed stop reads "Stop — km …".
  - **The playhead.**
- **Scrubbing.** A press or a drag on the scrub row seeks. While dragging, playback pauses, and it resumes on
  release if it was playing. Hover shows the time and the station under the pointer as a tooltip.
- **Focus.** Transport controls never take keyboard focus (`FOCUS_NONE`, as the ribbon's buttons), so Space
  is never consumed by a focused button.
- **No run.** Without a run, or with a project that has none, the bar shows one hint, "Open a COYPU run to
  play it here", and its controls are disabled. It enables itself when a playback is bound.
- **Per-frame cost.** While playing, only the playhead and the readout update. The readout's text is set only
  when its displayed value changes. The scrub's static content (axis, trace, markers) is not rebuilt per
  frame.

### Keys

They are routed by the shell, under the same gate as the File shortcuts:
- not with a text field focused;
- not with a dialog or popover open;
- not during a project switch.

| Key | Action |
|---|---|
| Space | `toggle()` |
| Left / Right | `step(-1)` / `step(+1)` |
| Shift+Left / Shift+Right | `step(-10)` / `step(+10)` |
| Ctrl+Left / Ctrl+Right | `previous_stop()` / `next_stop()` |
| Home / End | `seek(0)` / `seek(duration())` |
| `[` / `]` | `slower()` / `faster()` |

The temporary handler in `main.gd` (`_handle_playback_key`, `_unhandled_input`) is removed. Key presses go to
the transport only; no other client handles them.

### The Profile tab: hover and click-to-seek

- **Hover.** While the pointer is over the plot, a hover line and the readout follow the station under the
  pointer. The playback cursor line stays where it is, drawn distinctly. When the pointer leaves, the readout
  returns to the cursor. The readout's first line says which station it shows: "km 14.827" for the cursor,
  "km 14.912 (pointer)" for the hover.
- **Click.** A left click on the plot calls `seek_station(s)` on the bound controller. The cursor moves to
  where the lead then is.
  - **With no playback,** the click calls `set_cursor(s)`, so the profile is browsable without a run.
- **Cost.** Hover redraws only the hover line and the readout, not the ground profile's geometry. No hover
  causes a backend request.

## Invariants

- **The client stays view and interaction.**
  - `time_at_station` and `stop_times` are lookups on the baked run table.
  - No station, time or kinematics is computed from geometry.
  - No backend change.
- **One transport.** Every playback change goes through `PlaybackController`. The bar, the keys and the
  Profile tab hold no clock of their own.
- **Stations are absolute metres** and print as "km 13.000", with 3 decimals and a decimal point.
- **No per-frame allocation in the playing path.** That covers `PlaybackController._process`, the playhead
  and the readout.
- **GDScript conventions:** typed, tabs, no logic in `.tscn`, LF line endings.
- **No paths that look local** in any file, tests included. That means no drive letters, even in made-up
  sample paths, and no user folders. Use `/projects/…` or `\\projects\\…`, or build the path at runtime from
  `user://` (the user, 2026-12-02).

## Acceptance criteria

1. **`RunTable` unit tests:**
   - `time_at_station` on forward and reverse runs;
   - a station inside a dwell plateau returns the arrival;
   - interpolation between samples;
   - before the start and past the end give `NAN`;
   - `stop_times` leaves out a stop that is not reached, orders by time, and clamps `depart_s` to the
     duration.
2. **`PlaybackController` unit tests:**
   - every transport method;
   - the `RATES` snapping;
   - `faster` and `slower` at both ends;
   - `next_stop` and `previous_stop` around and at a stop;
   - `seek_station` outside the run;
   - the unbound no-ops;
   - `lead_station()` current right after a seek while paused.
3. **Timeline bar unit tests,** with a canned table:
   - the readout's formats (time below and above one hour, km, km/h, rate);
   - markers at `arrive_s`, and none for an unreached stop;
   - the tooltip text;
   - a drag pauses and a release resumes;
   - the no-run state and enabling on bind;
   - `FOCUS_NONE` on the controls;
   - the static content is not rebuilt during 100 frames of play (count the rebuilds).
4. **Key tests:**
   - each key in the table reaches its transport call;
   - none fires with a LineEdit focused, with a dialog open, or during a switch;
   - Space toggles exactly once while a transport button was the last thing clicked.
5. **Profile tab tests:**
   - hover changes the readout and adds the pointer label;
   - leaving restores the cursor readout;
   - a click seeks through `seek_station`, or calls `set_cursor` without a playback;
   - hover causes no backend request and no profile rebuild.
6. **Live** (`test_playback.gd`): with the Kralupy `.coypu` fixture, the bar is bound after `scene_ready`.
   - `next_stop()` puts the lead within 1 m of the first stop's station. A small tolerance is allowed for
     float32 columns.
   - A scrub seek moves the trainset.
7. **Capture.** `timeline.json` uses the Kralupy run:
   - the Timeline tab in both presets, paused between two stops;
   - a stop-marker tooltip;
   - the scrub hover tooltip;
   - the Profile tab with the hover line and the pointer readout;
   - one shot at 1280 × 680.

   The reviewer judges legibility, overlap, and the bar against the T-140 shell.
8. **Performance.** In `ui_shell`'s perf block, the visible shell during playback shows no p95 regression
   above 0.5 ms against the hidden-UI run, and none against HEAD in an A/B of three runs each.
9. **No regressions.** gdUnit is green with 0 orphans, the executed count equal to the declared count, and no
   "resources still in use" at exit. `kralupy_m2`, `ui_shell` and `project_roundtrip` still pass.

## Out of scope

- **Choosing among several runs**, which today plays `runs()[0]`. A run picker goes to T-143 (the
  inspector) or a later task.
- **Reverse playback** and negative rates (`TimelineState`, Phase 1).
- **Speed limits or other bands on the scrub.** Diagnostics are T-144.
- **Saving the playback time, camera or tab in the project** (T-145 out of scope).
- **XR controls.** Phase 4, ADR 0011.

## Verification

```bash
tools\godot\Godot_v4.7.2-stable_win64_console.exe --headless --path client --editor --quit
tools\godot\Godot_v4.7.2-stable_win64_console.exe --headless --path client -s addons/gdUnit4/bin/GdUnitCmdTool.gd -a tests --ignoreHeadlessMode
powershell -ExecutionPolicy Bypass -File tools\capture.ps1 -Scenario timeline
powershell -ExecutionPolicy Bypass -File tools\capture.ps1 -Scenario ui_shell
```

## Report back

- Any contract deviation first, with its reason.
- The files changed, with every edit outside the Deliverables marked.
- Each acceptance criterion with its evidence.
- The shots and what each shows.
- The perf numbers, including the A/B.
- A mutation list: for each of the transport, the key gate, `time_at_station`'s direction handling, the
  hover restore and the no-rebuild rule, one removal and the test that fails.

## Review decisions (the architect, 2026-12-03)

The first review passed with findings. These decisions bind the fix round, which also brings in the T-149
amendment of the Contract (`stop_times` from the backend, `STATION_TOL_M`).

1. **The bar fits its slot at 1280 × 680, in both presets.**
   - Today the Engineering panel runs 24 px into the Inspector dock, and the Sandbox pill 47 px over the
     Inspector card.
   - The readout's values are visibly apart, with at least 12 px between them.
   - Use these means, in this order:
     1. Measure the fixed widths after the theme is applied (`NOTIFICATION_THEME_CHANGED`) and again at
        bind, not at `_enter_tree`.
     2. Size the time cell from the bound run's duration string, not from "88:88.8 / 88:88.8".
     3. Drop the separators.
     4. Right-align km and speed in their cells.
     5. Only if the Sandbox pill still overflows: the floating cards narrow, to no less than 260 px, while the
        window is narrower than 1440 px.
   - A test asserts, for both presets at 1280 × 680, that the Timeline panel's rect intersects neither side
     panel's rect.
2. **The scrub's colours are theme tokens.**
   - Add `TimelineScrub/colors/{trace,span,marker,axis,label,playhead}` to both themes.
   - Axis labels reach at least 4.5:1 against their background in both presets.
   - `ProfilePanel`'s hover line becomes a token too, at least 3:1.
3. **The playhead follows a resize while paused.** The scrub keeps the last time and re-places the playhead
   in `_layout_playhead`. Test it with a paused resize and a preset switch.
4. **Keys reach the transport after a click on a tab or a dropdown.**
   - These controls get `FOCUS_NONE`, as the ribbon's do:
     - the bottom TabBar;
     - the Profile panel's Window and Exaggeration OptionButtons;
     - any other focusable control the bar or the Profile tab adds.
   - The key tests push events through the viewport (`push_input`) after each control is clicked. They do
     not call `_unhandled_key_input` directly.
5. **Tests that cannot fail are fixed.**
   - **Hover:** the no-rebuild test awaits two frames before it asserts.
   - **Formatting:** the static-content test counts the formatting calls, so removing the value-change
     guards fails it.
   - **NaN:** every positive `time_at_station` assert first asserts that the result is not NaN.
6. **The end of a run** (ADR 0011, updated):
   - Without loop, the clock pauses when it reaches the end, and `playback_state_changed` fires.
   - `play()` or `toggle()` at the end seeks to 0 and plays.
   - It is implemented in `TimelineState.advance` and in `PlaybackController.play`.
7. **`[` and `]` work on a Czech keyboard.**
   - They match on the typed character (`event.unicode` 91 and 93), whatever modifiers produced it. On the
     Czech layout that is AltGr+F and AltGr+G, which Godot may report as Ctrl+Alt with keycode F or G.
   - The keycode match stays for layouts where they are plain keys.
   - Test with a synthetic AltGr event.
8. **Smaller fixes, all in this round:**
   - **No run:** the rate menu shows 1×.
   - **Time axis:** ticks on a time ladder: 1, 2, 5, 10, 15 and 30 s; 1, 2, 5, 10, 15 and 30 min; 1 h.
   - **Drag:** a drag ends when the left button is no longer in the mask, or when the window loses focus.
   - **Icons:** the bar's icon size follows the preset's `icon_size_px`, as the ribbon's does.
   - **Tooltip:** a stop's tooltip shows over its shaded dwell span as well as over its tick.
   - **Profile hover line:** it is one `draw_dashed_line`.
   - **Capture driver:**
     - no null dereference before "no run" is reported;
     - `check_against_run` knows `between_stops`;
     - `test_capture_scenario.gd` covers `between_stops` and `pointer`.
   - **Small code fixes:**
     - `main.gd` pauses through `_playback.pause()`;
     - the stale comment in `_build_bottom_tabs` is corrected;
     - `_unhandled_key_input` checks `is_instance_valid(_playback)`.
   - **Run name:** when it is empty, the readout shows the trainset's name, and nothing when both are
     empty.
   - **Performance:**
     - the bar re-reads rate and loop only when they change;
     - it skips `_sync` while hidden and resyncs on `visibility_changed`;
     - only the name label keeps a tooltip.
9. **Live, after T-149.** `test_playback.gd` adds two checks on the Kralupy run:
   - after a seek to `arrive_s + dwell_s / 2` of the first stop, the lead is within 0.01 m of the stop and
     the speed is 0;
   - `next_stop()` from 0 lands on `arrive_s`, not on the departure.
10. **The capture scenario** keeps its 1280 × 680 shots and adds two shots at 1600 × 900:
    - a second scenario, `timeline_1600.json`, with the Engineering and Sandbox between-stops shots;
    - so that the committed scenarios cover the default size as well as the minimum.
11. **The worker's deviations are accepted:**
    - `set_loop`, `loops`, `run_table` and `TimelineState.is_looping`;
    - the `TIMELINE_PILL_H` assertion;
    - the public `shortcuts_allowed()`;
    - the hidden placeholder;
    - the capture keys.

    ADR 0011 now lists the transport surface.

## Re-review decisions (the architect, 2026-12-03)

The re-review passed the fix round with findings. These go into one last round.

1. **No focusable control in the shell outside dialogs and text fields.**
   - The 3D view's `ViewContainer` (`SubViewportContainer`, `FOCUS_CLICK` today) and the status bar's Sources
     button (`FOCUS_ALL`) both get `FOCUS_NONE`, as the ribbon's buttons do.
   - With either one focused, Godot's focus navigation ate the first arrow key. Space toggled playback and
     re-opened the Data sources popover.
   - The camera keys (1, 2, 3) must still work after a click in the view; test it.
   - A viewport-pushed test covers both controls: after a click in the view, and after a click on the Sources
     button, the first Right steps, and Space toggles once with the popover staying closed.
   - **A guard test** walks the shell's tree and fails on any visible Control that can take focus, except
     LineEdit, TextEdit, SpinBox and the contents of dialogs and popovers. Later panels (T-142, T-143) keep it
     green or extend its exceptions with a reason.
2. **A stop with backend times is reached.**
   - `RunTable.stop_times()` keeps a stop whose `arrive_s` is a float, even when `time_at_station` is NaN.
     T-149 allows a stop station up to 1.5 m beyond its dwell row, so a terminal stop can lie past the
     run's end.
   - The station lookup runs only for stops without wire times.
   - Test a stop 0.4 m beyond the end.
3. **Wire arrivals are pinned:**
   - the wire-time test uses `arrive_s` 1.25, not the derived 1.0;
   - the live `test_playback.gd` asserts that each entry's `arrive_s` equals its StopDTO's `arrive_s`.
4. **Smaller fixes:**
   - `test_without_a_bound_playback_the_keys_are_not_handled` asserts that the key was left unhandled;
   - with loop on, a drag released at the end resumes playing if it was playing;
   - `play()` on a run of zero duration does nothing, and the button keeps showing Play;
   - `floating_card_width` is tested at 1280 (260), at 1360 (280), and at 1440 and above (300);
   - a test calls `apply_preset` and checks the bar's icon size in both presets;
   - the 12 px readout gap is measured between the labels' rects, not read from the `separation` constant.

## Final decisions (the architect, 2026-12-03)

1. **T-135 B's keyboard reach of the Sources button is superseded** by re-review decision 1.
   - The button takes no focus, and `test_ui_preset.gd`'s two attribution focus tests now assert that.
   - Keyboard access to the attribution popover comes back as a shortcut: F62.
2. **Acceptance criterion 8.** Four alternating `ui_shell` rounds against HEAD; on the rounds whose hidden-UI
   baseline was undisturbed by other load:
   - visible p50: 0.53–0.54 ms against 0.50–0.51 ms;
   - visible p95: 0.74–0.76 ms against 0.64–0.70 ms;
   - visible minus hidden p95: 0.14–0.17 ms.

   The cost (+0.03 ms p50, about +0.08 ms p95) is the bar's own work, the playhead and the readout. The
   re-review found no avoidable per-frame work, so the cost is accepted.
3. **Two mutation sets in the final round.**
   - The worker ran the viewport focus mutation on a scratch copy of the client, because gdUnit stops a file
     at its first failure.
   - The architect's in-tree run of 15 earlier mutations killed 14. The survivor
     (the wire arrival) is killed by re-review decision 3's test.
