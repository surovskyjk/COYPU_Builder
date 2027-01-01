# 9. File formats

[Contents](index.md) · [Česky](../cs/09-file-formats.md)

This chapter lists the files COYPU Builder reads and writes.

## Overview

| Extension | What it is | Produced by | Read by Builder | Written by Builder |
|---|---|---|---|---|
| `.coypub` | COYPU Builder project | COYPU Builder | **Open…**, **Recent**, `--project` | **Save**, **Save As…** |
| `.coypu` | COYPU project with alignment and simulated runs | COYPU | **Open run…**, `--project` | — |
| `.xml` | LandXML 1.2 alignment | COYPU Feeder, COYPU, other design software | **New** › **From LandXML**, `--project`, `inspect`, `envelope`, `cuzk` | the commands `landxml export` and `export --landxml` ([chapter 8](08-command-line-tools.md)) |
| `.tif`, `.tiff` | GeoTIFF height grid (terrain) or georeferenced image (imagery) | survey offices, GIS software, ČÚZK DMR 4G | **Import…** | — |
| `.las`, `.laz` | LAS point cloud (terrain) | laser scanning, ČÚZK DMR 5G | **Import…** | — |
| `.xml`, `.landxml` | LandXML surface (TIN terrain) | design software | **Import…** | — |
| `.jpg`, `.jpeg`, `.png` + world file | georeferenced image (imagery) | GIS software, ČÚZK orthophoto | **Import…** | — |
| `.zip` | any of the terrain files or images above, packed; ČÚZK map sheets | ČÚZK, you | **Import…** | `cuzk download` saves ČÚZK sheets |
| `.wmts` | descriptor of the ČÚZK orthophoto service | COYPU Builder (in its cache) | **Import…** | the online source **ČÚZK ortofoto (WMTS)** |
| `.dxf` | DXF drawing: a base map (lines, points, texts) or a survey (points and breaklines) | CAD software, COYPU Builder | **Import…**, or drop it on the window | **Export…** (sheets), **Model as DXF…** |
| `.wms`, `.parcels` | descriptors of the ČÚZK cadastral map and parcels | COYPU Builder (in its cache) | **Import…** | the online sources of the same names |
| `.gpkg` | GeoPackage: buildings, vegetation, water | GIS software | **Import…** | — |
| `.geojson`, `.json`, `.shp` | GeoJSON or Shapefile: buildings, vegetation, water | GIS software | **Import…** | — |
| `.osm` | OpenStreetMap data (OSM XML): buildings, vegetation, water | OpenStreetMap | **Import…** | — |
| `.gml`, `.xml`, `.json` | CityGML, INSPIRE or CityJSON buildings | survey offices | **Import…** | — |
| `.ifc` | IFC 4.3: alignments to design from; any model as context | BIM software, COYPU Builder | **Import IFC alignments…**, **New**, **Import…** | **Export IFC…** ([chapter 26](26-ifc.md)) |
| `.gltf`, `.glb`, `.obj` | 3D model of one object, for the library | 3D modelling software | **Import…** on the **Model** tab ([chapter 18](18-library-and-placement.md#importing-a-model)) | **Export glTF…** on the **Model** tab ([chapter 26](26-ifc.md#exporting-gltf)), and the command `export --gltf`, write the scene |
| `.pdf`, `.svg`, `.png` | drawing sheets; pictures and video frames | COYPU Builder | — | **Export…** on the **Drawings** tab ([chapter 25](25-drawings.md#exporting)), the **Output** mode ([chapter 28](28-presentation-and-output.md)) |
| `.csv` | a design's PIs and VPIs; quantities and cost | you, COYPU Builder | **Import CSV…** ([chapter 13](13-starting-a-design.md#importing-and-exporting-csv)) | **Export CSV…**, **Export report…** |
| `.xlsx` | quantities and cost | COYPU Builder | — | **Export report…** ([chapter 24](24-quantities-and-cost.md#exporting-a-report)) |
| `.bcf`, `.bcfzip` | review topics | BIM software, COYPU Builder | **Import BCF…** | **Export BCF…** ([chapter 27](27-review-topics.md)) |
| `.yaml`, `.yml`; a folder or `.zip` of them | definitions: rule packs, sections, families, items, templates, price lists; catalogue packs | you | the import command of each kind, **Import pack…** ([chapter 33](33-catalogue-packs.md)) | — |
| `.geojson`, `.json` | corridor envelope | COYPU Builder | `cuzk --envelope` | **Export envelope…**, `envelope` |
| `.shp` (+ `.shx`, `.dbf`, `.prj`, `.cpg`) | corridor envelope as a Shapefile | COYPU Builder | `cuzk --envelope` | **Export envelope…**, `envelope` |
| `cuzk_manifest.json` | list of downloaded ČÚZK sheets with checksums | `cuzk download` | `cuzk download` | `cuzk download` |
| `settings.cfg` | client settings | COYPU Builder | at start | when a setting changes |
| `config.toml` | backend configuration (optional) | you | at start of the backend | — |
| `backend-<pid>.json` | record of a running backend | the backend | the client, the start script | the backend |

## `.coypub` — COYPU Builder project

One file is one SQLite database. It holds:

- the project's coordinate system and Project Base Point;
- the alignments with their geometry, names, modes and the idealised-profile flag;
- the designs, junctions, structures, objects, sheets and the rest of your work, with the variants, the stages and the
  history;
- the definitions the project uses, such as its rule packs, sections and families;
- the imported runs with their stops, and the trains. Runs computed in Builder are not saved; compute them again;
- for every source imported from files: its settings, its provenance (file names, checksums, licence,
  attribution) and a copy of the imported files themselves, so the project opens on another computer. A linked source
  has a relative link in place of the copy, never the path of a folder on your computer
  ([chapter 38](38-working-in-a-team.md));
- for every online source: its settings only. Opening the project reads the same files from the cache, or fetches
  the data again when they are no longer there;
- the visibility (eye) of each source.

The file is written to a temporary file beside the target first and then replaces the target, so an
interrupted save leaves the old file intact. A file written by a newer COYPU Builder is refused; a file from an
older version is upgraded in a copy when it is opened, and the file on disk changes only when you save. One
project file holds at most 256 sources.

## `.coypu` — COYPU project

A ZIP archive written by COYPU (format versions 1 and 2). Builder reads three kinds of entry from it: the project data
(`project.json`), the dataset entry `karto/dataset.json` when it is present, and the embedded LandXML alignment
(`assets/*.xml`). From these it takes the alignment (the optimised one when COYPU optimised
it and the data passes the consistency checks), the simulated runs (time, station and speed), the stops with
their dwell times, the vehicles and the settings a run is computed with. Builder never writes `.coypu` files and does not change the
file it opened.

## LandXML alignment (`.xml`)

Builder reads and writes LandXML 1.2 with `Alignment`, `CoordGeom` (`Line`, `Curve`, `Spiral`), `Profile` / `ProfAlign` and `Cant`.
The rules for coordinates, stations, cant and the coordinate system are in
[chapter 3](03-projects-and-alignments.md#what-builder-reads-from-landxml).

## Terrain and imagery files

| Format | Notes |
|---|---|
| GeoTIFF raster | The heights are read from band 1; a no-data value can be set at import. Several sheets form one source. |
| LAS / LAZ point cloud | Classes of points can be chosen at import. The points are triangulated. |
| LandXML surface | A TIN (`Surface` with points and faces). |
| Georeferenced image | 1, 3 or 4 bands. The position comes from the GeoTIFF itself or from a world file (`.tfw`, `.tifw`, `.jgw`, `.jpgw`, `.pgw`, `.pngw`, `.wld`). |
| ČÚZK orthophoto sheet | A `.zip` as ČÚZK distributes it (a JPEG with its world file), recognised by the sheet code at the start of its name. |

The coordinate system of a file must either be declared in the file or chosen in the import dialog. Heights are
never converted.

## DXF drawings (`.dxf`)

A DXF file imports as one of two kinds, chosen in the import dialog:

- **Base map** — the drawing's lines, points and texts are drawn over the view, one DXF layer at a time. A
  base map is shown on the terrain when the project has terrain and the file has no Z heights.
- **Survey** — the points and the breaklines become a terrain surface. A survey needs at least three points.
  Breaklines add their vertices to the surface; they are not enforced as constraints, so a triangle can cross
  one, and the import says so in a warning.

The import dialog's DXF options are:

| Option | What it does |
|---|---|
| Drawing unit | Metres per drawing unit. `0` reads the unit the file declares; a file that declares none is read as metres, with a warning. |
| Coordinate order | Auto, East–North or North–East, as for the other formats. |
| Heights | *Automatic* (drape on the terrain when the project has terrain and the file has no Z), *From the file's Z*, *Drape on the terrain*, or *Flat* with one height. |
| Label attribute | The block attribute whose value labels a point. Labels show the 2,000 nearest to the camera, within 300 m. |
| Height attribute | For a survey: the block attribute that gives a block's height. Blank uses the block's Z. |
| Layers, clip | As for the other formats. |

Each DXF layer of a base map has its own eye in the Layers panel. A hidden layer is kept with the source and is
hidden again after the project is saved and reopened; the eye is undone like any other change.

A DXF file is refused, naming the reason, when:

- it is a DWG file (save it as DXF first);
- a block is nested more than 16 levels deep, or a block contains itself;
- it is larger than the import limit, or it has more primitives than the limit allows.

A damaged DXF file is repaired where the reader can, and the import reports how many repairs it made.

### Attaching a drawing

Drop a `.dxf` on the window, or choose it with **Import…**. The settings show a preview: the drawing in plan with
the project's alignments over it, how far it lies from them, and its layers with their colours and counts. Tick
the layers to load. A drawing declares no coordinate system, so the form starts with the project's. A distance of
many kilometres means a wrong coordinate system, axis order or drawing unit; change it and the preview follows.

![The import settings with the preview of a drawing](../img/09-dxf-preview.png)

When the file changes on disk, its row in the Layers panel says *changed on disk*. Right-click the row and choose
**Refresh from the file** to read it again with the same settings, or **Re-import…** to take another file. A
project opened from its file finds an embedded drawing where it was on this computer; on another computer, use
**Re-import…**. A linked drawing is found by its link ([chapter 38](38-working-in-a-team.md)).

A drawing in the wrong place can be moved: right-click its row and choose **Move by points…**. Click a point of
the drawing, then the place where it belongs, and do the same for a second point. The drawing is shifted, turned
and scaled; **Keep the drawing's size** leaves the scale out, and Enter after the first pair only shifts it. A
refresh keeps the move.

An attached drawing can lie under a plan on a sheet
([chapter 25](25-drawings.md#the-cadastre-and-the-parcels-on-a-plan)).

### A design from a drawn line

Right-click the drawing's row in the Layers panel and choose **Make a design from a line…**, then click the line
in the 3D view. The dialog lists the straights and the arcs it was read as, and the largest distance between the line
and the design, which is drawn over it. Raise the tolerance for a line drawn by hand. **Make design** adds an
ordinary design, which one undo removes. A transition curve is read as arcs, not as a transition.

### The model as a DXF

**Model as DXF…** on the **Drawings** tab writes the whole variant, or a stretch of one track, in true
coordinates in metres, as a plan or with heights. The dialog lists the layers with their names and colours, and
each can be renamed or switched off. Alignments are lines and arcs, and objects are blocks with their name, type
and station as attributes. Contours and terrain triangles are off until you tick them. The report counts what was
written and names what was left out.

## Corridor envelope (`.geojson`, `.shp`)

One polygon around the alignment(s), with the attributes `name`, `buffer_m`, `sta_from`, `sta_to`, `crs_src`,
`created` and `tool` ([chapter 7](07-corridor-envelope.md#what-is-in-the-file)).

| | GeoJSON | Shapefile |
|---|---|---|
| Coordinate system by default | EPSG:4326 (WGS 84), as longitude, latitude | the project's system |
| Other systems | possible with an EPSG code; the file then carries a `crs` member, which is outside the GeoJSON standard (RFC 7946) | the `.prj` file describes it |
| Files | one | five: `.shp`, `.shx`, `.dbf`, `.prj`, `.cpg` (UTF-8) |

## `settings.cfg` — client settings

A small text file in Godot's configuration format, in
`%APPDATA%\Godot\app_userdata\COYPU Builder\`. It keeps the language, the theme, the accent and the chart colours, the place and the translucency of the panels, the view
mode, the terrain opacity, the anti-aliasing choices, the **Source boundaries** switch, the Diagnostics limits
and the list of recent project files (at most eight). It is never part of a project. Delete it to return to
the defaults.

## `config.toml` — backend configuration

An optional file in `%APPDATA%\COYPU Builder\`. It is only read, never written, and it lists the reader and
provider plug-ins you allow the backend to load. Without the file, no plug-ins are loaded.

## The record of a running backend

`%LOCALAPPDATA%\COYPU Builder\runtime\backend-<pid>.json` holds the port, the process number and the session
token of a running backend, readable only by your user account. The backend removes it when it stops; the
client and the start script read it to attach to the backend. Do not share this file.

---

Previous: [Backend command-line tools](08-command-line-tools.md) · Next: [Troubleshooting](10-troubleshooting.md)
