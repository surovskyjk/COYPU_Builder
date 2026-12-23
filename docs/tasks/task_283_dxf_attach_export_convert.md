# T-283 — DXF both ways: attach a drawing, export the model, turn a line into a design (backend, client)

**Milestone:** Phase 4, exchange. **Depends on:** T-183 (base maps), T-219 (DXF sheets), T-221 B. **ADRs:** 0009, 0023, 0028.
**Estimate:** medium, M.

## Context

A DXF file can be imported as a base map and sheets are exported as DXF. What users ask for beyond that: the drawing as
an underlay on a sheet, the model itself as one DXF for another program without making sheets, and a line in a drawing
used as an alignment.

## Contract

1. **Attach.** The Import dialog and a drop of a `.dxf` file on the window open the same preview: the layers with their
   entity counts and colours (tick what to load), units, coordinate system and swap of axes, height mode, and a small plan
   picture with the project's designs over it, so a wrong place is seen before the import. An attached file can be
   refreshed when it changes on disk ("changed on disk" in the Layers row), re-pointed, moved by two picked point pairs
   (shift, turn, scale) and removed.
2. **Under a sheet.** A plan viewport may show attached drawings beneath the model: chosen layers, one grey or own
   colours, a line weight factor. They come into the PDF, SVG and DXF exports of the sheet (in the DXF on layers of their
   own).
3. **Export the model.** `export.model_dxf` (a job, File ▸ Export ▸ Model as DXF…): one file in true coordinates, 2D or
   3D, for a chosen range and variant: the alignments (lines, arcs, and transitions as polylines with a stated
   tolerance, with stationing texts), rails and track centre lines, corridor break lines and earthwork toes, structure
   outlines, junction points, objects as blocks with attributes (name, station, type), labels, and the terrain's
   contours or triangles when asked. Layers named by a small map the user can edit in the dialog, colours by layer. The
   report counts what was written and names what was not.
4. **A line as a design.** From a selected base-map polyline (3D view or plan): "Make a design from this line": lines and
   arcs are recognised (bulges kept, flattened arcs fitted within a tolerance), PIs and radii are made, a report gives the
   largest deviation; the result is an ordinary design, one undo step.
5. **Safety.** The present limits on size and entities hold for every new path; a broken file gives a message with a
   key.

## Deliverables

`coypu_io_gis/vector` and `coypu_io_drawings` (a model writer beside the sheet writer), a `features` module, the drafting
view's underlay, the client's dialogs, `docs/data-contracts/dxf-reading.md` and a new `dxf-model-export.md`, the file
format chapter (09) in both languages, tests.

## Acceptance criteria

1. The model export re-read with `ezdxf`: a design's line and arc ends within 1 mm, layers, a block per object with its
   station; two exports equal byte for byte.
2. The underlay in a composed sheet and its three exports; layers chosen are the only ones drawn.
3. The line-to-design rule on a drawn line–arc–line with bulge and with a flattened arc: radius within 0.1 %, deviation
   within the tolerance.
4. A capture `dxf_attach_1280`: the preview, the base map in the view, a sheet with the underlay, the export dialog.

## Out of scope

DWG; blocks turned into library items; editing the DXF.

## As built

- **Methods** (`messages_dxf.py`): `dxf.preview`, `dxf.files`, `dxf.placement`, `dxf.line_at`,
  `export.model_dxf_layers` (reads), `export.model_dxf` (a job) and `design.from_line` (a command). The handlers are in
  `coypu_server` `dxf_attach.py`, `dxf_model.py` and `dxf_lines.py`.
- **Attach.** The preview is a block of the Import dialog's settings page, `DxfPreview`; a drop opens the same dialog at
  that page. `DxfFiles` in the Layers panel asks for the state of the files on a new source list and when the window takes
  the focus. "Refresh from the file" is `import.run` with `reimport_of` and the source's own settings; "re-pointed" is the
  existing "Re-import…", which now keeps a drawing's own settings. A drawing declares no CRS, so the form starts with
  the project's.
- **The move** is the new setting `placement` of `ImportSettings`, applied after the CRS transform. "Move by points…" in
  the row's menu takes the two pairs (`DrawingMoveTool`), and one pair shifts only.
- **A project opened from its file** knows a drawing's name and not its folder, so its state is `unknown`: no word in the
  row, and the refresh and the move are disabled until a re-import names the file.
- **Under a sheet.** The viewport options `basemap_layers`, `basemap_colours` and `basemap_weight` join `basemap_records`.
  A drawing's records are now drawn on `basemap.dxf.<layer>` and not on `basemap`, with that layer's pen, and they are not
  in the legend. A filter that selects `basemap` selects them too.
- **The export** reads the members of the plan view, so both show the same things. Imported alignments have a layer of
  their own, and a 3D axis is one 3D polyline. The ground's layers are off until ticked. "Labels" are the names of
  the alignments and the objects; the place labels of another task can join them later. The command is **Model as
  DXF…** on the Drawings tab: there is no File ▸ Export menu.
- **A line as a design** is "Make a design from a line…" in the menu of the drawing's row in the Layers panel, then a
  click in the 3D view only: the Construct tab has no room for another button at 1280 px.
  Transitions are read as arcs, and the deviation says how well.
- **Limits.** The preview, the move and the export use the reader's limits, and every refusal of the reader now has a key.
- **Capture** `dxf_attach_1280`, with the synthetic drawing `attached_drawing.dxf` of `tools/write_import_samples.py`.

