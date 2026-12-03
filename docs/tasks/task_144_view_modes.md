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
