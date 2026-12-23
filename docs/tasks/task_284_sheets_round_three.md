# T-284 — Sheets, round three: element tables, an index sheet, clouds and callouts, PNG, and a list that shows its names (backend, client)

**Milestone:** Phase 4, drawings. **Depends on:** T-221 B, T-258, T-263, T-269. **ADRs:** 0023, 0019.
**Estimate:** medium to large, M–L; the order below is the order when time is short.

## Contract

1. **The sheet list shows names** (F359). At 1280 px at least 24 characters of an average name are readable: the status
   columns become icons with tooltips, the list may be wider, a drag changes its width and the width is kept. The paper
   and the toolbar keep their fit at 1280 and 1600 px.
2. **Tables on a sheet.** A viewport kind `table` with a source: `alignment_elements` (each line, arc and transition:
   number, type, stations, length, radius, cant, parameter, start point coordinates), `key_points` (stations and
   coordinates), `profile_points`, `junctions` (name, type, station, angle, hand), `structures`, `objects` (name, type,
   station, offset), `quantities` (a WBS level) and `cadastre_parcels` where that data exists. Columns are chosen and
   ordered in the viewport options; text in the style's roles, the style's number format, a header repeated when the
   table runs on to a second column of the same viewport; a table that does not fit says how many rows are left out.
   The three exports and the search text of the PDF carry it.
3. **An index sheet.** A set can have a cover: the project's data from the title block, the list of the set's sheets
   (number, title, scale, paper, revision, date) and a key plan with every plan sheet's frame and number. "Generate set…"
   offers it. It updates by itself.
4. **Revision clouds and callouts.** In Arrange: draw a cloud around a place with its revision's letter in a triangle;
   a detail callout: a circle or rectangle on a plan that names a detail viewport or another sheet ("1 / 12"); a
   leader note with a text. All are rows of the sheet with undo, selectable and movable as dimensions are.
5. **PNG export** at 150, 300 or 600 dpi beside PDF, DXF and SVG, written from the PDF's own drawing primitives with
   no new dependency; if no approved library can rasterise, export the page as the client draws it, at the same size.
6. **Small faults**: the zoom box is never empty while a dialog is open (F390); the thin-solid rule can be switched off
   per layer in the style (T-269's finding).

## Deliverables

`coypu_drafting` (new view and annotation modules), the server's drawing context, `coypu_sheets`, the drawing set
definition, `docs/data-contracts/drawings.md`, chapter 25 in both languages, tests. Goldens move only by additions.

## Acceptance criteria

1. The element table of a line–transition–arc design: every value against the closed formulas; the count of rows left out.
2. The index follows a renamed and an added sheet; the key plan's frames equal the viewports' ranges.
3. Clouds, callouts and notes: add, move, delete, undo; in all exports; a callout to a deleted sheet is an issue.
4. A test of the characters shown at 1280 px; the zoom box test.
5. Captures of an index sheet, a plan with a table, a cloud and a callout. Look at them as a drawing office would.

## Out of scope

Bills of quantities as reports (they exist); DXF underlays (T-283); the wiring scheme (T-282).

## As built

- **Sheet list.** The count and the dot became one state icon with a tooltip, the list is 292 px wide at 1280 px and
  320 px above, and its right edge drags: the width is a user setting (`[sheets] list_width`), a double click brings
  the default back. The test counts the characters shown at 1280 px.
- **Tables.** `coypu_drafting/tables.py` holds the sources, their columns and their records, `views/table.py` draws
  them, and `server/drawing_tables.py` reads what the document holds. Ten sources: the eight of the contract, and
  `project_data` and `sheets`, of which the index sheet is made. The columns are typed (length, station, angle),
  so a style formats them; a station is written to the millimetre. Rows go on in a further block with the heads
  repeated, and the rows left out are said in the table and in an issue.
- **Quantities** are the ones computed last. A table does not compute them; it says when there are none.
- **Index.** A series kind `index` and `drawing.generate_set {index_sheet}`. It is an ordinary sheet of two tables and
  a `key_plan` viewport, so it is edited as any other, on the first paper of the set that holds the whole list. Its
  content key holds the other sheets' rows, which is how it follows them. A key plan's frame is resolved by the
  plan view itself.
- **Marks.** `Sheet.marks`, replaced whole by `sheet.set {marks}`. They lie on the paper over the viewports, not in one:
  a cloud and a callout often cross a viewport's edge, and moving a viewport must not move a reviewer's cloud. A cloud
  without a text names the sheet's latest revision. The callouts of a detail's own parent (T-218 B) are unchanged.
  A mark is moved and edited but not resized, as a dimension is.
- **PNG.** `coypu_io_drawings/png.py` rasterises the paper scene the PDF and the SVG share, with Pillow, which the
  approved `pdf` and `gis` extras already install. The PDF's own renderer was not usable: reportlab draws no bitmap
  without a further package. An A0 sheet at 600 dpi stays within about 100 MB, because it is drawn in bands.
- **Solid fill.** A layer's `solid_fill: false` keeps its hatch lines; absent, the thin-solid rule holds.
- The two built-in styles have new labels, so their digests moved. A sheet keeps the style it embeds, and a style
  without the labels falls back to the English texts.
