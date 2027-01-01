# COYPU Builder — user manual

[Česky](../cs/index.md) · [Language chooser](../README.md)

## What COYPU Builder is

COYPU Builder is a 3D design tool for lines: railways, trams, trolleybus streets and service roads. You start
from an alignment (LandXML or IFC), from a COYPU project with its train runs (`.coypu`) or from nothing, and
design the line, its track and what stands around it. Trains then run along it in 3D, at the right place at the
right time, with cant and gradient applied.

What you can do with it today:

- **Look and play**: see the line in 3D, in plan and in profile, compute train runs and play them (chapters
  [4](04-viewport-and-navigation.md), [5](05-kinematic-playback.md) and [15](15-profile-and-plan-view.md));
- **Add the surroundings**: terrain, imagery, buildings, vegetation, water, drawings and models
  ([6](06-terrain-and-imagery.md), [9](09-file-formats.md));
- **Design alignments**: draw or derive a design, edit its plan, profile and cant, and add parallel tracks
  ([12](12-editing-an-alignment.md), [13](13-starting-a-design.md), [16](16-parallel-tracks.md));
- **Design the line around them**: junctions ([21](21-junctions.md)), cross-sections and earthworks
  ([22](22-sections-and-earthworks.md)), bridges, tunnels, culverts and walls ([19](19-structures.md)), platforms,
  catenary, level crossings, signals and signs ([18](18-library-and-placement.md), [20](20-systems.md)), and
  cables ([37](37-cables.md));
- **Check, count and compare**: checks against a rule pack ([17](17-checks.md)), quantities and cost
  ([24](24-quantities-and-cost.md)), variants and construction stages ([14](14-history-and-variants.md));
- **Hand over**: drawing sheets ([25](25-drawings.md)), IFC ([26](26-ifc.md)), DXF ([9](09-file-formats.md)),
  reports, review topics ([27](27-review-topics.md)), pictures and video ([28](28-presentation-and-output.md)), and
  a review in VR ([30](30-vr-review.md)).

The application has two parts that start together:

- the **client**, a Godot 4.7 application: the window, the 3D view, the cameras and the panels;
- the **backend**, a Python 3.13 service: it reads the files, computes the geometry and stores the project.
  The backend also works alone, as a command-line program.

> **Development build.** COYPU Builder is in early development. There is no installer and no published
> release: you run it from its source code, as chapter 1 describes. This manual describes only what works
> in the code today. The user interface is in English
> or Czech ([Settings](04-viewport-and-navigation.md#settings)); the screenshots show English labels.

## Where it sits in the COYPU family

| Step | Tool | What it hands over |
|---|---|---|
| 1 | **COYPU Feeder** | A LandXML 1.2 alignment made from OpenStreetMap railway lines. |
| 2 | **COYPU** | Cant, the permissible speed profile and the train run simulation, saved as a `.coypu` project. |
| 3 | **COYPU Builder** | Reads the LandXML alignment or the `.coypu` project and is where you design the line and see it and its runs in 3D. |

COYPU Builder reads the LandXML written by COYPU Feeder and by COYPU, and the `.coypu` project file of
COYPU. It does not change those files. Its own project file is `.coypub` (see
[File formats](09-file-formats.md)).

## Contents

1. [Getting it running from source](01-installation.md) — requirements, first start, where settings and
   data live, update, removal
2. [Quick start](02-quick-start.md) — one complete first session with the sample run
3. [Projects, alignments and the Project Base Point](03-projects-and-alignments.md) — opening `.coypub`,
   `.coypu` and LandXML, coordinate systems, saving
4. [The window, the cameras and the view modes](04-viewport-and-navigation.md) — ribbon, panels, status bar,
   Orbit / Wayside / Cab / In front, the driver's cab, the right-click ring, the view modes, names in the 3D view, settings
5. [Playing a train run](05-kinematic-playback.md) — computing runs, choosing a run, the strip along the line,
   stops, playback rate, shortcuts
6. [Terrain, imagery and the ground profile](06-terrain-and-imagery.md) — importing files and online
   sources, layers, the cadastral map, attribution, the Profile tab
7. [Corridor envelope and ČÚZK map sheets](07-corridor-envelope.md) — exporting the buffer polygon, finding
   and downloading the sheets that cover a line
8. [Backend command-line tools](08-command-line-tools.md) — every command of `coypu-builder-backend`, and
   the server for AI assistants
9. [File formats](09-file-formats.md) — every file the application reads and writes
10. [Troubleshooting](10-troubleshooting.md) — error messages, timeouts, questions and answers
11. [Keyboard](11-keyboard.md) — the four focus regions, moving between them with F6, and the keys of each one
12. [Editing an alignment](12-editing-an-alignment.md) — making a design from an import, dragging PIs, the
    Inspector's values, keep chainage, undo
13. [Starting a design](13-starting-a-design.md) — the ways to start a new project, project templates,
    drawing a design, PIs and VPIs in CSV
14. [History, variants and construction stages](14-history-and-variants.md) — the History tab and going to a
    change, the variant switcher, the Variants, Compare and Stages dialogs, a design object's status, stage and
    properties
15. [The profile editor and the plan view](15-profile-and-plan-view.md) — dragging VPIs, the bands under the
    profile, the plan view and its labels, the shared cursor
16. [Parallel tracks](16-parallel-tracks.md) — adding a derived track, its spacing and widening, the locked
    handles, detaching
17. [Checks](17-checks.md) — rule packs and the example packs, running the checks, live checks while editing,
    the issue list, checks in the view and the bands, a design's line speed
18. [Library and placement](18-library-and-placement.md) — the library panel, importing a model, placing one
    object, an array along a track, scattering in an area, the handles, objects following a track edit
19. [Structures](19-structures.md) — placing a bridge, tunnel, culvert or wall with two clicks, its effect on the
    earthworks, the profile and the bands, how structures follow a design edit
20. [Systems by rule](20-systems.md) — the commands, placing catenary, a platform, trolleybus wires or a
    level crossing by rule, its ghost, the swept platform, the rule's section in the Inspector
21. [Junctions](21-junctions.md) — junction families and importing them, placing turnouts, crossovers,
    diamonds and slips, the Inspector, flagged junctions, the plan view's symbols, validating the topology
22. [Sections and earthworks](22-sections-and-earthworks.md) — section regions, section parameters and the section
    file, building the corridor, a stale corridor, the cross-section panel, the Volumes row
23. [Measuring](23-measure.md) — distances, paths, areas and a point's station, offset and height on a design,
    snapping, typed lengths and angles, copying the results
24. [Quantities and cost](24-quantities-and-cost.md) — computing the quantities, the Quantities panel and its
    grouping and filters, price lists and the estimate, selecting a row's objects in the view
25. [Drawings](25-drawings.md) — the Drawings tab, the Sheets page and its sheet list, zooming and panning a sheet,
    generating a set from a drawing set definition, exporting PDF, DXF and SVG, importing templates
26. [IFC](26-ifc.md) — exporting IFC 4.3 and its options, the validation and `ifc validate`, the IFC class of an
    object and its override, importing IFC alignments and re-importing them, IFC models as context
27. [Review topics](27-review-topics.md) — adding a topic from the view, the review panel, comments, going to a
    viewpoint, importing and exporting BCF files with the open check issues
28. [Presentation and output](28-presentation-and-output.md) — the presentation look, the sun, the Output mode,
    stills, 360° panoramas, camera paths and their preview, video as a PNG sequence
29. [Offline rendering with Blender](29-offline-rendering.md) — installing Blender, the supported versions,
    photoreal stills, panoramas and camera paths, encoding to MP4, privacy
30. [Reviewing in VR](30-vr-review.md) — the first five minutes, what each button does, when VR does not start,
    the panel, the cab, the walk and the model on a table, measuring and markups, the comfort settings, the
    frame-timing log
31. [Doubling a section of line](31-doubling-a-section.md) — a tutorial: a second track, crossovers, a turnout
    and siding, a station, catenary and signals, a new bridge, stages, prices, drawings, a variant, runs and checks
32. [A tram line from a blank project](32-a-tram-line.md) — a tutorial: a double tram track with a stop, a turnout
    to a branch over a crossing, a cross street, the overhead line, a trolleybus link and a service road, then the
    stages, the estimate, the drawings and the checks
33. [Catalogue packs and layout rules](33-catalogue-packs.md) — importing a pack and its conflicts, platforms of
    different heights, a portal over two tracks, masts that avoid objects, signals by type, kilometre posts, the
    sign materials and a double-track section
34. [Section targets and picking the corridor](34-targets-and-picking.md) — points that follow a line, the
    surface a region's slopes run to, a click on the corridor or the cross-section, its driving parameters in
    the Inspector, picking a structure
35. [The Czech packs and where their values come from](35-czech-pack.md) — the packs bundled with the app, the
    sources of their values beside a section's parameter, under an issue and in Pack details…, the gauges, and the
    building rules they check
36. [Materials and textures](36-materials-and-textures.md) — importing an image, its size and mapping, using it
    for a surface or an object, the example materials
37. [Cables and their wiring](37-cables.md) — a route in a trench, a trough, ducts or on poles, cabinets and
    chambers, connecting objects to a cabinet, the table and the checks, the wiring scheme on a sheet
38. [Working in a team](38-working-in-a-team.md) — embedded and linked files, the References window and its states,
    named folders, dividing the work, packing a project
39. [Timetables](39-timetables.md) — the line's and the vehicle's timetable as tables, typing and pasting, duties,
    the check, trips as trains, spreadsheet and GTFS files
40. [How accurate is it?](40-accuracy.md) — what the numbers are good for, map and ground lengths, height systems,
    the setting-out table
41. [Walkthrough](41-walkthrough.md) — the lessons of the tutorial inside the app: looking around, a line of your
    own, section and volumes, things along the line, trains and timetables, drawings and exports, VR
42. [Drainage](42-drainage.md) — the ditches of a corridor, pipes, drains, manholes and outfalls, their levels and falls, the
    table and the checks

---

Next: [Getting it running from source](01-installation.md)
