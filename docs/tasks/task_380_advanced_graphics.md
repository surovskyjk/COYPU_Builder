# T-380: Advanced graphics, as a switch

**Milestone:** M12 (output), for the 3D view of the PC app
**Decisions this implements:** [ADR 0025](../adr/0025-rendering-and-output.md) §3 (the looks). Its text gets a short addition.
**Order:** first of three. T-382 (weather) and T-383 (surfaces) build on this contract.
**Language of the work:** British English. Every new text in the interface has its Czech and German in `client/locale`.

## Context

The user wants a live picture that comes as close to reality as the engine allows, switched on when it is wanted. The engineering view
must stay what it is: plain, with good visibility, measures and scales.

The look *Presentation* (`ViewState.PRESENTATION`, applied by `ViewLook`) already has a physical sky, screen-space shading and reflections, four shadow
cascades and haze. What it lacks is choice: every computer gets the same effects.

## Contract

### 1. The levels

- `GraphicsLevel` in `client/addons/coypu_viewport/view_looks/graphics_level.gd`: `STANDARD` (default), `HIGH`, `FULL`, `CUSTOM`.
- `STANDARD` is the look *Presentation* of today, value for value (`ViewLook.snapshot`).
- `UserSettings.graphics_level()` / `set_graphics_level()`, section `[graphics]`. Each switch of §2 has a key of its own; changing one turns the
  level to `CUSTOM`. An unknown level, key or value in the file falls back to its default.
- **Advanced graphics** is one switch in the menu *View* above the 3D view, under the looks: off is `STANDARD`, on is the level last chosen (first time
  `HIGH`). It is enabled only in the look *Presentation* and says so otherwise. Settings has the levels and the switches in a group *Graphics*.

### 2. The switches

| Key | What it does | High | Full |
|---|---|---|---|
| `global_light` | Light that bounces between surfaces (SDFGI) | off | on |
| `occlusion` | Ambient occlusion and indirect light, their quality | medium | ultra |
| `reflections` | Screen-space reflections, their steps | on | on, more steps |
| `shadows` | Size of the shadow map, reach and softness | 4096 | 8192 |
| `air` | Volumetric fog with sun shafts | off | on |
| `glow` | Glow of lamps, signals and the sun on metal | on | on |
| `smoothing` | Edge smoothing: MSAA, TAA, FSR 2 | MSAA 4x | TAA with MSAA 2x |
| `render_scale` | Pixels drawn for each pixel shown, 0.5 to 2.0 | 1.0 | 1.0 |
| `eye` | Exposure that follows the light, within limits | off | on |

A key may be left out only if the engine cannot do it in this scene (a moving render origin, float32 tiles, picking). The report says why
and shows the picture.

### 3. Colour filters

- `ColourFilter`: `none` (default), `warm`, `cool`, `overcast`, `old_film`, `black_and_white`, and an amount from 0 to 100 %.
- They are made in code as a colour table of the `Environment`. No image file of others is added.
- They act on the 3D view alone, never on the interface, and only in the look *Presentation*.

### 4. It stays quick and safe

- `GraphicsGuard` watches the frame time at `HIGH`, `FULL` and `CUSTOM`. When the median over 3 s is longer than 33 ms it lowers
  `render_scale` in steps to 0.6, then offers the next lower level in one message that can be turned off. It never changes a level by itself.
- The level is applied after the window is shown. If the app ended while a level was being applied, the next start uses `STANDARD` and says so.
- An effect whose first use compiles shaders shows that the app is working and does not block input for longer than 0.5 s at a time.

### 5. What must not change

- **The engineering look, X-ray, wireframe, diagnostics, checks, plan, sections and sheets are identical to before at every level.** A test compares
  `ViewLook.snapshot` for each look and level, and that a look entered and left restores every value.
- Picking, measuring, labels, handles and highlights work and stay readable at every level. Labels and handles are not blurred, tinted or
  drowned by glow, fog or filters.
- VR has its own look (`vr_look.json`): no level reaches it.
- Stills, panoramas and videos of the Output mode can use a level of their own; the default is today's picture.

## Acceptance criteria

1. The contract's tests are in `test_graphics_level.gd`, `test_colour_filter.gd` and `test_graphics_guard.gd` (stand-in frame times).
2. Pictures at 1280 x 800 of one scene by day and in the evening: engineering, standard, high, full, and each filter.
3. A table with the frame time of each switch alone. In the cloud it is measured with the software renderer and says so; the architect measures
   on a real graphics card before merging.
4. The manual's chapter 04, in every language it has, says what each level costs and that measuring belongs to the engineering look.
5. All gates and the client's unit tests pass.

## Limits

No new dependency, no downloaded texture, sky or colour table. If a file of others would clearly help, name it with its licence in the report
and leave it out. No changes in the backend.
