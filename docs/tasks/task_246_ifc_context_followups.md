# T-246 — IFC context follow-ups: the import dialog, a stored reading for products, dense model tiles (backend and client)

**Milestone:** P4.M2 IFC 4.3. **Depends on:** T-226 on master.
**ADRs:** 0009 (context sources), 0024 §11 (import), 0003 (the event loop and its addendum), 0011
(the context field), 0019 (messages).
**Estimate:** medium, M, 6–8 h.

## Context

T-226 imports an IFC model as context: its products become `ContextProduct`s of the `models` kind, tiled, meshed
and shown with the other context. Its worker found three gaps that the task left out:

- **The import dialog cannot import a model (F4).** `import_dialog.gd`'s `KIND_CHOICES`, `VECTOR_KINDS`,
  `IMPORT_AS_CHOICES` and `ImportDialog.kind_titles()` have no `models`. A model can be imported through the
  protocol, the MCP server and the capture tool, but not by a user. A model without a map conversion also needs
  its insertion point and rotation, which the dialog has no fields for.
- **A project re-reads its models on open (F3).** `make_reading` keeps a source's products only when
  `payload_codec` knows their type, and it does not know `ContextProduct`. So an IFC source is parsed again from
  its stored file each time the project opens: about 40 s for a model of 20 000 products.
- **A dense model's tiles are refused (F5).** `context.mesh` refuses a tile whose estimated frame exceeds
  `MAX_FRAME_BYTES` (15 MiB, under the client's 16 MiB buffer). At 84 bytes per triangle, 20 000 boxes in one
  512 m tile come to about 30 MB, so the model imports and is never drawn. One detailed building can do the same.

## Deliverables

- **Client:** `client/addons/coypu_shell/ui/dialogs/import_dialog.gd`: the `models` kind (contract 1); its tests.
- **Backend:**
  - `payload_codec`'s `ContextProduct` type (contract 2), and the IFC reader's reading version;
  - `coypu_server/context.py`: the split of contract 3, with its `context.mesh` answer.
- **Client:** the context field asks for and draws a split tile (contract 3).
- **Tests:**
  - `backend/tests/test_ifc_context_reading.py`;
  - `backend/tests/test_context_mesh_split.py`;
  - `client/tests/unit/test_import_dialog.gd`, which already exists;
  - the context field's tests.
- **Capture:** `context_ifc.json`. Drop its `context_ifc_wayside` shot, where the bridge is a speck on the
  horizon, and add a shot of the dialog with the model's settings.
- **Docs:**
  - `docs/data-contracts/import-framework.md`: the model's settings in the dialog, and the stored reading;
  - the protocol page of `context.mesh`.

## Contract

1. **The dialog.**
   - `models` joins the kind and import-as choices, with the title "Models".
   - When inspection reports no map conversion, the dialog shows the insertion point (E, N, H in the project CRS)
     and the rotation in degrees. Import stays disabled until the point is given, so the dialog never places a
     model at the origin.
   - When the file has a map conversion, the fields are hidden and the inspected CRS is shown.
   - Every new label is translatable (ADR 0019), in English and Czech. (Read 2026-12-19: no Czech catalogue
     exists yet, and ADR 0019 §5 adds one when the user asks, so the labels are in the template.)
2. **The stored reading.**
   - `payload_codec` encodes a `ContextProduct` in full:
     - its key, id, class, name and containers;
     - its anchor;
     - its triangles in float64 world coordinates;
     - its material family.
   - Decoding gives an equal value, its arrays bit-identical.
   - The IFC reader's reading version rises by one, so a project saved before this task reads its models once more
     and stores them.
   - A project with an IFC source then opens without reading the IFC file (the T-181 rule that
     `test_open_without_reparse.py` checks for the other kinds).
3. **Split tiles.**
   - A `models` tile whose frame would exceed `MAX_FRAME_BYTES` is answered in parts: `context.mesh {tile,
     part}`, where `part` is 0, 1, 2 and so on. Each part holds whole products, in key order, and stays under the
     limit.
   - The first answer gives `parts`, the number of parts. The client asks for the rest one by one, through the
     paging it already has, and draws them as one tile.
   - A single product over the limit is left out with a keyed warning in the source's report (a new key,
     `context.product_frame_too_large`), never by failing the tile.
   - Other kinds keep one part per tile.

## Acceptance criteria

1. **Dialog.** A test drives the dialog through each case:
   - a georeferenced fixture imports with no insertion fields shown;
   - a local fixture keeps Import disabled until a point is entered, then imports at the point within 1e-6 m;
   - the kind list and import-as list hold `models`.
2. **Reading.**
   - Save a project with the bridge fixture as context, then reopen it: the IFC reader is not called (a probe
     counts calls), and every product equals the imported one with its arrays bit-identical.
   - A project saved with the previous reading version reads the file once, then opens without reading it.
3. **Split.**
   - The generated 20 000-product model's tile is answered in parts, each frame under `MAX_FRAME_BYTES`.
   - The union of the parts equals the unsplit mesh: same triangles, in the same order within each product.
   - The client draws all of them.
   - Before and after a split, a pick returns the same product.
4. **Budget.** On the 20 000-product model, opening a saved project takes at most 5 s, the IFC parse excluded. Drawing
   every part of the dense tile takes at most 3 s after the first answer.
5. **Mutants**, each killed by a named test:
   - Import enabled without a point;
   - the codec dropping the material family;
   - a part cut through a product;
   - the client drawing only part 0.

## Out of scope

- Presentation materials for the IFC classes (T-245).
- The library's Import model dialog (T-193, `model_import_dialog.gd`), which makes catalogue items. The two
  dialogs stay apart: one adds context to the project, the other adds an item to the library.
- Splitting tiles of the other context kinds.

## Verification

The Phase 4 conventions in `docs/tasks/README.md` apply. The backend and client suites, the gates, the captures
`context_ifc`, `context_kralupy` and `view_modes` under the lock.

## Report back

Deviations first; the criterion numbers; the mutant table; the frames looked at.

## As built (2026-12-19)

The review accepted these readings of the contract:

- The stored reading has `READING_VERSION` 2. A project saved before it shows the read-again warning once.
- A model tile is split into parts above `MAX_DRAWN_TRIANGLES`, 180 000. Parts are cached as `<mesh>#<part>`.
- `payload_codec` imports the families from `coypu_io_mesh.models`, which `io-gis` already declares.
- Measured: a saved 20 000-product model opens in 676 ms of 5 s; each part after the first in 614 ms of 3 s; the
  client's part in 162 ms of 3 s. Importing 20 000 boxes takes about 22.5 s.
- Detect still inspects an alignment-only IFC as a model (F213), and import warnings carry no key (F214): T-250.
