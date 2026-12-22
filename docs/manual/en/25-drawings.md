# 25. Drawings

[Contents](index.md) · [Česky](../cs/25-drawings.md)

Builder draws the design on paper sheets: plans along the alignment, the profile with its bands, cross-sections,
details and a schematic. The backend composes each sheet from the design and the project, and writes the files.
The app shows the sheets exactly as the backend composed them: it never moves a line or a label itself, so what
you see on the page is what the PDF, DXF and SVG files hold.

## The Drawings tab

The **Drawings** tab is the last tab of the ribbon. Its **Sheets** group holds:

| Control | What it does |
|---|---|
| **Sheets** (Ctrl+Shift+P) | Shows the Sheets page in place of the 3D view, or the 3D view again. The button stays pressed while the page is shown. |
| **Generate set…** | Makes a sheet set of an alignment's drawings from a drawing set definition (see below). |
| **New sheet** | Adds an empty sheet to the set of the selected sheet, with a sheet template and a drawing style you choose. |
| **Export…** | Writes the selected sheets, or the whole set, as PDF, DXF or SVG files (see below). |
| **Import template…** | Reads a sheet template, a drawing style or a drawing set definition from a YAML file. |

## The Sheets page

While the page is shown it takes the 3D view's place: the view stops drawing, its keys do nothing, and the
cards that float over it (the base-map labels, the readouts, the Output and Measure panels, the Diagnostics
legend and, in the Sandbox style, the cards beside the Layers and Inspector cards) are hidden until the view is
back. The ribbon, the Layers and Inspector panels and the status bar stay. In the Sandbox style the page fills
the window under the floating cards, and the paper keeps clear of them.

The page has four parts:

- **The sheet list**, on the left: each sheet set with its sheets in order, each sheet as its number and
  title. A second column counts the labels that could not be placed, and a grey dot marks a sheet not yet
  composed for the project as it is now, such as every sheet of a set just generated but the one shown.
  Double-click a sheet, or press Enter on it, to show it. **Sheet menu ▾** above the list and a right-click on
  a row open the menu: **New set…**, **New sheet…**, **Rename…**, **Delete…**, **Move up** and **Move down**.
  Dragging a sheet onto another moves it there. Each of these is one step of the history, so Ctrl+Z takes it
  back.
- **The sheet**, in the middle, on white paper. The mouse wheel zooms about the pointer; the middle button, or
  Space with the left button, pans.
- **The toolbar** above the sheet: **Fit** (Ctrl+0) frames the whole sheet, **100 %** shows it at its printed
  size, and **−** and **+** (Ctrl+- and Ctrl+=) zoom out and in. The percentage is the printed size's.
- **The issues strip** under the sheet: the sheet's number, title and paper, the labels the composer could not
  place, and the issues it met, for example a viewport whose content does not fit.

A sheet shown for the first time is framed with Fit. While the backend composes a sheet the page says so; a
sheet it has composed before shows at once. After an edit or an undo the shown sheet is composed again, and the
other sheets get their dot until you show them. Showing another sheet while one is being composed stops the
first.

Thin lines are drawn one pixel wide when the zoom is small, and text smaller than about a pixel and a half is
left out until you zoom in; the files always hold every line and every text.

## Generating a set

**Generate set…** asks for:

- **Drawing set**: the definition of the sheets to make. Builder ships an example, **Example drawing set
  (built-in)**: a cover, plans along the alignment, plans per construction stage, the profile, cross-sections,
  details at the platforms and a schematic. A kind of sheet the design has nothing for, such as stages,
  cross-sections or platforms, is left out. Imported definitions are marked **imported**.
- **Alignment**: a design of the active variant. An imported alignment has no design until you start one (see
  [Starting a design](13-starting-a-design.md)).
- **From** and **To**: the range in absolute stations, in metres. The station in the project's own format is
  shown beside each field. The range starts as the whole design and must lie within it.
- **Name**: the set's name; empty uses the name the definition gives.

**Generate** makes the set in one step of the history and lists what the plan met, for example a stretch where
no ground is known. The first sheet of the set is then shown on the page.

## Exporting

**Export…** writes files from the backend's compositions:

- **Sheets**: the sheets selected in the list (Ctrl+click adds a sheet, Shift+click a run of them), or the whole
  set of the selected sheet.
- **Formats**: PDF (one page per sheet), DXF (a drawing at true scale with one layout per sheet) and SVG (one
  file per sheet). Each format you tick is one export, in turn.
- **Save to**: the full path of the file. Each format takes its own extension. Several SVG sheets are written
  beside the path as `plan-1.svg`, `plan-2.svg` and so on.
- **Replace existing files**: without it, an export that would replace a file is refused and names the file.

While an export runs its progress is shown, and **Cancel** stops it: a cancelled export writes no file, and the
formats not yet started are not started. When the exports end, the dialog lists the files written, and **Open
folder** opens their folder in the system's file manager.

## The cadastre and the parcels on a plan

A plan viewport can draw an online map and base-map records beneath the design. Its options take source ids,
separated by commas:

- **`base_map_sources`**: imagery sources, such as the ČÚZK cadastral map, drawn at the sheet's print
  resolution. Each request is at most 4096 pixels a side, so a large viewport is asked in parts, and a sheet
  waits at most 60 s for them. When the service does not answer, the sheet is drawn without the map, and its
  issues strip says `drawing.basemap_unavailable`.
- **`basemap_records`**: base-map sources, such as the ČÚZK parcels or a DXF survey map, drawn in the style's
  layers: `basemap.parcels` for the boundaries, `basemap.parcel_numbers` for the numbers and `basemap` for any
  other record.

The map and the records are drawn first, so the tracks and the corridor lie over them, in PDF, DXF and SVG
alike. The attribution of every source drawn is printed along the viewport's lower edge.

## Templates and drawing sets

**Import template…** reads a YAML file: a sheet template (the paper, the frame, the title block and its fields),
a drawing style (pens, line types, text sizes) or a drawing set definition. The definition is stored in the
project and offered in **Generate set…** and **New sheet**. When the file cannot be read, the message names the
line and the column where reading stopped.

---

Previous: [Quantities and cost](24-quantities-and-cost.md) · [Contents](index.md) · Next: [IFC](26-ifc.md)
