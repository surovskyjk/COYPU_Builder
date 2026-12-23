# T-301 — Panels one can read: contrast, themes and tidy dialogs

**Milestone:** Phase 4, interface. **Depends on:** T-268, T-272 A. **ADRs:** 0023.

From the audit of 2026-12-23, whose finding numbers are used below.

## Contract, in this order (cut from the end)

1. **Text colours from the theme (12).** Hint, error, warning and disabled text come from named theme colours with at least 4.5 : 1 on every panel of both styles, read when the control has its theme and again when it changes. One place replaces
   the constants in about 17 files. A test computes the contrast of each named colour on each panel background.
2. **The settings grid (13):** no hidden control as a grid cell; the message sits in its field's cell. The same pattern elsewhere is found and mended.
3. **The Output panel uses the theme (14):** light style, visible boxes and buttons. T-289 may shorten its cut values: keep to colours and styles.
4. **Checks that were not made (11).** "The checks found nothing" never stands alone when a design's mode has no active rule pack: "Not checked: no active rule pack for Tram", first in the list, with the bundled packs offered.
5. **Labels in the 3D view (15):** no "-0.0" anywhere (guard negative zero in the one formatter), and the track name's leader does not cross the kilometre chip.
6. **Dialogs before the first touch (18):** radio icons in the theme; the Import dialog opens without an error and offers *New project…* when none is open.

## Acceptance criteria

1. Client unit tests per item; pictures at 1280 × 800 of Settings, Output, Library, the rule dialog and New project, before and after.

T-289 works in the Library, the issue list's layout, the ribbon and the project settings; T-299 in New project's fields and the Compute runs dialog; T-293 adds a report view to the checks dock. Keep edits there to a few lines.

## As built

Built on 8cf1602d.

- **Text colours.** The two themes hold the named colours as `Label` variations: `MutedLabel`, `HintLabel` and `ErrorLabel` as before,
  with the new `WarningLabel` and `SuccessLabel`. A label takes one through `theme_type_variation`, so it follows its theme by itself.
  `ThemeText` (`coypu_core`) names them and gives the colour for a tree's or a list's item, which its panel reads again at
  `NOTIFICATION_THEME_CHANGED`. The colour constants of 33 scripts are gone. The small cards over the 3D view stay dark in both styles and
  use `ThemeText.ON_DARK_ERROR` and `ON_DARK_WARNING`.
- **Settings.** The program path's refusal shares the cell of the note under it. No other grid hides one cell of a row alone.
- **Output.** The panel takes the shell's theme at `setup()` and at each `preset_changed`; its own card style is gone. A `TabBar`
  outside a `TabContainer` has the look of the shell's tabs in both themes.
- **Checks.** `ChecksSession.unserved_modes()` gives the modes of the project's designs without an active pack. The issue list names
  each at its top, with a button for each bundled pack that serves it. "The checks found nothing." is left out when no design's mode
  has a pack.
- **Labels.** `Fmt.number` gives a value that rounds to nought no sign. A leader and the other cards keep clear of each other, so a
  kilometre chip under a track's name gives way to it.
- **Dialogs.** `CheckBox` has the round icons in both themes. What the Import dialog's Source step still waits for is muted text, not
  an error, and without a project the step offers *New project…*.
