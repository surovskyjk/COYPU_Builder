# T-225 — The IFC work schedule, and the terrain option (backend)

**Milestone:** P4.M2 IFC 4.3. **Depends on:** T-222. The assignments name the element products of T-224, so
the full assignment test runs once T-224 A has landed (contract 4).
**ADRs:** 0024 §8 (the work schedule), §9 (terrain); 0014 (stages, status), 0013.
**Estimate:** medium, M, 5–7 h.

## Context

D52 and D53 ask for the construction stages as a real IFC work schedule, with tasks linked to their elements.
Schema 2 holds `stage (id, name, order, planned_start, planned_end, note)` with dates as `YYYY-MM-DD`, and every
design entity has a `stage_id` and a status. ADR 0024 §8 fixes the structure: a work plan, a planned work
schedule controlling one summary task, one task per stage in order, task times, assignments to elements, and
finish-to-start sequences.

The terrain option of ADR 0024 §9 (`options.terrain` of T-222) is small and has no other home in the
milestone, so it is here.

## Deliverables

- `backend/packages/io-ifc/src/coypu_io_ifc/schedule.py` and `terrain.py`.
- **`server`:**
  - the view gains `stages()` and `terrain_tiles(buffer_m)`;
  - the clipping of contract 6 runs in the server, which has the terrain stack and the gis extra.
- **Validation:** the rules of contract 5 in `validate.py`.
- **Tests:** `backend/tests/test_ifc_work_schedule.py`, `backend/tests/test_ifc_terrain.py`.
- **Docs:** the schedule and terrain sections of `docs/data-contracts/ifc-mapping.md`; the protocol page for
  the new option.

## Contract

1. **The plan and the schedule.**
   - An `IfcWorkPlan` (path `work/plan`), declared by the project (`IfcRelDeclares`).
   - It aggregates one `IfcWorkSchedule` (`PLANNED`, path `work/schedule`).
   - Both have:
     - `CreationDate` = the header time;
     - `StartTime` = the earliest planned start, or the header time's date when no stage has one;
     - `FinishTime` = the latest planned end, when one is set.
   - The schedule controls one summary `IfcTask` (path `work/summary`, named after the variant) through
     `IfcRelAssignsToControl`. The summary task nests the stage tasks through one `IfcRelNests`, in stage order.
2. **A stage's task** has GlobalId `global_id(stage id)`. Its attributes:
   - `Name` = the stage name, `Description` = its note, `Identification` = its order;
   - `IsMilestone` false;
   - `PredefinedType`: `DEMOLITION` when every element assigned to it has the status `to_be_removed`, otherwise
     `CONSTRUCTION`;
   - `TaskTime`, when a date is set: an `IfcTaskTime` with `ScheduleStart` = `<planned_start>T00:00:00`,
     `ScheduleFinish` = `<planned_end>T23:59:59`, and, when both are set, `ScheduleDuration` = `P<n>D` with *n*
     the days counted inclusively. `DurationType` is `ELAPSEDTIME`.

   Every stage of the project has a task, including a stage with no element in the exported variant.
3. **Sequences.** Consecutive stage tasks, by `order`, are linked by `IfcRelSequence` (`FINISH_START`, no lag),
   path `rel/sequence/<predecessor GlobalId>`.
4. **Assignments.**
   - **Outputs** (ADR 0024 §8): every element of the stage with the status `new`, `existing` or `modified` has one
     `IfcRelAssignsToProduct`, path `rel/output/<element GlobalId>`: `RelatingProduct` = the element, `RelatedObjects` =
     (the stage task,).
   - **Inputs**: the stage's `to_be_removed` elements are the `RelatedObjects` of one `IfcRelAssignsToProcess` per task,
     path `rel/process/<task GlobalId>`, with the task as `RelatingProcess`.
   - A stage's elements are every `IfcElement` product made from an entity of the exported variant whose
     `stage_id` is that stage:
     - an object's product, and an assembly's parts;
     - a track's rails, sleepers, courses and earthworks pieces;
     - a junction's assembly and its parts;
     - a structure's elements.

     They are listed in GlobalId order. Spatial parts and alignments are not assigned.
   - An element without a stage is assigned to no task.
5. **Validation, layer 2.**
   - `ifc.schedule_order`: the nesting order and the sequence chain disagree.
   - `ifc.task_dates`: a task finishes before it starts.
   - `ifc.task_foreign_element`: an assignment names a product that is not in the file.
6. **Terrain** (`options.terrain`, false by default, and `options.terrain_buffer_m`, 50 by default, an added
   optional field). The terrain surface of the project's terrain stack:
   - covers the corridor envelope of every exported track design with that buffer, as `envelope` computes it;
   - is triangulated at its source resolution, and its triangles are clipped to the envelope polygon;
   - is cut into tiles on the project's terrain tile grid. Each tile is one `IfcGeographicElement` (`TERRAIN`)
     with path `terrain/<i>/<j>`, contained in the site, and its body is tile-local float64.

   A project without terrain writes none, with the warning `ifc.no_terrain`. Other context (imagery, buildings,
   base maps, models) is never written.

## Acceptance criteria

1. **Structure.** A project with four stages (one without dates, one with only a start) exports:
   - one plan, one schedule and one summary task, with four stage tasks nested in stage order;
   - three finish-to-start sequences;
   - task times as in contract 2, and `P31D` for a stage from 2027-03-01 to 2027-03-31.

   Validation layers 1 and 2 find nothing.
2. **Assignments.** On the T-224 fixture, with stages set on the design, the junctions, a catenary array and the
   bridge:
   - every element product of a staged entity is assigned to exactly one task, and no other is;
   - a stage holding only `to_be_removed` objects is typed `DEMOLITION`.
3. **Reordering.** `stage.reorder` and a second export change the nesting order and the sequences. No GlobalId
   changes.
4. **Variants.** Exporting a second variant writes every stage task again. Its assignments name only that
   variant's products.
5. **Terrain.**
   - On the synthetic terrain fixture, every terrain vertex lies inside the envelope buffered by 1e-6 m.
   - Each vertex's height equals the terrain stack's height at that point to 1e-6 m.
   - The surface's plan area equals the envelope's area inside the terrain's extent to 0.1 %.
   - Exporting without the option writes no `IfcGeographicElement`.
6. **Budget.** The schedule adds at most 1 s to the Kralupy export. The terrain, with a 50 m buffer on the
   synthetic 1 m terrain, adds at most 15 s.
7. **Mutants:**
   - the sequence built in id order instead of stage order;
   - `ScheduleFinish` taken from the planned start;
   - a demolition-only stage typed `CONSTRUCTION`;
   - an assignment naming another variant's product;
   - a terrain triangle that crosses the envelope kept whole.

   Each must be killed by a named test.

## Out of scope

- Resources, costs and calendars in the schedule (`IfcConstructionResource`, `IfcCostSchedule`).
- Stages with durations computed from quantities.
- Exporting imagery as a texture on the terrain.

## Verification

The Phase 4 conventions in `docs/tasks/README.md` apply to every check below.

- From `backend/`: `uv sync --extra gis --extra ifc`, then the full backend suite (`uv run pytest`).
- `ruff check` and `ruff format --check` on `. ../tools`, `check_deps.py`, and `gen_protocol_docs.py --check`
  when the protocol changed.
- `tools/make_golden.py` only when the task adds a golden; any other golden change is a finding.

## Report back

Deviations from the contract first, each with its reason; files changed outside the deliverables;
each acceptance criterion with its evidence (a test name or a measured number); the mutant table.
