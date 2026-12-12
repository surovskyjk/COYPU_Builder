# T-194 — The object assembly editor

**Milestone:** P3.M1 Library and placement. **Depends on:** T-191 (`item/1`, `assembly/1`, flattening,
`catalogue.import`, `object.mesh`), T-193 (the library panel and the instance drawing).
**ADRs:** 0022 (§2–3), 0016 (definitions and their canonical text), 0013, 0012, 0001.

## Context

D21: object assemblies are built "in a small 3D editor, by snapping parts to attach points, saved as
declarative files". T-191 made `assembly/1` a file that the backend validates and flattens. This task is the
editor.

The editor holds no geometry. It edits the assembly's text model, and the backend validates the text,
flattens it and returns instances. A file edited as text and a file built in the editor are the same file
(P3.M1).

## Deliverables

- **Backend** (server and `coypu_design.placement`):
  - `assembly.preview {text, parameters, seq}`: a coalesced read. It validates and flattens the text. It
    returns the instances, which are the mesh keys plus transforms relative to the assembly origin, and each
    attach point's frame, or the first refusal with its key and line and column.
  - `assembly.format {text}`: returns the canonical text, with keys in schema order, numbers in shortest
    round-trip form, LF, and comments kept.
  - `assembly.edit {text, op}`: applies one structured edit to the text and returns the new canonical text.
    The ops are:
    - `add_part {ref, parent, parent_point, own_point, name?}`;
    - `remove_part {name}`;
    - `set_rotation {name, about_deg}`: the rotation about the attach axis;
    - `set_parameter {name, key, value}`;
    - `rename {name, to}`.

    Edits keep untouched text and comments byte for byte.
  - Saving is T-191's `catalogue.import` of the canonical text, so the result is one undoable revision.
- **Client:** `client/addons/coypu_library/assembly_editor/`.
  - `assembly_editor.gd`: a window with three parts:
    - the parts tree;
    - a 3D preview in its own `SubViewport`, with an orbit camera, the attach points drawn as small axes,
      and the selected part highlighted;
    - a property grid for the selected part's parameters and rotation.
  - `attach_snap.gd`: dragging a library entry onto the preview shows the candidate attach points. The
    nearest pair under the pointer is highlighted, and the drop sends `add_part` with that pair.
  - `assembly_text_view.gd`: a text tab showing the canonical text, editable. Applying it sends
    `assembly.preview`; refusals show at their line.
- **Entry points:**
  - "New assembly…" in the library panel;
  - "Edit assembly…" on an assembly entry, which opens its text;
  - "Save to project" (`catalogue.import`);
  - "Save as file…" (a native save dialog, `.yaml`).
- **Tests:**
  - `backend/tests/test_assembly_edit.py`;
  - `client/tests/unit/test_assembly_editor.gd`;
  - `client/tests/integration/test_assembly_editor_live.gd`.
- **Captures:** `client/tools/capture/scenarios/assembly_editor.json`.
- **Docs:**
  - the manual chapter "Building an assembly", in en and cs;
  - `docs/data-contracts/placement.md`: the three methods;
  - `ipc.md`, regenerated.

## Contract

1. The client never composes transforms. The preview draws exactly the backend's instances and attach frames.
2. Every structured edit goes through `assembly.edit`, and the text is the single source of truth.
   - Undo inside the editor is a stack of texts.
   - Saving to the project is one revision.
3. Rotation steps are 15° by default and 5° with Shift. They are about the child's attach axis: the z axis of
   the attach frame.
4. **Parameters** passed down are shown as `parent.param` expressions. Editing one sends `set_parameter`. A
   bad expression is refused by the backend with its key, and the old value stays.
5. **Limits:** T-191's caps apply (1000 parts, the 2 MiB text and the cycle refusal). The editor shows the
   key's sentence.

## Acceptance criteria

1. **Same file both ways.** The starter `catenary_mast_assembly` is built in the editor from its items, with
   scripted drags and drops:
   - foundation, mast, cantilever, insulators;
   - the same rotations and parameters.

   The saved canonical text equals `assembly.format` of the starter file byte for byte. Its hash equals the
   starter's hash.
2. **Text edits round-trip.** A comment and an unusual key order in the text tab survive an `add_part` and a
   `remove_part` of another part. The untouched lines are byte-identical.
3. **Snapping.** Dropping a cantilever 0.3 m from the mast's bracket point attaches it there: its transform
   is `T_parent·P·own⁻¹` to 1e-12. A drop beyond 0.5 m attaches nothing.
4. **Refusals.** A cycle, an unknown point, a bad expression and a 1001st part are each refused with their
   key. The editor's state is unchanged.
5. **The P3.M1 exit, with the editor.** The assembly built in criterion 1 is saved to the project and arrayed
   along Kralupy's curve with T-193's array tool. The masts follow a PI drag. This equals T-193's criterion 1
   run with the starter file.
6. **Budget.**
   - `assembly.preview` of a 40-part assembly takes at most 10 ms (median).
   - A drop commits and redraws within 100 ms.
   - The editor's frame p95 is at most 16.7 ms while orbiting.
7. **Mutants:**
   - the client composing a transform;
   - `assembly.edit` reformatting untouched lines;
   - the snap radius ignored;
   - rotation about the wrong axis.

   Each must be killed by a named test.

## Out of scope

- Section assemblies (T-179's cross-section viewer).
- Editing `item/1` primitives in the app; items stay text files in the MVP.
- Materials and textures beyond the item's colour.
