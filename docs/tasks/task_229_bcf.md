# T-229 — BCF 3.0: review topics in the document, `io-bcf`, issues as topics, import and export (backend)

**Milestone:** P4.M3 Interoperability and automation. **Depends on:** Part A: Phase 3 on master (entities,
commands, `file_body`, ADR 0014). Part B: T-229 A, T-222 (the GlobalId functions), Phase 3's checks (T-189,
issues with stable ids).
**ADRs:** 0028 §5 (BCF 3.0), 0021 (issues), 0024 §2 and §4 (engineering coordinates, GlobalIds), 0013 (commands),
0010 (file rules).
**Estimate:** Part A medium, M, 7–9 h; Part B medium, M, 6–8 h.

## Context

D33 asks for review comments and VR markups as BCF issues linked by GUID, so that a reviewer in another tool
and a reviewer in the app (or in VR, T-239) work on the same list. ADR 0028 §5 decides:
- **Review topics are user data.** A `review_topic` entity is shared by every variant, edited by undoable commands,
  and holds its viewpoints, comments and snapshots.
- **Check issues stay derived** (ADR 0021). They become topics only when exported, with a GUID derived from the
  issue id, so a second export updates the same topic.
- **BCF components are IFC GlobalIds**, computed as the IFC export computes them, and cameras are in the IFC
  export's engineering coordinates.
- `io-bcf` is a new I/O package using only the standard library (`zipfile`, `xml.etree`).

## Parts

- **A**: the `review_topic` entity and its commands; snapshots; `io-bcf`'s model, reader and writer; round trip.
- **B**: the camera conversion and its golden; issues as topics; `review.import_bcf` with merge; `review.export_bcf`.

## Deliverables

- **A — `backend/packages/model/src/coypu_model/review.py`**: `ReviewTopic`, `Viewpoint`, `Camera`, `Comment`
  (frozen).
- **A — `document`:** the topic's codec in `coypu_document/review_rows.py`; snapshots in `file_body` by SHA-256.
- **A — `backend/packages/io-bcf/`** (new, tier 4, standard library and kernel only; ADR 0012's table gains its row, R6).
  This task adds its `PINNED` line in `tools/check_deps.py`. Files: `src/coypu_io_bcf/model.py`, `reader.py`,
  `writer.py`, `schema_check.py`. `reader.py` uses `xml.etree` on untrusted archives and relies on expat's
  amplification limits (Python 3.13); no other XML library is added.
- **A — `protocol` and `server`:** `coypu_protocol/messages_review.py`, `coypu_server/review_commands.py`; the methods
  of contract A3.
- **B — `backend/packages/kernel/src/coypu_kernel/bcf_camera.py`**: the conversion of contract B1;
  `tools/make_golden.py` gains `shared/golden/bcf_camera.json`.
- **B — `server`:** `coypu_server/review_bcf.py` (issues as topics, import, export).
- **Tests:**
  - A: `backend/tests/test_review_commands.py`, `test_bcf_roundtrip.py`, `test_review_snapshot.py`;
  - B: `test_bcf_camera_golden.py`, `test_bcf_issues.py`, `test_bcf_import_merge.py`.
- **Docs:** `docs/data-contracts/review-topics.md`, new; the protocol pages.
- **Methods.** Add the feature's tuple to `FEATURE_METHODS` (T-208 D), its server modules (`review_commands.py` and `review_bcf.py`) to T-208 C's map, and every new error sentence to its package's `message_keys` table (ADR 0019; T-184 C's walk checks every module).

## Contract

1. **A — `ReviewTopic`** (an entity of kind `review_topic`, `variant_id` null) holds:
   - `guid` (a UUID string, the BCF topic GUID; for a topic made in the app it is the entity id as a UUID);
   - `title`, `topic_type`, `status`, `priority`, `labels`, `description`, `assignee`, `due_date`, `stage` (free
     text), `author`, `created`, `modified_author`, `modified`;
   - `components`: entity ids, plus `unresolved_global_ids` (GlobalIds not found in the project);
   - `pin`: `[E, N, H]`, float64 in the project CRS, or null. The client converts it through `Origin`;
   - `viewpoints`: each with a GUID, a `Camera` (perspective with a field of view, or orthogonal with a view-to-world
     scale) as float64 position, direction and up in **world** coordinates (E, N, H), the selected and visible
     component ids, and a snapshot's SHA-256 or none;
   - `comments`: each with a GUID, author, date, text and an optional viewpoint GUID;
   - `origin`: `app`, `vr` or `bcf`; `related_issue`: a check issue id or none.

   Dates come from the server's clock, which tests replace.
2. **A — Snapshots.** A PNG of at most 15 MiB (so that `review.snapshot`'s answer fits the client's 16 MiB
   inbound frame; amended 2026-12-15, F160), uploaded before it is used, in parts:
   `review.attach_snapshot {upload_id, part, parts, blob png}` (internal stability): parts from 0 in order, each at
   most 512 KiB, at most 32 parts. The last part checks the PNG signature and size and answers its SHA-256; the bytes
   go into `file_body`. An upload not used by a command within 10 minutes, or by the end of the session, is dropped.
   T-239 (VR markups) and T-230 use this method.
3. **A — Methods.** Every mutating method is one undoable command.

   | Method | Kind | Notes |
   |---|---|---|
   | `review.list {status?, label?, component?}` | read | Topics without viewpoint detail, newest first. |
   | `review.get {id}` | read | One topic, complete; snapshot hashes, not bytes. |
   | `review.snapshot {sha256}` | read | The PNG as a blob. |
   | `review.create {title, …, viewpoint?, components?, origin}` | mutate | Answers the new id. `origin` is `app` or `vr`. |
   | `review.update {id, fields}` | mutate | `modified` and `modified_author` set by the server. A field absent from `fields` is unchanged; a null clears `assignee`, `due_date` or `pin`; a null in any other field is refused with `review.field_required` (amended 2026-12-15, F164). |
   | `review.comment {id, text, viewpoint?}` | mutate | Adds a comment (and its viewpoint, if given). |
   | `review.delete {ids}` | mutate | |
   | `review.attach_snapshot` | internal | Contract A2. |

   `review.create`, `review.update` and `review.comment` take an optional `author`, which the client fills from its
   user setting (ADR 0028 §5); without it, `unknown`. The CLI and MCP pass their own or none.
4. **A — `io-bcf`.** `read_bcf(path) -> BcfArchive` and `write_bcf(archive, path)`, for BCF 3.0:
   - `bcf.version`, `extensions.xml` (topic types, statuses, priorities and labels in use), `documents.xml` only if
     read (kept, not created);
   - one folder per topic: `markup.bcf`, its `.bcfv` viewpoints and their PNG snapshots;
   - unknown elements are kept as raw XML on read and written back unchanged;
   - output is deterministic: topics by GUID, elements in schema order, fixed zip times, no extra fields;
   - `schema_check.py` checks the XML against the element orders and required elements of the BCF 3.0 schemas,
     written as a small table in the module (no schema files bundled, no XML library added).
5. **B — The camera.** `coypu_kernel.bcf_camera`:
   - `to_bcf(camera, base_point) -> BcfCamera`: world (E, N, H) to the IFC export's engineering coordinates
     (`x = E − E0`, `y = N − N0`, `z = H − H0`, ADR 0024 §2); direction and up as unit vectors; field of view in
     degrees (vertical, as BCF 3.0 uses);
   - `from_bcf(bcf, base_point) -> Camera` its inverse;
   - `godot_from_world` is not here: the client maps world to Godot axes as it always does.

   The golden `bcf_camera.json` holds 20 cameras in three forms: world, the client's Godot axes relative to the base
   point, and BCF. The backend test checks world ⇄ BCF; T-230's client test checks Godot ⇄ world with the same
   file.
6. **B — Issues as topics.** `review.export_bcf {path, topics?, issues?, include_open_issues, overwrite}` (job):
   - writes the chosen topics; with `include_open_issues`, each open issue of the active variant's newest check run
     as a topic whose GUID is `uuid5(NAMESPACE, issue_id)` (one fixed namespace UUID in the code), title from the
     issue's English sentence (the backend never translates it, ADR 0019), type `Issue`, priority from severity, and a default viewpoint looking
     at the issue's station range from 50 m back and 20 m up, without a snapshot;
   - components are IFC GlobalIds from T-222's functions, so a BCF file and an IFC export of the same project agree;
   - ADR 0010's write rules.
7. **B — Import and merge.** `review.import_bcf {path}` (mutate, one history entry):
   - a topic whose GUID is known updates the fields whose `modified` is newer, and adds comments and viewpoints by
     GUID; a topic whose GUID is unknown is added with origin `bcf`;
   - a component GlobalId is resolved to an entity in `server` with T-222's `coypu_io_ifc.guid` (`entity_id_of`
     for an entity's own GlobalId, then `global_id_for_path` over the project's generated parts); one that does not
     resolve is kept in `unresolved_global_ids`. `io-bcf` itself imports nothing from `io-ifc` (same tier, ADR 0012);
   - the answer counts topics added, updated and unchanged, comments added, and unresolved components.

## Acceptance criteria

1. **A — Commands.** Create, update, comment and delete each undo and redo to the byte; save and reopen keep topics
   and snapshots; topics are listed in every variant and are not reported by `variant.compare`.
2. **A — Snapshots.** A 3 MiB PNG uploaded in 6 parts gives the same SHA-256 as the file; out-of-order, repeated,
   oversized and non-PNG parts are refused with their keys; an unused upload is gone after the timeout (a test clock).
3. **A — Round trip.** 20 topics with viewpoints, comments and snapshots: write, read and write again gives
   byte-identical archives; unknown elements from a hand-made archive survive the round trip; `schema_check` passes on
   every written file and fails on five broken ones (a missing required element, a wrong order, a bad GUID, a missing
   snapshot file, a wrong version).
4. **B — Cameras.** The golden's 20 cameras convert both ways within 1e-9 m and 1e-12 in direction; a camera about 15 km
   from the base point keeps 1 mm.
5. **B — Issues.** On Kralupy's design with a radius issue: two exports give the same topic GUID; the topic's
   component GlobalIds equal the IFC export's for the same entities; the default viewpoint looks at the issue's range
   (the range's midpoint is within 1° of the view axis).
6. **B — Merge.** An archive edited outside (a new comment, a changed status with a newer date, a new topic, a
   component GlobalId unknown to the project): import adds the comment once, updates the status, adds the topic with
   origin `bcf`, keeps the unknown GlobalId, and a second import of the same archive changes nothing. One Ctrl+Z
   removes the whole import.
7. **Budget.** 200 topics with one 1 MiB snapshot each: written or read in at most 5 s each.
8. **Mutants:**
   - A: a snapshot part accepted out of order; zip times taken from the clock; unknown elements dropped;
   - B: `y` and `z` swapped in the camera; the issue topic GUID from a random UUID; a merge that duplicates comments;
     an older `modified` overwriting a newer one.

   Each must be killed by a named test.

## Out of scope

- The client (T-230) and VR markups (T-239).
- BCF API (the web service); BCF 2.1 export (2.1 archives may be read later).
- Clipping planes and bitmaps in viewpoints (kept raw on read, not created).

## Verification

The Phase 4 conventions in `docs/tasks/README.md` apply to every check below.

- From `backend/`: `uv sync --extra gis`, then the full backend suite (`uv run pytest`).
- `ruff check` and `ruff format --check` on `. ../tools`, `check_deps.py`, and `gen_protocol_docs.py --check`
  when the protocol changed.
- `tools/make_golden.py` only when the task adds a golden; any other golden change is a finding.

## Report back

Deviations from the contract first, each with its reason; files changed outside the deliverables;
each acceptance criterion with its evidence (a test name or a measured number); the mutant table.
