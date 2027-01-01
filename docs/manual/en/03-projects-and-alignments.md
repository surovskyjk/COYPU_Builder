# 3. Projects, alignments and the Project Base Point

[Contents](index.md) · [Česky](../cs/03-projects-and-alignments.md)

A **project** is everything COYPU Builder holds at one time: the alignments, the train runs with their
trains, and the terrain and imagery sources you imported. One project is open at a time. It lives in the
backend and is written to one file, `<name>.coypub`, when you save.

## Ways to get an alignment into a project

| You have | How to open it | What you get |
|---|---|---|
| A COYPU Builder project, `.coypub` | **Open…** (**Ctrl+O**), the **Recent** list, or `--project <file>` at start | The project as it was saved. |
| A COYPU project with a run, `.coypu` | **Open run…**, or `--project <file>` at start | A new project with the alignment, the runs, the stops and a train. |
| A LandXML alignment, `.xml` | **New** (**Ctrl+N**), then **From LandXML**, or `--project <file>` at start | A new project with the alignment, and with **New** also a design made from it. It has no run until you [compute one](05-kinematic-playback.md#computing-runs). |
| An IFC 4.3 file with alignments, `.ifc` | **New**, then **From IFC 4.3 alignments**; or **Import IFC alignments…** into the open project | The same, from the IFC file ([chapter 26](26-ifc.md#importing-alignments)). |
| Nothing yet | **New**, then **Blank** or **From a template** | An empty project in which you draw the line ([chapter 13](13-starting-a-design.md)). |

### Opening a COYPU run (`.coypu`)

1. On the **Project** tab, click the arrow beside **Open…** and choose **Open run…**.
2. Select the `.coypu` file in the dialog **Open a COYPU run** and confirm.
3. If the open project has unsaved changes, answer the question *Save changes to …?* (see
   [Unsaved changes](#unsaved-changes)).
4. Wait while the window *Opening …* is shown. A large project can take a while; the client waits up to ten
   minutes for the backend.

Builder then starts a new project named *Untitled* and reads from the `.coypu` file:

- the alignment geometry, from the LandXML file that COYPU embedded in the project;
- every simulated run (time, station, speed along the line), its stops and their dwell times;
- the vehicles. A vehicle whose name is in Builder's built-in catalogue is drawn as that vehicle, and any other
  as a generic train of its length ([chapter 5](05-kinematic-playback.md#which-run-is-played)).

If COYPU optimised the alignment (and so shifted its stationing), Builder rebuilds the optimised geometry
from the project when its data passes a set of consistency checks. Otherwise it keeps the original embedded
geometry and maps the run back onto it, and says so in a warning.

The 3D view draws every alignment of a project by its mode and starts with its first run. A heavy rail or
tram alignment is drawn as a track, with rails and sleepers, under **Tracks** in the **Layers** panel. A
trolleybus or road alignment is drawn as a road, a carriageway strip with no rails, under **Road**. Choose
another run in the run picker of the **Ride** tab, or click the train in the status bar.

### Opening a LandXML alignment (`.xml`)

Press **New** (**Ctrl+N**), choose **From LandXML**, the file and its coordinate system, and press **Create**
([chapter 13](13-starting-a-design.md#the-new-project-dialog)). When the file holds several alignments, you pick the
one the design is made from.

A LandXML file can also be named when the client starts. From `<checkout>`:

```powershell
tools\godot\Godot_v4.7.2-stable_win64.exe --path client -- --project <full path>\line.xml
```

Builder starts a new project and imports every `<Alignment>` of the file: the horizontal geometry (lines,
circular curves, transition curves), the vertical profile and the cant.

Started this way, a file that cannot be imported leaves the window empty (the **Layers** panel lists no
track); the reason is printed only in the console of the client. Check such a file first with the command-line tool,
which prints the reason directly:

```powershell
cd <checkout>\backend
uv run coypu-builder-backend inspect <full path>\line.xml
```

See [Backend command-line tools](08-command-line-tools.md) for its output.

## What Builder reads from LandXML

Builder reads LandXML 1.2 alignments: `Alignment` / `CoordGeom` with `Line`, `Curve` and `Spiral` elements,
the vertical profile (`Profile` / `ProfAlign` with `PVI`, `ParaCurve`, `CircCurve`) and the `Cant` block.
It recognises who wrote the file from the `Application` name in the file header and adapts a few details:

| Dialect (as `inspect` prints it) | Recognised by | Notes |
|---|---|---|
| `coypu_feeder` | application name contains "feeder" | Files written by COYPU Feeder. |
| `coypu` | application name is "COYPU" | Files written by COYPU. |
| `rail_export` | application name is "Rail" | A third-party rail design export. |
| `generic` | anything else | Read by the same rules. |

Rules that matter when you prepare a file:

- **Coordinate system.** The file must say which coordinate system it uses: a `CoordinateSystem` element
  with an `epsgCode`, or with `EPSG:<code>` in its `desc` or `name`. A file without one is refused in the
  client. On the command line you can supply it with `--crs`.
- **Coordinate order.** LandXML writes each point as *northing easting*. Builder follows that.
- **Czech S-JTSK (Křovák) coordinates.** For the Křovák systems (EPSG 5514, 2065, 5513, 5221, 8352, 8353)
  both ways of writing are accepted. If all coordinate values in the file are positive (the traditional
  Y, X notation with Y to the west and X to the south), Builder reads `E = −second value`,
  `N = −first value`. If they are negative, they are already East and North and are used as written.
- **Units.** The file's `Units` element names its unit of length. Metres, millimetres, centimetres, kilometres, feet,
  US survey feet, inches and miles are converted to metres, and the import names the unit. Any other unit is refused.
- **Stations** are absolute metres, counted from the alignment's `staStart`. A **station equation** (`StaEquation`)
  changes the chainage that is shown and exported from its place on, and a design made from the alignment keeps
  it. One that cannot be kept, for example because the chainage would fall, is named in a warning with its station.
- **Transition curves** are clothoids, Bloss curves or cubic parabolas, chosen by the file's `spiType`. A
  transition with a type the import does not know, or a cubic parabola the import cannot place, is computed as
  a clothoid, and the import reports it as a warning. Each element is placed at
  its own start point; where the end that Builder computes for an element is more than 0.01 m from the end
  point written in the file, the import adds a warning.
- **Vertical curves.** `ParaCurve` and `CircCurve` are both evaluated as a symmetric parabola.
- **Cant** is taken from `appliedCant` as an absolute value in millimetres. The track gauge defaults to
  1435 mm and the cant base (the distance between the rail supports used to turn cant into an angle) to
  1500 mm when the file gives none. The roll angle of the track is `asin(cant / cant base)`, towards the
  inside of the curve.

## The coordinate system of a project

A project has one coordinate system (CRS). It is taken from the first alignment you import, and the status
bar shows it, for example *EPSG:5514*. Everything imported later — terrain and imagery — is
converted into this system at import. Heights are never converted; they are used as the files give them.

## The Project Base Point

National grids use very large coordinates: a point in S-JTSK is hundreds of kilometres from the origin of
the system. A 3D graphics engine computes with numbers that are too coarse for such values, and a track
drawn there would visibly tremble. COYPU Builder avoids this the way BIM software does:

- When the first alignment is imported, Builder picks one reference point for the project: the start of
  that alignment, with east, north and height each rounded to 100 m. This is the **Project Base Point**.
- The backend keeps all coordinates in full precision. Only what is sent to the 3D view is expressed
  relative to the base point, so the view works with small numbers.
- You do not set or move the base point. Files that Builder writes for other programs (the corridor
  envelope) carry real coordinates, not view coordinates.

To see the base point, click one of the group headings in the **Layers** panel (**Tracks**, **Terrain** or
**Imagery**) so that no single item is selected. The **Inspector** panel then shows the project, and its
**Base point** row reads, for example, *E -733000.000 · N -1024800.000 · H 200.000*.

## Looking at an alignment

1. Click the alignment's row under **Tracks** in the **Layers** panel.
2. Read the **Inspector** panel.

![The Inspector panel showing an alignment: name, mode, stations, length and the idealised-profile checkbox](../img/03-inspector-alignment.png)

| Row | Meaning |
|---|---|
| **Name** | The alignment's name. You can type a new one (1 to 120 characters). |
| **Mode** | The kind of line: *Heavy rail*, *Tram*, *Trolleybus* or *Service road*. It selects the limits of the Diagnostics view (chapter 4). |
| **Stations** | Start and end station, in km. |
| **Length** | The length in metres. |
| **Profile** | The checkbox **Vertical profile is idealised**. Tick it when the heights of the alignment are a design approximation and not measured. The **Profile** tab then says so. The option `--profile-idealised` sets the same mark at start. |
| **Warnings** | What the import noticed about this alignment, when there is anything. |
| **More properties** | Opens further rows: the alignment's internal id and its exact start and end stations. |

**Typing a station.** Every field that takes a station shows it in kilometres, `km 13.306`, and reads each of these
as the same place: `13.306`, `km 13.306`, `13306` and `13 306 m`. A whole number is metres, and a number with
decimals is kilometres; with a unit, the unit decides. The field shows whole metres and keeps the exact value, which
its tooltip gives.

Renaming an alignment or changing the checkbox changes the project, so it becomes unsaved.

## Saving and opening projects

| Command | Shortcut | What it does |
|---|---|---|
| **New** | **Ctrl+N** | Closes the open project and starts an empty one. |
| **Open…** | **Ctrl+O** | Opens a `.coypub` file. |
| **Save** | **Ctrl+S** | Saves the project to its file. A project that was never saved asks for a name first. |
| **Save As…** | **Ctrl+Shift+S** | Saves the project to a new `.coypub` file, which becomes the project's file. |
| **Pack project…** | — | Writes a copy of the project with its linked files, to send to someone else ([chapter 38](38-working-in-a-team.md#packing-a-project)). |
| **Open run…** | — | Opens a `.coypu` file as a new project. |
| **Recent** | — | Lists the last eight project files; click one to open it. A file that has gone is reported as *… no longer exists* and removed from the list. |

Rules for the file name and place:

- The name must end in `.coypub`; **Save As…** adds the extension when you leave it out.
- The folder must exist and must lie **outside** the source folder `<checkout>`.
- Saving is safe against interruption: Builder writes a temporary file beside the target and replaces the
  target only when the temporary file is complete.
- When a save fails, for example on a full disk, a message with the reason stands above the work until the project
  is saved. Your changes stay open; **Save again** tries once more and **Save As…** saves to another place.

What a `.coypub` file contains:

- the alignments, the runs and the trains;
- for every source imported **from files**, a copy of those files when it is embedded, so the project can be opened
  on another computer, or a link to them when it is linked ([chapter 38](38-working-in-a-team.md));
- for every **online source**, only its settings. When the project is opened, the very files the import read are
  taken from the local cache. If they are no longer there, the data is fetched again. Without a network
  connection such a source then opens as unavailable and comes back the next time the project is opened with the
  service reachable.

If the service has published other heights in the meantime, an online terrain that must be fetched again also
opens as unavailable: your volumes were not computed on the new heights. **Data sources** gives the reason.
Import the terrain again to use the new heights, then build the corridors again
([A terrain that is not available](22-sections-and-earthworks.md#a-terrain-that-is-not-available)). To take a
project with an online terrain to another computer without this risk, download the sheets and import them from
files.

When opening a project raised warnings, the status bar says *Opened with N warnings — see Data sources*;
the list is in the **Data sources** window (chapter 6).

The window title shows the project name, with a dot in front (`• name — COYPU Builder`) while there are
unsaved changes.

### Unsaved changes

When you start **New**, **Open…**, **Open run…**, a **Recent** file or close the window while the project
has unsaved changes, Builder asks *Save changes to <name>?*:

- **Save** saves first and then continues;
- **Don't Save** continues and discards the changes;
- **Cancel** (also **Esc** or the window's close button) returns to the project.

### A project file that was replaced on disk

Another program can put another version of the project file in its place while you work, for example a synchronised
folder. Builder notices this when you come back to its window, and at the latest when you save. It never overwrites
the new file without asking.

When you come back to the window, Builder says that the file was replaced:

- **Keep working** changes nothing. You still see the earlier version;
- **Open the new file** opens what is on the disk now. If you have unsaved changes, Builder asks about them first.

When you save, nothing is written until you choose:

- **Save As…** saves your version under another name, so you keep both;
- **Overwrite** puts your version in the place of the new file, which is then lost;
- **Cancel** (also **Esc**) leaves both as they are, and your changes stay unsaved.

A file that was only copied back with the same content raises no question.

### Unsaved changes that were kept

If Builder ends before you could save, for example after a crash, it keeps your unsaved changes on this computer. At the
next start it asks what to do with them:

- **Open them** opens the project with the changes. They are still unsaved: save them if you want them. If the project's
  file has been saved since, or is no longer there, the project opens without a file, so nothing newer is replaced;
- **Delete them…** asks once more and then deletes them for good;
- **Later** keeps them and asks again at the next start.

Kept changes are deleted after 30 days, and only the ten newest are held. Your project's own file is never changed.
Changes you gave up with **Don't Save** are not kept.

---

Previous: [Quick start](02-quick-start.md) · Next:
[The window, the cameras and the view modes](04-viewport-and-navigation.md)
