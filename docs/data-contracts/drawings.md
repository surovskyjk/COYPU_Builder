# Drawings: the drawing model, `sheet/1` and `drawing_style/1` (T-215 A, ADR 0023)

The drawing model turns a sheet of a set into paper: its title block, its viewports (plan, profile, cross-section,
legend) and its labels, as primitives in millimetres. The code is `backend/packages/drafting/` (tier 3, pure: no I/O,
numpy its only third-party package) and `backend/packages/io-drawings/` (tier 4: the embedded fonts and the built-in
catalogue). The writers read the composed sheet and nothing else: the DXF writer is described in "DXF output"
below; the PDF and SVG writers are a later part.

## Units and frames

- **Paper** is in millimetres from the paper's bottom-left corner. Every paper primitive uses it.
- **Model** is in metres, in the view frame of its viewport. A viewport maps model to paper with
  `paper = c + (1000 / N) · R(θ) · (model − model_origin)`, where `c` is the centre of the frame rectangle, `N` the
  scale denominator, and `θ` the rotation (`coypu_drafting/transform.py`, `ViewTransform`). A metre at 1:1000 is one
  millimetre on paper.
- **Text** is sized by its cap height. `em = height · units_per_em / cap_height`; the width of a string is the sum
  of its advances at that em size. There is no kerning. The faces are Noto Sans (units per em 1000, cap height 714),
  embedded in `coypu_io_drawings/fonts/` with the OFL licence beside them.
- **Angles** are radians in the primitives, degrees in the definition files.

## The primitives (`coypu_drafting.model`, frozen, float64)

| Primitive | Fields | Notes |
|---|---|---|
| `Pen` | name, width_mm, colour `#rrggbb`, linetype, cap, join | a width of zero is refused |
| `Linetype` | name, dashes | a dash of zero is refused; a gap is negative |
| `Layer` | name, pen, protect, plot, max_n | the name is a lower-case identifier; `max_n` caps the model items drawn |
| `Path` | points (n × 2), closed, layer, pen, fill, status, key | points are read-only float64 |
| `Text` | text, anchor, height_mm, rotation_rad, justify, role, face, layer, key, label_anchor | justify is one of nine (`bl` … `tr`) |
| `Symbol` | name, at, scale, rotation_rad, layer, key | a symbol is a named shape of the style |
| `Image` | png, frame, layer | the bytes are a PNG; compared by identity |
| `ViewportFrame` | viewport_id, kind, rect, scale_n, vertical_n, model_origin, rotation_rad, space | `space` is `local` or `crs` |

A primitive names its layer; `ComposedSheet.layers` gives the layers in drawing order. Model items are sorted by
layer order, then by key, so the same inputs give the same output.

## The sheet record and the composed sheet

`Sheet` (contract A2) holds the sheet's number, title, template and style (by hash), field values, revision rows and
viewports. A `Viewport` has an id, a kind (validated against `VIEW_KINDS`), a rectangle on the paper, a scale, a
target (a world box, an alignment range, or none), an orientation and label overrides.

`compose_sheet(view, sheet, definitions, metrics)` (contract A10) returns a `ComposedSheet`: the paper size, the
layers, the pens, the linetypes, the paper items, one `ComposedViewport` per viewport (its frame, its model items and
their bounds), the unplaced labels, the issues and a SHA-256 `digest`. The digest is canonical: floats are rounded to
1e-6, and the insertion order of mappings does not change it.

Each viewport kind has a composer registered with `register_view(kind, composer)`. A kind without a composer is
drawn as its frame only and reported as `drawing.view_unavailable`. The legend registers itself for kind `legend`.

## Definitions

Two definition kinds use the language of ADR 0016 (`coypu/<kind>/<major>` schema ids, refusals as
`source:line:column: message`):

- `coypu/sheet/1`: the sheet template (paper, margins, frame, title-block cells, revision table, fields, slots, the
  drawing area).
- `coypu/drawing_style/1`: the drawing style (pens, linetypes, layers, text roles, hatches, symbols, statuses, number
  formats, label templates, dimension style).

Both are loaded by `coypu_drafting.definitions` (`load_sheet_template`, `load_drawing_style`) into frozen records. A
`DrawingDefinitions` store keys each one by the SHA-256 of its UTF-8 text, so a sheet refers to its template and style
by hash. The built-in files are in `coypu_drafting/catalogue/`; each opens with a comment that it is an example to
replace.

### `coypu/sheet/1` (example, abridged from `sheet_a1_landscape.yaml`)

```yaml
schema: coypu/sheet/1
name: "A1 landscape (example)"
paper: {size: A1, orientation: landscape}          # or {width_mm: 297, height_mm: 1189}
margins_mm: {left: 20, right: 10, top: 10, bottom: 10}
frame: {pen: frame}
title_block:
  cells:
    - {x_mm: 651, y_mm: 40, w_mm: 120, h_mm: 15, field: sheet.title, role: title, justify: ml}
revision_table:
  position: {x_mm: 669, y_mm: 75}
  columns:
    - {name: rev, width_mm: 12}
    - {name: date, width_mm: 25}
    - {name: description, width_mm: 100}
    - {name: by, width_mm: 25}
  row_height_mm: 7
  max_rows: 8
fields:
  sheet.title: {label: Title, source: derived}
  drawn_by: {label: Drawn, source: user, max_chars: 40}
slots:
  north_arrow: {x_mm: 30, y_mm: 540, size_mm: 15}
drawing_area: {x_mm: 20, y_mm: 145, w_mm: 811, h_mm: 439}
```

- A cell must lie inside the frame and must not overlap another cell.
- A field is `derived` (computed from the project, the set, the variant or the sheet) or `user` (typed on the sheet,
  with `max_chars`). A derived field that is named as user, or the reverse, is refused.
- The five built-in papers are A0 to A3 landscape and A4 portrait. A custom size is any width and height in mm.

### `coypu/drawing_style/1` (example, abridged from `drawing_style_neutral.yaml`)

```yaml
schema: coypu/drawing_style/1
name: "Neutral (English, example)"
pens:
  frame: {width_mm: 0.70, colour: "#000000"}
  thin: {width_mm: 0.13, colour: "#000000"}
linetypes:
  dashed: [4.0, -1.5]
layers:
  - {name: frame, pen: frame, protect: false, plot: true}
  - {name: context, pen: grey, protect: false, plot: true, max_n: 2000}
text_roles:
  title: {height_mm: 7.0, min_height_mm: 5.0, face: bold}
  label: {height_mm: 2.5, min_height_mm: 1.8, face: regular}
hatches:
  ground: {angle_deg: 45, spacing_mm: 1.5, cross: false, pen: grey}
symbols:
  mast:
    paths:
      - {points: [[0, 0], [0, 6]], closed: false}
    circles:
      - {centre: [0, 0], radius: 0.8}
number_formats:
  decimal_sign: "."
  chainage: {unit: km, decimals: 3, prefix: "km "}
  length_decimals: 2
labels:
  label.scale_mixed: "mixed scales"
  label.radius: "R = {radius:.0f}"
  label.chainage: "{station}"
  label.length: "L = {length}"
  legend.status.new: "New"
statuses:
  new: {colour: "#000000", width_factor: 1.0, linetype: null, marker: none, marker_spacing_mm: 0}
dimension:
  terminator: arrow
  terminator_size_mm: 2.0
  text_role: dimension
  extension_gap_mm: 1.0
  extension_over_mm: 1.0
```

- The Czech style (`drawing_style_neutral_cs.yaml`) has the same keys and layers, a decimal comma and Czech label
  texts: a chainage of 13 000 m reads `km 13,000`, and the date format is `%d.%m.%Y`.
- `date_format` allows only `%Y`, `%y`, `%m`, `%d`, `%%` and literal text. The dates are formatted by the package
  itself, not by the machine's `strftime`, so the same style gives the same text (and digest) everywhere. A
  directive such as `%B` or `%-d` is refused as `drawing_style.date_format`, naming it, at the value's position.
  A value that is not a valid ISO date (`YYYY-MM-DD`) is shown as it is.
- The style must declare the layers `frame`, `title_block`, `legend` and `annotation`, and the pens, linetypes, text
  roles and symbols that its layers and statuses name.
- Statuses (`new`, `existing`, `modified`, `to_be_removed`) each give a colour, a width factor, an optional linetype
  and an optional marker. The legend lists the statuses the sheet uses.

### Label templates

A label key is one of a fixed list (`LABEL_FIELDS` in `formats.py`): `label.scale_mixed`, `label.datum`,
`label.match_line`, `label.detail`, `label.radius`, `label.chainage`, `label.length`, and the `revision.*` and
`legend.*` keys. Each key allows named fields only: `{radius:.0f}` is a field with a format spec; `{{` and `}}` are
literal braces. A chainage takes no format spec (its decimals come from `number_formats`). Any other brace, an
unknown field or a bad key is a refusal.

### Refusals

Each refusal is a keyed sentence (ADR 0019) in `coypu_drafting/message_keys.py`:

| Key | When |
|---|---|
| `sheet.schema`, `drawing_style.schema` | the document does not match the schema |
| `sheet.paper` | a paper that is neither a known size nor a custom width and height |
| `sheet.cell_outside` | a title-block cell lies outside the frame |
| `sheet.overlap` | two title-block cells overlap |
| `sheet.field_unknown` | a cell names a field the sheet does not declare |
| `drawing_style.pen_unknown`, `drawing_style.linetype_unknown`, `drawing_style.layer_unknown`, `drawing_style.role_unknown` | a name is not declared |
| `drawing_style.status_missing` | a status the sheet uses has no entry |
| `drawing_style.label_key`, `drawing_style.label_field` | a label key or field is not allowed |
| `drawing_style.date_format` | a date format directive other than `%Y`, `%y`, `%m`, `%d` or `%%` |

The refusals of a file are `DrawingDefinitionError` (a `DefinitionError`) with the key, the message arguments, the
source and the line and column.

## Labels, hatches and regions

- **Labels** (`annotate/labels.py`, contract A11): a `LabelRequest` has a key, a viewport, a text, a role, an anchor and
  candidate offsets. `place_labels` takes the first candidate that lies inside the frame, overlaps no placed label and
  no protected segment (the obstacles). Overlap is the separating-axis test on the rotated boxes. A label that fits
  nowhere is reported as unplaced. A leader is drawn only when the request asks for one. Requests are placed in
  priority order, then by key, so the result is deterministic.
- **Hatches** (`hatch.py`, contract A12): `hatch_lines(polygon, hatch, scale)` gives parallel segments at the hatch's
  angle and spacing, phased through the paper origin. Holes follow the even-odd rule. A cross hatch adds the
  perpendicular family. A line that falls exactly on an edge or through a vertex follows one half-open rule in the
  hatch frame: a line on a polygon's lower edge (its minimum in that frame) is inside, and a line on its upper edge
  is outside. The composed sheet and the client's preview carry these lines. The writers (T-219) fill a hatch
  their own way, by a clip to the polygon or a DXF HATCH entity, where a line exactly on an edge is the renderer's.
- **Model regions** (`regions.py`, contract A13): a plan viewport is a `crs` region at offset zero. Every other
  viewport with model items is a `local` region, placed in one row 1 000 m east of the CRS bounds, 100 m apart, with
  its south edge level with the CRS south edge.

## DXF output (`coypu_io_drawings.dxf`, T-219 A)

`write_dxf(composed_sheets, model_regions, path, *, time=None, cancel=None, symbols=None, layout_names=None)` writes one
DXF release 2018 file (AC1032) and returns a `WriteReport(files, sheets, entities)`. The report's `files` are the target
first and then its images. The helpers live beside it: `report.py` (the report, `DrawingWriterUnavailable`) and
`_files.py` (the atomic write).

- **Header.** `$INSUNITS` = 6 (metres), `$MEASUREMENT` = 1, `$PSLTSCALE` = 1, `$LTSCALE` = 1. `$TDCREATE` and `$TDUPDATE`
  are `time` as a Julian date. `$FINGERPRINTGUID` and `$VERSIONGUID` are `uuid5` values of the sheets' digests, in braces.
  ezdxf stamps its own save time and random GUIDs at every write; the writer pins them, so equal input and `time` give
  equal bytes. `time=None` takes the current time, and then the bytes differ between writes.
- **Model space.** Each model path is an LWPOLYLINE in float64, at `point + region.offset` (metres). A path whose key was
  already written at the same offset is skipped, so a piece two viewports show is there once.
  - A filled path has its outline and one HATCH: a solid fill is a solid HATCH in the fill colour; a hatch is a HATCH
    with a user-defined pattern. Its spacing is `spacing_mm · N / 1000` metres (N is the first viewport that shows the
    item), and its angle is the hatch angle less the view's twist, so it reads at the hatch angle on paper.
  - A model image is written as `<stem>_<n>.png` beside the file (n counts the images from 1), and an IMAGE entity
    places it at its frame, offset by the region. The image definition holds the bare file name.
- **Paper space.** One layout per sheet, in sheet order. Its name is `layout_names[sheet_id]` (the sheet id when none is
  given), with characters that AutoCAD does not allow in a layout name replaced by `_`, and made unique case-insensitively
  (`(2)`, `(3)` …). The layout has the sheet's paper size, no margins and a plot scale of 1:1. Paper paths are
  LWPOLYLINEs; texts are TEXT entities in `COYPU_REGULAR` or `COYPU_BOLD` (the bundled faces, named by file name), with
  the cap height as the height, the rotation, and the justification as the alignment, aligned to the anchor; symbols are
  INSERTs of one BLOCK per symbol name, drawn in symbol millimetres.
- **Viewports.** A viewport with model items is a VIEWPORT entity on the non-plotting layer `coypu.viewports`, locked
  (zoom lock), with its centre and size from the frame, a view height of `frame height · N / 1000`, and a view twist of
  the frame rotation in degrees. Its view target is the origin. The view centre is stored in display coordinates, as
  AutoCAD stores it: `DCS = R(+twist) · (WCS − target)`, so it is `R(twist) · (model point + region offset)`, not the
  unrotated model point. A paper point is then `centre + (height / view height) · (R(twist) · (model) − view centre)`,
  which is the mapping ezdxf's `Viewport.get_transformation_matrix()` applies, and it equals the composer's
  `ViewTransform.to_paper`. Legend and schematic viewports have no VIEWPORT entity.
- **Layers and pens.** One layer per drawing layer, its name with each character outside `[A-Za-z0-9_.-]` replaced by
  `_`. Its colour is the pen's true colour, its lineweight the nearest standard DXF lineweight to the pen's width (never
  below 0.05 mm: 5, 13, 18, 25, 50, 70 … up to 211), and its line type the pen's. An item whose pen differs from its
  layer's carries its own colour, lineweight and line type. A line type is an LTYPE with its dashes in paper
  millimetres: `[sum of |dash|, dash …]`.
- **Files.** The file goes to a temporary file beside the target, and the targets are renamed only when every temporary
  file is complete (ADR 0010; the IFC export does the same). The token is checked every 1 000 entities and before each
  write, so a cancelled write raises `Cancelled` and leaves no target, temporary file or image. A failed write raises
  `drawing.cannot_write`.
- **Refusals** (keys in `coypu_io_drawings/message_keys.py`): `drawing.region_missing` (a viewport with model items has
  no region), `drawing.layer_unknown`, `drawing.layer_conflict`, `drawing.linetype_conflict`, `drawing.symbol_unknown`,
  `drawing.image_not_png`, `drawing.cannot_write`, and `drawing.pdf_unavailable` for the PDF writer.

## What is not here

- The chainage shown on a sheet is the server's function until the design package takes it (ADR 0023 §6); this page
  does not change it.
- The PDF and SVG writers, the sheet and drawing-set tables and the server commands are later parts of T-215 and
  T-219; this page describes the model they read and the DXF writer.
