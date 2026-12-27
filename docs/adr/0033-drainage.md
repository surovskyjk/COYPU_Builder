# ADR 0033 — Drainage: a network of nodes and links, drained areas from the corridor and the ground, and the hydraulic calculation in COYPU Designer

Status: proposed (2026-12-26, T-329). The user settled its four open points on 2026-12-26: §2 (a depth for each side),
§5 (no rainfall shipped, but links to where it is found), §6 (the calculation in Designer) and §6a (the link between a
project and its calculations). It builds on ADRs 0001 (the client computes no geometry), 0013 (commands,
follow, jobs), 0016 (definition files), 0018 (sections and corridors), 0021 (rule packs), 0022 (anchors), 0023
(drawings), 0024 (IFC), 0027 (quantities), 0029 (structures), 0030 (values and their sources), 0031 (cables) and 0032
(linked files). It amends none of them. Tasks T-330 to T-339 carry it out.

## Context

A railway designer lays ditches, trackbed drains, collectors with manholes, inlets, culverts, soakaways and
outfalls, gives them levels, finds what each one drains, sizes them, and draws plans, longitudinal sections and
tables. Builder has pieces of this today:
- **Ditches of the section.** A cut has a ditch at its foot and a fill may have one beyond its toe (ADR 0018 §3).
  They are shapes of a cross-section: their bottom runs parallel to the formation unless the depth changes.
- **Culverts** are structures (ADR 0029). They lie level, at the height of the ground under the axis.
- **One check**, `drainage.gradient`, reads the fall of the ditch or the formation's edge, not where water ends.
- **The ground and the finished ground** are both surfaces that can be sampled (ADR 0018 §6).

Nothing says that water in one element flows into another, what area feeds it, or whether it is large enough.

Three facts, measured on the present code for this decision, shape what follows:
- A table of `ditch_depth` along the track (T-320) gives a ditch any straight fall exactly, so ditches need no
  second geometry. On 2 km it makes a build of 0.3 s take about 3 s (F562).
- The shipped sections have one depth for both sides. With one parameter a side, the built-in single section
  sweeps to the same bits.
- Splitting two million ground cells into drained basins, closed hollows included, takes under a second with
  numpy and scipy alone.

## Options compared

**How the layout is held.**

| Option | For | Against |
|---|---|---|
| Free 3D polylines | nothing to resolve | no connection, no level rule, left behind by every edit of the track |
| Cable routes with other types (ADR 0031) | the path, follow and trench code exist | a route has no branch and no level of its own; water needs both, and a direction |
| Everything as placed items (ADR 0022) | the library, generators and IFC classes exist | a manhole's depth follows from the pipes, and a pipe from its two ends: neither is an item with fixed parameters |
| **A network: nodes, and links between them** | connections, levels, areas and results all hang on two entities; branches are natural | new entities, though paths, trenches and meshes are shared with cables |

**Where the hydraulic calculation lives.**

| Criterion | In Builder | Only in COYPU Designer (the user's proposal) | One engine shared by both, pinned by hash as `engines` is | An existing public program through its own file |
|---|---|---|---|---|
| One place for method and proof | yes | yes | yes, with a rule for keeping it equal | outside our hands |
| Sizes seen while drawing | at once | after a run | at once | after a run |
| Usable without Builder | no | yes | yes | yes |
| What Builder carries | rainfall, methods, their tests and their liability | an exchange file | a Rust build for each platform inside a Python app | a converter that loses what the format lacks (areas by class, ids, the user's case) |
| Works today | after its task | no: Designer's repository is empty | no | yes |
| Verdict | rejected | **recommended, on three conditions (§6)** | later, if one-click runs prove too slow | rejected as the contract; Designer may export to one |

**How drained areas are found.**

| Option | For | Against |
|---|---|---|
| Drawn by the user | exact in intent, simple | slow, and wrong after every edit |
| One raster over everything | one method | a 1 m or 2 m cell cannot hold a ditch 0.4 m wide or a crossfall of 4 % |
| **The corridor by its sections, the ground beyond it by a raster, drawn areas on top** | exact where the design is exact; the raster only where the ground is measured anyway; the user has the last word | two methods that must meet at the daylight line without a gap |

## Decision

### 1. Two entities: `drainage_node` and `drainage_link`

- **A node** is a place where water enters, turns, joins or leaves: `manhole`, `inlet`, `soakaway`, `outfall`, or
  `joint` (nothing built: the high point of a ditch, a ditch running into another). It stands by a placement of
  ADR 0022, at a station and offset or at a point of the plan.
- **A link** carries water from one node to another. The order of its ends is the direction of flow the designer
  means.

  | Kind | Its geometry |
  |---|---|
  | `section_ditch` | the ditch the corridor already has on one side of a design between two nodes. No second geometry, no second excavation |
  | `ditch`, `channel` | an open profile of its own, along a design or through points: a catch ditch above a cut, an outlet to a stream |
  | `drain` | a trackbed drain: a perforated pipe in a filter trench |
  | `pipe` | a collector or a connection, a crossing under the track included |
  | `culvert` | a culvert that is a structure (ADR 0029), named by its id. It stays a structure |

- **The course of a pipe** between two nodes is straight in plan, as it is built, or runs along the design. The
  two differ by more than 1 m over 50 m at a radius of 300 m, so it is a property and not a drawing style.
- **Built parts are definitions**, `coypu/drainage_part/1` (ADR 0016), held by hash, with `sources` (ADR 0030): the
  profile of a ditch, a channel or a pipe with its trench, a manhole, an inlet, a soakaway, an outfall. The
  built-in ones are synthetic with round values.
- Nothing is rail-only. A kerb inlet of a street and a rail drain of a tram are inlets with other parts.

### 2. Levels belong to the nodes, and gradients are read

- **Each node has one invert rule**: a height (`absolute`), a height above or below the top of rail (`track`), or a
  height above the bottom of the section's ditch there (`ditch`). A link's end may lie higher than its node by a drop.
- **A gradient is never stored.** It follows from two inverts and the length, so no network can contradict itself.
  Asking for a gradient is a command that sets the inverts beyond it, as one undo step.
- **What stands beside a track takes `track`** by default, so raising the line raises its drainage and keeps every
  fall. An outfall takes `absolute`, for the stream does not follow the design.
- **A section's ditch gets its own fall through the section.** The command that grades it writes a table of the
  ditch's depth into the region (T-320). The shape, the volumes, the cross-section and the drawings follow with
  no code of their own. For this the shipped sections get a depth for each side, their shapes unchanged.
- **A culvert gets an invert at each end**, both optional. Without them it lies as today.

### 3. The network is derived from the ends

- A **system** is a set of links joined by nodes. Each has a direction and must reach an outfall or a soakaway.
- A node may have several links in. Several links out are allowed and named, for how the water divides is the
  calculation's affair. A loop in the direction of flow is an issue.
- Nothing derived is stored: lengths, levels on the way, depths, systems, areas and issues come from the document
  as it is (ADR 0013 §4). Stations follow an edit of the design in the same command, as cables do.

### 4. Drained areas

1. **Inside the corridor** each section says where its water goes. Rain falls through the ballast to the formation
   and runs down its crossfall; other surfaces shed it as they lie. Following the links downhill ends at a ditch, a
   drain, or the fill's slope. Between two sections the area is that of the plan.
2. **Beyond the daylight lines** the ground is sampled in cells, each cell drains to its steepest neighbour, and
   hollows spill over their lowest rim. A path ends at an element, at a structure's opening, at the corridor or at
   the edge of the sampled box. A hollow deeper than a chosen depth keeps its water and is listed.
3. **Drawn areas** (`drainage_area`, an entity) come before both: a polygon with a surface class, an element it
   drains to, or both.
4. **Every square metre is accounted for**: to an element, to a hollow, past the elements, or out of the box. The
   parts add up to the whole, and what no element collects is shown, not dropped. An area cut by the edge of the
   box or of the terrain is marked, for its true size is not known.
5. **Classes, not coefficients, belong to the area.** A surface is `ballast`, `formation`, `slope`, `paved`, `roof`,
   `grass`, `woodland`, `open_ground` or `water`. The runoff coefficient of a class is a value of the calculation
   case (§5), so another method or another authority changes one file. Builder shows the sum of area times
   coefficient, which is geometry with a weight.

### 5. The calculation case is the user's file

- `coypu/drainage_case/1` is a definition with `sources`: the method's name and settings, the return period, the
  rainfall as a table of durations and intensities, the runoff coefficient by class, the roughness by material, the
  least time of entry, and the inflow of a drain per metre.
- **Builder ships no rainfall of any place.** It ships one example with made-up round values that says so. Rainfall
  is typed or pasted as a table.
- **It says where values are found.** A list in the catalogue names public sources of design rainfall with their
  publisher, the area they cover, what they give and their address. The dialog shows it beside the table, and a click opens the page in the
  browser. Builder never reads from these pages. The source chosen goes into the case's `sources`, so a result can be traced to it.
- **Limits stay in rule packs** (ADR 0021): the largest fill, the least and greatest velocity, the least gradient and
  cover, the greatest distance of manholes. They go into the exchange file beside the case.
- The first method is the rational one with Manning's formula, for the small areas beside a track. The case names
  the method as text, so Designer can add others without a change of the format.

### 6. The hydraulic calculation lives in COYPU Designer

**The proposal is right, on three conditions.** Hydraulics is dimensioning, and dimensioning is what Designer is
for. Its methods need their own proofs, and an answer of two programs that differ is worse than none. But Designer
holds no code yet, and a designer sizes pipes while drawing them. So:
1. **The exchange file comes first**, with its schemas and worked examples in `shared/exchange/drainage/`. Builder's
   tests and Designer's read the same files, and Designer pins them by SHA-256. Every slice before it is useful
   without it.
2. **Designer answers from a command line.** Builder then runs it by one button, with the file behind it. The file
   can also be carried by hand.
3. **Builder computes no flow, no capacity and no fill, not even as a hint.** Where there is no result it says so.

**The two files** are JSON, metres, seconds and cubic metres throughout:
- **`coypu/drainage_request/1`**: the nodes, links with their profiles as numbers, areas by class with their longest
  path and its drop, the case as text with its hash, the limits, and the coordinate system. Ids are the entities' own.
- **`coypu/drainage_result/1`**: for each link the flow, capacity, velocity, depth and fill; for each node the water
  level and what spills; for a soakaway the storage and the time to empty; the method and values really used;
  messages; and proposals of another part.

**The fingerprint** says whether a result is still true.
- Builder writes one token for each system: a SHA-256 each of the case, the limits, that system's nodes and links, and
  its areas, with lengths rounded to 1 mm and areas to 0.01 m² first, so the last bit of a float changes nothing.
- Designer copies the token into the result and never computes one, so two languages need not agree on a hash.
- The token covers a whole system, not one pipe. A change downstream can raise the water upstream, so a finer token
  would call a wrong value current.
- A result whose token differs from the present one is shown as out of date, with its numbers marked, in every view,
  sheet and report. It is never used by a check.
- Corridors and areas are not saved, so after a project is opened the state is not known until they are computed. It is
  then shown so, and no check uses the result.

**The result is stored** as an entity of the variant, by an undoable command, because Builder cannot make it again.
It is data from outside: its size, ids and numbers are checked before anything is written. **A proposal changes
nothing** until the user takes it, by a command like any other.

### 6a. A project and its calculations are linked both ways

A result alone does not say which file it was calculated in, nor whether that file has moved on.
- **A calculation** is an entity of the variant: a name, a link to Designer's own file, the id Designer gave that file, and
  the systems it covers. A variant may have several; a system belongs to one of them at a time.
- **The link follows ADR 0032**: a path relative to the project or to a named root, with size and SHA-256, never an
  absolute path. Builder knows the file by its content's hash and never reads inside it.
- **Two questions are asked apart**, because their answers differ:

  | Question | Compared | Answers |
  |---|---|---|
  | Does the result still fit the design? | the system's token | current, out of date, not known, none |
  | Is it the calculation's last word? | the file's hash in the result with the file now | same, changed since, missing, not checked |

- **The other direction**: the request carries the ids of the project and the variant, and Designer keeps them with
  the tokens. So Designer can name the project a calculation belongs to, and say from a new request what has changed.
- Nothing is taken over by itself. A newer result beside the calculation is offered, and taking it is a command.
- *Pack project…* takes the calculation files along.

### 7. What Builder shows without Designer

| Question | Without Designer | With a current result |
|---|---|---|
| Where does it run, how deep, how steep? | yes | yes |
| Does all water reach an outfall? Is there a low point without an outlet? | yes | yes |
| Which area drains where, by surface, and the weighted sum? | yes | yes |
| Cover, manhole distance, clashes with cables, masts, structures | yes | yes |
| Plans, sections, longitudinal sections, schemes, tables | yes, with the hydraulic columns empty | complete |
| Quantities, prices, IFC | yes | yes, with the flows as properties |
| How much water flows, what a pipe carries, how full it runs | **no** | yes |
| Whether a ditch or a pipe is large enough | **no** | yes, against the pack's limits |
| How large a soakaway must be | **no** | yes |

### 8. Checks and clashes

- A family `drainage` of pure functions, run with `drainage.list` and in the full check run, as the cables' are. Checks
  of the network need no limit: no way out, a loop, water running against the direction, a low point without an
  outlet, an end above the ground, a ditch cut off by a structure, a lost track.
- Checks with a limit take it from the active packs, and without one are listed as not checked.
- **Clashes** measure the clear distance in space between a pipe, a trench or a manhole and cables, foundations,
  structures and other pipes. Two links that share a node, and what is joined on purpose, are left out.

### 9. Drawings, quantities and IFC

- **Drawings** (ADR 0023): layers on the plan and the cross-section; a viewport kind `drainage_profile`, the
  longitudinal section along a path with its bands; a kind `drainage_scheme`, the network as a tree by station;
  tables of nodes, links and areas.
- **Quantities** (ADR 0027): a family `drainage`. A section's ditch adds its length and lining only, for its earth is
  in the cut already. Trenches are measured from the formation inside the corridor and from the ground outside.
- **IFC 4.3** (ADR 0024): the classes exist in the schema and were looked up in it.

  | Builder | IFC class (predefined type) |
  |---|---|
  | pipe, drain | `IfcPipeSegment` (`RIGIDSEGMENT`, or `FLEXIBLESEGMENT` by its part) |
  | channel | `IfcPipeSegment` (`GUTTER`) |
  | ditch of its own, a pipe's trench | `IfcEarthworksCut` (`TRENCH`) |
  | manhole | `IfcDistributionChamberElement` (`MANHOLE` or `INSPECTIONCHAMBER` by its part) |
  | inlet | `IfcWasteTerminal` (`GULLYSUMP`) |
  | soakaway | `IfcDistributionChamberElement` (`USERDEFINED`, "SOAKAWAY") |
  | outfall with a headwall | `IfcWall` (`USERDEFINED`, "HEADWALL"), as a portal's |
  | a system | `IfcDistributionSystem` (`STORMWATER`), its elements joined by ports |

### 10. Where the code goes

- `coypu_design/drainage/` (pure): parts, network, levels, areas, checks, measures, the content of the request.
- `io-designer`, a new package of tier 4: the request writer, the result reader and the run of Designer. It is named
  for the program, because later exchanges of other structures belong beside this one.
- `coypu_document/drainage_rows.py`, `coypu_server/drainage_*.py`, views in `drafting`, rows in `io-ifc`.
- The client addon `coypu_drainage`. It draws what it is sent.
- The trench shapes, piece paths and mesh helpers of the cables are shared by moving what is common to one module of
  `coypu_design`, not by copying it.

## Alternatives rejected

- **A quick full-pipe capacity in Builder.** One formula, and it would be read as the answer. It ignores the water
  that comes, the fill and what stands downstream.
- **Gradients stored beside the inverts.** Two truths that part at the first edit.
- **A second ditch drawn over the section's.** Its earth would be counted twice and its shape would leave the section.
- **A manhole as a library item.** Its depth would be typed, and wrong after the next change of a pipe.
- **Shipping rainfall of Czech stations.** No terms were found that allow it, and the values must fit the place.
- **Calculations kept inside the project file.** Designer must open its own file without Builder, and two copies would part.
- **One hash for the whole file.** A change at one end of a line would put every result of the line out of date.

## Consequences

- A designer can lay out, check, draw and count drainage before Designer exists. Sizes come only with it.
- Designer needs a task of its own for the calculation, written against the files of T-336. Their part 1 needs no code of
  Builder's, so it can be built at once and Designer can begin.
- The addresses of rainfall sources can go stale. They are data in one file, with the date they were last looked at.
- The shipped sections change their hashes once (T-331). A project keeps the text it has embedded, so its ditches
  can be graded on both sides together until its section is replaced.
- A long ditch with its own fall needs F562 solved, which T-331 does first.
- A drained area on a surface model (treetops, roofs) is not computed: only bare ground counts, as for earthworks.
- Groundwater, water in the ballast over time, pumps and flood levels of streams are not modelled.
