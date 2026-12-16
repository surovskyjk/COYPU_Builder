# T-219 — The drawing writers: DXF at true scale, PDF and SVG (backend)

**Milestone:** P4.M1 Drawings. **Depends on:** T-215 A (the drawing model, the font, model regions). Both parts
work from hand-built composed sheets, so they need no view task. Part B: T-219 A (its fixtures, and the DXF for
the agreement test). reportlab and the font are approved (P4-D11, P4-D13).
**ADRs:** 0023 (§3, §8, §9, §10), 0010 (writing files), 0013 (cancellation).
**Estimate:** Part A high, L, 7–9 h; Part B medium, L, 7–9 h.

## Context

ADR 0023 has three writers read one composed model, so the PDF, the DXF and the SVG show the same thing. The DXF
carries the geometry in model space at true scale, so a reader can measure it, and the sheets as paper-space layouts
with viewports at scale. The PDF and SVG are paper only, clipped per viewport. All three use the composer's text
metrics, so text that fits on a composed sheet fits in every file.

## Parts

- **A**: `write_dxf`, the shared report and atomic file writing, and the fixture builder both parts test with.
- **B**: `write_pdf` (reportlab, behind the extra `pdf`) and `write_svg` (the standard library), with a small PDF
  probe for the tests.

## Deliverables

- **A — `backend/packages/io-drawings/src/coypu_io_drawings/`:** `dxf.py`, `report.py` (`WriteReport`,
  `DrawingWriterUnavailable`), `_files.py` (atomic writes).
- **A — `backend/tests/drawing_fixtures.py`:** hand-built `ComposedSheet`s with synthetic values:
  - a plan viewport at CRS coordinates near E = −740 000, N = −1 045 000, rotated 23°;
  - a profile viewport in a `local` region;
  - a status-dashed path, a hatch, a solid fill, a symbol;
  - Czech text in both faces, in all nine justifications;
  - a base-map image;
  - the same model piece shown by two viewports at 1:1000 and 1:200.
- **B — `coypu_io_drawings/pdf.py`, `svg.py`**; **`backend/tests/pdf_probe.py`**: a reader for uncompressed test
  output. It reads pages, media boxes, clip operators, path numbers, text operators, font widths and dash arrays,
  and needs no new dependency.
- **Tests:**
  - A: `backend/tests/test_dxf_writer.py`;
  - B: `test_pdf_writer.py`, `test_svg_writer.py`, `test_writers_agree.py`.
- **Docs:** `drawings.md` gains "DXF output" (A), and "PDF output" and "SVG output" (B).
- **`.github/workflows/ci.yml`** and **`CLAUDE.md`**: the `uv sync` lines gain `--extra pdf`, so the PDF tests run in CI
  and do not skip.

## Contract

1. **A — `write_dxf(composed_sheets, model_regions, path, *, time=None, cancel=None, symbols=None,
   layout_names=None) -> WriteReport`**, where `WriteReport(files, sheets, entities)`.
   - `symbols` maps a symbol name to its definition, since a composed sheet names its symbols only.
   - `layout_names` maps a sheet id to its layout name; T-220 passes `<number> <title>`. A sheet without one is
     named by its id. (Amended 2026-12-15, T-219 A.)
2. **A — The file.**
   - DXF release 2018 (AC1032).
   - Header:
     - `$INSUNITS` = 6 (metres), `$MEASUREMENT` = 1, `$PSLTSCALE` = 1, `$LTSCALE` = 1;
     - `$TDCREATE` and `$TDUPDATE` from `time`;
     - `$FINGERPRINTGUID` and `$VERSIONGUID` as uuid5 of the sheets' digests.

     So equal input and `time` give equal bytes.
3. **A — Model space.**
   - Each region's model items are written: a `crs` region at its CRS coordinates, a `local` region moved by its
     offset.
   - An item whose key was already written is skipped, so geometry that two viewports show is there once.
   - Paths are LWPOLYLINEs (closed when closed) in float64.
   - Fills:
     - a solid fill is a solid HATCH;
     - a hatch is a HATCH with a user-defined pattern (angle and spacing). The spacing is `spacing_mm · N / 1000`,
       for the N of the first viewport that shows the item.
   - An image is written beside the file as `<stem>_<n>.png` and placed by an IMAGE entity at its model frame. The
     PNG is listed in `files`. The IMAGE definition holds the PNG's bare file name, never a path.
4. **A — Paper space.** One layout per sheet, in sheet order.
   - Name: the sheet's entry in `layout_names`, with characters a layout name may not hold replaced, and kept
     unique without regard to case.
   - Page setup: the paper size in millimetres, no margins, plot scale 1:1.
   - Paper items:
     - paths as LWPOLYLINEs;
     - texts as TEXT with the text style `COYPU_REGULAR` or `COYPU_BOLD`, which names the bundled font by its bare file name, never a path. The
       height is the cap height (`Text.height_mm`), with the rotation and the alignment of `justify`;
     - symbols as one BLOCK per symbol name (in symbol millimetres) and INSERTs.
   - **A viewport with model items** becomes a VIEWPORT entity:
     - centre and size: the frame's;
     - view centre: in display coordinates, as AutoCAD stores it: `R(twist) · (the model point at the
       frame's centre + the region's offset)`, with the view target at the origin. Amended 2026-12-15 (F156): the
       unrotated model point showed the wrong place in a twisted viewport;
     - view height: `frame height · N / 1000`, so the scale is 1000/N paper millimetres per model metre;
     - twist: the angle that shows the model as the transform does (ADR 0023 §3);
     - locked, on the non-plotting layer `coypu.viewports`.

     Legend and schematic viewports have no VIEWPORT entity.
5. **A — Layers and pens.**
   - One DXF layer per drawing layer. Characters outside `[A-Za-z0-9_.-]` become `_`.
   - The pen sets the layer's true colour, line type, and lineweight: the nearest standard DXF lineweight, never
     below 0.05 mm.
   - An item whose pen differs from its layer's (a status convention) carries its own colour, lineweight and line
     type.
   - One LTYPE per style line type, with its pattern in paper millimetres; `$PSLTSCALE` keeps the dashes the same on
     paper in every viewport.
6. **A — Writing.**
   - The file is written to a temporary file in the target folder, then renamed. The server has already applied
     ADR 0010's path rules (T-220).
   - Cancel is checked every 1 000 entities. A cancelled write leaves no file: neither the target, nor a temporary
     file, nor an image.
7. **B — `write_pdf(composed_sheets, path, *, metrics, time=None, compress=True, cancel=None) -> WriteReport`.**
   - One file, one page per sheet, the page the paper size (mm · 72 / 25.4 points). Drawing happens under a scale to
     millimetres from the bottom-left, as paper space is.
   - Each viewport's model items are mapped to paper in float64, and drawn inside a clip path of its frame (saved and
     restored per viewport).
   - Paths:
     - the pen's width, colour, cap and join, and its dash pattern in mm;
     - a solid fill;
     - a hatch: a clip to the polygon, then lines across its bounds with `hatch_lines`' angle, spacing and phase.
   - Texts:
     - both faces are registered as TrueType, and embedded as subsets;
     - the font size is the em size (`height · units_per_em / cap_height`), at `text_origin`, with the rotation;
     - no kerning, no character spacing.
   - Symbols are expanded. Images are drawn into their frame on paper, under their viewport's clip and rotation.
   - Metadata: title (the set's name or the first sheet's title), subject (the sheet numbers), creator
     "COYPU Builder".
   - With `time`, reportlab's invariant mode is on and the dates are `time`, so equal input gives equal bytes.
   - reportlab is imported inside the function. Without the extra, the function raises `DrawingWriterUnavailable` with
     the key `drawing.pdf_unavailable`.
8. **B — `write_svg(composed_sheets, path, *, metrics, cancel=None) -> WriteReport`.**
   - One file per sheet. One sheet writes `path`; several write `<stem>-<sheet number><suffix>` in `path`'s folder,
     with characters a file name may not hold replaced.
   - Root: `<svg xmlns=… width="{w}mm" height="{h}mm" viewBox="0 0 {w} {h}">`, UTF-8, LF.
   - Paper y is flipped: `y_svg = h − y`, and rotations change sign.
   - One `<g id="layer-<name>" data-layer="<name>">` per layer, in the style's order.
   - A `<clipPath id="vp-<id>">` per viewport with model items, and their items in a group clipped by it.
   - Paths:
     - `<path d=…>` with absolute commands, numbers with 4 decimals;
     - stroke width, colour, dasharray, linecap and linejoin from the pen; `fill="none"` unless filled;
     - a hatch: a `<clipPath>` of the polygon and its lines.
   - Texts: `<text x y font-family="{family}, sans-serif" font-size="{em}" font-weight="400|700"
     style="font-kerning:none" xml:space="preserve">`, with a rotation transform and escaped content.
   - Images: `<image href="data:image/png;base64,…">`.
   - Equal input gives equal bytes.

## Acceptance criteria

1. **A — Valid file.**
   - `ezdxf.readfile` reads it.
   - `doc.audit()` reports no errors and fixes nothing.
   - The release is AC1032, and `$INSUNITS` is 6.
2. **A — True scale.** Every model-space vertex equals its item's model point plus its region's offset within
   1e-9 m.
3. **A — Viewports.**
   - `frame height / view height` equals 1000/N within 1e-12 relative.
   - For 20 model points per viewport, mapping them through the VIEWPORT entity's centre, height and twist gives the
     composer's paper point within 1e-6 mm.
4. **A — Paper.**
   - Each layout's paper size equals the sheet's within 0.01 mm.
   - Paper-space entities equal the composed paper items within 1e-9 mm.
   - Texts keep their content (Czech included), height, rotation and alignment.
5. **A — Once.** The piece shown at 1:1000 and 1:200 appears once in model space.
6. **A — Layers.** Every drawing layer exists with its pen's exact RGB colour and nearest lineweight. A dashed status
   item carries its line type.
7. **A — Bytes and cancel.**
   - Two writes with the same `time` are byte-identical.
   - A cancel during a 20-sheet write returns within 0.5 s and leaves no file.
8. **A — Budget.** 20 fixture sheets with 100 000 model vertices in total are written in at most 5 s (measured,
   reported).
9. **B — PDF structure**, read by `pdf_probe` from `compress=False` output:
   - the page count equals the sheet count, and each media box is the paper size within 0.01 mm;
   - there is one clip per viewport with model items;
   - there is one text operator per composed text;
   - both faces are embedded as subsets, with ToUnicode maps holding every Czech letter used;
   - dash arrays equal the line types.
10. **B — PDF geometry and text.**
    - For 50 sampled paths per sheet, the path numbers in the content stream equal the composer's paper points
      within 0.001 mm.
    - Text origins equal `text_origin` within 0.001 mm.
    - The advance widths in the embedded font's widths array give `text_width` within 0.01 mm.
11. **B — SVG.**
    - Each file parses (defusedxml in the tests).
    - `width` and `height` equal the paper in mm within 0.01.
    - There is one clip path per viewport with model items, and one group per layer used.
    - The coordinates, flipped, equal the composer's paper points within 0.0001 mm.
    - The text count equals the composed texts.
12. **B — Agreement.** On the same fixture sheet, the PDF, the SVG and the DXF's paper space give the same paper
    coordinates for the sampled paths within 0.001 mm.
13. **B — Bytes.** The PDF with a fixed `time` and the SVG are each byte-identical over two writes.
14. **B — Without reportlab.** With its import made to fail, `write_pdf` raises `DrawingWriterUnavailable` and its
    key; `write_dxf` and `write_svg` still work.
15. **B — Budget.** 20 sheets with 100 000 vertices: the PDF in at most 10 s, the SVGs in at most 5 s (measured,
    reported).
16. **Mutants:**
    - A: a view height of `frame height · 1000 / N`; a `local` region written without its offset; a twist of the
      wrong sign; random GUIDs left in the header;
    - B: SVG y not flipped; a PDF font size equal to the cap height; hatch lines not clipped; a clip that leaks into
      the next viewport.

    Each must be killed by a named test.

## Out of scope

- Native DXF dimensions, PDF optional content groups (layers), embedding the font in the SVG (ADR 0023 §7–§9).
- DXF releases other than 2018; reading the written files back into a project.
- Choosing files, sheets and formats, and the export job (T-220).

## Verification

The Phase 4 conventions in `docs/tasks/README.md` apply to every check below.

- From `backend/`: `uv sync --extra gis --extra pdf`, then the full backend suite (`uv run pytest`).
- `ruff check` and `ruff format --check` on `. ../tools`, `check_deps.py`, and `gen_protocol_docs.py --check`
  when the protocol changed.
- The written DXF of the true-scale test reopened by `ezdxf.readfile` and checked by ezdxf's `audit()`.
- `tools/make_golden.py` only when the task adds a golden; any other golden change is a finding.

## Report back

Deviations from the contract first, each with its reason; files changed outside the deliverables;
each acceptance criterion with its evidence (a test name or a measured number); the composition times
against ADR 0023's budgets; the mutant table.
