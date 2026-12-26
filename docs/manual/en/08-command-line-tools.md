# 8. Backend command-line tools

[Contents](index.md) · [Česky](../cs/08-command-line-tools.md)

The backend of COYPU Builder is also a command-line program, `coypu-builder-backend`. It checks and writes
LandXML files, builds a project from a recipe, writes a project's exports and reports, checks IFC files, writes
corridor envelopes and finds ČÚZK map sheets, all without opening the window. Its messages and output are in English.

## How to run it

1. Open PowerShell.
2. Go to the backend folder:

   ```powershell
   cd <checkout>\backend
   ```

3. Run a command through `uv`:

   ```powershell
   uv run coypu-builder-backend <command> [options]
   ```

`uv run coypu-builder-backend --help` lists the commands, and `--help` after a command lists its options.
`uv run coypu-builder-backend --version` prints the version and the protocol number, for example
`coypu-builder-backend 0.1.0 (protocol 2)`.

In the examples, `$env:COYPU_DATA` stands for your data folder. Set it once in a PowerShell window, for example
`$env:COYPU_DATA = "<your data folder>"`, or write the full paths instead. Output files must lie outside
`<checkout>`.

| Command | What it does |
|---|---|
| `inspect` | Reads a LandXML file and prints a summary of its alignments. |
| `envelope` | Writes the corridor envelope of a LandXML file as GeoJSON or Shapefile. |
| `cuzk sheets` | Lists the ČÚZK map sheets that a corridor touches, with their sizes. |
| `cuzk download` | Downloads those map sheets. |
| `landxml export` | Writes the alignments of a LandXML file or a `.coypu` project as LandXML 1.2. |
| `build` | Builds a project (`.coypub`) from a recipe, a text file with the steps. |
| `export` | Writes the exports of a saved project: LandXML, IFC, glTF, DXF, drawings, a report, BCF. |
| `report` | Writes the quantities and the estimate of a saved project as CSV or XLSX. |
| `references` | Lists and checks the linked files of a saved project, and packs the project with them. |
| `ifc validate` | Checks an IFC 4.3 file. |
| `serve` | Runs the backend service for the window. You normally do not start it yourself. |

Some commands need an add-on of [chapter 1](01-installation.md#set-up-step-by-step): `envelope` and `cuzk` need
`gis`, `ifc` needs `ifc`, a PDF needs `pdf` and an XLSX report `xlsx`.

## inspect — check a LandXML file

```powershell
uv run coypu-builder-backend inspect $env:COYPU_DATA\line.xml
```

| Option | Meaning | Default |
|---|---|---|
| `path` | The LandXML file. | — |
| `--crs <crs>` | The coordinate system, when the file has none: an EPSG code, WKT or a PROJ string. | from the file |
| `--spacing <m>` | The sampling distance of the frame table summarised in the last line, in metres. | 100 |

Output for the sample alignment `backend\tests\fixtures\kralupy\kralupy_neratovice_092.xml`:

```text
file:        tests/fixtures/kralupy/kralupy_neratovice_092.xml
application: COYPU Feeder 1.1.0 (dialect: coypu_feeder)
crs:         ProjectCRS('EPSG:5514')

alignment 'Track 1': 65 elements, station 0.000 → 18184.972 m (length 18184.972 m)
  profile PVIs: 12, cant stations: 66, pivot: low_rail
  end-point closure max: 0.000661 m, max heading jump: 0.000156°
  frame table @ 100 m: 2009 rows; elevation 165.58–180.28 m; |curvature| max 0.003332 1/m
```

| Line | Meaning |
|---|---|
| `application` | The program that wrote the file and the dialect Builder recognised ([chapter 3](03-projects-and-alignments.md#what-builder-reads-from-landxml)). |
| `crs` | The coordinate system used. |
| `alignment …` | Name, number of geometry elements, start and end station and length. |
| `profile PVIs`, `cant stations`, `pivot` | The number of vertical intersection points, the number of cant stations and the rail the track is rotated about for cant. |
| `end-point closure max` | The largest gap between the end of an element as Builder computes it and the end point written in the file. |
| `max heading jump` | The largest change of direction between two neighbouring elements. |
| `frame table …` | The sampled alignment: number of rows, the range of heights and the largest curvature. |
| `warning: …` | Anything the import noticed, one line each. |

A file without a coordinate system stops with *file carries no CRS; pass --crs*; a file without alignments
prints *no &lt;Alignment&gt; found*.

## envelope — write the corridor envelope

```powershell
uv run coypu-builder-backend envelope $env:COYPU_DATA\line.xml --buffer 250 -o $env:COYPU_DATA\Envelopes\line_250m.geojson
```

| Option | Meaning | Default |
|---|---|---|
| `path` | The LandXML file. | — |
| `-o`, `--output <file>` | Required. The output file: `.geojson` or `.json` for GeoJSON, `.shp` for a Shapefile. | — |
| `--buffer <m>` | The buffer half-width in metres (at most 5000). | 250 |
| `--alignment <name>` | Only this alignment; repeat the option for several. | all alignments |
| `--from <m>`, `--to <m>` | A station range in metres (one alignment only). | the whole alignment |
| `--cap round` / `--cap flat` | The ends of the polygon: rounded, extending the buffer beyond the ends of the line, or cut square at the ends. | `round` |
| `--epsg <code>` | The coordinate system of the output. | 4326 for GeoJSON, the project's system for a Shapefile |
| `--crs <crs>` | The coordinate system of the input, when the file has none. | from the file |
| `--force` | Replace existing output files. | off |

Output for the sample line:

```text
file:        tests/fixtures/kralupy/kralupy_neratovice_092.xml
crs:         ProjectCRS('EPSG:5514')
alignment:   'Track 1', station 0.000 -> 18184.972 m
buffer:      250 m half-width, round caps
area:        9.2885 km2
vertices:    922
output crs:  EPSG:4326
wrote:       <your data folder>\Envelopes\line_250m.geojson
```

The file content is described in [chapter 7](07-corridor-envelope.md#what-is-in-the-file).

## cuzk sheets and cuzk download — ČÚZK map sheets

```powershell
uv run coypu-builder-backend cuzk sheets $env:COYPU_DATA\line.xml --dataset DMR5G
uv run coypu-builder-backend cuzk download $env:COYPU_DATA\line.xml --dataset DMR5G --out $env:COYPU_DATA\CUZK
```

| Option | Meaning | Default |
|---|---|---|
| `path` | The LandXML file; or leave it out and give `--envelope`. | — |
| `--envelope <file>` | A GeoJSON or Shapefile written by `envelope`, instead of a LandXML file. | — |
| `--dataset <name>` | Required: `DMR5G`, `DMR4G`, `DMP1G` or `ORTOFOTO`. | — |
| `--buffer <m>` | The buffer half-width, with a LandXML file. | 250 |
| `--from <m>`, `--to <m>` | A station range. | the whole alignment |
| `--alignment <name>` | Only this alignment; repeatable. | all |
| `--crs <crs>` | The coordinate system of the input, when the file has none. | from the file |
| `--refresh` | Read ČÚZK's sheet list again instead of using the cached copy. | off |
| `--out <folder>` | `download` only, required: the target folder, outside `<checkout>`. | — |
| `--max-total-mb <MB>` | `download` only: refuse a larger selection. | 500 |
| `--concurrency <n>` | `download` only: simultaneous downloads, 1 to 4. | 2 |

The workflow and the output are described in
[chapter 7](07-corridor-envelope.md#finding-and-downloading-čúzk-map-sheets). The list of sheets is cached in
`%LOCALAPPDATA%\COYPU Builder\cache\cuzk-atom\`.

## landxml export — write alignments as LandXML

```powershell
uv run coypu-builder-backend landxml export $env:COYPU_DATA\run.coypu -o $env:COYPU_DATA\line.xml
```

It writes every alignment of the source, a LandXML file or a COYPU project. `--crs` gives the coordinate system when
the source has none. `--krovak-tokens negative` writes Křovák points as negative East and North values; without it
they are written as positive Y and X. `--force` replaces an existing file.

## build — a project from a recipe

```powershell
uv run coypu-builder-backend build tests\fixtures\recipes\kralupy_smoke\recipe.yaml -o $env:COYPU_DATA\smoke.coypub
```

A recipe is a YAML file that lists the steps of a project: imports, designs, junctions and so on. The example is a
small one from the repository, and chapters [31](31-doubling-a-section.md) and [32](32-a-tram-line.md) use larger ones.
`--force` replaces an existing file, and `--keep-partial` keeps the project as it stood when a step fails. The format is
described in [build-recipe.md](../../data-contracts/build-recipe.md).

## export — the exports of a saved project

```powershell
uv run coypu-builder-backend export $env:COYPU_DATA\smoke.coypub --ifc $env:COYPU_DATA\smoke.ifc
```

Name one or more exports, each with its file: `--ifc`, `--landxml`, `--gltf`, `--model_dxf`, `--drawings`, `--report` and
`--bcf`. `--landxml` also needs `--design <id>`, the design to write. `--variant <id>` exports another variant, and
`--force` replaces existing files. The project file is not changed. With `--variant`, close the project in
the window first, because the command then needs the file to itself.

## report — quantities and cost

```powershell
uv run coypu-builder-backend report $env:COYPU_DATA\smoke.coypub --out $env:COYPU_DATA\smoke.xlsx --sections summary quantities
```

`--sections` chooses among `summary`, `quantities`, `estimate`, `unpriced`, `compare` and `records`. Without it the
report holds the quantities and the estimate, and the estimate needs a price list active in the project.
`--language cs` writes the labels in Czech. The sections are described in
[chapter 24](24-quantities-and-cost.md#exporting-a-report).

## references — the linked files of a project

```powershell
uv run coypu-builder-backend references list $env:COYPU_DATA\smoke.coypub
uv run coypu-builder-backend references check $env:COYPU_DATA\smoke.coypub
uv run coypu-builder-backend references pack $env:COYPU_DATA\smoke.coypub --out $env:COYPU_DATA\smoke.zip
```

`list` prints each source with its storage, and the state and place of each of its files. `check` prints the same and
ends with exit code 3 when a linked file has changed or is missing. `pack` writes the project with its linked files: a
`.zip` file, a folder, or one `.coypub` file that holds everything (`--form zip`, `folder` or `single`; without the
option the name of the output decides). It also ends with exit code 3 when it had to leave a file out, and names it.
A file that exists is replaced only with `--overwrite`. `--json` prints the result as JSON. The project file is opened
read-only and does not change.

## ifc validate — check an IFC file

```powershell
uv run coypu-builder-backend ifc validate $env:COYPU_DATA\smoke.ifc
```

It prints one line per finding, or the number of findings, 0 for a valid file. `--json` prints the result as JSON. What
it checks is described in [chapter 26](26-ifc.md#validation).

## check — check a project against its rule packs

`check` runs the [checks](17-checks.md) of a project and prints one line for each rule: passed, with issues, or
not checked and why, with its limit, the worst value and the source.

```powershell
uv run coypu-builder-backend check line.coypub --report $env:COYPU_DATA\checks.pdf
```

| Option | Meaning | Default |
|---|---|---|
| `path` | The project file (`.coypub`). It is opened read-only. | — |
| `--report <file>` | Also write the report: a `.xlsx` or a `.pdf` file. | no file |
| `--language <en, cs>` | The language of the file. | en |
| `--force` | Replace a report file that exists. | off |
| `--no-corridors` | Do not build the corridors first. The earthworks rules are then not checked. | off |
| `--fail-on-issues` | End with exit code 3 when a rule has an issue of severity error. | off |
| `--json` | Print the rows as JSON. | off |

## serve — the backend service

`serve` runs the service that the window talks to. The start script and the window start it for you
([chapter 1](01-installation.md#first-start)); start it by hand only when you want to attach the window to a
backend that is already running (`tools\run_dev.ps1 -NoBackend`, or the client option `--attach`).

| Option | Meaning | Default |
|---|---|---|
| `--port <n>` | The local port. 0 picks a free port. | 0 |
| `--exit-with-parent <PID>` | Stop by itself when the process with this number has ended. | — |

The service listens only on `127.0.0.1`. When it starts, it prints one line with its port and process number,
and it writes a record with the port and its session token to a file that only your user account can read
([chapter 1](01-installation.md#where-settings-and-data-live)). Stop it with **Ctrl+C**.

## The MCP server for AI assistants (experimental)

The repository also contains `coypu-builder-mcp`, a server for the Model Context Protocol (MCP). With it, an AI
assistant that supports MCP can work with a COYPU Builder project.

> **The assistant works on the project you have open.** When COYPU Builder is running, the server joins it, and the
> assistant sees the open project as it is now, with the changes you have not saved.

What the assistant may do depends on how the server was started:

| Started | With COYPU Builder running | Without it |
|---|---|---|
| without `--allow-writes` (the default) | It reads the open project. It cannot change it, and it cannot open another one in its place. | It opens saved projects and reads them. It writes no file. |
| with `--allow-writes` | **It can change the open project**, save it, write files, and open or make another project in the window. | It can change the projects it opens or makes, save them and write files. |

- Every change the assistant makes is one entry in the **History** tab, marked **Assistant**, and **Ctrl+Z** takes it
  back. A saved or written file is not taken back by undo.
- While the open project has unsaved changes, the assistant cannot replace it with another one.
- Start the server with `--allow-writes` only when you want the assistant to change things, and save your project
  first.
- What the assistant reads goes to the AI service you connected it to.

The server is experimental. How to set it up is described in [docs/mcp.md](../../mcp.md).

---

Previous: [Corridor envelope and ČÚZK map sheets](07-corridor-envelope.md) · Next: [File formats](09-file-formats.md)
