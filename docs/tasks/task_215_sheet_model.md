# T-215 — Sheets: the drawing model, templates, styles and fonts, and sheets in the document (backend)

**Milestone:** P4.M1 Drawings. **Depends on:** Part A: Phase 3 on master; the bundled font is approved
(P4-D11, P4-D13). Part B: T-215 A; T-163 Part B (jobs); T-167 (variant copy).
**ADRs:** 0023 (§1–§3, §6, §8), 0012 (packages and tiers), 0013 (commands, derived data, jobs), 0014 (variants,
definitions by hash), 0016 (definition files), 0019 (backend messages with keys).
**Estimate:** Part A medium, L, 8–10 h (including about 1 h for the Czech style); Part B medium, M, 6–8 h.

## Context

ADR 0023 has the backend compose every sheet into one paper-space drawing model, which three writers (T-219) and
the client's preview (T-221) read. This task builds that model and everything a sheet needs before any view has
content: the two new packages, the `sheet/1` and `drawing_style/1` definitions with synthetic defaults (P4-D2),
the font and its metrics, title blocks, the legend, the composer with a registry that the view tasks fill
(T-216 to T-218), and the sheets as entities of a variant, with their commands and `drawing.compose`.

## Parts

- **A**: the packages `drafting` (pure) and `io-drawings` (its skeleton, the font and the metrics reader); the
  drawing model; templates and styles; text metrics; title block and legend; the composer and its view registry;
  a first label placer; hatch lines; model regions for the DXF.
- **B**: sheet sets and sheets in the document; their commands; `drawing.templates`, `drawing.import_definition`,
  `drawing.compose` with its cache, `drawing.font`; copying with a variant.

## Deliverables

- **A — `backend/packages/drafting/`** (new, tier 3, pure; depends on `kernel`, `model`, `params`, `design`; numpy
  is its only third-party package):
  - `model.py`: the primitives, the records and the composed sheet (contracts A1–A3);
  - `transform.py`: `ViewTransform` (A4);
  - `text.py`: `FaceMetrics`, `FontMetrics`, `text_width`, `text_origin`, `fit_text` (A5);
  - `definitions.py`, `formats.py`: the `sheet/1` and `drawing_style/1` loaders, `DrawingDefinitions`, label
    templates and number formats (A6, A7);
  - `titleblock.py`, `legend.py` (A8, A9);
  - `compose.py`, `view.py`: `compose_sheet`, `register_view`, `ViewComposer`, `ViewContent`, `DrawingView` (A10);
  - `annotate/__init__.py`, `annotate/labels.py`: `LabelRequest`, `Candidate`, `place_labels` (A11);
  - `hatch.py` (A12), `regions.py` (A13);
  - `catalogue/`: `sheet_a0_landscape.yaml`, `sheet_a1_landscape.yaml`, `sheet_a2_landscape.yaml`,
    `sheet_a3_landscape.yaml`, `sheet_a4_portrait.yaml`, `drawing_style_neutral.yaml` (English, the default) and
    `drawing_style_neutral_cs.yaml` (Czech: "km 13,000", a decimal comma, Czech label texts; P4-D12). Each opens
    with a comment that it is an example to be replaced by the user's own file.
- **A — `backend/packages/io-drawings/`** (new, tier 4, not pure; depends on `drafting`, `fonttools` and `ezdxf`. ezdxf
  is in the lock today through io-gis's `gis` extra and becomes a base dependency, so it joins the default install; an extra `pdf = ["reportlab>=4.2"]` for T-219 B):
  - `fonts.py`: `FONT_FAMILY`, `load_font_metrics() -> FontMetrics`, `font_bytes(face) -> bytes`;
  - `fonts/NotoSans-Regular.ttf`, `fonts/NotoSans-Bold.ttf`, `fonts/OFL.txt` (the faces the user approves; only
    these names change if another OFL family is chosen).
- **A — workspace:** both packages in `backend/pyproject.toml`, and their `PINNED` lines in `tools/check_deps.py` with
  the tiers of ADR 0012 (R6): `drafting` tier 3, pure; `io-drawings` tier 4, not pure.
- **B — `coypu_document/sheet_rows.py`**: the design tables `sheet_set` and `sheet`, and the definition kinds
  `sheet`, `drawing_style`, `drawing_set`; their registry lines in `coypub.py`. The file stores and checks the JSON
  shape itself and never imports `drafting`; the server converts rows to drafting types (ADR 0012's table).
- **B — `coypu_protocol/messages_drawings.py`** and its tuple in `FEATURE_METHODS` (T-208 D);
  **`coypu_server/sheet_commands.py`**, **`drawing_context.py`** (the `DrawingView` over the session),
  **`drawing_cache.py`**, **`drawing_views.py`**, and their entries in T-208 C's method map (see Methods below).
- **Tests:**
  - A: `backend/tests/test_drafting_model.py`, `test_drafting_text.py`, `test_drawing_definitions.py`,
    `test_drafting_titleblock.py`, `test_drafting_labels.py`, `test_drafting_hatch.py`, `test_drafting_regions.py`,
    `test_io_drawings_fonts.py`;
  - B: `test_sheet_rows.py`, `test_sheet_commands.py`, `test_drawing_compose_method.py`,
    `test_sheet_variant_copy.py`.
- **Docs:** `docs/data-contracts/drawings.md`, new: the drawing model, `sheet/1` and `drawing_style/1` with
  examples (A); the records and methods (B). `entity-model.md` gains `sheet_set` and `sheet` (B). The protocol
  pages (B).
- **Methods.** Add the feature's tuple to `FEATURE_METHODS` (T-208 D), its server modules (`sheet_commands.py` and `drawing_views.py`) to T-208 C's map, and every new error sentence to its package's `message_keys` table (ADR 0019; T-184 C's walk checks every module).

## Contract

1. **A — Primitives** (`coypu_drafting.model`, frozen, float64). Paper items are in millimetres from the paper's
   bottom-left corner; model items are in metres of their viewport's view frame (ADR 0023 §3, §4).
   - `Pen(name, width_mm, colour "#rrggbb", linetype | None, cap: butt|round|square, join: miter|round|bevel)`;
   - `Layer(name, pen, protect: bool, plot: bool, max_n: int | None)`. A name matches `[a-z0-9_.-]{1,64}`.
     `protect`: labels may not cross it (T-216 B). `max_n`: drawn only in viewports of scale 1:N with N ≤ max_n;
   - `Fill(kind: solid|hatch, colour, hatch | None)`;
   - `Path(points: read-only float64 array (n, 2), closed, layer, pen | None (the layer's), fill | None,
     status | None, key)`;
   - `Text(text, anchor, height_mm, rotation_rad, justify, role, face: regular|bold, layer, key | None,
     label_anchor | None)`. `height_mm` is the **cap height**, as CAD text heights are. `justify` is one of
     `bl bc br ml mc mr tl tc tr` (b = baseline). A placed label keeps its request's anchor in `label_anchor`, which
     a label override is measured from (T-221 B);
   - `Symbol(name, at, scale, rotation_rad, layer, key | None)`: a symbol of the style, in paper millimetres;
   - `Image(png: bytes, frame (x0, y0, x1, y1), layer)`: a raster such as the base map;
   - `ViewportFrame(viewport_id, kind, rect (x, y, w, h), scale_n, vertical_n | None, model_origin, rotation_rad)`.
     The frame is an axis-aligned rectangle on the paper.

   **Model items are `Path`s and `Image`s only.** Everything else (labels, symbols, dimensions, markers) is a
   paper item.
2. **A — Records**, what the composer reads:
   - `SheetSet(id, variant_id, name, fields)`;
   - `Sheet(id, sheet_set_id, variant_id, number, title, template, style, fields, revisions, viewports)`, where
     `template` and `style` are SHA-256 hashes and `revisions` are `RevisionRow(rev, date, description, by)`;
   - `Viewport(id, kind, rect, scale_n, vertical_n, target, orientation, layers, statuses, stage,
     dimensions, label_overrides, options)`:
     - `kind`: `plan`, `profile`, `cross_section`, `detail`, `schematic`, `legend`;
     - `target`: `AlignmentRange(alignment_id, s_from, s_to)`, `WorldBox(e0, n0, e1, n1)`,
       `Stations(alignment_id, stations)` or `NoTarget()`;
     - `orientation`: `along_alignment`, `north_up` or `Angle(degrees)`;
     - `layers`: glob patterns over layer names (empty: all); `statuses`: the statuses shown (empty: all);
       `stage`: `StageFilter(stage_id, mode: only|up_to) | None`;
     - `dimensions`: `Dimension(id, kind, points: tuple[Anchor, ...], offset_mm, text | None)`, with
       `Anchor = TrackPoint(track_id, s, y, h | None) | WorldPoint(e, n, h | None)` (shapes stored here, drawn by
       T-216 B);
     - `label_overrides`: label key → `LabelOverride(offset_mm | None, rotation_rad | None, hidden)`;
     - `options`: the kind's own options, validated by its composer.
3. **A — The composed sheet.**
   - `ComposedSheet(sheet_id, paper (w, h), layers, pens, linetypes, paper_items, viewports, unplaced, issues,
     digest)`;
   - `ComposedViewport(frame: ViewportFrame, model_items, model_bounds)`. Model items are **culled, not clipped**:
     the writers and the client clip each viewport to its frame rectangle;
   - `UnplacedLabel(key, viewport_id, text)`; `DrawingIssue(key, args, viewport_id | None)`, keyed for the
     client's `tr()` (ADR 0019);
   - `digest`: SHA-256 over a canonical encoding of everything above, floats rounded to 1e-6 (mm or m). The same
     inputs give the same digest in one process; equality across platforms is not asserted (the last bits of
     trigonometry differ).
4. **A — The transform.** `ViewTransform(frame, scale_n, rotation, model_origin)`:
   `paper = c + (1000 / N) · R(θ) · (model − model_origin)`, with `c` the frame rectangle's centre. `to_paper` and
   `to_model` work on single points and arrays.
5. **A — Text.**
   - `FaceMetrics(units_per_em, ascender, descender, cap_height, advances, missing_advance)` and
     `FontMetrics(family, faces: {"regular", "bold"})`. They are plain data: `io-drawings` reads them from the font
     files with fontTools once per process (`lru_cache`), and the server passes them to the composer.
   - The em size of a text is `height_mm · units_per_em / cap_height`.
   - `text_width(metrics, text, height_mm, face)` is the sum of the advances at that em size. **No kerning**: the
     PDF and SVG writers and the client switch it off, so every width equals this one.
   - `text_origin(text, metrics) -> (x, y)`: the start of the baseline after justification and rotation. `b`
     aligns the baseline, `m` the middle of the cap height, `t` the cap height.
   - `fit_text(text, width_mm, role, style, metrics)`: shrinks the height down to the role's `min_height_mm`, then
     cuts the text and ends it with "…". A cut gives the issue `drawing.text_cut`.
   - A character missing from the face takes `missing_advance` and gives `drawing.glyph_missing {codepoint}` once
     per sheet.
6. **A — `sheet/1`** (strict YAML, ADR 0016; `schema: coypu/sheet/1`):
   - `name`; `paper`: `{size: A0|A1|A2|A3|A4, orientation: landscape|portrait}` or
     `{width_mm, height_mm}` between 50 and 5 000 mm. The A sizes are 841 × 1189, 594 × 841, 420 × 594,
     297 × 420 and 210 × 297 mm (portrait);
   - `margins_mm` (left, right, top, bottom; the default file uses 20 mm left for filing and 10 mm elsewhere),
     `frame: {pen}`;
   - `title_block.cells`: each `{x_mm, y_mm, w_mm, h_mm, field | text, role, justify}` in paper millimetres;
   - `revision_table`: position, columns (`rev`, `date`, `description`, `by` with widths), row height, `max_rows`;
   - `fields`: key → `{label, source: derived|user, max_chars}`. Derived keys: `project.name`, `set.name`,
     `sheet.number`, `sheet.title`, `sheet.scale`, `sheet.index`, `sheet.count`, `sheet.revision`, `sheet.date`,
     `variant.name`, `stage.name`. Any other key is a user field;
   - `slots`: optional `north_arrow {x_mm, y_mm, size_mm}`, `scale_bar {x_mm, y_mm, w_mm}`;
   - `drawing_area`: the rectangle viewports are generated into (T-220).

   Refusals carry `file:line:column` and the keys `sheet.paper`, `sheet.cell_outside`, `sheet.field_unknown`,
   `sheet.overlap` (two cells overlapping).
7. **A — `drawing_style/1`** (`schema: coypu/drawing_style/1`):
   - `pens`; `linetypes` (dash patterns in paper mm: dash positive, gap negative); `layers` (pen, `protect`,
     `plot`, `max_n`, in drawing order); `text_roles` (`height_mm`, `min_height_mm`, `face`);
   - `hatches` (`angle_deg`, `spacing_mm`, `cross`, `pen`); `symbols` (paths and circles in symbol millimetres
     around their insertion point);
   - `number_formats`: the decimal sign; `chainage` (`unit: km|m`, `decimals`, `prefix`; the default gives
     "km 13.000"); decimals for length, height, area, grade (per mille), radius and angle; the date format;
   - `labels`: key → template. A template holds text and fields `{name}` or `{name:spec}`, where `spec` matches
     `[+]?[0-9]*(\.[0-9]+)?[fd]?`. There is no attribute access and no indexing; `{{` is a literal brace. Each key's
     allowed fields are declared in `coypu_drafting.formats.LABEL_FIELDS` (every view task adds its keys). A
     chainage field takes no spec: it is formatted by `number_formats.chainage`;
   - `status`: `existing`, `new`, `modified`, `to_be_removed`, each with `colour`, `width_factor`, `linetype`,
     `marker`, `marker_spacing_mm` (ADR 0023 §5; applied by T-216 A). All four are required;
   - `dimension` (terminator, sizes, text role; used by T-216 B).

   Every fixed word a drawing prints (band titles, "Datum", "Match line", "Detail") is a label template, so a style
   is the drawing's language (ADR 0023 §6). Refusals carry `file:line:column` and `drawing_style.*` keys
   (`drawing_style.pen_unknown`, `drawing_style.linetype_unknown`, `drawing_style.label_field`,
   `drawing_style.status_missing`, …).
8. **A — The title block.** The frame rectangle, the cells' borders and their texts. A field value is fitted
   with `fit_text`. Field values come from the sheet's `fields`, then the set's, then empty; derived fields come
   from the `DrawingView`. `sheet.scale` is "1:N", "1:N/1:Nv" for a profile, or the style's `label.scale_mixed`
   when the viewports differ. The revision table shows the newest row on top; rows beyond `max_rows` are dropped
   with `drawing.revisions_dropped {count}`.
9. **A — The legend view** (`legend`, registered here): the status conventions that the sheet's other viewports
   use (the statuses present among their items) and the symbols they use. Each entry is a 15 mm sample (a line in
   the status's pen, or the symbol) with its template (`legend.status.<status>`, `legend.symbol.<name>`), in rows
   inside the frame. Entries that do not fit give `drawing.legend_full`. The legend is composed after the other
   viewports.
10. **A — The composer.**
    - `compose_sheet(view: DrawingView, sheet: Sheet, definitions: DrawingDefinitions, metrics: FontMetrics, *,
      cancel=None) -> ComposedSheet`.
    - Order: the frame and title block; each viewport in sheet order through the `ViewComposer` registered for its
      kind (`register_view(kind, composer)`); label placement over all viewports; the sheet annotators
      (`register_sheet_annotator`, used by T-216 B for the north arrow and the scale bar).
    - `ViewComposer.compose(view, viewport, ctx) -> ViewContent(model_items, model_bounds, paper_items,
      label_requests, protected, issues)`. `ctx` holds the transform, the sheet, the template, the style, the metrics
      and the cancel token.
    - A kind with no registered composer draws only its frame and gives `drawing.view_unavailable`.
    - A viewport's items are in a stable order: by layer order, then key.
    - `DrawingView` (a `Protocol`) has `project_fields()`, `variant_fields(variant_id)`, `set_layout(sheet_set_id)`
      and `chainage_breaks(alignment_id)`. `set_layout` gives every sheet of the set with its id, number, title,
      index, and each viewport's kind, alignment and range: what `sheet.count`, match lines and continuation notes
      read. Each view task adds the members it reads (T-216 A for plan content, and so on).
    - The cancel token is checked between viewports and every 1 000 items.
11. **A — Labels, first version** (`coypu_drafting.annotate.labels`; T-216 B completes it):
    - `LabelRequest(key, viewport_id, text, role, face, anchor, candidates, priority, leader)` and
      `Candidate(offset_mm, rotation_rad, justify)`;
    - `place_labels(requests, obstacles, frames, metrics, style) -> Placement(texts, leaders, unplaced)`;
    - a label's box is its rotated text rectangle (from the descender to the cap height, plus 0.5 mm);
    - requests are taken in `(priority, key)` order. Each takes the first candidate whose box lies inside its frame
      and overlaps no placed box and no obstacle box. A request with no such candidate is reported in `unplaced`;
    - overrides: a hidden label is skipped and not counted; an offset places it at `anchor + offset` first.
12. **A — Hatches.** `hatch_lines(polygon, hatch, scale=1.0) -> segments`: parallel lines at the hatch's angle and
    spacing, clipped to the polygon (even-odd, holes allowed), crossed when `cross`. The lines' phase passes through
    the paper origin, so neighbouring hatches line up. The wire (B) uses it; the PDF and SVG writers clip instead
    and must match it.
13. **A — Model regions for the DXF.** `layout_regions(sheets, crs_bounds) -> tuple[ModelRegion, ...]` with
    `ModelRegion(sheet_id, viewport_id, kind: crs|local, offset, bounds)`.
    - A plan viewport and a plan detail are `crs` regions, with offset (0, 0).
    - Every other viewport with model items gets a `local` region. The regions are placed in one row, in sheet
      and viewport order, 100 m apart, starting 1 000 m east of `crs_bounds` and level with its south edge.
14. **B — Rows** (`sheet_rows.py`, as `structure_rows.py`): canonical JSON data; variant, lineage and status
    `new`.
    - `sheet_set`: `{name, fields}`.
    - `sheet`: `{sheet_set, position, number, title, template, style, fields, revisions, viewports, next_viewport}`.
      Viewport ids are `v1`, `v2`, …, from `next_viewport`, so an id is never reused within a sheet.
    - The template and style a sheet names are definitions embedded by hash (ADR 0014 §4); a built-in default is
      embedded when it is first used.
    - **A variant copy** copies the sets and sheets, and remaps `sheet_set`, each target's `alignment_id` and each
      anchor's `track_id` to the copy's designs by lineage, as structures do.
    - A target or anchor whose design is gone is kept; the composition reports `drawing.target_missing`.
15. **B — Methods.**

    | Method | Kind | Notes |
    |---|---|---|
    | `sheet_set.create {variant?, name, fields?}` | command | → `{sheet_set_id}` |
    | `sheet_set.set {sheet_set_id, name?, fields?}` | command | |
    | `sheet_set.delete {sheet_set_id}` | command | Deletes its sheets in the same command. |
    | `sheet_set.list {variant?}` | read | Sets with their sheets: id, number, title, position, template name, viewport count, `stale`. |
    | `sheet.create {sheet_set_id, title, template, style, number?, fields?, position?}` | command | `template`, `style`: a hash or a built-in name. The number defaults to the next in the set; a taken number is refused with `sheet.number_taken`. |
    | `sheet.set {sheet_id, title?, number?, template?, style?, fields?, revisions?}` | command | |
    | `sheet.delete {sheet_id}` | command | |
    | `sheet.reorder {sheet_set_id, sheet_ids}` | command | The whole order; positions rewritten. |
    | `sheet.get {sheet_id}` | read | The record with its viewports. |
    | `viewport.add {sheet_id, viewport}` | command | → `{viewport_id}`; options validated by the kind's composer. |
    | `viewport.set {sheet_id, viewport_id, …}` | command | Any members of contract 2, partially. |
    | `viewport.delete {sheet_id, viewport_id}` | command | |
    | `drawing.templates {}` | read | The built-in and embedded `sheet/1`, `drawing_style/1` and `drawing_set/1`: hash, kind, name, `builtin`, the paper size, a template's user fields with labels, a style's layers. |
    | `drawing.import_definition {text}` | command | One of the three kinds, by its `schema`. Stored by hash; refused with `file:line:column` and the loader's key. |
    | `drawing.compose {sheet_id, job_id?}` | read, long | The composed sheet (contract 16), from the cache when its key is current. |
    | `drawing.font {face}` | read | Blob `font` (the TTF bytes), `family`, `face`. |

16. **B — The composed sheet on the wire.** `drawing.compose` sends what the client draws, all in paper
    millimetres as float32 (a sheet is at most 5 000 mm, so a step is under 0.001 mm):
    - `sheet_id`, `digest`, `content_key`, `cached`, `paper`, `layers`, `pens`, and the viewports (`id`, `kind`,
      `rect`, `scale_n`, `vertical_n`);
    - `paths` (`layer`, `colour`, `width_mm`, `viewport` (the clip, or none), `closed`, `filled`, `count`, `key`), with
      blob `points`;
    - `texts` (`text`, `origin` from `text_origin`, `em_mm`, `rotation`, `face`, `colour`, `viewport`, `key`, and
      `anchor` for a label); `images` (`viewport`, the paper quadrilateral, blob `image_<i>`);
    - `unplaced` and `issues`.

    Model items are mapped to paper. Dashed pens are cut into their dashes, hatches into `hatch_lines`, and symbols
    into paths and texts. So the client draws only solid lines, polygons, texts and images. A sheet over 2 million
    points is refused with `drawing.too_large`.
17. **B — The cache** (`drawing_cache.py`), keyed by:
    - the sheet record's hash, and the template and style hashes;
    - the **set layout digest** (contract 10's `set_layout` of its set);
    - the **content key**: the SHA-256 of the variant's rows other than sheet sets and sheets (each row's id and
      data hash, sorted), with the terrain and context revisions. It is memoised per document revision.

    So a viewport edit recomposes only its own sheet, and an undo finds the earlier composition again (ADR 0013 §4).
    It keeps 64 compositions, least recently used first. A compose of a sheet is cancelled when a newer request for
    the same sheet arrives. `sheet_set.list` marks a sheet `stale` when no composition with its current key is
    cached.

## Acceptance criteria

1. **A — Paper.** The five templates load; each paper size equals the A size within 0.01 mm, and landscape swaps
   it. A custom paper of 297 × 1189 mm loads.
   **A — The two styles.** Both styles load and declare the same label keys, layers, pens and status entries (a
   parity test, so a key added to one fails until added to the other). The chainage 13 000 m formats as
   "km 13.000" in the English style and "km 13,000" in the Czech one, and a length of 1234.5 m as "1234.50" and
   "1234,50".
2. **A — Strict definitions.** Twenty mutated files (an unknown member, a wrong type, a pen, layer or linetype that
   does not exist, `{radius.__class__}`, an unknown field, a missing status, overlapping cells) are each refused
   with their key, line and column.
3. **A — Transform.** Model → paper → model returns within 1e-9 m for points up to 50 km from the origin. A
   1 000 m segment at 1:1000 is 1 000 mm on paper within 1e-9 mm, for 360 rotations.
4. **A — Metrics.**
   - `text_width` of a test string with Czech letters equals the sum of the advances read independently with
     fontTools in the test, within 1e-9 mm.
   - `text_origin` for all nine justifications matches hand-computed origins within 1e-9 mm.
   - A missing glyph gives one issue per sheet.
5. **A — Title block.** No field text extends beyond its cell (boxes from the metrics, 1e-6 mm). An over-long
   value shrinks to the role's minimum height, then is cut with "…" and the issue. A ninth revision row on an
   eight-row table drops the oldest with the issue.
6. **A — Determinism.** Composing a sheet twice gives the same digest, and so does reversing the insertion order of
   every mapping in its inputs.
7. **A — Labels.** For 500 seeded random requests in three frames: no two placed boxes overlap (1e-9 mm); every
   placed box lies inside its frame; placed plus unplaced plus hidden equals the requests; a second run gives the
   same result.
8. **A — Hatches.** Every hatch segment lies inside its polygon (1e-9 mm), the spacing equals the pattern's within
   1e-9 mm, and two touching polygons give collinear lines.
9. **A — Regions.** For 30 random sheets, no two regions overlap and none overlaps `crs_bounds`.
10. **A — Fonts.**
    - Both faces load, each with a positive cap height.
    - The cmap covers `ěščřžýáíéůúďťň` and their capitals.
    - `OFL.txt` ships beside them, and `importlib.resources` finds all three files in the installed package.
11. **A — Purity.** `drafting` imports nothing from `protocol`, `server` or any `io-*` package; `check_deps.py`
    passes.
12. **B — Commands.** Every command's undo restores the rows byte for byte, and its redo restores the result. The
    history labels are the command's English label, as the history already keeps them.
13. **B — Variant copy.**
    - Copying a variant that has a set of three sheets (a plan, a profile and a legend viewport on one alignment)
      copies them, and the copies target the copied alignment.
    - An edit of the copy's alignment leaves the original sheets' digests unchanged.
14. **B — Cache.**
    - Compose sheets 1 and 2, then `viewport.set` on sheet 1: sheet 2 answers `cached: true` with the same
      digest.
    - Undo: sheet 1 answers from the cache.
    - A design edit makes both recompose.
15. **B — Wire.** Every paper coordinate of the answer equals the composed sheet's within 0.001 mm. Every text
    origin equals `text_origin`. `drawing.font`'s SHA-256 equals the package file's.
16. **B — Import.** The built-in style's text, changed in one pen, imports under a new hash that `sheet.set {style}`
    then uses. A broken file is refused with `line` and `column`.
17. **B — Budgets.** `drawing.compose` of an A1 sheet holding only its title block and a legend: at most 50 ms. A
    cached answer: at most 20 ms.
18. **Mutants:**
    - A: a text width that uses the em size as the cap height; a transform that rotates by −θ; a label placed over
      an earlier one when its first candidate collides;
    - B: a variant copy that keeps the original alignment id in a viewport target; a cache key without the style
      hash; a content key that includes the sheet rows.

    Each must be killed by a named test.

## Out of scope

- Content of the plan, profile, cross-section, detail and schematic views (T-216 to T-218).
- The writers (T-219), drawing sets and the export (T-220), the client (T-221).
- Templates read from the user's CAD files, native DXF dimensions, PDF layers (ADR 0023, Consequences).

## Verification

The Phase 4 conventions in `docs/tasks/README.md` apply to every check below.

- From `backend/`: `uv sync --extra gis`, then the full backend suite (`uv run pytest`).
- `ruff check` and `ruff format --check` on `. ../tools`, `check_deps.py`, and `gen_protocol_docs.py --check`
  when the protocol changed.
- `tools/make_golden.py` only when the task adds a golden; any other golden change is a finding.

## Report back

Deviations from the contract first, each with its reason; files changed outside the deliverables;
each acceptance criterion with its evidence (a test name or a measured number); the composition times
against ADR 0023's budgets; the mutant table.

## Part A outcome (2026-12-15)

Landed (722c78c):
- Two packages: `coypu_drafting` (tier 3, pure) and `coypu_io_drawings` (tier 4), with reportlab declared as its
  `pdf` extra and not yet imported. The built-in catalogue (five sheet templates, the English and Czech styles)
  lives in `coypu_drafting/catalogue/` and is read by `coypu_io_drawings.catalogue` through `importlib.resources`.
- Noto Sans 2.015 Regular and Bold and `OFL.txt` ship in `coypu_io_drawings/fonts/`, pinned by SHA-256 and size.
  `.gitattributes` keeps the licence's whitespace.
- Additive to the contract: `fit_text(..., max_height_mm=)`, `ViewportFrame.space` (`local` or `crs`),
  `LabelRequest.hidden` and `Placement.hidden`, `text_origin` taking a `Text`, and `SetLayout` carrying the set's
  name and fields. Label-key arguments are named `label`.
- A schema kind may hold `_` (F152). Dates allow `%Y`, `%y`, `%m`, `%d` and `%%` only (F153). A hatch line on an
  edge follows the half-open rule (F154). Every refusal and invariant is keyed in `coypu_drafting.message_keys`
  (F155).
- Left for later parts: the displayed-chainage move into `coypu_design` (T-216 B), the commands, cache and wire
  (Part B), and the writers (T-219).
