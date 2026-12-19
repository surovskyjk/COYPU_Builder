# T-230 — Review topics in the app (client)

**Milestone:** P4.M3 Interoperability and automation. **Depends on:** T-229 A and B (review methods, snapshots, BCF
import and export, the camera golden); Phase 3's checks client (T-190, the issue list).
**ADRs:** 0028 §5 (BCF), 0001 (the client is a view), 0004 (axes), 0019 (`tr()`, `Fmt`), 0012 (feature addons).
**Estimate:** medium, M, 6–8 h.

## Context

T-229 puts review topics in the document and exchanges them as BCF. This task gives them a place in the app:
- a list beside the issue list;
- a topic editor with comments and viewpoints;
- "Add topic from view", which captures the camera and a snapshot;
- "Go to viewpoint", which restores the camera;
- import and export.

The same addon is the base the VR markups (T-239) send through, so the snapshot upload and the camera conversion
live here once.

## Deliverables

- **`client/addons/coypu_review/`** (new; `addon.cfg` depends on `coypu_core`, `coypu_viewport`, `coypu_shell`,
  `coypu_checks`):
  - `review_session.gd`: topics from `review.list`, the newest `review.get`, events, requests;
  - `review_camera.gd`: Godot camera ⇄ world camera (float64, through `Origin`), and the projection fields;
  - `snapshot_upload.gd`: captures a viewport's image, encodes PNG, uploads in parts (contract 3);
  - `review_panel.gd`: the list and the topic editor;
  - `review_group.gd`: the Review tab's group;
  - `review_editor.gd`: the node `main.gd` adds.
- **`client/addons/coypu_shell/ui/top_bar/ribbon.gd`**: `REVIEW_TOPICS_GROUP` on the Review tab after Checks (the
  minimal edit); **`client/scene/main.gd`**: adds the editor; **`user_settings.gd`**: `review.author`.
- **Tests:** `client/tests/unit/test_review_camera.gd` (with `shared/golden/bcf_camera.json`),
  `test_review_session.gd`, `test_snapshot_upload.gd`, `test_review_panel.gd`;
  `client/tests/integration/test_review_live.gd`.
- **Capture:** `client/tools/capture/scenarios/review_topics.json`: the panel with a topic open and its snapshot, at
  1280×800 and 1600×900.
- **Docs:** the manual chapter `27-review-topics.md` in `docs/manual/en/` and
  `docs/manual/cs/`; the translation template.

## Contract

1. **The group** on the Review tab: **Add topic** (from the current view), **Topics** (opens the panel, with the
   count of open topics), **Import BCF…**, **Export BCF…**. Its controls take no keyboard focus, as the ribbon's do
   not.
2. **The camera.** `ReviewCamera.from_godot(camera: Camera3D) -> Dictionary` gives a world camera (`position` E, N, H
   as float64, `direction`, `up`, `kind`, `fov_deg` vertical or `scale`); `to_godot(world, camera)` applies one. Both
   go through `Origin.local_of` and `Origin.from_render` (ADR 0026 §3), so the floating origin's offset is added in
   float64 before anything else. No other conversion is written in the addon.
3. **The snapshot.** `SnapshotUpload.capture(viewport, max_width := 1920) -> PackedByteArray` takes the viewport's
   texture after the frame is drawn, scales it to at most `max_width`, encodes PNG; `upload(png) -> String` sends it
   in parts of at most 512 KiB through `review.attach_snapshot` and answers the SHA-256. A PNG over 16 MiB is refused
   before sending, with a message.
4. **Add topic.** A small dialog: title (required), type, priority, labels, description, assignee, due date; the
   selection as components (with a toggle); the camera and snapshot of the 3D view, or of the plan view when it has the
   focus (orthogonal camera). OK sends `review.create` with origin `app` and the user setting's author. One Ctrl+Z
   removes it.
5. **The panel** (a dock panel):
   - a list: status dot, title, type, priority, comment count, modified date (`Fmt` date); filters by status and label;
     a search field on the title;
   - the topic: its fields editable in place (each change one `review.update`), components (click selects and frames
     them; unresolved GlobalIds shown greyed with a tooltip), viewpoints as thumbnails (from `review.snapshot`,
     cached per hash), comments in order with **Add comment** (optionally with the current view as a viewpoint);
   - **Go to viewpoint** applies the camera to the 3D view (or the plan view for an orthogonal one), restores the
     selection, and shows the snapshot beside it for comparison; Escape returns to the previous camera;
   - for a topic with `related_issue`, **Show issue** opens the issue in the issue list.
6. **Import and export.** Import runs `review.import_bcf` and shows the counts it answers. Export offers: the selected
   topics or all; "Include open check issues"; a path; overwrite confirmation; it runs `review.export_bcf` as a job
   with progress and Cancel.
7. **Keyboard.** The panel is a focus region: Tab cycles list, fields, comments; Enter on a list row opens it; Ctrl+Enter
   in the comment field sends; Escape returns the focus to where it came from.

## Acceptance criteria

1. **Camera golden.** `test_review_camera.gd` reads the 20 cameras of `bcf_camera.json` and converts Godot ⇄ world within
   1e-6 m and 1e-9 in direction; a camera about 15 km from the base point round-trips within 1 mm.
2. **Snapshot.** A 1920×1080 capture uploads in at most 32 parts, the SHA-256 the backend answers equals the one the test
   computes, and an image over the limit is refused without a request.
3. **Live round trip.** Against a real backend on Kralupy's design, after placing a catenary array (or on T-231 A's `kralupy_smoke` build): Add
   topic with two selected masts; Go to viewpoint
   after moving the camera restores it within 1 mm and 0.01°; add a comment; export BCF; delete the topic; import the
   file; the topic is back with its comment, components resolved, and its snapshot equal byte for byte.
4. **Issues.** Export with "Include open check issues" adds one topic per open issue (the count equals the issue list's);
   a second export of the same state is byte-identical.
5. **Undo.** Create, field edits and comments each undo with one Ctrl+Z; an import undoes as one.
6. **Layout and translation.** The capture scenario passes the reviewer's check at both sizes; every user-visible string
   goes through `tr()`; dates and numbers through `Fmt`.
7. **Mutants:**
   - the camera converted with float32 before the origin is added;
   - a snapshot taken before the frame is drawn (a black image; the test checks the image is not uniform);
   - Go to viewpoint ignoring orthogonal cameras;
   - a field edit sent as one command per keystroke (it must send on commit).

   Each must be killed by a named test.

## Out of scope

- VR markups (T-239), which reuse `ReviewCamera` and `SnapshotUpload`.
- Markup drawing on snapshots; clipping planes.
- A BCF server connection.

## Verification

The Phase 4 conventions in `docs/tasks/README.md` apply to every check below.

- From `backend/`: `uv sync --extra gis`, then the full backend suite (`uv run pytest`).
- `ruff check` and `ruff format --check` on `. ../tools`, `check_deps.py`, and `gen_protocol_docs.py --check`
  when the protocol changed.
- The client suite in an isolated run: `uv run python ../tools/run_client_tests.py -a tests`, and
  `check_strings.py` for new user-visible text.
- `tools/make_golden.py` only when the task adds a golden; any other golden change is a finding.

## Report back

Deviations from the contract first, each with its reason; files changed outside the deliverables;
each acceptance criterion with its evidence (a test name or a measured number); the mutant table.

## As built (2026-12-18)

The review accepted these readings of the contract:

- `SnapshotUpload.MAX_BYTES` is 15 MiB, the backend's own cap (32 parts of 512 KiB).
- The capture has two scenarios, `review_topics` (1280 × 800) and `review_topics_1600` (1600 × 900).
- `OrbitCamera.look_from(eye, forward)` lets Go to viewpoint restore the exact eye and direction.
- A comment keeps its line breaks; every other control character is refused (F182). A tab is still refused, but
  T-248 allows it (F205).
- The list's columns are Title, the comment count, Type, Priority and Modified. A generated object is named
  "<name> at km x.xxx".
- An unresolved GlobalId is shown greyed with a tooltip (F180).
- The selection is single, so Add topic attaches one object. The orbit rig cannot roll, or look straight up or
  down in perspective. The plan view shows only top-down orthogonal cameras (F207).
