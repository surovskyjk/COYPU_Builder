# T-239 — VR markups to review topics and BCF (client)

**Milestone:** P4.M4 Presentation and VR. **Depends on:**
- T-238 Part A (the panel, `XrPointer`, `pick_ray`);
- T-229 Part B (review topics, their commands and the BCF export and import);
- T-230 (`coypu_review`: `ReviewCamera`, `SnapshotUpload`, the topic events);
- T-231 Part A (build recipes with seeded ids, for the fresh-project check).

**ADRs:** 0026 §4 (markups) and §6 (acceptance); 0028 §5 (BCF 3.0, review topics); 0019; 0001.
**Estimate:** medium, M, 6–8 h.

## Context

ADR 0026 §4: a markup is a pin at the ray's hit, on the object hit. It records:
- the object's id;
- a category: issue, comment or question;
- a short text, chosen from a list on the panel, or added later on the desktop;
- the left eye's image as a snapshot;
- the head's pose as the viewpoint.

It becomes a review topic through the same command the desktop uses (`review.create`, with `origin: "vr"`), so
it exports to BCF with no VR-specific path. P4.M4's exit: a VR markup on a mast opens as a BCF issue on that
mast in a fresh project.

T-229 owns the review topic, its commands, the snapshot upload `review.attach_snapshot` (a PNG uploaded before
the command that uses it, in parts of at most 512 KiB, at most 16 MiB in all, answering its SHA-256), and the BCF
export and import. Its viewpoint cameras are in world coordinates (E, N, H), float64.

T-230 shows topics on the desktop. It also holds the client's only Godot ⇄ world camera conversion
(`ReviewCamera`) and the snapshot upload (`SnapshotUpload`). This task adds the VR side only, and goes through
both.

## Deliverables

- `client/addons/coypu_xr/markup_tool.gd` (`XrMarkupTool`): contract 1.
- `client/addons/coypu_xr/markup_panel.gd`: the panel page for the category, the short text, Save and Cancel.
- `client/addons/coypu_xr/topic_markers.gd`: the existing topics shown as markers in VR (contract 4).
- `client/addons/coypu_xr/eye_snapshot.gd` (`EyeSnapshot`): the left eye's image (contract 2). It has the same
  kind of seams as `ViewCapture`, so the tests replace the image.
- The panel's Markup entry (T-238 A's tools row).
- `client/addons/coypu_xr/addon.cfg` gains `coypu_review`.
- `client/addons/coypu_review/review_camera.gd`: one added function, `from_pose(position: PackedFloat64Array,
  basis: Basis, fov_deg: float, aspect: float) -> Dictionary`. The position is base-relative, so an origin shift
  between the trigger and Save changes nothing. It is the same conversion as `from_godot`, from a stored pose
  rather than a live camera. This is the only edit to T-230's files.
- Short texts as `tr()` keys in the message catalogue.
- Tests, new:
  - `client/tests/unit/test_markup_tool.gd`, `test_eye_snapshot.gd`;
  - `client/tests/integration/test_vr_markup_bcf.gd`, the end-to-end check of criterion 5.
- the manual's VR chapter (T-237), both languages: a section on markups.

## Contract

1. **Making a markup.**
   1. With Markup on, the trigger on a hit stores, at that moment:
      - the hit's position as the topic's `pin` (`[E, N, H]`, float64, project CRS, converted through `Origin`);
      - the entity id and kind from `XrPointer.hit()`;
      - the head's pose: its position in float64 through `Origin.render_to_base`, and its forward and up
        directions.

      A pin appears at the hit, placed through `Origin`.
   2. The panel asks for a category (`issue`, `comment`, `question`) and a short text. The texts are keys:
      `markup.check_clearance`, `markup.check_position`, `markup.check_height`, `markup.missing_element`,
      `markup.conflict`, `markup.looks_wrong`, `markup.note_for_later`. Cancel removes the pin.
   3. Save first uploads the snapshot of the frame **at the trigger**, kept in memory since the trigger, through
      `SnapshotUpload.upload`, which answers its SHA-256. Then it sends `review.create` with:
      - `title`: the category's word, the text and the entity's name, through `tr()`, with the station through
        `Fmt` when the entity is on a track;
      - `topic_type`: the category;
      - `description`: the text;
      - `components`: the entity id;
      - one viewpoint: the world camera `ReviewCamera.from_pose` gives for the head pose at the trigger, with the
        left eye's vertical field of view and aspect ratio. Its selected component is the entity, and its
        snapshot is the uploaded SHA-256;
      - `origin: "vr"`;
      - the author from T-230's `review.author` setting.

      The conversion to BCF's engineering coordinates stays T-229's, in its one place.
   4. A failure of either call removes the pin and shows the reason's key on the panel. A failed upload sends no
      `review.create`. An upload whose create failed is dropped by the server after its 10 minutes (T-229 A2), so
      no half-made topic remains.
2. **The snapshot.**
   - `EyeSnapshot.capture() -> Image` returns the left eye's image of the current frame. If the XR viewport's
     layered texture cannot be read, it uses the desktop mirror, which shows the left eye.
   - The image is scaled to at most 1 920 px wide (`SnapshotUpload`'s default) and encoded as RGB PNG of at most
     16 MiB. A larger one is reduced further before upload.
3. **Hits without an entity** (terrain, empty context) make a topic with no component. The pin is still kept.
4. **Markers.**
   - Every review topic of the project is shown in VR as a marker at its `pin` when the topic has one, else at
     its first component's position. A topic with neither has no marker.
   - The marker's colour follows the category, and its label is the title, through `tr()` and `Fmt`.
   - Markers follow `review.*` changes made on the desktop or by import, through `document.changed`, via T-230's
     ReviewSession.
   - **The `pin` field:** T-229 A's topic has `pin: [E, N, H] | null`, float64 in the project CRS, kept in the
     document. The client converts it through `Origin`. It is not written to BCF, because BCF 3.0 has no pin. This task
     adds no field.

## Acceptance criteria

1. **The flow** (headless, `MockXRInterface`, the image seam):
   - a scripted ray at a mast, the trigger, a category and a text, then Save. `review.list` then shows one topic
     with `origin: "vr"`, the mast's id as its component, the category and text; `review.get` then shows its viewpoint, its pin and its snapshot;
   - Cancel leaves no topic and no pin.
2. **The viewpoint** is the pose at the trigger, not at Save: the head is moved 2 m and turned 45° between them,
   and the topic's camera equals the pose at the trigger. The position matches within 1 mm about 15 km out, and the
   directions within 1e-6.
3. **The snapshot.**
   - The uploaded PNG decodes to the seam's image scaled to 1 920 px wide, and the topic's viewpoint holds its
     SHA-256.
   - Every part is at most 512 KiB, and the total is within 16 MiB.
   - The fallback to the mirror is taken when the layered read fails, which a seam forces.
4. **Failures.** A refused upload sends no `review.create`. A refused `review.create` leaves no pin and no topic.
   Both show their keys.
5. **End to end** (integration, the acceptance of ADR 0026 §6):
   1. the scenario fixture is T-231 A's `kralupy_smoke` recipe, built by the CLI through `uv run` with a deadline in
      `run_client_tests.py`, including a catenary array;
   2. a VR markup is made on one mast, and the project is exported to BCF (T-229 B);
   3. a fresh project is built from the same recipe, so it has the same seeded ids and GlobalIds;
   4. the BCF is imported there. It holds one topic whose component resolves to that mast's entity, with its
      viewpoint and snapshot.
6. **Markers.** A topic created on the desktop appears as a marker in VR within one event, and a deleted one
   disappears. A topic with a pin shows at the pin.
7. **Mutants**, each killed by a named test:
   - the viewpoint taken at Save;
   - the snapshot from the right eye;
   - the component left out;
   - `origin` sent as `"app"`;
   - the camera's direction reversed;
   - `review.create` sent before the upload has answered;
   - a part over 512 KiB.

## Out of scope

- Editing topics in VR beyond creating and cancelling. The desktop (T-230) edits texts, statuses and
  assignees.
- Voice notes, free text typed in VR, drawing in 3D.
- BCF itself: its format, export and import (T-229).

## Verification

The Phase 4 conventions in `docs/tasks/README.md` apply to every check below.

- The client suite, isolated; the backend suite (for the end-to-end path); `check_strings.py`.
- On the target PC, with the stereo mock: one markup made, and its snapshot looked at.

## Report back

- Deviations first: whether `pin` was added to the review topic, and any difference from T-229's or T-230's
  shapes.
- The mutant table.
- **Verify first** (unconfirmed for Godot 4.7): reading layer 0 of an XR viewport's texture into an `Image`.

## As built (2026-12-19)

The review accepted these readings of the contract:

- The viewpoint's position is `XrRig.head_position64()`, the rig's float64 anchor plus the head, because a
  float32 render position cannot hold 1 mm at 15 km.
- The aspect is kept in the client's camera, not on the wire.
- The categories are `issue`, `comment` and `question`, sent as the topic types Issue, Comment and Question.
- A component is sent only for an entity id the backend knows; a topic is made without a picture when none can be
  read.
- The markup tool sends `review.create` itself, with origin `vr`.
- Markup and Measure switch each other off. Markers read each new or changed topic once and show only in VR.
- Layer 0 of an XR viewport's texture is the left eye, read with `RenderingServer.texture_2d_layer_get`.
- `tools/run_client_tests.py` builds `kralupy_smoke` twice when the markup suite runs (F241).
