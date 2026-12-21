# T-232 — MCP authoring: the generated tool table, its coverage test, resources and the authoring guide (backend)

**Milestone:** P4.M3 Interoperability and automation. **Depends on:** T-231 A (the recipe exclusion reasons, which
this task shares); late enough that most Phase 4 methods exist (scheduled in batch P4-8). Every method added after
it must be placed in the table by its own task.
**ADRs:** 0028 §4 (MCP authoring, amending ADR 0010's decision 6), 0010 (scopes, `--allow-writes`, file rules),
0013 §9 (one writer, origins).
**Estimate:** medium, M, 6–8 h.

## Context

D36 asks that MCP can author, since every command is an undoable IPC method, so an assistant works on a
project as a user does through the app. Today `coypu_mcp/tools.py` is a hand-written table of Phase 1 methods
(23 tools). ADR 0028 §4 decides:
- with `--allow-writes`, every command and every read-only method of the authoring surface is exposed; without it,
  only the reads;
- the table is **generated** from the protocol's method registry (`METHODS`): schemas from each method's msgspec
  parameter type, descriptions from its summary;
- **coverage is a test**: every method is either exposed or excluded with a reason, so a new method fails CI until
  it is placed;
- resources describe the project, and a short authoring guide teaches the workflow.

MCP commands enter the app's history with origin `mcp` (already so since T-146; this task tests it for the new
surface).

## Deliverables

- **`backend/packages/mcp/src/coypu_mcp/tools.py`**: the generated table replaces the hand-written tuples; the curated
  texts that exist stay as overrides (contract 2).
- **`backend/packages/mcp/src/coypu_mcp/exclusions.py`** (new): `EXCLUDED: dict[str, str]`, method → reason.
- **`backend/packages/mcp/src/coypu_mcp/resources.py`** (new, or the resource table in `server.py` moved here): the
  resources of contract 4.
- **`backend/packages/mcp/src/coypu_mcp/guide/authoring.md`** (package data): the authoring guide.
- **Tests:** `backend/tests/test_mcp_coverage.py`, `test_mcp_generated_tools.py`, `test_mcp_authoring_flow.py`;
  `test_mcp_server.py` updated where its expectations named the old table.
- **Docs:** `docs/mcp.md`, its tool list regenerated from the table: tool, method, writes, stability.

## Contract

1. **The generated table.** `build_tools(methods) -> tuple[ToolSpec, ...]`, computed once at import:
   - `tool` = the method name with `.` replaced by `_` (the existing rule; the image tool keeps its name);
   - `writes` = `spec.mutates` or `"file_write" in spec.effects`;
   - `summary` = the override text if there is one, else the method's `summary`, then the stability suffix;
   - the schema is the params type with `$ref`s inlined (the existing `params_schema`).

   Methods with stability `internal` are never exposed. `READ_TOOLS` and `WRITE_TOOLS` become the generated table split
   by `writes`, so `visible_tools` keeps its rules.
2. **Overrides.** `SUMMARY_OVERRIDES: dict[str, str]` keeps the curated texts of the existing tools (written for an AI
   reader). A new method may get one; most use their summary. A test checks that every override names an exposed
   method.
3. **Exclusions.** `EXCLUDED` lists each method not exposed and why, with reasons from a closed set:
   - `session`: session control and connection state, such as `session.hello` (`job.cancel` stays exposed, so an
     assistant can stop its own job);
   - `client_event`: methods only the app sends, such as `view.capture_result` and `review.attach_snapshot` (MCP
     attaches no snapshots in this task);
   - `binary_display`: reads whose whole answer is display data for the app (frame tables, mesh and terrain tiles,
     sheet previews). A read that returns a summary with blobs stays exposed and lists them as `blobs_omitted`, as
     `run_get` does today;
   - `internal`: stability `internal`.

   The recipe runner's `RECIPE_EXCLUDED` (T-231 A) and this table share the reason set; a method may be excluded from
   one and not the other (file-writing exports are MCP tools but recipe `exports`).
4. **Resources.** The three that exist (`coypu://project`, `coypu://alignments`, `coypu://sources`) stay as they are.
   New ones, each a `ResourceSpec` over one read method, as the existing ones are:

   | URI | Method | Content |
   |---|---|---|
   | `coypu://designs` | `project.get`'s alignments with `design: true`, with `design.get` per design if the list lacks a field | Each design: id, name, mode, station range, length, its derived tracks. |
   | `coypu://issues` | `checks.issues` | The open issues of the newest check run: id, severity, rule, message, station range. |
   | `coypu://review-topics` | `review.list` | Open review topics: GUID, title, status, priority, components. |
   | `coypu://quantities` | `quantities.get` grouped by WBS level 1 | The newest quantities summary of the active variant, with `stale`. |
   | `coypu://guide/authoring` | none (package data) | The authoring guide, as markdown. |

   Each is at most 100 000 characters (the existing cut rule). A resource whose data is missing (no check run, no
   quantities) says so in one line, not an error.
5. **The authoring guide** (at most 400 lines) explains, with method names and short examples:
   - the model: designs (PI/VPI), derived tracks, sections, corridors, objects and generators, structures,
     junctions, variants, stages, the WBS;
   - the workflow: import or create a design, set its section, place systems, add junctions and structures, run
     checks, compute quantities, export;
   - stations are absolute metres; coordinates are E, N, H in the project CRS;
   - undo, the history, and that every command is visible to the user in the app;
   - what needs `--allow-writes` and what writes files.

   Its examples are tested: each fenced example block marked `mcp-example` is run by `test_mcp_authoring_flow.py`.
6. **Gates kept.** `DESTRUCTIVE_WRITES` becomes generated (methods named `*.delete`, `*.remove`, `variant.delete`,
   `wbs.delete`, `review.delete`, and the existing `source.remove`), and the existing joined-session and network
   gates keep their behaviour.

## Acceptance criteria

1. **Coverage.** `test_mcp_coverage.py` fails when a method is neither exposed nor excluded, naming it; fails when an
   excluded method is also exposed; fails when an exclusion's reason is not in the closed set. It passes on the branch.
2. **Schemas.** Every exposed tool's schema is valid JSON Schema 2020-12 with no `$ref` left, and validates a recorded
   example call for 20 sampled methods (taken from the backend tests' own calls).
3. **Compatibility.** Every tool of the old table still exists with the same name and `writes` flag; their
   descriptions equal the old curated texts.
4. **The authoring flow.** Through the MCP server joined to a test backend with `--allow-writes`: create a project on
   the Kralupy fixture, create a design, set a section, place a catenary array, add a turnout, run checks, compute
   quantities, export IFC to a temporary folder. Every step succeeds; the history shows each command with origin `mcp`;
   one undo in the app's session undoes the last MCP command.
5. **Scopes.** Without `--allow-writes`, no write tool is listed and a call to one by name is refused; the destructive
   hint is set on every generated destructive tool.
6. **Resources.** Each resource answers on the Kralupy session within the budget of `timing_budget.py` (500 ms median); `coypu://quantities` says `stale` after an
   edit.
7. **Guide.** Every `mcp-example` block runs; the guide is at most 400 lines; it contains no absolute path and no
   product or organisation name (a test greps it).
8. **Mutants:**
   - a file-writing read listed as not writing;
   - an `internal` method exposed;
   - a generated tool losing its curated text;
   - an exclusion silently swallowing a new method (the coverage test's own mutant: a method added in the test's fake
     registry must fail it).

   Each must be killed by a named test.

## Out of scope

- Prompts (MCP prompt templates) and sampling.
- A remote MCP transport.
- Snapshots through MCP (the screenshot tool exists; attaching it to a topic is later).

## Verification

The Phase 4 conventions in `docs/tasks/README.md` apply to every check below.

- From `backend/`: `uv sync --extra gis`, then the full backend suite (`uv run pytest`).
- `ruff check` and `ruff format --check` on `. ../tools`, `check_deps.py`, and `gen_protocol_docs.py --check`
  when the protocol changed.
- `tools/make_golden.py` only when the task adds a golden; any other golden change is a finding.

## Report back

Deviations from the contract first, each with its reason; files changed outside the deliverables;
each acceptance criterion with its evidence (a test name or a measured number); the mutant table.

## As built (2026-12-21)

- **Writes.** A tool needs `--allow-writes` when its method mutates, writes a file or runs a program, the rule
  that refuses it to a read-scope connection. `project.open` and `project.new` stay read tools in a private
  session, through the named set `PRIVATE_SESSION_READS`.
- **Coverage.** 207 methods: 175 tools (71 read, 104 write, 14 of them destructive) and 32 excluded in
  `coypu_mcp/exclusions.py`: `binary_display` 21, `client_event` 7, `session` 2, `internal` 2.
- **Descriptions.** A description holds its summary once and is at most 1 000 characters, cut at a sentence's
  end with a pointer to `docs/mcp.md`. `tools/list` is about 58 000 characters without `--allow-writes` and
  189 000 with it (F277).
- **The list.** `tools/gen_mcp_doc.py` writes the generated lists of `docs/mcp.md`; its `--check` is a CI step.
- **Resources and guide.** The resources live in `resources.py`; the guide is
  `coypu_mcp/guide/authoring.md`, whose examples a test runs end to end.
- **The guide names no product.** A test checks it against a list of general software names only: the engine,
  the operating systems, the AI tools, the GIS and office programs. Four company names were taken out of that
  list at the integration, because the repository names no vendor or line owner, not even as a name a text must
  not contain.
- **`job_cancel`** cannot stop the assistant's own job yet (F276); its text says so.
