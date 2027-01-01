# ADR 0003 — Localhost WebSocket IPC with JSON header + binary blobs

Status: accepted (2026-09-06)

## Decision

- Transport: one localhost WebSocket connection (`WebSocketPeer` in Godot, `websockets` in Python).
  Request/response with ids plus server-push events.
- Envelope (binary frame): `[u32 LE header_len][UTF-8 JSON header][blob 0][blob 1]…`. The header carries
  `v, id, type (req|res|evt|err), method, params|result|error` and a `blobs` list of
  `{name, dtype, shape, offset, length}` (little-endian, C-order). Godot decodes with
  `PackedByteArray.slice(...).to_float32_array()` etc.; Python with `np.frombuffer`.
- A request may name the project it is meant for: `project` in the header, the open project's id (amended
  2026-12-26, T-323). A connection knows only the project it last heard of, and another connection of the
  session may have opened a different one since. The backend refuses a named request that would change another
  project (`E_NO_PROJECT`, `project.another_open`). The app names it for what the tutorial does by itself.
- Blobs travel both ways (amended 2026-12-05, T-146 Part B). The backend's inbound frame limit stays at
  websockets' default of 1 MiB for every connection, from before the hello on, so a request that carries more
  splits its payload into parts, as `view.capture_result` does with 512 KiB parts.
- Bulk static assets (terrain height tiles, ortho images) are written to a session cache directory and referenced
  by path in the header.
- Lifecycle: client spawns `coypu-builder-backend serve --port 0` via `OS.execute_with_pipe`, reads
  `{"port": N, "token": "...", "pid": P, "protocol": "..."}` from stdout (the backend creates its own token,
  ADR 0010), sends `session.hello` with it, heartbeats every 2 s, restarts on loss. `--attach` (optionally with
  `--backend-url`) attaches to an externally started backend through its discovery record
  (`docs/protocol/attach.md`).
- Pipes (amended 2026-12-06, T-159, F77): the supervisor drains both of the backend's pipes, stdout and stderr,
  without blocking, every frame, into a 64 KiB ring. An unread pipe blocks the child after about 4 KiB. The ring
  is kept as a log, with the token scrubbed, when the backend dies, fails to start or stops answering. The
  backend writes nothing to stderr per request.
- A backend that the app started ends with the app (amended 2026-12-26, T-326): the supervisor passes
  `--exit-with-parent <the app's process id>`, and the backend watches that process, also when a launcher such as `uv run`
  stands between them. Before it ends it keeps the project's unsaved work (ADR 0014 §6). A few methods
  (`project.close`, `recovery.*`) are for the app's own connection only: a joined one is refused.
- `protocol/messages.py` (msgspec Structs) is the single source of truth; `tools/gen_protocol_docs.py` renders
  `docs/protocol/ipc.md` and CI fails when it is stale.

## Alternatives rejected

gRPC/ZeroMQ (no first-class Godot support), shared memory (needs GDExtension), Godot `var_to_bytes`
(no Python codec), MessagePack/FlatBuffers (extra dependencies on the Godot side for no gain at local latency).

## Status of implementation

T-101 built the generator side: `protocol/messages.py` now exports `ErrorCode`, `BlobSpec`, `MethodSpec` and
the `METHODS` registry as the actual SSOT (not just a stated intent), `tools/gen_protocol_docs.py` renders
`docs/protocol/ipc.md` from it, and CI runs `--check` in the `backend` job so a stale doc fails the build.

T-145 added the first backend event, `project.state`. It is declared in an `EVENTS` registry (`EventSpec`)
beside `METHODS` and rendered in the same generated document. An event is sent only after the response
of the request whose effects it reports, so a client that reads one reply per request must skip `evt`
frames. The Godot client routes them to `Backend.event_received`.

T-116 found that process supervision is platform-specific and was only implemented for Windows, which the
`backend` job's Windows-only-passing / `client` job's Linux-only-failing split hid from local testing
entirely. `client/ipc/process_supervisor.gd` now branches:

- **Windows**: `taskkill /F /T` on the tracked PID, as before — it kills the whole `uv` → shim → interpreter
  tree in one shot, and `OS.is_process_running` is safe to poll for liveness.
- **POSIX**: there is no tree-kill equivalent, and Godot never places the spawned process in its own process
  group, so `kill -- -<pgid>` would hit Godot itself. Instead, `uv`'s direct children are found with
  `pgrep -P` *before* signalling anything (once `uv` exits they're reparented to init and no longer found
  that way), `SIGTERM` is sent to `uv` and each child, and whatever is still alive after a 200 ms grace
  period gets `SIGKILL`. Liveness is checked with a plain `/proc/<pid>` existence test rather than
  `OS.is_process_running`/`OS.kill`, because both of those raise an engine-level "does not exist or is not
  a child of the calling process" error for a PID that isn't (or is no longer) a direct child of Godot —
  routine here once a kill above has reaped it. A `kill -0` fallback covers POSIX systems without `/proc`
  (e.g. macOS, not a current CI target).

`client/ipc/websocket_client.gd`'s `connect_to_url` now constructs a fresh `WebSocketPeer` per call instead
of reusing one: `WebSocketPeer.connect_to_url` refuses to run again until the existing peer reaches
`STATE_CLOSED`, and the restart-on-loss path above calls it as soon as a respawned backend is ready, with no
guarantee the old peer has finished closing. The Windows tree-kill closes the old socket promptly enough that
this race was never observed there; on Linux it failed every reconnect with `ERR_ALREADY_IN_USE`.

## Addendum (2026-10-14): long calls never block the event loop, and requests stay sequential

**Off the event loop.** Any handler that can spend more than about 100 ms of CPU time runs off the asyncio
event loop: in a worker thread when the heavy library releases the GIL, which Qhull, numpy, laspy and
rasterio do, otherwise in a worker process. A test must show `session.ping` still answering during the call.

The client counts a heartbeat miss only when a ping has no reply within its 30 s request timeout, so a blocked
loop does not disconnect it at once. But a blocked loop delays every reply and the client's view of the
connection, so the 100 ms rule stands.

The first case was the TIN build in T-132 (ROADMAP F34): about 8.8 s for the Kralupy corridor, with one
remaining 0.6 s GIL stall at the end of Qhull.

**Parses (amended 2026-12-06, T-151 Part B, F75).**
- **The rule.** A JSON parse holds the GIL for its whole C call, and a large XML parse holds it for long
  stretches. So a source over `PROCESS_PARSE_BYTES` (8 MiB) is parsed in a child process through
  `io/jobs.py`, under `PARSE_DEADLINE_S` (120 s). Today that means GeoJSON, CityJSON and CityGML.
- **The CityGML reader** streams with `iterparse` and checks the deadline every 10 000 events, in the child and
  in the thread alike.
- **The child.**
  - It is a `spawn` child that gets only its arguments: no token, no session state, no network.
  - It returns a few large arrays over a one-way pipe.
  - It exits when its parent dies.
  - The parent always joins it.
- **The reply is never unpickled (2026-12-07).** The child parses untrusted bytes, so the parent treats what
  the child sends as untrusted too.
  - The reply has a fixed binary form: a magic, a JSON header, then raw array sections.
  - Before building anything, the parent checks every length, dtype, shape and offset against the fields of
    `PackedRaws`.
  - The parent's arguments still reach the child through multiprocessing's own pickling. That is the trusted
    direction.
- **The thread path.** A smaller file is parsed in the worker thread and checks the same deadline between
  features.
- **The measurement.** During a 70 MB import, the `session.ping` p99 fell from 111 ms to 5 ms.

**Sharing and limits.** Concurrent requests for the same result share one computation. A result computed for
a superseded state is discarded rather than cached. Each connection runs at most 4 off-loop jobs at once, plus
at most 4 streamed imagery compositions (below), and holds at most 64 pending requests; beyond that it answers
`E_BUSY`.

**Network-bound work (2026-11-23, F50).** An imagery composition whose layer stack holds a streamed layer waits
for the network, not the CPU. It passes through a second per-connection gate of 4 slots, `session.net_gate`, so
a slow service never holds the slots that terrain bakes and imports need. The `E_BUSY` limit counts both kinds
of request together.

**Track-mesh bakes (amended 2026-12-13, T-196).** A track-mesh chunk bake passes through a third per-session
gate, `session.bake_gate`, of one slot, inside the off-loop gate. So bakes never hold more than one off-loop
slot, and the others stay free for a ghost's preview. A bake holds the GIL for most of its time, so two bake
threads only slowed each other and every reply behind them. More bake parallelism needs worker processes, not
threads. A chunk list (`metadata_only`) bakes nothing and never waits at this gate.

**The client wakes on the reply (amended 2026-12-13, T-196).** `Backend.request` resumes its caller when the
reply is read, through a per-request waker, and not at a polling step. The wake is deferred to the end of the
frame, so the caller resumes after the reply's own handlers. Every feature awaits replies through
`Backend.request`; none keeps a reply path of its own.

**Sequential consistency per connection.** Within one connection, every request observes all state changes
made by requests sent before it on that connection, and none made by requests sent after it.
`session.ping` is always answered immediately.

Every method declares `mutates`. A mutating request is a barrier: it waits for the previous barrier and then
becomes the new one. Read-only requests wait for the latest barrier that arrived before them, and may run
concurrently with each other. The rule keeps pipelining safe for scripts and for the MCP server (T-146),
which do not wait for each reply before sending the next request.

**Joined connections (amended 2026-12-03, T-146 Part C).** A connection may join the app connection's session
(ADR 0010 decision 3). These rules then hold:
- **Shared per session:** the write order, the off-loop gate of 4 slots and `session.net_gate`.
  - Every mutating request of every member waits for the one before it.
  - A cancelled request keeps its place in the order until its predecessor ends.
  - A write that has started runs to its end, even when its joined connection closes, and its reply is
    dropped. The order is released only when its handler has returned, off-loop work included.
- **Per connection:**
  - a read waits only for the barrier that came before it on its own connection, so sequential
    consistency per connection still holds;
  - the limit of 64 pending requests.
- **Outgoing frames.** Each connection sends through its own outgoing queue and writer task.
  - A joined connection that falls 64 frames behind is closed with code 1013, so it can never stall the
    app's connection.
  - The app's connection and a private one keep their backpressure. Their read loop pauses while 256
    frames wait for their own socket.
  - A connection whose writer fails is closed with code 1011.
  - These bounds count frames, not bytes. A queue of terrain or imagery tiles can hold hundreds of MB
    before a bound is reached.
- **Following changes (amended 2026-12-05, T-146 F70).**
  - The session counts a `revision`. It rises once for each mutating request that completed, and once for
    each failed request that changed the project before it failed.
  - Each rise sends `project.state` to every member. The requester's copy has `by_you: true`; the others
    have `by_you: false`.
  - The app refreshes its panes on a change made by another member, and reloads when the project was
    replaced.
  - A replacement is marked by an `epoch`, which only a completed `project.open` or `project.new` raises.
    The event and `project.get` both carry it (amended 2026-12-05, F72). A new path at the same epoch is a
    save, not a replacement.
- **Unsaved work (amended 2026-12-05, T-146 F70).** A joined connection's `project.open` and `project.new`
  are refused with `E_BUSY` while the project has unsaved changes. The check runs at the request's turn in the
  write order, not when it arrives. Only the app's own connection may discard unsaved work, after its prompt.