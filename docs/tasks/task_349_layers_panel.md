# T-349 The panel Layers of the approved main screen

**Status:** in review · **Depends on:** T-347, T-348 · **Area:** client (`coypu_shell`, `coypu_labels`, `coypu_structures`, `coypu_checks`)

The third part of the main screen Jakub approved on 2026-12-31: the left panel. The properties and the checks on the right follow.

## Contract

1. **Structures** are a group of their own: every platform, bridge, tunnel, culvert, wall and crossing is a row. A click selects it as a click in the
   view does, and what is selected in the view is highlighted here. `LayersPanel.set_place_rows([{id, select, layer, text, tooltip}])`; the
   rows come from `LabelStore.place_rows()`, which reads `label.model` as before.
2. The group's eye shows and hides the layers its rows are drawn on: `structures` (new), and for platforms and crossings
   `objects.structure_part` and `objects.level_crossings`. It is open when all rows are visible.
3. **The eye** of a shown row is drawn only while the pointer is on the row or the row is selected. The eye of a hidden row is always drawn. Space
   switches the eye of the selected row, as before.
4. **A warning sign** stands at the right of a row that the checks found something about (`LayersPanel.set_findings({id: sentence})`), that is flagged
   (a junction), stale (the corridor) or without a place (a label). Its tooltip says what. A press on a finding's sign opens the
   list of issues, filtered to that object; Shift+Enter does so for the selected row. The name keeps its normal colour.
5. **Groups fold** with the chevron at their right. In a panel lower than 560 px the terrain, the imagery and the labels start folded, unless the
   user has unfolded them or something in them is selected.
6. Names: *Tracks* (Koleje), *Structures* (Stavby), in Czech also *Výhybky* and *Zařízení*. A design's row ends with ", design".

## Decisions

- Hiding a layer, the order of the sources and the right-click menu work as before. Nothing is saved that was not saved before.
- The kinds of placed objects stay as they are (equipment, furniture, structure parts). The approved picture lists "Trakční vedení" and
  "Návěstidla"; objects have no such kinds today, and the picture's data were an example.
- Accepted issues and notes of severity "info" give no sign.

- The eye appears where there was one before; alignments, junctions and single structures have none.

## Acceptance

- Both styles at 1280 × 720 and 1600 × 900, in English and Czech.
- Everything can be done by the keyboard: the arrows, Space, Left and Right, and F6.
