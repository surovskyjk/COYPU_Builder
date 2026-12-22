# ADR 0023 — Drawings: sheets, viewports, annotation, and the PDF, DXF and SVG writers

Status: accepted (2026-12-15). It follows the Phase 2 definition's D15,
D20, D37, D42 and D51, and the user's Phase 4 decision that drawings use synthetic defaults: ISO A-series sheets
and a neutral title block as an editable definition file, which the user's own templates can replace later.
It builds on ADRs 0001 (the backend owns geometry), 0013 (commands and jobs), 0014 (definitions by hash), 0015
(designs and chainage breaks), 0016 (definition files), 0018 (sections and codes), 0019 (localisation), 0020
(junctions) and 0022 (placement).

## Context

P4.M1 asks for sheets, title blocks, viewports at scale, annotation and dimensioning; for plan, longitudinal
profile with bands, cross-sections, details and schematics (D37); for status conventions (D51); and for PDF, DXF
and SVG output. Its exit: "the scenario-1 drawing set reopens in a DXF reader at true scale".

Most of what a drawing shows already exists as backend data:
- the evaluated alignments, chainage breaks and the bands (`alignment.bands`, T-175);
- the corridor sections by point and link code, and the volumes (T-179);
- the ground profile and structure spans (T-137, T-195);
- junction rails by role and bearers (T-186), objects with their items (T-191), structures (T-195);
- the derived network (T-187), for schematics.

What does not exist: a sheet as a document object, a paper-space drawing model, label placement, and writers.

Drawings are long-lived deliverables. A reader of the DXF must be able to measure true lengths, and the PDF and
the DXF must show the same thing.

## Options compared

**Where the drawing is composed.**

| Criterion | Client renders its views to a sheet | DXF first, PDF and SVG converted from it | Backend composes one drawing model, three writers |
|---|---|---|---|
| ADR 0001 (backend owns geometry) | broken: the client would compute offsets, labels and clipping | kept | kept |
| True scale in DXF | no, a picture of a view | yes | yes |
| PDF and DXF show the same thing | not by construction | needs a DXF renderer with a PDF backend, and the only good ones in Python are AGPL or heavy | yes, one model |
| Headless CLI and MCP can produce drawings (D36) | no | yes | yes |
| Cost | low at first, high later | medium | medium |

**The PDF writer.** P4-D5 asks for a comparison. Candidates for Python 3.13 on the platforms COYPU supports:

| Criterion | reportlab | fpdf2 | pycairo | Own writer on fontTools | PyMuPDF |
|---|---|---|---|---|---|
| Licence | BSD-style | LGPL-3.0 | LGPL-2.1 or MPL-1.1, plus the cairo library | ours (MIT) | AGPL-3.0 |
| Install | pure Python wheel; needs Pillow (already in the lock) | pure Python; needs Pillow, fontTools (both in the lock), defusedxml | binary wheels with cairo inside | nothing new (fontTools comes with ezdxf) | binary wheels |
| Vector paths, dashes, line caps and joins | yes | yes | yes | to write | yes |
| Clipping to a viewport | arbitrary paths | rectangles and simple shapes; arbitrary paths in recent releases | arbitrary paths | to write | yes |
| TrueType embedding with subsetting, non-Latin-1 text (Czech) | yes | yes | yes | to write: CID font, ToUnicode map, subsetting | yes |
| Reproducible bytes | an `invariant` mode fixes dates and ids | creation date settable | dates settable | yes | settable |
| Maturity for technical drawings | long history in report and chart output | good for documents, thinner for dense vector work | strong 2D engine | risk of invalid files | strong |
| Verdict | **recommended** | fallback | rejected: a native library for no gain over reportlab | rejected: weeks of edge cases | rejected: licence |

## Decision

### 1. The backend composes; three writers read one model; the client previews

- A new pure package, **`drafting`** (tier 3, above `design`), turns the document into a **drawing model**: sheets
  of paper-space primitives, plus the model-space geometry of each viewport. It depends on `kernel`, `model`,
  `params` and `design`, and on numpy alone among third-party packages. It does no I/O, and never depends on
  `document` or `protocol`. Fonts reach it as a metrics table its caller passes in.
- A new I/O package, **`io-drawings`** (tier 4), holds the writers: DXF (ezdxf), PDF (reportlab, imported lazily
  behind a `pdf` extra) and SVG (the standard library). ezdxf is in the lock today, through io-gis's `gis` extra,
  together with fontTools. It becomes a base dependency of io-drawings, so it joins the default install.
- The client's `coypu_sheets` addon draws the same drawing model in a sheet view, from `drawing.compose`. The
  answer comes with dashes, hatches and symbols already expanded, so the client draws only plain lines,
  polygons, text and images, and clips each viewport to its rectangle. It computes no geometry and no label
  positions (ADR 0001).

### 2. Sheets are design entities; templates are definitions

- **`sheet_set`** and **`sheet`** are entity kinds of a variant (ADR 0014 §5). A sheet holds its number, title,
  template hash, style hash, title-block field values, revision rows and its **viewports**. Copying a variant
  copies its sheets, and a viewport's references to designs, objects or stations are remapped by lineage.
- **A viewport** holds:
  - `id`, `kind`: `plan`, `profile`, `cross_section`, `detail`, `schematic` or `legend`;
  - its frame on the paper, in millimetres;
  - its scale `1:N`, and for a profile a vertical scale `1:Nv`;
  - its target: an alignment and a station range, or a world box (E, N) for a plan or a detail, or a list of
    stations for cross-sections;
  - its orientation: `along_alignment` (the alignment runs left to right), `north_up`, or an angle;
  - a layer filter, a status filter (D51) and a stage filter (D52), so a stage plan is a viewport;
  - its dimensions (§7) and its manual label overrides.
- Every edit is a command and undoable (ADR 0013). Composition is derived data, cached by a hash of the content
  it reads, not by revision: an undo finds the earlier result, and a viewport edit recomposes only its sheet.
- Three definition kinds, embedded by hash (ADR 0016):
  - **`sheet/1`**: the paper (an ISO A-series size or a custom size in mm, landscape or portrait), the margins,
    the filing margin, the frame, the title block as a grid of cells with field keys and text roles, the revision
    table, the positions of the north arrow and the scale bar;
  - **`drawing_style/1`**: pens (width in mm, colour, line type), layers and their pens, text roles and
    heights in mm, hatch patterns, the symbol library (north arrow, mast, signal, turnout, km post), number
    formats and label templates, and the **status conventions** (§5);
  - **`drawing_set/1`**: how a set is laid out automatically for an alignment and a station range: which sheet
    kinds, at which scales, with how much overlap between plan strips (T-220).
- The shipped defaults are synthetic: A0 to A4 sizes, a neutral title block, a neutral style with the usual
  line widths of 0.13 to 1.0 mm and text heights of 2.5 to 10 mm. Each file opens with a comment that it is an
  example. The user's own templates replace them by importing their files.

### 3. The drawing model

- **Paper space** is millimetres on the sheet, float64, origin at the bottom-left corner of the paper.
- **Primitives**, each with a layer and a pen:
  - `Path`: a polyline or a closed polygon, with an optional fill (solid or a hatch pattern from the style);
  - `Text`: a string, an anchor point, a height in mm (the cap height, as CAD formats measure it), a rotation, a
    justification, a text role. Kerning is off everywhere, so every writer measures the same advances;
  - `Symbol`: a name from the style's library, an insertion point, a scale and a rotation;
  - `Image`: only for an embedded raster (a base-map image), with its frame;
  - `Viewport`: its frame rectangle on paper, its scale, and its model-to-paper transform. The composer leaves
    the content unclipped; each writer clips to the frame (DXF by the viewport itself, PDF and SVG by a clip
    path), and the client by a rectangle clip.
- **Model space** belongs to a viewport. Its geometry is float64 metres in the viewport's view frame (§4), and
  `paper = frame_origin + (1000 / N) · R(θ) · (model − model_origin)`.
- Each sheet's model is deterministic: the same document revision gives the same primitives in the same order,
  so writers can be tested byte for byte.
- **Amended 2026-12-15 (T-215 A).** The composer's hatch lines come from `coypu_drafting.hatch`, with a
  half-open rule in the hatch frame: a line on a polygon's lower edge is inside it, a line on its upper
  edge is not. Two polygons sharing an edge therefore give the line along it once. The composed sheet and
  the client's preview carry these lines. The writers fill a hatch their own way (T-219: a clip to the
  polygon, or a DXF HATCH entity), where a line exactly on an edge is the renderer's to draw.
- **Amended 2026-12-22 (T-258): drawing standards.**
  - *Hatches* hold several line families, each with its angle, spacing, offset, shift and dashes, so the
    material patterns (concrete, reinforced concrete, gravel, ballast, soil, rock, water, timber) can be drawn.
    A pattern of the old form is one family, or two when crossed. The style's `hatch_by` maps a layer, or an
    area or link code, to a hatch. The composer hatches every closed path without a fill whose layer or code it
    names, in one step after the status pens. DXF writes a hatch as a USER pattern with a line per family.
  - *Paper furniture* (ISO 5457) is a sheet annotator over the template's `furniture` block: centring marks, the
    grid reference, trimming marks and fold marks. The title block (EN ISO 7200) draws each cell's caption from
    the style's `field.<key>` label. A field the template marks `required` without a value gives
    `drawing.titleblock_missing`. A sheet set holds title-block values for all its sheets
    (`sheet_set.set_title_block`, T-263): a sheet's own value wins and an empty one takes the set's.
  - *The series.* Text heights are snapped down to EN ISO 3098 (1.8 to 20 mm) and pens to the ISO 128 widths on
    load, with a warning naming the pen. A line type may be given in multiples of the line's width
    (`per_width`); a pen's line type is then scaled to its width and named for it (`dashed-050`). A viewport
    scale off EN ISO 5455's series is a warning, `drawing.scale_not_preferred`.
  - *Notes* are a view kind, `notes`: text wrapped to the viewport's width in the style's `note` role, its
    overflow reported.
  - The composed sheet carries the entries its legend lists and the shapes of the symbols it places, so every
    writer draws the sheet's own style's symbols. The PDF writer marks each layer's runs as an optional content
    group named by the layer's legend label, hidden in print for a layer with `plot: false`. In the built-in
    styles the base map comes right after the frame and the title block, before every model layer, and it is
    transparent where no tile is held.

### 4. Views

- **Plan.** The model frame is the project CRS (E, N) in metres. Content by layer:
  - track axes and rails; the corridor's lines by link code (`top` edges, `formation`, toes and crests of slopes,
    daylight lines);
  - junction rails by role and bearers;
  - objects as their item's plan symbol when the item declares one, otherwise the outline of the item's mesh
    projected to plan (the convex hull of its vertices);
  - structures as their outlines; the base map and context outlines when the viewport's layer filter includes
    them; optional terrain contours at a given interval (`coypu_design.analysis.contours`, T-216 A);
  - annotation: chainage ticks and labels, curve data (R, L, A, tangent points), labels of objects, a north
    arrow and a scale bar;
  - **match lines** where a plan strip continues on another sheet, with the other sheet's number.
- **Profile.** The model frame is `(s − s0, (H − H_datum) · Nh / Nv)`: station along, height exaggerated.
  - The ground line, the design grade line, vertical curves, VPIs labelled with station, height, radius,
    tangent length and ordinate, grades with their lengths, structure spans (bridges, tunnels), and cut and fill
    shading.
  - **Bands** below the profile on the same station axis, taken from the backend's band data (T-175):
    stations, horizontal alignment (the curvature diagram with R and A), cant, gradient, ground height, design
    height, the difference.
  - A profile longer than the frame continues on the next sheet.
- **Cross-section.** The model frame is `(y, H)` at 1:1 around the section's axis. It shows the ground, the
  design section by link code, daylight, the offsets and heights of coded points, and the cut and fill areas.
  Sections are laid out in a grid on the sheet, in station order.
  - **The point table (amended 2026-12-20, T-253).** The table under a section lists the codes the style names
    in `cross_section.table_codes`, in that order. The default, which lives in the reader, is the track axes,
    the formation edges, the ditch bottoms and the daylight points. `*` stands for every other coded point, by
    growing offset. Two named points whose texts read the same give one entry. A code the style does not name
    keeps its tick on the section and has no entry.
- **Detail.** A plan or a cross-section viewport at a larger scale over a small box or a station, for example a
  turnout at 1:200 or a platform edge at 1:50.
- **Schematic.** A track schematic, not to scale: tracks as straight lines in topological order from the
  derived network (ADR 0020 §4), junctions as symbols, stations and platforms labelled with their chainage. It
  has no model space.
- **Legend.** The status conventions and the symbols used on the sheet.
  - **Amended 2026-12-22 (T-258).** A sheet annotator after every viewport lists what the viewports draw: the
    statuses, the layers drawn (each with its pen and its `legend.layer.<name>` label), the hatches and the
    symbols, once each in the style's order. A layer whose style entry says `legend: false` and a viewport whose
    option `legend` is false are left out. The legend fills the sheet's legend viewport, else the template's
    `slots.legend`. A legend viewport with the option `scope: set` (a generated set's cover) lists the entries
    of every other sheet of its set too, and its cache key holds their compositions.

### 5. Status conventions (D51)

- The style maps each status to a pen modifier and an optional marker:
  - `existing`: thin, in the style's grey;
  - `new`: the layer's own pen;
  - `modified`: the layer's own pen, with a marker;
  - `to_be_removed`: dashed, in the style's removal colour, with crosses along it.
- A viewport's status filter hides statuses, for example a "proposed" sheet showing only `new` and `modified`.
- The legend view lists the conventions the sheet uses.
- **Amended 2026-12-22 (T-258).** A status's line type is scaled to the status pen's width, which is snapped to
  the ISO 128 series like every pen.

### 6. Annotation and text

- **Every chainage on a drawing** goes through the design's chainage mapping (D42), as every readout does. The
  displayed-station function moves from `server` into `coypu_design.alignment.chainage`, so `drafting` can
  use it.
- **Numbers** are formatted by the style's number format. The default is the English notation of the app
  ("km 13.000", a decimal point).
- **Dates** follow the style's `date_format`, which allows only `%Y`, `%y`, `%m`, `%d` and `%%` besides
  literal text. They are formatted without the machine's locale, so a sheet reads the same on every machine
  (amended 2026-12-15, T-215 A).
- **Label texts** come from templates in the style file, keyed (`label.radius`: `"R = {radius:.0f}"`). A drawing
  is data that the backend writes, so its language is the style's, not the client's (ADR 0019 keeps the backend
  locale-free; a style is a definition the user can translate). Two styles ship (P4-D12): English, the default
  ("km 13.000", a decimal point), and Czech ("km 13,000", a decimal comma, Czech labels). A test keeps their
  label keys identical.
- **Label placement** is rule-based and deterministic: each label has candidate positions in priority order,
  and the first that does not overlap an earlier label or a protected line is used. A label with no free
  position is left out and counted in the composition's `unplaced` report, never drawn over another.
- **Runs of short elements (amended 2026-12-20, T-253).** On a plan, a chain of key points each closer along the
  alignment than two key-point labels need on paper (2 × the room of one label, 10.05 mm: 10.05 m at 1:1000,
  50.3 m at 1:5000) has one group label. It holds the run's key-point and element texts in station order, and
  its leader starts at the run's middle station. The ticks stay. A group label ranks between element labels
  and key-point labels.
- **Text metrics** come from the one bundled font: the composer and every writer use the same advance widths,
  so a title-block field that fits in the composer fits in the PDF.

### 7. Dimensioning

- A dimension is stored on its viewport as model-anchored points: a track and `(s, y)` (it follows edits, as
  objects do, ADR 0022 §6), or a world point.
- Kinds: linear (horizontal, vertical, aligned), radius, angle, offset from a track axis, and station.
- The composer computes the dimension's lines, arrows and text in paper space.
- **In the MVP all three writers write a dimension as plain geometry.** DXF dimension entities, which a CAD
  program can edit, come later: their look depends on the reader's own dimension styles, and the PDF and the
  DXF would then differ.

### 8. Fonts

One sans-serif font with Latin Extended coverage, under the SIL Open Font License, is bundled in the
repository with its licence file (the user approves which). Its metrics are read once by the server and passed
to the composer. The PDF embeds a subset of it; the SVG names it and lists a generic fallback; the DXF's text
style names its file.

### 9. The writers

- **DXF** (ezdxf, release 2018 file format):
  - Model space is in metres (`$INSUNITS` = metres). Plan geometry is at its true CRS coordinates. Profile and
    cross-section geometry is placed in model-space regions beside the project's extents, one region per
    viewport, so nothing overlaps.
  - Each sheet is a paper-space layout in millimetres with its paper size, its frame and title block, and one
    viewport entity per viewport at the scale `1000 / N` paper millimetres per model metre, centred on the
    viewport's model region.
  - Annotation (labels, dimensions, match lines, symbols) is drawn in paper space over the viewport. Geometry
    is in model space, so a reader measures true lengths there.
  - Layers, line types and text styles come from the drawing style.
  - Status conventions are applied as per-entity line types and colours.
- **PDF** (reportlab): one page per sheet at its paper size, vector paths in millimetres, clipping per
  viewport, the bundled font embedded as a subset, metadata (title, sheet number, revision, the project). The
  invariant mode is used whenever the export is given a fixed time, so a test can compare bytes.
- **SVG** (the standard library's XML): one file per sheet, `width` and `height` in mm and a `viewBox` in mm,
  one group per layer with the layer's name, a `clipPath` per viewport, text as `<text>` elements.
- An export is a job (ADR 0013 §8): a set or a list of sheets, a format, an absolute path, `overwrite`. It
  follows ADR 0010's rules for writing files.

### 10. The PDF library

reportlab, by the comparison above: a permissive licence, arbitrary clipping paths, TrueType subsetting with
Czech text, and a reproducible mode. It is imported lazily by `io-drawings` behind an extra, as rasterio and
ifcopenshell are. fpdf2 is the fallback if the user prefers it. The dependency is added only after the user's
approval (P4-D5).

### 11. Budgets

- Composing one A1 plan sheet at 1:1000 over 1 km of double track with its corridor, two turnouts and 50
  objects: at most 2 s in a worker thread.
- Composing one A3 schematic sheet with 40 junctions, or one sheet of details: at most 2 s in a worker thread,
  as a plan sheet (added 2026-12-19, T-218 B).
- The scenario-1 set (about 20 to 25 sheets), composed and written to PDF, DXF and SVG: at most 60 s as a job,
  cancellable within 0.5 s.
- A viewport edit recomposes only its sheet.

## Alternatives rejected

- **The client draws the sheets from its own views.** It breaks ADR 0001, gives no true scale, and the CLI and
  MCP could not produce drawings.
- **DXF as the master, converted to PDF and SVG.** ezdxf can render a DXF to SVG, but its PDF output needs
  PyMuPDF (AGPL) or matplotlib (heavy). Two renderers would also have to agree on hatches and text.
- **Native DXF dimension entities in the MVP.** Their rendering belongs to each reader's dimension style, so the
  PDF and the DXF would not match.
- **Text converted to outlines.** It makes the PDF unsearchable and the DXF uneditable.
- **Sheets as definition files.** A sheet refers to stations, designs and objects of a variant, and it is
  edited through commands like any design object. Only templates, styles and set layouts are definitions.

## Consequences

- `drafting` (tier 3, pure, third-party numpy only) and `io-drawings` (tier 4, not pure, with drafting, ezdxf and
  fontTools) join ADR 0012's table.
- `coypu_design` gains the pieces the composer needs that do not exist yet: plan symbols on items
  (an optional `drawing: {plan_symbol, layer, label}` member), corridor line extraction by code, and terrain
  contours (`coypu_design.analysis.contours`, T-216 A).
- Dimensions anchored to tracks follow edits through the same remap as objects.
- A later task can add native DXF dimensions, PDF layers (optional content groups), and the user's own CAD
  templates.
