# T-144 — View modes, render quality, x-ray and diagnostics

**Milestone:** P1.M4 · **Depends on:** T-121, T-135, T-140, T-142 · **Blocks:** T-146 (its screenshot tool
reads the view mode)

## Context

The roadmap's M4 row: "View modes: realistic, wireframe, x-ray, diagnostics (curvature / cant / gradient
ramps); render quality settings (MSAA / TAA), which remove the dashed far-track aliasing the T-125 captures
show". The M4 exit criteria add: "the diagnostics view mode renders curvature, cant and gradient as colour
ramps, doubling as a visual regression check on the kernel."

Decisions that bind this task:
- **Diagnostics colour two ways, switchable** (the user, 2026-11-27):
  - a continuous ramp scaled to the line's own range, which also serves as the regression check;
  - limit bands against limits the user sets per mode, for example cant up to 150 mm.
- **Rendering defaults** (architect, 2026-11-27):
  - MSAA 4× by default, with a choice in Settings;
  - draped imagery compressed (F48);
  - x-ray is see-through terrain, plus a terrain opacity slider in Layers (F55).
- **VR seams** (ADR 0011):
  - MSAA by default;
  - TAA optional, because it smears in VR;
  - view modes stereo-safe: x-ray uses alpha-hash transparency, and no mode depends on a screen-space
    effect that breaks with two views;
  - shadows stable.

The task runs in three parts, one worker each, in order. Every part leaves the app shippable.

| Part | Scope |
|---|---|
| **A** | The view-mode state and its ribbon menu; Realistic and Wireframe; anti-aliasing in Settings; compressed drapes (F48) |
| **B** | X-ray, and the terrain opacity slider in Layers (F55) |
| **C** | Diagnostics: curvature, cant and gradient on the track, as a ramp or as limit bands, with a legend and per-mode limits in Settings |

## Preconditions

- **The 3D view** is `UiShell/ViewContainer/SubViewport` in `client/scene/main.tscn`, with its
  `WorldEnvironment` and `DirectionalLight3D` (shadows on). The renderer is Forward+. Anti-aliasing and the
  wireframe debug draw belong on that `SubViewport`, never on the root window, so the UI stays crisp.
- **Terrain:**
  - `client/scene/terrain/terrain_material.gd` (`TerrainMaterial`) is the drape shader, written in code;
  - `decode_job` runs on a worker thread: it decodes the JPEG and generates mipmaps;
  - `TerrainTile.neutral_material()` is the undraped look;
  - `terrain_tile.gd` swaps `material_override`.
- **Track:**
  - `client/scene/track/track_materials.gd` (`TrackMaterials`) holds three cached `StandardMaterial3D`s.
    Its header names T-144 as the task that replaces them;
  - `alignment.track_mesh`'s `uvs.v` is the absolute station in metres;
  - `client/scene/track/sleeper_field.gd` draws the sleepers.
- **Frame table:** `client/domain_mirror/alignment_table.gd` (`AlignmentTable`) holds the baked columns:
  `station`, `cant_mm`, `curvature` (1/m, signed), `gradient` (dimensionless) and others, as
  `alignment.frame_table` sends them.
- **Settings:** `client/core/user_settings.gd` (`UserSettings`: `settings.cfg`, sections `interface` and
  `recent`) and `client/ui/dialogs/settings_dialog.gd`.
- **Ribbon:** `client/ui/top_bar/ribbon.gd`. The View group holds Orbit, Wayside, Cab and Source boundaries,
  and the ribbon is full at 1280 px.
- **Layers:** `client/domain_mirror/layer_state.gd` has `opacity()` and `set_opacity()`, unused so far.
  `client/ui/layers_panel/layers_panel.gd` is T-142's panel.
- **Capture:** `tools/capture.ps1`, `client/tools/capture/*`. The manifest records texture and video memory
  per shot.
- **Lessons from T-141 to T-143,** binding:
  - every UI control is `FOCUS_NONE` except text fields;
  - rebuilds are deferred and coalesced;
  - tests drive real input (`Input.warp_mouse` plus `Input.parse_input_event`, headless only);
  - orbit moves in a capture scenario are relative to the previous shot;
  - no literal hidden characters and no drive-letter literals. The hygiene tests enforce both.
- **Read first:**
  - `docs/adr/0007-evaluation-locality.md`;
  - `docs/adr/0011-xr-support.md`;
  - `docs/tasks/task_135_terrain_scene.md`, Contract;
  - `docs/tasks/task_142_layers_panel.md`, Contract and the decisions;
  - the roadmap's F48 and F55 rows.

## Shared contract (all parts)

### `ViewState` (`client/domain_mirror/view_state.gd`)

```gdscript
class_name ViewState
extends RefCounted
## How the 3D view draws the scene. Pure state. Session holds the one instance; the ribbon, Settings, the
## scene and later the MCP screenshot tool and an XR panel all go through it.

signal changed()

const REALISTIC := &"realistic"
const WIREFRAME := &"wireframe"
const XRAY := &"xray"
const DIAGNOSTICS := &"diagnostics"
const MODES: Array[StringName] = [REALISTIC, WIREFRAME, XRAY, DIAGNOSTICS]

const CURVATURE := &"curvature"
const CANT := &"cant"
const GRADIENT := &"gradient"
const QUANTITIES: Array[StringName] = [CURVATURE, CANT, GRADIENT]

const RAMP := &"ramp"
const LIMITS := &"limits"

func mode() -> StringName
func set_mode(mode: StringName) -> void                 # an unknown mode is ignored; emits only on a change
func quantity() -> StringName                           # what Diagnostics shows (default CURVATURE)
func set_quantity(quantity: StringName) -> void
func scale() -> StringName                              # RAMP (default) or LIMITS
func set_scale(scale: StringName) -> void
```

- `Session.view()` returns the instance, and `EventBus.view_changed()` is emitted on every change.
- The mode, quantity and scale are saved in `UserSettings`, section `view`, and restored at start.
- A mode a part has not built yet is not offered. `set_mode` accepts it anyway, and the scene then draws it
  as Realistic.

### The ribbon

The View group gains one `MenuButton`, "Mode" (`view.mode`), with radio items, after the camera buttons. Its
label shows the current mode: "Realistic", "Wireframe", "X-ray" or "Diagnostics".
- Part A adds Realistic and Wireframe.
- Part B adds X-ray.
- Part C adds Diagnostics, with a separator and the radio items Curvature, Cant and Gradient, and Ramp and
  Limits.

The menu fits the 1280 px ribbon in both presets. If it does not, the Sandbox preset shows the icon only, as
the other View buttons already do.

## Part A — view-mode state, Realistic, Wireframe, anti-aliasing, compressed drapes

### Deliverables (Part A)

| Path | Action |
|---|---|
| `client/domain_mirror/view_state.gd` (+ `.uid`) | new: `ViewState` |
| `client/core/session.gd`, `client/core/event_bus.gd` | `view()`, `view_changed` |
| `client/core/user_settings.gd` | the `view` and `render` sections |
| `client/ui/top_bar/ribbon.gd`, `client/ui/shell/ui_shell.gd` | the Mode menu, wired to `Session.view()` |
| `client/ui/dialogs/settings_dialog.gd` | the Rendering rows |
| `client/scene/main.gd` | wireframe generation at start; applies the view mode and the render settings to the 3D `SubViewport` |
| `client/scene/terrain/terrain_material.gd` | BC1 drapes (F48) |
| `client/assets/icons/view_mode.svg` (+ `.import`), `client/assets/icons/LICENSE` | one original icon |
| `client/tools/capture/scenario.gd`, `capture_driver.gd`, `client/tools/capture/scenarios/view_modes.json` | the shot keys `view_mode` and `msaa`; a scenario |
| `client/tests/unit/test_view_state.gd` (+ `.uid`), additions to `test_user_settings.gd`, `test_ui_preset.gd`, `test_terrain_material.gd`, `test_capture_scenario.gd` | tests |
| `client/README.md` | view modes and rendering |

### Contract (Part A)

**Wireframe.**
- `RenderingServer.set_debug_generate_wireframes(true)` is called once, in `main.gd` before any mesh is
  created. Godot builds wireframe index buffers only for meshes created after it.
- Measure the memory it costs on the Kralupy synthetic capture: video memory with and without it, in the
  same shot. Report the numbers. If it costs more than 64 MiB, report that first.
- In Wireframe, the 3D `SubViewport`'s `debug_draw` is `Viewport.DEBUG_DRAW_WIREFRAME`. In every other mode
  it is `DEBUG_DRAW_DISABLED`. The UI never turns to wireframe.

**Anti-aliasing,** new Settings rows under a "Rendering" heading:
- "Anti-aliasing":
  - an `OptionButton` (FOCUS_NONE) with Off, MSAA 2×, MSAA 4× and MSAA 8×;
  - the default is MSAA 4×;
  - it sets the 3D `SubViewport.msaa_3d`.
- "Temporal anti-aliasing":
  - a `CheckBox` (FOCUS_NONE), off by default;
  - the hint "Smooths shimmering edges further. It can blur motion, and it is off in VR.";
  - it sets `SubViewport.use_taa`.
- Both are saved in `UserSettings`, section `render`, and applied at start and on change, with no restart.

**Shadows.** No change to the light or its shadow settings in this task. Note in the report whether the
capture shows shadow shimmer while the camera moves.

**Compressed drapes (F48).**
- In `TerrainMaterial.decode_job`, after `generate_mipmaps()`, the albedo is compressed to BC1:
  `albedo.compress(Image.COMPRESS_S3TC, Image.COMPRESS_SOURCE_SRGB)`.
- If the call fails, or the image is not compressed afterwards (a build without the compressor), the drape
  stays uncompressed. The field then reports it once through `EventBus.status_message`: "Draped imagery is
  not compressed in this build."
- The alpha and source-index images stay uncompressed. They are single-channel and small.
- Measure texture and video memory on the `terrain_kralupy` scenario when `COYPU_DATA` is set, otherwise on
  `terrain_synthetic`, before and after. Report MiB per draped tile. The roadmap expects about 8:1 on the
  albedo.
- The drape must look the same: a capture before and after at the same pose, viewed side by side. Report
  any visible blocking.

**Capture.** `scenario.gd` gains two shot keys:
- `view_mode`: one of `ViewState.MODES`, applied before the shot;
- `msaa`: 0, 2, 4 or 8, applied to the shot only.

`scenarios/view_modes.json` uses the Kralupy `.coypu` and the synthetic imports at 1280 × 680, with four
shots:
- `vm_realistic`;
- `vm_wireframe`;
- `vm_msaa_off` and `vm_msaa_4`, both on a far view of the track, where T-125's dashed aliasing showed.

### Acceptance criteria (Part A)

1. **`ViewState`:**
   - defaults to Realistic, Curvature and Ramp;
   - `changed` fires once per real change;
   - unknown values are ignored;
   - the state round-trips through `UserSettings`.
2. **The Mode menu:**
   - lists Realistic and Wireframe as radio items, and its label follows the state;
   - choosing an item sets `Session.view()`. Test it with real input: click the menu button, then the item;
   - it takes no focus;
   - the ribbon fits 1280 px in both presets (see `test_ui_preset.gd`'s layout tests).
3. **Wireframe:**
   - the 3D `SubViewport`'s `debug_draw` follows the mode;
   - the root window's `debug_draw` never changes;
   - the generation call runs before any mesh. A test asserts the order through a seam in `main.gd`.
4. **Settings:**
   - the two rows show the saved values;
   - changing them sets `msaa_3d` and `use_taa` on the 3D `SubViewport` at once, and saves;
   - the defaults are MSAA 4× and TAA off.
5. **Drapes:**
   - `decode_job` returns a compressed albedo, in the `FORMAT_DXT1` family, with mipmaps, where the build
     supports it;
   - otherwise it returns the uncompressed one and a flag the field reports once;
   - a unit test covers both paths, the second through a seam that forces the fallback.
6. **Capture:**
   - `view_modes.json` writes its four shots with no errors;
   - `vm_msaa_4` shows a continuous far rail where `vm_msaa_off` shows it dashed;
   - the memory figures are in the report.
7. **No regressions:**
   - every gdUnit test passes, executed equal to declared, with 0 orphans;
   - the editor import is clean;
   - the hygiene tests pass;
   - the T-141, T-142 and T-143 shots look as before, except that their drapes are now compressed.

## Part B — x-ray and terrain opacity (F55)

### Contract (Part B)

**The terrain shader gains two inputs:**
- `layer_opacity` (0 to 1, from `LayerState` "terrain");
- in X-ray, a see-through zone.

Every terrain material (drape, boundary, neutral) honours both, so `neutral_material()` becomes a shader
material too.

**Transparency is alpha-hash only:** `ALPHA` with `ALPHA_HASH_SCALE`. There is no blending and no sorting,
because tiles and their skirts overlap (F55). Depth is written as for an opaque surface, so the track draws
correctly through the dither.

**The see-through zone (architect's decision, 2026-12-03).**
- The zone is centred on the view's focus, not on the whole corridor. The client cannot compute a distance
  to the alignment without geometry the backend owns (ADR 0007), and a focus zone needs no new backend
  method.
- The focus is the orbit camera's target, the cab camera's eye, or the wayside camera's look-at point. Each
  rig already exposes it as a transform (ADR 0011).
- The zone is a vertical cylinder of radius `R`, with `R = clamp(0.6 × camera-to-focus distance, 40 m,
  1500 m)`. Inside it the terrain's alpha is 0.15. Over the outer 25 % of `R` it rises smoothly to 1.
- The distance is horizontal, in world space. Never screen space, so it is stereo-safe.
- Uniforms: `xray_on`, `xray_focus` (Vector3, world) and `xray_radius`, set once per frame on one shared
  global shader parameter set. Use `RenderingServer.global_shader_parameter_*`, so no per-tile write is
  needed.
- **Recorded in the roadmap as an open alternative:** a backend blob of corridor distance per terrain tile,
  which would make "near the corridor" exact. Not built now.

**The terrain opacity slider.**
- A horizontal slider "Terrain opacity" (0 % to 100 %, step 5 %, FOCUS_NONE), below the Layers tree. It
  writes `Session.layers().set_opacity("terrain", value)`.
- The shader multiplies its alpha by it in every mode.
- The value is saved in `UserSettings`.
- At 0 % the terrain is not drawn at all (`visible = false`), so a fully transparent terrain costs nothing.

**The track in X-ray:**
- rails and ballast render as before;
- sleepers fade out with the terrain, so the corridor stays readable.

**Capture:** `xray.json` on the Kralupy `.coypu` with the synthetic imports. Shots:
- the cutting from above in Realistic and in X-ray;
- the cab view in X-ray;
- the terrain at 50 % opacity.

Where `COYPU_DATA` is set, a second scenario covers the real Kralupy km 13, where the rail is buried by up to
17 m (F32, F55).

### Acceptance criteria (Part B)

1. Alpha-hash only: no material sets transparency to blend. A test inspects the shader code for
   `ALPHA_HASH_SCALE`, and for the absence of `blend_mix` with depth draw off.
2. The global parameters follow the camera rig and the mode, tested per rig with a fake camera.
3. The slider writes `LayerState`, is saved, hides the terrain at 0 % and takes no focus.
4. The capture shows the buried rail or the cutting through the terrain in X-ray. In Realistic it does not.
5. The frame time in X-ray is within 10 % of Realistic in the cab perf block.
6. No regressions, as Part A's criterion 7.

## Part C — diagnostics

### Contract (Part C)

**The data.**
- For the drawn alignment, the client packs the frame table's `curvature`, `cant_mm` and `gradient`
  columns, as baked, into one float texture: `FORMAT_RGF` is not enough, so use `FORMAT_RGBAF` with
  curvature, cant and gradient in R, G and B.
- The texture is laid out in rows of 4096 texels: texel `i` is row `i` of the table, at
  `(i % 4096, i / 4096)`. That keeps it within the 16384 limit for long lines.
- The client computes nothing new. It moves baked values into a texture (ADR 0007).
- The ramp's range comes from the same columns: their minimum and maximum, over the whole alignment.

**The track shader** replaces `TrackMaterials`' placeholders for rails and ballast in Diagnostics, and only
there.
- It finds the row from `UV.y`, the absolute station: `(station − station_start) / spacing`.
- It interpolates linearly between the two neighbouring texels.
- **Colours:**
  - **Ramp:**
    - curvature is diverging, with blue for left curves, white for straight and red for right curves,
      symmetric at ± the largest |κ|;
    - cant is sequential, light to dark, from 0 to the largest cant;
    - gradient is diverging, green falling and brown rising, symmetric.
  - **Limits:**
    - within 80 % of the limit: neutral grey;
    - from 80 % to 100 %: amber;
    - over the limit: red.
- Sleepers are hidden in Diagnostics, and the terrain is drawn in greyscale, so the colours read.
- The ramp's colours are a fixed palette, defined once in GDScript with its tests. The legend reads the same
  function, as `TerrainMaterial`'s overlay palette does.

**Limits per mode,** in Settings under "Diagnostics limits", one block per `Mode`:
- maximum cant (mm);
- minimum horizontal radius (m), shown in the shader as curvature `1/R`;
- maximum gradient (‰).

They are saved in `UserSettings`.

**Defaults** (placeholders, flagged to the user for confirmation):

| Mode | Max cant | Min radius | Max gradient |
|---|---|---|---|
| Heavy rail | 150 mm | 300 m | 12.5 ‰ |
| Tram | 100 mm | 25 m | 70 ‰ |
| Trolleybus | 0 mm | 15 m | 80 ‰ |
| Service road | 0 mm | 15 m | 120 ‰ |

**The legend.** A small floating card in the 3D view's corner, only in Diagnostics. It shows the quantity, its
unit, the colour bar, and the minimum and maximum in Ramp, or the three bands with the limit in Limits. It
takes no input.

**Regression check.** A unit test reads `shared/golden/frame_eval.json` (the frame table's cross-language
golden), packs it, and asserts that the texel values at the golden stations equal the golden columns to
float32 precision. The capture `diagnostics.json` holds one shot per quantity and scale on Kralupy, and
those shots are the visual record.

### Acceptance criteria (Part C)

1. Packing: the texel values equal the frame-table columns at the golden stations, to float32. The row
   layout and the 4096 wrap are tested with a synthetic table of 10000 rows.
2. The shader's station-to-row mapping is tested on the CPU with the same formula the shader uses, as T-135
   did for its source map.
3. The palette and the bands: the colours at chosen values, and the band edges at 80 % and 100 %.
4. Settings: the limits per mode round-trip and take effect at once.
5. The legend matches the quantity, the scale and the range.
6. The capture shows the Kralupy curves as coloured runs whose sides alternate as the alignment does, and
   the cant runs on the same curves.
7. No regressions, as Part A's criterion 7.

## Invariants (all parts)

- **The client computes no geometry the backend owns.** Diagnostics moves baked columns into a texture, and
  x-ray uses the camera's focus, not a distance to the alignment.
- **Stereo-safe:** no screen-space effect in any mode; alpha-hash, not blending; MSAA by default, TAA
  optional.
- **The UI is untouched by view modes:** anti-aliasing and wireframe apply to the 3D `SubViewport` only.
- **Typed GDScript, tabs, no logic in `.tscn`.** Shaders are written in code, as `TerrainMaterial`'s is.
- **No keyboard focus outside text fields; rebuilds deferred; tests drive real input** (T-141 to T-143).
- **Privacy, paths, hidden characters, LF:** as in every task; the hygiene tests enforce them.
- **Scratch:** each part's worker uses `scratchpad/w144a/`, `w144b/` or `w144c/` under the architect's
  scratchpad directory, which the prompt names. Run no script you did not write, and stop no process you
  did not start. A mutation script runs in the foreground and finishes before the report.
- **Never move the user's real pointer.** Real input belongs in headless runs only.

## Out of scope

- **A corridor-distance blob for an exact x-ray zone.** It is recorded as an alternative.
- **Freeing the textures of unselected tiles, and a lower `max_tiles`:** the other two F48 options. Compression
  comes first; reconsider them if the measured memory is still high.
- **Shadow quality settings and FSR or other upscalers.**
- **Diagnostics on terrain, and a diagnostics mode for earthworks.** The Profile tab already shows the
  earthworks.
- **XR.**

## Verification (each part)

```powershell
tools\godot\Godot_v4.7.2-stable_win64_console.exe --headless --editor --path client --quit
tools\godot\Godot_v4.7.2-stable_win64_console.exe --headless --path client -s addons/gdUnit4/bin/GdUnitCmdTool.gd -a tests --ignoreHeadlessMode
tools\capture.ps1 -Scenario view_modes
```

Compare the executed test count with the declared count. Run the backend hygiene test
(`uv run pytest tests/test_repo_hygiene.py` in `backend/`).

## Report back (each part)

- Any contract deviation first, with its reason.
- The files changed, with every edit outside the part's Deliverables marked.
- Each acceptance criterion with its test name.
- The executed and declared test counts.
- The shots' paths, one sentence each, and the measured figures the part asks for.
- A mutation list for the part's key lines, each restored, with matching SHA-256.

## Part A — review decisions (the architect, 2026-12-03)

Part A passed review with findings. The worker's deviations are accepted:
- the `terrain_field.gd` edit;
- the names added beyond the Contract;
- no icon-only fallback.

The reviewer confirmed from Godot's documentation that `set_debug_generate_wireframes` matters only for the
Compatibility renderer. In Forward+ it does nothing and costs nothing, so it stays as insurance for a
Compatibility build. The Contract's sentence "Godot builds wireframe index buffers only for meshes created
after it" is corrected by this note.

**A real limitation.** `Image.compress()` works only in editor builds. A standard export template returns
`ERR_UNAVAILABLE` and logs an engine error. The app runs from the editor binary today (`tools/run_dev.ps1`),
so F48's saving holds there. An exported release would keep the uncompressed cost until F65 is settled.

The fix round makes these changes.

1. **The real wiring is tested.** Move the connection of `EventBus.view_changed` and `UiShell.render_changed`
   to the 3D viewport, and the start-up application of the saved mode and render settings, into one function
   (`main.gd: wire_view(viewport, shell)`). `_ready` calls it. A test calls it with a real `UiShell` and a
   `SubViewport`, then:
   - changes the mode through the ribbon by real input, and asserts `debug_draw`;
   - changes MSAA and TAA through the Settings rows, and asserts `msaa_3d` and `use_taa`;
   - wires a fresh viewport with saved settings of Wireframe and MSAA 8×, and asserts both are applied at
     once.
2. **"Report once" can fail.** Add a `compressed = true` job to the field test and assert that no status
   message is emitted for it.
3. **One refusal is enough.** The first `ERR_UNAVAILABLE` (or a failed `is_compressed()`) from
   `Image.compress` is latched in a static. Later tiles skip the call, so the engine error is logged at most
   once per process. A test proves the latch through the existing seam.
4. **Comments.** `main.gd` and `client/README.md` say the wireframe call is insurance for the Compatibility
   renderer and does nothing in Forward+.
5. **The Mode button:**
   - keeps one width, that of its widest label (`custom_minimum_size.x`), so its neighbours do not move;
   - shows " ▾" after its label;
   - the key **V** cycles the offered modes (Realistic, Wireframe, and later X-ray and Diagnostics), through
     `shortcuts_allowed()`. Check first that no shortcut uses V. The tooltip names it: "View mode (V)".
     Remove the Mode menu's exemption from `test_ui_preset.gd`'s shortcut check.
   - A saved mode that the menu does not offer yet is restored as Realistic, so the label and the radio item
     always match what is drawn.
6. **The Settings dialog:**
   - one `GridContainer` for all rows, so the columns line up;
   - "Rendering" is a section heading, styled as the dialog's other heading or as `HeaderSmall`;
   - the anti-aliasing hint adds "Higher settings use more video memory.";
   - the TAA hint is "Smooths shimmering edges further. It can blur motion.";
   - the new rows take focus like the old ones, because dialogs are outside the focus guard and Tab should
     reach them.
7. **Tests and tidying:**
   - "rows show the saved values" uses MSAA 2× or 8×, not Off;
   - the fit test measures all four labels in both presets, and the stray F62 comment goes back above its own
     test;
   - `decode_job` compresses after the alpha and source blobs are validated;
   - the manifest records the MSAA sample count (0, 2, 4 or 8) and the mode actually drawn;
   - `Ribbon.view_mode()` goes if nothing uses it;
   - the `view_mode_popup()` comment and the tooltip stop naming modes that are not offered.
8. **The open popup in a shot.** The capture gains `"dialog": "view_mode_menu"`. The driver opens the popup
   in code, with no OS input, as it does for `recent_menu`. `view_modes.json` gains a shot with it open, so the
   radio check marks can be judged in both presets. If they are hard to read, give both themes radio icons
   built from the existing `check_on` and `check_off` art.

## Part A — fix round verified (the architect, 2026-12-03)

The fix round made decisions 1 to 8, and the mutations of items 1, 2, 3 and 5 each failed their tests.

**The architect's own checks:**
- the editor import is clean;
- 890 of 890 gdUnit tests ran, with 0 failures and 0 orphans;
- the hygiene tests pass;
- no file has a CR or a hidden character;
- the open Mode menu reads clearly in both presets, the checked radio filled and the other an empty ring.

**The worker's deviations, accepted:**
- **V is a project input action, `shell_view_mode`, routed through the shell.** A `Shortcut` on the
  `MenuButton` would open the menu instead of cycling. The shortcut check in `test_ui_preset.gd` exempts any
  command `Ribbon.routed_to_shell` names.
- **Four new radio icons, `radio_{on,off}_{ink,paper}`.** They are original, in the same style as the
  existing icons, and listed in the icon licence. The white `check_on` and `check_off` would vanish on
  Engineering's light popup.
- **`wire_view` keeps its connections in a `ViewWire` child of the viewport.** They end with the viewport.
  Lambdas outlived their viewports.
- **The V gate test calls `_view_key`,** because an exclusive dialog takes the key before the shell.
- **The manifest records `msaa_samples`** in place of `msaa_3d_mode`.

Nit, left as is: the Mode button's label uses the accent colour, which the Orbit toggle uses when on.
Revisit if users read it as a toggle.

## Part B — deliverables and precise contract (the architect, 2026-12-03, before launch)

| Path | Action |
|---|---|
| `client/cameras/camera_rig.gd`, `orbit_camera.gd`, `wayside_camera.gd`, `cab_camera.gd`, `camera_manager.gd` | `focus_point()` |
| `client/scene/terrain/terrain_material.gd`, `terrain_tile.gd` | the alpha-hash inputs; `neutral_material()` and the boundary material become shader materials with the same inputs |
| `client/scene/terrain/terrain_field.gd` | follows `LayerState` "terrain" opacity; hides at 0 % |
| `client/scene/track/sleeper_field.gd` | sleepers fade in X-ray |
| `client/scene/main.gd` | registers the global shader parameters; updates them once per frame from the camera manager and `ViewState` |
| `client/ui/layers_panel/layers_panel.gd` | the "Terrain opacity" slider below the tree |
| `client/core/user_settings.gd` | the saved terrain opacity |
| `client/ui/top_bar/ribbon.gd` | X-ray in the Mode menu and in V's cycle |
| `client/tools/capture/scenario.gd`, `capture_driver.gd`, `scenarios/xray.json` | the shot key `terrain_opacity` (0 to 100); a scenario |
| `client/tests/unit/test_xray.gd` (+ `.uid`), additions to `test_layers_panel.gd`, `test_terrain_material.gd`, `test_view_state.gd`, `test_capture_scenario.gd`, `test_camera_rigs.gd` | tests |
| `client/README.md` | x-ray and terrain opacity |

**`focus_point()`.**
- `CameraRig.focus_point() -> Vector3` is virtual, and the base returns the camera's global position.
  - `OrbitCamera` returns the point it calls `look_at` on: the damped anchor plus the pan offset.
  - `WaysideCamera` returns `damped_look_at()`.
  - `CabCamera` returns its camera's global position.
- `CameraManager.focus_point()` delegates to the active rig.
- All values are in world (Godot) axes. The client adds no geometry.

**The global shader parameters,** registered once in `main.gd` with
`RenderingServer.global_shader_parameter_add`:
- `xray_on` (bool);
- `xray_focus` (vec3);
- `xray_radius` (float);
- `terrain_opacity` (float, 0 to 1).

`main.gd` sets them every frame from `CameraManager.focus_point()`, the active camera's distance to it, and
`ViewState`:
- `xray_on` is true only in X-ray;
- `xray_radius = clamp(0.6 * distance, 40.0, 1500.0)`.

`terrain_opacity` follows `LayerState` and is set on change, not every frame.

**The terrain shader:**
- `float a = terrain_opacity;`
- when `xray_on`, the horizontal distance `d = length(world.xz - xray_focus.xz)`:
  - inside `0.75 * r`, `a *= 0.15`;
  - between `0.75 * r` and `r`, it rises smoothly to 1. That is,
    `a *= mix(0.15, 1.0, smoothstep(0.75 * r, r, d))`;
- `ALPHA = a; ALPHA_HASH_SCALE = 1.0;`, with no blend render mode, and depth drawn as opaque;
- the drape's own alpha discard (the `alpha_tex` mask) stays as it is.

**Sleepers** use the same rule through their own material in X-ray only, so they fade with the ground.
Rails and ballast are unchanged.

**Performance.**
- A cab-view perf block (`perf`) in `xray.json`. Its p95 frame time in X-ray must be within 10 % of the same
  block in Realistic.
- Write the scenario with two perf runs, or two scenarios if the harness allows only one perf block.
- Report both p50 and p95.

## Part B — review decisions (the architect, 2026-12-03)

The review failed Part B on two small blockers and answered the look question. The X-ray zone, the slider,
the focus plumbing and the performance (+5 % p95) are right. On the real Kralupy data at km 13 the buried
rail shows in X-ray, and in Realistic it is hidden.

**Deviations accepted:**
- the global `terrain_opacity`;
- the shared `XRAY_CODE`;
- the pure helpers;
- the sleeper shader material, once decision 1 is done;
- the slider wiring in `ui_shell.gd`;
- `xray_perf_realistic.json`;
- the `test_view_state` updates.

The fix round makes these changes.

1. **Blocker: the Realistic look is restored.**
   - The neutral terrain and the sleepers moved from `StandardMaterial3D`, which converts its `albedo_color`
     from sRGB, to shader materials whose `uniform vec3` took the same numbers as linear. The neutral terrain
     came out washed out and the sleepers about twice as bright.
   - Pass linear values: `NEUTRAL_COLOUR.srgb_to_linear()`, and the sleeper look's
     `albedo_color.srgb_to_linear()`. Or declare the uniforms `source_color`, and say which.
   - The two tests that pinned the raw sRGB numbers assert the right values, with a comment saying why.
   - A capture at a fixed pose matches the committed HEAD's look, side by side and by median colour. The
     reviewer measured HEAD's neutral terrain at (137, 153, 131).
2. **Blocker: no engine error at start.**
   - `register_view_globals` used `RenderingServer.global_shader_parameter_get_list()`, which logs "should
     never be used outside the editor" on every start and every scene reload.
   - Replace it with a `static var` flag that survives scene reloads.
   - Add a check that the capture's stderr has no `ERROR:` line: a scenario error when it does, or at least
     a line in the capture summary.
3. **Alpha-to-coverage under MSAA** (ADR 0011, amended).
   - The terrain shaders (drape, boundary, neutral) and the sleeper shader have two code flavours:
     - with MSAA 2×, 4× or 8×: `render_mode depth_draw_opaque, alpha_to_coverage;`, writing `ALPHA`, with
       no `ALPHA_HASH_SCALE`;
     - with MSAA off: today's alpha-hash flavour.
   - `ALPHA_HASH_SCALE` is a compile-time choice, so swap `Shader.code` on the shared shaders when the MSAA
     setting changes. `main.apply_render_to` is the hook, and all materials recompile once.
   - The zone's inner alpha becomes 0.25, one of four samples at MSAA 4×.
   - In X-ray the terrain casts no shadow (`cast_shadow` off on the terrain tiles), so its full-coverage
     shadow does not darken the buried rail. It casts again when X-ray ends.
   - **Tests:**
     - both flavours: no blend, depth opaque, the hash text only in the fallback, `alpha_to_coverage` only
       in the MSAA flavour;
     - the swap on an MSAA change;
     - the shadow switch.
   - **Captures:** X-ray and 50 % opacity at MSAA 4× and with MSAA off, judged side by side.
   - **Dated note, 2026-12-08 (T-155 C fix 4):** the "depth drawn as opaque" rule above does not hold under A2C for a shader
     that writes ALPHA. Under MSAA, A2C draws such a shader in the transparent pass, where it writes no depth unless it asks
     for it, so a farther surface is painted over a nearer one. The context shaders (surfaces, trees and water) therefore use
     `render_mode depth_draw_always;`. The terrain, drape and sleeper shaders keep the opaque mode in the source.
   - **Dated note, 2026-12-09 (T-155 C fix 5, F87 fixed):** the terrain, drape and sleeper shaders had the same defect,
     so under MSAA the water in front of the sleepers hid them at MSAA 4. `TerrainMaterial.flavour` now rewrites
     `render_mode depth_draw_opaque;` to `render_mode depth_draw_always, alpha_to_coverage;` in the MSAA flavour, so every
     see-through shader (terrain, drape, sleepers, context surfaces, trees, water) writes depth on its covered samples.
     The fallback flavour keeps each shader's own mode. Pinned in `test_xray.gd` for every shader.
4. **Test gaps:**
   - the orbit focus with a non-zero pan offset (or have `update()` call `focus_point()`, so the two cannot
     differ);
   - `main.gd`'s per-frame update of the globals, read back with `global_shader_parameter_get` on a
     `main.gd` script object, as `test_view_state` does for the wireframe seam;
   - the start-up registration;
   - `_on_layers_opacity_changed`;
   - the restore of the saved terrain opacity at start.
5. **The capture manifest** records `Session.view().mode()` for X-ray shots. Part B draws X-ray through
   shaders, so `drawn_mode`, which reads only `debug_draw`, says "realistic". T-146's screenshot tool will
   read this field.
6. **The slider row:**
   - the readout has a minimum width that fits "100 %", with gaps before the slider and after the label, so
     the knob never covers text in either preset;
   - a change by wheel or click is saved 0.5 s after the last change (one timer) as well as on drag end.
7. **Housekeeping:**
   - `scenario.gd`'s two functions move out of the constant block;
   - the `camera_rig.gd` header stops claiming `global_transform` resolves outside the tree.
8. **A real-data scenario.**
   - Add `client/tools/capture/scenarios/xray_kralupy.json`, gated on `${COYPU_DATA}` as
     `terrain_kralupy.json` is. It holds the far orbit and cab shots at km 13, in Realistic and X-ray.
   - Start from the reviewer's scratch scenario, which the architect copied to
     `scratchpad/arch144/real_km13_from_review.json`.
   - The low and mid poses put the camera under the ground and are dropped.
   - The scenario never contains the data folder's value, only `${COYPU_DATA}`. The architect runs it, with
     the variable set inline.

## Part B — fix round verified (the architect, 2026-12-03)

The fix round made decisions 1 to 8, and the mutations of items 1, 2, 3 and 6 each failed their tests.

**The architect's own checks:**
- the editor import is clean;
- 925 of 925 gdUnit tests ran, with 0 failures and 0 orphans;
- the suite's stderr no longer has the "outside the editor" line;
- the hygiene tests pass, and no file has a CR;
- both colours go through `srgb_to_linear`, the approach the reviewer measured against HEAD to within one
  8-bit unit;
- the alpha-to-coverage X-ray is a smooth, dimmed disc, with faint rings at its edge under MSAA 4×, and the
  hash fallback with MSAA off is unchanged.

**The real data.** `xray_kralupy.json` was run by the architect, with `COYPU_DATA` set inline for that one
command. It exited 0, and the capture now reports "no ERROR: line in godot_stderr.log".
- At km 13 in Realistic, the rail and the train are hidden under the terrain (F55).
- In X-ray, a soft disc around the train shows the red train and the buried rail line.
- In the cab view in X-ray, the track ahead reads through the ground.

F55 is closed by this part.

**The worker's deviations, accepted:**
- the global read-back seam (`set_global_seam`), because the headless renderer returns null;
- `capture.ps1` exits 4 when Godot's stderr holds an `ERROR:` line;
- the manifest's `view_mode`, now the state, with the debug-draw value in `drawn_mode`;
- `sync_coverage` is called around a shot's own MSAA override.

**Observation, not a defect.** Inside the X-ray disc the thinned terrain lies over the dark clear colour, so
the disc reads dark. A later polish could draw the buried track brighter in X-ray, or use a lighter clear
colour.

## Part C — deliverables and precise contract (the architect, 2026-12-03, before launch)

| Path | Action |
|---|---|
| `client/domain_mirror/alignment_table.gd` | read-only column accessors: `cant_mm_column()`, `curvature_column()`, `gradient_column()`, and `spacing()` (the table's row spacing in metres) |
| `client/scene/track/diagnostics.gd` (+ `.uid`) | new: `TrackDiagnostics`, which packs the columns, the palette, the bands, and the shader in code |
| `client/scene/track/track_corridor.gd`, `track_chunk.gd` | rails and ballast take the diagnostics material in Diagnostics, and `TrackMaterials`' look otherwise |
| `client/scene/track/sleeper_field.gd` | sleepers hidden in Diagnostics |
| `client/scene/terrain/terrain_material.gd` | a global `diagnostics_on`: the terrain is drawn in greyscale while it is true |
| `client/scene/main.gd` | registers and sets `diagnostics_on` with the other view globals |
| `client/ui/view/diagnostics_legend.gd` (+ `.uid`) | new: `DiagnosticsLegend`, a floating card in the 3D view's lower-left corner, only in Diagnostics |
| `client/ui/shell/ui_shell.gd` | mounts the legend; the Mode menu's Diagnostics items |
| `client/ui/top_bar/ribbon.gd` | Diagnostics in the menu and in V's cycle; a separator; the radio groups Curvature, Cant, Gradient and Ramp, Limits |
| `client/ui/dialogs/settings_dialog.gd`, `client/core/user_settings.gd` | "Diagnostics limits", one block per `Mode` |
| `client/tools/capture/scenario.gd`, `capture_driver.gd`, `scenarios/diagnostics.json` | the shot keys `diagnostics_quantity` and `diagnostics_scale`; a scenario |
| `client/tests/unit/test_diagnostics.gd` (+ `.uid`), additions to `test_view_state.gd`, `test_user_settings.gd`, `test_ui_preset.gd`, `test_capture_scenario.gd`, `test_alignment_table.gd` | tests |
| `client/README.md` | diagnostics |

**`TrackDiagnostics` (`client/scene/track/diagnostics.gd`).**

```gdscript
class_name TrackDiagnostics
extends RefCounted

const ROW_WIDTH := 4096

static func pack(table: AlignmentTable) -> Image                  # FORMAT_RGBAF; R curvature, G cant_mm, B gradient, A 1
static func texel_of(row: int) -> Vector2i                        # (row % 4096, row / 4096)
static func row_at(station: float, station_start: float, spacing: float) -> float   # the shader's mapping, on the CPU
static func value_at(image: Image, station: float, station_start: float, spacing: float, channel: int) -> float  # linear between rows, as the shader
static func ramp_colour(quantity: StringName, value: float, extent: float) -> Color
static func band_colour(ratio: float) -> Color                    # ratio = |value| / limit
static func range_of(table: AlignmentTable, quantity: StringName) -> Vector2   # the column's min and max
static func material_for(table: AlignmentTable) -> ShaderMaterial # one per alignment, cached
```

- The shader reads the station from `UV.y`. It finds `row = (station - station_start) / spacing`, clamped to the
  table, and fetches the two neighbouring texels with `texelFetch`. It interpolates them linearly in the
  shader, as `value_at` does on the CPU.
- **Uniforms:** `data_tex`, `station_start`, `spacing`, `row_count`, `quantity` (0, 1 or 2), `scale` (0 ramp, 1
  limits), `extent` (the ramp's half-range or range), `limit` (in the quantity's unit; curvature as `1/R`),
  and the palette as a small texture made by `ramp_colour`, so the colours are defined once.
- **The palette:**
  - curvature diverges: blue for left curves (κ < 0), white at 0, red for right curves (κ > 0), at
    ± `max(|min|, |max|)`;
  - cant runs from light to dark over 0 to the column's maximum |cant|;
  - gradient diverges, at ± the largest |gradient|, with green for falling and brown for rising.
- **The bands,** on `ratio = |value| / limit`:
  - below 0.8 is neutral grey;
  - from 0.8 to 1.0 is amber;
  - above 1.0 is red.

  For curvature the limit is `1 / min_radius`.
- **Sign convention.** Check the sign of `curvature` against `docs/data-contracts/coordinate-conventions.md`
  and T-147, the curvature-side task, and state in the legend which colour is a left curve. A wrong sign is
  a finding, not something to fix in the client.

**Limits, in `UserSettings` section `diagnostics`.** Keys are `<mode>_cant_mm`, `<mode>_min_radius_m` and
`<mode>_gradient_permille`. The defaults are placeholders, pending the user:

| Mode | Max cant | Min radius | Max gradient |
|---|---|---|---|
| Heavy rail | 150 mm | 300 m | 12.5 ‰ |
| Tram | 100 mm | 25 m | 70 ‰ |
| Trolleybus | 0 mm | 15 m | 80 ‰ |
| Service road | 0 mm | 15 m | 120 ‰ |

- The limit set used is the drawn alignment's `mode`.
- A limit of 0 means none is set, so that quantity shows grey in Limits.
- Settings uses `NumberField` (T-136 B) for the values. The rows are inside the dialog, so they may take focus.

**The legend** (`DiagnosticsLegend`, FOCUS_NONE, `mouse_filter` ignore):
- a title, such as "Curvature" with its unit "1/m" and radius hints, "Cant (mm)" or "Gradient (‰)";
- in Ramp, a horizontal colour bar with the minimum, 0 where it applies, and the maximum;
- in Limits, three swatches: "within 80 %", "80–100 %" and "over the limit (<limit> <unit>)";
- for curvature, it names the side: "left ← blue · red → right".

It uses `InspectorPanel`-style theme tokens (`DiagnosticsLegend/colors/*`) in both themes.

**The terrain in Diagnostics:** greyscale, by luminance mix, through the global `diagnostics_on`. Every
terrain material honours it.

**Capture:** `diagnostics.json` uses the Kralupy `.coypu` and the synthetic imports at 1280 × 680. It has six
shots, curvature, cant and gradient each in ramp and in limits, over a view that shows several curves. The
key `diagnostics_quantity` takes curvature, cant or gradient, and `diagnostics_scale` takes ramp or limits.

**Acceptance criteria** (as Part C's list, made exact):
1. `pack` equals the three columns as float32, row for row. The wrap at 4096 is tested with a synthetic table
   of 10000 rows: rows 0, 4095, 4096 and 9999 land at the right texels.
2. At the stations of `shared/golden/frame_eval.json`, curvature and cant read through
   `value_at(pack(table), …)` equal the golden values to float32 precision. Gradient is checked as
   `tan(pitch)`, to 1e-6.
3. `ramp_colour` at chosen values (−extent, 0, +extent, and halfway) and `band_colour` at 0.79, 0.8, 1.0
   and 1.01.
4. The shader source holds the same mapping (a code check, as T-135's source-map test did), and the palette
   texture equals `ramp_colour` at its texels.
5. Settings: the limits round-trip per mode, show in the dialog, and take effect at once (the shader
   uniform). 0 means none.
6. The legend matches the quantity, the scale, the range and the limit, and is visible only in Diagnostics.
7. Menu and V:
   - Diagnostics joins the cycle;
   - the quantity and scale radios set `ViewState`, by real input, and persist;
   - the ribbon still fits 1280 px.
8. Capture: the six shots run with no scenario errors and no engine `ERROR:` line. The Kralupy curves show
   as coloured runs whose side alternates as the alignment does. Cant runs on the same curves. Limits shows
   grey where the line is within 80 %.
9. No regressions: every gdUnit test passes, executed equal to declared, with 0 orphans; the hygiene tests
   pass; and the Realistic, X-ray and Wireframe looks are unchanged. Compare `view_modes.json`'s shots.

## Part C — review decisions (the architect, 2026-12-03)

The review failed Part C on two blockers. The kernel is right and tested: the pack, the station search, the
palette, the bands, the limits and the legend text.
- **The sign.** κ > 0 is a left turn, confirmed from the docs, the backend and the baked Kralupy table. Red
  marks a left curve and blue a right curve.
- **The search costs nothing measurable:** at most 0.2 % on p95, and Diagnostics is often faster, since the
  sleepers are hidden. No CPU resample.
- **The other looks are unchanged.** Realistic, Wireframe, MSAA and X-ray are pixel-identical to HEAD.

**The worker's deviations, accepted:**
- the station kept in alpha and the binary search, because the frame table is not uniform;
- blue for κ < 0 and red for κ > 0, as the data has it;
- two separators;
- the legend as a child of `UiShell`;
- the sleepers hidden in `TrackCorridor`;
- the RGB8 palette with `source_color`;
- `band_ratio`;
- the four-mode test updates.

**Rejected:** the missing theme tokens (decision 3), and the hand-emitted radio clicks (decision 7).

The fix round makes these changes.

1. **Blocker: the coloured track is readable** (`diagnostics.gd`).
   - The diagnostics material is an overlay: `render_mode unshaded, blend_mix, depth_test_disabled;`,
     `ALPHA = 1.0` at the end of `fragment()`, and `render_priority = 127`. The track then shows through the
     terrain everywhere, in exactly the palette colours.
   - A minimum on-screen width, in the vertex stage: widen each vertex along the horizontal part of its
     normal, which the sweep makes lateral, by half of `min_width_px × metres per pixel at its depth`.
     `min_width_px` is 2.5. It is per eye, with no post effect, so it is stereo-safe.
   - Diagnostics chunks cast no shadow.
   - The overlay may draw over the train in a top-down view. That is accepted for Diagnostics, and the
     legend's card says nothing about it.
   - ADR 0011 gains a line: the diagnostics overlay uses the alpha pass at alpha 1, so order does not show.
2. **Blocker: the Settings dialog fits.**
   - The limits become one table: a header row, then one row per mode (Heavy rail, Tram, Trolleybus,
     Service road), and one column each for max cant, min radius and max gradient.
   - The row of the drawn alignment's mode is marked: bold, with "(in use)".
   - A test asserts that the dialog fits 1280 × 680 with its Close button on screen.
   - The limits commit on Enter or a focus loss, not on every keystroke, so typing "300" never passes
     through R = 3 m.
3. **Theme tokens.** Add `DiagnosticsLegend/colors/{card,ink,caption}` to both themes, next to the
   `InspectorPanel` entries, so the Sandbox legend is dark. A test asserts both themes have them.
4. **The greyscale terrain is darker,** with luminance × 0.45 in every terrain material, so the neutral
   "within 80 %" band stands out.
5. **The scene wiring is tested.**
   - Extract `main.gd: wire_diagnostics(corridor, shell, …)`, as `wire_view` was, and test the real wiring.
     The reviewer's proof of concept is
     `scratchpad/r144c/exp0/client/tests/unit/test_poc_refresh.gd`.
   - The test covers:
     - entering Diagnostics puts the override material on the ballast, hides the sleepers and shows the
       legend;
     - a limit edit reaches the material's `limit` uniform;
     - leaving restores all three.
   - Add shader string checks for `pick()`'s channels, the palette row, and the cant and diverging mappings
     of `u`.
6. **A quantity or scale chosen outside Diagnostics switches the view to Diagnostics,** so the choice is
   seen.
7. **The radio tests drive real input.** Open the Mode button by a real click, then use real `InputEventKey`
   arrow keys and Enter, as the reviewer's `test_poc_popup.gd` does. No hand-emitted `id_pressed` is left.
8. **The legend and the capture:**
   - the ramp's "0" label sits where 0 falls on the bar, or is left out when 0 is outside the range;
   - the curvature side text is "red = left curve · blue = right curve";
   - when a quantity is zero all along the line, the legend says so, e.g. "This line has no cant.", and the
     bar is not drawn;
   - the capture's `diagnostics_quantity` and `diagnostics_scale` reset to Curvature and Ramp in a shot that
     omits them, and a perf block can set them;
   - a test restores the saved quantity and scale into `Session.view()` through `UiShell`.
9. **The capture framing.** `diagnostics.json`'s first shot sets `time_s` 800, `orbit_zoom_notches` 33 and
   `orbit_drag_px` [0, −300]: top-down, about 1.9 km, with the lead at about 12 994 m. The later shots do not
   move. The view shows three curves of alternating side. Keep a close oblique shot at about 500 m as well.

**Open, recorded in the roadmap:**
- **No repository fixture has cant** (F68), so "cant runs on the same curves" cannot be shown yet.
- **Kralupy's gradient** reaches −82 ‰ and +66 ‰ over stations 16 477 to 16 862 m. The ramp exposes it, which
  is its job as a regression check. Whether it is an artefact of the idealised profile is a question for the
  user.

## Part C — fix round verified (the architect, 2026-12-03)

The fix round made decisions 1 to 9, and the nine mutations each failed their tests.

**The architect's own checks:**
- the editor import is clean;
- 978 of 978 gdUnit tests ran, with 0 failures and 0 orphans;
- the hygiene tests pass;
- no file has a CR or a hidden character.

**What the shots show:**
- the top-down overview at time 800 shows the coloured track clearly: red left curves and blue right curves,
  alternating, with the transitions ramping through white;
- the close oblique view reads the same;
- the Settings dialog fits 1280 × 680 in both presets, with the limits table, "Heavy rail (in use)" in bold,
  and the Close button on screen;
- Realistic, Wireframe, MSAA and X-ray match HEAD's shots byte for byte, and only the Mode-menu shots differ
  (more items).

**The worker's deviations, accepted:**
- the limits table's widths;
- "0 sets no limit" moved into tooltips, so the dialog fits;
- a seventh, close shot;
- the overlay was already in place from round 1, so the ADR 0011 line covers it.

**T-144 is done.** Its three parts give four view modes, anti-aliasing settings, compressed drapes, x-ray
with terrain opacity, and diagnostics. The M4 exit criterion "the diagnostics view mode renders curvature,
cant and gradient as colour ramps, doubling as a visual regression check on the kernel" is met for curvature
and gradient. Cant waits for a fixture that has cant (F68).
