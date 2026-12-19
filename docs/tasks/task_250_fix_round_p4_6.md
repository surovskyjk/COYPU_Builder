# T-250 — Fix round after P4-6: keyed import warnings, imported descriptions, variant junctions, the capture's waits (backend, client, tools)

**Milestone:** Phase 4, fix rounds. **Depends on:** batch P4-6 on master.
**ADRs:** 0009 (context data import), 0019 (localisation), 0020 (junction families), 0023 (drawings), 0024 §4
(GlobalIds), 0025 (rendering and output), 0028 §5 (review topics).
**Estimate:** medium, M, 6–8 h.

## Context

The reviews of batch P4-6 found these defects. The cause of each is known.

1. **An alignment-only IFC under Detect.** `import.inspect` with no kind reads an IFC file as a model, so a file
   that holds alignments and no products is imported as a model with no products (F208, F213).
2. **Import warnings without keys.** `import.run` builds its `warning_refs` with `key=""`
   (`handlers.py`, where `ImportRunResult` is made). Every import warning reaches the client as English text only.
   This is the shape of F192 (F214).
3. **A multi-line imported description.** T-230 and T-248 let a comment hold line breaks and tabs, but
   `review.update` still refuses them in a topic's description. A BCF import keeps them there, so an imported topic
   whose description has two lines cannot be saved unchanged (F215).
4. **The stored GlobalId of an override.** `entity.set_ifc` (`ifc_commands.py`) stores
   `IfcMapRecord.global_id = global_id(row_id)`. The export writes an object's GlobalId from its `guid`
   (ADR 0024 §4, T-224 B), so the stored value differs from the exported one for objects. Nothing reads it yet
   (F216).
5. **Presentation families never applied.** `PresentationMaterials.for_name` is never called by the app. T-245
   mapped the `ifc_*` families in `presentation_materials.json`, but no picture shows them (F217).
6. **The capture driver waits on `settled()`.** `capture_driver.gd` waits on `TerrainField.settled()` in three
   places. T-235 B added `settled_where_loadable()`, which `ViewSettle` uses. With `${COYPU_DATA}` set,
   `xray_kralupy` fails with "terrain did not settle within 60 s" at its far realistic orbit (F218).
7. **The cab video runs into the ground.** In `output_kralupy`, the fine synthetic TIN ends at about 16.09 km,
   and the coarse one lies about 0.5 m above the rail beyond it. The cab clip passes that station after about
   1 s and shows grass (F219).
8. **Other variants' junctions.** `junction_network.derive` and `junction_views.network_of` read the active
   variant. So the schematic always shows the active variant's network, and a plan of another variant draws the
   active variant's junctions. This is the shape of F194 (F220).
9. **Two test races.**
   - `test_job_cancel_live.gd`: the inspection can finish before Cancel is pressed. The test then fails although
     nothing is wrong (F186).
   - `client/tests/helpers/backend_fixture.gd`: a helper waits on a request whose id is empty, which never
     resolves (F221).
10. **The Output mode's setup order.** `OutputMode.setup()` calls `_video.setup()` again without its hooks. So
    `main.gd` must call `setup_video()` after `setup()`, and nothing checks that order (F222).

## Deliverables

- `backend/packages/server/src/coypu_server/handlers.py` (the inspection and `import.run`), the importers'
  warnings in `coypu_io_gis` and the other `io-*` packages that return them, `message_keys.py` of each package that
  gains a key, `docs/protocol/messages.md` (regenerated) (contracts 1 and 2).
- `backend/packages/server/src/coypu_server/review_commands.py` (contract 3).
- `backend/packages/server/src/coypu_server/ifc_commands.py`, and the `IfcMapRecord` docstring in
  `coypu_document/coypub.py` (contract 4).
- `client/addons/coypu_viewport/view_looks/` and the context and model nodes that take a material (contract 5).
- `client/tools/capture/capture_driver.gd`, `client/tools/capture/scenarios/output_kralupy.json`
  (contracts 6 and 7).
- `backend/packages/server/src/coypu_server/junction_network.py`, `junction_views.py`, and the drafting views that
  call them (contract 8).
- `client/tests/integration/test_job_cancel_live.gd`, `client/tests/helpers/backend_fixture.gd` (contract 9).
- `client/addons/coypu_output/output_mode.gd`, `client/scene/main.gd` (contract 10).
- The tests beside each, `client/locale/coypu.pot` and `docs/protocol/ipc.md` (regenerated).

## Contract

1. **Detect and an alignment-only IFC.**
   - `import.inspect` with no kind, on an IFC file that holds `IfcAlignment` and no product, refuses with a new
     keyed message. Its sentence says the file holds alignments only and names the alignment import.
   - An IFC file with products is inspected as a model, as today, whether or not it also holds alignments.
   - `import.ifc_alignments` is unchanged. The import dialog's entry for it is T-227's.
2. **Keyed import warnings.**
   - Every warning an importer returns carries its key and arguments as well as its English text.
   - `import.run`'s `warning_refs` carry them. `warnings` keeps the English text.
   - The import dialog shows each warning through `Messages`.
   - A test walks every warning the importers can return and checks that each has a key in a `message_keys`
     module.
3. **A description as a comment.** `review.update` checks a description with the same rule as a comment: line
   breaks and tabs are allowed, and every other control character is refused with `review.bad_text`.
4. **The stored GlobalId.**
   - `entity.set_ifc` stores the GlobalId the export writes for that entity, from the same function the export
     uses. For an object that is its `guid`-based id.
   - Old documents are not rewritten. A test shows that the export never reads the stored column.
   - The `IfcMapRecord` docstring says what the column holds.
5. **Presentation families in the picture.**
   - In the presentation look, a node whose family has a procedural material in `presentation_materials.json`
     shows that material. This includes the context models' `ifc_*` families.
   - The engineering look is unchanged. Switching the look still sends no request and adds or removes no node.
6. **The capture's waits.**
   - Each terrain wait in `capture_driver.gd` uses `settled_where_loadable()`.
   - The panel wait is unchanged.
7. **The cab clip.**
   - `output_kralupy`'s cab clip runs where the fine TIN covers the track.
   - The scenario checks that the camera is at least 1 m above the terrain at the clip's first and last frames.
8. **Each variant's junctions.**
   - `junction_network.derive` and `network_of` take the variant, defaulting to the active one.
   - A plan, a schematic or a detail of a variant draws that variant's junctions.
   - The schematic's cache key covers the variant.
9. **The races.**
   - The cancel test holds the inspection until Cancel is pressed. It uses a test seam or a gate, never a delay.
   - The fixture helper refuses an empty id at once.
   - `test_junction_placement_live` prints the refusal's error when a frame-table request is refused, so F186's
     cause shows in the next full run.
10. **The Output mode's setup.** `setup()` and `setup_video()` can be called in either order, and the hooks given to
    `setup_video()` survive a later `setup()`.

## Acceptance criteria

1. **Detect.** An alignment-only IFC fixture under Detect gives the new key. The context fixture still gives a
   model with its products.
2. **Warnings.**
   - The walk test passes and fails when one key is removed.
   - The dialog's live test shows a translated warning from the template.
3. **Description.**
   - An imported BCF topic with a two-line, tabbed description is saved by `review.update` unchanged.
   - `\x07` in a description is refused.
4. **GlobalId.** After `entity.set_ifc` on an object with a `guid`, the stored id equals the exported
   `GlobalId`. A track keeps its id-based GlobalId.
5. **Families.**
   - A client test puts a context model with an `ifc_*` family in the presentation look and reads its material:
     it is the family's material.
   - In engineering it is unchanged.
   - `presentation_kralupy`'s shadow check still passes.
6. **Captures.**
   - `xray_kralupy` exits 0 with `${COYPU_DATA}` set. It is skipped, and the report says so, if it is unset.
   - `output_kralupy` exits 0, and its cab frames show the track, not the ground.
7. **Junctions.** A variant that adds a crossover shows it on its own plan and schematic. The active variant's
   plan and schematic do not show it.
8. **Races.** `test_job_cancel_live.gd` passes ten runs in a row under the lock.
9. **Setup.** A unit test calls `setup_video()` before `setup()` and the video's hooks still answer.
10. **Mutants**, each killed by a named test:
    - one warning's key dropped;
    - `review.update` refusing a tab again;
    - `derive` reading the active variant again;
    - the capture's terrain wait back on `settled()`.

## Out of scope

- The import dialog's entry for IFC alignments: T-227.
- Reading a large alignment file in a child process (the rest of F208).
- Quantities of another variant (F223).

## Verification

The Phase 4 conventions in `docs/tasks/README.md` apply. The backend suite, the gates, the client unit and
integration tests touched, and the captures `output_kralupy`, `presentation_kralupy`, `view_modes`, `context_ifc`
and `xray_kralupy` under the lock.

## Report back

Deviations first; the criterion numbers; which importers gained keys; the mutant table.

## As built (2026-12-19)

The review accepted these readings of the contract, and these decisions:

- Import warnings are keyed across the importers (`coypu_io_gis/sources/warned.py`). Merged-file warnings keep
  the inner key and gain a `files` argument; nested English arguments stay text.
- `review.create`'s description follows the same rule as `review.update`'s.
- Contract 5 applies the families to context nodes, with three exceptions: tree models keep their shader, the
  X-ray and Diagnostics fades keep theirs, and **water keeps `WaterMaterial`**, whose waves and reflections the
  water family would lose. Other meshes are F243.
- **`xray_kralupy` still fails with `${COYPU_DATA}` set, on the base too.** Contract 6 is met; the cause is
  draping the online orthophoto through one imagery lane (F218).
- Contract 9's gate is the backend's `COYPU_TEST_HOLD_INSPECT=1`, which holds `import.inspect` after its parse
  until a cancel, with a 120 s guard.
