# T-345: The shared values of the COYPU look

**Milestone:** the redesign to the COYPU manual, step 1 of 6. **Depends on:** nothing. **ADRs:** 0012, 0019.

## Context

Jakub wants Builder to look like the other COYPU apps. The manual is the repository `surovskyjk/COYPU_UI`, version 1.0.0. This step brings its
values in: colours, font, icons and logo, through one place in the code. Nothing moves, and no command, text or shortcut changes. The new main
screen is a later step: Jakub chose the ribbon of the manual with a minimap.

## Preconditions

The interface takes its look from two theme files (`UiPreset`). The panels that draw themselves read their colours from the theme, with a
fallback table each.

## Deliverables

- `client/addons/coypu_core/look/`: copies of the manual's tokens, fonts and logo, `coypu_look.gd`, `README.md` with the version
- `tools/update_look.py`: makes the copies, also of the shared icons under Builder's names
- `client/addons/coypu_shell/ui/theme/shell_theme.gd`, and the two `.tres` files, which now only name a look
- The colour tables of panels, cards, plates and the VR panel in `client/addons/`
- `client/project.godot`: the window icon
- `client/tests/unit/test_shell_theme.gd`, `docs/tasks/img/t345_*.jpg`

## Contract

1. `CoypuTokens` is the manual's file, unchanged. `CoypuLook.font(strong)`, `.light(name, alpha)`, `.dark(name, alpha)`,
   `.of(control, name, alpha)`, `.anywhere(alpha)`, `.colours(theme, accent, palette)`, `.profile(colours)` and `.timeline(colours)` are how Builder reads it.
2. `ShellTheme` is a `Theme` with the properties `look`, `accent`, `palette` and `floating`. Setting one builds it again.
   `engineering_theme.tres` is light and docked, `sandbox_theme.tres` is dark and floating, at the same paths as before.
3. The names of the type variations and of the panels' colours stay. New names of `ProfilePanel`: `band_left`, `band_right`, `band_structure`,
   `axis`, `stale` and those of the profile's handles, which had only a fallback before.
4. Labels over the 3D view, the card of a label, and the panel in VR, take the dark colours in every look.

## Invariants

- Paddings, bar heights and icon sizes stay. The width of a text changes with the font, and nothing else moves.
- Colours of real things stay as they are: materials, paints, cables, pipes, point classes, layers of a section, sheets.
- Every text has at least 4.5 : 1 on its ground, in every theme and with every accent.
- No new dependency, no request to the network.

## Acceptance criteria

- The theme builds for 4 themes × 4 accents × 3 palettes, and text, hints, warnings and errors in it reach the contrast above.
- Every type and name of the old theme files exists in the new theme (compared once by a script; the test compares the two new files).
- A colour that a panel draws or stores itself follows the look too: `CoypuLook.of(control, name)`.
- Cut and fill, and the four speed tiers, differ from each other in every theme.
- The font has every sign the app writes in Czech, English and German. The arrows ▾ and ▸ come from the system, as before.
- The tests of the changed panels pass.

## Out of scope

The choice of a theme by the user (it comes with the button *Vzhled* of the new main screen), the layout, the words, the size of the text in VR,
the colours of previews, handles and snapping in the 3D view (the manual has no rule for them), and the About window.

## Decisions taken without asking

- The accent is blue and the theme light, as the manual's defaults. The dark floating style stays until Jakub decides about it.
- Cut, fill, formation and the speed tiers take the manual's colourful lines in every palette, because the calm palette has only three tones.
- Stops on the timeline are grey. Orange now means only "check this".
- Shared icons replace Builder's where the meaning is the same. Builder's other icons keep their drawing and take the shared line width.
- A handle of the profile is hollow when it can be dragged, grey when it is locked, and in the accent when it is chosen.
- Bridges and tunnels in the profile are violet, so they differ from the terrain, which is grey. The manual names no colour for them.
- The dots of the review: open orange, in progress in the accent, resolved green, closed grey.
- Dialogs get a light title bar with a thin shadow instead of a dark bar.

## Verification

From `backend/`: `uv run python ../tools/check_deps.py`, `uv run ruff check . ../tools`, `uv run ruff format --check . ../tools`,
`uv run python ../tools/check_strings.py`, `uv run python ../tools/extract_strings.py --check`, and
`uv run python ../tools/run_client_tests.py -a tests/unit`. Pictures of the main screen and of dialogs before and after, in both styles.

## Report back

What changed on pictures, tests that had to change and why, and what the manual lacks.
