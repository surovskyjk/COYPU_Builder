# T-146 — MCP server `coypu-builder-mcp`: attach, read-only tools, opt-in writes, resources

**Milestone:** P1.M4, its last task · **Depends on:** T-125, T-126, T-145, T-157 · **Blocks:** nothing in M4

## Context

ADR 0010 decision 6 proposed an MCP server as a separate stdio process. It attaches to a running app through
the discovery record, or starts a headless backend for batch work. It exposes the protocol's methods as MCP
tools with JSON schemas generated from the registry, and resources for the project summary, the alignments
and the sources. It is read-only by default.

The roadmap's M4 decisions, from the user on 2026-11-27:
- the server stays in M4, as its last task;
- it is read-only by default and runs over stdio;
- its clients are Claude Desktop, Claude Code and Google Antigravity;
- tools that write need the user's opt-in per session.

**A fact that changes ADR 0010's wording.** Of the protocol's 32 methods only `session.hello` and
`session.ping` are `stable`. The other 30 are `experimental`. "Expose the stable methods" would therefore
expose nothing useful.

Promoting methods to `stable` is a lasting API commitment, and it is not made here. The server exposes a
curated allow-list, and each tool's description says it is experimental. This is the architect's decision of
2026-12-03, recorded in an ADR 0010 amendment, and it can be reversed.

**The screenshot tool is Part B and is not specified yet.** It waits on a user decision:
- a live capture of what the running client shows, which needs a new backend-to-client request;
- or an offline capture of a saved project through the T-125 harness, as ADR 0010 proposed.

## Preconditions

- **The protocol:**
  - `backend/src/coypu_builder/protocol/messages.py`: `METHODS`, made of `MethodSpec(name, summary,
    stability, mutates, params, result, blobs, errors)`, with msgspec params and result types;
  - `docs/protocol/ipc.md`, the generated reference.
- **The envelope and the wire:**
  - `docs/protocol/ipc.md`, sections "Envelope and framing" and "Blob encoding";
  - `server/codec.py`;
  - the WebSocket server in `server/app.py`.
- **The discovery record and the token:**
  - `backend/src/coypu_builder/server/discovery.py`, which writes a per-user runtime file only that user can
    read, holding the port, the pid, the protocol version and the token;
  - ADR 0010 decision 2. The token is never logged, never put on a command line and never written to the
    repository.
- **The backend CLI:** `coypu-builder-backend serve`. Its first stdout line reports the token to the process
  that spawned it (T-126). Read how the Godot client supervises it: `client/core/process_supervisor.gd`.
- **A Python WebSocket client for the backend's wire:** look for the one the tests use, for example in
  `backend/tests/test_ipc_security.py` or `test_server_smoke.py`. Reuse it, or extract it if it is private
  to the tests.
- **The MCP Python SDK** (`mcp` on PyPI, version 2):
  - it requires Python 3.11 or later, and the backend is 3.13;
  - the low-level `mcp.server.Server` takes its handlers as constructor arguments: `on_list_tools`,
    `on_call_tool`, `on_list_resources` and `on_read_resource`, each `async (ctx, params) -> result`;
  - `mcp.types.Tool(name, description, input_schema, annotations=ToolAnnotations(read_only_hint=…,
    destructive_hint=…))`;
  - `CallToolResult(content=[TextContent(type="text", text=…)], is_error=…, structured_content=…)`;
  - the SDK does **not** validate arguments against `input_schema`, so the server must;
  - in-process tests use `mcp.Client(server, raise_exceptions=True)` under `pytest` with `anyio`.

  **The SDK's v2 API has been moving. Verify every name above against the installed package's own source
  before writing code, and report any difference.** That includes how to run a low-level server over stdio:
  look for the stdio transport in the installed package.
- **Read first:**
  - `docs/adr/0010-extensibility-api-plugins-mcp.md`;
  - `docs/adr/0003-ipc-protocol.md`;
  - `docs/protocol/ipc.md`, the stability tiers and the error codes;
  - `docs/tasks/task_126_api_foundations.md`, Contract.

## Deliverables

| Path | Action |
|---|---|
| `backend/pyproject.toml` | an optional extra `mcp` (`mcp >= 2, < 3`, a released version at least two weeks old); a console script `coypu-builder-mcp = "coypu_builder.mcp.server:main"` |
| `backend/uv.lock` | updated by `uv lock`, never by hand |
| `backend/src/coypu_builder/mcp/__init__.py`, `server.py`, `tools.py`, `link.py` | new: the server, the tool table, the backend link |
| `backend/tests/test_mcp_server.py` | new |
| `docs/mcp.md` | new: what the server offers, and how to add it to Claude Desktop, Claude Code and Google Antigravity |
| `docs/adr/0010-extensibility-api-plugins-mcp.md` | **not yours.** The architect amends decision 6. |
| `.github/workflows/*` | **only if** CI must install the `mcp` extra for the new tests to run. Otherwise those tests skip when `mcp` is missing, as the `gis` tests do. Report which. |

## Contract

### Running it

```
coypu-builder-mcp [--allow-writes] [--spawn | --attach]
```

- **Default is attach, then spawn.**
  - **Attach.** Read the discovery record and connect to the running backend with its token. The Godot app
    starts that backend, so the AI sees the user's open project.
  - **Spawn.** If no record exists, or the backend it names does not answer `session.hello`, start
    `coypu-builder-backend serve` as a child. Read the token from its first stdout line, as the Godot client
    does. Stop the child when the MCP session ends: stdin closes, or the process gets a terminate signal.
    Stop the whole process tree, as T-116's supervisor does.
  - `--attach` forbids spawning, and `--spawn` forbids attaching.
- **`--allow-writes`** turns on the write tools for this process's lifetime. MCP clients start one server
  process per session, so this is the user's opt-in per session. Without it, write tools are not even
  listed.
- **The token** is never printed, logged, put in a tool result, or passed on a command line.
- **stdout belongs to MCP's stdio transport.** Diagnostics go to stderr.

### The tool table (`mcp/tools.py`)

One entry per exposed method:

```python
@dataclass(frozen=True)
class ToolSpec:
    tool: str          # the MCP tool name: the method name with "." replaced by "_", e.g. "project_get"
    method: str        # the protocol method
    writes: bool       # needs --allow-writes
    summary: str       # the tool description's first line, written for an AI reader; ends with
                       # " (experimental API)" while the method is experimental
```

**Read-only tools,** always listed:

| Tool | Method | Notes |
|---|---|---|
| `project_get` | `project.get` | |
| `source_list` | `source.list` | |
| `source_get` | `source.get` | |
| `run_list` | `run.list` | |
| `run_get` | `run.get` | summary and stops only: the baked columns are blobs |
| `alignment_ground_profile` | `alignment.ground_profile` | the result's scalars and flags, not its arrays |
| `catalogue_vehicles` | `catalogue.vehicles` | |
| `crs_search` | `crs.search` | |
| `import_formats` | `import.formats` | |
| `import_inspect` | `import.inspect` | reads a file's metadata only |
| `plugins_list` | `plugins.list` | |

**Write tools,** listed only with `--allow-writes`:

| Tool | Method |
|---|---|
| `project_save` | `project.save` |
| `project_open` | `project.open` |
| `project_new` | `project.new` |
| `import_run` | `import.run` |
| `import_landxml` | `import.landxml` |
| `import_coypu` | `import.coypu` |
| `source_update` | `source.update` |
| `source_remove` | `source.remove` |
| `alignment_update` | `alignment.update` |
| `alignment_envelope` | `alignment.envelope` |
| `trainset_create` | `trainset.create` |

Not exposed, because they are binary display data: `terrain.tiles`, `terrain.tile`, `imagery.tiles`,
`imagery.tile`, `alignment.frame_table` and `alignment.track_mesh`. `session.*` is the server's own business.

**Annotations.** Read-only tools carry `ToolAnnotations(read_only_hint=True, open_world_hint=False)`. Write
tools carry `read_only_hint=False`, plus `destructive_hint=True` for `source_remove`, `project_new` and
`project_open`.

**Schemas.** A tool's `input_schema` is the method's msgspec params type, as JSON Schema:
`msgspec.json.schema(params_type)`, inlined so it has no `$ref` the client cannot resolve. A method with no
params gets `{"type": "object", "properties": {}}`.

**Validation.** The server validates `arguments` against the schema with `jsonschema` before it calls the
backend. A refusal is a `CallToolResult(is_error=True)` whose text names the field. The backend's own
`E_BAD_PARAMS` comes back the same way.

### Calling the backend (`mcp/link.py`)

- One WebSocket connection per MCP server process. It sends `session.hello` with `client="coypu-builder-mcp"`.
- Requests are serialised: one in flight at a time, which is enough for an assistant.
- A `project.state` event between requests is consumed, not returned.
- An error envelope becomes `is_error=True`, with the code and the message, for example "E_NOT_FOUND:
  unknown source_id 'x'".
- **Blobs are never sent to the model.** A result's blobs are listed as
  `{"name", "dtype", "shape", "bytes"}` under a key `blobs_omitted`.
- A tool's text result is the JSON of the protocol result, with sorted keys and two-space indents.
- **Results over 100 000 characters are cut,** with a final line saying how many characters were left out and
  which tool argument narrows the result, where one exists.

### Resources

| URI | Content |
|---|---|
| `coypu://project` | `project.get`'s result |
| `coypu://alignments` | the alignments list from `project.get` |
| `coypu://sources` | `source.list`'s result |

All three are JSON, as `TextResourceContents` with `mime_type="application/json"`. Each is read live on every
request.

### The privacy line

The server reports what the user's project holds, which the user asked it to share. It adds nothing.
- No environment variable values, except as the discovery mechanism needs.
- No paths outside the project's own fields.
- No token.

`docs/mcp.md` says plainly that the assistant sees the project's names, paths and data summaries.

## Invariants

- **The IPC protocol stays the one public API** (ADR 0010 decision 1). The MCP server is a client of it. It
  adds no backend method and calls no domain code directly.
- **The token** never appears in a log, a tool result, a command line, a file the server writes, or the
  repository.
- **Writes only with `--allow-writes`.** A test proves that the write tools are neither listed nor callable
  without it.
- **File-writing methods keep their own rules** (absolute paths, outside the repository, `overwrite`). The
  server does not loosen them.
- **No local absolute paths and no drive letters** in any file, the docs and tests included. The docs use
  placeholders such as `<path to COYPU_Builder>/backend`.
- **Privacy, hidden characters, LF:** as in every task. The hygiene tests enforce them.
- **Scratch:** your scratch files go in `scratchpad/w146/` under the architect's scratchpad directory, which
  the prompt names. Run no script you did not write, and stop no process you did not start.
- **A spawned backend is always stopped** when the server exits, on every platform, with the process tree.

## Acceptance criteria

Tests go in `backend/tests/test_mcp_server.py`. They use the in-process MCP client against a server wired to
a test backend, as the existing server tests start one. They skip when `mcp` is not installed.

1. **Tools listed:**
   - without `--allow-writes`, `list_tools` returns exactly the read-only table, with names, annotations and
     schemas;
   - with it, both tables;
   - a schema is valid JSON Schema and has no `$ref`.
2. **Reads:**
   - `project_get` returns the project;
   - `source_get` with an unknown id returns `is_error` with `E_NOT_FOUND`;
   - `run_get` returns no blob data, and lists the blobs under `blobs_omitted`.
3. **Validation:** an argument of the wrong type, or a missing required one, is refused before the backend
   is called. Assert on the link's request count.
4. **Writes gated:**
   - without the flag, calling `source_update` is an error that names `--allow-writes`, and the backend got
     no request;
   - with the flag, a synthetic source is renamed and `source_list` shows the new name.
5. **Resources:** the three URIs list and read as JSON.
6. **Attach and spawn:**
   - attach reads a temporary discovery record, through a seam for its location, and connects with its
     token;
   - a record naming a dead pid or port falls back to spawning;
   - `--attach` with no record fails with a clear message;
   - a spawned backend is gone after the server's shutdown. Check its pid.
7. **The token is never leaked:**
   - after a session, the captured stderr, every tool result and every resource hold no substring of the
     token;
   - the spawn command line holds no token.
8. **Size cap:** a result over 100 000 characters is cut, and says so.
9. **Docs:** `docs/mcp.md` gives a working `mcpServers` entry for each of the three clients, a placeholder
   path only, plus the `--allow-writes` opt-in and what the assistant can see. Test each entry by parsing
   it as JSON. Where one is TOML or a CLI command, check its shape.
10. **No regressions:**
    - `uv run pytest` is green, with and without the `mcp` extra installed;
    - `ruff check` and `ruff format --check` pass on `.` and `../tools`;
    - `gen_protocol_docs --check` passes;
    - the hygiene tests pass.

## Out of scope

- **Part B, the screenshot tool,** which waits on the user's choice.
- **Promoting any method to `stable`.**
- **Scopes in the backend session** (ADR 0010 decision 3's read and edit scopes). The opt-in is the MCP
  server's own flag for now.
- **MCP prompts and sampling, HTTP or SSE transports, and remote access.**

## Verification

```bash
cd backend
uv sync --extra gis --extra mcp
uv run pytest tests/test_mcp_server.py -v
uv run pytest
uv sync --extra gis          # without mcp: the new tests skip, the rest pass
uv run pytest
uv run ruff check . ../tools ; uv run ruff format --check . ../tools
uv run python ../tools/gen_protocol_docs.py --check
```

Also run the server by hand once over stdio, against a spawned backend. Send an `initialize` and a
`tools/list` request as JSON-RPC lines, then a `tools/call` of `project_get`. Report the exchange, with the
token redacted if it appears anywhere. It must not appear.

## Report back

- Any contract deviation first, with its reason, including every SDK name that differed from this spec.
- The files changed, with every edit outside the Deliverables marked.
- The `mcp` version pinned, and its release date.
- Each acceptance criterion with its test name.
- The test counts, with and without the extra.
- The stdio transcript.
- A mutation list. For each item below, the one-line removal and the test that fails, each restored with a
  matching SHA-256:
  - the write gate in `list_tools`;
  - the write gate in `call_tool`;
  - the argument validation;
  - the blob omission;
  - the spawned-backend shutdown;
  - the token redaction.

## Part A — review decisions (the architect, 2026-12-03)

The worker verified every SDK name against the installed `mcp` 2.3.0 and wrote the server: 40 tests, a
stdio transcript with no token in it, and six mutations each caught.

**One finding changes the design.** Every backend WebSocket connection gets its own `Session`, and a
session holds its own project (`server/app.py`, `session.py`). An MCP server that attaches to the app's
backend therefore does **not** see the user's open project. It gets an empty session of its own.
- Seeing the user's project needs the backend to let a connection join the app's session, with a read scope
  unless writes are allowed. That is ADR 0010 decision 3's scopes, put to the user as **Part C** (T-146 C) on
  the roadmap.
- Part A ships with isolated sessions. The assistant works on a private project in its own session: it
  opens a saved `.coypub`, or imports files with the opt-in.

**The worker's deviations, accepted:**
- spawning `python -m coypu_builder serve --port 0` and reading the backend's pid from its startup line;
- `jsonschema` in the extra;
- msgspec's `discriminator` dropped from the inlined schemas;
- refusals as `is_error` results;
- resources cut at 100 000 characters too;
- the helper names;
- `max_size=None` on the connection.

The fix round makes these changes.

1. **Private-session tools.** In Part A every MCP session is isolated, so `project_open` and `project_new`
   change only the assistant's private project. They join the always-listed table, with
   `read_only_hint=True`.
   - Each description says the tool replaces the assistant's private working project and never touches the
     user's open project or any file.
   - Part C, which joins the app's session, moves them back behind `--allow-writes`. Leave a comment there
     saying so.
   - `docs/mcp.md` explains the model in two sentences, and the read-only workflow: open a saved project,
     then query it.
2. **CI runs the tests.** Both `uv sync` lines in `.github/workflows/ci.yml` gain `--extra mcp`.
3. **An exact pin.**
   - `mcp==2.3.0` in the extra. It was uploaded 2026-10-02.
   - Re-lock without any `exclude-newer` option, and confirm the lock carries no such section.
   - Report the lock diff size.
4. **No orphaned backend.**
   - `coypu-builder-backend serve` and `python -m coypu_builder serve` gain `--exit-with-parent <pid>`.
     - A watchdog checks that pid about once a second, with `OpenProcess` and `GetExitCodeProcess` through
       `ctypes` on Windows and `os.kill(pid, 0)` on POSIX.
     - When the pid is gone, the backend shuts down cleanly and removes its discovery record.
   - The MCP server passes its own pid when it spawns.
   - **Test:** a throwaway parent process spawns a backend with the flag. Kill the parent hard. The backend
     exits within 5 s, and its discovery record is gone.
   - This is a CLI flag, not a protocol method, so ADR 0010's "no second API" still holds. List the backend
     files you touch.
5. **The signal path.** Add one test that sends the platform's terminate signal to a running
   `coypu-builder-mcp --spawn` process, `CTRL_BREAK_EVENT` to its group on Windows and `SIGTERM` on POSIX.
   It asserts that the spawned backend's pid is gone afterwards.

## Part A — security review decisions (the architect, 2026-12-03)

The fix round passed a security-minded review with findings, and no blocker.
- **The write gate** holds on every path tried.
- **The token** never appeared in stdout or stderr. The reviewer checked every 10-character window.
- **A spawned backend stops** on stdin close (0.25 s), on the terminate signal, and on a hard kill of the
  server (0.84 s), all on Windows.

The worker's deviations are accepted, with one exception: `project_open`'s description, reworded in decision
4.

A second fix round makes these changes.

1. **The watchdog sees a dead parent on every platform.**
   - On POSIX a zombie parent passes `os.kill(pid, 0)`. The watchdog also stops when `os.getppid()` is no
     longer the given pid. The backend is that pid's direct child, so this is exact and has no pid-reuse
     window.
   - On Windows it opens the parent once and waits on the handle (`WaitForSingleObject`), so a reused pid
     cannot keep the backend alive.
   - An exception inside the watchdog is logged once and stops the backend. A dead watchdog never fails
     silently.
   - The hard-kill test reaps the parent (`parent.wait()`) right after killing it, and allows 10 s.
   - `stop_tree` also stops the backend pid read from the startup line, if the launcher died alone.
2. **A cancelled or broken request does not lose the project silently.**
   - The link drops replies whose id is not the current request's, so a late reply to a cancelled request
     is skipped and the link is not poisoned. `CancelledError` is handled.
   - After any reconnect, whether to a fresh spawn or a new attach, the next tool result begins with one
     sentence: the backend session was restarted, so the private project must be reopened with
     `project_open`.
   - Tests: a request cancelled mid-flight, then a second request, which succeeds on the same session. A
     backend killed mid-session, then the next call, which carries the restart sentence.
3. **Redaction is proven on every path.**
   - Tests that monkeypatch the backend reply so a registered secret appears in a successful tool result
     and in a resource. Assert it is absent from what the model gets.
   - `RedactingFilter` redacts traceback text too (`exc_text` and `formatException`), with a test that logs
     an exception carrying the secret.
   - `SpawnedBackend.token` is `field(repr=False)`.
4. **"Read-only" is honest.**
   - `import_inspect` in the read table refuses `provider` and `query`, with a message naming
     `--allow-writes`. With the flag it accepts them, because provider inspection reaches the network and
     writes the provider cache.
   - `project_open` keeps `read_only_hint=True` but gets `open_world_hint=True`. Its description says it
     never changes the app's open project or the project file. It may fetch the project's online sources
     again, and it keeps working copies in a private store.
   - `docs/mcp.md` lists what a read-only session can still do:
     - a loopback backend runs;
     - working copies live in a private store;
     - provider network access and cache writes happen, to the allow-listed hosts only;
     - the tools read any absolute path the user can read, and may disclose whether a path exists.
   - "No tool changes any file" becomes "no tool changes a file of yours or the app's open project".
5. **A cool-down for the new dependencies.**
   - Every package this change adds to `uv.lock` was uploaded at least 14 days before 2026-12-03, that is
     on or before 2026-11-19. `mcp` is 2.3.0, uploaded 2026-10-02.
   - Packages already in the lock do not change.
   - The lock carries no persisted `exclude-newer` option.
   - Use `uv lock --upgrade-package <name>==<version>` with versions that satisfy the constraints, or
     another clean way.
   - If a constraint makes it impossible, for example a minimum version newer than the cut-off, report the
     package and stop there.
   - Report the before and after versions of each new package with its upload date.
6. **Hardening:**
   - the spawn command is `python -P -m coypu_builder serve …`, so the client's working directory is not put
     on `sys.path`;
   - `hello` gets a 30 s timeout of its own.
7. **Docs and text:**
   - the Claude Code command uses `--scope user`, before the server name, for a user-wide install;
   - every client entry uses `uv run --frozen --extra gis --extra mcp …`;
   - the confusing "`--project` option" sentence goes;
   - "Part C" appears in no user-facing text: docs, tool descriptions or instructions;
   - the server instructions tell the model to start with `project_open`, or `project_new`, since the
     session is private;
   - without the extra, `coypu-builder-mcp` prints one line ("install the backend with --extra mcp"), not a
     traceback;
   - `plugins_list` results pass through a scrub that replaces the user's home directory with `~`;
   - a cut resource is served as `text/plain`, not invalid JSON.

## Part A — verified (the architect, 2026-12-03)

The second fix round made decisions 1 to 7, and seven mutations each failed their tests.

**The architect's own checks:**
- with the `mcp` extra: 1305 pytest passed and 3 skipped;
- without it: 1244 passed and 4 skipped, with the MCP tests skipping at module level;
- ruff and format are clean, and `gen_protocol_docs --check` passes;
- no file has a CR or a hidden character;
- the privacy scan is clean.

**The lock:**
- 409 lines added and 1 removed (`provides-extras`);
- no persisted `exclude-newer`;
- no package that was in the lock before this task changed;
- every new package was uploaded on or before 2026-11-19, with `mcp` 2.3.0 uploaded 2026-10-02.

**The worker's deviations, accepted:**
- the launcher module, so a missing extra prints one line and no traceback;
- `watch_parent(direct_child=…)`;
- the Windows fallback to pid polling when `OpenProcess(SYNCHRONIZE)` fails;
- `stop_tree(backend_pid)`;
- the restart notice on the first result after a reconnect;
- `import_inspect` keeps `open_world_hint=False`, because the read table refuses its provider path, and the
  docs say the flag opens it.

**CI's Ubuntu job is the first run of the POSIX watchdog path** (the `getppid` check). Watch it.

## Parts C, B and D (the user's decisions of 2026-12-03)

The user decided on 2026-12-03:
- an MCP connection may **join the app's session**, read-only by default and able to edit only with
  `--allow-writes` (Part C);
- the screenshot tool captures the **live app view** (Part B);
- the **run picker** and the new **diagnostics defaults** come in this round (Part D).

The three parts run in that order, one worker each.

### Part C — joining the app's session, with scopes (backend, and the MCP link)

**Today.** Each WebSocket connection gets its own `Session` with its own project, write barrier and store
(`server/app.py: _handle_connection`, `server/session.py`). An external client therefore never sees the
user's project.

**The change.** A connection may join the session of the app connection, under a scope.

```python
class SessionHelloParams(msgspec.Struct, frozen=True):
    client: str
    client_version: str
    token: str = ""
    role: str = ""          # Part C: "app" marks the app's own connection (the Godot client); "" otherwise
    join: str = ""          # Part C: "app" joins the app connection's session instead of opening a new one
    scope: str = "full"     # Part C: "full" or "read"; a "read" connection is refused every mutating method

class SessionHelloResult(msgspec.Struct, frozen=True):
    ...                     # the existing fields
    joined: bool = False    # Part C: true when this connection shares the app's session
    scope: str = "full"
```

**Roles.**
- The Godot client says `role: "app"` in its hello. Add it in `client/core/backend.gd`. That is the only
  client change in Part C.
- At most one live connection may hold the app role. A second `role: "app"` hello is refused with
  `E_BAD_PARAMS`.

**Joining.**
- `join: "app"` attaches the connection to the app connection's `Session` object: the same project, store and
  caches.
- With no live app connection, the hello is refused with `E_NOT_FOUND` ("no app session to join"). The MCP
  link then falls back to a private session, says so once in its first tool result, and keeps the Part A
  behaviour.
- `join` and `role` together are `E_BAD_PARAMS`.

**Scope.**
- A connection with `scope: "read"` is refused every method whose `MethodSpec.mutates` is true, with a new
  error code: `E_FORBIDDEN` ("this connection is read-only"). `session.hello` and `session.ping` are always
  allowed.
- The scope belongs to the connection, not to the session. The app connection is always `full`.

**One write order per session.** Move the write-barrier chain from the connection into the `Session`. Every
mutating request of every connection of that session then waits for the one before it. Reads still wait
only for the barrier that came before them on their own connection. Keep a connection's own read-after-write
order: the F35 decision on sequential consistency per connection.

**Events.** `project.state` goes to every connection of the session.

**Lifetime.**
- When the app connection closes, its session ends as it does today: its store is released and its caches
  dropped.
- Every joined connection then gets one event, `session.ended {reason: "app_closed"}`, and from then on
  `E_NO_SESSION`.
- A joined connection that closes does not end the session.

**The MCP link** (`mcp/link.py`).
- When attaching, hello with `join: "app"`, and with `scope: "read"`, or `"full"` when the server was started
  with `--allow-writes`.
- On `E_NOT_FOUND`, fall back to a private session, and say so once.
- On `session.ended`, behave as on a reconnect: the next tool result begins with one sentence saying that
  the app closed its project session, so the assistant works on a private session now.
- When spawning, no join: a spawned backend has no app.

**Tool tables in joined mode.** In a joined session, `project_open` and `project_new` would replace the
user's project. So:
- when joined, they move back behind `--allow-writes`;
- when private, they stay in the read table.

The table depends on the mode, and `list_tools` reflects the mode of the current connection. The comment
left in Part A says where.

**Docs.**
- `docs/mcp.md` explains what the assistant now sees: the user's open project, live.
- It explains what `--allow-writes` then means: the assistant can change the user's open project. Undo
  does not exist yet.
- `docs/protocol/ipc.md` is regenerated. Write the `session.hello` summary and the new error code plainly.
- ADR 0010 decision 3 is implemented. The architect amends it.

**Acceptance (Part C).**
1. Two connections:
   - an app connection (`role: "app"`) and a joined one (`join: "app"`, `scope: "read"`);
   - the joined one sees the app's project (`project.get`, `source.list`);
   - its `source.update` gets `E_FORBIDDEN`, and the project is unchanged and not dirty;
   - with `scope: "full"` the same call succeeds, and the app connection gets `project.state` (dirty).
2. Write order across connections: two mutating calls from the two connections, interleaved, run one after
   the other in arrival order. Use a slow handler seam.
3. A second `role: "app"` hello is refused. `join` with no app connection gets `E_NOT_FOUND`. `join` and
   `role` together get `E_BAD_PARAMS`.
4. When the app connection closes, the joined connection gets `session.ended` and then `E_NO_SESSION`. A
   joined connection that closes leaves the app's session working.
5. The MCP link:
   - attach joins read-only, and with `--allow-writes` it joins `full`;
   - the tables follow the mode;
   - the fallback sentence and the `session.ended` sentence appear once each.
6. The Godot client sends `role: "app"` (a client unit test), and the live client tests still pass.
7. No token anywhere, the hygiene tests, and both backend suites, with and without the extra.

### Part C — review decisions (the architect, 2026-12-03)

The code review and the security review both passed Part C with findings. The access model holds:
- nothing gets in without the token;
- a read connection cannot raise its own scope;
- two hellos racing for the app role are handled safely.

The shared-session plumbing has four real defects, each reproduced by the reviewer, plus a gap in the read
scope and gaps in the tests. A fix round, one fresh worker, makes these changes. Items 1 to 6 are required.
Item 7 is the nits.

**1. A cancelled queued write must not release the write order early.**
- **Today.** A mutating request waits for its predecessor's `finished`, and sets its own in a `finally`
  (`server/app.py`, `_respond`). If it is cancelled while still waiting, for example because its connection
  closed, the `finally` sets `finished` at once. The next write then starts while the predecessor still
  runs.
- **Fix.** A request's `finished` is set only after both its predecessor's `finished` and its own work are
  done, whether it ran, failed or was cancelled. A cancelled waiter hands its place on: for example, it chains
  its `finished` to the predecessor's.
- **Test.** Three writes on one session, from two connections, with a slow handler seam. Close the second
  write's connection while that write is still queued. The third write must not start before the first ends.

**2. A joined request in flight when the app closes gets an answer.**
- **Backend.** When the app connection closes, each joined connection gets `session.ended` first. Then:
  - each of its requests still in flight gets an `err` frame with `E_NO_SESSION`, under its own id;
  - their handler tasks are cancelled.
- **Link.** A `session.ended` that arrives while the link waits for a reply ends that wait at once with
  `E_NO_SESSION`. It never waits out the 600 s request timeout.
- **Tests.** One for each side. The link's test uses a fake backend that sends `session.ended` and never
  answers.

**3. A joined connection that stops reading never stalls the app.**
- **Today.** `_broadcast` and `_reply` await `ws.send` on every member. A member that stops reading fills its
  socket, so the app connection's handlers block, its heartbeat included.
- **Fix.** Every connection gets an outgoing frame queue and one writer task, and every frame to that
  connection goes through them, so the order of its frames is kept. Code that sends to a connection only
  enqueues, and never awaits another connection's socket.
- **Bounds.**
  - The app connection's queue has no bound: its own backpressure stays as today.
  - A joined connection's queue holds at most `JOINED_SEND_QUEUE = 64` frames.
  - When that queue is full, the backend closes that connection with close code 1013 and logs one line
    without the token. The connection is dropped from the session, and its in-flight requests are cancelled
    as in item 2.
- **Test.** A joined connection that never reads, while the app makes 200 changes, each broadcasting
  `project.state`. The app's pings are still answered within 1 s. The silent connection is closed with code
  1013, and the app's session keeps working.

**4. An idle MCP link stays connected.**
- **Today.** The link reads the socket only inside `_exchange`, with `max_queue=16`. Seventeen unread
  `project.state` events close it.
- **Fix.** One background reader task per link connection:
  - it routes replies to their waiting calls by id;
  - it drops `project.state`;
  - it handles `session.ended` (items 2 and 5).
  - It ends with the connection, and a reconnect starts a new one.
  - No `max_queue=None`: keep a bound, and keep reading instead.
- **Test.** A joined link stays connected while idle through 100 `project.state` events, and its next call
  succeeds.

**5. The read scope also refuses file writes and network access.**
- **Today.** The read scope refuses only `mutates` methods, so it still allows two things:
  - `alignment.envelope` writes a file;
  - `import.inspect` with a `provider` fetches from the network.
- **Fix.** `MethodSpec` gains a declared field:
  ```python
  effects: tuple[str, ...] = ()   # "file_write", "network": what a call can do outside the session
  ```
  - `alignment.envelope` and `project.save` get `("file_write",)`.
  - `import.inspect` and `import.run` get `("network",)`.
- **The rule.** A `read` connection is refused with `E_FORBIDDEN` when:
  - the method `mutates`; or
  - it lists `"file_write"`; or
  - it lists `"network"` and the call uses the network. Today that is a non-null `provider` param, and the
    check reads the decoded params.

  `session.hello` and `session.ping` stay allowed.
- **Docs.**
  - `gen_protocol_docs` renders the effects beside `mutates`.
  - `docs/protocol/ipc.md` states the rule.
  - ADR 0010 decision 3 records it (the architect).
- **Test.** Parametrise over every method in `METHODS`. A read connection's outcome must follow the rule
  exactly: `E_FORBIDDEN`, or anything else for an allowed method. The test fails when a method is added
  without a decision.

**6. The tests pin the scope, and the surviving mutants are killed.** The reviewer's mutation run left these
alive. Add a test that kills each one:
- **M16:** the link joins `full` without `--allow-writes`. Assert the hello result's `scope` in both modes.
  Assert that a write over a read-joined link gets `E_FORBIDDEN` from the backend itself, by calling the
  method through the link and bypassing the tool table.
- **M22:** the link sends no scope. Assert the scope in the hello the link sends.
- **M17:** the `build_server` guard. Starting the server joined with writes refused, but a full scope
  requested, raises.
- **M10:** a repeat hello rebinds the scope. A second `session.hello` with `scope: "full"` on a read
  connection gets `E_BAD_PARAMS`, and its writes stay `E_FORBIDDEN`.
- **M13:** a closing joined connection releases the app's store. After it closes, the app's store is still
  held, and a store-backed read such as `terrain.tile` still works.
- **M15:** the project is not dropped when the app closes. Assert that the session's project is dropped.
- **M21:** the joined connection is marked ended before `session.ended` is sent. Assert that the joined
  connection receives `session.ended` before any `E_NO_SESSION`, including the in-flight answers of
  item 2.
- **The client:** `_do_handshake` stops using `hello_params`. Make the client test drive `_do_handshake`
  through a fake socket, or assert the hello frame it sends.

Also add:
- `source.update` and `alignment.update` in the joined-write test;
- the E_FORBIDDEN test parametrised over all methods (item 5).

**7. Nits.**
- **The private notice after a re-join.** It must come from the actual reconnect result
  (`mcp/link.py: _open_attached`), not from the mode before the reconnect. When a reconnect joins again,
  there is no private notice.
- **`list_tools`** must not spawn a backend in spawn mode. It answers from the mode known so far, private
  until the first call.
- **`_reply`** guards a `None` `session.project`.
- **`_broadcast(skip=)`** is unused: remove it.
- **Docs:**
  - ADR 0003 says the off-loop gate, the network gate and the write order are per session once joined. The
    architect writes this.
  - `docs/protocol/ipc.md` says `session.hello` is `mutates` but is never queued.
  - `docs/protocol/attach.md` describes the joined mode.
  - `docs/mcp.md` covers two cases:
    - private until a reconnect, when the app starts after the assistant;
    - the first call after the app closes fails, and the next works on a private session.
- **One docstring rewrap.**

**Threat model** (ADR 0010 decision 3). The read scope protects against a mistake in the MCP server's
configuration. It is not a defence against a token holder: any client with the token can hello with
`scope: "full"`, or claim the app role before the app does. The token and the loopback-only listener remain
the security boundary.

**Deliverables of the fix round.** Every path already changed in Part C, plus:
- `docs/protocol/attach.md`;
- the reviewer's probes, adapted, as tests in `backend/tests/test_session_join.py` and
  `backend/tests/test_mcp_server.py`.

The architect edits ADR 0003 and ADR 0010.

**Acceptance of the fix round.**
1. Items 1 to 6 each have the test named above, and it passes.
2. A mutation list with SHA-256 restores. For each change below, remove it, name the test that then fails,
   and restore it with a matching hash:
   - the chained `finished`;
   - the `session.ended` in-flight answer, in the backend and in the link;
   - the per-connection queue bound;
   - the link's reader task;
   - the `effects` rule;
   - each of M10, M13, M15, M16, M17, M21 and M22.
3. No regressions:
   - both backend suites, with and without the `mcp` extra;
   - the client suite, with executed equal to declared and 0 orphans;
   - ruff check and format on `.` and `../tools`;
   - `gen_protocol_docs --check`;
   - the hygiene tests.
4. No token in any log, stderr, tool result or test output, and no literal hidden characters.

### Part C — fix round 1 verified, and fix round 2 (the architect, 2026-12-04)

**Round 1 verified.** The architect re-ran the checks on the round-1 tree:
- the backend suite with the `mcp` extra;
- ruff check and format;
- `gen_protocol_docs --check`;
- a scan for hidden characters, CR bytes, vendor names, drive paths and e-mail addresses.

All are clean. The suite gave 1381 passed and 4 skipped, the worker's counts, and none of the new tests is among the 15 slowest.

**Deviations accepted:**
- one `await asyncio.sleep(0)` per frame read, so the writers run between the frames of a burst;
- `asyncio.shield` on the barrier a queued request waits for;
- `effects` declared after `errors` in `MethodSpec`;
- `list_tools` answers from the mode known so far;
- the test counts of items 3 and 4, chosen from measurements;
- M21 counts as an equivalent mutant: marking and queueing happen in one step with no await between them, and M21b, the ordering that matters, is killed.

Round 2 fixes the two points below.

**1. A started write keeps the write order until its work has really ended.**
- **Today.** A joined connection can close, or overflow and be closed with 1013, while one of its writes is
  running. Its task is then cancelled, and `_respond`'s `finally` releases the session's write order at once.
  A handler that was waiting for off-loop work, `asyncio.to_thread` behind `Session.gate`, leaves that
  thread running and changing the project. The app's next write can then run at the same time. Before
  Part C this could not happen: a closing connection ended its own session.
- **Fix.**
  - A joined connection that closes or overflows cancels only its writes that are still queued, as item 1
    of round 1 already handles.
  - A write that has started runs to its end, and its reply is dropped.
  - The session's write order is released only when that write's handler has returned, including its
    off-loop work.
  - Reads of that connection are still cancelled.
  - When the app connection closes, the session ends as today: every request, started or not, is cancelled.
    That is the pre-existing behaviour, and T-158 covers the shutdown.
- **Test.** A joined connection starts a write whose handler waits in a worker thread on an event the test
  controls, using a seam. Close that connection, then send a write from the app. The app's write must not
  start until the test releases the thread. Run the same test once with a close and once with an overflow.

**2. The app's and private connections keep their backpressure.**
- **Today.** Before round 1, a connection that stopped reading stopped the backend from reading its
  requests, because `ws.send` was awaited inline. Now its outgoing queue has no bound, and a client that
  sends without reading grows the backend's memory without limit.
- **Fix.** For a connection with no send limit (the app and private connections), the read loop waits
  before reading the next frame while that connection's outgoing queue holds `SEND_HIGH_WATER = 256` frames
  or more. It goes on when the writer has drained the queue below `SEND_LOW_WATER = 64`.
  - Only the read loop of that same connection waits. Code that queues frames for another connection never
    waits: broadcasts and `session.ended` still use `put_nowait`.
  - Joined connections keep their 64-frame bound and the 1013 close.
- **Test.** A private connection that sends 2000 `session.ping` frames and never reads:
  - the backend stops reading from it;
  - its queue stays at or below `SEND_HIGH_WATER` plus one frame;
  - once it reads again, every ping is answered, in order.

**3. Small items.**
- **Overflow.** The read loop stops reading an overflowed connection: it leaves the loop at once and does
  not route the frames that arrive after the overflow.
- **`_write_frames`** logs any exception other than `ConnectionClosed` at warning level, in one line, with
  no frame content and no token.
- **The link's `_read`** logs why it ended at debug level, again with no token and no frame content.

**Acceptance of round 2.**
1. The tests named above pass.
2. Mutations, each restored with a matching SHA-256:
   - releasing the order at cancel time instead of at the handler's real end;
   - removing the high-water wait;
   - removing the overflow stop in the read loop.

   For each, name the test that fails.
3. No regressions:
   - both backend suites;
   - the client suite, if any client file changes;
   - ruff;
   - `gen_protocol_docs --check`;
   - hygiene;
   - no token anywhere.

### Part C — re-review after round 2, and fix round 3 (the architect, 2026-12-04)

**The re-review: PASS WITH FINDINGS, no blocker and no security defect.** These held under the reviewer's
stress runs:
- the write order;
- the started-write rule;
- the backpressure;
- the read scope.

There were 40 seeds of random closes, `to_thread` handlers and `E_BUSY` pressure with four connections, and
10 overflow seeds. In every seed, at most one write thread ran at a time, writes started in arrival order,
and each connection read its own earlier writes. In a 60-mutant pass, 45 mutants were killed.

Round 3 fixes what follows. The reviewer's probes are in the architect's scratch folder `r146e`.

**1. A writer that dies closes its connection.**
- **Today.** On an exception other than `ConnectionClosed`, `_write_frames` logs and ends, but the socket
  stays open. `_pause_reads` stops waiting, and `_send` keeps queueing. The reviewer reproduced it: one
  failing send, then 5000 pings, gave an open socket, 2 replies delivered and 4997 frames queued. Before
  Part C, a failing send ended the handler and the socket closed with 1011.
- **Fix.**
  - In that branch, mark the connection closed, then close the socket with code 1011, ignoring errors on
    the close.
  - `_send` drops frames once the writer has ended.
  - The read loop then ends on `ConnectionClosed`, and `_close` runs as usual.
- **Test.** Extend the `RefusingSocket` case: after the writer ends with a `RuntimeError`, the socket is
  closed with 1011, and `outbox` does not grow on later sends.

**2. After `session.ended`, the MCP link no longer counts as joined.**
- **Today.** `BackendSession.joined` stays true after the app has closed. So:
  - `project_new` and `project_open` are refused with "would replace the project open in the app";
  - `list_tools` hides them;
  - the reconnect and its notice wait until the assistant calls some other tool.
- **Fix.** `BackendSession.joined` is false once the link's `app_ended` is set. The next call then goes
  through, and gets `E_NO_SESSION` with the notice, as `docs/mcp.md` says; the call after that works on a
  private session.
- **Test.** The app closes while no call is outstanding. The assistant then calls `project_new`: it gets the
  app-ended notice, not the joined refusal. `list_tools` lists `project_new` again.

**3. The notice after an app end follows the reconnect's result.**
- **Today.** After an app end, the next call says "works on a private session now" even when the reconnect
  joins a new app.
- **Fix.** After an app end, the notice comes from the reconnect result, as item 7 of round 1 already does
  for restarts:
  - the private sentence only when the new link is private;
  - otherwise a sentence that says it joined the app's session, without "again" when the session before was
    private.
- **Test.** The app closes, a new app connects, then the assistant calls a tool. The result says it joined
  the app's session, and never says private.

**4. The surviving mutants get tests.** Adapt the reviewer's probes:
- **A7**, the read loop's `if conn.overflowed: break` after `recv()`.
  - The case: an overflow caused by another connection's broadcast while this reader waits in `recv()`. A
    frame already in flight must not be routed.
  - Probe: `test_probe2_r146e.py::test_probe_a_frame_in_flight_when_another_connection_overflows_this_one_is_not_routed`.
- **A19**, the writer's `finally: conn.drained.set()`.
  - The case: a reader paused at the high-water mark ends when the writer ends because the peer is gone.
  - Probe: `test_probe2_r146e.py::test_probe_a_reader_paused_at_the_high_water_mark_ends_when_the_writer_ends`.
- **A18**, the boundary of the joined bound. A joined connection holds exactly `JOINED_SEND_QUEUE` frames,
  and the next frame closes it.
- **L3**, a reconnect closes the old link's socket, not only its reader.
- **L11**, `LinkOptions().scope == "read"`: the default fails closed.

**5. The socket-buffer tests stop depending on the OS's buffer sizes.** Two tests measured on this machine
could behave differently on CI's Linux:
- the loop of up to 20 000 changes in
  `test_a_joined_connection_that_never_reads_is_closed_with_1013_and_the_app_keeps_working`;
- `EVENTS = 8000` in `test_a_joined_link_stays_connected_while_idle_through_many_events`.

Rewrite both with a held-send seam, as the round-2 tests do, or another deterministic seam. Each must still
kill its mutant: MQ1 and MR1 of round 1. Keep a real-socket variant only if it is fast and its outcome does
not depend on buffer sizes.

**6. Docs.**
- `docs/protocol/attach.md` makes three wrong claims:
  - It says a client may hello again without `join` after `session.ended`. In fact a hello on an ended
    connection gets `E_NO_SESSION`, so the client opens a new connection.
  - It says a wrong token is checked before anything else. In fact the hello's own params are validated
    first (`E_BAD_PARAMS`), then the token, then the server's state. Correct the `_bind_hello` docstring to
    match.
  - It says the read scope refuses "every network call". Use the generated `ipc.md` wording instead: a
    method with the `network` effect, called with its `provider` param set.
- `docs/mcp.md`, under `--allow-writes` when joined, must say:
  - the app follows the assistant's changes only in its title and dirty flag for now;
  - after the assistant opens, creates or imports, the user should reopen the project, or wait for the
    follow-up (F70).
- Remove the dead `Session.running`, which is written and never read. Remove `LinkOptions.join_app` if
  nothing sets it to false; otherwise say why it stays.

**Out of round 3, recorded:**
- **F70:** the app does not refresh its panes after a joined connection's change. Planned with Part B's
  client work.
- **The bounds count frames, not bytes.** ADR 0003 says so.
- **`imagery.tile` and `imagery.tiles`** may stream from the project's own imagery sources for a read
  connection. That is accepted: the caller cannot steer the request, and it is not an MCP tool.

**Acceptance of round 3.**
1. Items 1 to 5 each have the test named above, and it passes.
2. Mutations, each restored with a matching SHA-256, and for each the test that fails:
   - the 1011 close on writer death;
   - `_send` dropping after the writer has ended;
   - `joined` after `app_ended`;
   - the notice chosen from the reconnect;
   - A7, A18, A19, L3, L11;
   - MQ1 and MR1 against the rewritten tests.
3. No regressions:
   - both backend suites;
   - ruff;
   - `gen_protocol_docs --check`;
   - the hygiene tests;
   - no token anywhere.

### Part C — verified (the architect, 2026-12-05)

The round-3 worker was cut off when its session ended. By then it had finished:
- the code;
- the tests;
- the mutation run;
- the suite with the `mcp` extra.

The architect checked the rest on the final files:
- **Mutations.** The worker's round-3 mutation script was re-run against the final files. It applies each
  mutant to a copy, never to the repository, and all 11 mutants were killed:
  - W1, the 1011 close on writer death;
  - W2, `_send` dropping after the writer ends;
  - J1, `joined` after `app_ended`;
  - N1, the notice chosen from the reconnect;
  - A7, A18, A19, L3 and L11;
  - MQ1 and MR1, against the rewritten tests that no longer depend on socket buffers.
- **Backend:**
  - with the `mcp` extra: 1399 passed, 4 skipped;
  - without it: 1320 passed, 5 skipped;
  - none of the new tests is among the 12 slowest.
- **Client:** 979 executed of 979 declared, 0 errors, 0 failures, 0 orphans.
- **Checks:**
  - ruff check and format are clean;
  - `gen_protocol_docs --check` is clean;
  - a scan of the 21 changed files found no hidden characters, CR bytes, vendor names, drive paths, e-mail
    addresses or `COYPU_DATA` values;
  - none of the new files is git-ignored.
- **One wording fix by the architect.** `JOINED_RESTART_NOTICE` no longer says "again". A backend restart can
  take a private session to a joined one, so "again" was wrong there. Ruff formatting followed, and the
  restart tests pass.

**Out of Part C, recorded:**
- F69: a write thread can outlive the app's close.
- F70: the app does not refresh its panes after a joined connection's change. Planned with Part B.

**Part C is done.** Part B, the live screenshot, comes next, with F70's client refresh, followed by Part D.

### Part B — the live screenshot (backend, client, MCP)

**`view.capture`.** An experimental, non-mutating method, allowed for `read` connections.
- Params: `max_width: int = 1600`, from 320 to 3840; `include_ui: bool = False`. False means the 3D view only;
  true means the whole window.
- It needs a session with a live app connection: `E_NOT_FOUND` otherwise.
- The backend sends the app connection an event, `view.capture_requested {request_id, max_width,
  include_ui}`, and waits up to 10 s. On timeout it answers `E_BUSY` ("the app did not answer").
- The client answers by calling `view.capture_result {request_id}` with one blob, `png`: the encoded PNG.
  The backend then answers the original `view.capture` with `{width, height}` and that blob.

**Checks.**
- A `view.capture_result` with an unknown or expired `request_id` gets `E_NOT_FOUND`. Only the app connection
  may send one; anyone else gets `E_FORBIDDEN`.
- The PNG is checked before it is passed on:
  - its signature;
  - width and height within the requested maximum;
  - at most 16 MiB.
- Check whether the envelope codec already accepts blobs from client to server, and the WebSocket inbound
  size limit on the backend. If either needs a change for 16 MiB, make the smallest one, and say so.

**The client** (`core/session.gd`, `scene/main.gd` or a small `view/view_capture.gd`).
- On `view.capture_requested`, it waits one rendered frame (`RenderingServer.frame_post_draw`).
- It then takes the image: the 3D `SubViewport`'s texture for the view, or the root viewport's for the whole
  window.
- It scales the image down to `max_width` if wider, keeping the aspect ratio.
- It encodes the PNG with `save_png_to_buffer()` and calls `view.capture_result`.
- The capture never changes the view: no camera move, no UI change.

**The MCP tool** `view_screenshot` is in the read table.
- It returns an MCP image content: base64 PNG, mime type `image/png`.
- In a private session it is an `is_error` result saying no app is attached.
- The 100 000-character cap does not apply to images. The 16 MiB limit does.

**Privacy.** A screenshot shows whatever the app shows. `include_ui` is false by default, and `docs/mcp.md`
says so.

**Acceptance (Part B).**
1. The backend round trip uses a fake app connection that answers the event with a small PNG:
   - the caller gets the PNG and its size;
   - a non-PNG, an oversized PNG and a wrong `request_id` are refused;
   - a silent app gives `E_BUSY` after the timeout, through a seam that shortens it.
2. On the client, a unit test feeds a `view.capture_requested` event and asserts the `view.capture_result`
   request: PNG bytes and the size limit. A live test does one round trip with the real backend.
3. The MCP tool returns an image to the in-process client, and a private session gets the error.
4. A windowed check (the architect runs it): a capture shot through the MCP server against the running app
   matches what the window shows.
5. No regressions, and no token anywhere.

### Part B — notes after Part C (the architect, 2026-12-05)

Part C is committed (`f4bf5e3`), so Part B builds on these:
- `SessionHub.app`, the app connection;
- `_send`, the per-connection outgoing queue;
- `E_FORBIDDEN`;
- `MethodSpec.effects`.

Three decisions refine the Part B contract above.

**1. The PNG is uploaded in parts.**
- **Today.** The backend's inbound frame limit is websockets' default of 1 MiB, for every connection, from
  before the hello on. The client's encoder (`client/ipc/envelope.gd: encode`) cannot send blobs yet.
- **The global limit stays.** Raising it would let a process without the token send large frames.
- **The change.** `view.capture_result` gains `part: int` (from 0) and `parts: int` (1 to 32). Each call
  carries one `png` blob of at most 512 KiB.
  - The backend reassembles the parts in order, up to 16 MiB in all.
  - The checks then run on the whole PNG.
  - Each part is acknowledged with an empty result.
  - These are refused with `E_BAD_PARAMS`, and the pending capture fails:
    - a part out of order;
    - a repeated or missing part;
    - a part over 512 KiB;
    - a total over 16 MiB.
- **The client's encoder** gains blobs: the envelope's `blobs` list and the binary tail. They mirror the
  backend's codec (`server/codec.py`), and a golden or round-trip test pins them against it.

**2. `view.capture_result` is answered at once.** It is never ordered behind the app connection's barrier,
the same rule as `session.ping` and `session.hello`. Otherwise the app's running import would hold the
capture until its 10 s timeout.
- It is `mutates: false`, with no effects.
- Only the app connection may send it: any other connection gets `E_FORBIDDEN`.

**3. Who may call `view.capture`.**
- The app connection and any joined connection may call it, `read` scope included.
- A private connection, one that has not joined the app's session, gets `E_NOT_FOUND`, as the contract
  above says.
- At most one capture runs per session at a time; a second one gets `E_BUSY`.

### Part B — review decisions (the architect, 2026-12-05)

The architect's windowed check passed: through the MCP server, `include_ui` gave a 1600×900 PNG identical pixel
for pixel to a Windows grab of the window, and the default gave the 3D view's 1000×634 rectangle of it, again
identical. The review found no blocker.

**The worker's deviations are all accepted:**
1. `view.capture_result` is tier `INTERNAL`, like its event.
2. `tools.IMAGE_TOOLS` exempts `view_screenshot` from the tool-name rule.
3. `FakeSocket.send_request` takes `blobs`.
4. `capture()` pushes no warning. Fix 2 below replaces the silence: the app now reports the failure.
5. The live test asks `max_width` 320.
6. The two mutant-killing tests.
7. The three `.uid` files are committed.

Also accepted: `CAPTURE_MAX_HEIGHT = 16384`, a bound the contract did not name.

**The fix round (one worker).**

1. **A test for each check that has none.** A mutation run showed each of these could break unnoticed.
   - Backend:
     - a PNG exactly `max_width` wide is accepted, at 320 and at 3840 (the client scales a wide window to
       exactly that width);
     - `max_width` 3840 and `parts` 32 are accepted;
     - a valid signature followed by a wrong IHDR head is refused;
     - a height of 0 is refused;
     - `include_ui: true` reaches the `view.capture_requested` event, and the MCP tool passes it through.
   - MCP: `_screenshot` with a blob of 16 MiB + 1 byte is an `is_error` result.
2. **The app reports a capture it cannot take.** Today the caller waits the full 10 s and gets "the app did
   not answer".
   - `ViewCaptureResultParams` gains `failure: Literal["", "minimized", "no_image", "too_large"] = ""`.
   - With a failure, the app sends part 0 of 1 with no blob. The backend acknowledges it with `{}` and fails
     the capture at once:

     | `failure` | The caller of `view.capture` gets |
     |---|---|
     | `minimized` | `E_BUSY`: the app's window is minimized, so it draws nothing; restore it and ask again |
     | `no_image` | `E_BUSY`: the app has no image of its view yet |
     | `too_large` | `E_INTERNAL`: the app's PNG is over 16 MiB even at the smallest width |

   - **The client checks the window first.** When it cannot draw (`DisplayServer.window_can_draw()` is false,
     as when minimized), it sends `minimized` at once. It does not wait for a frame that will never be drawn.
     A seam stands in for the window state in tests.
   - **No image:** it sends `no_image`.
   - **A PNG over 16 MiB:** the client halves the width and encodes again, down to 320. Only past that does it
     send `too_large`. The result's width and height say what was sent. Tests can lower the size limit.
3. **A refused part fails its capture at once.** This applies to every refusal of a `view.capture_result`
   whose `request_id` names the pending capture:
   - a missing or malformed blob;
   - a blob outside the frame;
   - params that do not convert, in which case the `request_id` is read from the raw params.

   The caller gets the same code and message, without waiting out the timeout. A part with an unknown or
   expired `request_id` still gets `E_NOT_FOUND` and leaves the pending capture alone.
4. **The client's pins.**
   - The golden test also compares the header's `blobs` list from the client's encoder with the golden's,
     both parsed as JSON. Today it compares only the tail.
   - `FakeSocket` in `test_backend_hello.gd` records the blobs. A test asserts that
     `Backend.request(..., blobs)` hands them to the socket.
   - The live test gains a case with several parts: a noise image whose PNG is over 512 KiB. At least two
     parts then cross the real Godot WebSocket into the real backend, which must return the PNG byte for byte.
5. **The image.**
   - Convert to `FORMAT_RGB8`, not RGBA8. A window grab has no meaningful alpha, and a pixel with alpha 0
     would show as transparent in a viewer.
   - Scale with `INTERPOLATE_LANCZOS`, not bilinear. Bilinear aliases when a 4K window is reduced to 1600.
6. **The MCP server.**
   - For the app tools, a failure to connect reports its own message. Today `_joined` masks it as "no app is
     attached".
   - The comment in `mcp/tools.py` about `project_open` and `project_new` goes back above that pair.
   - `ViewCaptureParams.max_width` carries its range: `Annotated[int, msgspec.Meta(ge=320, le=3840)]`. The
     tool schema and the docs then show it. The handler's own check stays.
7. **The protocol docs.** The generated `docs/protocol/ipc.md` says that a request may carry blobs too, under
   the 1 MiB inbound frame limit. ADR 0003 is amended to match. Change the prose in
   `tools/gen_protocol_docs.py` and regenerate.

**Not changed.**
- The overlapping cleanup guards in `_end_session` stay, as defence in depth.
- The main thread's cost of a 4K capture, about 0.4 s to encode, is accepted for a one-off capture.
- Whether the app should show that an assistant took a picture is the user's decision: F71 in the roadmap.

**Acceptance (the fix round).**
1. Each item above has a test that fails without it.
2. Both backend suites (with and without `mcp`), the client suite, the goldens, ruff and the protocol docs
   check are clean.
3. The architect re-runs the windowed check, a minimized window included.

### Part B — verified (the architect, 2026-12-05)

**The fix round's deviations are accepted:**
- `view.capture` lists `E_NO_SESSION` and `E_INTERNAL` among its errors.
- `_capture_part_reply` checks the `request_id` before the blob, so an unknown id with a bad blob gets
  `E_NOT_FOUND`.
- New internal helpers: `capture_awaits`, `read_capture_part`, `fail_capture` and `_app_refusal`.
- The private-session screenshot test now runs against a real backend, since the connect failure is no longer
  masked.
- `use_seams` takes `can_draw`, and `png_limit` and `encode_within` are new.
- The live test's connection cleanup moves to `after_test`.
- `tools/gen_protocol_docs.py` renders `Literal` values, and "No fields." for an empty struct.
- One sentence in `docs/mcp.md`.
- One client mutant survives: removing `clear_mipmaps()` is invisible, because `save_png_to_buffer` writes only
  the base level. The line stays as a guard.

**The architect's runs.**
- Backend: 1450 passed and 5 skipped with the `mcp` extra; 1362 passed and 6 skipped without it.
- Client: 1002 test cases executed of 1002 declared, with 0 failures and 0 orphans.
- `ruff check` and `ruff format --check` are clean, and so is `gen_protocol_docs.py --check`.
- `make_golden.py` changes no golden. The new `shared/golden/ipc_blob_frame.json` regenerates byte for byte.
- The worker killed 23 of 24 mutants. The survivor is the `clear_mipmaps()` line above.

**The windowed check (acceptance 4), on an isolated runtime folder with the Kralupy fixture.**
- `include_ui` gave 1600×900, identical pixel for pixel to a Windows grab of the window.
- The default gave the 3D view's 1000×634 rectangle of the grab, again identical. A capture taken while the
  opening camera move was still running showed that moment, as it should.
- Both PNGs are RGB, colour type 2.
- **Minimized window:** both captures failed in 0.01 s with `E_BUSY` and the minimized message.
- **Restored window:** the next capture was byte-identical to the settled view.
- The token appeared in no log or tool result.

### Part B also carries F70: the app follows a joined connection's changes (the architect, 2026-12-05)

**Today.** The client reads `project.state` only for the title and the dirty flag. The event also fires only
when the project's identity, name, path or dirty flag changes (`handlers.py: project_state_key`). So:
- an import, a rename or a source change made by a joined `--allow-writes` assistant into an already-dirty
  project sends no event at all;
- after `project_open` or `project_new` from the assistant, the app's panes show the old project.

**The change.**
- **The backend.**
  - `ProjectStateEvent` gains two fields:
    - `revision: int`: a per-session counter, raised by every mutating request that completed without an
      error;
    - `by_you: bool`: true in the copy sent to the connection whose request caused the event, false in the
      copies sent to the other members.
  - `project_state_key` includes the revision, so every completed change sends the event.
  - `_reply` and `_broadcast` send two frames when needed: one for the requester, one for the others.
- **The client.**
  - On a `project.state` with `by_you: false`:
    - if `project_id` differs from the mirror's, it reloads the project as on open;
    - otherwise it refreshes its project mirror and the panes that read it: sources, alignments, runs, and the
      terrain and imagery layers whose source list changed.
  - The view, the camera and the clock stay where they are.
  - A refresh is coalesced: many events in one frame give one refresh.
  - With `by_you: true` it behaves as today: title and dirty flag only.
- **Old clients** ignore the two fields, as msgspec and the client's dictionary reads do.

**Acceptance (F70).**
1. A backend test with two connections:
   - a joined full connection imports into the app's project; the app connection gets `project.state` with
     `by_you: false` and a higher revision, and the importing connection gets `by_you: true`;
   - a mutating request that fails raises no revision.
2. A client unit test feeds a `project.state` with `by_you: false`. Assert:
   - with the same project id: one refresh of the mirror and the panes, coalesced over three events in one
     frame;
   - with another id: a reload as on open;
   - with `by_you: true`: neither.
3. The note in `docs/mcp.md` about F70 is replaced by what the app now does.

### F70 — review decisions (the architect and the user, 2026-12-05)

**Status.** The F70 worker's round is green: backend 1452 and 1364, client 1010, and 10 of 10 mutants killed.
The review found no blocker. The worker's design choices are accepted:
- `_announce_change`;
- the revision raised after the reply is encoded;
- `_fetch_sources(emit_unchanged)`;
- an event without `by_you` taken as the app's own;
- `ProjectFiles.follow_switch()` with `_follow_pending`;
- `EventBus.project_switched_elsewhere`;
- the alignment and run tables kept on a refresh.

**The user's decision (2026-12-05): status notes for all three.** This also closes F71. The app says in its
status bar, outside any captured frame, when an assistant:
- changed the project: "An assistant changed the project.";
- opened a project: "An assistant opened <name>.";
- created a project: "An assistant created a new project." (the replaced project has no path);
- took a screenshot: "An assistant took a screenshot of the view." With `include_ui`, it says "of the window".

**The fix round (one worker).**

1. **Unsaved work.**
   - **The rule.** The backend refuses `project.open` and `project.new` from a joined connection while the
     session's project is dirty, with `E_BUSY`: "the app's project has unsaved changes; save it in the app,
     then ask again". The app's own connection and private sessions are unchanged.
   - **Where the check runs.** In `server/app.py`, at the request's turn in the write order, after the wait
     and immediately before `_dispatch`, never on arrival. A refusal skips `_dispatch`: no revision, no
     `mark_dirty_after_failure`, no `project.state`.
   - **Tests:**
     - over a dirty project, a refusal that leaves the project as it was;
     - over a clean project, the replacement goes ahead, and the app gets `by_you: false` with another id;
     - a joined `project.open` queued behind the app's own write that makes the project dirty is refused at
       its turn.
   - **Text to update:**
     - `JOINED_SUMMARY` in `mcp/tools.py`;
     - the method docs in `protocol/messages.py`;
     - `docs/mcp.md`, which loses "a change … not saved is then lost".
2. **A changed base point reloads** (review finding 1).
   - **The defect.** The first alignment sets `project.base_point`, and terrain tiles are placed against it,
     but the terrain revision does not change. A refresh then leaves terrain in the old frame.
   - **The fix.** When `refresh_mirror` sees the base point differ from the mirror's, it takes the reload
     path, `EventBus.project_switched_elsewhere`, instead of refreshing.
   - **Test:** a refresh whose `project.get` brings a new base point asks for a reload.
3. **A failed request that changed the project still counts** (finding 3).
   - `mark_dirty_after_failure` returns whether the content changed. When it did, the failure path raises the
     revision too, so the other members are told even when the project was already dirty.
   - The text of `ProjectStateEvent` and `ipc.md` changes to "a change of the project".
   - **Test:** a partial import into a dirty project tells the app. A failure with no change still raises
     nothing.
4. **The status notes** (the user's decision above).
   - A refresh shows its note through `EventBus.status_message`, once per coalesced refresh.
   - A reload's note must outlive the scene reload. `Session` keeps a pending status note, and the new shell
     shows it once with `show_message`. This is not `set_pending_message`, which opens a modal failure
     dialog.
   - `ViewCapture` shows its note after the last part is accepted, and only on success.
   - **Tests:** one per note, and none for a change with `by_you: true`.
5. **A replacement with the same id** (finding 5).
   - A `project.state` with `by_you: false` whose `path` differs from the mirror's is treated as a
     replacement, even when the id is the same. Opening a copy of the same file is such a case.
6. **The refresh re-checks its project after each await** (finding 6). It records `_project_id` at the start,
   and returns when the id has changed after any await, before it writes the mirror.
7. **`runs_changed` only when the runs changed** (finding 7), as for the alignments. Test it with a
   non-empty run list.
8. **Wiring and gaps (finding 2 and the untested behaviours).** Each item below gets a test:
   - the shell's connection from `EventBus.project_switched_elsewhere` to one reload, through a built
     `UiShell` with its request and reload overrides;
   - three events with another id in one frame give one reload;
   - the refresh's project-id guard;
   - the refresh's error path;
   - `follow_switch`'s failure branch;
   - the reverse direction: the app writes, and the joined member gets `by_you: false`;
   - no member gets the same event twice.
9. **Docs and nits.**
   - `docs/mcp.md`: the first alignment into an empty project moves the camera to the track start, as the
     app's own first import does. Say so instead of "the camera stays".
   - The stray `"project's "` fragment in `messages.py` near the `project.state` summary.
   - The misaligned comment in `event_bus.gd`.
   - `follow_switch` shows the open's warnings, as the app's own open does.

**Accepted as they are.**
- A joined `--allow-writes` connection may `project.save` the dirty project and then open another. The work is
  saved, not lost, and file writes are what `--allow-writes` grants.
- A reload discards client-side state that was never sent, such as a half-typed field or an open dialog. The
  note explains why.
- A `view.capture` that arrives while the scene reloads waits out its 10 s and gets `E_BUSY`.

**Acceptance (the fix round).**
1. Each item has a test that fails without it.
2. Both backend suites, the client suite, ruff, the protocol-docs check and the goldens are clean.
3. The architect runs a windowed check, with an assistant through the MCP server:
   - an import refreshes the panes and shows the note;
   - `project_new` over a dirty project is refused;
   - after a save, `project_new` reloads the app with the note;
   - a screenshot shows its note.

### F70 — verified (the architect, 2026-12-05)

**The fix round's deviations are accepted:**
1. `ProjectInfoResult` gains `warnings`, derived from the sources' `raised_on_open`. This is an additive
   contract change: a joined follower shows the open's warnings.
2. `E_BUSY` is not in the `errors` of `project.open` and `project.new`. The refusal comes from `_reply`, not the
   handler, and the registry's rule that sync handlers never list `E_BUSY` stays. The method summaries and
   `ipc.md` describe it.
3. A changed base point goes through the coalesced `_queue_switch()`.
4. A reload's note is shown after the open's warnings.
5. `fetch_runs` drops a reply that belongs to a replaced project.
6. One equivalent mutant survives: the guard after `fetch_runs`, which the guard before it covers. 25 of 26
   mutants were killed.

**The architect's runs.**
- Backend: 1460 passed and 5 skipped with the `mcp` extra; 1372 passed and 6 skipped without it.
- Client: 1031 of 1031 declared tests executed, with 0 orphans.
- ruff, the protocol-docs check and the goldens are clean; no golden changed.

**The windowed check.** The app ran with the Kralupy fixture on an isolated runtime folder. An assistant
started with `--allow-writes` drove it through the MCP server, and the window was grabbed after each step.
- `view_screenshot`: the note "An assistant took a screenshot of the view.". The view did not change.
- `alignment_update` rename:
  - the Layers panel and the status bar show the new name;
  - the note says "An assistant changed the project.";
  - the 3D view is identical pixel for pixel.
- `project_new` over the dirty project: `E_BUSY` with the unsaved-work message, in 0.01 s. Nothing in the
  window changed.
- `project_new` after a save: the app reloads, empty, with "An assistant created a new project.".
- `project_open`: the app reloads with the project and "An assistant opened saved.".
- `view_screenshot` with `include_ui`: "An assistant took a screenshot of the window.".
- The token appeared in no output, log or saved file.

**F72 (low), found by the check.** The assistant's `project_save` to a new path counts as a replacement under
fix-round item 5: the same id with a new path. So the app reloads, resets its camera and says "An assistant
opened saved.". Nothing is lost, but a save should not reload or say "opened". The fix is in `ROADMAP.md`.

### F72 — a save is not a replacement (the architect, 2026-12-05)

**Today.** The client takes a `project.state` with `by_you: false` as a replacement when the id **or the path**
differs from its mirror's (F70 fix round, item 5). An assistant's `project_save` to a new path looks just like
opening a copy of the file, so the app reloads, resets its camera and says "An assistant opened <name>.".

**The change.**
- **The backend.**
  - `Session.epoch: int = 0` rises by one when a `project.open` or `project.new` completes, whichever
    connection sent it. Nothing else raises it.
  - `ProjectStateEvent` and `ProjectInfoResult` gain `epoch: int`. The mirror then knows the epoch from
    `project.get` as well as from each event.
- **The client.**
  - A `project.state` with `by_you: false` is a replacement when its `project_id` or its `epoch` differs from
    the mirror's. That replaces the path rule.
  - With the same id and the same epoch, a new path is a save. The title and the mirror's path follow, nothing
    reloads, and the status bar says "An assistant saved the project.".
  - An event without `epoch` (an older backend) keeps the path rule.
  - Any other change refreshes, as today.
  - `by_you: true` behaves as today.

**Acceptance (F72).**
1. **Backend.**
   - The epoch rises on a completed `project.open` and `project.new`, not on a failed one, and not on any
     other method, `project.save` included.
   - The event and `project.get` carry it.
2. **Client unit tests.**
   - A save: the same id and epoch with a new path gives no reload, a new title and the save note.
   - A same-id open: a new epoch gives a reload and the opened note.
   - The fallback without `epoch` still applies the path rule.
3. **The windowed check** (the architect): an assistant's `project_save` to a new path leaves the 3D view
   identical pixel for pixel and shows "An assistant saved the project.". Its `project_open` of that file
   reloads with "An assistant opened <name>.".
4. No regressions. `docs/protocol/ipc.md` is regenerated, and `docs/mcp.md` mentions the save note.

### F72 — verified (the architect, 2026-12-05)

**Deviations accepted.**
- The epoch is raised in the handlers (`_replaced`), so the reply of `project.open` and `project.new` carries
  the new epoch.
- `project_wire._strip` drops `epoch`, which is session state, not file content.
- `ProjectInfoResult.epoch` and `ProjectStateEvent.epoch` are required fields.
- `_save_noted` keeps a refresh in the same frame from adding a "changed" note.

**Added in the same round.** A save to the project's own path is also a save: same id, epoch and path, with
`dirty` going from true to false.

**Mutants.** 15 were killed. One equivalent mutant survives: `epoch` dropped from `project_state_key`, which is
covered because an open always raises the revision.

**The worker's rule incident.** Its first client run did not isolate `LOCALAPPDATA`, so a test backend wrote its
record into the user's real runtime folder. That record may be stale after its forced stop. The question went to
the user, and F73 records the fix.

**The architect's runs.** The client suite ran isolated: `LOCALAPPDATA` pointed at a scratch folder, and no record
was left.
- Backend: 1465 passed and 5 skipped with the `mcp` extra; 1377 passed and 6 skipped without it.
- Client: 1044 of 1044 executed, with 0 orphans.
- ruff, the protocol-docs check and the goldens are clean.

**The windowed check.** An assistant started with `--allow-writes` drove the app through the MCP server. Each step
was checked against a Windows grab of the window.

| Step | 3D view | Title | Status note |
|---|---|---|---|
| `project_save` to a new path | identical pixel for pixel | follows | "An assistant saved the project." |
| a rename | identical pixel for pixel | — | "An assistant changed the project." |
| `project_save` to its own file | identical pixel for pixel | — | "An assistant saved the project." |
| `project_open` of the same file | reloads | — | "An assistant opened saved72." |

The token appeared in no output or log.

### Part D — the run picker and the new diagnostics defaults (client)

**The run picker.**
- The timeline's transport row gains an `OptionButton` (FOCUS_NONE). It lists `Session.runs()` by name,
  with the trainset's name as a tooltip.
- Choosing a run binds the `PlaybackController` to that run, with the same path `main.gd` uses for the first
  run today. The clock goes to 0, and the readout and the stop markers follow.
- The choice holds for the session. A new or reopened project starts at its first run.
- With one run or none the picker is disabled. With none it shows "No run".
- **Tests** use real input: click the picker, choose a run with keys or a click, and assert the controller's
  run, the readout and the stop markers. The ribbon and the timeline must still fit 1280 px in both presets.

**The diagnostics defaults** (the user, 2026-12-03):

| Mode | Max cant | Min radius | Max gradient |
|---|---|---|---|
| Heavy rail | 160 mm | 150 m | 40 ‰ |
| Tram | 150 mm | 20 m | 80 ‰ |
| Trolleybus | 0 mm | 15 m | 80 ‰ |
| Service road | 0 mm | 15 m | 120 ‰ |

- Change the defaults in `user_settings.gd` and their tests.
- A user's saved values are kept: only the defaults change.
- Update the Diagnostics capture's expectation if it names a limit.

**Acceptance (Part D).**
1. The run picker lists, selects and rebinds, as above.
2. The defaults equal the table, and a saved value still wins.
3. No regressions: the client suite with executed equal to declared and 0 orphans; the timeline capture
   shots, now with the picker; the T-141 focus guard unchanged.

### Part D — decisions after the first round (the architect, 2026-12-05)

The first round is green: client 1054/1054, and every mutant but one equivalent mutant was killed. The
defaults, the single bind path (`_bind_run` for the first run and for every choice), the choice's lifetime and
its fallback are accepted.

**The layout is not.** At 1280×680 the picker sits beside the readout, and it gets 42 px in Engineering and
38 px in Sandbox: little more than its arrow. The readout already shows the run's name (`_name_label`), the
same text the picker shows, so the picker duplicates it.

**The fix round (one worker).**
1. **The picker takes the place of the readout's run-name label.**
   - It shows the bound run's name with the same fallbacks: the run's name, then the trainset's, then
     "Run n".
   - It gets the name label's share of the row and its fitting rules. Below the room the name needed, it
     clips its text but stays visible and usable, at the least room for its arrow and a few characters.
   - `_name_label` and its hiding rule go.
   - With one run, the picker shows the name in the readout's own text style: flat, with no frame and no
     arrow, and disabled. A single-run project then looks as it did before Part D.
   - With none, the readout shows no name, as before Part D, not "No run".
   - With two or more, it shows its frame and arrow.
2. **The rate and the loop survive a run change.** A rebind keeps the controller's rate and loop setting,
   and only the clock goes to 0, paused. A reload of the project resets them, as today.
3. **A failed rebind** leaves the picker on the run that is still bound, and the status bar says why
   ("The run could not be loaded: …"). Add a test for it.
4. **A refresh that keeps the chosen run keeps it.** Add a test that kills a mutant which drops the choice on
   every `runs_changed`.
5. **Layout tests.**
   - At 1280×680, in both presets, the picker gets at least the width of its arrow plus about six characters
     (state the number), and nothing overflows.
   - The T-141 tests for the readout's spacing still pass, rewritten for the picker in place of the name.

**Accepted as they are.**
- One cached `trainset.get` per run, for the tooltips.
- Choice tests by click, because keys do not reach an open popup in a headless run.
- The stale-request guard in `_wire_playback`.
- The Diagnostics capture, which names no limit.

**Acceptance (the fix round).**
1. Each item has a test that fails without it.
2. The client suite runs isolated, with executed equal to declared and 0 orphans.
3. The reviewer judges the `timeline` and `timeline_1600` captures, the `diagnostics` capture, and a capture
   with the two-run Kralupy `.coypu` at 1280 and 1600 wide.

### Part D — the picker's place, second round (the architect, 2026-12-05)

The fix round is done except for item 5. Items 2–4 each have a test that kills its mutant, and the client suite
runs isolated: 1061 of 1061 executed, 0 orphans. The only failures are the two fit cases.

**Measured: the readout has no room for the picker.**
- At 1280×680, the transport row before the name takes about 610 px of the 680 px slot in Engineering, and
  about 634 px in Sandbox.
  - The five transport buttons are 38 px wide (40 px in Sandbox): the ribbon's button frame around a 28 px
    minimum.
  - The rate menu is 84 px wide.
  - Then come the loop button and the three fixed-width values.
- The picker needs at least 80 px: its arrow and six characters. The bar would overflow by 46 px in
  Engineering and by 38 px in Sandbox.
- **Rejected: shrinking the transport buttons.** They would stop matching the ribbon, and the larger
  targets that Sandbox exists for would be lost.

**Decision: the picker is the scrub row's header, like a track header beside its lane.**
1. **The row.** The bar's second row becomes `[picker][scrub]`. The picker sits at the left, at the top of
   the row. The scrub takes the rest.
   - The bar's own spacing is unchanged.
   - The scrub keeps its own coordinates, so stop markers, hover and drag work as before.
2. **The width.** The picker is exactly as wide as the five transport buttons above it, gaps included, but
   never narrower than its minimum: the arrow and six characters, computed from the theme.
   - It is measured whenever the theme or the icon size changes.
   - Its left edge lines up with the first transport button's.
   - A longer name clips with an ellipsis; the popup shows each name in full.
3. **The look.**
   - With two or more runs, it uses the theme's own OptionButton frame, like the rate menu: `PICKER_PAD_PX` goes.
   - With one run, it is flat, as this round made it.
   - With no run, it is hidden along with the scrub, and the hint shows as before.
4. **The readout goes back to T-141:** time, station and speed, with no name cell.
5. **Kept from this round:** items 2–4 and their tests, the minimum computed from the theme, the public
   `refresh_picker()` with `UiShell.refresh_run_picker()`, and the rate and loop carried over in `_bind_run`.
   - **The refusal of a run that names no alignment or trainset:** a run the app cannot play now says so.
   - **The failure reason taken from `EventBus.backend_error`:** the reviewer checks whether an unrelated
     error can stand in for it.

**Acceptance.**
1. **The fit, at 1280×680 and at 1600×900, in both presets.**
   - The bar fits its slot.
   - The picker's width equals the transport buttons' column, or its minimum if that is larger.
   - Its left edge lines up with the first button's.
   - The scrub keeps at least 60 % of the row's width.
   - Nothing overflows.
2. **The readout:** the T-141 spacing tests pass as they did before Part D.
3. **Mutant tests:**
   - one that kills a picker that does not follow the column (for example, one at its minimum);
   - one that kills a picker shown with no run.
4. **The client suite** runs isolated, with executed equal to declared, no failures and 0 orphans.
5. **The reviewer** judges the `timeline`, `timeline_1600` and `diagnostics` captures.

### Part D — review decisions (the architect, 2026-12-05)

The second round is green: client 1064 of 1064 executed, 0 orphans, in the architect's isolated run. Ten
mutants were killed. The review passed it with findings, no blocker. The picker lines up under the five
transport buttons at 1280 and 1600, in both presets. With one run it reads as the run's name, and the defaults
match the table.

**The fix round (one worker).**
1. **A first run the app cannot play no longer hides the others** (review F1, should-fix).
   - Today `_wanted_run()` falls back to `runs[0]`. A `.coypu` whose first vehicle is not in the catalogue
     therefore leaves nothing bound and the picker hidden, although run 2 can be played.
   - **The change:** without a valid choice, `_wanted_run()` takes the first run that names an alignment and
     a trainset. Only when none does is the first run tried, so the status bar still says why.
   - In the picker, a run that names no alignment or trainset is a disabled item. Its tooltip says why:
     "This run has no trainset." or "This run has no alignment."
   - A refused run is not tried again on each `runs_changed`. It is tried again only when its summary's
     `alignment_id` or `trainset_id` changes, so the status line is not repeated.
   - **Tests:**
     - a project whose run 0 has no trainset binds run 1 and lists both, with run 0 disabled;
     - a refused run is not retried on a `runs_changed` that leaves it unchanged.
2. **The flat name starts under the first icon** (review UI note 5). With one run, the picker's left content
   margin is the first transport button's icon inset, read from the button. The name's first glyph then starts
   where the icon does, ±1 px, in both presets. Test it.
3. **The tests the review asked for** (F5):
   - **The floor:** a test in which the picker's least width binds (for example, a small icon size), so that
     a mutant with a floor of 0 is killed.
   - **The failed rebind:** the test pins the backend's own reason after "The run could not be loaded: ".
   - **The preset switch:** a test that the flat picker takes the new preset's readout colour.
   - **Names and spacing:** rename `test_a_click_on_the_picker_and_a_key_choice_say_which_run_to_bind` (it
     uses a click), and fix the single blank line in `test_playback.gd`.
4. **`client/README.md`** describes the picker as the scrub row's header and no longer describes the name
   cell (F3).
5. **The Diagnostics capture shows the limits again** (F4). Under the new defaults no shot colours the track.
   - Add one shot, gradient on the limits scale, at the time the train is on the steepest stretch (about km
     16.5, where the gradient is beyond 40 ‰). Find that time from the run table with a script in scratch.
   - The architect runs the capture.

**Accepted as they are.**
- The failure reason taken from `EventBus.backend_error` (F2). It is emitted in the failing fetch's own call
  stack, and a superseded wiring is dropped first.
- `_text_of` in two files (F6).
- No caption on the picker, and no busy state during a rebind, which is shorter than a second.
- The scrub is about a third narrower at 1280: the trade-off decided in the second round.

**Recorded:** F74. The picker has no keyboard path, because the T-141 focus guard keeps it `FOCUS_NONE`. A
shortcut belongs in a later task.

**Acceptance.**
1. Each item has a test that fails without it, proven by a scripted mutation.
2. The client suite runs isolated, with executed equal to declared and 0 orphans.
3. The architect's `diagnostics` capture shows red or amber on the steep stretch. A one-run timeline capture
   shows the name starting under the first icon.

### Part D — verified (the architect, 2026-12-06)

The review fix round is done, and the architect verified it.
- **The client suite** runs isolated: 1073 of 1073 executed, 0 failures, 0 orphans. The backend is
  unchanged.
- **Each review item has a test that kills its mutant:**
  - the fallback to the first playable run;
  - the retry guard, and its reset by a choice;
  - the disabled items;
  - the flat name's inset;
  - the least-width floor;
  - the restyle on a theme change;
  - the backend's own reason in the status line.

  One mutant survives, and it is equivalent: the icon inset re-measured by size only, which gives the same
  result while the icons are left-aligned.
- **The windowed checks** (the architect's captures, isolated runtime folder, no record left behind):
  - **`diagnostics_gradient_limits_steep`:** the track is red, with amber either side, on the stretch beyond
    40 ‰ near km 16.5. The legend reads "over the limit (40.0 ‰)".
  - **A one-run project, Sandbox:** the run's name is flat and starts under the first transport icon.
  - **A copy of the Kralupy project whose first vehicle is not in the catalogue:** the app binds the second
    run ("Generic BEMU"), and the picker lists both. Before the fix this capture aborted.
- **The reviewer's captures** at 1280×680 and 1600×900, in both presets: the picker spans the five
  transport buttons exactly.
- **Found on the way:**
  - The flat picker took its colour from the time label, which is stale while a theme change reaches the
    bar. It now reads the bar's own theme.
  - `test_capture_scenario.gd` counts the Diagnostics shots, so it moved from 7 to 8 shots. It now pins the
    new shot.

**Done** as `02fcb1d` (2026-12-06), after a fast-forward onto the user's `7f6a88a`.
- **CI is green on all three jobs:** client 1073 of 1073; backend 1461 on Ubuntu and 1465 on Windows.
- **With Part D, T-146 is complete.**
