# Attaching to a running backend

How an external client (a script, a mod, the MCP server) finds a running COYPU Builder backend and
authenticates to it. The IPC protocol itself is in [ipc.md](ipc.md) (generated); the decision is ADR 0010.

## The session token

Every `serve` process creates its own token with `secrets.token_urlsafe(32)` (256 bits). There is no
`--token` option and no way to start the command-line server without a token. `session.hello` must carry the
token; a wrong or missing one gets `E_UNAUTHORIZED`, and the comparison is constant-time. The token is never
written to a command line, a log line or an error message, and never belongs in the repository.

## The discovery record

When it is listening, the backend writes one JSON file, atomically (temp file + rename), and removes it on
clean shutdown (SIGINT, SIGTERM, and `CTRL_BREAK` on Windows). A backend that is killed hard leaves its file
behind. Readers skip any record whose process is dead and delete it; a supervising client also deletes the
record of the backend it just killed.

| OS | Location |
|---|---|
| Windows | `%LOCALAPPDATA%\COYPU Builder\runtime\backend-<pid>.json` |
| Linux | `$XDG_RUNTIME_DIR/coypu-builder/backend-<pid>.json`, else `~/.cache/coypu-builder/runtime/backend-<pid>.json` |

The directory is readable by the current user only. On Linux it is mode `0700` and the file `0600`. On
Windows the directory carries a protected (non-inherited) ACL that grants only the owner (OWNER RIGHTS, i.e.
the current user), SYSTEM and Administrators, and the file inherits it. A Windows directory that already
exists is checked for inherited entries and for any principal other than the current user, SYSTEM,
Administrators, OWNER RIGHTS and CREATOR OWNER (for example an explicit grant to Everyone). If it fails the
check it is repaired to a single explicit entry for the current user. If it cannot be repaired, or its ACL
cannot be read, the backend skips the discovery record, warns once on stderr and keeps serving: a
supervising client still gets the token on the startup line, but attach mode is unavailable. The file holds
no project path or project data.

```json
{
  "port": 51234,
  "pid": 4242,
  "protocol": "2",
  "backend_version": "0.1.424+1a2b3c4d",
  "token": "<the session token>",
  "started_at": "2026-10-08T10:00:00.123456+00:00"
}
```

`backend_version` rises with each build ([launcher.md](../data-contracts/launcher.md), Version).

To attach: list `backend-*.json`, drop the ones whose `pid` is not running, pick the newest `started_at` (or
the one whose `port` you were told), connect to `ws://127.0.0.1:<port>` and send `session.hello` with the
record's `token`. Re-read the record on every reconnect: a restarted backend has a new port and token.
`coypu_protocol.discovery.live_records()` does this in Python; the Godot client does it in
`client/addons/coypu_core/ipc/discovery.gd`. Attach only to `127.0.0.1` (the only address the backend binds), build the URL
yourself from the record's port instead of reusing a caller-supplied one, and never send the token to any
other host. The Godot client accepts `--backend-url` only as `ws://127.0.0.1:<port>` (explicit port, no
userinfo, no path or query) and still connects to the URL it builds from the matching record.

## The startup line

A supervising parent (the Godot client) reads one JSON line from the backend's stdout:

```json
{"port": 51234, "token": "<the session token>", "pid": 4242, "protocol": "2"}
```

When stdout is a terminal the line has no `token`; it names the record instead
(`{"port": ..., "pid": ..., "protocol": "2", "discovery": "<path>"}`), so a manual run never shows the secret
on screen.

## Browsers are refused

The listener binds to `127.0.0.1` only, and a WebSocket handshake carrying any `Origin` header is answered
with HTTP 403 before a message is read. Non-browser clients send no `Origin` header.

## Joining the app's session

The app's own connection (the Godot client) says `role: "app"` in its `session.hello`, and at most one live
connection may hold that role. Another client may then join the app's session with `join: "app"` in its hello,
and a `scope` of `"read"` or `"full"` (the default is `"full"`):

- **Joined** (`joined: true` in the hello result) means the connection shares the app's project, store and
  caches. Its reads answer from the project the user has open, and its changes are seen by the app.
- **A change meant for one project.** Any connection may open another project, so a request may name the one it
  is meant for: `project` in the envelope's header, the project's id. A request that changes the project is then
  refused with `E_NO_PROJECT` (`project.another_open`) when another one is open by the time it runs, and
  nothing changes. Without `project` it goes to whichever is open. Reads and `project.open` and `project.new`
  do not look at it.
- **Scope.** A `"read"` connection is refused with `E_FORBIDDEN` every method that changes state, every method
  that writes a file, and every call to the network: a method with the `network` effect, called with its
  `provider` param set. Its reads still work.
  The scope belongs to the connection: a repeat hello cannot change it (`E_BAD_PARAMS`).
- **Refusals of the hello.** `join: "app"` with no app connection is `E_NOT_FOUND`, so a client that
  wants a private session falls back to a hello without `join`. `join` and `role` together are `E_BAD_PARAMS`,
  and so is a second `role: "app"`. The hello's own params are checked first (`E_BAD_PARAMS`), then the token
  (`E_UNAUTHORIZED`), and only then the connection's and the app's state.
- **The app closes.** Each joined connection gets `session.ended` with `reason: "app_closed"`. A request that
  is still in flight then gets `E_NO_SESSION` under its own id, and every later request except `session.ping`
  gets `E_NO_SESSION`. A hello on that connection gets `E_NO_SESSION` too, with or without `join`, so the
  client opens a new connection and hellos on it without `join` for a private session.
- **A joined connection closes.** It leaves the session, which keeps running for the app and the others.
- **A slow joined connection.** Each connection has its own outgoing queue. A joined connection that holds 64
  frames it has not received is closed with close code 1013 and its requests are cancelled; the app and the
  other connections are not affected.

The threat model is the token. Any client that holds the token can join, and can hello with `scope: "full"`
or claim the app role before the app does. The read scope guards against a mistake in a client's
configuration, not against the holder of the token. The token and the loopback-only listener are the boundary.

## Client launch flags

`godot --path client -- --attach` attaches to the newest live backend; `--attach --backend-url
ws://127.0.0.1:<port>` picks the record on that port. A bare `godot --path client` spawns its own backend.
`tools\run_dev.ps1` starts a backend and then the client with `--attach`. How another program starts the client on a project, also only for
reading, is in [launcher.md](../data-contracts/launcher.md).
