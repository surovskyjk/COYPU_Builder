# Review topics and BCF 3.0 (T-229, ADR 0028 §5)

A review topic is a comment on the design: a title, a status, who wrote it, a camera viewpoint with a PNG
snapshot, and the comments under it. Topics are project data. They are kept with the design, not with a variant,
so every variant lists the same topics and `variant.compare` never reports them.

The code is `backend/packages/model/src/coypu_model/review.py` (the domain values), the row mapping in
`backend/packages/document/src/coypu_document/review_rows.py`, the wire DTOs in
`backend/packages/protocol/src/coypu_protocol/messages_review.py`, the commands and reads in
`backend/packages/server/src/coypu_server/review_commands.py`, the BCF exchange in
`backend/packages/server/src/coypu_server/review_bcf.py`, the camera conversion in
`backend/packages/kernel/src/coypu_kernel/bcf_camera.py`, and the BCF 3.0 package `backend/packages/io-bcf/`
(tier 4; the standard library and the kernel only).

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
| `review.import_bcf` | command | merges a BCF 3.0 archive into the topics (see Import and merge) |
| `review.export_bcf` | job | writes a BCF 3.0 archive of topics and check issues (see Export) |

### Update

`review.update` takes `fields`, in which each field is one of three things:

- **absent** keeps the topic's value;
- **a value** sets it;
- **`null`** clears it, when the field is optional: `assignee`, `due_date` and `pin`.

`null` for any other field is refused with `review.field_required`, and the project is unchanged. Those fields
are the title, the topic type, the status, the priority, the labels, the description and the stage, because the
contract requires each of them. The rule is set in the protocol as `msgspec.UNSET` for an absent field, so the
server tells absent from null.

Every refusal is keyed (ADR 0019); the keys are in `docs/protocol/messages.md` under the prefixes `review.`,
`bcf.` and `bcf_camera.`. Every check runs before the project changes.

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
  and numbers are written with `repr`. The same archive gives the same bytes on every platform. The XML members
  are deflated; the PNG snapshots are stored, since a PNG is compressed already (T-229 B: deflating them again
  took 200 topics with 1 MiB snapshots to about 8 s, over the 5 s budget).
- **Reading** keeps the elements the package does not model as raw XML (`extra`, `components_extra`,
  `markup_extra`), in their order. The first read normalises them as ElementTree serialises them (namespace
  prefixes become `ns0`, empty elements get a space before `/>`); from then on the bytes are stable.
- **Untrusted input** (T-229 B, F169): a member that `zipfile` cannot read (a bad CRC, a broken deflate stream,
  an encrypted member) is refused with `bcf.corrupt_member`, and XML that declares a document type, in any
  member the reader or the schema check reads, is refused with `bcf.doctype` before it is parsed. The bytes are
  searched for `<!DOCTYPE` first; a pass of expat that stops at the declaration finds one in another encoding.
- **Limits**: 16 MiB a member, 512 MiB an archive, 4096 members. A member name that is absolute, has a drive,
  has a backslash or a `..` part, or is duplicated is refused. On Windows `zipfile` reads a backslash as a slash,
  so such a name never reaches the check; it stays inside the archive.
- **Version**: only `bcf.version` with `VersionId` 3.0 is read.
- **Schema check**: `check_archive(path)` reports each problem as a keyed sentence. It checks the version member,
  the markup of each topic folder (required elements and their order, a GUID in `Guid`, that the folder is named
  by the GUID), each viewpoint's `.bcfv` (one camera, in order) and the snapshot member of each viewpoint. An
  empty result means the archive passes.

## Cameras (`coypu_kernel.bcf_camera`)

A topic keeps its cameras in world coordinates, (E, N, H) in the project CRS, float64. A BCF file keeps them in
the IFC export's engineering coordinates (ADR 0024 §2): `x = E − E0`, `y = N − N0`, `z = H − H0`, metres from the
base point, z up. `to_bcf(camera, base_point)` and `from_bcf(bcf, base_point)` convert them; the direction and
the up vector keep their components and are written as unit vectors, and the field of view is vertical, in
degrees, in both. A project without a base point uses (0, 0, 0). The client maps world to its Godot axes as it
maps everything else; `shared/golden/bcf_camera.json` holds 20 cameras in the three forms (world, Godot axes
from the base point, BCF), for the backend's test and the client's.

A camera that is not finite, has a zero direction or up vector, or lacks its field of view (perspective, 0 to
180°) or its view-to-world scale (orthogonal, above 0) is refused with a `bcf_camera.` key.

## Components

A component is an entity id in the document and an IFC GlobalId in the file: `coypu_io_ifc.guid.global_id` of
the entity id, as the IFC export writes it, so a BCF file and an IFC file of the same project agree. On import a
GlobalId is resolved in this order:

1. `entity_id_of`: the entity whose own GlobalId it is, among the project's design rows;
2. the part the IFC export generates for each design, `global_id_for_path(project, "part/track/<design id>")`,
   which resolves to the design.

A GlobalId that resolves to neither is kept in the topic's `unresolved_global_ids`.

A BCF topic has no component list of its own: its components are in its viewpoints' selections. So on export a
topic's components and its unresolved GlobalIds join the selection of its first viewpoint, and on import a
topic's components are the union of the resolved selections of its viewpoints. A topic with components and no
viewpoint writes none.

## Export (`review.export_bcf`)

`review.export_bcf {path, topics?, issues?, include_open_issues, overwrite, job_id?}` is a job. It writes:

- the topics named in `topics`, or every topic when `topics` is null (`[]` writes none);
- each issue of the newest full check run named in `issues`, and with `include_open_issues` every issue of that
  run that is not accepted (an issue whose note is not `accepted`). Naming an issue that the run lacks is
  refused with `review.unknown_issue`, and asking for issues before any run with `review.no_check_run`.

An issue becomes a topic as follows:

| BCF | From the issue |
|---|---|
| GUID | `uuid5(ISSUE_NAMESPACE, issue id)`, with the fixed namespace `a2c541c6-c411-4743-b9a2-41c4fb7a9cc2`: a second export names the same topic |
| title | the issue's English sentence (the backend never translates it, ADR 0019), cut to 300 characters |
| type, status | `Issue`, `Open` |
| priority | `High` for an error, `Normal` for a warning, `Low` for information |
| labels | the issue's family |
| description | the sentence and its key |
| author, dates | `COYPU Builder`; created and modified at the time of the export |
| viewpoint | GUID `uuid5(ISSUE_NAMESPACE, "<issue id>/viewpoint")`; no snapshot |
| components | the GlobalIds of the issue's objects, in the viewpoint's selection |

The default viewpoint is a perspective camera with a 60° field of view. It stands 50 m back along the design
from the start of the issue's station range (along the tangent there) and 20 m above the alignment there, and
looks at the range's midpoint; its up vector is the world's up made square to the view. A range with no start
is the whole design, one with no end is its start alone, and both ends are held within the design. An issue
whose design cannot be built has no viewpoint.

When a topic the export writes has the GUID of an issue it would write (an issue topic imported earlier), the
topic is written and the issue is not: the project's topic carries the reviewers' comments.

The path follows ADR 0010: absolute, outside the repository, ending in `.bcf` or `.bcfzip`; an existing file is
replaced only with `overwrite`. The archive is built and written on a worker thread under the job's token, to a
temporary file beside the target that replaces it on success, so a cancel leaves no file. The answer counts
the topics, the issue topics and the snapshots written, and gives the file's size.

## Import and merge (`review.import_bcf`)

`review.import_bcf {path}` reads the archive on a worker thread, then merges it as one command, so one undo
removes the whole import and an import that changes nothing writes no history entry. Topics, comments and
viewpoints are matched by GUID, read as UUIDs (so upper-case GUIDs match).

- **A known topic** takes the archive's fields (title, type, status, priority, labels, description, assignee,
  due date, stage, modified and its author) when the archive's `ModifiedDate`, or its `CreationDate` when it has
  none, is later than the topic's `modified`. Dates are compared as times; a date without a zone is read as UTC,
  and a date that does not parse is never later. It also takes the comments and viewpoints whose GUIDs it lacks,
  and their components; an existing comment is never changed or repeated.
- **An unknown topic** is added with a new entity id, the archive's GUID and the origin `bcf`. When its GUID is
  that of an issue of the newest check run, that issue is its `related_issue`.
- **Text** is cleaned, not refused: a one-line field (title, type, status, priority, label, author, assignee,
  date, stage) has each run of whitespace and control characters made one space; a description or a comment
  keeps its line breaks and tabs and loses other control characters; each is cut to the commands' limits. An
  empty title becomes the topic's GUID; an empty author `unknown`.
- **Snapshots**: a PNG of at most 15 MiB is stored by its SHA-256; any other snapshot (a JPEG, a larger file) is
  dropped and its viewpoint kept without one.
- A camera that cannot be held (a zero vector, no lens) refuses the whole import with its key, and the project
  is unchanged.

The answer: `topics_added`, `topics_updated` (any field, comment or viewpoint changed), `topics_unchanged`,
`comments_added`, `viewpoints_added`, `unresolved_components` (the distinct GlobalIds of the archive that
resolve to nothing) and `snapshots_dropped`.

## Not in this version

- The client (T-230) and VR markups (T-239).
- BCF 2.1 archives, the BCF API, and clipping planes and bitmaps in viewpoints, which the reader keeps as raw XML
  and an import drops.
- A comment edited outside after it was imported keeps the text it was imported with.
