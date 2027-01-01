# 6. Terrain, imagery and the ground profile

[Contents](index.md) · [Česky](../cs/06-terrain-and-imagery.md)

Around the track you can add these kinds of data:

- **terrain** — a height surface of the ground;
- **imagery** — a picture (usually an aerial orthophoto) laid on the terrain;
- **buildings**, **vegetation** and **water** — the objects around the line, drawn in 3D;
- **models** — an IFC model of somebody else's work, shown as context ([chapter 26](26-ifc.md#ifc-models-as-context));
- **base maps** — a DXF drawing ([chapter 9](09-file-formats.md#dxf-drawings-dxf)) or cadastral parcels
  ([below](#the-cadastral-map-and-the-parcels)), as lines and texts.

Each import becomes one **source** of the project. A source comes either from your own files or from an online
service. The **Profile** tab then shows the ground under the track, with cut and fill.

## Before you start

- A project must be open, and it must already have an alignment: the alignment gives the project its
  coordinate system, and online sources are cut to a corridor around the alignment. Without an alignment the
  dialog says *The project has no coordinate system yet — import an alignment first*.
- The backend must have been set up with its add-ons (see [chapter 1](01-installation.md#set-up-step-by-step)).
- Online sources need an internet connection.

## The import dialog

Click **Import…** on the **Project** tab (or press **Ctrl+I**). The window **Import data** leads you through five steps, shown at its top: **1 Source · 2 Inspect · 3 Settings · 4 Import · 5 Result**.
**Back** returns to the previous step, **Cancel** closes the window. When the main button is disabled, its
tooltip and the line above the buttons say why. Imported data belongs to a project: while none is open, the first
step offers **New project…**.

### Importing your own files

1. Click **Import…**.
2. Click **Files…** and choose the files in the dialog **Choose files to import**. Several files of one format,
   such as the map sheets of one survey, form one source.
3. Leave **Import as** at **Detect from the files**. Choose a kind, such as **Terrain (heights)** or
   **Buildings**, only when the detection is wrong.
4. Click **Next**. The backend reads the files and shows the **Inspect** report.
5. Read the report and click **Next**.
6. Check the **Settings** (see the table below). If the files declare no coordinate system, choose one in
   **Horizontal CRS**.
7. Click **Import**.
8. Read the **Result** and click **Close**.

![Step 2 Inspect for a GeoTIFF file without a coordinate system: format, number of files, kind, extent, counts and licence, and the red line "No coordinate system declared — choose one in Settings"](../img/06-import-inspect.png)

The **Inspect** report lists the **Format**, the **Files**, the **Kind**, the **Declared CRS**, the **Extent**,
the **Counts** (pixels and bands, points, triangles …) and the **Licence**, plus notes from the reader.

You can close the window while the import runs. The import goes on, and its result appears in the status bar.

### File formats

| Format (as the dialog names it) | Kind | File extensions |
|---|---|---|
| **GeoTIFF raster** | terrain | `.tif`, `.tiff` |
| **LAS point cloud** | terrain, or a point cloud | `.las`, `.laz` |
| **Text file of points** | point cloud | `.xyz`, `.txt`, `.pts`, `.asc`, `.csv` |
| **Photogrammetric mesh (OBJ)** | photogrammetric mesh | `.obj`, with its `.mtl` and pictures beside it |
| **Photogrammetric mesh (GLB)** | photogrammetric mesh | `.glb` |
| **LandXML surface** (a triangulated surface, TIN) | terrain | `.xml`, `.landxml` |
| **Georeferenced image** | imagery | `.tif`, `.tiff`, `.jpg`, `.jpeg`, `.png`, with a world file beside it where the image has no position of its own (`.tfw`, `.jgw`, `.pgw`, `.wld`, …) |
| **ČÚZK orthophoto sheet** | imagery | `.zip` as downloaded from ČÚZK |
| **ČÚZK orthophoto service (.wmts)**, **ČÚZK cadastral map service (.wms)** | imagery | `.wmts`, `.wms` |
| **GeoPackage** | buildings, vegetation, water | `.gpkg` |
| **GeoJSON** | buildings, vegetation, water | `.geojson`, `.json` |
| **Shapefile** | buildings, vegetation, water | `.shp` with its companion files |
| **OSM XML** (OpenStreetMap) | buildings, vegetation, water | `.osm` |
| CityJSON, CityGML and INSPIRE buildings | buildings | `.json`, `.gml`, `.xml` |
| **IFC model** | models | `.ifc` |
| DXF drawing | base map, or terrain from a survey | `.dxf` |

The terrain files and the georeferenced images can also come packed in a `.zip` archive.

When every file name starts with a ČÚZK map sheet code (for example `KRAV82.laz`), the dialog suggests the
ČÚZK licence and attribution; check the suggestion before you import.

### Importing from an online source

1. Click **Import…**.
2. Click **Online source**. The list of sources appears.
3. Click the source you want.
4. Click **Next** and wait for the **Inspect** report (*Inspecting the online source…*). For a source that is
   downloaded in advance, it says how much data the corridor needs.
5. Click **Next**, check the **Settings** — above all the **Buffer half-width** of the corridor and the
   **Download limit** — and click **Import**.
6. Read the **Result** and click **Close**.

![Step 1 Source with the online sources: Copernicus DEM GLO-30, ČÚZK buildings and the ČÚZK cadastral map, each with its licence, and below them the Kind of data to import](../img/06-import-online.png)

| Online source | Kind | What it is | Licence | Corridor by default |
|---|---|---|---|---|
| **Copernicus DEM GLO-30** | terrain | Free worldwide heights on a grid of about 30 m. They follow treetops and rooftops, not bare ground (a *surface model*), so use them only where better ground data is missing. | Copernicus WorldDEM-30 licence | 2000 m |
| **ČÚZK DMR 4G** | terrain | A 5 m grid of bare-ground heights, downloaded one map sheet at a time. Czech Republic only. | CC BY 4.0 | 250 m |
| **ČÚZK DMR 5G** | terrain | Bare-ground height points from the Czech national laser scan, downloaded one map sheet at a time. Czech Republic only. | CC BY 4.0 | 250 m |
| **ČÚZK ortofoto (sheets)** | imagery | Aerial photos of the Czech Republic, downloaded one map sheet at a time for offline work. Large: check the size first. | CC BY 4.0 | 250 m |
| **ČÚZK ortofoto (WMTS)** | imagery | Aerial photos of the Czech Republic, streamed tile by tile while you look at them. Nothing is downloaded in advance. | CC BY 4.0 | 250 m |
| **ČÚZK DMP 1G** | terrain | A surface model with buildings and trees in it. It gives building and canopy heights; bare-ground calculations skip it. Czech Republic only. | CC BY 4.0 | 250 m |
| **ČÚZK buildings (RÚIAN, INSPIRE)** | buildings | Building outlines from the national register. Czech Republic only. | CC BY 4.0 | 250 m |
| **ČÚZK ZABAGED** | vegetation, water | Woods, scrub, tree rows, lakes and streams from the national topographic base map. Czech Republic only. | CC BY 4.0 | 250 m |
| **OpenStreetMap (Overpass)** | buildings, vegetation, water | The same kinds of objects from OpenStreetMap, worldwide. Its public server is shared by everyone, so use it gently. | ODbL 1.0 | 250 m |

The two cadastral sources are described [below](#the-cadastral-map-and-the-parcels).

The **Download limit** of the sheet sources is 500 MB for DMR 4G, DMR 5G and DMP 1G and 200 MB for the orthophoto
sheets; an import that needs more is refused before anything is downloaded. Downloaded data is kept in the
cache ([chapter 1](01-installation.md#where-settings-and-data-live)), so a second import of the same area is
fast. The heights of DMR 4G and DMR 5G are in the Czech height system Bpv (EPSG:5705); they are used as they
are, not converted.

### The settings

![Step 3 Settings: Horizontal CRS EPSG:5514, Vertical CRS, Coordinate order Auto, Linear unit 1 m, Clip None, Display resolution, No data and Kind](../img/06-import-settings.png)

| Setting | Meaning |
|---|---|
| **Horizontal CRS** | Required. The coordinate system the data is in. Type an EPSG code or words of the name (for example *5514* or *krovak*) and pick the system in the list beside the field. The data is converted into the project's system at import. |
| **Vertical CRS** | Recorded only — heights are not transformed. |
| **Coordinate order** | **Auto**, **East-North** or **North-East**. **Auto** uses the usual order of the format (the note under the field says which). |
| **Linear unit** | Metres per unit of the file: 1 for metres, 0.3048 for feet. |
| **Clip** | The part of the data that is imported. **Corridor**: a band around the alignment, with **Buffer half-width** (at most 5000 m) and, for a project with one alignment, **Only part of the alignment** with a station range. **Bounding box**: a box in the project's coordinate system (**Min E**, **Min N**, **Max E**, **Max N**). **None**: everything the file holds; not offered for online sources. |
| **Download limit** | Online sources downloaded in advance: the largest download allowed, in MB. |
| **Point classes** | LAS only: the classes of points to keep, with the share of each in a sample of the file. Every class is kept unless you untick it. |
| **Display resolution** | Rasters only: the cell size the display aims for. |
| **No data** | Rasters only: cells with this value have no height. |
| **Kind** | Terrain or imagery, when the reader can take both. Terrain is a height surface; imagery is a picture laid on it. |
| **Re-import of** | Choose an existing source to refresh it from new files of the same format. The source keeps its identity. **— none —** creates a new source. |
| **Attribution** | Who to credit when the data is shown. It appears in the status bar and in **Data sources**. |
| **Licence** | The terms the data is shared under. |
| **Name** | The name of the source in the project. |
| **Keep the data** | Files only: **Embed in the project file** or **Link to the file**, with the size and the recommended choice. For a link it says where the file lies and who else will see it, and it offers to copy a file from elsewhere beside the project ([chapter 38](38-working-in-a-team.md)). |

![The coordinate system search: the text krovak typed in Horizontal CRS and the list of matching S-JTSK systems](../img/06-import-crs-search.png)

### The result

![Step 5 Result: Imported "sample_terrain_5514", with the counts Added 1, Changed 0, Unchanged 0, Removed 0, the effective CRS EPSG:5514 and the transformation None needed](../img/06-import-result.png)

The result shows how many objects were **Added**, **Changed**, **Unchanged** and **Removed** (the last three
matter for a re-import), the **Effective CRS**, the **Transformation** used to reach the project's system, the
**Licence** and the **Attribution**.

## The terrain and the imagery in the 3D view

![The 3D view with Copernicus GLO-30 terrain and the ČÚZK orthophoto around the line Kralupy nad Vltavou – Neratovice. The status bar shows the attribution of the data on screen.](../img/06-terrain-imagery.png)

The terrain is built in tiles: near the camera in more detail, far away coarser. The imagery is laid on the
terrain. Terrain and imagery appear tile by tile after an import and after each camera move.

Where several terrain sources cover the same ground, one of them is used. The order (*precedence*) is:

1. the finest resolution first;
2. at the same resolution, your own files before an online source;
3. then the source imported last.

The **Layers** panel lists the sources of each group in this order.

## The Layers panel and the sources

- Click the eye of a source to hide or show it. A hidden source takes no part in anything: not in the 3D view,
  not in the **Profile** tab and not in the attribution. The sources below it take its place. Hiding a source
  changes the project, so the project becomes unsaved.
- Right-click a source and choose **Remove from project…**, or select it and press **Delete**, or click
  **Remove from project…** in the **Inspector**. Confirm with **Remove** in the window **Remove source**. The
  data leaves the project; to get it back, import it again, or reopen the project file without saving.

![The confirmation window Remove source: Remove "Synthetic orthophoto" from the project? with the buttons Cancel and Remove. The source is a synthetic test image.](../img/06-remove-source.png)

## Laser scans and other point clouds

A scan of a station, a track or a tunnel can lie in the project beside the design, so that the two can be compared.

1. Click **Import…** and choose the file: LAS, LAZ, or a text file with a point on each line (`x y z`, then an intensity,
   or red green blue, or both).
2. Under **Import as**, choose **Point cloud (scan)**. Without it, a LAS file becomes terrain.
3. Continue as with every source: check the coordinate system, choose the clip and the classes, and import.

In a text file, tabs, spaces, commas or semicolons may part the columns. Decimal commas are read when semicolons part
the columns, or when every number of the first lines has one. A file with both forms could be read in two ways, so it is
refused, and the message names the line: write it with decimal points.

Every point within the clip is kept. The first import of a large scan takes a while, because the program prepares it for
display: about a minute for 20 million points. This is kept on your computer, not in the project. A colleague's computer
prepares the scan again when it first opens the project, and the status bar shows how far it is.

If a scan is drawn wrongly although its file is right, select it in **References** ([chapter 38](38-working-in-a-team.md))
and click **Reload**: a linked scan is then read and prepared again. The same helps with a photogrammetric mesh.

**In the 3D view** the points near you are drawn densely and those far away thinly. Under the tree of the **Layers** panel:

- **Points' colour** shows the points' own colour, their height, their intensity or their class;
- **Points' size** makes the points larger or smaller;
- **Points drawn** is the most points drawn at once. Lower it when the view is slow.

The group **Point clouds** in the tree has an eye for each scan and for each class, for example the ground, the rails or the
vegetation.

**Compare the scan with the design.** Open the cross-section of a track ([chapter 22](22-sections-and-earthworks.md)). The
points up to 0.25 m before and behind the section are drawn over it. Next to **Scan**, which switches them off, choose
another distance. A rail head of the scan beside the design's rail head shows at once how far the track has moved.

**Measure on the scan.** In the measure tool ([chapter 23](23-measure.md)), tick **Scans and meshes**. A click then
takes the scan's point under the pointer with its own coordinates and height. Where the scan has no point, the click
works as usual.

## Photogrammetric meshes

Programs that turn photos into 3D models write a street or a station as a mesh of triangles with pictures on it. Such a
mesh can stand in the project as the surroundings of the design.

1. Click **Import…** and choose the `.obj` or the `.glb` file. Keep the `.mtl` file and the pictures of an `.obj` in the
   same folder.
2. The settings step says where the mesh will stand. The program looks for its place in this order:
   - an offset file beside the mesh, with the same name and the ending `.txt` or `.xyz`, which holds the east, the north
     and the height of the mesh's origin, or the file `metadata.xml` that the photogrammetry program wrote. A `metadata.xml` in a local system of that program
     is not used, and the import says so;
   - the mesh's own coordinates, when they are those of a map;
   - otherwise the dialog asks for an **insertion point** and a **rotation**.
3. Check the coordinate system. When the mesh lies on its side, change **Up axis**. For a mesh in millimetres, set the
   linear unit to 0.001. The place shown follows each of these settings: compare its east, north and height with your
   project before you import. An offset file that names another coordinate system blocks the import, and the message
   names the one to choose.
4. Click **Import**. A mesh of 5 million triangles takes about a minute the first time. This preparation is kept on your
   computer, not in the project; a colleague's computer makes it when it first opens the project.

![A made-up street of houses as a photogrammetric mesh, with the design of a railway track through it](../img/06-photogrammetric-mesh.png)

Near you the mesh has all its triangles and pictures, farther away it is coarser. **Mesh detail** under the tree of the
**Layers** panel sets how much is drawn: choose **Low** when the view is slow, **High** with a strong graphics card.

- The group **Photogrammetric meshes** has an eye for each mesh.
- **Mesh opacity**: select the mesh in the tree and move the slider that appears under it, to see the design inside houses or ground.
- **Measuring**: tick **Scans and meshes** in the measure tool, and a click takes the point of the mesh's surface.

The mesh shows its photos as they are, with the shadows of that day, so the sun of the scene changes it only a little. It is
a picture of the surroundings: volumes, terrain and checks do not use it.

## The cadastral map and the parcels

Two online sources give the Czech cadastre, for a project in EPSG:5514 (S-JTSK / Krovak East North) only. A
project in another coordinate system is refused before anything is asked, and the message names both systems.

| Online source | Kind | What it is | Licence |
|---|---|---|---|
| **ČÚZK cadastral map (WMS)** | imagery | The parcel boundaries, the parcel numbers and the buildings, drawn over the imagery beneath them. Streamed while you look; nothing is downloaded in advance. | CC BY 4.0 |
| **ČÚZK cadastral parcels (INSPIRE)** | base map | Each parcel's boundary and number as lines and texts, for the base map, the plan sheets and the checks. Downloaded once for the corridor. | CC BY 4.0 |

- **The layers of the map.** The Settings step lists **Parcel boundaries**, **Parcel numbers** and
  **Buildings**. The first two are ticked; tick the layers you want drawn.
- **An overlay.** The cadastral map draws lines on a clear background, so it is laid over the orthophoto instead
  of taking its place. It is drawn at 80 % by default.
- **Opacity.** Select an imagery source in the **Layers** panel, and the **Imagery opacity** slider appears under
  **Terrain opacity**. Move it from 0 to 100 %; the drape is composed again once the slider rests. At 0 % the
  map is not drawn at all. The opacity is saved with the project, and Ctrl+Z takes a change back.
- **The scale.** The service draws the parcel boundaries up to 1:5000 and the parcel numbers up to 1:2000. Far
  from the ground nothing is asked, and the status bar says at which scale the map is drawn.
- **The parcels.** The parcels source asks for the corridor in windows of at most 1 km by 1 km, and for at most
  20 000 parcels. A corridor with more is refused with the count; it is never cut short. The boundaries and the
  numbers lie on the terrain in the 3D view.
- **The parcels crossed.** Tick **Parcels** in **Export report…** ([chapter 24](24-quantities-and-cost.md)) for
  a table of each parcel the design's earthworks footprint crosses, with its number, its cadastral zone and the
  area inside the footprint, in CSV or XLSX. The footprint is the outline through the daylight points of the
  built corridor. The checks give the same list as `parcels` in `checks.issues`, for a script or an agent.

## The Inspector for a source

Click a source in the **Layers** panel.

![The Inspector panel of the terrain source "Synthetic cutting": Name, Kind, Attribution, Licence, the Surface model checkbox, Imported, Details and Remove from project. The source is synthetic test data from the repository.](../img/06-inspector-source.png)

| Row | Meaning |
|---|---|
| **Name** | The name of the source; you can type a new one. |
| **Kind** | Terrain or imagery, and the format. |
| **State** | Shown only when it applies: *Hidden in the view*, or *Its files are not in this project file* (the source opened as unavailable: its data was not in the project file, or its reader or online service failed when the project was opened). |
| **Attribution**, **Licence** | Editable for your own files. For an online source they come from the provider, and a note says *Set by the data provider: …*. |
| **Heights** | Terrain only: the checkbox **Surface model** (treetops and rooftops, not bare ground; earthworks ignore it). Editable for your own files. |
| **Imported** | The date and time of the import (UTC). |
| **Storage** | Embedded, linked or online, with the size and the state of a linked file. **References…** opens the [References window](38-working-in-a-team.md#the-references-window). |
| **More properties** | The origin of the data, the declared and the effective coordinate system, the transformation, the clip, the resolution, the number of objects and further settings of the import. |

Changing the name, the attribution, the licence or the surface-model flag makes the project unsaved.

## Attribution and the Data sources window

Whenever terrain or imagery is on screen, the status bar shows on the right the attribution of the
sources that contribute to the view. Click it, or press **Ctrl+Shift+D**, to open the **Data sources** window.
It lists every source on screen with its attribution, its licence and its notices. It also lists the warnings
of the last opened project (**Project warnings**) and of the imagery (**Imagery warnings**). **References…** opens
the window with every source of the project and its files ([chapter 38](38-working-in-a-team.md)). **Close** closes it.

![The Data sources window: Terrain · Copernicus GLO-30 with its attribution, licence and liability notice, and Imagery · ČÚZK orthophoto with © ČÚZK and CC BY 4.0](../img/06-data-sources.png)

## Source boundaries

Click **Source boundaries** in the menu **View ▾** over the 3D view (or press **B**) to tint each terrain source in its own
colour and draw its edges on the imagery. You then see which source gives the ground where. The small colour
square before a terrain entry in **Data sources** is its tint. Click the button again to switch it off.

## The Profile tab

The **Profile** tab beside **Ride** shows a longitudinal section of the drawn alignment: the rail level,
the ground line under the centreline, and the cut and fill.

![The Profile tab: on the left the names and the values at the cursor, on the right the row Plan with right curves above the line, and under it the blue rail and the dashed ground with grey cut and light blue fill, a hatched stretch without ground data and the vertical cursor](../img/06-profile.png)

The tab's controls stand at the right end of the row of the tabs:

| Control | Choices |
|---|---|
| width of the window (tooltip **Window width**) | **1 km**, **5 km** (default), **Whole line** |
| vertical exaggeration (tooltip **Vertical exaggeration**) | **1×**, **5×**, **10×**, **Fit** (default). The button reads the factor that applies, for example *≈ 70×*. |
| **Bands ▾** | The rows of the drawing. Until you choose, only **Plan** is shown, above the profile; [chapter 15](15-profile-and-plan-view.md#the-bands) describes the others. |

The window is centred on the cursor, which follows the leading vehicle of the run (or stands at the start of
the alignment without a run). Click into the plot to move the run to that station.

The left column names the rows of the drawing and gives their values at the cursor, or under the pointer while it
is over the drawing; the station is then marked *pointer*. The line or the area before a name is the one the value
is drawn with. A value that does not exist is a dash.

| Line | Meaning |
|---|---|
| **Plan** | *R* of a curve and its side, *A* of a transition, or **Straight**. Right curves are above the line, left curves below. |
| **Rail** | The height of the rail, in m above sea level. |
| **Ground** | The height of the ground under the centreline, in m above sea level. Its tooltip also has the difference to the rail, positive in cutting, and the terrain source. |
| *s* | The gradient in ‰, in the direction of the stations. |
| **Cut**, **Fill** | The area of the cross-section in cut and in fill, in m². |
| **Stationing** | The chainage. |

A hatched stretch has no ground data, for example over water under a bridge.

How cut and fill are computed: at every station (every 10 m) a cross-section is taken perpendicular to the
track. A formation 6.0 m wide lies 0.8 m below the rail level; its sides rise to the ground in cut, or fall to
it in fill, with a slope of 1 : 1.5 (vertical : horizontal). Cut is the area where the ground lies above this
template, fill where the template lies above the ground. Cant is not taken into account.

Messages in the plot and under it:

| Message | Meaning |
|---|---|
| *No terrain covers this alignment — import terrain to see the ground* | No terrain source under the line. |
| *Only a surface model covers this alignment (…) — import bare-ground terrain for cut and fill* | Only a surface model (such as Copernicus GLO-30) is there; it is drawn, but cut and fill need bare-ground data. |
| *Vertical profile is idealised in this dataset* | The alignment is marked as idealised ([chapter 3](03-projects-and-alignments.md#looking-at-an-alignment)): its heights are a design approximation. |
| *The ground profile could not be computed* | Click **Retry**. |

---

Previous: [Playing a train run](05-kinematic-playback.md) · Next:
[Corridor envelope and ČÚZK map sheets](07-corridor-envelope.md)
