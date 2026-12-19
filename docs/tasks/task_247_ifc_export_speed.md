# T-247 — IFC export speed: the corridor solids and the entity writes (backend)

**Milestone:** P4.M2 IFC 4.3. **Depends on:** T-224 Part A on master.
**ADRs:** 0024 §6 (geometry) and §12 (budgets), 0003 (the event loop and its addendum).
**Estimate:** medium, M, 5–7 h.

## Context

T-224 Part A writes the track, the junctions and the earthworks of a variant as IFC elements. Every criterion
holds except its budget: Part A's share is 45 s and 1.6 GB on the Kralupy fixture. The export runs as a job, in a
`run_job` child, and is cancellable, so the budget is about the user's wait and the laptop's memory, not about
correctness.

Part A's last round measured, on the Kralupy fixture:
- **Overall:** 83 s unlocked, with a client suite running beside it; `write_track` took 71 s of that over four
  calls, and the IFC write 10.9 s. Round 3 had measured 81.9 s under the lock, with a child peak of 1623 MB.
- **Profile** (cumulative, profiled run):
  - `earthwork_solids` 156.7 s over 97 calls;
  - `topsoil_ring` 97.1 s, of which `_reduce` (the area-budget Visvalingam-Whyatt) 115.5 s with its children:
    `_tri_area` is called 16.6 million times;
  - `lobes_xy` 42.0 s, `simplify_ring` 26.0 s, `loft` 17.9 s;
  - `_piece_products` 30.8 s;
  - ifcopenshell's `create_entity` 27.8 s over 250 343 calls, and `face_set` 18.3 s.

The heap-driven Visvalingam-Whyatt loop runs in Python, one point at a time, over every section of both tracks.

## Deliverables

- `backend/packages/io-mesh/src/coypu_io_mesh/corridor_solids.py`: the reduction, the lobes and the loft, faster
  (contract 1).
- `backend/packages/io-ifc/src/coypu_io_ifc/`: the element writers create fewer entities per face set
  (contract 2).
- `backend/tests/test_ifc_export_speed.py`: the stage table and the budget, marked as a timing test.
- `docs/data-contracts/ifc-mapping.md`: the reduction's rule, if it changes.

## Contract

1. **The corridor solids.**
   - Cut the hot spots of the profile without changing what is built: numpy over each section's arrays in place
     of per-point Python calls.
   - The reduction may change its algorithm. For example, repeated vectorised passes can each drop every point
     whose triangle area is under the budget, two neighbours never in the same pass. Either the rings stay
     bit-identical to Part A's, or every Part A criterion still holds:
     - lobe areas equal to the engine's;
     - volumes within 2 % of the records, and exact on a prismatic stretch;
     - the topsoil strip's area exact.
2. **The writes.**
   - Each face set's points are one `IfcCartesianPointList3D` written from an array, and its indices one list.
   - No `create_entity` call is made per point or per triangle.
3. **The stage table.**
   - The child records `time.perf_counter` per stage: the payload read; the build, per track and kind; the write.
   - It records them in its own log, which the test reads; nothing goes on the wire.

## Acceptance criteria

1. **Budget.** On the Kralupy fixture, with Part A's elements, three samples under the machine lock:
   - median at most 45 s;
   - parent and child peak working sets above idle at most 1.6 GB.
2. **Output.**
   - Either the IFC file is byte-identical to Part A's for the same project, apart from the header's time stamp,
     or every Part A criterion listed in contract 1 holds.
   - Either way, the file is no larger than 105 MB.
3. **Stage table.** The test prints the stages and fails when one exceeds 1.5 × its share of the budget. The test
   declares the shares.
4. **Mutants**, each killed by a named test:
   - a reduction that drops a corner (a point whose triangle is over the budget);
   - a pass that drops two neighbours.

## Out of scope

- Part B's elements (T-224 B) and its own budget share.
- Dropping sections (a volume-based rule for that is a later finding).

## Verification

The Phase 4 conventions in `docs/tasks/README.md` apply. The backend suite, the gates, and the Kralupy series under
the lock.

## Report back

Deviations first; the stage table before and after; the criterion numbers; the mutant table.

## As built (2026-12-18)

- The stage clock is a `ContextVar` in `coypu_io_ifc.stages`. `COYPU_IFC_STAGE_LOG` names the log the test reads.
- The shares, declared after the first measurement, in seconds:

  | Stage | Share |
  |---|---|
  | read | 3 |
  | main track: rails build, entities | 1, 3.5 |
  | main track: corridor build, entities | 16, 0.5 |
  | parallel track: rails build, entities | 1, 1.5 |
  | parallel track: corridor build, entities | 2, 0.5 |
  | alignments, junctions | 0.5, 0.5 |
  | write | 9 |
  | rest | 6 |
  | total | 45 |

- Memory is the child's peak working set over its working set at the start, plus the parent's `tracemalloc`
  peak, measured in a run of its own.
- The file is not byte-identical to Part A's. Every Part A criterion holds (the lobe areas within 9.95e-9).
- On Kralupy under the lock: a median of 37.9 s, about 1.14 GB, a file of 102.2 MB.
- The earthwork datum takes about 5.7 s of the main corridor's 20.7 s: the next target (F202).
