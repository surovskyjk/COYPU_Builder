# 25. Drawings

[Contents](index.md) · [Česky](../cs/25-drawings.md)

Builder draws the design on paper sheets: plans along the alignment, the profile with its bands, cross-sections,
details and a schematic. The backend composes each sheet from the design and the project, and writes the files.
The app shows the sheets exactly as the backend composed them: it never moves a line or a label itself, so what
you see on the page is what the PDF, DXF, SVG and PNG files hold.

## The Drawings tab

The **Drawings** tab is the last tab of the ribbon. It holds:

| Control | What it does |
|---|---|
| **Sheets** (Ctrl+Shift+P) | Shows the Sheets page in place of the 3D view, or the 3D view again. The button stays pressed while the page is shown. |
| **Generate set…** | Makes a sheet set of an alignment's drawings from a drawing set definition (see below). |
| **New sheet** | Adds an empty sheet to the set of the selected sheet, with a sheet template and a drawing style you choose. |
| **Export…** | Writes the selected sheets, or the whole set, as PDF, DXF, SVG or PNG files (see below). |
| **Model as DXF…** | Writes the model itself, not a sheet, as a DXF ([chapter 9](09-file-formats.md#the-model-as-a-dxf)). |
| **Import template…** | Reads a sheet template, a drawing style or a drawing set definition from a YAML file. |

## The Sheets page

While the page is shown it takes the 3D view's place: the view stops drawing, its keys do nothing, and the
cards that float over it (the base-map labels, the readouts, the Output and Measure panels, the Diagnostics
legend and, with the panels over the 3D view, the cards beside the Layers and Inspector cards) are hidden until the view is
back. The ribbon, the Layers and Inspector panels and the status bar stay. With the panels over the 3D view the page fills
the window under the floating cards, and the paper keeps clear of them.

The page has four parts:

- **The sheet list**, on the left: each sheet set with its sheets in order, each sheet as its number and
  title. An icon at the end of the row marks a sheet with labels that could not be placed (a warning), or one not yet
  composed for the project as it is now (a grey clock), such as every sheet of a set just generated but the one
  shown; its tooltip gives the count. Drag the list's right edge to change its width.
  Double-click a sheet, or press Enter on it, to show it. **Sheet menu ▾** above the list and a right-click on
  a row open the menu: **New set…**, **New sheet…**, **Rename…**, **Delete…**, **Move up**, **Move down** and
  **Title block…** for the set of the selection (see The set's title block below). Dragging a sheet onto
  another moves it there. Each of these is one step of the history, so Ctrl+Z takes it
  back.
- **The sheet**, in the middle, on white paper. The mouse wheel zooms about the pointer; the middle button, or
  Space with the left button, pans.
- **The toolbar** above the sheet: **Fit** (Ctrl+0) frames the whole sheet, **100 %** shows it at its printed
  size, and **−** and **+** (Ctrl+- and Ctrl+=) zoom out and in. The percentage is the printed size's. **Edit
  sheet ▾** edits the sheet (see Editing a sheet below).
- **The issues strip** under the sheet: the sheet's number, title and paper, the labels the composer could not
  place, and the issues it met, for example a viewport whose content does not fit.

A sheet shown for the first time is framed with Fit. While the backend composes a sheet the page says so; a
sheet it has composed before shows at once. After an edit or an undo the shown sheet is composed again, and the
other sheets get their clock until you show them. Showing another sheet while one is being composed stops the
first.

Thin lines are drawn one pixel wide when the zoom is small, and text smaller than about a pixel and a half is
left out until you zoom in; the files always hold every line and every text.

## Generating a set

**Generate set…** asks for:

- **Drawing set**: the definition of the sheets to make. Builder ships an example in two languages, **Example
  drawing set in English (built-in)** and **Example drawing set in Czech (built-in)**; the dialog starts with the one in
  the interface's language. It has a cover, plans along the alignment, plans per construction stage, the profile, cross-sections,
  details at the platforms and a schematic. A kind of sheet the design has nothing for, such as stages,
  cross-sections or platforms, is left out. Imported definitions are marked **imported**.
- **Alignment**: a design of the active variant. An imported alignment has no design until you start one (see
  [Starting a design](13-starting-a-design.md)).
- **From** and **To**: the range in stations, such as `13.306` or `13306 m` (chapter 3). The range starts as the whole design and must lie within it.
- **Name**: the set's name; empty uses the name the definition gives.
- **Add an index sheet**: puts a sheet after the cover with the list of the set's sheets, the project data and a
  key plan, on which each plan sheet's frame carries that sheet's number. The index follows the set by itself when
  you rename, add or move a sheet. A set of more sheets than its paper can list gets a larger index sheet. A set
  generated again keeps the index it has.

**Generate** makes the set in one step of the history, named after the set, and lists what the plan met, for
example a stretch where no ground is known, or a detail drawn at a smaller scale than its definition asks
because it would not fit the sheet. The first sheet of the set is then shown on the page.

Each sheet gets an identification number, its code, from the definition's numbering, such as `D-001`. A code
is used once in a variant: when another set of the variant already has codes with the same prefix, the new set
goes on after the highest of them, so a second set of profiles is `P-004`, `P-005` and so on after `P-001` to
`P-003`. A sheet whose code you change to one another sheet has is refused, and the message names the code. The
DXF names each layout by its sheet's code.

## Exporting

**Export…** writes files from the backend's compositions:

- **Sheets**: the sheets selected in the list (Ctrl+click adds a sheet, Shift+click a run of them), or the whole
  set of the selected sheet.
- **Formats**: PDF (one page per sheet), DXF (a drawing at true scale with one layout per sheet), SVG and PNG
  (one file per sheet). Each format you tick is one export, in turn. A PNG is a picture at 150, 300 or 600 dots
  per inch, chosen beside it; 300 suits a report, 600 a print. The pictures of a set are drawn several at a time,
  and the progress counts them.
- **Save to**: the full path of the file. Each format takes its own extension. Several SVG or PNG sheets are written
  beside the path as `plan-1.svg`, `plan-2.svg` and so on.
- **Replace existing files**: without it, an export that would replace a file is refused and names the file.

While an export runs its progress is shown, and **Cancel** stops it: a cancelled export writes no file, and the
formats not yet started are not started. When the exports end, the dialog lists the files written, and **Open
folder** opens their folder in the system's file manager.

## The cadastre and the parcels on a plan

A plan viewport can draw imagery, an online map and base-map records beneath the design. In the viewport's options
dialog, **Base map under the design** draws the imagery the project holds.

A drawing set definition or a recipe can also name the sources one by one, with two options that have no field in the
dialog. Each takes source ids, separated by commas:

- **`base_map_sources`**: imagery sources, such as the ČÚZK cadastral map, drawn at the sheet's print
  resolution. Each request is at most 4096 pixels a side, so a large viewport is asked in parts, and a sheet
  waits at most 60 s for them. When the service does not answer, the sheet is drawn without the map, and its
  issues strip says `drawing.basemap_unavailable`.
- **`basemap_records`**: base-map sources, such as the ČÚZK parcels or a DXF survey map, drawn in the style's
  layers: `basemap.parcels` for the boundaries and `basemap.parcel_numbers` for the numbers. An attached drawing
  is drawn on layers of its own, `basemap.dxf.` and the name of its layer.

The dialog lists the project's drawings under **Drawings under the design**: tick a drawing,
then the layers to show, one grey or the drawing's own colours, and a factor on the width of its lines.

The map and the records are drawn first, so the tracks and the corridor lie over them, in PDF, DXF and SVG
alike. The attribution of every source drawn is printed along the viewport's lower edge.

## Editing a sheet

**Edit sheet ▾** on the toolbar edits the sheet shown:

- **Sheet properties…** opens the sheet's title-block fields and its revision rows. The fields the template
  leaves to you (the legal owner, the identification number, the approver, the creator, the document type, the
  checker) are edited; the fields Builder derives (the title, the number, the newest revision and its date, the
  set) are shown beside them, read-only. **Add revision** appends a row dated today, numbered after the last;
  each row holds its revision, its date as YYYY-MM-DD, a description and its author, and **Remove** takes it
  out. The newest row is the last; the revision table and the title block read it. **Apply** writes the sheet
  in one step of the history.
- **Viewport options…** edits one viewport of the sheet, chosen in its list (the selected one in Arrange
  mode). The left column holds the view:
  - the **Kind** of a legend or a notes viewport, which may become the other (a viewport with model content
    keeps its kind: delete it and add another);
  - the **Alignment** it draws and its range, **From station** and **To station**, or the **Station** of a single section. **Fit range** appears while the sheet's issues
    say the content overflows the frame, and ends the range where the composer says it still fits;
  - the **Orientation** of a plan or a detail: along the alignment, north up, or at an angle in degrees;
  - the **Scale** 1:N with its presets (1:50 to 1:5000, or any other), with a warning when 1:N is not one of
    the preferred scales (1, 2 or 5 times a power of ten; the sheet's issues say so too, and the scale is kept);
  - a profile's **Vertical scale** (1:50, 1:100, 1:200 or 1:500);
  - and a notes viewport's text.

  The right column holds the content:
  - for a plan and a detail, the **Base map** under the design and the **Context** (buildings, vegetation,
    water);
  - for a table, what it lists and its columns (see Tables below);
  - **In the sheet's legend**, off to leave the viewport's content out of the legend;
  - the **Layers** of the sheet's style, all ticked to draw every one; the **Statuses** drawn (existing, new,
    modified, to be removed); and the **Stage**, every stage, only one, or up to one;
  - and the **Hidden labels**, each with **Show**, which draws it again at once.

  **Apply** sends only what changed, as one step of the history.
- **Title block of the set…** opens the title block of the shown sheet's set (see below).
- **New viewport ▸** adds a plan, a profile, a cross-section, a detail, a legend, notes, a table or a key plan:
  drag its rectangle on the sheet (below). A plan or a profile draws the selected alignment's whole range, or the alignment of the
  sheet's first plan; a cross-section or a detail lies at the middle station of the sheet's first plan. A new
  notes viewport or table opens its options.
- **Dimension ▸** places a dimension on a plan viewport (below).
- **Mark ▸** draws a revision cloud, a detail callout or a note with a leader (below).
- **Arrange viewports and labels** turns Arrange mode on or off.

### Arranging viewports and labels

Arrange mode edits the sheet on the paper. It is off until you turn it on, and it ends when the Sheets page
hides. While it is on, a hint under the sheet says what a click does; a sheet that fills the page makes room
for it. Panning and zooming work as
before: the wheel, the middle button, and the left button with Space held.

![Arrange mode on a plan sheet: the plan viewport selected, its outline and its eight handles in blue, and the hint along the bottom](../img/25-arrange.png)

- **A click** selects the frame under the pointer (the one drawn on top first), and shows its outline and its
  handles. **A double click** opens its options. **A right click** opens a menu with **Viewport options…** and
  **Delete viewport…**.
- **A drag** of the frame moves it, and a drag of a handle resizes it. Only the outline moves while you drag:
  the sheet is composed again when you let go. **Esc** cancels the drag, and a click that does not drag moves
  nothing.
- **Snapping.** An edge that comes within 3 mm of another frame's edge, the sheet frame or the title block
  snaps to it; otherwise the frame steps by 5 mm on the paper. Hold **Shift** for 1 mm steps, or **Alt** to
  snap nothing.
- **Delete** asks you to confirm, naming the viewport, and removes it.
- **New viewport ▸** turns the mode on: drag the new viewport's rectangle on the paper.

![The Viewport options of a plan: the view on the left, with its range in metres, its orientation and its scale; the layers, the statuses, the stage and the hidden labels on the right](../img/25-viewport-options.png)

**Dimensions.** Choose the kind in **Dimension ▸**: horizontal, vertical, aligned, radius, angle, offset from a
track, or station. Click its points on a plan viewport: one for a radius or a station, three for an angle (the
vertex first), two for the others. Each click snaps to a key point, a vertex or a line of the drawing within
2 mm (hold **Alt** to snap nothing), and the point is marked. The composer keeps the point on the model, on the
track where one passes, so the dimension follows the track when the design changes. After the last point, move
the pointer to place the dimension line, and click. The kind stays chosen for the next dimension; **Esc** ends
it. A click on a dimension selects it: **Delete** removes it, and its right-click menu holds **Dimension
text…**, where `<>` stands for the value and an empty text shows the value alone.

![An aligned dimension being placed between two key points of a plan: the points are marked, and the dimension line follows the pointer](../img/25-dimension.png)

**Labels.** Drag a label to move it. The sheet keeps its place relative to the point it labels, so it stays
there when the sheet is composed again. A moved label is drawn exactly where you dropped it, and the other
labels make room for it. Where it overlaps another label or a drawn item, the sheet's issues say so. Its
right-click menu holds **Hide label**, which leaves it out of the
sheet, and **Reset label**, which puts it back where the composer places it. A hidden label is listed under
**Hidden labels** in the viewport's options, with **Show**; it is not counted among the labels the sheet could
not place.

![A label being dragged on a plan: its box follows the pointer, with a dashed line to the point it labels](../img/25-label-drag.png)

**Marks.** A mark lies on the sheet itself, over the viewports, so it stays where you put it when a viewport moves.
Choose it in **Mark ▸**:

- **Revision cloud**: drag a rectangle around what the revision changed. The cloud names the sheet's latest
  revision in a triangle; its own dialog can name another.
- **Detail callout**, a rectangle or a circle: drag it around the detail, then choose the sheet that draws it and
  the viewport there. The callout reads, for example, `1 / 12`: the detail 1 on the sheet 12. When that sheet is
  deleted the callout shows a question mark and the sheet's issues say so.
- **Note with a leader**: press at the point the note is about, drag to where its text stands, and write it.

The text of a note or a callout that would cross a line of another mark is drawn beside its place, up to 23 mm away,
with its leader. A chainage label with no room beside its tick stands farther out with a leader to it.
The labels of the sheet keep clear of its marks. A label with no other free place stays where it was, and the
sheet's issues say which label crosses a mark.

A click selects a mark. Drag its outline to move all of it, or its text to move the text alone; the leader follows.
A double click, or **Edit mark…** in its right-click menu, opens what it says, and **Delete** removes it.

Each edit, a move, a resize, a new or deleted viewport, a dimension, a mark or a label, is one step of the history:
**Undo** takes it back, and the sheet is composed as it was before.

### Tables

A table viewport lists data of the project on the sheet. Its options say what it is a **Table of**:

| Table of | What it lists |
|---|---|
| **Alignment elements** | The straights, transitions and arcs of the range, with their stations, lengths, radii, cant and coordinates |
| **Key points**, **Profile points** | The points where the elements meet, and the points of the profile |
| **Junctions**, **Structures**, **Objects** | Those of the variant, or with **Only on one track, in a range** those along a track |
| **Quantities** | The quantities computed last, summed to a level of the work breakdown; the table does not compute them |
| **Land parcels crossed** | The parcels the corridors cross, with their areas |
| **Project data**, **Sheets of the set** | The title block's values, and the set's sheets, as on an index sheet |

**Heading** replaces the table's own. Under **Columns**, tick the columns to show, and set their order with **Move
up** and **Move down**. A table too long for its viewport goes on in a second block beside the first; when that does
not suffice, its last line says how many rows are left out, and so do the sheet's issues. Make the viewport larger,
or add a second table over another range.

![A plan sheet with a revision cloud of the revision B, and under it a table of the alignment's elements](../img/25-table-marks.png)

## The set's title block

**Title block of the set…** (also **Title block…** in the list's menu) fills the title block once for every
sheet of a set. It lists the fields the set's templates leave to you, each once, and the **Date of issue
(YYYY-MM-DD)**, which a sheet with no revision row shows; the identification number is each sheet's own and is
not listed. Each field shows the set's value. Builder fills nothing in for you: a field you leave empty stays
empty. **Apply** writes the set's values in one step of the history, and every sheet of the set is composed
again with them.

A sheet's own value, from **Sheet properties…**, wins over the set's; a sheet whose field is empty shows the
set's. A mandatory field that neither the sheet nor its set gives is listed in the issues strip, and an export
lists it once for the set with the number of its sheets that lack it, for example "the title block's field
Approved by (approved_by) has no value on 26 of the set's sheets (Scenario 1 drawings)". The issues strip of a
sheet says "has no value on this sheet".

## What a sheet shows

Each sheet follows the drawing standards in the way its template and style say:

- **The legend** lists what the sheet's viewports draw: one row for each status, each layer drawn (a sample
  of its pen and its name), each hatch (a swatch) and each symbol, in the style's order. It fills the
  template's legend place beside the title block, or a legend viewport. The cover of a generated set lists the
  whole set. The frame, the title block, the annotation and the sheet's marks are never listed.
- **Notes** are a viewport of text: paragraphs are separated by an empty line, and a line that starts with
  `- ` or `1. ` is a list item, whose following lines hang under its text. The text is wrapped to the
  viewport's width. Text that does not fit is cut at a line, and the issues strip says how many lines were cut.
  The example drawing set gives its first plans notes in the template's notes place.
- **Hatches** follow the content: ballast, the formation layer, concrete, reinforced concrete (a bridge's deck,
  its piers and abutments), soil, rock, water and timber, each with its own pattern, beside cut and fill.
- **Structures** are drawn on a plan as closed outlines on their own layers, hatched by their material and
  listed in the legend: a bridge's deck, a tunnel's or a cut-and-cover box's footprint, a retaining wall and a
  noise wall with their thickness, and an underpass's box. A tunnel's outline is dashed, as it lies underground.
- **Match lines** mark where a plan sheet meets the next one. The line crosses the corridor's band, its widest
  section and 10 m either side, and runs on only as far as its label, which names the adjoining sheet by its
  code.
- **Details** are drawn at their definition's scale when they fit the sheet; a detail too large for it takes
  the next smaller preferred scale at which it fits (1:500 after 1:200), and the set's issues say so.
- **Sheet marks**: centring marks at the middle of each side, a grid of 50 mm zones with numbers along the top
  and bottom and letters along the sides, and fold marks for folding the sheet to A4 with the title block on
  top. A4 sheets have no fold marks.
- **The title block** gives each field a small caption and its value. A field the template marks as mandatory
  and that has no value is listed in the issues strip; the sheet is still drawn. Every built-in template prints
  the sheet's code as its identification number and the sheet's place in its set as **Sheet** (`3/26`). A title
  too long for one line is wrapped to two lines, at a smaller size if it must, before it is cut.
- **Text and lines** use the standard sizes: text heights of 1.8, 2.5, 3.5, 5, 7, 10, 14 and 20 mm, line widths
  from 0.13 to 2 mm, and dashes and gaps in proportion to the line's width (a dashed 0.5 mm line has 6 mm
  dashes and 1.5 mm gaps). A style with a pen off the series is loaded with the nearest width, and a sheet of
  that style says so.

The PDF holds one layer for each drawing layer, named as the legend names it, which a PDF viewer can show or
hide. A layer the style marks as not plotted is shown on screen and left out when printed. The base map lies
under everything, and where no imagery is held the paper shows through.

## Templates and drawing sets

**Import template…** reads a YAML file: a sheet template (the paper, the frame, the title block and its fields),
a drawing style (pens, line types, text sizes) or a drawing set definition. The definition is stored in the
project and offered in **Generate set…** and **New sheet**. When the file cannot be read, the message names the
line and the column where reading stopped.

---

Previous: [Quantities and cost](24-quantities-and-cost.md) · [Contents](index.md) · Next: [IFC](26-ifc.md)
