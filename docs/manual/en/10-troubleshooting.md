# 10. Troubleshooting

[Contents](index.md) · [Česky](../cs/10-troubleshooting.md)

The messages below are quoted as the application shows them. The window shows most problems as one sentence
in the status bar or in a message window. More detail is in the backend's log file (when you started
with `tools\run_dev.ps1`, which prints its path) or in the console from which you started the client.

## Starting

### The start script stops with an error

| Message | What to do |
|---|---|
| *uv not found; install with: winget install --id astral-sh.uv -e* | Install `uv` with that command, open a new PowerShell window and try again. |
| *Godot not installed; run tools\install_godot.ps1 first* | Run `tools\install_godot.ps1` ([chapter 1](01-installation.md#set-up-step-by-step)). |
| *the backend did not publish a discovery record on port 8765 within 60 s* | The backend did not start. Read its log file, whose path the message and the console name. Usual causes: the backend environment was not created ([chapter 1](01-installation.md#set-up-step-by-step)), or another program uses the port; start with another port: `tools\run_dev.ps1 -Port 8766`. |

### The status bar keeps reading "Calculation service"

The calculation service is the backend.

| Status | Meaning and what to do |
|---|---|
| **Calculation service: starting**, **connecting** | The client is starting the backend or connecting to it. Wait; the first start after an update takes longer. |
| **Calculation service: reconnecting** | The connection was lost and the client tries again. When the client started the backend itself, it tries five times (after 1, 2, 4, 8 and 10 s) and then shows **Calculation service: failed**. When it attached to a running backend (`run_dev.ps1`, `--attach`), it keeps trying until that backend is back. |
| **Calculation service: failed** | The client gave up. Close the window and start again. If the client cannot find `uv`, its console shows *Backend: could not locate the 'uv' executable*: install `uv` ([chapter 1](01-installation.md)). The client looks for `uv` on the `PATH` and in the winget folders under `%LOCALAPPDATA%\Microsoft\WinGet`. |
| **Calculation service: disconnected** | No backend. With `--attach`, start one first (`tools\run_dev.ps1` does it for you). |

The message *The calculation service restarted, so the project was closed.* means that the backend stopped and was started again;
open the project again. If there were unsaved changes, Builder offers to open them
([Unsaved changes that were kept](03-projects-and-alignments.md#unsaved-changes-that-were-kept)). Only when they could
not be kept does it add *Changes since the last save are lost.*

## Projects and files

| Message | Cause and what to do |
|---|---|
| *path must be outside the repository (…)* | You tried to save a project (or an envelope) inside the source folder `<checkout>`. Choose a folder outside it, for example `${COYPU_DATA}`. |
| *the project file must end in .coypub, got '…'* | Give the file the extension `.coypub`. |
| *no such folder: …* | The folder does not exist; create it or choose another. |
| *'…' is not a COYPU Builder project file (…)* | The file is not a `.coypub` project. |
| *'…' is damaged: …* | The project file is broken (for example after a copy that did not finish). Use a backup. |
| *'…' was made by a newer COYPU Builder (schema …, this version reads up to …)* | Update COYPU Builder ([chapter 1](01-installation.md#updating)). |
| *… no longer exists* | A file in the **Recent** list was moved or deleted; it is removed from the list. |
| *Opened with N warnings — see Data sources* | The project opened, but something did not load completely, typically an online source while the network was not available. Click the attribution in the status bar (or press **Ctrl+Shift+D**) and read **Project warnings**. Online sources come back the next time the project is opened with the service reachable. |
| *The calculation service did not answer in time.* | Opening and saving wait up to ten minutes. With very large imported files, try again when other work has finished. |
| *The calculation service is busy with other work; try again when it finishes.* | An import is still running. Wait for it. |

### Open run… gives an empty project

After a failed **Open run…**, Builder keeps the new, empty project and shows the reason in the status bar. The
message *not a COYPU project file* means that the file is not a `.coypu` project of COYPU.

### The Ride tab stays empty after Open run…

The **Ride** tab still says *Compute runs on the Run tab, or open a COYPU run, to play a train here* although
the file opened and the track is drawn: the COYPU project was saved without its runs, and the status bar said so when
it opened. Compute them in Builder: select the alignment and click **Compute runs** on the **Run** tab ([chapter 5](05-kinematic-playback.md#computing-runs)).

The runs you compute in Builder are not saved in the project file. After you open the project again, compute them
again.

A vehicle that is not in Builder's catalogue is no reason for an empty **Ride** tab: it is drawn as a generic train of its
length.

### A LandXML file named with --project shows nothing

The **Layers** panel lists no track. The reason is printed only in the client's console. Check the file
with `uv run coypu-builder-backend inspect <file>` ([chapter 8](08-command-line-tools.md#inspect--check-a-landxml-file)).
The most frequent reason is a file without a coordinate system (*file carries no CRS; pass --crs*): add a
`CoordinateSystem` element with an `epsgCode` to the file.

## Importing terrain and imagery

| Message | Cause and what to do |
|---|---|
| *The project has no coordinate system yet — import an alignment first* | Open a run or an alignment before you import terrain or imagery. |
| *An online source is cut to a corridor around an alignment — import an alignment first* | The same, for online sources. |
| *No coordinate system declared — choose one in Settings* / *This file declares no coordinate system — choose one* | Choose the **Horizontal CRS** in step 3. |
| *Nothing of this data lies inside the clip — widen the clip or choose none* | The data lies outside the corridor or the box. Check the **Horizontal CRS** and the **Coordinate order** first; then widen the clip or choose **None**. |
| *A file could not be found — choose it again* | The file was moved or deleted after you chose it. |
| *Calculation service busy, retrying…* | The dialog retries by itself. |
| *The calculation service stayed busy — try again in a moment.* | Try again a little later. |
| *The import is taking longer than expected — it may still finish; check the data sources before importing again* | Do not start the same import again at once; look in the **Layers** panel whether the source has appeared. |
| *The calculation service did not answer in time — try again, or import fewer files* | Import fewer files at once, or use a narrower clip. |
| *The online sources could not be listed — the calculation service did not answer.* | Wait until the status bar reads **Ready**, **Saved** or **Not saved** and open the dialog again. |
| a message that names `uv sync --extra …` | An add-on of the backend is missing. Run the whole command `uv sync --extra gis --extra mcp --extra ifc --extra pdf --extra xlsx` in `<checkout>\backend` and restart: a shorter one would remove the other add-ons. |
| *Something went wrong in the calculation — the log has the details* | Read the backend's console window. |

For an online source that is downloaded in advance, the download limit can stop the import before anything is
downloaded. Raise **Download limit** in step 3, or make the corridor narrower.

## Export envelope

| Message | What to do |
|---|---|
| *Choose where to save the file first.* | Fill in **Save to**. |
| *The file must be saved outside the project folder. Choose another folder, for example Documents.* | The target lies inside `<checkout>`. |
| *Enter the full path of the file, including its folder.* | Type a complete path or use **Browse…**. |
| *The buffer half-width must be between 1 and 5000 m.* | Correct the buffer. |
| *Choose a single alignment to limit the station range.* | With several alignments, choose one in **Alignment** first. |
| *The From station must be smaller than the To station.* | Swap or correct the values. |
| *Enter the output CRS as an EPSG number such as 4326, or leave it empty for the default.* | Type digits only. |
| *That output CRS cannot be used. Enter a projected or geographic 2D EPSG code such as 4326 or 5514, or leave it empty.* | The code is a vertical, 3D or compound system. |
| *The backend is missing its GIS add-on. Run "uv sync --extra gis --extra mcp --extra ifc --extra pdf --extra xlsx" in the backend folder, restart, then try again.* | Run the command of the message, which is that of [chapter 1](01-installation.md#set-up-step-by-step), and restart. |
| *The project has no alignments to export. Import an alignment first.* | Open a run or an alignment first. |

## The Profile tab

| Message | What to do |
|---|---|
| *Import an alignment to see its ground profile* | The project has no alignment. |
| *No terrain covers this alignment — import terrain to see the ground* | Import terrain ([chapter 6](06-terrain-and-imagery.md)). |
| *Only a surface model covers this alignment (…) — import bare-ground terrain for cut and fill* | Copernicus GLO-30 or another surface model is not used for cut and fill. Import bare-ground terrain such as ČÚZK DMR 5G or DMR 4G. |
| *The ground profile could not be computed* | Click **Retry**. |

## Questions and answers

**The keys Space, the arrows or V do nothing.**
A text field has the focus, or a dialog or menu is open. Click into the 3D view and try again.

**The track looks jagged or shimmers in the distance.**
Raise **Anti-aliasing** in **Settings**, or switch on **Temporal anti-aliasing**
([chapter 4](04-viewport-and-navigation.md#settings)).

**The 3D view is slow.**
Lower **Anti-aliasing**, switch off **Temporal anti-aliasing**, hide imagery you do not need with its eye, and
keep the online corridor narrow.

**The terrain hides the track.**
Lower **Terrain opacity** in the **Layers** panel, or switch to **X-ray** with **V**.

**Can I edit the track geometry?**
Yes, in an alignment design made from the imported alignment: drag its PIs and set their radii, transitions and
cant (see [Editing an alignment](12-editing-an-alignment.md)), and drag its VPIs in the profile (see [The profile
editor and the plan view](15-profile-and-plan-view.md)). The imported LandXML file is kept as it is.

**Can I export IFC?**
Yes: **Export IFC…** in the **IFC** menu on the **Model** tab writes an IFC 4.3 file and checks it. See
[IFC](26-ifc.md).

**Can I play the second run of a project?**
Yes: choose it in the run picker, which opens from the train in the status bar or from the last button of the **Ride** tab
([chapter 5](05-kinematic-playback.md#runs-grouped-by-vehicle)).

**Where is my data sent?**
The client talks only to the backend on your own computer (`127.0.0.1`). The backend goes online only for the
online sources you import (Copernicus data on its public storage, ČÚZK services, an OpenStreetMap server) and for the `cuzk`
commands. An AI assistant that you connect yourself reads the project too
([chapter 8](08-command-line-tools.md#the-mcp-server-for-ai-assistants-experimental)).

---

Previous: [File formats](09-file-formats.md) · Next: [Contents](index.md)
