# Review topics and BCF 3.0 (T-229 A, ADR 0028 §5)

A review topic is a comment on the design: a title, a status, who wrote it, a camera viewpoint with a PNG
snapshot, and the comments under it. Topics are project data. They are kept with the design, not with a variant,
so every variant lists the same topics and `variant.compare` never reports them.

The code is `backend/packages/model/src/coypu_model/review.py` (the domain values), the row mapping in
`backend/packages/document/src/coypu_document/review_rows.py`, the wire DTOs in
`backend/packages/protocol/src/coypu_protocol/messages_review.py`, the commands and reads in
`backend/packages/server/src/coypu_server/review_commands.py`, and the BCF 3.0 package
`backend/packages/io-bcf/` (tier 4; the standard library and the kernel only).

## Storage

Each topic is one `entity` row with `kind = "review_topic"` and no variant, so it is shared. Its JSON holds the
topic's fields, its viewpoints, its comments, and the SHA-256 of each snapshot. A snapshot's PNG bytes are one
`file_body` row, named by that SHA-256, written beside the commit that first names it. The row is written with
`INSERT OR IGNORE`, so the same PNG is stored once. A save keeps a body that a topic or a change-set history
entry names, and drops the rest.

Undo and redo are the generic entity-row mechanism (ADR 0013): a command names the entity rows it changes, and the
history entry holds their images, so an undo restores the topic byte for byte.

## Fields

| Field | Meaning |
|---|---|
| `id` | the entity id (a dashed UUID); the wire `id` |
| `guid` | the BCF topic GUID; the same UUID as `id` for a topic made in the app |
| `title`, `topic_type`, `status`, `priority` | text; `topic_type` defaults to `Issue`, `status` to `Open`, `priority` to `Normal` |
| `labels` | at most 32 labels of at most 100 characters, without duplicates |
| `description`, `stage` | text; the description is at most 10,000 characters |
| `assignee`, `due_date` | None when unset; an update can clear them (see Update) |
| `author`, `created`, `modified_author`, `modified` | the author and the times; a missing author is `unknown` |
| `components` | entity ids of design objects |
| `unresolved_global_ids` | IFC GlobalIds named by an import that the project does not hold |
| `pin` | `[E, N, H]` in the project CRS, or None; an update can clear it (see Update) |
| `viewpoints` | camera, selected and visible components, and a snapshot digest |
| `comments` | GUID, author, date, text, and the GUID of a viewpoint of the same topic |
| `origin` | `app`, `vr` or `bcf`; a command makes only `app` or `vr` topics |
| `related_issue` | a check issue id, or None |

A camera is `perspective` (with a vertical field of view in degrees, between 0 and 180) or `orthogonal` (with a
positive view-to-world scale). The direction and the up vector are normalised; a zero vector is refused. All
numbers must be finite.

## Commands and reads

| Method | Kind | What it does |
|---|---|---|
| `review.create` | command | adds a topic, with an optional viewpoint whose snapshot is an uploaded PNG |
| `review.update` | command | changes the named fields of a topic (`fields`); see Update below |
| `review.comment` | command | adds a comment, with an optional viewpoint |
| `review.delete` | command | removes topics by id |
| `review.list` | read | summaries, newest first; filters by `status`, `label`, `component` |
| `review.get` | read | one topic in full |
| `review.snapshot` | read | the PNG of a snapshot by SHA-256, as the blob `png` |
| `review.attach_snapshot` | internal | one part of a PNG upload (below) |

### Update

`review.update` takes `fields`, in which each field is one of three things:

- **absent** keeps the topic's value;
- **a value** sets it;
- **`null`** clears it, when the field is optional: `assignee`, `due_date` and `pin`.

`null` for any other field is refused with `review.field_required`, and the project is unchanged. Those fields
are the title, the topic type, the status, the priority, the labels, the description and the stage, because the
contract requires each of them. The rule is set in the protocol as `msgspec.UNSET` for an absent field, so the
server tells absent from null.

Every refusal is keyed (ADR 0019); the keys are in `docs/protocol/messages.md` under the `review.` prefix and
the `bcf.` prefix. Every check runs before the project changes.

## Snapshot upload

A snapshot is sent as `review.attach_snapshot` requests of one part each. Parts run from 0 and must arrive in
order, with the same `parts` count each time. A part is at most 512 KiB and carries its bytes in the blob `png`
(`<u1`, one-dimensional). A snapshot has at most 32 parts and at most 15 MiB in all. The last part returns `sha256`; the
earlier parts return `null`.

A refusal keeps the upload: a part that is out of order or repeated, a part that is too large, and a bad
part count are refused before the upload is read, so the client can resend the right part. A file that is not a
PNG, once its last part is in, drops the upload.

The whole PNG is at most 15 MiB (15,728,640 bytes). The cap is checked when the last part arrives, and a PNG over
it is refused with `review.snapshot_too_large` and its upload dropped. The reason: `review.snapshot` returns the
PNG in one frame, and the Godot client's websocket inbound buffer is 16 MiB; a PNG near 16 MiB would come back
just over that limit and the client would refuse the reply. The cap leaves room for the frame's header.

The upload's bytes are held in the session until a command names their SHA-256. A command that names one moves
the bytes into the project. An upload no command names is dropped 600 seconds after its last part, or at the end
of the session.

## BCF 3.0 package (`coypu_io_bcf`)

`read_bcf`, `read_bytes`, `to_bytes`, `write_bcf` and `check_archive` work on the archive as a value. The package
imports nothing of the model; the mapping from a topic is the server's.

- **Writing** is deterministic: members are sorted by name, every zip member carries the time 1980-01-01 00:00:00,
  and numbers are written with `repr`. The same archive gives the same bytes on every platform.
- **Reading** keeps the elements the package does not model as raw XML (`extra`, `components_extra`,
  `markup_extra`), in their order. The first read normalises them as ElementTree serialises them (namespace
  prefixes become `ns0`, empty elements get a space before `/>`); from then on the bytes are stable.
- **Limits**: 16 MiB a member, 512 MiB an archive, 4096 members. A member name that is absolute, has a drive,
  has a backslash or a `..` part, or is duplicated is refused. On Windows `zipfile` reads a backslash as a slash,
  so such a name never reaches the check; it stays inside the archive.
- **Version**: only `bcf.version` with `VersionId` 3.0 is read.
- **Schema check**: `check_archive(path)` reports each problem as a keyed sentence. It checks the version member,
  the markup of each topic folder (required elements and their order, a GUID in `Guid`, that the folder is named
  by the GUID), each viewpoint's `.bcfv` (one camera, in order) and the snapshot member of each viewpoint. An
  empty result means the archive passes.

## Not in this version

Import, merge, export through the server, the camera golden, and the mapping from an issue to a topic (with a
GUID v5) are T-229 Part B. The protocol has no `bcf.*` method yet.
