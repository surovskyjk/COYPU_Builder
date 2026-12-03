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
