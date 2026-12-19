# ADR 0010 — Extensibility: one public API, plugins, and an MCP server

Status: decisions 1–3 accepted (2026-10-06); decision 4 accepted for readers and providers (2026-10-08);
the rest of decision 4 and decisions 5–6 proposed, to be confirmed by the user when their tasks are specified.

## Context

The user wants mods and AI tooling (MCP) to be easy to add later. Both need the same things: a stable API to
call, a way to attach to a running app, and a security model, because anything that can attach can also
import files, write exports and read project data.

Most of that already exists. The IPC protocol (ADR 0003) is a typed method registry with generated
documentation, bound to `127.0.0.1` and checked by a session token. Its weaknesses are cheap to fix now and
expensive later (F28):

- the client's token is not cryptographically random;
- an empty token disables the check;
- the token travels on the backend's command line, where other local processes can read it;
- browser `Origin` headers are not rejected, so a web page could try the local port.

The extensions themselves are not worth building yet. An MCP server is only useful once there is something
to drive (imports, envelope export, terrain), and client mods need the M4 UI shell's extension points.

## Decision

1. **The IPC protocol is the one public API.** Mods, scripts and the MCP server use the same methods the
   Godot client uses; there is no second API. Every method in `METHODS` carries a stability tier —
   `internal`, `experimental` or `stable` — shown in the generated docs. A breaking change to a `stable`
   method needs a protocol version bump and a deprecation period.
2. **Attaching is explicit and authenticated.** A running backend writes a discovery record (port, process
   id, protocol version, token) to a per-user runtime file only that user can read. External clients attach
   with that token. The token is 256 bits from a cryptographic source, always required (an empty token is
   accepted only by the test harness), compared in constant time, never logged, never written into the
   repository, and never passed on a command line. T-126 reversed the direction: the backend creates the
   token itself and reports it to the process that spawned it on its first stdout line (and, for external
   clients, in the discovery record), so no secret has to be handed in at all.
3. **The listener stays local and refuses browsers.** It binds to loopback only and rejects WebSocket
   handshakes that carry a browser `Origin` header. Every method that writes a file takes an absolute path,
   refuses a path inside the repository, and never overwrites an existing file unless the caller sets
   `overwrite`. `alignment.envelope` (T-138) is the first such method. Without these rules, any client
   holding the token could replace goldens or tool configuration such as `.claude/settings.json`.

   **Scopes and joining (amended 2026-12-03, T-146 Part C).**
   - **Roles and joining.** The Godot client says `role: "app"` in its hello; at most one live connection
     holds that role. Another connection may say `join: "app"` to share the app connection's session: the
     same project, store, caches and write order.
   - **Two scopes.** A connection is either `full` or `read`. A `read` connection is refused with
     `E_FORBIDDEN` when:
     - the method `mutates`;
     - its `MethodSpec.effects` lists `file_write`;
     - its effects list `process_run`: the call runs a program on the backend's machine (added 2026-12-19,
       T-236 A);
     - its effects list `network` and the call uses the network (today, a non-null `provider`).

     The scope belongs to the connection and cannot be changed after the hello.
   - **Who gets which scope.** The MCP server joins `read`, or `full` when started with `--allow-writes`.
     With no app to join, it opens a private session.
   - **Ending.** When the app connection closes, its session ends. Each joined connection gets
     `session.ended`, then `E_NO_SESSION`.
   - **Threat model.** The read scope protects against a mistake in the MCP server's configuration. It is not
     a defence against a token holder: any client with the token can ask for `full`, or claim the app role
     before the app does. The token, the loopback-only listener and the refusal of browser origins remain
     the security boundary.
   - **Finer scopes** (edit, import, file-system write) stay open until a client needs them.
4. **Backend plugins are Python entry points loaded from an opt-in allow-list.** The user confirmed the
   reader and provider half on 2026-10-08; T-130 implements it.
   - **Discovery:** groups `coypu_builder.readers` and `coypu_builder.providers` are discovered at startup.
   - **Opt-in loading:** a plugin is imported only if its entry-point name appears in the user's allow-list
     (`[plugins] allow = [...]` in the per-user `config.toml`). Plugins that are discovered but not listed
     are reported as available and are never imported.
   - **Failures:** a plugin that fails to load is reported with its error and never stops the backend.
   - **Visibility:** `plugins.list` shows every plugin, its version and its state.
   - **Trust:** plugins are trusted code.
   - **Import path (amended 2026-12-10, ADR 0012):** the group names stay `coypu_builder.readers` and
     `coypu_builder.providers`. The workspace restructure (T-164) moves the reader contract a plugin imports
     from `coypu_builder.io.sources.registry` to `coypu_io_gis.sources.registry`. It moves once more when the
     import framework gets its own package, so the path is not stable until then.
   - *Still proposed, for Phase 2:* a `coypu_builder.methods` group that adds protocol methods, only under the
     namespaced prefix `x.<plugin>.<name>`.
5. *Proposed:* **Client mods are Godot resource packs** loaded from a per-user mods folder at startup. They
   register panels, tools and layers through a small `ModApi` autoload. Each mod is trusted code with
   explicit opt-in. This is Phase 2, once the UI shell's extension points exist.
6. *Proposed:* **The MCP server is a separate stdio process,** `coypu-builder-mcp`. It attaches to a running
   app through the discovery record, or starts a headless backend for batch work. It exposes `stable`
   methods as MCP tools whose JSON schemas are generated from the registry's msgspec types, plus resources
   (project summary, alignments, sources) and a screenshot tool built on the T-125 capture harness. It is
   read-only by default; tools that import or write files need the user's opt-in.

   **Amended 2026-12-03 for T-146:**
   - **Why the first wording does not work.** Only `session.hello` and `session.ping` are `stable`, so
     "expose the stable methods" would expose nothing useful.
   - **A curated allow-list instead.** The server exposes an allow-list from its own table: read-only methods
     always, and methods that change the project or write files only when the server is started with
     `--allow-writes`. That flag is the opt-in, and MCP clients start one server per session. Each tool's
     description says when its method is `experimental`.
   - **Methods are not promoted to `stable`** to serve the MCP server. A promotion is a separate decision.
   - **What it never exposes:** binary display data (terrain and imagery tiles, frame tables, meshes). Blobs
     are listed and never sent to the model.
   - **The screenshot tool is Part B,** pending the user's choice between a live capture of the running
     client and an offline capture through the T-125 harness.

## Consequences

- T-126 implements 1–3 before anything external can attach.
- T-130 makes readers and providers registrable, so the first plugin hook arrives with M3 at almost no extra
  cost.
- The MCP server (T-146) lands in M4, when the import, export and capture methods it would expose exist.
- Client mods and method plugins are Phase 2.
