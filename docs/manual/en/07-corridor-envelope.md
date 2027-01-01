# 7. Corridor envelope and ČÚZK map sheets

[Contents](index.md) · [Česky](../cs/07-corridor-envelope.md)

The **corridor envelope** is a polygon around the track: the plan centreline of the alignment, widened by a
buffer to each side. You use it to find out which terrain and imagery map sheets cover your line, and to load
the area of the line into a GIS program. COYPU Builder writes the envelope as GeoJSON or as a Shapefile.

The ČÚZK (the Czech land survey office) publishes terrain and aerial imagery as map sheets. The second half of
this chapter shows how to list and download the sheets that a corridor touches with the backend's command-line
tool, so that you can import them as files.

## Exporting the envelope from the window

1. Open a project with an alignment.
2. Choose **Export envelope…** in the menu **Export ▾** on the **Project** tab (or press **Ctrl+E**).
3. Fill in the window **Export corridor envelope** (see the table).
4. Click **Export**.
5. If the file exists, the window asks *These files already exist: … Replace them?*. Click **Replace**, or
   **Keep the existing file** to go back and choose another name.
6. The status bar reports the result, for example
   *Envelope written: corridor_envelope.geojson (…) | 9.29 km² | 922 vertices*.

![The window Export corridor envelope with Buffer half-width 250 m, Format GeoJSON, the unticked option Limit to part of the alignment, an empty Output CRS and the file name corridor_envelope.geojson](../img/07-envelope-dialog.png)

| Field | Meaning | Default |
|---|---|---|
| **Alignment** | Shown only when the project has more than one alignment: **All alignments** or one of them. | **All alignments** |
| **Buffer half-width** | The distance from the centreline to the edge of the polygon, 1 to 5000 m. The polygon also extends this far beyond each end of the line (round ends). | 250 m |
| **Format** | **GeoJSON (.geojson)** or **Shapefile (.shp)**. | GeoJSON |
| **Station range** | Tick **Limit to part of the alignment** and enter **From** and **To** (in metres) to export only a part. Needs a single alignment. | the whole alignment |
| **Output CRS** | An EPSG number such as 4326 or 5514. Empty means EPSG:4326 (WGS 84) for GeoJSON and the project's coordinate system for a Shapefile. | empty |
| **Save to** | The file. Type the full path, or click **Browse…**. The file must lie **outside** the source folder `<checkout>`. | `corridor_envelope.geojson` in your Documents folder |

A Shapefile consists of five files written together: `.shp`, `.shx`, `.dbf`, `.prj` and `.cpg`.

Errors are shown as one sentence in the window, which stays open so that you can correct the value; see
[Troubleshooting](10-troubleshooting.md#export-envelope).

### What is in the file

One polygon (or a multipolygon, when several alignments are further apart than twice the buffer) with these
attributes:

| Attribute | Content |
|---|---|
| `name` | The alignment names, joined with `; ` |
| `buffer_m` | The buffer half-width in metres |
| `sta_from`, `sta_to` | The station range in metres, or empty for the whole alignment |
| `crs_src` | The project's coordinate system, `EPSG:<code>` |
| `created` | Date and time of the export (UTC) |
| `tool` | `coypu-builder` and the version |

The window's hint says what the envelope is for: *Load it in the ČÚZK Geoprohlížeč to find the terrain and
imagery sheets that cover your corridor.*

## Finding and downloading ČÚZK map sheets

The backend's command `cuzk` does the sheet search for you. It reads ČÚZK's list of map sheets, selects the
sheets that the corridor touches and lists or downloads them. It needs internet access to the ČÚZK services.
The commands are run from the backend folder (see [chapter 8](08-command-line-tools.md), which also explains
the placeholder `$env:COYPU_DATA` used for your data folder).

The datasets:

| `--dataset` | Content |
|---|---|
| `DMR5G` | Bare-ground height points from the laser scan (LAZ) |
| `DMR4G` | Bare-ground height grid of 5 m (GeoTIFF) |
| `DMP1G` | Surface model: heights including buildings and vegetation (LAZ) |
| `ORTOFOTO` | Aerial orthophoto (JPEG with world files) |

### List the sheets

1. Open PowerShell and go to the backend folder:

   ```powershell
   cd <checkout>\backend
   ```

2. Run the command with your LandXML alignment and the dataset:

   ```powershell
   uv run coypu-builder-backend cuzk sheets $env:COYPU_DATA\line.xml --dataset DMR5G
   ```

3. Read the list. For the sample line Kralupy nad Vltavou – Neratovice with the default buffer of 250 m it
   ends like this:

   ```text
   KRAV71   -                 2.12 MB  Kralupy nad Vltavou 7-1
   KRAV52   -                 1.78 MB  Kralupy nad Vltavou 5-2
   sheets:   15, total 34.04 MB
   source:   © ČÚZK (CC BY 4.0)
   ```

Instead of a LandXML file you can give an envelope written earlier: `--envelope <file.geojson>`.

### Download the sheets

1. Choose a folder for the sheets **outside** `<checkout>`, for example `${COYPU_DATA}\CUZK`.
2. Run:

   ```powershell
   uv run coypu-builder-backend cuzk download $env:COYPU_DATA\line.xml --dataset DMR5G --out $env:COYPU_DATA\CUZK
   ```

3. Wait for the summary. The command prints each sheet as it finishes, then the number of sheets
   (*downloaded* and *up to date*), the total size, the time taken, the path of the manifest file
   `cuzk_manifest.json` and the attribution.

   A selection larger than 500 MB is refused before anything is downloaded; raise the limit with
   `--max-total-mb`. Running the command again downloads only the sheets that are missing or have changed.

4. Import the downloaded `.zip` files in the window with **Import…** → **Files…**
   ([chapter 6](06-terrain-and-imagery.md#importing-your-own-files)). Because their names start with the sheet
   code, the import dialog suggests the ČÚZK licence and attribution.

The online sources **ČÚZK DMR 4G**, **ČÚZK DMR 5G** and **ČÚZK ortofoto (sheets)** of the import dialog do the
same selection and download inside the application.

---

Previous: [Terrain, imagery and the ground profile](06-terrain-and-imagery.md) · Next:
[Backend command-line tools](08-command-line-tools.md)
