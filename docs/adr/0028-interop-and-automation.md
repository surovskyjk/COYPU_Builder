# ADR 0028 — Interop and automation: build recipes, reproducible builds, MCP authoring, BCF 3.0 and the glTF scene export

Status: accepted (2026-12-15). It amends ADR 0010's decision 6 (the MCP
server may author) and adds to ADR 0013 (ids made reproducible on request). It follows the Phase 2 definition's
D20, D33, D36 and suggestion I11, and builds on ADRs 0005, 0013, 0014, 0016, 0021 (issues), 0024 (GlobalIds and
IFC coordinates) and 0026 (VR markups).

The user's brief for Phase 4 listed ADRs 0023 to 0027. P4.M3's choices (the recipe format, reproducible ids,
BCF's place in the document, the scene format) are long-lived, so they get their own ADR.

## Context

- **D36**: MCP can author, because every command is an undoable IPC method, and a headless CLI builds a project
  from declarative files and exports.
- **I11**: a project built by the CLI from files equals the same project built in the app. P4.M3's exit is that
  proof, and it becomes the end-to-end check of the whole authoring pipeline.
- **D33**: review comments and VR markups are BCF issues linked by GUID. BCF 3.0 import and export.
- **D20**: a glTF scene export, which the Blender bridge also reads (ADR 0025).

What exists:
- the command layer with derived inverses and the history journal (ADR 0013): every entry holds its method and
  parameters;
- the MCP server (T-146) with a curated table of Phase 1 methods, read-only unless `--allow-writes`;
- the CLI with `inspect`, `envelope`, `cuzk`, `landxml` and `serve`;
- entity ids are random UUIDs: the server's are dashed `str(uuid4())`, and `kernel.ids.new_id` makes 32 hex
  characters;
- a glTF reader (T-192) but no writer;
- check issues with stable ids (ADR 0021), not stored.

## Options compared

**What the headless build reads.**

| Criterion | A desired-state project description, converted to commands | A recipe: an ordered list of commands with symbolic references | A Python script against the API |
|---|---|---|---|
| Declarative and safe (D11, N4) | yes | yes: data, no code | no: runs code |
| Maps 1:1 to what the app does | no: a converter decides the commands | yes: the same methods, the same parameters | yes |
| The app's history can be saved as one | no | yes | no |
| Proves I11 | only through the converter | directly | — |
| Verdict | later, possibly on top of recipes | **chosen** | rejected (N4) |

**How two builds are compared.**

| Criterion | Compare after renaming ids by structure | Reproducible ids: seeded, the same commands give the same ids | Compare only counts and totals |
|---|---|---|---|
| Strength | depends on the matching heuristics | exact: byte-identical canonical dumps | weak |
| Code needed | a graph matcher | an id source in the kernel and a canonical dump | little |
| Also gives reproducible IFC GlobalIds for CLI builds | no | yes | no |
| Verdict | rejected | **chosen** | rejected |

## Decision

### 1. Build recipes: `build/1`

- A recipe is a definition file (ADR 0016), `schema: coypu/build/1`:
  - `project`: the name, the CRS, the base point (`auto` or a value), and optionally a template;
  - `steps`: an ordered list. Each step is one IPC command, written as `{<method>: {params}}`, with an optional
    `as: <symbol>` and an optional `wait: true`;
  - `exports`: what to write at the end: IFC, quantities (CSV or XLSX), drawings (PDF, DXF or SVG), glTF, BCF,
    LandXML, each with a path.
- **References.** `$symbol` in a parameter stands for the id the step named `symbol` created: the `id` of its
  result, or else the first entity it added. `{file: "relative/path"}` stands for a file beside the recipe: an
  absolute path for a parameter that takes a path, or the file's text for one that takes text. A path that
  leaves the recipe's folder is refused, unless it is under `${COYPU_DATA}`.
- **Only commands and reads.** A step may name any mutating command or a read-only method. It may not name
  session, file-writing or binary display methods; exports go under `exports`.
- **Jobs.** A step that starts a job waits for it. Before `exports`, the runner waits for every background job
  the steps caused (corridor sweeps, kinematics, checks, quantities) to finish for the final revision.
- **Errors** stop the build with the step's index and line, the method, and the error key and message. Nothing
  is written, unless `--keep-partial` is given.

### 2. The headless CLI

- `coypu-builder-backend build <recipe> -o <project.coypub> [--id-seed <seed>|random] [--time <iso>] [--keep-partial]`
  runs the recipe through the server's command layer in-process, with no socket, as one session that holds the
  project lock. Its history entries carry the origin `cli` (ADR 0014 §4).
- `coypu-builder-backend export <project.coypub> --ifc … --quantities … --drawings … --gltf … --bcf … [--variant …]`
  exports an existing project through the same export code the app uses.
- Exit codes: 0 done, 1 a step failed, 2 a usage or file error, 3 an export's validation failed.

### 3. Reproducible ids and the I11 proof

- **An id source.** `kernel.ids.new_id()` reads a context variable and returns a `uuid.UUID`. By default it is
  random (UUID v4), as today. Every entity-id site in `server`, `design`, `model` and `document` calls it and
  formats the value as it does now (`str(u)` or `u.hex`), so no file format changes. Session ids, temp-file names
  and lock tokens stay random; a test greps for `uuid4(` everywhere else and names each exclusion.
- **A seeded source** gives `uuid5(namespace, f"{history_cursor}:{sha256(method + canonical params)}:{k}")`, where
  `history_cursor` is the history position the command runs at, and `k` counts the ids that command has made.
  The same command at the same history position gives the same ids in the app and in the CLI. A different command
  after an undo gets new ids. Ids are not keyed by the revision, which ADR 0013 §5 bumps on every undo and redo.
- The server sets the context variable around each command. The source is carried into the worker threads and
  process jobs that mint ids. The CLI's namespace is by default the SHA-256 of the recipe's text, so one recipe
  always builds the same ids, and so the same IFC GlobalIds. `--id-seed random` turns it off. The app uses random
  ids, except under a test-only environment variable that seeds it.
- **The history as a recipe.** `history.export_recipe {path}` writes the applied history (up to the cursor) as a
  recipe: each entry a step, ids created by earlier entries replaced by symbols, and every embedded source file
  and imported definition written beside it, so the recipe is self-contained. An untracked entry refuses the
  export with its key. A command that reads a result no step makes, such as a built corridor, keeps what it read
  in the params of its own entry and takes it from there when they are given (T-330).
- **The canonical dump.** `coypu_document.canonical.dump(project) -> bytes` writes every table as sorted JSON
  lines, leaving out the history and the volatile fields: times, the lock, and the history's origin. Two dumps
  are compared byte for byte.
- **The proof (I11).** A client integration test builds a reduced scenario through the app's tools with the
  backend seeded. Its history is exported as a recipe. The CLI builds that recipe with the same seed. The two
  canonical dumps are identical. Scenario 1 and scenario 2 are then built both ways in the exit gate.

### 4. MCP authoring (amends ADR 0010's decision 6)

- With `--allow-writes`, the MCP server exposes every command and every read-only method of the authoring
  surface: designs, sections, corridors, junctions, objects and generators, structures, rules and checks,
  variants, stages, the WBS, quantities, sheets, review topics, history and the exports. Without it, only the
  reads.
- Tool schemas are generated from each method's msgspec parameter type. Each tool's description names the
  method, its stability, and whether it writes files.
- **Coverage is a test.** Every method in the registry is either exposed or listed in an exclusion table with its
  reason (session control, binary display data, the client's own events). A new method fails the test until it
  is placed.
- Resources: a project summary, the designs, the open issues and review topics, and the latest quantities
  summary. A short authoring guide is a resource too, so an assistant learns the workflow from the server.
- Commands from MCP enter the same history with the origin `mcp` (ADR 0013 §9), and the app shows them.

### 5. BCF 3.0

- **Review topics are entities.** A `review_topic` is shared by all variants (its `variant_id` is null, as
  context is), and edited by commands (`review.create`, `review.update`, `review.comment`, `review.delete`,
  `review.import_bcf`), all undoable. It holds:
  - its GUID, title, type, status, priority, labels, description, author and dates, assignee and due date;
  - its components: entity ids, and the IFC GlobalIds of components not found in the project;
  - its viewpoints: each a camera (perspective or orthogonal) in float64 world coordinates, the selected and
    visible components, and a snapshot as a blob;
  - its comments, each with its GUID, author, date, text and optional viewpoint;
  - its origin: `app`, `vr` or `bcf`.
- **Check issues** (ADR 0021) stay derived. They become topics only on export, when asked: the topic's GUID is a
  UUID v5 of the issue id, so a re-export updates the same topic. A default viewpoint looks at the issue's
  station range from 50 m back and 20 m up.
- **The format.** `io-bcf` (a new I/O package, standard library only) reads and writes BCF 3.0 archives: the
  version file, the project extensions (topic types, statuses, priorities and labels in use), and one folder
  per topic with its markup, viewpoints and snapshots.
- **Components** are written as IFC GlobalIds, computed as the IFC export computes them (ADR 0024 §4), so a BCF
  file and an IFC file of the same project agree.
- **Camera coordinates** are the IFC export's engineering coordinates: metres relative to the base point, z up
  (ADR 0024 §2). The conversion to Godot axes lives in one place and is pinned by a golden.
- **Import** matches topics by GUID: a known topic gets the new comments (by comment GUID) and the newer fields;
  an unknown topic is added. Components are resolved through the GlobalId to the entity; unresolved ones are
  kept and shown as such. One import is one history entry.
- **The author** is a user setting (a name or an email the user types), stored in the project's topics only.
  Without it the author is "unknown".

### 6. The glTF scene export

- `gltf.export` (a job writing one GLB) exports a variant's scene: terrain inside an extent, context, tracks,
  corridor surfaces, junctions, objects and structures, with optional cameras (from camera paths or stills)
  and the sun as a directional light (`KHR_lights_punctual`).
- **Axes**: glTF's axes are the client's: `x = E − E0`, `y = H − H0`, `z = −(N − N0)`, metres. The base point,
  the CRS and the revision are in the root's `extras`.
- **Precision**: meshes are tile-local, as on the wire. Node translations carry the float64 tile origins.
- **Structure**: one node per layer group, then one per entity. Each entity node's `extras` hold its id, its IFC
  GlobalId, kind, status, stage and WBS code. Repeated meshes (sleepers, masts) are nodes sharing one mesh.
- **Materials** are glTF's metallic-roughness materials by our material names (ADR 0025 §6).
- **The writer** is ours, in `io-mesh`, with no new dependency. Its output is read back by T-192's reader in the
  tests.

### 7. Budgets

- Building scenario 1 from its recipe headless: at most 5 minutes on the laptop, exports included; scenario 2:
  at most 3 minutes.
- A recipe exported from a history of 500 entries: at most 5 s.
- A BCF archive of 200 topics with snapshots: written or read in at most 5 s. The snapshots are stored, so a
  write is mostly the disk's time: where a plain write of the same bytes is slow, 1.5 times that is allowed.
- A glTF export of scenario 1: at most 60 s and 1 GB.

## Alternatives rejected

- **Scripts as recipes.** They run code (N4).
- **Ids matched by structure** to compare two builds. A heuristic matcher could pass two different projects.
- **Review topics as derived data.** Reviewers' comments are user data; they must survive and be undoable.
- **Check issues stored as topics.** ADR 0021 keeps issues derived; storing them would go stale with every edit.
- **A BCF library dependency.** The format is a small zip of XML files; the standard library suffices.

## Consequences

- `kernel.ids` gains the id source. Pure packages may use it: a context variable is not I/O.
- `server` gains an in-process session for the CLI, the recipe runner, and `history.export_recipe`.
- `cli` gains `build` and `export`. `mcp` gains the generated authoring table and its coverage test.
- `io-bcf` joins ADR 0012's table (tier 4). io-mesh's row gains the glTF writer.
- VR markups (ADR 0026 §4) are review topics with the origin `vr`.
