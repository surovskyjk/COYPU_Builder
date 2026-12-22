# T-258 — Sheets to drawing standards: notes, a legend of what is shown, hatches by content, ISO sheet furniture and title block, and sheet editing in the app (backend, client)

**Milestone:** Phase 4, P4-9. **Depends on:** master after P4-8 (T-221 A, T-254).
**ADRs:** 0023 (drawings; amend §3 and §5 with this task's rules), 0019 (message keys), 0025 (output).
**Estimate:** large, L, 9–12 h.

## Context

An audit of the drawing sheets (2026-12-21) against the European drawing standards used in Czech practice
(EN ISO 5457 sheets and frames, EN ISO 7200 title blocks, EN ISO 5455 scales, ISO 128 lines and hatching,
EN ISO 3098 lettering, ISO 9431 sheet zones) found:

1. **No notes.** No view kind or slot holds free text (`coypu_drafting/model.py` `VIEW_KINDS`).
2. **The legend lists statuses and symbols only** (`coypu_drafting/legend.py`), never the line layers or the
   hatches shown; plan sheets get no legend; the cover sheet is a lone legend viewport (`sets.py`, the cover
   series), whose `ctx.earlier` is empty, so its legend is empty.
3. **Hatches only for cut and fill** (`views/cross_section.py earthworks()`, `views/profile.py _hatch()`).
   `layer_areas()` outlines the section's material areas without filling them; `ground` is defined and unused;
   patterns are single families of parallel lines.
4. **ISO 5457 furniture is missing:** centring marks, a grid-reference frame (zones), trimming marks, fold marks
   to A4, A4 landscape and the extended sizes (A3×3 and the like) as built-ins.
5. **The title block draws values without captions:** `FieldSpec.label` is parsed and never drawn
   (`titleblock.py`). EN ISO 7200's mandatory fields legal owner, document type and approver, and its language
   and revision fields, are missing; `sheet.revision` and `sheet.count` are defined and not placed; the drawing
   code (`sheet.code`, written by `server/drawing_sets.py`) appears in no template.
6. **Lettering and lines are off the series:** `fit_text` (`text.py`) shrinks text continuously, off the EN ISO
   3098 height series (1.8, 2.5, 3.5, 5, 7, 10, 14, 20 mm); the schema refuses a nominal 1.8 mm. Pen widths are
   not snapped to the ISO 128 series (0.13, 0.18, 0.25, 0.35, 0.5, 0.7, 1.0, 1.4, 2.0 mm). Dash patterns are fixed
   in paper mm and do not scale with the line width (ISO 128-20). Any integer scale is accepted without a word.
7. **Exports:** the PDF has no layers (no optional content groups) and ignores the layer's `plot` flag; every
   writer expands symbols from the built-in neutral library (`_paper.symbol_library`, `dxf._builtin_symbols`), not
   the sheet's style, so an imported style's symbols differ between the preview and the export.
8. **The plan's base map paints over the design:** the `basemap` layer comes after `track` and `corridor` in the
   style's layer order, and the PNG is opaque (white where no tile is held).
9. **Little of it is editable in the app.** Viewport options, title-block fields and revision rows are reachable
   through the protocol and MCP only (`viewport.set`, `sheet.set`).

## Deliverables

- `backend/packages/drafting/src/coypu_drafting/`: `model.py`, `definitions.py`, `titleblock.py`, `legend.py`,
  `compose.py`, `text.py`, `sets.py`, new `notes.py`, new `hatching.py`, new `annotate/sheet_furniture.py`,
  `views/cross_section.py`, `views/plan.py`, `views/profile.py`, the catalogue's templates and styles (both
  `drawing_style_neutral*.yaml`), new templates `sheet_a4_landscape.yaml`, `sheet_a3x3_landscape.yaml`.
- `backend/packages/io-drawings/src/coypu_io_drawings/` (PDF layers and plot flag; DXF, PDF and SVG symbols from the
  sheet's style).
- `backend/packages/server/src/coypu_server/drawing_views.py`, `drawing_sets.py` (as needed).
- `client/addons/coypu_sheets/`: a sheet properties dialog (title-block fields, revision rows), a viewport options
  panel (base map, context, legend, notes text, scale with the preferred-scale warning), a "Notes" viewport in
  "New viewport".
- Tests beside each; goldens only through `tools/make_golden.py`; `docs/manual/en/` and `docs/manual/cs/` sheet
  chapters; ADR 0023 amendment; this spec copied to `docs/tasks/task_258_sheets_standards_notes_legend_hatches.md`.

## Contract

1. **Notes.** A view kind `notes` holding `text` (UTF-8, up to 4000 characters, paragraphs split on blank lines,
   lists on lines starting `- ` or `1. `), wrapped to the viewport's width with the style's `note` text role.
   Templates gain an optional `slots.notes` rect inside the text space (ISO 9431: the band beside the title block);
   a drawing set's series may give `notes:` text with `{field}` substitutions. Overflow is reported, never clipped
   silently (`drawing.notes_overflow`, with the number of lines cut).
2. **A legend of what is shown.** A sheet annotator after all viewports collects, from every viewport's styled
   content: the layers drawn (one row each: a pen sample of its width, colour and linetype, and its label from the
   style's `labels` `legend.layer.<layer>` key, falling back to the layer name), the hatches drawn (a swatch), the
   symbols and the statuses (as today). Rows are in the style's layer order, de-duplicated, each once per sheet.
   Placed in `slots.legend` when the template has one, else in a legend viewport if the sheet has one. Plan,
   profile and cross-section sheets of the default set get a legend; the cover sheet's legend lists the entries of
   the whole set. A layer whose `legend: false` in the style is left out.
3. **Hatches by content.** A style map `hatch_by:` from a layer or a link or area code to a hatch name, applied in
   one `_hatched` step beside `_styled` to every closed path of that layer or code: section material areas
   (ballast, sub-ballast/formation layers, concrete slab, soil), structure parts in section and plan (deck, pier,
   abutment, wall, tunnel lining), platforms, and cut/fill as today. `HatchPattern` gains several line families per
   pattern (each angle, spacing, offset, dash), so material patterns can be drawn: concrete, reinforced concrete,
   gravel/ballast, soil (natural ground), fill, rock, water, and timber. The neutral styles define these with
   synthetic, generic values (the conventional look, not copied from a standard's figures). DXF writes each as a
   USER pattern with its families; PDF and SVG clip vector lines as today.
4. **ISO 5457 sheet furniture**, drawn by `annotate/sheet_furniture.py` from the template's new `furniture:` block
   (each item on or off): centring marks (0.7 mm, from the trimmed edge to 5 mm inside the frame, on all four
   sides); a grid-reference frame (zones of 50 mm with letters along the sides and numbers along the top and
   bottom, starting from the corner opposite the title block), trimming marks at the corners of the untrimmed sheet
   when `untrimmed: true`, and fold marks for folding to A4 (210 × 297 mm, the title block on top). The built-in
   templates have centring marks, the grid frame and fold marks on. New built-ins: A4 landscape and A3×3 landscape
   (420 × 891 mm).
5. **ISO 7200 title block.** Each title-block cell draws its caption (the field's `label`, in the style's
   `caption` text role, 1.8 mm, top-left of the cell) and its value. The built-in templates hold the mandatory
   fields (legal owner, identification number = the drawing code, title, approver, creator, document type, date of
   issue) and revision index, sheet number of count, language and scale. Field labels come from the style's labels
   (EN and CS styles), not the template. A missing mandatory value is a sheet issue `drawing.titleblock_missing`
   naming the field (the sheet still renders).
6. **Lettering and lines on the series.** Text heights are snapped down to the EN ISO 3098 series; `fit_text`
   steps down the series and, below 1.8 mm, abbreviates or reports `drawing.text_too_long` instead of shrinking
   further. The schema accepts 1.8 mm. Pen widths are snapped to the ISO 128 series on load (a width off the series
   is a definition warning naming the pen and the width used). Dash and gap lengths are multiples of the line width
   (ISO 128-20: dash 12 d, gap 3 d, dot ≤ 0.5 d, long dash 24 d), with the style able to give its own multiples. A
   viewport scale outside EN ISO 5455's series (1, 2, 5 × 10ⁿ) is a warning `drawing.scale_not_preferred`, never a
   refusal.
7. **Exports.** PDF: one optional content group per style layer (named by the layer's legend label), layers with
   `plot: false` hidden in print; the document title is the sheet's title and code. All writers take symbols from
   the sheet's style. The base map layer is first in the built-in layer orders, and its PNG transparent where no
   tile is held.
8. **Editing in the app.** In the Sheets page:
   - **Sheet properties…**: the title-block fields (each user field, with the derived ones shown read-only) and the
     revision rows (add, edit, remove), sent by `sheet.set`;
   - **Viewport options** for the selected viewport: scale (with the preferred-scale warning), base map on or off,
     context kinds, legend on or off, and a notes text editor for a notes viewport, sent by `viewport.set`;
   - **New viewport → Notes**.
   Every string through the message keys (ADR 0019), EN and CS.

## Acceptance criteria

1. A notes viewport with three paragraphs and a list renders wrapped, in PDF, DXF and SVG, with text as text;
   overflow reports the lines cut.
2. The default set's plan sheet carries a legend listing exactly the layers, hatches and symbols drawn on it (a
   test compares the legend's rows with the set of layers in the composed content); the cover sheet's legend is
   non-empty and lists the set's entries.
3. A double-track ballasted section sheet hatches ballast, formation layers and cut/fill with distinct patterns;
   a bridge sheet hatches the deck, piers and abutments; DXF holds HATCH entities with USER patterns of several
   families.
4. A1 and A4 landscape sheets show centring marks, the grid-reference letters and numbers and fold marks at the
   positions the contract gives (tests on the composed item coordinates, within 0.01 mm).
5. The title block shows captions and the ISO 7200 mandatory fields; a missing approver gives
   `drawing.titleblock_missing`; EN and CS styles give EN and CS captions.
6. No composed text height lies off the EN ISO 3098 series; a pen of 0.3 mm loads as 0.35 mm with a warning; a
   dashed 0.5 mm line has 6 mm dashes and 1.5 mm gaps; a 1:250 viewport gives `drawing.scale_not_preferred`.
7. A PDF export holds one optional content group per drawn layer and hides a `plot: false` layer in print; an
   imported style's symbol appears the same in the preview and in all three exports.
8. With `base_map: true`, the design is drawn over the map (z-order test) and areas without tiles stay
   transparent.
9. In the client, sheet properties and viewport options edit and persist (gdUnit tests through the mock backend);
   a capture of the Sheets page with a legend, notes and hatches (on screen 0).

## Verification

Targeted backend runs of the drafting, io-drawings and server drawing tests; the cross-cutting tests (common.md);
the client sheets tests; goldens regenerated only by `tools/make_golden.py`, with any change reported; a capture of
the `sheets` scenario with `COYPU_CAPTURE_SCREEN=0`.

## As built

- **Notes** (`notes.py`): the view kind `notes` (also in `coypu_document/sheet_rows.py`'s `VIEW_KINDS`) splits
  its text into paragraphs and list items (`- `, `1. `), wraps them to the viewport's width in the style's `note`
  role with hanging list lines, and reports `drawing.notes_overflow` (lines cut) and `drawing.notes_too_long`
  (over 4000 characters, cut there). A drawing set series' `notes:` text fills the template's `slots.notes`
  (`drawing.notes_no_slot` when the template has none); the default set gives its first plan series notes.
- **The legend** (`legend.py`) is a sheet annotator run after every viewport. It collects from each viewport's
  styled content the statuses, the layers drawn, the hatches and the symbols, in the style's order, leaving out
  a layer with `legend: false` (frame, title block, annotation, sheet marks, callouts, the legend itself) and a
  viewport with the option `legend: false`. The rows go to the sheet's legend viewport when it has one, else to
  `slots.legend`. A legend viewport with `scope: set` (the default set's cover) lists the whole set: the server
  (`drawing_context.py`, `drawing_views.py`, `drawing_export.py`) passes the set's merged entries, and the
  cover's cache key holds the other sheets' compositions. `ComposedSheet.legend` is the entries the sheet lists.
- **Hatches** (`hatching.py`, `hatch.py`, `model.py`): `HatchPattern.families` (angle, spacing, offset, shift,
  dashes; an old pattern is one family, two when crossed), and the style's `hatch_by` from a layer or a link or
  area code. The neutral styles define concrete, reinforced concrete, gravel, ballast, soil, rock, water and
  timber with synthetic values. The cross-section view draws the formation layer as its own area
  (`xsec.area.formation_layer`). The DXF writer writes a USER pattern with one definition line per family.
- **Sheet furniture** (`annotate/sheet_furniture.py`) from the template's `furniture:` block: centring marks,
  the 50 mm grid reference (numbers along the top and bottom, letters without I and O along the sides, both
  counted from the corner opposite the title block), trimming marks when `untrimmed: true`, and fold marks to
  210 × 297 mm. A sheet no larger than A4 has no fold marks. New built-ins: `a4_landscape`, `a3x3_landscape`.
- **Title block** (`titleblock.py`): each cell draws its caption (`field.<key>` from the style's labels, else
  the template's label) in the `caption` role, and a template field marked `required` without a value gives
  `drawing.titleblock_missing` with the field and its caption.
- **Series** (`model.py`, `definitions.py`, `text.py`): text heights snap down to 1.8–20 mm, `fit_text` steps
  down the series and drops the text with `drawing.text_too_long` below 1.8 mm; pens snap to 0.13–2.0 mm
  (`drawing_style.pen_width_snapped`; a tie takes the wider width, so 0.3 mm becomes 0.35 mm); a line type with
  `per_width: true` is given in multiples of the line width and is named for the width it is drawn at
  (`dashed-050`), so each width is its own DXF line type; `drawing.scale_not_preferred` warns off 1, 2 or 5 × 10ⁿ.
- **Exports**: the PDF writer marks each layer's runs as an optional content group named by its legend label,
  with its print state off for a `plot: false` layer, and titles the document with the sheet's code and title.
  `ComposedSheet.symbols` carries the shapes of the symbols placed, which the DXF (one block library per sheet),
  PDF and SVG writers and the client preview draw. In both neutral styles the base map comes right after
  `frame` and `title_block`, before every model layer (where T-259's `basemap.*` layers follow it), and
  `coypu_io_gis.imagery.basemap` writes an RGBA PNG whose pixels no held tile covers are transparent.
- **Client** (`coypu_sheets`): `SheetPropertiesDialog` (user fields editable, derived ones read-only, revision
  rows added, edited and removed, sent by `sheet.set`), `ViewportOptionsDialog` (the viewport picked in a list;
  scale with the preferred-scale warning, base map, context kinds, legend, notes text, sent by `viewport.set`)
  and **New viewport → Notes**, all three in one **Edit sheet ▾** menu on the Sheets page's toolbar, which three
  buttons would have pushed past the canvas at 1280 × 800. The shown sheet is composed again by the document
  revision the edit makes, as after a rename.
