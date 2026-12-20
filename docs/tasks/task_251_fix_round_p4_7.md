# T-251 — Fix round after P4-7: linear placements in IFC, the capture's imagery wait, built-in WBS templates, large IFC context (backend, client, tools)

**Milestone:** Phase 4, fix rounds. **Depends on:** batch P4-7's first wave on master.
**ADRs:** 0009 (context data import), 0022 (placed objects), 0024 (IFC export), 0025 (rendering and output).
**Estimate:** medium, M, 5–7 h.

## Context

The reviews of batch P4-7's first wave found these defects. The cause of each is known or narrowed.

1. **Linear placements read back moved.** `ElementWriter.placement` in `coypu_io_ifc/elements_objects.py` writes
   an object's `IfcAxis2PlacementLinear` with `Axis` and `RefDirection` taken from `pose.relative`: the object's
   axes relative to the curve's frame at its station. IFC 4.3 takes a missing `RefDirection` from the curve's
   tangent at the location. So a given `Axis` and `RefDirection` are directions in the placement's own frame,
   not relative to the curve, and ifcopenshell 0.8 reads them so. When T-227 read the fixture's export back as
   IFC context, every product with a linear placement came back moved: `IfcColumn` up to 0.146 m, `IfcSlab` up
   to 300 m. Absolute and site placements matched to 1e-10 m (F247).
2. **The capture's imagery wait.** With `${COYPU_DATA}` set, `xray_kralupy`'s far orbit fails after 60 s with
   71 imagery tiles queued behind the imagery lane, which fetches one tile at a time by design (F52). The
   terrain itself is settled. The wait gives up while the imagery is still arriving (F218).
3. **The example WBS template by path.** The WBS editor's "apply the example" reads
   `example_wbs.yaml` from the backend package through a path beside `res://`. That path exists only in the
   development layout (F246).
4. **A large IFC as context.** T-226's child parse of the fixture's 81 MB export passes `PARSE_DEADLINE_S`
   (120 s). The same parse takes about 210 s in process (F248).
5. **The synthetic placement runner.** `backend/tests/fixtures/synthetic/placement.py` calls
   `handlers.DISPATCH[method]`, so it raises `KeyError` for any method served by a feature handler:
   `sheet_set.*`, `drawing.generate_set`, `drawing.export` (F212).

## Deliverables

- `backend/packages/io-ifc/src/coypu_io_ifc/elements_objects.py` and its module docstring; any other writer or
  reader of `IfcAxis2PlacementLinear` in the backend that makes the same assumption;
  `docs/data-contracts/ifc-mapping.md`'s placement section; `backend/tests/test_ifc_acceptance.py` (contract 1).
- `client/tools/capture/capture_driver.gd` (contract 2).
- `backend/packages/protocol/src/coypu_protocol/messages_wbs.py`,
  `backend/packages/server/src/coypu_server/wbs_commands.py`, `client/addons/coypu_quantities/quantities_session.gd`
  and `wbs_editor.gd` (contract 3).
- `backend/packages/kernel/src/coypu_kernel/cancel.py` and `backend/packages/io-gis/src/coypu_io_gis/jobs.py`
  (contract 4).
- `backend/tests/fixtures/synthetic/placement.py` (contract 5).
- The tests beside each, `client/locale/coypu.pot` and `docs/protocol/ipc.md` (regenerated).

## Contract

1. **Linear placements as IFC 4.3 defines them.**
   - **Verify first:** read buildingSMART's IFC 4.3 pages for `IfcAxis2PlacementLinear` and `IfcLinearPlacement`,
     and ifcopenshell 0.8's evaluation of them. Report what each says about the frame of `Axis` and
     `RefDirection`. If they disagree, stop and report before changing anything.
   - The export writes `Axis` and `RefDirection` in the frame the standard defines, so that the object's
     evaluated placement equals its `CartesianPosition` and its world pose.
   - `IfcPointByDistanceExpression`'s distance and offsets are unchanged. GlobalIds are unchanged.
   - Any backend reader of `IfcAxis2PlacementLinear` follows the same reading.
   - `ifc-mapping.md` says which frame the directions are in, with the standard's page as its reference.
2. **A wait that follows progress.**
   - A terrain wait in `capture_driver.gd` fails only when nothing has progressed for 30 s: no tile listed,
     attached or draped. It never waits more than 300 s in all, a hang guard that `COYPU_TIMING_SCALE` does not
     scale.
   - The timeout's error keeps T-250's diagnostics.
   - The app's imagery lane is unchanged.
3. **Built-in WBS templates from the backend.**
   - `wbs.apply_template` takes exactly one of `text`, `hash` and `builtin`. `builtin` names a template the
     backend ships; today `"example"`. An unknown name is refused with a key.
   - The WBS editor's "apply the example" sends `builtin: "example"`. No file in `client/addons/` reads a path
     beside `res://` into the backend's packages.
4. **A deadline that follows the file's size.**
   - A parse's deadline is the larger of `PARSE_DEADLINE_S` and a time per MiB of the file, set in
     `coypu_kernel.cancel` beside `PARSE_DEADLINE_S`, so the fixture's 81 MB export is read in the child process.
   - A cancel still ends the parse within its present bound.
5. **The placement runner.** The synthetic runner dispatches a feature handler's method as the server does.

## Acceptance criteria

1. **Linear placements.**
   - T-227's context cross-check passes for every product with a body, linear placements included, within the
     tolerance it uses for absolute placements or 1 mm, whichever is larger. Its `xfail` is removed, and its
     in-process patch too (contract 4).
   - `test_ifc_guid_stability.py` passes unchanged.
   - The fixture's export still has no finding in any layer.
2. **Capture.** `xray_kralupy` exits 0 with `${COYPU_DATA}` set. It is skipped, and the report says so, when the
   variable is unset. A unit test shows a wait that progresses past 60 s succeeds, and a wait with no progress
   for 30 s fails.
3. **Templates.** A unit test applies `builtin: "example"`; another refuses an unknown name and two of the three
   fields at once. The WBS editor's test sends `builtin`.
4. **Deadline.** A test with a small per-MiB time shows a large file gets the longer deadline, and a small one
   keeps `PARSE_DEADLINE_S`.
5. **Runner.** A synthetic fixture calls `sheet_set.create` through the runner.
6. **Mutants**, each killed by a named test:
   - the export's `RefDirection` back to the curve-relative axis;
   - the capture wait back on a fixed 60 s;
   - the WBS editor reading the file again.

## Out of scope

- More imagery lanes in the app (F218's throughput stays a finding).
- User-defined IFC types as `ObjectType` (F249).
- The side cards at 1280 × 800 in engineering (F244).
- The families on other meshes (F243).

## Verification

The Phase 4 conventions in `docs/tasks/README.md` apply. The backend suite with the `slow` cross-check, the
gates, the client tests touched, and the captures `xray_kralupy` (with `${COYPU_DATA}`), `ifc_export` and
`quantities` under the lock.

## Report back

Deviations first; what the standard and ifcopenshell say (contract 1's first step); the criterion numbers; the
cross-check's largest gap per class before and after; the mutant table.

## As built (2026-12-20)

- **Contract 1, the frame.**
  - buildingSMART's definition says the directions of `IfcAxis2PlacementLinear` are relative to the curve,
    while its default `Axis` is given in world terms.
  - ifcopenshell 0.8.5 reads a given `Axis` and `RefDirection` in the frame of the placement's
    `PlacementRelTo`. It takes the curve's frame only for an omitted direction.
  - The architect chose ifcopenshell's reading. The export sets no `PlacementRelTo` and writes the object's world
    axes, and `ifc-mapping.md` records the reading and why.
  - The cross-check passes, with the largest gap 2e-7 m. `test_ifc_linear_placement.py` guards the frame in the
    default run, on a track with no cant (F266).
- **Contract 4.** The deadline is the larger of `PARSE_DEADLINE_S` and 5.5 s per whole MiB, twice the slowest
  measured rate, so the fixture's 81 MB export gets 424 s. A child process takes its parent's deadline, so a
  reader inside it does not cut a large parse at 120 s. Readers that parse in the thread without a size keep
  120 s (F265).
- **Contract 3.** `QuantitiesSession.example_wbs_path()` is removed. The capture's `quantities` scenario and
  `test_quantities_live.gd` send `builtin: "example"` too.
- **Contract 2.** A wait fails after 30 s with no change in the listings, the build and attach counts or the
  drapes, or at 300 s. `xray_kralupy` passes with `${COYPU_DATA}` set; the base fails it.
