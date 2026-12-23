# T-294 — Sheets, round four: labels that see the marks, faster pictures, tidier legends

**Milestone:** Phase 4, drawings. **Findings:** F424, F446, F399, F397, F393, F282, F426. **Depends on:** T-284, T-221 B. **ADRs:** 0025.

## Contract, in this order (cut from the end)

1. **Marks as obstacles (F424).** Notes, leaders, dimensions, revision clouds and legends placed on a sheet are obstacles for its labels. When no place is free,
   a label keeps its old one and the sheet gets the existing "label crosses" issue. The order of placement stays deterministic.
2. **PNG in parallel (F446).** The sheets of a set are drawn in worker processes (at most the number of cores less two, at most four), with the same bytes as today,
   one progress and one Cancel that stops all of them within a second. State the time for 50 sheets before and after. No process is left behind
   when the backend ends.
3. **Group labels (F282).** A run's group label of more than six values breaks into two lines or splits in two, so scenario 1's two 1:5000 stage plans lose
   their unplaced label.
4. **Ring fill (F397).** A lined tunnel ring is one polygon with a hole on screen, in SVG, PDF, PNG and DXF.
5. **Small ones:** F393 (a missing rotation keeps the automatic one), F399 (room for a legend of two rows, if T-272 A has not solved it), F426 (the Arrange hint
   card does not cover the sheet at 1280 px).

## Acceptance criteria

1. Tests per item; the drawing goldens change only where an item says so, each named with its reason.
2. `-m scenario` once: labels left unplaced before and after in the report.
3. One plan sheet with notes and clouds and one stage plan as pictures, both looked at critically.

## As built

- **Marks.** `place_labels` takes the lines of the sheet's clouds, callouts and leaders (`annotate/marks.py:
  mark_lines`) as soft obstacles: every candidate is tried clear of them first, then without them, so a mark never
  leaves a label unplaced. The texts of the marks, the dimensions and the legend's frame were obstacles before and
  stay hard ones. The issue is a new one, `drawing.label_crosses_mark`: the existing
  `drawing.label_override_overlaps` says that the label was placed by hand, which is not true here.
- **PNG in workers.** `coypu_io_drawings/png_pool.py`: `spawn` children, at most four and at most the cores less two,
  none for fewer than three sheets. A child's reply is bytes and is never unpickled. A sheet no child drew is drawn
  by the calling thread, which so gives the writer's own refusal. A child watches its parent and ends with it.
  50 sheets of a default set on a machine of 16 threads: 167 s in one thread, 85 s with four workers, equal bytes,
  measured while other work ran.
- **Group labels.** A run's label is split, not broken into lines: the label of a run is placed in rows along the
  axis, and a second line would double the room each row needs. More than six texts give `ceil(n / 6)` labels of
  about equal length, each anchored at the middle of its part of the run. The last part is placed first: placed in
  station order, an earlier part lay across the leader of the last one, which then found no place.
- **Ring fill.** `model.Path.holes`. The box, the headwall with its opening and the lining of a bored tunnel are one
  path with a hole. Before, the box and its inside were two hatched paths, so a sheet hatched the clear room, and a
  lined bored tunnel was not drawn on a section sheet at all. A path without holes keeps the digest it had. In the
  app's section the lining was two halves with a line down the middle; it is one part with `holes` now.
- **An override without a rotation** (F393) keeps the rotation of the label's first own candidate.
- **The legend of two rows** (F399) was solved by T-272 A: nothing changed here.
- **Arrange's hint** (F426) has its own room under the paper: the fit area ends above it. A fitted sheet is fitted again
  when the mode goes on or off, and one the user has zoomed or panned stays where it is.
