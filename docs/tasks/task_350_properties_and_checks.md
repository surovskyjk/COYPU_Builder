# T-350 Properties and checks of the approved main screen

**Status:** in review · **Depends on:** T-347, T-348, T-349 · **Area:** client (`coypu_shell` and the sections other addons add to the Inspector)

The fourth part of the main screen Jakub approved on 2026-12-31: the right panel. The strip along the line and the status bar follow.

## Contract

1. **One row shape**, `PropertyRow` (`coypu_shell/ui/widgets/property_row.gd`): the caption on the left, its symbol in italics, the value in a
   column of its own, the unit beside it in grey. `PropertyRow.dress(row, label, value, options)` shapes a row an addon built, so the
   addon's node structure and its edits stay. A caption that ends in a unit, such as "Offset [m]", gives its unit to the unit column.
   A number is semi-bold and right aligned. A value that cannot be changed stands on the grey ground (`ValueLabel`).
2. **One heading.** The header of the panel says what is selected, its kind and its name (`InspectorPanel.title_changed`). An addon names the
   subjects only it knows with `InspectorPanel.set_subject_title(text)`. The second heading inside the panel goes.
3. **"More properties"** replaces "Details": `InspectorPanel.more()` is the column it opens. It holds the former details, the IFC
   identity, the work breakdown, the volumes and the rule that placed an object. A rule that could not do something, and a level crossing's, stands among the rows. It is closed at first, and its state is remembered for each kind of subject while the app runs.
4. **Checks**, `FindingsSection` (`coypu_shell/ui/inspector_panel/findings_section.gd`), below the properties after a line: at most three open findings,
   those of the selected object first, each with the sign of its severity, its sentence and the link to its place. Below them "All issues (n)" opens the list.
   The sentence, the value and the limit are the backend's. With nothing to show it says why: no rules chosen, not run yet, nothing found.
   The section is hidden while the whole list is open under the panel.

## Decisions

- No request, command, shortcut or saved setting changes.
- Symbols are given only for the quantities the manual or the approved picture names: *R*, *L*, *D*, *b*.
- In Czech the list of issues is called "Nálezy" everywhere, as in the approved picture; it was "Vady" in the list and "nález" on the ribbon.

## Acceptance

- Both styles at 1280 × 720 and 1600 × 900, in English and Czech; every section fits the panel's width.
- Everything can be done by the keyboard.
