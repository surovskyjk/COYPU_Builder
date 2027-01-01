# T-362 The menu Appearance: theme, accent, chart colours, panels

Part of the redesign to the COYPU manual (T-345 on). Jakub approved the pictures on 2027-01-01: "Vzhled opens from the right end of every
ribbon tab". The window Settings with its list of pages is T-363.

## Goal

The user chooses the theme, the accent and the chart colours, which the manual keeps separate (`docs/principles.md`, *Customisation*), with
the language and the place of the panels, in one menu at the right end of the ribbon.

## Contract

- `UserSettings` keeps `theme`, `accent` and `chart_colours` in `[interface]`: `theme() -> StringName` (`&""` until chosen, a name of
  `CoypuLook.THEMES`, or `THEME_SYSTEM`), `accent()`, `chart_colours()` and their setters. An unknown value is ignored.
- The styles `engineering` and `sandbox` keep their ids in the settings file. They mean only where the panels stand, and are named
  "Beside the 3D view" and "Over the 3D view". **A settings file from before shows what it showed**: without a theme, `engineering` is
  light and `sandbox` dark. The first choice of the panels' place keeps the theme that is seen.
- `ShellTheme.of(look, accent, palette, over_view) -> ShellTheme`: one theme per choice, kept; the two `.tres` for the two defaults.
- `UiShell.apply_colours(theme_choice, accent, chart_colours)`, `look()` and `is_dark()`; `preset_changed` is emitted after it too. The
  background of the 3D view and the map follow the theme, not the panels' place.
- `LookRows`, a `GridContainer` with `chosen(what, id)` and `show_values(values, look, opacity)`, which T-363 uses on its first page, and
  `LookMenu` in the ribbon (`app.look`, in `RibbonRows.END`).
- `CoypuLook.profile(c, palette)` and `timeline(c, palette)`: the chart colours reach the longitudinal profile and the strip along the line.

## Acceptance

1. The menu is at the right end of every tab, works without a project, and is found by the command field.
2. A choice shows at once and the window stays open; it is there again after a start. The language waits for the next start and says so.
3. Every row is reached by Tab and the arrows, the focus is seen, Escape closes the window. No segment moves when it is chosen.
4. Text, warning and error stay readable and apart in each of the 48 combinations (`test_shell_theme.gd`).
5. Nothing is cut off at 1280 × 720 in German.

## Not part of it

The colours of the services in the tab Trains, which belong to the plan; the panels in VR, which stay dark; a theme for exported pictures.
