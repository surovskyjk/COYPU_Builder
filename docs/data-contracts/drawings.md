# Drawings: the drawing model, `sheet/1` and `drawing_style/1` (T-215 A, ADR 0023)

The drawing model turns a sheet of a set into paper: its title block, its viewports (plan, profile, cross-section,
legend) and its labels, as primitives in millimetres. The code is `backend/packages/drafting/` (tier 3, pure: no I/O,
numpy its only third-party package) and `backend/packages/io-drawings/` (tier 4: the embedded fonts and the built-in
catalogue). The writers read the composed sheet and nothing else: the DXF writer is described in "DXF output",
the PDF writer in "PDF output" and the SVG writer in "SVG output", all below.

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
| `Path` | points (n × 2), closed, layer, pen, fill, status, key, holes | points are read-only float64; `holes` are the rings the fill leaves out (T-294) |
| `Text` | text, anchor, height_mm, rotation_rad, justify, role, face, layer, key, label_anchor | justify is one of nine (`bl` … `tr`) |
| `Symbol` | name, at, scale, rotation_rad, layer, key | a symbol is a named shape of the style |
| `Image` | png, frame, layer | the bytes are a PNG; compared by identity |
| `ViewportFrame` | viewport_id, kind, rect, scale_n, vertical_n, model_origin, rotation_rad, space | `space` is `local` or `crs` |

A primitive names its layer; `ComposedSheet.layers` gives the layers in drawing order. Model items are sorted by
layer order, then by key, so the same inputs give the same output.

## The sheet record and the composed sheet

`Sheet` (contract A2) holds the sheet's number, title, template and style (by hash), field values, revision rows and
viewports, and its marks (T-284, see Marks below). A `Viewport` has an id, a kind (validated against `VIEW_KINDS`), a rectangle on the paper, a scale, a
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
  label.arc: "R = {radius:.0f}, L = {length}"
  label.key_point: "{kind} {station}"
  key_point.ts: "TS"
  legend.status.new: "New"
statuses:
  new: {colour: "#000000", width_factor: 1.0, linetype: null, marker: none, marker_spacing_mm: 0}
dimension:
  terminator: arrow
  terminator_size_mm: 2.0
  text_role: dimension
  extension_gap_mm: 1.0
  extension_over_mm: 1.0
  decimals: 3
plan:
  corridor_codes: [top, formation, ballast_toe, ballast_shoulder]
  chainage: {major_m: 100, minor_m: 20, major_tick_mm: 4.0, minor_tick_mm: 2.0, key_point_tick_mm: 3.0}
cross_section:  # optional (T-253); the built-in styles leave it out and take this default
  table_codes: [track_axis, formation_edge, ditch_bottom, daylight]
```

- The Czech style (`drawing_style_neutral_cs.yaml`) has the same keys and layers, a decimal comma and Czech label
  texts: a chainage of 13 000 m reads `km 13,000`, and the date format is `%d.%m.%Y`.
- `date_format` allows only `%Y`, `%y`, `%m`, `%d`, `%%` and literal text. The dates are formatted by the package
  itself, not by the machine's `strftime`, so the same style gives the same text (and digest) everywhere. A
  directive such as `%B` or `%-d` is refused as `drawing_style.date_format`, naming it, at the value's position.
  A value that is not a valid ISO date (`YYYY-MM-DD`) is shown as it is.
- The style must declare the layers `frame`, `title_block`, `legend` and `annotation`, and the pens, linetypes, text
  roles and symbols that its layers and statuses name. The built-in styles also declare `annotation.dimension` and
  `annotation.match_line` (T-216 B); a style without them draws dimensions and match lines on `annotation`.
- `dimension.decimals` (0 to 6, default 3) are the decimals of a dimension's value, and `plan.chainage` sets the
  chainage ticks of a plan (T-216 B): the major and minor spacings in metres and the tick lengths in paper mm. Both
  are optional; the defaults are the values above.
- `profile.bands` sets the height of each band row of a profile in paper mm (T-217): `stations` 22, `horizontal`,
  `cant` and `gradient` 12, `ground`, `design` and `difference` 16 where the style does not say.
- A layer may say `solid_fill: false` (T-284): its solid hatches then keep their hatch lines however thin the figure is
  on the paper, where the thin-solid rule would fill them. Without the member the rule holds, so older styles are
  unchanged.
- Statuses (`new`, `existing`, `modified`, `to_be_removed`) each give a colour, a width factor, an optional linetype
  and an optional marker. The legend lists the statuses the sheet uses.
- `cross_section.table_codes` (T-253) names the points a cross-section's point table lists, in priority order: 1 to
  64 distinct names, each a section point code (lower case, digits and `_`, up to 32 characters) or `*`, which
  stands for every code the list does not name. `track_axis` and `ditch_bottom` name points that carry no code of
  their own (see the cross-section view). The default, in the reader and the schema, is `[track_axis,
  formation_edge, ditch_bottom, daylight]` (`DEFAULT_TABLE_CODES`), so the built-in style files are unchanged and
  keep their digests; `[daylight, formation_edge, "*"]` gives T-218 A's table, which lists every code.

### Label templates

A label key is one of a fixed list (`LABEL_FIELDS` in `formats.py`): `label.scale_mixed`, `label.datum` (`{datum}`),
`label.match_line` (`{station}`, `{sheet}`), `label.detail`, `label.radius`, `label.chainage`, `label.length`, the
annotation keys of T-216 B (`label.chainage_break` with `{back}` and `{ahead}`, `label.arc`, `label.transition` with
`{a}` and `{length}`, `label.key_point` with `{kind}` and `{station}`, `label.scale` with `{n}`,
`label.scale_value`, `label.scale_unit`, `label.dimension_radius`, `label.dimension_angle`, and the key-point kind
names `key_point.ts`, `sc`, `cs`, `st`, `tc`, `ct`, `cc`, `ss`, `tt`), the profile keys of T-217
(`label.vpi`, `label.vpi_plain`, `label.grade`, `label.structure`, `label.continued_to`, `label.continued_from`,
`label.height`, the `band.*` keys and `structure.bridge` and `structure.tunnel`), the keys of T-218 B
(`label.detail_title` with `{label}` and `{scale}`, `label.callout` with `{label}`, `label.callout_sheet` with
`{label}` and `{sheet}`, `label.schematic_junction` with `{name}` and `{station}`, `label.schematic_platform` with
`{name}`, `{from}` and `{to}`), and the `revision.*` and `legend.*` keys. A
style that lacks an annotation key uses its English text (`DEFAULT_LABELS`). Each key allows named fields only: `{radius:.0f}` is a field with a format spec; `{{` and `}}` are
literal braces. A chainage takes no format spec (its decimals come from `number_formats`). Any other brace, an
unknown field or a bad key is a refusal. A radius the format would round by more than 0.5 mm is written with up to
three decimals, whatever the format says: 303.75 is never shown as 304 (T-309).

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

- **Labels** (`annotate/labels.py`, contracts A11 and B8): a `LabelRequest` has a key, a viewport, a text, a role, an
  anchor and candidate offsets. `place_labels` takes the first candidate that lies inside the frame and overlaps
  nothing it must avoid: the labels and leaders placed before it, the sheet's obstacles, the protected paths of its
  own viewport and the frames of the other viewports (see "Plan annotation" below). Overlap is the separating-axis
  test on the rotated boxes, served by a grid of 10 mm cells. A label that fits nowhere is reported as unplaced. A
  leader is drawn only when the request asks for one. Requests are placed in priority order, then by key, so the
  result is deterministic; keys are unique on a sheet.
- **Labels and marks** (T-294): a label also avoids the lines of the sheet's clouds, callouts and leaders. Their
  texts are obstacles, as every text on the sheet is. A label with no candidate clear of the lines takes the place
  it has on the sheet without them, and the sheet lists `drawing.label_crosses_mark` with the label's `text` and its
  `viewport`: a mark never leaves a label unplaced.
- **Label overrides** (`apply_overrides`, T-221 B): a viewport's `label_overrides` map a label's key to an offset, a
  rotation or `hidden`.
  - A hidden label is neither placed nor counted as unplaced.
  - An offset runs from the label's anchor to the text's baseline start, the point the composed `Text` gives as
    its origin, whatever the label's own candidates justify. The rotation is the override's; an
    override without one keeps the rotation of the label's first own candidate.
  - An override wins: the overridden labels are placed first, each exactly where its override puts it, and the
    other labels avoid them.
  - One that overlaps what a label avoids (another overridden label, an obstacle, a protected path, another
    viewport's frame) stays where it is, and the sheet lists `drawing.label_override_overlaps` with the label's
    `text` and its `viewport`.
- **Hatches** (`hatch.py`, contract A12): `hatch_lines(polygon, hatch, scale)` gives parallel segments at the hatch's
  angle and spacing, phased through the paper origin. Holes follow the even-odd rule. A cross hatch adds the
  perpendicular family. A line that falls exactly on an edge or through a vertex follows one half-open rule in the
  hatch frame: a line on a polygon's lower edge (its minimum in that frame) is inside, and a line on its upper edge
  is outside. The composed sheet and the client's preview carry these lines. The writers (T-219) fill a hatch
  their own way, by a clip to the polygon or a DXF HATCH entity, where a line exactly on an edge is the renderer's.
- **Thin parts filled solid** (`hatching.py`, T-269): a closed path the style's `hatch_by` hatches whose thickness
  on paper is under the style's `solid_fill_below_mm` (0 to 20; 1.0 in both neutral styles; 0, no solid fill, where
  a style leaves it out) is filled solid in its pen's colour (its own pen, else its layer's) instead. Its thickness
  is the narrower side of the rectangle with its area and perimeter (a band's width, a square's side, a ring's
  wall), in model metres times 1000 over the viewport's scale. The legend lists each such layer as a solid (`LegendEntries.solids`):
  a swatch filled in the layer pen's colour, labelled with the layer's name.
- **Holes** (T-294): a cut-and-cover box, a headwall with its opening and the lining of a bored tunnel are each one
  `Path` with a hole, not two paths over each other. The composed sheet and the preview get the hatch lines of the
  ring; a solid fill goes to the preview as one ring whose hole is joined to its outline by a bridge of no width
  (`rings.keyhole`), and the PNG fills the same ring. The SVG and the PDF fill and clip by the even-odd rule, and
  the DXF hatch has the hole as a further boundary path. Every renderer strokes the outline and each hole.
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
  no region), `drawing.layer_unknown`, `drawing.layer_conflict`, `drawing.linetype_conflict`, `drawing.plan_symbol_unknown`,
  `drawing.image_not_png`, `drawing.cannot_write`, and `drawing.pdf_unavailable` for the PDF writer.

## PDF output (`coypu_io_drawings.pdf`, T-219 B)

`write_pdf(composed_sheets, path, *, metrics, time=None, compress=True, cancel=None)` writes one PDF document with one
page per sheet, in sheet order, and returns a `WriteReport(files, sheets, entities)`. It draws the shared paper scene of
`_paper.py`, which both the PDF and the SVG writer read, so they place every primitive alike. The writer uses reportlab
(the `pdf` extra, `uv sync --extra pdf`); without it the writer raises `drawing.pdf_unavailable`, and the other writers
still work.

- **Pages.** Each page has the sheet's paper size, and one user unit is one millimetre: the page is scaled by 72/25.4
  points per millimetre, so a PDF measurement in points divided by that factor is a paper millimetre.
- **Model clips.** Each viewport with model items is a rectangular clip at its frame, and its items are drawn inside
  `saveState`/`restoreState`, so a clip does not reach the next viewport or the paper items. Paper items are not
  clipped.
- **Hatches.** A hatch is a clip to its polygon, then its lines in one multi-subpath stroke, phased through the paper
  origin. A solid fill is a filled polygon.
- **Images.** A model image is drawn as a PNG under a transform: the corners `P0 = (x0, y0)`, `P1 = (x1, y0)` and
  `P2 = (x0, y1)` are mapped to paper, and the unit square is placed by `transform(P1 − P0, P2 − P0, P0)`.
- **Text.** Each text is set in the bundled face (`COYPU-NotoSans-Regular` or `COYPU-NotoSans-Bold`), embedded as a
  subset, at an em size of `height · units_per_em / cap_height` (not the cap height itself), with the composer's origin
  and the rotation. The width array and the ToUnicode map cover every character set.
- **Symbols.** `write_pdf` takes no symbols argument, so symbols are expanded from the built-in neutral library
  (`symbol_library()`), at `at + scale · R · p` in paper millimetres.
- **Line types.** A dashed line uses its linetype's dashes in paper millimetres (`|dash|` values). The stroke colour and
  width are the pen's. The `plot` flag of a layer is ignored by this writer.
- **Metadata.** Creator `COYPU Builder`; Title is the first sheet's id (a composed sheet has no title); Subject lists
  the sheet ids. With `time`, the dates are `time` and reportlab's invariant mode is on, so equal input and `time` give
  equal bytes. `compress` turns page compression on or off.
- **Files.** The file is written atomically (a temporary file, renamed only when complete). The token is checked every
  1 000 entities, so a cancelled write raises `Cancelled` and leaves no file. A failed write raises `drawing.cannot_write`.
- **Concurrency.** Writes are serialised by a process-wide lock, because reportlab keeps font state per process.

## SVG output (`coypu_io_drawings.svg`, T-219 B)

`write_svg(composed_sheets, path, *, metrics, cancel=None)` writes one SVG document per sheet and returns a
`WriteReport(files, sheets, entities)`. `sheet_paths(target, count)` gives the file of each sheet: `target` itself for
one sheet, otherwise `<stem>-<number><suffix>` beside it, numbered from 1, with characters that are not allowed in a file
name replaced by `_`.

- **Document.** UTF-8 with an XML declaration and LF line endings. The root is `<svg>` with `width` and `height` in
  millimetres (the paper size) and `viewBox="0 0 W H"`, so one user unit is one millimetre.
- **Coordinates.** Paper y grows downwards in SVG, so every point is written as `(x, H − y)`, with `H` the paper height.
  Numbers have four decimals, and negative zero is written as zero.
- **Defs.** One `clipPath` per viewport with model items (`id="vp-<key>"`), and one per hatch polygon
  (`id="hatch-<n>"`). A model image uses its own transform.
- **Layers.** One `<g id="layer-<name>" data-layer="<name>">` per drawing layer that is used, in the style's order.
  Within a layer, a run of items with the same viewport clip is wrapped in `<g clip-path="url(#vp-…)">`.
- **Paths.** Absolute `M`/`L` commands, closed with `Z` when closed. A closed path with a solid colour is filled with it;
  any other path has `fill="none"`. The stroke attributes are `stroke`, `stroke-width`, `stroke-linecap`,
  `stroke-linejoin` and `stroke-dasharray` (the linetype's `|dash|` values in millimetres).
- **Circles** are `<circle>` elements.
- **Text.** A `<text>` element at the composer's origin, with `font-family="Noto Sans, sans-serif"`,
  `font-size` as the em size (as for PDF), `font-weight` 400 (regular) or 700 (bold), `style="font-kerning:none"`,
  `xml:space="preserve"`, its fill colour, and `rotate(−degrees x y)` about its origin for a rotated text (the sign is
  negative because the y axis is flipped). The content is XML-escaped.
- **Images.** A model image is an `<image>` at `0 0 1 1` with `preserveAspectRatio="none"` and a `matrix(…)` transform
  for the corners, and its PNG as a `data:image/png;base64,…` href, so the file is self-contained.
- **Symbols** are expanded from the built-in neutral library, as for PDF.
- **Files.** Each file is written atomically. The token is checked as for PDF, so a cancelled write raises `Cancelled`
  and leaves no files. A failed write raises `drawing.cannot_write`.

## PNG output (`coypu_io_drawings.png`, T-284)

`write_png(composed_sheets, path, *, metrics, dpi, cancel=None, progress=None, workers=None)` writes one picture per sheet, named as the SVG names
its files, and returns a `WriteReport`. It draws the same paper scene as the PDF and the SVG. `dpi` is 150, 300 or
600; any other value is refused as `drawing.png_dpi`. A picture has the paper's size rounded to whole pixels, and its
resolution in its `pHYs` chunk, so a program that reads it places the sheet at its true size. Lines are smoothed by
drawing finer and averaging, band by band, so an A0 sheet at 600 dpi takes about 100 MB of memory. Pillow draws; it is
part of the `pdf` extra.

From three sheets on, the pictures are drawn in worker processes (`png_pool.py`, T-294): at most four, and at most the
machine's cores less two. The bytes and the order are the calling thread's. `progress` is told the number of sheets
done, which `drawing.export` reports as the steps of its `writing` phase. A cancel, a failure and the end each stop
every worker before the call returns, and a worker whose backend has died ends by itself. A sheet that no worker drew
is drawn by the calling thread.

## Sheet sets and sheets (T-215 B, ADR 0023 §1 to §3)

`coypu_document/sheet_rows.py` holds the rows (contract 14). A `sheet_set` row is `{name, fields}`. A `sheet` row is
`{sheet_set, position, number, title, template, style, fields, revisions, viewports, next_viewport}`. Its viewport ids
are `v1`, `v2`, ... from `next_viewport`, so an id is not reused within its sheet. The data is canonical JSON (sorted
keys, no NaN). A template and a style are definitions embedded by hash (ADR 0014 §4): a built-in one is embedded the
first time a sheet names it. A new row has the status `new`.

A variant copy copies both tables. `copy_sheet_row` remaps `sheet_set`, each target's `alignment_id` and each anchor's
`track_id` to the copy's designs with `copy_id(variant, id)`, as the structure tables do. A target whose design is gone
is kept, and the composition reports `drawing.target_missing`.

The commands are `sheet_set.create`, `sheet_set.set`, `sheet_set.delete`, `sheet.create`, `sheet.set`, `sheet.delete`,
`sheet.reorder`, `viewport.add`, `viewport.set`, `viewport.delete` and `drawing.import_definition`. The reads are
`sheet_set.list`, `sheet.get`, `drawing.templates` and `drawing.font`. `drawing.compose` is the job. Each method's
parameters are in `docs/protocol/messages.md`. Readings the implementation makes:

- A sheet's number defaults to one more than the set's largest. A taken number is refused with `sheet.number_taken`.
- Positions are contiguous from 0. An insert, a delete or a reorder renumbers the sheets whose position moves.
- `drawing.import_definition` stores a definition by the SHA-256 of its text, and refuses it with the loader's key, its
  line and its column. A `drawing_set/1` is checked by its loader (T-220).
- `viewport.set` takes null as unchanged. `clear_stage` and `clear_vertical` remove those members.

## The composed sheet on the wire (contract 16)

`drawing.compose` answers in paper millimetres as float32. Its paths are in the blob `points`, `count` rows each, and
its texts carry their origin from `text_origin`. Its images are blobs `image_<i>` with their paper quadrilateral. It
also gives the layers, the pens, the viewports, the unplaced labels and the issues. Dashed pens are cut into their
dashes, hatches become `hatch_lines` segments, and symbols become paths and texts. So the client draws only solid
lines, polygons, texts and images. A composition over 2 000 000 points is refused with `drawing.too_large`. The
colour and linetype of a row's status are applied by the views (T-216), not on this wire. The font is `drawing.font`'s
blob `font`. A viewport that names a design its variant does not hold (a target's alignment or an anchor's
track) is still composed; its issues carry `drawing.target_missing`, with the viewport and the id.

## The composition cache (contract 17)

A composition is cached by the sheet record's hash, the template and style hashes, the set layout digest, and the
content key. The content key is the SHA-256 of the variant's rows other than sheet sets and sheets, with their names,
the terrain revision, the context fingerprint, the imagery, and the corridor builds of the variant's designs (each
build's document revision, request and terrain revision: `corridor.build` changes no row, F195). The digest of those
rows is memoised per history position. So an edit on one sheet recomposes only that sheet, and an undo finds the
earlier answer again. The cache keeps 64 compositions, least recently used first. A newer request for a sheet cancels
the request in flight. `sheet_set.list` marks a sheet `stale` when no composition with its current key is cached.

## The plan view (T-216 A)

- **Frame** (`views/plan.py`, contract A2): the model frame is the project CRS (E, N) in metres. `north_up` is θ = 0,
  an `Angle` is θ = that angle, and `along_alignment` is θ = −atan2(ΔN, ΔE) of the chord from P(s_from) to P(s_to), so
  the range reads left to right. The model origin is the centre, in the rotated frame, of the centreline's bounding
  box. A range that does not fit its frame gives `drawing.viewport_overflow` with `fits_to`, the largest s_to that
  fits (bisection to 0.1 m); the content is still drawn, and the frame is not shrunk.
- **Pieces and keys** (`views/plan_layers.py`, contract A3): each track, corridor and junction line is cut at absolute
  multiples of 100 m. Piece k holds the vertices with station in [100k, 100(k+1)] and the first vertex beyond. A key
  is `<layer>:<lineage>:<code>:<100k in mm>`, so two viewports that share a piece share its key and its points, bit
  for bit. A viewport limits which pieces it shows; it never changes a piece's points.
- **Content by layer** (contract A4; each item carries its entity's `status`, `stage` and id): `track.axis` and
  `track.rail` (the rails at ±gauge/2 along the rolled left vector); `corridor.<code>` for the feature lines of each
  point code (the codes are the viewport's `corridor_codes`, default the style's `plan.corridor_codes`); `junction.rail.<role>`
  and `junction.bearer` (a closed rectangle of the bearer's length and width); `object` (a paper symbol at the
  object's position, rotated by its heading plus the frame's θ, or the convex hull of its outline when it has no
  symbol); `structure.<kind>`; `terrain.contour` and `terrain.contour_index` (every fifth level); `basemap`; and
  `context.<buildings|vegetation|water>`. A layer the style does not declare gives `drawing.layer_missing`.
- **Options** (`viewport.options`): `contour_interval_m` (0 or absent: no contours), `base_map`, `context` (a subset of
  the three context kinds) and `corridor_codes`. The contour grid is at least 0.5 mm of paper at the scale; a grid
  larger than 10^6 nodes is coarsened by doubling its step and gives `drawing.contours_coarsened`.
- **Sources beneath the design** (T-259): `base_map_sources` names imagery sources drawn as one image each at print
  resolution, in `basemap.cadastre` for an overlay and `basemap` otherwise. `basemap_records` names base-map sources
  whose records are drawn in `basemap.parcels`, `basemap.parcel_numbers` (paper texts in the `label` role) or, for an
  attached drawing (T-283), `basemap.dxf.<layer>`, a sheet layer for each of its layers with the pen of `basemap`.
  `basemap_layers` chooses the layers of each source (JSON text, `{"<source id>": ["<layer>"]}`; a source it does not
  name shows them all), `basemap_colours` is `grey` (the default) or `own`, and `basemap_weight` is a factor on the
  line width, 0.25 to 8. Both take comma-separated ids. A missing image gives `drawing.basemap_unavailable`, as a missing held
  base map does, and the attributions of the sources drawn are one paper text in the `attribution` role at the viewport's lower
  right corner.
- **Status conventions** (`status.py`, contract A6, applied to every view's model items): each status has a colour,
  a width factor, a line type and a marker, all given by the style's `statuses` (`drawing_style_neutral.yaml`).
  `existing` is grey at half the layer's width, never below the thinnest pen of the style. `new` and `modified` keep
  their own pen (black, the layer's width). `to_be_removed` is red at the layer's width in the `dashed` line type.
  Markers: `modified` gets a tick every 5 mm and `to_be_removed` a cross every 4 mm, along the path's paper length, the
  first at half the spacing; a path shorter than the spacing gets one at its middle. A marker's key is the path's key
  and its index. A path with no status is drawn as it is.
- **Filters** (`filters.py`, contract A5, for every view kind): `layer_selected` matches layer names by glob (an empty
  list selects all); `status_selected` keeps the statuses listed; `stage_selected` applies a `StageFilter`. `only` keeps
  the stage named; `up_to` keeps that stage and every earlier one in the variant's stage order; an entity with no stage
  passes `up_to` and fails `only`.
- **Messages** (`DrawingIssue` keys): `drawing.viewport_overflow`, `drawing.plan_symbol_unknown`, `drawing.layer_missing`,
  `drawing.contours_coarsened`, `drawing.basemap_capped`, `drawing.context_unknown`, and `drawing.view_unavailable`
  for a kind with no composer.
- **The server's snapshot** (`coypu_server/drawing_context.py`): every plan member is read from the session's caches.
  Tracks (their kernel alignments), built corridors (`project.corridors`), solved junctions and the stage order come
  from the variant. Objects come from the placement scene: each object's item, plan position, heading and mesh hull
  (convex, in plan). Structures come from `placed_on` and `layout_of`: the deck edges, the tunnel edges, the wall line
  and the hulls of piers and abutments, in the track's (station, offset). Culverts have no plan member and are left
  out. Terrain (for contours) is the session's terrain stack, awaited by the compose handler; the contour cell is the
  finest declared source resolution, or 2 m when no source declares one. Context outlines (buildings, vegetation,
  water) are the polygon features of the context tiles, awaited the same way. The base map is drawn only from imagery
  tiles the session already holds (nearest sampling, white where no tile covers); when none covers the plan it is
  not drawn and `drawing.basemap_unavailable` is reported. Nothing is fetched while composing, and the composition key
  includes the imagery tiles held, so a tile loaded later refreshes the base map.

## Plan annotation (T-216 B)

The plan composer adds its annotation to the viewport's paper items and label requests; the composer then places
every label of the sheet. Every geometry is the kernel's or the bands' (T-175), never read back from a drawn line.

- **Candidates** (`annotate/candidates.py`, contract B8): `point_candidates(anchor, gap)` gives the eight positions
  NE, NW, SE, SW, E, W, N, S, `gap` clear of the anchor. `line_candidates(path, at, side, gap, step)` gives positions
  parallel to the path at the arc length `at`, turned into (−90°, 90°] so the text reads from the left or from
  below, the preferred side first, then the other, then shifted by ±1, ±2 and ±3 steps. A request with `leader` and
  no free candidate tries 3, 6 and 9 mm from its anchor in the eight directions; its leader runs to the box's
  nearest corner and crosses no protected path and no box, and is drawn on `annotation` keyed `<label>:leader`.
- **What labels avoid** (`compose.py`): the title block's cells and texts, every symbol and text of the viewports,
  the north arrow and the scale bar, and the dimensions (the sheet's obstacles); the model paths on `protect` layers
  of their own viewport, mapped to paper, and its chainage, key-point and match-line ticks; the frames of the other
  viewports. The sheet annotators run before the placement, so their items are obstacles; they are drawn after the
  labels.
- **Chainage** (`annotate/chainage.py`, contract B9): every chainage goes through the design's breaks
  (`coypu_design.alignment.chainage.displayed_station`, D42). Major ticks every `plan.chainage.major_m` carry
  `label.chainage`; minor ticks every `minor_m` carry none. Their stations are those of `displayed_grid` whose
  displayed chainage is a multiple of the spacing, so km 13.100 is where the displayed chainage is 13 100 m. A tick
  crosses the axis at the kernel's point; its label reads along it, beyond its end and the running rails, on the
  left first, then the right (priority 10). A break has its own tick with `label.chainage_break`. Only the target
  track of an `AlignmentRange` viewport is chained; a `WorldBox` plan has none. Keys: `chainage:<viewport>:<mm>`.
- **Curve data** (`annotate/curves.py`, contract B10): from the bands' horizontal rows over the range. An arc gets
  `label.arc` and a clothoid `label.transition` (R and A are the rows' numbers); a transition with no A gets
  `label.length`. Each is laid along the axis at the middle of its part in the range, outside the curve first
  (priority 20). Each element boundary gets a key-point tick and `label.key_point`, its kind named by the style's
  `key_point.<kind>` text, read along the tick outside the curve first, with a leader (priority 30). Keys:
  `element:<viewport>:<mm>` and `key_point:<viewport>:<mm>`.
- **Runs of short elements** (T-253): consecutive key points closer along the alignment than the grouping threshold
  form a run. A run gets one label, `key_point_group:<viewport>:<mm of its first key point>` (priority 25, after the
  element labels beside it), instead of the labels of its key points and of the elements between them: their texts
  in station order, each key point's then its element's, joined by `; `. No value is lost. Each key point keeps its
  tick. A run of more than six texts gets as many labels as six texts each need, of about equal length, each for its
  own part of the run and with the key of that part's first station, the last part placed first (T-294).
  The label reads along the axis; its leader starts beyond the rails at the middle station of its part, outside the
  curve, and the label tries rows 4 mm apart there, then the same rows on the other side, where its leader starts
  beyond the other rail (a candidate's `leader_from`). The threshold comes from the label's height: across the
  axis a key-point label takes its cap height, the 0.5 mm placement allowance and the face's descender at that
  height, plus the 1 mm gap to its neighbour (5.03 mm for 2.5 mm labels), and a run starts below two such rooms:
  10.05 mm on paper, so 10.05 m at 1:1000 and 50.3 m at 1:5000.
- **Objects** (`annotate/objects.py`, contract B11): an object whose item's `drawing.label` is set is labelled at
  its position (priority 50, point candidates, leader). The template's fields are `{name}`, `{item}` and the
  object's parameters (`{height:.1f}`); another field gives `drawing.object_label_field` and no label.
- **North arrow and scale bar** (`annotate/sheet_marks.py`, contract B12): the arrow in the template's
  `north_arrow` slot turns by the first plan viewport's θ; every other plan viewport with another θ gets a 12 mm
  arrow in its top-right corner. The scale bar is for the first plan viewport's N, in the `scale_bar` slot: its
  length L is the largest of {1, 2, 5}·10ᵏ m with L·1000/N within the slot's width, in five segments (four for
  2·10ᵏ), filled alternately, with values at 0, L/2 and L and `label.scale` below.
- **Match lines** (`annotate/match_lines.py`, contract B13): a range end that another sheet of the set starts or
  ends at, on the same alignment within 1e-6 m, gets a line across the frame, perpendicular to the axis, on
  `annotation.match_line`, with `label.match_line` naming the other sheet's number (priority 5). An end with no
  neighbour gets none.
- **Dimensions** (`annotate/dimensions.py`, contract B14): the kinds are the names the sheet rows store,
  `linear_horizontal`, `linear_vertical`, `linear_aligned`, `radius`, `angle`, `offset` and `station`, one
  spelling each; any other name gives `drawing.dimension_unmeasurable`. Anchors resolve against the current
  document: a `TrackPoint` on its track's frames, a `WorldPoint` as itself (`plan_resolver`; `profile_point` and
  `section_point` serve the profile and section views).
  Values are model metres, written with `dimension.decimals`; a `text` override replaces the value, `<>` standing
  for it. The dimension line is `offset_mm` to the left of p1→p2, with extension lines, the style's terminator and
  the text above the line, or past its end with a short leader when it does not fit. Items are keyed
  `dim:<viewport>:<id>` on `annotation.dimension` and are obstacles for the labels. A lost anchor gives
  `drawing.dimension_anchor_lost {dimension}`, a kind that cannot be measured `drawing.dimension_unmeasurable
  {dimension}`; neither draws anything.
- **Pick** (`annotate/pick.py`, `drawing.pick`, contract B15): a paper point of a plan viewport maps to the model
  through the viewport's transform (display coordinates turned by θ, as a DXF twist, F156). With `snap`, the
  nearest key-point tick within `radius_mm` is taken, else the nearest vertex of a drawn model path, else the
  nearest point on one. A track axis within 20 mm of paper gives a track anchor on the nearest track, projected by
  the kernel; otherwise a world anchor. The handler reads the cached composition only, with the plan tracks it
  was composed from: a sheet whose current composition is not cached (never composed, or edited since) is refused
  with `E_NOT_FOUND` and `drawing.pick_not_composed`, and the client composes it first. A viewport that is not a
  plan is refused with `drawing.pick_kind`, an unknown one with `drawing.pick_viewport`.

## The profile view (T-217)

A `profile` viewport draws a design's longitudinal profile over its `AlignmentRange` (`views/profile.py`), with
the band rows under it (`views/bands.py`). `scale_n` is the horizontal scale Nh and `vertical_n` the vertical
one Nv.

- **Options** (`viewport.options`): `datum_m` (a number; absent or `auto` for the automatic datum), `bands` (the
  rows in order, a list or a comma-separated text; default `stations`, `horizontal`, `cant`, `gradient`, `ground`,
  `design`, `difference`), `ground` and `cut_fill` (default true), `grid` (`{major_m: 100, height_step_m: auto}`,
  or the scalar options `grid.major_m` and `grid.height_step_m`, since a sheet row's options hold scalars) and
  `header_mm` (default 40).
- **Layout**: a header column of `header_mm` at the left holds the band titles (`band.<row>.title`), the height
  scale (`label.height` at every height step) and `label.datum` with the name of the project's height system above it
  (T-309; after the datum of a cross-section). The rest is the profile area on top and the band
  rows below it, each row the style's height for it (`profile.bands` in the style, in paper mm). The viewport's
  frame, and so its model region, is the profile area alone; the header and the bands are paper items. Rows that
  leave less than 10 mm for the area are dropped with `drawing.profile_bands_dropped`.
- **Model frame**: `(s − s0, (H − H_datum) · Nh / Nv)` with `s0 = s_from`; the transform maps (0, 0) to the
  area's bottom-left corner and θ is 0. The automatic datum is the lowest design or ground height drawn, less
  2 m, rounded down to a whole metre (to 5 m when Nv ≥ 500). Heights above the area's top give
  `drawing.profile_overflow {height, top}` and are still drawn; a range wider than the area at Nh gives
  `drawing.viewport_overflow {fits_to}`.
- **Content by layer**, keyed `<layer>:<lineage>:<code>:<s_from in mm>:<s_to in mm>`: `profile.design` (the
  kernel's H(s) at the key stations, the vertical curves cut into chords of at most 1 mm sag in true height),
  `profile.ground` (the ground under the centreline every metre, broken where there is none),
  `profile.tangent` (the VPI polygon in the dashed line type, with a `vpi` marker at each VPI),
  `profile.structure` (a bridge's soffit with its ends from the soffit to the design height at s₀ and s₁; a
  tunnel's outline, its crown over the design line, in the dashed line type), `profile.cut` and `profile.fill`
  (the regions between ground and design, split at the crossings, linear between the 1 m samples, hatched `cut`
  and `fill`) and `profile.grid` (vertical lines at displayed chainage multiples of `major_m`, horizontal lines
  every height step; the automatic step is the smallest of 1, 2, 5, 10, 20, … m that keeps the lines 10 mm
  apart).
- **Annotation**: `label.vpi` (`{station}`, `{height}`, `{radius}`, `{tangent}`, `{ordinate}`) stands upright
  above the design line on a vertical leader (priority 10); its T and f come from the bands' curve row,
  `T = (s1 − s0) / 2` and `f = T² / (2R)`. A VPI with no curve gets `label.vpi_plain`. `label.grade` (`{grade}`
  in ‰, `{length}` of the grade's row) lies along each grade, turned with its exaggerated slope (priority 20);
  `label.structure` (`{kind}` from `structure.<kind>`, `{name}`, `{from}`, `{to}`) marks a structure (priority
  30). Chainage ticks stand on the area's bottom edge by the plan's rule; they are labelled only when the
  `stations` band is not drawn. Dimensions resolve a `TrackPoint` as (s, h or the design height) through
  `profile_point`; a vertical value is divided by Nh / Nv, so it is in true metres.
- **Bands**, from the rows `alignment.bands` sends (`coypu_design.alignment.bands`, T-175), every chainage
  through the design's breaks:
  - `stations`: the displayed chainage of every tick row (100 m multiples and element boundaries);
  - `horizontal`: the curvature diagram, its baseline at mid-height, a right curve 0.35 of the row height up and
    a left curve as far down, a transition a linear ramp between the levels of its ends; R and A written inside
    an element wide enough for them;
  - `cant`: the cant diagram scaled so the largest |D| in the range is 0.35 of the row height, a Bloss ramp
    following its shape, D written on each plateau;
  - `gradient`: one cell per grade (‰ above, its length below) and per vertical curve (`R = …`), separated at
    their bounds;
  - `ground`, `design`: the height at every tick; `difference`: design minus ground, signed, blank where there is
    no ground.

  Values at a tick are vertical texts whose cap-height middle lies on the tick's x. A text closer to the
  previous one of its row than its height (descender to cap height) plus 0.5 mm, or longer than its row, is left
  out and reported in `unplaced` as `band:<row>:<station in mm>`; an R, A, D or gradient text that does not fit
  its element is reported keyed by the element's start. So no two band texts overlap.
- **Across sheets**: a profile draws `[s_from, s_to]` only. A profile of the set on the same alignment that ends
  at `s_from` or starts at `s_to` (within 1e-6 m) puts `label.continued_from` or `label.continued_to`
  (`{sheet}`, its number) inside that end of the area. Each sheet keeps its own datum and labels it.
- **The server's snapshot** (`drawing_context.py`): the profile members read the same tracks as the plan:
  `profile_track` (the kernel alignment), `profile_bands` (`compute_bands` over the range with the terrain stack's
  bare-ground heights), `profile_ground` (those heights under the centreline) and `profile_structures` (the
  bridges' soffits and the tunnels' crowns from `placed_on` and `layout_of`). The compose handler awaits the
  terrain for a sheet with a plan or a profile viewport.
- **Messages**: `drawing.profile_target` (the target is not an alignment range of a design the variant holds),
  `drawing.profile_overflow`, `drawing.profile_bands_dropped`, `drawing.viewport_overflow` and
  `drawing.layer_missing`.

## The cross-section view (T-218 A)

`views/cross_section.py` draws sections of one track in a grid of cells, all at one transform, so a DXF viewport
measures every section at true scale.

- **Stations** (contract A1): a `Stations` target gives its stations. An `AlignmentRange` gives those of
  `displayed_grid` at the option `spacing_m` (default 20 m): the range's ends, and every station whose displayed
  chainage is a multiple of the spacing. `extra_stations` adds stations. `include` adds the ends of every structure
  on the track (`structure_ends`) and the bounds of every region (`region_changes`) within the range. The stations
  are sorted and merged within 0.5 m; in a cluster a named station (the target's, `extra_stations` or `include`)
  is kept before a grid station, so a bridge's end is drawn at its exact station. A station off the track or in no
  region gives `drawing.section_missing {station}`, and a track with no sections `drawing.sections_unavailable
  {name}`, naming the design (T-263).
- **Sections**: read from the track's sweep cache by station (a cached section within 1e-9 m; where two regions
  meet, the next one's, as `corridor.section` takes it). A station the cache does not hold is evaluated on the
  corridor design as `corridor.section` evaluates it, all of them in one batch on the composer's worker thread.
  On a bridge's deck, where the bridge removes the earthworks, a section is drawn as `corridor.section` draws it
  there (T-269, `cross_section.on_deck`): its track bed alone, the ballast's toes on the deck's top (the rail
  less `formation_depth_m`), and no formation, sub-ballast or earthworks path. The sweep and its volumes keep
  the section as built.
- **The grid** (contract A2): the cells fill the frame in station order, down each column from the top, the columns
  left to right. An automatic cell is as wide as the window `side_m` at the scale: by default the sections' extents
  left and right of the axis plus 2 m each side, over every station of the viewport. It is as tall as the largest
  height range plus 3 m, plus the point table and an 8 mm title. Both sizes are rounded up to 5 mm. The stations
  that do not fit give `drawing.sections_overflow {first_station, count}`.
- **One transform** (contract A3): the frame is `local`, its model origin (0, 0) at the frame's centre, θ = 0
  whatever the viewport's orientation. A section is seen looking towards increasing station: a point at offset y
  (left positive) and height H is drawn at `origin + (−y, H − datum)`. `origin` is the model point of the cell's
  axis at its datum, its paper offset times N / 1000. The datum is the cell's lowest height (its points and its
  ground within the window) minus 1 m, rounded down to a whole metre, labelled with `label.datum` (`{datum}`).
- **Content** (contract A4), each model path keyed `<layer>:<lineage>:<station in mm>:<part>`: `xsec.ground` (broken
  where a sample has no ground); `xsec.link.<code>` (fallback `xsec.link`) for every link, the daylight slopes
  included; `xsec.axis`, the axis and a marker at the design height; `xsec.point`, a tick at each coded point;
  `xsec.datum`, the datum line. Every item is clipped to the window, so no cell draws into its neighbour. The links,
  ticks and layer areas carry the track's status and stage. Paper texts: the title `label.xsec_title` (`{station}` as
  the displayed chainage, `{section}` the section's title, `{region}` its number from 1). A structure section (flag
  32) gets `label.xsec_structure` (`{kind}`, `{name}`, of the structure whose cleared range holds it) and no
  earthworks; a section with no ground (flag 1) gets `label.xsec_no_ground`.
- **Point table** (contract A5; T-253): two rows under the section, `band.offset.title` and `band.height.title`,
  with vertical texts at the x of each point the style's `cross_section.table_codes` names, in the style's length
  and height formats. They are placed in the list's order, a code's points by index; `*` takes every code the list
  does not name, at its place, by growing |y|. Two names need no code of their own: `track_axis` is the
  alignment's axis (offset 0) and each bound target's axis (`CrossSection.targets`), at the centre of its track
  plane, and `ditch_bottom` is the middle of each side's ditch bottom (the ends of its `ditch` links at their
  lowest height), at that height. A named point whose texts read the same as a point listed before it gives no
  entry, so a cess edge on its formation edge is listed once; a point `*` takes is always its own entry. A coded
  point the list does not name keeps its `xsec.point` tick, has no entry and is not reported. A point whose texts
  would overlap a row title or a point placed before it, or leave the cell, is left out and reported in
  `unplaced` as `xsec:<station in mm>:<code>`. Text keys are `xsec:<station in mm>:<point index>:offset|height`; a
  track axis's index follows the section's points, and a ditch bottom's is its first point's.
- **Areas** (contract A5, option `areas`, default true): the cut and fill between the ground and the earthworks'
  top surface (`earthwork_datum`: the formation's upper envelope between the daylight starts and the daylight
  paths). Each lobe is split at the exact crossings, over the same pieces the engine integrates, so the polygons
  on `xsec.cut` and `xsec.fill` (hatches `cut` and `fill`) have the section's `cut_area` and `fill_area`;
  `label.xsec_areas` (`{cut}`, `{fill}`) gives them. Each of the section's `areas` (T-211 A) is outlined on
  `xsec.area.<code>` (fallback `xsec.area`) and labelled `label.xsec_layer_area` (`{code}`, `{area}` as
  `polygon_areas` gives it) through the placer (priority 40, leader).
- **Dimensions** (contract A6): a dimension is drawn in the cell of its first track anchor's station. Its anchors
  resolve `TrackPoint(s, y, h)` in that cell through `section_point` and T-216 B's engine. An anchor at another
  station or on another track gives `drawing.dimension_anchor_lost`. `radius`, `offset` and `station` read the
  plan and give `drawing.dimension_unmeasurable` here.
- **Options** (`viewport.options`; on the wire an option is a number, text or a boolean, so a list is
  comma-separated text such as `"190,100"`): `spacing_m`, `extra_stations`, `include`, `cell_mm` and `side_m` (two
  numbers, else automatic), `point_table` and `areas` (booleans, default true).
- **The server's snapshot** (`section_tracks_of`): for each design a cross-section viewport (or a section detail)
  names, its corridor design on the bare ground of the terrain stack, its shown structures (kind, name, range,
  cleared range, the outline the sections draw and, for a bridge, its deck's top by station), and the sections of its sweep when the sweep is current (`coypu_server.sections.current`). A
  cold or stale sweep gives none, and the composer evaluates its stations. The compose handler awaits the terrain
  for a sheet with a cross-section viewport.
- **Another variant's sheet** (T-218 B contract 10): `sections.corridor_design` reads the bound alignments and the
  structures' clearances of the design's own variant, and `sections.current` takes the sheet's variant, so a
  section sheet of a variant that is not active is drawn with that variant's clearances and sweep, and its
  composition is cached as the active variant's is.

## The detail view and callouts (T-218 B)

`views/detail.py` draws a plan or a cross-section at a larger scale, with the plan's or the cross-section's
composer at its own scale; `views/callouts.py` marks it on its parent.

- **Options** (`viewport.options`): `base` (`plan` or `cross_section`; by default `plan` for a `world_box` target
  and `cross_section` for `stations`), `label` (such as `A`; the viewport id by default) and `parent`, the viewport
  it is called out on: on the wire the text `<sheet id>/<viewport id>` (an option is a scalar), in the domain also
  a mapping `{sheet_id, viewport_id}`.
- **Target**: a `world_box` for a plan detail, `stations` with one station for a section detail. A second station
  is left out, and a target that does not fit its base is reported, both as `drawing.detail_target {base}`; an
  unknown base is drawn as a plan with `drawing.detail_base_unknown {base}`.
- **Content**: the plan's or the cross-section's, keyed as they key it. A plan piece's tolerances never depend on
  the scale (T-216 A contract 3), so a piece both viewports draw has the same key and points, and the DXF writes it
  once. A layer whose `max_n` hides it on the parent appears at the detail's scale: the built-in styles hide the
  bearers (`junction.bearer`, `max_n` 500) and the rails (`track.rail`, 4000).
- **Title**: `label.detail_title` (`{label}`, `{scale}` the N of 1:N) above the frame, keyed
  `detail_title:<viewport id>`.
- **The set's details**: `SetLayout.details` lists each detail viewport with a parent (`DetailInfo`: its parent
  sheet and viewport, its own sheet id and number, viewport, label, base, target and scale), and
  `layout_digest` covers them, so a parent recomposes when its details change.
- **Callouts** (a sheet annotator, on `annotation.callout`): on a parent with the plan's frame, a plan detail's
  box is its target's four corners through the parent's transform, clipped to the parent's frame, drawn as a
  polyline back to its first corner (key `callout:<parent viewport>:<detail sheet>:<detail viewport>`); a section
  detail is a cut line across its track at its station, 10 mm each side of the axis, with a filled arrow at each
  end pointing towards increasing station (keys `…:arrow:0` and `…:arrow:1`). The text is `label.callout`
  (`{label}`), or `label.callout_sheet` (`{label}`, `{sheet}` the detail's sheet number) when the detail is on
  another sheet, keyed `callout_label:<parent viewport>:<detail viewport>`. A parent without the plan's frame
  gives `drawing.callout_unavailable {label, kind}`; a callout off its parent's frame, or on a track the sheet's
  variant lacks, gives `drawing.callout_outside {label}`.
- **The server** treats a plan detail as a plan and a section detail as a cross-section when it decides what a
  sheet reads (the terrain, the corridors).

## The track schematic (T-218 B)

`views/schematic.py` draws the derived network of one mode (ADR 0020 §4) in paper millimetres, not to scale;
`schematic_layout.py` lays it out, pure and deterministic.

- **Target and options**: `none`. `mode` (default `heavy_rail`), `reference` (a design id; by default the longest
  track, ties by lineage then id), `min_gap_mm` (12), `lane_mm` (10) and `show`, a subset of `junctions`,
  `platforms` and `track_names` (comma-separated text; all three by default). Buffer stops are always drawn.
- **Abscissa**: each node's plan position projected on the reference (`coypu_kernel.lrs.project_xy`); a node beyond
  an end of the reference is carried on along that end's tangent. Abscissas within 1e-6 m share one x.
- **x**: for the distinct abscissas `u_0 < … < u_m` over a usable width W (the frame less 5 mm each side and the
  widest track name), `x_i = max(k·(u_i − u_0), x_{i−1} + g)` with `k = min_j (W − (m − j)·g) / (u_j − u_0)`: the
  proportional x with the minimum gap g kept by a forward pass, at the one scale that ends exactly at W. When
  `m·g > W` the gaps shrink evenly to `W / m` and `drawing.schematic_crowded {gap_mm, min_gap_mm}` is reported.
- **Lanes**: the reference is lane 0, up is its left. The other tracks are taken by first abscissa, then lineage,
  then id. A track's parent is the first track already in a lane that shares a node with it, its nodes taken in
  abscissa order. It takes the nearest lane on the side it leaves its parent (its middle's offset from the parent,
  turned by the parent's sense along the reference) that no track uses over an overlapping x range; a track that
  continues its parent through a `connection` node tries the parent's lane first. Lanes that do not fit the
  frame's height are drawn closer together.
- **Connectors**: a track of one link whose ends are both `turnout`, `crossing` or `slip` nodes (a crossover's
  leg) takes no lane; it is one diagonal between the lanes of the tracks through its two nodes.
- **Drawing**: one polyline per link on `schematic.track` (key `schematic.track:<link id>`), horizontal in its
  lane between its end nodes' x. Where a track leaves another's lane at a turnout, crossing or slip node, its line
  starts on that lane and reaches its own lane over half of the gap in effect. Symbols on `schematic.symbol`
  (key `schematic.node:<node id>`): `schematic.turnout` (turned towards its diverging track),
  `schematic.crossing` (a crossing or a slip) and `schematic.buffer_stop` (facing its track), each scaled down to
  fit 0.8 of a gap and of a lane. Platforms (the variant's `platform@` objects, T-197) are rectangles on
  `schematic.platform` beside their track's lane, on their side, over their station range's x.
- **Labels**, through the placer: `label.schematic_junction` (`{name}` the junction's number in x order from 1,
  `{station}` the displayed chainage of its station on its main track), `label.schematic_platform` (`{name}`,
  `{from}`, `{to}` as displayed chainages) beside the rectangle, and each laned track's name at its left end.
- **Issues**: `drawing.schematic_unavailable {mode}` when there is no network of the mode,
  `drawing.schematic_reference_unknown {id}` when `reference` names no track of it (the default is used), and the
  crowding issue above.
- **The server** (`schematic_networks_of`): the network is `network.get`'s, derived on the active variant, so a
  sheet of another variant reports `drawing.schematic_unavailable`. The platforms are read from the sheet's
  variant.

## Tables (T-284)

`views/table.py` draws a viewport of the kind `table`: rows of `coypu_drafting.tables`, ruled, with a heading and column
heads. The options are `source`, `columns` (names split by commas, in the order drawn; empty takes the source's own),
`title` (the heading; empty takes the style's `table.title.<source>`) and `wbs_level` (for `quantities`; 0 or absent
keeps every level).

| `source` | Columns | Target |
|---|---|---|
| `alignment_elements` | `number`, `element`, `station_from`, `station_to`, `length`, `radius`, `hand`, `cant`, `parameter`, `easting`, `northing` | `alignment_range` |
| `key_points` | `number`, `point`, `station`, `easting`, `northing`, `height` | `alignment_range` |
| `profile_points` | `number`, `station`, `height`, `grade`, `radius`, `tangent`, `ordinate` | `alignment_range` |
| `junctions` | `number`, `name`, `type`, `track`, `station`, `angle`, `hand` | a range, or `none` for the variant's |
| `structures` | `number`, `name`, `type`, `track`, `station_from`, `station_to`, `length` | a range, or `none` |
| `objects` | `number`, `name`, `type`, `track`, `station`, `offset` | a range, or `none` |
| `quantities` | `wbs`, `item`, `quantity`, `unit` | `none` |
| `cadastre_parcels` | `number`, `zone`, `parcel`, `area` | `none` |
| `project_data` | `item`, `value` | `none` |
| `sheets` | `code`, `title`, `scale`, `paper`, `revision`, `date` | `none` |

- **Values.** The elements are listed whole where the range touches them. A station is the displayed chainage, written
  to the millimetre. The quantities are those `quantities.compute` holds; a table never computes them, and says so
  when there are none.
- **Rows that do not fit** run on in a second block beside the first, with the heads repeated, where the viewport is
  wide enough. The rows left out are counted in the table's last line and by `drawing.table_overflow {count}`.
- A table wider than its viewport narrows its text columns and cuts their texts with an ellipsis
  (`drawing.table_cut`). An unknown source or column, a target that does not suit the source, and an empty table are
  issues too: `drawing.table_source`, `drawing.table_column`, `drawing.table_target` and `drawing.table_empty`.

## The key plan (T-284)

`views/key_plan.py` draws a viewport of the kind `key_plan`: the variant's tracks, north up, and on them the frame of
every plan viewport of the set, named by its sheet's number. A frame comes from the plan view's own resolver, so it is
what that sheet shows. Frames that coincide are drawn once with all their numbers. The scale is the largest preferred
scale at which every frame fits. A key plan and a table draw their own thin rules and take no viewport frame. A sheet
with a key plan, or with a table of the `sheets`, has the set's other sheets in its content key, so renaming, adding
or moving a sheet composes it anew.

## Marks (T-284)

A sheet's `marks` are what a drafter sets on the paper itself, over the viewports, in paper millimetres. `sheet.set
{marks}` replaces them all in one step of the history (null leaves them), and a sheet without marks stores no member.

```json
{"id": "m1", "kind": "callout", "at": [174.0, 448.0], "rect": [60.0, 380.0, 100.0, 60.0], "point": null, "text": "A",
 "shape": "circle", "target_sheet": "<sheet id>", "target_viewport": "v2"}
```

- `cloud`: arcs around `rect`, and at `at` a triangle with the revision `text` names, or the sheet's latest when it is
  empty. A text that is no revision of the sheet, or none to name, is `drawing.mark_revision`.
- `callout`: `rect`, or the circle around it, a leader and `mark.callout` (`{label} / {sheet}`), or the label alone for a
  target on the same sheet. The label is `text`, else the target detail's own, else the target viewport's number. A
  target the set no longer holds is drawn as `?` and reported as `drawing.callout_target_missing`. This callout is a
  mark of the sheet; the callouts of T-218 B are drawn by the composer from the details' own parents.
- `note`: the lines of `text` at `at`, with a leader and an arrow head at `point`.

The items are keyed `mark:<id>:<part>`, the part one of `outline`, `triangle`, `revision`, `leader`, `text` and `arrow`.
Copying a sheet or its variant takes the marks along and maps `target_sheet` to the copy.

## Drawing sets (T-220, ADR 0023 §2)

A `coypu/drawing_set/1` file (`coypu_drafting/sets.py`, example `catalogue/drawing_set_default.yaml`, the built-in
`default`) lays out a set: `name`, `style`, `numbering {prefix, start, digits}` and `sheets`, a list of series. Each
series has `kind`, `template` and `title`, a template over `{set}`, `{from}`, `{to}`, `{stage}`, `{label}` and `{n}`
(no format specs). The members by kind:

- `cover`: none. One sheet with one legend viewport over the drawing area.
- `index` (T-284): none. One sheet with the table of the set's sheets on the left, and the project data over a key plan
  on the right. Its template is its own, or the first one of the set that holds the whole list.
- `plan`: `scale` (required), `overlap_m` (0), `extend_m` (0), `orientation` (`along_alignment`, `north_up` or an
  angle in degrees), `layers`, `statuses`, `options` and `per_stage` (false).
- `profile`: `scale`, `vertical_scale` (both required), `bands` (all seven rows) and `options`.
- `cross_sections`: `scale`, `spacing_m` (both required), `include` (`structure_ends`, `region_changes`) and
  `options`.
- `detail`: `scale`, `at` (`platforms` or `junctions`; both required), `base` (`plan`) and `margin_m` (10).
- `schematic`: `options`. One sheet.

A refusal is `<file>:<line>:<column>: <message>` with a `drawing_set.*` key: `schema` (the top level), `kind`,
`member_missing`, `member_unknown` (a member of another kind), `member_value` and `title_field`.

`plan_set(view, definition, alignment_id, s_from, s_to, definitions, metrics) -> SetPlan` is pure and deterministic.

- **Plan strips** cover `[s_from − extend_m, s_to + extend_m]` cut to the alignment, and abut: each starts where the
  last ended. Each is the longest strip, found by bisection to 1 m, whose centreline and corridor band (the widest
  daylight offset of the design's sections in the strip, plus 10 m, each side) fit the drawing area in the plan
  view's own frame, with `overlap_m` at the paper scale left free at each end. A strip that cannot hold 1 m reports
  `drawing.strip_too_small {station, scale}` and is 1 m long.
- **Stage plans**: `per_stage` repeats the strips once per stage, in stage order, each viewport filtered
  `StageFilter(stage, "up_to")`; `{stage}` is the stage's name.
- **Profiles** abut over `[s_from, s_to]`, each as long as the profile area's width at the scale.
- **Cross-sections**: the stations the cross-section view takes for the range (`viewport_stations`: the multiples
  of `spacing_m`, and the `include` stations), merged as the view merges them. One cell size (`cell_mm`) and one
  window (`side_m`) are fixed for the whole series, and the sheets are filled in station order. A station with no
  section reports `drawing.section_missing`, a design with no corridor `drawing.sections_unavailable`.
- **Details**: the platforms (their station range on the track, their outline and position) or the junctions are
  clustered when their boxes are closer than 50 m. Each cluster is one detail sheet, `north_up`, its box the
  cluster's bounds plus `margin_m`. A box larger than the drawing area at the series scale takes the next smaller
  preferred scale (EN ISO 5455) at which it fits, reported `drawing.detail_rescaled {label, wanted, scale}` (T-263);
  only a box too large at every scale up to 1:1000000 is cut to it at the series scale and reported `drawing.detail_too_large {label, scale}`.
  Labels are A, B, … in station order. With a plan series, the detail's
  `parent` is the plan strip holding its centre, and the plan draws its callout.
- **Numbering**: sheets are numbered `start`, `start + 1`, … in series order; `{n}` and the sheet's field
  `sheet.code` are the number formatted `prefix` + zero-padded to `digits`. `{from}` and `{to}` are displayed
  chainages (chainage breaks and the style's number format). A sheet code is unique in its variant (T-263): when
  another set of the variant already holds codes with the prefix, the new set starts after the highest of them,
  and a regenerated set (`replace`) keeps its sheets' numbers in order, the sheets beyond them continuing after
  the highest code in use. `sheet.create` and a changed code in `sheet.set` refuse a code the variant holds
  (`sheet.code_taken {code}`).

`drawing.generate_set {drawing_set, alignment, s_from, s_to, name?, variant?, replace?, index_sheet?}` plans the set on a worker
thread and writes it as one command: one sheet set (named `name`, or the definition's), its sheets, and the set definition, the
templates and the style embedded by hash. One undo removes all of it. `drawing_set` is a built-in name or the hash
of a held `drawing_set/1` (imported with `drawing.import_definition`). The answer is `{sheet_set_id, sheet_ids,
issues}`. More than 500 sheets is refused with `drawing.set_too_large`; a design the variant does not hold with
`drawing.set_alignment`; a project changed while the plan ran with `drawing.set_changed`. With `replace` (a set
of the variant), the set is regenerated in place: its row, its name (unless `name` is given) and its title block
are kept, its sheets are replaced by the new plan's, and the history names the set (T-263). `index_sheet: true` adds an
index sheet after the cover to a definition that has none; null, with `replace`, keeps one the replaced set has (T-284).

`sheet_set.set_title_block {sheet_set_id, title_block}` fills a set's title block once for all its sheets
(T-263): it merges `title_block` into the set's fields (an empty value removes one), refuses `sheet.code`
(`sheet_set.title_block_code`) and a `sheet.date` that is not YYYY-MM-DD (`sheet_set.title_block_date`), and is
one history entry. A sheet's own non-empty value wins; an empty or missing one takes the set's. `sheet.date`, the
derived date of issue, is the latest revision's date, else the sheet's or the set's `sheet.date`. No value is
filled in for the user: a required field with no value on a sheet is a `drawing.titleblock_missing {label, field,
set}` issue, which says "on this sheet", and the export merges these into one `drawing.titleblock_missing_set
{label, field, sheets, set}` per set and field with the count of its sheets (T-268).

## The export (T-220, ADR 0023 §9)

`drawing.export {job_id?, sheet_ids | sheet_set_id, format, path, overwrite, time?, dpi?}` is a job that writes sheets as
one PDF, one DXF, or one SVG or PNG per sheet (`<stem>-<n>.svg`). `dpi` (300 when absent) is read for a PNG only. `export_sheets(state, sheet_ids, format, path, *,
overwrite, time, cancel, progress) -> ExportResult` does the work on the worker thread.

- **Path rules** (ADR 0010), each refused before any file is written: a relative path
  (`output.path_not_absolute`), a path inside the repository (`output.path_in_repository`), a missing folder
  (`drawing.export_no_folder`), a folder (`drawing.export_is_folder`), a suffix other than the format's
  (`drawing.export_suffix`), and without `overwrite` any file the export would write that exists, the DXF's image
  files and every SVG and PNG included (`drawing.export_overwrite`).
- **Composing**: a sheet whose current composition is cached is served by the cache; the others are composed and
  stored in it, so a second export of the same sheets composes nothing. Progress reports `composing`, then
  `writing`.
- **DXF**: the model regions are `layout_regions` beside the project's extent (`crs_bounds`: the tracks' bounds,
  joined with every plan's model bounds); each layout is named by its sheet's `sheet.code`, or its number. The
  codes being unique in a variant (T-263), a set's layouts are its codes as they are.
- **Time**: `time` (ISO 8601) fixes every date in the files, so the same sheets and time give the same bytes.
- **Answer**: `{files, sheets, unplaced, issues[{sheet_id, key, args}]}`; `unplaced` counts the labels the
  placer left out over all sheets.
- **Cancel**: `job.cancel` ends it with `E_CANCELLED` within 0.5 s; the files are staged beside their targets and
  renamed only at the end, so a cancel leaves no file.
- The export table's `drawings` row (recipes) runs it: a set's sheets, or every set's of the active variant.

## What is not here

- The client's dialogs for sets and exports (T-221 A). This page describes the
  model, the writers, the sheet rows and the commands that hold them, the sets and the export.
