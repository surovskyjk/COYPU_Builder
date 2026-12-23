# Authoring a project through MCP

This guide is for an assistant that builds or changes a project through this server. Every tool wraps one
backend method, the same method the app calls when the user clicks. A tool that changes the project is a
command: one undoable step in the project's history, which the user sees in the app as it happens.

## Before you start

- **Write tools need `--allow-writes`.** Without the flag the server lists only the read tools, and a call to a
  write tool is refused with a sentence that names the flag. A write tool changes the project, writes a file
  or runs a program on the backend's machine. Its description says which.
- **Joined or private.** When the app is running, this session shares the project open in the app: your
  commands change what the user sees. Otherwise the session is private and starts empty: begin with
  `project_new` or `project_open`. In a joined session those two replace the app's project, so they need
  `--allow-writes` too, and they are refused while the app's project has unsaved changes.
- **Read the project first.** The resources describe it without a tool call: `coypu://project`,
  `coypu://designs`, `coypu://issues`, `coypu://review-topics` and `coypu://quantities`.
- **Find what the backend offers.** `section_list`, `rules_list`, `rule_list`, `junction_families`,
  `structure_list`, `catalogue_list` and `template_list` list the definitions a command names, each with its
  name and its SHA-256 (`hash`, `section_ref`, `sha256`).

## How to read the examples

Each example is one call per line: the tool, its arguments as JSON, and after `->` the name its result is
known by in the lines that follow. `"$main.design_id"` is the `design_id` field of the result named `main`;
a number in the path picks an item of a list (`$imported.alignments.0.alignment_id`). Text in angle
brackets is yours to fill in: `<a LandXML file>` is an absolute path to such a file. The examples run in
order, as one session.

## The model

- **Alignments and designs.** An imported alignment (LandXML, a `.coypu` bundle, IFC) is read-only. A
  **design** is an alignment you can edit: its plan is a chain of PIs (points of intersection, each with a
  radius and optional transitions), its profile a chain of VPIs (station, height, vertical radius), and its
  cant one value per curve. `design_derive` makes a design from an imported alignment, `design_create` one
  from PIs, `design_create_from_points` one from points and a template; `design_edit` changes one element.
- **Derived tracks.** `design_add_parallel` derives a parallel track from a reference design at a spacing
  rule. It follows every edit of its reference until `design_detach`.
- **Sections and corridors.** `section_assign` gives a design its cross-sections, region by region of
  stations. `corridor_build` sweeps them into a corridor: surfaces, cut and fill. Quantities and the
  earthworks checks read the corridor.
- **Objects and generators.** `object_place` places one catalogue item or assembly, on a track by its
  station and offset or in the world by E, N, H. A **generator** (`generator_create`) places many: an array
  along a track, a scatter, or a rule such as `example_catenary` (masts at the span rule and a contact wire
  per span) or `example_platform`. A generator's objects follow it when it is edited.
- **Structures.** `structure_place` places a bridge, a tunnel, a culvert or a wall on a design over a range
  of stations, from a family of `structure_list`.
- **Junctions.** `junction_place` places a turnout, a crossover, a diamond or a slip from a family of
  `junction_families`. A turnout makes its diverging leg as a design of its own, which a new design can
  continue (`continues` of `design_create`).
- **Rules and checks.** A rule pack holds the limits of a mode. `rules_set_active` makes one active;
  `checks_run` checks every design against it, and `checks_issues` lists the issues. A command that changes a
  design also answers the issues in its span (`checks`). `checks_note` records a note or an acceptance.
- **Variants.** A variant is a copy of the design rows. `variant_create` copies the active one and
  `variant_activate` chooses the one this session edits; `variant_compare` and `quantities_compare` set two
  side by side.
- **Stages.** `stage_create` adds a construction stage; `entity_set_stage` assigns objects to it.
- **The WBS.** `wbs_apply_template` applies a work breakdown structure (`{"builtin": "example"}` is the
  example); `entity_set_wbs` and its match rules put objects in its nodes. `quantities_get` groups by
  `wbs:1`, `wbs:2` and so on.
- **Quantities and prices.** `quantities_compute` measures the active variant; `quantities_get` groups the
  result; `pricelist_import`, `pricelist_set_active` and `estimate_get` price it.
- **Sheets and review.** `drawing_generate_set` makes a set of sheets along a design; `review_create` opens a
  review topic.

## Positions

- **Stations are absolute metres** along a design or an alignment, as its own start station counts them
  (an alignment that starts at 13 000 m has its first point at station 13 000). Every `s`, `s_from`, `s_to`,
  `station`, `station_from` and `station_to` is one.
- **World points are E, N, H** in the project CRS, in metres: a PI's `e` and `n`, the `points` of
  `design_create_from_points` (E, N), an object's `world` placement (`e`, `n`, `h`), the `points` of
  `measure_points`, a review topic's `pin` and camera, a camera path's points, and the `box` of a glTF
  export's extent (min E, min N, max E, max N).
- **Track anchors are (s, y)**, with a height `z` where one is needed: the station on a design, the offset
  across the track plane (left positive, in the design's direction of travel) and the height above the top
  of rail. An object's `lrs` placement and the results of `measure_points` use them. A side is `+1` (left)
  or `-1` (right).
- **The app's axes, relative to the base point.** A few methods speak the app's own frame: x = E − E0,
  y = H − H0, z = −(N − N0), where (E0, N0, H0) is the project's base point (`coypu://project`). These are
  the cameras and panoramas of `render_offline`, the cameras and the sun of `gltf_export`, the `direction` of
  `scene_sun`, and the anchors in `source_changes`. Convert with the base point; never mix the two frames.

## The workflow

### 1. The project and its data

Create a project in a CRS and import an alignment. In a joined session you work on the app's project
instead, and can skip `project_new`.

```mcp-example
project_new {"crs": "EPSG:5514"}
import_landxml {"path": "<a LandXML file>"} -> imported
```

Terrain and imagery come in through `import_inspect` (it reads a file and changes nothing) and `import_run`.

### 2. A design

Derive a design from the imported alignment, or create one from its PIs and VPIs.

```mcp-example
design_derive {"alignment_id": "$imported.alignments.0.alignment_id"} -> main
design_create {"name": "Siding", "pis": [{"e": -746470.0, "n": -1025070.0}, {"e": -746390.0, "n": -1025310.0}], "vpis": [{"station": 0.0, "height": 179.5}, {"station": 250.0, "height": 178.9}]} -> siding
```

Edit a design element by element with `design_edit`: its `edit` is one of `move_pi`, `insert_pi`,
`delete_pi`, `set_radius`, `set_transition`, `move_vpi`, `insert_vpi`, `delete_vpi`, `set_vertical_radius` and
`set_cant`. A refused edit changes nothing and says why.

### 3. Where a point lies

`measure_points` relates world points to a design: each point's station, offset and height on it.

```mcp-example
measure_points {"points": [{"e": -746470.0, "n": -1025070.0, "h": 180.0}], "design_id": "$main.design_id"}
```

### 4. Its section

Choose a section from `section_list` and assign it over a range of stations. A section with roles (a
double-track section names `other_track`) binds each role to a design in `bindings`.

```mcp-example
section_list {}
section_assign {"design_id": "$main.design_id", "regions": [{"station_from": 13000.0, "station_to": 14000.0, "section_ref": "664b9b755632d88bd8194d35804c995a4a1dc56d63a289004ec8c1dea1a9edbc"}]}
```

### 5. The rule pack and the systems

Make the example pack of the mode active, so the checks and the rules read its limits, then place the
catenary along the track by its rule.

```mcp-example
rules_set_active {"mode": "heavy_rail", "hash": "fa49dfb7f4881297b85da5828646cced2c185ffb6f7df13d45e027b999d59e05"}
generator_create {"kind": "rule", "ref": "", "spec": {"kind": "rule", "rule": "example_catenary", "inputs": {"tracks": [{"design": "$main.design_id", "s_from": 13000.0, "s_to": 14000.0}], "side": -1}}, "name": "Catenary"} -> catenary
```

`generator_set` changes a generator, and its objects follow. `object_place` places one item.

### 6. Junctions and structures

Place a turnout at a station of the design. Its diverging leg is a new design, named in `legs`.

```mcp-example
junction_place {"family": "heavy_rail_turnout_r300_1in9", "placement": {"main": "$main.design_id", "station": 13500.0, "hand": "left", "direction": 1}} -> turnout
```

A crossover joins two tracks: give the second one as `placement.second`. A structure goes over a range:
`structure_place {"alignment_id": …, "s_from": …, "s_to": …, "family": …}`.

### 7. Checks and quantities

Run the checks, then read the open issues in `coypu://issues` or with `checks_issues`. Compute the
quantities, then read them grouped in `coypu://quantities` or with `quantities_get`.

```mcp-example
checks_run {}
checks_issues {"severity": "error"}
quantities_compute {}
quantities_get {"group_by": ["wbs:1"]}
```

A result is kept for the history position it was computed at: after an edit, `stale` is true until you run
it again. `corridor_build` sweeps a design's corridor first when the earthworks or volumes matter.

### 8. Exports

An export writes a file: give an absolute path outside the repository. An existing file is replaced only
with `"overwrite": true`.

```mcp-example
ifc_export {"path": "<an output folder>/model.ifc"}
```

The other exports work the same way: `gltf_export`, `report_export`, `drawing_export`,
`design_export_landxml`, `design_export_csv`, `review_export_bcf` and `project_save`.

## Undo and the history

Every command is one entry of the project's history, with the origin `mcp`: the user sees it in the app's
history panel beside their own, and can undo it there. `history_list` shows the entries, newest last, and the
cursor. `history_undo` and `history_redo` step through them, and `history_goto` jumps to an entry. An undo
of yours undoes the last command of the session, whoever made it: the user's or yours.

```mcp-example
history_list {}
history_undo {}
history_redo {}
```

Reads, checks, quantities, corridors and exports change no document: they make no entry.

## What writes files and what runs programs

- **Files.** `project_save`, `ifc_export`, `gltf_export`, `report_export`, `drawing_export`,
  `design_export_landxml`, `design_export_csv`, `review_export_bcf`, `history_export_recipe`,
  `export_model_dxf`, `checks_export_report`, `alignment_envelope`, `render_offline` and `render_encode`. Each takes an absolute path.
- **Programs.** `render_status`, `render_offline` and `render_encode` run the renderer and the encoder the
  user has installed.
- **The network.** `import_run` with a `provider`, and `import_inspect` with one, fetch from an online
  provider and write its cache.

All of them need `--allow-writes`.

## When a call is refused

A refusal is an error result with the backend's code and sentence (`E_BAD_PARAMS`, `E_NOT_FOUND`,
`E_FORBIDDEN`, and the method's own keys). The server checks the arguments against the tool's schema before
it calls the backend, and names each field that is wrong. A long job answers when it ends; `job_cancel`
cannot stop a job of this session while it runs, because the server sends one request at a time.
